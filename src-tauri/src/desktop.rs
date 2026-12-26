// The app is a window around site/ and two child processes, the emulator services
// of the Electribe 2 (tools/emu/server.py, frozen with PyInstaller into the binary
// `Gelumpe Emulator`) and of the ESX-1 (tools/esx/emu/server.py, frozen into
// `Gelumpe ESX Emulator`). On launch it picks a free port and a fresh token for
// each, starts them, waits until they answer, and opens the page with both links
// in the address (`#emu=port:token&esx=port:token`), the links the services print
// in the browser setup. On quit it sends SIGTERM so the services write the card,
// the flash and the NAND back. While the app runs, a watchdog per service starts
// it again on the same port and token when it ends, so the page reconnects by itself.

use std::io::{Read, Write};
use std::net::{SocketAddr, TcpListener, TcpStream};
use std::path::PathBuf;
use std::process::{Child, Command, Stdio};
use std::sync::atomic::{AtomicBool, Ordering};
use std::sync::{Arc, Mutex};
use std::time::{Duration, Instant};

use kuhlers_gelumpe::links::outside;
use kuhlers_gelumpe::midi::{self, Config as MidiConfig, MidiService, NativeDriver};
use tauri::utils::config::BackgroundThrottlingPolicy;
use tauri::webview::{NewWindowResponse, PageLoadEvent};
use tauri::{
    AppHandle, Manager, RunEvent, Url, WebviewUrl, WebviewWindow, WebviewWindowBuilder, WindowEvent,
};
use tauri_plugin_dialog::{DialogExt, MessageDialogButtons, MessageDialogKind};

/// The service this app started, if any. `quitting` keeps the watchdog from starting it again while the app ends.
struct Service {
    child: Arc<Mutex<Option<Child>>>,
    quitting: Arc<AtomicBool>,
}

/// Both services of the app, the Electribe 2's and the ESX-1's.
struct Services(Vec<Service>);

/// What sets one emulator service apart from the other. The rest (port, token, watchdog, service.json, the version
/// check) is the same for both.
struct Kind {
    /// The frozen service next to the app binary (`externalBin` in tauri.conf.json).
    binary: &'static str,
    /// The source the venv runs without it (cargo tauri dev).
    script: &'static str,
    /// The variable the service takes its token from.
    token_env: &'static str,
    /// The variable that names the card folder the service announces itself in, and that folder below ~/.gelumpe
    /// without it.
    root_env: &'static str,
    root_dir: &'static str,
    /// The service's log below ~/.gelumpe.
    log: &'static str,
    /// The part of the page's address that carries its link (site/app/emu-link.mjs).
    link: &'static str,
    /// How the messages name it.
    service: &'static str,
}

static E2: Kind = Kind {
    binary: "Gelumpe Emulator",
    script: "tools/emu/server.py",
    token_env: "E2_EMU_TOKEN",
    root_env: "GELUMPE_SD_DIR",
    root_dir: "sd",
    log: "emu.log",
    link: "emu",
    service: "Emulator-Dienst",
};

static ESX: Kind = Kind {
    binary: "Gelumpe ESX Emulator",
    script: "tools/esx/emu/server.py",
    token_env: "ESX_EMU_TOKEN",
    root_env: "GELUMPE_SM_DIR",
    root_dir: "sm",
    log: "esx-emu.log",
    link: "esx",
    service: "ESX-1-Emulator-Dienst",
};

fn free_port() -> std::io::Result<u16> {
    Ok(TcpListener::bind("127.0.0.1:0")?.local_addr()?.port())
}

fn token() -> Result<String, String> {
    const ALPHABET: &[u8] = b"ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_";
    let mut bytes = [0u8; 22];
    getrandom::fill(&mut bytes).map_err(|e| format!("Keine Zufallszahlen vom System: {e}"))?;
    Ok(bytes
        .iter()
        .map(|b| ALPHABET[(*b & 63) as usize] as char)
        .collect())
}

/// The frozen service next to the app binary; without it (cargo tauri dev) the
/// source tree's service run by the venv of `npm run setup:emu`.
fn service_command(kind: &Kind) -> Result<Command, String> {
    let exe =
        std::env::current_exe().map_err(|e| format!("Der Pfad der App ist unbekannt: {e}"))?;
    let dir = exe.parent().ok_or("Der Ordner der App ist unbekannt.")?;
    let name = if cfg!(windows) {
        format!("{}.exe", kind.binary)
    } else {
        kind.binary.to_string()
    };
    let frozen = dir.join(name);
    if frozen.exists() {
        return Ok(Command::new(frozen));
    }
    let root = PathBuf::from(env!("CARGO_MANIFEST_DIR")).join("..");
    let venv = root.join("tools/emu/.venv").join(if cfg!(windows) {
        "Scripts/python.exe"
    } else {
        "bin/python"
    });
    let mut cmd = Command::new(if venv.exists() {
        venv
    } else {
        PathBuf::from("python3")
    });
    cmd.arg(root.join(kind.script));
    Ok(cmd)
}

