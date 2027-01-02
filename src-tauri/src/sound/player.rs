//! The sound on the computer's output. The Electribe's clock and the output's differ a little and the output may run at another
//! rate, so the queue is read at a step that keeps it at the same length.

use std::collections::VecDeque;
use std::sync::{mpsc, Arc, Mutex};
use std::thread::{self, JoinHandle};
use std::time::Duration;

#[cfg(not(target_os = "android"))]
use cpal::traits::{DeviceTrait, HostTrait, StreamTrait};
#[cfg(not(target_os = "android"))]
use cpal::{ErrorKind, StreamConfig};

use super::usb::Click;
use super::{FRAME, RATE};

/// 60 ms: the device sends every 20 ms, a transfer holds 11.
const TARGET: usize = RATE as usize * 60 / 1000;
/// So much too long is given up at once, after the output stood still.
const MOST: usize = TARGET * 5;
/// A queue that stays longer than this is cut to `TARGET`: the step alone takes 15 s for 60 ms.
const LATE: f64 = TARGET as f64 * 2.0;
/// The step moves by at most 0.4 %, 7 cents.
const BEND: f64 = 0.004;

/// The volume comes near its new value by this share with every frame, within some 10 ms: a step would click.
const TURN: f32 = 0.005;

/// Korg's click as its DSP makes it: a sawtooth of 20 ms at a quarter of full scale, an octave higher on the first beat of a bar.
const CLICK_FRAMES: f64 = 962.0;
const CLICK_LEVEL: f64 = 0.25;
const CLICK_STEP: f64 = 1197.0 / 65536.0;

type Frame = [f32; 2];

pub struct Queue {
    frames: VecDeque<Frame>,
    /// Between the second and the third frame of the queue.
    at: f64,
    /// The queue's length, smoothed.
    fill: f64,
    /// False until the queue is long enough, also after it ran empty.
    going: bool,
    /// Without a player nothing is kept.
    wanted: bool,
    /// Frames until each click that is still to sound, counted from the front of the queue; below 0 it sounds.
    clicks: Vec<(i64, bool)>,
    /// How loud it plays now and where that goes, 0 to 1.
    gain: f32,
    volume: f32,
}

impl Default for Queue {
    fn default() -> Self {
        Self {
            frames: VecDeque::with_capacity(MOST + 4096),
            at: 0.0,
            fill: TARGET as f64,
            going: false,
            wanted: false,
            clicks: Vec::new(),
            gain: 1.0,
            volume: 1.0,
        }
    }
}

fn between(p: [f32; 4], x: f32) -> f32 {
    let [a, b, c, d] = p;
    b + 0.5 * x * (c - a + x * (2.0 * a - 5.0 * b + 4.0 * c - d + x * (3.0 * (b - c) + d - a)))
}

impl Queue {
    pub fn with_volume(volume: f32) -> Self {
        Self {
            gain: volume,
            volume,
            ..Self::default()
        }
    }

    fn want(&mut self, wanted: bool) {
        *self = Self {
            wanted,
            ..Self::with_volume(self.volume)
        };
    }

    pub fn volume(&mut self, volume: f32) {
        self.volume = volume.clamp(0.0, 1.0);
    }

    pub fn push(&mut self, bytes: &[u8]) {
        if !self.wanted {
            return;
        }
        let value = |a, b| f32::from(i16::from_le_bytes([a, b])) / 32768.0;
        self.frames.extend(
            bytes
                .as_chunks::<FRAME>()
                .0
                .iter()
                .map(|f| [value(f[0], f[1]), value(f[2], f[3])]),
        );
        if self.frames.len() > MOST {
            self.cut();
        }
    }

    /// A click of the metronome, right behind the sound pushed before it.
    pub fn click(&mut self, click: Click) {
        if self.wanted {
            let at = self.frames.len() as i64 + i64::from(click.ahead);
            self.clicks.push((at, click.first));
        }
    }

    fn cut(&mut self) {
        self.drop_front(self.frames.len().saturating_sub(TARGET));
        self.fill = self.frames.len() as f64;
    }

