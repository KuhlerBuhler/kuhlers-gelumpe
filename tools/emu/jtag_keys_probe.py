# SPDX-License-Identifier: GPL-2.0-only
"""The JTAG key path of the rescue (tools/jtag/rescue/press2.py) in the emulator, on Korg's original 2.02.

    tools/emu/.venv/bin/python tools/emu/jtag_keys_probe.py --red korg-red-2.02.VSB --blue korg-blue-2.02.VSB

For each colour: boot Korg's firmware with a card that holds the same file as SYSTEM.VSB, write press2's stub into RAM and
feed every key through it (the stub's own code calls the firmware's queue and event functions, as on the device), walk
press2.to_question() to "SOFTWARE UPDATE / Are You Sure ?", then press2.confirm() and check that the update erases the
firmware block of the flash. Also checks that press2's LCD address holds the picture the display shows. --card puts
another file on the card (default: the same one), --battery runs on full batteries instead of the adapter.

The firmware files are the user's own and stay outside the repository.
"""
import argparse
import struct
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(Path(__file__).resolve().parent), str(ROOT / "tools" / "patch"), str(ROOT / "tools" / "jtag" / "rescue")]

import fat32
import press2
from synth_update_probe import FIRMWARE
from sdcard import MemoryMedium, SDCard
from splash_cases import Dev, TRAP

CARD_FOLDER = {"red": "electribe sampler", "blue": "electribe"}


def run(model, vsb, card=None, battery=False):
    press2.model = model
    dev = Dev(vsb[0x100:], adapter=not battery)
    img = fat32.format_image(128 * 1024 * 1024)
    volume = fat32.Volume(img)
    volume.write(f"KORG/{CARD_FOLDER[model]}/System/SYSTEM.VSB", card or vsb)
    volume.close()
    dev.m.insert_card(SDCard(MemoryMedium(img)))
    dev.run(8)
    if battery:
        dev.m.battery(200)              # full batteries (raw 160 counts as 100 %); without a reading the update does not write
        dev.run(1)
    uc = dev.m.uc
    for i, word in enumerate(press2.build()):
        uc.mem_write(press2.STUB + 4 * i, struct.pack("<I", word))
    uc.mem_write(press2.FLAG, bytes(8))
    uc.mem_write(press2.RETPC, struct.pack("<I", TRAP))     # the stub returns to the caller instead of an interrupted pc

    def key(name, down):
        uc.mem_write(press2.MSG, bytes([0, press2.KEYS[name], down, 0, 0, 0, 0, 0]))
        count = dev.u32(press2.FLAG)
        dev.call(press2.STUB)
        if dev.u32(press2.FLAG) != count + 1:
            raise AssertionError(f"the stub did not finish for {name}")

    def press(name):
        key(name, 1); dev.run(0.15); key(name, 0); dev.run(0.6)

    def screen():
        cur = dev.u32(dev.u32(press2.MODELS[model]["SCREENS"]) + 0x20)
        return dev.screen()["number"], dev.u32(cur + 0x30)

    results = {}
    err = press2.to_question(press, screen)
    results["question"] = (err is None, err or screen())
    results["lcd"] = (bytes(b for page in dev.m.fb for b in page) == dev.read(press2.LCD, 1024), "LCD buffer == display")
    erases = []
    erase = dev.m.flash.erase
    dev.m.flash.erase = lambda size: (erases.append(dev.m.flash.addr), erase(size))[1]   # after the boot: kept boots pickle the flash
    press2.confirm(press)
    for _ in range(12):
        dev.run(5)
        if any(FIRMWARE[0] <= at < FIRMWARE[1] for at in erases):
            break
    in_firmware = sum(FIRMWARE[0] <= at < FIRMWARE[1] for at in erases)
    results["update_writes"] = (in_firmware > 0, f"{in_firmware} erases in the firmware block")
    return results


def main():
    ap = argparse.ArgumentParser(description="JTAG key path of the rescue in the emulator")
    ap.add_argument("--red", type=Path)
    ap.add_argument("--blue", type=Path)
    ap.add_argument("--card", type=Path)
    ap.add_argument("--battery", action="store_true", help="on full batteries instead of the adapter")
    a = ap.parse_args()
    failed = 0
    for model, path in (("red", a.red), ("blue", a.blue)):
        if not path:
            continue
        for name, (ok, detail) in run(model, path.read_bytes(), a.card and a.card.read_bytes(), a.battery).items():
            print(f"{'ok  ' if ok else 'FAIL'} {model} {name}: {detail}")
            failed += not ok
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
