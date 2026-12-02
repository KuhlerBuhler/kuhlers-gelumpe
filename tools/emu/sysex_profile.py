# SPDX-License-Identifier: GPL-2.0-only
"""Where the time of a BLECH FILE READ goes on the ARM, and what the firmware does with a second request that comes while
the first is being answered (docs/messungen/2026-11-30-usb-schneller.md).

    tools/emu/.venv/bin/python tools/emu/sysex_profile.py profile --patched PATCHED.VSB [--size 32768]
    tools/emu/.venv/bin/python tools/emu/sysex_profile.py queue --patched PATCHED.VSB

profile  Instructions the ARM runs for one FILE READ, by area of code: the CRC-32, the 7-bit packing, FatFs (open, seek, read,
         close), the firmware's byte loop that puts the reply into the output ring, and the rest of the patch. The count is
         exact (the emulator's block hook); the time is those instructions at the emulator's rate plus the surcharge of the
         device cost model for the bytes the loops read (devicetime.py). The card and the USB driver are not part of it: the
         emulator answers the card on a fixed raster and has no USB at all, the reply goes out over the emulated DIN line.
queue    A second request sent while the first is still being answered, at three moments (right behind it on the line, while
         the card is read, while the reply goes out) and for equal and different lengths. Which replies come, in which
         order, and whether each carries the bytes of its own request.

Both work on the Sampler's builds (Hacktribe, Korg's red); the code of the patch is the same on the blue.
"""
import argparse
import collections
import json
import random
import struct
import sys
import zlib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools" / "patch"))
sys.path.insert(0, str(Path(__file__).parent))
sys.path.append(str(ROOT / "tools" / "device"))

import blech_sysex as spec  # noqa: E402
import cardstore  # noqa: E402
import devicetime  # noqa: E402
import fat32  # noqa: E402
import lifetime  # noqa: E402
import sysex_cases as sc  # noqa: E402
import unicorn  # noqa: E402
from sdcard import MemoryMedium, SDCard  # noqa: E402
from splash_cases import Dev  # noqa: E402
from unicorn import arm_const as A  # noqa: E402

FATFS = (0xC009DB60, 0xC009F100)           # f_open to the end of f_getfree and f_mkdir (docs/messungen/2026-10-26-sample-datei-sysex.md)
RING = (0xC0024BF4, 0xC0024D04)            # the firmware's byte loop that fills an output ring (TX_SEND calls it)
NS = devicetime.ALU_NS_PER_INSN


def device(payload, flash, data):
    """A started device with `data` as the update file on its card, and the editor's side of the line."""
    folder = cardstore.card_folder(bytes(payload))
    image = fat32.format_image(64 * 1024 * 1024)
    volume = fat32.Volume(image)
    volume.write(f"KORG/{folder}/System/SYSTEM.VSB", data)
    volume.close()
    dev = Dev(payload, flash, 0)
    dev.m.insert_card(SDCard(MemoryMedium(bytearray(image))))
    dev.run(1.0)
    link = sc.Link(dev)
    link.find_channel()
    return dev, link


def test_file(length=256 * 1024):
    rng = random.Random(20261130)
    return bytes(rng.getrandbits(8) for _ in range(length))


