# SPDX-License-Identifier: GPL-2.0-only
"""Emulator checks for resampling on the blue (tools/patch/blue_resampling_dsp.py, user_samples.py us_rec_*) and for the change
between it and the native recording, which share one DSP block, with Korg's own DSP code in the Blackfin worker (QEMU, tools/emu/blackfin_worker.py).

A pad plays the init oscillator; a take of about half a second is recorded by the DSP tap and written to [User] 1. Checked: the take
equals the DSP's output (the DSP sends it negated), nothing in the sample window outside the take and its zeros changes, the
[User] record and the start of the next sample are set, and the pad on [User] 1 hands the take's start, its last
spec.min_loop(pitch word) bytes as the loop and a 1:1 pitch to the voice, and the take sounds. A second take started close to the window's end stops there by itself
and writes nothing behind it. In the view, a kept take is what the pads play (all 16 parts) until WRITE, EXIT or PLAY, and the
pattern stays as it was.

A PCM voice of the blue sounds in this rig only with a loop longer than its step: Korg's DSP holds the step under the loop's
length (0xFFA071E8), so a loop of 0 bytes ends the voice at once. The synthetic flash bank writes every wave as such a one-shot
(loop = end), so its factory waves stay silent here; [User] samples loop their last spec.min_loop(pitch word) bytes and sound.
That length is Korg's own minimum loop of the red, the step of a voice at key 128: a mono and a stereo one-shot from the card play
key 127 at its full step (high_key_*), the loop does not hold the pitch back.

    PYTHONPATH=tools/emu:tools/patch tools/emu/.venv/bin/python tools/emu/blue_resampling_cases.py cases --patched NEW.VSB
"""
import argparse
import io
import json
import math
import os
from pathlib import Path
import struct
import sys
import tempfile
import wave

import unicorn
from unicorn.arm_const import UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3, UC_ARM_REG_SP

import blackfin_worker
import blech_sysex as sysex
import blue_resampling_dsp as rec
import fat32
import fx_level_cases as fx
import lifetime
import machine
import parallel
import synth_probe as sp
import user_samples as spec
from blackfin_backend import BlackfinPort, BackendError
from blackfin_rom import SysControl
from firmware import identify
from menu_cases import counter, page_overlap, texts_of
from sdcard import MemoryMedium, SDCard
from splash_cases import Dev
from user_samples_cases import SAMPLE_PATH, SINE, boot_image, card, card_file, entry_of, has_hooks as has_user_samples, last_dsp, \
    sample_file, user, wav
from tools.patch import recording_runtime
from tools.patch.script_hooks import NATIVE_RECORDING, PREVIEW as RS_STATE, runtime_profile   # PREVIEW: script_resample.s:RS_STATE on the synth

START, STOP, POS, WRITE = spec.CODE2 + 0x18, spec.CODE2 + 0x1C, spec.CODE2 + 0x20, spec.CODE2 + 0x24
FIRST_SLOT = spec.FIRST_USER     # the file slot a first new sample gets (sample number 501)
KEY_MENU = 0x09
SHIFT, REC, KEY_STOP, PLAY, KEY_WRITE, KEY_EXIT, KEY_EDIT = 10, 0x00, 0x01, 0x02, 0x0E, 0x0D, 0x0C
PATTERN_PTR, PART_OSC = 0xC033E6A4, 0x80C
PATTERN_BYTES = 0x4000
PARTS, PART_STRIDE, ENGINE_OSC = 0xC0571C4C, 0x110, 0x34   # the sound engine's part objects (0xC0087B60), +0x34 the oscillator a note takes
OS_TICKS = 0xC0573CE8            # script_load_meter.s:LM_OS_TICKS on the synth
TRANSPORT = 0xC0583C98           # script_hw.s:HW_TRANSPORT on the synth: 0 stopped, 1 playing


def entry(name, ok, detail):
    return {"id": f"blueresampling:{name}", "ok": bool(ok), "detail": str(detail)}


class Rig(fx.Rig):
    """fx_level_cases.Rig with the synth's flash bank, so the start's load leaves [User] ready to add to."""

    def __init__(self, payload, worker, work, sd=None):
        source, self.capture = Path(work) / "rx.raw", Path(work) / "tx.raw"
        source.write_bytes(fx.test_signal(burst=False))
        os.environ["BLECH_SPORT_RX_SOURCE"] = str(source)
        os.environ["BLECH_SPORT_TX_CAPTURE"] = str(self.capture)
        self.port = BlackfinPort(worker, operating=True, timeout=15, rom=SysControl(),
                                 sport=dict(core_hz=fx.CORE_HZ, input="file"), host_transport="fifo")
        self.port.__enter__()
        try:
            profile = identify(payload)
            self.build = profile.build
            flash = sp.blank_synth_flash(machine, sp.build_bank(sp.synthetic_waves()))
            self.m = machine.Machine(payload, flash=flash, profile=profile, dsp_backend=self.port)
            self.card = fat32.format_image(128 * 1024 * 1024)   # an empty card: WRITE makes the sample file
            self.m.insert_card(sd or SDCard(MemoryMedium(self.card)))
            self.dev = Dev(payload, machine=self.m)
            while not self.m.booted and self.m.time_ns < 12e9 and not self.m.asserts:
                self.m.run_until(self.m.time_ns / 1e9 + .1)
            if not self.m.booted:
                raise BackendError(f"no main screen after {self.m.time_ns / 1e9:.1f} s")
            self.m.finish_boot()
            self.run(0.5)
        except BaseException:
            self.close()
            raise

    def u32(self, address):          # the patch's own RAM: no Sampler-to-synth mapping (Dev.u32 maps STATE)
        return struct.unpack("<I", bytes(self.m.uc.mem_read(address, 4)))[0]

    def window(self):
        be = self.port.backend
        return b"".join(be.read(a, min(0x100000, spec.PCM_END - a)) for a in range(spec.DSP_BASE, spec.PCM_END, 0x100000))

    def pad(self, on):
        self.m.send([4, 0, 0, 100 if on else 0, 1 if on else 0])
        self.run(0.3)


