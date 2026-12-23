# SPDX-License-Identifier: GPL-2.0-only
"""Emulator checks for the boot menu (tools/patch/script_bootmenu.s, docs/hintergrund/boot-menue.md).

check.py runs `cases` on every patched copy that carries the BLECH menu, red and blue. MENU held alone at power-on lists the
*.VSB files of KORG/blechtribe/System; the wheel chooses, MENU asks, EXIT goes back and in the list starts as usual; WRITE
loads the file into RAM and starts it from the reset path. A start without MENU, with EXIT held too, with no folder, and every
file that is not a whole sampler firmware go on with the running image. The started image boots to the main screen, the flash
sees no erase and no program command on the way, and a panel turned during the start does not stop it. With e2sSample.all on the
card the loading bar holds the start image on the display before the menu opens; the menu still draws. With nine files every
step moves the choice by one and stops at both ends, and WRITE starts each of the nine. The name does not matter: lowercase,
spaces, an umlaut, digits only and a name longer than the menu keeps are listed and started (opened by the short name).

Both builds take only a file with the Sampler's head. Red and Hacktribe compare the first 0x80 bytes of the image with the running one,
the blue only the first 0x78: the word at 0x78 calls the build's main and differs between the blue and the Sampler builds, so a
file whose image differs only behind 0x78 starts on the blue and is refused on the red. With E2_RED_BLECH_VSB set to a patched red
BLECH copy the blue's cases also start that file from the menu and follow it to its main screen (test/emulator-boot-chain.test.mjs
runs it in CI), and a red copy of the other red build starts it the same way (Korg's red BLECH from a Hacktribe BLECH and back). Both compares leave out
the IRQ vector's literal at 0x34, which the running start rewrote: page 0 is 0xC0000000's first page (machine.py).

    tools/emu/.venv/bin/python tools/emu/boot_menu_cases.py cases --patched NEW.VSB [--only N]
"""

import argparse
import json
import os
import struct
import sys
from pathlib import Path

import unicorn
import unicorn.arm_const as arm

import fat32
import firmware
import lifetime
import machine
import menu_cases
import parallel
import sampleset
import synth_probe
from sdcard import MemoryMedium, SDCard
from splash_cases import Dev

STATE = 0xC0190100 + 0xE00      # MG_WORK + BM_AT, the same on every build
MAGIC = 0x544F4F42
MENU, EXIT, WRITE = 0x09, 0x0D, 0x0E
PART_PREV, PART_NEXT = 0x0B, 0x0F
KILL = menu_cases.KILL
FOLDER = "KORG/blechtribe/System"
RESET = 0xC0000070
UPDATE_SCREEN = 44              # "SOFTWARE UPDATE / press ENTER", also the start's answer to a mark at flash 0x220000 it does not take
CODE = 0xF0000
CODE_BLUE = 0xDE000             # the blue's start writes from 0xC00DEC38 on (emulator)
BLUE_READ = 0x19DD4             # the blue's flash driver, read: offset in the image, its first two words, where script_bootblue.s sends it
BLUE_ENTRY = (0xE92D4800, 0xE28DB004)
BLUE_CODE = 0xC27FF000
HEADER = (b"KORG SYSTEM FILE" + b"E2S" + bytes(13) + b"SYSTEM\0\0" + bytes.fromhex("00010202000124ff")).ljust(0x100, b"\0")
TITLE = b"START FROM CARD\0"
TAIL = 0x7C                     # the image's word behind the call of main (bl to itself); the blue compares the image up to 0x78 only
IRQ_LITERAL = 0x34              # the reset path writes the IRQ vector's literal at 0 + 0x34, which is 0xC0000034 (machine.py)


def has_hooks(payload):
    return menu_cases.has_menu(payload) and TITLE in payload


def blue(payload):
    return firmware.is_synth(payload)


def entry(name, ok, detail):
    return {"id": f"bootmenu:{name}", "ok": bool(ok), "detail": str(detail)}


def vsb(payload, header=HEADER):
    return header + payload


def marked(payload, letter=b"X"):
    """The image with one letter of the menu's title changed: shows in RAM which image runs."""
    at = payload.index(TITLE)
    return payload[:at] + b"START FROM CAR" + letter + payload[at + 15:]


def card(files):
    image = fat32.format_image(64 * 1024 * 1024)
    volume = fat32.Volume(image)
    for path, data in files.items():
        volume.write(path, data)
    volume.close()
    return SDCard(MemoryMedium(bytearray(image)))


SETTLED = {}


def settled(payload):
    """The blue writes one sector of a blank flash at its first start: the flash after a start without keys, so that a flash write
    in a case is one of the menu's. None on the red, whose start writes nothing there."""
    if not blue(payload):
        return None
    if payload not in SETTLED:
        dev = Dev(payload, None, 0)
        dev.m.run_until(2.0)
        SETTLED[payload] = bytes(dev.m.flash.mem)
    return SETTLED[payload]


