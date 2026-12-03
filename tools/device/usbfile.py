"""BLECH's FILE READ and FILE BEGIN over USB (tools/patch/blech_sysex.py): the update file on the card, or ORIGINAL.BIN beside it,
or the effect collection KORG/blechtribe/Presets/e2sFx.all.

    python3 usbfile.py sizes                          # SYSTEM.VSB and ORIGINAL.BIN on the card, in bytes
    python3 usbfile.py get FILE [--original | --fx]   # the file from the card into FILE
    python3 usbfile.py put FILE [--original | --fx]   # FILE onto the card, every block read back with its CRC, then all of it by SHA-256
    python3 usbfile.py bench [--original | --fx]      # read only: seconds per block of 1 to 32 KiB, single reads and streams

With INFO's FLAG_PIPELINE (bit 12) `get` asks for up to eight blocks per request (FILE READ STREAM, 0x74) and `put` sends the BEGIN of the
next block right behind the DATA of this one; without it, or when an answer goes missing, both go block by block as before.

`put` writes the card: a broken SYSTEM.VSB is flashed by the next SOFTWARE UPDATE, so `get` a backup first. SYSTEM.VSB is taken only at
the size of a VSB. When the write stops (an error, Ctrl-C) or the file reads back with another size or SHA-256, SYSTEM.VSB or ORIGINAL.BIN
is made VOID (0x100 zero bytes), which no update takes: the firmware has no rename and no delete for these files (tools/patch/blech_sysex.py). `--fx put` takes a
collection only (src/fx-collection.mjs: magic GFXA, its size in the header, at most FX_LIMIT bytes) and only from a firmware whose
INFO has FLAG_FX_WRITE; the loader takes it at the next power-on.
"""
import argparse
import hashlib
import struct
import time
import zlib

from flash_dump import enc, dec
from led_show import mido_ask

INFO, FILE_READ, FILE_BEGIN, DATA, FILE_READ_STREAM = 0x60, 0x65, 0x66, 0x63, 0x74
R_INFO, R_FILE_READ, R_FILE_BEGIN, R_DATA = 0x68, 0x6D, 0x6E, 0x6B
ORIGINAL = 0x80000000            # bit 31: ORIGINAL.BIN instead of SYSTEM.VSB
FX = 0x60000000                  # bits 30 and 29: KORG/blechtribe/Presets/e2sFx.all
FLAG_FX_WRITE = 0x800            # INFO: FILE BEGIN takes e2sFx.all
FLAG_PIPELINE = 0x1000           # INFO: FILE READ STREAM, and a request right behind the one being answered is queued
STREAM_MAX = 8                   # blocks one FILE READ STREAM answers
FX_LIMIT = 0x500000
FX_MAGIC = 0x41584647            # "GFXA"
VSB_SIZE = 0x200100
VOID = bytes(0x100)              # what SYSTEM.VSB or ORIGINAL.BIN becomes when its copy did not come back whole: Korg's header check refuses it
STATUS = {1: "CRC wrong", 2: "refused", 3: "out of range", 5: "read back differs", 6: "card error"}


def mido_pipe():
    """(send, receive) on the Electribe's SOUND port for a host that sends ahead: `send(message)` returns at once, `receive(seconds)`
    gives the next SysEx message or None."""
    import mido
    names = [n for n in mido.get_input_names() if "electribe" in n.lower() and "SOUND" in n]
    if len(names) != 1 or names[0] not in mido.get_output_names():
        raise SystemExit(f"expected exactly one Electribe SOUND port, found {names}")
    inp, out = mido.open_input(names[0]), mido.open_output(names[0])

    def send(message):
        out.send(mido.Message("sysex", data=message[1:-1]))

    def receive(seconds):
        deadline = time.monotonic() + seconds
        while time.monotonic() < deadline:
            for incoming in inp.iter_pending():
                if incoming.type == "sysex":
                    return [0xF0, *incoming.data, 0xF7]
            time.sleep(0.0005)
        return None
    return send, receive