def correlation(x, y):
    n = min(len(x), len(y))
    x, y = x[:n], y[:n]
    mx, my = sum(x) / n, sum(y) / n
    sxy = sum((a - mx) * (b - my) for a, b in zip(x, y))
    sx, sy = math.sqrt(sum((a - mx) ** 2 for a in x)), math.sqrt(sum((b - my) ** 2 for b in y))
    return sxy / (sx * sy) if sx and sy else 0.0


def rms(frames):
    return math.sqrt(sum(a * a + b * b for a, b in frames) / max(1, len(frames)))


def is_kept(r):
    """True while a take waits for WRITE or EXIT; it has no [User] number until then."""
    return r.u32(spec.RT + spec.RT_TAKEK) == spec.TAKE_K


def take(r, seconds=0.1):
    """A take of `seconds` of the pad, kept -> (stop's result, its address, bytes)."""
    call = r.dev.call
    r.pad(True)
    call(START)
    r.run(seconds)
    stopped = call(STOP, 1)
    r.pad(False)
    return stopped, r.u32(spec.RT + spec.RT_TAKE), r.u32(spec.RT + spec.RT_TAKEB)


def write_first(r, base, size):
    """WRITE of the kept take as [User] 1."""
    be, call = r.port.backend, r.dev.call
    pcm = be.read(base, size)
    written = call(WRITE, 1)
    data = card_file(r.card, SAMPLE_PATH + "e2sSample.all")
    got = entry_of(data, FIRST_SLOT) if data else None
    u = user(r.dev, 1)
    name = got and got["esli"][2:18].split(b"\0")[0]
    return [entry("write", written == spec.E_OK and got and got["pcm"] == pcm and got["fmt"][:3] == (1, 1, 48000)
                  and name == b"RES0501" and u["slot"] == FIRST_SLOT and u["base"] == base and r.u32(spec.STATE) == 1
                  and r.u32(spec.RT + spec.RT_TAKEK) == 0,
                  f"WRITE {written}, slot {FIRST_SLOT + 1}: {got and len(got['pcm'])} bytes, same as the take "
                  f"{bool(got and got['pcm'] == pcm)}, name {name}, [User] 1 slot {u['slot']} at {u['base']:#x}")]


def write_cases(r, payload):
    """With [User] 1 written: a second take thrown away, a third written over [User] 1, and a start from the card."""
    be, call, out = r.port.backend, r.dev.call, []
    data = card_file(r.card, SAMPLE_PATH + "e2sSample.all")
    # EXIT: the next take is thrown away; its room is free again
    nxt = r.u32(spec.STATE + 8)
    stopped, at, n = take(r)
    kept = is_kept(r)
    dropped = call(WRITE, 0)
    out.append(entry("exit_discards", stopped == spec.E_OK and kept and at == nxt and dropped == spec.E_OK
                     and r.u32(spec.STATE) == 1 and r.u32(spec.STATE + 8) == nxt and r.u32(spec.RT + spec.RT_TAKEK) == 0
                     and card_file(r.card, SAMPLE_PATH + "e2sSample.all") == data,
                     f"take kept {kept} at {at:#x}, thrown away {dropped}: [User] {r.u32(spec.STATE)}, "
                     f"S_NEXT {r.u32(spec.STATE + 8):#x} (was {nxt:#x}), sample file unchanged"))
    # a take written over [User] 1: the number plays the new one
    stopped, at, n = take(r, 0.2)
    third = be.read(at, n)
    over = call(WRITE, 1)
    data2 = card_file(r.card, SAMPLE_PATH + "e2sSample.all")
    got2 = entry_of(data2, FIRST_SLOT) if data2 else None
    u = user(r.dev, 1)
    out.append(entry("write_over", over == spec.E_OK and got2 and got2["pcm"] == third and u["base"] == at and u["bytes"] == n
                     and u["slot"] == FIRST_SLOT and r.u32(spec.STATE) == 1 and r.u32(spec.STATE + 8) > at,
                     f"WRITE over [User] 1 {over}: slot {FIRST_SLOT + 1} has the new take {bool(got2 and got2['pcm'] == third)}, "
                     f"[User] 1 at {u['base']:#x} ({u['bytes']} bytes), [User] {r.u32(spec.STATE)}"))
    # a new start reads it from the card: [User] 1 is RES0501 with the take's values
    p = boot_image(payload, None, bytearray(r.card), seconds=6.0, dsp=True)
    u = user(p, 1)
    back = last_dsp(p, u["base"], n) if u["bytes"] == n else None
    osc = bytes(p.read(spec.USER_OSC, 16)).split(b"\0")[0]
    out.append(entry("restart", p.u32(spec.STATE) == 1 and osc == b"RES0501" and back == third,
                     f"after a start [User] {p.u32(spec.STATE)} '{osc.decode('latin-1')}', {u['bytes']} bytes, "
                     f"values as written {back == third}"))
    return out


