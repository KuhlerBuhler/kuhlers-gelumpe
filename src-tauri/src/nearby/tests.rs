//! Two apps in one process, joined by a line the test can cut, change and listen in on.

use std::fs;
use std::io::{self, Read, Write};
use std::net::{Ipv4Addr, SocketAddrV4};
use std::path::{Path, PathBuf};
use std::sync::atomic::{AtomicBool, AtomicU32, AtomicU64, Ordering};
use std::sync::{Arc, Condvar, Mutex};
use std::thread;
use std::time::{Duration, Instant};

use super::inbox::{clean_label, clean_name, sweep, Incoming};
use super::lan::{self, Bond, End as Way, Lan, LAN};
use super::secure::{self, Identity, Link};
use super::session::*;
use super::steer::{steer, Pages};

/// One direction: the bytes on their way, and whether the line is cut.
#[derive(Default)]
struct Wire {
    state: Mutex<(Vec<u8>, bool)>,
    cond: Condvar,
}

/// Holds little, like a radio: a writer has to wait for the reader.
const ROOM: usize = 32 * 1024;

struct End(Arc<Wire>);

impl Read for End {
    fn read(&mut self, buf: &mut [u8]) -> io::Result<usize> {
        let mut s = self.0.state.lock().unwrap();
        while s.0.is_empty() && !s.1 {
            s = self.0.cond.wait(s).unwrap();
        }
        let n = buf.len().min(s.0.len());
        buf[..n].copy_from_slice(&s.0[..n]);
        s.0.drain(..n);
        self.0.cond.notify_all();
        Ok(n)
    }
}

impl Write for End {
    fn write(&mut self, buf: &[u8]) -> io::Result<usize> {
        let mut s = self.0.state.lock().unwrap();
        while s.0.len() >= ROOM && !s.1 {
            s = self.0.cond.wait(s).unwrap();
        }
        if s.1 {
            return Err(io::ErrorKind::BrokenPipe.into());
        }
        s.0.extend_from_slice(buf);
        self.0.cond.notify_all();
        Ok(buf.len())
    }

    fn flush(&mut self) -> io::Result<()> {
        Ok(())
    }
}

fn pair() -> (Link, Link) {
    let (a, b) = (Arc::new(Wire::default()), Arc::new(Wire::default()));
    let wires = [a.clone(), b.clone()];
    let close: secure::Closer = Arc::new(move || {
        for w in &wires {
            w.state.lock().unwrap().1 = true;
            w.cond.notify_all();
        }
    });
    let left = Link {
        reader: Box::new(End(a.clone())),
        writer: Box::new(End(b.clone())),
        close: close.clone(),
    };
    let right = Link {
        reader: Box::new(End(b)),
        writer: Box::new(End(a)),
        close,
    };
    (left, right)
}

fn folder() -> PathBuf {
    static N: AtomicU32 = AtomicU32::new(0);
    let n = N.fetch_add(1, Ordering::SeqCst);
    let dir = std::env::temp_dir().join(format!("gelumpe-nearby-{}-{n}", std::process::id()));
    fs::create_dir_all(&dir).unwrap();
    dir
}

fn names(dir: &Path) -> Vec<String> {
    let mut all: Vec<String> = fs::read_dir(dir)
        .unwrap()
        .map(|e| e.unwrap().file_name().into_string().unwrap())
        .collect();
    all.sort();
    all
}

/// Only for a line that goes quiet on purpose. Everything else runs with the app's own times: a step includes the
/// receiver's `sync_all`, which can take seconds on a busy disk.
const QUICK: Patience = Patience {
    step: Duration::from_millis(1500),
    person: Duration::from_millis(1500),
    lane: Duration::from_millis(600),
    farewell: Duration::from_millis(200),
    alive: Duration::from_millis(100),
};

/// For a question nobody answers.
fn unanswered() -> Patience {
    Patience {
        person: Duration::from_millis(300),
        ..Patience::default()
    }
}

/// What a person does with a question.
#[derive(Clone, Copy, PartialEq)]
enum Do {
    Yes,
    No,
    Cancel,
    Nothing,
    /// Says yes, and cancels once this many bytes are through.
    CancelAt(u64),
}

struct Screen {
    remote: Remote,
    act: Do,
    seen: Arc<Mutex<Vec<String>>>,
    /// What the receiver has written, for both screens.
    written: Arc<AtomicU64>,
}

