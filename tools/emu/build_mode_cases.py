# SPDX-License-Identifier: GPL-2.0-only
"""Build Mode on a booted copy (docs/hintergrund/build-mode.md): its place in the image and its state after the start.

    tools/emu/.venv/bin/python tools/emu/build_mode_cases.py --patched NEW.VSB [--only NAME]
"""

import argparse
import json
import struct
import traceback
from pathlib import Path

import build_mode_rig as rig
import cardstore
import fat32
import import_preview_cases as pads
import lifetime
import parallel
from tools.patch import build_mode as spec
from tools.patch import build_orders as orders

SAMPLES = {500: ("first", 2001), 501: ("second", 4001)}


def has_hooks(payload):
    """True when the copy carries the build-mode patch."""
    return spec.present(payload)


def booted(payload, **kw):
    return rig.Box(payload, None, SAMPLES, [500], **kw)


def case_skeleton(payload):
    """The copy starts, the block stays untouched and keys reach the firmware while Build Mode is closed."""
    box = booted(payload)
    box.run(1)
    idle = bytes(box.m.uc.mem_read(spec.BLOCK, spec.BLOCK_BYTES))
    box.tap("menu", 0.6)
    return dict(untouched=idle == b"\xff" * spec.BLOCK_BYTES, menu=box.m.screen() != 1, clean=not box.m.asserts)


def case_orders(payload):
    """The eight orders to the sample memory, posted without the surface: lease, unload, read, install, delete, save, find, return."""
    box = booted(payload, record_dsp=True)
    uc = box.m.uc
    unplayed = 501
    checks = dict(lease=box.order(orders.TAKE_LEASE) == 1, low=box.word("LOW") == spec.LEASE)
    w, t = box.word("SLOT_W"), box.word("SLOT_T")
    checks["slots"] = (w, t) == (998, 997)
    checks["slots_locked"] = box.save_locked(w) and box.save_locked(t)
    box.set_word("BUSY", 1)
    checks["unload"] = box.order(orders.UNLOAD, entry=1) == 1
    checks["pattern_sample_stays"] = box.residents() == [500] and not box.resident(unplayed)

    cursor = box.u32(rig.c.CURSOR)
    pcm = rig.tone(40001)
    take, _ = box.fake_take(pcm)
    box.until(box.window, 1.0)
    entry = spec.LEASE + 0x100000
    box.set_word("TALLOC", 0x15000)
    checks["read"] = box.order(orders.READ, take, entry) == 1
    checks["read_size"] = box.word("TPCM") == len(pcm)
    padded = pcm.ljust((len(pcm) + 31) & ~31, b"\0")
    checks["read_pcm"] = bytes(uc.mem_read(entry + 0x4A0, len(padded))) == padded
    box.set_word("TALLOC", 0x1000)
    checks["read_too_long"] = box.order(orders.READ, take, entry + 0x100000) == 2
    checks["read_nothing_written"] = bytes(uc.mem_read(entry + 0x1004A0, 64)) == bytes(uc.mem_read(entry + 0x1004A0 + 64, 64))
    box.tap("exit", 0.5)
    checks["take_gone"] = not box.resident(take) and box.u32(rig.c.CURSOR) == cursor

    checks["install"] = box.order(orders.INSTALL, w, entry) == 1
    checks["installed_pcm"] = box.resident(w) and box.dsp_bytes(*box.extent(w))[:len(pcm)] == pcm
    checks["no_overlap"] = box.no_overlap()[0]
    checks["cache_record_gone"] = bytes(uc.mem_read(rig.c.spec.DIR + w * 16, 16)) == bytes(16)
    checks["installed_locked"] = box.save_locked(w)
    box.run(1.0)
    checks["not_unloaded"] = box.resident(w)
    checks["delete"] = box.order(orders.DELETE, w) == 1
    checks["deleted"] = not box.resident(w) and box.u32(rig.c.CURSOR) == cursor
    checks["delete_again"] = box.order(orders.DELETE, w) == 1

    box.post_order(orders.INSTALL, w, entry)
    box.until(lambda: box.word("OPHASE") == 2, 4.0, 0.01)
    box.set_word("CANCEL", 1)
    checks["cancelled"] = box.take_result() == 2 and box.word("QUIET") == 1 and box.word("ACKSEQ") == box.word("OSEQ")
    checks["cancelled_quiet"] = box.state("J_STATE") == 0 and bytes(uc.mem_read(rig.c.spec.DIR + w * 16, 16)) == bytes(16)
    if box.resident(w):
        checks["cancelled_row"] = box.order(orders.DELETE, w) == 1

    checks["find_up"] = box.order(orders.FIND, 500) == 1 and box.word("OSLOT") == 502
    checks["find_down"] = box.order(orders.FIND, 998, 1) == 1 and box.word("OSLOT") == 996
    checks["name"] = box.order(orders.FIND, 0, 2) == 1
    name = box.word("NAME").to_bytes(16, "little")
    checks["name_text"] = name == b"SAMPLE001".ljust(16, b"\0")
    checks["save_place"] = box.order(orders.INSTALL, 502, entry) == 1
    checks["save"] = box.order(orders.SAVE, 502, limit=20.0) == 1
    checks["saved_unlocked"] = not box.save_locked(502)
    volume = fat32.Volume(bytes(box.m.mmc.card.medium.data))
    library = volume.read(f"KORG/{cardstore.card_folder(payload)}/Sample/e2sSample.all")
    volume.close()
    at = int.from_bytes(library[16 + 4 * 502:20 + 4 * 502], "little")
    checks["saved_on_card"] = at >= 4096 and pcm in library[at:at + len(pcm) + 0x1000]
    checks["second_name"] = box.order(orders.FIND, 0, 2) == 1 and box.word("NAME").to_bytes(16, "little")[:9] == b"SAMPLE002"

    box.set_word("BUSY", 0)
    checks["return"] = box.order(orders.RETURN_LEASE) == 1
    checks["returned"] = box.word("LOW") == 0xFFFFFFFF and not box.save_locked(w) and not box.save_locked(t)
    checks["clean"] = not box.m.asserts and box.state("MODE") == 1
    return checks


