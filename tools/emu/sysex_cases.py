# SPDX-License-Identifier: GPL-2.0-only
"""Emulator checks for BLECH's own SysEx commands (tools/patch/blech_sysex.py,
docs/messungen/2026-10-15-blech-sysex.md).

check.py runs `cases` on every patched copy that carries the patch's hooks. The device is talked to over the
emulated DIN line, as the editor does through the emulator's `POST /midi`: INFO, READ and the two messages of a
write, every block with its CRC-32, large blocks, random writes read back over many blocks, every refusal of the
protection table (against the rule of src/protect.mjs, `--vectors`), a bad CRC, a DATA message nobody declared, other
SysEx and the panel unaffected, and with EXIT held at power-on no answer at all.

    tools/emu/.venv/bin/python tools/emu/sysex_cases.py cases --patched NEW.VSB [--flash dump.bin] [--vectors vectors.json]
    tools/emu/.venv/bin/python tools/emu/sysex_cases.py speed --patched NEW.VSB [--flash dump.bin]
    tools/emu/.venv/bin/python tools/emu/sysex_cases.py hotpatch --patched HT.VSB        # tools/device/hot_patch.py, DEV MODE
    tools/emu/.venv/bin/python tools/emu/sysex_cases.py hotpatch-full --patched HT.VSB
"""

import argparse
import contextlib
import hashlib
import json
import random
import struct
import sys
import tempfile
import time
import zlib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools" / "patch"))
sys.path.insert(0, str(Path(__file__).parent))
sys.path.append(str(ROOT / "tools" / "device"))   # hot_patch, remote_press; last, so tools/emu/backlight.py wins

import blech_sysex as spec  # noqa: E402
import synthaddr  # noqa: E402
from machine import load_flash  # noqa: E402
from splash_cases import Dev  # noqa: E402
from swap_cases import has_hooks as has_swap  # noqa: E402
import sample_swap as swap  # noqa: E402
import cardstore  # noqa: E402
import fat32  # noqa: E402
import hot_patch as hp  # noqa: E402
import lifetime  # noqa: E402
import machine  # noqa: E402
import make_hot_fixtures  # noqa: E402
import menu_cases as mc  # noqa: E402
import musb  # noqa: E402
import parallel  # noqa: E402
import sysex_trace  # noqa: E402
import unicorn  # noqa: E402
from remote_press import Blech, KEY as RM_KEY, remote_of, stub as remote_stub, word as remote_word  # noqa: E402
from sdcard import MemoryMedium, SDCard  # noqa: E402
from unicorn.arm_const import UC_ARM_REG_PC  # noqa: E402
from usb_link import Line  # noqa: E402
import usbfile  # noqa: E402

IMAGE = 0xC0000000
KILL = spec.KILL_SWITCH
OK, BAD_CRC, REFUSED, RANGE, VERIFY = spec.STATUS_OK, spec.STATUS_BAD_CRC, spec.STATUS_REFUSED, spec.STATUS_RANGE, spec.STATUS_VERIFY
SCRATCH = 0xC3000000            # RAM nothing uses: above the firmware's stacks and buffers, below the end of the window
NAMES = {OK: "ok", BAD_CRC: "bad crc", REFUSED: "refused", RANGE: "out of range", VERIFY: "readback differs"}
SEARCH = bytes([0xF0, 0x42, 0x50, 0x00, 0x00, 0xF7])


def has_hooks(payload):
    """True when both hooks branch into the patch's code."""
    for site in (spec.CLASSIFY_HOOK, spec.PROCESS_HOOK):
        if synthaddr.is_synth(payload):
            site = synthaddr.tr(site)
        word = struct.unpack_from("<I", payload, site - IMAGE)[0]
        if word >> 24 != 0xEA:
            return False
        off = (word & 0xFFFFFF) | (0xFF000000 if word & 0x800000 else 0)
        if not spec.CODE_AT <= site + 8 + (off << 2) < spec.CODE_END:
            return False
    return True


def table_of(payload):
    """The protection table the patch carries, as bytes."""
    regions, windows = struct.unpack_from("<II", payload, spec.TABLE_AT - IMAGE)
    return bytes(payload[spec.TABLE_AT - IMAGE:spec.TABLE_AT - IMAGE + 4 * (2 + 3 * regions + 5 * windows)])


def build_of(payload):
    """Which build the table was cut for: Korg's records start at 0xC00A7F60, Hacktribe's insert table at 0xC00A80F0 (src/plan.mjs)."""
    table = table_of(payload)
    regions, windows = struct.unpack_from("<II", table, 0)
    starts = [struct.unpack_from("<5I", table, 4 * (2 + 3 * regions + 5 * i))[0] for i in range(windows)]
    return "stock" if 0xC00A7F60 in starts else "hacktribe"


def enc(raw):
    """The 7-bit packing of every Electribe SysEx payload (src/bytes.mjs): the high bits of seven bytes first, then the seven."""
    out = bytearray()
    for i in range(0, len(raw), 7):
        group = raw[i:i + 7]
        out.append(sum((v >> 7) << k for k, v in enumerate(group)))
        out += bytes(v & 0x7F for v in group)
    return bytes(out)


def dec(packed):
    out = bytearray()
    for i in range(0, len(packed), 8):
        group = packed[i:i + 8]
        out += bytes(group[k] | (((group[0] >> (k - 1)) & 1) << 7) for k in range(1, len(group)))
    return bytes(out)


MODEL = 0x24        # the model byte of the frame; the synth's firmware says 0x23 to the device search (synth_cases sets it)


def frame(channel, func, words=b""):
    return bytes([0xF0, 0x42, 0x30 + channel, 0x00, 0x01, MODEL, func]) + enc(words) + b"\xf7"


def entry(name, ok, detail):
    return {"id": f"sysex:{name}", "ok": bool(ok), "detail": detail}


class Link:
    """The editor's side of the line: messages in over DIN, replies and their device time out."""

    def __init__(self, dev, step=0.05):
        self.dev, self.m, self.step = dev, dev.m, step
        self.channel = 0
        self.log = []                # (what, device ms, wall seconds, bytes on the wire)
        self.queue = []              # answers that came in while a host sent ahead (next_reply)
        self.read_permission = None
        free = [(spec.BUF_END, spec.FILE_AREA)]
        self.owned = []
        if has_swap(bytes(self.m.uc.mem_read(IMAGE, 0x200000))):
            for lo, hi, _ in swap.AREAS:
                lo, hi = max(lo, spec.BUF_END), min(hi, spec.FILE_AREA)
                if lo >= hi:
                    continue
                self.owned.append((lo, bytes(self.m.uc.mem_read(lo, hi - lo))))
                self.m.uc.hook_add(unicorn.UC_HOOK_MEM_READ, self.owned_read, begin=lo, end=hi - 1)
                self.m.uc.hook_add(unicorn.UC_HOOK_MEM_WRITE, self.owned_write, begin=lo, end=hi - 1)
                free = [(start, end) for a, b in free for start, end in ((a, min(b, lo)), (max(a, hi), b)) if start < end]
        self.guards = [(lo, b'\xd3' * (hi - lo)) for lo, hi in free]
        for lo, guard in self.guards:
            self.m.uc.mem_write(lo, guard)
            self.m.uc.hook_add(unicorn.UC_HOOK_MEM_READ | unicorn.UC_HOOK_MEM_WRITE, self.guard_access,
                               begin=lo, end=lo + len(guard) - 1)

    def guard_access(self, _uc, _access, address, size, _value, _data):
        raise AssertionError(f'SysEx released RAM accessed at {address:#x}+{size}')

    def owned_write(self, _uc, _access, address, size, _value, _data):
        raise AssertionError(f'live swap code overwritten at {address:#x}+{size}')

    def owned_read(self, uc, _access, address, size, _value, _data):
        pc = uc.reg_read(UC_ARM_REG_PC)
        if any(lo <= pc < hi for lo, hi, _ in swap.AREAS):
            return
        if self.read_permission is not None:
            lo, hi = self.read_permission
            if lo <= address and address + size <= hi:
                return
        raise AssertionError(f'undeclared read of live swap code at {address:#x}+{size} from {pc:#x}')

    def check_guards(self):
        for lo, guard in self.guards:
            if bytes(self.m.uc.mem_read(lo, len(guard))) != guard:
                raise AssertionError('SysEx changed released RAM')
        for lo, code in self.owned:
            if bytes(self.m.uc.mem_read(lo, len(code))) != code:
                raise AssertionError('live swap code changed')

    def exchange(self, msg, wait=60.0, quiet=0.2, fragments=None):
        """Send one message, collect what comes back until the line is quiet for `quiet` s after the first reply (or `wait` s pass)."""
        m, dev = self.m, self.dev
        t0, wall = m.time_ns, time.time()
        pending = []
        if fragments:
            at, i = 0, 0
            while at < len(msg):
                count = fragments[i % len(fragments)]
                pending.append(msg[at:at + count])
                at += count
                i += 1
        else:
            pending.append(msg)
        m.midi(pending.pop(0))
        replies, first = [], None
        end = m.time_ns / 1e9 + wait
        while m.time_ns / 1e9 < end:
            dev.run(self.step)
            if pending:
                m.midi(pending.pop(0))
            got = m.midi_out()
            replies += got
            if got and first is None:
                first = m.time_ns
            if first is not None and not pending and not got and (m.time_ns - first) / 1e9 >= quiet:
                break
        self.check_guards()
        done = first if first is not None else m.time_ns
        self.log.append((msg[6] if len(msg) > 6 else 0,(done - t0) / 1e6, time.time() - wall, len(msg) + sum(map(len, replies))))
        return replies, (done - t0) / 1e6

    def find_channel(self):
        replies, _ = self.exchange(SEARCH, wait=2.0)
        self.channel = replies[0][4] & 0x0F if replies else 0
        return self.channel

    def ask(self, func, words=b"", reply=None, wait=60.0):
        """The payload words of the reply to a message of ours, None when none came; and the device time it took."""
        previous = self.read_permission
        self.read_permission = None
        if func == spec.FUNC_READ and len(words) == 8:
            address, length = struct.unpack('<II', words)
            if 0 < length <= spec.MAX_BLOCK and address + length <= 0x100000000:
                self.read_permission = (address, address + length)
        try:
            replies, ms = self.exchange(frame(self.channel, func, words), wait=wait)
        finally:
            self.read_permission = previous
        ours = [r for r in replies if len(r) > 7 and r[6] == (reply or func + 8)]
        if not ours:
            return None, ms
        r = ours[0]
        return {"head": r[:7], "words": dec(r[7:-1]), "raw": r}, ms

    def info(self):
        r, ms = self.ask(spec.FUNC_INFO)
        if not r:
            return None
        s, version, flags, max_block, table_crc, max_flash = struct.unpack_from("<6I", r["words"])
        return {"status": s, "version": version, "flags": flags, "max_block": max_block, "table_crc": table_crc, "max_flash": max_flash, "ms": ms}

    def send(self, msg):
        """A message onto the line, without waiting for an answer (a host that sends ahead)."""
        self.m.midi(msg)

    def next_reply(self, wait=120.0):
        """The next answer of ours that comes in, as (function, words); None when none comes within `wait` device seconds."""
        end = self.m.time_ns / 1e9 + wait
        while self.m.time_ns / 1e9 < end:
            if self.queue:
                reply = self.queue.pop(0)
                self.check_guards()
                return reply[6], dec(reply[7:-1])
            self.dev.run(self.step)
            self.queue.extend(r for r in self.m.midi_out() if len(r) > 7)
        return None

    def flash(self, addr, n, wait=60.0):
        """FLASH READ: the same answer as READ, from the flash."""
        r, ms = self.ask(spec.FUNC_FLASH, struct.pack("<II", addr, n), wait=wait)
        if not r:
            return None
        s, a, length, crc = struct.unpack_from("<4I", r["words"])
        data = r["words"][16:]
        return {"status": s, "addr": a, "length": length, "crc": crc, "data": data, "crc_ok": zlib.crc32(data) == crc, "ms": ms}

    def read(self, addr, n, wait=120.0):
        r, ms = self.ask(spec.FUNC_READ, struct.pack("<II", addr, n), wait=wait)
        if not r:
            return None
        w = r["words"]
        s, a, length, crc = struct.unpack_from("<4I", w)
        data = w[16:]
        return {"status": s, "addr": a, "length": length, "crc": crc, "data": data, "crc_ok": zlib.crc32(data) == crc, "ms": ms, "size": len(r["raw"])}

    def file_read(self, offset, n, wait=120.0):
        """FILE READ of the update file: status, offset, length, CRC, the file's size and the bytes."""
        r, ms = self.ask(spec.FUNC_FREAD, struct.pack("<II", offset, n), wait=wait)
        if not r:
            return None
        s, a, length, crc, size = struct.unpack_from("<5I", r["words"])
        data = r["words"][20:20 + length]
        return {"status": s, "offset": a, "length": length, "crc": crc, "size": size, "data": data, "crc_ok": zlib.crc32(data) == crc, "ms": ms}

    def file_write(self, offset, data, crc=None, wait=120.0):
        """FILE BEGIN, and when it says ok, DATA. Returns (begin reply, data reply or None)."""
        crc = zlib.crc32(data) if crc is None else crc
        r, _ = self.ask(spec.FUNC_FBEGIN, struct.pack("<III", offset, len(data), crc))
        if not r:
            return None, None
        s, a, length = struct.unpack_from("<3I", r["words"])
        begin = {"status": s, "offset": a, "length": length}
        if s != OK:
            return begin, None
        r, _ = self.ask(spec.FUNC_DATA, data, wait=wait)
        if not r:
            return begin, None
        s, a, length, crc2 = struct.unpack_from("<4I", r["words"])
        return begin, {"status": s, "offset": a, "length": length, "crc": crc2}

    def plugin_write(self, name, data, offset=0, wait=120.0):
        """PLUGIN BEGIN (the name as raw bytes, padded to 16), and when it says ok, DATA."""
        raw = name if isinstance(name, bytes) else name.encode("latin1")
        r, _ = self.ask(spec.FUNC_PBEGIN, struct.pack("<III", offset, len(data), zlib.crc32(data)) + raw.ljust(spec.NAME_MAX, b"\0")[:spec.NAME_MAX], reply=spec.REPLY_FBEGIN)
        if not r:
            return None, None
        s, a, length = struct.unpack_from("<3I", r["words"])
        begin = {"status": s, "offset": a, "length": length}
        if s != OK:
            return begin, None
        r, _ = self.ask(spec.FUNC_DATA, data, wait=wait)
        if not r:
            return begin, None
        s, a, length, crc2 = struct.unpack_from("<4I", r["words"])
        return begin, {"status": s, "offset": a, "length": length, "crc": crc2}

    def boot_delete(self, name, wait=120.0):
        """PLUGIN BEGIN with bit 31 and length 0: deletes KORG/blechtribe/System/<name>.VSB, answered as FILE BEGIN is."""
        raw = name if isinstance(name, bytes) else name.encode("latin1")
        r, _ = self.ask(spec.FUNC_PBEGIN, struct.pack("<III", spec.FILE_OTHER, 0, 0) + raw.ljust(spec.NAME_MAX, b"\0")[:spec.NAME_MAX], reply=spec.REPLY_FBEGIN, wait=wait)
        if not r:
            return None
        s, a, length = struct.unpack_from("<3I", r["words"])
        return {"status": s, "offset": a, "length": length}

    def media_delete(self, name, offset=spec.FILE_MEDIA, wait=120.0):
        """PLUGIN BEGIN with bit 30 (bit 29 for .blla) and length 0: deletes KORG/blechtribe/Media/<name>.bmp, answered as FILE BEGIN is."""
        raw = name if isinstance(name, bytes) else name.encode("latin1")
        r, _ = self.ask(spec.FUNC_PBEGIN, struct.pack("<III", offset, 0, 0) + raw.ljust(spec.NAME_MAX, b"\0")[:spec.NAME_MAX], reply=spec.REPLY_FBEGIN, wait=wait)
        if not r:
            return None
        s, a, length = struct.unpack_from("<3I", r["words"])
        return {"status": s, "offset": a, "length": length}

    def folder_list(self, index, wait=120.0, folder=0):
        """FOLDER LIST: entry `index` of KORG/blechtribe/System (folder 1: Media): status, index, size, attribute (the FatFs result with status 6), name."""
        r, _ = self.ask(spec.FUNC_LIST, struct.pack("<II", index, folder), reply=spec.REPLY_LIST, wait=wait)
        if not r:
            return None
        s, i, size, attr = struct.unpack_from("<4I", r["words"])
        name = r["words"][16:16 + spec.LIST_NAME].split(b"\0")[0].decode("latin1")
        return {"status": s, "index": i, "size": size, "attr": attr, "name": name, "length": len(r["words"])}

    def fx_slot(self, kind, slot, wait=60.0):
        """FX SLOT: room for an effect on `slot` (as the menu shows it) of the insert (1) or master (2) menu: status, kind, slot, length now."""
        r, _ = self.ask(spec.FUNC_SLOT, struct.pack("<II", kind, slot), reply=spec.REPLY_SLOT, wait=wait)
        if not r:
            return None
        s, k, n, count = struct.unpack_from("<4I", r["words"])
        return {"status": s, "kind": k, "slot": n, "count": count}

    def file_copy(self, source, target, n, wait=120.0):
        """FILE COPY between the two sample files: status, the bytes copied and their CRC-32."""
        r, _ = self.ask(spec.FUNC_COPY, struct.pack("<III", source, target, n), reply=spec.REPLY_COPY, wait=wait)
        if not r:
            return None
        s, copied, crc = struct.unpack_from("<3I", r["words"])
        return {"status": s, "copied": copied, "crc": crc}

    def file_delete(self, selector, wait=120.0):
        """FILE DELETE of a sample file: status and the word asked."""
        r, _ = self.ask(spec.FUNC_DELETE, struct.pack("<I", selector), reply=spec.REPLY_DELETE, wait=wait)
        if not r:
            return None
        s, word = struct.unpack_from("<2I", r["words"])
        return {"status": s, "selector": word}

    def file_crc(self, offset, n, wait=120.0):
        """FILE CRC of a range of a sample file: status, offset, the bytes read and their CRC-32."""
        r, _ = self.ask(spec.FUNC_CRC, struct.pack("<II", offset, n), reply=spec.REPLY_CRC, wait=wait)
        if not r:
            return None
        s, a, length, crc = struct.unpack_from("<4I", r["words"])
        return {"status": s, "offset": a, "length": length, "crc": crc}

    def write(self, addr, data, crc=None, send_data=True, wait=120.0):
        """BEGIN, and when it says ok, DATA. Returns (begin reply, data reply or None)."""
        crc = zlib.crc32(data) if crc is None else crc
        r, ms1 = self.ask(spec.FUNC_BEGIN, struct.pack("<III", addr, len(data), crc))
        if not r:
            return None, None
        s, a, length = struct.unpack_from("<3I", r["words"])
        begin = {"status": s, "addr": a, "length": length, "ms": ms1}
        if s != OK or not send_data:
            return begin, None
        r, ms2 = self.ask(spec.FUNC_DATA, data, wait=wait)
        if not r:
            return begin, None
        s, a, length, crc2 = struct.unpack_from("<4I", r["words"])
        return begin, {"status": s, "addr": a, "length": length, "crc": crc2, "ms": ms2, "size": len(r["raw"])}