impl Screen {
    fn note(&self, text: String) {
        self.seen.lock().unwrap().push(text);
    }

    fn asked(&self) {
        match self.act {
            Do::Yes | Do::CancelAt(_) => self.remote.answer(true),
            Do::No => self.remote.answer(false),
            Do::Cancel => self.remote.cancel(),
            Do::Nothing => {}
        }
    }

    fn moved(&self, done: u64) {
        if matches!(self.act, Do::CancelAt(at) if done >= at) {
            self.remote.cancel();
        }
    }
}

impl SenderScreen for Screen {
    fn code(&self, _: &Peer, code: &str) {
        self.note(format!("code {code}"));
        self.asked();
    }

    fn waiting(&self, peer: &Peer) {
        self.note(format!("waiting {}", peer.name));
    }

    fn progress(&self, done: u64, _: u64) {
        let written = self.written.load(Ordering::SeqCst);
        assert!(done <= written, "the bar is ahead of the file");
        self.moved(done);
    }
}

impl ReceiverScreen for Screen {
    fn knock(&self, _: &Peer, code: Option<&str>) {
        self.note(code.map_or("known".into(), |c| format!("code {c}")));
    }

    fn offer(&self, peer: &Peer, name: &str, size: u64) {
        self.note(format!("{} offers {name} {size}", peer.name));
        self.asked();
    }

    fn steer(&self, peer: &Peer) {
        self.note(format!("{} wants to steer", peer.name));
        self.asked();
    }

    fn progress(&self, done: u64, _: u64) {
        self.written.store(done, Ordering::SeqCst);
        self.moved(done);
    }
}

struct App {
    identity: Identity,
    book: Book,
    name: &'static str,
    platform: &'static str,
    lan: Option<Lan>,
}

impl App {
    fn new(name: &'static str) -> Self {
        Self {
            identity: Identity::new().unwrap(),
            book: Book::load(None),
            name,
            platform: "test",
            lan: None,
        }
    }

    fn on(platform: &'static str, lan: Lan) -> Self {
        Self {
            platform,
            lan: Some(lan),
            ..Self::new(platform)
        }
    }

    fn me(&self, patience: Patience) -> Me<'_> {
        Me {
            identity: &self.identity,
            name: self.name,
            platform: self.platform,
            book: &self.book,
            lan: self.lan,
            patience,
        }
    }
}

struct Outcome {
    sent: Result<Peer, Error>,
    got: Result<Received, Error>,
    sender: Vec<String>,
    receiver: Vec<String>,
}

fn bytes(n: usize) -> Vec<u8> {
    (0..n).map(|i| (i * 7 + i / 251) as u8).collect()
}

struct Run<'a> {
    links: (Link, Link),
    file: (&'a str, &'a [u8]),
    acts: (Do, Do),
    dir: &'a Path,
    sender_opens: bool,
    patience: Patience,
}

impl<'a> Run<'a> {
    fn new(file: (&'a str, &'a [u8]), acts: (Do, Do), dir: &'a Path) -> Self {
        Self {
            links: pair(),
            file,
            acts,
            dir,
            sender_opens: true,
            patience: Patience::default(),
        }
    }

    fn patience(mut self, patience: Patience) -> Self {
        self.patience = patience;
        self
    }

    fn go(self, from: &App, to: &App) -> Outcome {
        let (line_a, remote_a) = Line::new(self.links.0, &self.patience);
        let (line_b, remote_b) = Line::new(self.links.1, &self.patience);
        let (seen_a, seen_b) = (Arc::default(), Arc::default());
        let written = Arc::new(AtomicU64::new(0));
        let left = Screen {
            remote: remote_a,
            act: self.acts.0,
            seen: Arc::clone(&seen_a),
            written: written.clone(),
        };
        let right = Screen {
            remote: remote_b,
            act: self.acts.1,
            seen: Arc::clone(&seen_b),
            written,
        };
        let (first, dir, patience) = (self.sender_opens, self.dir, self.patience);
        let (sent, got) = thread::scope(|scope| {
            let get = scope
                .spawn(move || receive(line_b, &to.me(patience), !first, only_files(dir), &right));
            let mut source = self.file.1;
            let file = Outgoing {
                name: self.file.0,
                size: source.len() as u64,
                bytes: &mut source,
            };
            let sent = send(line_a, &from.me(patience), first, file, &left);
            (sent, get.join().unwrap())
        });
        let sender = seen_a.lock().unwrap().clone();
        let receiver = seen_b.lock().unwrap().clone();
        Outcome {
            sent,
            got,
            sender,
            receiver,
        }
    }
}