def shift_rec(r):
    r.m.press(SHIFT, True)
    r.run(0.05)
    r.dev.press(REC)
    r.m.press(SHIFT, False)
    r.run(0.3)


def ui_take(r, seconds, stop=KEY_STOP):
    """SHIFT + REC, PLAY with the pad held, `stop` after `seconds` -> the texts of the view on the way; r.crowded what
    page_overlap found ready, running and kept."""
    shift_rec(r)
    opened = texts_of(r.dev), r.dev.screen()["number"]
    crowded = [page_overlap(r.dev)]
    r.pad(True)
    r.dev.press(PLAY, 0.2)
    running = texts_of(r.dev)
    r.run(seconds)
    line3 = texts_of(r.dev)[2]      # page_overlap draws its frames 0.25 s apart, while the view writes the length anew each frame
    crowded.append(f"third line {line3!r} beside the length" if line3 else None)
    r.dev.press(stop, 0.4)
    r.pad(False)
    crowded.append(page_overlap(r.dev))
    r.crowded = crowded
    return opened, running, texts_of(r.dev)


def engine_oscs(r):
    """The oscillator each of the 16 parts of the sound engine hands a note."""
    return [struct.unpack("<H", bytes(r.m.uc.mem_read(PARTS + i * PART_STRIDE + ENGINE_OSC, 2)))[0] for i in range(16)]


def pad_wave(r, pad):
    """A pad pressed and let go -> the first wave the voice gets in between (r0 to r3, then the two words on the stack), or None."""
    calls = []

    def on_wave(uc, address, size_, data):
        at = uc.reg_read(UC_ARM_REG_SP)
        calls.append([uc.reg_read(x) for x in (UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3)]
                     + list(struct.unpack("<2I", bytes(uc.mem_read(at, 8)))))
    wave = sp.FUNCS["wave_to_dsp"]
    hook = r.m.uc.hook_add(unicorn.UC_HOOK_CODE, on_wave, begin=wave, end=wave)
    r.m.uc.ctl_flush_tb()
    r.m.send([4, pad, 0, 100, 1])
    r.run(0.3)
    r.m.uc.hook_del(hook)
    r.m.send([4, pad, 0, 0, 0])
    r.run(0.3)
    return calls[0] if calls else None


RS_SCREEN = 37                   # the BLECH menu's screen on the synth, where the view stands
LM, PLAY_MODE, REC_MODE = 0xC0345BD0, 0x95, 0xDD   # the synth's LED manager; mode bytes of PLAY and REC (script_resample.s)


def led_modes(r):
    """(PLAY's mode, REC's mode, PLAY lit, REC lit) as the LED manager wants them."""
    lm = r.u32(LM)
    raw = bytes(r.m.uc.mem_read(lm, 0x100))
    return raw[PLAY_MODE], raw[REC_MODE], int(raw[PLAY_MODE + 1] != 0), int(raw[REC_MODE + 1] != 0)


def transfer_case(r):
    """TRANSFER's box (script_transfer.s) comes up while a take runs: take and pattern stop and the take is kept, as with STOP."""
    shift_rec(r)
    r.dev.press(PLAY, 0.4)
    step = lambda: (r.m.uc.mem_read(RS_STATE + 2, 1)[0], r.u32(TRANSPORT))
    ran = step()
    r.m.uc.mem_write(sysex.TR_AT + 12, struct.pack("<I", r.u32(OS_TICKS)))   # as the runtime's transfer_note at a BEGIN
    r.m.uc.mem_write(sysex.TR_AT, struct.pack("<I", 1))
    r.run(0.4)
    shown, in_box = r.u32(sysex.TR_AT + 16), step()
    r.run(2.5)
    gone, after = r.u32(sysex.TR_AT + 16), step()
    r.dev.press(KEY_EXIT, 0.4)
    thrown = step()
    r.dev.press(KEY_EXIT, 0.4)
    return entry("ends_with_a_file_transfer", ran == (1, 1) and shown == 1 and in_box == (2, 0) and gone == 0 and after == (2, 0) and thrown == (0, 0) and not r.m.asserts,
                 f"(step, transport) with a take {ran}, with the box {in_box}, after it {after}, after EXIT {thrown}, asserts {r.m.asserts}")


