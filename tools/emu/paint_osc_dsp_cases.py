# SPDX-License-Identifier: GPL-2.0-only
"""DRAW WAVE's sound with Korg's own DSP code in the Blackfin worker (QEMU, tools/emu/blackfin_worker.py), on the red and on
Hacktribe with the BLECH set.

paint_osc_cases.py checks what the ARM writes; this module turns part 1 to sample 499 (index 498) with the OSC dial, plays it
and measures SPORT0 TX (left and right are the same here):
- pitch: pad 1 sounds C. The voice gets the period word as its pitch (1/256 semitone, 0x2A3C) and steps
  2 ** ((60 * 256 - word) / 3072) samples a frame at note 60 (user_samples.py pitch_word; high_key_* in
  blue_resampling_cases.py measures the same law on the blue's DSP). It gets the loop as the address of its last sample
  (0x3FE for 1024 bytes) and loops that many bytes, 511 of the 512 samples: the tone is 48000 * step / 511 Hz, 262.11 Hz,
  3.4 cents above 261.63 Hz.
- loop seam: the default sine plays without a click through the loop point. What is left after fitting a sine at the measured
  frequency, and the largest second difference, against the same DSP playing a loop with a jump at its seam.
- live: with a note held, SHIFT + a stroke paints a square-ish wave; the output's harmonics follow within a short time and
  the note does not stop. The note comes by MIDI: SHIFT ends a note a held pad plays, in Korg's own firmware as well (stock
  red 2.02 in this rig), so on the device the sound while painting comes from the sequencer or MIDI, not from a held pad.
The codec and the analog output are not modelled (docs/messungen/2026-11-16-fx-pegel-im-dsp-sim.md). Which way the touchpad's
raw Y runs on the device is not in the emulator, which takes the panel's messages as given.

    PYTHONPATH=tools/emu:tools/patch:. tools/emu/.venv/bin/python tools/emu/paint_osc_dsp_cases.py --vsb PATCHED.VSB
"""
import argparse
import json
import math
import os
from pathlib import Path
import struct
import sys
import tempfile

import blackfin_worker
import egg_sample
import fx_level_cases as fx
import lifetime
import paint_osc
import parallel
from blackfin_backend import BackendError
from tools.patch.script_hooks import PAINT

RATE = fx.RATE
SLOT, NOTE = 498, 60
C4 = 440 * 2 ** ((NOTE - 69) / 12)
PO_DSP_AT = 4                                   # script_paint_render.s: the DSP byte address of the wave
PATTERN_IN_RAM, PART_RECORD, PART_SAMPLE = 0xC033E6A4, 4 + 0x800, 8
HEAD, LOW, HIGH = 0x3B03, 0x3B04, 0x3B42        # the pattern block: header, points 0 to 63, points 64 to 127 at HIGH + k
VOICES, VOICE_WORDS, VOICE_LOOP, VOICE_START = 0xFF900EAC, 26, 8, 10   # the DSP's 24 voices (blackfin_swap_cases.py)
TOUCHPAD, SHIFT = 0x22, 0x0A
SQUARE = ((0, 1000), (500, 1000), (504, 20), (1023, 20))   # raw touchpad X, Y: half high, half low
TEMPLATE = b"\xf2\x01DRAWN WAVE"                # paint_template in script_paint_osc.s, the period word at +0x22
DSP_CENTS, C_CENTS = 0.5, 5                     # to the DSP's own tone, to 261.63 Hz
SEAM_DB = 20                                    # the clean loop's rest stands this far under the jump's
LIVE_S = 0.1                                    # the output follows the stroke within this time


def entry(name, ok, detail):
    return {"id": f"paint-osc-dsp:{name}", "ok": bool(ok), "detail": str(detail)}


def has_paint(payload):
    """The egg-sample patch with DRAW WAVE (as paint_osc_cases.has_paint)."""
    word = struct.unpack_from("<I", payload, egg_sample.PICK_SITE - 0xC0000000)[0]
    return word >> 24 == 0xEB and TEMPLATE[2:] in payload


def period_word(payload):
    at = payload.find(TEMPLATE)
    return struct.unpack_from("<H", payload, at + 0x22)[0] if at >= 0 else None


def mono(frames):
    return [(a + b) / 2 for a, b in frames]