const NONE: [String; 0] = [];

fn only_files(dir: &Path) -> Allowed<'_> {
    Allowed {
        files: Some(dir),
        steering: None,
    }
}

#[test]
fn a_file_arrives_whole_and_the_second_one_needs_no_code() {
    let (mac, phone, dir) = (App::new("Mac"), App::new("Handy"), folder());
    let data = bytes(300_000);
    let file = ("SYSTEM.VSB", &data[..]);
    let one = Run::new(file, (Do::Yes, Do::Yes), &dir).go(&mac, &phone);
    assert_eq!(one.sent.unwrap().name, "Handy");
    assert_eq!(fs::read(one.got.unwrap().path).unwrap(), data);
    assert!(one.sender[0].starts_with("code ") && one.sender[0].len() == 11);
    assert_eq!(one.sender[0], one.receiver[0], "both show the same digits");
    assert_eq!(one.receiver[1], "Mac offers SYSTEM.VSB 300000");

    // The other way round, over a connection the receiver opened.
    let mut back = Run::new(file, (Do::Nothing, Do::Yes), &dir);
    back.sender_opens = false;
    let two = back.go(&phone, &mac);
    assert_eq!(two.sender, ["waiting Mac"]);
    assert_eq!(two.receiver[0], "known");
    assert!(two.sent.is_ok() && two.got.is_ok());
    let both = ["SYSTEM (2).VSB", "SYSTEM.VSB"];
    assert_eq!(names(&dir), both, "nothing is written over");
}

#[test]
fn an_empty_file_arrives() {
    let dir = folder();
    let end =
        Run::new(("leer.txt", b""), (Do::Yes, Do::Yes), &dir).go(&App::new("a"), &App::new("b"));
    assert!(end.sent.is_ok() && end.got.is_ok());
    assert_eq!(fs::read(dir.join("leer.txt")).unwrap(), b"");
}

#[test]
fn whatever_goes_wrong_leaves_no_file_and_both_sides_know() {
    let data = bytes(400_000);
    let half = Do::CancelAt(100_000);
    for (acts, sent, got) in [
        ((Do::Yes, Do::No), Error::Declined, Error::Declined),
        ((Do::No, Do::Yes), Error::WrongCode, Error::PeerCancelled),
        (
            (Do::Cancel, Do::Yes),
            Error::Cancelled,
            Error::PeerCancelled,
        ),
        (
            (Do::Yes, Do::Cancel),
            Error::PeerCancelled,
            Error::Cancelled,
        ),
        ((half, Do::Yes), Error::Cancelled, Error::PeerCancelled),
        ((Do::Yes, half), Error::PeerCancelled, Error::Cancelled),
    ] {
        let (a, b, dir) = (App::new("a"), App::new("b"), folder());
        let end = Run::new(("x.bin", &data), acts, &dir).go(&a, &b);
        assert_eq!(end.sent.err(), Some(sent.clone()), "{sent:?}");
        assert_eq!(end.got.err(), Some(got), "{sent:?}");
        assert_eq!(names(&dir), NONE, "{sent:?}");
        let accepted = acts.0 == half || acts.1 == half;
        assert_eq!(b.book.list().len(), usize::from(accepted), "{sent:?}");
    }
}

#[test]
fn nobody_answers() {
    let dir = folder();
    let end = Run::new(("x.bin", b"x"), (Do::Yes, Do::Nothing), &dir)
        .patience(unanswered())
        .go(&App::new("a"), &App::new("b"));
    assert_eq!(end.got.err(), Some(Error::Silent));
    assert_eq!(end.sent.err(), Some(Error::PeerCancelled));
    assert_eq!(names(&dir), NONE);
}

/// Passes on `left` bytes; then the line dies, or one bit is changed.
struct Tap {
    inner: Box<dyn Write + Send>,
    left: usize,
    flip: bool,
    close: secure::Closer,
}

