//! What the page can ask for (site/app/nearby.mjs). It reads one state again and again and draws it; at most one file is
//! on its way at a time.

use std::fs;
use std::io::{self, Write};
use std::path::{Path, PathBuf};
use std::sync::atomic::{AtomicBool, Ordering};
use std::sync::{Arc, Mutex, OnceLock};
use std::thread;

use serde::Serialize;
use tauri::ipc::{Channel, Request};
use tauri::{AppHandle, Manager, State, WebviewWindow};

use super::inbox::{clean_name, sweep};
use super::lan::LAN;
use super::radio::{Door, Found, Look, Trouble, SUPPORTED};
use super::secure::{Identity, Link};
use super::session::{
    receive, send, Allowed, Book, Line, Me, Outgoing, Patience, Peer, ReceiverScreen, Remote,
    SenderScreen,
};
use super::steer::{steer, Pages};
use crate::midi::trusted_origin;
use crate::open_file::sent_file;

/// Where a transfer stands; the page picks its text by it.
#[derive(Serialize, Debug, Clone, Copy, PartialEq)]
#[serde(rename_all = "lowercase")]
pub enum Step {
    Connecting,
    /// The person compares the digits: the sender answers, the receiver waits for the offer.
    Code,
    /// The other side is asked.
    Waiting,
    /// This side is asked whether it wants the file.
    Offer,
    Moving,
    /// This side is asked whether the other app may steer the device here.
    Allow,
    /// One app steers the device at the other.
    Steering,
    Done,
    Failed,
}

#[derive(Serialize, Debug, Clone)]
#[serde(rename_all = "camelCase")]
pub struct Transfer {
    /// This side has started it.
    pub sends: bool,
    /// No file: one app steers the device at the other.
    pub steers: bool,
    pub step: Step,
    pub peer: String,
    pub platform: String,
    pub code: Option<String>,
    pub name: String,
    pub size: u64,
    pub done: u64,
    /// Error::word, or a word for the radio: "off", "gone", "radio".
    pub why: Option<&'static str>,
}

impl Transfer {
    fn new(sends: bool, name: &str, size: u64) -> Self {
        Self {
            sends,
            steers: false,
            step: Step::Connecting,
            peer: String::new(),
            platform: String::new(),
            code: None,
            name: name.into(),
            size,
            done: 0,
            why: None,
        }
    }
}

#[derive(Serialize)]
pub struct Shown {
    supported: bool,
    /// Other apps in reach; None while this one does not look.
    found: Option<Vec<Found>>,
    receiving: bool,
    /// Known apps may steer the device at this computer.
    hosting: bool,
    transfer: Option<Transfer>,
}

/// The running or last transfer.
#[derive(Default)]
pub(super) struct Desk {
    pub(super) transfer: Mutex<(u64, Option<Transfer>)>,
    pub(super) remote: Mutex<Option<Remote>>,
    /// The page's ear for what the other side's page says.
    page: Mutex<Option<Channel<String>>>,
}

/// One transfer's hold on the desk. What it reports counts only until the person has called it off.
struct Run {
    desk: Arc<Desk>,
    number: u64,
}

fn running(transfer: &Option<Transfer>) -> bool {
    let ended = |t: &Transfer| matches!(t.step, Step::Done | Step::Failed);
    transfer.as_ref().is_some_and(|t| !ended(t))
}

impl Run {
    /// None while another file is on its way.
    fn begin(desk: &Arc<Desk>, transfer: Transfer) -> Option<Self> {
        let mut now = desk.transfer.lock().expect("transfer");
        if running(&now.1) {
            return None;
        }
        *now = (now.0 + 1, Some(transfer));
        Some(Self {
            desk: desk.clone(),
            number: now.0,
        })
    }

    /// The line, ready to be called off; None if that has happened while it was opened.
    fn connected(&self, link: Link, patience: &Patience) -> Option<Line> {
        let now = self.desk.transfer.lock().expect("transfer");
        if now.0 != self.number || !running(&now.1) {
            (link.close)();
            return None;
        }
        let (line, remote) = Line::new(link, patience);
        *self.desk.remote.lock().expect("remote") = Some(remote);
        Some(line)
    }

