//! One file from one app to another over any two-way line (secure.rs makes it private). Both sides say who they are; apps
//! that do not know each other yet show the same six digits. The sender confirms them, then the offer goes out with name
//! and size; accepting it confirms the digits on the other side. Only then the bytes follow, over the local network if both
//! are in the same one (lan.rs) and over this line otherwise. The SHA-256 at the end decides whether the file is kept.
//!
//! Every call blocks and belongs on a thread of its own. The person answers through `Remote`, from any thread.

use std::fs;
use std::io::{self, Read};
use std::net::SocketAddrV4;
use std::path::{Path, PathBuf};
use std::sync::atomic::{AtomicBool, Ordering};
use std::sync::mpsc::{
    channel, sync_channel, Receiver, RecvTimeoutError, SyncSender, TryRecvError,
};
use std::sync::{Arc, Condvar, Mutex};
use std::thread;
use std::time::{Duration, Instant};

use serde::{Deserialize, Serialize};
use sha2::{Digest, Sha256};

use super::inbox::{clean_label, clean_name, Incoming};
use super::lan::{self, Bond, End, Lan, Lane};
use super::secure::{self, Closer, Cut, Identity, Link, Rx, Share, Tx, FRAME};
use super::steer::Pages;

/// Larger files are refused; the largest the app knows is a full e2sSample.all.
pub const LARGEST: u64 = 1 << 30;
/// How far the sender may be ahead of what the other side has written. A radio holds half a megabyte in its buffers;
/// without a limit the bar would be full long before the file is there, and a cancel would come late.
const RADIO_WINDOW: u64 = 128 * 1024;
const LAN_WINDOW: u64 = 8 * 1024 * 1024;
const CONTROL: u8 = b'C';
pub(super) const DATA: u8 = b'D';

#[derive(Serialize, Deserialize, Debug, PartialEq)]
#[serde(tag = "t", rename_all = "lowercase")]
pub(super) enum Control {
    /// `known`: this side has the other's key from an earlier transfer.
    Hello {
        name: String,
        platform: String,
        known: bool,
        /// This side can use the local network.
        lan: bool,
    },
    Commit {
        sum: [u8; 32],
    },
    Share {
        share: Share,
    },
    Offer {
        name: String,
        size: u64,
    },
    Accept,
    Decline,
    /// Where the listening side waits; empty if it cannot.
    Lane {
        at: Vec<SocketAddrV4>,
    },
    /// The sender's decision: the bytes and the end come over the lane, or over this line.
    Via {
        lan: bool,
    },
    /// So many bytes are written.
    Got {
        done: u64,
    },
    End {
        sum: [u8; 32],
    },
    Saved,
    /// The receiver could not keep the file: "checksum" or "disk".
    Failed {
        why: String,
    },
    Cancel,
    /// This side wants to steer the device at the other one (steer.rs).
    Steer,
    /// Nothing to say, but still there.
    Alive,
}

#[derive(Debug, Clone, PartialEq)]
pub enum Error {
    /// This side called it off.
    Cancelled,
    /// The other side called it off.
    PeerCancelled,
    Declined,
    /// The person said the digits differ.
    WrongCode,
    /// The connection is gone.
    Lost,
    /// Nothing came for too long.
    Silent,
    /// The other side does not keep to the protocol.
    Protocol,
    Checksum,
    /// The receiving side could not write.
    Disk(String),
    /// The sending side could not read its file.
    File(String),
    TooLarge,
}

impl Error {
    /// The word the page picks its text by.
    pub fn word(&self) -> &'static str {
        match self {
            Error::Cancelled => "cancelled",
            Error::PeerCancelled => "peerCancelled",
            Error::Declined => "declined",
            Error::WrongCode => "wrongCode",
            Error::Lost => "lost",
            Error::Silent => "silent",
            Error::Protocol => "protocol",
            Error::Checksum => "checksum",
            Error::Disk(_) => "disk",
            Error::File(_) => "file",
            Error::TooLarge => "tooLarge",
        }
    }
}