def rms(x):
    return math.sqrt(sum(v * v for v in x) / max(1, len(x)))


def db(a, b):
    return round(20 * math.log10(a / b), 1) if a > 0 and b > 0 else None


def frequency(x):
    """Mean frequency from the rising zero crossings, each placed between its two samples."""
    at = [i - 1 + x[i - 1] / (x[i - 1] - x[i]) for i in range(1, len(x)) if x[i - 1] < 0 <= x[i]]
    return RATE * (len(at) - 1) / (at[-1] - at[0]) if len(at) > 2 else 0.0


def solve(m, y):
    m = [row[:] + [v] for row, v in zip(m, y)]
    for i in range(len(m)):
        k = max(range(i, len(m)), key=lambda r: abs(m[r][i]))
        m[i], m[k] = m[k], m[i]
        for r in range(len(m)):
            if r != i:
                f = m[r][i] / m[i][i]
                m[r] = [p - f * q for p, q in zip(m[r], m[i])]
    return [row[-1] / row[i] for i, row in enumerate(m)]


def fit(x, hz):
    """Least squares a * sin + b * cos + c at `hz` -> (amplitude, the rest's RMS)."""
    w = 2 * math.pi * hz / RATE
    basis = ([math.sin(w * n) for n in range(len(x))], [math.cos(w * n) for n in range(len(x))], [1.0] * len(x))
    a, b, c = solve([[sum(p * q for p, q in zip(u, v)) for v in basis] for u in basis],
                    [sum(p * q for p, q in zip(u, x)) for u in basis])
    return math.hypot(a, b), rms([v - a * s - b * k - c for v, s, k in zip(x, *basis[:2])])


def second_difference(x):
    return max(abs(x[i + 1] - 2 * x[i] + x[i - 1]) for i in range(1, len(x) - 1))


def harmonics(x, hz, count=7):
    """Amplitude of harmonics 1 to `count` of `hz` (Goertzel)."""
    return [math.sqrt(fx.power(x, h * hz)) for h in range(1, count + 1)]


def wave_harmonics(pcm, count=7):
    """Amplitude of harmonics 1 to `count` of one loop."""
    n = len(pcm)
    return [abs(sum(v * complex(math.cos(2 * math.pi * h * i / n), -math.sin(2 * math.pi * h * i / n)) for i, v in enumerate(pcm)))
            * 2 / n for h in range(1, count + 1)]


def shape(amps):
    """Harmonics 2 and up in dB under the first."""
    return [db(a, amps[0]) for a in amps[1:]]


def like(got, want, limit=3.0):
    """The harmonics that matter in `want` (above -30 dB) within `limit` dB."""
    pairs = [(g, w) for g, w in zip(got, want) if w is not None and w > -30]
    return bool(pairs) and all(g is not None and abs(g - w) < limit for g, w in pairs)


class Rig(fx.Rig):
    """fx_level_cases.Rig with part 1 turned to 498 by the OSC dial, and one LSB of 24 bits on the input: Korg's DSP seeds a
    random value from the input at its start and waits for a sample that is not zero (blackfin_cases.py --input)."""

    def __init__(self, payload, worker, work):
        super().__init__(payload, worker, work, signal=struct.pack(f"<{fx.WORDS * 2}i", *([1 << 8] * fx.WORDS + [-1 << 8] * fx.WORDS)))
        self.record = self.dev.u32(PATTERN_IN_RAM) + PART_RECORD
        self.m.uc.mem_write(self.record + PART_SAMPLE, struct.pack("<H", SLOT + 1))   # the egg's sample, one above
        self.encoder(fx.SAMPLE_ENCODER, -1)
        self.at = self.dev.u32(PAINT + PO_DSP_AT)

    def sample(self):
        return struct.unpack("<H", self.dev.read(self.record + PART_SAMPLE, 2))[0]

    def take(self, seconds):
        first = self.frame()
        self.run(seconds)
        return mono(self.frames(first, self.frame()))

    def pad(self, on):
        self.m.send([4, 0, 0, 100 if on else 0, 1 if on else 0])

    def note(self, on):
        self.m.midi(bytes([0x90, NOTE, 100] if on else [0x80, NOTE, 0]))

    def voice(self):
        """The words of the DSP's voice that plays DRAW WAVE's address, or None."""
        words = struct.unpack(f"<{24 * VOICE_WORDS}I", self.port.backend.read(VOICES, 24 * VOICE_WORDS * 4))
        found = [words[i:i + VOICE_WORDS] for i in range(0, len(words), VOICE_WORDS)
                 if words[i] and words[i + VOICE_START] == self.at]
        return found[0] if found else None

    def pcm(self):
        return list(struct.unpack("<512h", self.port.backend.read(self.at, 1024)))

    def points(self):
        raw = self.dev.read(self.dev.u32(PATTERN_IN_RAM) + 4, 0x4000)
        return [raw[LOW + k] if k < 64 else raw[HIGH + k] for k in range(128)] if raw[HEAD] == 1 else paint_osc.default_points()