    fn drop_front(&mut self, frames: usize) {
        self.frames.drain(..frames);
        self.clicks.retain_mut(|(at, _)| {
            *at -= frames as i64;
            *at as f64 > -CLICK_FRAMES
        });
    }

    /// The clicks at the place that is played now: `between` reads one frame behind the front.
    fn clicking(&self) -> f32 {
        self.clicks
            .iter()
            .map(|&(at, first)| {
                let n = 1.0 + self.at - at as f64;
                if !(0.0..CLICK_FRAMES).contains(&n) {
                    return 0.0;
                }
                let step = if first { 2.0 * CLICK_STEP } else { CLICK_STEP };
                (((n * step + 0.5).fract() * 2.0 - 1.0) * CLICK_LEVEL) as f32
            })
            .sum()
    }

    /// Fills the output's buffer: left and right on the first two channels, both on the one of a mono output.
    pub fn play(&mut self, out: &mut [f32], channels: usize, rate: u32) {
        out.fill(0.0);
        if !self.going {
            if self.frames.len() < TARGET {
                return;
            }
            self.going = true;
            self.cut();
        }
        self.fill += (self.frames.len() as f64 - self.fill) * 0.05;
        if self.fill > LATE {
            self.cut();
        }
        let bend = ((self.fill / TARGET as f64 - 1.0) * BEND).clamp(-BEND, BEND);
        let step = f64::from(RATE) / f64::from(rate) * (1.0 + bend);
        for one in out.chunks_exact_mut(channels.max(1)) {
            if self.frames.len() < 4 {
                self.going = false;
                return;
            }
            let side = |s: usize| {
                between(
                    [
                        self.frames[0][s],
                        self.frames[1][s],
                        self.frames[2][s],
                        self.frames[3][s],
                    ],
                    self.at as f32,
                )
            };
            let (left, right) = (side(0), side(1));
            let click = self.clicking();
            self.gain += (self.volume - self.gain) * TURN;
            let (left, right) = ((left + click) * self.gain, (right + click) * self.gain);
            if let [l, r, ..] = one {
                (*l, *r) = (left, right);
            } else {
                one[0] = (left + right) / 2.0;
            }
            self.at += step;
            while self.at >= 1.0 && !self.frames.is_empty() {
                self.drop_front(1);
                self.at -= 1.0;
            }
        }
    }
}

/// The output's stream lives in a thread of its own, which builds it again when the output goes away.
pub struct Player {
    say: mpsc::Sender<Say>,
    thread: Option<JoinHandle<()>>,
    queue: Arc<Mutex<Queue>>,
}

enum Say {
    Stop,
    /// Android's output finds its way back by itself (UsbSound.kt).
    #[cfg_attr(target_os = "android", allow(dead_code))]
    Again,
}

#[cfg(target_os = "android")]
fn stream(
    queue: &Arc<Mutex<Queue>>,
    _say: &mpsc::Sender<Say>,
) -> Result<super::android::Output, String> {
    super::android::play(queue.clone())
}

#[cfg(not(target_os = "android"))]
fn stream(queue: &Arc<Mutex<Queue>>, say: &mpsc::Sender<Say>) -> Result<cpal::Stream, String> {
    let output = cpal::default_host()
        .default_output_device()
        .ok_or("usb-output")?;
    let usual = output.default_output_config().map_err(|e| e.to_string())?;
    let config: StreamConfig = usual.config();
    let (channels, rate) = (usize::from(config.channels), config.sample_rate);
    let (queue, say) = (queue.clone(), say.clone());
    let stream = output
        .build_output_stream(
            config,
            move |out: &mut [f32], _: &cpal::OutputCallbackInfo| match queue.lock() {
                Ok(mut queue) => queue.play(out, channels, rate),
                Err(_) => out.fill(0.0),
            },
            move |e: cpal::Error| {
                if matches!(
                    e.kind(),
                    ErrorKind::DeviceNotAvailable | ErrorKind::StreamInvalidated
                ) {
                    let _ = say.send(Say::Again);
                }
            },
            None,
        )
        .map_err(|e| e.to_string())?;
    stream.play().map_err(|e| e.to_string())?;
    Ok(stream)
}