#[derive(Serialize, Deserialize, Debug, Clone, PartialEq)]
pub struct Peer {
    pub key: [u8; 32],
    pub name: String,
    pub platform: String,
    /// A person here has allowed it to steer.
    #[serde(default)]
    pub steers: bool,
}

/// The apps this one has exchanged a file with, kept in a file; without a path only in memory.
pub struct Book {
    path: Option<PathBuf>,
    peers: Mutex<Vec<Peer>>,
}

impl Book {
    pub fn load(path: Option<PathBuf>) -> Self {
        let peers = path
            .as_ref()
            .and_then(|p| fs::read(p).ok())
            .and_then(|b| serde_json::from_slice(&b).ok())
            .unwrap_or_default();
        Self {
            path,
            peers: Mutex::new(peers),
        }
    }

    pub fn list(&self) -> Vec<Peer> {
        self.peers.lock().expect("book").clone()
    }

    pub fn knows(&self, key: &[u8; 32]) -> bool {
        self.list().iter().any(|p| p.key == *key)
    }

    pub fn steers(&self, key: &[u8; 32]) -> bool {
        self.list().iter().any(|p| p.key == *key && p.steers)
    }

    pub fn remember(&self, peer: &Peer) -> io::Result<()> {
        self.change(|all| {
            let steers = peer.steers || all.iter().any(|p| p.key == peer.key && p.steers);
            all.retain(|p| p.key != peer.key);
            all.push(Peer {
                steers,
                ..peer.clone()
            });
        })
    }

    pub fn forget(&self, key: &[u8; 32]) -> io::Result<()> {
        self.change(|all| all.retain(|p| p.key != *key))
    }

    fn change(&self, work: impl FnOnce(&mut Vec<Peer>)) -> io::Result<()> {
        let mut all = self.peers.lock().expect("book");
        work(&mut all);
        let Some(path) = &self.path else {
            return Ok(());
        };
        let new = path.with_extension("new");
        fs::write(&new, serde_json::to_vec(&*all)?)?;
        fs::rename(new, path)
    }
}

/// How long a step may take before the connection counts as dead.
#[derive(Clone, Copy)]
pub struct Patience {
    /// A step the apps do by themselves, and the longest pause within a transfer.
    pub step: Duration,
    /// A question to a person.
    pub person: Duration,
    /// To find a way over the local network.
    pub lane: Duration,
    /// Between two signs of life while one app steers the other.
    pub alive: Duration,
    /// Until a last message has left.
    pub farewell: Duration,
}

impl Default for Patience {
    fn default() -> Self {
        Self {
            step: Duration::from_secs(30),
            person: Duration::from_secs(180),
            lane: Duration::from_secs(3),
            alive: Duration::from_secs(2),
            farewell: Duration::from_secs(3),
        }
    }
}

/// This app, as the other side sees it.
pub struct Me<'a> {
    pub identity: &'a Identity,
    pub name: &'a str,
    pub platform: &'a str,
    pub book: &'a Book,
    /// None: everything stays on the line.
    pub lan: Option<Lan>,
    pub patience: Patience,
}

pub(super) enum In {
    Control(Control),
    Data(Vec<u8>),
    Gone,
    Broken,
    Answer(bool),
    /// A text of this side's page for the other one.
    Pass(String),
    Stop,
}

/// The person's side of a running session.
#[derive(Clone)]
pub struct Remote {
    inbox: SyncSender<In>,
    stop: Arc<AtomicBool>,
    close: Closer,
    farewell: Duration,
}

impl Remote {
    /// Yes or no to the question on the screen.
    pub fn answer(&self, yes: bool) {
        let _ = self.inbox.try_send(In::Answer(yes));
    }

    /// A text for the other side's page; false when the line is behind or the text too long.
    pub fn pass(&self, text: String) -> bool {
        text.len() < FRAME && self.inbox.try_send(In::Pass(text)).is_ok()
    }

    /// Calls the transfer off. The other side is told; a line that hangs is cut after a moment.
    pub fn cancel(&self) {
        if self.stop.swap(true, Ordering::SeqCst) {
            return;
        }
        let _ = self.inbox.try_send(In::Stop);
        let (close, wait) = (self.close.clone(), self.farewell);
        thread::spawn(move || {
            thread::sleep(wait);
            close();
        });
    }
}

