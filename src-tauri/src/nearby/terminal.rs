//! `kuhlers-gelumpe senden <file> [device]`: sends a file from the terminal to an app that is already known here.
//! The system gives Bluetooth to the app and not to the terminal, so the command does not send itself: it puts the file into a
//! folder of its own and starts the app with it. A running app takes that over (single instance) and writes how it goes into the
//! folder's report.

use std::ffi::OsStr;
use std::fs::{self, File, OpenOptions};
use std::io::Write;
use std::path::{Path, PathBuf};
use std::process::{Command, Stdio};
use std::sync::Arc;
use std::thread;
use std::time::{Duration, Instant, SystemTime};

use serde::{Deserialize, Serialize};
use tauri::{AppHandle, Manager};

use super::commands::{word, Nearby, Step};
use super::inbox::clean_name;
use super::radio::{Found, Look, SUPPORTED};
use super::session::Patience;

const SEND: &str = "senden";
/// Tells the app which folder a command has left for it.
const HANDED: &str = "--senden-aus";
const FILE: &str = "file";
const REPORT: &str = "report";
const USAGE: &str = "Aufruf: kuhlers-gelumpe senden <Datei> [Name des Geräts]";

const POLL: Duration = Duration::from_millis(200);
/// Until the app has started and answers.
const START: Duration = Duration::from_secs(30);
const SEARCH: Duration = Duration::from_secs(20);
/// After the first device has shown up: others in reach need a moment longer, and so does a name.
const SETTLE: Duration = Duration::from_secs(3);

/// One line of the report.
#[derive(Serialize, Deserialize, Debug, Clone, PartialEq)]
enum News {
    Searching,
    Asked(String),
    Moving(u64),
    Sent(String),
    Failed(String),
}

/// Runs the command and gives its exit code; None when the app was started for something else.
pub fn command(args: &[String]) -> Option<i32> {
    let [_, first, rest @ ..] = args else {
        return None;
    };
    if first != SEND {
        return None;
    }
    let (file, device) = match rest {
        [file] => (file, None),
        [file, device] => (file, Some(device.as_str())),
        _ => {
            eprintln!("{USAGE}");
            return Some(2);
        }
    };
    match hand_over(Path::new(file), device) {
        Ok(peer) => {
            println!("Gesendet an {peer}.");
            Some(0)
        }
        Err(why) => {
            eprintln!("{why}");
            Some(1)
        }
    }
}

fn hand_over(file: &Path, device: Option<&str>) -> Result<String, String> {
    if !SUPPORTED {
        return Err("Dateien senden geht auf diesem System nicht.".into());
    }
    let name = file.file_name().filter(|_| file.is_file());
    let name = name.ok_or_else(|| format!("{} ist keine Datei.", file.display()))?;
    let folder = Folder::with(file, name).map_err(|e| format!("{}: {e}", file.display()))?;
    start_app(&folder.0, device).map_err(|e| format!("GELUMPE startet nicht: {e}"))?;
    let patience = Patience::default();
    follow(
        &folder.0.join(REPORT),
        START,
        patience.person + patience.step,
        |line| println!("{line}"),
    )
}

/// Holds a copy of the file, which the app can read without asking for the person's folders. Goes with the command.
struct Folder(PathBuf);

impl Folder {
    fn with(file: &Path, name: &OsStr) -> std::io::Result<Self> {
        let now = SystemTime::now().duration_since(SystemTime::UNIX_EPOCH);
        let stamp = now.unwrap_or_default().as_nanos();
        let path = std::env::temp_dir().join(format!("gelumpe-{}-{stamp}", std::process::id()));
        #[cfg_attr(not(unix), allow(unused_mut))]
        let mut builder = fs::DirBuilder::new();
        #[cfg(unix)]
        std::os::unix::fs::DirBuilderExt::mode(&mut builder, 0o700);
        builder.create(&path)?;
        let folder = Self(path);
        fs::create_dir(folder.0.join(FILE))?;
        fs::copy(file, folder.0.join(FILE).join(name))?;
        Ok(folder)
    }
}

impl Drop for Folder {
    fn drop(&mut self) {
        let _ = fs::remove_dir_all(&self.0);
    }
}

fn start_app(folder: &Path, device: Option<&str>) -> std::io::Result<()> {
    let program = std::env::current_exe()?.canonicalize()?;
    let bundle = program
        .ancestors()
        .find(|p| p.extension().is_some_and(|e| e == "app"));
    let mut start = match bundle {
        // Started from here, the app would run with the terminal's permissions instead of its own.
        Some(bundle) if cfg!(target_os = "macos") => {
            let mut open = Command::new("/usr/bin/open");
            open.args(["-n", "-g"]).arg(bundle).arg("--args");
            open
        }
        _ => Command::new(std::env::var_os("APPIMAGE").map_or(program, PathBuf::from)),
    };
    start.arg(HANDED).arg(folder).args(device);
    start.stdin(Stdio::null()).stdout(Stdio::null());
    start.stderr(Stdio::null()).spawn().map(|_| ())
}