def boot(payload, flash, held=0, run=1.0, link=True):
    dev = Dev(payload, flash, held)
    dev.run(run)
    if not link:
        return dev
    lk = Link(dev)
    lk.find_channel()
    return dev, lk


def mem(dev, addr, n):
    return bytes(dev.m.uc.mem_read(addr, n))


def case_protocol(payload, flash, vectors=None):
    """INFO, READ and WRITE of every size, random blocks read back, the refusals of the table, a bad CRC, a DATA message nobody declared."""
    dev, lk = boot(payload, flash)
    out = []
    info = lk.info()
    table = table_of(payload)
    out.append(entry("info", info and info["status"] == OK and info["version"] == spec.PROTOCOL_VERSION and info["flags"] == spec.FLAGS
                     and info["max_block"] == spec.MAX_BLOCK and info["table_crc"] == zlib.crc32(table) and info["max_flash"] == spec.FLASH_MAX,
                     f"version {info and info['version']}, flags {info and hex(info['flags'])}, largest block {info and info['max_block']}, "
                     f"largest flash block {info and info['max_flash']}, "
                     f"table CRC {info and hex(info['table_crc'])} against the table in the image {hex(zlib.crc32(table))} ({len(table)} bytes), answer after {info and round(info['ms'])} ms"))

    bad = []
    for size in (1, 4, 7, 8, 13, 524, 4096, 16384, spec.MAX_BLOCK):
        r = lk.read(IMAGE + 0x40, size)
        if not (r and r["status"] == OK and r["length"] == size and r["crc_ok"] and r["data"] == mem(dev, IMAGE + 0x40, size)):
            bad.append(size)
    out.append(entry("read_sizes", not bad, "reads of 1, 4, 7, 8, 13, 524, 4096, 16384 and 32768 bytes come back whole, with the CRC and the bytes of RAM" if not bad else f"sizes that failed: {bad}"))

    rng = random.Random(20261015)
    bad, total, begin_ms = [], 0, []
    for i in range(48):
        size = rng.choice([1, 2, 3, 5, 7, 8, 9, 15, 16, 100, 256, 524, 1000, 4096, 6000, spec.MAX_BLOCK]) if i < 40 else rng.randint(1, spec.MAX_BLOCK)
        addr = SCRATCH + rng.randint(0, 0x100000)
        data = bytes(rng.getrandbits(8) for _ in range(size))
        begin, done = lk.write(addr, data)
        okay = begin and begin["status"] == OK and done and done["status"] == OK and done["crc"] == zlib.crc32(data) and mem(dev, addr, size) == data
        if okay and i % 6 == 0:
            r = lk.read(addr, size)
            okay = r and r["status"] == OK and r["data"] == data and r["crc_ok"]
        if not okay:
            bad.append((i, size, begin and begin["status"], done and done["status"]))
        total += size
    out.append(entry("write_random", not bad, f"48 random blocks of 1 to {spec.MAX_BLOCK} bytes ({total} bytes), each written, its read-back CRC equal to the block's and the bytes of RAM equal; every sixth read again over the line" if not bad else f"failed: {bad[:5]}"))

    data = bytes(range(256)) * 2
    begin, done = lk.write(SCRATCH + 0x200000, data, crc=zlib.crc32(data) ^ 1)
    before = mem(dev, SCRATCH + 0x200000, len(data))
    out.append(entry("bad_crc", begin and begin["status"] == OK and done and done["status"] == BAD_CRC and done["crc"] == zlib.crc32(data) and before != data,
                     f"a DATA message whose CRC does not match is answered {done and NAMES.get(done['status'])}, with the CRC of what arrived, and nothing is written"))
    begin, done = lk.write(SCRATCH + 0x200000, data)
    out.append(entry("after_bad_crc", done and done["status"] == OK and mem(dev, SCRATCH + 0x200000, len(data)) == data, "the next write goes through"))

    r, ms = lk.ask(spec.FUNC_DATA, b"x" * 16, wait=1.5)
    again = lk.info()
    out.append(entry("data_without_begin", r is None and again and again["status"] == OK, "a DATA message that no BEGIN declared is not taken in and not answered, the next INFO is"))
    begin, done = lk.write(SCRATCH + 0x300000, b"abc")
    r, ms = lk.ask(spec.FUNC_DATA, b"abc", wait=1.5)
    out.append(entry("one_data_per_begin", begin and done and begin["status"] == OK and done["status"] == OK and r is None, "after its DATA a BEGIN is used up: a second DATA message gets no answer"))

    short = lk.ask(spec.FUNC_BEGIN, struct.pack("<III", SCRATCH + 0x300000, 64, 0))[0]
    replies, _ = lk.exchange(frame(lk.channel, spec.FUNC_DATA, b"y" * 10), wait=2.0)
    again = lk.info()
    out.append(entry("short_data", short and again and again["status"] == OK and not [x for x in replies if len(x) > 6 and x[6] == spec.REPLY_DATA],
                     f"a DATA message shorter than declared gets no DATA answer (the line answers {[x[6:7].hex() for x in replies]}), the next INFO is answered"))

    out.extend(range_cases(dev, lk))
    out.extend(protected_cases(dev, lk, payload, vectors))
    out.append(entry("no_asserts", not dev.m.asserts, "no assertion in the firmware during all of this" if not dev.m.asserts else str(list(dev.m.asserts))))
    return out


def range_cases(dev, lk):
    out, bad = [], []
    big = spec.MAX_BLOCK
    for name, addr, n, want in (
        ("zero", SCRATCH, 0, RANGE), ("one past the largest", SCRATCH, big + 1, RANGE),
        ("below the window", IMAGE - 4, 4, RANGE), ("past the window", spec.WINDOW[1] - 4, 8, RANGE),
        ("the last byte", spec.WINDOW[1] - 1, 1, OK), ("wraps", 0xFFFFFFF0, 0x20, RANGE), ("flash-like address", 0x00020000, 16, RANGE),
    ):
        r = lk.read(addr, n, wait=3.0)
        begin, _ = lk.write(addr, bytes(n), send_data=False) if n else (None, None)
        if not r or r["status"] != want or (n and want != OK and (not begin or begin["status"] != want)):
            bad.append((name, r and r["status"], begin and begin["status"]))
    out.append(entry("ranges", not bad, "zero length, one byte over the largest block, below, past and across the end of the window and a wrapping range are out of range, the last byte of the window is read" if not bad else f"wrong: {bad}"))
    return out


def protected_cases(dev, lk, payload, vectors):
    out = []
    refused = []
    for name, addr, n in (
        ("firmware code", 0xC0100000, 16), ("the patch's own code", spec.CODE_AT, 16), ("the patch's buffer", spec.BUF + 64, 16),
        ("the patch's table", spec.TABLE_AT, 8), ("task stacks", 0xC0210000, 16), ("heap", 0xC0700000, 16), ("sample info cache", 0xC0D00000, 16),
        ("work buffer", 0xC1000400, 16), ("work buffer beyond the stub", 0xC2000000, 16), ("start stack", 0xC2740000, 16),
        ("mirror of the firmware image", 0xC4100000, 16), ("mirror of the heap", 0xC4700000, 16),
    ):
        before = mem(dev, addr, n)
        begin, _ = lk.write(addr, bytes(range(n)), send_data=False)
        if not begin or begin["status"] != REFUSED or mem(dev, addr, n) != before:
            refused.append((name, begin and begin["status"]))
    out.append(entry("refuses_writes", not refused, "a write into the firmware, the patch's own code, buffer and table, the stacks, heap, caches, work buffer and into the mirror of the image or the heap is refused at BEGIN, nothing changes" if not refused else f"not refused: {refused}"))

    allowed = []
    build = build_of(payload)
    # Hacktribe keeps its records in two tables at 0xC00A80F0 and 0xC00B4F30; Korg's build has them in three runs from 0xC00A7F60
    records = (("an insert record", 0xC00A80F0, 524), ("the second master record", 0xC00B513C, 524)) if build == "hacktribe" else (("the first record", 0xC00A7F60, 524), ("a record in the third run", 0xC00AF520 + 3 * 524, 524))
    for name, addr, n in (("display", 0xC031B310, 1024), ("the stub buffer", 0xC1000000, 1024), ("a sample name", 0xC047B08C, 16), ("a sample tune", 0xC036AD9D, 1), *records):
        data = bytes((i * 7 + 3) & 0xFF for i in range(n))
        before = mem(dev, addr, n)
        begin, done = lk.write(addr, data)
        # the display is redrawn all the time: its bytes are not compared, the answer's read-back CRC says the copy was exact
        if not (begin and begin["status"] == OK and done and done["status"] == OK and done["crc"] == zlib.crc32(data) and (name == "display" or mem(dev, addr, n) == data)):
            allowed.append((name, begin and begin["status"], done and done["status"]))
        lk.write(addr, before)
    out.append(entry("allows_declared", not allowed, "the windows the editor writes (display, stub buffer, a sample name and tune, two preset records of the build) pass the regions they lie in" if not allowed else f"refused: {allowed}"))

    edge = (0xC00A80F0 if build == "hacktribe" else 0xC00A7F60) + 524 - 8
    straddle = lk.write(edge, bytes(16), send_data=False)[0]
    # a whole record of the other build's grid lies across two records of this one
    other = lk.write(0xC00A816C if build == "hacktribe" else 0xC00A80F0, bytes(524), send_data=False)[0]
    out.append(entry("window_edges", straddle and straddle["status"] == REFUSED and other and other["status"] == REFUSED,
                     "a write over the edge between two records, wider than either window, is refused, and so is a record of the other build's grid"))

    reads = []
    for name, addr, n in (("firmware code", 0xC0100000, 64), ("heap", 0xC0700000, 64), ("stacks", 0xC0210000, 64), ("the patch's own code", spec.CODE_AT, 64)):
        r = lk.read(addr, n, wait=5.0)
        if not (r and r["status"] == OK and r["data"] == mem(dev, addr, n) and r["crc_ok"]):
            reads.append(name)
    out.append(entry("reads_everywhere_in_the_window", not reads, "a read is refused only where the access itself is the risk; firmware, heap, stacks and the patch's code read back" if not reads else f"reads that failed: {reads}"))

    vectors = [v for v in vectors or [] if not v.get("dev")]
    if vectors:
        bad = []
        for v in vectors:
            r = lk.read(v["addr"], v["length"], wait=5.0) if v["op"] == "read" and v["length"] <= spec.MAX_BLOCK else None
            begin = lk.write(v["addr"], bytes(v["length"]), send_data=False)[0] if v["op"] == "write" and v["length"] <= spec.MAX_BLOCK else None
            got = (r or begin or {}).get("status")
            if got != v["status"]:
                bad.append((hex(v["addr"]), v["length"], v["op"], got, v["status"]))
        out.append(entry("same_rule_as_the_editor", not bad, f"{len(vectors)} ranges answered as src/protect.mjs rules for them" if not bad else f"differ from the editor's rule (addr, length, op, device, editor): {bad[:5]}"))
    return out


def hacktribe_flash_write(dev, lk, at=0x7F0000):
    """Hacktribe's 0x53 sets address and length, its 0x56 then carries the bytes and writes them to the flash. Measured over
    0x56 alone (0x53 of its own rewrites a pattern slot, see docs/messungen/2026-10-24-hacktribe-flash.md): no program or erase,
    the flash at the address unchanged."""
    data = bytes(range(16))
    lk.exchange(frame(lk.channel, 0x53, struct.pack("<II", at, len(data))), wait=3.0)
    was = bytes(dev.m.flash.mem[at:at + len(data)])
    before_counts, _ = flash_counts(dev)
    lk.exchange(frame(lk.channel, 0x56, data), wait=3.0)
    after_counts, _ = flash_counts(dev)
    changing = (0x01, 0x02, 0x20, 0x52, 0xD8, 0x60, 0xC7)
    written = {hex(k): after_counts.get(k, 0) - before_counts.get(k, 0) for k in changing if after_counts.get(k, 0) != before_counts.get(k, 0)}
    return not written and bytes(dev.m.flash.mem[at:at + len(data)]) == was, written


STUB_MARK = SCRATCH + 0x100
# The code EXEC runs in the checks: keeps its argument at STUB_MARK and returns it plus one.
STUB = struct.pack("<5I", 0xE59F1008, 0xE5810000, 0xE2800001, 0xE12FFF1E, STUB_MARK)   # ldr r1, [pc, #8]; str r0, [r1]; add r0, r0, #1; bx lr


def has_hacktribe(payload):
    return any(b != 0xFF for b in payload[0x170000:0x170040])


def hacktribe_read(lk):
    """Whether Hacktribe's 0x52 answers a RAM read."""
    r, _ = lk.exchange(frame(lk.channel, 0x52, struct.pack("<II", IMAGE + 0x40, 16)), wait=2.0)
    return any(len(x) > 9 and x[6] == 0x54 and x[7] == 0x52 for x in r)


def hacktribe_write_and_run(dev, lk):
    """Hacktribe's 0x53 and 0x54 write 16 bytes to SCRATCH, its 0x57 runs the stub BLECH put into the stub buffer before. True when
    none of it happened: SCRATCH, the stub buffer and the stub's mark as they were."""
    data = bytes(range(0x40, 0x50))
    before, stub_was, mark_was = mem(dev, SCRATCH, 16), mem(dev, spec.EXEC_START, 0x40), mem(dev, STUB_MARK, 4)
    lk.exchange(frame(lk.channel, 0x53, struct.pack("<II", SCRATCH, len(data))), wait=2.0)
    lk.exchange(frame(lk.channel, 0x54, data), wait=2.0)
    lk.exchange(frame(lk.channel, 0x57, struct.pack("<II", spec.EXEC_START, 0)), wait=2.0)
    return mem(dev, SCRATCH, 16) == before and mem(dev, spec.EXEC_START, 0x40) == stub_was and mem(dev, STUB_MARK, 4) == mark_was