/// Cuts the line when the deadline passes; that ends a read or write that would block for ever.
pub(super) struct Watch {
    at: Arc<(Mutex<Option<Instant>>, Condvar)>,
    late: Arc<AtomicBool>,
}

impl Watch {
    pub(super) fn new(close: Closer, first: Duration) -> Self {
        let at = Arc::new((Mutex::new(Some(Instant::now() + first)), Condvar::new()));
        let late = Arc::new(AtomicBool::new(false));
        let (shared, flag) = (at.clone(), late.clone());
        thread::spawn(move || {
            let mut guard = shared.0.lock().expect("watch");
            while let Some(end) = *guard {
                let now = Instant::now();
                if now >= end {
                    flag.store(true, Ordering::SeqCst);
                    drop(guard);
                    return close();
                }
                guard = shared.1.wait_timeout(guard, end - now).expect("watch").0;
            }
        });
        Self { at, late }
    }

    /// Ends the watch; false if it has cut the line.
    pub(super) fn in_time(self) -> bool {
        let late = self.late.clone();
        drop(self);
        !late.load(Ordering::SeqCst)
    }

    /// The thread wakes at the old deadline and reads the new one; only a sooner one has to wake it.
    pub(super) fn set(&self, wait: Duration) {
        let mut at = self.at.0.lock().expect("watch");
        let new = Instant::now() + wait;
        let sooner = at.is_some_and(|old| new < old);
        *at = Some(new);
        if sooner {
            self.at.1.notify_all();
        }
    }
}

impl Drop for Watch {
    fn drop(&mut self) {
        *self.at.0.lock().expect("watch") = None;
        self.at.1.notify_all();
    }
}

/// A connection that is ready to be used.
pub struct Line {
    link: Link,
    cut: Cut,
    inbox: Receiver<In>,
    remote: Remote,
}

impl Line {
    /// The line, and the remote for whoever sits in front of it.
    pub fn new(link: Link, patience: &Patience) -> (Self, Remote) {
        let (tx, inbox) = sync_channel(64);
        let cut = Cut::default();
        cut.add(link.close.clone());
        let remote = Remote {
            inbox: tx,
            stop: Arc::default(),
            close: cut.closer(),
            farewell: patience.farewell,
        };
        let line = Self {
            link,
            cut,
            inbox,
            remote: remote.clone(),
        };
        (line, remote)
    }
}

/// Brings what arrives into the session's inbox until the line ends.
fn pump(mut rx: Rx, inbox: SyncSender<In>) {
    thread::spawn(move || loop {
        let next = match rx.recv() {
            Err(e) if e.kind() == io::ErrorKind::InvalidData => In::Broken,
            Err(_) => In::Gone,
            Ok(mut text) => match text.first() {
                Some(&DATA) => {
                    text.remove(0);
                    In::Data(text)
                }
                Some(&CONTROL) => serde_json::from_slice(&text[1..])
                    .map(In::Control)
                    .unwrap_or(In::Broken),
                _ => In::Broken,
            },
        };
        let last = matches!(next, In::Gone | In::Broken);
        if inbox.send(next).is_err() || last {
            return;
        }
    });
}

/// Who listens for the lane, the smaller number: a phone never has a firewall in front, Windows asks the person.
fn rank(platform: &str) -> u8 {
    match platform {
        "android" => 0,
        "linux" => 1,
        "macos" => 2,
        _ => 3,
    }
}

pub(super) struct Session<'a> {
    pub(super) me: &'a Me<'a>,
    tx: Tx,
    pub(super) inbox: Receiver<In>,
    feed: SyncSender<In>,
    pub(super) stop: Arc<AtomicBool>,
    cut: Cut,
    pub(super) watch: Watch,
    pub(super) peer: Peer,
    hash: Vec<u8>,
    /// Both sides can use the local network.
    lan: Option<Lan>,
    /// The digits to compare; None between apps that know each other.
    pub(super) code: Option<String>,
}

impl Drop for Session<'_> {
    fn drop(&mut self) {
        self.cut.closer()();
    }
}