    fn change(&self, work: impl FnOnce(&mut Transfer)) {
        let mut now = self.desk.transfer.lock().expect("transfer");
        if now.0 != self.number {
            return;
        }
        if let Some(t) = now.1.as_mut() {
            work(t);
        }
    }

    fn step(&self, step: Step, peer: &Peer) {
        self.change(|t| {
            t.step = step;
            t.peer = peer.name.clone();
            t.platform = peer.platform.clone();
        });
    }

    fn moved(&self, done: u64) {
        self.change(|t| {
            t.step = Step::Moving;
            t.done = done;
        });
    }

    /// Done, under the name the file has now, or why not.
    fn end(&self, result: Result<String, &'static str>) {
        *self.desk.remote.lock().expect("remote") = None;
        self.change(|t| match result {
            Ok(name) => {
                t.step = Step::Done;
                t.name = name;
            }
            Err(why) => {
                t.step = Step::Failed;
                t.why = Some(why);
            }
        });
    }
}

impl Desk {
    /// Takes transfer `number` from the screen.
    #[cfg(desktop)]
    pub(super) fn clear(&self, number: u64) {
        let mut now = self.transfer.lock().expect("transfer");
        if now.0 == number {
            now.1 = None;
        }
    }

    /// What a steering session gives to the page. A page that is gone hears nothing.
    fn deliver(&self, text: String) {
        if let Some(page) = &*self.page.lock().expect("page") {
            let _ = page.send(text);
        }
    }
}

struct Screen<'a>(&'a Run);

impl SenderScreen for Screen<'_> {
    fn code(&self, peer: &Peer, code: &str) {
        self.0.change(|t| t.code = Some(code.into()));
        self.0.step(Step::Code, peer);
    }

    fn waiting(&self, peer: &Peer) {
        self.0.step(Step::Waiting, peer);
    }

    fn progress(&self, done: u64, _: u64) {
        self.0.moved(done);
    }
}

impl ReceiverScreen for Screen<'_> {
    fn knock(&self, peer: &Peer, code: Option<&str>) {
        self.0.change(|t| t.code = code.map(Into::into));
        self.0.step(Step::Code, peer);
    }

    fn offer(&self, peer: &Peer, name: &str, size: u64) {
        self.0.change(|t| {
            t.name = name.into();
            t.size = size;
        });
        self.0.step(Step::Offer, peer);
    }

    fn steer(&self, peer: &Peer) {
        self.0.change(|t| t.steers = true);
        self.0.step(Step::Allow, peer);
    }

    fn progress(&self, done: u64, _: u64) {
        self.0.moved(done);
    }
}

/// Who this app is for others, kept in its data folder.
struct Own {
    identity: Identity,
    book: Book,
    name: String,
}

impl Own {
    fn load(dir: &Path) -> io::Result<Self> {
        fs::create_dir_all(dir)?;
        let path = dir.join("nearby.key");
        let saved = fs::read(&path).ok();
        let identity = match saved.as_deref().and_then(Identity::from_bytes) {
            Some(identity) => identity,
            None => {
                let identity = Identity::new()?;
                write_private(&path, &identity.private)?;
                identity
            }
        };
        Ok(Self {
            identity,
            book: Book::load(Some(dir.join("nearby.json"))),
            name: device_name(),
        })
    }

    fn me(&self) -> Me<'_> {
        Me {
            identity: &self.identity,
            name: &self.name,
            platform: std::env::consts::OS,
            book: &self.book,
            lan: Some(LAN),
            patience: Patience::default(),
        }
    }
}

fn write_private(path: &Path, bytes: &[u8]) -> io::Result<()> {
    let mut options = fs::OpenOptions::new();
    options.write(true).create(true).truncate(true);
    #[cfg(unix)]
    std::os::unix::fs::OpenOptionsExt::mode(&mut options, 0o600);
    options.open(path)?.write_all(bytes)
}

