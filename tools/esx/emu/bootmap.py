# SPDX-License-Identifier: GPL-2.0-only
"""Measure the start phase of the ESX-1's OS in the emulator, as tools/emu/bootmap.py does for the Electribe 2.

The start phase is all code of the OS image that runs, and all of its bytes that are read, before the OS's main loop
begins (the profile's main_loop, where machine.py calls the start done), on every way the device can start: normal,
from a new NAND, with each start mode the bootloader takes from keys held at power on (startmodes.WAYS), and with the
kill switch's key held through the OS's key init (`kill_switch`, tools/esx/patch/kill_switch.py). A patch of the OS
(.BSS) that changes a byte in there changes how the device starts, including its ways back. Facts:
docs/messungen/2026-12-02-esx-startphase.md.

    tools/emu/.venv/bin/python tools/esx/emu/bootmap.py --fw-dir /path/to/firmware [--nand own.nand] [--out map.json]

The core marks what runs and what is read (sh3.Core.watch) in the window where the bootloader loads the OS; its own
code runs from SDRAM below it and is not part of the OS. Recording stops at the main loop's first instruction, an
exit of the core, so where a poll slice ends changes nothing.
"""

import argparse
import json
import sys
from pathlib import Path

sys.path.append(str(Path(__file__).resolve().parents[2] / "emu"))   # lifetime.py and parallel.py, shared with the E2
sys.path.append(str(Path(__file__).resolve().parents[1] / "patch"))  # kill_switch.py, the kill switch's key and word

import firmware  # noqa: E402
import kill_switch  # noqa: E402
import lifetime  # noqa: E402
import parallel  # noqa: E402
import sh3  # noqa: E402
import ssfdc  # noqa: E402
from dsp_model import DspModel  # noqa: E402
from machine import STRAPS, Machine, hold  # noqa: E402
from startmodes import HOLD_S, WAYS  # noqa: E402

# Where bootloader 1.01 loads the OS (the profile's os_base, 0x0C080000): 0x1000 sectors of the internal NAND, the
# content of the .BSS and behind it its 32-byte header.
IMAGE, IMAGE_SIZE = 0x0C080000, 0x200000
SLICE_S = 0.002
# Device time a way gets to reach the main loop: from a new NAND the Recovery runs first and the main loop begins at
# 2.24 s (docs/esx-emulator.md, "Die Maschine").
SECONDS = 2.5
# The kill switch: STOP/CANCEL, no start mode of its own, held from power on until the OS's key init has looked
# (docs/messungen/2026-12-06-esx-notschalter.md). With the provider in the copy its kill word holds 0 then.
KILL_SWITCH = kill_switch.KILL_KEY


class Probe(Machine):
    """Machine that notes when the start decisions happen and marks what of the OS image runs and is read before
    the main loop begins."""

    def __init__(self, fw, nand=None, keys=(), straps=STRAPS):
        super().__init__(fw, internal=nand, keys=keys, straps=straps)
        p = self.profile
        if p.os_base != IMAGE:
            raise firmware.ProfileError(f"Der Bootloader lädt das OS nach 0x{p.os_base:08x}, nicht nach 0x{IMAGE:08x}.")
        self.events, self.mode, self.main, self.kill = {}, None, False, None
        self.held_keys = sorted(keys)
        self.ran, self.read = self.core.watch(IMAGE, IMAGE_SIZE)
        DspModel.attach(self)
        # Exits where a start decision shows: the start mode chosen (r0), the jump into the OS, the Recovery, the
        # main loop. The core stops before each; the run goes on from there.
        self.probes = {p.after_mode: "start_mode", p.value("os_entry"): "os_entry", p.main_loop: "main_screen"}
        if "recovery" in p.sites:
            self.probes[p.sites["recovery"]] = "recovery"
        for pc in self.probes:
            self.add_exit(pc)
        write = self.lcd._write_data

        def first_data(b):
            self.note("first_display_data")
            write(b)
        self.lcd._write_data = first_data

    def note(self, name):
        self.events.setdefault(name, round(self.time_ns / 1e6, 1))

    def run_until(self, seconds, wall=None):
        """Machine.run_until, going on past the probes' exits; it returns at the main loop."""
        while True:
            stop = super().run_until(seconds, wall)
            name = self.probes.get(self.core.regs.pc)
            if stop != sh3.STOP_EXIT or self.asserts or name is None:
                return stop
            if name == "start_mode":
                self.mode = self.core.regs.r[0]
            if name != "main_screen":
                self.note(name)
            elif self.booted:              # the main loop's code is the profile's (Machine._mark): the start is done
                self.note(name)
                self.main = True
                self.kill = kill_switch.word_state(self.core.read32(kill_switch.KILL_WORD))
                self.core.watch()
                return stop

    def events_ms(self):
        """The events in the order of their device time, with the first DSP boot (dsp_model.py) as dsp_upload."""
        events = dict(self.events)
        uploads = self.dsp_model.uploads_ms()
        if uploads:
            events.setdefault("dsp_upload", round(uploads[0], 1))
        return dict(sorted(events.items(), key=lambda item: item[1]))

    def panel_state(self):
        """The start mode the bootloader chose (r0 after it, None when it did not get there), the keys held and what the
        kill switch's word said as the main loop began (kill_switch.word_state, never its value; None without the main
        loop)."""
        return {"mode": self.mode, "keys": [f"{r},{c}" for r, c in self.held_keys], "kill": self.kill}