fn start_service(
    kind: &Kind,
    port: u16,
    token: &str,
    version: &str,
    again: bool,
) -> Result<Child, String> {
    let mut cmd = service_command(kind)?;
    // The frozen service is a console program: started from a window app, Windows opens a console window
    // for it, and closing that window ends the emulator. It gets none; its output goes to the log anyway.
    #[cfg(windows)]
    {
        use std::os::windows::process::CommandExt;
        const CREATE_NO_WINDOW: u32 = 0x0800_0000;
        cmd.creation_flags(CREATE_NO_WINDOW);
    }
    cmd.arg("--port")
        .arg(port.to_string())
        .arg("--allow-origin")
        .arg("tauri://localhost")
        .arg("--allow-origin")
        .arg("http://tauri.localhost")
        .arg("--allow-origin")
        .arg("https://tauri.localhost")
        .arg("--parent-pid")
        .arg(std::process::id().to_string())
        .env(kind.token_env, token)
        // Written into service.json: a later app reuses this service only when it is its own version.
        .env("GELUMPE_APP_VERSION", version);
    // What the service prints goes to its log, ~/.gelumpe/emu.log or esx-emu.log, so a failure on a user's machine
    // can be read afterwards.
    if let Some(log) = log_file(kind, again) {
        if let (Ok(out), Ok(err)) = (log.try_clone(), log.try_clone()) {
            cmd.stdout(Stdio::from(out)).stderr(Stdio::from(err));
        }
    }
    let service = kind.service;
    cmd.spawn()
        .map_err(|e| format!("Der {service} ließ sich nicht starten: {e}"))
}

fn wait_for(kind: &Kind, port: u16, child: &mut Child) -> Result<(), String> {
    let addr = SocketAddr::from(([127, 0, 0, 1], port));
    let deadline = Instant::now() + Duration::from_secs(60);
    let service = kind.service;
    while Instant::now() < deadline {
        if let Ok(Some(status)) = child.try_wait() {
            let tail = log_tail(kind)
                .map(|t| format!("\n\nAus ~/.gelumpe/{}:\n{t}", kind.log))
                .unwrap_or_default();
            return Err(format!("Der {service} ist beendet ({status}). Läuft schon eine andere Instanz auf demselben Kartenordner?{tail}"));
        }
        if TcpStream::connect_timeout(&addr, Duration::from_millis(200)).is_ok() {
            return Ok(());
        }
        std::thread::sleep(Duration::from_millis(100));
    }
    Err(format!("Der {service} antwortet nicht."))
}

fn log_path(kind: &Kind) -> Option<PathBuf> {
    Some(
        PathBuf::from(std::env::var_os(if cfg!(windows) {
            "USERPROFILE"
        } else {
            "HOME"
        })?)
        .join(".gelumpe")
        .join(kind.log),
    )
}

/// The service's log, new at launch; a restart by the watchdog writes behind what the ended one said.
fn log_file(kind: &Kind, again: bool) -> Option<std::fs::File> {
    let path = log_path(kind)?;
    std::fs::create_dir_all(path.parent()?).ok()?;
    std::fs::OpenOptions::new()
        .create(true)
        .write(true)
        .append(again)
        .truncate(!again)
        .open(path)
        .ok()
}

/// The last lines of the log, for the dialog when the service does not come up.
fn log_tail(kind: &Kind) -> Option<String> {
    let text = std::fs::read_to_string(log_path(kind)?).ok()?;
    let lines: Vec<&str> = text.lines().filter(|l| !l.trim().is_empty()).collect();
    (!lines.is_empty()).then(|| lines[lines.len().saturating_sub(6)..].join("\n"))
}

/// Where a running service announces itself: next to the card folder's lock (~/.gelumpe/sd for the Electribe 2's,
/// ~/.gelumpe/sm for the ESX-1's).
fn announce_file(kind: &Kind) -> Option<PathBuf> {
    let root = match std::env::var_os(kind.root_env) {
        Some(dir) if !dir.is_empty() => PathBuf::from(dir),
        _ => PathBuf::from(std::env::var_os(if cfg!(windows) {
            "USERPROFILE"
        } else {
            "HOME"
        })?)
        .join(".gelumpe")
        .join(kind.root_dir),
    };
    Some(root.join("service.json"))
}

/// A service that announced itself in service.json and answers /status for its token.
struct Running {
    port: u16,
    token: String,
    pid: Option<u32>,
    /// The app version that started it; none for one started by `npm start` or `npm run emu`, and for one
    /// an app before 1.4.2 started.
    version: Option<String>,
}

/// The service somebody else started (`npm start`, `npm run emu`, an app
/// still running or one that ended without taking its service along), only
/// when it is alive: /status answers with the token of the file. A stale
/// file (the service crashed) finds nothing.
fn running_service(kind: &Kind) -> Option<Running> {
    let info: serde_json::Value =
        serde_json::from_slice(&std::fs::read(announce_file(kind)?).ok()?).ok()?;
    let port = u16::try_from(info.get("port")?.as_u64()?).ok()?;
    let token = info.get("token")?.as_str()?.to_string();
    if !token
        .chars()
        .all(|c| c.is_ascii_alphanumeric() || c == '-' || c == '_')
    {
        return None;
    }
    let pid = info
        .get("pid")
        .and_then(|p| p.as_u64())
        .and_then(|p| u32::try_from(p).ok());
    let version = info
        .get("version")
        .and_then(|v| v.as_str())
        .map(str::to_string);
    answers(port, &token).then_some(Running {
        port,
        token,
        pid,
        version,
    })
}