impl<'a> Session<'a> {
    /// `first`: this side opened the connection.
    pub(super) fn open(line: Line, me: &'a Me<'a>, first: bool) -> Result<Self, Error> {
        let Line {
            link,
            cut,
            inbox,
            remote,
        } = line;
        let Link {
            reader,
            writer,
            close: _,
        } = link;
        let close = cut.closer();
        let watch = Watch::new(close.clone(), me.patience.step);
        let secured = secure::handshake(reader, writer, me.identity, &[], first).map_err(|e| {
            close();
            if remote.stop.load(Ordering::SeqCst) {
                Error::Cancelled
            } else if watch.late.load(Ordering::SeqCst) {
                Error::Silent
            } else if e.kind() == io::ErrorKind::InvalidData {
                Error::Protocol
            } else {
                Error::Lost
            }
        })?;
        pump(secured.rx, remote.inbox.clone());
        let mut session = Session {
            me,
            tx: secured.tx,
            inbox,
            feed: remote.inbox,
            stop: remote.stop,
            cut,
            watch,
            peer: Peer {
                key: secured.peer,
                name: String::new(),
                platform: String::new(),
                steers: false,
            },
            hash: secured.hash,
            lan: None,
            code: None,
        };
        let mine = me.book.knows(&secured.peer);
        session.say(&Control::Hello {
            name: me.name.into(),
            platform: me.platform.into(),
            known: mine,
            lan: me.lan.is_some(),
        })?;
        let Control::Hello {
            name,
            platform,
            known,
            lan,
        } = session.hear()?
        else {
            return Err(Error::Protocol);
        };
        session.peer.name = clean_label(&name);
        session.peer.platform = clean_label(&platform);
        session.lan = me.lan.filter(|_| lan);
        if !(mine && known) {
            session.code = Some(session.compare(first)?);
        }
        Ok(session)
    }

    /// Both shares, the opener's fixed before the answerer's is known.
    fn compare(&mut self, first: bool) -> Result<String, Error> {
        let mine = secure::share().map_err(|_| Error::Protocol)?;
        if first {
            self.say(&Control::Commit {
                sum: secure::commitment(&mine),
            })?;
            let Control::Share { share } = self.hear()? else {
                return Err(Error::Protocol);
            };
            self.say(&Control::Share { share: mine })?;
            return Ok(secure::code(&self.hash, &mine, &share));
        }
        let Control::Commit { sum } = self.hear()? else {
            return Err(Error::Protocol);
        };
        self.say(&Control::Share { share: mine })?;
        let Control::Share { share } = self.hear()? else {
            return Err(Error::Protocol);
        };
        if secure::commitment(&share) != sum {
            return Err(Error::Protocol);
        }
        Ok(secure::code(&self.hash, &share, &mine))
    }

    /// Why the line ended.
    fn ended(&self) -> Error {
        if self.stop.load(Ordering::SeqCst) {
            Error::Cancelled
        } else if self.watch.late.load(Ordering::SeqCst) {
            Error::Silent
        } else {
            Error::Lost
        }
    }

    pub(super) fn put(&mut self, kind: u8, bytes: &[u8]) -> Result<(), Error> {
        let mut text = Vec::with_capacity(bytes.len() + 1);
        text.push(kind);
        text.extend_from_slice(bytes);
        self.watch.set(self.me.patience.step);
        self.tx.send(&text).map_err(|_| self.ended())
    }

    pub(super) fn say(&mut self, message: &Control) -> Result<(), Error> {
        let text = serde_json::to_vec(message).map_err(|_| Error::Protocol)?;
        self.put(CONTROL, &text)
    }

    /// A last message; the line stays up until the other side has hung up or had time to read it.
    pub(super) fn say_last(&mut self, message: &Control) {
        if self.say(message).is_err() {
            return;
        }
        let end = Instant::now() + self.me.patience.farewell;
        while let Some(left) = end.checked_duration_since(Instant::now()) {
            match self.inbox.recv_timeout(left) {
                Ok(In::Gone | In::Broken) | Err(_) => return,
                Ok(_) => {}
            }
        }
    }