impl Player {
    pub fn start(queue: Arc<Mutex<Queue>>) -> Result<Self, String> {
        queue.lock().map_err(|e| e.to_string())?.want(true);
        let (say, hear) = mpsc::channel();
        let (up, started) = mpsc::channel();
        let (own, back) = (queue.clone(), say.clone());
        let thread = thread::spawn(move || {
            let mut out = stream(&own, &back);
            let _ = up.send(out.as_ref().err().cloned());
            if out.is_err() {
                return;
            }
            loop {
                // An output that is missing is looked for again every second.
                let wait = if out.is_ok() {
                    Duration::from_secs(3600)
                } else {
                    Duration::from_secs(1)
                };
                match hear.recv_timeout(wait) {
                    Ok(Say::Stop) | Err(mpsc::RecvTimeoutError::Disconnected) => return,
                    Err(mpsc::RecvTimeoutError::Timeout) if out.is_ok() => {}
                    Ok(Say::Again) | Err(mpsc::RecvTimeoutError::Timeout) => {
                        drop(out);
                        out = stream(&own, &back);
                    }
                }
            }
        });
        let player = Self {
            say,
            thread: Some(thread),
            queue,
        };
        match started.recv() {
            Ok(None) => Ok(player),
            Ok(Some(e)) => Err(e),
            Err(e) => Err(e.to_string()),
        }
    }
}

