# SPDX-License-Identifier: GPL-2.0-only
"""The interface between CPU and DSP of the ESX-1, checked on every patched copy (check.py, also --quick), as
tools/emu/dsp_cases.py does for the Electribe 2: the DSP model (dsp_model.py) listens from power-on while the copy
starts and runs on past the main loop.

Asked on the DSP's side of the host port, since it holds for Korg's OS 1.02 (docs/messungen/2026-12-02-esx-startphase.md,
"Der Start des DSP"):

- start: the OS boots the DSP once, with a whole header and every word of its instructions, the start gets to the main
  loop, and the frames run
- transfers: no fault on the host port, every frame takes 402 words in and sends 0xAAAA and 1000 words out, and the
  OS's count of transfers to the DSP that did not end within their frame does not grow

    tools/emu/.venv/bin/python tools/esx/emu/dsp_cases.py --fw-dir /path/to/firmware [--nand own.nand]
"""
import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.append(str(Path(__file__).resolve().parents[2] / "emu"))   # parallel.py, shared with the Electribe 2

import firmware  # noqa: E402
import parallel  # noqa: E402
import ssfdc  # noqa: E402
from dsp_model import MARK, DspModel  # noqa: E402
from machine import Machine  # noqa: E402

WORDS_IN, WORDS_OUT = 402, 1000     # per frame (the audio task 0x0C088478, the DEI0 handler 0x0C08858C)
# The OS counts a frame whose transfer to the DSP had not ended when the next one came (0x0C0E0998, OS 1.02): the
# audio task 0x0C088478 reads CHCR1 of DMA channel 1 at 0x0C088486 and adds 1 at 0x0C088492 to 0x0C088498 when its TE
# bit is still 0 (offline). It holds 1 from the first frame on, when no transfer ran before it (gemessen im Emulator).
OVERRUNS = 0x0C0E0998
START_S = 3.0                       # device time to get to the main loop (from a new NAND at 2.24 s)
AFTER_S = 0.5                       # and the frames after it
GROUPS = (("start_reaches_the_dsp", "transfers_are_well_formed"),)


def entry(name, ok, detail):
    return {"id": f"dsp:{name}", "ok": bool(ok), "detail": str(detail)}


def cases(fw, nand=None):
    """The cases on one start of `fw` (a firmware.Firmware) from `nand` (an ssfdc.Image, which gets the OS and the DSP
    program of `fw` first, as a NAND file does: Machine.put_firmware; or None for a new one)."""
    if nand is not None:
        Machine.put_firmware(nand, fw)
    m = Machine(fw, internal=nand)
    dsp = DspModel.attach(m)
    while not m.booted and not m.asserts and m.time() < START_S:
        m.run_until(min(m.time() + 0.1, START_S))
    before = m.core.read32(OVERRUNS) if m.booted else None
    m.run(AFTER_S)
    grew = None if before is None else (m.core.read32(OVERRUNS) - before) & 0xFFFFFFFF
    boots = dsp.boots
    whole = dsp.whole_frames()
    words = lambda b: f"{b['words']} von {b['instructions'] * 2} Wörtern"
    out = [entry("start_reaches_the_dsp",
                 len(boots) == 1 and boots[0]["instructions"] and boots[0]["words"] == 2 * boots[0]["instructions"]
                 and m.booted and whole and not m.asserts,
                 f"{len(boots)} Start(s) des DSP ({', '.join(words(b) for b in boots) or 'keiner'}), danach "
                 f"{dsp.data_words} Wörter für sein Programm; Hauptschleife bei {m.boot_ms} ms; {len(whole)} Rahmen")]
    odd = [f for f in whole if f[1:] != [WORDS_IN, True, WORDS_OUT]]
    out.append(entry("transfers_are_well_formed", not dsp.faults and whole and not odd and grew == 0 and not m.asserts,
                     f"{len(whole)} Rahmen, davon anders als {WORDS_IN} Wörter hinein, 0x{MARK:04X} und {WORDS_OUT} "
                     f"Wörter hinaus: {odd[:3]}; nicht rechtzeitig fertig: {grew}; Fehler am Port: {dsp.faults[:5]}"))
    return out


def cases_task(group=0):
    """cases in a worker (parallel.py); the files and the NAND are its shared data, the cases run on `nand`."""
    shared = parallel.shared
    fw = firmware.Firmware.from_bytes(shared["bfs"], shared["bss"], shared["bds"])
    out = cases(fw, ssfdc.Image.load(shared["nand"]) if shared.get("nand") else None)
    return [e for e in out if e["id"].split(":", 1)[1] in GROUPS[group]]


def main():
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--fw-dir", required=True, help="folder with the own .BFS, .BSS and .BDS files")
    p.add_argument("--nand", type=Path, help="raw image of the own internal NAND (read only)")
    args = p.parse_args()
    result = cases(firmware.Firmware.find(args.fw_dir), ssfdc.Image.load(args.nand.read_bytes()) if args.nand else None)
    print(json.dumps(result, indent=1, ensure_ascii=False))
    return 0 if all(e["ok"] for e in result) else 1


if __name__ == "__main__":
    sys.exit(main())