/// Whether this app may use a running service. A release app only takes one of its own version: a service an
/// older app left behind (its app crashed, or the update replaced it while it ran) runs the old checks and
/// emulator, and the window would show the new version on top of it. A debug build takes any, for `npm start`.
fn fits(found: Option<&str>, own: &str) -> bool {
    cfg!(debug_assertions) || found == Some(own)
}

/// Ends a service of another version so this app can start its own on the same card folder. It answered
/// /status for the token of service.json, so it is one of ours. Asked to leave first where the system can
/// (it saves card and flash, or card and NAND), killed when it is still there after 15 s.
fn end_stale(kind: &Kind, found: &Running) -> Result<(), String> {
    let service = kind.service;
    let Some(pid) = found.pid else {
        return Err(format!("Ein {service} einer anderen Version läuft noch und nennt keine Prozessnummer. Bitte beende ihn (Task-Manager / Aktivitätsanzeige) und starte die App neu."));
    };
    eprintln!(
        "{service} der Version {} (pid {pid}) läuft noch, beende ihn.",
        found.version.as_deref().unwrap_or("unbekannt")
    );
    #[cfg(unix)]
    unsafe {
        libc::kill(pid as i32, libc::SIGTERM);
    }
    #[cfg(not(unix))]
    kill_pid(pid);
    let deadline = Instant::now() + Duration::from_secs(15);
    while Instant::now() < deadline {
        if !alive(pid) {
            return Ok(());
        }
        std::thread::sleep(Duration::from_millis(100));
    }
    #[cfg(unix)]
    unsafe {
        libc::kill(pid as i32, libc::SIGKILL);
    }
    #[cfg(not(unix))]
    kill_pid(pid);
    std::thread::sleep(Duration::from_millis(500));
    if alive(pid) {
        return Err(format!("Der alte {service} (pid {pid}) lässt sich nicht beenden. Bitte beende ihn (Task-Manager / Aktivitätsanzeige) und starte die App neu."));
    }
    Ok(())
}

#[cfg(unix)]
fn alive(pid: u32) -> bool {
    unsafe { libc::kill(pid as i32, 0) == 0 }
}

/// tasklist names the process while it runs; the service has no window to close, so it is killed.
#[cfg(not(unix))]
fn alive(pid: u32) -> bool {
    use std::os::windows::process::CommandExt;
    Command::new("tasklist")
        .args(["/FI", &format!("PID eq {pid}"), "/NH", "/FO", "CSV"])
        .creation_flags(0x0800_0000)
        .output()
        .map(|out| String::from_utf8_lossy(&out.stdout).contains(&format!("\"{pid}\"")))
        .unwrap_or(false)
}

#[cfg(not(unix))]
fn kill_pid(pid: u32) {
    use std::os::windows::process::CommandExt;
    let _ = Command::new("taskkill")
        .args(["/PID", &pid.to_string(), "/F"])
        .creation_flags(0x0800_0000)
        .status();
}

/// Whether a service on `port` answers /status for `token`.
fn answers(port: u16, token: &str) -> bool {
    let ask = || -> Option<bool> {
        let mut stream = TcpStream::connect_timeout(
            &SocketAddr::from(([127, 0, 0, 1], port)),
            Duration::from_millis(500),
        )
        .ok()?;
        stream.set_read_timeout(Some(Duration::from_secs(2))).ok()?;
        let request = format!(
            "GET /status HTTP/1.0\r\nHost: 127.0.0.1:{port}\r\nX-Emu-Token: {token}\r\n\r\n"
        );
        stream.write_all(request.as_bytes()).ok()?;
        let mut answer = String::new();
        stream.read_to_string(&mut answer).ok()?;
        Some(answer.starts_with("HTTP/1.0 200") || answer.starts_with("HTTP/1.1 200"))
    };
    ask().unwrap_or(false)
}