/// Reads the report to its end and gives the name of the device that has the file now.
fn follow(
    report: &Path,
    start: Duration,
    pause: Duration,
    say: impl Fn(String),
) -> Result<String, String> {
    let (mut read, mut heard) = (0, Instant::now());
    let mut tenth = 0;
    loop {
        let text = fs::read_to_string(report).unwrap_or_default();
        // A line without its end is still being written.
        let whole = &text[..text.rfind('\n').map_or(0, |end| end + 1)];
        for line in whole.lines().skip(read) {
            (read, heard) = (read + 1, Instant::now());
            match serde_json::from_str(line).map_err(|e| e.to_string())? {
                News::Searching => say("Suche das Gerät.".into()),
                News::Asked(peer) => say(format!("Warte, bis {peer} die Datei annimmt.")),
                News::Moving(percent) if percent / 10 > tenth => {
                    tenth = percent / 10;
                    say(format!("{percent} %"));
                }
                News::Moving(_) => {}
                News::Sent(peer) => return Ok(peer),
                News::Failed(why) => return Err(why),
            }
        }
        if heard.elapsed() > if read == 0 { start } else { pause } {
            return Err(
                "GELUMPE antwortet nicht. Beende die App und versuch es noch einmal.".into(),
            );
        }
        thread::sleep(POLL);
    }
}

/// The app's side: sends what a command has left. False when these arguments are not from a command.
pub fn take(app: &AppHandle, args: &[String]) -> bool {
    let Some(at) = args.iter().position(|a| a == HANDED) else {
        return false;
    };
    let Some(folder) = args.get(at + 1).map(PathBuf::from) else {
        return false;
    };
    let device = args.get(at + 2).cloned();
    let app = app.clone();
    thread::spawn(move || {
        let report = OpenOptions::new()
            .create(true)
            .append(true)
            .open(folder.join(REPORT));
        let Ok(mut report) = report else {
            return;
        };
        let end = match send(&app, &folder, device.as_deref(), &mut report) {
            Ok(peer) => News::Sent(peer),
            Err(why) => News::Failed(why),
        };
        tell(&mut report, &end);
    });
    true
}

/// A command that has gone reads no report, so a failed write changes nothing.
fn tell(report: &mut File, news: &News) {
    if let Ok(mut line) = serde_json::to_string(news) {
        line.push('\n');
        let _ = report.write_all(line.as_bytes());
    }
}

fn send(
    app: &AppHandle,
    folder: &Path,
    device: Option<&str>,
    report: &mut File,
) -> Result<String, String> {
    let nearby = app.state::<Nearby>();
    let file = fs::read_dir(folder.join(FILE)).map_err(|e| e.to_string())?;
    let file = file.flatten().next().ok_or_else(|| reason("file"))?;
    let name = clean_name(&file.file_name().to_string_lossy());
    let bytes = fs::read(file.path()).map_err(|e| e.to_string())?;
    tell(report, &News::Searching);
    let look = {
        let _radio = nearby.radio.lock().expect("radio");
        let open = nearby.look.lock().expect("look").clone();
        match open {
            Some(look) => look,
            None => Arc::new(Look::start().map_err(|t| reason(word(&t)))?),
        }
    };
    let found = find(|| look.seen(), device, SEARCH, SETTLE)?;
    let number = nearby
        .send_to(app, look, found.id, name, bytes)
        .map_err(|why| reason(&why))?;

    let desk = &nearby.desk;
    let (mut last, mut unknown) = (None, false);
    loop {
        let (now, transfer) = desk.transfer.lock().expect("transfer").clone();
        let Some(t) = transfer.filter(|_| now == number) else {
            return Err(reason("cancelled"));
        };
        let news = match t.step {
            // Nobody compares digits at a terminal.
            Step::Code if !unknown => {
                unknown = true;
                if let Some(remote) = &*desk.remote.lock().expect("remote") {
                    remote.answer(false);
                }
                None
            }
            Step::Waiting => Some(News::Asked(t.peer.clone())),
            Step::Moving => Some(News::Moving(t.done * 100 / t.size.max(1))),
            Step::Done | Step::Failed => {
                desk.clear(number);
                let why = if unknown {
                    "unknown"
                } else {
                    t.why.unwrap_or("radio")
                };
                return if t.step == Step::Done {
                    Ok(t.peer)
                } else {
                    Err(reason(why))
                };
            }
            _ => None,
        };
        if news.is_some() && news != last {
            news.iter().for_each(|n| tell(report, n));
            last = news;
        }
        thread::sleep(POLL);
    }
}

