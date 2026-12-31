# SPDX-License-Identifier: GPL-2.0-only
"""Build Mode on a booted copy (docs/hintergrund/build-mode.md): its place in the image and its state after the start.

    tools/emu/.venv/bin/python tools/emu/build_mode_cases.py --patched NEW.VSB [--only NAME]
"""

import argparse
import json
import struct
import traceback
from pathlib import Path

import unicorn
from unicorn.arm_const import UC_ARM_REG_R1

import build_mode_rig as rig
import cardstore
import fat32
import import_preview_cases as pads
import lifetime
import menu_cases
import node_json
import parallel
import script_cases
import sysex_cases  # noqa: F401 - before usb_audio_cases, the two import each other
import usb_audio_cases as usb
from tools.patch import build_mode as spec
from tools.patch import build_orders as orders
from tools.patch import sample_swap as swap
from tools.patch import script_hooks, script_vm

SAMPLES = {500: ("first", 2001), 501: ("second", 4001)}
PLUGINS = {
    "Spettro": node_json.run("import {PRESETS} from './data/script/presets.mjs';"
                             "console.log(JSON.stringify(PRESETS.find(p => p.id === 'spettro').source))"),
    # lets MENU and WRITE through to the firmware, as an app may
    "Keys": """korg.app("Keys", "TOOLS");
let opens = 0; let closes = 0; let clicks = 0; let writes = 0; let menus = 0; let arrows = 0;
korg.onEvent("open", () => { opens = opens + 1; korg.passKeys(korg.key.MENU, 1); korg.passKeys(korg.key.WRITE, 1); });
korg.onEvent("close", () => { closes = closes + 1; });
korg.onEvent("encoder", (index, delta) => { clicks = clicks + delta; });
korg.onEvent("buttonPress", (key) => {
  if (key == korg.key.WRITE) writes = writes + 1;
  if (key == korg.key.MENU) menus = menus + 1;
  if (key == 12) arrows = arrows + 1;
});
korg.onEvent("frame", () => { if (opens > closes) { korg.display.clear(); korg.display.rect(8, 8, 40, 40); } });""",
}


def node_requests():
    """Every answer this module asks Node for (node_json.py); tools/emu/node_results.py keeps them in its file."""
    return node_json.compiled(PLUGINS, probed=True)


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
    """The eight orders to the sample memory, posted by hand: lease, unload, read, install, delete, save, find, return."""
    unplayed = 501
    box = rig.Box(payload, None, SAMPLES, [500, unplayed], record_dsp=True)
    uc = box.m.uc
    for block in (box.u32(rig.c.PATPTR) + 4, rig.c.BANK):
        box.set_parts(block, [500])
    empty, second = (box.dev.call(SOUND_PART, n) + 0x34 for n in (2, 1))
    uc.mem_write(second, bytes(uc.mem_read(empty, 2)))      # the sound engine's part 2 lets go of the sample as well
    checks = dict(lease=box.order(orders.TAKE_LEASE) == 1, low=box.word("LOW") == spec.LEASE)
    w, t = box.word("SLOT_W"), box.word("SLOT_T")
    checks["slots"] = (w, t) == (998, 997)
    checks["slots_locked"] = box.save_locked(w) and box.save_locked(t)
    box.set_word("BUSY", 1)
    checks["unplayed_there"] = box.resident(unplayed)
    checks["unload"] = box.order(orders.UNLOAD, entry=1) == 1
    checks["pattern_sample_stays"] = box.residents() == [500] and not box.resident(unplayed)
    checks["closed_gives_back"] = box.until(lambda: box.word("LOW") == 0xFFFFFFFF, 4.0)
    box.set_word("BUSY", 0)
    checks["entered"] = box.enter()             # open, so that the lease stays out for the orders below
    box.set_word("BUSY", 1)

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
    base = box.extent(w)[0]
    checks["cache_record_gone"] = bytes(uc.mem_read(rig.c.spec.DIR + w * 16, 16)) == bytes(16)
    checks["installed_locked"] = box.save_locked(w)
    box.run(1.0)
    checks["not_unloaded"] = box.resident(w)
    checks["delete"] = box.order(orders.DELETE, w) == 1
    checks["deleted"] = not box.resident(w) and box.u32(rig.c.CURSOR) == base <= cursor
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
SOUND_PART = 0xC009AF20          # r0 a part -> the sound engine's object of it, +0x34 its sample
WRITE_SCREEN = 2
PANEL_HPF, PANEL_SEQUENCER = 0x14, 0x15
FACTORY_LENGTH = 37             # byte of the pattern: bars minus 1
PATTERN_BANK, PLAYER_PTR = 0xC08B2940, 0xC034029C   # the 250 patterns in RAM; the player, +0x318 the pattern that runs
GROUP_AT = 0x3B80               # of a pattern: its sync group
GLOBALS, CHAIN_MODE = 0xC0691324, 0x23              # the GLOBAL PARAMETERS, the byte of CHAIN MODE
SET_LINE = 0xC0085828           # (r0 a line of the display, r1 its text)
OPTION_PAGES = range(1, 8)
KORG_PAGES = [(3, p) for p in (0, 1, 2, 4, 5, 6, 7, 8, 9, 10, 11, 12)] + [(7, p) for p in range(8)] + [(19, 0), (21, 0)]
TITLES_END = 1 + len(OPTION_PAGES) + len(KORG_PAGES)      # behind PART UTILITY
SAVE_PRESET, LOAD_PRESET, PLUGIN_PAGE = range(TITLES_END, TITLES_END + 3)
PAGES = PLUGIN_PAGE + 1


def menu_page(box):
    """(screen, page) as the firmware's screen manager holds them."""
    manager = box.u32(0xC03404C0)
    screen = box.u32(manager + 0x2C)
    return screen, 0 if screen in (1, 19, 21) else box.u32(box.u32(manager + 0x20) + 0x2C)


def name_line(box):
    """The display's two pages with the pattern's name on the main screen."""
    return box.dev.fb()[4 * 128:6 * 128]


