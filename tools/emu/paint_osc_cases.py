# SPDX-License-Identifier: GPL-2.0-only
"""Emulator cases of DRAW WAVE (tools/patch/script_paint_osc.s, script_paint_render.s, the reference tools/patch/paint_osc.py).

Sample 499 (index 498) holds one loop of 512 samples, DRAWN WAVE. Checked: the start loads it (name, metadata, the voice's
slot lookup, the default sine in the DSP memory as the reference renders it); EXIT held at power-on and a user sample on 498
in e2sSample.all leave the slot to the firmware; SHIFT held with the selected part on 498 shows the wave on the main screen
and a touch paints it into the pattern (points 0x3B04.. and 0x3B82.., header 0x3B03), none of it reaching the firmware,
the DSP memory then holding the render of the drawn points; releasing SHIFT gives the firmware screen back; SHIFT with
another part selected, or a touch without SHIFT, stays the firmware's; the SHIFT LED blinks while the selected part plays
498; WRITE keeps the points and a new start renders them; EXIT + pad leaves the wave, loading the pattern again brings the
stored one back; SAMPLE EDIT's slot test hides 499; IMPORT SAMPLE's destination steps over 499 and 500; OSC EDIT on a part playing 498
shows WAVE BRIGHT with 1 to 32 harmonics, the DSP memory holds the render with that many and the voice ignores it as a start
point, another sample keeps the firmware's window; SHIFT + TAP on 498 rolls a random wave (header 1, a new one each press, also when Timer3 reads the same at both presses) that the
firmware never sees, while TAP alone and SHIFT + TAP on another sample stay the firmware's; the picture carries the hint "TAP: RANDOM".
A position before the TOUCHPAD key, or positions with no key, paint as well, and the Master FX (touch byte, X/Y, DSP) sees none of
it; a touch that began without SHIFT keeps the firmware's to its release.
What Korg's DSP makes of the loop (pitch, the loop seam, the sound while painting) is in paint_osc_dsp_cases.py.

    tools/emu/.venv/bin/python tools/emu/paint_osc_cases.py --vsb PATCHED.VSB [--flash FLASH.BIN]
"""
import argparse
import json
import struct
import sys
from pathlib import Path

from unicorn import UC_HOOK_CODE
from unicorn.arm_const import UC_ARM_REG_R0, UC_ARM_REG_R4, UC_ARM_REG_SP

ROOT = Path(getattr(sys, "_MEIPASS", "") or Path(__file__).resolve().parents[2])
sys.path.insert(0, str(ROOT / "tools" / "patch"))
sys.path.insert(0, str(Path(__file__).parent))
import egg_sample  # noqa: E402
import ht_osc_cases as hc  # noqa: E402
import import_slots_cases as isc  # noqa: E402
import menu_cases as mc  # noqa: E402
import paint_osc  # noqa: E402
import pswitch_cases  # noqa: E402
from dsp_model import DspModel  # noqa: E402
from machine import load_flash  # noqa: E402
from mfx_cases import PATTERN_SLOTS, DspLog  # noqa: E402
from splash_cases import Dev  # noqa: E402
import lifetime  # noqa: E402
import parallel  # noqa: E402

SLOT = 498
PAINT = mc.script_hooks.PAINT
PO_STATE, PO_DSP_AT, PO_SHOWN = 0, 4, 8
HEAD, LOW, HIGH = 0x3B03, 0x3B04, 0x3B42      # the pattern block's bytes: header, points 0 to 63, points 64 to 127 at HIGH + k
META = 0xC036AD88
ROW_OF = 0xC004E2F0
CURSOR, NATIVE_FREE = 0xC00F9C80, 0xC004E218     # the DSP allocation pointer, Korg's free count (DSP limit minus it)
QUEUE_PUT, QUEUE_PUT_END = 0xC0070978, 0xC00709BC     # Korg's event queue: (queue, event) at the end of it, from reading the end to its return
TOUCHPAD, SHIFT, SHIFT_LED, MASTER_FX = 0x22, 0x0A, 10, 6
STROKE = ((100, 100), (400, 500), (900, 900), (600, 200))     # raw touchpad X, Y
OVER = ((50, 1000), (1000, 20))                                # a second stroke over the whole width
EXIT = 0x0D
TAP = 0x03
OSC_KNOB = 9
SAMPLE_DIAL = 1                                                # the OSC dial (fx_level_cases.SAMPLE_ENCODER)
TITLE_TEXT, VALUE_TEXT = 0xC008A1CC, 0xC008A1F8                # after the parameter window's title and value calls: r0 the text
VOICE_OSC = 0xC0099914                                         # the voice setup past its OSC EDIT byte: [r4 + 0x3E] start/reverse
BRIGHT_TITLES = ("WAVE BRIGHT", "HELLIGKEIT")                  # data/lang/de/blech.json str_po_bright
WAVE_ROWS = 55                                                 # paint_picture: rows 0 to 54 for the wave, the hint below
SAMPLE_TEST = 0xC007DEAC
MFX_BYTES = (61, 62, 63)                                       # the pattern's Master FX number and its X/Y
MFX_TOUCH = 60                                                 # the pattern's Master FX touch flag, 1 while the firmware holds a touch
TIM12 = 0x01F0D010                                             # Timer3's counter, the seed of the random wave