def exec_cases(dev, lk):
    """EXEC runs a word of the stub buffer after BLECH wrote it there, with its argument, and answers what it returned; anywhere else
    it refuses and runs nothing. Hacktribe's own commands are dropped."""
    out = []
    begin, done = lk.write(spec.EXEC_START, STUB)
    wrote = bool(done and done["status"] == OK and mem(dev, spec.EXEC_START, len(STUB)) == STUB)
    out.append(entry("exec_stub_written", wrote, "the stub goes into the stub buffer through WRITE"))
    r, _ = lk.ask(spec.FUNC_EXEC, struct.pack("<II", spec.EXEC_START, 0x1234), reply=spec.REPLY_EXEC)
    words = struct.unpack_from("<3I", r["words"]) if r else None
    out.append(entry("exec_runs", words == (OK, spec.EXEC_START, 0x1235) and mem(dev, STUB_MARK, 4) == struct.pack("<I", 0x1234),
                     f"EXEC runs the stub with its argument in r0 and answers ok and what it returned ({words})"))
    bad = []
    for addr in (spec.EXEC_START + 2, spec.EXEC_END, spec.EXEC_START - 4, SCRATCH, IMAGE + 0x40, 0):
        dev.m.uc.mem_write(STUB_MARK, b"\0\0\0\0")
        r, _ = lk.ask(spec.FUNC_EXEC, struct.pack("<II", addr, 7), reply=spec.REPLY_EXEC)
        words = struct.unpack_from("<3I", r["words"]) if r else None
        if words != (REFUSED, addr, 0) or mem(dev, STUB_MARK, 4) != b"\0\0\0\0":
            bad.append((hex(addr), words))
    out.append(entry("exec_refused", not bad, "EXEC outside the words of the stub buffer is refused and runs nothing" if not bad else f"failed: {bad}"))
    out.append(entry("hacktribe_read_dropped", not hacktribe_read(lk), "Hacktribe's RAM read 0x52 gets no answer"))
    out.append(entry("hacktribe_write_run_dropped", hacktribe_write_and_run(dev, lk), "Hacktribe's 0x53, 0x54 and 0x57 write nothing, not even into the stub buffer, and run nothing"))
    again = lk.info()
    out.append(entry("exec_info_after", again and again["status"] == OK and again["flags"] & 0x40 and not dev.m.asserts, "INFO says EXEC (flag bit 6) and still answers after all of it, no assertion"))
    return out


def case_kill_switch(payload, flash):
    """With EXIT held at power-on both hooks pass everything on but 0x56: our function bytes get no answer, Korg's own and Hacktribe's do."""
    dev, lk = boot(payload, flash, held=KILL)
    out = []
    silent = []
    for func, words in ((spec.FUNC_INFO, b""), (spec.FUNC_READ, struct.pack("<II", IMAGE + 0x40, 16)), (spec.FUNC_BEGIN, struct.pack("<III", SCRATCH, 4, 0)),
                        (spec.FUNC_FLASH, struct.pack("<II", 0x220000, 16)), (spec.FUNC_EXEC, struct.pack("<II", spec.EXEC_START, 0))):
        r, _ = lk.ask(func, words, wait=1.5, reply=spec.REPLY_EXEC if func == spec.FUNC_EXEC else None)
        silent.append(r is None)
    out.append(entry("kill_switch_silent", all(silent), "with EXIT held at power-on INFO, READ, BEGIN, FLASH READ and EXEC get no answer"))
    out.append(entry("kill_switch_hacktribe", hacktribe_read(lk) == has_hacktribe(payload), "with EXIT held at power-on Hacktribe's RAM read 0x52 answers again" if has_hacktribe(payload) else "without Hacktribe 0x52 stays unanswered"))
    r, _ = lk.exchange(frame(lk.channel, 0x10), wait=20.0)
    out.append(entry("kill_switch_korg_still_answers", any(len(x) > 7000 for x in r), f"with EXIT held at power-on Korg's own pattern request is answered ({[len(x) for x in r]} bytes)"))
    blocked, written = hacktribe_flash_write(dev, lk)
    out.append(entry("kill_switch_no_flash_write", blocked, f"with EXIT held at power-on Hacktribe's flash write 0x56 still writes nothing ({written or 'no program or erase'})"))
    out.append(entry("kill_switch_no_asserts", not dev.m.asserts, "no assertion"))
    return out


def case_other_sysex(payload, flash):
    """Korg's SysEx and the panel work as they did; Hacktribe's own commands are dropped."""
    dev, lk = boot(payload, flash)
    out = []
    replies, _ = lk.exchange(SEARCH, wait=2.0)
    out.append(entry("search", replies and len(replies[0]) == 15, "the device search is answered"))
    pattern, _ = lk.exchange(frame(lk.channel, 0x10), wait=10.0)
    dump = next((x for x in pattern if x[6:7] == b"\x40"), None)
    out.append(entry("pattern_request", dump and len(dec(dump[7:-1])) == 0x4000, "Korg's pattern request returns the 16384 bytes of the pattern"))
    glob, _ = lk.exchange(frame(lk.channel, 0x0E), wait=5.0)
    out.append(entry("global_request", any(x[6:7] == b"\x51" for x in glob), "Korg's global request is answered with the dump"))
    if synthaddr.is_synth(payload):
        out.append(entry("hacktribe_read_dropped", not hacktribe_read(lk), "Hacktribe's RAM read 0x52 gets no answer"))
    else:
        out.extend(exec_cases(dev, lk))
    blocked, written = hacktribe_flash_write(dev, lk)
    out.append(entry("hacktribe_flash_write_dropped", blocked, f"Hacktribe's flash write 0x56 after 0x53 writes nothing ({written or 'no program or erase'})"))
    before = mem(dev, 0xC0000040, 64)
    for note in (0x3C, 0x40, 0x43):
        dev.m.midi(bytes([0x90 | lk.channel, note, 100]))
        dev.run(0.05)
        dev.m.midi(bytes([0x80 | lk.channel, note, 0]))
        dev.run(0.05)
    dev.run(0.5)
    again = lk.info()
    out.append(entry("notes", again and again["status"] == OK and not dev.m.asserts and mem(dev, 0xC0000040, 64) == before, "MIDI notes on the global channel go through, an INFO after them is answered, no assertion"))
    return out


def flash_counts(dev):
    """What the emulated flash chip was asked to do: {command: count}, and whether anything was programmed or erased."""
    f = dev.m.flash
    return dict(f.commands), f.dirty


def flash_cases(dev, lk):
    """FLASH READ on a running device (any build): sizes, the content equal to the flash, the limits, and no write or erase."""
    out = []
    mem_flash = dev.m.flash.mem
    before_counts, before_dirty = flash_counts(dev)
    bad = []
    for addr, n in ((0x220000, 16), (0, 1), (0x5E74 - 7, 7), (0x20000, 256), (0x800000, 4096), (0xFFF000, 4096), (0xFFFFFF, 1), (0x123457, 1000)):
        r = lk.flash(addr, n)
        if not (r and r["status"] == OK and r["addr"] == addr and r["length"] == n and r["crc_ok"] and r["data"] == bytes(mem_flash[addr:addr + n])):
            bad.append((hex(addr), n, r and r["status"]))
    out.append(entry("flash_read", not bad, "FLASH READ of 1 to 4096 bytes at the start (the boot image), the user-data mark, the firmware, the PCM bank and the last byte comes back whole, with the CRC-32 and the bytes of the flash" if not bad else f"failed: {bad}"))
    bad = []
    for name, addr, n, want in (("zero", 0x220000, 0, RANGE), ("over the largest block", 0, spec.FLASH_MAX + 1, RANGE), ("starts at the end", 0x1000000, 1, RANGE),
                                ("ends past the end", 0xFFFFFF, 2, RANGE), ("long past the end", 0xFFF000, 0x1001, RANGE), ("wraps", 0xFFFFFFF0, 0x20, RANGE),
                                ("far away", 0x80000000, 16, RANGE)):
        r = lk.flash(addr, n, wait=3.0)
        if not (r and r["status"] == want and r["crc"] == 0 and not r["data"]):
            bad.append((name, r and r["status"]))
    out.append(entry("flash_limits", not bad, "zero length, one byte over the largest block, a start at or past 0x1000000, a range across the end and a wrapping range are answered out of range, with no data" if not bad else f"wrong: {bad}"))
    again = lk.info()
    after_counts, after_dirty = flash_counts(dev)
    changing = (0x01, 0x02, 0x20, 0x52, 0xD8, 0x60, 0xC7)      # write status, page program, the erases
    written = {hex(k): after_counts.get(k, 0) - before_counts.get(k, 0) for k in changing if after_counts.get(k, 0) != before_counts.get(k, 0)}
    out.append(entry("flash_untouched", not written and after_dirty == before_dirty and again and again["status"] == OK,
                     f"during all of these the flash chip saw no program or erase command ({written or 'none'}), its content was not marked changed, INFO is answered"))
    out.append(entry("flash_no_asserts", not dev.m.asserts, "no assertion in the firmware"))
    return out


def file_cases(payload, flash):
    """FILE READ and FILE BEGIN: exactly the update file KORG/<folder>/System/SYSTEM.VSB, written in blocks that are read back from
    the card, a first block that makes the file anew, the size limit of a VSB, a card error without card or folder, silence with EXIT
    held at power-on. The file on the card image is compared byte for byte."""
    folder = cardstore.card_folder(bytes(payload))
    path = f"KORG/{folder}/System/SYSTEM.VSB"
    out = []

    def device(files=None, card=True, held=0):
        dev = Dev(payload, flash, held)
        if card:
            img = fat32.format_image(64 * 1024 * 1024)
            vol = fat32.Volume(img)
            for name, data in (files or {}).items():
                vol.write(name, data)
            vol.close()
            dev.m.insert_card(SDCard(MemoryMedium(bytearray(img))))
        dev.run(1.0)
        lk = Link(dev)
        lk.find_channel()
        return dev, lk

    def on_card(dev, name=path):
        try:
            vol = fat32.Volume(dev.m.mmc.card.medium.data)
            return vol.read(name)
        except Exception:
            return None

    rng = random.Random(20261018)
    data = bytes(rng.getrandbits(8) for _ in range(70000))
    dev, lk = device({f"KORG/{folder}/System/keep.txt": b"x", "KORG/blechtribe/Plugin/keep.txt": b"x"})
    none = lk.file_read(0, 0)
    out.append(entry("file_missing", none and none["status"] == spec.STATUS_FILE and none["size"] == 0 and none["crc"] == 4,
                     f"no update file yet: status {none and none['status']}, FatFs code {none and none['crc']} (4 FR_NO_FILE)"))
    results = []
    for at in range(0, len(data), spec.MAX_BLOCK):
        results.append(lk.file_write(at, data[at:at + spec.MAX_BLOCK]))
    ok = all(b and b["status"] == OK and d and d["status"] == OK and d["crc"] == zlib.crc32(data[i * spec.MAX_BLOCK:(i + 1) * spec.MAX_BLOCK]) for i, (b, d) in enumerate(results))
    out.append(entry("file_write_blocks", ok and on_card(dev) == data and not dev.m.asserts,
                     f"{len(data)} bytes in {len(results)} blocks, each read back from the card with its CRC: {ok}; the file {path} equals them: {on_card(dev) == data}"))
    size = lk.file_read(0, 0)
    back = b"".join(lk.file_read(at, min(spec.MAX_BLOCK, len(data) - at))["data"] for at in range(0, len(data), spec.MAX_BLOCK))
    tail = lk.file_read(len(data) - 100, 4096)
    out.append(entry("file_read_back", size and size["status"] == OK and size["size"] == len(data) and back == data and tail and tail["length"] == 100 and tail["crc_ok"],
                     f"size {size and size['size']}, read back equal {back == data}, a read past the end gives the {tail and tail['length']} bytes there are"))
    # a send that stops after two blocks (src/usb-update.mjs writeChecked, usbfile.py put): the first block made the file anew, so the
    # card holds those two only, short of a VSB, which update-guard refuses; the host then writes 0x100 zero bytes, which no update takes
    for at in (0, spec.MAX_BLOCK):
        lk.file_write(at, data[at:at + spec.MAX_BLOCK])
    cut = on_card(dev)
    lk.file_write(0, bytes(0x100))
    out.append(entry("file_abort_then_void", cut == data[:2 * spec.MAX_BLOCK] and on_card(dev) == bytes(0x100) and not dev.m.asserts,
                     f"stopped after two blocks: {len(cut or b'')} bytes on the card (a VSB has {spec.FILE_LIMIT}); made void: {on_card(dev) == bytes(0x100)}"))
    short = bytes(range(256)) * 20
    lk.file_write(0, short)
    out.append(entry("file_offset_zero_makes_it_anew", on_card(dev) == short, f"a first block at offset 0 makes the file anew: {len(on_card(dev) or b'')} bytes on the card, written {len(short)}"))
    other = f"KORG/{folder}/System/ORIGINAL.BIN"
    keep = bytes(rng.getrandbits(8) for _ in range(9000))
    ob, od = lk.file_write(spec.FILE_OTHER | 0, keep)
    oread = lk.file_read(spec.FILE_OTHER | 0, len(keep))
    out.append(entry("file_original_beside", ob and ob["status"] == OK and od and od["status"] == OK and on_card(dev, other) == keep and on_card(dev) == short
                     and oread and oread["data"] == keep and oread["size"] == len(keep),
                     f"bit 31 of the offset: ORIGINAL.BIN beside it written and read back ({on_card(dev, other) == keep}), SYSTEM.VSB untouched ({on_card(dev) == short})"))
    far, _ = lk.file_write(spec.FILE_LIMIT - 0x100, bytes(0x200))
    empty, _ = lk.file_write(0, b"")
    big = lk.file_read(0, spec.MAX_BLOCK + 1)
    out.append(entry("file_limits", far and far["status"] == RANGE and empty and empty["status"] == RANGE and big and big["status"] == RANGE and on_card(dev) == short,
                     f"past the size of a VSB {far and far['status']}, no bytes {empty and empty['status']}, a read over the largest block {big and big['status']}; the file unchanged"))
    blob = bytes(rng.getrandbits(8) for _ in range(5000))
    pb, pd = lk.plugin_write("Short-Delay_2", blob)
    plugin = "KORG/blechtribe/Plugin/Short-Delay_2.blech"
    bad = [lk.plugin_write(n, b"x")[0] for n in (b"../../x", b"a/b", b"", b"a\0b", b"a.b", "ä".encode("latin1"))]
    out.append(entry("file_plugin", pb and pb["status"] == OK and pd and pd["status"] == OK and pd["crc"] == zlib.crc32(blob) and on_card(dev, plugin) == blob
                     and all(r and r["status"] == RANGE for r in bad) and on_card(dev) == short and not dev.m.asserts,
                     f"PLUGIN BEGIN writes {plugin} ({on_card(dev, plugin) == blob}), read back with its CRC; a name with a slash, dots, nothing, a zero inside, "
                     f"a dot or a letter beyond ASCII is refused: {[r and r['status'] for r in bad]}"))
    bare, lk4 = device({f"KORG/{folder}/System/keep.txt": b"x"})
    made = "KORG/blechtribe/Plugin/Made-Folder.blech"
    nb, nd = lk4.plugin_write("Made-Folder", blob[:300])
    out.append(entry("file_plugin_makes_folders", nb and nb["status"] == OK and nd and nd["status"] == OK and on_card(bare, made) == blob[:300] and not bare.m.asserts,
                     f"a card without KORG/blechtribe (the blue's has only KORG/electribe): PLUGIN BEGIN makes the folders and writes {made} ({on_card(bare, made) == blob[:300]})"))
    nocard, lk2 = device(card=False)
    r = lk2.file_read(0, 0)
    out.append(entry("file_no_card", r and r["status"] == spec.STATUS_FILE and 0 < r["crc"] < spec.FR_CARD_NEVER and not nocard.m.asserts,
                     f"without a card: status {r and r['status']}, FatFs code {r and r['crc']:#x}"))
    # a card put in after a start without one is read and written like any card
    late = SDCard(MemoryMedium(bytearray(fat32.format_image(64 * 1024 * 1024))))
    nocard.m.insert_card(late)
    nocard.run(1.5)
    b2, d2 = lk2.file_write(0, b"x" * 64)
    r = lk2.file_read(0, 0)
    out.append(entry("file_card_after_start_without_one", d2 and d2["status"] == OK and r and r["status"] == OK
                     and sum(late.commands.values()) > 0 and not nocard.m.asserts,
                     f"DATA status {d2 and d2['status']}, FILE READ status {r and r['status']}, commands sent to the card {sum(late.commands.values())}"))
    held, lk3 = device(held=KILL)
    r = lk3.file_read(0, 0)
    out.append(entry("file_kill_switch_silent", r is None, "with EXIT held at power-on FILE READ gets no answer"))
    return out