PATTERN_WRITE = 0xC004C28C      # the firmware's pattern write into the bank
WRITE_SCREEN = 2
FACTORY_LENGTH = 37             # byte of the pattern: bars minus 1
OPTION_PAGES = range(1, 8)
KORG_PAGES = [(3, p) for p in (0, 1, 2, 4, 5, 6, 7, 8, 9, 10, 11, 12)] + [(7, p) for p in range(8)] + [(19, 0)] + [(21, p) for p in range(4)]


def menu_page(box):
    """(screen, page) as the firmware's screen manager holds them."""
    manager = box.u32(0xC03404C0)
    screen = box.u32(manager + 0x2C)
    return screen, 0 if screen == 1 else box.u32(box.u32(manager + 0x20) + 0x2C)


def case_enter_leave(payload):
    """BUILD MODE is the last page of FEATURES and opens the empty workspace; EXIT and MENU give everything back."""
    box = booted(payload)
    uc = box.m.uc
    before, bank = box.live(), bytes(uc.mem_read(0xC08B2940, 0x4000))
    writes = box.counted(PATTERN_WRITE)
    page = box.open_menu_page()
    checks = dict(menu_page=page == ("BUILD MODE", "", "press  [ Enter ]"))
    generation = box.state("GEN")
    uc.mem_write(spec.at("EVIN"), bytes(range(1, 9)))
    box.tap("menu", 0.1)
    checks["entered"] = box.until(lambda: box.word("ACTIVE") == 1 and box.word("WSTEP") == 0xFF, 15.0)
    want = dict(LOW=spec.LEASE, SLOT_W=998, SLOT_T=997, BUSY=0, PAGE=0, PROMPT=0, SEL=4, SET=2, FADE=10, LOOP=0xFFFFFFFF, STEP=1, COUNT=0,
                PADS=0, ORDER=0, RESULT=0, METRO=0xFF, RRFROM=0xFF, HASBASE=0, FLAGS=0, NOTE=0, STOPWAIT=0xFF, CONFIRM=0xFF, LIVESTEP=1,
                PREVIEW=0, AFTERLOAD=0, CANCEL=0, TABLE=spec.TABLE, BAR=0, KEYS=0)
    got = {name: box.word(name) for name in want}
    checks["start_values"] = got == want or {k: v for k, v in got.items() if v != want[k]}
    checks["counters_level"] = all(box.word(a) == box.word(b) for a, b in (("EVIN", "EVSEEN"), ("WHEELIN", "WHEELSEEN"), ("PADIN", "PADSEEN")))
    checks["one_generation"] = box.state("GEN") == generation + 1
    box.run(0.5)
    live = box.live()
    checks["four_bars"] = live[FACTORY_LENGTH] == 3
    checks["name"] = live[0x10:0x20] == b"BUILD 1/1".ljust(16, b"\0")
    checks["main_screen"] = menu_page(box) == (1, 0)
    checks["head_kept"] = bytes(uc.mem_read(spec.HEAD_PATTERN, 0x4000)) == before
    checks["row"] = box.u32(spec.TABLE + 8) == spec.TABLE - spec.PATTERN_BYTES

    box.tap("exit")
    checks["asks"] = box.word("PROMPT") == 1
    box.turn(1)
    checks["dial_does_nothing"] = box.word("PROMPT") == 1 and box.word("WSTEP") == 0xFF
    box.tap("exit")
    checks["exit_stays"] = box.word("PROMPT") == 0 and box.word("ACTIVE") == 1
    checks["left"] = box.leave()
    box.run(0.5)
    checks["pattern_back"] = box.live() == before
    checks["nothing_written"] = not writes and bytes(uc.mem_read(0xC08B2940, 0x4000)) == bank
    checks["slots_free"] = not box.save_locked(998) and not box.save_locked(997)
    checks["swap_on"] = box.state("MODE") == 1 and box.word("BUSY") == 0
    checks["again"] = box.enter() and box.leave()
    checks["clean"] = not box.m.asserts
    return checks


