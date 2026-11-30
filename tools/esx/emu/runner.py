# SPDX-License-Identifier: GPL-2.0-only
"""Execute isolated ESX-1 bootloader routines from the user's own firmware on the SH-3 core.

    tools/emu/.venv/bin/python tools/esx/emu/runner.py --fw-dir /path/to/firmware
"""

import argparse
import json
import random
import struct
import sys
from pathlib import Path

sys.path.append(str(Path(__file__).resolve().parents[2] / "emu"))   # lifetime.py, shared with the Electribe 2

import firmware  # noqa: E402
import lifetime  # noqa: E402
import native  # noqa: E402
import sh3  # noqa: E402
import ssfdc  # noqa: E402

SDRAM = 0x0C000000
SCRATCH = 0x10000000          # emulator work area, not on the device
RETURN = SCRATCH + 0x1000     # PR: the run ends when the routine returns here
INPUT = SCRATCH + 0x2000      # generated data a routine reads
RESULT = SCRATCH + 0x4000     # where a routine writes its result
STACK = SCRATCH + 0x10000     # top of the stack; the 4 KiB below it are the only memory a routine writes itself
STACK_SIZE = 0x1000
NAND_PORT = 0xB4000000        # the NAND data port the page read takes its bytes from
LIMIT = 200_000               # instructions per call
WORDS = [(0x9E3779B9 * (i + 1)) & 0xFFFFFFFF for i in range(64)]   # generated, for the word sum
SLOT = 10                     # the word of WORDS the "inside" case stores into


def require(condition, message):
    if not condition:
        raise ValueError(message)


def ram_parts(fw, profile):
    """SDRAM from 0x0C000000 as the bootloader's copy routine leaves it: its copies (profile.copies) out of the
    .BFS, zeros between them (the routine clears the gaps it knows)."""
    size = (max(end for _, end, _ in profile.copies) - SDRAM + 0xFFF) & ~0xFFF
    image = bytearray(size)
    for ram, end, src in profile.copies:
        image[ram - SDRAM:end - SDRAM] = fw.bfs.payload[src - firmware.FLASH:src - firmware.FLASH + end - ram]
    return bytes(image)


class Machine:
    """One SH-3 with the bootloader's RAM parts (read only), a work area (read only: inputs, and the result a
    case allows) and a stack (read and write). Every write outside the stack reaches `bus`, which takes it only
    into the case's result range; any other access there fails."""

    def __init__(self, low):
        self.core = sh3.Core(self.bus)
        self.core.map(SDRAM, len(low), writable=False, data=low)
        self.core.map(SCRATCH, STACK - STACK_SIZE - SCRATCH, writable=False)
        self.core.map(STACK - STACK_SIZE, STACK_SIZE)
        self.result = (0, 0)
        self.feed = []
        self.writes = []

    def bus(self, addr, value, size, write):
        if not write and addr == NAND_PORT and size == 1:
            require(self.feed, "The routine read the NAND port past the page")
            return self.feed.pop(0)
        if write and self.result[0] <= addr and addr + size <= self.result[1]:
            self.core.write(addr, value.to_bytes(size, "big"))
            self.writes.append((addr, size))
            return None
        raise ValueError(f"Unexpected SH-3 {'write' if write else 'read'} at 0x{addr:08x}")

    def read(self, addr, n):
        return self.core.read(addr, n)

    def call(self, entry, args, result=(0, 0), feed=b""):
        """Runs the routine at `entry` with r4, r5, ... = `args` until it returns; r0."""
        core = self.core
        core.reset()
        core.set_sr(sh3.SR_MD | sh3.SR_IMASK)       # privileged, bank 0, interrupts masked
        r = core.regs
        r.stop_on = sh3.STOP_ON_ADDRESS | sh3.STOP_ON_ILLEGAL | sh3.STOP_ON_TRAPA
        for i, value in enumerate(args):
            r.r[4 + i] = value & 0xFFFFFFFF
        r.r[15], r.pr, r.pc = STACK, RETURN, entry
        core.clear_exits()
        core.add_exit(RETURN)
        self.result, self.feed, self.writes = result, list(feed), []
        stop = core.run(LIMIT)
        require(stop == sh3.STOP_EXIT and r.pc == RETURN, f"Routine did not return (PC=0x{r.pc:08x})")
        return r.r[0]