def profile(payload, flash, size):
    data = test_file()
    dev, link = device(payload, flash, data)
    m, uc = dev.m, dev.m.uc
    symbols = spec.build_code()[2]
    areas = [
        ("pack", symbols["pack"], symbols["crc_feed"]), ("pack", symbols["pack_group"], symbols["memcpy"]),
        ("crc32", symbols["crc_feed"], spec.CODE3_END), ("crc32", symbols["crc32"], symbols["upload_crc"]),
        ("memcpy", symbols["memcpy"], symbols["policy"]),
        ("fatfs", *FATFS),
        ("ring", *RING),
        ("patch", spec.CODE_AT, spec.CODE_END),
        ("patch", spec.SAMPLE_AT, spec.SAMPLE_END),
        ("patch", spec.CODE3_AT, spec.CODE3_END),
    ]
    counts, state = collections.Counter(), {"on": False}

    def block(_uc, address, length, _data):
        if state["on"]:
            for name, lo, hi in areas:
                if lo <= address < hi:
                    counts[name] += length // 4
                    return
            counts["other"] += length // 4

    uc.hook_add(unicorn.UC_HOOK_BLOCK, block)
    uc.ctl_flush_tb()
    state["on"] = True
    reply = link.file_read(0, size, wait=600)
    state["on"] = False
    ok = bool(reply and reply["status"] == 0 and reply["crc_ok"] and reply["data"] == data[:size])
    out = {"size": size, "ok": ok, "instructions": dict(counts)}
    # the loops read their input a byte at a time from a block the card just wrote: a streaming read of `size` bytes
    for name in ("crc32", "pack"):
        out[f"{name}_ns"] = devicetime.estimate_device_ns(counts[name] * NS, read_stream_bytes=size)
    out["ring_ns"] = counts["ring"] * NS
    out["fatfs_ns"] = counts["fatfs"] * NS
    out["per_byte"] = {name: round(counts[name] / size, 2) for name in ("crc32", "pack", "ring", "fatfs")}
    return out


def queue(payload, flash):
    """Request A, then request B, with B sent `delay` ms after A on the line."""
    data = test_file()
    rows = []
    for label, delay, a_len, b_len in (("B right behind A", 0, 2048, 2048), ("B while the card is read", 12, 2048, 2048),
                                       ("B while the reply goes out", 300, 2048, 2048), ("B right behind A, shorter", 0, 2048, 1024),
                                       ("B while the card is read, shorter", 12, 2048, 1024)):
        dev, link = device(payload, flash, data)
        m = dev.m
        process = []

        def mark(u, address, size, user):
            process.append(round((m.time_ns - t0) / 1e6, 1))

        at, code, symbols = spec.build_code()
        uc = m.uc
        uc.hook_add(unicorn.UC_HOOK_CODE, mark, begin=symbols["do_fread"], end=symbols["do_fread"])
        request_a = sc.frame(link.channel, spec.FUNC_FREAD, struct.pack("<II", 0, a_len))
        request_b = sc.frame(link.channel, spec.FUNC_FREAD, struct.pack("<II", a_len, b_len))
        t0 = m.time_ns
        m.midi(request_a)
        sent, replies, last = False, [], 0.0
        error = None
        try:
            while (m.time_ns - t0) / 1e6 < 120_000:
                dev.run(0.002)
                now = (m.time_ns - t0) / 1e6
                if not sent and now >= delay:
                    m.midi(request_b)
                    sent = True
                for r in m.midi_out():
                    replies.append((r, now))
                    last = now
                if sent and replies and (len(replies) >= 2 or now > last + 8000):
                    break
        except AssertionError as e:
            error = str(e)
        got = []
        for r, now in replies:
            words = sc.dec(r[7:-1])
            status, offset, length, crc = struct.unpack_from("<4I", words)
            body = words[20:20 + length]
            got.append({"offset": offset, "length": length, "crc_ok": zlib.crc32(body) == crc, "bytes_ok": body == data[offset:offset + length]})
        rows.append({"case": label, "delay_ms": delay, "lengths": [a_len, b_len], "do_fread_ms": process, "replies": got, "error": error})
    return rows


def main():
    lifetime.load_gate()
    lifetime.exit_with_parent()
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("what", choices=("profile", "queue"))
    p.add_argument("--patched", required=True, type=Path)
    p.add_argument("--size", type=int, default=spec.MAX_BLOCK)
    a = p.parse_args()
    payload = a.patched.read_bytes()[0x100:]
    print(json.dumps(profile(payload, None, a.size) if a.what == "profile" else queue(payload, None), indent=1))


if __name__ == "__main__":
    main()