    /// The next thing that happens. Being called off, by either side, and a dead line come back as errors.
    pub(super) fn next(&mut self, wait: Duration) -> Result<In, Error> {
        self.watch.set(wait + self.me.patience.step);
        let got = if self.stop.load(Ordering::SeqCst) {
            In::Stop
        } else {
            match self.inbox.recv_timeout(wait) {
                Ok(got) => got,
                Err(RecvTimeoutError::Timeout) => {
                    self.say_last(&Control::Cancel);
                    return Err(Error::Silent);
                }
                Err(RecvTimeoutError::Disconnected) => In::Gone,
            }
        };
        self.sort(got)
    }

    pub(super) fn sort(&mut self, got: In) -> Result<In, Error> {
        match got {
            In::Gone => Err(self.ended()),
            In::Broken => Err(Error::Protocol),
            In::Control(Control::Cancel) => Err(Error::PeerCancelled),
            In::Stop => {
                self.say_last(&Control::Cancel);
                Err(Error::Cancelled)
            }
            other => Ok(other),
        }
    }

    /// The other side's next message, while no person is asked.
    fn hear(&mut self) -> Result<Control, Error> {
        loop {
            match self.next(self.me.patience.step)? {
                In::Control(message) => return Ok(message),
                In::Answer(_) => {}
                _ => return Err(Error::Protocol),
            }
        }
    }

    /// What has happened already, without waiting.
    fn glance(&mut self) -> Result<Option<In>, Error> {
        let got = if self.stop.load(Ordering::SeqCst) {
            In::Stop
        } else {
            match self.inbox.try_recv() {
                Ok(got) => got,
                Err(TryRecvError::Empty) => return Ok(None),
                Err(TryRecvError::Disconnected) => In::Gone,
            }
        };
        self.sort(got).map(Some)
    }

    /// This side's end of the lane, once both know where to meet.
    fn meet(&mut self, sends: bool) -> Result<Option<End>, Error> {
        let Some(lan) = self.lan else {
            return Ok(None);
        };
        let (mine, theirs) = (rank(self.me.platform), rank(&self.peer.platform));
        if mine < theirs || (mine == theirs && !sends) {
            let (listener, at) = lan.listen().map_or((None, vec![]), |(l, at)| (Some(l), at));
            self.say(&Control::Lane { at })?;
            return Ok(listener.map(End::Listen));
        }
        match self.hear()? {
            Control::Lane { at } => Ok(lan.dial(&at)),
            _ => Err(Error::Protocol),
        }
    }

    fn bond(&self, sends: bool) -> Bond {
        Bond {
            identity: self.me.identity.clone(),
            peer: self.peer.key,
            hash: self.hash.clone(),
            sends,
        }
    }

    /// The sender tries the lane and tells which way it takes; returns its window.
    fn choose_way(&mut self) -> Result<u64, Error> {
        let end = self.meet(true)?;
        let wait = self.me.patience.lane;
        self.watch.set(wait + self.me.patience.step);
        let lane =
            end.and_then(|end| lan::join(end, &self.bond(true), Instant::now() + wait, &self.stop));
        self.say(&Control::Via {
            lan: lane.is_some(),
        })?;
        let Some(Lane { tx, close, .. }) = lane else {
            return Ok(RADIO_WINDOW);
        };
        self.cut.add(close);
        self.tx = tx;
        Ok(LAN_WINDOW)
    }

    /// The receiver tries the lane and does what the sender decides; returns the sender's window.
    fn follow_way(&mut self) -> Result<u64, Error> {
        let (tx, joined) = channel();
        let dropped = Arc::new(AtomicBool::new(false));
        if let Some(end) = self.meet(false)? {
            let (bond, stop) = (self.bond(false), dropped.clone());
            let until = Instant::now() + self.me.patience.lane;
            thread::spawn(move || tx.send(lan::join(end, &bond, until, &stop)));
        }
        let heard = self.hear();
        dropped.store(true, Ordering::SeqCst);
        match heard? {
            Control::Via { lan: false } => Ok(RADIO_WINDOW),
            Control::Via { lan: true } => {
                let lane = joined.recv_timeout(self.me.patience.lane).ok().flatten();
                let Lane { rx, close, .. } = lane.ok_or(Error::Protocol)?;
                self.cut.add(close);
                pump(rx, self.feed.clone());
                Ok(LAN_WINDOW)
            }
            _ => Err(Error::Protocol),
        }
    }

