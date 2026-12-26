//! Splits a song into stems on the phone, where no Python runs. The same steps as tools/ai/splitter.py, which explains
//! them; the messages are those of tools/ai/worker.py, so job.rs reads both alike.

use std::fs::{self, File};
use std::io::{self, BufReader, BufWriter, PipeReader, Read, Seek, SeekFrom, Write};
use std::path::{Path, PathBuf};
use std::sync::atomic::{AtomicBool, Ordering};
use std::sync::{Arc, Mutex};

use ort::environment::Environment;
use ort::session::Session;
use ort::value::TensorRef;
use rustfft::num_complex::Complex32;
use rustfft::FftPlanner;
use serde_json::{json, Value};

use super::runtime::library_name;
use super::spleeter::{networks, stems, BINS, FRAMES};

pub const RATE: u32 = 44_100;
const FRAME: usize = 4096;
const STEP: usize = 1024;
const HALF: usize = FRAME / 2;
const EPSILON: f32 = 1e-10;

type Result<T> = std::result::Result<T, String>;
type Sample = [f32; 2];

pub fn storage(error: io::Error) -> String {
    match error.kind() {
        io::ErrorKind::StorageFull => "space".into(),
        _ => "write".into(),
    }
}

/// A running job as job.rs handles a program: its messages, and a way to end it.
pub struct Worker {
    pub stdout: Option<PipeReader>,
    stopped: Arc<AtomicBool>,
}

impl Worker {
    pub fn start(job: Value) -> io::Result<Self> {
        let (stdout, mut messages) = io::pipe()?;
        let stopped = Arc::new(AtomicBool::new(false));
        let stop = stopped.clone();
        std::thread::Builder::new()
            .name("ai".into())
            .spawn(move || {
                let mut last = -1.0;
                let mut tell = |message: Value| {
                    let _ = writeln!(messages, "{message}");
                };
                let work = match job["task"].as_str() {
                    Some("generate") => super::generator::run,
                    _ => run,
                };
                let result = work(&job, &stop, &mut |share: f64| {
                    if share - last >= 0.002 || share >= 1.0 {
                        last = share;
                        tell(json!({ "progress": share }));
                    }
                });
                tell(match result {
                    Ok(done) => json!({ "done": done }),
                    Err(error) => {
                        let text = error.to_lowercase();
                        let memory = ["allocate", "bad_alloc", "out of memory"];
                        let code = match text.as_str() {
                            "space" | "write" | "missing" => text.as_str(),
                            _ if memory.iter().any(|word| text.contains(word)) => "memory",
                            _ => "failed",
                        };
                        json!({ "error": code, "detail": error })
                    }
                });
            })?;
        Ok(Self {
            stdout: Some(stdout),
            stopped,
        })
    }

    /// Ends the job after the network that is running.
    pub fn kill(&mut self) -> io::Result<()> {
        self.stopped.store(true, Ordering::SeqCst);
        Ok(())
    }

    /// The messages end with the job, so there is nothing left to wait for once they are read.
    pub fn wait(&mut self) -> io::Result<()> {
        Ok(())
    }
}

/// The song as the page sent it: 16 bit stereo without a header.
struct Song {
    file: File,
    length: usize,
}

impl Song {
    fn open(path: &Path) -> Result<Self> {
        let file = File::open(path).map_err(|_| "missing")?;
        let length = file.metadata().map_err(|_| "missing")?.len() as usize / 4;
        Ok(Self { file, length })
    }

    /// Fills `piece` from the sample `start` on; silence before the song and after it.
    fn read(&mut self, start: i64, piece: &mut [Sample]) -> Result<()> {
        piece.fill([0.0; 2]);
        let from = start.max(0) as usize;
        let offset = (from as i64 - start) as usize;
        let count = self.length.saturating_sub(from);
        let count = count.min(piece.len().saturating_sub(offset));
        let mut bytes = vec![0; count * 4];
        self.file
            .seek(SeekFrom::Start(from as u64 * 4))
            .and_then(|_| self.file.read_exact(&mut bytes))
            .map_err(|_| "missing")?;
        for (sample, raw) in piece[offset..].iter_mut().zip(bytes.as_chunks::<4>().0) {
            *sample = [
                f32::from(i16::from_le_bytes([raw[0], raw[1]])) / 32768.0,
                f32::from(i16::from_le_bytes([raw[2], raw[3]])) / 32768.0,
            ];
        }
        Ok(())
    }
}

