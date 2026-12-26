// The emulator services of the Android app: EmulatorService.kt runs tools/emu/server.py, and tools/esx/emu/server.py for the
// ESX-1, each in a process of its own. Port and key are chosen here and handed to the page, as desktop.rs does for the
// desktop services.
use std::net::TcpListener;
use std::path::Path;
use std::sync::Mutex;
use std::time::{Duration, Instant};

use serde::{Deserialize, Serialize};
use tauri::plugin::{Builder, PluginHandle, TauriPlugin};
use tauri::{AppHandle, Manager, WebviewWindow, Wry};

use crate::midi::trusted_origin;

/// The first start unpacks Python, and a service from before may have to save and leave first.
const START: Duration = Duration::from_secs(60);
const AGAIN: Duration = Duration::from_secs(1);
/// Saving card and internal storage comes before the end of the process.
const END: Duration = Duration::from_secs(10);

/// The emulated device a command is for, by the name the page and EmulatorService.kt use too.
#[derive(Clone, Copy, Deserialize, Serialize)]
#[serde(rename_all = "lowercase")]
pub enum Device {
    E2,
    Esx,
}

/// What the commands of EmulatorPlugin.kt need to know.
#[derive(Serialize)]
struct Target {
    device: Device,
}

#[derive(Serialize)]
struct Browse {
    url: String,
}

#[derive(Serialize)]
struct Install<'a> {
    path: &'a Path,
}

#[derive(Serialize)]
struct Start<'a> {
    device: Device,
    #[serde(flatten)]
    access: &'a Access,
}

#[derive(Clone, Serialize)]
pub struct Access {
    port: u16,
    token: String,
}

struct Emulator {
    handle: PluginHandle<Wry>,
    /// Each held while a start of its device runs, so a second call waits for it and gets the same service.
    e2: Mutex<Option<Access>>,
    esx: Mutex<Option<Access>>,
}

impl Emulator {
    fn running(&self, device: Device) -> &Mutex<Option<Access>> {
        match device {
            Device::E2 => &self.e2,
            Device::Esx => &self.esx,
        }
    }
}

#[derive(Deserialize)]
struct Started {
    log: String,
}

#[derive(Deserialize)]
struct Ended {
    why: String,
}

pub fn init() -> TauriPlugin<Wry> {
    Builder::<Wry>::new("emulator")
        .setup(|app, api| {
            let handle =
                api.register_android_plugin("de.kbproductions.gelumpe", "EmulatorPlugin")?;
            app.manage(Emulator {
                handle,
                e2: Mutex::new(None),
                esx: Mutex::new(None),
            });
            Ok(())
        })
        .build()
}

fn token() -> Result<String, String> {
    let mut bytes = [0u8; 16];
    getrandom::fill(&mut bytes).map_err(|e| format!("Keine Zufallszahlen vom System: {e}"))?;
    Ok(bytes.iter().map(|b| format!("{b:02x}")).collect())
}

/// What the service says about itself, or None while it does not answer.
fn status(access: &Access) -> Option<serde_json::Value> {
    let text = ureq::get(&format!("http://127.0.0.1:{}/status", access.port))
        .set("X-Emu-Token", &access.token)
        .timeout(Duration::from_secs(2))
        .call()
        .ok()?
        .into_string()
        .ok()?;
    serde_json::from_str(&text).ok()
}

/// Whether the service still answers. One that is only busy for a moment must not be given up: a new start would end it.
fn alive(access: &Access) -> bool {
    (0..3).any(|again| {
        if again > 0 {
            std::thread::sleep(Duration::from_millis(200));
        }
        status(access).is_some()
    })
}

/// Why a start failed. `Ended`: the service came up and left at once, so another port may help.
enum Failed {
    Ended(String),
    Other(String),
}

impl From<String> for Failed {
    fn from(why: String) -> Self {
        Failed::Other(why)
    }
}