def boot(payload, files, held=0x200, seconds=1.0, from_power_on=False):
    """`seconds` run after the loading screens of Korg's builds (Dev.run); with `from_power_on` they count from power-on, where the
    menu's message of 1.5 s is still up (on Korg's red the loading screens end behind it)."""
    dev = Dev(payload, settled(payload), held)
    dev.card = card(files)
    dev.m.insert_card(dev.card)
    if from_power_on:
        dev.m.run_until(seconds)
    else:
        dev.run(seconds)
    dev.m.held = 0                  # the panel's answer to the next start: the keys are up by then
    return dev


def state(dev):
    """(active, key, sel, count, phase, msg, top, down lo, down hi)"""
    return struct.unpack("<9I", dev.read(STATE, 36))


def up(dev, key, wait=0.3):
    dev.m.press(key, False)
    dev.run(wait)


def msg(dev, text):
    """The address of a message text in the running image (the English texts of the runtime)."""
    at = dev.read(0xC0000000, 0x200000).find(text.encode() + b"\0")
    return 0xC0000000 + at if at >= 0 else None


def tail_changed(payload):
    """The image with the word at TAIL changed from `bl` to itself into `b` to itself: it never runs (main does not return)."""
    return payload[:TAIL] + struct.pack("<I", 0xEAFFFFFE) + payload[TAIL + 4:]


def follow(dev):
    """From the jump on, the emulator takes the places of the build that now runs (the blue's menu starting a red file)."""
    m = dev.m

    def jumped(u, a, s, d):
        image = bytearray(u.mem_read(0xC0000000, 0x200000))
        locked = struct.unpack_from("<II", image, BLUE_READ) == (0xE51FF004, BLUE_CODE)
        if locked:                  # the blue as script_bootblue.s changes it in RAM: known by the words that were there
            image[BLUE_READ:BLUE_READ + 8] = struct.pack("<II", *BLUE_ENTRY)
        p = firmware.identify(bytes(image))
        if p.build != m.profile.build:
            if locked:
                p.sites["flash_read"] = BLUE_CODE + 8   # behind the branch that serves the sounds from RAM
            m.profile, dev.synth = p, p.build == "synth"
            m.ENTRIES = (p.assert_handler, p.flash_read, p.dsp_upload, p.tx_full)
            u.ctl_set_exits(list(m.ENTRIES))
            u.ctl_flush_tb()
    m.uc.hook_add(unicorn.UC_HOOK_CODE, jumped, begin=RESET, end=RESET)
    m.uc.ctl_flush_tb()


def runs(dev, image):
    """The code below the firmware's data (the start writes from 0xC00F8E64 on) and the menu's title are those of `image`; the IRQ
    vector's literal at 0x34 is the one the start wrote (IRQ_LITERAL)."""
    at, code = image.index(b"START FROM CAR"), CODE_BLUE if blue(image) else CODE
    ram = dev.read(0xC0000000, code)
    return (ram[:IRQ_LITERAL] + ram[IRQ_LITERAL + 4:] == image[:IRQ_LITERAL] + image[IRQ_LITERAL + 4:code]
            and dev.read(0xC0000000 + at, 16) == image[at:at + 16])


def title_px(dev):
    return sum(dev.px(x, y) for y in range(1, 8) for x in range(4, 94))


def shown(dev):
    """The LCD's top row is the one the menu drew into the firmware's display buffer (and not the start image's); the rows below
    may be a frame behind (the marked name)."""
    top = dev.fb()[:128]
    return any(top) and top == dev.read(0xC031B310, 128)


def until_off(dev, limit=8.0):
    t = 0.0
    while state(dev)[0] == MAGIC and t < limit:
        dev.run(0.25)
        t += 0.25
    return t


def resets(dev):
    hits = []
    dev.m.uc.hook_add(unicorn.UC_HOOK_CODE, lambda u, a, s, d: hits.append(dev.m.time_ns), begin=RESET, end=RESET)
    dev.m.uc.ctl_flush_tb()
    return hits


def flash_writes(dev):
    c = dev.m.flash.commands
    return sum(n for k, n in c.items() if k not in (0x03, 0x0B, 0x05, 0x9F, 0x06, 0x04))


def files_two(payload):
    return {f"{FOLDER}/Alpha.VSB": vsb(marked(payload)), f"{FOLDER}/beta.vsb": vsb(payload), f"{FOLDER}/notes.txt": b"x",
            f"{FOLDER}/._Alpha.VSB": b"mac".ljust(4096, b"\0"), f"{FOLDER}/ORIGINAL.BIN": b"bin", f"{FOLDER}/Old.VSB/x.bin": b"folder"}