def case_keys(payload):
    """What Build Mode takes from the firmware: WRITE, SHIFT + WRITE, SHIFT + EDIT, the dial, pads, and every way to another pattern."""
    box = booted(payload)
    checks = dict(entered=box.enter())
    writes, undo, dial = box.counted(PATTERN_WRITE), box.counted(0xC0070164), box.counted(0xC006513C)
    name_screens = []
    live = box.live()
    for keys in (("write",), ("shift", "write"), ("exit", "write"), ("shift", "left")):
        box.chord(*keys) if len(keys) == 2 else box.tap(*keys)
        name_screens.append(box.m.screen())
        if box.word("PROMPT") == 1:
            box.tap("exit")
        if box.word("WSTEP") != 0xFF:
            box.until(lambda: box.word("WSTEP") == 0xFF, 10.0)
    checks["stays_on_main"] = set(name_screens) == {1}
    checks["no_pattern_write"] = not writes
    checks["no_korg_undo"] = not undo
    box.turn(1)
    checks["no_pattern_dial"] = not dial and box.running() == 0
    box.tap("menu")
    checks["menu_taken"] = box.m.screen() == 1

    while box.word("PAGE") != 1:
        box.tap("right")
    box.m.send([4, 5, 0, 100, 1])
    box.run(0.2)
    checks["pad_taken"] = box.word("PADS") == 1 << 5 and box.word("SEL") == 6
    box.tap("right")
    box.m.send([4, 5, 0, 0, 0])
    box.run(0.2)
    checks["pad_release_taken"] = box.word("PADS") == 0
    box.tap("exit")

    box.m.press(rig.KEY["pattern_set"], True)
    box.run(0.1)
    box.pad(3)
    box.m.press(rig.KEY["pattern_set"], False)
    box.run(0.5)
    checks["pattern_set"] = box.running() == 0
    box.m.midi(bytes([0xC9, 5]))
    box.run(1.0)
    checks["program_change"] = box.running() == 0
    box.m.press(rig.KEY["exit"], True)
    box.run(0.1)
    box.pad(2)
    box.m.press(rig.KEY["exit"], False)
    box.run(0.3)
    if box.word("PROMPT") == 1:
        box.tap("exit")
    checks["exit_and_pad"] = box.m.uc.mem_read(0xC018FCD0, 1)[0] == 1 and not writes
    checks["pattern_kept"] = box.live()[0x20:] == live[0x20:]
    checks["left"] = box.leave()
    box.tap("menu")
    checks["keys_free_again"] = box.m.screen() != 1
    checks["clean"] = not box.m.asserts
    return checks