def entry(name, ok, detail):
    return {"id": f"paint-osc:{name}", "ok": bool(ok), "detail": str(detail)}


def has_paint(payload):
    """True when the import selector calls egg_pick (the egg-sample patch with DRAW WAVE) and the runtime carries the record of
    DRAWN WAVE (paint_template)."""
    word = struct.unpack_from("<I", payload, egg_sample.PICK_SITE - 0xC0000000)[0]
    return word >> 24 == 0xEB and b"DRAWN WAVE" in payload


def state(dev):
    return dev.read(PAINT + PO_STATE, 1)[0]


def meta(dev):
    """(loaded byte, DSP byte address, PCM bytes) of the slot's metadata row."""
    wave = struct.unpack_from("<H", dev.read(hc.NAMES + SLOT * 32 + 0x12, 2))[0]
    row = META + 0x45C * dev.call(ROW_OF, wave - 50)
    return dev.read(row + 11, 1)[0], dev.u32(row), dev.u32(row + 4)


def block(box):
    return box.dev.u32(hc.PATTERN_IN_RAM) + 4


def points(raw):
    """The 128 points of a pattern block (bytes from 0 to at least HIGH + 128)."""
    return [raw[LOW + k] if k < 64 else raw[HIGH + k] for k in range(128)]


def played(raw):
    """The points the pattern plays: its own once drawn (header 1), else the default sine."""
    return points(raw) if raw[HEAD] == 1 else paint_osc.default_points()


def live_points(box):
    return points(box.dev.read(block(box), 0x4000))


def stroke_points(start):
    """The points after STROKE over `start`, as paint_input sets them: each position its point, the points between two
    positions on the straight line (integer steps from the left one)."""
    out = list(start)
    last = None
    for x, y in STROKE:
        k, v = min(x >> 3, 127), min(y >> 2, 255)
        lk, lv = last if last else (k, v)
        if lk == k:
            out[k] = v
        else:
            (a, va), (b, vb) = sorted(((lk, lv), (k, v)))
            for p in range(a, b + 1):
                step = (p - a) * abs(vb - va) // (b - a)
                out[p] = va + step if vb >= va else va - step
        last = (k, v)
    return out


