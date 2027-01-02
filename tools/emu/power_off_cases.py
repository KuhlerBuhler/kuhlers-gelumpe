# SPDX-License-Identifier: GPL-2.0-only
"""Emulator checks for the Blechy power-off patch (tools/patch/power_off.py,
docs/messungen/2026-10-15-blechy-power-off.md).

check.py runs `cases` on every patched copy that carries the hook: switching the device off shows the sad Blechy
and his line instead of the firmware's box, the picture is there from the first display frame and stays until the
power is gone, with EXIT held at power-on the firmware's own box is what shows, the device switches off at the same
moment as without the patch, and the save writes exactly what it wrote before: the same flash commands with the same
data and the same card writes, compared with the same copy with the hooks put back (`reverted`).

The emergency exit's runs press the real key (GPIO 7.15, not the panel's 06 01) while EXPORT ALL PATTERN writes to a card
that stops answering: held 8 s the device goes dark and off without the save, held 3 s nothing happens, and it never
fires while the flash is written (SOFTWARE UPDATE with the key held, and each guard of the code held back on its own).

The user's own animation (OWN_RUNS, KORG/blechtribe/Media/poweroff.blla) plays once in the time its byte 15 names, at most
PLAY_MAX_MS, right with DISPLAY INVERT ON and OFF; without the card, with a broken file, after a swap to a card without it and
with its Blechy flag Blechy shows, with its no-picture flag the firmware's box. The save is the same as with the hooks put back.

    tools/emu/.venv/bin/python tools/emu/power_off_cases.py cases --patched NEW.VSB [--flash dump.bin]
    tools/emu/.venv/bin/python tools/emu/power_off_cases.py shots --patched NEW.VSB --png-dir DIR [--flash dump.bin]
"""

import argparse
import hashlib
import json
import struct
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "patch"))

import unicorn  # noqa: E402
import bootcache  # noqa: E402
import card_error_cases  # noqa: E402
import sdcard  # noqa: E402
import synth_update_probe  # noqa: E402
import update_guard_cases  # noqa: E402
import menu_cases  # noqa: E402
import load_bar  # noqa: E402
import loadbar_cases  # noqa: E402
import loading_anim  # noqa: E402
import sysex_cases  # noqa: E402
import synthaddr  # noqa: E402
import power_off as spec  # noqa: E402
from machine import load_flash, pin  # noqa: E402
from sdcard import MemoryMedium, SDCard  # noqa: E402
from splash_cases import Dev, user_flash  # noqa: E402
import lifetime  # noqa: E402
import parallel  # noqa: E402

HEADER = 0x100
IMAGE = 0xC0000000
KILL = spec.KILL_SWITCH
POWER_KEY = [6, 1, 0, 0, 0]
GLOBALS = 0xC0691324     # pointer to the Global settings, +0x29 is Power Save (0 to 2; docs/hintergrund/skript-laufzeit.md, 4.3)
POWER_SAVE = 0x29
LIMIT_S = 3.0           # the device is off after 1 s; mains power ignores the key and has to be left running that long
STEP_S = 0.005
RUNS = ["plain", "plain_stock", "edit", "edit_stock", "exit", "exit_stock", "mains", "blechy", "unplug"]
EMERGENCY_RUNS = ["key_normal", "key_normal_stock", "stall_short", "stall_no_response", "stall_read_timeout", "stall_busy",
                  "stall_busy_stock", "stall_guards", "update_hold"]
OWN_RUNS = ["own", "own_stock", "own_invert_off", "own_short", "own_flag_blechy", "own_flag_off", "own_broken", "own_cut", "own_no_card",
            "own_late", "own_swapped", "own_usb"]
OWN_PATH = "/KORG/blechtribe/Media/poweroff.blla"
OWN_PICTURES = 21
KEY = pin(7, 15)        # the power key, low while held
COMMAND = {"hacktribe": 0xC033E708, "synth": 0xC033E908}     # pointer to CommandTask's state, +0x10 its busy byte
DATA_UTILITY = {"hacktribe": 28, "synth": 27}                # its page in the pattern menu
# the stall starts this long after the key, so that at 8 s the driver hangs in a wait older than STUCK_MS: one data wait
# lasts 4 s (4 x 1000 ms), after a read timeout the driver waits a second time, a busy card holds every wait to its end
STALL_AFTER_KEY_S = {"no_response": 5.0, "read_timeout": 2.0, "busy": 1.0}
# stall_guards: from-to (s after the key) in which one guard is held back while the others let the exit through
GUARD_WINDOWS = {"flash_lock": (7.5, 9.0), "flash_write": (9.0, 10.5), "fresh_wait": (10.5, 12.0)}


def for_build(payload):
    """Put the patch module's places to the build of this image (the synth has its own addresses, data/synth-map/),
    and the menu's screen numbers too: the runs build their own Dev instead of menu_cases.boot, which sets them."""
    spec.use_build("synth" if synthaddr.is_synth(payload) else "hacktribe")
    menu_cases.for_build(payload)


def has_hook(payload):
    """True when the wait call of the power-off handler goes into our code."""
    for_build(payload)
    word = struct.unpack_from("<I", payload, spec.WAIT_CALL - IMAGE)[0]
    if word >> 24 != 0xEB:
        return False
    off = (word & 0xFFFFFF) | (0xFF000000 if word & 0x800000 else 0)
    return spec.CODE_AT <= spec.WAIT_CALL + 8 + (off << 2) < spec.CODE_END


def has_emergency(payload):
    """True when the busy compare of the power key count goes into the emergency exit."""
    for_build(payload)
    word = struct.unpack_from("<I", payload, spec.BUSY_SITE - IMAGE)[0]
    if word >> 24 != 0xEB:
        return False
    off = (word & 0xFFFFFF) | (0xFF000000 if word & 0x800000 else 0)
    return spec.EMERGENCY_AT <= spec.BUSY_SITE + 8 + (off << 2) < spec.EMERGENCY_END