/// The name the person has given this device.
fn device_name() -> String {
    #[cfg(target_os = "android")]
    let name = super::radio::android::device_name();
    #[cfg(target_os = "macos")]
    let name = std::process::Command::new("/usr/sbin/scutil")
        .args(["--get", "ComputerName"])
        .output()
        .ok()
        .and_then(|o| String::from_utf8(o.stdout).ok());
    #[cfg(windows)]
    let name = std::env::var("COMPUTERNAME").ok();
    #[cfg(target_os = "linux")]
    let name = fs::read_to_string("/proc/sys/kernel/hostname").ok();
    name.map(|n| n.trim().to_string())
        .filter(|n| !n.is_empty())
        .unwrap_or_else(|| "GELUMPE".into())
}

#[derive(Default)]
pub struct Nearby {
    own: OnceLock<Arc<Own>>,
    /// Held while the radio starts, which can take as long as a person needs for a permission. The state never waits for it.
    pub(super) radio: Mutex<()>,
    pub(super) look: Mutex<Option<Arc<Look>>>,
    door: Mutex<Option<Door>>,
    /// What others may do at the open door.
    files: Arc<AtomicBool>,
    steering: Arc<AtomicBool>,
    pub(super) desk: Arc<Desk>,
    /// The last received file.
    kept: Arc<Mutex<Option<PathBuf>>>,
}

impl Nearby {
    fn own(&self, app: &AppHandle) -> Result<Arc<Own>, String> {
        if let Some(own) = self.own.get() {
            return Ok(own.clone());
        }
        let dir = app.path().app_data_dir().map_err(|e| e.to_string())?;
        let own = Own::load(&dir).map_err(|e| e.to_string())?;
        Ok(self.own.get_or_init(|| Arc::new(own)).clone())
    }

    /// Starts sending and gives the number the transfer has on the desk.
    pub(super) fn send_to(
        &self,
        app: &AppHandle,
        look: Arc<Look>,
        id: String,
        name: String,
        bytes: Vec<u8>,
    ) -> Result<u64, String> {
        let own = self.own(app)?;
        let transfer = Transfer::new(true, &name, bytes.len() as u64);
        let run = Run::begin(&self.desk, transfer).ok_or("busy")?;
        let number = run.number;
        thread::spawn(move || {
            let link = match look.dial(&id) {
                Ok(link) => link,
                Err(trouble) => return run.end(Err(word(&trouble))),
            };
            let me = own.me();
            let Some(line) = run.connected(link, &me.patience) else {
                return;
            };
            let file = Outgoing {
                name: &name,
                size: bytes.len() as u64,
                bytes: &mut &bytes[..],
            };
            let sent = send(line, &me, true, file, &Screen(&run));
            run.end(sent.map(|_| name.clone()).map_err(|e| e.word()));
        });
        Ok(number)
    }
}

pub(super) fn word(trouble: &Trouble) -> &'static str {
    match trouble {
        Trouble::Off => "off",
        Trouble::Gone => "gone",
        Trouble::Other(why) => {
            eprintln!("bluetooth: {why}");
            "radio"
        }
    }
}

fn only_main(window: &WebviewWindow) -> Result<(), String> {
    let address = window.url().map_err(|e| e.to_string())?;
    if trusted_origin(window.label(), address.as_str()) {
        return Ok(());
    }
    Err("Nur das lokale Hauptfenster darf Dateien senden.".into())
}

/// The radio waits for the system and for people, so it never runs on the thread of the window.
async fn blocking<T: Send + 'static>(
    app: AppHandle,
    work: impl FnOnce(&AppHandle, &Nearby) -> Result<T, String> + Send + 'static,
) -> Result<T, String> {
    tauri::async_runtime::spawn_blocking(move || work(&app, &app.state::<Nearby>()))
        .await
        .map_err(|e| e.to_string())?
}

#[tauri::command]
pub fn nearby_state(window: WebviewWindow, nearby: State<'_, Nearby>) -> Result<Shown, String> {
    only_main(&window)?;
    let look = nearby.look.lock().expect("look").clone();
    let open = is_open(&nearby.door);
    Ok(Shown {
        supported: SUPPORTED,
        found: look.map(|l| l.seen()),
        receiving: open && nearby.files.load(Ordering::SeqCst),
        hosting: open && nearby.steering.load(Ordering::SeqCst),
        transfer: nearby.desk.transfer.lock().expect("transfer").1.clone(),
    })
}