    /// The asking side's person says whether both screens show the same digits.
    pub(super) fn confirm_code(&mut self, screen: &dyn SenderScreen) -> Result<(), Error> {
        let Some(code) = self.code.clone() else {
            return Ok(());
        };
        screen.code(&self.peer, &code);
        match self.next(self.me.patience.person)? {
            In::Answer(true) => Ok(()),
            In::Answer(false) => {
                self.say_last(&Control::Cancel);
                Err(Error::WrongCode)
            }
            In::Control(Control::Decline) => Err(Error::Declined),
            _ => Err(Error::Protocol),
        }
    }

    /// Waits until the other side's person has said yes.
    pub(super) fn accepted(&mut self) -> Result<(), Error> {
        loop {
            match self.next(self.me.patience.person + self.me.patience.step)? {
                In::Control(Control::Accept) => return Ok(()),
                In::Control(Control::Decline) => return Err(Error::Declined),
                In::Control(Control::Failed { why }) => return Err(failed(&why)),
                In::Answer(_) => {}
                _ => return Err(Error::Protocol),
            }
        }
    }

    pub(super) fn remember(&self) {
        // A book that cannot be written only means that the digits show up again next time.
        let _ = self.me.book.remember(&self.peer);
    }
}

/// What the sending side shows.
pub trait SenderScreen {
    /// The person has to say whether the other screen shows the same digits (Remote::answer).
    fn code(&self, peer: &Peer, code: &str);
    /// The other side is asked whether it wants the file.
    fn waiting(&self, peer: &Peer);
    fn progress(&self, done: u64, size: u64);
}

/// What the receiving side shows.
pub trait ReceiverScreen {
    /// Somebody is there; the digits, if the two do not know each other.
    fn knock(&self, peer: &Peer, code: Option<&str>);
    /// The person has to accept or decline (Remote::answer). The name is clean already.
    fn offer(&self, peer: &Peer, name: &str, size: u64);
    /// The person has to say whether that app may steer the device here (Remote::answer).
    fn steer(&self, peer: &Peer);
    fn progress(&self, done: u64, size: u64);
}

pub struct Outgoing<'a> {
    pub name: &'a str,
    pub size: u64,
    pub bytes: &'a mut dyn Read,
}

/// Sends one file; Ok once the other side has checked and kept it.
pub fn send(
    line: Line,
    me: &Me,
    first: bool,
    file: Outgoing,
    screen: &dyn SenderScreen,
) -> Result<Peer, Error> {
    if file.size > LARGEST {
        return Err(Error::TooLarge);
    }
    let mut s = Session::open(line, me, first)?;
    s.confirm_code(screen)?;
    screen.waiting(&s.peer);
    s.say(&Control::Offer {
        name: clean_name(file.name),
        size: file.size,
    })?;
    s.accepted()?;
    s.remember();
    let window = s.choose_way()?;
    let mut sum = Sha256::new();
    let mut buf = vec![0; FRAME - 1];
    let (mut sent, mut written) = (0, 0);
    screen.progress(0, file.size);
    while written < file.size {
        let room = file.size.min(written + window) - sent;
        // Listens before every frame, so a cancel or a full disk on the other side ends it at once.
        let heard = if room > 0 {
            s.glance()?
        } else {
            Some(s.next(me.patience.step)?)
        };
        match heard {
            None => {}
            Some(In::Control(Control::Got { done })) if done > written && done <= sent => {
                written = done;
                screen.progress(written, file.size);
                continue;
            }
            Some(In::Control(Control::Failed { why })) => return Err(failed(&why)),
            Some(In::Answer(_)) => continue,
            Some(_) => return Err(Error::Protocol),
        }
        let want = buf.len().min(usize::try_from(room).unwrap_or(usize::MAX));
        let n = match file.bytes.read(&mut buf[..want]) {
            Ok(n) if n > 0 => n,
            other => {
                s.say_last(&Control::Cancel);
                let why = other.err().map(|e| e.to_string()).unwrap_or_default();
                return Err(Error::File(why));
            }
        };
        sum.update(&buf[..n]);
        s.put(DATA, &buf[..n])?;
        sent += n as u64;
    }
    s.say(&Control::End {
        sum: sum.finalize().into(),
    })?;
    match s.hear()? {
        Control::Saved => Ok(s.peer.clone()),
        Control::Failed { why } => Err(failed(&why)),
        _ => Err(Error::Protocol),
    }
}