def has_load_bar(payload):
    """True when the frame function's tail call goes into the loading animation's code (load_bar.FLUSH, on the blue its twin)."""
    for flush in (load_bar.FLUSH, synthaddr.tr(load_bar.FLUSH)):
        word = struct.unpack_from("<I", payload, flush - IMAGE)[0]
        off = (word & 0xFFFFFF) | (0xFF000000 if word & 0x800000 else 0)
        target = (flush + 8 + (off << 2)) & 0xFFFFFFFF
        if word >> 24 == 0xEA and (load_bar.CODE_AT <= target < load_bar.CODE_END or load_bar.BAR_CODE <= target < load_bar.BAR_CODE_END):
            return True
    return False


def reverted(payload):
    """The same copy with the hooks put back to the firmware's words (the wait call and the emergency exit's six sites),
    everything else of the patch left where it is."""
    out = bytearray(payload)
    struct.pack_into("<I", out, spec.WAIT_CALL - IMAGE, spec.bl_word(spec.WAIT_CALL, spec.WAIT_FUNC))
    if has_emergency(payload):
        for site, word in spec.emergency_originals():
            struct.pack_into("<I", out, site - IMAGE, word)
    return bytes(out)


def frame_of(payload):
    return bytes(payload[spec.FRAME_AT - IMAGE:spec.FRAME_AT - IMAGE + 1024])


def sequence_of(payload):
    """Every picture of the sequence (spec.sequence), with DISPLAY INVERT on and off; the first is the waving frame in the copy."""
    first = frame_of(payload)
    return {first} | {spec.sequence(ms, inv) for inv in (True, False) for ms in range(0, 1001, 5)}


def sha(data):
    return hashlib.sha256(data).hexdigest()[:16]


def traced(dev):
    """Logs of what the device writes: flash commands with their data, and card blocks. Returns (flash log, card log)."""
    flash = dev.m.flash
    medium = dev.m.mmc.card.medium if dev.m.mmc.card else MemoryMedium(bytearray(512))
    ops, card = {"erase": [], "program": hashlib.sha256(), "bytes": 0}, []
    erase, byte, write = flash.erase, flash.byte, medium.write

    def erase_(size):
        ops["erase"].append((flash.addr & ~(size - 1), size))
        return erase(size)

    def byte_(b, *now):
        if flash.cmd == 0x02 and flash.wel and len(flash.buf) >= 3:
            ops["program"].update(struct.pack("<IB", flash.addr, b))
            ops["bytes"] += 1
        return byte(b, *now)

    def write_(lba, block):
        card.append((lba, sha(bytes(block))))
        return write(lba, block)

    flash.erase, flash.byte, medium.write = erase_, byte_, write_
    return ops, card


def run_case(payload, flash, name):
    """One switch-off. `name` is one of RUNS; "_stock" is the same copy with the hook put back. Returns plain data."""
    for_build(payload)
    stock = name.endswith("_stock")
    kind = name.removesuffix("_stock")
    dev = Dev(reverted(payload) if stock else payload, flash, KILL if kind == "exit" else 0)
    m = dev.m
    m.adapter = kind in ("mains", "unplug")
    medium = MemoryMedium(menu_cases.card_image(menu_cases.CARD_FOLDER))
    m.insert_card(SDCard(medium))
    dev.run(1.5)
    if kind == "edit":      # a changed Global setting that only the switch-off saves, and the BLECH settings written to the card before
        menu_cases.goto_global(dev)
        dev.turn(-1, wait=0.2)
        dev.press("write", wait=0.6)
        menu_cases.go(dev, 1)
        dev.run(1.5)                                  # AUTO SAVE's Global save on leaving shows the firmware's window for about 1 s
        settings = dev.u32(GLOBALS) + POWER_SAVE     # changed on the main screen: AUTO SAVE saves only on leaving a page
        dev.m.uc.mem_write(settings, bytes([(dev.read(settings, 1)[0] + 1) % 3]))
    if kind == "blechy":    # the device is on the page of Blechy, built into BLECH
        menu_cases.goto_blechy(dev)
        dev.run(5.0)
        # he keeps moving, a step every 0.1 to 0.25 s: press the key right after one, so that no step of his lands before the picture
        # and counts as a frame of the box. Without this the result depends on the build's timing.
        before = dev.fb()
        for _ in range(500):
            dev.run(0.001)
            if dev.fb() != before:
                break
        dev.run(0.01)       # the step is drawn in full
    ours = frame_of(payload)
    pictures = sequence_of(payload)
    # a look can come while a display frame is half sent: the upper pages already show the next picture, the lower ones still the one
    # before (at device pace, docs/messungen/2026-11-10-emulator-geraetetakt.md). Such a frame is ours too, every page is a page of a picture.
    # The look can also come in the middle of a page: its first columns from one picture, the rest from another.
    pages = [{bytes(pic[i * 128:(i + 1) * 128]) for pic in pictures} for i in range(8)]
    torn = lambda page, i: any(page[:x] == a[:x] and any(page[x:] == b[x:] for b in pages[i]) for a in pages[i] for x in range(1, 128))
    ours_pages = lambda fb: all((page := bytes(fb[i * 128:(i + 1) * 128])) in pages[i] or torn(page, i) for i in range(8))
    if kind == "unplug":    # played on mains, the adapter pulled with batteries in, then switched off
        m.send([0x07, 0, 0, 0, 0])
        dev.run(1.0)
    dark = {}
    light_off = m.backlight.off

    def at_drop(t_ns):      # the machine darkens its model of the light when the hold falls; look at the pins just before
        dark["leds"] = sorted(k for k, v in m.leds.items() if v)
        dark["light_pins"] = [int(pin.level) for pin in m.backlight.pins] if m.backlight.pins else None
        return light_off(t_ns)
    m.backlight.off = at_drop
    ops, card = traced(dev)
    card_before = sha(bytes(medium.data))
    main = dev.fb()
    m.send(POWER_KEY)
    t0, timeline = m.time_ns, []
    while m.powered and (m.time_ns - t0) / 1e9 < LIMIT_S:
        dev.run(STEP_S)
        fb = dev.fb()
        label = "main" if fb == main else "blank" if not any(fb) else "ours" if fb in pictures or ours_pages(fb) else "fb:" + sha(fb)
        if not timeline or timeline[-1][1] != label:
            timeline.append([round((m.time_ns - t0) / 1e6, 1), label])
    box = [t for t in timeline if t[1].startswith("fb:")]
    return {
        "name": name, "powered": bool(m.powered), "off_ms": None if m.powered else round((m.time_ns - t0) / 1e6, 1),
        "timeline": timeline, "box_frames": len(box), "first_ours_ms": next((t for t, k in timeline if k == "ours"), None),
        "flash_sha": sha(user_flash(m)), "flash_erases": ops["erase"], "flash_programmed": ops["bytes"],
        "flash_program_sha": ops["program"].hexdigest()[:16], "card_changed": sha(bytes(medium.data)) != card_before, "card_writes": card,
        "ours_lit": sum(bin(b).count("1") for b in ours), "asserts": list(m.asserts),
        "leds_at_drop": dark.get("leds"), "light_at_drop": dark.get("light_pins"),
    }


