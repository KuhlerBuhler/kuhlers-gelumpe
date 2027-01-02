# SPDX-License-Identifier: GPL-2.0-only
"""Emulator checks for the user samples patch of the synth (tools/patch/user_samples.py, docs/messungen/2026-11-12-blau-sample-import.md).

check.py runs `cases` on every patched copy that carries the patch's hook at the end of the PCM load (Korg's synth build only). A card
with `Sample/e2sSample.all` in the firmware's folder: its WAVs land in their own window of the DSP's memory, value for value (stereo averaged),
as new instruments with their name, loop and pitch, in the [User] group behind [Audio In], [User] n always the sample of slot 500 + n; the
encoder reaches them from SAW past the empty numbers and a pad plays the sample's start address. A sample larger than the room left, or not 16-bit PCM, is skipped and counted. The first skipped one is named
in the firmware's error window at power-on ("Sample <n>" and the reason), which stays until EXIT. With EXIT held at
power-on, or without the file, nothing is loaded and the list ends at Korg's last oscillator.

    tools/emu/.venv/bin/python tools/emu/user_samples_cases.py cases --patched NEW.VSB [--flash dump.bin] [--only N]
"""

import argparse
import json
import math
import random
import struct
import sys
from pathlib import Path

ROOT = Path(getattr(sys, "_MEIPASS", "") or Path(__file__).resolve().parents[2])
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools" / "patch"))
sys.path.insert(0, str(Path(__file__).parent))

import user_samples as spec  # noqa: E402
import synth_probe as sp  # noqa: E402
from machine import load_flash  # noqa: E402
import fat32  # noqa: E402
import lifetime  # noqa: E402
import machine  # noqa: E402
import menu_cases as mc  # noqa: E402
from dsp_model import DspModel  # noqa: E402
import parallel  # noqa: E402
from sdcard import MemoryMedium, SDCard  # noqa: E402
from splash_cases import Dev  # noqa: E402
from tools.patch import script_hooks  # noqa: E402

IMAGE = 0xC0000000
KILL = 0x2000                    # EXIT held at power-on
SLOTS = (500, 501, 502, 503)     # where the cases put their samples in the file


def has_hooks(payload):
    """True when the end of the PCM load calls into the patch's code."""
    if len(payload) < spec.HOOK - IMAGE + 4:
        return False
    word = struct.unpack_from("<I", payload, spec.HOOK - IMAGE)[0]
    return word >> 24 == 0xEB and spec.CODE_AT <= spec.HOOK + 8 + ((word & 0xFFFFFF) << 2) < spec.CODE_END


def entry(name, ok, detail):
    return {"id": f"usersamples:{name}", "ok": bool(ok), "detail": str(detail)}


# ---- the card
def wav(values, rate, channels=1, esli=None, bits=16, claim=None):
    """A RIFF/WAVE with 16-bit values (interleaved for stereo); `esli` = (name, start, loop, end, one_shot) adds the korg chunk;
    `claim` makes the data chunk say more bytes than follow."""
    data = b"".join(struct.pack("<h", v) for v in values)
    size = len(data) if claim is None else claim
    fmt = struct.pack("<HHIIHH", 1, channels, rate, rate * 2 * channels, 2 * channels, bits)
    body = b"WAVE" + b"fmt " + struct.pack("<I", 16) + fmt + b"data" + struct.pack("<I", size) + data + (b"\0" if len(data) & 1 else b"")
    if esli is not None:
        record = bytearray(1172)
        name, start, loop, end, one_shot = esli
        record[2:2 + len(name)] = name.encode()
        struct.pack_into("<III", record, 40, start, loop, end)
        record[52] = one_shot
        struct.pack_into("<I", record, 72, rate)
        chunk = b"esli" + struct.pack("<I", len(record)) + bytes(record)
        body += b"korg" + struct.pack("<I", len(chunk)) + chunk
    return b"RIFF" + struct.pack("<I", len(body)) + body


def sample_file(wavs, slots=SLOTS):
    """e2sSample.all with the WAVs in `slots`."""
    out = bytearray(4096)
    out[:16] = b"e2s sample all\x1a\0"
    for w, slot in zip(wavs, slots, strict=False):
        struct.pack_into("<I", out, 16 + 4 * slot, len(out))
        out += w
    return bytes(out)


def card(data):
    """A card with the file in both folders the firmware can use (the plain one and BLECH's)."""
    img = fat32.format_image(128 * 1024 * 1024)
    vol = fat32.Volume(img)
    if data is not None:
        for folder in ("electribe", "blechtribe"):
            vol.write(f"/KORG/{folder}/Sample/e2sSample.all", data)
    vol.close()
    return SDCard(MemoryMedium(img))


SINE = [int(9000 * math.sin(2 * math.pi * i / 100)) for i in range(4000)]
LEFT = [int(5000 * math.sin(2 * math.pi * i / 50)) for i in range(3000)]
RIGHT = [int(3000 * math.sin(2 * math.pi * i / 30)) for i in range(3000)]
STEREO = [v for pair in zip(LEFT, RIGHT) for v in pair]


def mono(values):
    return b"".join(struct.pack("<h", v) for v in values)


def averaged(left, right):
    return b"".join(struct.pack("<h", (a + b) >> 1) for a, b in zip(left, right))


# ---- a booted device
def boot(payload, flash, data, held=0, seconds=4.0):
    if flash is None:
        flash = sp.blank_synth_flash(machine, sp.build_bank(sp.synthetic_waves()))
    probe = sp.Probe(payload, flash, card=card(data))
    probe.m.held = held
    probe.run_to(seconds)
    probe.m.finish_boot()
    return probe


def state(p):
    keys = ("loaded", "rejected", "next", "last", "br", "status")
    return dict(zip(keys, (p.u32(spec.STATE + 4 * i) for i in range(len(keys)))))


def counts(p):
    return [p.u32(sp.RAM[k]) for k in ("count_instruments", "count_mspr", "count_msrl", "count_smpr")]


def is_empty(rec):
    return rec == {"name": "", "group": spec.USER_GROUP, "wave": spec.WAVE_NONE}


def record(p, index):
    raw = p.read(spec.OSC_TABLE + index * spec.OSC_STRIDE, spec.OSC_STRIDE)
    return {"name": raw[:16].split(b"\0")[0].decode("latin-1"), "group": raw[16], "wave": struct.unpack_from("<H", raw, 18)[0]}


def case_load(payload, flash):
    """Two samples: mono with its esli record, stereo without one."""
    files = [wav(SINE, 44100, 1, ("SINE A", 0, 1000, 7998, 0)), wav(STEREO, 22050, 2)]
    plain = boot(payload, flash, None)
    p = boot(payload, flash, sample_file(files))
    base, s = counts(plain), state(p)
    first = record(p, spec.OSC_COUNT)
    second = record(p, spec.OSC_COUNT + 1)
    after = record(p, spec.OSC_COUNT + 2)
    a = p.chain(first["wave"])
    b = p.chain(second["wave"])
    pcm_a = p.dsp_bytes(a["smpr"][0], len(SINE) * 2)
    pcm_b = p.dsp_bytes(b["smpr"][0], len(LEFT) * 2)
    word = lambda rate: round(256 * (spec.ROOT_KEY + 12 * math.log2(48000 / rate)))   # noqa: E731
    return [
        entry("status", s["status"] == spec.ST_OK and s["loaded"] == 2 and s["rejected"] == 0, s),
        entry("tables", counts(p) == [c + 2 for c in base], f"counts {base} -> {counts(p)}"),
        entry("list_end", s["last"] == spec.OSC_LAST + 2, f"the list ends at {s['last']:#x}"),
        entry("records", first["name"] == "SINE A" and second["name"] == "USER" and first["group"] == second["group"] == spec.USER_GROUP
              and is_empty(after), f"{first} {second}, the next record {after}"),
        entry("pcm_mono", pcm_a == mono(SINE), f"{len(SINE)} values at {a['smpr'][0]:#x}: {'equal' if pcm_a == mono(SINE) else pcm_a and pcm_a[:16].hex()}"),
        entry("pcm_stereo", pcm_b == averaged(LEFT, RIGHT), f"{len(LEFT)} averaged values at {b['smpr'][0]:#x}"),
        entry("behind_factory", a["smpr"][0] >= 0x365AE0 and a["smpr"][0] % 32 == 0 and b["smpr"][0] >= a["smpr"][0] + len(SINE) * 2 + 64
              and b["smpr"][0] % 32 == 0, f"starts {a['smpr'][0]:#x}, {b['smpr'][0]:#x}"),
        entry("loop", a["smpr"][1:3] == [1000, 7998] and not a["smpr"][3] & 0x10000 and b["smpr"][1:3] == [5998 - spec.min_loop(b["pitch_word"]), 5998] and b["smpr"][3] & 0x10000,
              f"esli loop 1000, end 7998 looped: {a['smpr']}; no esli, one-shot over all, its last {spec.min_loop(b['pitch_word'])} bytes looped: {b['smpr']}"),
        entry("pitch", abs(a["pitch_word"] - word(44100)) <= 1 and abs(b["pitch_word"] - word(22050)) <= 1,
              f"{a['pitch_word']} for 44.1 kHz (exact {word(44100)}), {b['pitch_word']} for 22.05 kHz (exact {word(22050)})"),
    ]


def case_play(payload, flash):
    """The encoder walks from SAW over [Audio In] into [User]; a pad plays the sample's start."""
    p = boot(payload, flash, sample_file([wav(SINE, 48000, 1, ("PLAY", 0, 0, 7998, 0))]))
    want = p.chain(record(p, spec.OSC_COUNT)["wave"])["smpr"][0]
    p.select_osc(spec.OSC_COUNT)
    played = p.press_pad()["call"]
    # one more step wraps to the first oscillator, one back to the user sample again
    return [entry("pad_plays_sample", played is not None and played["start"] == want,
                  f"the voice starts at {played and hex(played['start'])}, the sample lies at {want:#x}")]


def case_reject(payload, flash):
    """Too large for the room and an 8-bit WAV are skipped; the sample behind them still loads, as its own number."""
    files = [wav(SINE[:64], 48000, claim=0x1000000), wav(SINE[:64], 48000, bits=8), wav(SINE, 48000, 1, ("AFTER", 0, 0, 7998, 0))]
    p = boot(payload, flash, sample_file(files))
    s = state(p)
    recs = [record(p, spec.OSC_COUNT + i) for i in range(3)]
    return [entry("skips", s["status"] == spec.ST_OK and s["loaded"] == 1 and s["rejected"] == 2 and is_empty(recs[0]) and is_empty(recs[1])
                  and recs[2]["name"] == "AFTER", f"{s}, records {recs}"),
            entry("skipped_numbers_taken", p.call(US_FIRST) == 4, f"the first free number is {p.call(US_FIRST)}")]


SCREENS = 0xC03406B0             # the synth's screen manager (the Sampler's 0xC03404C0), +0x24 the open window


def window_of(p):
    mgr = p.u32(SCREENS)
    return p.u32(mgr + 0x24) if mgr else 0


def line(p, at):
    try:
        return p.read(at, 0x20).split(b"\0")[0].decode("latin-1")
    except Exception:   # a copy without the stubs: the hooked word is someone else's code
        return None


def wav_tag(values, rate, tag, channels=1):
    """A 16-bit WAV whose fmt chunk says format `tag` and `channels`."""
    w = bytearray(wav(values, rate, channels))
    struct.pack_into("<HH", w, 20, tag, channels)
    return bytes(w)