/// Turns what the networks said, one [2, FRAMES, BINS] per stem, into the part of the mix that belongs to each stem.
fn masks(outputs: &mut [Vec<f32>], softmax: bool) {
    let share = EPSILON / outputs.len() as f32;
    for at in 0..2 * FRAMES * BINS {
        let most = match softmax {
            true => outputs.iter().map(|o| o[at]).fold(f32::MIN, f32::max),
            false => 0.0,
        };
        let mut sum = EPSILON;
        for output in outputs.iter_mut() {
            let value = match softmax {
                true => (output[at] - most).exp(),
                false => output[at],
            };
            output[at] = value * value;
            sum += output[at];
        }
        for output in outputs.iter_mut() {
            output[at] = (output[at] + share) / sum;
        }
    }
}

/// Splits the song of `length` samples: `read` gives a piece of it, `predict` runs one stem's network, `write` takes a
/// stem's next samples.
fn separate(
    length: usize,
    count: usize,
    softmax: bool,
    mut read: impl FnMut(i64, &mut [Sample]) -> Result<()>,
    mut predict: impl FnMut(usize, &[f32]) -> Result<Vec<f32>>,
    mut write: impl FnMut(usize, &[Sample]) -> Result<()>,
    progress: &mut dyn FnMut(f64),
) -> Result<()> {
    let window: Vec<f32> = (0..FRAME)
        .map(|n| (0.5 - 0.5 * (std::f64::consts::TAU * n as f64 / FRAME as f64).cos()) as f32)
        .collect();
    let mut planner = FftPlanner::new();
    let (forward, inverse) = (
        planner.plan_fft_forward(FRAME),
        planner.plan_fft_inverse(FRAME),
    );
    let mut scratch = vec![
        Complex32::default();
        forward
            .get_inplace_scratch_len()
            .max(inverse.get_inplace_scratch_len())
    ];
    let mut buffer = vec![Complex32::default(); FRAME];
    let total = (length + FRAME).div_ceil(STEP);
    let mut tails = vec![vec![[0.0; 2]; FRAME - STEP]; count];
    let (mut skip, mut left) = (FRAME, length);
    let mut spectra = [
        vec![Complex32::default(); FRAMES * (HALF + 1)],
        vec![Complex32::default(); FRAMES * (HALF + 1)],
    ];
    let mut mix = vec![0.0; 2 * FRAMES * BINS];
    for first in (0..total).step_by(FRAMES) {
        let frames = FRAMES.min(total - first);
        // The song starts one frame late, so its first samples lie under a whole window.
        let mut piece = vec![[0.0; 2]; frames * STEP + FRAME - STEP];
        read((first * STEP) as i64 - FRAME as i64, &mut piece)?;
        mix.fill(0.0);
        for frame in 0..frames {
            // Both channels in one transform: left as the real part, right as the imaginary one.
            for ((value, sample), weight) in
                buffer.iter_mut().zip(&piece[frame * STEP..]).zip(&window)
            {
                *value = Complex32::new(sample[0] * weight, sample[1] * weight);
            }
            forward.process_with_scratch(&mut buffer, &mut scratch);
            for bin in 0..=HALF {
                let (a, b) = (buffer[bin], buffer[(FRAME - bin) % FRAME].conj());
                let right = (a - b) * 0.5;
                let sides = [(a + b) * 0.5, Complex32::new(right.im, -right.re)];
                for (side, value) in sides.into_iter().enumerate() {
                    spectra[side][frame * (HALF + 1) + bin] = value;
                    if bin < BINS {
                        mix[(side * FRAMES + frame) * BINS + bin] = value.norm();
                    }
                }
            }
        }
        let mut outputs = Vec::with_capacity(count);
        for stem in 0..count {
            outputs.push(predict(stem, &mix)?);
            let done = first as f64 + frames as f64 * (stem + 1) as f64 / count as f64;
            progress(done / total as f64);
        }
        masks(&mut outputs, softmax);
        let last = first + frames == total;
        let ready = if last { piece.len() } else { frames * STEP };
        let from = skip.min(ready);
        let kept = (ready - from).min(left);
        for (stem, mask) in outputs.iter().enumerate() {
            let mut sums = vec![[0.0; 2]; piece.len()];
            sums[..FRAME - STEP].copy_from_slice(&tails[stem]);
            for frame in 0..frames {
                let row = |side: usize| &mask[(side * FRAMES + frame) * BINS..][..BINS];
                // Above 11 kHz, where the network does not look, the stem gets the mean of its mask.
                let above = [0, 1].map(|side| row(side).iter().sum::<f32>() / BINS as f32);
                for bin in 0..=HALF {
                    let [left, right] = [0, 1].map(|side| {
                        let share = if bin < BINS {
                            row(side)[bin]
                        } else {
                            above[side]
                        };
                        spectra[side][frame * (HALF + 1) + bin] * share
                    });
                    buffer[bin] = Complex32::new(left.re - right.im, left.im + right.re);
                    if bin > 0 && bin < HALF {
                        buffer[FRAME - bin] =
                            Complex32::new(left.re + right.im, right.re - left.im);
                    }
                }
                inverse.process_with_scratch(&mut buffer, &mut scratch);
                for ((sum, value), weight) in
                    sums[frame * STEP..].iter_mut().zip(&buffer).zip(&window)
                {
                    let weight = weight * (2.0 / 3.0) / FRAME as f32;
                    sum[0] += value.re * weight;
                    sum[1] += value.im * weight;
                }
            }
            tails[stem].copy_from_slice(&sums[frames * STEP..]);
            write(stem, &sums[from..from + kept])?;
        }
        skip -= from;
        left -= kept;
    }
    Ok(())
}

