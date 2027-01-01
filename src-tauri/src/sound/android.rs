//! The phone's side of the sound (UsbSound.kt). Android lists USB devices only to its own service and asks the user before it hands
//! one out, so Kotlin finds and opens the Electribe and Rust reads it. The output is Android's AudioTrack: cpal needs AAudio, a
//! library that Android 7 does not have. While the sound runs, a foreground service keeps the app going behind others.

use std::os::fd::{FromRawFd, OwnedFd};
use std::path::PathBuf;
use std::sync::atomic::{AtomicBool, AtomicI32, Ordering::Relaxed};
use std::sync::{Arc, Mutex, OnceLock};
use std::thread;

use jni::objects::{JFloatArray, JObject};
use jni::sys::{jboolean, jint};
use jni::JNIEnv;
use serde::{de::DeserializeOwned, Deserialize, Serialize};
use tauri::plugin::{Builder, PluginHandle, TauriPlugin};
use tauri::{Manager, Wry};

use super::{player::Queue, SoundService, RATE};

struct Phone {
    handle: PluginHandle<Wry>,
    service: SoundService,
}

static PHONE: OnceLock<Phone> = OnceLock::new();
/// The sound is read; UsbSoundService ends itself when this is false.
static RUNNING: AtomicBool = AtomicBool::new(false);
/// What the output plays, with its number: the thread of an output that ended may still ask once.
static OUTPUT: Mutex<Option<(i32, Arc<Mutex<Queue>>)>> = Mutex::new(None);
static TURN: AtomicI32 = AtomicI32::new(0);

pub fn init() -> TauriPlugin<Wry> {
    Builder::<Wry>::new("sound")
        .setup(|app, api| {
            let handle = api.register_android_plugin("de.kbproductions.gelumpe", "SoundPlugin")?;
            let service = SoundService::default();
            app.manage(service.clone());
            let _ = PHONE.set(Phone { handle, service });
            Ok(())
        })
        .build()
}

/// The error is the word SoundPlugin rejects with, `usb-…` for a text of the page.
fn call<T: DeserializeOwned>(command: &str, payload: impl Serialize) -> Result<T, String> {
    let phone = PHONE.get().ok_or("Der Ton läuft nicht.")?;
    phone
        .handle
        .run_mobile_plugin(command, payload)
        .map_err(|e| e.to_string())
}

#[derive(Deserialize)]
struct Found {
    device: String,
}

pub fn device() -> &'static str {
    match call::<Found>("device", ()) {
        Ok(found) if found.device == "ready" => "ready",
        Ok(found) if found.device == "off" => "off",
        _ => "none",
    }
}

#[derive(Deserialize)]
struct Opened {
    fd: i32,
}

/// Asks the user the first time after the Electribe was plugged in.
pub fn open() -> Result<OwnedFd, String> {
    let Opened { fd } = call("open", ())?;
    // SAFETY: SoundPlugin duplicated it for this call and keeps no copy.
    Ok(unsafe { OwnedFd::from_raw_fd(fd) })
}

#[derive(Deserialize)]
struct Folder {
    path: PathBuf,
}

pub fn folder() -> Result<PathBuf, String> {
    call::<Folder>("folder", ()).map(|f| f.path)
}

/// Without the service the sound runs all the same, as long as the app is in front.
pub fn stay_awake() {
    RUNNING.store(true, Relaxed);
    let _ = call::<serde_json::Value>("stay", ());
}

pub fn rest() {
    RUNNING.store(false, Relaxed);
}

/// Ends the output when dropped.
pub struct Output;

#[derive(Serialize)]
struct Turn {
    turn: i32,
}

pub fn play(queue: Arc<Mutex<Queue>>) -> Result<Output, String> {
    let turn = TURN.fetch_add(1, Relaxed);
    *OUTPUT.lock().map_err(|e| e.to_string())? = Some((turn, queue));
    let output = Output;
    call::<serde_json::Value>("play", Turn { turn })?;
    Ok(output)
}

impl Drop for Output {
    fn drop(&mut self) {
        if let Ok(mut output) = OUTPUT.lock() {
            *output = None;
        }
    }
}

#[no_mangle]
pub extern "system" fn Java_de_kbproductions_gelumpe_UsbSound_fill(
    env: JNIEnv,
    _this: JObject,
    turn: jint,
    block: JFloatArray,
) -> jboolean {
    let queue = match OUTPUT.lock() {
        Ok(output) => match &*output {
            Some((now, queue)) if *now == turn => queue.clone(),
            _ => return 0,
        },
        Err(_) => return 0,
    };
    let Ok(length) = env.get_array_length(&block) else {
        return 0;
    };
    let mut sound = vec![0.0; length as usize];
    if let Ok(mut queue) = queue.lock() {
        queue.play(&mut sound, 2, RATE);
    }
    env.set_float_array_region(&block, 0, &sound).is_ok().into()
}

#[no_mangle]
pub extern "system" fn Java_de_kbproductions_gelumpe_UsbSound_running(
    _env: JNIEnv,
    _this: JObject,
) -> jboolean {
    RUNNING.load(Relaxed).into()
}

/// The app was swiped away. Android calls this on the thread that `call` needs, so the work goes to another one.
#[no_mangle]
pub extern "system" fn Java_de_kbproductions_gelumpe_UsbSound_end(_env: JNIEnv, _this: JObject) {
    if let Some(phone) = PHONE.get() {
        thread::spawn(|| phone.service.stop());
    }
}
