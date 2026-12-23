# SPDX-License-Identifier: GPL-2.0-or-later
"""Builds the dsp-sender patch: Korg's DSP host-port sender in fewer instructions, with the same bus accesses
(docs/messungen/2026-11-29-dsp-sender.md).

Korg's sender 0xC00146B4 (r0 the host port's data register, EMIFA CS2 0x60000000; r1 the DSP address; r2 the source;
r3 the number of halfwords; [sp] the stride) is compiled without optimisation: every value goes over the stack and
every poll of the ready line runs through four calls. It takes about a fifth of the ARM's time while a pattern plays
(measured on the device). Its accesses, in order:

- W1: the ready test 0xC00145F0 (GPIO bank 6 bit 1, IN_DATA67 0x01E26098) until the line is high,
- W2: the status register (data register + 2) until bit 0x80,
- the descriptor: 0xAB, address bits 0-15, address bits 16-31, halfwords, stride, 0, 0, to the status register,
- W3: the status register until bit 0, or else the ready test until the line is low,
- per block of 16 halfwords (the last one shorter): W4, the ready test until the line is low, then the block, one
  strh per halfword to the data register.

ds_send does the same reads and writes in the same order, with the values in registers. It is entered from the second
instruction of Korg's sender (after its push {fp, lr}), so a hook on the first one (sample-swap's PCM range guard)
still runs before it, and returns what Korg's sender returns (r0 1, r1 the address, r2 the last block's size, r3 0, r12
and lr as Korg leaves them). It also leaves the stack below the entry sp as Korg's sender leaves it, slot for slot:
callers read uninitialised locals from there, and the DSP gets some of them as padding. A call without halfwords (none
seen, the wrapper 0xC0014CE8 rounds up to 16) runs Korg's sender.

Sample swap (the red builds) hooks the five polls inside Korg's sender (native_scope_gpio, native_scope_control in
tools/patch/native_dsp_scope.py): each one calls native_scope_tick, which can end a stuck sample transfer, then does
the poll. ds_send calls the same native_scope_tick before every poll, at the same points. Which of the two the image
holds it reads from the five poll sites at every call: Korg's words, or sample swap's words of the release this patch
was built against. With other words there, or EXIT held at power-on (docs/patcher.md, "Notschalter"), it runs Korg's
sender as it is. Nothing is written to the flash.

    python3 tools/patch/dsp_sender.py --vsb SYSTEM.VSB [--build synth] [--out data/patches/dsp-sender.json]
"""

import argparse
import hashlib
import json
import struct
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

import arm  # noqa: E402
import synthaddr  # noqa: E402

ROOT = Path(getattr(sys, "_MEIPASS", "") or Path(__file__).resolve().parents[2])   # the app's frozen service unpacks its data files here
HEADER = 0x100
RAM = 0xC0000000
VSB_SIZE = 0x200100

CODE_AT = 0xC01DC000            # FF in all three builds, in the 128 KiB kept for code (docs/patcher.md), in front of the power-off animation (power_off.py:PLAY_AT)
CODE_END = 0xC01DC300

SENDER = 0xC00146B4             # Korg's sender: push {fp, lr}
SITE = 0xC00146B8               # add fp, sp, #4: the hook, b ds_send
SITE_WAS = 0xE28DB004
BODY = 0xC00146BC               # the rest of Korg's sender, where ds_send hands over when it does not run
READY = 0xC00145F0              # Korg's ready test: 0 when GPIO bank 6 bit 1 is high, else 1
W1_GPIO = 0xC00146F8            # bl READY in W1
W2_CONTROL = 0xC0014710         # ldrh r3, [r3] in W2
W3_GPIO = 0xC00147A8            # bl READY in W3
W3_CONTROL = 0xC00147C0         # ldrh r3, [r3] in W3
W4_GPIO = 0xC0014810            # bl READY in W4
LDRH_R3 = 0xE1D330B0            # ldrh r3, [r3]
PANEL = 0xC033E6F8              # pointer to the panel object, +0x18 held keys
KILL_SWITCH = 0x2000            # EXIT held at power-on (bit 13)
GPIO = 0x01E26000               # GPIO banks; IN_DATA67 holds bank 6 in its low half
IN_DATA67 = 0x98
GPIO_OBJECT = 0xC031BB20      # what 0xC001198C returns (its literal, inside SPAN_SUMS), left at E-0x54