class Link:
    def __init__(self, ask, pipe=None):
        self.ask = ask
        self.pipe = pipe
        self.echoed = False   # the host opens the port twice: an answer `call` took also waits in the pipe's input
        found = ask([0xF0, 0x42, 0x50, 0x00, 0x00, 0xF7])
        self.echoed = pipe is not None
        if found[:4] != [0xF0, 0x42, 0x50, 0x01] or found[6] not in (0x23, 0x24):
            raise SystemExit(f"no Electribe answered the search: {bytes(found).hex()}")
        self.channel, self.model = found[4] & 15, found[6]
        status, version, self.flags, self.block = struct.unpack_from("<4I", self.call(INFO, b"", R_INFO))
        if status or version != 1:
            raise SystemExit(f"INFO: status {status}, version {version}; no BLECH SysEx")
        self.pipeline = bool(pipe and self.flags & FLAG_PIPELINE)

    def frame(self, func, words):
        return [0xF0, 0x42, 0x30 + self.channel, 0, 1, self.model, func, *enc(words), 0xF7]

    def reply(self, seconds, want):
        """The next answer of kind `want` as its words, None when none comes within `seconds`."""
        got = self.pipe[1](seconds)
        if got is None:
            return None
        if got[:7] != [0xF0, 0x42, 0x30 + self.channel, 0, 1, self.model, want]:
            raise SystemExit(f"an answer that is not ours: {bytes(got[:12]).hex()}")
        return dec(got[7:-1])

    def ahead(self, message):
        """Send `message` on the pipe; its answer comes through `reply`. Answers `call` took are dropped from the pipe first."""
        if self.echoed:
            while self.pipe[1](0.05) is not None:
                pass
            self.echoed = False
        self.pipe[0](message)

    def call(self, func, words, reply):
        got = self.ask([0xF0, 0x42, 0x30 + self.channel, 0, 1, self.model, func, *enc(words), 0xF7])
        self.echoed = self.pipe is not None
        if got[:7] != [0xF0, 0x42, 0x30 + self.channel, 0, 1, self.model, reply]:
            raise SystemExit(f"an answer that is not ours: {bytes(got[:12]).hex()}")
        return dec(got[7:-1])


def size(link, select):
    """The file's size; 0 when the card has none."""
    status, _, _, code, total = struct.unpack_from("<5I", link.call(FILE_READ, struct.pack("<II", select, 0), R_FILE_READ))
    if status == 6:
        return 0
    if status:
        raise SystemExit(f"FILE READ: {STATUS.get(status, status)} (code {code:#x})")
    return total


def read_block(link, select, at, n):
    raw = link.call(FILE_READ, struct.pack("<II", select | at, n), R_FILE_READ)
    status, offset, length, crc, _ = struct.unpack_from("<5I", raw)
    data = raw[20:20 + length]
    if status or offset != at or length != n or zlib.crc32(data) != crc:
        raise SystemExit(f"FILE READ at {at}: {STATUS.get(status, status)}, {length} of {n} bytes")
    return data


def read_stream(link, select, at, n, count):
    """`count` blocks of `n` bytes from `at` in one request. Returns the blocks that came whole and in order, fewer when the line went
    quiet or an answer was wrong; the caller reads the rest block by block."""
    link.ahead(link.frame(FILE_READ_STREAM, struct.pack("<III", select | at, n, count)))
    blocks = []
    while len(blocks) < count:
        raw = link.reply(6.0 if not blocks else 2.0, R_FILE_READ)
        if raw is None:
            break
        status, offset, length, crc, _ = struct.unpack_from("<5I", raw)
        data = raw[20:20 + length]
        if status or offset != at + len(blocks) * n or length != n or zlib.crc32(data) != crc:
            break
        blocks.append(data)
    return blocks


def read(link, select, total):
    out = bytearray()
    while len(out) < total:
        whole = (total - len(out)) // link.block
        if link.pipeline and whole >= 2:
            blocks = read_stream(link, select, len(out), link.block, min(STREAM_MAX, whole))
            for data in blocks:
                out += data
            if len(blocks) < min(STREAM_MAX, whole):       # something went missing: let the line settle, then block by block
                link.pipeline = False
                time.sleep(0.5)
                while link.pipe[1](0.3) is not None:
                    pass
            continue
        out += read_block(link, select, len(out), min(link.block, total - len(out)))
    return bytes(out)


def write(link, select, data, block=2048):
    declared = None                      # the offset whose BEGIN was sent ahead and answered
    for at in range(0, len(data), block):
        chunk = data[at:at + block]
        crc = zlib.crc32(chunk)
        if declared != at:
            status = struct.unpack_from("<I", link.call(FILE_BEGIN, struct.pack("<3I", select | at, len(chunk), crc), R_FILE_BEGIN))[0]
            if status:
                raise SystemExit(f"FILE BEGIN at {at}: {STATUS.get(status, status)}")
        declared = None
        following = data[at + block:at + 2 * block]
        if link.pipeline and following:
            link.ahead(link.frame(DATA, chunk))
            link.ahead(link.frame(FILE_BEGIN, struct.pack("<3I", select | (at + block), len(following), zlib.crc32(following))))
            words = link.reply(12.0, R_DATA)
            ahead = link.reply(3.0, R_FILE_BEGIN) if words is not None else None
            if words is None:
                raise SystemExit(f"DATA at {at}: no answer")
            if ahead is not None and struct.unpack_from("<I", ahead)[0] == 0:
                declared = at + block
        else:
            words = link.call(DATA, chunk, R_DATA)
        status, _, _, back = struct.unpack_from("<4I", words)
        if status or back != crc:
            raise SystemExit(f"DATA at {at}: {STATUS.get(status, status)} (CRC word {back:#x})")
        if (at + len(chunk)) % (256 * 1024) < block:
            print(f"  written {at + len(chunk)} of {len(data)}", flush=True)