/// The last lines of the service's log, for the message when it does not come up.
fn log_tail(path: &str) -> String {
    let text = std::fs::read_to_string(path).unwrap_or_default();
    let lines: Vec<&str> = text.lines().filter(|l| !l.trim().is_empty()).collect();
    lines[lines.len().saturating_sub(6)..].join("\n")
}

fn start_once(
    handle: &PluginHandle<Wry>,
    device: Device,
) -> Result<(Access, serde_json::Value), Failed> {
    let port = TcpListener::bind("127.0.0.1:0")
        .and_then(|l| l.local_addr())
        .map_err(|e| format!("Kein freier Port für den Emulator: {e}"))?
        .port();
    let access = Access {
        port,
        token: token()?,
    };
    let ask = || {
        handle
            .run_mobile_plugin::<Started>(
                "start",
                Start {
                    device,
                    access: &access,
                },
            )
            .map_err(|e| format!("Der Emulator-Dienst ließ sich nicht starten: {e}"))
    };
    let started = ask()?;
    let ended = format!("Dienst beendet (Port {port})");
    let deadline = Instant::now() + START;
    let mut asked = Instant::now();
    let why = || {
        format!(
            "Der Emulator-Dienst antwortet nicht.\n\n{}",
            log_tail(&started.log)
        )
    };
    while Instant::now() < deadline {
        if let Some(status) = status(&access) {
            return Ok((access, status));
        }
        // written by EmulatorService.kt after Python has ended
        if log_tail(&started.log).contains(&ended) {
            return Err(Failed::Ended(why()));
        }
        // A service that is just ending takes the request along with it; a running one ignores the repeated request.
        if asked.elapsed() > AGAIN {
            ask()?;
            asked = Instant::now();
        }
        std::thread::sleep(Duration::from_millis(100));
    }
    Err(Failed::Other(why()))
}

/// Port and key of the running service; starts it when none answers. After a crash the page calls this again.
#[tauri::command]
pub async fn emulator_start(
    window: WebviewWindow,
    app: AppHandle,
    device: Device,
) -> Result<Access, String> {
    let address = window.url().map_err(|e| e.to_string())?;
    if !trusted_origin(window.label(), address.as_str()) {
        return Err("Nur das lokale Hauptfenster darf den Emulator starten.".into());
    }
    tauri::async_runtime::spawn_blocking(move || {
        let emulator = app.state::<Emulator>();
        let mut running = emulator.running(device).lock().map_err(|e| e.to_string())?;
        if let Some(access) = running.as_ref().filter(|a| alive(a)) {
            return Ok(access.clone());
        }
        *running = None;
        let (access, status) = start_once(&emulator.handle, device)
            .or_else(|failed| match failed {
                // A second try with a new port: another app may have taken the first one in between.
                Failed::Ended(_) => start_once(&emulator.handle, device),
                slow => Err(slow),
            })
            .map_err(|(Failed::Ended(why) | Failed::Other(why))| why)?;
        if let Some(error) = status["selftest"]["error"].as_str() {
            return Err(format!(
                "Der Emulator läuft auf diesem Gerät nicht: {error}"
            ));
        }
        *running = Some(access.clone());
        Ok(access)
    })
    .await
    .map_err(|e| e.to_string())?
}

/// Why the service no longer answers: "stopped", "memory" or "crashed"; "running" when it does answer.
#[tauri::command]
pub async fn emulator_ended(
    window: WebviewWindow,
    app: AppHandle,
    device: Device,
) -> Result<String, String> {
    let address = window.url().map_err(|e| e.to_string())?;
    if !trusted_origin(window.label(), address.as_str()) {
        return Err("Nur das lokale Hauptfenster darf nach dem Emulator fragen.".into());
    }
    tauri::async_runtime::spawn_blocking(move || {
        let emulator = app.state::<Emulator>();
        let running = emulator.running(device).lock().map_err(|e| e.to_string())?;
        let Some(access) = running.as_ref() else {
            return Ok("stopped".into());
        };
        let deadline = Instant::now() + END;
        while Instant::now() < deadline {
            if status(access).is_some() {
                return Ok("running".into());
            }
            let ended = emulator
                .handle
                .run_mobile_plugin::<Ended>("ended", Target { device })
                .map_err(|e| e.to_string())?;
            if !ended.why.is_empty() {
                return Ok(ended.why);
            }
            std::thread::sleep(Duration::from_millis(200));
        }
        Ok("crashed".into())
    })
    .await
    .map_err(|e| e.to_string())?
}