/// Keeps a service on `port` with `token` for as long as the app runs: when the one this app started ends,
/// or the one somebody else started stops answering, it starts its own there again. Waits 1 s before the
/// first try and doubles up to 30 s while starts keep failing; a service that ran for a minute resets that.
fn watchdog(
    kind: &'static Kind,
    port: u16,
    token: String,
    version: String,
    child: Arc<Mutex<Option<Child>>>,
    quitting: Arc<AtomicBool>,
) {
    std::thread::spawn(move || {
        let mut pause = Duration::from_secs(1);
        let mut since = Instant::now();
        let mut silent = 0;
        loop {
            std::thread::sleep(Duration::from_secs(1));
            if quitting.load(Ordering::SeqCst) {
                return;
            }
            let gone = {
                let Ok(mut slot) = child.lock() else { return };
                match slot.as_mut() {
                    Some(own) => match own.try_wait() {
                        Ok(Some(status)) => {
                            eprintln!("{} beendet ({status}), starte neu.", kind.service);
                            *slot = None;
                            true
                        }
                        _ => false,
                    },
                    // Somebody else's service: twice no answer and it is gone.
                    None => {
                        silent = if answers(port, &token) { 0 } else { silent + 1 };
                        silent >= 2
                    }
                }
            };
            if !gone {
                if since.elapsed() > Duration::from_secs(60) {
                    pause = Duration::from_secs(1);
                }
                continue;
            }
            std::thread::sleep(pause);
            if quitting.load(Ordering::SeqCst) {
                return;
            }
            match start_service(kind, port, &token, &version, true) {
                Ok(mut started) => {
                    let up = wait_for(kind, port, &mut started).is_ok();
                    let Ok(mut slot) = child.lock() else { return };
                    *slot = Some(started);
                    if up {
                        silent = 0;
                    }
                }
                Err(e) => eprintln!("{e}"),
            }
            since = Instant::now();
            pause = (pause * 2).min(Duration::from_secs(30));
        }
    });
}

/// Ask the service to stop (it saves the card and the flash on SIGTERM), kill
/// it only when it does not leave in time.
fn stop_service(mut child: Child) {
    ask_to_stop(&mut child);
    wait_to_stop(child, Instant::now() + Duration::from_secs(15));
}

/// SIGTERM where the system has it: the service saves the card and the flash (or the NAND) and leaves.
fn ask_to_stop(child: &mut Child) {
    #[cfg(unix)]
    unsafe {
        libc::kill(child.id() as i32, libc::SIGTERM);
    }
    #[cfg(not(unix))]
    let _ = child.kill();
}

/// Waits until `deadline` for a service asked to stop, and kills it when it is still there.
fn wait_to_stop(mut child: Child, deadline: Instant) {
    while Instant::now() < deadline {
        if let Ok(Some(_)) = child.try_wait() {
            return;
        }
        std::thread::sleep(Duration::from_millis(50));
    }
    let _ = child.kill();
    let _ = child.wait();
}

fn open_in_browser(url: &str) {
    let _ = if cfg!(target_os = "macos") {
        Command::new("open").arg(url).spawn()
    } else if cfg!(windows) {
        Command::new("rundll32")
            .args(["url.dll,FileProtocolHandler", url])
            .spawn()
    } else {
        Command::new("xdg-open").arg(url).spawn()
    };
}

/// The page closes the emulator window by navigating here (site/app/emu-window.mjs); WebKit has no window.close() for it.
const CLOSE_HOST: &str = "close.gelumpe.invalid";
const EMULATOR: &str = "emulator";

/// window.open from the page: its own emulator window opens once, the outside pages go to the browser, nothing else opens.
/// Any https page counts as outside here: a creator's profile link can point anywhere, and a new window of the page is
/// only ever a link the user clicked. Navigation in place keeps the short list of `outside`.
fn new_window(
    app: &AppHandle,
    url: Url,
    features: tauri::webview::NewWindowFeatures,
) -> NewWindowResponse<tauri::Wry> {
    if outside(&url) || url.scheme() == "https" {
        open_in_browser(url.as_str());
        return NewWindowResponse::Deny;
    }
    if !url.path().ends_with("/emulator.html") {
        return NewWindowResponse::Deny;
    }
    if let Some(window) = app.get_webview_window(EMULATOR) {
        let _ = window.set_focus();
        return NewWindowResponse::Deny;
    }
    let handle = app.clone();
    let built = WebviewWindowBuilder::new(
        app,
        EMULATOR,
        WebviewUrl::External("about:blank".parse().unwrap()),
    )
    .window_features(features)
    .on_navigation(move |url| {
        if url.host_str() == Some(CLOSE_HOST) {
            if let Some(window) = handle.get_webview_window(EMULATOR) {
                let _ = window.close();
            }
            return false;
        }
        true
    })
    .title("Emulator · Kuhler's GELUMPE")
    .min_inner_size(600.0, 360.0)
    .build();
    match built {
        Ok(window) => NewWindowResponse::Create { window },
        Err(_) => NewWindowResponse::Deny,
    }
}

/// Where the main window stood and how large it was, in logical pixels, kept between starts in the app's config folder.
/// Without a saved one (the first start) the window opens maximized.
#[derive(Clone, Copy)]
struct Placement {
    x: f64,
    y: f64,
    w: f64,
    h: f64,
    maximized: bool,
}

/// The placement of this run, followed while the window moves and written when it closes or the app quits.
struct Placed(Mutex<Option<Placement>>);

fn placement_file(app: &AppHandle) -> Option<PathBuf> {
    app.path()
        .app_config_dir()
        .ok()
        .map(|dir| dir.join("window.json"))
}