def run(fw, nand=None, keys=(), seconds=SECONDS, straps=STRAPS, hold_s=HOLD_S):
    """Start once; stop where the main loop begins, else after `seconds` of device time. Held keys are let go of at
    `hold_s`, startmodes.HOLD_S as startmodes.py does. `nand` is an ssfdc.Image (it becomes the machine's) or None for a
    new one made from the firmware."""
    m = Probe(fw, nand, keys, straps)
    while m.time_ns < seconds * 1e9 and not m.asserts and not m.main:
        if m.keys and m.time() >= hold_s:
            hold(m, ())
        until = min(m.time_ns / 1e9 + SLICE_S, seconds)
        if m.keys:
            until = min(until, hold_s)
        m.run_until(until)
    return m


def scenarios():
    """(name, options) of every way to start. `nand` in the options is which NAND it starts from: "own" (the one
    given, or a new one without), "new" (made from the firmware, with the OS's global defaults)."""
    yield "normal", dict(nand="own")
    yield "normal_blank", dict(nand="new")
    for name, keys, _, *straps in WAYS:
        yield f"start_mode:{name}", dict(nand="own", keys=tuple(keys), straps=frozenset(straps[0] if straps else STRAPS))
    yield "kill_switch", dict(nand="own", keys=(KILL_SWITCH,), hold_s=SECONDS)


def scenario_names(nand):
    """Without a NAND of the user's the normal start is already the one from a new NAND."""
    return [name for name, _ in scenarios() if name != "normal_blank" or nand is not None]


def expected_modes():
    """{scenario name: the start mode its keys choose} (startmodes.WAYS)."""
    return {f"start_mode:{name}": mode for name, _, mode, *_ in WAYS}


def files(fw):
    """The shared data of a run (parallel.shared) that holds the firmware: the bytes of each file, bds None without one."""
    return dict(zip(("bfs", "bss", "bds"), fw.files()))


def nand_for(kind, own, fw):
    """A fresh image for one run: a copy of the own NAND (raw bytes) with the OS and the DSP program of `fw` in it, as a
    NAND file gets them (Machine.put_firmware), or None for a new one."""
    if kind != "own" or not own:
        return None
    image = ssfdc.Image.load(own)
    Machine.put_firmware(image, fw)
    return image