def build_of(payload):
    return "synth" if synthaddr.is_synth(payload) else "hacktribe"


def in_emergency(lr):
    return spec.EMERGENCY_AT <= int(lr, 16) < spec.EMERGENCY_END


def busy_stall(m):
    """A card that takes write data and then holds DAT0 busy for good: no DATDNE after a block, no BSYDNE after an R1b answer.
    Returns its switch, a one-element list."""
    on, ctl = [False], m.mmc
    flush, command = ctl._flush, ctl._command

    def flush_():
        if not on[0]:
            return flush()
        size = ctl._block()
        while ctl.tx_lba is not None and len(ctl.tx) >= size:
            del ctl.tx[:size]
            ctl.blocks_left -= 1
            ctl.tx_lba = None

    def command_(word):
        command(word)
        if on[0] and (word >> 8) & 1:
            ctl.st0 &= ~sdcard.ST0_BSYDNE

    ctl._flush, ctl._command = flush_, command_
    return on


def hold_releases(m):
    """[(ns, return address)] of every call of the hold release from now on."""
    drops = []
    m.uc.hook_add(unicorn.UC_HOOK_CODE, lambda u, a, s, d: drops.append((m.time_ns, hex(u.reg_read(unicorn.arm_const.UC_ARM_REG_LR)))),
                  begin=spec.HOLD_OFF, end=spec.HOLD_OFF)
    m.uc.ctl_flush_tb()             # the start already ran the release: its translated block would skip the new hook
    return drops


def watched(dev):
    """Logs of the switch-off: the hold releases, the power-off handler's wait call reached, the LEDs and the light pins
    just before the hold falls, and the flash commands."""
    m = dev.m
    log = {"drops": hold_releases(m), "handler": [0]}
    m.uc.hook_add(unicorn.UC_HOOK_CODE, lambda u, a, s, d: log["handler"].__setitem__(0, log["handler"][0] + 1),
                  begin=spec.WAIT_CALL, end=spec.WAIT_CALL)
    m.uc.ctl_flush_tb()
    light_off = m.backlight.off

    def at_drop(t_ns):
        log["leds"] = sorted(k for k, v in m.leds.items() if v)
        log["light_pins"] = [int(p.level) for p in m.backlight.pins] if m.backlight.pins else None
        return light_off(t_ns)
    m.backlight.off = at_drop
    log["ops"], _ = traced(dev)
    return log


def busy_byte(dev, build):
    cmd = dev.u32(COMMAND[build])
    return dev.read(cmd + 0x10, 1)[0] if cmd else None


def export_patterns(rig, build):
    """DATA UTILITY, EXPORT ALL PATTERN, up to its "press [Enter]" line (card_error_cases.Rig.data_utility with the page per build)."""
    menu_cases.for_build(rig.payload)
    menu_cases.goto_du_function(rig.dev, 1)


LOCK_COUNT = lambda: spec.SEMAPHORES + 16 * (spec.FLASH_LOCK - 1) + 0xC    # noqa: E731


def guard_state(dev):
    """(card wait older than STUCK_MS, no flash write counted, flash lock free) as the emergency code reads them."""
    now = dev.u32(spec.TICKS)
    wait, writes = dev.u32(spec.E_STATE + spec.E_WAIT), dev.u32(spec.E_STATE + spec.E_FLASH)
    return wait not in (0, 0xFFFFFFFF) and (now - wait) & 0xFFFFFFFF >= spec.STUCK_MS, writes == 0xFFFFFFFF, dev.u32(LOCK_COUNT()) != 0


def guarded(dev, t, saved, armed_ms):
    """stall_guards: in each GUARD_WINDOWS window one guard is held back (the flash lock taken, a flash write counted, the card
    wait just begun); counts the 10 ms steps in which the two others let the exit through."""
    places = {"flash_lock": (LOCK_COUNT(), 0), "flash_write": (spec.E_STATE + spec.E_FLASH, 0xFFFFFFFE)}
    for guard, (start, end) in GUARD_WINDOWS.items():
        if guard == "fresh_wait":
            if start <= t < end:
                stuck, no_write, free = guard_state(dev)
                armed_ms[guard] += 10 if no_write and free else 0
                dev.m.uc.mem_write(spec.E_STATE + spec.E_WAIT, struct.pack("<I", dev.u32(spec.TICKS)))
            continue
        at, held = places[guard]
        if start <= t < end:
            if guard not in saved:
                saved[guard] = dev.u32(at)
                dev.m.uc.mem_write(at, struct.pack("<I", held))
            stuck, no_write, free = guard_state(dev)
            armed_ms[guard] += 10 if stuck and (free if guard == "flash_write" else no_write) else 0
        elif t >= end and saved.get(guard) is not None:
            dev.m.uc.mem_write(at, struct.pack("<I", saved[guard]))
            saved[guard] = None