impl Write for Tap {
    fn write(&mut self, buf: &[u8]) -> io::Result<usize> {
        if self.left >= buf.len() {
            self.left -= buf.len();
            self.inner.write_all(buf)?;
        } else if self.flip {
            let mut bad = buf.to_vec();
            bad[self.left] ^= 1;
            self.left = usize::MAX;
            self.inner.write_all(&bad)?;
        } else {
            (self.close)();
            return Err(io::ErrorKind::BrokenPipe.into());
        }
        Ok(buf.len())
    }

    fn flush(&mut self) -> io::Result<()> {
        Ok(())
    }
}

#[test]
fn a_line_that_breaks_or_changes_a_bit_leaves_no_file() {
    let data = bytes(400_000);
    for (flip, patience, got) in [
        (false, Patience::default(), Error::Lost),
        (true, QUICK, Error::Protocol),
    ] {
        let dir = folder();
        let mut run = Run::new(("x.bin", &data), (Do::Yes, Do::Yes), &dir).patience(patience);
        let a = run.links.0;
        run.links.0 = Link {
            reader: a.reader,
            close: a.close.clone(),
            writer: Box::new(Tap {
                inner: a.writer,
                left: 200_000,
                flip,
                close: a.close,
            }),
        };
        let end = run.go(&App::new("a"), &App::new("b"));
        // A changed bit can hit a frame's length: then the rest never comes.
        let seen = end.got.err();
        assert!(
            seen == Some(got.clone()) || (flip && seen == Some(Error::Silent)),
            "{seen:?}"
        );
        assert!(end.sent.is_err());
        assert_eq!(names(&dir), NONE);
    }
}

#[test]
fn a_stranger_who_says_nothing_is_dropped() {
    let (link, _open) = pair();
    let (line, remote) = Line::new(link, &QUICK);
    let screen = Screen {
        remote,
        act: Do::Yes,
        seen: Arc::default(),
        written: Arc::default(),
    };
    let end = receive(
        line,
        &App::new("a").me(QUICK),
        false,
        only_files(&folder()),
        &screen,
    );
    assert_eq!(end.err(), Some(Error::Silent));
}

#[test]
fn a_known_name_with_another_key_needs_the_code_again() {
    let (mac, phone, dir) = (App::new("Mac"), App::new("Handy"), folder());
    let yes = (Do::Yes, Do::Yes);
    Run::new(("1", b"1"), yes, &dir)
        .go(&mac, &phone)
        .got
        .unwrap();
    let end = Run::new(("2", b"2"), (Do::Yes, Do::No), &dir).go(&App::new("Mac"), &phone);
    assert!(end.receiver[0].starts_with("code "));
    // One side forgot the other: both compare again.
    phone.book.forget(&phone.book.list()[0].key).unwrap();
    let end = Run::new(("3", b"3"), yes, &dir).go(&mac, &phone);
    assert!(end.sender[0].starts_with("code "));
    assert_eq!(end.sender[0], end.receiver[0]);
}

#[test]
fn somebody_in_the_middle_makes_the_digits_differ() {
    let (mac, phone) = (App::new("Mac"), App::new("Handy"));
    let (fake_mac, fake_phone) = (App::new("Mac"), App::new("Handy"));
    let (dir, trap) = (folder(), folder());
    let nothing = (Do::Nothing, Do::Nothing);
    let run = |dir| Run::new(("x", b"y"), nothing, dir).patience(unanswered());
    let (left, right) = thread::scope(|s| {
        let left = s.spawn(|| run(&trap).go(&mac, &fake_phone));
        let right = s.spawn(|| run(&dir).go(&fake_mac, &phone));
        (left.join().unwrap(), right.join().unwrap())
    });
    assert_ne!(left.sender[0], right.receiver[0]);
    assert_eq!(
        right.receiver.len(),
        1,
        "no offer before the digits are confirmed"
    );
    assert_eq!((names(&trap), names(&dir)), (vec![], vec![]));
}

#[test]
fn the_line_shows_nothing_of_the_file() {
    struct Ear(Box<dyn Write + Send>, Arc<Mutex<Vec<u8>>>);
    impl Write for Ear {
        fn write(&mut self, buf: &[u8]) -> io::Result<usize> {
            self.1.lock().unwrap().extend_from_slice(buf);
            self.0.write_all(buf)?;
            Ok(buf.len())
        }

        fn flush(&mut self) -> io::Result<()> {
            Ok(())
        }
    }
    let heard = Arc::new(Mutex::new(Vec::new()));
    let (dir, secret) = (folder(), b"nobody else reads this sentence".repeat(20));
    let mut run = Run::new(("geheim.txt", &secret), (Do::Yes, Do::Yes), &dir);
    run.links.0.writer = Box::new(Ear(run.links.0.writer, heard.clone()));
    assert!(run.go(&App::new("Mac"), &App::new("Handy")).got.is_ok());
    let heard = heard.lock().unwrap();
    assert!(heard.len() > secret.len());
    for part in [&b"nobody else"[..], b"geheim", b"Mac"] {
        assert!(!heard.windows(part.len()).any(|w| w == part));
    }
}