def ui_cases(r):
    """The view: SHIFT + REC, PLAY, STOP or REC, the pads on a kept take, the dial, WRITE and EXIT, the end of the room, and
    SHIFT + REC without the DSP's marker."""
    out, dev = [], r.dev
    main = dev.screen()["number"]
    rs = lambda: bytes(r.m.uc.mem_read(RS_STATE, 8))
    pattern = lambda: bytes(r.m.uc.mem_read(r.u32(PATTERN_PTR), PATTERN_BYTES))
    own = engine_oscs(r)
    # a take written over [User] 1, picked with the dial
    loaded, nxt = r.u32(spec.STATE), r.u32(spec.STATE + 8)
    take = min(spec.REC_END - nxt, spec.VOICE_MAX)   # a take gets at most what a voice plays
    room = f"/{take * 10 // 96000 // 10}.{take * 10 // 96000 % 10}s"   # rs_seconds: tenths cut
    # the ready view has the page Sampling Source and a page with the room of the [User] samples, used and all of it in MB (the red's sampling window
    # has Memory in MB); a take runs on the first
    low = min([user(dev, k)["base"] for k in range(1, loaded + 1)] + [nxt])
    mb = lambda n: f"{(n * 10 >> 20) // 10}.{(n * 10 >> 20) % 10}"
    shift_rec(r)
    first_page = (counter(dev), texts_of(dev))
    ready_leds = led_modes(r)
    dev.press(KEY_EDIT, 0.3)
    source = (counter(dev), texts_of(dev))
    dev.press(KEY_EDIT, 0.3)
    memory = (counter(dev), texts_of(dev))
    dev.press(KEY_EDIT, 0.3)
    wrapped = (counter(dev), texts_of(dev))
    dev.press(KEY_EDIT, 0.3)
    r.pad(True)
    dev.press(PLAY, 0.2)
    taking = (counter(dev), texts_of(dev)[0])
    r.run(0.3)
    taking_leds = led_modes(r)
    dev.press(KEY_STOP, 0.4)
    r.pad(False)
    kept_leds = led_modes(r)
    dev.press(KEY_EXIT, 0.5)
    after_leds = led_modes(r)
    dev.press(KEY_MENU, 0.5)
    menu_after = dev.screen()["number"]
    dev.press(KEY_EXIT, 0.5)
    out.append(entry("ui_memory_page", first_page == ((0, 3), ("RESAMPLING", "PRESS PLAY", ""))
                     and source == ((1, 3), ("Sampling Source", "Resampling", ""))
                     and memory == ((2, 3), ("Memory", f"{mb(nxt - low)}/{mb(spec.REC_END - low)} [MB]", "")) and wrapped == first_page
                     and taking == ((0, 1), "Now Sampling!") and dev.screen()["number"] == main,
                     f"ready {first_page}, EDIT {source}, {memory}, {wrapped}, PLAY on the source page {taking}"))
    # REC and PLAY as the red's sampling (Korg's 0xC008939C): ready both blink (mode 2), a take both lit (its state 11), kept
    # and gone what the transport says (stopped: mode 1, dark)
    out.append(entry("ui_leds", ready_leds[:2] == (2, 2) and taking_leds == (1, 1, 1, 1) and kept_leds == (1, 1, 0, 0)
                     and after_leds == (1, 1, 0, 0),
                     f"(PLAY mode, REC mode, PLAY, REC): ready {ready_leds}, take {taking_leds}, kept {kept_leds}, EXIT {after_leds}"))
    # MENU after EXIT opens the firmware's menu, not the view again (Pascal: the view caught him)
    out.append(entry("ui_menu_after_exit", menu_after not in (main, RS_SCREEN),
                     f"MENU after EXIT: screen {menu_after} (view {RS_SCREEN}, main {main})"))
    opened, running, kept = ui_take(r, 0.3)
    crowded = r.crowded
    was_kept, during = is_kept(r), r.u32(spec.STATE)
    # the pads play the kept take; PLAY gives the parts their own oscillators back before the pattern runs, STOP the take again
    base, size, osc = r.u32(spec.RT + spec.RT_TAKE), r.u32(spec.RT + spec.RT_TAKEB), spec.OSC_LAST + spec.TAKE_K
    before = pattern()
    r.run(0.1)
    listening = engine_oscs(r)
    heard = [pad_wave(r, 0), pad_wave(r, 5)]
    dev.press(PLAY, 0.3)
    playing = r.u32(TRANSPORT), engine_oscs(r)
    dev.press(KEY_STOP, 0.3)
    again = r.u32(TRANSPORT), engine_oscs(r)
    out += [
        entry("ui_preview", listening == [osc] * 16
              and all(h and h[2] == base and h[4] == spec.min_loop(h[5]) and h[3] == size - 2 - h[4] for h in heard)
              and heard[0] is not None and heard[0][5] == spec.ROOT_WORD,
              f"kept take at {base:#x}, {size} bytes: parts play oscillator {sorted(set(listening))} "
              f"(the take's {osc}); pad 1 voice start {heard[0] and hex(heard[0][2])}, end {heard[0] and hex(heard[0][3])}, "
              f"pitch {heard[0] and hex(heard[0][5])}; pad 6 start {heard[1] and hex(heard[1][2])}"),
        entry("ui_preview_play", playing == (1, own) and again == (0, [osc] * 16),
              f"PLAY: transport {playing[0]}, parts {'own' if playing[1] == own else sorted(set(playing[1]))}; "
              f"STOP: transport {again[0]}, parts {sorted(set(again[1]))}"),
    ]
    dev.turn(-1)
    picked = texts_of(dev)
    dev.press(KEY_WRITE, 1.0)
    u = user(dev, 1)
    out.append(entry("ui_preview_write", engine_oscs(r) == own and pattern() == before,
                     f"after WRITE the parts play their own oscillators again {engine_oscs(r) == own}, "
                     f"pattern unchanged {pattern() == before}"))
    out += [
        entry("ui_open", opened[0] == ("RESAMPLING", "PRESS PLAY", "") and opened[1] != main,
              f"SHIFT + REC: screen {opened[1]} (main {main}), {opened[0]}"),
        entry("ui_record", running[0] == "Now Sampling!" and running[1].endswith(room) and running[2] == ""
              and kept == ("RESAMPLING", f"{loaded + 501}:(new)", "") and was_kept and during == loaded,
              f"PLAY: {running}, STOP: {kept}, kept {was_kept}, [User] {during}"),
        # the firmware draws the third line on the value's row: a text there runs into the value (the tester's photo)
        entry("ui_clean", crowded == [None] * 3, f"ready, running, kept: {crowded}"),
        entry("ui_dial_write", picked[1:] == ("501:RES0501", "") and dev.screen()["number"] == main and u["base"] == nxt
              and r.u32(spec.STATE) == loaded and r.u32(spec.RT + spec.RT_TAKEK) == 0,
              f"dial down: {picked[1:]}, WRITE: screen {dev.screen()['number']}, [User] 1 at {u['base']:#x} (take at {nxt:#x}), "
              f"[User] {r.u32(spec.STATE)}"),
    ]
    # REC stops, EXIT throws the take away
    nxt = r.u32(spec.STATE + 8)
    _, _, kept = ui_take(r, 0.2, stop=REC)
    dev.press(KEY_EXIT, 0.5)
    out.append(entry("ui_exit", kept[1] == f"{loaded + 501}:(new)" and dev.screen()["number"] == main
                     and r.u32(spec.STATE) == loaded and r.u32(spec.STATE + 8) == nxt and rs()[2] == 0
                     and engine_oscs(r) == own,
                     f"REC: {kept[1:]}, EXIT: screen {dev.screen()['number']}, [User] {r.u32(spec.STATE)}, "
                     f"S_NEXT {r.u32(spec.STATE + 8):#x} (was {nxt:#x}), parts play their own oscillators {engine_oscs(r) == own}"))
    # the end of the room stops the take by itself and offers the number
    r.m.uc.mem_write(spec.STATE + 8, struct.pack("<I", spec.REC_END - 0x400))
    shift_rec(r)
    r.pad(True)
    dev.press(PLAY, 0.6)
    r.pad(False)
    full = texts_of(dev)
    dev.press(KEY_EXIT, 0.5)
    out.append(entry("ui_full", full[1] == f"{loaded + 501}:(new)" and r.u32(spec.STATE) == loaded
                     and r.u32(spec.STATE + 8) == spec.REC_END - 0x400,
                     f"a take 0x400 bytes before the end: {full[1:]} without STOP, EXIT gives the room back"))
    # without the resampling's marker SHIFT + REC opens RECORD (its view shows source_cases' last recording), without the recording's too it stays the firmware's
    r.port.backend.write(spec.REC_LINE + spec.REC_MARK, bytes(4))
    r.m.uc.mem_write(RS_STATE, b"\xff")
    shift_rec(r)
    record = texts_of(dev)[:2]
    dev.turn(-1, 0.3)
    stays = texts_of(dev)[:2]
    dev.press(KEY_EXIT, 0.5)
    out.append(entry("ui_record_only", record == stays and record[1] == "REC0002" and rs()[0] == 2,
                     f"no resampling marker: SHIFT + REC {record}, dial left {stays}, RESAMPLING off ({rs()[0]})"))
    r.m.uc.mem_write(runtime_profile("synth").actions["NR_TAP_MARK"], bytes(4))
    shift_rec(r)
    out.append(entry("ui_stock", dev.screen()["number"] == main and rs()[0] == 2,
                     f"no marker: SHIFT + REC leaves screen {dev.screen()['number']}, RESAMPLING off ({rs()[0]})"))
    return out


