//! Makes a sample from a description on the phone, where no Python runs: text encoder, eight sampling steps, decoder. The
//! same steps as `with_litert` in tools/ai/generator.py and Stability's files that it loads. One network is in memory at a time.

use std::fs::{self, File};
use std::io::{self, BufWriter, Read, Seek, SeekFrom, Write};
use std::path::{Path, PathBuf};
use std::sync::atomic::{AtomicBool, Ordering};

use serde_json::{json, Value};

use super::litert::Network;
use super::splitter::{storage, write_wav, RATE};
use super::tokenizer::Tokenizer;

type Result<T> = std::result::Result<T, String>;

/// Google's library in the engine's folder.
pub const LIBRARY: &str = "libLiteRt.so";

const PER_LATENT: usize = 4096;
const CHANNELS: usize = 256;
const STEPS: usize = 8;
const TOKENS: usize = 256;
const WIDTH: usize = 768;
/// Places before the latents that the network always attends to.
const MEMORY: usize = 64;
/// Latents at each side of a decoded window that only give it context.
const TRIM: usize = 16;
/// Shares of the loudest value, see tools/ai/generator.py.
const START_LEVEL: f32 = 0.003_162_277_7;
const END_LEVEL: f32 = 0.001;

/// The text encoder unpacks its table of 256000 words to 786 MB. A copy of the file with only the words of the
/// description needs 60 MB in all and answers the same. These places belong to the encoder_fp16.tflite whose hash is
/// in data/ai-models.json.
const WORDS: u32 = 256_000;
const WORD: u64 = WIDTH as u64 * 2;
const TABLE: u64 = 170_320_848;
const TABLE_ROWS: [u64; 2] = [415_820, 59_668];
const TABLE_SIZE: u64 = 2_416;

fn swap<const N: usize>(file: &mut File, at: u64, old: [u8; N], new: [u8; N]) -> Result<()> {
    let mut there = [0; N];
    file.seek(SeekFrom::Start(at)).map_err(storage)?;
    file.read_exact(&mut there).map_err(storage)?;
    if there != old {
        return Err("another text encoder".into());
    }
    file.seek(SeekFrom::Start(at)).map_err(storage)?;
    file.write_all(&new).map_err(storage)
}

/// The encoder's copy with a table of 256 words. The rest of the table is a hole in the file and takes no storage.
fn short_encoder(whole: &Path) -> Result<PathBuf> {
    let short = whole.with_extension("short.tflite");
    if short.exists() {
        return Ok(short);
    }
    let half = whole.with_extension("short.part");
    let mut from = File::open(whole).map_err(|_| "missing")?;
    let mut to = File::options()
        .create(true)
        .truncate(true)
        .read(true)
        .write(true)
        .open(&half)
        .map_err(storage)?;
    io::copy(&mut (&mut from).take(TABLE), &mut to).map_err(storage)?;
    let end = TABLE + u64::from(WORDS) * WORD;
    from.seek(SeekFrom::Start(end)).map_err(storage)?;
    to.seek(SeekFrom::Start(end)).map_err(storage)?;
    io::copy(&mut from, &mut to).map_err(storage)?;
    let rows = TOKENS as u32;
    for at in TABLE_ROWS {
        swap(&mut to, at, WORDS.to_le_bytes(), rows.to_le_bytes())?;
    }
    let size = |rows: u32| (u64::from(rows) * WORD).to_le_bytes();
    swap(&mut to, TABLE_SIZE, size(WORDS), size(rows))?;
    to.sync_all().map_err(storage)?;
    fs::rename(&half, &short).map_err(storage)?;
    Ok(short)
}

/// What the encoder makes of the description, and which of its places hold a word.
fn understand(
    library: &Path,
    encoder: &Path,
    words: &[i32],
    threads: usize,
) -> Result<(Vec<f32>, Vec<f32>)> {
    let short = short_encoder(encoder)?;
    let mut table = File::open(encoder).map_err(|_| "missing")?;
    let mut rows = vec![0; TOKENS * WORD as usize];
    let ids = words.iter().copied().chain(std::iter::repeat(0));
    for (row, id) in rows.chunks_mut(WORD as usize).zip(ids) {
        let at = TABLE + id as u64 * WORD;
        table.seek(SeekFrom::Start(at)).map_err(storage)?;
        table.read_exact(row).map_err(storage)?;
    }
    let mut file = File::options().write(true).open(&short).map_err(storage)?;
    file.seek(SeekFrom::Start(TABLE)).map_err(storage)?;
    file.write_all(&rows).map_err(storage)?;
    drop(file);
    let network = Network::open(library, &short, threads, true)?;
    let part = network.part(0)?;
    let places: Vec<i32> = (0..TOKENS as i32).collect();
    let used: Vec<i32> = (0..TOKENS).map(|at| i32::from(at < words.len())).collect();
    part.write(0, &places)?;
    part.write(1, &used)?;
    let hidden = network.run(&part)?;
    Ok((hidden, used.iter().map(|&u| u as f32).collect()))
}