def case_enter_leave(payload):
    """BUILD MODE is the last page of FEATURES and opens the empty workspace; EXIT and MENU give everything back."""
    box = booted(payload)
    box.tap("exit")
    uc = box.m.uc
    before, bank = box.live(), bytes(uc.mem_read(0xC08B2940, 0x4000))
    shown = name_line(box)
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
    checks["name_shown"] = name_line(box) != shown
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
    checks["name_back"] = name_line(box) == shown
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
    name_screens, asked = [], []
    live = box.live()
    for keys in (("write",), ("shift", "write"), ("exit", "write"), ("shift", "left")):
        box.chord(*keys) if len(keys) == 2 else box.tap(*keys)
        name_screens.append(box.m.screen())
        if box.word("PROMPT") == 1:
            asked.append(keys)
            box.tap("exit")
        if box.word("WSTEP") != 0xFF:
            box.until(lambda: box.word("WSTEP") == 0xFF, 10.0)
    checks["stays_on_main"] = set(name_screens) == {1}
    checks["exit_write_only_asks"] = asked == [("exit", "write")] and box.word("ACTIVE") == 1
    checks["no_pattern_write"] = not writes
    checks["no_korg_undo"] = not undo
    box.turn(1)
    checks["no_pattern_dial"] = not dial and box.running() == 0
    box.tap("menu")
    checks["menu_taken"] = box.m.screen() == 1

    checks["steps_page"] = to_page(box, 1)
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
    checks["exit_and_pad"] = box.m.uc.mem_read(spec.BLOCK, 1)[0] == 1 and not writes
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
    box.m.uc.mem_write(transfer, bytes(4))
    box.m.uc.mem_write(mode, (1).to_bytes(4, "little"))     # the swap turned itself off over the locked transport
    box.run(2.5)
    checks["note_gone"] = box.word("NOTE") == 0
    page = menu_cases.frame(box.dev)
    checks["page_back"] = box.open_menu_page()[0] == "BUILD MODE" and menu_cases.frame(box.dev) == page
    before = [page for page in menu_cases.feature_pages() if page != "BUILD MODE"][-1]
    for name, at in (("mark", spec.MAGIC_AT), ("swap", spec.SWAP_MARK), ("switch", spec.SWITCH_MARK)):
        kept = bytes(box.m.uc.mem_read(at, 4))
        box.m.uc.mem_write(at, b"\xff" * 4)
        box.m.uc.ctl_flush_tb()
        checks[f"no_{name}_no_page"] = box.m.uc.mem_read(at, 4) == b"\xff" * 4 and box.open_menu_page()[0] == before
        box.m.uc.mem_write(at, kept)
        box.m.uc.ctl_flush_tb()
    checks["page_there"] = box.open_menu_page()[0] == "BUILD MODE"
    checks["opens_after_all"] = box.enter() and box.leave()
    box.m.eject_card()
    box.run(0.5)
    checks["no_card"] = refused(9)
    checks["clean"] = not box.m.asserts
    return checks


def case_leave_running(payload):
    """Leaving while the sequencer runs: it stops first, then the pattern and the sample memory come back."""
    box = booted(payload)
    box.tap("exit")
    before, shown = box.live(), name_line(box)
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
    checks["name_back"] = name_line(box) == shown
    checks["clean"] = not box.m.asserts and not stopped
    return checks


def case_abort(payload):
    """An order without progress is given up after ten seconds: the pattern and the keys stay, and nothing else is posted until
    the order has ended."""
    box = booted(payload, record_dsp=True)
    before = box.live()
    checks = dict(entered=box.enter())
    filter_at = box.u32(rig.c.PATPTR) + 4 + 0x900
    box.m.uc.mem_write(filter_at, bytes([99]))
    card_mark = swap.AUX + swap.AUX_WORDS["A_UICARD"]

    def held():
        """Another task stays inside its call to the card, so the card task skips its rounds."""
        box.m.uc.mem_write(card_mark, swap.UICARD_ON.to_bytes(4, "little"))
        return box.word("NOTE") == 5
    box.tap("write", 0.0)
    checks["records"] = box.recording()
    held()
    box.feed_recording()
    checks["given_up"] = box.until(held, 25.0, 0.02) or (box.word("WSTEP"), box.word("ORDER"))
    checks["still_there"] = (box.word("ACTIVE"), box.word("BUSY"), box.word("WHY"), box.word("STEP")) == (1, 0, orders.READ, 1) or box.word("WHY")
    checks["pattern_kept"] = box.m.uc.mem_read(filter_at, 1)[0] == 99
    checks["memory_kept"] = box.word("LOW") != 0xFFFFFFFF and box.word("RESULT") == 0
    box.m.uc.mem_write(card_mark, bytes(4))
    checks["order_ended"] = box.until(lambda: box.word("ORDER") == 0 and box.idle(0.1), 15.0)
    checks["window_closed"] = box.tword() == 0 and not box.window()
    checks["recorded_after_all"] = box.record(1, 30.0) is not None and box.word("PROMPT") == 2
    checks["left"] = box.leave()
    checks["pattern_back"] = box.live() == before
    checks["clean"] = not box.m.asserts
    return checks


def case_pages(payload):
    """EDIT goes round the ring in both directions: the start page, the seven options, the firmware's own pages, then the tools."""
    box = booted(payload)
    checks = dict(entered=box.enter())
    seen = []
    for _ in range(PAGES):
        seen.append((box.word("PAGE"), menu_page(box)))
        box.tap("right", 0.5)
    want = [(0, (1, 0))] + [(p, (1, 0)) for p in OPTION_PAGES] + [(8 + i, page) for i, page in enumerate(KORG_PAGES)]
    want += [(p, (1, 0)) for p in (SAVE_PRESET, LOAD_PRESET, PLUGIN_PAGE)]
    checks["ring"] = seen == want or [pair for pair in zip(seen, want) if pair[0] != pair[1]][:3]
    checks["round"] = (box.word("PAGE"), menu_page(box)) == (0, (1, 0))
    for _ in range(4):
        box.tap("left", 0.5)
    checks["left_end"] = (box.word("PAGE"), menu_page(box)) == (TITLES_END - 1, (21, 0))
    box.tap("menu", 0.5)
    inside = [(box.word("PAGE"), menu_page(box))]
    for _ in range(3):
        box.tap("right", 0.5)
        inside.append((box.word("PAGE"), menu_page(box)))
    checks["enter_opens_the_functions"] = inside == [(TITLES_END - 1, (22, page)) for page in (0, 5, 10, 11)] or inside
    box.tap("exit", 0.6)
    checks["exit_from_a_function"] = (box.word("PAGE"), menu_page(box), box.word("PROMPT")) == (0, (1, 0), 0)
    for _ in range(5):
        box.tap("left", 0.5)
    checks["left_again"] = (box.word("PAGE"), menu_page(box)) == (TITLES_END - 2, (19, 0))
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
    box.run(0.5)                                # the title goes into the pattern's name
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
        patterns[step] = box.live()         # on CONTINUE? the live block is the one the pads play the result from
        checks[f"take_{step}"] = box.record(step) is not None and box.word("PROMPT") == 2
        results[step] = box.result(step)
        box.tap("write", 0.0)
        checks[f"open_{step + 1}"] = box.idle() and (box.word("STEP"), box.word("COUNT"), box.word("ACTIVE")) == (step + 1, step, 1)
        live = box.live()
        checks[f"empty_{step + 1}"] = live[0x900] != 10 + step and live[37] == 3 and live[0x10:0x19] == f"BUILD {step + 1}/{step + 1}".encode()
        checks[f"trigger_{step + 1}"] = (int.from_bytes(live[0x808:0x80A], "little"), live[0x830], live[0x834]) == (box.word("SLOT_W"), 1, 61)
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
        checks["its_name"] = b"TAMPLE001" in after[503][len(result):len(result) + 0x1000]
    checks["pattern_back"] = box.live() == head
    checks["slots_free"] = not box.resident(w) and not box.save_locked(w) and not box.save_locked(503)
    checks["clean"] = pcm is not None and not box.m.asserts
    return checks