# ---- groups --------------------------------------------------------------------------------------------------------------
def case_without_key(payload, flash=None):
    dev = boot(payload, files_two(payload), held=0, seconds=2.0)
    s = state(dev)
    return [entry("no_key_no_menu", s[0] != MAGIC and dev.screen()["number"] == 1 and not dev.m.asserts,
                  f"state {s[:5]}, screen {dev.screen()['number']}")]


def case_kill_switch(payload, flash=None):
    dev = boot(payload, files_two(payload), held=0x200 | KILL, seconds=2.0)
    s = state(dev)
    return [entry("menu_and_exit_kill_switch_wins", s[0] != MAGIC and not dev.m.asserts, f"MENU + EXIT held: state {s[:5]}")]


def case_list(payload, flash=None):
    out = []
    dev = boot(payload, files_two(payload))
    s, px = state(dev), title_px(dev)
    names = [dev.read(0xC3BF0600 + 0x40 * i, 16).split(b"\0")[0] for i in range(min(s[3], 16))]
    out.append(entry("menu_lists_vsb_files", s[0] == MAGIC and s[3] == 2 and set(names) == {b"Alpha.VSB", b"beta.vsb"} and px > 20
                     and s[4] == 0, f"state {s[:5]}, names {names}, {px} title pixels"))
    up(dev, MENU)
    dev.turn(1)
    a = state(dev)[2]
    dev.turn(1)
    b = state(dev)[2]
    dev.turn(-1)
    c = state(dev)[2]
    dev.press("edit_next")
    d = state(dev)[2]
    out.append(entry("wheel_and_edit_choose", (a, b, c, d) == (1, 1, 0, 1), f"choice after +1, +1, -1, EDIT >: {(a, b, c, d)}"))
    dev.press(MENU)
    asked = state(dev)[4]
    dev.press(EXIT)
    back = state(dev)
    out.append(entry("exit_on_question_back_to_list", asked == 1 and back[0] == MAGIC and back[4] == 0,
                     f"phase after MENU {asked}, after EXIT {back[4]}, active {back[0] == MAGIC}"))
    hits = resets(dev)
    dev.press(EXIT)
    took = until_off(dev)
    dev.run(3.0)
    out.append(entry("exit_in_list_starts_as_usual", state(dev)[0] != MAGIC and not hits and dev.screen()["number"] == 1
                     and runs(dev, payload) and not dev.m.asserts,
                     f"off after {took} s, resets {len(hits)}, screen {dev.screen()['number']}"))
    return out


def case_no_folder(payload, flash=None):
    out = []
    for name, files in (("no_folder", {}), ("empty_folder", {f"{FOLDER}/readme.txt": b"x"})):
        dev = boot(payload, files, seconds=0.9, from_power_on=True)
        s = state(dev)
        up(dev, MENU, 0.1)
        took = until_off(dev)
        dev.run(3.0)
        out.append(entry(f"{name}_starts_as_usual", s[0] == MAGIC and s[4] == 3 and s[5] == msg(dev, "NO FIRMWARE ON CARD")
                         and state(dev)[0] != MAGIC and dev.screen()["number"] == 1 and not dev.m.asserts,
                         f"state at start {s[:6]}, off after {took} s, screen {dev.screen()['number']}"))
    return out


def bad_file(payload, data, text, name, more=None, limit=150):
    dev = boot(payload, {f"{FOLDER}/Bad.VSB": data, **(more or {})})
    up(dev, MENU)
    hits = resets(dev)
    dev.press(MENU)
    dev.press(WRITE, 0.1)
    seen = None
    for _ in range(limit):
        s = state(dev)
        if s[4] == 3:
            seen = s
            break
        dev.run(0.1)
    took = until_off(dev)
    dev.run(3.0)
    return entry(f"{name}_starts_as_usual", seen is not None and seen[5] == msg(dev, text) and not hits
                 and state(dev)[0] != MAGIC and dev.screen()["number"] == 1
                 and runs(dev, payload) and not dev.m.asserts,
                 f"message state {seen and seen[:6]} (want {text}), off after {took} s, resets {len(hits)}, screen {dev.screen()['number']}")