# Korg's code the patch relies on, the same function in every build: the port helpers, the ready test and the sender
# (0xC0014558..0xC001488C), and the three calls behind the ready test (the GPIO object, the base 0x01E26000, the read of
# IN_DATA67 bit 1). Only their sha256 sums are here, per build.
SPAN_PLACES = (0xC0014558, 0xC001198C, 0xC0016568, 0xC001716C)
SPAN_SIZES = (0x334, 0x20, 0x30, 0x3C)
SPAN_SUMS = {
    "hacktribe": ("320d11797f6feb56672f9bf51116daec964649da12bb3a7e72a9e19a9dfac842",
                  "b6c2ba8f414814e3e10cf94dd50e0778f70b3cddd426e1606ba675d4d03a6f2d",
                  "005434bdd9312e80c8bc67e3175679c878f42edde0e97ef9d95f714479d70d2e",
                  "62eee3dea1dad849068bdf77d817f9f882031a797195b3bb9b358637b1461c49"),
    "synth": ("ab4a92cdf577bc6eecf4b79b83534c27a5831ad68b1601c43146558937a48790",
              "b6c2ba8f414814e3e10cf94dd50e0778f70b3cddd426e1606ba675d4d03a6f2d",
              "005434bdd9312e80c8bc67e3175679c878f42edde0e97ef9d95f714479d70d2e",
              "62eee3dea1dad849068bdf77d817f9f882031a797195b3bb9b358637b1461c49"),
}

FIRMWARE_PLACES = ["SENDER", "SITE", "BODY", "READY", "W1_GPIO", "W2_CONTROL", "W3_GPIO", "W3_CONTROL", "W4_GPIO", "PANEL"]
SAMPLE_SWAP = ROOT / "data" / "patches" / "sample-swap.json"
PUSH_SCRATCH = 0xE92D500F       # push {r0-r3, r12, lr}
POP_SCRATCH = 0xE8BD500F        # pop {r0-r3, r12, lr}
BX_LR = 0xE12FFF1E
DRAIN_WRITE_BUFFER = 0xEE070F9A  # mcr p15, 0, r0, c7, c10, 4


def use_build(build):
    """For the synth (the blue Electribe 2) the firmware's places have their own addresses (data/synth-map/dsp-sender.json)."""
    synthaddr.use(globals(), FIRMWARE_PLACES, build)


def poll_sites():
    """The five polls inside Korg's sender, in its order (W1, W2, W3 status, W3 ready, W4), of the build in use."""
    return (W1_GPIO, W2_CONTROL, W3_GPIO, W3_CONTROL, W4_GPIO)


def poll_offsets():
    return [site - W1_GPIO for site in poll_sites()]


def bl_word(at, target, cond=0xE):
    return (cond << 28) | 0x0B000000 | (((target - (at + 8)) >> 2) & 0xFFFFFF)


def b_word(at, target):
    return 0xEA000000 | (((target - (at + 8)) >> 2) & 0xFFFFFF)


def branch_target(at, word):
    offset = word & 0xFFFFFF
    if offset & 0x800000:
        offset -= 1 << 24
    return (at + 8 + (offset << 2)) & 0xFFFFFFFF


def plain_words():
    """The words of Korg's five poll sites."""
    return [bl_word(site, READY) if site in (W1_GPIO, W3_GPIO, W4_GPIO) else LDRH_R3 for site in poll_sites()]