/// How much noise is left before each step, from 1 to 0.
fn schedule() -> [f32; STEPS + 1] {
    std::array::from_fn(|step| match step {
        0 => 1.0,
        STEPS => 0.0,
        _ => {
            let left = 1.0 - step as f32 / STEPS as f32;
            1.0 / (1.0 + (2.0 - left * 8.2).exp())
        }
    })
}

/// The sizes a file is made for (`s<N>` in the names of its networks) with their places, smallest first.
fn sizes(names: &[String]) -> Vec<(usize, usize)> {
    let size = |name: &String| name.strip_prefix('s')?.parse::<usize>().ok();
    let mut sizes: Vec<_> = names
        .iter()
        .enumerate()
        .filter_map(|(at, name)| Some((size(name)?, at)))
        .collect();
    sizes.sort_unstable();
    sizes
}

struct Task<'a> {
    library: &'a Path,
    threads: usize,
    stopped: &'a AtomicBool,
}

impl Task<'_> {
    fn go_on(&self) -> Result<()> {
        match self.stopped.load(Ordering::SeqCst) {
            true => Err("stopped".into()),
            false => Ok(()),
        }
    }

    /// The sound as `length` latents of 256 channels, channel after channel.
    fn imagine(
        &self,
        network: &Path,
        (hidden, used): (&[f32], &[f32]),
        (seconds, length): (f32, usize),
        noise: &mut dyn FnMut() -> f32,
        progress: &mut dyn FnMut(f64),
    ) -> Result<Vec<f32>> {
        let network = Network::open(self.library, network, self.threads, true)?;
        let names = network.names()?;
        let (size, at) = *sizes(&names)
            .iter()
            .find(|(size, _)| *size >= length)
            .ok_or("too long")?;
        let global = names.iter().position(|n| n == "gcond").ok_or("no gcond")?;
        let (global, part) = (network.part(global)?, network.part(at)?);
        progress(0.3);
        let latents = part.input(|s| s == [1, CHANNELS, size])?;
        let mixed = part.input(|s| s.len() == 2 && s[1] != TOKENS)?;
        let mask = part.input(|s| s.len() == 4)?;
        let local = part.input(|s| s == [1, CHANNELS + 1, size])?;
        part.write(part.input(|s| s == [1, TOKENS, WIDTH])?, hidden)?;
        part.write(part.input(|s| s == [1, TOKENS])?, used)?;
        part.write(part.input(|s| s.len() == 1)?, &[seconds])?;
        part.write(local, &vec![0.0f32; (CHANNELS + 1) * size])?;
        let mut open = vec![0.0f32; part.shape(mask).iter().product()];
        open[MEMORY + length..].fill(-1e9);
        part.write(mask, &open)?;
        let mut sound: Vec<f32> = (0..CHANNELS * length).map(|_| noise()).collect();
        let levels = schedule();
        for step in 0..STEPS {
            self.go_on()?;
            let (level, next) = (levels[step], levels[step + 1]);
            global.write(0, &[seconds])?;
            global.write(1, &[level])?;
            part.write(mixed, &network.run(&global)?)?;
            let mut padded = vec![0.0f32; CHANNELS * size];
            for (to, from) in padded.chunks_mut(size).zip(sound.chunks(length)) {
                to[..length].copy_from_slice(from);
            }
            part.write(latents, &padded)?;
            let speed = network.run(&part)?;
            for (to, from) in sound.chunks_mut(length).zip(speed.chunks(size)) {
                for (value, speed) in to.iter_mut().zip(from) {
                    let clean = *value - level * speed;
                    *value = match next > 0.0 {
                        true => (1.0 - next) * clean + next * noise(),
                        false => clean,
                    };
                }
            }
            progress(0.3 + 0.5 * (step + 1) as f64 / STEPS as f64);
        }
        Ok(sound)
    }

    /// The latents as sound: the left channel, then the right one.
    fn decode(&self, network: &Path, latents: &[f32], length: usize) -> Result<[Vec<f32>; 2]> {
        let network = Network::open(self.library, network, self.threads, false)?;
        let sizes = sizes(&network.names()?);
        let (size, at) = window(&sizes, length).ok_or("no decoder")?;
        let part = network.part(at)?;
        let mut sides = [(); 2].map(|()| vec![0.0f32; length * PER_LATENT]);
        for start in starts(length, size) {
            self.go_on()?;
            let mut piece = Vec::with_capacity(CHANNELS * size);
            for channel in latents.chunks(length) {
                piece.extend((start..start + size).map(|n| channel[n.min(length - 1)]));
            }
            part.write(0, &piece)?;
            let sound = network.run(&part)?;
            let from = if start == 0 { 0 } else { TRIM };
            let to = match start + size >= length {
                true => length - start,
                false => size - TRIM,
            };
            for (side, sound) in sides.iter_mut().zip(sound.chunks(size * PER_LATENT)) {
                side[(start + from) * PER_LATENT..(start + to) * PER_LATENT]
                    .copy_from_slice(&sound[from * PER_LATENT..to * PER_LATENT]);
            }
        }
        Ok(sides)
    }
}