const LOOPBACK: Lan = Lan {
    mine: || vec![Ipv4Addr::LOCALHOST],
    allowed: Ipv4Addr::is_loopback,
};

/// Like two networks: the other side's address leads nowhere.
const APART: Lan = Lan {
    mine: || vec![Ipv4Addr::LOCALHOST],
    allowed: |_| false,
};

/// Counts what a side writes to the line.
struct Count(Box<dyn Write + Send>, Arc<AtomicU64>);

impl Write for Count {
    fn write(&mut self, buf: &[u8]) -> io::Result<usize> {
        self.1.fetch_add(buf.len() as u64, Ordering::SeqCst);
        self.0.write_all(buf)?;
        Ok(buf.len())
    }

    fn flush(&mut self) -> io::Result<()> {
        Ok(())
    }
}

#[test]
fn in_one_network_the_bytes_take_the_lane_and_otherwise_the_line() {
    let data = bytes(3_000_000);
    for (from, to) in [
        ("macos", "android"),
        ("android", "macos"),
        ("macos", "macos"),
    ] {
        for (lan, small) in [(LOOPBACK, true), (APART, false)] {
            let (a, b, dir) = (App::on(from, lan), App::on(to, lan), folder());
            let mut run = Run::new(("x.bin", &data), (Do::Yes, Do::Yes), &dir);
            let line = Arc::new(AtomicU64::new(0));
            run.links.0.writer = Box::new(Count(run.links.0.writer, line.clone()));
            let end = run.go(&a, &b);
            assert_eq!(end.sent.err(), None, "{from} to {to}");
            assert_eq!(fs::read(end.got.unwrap().path).unwrap(), data);
            let line = line.load(Ordering::SeqCst);
            assert_eq!(line < 10_000, small, "{from} to {to}: {line} on the line");
        }
    }
}

#[test]
fn a_cancel_on_the_lane_leaves_no_file() {
    let data = bytes(30_000_000);
    let half = Do::CancelAt(3_000_000);
    for (acts, sent, got) in [
        ((half, Do::Yes), Error::Cancelled, Error::PeerCancelled),
        ((Do::Yes, half), Error::PeerCancelled, Error::Cancelled),
    ] {
        let (a, b) = (App::on("macos", LOOPBACK), App::on("android", LOOPBACK));
        let dir = folder();
        let end = Run::new(("x.bin", &data), acts, &dir).go(&a, &b);
        assert_eq!((end.sent.err(), end.got.err()), (Some(sent), Some(got)));
        assert_eq!(names(&dir), NONE);
    }
}

#[test]
fn a_stranger_in_the_network_does_not_get_the_lane() {
    let (mac, phone, other) = (App::new("Mac"), App::new("Handy"), App::new("x"));
    let key = |app: &App| {
        let (a, b) = pair();
        thread::scope(|s| {
            s.spawn(|| secure::handshake(a.reader, a.writer, &app.identity, &[], true));
            let seen = secure::handshake(b.reader, b.writer, &mac.identity, &[], false);
            seen.unwrap().peer
        })
    };
    let bond = |me: &App, peer, hash: &[u8], sends| Bond {
        identity: me.identity.clone(),
        peer,
        hash: hash.to_vec(),
        sends,
    };
    let (phone_key, mac_key) = (key(&phone), key(&mac));
    let (listener, at) = LOOPBACK.listen().unwrap();
    let until = Instant::now() + Duration::from_secs(5);
    let go = AtomicBool::new(false);
    thread::scope(|s| {
        let mine = bond(&phone, mac_key, b"session", false);
        let lane = s
            .spawn(move || lan::join(Way::Listen(listener), &mine, until, &AtomicBool::new(false)));
        let dial = |bond: Bond| lan::join(LOOPBACK.dial(&at).unwrap(), &bond, until, &go);
        assert!(dial(bond(&other, phone_key, b"session", true)).is_none());
        assert!(dial(bond(&mac, phone_key, b"another session", true)).is_none());
        assert!(dial(bond(&mac, phone_key, b"session", true)).is_some());
        assert!(lane.join().unwrap().is_some());
    });
}