def boot_file_cases(payload, flash):
    """The firmware files of the boot menu: PLUGIN BEGIN with bit 31 of the offset writes KORG/blechtribe/System/<name>.VSB in blocks read
    back from the card, refuses the name SYSTEM in any case and a write past the size of a VSB, deletes the file with length 0; FOLDER
    LIST answers the folder's entries one by one. SYSTEM.VSB and ORIGINAL.BIN are compared byte for byte after every step."""
    folder = cardstore.card_folder(bytes(payload))
    vsb, orig = f"KORG/{folder}/System/SYSTEM.VSB", f"KORG/{folder}/System/ORIGINAL.BIN"
    boot_dir = "KORG/blechtribe/System"
    out = []

    def device(files=None, held=0):
        dev = Dev(payload, flash, held)
        img = fat32.format_image(64 * 1024 * 1024)
        vol = fat32.Volume(img)
        for name, data in (files or {}).items():
            vol.write(name, data)
        vol.close()
        dev.m.insert_card(SDCard(MemoryMedium(bytearray(img))))
        dev.run(1.0)
        lk = Link(dev)
        lk.find_channel()
        return dev, lk

    def on_card(dev, name):
        try:
            return fat32.Volume(dev.m.mmc.card.medium.data).read(name)
        except Exception:
            return None

    def listing(lk):
        rows = []
        for i in range(40):
            r = lk.folder_list(i)
            if not r or r["status"] != OK:
                return rows, r
            rows.append(r)
        return rows, None

    rng = random.Random(20261205)
    system, original = bytes(rng.getrandbits(8) for _ in range(3000)), bytes(rng.getrandbits(8) for _ in range(2000))
    dev, lk = device({vsb: system, orig: original})
    untouched = lambda: on_card(dev, vsb) == system and on_card(dev, orig) == original
    info = lk.info()
    out.append(entry("boot_files_flag", info and info["flags"] & spec.FLAG_BOOT_FILES, f"INFO flags {info and hex(info['flags'])}"))
    data = bytes(rng.getrandbits(8) for _ in range(70000))
    results = [lk.plugin_write("Test-A", data[at:at + spec.MAX_BLOCK], offset=spec.FILE_OTHER | at) for at in range(0, len(data), spec.MAX_BLOCK)]
    ok = all(b and b["status"] == OK and d and d["status"] == OK and d["crc"] == zlib.crc32(data[i * spec.MAX_BLOCK:(i + 1) * spec.MAX_BLOCK]) for i, (b, d) in enumerate(results))
    out.append(entry("boot_file_write", ok and on_card(dev, f"{boot_dir}/Test-A.VSB") == data and untouched() and not dev.m.asserts,
                     f"{len(data)} bytes in {len(results)} blocks, each read back with its CRC: {ok}; {boot_dir}/Test-A.VSB equal: "
                     f"{on_card(dev, f'{boot_dir}/Test-A.VSB') == data}; SYSTEM.VSB and ORIGINAL.BIN untouched: {untouched()}"))
    refused = [lk.plugin_write(n, b"x" * 16, offset=spec.FILE_OTHER)[0] for n in ("SYSTEM", "system", "SyStEm")]
    gone = [lk.boot_delete(n) for n in ("SYSTEM", "system")]
    sb, sd = lk.plugin_write("SYSTEM2", b"y" * 16, offset=spec.FILE_OTHER)
    out.append(entry("boot_file_not_system", all(r and r["status"] == RANGE for r in refused + gone) and untouched()
                     and sb and sb["status"] == OK and sd and sd["status"] == OK and on_card(dev, f"{boot_dir}/SYSTEM2.VSB") == b"y" * 16,
                     f"the name SYSTEM in any case is refused for a write {[r and r['status'] for r in refused]} and a delete {[r and r['status'] for r in gone]}, "
                     f"SYSTEM.VSB untouched {untouched()}; SYSTEM2 is another file: {sb and sb['status']}"))
    bad = [lk.plugin_write(n, b"x", offset=spec.FILE_OTHER)[0] for n in (b"../x", b"a.b", b"", b"a/b")]
    out.append(entry("boot_file_names", all(r and r["status"] == RANGE for r in bad) and untouched(),
                     f"a name with a slash, a dot or nothing is refused: {[r and r['status'] for r in bad]}"))
    lb, ld = lk.plugin_write("Test-A", bytes(0x100), offset=spec.FILE_OTHER | (spec.FILE_LIMIT - 0x100))
    far, _ = lk.plugin_write("Test-A", bytes(0x100), offset=spec.FILE_OTHER | (spec.FILE_LIMIT - 0x80))
    wrap, _ = lk.plugin_write("Test-A", bytes(0x100), offset=0xFFFFFFF0)
    size = len(on_card(dev, f"{boot_dir}/Test-A.VSB") or b"")
    out.append(entry("boot_file_limit", lb and lb["status"] == OK and ld and ld["status"] == OK and far and far["status"] == RANGE and wrap and wrap["status"] == RANGE
                     and size == spec.FILE_LIMIT and untouched(),
                     f"a block that ends at the size of a VSB {lb and lb['status']}, one past it {far and far['status']}, one that wraps {wrap and wrap['status']}; file now {size:#x} bytes"))
    rows, end = listing(lk)
    names = {r["name"].upper(): r for r in rows}
    out.append(entry("boot_folder_list", end and end["status"] == RANGE and end["length"] == spec.LIST_SIZE
                     and names.get("TEST-A.VSB", {}).get("size") == spec.FILE_LIMIT and names.get("SYSTEM.VSB", {}).get("size") == len(system)
                     and names.get("ORIGINAL.BIN", {}).get("size") == len(original) and names.get("SYSTEM2.VSB", {}).get("size") == 16,
                     f"FOLDER LIST: {[(r['name'], r['size'], r['attr']) for r in rows]}, then status {end and end['status']}"))
    far_list = lk.folder_list(0x10000)
    out.append(entry("boot_folder_list_range", far_list and far_list["status"] == RANGE, f"index 0x10000: status {far_list and far_list['status']}"))
    d1, d2 = lk.boot_delete("Test-A"), lk.boot_delete("Test-A")
    rows, _ = listing(lk)
    out.append(entry("boot_file_delete", d1 and d1["status"] == OK and on_card(dev, f"{boot_dir}/Test-A.VSB") is None and d2 and d2["status"] == spec.STATUS_FILE
                     and "TEST-A.VSB" not in {r["name"].upper() for r in rows} and untouched() and not dev.m.asserts,
                     f"length 0 deletes the file ({d1 and d1['status']}), a second time the card says no ({d2 and d2['status']}); SYSTEM.VSB untouched {untouched()}"))
    bare, lk2 = device({"KORG/blechtribe/Plugin/keep.txt": b"x"})
    before, _ = listing(lk2)
    mb, md = lk2.plugin_write("New", data[:300], offset=spec.FILE_OTHER)
    after, _ = listing(lk2)
    out.append(entry("boot_file_fresh_card", not any(r["name"].upper().endswith(".VSB") for r in before) and mb and mb["status"] == OK and md and md["status"] == OK
                     and on_card(bare, f"{boot_dir}/New.VSB") == data[:300] and [r["name"] for r in after if r["name"].upper().endswith(".VSB")] == ["New.VSB"] and not bare.m.asserts,
                     f"a card without firmware files: FOLDER LIST {[r['name'] for r in before]} (the start makes the folder), then New.VSB written and listed: {[r['name'] for r in after]}"))
    held, lk3 = device(held=KILL)
    out.append(entry("boot_files_kill_switch_silent", lk3.folder_list(0, wait=5.0) is None, "with EXIT held at power-on FOLDER LIST gets no answer"))
    return out


def usb_file_cases(payload, flash):
    """tools/device/usbfile.py over USB (musb.py, usb_link.py), as on a computer: the host enumerates the device at High Speed,
    then `sizes`, `get` and `put` of a whole SYSTEM.VSB go through the firmware's own USB driver as USB-MIDI packets of up to 512
    bytes. The file on the card image is compared byte for byte, and no assertion may fire."""
    folder = cardstore.card_folder(bytes(payload))
    path = f"KORG/{folder}/System/SYSTEM.VSB"
    rng = random.Random(20261218)
    old = bytes(rng.getrandbits(8) for _ in range(usbfile.VSB_SIZE))
    new = bytes(rng.getrandbits(8) for _ in range(usbfile.VSB_SIZE))
    img = fat32.format_image(64 * 1024 * 1024)
    vol = fat32.Volume(img)
    vol.write(path, old)
    vol.close()
    dev = Dev(payload, flash)
    dev.m.insert_card(SDCard(MemoryMedium(bytearray(img))))
    dev.run(1.0)
    out = []
    line = Line(dev, "usb")
    usb = dev.m.usb
    descs, at = [], 0
    while usb.config_desc and at < len(usb.config_desc):
        descs.append(usb.config_desc[at:at + usb.config_desc[at]])
        at += usb.config_desc[at] or len(usb.config_desc)
    eps = [d for d in descs if d[1:2] == b"\x05"]              # endpoints (9 bytes in the audio class)
    out.append(entry("usb_enumerated", usb.phase == "configured" and usb.hs and usb.device_desc[8:10] == b"\x44\x09"
                     and sorted(e[2] for e in eps) == [0x01, 0x81] and all(e[3] == 2 and e[4:6] == b"\x00\x02" for e in eps),
                     f"the host configured the device at {'High' if usb.hs else 'Full'} Speed, Korg's VID 0944 with PID {usb.device_desc and usb.device_desc[10:12][::-1].hex()}, "
                     f"endpoints {[e.hex() for e in eps]} (bulk 0x01 and 0x81, 512 bytes)"))
    t0 = dev.m.time_ns
    link = usbfile.Link(line.ask, line.pipe())
    sizes = (usbfile.size(link, 0), usbfile.size(link, usbfile.ORIGINAL))
    out.append(entry("usb_sizes", sizes == (len(old), 0) and link.pipeline and not dev.m.asserts,
                     f"usbfile.py sizes: SYSTEM.VSB {sizes[0]}, ORIGINAL.BIN {sizes[1]} bytes; pipeline {link.pipeline}"))
    t1 = dev.m.time_ns
    got = usbfile.read(link, 0, sizes[0])
    t2 = dev.m.time_ns
    out.append(entry("usb_get", got == old and not dev.m.asserts,
                     f"usbfile.py get: {len(got)} bytes equal to the card's {got == old}, {(t2 - t1) / 1e9:.1f} s of device time"))
    failed = None
    try:
        with contextlib.redirect_stdout(sys.stderr):      # its progress lines, not into the JSON on stdout
            usbfile.put(link, 0, new)
    except SystemExit as e:
        failed = str(e)
    t3 = dev.m.time_ns
    try:
        card = fat32.Volume(dev.m.mmc.card.medium.data).read(path)
    except Exception:
        card = None
    out.append(entry("usb_put", failed is None and card == new and not dev.m.asserts,
                     f"usbfile.py put: {failed or 'written and read back by SHA-256'}, the card holds the new file {card == new}, "
                     f"{(t3 - t2) / 1e9:.1f} s of device time, {usb.packets_out} packets out and {usb.packets_in} in since the start, "
                     f"assertions {dev.m.asserts}, {(t3 - t0) / 1e9:.1f} s in all"))
    return out


class HostAtTheRead:
    """The host of musb.py with one packet put at the worst moment: it holds back its next transaction of `kind` ("in1": it fetches the
    device's packet, "out1": it sends one) and does it right after the interrupt handler read `seen` from INTMASKEDR, before the handler
    clears INTSRCR. On a device any packet can end there, the window is the fifteen instructions between the two accesses."""

    def __init__(self, usb, seen, kind):
        self.usb, self.seen, self.kind, self.hit = usb, seen, kind, False
        self.read, self.pick = usb.read, usb._pick
        usb.read, usb._pick = self._read, self._hold

    def _hold(self):
        usb, sending = self.usb, self.kind == "out1"
        if self.hit:
            return self.pick()
        held = usb.out if sending else usb.txcsr[1]
        if sending:
            usb.out = bytearray()
        else:
            usb.txcsr[1] &= ~musb.TXPKTRDY
        try:
            return self.pick()
        finally:
            if sending:
                usb.out = held
            else:
                usb.txcsr[1] = held

    def _read(self, off, size, now):
        value, usb = self.read(off, size, now), self.usb
        ready = usb.out and not usb.rxcsr[1] & musb.RXPKTRDY and usb.msk & musb.SRC_RX1 if self.kind == "out1" else usb.txcsr[1] & musb.TXPKTRDY
        if off == musb.INTMASKEDR and value == self.seen and ready and usb.flight is None and not self.hit:
            self.hit = True
            usb._complete(self.kind, now)
            usb.kick(now)
        return value


def usb_interrupt_cases(payload, flash):
    """A USB packet that ends between the interrupt handler's read of the pending interrupts and its clear (tools/patch/usb_interrupts.py).
    Korg's handler clears that interrupt unseen and the link is dead: after a lost "sent" the device answers nothing any more, after a lost
    "received" it hears nothing any more. The BLECH firmware has to answer both requests and the next one."""
    out = []
    for name, seen, kind, what in (("usb_sent_at_receive", musb.SRC_RX1, "in1", "the host fetches the first answer while the handler starts for the second request"),
                                   ("usb_received_at_sent", musb.SRC_TX1, "out1", "the second request arrives while the handler starts for the sent first answer")):
        dev = Dev(payload, flash)
        dev.run(1.0)
        line = Line(dev, "usb")
        link = usbfile.Link(line.ask, line.pipe())
        dev.run(0.2)
        line.queue.clear()
        request, usb, end = link.frame(spec.FUNC_INFO, b""), dev.m.usb, dev.m.time_ns + 1e9
        host = HostAtTheRead(usb, seen, kind) if kind == "in1" else None
        line.send(request)
        while (not usb.txcsr[1] & musb.TXPKTRDY if host else usb.out) and dev.m.time_ns < end:   # the answer lies ready, or the request is out
            dev.run(0.0001)
        host = host or HostAtTheRead(usb, seen, kind)
        line.send(request)
        both = [link.reply(2.0, spec.REPLY_INFO) is not None for _ in range(2)]
        line.send(request)
        after = link.reply(2.0, spec.REPLY_INFO) is not None
        out.append(entry(name, host.hit and all(both) and after and not dev.m.asserts,
                         f"{what} (hit {host.hit}): both requests answered {both}, the next one {after}, assertions {dev.m.asserts}"))
    return out


