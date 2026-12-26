# SPDX-License-Identifier: GPL-2.0-only
"""Emulator cases of the TRANSFER box (tools/patch/script_transfer.s, command 0x77 of tools/patch/blech_sysex.py): while a computer
writes a file onto the card over USB, a box over the whole display shows "TRANSFER:", the file's name, a bar and the percent. The whole
display is compared with a picture drawn here from the same rules and the firmware's font. A read shows the same box with "READING:",
but only when the computer announced it, and the pattern plays on.

    tools/emu/.venv/bin/python tools/emu/transfer_cases.py --vsb PATCHED.VSB [--only N] [--png DIR]
    tools/emu/.venv/bin/python tools/emu/transfer_cases.py --vsb PATCHED.VSB --speed      # device ms a 32 KiB block over USB, stopped and playing
    tools/emu/.venv/bin/python tools/emu/transfer_cases.py --vsb PATCHED.VSB --read-speed # the same for reads, with and without the box, and how far apart the sequencer's ticks and notes come
"""

import argparse
import contextlib
import json
import struct
import sys
import zlib
from pathlib import Path

ROOT = Path(getattr(sys, "_MEIPASS", "") or Path(__file__).resolve().parents[2])
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools" / "patch"))
sys.path.insert(0, str(ROOT / "tools" / "device"))
sys.path.insert(0, str(Path(__file__).parent))

import blech_sysex as spec  # noqa: E402
import card_files as cf  # noqa: E402
import cardstore  # noqa: E402
import fat32  # noqa: E402
import lifetime  # noqa: E402
import machine  # noqa: E402
import menu_cases as mc  # noqa: E402
import parallel  # noqa: E402
import seq_timing_probe as timing  # noqa: E402
import synthaddr  # noqa: E402
import sysex_cases  # noqa: E402
import unicorn  # noqa: E402
import usbfile  # noqa: E402
from sysex_cases import Link, frame  # noqa: E402
from tools.patch import script_hooks  # noqa: E402
from usb_link import Line  # noqa: E402

IMAGE = 0xC0000000
BAR_X, BAR_W, PIECE = 8, 112, 24
TEXT_MAX = 122
SHOWN = spec.TR_AT + 16
FRAME = 0xC031B310                         # the firmware's frame buffer, the same address in every build
MENU, EXIT, SHIFT = 0x09, 0x0D, 0x0A
REC, STOP, PLAY = 0, 1, 2
TRANSPORT_PTR = 0xC03405BC                 # -> the transport object: +0x308 its state (0 stopped, 1 PLAY, 4 recording), +0x30E its lock
GLOBAL_PTR = 0xC033E6A0                    # -> the global settings: +44 the clock mode (3 external MIDI)
START_TAKE = 0xC0082F1C                    # (transport object, 0): RESAMPLING starts a take, state 11
CLOCK_MODE_CHANGED = 0xC009A860            # (mode), what the GLOBAL menu calls after a change; no address known for the blue
RING_PUT, USB_RING = 0xC0024BF4, 0xC034040C   # the firmware's put into an output ring, (ring, bytes, count), and the ring of USB
RING_FILL, NOTE_FILL = 0xC0027E3C, 0xC005B434   # how full the rings are, (MIDI object, port), port 0 the fuller one; the note start's call: over 80 percent no note
OK = 0
png_dir = None


def entry(name, ok, detail):
    return {"id": f"transfer:{name}", "ok": bool(ok), "detail": str(detail)}


def has_hooks(payload):
    """True when INFO of this copy's SysEx code says TRANSFER: its vector's magic lies in the code's literals."""
    code = bytes(payload[spec.BOOT_AT - IMAGE:spec.BOOT_END - IMAGE])
    return struct.pack("<I", spec.TR_MAGIC) in code


# ------------------------------------------------------------------------------------------------- the picture

def font_of(payload):
    at = payload.find(bytes([0, 0, 0, 0, 0, 0, 0, 0x5F, 0, 0, 0, 7, 0, 7, 0]))
    assert at > 0, "the 5 x 7 font is not in the image"
    return payload[at:at + 98 * 5]


def text_columns(font, text):
    out = []
    for c in text:
        glyph = [b for b in font[(ord(c) - 32) * 5:(ord(c) - 32) * 5 + 5] if b]
        out += (glyph or [0, 0]) + [0]
    return out[:-1]