fn is_open(door: &Mutex<Option<Door>>) -> bool {
    door.lock()
        .expect("door")
        .as_ref()
        .is_some_and(Door::is_open)
}

/// Looks for other apps, or stops it. The error is one of the words of `Transfer::why`.
#[tauri::command]
pub async fn nearby_look(window: WebviewWindow, app: AppHandle, on: bool) -> Result<(), String> {
    only_main(&window)?;
    blocking(app, move |_, nearby| {
        let _radio = nearby.radio.lock().expect("radio");
        let old = nearby.look.lock().expect("look").take();
        drop(old);
        if on {
            let look = Look::start().map_err(|t| word(&t).to_string())?;
            *nearby.look.lock().expect("look") = Some(Arc::new(look));
        }
        Ok(())
    })
    .await
}

/// Lets other apps send files to this one, or stops it.
#[tauri::command]
pub async fn nearby_receive(window: WebviewWindow, app: AppHandle, on: bool) -> Result<(), String> {
    only_main(&window)?;
    blocking(app, move |app, nearby| {
        nearby.files.store(on, Ordering::SeqCst);
        open_door(app, nearby)
    })
    .await
}

/// Lets apps that a person here has allowed steer the device at this computer, or stops it.
#[tauri::command]
pub async fn nearby_host(window: WebviewWindow, app: AppHandle, on: bool) -> Result<(), String> {
    only_main(&window)?;
    blocking(app, move |app, nearby| {
        nearby.steering.store(on, Ordering::SeqCst);
        open_door(app, nearby)
    })
    .await
}

/// Opens the door while others may do something here, and closes it otherwise.
fn open_door(app: &AppHandle, nearby: &Nearby) -> Result<(), String> {
    let _radio = nearby.radio.lock().expect("radio");
    let on = nearby.files.load(Ordering::SeqCst) || nearby.steering.load(Ordering::SeqCst);
    if on && is_open(&nearby.door) {
        return Ok(());
    }
    {
        let _closes_unlocked = nearby.door.lock().expect("door").take();
    }
    if !on {
        return Ok(());
    }
    let own = nearby.own(app)?;
    let dir = incoming_dir(app)?;
    sweep(&dir);
    let (desk, kept, name) = (nearby.desk.clone(), nearby.kept.clone(), own.name.clone());
    let (files, steering) = (nearby.files.clone(), nearby.steering.clone());
    let take = Box::new(move |link: Link| {
        let (own, desk, kept, dir) = (own.clone(), desk.clone(), kept.clone(), dir.clone());
        let files = files.load(Ordering::SeqCst).then_some(dir);
        let steering = steering.load(Ordering::SeqCst);
        thread::spawn(move || take_call(link, &own, &desk, &kept, files.as_deref(), steering));
    });
    let door = Door::open(&name, take).map_err(|t| word(&t).to_string())?;
    *nearby.door.lock().expect("door") = Some(door);
    Ok(())
}

/// The computer's Downloads; on the phone a folder of the app, from where the plugin moves the file.
fn incoming_dir(app: &AppHandle) -> Result<PathBuf, String> {
    #[cfg(target_os = "android")]
    let dir = app.path().app_cache_dir().map(|d| d.join("nearby"));
    #[cfg(not(target_os = "android"))]
    let dir = app.path().download_dir();
    let dir = dir.map_err(|e| e.to_string())?;
    fs::create_dir_all(&dir).map_err(|e| e.to_string())?;
    Ok(dir)
}

/// Keeps the computer from falling asleep by itself while a phone steers it; the display may go dark.
#[cfg(not(windows))]
struct Awake(std::process::Child);

#[cfg(not(windows))]
impl Awake {
    fn hold() -> Option<Self> {
        if !cfg!(target_os = "macos") {
            return None;
        }
        let mut hold = std::process::Command::new("/usr/bin/caffeinate");
        hold.args(["-i", "-w", &std::process::id().to_string()]);
        hold.spawn().ok().map(Self)
    }
}

#[cfg(not(windows))]
impl Drop for Awake {
    fn drop(&mut self) {
        let _ = self.0.kill();
        let _ = self.0.wait();
    }
}