def to_page(box, page):
    """EDIT right until the page stands there."""
    for _ in range(PAGES):
        if box.word("PAGE") == page:
            return True
        box.tap("right", 0.3)
    return False


def lit(sent, first, count, stride=1):
    """The numbers of the lights that are on, from `first` on."""
    return [n for n in range(count) if sent.get(first + stride * n, 0) == 255]


def plays_once(box):
    """Seconds the sequencer runs until it stops by itself, None when it does not start or does not stop."""
    if not box.until(lambda: box.tword() == 1, 1.5, 0.01):
        return None
    began = box.now()
    return box.now() - began if box.until(lambda: box.tword() == 0, 3.0, 0.01) else None


def case_options(payload):
    """The seven option pages: what the dial and the pads set, the lights of the pads, and the selection played once."""
    box = booted(payload)
    checks = dict(entered=box.enter())
    sent = box.lights()
    checks["steps_page"] = to_page(box, 1)
    pads_on = lambda: (lit(sent, 0x2C, 16, 2), lit(sent, 0x2D, 16, 2))
    bars_on = lambda: (lit(sent, 0x28, 4), lit(sent, 0x16, 4))
    box.run(0.3)
    checks["four_red"] = (pads_on(), bars_on()) == (([0, 1, 2, 3], []), ([], [0])) or (pads_on(), bars_on())
    pattern = box.live()
    box.turn(1, 0.0)
    ran = plays_once(box)
    checks["plays_the_selection"] = box.word("SEL") == 5 and ran is not None and abs(ran - 0.625) < 0.15 or (box.word("SEL"), ran)
    box.tap("play", 0.0)
    ran = plays_once(box)
    checks["play_plays_it"] = ran is not None and abs(ran - 0.625) < 0.15 or ran
    checks["pattern_as_it_was"] = box.live()[0x40:] == pattern[0x40:]
    box.turn(12)
    checks["seventeen"] = (box.word("SEL"), pads_on(), bars_on()) == (17, (list(range(16)), []), ([0], [0])) or (box.word("SEL"), pads_on(), bars_on())
    box.tap("bar2", 0.3)
    checks["second_bar"] = (pads_on(), bars_on()) == (([0], []), ([0], [1])) or (pads_on(), bars_on())
    box.pad(15)
    checks["pad_32"] = (box.word("SEL"), bars_on()) == (32, ([0, 1], [1])) or (box.word("SEL"), bars_on())
    box.turn(60)
    checks["most"] = box.word("SEL") == 64
    box.turn(-70)
    checks["least"] = box.word("SEL") == 1
    box.tap("bar1", 0.2)
    box.pad(3)
    box.until(lambda: box.word("PREVIEW") == 0 and box.tword() == 0, 5.0)

    checks["loop_page"] = to_page(box, 2)
    box.pad(2)
    checks["loop_on_step_3"] = (box.word("LOOP"), pads_on()) == (12000, ([0, 1, 2, 3], [2, 3])) or (box.word("LOOP"), pads_on())
    box.pad(2)
    checks["loop_off_again"] = box.word("LOOP") == 0xFFFFFFFF and pads_on()[1] == []
    box.turn(2)
    checks["loop_dial"] = box.word("LOOP") == 6000
    checks["fine_page"] = to_page(box, 3)
    box.turn(5)
    checks["loop_fine"] = box.word("LOOP") == 6240
    box.turn(-127)
    box.turn(-10)
    checks["fine_ends_at_0"] = box.word("LOOP") == 0
    checks["lights_held"] = box.word("LEDON") == 1

    to_page(box, 4)
    checks["lights_free"] = box.word("LEDON") == 0
    box.turn(1)
    checks["stereo"] = box.word("SET") & 1 == 1
    to_page(box, 5)
    box.turn(1)
    checks["normalize_off"] = box.word("SET") & 2 == 0
    to_page(box, 6)
    box.turn(5)
    checks["silence_most"] = box.word("SET") >> 2 == 3
    box.turn(-9)
    checks["silence_off"] = box.word("SET") >> 2 == 0
    to_page(box, 7)
    box.turn(5)
    checks["fade"] = box.word("FADE") == 15
    box.turn(120)
    checks["fade_most"] = box.word("FADE") == 100
    box.turn(-120)
    checks["fade_off"] = box.word("FADE") == 0
    checks["left"] = box.leave()
    checks["clean"] = not box.m.asserts
    return checks