fn failed(why: &str) -> Error {
    if why == "checksum" {
        Error::Checksum
    } else {
        Error::Disk(String::new())
    }
}

#[derive(Debug)]
pub struct Received {
    pub peer: Peer,
    pub path: PathBuf,
    pub size: u64,
}

/// What this side lets others do; anything else is declined.
#[derive(Clone, Copy)]
pub struct Allowed<'a> {
    /// Where files go.
    pub files: Option<&'a Path>,
    pub steering: Option<&'a Pages<'a>>,
}

/// Takes one file, if the person wants it, or lets the other app steer until that ends with an error.
pub fn receive(
    line: Line,
    me: &Me,
    first: bool,
    allowed: Allowed,
    screen: &dyn ReceiverScreen,
) -> Result<Received, Error> {
    let mut s = Session::open(line, me, first)?;
    screen.knock(&s.peer, s.code.as_deref());
    let (name, size) = loop {
        match s.next(me.patience.person + me.patience.step)? {
            In::Control(Control::Offer { name, size }) => break (clean_name(&name), size),
            In::Control(Control::Steer) => {
                let Some(pages) = allowed.steering else {
                    s.say_last(&Control::Decline);
                    return Err(Error::Declined);
                };
                return Err(s.be_steered(screen, pages).err().unwrap_or(Error::Lost));
            }
            In::Answer(false) => {
                s.say_last(&Control::Decline);
                return Err(Error::Declined);
            }
            In::Answer(true) => {}
            _ => return Err(Error::Protocol),
        }
    };
    if size > LARGEST {
        s.say_last(&Control::Decline);
        return Err(Error::TooLarge);
    }
    let Some(dir) = allowed.files else {
        s.say_last(&Control::Decline);
        return Err(Error::Declined);
    };
    screen.offer(&s.peer, &name, size);
    match s.next(me.patience.person)? {
        In::Answer(true) => {}
        In::Answer(false) => {
            s.say_last(&Control::Decline);
            return Err(Error::Declined);
        }
        _ => return Err(Error::Protocol),
    }
    let mut file = match Incoming::begin(dir, &name, size) {
        Ok(file) => file,
        Err(e) => return Err(no_room(&mut s, e)),
    };
    s.remember();
    s.say(&Control::Accept)?;
    let window = s.follow_way()?;
    screen.progress(0, size);
    let mut told = 0;
    let sum = loop {
        match s.next(me.patience.step)? {
            In::Data(bytes) => match file.write(&bytes) {
                Ok(done) => {
                    screen.progress(done, size);
                    if done == size || done - told >= window / 4 {
                        s.say(&Control::Got { done })?;
                        told = done;
                    }
                }
                Err(e) if e.kind() == io::ErrorKind::InvalidData => return Err(Error::Protocol),
                Err(e) => return Err(no_room(&mut s, e)),
            },
            In::Control(Control::End { sum }) => break sum,
            In::Answer(_) => {}
            _ => return Err(Error::Protocol),
        }
    };
    match file.finish(&sum) {
        Ok(path) => {
            s.say_last(&Control::Saved);
            Ok(Received {
                peer: s.peer.clone(),
                path,
                size,
            })
        }
        Err(e) if e.kind() == io::ErrorKind::InvalidData => {
            s.say_last(&Control::Failed {
                why: "checksum".into(),
            });
            Err(Error::Checksum)
        }
        Err(e) => Err(no_room(&mut s, e)),
    }
}

fn no_room(s: &mut Session, e: io::Error) -> Error {
    s.say_last(&Control::Failed { why: "disk".into() });
    Error::Disk(e.to_string())
}