/// Windows ties the state to the thread, so the pointer keeps this on the one that set it.
#[cfg(windows)]
struct Awake(std::marker::PhantomData<*const ()>);

#[cfg(windows)]
impl Awake {
    fn hold() -> Option<Self> {
        use windows::Win32::System::Power::{
            SetThreadExecutionState, ES_CONTINUOUS, ES_SYSTEM_REQUIRED,
        };
        // SAFETY: the call takes flags only.
        let before = unsafe { SetThreadExecutionState(ES_CONTINUOUS | ES_SYSTEM_REQUIRED) };
        (before.0 != 0).then_some(Self(std::marker::PhantomData))
    }
}

#[cfg(windows)]
impl Drop for Awake {
    fn drop(&mut self) {
        use windows::Win32::System::Power::{SetThreadExecutionState, ES_CONTINUOUS};
        // SAFETY: the call takes flags only.
        unsafe { SetThreadExecutionState(ES_CONTINUOUS) };
    }
}

fn take_call(
    link: Link,
    own: &Own,
    desk: &Arc<Desk>,
    kept: &Mutex<Option<PathBuf>>,
    files: Option<&Path>,
    steering: bool,
) {
    let Some(run) = Run::begin(desk, Transfer::new(false, "", 0)) else {
        return (link.close)();
    };
    let me = own.me();
    let Some(line) = run.connected(link, &me.patience) else {
        return;
    };
    let awake = Mutex::new(None);
    let started = |peer: &Peer| {
        *awake.lock().expect("awake") = Awake::hold();
        run.change(|t| t.steers = true);
        run.step(Step::Steering, peer);
    };
    let deliver = |text| desk.deliver(text);
    let pages = Pages {
        started: &started,
        deliver: &deliver,
    };
    let allowed = Allowed {
        files,
        steering: steering.then_some(&pages),
    };
    let got = receive(line, &me, false, allowed, &Screen(&run)).map_err(|e| e.word());
    run.end(got.and_then(|got| {
        let name = settle(&got.path).map_err(|_| "disk")?;
        *kept.lock().expect("kept") = Some(got.path);
        Ok(name)
    }));
}

/// Puts a received file where the person finds it and tells the name it has there.
fn settle(path: &Path) -> io::Result<String> {
    let name = path.file_name().unwrap_or_default().to_string_lossy();
    #[cfg(target_os = "android")]
    {
        super::radio::android::keep(path, &name).map_err(|t| io::Error::other(word(&t)))
    }
    #[cfg(not(target_os = "android"))]
    Ok(name.into_owned())
}

/// Sends the file in the body to the app `x-nearby-id`; everything after that shows up in the state.
#[tauri::command]
pub async fn nearby_send(
    window: WebviewWindow,
    app: AppHandle,
    request: Request<'_>,
) -> Result<(), String> {
    only_main(&window)?;
    let (name, bytes) = sent_file(&request)?;
    let name = clean_name(&name.unwrap_or_default());
    let id = request.headers().get("x-nearby-id");
    let id = id.and_then(|v| v.to_str().ok()).unwrap_or_default();
    let id = id.to_string();
    blocking(app, move |app, nearby| {
        let look = nearby.look.lock().expect("look").clone().ok_or("gone")?;
        nearby.send_to(app, look, id, name, bytes).map(|_| ())
    })
    .await
}

/// Steers the device at the app `id` from here, once a person there has allowed it.
#[tauri::command]
pub async fn nearby_steer(window: WebviewWindow, app: AppHandle, id: String) -> Result<(), String> {
    only_main(&window)?;
    blocking(app, move |app, nearby| {
        let own = nearby.own(app)?;
        let look = nearby.look.lock().expect("look").clone().ok_or("gone")?;
        let desk = nearby.desk.clone();
        let mut transfer = Transfer::new(true, "", 0);
        transfer.steers = true;
        let run = Run::begin(&desk, transfer).ok_or("busy")?;
        thread::spawn(move || {
            let link = match look.dial(&id) {
                Ok(link) => link,
                Err(trouble) => return run.end(Err(word(&trouble))),
            };
            let me = own.me();
            let Some(line) = run.connected(link, &me.patience) else {
                return;
            };
            let started = |peer: &Peer| run.step(Step::Steering, peer);
            let deliver = |text| desk.deliver(text);
            let pages = Pages {
                started: &started,
                deliver: &deliver,
            };
            let ended = steer(line, &me, true, &Screen(&run), &pages);
            run.end(Err(ended.word()));
        });
        Ok(())
    })
    .await
}