def picture(font, name, percent, piece=None, title="TRANSFER:"):
    """The frame buffer's lit points {(x, y)} for `percent`, or with the running piece (first, end) when no total is known."""
    lit = {(x, y) for x in range(128) for y in (0, 63)} | {(x, y) for x in (0, 127) for y in range(64)}

    def put(columns, y):
        x0 = (128 - len(columns)) // 2
        for i, column in enumerate(columns):
            lit.update((x0 + i, y + bit) for bit in range(8) if column >> bit & 1)

    put(text_columns(font, title), 7)
    put(text_columns(font, name)[:TEXT_MAX], 19)
    first, end = piece if piece else (0, percent * BAR_W // 100)
    for i in range(BAR_W):
        full = i in (0, BAR_W - 1) or first <= i < end
        lit.update((BAR_X + i, y) for y in range(32, 45) if full or y in (32, 44))
    if percent is not None:
        put(text_columns(font, f"{percent}%"), 51)
    return lit


def with_look(lit):
    """The same on the display of the red: the look of load_bar.py cuts the corners of the frame (the blue shows the frame buffer)."""
    corners = {(x, y) for x in (0, 127) for y in (0, 63)}
    return lit - corners | {(x, y) for x in (1, 126) for y in (1, 62)}


def points(fb):
    return {(x, y) for y in range(64) for x in range(128) if fb[(y // 8) * 128 + x] >> (y % 8) & 1}


# ------------------------------------------------------------------------------------------------- the device

class Rig:
    def __init__(self, payload, flash=None, held=0, line=True, files=None):
        mc.for_build(payload)
        self.font = font_of(payload)
        self.build = "synth" if synthaddr.is_synth(payload) else mc.firmware.build_of(payload)
        self.dev = mc.boot(payload, flash, held=held, files=mc.CARD_FOLDER | (files or {}), adapter=True, seconds=10.0 if synthaddr.is_synth(payload) else 2.0)
        if line:                             # DIN; without it the caller connects USB
            sysex_cases.MODEL = 0x23 if self.build == "synth" else 0x24
            self.link = Link(self.dev)
            self.link.find_channel()

    def announce(self, total):
        r, _ = self.link.ask(spec.FUNC_TRANSFER, struct.pack("<I", total), reply=spec.REPLY_TRANSFER, wait=2.0)
        return r and struct.unpack_from("<2I", r["words"])

    def announce_read(self, total):
        return self.announce(total | spec.TRANSFER_READ)

    def card_ask(self, op, path="", a=0, b=0, c=0):
        r, _ = self.link.ask(cf.FUNC_CARD, struct.pack("<4I", op, a, b, c) + path.encode("cp932").ljust(cf.CARD_TEXT, b"\0"), reply=cf.REPLY_CARD, wait=60.0)
        return r and struct.unpack_from("<I", r["words"])[0] == OK

    def shown(self):
        return self.dev.read(SHOWN, 1)[0] == 1

    def settle(self, seconds=0.1):
        self.dev.run(seconds)

    def is_box(self, name, percent, title="TRANSFER:"):
        return self.shown() and self.covers(name, percent, title)

    def is_read_box(self, name, percent):
        return self.is_box(name, percent, "READING:")

    def covers(self, name, percent, title="TRANSFER:"):
        lit = picture(self.font, name, percent, title=title)
        return points(self.dev.fb()) == (lit if self.build == "synth" else with_look(lit))

    def block(self, offset, data, name=None):
        begin, done = self.link.plugin_write(name, data, offset) if name else self.link.file_write(offset, data)
        return bool(done and done["status"] == OK)

    def begin(self, offset, data):
        r, _ = self.link.ask(spec.FUNC_FBEGIN, struct.pack("<III", offset, len(data), zlib.crc32(data)))
        return r and struct.unpack_from("<I", r["words"])[0] == OK

    def png(self, name):
        if png_dir:
            self.dev.m.png(str(Path(png_dir) / f"{self.build}-transfer-{name}.png"))

    def gone_after(self, limit):
        t0 = self.dev.m.time_ns
        while self.shown() and self.dev.m.time_ns - t0 < limit * 1e9:
            self.dev.run(0.05)
        return None if self.shown() else (self.dev.m.time_ns - t0) / 1e9


def case_progress(payload, flash):
    """Start, every block, the end: the percent follows the blocks, the box goes by itself and leaves the screen as it was."""
    r, out = Rig(payload, flash), []
    dev, data = r.dev, bytes(range(256)) * 4
    info = r.link.info()
    before = dev.fb()
    out.append(entry("info_flag", info and info["flags"] & spec.FLAG_TRANSFER and r.announce(4096) == (OK, 4096) and not r.shown(),
                     f"build {r.build}: INFO flags {info and hex(info['flags'])}; the total alone shows nothing yet"))
    started = r.begin(0, data)
    r.settle()
    at0 = r.is_box("SYSTEM.VSB", 0)
    r.png("0")
    out.append(entry("start", started and at0, f"build {r.build}: after the first BEGIN the box with SYSTEM.VSB and 0% over the whole display: {at0}"))
    steps = []
    for i in range(4):
        good = r.block(i * 1024, data)
        r.settle()
        steps.append((25 * (i + 1), good, r.is_box("SYSTEM.VSB", 25 * (i + 1))))
        r.png(str(25 * (i + 1)))
    gone = r.gone_after(3)
    r.settle(0.3)
    out.append(entry("progress", all(a and b for _, a, b in steps), f"build {r.build}: (percent, block ok, box as drawn here) {steps}"))
    out.append(entry("end", gone is not None and 0.1 <= gone <= 0.7 and dev.fb() == before and not dev.m.asserts,
                     f"build {r.build}: the box went {gone} s after 100%, the screen is the one before: {dev.fb() == before}"))
    card = fat32.Volume(dev.m.mmc.card.medium.data).read(f"KORG/{cardstore.card_folder(payload)}/System/SYSTEM.VSB")
    out.append(entry("file_is_whole", card == data * 4, f"build {r.build}: {len(card)} bytes on the card"))
    return out


def case_abort(payload, flash):
    """The host gives up, or goes away: the box goes at once, or after 6 s; a later write without a total shows no percent."""
    r, out = Rig(payload, flash), []
    dev, data = r.dev, bytes(range(256)) * 2
    before = dev.fb()
    r.announce(1024)
    r.block(0, data)
    r.settle()
    half = r.is_box("SYSTEM.VSB", 50)
    r.announce(0)
    r.settle(0.3)
    out.append(entry("abort", half and not r.shown() and dev.fb() == before and not dev.m.asserts, f"build {r.build}: 50% {half}, after TRANSFER 0 gone, the screen as before: {dev.fb() == before}"))
    r.announce(1024)
    r.block(0, data)
    dev.run(4.0)
    waits = r.is_box("SYSTEM.VSB", 50)
    gone = r.gone_after(6)
    r.settle(0.3)
    out.append(entry("host_gone", waits and gone is not None and dev.fb() == before, f"build {r.build}: still 50% after 4 s: {waits}, gone {gone and round(gone + 4, 2)} s after the last block"))
    r.block(512, data)
    r.settle()
    out.append(entry("late_block_has_no_percent", r.shown() and not r.is_box("SYSTEM.VSB", 100) and dev.u32(spec.TR_AT + 4) == 0,
                     f"build {r.build}: a block after that: box {r.shown()}, total {dev.u32(spec.TR_AT + 4)}"))
    return out


def case_old_host(payload, flash):
    """A host that announces nothing: the name and a piece running through the bar, no percent; gone 2 s after the last block."""
    r = Rig(payload, flash)
    dev, data = r.dev, bytes(range(256)) * 2
    before = dev.fb()
    good = r.block(0, data)
    pieces = {frozenset(picture(r.font, "SYSTEM.VSB", None, (max(0, e - PIECE), e))): e for e in range(BAR_W + PIECE)}
    ends = []
    for _ in range(4):
        r.settle(0.13)
        ends.append(pieces.get(frozenset(points(dev.read(FRAME, 1024)))))       # the frame the firmware drew: the display takes it page by page
    r.png("old-host")
    gone = r.gone_after(4)
    r.settle(0.3)
    return [entry("old_host", good and None not in ends and len(set(ends)) > 2 and gone is not None and gone <= 2.1 and dev.fb() == before and not dev.m.asserts,
                  f"build {r.build}: the piece ends at columns {ends}, gone after {gone} s, the screen as before: {dev.fb() == before}")]


def case_names(payload, flash):
    """Every file the commands write shows its name, the longest names fit or are cut at the edge, a copy on the card counts too."""
    r, out = Rig(payload, flash), []
    dev, data = r.dev, bytes(range(256))
    shown = []
    targets = [(None, spec.FILE_OTHER, "ORIGINAL.BIN"), (None, spec.FILE_FX, "e2sFx.all"), (None, spec.FILE_SAMPLE, "e2sSample.all"),
               (None, spec.FILE_SAMPLE | spec.FILE_OTHER, "e2sSample.all"), ("Plug-1", 0, "Plug-1.blech"),
               ("ABCDEFGHWMWMWM_9", spec.FILE_MEDIA, "ABCDEFGHWMWMWM_9.bmp"), ("intro", spec.FILE_MEDIA | spec.FILE_BLLA, "intro.blla"),
               ("W" * 16, 0, "W" * 16 + ".blech")]
    if r.build != "synth":
        targets += [("Mine", spec.FILE_OTHER, "Mine.VSB")]
    for name, offset, want in targets:
        r.announce(1024)
        good = r.block(offset, data, name)
        r.settle()
        shown.append((want, good, r.is_box(want, 25)))
        r.png("name-" + want.replace(".", "-"))
    out.append(entry("names", all(a and b for _, a, b in shown), f"build {r.build}: (name, block ok, box as drawn here) {shown}"))
    r.announce(1024)
    copied = r.link.file_copy(spec.FILE_SAMPLE | spec.FILE_OTHER, spec.FILE_SAMPLE, 256)
    r.settle()
    out.append(entry("copy_counts", copied and copied["status"] == OK and r.is_box("e2sSample.all", 25) and not dev.m.asserts, f"build {r.build}: FILE COPY {copied}"))
    return out


def case_keys(payload, flash):
    """While the box shows, keys, encoder, knobs and pads do nothing; a key held from before is let go; afterwards all is as ever."""
    r, out = Rig(payload, flash), []
    dev, data = r.dev, bytes(range(256))
    before, home = dev.fb(), dev.screen()
    pattern = dev.u32(0xC033E6A4) + 4
    live = dev.read(pattern, 0x4000)
    r.announce(1024)
    r.block(0, data)
    r.settle()
    dev.m.press(MENU, True)
    dev.run(0.1)
    dev.turn(1, 0.1)
    dev.m.send([2, 4, 0, 230, 0])
    dev.m.send([4, 3, 100, 0, 0])
    dev.run(0.1)
    dev.m.send([4, 3, 0, 0, 0])
    dev.run(0.2)
    in_box = r.is_box("SYSTEM.VSB", 25), dev.screen() == home, dev.read(pattern, 0x4000) == live
    r.announce(0)
    dev.run(0.3)
    dev.m.press(MENU, False)
    dev.run(0.3)
    after = dev.screen() == home, dev.fb() == before
    dev.press(MENU, 0.5)
    works = dev.screen() != home
    out.append(entry("keys_wait", all(in_box) and all(after) and works and not dev.m.asserts,
                     f"build {r.build}: with the box (box, screen, pattern unchanged) {in_box}; MENU let go after it (screen, picture) {after}; MENU then works: {works}"))
    dev.press(EXIT, 0.5)
    dev.m.press(SHIFT, True)
    dev.run(0.1)
    r.announce(1024)
    r.block(0, data)
    r.settle()
    dev.m.press(SHIFT, False)
    dev.run(0.1)
    r.announce(0)
    dev.run(0.3)
    dev.press(MENU, 0.5)
    menu = dev.screen()
    dev.press(EXIT, 0.5)
    out.append(entry("held_key_is_let_go", menu != home and dev.screen()["number"] == home["number"] and not dev.m.asserts, f"build {r.build}: SHIFT held into the box and let go there; MENU after it is MENU, not SHIFT + MENU: {menu}"))
    return out


def case_power(payload, flash):
    """The power key goes through: the Power Off window is not covered and the device switches off."""
    r = Rig(payload, flash)
    dev, data = r.dev, bytes(range(256))
    dev.m.send([0x07, 0, 0, 0, 0])           # off mains, or the key does nothing
    dev.run(0.5)
    r.announce(1024)
    r.block(0, data)
    r.settle()
    had = r.is_box("SYSTEM.VSB", 25)
    dev.m.send([6, 1, 0, 0, 0])
    t0, covered = dev.m.time_ns, 0
    while dev.m.powered and dev.m.time_ns - t0 < 4e9:
        dev.run(0.02)
        if dev.m.time_ns - t0 > 0.2e9:
            covered += r.covers("SYSTEM.VSB", 25)
    return [entry("power_key", had and not dev.m.powered and covered == 0 and not dev.m.asserts,
                  f"build {r.build}: box {had}, off after {(dev.m.time_ns - t0) / 1e9:.2f} s: {not dev.m.powered}, pictures with the box over it: {covered}")]


def case_over_menu(payload, flash):
    """Over the BLECH menu, and with a block that takes longer on the line than the host may be silent."""
    r = Rig(payload, flash)
    dev = r.dev
    mc.goto_group(dev, mc.GROUP_DISPLAY, 0)
    dev.run(0.5)
    before = dev.fb()
    data = bytes((i * 7) & 0xFF for i in range(0x6800))
    r.announce(len(data) * 2)
    ok = r.begin(0, data)
    t0, lost = dev.m.time_ns, []
    r.link.send(frame(r.link.channel, spec.FUNC_DATA, data))
    while (dev.m.time_ns - t0) / 1e9 < 30:
        dev.run(0.25)
        if any(len(m) > 7 and m[6] == spec.REPLY_DATA for m in dev.m.midi_out()):
            break
        if not r.is_box("SYSTEM.VSB", 0):
            lost.append(round((dev.m.time_ns - t0) / 1e9, 2))
    took = (dev.m.time_ns - t0) / 1e9
    r.settle()
    half = r.is_box("SYSTEM.VSB", 50)
    r.png("over-menu")
    r.announce(0)
    dev.run(0.4)
    return [entry("over_menu_and_slow_line", ok and took > 6.5 and not lost and half and dev.fb() == before and not dev.m.asserts,
                  f"build {r.build}: one block took {took:.1f} s on the line, box missing at {lost[:5]}, then 50%: {half}; the menu's page is back: {dev.fb() == before}")]


def transport(dev, synth):
    """(state, lock) of the sequencer."""
    at = dev.u32(synthaddr.tr(TRANSPORT_PTR) if synth else TRANSPORT_PTR)
    return dev.u32(at + 0x308), dev.read(at + 0x30E, 1)[0]


def external_clock(dev, seconds, start=False):
    """MIDI clock at 120 BPM on DIN, with a START in front."""
    if start:
        dev.m.midi(bytes([0xFA]))
    for _ in range(int(seconds * 48)):
        dev.m.midi(bytes([0xF8]))
        dev.run(1 / 48)


def case_playing(payload, flash):
    """A running pattern and a recording stop before the first BEGIN is answered, PLAY does nothing while the box shows, nothing
    starts again by itself, and PLAY works afterwards."""
    r, out = Rig(payload, flash), []
    dev, data, synth = r.dev, bytes(range(256)), r.build == "synth"
    for name, keys, want in (("play", (PLAY,), 1), ("recording", (REC, PLAY), 4)):
        for key in keys:
            dev.press(key, 0.4)
        ran = transport(dev, synth)
        r.announce(512)
        begun = r.begin(0, data)
        at_begin = transport(dev, synth)
        r.block(0, data)
        dev.press(PLAY, 0.3)
        in_box = r.shown(), transport(dev, synth)
        r.block(256, data)
        gone = r.gone_after(3)
        dev.run(1.0)
        after = transport(dev, synth)
        dev.press(PLAY, 0.4)
        again = transport(dev, synth)
        dev.press(STOP, 0.4)
        out.append(entry(f"stops_{name}", ran == (want, 0) and begun and at_begin == (0, 1) and in_box == (True, (0, 1)) and gone is not None
                         and after == (0, 0) and again == (1, 0) and transport(dev, synth) == (0, 0) and not dev.m.asserts,
                         f"build {r.build}: (state, lock) before {ran}, when the BEGIN is answered {at_begin}, PLAY pressed in the box {in_box}, "
                         f"1 s after the box {after}, PLAY after it {again}, asserts {dev.m.asserts}"))
    dev.press(PLAY, 0.4)
    r.block(spec.FILE_SAMPLE | spec.FILE_OTHER, data)
    r.gone_after(3)
    dev.press(PLAY, 0.4)
    ran = transport(dev, synth)
    copied = r.link.file_copy(spec.FILE_SAMPLE | spec.FILE_OTHER, spec.FILE_SAMPLE, 256)
    at_copy = transport(dev, synth)
    out.append(entry("copy_stops", ran == (1, 0) and copied and copied["status"] == OK and at_copy == (0, 1), f"build {r.build}: before {ran}, FILE COPY {copied}, after it {at_copy}"))
    r.gone_after(3)
    at = dev.u32(synthaddr.tr(TRANSPORT_PTR) if synth else TRANSPORT_PTR)
    dev.m.uc.mem_write(at + 0x30E, b"\x01")       # as a screen of the firmware that keeps PLAY away (DATA UTILITY)
    r.block(0, data)
    r.settle()
    in_box = r.shown(), transport(dev, synth)
    r.gone_after(3)
    out.append(entry("keeps_the_firmware's_lock", in_box == (True, (0, 1)) and transport(dev, synth) == (0, 1), f"build {r.build}: in the box {in_box}, after it {transport(dev, synth)}"))
    return out


def case_resampling(payload, flash):
    """Korg's own RESAMPLING on the Sampler: a running take ends with the box and is kept, and the blocks after it come at full speed."""
    r = Rig(payload, flash)
    dev, data = r.dev, bytes(range(256))
    if r.build == "synth":
        return []                          # blue_resampling_cases.py has the blue's, with the DSP
    at = dev.u32(TRANSPORT_PTR)
    dev.call(START_TAKE, at, 0)
    ran = transport(dev, False)
    r.announce(1024)
    r.block(0, data)
    in_box = r.shown(), transport(dev, False)
    _, begin_ms = r.link.ask(spec.FUNC_FBEGIN, struct.pack("<III", 256, len(data), zlib.crc32(data)))
    r.announce(0)
    dev.run(0.5)
    after = r.shown(), transport(dev, False)
    return [entry("stops_a_take", ran == (11, 0) and in_box[0] and in_box[1][0] in (0, 12) and in_box[1][1] == 1 and begin_ms < 150
                  and after == (False, (in_box[1][0], 0)) and not dev.m.asserts,
                  f"build {r.build}: (state, lock) with a take {ran}, in the box {in_box}, the next BEGIN took {begin_ms:.0f} ms, after the box {after}, asserts {dev.m.asserts}")]


def case_midi_start(payload, flash):
    """External MIDI clock: a START while the box shows is ignored, the clock that goes on after it starts nothing, the next START does."""
    r = Rig(payload, flash)
    dev, data = r.dev, bytes(range(256))
    if r.build == "synth":
        return []
    dev.m.uc.mem_write(dev.u32(GLOBAL_PTR) + 44, bytes([3]))
    dev.call(CLOCK_MODE_CHANGED, 3)
    external_clock(dev, 0.5, start=True)
    ran = transport(dev, False)
    r.announce(1024)
    r.block(0, data)
    stopped = transport(dev, False)
    external_clock(dev, 1.0, start=True)
    in_box = r.shown(), transport(dev, False)
    r.announce(0)
    external_clock(dev, 1.0)
    after = r.shown(), transport(dev, False)
    external_clock(dev, 0.5, start=True)
    again = transport(dev, False)
    return [entry("midi_start_waits", ran == (1, 0) and stopped == (0, 1) and in_box == (True, (0, 1)) and after == (False, (0, 0)) and again == (1, 0) and not dev.m.asserts,
                  f"build {r.build}: (state, lock) started by MIDI {ran}, with the box {stopped}, START in the box {in_box}, the clock goes on after it {after}, a new START {again}, asserts {dev.m.asserts}")]


def case_kill_switch(payload, flash):
    """EXIT held at power-on: no command, no box."""
    r = Rig(payload, flash, held=mc.KILL)
    before = r.dev.fb()
    said = r.announce(1024)
    r.dev.run(0.3)
    return [entry("kill_switch", said is None and r.dev.fb() == before and not r.dev.m.asserts, f"build {r.build}: TRANSFER answered {said}, the picture unchanged: {r.dev.fb() == before}")]


READ_DATA = bytes((i * 7 + (i >> 8)) & 0xFF for i in range(4096))
LONG_NAME = "A sample with a long name.wav"


def read_rig(payload, flash, **more):
    """A device whose card has files to read, each as large as READ_DATA."""
    folder = cardstore.card_folder(payload)
    return Rig(payload, flash, files={f"/KORG/{folder}/System/SYSTEM.VSB": READ_DATA, f"/KORG/{folder}/System/ORIGINAL.BIN": READ_DATA,
                                      "/KORG/blechtribe/upload.tmp": READ_DATA, f"/Loops/{LONG_NAME}": READ_DATA, "/top.txt": READ_DATA}, **more)


def case_read(payload, flash):
    """An announced read: "READING:", the name and the percent from the first block on, a block read twice counts once, the box goes by
    itself, and what is read behind the announced file shows nothing."""
    r, out = read_rig(payload, flash), []
    dev = r.dev
    info, before = r.link.info(), dev.fb()
    said = r.announce_read(4096)
    r.settle()
    size = r.link.file_read(0, 0)
    listed = r.card_ask(cf.OP_LIST)
    r.settle()
    out.append(entry("read_flag", info and info["flags"] & spec.FLAG_TRANSFER_READ and said and said[0] == OK and size and size["size"] == 4096 and listed
                     and not r.shown() and dev.fb() == before,
                     f"build {r.build}: INFO flags {info and hex(info['flags'])}, announced {said}, then the size {size and size['size']} and a folder list {listed}: no box {not r.shown()}"))
    steps = []
    for at, want in ((0, 25), (1024, 50), (1024, 50), (2048, 75)):
        got = r.link.file_read(at, 1024)
        r.settle()
        steps.append((want, bool(got and got["data"] == READ_DATA[at:at + 1024]), r.is_read_box("SYSTEM.VSB", want)))
        r.png(f"read-{want}")
    r.link.send(frame(r.link.channel, spec.FUNC_FREAD, struct.pack("<II", 3072, 1024)))     # its answer takes longer on the line than the box stays
    dev.run(0.2)
    steps.append((100, True, r.is_read_box("SYSTEM.VSB", 100)))
    r.png("read-100")
    gone = r.gone_after(3)
    answer = r.link.next_reply(wait=5.0)
    steps.append(("last block", bool(answer and answer[1][20:1044] == READ_DATA[3072:]), True))
    r.settle(0.3)
    out.append(entry("read_progress", all(a and b for _, a, b in steps), f"build {r.build}: (percent, bytes right, box as drawn here) {steps}"))
    out.append(entry("read_end", gone is not None and 0.1 <= gone <= 0.7 and dev.fb() == before and not dev.m.asserts,
                     f"build {r.build}: the box went {gone} s after 100%, the screen is the one before: {dev.fb() == before}"))
    r.announce_read(1024)
    r.link.file_read(0, 1024)
    r.gone_after(3)
    r.link.file_read(0, 1024)
    r.settle()
    out.append(entry("read_behind_it", not r.shown(), f"build {r.build}: a read after the announced one is through shows the box: {r.shown()}"))
    r.announce_read(4096)
    blocks = sysex_cases.read_stream(r.link, 0, 1024, 3)
    r.settle()
    out.append(entry("read_stream", len(blocks) == 3 and r.is_read_box("SYSTEM.VSB", 75), f"build {r.build}: a stream of {len(blocks)} blocks, the box says 75%: {r.is_read_box('SYSTEM.VSB', 75)}"))
    return out


def case_read_unannounced(payload, flash):
    """What an app does that announces nothing: size, single blocks, a stream, a folder list and a file through CARD, none shows a box."""
    r = read_rig(payload, flash)
    dev, before, seen = r.dev, r.dev.fb(), {}

    def note(what, good):
        r.settle()
        seen[what] = bool(good), r.shown(), dev.fb() == before
    note("INFO", r.link.info())
    note("size", r.link.file_read(0, 0))
    note("small block", r.link.file_read(0, 64))
    note("block", r.link.file_read(0, 1024))
    note("whole file", all(r.link.file_read(at, 1024) for at in range(0, 4096, 1024)))
    note("stream", len(sysex_cases.read_stream(r.link, 0, 1024, 3)) == 3)
    note("CARD LIST", r.card_ask(cf.OP_LIST))
    note("CARD READ", r.card_ask(cf.OP_READ, "top.txt", 0, 1024, 1))
    return [entry("read_unannounced", all(v == (True, False, True) for v in seen.values()) and not dev.m.asserts, f"build {r.build}: (answered, box, screen unchanged) {seen}")]


def case_read_abort(payload, flash):
    """The host gives up, or goes away: gone at once, or after 6 s, 20 s over DIN, where one block may be 12 s on the line."""
    r, out = read_rig(payload, flash), []
    dev, before = r.dev, r.dev.fb()
    r.announce_read(4096)
    r.link.file_read(0, 1024)
    r.settle()
    had = r.is_read_box("SYSTEM.VSB", 25)
    r.announce(0)
    r.settle(0.3)
    out.append(entry("read_abort", had and not r.shown() and dev.fb() == before, f"build {r.build}: 25% {had}, after TRANSFER 0 gone, the screen as before: {dev.fb() == before}"))
    r.link.file_read(1024, 1024)
    r.settle()
    out.append(entry("read_after_abort", not r.shown(), f"build {r.build}: a block that comes after it shows the box: {r.shown()}"))
    r.announce_read(4096)
    r.link.file_read(0, 1024)
    dev.run(15.0)
    waits = r.is_read_box("SYSTEM.VSB", 25)
    gone = r.gone_after(8)
    r.settle(0.3)
    out.append(entry("read_host_gone_din", waits and gone is not None and dev.fb() == before, f"build {r.build}: still there after 15 s: {waits}, gone after {gone and round(gone + 15, 2)} s"))
    line = Line(dev, "usb")
    link = usbfile.Link(line.ask, line.pipe())
    link.call(usbfile.TRANSFER, struct.pack("<I", 4096 | spec.TRANSFER_READ), usbfile.R_TRANSFER)
    usbfile.read_block(link, 0, 0, 1024)
    dev.run(4.0)
    waits = r.is_read_box("SYSTEM.VSB", 25)
    gone = r.gone_after(4)
    r.settle(0.3)
    out.append(entry("read_host_gone_usb", waits and gone is not None and dev.fb() == before and not dev.m.asserts, f"build {r.build}: over USB still there after 4 s: {waits}, gone after {gone and round(gone + 4, 2)} s"))
    return out


def case_read_names(payload, flash):
    """Every way to read a file shows the file's own name, a long one cut; the check of an upload keeps the name of the upload."""
    r, shown = read_rig(payload, flash), []
    for want, ask in (("ORIGINAL.BIN", lambda: r.link.file_read(spec.FILE_OTHER, 1024)),
                      ("top.txt", lambda: r.card_ask(cf.OP_READ, "top.txt", 0, 1024, 1)),
                      (LONG_NAME[:23], lambda: r.card_ask(cf.OP_READ, "Loops/" + LONG_NAME, 0, 1024, 1)),
                      ("upload.tmp", lambda: r.card_ask(cf.OP_READ, "KORG/blechtribe/upload.tmp", 0, 1024, 1))):
        r.announce_read(4096)
        good = ask()
        r.settle()
        shown.append((want, bool(good), r.is_read_box(want, 25)))
        r.png("read-name-" + want.replace(".", "-").replace(" ", "-"))
    out = [entry("read_names", all(a and b for _, a, b in shown), f"build {r.build}: (name, answered, box as drawn here) {shown}")]
    words = struct.pack("<4I", cf.OP_BEGIN, 0, 256, zlib.crc32(READ_DATA[:256])) + b"Kick.wav".ljust(cf.CARD_TEXT, b"\0")
    r.announce(256)
    begun, _ = r.link.ask(cf.FUNC_CARD, words, reply=spec.REPLY_FBEGIN)
    written, _ = r.link.ask(spec.FUNC_DATA, READ_DATA[:256])
    r.settle()
    as_write = r.is_box("Kick.wav", 100)
    r.announce_read(512)
    read = r.card_ask(cf.OP_READ, "KORG/blechtribe/upload.tmp", 0, 256, 1)
    r.settle()
    as_read = r.is_read_box("Kick.wav", 50)
    out.append(entry("read_back_of_an_upload", begun and written and as_write and read and as_read and not r.dev.m.asserts,
                     f"build {r.build}: written as Kick.wav {as_write}, read back under the same name {as_read}"))
    return out


def case_read_playing(payload, flash):
    """A pattern plays on while a file is read, PLAY and STOP work, every other key waits, and a write behind it takes over: it stops
    the pattern, and the read that follows a write gives the transport free again."""
    r, out = read_rig(payload, flash), []
    dev, synth = r.dev, r.build == "synth"
    home = dev.screen()
    dev.press(PLAY, 0.4)
    ran = transport(dev, synth)
    r.announce_read(4096)
    r.link.file_read(0, 1024)
    r.settle()
    with_box = r.is_read_box("SYSTEM.VSB", 25), transport(dev, synth)
    dev.press(MENU, 0.4)
    r.link.file_read(1024, 1024)
    r.settle()
    menu = r.is_read_box("SYSTEM.VSB", 50), dev.screen() == home
    dev.press(STOP, 0.4)
    stopped = transport(dev, synth)
    dev.press(PLAY, 0.4)
    again = r.is_read_box("SYSTEM.VSB", 50), transport(dev, synth)
    out.append(entry("read_plays_on", ran == (1, 0) and with_box == (True, (1, 0)) and menu == (True, True) and stopped == (0, 0) and again == (True, (1, 0)) and not dev.m.asserts,
                     f"build {r.build}: (state, lock) before {ran}, with the box {with_box}, MENU (box, screen unchanged) {menu}, STOP {stopped}, PLAY {again}"))
    begun = r.begin(0, READ_DATA[:256])
    r.settle()
    write = begun, r.shown(), dev.u32(spec.TR_AT + 4), transport(dev, synth)
    r.block(0, READ_DATA[:256])
    r.announce_read(1024)
    r.link.file_read(0, 256)
    r.settle()
    read = r.is_read_box("SYSTEM.VSB", 25), transport(dev, synth)
    dev.press(PLAY, 0.4)
    plays = transport(dev, synth)
    r.announce(0)
    r.settle(0.3)
    dev.press(MENU, 0.5)
    out.append(entry("read_and_write_in_turn", write == (True, True, 0, (0, 1)) and read == (True, (0, 0)) and plays == (1, 0) and dev.screen() != home and not dev.m.asserts,
                     f"build {r.build}: a BEGIN in the read (answered, box, total, transport) {write}, the read behind it {read}, PLAY {plays}, MENU works after it: {dev.screen() != home}"))
    return out


class Playing:
    """A pattern with a note on every step at 120 BPM and what comes out of it from `start` on: the sequencer's ticks and notes, the
    MIDI on DIN and, `raw`, every byte that goes to the computer over USB."""

    def __init__(self, dev, synth):
        self.dev, self.m, self.ticks, self.notes, self.raw = dev, dev.m, [], [], bytearray()
        place = synthaddr.tr if synth else int
        timing.write_pattern(dev, 48, 0, 0, live=place(timing.PATTERN_OBJ) + 4)
        uc, unit = dev.m.uc, dev.m.A.UC_ARM_REG_R0
        for at, to in ((timing.SEQ_TICK, self.ticks), (timing.NOTE_ON, self.notes)):
            uc.hook_add(unicorn.UC_HOOK_CODE, lambda uc, at, n, user, to=to: to.append((self.m.time_ns, uc.reg_read(unit))), begin=place(at), end=place(at))
        uc.ctl_flush_tb()
        feed = dev.m.usb_sysex.feed

        def keep(data):
            self.raw += data
            return feed(data)
        dev.m.usb_sysex.feed = keep
        dev.press(PLAY, 0.4)

    def between_notes(self):
        """On to 20 ms behind the start of a note's next message, so that a window neither begins nor ends inside one."""
        tx = self.m.uart[machine.UART1]["tx"]
        seen = len(tx)
        for _ in range(200):
            if any(0x80 <= b < 0xF0 for b in tx[seen:]):
                break
            self.dev.run(0.001)
        self.dev.run(0.02)

    def start(self):
        self.ticks.clear()
        self.notes.clear()
        self.m.usb_midi_out()
        self.raw.clear()
        self.sent, self.t0 = len(self.m.uart[machine.UART1]["tx"]), self.m.time_ns

    def din(self):
        return bytes(self.m.uart[machine.UART1]["tx"][self.sent:])

    def row(self):
        """`lost ms`: how far the sequencer fell behind the time that passed."""
        took = self.m.time_ns - self.t0
        ticks = once(self.ticks)
        behind = (ticks[-1][0] - ticks[0][0]) / 1e6 - sum(units for _, units in ticks[1:]) / UNITS_A_MS
        return {"MIDI clocks a second": round(self.din().count(0xF8) * 1e9 / took, 1), "tick ms": spread(self.ticks), "note ms": spread(self.notes), "lost ms": round(behind, 1)}


UNITS_A_MS = 2304 * 120 / 60000             # the sequencer's units at 120 BPM, 2304 a quarter


def once(calls):
    """The calls [(ns, ...)] without the second sight of one: the hook of unicorn may see a call twice."""
    return [c for i, c in enumerate(calls) if not i or c[0] - calls[i - 1][0] > 20000]


def spread(calls):
    """Milliseconds between the calls [(ns, ...)]: how many, the mean, the shortest and the longest."""
    times = [c[0] for c in once(calls)]
    ms = [(b - a) / 1e6 for a, b in zip(times, times[1:], strict=False)]
    return {"n": len(ms), "mean": round(sum(ms) / len(ms), 3), "min": round(min(ms), 3), "max": round(max(ms), 3)} if ms else None


def messages(data):
    """(the SysEx messages, the messages of a channel, the rest) in a run of MIDI bytes without running status; a SysEx ends at any status byte."""
    sysex, channel, rest, i = [], [], [], 0
    while i < len(data):
        end = i + 1
        while end < len(data) and data[end] < 0x80:
            end += 1
        if data[i] == 0xF0:
            end += data[end:end + 1] == b"\xf7"
            sysex.append(bytes(data[i:end]))
        else:
            (channel if 0x80 <= data[i] < 0xF0 else rest).append(bytes(data[i:end]))
        i = end
    return sysex, channel, rest


def case_read_in_time(payload, flash):
    """While blocks of 32 KiB go to the computer the sequencer keeps its time, no note of the pattern is missing, the MIDI clock on DIN runs
    on, and the notes for USB come behind each answer, in order, none inside it. A note that starts during an answer asks for the fill of
    the DIN ring only: the USB ring is full then, and Korg's note start drops the note. With the queue of script_usb_reply.s full the
    sender waits, and USB still gets every note that DIN gets."""
    folder, synth, out = cardstore.card_folder(payload), synthaddr.is_synth(payload), []
    data = bytes((i * 7 + (i >> 8)) & 0xFF for i in range(0x20000))
    rig = Rig(payload, flash, line=False, files={f"/KORG/{folder}/System/SYSTEM.VSB": data})
    dev, playing = rig.dev, Playing(rig.dev, synth)
    line = Line(dev, "usb")
    link = usbfile.Link(line.ask, line.pipe())
    ring_put, usb_ring, ring_fill, note_fill = (synthaddr.tr(at) if synth else at for at in (RING_PUT, USB_RING, RING_FILL, NOTE_FILL))
    filler = [bytes((0xBF, 0x77, i)) for i in range(script_hooks.UR_MAX)]
    fill, asked, reg = [], [], dev.m.A.UC_ARM_REG_R0

    def fill_queue(uc, at, n, user):
        if fill and uc.reg_read(reg) == usb_ring and uc.reg_read(reg + 2) > 1000:
            fill.clear()
            uc.mem_write(script_hooks.USB_REPLY + 4, struct.pack("<I", len(filler)) + b"".join(m + b"\3" for m in filler))

    def fill_asked(uc, at, n, user):
        if uc.reg_read(dev.m.A.UC_ARM_REG_LR) == note_fill + 4 and struct.unpack("<I", uc.mem_read(script_hooks.USB_REPLY, 4))[0] == usb_ring:
            asked.append(uc.reg_read(reg + 1))
    dev.m.uc.hook_add(unicorn.UC_HOOK_CODE, fill_queue, begin=ring_put, end=ring_put)
    dev.m.uc.hook_add(unicorn.UC_HOOK_CODE, fill_asked, begin=ring_fill, end=ring_fill)
    dev.m.uc.ctl_flush_tb()
    for name, full in (("read_in_time", False), ("read_full_queue", True)):
        if full:
            fill.append(True)
        playing.between_notes()
        playing.start()
        same = usbfile.read_plain(link, 0, len(data)) == data
        row = playing.row()
        dev.run(0.2)
        playing.between_notes()
        dev.m.usb_midi_out()
        din, (sysex, usb, rest) = messages(playing.din())[1], messages(playing.raw)
        extra = [m for m in usb if m in filler]
        usb = [m for m in usb if m not in filler]
        whole = same and all(m[-1] == 0xF7 for m in sysex) and len(sysex) >= 3 and all(len(m) == 1 for m in rest)
        notes = len(usb) >= 6 and usb == din
        in_time = set(asked) == {1} and row["tick ms"]["max"] < 10 and abs(row["lost ms"]) < 3 and row["note ms"]["max"] < 140 and 46 <= row["MIDI clocks a second"] <= 50
        out.append(entry(name, whole and notes and (extra == filler if full else in_time and not extra) and not dev.m.asserts,
                         f"build {rig.build}: {row}, the file right and every answer whole: {whole}, {len(usb)} notes on USB as the {len(din)} on DIN: {usb == din}, ring asked for during an answer: {asked}"
                         + (f", {len(extra)} of {len(filler)} messages of the full queue came" if full else "")))
    return out


READ_GROUPS = (case_read, case_read_unannounced, case_read_abort, case_read_names, case_read_playing, case_read_in_time)
GROUPS = (case_progress, case_abort, case_old_host, case_names, case_keys, case_power, case_over_menu, case_kill_switch, case_playing, case_midi_start, case_resampling, *READ_GROUPS)


def group_entries(payload, flash, i):
    return GROUPS[i](payload, flash) if i < len(GROUPS) else []


def cases_task(i):
    """group_entries in a worker (parallel.py)."""
    return group_entries(parallel.shared["payload"], parallel.shared["flash"], i)


def cases(payload, flash=None):
    return [e for i in range(len(GROUPS)) for e in group_entries(payload, flash, i)]


def speed(payload, size=0x60000):
    """Device ms a 32 KiB block of usbfile.py's write takes over USB (musb.py): works on a copy without the box too."""
    rows = {}
    for playing in (False, True):
        dev = Rig(payload, line=False).dev
        if playing:
            dev.press(2, 0.4)
        line = Line(dev, "usb")
        link = usbfile.Link(line.ask, line.pipe())
        data = bytes((i * 7 + (i >> 8)) & 0xFF for i in range(size))
        t0 = dev.m.time_ns
        with contextlib.redirect_stdout(sys.stderr):
            usbfile.write(link, 0, data)
        rows["playing" if playing else "stopped"] = round((dev.m.time_ns - t0) / 1e6 / (size / 0x8000), 2)
    return rows


def read_speed(payload, block=None, only=None, size=0x40000):
    """Device ms a 32 KiB block of usbfile.py's read takes over USB, stopped and playing, with and without the announcement, and while it
    plays the MIDI clocks on DIN, the time between the sequencer's ticks and between its notes and the time it lost. `idle` is the same without a read. `block`: bytes a block instead of the device's largest,
    `only`: one row, for several of them side by side."""
    folder, synth = cardstore.card_folder(payload), synthaddr.is_synth(payload)
    data = bytes((i * 7 + (i >> 8)) & 0xFF for i in range(size))
    rows = {}
    for playing in (False, True):
        for how in ("idle", "plain", "box") if playing else ("plain", "box"):
            row_name = ("playing " if playing else "stopped ") + how
            if only and only != row_name:
                continue
            rig = Rig(payload, line=False, files={f"/KORG/{folder}/System/SYSTEM.VSB": data})
            dev = rig.dev
            pattern = Playing(dev, synth) if playing else None
            line = Line(dev, "usb")
            link = usbfile.Link(line.ask, line.pipe())
            link.block = min(link.block, block or link.block)
            if how == "box":
                link.call(usbfile.TRANSFER, struct.pack("<I", size | spec.TRANSFER_READ), usbfile.R_TRANSFER)
            if pattern:
                pattern.start()
            t0 = dev.m.time_ns
            if how == "idle":
                dev.run(3.0)
            else:
                assert usbfile.read_plain(link, 0, size) == data
            took = dev.m.time_ns - t0
            row = {"ms per block": round(took / 1e6 / (size / 0x8000), 2)} if how != "idle" else {}
            if pattern:
                row |= pattern.row()
            rows[row_name] = row
    return rows


def main():
    global png_dir
    lifetime.load_gate()
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--vsb", required=True, type=Path)
    p.add_argument("--only", type=int)
    p.add_argument("--png", type=Path)
    p.add_argument("--speed", action="store_true")
    p.add_argument("--read-speed", action="store_true")
    p.add_argument("--block", type=int, help="with --read-speed: bytes a block")
    p.add_argument("--row", help="with --read-speed: only this row, as 'playing box'")
    a = p.parse_args()
    png_dir = a.png
    raw = a.vsb.read_bytes()
    payload = raw[0x100:] if len(raw) == 0x200100 else raw
    if a.speed:
        print(json.dumps(speed(payload), indent=1))
        return
    if a.read_speed:
        print(json.dumps(read_speed(payload, a.block, a.row), indent=1))
        return
    if not has_hooks(payload):
        raise SystemExit("this copy does not carry the TRANSFER box")
    found = group_entries(payload, None, a.only) if a.only is not None else cases(payload)
    print(json.dumps(found, indent=1))
    raise SystemExit(0 if all(e["ok"] for e in found) else 1)


if __name__ == "__main__":
    main()