/// Where the windows of `size` latents begin that cover `length` with context at their inner sides.
fn starts(length: usize, size: usize) -> Vec<usize> {
    if length <= size {
        return vec![0];
    }
    let mut starts: Vec<usize> = (0..length - size).step_by(size - 2 * TRIM).collect();
    starts.push(length - size);
    starts
}

/// The decoder's size with the least to compute. A padded window sounds slightly different, so it is only for a length
/// that no other size covers.
fn window(sizes: &[(usize, usize)], length: usize) -> Option<(usize, usize)> {
    let exact = sizes
        .iter()
        .filter(|(size, _)| *size == length || (*size < length && *size > 2 * TRIM));
    let cost = |size: usize| {
        let count = starts(length, size).len();
        (count * size, count)
    };
    let best = exact.min_by_key(|(size, _)| cost(*size));
    best.or_else(|| sizes.iter().find(|(size, _)| *size >= length))
        .copied()
}

/// The part of the sound without the silence before and after it.
fn audible(sides: &[Vec<f32>; 2], length: usize) -> (std::ops::Range<usize>, f32) {
    let level = |at: usize| sides[0][at].abs().max(sides[1][at].abs());
    let peak = (0..length).map(level).fold(0.0, f32::max);
    let start = (0..length).find(|&at| level(at) > peak * START_LEVEL);
    let end = (0..length).rfind(|&at| level(at) > peak * END_LEVEL);
    (start.unwrap_or(0)..end.map_or(length, |at| at + 1), peak)
}

/// Normally distributed numbers that are the same for the same seed.
fn normal(seed: u64) -> impl FnMut() -> f32 {
    let mut state = seed;
    let mut uniform = move || {
        state = state.wrapping_add(0x9e37_79b9_7f4a_7c15);
        let mut mixed = (state ^ (state >> 30)).wrapping_mul(0xbf58_476d_1ce4_e5b9);
        mixed = (mixed ^ (mixed >> 27)).wrapping_mul(0x94d0_49bb_1331_11eb);
        ((mixed ^ (mixed >> 31)) >> 11) as f64 / (1u64 << 53) as f64
    };
    let mut second = None;
    move || {
        second.take().unwrap_or_else(|| {
            let radius = (-2.0 * (1.0 - uniform()).ln()).sqrt();
            let (sine, cosine) = (std::f64::consts::TAU * uniform()).sin_cos();
            second = Some((radius * sine) as f32);
            (radius * cosine) as f32
        })
    }
}

fn make(
    job: &Value,
    stopped: &AtomicBool,
    noise: &mut dyn FnMut() -> f32,
    progress: &mut dyn FnMut(f64),
) -> Result<[Vec<f32>; 2]> {
    let path = |value: &Value| PathBuf::from(value.as_str().unwrap_or_default());
    let file = |name: &str| path(&job["files"][name]);
    let library = path(&job["site"]).join(LIBRARY);
    let task = Task {
        library: &library,
        threads: job["threads"].as_u64().unwrap_or(1) as usize,
        stopped,
    };
    let seconds = job["seconds"].as_f64().unwrap_or(1.0);
    let length = (seconds * f64::from(RATE) / PER_LATENT as f64).ceil() as usize;
    let words = fs::read(file("tokenizer")).map_err(|_| "missing")?;
    let tokenizer = Tokenizer::new(&words).ok_or("no tokenizer")?;
    let mut words = tokenizer.encode(job["prompt"].as_str().unwrap_or_default());
    words.truncate(TOKENS);
    drop(tokenizer);
    let (hidden, used) = understand(&library, &file("t5"), &words, task.threads)?;
    task.go_on()?;
    progress(0.2);
    let mut latents = task.imagine(
        &file("dit"),
        (&hidden, &used),
        (seconds as f32, length.max(1)),
        noise,
        progress,
    )?;
    let mut length = length.max(1);
    if length % 2 == 1 {
        // The decoder takes an even number of latents.
        let even = latents
            .chunks(length)
            .flat_map(|c| c.iter().chain(c.last()).copied());
        latents = even.collect();
        length += 1;
    }
    task.decode(&file("same"), &latents, length)
}