def case_refused(payload):
    """No way in without a card, with the swap off or locked, and none in the menu without the patches."""
    box = booted(payload)
    checks = {}

    def refused(note):
        box.open_menu_page()
        box.tap("menu", 0.3)
        shown = box.until(lambda: box.word("NOTE") == note, 3.0)
        return shown and box.word("ACTIVE") == 0xFFFFFFFF and box.word("LOW") == 0xFFFFFFFF and box.word("WSTEP") == 0xFF

    mode, transfer = (rig.c.spec.STATE + rig.c.spec.OFF[n] for n in ("MODE", "TSTATE"))
    for value in (0, 2):
        box.m.uc.mem_write(mode, value.to_bytes(4, "little"))
        checks[f"mode_{value}"] = refused(4)
        box.m.uc.mem_write(mode, (1).to_bytes(4, "little"))
        box.run(2.5)
    box.m.uc.mem_write(transfer, (2).to_bytes(4, "little"))
    checks["transfer_locked"] = refused(4)
    box.m.uc.mem_write(transfer, b"\xff" * 4)
    box.run(2.5)
    checks["note_gone"] = box.word("NOTE") == 0
    for name, at in (("mark", spec.MAGIC_AT), ("swap", spec.SWAP_MARK), ("switch", spec.SWITCH_MARK)):
        kept = bytes(box.m.uc.mem_read(at, 4))
        box.m.uc.mem_write(at, b"\xff" * 4)
        box.m.uc.ctl_flush_tb()
        checks[f"no_{name}_no_page"] = box.m.uc.mem_read(at, 4) == b"\xff" * 4 and box.open_menu_page()[0] == "GLIDE SWITCH"
        box.m.uc.mem_write(at, kept)
        box.m.uc.ctl_flush_tb()
    checks["page_there"] = box.open_menu_page()[0] == "BUILD MODE"
    checks["opens_after_all"] = box.enter() and box.leave()
    box.m.eject_card()
    box.run(0.5)
    checks["no_card"] = refused(10)
    checks["clean"] = not box.m.asserts
    return checks


def case_leave_running(payload):
    """Leaving while the sequencer runs: it stops first, then the pattern and the sample memory come back."""
    box = booted(payload)
    before = box.live()
    checks = dict(entered=box.enter())
    box.tap("play", 1.0)
    checks["plays"] = box.tword() == 1
    lease_back, stopped = [], []

    def watch():
        if box.word("ORDER") == orders.RETURN_LEASE and not lease_back:
            lease_back.append(box.tword())
        return box.word("ACTIVE") == box.word("LOW") == 0xFFFFFFFF
    box.tap("exit")
    box.tap("menu", 0)
    checks["left"] = box.until(watch, 15.0, 0.01)
    checks["stopped_first"] = lease_back == [0]
    box.run(0.5)
    checks["pattern_back"] = box.live() == before
    checks["clean"] = not box.m.asserts and not stopped
    return checks


def case_abort(payload):
    """An order without progress ends Build Mode after ten seconds; without an answer the memory stays out until the order ends."""
    box = booted(payload)
    before = box.live()
    checks = dict(entered=box.enter())
    box.post_order(orders.READ, 500, spec.LEASE + 0x100000)
    box.m.uc.mem_write(rig.c.spec.STATE + rig.c.spec.OFF["MODE"], (2).to_bytes(4, "little"))
    box.set_word("RESULT", 0)
    checks["aborted"] = box.until(lambda: box.word("ACTIVE") == 0xFFFFFFFF, 20.0, 0.1)
    box.run(0.5)
    checks["pattern_back"] = box.live() == before
    checks["memory_back"] = box.until(lambda: box.word("LOW") == 0xFFFFFFFF, 15.0)
    checks["clean"] = not box.m.asserts
    return checks


def case_pages(payload):
    """EDIT goes round the ring in both directions: the start page, the seven options, then the firmware's own pages."""
    box = booted(payload)
    checks = dict(entered=box.enter())
    seen = []
    for _ in range(33):
        seen.append((box.word("PAGE"), menu_page(box)))
        box.tap("right", 0.5)
    want = [(0, (1, 0))] + [(p, (1, 0)) for p in OPTION_PAGES] + [(8 + i, page) for i, page in enumerate(KORG_PAGES)]
    checks["ring"] = seen == want or [pair for pair in zip(seen, want) if pair[0] != pair[1]][:3]
    checks["round"] = (box.word("PAGE"), menu_page(box)) == (0, (1, 0))
    box.tap("left", 0.5)
    checks["left_end"] = (box.word("PAGE"), menu_page(box)) == (32, (21, 3))
    box.tap("left", 0.5)
    checks["left_again"] = (box.word("PAGE"), menu_page(box)) == (31, (21, 2))
    box.tap("exit", 0.6)
    checks["exit_to_start"] = (box.word("PAGE"), menu_page(box), box.word("PROMPT")) == (0, (1, 0), 0)
    checks["left"] = box.leave()
    checks["clean"] = not box.m.asserts
    return checks


