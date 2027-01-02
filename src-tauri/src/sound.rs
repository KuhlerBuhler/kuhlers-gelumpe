//! The Electribe's sound over USB (docs/hintergrund/usb.md, "Woher der Ton kommt"): BLECHTRIBE's USB AUDIO gives the device a
//! second interface with 16 bit stereo at 48 kHz. The app reads it, plays it on the computer's output and writes recordings.
//! The device leaves out what nobody fetches in time, so the reading has a thread of its own and hands on without waiting.

#[cfg(target_os = "android")]
pub mod android;
mod files;
mod player;
mod usb;

pub use files::*;

use std::sync::atomic::{AtomicBool, AtomicU32, AtomicU64, Ordering::Relaxed};
use std::sync::{mpsc, Arc, Mutex, MutexGuard, PoisonError};
use std::thread::{self, JoinHandle};
use std::time::Duration;

use serde::Serialize;
use tauri::{State, WebviewWindow};

use crate::midi::trusted_origin;
use player::Player;
use usb::Answer;

pub const RATE: u32 = 48_000;
/// Left and right, 16 bit each.
pub const FRAME: usize = 4;

/// What the threads of one running sound tell the page.
#[derive(Default)]
struct Stats {
    level: AtomicU32,
    lost: AtomicBool,
    answer: Mutex<Option<Answer>>,
    recorded: AtomicU64,
    faults: Mutex<Faults>,
    write_error: Mutex<Option<String>>,
}

/// What a recording lacks: places where sound is missing, the frames missing there as far as the device counted them, and the
/// ms in which the Electribe sampled for itself and sent silence.
#[derive(Clone, Copy, Default, Debug, PartialEq, Serialize)]
#[serde(rename_all = "camelCase")]
pub struct Faults {
    gaps: u32,
    lost_frames: u32,
    paused_ms: u32,
}

impl Faults {
    /// Adds what happened between two answers of the device that lie `ms` apart.
    fn add(&mut self, before: &Answer, now: &Answer, ms: u32) {
        let late = now.late.wrapping_sub(before.late);
        let lost = now.lost.wrapping_sub(before.lost);
        self.gaps += late + u32::from(lost > 0);
        self.lost_frames += lost;
        if now.state == usb::BLOCKED {
            self.paused_ms += ms;
        }
    }
}

type Tap = Arc<Mutex<Option<mpsc::Sender<Vec<u8>>>>>;

struct Recording {
    name: String,
    writer: JoinHandle<()>,
}

/// The sound while somebody listens or records.
struct Running {
    stop: Arc<AtomicBool>,
    threads: Vec<JoinHandle<()>>,
    stats: Arc<Stats>,
    tap: Tap,
    queue: Arc<Mutex<player::Queue>>,
    player: Option<Player>,
    recording: Option<Recording>,
}

#[derive(Default)]
struct Inner {
    running: Option<Running>,
    /// How loud the computer plays, 0 to 1; full until the page says.
    volume: Option<f32>,
}

#[derive(Clone, Default)]
pub struct SoundService(Arc<Mutex<Inner>>);

#[derive(Serialize)]
#[serde(rename_all = "camelCase")]
pub struct Now {
    /// none: no Electribe on USB, off: one without the sound interface, ready.
    device: &'static str,
    listening: bool,
    recording: Option<String>,
    /// Of the recording, in ms.
    length: u64,
    /// The loudest value since the last question, 0 to 1.
    level: f32,
    /// The device's own state (usb.rs), None until it answered.
    state: Option<u8>,
    faults: Faults,
    /// The cable was pulled or the Electribe switched off while the sound ran.
    lost: bool,
    error: Option<String>,
}

#[derive(Serialize)]
#[serde(rename_all = "camelCase")]
pub struct Recorded {
    name: String,
    length: u64,
    faults: Faults,
    error: Option<String>,
}

const ASK: Duration = Duration::from_millis(250);