def emergency_case(payload, name):
    """One run of the emergency exit (EMERGENCY_RUNS); "_stock" is the same copy with every hook put back. Returns plain data."""
    for_build(payload)
    build = build_of(payload)
    stock = name.endswith("_stock")
    kind = name.removesuffix("_stock")
    image = reverted(payload) if stock else payload
    if kind == "update_hold":
        return update_hold(image, build)
    rig = card_error_cases.Rig(image)
    dev, m = rig.dev, rig.dev.m
    rig.run(8)
    # the loading animation plays to its end over the main screen (load_bar.compose): start once it is over, on the bare main screen
    if has_load_bar(image):
        end = m.time_ns + (load_bar.HOLD_MS / 1000 + 1) * 1e9
        while dev.u32(load_bar.STATE) == 1 and m.time_ns < end:
            rig.run(0.05)
    stall = busy_stall(m)          # after the start: the boot cache pickles the machine
    m.send([0x07, 0, 0, 0, 0])      # the adapter pulled: on batteries
    rig.run(1.0)
    log = watched(dev)
    hold_s, watch_s, stall_kind, faults = 3.5, 6.0, None, []
    if kind.startswith("stall"):
        stall_kind = {"stall_short": "busy", "stall_guards": "busy"}.get(kind, kind.removeprefix("stall_"))
        export_patterns(rig, build)
        dev.press("menu", 0.5)      # the export starts
        hold_s, watch_s = {"stall_short": (3.0, 10.0), "stall_guards": (16.0, 16.0)}.get(kind, (10.0, 12.0))
    t0 = m.time_ns
    m.inputs[KEY] = 0
    busy_at_key = busy_byte(dev, build)
    armed, released, saved, guards = False, False, {}, {g: 0 for g in GUARD_WINDOWS}
    while m.powered and m.time_ns - t0 < watch_s * 1e9:
        t = (m.time_ns - t0) / 1e9
        if stall_kind and not armed and t >= STALL_AFTER_KEY_S[stall_kind]:
            armed = True
            if stall_kind == "busy":
                stall[0] = True
            else:
                faults.append(rig.card.fail(stall_kind))
        if not released and t >= hold_s:
            m.inputs[KEY] = 1
            released = True
        if kind == "stall_guards":
            guarded(dev, t, saved, guards)
        dev.run(0.01)
    drops = [(round((at - t0) / 1e6, 1), lr) for at, lr in log["drops"] if at >= t0]
    ops = log["ops"]
    return {
        "name": name, "powered": bool(m.powered), "off_ms": None if m.powered else round((m.time_ns - t0) / 1e6, 1), "drops": drops,
        "emergency": any(in_emergency(lr) for _, lr in drops), "handler": log["handler"][0], "busy_at_key": busy_at_key,
        "flash_erases": len(ops["erase"]), "flash_programmed": ops["bytes"], "leds_at_drop": log.get("leds"), "light_at_drop": log.get("light_pins"),
        "fault_hits": [f.hits for f in faults], "guard_armed_ms": guards, "asserts": list(m.asserts),
    }


def update_hold(payload, build):
    """SOFTWARE UPDATE of a whole image with the power key held 15 s from half a second after the busy byte is set (held from
    the confirm on, the normal 2 s count runs out before the command starts): the image is written and the device stays on."""
    update_guard_cases.for_build(payload)
    flash = update_guard_cases.start_flash(payload, None)
    new = update_guard_cases.whole(payload)
    files = {f"/KORG/{f}/System/SYSTEM.VSB": update_guard_cases.header(payload) + new for f in update_guard_cases.FOLDERS}
    rig = synth_update_probe.Rig(payload, flash, files, None, "po")
    m, dev = rig.m, rig.dev
    for_build(payload)
    synth_update_probe.boot_to_main(rig)
    rig.to_software_update([])
    drops = hold_releases(m)
    base = rig.flash_busy()
    t0, t_key, presses, erases_held = m.time_ns, None, 0, None
    rig.press("menu", 1.5)
    while m.powered and m.time_ns - t0 < 120e9:
        rig.run(0.25)
        b = busy_byte(dev, build)
        done = rig.flash_busy()
        if done == base and presses < 4 and m.time_ns - t0 > (2 + presses * 1.5) * 1e9:
            rig.press("menu", 1.5)
            presses += 1
        if t_key is None and b == 1:
            rig.run(0.5)
            m.inputs[KEY] = 0
            t_key = m.time_ns
        if t_key and erases_held is None and m.time_ns - t_key > 15e9:
            erases_held = rig.flash_busy()[0] - base[0]
            m.inputs[KEY] = 1
        if b == 0 and done[0] > base[0] + 100:
            rig.run(1.0)
            break
    area = bytes(m.flash.mem[synth_update_probe.FIRMWARE[0]:synth_update_probe.FIRMWARE[1]])
    drops = [(round((at - t_key) / 1e6, 1), lr) for at, lr in drops if t_key and at >= t_key]
    return {"name": "update_hold", "powered": bool(m.powered), "updated": area == new, "drops": drops, "emergency": any(in_emergency(lr) for _, lr in drops),
            "key_s": t_key and round((t_key - t0) / 1e9, 2), "erases_in_hold": erases_held, "erases": rig.flash_busy()[0] - base[0],
            "asserts": list(m.asserts)}