def case_memory(payload):
    """With little free sample memory the selection stops where it fits, blue pads choose nothing, and a take that does not fit does not start."""
    box = booted(payload)
    checks = dict(entered=box.enter())
    starts, sent = box.counted(rig.START_TAKE), box.lights()
    box.free_memory(72006)      # six steps of 6000 frames and the three a take is longer, mono
    to_page(box, 1)
    box.turn(10)
    checks["dial_stops_at_6"] = box.word("SEL") == 6
    blue = lit(sent, 0x2D, 16, 2)
    checks["blue_from_7"] = blue == list(range(6, 16)) or blue
    box.pad(6)
    checks["blue_pad_does_nothing"] = box.word("SEL") == 6
    box.pad(1)
    checks["red_pad_does"] = box.word("SEL") == 2
    box.free_memory(1000)
    box.until(lambda: box.word("PREVIEW") == 0 and box.tword() == 0, 5.0)
    box.tap("write", 0.0)
    box.run(0.1)
    checks["full"] = box.idle() and (box.word("NOTE"), box.word("ACTIVE"), box.word("PROMPT")) == (3, 1, 0) or (box.word("NOTE"), box.word("ACTIVE"))
    checks["not_started"] = not starts
    box.free_memory()
    checks["left"] = box.leave()
    checks["clean"] = not box.m.asserts
    return checks


def case_any_page(payload):
    """WRITE records on LOOP and on a page of the firmware's part menu too; the result reaches part 1 while that menu is open."""
    box = booted(payload, record_dsp=True)
    checks = dict(entered=box.enter())
    w = box.word("SLOT_W")
    to_page(box, 2)
    checks["on_loop"] = box.record(1) is not None and box.word("PROMPT") == 2
    checks["stays_there"] = box.word("PAGE") == 2
    box.tap("write", 0.0)
    checks["next_step"] = box.idle() and (box.word("STEP"), box.word("PAGE")) == (2, 0)
    to_page(box, 8)
    checks["part_menu"] = menu_page(box) == KORG_PAGES[0]
    pcm = box.record(2)
    checks["on_the_menu"] = pcm is not None and box.word("PROMPT") == 2 or (box.word("NOTE"), box.word("WSTEP"))
    checks["menu_still_open"] = (box.word("PAGE"), menu_page(box)) == (8, KORG_PAGES[0]) or (box.word("PAGE"), menu_page(box))
    result = box.result(2)
    checks["installed"] = result is not None and box.on_dsp(w, len(result)) == result
    box.tap("exit", 0.0)
    checks["dropped"] = box.idle() and box.word("ACTIVE") == 1
    checks["first_back"] = box.on_dsp(w, len(box.result(1))) == box.result(1)
    checks["left"] = box.leave()
    checks["clean"] = not box.m.asserts
    return checks


def part_of(block, part):
    """The bytes of a part: its settings and its steps."""
    return block[0x800 + 0x330 * part:0x800 + 0x330 * (part + 1)]


def case_copy_part(payload):
    """SHIFT and pad 13, the firmware's COPY PART: the workspace is a source of its own under the name BUILD MODE, one place before the
    pattern Build Mode was opened from. All patterns stay choosable; that one is copied with what was not saved in it."""
    box = booted(payload)
    named = []
    box.m.uc.hook_add(unicorn.UC_HOOK_CODE, lambda uc, *_: named.append(bytes(uc.mem_read(uc.reg_read(UC_ARM_REG_R1), 24)).split(b"\0")[0].decode("ascii", "replace").strip()),
                      begin=SET_LINE, end=SET_LINE)

    def shown(act):
        named.clear()
        act()
        return named[-1] if named else None

    def sources(*clicks):
        """The names "Select Pattern" shows: as it opens, then behind each turn of the dial."""
        box.m.press(rig.KEY["shift"], True)
        box.run(0.1)
        box.pad(12, 0.1)
        box.m.press(rig.KEY["shift"], False)
        box.run(0.4)
        return [shown(lambda: box.tap("menu", 0.4))] + [shown(lambda n=n: box.turn(n)) for n in clicks]

    def copy(source, target):
        """-> the parts of the workspace before and after."""
        before = box.live()
        box.tap("menu", 0.4)
        box.pad(source, 0.4)
        box.pad(target, 0.6)
        after = box.live()
        return before, after, [n for n in range(16) if part_of(after, n) != part_of(before, n)]

    def edit(part, sample):
        live = box.u32(rig.c.PATPTR) + 4
        box.m.uc.mem_write(live + 0x808 + 0x330 * part, struct.pack("<H", sample))
        box.m.uc.mem_write(live + 0x830 + 0x330 * part, bytes((1, 96, 100, 1, 61)))

    bank = bytes(box.m.uc.mem_read(rig.c.BANK, spec.PATTERN_BYTES * 4))
    edit(2, 502)
    opened = box.live()
    checks = dict(entered=box.enter())
    edit(4, 501)
    names = sources(1, 1, -1, -1, -1, 1)
    checks["all_there"] = names == ["BUILD MODE", "001 Init Pattern", "002 Init Pattern", "001 Init Pattern", "BUILD MODE", "250 Init Pattern", "BUILD MODE"] or names
    before, after, changed = copy(4, 6)
    checks["workspace"] = changed == [6] and part_of(after, 6) == part_of(before, 4) or changed
    names = sources(1)
    before, after, changed = copy(2, 8)
    checks["opened_pattern"] = names[-1] == "001 Init Pattern" and changed == [8] and part_of(after, 8) == part_of(opened, 2) or (names, changed)
    names = sources(1)          # the screen stayed open: it goes on from the last source
    before, after, changed = copy(3, 6)
    checks["other_pattern"] = names[-1] == "002 Init Pattern" and changed == [6] and part_of(after, 6) == part_of(bank[spec.PATTERN_BYTES:], 3) or (names, changed)
    checks["bank_kept"] = bytes(box.m.uc.mem_read(rig.c.BANK, spec.PATTERN_BYTES * 4)) == bank
    checks["left"] = box.leave()
    names = sources(1, -1, -1, 1)
    checks["outside_as_before"] = names == ["001 Init Pattern", "002 Init Pattern", "001 Init Pattern", "250 Init Pattern", "001 Init Pattern"] or names
    before, after, changed = copy(2, 9)
    # Two bytes (+0xB and +0x24) come out as 0 here where the source has 255, on the firmware without these hooks too.
    plain = lambda part: part[:0xB] + part[0xC:0x24] + part[0x25:]     # noqa: E731
    checks["outside_copy"] = changed == [9] and plain(part_of(after, 9)) == plain(part_of(before, 2)) or changed
    checks["clean"] = not box.m.asserts
    return checks