LEAD = 48       # script_build_take.s: TAKE_LEAD


def shaped(pcm, frames, fade=480, peak=32393):
    """The take as Build Mode leaves it: the selection at -0.3 dBFS with a fade behind it. One bit of rounding is left open."""
    values = struct.unpack(f"<{len(pcm) // 2}h", pcm)[:frames]
    gain = peak / max(abs(v) for v in values)
    return [v * gain * min(1.0, (frames - 1 - i) / fade) for i, v in enumerate(values)]


def close_to(pcm, wanted, slack=2):
    got = struct.unpack(f"<{len(pcm) // 2}h", pcm)[:len(wanted)]
    return len(got) == len(wanted) and all(abs(a - b) <= slack for a, b in zip(got, wanted))


def library(box, payload):
    """The samples on the card: {number: name}."""
    volume = fat32.Volume(bytes(box.m.mmc.card.medium.data))
    data = volume.read(f"KORG/{cardstore.card_folder(payload)}/Sample/e2sSample.all")
    volume.close()
    at = {n: int.from_bytes(data[16 + 4 * n:20 + 4 * n], "little") for n in range(999)}
    return {n: data[p:] for n, p in at.items() if p >= 4096}


def case_take(payload):
    """WRITE records the step: the take ends by itself, is levelled and faded, plays on part 1 and asks CONTINUE?. EXIT drops it."""
    box = booted(payload, record_dsp=True)
    checks = dict(entered=box.enter())
    cursor = box.u32(rig.c.CURSOR)
    pcm = box.record()
    checks["recorded"] = pcm is not None
    if pcm is None:
        return checks | dict(note=(box.word("NOTE"), box.word("WSTEP"), box.tword()))
    w, t, frames = box.word("SLOT_W"), box.word("SLOT_T"), box.word("FRAMES")
    checks["length"] = frames == 24000 and len(pcm) == (LEAD + frames + 2) * 2 or (frames, len(pcm))
    checks["asks"] = (box.word("PROMPT"), box.word("CHOICE"), box.word("ACTIVE")) == (2, 1, 4) or (box.word("PROMPT"), box.word("NOTE"), box.word("ACTIVE"))
    checks["no_window"] = box.window() == 0 and box.tword() == 0 and box.m.screen() == 1
    checks["take_slot_empty"] = not box.resident(t)
    result = box.result(1)
    checks["shaped"] = result is not None and close_to(result[LEAD * 2:], shaped(pcm[LEAD * 2:], frames))
    checks["on_w"] = box.on_dsp(w, len(pcm)) == result
    checks["one_sample"] = box.u32(rig.c.CURSOR) - cursor < len(pcm) + 64 and box.no_overlap()[0]
    checks["end_point"] = box.row(1)[4:7] == (LEAD, LEAD + frames, LEAD + frames) or box.row(1)[4:7]
    checks["korgs_end_back"] = box.recording_end() == box.u32(spec.FIRMWARE["DSP_TOP"]) - 4 or hex(box.recording_end())
    checks["part_plays_it"] = int.from_bytes(box.live()[0x808:0x80A], "little") == w
    checks["locked"] = box.save_locked(w)
    box.tap("exit", 0.0)
    checks["dropped"] = box.idle() and (box.word("PROMPT"), box.word("ACTIVE"), box.word("STEP"), box.word("COUNT")) == (0, 1, 1, 0)
    checks["w_empty"] = not box.resident(w) and box.u32(rig.c.CURSOR) == cursor
    before = set(library(box, payload))
    checks["left"] = box.leave()
    box.run(2.0)
    checks["nothing_on_card"] = set(library(box, payload)) == before
    checks["clean"] = not box.m.asserts
    return checks