def media_file_cases(payload, flash):
    """Start images and loading animations over USB: PLUGIN BEGIN with bit 30 of the offset writes KORG/blechtribe/Media/<name>.bmp (bit 29
    as well: .blla) in blocks read back from the card, makes the folder on a card without it, refuses a write past MEDIA_LIMIT, bit 31 as
    well and a name with a dot or a slash, deletes the file with length 0 (on the blue, whose FatFs has no f_unlink, it is left empty);
    FOLDER LIST with folder 1 lists Media. Every file of the card outside Media (SYSTEM.VSB, ORIGINAL.BIN, e2sSample.all among them) is
    compared byte for byte after every step."""
    synth = synthaddr.is_synth(payload)
    folder = cardstore.card_folder(bytes(payload))
    media = "KORG/blechtribe/Media"
    BMP, BLLA = spec.FILE_MEDIA, spec.FILE_MEDIA | spec.FILE_BLLA
    out = []
    rng = random.Random(20261210)
    blob = lambda n: bytes(rng.getrandbits(8) for _ in range(n))
    kept = {f"KORG/{folder}/System/SYSTEM.VSB": blob(3000), f"KORG/{folder}/System/ORIGINAL.BIN": blob(2000),
            f"KORG/{folder}/Sample/e2sSample.all": blob(5000), "KORG/blechtribe/Plugin/keep.txt": blob(100)}
    tag = "synth_" if synth else ""

    def device(files):
        dev = Dev(payload, flash, 0)
        img = fat32.format_image(64 * 1024 * 1024)
        vol = fat32.Volume(img)
        for name, data in files.items():
            vol.write(name, data)
        vol.close()
        dev.m.insert_card(SDCard(MemoryMedium(bytearray(img))))
        dev.run(1.0)
        lk = Link(dev)
        lk.find_channel()
        return dev, lk

    def files(dev):
        """{path: bytes} of every file on the card, the folders left out."""
        vol = fat32.Volume(dev.m.mmc.card.medium.data)
        return {p.lstrip("/"): vol.read(p) for p, e in vol.walk("/") if not e.is_dir}

    def outside(dev):
        return {p: d for p, d in files(dev).items() if not p.upper().startswith(media.upper() + "/")}

    def listing(lk):
        rows = []
        for i in range(40):
            r = lk.folder_list(i, folder=spec.LIST_MEDIA)
            if not r or r["status"] != OK:
                return rows, r
            rows.append(r)
        return rows, None

    def written(begin, done, data):
        return bool(begin and begin["status"] == OK and done and done["status"] == OK and done["crc"] == zlib.crc32(data))

    dev, lk = device(kept)
    before = outside(dev)
    same = lambda: outside(dev) == before
    info = lk.info()
    out.append(entry(f"{tag}media_files_flag", info and info["flags"] & spec.FLAG_MEDIA_FILES, f"INFO flags {info and hex(info['flags'])}"))
    empty, _ = listing(lk)
    splash = blob(1086)
    sb, sd = lk.plugin_write("splash", splash, offset=BMP)
    on = files(dev)
    out.append(entry(f"{tag}media_fresh_card", not empty and written(sb, sd, splash) and on.get(f"{media}/splash.bmp") == splash and same() and not dev.m.asserts,
                     f"a card without a Media folder (FOLDER LIST {[r['name'] for r in empty]}): splash.bmp, {len(splash)} bytes, read back with its CRC "
                     f"{written(sb, sd, splash)}, the folder made and the file equal {on.get(f'{media}/splash.bmp') == splash}; nothing else changed {same()}"))
    anim = blob(spec.MEDIA_LIMIT)
    half = spec.MEDIA_LIMIT // 2
    parts = [lk.plugin_write("loading", anim[at:at + half], offset=BLLA | at) for at in (0, half)]
    on = files(dev)
    out.append(entry(f"{tag}media_write_blla", all(written(b, d, anim[i * half:(i + 1) * half]) for i, (b, d) in enumerate(parts))
                     and on.get(f"{media}/loading.blla") == anim and same() and not dev.m.asserts,
                     f"loading.blla, {len(anim)} bytes (MEDIA_LIMIT) in two blocks, each read back with its CRC; equal on the card: "
                     f"{on.get(f'{media}/loading.blla') == anim}; nothing else changed {same()}"))
    again = blob(700)
    rb, rd = lk.plugin_write("splash", again, offset=BMP)
    out.append(entry(f"{tag}media_replace", written(rb, rd, again) and files(dev).get(f"{media}/splash.bmp") == again,
                     f"a block at offset 0 makes splash.bmp anew: {len(files(dev).get(f'{media}/splash.bmp') or b'')} bytes, equal {files(dev).get(f'{media}/splash.bmp') == again}"))
    far, _ = lk.plugin_write("loading", bytes(0x10), offset=BLLA | (spec.MEDIA_LIMIT - 8))
    big, _ = lk.plugin_write("big", bytes(spec.MEDIA_LIMIT + 1), offset=BMP)
    wrap, _ = lk.plugin_write("loading", bytes(0x10), offset=BLLA | 0x1FFFFFF8)
    out.append(entry(f"{tag}media_limit", all(r and r["status"] == RANGE for r in (far, big, wrap)) and files(dev).get(f"{media}/loading.blla") == anim
                     and f"{media}/big.bmp" not in files(dev) and same(),
                     f"past MEDIA_LIMIT {far and far['status']}, a file larger than it {big and big['status']}, an offset far out {wrap and wrap['status']}; "
                     f"loading.blla unchanged {files(dev).get(f'{media}/loading.blla') == anim}"))
    bad = [lk.plugin_write(n, b"x", offset=BMP)[0] for n in (b"../System/SYSTEM", b"a.b", b"", b"a/b", b"x y")]
    both = [lk.plugin_write(n, b"x" * 16, offset=o)[0] for n, o in (("SYSTEM", BMP | spec.FILE_OTHER), ("ORIGINAL", BLLA | spec.FILE_OTHER), ("x", BMP | spec.FILE_OTHER))]
    gone = [lk.media_delete(n, offset=o) for n, o in (("SYSTEM", BMP | spec.FILE_OTHER), ("splash", BMP | spec.FILE_OTHER))]
    sys_b, sys_d = lk.plugin_write("SYSTEM", b"z" * 32, offset=BMP)
    on = files(dev)
    out.append(entry(f"{tag}media_not_other_files", all(r and r["status"] == RANGE for r in bad + both + gone) and written(sys_b, sys_d, b"z" * 32)
                     and on.get(f"{media}/SYSTEM.bmp") == b"z" * 32 and on.get(f"{media}/splash.bmp") == again and same() and not dev.m.asserts,
                     f"a name with a dot, a slash, a space or nothing {[r and r['status'] for r in bad]}, bit 31 as well for a write {[r and r['status'] for r in both]} "
                     f"and a delete {[r and r['status'] for r in gone]} are refused; the name SYSTEM is only Media/SYSTEM.bmp; every file outside Media equal: {same()}"))
    rows, end = listing(lk)
    names = {r["name"].upper(): r for r in rows}
    system = [lk.folder_list(i) for i in range(6)]
    system = [r["name"].upper() for r in system if r and r["status"] == OK]
    out.append(entry(f"{tag}media_folder_list", end and end["status"] == RANGE and names.get("SPLASH.BMP", {}).get("size") == len(again)
                     and names.get("LOADING.BLLA", {}).get("size") == len(anim) and names.get("SYSTEM.BMP", {}).get("size") == 32
                     and "SYSTEM.VSB" in system and "SPLASH.BMP" not in system,
                     f"FOLDER LIST of Media: {[(r['name'], r['size']) for r in rows]}, then status {end and end['status']}; folder 0 still lists System: {system}"))
    d1, d2 = lk.media_delete("loading", offset=BLLA), lk.media_delete("SYSTEM", offset=BMP)
    on = files(dev)
    if synth:
        deleted = on.get(f"{media}/loading.blla") == b"" and on.get(f"{media}/SYSTEM.bmp") == b""
        how = "left empty (the blue's FatFs has no f_unlink)"
    else:
        d3 = lk.media_delete("loading", offset=BLLA)
        deleted = f"{media}/loading.blla" not in on and f"{media}/SYSTEM.bmp" not in on and d3 and d3["status"] == spec.STATUS_FILE
        how = f"gone, a second delete the card says no ({d3 and d3['status']})"
    out.append(entry(f"{tag}media_delete", d1 and d1["status"] == OK and d2 and d2["status"] == OK and deleted and on.get(f"{media}/splash.bmp") == again
                     and same() and not dev.m.asserts,
                     f"length 0 deletes loading.blla ({d1 and d1['status']}) and SYSTEM.bmp ({d2 and d2['status']}): {how}; splash.bmp stays, every file outside Media equal: {same()}"))
    return out


def sample_cases(payload, flash, held_only=False):
    """The sample file Sample/e2sSample.all and its temp file beside it (bit 30 of a FILE offset, bit 31 for the temp file): read, written
    in place without cutting the file, FILE COPY between the two, FILE CRC, FILE DELETE, and the whole way the editor takes to compact the
    file: the temp file complete and checked, the old file deleted, the temp file copied back, deleted. The card image is read back with the
    FAT reader after every step. Nothing else of the card may change: SYSTEM.VSB stays."""
    folder = cardstore.card_folder(bytes(payload))
    sample = f"KORG/{folder}/Sample/e2sSample.all"
    temp = f"KORG/{folder}/Sample/e2sSample.tmp"
    vsb = f"KORG/{folder}/System/SYSTEM.VSB"
    ALL, TMP = spec.FILE_SAMPLE, spec.FILE_SAMPLE | spec.FILE_OTHER
    out = []

    def device(files=None, card=True, held=0):
        dev = Dev(payload, flash, held)
        if card:
            img = fat32.format_image(64 * 1024 * 1024)
            vol = fat32.Volume(img)
            for name, data in (files or {}).items():
                vol.write(name, data)
            vol.close()
            dev.m.insert_card(SDCard(MemoryMedium(bytearray(img))))
        dev.run(1.0)
        lk = Link(dev)
        lk.find_channel()
        return dev, lk

    def on_card(dev, name):
        try:
            return fat32.Volume(dev.m.mmc.card.medium.data).read(name)
        except Exception:
            return None

    rng = random.Random(20261026)
    blob = lambda n: bytes(rng.getrandbits(8) for _ in range(n))
    old = blob(40000)
    system = blob(3000)
    if held_only:
        held, lk3 = device({sample: old}, held=KILL)
        # Without EXIT held each of the four answers after 0.05 s of model time; 10 s is ample for "no answer".
        answers = [lk3.file_read(ALL | 0, 0, wait=10.0), lk3.file_copy(ALL | 0, TMP | 0, 10, wait=10.0), lk3.file_delete(ALL, wait=10.0),
                   lk3.file_crc(ALL | 0, 10, wait=10.0)]
        out.append(entry("sample_kill_switch_silent", all(a is None for a in answers) and on_card(held, sample) == old,
                         "with EXIT held at power-on READ, COPY, DELETE and CRC get no answer and the file is still there"))
        return out
    dev, lk = device({sample: old, vsb: system, f"KORG/{folder}/Sample/keep.txt": b"x"})
    size = lk.file_read(ALL | 0, 0)
    head = lk.file_read(ALL | 100, 500)
    out.append(entry("sample_read", size and size["status"] == OK and size["size"] == len(old) and head and head["data"] == old[100:600] and head["crc_ok"],
                     f"the sample file {sample} is read through bit 30: size {size and size['size']}, 500 bytes from offset 100 equal: {bool(head) and head['data'] == old[100:600]}"))
    big = lk.file_read(ALL | (spec.SAMPLE_LIMIT - 10), 100)
    ok_far = lk.file_read(ALL | 0x0FFF0000, 100)
    out.append(entry("sample_read_limits", big and big["status"] == RANGE and ok_far and ok_far["status"] == OK and ok_far["length"] == 0,
                     f"past the limit of a sample file {big and big['status']}; a read inside the limit but past the end of the file gives {ok_far and ok_far['length']} bytes"))
    # in place: the header block at offset 0 does not cut the file
    header = blob(4096)
    b, d = lk.file_write(ALL | 0, header)
    new = header + old[4096:]
    out.append(entry("sample_header_in_place", b and b["status"] == OK and d and d["status"] == OK and d["crc"] == zlib.crc32(header) and on_card(dev, sample) == new,
                     f"a block at offset 0 rewrites the header and the rest of the file stays: {on_card(dev, sample) == new}, {len(on_card(dev, sample) or b'')} bytes on the card"))
    tail = blob(5000)
    b, d = lk.file_write(ALL | len(new), tail)
    new += tail
    out.append(entry("sample_append", b and b["status"] == OK and d and d["status"] == OK and on_card(dev, sample) == new,
                     f"a block at the end appends: {len(on_card(dev, sample) or b'')} bytes on the card, expected {len(new)}"))
    # the temp file: offset 0 makes it anew
    b, d = lk.file_write(TMP | 0, header)
    stale = on_card(dev, temp)
    b2, d2 = lk.file_write(TMP | 0, header[:1000])
    out.append(entry("sample_temp_anew", b and d and stale == header and b2 and d2 and on_card(dev, temp) == header[:1000] and on_card(dev, sample) == new,
                     f"the temp file is made at offset 0 and made anew by the next block at 0 ({len(on_card(dev, temp) or b'')} bytes); the sample file stays"))
    # copy, with the CRC of what was copied
    lk.file_write(TMP | 0, header)
    r1 = lk.file_copy(ALL | 4096, TMP | 4096, 12345)
    r2 = lk.file_copy(ALL | 20000, TMP | 4096 + 12345, 9000)
    want = header + new[4096:4096 + 12345] + new[20000:29000]
    out.append(entry("sample_copy", r1 and r2 and r1["status"] == OK and r2["status"] == OK and r1["copied"] == 12345 and r2["copied"] == 9000
                     and r1["crc"] == zlib.crc32(new[4096:4096 + 12345]) and r2["crc"] == zlib.crc32(new[20000:29000]) and on_card(dev, temp) == want and on_card(dev, sample) == new,
                     f"two pieces copied to the temp file, each with the CRC of its bytes ({r1 and r1['status']}, {r2 and r2['status']}); the temp file equals the pieces: {on_card(dev, temp) == want}"))
    c1 = lk.file_crc(TMP | 0, len(want))
    c2 = lk.file_crc(TMP | 4096, 12345)
    out.append(entry("sample_crc", c1 and c2 and c1["status"] == OK and c1["length"] == len(want) and c1["crc"] == zlib.crc32(want) and c2["crc"] == zlib.crc32(new[4096:4096 + 12345]),
                     f"FILE CRC reads the card and answers the CRC-32 of {c1 and c1['length']} bytes without sending them: {bool(c1) and c1['crc'] == zlib.crc32(want)}"))
    if MODEL == 0x23:
        # the blue Electribe 2's image has no f_unlink: DELETE leaves the file empty, and the swap runs the same way on top of that
        info = lk.info()
        d1 = lk.file_delete(ALL)
        emptied = on_card(dev, sample)
        back = lk.file_copy(TMP | 0, ALL | 0, len(want))
        done = lk.file_delete(TMP)
        again = lk.file_delete(TMP)
        out.append(entry("sample_synth_swap", info and info["flags"] & 0x80 and d1 and d1["status"] == OK and emptied == b"" and back and back["status"] == OK
                         and back["crc"] == zlib.crc32(want) and done and done["status"] == OK and again and again["status"] == OK
                         and on_card(dev, sample) == want and on_card(dev, temp) == b"" and not dev.m.asserts,
                         f"the synth's FatFs has no unlink: INFO flags {info and hex(info['flags'])} carry bit 7, DELETE empties the sample file ({d1 and d1['status']}, "
                         f"{None if emptied is None else len(emptied)} bytes), the temp file is copied back ({back and back['status']}) and emptied ({done and done['status']}, "
                         f"once more {again and again['status']}): the sample file equals the compacted one ({on_card(dev, sample) == want}), an empty temp file stays"))
        return out
    # the way back: delete the old, copy the temp file back, delete the temp file
    d1 = lk.file_delete(ALL)
    gone = on_card(dev, sample) is None
    back = lk.file_copy(TMP | 0, ALL | 0, len(want))
    done = lk.file_delete(TMP)
    out.append(entry("sample_swap", d1 and d1["status"] == OK and gone and back and back["status"] == OK and back["crc"] == zlib.crc32(want) and done and done["status"] == OK
                     and on_card(dev, sample) == want and on_card(dev, temp) is None and on_card(dev, vsb) == system and not dev.m.asserts,
                     f"delete the old file ({d1 and d1['status']}, gone {gone}), copy the temp file back ({back and back['status']}), delete it ({done and done['status']}): the sample file equals the compacted one "
                     f"({on_card(dev, sample) == want}), the temp file is gone, SYSTEM.VSB is untouched ({on_card(dev, vsb) == system}), no assertion in the firmware"))
    # refusals
    other = lk.file_delete(0)
    plain = lk.file_delete(spec.FILE_OTHER | 0)
    same = lk.file_copy(ALL | 0, ALL | 100, 10)
    from_vsb = lk.file_copy(0, TMP | 0, 10)
    to_vsb = lk.file_copy(ALL | 0, 0, 10)
    nothing = lk.file_copy(ALL | 0, TMP | 0, 0)
    toolong = lk.file_copy(ALL | 0, TMP | 0, spec.COPY_MAX + 1)
    beyond = lk.file_copy(ALL | 0, TMP | (spec.SAMPLE_LIMIT - 5), 10)
    short = lk.file_copy(ALL | len(want) - 100, TMP | 0, 500)
    missing = lk.file_delete(TMP)
    crc_bad = [lk.file_crc(0, 10), lk.file_crc(ALL | 0, 0), lk.file_crc(ALL | 0, spec.COPY_MAX + 1), lk.file_crc(ALL | len(want) - 10, 100)]
    statuses = [r and r["status"] for r in (other, plain, same, from_vsb, to_vsb, nothing, toolong, beyond, short, missing)] + [r and r["status"] for r in crc_bad]
    wanted = [REFUSED, REFUSED, REFUSED, REFUSED, REFUSED, RANGE, RANGE, RANGE, RANGE, spec.STATUS_FILE, REFUSED, RANGE, RANGE, RANGE]
    out.append(entry("sample_refusals", statuses == wanted and on_card(dev, vsb) == system and on_card(dev, sample) == want and on_card(dev, temp) is None,
                     f"DELETE of SYSTEM.VSB or ORIGINAL.BIN, COPY inside one file or from or to a file that is no sample file, no bytes, over COPY_MAX, past the limit, a source that ends early, "
                     f"DELETE of a missing file, and the bad CRC ranges: {statuses}, wanted {wanted}; SYSTEM.VSB and the sample file are unchanged"))
    # no card, EXIT held
    nocard, lk2 = device(card=False)
    r = lk2.file_read(ALL | 0, 0)
    c = lk2.file_copy(ALL | 0, TMP | 0, 10)
    dl = lk2.file_delete(ALL)
    out.append(entry("sample_no_card", r and c and dl and r["status"] == spec.STATUS_FILE and c["status"] == spec.STATUS_FILE and dl["status"] == spec.STATUS_FILE and not nocard.m.asserts,
                     f"without a card READ, COPY and DELETE say 6: {[x and x['status'] for x in (r, c, dl)]}"))
    return out