/// The device whose name contains `wanted`, or the only one in reach.
fn find(
    seen: impl Fn() -> Vec<Found>,
    wanted: Option<&str>,
    search: Duration,
    settle: Duration,
) -> Result<Found, String> {
    let wanted = wanted.unwrap_or_default().to_lowercase();
    let started = Instant::now();
    let mut first = None;
    loop {
        let mut fits = seen();
        fits.retain(|f| f.name.to_lowercase().contains(&wanted));
        if !fits.is_empty() && first.get_or_insert_with(Instant::now).elapsed() >= settle {
            if fits.len() == 1 {
                return Ok(fits.remove(0));
            }
            let names: Vec<_> = fits.iter().map(|f| f.name.as_str()).collect();
            let names = names.join(", ");
            return Err(format!("Mehrere Geräte in der Nähe: {names}. {USAGE}"));
        }
        if first.is_none() && started.elapsed() >= search {
            return Err(reason("nobody"));
        }
        thread::sleep(POLL.min(settle));
    }
}

/// What went wrong, by the words of `Transfer::why`.
fn reason(word: &str) -> String {
    match word {
        "nobody" => "Kein Gerät gefunden. Öffne dort GELUMPE und schalte in den Einstellungen \"Dateien empfangen\" ein.",
        "unknown" => "Dieses Gerät ist noch nicht bestätigt. Schick ihm die erste Datei in der App und vergleiche dort die Ziffern.",
        "off" => "Bluetooth ist aus, oder GELUMPE darf es nicht benutzen.",
        "gone" => "Das Gerät ist nicht mehr in Reichweite.",
        "declined" => "Das Gerät hat die Datei nicht angenommen.",
        "cancelled" | "peerCancelled" => "Das Senden wurde abgebrochen.",
        "busy" => "GELUMPE überträgt gerade etwas anderes.",
        "tooLarge" => "Die Datei ist zu groß.",
        "disk" => "Das Gerät konnte die Datei nicht speichern.",
        "file" => "Die Datei ließ sich nicht lesen.",
        "silent" => "Das Gerät hat nicht geantwortet.",
        _ => "Die Verbindung ist abgerissen.",
    }
    .into()
}

#[cfg(test)]
mod tests {
    use super::*;

    const NOW: Duration = Duration::ZERO;

    fn args(list: &[&str]) -> Vec<String> {
        list.iter().map(|a| a.to_string()).collect()
    }

    fn found(names: &[&str]) -> Vec<Found> {
        let one = |n: &&str| Found {
            id: format!("id of {n}"),
            name: n.to_string(),
        };
        names.iter().map(one).collect()
    }

    #[test]
    fn only_the_send_word_makes_it_a_command() {
        assert_eq!(command(&args(&["app"])), None);
        assert_eq!(command(&args(&["app", HANDED, "/folder"])), None);
        assert_eq!(command(&args(&["app", SEND])), Some(2));
        assert_eq!(command(&args(&["app", SEND, "/no/such/file"])), Some(1));
    }

    #[test]
    fn a_device_is_found_by_part_of_its_name_and_never_guessed() {
        let two = || found(&["Galaxy S26 Ultra", "MacBook"]);
        let id = |wanted| find(two, wanted, NOW, NOW).map(|f| f.id);
        assert_eq!(id(Some("galaxy")).unwrap(), "id of Galaxy S26 Ultra");
        assert!(id(None).unwrap_err().contains("Galaxy S26 Ultra, MacBook"));
        assert_eq!(id(Some("pixel")).unwrap_err(), reason("nobody"));
        let one = find(|| found(&["MacBook"]), None, NOW, NOW).unwrap();
        assert_eq!(one.name, "MacBook");
    }

    #[test]
    fn the_command_hears_the_report_to_its_end() {
        let file = std::env::temp_dir().join(format!("gelumpe-test-{}.txt", std::process::id()));
        fs::write(&file, "made up").unwrap();
        let folder = Folder::with(&file, OsStr::new("made up.txt")).unwrap();
        fs::remove_file(&file).unwrap();
        let copy = folder.0.join(FILE).join("made up.txt");
        assert_eq!(fs::read_to_string(copy).unwrap(), "made up");

        let path = folder.0.join(REPORT);
        let writer = path.clone();
        let app = thread::spawn(move || {
            let mut report = File::create(writer).unwrap();
            tell(&mut report, &News::Asked("Handy".into()));
            thread::sleep(POLL * 2);
            for percent in [4, 12, 15, 100] {
                tell(&mut report, &News::Moving(percent));
            }
            tell(&mut report, &News::Sent("Handy".into()));
        });
        let said = std::cell::RefCell::new(vec![]);
        let long = Duration::from_secs(10);
        let end = follow(&path, long, long, |line| said.borrow_mut().push(line));
        app.join().unwrap();
        assert_eq!(end.unwrap(), "Handy");
        let lines = ["Warte, bis Handy die Datei annimmt.", "12 %", "100 %"];
        assert_eq!(*said.borrow(), lines);

        let gone = folder.0.clone();
        drop(folder);
        assert!(!gone.exists());
        assert!(follow(&path, NOW, long, |_| {}).is_err());
    }
}