fn load_placement(app: &AppHandle) -> Option<Placement> {
    let v: serde_json::Value =
        serde_json::from_slice(&std::fs::read(placement_file(app)?).ok()?).ok()?;
    let n = |k: &str| v.get(k).and_then(|x| x.as_f64());
    Some(Placement {
        x: n("x")?,
        y: n("y")?,
        w: n("w")?,
        h: n("h")?,
        maximized: v.get("maximized")?.as_bool()?,
    })
}

fn save_placement(app: &AppHandle) {
    let Some(p) = app
        .try_state::<Placed>()
        .and_then(|placed| *placed.0.lock().ok()?)
    else {
        return;
    };
    let Some(file) = placement_file(app) else {
        return;
    };
    let _ = std::fs::create_dir_all(file.parent().unwrap_or(&file));
    let json =
        serde_json::json!({ "x": p.x, "y": p.y, "w": p.w, "h": p.h, "maximized": p.maximized });
    let _ = std::fs::write(file, json.to_string());
}

/// The window's place now. While it is maximized the size it had before stays, so un-maximizing after a restart finds it.
fn follow_placement(window: &WebviewWindow) {
    let Some(placed) = window.try_state::<Placed>() else {
        return;
    };
    let Ok(mut slot) = placed.0.lock() else {
        return;
    };
    let maximized = window.is_maximized().unwrap_or(false);
    if maximized {
        if let Some(p) = slot.as_mut() {
            p.maximized = true;
            return;
        }
    }
    let scale = window.scale_factor().unwrap_or(1.0);
    let (Ok(at), Ok(size)) = (window.outer_position(), window.inner_size()) else {
        return;
    };
    let (at, size) = (at.to_logical::<f64>(scale), size.to_logical::<f64>(scale));
    *slot = Some(Placement {
        x: at.x,
        y: at.y,
        w: size.width,
        h: size.height,
        maximized,
    });
}

/// True when the top left corner of a saved place lies on a screen that is still there.
fn on_a_screen(app: &AppHandle, p: &Placement) -> bool {
    app.available_monitors()
        .unwrap_or_default()
        .iter()
        .any(|m| {
            let scale = m.scale_factor();
            let (at, size) = (
                m.position().to_logical::<f64>(scale),
                m.size().to_logical::<f64>(scale),
            );
            p.x + 40.0 >= at.x
                && p.x + 40.0 < at.x + size.width
                && p.y + 20.0 >= at.y
                && p.y + 20.0 < at.y + size.height
        })
}

/// Find or start the service of `kind`: its port and token, and the child when this app started it.
fn attach(kind: &Kind, version: &str) -> Result<(u16, String, Option<Child>), String> {
    let found = running_service(kind);
    let (port, token, own) = match found {
        // Somebody else's service of this version: show it, and never stop it.
        Some(found) if fits(found.version.as_deref(), version) => (found.port, found.token, None),
        found => {
            if let Some(stale) = found {
                end_stale(kind, &stale)?;
            }
            let port = free_port().map_err(|e| format!("Kein freier Port: {e}"))?;
            let token = token()?;
            let mut child = start_service(kind, port, &token, version, false)?;
            if let Err(message) = wait_for(kind, port, &mut child) {
                stop_service(child);
                return Err(message);
            }
            (port, token, Some(child))
        }
    };
    Ok((port, token, own))
}

/// The service of `kind` as the app keeps it, with its watchdog running.
fn keep(
    kind: &'static Kind,
    port: u16,
    token: &str,
    version: &str,
    child: Option<Child>,
) -> Service {
    let service = Service {
        child: Arc::new(Mutex::new(child)),
        quitting: Arc::new(AtomicBool::new(false)),
    };
    watchdog(
        kind,
        port,
        token.to_string(),
        version.to_string(),
        service.child.clone(),
        service.quitting.clone(),
    );
    service
}

/// The page with the links of both services in its address, `emu=` for the Electribe 2's and `esx=` for the
/// ESX-1's (site/app/emu-link.mjs).
fn page_url(port: u16, token: &str, esx_port: u16, esx_token: &str) -> String {
    let (emu, esx) = (E2.link, ESX.link);
    format!("index.html#{emu}={port}:{token}&{esx}={esx_port}:{esx_token}")
}