def case_audition(payload):
    """On CONTINUE? and on the name page every pad plays the result; EXIT brings pattern, pad mode and selected part back."""
    box = booted(payload, record_dsp=True)
    checks = dict(entered=box.enter())
    before = (box.live(), pads.pad_mode(box), pads.part(box))
    checks["recorded"] = box.record() is not None
    w = box.word("SLOT_W")
    box.run(0.2)
    samples = [int.from_bytes(box.live()[0x808 + 0x330 * n:0x80A + 0x330 * n], "little") for n in range(16)]
    checks["all_parts"] = (box.word("PROMPT"), set(samples), pads.pad_mode(box)) == (2, {w}, 13) or (box.word("PROMPT"), samples, pads.pad_mode(box))
    played = pads.notes(box)
    for n in (0, 9):
        pads.pad(box, n)
        pads.release(box, n)
    checks["pads_play"] = len(played) == 2 or played
    box.tap("play", 0.3)
    checks["play_taken"] = box.tword() == 0
    box.dev.turn(1, 0.3)
    box.tap("write", 0.5)
    checks["name_page"] = box.word("PROMPT") == 3 and pads.pad_mode(box) == 13
    pads.pad(box, 4)
    pads.release(box, 4)
    checks["pads_play_there"] = len(played) == 3 or played
    box.tap("exit", 0.5)
    checks["asks_again"] = box.word("PROMPT") == 2 and pads.pad_mode(box) == 13
    box.tap("exit", 0.0)
    checks["dropped"] = box.idle() and box.word("ACTIVE") == 1
    checks["pattern_back"] = box.live() == before[0]
    checks["pads_back"] = (pads.pad_mode(box), pads.part(box)) == before[1:] or (pads.pad_mode(box), pads.part(box), before[1:])
    checks["left"] = box.leave()
    checks["clean"] = not box.m.asserts
    return checks


def case_take_stopped(payload):
    """STOP and EXIT in a take: the firmware's window closes, the step stays open, the next take works."""
    box = booted(payload, record_dsp=True)
    checks = dict(entered=box.enter())
    cursor = box.u32(rig.c.CURSOR)
    for name in ("stop", "exit"):
        box.tap("write", 0.0)
        checks[f"{name}_records"] = box.recording()
        box.feed_recording()
        box.tap(name, 0.0)
        checks[f"{name}_ends"] = box.idle() and (box.word("PROMPT"), box.word("ACTIVE"), box.tword(), box.window()) == (0, 1, 0, 0)
        checks[f"{name}_memory"] = box.u32(rig.c.CURSOR) == cursor and not box.resident(box.word("SLOT_T"))
    checks["next_take"] = box.record() is not None and box.word("PROMPT") == 2
    checks["clean"] = not box.m.asserts
    return checks


def case_layers(payload):
    """Three steps: CONTINUE opens an empty pattern on the result, the dial goes back, and changed steps are recorded again."""
    box = booted(payload, record_dsp=True)
    checks = dict(entered=box.enter())
    before = bytes(box.m.uc.mem_read(spec.HEAD_PATTERN, 0x4000))
    patterns, results = {}, {}
    for step in (1, 2):
        box.m.uc.mem_write(box.u32(rig.c.PATPTR) + 4 + 0x900, bytes([10 + step]))
        checks[f"take_{step}"] = box.record(step) is not None and box.word("PROMPT") == 2
        patterns[step], results[step] = box.live(), box.result(step)
        box.tap("write", 0.0)
        checks[f"open_{step + 1}"] = box.idle() and (box.word("STEP"), box.word("COUNT"), box.word("ACTIVE")) == (step + 1, step, 1)
        live = box.live()
        checks[f"empty_{step + 1}"] = live[0x900] != 10 + step and live[37] == 3 and live[0x10:0x19] == f"BUILD {step + 1}/{step + 1}".encode()
        checks[f"trigger_{step + 1}"] = (int.from_bytes(live[0x808:0x80A], "little"), live[0x830]) == (box.word("SLOT_W"), 1)
    w = box.word("SLOT_W")
    checks["carries_2"] = box.on_dsp(w, len(results[2])) == results[2] and results[1] != results[2]

    box.turn(-2)
    box.run(0.6)
    checks["shows_1"] = box.word("LIVESTEP") == 1 and box.live()[0x20:0x3C] == patterns[1][0x20:0x3C] and box.live()[0x40:] == patterns[1][0x40:]
    checks["not_loaded"] = box.word("INW") != 0 and box.word("BLINK") == 2
    box.tap("menu", 0.0)
    checks["loads"] = box.idle() and box.word("INW") == 0 and not box.resident(w)
    box.m.uc.mem_write(box.u32(rig.c.PATPTR) + 4 + 0x900, bytes([99]))
    box.turn(2)
    box.run(0.6)
    checks["marked"] = box.word("FLAGS") & 1 == 1 and box.word("STEP") == 3
    checks["write_blinks"] = box.word("BLINK") == 3
    box.tap("write", 0.0)
    for step in (1, 2):
        checks[f"again_{step}"] = box.recording(15.0) and box.word("STEP") == step
        box.feed_recording(step + 4)
        box.until(lambda: box.tword() != rig.RECORDS, 10.0, 0.01)
    checks["chain_done"] = box.idle() and (box.word("STEP"), box.word("ACTIVE"), box.word("FLAGS") & 1, box.word("COUNT")) == (3, 1, 0, 2)
    checks["lights_off"] = box.until(lambda: box.word("BLINK") == 0, 1.0)
    checks["new_results"] = box.result(1) not in (results[1], None) and box.result(2) not in (results[2], None)
    checks["carries_new_2"] = box.on_dsp(w, len(results[2])) == box.result(2)
    checks["step_1_kept_edit"] = bytes(box.m.uc.mem_read(box.row(1)[2] + 0x900, 1)) == bytes([99])
    checks["left"] = box.leave()
    box.run(0.5)
    checks["pattern_back"] = box.live() == before
    checks["memory_free"] = not box.resident(w)
    checks["clean"] = not box.m.asserts
    return checks