def recorded(r, number):
    """/Recordings/RECnnnn.WAV -> ((channels, rate, bytes a sample), its values), or (None, ())."""
    data = card_file(r.card, f"/Recordings/REC{number:04d}.WAV")
    if not data:
        return None, ()
    with wave.open(io.BytesIO(data)) as w:
        n = w.getnframes()
        return (w.getnchannels(), w.getframerate(), w.getsampwidth()), struct.unpack(f"<{n}h", w.readframes(n))


def output_fit(values, tx):
    """The best correlation of a stretch of `values` with the DSP's output (sent negated: -1 is the same sound)."""
    part = values[4000:4800]
    return min((correlation(part, tx[k:k + len(part)]) for k in range(0, max(1, min(len(tx) - len(part), 14400)))), default=0.0)


def source_cases(r, osc):
    """The page Sampling Source: the dial between Resampling and RECORD, a recording, a resampling take after it and a recording
    after that, each with the DSP's output in it; the other source cannot be chosen while one runs. Part 1 plays the oscillator
    `osc` meanwhile, which sounds as long as the pad is held."""
    out, dev = [], r.dev
    own = engine_oscs(r)[0]
    r.encoder(fx.SAMPLE_ENCODER, osc - own)
    main = dev.screen()["number"]
    field = lambda name: r.u32(NATIVE_RECORDING + recording_runtime.PUBLIC_FIELDS[name])
    step = lambda: r.m.uc.mem_read(RS_STATE + 2, 1)[0]
    control = lambda: r.port.backend.read(spec.REC_LINE, 32)
    page = lambda: (counter(dev), texts_of(dev)[:2])
    resampling, record = ((1, 3), ("Sampling Source", "Resampling")), ("Sampling Source", "RECORD")

    def turned(by):
        dev.turn(by, 0.3)
        return page()

    def record_take(during=None):
        """PLAY in the RECORD view with the pad held, STOP after half a second -> (it ran, the DSP's output, during())."""
        r.pad(True)
        first = r.frame()
        dev.press(PLAY, 0.1)
        ran = field("PHASE") == 1
        seen = during() if during else None
        r.run(0.4)
        dev.press(KEY_STOP, 0.3)
        r.pad(False)
        for _ in range(20):
            if field("PHASE") == 0:
                break
            r.run(0.05)
        return ran, [(a + b) / 2 for a, b in r.frames(first, r.frame())], seen

    def recording_entry(name, number, ran, tx, extra=True, more=""):
        shape, values = recorded(r, number)
        fit = output_fit(values, tx) if len(values) > 4800 else 0.0
        out.append(entry(name, ran and shape == (1, 48000, 2) and max(map(abs, values), default=0) > 1000 and fit < -0.9999 and field("ERROR") == 0 and field("GAPS") == 0 and extra,
                         f"REC{number:04d}.WAV {shape}, {len(values)} frames, peak {max(map(abs, values), default=0)}, correlation with the "
                         f"DSP's output {fit:.6f}, error {field('ERROR')}, gaps {field('GAPS')}{more}"))

    loaded, nxt = r.u32(spec.STATE), r.u32(spec.STATE + 8)
    shift_rec(r)
    dev.press(KEY_EDIT, 0.3)
    at_first = page()
    down = turned(-1)
    right, further = turned(1), turned(1)
    back = turned(-1)
    again = turned(1)
    out.append(entry("source_dial", at_first == down == back == resampling and right == further == again and right[1] == record,
                     f"EDIT {at_first}, dial left {down}, right {right}, right {further}, left {back}, right {again}"))
    before = control()[16:]
    ran, tx, _ = record_take()
    recording_entry("source_record", 1, ran, tx, control()[16:] == before and (r.u32(spec.STATE), r.u32(spec.STATE + 8)) == (loaded, nxt),
                    f", resampling's words {control()[16:].hex()} (before {before.hex()})")

    # SHIFT + REC opens the source chosen last; resampling after a recording
    shift_rec(r)
    kept_choice = texts_of(dev)
    chosen = turned(-1)
    r.pad(True)
    first = r.frame()
    dev.press(PLAY, 0.2)
    running = step()
    shift_rec(r)
    still = step(), field("PHASE"), field("SETUP"), texts_of(dev)[0]
    if step() == 1:                 # REC ends a take that runs, with SHIFT or not
        dev.press(KEY_STOP, 0.4)
    r.pad(False)
    tx = [(a + b) / 2 for a, b in r.frames(first, r.frame())]
    base, size = r.u32(spec.RT + spec.RT_TAKE), r.u32(spec.RT + spec.RT_TAKEB)
    values = struct.unpack(f"<{size // 2}h", r.port.backend.read(base, size)) if step() == 2 else ()
    fit = output_fit(values, tx) if len(values) > 4800 else 0.0
    dev.press(KEY_EXIT, 0.5)
    out.append(entry("source_resampling_after_record", kept_choice[1].startswith("REC") and chosen == resampling and running == 1
                     and base == nxt and max(map(abs, values), default=0) > 1000 and fit < -0.9999 and (r.u32(spec.STATE), r.u32(spec.STATE + 8)) == (loaded, nxt),
                     f"SHIFT + REC {kept_choice}, dial left {chosen}, PLAY step {running}; {size} bytes at {base:#x}, peak "
                     f"{max(map(abs, values), default=0)}, correlation with the DSP's output {fit:.6f}"))
    out.append(entry("source_no_record_while_resampling", still[0] == 2 and still[1] == still[2] == 0 and still[3] == "RESAMPLING",
                     f"SHIFT + REC during a take ends it and stays in RESAMPLING: step, recording phase, setup, title {still}"))

    # a recording after resampling, looked at while it runs: the dial does not leave it
    shift_rec(r)
    opened = texts_of(dev)
    dev.press(KEY_EDIT, 0.3)
    chosen, selected = turned(1), field("SELECTED")

    def look():
        shift_rec(r)
        a = texts_of(dev)[0]
        return a, turned(-1)[1][0], field("PHASE"), step(), field("SELECTED")
    ran, tx, seen = record_take(look)
    # the RECORD view shows the last recording until the next one starts
    recording_entry("source_record_after_resampling", 2, ran and opened[0] == "RESAMPLING" and selected == 1
                    and chosen[1][1] == "REC0001", tx, more=f"; SHIFT + REC {opened}, dial right {chosen}")
    out.append(entry("source_no_resampling_while_recording", seen[0].startswith("REC ") and seen[1].startswith("REC ") and seen[2:] == (1, 0, 1),
                     f"SHIFT + REC while it records {seen[0]!r}, dial left {seen[1]!r}, phase, step, source {seen[2:]}"))
    # MENU after the RECORD view opens the firmware's menu, as after RESAMPLING (ui_menu_after_exit)
    if dev.screen()["number"] == main:
        shift_rec(r)
    view, setup = dev.screen()["number"], field("SETUP")
    dev.press(KEY_EXIT, 0.5)
    left_to = dev.screen()["number"]
    dev.press(KEY_MENU, 0.5)
    menu_after = dev.screen()["number"]
    dev.press(KEY_EXIT, 0.5)
    out.append(entry("source_menu_after_record", view == RS_SCREEN and setup == 1 and left_to == main and menu_after not in (main, RS_SCREEN),
                     f"RECORD's view: screen {view}, setup {setup}, EXIT: screen {left_to}, MENU: screen {menu_after} (view {RS_SCREEN}, main {main})"))
    # the choice back, for the cases behind
    shift_rec(r)
    left = turned(-1)
    dev.press(KEY_EXIT, 0.5)
    r.encoder(fx.SAMPLE_ENCODER, own - osc)
    out.append(entry("source_back", left == resampling and dev.screen()["number"] == main and not r.m.asserts,
                     f"dial left {left}, EXIT: screen {dev.screen()['number']} (main {main}), assertions {r.m.asserts}"))
    return out