def window_boot(payload, flash, data, held=0):
    """A boot that notes the two lines the error window's class takes for its text objects (behind our two stubs)."""
    if flash is None:
        flash = sp.blank_synth_flash(machine, sp.build_bank(sp.synthetic_waves()))
    probe = sp.Probe(payload, flash, card=card(data))
    probe.m.held = held
    seen = {}
    symbols = spec.build_code()[2]
    from unicorn import UC_HOOK_CODE
    from unicorn.arm_const import UC_ARM_REG_R8, UC_ARM_REG_R9
    for name, reg in (("window_title", UC_ARM_REG_R9), ("window_text", UC_ARM_REG_R8)):
        at = symbols[name] + 8
        probe.m.uc.hook_add(UC_HOOK_CODE, lambda uc, a, n, u, name=name, reg=reg: seen.__setitem__(name, line(probe, uc.reg_read(reg))), begin=at, end=at)
    probe.run_to(4.0)
    probe.m.finish_boot()
    return probe, seen


def case_error_window(payload, flash):
    """A skipped sample opens the firmware's error window at power-on, as on the red: "Sample <n>" of the first one left out and
    why; it stays until EXIT. All good, or EXIT held at power-on: no window."""
    out = []
    for name, files, text in (
            ("bits", [wav(SINE, 48000, 1, ("GOOD", 0, 0, 7998, 0)), wav(SINE[:64], 48000, bits=8), wav(SINE[:64], 48000, claim=0x1000000)], "8 bit, use 16"),
            ("tag", [wav(SINE, 48000), wav_tag(SINE[:64], 48000, 3)], "not PCM, tag 3"),
            ("channels", [wav(SINE, 48000), wav_tag(SINE[:66], 48000, 1, channels=3)], "3 channels, max 2"),
            ("big", [wav(SINE, 48000), wav(SINE[:64], 48000, claim=0x1000000)], "too big for memory"),
            ("rate", [wav(SINE, 48000), wav(SINE[:64], 500)], "500 Hz not usable")):
        p, seen = window_boot(payload, flash, sample_file(files))
        s = state(p)
        want = {"window_title": "Sample 502", "window_text": text}
        out.append(entry(f"window_{name}", s["loaded"] == 1 and s["rejected"] == len(files) - 1 and window_of(p) and seen == want
                         and not p.m.asserts, f"{s}, window {window_of(p):#x}, lines {seen}"))
    dev = Dev(payload, machine=p.m)
    mc.press(dev, "exit", wait=1.0)
    out.append(entry("window_exit_closes", not window_of(p) and not p.m.asserts, f"window {window_of(p):#x} after EXIT"))
    p, seen = window_boot(payload, flash, sample_file([wav(SINE, 48000), wav(SINE, 22050)]))
    out.append(entry("window_none_when_clean", state(p)["rejected"] == 0 and not window_of(p) and not seen, f"window {window_of(p):#x}, lines {seen}"))
    p, seen = window_boot(payload, flash, sample_file([wav(SINE[:64], 48000, bits=8)]), held=KILL)
    out.append(entry("window_none_kill_switch", state(p)["status"] == spec.ST_EXIT and not window_of(p) and not seen,
                     f"{state(p)}, window {window_of(p):#x}, lines {seen}"))
    return out


def case_off(payload, flash):
    """EXIT held at power-on, or no file: nothing loads, the tables and the list stay Korg's."""
    plain = boot(payload, flash, None)
    held = boot(payload, flash, sample_file([wav(SINE, 48000)]), held=KILL)
    out = []
    for name, p, status in (("kill_switch", held, spec.ST_EXIT), ("no_file", plain, spec.ST_NOFILE)):
        s = state(p)
        out.append(entry(name, s["status"] == status and s["loaded"] == 0 and s["last"] == spec.OSC_LAST
                         and is_empty(record(p, spec.OSC_COUNT)) and not p.m.asserts,
                         f"{s}, counts {counts(p)}, record {spec.OSC_COUNT}: {record(p, spec.OSC_COUNT)}"))
    out.append(entry("same_tables", counts(held) == counts(plain), f"{counts(held)} with EXIT held, {counts(plain)} without a file"))
    return out


def case_menu(payload, flash):
    """BLECH's list has no USER SAMPLES row on the blue, with a good file, with samples left out, with a bad file and without one: VERSION
    stands where it did without the patch (menu_cases checks the rest of the list). Only where the copy has the BLECH menu."""
    if not mc.has_menu(payload):
        return []
    mc.for_build(payload)
    out = []
    files = [wav(SINE[:64], 48000, bits=8), wav(SINE, 48000, 1, ("A", 0, 0, 7998, 0)), wav(SINE, 48000, 1, ("B", 0, 0, 7998, 0))]
    for name, data in (("menu_counts", sample_file(files)), ("menu_all_loaded", sample_file(files[1:])),
                       ("menu_bad_file", b"not a sample file" + bytes(4096)), ("menu_no_file", None)):
        dev = Dev(payload, machine=boot(payload, flash, data).m)
        mc.goto_top(dev, mc.LIST_VERSION)
        row = (mc.state(dev, mc.S_PAGE), mc.counter(dev), mc.texts_of(dev)[:2])
        ok = row == (mc.LIST_VERSION, (mc.LIST_VERSION, mc.LIST_COUNT), mc.version_texts(payload)) and not dev.m.asserts
        out.append(entry(name, ok, f"row {row}, VERSION is {mc.version_texts(payload)} and the list has {mc.LIST_COUNT} rows"))
    same = script_hooks.runtime_profile("synth").actions["US_STATE"] == spec.STATE
    out.append(entry("menu_state_address", same, f"the runtime reads {script_hooks.runtime_profile('synth').actions['US_STATE']:#x}, the patch writes {spec.STATE:#x}"))
    api = script_hooks.runtime_profile("synth").actions["US_API"]
    out.append(entry("menu_api_address", api == spec.CODE2, f"the runtime calls {api:#x}, the patch's vector is at {spec.CODE2:#x}"))
    return out


PATTERN_PTR = 0xC033E6A4         # -> the pattern object (the synth has it at the Sampler's address)
PART_OSC = 0x80C                 # the object + this: part 1's oscillator, u16 (the pattern block starts at +4)


def saved_with_user_osc(payload, flash, data, k=1):
    """Part 1 on [User] k (1 to k have samples), WRITE twice: the flash after the pattern is stored, and where the sample lies."""
    p = boot(payload, flash, data)
    p.select_osc(spec.OSC_LAST + k)
    p.run(2.0)       # the OSC value popup closes first; WRITE while it shows stores nothing
    chosen = p.u16(p.u32(PATTERN_PTR) + PART_OSC)
    start = p.chain(record(p, spec.OSC_LAST + k)["wave"])["smpr"][0]
    dev = Dev(payload, machine=p.m)
    mc.press(dev, "write", wait=0.6)
    mc.press(dev, "write", wait=3.0)
    return bytes(p.m.flash.mem), chosen, start


def restarted(payload, saved, data, held=0):
    """A new start on the stored flash: part 1's oscillator, what a pad plays, and the oscillator one encoder step on."""
    p = sp.Probe(payload, saved, card=card(data))
    p.m.held = held
    p.run_to(4.0)
    p.m.finish_boot()
    osc = p.u16(p.u32(PATTERN_PTR) + PART_OSC)
    played = p.press_pad()["call"]
    name = record(p, osc)["name"]
    p.encoder_osc(1)
    p.run(1.0)
    return p, osc, played, name, p.u16(p.u32(PATTERN_PTR) + PART_OSC)


def case_pattern(payload, flash):
    """A pattern with a [User] oscillator, written and started again: with the same card it plays the same sample; without the
    file, or with EXIT held at power-on, the stored number stays and the part is silent (an empty record), nothing breaks."""
    data = sample_file([wav(SINE, 48000, 1, ("PATTERN", 0, 0, 7998, 0))])
    saved, chosen, start = saved_with_user_osc(payload, flash, data)
    out = [entry("pattern_stores_user_osc", chosen == spec.OSC_COUNT, f"part 1 on {chosen} before WRITE")]
    p, osc, played, name, step = restarted(payload, saved, data)
    out.append(entry("pattern_same_sample_after_restart", osc == spec.OSC_COUNT and played is not None and played["start"] == start
                     and name == "PATTERN" and not p.m.asserts,
                     f"part 1 on {osc} ({name}), the voice starts at {played and hex(played['start'])}, the sample at {start:#x}"))
    for label, data_again, held in (("no_file", None, 0), ("exit", data, KILL)):
        p, osc, played, name, step = restarted(payload, saved, data_again, held)
        out.append(entry(f"pattern_{label}_silent", osc == spec.OSC_COUNT and name == "" and played is None and step <= spec.OSC_LAST
                         and not p.m.asserts,
                         f"part 1 on {osc} ({name}), PCM voice {played}, one encoder step on: {step}"))
    return out


# ---- IMPORT SAMPLE and SAMPLE EDIT at run time (the vector at spec.CODE2; the BLECH menu calls it)
SCRATCH = spec.RUN_END            # free image RAM behind the patch's run time areas: the path the cases pass
US_IMPORT, US_SET, US_STORE = spec.CODE2, spec.CODE2 + 4, spec.CODE2 + 8
US_STEP, US_FIRST = spec.CODE2 + 52, spec.CODE2 + 56


def wav_raw(channels, rate, bits, frames, tag=1):
    """A WAV whose fmt chunk comes behind a LIST chunk, with `frames` frames of a formula; -> (file, the 16-bit mono values the
    import must make of it: 24 bit keeps the upper 16, stereo is (left + right) >> 1)."""
    width = bits // 8
    data, want = bytearray(), []
    for i in range(frames):
        chans = [int(7000 * math.sin(2 * math.pi * i / (40 + 13 * c))) * (256 if bits == 24 else 1) for c in range(channels)]
        for v in chans:
            data += (v & ((1 << bits) - 1)).to_bytes(width, "little")
        top = [v >> 8 if bits == 24 else v for v in chans]
        want.append(top[0] if channels == 1 else (top[0] + top[1]) >> 1)
    fmt = struct.pack("<HHIIHH", tag, channels, rate, rate * width * channels, width * channels, bits)
    body = (b"WAVE" + b"LIST" + struct.pack("<I", 6) + b"INFOab" + b"fmt " + struct.pack("<I", 16) + fmt
            + b"data" + struct.pack("<I", len(data)) + bytes(data))
    return b"RIFF" + struct.pack("<I", len(body)) + body, mono(want)


def card_image(files):
    """{path: bytes} -> the card image (a bytearray the emulator writes into)."""
    img = fat32.format_image(128 * 1024 * 1024)
    vol = fat32.Volume(img)
    for path, data in files.items():
        vol.write(path, data)
    vol.close()
    return img


def boot_image(payload, flash, img, seconds=4.0, dsp=False):
    """`dsp` attaches the DSP model before the start, so reads of the sample memory return what the start wrote."""
    if flash is None:
        flash = sp.blank_synth_flash(machine, sp.build_bank(sp.synthetic_waves()))
    probe = sp.Probe(payload, flash, card=SDCard(MemoryMedium(img)))
    if dsp:
        DspModel.attach(probe.m)
    probe.run_to(seconds)
    probe.m.finish_boot()
    return probe


def sample_dir(p):
    """The folder of the sample file as the loader wrote its path (PATH), with the slash."""
    path = p.read(spec.PATH, 0x100).split(b"\0")[0].decode("latin-1")
    return path[:path.rindex("/") + 1]


def import_wav(p, name, k):
    path = (sample_dir(p) + name).encode() + b"\0"
    p.uc.mem_write(SCRATCH, path)
    return p.call(US_IMPORT, SCRATCH, k, limit_s=30.0)


def card_file(img, path):
    vol = fat32.Volume(img)
    try:
        return vol.read(path)
    except Exception:
        return None


def last_dsp(p, address, length):
    """What the last write that covers `address` put there (a sample written again in its place)."""
    for start, data in reversed(p.dsp_segments()):
        if start <= address and address + length <= start + len(data):
            return data[address - start:address - start + length]
    return None


