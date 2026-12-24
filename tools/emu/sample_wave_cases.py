# SPDX-License-Identifier: GPL-2.0-or-later
"""Emulator cases of the sample-wave patch (tools/patch/sample_wave.py, docs/messungen/2026-12-24-sample-wellenform.md).

The DSP model holds the PCM the start loads, so the firmware's own DSP read gives the patch the samples of the file. What the
display shows is compared, pixel by pixel, with a picture this file computes from the same PCM and the points: START, END and LOOP
of SAMPLE EDIT with a mono, a stereo, a very short and a very long sample, right after a point moved and once every peak was read;
the SAMPLE START window of the main screen forwards and backwards. While a point is turned nothing is read from the DSP, and points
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
from dsp_model import DspModel  # noqa: E402
from machine import load_flash  # noqa: E402
from splash_cases import SWITCH_SCREEN  # noqa: E402

IMAGE = 0xC0000000
COLUMNS, LEFT = 112, 8
VIEW, FIRST, SPAN, STILL = (spec.STATE + at for at in (0, 20, 52, 56))              # sample_wave.s
OVERVIEW, DETAIL = spec.STATE + 0x70, spec.STATE + 0x88                             # six words each: L_FIRST, L_SPAN, L_CELL, L_STRIDE, L_ORDER, L_NEXT
START, END, LOOP = 2, 3, 4      # SE_PAGE
KNOB_CUTOFF = 0
READS, CHUNK, STAND = 8, 2048, 5    # sample_wave.s: reads a frame, bytes a read, the frames a section stands still before it is read
CELLS, DETAIL_CELLS = 2048, 1024    # sample_wave.s: the most cells of the whole sample and of a section
SLOTS = {500: "mono", 501: "stereo", 502: "short", 503: "long"}


def has_hooks(payload):
    """True when the frame function's last step goes to the patch's code."""
    if synthaddr.is_synth(payload):
        return False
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
        sample, detail = (struct.unpack("<6I", self.dev.read(at, 24)) for at in (OVERVIEW, DETAIL))
        return self.view() != 0 and self.dev.u32(STILL) >= STAND and sample[5] >= sample[4] and (detail[1] == 0 or detail[5] >= detail[4])

    def finish(self, seconds=20.0):
        """Until every peak of the picture was read."""
        for _ in range(int(seconds / 0.2)):
            self.dev.run(0.2)
            if self.read_whole():
                self.dev.run(0.1)
                return True
        return False

    def frame_points(self):
        start, end, loop = self.points()[:3]
        return start, end, loop

    def compare(self, slot, marker, points, layout, number=None, orig=False):
        """Pixels of the display that are not as the reference has them."""
        want = picture(self.bodies[slot], marker, points, layout, number, orig)
        return differs(self.dev.m.shown(), want, layout)


def section(start, end, frames):
    """The section the picture shows: START to END with a 16th on either side, its ends on steps shorter than a column."""
    length = max(end - start, 0)
    margin, step = length // 16 + 2, 1
    while length >= step * 256:
        step *= 2
    first = max((start - margin) // step * step, 0)
    last = min(-(-(end + margin) // step) * step, frames)
    return (first, last - first) if last > first else (0, frames)


def picture(sample, marker, points, layout, number, orig):
    """The rows of the display's columns as the patch has to draw them: a list of 128 columns, bit 0 the top row."""
    _, _, _, _, top, half, text = layout
    first, span = section(points[0], points[1], sample.frames)
    if number is None:              # the main screen: its section comes from the stored points, not from OSC EDIT
        first, span = section(sample.points[0], sample.points[1], sample.frames)
    at = [first + c * (span // COLUMNS) + c * (span % COLUMNS) // COLUMNS for c in range(COLUMNS + 1)]
    base, cell = 0, sample.cell(sample.frames, CELLS)
    if cell > 1 and span // COLUMNS < 2 * cell:
        base = first // 16 * 16
        cell = sample.cell(span + first - base, DETAIL_CELLS)
    peaks = [sample.peaks(at[c], max(at[c + 1], at[c] + 1), base, cell) for c in range(COLUMNS)]
    gain = (half << 20) // max(1024, *(max(high, -low) for low, high in peaks))
    marks = [min((p - first) * COLUMNS // span, COLUMNS - 1) for p in points]
    full = (2 << 2 * half) - 1
    columns = [0] * 128
    for c, (low, high) in enumerate(peaks):
        upper = max(half - (high * gain >> 20), 0)
        lower = min(half - (low * gain >> 20), 2 * half)
        bits = (2 << lower) - (1 << upper)
        if not marks[0] <= c <= marks[1]:
            bits &= 0xAAAAAAAA if c & 1 else 0x55555555
        if c in marks:
            bits = 0x33333333
        if c == marks[marker]:
            bits = full
        elif abs(c - marks[marker]) == 1:
            bits = 0
        columns[LEFT + c] = (bits & full) << top
    if number is not None:
        put(columns, LEFT, text, ("START", "END", "LOOP")[marker])
        put(columns, LEFT + COLUMNS - 5 - 6 * (len(str(number)) - 1), text, str(number))
        if orig:
            put(columns, LEFT + 34, text, "ORIG")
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
            entry("few_reads_a_frame", counts and max(counts) <= READS, counts[:12]),
            entry("moved_end_shows_its_peaks_at_once", points[1] == 150000 and moved == 0, dict(points=points, wrong=moved))]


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
    seen = []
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
        seen.append((value, view, done, e.compare(500, int(back), points, spec.MAIN_LAYOUT)))
    e.dev.run(3)
    closed = e.view()
    e.dev.m.send([2, KNOB_CUTOFF, 0, 90, 0])
    e.dev.run(0.3)
    other = e.view()
    ok = [v[1:] for v in seen] == [(5, True, 0), (5, True, 0)] and seen[0][0] < 64 <= seen[1][0]
    return [entry("sample_start_window", ok and not e.asserts(), seen),
            entry("closed_and_other_windows", closed == 0 and other == 0 and not e.asserts(), dict(closed=closed, other=other)),
            entry("a_frame_without_a_picture", idle[0] == 0 and 0 < idle[1] < 80, dict(view=idle[0], instructions=idle[1]))]


def case_kill_switch(payload, flash):
    """EXIT held at power-on: the firmware's page, and the patch's memory stays as the image has it."""
    e = Edit(payload, flash, ("mono",), held=spec.KILL_SWITCH)
    e.open(500)
    page = e.page()
    e.dev.run(0.5)
    state = e.dev.read(spec.STATE, spec.STATE_SIZE)
    return [entry("kill_switch", e.screen() == sc.PAGES_SCREEN and state == b"\xff" * spec.STATE_SIZE and not e.asserts(),
                  dict(screen=e.screen(), page=page, untouched=state == b"\xff" * spec.STATE_SIZE))]


GROUPS = [case_pages, case_kinds, case_long, case_turning, case_far_points, case_absent, case_main, case_kill_switch]


def group_entries(payload, flash, i):
    """check.py entries of case group i; each boots its own device, so they can run side by side."""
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
    groups = [g for g in GROUPS if not a.only or g.__name__ in a.only.split(",")]
    result = [e for g in groups for e in g(payload, flash)]
    print(json.dumps(result, indent=1, ensure_ascii=False))
    return 0 if all(e["ok"] for e in result) else 1


if __name__ == "__main__":
    sys.exit(main())