def judge_emergency(runs):
    """The check.py entries of the emergency exit's runs."""
    out = []

    def add(name, ok, detail):
        out.append({"id": f"power_off:emergency_{name}", "ok": bool(ok), "detail": detail})

    n, ns = runs["key_normal"], runs["key_normal_stock"]
    # Same 20 ms as switch_off_time: the device pace shifts with the code layout (5.6 ms on red when the plugin VM moved).
    add("normal_timing_unchanged", not n["powered"] and not ns["powered"] and n["drops"] and not n["emergency"] and n["handler"]
        and -20 <= n["off_ms"] - ns["off_ms"] <= 20 and not n["asserts"],
        f"the key held without a command: off after {n['off_ms']} ms, {ns['off_ms']} ms with every hook put back, released from {n['drops']}")
    short = runs["stall_short"]
    add("short_press_ignored", short["powered"] and short["busy_at_key"] == 1 and not short["drops"] and not short["asserts"],
        f"held 3 s while the export hangs on a busy card: still on {short['powered']}, hold releases {short['drops']}, busy byte at the key {short['busy_at_key']}")
    sb = runs["stall_busy_stock"]
    add("stock_ignores_the_key", sb["powered"] and sb["busy_at_key"] == 1 and not sb["drops"],
        f"with every hook put back, the key held 10 s while the export hangs: still on {sb['powered']}, hold releases {sb['drops']}")
    for kind in ("no_response", "read_timeout", "busy"):
        r = runs[f"stall_{kind}"]
        add(f"off_at_8s_{kind}", not r["powered"] and 8000 <= r["off_ms"] <= 8400 and r["emergency"] and r["handler"] == 0 and r["busy_at_key"] == 1
            and r["flash_erases"] == 0 and r["flash_programmed"] == 0 and r["leds_at_drop"] == [] and r["light_at_drop"] == [0, 0, 0] and not r["asserts"],
            f"{kind}: off after {r['off_ms']} ms, released from {r['drops']} (the emergency code: {r['emergency']}), the power-off handler's wait "
            f"reached {r['handler']} times, flash {r['flash_erases']} erases {r['flash_programmed']} bytes, LEDs {r['leds_at_drop']} and light "
            f"{r['light_at_drop']} at the drop, fault hits {r['fault_hits']}")
    g = runs["stall_guards"]
    last = max(end for _, end in GUARD_WINDOWS.values())
    first = g["drops"][0][0] if g["drops"] else None
    add("guards_hold_back", not g["powered"] and g["emergency"] and first is not None and last * 1000 <= first <= last * 1000 + 3000
        and all(ms >= 500 for ms in g["guard_armed_ms"].values()) and not g["asserts"],
        f"the flash lock taken, a flash write counted and a fresh card wait each held the exit back (ms in which the two other guards "
        f"let it through: {g['guard_armed_ms']}); released at {first} ms, the last window ends at {last * 1000:.0f} ms")
    u = runs["update_hold"]
    add("flash_write_not_cut", u["powered"] and u["updated"] and not u["drops"] and (u["erases_in_hold"] or 0) > 0 and not u["asserts"],
        f"SOFTWARE UPDATE with the key held 15 s from {u['key_s']} s: {u['erases_in_hold']} erases while held, {u['erases']} in all, "
        f"the image written {u['updated']}, still on {u['powered']}, hold releases {u['drops']}")
    return out


def own_file(tenths=0, flags=0):
    """A power-off animation of OWN_PICTURES pictures: a frame around the display and a bar that grows by 6 columns a picture."""
    edge = bytearray(1024)
    for x in range(128):
        edge[x] |= 0x01
        edge[7 * 128 + x] |= 0x80
    for page in range(8):
        edge[page * 128] = edge[page * 128 + 127] = 0xFF
    lists = [[(page * 128 + 4 + 6 * (k - 1), bytes([0x7E] * 5)) for page in (3, 4)] for k in range(1, OWN_PICTURES)]
    blob = bytearray(loadbar_cases.blla(lists, OWN_PICTURES, frame0=edge, flags=flags))
    blob[loading_anim.TENTHS_AT] = tenths
    return bytes(blob)


def own_card(blob=None):
    """A card with the BLECH folder and `blob` as the power-off animation."""
    files = dict(menu_cases.CARD_FOLDER)
    if blob is not None:
        files[OWN_PATH] = blob
    return SDCard(MemoryMedium(bytearray(menu_cases.card_image(files))))


def has_own(payload):
    """True when the copy plays the user's own animation: the section of power_off.py, the runtime that reads the file (its BLECH
    menu) and the file checks of the loading animation."""
    return payload[spec.PLAY_AT - IMAGE:spec.PLAY_AT - IMAGE + 4] != b"\xff" * 4 and menu_cases.has_menu(payload) and has_load_bar(payload)


def half_sent(fb, pictures):
    """Every page of the display is a page of one of the pictures. A look can fall into the transfer of a page: that one page
    starts as one picture and ends as another."""
    split = 0
    for at in range(0, len(fb), 128):
        page, pages = fb[at:at + 128], [pic[at:at + 128] for pic in pictures]
        if page in pages:
            continue
        split += 1
        if split > 1 or not any(page == new[:n] + old[n:] for n in range(1, 128) for new in pages if new[:n] == page[:n] for old in pages):
            return False
    return True