def entry_of(data, slot):
    """(head offset, fmt, data bytes, esli record) of a slot of a sample file."""
    off = struct.unpack_from("<I", data, 16 + 4 * slot)[0]
    if not off:
        return None
    fmt = struct.unpack_from("<HHIIHH", data, off + 20)
    size = struct.unpack_from("<I", data, off + 40)[0]
    pcm = data[off + 44:off + 44 + size]
    esli = data[off + 44 + size + 16:off + 44 + size + 16 + 1172]
    return {"off": off, "fmt": fmt, "pcm": pcm, "esli": esli, "riff": struct.unpack_from("<I", data, off + 4)[0], "tag": data[off + 44 + size:off + 44 + size + 4]}


def ut_at(p, k):
    """Where the record of [User] k's loaded sample is."""
    return spec.UT + (p.read(spec.MAP + k, 1)[0] - 1) * 64


def user(p, k):
    raw = p.read(ut_at(p, k), 64)
    slot, ch = struct.unpack_from("<HB", raw, 0)
    ix = struct.unpack_from("<4H", raw, 4)
    entry_, esli, size, base, start, loop, end, rate, flags = struct.unpack_from("<9I", raw, 12)
    return {"slot": slot, "ch": ch, "ix": ix, "entry": entry_, "bytes": size, "base": base, "start": start, "loop": loop, "end": end,
            "rate": rate, "flags": flags}


SAMPLE_PATH = "/KORG/blechtribe/Sample/"


def case_import(payload, flash):
    """IMPORT SAMPLE: a 24-bit stereo WAV (fmt behind a LIST chunk) becomes [User] 2 behind the one the start loaded: 16-bit mono in
    the file behind the old samples, the head last, the values in the DSP behind the first sample, its record and name in the list;
    a new start loads both. Then a mono WAV over [User] 1: same slot, new place in the file and the DSP, the list stays 2 long."""
    first = wav(SINE, 48000, 1, ("FIRST", 0, 0, 7998, 0))
    src, want = wav_raw(2, 32000, 24, 1500)
    over, want_over = wav_raw(1, 44100, 16, 900)
    img = card_image({SAMPLE_PATH + "e2sSample.all": sample_file([first]), SAMPLE_PATH + "Stereo24.wav": src,
                      SAMPLE_PATH + "OVER.WAV": over})
    p = boot_image(payload, flash, img)
    old_size = len(card_file(img, SAMPLE_PATH + "e2sSample.all"))
    result = import_wav(p, "Stereo24.wav", 2)
    s, rec = state(p), record(p, spec.OSC_COUNT + 1)
    chain = p.chain(rec["wave"])
    in_dsp = last_dsp(p, chain["smpr"][0], len(want))
    data = card_file(img, SAMPLE_PATH + "e2sSample.all")
    e = entry_of(data, 501)
    played = (p.select_osc(spec.OSC_COUNT + 1), p.press_pad()["call"])[1]
    out = [
        entry("import_result", result == spec.E_OK and s["loaded"] == 2 and s["last"] == spec.OSC_LAST + 2,
              f"result {result}, state {s}"),
        entry("import_record", rec["name"] == "Stereo24" and rec["group"] == spec.USER_GROUP, rec),
        entry("import_dsp", in_dsp == want and chain["smpr"][1:3] == [len(want) - 2 - spec.min_loop(chain["pitch_word"]), len(want) - 2] and chain["smpr"][3] & spec.ONE_SHOT,
              f"{len(want)} bytes at {chain['smpr'][0]:#x}: {'equal' if in_dsp == want else in_dsp and in_dsp[:16].hex()}, smpr {chain['smpr']}"),
        entry("import_file", e is not None and e["off"] == old_size and e["fmt"] == (1, 1, 32000, 64000, 2, 16) and e["pcm"] == want
              and e["tag"] == b"korg" and e["esli"][2:10] == b"Stereo24" and struct.unpack_from("<I", e["esli"], 48)[0] == len(want) - 2
              and e["riff"] + 8 == len(data) - old_size,
              f"entry {e and (e['off'], e['fmt'], e['riff'], e['tag'], e['esli'][:18])}, file {old_size} -> {len(data)}"),
        entry("import_plays", played is not None and played["start"] == chain["smpr"][0], f"voice {played}"),
    ]
    again = boot_image(payload, flash, bytearray(img))
    rec2 = record(again, spec.OSC_COUNT + 1)
    out.append(entry("import_after_restart", state(again)["loaded"] == 2 and rec2["name"] == "Stereo24"
                     and again.dsp_bytes(again.chain(rec2["wave"])["smpr"][0], len(want)) == want, f"{state(again)}, {rec2}"))
    before = user(p, 1)
    result = import_wav(p, "OVER.WAV", 1)
    after, rec1 = user(p, 1), record(p, spec.OSC_COUNT)
    chain1 = p.chain(rec1["wave"])
    data = card_file(img, SAMPLE_PATH + "e2sSample.all")
    e = entry_of(data, 500)
    out.append(entry("import_replace", result == spec.E_OK and state(p)["loaded"] == 2 and rec1["name"] == "OVER"
                     and after["slot"] == 500 and after["ix"] == before["ix"] and after["base"] > before["base"]
                     and last_dsp(p, chain1["smpr"][0], len(want_over)) == want_over and e["pcm"] == want_over and e["off"] > old_size,
                     f"result {result}, before {before}, after {after}, record {rec1}"))
    errors = {"k_too_far": import_wav(p, "OVER.WAV", spec.USER_NUMBERS + 1), "no_file": import_wav(p, "MISSING.WAV", 3)}
    out.append(entry("import_refused", errors == {"k_too_far": spec.E_K, "no_file": spec.E_SRC} and state(p)["loaded"] == 2,
                     f"{errors}, {state(p)}"))
    return out


def case_import_new_file(payload, flash):
    """IMPORT SAMPLE on a card without the sample file and without the folder Sample: both are made, the sample plays as [User] 1;
    a WAV of 8 bits is refused and leaves nothing."""
    src, want = wav_raw(1, 48000, 16, 700)
    img = card_image({"/KORG/blechtribe/Media/IMPORT.wav": src, "/KORG/blechtribe/Media/EIGHT.wav": wav(SINE[:64], 48000, bits=8)})
    p = boot_image(payload, flash, img)
    folder = sample_dir(p)
    p.uc.mem_write(SCRATCH, (folder[:-len("Sample/")] + "Media/EIGHT.wav").encode() + b"\0")
    eight = p.call(US_IMPORT, SCRATCH, 1, limit_s=30.0)
    p.uc.mem_write(SCRATCH, (folder[:-len("Sample/")] + "Media/IMPORT.wav").encode() + b"\0")
    result = p.call(US_IMPORT, SCRATCH, 1, limit_s=30.0)
    data = card_file(img, SAMPLE_PATH + "e2sSample.all")
    e = data and entry_of(data, 500)
    rec = record(p, spec.OSC_COUNT)
    return [entry("new_file", eight == spec.E_FMT and result == spec.E_OK and state(p)["loaded"] == 1 and rec["name"] == "IMPORT"
                  and data is not None and data[:16] == b"e2s sample all\x1a\0" and e and e["off"] == 4096 and e["pcm"] == want,
                  f"8 bit: {eight}, import {result}, {state(p)}, record {rec}, file {data and len(data)}")]


def case_edit(payload, flash):
    """SAMPLE EDIT: START and TUNE act at once on the tables and reach the file only with the store, a new start keeps them;
    REVERSE and PLAY LEVEL store at once and write the values again in their place, reversed or times 4 held at 16 bits."""
    loud = [min(32767, max(-32768, 3 * v)) for v in SINE]
    img = card_image({SAMPLE_PATH + "e2sSample.all": sample_file([wav(loud, 48000, 1, ("EDIT", 0, 1000, 7998, 0))])})
    p = boot_image(payload, flash, img)
    rec = record(p, spec.OSC_COUNT)
    u = user(p, 1)
    base_pitch = p.chain(rec["wave"])["pitch_word"]
    results = [p.call(US_SET, 1, spec.F_START, 200), p.call(US_SET, 1, spec.F_TUNE, 12)]
    live = p.chain(rec["wave"])
    file_before = entry_of(card_file(img, SAMPLE_PATH + "e2sSample.all"), 500)["esli"]
    results.append(p.call(US_STORE, 1, limit_s=20.0))
    stored = entry_of(card_file(img, SAMPLE_PATH + "e2sSample.all"), 500)["esli"]
    out = [entry("edit_live", results == [0, 0, 0] and live["smpr"][:3] == [u["base"] + 200, 800, 7798]
                 and live["pitch_word"] == base_pitch + (12 << spec.TUNE_SHIFT), f"results {results}, chain {live}, base {u['base']:#x}"),
           entry("edit_store", struct.unpack_from("<I", file_before, 40)[0] == 0 and struct.unpack_from("<I", stored, 40)[0] == 200
                 and stored[77] == 12, f"start {struct.unpack_from('<I', stored, 40)[0]}, tune {stored[77]}")]
    again = boot_image(payload, flash, bytearray(img))
    c = again.chain(record(again, spec.OSC_COUNT)["wave"])
    out.append(entry("edit_after_restart", c["smpr"][1:3] == [800, 7798] and c["pitch_word"] == base_pitch + (12 << spec.TUNE_SHIFT),
                     f"chain {c}"))
    reverse = p.call(US_SET, 1, spec.F_REVERSE, 1, limit_s=30.0)
    rev = last_dsp(p, u["base"], len(loud) * 2)
    want_rev = mono(loud[::-1])
    flag = entry_of(card_file(img, SAMPLE_PATH + "e2sSample.all"), 500)["esli"][54]
    c = p.chain(rec["wave"])
    out.append(entry("edit_reverse", reverse == 0 and rev == want_rev and flag & 1 and c["smpr"][0] == u["base"] + 200 and state(p)["loaded"] == 1,
                     f"result {reverse}, {'reversed' if rev == want_rev else rev and rev[:16].hex()}, esli[54] {flag}, chain {c}"))
    rev_boot = boot_image(payload, flash, bytearray(img))
    rb = rev_boot.dsp_bytes(user(rev_boot, 1)["base"], len(loud) * 2)
    out.append(entry("edit_reverse_after_restart", rb == want_rev, "reversed" if rb == want_rev else rb and rb[:16].hex()))
    level = [p.call(US_SET, 1, spec.F_REVERSE, 0, limit_s=30.0), p.call(US_SET, 1, spec.F_LEVEL, 1, limit_s=30.0)]
    got = last_dsp(p, u["base"], len(loud) * 2)
    want_level = mono([min(32767, max(-32768, 4 * v)) for v in loud])
    out.append(entry("edit_level", level == [0, 0] and got == want_level, f"results {level}, {'x4 held' if got == want_level else got and got[:16].hex()}"))
    return out


def with_esli_byte(w, index, value):
    """The WAV `w` with byte `index` of its esli record set."""
    at = w.index(b"esli") + 8 + index
    return w[:at] + bytes([value]) + w[at + 1:]


def ref_snap(values, point, low, high, win=128):
    """DECLICK's rule in frames (mono): within `win` frames of `point`, between `low` and `high`, the nearest frame where the
    wave crosses zero (0, or a sign change from the frame before; none on `low`, its frame before is not read), ties to the earlier one;
    without one the frame of the smallest |value|, ties to the nearer one."""
    first, last = max(point - win, low), min(point + win, high)
    if first > last:
        return point
    cross, quiet = None, None
    for f in range(first, last + 1):
        before = values[f - 1] if f > low else values[f]
        crossing = values[f] == 0 or (values[f] < 0) != (before < 0)
        d = abs(f - point)
        if crossing and (cross is None or d < cross[0]):
            cross = (d, f)
        level = (abs(values[f]), d)
        if quiet is None or level < quiet[0]:
            quiet = (level, f)
    return cross[1] if cross else quiet[1]