pub fn run(job: &Value, stopped: &AtomicBool, progress: &mut dyn FnMut(f64)) -> Result<Value> {
    let mut noise = normal(job["seed"].as_u64().unwrap_or(0));
    let sides = make(job, stopped, &mut noise, progress)?;
    if sides.iter().flatten().any(|value| !value.is_finite()) {
        return Err("the model returned no sound".into());
    }
    let wanted = job["seconds"].as_f64().unwrap_or(1.0) * f64::from(RATE);
    let (range, peak) = audible(&sides, (wanted.round() as usize).min(sides[0].len()));
    let out = PathBuf::from(job["out"].as_str().unwrap_or_default());
    let raw = out.join("sound.raw");
    let mut writer = BufWriter::new(File::create(&raw).map_err(storage)?);
    let length = range.len();
    for at in range {
        for side in &sides {
            writer.write_all(&side[at].to_le_bytes()).map_err(storage)?;
        }
    }
    writer.flush().map_err(storage)?;
    write_wav(
        &raw,
        &out.join("sound.wav"),
        length,
        32767.0 / peak.max(1.0),
    )?;
    let _ = fs::remove_file(raw);
    progress(1.0);
    Ok(json!({ "seconds": length as f64 / f64::from(RATE) }))
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn windows_cover_the_whole_sound() {
        let sizes = [(8, 0), (16, 1), (32, 2), (64, 3), (128, 4)];
        for length in (2..=324).step_by(2) {
            let (size, _) = window(&sizes, length).unwrap();
            let mut covered = 0;
            for start in starts(length, size) {
                let from = if start == 0 { 0 } else { start + TRIM };
                assert!(from <= covered, "a gap at {covered} of {length}");
                covered = match start + size >= length {
                    true => length,
                    false => start + size - TRIM,
                };
            }
            assert_eq!(covered, length);
        }
    }

    #[test]
    fn silence_around_a_sound_goes() {
        let mut side = vec![0.0; 100];
        side[20] = 0.5;
        side[60] = 0.001;
        side[80] = 0.0004;
        let (range, peak) = audible(&[side, vec![0.0; 100]], 100);
        assert_eq!((range, peak), (20..61, 0.5));
    }

    #[test]
    fn noise_is_normal_and_the_same_for_a_seed() {
        let take = |seed| -> Vec<f32> {
            let mut noise = normal(seed);
            (0..20_000).map(|_| noise()).collect()
        };
        let values = take(7);
        assert_eq!(values, take(7));
        assert_ne!(values, take(8));
        let mean = values.iter().sum::<f32>() / 20_000.0;
        let spread = values.iter().map(|v| v * v).sum::<f32>() / 20_000.0;
        assert!(
            mean.abs() < 0.03 && (spread - 1.0).abs() < 0.05,
            "{mean} {spread}"
        );
    }

    /// GELUMPE_AI_JOB: the job.json of a sample; `noise` and `check` in it name the numbers and the sound of
    /// tools/ai/generator.py, `prompts` its words for some descriptions.
    #[test]
    #[ignore = "needs the models"]
    fn a_real_sample_is_that_of_the_computer() {
        let job = fs::read(std::env::var("GELUMPE_AI_JOB").unwrap()).unwrap();
        let job: Value = serde_json::from_slice(&job).unwrap();
        let words = fs::read(job["files"]["tokenizer"].as_str().unwrap()).unwrap();
        let tokenizer = Tokenizer::new(&words).unwrap();
        for (text, ids) in job["prompts"].as_object().unwrap() {
            assert_eq!(json!(tokenizer.encode(text)), *ids, "{text}");
        }
        let floats = |name: &str| -> Vec<f32> {
            let bytes = fs::read(job[name].as_str().unwrap()).unwrap();
            bytes
                .as_chunks::<4>()
                .0
                .iter()
                .map(|b| f32::from_le_bytes(*b))
                .collect()
        };
        let mut noise = floats("noise").into_iter();
        let stopped = AtomicBool::new(false);
        let made = make(&job, &stopped, &mut || noise.next().unwrap(), &mut |_| {}).unwrap();
        let check = floats("check");
        let made = made.concat();
        assert_eq!(made.len(), check.len());
        let error: f32 = made.iter().zip(&check).map(|(a, b)| (a - b).powi(2)).sum();
        let power: f32 = check.iter().map(|b| b * b).sum();
        println!("{:.1} dB below the sound", 10.0 * (power / error).log10());
        run(&job, &stopped, &mut |_| {}).unwrap();
        assert!(error * 1000.0 < power);
    }
}