def own_case(payload, flash, name):
    """One switch-off with the user's own animation on the card (OWN_RUNS). Returns plain data."""
    for_build(payload)
    kind = name.removeprefix("own_") if name != "own" else "own"
    good = own_file()
    files = {"short": own_file(tenths=10), "flag_blechy": own_file(flags=loading_anim.BLECHY), "flag_off": own_file(flags=loading_anim.OFF),
             "broken": b"BLLX" + good[4:], "cut": good[:-100], "late": good, "swapped": good, "usb": None, "no_card": None}
    blob = files.get(kind, good)
    dev = Dev(reverted(payload) if kind == "stock" else payload, flash, 0)
    m = dev.m
    m.adapter = kind == "usb"           # the transfer takes longer than the battery's power save
    if kind not in ("no_card", "late"):
        m.insert_card(own_card(blob))
    dev.run(1.5)
    end = m.time_ns + 12e9              # the loading animation plays to its end over the main screen, then the file is read
    while dev.u32(load_bar.STATE) == 1 and m.time_ns < end:
        dev.run(0.05)
    dev.run(1.0)
    loaded = [dev.u32(spec.OFF_FILE)]
    if kind == "late":
        m.insert_card(own_card(blob))
        dev.run(4.0)
    elif kind == "swapped":
        m.eject_card()
        dev.run(1.0)
        loaded.append(dev.u32(spec.OFF_FILE))
        m.insert_card(own_card())
        dev.run(4.0)
    elif kind == "usb":
        model, sysex_cases.MODEL = sysex_cases.MODEL, 0x23 if synthaddr.is_synth(payload) else 0x24
        link = sysex_cases.Link(dev)
        link.find_channel()
        begin, done = link.plugin_write("poweroff", good, offset=sysex_cases.spec.FILE_MEDIA | sysex_cases.spec.FILE_BLLA)
        sysex_cases.MODEL = model
        loaded.append([begin and begin["status"], done and done["status"]])
        dev.run(2.0)
        m.adapter = False
        m.send([0x07, 0, 0, 0, 0])
        dev.run(1.0)
    elif kind == "invert_off":
        m.uc.mem_write(menu_cases.STATE + menu_cases.S_INVERT, struct.pack("<I", 0))
        dev.run(0.5)
    loaded.append(dev.u32(spec.OFF_FILE))
    flip = 0xFF if kind == "invert_off" else 0
    pictures = [bytes(b ^ flip for b in pic) for pic in loading_anim.decode(good)[0]]
    blechy = sequence_of(payload)
    dark = {}
    light_off = m.backlight.off

    def at_drop(t_ns):
        dark["leds"] = sorted(k for k, v in m.leds.items() if v)
        dark["light_pins"] = [int(pin.level) for pin in m.backlight.pins] if m.backlight.pins else None
        return light_off(t_ns)
    m.backlight.off = at_drop
    ops, card = traced(dev)
    main, reads = dev.fb(), [0]
    if m.mmc.card:
        read = m.mmc.card.medium.read
        m.mmc.card.medium.read = lambda *a: (reads.__setitem__(0, reads[0] + 1), read(*a))[1]
    m.send(POWER_KEY)
    t0, timeline = m.time_ns, []
    while m.powered and (m.time_ns - t0) / 1e9 < 6.0:
        dev.run(STEP_S)
        fb = dev.fb()
        label = ("main" if fb == main else "blank" if fb == bytes([flip]) * 1024 or not any(fb) else pictures.index(fb) if fb in pictures else "blechy" if fb in blechy
                 else "torn" if half_sent(fb, pictures) or half_sent(fb, blechy) else "fb:" + sha(fb))
        if not timeline or timeline[-1][1] != label:
            timeline.append([round((m.time_ns - t0) / 1e6, 1), label])
    return {
        "name": name, "powered": bool(m.powered), "off_ms": None if m.powered else round((m.time_ns - t0) / 1e6, 1), "loaded": loaded,
        "timeline": timeline, "flash_erases": ops["erase"], "flash_programmed": ops["bytes"], "flash_program_sha": ops["program"].hexdigest()[:16],
        "flash_sha": sha(user_flash(m)), "card_writes": card, "card_reads": reads[0], "asserts": list(m.asserts),
        "leds_at_drop": dark.get("leds"), "light_at_drop": dark.get("light_pins"), "reversed": m.lcd_reverse,
    }


def plays_own(run, total_ms):
    """Every look at the display is a picture of the file, in their order and at their time, up to the last one. A display frame is
    40 ms, one that is half sent counts as torn; the firmware's box may show one frame before the first picture (shows_picture)
    and one after the dark end."""
    shown = [(t, k) for t, k in run["timeline"] if isinstance(k, int)]
    order = [k for _, k in shown]
    late = [t - k * total_ms / OWN_PICTURES for t, k in shown]
    other = [t for t, k in run["timeline"] if isinstance(k, str) and k.startswith("fb:")]
    return (bool(shown) and order == sorted(order) and order[0] == 0 and order[-1] == OWN_PICTURES - 1 and shown[0][0] <= 100
            and all(-20 <= d <= 100 for d in late) and all(t <= 100 or t >= total_ms for t in other)
            and "blechy" not in [k for _, k in run["timeline"]] and run["timeline"][-1][1] == "blank")


def judge_own(runs):
    """The check.py entries of OWN_RUNS."""
    out = []

    def add(name, ok, detail):
        out.append({"id": f"power_off:own_{name}", "ok": bool(ok), "detail": detail})

    stock, cap = runs["own_stock"], spec.PLAY_MAX_MS
    save = lambda r: (r["flash_sha"], r["flash_erases"], r["flash_programmed"], r["flash_program_sha"], r["card_writes"])
    short_line = lambda r: f"file state {r['loaded']}, off after {r['off_ms']} ms, display {r['timeline']}"
    off_at = lambda r, ms: not r["powered"] and -20 <= r["off_ms"] - (stock["off_ms"] - 1000 + ms) <= 40 and not r["asserts"]
    dark = lambda r: r["leds_at_drop"] == [] and r["light_at_drop"] == [0, 0, 0]
    for name, ms, what in (("own", cap, "played"), ("own_invert_off", cap, "played_with_invert_off"), ("own_short", 1000, "played_in_one_second"),
                           ("own_late", cap, "played_from_a_card_put_in_later"), ("own_usb", cap, "played_after_usb_transfer")):
        r = runs[name]
        add(what, plays_own(r, ms) and off_at(r, ms) and dark(r) and r["card_reads"] == 0, short_line(r) + f", card reads {r['card_reads']}")
    for name in ("own_flag_blechy", "own_broken", "own_cut", "own_no_card", "own_swapped"):
        r = runs[name]
        labels = [k for _, k in r["timeline"]]
        add(f"blechy_{name.removeprefix('own_')}", "blechy" in labels and not any(isinstance(k, int) for k in labels) and off_at(r, 1000) and dark(r), short_line(r))
    r = runs["own_flag_off"]
    labels = [k for _, k in r["timeline"]]
    add("no_picture_flag", "blechy" not in labels and not any(isinstance(k, int) for k in labels) and off_at(r, 1000) and dark(r), short_line(r))
    r = runs["own"]
    add("save_identical", save(r) == save(stock) and stock["flash_programmed"] > 0,
        f"flash {len(r['flash_erases'])} erases, {r['flash_programmed']} bytes, card {len(r['card_writes'])} writes; the same with the hooks put back: {save(r) == save(stock)}")
    return out