def ref_points(values, start, loop, end):
    """(start, loop, end) in frames -> the moved ones, as dc_points: END from the moved start, a loop on START or END follows it."""
    s = ref_snap(values, start, 0, end)
    e = ref_snap(values, end, s, len(values) - 1)
    lp = s if loop == start else e if loop == end else ref_snap(values, loop, s, e)
    return s, lp, e


def smpr_frames(p, k):
    """(start, loop, end) of [User] k's SMPR record in frames of its sample."""
    u = user(p, k)
    start, loop, end, _ = p.chain(record(p, spec.OSC_COUNT + k - 1)["wave"])["smpr"]
    s = (start - u["base"]) // 2
    return s, s + loop // 2, s + end // 2


def case_declick(payload, flash):
    """DECLICK (esli[53] bit 0): a sample with it plays from points moved to the nearest zero crossing within 128 frames (the
    SMPR record, worked out against the values the start wrote into the DSP), the shown points and the file keep the ones set.
    Without a crossing in the window the quietest frame. SET switches it at once and stores it; a moved START moves at once;
    REVERSE writes the values again and the points are worked out on the turned ones; a new start reads it from the file."""
    lifted = [5000 + int(3000 * math.sin(2 * math.pi * i / 70)) for i in range(3000)]    # never crosses zero
    one = with_esli_byte(wav(SINE, 48000, 1, ("WAVE", 2 * 1030, 2 * 2020, 2 * 3970, 0)), 53, 1)
    two = with_esli_byte(wav(lifted, 48000, 1, ("LIFTED", 2 * 1000, 2 * 1500, 2 * 2900, 0)), 53, 1)
    img = card_image({SAMPLE_PATH + "e2sSample.all": sample_file([one, two])})
    p = boot_image(payload, flash, img, dsp=True)
    u1, u2 = user(p, 1), user(p, 2)
    want1, want2 = ref_points(SINE, 1030, 2020, 3970), ref_points(lifted, 1000, 1500, 2900)
    got1, got2 = smpr_frames(p, 1), smpr_frames(p, 2)
    out = [
        entry("declick_load", got1 == want1 and want1 != (1030, 2020, 3970) and (u1["start"], u1["loop"], u1["end"]) == (2060, 4040, 7940)
              and p.read(spec.UT + spec.U_DECLICK, 1) == b"\1",
              f"SMPR {got1}, reference {want1}, record {u1['start'] // 2, u1['loop'] // 2, u1['end'] // 2}"),
        entry("declick_quiet", got2 == want2 and want2 != (1000, 1500, 2900), f"SMPR {got2}, reference {want2}"),
    ]
    off = p.call(US_SET, 1, spec.F_DECLICK, 0, limit_s=30.0)
    got_off = smpr_frames(p, 1)
    bit_off = entry_of(card_file(img, SAMPLE_PATH + "e2sSample.all"), 500)["esli"][53]
    on = p.call(US_SET, 1, spec.F_DECLICK, 1, limit_s=30.0)
    got_on = smpr_frames(p, 1)
    bit_on = entry_of(card_file(img, SAMPLE_PATH + "e2sSample.all"), 500)["esli"][53]
    out.append(entry("declick_switch", (off, on) == (0, 0) and got_off == (1030, 2020, 3970) and bit_off == 0 and got_on == want1
                     and bit_on == 1, f"results {off, on}, OFF {got_off} esli[53] {bit_off}, ON {got_on} esli[53] {bit_on}"))
    moved = p.call(US_SET, 1, spec.F_START, 2 * 1130, limit_s=30.0)
    got_moved = smpr_frames(p, 1)
    want_moved = ref_points(SINE, 1130, 2020, 3970)
    out.append(entry("declick_live", moved == 0 and got_moved == want_moved and user(p, 1)["start"] == 2260,
                     f"result {moved}, SMPR {got_moved}, reference {want_moved}, record {user(p, 1)['start'] // 2}"))
    again = boot_image(payload, flash, bytearray(img), dsp=True)
    got_again = smpr_frames(again, 1)
    out.append(entry("declick_after_restart", got_again == want1, f"SMPR {got_again}, reference {want1}"))
    rev = p.call(US_SET, 2, spec.F_REVERSE, 1, limit_s=30.0)
    got_rev = smpr_frames(p, 2)
    want_rev = ref_points(lifted[::-1], 1000, 1500, 2900)
    out.append(entry("declick_reverse", rev == 0 and got_rev == want_rev and want_rev != want2,
                     f"result {rev}, SMPR {got_rev}, reference {want_rev}"))
    return out


def case_import_menu(payload, flash):
    """DATA UTILITY > IMPORT SAMPLE, the blue's last page there: the firmware's file browser, opened down to the Sample folder,
    lists its .wav files, ENTER picks one and asks for the number, the first free one offered; the dial walks every [User] number from
    1 up ("501:" and an existing one's name, a free one "502:(new)"), ENTER imports and says so; EXIT on the number goes back to the list. A folder
    without a .wav file shows only Upper Folder."""
    if not mc.has_menu(payload):
        return []
    mc.for_build(payload)
    mc.INIT_PAGE = payload[mc.INIT_CODE - IMAGE:mc.INIT_CODE - IMAGE + 4] != b"\xff" * 4     # as mc.boot() sets it
    if not mc.US_PAGE:
        return [entry("import_menu_page", False, "no IMPORT SAMPLE page in a copy with the user samples")]
    first = wav(SINE, 48000, 1, ("FIRST", 0, 0, 7998, 0))
    src, want = wav_raw(1, 44100, 16, 1200)
    img = card_image({SAMPLE_PATH + "e2sSample.all": sample_file([first]), SAMPLE_PATH + "Kick.wav": src,
                      SAMPLE_PATH + "notes.txt": b"x"})
    p = boot_image(payload, flash, img)
    dev = Dev(payload, machine=p.m)
    page = mc.du_pages().index("IMPORT SAMPLE")
    mc.goto_du(dev, page)
    closed = (mc.state(dev, mc.S_LEVEL), mc.texts_of(dev), brw_rows(dev))
    mc.press(dev, "menu", wait=0.6)
    opened = (mc.texts_of(dev)[:2], brw_rows(dev)[0])
    mc.press(dev, "exit", wait=0.6)
    shut = (mc.state(dev, mc.S_LEVEL), mc.texts_of(dev))
    mc.press(dev, "menu", wait=0.6)
    browse(dev, "KORG", "blechtribe", "Sample")
    turn_to(dev, "Kick.wav")
    listed = mc.texts_of(dev)
    mc.press(dev, "menu", wait=0.6)
    target = mc.texts_of(dev)
    dev.turn(-1, wait=0.3)
    existing = mc.texts_of(dev)
    dev.turn(-1, wait=0.3)
    floor = mc.texts_of(dev)
    dev.turn(3, wait=0.3)
    ceiling = mc.texts_of(dev)
    mc.press(dev, "exit", wait=0.6)
    back = (mc.state(dev, mc.S_LEVEL), mc.texts_of(dev))
    mc.press(dev, "menu", wait=0.6)
    mc.press(dev, "menu", wait=3.0)
    done = mc.texts_of(dev)
    s, rec = state(p), record(p, spec.OSC_COUNT + 1)
    e = entry_of(card_file(img, SAMPLE_PATH + "e2sSample.all"), 501)
    out = [
        entry("import_menu_press_enter", closed == (mc.LEVEL_DU, ("IMPORT SAMPLE", "", "press  [ Enter ]"), [(0, "")] * 3)
              and opened == (("IMPORT SAMPLE", "KORG"), (9, "KORG")) and shut == (mc.LEVEL_DU, closed[1]) and not dev.m.asserts,
              f"page {closed}, ENTER {opened}, EXIT {shut}"),
        entry("import_menu_lists_wav", listed[:2] == ("IMPORT SAMPLE", "Kick.wav") and not dev.m.asserts, listed),
        entry("import_menu_number", target == ("IMPORT SAMPLE", "502:(new)", "") and existing == ("IMPORT SAMPLE", "501:FIRST", "")
              and floor == existing and ceiling == ("IMPORT SAMPLE", "504:(new)", "") and not dev.m.asserts, f"{target}, {existing}, at 1 {floor}, up {ceiling}"),
        entry("import_menu_exit_to_list", back == (mc.LEVEL_DU, listed), back),
        entry("import_menu_imports", done[:2] == ("IMPORT SAMPLE", "imported") and s["loaded"] == 2 and rec["name"] == "Kick"
              and e is not None and e["pcm"] == want and not dev.m.asserts, f"{done}, state {s}, record {rec}, file entry {e is not None}"),
    ]
    mc.press(dev, "menu", wait=0.6)
    again = mc.texts_of(dev)
    out.append(entry("import_menu_next_number", again == ("IMPORT SAMPLE", "503:(new)", ""), again))
    bare_img = card_image({SAMPLE_PATH + "e2sSample.all": sample_file([first])})
    bare = Dev(payload, machine=boot_image(payload, flash, bare_img).m)
    mc.goto_du(bare, page)
    mc.press(bare, "menu", wait=0.6)
    browse(bare, "KORG", "blechtribe", "Sample")
    bare.turn(1, wait=0.3)
    empty = (mc.texts_of(bare)[1], brw_rows(bare))
    out.append(entry("import_menu_no_file", empty == ("Upper Folde", [(7, "Upper Folder"), (0, ""), (0, "")])
                     and card_file(bare_img, SAMPLE_PATH + "e2sSample.all") == sample_file([first]) and not bare.m.asserts, empty))
    return out


def browse(dev, *folders):
    """In IMPORT SAMPLE's list, from the root: the dial onto each folder in turn and ENTER into it."""
    for name in folders:
        turn_to(dev, name)
        mc.press(dev, "menu", wait=0.6)


def turn_to(dev, name, steps=12):
    """The dial up until the list's entry (the value line) is `name`; -> whether it got there."""
    for _ in range(steps):
        if mc.texts_of(dev)[1] == name:
            return True
        dev.turn(1, wait=0.3)
    return mc.texts_of(dev)[1] == name


def brw_rows(dev):
    """The three rows the browser shows: (icon byte, name) each, (0, '') for an empty one."""
    raw = dev.read(mc.STATE + 0x118, 48)
    return [(raw[i * 16], raw[i * 16 + 1:i * 16 + 16].split(b"\0")[0].decode("latin-1")) for i in range(3)]