def put(link, select, data):
    """`data` onto the card, then read back whole and compared by size and SHA-256. For SYSTEM.VSB and ORIGINAL.BIN every failure on the
    way, Ctrl-C too, makes the file VOID before it goes on, so SOFTWARE UPDATE finds nothing to flash instead of a half file; when the line
    itself is gone that fails as well and the file stays short, which update-guard refuses by its size."""
    try:
        write(link, select, data)
        n = size(link, select)
        if n != len(data):
            raise SystemExit(f"read back: {n} bytes on the card, {len(data)} sent")
        if hashlib.sha256(read(link, select, n)).digest() != hashlib.sha256(data).digest():
            raise SystemExit("read back: the bytes on the card differ from the ones sent")
    except BaseException:
        if select in (0, ORIGINAL):
            try:
                write(link, select, VOID)
                print(f"made the file {len(VOID)} zero bytes: no update takes it")
            except BaseException:
                print("could not empty the file; it stays short, update-guard refuses it")
        raise


def collection_problem(data):
    if len(data) < 24 or struct.unpack_from("<I", data)[0] != FX_MAGIC:
        return "not an effect collection (no GFXA header)"
    if struct.unpack_from("<I", data, 8)[0] != len(data):
        return f"the header says {struct.unpack_from('<I', data, 8)[0]} bytes, the file has {len(data)}"
    if len(data) > FX_LIMIT:
        return f"{len(data)} bytes, the firmware takes at most {FX_LIMIT}"
    return None


def bench(link, select):
    """Read only. Seconds from the request to the whole answer for single reads of 1 to 32 KiB, and the rate of a stream of eight blocks."""
    total = size(link, select)
    if total < 64 * 1024:
        raise SystemExit(f"the file has {total} bytes; the measurement needs 64 KiB")
    for n in (1024, 4096, 8192, 16384, 32768):
        if n > link.block:
            continue
        times = []
        for k in range(6):
            t0 = time.monotonic()
            read_block(link, select, (k * n) % (total - n), n)
            times.append(time.monotonic() - t0)
        best, mean = min(times), sum(times) / len(times)
        print(f"single read {n:6d} bytes: best {best * 1000:7.1f} ms, mean {mean * 1000:7.1f} ms, {n / mean / 1024:7.1f} KiB/s")
    if link.pipeline:
        n = link.block
        t0 = time.monotonic()
        blocks = read_stream(link, select, 0, n, STREAM_MAX)
        took = time.monotonic() - t0
        print(f"stream of {len(blocks)} blocks of {n} bytes: {took * 1000:.0f} ms, {len(blocks) * n / took / 1024:.1f} KiB/s")
    else:
        print("INFO has no FLAG_PIPELINE: no stream to measure")


def main():
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("what", choices=("sizes", "get", "put", "bench"))
    p.add_argument("file", nargs="?")
    which = p.add_mutually_exclusive_group()
    which.add_argument("--original", action="store_true", help="ORIGINAL.BIN instead of SYSTEM.VSB")
    which.add_argument("--fx", action="store_true", help="KORG/blechtribe/Presets/e2sFx.all")
    a = p.parse_args()
    if a.what in ("get", "put") and not a.file:
        p.error("get and put need FILE")
    select = FX if a.fx else ORIGINAL if a.original else 0
    data = open(a.file, "rb").read() if a.what == "put" else None
    if a.what == "put" and select == 0 and len(data) != VSB_SIZE:
        raise SystemExit(f"{a.file}: {len(data)} bytes, a SYSTEM.VSB has {VSB_SIZE}")
    if a.what == "put" and a.fx and collection_problem(data):
        raise SystemExit(f"{a.file}: {collection_problem(data)}")
    link = Link(mido_ask(), mido_pipe())
    if a.what == "sizes":
        print("SYSTEM.VSB", size(link, 0), "ORIGINAL.BIN", size(link, ORIGINAL))
    elif a.what == "bench":
        bench(link, select)
    elif a.what == "get":
        n = size(link, select)
        open(a.file, "wb").write(read(link, select, n))
        print("read", n)
    else:
        if a.fx and not link.flags & FLAG_FX_WRITE:
            raise SystemExit(f"INFO flags {link.flags:#x}: this firmware cannot write e2sFx.all over USB")
        put(link, select, data)
        print("wrote", len(data), "and read it back equal")


if __name__ == "__main__":
    main()