/// Start (or find) the services and open the window. Any failure comes back
/// as text for a dialog; nothing in here panics.
fn open_app(app: &tauri::App) -> Result<(), String> {
    let version = app.package_info().version.to_string();
    let (port, token, own) = attach(&E2, &version)?;
    // Without the ESX-1's service the app does not open either, as without the Electribe 2's; the service this
    // app has just started for the Electribe 2 goes again.
    let (esx_port, esx_token, esx_own) = match attach(&ESX, &version) {
        Ok(found) => found,
        Err(message) => {
            if let Some(child) = own {
                stop_service(child);
            }
            return Err(message);
        }
    };
    let services = vec![
        keep(&E2, port, &token, &version, own),
        keep(&ESX, esx_port, &esx_token, &version, esx_own),
    ];
    app.manage(Services(services));
    let native_midi = cfg!(any(target_os = "macos", target_os = "linux"));
    let usb_sound = cfg!(any(target_os = "macos", target_os = "linux"));
    let saved = load_placement(app.handle());
    app.manage(Placed(Mutex::new(saved)));
    let handle = app.handle().clone();
    let mut builder = WebviewWindowBuilder::new(
        app,
        "main",
        WebviewUrl::App(page_url(port, &token, esx_port, &esx_token).into()),
    )
    // A phone can steer the device of a window that is hidden; throttled timers would make its picture stutter.
    .background_throttling(BackgroundThrottlingPolicy::Disabled)
    // The page shows "Neue Version verfügbar" only when it knows its version.
    .initialization_script(format!(
        "window.__GELUMPE_APP = {{ version: \"{version}\", nativeMidi: {native_midi}, usbSound: {usb_sound} }};"
    ))
    // A link to the release page or the donate page opens in the browser, not in this window.
    .on_navigation(|url| {
        if outside(url) {
            open_in_browser(url.as_str());
            return false;
        }
        true
    })
    .on_new_window(move |url, features| new_window(&handle, url, features))
    .on_page_load(|window, payload| {
        if let Some(midi) = window.try_state::<MidiService>() {
            match payload.event() {
                PageLoadEvent::Started => midi.invalidate(),
                PageLoadEvent::Finished => midi.document_loaded(),
            }
        }
    })
    .title("Kuhler's GELUMPE")
    .inner_size(1280.0, 860.0)
    .min_inner_size(900.0, 600.0);
    match saved {
        Some(p) => {
            builder = builder
                .inner_size(p.w.max(900.0), p.h.max(600.0))
                .maximized(p.maximized);
            if on_a_screen(app.handle(), &p) {
                builder = builder.position(p.x, p.y);
            }
        }
        None => builder = builder.maximized(true),
    }
    let window = builder
        .build()
        .map_err(|e| format!("Das Fenster ließ sich nicht öffnen: {e}"))?;
    // The emulator window belongs to the main one and goes with it.
    let handle = app.handle().clone();
    let followed = window.clone();
    window.on_window_event(move |event| {
        if let WindowEvent::Moved(_) | WindowEvent::Resized(_) = event {
            follow_placement(&followed);
        }
        if let WindowEvent::CloseRequested { .. } = event {
            save_placement(&handle);
        }
        if let WindowEvent::Destroyed = event {
            if let Some(midi) = handle.try_state::<MidiService>() {
                midi.invalidate();
            }
            if let Some(emulator) = handle.get_webview_window(EMULATOR) {
                let _ = emulator.close();
            }
        }
    });
    Ok(())
}

/// Microsoft's page with the WebView2 Runtime installers (Evergreen Bootstrapper and Standalone Installer).
const WEBVIEW2_DOWNLOAD: &str = "https://developer.microsoft.com/microsoft-edge/webview2/";

/// The window failed on the WebView2 Runtime: wry's "WebView2 error: ..." (e.g. 0x80070002) or Tauri's "Could not find the webview runtime".
fn webview2_failed(message: &str) -> bool {
    message.contains("WebView2") || message.contains("Could not find the webview runtime")
}

/// German, then English, then the original error for support.
fn webview2_message(error: &str) -> String {
    format!(
        "Die Microsoft Edge WebView2 Runtime fehlt oder ist beschädigt. Ohne sie kann das Fenster \
         nicht öffnen. Bitte auf der Download-Seite von Microsoft die WebView2 Runtime \
         (\"Evergreen Bootstrapper\" oder \"Evergreen Standalone Installer\" x64) installieren und \
         die App danach neu starten.\n\n\
         The Microsoft Edge WebView2 Runtime is missing or broken, so the window cannot open. \
         Please install the WebView2 Runtime (\"Evergreen Bootstrapper\" or \"Evergreen Standalone \
         Installer\" x64) from Microsoft's download page, then start the app again.\n\n\
         {WEBVIEW2_DOWNLOAD}\n\n{error}"
    )
}