def pitch_cases(r, word):
    """Pad 1 on part 1 (note 60): the voice reads DRAW WAVE's PCM, the tone is the DSP's own and C."""
    quiet = rms(r.take(0.1))
    r.port.backend.watch_memory(r.at, 1024)
    r.pad(True)
    r.run(0.1)
    voice = r.voice()
    reads = r.port.backend.memory_accesses()["dma_read"]["accesses"]
    x = r.take(0.5)
    r.pad(False)
    r.run(0.3)
    got = frequency(x)
    step = 2 ** ((NOTE * 256 - word) / 3072)
    loop = voice[VOICE_LOOP] // 2 if voice else paint_osc.SAMPLES
    want = RATE * step / loop
    off = 1200 * math.log2(got / want) if got else None
    to_c = 1200 * math.log2(got / C4) if got else None
    return x, got, [
        entry("pad-spielt-499", r.sample() == SLOT and voice is not None and reads > 0 and rms(x) > 0.01 and rms(x) > 10 * quiet,
              f"part 1 on {r.sample()}, a DSP voice at {r.at:#x} {voice is not None}, {reads} DMA reads of the wave in 0.1 s, "
              f"output RMS {rms(x):.4f} with pad 1 held, {quiet:.5f} before"),
        entry("tonhoehe-c", off is not None and abs(off) < DSP_CENTS and abs(to_c) < C_CENTS and round(69 + 12 * math.log2(got / 440)) == NOTE,
              f"measured {got:.2f} Hz; the DSP's tone {want:.2f} Hz (step {step:.5f} samples a frame from period word {word:#x}, "
              f"loop {loop} samples from the voice's {voice and hex(voice[VOICE_LOOP])}), {off and round(off, 2)} cents (limit "
              f"{DSP_CENTS}); C4 {C4:.2f} Hz, {to_c and round(to_c, 2)} cents (limit {C_CENTS})")]


def seam_cases(r, clean, hz):
    """The default sine as Korg's DSP plays it, against the same DSP playing a loop whose seam jumps (a sine of 600 samples a
    turn cut at 512)."""
    amp, rest = fit(clean, hz)
    sharp = second_difference(clean) / amp
    sine = r.pcm()
    want = paint_osc.render(paint_osc.default_points())
    r.port.backend.write(r.at, struct.pack("<512h", *(round(paint_osc.PEAK * math.sin(2 * math.pi * i / 600)) for i in range(512))))
    r.pad(True)
    r.run(0.1)
    x = r.take(0.5)
    r.pad(False)
    r.run(0.3)
    r.port.backend.write(r.at, struct.pack("<512h", *sine))
    amp2, rest2 = fit(x, frequency(x))
    sharp2 = second_difference(x) / amp2
    ideal = (2 * math.pi * hz / RATE) ** 2
    h2 = shape(harmonics(clean, hz, 2))[0]
    return [entry("dsp-sinus-wie-referenz", sine == want, f"{sum(a != b for a, b in zip(sine, want))} of 512 samples in the DSP differ"),
            entry("loop-naht-ohne-klick", db(rest, amp) is not None and db(rest2, amp2) is not None
                  and db(rest2, amp2) - db(rest, amp) >= SEAM_DB and sharp * 5 < sharp2,
                  f"rest after a sine fit {db(rest, amp)} dB under the amplitude, with a jump at the seam {db(rest2, amp2)} dB "
                  f"(at least {SEAM_DB} dB apart); largest second difference {sharp:.4f} of the amplitude, with the jump "
                  f"{sharp2:.4f}, an ideal sine {ideal:.4f}; harmonic 2 {h2} dB (the DSP leaves out sample 511)")]