/// Shows the emulated device's card in the phone's file manager.
#[tauri::command]
pub async fn emulator_card(
    window: WebviewWindow,
    app: AppHandle,
    device: Device,
) -> Result<(), String> {
    let address = window.url().map_err(|e| e.to_string())?;
    if !trusted_origin(window.label(), address.as_str()) {
        return Err("Nur das lokale Hauptfenster darf die Karte öffnen.".into());
    }
    app.state::<Emulator>()
        .handle
        .run_mobile_plugin::<serde_json::Value>("card", Target { device })
        .map(|_| ())
        .map_err(|e| e.to_string())
}

/// Opens an outside page in the phone's browser. Does not wait: the WebView asks on the thread the plugin needs.
pub fn browse(app: &AppHandle, url: String) {
    let app = app.clone();
    tauri::async_runtime::spawn_blocking(move || {
        if let Err(error) = app
            .state::<Emulator>()
            .handle
            .run_mobile_plugin::<serde_json::Value>("browse", Browse { url })
        {
            eprintln!("The browser did not open: {error}");
        }
    });
}

/// Opens Android's install dialog for the downloaded APK `path` (update.rs).
pub fn install(app: &AppHandle, path: &Path) -> Result<(), String> {
    app.state::<Emulator>()
        .handle
        .run_mobile_plugin::<serde_json::Value>("install", Install { path })
        .map(|_| ())
        .map_err(|e| e.to_string())
}

/// Ends the running services and waits until they have saved card and internal storage.
pub fn stop_all(app: &AppHandle) -> Result<(), String> {
    let emulator = app.state::<Emulator>();
    for device in [Device::E2, Device::Esx] {
        let running = emulator.running(device).lock().map_err(|e| e.to_string())?;
        let Some(access) = running.as_ref().filter(|a| alive(a)) else {
            continue;
        };
        emulator
            .handle
            .run_mobile_plugin::<serde_json::Value>("stop", Target { device })
            .map_err(|e| e.to_string())?;
        let deadline = Instant::now() + END;
        while Instant::now() < deadline {
            let ended = emulator
                .handle
                .run_mobile_plugin::<Ended>("ended", Target { device })
                .map_err(|e| e.to_string())?;
            if !ended.why.is_empty() && status(access).is_none() {
                break;
            }
            std::thread::sleep(Duration::from_millis(200));
        }
    }
    Ok(())
}

/// Offers the services' logs to the phone's other apps, for a bug report.
#[tauri::command]
pub async fn emulator_log(window: WebviewWindow, app: AppHandle) -> Result<(), String> {
    let address = window.url().map_err(|e| e.to_string())?;
    if !trusted_origin(window.label(), address.as_str()) {
        return Err("Nur das lokale Hauptfenster darf das Protokoll teilen.".into());
    }
    app.state::<Emulator>()
        .handle
        .run_mobile_plugin::<serde_json::Value>("log", ())
        .map(|_| ())
        .map_err(|e| e.to_string())
}

/// Ends the service; it saves card and internal storage first.
#[tauri::command]
pub async fn emulator_stop(
    window: WebviewWindow,
    app: AppHandle,
    device: Device,
) -> Result<(), String> {
    let address = window.url().map_err(|e| e.to_string())?;
    if !trusted_origin(window.label(), address.as_str()) {
        return Err("Nur das lokale Hauptfenster darf den Emulator beenden.".into());
    }
    app.state::<Emulator>()
        .handle
        .run_mobile_plugin::<serde_json::Value>("stop", Target { device })
        .map(|_| ())
        .map_err(|e| e.to_string())
}