def case_presets(payload):
    """SAVE PRESET writes a pattern file without what plays the step's input, LOAD PRESET brings pattern and options back."""
    box = booted(payload)
    checks = dict(entered=box.enter())
    live = box.u32(rig.c.PATPTR) + 4
    folder = "KORG/blechtribe/Build"

    def edit(part, sample):
        box.m.uc.mem_write(live + 0x808 + 0x330 * part, struct.pack("<H", sample))
        box.m.uc.mem_write(live + 0x830 + 0x330 * part, bytes((1, 96, 100, 1, 61)))

    def page(number):
        while box.word("PAGE") != number:
            box.tap("left", 0.4)

    def on_card():
        volume = fat32.Volume(bytes(box.m.mmc.card.medium.data))
        return {e.name: volume.read(f"{folder}/{e.name}") for e in volume.listdir(folder)}

    page(LOAD_PRESET)
    box.tap("menu", 0.5)
    checks["no_presets"] = (box.word("PROMPT"), box.word("WSTEP"), box.word("NOTE")) == (0, 0xFF, 0)
    empty = box.live()
    checks["starts_without_a_beat"] = not any(part_of(empty, part)[0x30 + 12 * step] for part in range(16) for step in range(64))
    edit(4, 501)
    edit(5, box.word("SLOT_W"))
    box.set_word("SEL", 7)
    saved = box.live()
    page(SAVE_PRESET)
    box.tap("menu", 0.5)
    checks["asks_a_name"] = box.word("PROMPT") == 5
    box.turn(1)
    box.tap("write", 0.2)
    checks["saved"] = box.idle(5.0) and box.word("NOTE") == 13 or (box.word("PROMPT"), box.word("NOTE"))
    files = on_card()
    checks["file"] = list(files) == ["QRESET.e2spat"] or list(files)
    data = next(iter(files.values()))
    checks["header"] = len(data) == 0x4100 and data[:4] == b"KORG" and data[0x10:0x1A] == b"e2sampler\0" and data[0x28] == 7
    block = data[0x100:]
    checks["pattern"] = block[:4] == b"PTST" and block[0x10:0x16] == b"QRESET" and part_of(block, 4) == part_of(saved, 4)
    checks["input_left_out"] = part_of(block, 5) == part_of(empty, 5)
    box.run(2.5)
    box.tap("menu", 0.5)
    box.tap("write", 0.5)
    checks["asks_to_replace"] = box.word("PROMPT") == 6
    box.tap("exit", 0.3)
    checks["back_to_the_name"] = box.word("PROMPT") == 5
    edit(6, 500)
    saved = box.live()
    box.tap("write", 0.5)
    box.tap("menu", 0.2)
    checks["replaced"] = box.idle(5.0) and box.word("NOTE") == 13 and part_of(on_card()["QRESET.e2spat"][0x100:], 6) == part_of(saved, 6)
    box.run(2.5)
    edit(4, 999)
    edit(9, 500)
    changed = box.live()
    box.set_word("SEL", 3)
    page(LOAD_PRESET)
    box.tap("menu", 0.5)
    checks["asks_first"] = box.word("PROMPT") == 7
    box.tap("exit", 0.3)
    checks["exit_keeps_it"] = box.word("PROMPT") == 0 and part_of(box.live(), 9) == part_of(changed, 9)
    box.tap("menu", 0.5)
    box.tap("write", 0.2)
    checks["loaded"] = box.idle(5.0) and (box.word("NOTE"), box.word("PAGE"), box.word("SEL")) == (14, 0, 7) or (box.word("NOTE"), box.word("PAGE"), box.word("SEL"))
    now = box.live()
    checks["sound_back"] = all(part_of(now, n) == part_of(saved, n) for n in (4, 6)) and part_of(now, 9) == part_of(empty, 9)
    box.run(2.5)
    page(LOAD_PRESET)
    box.tap("menu", 0.3)
    checks["unchanged_loads_at_once"] = box.idle(5.0) and (box.word("PROMPT"), box.word("PAGE")) == (0, 0)
    edit(4, 502)
    changed = box.live()
    box.m.eject_card()
    box.run(2.5)
    page(SAVE_PRESET)
    box.tap("menu", 0.5)
    box.tap("write", 0.3)
    checks["no_card"] = box.idle(5.0) and box.word("NOTE") in (7, 9) and box.word("PROMPT") == 5 or (box.word("NOTE"), box.word("PROMPT"))
    checks["work_kept"] = part_of(box.live(), 4) == part_of(changed, 4)
    checks["clean"] = not box.m.asserts
    return checks


def case_plugins(payload):
    """PLUGINS opens an app of the card inside Build Mode; the app gets keys and dial, EXIT comes back and the next take runs."""
    asked = node_requests()
    programs, runtime = asked["programs"], script_vm.build(asked["include"]).symbols
    card = script_cases.archive([bytes.fromhex(programs[name]["blob"]) for name in PLUGINS])
    box = booted(payload, extra={script_cases.CARD_FILE.lstrip("/"): card.hex()})
    checks = dict(entered=box.enter())
    entry = script_cases.plugin_entry(box.dev, script_hooks.RUNTIME, 1)
    keys = lambda: script_cases.variables(box.dev, entry, programs["Keys"])     # noqa: E731
    opened = lambda: box.u32(script_hooks.RUNTIME + runtime["RT_APPS"])     # noqa: E731
    number, live = box.u32(box.u32(PLAYER_PTR) + 0x318), box.live()
    box.tap("left", 0.5)
    checks["page"] = (box.word("PAGE"), menu_page(box), opened()) == (PLUGIN_PAGE, (1, 0), 0)
    page = box.dev.fb()
    box.turn(1)
    checks["next_name"] = box.dev.fb() != page
    page = box.dev.fb()
    box.tap("menu", 0.5)
    checks["opens"] = opened() == entry and keys()["opens"] == 1
    fb = box.dev.fb()
    checks["its_picture"] = [bool(fb[128 * row + 20]) for row in range(8)] == [False] + [True] * 5 + [False] * 2 or [fb[128 * row + 20] for row in range(8)]
    box.turn(2)
    for key in ("write", "menu", "right"):
        box.tap(key, 0.3)
    got = keys()
    checks["it_gets_the_input"] = (got["clicks"], got["writes"], got["menus"], got["arrows"]) == (2, 1, 1, 1) or got
    checks["build_mode_does_not"] = (box.word("PAGE"), box.word("PROMPT"), box.word("WSTEP"), menu_page(box), opened()) == (
        PLUGIN_PAGE, 0, 0xFF, (1, 0), entry)
    checks["pattern_stays"] = box.u32(box.u32(PLAYER_PTR) + 0x318) == number and box.live()[0x100:] == live[0x100:]
    box.chord("shift", "rec")
    checks["no_resampling"] = not box.window() and box.tword() == 0 or (box.window(), box.tword())
    box.tap("play", 0.5)
    checks["plays"] = box.tword() == 1
    box.tap("stop", 0.5)
    box.tap("exit", 0.5)
    checks["exit_comes_back"] = (opened(), box.word("PAGE"), box.word("PROMPT"), keys()["closes"]) == (0, PLUGIN_PAGE, 0, 1)
    checks["page_again"] = box.dev.fb() == page
    box.turn(-1)
    box.tap("menu", 1.0)
    checks["spectrum_opens"] = opened() == script_cases.plugin_entry(box.dev, script_hooks.RUNTIME, 0)
    box.tap("exit", 0.1)
    box.tap("exit", 0.3)
    checks["start_page"] = (box.word("PAGE"), box.word("PROMPT")) == (0, 0)
    checks["records_after_it"] = box.record() is not None and box.word("PROMPT") == 2 or (box.word("NOTE"), box.word("WHY"))
    box.tap("exit", 0.5)
    checks["left"] = box.leave()
    checks["clean"] = not box.m.asserts
    return checks