impl SoundService {
    /// A panic in the USB library while the device opens leaves `Inner` as it was: the next call starts afresh.
    fn lock(&self) -> MutexGuard<'_, Inner> {
        self.0.lock().unwrap_or_else(PoisonError::into_inner)
    }

    fn now(&self) -> Result<Now, String> {
        let mut inner = self.lock();
        // After a pulled cable the recording is closed here; the page asks at least twice a second while the sound runs.
        let lost = inner
            .running
            .as_ref()
            .is_some_and(|r| r.stats.lost.load(Relaxed));
        let Some(run) = &inner.running else {
            drop(inner);
            return Ok(Now {
                device: usb::device(),
                listening: false,
                recording: None,
                length: 0,
                level: 0.0,
                state: None,
                faults: Faults::default(),
                lost: false,
                error: None,
            });
        };
        let answer = *run.stats.answer.lock().map_err(|e| e.to_string())?;
        let now = Now {
            device: if lost { "none" } else { "ready" },
            listening: run.player.is_some(),
            recording: run.recording.as_ref().map(|r| r.name.clone()),
            length: run.stats.recorded.load(Relaxed) * 1000 / u64::from(RATE),
            level: run.stats.level.swap(0, Relaxed) as f32 / 32768.0,
            state: answer.map(|a| a.state),
            faults: *run.stats.faults.lock().map_err(|e| e.to_string())?,
            lost,
            error: run
                .stats
                .write_error
                .lock()
                .map_err(|e| e.to_string())?
                .clone(),
        };
        if lost {
            if let Some(run) = inner.running.take() {
                end(run);
            }
        }
        Ok(now)
    }

    fn listen(&self, on: bool) -> Result<(), String> {
        let mut inner = self.lock();
        if on {
            let run = running(&mut inner)?;
            if run.player.is_none() {
                run.player = Some(Player::start(run.queue.clone())?);
            }
        } else if let Some(run) = &mut inner.running {
            run.player = None;
        }
        settle(&mut inner);
        Ok(())
    }

    /// Only what is heard: a recording and the level keep what the device sends.
    fn volume(&self, volume: f32) -> Result<(), String> {
        let mut inner = self.lock();
        inner.volume = Some(volume);
        if let Some(run) = &inner.running {
            run.queue.lock().map_err(|e| e.to_string())?.volume(volume);
        }
        Ok(())
    }

    fn record(&self, name: &str) -> Result<(), String> {
        let mut inner = self.lock();
        if inner
            .running
            .as_ref()
            .is_some_and(|r| r.recording.is_some())
        {
            return Err("Es läuft schon eine Aufnahme.".into());
        }
        let wav = Wav::create(&folder()?, name)?;
        let run = match running(&mut inner) {
            Ok(run) => run,
            Err(e) => {
                let _ = wav.discard();
                return Err(e);
            }
        };
        let (send, receive) = mpsc::channel::<Vec<u8>>();
        run.stats.recorded.store(0, Relaxed);
        *run.stats.faults.lock().map_err(|e| e.to_string())? = Faults::default();
        *run.stats.write_error.lock().map_err(|e| e.to_string())? = None;
        let stats = run.stats.clone();
        let writer = thread::spawn(move || write(wav, receive, &stats));
        *run.tap.lock().map_err(|e| e.to_string())? = Some(send);
        run.recording = Some(Recording {
            name: name.into(),
            writer,
        });
        Ok(())
    }

    fn record_stop(&self) -> Result<Option<Recorded>, String> {
        let mut inner = self.lock();
        let Some(run) = &mut inner.running else {
            return Ok(None);
        };
        let recorded = finish(run);
        settle(&mut inner);
        Ok(recorded)
    }

    /// Before the app ends: closes a recording and gives the device free.
    pub fn stop(&self) {
        if let Some(run) = self.lock().running.take() {
            end(run);
        }
    }
}

fn write(mut wav: Wav, receive: mpsc::Receiver<Vec<u8>>, stats: &Stats) {
    let mut failed = None;
    for bytes in receive {
        if failed.is_some() {
            continue;
        }
        match wav.add(&bytes) {
            Ok(()) => stats.recorded.store(wav.frames(), Relaxed),
            Err(e) => failed = Some(e),
        }
    }
    if let Some(e) = wav.finish().err().or(failed) {
        if let Ok(mut slot) = stats.write_error.lock() {
            *slot = Some(e.to_string());
        }
    }
}