#[test]
fn only_addresses_of_a_local_network_are_dialled() {
    let at = |ip: [u8; 4]| [SocketAddrV4::new(ip.into(), 80)];
    for ip in [[8, 8, 8, 8], [127, 0, 0, 1], [0, 0, 0, 0], [224, 0, 0, 1]] {
        assert!(LAN.dial(&at(ip)).is_none(), "{ip:?}");
    }
    for ip in [[192, 168, 1, 2], [10, 0, 0, 7], [172, 20, 0, 1]] {
        assert!(LAN.dial(&at(ip)).is_some(), "{ip:?}");
    }
}

#[test]
fn a_name_from_outside_stays_a_plain_name() {
    for (raw, clean) in [
        ("SYSTEM.VSB", "SYSTEM.VSB"),
        ("Käse 5.e2spat", "Käse 5.e2spat"),
        ("../../.ssh/authorized_keys", "authorized_keys"),
        ("C:\\Windows\\x.dll", "x.dll"),
        ("a/..", "GELUMPE"),
        ("", "GELUMPE"),
        (".bashrc", "bashrc"),
        ("a:b*c?.wav", "a_b_c_.wav"),
        ("con.txt", "_con.txt"),
        ("COM1", "_COM1"),
        ("common.wav", "common.wav"),
        ("com¹.txt", "_com¹.txt"),
        ("NUL.tar.gz", "_NUL.tar.gz"),
        ("take.wav. . ", "take.wav"),
        ("line\nbreak\0.txt", "linebreak.txt"),
        ("take\u{202e}vaw.exe", "takevaw.exe"),
    ] {
        assert_eq!(clean_name(raw), clean, "{raw:?}");
    }
    let long = clean_name(&format!("{}.VSB", "ü".repeat(500)));
    assert!(long.ends_with(".VSB") && long.len() < 200);
    assert_eq!(clean_label("  Pascals\nHandy\u{202e} "), "PascalsHandy");
}

#[test]
fn an_incoming_file_takes_no_more_than_announced_and_leftovers_go() {
    let dir = folder();
    let mut file = Incoming::begin(&dir, "x", 3).unwrap();
    file.write(b"ab").unwrap();
    assert_eq!(names(&dir).len(), 1);
    assert!(file.write(b"cd").is_err());
    drop(file);
    let mut short = Incoming::begin(&dir, "x", 3).unwrap();
    short.write(b"ab").unwrap();
    assert!(short.finish(&[0; 32]).is_err());
    assert_eq!(names(&dir), NONE);
    for name in [".gelumpe-00112233aabbccdd.part", ".gelumpe-notes.part"] {
        fs::write(dir.join(name), b"x").unwrap();
    }
    sweep(&dir);
    assert_eq!(
        names(&dir),
        [".gelumpe-notes.part"],
        "only its own leftovers"
    );
}

#[test]
fn the_book_outlives_the_app() {
    let path = folder().join("peers.json");
    let peer = Peer {
        key: [7; 32],
        name: "Handy".into(),
        platform: "android".into(),
        steers: true,
    };
    Book::load(Some(path.clone())).remember(&peer).unwrap();
    let book = Book::load(Some(path.clone()));
    assert_eq!(book.list(), std::slice::from_ref(&peer));
    book.forget(&peer.key).unwrap();
    assert!(Book::load(Some(path)).list().is_empty());
}

#[test]
fn the_digits_depend_on_the_connection_and_both_shares() {
    let (one, two) = (secure::share().unwrap(), secure::share().unwrap());
    assert_ne!(secure::commitment(&one), secure::commitment(&two));
    let code = secure::code(b"h", &one, &two);
    assert_eq!(code.len(), 6);
    assert_ne!(code, secure::code(b"g", &one, &two));
    assert_ne!(code, secure::code(b"h", &two, &one));
}

/// One side of a steering session in the test.
struct Seat {
    remote: Remote,
    heard: Mutex<Vec<String>>,
    started: AtomicBool,
}

impl Seat {
    fn new(remote: Remote) -> Self {
        Self {
            remote,
            heard: Mutex::default(),
            started: AtomicBool::new(false),
        }
    }

