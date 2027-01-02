//! Stem Extractor (also on the phone) and Sample Generator on the user's own computer (site/app/stems-page.mjs, site/app/sample-ai-page.mjs). The
//! installer carries neither a model nor Python: the page asks for one of the models in data/ai-models.json, this module
//! loads its files with their fixed SHA-256 (download.rs), unpacks Python and its packages (runtime.rs) and starts
//! tools/ai/worker.py for a job (job.rs); the phone runs the networks itself (splitter.rs). Everything lies in the app's data folder below `ai`:
//!
//!   files/    models and packages as loaded      runtime/  Python and the unpacked packages
//!   work/     the job that runs                  results/  the songs and samples made so far
//!
//! Errors are short codes ("space", "network", "checksum", "unpack", "busy", "memory", "failed", ...); the page has the
//! words for them in every language.

mod download;
#[cfg(any(target_os = "android", test))]
mod generator;
mod hardware;
mod job;
#[cfg(any(target_os = "android", test))]
mod litert;
mod lock;
mod runtime;
#[cfg(any(target_os = "android", test))]
mod spleeter;
#[cfg(any(target_os = "android", test))]
mod splitter;
#[cfg(any(target_os = "android", test))]
mod tokenizer;

use std::fs;
use std::path::{Path, PathBuf};
use std::sync::atomic::{AtomicBool, Ordering};
use std::sync::{Arc, Mutex, MutexGuard};

use serde::Serialize;
use serde_json::Value;
use tauri::ipc::{Request, Response};
use tauri::{AppHandle, Manager, State, WebviewWindow};

use crate::midi::trusted_origin;
use crate::open_file::sent_bytes;
use hardware::Hardware;
use job::{Job, Order};
use lock::{lock, Model};

/// A model that is being loaded, or the last one that failed.
#[derive(Clone, Default, Serialize)]
pub struct Install {
    model: String,
    done: u64,
    total: u64,
    unpacking: bool,
    /// Set when it stopped: a code of ours, or "cancelled".
    error: Option<String>,
}

#[derive(Default)]
struct Shared {
    install: Mutex<Option<Install>>,
    cancel: AtomicBool,
    job: Mutex<Option<Job>>,
    child: Mutex<Option<job::Child>>,
}

#[derive(Default, Clone)]
pub struct Ai(Arc<Shared>);

/// A model as the page shows it.
#[derive(Serialize)]
struct Offer {
    id: &'static str,
    tool: &'static str,
    stems: &'static [String],
    /// Memory in GB the computer should have.
    ram: u64,
    /// "mlx" runs on the Mac's graphics unit, the others on the processor. None: nothing runs it on this computer.
    engine: Option<&'static str>,
    size: u64,
    missing: u64,
    /// Storage the engine takes on top at the first run.
    room: u64,
    installed: bool,
}

#[derive(Serialize)]
pub struct Status {
    hardware: Hardware,
    free: u64,
    models: Vec<Offer>,
    install: Option<Install>,
    job: Option<Job>,
}

fn held<T>(slot: &Mutex<T>) -> MutexGuard<'_, T> {
    slot.lock().unwrap_or_else(|broken| broken.into_inner())
}

fn allow(window: &WebviewWindow) -> Result<(), String> {
    let url = window.url().map_err(|e| e.to_string())?;
    trusted_origin(window.label(), url.as_str())
        .then_some(())
        .ok_or_else(|| "forbidden".into())
}

fn folder(app: &AppHandle) -> Result<PathBuf, String> {
    let root = app
        .path()
        .app_local_data_dir()
        .map_err(|e| e.to_string())?
        .join("ai");
    fs::create_dir_all(&root).map_err(|e| e.to_string())?;
    Ok(root)
}

async fn blocking<T: Send + 'static>(
    window: &WebviewWindow,
    work: impl FnOnce(PathBuf) -> Result<T, String> + Send + 'static,
) -> Result<T, String> {
    allow(window)?;
    let root = folder(window.app_handle())?;
    tauri::async_runtime::spawn_blocking(move || work(root))
        .await
        .map_err(|e| e.to_string())?
}

