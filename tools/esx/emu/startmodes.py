# SPDX-License-Identifier: GPL-2.0-only
"""Starts the ESX-1 firmware on every way the device can start and reports what each way does.

The ways are the normal start and the start modes the bootloader takes from keys held at power on
(docs/messungen/2026-11-29-esx-start.md, "Tasten und Startmodi"). A way holds its keys from power on for
HOLD_S seconds, lets go and runs on. Per way the report says which start mode the bootloader chose (r0 at
0xA000218C), what the display showed, how the run stopped and how often the NAND was written. It holds no
firmware bytes, only the versions of the files.

    tools/emu/.venv/bin/python tools/esx/emu/startmodes.py --fw-dir /path/to/firmware [--seconds 3] [--nand own.nand]
                                                           [--card card.nand] [--only "normal,All Init"] [--jobs 4]

The NAND is the one machine.py makes from the firmware, or a copy of --nand; --card puts a copy of a card
image in the slot (fat12.py makes one). Both files are only read, every way starts from its own copies. Exit code 0 when every way chose its start mode and none faulted.
"""

import argparse
import json
import os
import sys
from concurrent.futures import ProcessPoolExecutor

import fat12
import firmware
import machine
import sh3
import ssfdc

MAIN_AFTER_MODE = 0xA000218C       # bootloader main, right after the start mode came back in r0
HOLD_S = 0.3
SETTLED_S = 0.01                   # a screen counts once it stood this long

# (name, keys as (scan row, column), start mode[, closed matrix points of the board]). The keys are the ones
# the bootloader reads (0xA00024C4 to 0xA0002666, each through 0xA00023EC with row and mask), the names the
# ones of its own table. The factory modes 18 and 19 need the fixed contact in row 6, column 0 open
# (machine.STRAPS); 19 also column 1 closed (0xA00024D6).
WAYS = [
    ("normal", (), 0),
    ("SHIFT", ((0, 1),), 0),                          # mode 0 with the flag 0x0C01FBC4: DSP program from the card
    ("FlsVerUp", ((9, 5), (9, 4)), 1),                # PATTERN + PartEdit
    ("ND VerUp", ((9, 5), (10, 5)), 2),               # PATTERN + StepEdit
    ("USRVerUp", ((9, 5), (10, 4)), 3),               # PATTERN + SONG
    ("PATTERN+SAMPLE", ((9, 5), (11, 5)), 4),
    ("DSPVerUp", ((9, 5), (11, 4)), 5),               # PATTERN + GLOBAL
    ("NAND Fmt", ((9, 5), (9, 0)), 6),                # PATTERN + WRITE
    ("mode 7", ((9, 5), (9, 4), (9, 0)), 7),          # PATTERN + PartEdit + WRITE
    ("ESX->EMX", ((8, 2), (9, 0)), 8),                # REC + WRITE
    ("REC+PartEdit", ((8, 2), (9, 4)), 9),
    ("Pannel", ((9, 5), (0, 1)), 10),                 # PATTERN + SHIFT
    ("Fls Ver.", ((0, 1), (9, 4)), 11),               # SHIFT + PartEdit
    ("NANDVer.", ((0, 1), (10, 5)), 12),              # SHIFT + StepEdit
    ("USERVer.", ((0, 1), (10, 4)), 13),              # SHIFT + SONG
    ("PCM Ver.", ((0, 1), (11, 5)), 14),              # SHIFT + SAMPLE
    ("DSP Ver.", ((0, 1), (11, 4)), 15),              # SHIFT + GLOBAL
    ("All Init", ((9, 0), (11, 3)), 16),              # WRITE + SOLO
    ("SysVerUp", ((8, 5), (8, 4)), 17),               # Page ^^ + Page vv
    ("TubeGain", ((0, 1), (4, 3)), 20),               # SHIFT + Drum 7B
    ("factory 18", (), 18, ()),
    ("factory 19", ((6, 1),), 19, ()),
]


def settled(screens, end):
    """The screens that stood at least SETTLED_S of device time, as 'line 1|line 2', repeats folded."""
    out = []
    for i, (t, a, b) in enumerate(screens):
        until = screens[i + 1][0] if i + 1 < len(screens) else end
        text = f"{a}|{b}"
        if until - t >= SETTLED_S and (not out or out[-1] != text):
            out.append(text)
    return out


