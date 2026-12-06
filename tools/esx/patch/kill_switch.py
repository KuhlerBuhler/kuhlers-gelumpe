# SPDX-License-Identifier: GPL-2.0-only
"""Builds the kill switch of the ESX-1's OS 1.02 (docs/esx-patcher.md, "Notschalter"): the patch that provides the kill
word every hook of a patch of the .BSS asks first.

The Electribe 2's firmware keeps EXIT held at power-on where every patch can read it. The ESX-1 has no EXIT key, and its
OS keeps no key of the power-on (docs/messungen/2026-12-06-esx-notschalter.md): its key init takes the keys held then as
the rest state of the key matrix, one byte per scan row at KEY_REST. So the system provides the flag. The OS's init calls
the key init through the literal pool word KEY_INIT_WORD, loaded only at KEY_INIT_LOAD, with `jsr @r2` behind it
(data/hooks-esx.mjs, chain start, stage key-init). This patch puts the address of its own code there: the code calls the
key init, then writes the kill word KILL_WORD, ARMED when KILL_KEY (STOP/CANCEL) was not held as the key init looked,
0 when it was. Nothing is kept: the next start without the key is armed again.

The polarity is fail-safe: a hook acts only when the kill word holds ARMED (kill_test). Without this patch the word keeps
the bytes of the .BSS, which are not ARMED (build_patch checks), so a set without the provider runs no hook. The word holds
ARMED or 0 from the stage key-init on; a hook that runs earlier sees the file's bytes and stays off. A later patch that
hooks declares the word with kill_share and starts every hook entry with kill_test.

    tools/emu/.venv/bin/python tools/esx/patch/kill_switch.py --bss ESX0102N.BSS [--out data/patches/kill-switch-esx.json]

Every address is a RAM address of the OS 1.02; the file offset in the .BSS is address - 0x0C080000 + 0x20.
"""

import argparse
import hashlib
import json
import struct
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "emu"))

import firmware  # noqa: E402
import ramdecl  # noqa: E402
import sh  # noqa: E402

HEADER = 0x20
BASE = 0x0C080000
SIZE = 0x200000
CONTENT_END = 0x0C0ED9F0          # the OS's code and data end here, its RAM begins (data/patch-ram-esx.mjs, CONTENT)
FREE_RUN = (0x0C1AA3B0, 0x0C27FFDC)   # the measured free run of the image (data/patch-ram-esx.mjs, FREE_RUNS)

PROVIDER = "kill-switch"
CODE_AT = 0x0C1AA400              # in the free run, not written at run time (docs/messungen/2026-12-06-esx-ram-frei.md)
CODE_END = 0x0C1AA440
KILL_WORD = CODE_END - 4          # the last word of the code area, never written by the patch's file change
ARMED = 0x4B534F4B                # the kill word's value when no key stopped the patches

KEY_INIT_WORD = 0x0C0CB69C        # the literal pool word the init calls the key init through
KEY_INIT_LOAD = 0x0C0CB60E        # mov.l @(disp,PC),r2 of that word, the only load of it; jsr @r2 follows
KEY_INIT = 0x0C0CA89A             # the key init: takes the held keys as the rest state of the matrix
KEY_REST_LOAD = 0x0C0CA90E        # the key init's mov.l of its table of the rest state
KEY_REST = 0x0C178694             # the table: one byte per scan row, bits 0-4 columns 0-4, bit 7 column 5, 0 = pressed
KILL_KEY = (9, 3)                 # STOP/CANCEL: scan row 9, column 3 (docs/messungen/2026-12-06-esx-notschalter.md)
COLUMN_BIT = {0: 0x01, 1: 0x02, 2: 0x04, 3: 0x08, 4: 0x10, 5: 0x80}
JSR_R2 = 0x420B


def source():
    row, column = KILL_KEY
    return f"""
.equ KEY_INIT, {KEY_INIT:#x}
.equ REST, {KEY_REST + row:#x}
.equ BIT, {COLUMN_BIT[column]:#x}
.equ KILL_WORD, {KILL_WORD:#x}
.equ ARMED, {ARMED:#x}

; replaces the key init in the init's pool word: the key init, then the kill word from the key's bit of the rest state.
; Clobbers r0 and r1, as a call may.
ks_init:
    sts.l   pr,@-r15
    mov.l   =KEY_INIT,r0
    jsr     @r0
    nop
    mov.l   =REST,r1
    mov.b   @r1,r0
    mov.l   =KILL_WORD,r1
    tst     #BIT,r0             ; T = 1: the bit is 0, the key was held as the key init looked
    bt/s    ks_store
    mov     #0,r0
    mov.l   =ARMED,r0
ks_store:
    mov.l   r0,@r1
    lds.l   @r15+,pr
    rts
    nop
.pool
"""


def kill_test(skip, scratch=("r0", "r1")):
    """The SH-3 source every hook entry of a later patch starts with: on to `skip` (the original code only) unless the
    kill word holds ARMED. Clobbers the two scratch registers and T."""
    a, b = scratch
    return f"""
    mov.l   ={KILL_WORD:#010x},{b}
    mov.l   @{b},{b}
    mov.l   ={ARMED:#010x},{a}
    cmp/eq  {a},{b}
    bf      {skip}
"""


def word_state(word):
    """What the kill word says, never its value: without this patch it holds the .BSS's own bytes (Korg's, kept out of
    every report). "armed" (ARMED), "held" (0: KILL_KEY was held as the key init looked) or "other" (the code did not
    write it); None stays None (no main loop, no word)."""
    return None if word is None else "armed" if word == ARMED else "held" if word == 0 else "other"


