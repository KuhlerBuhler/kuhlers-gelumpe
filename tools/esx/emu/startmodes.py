# SPDX-License-Identifier: GPL-2.0-only
"""Starts the ESX-1 firmware on every way the device can start and reports what each way does.

The ways are the normal start and the start modes the bootloader takes from keys held at power on
(docs/messungen/2026-11-29-esx-start.md, "Tasten und Startmodi"). A way holds its keys from power on for
HOLD_S seconds, lets go and runs on. Per way the report says which start mode the bootloader chose (r0 right
after the profile's after_mode, 0xA000218C in bootloader 1.01), what the display showed, how the run stopped
and how often the NAND was written. It holds no firmware bytes, only the versions and the SHA-256 of the OS file.

    tools/emu/.venv/bin/python tools/esx/emu/startmodes.py --fw-dir /path/to/firmware [--seconds 3] [--nand own.nand]
                                                           [--card card.nand] [--only "normal,All Init"]

The NAND is the one machine.py makes from the firmware, or a copy of --nand; --card puts a copy of a card
image in the slot (fat12.py makes one). Both files are only read, every way starts from its own copies. The ways
run side by side in worker processes (parallel.py; GELUMPE_JOBS sets how many), which get the files once each.
Exit code 0 when every way chose its start mode and none ended with an assert (a fault or a halt).
"""

import argparse
import json
import sys
from pathlib import Path

sys.path.append(str(Path(__file__).resolve().parents[2] / "emu"))   # lifetime.py and parallel.py, shared with the E2

import fat12  # noqa: E402
import firmware  # noqa: E402
import lifetime  # noqa: E402
import machine  # noqa: E402
import parallel  # noqa: E402
import sh3  # noqa: E402
import ssfdc  # noqa: E402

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
    after_mode = m.profile.after_mode
    m.add_exit(after_mode)
    stop = m.run_until(1.0)
    mode = m.core.regs.r[0] if stop == sh3.STOP_EXIT and m.core.regs.pc == after_mode else None
    m.clear_exits()
    if stop in (sh3.STOP_EXIT, sh3.STOP_LIMIT) and not m.asserts:
        stop = machine.run_keys(m, max(0.0, seconds - m.time()), [(HOLD_S, set())])
    return {
        "name": name, "keys": [f"{r},{c}" for r, c in keys], "expected": expected, "mode": mode,
        "screens": settled(m.screen_log, m.time()), "last": "|".join(m.lcd.lines()),
        "stop": sh3.STOP_NAMES[stop], "device_ms": round(m.time_ns / 1e6), "asserts": m.asserts,
        "booted_ms": m.boot_ms, "nand_writes": len(m.internal.log), "card_writes": len(m.card.log) if m.card else None,
        "dsp_words": m.dsp_words,
        "unserved": len(m.unknown) + m.unknown_more,
        "ok": mode == expected and not m.asserts,
    }


def card_files(raw):
    """The file names on a card image, or None without a card or without a FAT12 layout for its size."""
    if not raw:
        return None
    try:
        return [name for name, _ in fat12.Card(ssfdc.Image.load(raw)).files()]
    except ValueError:
        return None


def way_task(name, seconds):
    """One way in a worker of parallel.run_tasks; the files and images are its shared data."""
    shared = parallel.shared
    way = next(w for w in WAYS if w[0] == name)
    return run_way(firmware.Firmware.from_bytes(*shared["firmware"]), shared["nand"], way, seconds, shared["card"])


def main(argv=None):
    lifetime.exit_with_parent()      # ends with the test run that started this, also when that is killed
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--fw-dir", required=True, help="folder with the own .BFS, .BSS and .BDS files")
    ap.add_argument("--seconds", type=float, default=3.0, help="device time per way")
    ap.add_argument("--nand", help="raw image of the internal NAND to start from (read only)")
    ap.add_argument("--card", help="raw image of a SmartMedia card in the slot (read only)")
    ap.add_argument("--only", help="comma separated way names")
    args = ap.parse_args(argv)
    ways = WAYS
    if args.only:
        wanted = [w.strip() for w in args.only.split(",")]
        unknown = set(wanted) - {w[0] for w in WAYS}
        if unknown:
            ap.error(f"no such way: {', '.join(sorted(unknown))}")
        ways = [w for w in WAYS if w[0] in wanted]
    try:
        fw = firmware.Firmware.find(args.fw_dir)
        firmware.identify(fw)                         # an unknown build is refused before any worker starts
        image_raw = card_raw = None
        if args.nand:
            with open(args.nand, "rb") as f:
                image_raw = f.read()
        if args.card:
            with open(args.card, "rb") as f:
                card_raw = f.read()
        results = parallel.run_tasks([("startmodes", "way_task", (way[0], args.seconds)) for way in ways],
                                     {"firmware": fw.files(), "nand": image_raw, "card": card_raw})
    except Exception as error:
        print(f"Emulation failed: {error}", file=sys.stderr)
        return 1
    report = {
        "schema": 1, "firmware_sha256": fw.bss.sha256, "firmware": fw.versions(),
        "device_ms": round(args.seconds * 1000), "nand": "own" if args.nand else "made from the firmware",
        "card": card_files(card_raw),
        "ways": results, "ok": all(r["ok"] for r in results),
    }
    json.dump(report, sys.stdout, indent=1, ensure_ascii=False)
    print()
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