def site_sum(words):
    """What ds_send folds the five poll sites into: add r5, r6, r5, ror #7 over them."""
    total = words[0]
    for word in words[1:]:
        total = (word + ((total >> 7) | (total << 25))) & 0xFFFFFFFF
    return total


def sample_swap_scope(path=SAMPLE_SWAP):
    """Sample swap's words at the five poll sites and the native_scope_tick both wrappers call, read from its patch
    file and checked against the wrapper shape native_dsp_scope.py builds."""
    patch = json.loads(Path(path).read_text())

    def word_at(addr):
        at = addr - RAM + HEADER
        for change in patch["changes"]:
            data = bytes.fromhex(change.get("bytes", ""))
            if change.get("file", -1) <= at and at + 4 <= change["file"] + len(data):
                return struct.unpack_from("<I", data, at - change["file"])[0]
        raise ValueError(f"sample swap writes nothing at {addr:#x}")

    words = [word_at(site) for site in poll_sites()]
    ticks = set()
    for site, word in zip(poll_sites(), words):
        if word >> 24 != 0xEB:
            raise ValueError(f"sample swap's poll site {site:#x} is no bl")
        wrapper = branch_target(site, word)
        if word_at(wrapper) != PUSH_SCRATCH or word_at(wrapper + 4) >> 24 != 0xEB or word_at(wrapper + 8) != POP_SCRATCH:
            raise ValueError(f"the wrapper at {wrapper:#x} is not push, bl native_scope_tick, pop")
        tail = word_at(wrapper + 12)
        if site in (W2_CONTROL, W3_CONTROL):
            if tail != LDRH_R3 or word_at(wrapper + 16) != BX_LR:
                raise ValueError(f"the control wrapper at {wrapper:#x} does not end in ldrh r3, [r3]; bx lr")
        elif tail >> 24 != 0xEA or branch_target(wrapper + 12, tail) != READY:
            raise ValueError(f"the GPIO wrapper at {wrapper:#x} does not end in b {READY:#x}")
        ticks.add(branch_target(wrapper + 4, word_at(wrapper + 4)))
    if len(ticks) != 1:
        raise ValueError(f"the wrappers call different routines: {sorted(map(hex, ticks))}")
    return words, ticks.pop()


def ldrh(rd, rn, offset=0, post=False, cond=0xE, load=True):
    """A halfword transfer as a .word (tools/patch/arm.py has none): [rn, #offset] or post-indexed [rn], #offset."""
    up = int(offset >= 0)
    offset = abs(offset)
    word = (cond << 28) | (0 if post else 1 << 24) | (up << 23) | (1 << 22) | (int(load) << 20)
    return f"    .word {word | (rn << 16) | (rd << 12) | ((offset >> 4) << 8) | 0xB0 | (offset & 0xF):#010x}"


def strh(rd, rn, offset=0):
    return ldrh(rd, rn, offset, load=False)


# Korg's frame, E being sp at the sender's entry: fp = E - 4, sp = E - 0x30. Its locals: E-0x24 r0, E-0x28 r1,
# E-0x2c the source (E-0x2c ends at the source's end), the halfword E-0x2e the halfwords left (ends at 0), E-0x1c r0,
# E-0x18 and E-0x14 r0 + 2, E-0x10 and the halfword E-0xa the last block's size. E-0x20, E-0x30's and E-0xc's low
# halves Korg never writes. Below sp its calls leave what the last poll, W4, leaves (STACK_REST).
W4_RET_AT = -0x34


def stack_rest(scoped):
    """What Korg's last W4 poll leaves below its sp, as (offset from E, value or name): the ready test 0xC00145F0 at
    sp E-0x30 (push {fp, lr}, its r0, its three calls' fp and locals), and with sample swap first the wrapper's
    push {r0-r3, r12, lr}; of that only r0 (E-0x48) and r2 (E-0x40) outlive the ready test. native_scope_tick, when
    it runs a transfer, pushes r2 and lr at E-0x50 and E-0x4c; ds_send calls it from the same sp with the same r2."""
    rest = [(-0x34, "W4_RET"), (-0x38, "E-4"), (-0x3c, "r0"), (-0x44, "E-0x34"), (-0x4c, GPIO), (-0x54, GPIO_OBJECT)]
    if scoped:
        rest += [(-0x40, "r2"), (-0x48, "r0")]
    return sorted(rest)