def case_bad_files(payload, flash=None):
    short = vsb(payload)[:0x100000]
    longer = vsb(payload) + b"\0" * 16
    blue_head = vsb(payload, HEADER[:18] + b"\0" + HEADER[19:])
    vectors = vsb(payload[:0x10] + b"\0\0\0\0" + payload[0x14:])
    reset = vsb(payload[:0x70] + b"\0\0\0\0" + payload[0x74:])
    return [bad_file(payload, short, "FILE HAS WRONG SIZE", "short_file"),
            bad_file(payload, b"", "FILE HAS WRONG SIZE", "empty_file"),
            bad_file(payload, bytes(0x100), "FILE HAS WRONG SIZE", "void_file"),
            bad_file(payload, longer, "FILE HAS WRONG SIZE", "long_file"),
            bad_file(payload, blue_head, "WRONG FIRMWARE FILE", "blue_header"),
            bad_file(payload, vectors, "WRONG FIRMWARE FILE", "other_vectors"),
            bad_file(payload, reset, "WRONG FIRMWARE FILE", "other_reset_path")]


def start_chosen(payload, turn=False, chosen=None, follows=False, confirm=WRITE):
    chosen = chosen or marked(payload)
    dev = boot(payload, {f"{FOLDER}/Alpha.VSB": vsb(chosen)})
    if follows:
        follow(dev)
    up(dev, MENU)
    dev.press(MENU)
    hits = resets(dev)
    writes = flash_writes(dev)
    dev.press(confirm, 0.05)
    if turn:
        for i in range(30):
            dev.turn(1 if i % 2 else -1, wait=0.05)
    t = 0.0
    while not hits and t < 20.0:
        dev.run(0.25)
        t += 0.25
    at = dev.m.time_ns
    dev.run(6.0)
    return dev, chosen, hits, writes, at, t


def case_start(payload, flash=None):
    dev, chosen, hits, writes, at, t = start_chosen(payload)
    shown = dev.screen()["number"]
    code = runs(dev, chosen)
    return [entry("write_starts_the_file", len(hits) == 1 and code and shown == 1 and flash_writes(dev) == writes
                  and state(dev)[0] != MAGIC and not dev.m.asserts,
                  f"jump after {t} s ({len(hits)} reset path entries), the chosen image in RAM {code}, screen {shown} "
                  f"{(dev.m.time_ns - at) / 1e9:.1f} s later, flash writes {writes} -> {flash_writes(dev)}")]


def case_start_menu(payload, flash=None):
    """MENU says yes to "Are You Sure ?" as WRITE does: the same start, no flash write."""
    dev, chosen, hits, writes, at, t = start_chosen(payload, confirm=MENU)
    shown = dev.screen()["number"]
    code = runs(dev, chosen)
    return [entry("menu_starts_the_file", len(hits) == 1 and code and shown == 1 and flash_writes(dev) == writes
                  and state(dev)[0] != MAGIC and not dev.m.asserts,
                  f"jump after {t} s ({len(hits)} reset path entries), the chosen image in RAM {code}, screen {shown}, "
                  f"flash writes {writes} -> {flash_writes(dev)}")]


def case_start_turning(payload, flash=None):
    dev, chosen, hits, writes, at, t = start_chosen(payload, turn=True)
    shown = dev.screen()["number"]
    code = runs(dev, chosen)
    return [entry("start_with_the_wheel_turning", len(hits) == 1 and code and shown == 1 and not dev.m.asserts,
                  f"jump after {t} s ({len(hits)} reset path entries), the chosen image in RAM {code}, screen {shown}")]


def case_with_samples(payload, flash=None):
    """A card with e2sSample.all: the loading bar expects a load before the menu opens and, while it does, sends no page. The blue
    has neither samples nor the loading bar."""
    if blue(payload):
        return []
    out = []
    samples = {"KORG/blechtribe/Sample/e2sSample.all": sampleset.build(sampleset.sized(20, 4 * 48000))}
    dev = boot(payload, {**files_two(payload), **samples})
    s, px, lcd = state(dev), title_px(dev), shown(dev)
    out.append(entry("menu_draws_with_samples_on_card", s[0] == MAGIC and s[4] == 0 and px > 20 and lcd,
                     f"state {s[:5]}, {px} title pixels, LCD shows the menu {lcd}"))
    up(dev, MENU)
    dev.press(EXIT)
    took = until_off(dev)
    dev.run(4.0)
    out.append(entry("exit_with_samples_starts_as_usual", state(dev)[0] != MAGIC and dev.screen()["number"] == 1 and not dev.m.asserts,
                     f"off after {took} s, screen {dev.screen()['number']}"))
    dev = boot(payload, samples, seconds=0.9, from_power_on=True)
    s, lcd = state(dev), shown(dev)
    out.append(entry("no_folder_message_draws_with_samples", s[0] == MAGIC and s[4] == 3 and lcd, f"state {s[:6]}, LCD shows the message {lcd}"))
    return out