def case_install_aborted(payload):
    """The swap ends in the middle of loading a result: the take, the pattern and the keys stay, and it can be left."""
    box = booted(payload, record_dsp=True)
    before = box.live()
    checks = dict(entered=box.enter())
    w = box.word("SLOT_W")
    box.tap("write", 0.0)
    checks["records"] = box.recording()
    box.feed_recording()
    checks["installing"] = box.until(lambda: box.word("ORDER") == orders.INSTALL and box.word("OPHASE") == 2, 15.0, 0.005)
    mode = rig.c.spec.STATE + rig.c.spec.OFF["MODE"]
    box.m.uc.mem_write(mode, (2).to_bytes(4, "little"))
    checks["asks"] = box.until(lambda: box.word("PROMPT") == 2 and box.word("BUSY") == 0, 25.0) or (box.word("WSTEP"), box.word("ORDER"), box.word("RESULT"))
    checks["take_kept"] = (box.word("ACTIVE"), box.row(1)[0] != 0) == (4, True)
    entry = box.u32(rig.c.spec.DIR + w * 16 + 12)
    checks["no_cache_entry"] = entry != box.state("GEN") or (entry, box.state("GEN"))
    box.m.uc.mem_write(mode, (1).to_bytes(4, "little"))
    box.run(1.0)
    checks["left"] = box.leave() or (box.word("ORDER"), box.word("LOW"), box.word("PROMPT"))
    checks["pattern_back"] = box.live() == before
    checks["no_half_sample"] = not box.resident(w) and box.no_overlap()[0]
    checks["clean"] = not box.m.asserts
    return checks


def case_save_no_card(payload):
    """The card is gone when the result is saved: the name page comes back with the result, and saves once the card is there again."""
    box = booted(payload, record_dsp=True)
    checks = dict(entered=box.enter())
    checks["recorded"] = box.record() is not None
    w, result = box.word("SLOT_W"), box.result(1)
    box.turn(1)
    box.tap("write", 0.0)
    checks["name_page"] = box.until(lambda: box.word("PROMPT") == 3, 10.0)
    target = box.word("TARGET")
    before = library(box, payload)
    card = box.m.mmc.card
    box.m.eject_card()
    box.run(0.5)
    box.tap("write", 0.0)
    box.run(0.1)
    checks["told"] = box.idle(40.0) and (box.word("PROMPT"), box.word("NOTE"), box.word("ACTIVE")) == (3, 7, 4) or (box.word("PROMPT"), box.word("NOTE"), box.word("ACTIVE"))
    checks["place_free"] = not box.resident(target)
    checks["result_back"] = box.on_dsp(w, len(result)) == result
    box.m.insert_card(card)
    box.run(4.0)
    checks["card_as_it_was"] = library(box, payload) == before
    box.tap("write", 0.0)
    checks["saved"] = box.until(lambda: box.word("ACTIVE") == box.word("LOW") == 0xFFFFFFFF, 40.0) or (box.word("PROMPT"), box.word("NOTE"), box.state("MODE"))
    box.run(1.0)
    after = library(box, payload)
    checks["one_new"] = set(after) - set(before) == {target} or sorted(after)
    checks["its_pcm"] = target in after and result in after[target][:len(result) + 0x1000]
    checks["clean"] = not box.m.asserts
    return checks


def case_save_points(payload):
    """A result with a loop and without its silence keeps start, loop and end on the card and in the sample memory."""
    box = booted(payload, record_dsp=True)
    checks = dict(entered=box.enter())
    box.set_word("LOOP", 12000)
    box.set_word("SET", 2 | 3 << 2)
    checks["recorded"] = box.record() is not None
    entry, size = box.row(1)[:2]
    head = bytes(box.m.uc.mem_read(entry, 0x4A0))
    start, loop, end = struct.unpack_from("<3I", head, 0x28)
    first, last, loops = box.row(1)[4:7]
    checks["points"] = (start, loop, end, head[0x34]) == (2 * first, 2 * (loops - first), 2 * (last - 1 - first), 0) or (start, loop, end, head[0x34])
    checks["cut"] = (first, last) == (300, LEAD + 24002 - 500) or (first, last)
    on_w = box.points(box.word("SLOT_W"))
    box.turn(1)
    box.tap("write", 0.0)
    checks["name_page"] = box.until(lambda: box.word("PROMPT") == 3, 10.0)
    target = box.word("TARGET")
    box.tap("write", 0.0)
    checks["left"] = box.until(lambda: box.word("ACTIVE") == box.word("LOW") == 0xFFFFFFFF, 40.0)
    box.run(1.0)
    saved = library(box, payload).get(target, b"")[:size + 0x1000]
    checks["on_the_card"] = head[0x28:0x34] in saved
    if box.resident(target):
        here = box.points(target)
        checks["in_memory"] = [v - here[0] for v in here[1:3]] == [v - on_w[0] for v in on_w[1:3]] or here[1:] == on_w[1:] or (here, on_w)
    checks["clean"] = not box.m.asserts
    return checks