fn offer(root: &Path, model: &'static Model, hardware: &Hardware) -> Offer {
    let plan = model.plan(hardware.platform, hardware.major);
    Offer {
        id: &model.id,
        tool: &model.tool,
        stems: &model.stems,
        ram: plan.map_or(model.ram, |p| p.ram),
        room: plan.map_or(0, |p| p.room),
        engine: plan.map(|p| p.engine),
        size: plan.map_or(0, |p| p.size()),
        missing: plan.map_or(0, |p| p.missing(root)),
        installed: plan.is_some_and(|p| p.installed(root)),
    }
}

#[tauri::command]
pub async fn ai_status(window: WebviewWindow, state: State<'_, Ai>) -> Result<Status, String> {
    let shared = state.0.clone();
    blocking(&window, move |root| {
        let hardware = hardware::read();
        let models = lock().models.iter();
        Ok(Status {
            free: hardware::free_space(&root),
            models: models
                .map(|m| offer(&root, m, &hardware))
                // A phone shows only what is made for phones.
                .filter(|o| o.engine.is_some() || cfg!(desktop))
                .collect(),
            hardware,
            install: held(&shared.install).clone(),
            job: held(&shared.job).clone(),
        })
    })
    .await
}

/// Starts loading a model, or goes on where a stopped load ended. The page follows it with ai_status.
#[tauri::command]
pub async fn ai_install(
    window: WebviewWindow,
    state: State<'_, Ai>,
    model: String,
) -> Result<(), String> {
    let shared = state.0.clone();
    blocking(&window, move |root| {
        let hardware = hardware::read();
        let plan = lock()
            .model(&model)
            .and_then(|m| m.plan(hardware.platform, hardware.major))
            .ok_or("unsupported")?;
        {
            let mut install = held(&shared.install);
            if install.as_ref().is_some_and(|i| i.error.is_none()) {
                return Err("busy".into());
            }
            *install = Some(Install {
                model,
                ..Install::default()
            });
        }
        shared.cancel.store(false, Ordering::SeqCst);
        std::thread::spawn(move || {
            let tell = |change: &dyn Fn(&mut Install)| {
                if let Some(install) = held(&shared.install).as_mut() {
                    change(install);
                }
            };
            let free = hardware::free_space(&root);
            let result = plan.install(&root, free, &shared.cancel, &|done, total, unpacking| {
                tell(&|i| (i.done, i.total, i.unpacking) = (done, total, unpacking))
            });
            match result {
                Ok(()) => *held(&shared.install) = None,
                Err(code) => tell(&|i| i.error = Some(code.clone())),
            }
        });
        Ok(())
    })
    .await
}

/// Stops the load; what is there stays for the next try.
#[tauri::command]
pub fn ai_install_stop(window: WebviewWindow, state: State<'_, Ai>) -> Result<(), String> {
    allow(&window)?;
    state.0.cancel.store(true, Ordering::SeqCst);
    Ok(())
}

/// Deletes a model with everything no other loaded model needs.
#[tauri::command]
pub async fn ai_remove(
    window: WebviewWindow,
    state: State<'_, Ai>,
    model: String,
) -> Result<(), String> {
    let shared = state.0.clone();
    blocking(&window, move |root| {
        let loading = held(&shared.install)
            .as_ref()
            .is_some_and(|i| i.error.is_none());
        let working = held(&shared.job)
            .as_ref()
            .is_some_and(|j| j.model == model && j.running());
        if loading || working {
            return Err("busy".into());
        }
        *held(&shared.install) = None;
        let hardware = hardware::read();
        let (gone, kept): (Vec<_>, Vec<_>) = lock()
            .models
            .iter()
            .filter_map(|m| Some((m, m.plan(hardware.platform, hardware.major)?)))
            .partition(|(m, _)| m.id == model);
        let kept: Vec<_> = kept.into_iter().map(|(_, plan)| plan).collect();
        gone.iter()
            .try_for_each(|(_, plan)| plan.remove(&root, &kept))
    })
    .await
}