def source(scope=None):
    """ds_send at CODE_AT. `scope` is (words, tick) of sample swap, or None where no build of it exists (the synth).

    It leaves the stack as Korg's sender leaves it: callers read uninitialised locals, the halfwords they send the DSP
    as padding among them, from where the sender's frame and its calls were. So its registers are saved only in slots
    Korg writes, sp stays at E - 0x30 between the polls and E - 0x48 at native_scope_tick as in the wrappers, and at
    the end it writes Korg's values; the slots Korg does not write stay as they were."""
    w2, w3g, w3c, w4 = (off for off in poll_offsets()[1:])
    scoped = "" if scope is None else f"""
    beq ds_known
    ldr r6, ={site_sum(scope[0]):#x}
    cmp r5, r6
    bne ds_native
    ldr r7, ={scope[1]:#x}"""
    plain_check = "    bne ds_native" if scope is None else ""
    pairs = "\n".join(f"{ldrh(0, 5, 2, post=True)}\n{ldrh(1, 5, 2, post=True)}\n{strh(0, 4)}\n{strh(1, 4)}" for _ in range(8))
    def tick(r2):
        """native_scope_tick (ds_tick) with r2 as Korg has it there."""
        return f"""    cmp r7, #0
    movne r2, {r2}
    blne ds_tick"""
    return f"""
.equ BODY, {BODY:#x}
.equ PANEL, {PANEL:#x}
.equ KILL, {KILL_SWITCH:#x}
.equ GPIO, {GPIO:#x}
.equ IN_DATA67, {IN_DATA67:#x}
.org {CODE_AT:#x}

; Entered from Korg's sender after its push {{fp, lr}}: r0 data register, r1 DSP address, r2 source, r3 halfwords,
; [sp, #8] stride. With no halfwords it runs Korg's sender. Saved r4-r8 and r12 sit in E-0x2c, E-0x24, E-0x1c..E-0x10,
; which Korg writes too; r4 data register, r5 source, r6 halfwords left, r7 native_scope_tick or 0, r8 Korg's r2.
ds_send:
    movs lr, r3, lsl #16
    beq ds_korg
    add fp, sp, #4
    sub sp, sp, #0x28
    str r4, [fp, #-0x28]
    str r1, [fp, #-0x24]
    str r5, [fp, #-0x20]
    sub lr, fp, #0x18
    stmia lr, {{r6, r7, r8, r12}}
    ldr r4, ={W1_GPIO:#x}
    ldr r5, [r4]
    ldr r6, [r4, #{w2:#x}]
    add r5, r6, r5, ror #7
    ldr r6, [r4, #{w3g:#x}]
    add r5, r6, r5, ror #7
    ldr r6, [r4, #{w3c:#x}]
    add r5, r6, r5, ror #7
    ldr r6, [r4, #{w4:#x}]
    add r5, r6, r5, ror #7
    mov r7, #0
    ldr r6, ={site_sum(plain_words()):#x}
    cmp r5, r6
{plain_check}{scoped}
ds_known:
    ldr r4, =PANEL
    ldr r4, [r4]
    cmp r4, #0
    beq ds_fast
    ldr r4, [r4, #0x18]
    tst r4, #KILL
    bne ds_native
ds_fast:
    mov r4, r0
    mov r5, r2
    mov r6, r3, lsl #16
    mov r6, r6, lsr #16
; W1: the ready line high
ds_w1:
{tick("r5")}
    ldr r0, =GPIO
    ldr r0, [r0, #IN_DATA67]
    tst r0, #2
    beq ds_w1
; W2: status bit 0x80
ds_w2:
{tick("r5")}
{ldrh(0, 4, 2)}
    tst r0, #0x80
    beq ds_w2
; the descriptor
    add r3, r4, #2
    mov r0, #0xAB
{strh(0, 3)}
    ldr r1, [fp, #-0x24]
{strh(1, 3)}
    mov r1, r1, lsr #16
{strh(1, 3)}
{strh(6, 3)}
{ldrh(0, 11, 4)}
{strh(0, 3)}
    mov r0, #0
{strh(0, 3)}
{strh(0, 3)}
    mov r8, #0
; W3: status bit 0, else the ready line low
ds_w3:
{tick("#0")}
{ldrh(0, 4, 2)}
    tst r0, #1
    bne ds_block
{tick("#0")}
    ldr r0, =GPIO
    ldr r0, [r0, #IN_DATA67]
    tst r0, #2
    bne ds_w3
; blocks of 16 halfwords, the last one shorter; Korg's r2 is 0, then the halfwords left before the block before
ds_block:
; W4: the ready line low
{tick("r8")}
    ldr r0, =GPIO
    ldr r0, [r0, #IN_DATA67]
    tst r0, #2
    bne ds_block
    mov r12, r8
    cmp r6, #16
    movhs r2, #16
    movlo r2, r6
    cmp r2, #16
    bne ds_short
{pairs}
    b ds_next
ds_short:
    mov r3, r2
ds_tail:
{ldrh(0, 5, 2, post=True)}
{strh(0, 4)}
    subs r3, r3, #1
    bne ds_tail
ds_next:
; the block's writes are posted; the next W4 poll must see the line as they leave it, not as they found it
    mov r0, #0
    .word {DRAIN_WRITE_BUFFER:#010x}
    mov r8, r6
    subs r6, r6, r2
    bne ds_block
; Korg's stack as its last W4 poll and its frame leave it, r12 being Korg's r2 there and r2 the last block's size
    ldr r0, ={W4_GPIO + 4:#x}
    str r0, [fp, #-0x30]
    str fp, [fp, #-0x34]
    str r4, [fp, #-0x38]
    cmp r7, #0
    strne r12, [fp, #-0x3c]
    strne r4, [fp, #-0x44]
    sub r0, fp, #0x30
    str r0, [fp, #-0x40]
    ldr r0, =GPIO
    str r0, [fp, #-0x48]
    ldr r0, ={GPIO_OBJECT:#x}
    str r0, [fp, #-0x50]
    mov r0, #0
{strh(0, 11, -0x2a)}
{strh(2, 11, -6)}
    mov r0, r4
    add r3, r4, #2
    mov r1, r5
    ldr r4, [fp, #-0x28]
    ldr r5, [fp, #-0x20]
    sub lr, fp, #0x18
    ldmia lr, {{r6, r7, r8, r12}}
    str r1, [fp, #-0x28]
    str r0, [fp, #-0x20]
    str r0, [fp, #-0x18]
    str r3, [fp, #-0x14]
    str r3, [fp, #-0x10]
    str r2, [fp, #-0xc]
    ldr r1, [fp, #-0x24]
    mov r0, #1
    mov r3, #0
    ldr lr, ={W4_GPIO + 4:#x}
    cmp r3, #0
    sub sp, fp, #4
    pop {{fp, pc}}
; Korg's sender as it is
ds_native:
    ldr r4, [fp, #-0x28]
    ldr r5, [fp, #-0x20]
    sub lr, fp, #0x18
    ldmia lr, {{r6, r7, r8, r12}}
    add sp, sp, #0x28
    b BODY
ds_korg:
    add fp, sp, #4
    b BODY
; native_scope_tick from sp E-0x48, where sample swap's wrappers call it; lr waits in E-0x34, which the end rewrites
ds_tick:
    sub sp, sp, #0x18
    str lr, [sp, #0x14]
    blx r7
    ldr lr, [sp, #0x14]
    add sp, sp, #0x18
    bx lr
.pool
"""


