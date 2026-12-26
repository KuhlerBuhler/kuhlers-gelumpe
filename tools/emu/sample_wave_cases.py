# SPDX-License-Identifier: GPL-2.0-or-later
"""Emulator cases of the sample-wave patch (tools/patch/sample_wave.py, docs/messungen/2026-12-24-sample-wellenform.md).

The DSP model holds the PCM the start loads, so the firmware's own DSP read gives the patch the samples of the file. What the
display shows is compared, pixel by pixel, with a picture this file computes from the same PCM and the points: START, END and LOOP
of SAMPLE EDIT with a mono, a stereo, a very short and a very long sample, right after a point moved and once every peak was read;
the SAMPLE START window of the main screen forwards and backwards. The window of DECAY/RELEASE is compared with the envelope this file
computes from the firmware's curves, on a one shot and a looped sample and on an oscillator, there on the blue Electribe 2 too; the
window of OSC EDIT on an oscillator, red and blue, with the wave this file calculates from what the DSP was measured to make; the
line of a gate stands where the DSP model hears the note end. The wave stands still while a point is turned, only its line
moves, and after a far turn the first picture is the one that stays. While a point is turned nothing is read from the DSP, and points
far outside the sample leave the device running. A sample the swap has not loaded keeps the firmware's page until
it is in the DSP; without a sample, on every other page and with EXIT held at power-on the patch draws nothing. WRITE saves the
points as before.

    tools/emu/.venv/bin/python tools/emu/sample_wave_cases.py --vsb PATCHED.VSB [--flash FLASH.BIN] [--only case_pages,...]
"""

import argparse
import json
import math
import struct
import sys
from pathlib import Path

import unicorn
import unicorn.arm_const

ROOT = Path(getattr(sys, "_MEIPASS", "") or Path(__file__).resolve().parents[2])
sys.path.insert(0, str(ROOT / "tools" / "patch"))
sys.path.insert(0, str(Path(__file__).parent))

import ht_osc_cases as hc  # noqa: E402
import lifetime  # noqa: E402
import livepattern  # noqa: E402
import menu_cases as mc  # noqa: E402
import parallel  # noqa: E402
import sample_category_cases as sc  # noqa: E402
import sample_wave as spec  # noqa: E402
import sampleset  # noqa: E402
import synthaddr  # noqa: E402
from dsp_model import LEVEL, DspModel  # noqa: E402
from machine import load_flash  # noqa: E402
from splash_cases import SWITCH_SCREEN  # noqa: E402

IMAGE = 0xC0000000
TITLE = (80, 32)                # first column and top row of the title in the windows of the main screen
COLUMNS, LEFT = 112, 8
VIEW, FIRST, SPAN, STILL = (spec.STATE + at for at in (0, 20, 52, 56))              # sample_wave.s
OVERVIEW, READY, NEXT = spec.STATE + 0x84, spec.STATE + 0xE8C, spec.STATE + 0xEA8     # six words each: L_FIRST, L_SPAN, L_CELL, L_STRIDE, L_ORDER, L_NEXT
START, END, LOOP = 2, 3, 4      # SE_PAGE
KNOB_CUTOFF, KNOB_DECAY = 0, 8
OSC_EDIT, ATTACK, DECAY, AMP_EG, OSC_PITCH = 0x0B, 0x14, 0x15, 0x1A, 0x24      # in a part's record
POINTS, WAVE, MODE = spec.STATE + 32, spec.STATE + 0xB4, spec.STATE + 0x274
NOTE = 60                       # what a pad plays REVERSE_PAGES = 9               # from START POINT on to REVERSE
REVERSE_PAGES = 8               # from START POINT on to REVERSE
PATTERNS, PATTERNS_SIZE = 0xC06B0000, 0x10000       # RAM with the pattern the display shows and the one that sounds
RATES = {"hacktribe": 0xC00E89E0, "synth": 0xC00CED48}      # the rate of DECAY's 128 values
PIXELS = 12                     # of a faded picture's 2100 the reference may round to the other side
ALIKE = 0.97                    # of a wave the patch calculates in 16 bits and the same one in floating point
READS, CHUNK, STAND = 8, 2048, 5    # sample_wave.s: reads a frame, bytes a read, the frames a section stands still before it is read
CELLS = 2048                    # sample_wave.s: the most cells of the whole sample
SLOTS = {500: "mono", 501: "stereo", 502: "short", 503: "long"}


def has_hooks(payload):
    """True when the frame function's last step goes to the patch's code."""
    spec.use_build("synth" if synthaddr.is_synth(payload) else "hacktribe")
    word = struct.unpack_from("<I", payload, spec.HOOK - IMAGE)[0]
    target = spec.HOOK + 8 + (((word & 0xFFFFFF) ^ 0x800000) - 0x800000) * 4
    return word >> 24 == 0xEA and spec.CODE_AT <= target < spec.CODE_END


def entry(name, ok, detail):
    return {"id": f"samplewave:{name}", "ok": bool(ok), "detail": str(detail)}