    fn has_heard(&self, text: &str) -> bool {
        self.heard.lock().unwrap().iter().any(|t| t == text)
    }
}

fn soon(what: impl Fn() -> bool) -> bool {
    let end = Instant::now() + Duration::from_secs(5);
    while Instant::now() < end {
        if what() {
            return true;
        }
        thread::sleep(Duration::from_millis(5));
    }
    false
}

struct Steered {
    phone: Error,
    mac: Error,
    phone_saw: Vec<String>,
    mac_saw: Vec<String>,
}

/// The phone asks to steer; `play` runs once both sides have started.
fn steering(
    links: (Link, Link),
    (phone, mac): (&App, &App),
    acts: (Do, Do),
    open: bool,
    play: impl Fn(&Seat, &Seat) + Sync,
) -> Steered {
    let (line_a, remote_a) = Line::new(links.0, &QUICK);
    let (line_b, remote_b) = Line::new(links.1, &QUICK);
    let screen = |remote: &Remote, act| Screen {
        remote: remote.clone(),
        act,
        seen: Arc::default(),
        written: Arc::default(),
    };
    let (left, right) = (screen(&remote_a, acts.0), screen(&remote_b, acts.1));
    let (seen_a, seen_b) = (left.seen.clone(), right.seen.clone());
    let (a, b) = (Seat::new(remote_a), Seat::new(remote_b));
    let over = AtomicBool::new(false);
    let (phone_end, mac_end) = thread::scope(|scope| {
        let (a, b, play, over) = (&a, &b, &play, &over);
        scope.spawn(move || {
            let on = |s: &Seat| s.started.load(Ordering::SeqCst);
            if soon(|| over.load(Ordering::SeqCst) || (on(a) && on(b))) && on(a) && on(b) {
                play(a, b);
            }
        });
        let host = scope.spawn(move || {
            let started = |_: &Peer| b.started.store(true, Ordering::SeqCst);
            let deliver = |text| b.heard.lock().unwrap().push(text);
            let pages = Pages {
                started: &started,
                deliver: &deliver,
            };
            let allowed = Allowed {
                files: None,
                steering: open.then_some(&pages),
            };
            receive(line_b, &mac.me(QUICK), false, allowed, &right).unwrap_err()
        });
        let started = |_: &Peer| a.started.store(true, Ordering::SeqCst);
        let deliver = |text| a.heard.lock().unwrap().push(text);
        let pages = Pages {
            started: &started,
            deliver: &deliver,
        };
        let phone_end = steer(line_a, &phone.me(QUICK), true, &left, &pages);
        let mac_end = host.join().unwrap();
        over.store(true, Ordering::SeqCst);
        (phone_end, mac_end)
    });
    let (phone_saw, mac_saw) = (
        seen_a.lock().unwrap().clone(),
        seen_b.lock().unwrap().clone(),
    );
    Steered {
        phone: phone_end,
        mac: mac_end,
        phone_saw,
        mac_saw,
    }
}

const YES: (Do, Do) = (Do::Yes, Do::Yes);

#[test]
fn a_phone_steers_and_is_asked_about_only_once() {
    let (phone, mac) = (App::new("Handy"), App::new("Mac"));
    let first = steering(pair(), (&phone, &mac), YES, true, |a, b| {
        assert!(a.remote.pass("press".into()));
        assert!(soon(|| b.has_heard("press")));
        assert!(b.remote.pass("picture".into()));
        assert!(soon(|| a.has_heard("picture")));
        a.remote.cancel();
    });
    assert_eq!(
        (first.phone, first.mac),
        (Error::Cancelled, Error::PeerCancelled)
    );
    assert!(first.phone_saw[0].starts_with("code "));
    assert_eq!(first.phone_saw[0], first.mac_saw[0]);
    assert_eq!(first.mac_saw[1], "Handy wants to steer");

    let again = steering(pair(), (&phone, &mac), YES, true, |_, b| b.remote.cancel());
    assert_eq!(
        (again.phone, again.mac),
        (Error::PeerCancelled, Error::Cancelled)
    );
    assert_eq!(again.mac_saw, ["known"]);
}