/// The song for the next job as 16 bit stereo at 44100 Hz, in pieces; `x-first` starts a new one.
#[tauri::command]
pub async fn ai_song(window: WebviewWindow, request: Request<'_>) -> Result<(), String> {
    let first = request.headers().contains_key("x-first");
    let bytes = sent_bytes(&request).map_err(|_| "failed")?;
    blocking(&window, move |root| job::song(&root, first, &bytes)).await
}

#[tauri::command]
pub async fn ai_start(
    window: WebviewWindow,
    state: State<'_, Ai>,
    order: Order,
) -> Result<(), String> {
    let shared = state.0.clone();
    blocking(&window, move |root| {
        let hardware = hardware::read();
        let model = lock().model(&order.model).ok_or("unsupported")?;
        let plan = model
            .plan(hardware.platform, hardware.major)
            .filter(|p| p.installed(&root))
            .ok_or("missing")?;
        {
            let mut slot = held(&shared.job);
            if slot.as_ref().is_some_and(Job::running) {
                return Err("busy".into());
            }
            *slot = Some(Job::new(model, &order));
        }
        let started = job::spawn(&root, model, &plan, &hardware, &order);
        let (mut child, prepared) = match started {
            Ok(started) => started,
            Err(code) => {
                *held(&shared.job) = None;
                return Err(code);
            }
        };
        let output = child.stdout.take();
        *held(&shared.child) = Some(child);
        std::thread::spawn(move || {
            let answer = job::follow(output, |share| {
                if let Some(job) = held(&shared.job).as_mut() {
                    job.progress = share;
                }
            });
            if let Some(mut child) = held(&shared.child).take() {
                let _ = child.wait();
            }
            let mut slot = held(&shared.job);
            let Some(job) = slot.as_mut() else { return };
            // Stopped by the user: nothing is kept.
            if job.stopped {
                job::clear(&root);
                *slot = None;
                return;
            }
            match answer.and_then(|done| job::keep(&root, &prepared, job, done)) {
                Ok(id) => job.result = Some(id),
                Err(code) => {
                    job::clear(&root);
                    job.error = Some(code);
                }
            }
        });
        Ok(())
    })
    .await
}

/// Stops the running job, or takes the finished one's line away.
#[tauri::command]
pub fn ai_stop(window: WebviewWindow, state: State<'_, Ai>) -> Result<(), String> {
    allow(&window)?;
    state.stop();
    Ok(())
}

impl Ai {
    /// Ends a running worker; also on quit, so none outlives the app.
    pub fn stop(&self) {
        let mut slot = held(&self.0.job);
        match slot.as_mut() {
            Some(job) if job.running() => {
                job.stopped = true;
                if let Some(child) = held(&self.0.child).as_mut() {
                    let _ = child.kill();
                }
            }
            _ => *slot = None,
        }
    }

    pub fn shut_down(&self) {
        self.0.cancel.store(true, Ordering::SeqCst);
        self.stop();
    }
}

/// The songs or samples made so far, the newest first, each as its info.json.
#[tauri::command]
pub async fn ai_results(window: WebviewWindow, tool: String) -> Result<Vec<Value>, String> {
    blocking(&window, move |root| job::results(&root, &tool)).await
}

/// One sound file of a result.
#[tauri::command]
pub async fn ai_result_read(
    window: WebviewWindow,
    tool: String,
    id: String,
    name: String,
) -> Result<Response, String> {
    blocking(&window, move |root| {
        let path = job::result(&root, &tool, &id)?.join(job::sound(&name)?);
        fs::read(path).map_err(|_| "missing".into())
    })
    .await
    .map(Response::new)
}

#[tauri::command]
pub async fn ai_result_remove(
    window: WebviewWindow,
    tool: String,
    id: String,
) -> Result<(), String> {
    blocking(&window, move |root| {
        fs::remove_dir_all(job::result(&root, &tool, &id)?).map_err(|_| "failed".into())
    })
    .await
}