def ecc_cases(low, entry):
    """The page read on generated pages: it must hand on the page and its ECC as Korg stores it, the two line
    parity bytes the other way round than ssfdc.ecc (docs/messungen/2026-11-29-esx-start.md, ECC)."""
    rng = random.Random(5)
    pages = [("zeros", bytes(256)), ("ones", b"\xff" * 256), ("counting", bytes(range(256)))]
    pages += [(f"random-{i}", bytes(rng.randrange(256) for _ in range(256))) for i in range(1, 6)]
    out = []
    for name, page in pages:
        m = Machine(low)
        m.call(entry, (RESULT, RESULT + 0x100), (RESULT, RESULT + 0x103), page)
        korg = m.read(RESULT + 0x100, 3)
        require(not m.feed and m.read(RESULT, 256) == page, f"ecc_page:{name}: the page did not arrive whole; firmware build may differ")
        require(bytes([korg[1], korg[0], korg[2]]) == ssfdc.ecc(page), f"ecc_page:{name}: unexpected ECC; firmware build may differ")
        out.append({"name": f"ecc_page:{name}", "ecc": korg.hex()})
    return out


def sum_cases(low, entry):
    """The word sum (address in r4, count of 32-bit words in r5, where to store in r6) stores the word that
    makes the words add up to 0, skips the place it stores to and ends with 1; a start that is not on a word ends it
    with 0 and no store, unless the count is 0 (it looks at the address only for words to sum)."""
    data = struct.pack(f">{len(WORDS)}I", *WORDS)
    slot = INPUT + 4 * SLOT
    cases = [("empty", (INPUT, 0, RESULT), 1, 0),
             ("outside", (INPUT, len(WORDS), RESULT), 1, -sum(WORDS) & 0xFFFFFFFF),
             ("inside", (INPUT, len(WORDS), slot), 1, -(sum(WORDS) - WORDS[SLOT]) & 0xFFFFFFFF),
             ("misaligned", (INPUT + 2, 4, RESULT), 0, None),
             ("misaligned-empty", (INPUT + 2, 0, RESULT), 1, 0)]
    out = []
    for name, args, returned, stored in cases:
        m = Machine(low)
        m.core.write(INPUT, data)
        target = args[2]
        result = m.call(entry, args, (target, target + 4))
        written = int.from_bytes(m.read(target, 4), "big") if m.writes else None
        require(result == returned and written == stored, f"word_sum:{name}: unexpected return or stored word; firmware build may differ")
        out.append({"name": f"word_sum:{name}", "returned": result, "stored": None if written is None else f"0x{written:08x}"})
    return out


def run(fw):
    profile = firmware.identify(fw)
    low = ram_parts(fw, profile)
    cases = ecc_cases(low, profile.site("ecc_page")) + sum_cases(low, profile.site("word_sum"))
    return {"schema": 1, "suite": "ecc-and-word-sum", "core": sh3.core_id(),
            "firmware_sha256": fw.bfs.sha256, "hardware_contact": False,
            "stubs": [], "initial_state": "BFS copies in SDRAM plus zeroed work area",
            "cases": cases}


def main():
    lifetime.exit_with_parent()      # ends with the test run that started this, also when that is killed
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--fw-dir", required=True)
    args = parser.parse_args()
    try:
        print(json.dumps(run(firmware.Firmware.find(args.fw_dir)), sort_keys=True))
    except native.BuildError as error:
        print("Der SH-3-Kern lässt sich nicht bauen: einen C-Compiler installieren oder CC setzen "
              f"(docs/esx-emulator.md, \"Bauen\").\n{error}", file=sys.stderr)
        return 1
    except Exception as error:
        print(f"Emulation failed: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