def case_other_samples(payload):
    """Another sample on part 1 loads beside slot W, which stays with the result of the step before."""
    box = booted(payload, record_dsp=True)
    checks = dict(entered=box.enter())
    w = box.word("SLOT_W")
    checks["recorded"] = box.record() is not None
    result = box.result(1)
    box.tap("write", 0.0)
    checks["next_step"] = box.idle() and box.word("STEP") == 2
    box.set_parts(box.u32(rig.c.PATPTR) + 4, [501])
    checks["loaded"] = box.until(lambda: box.resident(501), 8.0)
    box.tap("play", 2.0)
    box.tap("stop", 0.5)
    checks["w_stays"] = box.on_dsp(w, len(result)) == result and box.save_locked(w)
    checks["no_overlap"] = box.no_overlap()[0]
    checks["records_on"] = box.record(1) is not None and box.word("PROMPT") == 2
    checks["left"] = box.leave()
    checks["w_free"] = not box.resident(w) and not box.save_locked(w)
    checks["clean"] = not box.m.asserts
    return checks


def takes_with_all(box, slots):
    """For every recording that starts from now on: the samples of `slots` that are not in the sample memory by then."""
    missing = []
    box.m.uc.hook_add(unicorn.UC_HOOK_CODE, lambda *_: missing.append([s for s in slots if not box.resident(s)]),
                      begin=rig.START_TAKE, end=rig.START_TAKE)
    box.m.uc.ctl_flush_tb()
    return missing


def case_take_waits_samples(payload):
    """A take starts when every sample of its pattern is loaded: right after a change, and for an older step whose samples went out."""
    slots = [501, 502, 503]
    box = rig.Box(payload, None, SAMPLES | {502: ("third", 20001), 503: ("fourth", 2003)}, [500], record_dsp=True)
    checks = dict(entered=box.enter())
    checks["not_there"] = not any(box.resident(s) for s in slots) or [s for s in slots if box.resident(s)]
    missing = takes_with_all(box, slots)
    box.set_parts(box.u32(rig.c.PATPTR) + 4, slots + [900])     # nothing is on 900: it holds nothing up
    box.tap("write", 0.0)
    checks["waits"] = box.word("BUSY") == 2 and box.word("ACTIVE") == 1
    box.tap("exit", 0.1)
    checks["called_off"] = box.idle(1.0) and (box.word("ACTIVE"), box.word("PROMPT"), missing) == (1, 0, [])
    checks["recorded"] = box.record(1, 30.0) is not None and box.word("PROMPT") == 2
    checks["first_take"] = missing == [[]] or missing
    box.tap("write", 0.0)
    checks["next_step"] = box.idle() and box.word("STEP") == 2
    checks["unload"] = box.order(orders.UNLOAD, entry=1) == 1 and not any(box.resident(s) for s in slots)
    box.turn(-1)
    box.run(0.1)
    uc = box.m.uc
    uc.mem_write(box.u32(rig.c.PATPTR) + 4 + 0x900, bytes([99]))
    box.turn(1)
    box.run(0.6)
    checks["marked"] = box.word("FLAGS") & 1 == 1 and box.word("STEP") == 2
    checks["unload_again"] = box.order(orders.UNLOAD, entry=1) == 1 and not any(box.resident(s) for s in slots)
    del missing[:]
    box.tap("write", 0.0)
    checks["again"] = box.recording(30.0) and box.word("STEP") == 1
    checks["second_take"] = missing == [[]] or missing
    box.feed_recording(4)
    checks["chain_done"] = box.idle(30.0) and (box.word("STEP"), box.word("ACTIVE"), box.word("FLAGS") & 1) == (2, 1, 0)
    checks["left"] = box.leave()
    checks["clean"] = not box.m.asserts
    return checks


def case_outside_clock(payload):
    """Under an external MIDI clock at 125 BPM the take is as long as four steps of that clock, whatever the pattern's tempo says."""
    box = rig.ClockedBox(payload, None, SAMPLES, [500], record_dsp=True)
    checks = dict(entered=box.enter() and box.tword() == 0)     # the first look runs firmware code, which would hold back a pulse
    box.clock(125)
    box.run(1.0)
    checks["follows"] = box.dev.call(spec.FIRMWARE["CLOCK_MODE"], 0xC0340370) == 3
    pcm = box.record()
    checks["recorded"] = pcm is not None and box.word("PROMPT") == 2 or (box.word("NOTE"), box.word("WSTEP"), box.tword())
    if box.result(1):
        start, end = box.row(1)[4:6]
        checks["length"] = abs(end - start - 23040) <= 150 or (start, end)
        checks["start"] = LEAD <= start <= LEAD + 1500 or start
    box.clock(None)
    box.tap("exit", 0.0)
    checks["dropped"] = box.idle() and box.word("ACTIVE") == 1
    checks["left"] = box.leave()
    checks["clean"] = not box.m.asserts
    return checks


def case_chain(payload):
    """CHAIN TO and SYNC GROUP set in the workspace lead nowhere: it runs on, playing or with REC, and no pattern of the bank changes."""
    box = booted(payload)
    uc = box.m.uc
    running = box.u32(PLAYER_PTR) + 0x318
    number = box.u32(running)
    target = PATTERN_BANK + (number + 1) * spec.PATTERN_BYTES
    uc.mem_write(target + GROUP_AT, struct.pack("<H", 7))
    checks = dict(entered=box.enter())
    live = box.u32(rig.c.PATPTR) + 4
    uc.mem_write(box.u32(GLOBALS) + CHAIN_MODE, b"\1")
    uc.mem_write(live + FACTORY_LENGTH, b"\0")     # one bar, 2 s
    uc.mem_write(live + rig.c.CHAIN_TO, struct.pack("<HH", number + 2, 1))
    uc.mem_write(live + GROUP_AT, struct.pack("<H", 7))
    bank = bytes(uc.mem_read(PATTERN_BANK, 250 * spec.PATTERN_BYTES))

    def stays():
        found = dict(number=box.u32(running) == number, name=box.live()[0x10:0x1A] == b"BUILD 1/1\0",
                     bank=bytes(uc.mem_read(PATTERN_BANK, len(bank))) == bank)
        return all(found.values()) or found
    box.tap("play", 5.0)
    checks["plays"] = box.tword() == 1
    checks["playing"] = stays()
    box.tap("stop", 0.5)
    box.tap("rec", 0.2)
    box.tap("play", 5.0)
    checks["records"] = box.tword() == 4 or box.tword()
    checks["recording"] = stays()
    box.tap("stop", 0.5)
    checks["left"] = box.leave()
    checks["bank_after"] = bytes(uc.mem_read(PATTERN_BANK, len(bank))) == bank
    checks["clean"] = not box.m.asserts
    return checks