def case_import_folders(payload, flash):
    """IMPORT SAMPLE browses the card like the firmware's own browser: it starts at the root, folders come first (folder icon 9),
    then the .wav files (file icon 8, without ".wav"), other files and hidden folders not at all. ENTER on a folder opens it with
    Upper Folder (icon 7) on top and the cursor there, ENTER on Upper Folder goes back up. A .wav from a subfolder and one from the
    root import with their names. The folder stays when the page is left and opened again."""
    if not mc.has_menu(payload):
        return []
    mc.for_build(payload)
    mc.INIT_PAGE = payload[mc.INIT_CODE - IMAGE:mc.INIT_CODE - IMAGE + 4] != b"\xff" * 4
    if not mc.US_PAGE:
        return [entry("import_folders_page", False, "no IMPORT SAMPLE page in a copy with the user samples")]
    first = wav(SINE, 48000, 1, ("FIRST", 0, 0, 7998, 0))
    kick, kick_want = wav_raw(1, 44100, 16, 900)
    snare, snare_want = wav_raw(2, 48000, 16, 700)
    img = card_image({SAMPLE_PATH + "e2sSample.all": sample_file([first]), "/Drums/Kick.wav": kick, "/Drums/Sub/Hat.wav": kick,
                      "/Drums/notes.txt": b"x", "/Snare.wav": snare, "/.trash/Old.wav": kick})
    p = boot_image(payload, flash, img)
    dev = Dev(payload, machine=p.m)
    page = mc.du_pages().index("IMPORT SAMPLE")
    mc.goto_du(dev, page)
    mc.press(dev, "menu", wait=0.6)
    root = (mc.texts_of(dev)[1], brw_rows(dev))
    want_root = ("KORG", [(9, "KORG"), (9, "Drums"), (8 + 0x40, "Snare")])
    out = [entry("import_folders_root", root == want_root and mc.state(dev, mc.S_LEVEL) == mc.LEVEL_DU and not dev.m.asserts,
                 f"{root}, want {want_root}")]
    turn_to(dev, "Drums")
    mc.press(dev, "menu", wait=0.6)
    inside = (mc.texts_of(dev)[1], brw_rows(dev))
    want_inside = ("Upper Folde", [(7, "Upper Folder"), (9, "Sub"), (8 + 0x40, "Kick")])
    out.append(entry("import_folders_open", inside == want_inside and not dev.m.asserts, f"{inside}, want {want_inside}"))
    mc.goto_du(dev, page)                       # left and opened again: still in Drums
    mc.press(dev, "menu", wait=0.6)
    kept = (mc.texts_of(dev)[1], brw_rows(dev)[0])
    out.append(entry("import_folders_kept", kept == ("Upper Folde", (7, "Upper Folder")), kept))
    turn_to(dev, "Kick.wav")
    mc.press(dev, "menu", wait=0.6)
    target = mc.texts_of(dev)
    mc.press(dev, "menu", wait=3.0)
    done = mc.texts_of(dev)
    rec = record(p, spec.OSC_COUNT + 1)
    e = entry_of(card_file(img, SAMPLE_PATH + "e2sSample.all"), 501)
    out.append(entry("import_folders_sub_wav", target == ("IMPORT SAMPLE", "502:(new)", "") and done[:2] == ("IMPORT SAMPLE", "imported")
                     and rec["name"] == "Kick" and e is not None and e["pcm"] == kick_want and not dev.m.asserts,
                     f"{target}, {done}, record {rec}, file entry {e is not None}"))
    dev.turn(-5, wait=0.3)                      # back on Upper Folder, ENTER: the root again
    mc.press(dev, "menu", wait=0.6)
    up = (mc.texts_of(dev)[1], brw_rows(dev))
    out.append(entry("import_folders_upper", up == want_root and not dev.m.asserts, f"{up}, want {want_root}"))
    turn_to(dev, "Snare.wav")
    mc.press(dev, "menu", wait=0.6)
    mc.press(dev, "menu", wait=3.0)
    done = mc.texts_of(dev)
    rec = record(p, spec.OSC_COUNT + 2)
    e = entry_of(card_file(img, SAMPLE_PATH + "e2sSample.all"), 502)
    out.append(entry("import_folders_root_wav", done[:2] == ("IMPORT SAMPLE", "imported") and rec["name"] == "Snare"
                     and e is not None and e["pcm"] == snare_want and not dev.m.asserts, f"{done}, record {rec}, file entry {e is not None}"))
    return out


def case_edit_menu(payload, flash):
    """DATA UTILITY > SAMPLE EDIT, behind IMPORT SAMPLE: ENTER opens its ten pages (counter n/10, the tab says Sample) on SELECT
    SAMPLE; the dial picks the [User] sample, EDIT walks START POINT, END POINT, LOOP START, SAMPLE TUNE, PLAY LEVEL, ONE SHOT,
    REVERSE, DECLICK and DELETE SAMPLE (the picked sample) and wraps. The points play at once and stay in order, TUNE stops at -63, ONE SHOT keeps the loop
    point and is stored at once, REVERSE turns the values at once; EXIT writes the points and TUNE into the file and goes back to
    the page, a new start has them. Without a [User] sample ENTER says so."""
    if not mc.has_menu(payload):
        return []
    mc.for_build(payload)
    mc.INIT_PAGE = payload[mc.INIT_CODE - IMAGE:mc.INIT_CODE - IMAGE + 4] != b"\xff" * 4     # as mc.boot() sets it
    if not mc.US_PAGE:
        return [entry("edit_menu_page", False, "no SAMPLE EDIT page in a copy with the user samples")]
    loud = SINE[:4000]
    files = [wav(loud, 48000, 1, ("FIRST", 0, 0, 7998, 0)), wav(SINE[:2000], 48000, 1, ("SECOND", 0, 0, 3998, 0))]
    img = card_image({SAMPLE_PATH + "e2sSample.all": sample_file(files)})
    p = boot_image(payload, flash, img)
    dev = Dev(payload, machine=p.m)
    page = mc.du_pages().index("SAMPLE EDIT")
    mc.goto_du(dev, page)
    start_page = mc.texts_of(dev)
    mc.press(dev, "menu", wait=0.6)
    select = (mc.texts_of(dev), mc.counter(dev), mc.tab(dev), mc.state(dev, mc.S_LEVEL))
    picks = []
    for step in (1, 1, -1):
        dev.turn(step)
        picks.append(mc.texts_of(dev)[1:])
    walk = []
    for _ in range(9):
        mc.press(dev, "edit_next", wait=0.4)
        walk.append((mc.counter(dev)[0], mc.texts_of(dev)[:2]))
    mc.press(dev, "edit_next", wait=0.4)
    wrapped = (mc.counter(dev)[0], mc.texts_of(dev)[0])
    mc.press(dev, "edit_next", wait=0.4)
    dev.turn(1)
    dev.turn(3)
    moved = mc.texts_of(dev)[1]
    u = user(p, 1)
    rec = record(p, spec.OSC_COUNT)
    live = p.chain(rec["wave"])["smpr"][0]
    for _ in range(2):
        mc.press(dev, "edit_next", wait=0.4)
    loop = mc.texts_of(dev)[1]
    mc.press(dev, "edit_next", wait=0.4)
    dev.turn(5)
    tune_up = mc.texts_of(dev)[1]
    dev.turn(-80)
    tune_floor = mc.texts_of(dev)[1]
    for _ in range(2):
        mc.press(dev, "edit_next", wait=0.4)
    loop_before = user(p, 1)["loop"]
    dev.turn(1, wait=3.0)
    chain = p.chain(rec["wave"])
    smpr = chain["smpr"]
    word = struct.unpack("<h", struct.pack("<H", chain["pitch_word"]))[0]   # TUNE -63 takes it below 0, the patch's word is signed
    one_shot = (mc.texts_of(dev)[:2], user(p, 1)["flags"] >> 24, user(p, 1)["loop"] == loop_before,
                entry_of(card_file(img, SAMPLE_PATH + "e2sSample.all"), 500)["esli"][52],
                smpr[1] == max(smpr[2] - spec.min_loop(word), 0), bool(smpr[3] & spec.ONE_SHOT))
    mc.press(dev, "edit_next", wait=0.4)
    dev.turn(1, wait=3.0)
    reverse = (mc.texts_of(dev)[1], user(p, 1)["flags"] & 0xFF)
    rev = last_dsp(p, u["base"], len(loud) * 2)
    mc.press(dev, "exit", wait=3.0)
    back = (mc.state(dev, mc.S_LEVEL), mc.texts_of(dev))
    esli = entry_of(card_file(img, SAMPLE_PATH + "e2sSample.all"), 500)["esli"]
    stored = (struct.unpack_from("<I", esli, 40)[0], struct.unpack_from("b", esli, 77)[0], esli[54] & 1)
    out = [
        entry("edit_menu_opens", start_page == ("SAMPLE EDIT", "", mc.PRESS)
              and select == (("SELECT SAMPLE", "501:FIRST", ""), (0, 10), "Sample", 10) and not dev.m.asserts, f"{start_page}, {select}"),
        entry("edit_menu_select", picks == [("502:SECOND", ""), ("502:SECOND", ""), ("501:FIRST", "")], picks),
        entry("edit_menu_pages", [w[0] for w in walk] == list(range(1, 10)) and [w[1][0] for w in walk]
              == ["START POINT", "END POINT", "LOOP START", "SAMPLE TUNE", "PLAY LEVEL", "ONE SHOT", "REVERSE", "DECLICK", "DELETE SAMPLE"]
              and [w[1][1] for w in walk] == ["0", "3999", "0", "0", "+0dB", "OFF", "OFF", "OFF", "501:FIRST"] and wrapped == (0, "SELECT SAMPLE"), f"{walk}, wrap {wrapped}"),
        entry("edit_menu_start_live", moved == "10" and u["start"] == 20 and live == u["base"] + 20 and loop == "10",
              f"START {moved}, record {u['start']}, voice start {live:#x} (base {u['base']:#x}), LOOP START {loop}"),
        entry("edit_menu_tune", tune_up == "5" and tune_floor == "-63", f"{tune_up}, {tune_floor}"),
        entry("edit_menu_one_shot", one_shot == (("ONE SHOT", "ON"), 1, True, 1, True, True), one_shot),
        entry("edit_menu_reverse", reverse == ("ON", 1) and rev == mono(loud[::-1]), f"{reverse}, {'reversed' if rev == mono(loud[::-1]) else rev and rev[:16].hex()}"),
        entry("edit_menu_exit_stores", back == (mc.LEVEL_DU, ("SAMPLE EDIT", "", mc.PRESS)) and stored == (20, -63, 1) and not dev.m.asserts,
              f"{back}, file start {stored[0]}, tune {stored[1]}, reverse {stored[2]}"),
    ]
    again = boot_image(payload, flash, bytearray(img))
    a = user(again, 1)
    out.append(entry("edit_menu_after_restart", a["start"] == 20 and again.chain(record(again, spec.OSC_COUNT)["wave"])["smpr"][0] == a["base"] + 20,
                     f"record {a}"))
    bare = Dev(payload, machine=boot_image(payload, flash, card_image({})).m)
    mc.goto_du(bare, page)
    mc.press(bare, "menu", wait=0.6)
    none = (mc.state(bare, mc.S_LEVEL), mc.texts_of(bare)[:2])
    out.append(entry("edit_menu_no_sample", none == (mc.LEVEL_DU, ("SAMPLE EDIT", "no user sample")) and not bare.m.asserts, none))
    return out


# ---- DELETE SAMPLE (us_delete at spec.CODE2 + 40, the page DELETE SAMPLE of SAMPLE EDIT)
US_DELETE = spec.CODE2 + 40
DEL_PATH = SAMPLE_PATH + "e2sSample.del"
DEL_WAVS = [wav(SINE, 48000, 1, ("FIRST", 0, 0, 7998, 0)), wav(SINE[:1500], 32000, 1, ("SECOND", 0, 0, 2998, 0)),
            wav(SINE[:2600], 44100, 1, ("THIRD", 0, 0, 5198, 0))]
DEL_NAMES = ["FIRST", "SECOND", "THIRD"]
LEVEL_UE = 10                    # the BLECH menu's level of SAMPLE EDIT's pages (script_menu.s M_LEVEL_UE)


def without(wavs, gone):
    """The sample file of `wavs` in SLOTS with the one at index `gone` taken out and the file packed: the others keep their slots."""
    out = bytearray(4096)
    out[:16] = b"e2s sample all\x1a\0"
    for i, (w, slot) in enumerate(zip(wavs, SLOTS)):
        if i != gone:
            struct.pack_into("<I", out, 16 + 4 * slot, len(out))
            out += w
    return bytes(out)


def marked(data, slot):
    """A sample file with `slot` marked deleted: its offset in the head 0, every byte else as it was."""
    out = bytearray(data)
    struct.pack_into("<I", out, 16 + 4 * slot, 0)
    return bytes(out)