#[test]
fn a_known_app_that_only_sent_files_has_to_be_allowed_and_a_file_later_keeps_that() {
    let (phone, mac, dir) = (App::new("Handy"), App::new("Mac"), folder());
    let file = || {
        Run::new(("1", b"1"), YES, &dir)
            .go(&phone, &mac)
            .got
            .unwrap()
    };
    file();
    let first = steering(pair(), (&phone, &mac), YES, true, |a, _| a.remote.cancel());
    assert_eq!(first.mac_saw, ["known", "Handy wants to steer"]);
    file();
    let again = steering(pair(), (&phone, &mac), YES, true, |a, _| a.remote.cancel());
    assert_eq!(again.mac_saw, ["known"]);
}

#[test]
fn nobody_steers_without_a_yes_or_with_the_switch_off() {
    let (phone, mac) = (App::new("Handy"), App::new("Mac"));
    let never = |_: &Seat, _: &Seat| panic!("started");
    let no = steering(pair(), (&phone, &mac), (Do::Yes, Do::No), true, never);
    assert_eq!((no.phone, no.mac), (Error::Declined, Error::Declined));
    let off = steering(pair(), (&phone, &mac), YES, false, never);
    assert_eq!((off.phone, off.mac), (Error::Declined, Error::Declined));
    assert_eq!(off.mac_saw.len(), 1, "nobody is asked");
    assert!(mac.book.list().is_empty() && phone.book.list().is_empty());
}

#[test]
fn a_file_is_declined_where_only_steering_is_open() {
    let (phone, mac) = (App::new("Handy"), App::new("Mac"));
    let (link_a, link_b) = pair();
    let (line_a, remote_a) = Line::new(link_a, &QUICK);
    let (line_b, remote_b) = Line::new(link_b, &QUICK);
    let screen = |remote| Screen {
        remote,
        act: Do::Yes,
        seen: Arc::default(),
        written: Arc::default(),
    };
    let (left, right) = (screen(remote_a), screen(remote_b));
    let (sent, got) = thread::scope(|scope| {
        let get = scope.spawn(|| {
            let nothing = Allowed {
                files: None,
                steering: None,
            };
            receive(line_b, &mac.me(QUICK), false, nothing, &right).err()
        });
        let file = Outgoing {
            name: "1",
            size: 1,
            bytes: &mut &b"1"[..],
        };
        let sent = send(line_a, &phone.me(QUICK), true, file, &left).err();
        (sent, get.join().unwrap())
    });
    assert_eq!((sent, got), (Some(Error::Declined), Some(Error::Declined)));
}

#[test]
fn a_quiet_session_stays_up_and_a_text_that_is_too_long_is_refused() {
    let (phone, mac) = (App::new("Handy"), App::new("Mac"));
    let end = steering(pair(), (&phone, &mac), YES, true, |a, b| {
        thread::sleep(QUICK.step + QUICK.alive * 3);
        assert!(!a.remote.pass("x".repeat(secure::FRAME)));
        assert!(a.remote.pass("x".repeat(secure::FRAME - 1)));
        assert!(a.remote.pass("press".into()));
        assert!(soon(|| b.has_heard("press")));
        a.remote.cancel();
    });
    assert_eq!(
        (end.phone, end.mac),
        (Error::Cancelled, Error::PeerCancelled)
    );
}

/// Swallows everything once the flag is up, like a phone that has walked out of reach.
struct OutOfReach(Box<dyn Write + Send>, Arc<AtomicBool>);

impl Write for OutOfReach {
    fn write(&mut self, buf: &[u8]) -> io::Result<usize> {
        if self.1.load(Ordering::SeqCst) {
            return Ok(buf.len());
        }
        self.0.write(buf)
    }

    fn flush(&mut self) -> io::Result<()> {
        self.0.flush()
    }
}

#[test]
fn a_phone_out_of_reach_ends_the_session_soon() {
    let (phone, mac) = (App::new("Handy"), App::new("Mac"));
    let (mut left, right) = pair();
    let away = Arc::new(AtomicBool::new(false));
    left.writer = Box::new(OutOfReach(left.writer, away.clone()));
    let gone = Mutex::new(None);
    let end = steering((left, right), (&phone, &mac), YES, true, |_, _| {
        away.store(true, Ordering::SeqCst);
        *gone.lock().unwrap() = Some(Instant::now());
    });
    assert_eq!(end.mac, Error::Silent);
    assert_eq!(end.phone, Error::Lost);
    let took = gone.lock().unwrap().unwrap().elapsed();
    assert!(took < QUICK.step, "{took:?}");
}