fn finish(run: &mut Running) -> Option<Recorded> {
    let recording = run.recording.take()?;
    // Without its sender the writer takes what still waits and ends.
    if let Ok(mut tap) = run.tap.lock() {
        *tap = None;
    }
    let _ = recording.writer.join();
    Some(Recorded {
        name: recording.name,
        length: run.stats.recorded.load(Relaxed) * 1000 / u64::from(RATE),
        faults: run.stats.faults.lock().map(|f| *f).unwrap_or_default(),
        error: run.stats.write_error.lock().ok().and_then(|e| e.clone()),
    })
}

fn end(mut run: Running) {
    run.stop.store(true, Relaxed);
    run.player = None;
    finish(&mut run);
    for thread in run.threads {
        let _ = thread.join();
    }
}

/// The sound ends when nobody listens and nobody records.
fn settle(inner: &mut Inner) {
    if inner
        .running
        .as_ref()
        .is_some_and(|r| r.player.is_none() && r.recording.is_none())
    {
        if let Some(run) = inner.running.take() {
            end(run);
        }
    }
}

fn running(inner: &mut Inner) -> Result<&mut Running, String> {
    if inner
        .running
        .as_ref()
        .is_some_and(|r| r.stats.lost.load(Relaxed))
    {
        if let Some(run) = inner.running.take() {
            end(run);
        }
    }
    if inner.running.is_none() {
        inner.running = Some(start(inner.volume.unwrap_or(1.0))?);
    }
    inner
        .running
        .as_mut()
        .ok_or_else(|| "Der Ton läuft nicht.".into())
}

fn start(volume: f32) -> Result<Running, String> {
    let source = usb::Source::open()?;
    let asked = source.question();
    #[cfg(target_os = "android")]
    android::stay_awake();
    let stop = Arc::new(AtomicBool::new(false));
    let stats = Arc::new(Stats::default());
    let tap: Tap = Arc::default();
    let queue = Arc::new(Mutex::new(player::Queue::with_volume(volume)));

    let reader = {
        let (stop, stats, tap, queue) = (stop.clone(), stats.clone(), tap.clone(), queue.clone());
        thread::spawn(move || {
            let ended = source.read(&stop, |bytes, click| {
                stats.level.fetch_max(peak(bytes), Relaxed);
                if let Ok(mut queue) = queue.lock() {
                    queue.push(bytes);
                    if let Some(click) = click {
                        queue.click(click);
                    }
                }
                if let Ok(tap) = tap.lock() {
                    if let Some(tap) = &*tap {
                        let _ = tap.send(bytes.to_vec());
                    }
                }
            });
            if ended.is_err() {
                // The recording is whole from here on, however late the page asks.
                if let Ok(mut tap) = tap.lock() {
                    *tap = None;
                }
                stats.lost.store(true, Relaxed);
            }
            #[cfg(target_os = "android")]
            android::rest();
        })
    };
    let asker = {
        let (stop, stats) = (stop.clone(), stats.clone());
        thread::spawn(move || {
            while !stop.load(Relaxed) && !stats.lost.load(Relaxed) {
                if let Some(now) = asked.ask() {
                    if let (Ok(mut answer), Ok(mut faults)) =
                        (stats.answer.lock(), stats.faults.lock())
                    {
                        if let Some(before) = answer.replace(now) {
                            faults.add(&before, &now, ASK.as_millis() as u32);
                        }
                    }
                }
                thread::sleep(ASK);
            }
        })
    };
    Ok(Running {
        stop,
        threads: vec![reader, asker],
        stats,
        tap,
        queue,
        player: None,
        recording: None,
    })
}

fn peak(bytes: &[u8]) -> u32 {
    bytes
        .as_chunks::<2>()
        .0
        .iter()
        .map(|b| u32::from(i16::from_le_bytes([b[0], b[1]]).unsigned_abs()))
        .max()
        .unwrap_or(0)
}