def places(p, k):
    """(slot, DSP start, file offset of the entry, of its korg chunk) of [User] k's record."""
    at = ut_at(p, k)
    return (p.u16(at + spec.U_SLOT), p.u32(at + spec.U_BASE), p.u32(at + spec.U_ENTRY), p.u32(at + spec.U_ESLI))


def user_pcm(p, k):
    """The values of [User] k in the DSP, by its record, or None."""
    rec = record(p, spec.OSC_COUNT + k - 1)
    if rec["group"] != spec.USER_GROUP:
        return None
    smpr = p.chain(rec["wave"])["smpr"]
    return p.dsp_bytes(smpr[0], smpr[2] + 2)


def loaded_as(p, names):
    """True when the start loaded exactly `names` as [User] 1.. ("" an empty number) with their values."""
    if state(p)["loaded"] != sum(1 for n in names if n) or p.m.asserts:
        return False
    by_name = dict(zip(DEL_NAMES, (mono(SINE), mono(SINE[:1500]), mono(SINE[:2600]))))
    return all(record(p, spec.OSC_COUNT + i)["name"] == n and user_pcm(p, i + 1) == by_name[n] if n else is_empty(record(p, spec.OSC_COUNT + i))
               for i, n in enumerate(names))


def case_delete(payload, flash):
    """DELETE SAMPLE of the first, the middle and the last of three: only the slot's offset in the head becomes 0, every other byte
    of the file stays (the entry is dead room until the app writes the file again), no swap file; its number is empty at
    once, the others keep their numbers and their places in the file and the DSP; a new start loads the other two as the same numbers
    with their values. A number without a sample and a head that points elsewhere change nothing."""
    out = []
    old = sample_file(DEL_WAVS)
    for gone in (0, 1, 2):
        img = card_image({SAMPLE_PATH + "e2sSample.all": old})
        p = boot_image(payload, flash, img, dsp=True)
        keep = [n if i != gone else "" for i, n in enumerate(DEL_NAMES)]
        others = [k for k in (1, 2, 3) if k != gone + 1]
        before = [places(p, k) for k in (1, 2, 3)]
        result = p.call(US_DELETE, gone + 1, limit_s=60.0)
        data = card_file(img, SAMPLE_PATH + "e2sSample.all")
        swap = card_file(img, DEL_PATH)
        vol = fat32.Volume(img)
        problems = vol.check()
        live = ([record(p, spec.OSC_COUNT + i)["name"] for i in range(3)], state(p)["loaded"], state(p)["last"])
        after = [places(p, k) for k in others]
        want_after = [before[k - 1] for k in others]
        out.append(entry(f"delete_{gone + 1}_file", result == spec.E_OK and data == marked(old, SLOTS[gone]) and swap is None
                         and not problems,
                         f"result {result}, file {len(old)} -> {data and len(data)}, "
                         f"{'marked' if data == marked(old, SLOTS[gone]) else 'differs'}, swap {swap and len(swap)}, card {problems or 'consistent'}"))
        out.append(entry(f"delete_{gone + 1}_list", live == (keep, 2, spec.OSC_LAST + others[-1]) and after == want_after
                         and is_empty(record(p, spec.OSC_COUNT + gone)),
                         f"{live}, records (slot, DSP, entry, esli) {after}, want {want_after}"))
        again = boot_image(payload, flash, bytearray(img), dsp=True)
        played = (again.select_osc(spec.OSC_COUNT + 1), again.press_pad()["call"])[1]
        start = again.chain(record(again, spec.OSC_LAST + others[1])["wave"])["smpr"][0]
        out.append(entry(f"delete_{gone + 1}_restart", loaded_as(again, keep) and played is not None and played["start"] == start,
                         f"{state(again)}, names {[record(again, spec.OSC_COUNT + i)['name'] for i in range(3)]}, voice {played}"))
    img = card_image({SAMPLE_PATH + "e2sSample.all": old})
    p = boot_image(payload, flash, img)
    refused = {"k_0": p.call(US_DELETE, 0), "k_4": p.call(US_DELETE, 4), "k_500": p.call(US_DELETE, spec.TAKE_K)}
    out.append(entry("delete_refused", refused == {"k_0": spec.E_K, "k_4": spec.E_K, "k_500": spec.E_K}
                     and card_file(img, SAMPLE_PATH + "e2sSample.all") == old and card_file(img, DEL_PATH) is None
                     and state(p)["loaded"] == 3, f"{refused}, {state(p)}"))
    # one after the other until none is left: each a single write of the head, the file keeps its length
    img = card_image({SAMPLE_PATH + "e2sSample.all": old})
    p = boot_image(payload, flash, img)
    results = [p.call(US_DELETE, k, limit_s=30.0) for k in (2, 1, 3)]
    data = card_file(img, SAMPLE_PATH + "e2sSample.all")
    again = boot_image(payload, flash, bytearray(img))
    out.append(entry("delete_all", results == [spec.E_OK] * 3 and state(p)["loaded"] == 0 and data[4096:] == old[4096:]
                     and data[16:4096] == bytes(4080) and state(again)["loaded"] == 0 and not again.m.asserts,
                     f"results {results}, {state(p)}, file {len(data)} bytes, after a start {state(again)}"))
    img = card_image({SAMPLE_PATH + "e2sSample.all": old})
    p = boot_image(payload, flash, img)
    p.uc.mem_write(spec.UT + spec.U_ENTRY, struct.pack("<I", 4098))     # the list says another place than the head
    gone_file = p.call(US_DELETE, 1, limit_s=30.0)
    out.append(entry("delete_head_differs", gone_file == spec.E_FILE and card_file(img, SAMPLE_PATH + "e2sSample.all") == old
                     and state(p)["loaded"] == 3, f"result {gone_file}, {state(p)}"))
    return out


class CutMedium(MemoryMedium):
    """A card that loses power after `after` sector writes: every later write is dropped, as a cut leaves the card."""

    def __init__(self, data, after):
        super().__init__(data)
        self.after = after
        self.writes = 0

    def write(self, lba, block):
        self.writes += 1
        if self.writes <= self.after:
            super().write(lba, block)


def case_delete_cut(payload, flash):
    """Power cut while DELETE SAMPLE runs, after each of its sector writes: the next start loads either all three samples or the two
    that stay, each with its values, and the file is then the old one or the marked one byte for byte."""
    if flash is None:
        flash = sp.blank_synth_flash(machine, sp.build_bank(sp.synthetic_waves()))
    old = sample_file(DEL_WAVS)
    new = marked(old, SLOTS[1])
    base = card_image({SAMPLE_PATH + "e2sSample.all": old})

    def run(after):
        img = bytearray(base)
        medium = CutMedium(img, 10 ** 9)
        p = sp.Probe(payload, flash, card=SDCard(medium))
        p.run_to(4.0)
        medium.writes, medium.after = 0, after
        result = p.call(US_DELETE, 2, limit_s=60.0)
        late = None
        if result == spec.E_CARD and state(p)["loaded"] == 2:     # the copy back failed: no more writes on the file until the start
            late = (state(p)["status"], p.call(US_STORE, 1), import_wav(p, "e2sSample.all", 3))
        return img, medium.writes, result, late

    _, total, _, _ = run(10 ** 9)
    out, seen, locked = [], [], []
    for after in range(total + 1):
        img, _, result, late = run(after)
        cut_swap = card_file(img, DEL_PATH)
        restart = bytearray(img)
        again = boot_image(payload, flash, restart, dsp=True)
        data = card_file(restart, SAMPLE_PATH + "e2sSample.all")
        names = [record(again, spec.OSC_COUNT + i)["name"] for i in range(3)]
        if names == DEL_NAMES:
            ok, which = loaded_as(again, DEL_NAMES) and data == old, "old"
        else:
            ok, which = loaded_as(again, ["FIRST", "", "THIRD"]) and data == new, "new"
        seen.append(which)
        if late is not None:
            ok = ok and late == (spec.ST_NOTALL, spec.E_FILE, spec.E_FILE)
            locked.append(after)
        out.append(entry(f"delete_cut_{after}_of_{total}", ok and not again.m.asserts,
                         f"result {result}, after it (status, store, import) {late}, swap after the cut {cut_swap and len(cut_swap)}, "
                         f"start loaded {which}: {names}"))
    out.append(entry("delete_cut_both_sides", "old" in seen and "new" in seen and not locked, f"{seen}, locked after {locked}"))
    return out


def case_delete_recover(payload, flash):
    """A swap file with its mark at power-on (a cut while the old file was being made anew): the start copies it over the half
    file, loads it and empties the swap file. A swap file without the mark is left alone and the file loads as it is."""
    old = sample_file(DEL_WAVS)
    new = without(DEL_WAVS, 0)
    img = card_image({SAMPLE_PATH + "e2sSample.all": old[:5000], DEL_PATH: new})
    p = boot_image(payload, flash, img, dsp=True)
    out = [entry("delete_recover_marked", loaded_as(p, ["", "SECOND", "THIRD"]) and card_file(img, SAMPLE_PATH + "e2sSample.all") == new
                 and card_file(img, DEL_PATH) == b"", f"{state(p)}, file {len(card_file(img, SAMPLE_PATH + 'e2sSample.all'))}")]
    unmarked = b"\0" * 16 + new[16:]
    img = card_image({SAMPLE_PATH + "e2sSample.all": old, DEL_PATH: unmarked})
    p = boot_image(payload, flash, img, dsp=True)
    out.append(entry("delete_recover_unmarked", loaded_as(p, DEL_NAMES) and card_file(img, SAMPLE_PATH + "e2sSample.all") == old
                     and card_file(img, DEL_PATH) == unmarked, state(p)))
    return out


def case_delete_pattern(payload, flash):
    """Patterns written with part 1 on [User] 1 and on [User] 2, started again after DELETE SAMPLE took [User] 1 out of the file: the
    one on [User] 2 plays its sample, the one on [User] 1 is silent, with and without another sample. Nothing breaks."""
    out = []
    files = sample_file(DEL_WAVS[:2])
    on_1, on_2 = (saved_with_user_osc(payload, flash, files, k) for k in (1, 2))
    out.append(entry("delete_pattern_stored", (on_1[1], on_2[1]) == (spec.OSC_COUNT, spec.OSC_COUNT + 1), f"part 1 on {on_1[1]} and {on_2[1]} before WRITE"))
    for label, saved, data, k, name in (("keeps_sample", on_2[0], without(DEL_WAVS[:2], 0), 2, "SECOND"),
                                        ("silent", on_1[0], without(DEL_WAVS[:2], 0), 1, ""), ("none_left", on_1[0], without(DEL_WAVS[:1], 0), 1, "")):
        p, osc, played, now, _ = restarted(payload, saved, data)
        start = p.chain(record(p, osc)["wave"])["smpr"][0] if name else None
        out.append(entry(f"delete_pattern_{label}", osc == spec.OSC_LAST + k and now == name and not p.m.asserts
                         and (played is None if start is None else played is not None and played["start"] == start),
                         f"part 1 on {osc} ({now}), voice {played}"))
    return out