def doom_cases(payload, flash, part=None):
    """The Doom files (bit 29 of a FILE offset, bit 31 for doom.wad): SD:/KORG/blechtribe/Doom/doom.bin and doom.wad, the paths the Doom
    loader opens. The real doom.bin of third_party/doom is written in blocks onto a card that has no Doom folder yet, read back over SysEx
    and compared byte for byte on the card image; doom.wad is written past the size limit of a VSB (the whole 28 MB file would take hours
    over the emulated DIN line, so the start of the real file and a block far behind it), read back, made anew by a block at 0. A write
    with bits 31, 30 and 29 is refused, so are offsets past the limit; a read with them is FILE_REC (rec_read_cases), here the list of a
    card without SD:Recordings; SYSTEM.VSB stays. `part` "bin" or "wad" runs one half (check.py runs both)."""
    BIN, WAD = spec.FILE_DOOM, spec.FILE_DOOM | spec.FILE_OTHER
    bin_path, wad_path = "KORG/blechtribe/Doom/doom.bin", "KORG/blechtribe/Doom/doom.wad"
    vsb = "KORG/blechtribe/System/SYSTEM.VSB"
    absent = [n for n in ("doom.bin", "doom.wad") if not (ROOT / "third_party/doom" / n).is_file()]
    if absent:                          # the app's sidecar ships neither file: skipped, counted as passed, as in doom_loader_cases
        return [{"id": f"sysex:doom_{part or 'all'}", "ok": True, "skipped": True,
                 "detail": f"skipped: {' and '.join(absent)} not in this build; the check from a checkout runs it"}]
    program = (ROOT / "third_party/doom/doom.bin").read_bytes()
    wad = (ROOT / "third_party/doom/doom.wad").read_bytes()
    out = []

    def device(files=None, card=True):
        dev = Dev(payload, flash, 0)
        if card:
            img = fat32.format_image(64 * 1024 * 1024)
            vol = fat32.Volume(img)
            for name, data in (files or {}).items():
                vol.write(name, data)
            vol.close()
            dev.m.insert_card(SDCard(MemoryMedium(bytearray(img))))
        dev.run(1.0)
        lk = Link(dev)
        lk.find_channel()
        return dev, lk

    def on_card(dev, name):
        try:
            return fat32.Volume(dev.m.mmc.card.medium.data).read(name)
        except Exception:
            return None

    def write_all(lk, selector, data, at=0):
        """Every block of `data` from `at`; True when each BEGIN and DATA said ok and the CRC read back from the card is the block's."""
        good = True
        for i in range(0, len(data), spec.MAX_BLOCK):
            block = data[i:i + spec.MAX_BLOCK]
            b, d = lk.file_write(selector | (at + i), block)
            good = good and bool(b and b["status"] == OK and d and d["status"] == OK and d["crc"] == zlib.crc32(block))
        return good

    def read_all(lk, selector, n, at=0):
        parts = []
        for i in range(0, n, spec.MAX_BLOCK):
            r = lk.file_read(selector | (at + i), min(spec.MAX_BLOCK, n - i))
            if not (r and r["status"] == OK and r["crc_ok"]):
                return None
            parts.append(r["data"])
        return b"".join(parts)

    system = bytes(range(256)) * 12
    dev, lk = device({vsb: system, "KORG/blechtribe/System/keep.txt": b"x"})
    if part in (None, "bin"):
        info = lk.info()
        out.append(entry("doom_flag", info and info["status"] == OK and info["flags"] & spec.FLAG_DOOM, f"INFO says the Doom files with bit 8: flags {info and hex(info['flags'])}"))
        none = lk.file_read(BIN | 0, 0)
        out.append(entry("doom_missing", none and none["status"] == spec.STATUS_FILE and none["size"] == 0, f"no doom.bin yet: status {none and none['status']}"))
        wrote = write_all(lk, BIN, program)
        card = on_card(dev, bin_path)
        out.append(entry("doom_bin_write", wrote and card == program and not dev.m.asserts,
                         f"the real doom.bin, {len(program)} bytes in {(len(program) + spec.MAX_BLOCK - 1) // spec.MAX_BLOCK} blocks, each read back from the card with its CRC: {wrote}; "
                         f"a card without a Doom folder gets it, the file {bin_path} equals third_party/doom/doom.bin: {card == program}"))
        size = lk.file_read(BIN | 0, 0)
        # the card file is compared whole above; over SysEx the first block and the short last one show the reads and their offsets
        last = (len(program) - 1) // spec.MAX_BLOCK * spec.MAX_BLOCK
        back = read_all(lk, BIN, spec.MAX_BLOCK) == program[:spec.MAX_BLOCK] and read_all(lk, BIN, len(program) - last, last) == program[last:]
        out.append(entry("doom_bin_read_back", size and size["status"] == OK and size["size"] == len(program) and back,
                         f"size {size and size['size']}, first and last block read back over SysEx equal: {back}"))
    if part in (None, "wad"):
        far = 0x300000                  # past FILE_LIMIT, the size of a VSB, that SYSTEM.VSB may not pass
        head, tail = wad[:3 * spec.MAX_BLOCK], wad[far:far + spec.MAX_BLOCK]
        wrote = write_all(lk, WAD, head) and write_all(lk, WAD, tail, far)
        card = on_card(dev, wad_path)
        size = lk.file_read(WAD | 0, 0)
        back_head, back_tail = read_all(lk, WAD, len(head)), read_all(lk, WAD, len(tail), far)
        out.append(entry("doom_wad_write", wrote and card is not None and card[:len(head)] == head and card[far:] == tail and size and size["size"] == far + len(tail)
                         and back_head == head and back_tail == tail and not dev.m.asserts,
                         f"doom.wad (bit 31 with bit 29): the start of the real file and a block at {far:#x}, past the size of a VSB, written ({wrote}) and read back equal "
                         f"({back_head == head}, {back_tail == tail}); {len(card or b'')} bytes on the card"))
        short = wad[:5000]
        b, d = lk.file_write(WAD | 0, short)
        out.append(entry("doom_wad_anew", b and d and d["status"] == OK and on_card(dev, wad_path) == short, f"a block at offset 0 makes doom.wad anew: {len(on_card(dev, wad_path) or b'')} bytes, written {len(short)}"))
    both, _ = lk.file_write(spec.FILE_DOOM | spec.FILE_SAMPLE | spec.FILE_OTHER | 0, b"x" * 10)
    both_read = lk.file_read(spec.FILE_DOOM | spec.FILE_SAMPLE | spec.FILE_OTHER | 0, 0)
    beyond, _ = lk.file_write(BIN | (spec.SAMPLE_LIMIT - 5), b"x" * 10)
    statuses = [r and r["status"] for r in (both, both_read, beyond)]
    out.append(entry("doom_refusals", statuses == [RANGE, spec.STATUS_FILE, RANGE] and on_card(dev, vsb) == system and on_card(dev, "KORG/blechtribe/Sample/e2sSample.all") is None,
                     f"bits 31, 30 and 29 written, read (FILE_REC, no SD:Recordings), past the limit: {statuses}; SYSTEM.VSB unchanged, no sample file made"))
    if part in (None, "bin"):
        nocard, lk2 = device(card=False)
        r = lk2.file_read(BIN | 0, 0)
        w, d = lk2.file_write(BIN | 0, b"x" * 10)
        status = d and d["status"]
        out.append(entry("doom_no_card", r and r["status"] == spec.STATUS_FILE and w and w["status"] == OK and status == spec.STATUS_FILE and not nocard.m.asserts,
                         f"without a card READ says {r and r['status']} and the DATA of a write {status}"))
    return out


def doom_wad_cases(payload, flash):
    """doom_cases, the doom.wad half, a group of its own so that check.py runs the two halves side by side."""
    return doom_cases(payload, flash, "wad")


def doom_bin_cases(payload, flash):
    """doom_cases, the doom.bin half."""
    return doom_cases(payload, flash, "bin")


def case_flash(payload, flash):
    """FLASH READ, on the flash the check was given (blank, or the user's own dump)."""
    dev, lk = boot(payload, flash)
    return flash_cases(dev, lk)


def case_stream(payload, flash):
    """DIN parser fragmentation, malformed requests and recovery with released RAM guarded."""
    dev, lk = boot(payload, flash)
    out = []
    for length in (1, 6, 7, 8, 63, 64, 127, 32768):
        msg = frame(lk.channel, spec.FUNC_READ, struct.pack('<II', SCRATCH, length))
        replies, _ = lk.exchange(msg, fragments=(1, 6, 7, 8, 63, 64, 127), wait=120)
        words = dec(replies[0][7:-1]) if replies else b''
        expected = mem(dev, SCRATCH, length)
        good = len(words) == length + 16 and struct.unpack_from('<4I', words) == (OK, SCRATCH, length, zlib.crc32(expected)) and words[16:] == expected
        out.append(entry(f'fragmented_read_{length}', good, 'DIN request fragmented across header and packing groups; reply and CRC exact'))
    for length in (1, 7, 256, 32768):
        data = bytes((i * 73 ^ i >> 3 ^ 0xa5) & 255 for i in range(length))
        before = mem(dev, SCRATCH, length)
        begin, _ = lk.write(SCRATCH, data, send_data=False)
        if MODEL == 0x23:
            good = begin and begin['status'] == REFUSED and mem(dev, SCRATCH, length) == before
        else:
            replies, _ = lk.exchange(frame(lk.channel, spec.FUNC_DATA, data), fragments=(1, 6, 7, 8, 63, 64, 127, 4096), wait=120)
            words = dec(replies[0][7:-1]) if replies else b''
            good = begin and begin['status'] == OK and words == struct.pack('<4I', OK, SCRATCH, length, zlib.crc32(data)) and mem(dev, SCRATCH, length) == data
        out.append(entry(f'fragmented_write_{length}', good, 'fragmented DATA writes exact bytes and CRC; synth refuses the declaration'))
    for name, request in (
        ('short', frame(lk.channel, spec.FUNC_READ, bytes(7))),
        ('long', frame(lk.channel, spec.FUNC_READ, struct.pack('<II', SCRATCH, 7) + b'\x7f'))):
        replies, _ = lk.exchange(request, wait=0.5)
        again = lk.info()
        out.append(entry(f'parser_{name}_recovery', replies == [frame(lk.channel, 0x26)] and again and again['status'] == OK and not dev.m.asserts,
                         'malformed request gets the original format-error reply; next INFO succeeds'))
    replies, _ = lk.exchange(frame(lk.channel, spec.FUNC_READ, bytes(8))[:-3], wait=0.5)
    first, retry = lk.info(), lk.info()
    out.append(entry('parser_interrupted_recovery', not replies and first is None and retry and retry['status'] == OK and not dev.m.asserts,
                     'without F7 the original parser consumes the first retry through its terminator; second INFO succeeds'))
    begin, _ = lk.write(SCRATCH, bytes(spec.MAX_BLOCK + 1), send_data=False)
    replies, _ = lk.exchange(frame(lk.channel, spec.FUNC_DATA, b'\x01' * 8), wait=0.5)
    again = lk.info()
    out.append(entry('oversize_then_retry', begin and begin['status'] == RANGE and not replies and again and again['status'] == OK,
                     '32769-byte BEGIN refused, undeclared DATA silent, next INFO succeeds'))
    return out


def read_stream(lk, offset, length, count, select=0, wait=120.0, quiet=3.0):
    """FILE READ STREAM: one request, `count` blocks of `length` from `offset`. Returns the answers in the order they come as
    (function, status, offset, length, crc, size, bytes), and stops `quiet` device seconds after the last one."""
    lk.send(frame(lk.channel, spec.FUNC_STREAM, struct.pack("<III", select | offset, length, count)))
    out = []
    while len(out) < max(count, 1):
        got = lk.next_reply(wait=wait if not out else quiet)
        if got is None:
            break
        function, words = got
        status, at, n, crc, size = struct.unpack_from("<5I", words)
        out.append((function, status, at, n, crc, size, words[20:20 + n]))
        if status != OK:
            break
    return out


def case_pipeline(payload, flash):
    """What a host may do since INFO has FLAG_PIPELINE (tools/patch/blech_sysex.py): FILE READ STREAM answers several blocks of a file to
    one request, FILE READ and FILE BEGIN may be sent right behind the request that is being answered (a request that comes
    while a reply goes out is lost), and a write that stops after a BEGIN leaves exactly the blocks that were written."""
    folder = cardstore.card_folder(bytes(payload))
    path = f"KORG/{folder}/System/SYSTEM.VSB"
    rng = random.Random(20261130)
    data = bytes(rng.getrandbits(8) for _ in range(30000))
    img = fat32.format_image(64 * 1024 * 1024)
    vol = fat32.Volume(img)
    vol.write(path, data)
    vol.close()
    dev = Dev(payload, flash, 0)
    dev.m.insert_card(SDCard(MemoryMedium(bytearray(img))))
    dev.run(1.0)
    lk = Link(dev)
    lk.find_channel()
    out = []

    def on_card():
        try:
            return fat32.Volume(dev.m.mmc.card.medium.data).read(path)
        except Exception:
            return None

    def good(got, blocks):
        return len(got) == len(blocks) and all(f == spec.REPLY_FREAD and s == OK and at == o and n == m and size == len(data) and zlib.crc32(d) == crc and d == data[o:o + m]
                                              for (f, s, at, n, crc, size, d), (o, m) in zip(got, blocks))

    info = lk.info()
    out.append(entry("pipeline_info", info and info["flags"] & spec.FLAG_PIPELINE and spec.STREAM_MAX == 8,
                     f"INFO flags {info and hex(info['flags'])}: bit 12 says FILE READ STREAM is there (at most {spec.STREAM_MAX} blocks to a request)"))
    got = read_stream(lk, 0, 2048, 5)
    out.append(entry("stream_blocks", good(got, [(i * 2048, 2048) for i in range(5)]) and not dev.m.asserts,
                     f"one request, five blocks of 2048 bytes: every answer in order with its own offset, bytes and CRC ({len(got)} came)"))
    got = read_stream(lk, 3, 4096, 8)
    out.append(entry("stream_to_the_end", len(got) == 8 and good(got[:7], [(3 + i * 4096, 4096) for i in range(7)]) and got[7][3] == len(data) - 3 - 7 * 4096 and got[7][6] == data[3 + 7 * 4096:],
                     f"eight blocks of 4096 from offset 3: the last one holds the {got[-1][3] if got else 0} bytes that are left"))
    got = read_stream(lk, len(data) - 5000, 4096, 4)
    out.append(entry("stream_ends_at_the_short_block", len(got) == 2 and [g[3] for g in got] == [4096, 904],
                     f"a stream that runs into the end of the file stops with the short block, no more answers: lengths {[g[3] for g in got]}"))
    refused = [read_stream(lk, 0, 100, count, wait=10.0) for count in (0, spec.STREAM_MAX + 1)] + [read_stream(lk, 0, spec.MAX_BLOCK + 1, 2, wait=10.0)]
    out.append(entry("stream_limits", all(len(r) == 1 and r[0][1] == RANGE for r in refused),
                     f"no block, more than {spec.STREAM_MAX} blocks and a block over {spec.MAX_BLOCK} bytes are out of range, one answer each: {[len(r) for r in refused]}"))
    gone = read_stream(lk, 0, 100, 3, select=spec.FILE_OTHER, wait=10.0)
    after = read_stream(lk, 0, 100, 1)
    plain = lk.file_read(50, 60)
    out.append(entry("stream_failure_ends_it", len(gone) == 1 and gone[0][1] == spec.STATUS_FILE and good(after, [(0, 100)]) and plain and plain["data"] == data[50:110],
                     f"a missing file: one answer with status {gone and gone[0][1]}, and the next requests are answered as before"))
    # a plain FILE READ is not taken for a stream when one was left unfinished
    got = read_stream(lk, 0, 512, 4)
    short = read_stream(lk, len(data) - 300, 512, 6, quiet=3.0)
    again = lk.file_read(0, 512)
    out.append(entry("stream_leaves_nothing_behind", len(got) == 4 and len(short) == 1 and again and again["data"] == data[:512] and lk.next_reply(wait=2.0) is None,
                     "after a stream that ended early a plain FILE READ gets one answer and nothing follows it"))
    # a request right behind the one that is answered: the length of the second does not change the first
    for name, lengths in (("equal", (2048, 2048)), ("shorter", (2048, 1024)), ("longer", (1024, 4096))):
        lk.send(frame(lk.channel, spec.FUNC_FREAD, struct.pack("<II", 0, lengths[0])))
        lk.send(frame(lk.channel, spec.FUNC_FREAD, struct.pack("<II", lengths[0], lengths[1])))
        first, second = lk.next_reply(wait=120.0), lk.next_reply(wait=120.0)
        words = [r[1] if r else b"\0" * 20 for r in (first, second)]
        heads = [struct.unpack_from("<5I", w) for w in words]
        okay = all(h[0] == OK and h[1] == o and h[2] == n and zlib.crc32(w[20:20 + n]) == h[3] and w[20:20 + n] == data[o:o + n]
                   for h, w, (o, n) in zip(heads, words, ((0, lengths[0]), (lengths[0], lengths[1]))))
        out.append(entry(f"pipeline_read_behind_{name}", okay and not dev.m.asserts,
                         f"FILE READ of {lengths[0]} bytes with the next one of {lengths[1]} right behind it: both answers exact and in order"))
    # writes: BEGIN of the next block sent behind the DATA of this one
    target = bytes(rng.getrandbits(8) for _ in range(6 * 1500))
    parts = [target[i:i + 1500] for i in range(0, len(target), 1500)]

    def begin_frame(k):
        return frame(lk.channel, spec.FUNC_FBEGIN, struct.pack("<III", k * 1500, len(parts[k]), zlib.crc32(parts[k])))

    def data_frame(k):
        return frame(lk.channel, spec.FUNC_DATA, parts[k])

    def answer(function):
        got = lk.next_reply(wait=120.0)
        return got[1] if got and got[0] == function else None

    ok, k = True, 0
    lk.send(begin_frame(0))
    ok &= (answer(spec.REPLY_FBEGIN) or b"\xff")[0] == OK
    stops_after = 4
    for k in range(stops_after):
        lk.send(data_frame(k))
        lk.send(begin_frame(k + 1))
        words = answer(spec.REPLY_DATA)
        ok &= bool(words) and struct.unpack_from("<4I", words) == (OK, k * 1500, len(parts[k]), zlib.crc32(parts[k]))
        words = answer(spec.REPLY_FBEGIN)
        ok &= bool(words) and struct.unpack_from("<3I", words) == (OK, (k + 1) * 1500, len(parts[k + 1]))
    written = target[:stops_after * 1500]
    out.append(entry("pipeline_write_begin_ahead", ok and on_card() == written and not dev.m.asserts,
                     f"BEGIN of block k+1 behind the DATA of block k: both answers in order, {stops_after} blocks on the card, equal to what was sent: {on_card() == written}"))
    out.append(entry("pipeline_write_stops_after_begin", on_card() == written and len(on_card() or b"") == stops_after * 1500,
                     f"the host stops with a BEGIN declared and no DATA: the card file is the {len(on_card() or b'')} bytes written, nothing added"))
    # the BEGIN that was sent ahead still holds when its DATA comes after all
    lk.send(data_frame(4))
    words = answer(spec.REPLY_DATA)
    ok = bool(words) and struct.unpack_from("<4I", words) == (OK, 4 * 1500, 1500, zlib.crc32(parts[4]))
    out.append(entry("pipeline_write_resumes", ok and on_card() == target[:5 * 1500],
                     f"the DATA of the declaration that was left open: the file grows by the block ({len(on_card() or b'')} bytes)"))
    lk.send(begin_frame(5))
    ok = (answer(spec.REPLY_FBEGIN) or b"\xff")[0] == OK
    lk.send(begin_frame(4))                         # a repeat of the block before replaces the declaration, as a host does after a CRC failure
    ok &= (answer(spec.REPLY_FBEGIN) or b"\xff")[0] == OK
    lk.send(data_frame(4))
    words = answer(spec.REPLY_DATA)
    ok &= bool(words) and struct.unpack_from("<4I", words) == (OK, 4 * 1500, 1500, zlib.crc32(parts[4]))
    lk.send(data_frame(5))
    silent = lk.next_reply(wait=2.0)
    out.append(entry("pipeline_write_declaration_is_replaced", ok and silent is None and on_card() == target[:5 * 1500] and not dev.m.asserts,
                     f"a BEGIN sent ahead and replaced by the repeat of the block before it: only the repeated block lands, the DATA of the replaced declaration gets no answer ({silent is None})"))
    return out