impl Drop for Player {
    fn drop(&mut self) {
        let _ = self.say.send(Say::Stop);
        if let Some(thread) = self.thread.take() {
            let _ = thread.join();
        }
        if let Ok(mut queue) = self.queue.lock() {
            queue.want(false);
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn tone(from: usize, frames: usize) -> Vec<u8> {
        (from..from + frames)
            .flat_map(|n| {
                let v =
                    ((n as f64 * 440.0 * std::f64::consts::TAU / 48000.0).sin() * 16000.0) as i16;
                [v.to_le_bytes(), (-v).to_le_bytes()].concat()
            })
            .collect()
    }

    /// Runs `seconds` with an Electribe whose clock is off by `ppm`, sending 960 frames every 20 ms; the output takes 512.
    fn listen(rate: u32, ppm: f64, seconds: f64) -> (Queue, Vec<f32>) {
        let mut queue = Queue::default();
        queue.want(true);
        let (mut sent, mut heard, mut out) = (0usize, Vec::new(), [0f32; 1024]);
        let mut now = 0.0;
        while now < seconds {
            while sent as f64 / (48000.0 * (1.0 + ppm / 1e6)) <= now {
                queue.push(&tone(sent, 960));
                sent += 960;
            }
            queue.play(&mut out, 2, rate);
            heard.extend_from_slice(&out);
            now += 512.0 / f64::from(rate);
        }
        (queue, heard)
    }

    /// The largest jump of the slope: a click or a gap in a sine stands far out.
    fn roughest(heard: &[f32]) -> f32 {
        let left: Vec<f32> = heard.iter().step_by(2).copied().collect();
        left.windows(3)
            .map(|w| (w[0] - 2.0 * w[1] + w[2]).abs())
            .fold(0.0, f32::max)
    }

    #[test]
    fn two_clocks_and_another_rate_play_without_a_gap() {
        for (rate, ppm) in [
            (48000, 0.0),
            (48000, 300.0),
            (48000, -300.0),
            (44100, 100.0),
            (96000, -100.0),
        ] {
            let (queue, heard) = listen(rate, ppm, 60.0);
            assert!(queue.going);
            assert!(
                (TARGET / 3..TARGET * 2).contains(&queue.frames.len()),
                "{rate} {ppm} {}",
                queue.frames.len()
            );
            let steady = &heard[rate as usize..];
            assert!(
                roughest(steady) < 0.004,
                "{rate} {ppm} {}",
                roughest(steady)
            );
            assert!(steady.iter().fold(0f32, |a, v| a.max(*v)) > 0.48);
        }
    }

    #[test]
    fn the_volume_turns_without_a_click_and_stays_for_the_next_listening() {
        let mut queue = Queue::default();
        queue.want(true);
        let (mut out, mut heard) = ([0f32; 960], Vec::new());
        for n in 0..50 {
            queue.push(&tone(n * 480, 480));
            if n == 25 {
                queue.volume(0.25);
            }
            queue.play(&mut out, 2, RATE);
            heard.extend_from_slice(&out);
        }
        let loudest = |part: &[f32]| part.iter().fold(0f32, |a, v| a.max(v.abs()));
        assert!(loudest(&heard[15 * 960..25 * 960]) > 0.48);
        assert!((loudest(&heard[40 * 960..]) - 0.122).abs() < 0.002);
        assert!(roughest(&heard[15 * 960..]) < 0.004);
        queue.want(true);
        assert_eq!((queue.gain, queue.volume), (0.25, 0.25));
    }

    #[test]
    fn a_gap_gives_silence_and_the_sound_comes_back() {
        let mut queue = Queue::default();
        queue.want(true);
        let mut out = [1f32; 2 * 512];
        queue.play(&mut out, 2, 48000);
        assert!(out.iter().all(|v| *v == 0.0));
        queue.push(&tone(0, TARGET));
        for _ in 0..TARGET / 512 + 1 {
            queue.play(&mut out, 2, 48000);
        }
        assert!(!queue.going);
        queue.push(&tone(0, TARGET));
        queue.play(&mut out, 2, 48000);
        assert!(out.iter().any(|v| *v != 0.0));
    }

    #[test]
    fn what_waits_too_long_is_not_heard_late() {
        let mut queue = Queue::default();
        queue.want(true);
        let mut out = vec![0f32; 480 * 2];
        // The output begins 200 ms after the sound.
        queue.push(&tone(0, 9600));
        queue.play(&mut out, 2, RATE);
        assert!(queue.frames.len() <= TARGET);
        // It stands still for another 200 ms and goes on.
        queue.push(&tone(9600, 9600));
        for n in 0..100 {
            if n % 2 == 0 {
                queue.push(&tone(19200 + n * 480, 960));
            }
            queue.play(&mut out, 2, RATE);
        }
        assert!(queue.going);
        assert!(
            queue.frames.len() < TARGET * 3 / 2,
            "{}",
            queue.frames.len()
        );
    }

    #[test]
    fn the_queue_does_not_grow_while_the_output_stands_still() {
        let mut queue = Queue::default();
        queue.push(&tone(0, 960));
        assert!(queue.frames.is_empty());
        queue.want(true);
        for n in 0..200 {
            queue.push(&tone(n * 960, 960));
        }
        assert!(queue.frames.len() <= MOST);
    }

    #[test]
    fn a_click_sounds_at_its_frame_and_only_there() {
        for rate in [48000, 44100] {
            let mut queue = Queue::default();
            queue.want(true);
            queue.going = true;
            queue.push(&vec![0u8; 960 * FRAME]);
            queue.click(Click {
                ahead: 700,
                first: false,
            });
            queue.push(&vec![0u8; 9000 * FRAME]);
            let mut out = vec![0f32; 2 * 4000];
            queue.play(&mut out, 2, rate);
            let loud: Vec<usize> = (0..4000).filter(|i| out[2 * i].abs() > 0.01).collect();
            let place = |frame: f64| (frame * f64::from(rate) / 48000.0) as usize;
            let (from, to) = (place(1660.0), place(1660.0 + CLICK_FRAMES));
            assert!(loud[0].abs_diff(from) < 12, "{rate} {} {from}", loud[0]);
            assert!(loud[loud.len() - 1].abs_diff(to) < 40, "{rate} {to}");
            assert!(out.iter().fold(0f32, |a, v| a.max(*v)) <= 0.25);
            assert!(queue.clicks.is_empty());
        }
    }

    #[test]
    fn nobody_listens_and_no_click_waits() {
        let mut queue = Queue::default();
        queue.click(Click {
            ahead: 1,
            first: true,
        });
        assert!(queue.clicks.is_empty());
    }

    #[test]
    fn a_mono_output_gets_both_sides() {
        let mut queue = Queue::default();
        queue.want(true);
        queue.push(&[0u8, 0x40, 0, 0x20].repeat(TARGET));
        let mut out = [0f32; 16];
        queue.play(&mut out, 1, 48000);
        assert!((out[8] - 0.375).abs() < 1e-6);
    }
}