/// Where the page hears what the other side's page says while one steers the other.
#[tauri::command]
pub fn nearby_listen(
    window: WebviewWindow,
    nearby: State<'_, Nearby>,
    page: Channel<String>,
) -> Result<(), String> {
    only_main(&window)?;
    *nearby.desk.page.lock().expect("page") = Some(page);
    Ok(())
}

/// Says something to the other side's page; false when the line is behind.
#[tauri::command]
pub fn nearby_pass(
    window: WebviewWindow,
    nearby: State<'_, Nearby>,
    text: String,
) -> Result<bool, String> {
    only_main(&window)?;
    let remote = nearby.desk.remote.lock().expect("remote");
    Ok(remote.as_ref().is_some_and(|r| r.pass(text)))
}

#[tauri::command]
pub fn nearby_answer(
    window: WebviewWindow,
    nearby: State<'_, Nearby>,
    yes: bool,
) -> Result<(), String> {
    only_main(&window)?;
    if let Some(remote) = &*nearby.desk.remote.lock().expect("remote") {
        remote.answer(yes);
    }
    Ok(())
}

/// Calls a running transfer off, and takes an ended one from the screen.
#[tauri::command]
pub fn nearby_close(window: WebviewWindow, nearby: State<'_, Nearby>) -> Result<(), String> {
    only_main(&window)?;
    let mut now = nearby.desk.transfer.lock().expect("transfer");
    if !running(&now.1) {
        now.1 = None;
        return Ok(());
    }
    match &*nearby.desk.remote.lock().expect("remote") {
        Some(remote) => remote.cancel(),
        // Still connecting: the dial ends by itself, and its run no longer counts.
        None => now.1 = None,
    }
    Ok(())
}

/// Shows the last received file in the file manager.
#[cfg(desktop)]
#[tauri::command]
pub fn nearby_show(window: WebviewWindow, nearby: State<'_, Nearby>) -> Result<(), String> {
    use std::process::Command;
    only_main(&window)?;
    let path = nearby.kept.lock().expect("kept").clone().ok_or("gone")?;
    let mut show = if cfg!(target_os = "macos") {
        let mut open = Command::new("open");
        open.arg("-R").arg(&path);
        open
    } else if cfg!(windows) {
        let mut open = Command::new("explorer");
        open.arg("/select,").arg(&path);
        open
    } else {
        let mut open = Command::new("xdg-open");
        open.arg(path.parent().unwrap_or(&path));
        open
    };
    show.spawn().map(|_| ()).map_err(|e| e.to_string())
}

#[cfg(test)]
mod tests {
    use super::*;

    fn step(desk: &Desk) -> Option<Step> {
        desk.transfer.lock().unwrap().1.as_ref().map(|t| t.step)
    }

    #[test]
    fn a_second_file_waits_until_the_first_has_ended() {
        let desk = Arc::new(Desk::default());
        let first = Run::begin(&desk, Transfer::new(true, "a", 1)).unwrap();
        assert!(Run::begin(&desk, Transfer::new(false, "", 0)).is_none());
        first.end(Ok("a".into()));
        assert!(Run::begin(&desk, Transfer::new(false, "", 0)).is_some());
    }

    #[test]
    fn a_transfer_called_off_while_it_connects_says_nothing_later() {
        let desk = Arc::new(Desk::default());
        let old = Run::begin(&desk, Transfer::new(true, "a", 1)).unwrap();
        desk.transfer.lock().unwrap().1 = None;
        old.end(Err("gone"));
        assert_eq!(step(&desk), None);
        let new = Run::begin(&desk, Transfer::new(true, "b", 1)).unwrap();
        old.moved(1);
        old.end(Err("gone"));
        assert_eq!(step(&desk), Some(Step::Connecting));
        new.end(Err("lost"));
        assert_eq!(step(&desk), Some(Step::Failed));
    }
}