def case_start_between_messages(payload, flash=None):
    """WRITE at a few moments: the jump never cuts a 5-byte panel message (half a message made the new start's version question
    read wrong and start the panel update; without the wait for a quiet line 3 of 6 moments hung)."""
    cut = []
    for wait in (0.03, 0.07, 0.15):
        dev = boot(payload, {f"{FOLDER}/Alpha.VSB": vsb(marked(payload))})
        up(dev, MENU)
        dev.press(MENU)
        dev.run(wait)
        tx = dev.m.uart[machine.UART0]["tx"]
        at = []
        dev.m.uc.hook_add(unicorn.UC_HOOK_CODE, lambda u, a, s, d: at.append(len(tx) % 5), begin=RESET, end=RESET)
        dev.m.uc.ctl_flush_tb()
        dev.press(WRITE, 0.05)
        t = 0.0
        while not at and t < 20.0:
            dev.run(0.25)
            t += 0.25
        cut.append(at[0] if at else None)
    return [entry("jump_between_panel_messages", cut == [0, 0, 0], f"bytes of a cut message at the jump after waits 0.03/0.07/0.15 s: {cut}")]


def case_tail(payload, flash=None):
    """An image that differs from the running one only behind 0x78 (the call of main): the blue starts it, the red refuses it."""
    if not blue(payload):
        return [bad_file(payload, vsb(tail_changed(payload)), "WRONG FIRMWARE FILE", "other_tail_red")]
    dev, chosen, hits, writes, at, t = start_chosen(payload, chosen=tail_changed(marked(payload)))
    shown = dev.screen()["number"]
    code = runs(dev, chosen)
    return [entry("other_tail_starts_on_blue", len(hits) == 1 and code and shown == 1 and flash_writes(dev) == writes
                  and state(dev)[0] != MAGIC and not dev.m.asserts,
                  f"jump after {t} s ({len(hits)} reset path entries), the chosen image in RAM {code}, screen {shown}, "
                  f"flash writes {writes} -> {flash_writes(dev)}")]


def red_blech():
    path = os.environ.get("E2_RED_BLECH_VSB")
    return Path(path).read_bytes()[0x100:] if path else None


def case_red_from_blue(payload, flash=None):
    """The blue's menu starts a red BLECH copy (E2_RED_BLECH_VSB, set by test/emulator-boot-chain.test.mjs): one jump, the red image in RAM,
    no erase and no program command on the flash. Hacktribe's comes to its main screen; Korg's red checks the mark at flash 0x220000 and
    asks for SOFTWARE UPDATE over the blue's KORGelec2USR, from the menu as from power-on."""
    red = red_blech()
    if not blue(payload) or red is None:
        return []
    dev, chosen, hits, writes, at, t = start_chosen(payload, chosen=red, follows=True)
    shown, build = dev.screen()["number"], dev.m.profile.build
    code, want = runs(dev, red), UPDATE_SCREEN if firmware.identify(red).build == "stock" else 1
    return [entry("red_blech_starts_from_blue", len(hits) == 1 and code and shown == want and build == firmware.identify(red).build
                  and flash_writes(dev) == writes and not dev.m.asserts,
                  f"jump after {t} s ({len(hits)} reset path entries), red image in RAM {code}, build now {build}, screen {shown} (want {want}) "
                  f"{(dev.m.time_ns - at) / 1e9:.1f} s later, flash writes {writes} -> {flash_writes(dev)}, asserts {dev.m.asserts[:2]}")]


def case_red_from_other_red(payload, flash=None):
    """A red BLECH running starts the red BLECH copy of the other red build (E2_RED_BLECH_VSB, local only), e.g. Korg's red BLECH
    from a Hacktribe BLECH: the IRQ vector's literal at 0x34, which the running start rewrote, does not count in the compare."""
    red = red_blech()
    if blue(payload) or red is None or firmware.identify(red).build == firmware.identify(payload).build:
        return []
    dev, chosen, hits, writes, at, t = start_chosen(payload, chosen=red, follows=True)
    shown, build = dev.screen()["number"], dev.m.profile.build
    code = runs(dev, red)
    name = f"{firmware.identify(red).build}_blech_starts_from_{firmware.identify(payload).build}"
    return [entry(name, len(hits) == 1 and code and shown == 1 and build == firmware.identify(red).build
                  and flash_writes(dev) == writes and not dev.m.asserts,
                  f"jump after {t} s ({len(hits)} reset path entries), the other image in RAM {code}, build now {build}, screen {shown} "
                  f"{(dev.m.time_ns - at) / 1e9:.1f} s later, flash writes {writes} -> {flash_writes(dev)}, asserts {dev.m.asserts[:2]}")]


NINE = 9


def files_nine(payload):
    """NINE files, each image marked with its number: more than the four rows and more than five (choice 5 once read as the key
    "previous")."""
    return {f"{FOLDER}/File{n}.VSB": vsb(marked(payload, str(n).encode())) for n in range(1, NINE + 1)}