def cases(payload, worker=None):
    worker = str(blackfin_worker.find(worker))
    out = []
    with tempfile.TemporaryDirectory(prefix="blue-resampling-") as work:
        r = Rig(payload, worker, work)
        try:
            be, call = r.port.backend, r.dev.call
            out.append(entry("dsp_code", be.read(spec.REC_LINE + spec.REC_MARK, 4) == struct.pack("<I", spec.REC_MAGIC),
                             f"marker at {spec.REC_LINE + spec.REC_MARK:#x}"))
            r.pad(True)
            osc = struct.unpack("<H", bytes(r.m.uc.mem_read(r.u32(PATTERN_PTR) + PART_OSC, 2)))[0]
            before = r.window()
            first = r.frame()
            started = call(START)
            r.run(0.25)
            middle = call(POS)
            r.run(0.25)
            stopped = call(STOP, 1)
            last = r.frame()
            after = r.window()
            base, size = r.u32(spec.RT + spec.RT_TAKE), r.u32(spec.RT + spec.RT_TAKEB)
            name = bytes(r.m.uc.mem_read(spec.USER_OSC + (spec.TAKE_K - 1) * 32, 16)).split(b"\0")[0]
            nxt, loaded = r.u32(spec.STATE + 8), r.u32(spec.STATE)
            room = (size & ~31) + 0x80
            lo, hi = base - spec.DSP_BASE, base - spec.DSP_BASE + room
            take = struct.unpack(f"<{size // 2}h", be.read(base, size))
            tx = [(a + b) / 2 for a, b in r.frames(first, last)]
            fit = min(((correlation(take[1000:3000], tx[1000 + k:3000 + k]), k) for k in range(0, 2400)))
            out += [
                entry("start_stop", started == spec.E_OK and stopped == spec.E_OK and 0 < middle < size,
                      f"start {started}, {middle} bytes after 0.25 s, stop {stopped}, {size} bytes"),
                entry("length", 0.45 * 96000 < size < 0.7 * 96000, f"{size} bytes = {size / 96000:.3f} s mono at 48 kHz"),
                entry("equals_output", fit[0] < -0.9999, f"correlation with the DSP's output {fit[0]:.6f} at lag {fit[1]}"),
                entry("only_its_room", before[:lo] == after[:lo] and before[hi:] == after[hi:]
                      and after[lo + size:hi] == bytes(room - size),
                      f"window {spec.DSP_BASE:#x}..{spec.PCM_END:#x} unchanged outside {base:#x}..{base + room:#x}, zeros behind the take"),
                entry("record", loaded == 0 and is_kept(r) and nxt == base + room and name == b"RESAMPLE",
                      f"[User] {loaded}, kept {is_kept(r)}, S_NEXT {nxt:#x}, the take's oscillator {name}"),
            ]
            out += write_first(r, base, size)
            # the pad on [User] 1: what the ARM hands the voice
            calls = []

            def on_wave(uc, address, size_, data):
                at = uc.reg_read(UC_ARM_REG_SP)
                calls.append([uc.reg_read(x) for x in (UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3)]
                             + list(struct.unpack("<2I", bytes(uc.mem_read(at, 8)))))
            r.pad(False)
            r.encoder(fx.SAMPLE_ENCODER, spec.OSC_COUNT - osc)
            wave = sp.FUNCS["wave_to_dsp"]
            hook = r.m.uc.hook_add(unicorn.UC_HOOK_CODE, on_wave, begin=wave, end=wave)
            r.m.uc.ctl_flush_tb()
            quiet = r.frame()
            r.run(0.3)
            first = r.frame()
            r.pad(True)
            last = r.frame()
            r.m.uc.hook_del(hook)
            r.pad(False)
            got = calls[0] if calls else None
            level, silence = rms(r.frames(first, last)), rms(r.frames(quiet, first))
            out += [
                entry("pad_plays_written", got and got[2] == base and got[3] == size - 2 - spec.min_loop(spec.ROOT_WORD)
                      and got[4] == spec.min_loop(spec.ROOT_WORD) and got[5] == spec.ROOT_WORD,
                      f"voice start {got and hex(got[2])}, loop {got and hex(got[3])} + {got and hex(got[4])}, "
                      f"pitch {got and hex(got[5])}; take at {base:#x}, {size} bytes"),
                # a loop of 0 bytes makes Korg's DSP end the voice at once (its step is held under the loop's length)
                entry("pad_sounds", level > 0.01 and level > 10 * silence,
                      f"output rms {level:.4f} while the pad plays the take, {silence:.4f} before"),
            ]
            out += write_cases(r, payload)
            # full: a take that starts 0x400 bytes before the end stops there
            kept_next = r.u32(spec.STATE + 8)
            r.m.uc.mem_write(spec.STATE + 8, struct.pack("<I", spec.REC_END - 0x400))
            tail_before = be.read(spec.REC_END, spec.PCM_END - spec.REC_END)
            full_start = call(START)
            r.run(0.05)
            pos = struct.unpack("<I", be.read(spec.REC_LINE + spec.REC_POS, 4))[0]
            full_bytes = call(POS)
            tail_after = be.read(spec.REC_END, spec.PCM_END - spec.REC_END)
            thrown = call(STOP, 0)
            out.append(entry("full_stops_at_end", full_start == spec.E_OK and pos == spec.REC_END and full_bytes == 0x400
                             and tail_before == tail_after and thrown == spec.E_OK,
                             f"start {full_start}, POS {pos:#x} (end {spec.REC_END:#x}), {full_bytes} bytes, nothing behind the end changed"))
            r.m.uc.mem_write(spec.STATE + 8, struct.pack("<I", kept_next))
            # a voice plays at most VOICE_MAX bytes: with the whole window free a take still ends there
            voice_start = call(START)
            r.run(0.02)
            voice_end = struct.unpack("<I", be.read(spec.REC_LINE + spec.REC_END_AT, 4))[0]
            thrown = call(STOP, 0)
            out.append(entry("take_ends_at_voice_max", voice_start == spec.E_OK and voice_end == kept_next + spec.VOICE_MAX
                             and kept_next + spec.VOICE_MAX < spec.REC_END and thrown == spec.E_OK
                             and r.u32(spec.STATE + 8) == kept_next,
                             f"start {voice_start} at {kept_next:#x}: END {voice_end:#x}, want {kept_next + spec.VOICE_MAX:#x} "
                             f"(window end {spec.REC_END:#x})"))
            out += source_cases(r, osc)
            out.append(transfer_case(r))
            out += ui_cases(r)   # last: its stock case takes the DSP's marker away
        finally:
            r.close()
    return out