class RecordingDsp(usb.CaptureModel):
    """The capture ring that stands still while the DSP records (mailbox command 0x3B). `orders`: what the recording and the capture were told."""

    def __init__(self, machine):
        super().__init__(machine)
        self.orders = []

    def answers(self, addr):
        self.advance()
        return any(start <= addr < start + size for start, size in ((self.at["state"], 44), (self.at["ring"], self.BYTES)))

    def message(self, words):
        super().message(words)
        if words[1] == 0x3B:
            self.sampling(bool(words[2]))
        if words[1] in (0x37, 0x3B):
            self.orders.append((words[1], bool(words[2])))


def case_usb_sound(payload):
    """A computer listens over USB: the take is the same, the sound pauses for it and goes on by itself, also when the listening begins during the take."""
    box = booted(payload, record_dsp=True, extra={usb.BLECH_FILE: "31", menu_cases.SETTINGS_PATHS[0]: usb.settings_file(7).hex()})
    dsp = box.m.dsp_model = RecordingDsp(box.m)
    line = box.m.usb
    box.m.usb_connect()
    box.run(0.6)
    checks = dict(sound_interface=len(usb.interfaces(line.config_desc)) == 2)

    def take(name, number, listen_first):
        """One take, dropped with EXIT; the computer listens from before it, or from its first moments on."""
        if listen_first:
            line.read_sound(True, box.m.time_ns)
            box.run(0.5)
            checks[f"{name}_heard_before"] = usb.status(box.dev)[0] == usb.SOUND
        box.tap("write", 0.0)
        checks[f"{name}_records"] = box.recording() or box.word("NOTE")
        written = len(dsp.uploads)
        if not listen_first:
            line.read_sound(True, box.m.time_ns)
        box.run(0.1)                            # what was read before the take is on its way until here
        line.sound.clear()
        box.run(0.1)
        checks[f"{name}_sound_waits"] = usb.status(box.dev)[0] == usb.BLOCKED and len(line.sound) > 10000 and not any(line.sound)
        at = dsp.at["state"]
        checks[f"{name}_dsp_untouched"] = (box.tword() == rig.RECORDS and dsp.orders[-1] == (0x3B, True)
                                           and not [w for w in dsp.uploads[written:] if at <= w[1] < at + 44]) or (box.tword(), dsp.orders)
        pcm = box.feed_recording(number)
        checks[f"{name}_ends"] = box.idle(20.0)
        frames, result = box.word("FRAMES"), box.result(1)
        checks[f"{name}_same"] = frames == 24000 and result is not None and close_to(result[LEAD * 2:], shaped(pcm[LEAD * 2:], frames))
        box.run(0.2)
        line.sound.clear()
        box.run(0.3)
        silent, count, same = usb.heard(box.dev, bytes(line.sound)[4096:])
        checks[f"{name}_goes_on"] = (usb.status(box.dev)[0], silent, same) == (usb.SOUND, 0, True) and count > 10000 or (usb.status(box.dev), silent, count, same)
        box.tap("exit", 0.0)
        checks[f"{name}_dropped"] = box.idle()
        line.read_sound(False, box.m.time_ns)
        box.run(2.5)
        checks[f"{name}_capture_ends"] = not dsp.on

    checks["entered"] = box.enter()
    take("listening", 0, True)
    take("joining", 1, False)
    checks["clean"] = not (box.m.asserts or dsp.faults or line.faults) or (box.m.asserts, dsp.faults, line.faults)
    return checks


def case_lights(payload):
    """The pads and the selected part's lights show the pattern that is open: the empty one on the way in, the old one after leaving."""
    box = booted(payload)
    box.tap("exit")
    uc, manager = box.m.uc, box.u32(rig.LED_MANAGER)
    first_pad, write, lpf, hpf = 0x2C, 0x0B, 0x0C, 0x0D
    steps = [0, 3, 7, 10, 14]

    def lights():
        """What the firmware wants the 88 LEDs to be; WRITE's breathes."""
        return [uc.mem_read(manager + 0x4E + 8 * led, 1)[0] if led != write else 0 for led in range(88)]

    def red(state):
        return [n for n in range(16) if state[first_pad + 2 * n]]

    def shows_pattern(name, want_steps, want_filter):
        state = lights()
        checks[f"{name}_steps"] = red(state) == want_steps or red(state)
        checks[f"{name}_filter"] = (state[lpf], state[hpf]) == want_filter or (state[lpf], state[hpf])
        checks[f"{name}_on_panel"] = all(sent.get(first_pad + 2 * n, 0) == state[first_pad + 2 * n] for n in range(16)) or sent
        box.dev.call(spec.FIRMWARE["PATTERN_LIGHTS"], manager)
        after = lights()
        checks[f"{name}_nothing_stale"] = after == state or {led: (state[led], after[led]) for led in range(88) if state[led] != after[led]}

    checks, sent = {}, box.lights()
    for key in (PANEL_HPF, PANEL_SEQUENCER):
        box.m.press(key, True)
        box.run(0.1)
        box.m.press(key, False)
        box.run(0.4)
    for step in steps:
        box.pad(step, 0.1)
    shows_pattern("before", steps, (0, 255))
    checks["entered"] = box.enter()
    box.run(0.5)
    shows_pattern("open", [], (255, 0))
    checks["left"] = box.leave()
    box.run(0.5)
    shows_pattern("left", steps, (0, 255))
    checks["clean"] = not box.m.asserts
    return checks


GROUPS = (case_skeleton, case_orders, case_enter_leave, case_keys, case_refused, case_leave_running, case_abort, case_pages, case_take,
          case_audition, case_take_stopped, case_layers, case_save, case_options, case_memory,
          case_any_page, case_install_aborted, case_save_no_card, case_save_points, case_other_samples, case_take_waits_samples, case_outside_clock,
          case_chain, case_copy_part, case_presets, case_plugins, case_usb_sound, case_lights)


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