def case_choose_limits(payload, flash=None):
    """Every step of the wheel and the keys moves the choice by one, both ways, and stops at the first and the last file."""
    dev = boot(payload, files_nine(payload))
    up(dev, MENU)
    names = [dev.read(0xC3BF0600 + 0x40 * i, 16).split(b"\0")[0] for i in range(min(state(dev)[3], 16))]
    steps = (lambda: dev.turn(1), lambda: dev.press("edit_next"), lambda: dev.press(PART_NEXT))
    back = (lambda: dev.turn(-1), lambda: dev.press("edit_prev"), lambda: dev.press(PART_PREV))
    up_seq, down_seq = [], []
    for i in range(NINE + 2):
        steps[i % 3]()
        up_seq.append(state(dev)[2])
    for i in range(NINE + 2):
        back[i % 3]()
        down_seq.append(state(dev)[2])
    want_up = list(range(1, NINE)) + [NINE - 1] * 3
    want_down = list(range(NINE - 2, -1, -1)) + [0] * 3
    out = [entry("choice_steps_one_and_stops", names == [f"File{n}.VSB".encode() for n in range(1, NINE + 1)]
                 and up_seq == want_up and down_seq == want_down and not dev.m.asserts,
                 f"names {len(names)}, choices next {up_seq} (want {want_up}), previous {down_seq} (want {want_down})")]
    five = {k: v for k, v in files_nine(payload).items() if int(k[-5]) <= 5}
    dev = boot(payload, five)
    up(dev, MENU)
    seq = []
    for i in range(7):
        steps[i % 3]()
        seq.append(state(dev)[2])
    out.append(entry("next_on_the_last_of_five_stays", state(dev)[3] == 5 and seq == [1, 2, 3, 4, 4, 4, 4] and not dev.m.asserts,
                     f"count {state(dev)[3]}, choices next {seq} (want [1, 2, 3, 4, 4, 4, 4])"))
    return out


def start_nth(payload, k):
    """Choose file k (0 based) and WRITE: even k by stepping forward, odd k from the last file back. True when file k+1 runs."""
    dev = boot(payload, files_nine(payload))
    up(dev, MENU)
    if k % 2 == 0:
        for i in range(k):
            dev.turn(1) if i % 2 else dev.press("edit_next")
    else:
        for i in range(NINE - 1):
            dev.press(PART_NEXT)
        for i in range(NINE - 1 - k):
            dev.turn(-1) if i % 2 else dev.press("edit_prev")
    sel = state(dev)[2]
    dev.press(MENU)
    hits = resets(dev)
    dev.press(WRITE, 0.05)
    t = 0.0
    while not hits and t < 20.0:
        dev.run(0.25)
        t += 0.25
    dev.run(1.0)
    ran = [n for n in range(1, NINE + 1) if dev.read(0xC0000000 + payload.index(TITLE), 15) == b"START FROM CAR" + str(n).encode()]
    return sel, ran, len(hits)


def start_each(payload, ks):
    out = []
    for k in ks:
        sel, ran, hits = start_nth(payload, k)
        out.append(entry(f"write_starts_file_{k + 1}_of_{NINE}", sel == k and ran == [k + 1] and hits == 1,
                         f"choice {sel} (want {k}), running image {ran} (want [{k + 1}]), reset path entries {hits}"))
    return out


def case_start_each_low(payload, flash=None):
    return start_each(payload, range(0, 5))


def case_start_each_high(payload, flash=None):
    return start_each(payload, range(5, NINE))


ANY_NAMES = ("test.vsb", "my firmware 1.5.VSB", "Größe.vsb", "1234.VSB",
             "blechtribe-1.5.0-beta-red-hacktribe-2.02-sample-swap-copy-from-the-download-folder (1).VSB")


def case_any_name(payload, flash=None):
    """The name does not matter: a file with a lowercase ending, spaces, an umlaut, digits only or a name longer than a row is
    listed and started, each alone on the card."""
    out = []
    for i, name in enumerate(ANY_NAMES, 1):
        dev = boot(payload, {f"{FOLDER}/{name}": vsb(marked(payload))})
        s = state(dev)
        shown_name = dev.read(0xC3BF0600, 0x40).split(b"\0")[0]
        up(dev, MENU)
        dev.press(MENU)
        hits = resets(dev)
        dev.press(WRITE, 0.05)
        t = 0.0
        while not hits and t < 20.0:
            dev.run(0.25)
            t += 0.25
        dev.run(1.0)
        code = runs(dev, marked(payload))
        out.append(entry(f"any_name_starts_{i}", s[3] == 1 and len(hits) == 1 and code and not dev.m.asserts,
                         f"{name!r}: count {s[3]}, shown {shown_name}, jump after {t} s ({len(hits)} reset path entries), "
                         f"the chosen image in RAM {code}"))
    return out


