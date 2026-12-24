# SPDX-License-Identifier: GPL-2.0-only
"""Emulator cases of CARD, the SysEx command for the whole SD card (tools/patch/card_files.py): folders listed, files read, written through
the upload file, renamed and deleted, folders made. The card's image is read with tools/emu/fat32.py after every step and its structure
checked, what the command refuses is compared byte for byte.

    PYTHONPATH=tools/emu:tools/patch tools/emu/.venv/bin/python tools/emu/card_file_cases.py --vsb PATCHED.VSB [--only N]
"""

import argparse
import json
import random
import struct
import zlib
from pathlib import Path

import blech_sysex as spec
import card_files as cf
import cardstore
import fat32
import lifetime
import parallel
import synthaddr
import sysex_cases
from sdcard import MemoryMedium, SDCard
from splash_cases import Dev
from sysex_cases import Link, frame

IMAGE = 0xC0000000
SIZE = 64 * 1024 * 1024
OK, REFUSED, RANGE, VERIFY, FILE, BUSY = 0, 2, 3, 5, 6, 7
NO_FILE, NO_PATH, BAD_NAME, DENIED, EXISTS = 4, 5, 6, 7, 8         # FatFs results
BLOCK = 2048
STAMP = (((2026 - 1980) << 9 | 12 << 5 | 24) | (13 << 11 | 37 << 5 | 21) << 16)       # 24.12.2026 13:37:42


def entry(name, ok, detail):
    return {"id": f"cardfiles:{name}", "ok": bool(ok), "detail": str(detail)}


def has_hooks(payload):
    code = bytes(payload[cf.CARD_AT - IMAGE:cf.CARD_END - IMAGE])
    return b"SD:" + cf.UPLOAD.encode() in code


def pattern(size, seed):
    return random.Random(seed).randbytes(size)