def build_code(scope=None):
    code = arm.assemble(source(scope))
    (at, data), = code.sections
    if at != CODE_AT or at + len(data) > CODE_END:
        raise SystemExit(f"code is {len(data):#x} bytes, room for {CODE_END - CODE_AT:#x}")
    return at, data, code.symbols


def file_offset(addr):
    return addr - RAM + HEADER


def sha(data):
    return hashlib.sha256(data).hexdigest()


def check_firmware(vsb, build):
    """Refuses a VSB whose sender, ready test or poll sites are not the ones the patch was made for."""
    def was(addr, n):
        return vsb[file_offset(addr):file_offset(addr) + n]

    places = [synthaddr.tr(p) if build == "synth" else p for p in SPAN_PLACES]
    for (place, size), expected in zip(zip(places, SPAN_SIZES), SPAN_SUMS[build]):
        if sha(was(place, size)) != expected:
            raise SystemExit(f"Korg's sender is not what the patch was made for in this VSB ({place:#x})")
    if struct.unpack("<I", was(SITE, 4))[0] != SITE_WAS:
        raise SystemExit(f"the sender does not start with push {{fp, lr}}; add fp, sp, #4 at {SENDER:#x}")
    if [struct.unpack("<I", was(site, 4))[0] for site in poll_sites()] != plain_words():
        raise SystemExit("the sender's polls are not where the patch expects them in this VSB")
    return was