/// 16 bit stereo WAV of the raw samples in `source`, each times `gain`.
pub fn write_wav(source: &Path, target: &Path, length: usize, gain: f32) -> Result<()> {
    let size = length as u32 * 4;
    let mut out = BufWriter::with_capacity(1 << 18, File::create(target).map_err(storage)?);
    let mut header = Vec::with_capacity(44);
    header.extend_from_slice(b"RIFF");
    header.extend_from_slice(&(size + 36).to_le_bytes());
    header.extend_from_slice(b"WAVEfmt \x10\0\0\0\x01\0\x02\0");
    header.extend_from_slice(&RATE.to_le_bytes());
    header.extend_from_slice(&(RATE * 4).to_le_bytes());
    header.extend_from_slice(b"\x04\0\x10\0data");
    header.extend_from_slice(&size.to_le_bytes());
    out.write_all(&header).map_err(storage)?;
    let mut raw = BufReader::with_capacity(1 << 18, File::open(source).map_err(storage)?);
    let mut value = [0; 4];
    for _ in 0..length * 2 {
        raw.read_exact(&mut value).map_err(storage)?;
        let sample = (f32::from_le_bytes(value) * gain).round_ties_even() as i16;
        out.write_all(&sample.to_le_bytes()).map_err(storage)?;
    }
    out.flush().map_err(storage)
}

/// ONNX Runtime allows one environment per process and says so even after it was dropped: the next song needs the same.
fn runtime(library: &Path) -> Result<Environment> {
    static RUNTIME: Mutex<Option<Environment>> = Mutex::new(None);
    let mut kept = RUNTIME.lock().unwrap_or_else(|e| e.into_inner());
    if let Some(runtime) = kept.as_ref() {
        return Ok(runtime.clone());
    }
    let builder = ort::init_from(library).map_err(|e| e.to_string())?;
    let runtime = builder.with_telemetry(false).build();
    let runtime = runtime.map_err(|e| e.to_string())?;
    *kept = Some(runtime.clone());
    Ok(runtime)
}

/// The network of each stem, ready to run.
fn sessions(library: &Path, files: &[PathBuf], threads: usize) -> Result<Vec<Session>> {
    let runtime = runtime(library)?;
    files
        .iter()
        .map(|file| {
            // Without its pool the runtime gives the memory of a layer back at once: 1.2 instead of 1.7 GB for 4 stems.
            let processor = ort::ep::CPU::default().with_arena_allocator(false).build();
            Session::builder(&runtime)
                .and_then(|b| Ok(b.with_intra_threads(threads)?))
                .and_then(|b| Ok(b.with_memory_pattern(false)?))
                // KleidiAI trusts the kernel's word on SME; Android's emulator on an M5 announces it and then stops the
                // app at `rdsvl`. Without it a song takes as long.
                .and_then(|b| Ok(b.with_config_entry("mlas.disable_kleidiai", "1")?))
                .and_then(|b| Ok(b.with_execution_providers([processor])?))
                .and_then(|mut b| b.commit_from_file(file))
                .map_err(|e| e.to_string())
        })
        .collect()
}