def scenario_task(name):
    """One scenario in a worker (parallel.py): what start_phase takes from it. Picklable, no SDRAM and no NAND content:
    the code that ran as {address: size}, a 0/1 mask of the bytes read, times and the start mode. The own NAND is
    `boot_nand` when the run has one (check.py), else `nand`."""
    shared = parallel.shared
    opts = dict(dict(scenarios())[name])
    fw = firmware.Firmware.from_bytes(shared["bfs"], shared["bss"], shared["bds"])
    m = run(fw, nand_for(opts.pop("nand"), shared.get("boot_nand", shared.get("nand")), fw), **opts)
    return {"blocks": runs(bytes(m.ran)), "image_read": bytes(m.read), "events_ms": m.events_ms(), "panel": m.panel_state(),
            "asserts": m.asserts, "dsp_uploads_ms": m.dsp_model.uploads_ms()}


def merge(blocks):
    """{start: size} as sorted, joined [start, end) ranges."""
    ranges = []
    for start, size in sorted(blocks.items()):
        if ranges and start <= ranges[-1][1]:
            ranges[-1][1] = max(ranges[-1][1], start + size)
        else:
            ranges.append([start, start + size])
    return ranges


def runs(mask):
    """Set bytes of a mask as {start: size}, addresses in RAM."""
    out, i = {}, mask.find(1)
    while i >= 0:
        j = mask.find(0, i)
        j = len(mask) if j < 0 else j
        out[IMAGE + i] = j - i
        i = mask.find(1, j)
    return out


def combine(results):
    """Code and data ranges of the start phase over the scenarios' results ({name: scenario_task result}, in
    order) as RAM addresses, [start, end), and a report per scenario."""
    code, read, report = {}, bytearray(IMAGE_SIZE), {}
    for name, r in results.items():
        for pc, size in r["blocks"].items():
            code[pc] = max(size, code.get(pc, 0))
        read = bytearray((int.from_bytes(read, "big") | int.from_bytes(r["image_read"], "big")).to_bytes(IMAGE_SIZE, "big"))
        report[name] = {"events_ms": r["events_ms"], "panel": r["panel"], "asserts": r["asserts"],
                        "blocks": len(r["blocks"]), "bytes": sum(r["blocks"].values()), "dsp_uploads_ms": r["dsp_uploads_ms"]}
    return {"code": merge(code), "data": merge(runs(read))}, report


def start_phase(fw, nand=None, jobs=None):
    """Code and data ranges of the start phase over all scenarios (RAM addresses, [start, end)), and a report per
    scenario. `nand` is the raw image of the own NAND or None. The scenarios are independent starts and run side by
    side."""
    names = scenario_names(nand)
    out = parallel.run_tasks([("bootmap", "scenario_task", (n,)) for n in names], {**files(fw), "nand": nand}, jobs)
    return combine(dict(zip(names, out)))


def main():
    lifetime.exit_with_parent()      # ends with the test run that started this, also when that is killed
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--fw-dir", required=True, help="folder with the own .BFS, .BSS and .BDS files")
    p.add_argument("--nand", type=Path, help="raw image of the own internal NAND (read only)")
    p.add_argument("--out", type=Path, help="write ranges and report as JSON (holds no firmware bytes)")
    a = p.parse_args()
    try:
        fw = firmware.Firmware.find(a.fw_dir)
        firmware.identify(fw)                         # an unknown build is refused before any worker starts
        ranges, report = start_phase(fw, a.nand.read_bytes() if a.nand else None)
    except Exception as error:
        print(f"Emulation failed: {error}", file=sys.stderr)
        return 1
    hexed = {k: [[f"0x{s:08x}", f"0x{e:08x}"] for s, e in v] for k, v in ranges.items()}
    for name, r in report.items():
        print(f"{name:24} {json.dumps(r['events_ms'])} panel={r['panel']} bytes={r['bytes']}"
              + (f" ASSERT {r['asserts']}" if r["asserts"] else ""))
    for kind, rs in ranges.items():
        print(f"start phase {kind}: {len(rs)} ranges, {sum(e - s for s, e in rs)} bytes")
    if a.out:
        a.out.write_text(json.dumps({
            "schema": 1, "firmware_sha256": fw.bss.sha256, "nand": bool(a.nand),
            "ranges": hexed, "scenarios": report,
        }, indent=1))
    return 1 if any(r["asserts"] for r in report.values()) else 0


if __name__ == "__main__":
    sys.exit(main())