def case_delete_menu(payload, flash):
    """SAMPLE EDIT's tenth page DELETE SAMPLE shows the sample SELECT SAMPLE picked; ENTER asks "Are You Sure ?" (Korg's text), EXIT
    or the dial takes the question back and the file stays; ENTER on the question deletes it ("deleted"), so does WRITE (the last
    one below). The page then shows the next sample. Deleting the last one goes back to DATA UTILITY with "deleted"."""
    if not mc.has_menu(payload):
        return []
    mc.for_build(payload)
    mc.INIT_PAGE = payload[mc.INIT_CODE - IMAGE:mc.INIT_CODE - IMAGE + 4] != b"\xff" * 4
    old = sample_file(DEL_WAVS[:2])
    img = card_image({SAMPLE_PATH + "e2sSample.all": old})
    p = boot_image(payload, flash, img)
    dev = Dev(payload, machine=p.m)
    mc.goto_du(dev, mc.du_pages().index("SAMPLE EDIT"))
    mc.press(dev, "menu", wait=0.6)
    mc.press(dev, "edit_prev", wait=0.4)
    page = (mc.counter(dev), mc.texts_of(dev)[:2])
    mc.press(dev, "menu", wait=0.4)
    asked = mc.texts_of(dev)[:2]
    mc.press(dev, "exit", wait=0.6)
    taken_back = (mc.state(dev, mc.S_LEVEL), mc.texts_of(dev)[:2], card_file(img, SAMPLE_PATH + "e2sSample.all") == old)
    mc.press(dev, "write", wait=0.4)
    dev.turn(1)
    dial = (mc.texts_of(dev)[:2], card_file(img, SAMPLE_PATH + "e2sSample.all") == old)
    mc.press(dev, "menu", wait=0.4)
    mc.press(dev, "menu", wait=3.0)
    done = (mc.texts_of(dev)[:2], state(p)["loaded"], card_file(img, SAMPLE_PATH + "e2sSample.all") == marked(old, SLOTS[0]))
    mc.press(dev, "edit_next", wait=0.4)
    select = mc.texts_of(dev)[:2]
    mc.press(dev, "edit_prev", wait=0.4)
    mc.press(dev, "write", wait=0.4)
    mc.press(dev, "write", wait=3.0)
    last = (mc.state(dev, mc.S_LEVEL), mc.texts_of(dev)[:2], state(p)["loaded"], card_file(img, SAMPLE_PATH + "e2sSample.all")[16:4096] == bytes(4080))
    return [
        entry("delete_menu_page", page == ((9, 10), ("DELETE SAMPLE", "501:FIRST")), page),
        entry("delete_menu_asks", asked == ("DELETE SAMPLE", "Are You Sure ?"), asked),
        entry("delete_menu_exit_keeps", taken_back == (LEVEL_UE, ("DELETE SAMPLE", "501:FIRST"), True), taken_back),
        entry("delete_menu_dial_takes_back", dial == (("DELETE SAMPLE", "501:FIRST"), True), dial),
        entry("delete_menu_enter_deletes", done == (("DELETE SAMPLE", "deleted"), 1, True) and select == ("SELECT SAMPLE", "502:SECOND"),
              f"{done}, then {select}"),
        entry("delete_menu_write_deletes", last == (mc.LEVEL_DU, ("SAMPLE EDIT", "deleted"), 0, True) and not dev.m.asserts, last),
    ]


US_PREVIEW = spec.CODE2 + 48
US_REC_WRITE = spec.CODE2 + 0x24


def case_voice_max(payload, flash):
    """A WAV longer than a voice of the blue plays (more than VOICE_MAX bytes as 16-bit mono, 10.88 s at 48 kHz) is refused by
    IMPORT SAMPLE with E_ROOM ("memory full") and leaves the file and the list as they were, mono and 24-bit stereo alike; one of
    exactly VOICE_MAX bytes imports and plays."""
    first = wav(SINE, 48000, 1, ("FIRST", 0, 0, 7998, 0))
    frames = spec.VOICE_MAX // 2
    long_mono, _ = wav_raw(1, 48000, 16, frames + 1)
    long_stereo, _ = wav_raw(2, 44100, 24, frames + 1)
    fits, fits_want = wav_raw(1, 48000, 16, frames)
    img = card_image({SAMPLE_PATH + "e2sSample.all": sample_file([first]), SAMPLE_PATH + "LongM.wav": long_mono,
                      SAMPLE_PATH + "LongS.wav": long_stereo, SAMPLE_PATH + "Fits.wav": fits})
    p = boot_image(payload, flash, img)
    old = card_file(img, SAMPLE_PATH + "e2sSample.all")
    refused = {"mono": import_wav(p, "LongM.wav", 2), "stereo_24": import_wav(p, "LongS.wav", 2)}
    unchanged = card_file(img, SAMPLE_PATH + "e2sSample.all") == old and state(p)["loaded"] == 1
    result = import_wav(p, "Fits.wav", 2)
    e = entry_of(card_file(img, SAMPLE_PATH + "e2sSample.all"), 501)
    return [entry("voice_max_refused", refused == {"mono": spec.E_ROOM, "stereo_24": spec.E_ROOM} and unchanged and not p.m.asserts,
                  f"{refused}, file and list unchanged {unchanged}"),
            entry("voice_max_fits", result == spec.E_OK and state(p)["loaded"] == 2 and e is not None and e["pcm"] == fits_want,
                  f"{spec.VOICE_MAX} bytes: {result}, {state(p)}, entry {e is not None and len(e['pcm'])}")]