pub(super) fn allow(window: &WebviewWindow) -> Result<(), String> {
    let address = window.url().map_err(|e| e.to_string())?;
    if trusted_origin(window.label(), address.as_str()) {
        Ok(())
    } else {
        Err("Nur das lokale Hauptfenster darf den Ton holen.".into())
    }
}

async fn run<T: Send + 'static>(
    window: WebviewWindow,
    service: State<'_, SoundService>,
    work: impl FnOnce(SoundService) -> Result<T, String> + Send + 'static,
) -> Result<T, String> {
    allow(&window)?;
    let service = service.inner().clone();
    tauri::async_runtime::spawn_blocking(move || work(service))
        .await
        .map_err(|e| e.to_string())?
}

#[tauri::command]
pub async fn sound_state(
    window: WebviewWindow,
    service: State<'_, SoundService>,
) -> Result<Now, String> {
    run(window, service, |s| s.now()).await
}

#[tauri::command]
pub async fn sound_listen(
    window: WebviewWindow,
    service: State<'_, SoundService>,
    on: bool,
) -> Result<(), String> {
    run(window, service, move |s| s.listen(on)).await
}

#[tauri::command]
pub async fn sound_volume(
    window: WebviewWindow,
    service: State<'_, SoundService>,
    volume: f32,
) -> Result<(), String> {
    run(window, service, move |s| s.volume(volume)).await
}

#[tauri::command]
pub async fn sound_record(
    window: WebviewWindow,
    service: State<'_, SoundService>,
    name: String,
) -> Result<(), String> {
    run(window, service, move |s| s.record(&name)).await
}

#[tauri::command]
pub async fn sound_record_stop(
    window: WebviewWindow,
    service: State<'_, SoundService>,
) -> Result<Option<Recorded>, String> {
    run(window, service, |s| s.record_stop()).await
}

#[cfg(test)]
mod tests {
    use super::*;

    fn answer(state: u8, late: u32, lost: u32) -> Answer {
        Answer { state, late, lost }
    }

    #[test]
    fn a_recording_counts_what_is_missing_and_the_pause() {
        let mut faults = Faults::default();
        faults.add(&answer(1, 7, 900), &answer(1, 7, 900), 250);
        assert_eq!(faults, Faults::default());
        faults.add(&answer(1, 7, 900), &answer(1, 8, 1380), 250);
        assert_eq!((faults.gaps, faults.lost_frames), (2, 480));
        faults.add(&answer(1, 8, 1380), &answer(2, 8, 1380), 250);
        assert_eq!(faults.paused_ms, 250);
        // The device's counters run over.
        faults.add(&answer(1, u32::MAX, 0), &answer(1, 0, 0), 250);
        assert_eq!(faults.gaps, 3);
    }

    #[test]
    fn the_sound_answers_after_a_panic_while_it_was_locked() {
        let service = SoundService::default();
        let other = service.clone();
        let crashed = thread::spawn(move || {
            let _inner = other.lock();
            panic!("the USB library fails while the device opens");
        });
        assert!(crashed.join().is_err());
        assert!(service.0.is_poisoned());
        assert_eq!(service.listen(false), Ok(()));
        assert!(service.record_stop().is_ok_and(|r| r.is_none()));
    }

    #[test]
    fn the_volume_is_kept_for_the_next_time_somebody_listens() {
        let service = SoundService::default();
        assert_eq!(service.lock().volume, None);
        assert_eq!(service.volume(0.25), Ok(()));
        assert_eq!(service.lock().volume, Some(0.25));
    }

    #[test]
    fn the_level_is_the_loudest_value_of_both_sides() {
        let bytes: Vec<u8> = [100i16, -3000, 20, i16::MIN]
            .iter()
            .flat_map(|v| v.to_le_bytes())
            .collect();
        assert_eq!(peak(&bytes[..4]), 3000);
        assert_eq!(peak(&bytes), 32768);
        assert_eq!(peak(&[]), 0);
    }
}