def case_save(payload):
    """CONTINUE? NO opens the name page; WRITE puts exactly one new sample on the card and leaves."""
    box = booted(payload, record_dsp=True)
    checks = dict(entered=box.enter())
    head = bytes(box.m.uc.mem_read(spec.HEAD_PATTERN, 0x4000))
    before = library(box, payload)
    pcm = box.record()
    result, w = box.result(1), box.word("SLOT_W")
    box.turn(1)
    checks["no"] = box.word("CHOICE") == 0
    box.tap("write", 0.0)
    checks["name_page"] = box.until(lambda: box.word("PROMPT") == 3, 10.0) and box.word("TARGET") == 502
    checks["name"] = box.word("NAME").to_bytes(16, "little")[:9] == b"SAMPLE001"
    box.turn(1)
    box.tap("left")
    box.turn(1)
    checks["dial"] = box.idle() and box.word("NAME").to_bytes(16, "little")[:9] == b"TAMPLE001" and box.word("TARGET") == 503
    box.tap("write", 0.0)
    checks["left"] = box.until(lambda: box.word("ACTIVE") == box.word("LOW") == 0xFFFFFFFF, 40.0) or (box.word("WSTEP"), box.word("NOTE"), box.word("ORDER"))
    box.run(1.0)
    after = library(box, payload)
    checks["one_new"] = set(after) - set(before) == {503} or sorted(after)
    if 503 in after:
        checks["its_pcm"] = result in after[503][:len(result) + 0x1000]
        checks["its_name"] = b"TAMPLE001" in after[503][:0x100]
    checks["pattern_back"] = box.live() == head
    checks["slots_free"] = not box.resident(w) and not box.save_locked(w) and not box.save_locked(503)
    checks["clean"] = pcm is not None and not box.m.asserts
    return checks


GROUPS = (case_skeleton, case_orders, case_enter_leave, case_keys, case_refused, case_leave_running, case_abort, case_pages, case_take,
          case_audition, case_take_stopped, case_layers, case_save)


def group_entries(payload, i):
    case = GROUPS[i]
    name = case.__name__[len("case_"):]
    try:
        checks = case(payload)
    except Exception:   # noqa: BLE001 - one broken case must not take the others of its worker with it
        return [{"id": f"buildmode:{name}", "ok": False, "detail": traceback.format_exc()[-1500:]}]
    red = {k: v for k, v in checks.items() if v is not True}
    return [{"id": f"buildmode:{name}", "ok": not red, "detail": f"red: {red}" if red else f"{case.__doc__.splitlines()[0]} ({len(checks)} checks)"}]


def cases_task(i):
    """group_entries in a worker (parallel.py)."""
    return group_entries(parallel.shared["payload"], i)


def main():
    lifetime.load_gate()
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--patched", required=True, type=Path)
    p.add_argument("--only", action="append", choices=[g.__name__[len("case_"):] for g in GROUPS], help="run one case")
    a = p.parse_args()
    payload = a.patched.read_bytes()[0x100:]
    ok = True
    for i, case in enumerate(GROUPS):
        if a.only and case.__name__[len("case_"):] not in a.only:
            continue
        for entry in group_entries(payload, i):
            print(json.dumps(entry, ensure_ascii=False), flush=True)
            ok = ok and entry["ok"]
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
