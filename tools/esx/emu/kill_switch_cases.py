# SPDX-License-Identifier: GPL-2.0-only
"""Emulator cases of the kill switch of the ESX-1 (tools/esx/patch/kill_switch.py), as the Electribe 2's case modules:
a start without a key arms the kill word, STOP/CANCEL held from power on through the key init leaves it at 0 and the
start goes on as Korg's, letting go of the key changes nothing, and the next start without it is armed again (nothing
is kept). The start with the key held as such is the core check `kill_switch` of check.py; these cases look at the
provider's own word and what it keeps.

    tools/emu/.venv/bin/python tools/esx/emu/kill_switch_cases.py --fw-dir /path/to/firmware --bss PATCHED.BSS [--nand own.nand]
"""

import argparse
import json
import struct
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.append(str(Path(__file__).resolve().parents[2] / "emu"))   # parallel.py, shared with the Electribe 2
sys.path.append(str(Path(__file__).resolve().parents[1] / "patch"))

import firmware  # noqa: E402
import kill_switch as spec  # noqa: E402
import parallel  # noqa: E402
import ssfdc  # noqa: E402
from machine import Machine, run_keys  # noqa: E402

START_S = 3.0                       # device time to get to the main loop (from a new NAND at 2.24 s)
AFTER_S = 2.0                       # and after it, with the key let go of


def has_hooks(bss):
    """True when the init's pool word of the key init (whole .BSS file) points into the kill switch's code."""
    at = spec.file_offset(spec.KEY_INIT_WORD)
    if len(bss) < at + 4:
        return False
    word = struct.unpack_from(">I", bss, at)[0]
    return spec.CODE_AT <= word < spec.CODE_END


def entry(name, ok, detail):
    return {"id": f"killswitch:{name}", "ok": bool(ok), "detail": str(detail)}


def start(fw, nand, held=False):
    """One start from `nand` (an ssfdc.Image that gets the copy's OS first, or None for a new one) with STOP/CANCEL held
    from power on, or not, until the main loop began; then AFTER_S more with every key let go of. Returns the machine,
    what the kill word said as the main loop began (spec.word_state, never its value) and the screens after it."""
    if nand is not None:
        Machine.put_firmware(nand, fw)
    m = Machine(fw, internal=nand, keys={spec.KILL_KEY} if held else set())
    while not m.booted and not m.asserts and m.time() < START_S:
        m.run_until(min(m.time() + 0.01, START_S))
    word = spec.word_state(m.core.read32(spec.KILL_WORD)) if m.booted else None
    log_from = len(m.screen_log)
    m.midi_out()
    run_keys(m, AFTER_S, [(m.time() + 0.1, set())])
    seen = [(round(t - m.boot_ms / 1000, 2) if m.boot_ms else t, a, b) for t, a, b in m.screen_log[log_from:]]
    return m, word, {"screens": seen, "midi": len(m.midi_out()), "lines": list(m.lcd.lines()),
                     "after": spec.word_state(m.core.read32(spec.KILL_WORD))}


# What a report says of the kill word (spec.word_state): its value is never printed, without the provider it is Korg's.
WORD_TEXT = {None: "keine Hauptschleife", "armed": "scharf", "held": "0", "other": "weder 0 noch scharf"}


def word_text(state):
    return WORD_TEXT[state]


def case_word(fw, nand_raw):
    """Without the key the word is ARMED, with it 0, and the start with the key is the start without it."""
    load = lambda: ssfdc.Image.load(nand_raw) if nand_raw else None
    plain, armed, after_plain = start(fw, load())
    held, killed, after_held = start(fw, load(), held=True)
    return [
        entry("armed", armed == "armed" and not plain.asserts,
              f"ohne Taste: Wort {word_text(armed)}, Hauptschleife bei {plain.boot_ms} ms"),
        entry("held", killed == "held" and held.boot_ms == plain.boot_ms and not held.asserts,
              f"mit STOP/CANCEL: Wort {word_text(killed)}, Hauptschleife bei {held.boot_ms} ms (ohne Taste {plain.boot_ms} ms)"),
        entry("release", after_held["after"] == "held" and {k: v for k, v in after_held.items() if k != "after"}
              == {k: v for k, v in after_plain.items() if k != "after"},
              f"STOP/CANCEL losgelassen: Wort danach {word_text(after_held['after'])}, Display, MIDI hinaus und Text wie "
              f"ohne Taste: {after_held['lines'] == after_plain['lines']}"),
    ]


def case_next_start(fw, nand_raw):
    """After a start with the key held the next one without it is armed: the kill switch keeps nothing."""
    nand = ssfdc.Image.load(nand_raw) if nand_raw else None
    first, killed, _ = start(fw, nand, held=True)
    kept = first.internal.image
    second, armed, _ = start(fw, ssfdc.Image.load(bytes(kept.raw)))
    return [entry("next_start", killed == "held" and armed == "armed" and not second.asserts,
                  f"mit STOP/CANCEL {word_text(killed)}, der nächste Start vom selben NAND ohne Taste {word_text(armed)}")]


GROUPS = (case_word, case_next_start)


def group_entries(fw, nand_raw, i):
    return GROUPS[i](fw, nand_raw)


def cases_task(i):
    """group_entries in a worker (parallel.py); the copy and the NAND are its shared data (check.py)."""
    shared = parallel.shared
    fw = firmware.Firmware.from_bytes(shared["bfs"], shared["bss"], shared["bds"])
    return group_entries(fw, shared.get("nand"), i)


def cases(fw, nand_raw=None):
    return [e for i in range(len(GROUPS)) for e in group_entries(fw, nand_raw, i)]


def main():
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--fw-dir", required=True, help="folder with the own .BFS and .BDS")
    p.add_argument("--bss", required=True, type=Path, help="the patched OS (.BSS) with the kill switch")
    p.add_argument("--nand", type=Path, help="raw image of the own internal NAND (read only)")
    a = p.parse_args()
    found = firmware.find_files(a.fw_dir, ("BFS", "BDS"))
    fw = firmware.Firmware.from_bytes(found["BFS"].read_bytes(), a.bss.read_bytes(),
                                      found["BDS"].read_bytes() if found["BDS"] else None)
    result = cases(fw, a.nand.read_bytes() if a.nand else None)
    print(json.dumps(result, indent=1, ensure_ascii=False))
    return 0 if all(e["ok"] for e in result) else 1


if __name__ == "__main__":
    sys.exit(main())