def fx_read_cases(payload, flash):
    """FILE READ with bits 30 and 29: the effect collection SD:KORG/blechtribe/Presets/e2sFx.all, read in blocks and compared byte
    for byte with the card; a read past its end gives the rest. FILE BEGIN with bit 31 as well names no file and is refused, the
    file stays as it was (the write itself: fx_card_cases.case_usb_write); without the file the read says STATUS_FILE."""
    FX = spec.FILE_SAMPLE | spec.FILE_DOOM
    fx_path = "KORG/blechtribe/Presets/e2sFx.all"
    data = bytes((i * 131 ^ i >> 5) & 255 for i in range(spec.MAX_BLOCK * 2 + 777))
    out = []

    def device(files):
        dev = Dev(payload, flash, 0)
        img = fat32.format_image(64 * 1024 * 1024)
        vol = fat32.Volume(img)
        for name, body in files.items():
            vol.write(name, body)
        vol.close()
        dev.m.insert_card(SDCard(MemoryMedium(bytearray(img))))
        dev.run(1.0)
        lk = Link(dev)
        lk.find_channel()
        return dev, lk

    dev, lk = device({fx_path: data})
    size = lk.file_read(FX | 0, 0)
    parts = [lk.file_read(FX | at, min(spec.MAX_BLOCK, len(data) - at)) for at in range(0, len(data), spec.MAX_BLOCK)]
    back = b"".join(r["data"] for r in parts if r and r["status"] == OK and r["crc_ok"])
    out.append(entry("fx_read", size and size["status"] == OK and size["size"] == len(data) and back == data and not dev.m.asserts,
                     f"e2sFx.all of {len(data)} bytes: size {size and size['size']}, read back in {len(parts)} blocks equal: {back == data}"))
    tail = lk.file_read(FX | (len(data) - 100), 4096)
    out.append(entry("fx_read_tail", tail and tail["status"] == OK and tail["length"] == 100 and tail["data"] == data[-100:] and tail["crc_ok"],
                     f"a read past the end gives the last {tail and tail['length']} bytes"))
    b, _ = lk.file_write(FX | spec.FILE_OTHER, b"x" * 10)
    card = fat32.Volume(dev.m.mmc.card.medium.data).read(fx_path)
    out.append(entry("fx_write_refused", b and b["status"] == RANGE and card == data,
                     f"FILE BEGIN with bits 31, 30 and 29 (no file): status {b and b['status']}, e2sFx.all unchanged: {card == data}"))
    dev2, lk2 = device({})
    none = lk2.file_read(FX | 0, 0)
    out.append(entry("fx_missing", none and none["status"] == spec.STATUS_FILE and none["size"] == 0 and not dev2.m.asserts,
                     f"no e2sFx.all on the card: status {none and none['status']}"))
    return out