pub fn main() {
    let args: Vec<String> = std::env::args_os()
        .map(|a| a.to_string_lossy().into_owned())
        .collect();
    if let Some(code) = kuhlers_gelumpe::nearby::terminal::command(&args) {
        std::process::exit(code);
    }
    // WebKitGTK's DMA-BUF renderer leaves the window black or aborts on NVIDIA and some Wayland setups.
    #[cfg(target_os = "linux")]
    if std::env::var_os("WEBKIT_DISABLE_DMABUF_RENDERER").is_none() {
        std::env::set_var("WEBKIT_DISABLE_DMABUF_RENDERER", "1");
    }
    let built = tauri::Builder::default()
        .manage(MidiService::new(
            Arc::new(NativeDriver),
            MidiConfig::default(),
        ))
        .manage(kuhlers_gelumpe::card::CardRoot::default())
        .manage(kuhlers_gelumpe::open_file::Opened::default())
        .manage(kuhlers_gelumpe::nearby::commands::Nearby::default())
        .manage(kuhlers_gelumpe::ai::Ai::default())
        .invoke_handler(tauri::generate_handler![
            kuhlers_gelumpe::account::account_session_read,
            kuhlers_gelumpe::account::account_session_write,
            kuhlers_gelumpe::account::account_session_clear,
            midi::midi_list,
            midi::midi_open,
            midi::midi_send,
            midi::midi_ack,
            midi::midi_read,
            midi::midi_close,
            kuhlers_gelumpe::update::update_install,
            kuhlers_gelumpe::korg::korg_firmware,
            kuhlers_gelumpe::card::card_pick,
            kuhlers_gelumpe::card::card_list,
            kuhlers_gelumpe::card::card_read,
            kuhlers_gelumpe::card::card_exists,
            kuhlers_gelumpe::card::card_move,
            kuhlers_gelumpe::card::card_write,
            kuhlers_gelumpe::card_folder::card_folder_list,
            kuhlers_gelumpe::card_folder::card_folder_make,
            kuhlers_gelumpe::card_folder::card_file_read,
            kuhlers_gelumpe::card_folder::card_file_write,
            kuhlers_gelumpe::card_folder::card_rename,
            kuhlers_gelumpe::card_folder::card_delete,
            kuhlers_gelumpe::save::save_cards,
            kuhlers_gelumpe::save::save_card,
            kuhlers_gelumpe::save::save_pick,
            kuhlers_gelumpe::blech_card::blech_cards,
            kuhlers_gelumpe::blech_card::blech_card_write,
            kuhlers_gelumpe::blech_card::blech_card_exports,
            kuhlers_gelumpe::blech_card::blech_card_read,
            kuhlers_gelumpe::open_file::file_open,
            kuhlers_gelumpe::open_file::file_open_state,
            kuhlers_gelumpe::open_file::file_open_read,
            kuhlers_gelumpe::nearby::commands::nearby_state,
            kuhlers_gelumpe::nearby::commands::nearby_look,
            kuhlers_gelumpe::nearby::commands::nearby_receive,
            kuhlers_gelumpe::nearby::commands::nearby_host,
            kuhlers_gelumpe::nearby::commands::nearby_steer,
            kuhlers_gelumpe::nearby::commands::nearby_listen,
            kuhlers_gelumpe::nearby::commands::nearby_pass,
            kuhlers_gelumpe::nearby::commands::nearby_send,
            kuhlers_gelumpe::nearby::commands::nearby_answer,
            kuhlers_gelumpe::nearby::commands::nearby_close,
            kuhlers_gelumpe::nearby::commands::nearby_show,
            #[cfg(any(target_os = "macos", target_os = "linux"))]
            kuhlers_gelumpe::sound::sound_state,
            #[cfg(any(target_os = "macos", target_os = "linux"))]
            kuhlers_gelumpe::sound::sound_listen,
            #[cfg(any(target_os = "macos", target_os = "linux"))]
            kuhlers_gelumpe::sound::sound_record,
            #[cfg(any(target_os = "macos", target_os = "linux"))]
            kuhlers_gelumpe::sound::sound_record_stop,
            #[cfg(any(target_os = "macos", target_os = "linux"))]
            kuhlers_gelumpe::sound::recordings_list,
            #[cfg(any(target_os = "macos", target_os = "linux"))]
            kuhlers_gelumpe::sound::recordings_read,
            #[cfg(any(target_os = "macos", target_os = "linux"))]
            kuhlers_gelumpe::sound::recordings_open,
            #[cfg(any(target_os = "macos", target_os = "linux"))]
            kuhlers_gelumpe::sound::recordings_delete,
            kuhlers_gelumpe::ai::ai_status,
            kuhlers_gelumpe::ai::ai_install,
            kuhlers_gelumpe::ai::ai_install_stop,
            kuhlers_gelumpe::ai::ai_remove,
            kuhlers_gelumpe::ai::ai_song,
            kuhlers_gelumpe::ai::ai_start,
            kuhlers_gelumpe::ai::ai_stop,
            kuhlers_gelumpe::ai::ai_results,
            kuhlers_gelumpe::ai::ai_result_read,
            kuhlers_gelumpe::ai::ai_result_remove
        ])
        // A second launch focuses the window of the first and leaves.
        .plugin(tauri_plugin_single_instance::init(|app, args, _cwd| {
            if kuhlers_gelumpe::nearby::terminal::take(app, &args) {
                return;
            }
            if let Some(window) = app.get_webview_window("main") {
                let _ = window.unminimize();
                let _ = window.set_focus();
            }
        }))
        .plugin(tauri_plugin_dialog::init())
        .plugin(tauri_plugin_updater::Builder::new().build())
        .manage(kuhlers_gelumpe::update::BeforeUpdateExit(shut_down))
        .setup(move |app| {
            #[cfg(target_os = "macos")]
            midi::watch_devices();
            #[cfg(any(target_os = "macos", target_os = "linux"))]
            app.manage(kuhlers_gelumpe::sound::SoundService::default());
            if let Err(message) = open_app(app) {
                let handle = app.handle().clone();
                if webview2_failed(&message) {
                    app.dialog()
                        .message(webview2_message(&message))
                        .title("Kuhler's GELUMPE")
                        .kind(MessageDialogKind::Error)
                        .buttons(MessageDialogButtons::OkCancelCustom(
                            "Download-Seite öffnen / Open download page".into(),
                            "Beenden / Quit".into(),
                        ))
                        .show(move |open| {
                            if open {
                                open_in_browser(WEBVIEW2_DOWNLOAD);
                            }
                            handle.exit(1);
                        });
                    return Ok(());
                }
                app.dialog()
                    .message(message)
                    .title("Kuhler's GELUMPE")
                    .kind(MessageDialogKind::Error)
                    .show(move |_| handle.exit(1));
                return Ok(());
            }
            kuhlers_gelumpe::nearby::terminal::take(app.handle(), &args);
            Ok(())
        })
        .build(tauri::generate_context!());
    let app = match built {
        Ok(app) => app,
        Err(error) => {
            eprintln!("Die App ließ sich nicht aufbauen: {error}");
            std::process::exit(1);
        }
    };

    app.run(|handle, event| {
        if let RunEvent::ExitRequested { .. } = event {
            stop_listening(handle);
        }
        if let RunEvent::Exit = event {
            shut_down(handle);
        }
    });
}