def picture(pts):
    """The wave part of the frame buffer paint_picture draws (pages 0 to 6): per point a column from the row of the point before
    to its own, 255 at the top, rows 0 to 54."""
    fb = bytearray(896)
    before = None
    for x, p in enumerate(pts):
        row = (255 - p) * WAVE_ROWS >> 8
        before = row if before is None else before
        for y in range(min(row, before), max(row, before) + 1):
            fb[(y // 8) * 128 + x] |= 1 << (y % 8)
        before = row
    return bytes(fb)


def shows(fb, pts):
    """The screen is the picture of `pts` with the hint in the bottom page."""
    return fb[:896] == picture(pts) and any(fb[896:])


def tap(dev):
    dev.m.press(TAP, True)
    dev.run(0.2)
    dev.m.press(TAP, False)
    dev.run(0.4)


def texts(dev):
    """Records the texts the parameter window draws: {"title": [...], "value": [...]}."""
    seen = {"title": [], "value": []}

    def hook(uc, addr, size, key):
        raw = bytes(uc.mem_read(uc.reg_read(UC_ARM_REG_R0), 16))
        seen[key].append(raw.split(b"\0")[0].decode("latin-1"))
    dev.m.uc.hook_add(UC_HOOK_CODE, hook, "title", TITLE_TEXT, TITLE_TEXT)
    dev.m.uc.hook_add(UC_HOOK_CODE, hook, "value", VALUE_TEXT, VALUE_TEXT)
    return seen


def touch(dev, positions=STROKE):
    dev.m.send([0, TOUCHPAD, 1, 0, 0])
    dev.run(0.05)
    for x, y in positions:
        dev.m.send([5, x >> 8, x & 255, y >> 8, y & 255])
        dev.run(0.08)
    dev.m.send([0, TOUCHPAD, 0, 0, 0])
    dev.run(0.4)


def foreign_transfers(log, wave_at):
    """DSP transfers that are not the writes of the wave's PCM."""
    return [(hex(c), hex(a)) for c, a, _ in log.changes() if a != wave_at]


def ready(payload, flash, part_slot=SLOT, part=0):
    """A start without a card, MASTER FX on, part `part` on `part_slot`."""
    box = hc.Box(payload, flash)
    mc.keep_awake(box.dev)
    box.dev.m.uc.mem_write(box.record(part) + 8, struct.pack("<H", part_slot))
    box.dev.press(MASTER_FX, 0.4)
    box.dev.run(0.5)
    return box


def lost_events(dev):
    """Records the events Korg's queue loses: its put has no lock, so a task that puts one while another task is inside the put
    takes the same place (the 40 ms tick against a step of the start, which then never goes on). -> [time in ms]"""
    lost, inside = [], {}

    def put(uc, addr, size, _):
        queue, sp = uc.reg_read(UC_ARM_REG_R0), uc.reg_read(UC_ARM_REG_SP)
        if addr == QUEUE_PUT_END:
            inside.pop(queue, None)
        elif inside.setdefault(queue, sp) != sp:      # the same task again is a run slice that ended here
            lost.append(round(dev.m.time_ns / 1e6, 1))
    for at in (QUEUE_PUT, QUEUE_PUT_END):
        dev.m.uc.hook_add(UC_HOOK_CODE, put, None, at, at)
    return lost


def modelled(payload, flash):
    """A start without a card that the DSP model sees from power-on (a kept snapshot would hold no model state): (box, model).
    A start in which Korg's queue loses an event is done again with other run slices, so the tick meets the start elsewhere."""
    for step in (10, 0.005, 0.003, 0.007):
        box = hc.Box.__new__(hc.Box)
        box.dev = Dev(payload, flash, 0, adapter=True)
        dsp = DspModel.attach(box.dev.m)
        lost = lost_events(box.dev)
        while box.dev.m.time_ns < 1e9 and step < 1:
            box.dev.m.run_until(box.dev.m.time_ns / 1e9 + step)
        box.dev.run(10)
        if not lost:
            break
    return box, dsp


def case_load(payload, flash):
    """No card: the start loads DRAWN WAVE onto 498, the DSP memory holds the default sine as the reference renders it."""
    box, dsp = modelled(payload, flash)
    loaded, at, size = meta(box.dev)
    want = paint_osc.render(paint_osc.default_points())
    got = dsp.samples(at, paint_osc.SAMPLES)
    return [entry("start-laedt-498", state(box.dev) == 1 and box.name(SLOT) == "DRAWN WAVE" and loaded == 1 and size == 1024
                  and box.dev.u32(PAINT + PO_DSP_AT) == at and box.dev.call(hc.VOICE_SLOT, SLOT) != 0,
                  f"state {state(box.dev)}, name {box.name(SLOT)!r}, loaded {loaded}, DSP {at:#x} ({size} bytes), "
                  f"PO_DSP_AT {box.dev.u32(PAINT + PO_DSP_AT):#x}, voice {box.dev.call(hc.VOICE_SLOT, SLOT):#x}"),
            entry("start-fester-platz", at == mc.script_hooks.DRAWN_WAVE_AT and box.dev.u32(CURSOR) <= at
                  and box.dev.call(NATIVE_FREE) == at - box.dev.u32(CURSOR),
                  f"DSP {at:#x}, the top 1024 bytes; allocation pointer {box.dev.u32(CURSOR):#x}, Korg's free count ends at the place"),
            entry("start-sinus-im-dsp", got == want, f"{sum(a != b for a, b in zip(got, want))} of 512 samples differ, peak {max(map(abs, got))}"),
            entry("start-497-bleibt-leer", box.name(497) == "Sample498" and box.dev.call(hc.VOICE_SLOT, 497) == 0, box.name(497)),
            entry("start-keine-assertion", not box.dev.m.asserts, box.dev.m.asserts)]


def case_kill(payload, flash):
    """EXIT held at power-on: 498 stays the firmware's empty slot."""
    box = hc.Box(payload, flash, held=hc.spec.KILL_SWITCH)
    return [entry("exit-laesst-498-leer", state(box.dev) != 1 and box.name(SLOT) == "Sample499" and box.dev.call(hc.VOICE_SLOT, SLOT) == 0,
                  f"state {state(box.dev)}, name {box.name(SLOT)!r}")]


def case_user_sample(payload, flash):
    """A user sample on 498 in e2sSample.all wins: it loads, DRAW WAVE stays off, SHIFT + touch stays the firmware's."""
    box = hc.Box(payload, flash, data=hc.bank([SLOT] + list(hc.USERS)))
    box.dev.m.uc.mem_write(box.record(0) + 8, struct.pack("<H", SLOT))
    box.dev.press(MASTER_FX, 0.4)
    before = box.dev.read(block(box), 0x4000)
    box.dev.m.press(SHIFT, True)
    box.dev.run(0.3)
    touch(box.dev)
    box.dev.m.press(SHIFT, False)
    box.dev.run(0.4)
    after = box.dev.read(block(box), 0x4000)
    return [entry("nutzer-sample-gewinnt", state(box.dev) == 2 and box.name(SLOT) == hc.name_of(SLOT) and box.name(500) == hc.name_of(500),
                  f"state {state(box.dev)}, 498 {box.name(SLOT)!r}, 500 {box.name(500)!r}"),
            entry("nutzer-sample-touch-zur-firmware", after[HEAD] == before[HEAD] and any(before[i] != after[i] for i in MFX_BYTES[1:]),
                  f"header {after[HEAD]}, MFX X/Y {before[62:64].hex()} -> {after[62:64].hex()}")]


def case_paint(payload, flash):
    """SHIFT held, part 1 on 498: the picture stands, a touch paints, the firmware sees none of it, the DSP gets the render."""
    box = ready(payload, flash)
    dev = box.dev
    fb0 = dev.fb()
    before = dev.read(block(box), 0x4000)
    start = played(before)
    dsp = DspModel.attach(dev.m)
    log = DspLog(dev.m)
    dev.m.press(SHIFT, True)
    dev.run(0.3)
    shown = (dev.read(PAINT + PO_SHOWN, 1)[0], shows(dev.fb(), start))
    touch(dev)
    drawn = live_points(box)
    want = stroke_points(start)
    held = shows(dev.fb(), drawn)
    dev.m.press(SHIFT, False)
    dev.run(0.5)
    after = dev.read(block(box), 0x4000)
    at = dev.u32(PAINT + PO_DSP_AT)
    got = dsp.samples(at, paint_osc.SAMPLES)
    pcm = paint_osc.render(want)
    return [entry("shift-zeigt-welle", shown == (1, True) and start == paint_osc.default_points(), f"shown {shown}"),
            entry("touch-malt", after[HEAD] == 1 and drawn == want,
                  f"header {after[HEAD]}, {sum(a != b for a, b in zip(drawn, want))} points differ, 12..14 {drawn[12:15]}, 112 {drawn[112]}"),
            entry("bild-folgt-dem-malen", held, "the picture is the drawn points while SHIFT is held"),
            entry("firmware-sieht-nichts", all(after[i] == before[i] for i in (MFX_TOUCH, *MFX_BYTES)) and not foreign_transfers(log, at),
                  f"MFX bytes {before[60:64].hex()} -> {after[60:64].hex()}, other DSP transfers {foreign_transfers(log, at)[:4]}"),
            entry("dsp-hat-gemalte-welle", got == pcm, f"{sum(a != b for a, b in zip(got, pcm))} of 512 samples differ"),
            entry("shift-los-firmware-bild", dev.read(PAINT + PO_SHOWN, 1)[0] == 0 and dev.fb() == fb0,
                  f"shown {dev.read(PAINT + PO_SHOWN, 1)[0]}, {sum(a != b for a, b in zip(dev.fb(), fb0))} bytes differ from before"),
            entry("malen-keine-assertion", not dev.m.asserts, dev.m.asserts)]


def case_firmware_touch(payload, flash):
    """SHIFT with part 1 on another sample, and a touch without SHIFT on 498: both go to the firmware (Master FX X/Y)."""
    out = []
    for name, slot, shift in (("anderer-part-mit-shift", 0, True), ("ohne-shift", SLOT, False)):
        box = ready(payload, flash, part_slot=slot)
        before = box.dev.read(block(box), 0x4000)
        if shift:
            box.dev.m.press(SHIFT, True)
            box.dev.run(0.3)
        shown = box.dev.read(PAINT + PO_SHOWN, 1)[0]
        touch(box.dev)
        box.dev.m.press(SHIFT, False)
        box.dev.run(0.4)
        after = box.dev.read(block(box), 0x4000)
        out.append(entry(name, shown == 0 and after[HEAD] == before[HEAD] and points(after) == points(before)
                         and any(before[i] != after[i] for i in MFX_BYTES[1:]),
                         f"shown {shown}, header {after[HEAD]}, MFX X/Y {before[62:64].hex()} -> {after[62:64].hex()}"))
    return out


def gesture(dev, steps):
    """Panel messages one after the other: "shift"/"unshift", "on"/"off" (the TOUCHPAD key) or an (x, y) position."""
    for step in steps:
        if step in ("shift", "unshift"):
            dev.m.press(SHIFT, step == "shift")
        elif step in ("on", "off"):
            dev.m.send([0, TOUCHPAD, 1 if step == "on" else 0, 0, 0])
        else:
            x, y = step
            dev.m.send([5, x >> 8, x & 255, y >> 8, y & 255])
        dev.run(0.08)
    dev.run(0.4)


def case_touch_order(payload, flash):
    """Part 1 on 498, the touch messages in other orders than TOUCHPAD key first: a position before the key, positions with no
    key at all (SHIFT held) paint the stroke, the Master FX sees none of it and is not left touched; a touch that began without
    SHIFT stays the firmware's to its release, SHIFT pressed during it changes nothing and the Master FX lets go."""
    out = []
    for name, steps in (("position-vor-taste", ["shift", STROKE[0], "on", *STROKE[1:], "off", "unshift"]),
                        ("ohne-taste", ["shift", *STROKE, "off", "unshift"])):
        box = ready(payload, flash)
        dev = box.dev
        before = dev.read(block(box), 0x4000)
        log = DspLog(dev.m)
        gesture(dev, steps)
        after = dev.read(block(box), 0x4000)
        at = dev.u32(PAINT + PO_DSP_AT)
        drawn, want = points(after), stroke_points(played(before))
        out.append(entry(f"{name}-malt", after[HEAD] == 1 and drawn == want,
                         f"header {after[HEAD]}, {sum(a != b for a, b in zip(drawn, want))} points differ"))
        out.append(entry(f"{name}-mfx-unberuehrt", all(after[i] == before[i] for i in (MFX_TOUCH, *MFX_BYTES))
                         and not foreign_transfers(log, at),
                         f"MFX bytes {before[60:64].hex()} -> {after[60:64].hex()}, other DSP transfers {foreign_transfers(log, at)[:4]}"))
    box = ready(payload, flash)
    dev = box.dev
    before = dev.read(block(box), 0x4000)
    gesture(dev, ["on", STROKE[0], "shift", *STROKE[1:], "off", "unshift"])
    after = dev.read(block(box), 0x4000)
    out.append(entry("shift-waehrend-firmware-touch", after[HEAD] == before[HEAD] and points(after) == points(before)
                     and after[MFX_TOUCH] == 0 and any(before[i] != after[i] for i in MFX_BYTES[1:]),
                     f"header {after[HEAD]}, MFX bytes {before[60:64].hex()} -> {after[60:64].hex()}"))
    return out


def case_selected_part(payload, flash):
    """Part 2 on 498, pad 2 pressed (part 2 selected): SHIFT + touch paints; with part 1 selected again it does not."""
    box = ready(payload, flash, part=1)
    dev = box.dev
    dev.m.send([0x04, 1, 0, 100, 1])
    dev.run(0.1)
    dev.m.send([0x04, 1, 0, 0, 0])
    dev.run(0.5)
    selected = dev.u32(0xC06B2428)
    dev.m.press(SHIFT, True)
    dev.run(0.3)
    shown = dev.read(PAINT + PO_SHOWN, 1)[0]
    dev.m.press(SHIFT, False)
    dev.run(0.3)
    dev.m.send([0x04, 0, 0, 100, 1])
    dev.run(0.1)
    dev.m.send([0x04, 0, 0, 0, 0])
    dev.run(0.5)
    dev.m.press(SHIFT, True)
    dev.run(0.3)
    other = dev.read(PAINT + PO_SHOWN, 1)[0]
    dev.m.press(SHIFT, False)
    dev.run(0.3)
    return [entry("gewaehlter-part-zaehlt", selected == 1 and shown == 1 and other == 0,
                  f"selected part {selected}, picture with part 2 {shown}, with part 1 {other}")]


def case_led(payload, flash):
    """The SHIFT LED blinks while the selected part plays 498, and stays dark when it plays another sample."""
    out = []
    for name, slot in (("led-blinkt-auf-498", SLOT), ("led-aus-sonst", 0)):
        box = ready(payload, flash, part_slot=slot)
        seen = []
        for _ in range(40):
            box.dev.run(0.05)
            seen.append(box.dev.m.leds.get(SHIFT_LED, 0))
        ons = sum(1 for a, b in zip(seen, seen[1:]) if not a and b)
        ok = (ons >= 2 and max(seen) == 255) if slot == SLOT else max(seen) == 0
        out.append(entry(name, ok, f"{ons} times on in 2 s, levels {sorted(set(seen))}"))
    return out


def case_write(payload, flash):
    """Painted, then WRITE: the stored pattern holds the points, and a new start renders them into the DSP memory."""
    box = ready(payload, flash)
    dev = box.dev
    dev.m.press(SHIFT, True)
    dev.run(0.3)
    touch(dev)
    dev.m.press(SHIFT, False)
    dev.run(2.0)
    drawn = live_points(box)
    mc.press(dev, "write", wait=0.6)
    mc.press(dev, "write", wait=3.0)
    stored = bytes(dev.m.flash.mem[PATTERN_SLOTS:PATTERN_SLOTS + 0x4000])
    again, dsp = modelled(payload, bytes(dev.m.flash.mem))
    got = dsp.samples(again.dev.u32(PAINT + PO_DSP_AT), paint_osc.SAMPLES)
    return [entry("write-speichert-punkte", stored[HEAD] == 1 and points(stored) == drawn, f"header {stored[HEAD]}"),
            entry("neustart-rendert-punkte", live_points(again) == drawn and got == paint_osc.render(drawn),
                  f"{sum(a != b for a, b in zip(got, paint_osc.render(drawn)))} of 512 samples differ")]


def case_reset(payload, flash):
    """Part 1 on 498 and a wave stored with WRITE, then painted over: EXIT + pad 1 (the BLECH shortcut, part bytes 2 to 0x2F from
    the stored pattern) keeps part 1 on 498 and leaves the wave as painted, since the wave belongs to the pattern, not to a part;
    loading the pattern again (PATTERN CONFIRM off, the wheel one away and back, stopped) gives the stored wave back, in the
    pattern and in the DSP memory."""
    box = ready(payload, flash)
    dev = box.dev
    dsp = DspModel.attach(dev.m)
    dev.m.press(SHIFT, True)
    dev.run(0.3)
    touch(dev)
    dev.m.press(SHIFT, False)
    dev.run(1.0)
    stored = live_points(box)
    mc.press(dev, "write", wait=0.6)
    mc.press(dev, "write", wait=3.0)
    dev.m.press(SHIFT, True)
    dev.run(0.3)
    touch(dev, OVER)
    dev.m.press(SHIFT, False)
    dev.run(1.0)
    drawn = live_points(box)
    dev.m.press(EXIT, True)
    dev.run(0.2)
    dev.m.send([4, 0, 0, 100, 1])
    dev.run(0.1)
    dev.m.send([4, 0, 0, 0, 0])
    dev.run(0.3)
    dev.m.press(EXIT, False)
    dev.run(1.0)
    after_pad = live_points(box), box.sample(0)
    dev.m.uc.mem_write(pswitch_cases.spec.PS_SETTING, struct.pack("<I", 0))    # PATTERN CONFIRM off: the wheel loads at once
    for step in (1, -1):
        dev.turn(step)
        dev.run(2.5)
    back = live_points(box)
    got = dsp.samples(dev.u32(PAINT + PO_DSP_AT), paint_osc.SAMPLES)
    return [entry("exit-pad-laesst-die-welle", drawn != stored and after_pad == (drawn, SLOT),
                  f"painted over the stored wave {drawn != stored}; after EXIT + pad 1: wave as painted {after_pad[0] == drawn}, "
                  f"part 1 on {after_pad[1]}"),
            entry("neu-laden-holt-die-gespeicherte-welle", back == stored and got == paint_osc.render(stored) and not dev.m.asserts,
                  f"pattern {back == stored}, DSP {sum(a != b for a, b in zip(got, paint_osc.render(stored)))} of 512 samples differ")]


def case_sample_edit(payload, flash):
    """SAMPLE EDIT never shows DRAWN WAVE: the firmware's slot test (0xC007DEAC, SELECT SAMPLE and SAMPLE EDIT's dial step by
    it) says 498 holds no sample, while the firmware's own test past the hook says it does."""
    box = ready(payload, flash)
    dev = box.dev
    model = dev.call(0xC0035AD8)
    ours = dev.call(SAMPLE_TEST, model, SLOT)
    firmware = dev.call(SAMPLE_TEST + 4, model, SLOT << 16)
    return [entry("sample-edit-versteckt-499", state(dev) == 1 and ours == 0 and firmware == 1 and not dev.m.asserts,
                  f"state {state(dev)}, slot test of 498 {ours}, the firmware's own {firmware}")]


def case_import_pick(payload, flash):
    """IMPORT SAMPLE's destination never shows 499 (DRAW WAVE's) or 500 (the egg's sample): one detent at a time from 495 up to
    504 and back down passes the same numbers both ways, 498 and 501 next to each other; a fast turn over them (two or three
    detents in one message) lands on 501 going up and on 498 going down."""
    dev = isc.boot(payload, flash, isc.card())
    isc.destination_screen(dev)
    reached = isc.step_to(dev, 495)
    up = [isc.dest(dev)]
    while up[-1] < 504 and len(up) < 12:
        dev.turn(1, 0.1)
        up.append(isc.dest(dev))
    down = [up[-1]]
    while down[-1] > 495 and len(down) < 12:
        dev.turn(-1, 0.1)
        down.append(isc.dest(dev))
    fast = []
    for start, delta, want in ((497, 2, 501), (497, 3, 501), (498, 2, 501), (502, -2, 498), (502, -3, 498), (501, -2, 498)):
        isc.step_to(dev, start)
        dev.turn(delta, 0.2)
        fast.append((start, delta, isc.dest(dev), want))
    want_up = [495, 496, 497, 498, 501, 502, 503, 504]
    return [entry("import-ueberspringt-499-500", reached and up == want_up and down == want_up[::-1] and not dev.m.asserts,
                  f"up {up}, down {down}"),
            entry("import-schneller-dreh", all(got == want for _, _, got, want in fast) and not dev.m.asserts,
                  f"(from, detents, landed, wanted) {fast}")]


def case_osc_edit(payload, flash):
    """OSC EDIT on part 1 playing 498: the window says WAVE BRIGHT and 1 to 32, the loop keeps that many harmonics, the voice
    starts at 0 forward (the firmware's sample start, REV from 65 on, left 498 silent); on another sample the window stays the
    firmware's."""
    box = ready(payload, flash, part_slot=SLOT + 1)
    dev = box.dev
    dev.m.send([1, SAMPLE_DIAL, 0, 0xFF, 0])                     # one down with the OSC dial: the sound engine gets 498 too
    dev.run(0.5)
    dsp = DspModel.attach(dev.m)
    seen = texts(dev)
    dev.m.send([2, OSC_KNOB, 0, 130, 0])
    dev.run(1.0)
    value = dev.read(box.record(0) + 11, 1)[0]
    want = paint_osc.bright(value)
    pts = played(dev.read(block(box), 0x4000))
    got = dsp.samples(dev.u32(PAINT + PO_DSP_AT), paint_osc.SAMPLES)
    pcm = paint_osc.render(pts, want)
    starts = []
    dev.m.uc.hook_add(UC_HOOK_CODE, lambda uc, addr, size, _: starts.append(uc.mem_read(uc.reg_read(UC_ARM_REG_R4) + 0x3E, 1)[0]),
                      None, VOICE_OSC, VOICE_OSC)
    dev.m.send([4, 0, 0, 100, 1])
    dev.run(0.1)
    dev.m.send([4, 0, 0, 0, 0])
    dev.run(0.3)
    other = ready(payload, flash, part_slot=0)
    theirs = texts(other.dev)
    other.dev.m.send([2, OSC_KNOB, 0, 130, 0])
    other.dev.run(1.0)
    return [entry("osc-edit-zeigt-helligkeit", seen["title"][-1:] and seen["title"][-1] in BRIGHT_TITLES
                  and seen["value"][-1:] == [str(want)] and 1 <= want < 32,
                  f"OSC EDIT {value}: title {seen['title'][-1:]}, value {seen['value'][-1:]}, want {want}"),
            entry("osc-edit-filtert-obertoene", got == pcm and pcm != paint_osc.render(pts),
                  f"{sum(a != b for a, b in zip(got, pcm))} of 512 samples differ from {want} harmonics"),
            entry("osc-edit-kein-startpunkt", box.sample(0) == SLOT and starts and not any(starts),
                  f"part 1 on {box.sample(0)}, the voice's start/reverse byte at pad 1 {starts} (OSC EDIT {value} would set it on a sample)"),
            entry("osc-edit-anderes-sample-firmware", theirs["title"] and theirs["title"][-1] not in BRIGHT_TITLES
                  and not other.dev.m.asserts and not dev.m.asserts, f"title {theirs['title'][-1:]}")]


def timer3_held(dev, value=0x1234567):
    """Every load of Timer3's counter by the runtime's code (ldr rd, [rn] with rn holding TIM12) gives `value`, as if each press
    came at the same Timer3 reading; the firmware's own reads keep the running counter. -> the hook, for hook_del."""
    pending = {}   # the address behind a load -> its rd: a slice that ends at the load calls the hook for it twice, and an interrupt can run code in between

    def hook(uc, addr, size, _):
        if addr in pending:
            uc.reg_write(UC_ARM_REG_R0 + pending.pop(addr), value)
        word = struct.unpack("<I", bytes(uc.mem_read(addr, 4)))[0]
        rn, rd = word >> 16 & 15, word >> 12 & 15
        if word & 0x0FFF0FFF == 0x05900000 and max(rn, rd) <= 12 and uc.reg_read(UC_ARM_REG_R0 + rn) == TIM12:
            pending[addr + 4] = rd
    return dev.m.uc.hook_add(UC_HOOK_CODE, hook, None, mc.script_hooks.MORE3_START, mc.script_hooks.MORE3_END)


def case_random(payload, flash):
    """SHIFT held, part 1 on 498, TAP: a random wave (header 1), a different one at the next press, the DSP gets its render, the
    firmware sees none of it; TAP alone, and SHIFT + TAP with part 1 on another sample, stay the firmware's."""
    box = ready(payload, flash)
    dev = box.dev
    fb0 = dev.fb()
    dsp = DspModel.attach(dev.m)
    log = DspLog(dev.m)
    before = dev.read(block(box), 0x4000)
    dev.m.press(SHIFT, True)
    dev.run(0.3)
    tap(dev)
    first = live_points(box)
    pic = shows(dev.fb(), first)
    tap(dev)
    second = live_points(box)
    dev.m.press(SHIFT, False)
    dev.run(0.5)
    after = dev.read(block(box), 0x4000)
    at = dev.u32(PAINT + PO_DSP_AT)
    got = dsp.samples(at, paint_osc.SAMPLES)
    dev.m.press(SHIFT, True)
    dev.run(0.3)
    held = timer3_held(dev)
    tap(dev)
    third = live_points(box)
    tap(dev)
    fourth = live_points(box)
    dev.m.uc.hook_del(held)
    dev.m.press(SHIFT, False)
    dev.run(0.5)
    out = [entry("shift-tap-wuerfelt", after[HEAD] == 1 and first != played(before) and second != first and points(after) == second,
                 f"header {after[HEAD]}, first {first[:6]}, second {second[:6]}"),
           entry("shift-tap-gleicher-timer-neue-welle", len({tuple(second), tuple(third), tuple(fourth)}) == 3,
                 f"Timer3 held at one value: third {third[:6]}, fourth {fourth[:6]}"),
           entry("shift-tap-bild", pic, "the picture shows the random wave and the hint"),
           entry("shift-tap-dsp", got == paint_osc.render(second), f"{sum(a != b for a, b in zip(got, paint_osc.render(second)))} differ"),
           entry("shift-tap-firmware-sieht-nichts", dev.fb() == fb0 and not foreign_transfers(log, at) and not dev.m.asserts,
                 f"{sum(a != b for a, b in zip(dev.fb(), fb0))} screen bytes differ, other DSP transfers {foreign_transfers(log, at)[:4]}")]
    for name, slot, shift in (("tap-ohne-shift-firmware", SLOT, False), ("shift-tap-anderes-sample-firmware", 0, True)):
        box = ready(payload, flash, part_slot=slot)
        before = box.dev.read(block(box), 0x4000)
        fb = box.dev.fb()
        box.dev.m.press(SHIFT, shift)
        box.dev.run(0.3)
        tap(box.dev)
        changed = box.dev.fb() != fb
        box.dev.m.press(SHIFT, False)
        box.dev.run(0.4)
        after = box.dev.read(block(box), 0x4000)
        out.append(entry(name, after[HEAD] == before[HEAD] and points(after) == points(before) and (changed or not shift),
                         f"header {after[HEAD]}, points kept {points(after) == points(before)}, screen changed {changed}"))
    return out


GROUPS = (case_load, case_kill, case_user_sample, case_paint, case_firmware_touch, case_selected_part, case_led, case_write,
          case_reset, case_sample_edit, case_import_pick, case_osc_edit, case_random, case_touch_order)


def group_entries(payload, flash, i):
    return GROUPS[i](payload, flash)


def cases_task(i):
    """group_entries in a worker (parallel.py)."""
    return group_entries(parallel.shared["payload"], parallel.shared["flash"], i)


def cases(payload, flash=None):
    return [e for i in range(len(GROUPS)) for e in group_entries(payload, flash, i)]


def main():
    lifetime.load_gate()
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--vsb", required=True, type=Path)
    p.add_argument("--flash", type=Path, nargs="+")
    p.add_argument("--only", help="comma-separated group names (case_load, ...)")
    a = p.parse_args()
    payload = a.vsb.read_bytes()[0x100:]
    flash = load_flash(a.flash) if a.flash else None
    groups = [g for g in GROUPS if not a.only or g.__name__ in a.only.split(",")]
    result = [e for g in groups for e in g(payload, flash)]
    print(json.dumps(result, indent=1, ensure_ascii=False))
    sys.exit(0 if all(e["ok"] for e in result) else 1)


if __name__ == "__main__":
    main()