def run_way(fw, image_raw, way, seconds, card_raw=None):
    name, keys, expected = way[:3]
    straps = way[3] if len(way) > 3 else machine.STRAPS
    internal = ssfdc.Image.load(image_raw) if image_raw else None
    card = ssfdc.Image.load(card_raw) if card_raw else None
    m = machine.Machine(fw, internal=internal, card=card, keys=set(keys), straps=straps)
    m.core.add_exit(MAIN_AFTER_MODE)
    stop = m.run(1.0)
    mode = m.core.regs.r[0] if stop == sh3.STOP_EXIT else None
    m.core.clear_exits()
    if stop in (sh3.STOP_EXIT, sh3.STOP_LIMIT):
        stop = machine.run_keys(m, max(0.0, seconds - m.time()), [(HOLD_S, set())])
    r = m.core.regs
    fault = None
    if stop in (sh3.STOP_FAULT, sh3.STOP_DOUBLE):
        fault = {"code": f"{r.fault_code:#x}", "pc": f"{r.fault_pc:#010x}", "addr": f"{r.fault_addr:#010x}"}
    return {
        "name": name, "keys": [f"{r},{c}" for r, c in keys], "expected": expected, "mode": mode,
        "screens": settled(m.screens, m.time()), "last": "|".join(m.lcd.lines()),
        "stop": sh3.STOP_NAMES[stop], "time_s": round(m.time(), 4), "fault": fault,
        "nand_writes": len(m.internal.log), "card_writes": len(m.card.log) if m.card else None,
        "dsp_words": m.dsp_words,
        "unserved": len(m.unknown) + m.unknown_more,
        "ok": mode == expected and fault is None,
    }


def card_files(raw):
    """The file names on a card image, or None without a card or without a FAT12 layout for its size."""
    if not raw:
        return None
    try:
        return [name for name, _ in fat12.Card(ssfdc.Image.load(raw)).files()]
    except ValueError:
        return None


def _task(args):
    fw_dir, image_raw, way, seconds, card_raw = args
    return run_way(firmware.Firmware.find(fw_dir), image_raw, way, seconds, card_raw)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--fw-dir", help="folder with the .BFS, .BSS and .BDS files (default $ESX_FW_DIR)")
    ap.add_argument("--seconds", type=float, default=3.0, help="device time per way")
    ap.add_argument("--nand", help="raw image of the internal NAND to start from (read only)")
    ap.add_argument("--card", help="raw image of a SmartMedia card in the slot (read only)")
    ap.add_argument("--only", help="comma separated way names")
    ap.add_argument("--jobs", type=int, default=min(len(WAYS), os.cpu_count() or 1))
    args = ap.parse_args(argv)
    fw = firmware.Firmware.find(args.fw_dir)
    ways = WAYS
    if args.only:
        wanted = [w.strip() for w in args.only.split(",")]
        unknown = set(wanted) - {w[0] for w in WAYS}
        if unknown:
            ap.error(f"no such way: {', '.join(sorted(unknown))}")
        ways = [w for w in WAYS if w[0] in wanted]
    image_raw = card_raw = None
    if args.nand:
        with open(args.nand, "rb") as f:
            image_raw = f.read()
    if args.card:
        with open(args.card, "rb") as f:
            card_raw = f.read()
    fw_dir = args.fw_dir or os.environ.get("ESX_FW_DIR")
    tasks = [(fw_dir, image_raw, way, args.seconds, card_raw) for way in ways]
    if args.jobs > 1 and len(tasks) > 1:
        with ProcessPoolExecutor(args.jobs) as pool:
            results = list(pool.map(_task, tasks))
    else:
        results = [run_way(fw, image_raw, way, args.seconds, card_raw) for way in ways]
    report = {
        "firmware": {"bootloader": fw.bfs.version_text, "os": fw.bss.version_text,
                     "dsp": fw.bds.version_text if fw.bds else None},
        "seconds": args.seconds, "nand": "own" if args.nand else "made from the firmware",
        "card": card_files(card_raw),
        "ways": results, "ok": all(r["ok"] for r in results),
    }
    json.dump(report, sys.stdout, indent=1, ensure_ascii=False)
    print()
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