def run_task(name):
    """run_case, own_case or emergency_case in a worker (parallel.py)."""
    if name in OWN_RUNS:
        return own_case(parallel.shared["payload"], parallel.shared["flash"], name)
    if name in EMERGENCY_RUNS:
        return emergency_case(parallel.shared["payload"], name)
    return run_case(parallel.shared["payload"], parallel.shared["flash"], name)


def shows_picture(run):
    """The display goes from the main screen to the picture within 100 ms and then stays on it until the power is gone. One frame of the
    firmware's box may come in between: the window paints when it opens, at a time the display frame (every 40 ms) does not wait for.
    The picture may also be the first thing a look sees, when the first display frame came before the first look.
    After the dark end one more frame of the box may come: the save after the wait is the firmware's and takes the flash's
    erase and program time (machine.FLASH_BUSY_NS), long enough for a display frame of the box it keeps painting. A look can catch
    that frame while it is half sent (its lower pages still dark), so the box may show as two labels there."""
    labels = [k for _, k in run["timeline"]]
    first = run["first_ours_ms"]
    if labels[:1] == ["main"]:
        labels = labels[1:]
    if labels[:1] and labels[0].startswith("fb:"):
        labels = labels[1:]
    for box in (1, 2):
        tail = run["timeline"][-1 - box:]
        if (len(labels) > 2 + box and labels[-2 - box] == "blank" and all(k.startswith("fb:") for k in labels[-1 - box:-1])
                and labels[-1] == "blank" and tail[0][0] >= spec.DARK_AT):
            labels = labels[:-1 - box]
            break
    return labels == ["ours", "blank"] and first is not None and first <= 100


def judge(runs):
    """The check.py entries [{id, ok, detail}] for the results of all RUNS, by name."""
    out = []

    def add(name, ok, detail):
        out.append({"id": f"power_off:{name}", "ok": bool(ok), "detail": detail})

    p, s = runs["plain"], runs["plain_stock"]
    full = "edit" in runs
    add("picture_shown", not p["powered"] and shows_picture(p) and p["ours_lit"] > 600 and not p["asserts"],
        f"display {p['timeline']} (main screen, at most one frame of the box before the picture, then the picture until the power is gone), {p['ours_lit']} pixels lit")
    labels = [k for _, k in s["timeline"]]
    add("stock_shows_the_box", not s["powered"] and "ours" not in labels and s["box_frames"] >= 1 and labels[0] == "main" and labels[-1] == "blank",
        f"with the hook put back the display shows the firmware's own box ({s['box_frames']} frames) and never the picture")
    # at device pace the firmware's box takes longer to paint than our picture: with the hook the power fell 5.8 ms earlier (1008.1 against
    # 1013.9 ms on the synth, the same 1005.2 ms both before the device pace). Earlier is harmless, later than the original is not.
    # The device pace charges a slice by the code it stopped in, which moves the drop by up to about 10 ms either way: with EXIT
    # held (below) the hook only passes the call on and the power still fell 6 ms after the stock run (Hacktribe, with the
    # DATA UTILITY groups), the plain run 9.3 ms after it, blue 10.5 ms after it once the plugin list code moved the layout.
    # The drift is not random, it is fixed per code layout, so a red shows up on whichever branch moves the layout (workflow Verify patches,
    # Nov 10 to Dec 7: 5.8, 6, 9.3, 10.5 and, on Hacktribe blue with the cut groups, 12.3 ms, which failed a limit of 12). The limit is 20 ms:
    # later by more than that is a real delay of the save.
    add("switch_off_time", not p["powered"] and not s["powered"] and -20 <= p["off_ms"] - s["off_ms"] <= 20,
        f"the power falls after {p['off_ms']} ms, {s['off_ms']} ms without the hook (the wait stays one second)")
    for what, a, b in (("save_identical", runs["plain"], runs["plain_stock"]), *((("save_identical_after_edit", runs["edit"], runs["edit_stock"]),) if full else ())):
        same = (a["flash_sha"], a["flash_erases"], a["flash_programmed"], a["flash_program_sha"], a["card_changed"], a["card_writes"]) == \
               (b["flash_sha"], b["flash_erases"], b["flash_programmed"], b["flash_program_sha"], b["card_changed"], b["card_writes"])
        busy = b["flash_programmed"] > 0
        add(what, same and busy and not a["powered"] and not b["powered"] and not a["asserts"],
            f"flash: {len(a['flash_erases'])} erases and {a['flash_programmed']} programmed bytes, card: {len(a['card_writes'])} block writes during the switch-off, "
            f"flash image {a['flash_sha']}, card changed: {a['card_changed']}; the same as without the hook: {same}; the original writes something at all: {busy}")
    if full:
        e = runs["edit"]
        add("picture_shown_after_edit", shows_picture(e) and e["flash_sha"] != p["flash_sha"],
            f"display {e['timeline']} with a changed Global setting (the flash differs from the plain run: {e['flash_sha'] != p['flash_sha']}) and BLECH settings on the card")
    x, xs = runs["exit"], runs["exit_stock"]
    # the device pace charges a slice by the code it stopped in, so the hook's few passed-on instructions can move the power by
    # a few ms (red with the sample swap: 3.9 ms earlier, Hacktribe with the DATA UTILITY groups 6 ms later, equal with GELUMPE_PACE=flat).
    # the display is sampled per slice, so one run can catch a frame of the box half painted that the other does not: the same
    # first and last picture and, in between, only frames the stock run showed or other frames of the box count as the same
    xl, xsl = [k for _, k in x["timeline"]], [k for _, k in xs["timeline"]]
    add("exit_held_is_stock", not x["powered"] and "ours" not in xl and xl[0] == xsl[0] and xl[-1] == xsl[-1] and all(k in xsl or k.startswith("fb:") for k in xl)
        and -20 <= x["off_ms"] - xs["off_ms"] <= 20 and (x["flash_sha"], x["flash_program_sha"], x["card_changed"]) == (xs["flash_sha"], xs["flash_program_sha"], xs["card_changed"]),
        f"with EXIT held at power-on the display shows {xl}, never the picture, as without the hook ({xsl}); the power falls after {x['off_ms']} ms, {xs['off_ms']} ms without the hook")
    if full:
        b = runs["blechy"]
        add("picture_shown_on_blechys_page", not b["powered"] and shows_picture(b) and b["ours_lit"] > 600 and not b["asserts"],
            f"display {b['timeline']} on the page of Blechy (the live Blechy gives way to the picture of the Power Off window and does not paint over it)")
    # the handler turns the LEDs and the light off only after it let go of the power hold; a device kept alive through its audio
    # cables then kept the LEDs and the light of play. With the hook both are off when the hold falls, the panel has every LED message.
    dark = lambda r: not r["powered"] and r["leds_at_drop"] == [] and r["light_at_drop"] == [0, 0, 0]
    for name in ("plain", "unplug") + (("edit", "blechy") if full else ()):
        r = runs[name]
        add(f"dark_when_hold_falls_{name}" if name != "plain" else "dark_when_hold_falls", dark(r) and not r["asserts"],
            f"LEDs lit when the power hold falls {r['leds_at_drop']}, light pins (red, green, blue) {r['light_at_drop']}; "
            f"without the hook {s['leds_at_drop']} and {s['light_at_drop']}")
    add("exit_held_stays_lit_as_stock", (x["leds_at_drop"], x["light_at_drop"]) == (xs["leds_at_drop"], xs["light_at_drop"]),
        f"with EXIT held at power-on the LEDs {x['leds_at_drop']} and the light {x['light_at_drop']} at the drop, as without the hook")
    a = runs["mains"]
    add("mains_power_ignores_the_key", a["powered"] and "ours" not in [k for _, k in a["timeline"]] and not a["asserts"],
        "on mains power the firmware ignores the power key, nothing of the patch shows and the device keeps running")
    if "own" in runs:
        out += judge_own(runs)
    if "key_normal" in runs:
        out += judge_emergency(runs)
    return out