# The words script_bootblue.s looks for in a blue file and puts there: offset in the image -> (Korg's word, ours)
BLUE_WORDS = {0x27114: (0x03A00F49, 0x059F000C), BLUE_READ: (BLUE_ENTRY[0], 0xE51FF004), BLUE_READ + 4: (BLUE_ENTRY[1], BLUE_CODE),
              0x19EA4: (0xE92D4800, 0xE3A00000), 0x19EA8: (0xE28DB004, 0xE12FFF1E)}
BLUE_BANK = 0xC2800000
PCM_FILE = "KORG/blechtribe/PCM/PCM.VSB"
PCM_HEADER = (b"KORG SYSTEM FILE" + b"E2" + bytes(14) + b"PCM" + bytes(25) + struct.pack("<I", synth_probe.BANK_SIZE)).ljust(0x100, b"\0")


def blue_like(payload):
    """A file the red's boot menu takes for a blue firmware: the blue's head, the running image with Korg's words of the blue at the
    five places. It is no firmware that runs, the cases stop at the jump (the whole way needs Korg's blue: `blue` below)."""
    image = bytearray(payload)
    for at, (old, _) in BLUE_WORDS.items():
        struct.pack_into("<I", image, at, old)
    return vsb(bytes(image), HEADER[:18] + bytes(14) + b"SYSTEM\0\0" + HEADER[40:])


def pcm_file():
    return PCM_HEADER + synth_probe.build_bank(synth_probe.synthetic_waves())


def case_blue_refused(payload, flash=None):
    """A blue file without its sounds on the card, with a file of the wrong length there, and one whose driver is another."""
    if blue(payload):
        return []
    file = blue_like(payload)
    other = bytearray(file)
    other[0x100 + BLUE_READ] ^= 1
    return [bad_file(payload, file, "NO PCM.VSB ON CARD", "blue_without_pcm"),
            bad_file(payload, file, "WRONG PCM.VSB", "blue_with_a_short_pcm", {PCM_FILE: pcm_file()[:0x8000]}),
            bad_file(payload, bytes(other), "WRONG FIRMWARE FILE", "blue_with_another_driver", {PCM_FILE: pcm_file()})]


def case_blue_damaged_pcm(payload, flash=None):
    if blue(payload):
        return []
    damaged = bytearray(pcm_file())
    damaged[0x400000] ^= 1
    return [bad_file(payload, blue_like(payload), "WRONG PCM.VSB", "blue_with_a_damaged_pcm", {PCM_FILE: bytes(damaged)}, limit=400)]


def flash_read_copy(code, bank, address, length):
    """What the read in the started blue hands out: runs the code at BLUE_CODE on its own -> (r0, the bytes, one byte behind them)."""
    uc = unicorn.Uc(unicorn.UC_ARCH_ARM, unicorn.UC_MODE_ARM)
    uc.mem_map(BLUE_CODE, 0x1000 + synth_probe.BANK_SIZE)
    uc.mem_map(0x10000, 0x20000)
    uc.mem_write(BLUE_CODE, code)
    uc.mem_write(BLUE_BANK, bank)
    for reg, value in ((arm.UC_ARM_REG_R0, 0), (arm.UC_ARM_REG_R1, address), (arm.UC_ARM_REG_R2, length), (arm.UC_ARM_REG_R3, 0x10000),
                       (arm.UC_ARM_REG_LR, 0x2FFF0)):
        uc.reg_write(reg, value)
    uc.emu_start(BLUE_CODE, 0x2FFF0)
    return uc.reg_read(arm.UC_ARM_REG_R0), bytes(uc.mem_read(0x10000, length)), uc.mem_read(0x10000 + length, 1)[0]