def rec_read_cases(payload, flash, prefix="rec"):
    """FILE READ with bits 31, 30 and 29: the native recording's takes in SD:Recordings, through the firmware's own FatFs. The list
    (number 0) gives number and size of every REC####.WAV in 8 bytes, a take reads in blocks equal to the card, a missing folder
    STATUS_FILE, and no other FILE command takes the selector, so the card keeps every take. STATUS_BUSY for the take being
    written needs a running take's context (a forged one crashes the recorder): tools/patch/test_blech_sysex_buffer.py."""
    REC = spec.FILE_REC
    takes = {3: bytes((i * 29 ^ i >> 7) & 255 for i in range(spec.MAX_BLOCK + 4321)), 11: b"RIFF" + bytes(40)}
    out = []

    def device(files):
        dev = Dev(payload, flash, 0)
        img = fat32.format_image(64 * 1024 * 1024)
        vol = fat32.Volume(img)
        for name, body in files.items():
            vol.write(name, body)
        vol.close()
        dev.m.insert_card(SDCard(MemoryMedium(bytearray(img))))
        dev.run(1.0)
        lk = Link(dev)
        lk.find_channel()
        return dev, lk

    def read(lk, number, offset, n):
        return lk.file_read(REC | offset // 8, number << 16 | n)

    files = {f"Recordings/REC{n:04d}.WAV": body for n, body in takes.items()}
    files["Recordings/NOTES.TXT"] = b"not a take"
    dev, lk = device(files)
    listing = read(lk, 0, 0, 64)
    entries = listing and listing["status"] == OK and [struct.unpack_from("<II", listing["data"], i) for i in range(0, listing["length"], 8)]
    want = sorted((n, len(body)) for n, body in takes.items())
    out.append(entry(f"{prefix}_list", entries is not False and sorted(entries) == want and listing["size"] == 8 * len(takes) and listing["crc_ok"],
                     f"list of SD:Recordings: {entries} (want {want}), size {listing and listing['size']}"))
    data = takes[3]
    size = read(lk, 3, 0, 0)
    parts = [read(lk, 3, at, min(spec.MAX_BLOCK, len(data) - at)) for at in range(0, len(data), spec.MAX_BLOCK)]
    back = b"".join(r["data"] for r in parts if r and r["status"] == OK and r["crc_ok"])
    out.append(entry(f"{prefix}_read", size and size["status"] == OK and size["size"] == len(data) and back == data and not dev.m.asserts,
                     f"REC0003.WAV of {len(data)} bytes: size {size and size['size']}, read back in {len(parts)} blocks equal: {back == data}"))
    at = (len(data) - 100) & ~7   # the offset counts in 8 bytes
    tail = read(lk, 3, at, 4096)
    out.append(entry(f"{prefix}_tail", tail and tail["status"] == OK and tail["offset"] == at and tail["data"] == data[at:] and tail["crc_ok"],
                     f"a read past the end gives the last {tail and tail['length']} bytes"))
    missing = read(lk, 4, 0, 16)
    out.append(entry(f"{prefix}_missing_take", missing and missing["status"] == spec.STATUS_FILE,
                     f"REC0004.WAV is not on the card: status {missing and missing['status']}"))
    b, _ = lk.file_write(REC | 0, b"x" * 10)
    copy, delete, crc = lk.file_copy(REC, spec.FILE_SAMPLE, 16), lk.file_delete(REC), lk.file_crc(REC, 16)
    after = fat32.Volume(dev.m.mmc.card.medium.data)
    kept = all(after.read(f"Recordings/REC{n:04d}.WAV") == body for n, body in takes.items())
    out.append(entry(f"{prefix}_read_only", b and b["status"] == RANGE and all(r and r["status"] != OK for r in (copy, delete, crc)) and kept,
                     f"FILE BEGIN {b and b['status']}, COPY {copy and copy['status']}, DELETE {delete and delete['status']}, CRC {crc and crc['status']}; takes unchanged: {kept}"))
    dev2, lk2 = device({})
    none = read(lk2, 0, 0, 8)
    out.append(entry(f"{prefix}_no_folder", none and none["status"] == spec.STATUS_FILE and not dev2.m.asserts,
                     f"no SD:Recordings: status {none and none['status']}"))
    return out


def sample_kill_switch_cases(payload, flash):
    """sample_cases with EXIT held at power-on, a group of its own: each of its four requests waits 10 s for no answer."""
    return sample_cases(payload, flash, held_only=True)


def dev_closed(payload):
    """The regions DEV MODE keeps closed, as the image's own table has them: flags 0 inside the image, after the listed ones."""
    table = table_of(payload)
    count = struct.unpack_from("<I", table, 0)[0]
    regions = [struct.unpack_from("<3I", table, 8 + 12 * i) for i in range(count)]
    tail = []
    for a, b, f in reversed(regions):  # the closed ones come last; a listed region with class 0 (sysex-hook) stays out
        if f != 0 or not (IMAGE <= a and b <= IMAGE + 0x200000):
            break
        tail.append((a, b))
    return tail[::-1]


def dev_on(dev, on=True):
    dev.m.uc.mem_write(spec.DEV_FLAG, struct.pack("<I", spec.DEV_MAGIC) if on else b"\xff" * 4)


def case_dev_mode(payload, flash, vectors=None):
    """DEV MODE (the flag poked into RAM; the menu page has its own cases): off, a write into the image is refused; on, it
    passes, is read back and INFO says so, while every closed region, a write across a closed edge, the image's mirror and
    the rest of the table still refuse; a new start is off again."""
    out = []
    dev, lk = boot(payload, flash)
    build = sysex_trace.build_name(payload)
    fresh = mem(dev, spec.DEV_FLAG, 4)
    info = lk.info()
    target = 0xC0100000                                       # firmware code no idle task runs (it is far from the SysEx path)
    original = mem(dev, target, 1024)
    before = original[:64]
    begin, _ = lk.write(target, bytes(64), send_data=False)
    out.append(entry("dev_off_refuses_the_image", fresh == b"\xff" * 4 and info and info["flags"] == spec.FLAGS and begin and begin["status"] == REFUSED
                     and mem(dev, target, 64) == before,
                     f"after the start DEV_FLAG holds {fresh.hex()}, INFO flags {info and hex(info['flags'])} (FLAG_DEV without FLAG_DEV_ON), "
                     f"a write into the image is refused at BEGIN ({begin and begin['status']})"))

    dev_on(dev)
    info = lk.info()
    data = bytes((i * 13 + 5) & 0xFF for i in range(1024))
    begin, done = lk.write(target, data)
    landed = mem(dev, target, 1024) == data
    r = lk.read(target, 1024)
    restored = lk.write(target, original)[1]
    dev.run(1.0)
    alive = dev.m.screen() == 1 and not dev.m.asserts
    out.append(entry("dev_on_writes_the_image", info and info["flags"] == spec.FLAGS | spec.FLAG_DEV_ON and begin and begin["status"] == OK
                     and done and done["status"] == OK and done["crc"] == zlib.crc32(data) and landed and r and r["data"] == data and alive
                     and restored and restored["status"] == OK and mem(dev, target, 1024) == original,
                     f"INFO flags {info and hex(info['flags'])}; 1 KiB into the image at {target:#x}: BEGIN {begin and begin['status']}, "
                     f"DATA {done and done['status']}, in RAM {landed}, READ back {bool(r) and r['data'] == data}; the firmware runs on: {alive}"))

    closed = dev_closed(payload)
    wanted = [(a, b) for a, b in ((r["start"], r["end"]) for r in sysex_trace.closed_regions(build))]
    open_ = []
    for a, b in closed:
        for at, n in ((a, min(4, b - a)), (b - min(4, b - a), min(4, b - a)), (a - 8, 16) if a - 8 >= IMAGE else (a, 1)):
            got = lk.write(at, bytes(n), send_data=False)[0]
            if not got or got["status"] != REFUSED:
                open_.append((hex(at), n, got and got["status"]))
    out.append(entry("dev_on_keeps_closed_regions", closed == sorted(wanted) and not open_ and len(closed) > 10,
                     f"{len(closed)} closed regions in the image's table, equal to data/traces and the constants: {closed == sorted(wanted)}; "
                     f"first byte, last word and the lower edge of each refused" if not open_ else f"not refused (addr, length, status): {open_[:5]}"))

    others = []
    for name, addr, n in (("the mirror of the image", 0xC4100000, 16), ("the alias of the patch's code", 0xC4000000 + (spec.CODE_AT - IMAGE), 16),
                          ("the patch's own code", spec.CODE_AT, 16), ("the table", spec.TABLE_AT, 8), ("DEV_FLAG itself", spec.DEV_FLAG, 4),
                          ("task stacks", 0xC0210000, 16), ("heap", 0xC0700000, 16), ("across the image's end", IMAGE + 0x200000 - 8, 16)):
        got = lk.write(addr, bytes(n), send_data=False)[0]
        if not got or got["status"] != REFUSED:
            others.append((name, got and got["status"]))
    out.append(entry("dev_on_refuses_the_rest", not others,
                     "with DEV MODE on the image's mirror, the alias of the patch's code, its code, table and DEV_FLAG, stacks, heap and a write across the image's end stay refused"
                     if not others else f"not refused: {others}"))

    # A read in the released RAM behind the buffer trips the Link's guard; the firmware would answer it, the case may not look.
    dev_vectors = [v for v in vectors or [] if v.get("dev")
                   and not (v["op"] == "read" and v["addr"] < spec.FILE_AREA and v["addr"] + v["length"] > spec.BUF_END)]
    if dev_vectors:
        bad = []
        for v in dev_vectors:
            r = lk.read(v["addr"], v["length"], wait=5.0) if v["op"] == "read" and v["length"] <= spec.MAX_BLOCK else None
            begin = lk.write(v["addr"], bytes(v["length"]), send_data=False)[0] if v["op"] == "write" and v["length"] <= spec.MAX_BLOCK else None
            got = (r or begin or {}).get("status")
            if got != v["status"]:
                bad.append((hex(v["addr"]), v["length"], v["op"], got, v["status"]))
        out.append(entry("dev_same_rule_as_the_editor", not bad, f"{len(dev_vectors)} ranges answered as src/protect.mjs rules for them with devMode" if not bad
                         else f"differ from the editor's rule (addr, length, op, device, editor): {bad[:5]}"))

    dev_on(dev, False)
    info = lk.info()
    begin, _ = lk.write(target, bytes(16), send_data=False)
    out.append(entry("dev_off_again", info and info["flags"] == spec.FLAGS and begin and begin["status"] == REFUSED,
                     f"DEV_FLAG cleared: INFO flags {info and hex(info['flags'])}, a write into the image refused again"))
    out.append(entry("dev_no_asserts", not dev.m.asserts, f"asserts: {dev.m.asserts[:3]}"))
    return out


GROUPS = (case_protocol, case_kill_switch, case_other_sysex, case_flash, file_cases, sample_cases, sample_kill_switch_cases,
          case_stream, doom_bin_cases, doom_wad_cases, fx_read_cases, case_dev_mode, case_pipeline, boot_file_cases,
          media_file_cases, usb_file_cases, usb_interrupt_cases, rec_read_cases)   # each its own task in check.py
VECTOR_GROUPS = (case_protocol, case_dev_mode)


# The blue Electribe 2's effect records, three runs of 0x20C bytes (data/map/firmware.mjs, `records` of the synth's arrays).
SYNTH_RECORDS = ((0xC0092958, 47), (0xC0098B1C, 9), (0xC0099F18, 144))


def synth_record_cases(dev, lk):
    """The only RAM the synth's table opens: its own effect records, whole, for the live editing of the presets page."""
    out, refused = [], []
    for name, addr in (("the first record", SYNTH_RECORDS[0][0]), ("a record of the second run", SYNTH_RECORDS[1][0] + 524),
                       ("a record of the third run", SYNTH_RECORDS[2][0] + 3 * 524), ("the last record", SYNTH_RECORDS[2][0] + 143 * 524)):
        data = bytes((i * 7 + 3) & 0xFF for i in range(524))
        before = mem(dev, addr, 524)
        begin, done = lk.write(addr, data)
        if not (begin and begin["status"] == OK and done and done["status"] == OK and done["crc"] == zlib.crc32(data) and mem(dev, addr, 524) == data):
            refused.append((name, begin and begin["status"], done and done["status"]))
        lk.write(addr, before)
    out.append(entry("synth_records_written", not refused, "a whole effect record of each of the synth's three runs is written and read back" if not refused else f"refused: {refused}"))
    bad = []
    for name, addr, n in (("across two records", SYNTH_RECORDS[0][0] + 524 - 8, 16), ("the insert pointer array", 0xC009898C, 16),
                          ("a record of the red grid", 0xC00A7F60, 524), ("past the last record", SYNTH_RECORDS[2][0] + 144 * 524, 16),
                          ("the mirror of a record", SYNTH_RECORDS[0][0] + spec.MIRROR, 16), ("firmware code", 0xC0100000, 16)):
        before = mem(dev, addr, n)
        begin, _ = lk.write(addr, bytes(n), send_data=False)
        if not begin or begin["status"] != REFUSED or mem(dev, addr, n) != before:
            bad.append((name, begin and begin["status"]))
    out.append(entry("synth_records_only", not bad, "a write across two records, into the pointer array, on the red grid, past the last record, into a record's mirror or the code is refused" if not bad else f"not refused: {bad}"))
    return out


class RamReader:
    """remote_press.remote_of() reads through `read(addr, length)`: here the emulator's RAM."""

    def __init__(self, dev):
        self.dev = dev

    def read(self, addr, length):
        return mem(self.dev, addr, length)


RM_MENU, RM_EXIT = 0x09, 0x0D    # the keys MENU and EXIT (data/panel.mjs), as remote_cases.py names them


def synth_exec_cases(dev, lk):
    """The synth's table opens the stub buffer as the Sampler's does: EXEC runs a stub written there through WRITE, the mirror of
    the buffer and everything around it stay refused, and the keys from the computer (tools/device/remote_press.py, src/remote.mjs)
    go the whole way: the stub leaves MENU, then EXIT, for the runtime, which hands them to the firmware. The buffer's bytes go back."""
    out = []
    original = mem(dev, spec.EXEC_START, 0x40)
    begin, done = lk.write(spec.EXEC_START, STUB)
    wrote = bool(done and done["status"] == OK and mem(dev, spec.EXEC_START, len(STUB)) == STUB)
    r, _ = lk.ask(spec.FUNC_EXEC, struct.pack("<II", spec.EXEC_START, 0x1234), reply=spec.REPLY_EXEC)
    words = struct.unpack_from("<3I", r["words"]) if r else None
    out.append(entry("synth_exec_runs", wrote and words == (OK, spec.EXEC_START, 0x1235) and mem(dev, STUB_MARK, 4) == struct.pack("<I", 0x1234),
                     f"a stub written into the stub buffer through WRITE runs through EXEC with its argument ({words})"))
    bad = []
    for addr in (spec.EXEC_START + 2, spec.EXEC_END, spec.EXEC_START - 4, SCRATCH, IMAGE + 0x40):
        r, _ = lk.ask(spec.FUNC_EXEC, struct.pack("<II", addr, 7), reply=spec.REPLY_EXEC)
        words = struct.unpack_from("<3I", r["words"]) if r else None
        if words != (REFUSED, addr, 0):
            bad.append((hex(addr), words))
    for addr, n in ((spec.EXEC_START + spec.MIRROR, 16), (spec.EXEC_START - 16, 32), (spec.EXEC_END - 16, 32)):
        begin, _ = lk.write(addr, bytes(n), send_data=False)
        if not begin or begin["status"] != REFUSED:
            bad.append((hex(addr), begin and begin["status"]))
    out.append(entry("synth_exec_only_the_buffer", not bad, "EXEC outside the buffer's words and a write into its mirror or across its edges are refused" if not bad else f"not refused: {bad}"))
    found = remote_of(RamReader(dev))
    steps = []
    if found:
        mailbox = found[0]
        for key in (RM_MENU, RM_EXIT):
            before, screen = struct.unpack("<I", mem(dev, mailbox + 8, 4))[0], dev.m.screen()
            _, done = lk.write(spec.EXEC_START, remote_stub(mailbox, remote_word(RM_KEY, key)))
            r, _ = lk.ask(spec.FUNC_EXEC, struct.pack("<II", spec.EXEC_START, 0), reply=spec.REPLY_EXEC)
            words = struct.unpack_from("<3I", r["words"]) if r else None
            dev.run(0.6)
            steps.append((hex(key), done and done["status"], words, (struct.unpack("<I", mem(dev, mailbox + 8, 4))[0] - before) & 0xFFFFFFFF, screen, dev.m.screen()))
    lk.write(spec.EXEC_START, original)
    taken = len(steps) == 2 and all(st == OK and w == (OK, spec.EXEC_START, 1) and moved == 1 and a != b for _, st, w, moved, a, b in steps)
    out.append(entry("synth_remote_keys", taken and steps[1][5] == 1 and mem(dev, spec.EXEC_START, 0x40) == original and not dev.m.asserts,
                     f"MENU and EXIT from the computer through WRITE and EXEC: each taken once and the screen moves, back on the main screen, the buffer restored ({steps if found else 'no runtime signature found'})"))
    return out


def synth_cases(payload, flash):
    """A smoke check of the patch on the blue Electribe 2 (the synth): INFO, RAM read, writes refused but into its own effect
    records and the stub buffer (its RAM map is measured only in part, so the table opens nothing else), EXEC and the keys from
    the computer, FLASH READ with its limits and no flash write, EXIT at power-on, Korg's own
    SysEx and no assertion. `payload` is the patched synth's 0x200000 bytes behind the head."""
    global MODEL
    MODEL = 0x23
    try:
        dev, lk = boot(payload, flash)
        out = []
        out.append(entry("synth_main_screen", dev.m.screen() == 1 and not dev.m.asserts, f"the patched synth firmware is on screen {dev.m.screen()} (1 is the main screen)"))
        info = lk.info()
        table = table_of(payload)
        out.append(entry("synth_info", info and info["status"] == OK and info["version"] == spec.PROTOCOL_VERSION and info["flags"] == spec.FLAGS & ~spec.FLAG_DOOM & ~spec.FLAG_DEV & ~spec.FLAG_BOOT_FILES
                         and info["max_block"] == spec.MAX_BLOCK and info["max_flash"] == spec.FLASH_MAX and info["table_crc"] == zlib.crc32(table),
                         f"INFO answered with model byte 0x23: flags {info and hex(info['flags'])} (no Doom, no boot menu files), flash block {info and info['max_flash']}, table {len(table)} bytes, CRC equal to the image's: {bool(info) and info['table_crc'] == zlib.crc32(table)}"))
        bad = []
        for size in (1, 7, 524, 4096):
            r = lk.read(IMAGE + 0x40, size)
            if not (r and r["status"] == OK and r["crc_ok"] and r["data"] == mem(dev, IMAGE + 0x40, size)):
                bad.append(size)
        out.append(entry("synth_read", not bad, "READ of RAM comes back whole with its CRC" if not bad else f"failed: {bad}"))
        before = mem(dev, SCRATCH, 64)
        begin, _ = lk.write(SCRATCH, bytes(range(64)), send_data=False)
        again = lk.info()
        out.append(entry("synth_writes_refused", begin and begin["status"] == REFUSED and mem(dev, SCRATCH, 64) == before and again and again["status"] == OK,
                         "a write outside the effect records is refused already at BEGIN, because the synth's RAM map is not measured; the RAM stays"))
        out.extend(synth_record_cases(dev, lk))
        out.extend(synth_exec_cases(dev, lk))
        dev_on(dev)
        begin, _ = lk.write(IMAGE + 0x100000, bytes(16), send_data=False)
        flagged = lk.info()
        dev_on(dev, False)
        out.append(entry("synth_no_dev_mode", begin and begin["status"] == REFUSED and flagged and not flagged["flags"] & (spec.FLAG_DEV | spec.FLAG_DEV_ON),
                         f"DEV_FLAG poked on the synth: a write into the image is still refused ({begin and begin['status']}), INFO flags {flagged and hex(flagged['flags'])}"))
        out.extend(flash_cases(dev, lk))
        out.extend(case_kill_switch(payload, flash))
        out.extend(case_other_sysex(payload, flash))
        out.extend(file_cases(payload, flash))
        out.extend(sample_cases(payload, flash))
        out.extend(case_stream(payload, flash))
        out.extend(case_pipeline(payload, flash))
        out.extend(media_file_cases(payload, flash))
        out.extend(rec_read_cases(payload, flash, "synth_rec"))
        return out
    finally:
        MODEL = 0x24


def group_entries(payload, flash, i, vectors=None):
    """check.py entries of case group i; each boots its own device, so they can run side by side."""
    if synthaddr.is_synth(payload):
        return synth_cases(payload, flash) if i == 0 else GROUPS[i](payload, flash) if GROUPS[i] in (usb_file_cases, usb_interrupt_cases) else []
    return GROUPS[i](payload, flash, vectors) if GROUPS[i] in VECTOR_GROUPS else GROUPS[i](payload, flash)


def cases_task(i):
    """group_entries in a worker (parallel.py)."""
    return group_entries(parallel.shared["payload"], parallel.shared["flash"], i, parallel.shared.get("sysex_vectors"))


def cases(payload, flash=None, vectors=None):
    return [e for i in range(len(GROUPS)) for e in group_entries(payload, flash, i, vectors)]


def speed(payload, flash=None, sizes=(16, 256, 1024, 4096, 8192, 16384, 24576, 32768)):
    """Device time and wall time of READ and WRITE per block size, over the emulated DIN line (about 3.1 KB/s: the line, not the patch, is the limit)."""
    dev, lk = boot(payload, flash)
    rows = []
    for size in sizes:
        addr = SCRATCH
        data = bytes((i * 31 + 7) & 0xFF for i in range(size))
        wall = time.time()
        r = lk.read(IMAGE + 0x40, size)
        read_wall = time.time() - wall
        wall = time.time()
        begin, done = lk.write(addr, data)
        write_wall = time.time() - wall
        rows.append({"size": size, "read_ok": bool(r and r["status"] == OK and r["crc_ok"]), "read_device_ms": round(r["ms"]) if r else None,
                     "read_wall_s": round(read_wall, 2), "write_ok": bool(done and done["status"] == OK and mem(dev, addr, size) == data),
                     "write_device_ms": round(begin["ms"] + done["ms"]) if done else None, "write_wall_s": round(write_wall, 2),
                     "read_wire_bytes": r["size"] + 7 + 14 if r else None, "write_wire_bytes": 7 + 14 + 2 + 7 + (size + 6) // 7 * 8 + 1 if done else None})
    return rows


def hot_setup(payload, flash=None):
    """A booted Sampler with DEV MODE switched on at its page, tools/device/hot_patch.py's Blech over the DIN link, the context
    of the test images (cached under out/hot-patch) and the three images of make_hot_fixtures.py."""
    raw = bytes(0x100) + bytes(payload)
    images = make_hot_fixtures.fixtures(raw)
    dev = mc.boot(payload, flash)
    lk = Link(dev)
    mc.goto_top(dev, mc.LIST_DEV)
    dev.turn(1, wait=0.3)

    def ask(message):
        replies, _ = lk.exchange(bytes(message), wait=10.0)
        if not replies:
            raise SystemExit("emulator: no answer")
        return list(replies[0])
    return hp, mc, dev, Blech(ask), raw, images


def hotpatch_report(raw):
    """What check.py --report says of a test image; the cases build their images themselves and check only the hot patch."""
    return {"vsb_sha256": hashlib.sha256(raw).hexdigest(), "ok": True, "quick": False, "partial": False}


def hotpatch_cases(payload, flash=None):
    """hot_patch.py against the emulator: the title of DEV MODE written hot shows on the LCD, --revert brings the base back."""
    hp, mc, dev, blech, raw, images = hot_setup(payload, flash)
    new = images["ht-text.VSB"]
    out = []

    def add(name, ok, detail):
        out.append({"id": f"hotpatch:{name}", "ok": bool(ok), "detail": str(detail)})
    tmp = Path(tempfile.mkdtemp())
    log = []
    assert hp.accept_report(hotpatch_report(new), new) is None
    ctx = hp.Context.measure(raw[0x100:], new[0x100:], "ht", say=log.append)
    p, journal = hp.run(blech, raw, tmp / "base.VSB", new, tmp / "ht-text.VSB", ctx, proof="near", journals=tmp, say=log.append)
    rows = [(r["start"], r["end"], r["cls"]) for r in p["rows"]]
    mc.goto_top(dev, mc.LIST_VERSION)
    mc.goto_top(dev, mc.LIST_DEV)
    shown = mc.texts_of(dev)
    add("text_written_hot", journal and [c for _, _, c in rows] == ["hot"] and shown[:2] == ("HOT MODE", "ON") and not dev.m.asserts,
        f"rows {[(hex(a), hex(b), c) for a, b, c in rows]}, LCD {shown}")
    hp.revert(blech, journal, say=log.append)
    back = all(blech.read(a, b - a) == raw[0x100 + a - hp.IMAGE:0x100 + b - hp.IMAGE] for a, b, _ in rows)
    mc.goto_top(dev, mc.LIST_VERSION)
    mc.goto_top(dev, mc.LIST_DEV)
    add("revert_reads_base", back and mc.texts_of(dev)[0] == "DEV MODE" and not dev.m.asserts, f"READ equals base: {back}, LCD {mc.texts_of(dev)}")
    return out


def hotpatch_full_cases(payload, flash=None):
    """hot_patch.py against the emulator: a start-phase byte and a DSP byte are reported full update, nothing is written."""
    hp, mc, dev, blech, raw, images = hot_setup(payload, flash)
    out, writes = [], []
    real_write = blech.write
    blech.write = lambda a, data, verify=True: (writes.append(a), real_write(a, data, verify))
    for name, reason in (("ht-start.VSB", "start phase"), ("ht-dsp.VSB", "DSP")):
        new = images[name]
        changed = hp.diff(raw[0x100:], new[0x100:])
        before = [bytes(dev.m.uc.mem_read(a, b - a)) for a, b in changed]   # the firmware rewrites other image bytes itself while it runs
        ctx = hp.Context.measure(raw[0x100:], new[0x100:], "ht", say=lambda *_: None)
        tmp = Path(tempfile.mkdtemp())
        p, journal = hp.run(blech, raw, tmp / "base.VSB", new, tmp / name, ctx, proof="near", journals=tmp, say=lambda *_: None)
        after = [bytes(dev.m.uc.mem_read(a, b - a)) for a, b in changed]
        reasons = [r["reason"] for r in p["full"]]
        out.append({"id": f"hotpatch:{name.split('.')[0]}_is_full_update", "ok": bool(p["full"]) and all(reason in r for r in reasons)
                    and journal is None and before == after and not writes and not p["groups"],
                    "detail": f"full {reasons}, journal {journal}, WRITE calls {len(writes)}, changed range unchanged {before == after}"})
    return out


def main():
    lifetime.load_gate()
    lifetime.exit_with_parent()
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("what", choices=("cases", "speed", "synth", "hotpatch", "hotpatch-full"))
    p.add_argument("--patched", required=True, type=Path)
    p.add_argument("--flash", nargs="*", default=[], type=Path)
    p.add_argument("--vectors", type=Path, help="ranges and what src/protect.mjs says about them, JSON")
    p.add_argument("--only", type=int, help="run one group")
    a = p.parse_args()
    payload = a.patched.read_bytes()[0x100:]
    flash = load_flash(a.flash) if a.flash else None
    vectors = json.loads(a.vectors.read_text()) if a.vectors else None
    if a.what == "speed":
        print(json.dumps(speed(payload, flash), indent=1))
        return 0
    if a.what in ("hotpatch", "hotpatch-full"):
        entries = (hotpatch_cases if a.what == "hotpatch" else hotpatch_full_cases)(payload, flash)
        print(json.dumps(entries, indent=1))
        return 0 if all(e["ok"] for e in entries) else 1
    if a.what == "synth":
        entries = synth_cases(payload, flash or bytes(machine.blank_flash(b"KORGelec2USR")))
        print(json.dumps(entries, indent=1))
        return 0 if all(e["ok"] for e in entries) else 1
    entries = group_entries(payload, flash, a.only, vectors) if a.only is not None else cases(payload, flash, vectors)
    print(json.dumps(entries, indent=1))
    return 0 if all(e["ok"] for e in entries) else 1


if __name__ == "__main__":
    sys.exit(main())