def case_full_room(payload, flash):
    """A file with more than the samples' DSP memory holds: what fits is there after the start, up to the window's end and as in the
    file, one too large for the rest is left out and the small one behind it still loads. One longer than a voice plays is stored
    whole and its voice ends at VOICE_MAX."""
    frames = [spec.VOICE_MAX // 2 + 4800] + [500000 - 50 * i for i in range(9)] + [2000]
    want = [random.Random(i).randbytes(2 * n) for i, n in enumerate(frames)]
    p = boot(payload, flash, sample_file([wav(memoryview(pcm).cast("h"), 48000) for pcm in want], range(500, 511)), seconds=40.0)
    s, first = state(p), spec.USER_PCM
    wrong = []
    for i, pcm in enumerate(want):
        rec = record(p, spec.OSC_COUNT + i)
        if i == 9:
            wrong += [] if is_empty(rec) else ["10 is there"]
            continue
        start = p.chain(rec["wave"])["smpr"][0]
        if start != first or first + len(pcm) > spec.PCM_END or p.dsp_bytes(start, len(pcm)) != pcm:
            wrong.append(f"{i + 1} at {start:#x}, want {first:#x}")
        first = first + len(pcm) + 64 + 31 & ~31
    loop, end = p.chain(record(p, spec.OSC_COUNT)["wave"])["smpr"][1:3]
    return [entry("full_room", s["status"] == spec.ST_OK and s["loaded"] == 10 and s["rejected"] == 1 and not wrong and not p.m.asserts,
                  f"{s}, {sum(map(len, want)) - len(want[9])} bytes from {spec.USER_PCM:#x} to {first:#x} of {spec.PCM_END:#x}, wrong {wrong}"),
            entry("full_room_long_sample", end == spec.VOICE_MAX and loop < end, f"{len(want[0])} bytes: loop {loop}, end {end}")]


def kept(p):
    """True while a take or a previewed WAV is kept."""
    return p.u32(spec.RT + spec.RT_TAKEK) == spec.TAKE_K


def preview(p, name):
    p.uc.mem_write(SCRATCH, (sample_dir(p) + name).encode() + b"\0")
    return p.call(US_PREVIEW, SCRATCH, limit_s=30.0)


def case_preview(payload, flash):
    """us_preview, what the pads of IMPORT SAMPLE's browser load: a 24-bit stereo WAV goes into the DSP behind the samples as
    16-bit mono (stereo averaged) for the oscillator TAKE_K, no [User] number has it and the card is not written. Throwing it
    away (us_rec_write 0) gives the room and the table records back: 80 previews in a row never run out. A WAV longer
    than a voice plays, a missing file and a second preview while one is kept are refused."""
    first = wav(SINE, 48000, 1, ("FIRST", 0, 0, 7998, 0))
    src, want = wav_raw(2, 32000, 24, 1500)
    long_, _ = wav_raw(1, 48000, 16, spec.VOICE_MAX // 2 + 1)
    img = card_image({SAMPLE_PATH + "e2sSample.all": sample_file([first]), SAMPLE_PATH + "S.wav": src,
                      SAMPLE_PATH + "Long.wav": long_})
    p = boot_image(payload, flash, img, dsp=True)
    old, before, tables = card_file(img, SAMPLE_PATH + "e2sSample.all"), state(p), counts(p)
    result = preview(p, "S.wav")
    during, is_kept, second = state(p), kept(p), preview(p, "S.wav")
    pcm = user_pcm(p, spec.TAKE_K)
    start = p.chain(record(p, spec.OSC_LAST + spec.TAKE_K)["wave"])["smpr"][0]
    dropped = p.call(US_REC_WRITE, 0)
    out = [
        entry("preview_loads", result == spec.E_OK and is_kept and during["loaded"] == 1 and during["last"] == before["last"]
              and start == before["next"] and pcm == want and second == spec.E_OFF
              and card_file(img, SAMPLE_PATH + "e2sSample.all") == old and not p.m.asserts,
              f"result {result}, {during}, kept {is_kept}, values {'equal' if pcm == want else 'differ'}, second {second}"),
        entry("preview_dropped", dropped == spec.E_OK and not kept(p) and is_empty(record(p, spec.OSC_LAST + spec.TAKE_K)) and state(p) == before and counts(p) == tables,
              f"{state(p)} (before {before}), tables {counts(p)} (before {tables})"),
    ]
    runs = []
    for _ in range(80):
        runs.append((preview(p, "S.wav"), p.call(US_REC_WRITE, 0)))
    out.append(entry("preview_repeats", runs == [(spec.E_OK, spec.E_OK)] * 80 and state(p) == before and counts(p) == tables,
                     f"{sorted(set(runs))}, {state(p)}, tables {counts(p)}"))
    refused = {"long": preview(p, "Long.wav"), "missing": preview(p, "NONE.wav")}
    out.append(entry("preview_refused", refused == {"long": spec.E_ROOM, "missing": spec.E_SRC} and state(p) == before
                     and p.u32(spec.RT + spec.RT_TAKEK) == 0, f"{refused}, {state(p)}"))
    return out


def case_preview_menu(payload, flash):
    """The pads in IMPORT SAMPLE's browser: on a WAV the first press loads it (nothing plays yet), then every pad plays it through
    its part; the cursor on another row throws it away and the parts play their own oscillators again. A WAV longer than a voice
    plays says "memory full" under the rows and the pads stay silent; the text goes with the cursor. ENTER on the WAV then asks for
    the first free number, and the import goes there. Outside the browser the pads play the parts as
    before (the stock parts play oscillators, so neither press reaches the wave call)."""
    if not mc.has_menu(payload):
        return []
    mc.for_build(payload)
    mc.INIT_PAGE = payload[mc.INIT_CODE - IMAGE:mc.INIT_CODE - IMAGE + 4] != b"\xff" * 4
    if not mc.US_PAGE:
        return [entry("preview_menu_page", False, "no IMPORT SAMPLE page in a copy with the user samples")]
    first = wav(SINE, 48000, 1, ("FIRST", 0, 0, 7998, 0))
    src, want = wav_raw(1, 44100, 16, 1200)
    long_, _ = wav_raw(1, 48000, 16, spec.VOICE_MAX // 2 + 1)
    img = card_image({SAMPLE_PATH + "e2sSample.all": sample_file([first]), SAMPLE_PATH + "Kick.wav": src,
                      SAMPLE_PATH + "Long.wav": long_})
    p = boot_image(payload, flash, img, dsp=True)
    dev = Dev(payload, machine=p.m)
    own = p.press_pad(3)["call"]
    mc.goto_du(dev, mc.du_pages().index("IMPORT SAMPLE"))
    mc.press(dev, "menu", wait=0.6)
    browse(dev, "KORG", "blechtribe", "Sample")
    on_kick = turn_to(dev, "Kick.wav")
    first_press = (p.press_pad(3)["call"], kept(p))
    heard = [p.press_pad(i)["call"] for i in (3, 9)]
    pcm, base = user_pcm(p, spec.TAKE_K), p.chain(record(p, spec.OSC_LAST + spec.TAKE_K)["wave"])["smpr"][0]
    dev.turn(1, wait=0.4)
    moved = (mc.texts_of(dev)[1], kept(p))
    long_press = (p.press_pad(3)["call"], kept(p), mc.texts_of(dev)[1])
    dev.turn(-1, wait=0.4)
    back = (mc.texts_of(dev)[1], kept(p))
    p.press_pad(0)
    loaded_again = kept(p)
    mc.press(dev, "menu", wait=0.6)
    number = (mc.texts_of(dev), kept(p))
    mc.press(dev, "menu", wait=3.0)
    done = (mc.texts_of(dev)[:2], state(p)["loaded"], record(p, spec.OSC_COUNT + 1)["name"])
    e = entry_of(card_file(img, SAMPLE_PATH + "e2sSample.all"), 501)
    mc.press(dev, "exit", wait=0.6)
    mc.press(dev, "exit", wait=0.6)
    outside = p.press_pad(3)["call"]
    return [
        entry("preview_menu_load", on_kick and first_press == (None, True) and pcm == want
              and all(h is not None and h["start"] == base for h in heard) and not dev.m.asserts,
              f"first press {first_press}, pads 4 and 10 {heard}, preview at {base:#x}, values {'equal' if pcm == want else 'differ'}"),
        entry("preview_menu_cursor_drops", moved == ("Long.wav", False), moved),
        entry("preview_menu_too_long", long_press == (None, False, "memory full") and back == ("Kick.wav", False), f"{long_press}, back {back}"),
        entry("preview_menu_number", loaded_again and number == (("IMPORT SAMPLE", "502:(new)", ""), False)
              and done == (("IMPORT SAMPLE", "imported"), 2, "Kick") and e is not None and e["pcm"] == want,
              f"preview again {loaded_again}, ENTER {number}, import {done}"),
        entry("preview_menu_outside", (own and own["start"]) == (outside and outside["start"]) and not dev.m.asserts,
              f"pad 4 before {own}, after leaving {outside}"),
    ]


def part_osc(p):
    return p.u16(p.u32(PATTERN_PTR) + PART_OSC)


def names_at(p, numbers):
    return [record(p, spec.OSC_LAST + k)["name"] for k in numbers]


def case_fixed(payload, flash):
    """[User] n is the sample of slot 500 + n: a file with 501, 503 and 510 (and one in slot 11, which has no number) loads as [User] 1, 3
    and 10, the numbers between stay empty. DELETE SAMPLE of [User] 1 leaves 3 and 10 as they are, a new start too, and the menu's
    dial goes from sample to sample."""
    slots = (10, 500, 502, 509)
    old = sample_file([wav(SINE[:500], 48000, 1, ("LOW", 0, 0, 998, 0))] + DEL_WAVS, slots)
    img = card_image({SAMPLE_PATH + "e2sSample.all": old})
    p = boot_image(payload, flash, img, dsp=True)
    numbers = range(1, 12)
    want = ["FIRST", "", "SECOND"] + [""] * 6 + ["THIRD", ""]
    s = state(p)
    pcm = [user_pcm(p, k) for k in (1, 3, 10)] == [mono(SINE), mono(SINE[:1500]), mono(SINE[:2600])]
    out = [entry("fixed_load", names_at(p, numbers) == want and pcm and s["loaded"] == 3 and s["rejected"] == 0 and s["last"] == spec.OSC_LAST + 10
                 and not p.m.asserts, f"{names_at(p, numbers)}, values {'equal' if pcm else 'differ'}, {s}")]
    steps = {(k, d): p.call(US_STEP, k, d & 0xFFFFFFFF) for k, d in ((1, 1), (1, 2), (1, 9), (10, -1), (10, -9), (2, 0), (11, 0), (0, 0))}
    out.append(entry("fixed_menu_step", steps == {(1, 1): 3, (1, 2): 10, (1, 9): 10, (10, -1): 3, (10, -9): 1, (2, 0): 3, (11, 0): 10, (0, 0): 1}, steps))
    before = [places(p, k) for k in (3, 10)]
    result = p.call(US_DELETE, 1, limit_s=30.0)
    want[0] = ""
    out.append(entry("fixed_delete", result == spec.E_OK and names_at(p, numbers) == want and [places(p, k) for k in (3, 10)] == before
                     and p.call(US_FIRST) == 1 and not p.m.asserts, f"result {result}, {names_at(p, numbers)}, {before}"))
    again = boot_image(payload, flash, bytearray(img), dsp=True)
    again.select_osc(spec.OSC_COUNT)            # one step past [Audio In]
    played, on = again.press_pad()["call"], part_osc(again)
    start = again.chain(record(again, spec.OSC_LAST + 3)["wave"])["smpr"][0]
    out.append(entry("fixed_delete_restart", names_at(again, numbers) == want and on == spec.OSC_LAST + 3 and played is not None
                     and played["start"] == start, f"{names_at(again, numbers)}, the knob on {on}, voice {played}"))
    return out


def case_fixed_import(payload, flash):
    """IMPORT SAMPLE to [User] 20 with no other sample: slot 520 of the file, the list has only it, a new start plays it as [User] 20."""
    src, want = wav_raw(1, 48000, 16, 900)
    img = card_image({SAMPLE_PATH + "Kick.wav": src})
    p = boot_image(payload, flash, img)
    p.uc.mem_write(SCRATCH, b"/KORG/blechtribe/Sample/Kick.wav\0")
    result = p.call(US_IMPORT, SCRATCH, 20, limit_s=30.0)
    e = entry_of(card_file(img, SAMPLE_PATH + "e2sSample.all"), 519)
    out = [entry("fixed_import", result == spec.E_OK and state(p)["loaded"] == 1 and state(p)["last"] == spec.OSC_LAST + 20
                 and names_at(p, (1, 19, 20, 21)) == ["", "", "Kick", ""] and e is not None and e["pcm"] == want, f"{result}, {state(p)}")]
    again = boot_image(payload, flash, bytearray(img))
    again.select_osc(spec.OSC_COUNT)
    played, on = again.press_pad()["call"], part_osc(again)
    start = again.chain(record(again, spec.OSC_LAST + 20)["wave"])["smpr"][0]
    out.append(entry("fixed_import_restart", names_at(again, (1, 20)) == ["", "Kick"] and on == spec.OSC_LAST + 20 and played is not None
                     and played["start"] == start and again.dsp_bytes(start, len(want)) == want and not again.m.asserts, f"the knob on {on}, voice {played}"))
    return out


PAGE = 0xC056B664                # -> the parameter page, +0x324 the text "503 FIRST"
OSC_LIST = 0xC0348554            # -> the object whose +0x358 the firmware's knob reads: not 0, a step goes to the next or previous group


def case_knob(payload, flash):
    """The OSC knob with samples as [User] 3 and 10 only: from [Audio In] on to 3, 10 and round to the first oscillator, and back; a turn of
    more steps counts the samples, not the empty numbers. The page shows a sample's slot, 503 and 510, and Korg's oscillators their own
    number. By groups: into [User] at 3, on to the first group, back to 3 and to [Audio In]."""
    p = boot(payload, flash, sample_file(DEL_WAVS[:2], (502, 509)))
    third, tenth, audio_in = spec.OSC_LAST + 3, spec.OSC_LAST + 10, spec.OSC_LAST

    def turn(*steps):
        got = []
        for d in steps:
            p.encoder_osc(d)
            p.run(0.3)
            got.append(part_osc(p))
        return got
    p.select_osc(audio_in)
    pages = []
    one = []
    for d in (1, 1, 1, -1, -1, -1):
        one += turn(d)
        pages.append(bytes(p.uc.mem_read(p.u32(p.u32(PAGE) + 0x324), 32)).split(b"\0")[0].decode())
    many = turn(2, 1, -3, 3, -1)
    turn(-1, -1)
    by_group = p.u32(OSC_LIST) + 0x358
    p.uc.mem_write(by_group, struct.pack("<I", 1))
    on, back = turn(1, 1), turn(-1, -1)
    return [entry("knob_steps", one == [third, tenth, 0, tenth, third, audio_in] and not p.m.asserts, one),
            entry("knob_page_number", pages[:2] == ["503 FIRST", "510 SECOND"] and pages[3:5] == ["510 SECOND", "503 FIRST"]
                  and pages[2].startswith("001 ") and pages[5].startswith("409 "), pages),
            entry("knob_many_steps", many == [tenth, 0, audio_in, 0, tenth] and not p.m.asserts, many),
            entry("knob_groups", on == [third, 0] and back[0] == third and record(p, back[1])["group"] == record(p, audio_in)["group"] and not p.m.asserts,
                  f"on {on}, back {back}")]


def case_limit(payload, flash):
    """66 samples in the slots 501 to 566: the first 64 load as their numbers, the other two are left out, named in the error window and
    stay taken, so the first number IMPORT SAMPLE offers is 67. With the first one deleted a new start loads the 65th as its number."""
    n = spec.USER_MAX + 2
    wavs = [wav(SINE[:64], 48000, 1, (f"S{i + 1}", 0, 0, 126, 0)) for i in range(n)]
    slots = range(500, 500 + n)
    p, seen = window_boot(payload, flash, sample_file(wavs, slots))
    s = state(p)
    names = names_at(p, range(1, n + 1))
    want = [f"S{i + 1}" for i in range(spec.USER_MAX)]
    out = [entry("limit_loads_64", s["loaded"] == 64 and s["rejected"] == 2 and s["last"] == spec.OSC_LAST + 64 and names == want + ["", ""]
                 and p.call(US_FIRST) == 67 and seen.get("window_title") == "Sample 565" and not p.m.asserts,
                 f"{s}, names from 63 {names[62:]}, first free {p.call(US_FIRST)}, window {seen}")]
    p = boot(payload, flash, marked(sample_file(wavs, slots), 500))
    names = names_at(p, range(1, n + 1))
    out.append(entry("limit_numbers_stay", names == [""] + want[1:] + ["S65", ""] and state(p)["last"] == spec.OSC_LAST + 65, f"{state(p)}, {names[62:]}"))
    return out


GROUPS = (case_load, case_play, case_reject, case_off, case_menu, case_pattern, case_import, case_import_new_file, case_edit,
          case_import_menu, case_edit_menu, case_import_folders, case_declick, case_error_window, case_delete, case_delete_cut,
          case_delete_recover, case_delete_menu, case_delete_pattern, case_voice_max, case_preview, case_preview_menu,
          case_fixed, case_fixed_import, case_knob, case_limit, case_full_room)


def group_entries(payload, flash, i):
    """check.py entries of case group i; each boots its own devices, so they can run side by side."""
    try:
        return GROUPS[i](payload, flash)
    except Exception as e:   # a case that breaks is a red entry, not a lost run
        return [entry(GROUPS[i].__name__, False, f"{type(e).__name__}: {e}")]


def cases_task(i):
    """group_entries in a worker (parallel.py)."""
    return group_entries(parallel.shared["payload"], parallel.shared["flash"], i)


def cases(payload, flash=None):
    return [e for i in range(len(GROUPS)) for e in group_entries(payload, flash, i)]


def main():
    lifetime.load_gate()
    lifetime.exit_with_parent()
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("what", choices=("cases",))
    p.add_argument("--patched", required=True, type=Path)
    p.add_argument("--flash", nargs="*", default=[], type=Path)
    p.add_argument("--only", type=int, help="run one group")
    a = p.parse_args()
    payload = a.patched.read_bytes()[0x100:]
    flash = load_flash(a.flash) if a.flash else None
    entries = group_entries(payload, flash, a.only) if a.only is not None else cases(payload, flash)
    print(json.dumps(entries, indent=1))
    return 0 if all(e["ok"] for e in entries) else 1


if __name__ == "__main__":
    sys.exit(main())