def touch(r, positions):
    """A stroke -> the frame of its last position."""
    r.m.send([0, TOUCHPAD, 1, 0, 0])
    r.run(0.02)
    for x, y in positions:
        r.m.send([5, x >> 8, x & 255, y >> 8, y & 255])
        r.run(0.02)
    last = r.frame()
    r.m.send([0, TOUCHPAD, 0, 0, 0])
    return last


def live_cases(r, hz):
    """Note 60 held, SHIFT + a stroke: the harmonics follow the drawn wave within LIVE_S, the level never drops out."""
    before = r.pcm()
    r.note(True)
    r.run(0.2)
    old = harmonics(r.take(0.1), hz)
    r.m.press(SHIFT, True)
    r.run(0.1)
    first = r.frame()
    last = touch(r, SQUARE)
    r.run(0.4)
    x = mono(r.frames(first, r.frame()))
    new = harmonics(r.take(0.1), hz)
    r.m.press(SHIFT, False)
    r.run(0.1)
    r.note(False)
    r.run(0.3)
    drawn = r.points()
    pcm = r.pcm()
    target = shape(wave_harmonics(paint_osc.render(drawn)))
    block = RATE // 100
    blocks = [x[i:i + block] for i in range(last - first, len(x) - block + 1, block)]
    hit = next((i for i, b in enumerate(blocks) if like(shape(harmonics(b, hz)), target)), None)
    after = None if hit is None else (hit + 1) * block / RATE
    levels = [rms(x[i:i + block]) for i in range(0, len(x) - block + 1, block)]
    return [entry("dsp-hat-gemalte-welle", pcm == paint_osc.render(drawn) and pcm != before,
                  f"{sum(a != b for a, b in zip(pcm, paint_osc.render(drawn)))} of 512 samples in the DSP differ from the render "
                  f"of the drawn points"),
            entry("klang-folgt-live", like(shape(new), target) and not like(shape(old), target) and after is not None and after <= LIVE_S,
                  f"harmonics 2 to 7 in dB under the first: before {shape(old)}, after {shape(new)}, render {target}; the first "
                  f"10 ms like the render end {after and round(after * 1000)} ms after the stroke's last point (limit "
                  f"{LIVE_S * 1000:.0f} ms)"),
            entry("note-bleibt", min(levels) > 0.3 * max(levels),
                  f"10 ms RMS from the touch on {min(levels):.4f} to {max(levels):.4f}")]


def cases(payload, worker=None):
    worker = str(blackfin_worker.find(worker))
    word = period_word(payload)
    with tempfile.TemporaryDirectory(prefix="paint-osc-dsp-") as work:
        r = Rig(payload, worker, work)
        try:
            x, hz, out = pitch_cases(r, word)
            if hz:
                out += seam_cases(r, x, hz)
                out += live_cases(r, hz)
            out.append(entry("keine-assertion", not r.m.asserts and not r.crashed(), f"asserts {r.m.asserts}"))
        finally:
            r.close()
    return out


REQUIRED = "GELUMPE_DSP_REQUIRED"   # set in CI: a missing worker fails the case instead of leaving it out


def has_paint_dsp(payload):
    """check.py runs this module for a copy with DRAW WAVE when a Blackfin worker is there or required."""
    return has_paint(payload) and bool(blackfin_worker.find() or os.environ.get(REQUIRED))


def cases_task():
    if blackfin_worker.find() is None:
        return [entry("worker", False, f"{REQUIRED} is set, but there is no Blackfin worker (tools/dsp/build_qemu.py, BFIN_WORKER)")]
    try:
        return cases(parallel.shared["payload"])
    except (OSError, BackendError, ValueError) as error:
        return [entry("session", False, error)]


def main():
    lifetime.load_gate()
    lifetime.exit_with_parent()
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--vsb", required=True, type=Path)
    p.add_argument("--worker", help="a Blackfin worker (default: blackfin_worker.find)")
    a = p.parse_args()
    entries = cases(a.vsb.read_bytes()[0x100:], a.worker)
    print(json.dumps(entries, indent=1, ensure_ascii=False))
    return 0 if all(e["ok"] for e in entries) else 1


if __name__ == "__main__":
    sys.exit(main())