def kill_share(source_name):
    """The `shares` entry of a later patch that reads the kill word (src/hooks.mjs wants it of every patch that hooks)."""
    return ramdecl.share(KILL_WORD, 4, PROVIDER, "the kill word of the kill switch: hooks act only while it holds ARMED",
                         source_name)


def build_code():
    code = sh.assemble(source(), CODE_AT)
    return code.bytes, code.symbols


def file_offset(addr):
    return addr - BASE + HEADER


def sha(data):
    return hashlib.sha256(data).hexdigest()


def check_base(bss):
    """The places the patch relies on, as the OS 1.02 has them (docs/messungen/2026-12-06-esx-ausgleichswort.md, "Die
    Stelle des Start-Hakens"); SystemExit naming what differs."""
    try:
        part = firmware.read_part(bss, "BSS")
    except firmware.FirmwareError as error:
        raise SystemExit(str(error)) from None
    if part.version != "0102" or len(bss) != SIZE:
        raise SystemExit("this is not the OS 1.02 of the ESX-1 (2 MiB, version 1.02)")
    content = part.payload[:CONTENT_END - BASE]
    at = lambda addr: addr - BASE
    if struct.unpack_from(">I", content, at(KEY_INIT_WORD))[0] != KEY_INIT:
        raise SystemExit(f"{KEY_INIT_WORD:#010x} does not hold the key init in this .BSS")
    loads = [BASE + off for off in range(0, len(content) - 1, 2)
             if content[off] & 0xF0 == 0xD0 and ((BASE + off + 4) & ~3) + 4 * content[off + 1] == KEY_INIT_WORD]
    if loads != [KEY_INIT_LOAD] or content[at(KEY_INIT_LOAD)] != 0xD2:
        raise SystemExit(f"the pool word {KEY_INIT_WORD:#010x} is loaded at {[hex(x) for x in loads]}, not only into r2 at {KEY_INIT_LOAD:#010x}")
    if struct.unpack_from(">H", content, at(KEY_INIT_LOAD) + 2)[0] != JSR_R2:
        raise SystemExit(f"no jsr @r2 behind {KEY_INIT_LOAD:#010x}")
    if any(struct.unpack_from(">I", content, off)[0] == KEY_INIT_WORD for off in range(0, len(content) - 3, 4)):
        raise SystemExit(f"a word of the OS names the pool word {KEY_INIT_WORD:#010x}")
    if firmware.literal(content, at(KEY_REST_LOAD), KEY_REST_LOAD) != KEY_REST:
        raise SystemExit(f"the key init does not keep its rest state at {KEY_REST:#010x}")
    return part


def build_patch(bss):
    """The patch as a dict; `bss` is the user's .BSS, read for the hashes of the bytes the patch replaces."""
    check_base(bss)
    code, symbols = build_code()
    if not (FREE_RUN[0] <= CODE_AT and CODE_END <= FREE_RUN[1]):
        raise SystemExit(f"{CODE_AT:#x}..{CODE_END:#x} is not in the measured free run")
    if CODE_AT + len(code) > KILL_WORD:
        raise SystemExit(f"code is {len(code):#x} bytes, room for {KILL_WORD - CODE_AT:#x}")

    def was(addr, n):
        return bss[file_offset(addr):file_offset(addr) + n]

    if struct.unpack(">I", was(KILL_WORD, 4))[0] == ARMED:
        raise SystemExit(f"the .BSS holds ARMED at {KILL_WORD:#x}: without the provider hooks would act")
    key = "STOP/CANCEL"
    return {
        "format": "gelumpe-patch", "version": 1, "id": PROVIDER,
        "name": "Notschalter: STOP/CANCEL beim Einschalten",
        "builds": ["esx"],
        "changes": [
            {"file": file_offset(CODE_AT), "bytes": code.hex(), "expect": sha(was(CODE_AT, len(code))),
             "note": "kill switch: the key init, then the kill word from STOP/CANCEL's bit of the rest state"},
            {"file": file_offset(KEY_INIT_WORD), "bytes": struct.pack(">I", symbols["ks_init"]).hex(),
             "expect": sha(was(KEY_INIT_WORD, 4)), "note": "the init calls ks_init instead of the key init"},
        ],
        "hooks": [
            {"site": f"0x{KEY_INIT_WORD:08X}", "kind": "literal", "chain": "start", "position": "after", "swallow": False,
             "note": f"the key init runs, then the kill word: ARMED, or 0 with {key} held at power-on"},
        ],
        "startPhase": [
            {"file": file_offset(KEY_INIT_WORD), "length": 4,
             "why": "the init loads the key init's address from this pool word and now calls ks_init"},
            {"file": file_offset(CODE_AT), "length": len(code),
             "why": "ks_init runs with that call, before the main loop: the key init, then the kill word"},
        ],
        "ram": [ramdecl.area(KILL_WORD, 4, f"the kill word: ARMED when {key} was not held as the key init looked, 0 when it was",
                             "tools/esx/patch/kill_switch.py:KILL_WORD")],
    }


def main():
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--bss", required=True, type=Path, help="the own OS of the ESX-1 (.BSS, 1.02)")
    p.add_argument("--out", type=Path)
    a = p.parse_args()
    text = json.dumps(build_patch(a.bss.read_bytes()), indent=1) + "\n"
    if a.out:
        a.out.write_text(text, encoding="utf-8", newline="\n")
    else:
        sys.stdout.write(text)


if __name__ == "__main__":
    main()