def build_patch(vsb, build="hacktribe"):
    was = check_firmware(vsb, build)
    scope = None if build == "synth" else sample_swap_scope()
    at, code, symbols = build_code(scope)
    if was(CODE_AT, len(code)) != b"\xff" * len(code):
        raise SystemExit(f"{CODE_AT:#x}..{CODE_AT + len(code):#x} is not free in this VSB")
    changes = [
        {"file": file_offset(CODE_AT), "bytes": code.hex(), "expect": sha(was(CODE_AT, len(code))),
         "note": "dsp sender: Korg's DSP host-port sender with the same reads and writes in fewer instructions"},
        {"file": file_offset(SITE), "bytes": struct.pack("<I", b_word(SITE, symbols["ds_send"])).hex(), "expect": sha(was(SITE, 4)),
         "note": "Korg's sender goes on in ds_send after its push {fp, lr}"},
    ]
    return {
        "format": "gelumpe-patch", "version": 1, "id": "dsp-sender",
        "name": "DSP-Sender mit weniger Befehlen",
        "builds": ["synth"] if build == "synth" else ["hacktribe", "stock"],
        "changes": changes,
        "hooks": [{"site": f"0x{SITE:08X}", "kind": "instruction", "chain": "dsp-send", "position": "replace", "swallow": False,
                   "note": "the sender's body runs in ds_send; its entry, where sample swap guards the PCM range, stays Korg's"}],
        "startPhase": [
            {"file": file_offset(SITE), "length": 4, "why": "the start sends the DSP its first messages through Korg's sender, which now goes on in ds_send"},
            {"file": file_offset(CODE_AT), "length": len(code), "why": "ds_send sends those messages; it reads the poll sites and the held keys"},
        ],
        "ram": [],
    }


def main():
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--vsb", required=True, type=Path)
    p.add_argument("--build", choices=["hacktribe", "synth"], default="hacktribe",
                   help="synth: the blue Electribe 2's file, with the places of data/synth-map/")
    p.add_argument("--out", type=Path)
    a = p.parse_args()
    use_build(a.build)
    raw = a.vsb.read_bytes()
    if len(raw) != VSB_SIZE:
        raise SystemExit("a VSB has 0x200100 bytes")
    text = json.dumps(build_patch(raw, a.build), indent=1) + "\n"
    if a.out:
        a.out.write_text(text)
    else:
        sys.stdout.write(text)


if __name__ == "__main__":
    main()