def runs_for(payload):
    """The runs a copy can do: the ones that edit a setting or open Blechy's page need the BLECH menu in the copy, the
    emergency exit's need its hooks."""
    if payload is None:
        return RUNS + OWN_RUNS + EMERGENCY_RUNS
    runs = RUNS if menu_cases.has_menu(payload) else [name for name in RUNS if not name.startswith(("edit", "blechy"))]
    return runs + (OWN_RUNS if has_own(payload) else []) + (EMERGENCY_RUNS if has_emergency(payload) else [])


def cases(payload, flash=None):
    """All cases for a patched copy, run one after the other. Returns the check.py entries."""
    return judge({name: emergency_case(payload, name) if name in EMERGENCY_RUNS else own_case(payload, flash, name) if name in OWN_RUNS else run_case(payload, flash, name)
                  for name in runs_for(payload)})


def cases_tasks(payload=None):
    """The runs as parallel.py tasks, and the function that turns their results into check.py entries."""
    runs = runs_for(payload)
    return [("power_off_cases", "run_task", (name,)) for name in runs], lambda done: judge(dict(zip(runs, done)))


def shots(payload, flash, png_dir):
    """The picture of the display at 0.5 s into the switch-off, with the patch. The firmware's own box is not
    saved: it shows Korg's font, which stays out of the repository."""
    png_dir.mkdir(parents=True, exist_ok=True)
    out = {}
    for file in ("blechy-power-off-emu.png",):
        dev = Dev(payload, flash, 0)
        dev.m.adapter = False
        dev.m.insert_card(SDCard(MemoryMedium(menu_cases.card_image(menu_cases.CARD_FOLDER))))
        dev.run(1.5)
        dev.m.send(POWER_KEY)
        dev.run(0.5)
        dev.m.png(png_dir / file, scale=5)
        out[file] = sha(dev.fb())
    return out


def main():
    lifetime.load_gate()
    lifetime.exit_with_parent()      # ends with the test run that started this, also when that is killed
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("what", choices=("cases", "shots"))
    p.add_argument("--patched", required=True, type=Path)
    p.add_argument("--flash", nargs="*", default=[], type=Path)
    p.add_argument("--png-dir", type=Path)
    a = p.parse_args()
    payload = a.patched.read_bytes()[HEADER:]
    flash = load_flash(a.flash) if a.flash else None
    if not has_hook(payload):
        print(json.dumps({"ok": False, "checks": [{"id": "power_off:hook", "ok": False, "detail": "this copy does not carry the power-off hook"}]}))
        return 1
    if a.what == "shots":
        if not a.png_dir:
            p.error("shots needs --png-dir")
        print(json.dumps(shots(payload, flash, a.png_dir), indent=1))
        return 0

    def compute():
        tasks, combine = cases_tasks(payload)
        checks = combine(parallel.run_tasks(tasks, {"payload": payload, "flash": flash}))
        return {"ok": all(c["ok"] for c in checks), "checks": checks}
    result = bootcache.cached_result("power_off_cases", ("cases", payload, flash or b""), compute)
    print(json.dumps(result, indent=1, ensure_ascii=False))
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