fn run(job: &Value, stopped: &AtomicBool, progress: &mut dyn FnMut(f64)) -> Result<Value> {
    let path = |value: &Value| PathBuf::from(value.as_str().unwrap_or_default());
    let count = job["stems"].as_array().map_or(0, Vec::len);
    let out = path(&job["out"]);
    let threads = job["threads"].as_u64().unwrap_or(1) as usize;
    let files = networks(&path(&job["files"]["model"]), count)?;
    let mut sessions = sessions(
        &path(&job["site"]).join(library_name("onnx")),
        &files,
        threads,
    )?;
    let mut song = Song::open(&path(&job["input"]))?;
    let length = song.length;
    // The stems get one common gain, known only at the end, so their sum stays the song.
    let raws: Vec<PathBuf> = stems(count)
        .iter()
        .map(|s| out.join(format!("{s}.raw")))
        .collect();
    let mut writers = Vec::with_capacity(count);
    for raw in &raws {
        writers.push(BufWriter::with_capacity(
            1 << 18,
            File::create(raw).map_err(storage)?,
        ));
    }
    let mut peak = 0f32;
    separate(
        length,
        count,
        count == 5,
        |start, piece| song.read(start, piece),
        |stem, mix| {
            if stopped.load(Ordering::SeqCst) {
                return Err("stopped".into());
            }
            let shape = [1usize, 2, FRAMES, BINS];
            let input = TensorRef::from_array_view((shape, mix)).map_err(|e| e.to_string())?;
            let answer = sessions[stem].run(ort::inputs!["mix" => input]);
            let answer = answer.map_err(|e| e.to_string())?;
            let (_, values) = answer[0]
                .try_extract_tensor::<f32>()
                .map_err(|e| e.to_string())?;
            Ok(values.to_vec())
        },
        |stem, samples| {
            for value in samples.as_flattened() {
                peak = peak.max(value.abs());
                writers[stem]
                    .write_all(&value.to_le_bytes())
                    .map_err(storage)?;
            }
            Ok(())
        },
        &mut |share| progress(share * 0.96),
    )?;
    drop(sessions);
    for mut writer in writers {
        writer.flush().map_err(storage)?;
    }
    let gain = 32767.0 / peak.max(1.0);
    for (at, raw) in raws.iter().enumerate() {
        write_wav(raw, &raw.with_extension("wav"), length, gain)?;
        let _ = fs::remove_file(raw);
        progress(0.96 + 0.04 * (at + 1) as f64 / count as f64);
    }
    Ok(json!({ "stems": stems(count), "seconds": length as f64 / f64::from(RATE) }))
}

#[cfg(test)]
mod tests {
    use super::*;

    /// Two networks that share the mix 3 to 1: the stems come out as 9 and 1 tenth of the song, in full length.
    #[test]
    fn the_stems_add_up_to_the_song() {
        let song: Vec<Sample> = (0..700_001)
            .map(|n| [(n as f32 * 0.05).sin() * 0.5, (n as f32 * 0.31).sin() * 0.3])
            .collect();
        let mut made = vec![Vec::new(); 2];
        let mut heard = Vec::new();
        separate(
            song.len(),
            2,
            false,
            |start, piece| {
                for (at, sample) in piece.iter_mut().enumerate() {
                    let at = usize::try_from(start + at as i64).ok();
                    *sample = at.and_then(|at| song.get(at)).copied().unwrap_or_default();
                }
                Ok(())
            },
            |stem, mix| Ok(mix.iter().map(|m| m * [0.75, 0.25][stem]).collect()),
            |stem, samples| {
                made[stem].extend_from_slice(samples);
                Ok(())
            },
            &mut |share| heard.push(share),
        )
        .unwrap();
        assert_eq!(heard.last(), Some(&1.0));
        for (stem, share) in made.iter().zip([0.9, 0.1]) {
            assert_eq!(stem.len(), song.len());
            for (at, (got, sample)) in stem.iter().zip(&song).enumerate() {
                for side in [0, 1] {
                    let wanted = sample[side] * share;
                    assert!(
                        (got[side] - wanted).abs() < 2e-3,
                        "{at}: {} {wanted}",
                        got[side]
                    );
                }
            }
        }
    }

    #[test]
    fn a_softmax_shares_the_mix_out() {
        let mut outputs = vec![vec![2.0; 2 * FRAMES * BINS], vec![1.0; 2 * FRAMES * BINS]];
        masks(&mut outputs, true);
        let less = (-1f32).exp().powi(2);
        assert!((outputs[0][7] - 1.0 / (1.0 + less)).abs() < 1e-6);
        assert!((outputs[0][7] + outputs[1][7] - 1.0).abs() < 1e-6);
    }

    #[test]
    fn a_job_without_its_files_says_so() {
        let mut worker = Worker::start(json!({})).unwrap();
        let mut messages = String::new();
        let mut output = worker.stdout.take().unwrap();
        output.read_to_string(&mut messages).unwrap();
        worker.kill().unwrap();
        worker.wait().unwrap();
        assert!(messages.contains(r#""error":"missing""#), "{messages}");
    }

    /// The real networks: two songs one after the other, to compare with tools/ai/splitter.py.
    /// GELUMPE_AI_JOB=<job.json as job.rs writes it, "site" with the library in it> cargo test --lib a_real_song -- --ignored --nocapture
    #[test]
    #[ignore = "needs a real model"]
    fn a_real_song_is_split() {
        let job = fs::read_to_string(std::env::var("GELUMPE_AI_JOB").unwrap()).unwrap();
        for _ in 0..2 {
            let mut worker = Worker::start(serde_json::from_str(&job).unwrap()).unwrap();
            let mut messages = String::new();
            let mut output = worker.stdout.take().unwrap();
            output.read_to_string(&mut messages).unwrap();
            let last = messages.lines().last().unwrap();
            eprintln!("{last}");
            assert!(last.contains("done"));
        }
    }
}