class Card:
    """A device with a card and the computer's side of CARD."""

    def __init__(self, payload, flash, files=(), folders=(), card=True, held=0, prepare=None):
        sysex_cases.MODEL = 0x23 if synthaddr.is_synth(payload) else 0x24
        self.dev = Dev(payload, flash, held)
        self.m = self.dev.m
        if card:
            self.insert(dict(files), folders, prepare)
        self.dev.run(1.0)
        self.link = Link(self.dev)
        self.link.find_channel()

    def insert(self, files=None, folders=(), prepare=None):
        img = fat32.format_image(SIZE)
        vol = fat32.Volume(img)
        for name in folders:
            vol.mkdir(name)
        for name, data in (files or {}).items():
            vol.write(name, data)
        if prepare:
            prepare(vol)
        vol.close()
        self.m.insert_card(SDCard(MemoryMedium(bytearray(img))))

    # ---- the card as a computer sees it
    def volume(self):
        return fat32.Volume(self.m.mmc.card.medium.data)

    def file(self, path):
        try:
            return self.volume().read(path)
        except fat32.FatError:
            return None

    def folder(self, path=""):
        """The folder's entries as LIST has to give them: name bytes -> (size, folder)."""
        vol = self.volume()
        out = {}
        for e in vol.entries(vol._walk_dirs(vol.parts(path))):
            try:
                name = e.name.encode("cp932")
            except UnicodeEncodeError:
                name = vol._short_text(e.short).encode("latin1")
            out[name] = (0 if e.is_dir else e.size, e.is_dir)
        return out

    def problems(self):
        return self.volume().check()

    # ---- the commands
    def request(self, op, path="", a=0, b=0, c=0, more=b""):
        text = path if isinstance(path, bytes) else path.encode("cp932")
        return struct.pack("<4I", op, a, b, c) + (text + b"\0" + more).ljust(cf.CARD_TEXT, b"\0")[:cf.CARD_TEXT]

    def ask(self, op, path="", a=0, b=0, c=0, more=b"", reply=cf.REPLY_CARD, wait=60.0):
        r, _ = self.link.ask(cf.FUNC_CARD, self.request(op, path, a, b, c, more), reply=reply, wait=wait)
        return r and r["words"]

    def does(self, op, path="", a=0, b=0, c=0, more=b""):
        """(status, FatFs result) of an operation that changes the card."""
        w = self.ask(op, path, a, b, c, more)
        return w and (struct.unpack_from("<I", w)[0], struct.unpack_from("<I", w, 12)[0])

    def page(self, path, first=0):
        w = self.ask(cf.OP_LIST, path, first)
        if not w:
            return None
        status, following, size, crc, _ = struct.unpack_from("<5I", w)
        if status != OK:
            return {"status": status, "result": crc}
        body, rows, at = w[20:20 + size], [], 0
        while at < len(body):
            length, when = struct.unpack_from("<II", body, at)
            end = body.index(b"\0", at + 9)
            rows.append((body[at + 9:end], length, bool(body[at + 8] & 0x10), when))
            at = (end + 4) & ~3
        return {"status": OK, "next": following, "rows": rows, "whole": len(body) == size and zlib.crc32(body) == crc}

    def list(self, path=""):
        """Every page of a folder: name bytes -> (size, folder), the number of pages, all whole."""
        rows, pages, first, whole = [], 0, 0, True
        while first != cf.LIST_END:
            p = self.page(path, first)
            if not p or p["status"] != OK or pages > 20:
                return p, pages, False
            rows += p["rows"]
            whole = whole and p["whole"]
            first = p["next"]
            pages += 1
        return {n: (s, d) for n, s, d, _ in rows}, pages, whole and len({r[0] for r in rows}) == len(rows)

    def same_list(self, path=""):
        got, pages, whole = self.list(path)
        want = self.folder(path)
        return whole and got == want, pages, len(want)

    def read(self, path, offset, length, blocks=1):
        """Every answer of one READ."""
        self.link.send(frame(self.link.channel, cf.FUNC_CARD, self.request(cf.OP_READ, path, offset, length, blocks)))
        out = []
        while len(out) < max(blocks, 1):       # a refused request answers once
            r = self.link.next_reply(wait=30.0)
            if not r:
                break
            if r[0] != cf.REPLY_CARD:
                continue
            status, at, size, crc, total = struct.unpack_from("<5I", r[1])
            data = r[1][20:20 + size]
            out.append({"status": status, "offset": at, "data": data, "size": total, "result": crc, "whole": len(data) == size and zlib.crc32(data) == crc})
            if status != OK or size < length:
                break
        return out

    def begin(self, name, offset, length, crc=0):
        w = self.ask(cf.OP_BEGIN, name, offset, length, crc, reply=spec.REPLY_FBEGIN)
        return w and struct.unpack_from("<3I", w)

    def block(self, name, offset, data):
        """One block into the upload file: (status, FatFs result) of the first answer that is not ok, or of the last."""
        b = self.begin(name, offset, len(data), zlib.crc32(data))
        if not b or b[0] != OK or not data:
            return b and (b[0], b[2] if b[0] == FILE else 0)
        r, _ = self.link.ask(spec.FUNC_DATA, data, wait=60.0)
        if not r:
            return None
        status, _, _, crc = struct.unpack_from("<4I", r["words"])
        return status, crc if status != OK else 0

    def upload(self, name, data, count=None):
        for i, at in enumerate(range(0, max(len(data), 1), BLOCK)):
            if i == count:
                break
            r = self.block(name, at, data[at:at + BLOCK])
            if not r or r[0] != OK:
                return r
        return OK, 0

    def put(self, path, data, replace=False, when=0):
        r = self.upload(path.rsplit("/", 1)[-1], data)
        if not r or r[0] != OK:
            return r
        return self.does(cf.OP_COMMIT, path, len(data), when, int(replace))

    def space(self):
        w = self.ask(cf.OP_SPACE)
        return w and struct.unpack_from("<5I", w)

    def alive(self):
        info = self.link.info()
        return info and info["status"] == OK and not self.m.asserts