def case_blue_start(payload, flash=None):
    """The jump into a blue file: the image as in the file but for the five words, the sounds at BLUE_BANK, no flash write. Behind the
    jump the running image goes back into RAM, since the file is no firmware that runs."""
    if blue(payload):
        return []
    file, pcm, seen = blue_like(payload), pcm_file(), {}
    dev = boot(payload, {f"{FOLDER}/Blue.VSB": file, PCM_FILE: pcm})
    up(dev, MENU)
    dev.press(MENU)
    writes = flash_writes(dev)

    def jumped(u, a, s, d):
        if not seen:
            seen.update(image=bytes(u.mem_read(0xC0000000, len(payload))), bank=bytes(u.mem_read(BLUE_BANK, synth_probe.BANK_SIZE)),
                        code=bytes(u.mem_read(BLUE_CODE, 0x100)), writes=flash_writes(dev))
            u.mem_write(0xC0000000, payload)
            u.ctl_flush_tb()
    dev.m.uc.hook_add(unicorn.UC_HOOK_CODE, jumped, begin=RESET, end=RESET)
    dev.m.uc.ctl_flush_tb()
    dev.press(WRITE, 0.05)
    t = 0.0
    while not seen and t < 40.0:
        dev.run(0.25)
        t += 0.25
    want = bytearray(file[0x100:])
    for at, (_, new) in BLUE_WORDS.items():
        struct.pack_into("<I", want, at, new)
    same = bool(seen) and seen["image"][:0xF0000] == bytes(want[:0xF0000])
    sounds = bool(seen) and seen["bank"] == pcm[0x100:]
    out = [entry("blue_starts_with_its_sounds", same and sounds and seen["writes"] == writes and not dev.m.asserts,
                 f"jump after {t} s, image as the file with the five words {same}, bank in RAM {sounds}, flash writes {writes} -> {seen.get('writes')}")]
    reads = {}
    for name, at, length in (("aligned", 0, 0x1000), ("odd", 0x101, 0x333), ("last", synth_probe.BANK_SIZE - 7, 7)):
        got = flash_read_copy(seen["code"], pcm[0x100:], synth_probe.BANK_FLASH + at, length) if seen else None
        reads[name] = got == (1, pcm[0x100 + at:0x100 + at + length], 0)
    out.append(entry("blue_reads_its_sounds_from_ram", all(reads.values()), reads))
    return out


def blue_chain(payload, blue_file, pcm):
    """The whole way with a real blue file (test/emulator-boot-chain.test.mjs): the red's boot menu starts the blue, which comes up
    with every instrument of the bank and leaves the flash as it is."""
    dev = boot(payload, {f"{FOLDER}/BLUE.VSB": blue_file, PCM_FILE: pcm})
    follow(dev)
    up(dev, MENU)
    dev.press(MENU)
    hits, before = resets(dev), bytes(dev.m.flash.mem)
    dev.press(WRITE, 0.05)
    t = 0.0
    while not hits and t < 40.0:
        dev.run(0.25)
        t += 0.25
    up_after = 0.0
    while dev.screen()["number"] != 1 and up_after < 15.0:
        dev.run(0.5)
        up_after += 0.5
    dev.run(1.0)
    instruments = dev.m.u32(0xC0353E68)
    want = synth_probe.parse_bank(synth_probe.bank_of(pcm))["sections"]["MSVS"]["count"]
    same = bytes(dev.m.flash.mem) == before
    return [entry("blue_chain", len(hits) == 1 and dev.m.profile.build == "synth" and dev.screen()["number"] == 1 and instruments == want
                  and same and not dev.m.asserts, f"jump after {t} s, main screen {up_after} s later, {instruments} of {want} instruments, "
                  f"flash unchanged {same}, {dev.m.asserts}")]


GROUPS = (case_without_key, case_kill_switch, case_list, case_no_folder, case_bad_files, case_start, case_start_menu, case_start_turning,
          case_with_samples, case_start_between_messages, case_choose_limits, case_start_each_low, case_start_each_high, case_tail,
          case_red_from_blue, case_any_name, case_red_from_other_red,
          case_blue_refused, case_blue_damaged_pcm, case_blue_start)


def group_entries(payload, flash, i):
    """check.py entries of case group i; each boots its own device, so they can run side by side."""
    return GROUPS[i](payload, flash)


def cases_task(i):
    """group_entries in a worker (parallel.py)."""
    return group_entries(parallel.shared["payload"], parallel.shared["flash"], i)


def cases(payload, flash=None):
    return [e for i in range(len(GROUPS)) for e in group_entries(payload, flash, i)]


def main():
    lifetime.load_gate()
    lifetime.exit_with_parent()
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("what", choices=("cases", "blue"))
    p.add_argument("--patched", required=True, type=Path)
    p.add_argument("--only", type=int, help="run one group")
    p.add_argument("--blue", type=Path, help="with `blue`: the blue firmware file the red starts")
    p.add_argument("--pcm", type=Path, help="with `blue`: PCM.VSB or a flash dump of a blue Electribe (default: the synthetic bank)")
    a = p.parse_args()
    payload = a.patched.read_bytes()[0x100:]
    if a.what == "blue":
        pcm = PCM_HEADER + synth_probe.bank_of(a.pcm.read_bytes()) if a.pcm else pcm_file()
        entries = blue_chain(payload, a.blue.read_bytes(), pcm)
    else:
        entries = group_entries(payload, None, a.only) if a.only is not None else cases(payload, None)
    print(json.dumps(entries, indent=1))
    return 0 if all(e["ok"] for e in entries) else 1


if __name__ == "__main__":
    sys.exit(main())