fn stop_listening(handle: &AppHandle) {
    if let Some(midi) = handle.try_state::<MidiService>() {
        midi.shutdown();
    }
    if let Some(services) = handle.try_state::<Services>() {
        for service in &services.0 {
            service.quitting.store(true, Ordering::SeqCst);
        }
    }
}

/// The last work before the process ends: on `RunEvent::Exit`, and before the updater quits for the Windows installer.
fn shut_down(handle: &AppHandle) {
    stop_listening(handle);
    #[cfg(any(target_os = "macos", target_os = "linux"))]
    if let Some(sound) = handle.try_state::<kuhlers_gelumpe::sound::SoundService>() {
        sound.stop();
    }
    if let Some(ai) = handle.try_state::<kuhlers_gelumpe::ai::Ai>() {
        ai.shut_down();
    }
    // Quitting with Cmd+Q closes no window by request: the placement is written here as well.
    save_placement(handle);
    // Only a service this app started itself is stopped. Both are asked at once and
    // get the same 15 s, as tools/start.mjs ends its services.
    if let Some(services) = handle.try_state::<Services>() {
        let mut children = Vec::new();
        for service in &services.0 {
            let child = service.child.lock().ok().and_then(|mut slot| slot.take());
            if let Some(mut child) = child {
                ask_to_stop(&mut child);
                children.push(child);
            }
        }
        let deadline = Instant::now() + Duration::from_secs(15);
        for child in children {
            wait_to_stop(child, deadline);
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn webview2_errors_are_recognised() {
        let reported =
            "Das Fenster ließ sich nicht öffnen: runtime error: failed to create webview: \
             WebView2 error: WindowsError(Error { code: HRESULT(0x80070002), message: \
             \"Das System kann die angegebene Datei nicht finden.\" })";
        assert!(webview2_failed(reported));
        assert!(webview2_failed(
            "Das Fenster ließ sich nicht öffnen: runtime error: Could not find the webview runtime, make sure it is installed"
        ));
    }

    #[test]
    fn other_errors_keep_the_plain_dialog() {
        assert!(!webview2_failed("Kein freier Port: address in use"));
        assert!(!webview2_failed("Das Fenster ließ sich nicht öffnen: runtime error: failed to create webview: WebKit error"));
    }

    #[test]
    fn webview2_message_names_the_download_and_keeps_the_error() {
        let text = webview2_message("raw error");
        assert!(text.contains(WEBVIEW2_DOWNLOAD));
        assert!(text.contains("WebView2 Runtime fehlt"));
        assert!(text.contains("WebView2 Runtime is missing"));
        assert!(text.ends_with("raw error"));
    }

    #[test]
    fn the_bundle_carries_both_services() {
        let config = include_str!("../tauri.conf.json");
        let config: serde_json::Value = serde_json::from_str(config).unwrap();
        let bundled = config["bundle"]["externalBin"].to_string();
        for kind in [&E2, &ESX] {
            assert!(bundled.contains(&format!("\"binaries/{}\"", kind.binary)));
        }
        let root = PathBuf::from(env!("CARGO_MANIFEST_DIR")).join("..");
        for kind in [&E2, &ESX] {
            assert!(root.join(kind.script).is_file(), "{}", kind.script);
        }
    }

    #[test]
    fn each_service_has_its_own_token_folder_and_log() {
        assert_eq!(
            (E2.token_env, E2.root_env, E2.root_dir, E2.log),
            ("E2_EMU_TOKEN", "GELUMPE_SD_DIR", "sd", "emu.log")
        );
        assert_eq!(
            (ESX.token_env, ESX.root_env, ESX.root_dir, ESX.log),
            ("ESX_EMU_TOKEN", "GELUMPE_SM_DIR", "sm", "esx-emu.log")
        );
    }

    #[test]
    fn the_window_carries_both_links() {
        assert_eq!(
            page_url(8740, "a-1", 8741, "b_2"),
            "index.html#emu=8740:a-1&esx=8741:b_2"
        );
    }
}