def hits(frames, every, period):
    """Made-up beats: a loud decaying tone every `every` frames, each a little quieter or louder than the one before."""
    return [int((20000 + 9000 * (i // every % 2)) * math.exp(-(i % every) / (every / 5)) * math.sin(i % every / period)) for i in range(frames)]


class Sample:
    def __init__(self, left, points, right=None):
        self.left, self.right, self.points = left, right, points    # points: START, END, LOOP in frames
        self.frames = len(left)

    def cell(self, span, most):
        """Frames of a cell when `span` frames are read into at most `most` of them."""
        size = 1
        while (span + size - 1) // size > most:
            size *= 2
        return size

    def peaks(self, first, last, base, cell):
        """Lowest and highest value of the cells, counted from the frame `base`, in which the frames first to last - 1 lie."""
        read = min(cell, CHUNK // (4 if self.right else 2))
        starts = range(base + (first - base) // cell * cell, last, cell)
        values = [v for a in starts for side in (self.left, self.right or []) for v in side[a:a + read]]
        return min(values), max(values)


def samples():
    left = hits(40000, 9000, 25.0)
    return {
        "mono": Sample(hits(76800, 19200, 30.0), (9600, 67200, 28800)),
        "stereo": Sample(left, (4000, 36000, 12000), [-v // 3 for v in left]),
        "short": Sample(hits(90, 45, 3.0), (10, 80, 10)),
        "long": Sample(hits(300000, 40000, 60.0), (0, 299999, 120000)),
    }


def bank(bodies):
    """e2sSample.all with `bodies` {slot: Sample}, their PCM and points."""
    kinds = {slot: (SLOTS[slot].upper(), s.frames, 48000, "stereo16" if s.right else "pcm16") for slot, s in bodies.items()}
    data = bytearray(sampleset.build(kinds))
    for slot, s in bodies.items():
        width = 4 if s.right else 2
        at = data.index(b"data", struct.unpack_from("<I", data, 16 + 4 * slot)[0]) + 8
        values = [v for pair in zip(s.left, s.right) for v in pair] if s.right else s.left
        struct.pack_into(f"<{len(values)}h", data, at, *values)
        start, end, loop = s.points
        esli = sc.esli_of(data, slot)
        struct.pack_into("<III", data, esli + 40, start * width, (loop - start) * width, (end - start) * width)
        data[esli + sc.ONE_SHOT_AT] = 0
    return bytes(data)


class Edit(sc.Edit):
    """SAMPLE EDIT's first page with the samples `names` in the card's file; the live pattern plays `used` of them, so the
    start loads those."""

    def __init__(self, payload, flash, names, used=None, held=0):
        mc.for_build(payload)
        self.payload = payload
        everything = samples()
        self.bodies = {slot: everything[name] for slot, name in SLOTS.items() if name in names}
        self.box = hc.Box.__new__(hc.Box)
        self.dev = self.box.dev = hc.Dev(payload, flash, held)
        self.dev.m.adapter = True
        self.dsp = DspModel.attach(self.dev.m)
        if self.bodies:
            livepattern.name(self.dev.m, [slot for slot, name in SLOTS.items() if name in (used or names)])
            self.dev.m.insert_card(hc.card(payload, bank(self.bodies)))
        self.dev.run(12)

    def open(self, slot=None, page=START):
        self.dev.call(SWITCH_SCREEN, sc.ENTRY, 0)
        self.dev.run(0.5)
        self.dev.press("menu")
        found = slot is None or self.select(slot)
        for _ in range(page + 1):       # RENAME, CATEGORY, then START, END, LOOP
            self.key("edit_next")
        return found and self.page() == page

    def view(self):
        return self.dev.u32(VIEW)

    def read_whole(self):
        """The section stands still and every cell it needs was read."""
        sample, following = (struct.unpack("<6I", self.dev.read(at, 24)) for at in (OVERVIEW, NEXT))
        return self.view() != 0 and self.dev.u32(STILL) >= STAND and sample[5] >= sample[4] and following[1] == 0

    def finish(self, seconds=20.0):
        """Until every peak of the picture was read."""
        for _ in range(int(seconds / 0.2)):
            self.dev.run(0.2)
            if self.read_whole():
                self.dev.run(0.1)
                return True
        return False

    def cells(self, window):
        """(first frame, frames a cell) of the cells read for a section, where they reach over it; None: those of the sample."""
        first, span, shift = struct.unpack("<3I", self.dev.read(READY, 12))
        return (first, 1 << shift) if span and first <= window[0] and sum(window) <= first + span else None

    def frame_points(self):
        start, end, loop = self.points()[:3]
        return start, end, loop

    def compare(self, slot, marker, points, layout, number=None, orig=False, level=None, turned=False, heard=None):
        """Pixels of the display that are not as the reference has them, all of them for a section that does not suit START and END, or
        the first and last frame `heard`."""
        sample, window = self.bodies[slot], struct.unpack("<2i", self.dev.read(FIRST, 4) + self.dev.read(SPAN, 4))
        if not suits(window, *(heard or points if number is not None or heard else sample.points)[:2], sample.frames):
            return 128 * 64
        want = picture(sample, marker, points, layout, number, orig, level, turned, window, self.cells(window))
        return differs(self.dev.m.shown(), want, layout)


class Synth:
    """The blue Electribe 2 on its main screen, with the parts of Edit the oscillator's picture needs."""

    def __init__(self, payload, flash):
        mc.for_build(payload)
        self.dev = hc.Dev(payload, flash, 0)
        self.dev.m.adapter = True
        self.dev.run(8)
        self.record = self.dev.u32(spec.PATTERN) + 0x804
        self.slot = struct.unpack("<H", self.dev.read(self.record + 8, 2))[0]

    def view(self):
        return self.dev.u32(VIEW)

    def asserts(self):
        return self.dev.m.asserts


def section(start, end, frames):
    """The section a picture opens with: START to END with a 16th on either side, a frame a column or more."""
    length = max(end - start, 0)
    margin = max(length // 16 + 2, (COLUMNS + 1 - length) // 2)
    first, last = max(start - margin, min(start, 0)), min(end + margin, max(end, frames))
    return (first, last - first) if last > first else (0, frames)


def suits(window, start, end, frames):
    """The section shown is the one these points open with, or one with both points inside and three quarters of it between them."""
    first, span = window
    return window == section(start, end, frames) or first <= start and end <= first + span and end - start >= span - span // 4


def picture(sample, marker, points, layout, number, orig, level=None, turned=False, window=None, cells=None):
    """The rows of the display's columns as the patch has to draw them: a list of 128 columns, bit 0 the top row;
    `window`: the section shown; `cells`: what Edit.cells gives for it; `level`: how loud the note is (0 to 1) that many frames after
    its start, points[2]; `turned`: the picture of a note that plays backwards, the other way round."""
    _, _, _, _, top, half, text = layout
    # the main screen's section comes from the stored points, not from OSC EDIT
    first, span = window or section(*(points if number is not None else sample.points)[:2], sample.frames)
    at = [first + c * (span // COLUMNS) + c * (span % COLUMNS) // COLUMNS for c in range(COLUMNS + 1)]
    base, cell = cells or (0, sample.cell(sample.frames, CELLS))
    peaks = joined([sample.peaks(at[c], max(at[c + 1], at[c] + 1), base, cell) if 0 <= at[c] < sample.frames else (0, 0) for c in range(COLUMNS)])
    if level:
        level = [level(abs(a - points[2])) if points[0] <= a < points[1] else 1 for a in at]
    marks = [min((p - first) * COLUMNS // span, COLUMNS - 1) for p in points]
    columns = drawn(peaks, marks, marker, layout, level, whole=True)
    if turned:
        columns[LEFT:LEFT + COLUMNS] = columns[LEFT:LEFT + COLUMNS][::-1]
    if number is not None:
        put(columns, LEFT, text, ("START", "END", "LOOP")[marker])
        put(columns, LEFT + COLUMNS - 5 - 6 * (len(str(number)) - 1), text, str(number))
        if orig:
            put(columns, LEFT + 34, text, "ORIG")
    return columns


def joined(peaks):
    """Every column reaches to the values of the one before it."""
    out = peaks[:1]
    for (was_low, was_high), (low, high) in zip(peaks, peaks[1:]):
        out.append((min(low, was_high), max(high, was_low)))
    return out


def drawn(peaks, marks, marker, layout, level=None, loudest=1024, whole=False):
    """The columns of a wave: its loudest value (at least `loudest`) fills the height, `level` (0 to 1 a column) then makes it quieter,
    and with `whole` every second pixel of the wave without it stays."""
    top, half = layout[4:6]
    gain = (half << 20) // max(loudest, *(max(high, -low) for low, high in peaks))
    full = (2 << 2 * half) - 1
    columns = [0] * 128

    def pixels(low, high):
        upper = max(half - (high * gain >> 20), 0)
        lower = min(half - (low * gain >> 20), 2 * half)
        return (2 << lower) - (1 << upper)
    for c, (low, high) in enumerate(peaks):
        grey = 0xAAAAAAAA if c & 1 else 0x55555555
        bits = pixels(low, high)
        if level:
            bits = pixels(math.floor(low * level[c]), math.floor(high * level[c])) | (bits & grey if whole else 0)
        if not marks[0] <= c <= marks[1]:
            bits &= grey
        if c in marks:
            bits = 0x33333333
        if marker is not None and c == marks[marker]:
            bits = full
        elif marker is not None and abs(c - marks[marker]) == 1:
            bits = 0
        columns[LEFT + c] = (bits & full) << top
    return columns


def put(columns, x, top, word):
    for n, c in enumerate(word):
        for i, bits in enumerate(bytes.fromhex(spec.GLYPHS[c])):
            columns[x + 6 * n + i] |= bits << top


def differs(shown, want, layout):
    """The pixels inside the look's rim that differ; the look may show the picture inverted."""
    rows = range(layout[2], min(layout[3], 59))
    got = [[shown[(y >> 3) * 128 + x] >> (y & 7) & 1 for y in rows] for x in range(5, 123)]
    ref = [[want[x] >> y & 1 for y in rows] for x in range(5, 123)]
    wrong = sum(a != b for g, r in zip(got, ref) for a, b in zip(g, r))
    return min(wrong, len(rows) * len(got) - wrong)


def title(shown):
    """The two words beside the value, read from the display; the columns in front of them have to be clear of the value."""
    lit = lambda x, y: shown[(y >> 3) * 128 + x] >> (y & 7) & 1  # noqa: E731
    paper = lit(TITLE[0] - 1, TITLE[1])
    glyphs = {bytes.fromhex(glyph): letter for letter, glyph in spec.GLYPHS.items()} | {bytes(5): " "}
    words = []
    for top in (TITLE[1], TITLE[1] + 8):
        columns = bytes(sum((lit(x, top + i) != paper) << i for i in range(7)) for x in range(TITLE[0] - 4, TITLE[0] + 42))
        words.append("".join(glyphs.get(columns[4 + 6 * n:9 + 6 * n], "?") for n in range(7)).rstrip() + ("!" if any(columns[:4]) else ""))
    return tuple(words)


def case_pages(payload, flash):
    """START, END and LOOP of a mono sample: the picture, a turned number, the section that follows START and END, WRITE."""
    e = Edit(payload, flash, ("mono",))
    slot, out = 500, []
    opened = e.open(slot)
    stored = e.bodies[slot].points
    for marker, name in ((0, "start"), (1, "end"), (2, "loop")):
        done = e.finish()
        points = e.frame_points()
        wrong = e.compare(slot, marker, points, spec.PAGE_LAYOUT, points[marker], orig=True)
        out.append(entry(f"{name}_page_is_the_reference_picture", opened and done and points == stored and wrong == 0 and not e.asserts(),
                         dict(opened=opened, done=done, points=points, wrong=wrong)))
        if marker < 2:
            e.key("edit_next")
    leave = (e.key("edit_next")[1], e.view(), e.page())
    for _ in range(3):
        e.key("edit_prev")
    e.finish()
    before = (e.dev.u32(FIRST), e.dev.u32(SPAN))
    seen = []
    for digits in range(5):             # the dial on the last digit, then on the tens, up to the ten thousands
        e.dev.turn(1)
        e.dev.run(0.08)
        seen.append((e.frame_points()[0], e.view(), e.dev.u32(FIRST) * 1.0 / 76800))
        if digits < 4:
            e.dev.press("edit_prev", 0.2)
    moved = [s[0] for s in seen]
    e.key("exit")                       # from the digits back to the page
    e.finish()
    points = e.frame_points()
    after = (e.dev.u32(FIRST), e.dev.u32(SPAN))
    wrong = e.compare(slot, 0, points, spec.PAGE_LAYOUT, points[0])
    out.append(entry("picture_follows_the_turned_number", all(v == START for _, v, _ in seen) and moved == [9601, 9611, 9711, 10711, 20711]
                     and after == section(points[0], points[1], 76800) and before != after and wrong == 0 and not e.asserts(),
                     dict(seen=seen, before=before, after=after, wrong=wrong)))
    out.append(entry("next_page_is_the_firmwares", leave[1] == 0 and leave[2] not in (START, END, LOOP), leave))
    e.dev.press("write", 0.3)
    window = e.view()
    e.dev.run(3)
    again = e.view()
    written = e.saved()
    at = sc.esli_of(written, slot) if written else 0
    record = struct.unpack_from("<III", written, at + 40) if at else None
    start, end, loop = points
    out.append(entry("write_saves_the_points", window == 0 and again == START and record == (2 * start, 2 * (loop - start), 2 * (end - start))
                     and not e.asserts(), dict(window=window, again=again, record=record, points=points)))
    return out


def case_kinds(payload, flash):
    """A stereo and a very short sample on START, the short one on END too."""
    e = Edit(payload, flash, ("stereo", "short"))
    out = []
    for slot, name in ((501, "stereo"), (502, "short")):
        opened = e.open(slot)
        done = e.finish()
        points = e.frame_points()
        wrong = e.compare(slot, 0, points, spec.PAGE_LAYOUT, points[0], orig=True)
        out.append(entry(f"{name}_sample", opened and done and points == e.bodies[slot].points and wrong == 0 and not e.asserts(),
                         dict(opened=opened, done=done, points=points, wrong=wrong)))
    return out


def case_reversed(payload, flash):
    """REVERSE turned ON in SAMPLE EDIT, then START again: the picture is that of the sample turned round, the points stay."""
    e = Edit(payload, flash, ("mono",))
    opened = e.open(500)
    e.finish()
    for _ in range(REVERSE_PAGES):
        e.key("edit_next")
    page = e.turn(1)
    e.dev.run(0.5)
    for _ in range(REVERSE_PAGES):
        e.key("edit_prev")
    done, points = e.finish(), e.frame_points()
    forwards = e.bodies[500]
    plain = e.compare(500, 0, points, spec.PAGE_LAYOUT, points[0], orig=True)
    e.bodies[500] = Sample(forwards.left[::-1], forwards.points)
    wrong = e.compare(500, 0, points, spec.PAGE_LAYOUT, points[0], orig=True)
    return [entry("start_page_after_reverse", opened and done and e.page() == START and points == forwards.points and wrong == 0 < plain
                  and not e.asserts(), dict(page=page, done=done, points=points, wrong=wrong, plain=plain))]


class Counter:
    """How often the firmware's DSP read starts in the UI task's picture, frame by frame."""

    def __init__(self, e):
        self.uc, self.frames = e.dev.m.uc, [0]
        self.hooks = [self.uc.hook_add(unicorn.UC_HOOK_CODE, self.read, begin=spec.DSP_READ, end=spec.DSP_READ),
                      self.uc.hook_add(unicorn.UC_HOOK_CODE, lambda *_: self.frames.append(0), begin=spec.HOOK, end=spec.HOOK)]

    def read(self, uc, *_):
        if spec.CODE_AT <= uc.reg_read(unicorn.arm_const.UC_ARM_REG_LR) < spec.CODE_END:
            self.frames[-1] += 1

    def close(self):
        for h in self.hooks:
            self.uc.hook_del(h)
        return self.frames


def filled(shown):
    """Columns of the wave that are not empty."""
    return sum(any(shown[p * 128 + x] != shown[p * 128 + 5] for p in range(3, 7)) for x in range(LEFT + 1, LEFT + COLUMNS))


def case_long(payload, flash):
    """A long sample: a value in every column soon, a bounded number of DSP reads a frame, the whole picture in the end; moving
    END far shows the peaks at their new place in the next picture."""
    e = Edit(payload, flash, ("long",))
    count = Counter(e)
    opened = e.open(503)
    e.dev.run(0.5)
    early = filled(e.dev.m.shown())
    done = e.finish(25)
    counts = [n for n in count.close() if n]
    points = e.frame_points()
    wrong = e.compare(503, 0, points, spec.PAGE_LAYOUT, points[0], orig=True)
    row = e.dev.call(spec.PHYSICAL, e.dev.call(spec.SAMPLE_INDEX, 503))
    e.dev.m.uc.mem_write(spec.PLAY + 16 * row + 8, struct.pack("<I", 2 * 150000))      # END by half the sample, as a far turn of the dial
    e.dev.run(0.09)
    points = e.frame_points()
    moved = e.compare(503, 0, points, spec.PAGE_LAYOUT, points[0], orig=True)
    return [entry("long_sample", opened and done and wrong == 0 and not e.asserts(), dict(opened=opened, done=done, wrong=wrong, points=points)),
            entry("long_sample_has_every_column_soon", early >= COLUMNS - 3, early),
            entry("few_reads_a_frame", counts and counts[0] <= COLUMNS and max(counts[1:]) <= READS, counts[:12]),
            entry("moved_end_shows_its_peaks_at_once", points[1] == 150000 and moved == 0, dict(points=points, wrong=moved))]


def changed(before, after, first=LEFT):
    """Pixels of the wave that differ between two pictures, from a column on."""
    wave = lambda shown, x: int.from_bytes(bytes(shown[p * 128 + x] for p in range(3, 7)), "little") & 0x7FFFFFFF  # noqa: E731
    return sum(bin(wave(before, x) ^ wave(after, x)).count("1") for x in range(first, LEFT + COLUMNS))


def case_steady(payload, flash):
    """START opens with the whole wave, only the line moves while START and END stay inside the section, and after a far turn the
    picture is the one that stays."""
    e = Edit(payload, flash, ("long",))
    screen, first = lambda: e.dev.read(spec.SCREEN, 1024), []  # noqa: E731
    hook = e.dev.m.uc.hook_add(unicorn.UC_HOOK_CODE, lambda *_: first or e.view() == START and first.append(screen()), begin=spec.FLUSH, end=spec.FLUSH)
    opened = e.open(503)
    e.dev.m.uc.hook_del(hook)
    e.dev.run(4)
    whole = screen()
    out = [entry("start_opens_with_the_whole_wave", opened and first and changed(first[0], whole) <= 10 and not e.asserts(),
                 dict(changed=first and changed(first[0], whole)))]

    e = Edit(payload, flash, ("mono",))
    opened = e.open(500)
    e.finish()
    e.dev.turn(1)
    for _ in range(3):
        e.dev.press("edit_prev", 0.2)
    before, seen = screen(), []
    for _ in range(6):                  # 1000 frames a step
        e.dev.turn(1, 0.12)
        shown, window = screen(), (e.dev.u32(FIRST), e.dev.u32(SPAN))
        line = LEFT + (e.frame_points()[0] - window[0]) * COLUMNS // window[1]
        seen.append((window, changed(before, shown, line + 2)))
        before = shown
    out.append(entry("only_the_line_moves", opened and len({w for w, _ in seen}) == 1 and all(n == 0 for _, n in seen) and not e.asserts(), seen))
    e.key("exit")
    e.key("edit_next")
    seen = []
    e.dev.turn(-1)
    for _ in range(4):
        e.dev.press("edit_prev", 0.2)
    for _, turns in ((4, 5), (3, 1), (2, 6)):       # END next to START, a digit at a time
        for _ in range(turns):
            e.dev.turn(-1, 0.12)
            shown = screen()
            e.dev.run(0.5)
            seen.append((e.frame_points()[1], e.dev.u32(SPAN), changed(shown, screen())))
        e.dev.press("edit_next", 0.2)
    out.append(entry("a_far_turn_shows_the_picture_that_stays", seen[-1][1] == COLUMNS and max(n for *_, n in seen) <= 60 and not e.asserts(), seen))
    return out


def case_turning(payload, flash):
    """The dial turned without a stop on START and END and OSC EDIT turned on the main screen, once the sample was read: not one
    DSP read, a picture in every frame."""
    e = Edit(payload, flash, ("long",))
    out = []
    opened = e.open(503)
    for name in ("start", "end"):
        e.dev.run(4)
        for digit in range(4):              # up to the thousands, so the section follows
            e.dev.turn(1 if name == "start" else -1)
            if digit < 3:
                e.dev.press("edit_prev", 0.2)
        before = e.frame_points()
        e.dev.run(1)
        count = Counter(e)
        for n in range(40):
            e.dev.turn(1 if name == "start" else -1, 0.05)
        frames = count.close()
        after = e.frame_points()
        out.append(entry(f"turning_{name}_reads_nothing", opened and before != after and len(frames) > 40 and sum(frames) == 0
                         and filled(e.dev.m.shown()) >= COLUMNS - 3 and not e.asserts(),
                         dict(before=before, after=after, frames=len(frames), reads=sum(frames), most=max(frames))))
        e.key("exit")                       # from the digits back to the page
        if name == "start":
            e.key("edit_next")
    e.dev.call(SWITCH_SCREEN, 1, 0)
    e.dev.run(0.1)                          # the switch is only posted: a dial turned before it still belongs to SAMPLE EDIT
    e.box.set_sample(503)
    e.dev.run(1)

    def turn(times):
        for n in range(times):
            e.dev.m.send([2, hc.OSC_KNOB, 0, 20 + n % 80, 0])
            e.dev.run(0.05)
    turn(80)
    count = Counter(e)
    turn(40)
    frames = count.close()
    out.append(entry("turning_osc_edit_reads_nothing", e.view() == 5 and len(frames) > 40 and sum(frames) == 0 and not e.asserts(),
                     dict(view=e.view(), frames=len(frames), reads=sum(frames), most=max(frames))))
    return out


def case_far_points(payload, flash):
    """Points far outside the sample, as a damaged file or a half-written table has them, on START and in the window of OSC EDIT:
    the device keeps drawing."""
    out = []
    for name in ("start", "osc_edit"):
        e = Edit(payload, flash, ("mono",))
        uc = e.dev.m.uc
        if name == "start":
            opened = e.open(500)
        else:
            e.box.set_sample(500)
            e.dev.run(2.5)
            opened = True
        row = e.dev.call(spec.PHYSICAL, e.dev.call(spec.SAMPLE_INDEX, 500))
        kept = e.dev.read(spec.PLAY + 16 * row, 16)
        count = Counter(e)
        home, = struct.unpack("<I", e.dev.read(spec.META + 0x45C * row, 4))
        for start, end in ((0, 0x7FFFFFFE), (0, 0x80000000), (0x80000000, 0xFFFFFFFE)):    # the last: 2^31 - 1 frames apart
            uc.mem_write(spec.PLAY + 16 * row, struct.pack("<III", (home + start) & 0xFFFFFFFF, 0, end))
            if name == "osc_edit":
                e.dev.m.send([2, hc.OSC_KNOB, 0, 20 + end % 7, 0])
            e.dev.run(0.4)
        frames = len(count.close())
        uc.mem_write(spec.PLAY + 16 * row, bytes(kept))
        e.dev.run(0.3)
        out.append(entry(f"far_points_{name}", opened and frames >= 25 and not e.asserts(), dict(opened=opened, frames=frames, view=e.view())))
    return out


def case_absent(payload, flash):
    """A sample of the file the start has not loaded, one that leaves the DSP, and no sample at all."""
    e = Edit(payload, flash, ("mono", "stereo"), used=("mono",))
    row = e.dev.call(spec.PHYSICAL, e.dev.call(spec.SAMPLE_INDEX, 501) & 0xFFFF)
    in_dsp = e.dev.read(spec.META + 0x45C * row + 11, 1)[0]
    opened = e.open(501)
    done = e.finish()
    points = e.frame_points()
    wrong = e.compare(501, 0, points, spec.PAGE_LAYOUT, points[0], orig=True)
    e.dev.call(SWITCH_SCREEN, sc.ENTRY, 0)
    e.open(500)
    e.dev.run(0.5)
    shown = e.view()
    row = e.dev.call(spec.PHYSICAL, e.dev.call(spec.SAMPLE_INDEX, 500))
    flag = spec.META + 0x45C * row + 11
    e.dev.m.uc.mem_write(flag, b"\0")       # what the swap leaves of a sample it took out; it loads the open one again soon
    e.dev.run(0.1)
    gone = (e.dev.read(flag, 1)[0], e.page(), e.view())
    e.dev.run(2)
    back = (e.dev.read(flag, 1)[0], e.view())
    n = Edit(payload, flash, ())
    n.open()
    none = (n.page(), n.view())
    return [entry("swapped_out_sample_shows_once_it_is_loaded", in_dsp != 1 and opened and done and wrong == 0 and not e.asserts(),
                  dict(in_dsp=in_dsp, opened=opened, done=done, points=points, wrong=wrong)),
            entry("sample_not_in_the_dsp_keeps_the_page", shown == START and gone == (0, START, 0) and back == (1, START) and not e.asserts(), dict(shown=shown, gone=gone, back=back)),
            entry("no_sample", none[1] in (0, 0xFFFFFFFF) and not n.asserts(), none)]


def case_main(payload, flash):
    """OSC EDIT on the main screen: the window shows the section with the place the note starts at, forwards and backwards;
    other knobs and the closed window show nothing of it, and a frame without a picture costs next to nothing."""
    e = Edit(payload, flash, ("mono",))
    e.box.set_sample(500)
    e.dev.run(2.5)
    count = [0, 0]
    uc = e.dev.m.uc
    hooks = [uc.hook_add(unicorn.UC_HOOK_CODE, lambda *_: count.__setitem__(0, count[0] + 1), begin=spec.CODE_AT, end=spec.CODE_END - 1),
             uc.hook_add(unicorn.UC_HOOK_CODE, lambda *_: count.__setitem__(1, count[1] + 1), begin=spec.HOOK, end=spec.HOOK)]
    e.dev.run(1)
    for h in hooks:
        uc.hook_del(h)
    idle = (e.view(), count[0] / max(count[1], 1))
    start, end, _ = e.bodies[500].points
    e.dev.m.send([2, hc.OSC_KNOB, 0, 20, 0])
    e.finish()                              # the peaks of the section, for the windows below
    seen, titles = [], set()
    for knob in (100, 180):                 # forwards, backwards
        e.dev.m.send([2, hc.OSC_KNOB, 0, knob, 0])
        e.dev.run(0.5)
        value = e.dev.read(e.box.record(0) + 11, 1)[0]
        view = e.view()
        back = value >= 64
        at = start + (end - start) * (value - 63 if back else value) // 64
        points = (start, at, at) if back else (at, end, at)
        for _ in range(100):                # only a changed value keeps the window open
            if e.read_whole():
                break
            for turned in (knob + 4, knob):
                e.dev.m.send([2, hc.OSC_KNOB, 0, turned, 0])
                e.dev.run(0.1)
        done = e.read_whole()
        seen.append((value, view, done, e.compare(500, int(back), points, spec.MAIN_LAYOUT, turned=back)))
    for value in (0, 63, 64, 127):          # the widest texts of the value
        turn_osc_edit(e.dev, value)
        titles.add(title(e.dev.m.shown()))
    e.dev.run(3)
    closed = e.view()
    e.dev.m.send([2, KNOB_CUTOFF, 0, 90, 0])
    e.dev.run(0.3)
    other = e.view()
    ok = [v[1:] for v in seen] == [(5, True, 0), (5, True, 0)] and seen[0][0] < 64 <= seen[1][0]
    return [entry("sample_start_window", ok and not e.asserts(), seen),
            entry("sample_start_keeps_its_title", titles == {("SAMPLE", "START")}, sorted(titles)),
            entry("closed_and_other_windows", closed == 0 and other == 0 and not e.asserts(), dict(closed=closed, other=other)),
            entry("a_frame_without_a_picture", idle[0] == 0 and 0 < idle[1] < 80, dict(view=idle[0], instructions=idle[1]))]


class Envelope:
    """What the firmware does with ATTACK and DECAY, from its tables: a stage takes 0xFFFFFF steps at 2000 times its rate a second, an
    attack half of that, and the level is the square of the curve (docs/hintergrund/huellkurve.md)."""

    def __init__(self, dev, attack, decay, speed=1.0):
        rates = struct.unpack("<128I", dev.read(RATES[spec.BUILD], 512))
        self.dev = dev
        self.stage = [0xFFFFFF * 24 / min(max(rate, 0x8B), 0x5B6DB6) for rate in rates]     # in frames of 48 kHz
        self.rise, self.fall = speed * self.stage[attack] / 2, speed * self.stage[decay]

    def level(self, frames):
        if frames < self.rise:
            return (self.curve(frames / self.rise, 5) / 65535) ** 2
        part = (frames - self.rise) / self.fall
        return 0 if part >= 1 else (1 - self.curve(part, 1) / 65535) ** 2

    def curve(self, part, which):
        return self.dev.call(spec.CURVE, int(part * 65536), which) & 0xFFFF


def turn_decay(dev, value):
    """The knob to `value` with the window open: only a changed value opens it."""
    for raw in (2 * ((value + 10) % 128), 2 * value):
        dev.m.send([2, KNOB_DECAY, 0, raw, 0])
        dev.run(0.1)
    dev.run(0.2)


def tone_picture(dev, attack, decay):
    """An oscillator's envelope: a column stands for the time a value of DECAY takes, all 128 over the width."""
    envelope = Envelope(dev, attack, decay)
    level = [envelope.level(envelope.stage[c * 8 // 7]) for c in range(COLUMNS)]
    return drawn([(-32767, 32767)] * COLUMNS, [-1, COLUMNS, -1], None, spec.MAIN_LAYOUT, level)


def case_decay_tone(payload, flash):
    """DECAY on an oscillator, red and blue: with AMP EG the envelope as a block, without it the firmware's window."""
    if spec.BUILD == "synth":
        e = Synth(payload, flash)
        record = e.record
    else:
        e = Edit(payload, flash, ("mono",))
        record = e.box.record(0)
        e.dev.m.uc.mem_write(record + 8, struct.pack("<H", 1))
    seen, titles = [], set()
    for attack, value in ((0, 20), (0, 64), (70, 64), (0, 110), (0, 127)):
        e.dev.m.uc.mem_write(record + ATTACK, bytes([attack]))
        e.dev.m.uc.mem_write(record + AMP_EG, b"\1")
        turn_decay(e.dev, value)
        shown, view = e.dev.m.shown(), e.view()
        titles.add(title(shown))
        seen.append((value, e.dev.read(record + DECAY, 1)[0], view, differs(shown, tone_picture(e.dev, attack, value), spec.MAIN_LAYOUT)))
    e.dev.m.uc.mem_write(record + AMP_EG, b"\0")
    turn_decay(e.dev, 64)
    off = e.view()
    ok = all(value == read and view == 6 and wrong <= PIXELS for value, read, view, wrong in seen)
    return [entry("decay_of_an_oscillator", ok and not e.asserts(), seen),
            entry("decay_keeps_its_title", titles == {("DECAY", "RELEASE")}, sorted(titles)),
            entry("decay_of_an_oscillator_without_amp_eg_keeps_the_window", off == 0 and not e.asserts(), off)]


class Decay(Edit):
    """A part with the sample in slot 500 or 503 on the main screen, its record written as the knobs would."""

    def __init__(self, payload, flash, name):
        super().__init__(payload, flash, (name,))
        self.slot, = self.bodies
        self.sample = self.bodies[self.slot]
        self.box.set_sample(self.slot)
        self.dev.run(3)
        self.row = self.dev.call(spec.PHYSICAL, self.dev.call(spec.SAMPLE_INDEX, self.slot))
        data = bank(self.bodies)
        self.period, = struct.unpack_from("<H", data, sc.esli_of(data, self.slot) + 34)
        turn_decay(self.dev, 30)
        self.finish()
        ram, record = self.dev.read(PATTERNS, PATTERNS_SIZE), self.dev.read(self.box.record(0), 26)
        self.records = [PATTERNS + at for at in range(0, len(ram), 2) if ram.startswith(record, at)]     # the display's and the sound's
        # While a frame is worked out, POINTS holds the sample's own points for a moment: only what it ends with is shown.
        self.points_shown = self.dev.read(POINTS, 12)
        self.dev.m.uc.hook_add(unicorn.UC_HOOK_CODE, self.frame_done, begin=spec.FLUSH, end=spec.FLUSH)

    def frame_done(self, *_):
        self.points_shown = self.dev.read(POINTS, 12)

    def put(self, one_shot, amp_eg, osc_edit=0, attack=0, pitch=0, tune=0):
        uc, flag = self.dev.m.uc, spec.PLAY + 16 * self.row + 14
        if self.dev.read(flag, 1)[0] != one_shot:
            uc.mem_write(flag, bytes([one_shot]))
            self.box.set_sample(self.slot)          # the part takes the flag over with its sample
        uc.mem_write(spec.PLAY + 16 * self.row + 12, struct.pack("b", tune))
        for at, value in ((OSC_EDIT, osc_edit), (ATTACK, attack), (AMP_EG, amp_eg), (OSC_PITCH, pitch & 0xFF)):
            for record in self.records:
                uc.mem_write(record + at, bytes([value]))
        self.pitch, = struct.unpack("<h", self.dev.read(spec.PITCH + 2 * pitch, 2))
        self.speed = 2 ** ((NOTE * 256 + self.pitch + tune * 256 - self.period) / 3072)     # measured in paint_osc_dsp_cases.py
        start, end, _ = self.sample.points
        self.back = osc_edit >= 64
        self.note = start + (end - start) * (osc_edit - 63 if self.back else osc_edit) // 64

    def shown_points(self):
        return struct.unpack("<3i", self.points_shown)

    def heard(self, frames):
        """The first and the last frame of the picture of a note that goes on for `frames`: half of the sample, 11 sixteenths or all of
        it, from the note's start on where that much is left. suits() tells the three apart."""
        start, end, _ = self.sample.points
        whole = end - start
        room = whole if frames > whole // 2 else whole // 2 + (whole // 8 + whole // 16 if frames > whole // 4 else 0)
        if self.back:
            first = max(self.note - room, start)
            return first, first + room
        last = min(self.note + room, end)
        return last - room, last

    def left(self):
        return self.note - self.sample.points[0] if self.back else self.sample.points[1] - self.note


def saw(p):
    return 2 * ((p + 0.5) % 1) - 1


def square(p):
    return 1 if p % 1 < 0.5 else -1


def triangle(p):
    return 1 - 4 * abs((p + 0.25) % 1 - 0.5)


def sine(p):
    return math.sin(2 * math.pi * p)


def osc_shape(wave, value, second, semitones):
    """What the DSP makes of an oscillator, as a function of the phase in turns (docs/hintergrund/oszillator-wellen.md), or None for
    the noises. `value` and `second` are the two numbers of its entry, `semitones` the firmware's table of pitches."""
    e = max(value, 0) / 127
    base = (saw, square, triangle, sine)[(wave - 9) & 3]
    ratio = lambda v: 2 ** (semitones[64 + max(-63, min(63, v))] / 3072)  # noqa: E731
    bent = lambda f, amount, r: lambda p: f(p + amount * sine(r * p))  # noqa: E731
    late = (lambda p: saw(p + 0.5)) if base is saw else base            # the DSP starts these saws at their lowest value
    if wave == 1:
        return lambda p: (saw(p) + saw(p + e / 2)) / 2
    if wave == 2:
        return lambda p: 1 if p % 1 < min(0.5 + e / 2, 255 / 256) else -1
    if wave == 3:
        return lambda p: triangle((1 + 2 * e) * triangle(p) / 4)
    if wave == 4:
        return lambda p: sine(p + e * e * sine(p + 0.5))
    if 9 <= wave <= 0xC:
        return lambda p: (base(p) + base(ratio(value) * p)) / 2
    if 0xD <= wave <= 0x10:
        return lambda p: sum(base(p + (n - 2) * value / 1024) for n in range(5)) / 5
    if 0x11 <= wave <= 0x14:
        return lambda p: late(2 ** (value / 32) * (p % 1))
    if 0x15 <= wave <= 0x18:
        octave = 1 if base is saw else 2
        return lambda p: -base(p / octave) * base(ratio(value) * p / octave + 0.25)
    if 0x19 <= wave <= 0x1C:
        return bent(late, 30 * e * e / ratio(second), ratio(second))
    if 0x1D <= wave <= 0x20:
        r = min(second, 32) if second > 0 else 0.5
        return bent(late, 30 * e * e / r, r)
    if wave == 0x22:
        return lambda p: 1 if p % 1 < (0.75 if value > 7 else (value + 1) / 16) else -1
    if wave == 0x23:                        # OSC EDIT clears bits of a triangle with few steps
        return lambda p: math.copysign((-int(abs(triangle(p)) * 32767) & ~(value * 258 | 0x7FF)) / 32767, triangle(p))
    if wave == 0x24:
        return lambda p: (triangle(p) + triangle(value * p) / value) / 2
    return None


def osc_peaks(shape, wave):
    """Two turns of it over the picture, the lowest and the highest value of every column."""
    values = [shape(2 * i / (8 * COLUMNS)) for i in range(-4 * COLUMNS, 8 * COLUMNS)]
    if wave in (0x22, 0x23):                # through a high pass, which has a turn to settle
        out, before = 0, 0
        for i, v in enumerate(values):
            out, before = 0.98385 * (out + (v - before) / 2), v
            values[i] = out
    peaks = []
    for c in range(COLUMNS):
        at = 4 * COLUMNS + 8 * c
        part = [math.floor(32767 * v) for v in values[at - (c > 0):at + 8]]
        peaks.append((min(part), max(part)))
    return peaks


def alike(a, b):
    """The correlation of two lists of peaks, 1 for the same wave at any height."""
    a, b = ([v for pair in peaks for v in pair] for peaks in (a, b))
    mean_a, mean_b = sum(a) / len(a), sum(b) / len(b)
    a, b = [v - mean_a for v in a], [v - mean_b for v in b]
    return sum(x * y for x, y in zip(a, b)) / math.sqrt(sum(x * x for x in a) * sum(y * y for y in b))


def turn_osc_edit(dev, value):
    """The knob to `value` with the window open: only a changed value opens it."""
    for raw in (2 * ((value + 10) % 128), 2 * value):
        dev.m.send([2, hc.OSC_KNOB, 0, raw, 0])
        dev.run(0.1)
    dev.run(0.1)


def case_osc_wave(payload, flash):
    """OSC EDIT on every wave of the build, red and blue: the window shows it as the DSP makes it, a noise's picture changes with the
    value too. It is calculated once a value, without a read from the DSP. Audio In keeps the firmware's window."""
    if spec.BUILD == "synth":
        e = Synth(payload, flash)
        record, table, slots = e.record, spec.SYNTH_OSC_TABLE, spec.SYNTH_OSC_SLOTS
    else:
        e = Edit(payload, flash, ("mono",))
        record, table, slots = e.box.record(0), spec.OSC_TABLE, spec.OSC_SLOTS
    dev, uc = e.dev, e.dev.m.uc
    entries = dev.read(dev.u32(table), 32 * slots)
    first = {}                              # a slot of every wave
    for slot in range(slots):
        wave, = struct.unpack_from("<H", entries, 32 * slot + 0x12)
        if 0 < wave < 50 and entries[32 * slot]:
            first.setdefault(wave, slot)
    semitones = struct.unpack("<128h", dev.read(spec.PITCH - 128, 256))
    shapes, reads = [], []                  # (ns, the oscillator's slot and OSC EDIT) of every calculation
    shape_at = spec.build_code()[2]["sw_shape"]
    uc.hook_add(unicorn.UC_HOOK_CODE, lambda *_: shapes.append((dev.m.time_ns, dev.read(record + 8, OSC_EDIT - 7).hex())), None, shape_at, shape_at)
    if spec.BUILD != "synth":
        uc.hook_add(unicorn.UC_HOOK_CODE, lambda *_: reads.append(dev.m.time_ns), None, spec.DSP_READ, spec.DSP_READ)
    seen, noises, audio, titles = [], {}, [], set()
    for wave, slot in sorted(first.items()):
        uc.mem_write(record + 8, struct.pack("<H", slot))
        low, high, value, turned = struct.unpack_from("<bbbB", entries, 32 * slot + 0x16)
        second, second_turned = struct.unpack_from("<bB", entries, 32 * slot + 0x1C)
        for edit in (0, 50, 127):
            turn_osc_edit(dev, edit)
            if wave > 0x24:
                audio.append(e.view())
                continue
            titles.add(title(dev.m.shown()))
            scaled = low + ((2 * edit + 1) * (high - low + 1) >> 8)
            shape = osc_shape(wave, scaled if turned else value, scaled if second_turned else second, semitones)
            if not shape:
                noises.setdefault(wave, set()).add(bytes(dev.m.shown()[3 * 128:4 * 128]))       # rows of the wave without the number
            words = struct.unpack(f"<{2 * COLUMNS}h", dev.read(WAVE, 4 * COLUMNS))
            peaks = list(zip(words[::2], words[1::2]))
            full = 32767 if 0xD <= wave <= 0x10 else 1024       # a unison is drawn with the height it has left
            pixels = differs(dev.m.shown(), drawn(peaks, [-1, COLUMNS, -1], None, spec.MAIN_LAYOUT, loudest=full), spec.MAIN_LAYOUT)
            seen.append((hex(wave), slot, edit, e.view(), pixels, round(alike(peaks, osc_peaks(shape, wave)), 3) if shape else 1))
    wrong = [v for v in seen if v[3] != 5 or v[4] or v[5] < ALIKE]
    # The case swaps the oscillator under the open window, which may show the new one with the old value first. Within 20 us it is unicorn's
    # second sight of the same call.
    again = [b for a, b in zip(shapes, shapes[1:], strict=False) if a[1] == b[1] and b[0] - a[0] > 20000]
    return [entry("osc_edit_shows_the_wave", len(first) > 30 and not wrong and not e.asserts(), wrong or seen),
            entry("osc_edit_keeps_its_title", titles == {("OSC", "EDIT")}, sorted(titles)),
            entry("osc_edit_of_a_noise", len(noises) == 5 and all(len(v) == 3 for v in noises.values()), {hex(k): len(v) for k, v in noises.items()}),
            entry("osc_edit_calculates_a_value_once", len(shapes) >= len(seen) and not again and not reads,
                  dict(shapes=len(shapes), again=again[:5], reads=len(reads), values=2 * len(seen))),
            entry("osc_edit_of_audio_in_keeps_the_window", audio and not any(audio), audio)]


def case_decay_gate(payload, flash):
    """DECAY with AMP EG off, "Gate Time:": the line stands where a one shot's sound ends, forwards and backwards, at another pitch
    and in the DSP model, and the section stays in the sample; a gate that ends behind the sample, one without an end and a looped sample have none."""
    d = Decay(payload, flash, "mono")
    start, end, _ = d.sample.points
    seen = []
    for value, put in ((40, {}), (55, {}), (50, dict(osc_edit=100)), (45, dict(osc_edit=20)), (55, dict(pitch=-40)), (50, dict(tune=7))):
        d.put(1, 0, **put)
        turn_decay(d.dev, value)
        envelope = Envelope(d.dev, 2, value, d.speed)
        frames = envelope.rise + envelope.fall
        gate = d.note - frames if d.back else d.note + frames
        points = d.shown_points()
        line = points[0 if d.back else 1]
        d.finish()
        wrong = d.compare(d.slot, 0 if d.back else 1, points, spec.MAIN_LAYOUT, turned=d.back, heard=d.heard(abs(line - d.note)))
        seen.append((value, put, d.view(), round(gate), line, points[2] == d.note, wrong))
    ok = all(view == 6 and abs(gate - line) < 60 and start < line < end and note and wrong == 0 for _, _, view, gate, line, note, wrong in seen)
    out = [entry("gate_line", ok and not d.asserts(), seen),
           entry("gate_time_keeps_its_title", title(d.dev.m.shown()) == ("GATE", "TIME"), title(d.dev.m.shown()))]
    seen = []
    for value, put in ((75, {}), (90, {}), (75, dict(osc_edit=110)), (90, dict(osc_edit=110)), (126, {}), (126, dict(osc_edit=127))):
        d.put(1, 0, **put)
        turn_decay(d.dev, value)
        envelope = Envelope(d.dev, 2, value, d.speed)
        frames = envelope.rise + envelope.fall
        d.finish()
        points = (start, d.note, d.note) if d.back else (d.note, end, d.note)
        wrong = d.compare(d.slot, None, points, spec.MAIN_LAYOUT, turned=d.back, heard=d.heard(frames))
        seen.append((value, put, d.view(), round(frames), d.left(), wrong))
    out.append(entry("no_gate_line_behind_the_sample", all(view == 6 and frames > left and wrong == 0 for _, _, view, frames, left, wrong in seen)
                     and not d.asserts(), seen))
    seen = []
    for value, one_shot in ((127, 1), (40, 0)):
        d.put(one_shot, 0)
        turn_decay(d.dev, value)
        seen.append((value, one_shot, d.view(), d.compare(d.slot, None, (start, end, start), spec.MAIN_LAYOUT)))
    out.append(entry("no_gate_line_when_the_sample_sounds_whole", all(v[2:] == (6, 0) for v in seen) and not d.asserts(), seen))
    sliced, seen = spec.META + 0x45C * d.row + 0x458, []
    for slices in (4, 0):                   # a slice's place is up to the step that plays it
        d.dev.m.uc.mem_write(sliced, bytes([slices]))
        turn_decay(d.dev, 45)
        view = d.view()
        d.dev.m.send([2, hc.OSC_KNOB, 0, 20 + slices, 0])
        d.dev.run(0.3)
        seen.append((slices, view, d.view()))
    out.append(entry("sliced_sample_keeps_the_window", seen == [(4, 0, 0), (0, 6, 5)] and not d.asserts(), seen))

    d.put(1, 0)
    turn_decay(d.dev, 45)
    line = d.shown_points()[1]
    kept, levels = d.dsp.set_param, []

    def heard(place, value, *more):
        if place == d.dsp.part_base + LEVEL:
            levels.append((d.dev.m.time_ns, value))
        return kept(place, value, *more)
    d.dsp.set_param = heard
    d.dev.m.send([4, 0, 0, 100, 1])
    d.dev.run(2)
    d.dsp.set_param = kept
    d.dev.m.send([4, 0, 0, 0, 0])
    loud = max((v for _, v in levels), default=0)
    first = next((t for t, v in levels if v), 0)
    last = max((t for t, v in levels if v == loud), default=0)
    sounds = (last - first) / 1e9 * 48000 * d.speed
    out.append(entry("gate_line_is_where_the_note_ends", loud and abs(sounds - (line - start)) < 0.02 * (line - start) and not d.asserts(),
                     dict(line=line - start, sounds=round(sounds), levels=len(levels))))
    return out


def case_decay_level(payload, flash):
    """DECAY with AMP EG on: the wave of a one shot and of a looped sample at the level the envelope has there, in SAMPLE START's window
    too; turned without a stop it reads nothing from the DSP."""
    d = Decay(payload, flash, "mono")
    start, end, _ = d.sample.points
    seen = []
    for value, put in ((90, {}), (110, {}), (100, dict(osc_edit=20)), (110, dict(osc_edit=110)), (100, dict(attack=90)), (110, dict(pitch=-40)),
                       (30, {}), (12, {}), (30, dict(osc_edit=110))):
        d.put(1, 1, **put)
        turn_decay(d.dev, value)
        d.finish()
        envelope = Envelope(d.dev, put.get("attack", 0), value, d.speed)
        points = (start, d.note, d.note) if d.back else (d.note, end, d.note)
        heard = d.heard(int(envelope.rise + envelope.fall * 5 / 16))
        wrong, plain = (d.compare(d.slot, None, points, spec.MAIN_LAYOUT, level=level, turned=d.back, heard=heard) for level in (envelope.level, None))
        seen.append((value, put, d.view(), wrong, plain, heard))
    ok = all(view == 6 and wrong <= PIXELS < plain for _, _, view, wrong, plain, _ in seen)
    out = [entry("decay_of_a_one_shot", ok and not d.asserts(), seen)]
    seen = []
    for value, put in ((20, {}), (90, {}), (127, dict(osc_edit=30))):
        d.put(0, 1, **put)
        turn_decay(d.dev, value)
        d.finish()
        envelope = Envelope(d.dev, 0, value, d.speed)
        heard = d.heard(int(envelope.rise + envelope.fall * 5 / 16))
        seen.append((value, put, d.view(), d.compare(d.slot, None, (d.note, end, d.note), spec.MAIN_LAYOUT, level=envelope.level, heard=heard)))
    out.append(entry("decay_of_a_loop", all(view == 6 and wrong <= PIXELS for _, _, view, wrong in seen) and not d.asserts(), seen))
    seen = []
    for value, osc_edit in ((13, 13), (61, 0), (61, 30), (90, 114), (61, 127)):
        d.put(1, 1, osc_edit=osc_edit)
        for record in d.records:
            d.dev.m.uc.mem_write(record + DECAY, bytes([value]))
        turn_osc_edit(d.dev, osc_edit)
        d.finish(2)
        envelope = Envelope(d.dev, 0, value, d.speed)
        points = (start, d.note, d.note) if d.back else (d.note, end, d.note)
        wrong, plain = (d.compare(d.slot, int(d.back), points, spec.MAIN_LAYOUT, level=level, turned=d.back, heard=(start, end))
                        for level in (envelope.level, None))
        seen.append((value, osc_edit, d.view(), wrong, plain))
    out.append(entry("sample_start_with_amp_eg", all(view == 5 and wrong <= PIXELS < plain for _, _, view, wrong, plain in seen) and not d.asserts(), seen))
    d.put(1, 1)
    turn_decay(d.dev, 30)
    d.finish()
    pictures = set()
    count = Counter(d)
    for n in range(40):
        d.dev.m.send([2, KNOB_DECAY, 0, 60 + 4 * n, 0])
        d.dev.run(0.05)
        pictures.add(bytes(d.dev.m.shown()[256:640]))
    frames = count.close()
    out.append(entry("turning_decay_reads_nothing", d.view() == 6 and len(frames) > 40 and sum(frames) == 0 and len(pictures) > 20 and not d.asserts(),
                     dict(view=d.view(), frames=len(frames), reads=sum(frames), pictures=len(pictures))))
    return out


def case_kill_switch(payload, flash):
    """EXIT held at power-on: the firmware's page, and the patch's memory stays as the image has it."""
    e = Edit(payload, flash, ("mono",), held=spec.KILL_SWITCH)
    e.open(500)
    page = e.page()
    e.dev.run(0.5)
    state = e.dev.read(spec.STATE, spec.STATE_SIZE)
    return [entry("kill_switch", e.screen() == sc.PAGES_SCREEN and state == b"\xff" * spec.STATE_SIZE and not e.asserts(),
                  dict(screen=e.screen(), page=page, untouched=state == b"\xff" * spec.STATE_SIZE))]


GROUPS = [case_pages, case_kinds, case_reversed, case_long, case_steady, case_turning, case_far_points, case_absent, case_main, case_kill_switch, case_decay_gate, case_decay_level, case_decay_tone, case_osc_wave]
SYNTH_GROUPS = [case_decay_tone, case_osc_wave]


def group_entries(payload, flash, i):
    """check.py entries of case group i; each boots its own device, so they can run side by side."""
    if not has_hooks(payload) or synthaddr.is_synth(payload) and GROUPS[i] not in SYNTH_GROUPS:
        return []
    return GROUPS[i](payload, flash)


def cases_task(i):
    """group_entries in a worker (parallel.py)."""
    return group_entries(parallel.shared["payload"], parallel.shared["flash"], i)


def main():
    lifetime.load_gate()
    lifetime.exit_with_parent()
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--vsb", required=True, type=Path)
    p.add_argument("--flash", type=Path, nargs="+")
    p.add_argument("--only", help="comma-separated group names (case_pages, ...)")
    a = p.parse_args()
    payload = a.vsb.read_bytes()[0x100:]
    if not has_hooks(payload):
        print("no sample-wave hook in this copy")
        return 1
    flash = load_flash(a.flash) if a.flash else None
    result = [e for i, g in enumerate(GROUPS) if not a.only or g.__name__ in a.only.split(",") for e in group_entries(payload, flash, i)]
    print(json.dumps(result, indent=1, ensure_ascii=False))
    return 0 if all(e["ok"] for e in result) else 1


if __name__ == "__main__":
    sys.exit(main())