HIGH_KEY = 127
VOICES, VOICE_STRIDE = 0xFF900EAC, 0x68   # the DSP's voice blocks: +0 type (0 = free), +0x14 the loop length << 12, +0x18 the phase << 12


def voices(be):
    """The DSP's playing voices -> {voice: (loop length << 12, phase << 12)}"""
    out = {}
    for v in range(24):
        at = VOICES + VOICE_STRIDE * v
        if struct.unpack("<I", be.read(at, 4))[0]:
            out[v] = struct.unpack("<2I", be.read(at + 0x14, 8))
    return out


def high_key_cases(payload, worker):
    """A mono and a stereo one-shot from the card ([User] 1 and 2, 48 kHz, so the pitch word is ROOT_WORD) played at key 127 by
    MIDI on part 1: the DSP's voice gets the loop min_loop(ROOT_WORD) and steps the key's full step through the sample, and the
    output sounds. With a loop shorter than the step, Korg's DSP holds the step at the loop's length less one."""
    values = SINE * 12                                   # 1 s at key 60, 21 ms at key 127
    data = sample_file([wav(values, 48000, 1, ("MONO", 0, 0, len(values) * 2 - 2, 1)),
                        wav([v for x in values for v in (x, x)], 48000, 2, ("STEREO", 0, 0, len(values) * 2 - 2, 1))])
    loop = spec.min_loop(spec.ROOT_WORD)
    want = 2 * 2 ** ((HIGH_KEY * 256 - spec.ROOT_WORD) / 3072)   # bytes per output frame
    out = []
    with tempfile.TemporaryDirectory(prefix="blue-highkey-") as work:
        r = Rig(payload, worker, work, card(data))
        try:
            be = r.port.backend
            for n, name in enumerate(("mono", "stereo")):
                osc = engine_oscs(r)[0]
                r.encoder(fx.SAMPLE_ENCODER, spec.OSC_COUNT + n - osc)
                r.run(0.3)
                before = set(voices(be))
                first = r.frame()
                r.m.midi(bytes([0x90, HIGH_KEY, 100]))
                for _ in range(12):   # the voice starts 1 to 6 ms after the note, depending on what the firmware is doing
                    r.run(0.001)
                    if set(voices(be)) - before:
                        break
                f1, a = r.frame(), voices(be)
                r.run(0.004)
                f2, b = r.frame(), voices(be)
                r.run(0.004)
                level = rms(r.frames(first, r.frame()))
                r.m.midi(bytes([0x80, HIGH_KEY, 0]))
                r.run(0.3)
                new = [v for v in b if v in a and v not in before]
                got = [((b[v][1] - a[v][1]) / max(1, f2 - f1) / 4096, b[v][0] >> 12) for v in new]
                out.append(entry(f"high_key_{name}", len(got) == 1 and got[0][1] == loop and abs(got[0][0] - want) < 0.05
                                 and level > 0.01,
                                 f"oscillator {engine_oscs(r)[0]}, key {HIGH_KEY}: voice (bytes a frame, loop bytes) {got}, want "
                                 f"({want:.2f}, {loop}); output rms {level:.4f}"))
        finally:
            r.close()
    return out