def case_list(payload, flash):
    """Folders of the card: every entry with its size, long and foreign names, a folder of several answers, paths written in other ways,
    and every path the command has to refuse."""
    many = {f"Takes/Recording number {i:03d} of the day.wav": bytes(i % 7) for i in range(230)}
    d = Card(payload, flash, {"readme.txt": b"hello", "Long file name with spaces (1).wav": bytes(1234), "Größe.txt": b"x", "日本語 ソ.txt": b"jp",
                              "KORG/blechtribe/Plugin/a.blech": b"abc", **many}, ("Empty folder",))
    info = d.link.info()
    out = [entry("flag", info and info["flags"] & spec.FLAG_CARD, f"INFO flags {info and hex(info['flags'])}")]
    root, _, n = d.same_list("")
    out.append(entry("list_root", root and n >= 7, f"{n} entries, all with their name, size and kind: {d.list('')[0]}"))
    sub, _, n = d.same_list("KORG/blechtribe")
    empty, _, none = d.same_list("Empty folder")
    out.append(entry("list_folder", sub and n and empty and none == 0, f"KORG/blechtribe {n} entries as on the card {sub}, an empty folder has {none} ({empty})"))
    big, pages, n = d.same_list("Takes")
    out.append(entry("list_pages", big and pages > 1 and n == 230, f"{n} files in {pages} answers, none twice, none missing: {big}"))
    takes = d.list("Takes")[0]
    other_case = d.list("takes")[0] == takes
    meant = {"/Takes": "Takes", "Takes/": "Takes", "/Takes/": "Takes", "KORG//blechtribe": "KORG/blechtribe"}
    slashes = {p: struct.unpack_from("<4I", d.ask(cf.OP_LIST, p)) for p in meant}
    strict = all(w[0] in (FILE, RANGE) or d.list(p)[0] == d.list(meant[p])[0] for p, w in slashes.items())
    out.append(entry("list_paths", other_case and strict, f"names in other letters {other_case}; a slash too many is refused or changes nothing: {slashes}"))
    gone, afile, past = d.page("Nothing"), d.page("readme.txt"), d.page("Takes", 5000)
    out.append(entry("list_missing", gone["status"] == FILE and gone["result"] in (NO_FILE, NO_PATH) and afile["status"] == FILE and afile["result"] == NO_PATH
                     and past["status"] == OK and past["next"] == cf.LIST_END and not past["rows"],
                     f"no such folder {gone}, a file {afile}, an entry past the end {past}"))
    bad = [b"..", b".", b"KORG/..", b"KORG/../KORG", b"a:b", b"0:", b"KORG\\System", b"a\nb", b"a*", b"a?", b'a"', b"a|b", b"a<b", b"a>b", b"\x7f",
           b"   ", b". .", b"\x83", b"\x83\x10", b"A" * cf.CARD_TEXT, b"A/" * (cf.CARD_TEXT // 2)]
    statuses = [(p[:14], struct.unpack_from("<I", d.ask(cf.OP_LIST, p) or b"\xff" * 4)[0]) for p in bad]
    unknown = d.ask(8, "KORG")
    out.append(entry("bad_paths", all(s == RANGE for _, s in statuses) and struct.unpack_from("<I", unknown)[0] == RANGE,
                     f"{statuses}, an operation that is none {unknown and struct.unpack_from('<I', unknown)[0]}"))
    short, _ = d.link.ask(cf.FUNC_CARD, struct.pack("<4I", cf.OP_LIST, 0, 0, 0) + b"KORG\0", reply=cf.REPLY_CARD, wait=2.0)
    again, _, _ = d.same_list("")
    out.append(entry("short_request", short is None and again and d.alive(), f"a request that is cut short gets {short}, the next one is answered: {again}"))
    return out


def case_read(payload, flash):
    """Files anywhere on the card, in blocks and as a stream of blocks, to their last byte."""
    data = pattern(20000, 1)
    d = Card(payload, flash, {"Takes/one.wav": data, "empty.bin": b"", "日本.bin": data[:100]})
    blocks = d.read("Takes/one.wav", 0, 3000, 7)
    whole = b"".join(b["data"] for b in blocks)
    out = [entry("read_stream", whole == data and len(blocks) == 7 and all(b["whole"] and b["size"] == len(data) for b in blocks) and [b["offset"] for b in blocks] == list(range(0, 21000, 3000)),
                 f"{len(blocks)} answers to one request, {len(whole)} of {len(data)} bytes, equal {whole == data}")]
    middle, end, past = d.read("Takes/one.wav", 777, 5), d.read("Takes/one.wav", len(data) - 10, 4096, 8), d.read("Takes/one.wav", len(data), 4096, 8)
    empty, foreign = d.read("empty.bin", 0, 4096, 8), d.read("日本.bin", 0, 4096)
    asked = d.read("Takes/one.wav", 0, 0)       # how the app asks for the size
    out.append(entry("read_edges", middle[0]["data"] == data[777:782] and len(end) == 1 and end[0]["data"] == data[-10:] and len(past) == 1 and past[0]["status"] == OK
                     and not past[0]["data"] and len(empty) == 1 and empty[0]["status"] == OK and empty[0]["size"] == 0 and foreign[0]["data"] == data[:100]
                     and (asked[0]["status"], asked[0]["size"], asked[0]["data"]) == (OK, len(data), b""),
                     "5 bytes in the middle, the last 10, none at the end, none asked for, an empty file, a Japanese name"))
    missing = [d.read(p, 0, 64)[0] for p in ("Takes/two.wav", "No/one.wav", "Takes", "")]
    out.append(entry("read_missing", all(r["status"] == FILE and r["result"] in (NO_FILE, NO_PATH, BAD_NAME) and not r["data"] for r in missing),
                     f"no file, no folder, a folder, the root: {[(r['status'], r['result']) for r in missing]}"))
    limits = [d.read("Takes/one.wav", *a)[0]["status"] for a in ((0, spec.MAX_BLOCK + 1), (0, 64, 0), (0, 64, 9), (0xFFFFFFF0, 64, 1))]
    out.append(entry("read_limits", limits == [RANGE] * 4 and d.file("Takes/one.wav") == data and not d.problems() and d.alive(),
                     f"a block too large, no blocks, nine blocks, past 4 GiB: {limits}"))
    return out


def case_write(payload, flash):
    """A file written into any folder, over another one only when asked, and never half a file under a real name."""
    old, new = pattern(5000, 2), pattern(7001, 3)
    d = Card(payload, flash, {"Sets/old.txt": old, "keep.bin": old}, ("Sets/Sub",))
    free = d.volume().free
    made = d.put("Sets/Sub/A new file with a long name.txt", new, when=STAMP)
    path = "Sets/Sub/A new file with a long name.txt"
    rows = d.page("Sets/Sub")["rows"]
    out = [entry("write_new", made == (OK, 0) and d.file(path) == new and rows and rows[0][3] == STAMP and d.file(cf.UPLOAD) is None and not d.problems(),
                 f"COMMIT {made}, the file equals {d.file(path) == new}, its date {rows and hex(rows[0][3])}, the upload file is gone, card {d.problems()}")]
    refused = d.put("Sets/old.txt", new)
    kept = d.file("Sets/old.txt") == old and d.file(cf.UPLOAD) == new
    over = d.does(cf.OP_COMMIT, "sets/OLD.TXT", len(new), 0, 1)
    out.append(entry("write_over", refused == (FILE, EXISTS) and kept and over == (OK, 0) and d.file("Sets/old.txt") == new and not d.problems(),
                     f"without leave {refused}, both files still there {kept}; with it {over}, the file is the new one, card {d.problems()}"))
    d.upload("old.txt", pattern(9000, 4), count=2)
    half = d.file("Sets/old.txt") == new and len(d.file(cf.UPLOAD) or b"") == 2 * BLOCK
    wrong = d.does(cf.OP_COMMIT, "Sets/old.txt", 9000, 0, 1)
    out.append(entry("write_stopped", half and wrong[0] == VERIFY and d.file("Sets/old.txt") == new and not d.problems(),
                     f"a transfer that stops after two blocks: the file on the card is the old one {half}; COMMIT of it {wrong}"))
    again, gone = d.put("Sets/old.txt", old, True), d.does(cf.OP_DELETE, cf.UPLOAD)
    out.append(entry("write_after_stop", again == (OK, 0) and d.file("Sets/old.txt") == old and gone == (FILE, NO_FILE) and not d.problems(),
                     f"the next transfer {again}; nothing left behind, DELETE of the upload file says {gone}"))
    bad = d.begin("x", 0, 100, 123)
    r, _ = d.link.ask(spec.FUNC_DATA, bytes(100))
    crc = struct.unpack_from("<I", r["words"])[0]
    empty, reused = d.put("Sets/empty.txt", b""), d.put("Sets/empty.txt", b"now with text", True)
    back = d.put("Sets/empty.txt", b"", True)
    out.append(entry("write_empty", bad[0] == OK and crc == 1 and (empty, reused, back) == ((OK, 0),) * 3 and d.file("Sets/empty.txt") == b"" and not d.problems(),
                     f"a block with a wrong CRC {crc}; an empty file {empty}, text into it {reused}, empty again {back}, card {d.problems()}"))
    d.upload("x", b"abc")
    wrongs = {p: d.does(cf.OP_COMMIT, p, 3, 0, 1) for p in ("Nowhere/x.txt", "Sets/Sub", "", cf.UPLOAD, "keep.bin/x")}
    d.does(cf.OP_DELETE, cf.UPLOAD)
    out.append(entry("write_wrong_places", all(w[0] == FILE and w[1] for w in wrongs.values()) and d.file("keep.bin") == old and not d.problems(), f"COMMIT to {wrongs}"))
    for p in (path, "Sets/empty.txt"):
        d.does(cf.OP_DELETE, p)
    now = d.volume().free
    out.append(entry("write_leaves_no_room_lost", now >= free - 40 and not d.problems() and d.alive(),
                     f"free clusters before {free}, now {now}; no cluster lost, card {d.problems()}"))
    return out


def case_change(payload, flash):
    """Names changed, files and folders deleted, folders made, and what stays refused: the sample file and the folders on the way to it."""
    folder = cardstore.card_folder(bytes(payload))
    sample = f"KORG/{folder}/Sample/e2sSample.all"
    one = pattern(3000, 5)
    d = Card(payload, flash, {"Docs/one.txt": one, "Docs/two.txt": b"two", "Docs/Deep/three.txt": b"3", sample: pattern(5000, 6)})
    before = d.file(sample)
    named = [d.does(cf.OP_RENAME, "Docs/one.txt", more=b"A much longer name.txt\0"), d.does(cf.OP_RENAME, "Docs/A much longer name.txt", more=b"a MUCH longer name.TXT\0"),
             d.does(cf.OP_RENAME, "Docs/Deep", more=b"Deeper\0")]
    names = d.folder("Docs")
    out = [entry("rename", named == [(OK, 0)] * 3 and set(names) == {b"a MUCH longer name.TXT", b"two.txt", b"Deeper"} and d.file("Docs/a MUCH longer name.TXT") == one
                 and d.file("Docs/Deeper/three.txt") == b"3" and not d.problems(), f"longer, only the case, a folder: {named}, the folder now {names}, card {d.problems()}")]
    refused = {n: d.does(cf.OP_RENAME, "Docs/two.txt", more=n + b"\0") for n in (b"a much longer name.txt", b"x/y", b"", b"..", b"a:b", b"Deeper")}
    missing = d.does(cf.OP_RENAME, "Docs/none.txt", more=b"some.txt\0")
    out.append(entry("rename_refused", refused[b"a much longer name.txt"] == (FILE, EXISTS) and refused[b"Deeper"] == (FILE, EXISTS) and missing == (FILE, NO_FILE)
                     and all(refused[n][0] == RANGE for n in (b"x/y", b"", b"..", b"a:b")) and d.folder("Docs") == names and not d.problems(), f"{refused}, no such file {missing}"))
    made = [d.does(cf.OP_MKDIR, "Docs/New folder"), d.does(cf.OP_MKDIR, "Docs/New folder/Below"), d.does(cf.OP_MKDIR, "Docs/New folder"), d.does(cf.OP_MKDIR, "No/where")]
    out.append(entry("make_folder", made[:2] == [(OK, 0)] * 2 and made[2] == (FILE, EXISTS) and made[3][0] == FILE and d.folder("Docs/New folder") == {b"Below": (0, True)} and not d.problems(),
                     f"new, inside it, once more, in a folder that is not there: {made}"))
    gone = [d.does(cf.OP_DELETE, p) for p in ("Docs/two.txt", "Docs/New folder", "Docs/New folder/Below", "Docs/New folder", "Docs/two.txt", "")]
    out.append(entry("delete", gone[0] == (OK, 0) and gone[1] == (FILE, DENIED) and gone[2:4] == [(OK, 0)] * 2 and gone[4] == (FILE, NO_FILE) and gone[5][0] == FILE
                     and set(d.folder("Docs")) == {b"a MUCH longer name.TXT", b"Deeper"} and not d.problems(),
                     f"a file, a folder with something in it, the empty ones, the file again, the root: {gone}, card {d.problems()}"))
    d.upload("e2sSample.all", b"abc")
    guarded = {f"commit {sample}": d.does(cf.OP_COMMIT, sample, 3, 0, 1)}
    short = next(d.volume()._short_text(e.short) for e in d.volume().entries(d.volume()._walk_dirs(d.volume().parts(f"KORG/{folder}/Sample"))) if e.name == "e2sSample.all")
    for p in (sample, f"KORG/{folder}/Sample/{short}", sample.upper(), f"KORG/{folder}/Sample", f"KORG/{folder}", "KORG"):
        guarded[f"delete {p}"], guarded[f"rename {p}"] = d.does(cf.OP_DELETE, p), d.does(cf.OP_RENAME, p, more=b"x\0")
    beside = d.does(cf.OP_MKDIR, f"KORG/{folder}/Sample/Mine"), d.does(cf.OP_DELETE, f"KORG/{folder}/Sample/Mine")
    out.append(entry("sample_file_guarded", all(g[0] == REFUSED for g in guarded.values()) and beside == ((OK, 0),) * 2 and d.file(sample) == before and not d.problems(),
                     f"{guarded}; a folder beside it made and deleted {beside}; the file unchanged {d.file(sample) == before}"))
    mark = 0 if synthaddr.is_synth(payload) else struct.unpack("<I", bytes(d.m.uc.mem_read(cf.SWAP_AUX + 172, 4)))[0]
    keep = bytes(d.m.uc.mem_read(cf.RECORDING, 8))
    d.m.uc.mem_write(cf.RECORDING, struct.pack("<II", cf.RECORDING_MAGIC, 1))
    busy = [d.begin("x", 0, 3)[0]] + [d.does(op, "Docs/Deeper", 3, more=b"x\0")[0] for op in (cf.OP_COMMIT, cf.OP_RENAME, cf.OP_DELETE, cf.OP_MKDIR)]
    listed, _, _ = d.same_list("Docs")
    d.m.uc.mem_write(cf.RECORDING, keep)
    out.append(entry("busy_while_recording", busy == [BUSY] * 5 and listed and d.does(cf.OP_MKDIR, "After") == (OK, 0) and mark == 0 and d.alive(),
                     f"a take runs: BEGIN, COMMIT, RENAME, DELETE, MKDIR {busy}, LIST works {listed}; the card's mark is free ({mark:#x})"))
    return out


def case_full(payload, flash):
    """A card without room: the transfer says so, nothing on the card changes, and a folder that cannot grow gives the upload's room back."""
    def fill(vol):
        for i in range(14):                                         # with "." and "..": the folder's one cluster is full
            vol.write(f"Full/F{i:02d}.TXT", b"x")
        vol.write("KORG/blechtribe/Plugin/keep.txt", b"x")
        vol.write("ballast.bin", bytes((vol.free - 60) * vol.csz))
    d = Card(payload, flash, {"target.txt": b"old"}, prepare=fill)
    vol = d.volume()
    cluster, start, space = vol.csz, vol.free, d.space()
    out = [entry("space", space[0] == OK and space[2] in (start, 0xFFFFFFFF) and space[3] * 512 == cluster and space[4] == vol.clusters,
                 f"SPACE {space}, on the card {start} free of {vol.clusters}, {cluster} bytes each")]
    full = d.upload("target.txt", bytes((start + 4) * cluster))
    kept = d.file("target.txt") == b"old"
    gone = d.does(cf.OP_DELETE, cf.UPLOAD)
    out.append(entry("full_transfer", full and full[0] == FILE and full[1] == spec.FR_SHORT and kept and gone == (OK, 0) and d.volume().free == start and not d.problems(),
                     f"more bytes than room: {full}, the file unchanged {kept}, room back after DELETE of the upload file {d.volume().free} of {start}, card {d.problems()}"))
    d.upload("rest.bin", bytes((start - 1) * cluster))
    d.does(cf.OP_COMMIT, "rest.bin", (start - 1) * cluster)
    one = d.volume().free
    small = d.upload("new.txt", b"y" * 10)
    none = d.volume().free
    denied = d.does(cf.OP_COMMIT, "Full/A name that needs more entries.txt", 10)
    back = d.volume().free
    renamed = d.does(cf.OP_RENAME, "Full/F00.TXT", more=b"A name that needs more entries.txt\0") if back == 0 else None
    out.append(entry("full_folder", small == (OK, 0) and denied[0] == FILE and denied[1] and back == none + 1 and len(d.folder("Full")) == 14 and d.file(cf.UPLOAD) is None and not d.problems(),
                     f"free {one}, after the upload {none}; the folder cannot grow: {denied}, free again {back}, rename {renamed}, card {d.problems()}"))
    over = d.put("target.txt", b"new", True)
    out.append(entry("full_replace", over == (OK, 0) and d.file("target.txt") == b"new" and not d.problems() and d.alive(), f"a file replaced with one cluster free: {over}"))
    return out


def case_no_card(payload, flash):
    """No card: every operation says so; a card put in later works; with EXIT held at power-on nothing answers."""
    d = Card(payload, flash, card=False)
    page, read, space, begin = d.page(""), d.read("a", 0, 64)[0], d.space(), d.block("a", 0, b"abc")
    rest = [d.does(op, "a", 3, more=b"b\0") for op in (cf.OP_COMMIT, cf.OP_RENAME, cf.OP_DELETE, cf.OP_MKDIR)]
    out = [entry("no_card", page["status"] == FILE and page["result"] and read["status"] == FILE and space[0] == FILE and begin[0] == FILE and all(r[0] == FILE and r[1] for r in rest) and d.alive(),
                 f"LIST {page}, READ {read['status']}/{read['result']}, SPACE {space}, a block {begin}, COMMIT, RENAME, DELETE, MKDIR {rest}")]
    d.insert({"Late/a.txt": b"a"})
    d.dev.run(1.5)
    late, _, n = d.same_list("Late")
    put = d.put("Late/b.txt", b"b")
    out.append(entry("card_later", late and n == 1 and put == (OK, 0) and d.file("Late/b.txt") == b"b" and not d.problems() and d.alive(), f"put in after the start: listed {late}, written {put}"))
    silent = Card(payload, flash, {"a.txt": b"a"}, held=sysex_cases.KILL)
    r, _ = silent.link.ask(cf.FUNC_CARD, silent.request(cf.OP_LIST), reply=cf.REPLY_CARD, wait=2.0)
    out.append(entry("kill_switch", r is None, "with EXIT held at power-on LIST gets no answer"))
    return out


GROUPS = (case_list, case_read, case_write, case_change, case_full, case_no_card)


def group_entries(payload, flash, i):
    try:
        return GROUPS[i](payload, flash)
    finally:
        sysex_cases.MODEL = 0x24


def cases_task(i):
    """group_entries in a worker (parallel.py)."""
    return group_entries(parallel.shared["payload"], parallel.shared["flash"], i)


def cases(payload, flash=None):
    return [e for i in range(len(GROUPS)) for e in group_entries(payload, flash, i)]


def main():
    lifetime.load_gate()
    lifetime.exit_with_parent()
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--vsb", required=True, type=Path)
    p.add_argument("--only", type=int)
    a = p.parse_args()
    raw = a.vsb.read_bytes()
    payload = raw[0x100:] if len(raw) == 0x200100 else raw
    if not has_hooks(payload):
        raise SystemExit("this copy does not carry CARD")
    found = group_entries(payload, None, a.only) if a.only is not None else cases(payload)
    print(json.dumps(found, indent=1, ensure_ascii=False))
    raise SystemExit(0 if all(e["ok"] for e in found) else 1)


if __name__ == "__main__":
    main()