REQUIRED = "GELUMPE_DSP_REQUIRED"   # set in CI: a missing worker fails the case instead of leaving it out


def has_resampling(payload):
    """check.py runs this module for a blue copy with the user samples and the DSP tap, when a Blackfin worker is there or
    required."""
    if not has_user_samples(payload) or identify(payload).build != "synth":
        return False
    at = rec.LENGTH_WORD - 0xC0000000
    if len(payload) < at + 4 or struct.unpack_from("<I", payload, at)[0] <= rec.STREAM_LEN:
        return False
    return bool(blackfin_worker.find() or os.environ.get(REQUIRED))


def cases_task():
    if blackfin_worker.find() is None:
        return [entry("worker", False, f"{REQUIRED} is set, but there is no Blackfin worker (tools/dsp/build_qemu.py, BFIN_WORKER)")]
    try:
        return cases(parallel.shared["payload"]) + high_key_cases(parallel.shared["payload"], str(blackfin_worker.find()))
    except (OSError, BackendError, ValueError) as error:
        return [entry("session", False, error)]


def main():
    lifetime.load_gate()
    lifetime.exit_with_parent()
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("what", choices=("cases",))
    p.add_argument("--patched", required=True, type=Path)
    p.add_argument("--worker", help="a Blackfin worker (default: blackfin_worker.find)")
    a = p.parse_args()
    payload = a.patched.read_bytes()[0x100:]
    entries = cases(payload, a.worker) + high_key_cases(payload, str(blackfin_worker.find(a.worker)))
    print(json.dumps(entries, indent=1))
    return 0 if all(e["ok"] for e in entries) else 1


if __name__ == "__main__":
    sys.exit(main())
