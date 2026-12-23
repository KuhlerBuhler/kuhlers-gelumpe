# SPDX-License-Identifier: GPL-2.0-or-later
"""Builds the Blechy power-off patch (docs/messungen/2026-10-15-blechy-power-off.md) for firmware 2.02, Hacktribe and Korg's own build.

When the device switches off (the power key held about 2 s, or Auto Power Off), the firmware opens its window 0x1C,
a box with "Power Off", waits one second and then saves and lets go of the power hold (handler 0xC0038A54, CommandTask).
With this patch the wait shows a short sequence instead (sequence() below): Blechy waves
(assets/blechy/sprites/blechy-wave-1.png and -2.png) next to a line in his voice, then the picture fades and goes out
like an old tube. Only the first picture is stored; the arm of the second pose is 19 bytes, the rest is computed.

    python3 tools/patch/power_off.py --vsb SYSTEM.VSB [--out data/patches/power-off.json] [--png frame.png]

One hook, none in the start phase: the call of the wait function (0xC0000B78, 1000 ms) in the handler goes through our
code. It does what the original does, the same time in sleeps of 2 ms (counted against the operating system's tick
count, so the total stays 1000 ms, and against the sum of the slices, so it ends even if the count stood still), and
between the sleeps it writes the picture of that moment into the display buffer (1024 bytes), which covers the box the
firmware keeps painting. Nothing of the save is touched: the save call, the flash and card writes and the moment the
power hold falls stay the firmware's own (measured in the emulator, docs/messungen/2026-10-15-blechy-power-off.md).

With the user's own animation on the card, KORG/blechtribe/Media/poweroff.blla (the format of the loading animation,
docs/hintergrund/ladeanimation.md), that one plays instead (play_source() below): its progress pictures once, each for the same
time, over the tenths of a second in byte 15 of the file, at most PLAY_MAX_MS. The card is never read here, a card that hangs must
not hold the power-off up: the script runtime (tools/patch/script_poweroff.s) reads the file into the loading animation's slot
once that one is over and says so in OFF_FILE. Byte 14 as in the loading animation: bit 2 Blechy, bit 1 no picture (the
firmware's own box).

At the end of the wait the device goes dark with the firmware's own calls, in its own order: all LEDs off with the LED
refresh locked, the dim flag cleared, the display light off. The handler makes the same calls only after it has let go of
the power hold, and the 88 LED messages take 54 ms on the line (measured); a device kept alive through its audio cables
kept the LEDs and the light of play (docs/hintergrund/skript-laufzeit.md, 4.3). Done before the save, the save's time
covers the line.

The emergency exit (emergency_source() below): while CommandTask runs a command, PeriodicTask's power key count (0xC0028C58)
starts its 2 s again every tick, so the key does nothing until the command ends; a card that hangs keeps the command running
for the driver's timeouts. With the patch the compare after the busy byte (0xC0028D08) goes through our code. Held 8 s during a
command, the key turns the LEDs and the display light off as `dark` does, waits 100 ms for the LED messages to leave, and lets go
of the power hold, without the save. Only while the card driver has been inside one of its waits on the card (data wait
0xC001C794, DATDNE wait 0xC00182C8) for at least 1 s, while no flash write runs (0xC0029AB8, every flash write goes through it)
and while the flash lock (semaphore 2) is free. Short presses and the normal power-off stay as they are.

With EXIT held at power-on the call goes straight to the original wait, as in every patch (docs/patcher.md, "Notschalter"), and
the emergency exit does not fire.
The picture is our own art, nothing of the firmware is copied. Every address is a RAM address of the measured build; the
file offset in the VSB is address - 0xC0000000 + 0x100.
"""

import argparse
import functools
import hashlib
import json
import re
import struct
import sys
import zlib
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

import arm  # noqa: E402
import ramdecl  # noqa: E402
import synthaddr  # noqa: E402

HEADER = 0x100
RAM = 0xC0000000
ROOT = Path(getattr(sys, "_MEIPASS", "") or Path(__file__).resolve().parents[2])   # the app's frozen service unpacks its data files here

CODE_AT = 0xC01A5800            # free (FF) in all three builds, between MFX 2 (ends before 0xC01A5800) and its RAM at 0xC01A5C00
CODE_END = 0xC01A5BF0
OFF_ACTIVE = 0xC01A5BF0          # RAM: 1 from the start of the sequence; the look of the loading bar leaves such frames alone
OFF_FILE = 0xC01A5BF4            # RAM: 1 when ANIM_SLOT holds a good poweroff.blla, 0 when the card has none, -1 (FF at power-on) to be
                                 # looked for, below that the frames until then (tools/patch/script_poweroff.s, blech_sysex.py)
OFF_SHOWN = 0xC01A5BF8           # RAM: the picture of it in PBUF
OFF_TOTAL = 0xC01A5BFC           # RAM: how long it plays, ms
OFF_END = 0xC01A5C00
PLAY_AT = 0xC01DE000             # free (FF) in all three builds, in the 128 KiB kept for code (docs/patcher.md)
PLAY_END = 0xC01DE200
PLAY_MAX_MS = 3000               # an animation never holds the power-off up longer; also the time of a file that names none
ANIM_SLOT = 0xC01A6000           # tools/patch/load_bar.py:ANIM_SLOT, its RAM is free once the loading animation is over
ANIM_SLOT_BYTES = 0x4000
PBUF = 0xC01ACC00                # tools/patch/load_bar.py:ANIM_BUF
APPLY = 0xC01D8008               # tools/patch/load_bar.py:bar_entry + 8: (list, picture), the list's runs written over the picture
UDIV = 0xC00021FC                # the firmware's unsigned division: r0 = r0 / r1
FRAME_AT = 0xC01A4C00           # the picture, 128 x 64, 1024 bytes
FRAME_END = 0xC01A5000

WAIT_CALL = 0xC0038A74          # bl 0xC0000B78 in the power-off handler, r0 = 1000 ms
WAIT_FUNC = 0xC0000B78
DISPLAY = 0xC031B310            # the display buffer, byte (y / 8) * 128 + x, bit y % 8 (docs/hintergrund/skript-laufzeit.md, 4.1)
PANEL = 0xC033E6F8              # pointer to the panel object, +0x18 held keys
KILL_SWITCH = 0x2000            # EXIT held at power-on (bit 13)
TICKS = 0xC06A292C              # the operating system's tick count, one per millisecond (measured); the wait function adds to it
LEDS = 0xC0345A1C               # pointer to the LED manager
LEDS_OFF = 0xC0087D84           # (manager): every LED off, then the byte +0xB98 = 1, which stops the firmware's LED refresh
DIM_OFF = 0xC0028B08            # clears the dim flag 0xC00F9310, so the power save IRQ stops driving the light
LIGHT_R = 0xC0016C98            # (gpio, on): the display light's red pin, GPIO 6.3; green and blue below
LIGHT_G = 0xC0016CE0
LIGHT_B = 0xC0016D28
GPIO = 0x01E26000               # the GPIO block the light setters take (what 0xC0016568 returns in the handler)
SLICE_MS = 2                    # the picture is redrawn every 2 ms for the whole second: the firmware paints parts of its box again
                                # and again; with 10 ms after the first 60 the animation flickered on the device (22.10.)
EARLY_MS = 60                   # the box is painted when the window opens, at a time the display frame does not wait for:
SHORT_MS = 2                    # in the first 60 ms the picture goes over it every 2 ms

SPRITES = ROOT / "assets" / "blechy" / "sprites"
SPRITE = SPRITES / "blechy-wave-1.png"
WAVE = SPRITES / "blechy-wave-2.png"
FONT = ROOT / "data" / "script" / "font.mjs"
SPRITE_AT = (6, 4)              # top left of the 56 x 56 sprite
TEXT = ["Haus'te", "rin mein", "Akh"]
EMERGENCY_AT = 0xC01A4A00       # free (FF) in all three builds, behind the loading bar's pictures (load_bar.LOAD_END)
EMERGENCY_END = 0xC01A4BF0
E_STATE = 0xC01A4BF0            # RAM, 16 bytes up to the picture: the words below, FF in the file
E_START, E_LAST, E_WAIT, E_FLASH = 0, 4, 8, 12
BUSY_SITE = 0xC0028D08          # cmp r3, #0 after r3 = CommandTask's busy byte, in PeriodicTask's power key count 0xC0028C58
DATA_WAIT = 0xC001C794          # the card driver's wait for a part of a block: up to 4 x 1000 ms
DATA_CALL_R, DATA_CALL_W = 0xC001C1E4, 0xC001C370       # its calls in the block read (CMD18) and the block write (CMD25)
DONE_WAIT = 0xC00182C8          # the wait for DATDNE: up to 5,000,000 rounds of 1 us
DONE_CALL_R, DONE_CALL_W = 0xC001C274, 0xC001C400
FLASH_WRITE = 0xC0029AB8        # (object, address, length, source): every flash write, docs/speicherbereiche.md
FLASH_FIRST = 0xE92D4FF8        # its first word, push {r3-r11, lr}
SEMAPHORES = 0xC06A2474         # the operating system's semaphores, 16 bytes each, the count at +0xC
FLASH_LOCK = 2                  # the semaphore 0xC0029AB8 takes around each sector (0xC0000D80(2)), 0 while held
HOLD_OFF = 0xC001734C           # (gpio, 1): lets go of the power hold, GPIO 7.11
HOLD_MS = 8000                  # the key held this long during a command
STUCK_MS = 1000                 # one of the driver's own timeouts: a card that answers ends every wait well before
GAP_MS = 20                     # no count for this long: the key was let go or the command ended, the 8 s start again
DARK_MS = 100                   # the 88 LED messages take 54 ms on the line (docs/hintergrund/skript-laufzeit.md)
MENU_STATE = 0xC01D6E00         # the BLECH menu (tools/patch/script_hooks.py): +0 is 1 when armed, +0x1B8 is 1 with DISPLAY INVERT ON
M_INV = 0x1B8

# The sequence over the one second of the wait, in ms from its start: Blechy waves (the arm swaps every SLOT), the
# picture fades into the dark over the 4 x 4 Bayer grid, is pressed into eight rows like an old tube, shrinks to a line,
# a dot and goes dark. The picture is drawn light on dark: with DISPLAY INVERT ON the controller shows set bits light,
# otherwise the code complements the buffer, so the screen stays dark either way (as the loading bar does).
SLOT = 125
FADE_AT, FADE2_AT, TUBE_AT, LINE_AT, DOT_AT, DARK_AT = 700, 760, 820, 880, 930, 970
FADE, FADE2 = 6, 11
LINE_W, DOT_W = 72, 6
BAYER = [0, 8, 2, 10, 12, 4, 14, 6, 3, 11, 1, 9, 15, 7, 13, 5]
TEXT_X = 68
TEXT_Y = 17
TEXT_STEP = 11


def sha(data):
    return hashlib.sha256(data).hexdigest()


# ---- the picture -------------------------------------------------------------------
def read_png(path):
    """Rows of 0 (black) and 1 (white) of a greyscale PNG with 1 to 8 bits (our own 1-bit sprites)."""
    raw = Path(path).read_bytes()
    if raw[:8] != b"\x89PNG\r\n\x1a\n":
        raise SystemExit(f"{path} is not a PNG")
    at, idat, head = 8, b"", None
    while at < len(raw):
        n, kind = struct.unpack_from(">I4s", raw, at)
        body = raw[at + 8:at + 8 + n]
        if kind == b"IHDR":
            head = struct.unpack(">IIBBBBB", body)
        elif kind == b"IDAT":
            idat += body
        at += 12 + n
    width, height, depth, colour, _, _, interlace = head
    if colour != 0 or interlace or depth not in (1, 2, 4, 8):
        raise SystemExit(f"{path}: only plain greyscale PNGs")
    stride = (width * depth + 7) // 8
    data = zlib.decompress(idat)
    rows, prev = [], bytearray(stride)
    for y in range(height):
        kind, line = data[y * (stride + 1)], bytearray(data[y * (stride + 1) + 1:(y + 1) * (stride + 1)])
        bpp = 1
        for i in range(stride):
            a = line[i - bpp] if i >= bpp else 0
            b, c = prev[i], (prev[i - bpp] if i >= bpp else 0)
            if kind == 1:
                line[i] = (line[i] + a) & 255
            elif kind == 2:
                line[i] = (line[i] + b) & 255
            elif kind == 3:
                line[i] = (line[i] + (a + b) // 2) & 255
            elif kind == 4:
                p = a + b - c
                pa, pb, pc = abs(p - a), abs(p - b), abs(p - c)
                line[i] = (line[i] + (a if pa <= pb and pa <= pc else b if pb <= pc else c)) & 255
        prev = line
        rows.append([(line[x * depth // 8] >> (8 - depth - (x * depth) % 8)) & ((1 << depth) - 1) for x in range(width)])
    top = (1 << depth) - 1
    return [[1 if v * 2 > top else 0 for v in row] for row in rows]


def read_font():
    """The 5 x 7 font of the script display, {char: five column bytes, bit 0 the top row}."""
    rows = re.findall(r'"([0-9a-f]{10})"', FONT.read_text())
    if len(rows) != 0x82 - 0x20:
        raise SystemExit("the font table does not have the characters 0x20 to 0x7e and ä, ö, ü")
    font = {chr(0x20 + i): bytes.fromhex(r) for i, r in enumerate(rows[:0x7F - 0x20])}
    font.update(zip("äöü", (bytes.fromhex(r) for r in rows[0x7F - 0x20:])))
    return font


def frame_pixels(sprite=None, text=None, text_y=TEXT_Y):
    """The whole display as rows of 0 and 1 (1 is a dark pixel): the sprite left, the text right."""
    grid = [[0] * 128 for _ in range(64)]
    sprite = read_png(SPRITE) if sprite is None else sprite
    for y, row in enumerate(sprite):
        for x, v in enumerate(row):
            if not v:
                grid[SPRITE_AT[1] + y][SPRITE_AT[0] + x] = 1
    font = read_font()
    for line, string in enumerate(TEXT if text is None else text):
        for i, ch in enumerate(string):
            for col, bits in enumerate(font[ch]):
                for row in range(7):
                    if bits >> row & 1:
                        grid[text_y + line * TEXT_STEP + row][TEXT_X + i * 6 + col] = 1
    return grid


def fade_mask(level):
    """Four bytes, one per x % 4: the bits of a column byte whose Bayer threshold is below `level` (the pattern repeats every 4 rows)."""
    return bytes(sum(1 << y for y in range(8) if BAYER[(y % 4) * 4 + x] < level) for x in range(4))


@functools.cache
def wave_diff():
    """The bytes where the second waving pose differs from the picture, as (offset, value)."""
    a, b = frame_bytes(frame_pixels()), frame_bytes(frame_pixels(read_png(WAVE)))
    return [(i, b[i]) for i in range(1024) if a[i] != b[i]]


@functools.cache
def base_frame():
    return frame_bytes(frame_pixels())


def sequence(ms, inverted=True):
    """The display buffer the code writes `ms` into the wait; `inverted` is DISPLAY INVERT ON with the BLECH menu armed."""
    out = bytearray(base_frame())
    if ms >= TUBE_AT or ms >= FADE_AT or (ms // SLOT) & 1:
        for i, v in wave_diff():
            out[i] = v
    if FADE_AT <= ms < TUBE_AT:
        mask = fade_mask(FADE if ms < FADE2_AT else FADE2)
        out = bytearray(v & ~mask[i & 3] & 255 for i, v in enumerate(out))
    elif ms >= TUBE_AT:
        pic, out = bytes(out), bytearray(1024)
        if ms < LINE_AT:
            for x in range(1, 128, 2):              # the even columns are dark at level 4 in the rows the tube keeps
                acc = sum(((pic[page * 128 + x] >> 4) & 1) << page for page in range(8))
                out[3 * 128 + x] = (acc & 15) << 4
                out[4 * 128 + x] = acc >> 4
        elif ms < DARK_AT:
            w = LINE_W if ms < DOT_AT else DOT_W
            for x in range(64 - w // 2, 64 - w // 2 + w):
                out[3 * 128 + x] = 0x80
                out[4 * 128 + x] = 0x01
    if not inverted:
        out = bytearray(v ^ 255 for v in out)
    return bytes(out)


def frame_bytes(grid):
    """The display buffer: byte (y / 8) * 128 + x, bit y % 8."""
    out = bytearray(1024)
    for y, row in enumerate(grid):
        for x, v in enumerate(row):
            if v:
                out[(y // 8) * 128 + x] |= 1 << (y % 8)
    return bytes(out)


def write_png(path, grid, scale=4):
    """The picture as the LCD shows it, for a look: a set pixel in ink, a clear one transparent (RGBA)."""
    paper, ink = (0, 0, 0, 0), (27, 36, 20, 255)
    raw = bytearray()
    for row in grid:
        line = bytearray([0])
        for v in row:
            line += bytes(ink if v else paper) * scale
        raw += bytes(line) * scale

    def chunk(kind, body):
        return struct.pack(">I", len(body)) + kind + body + struct.pack(">I", zlib.crc32(kind + body))

    head = struct.pack(">IIBBBBB", 128 * scale, 64 * scale, 8, 6, 0, 0, 0)
    Path(path).write_bytes(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", head) + chunk(b"IDAT", zlib.compress(bytes(raw))) + chunk(b"IEND", b""))


# ---- the code ----------------------------------------------------------------------
def source():
    diff = "\n".join(f"    .word {(i << 8) | v:#x}" for i, v in wave_diff())
    return f"""
.equ PANEL, {PANEL:#x}
.equ KILL, {KILL_SWITCH:#x}
.equ WAIT, {WAIT_FUNC:#x}
.equ DISPLAY, {DISPLAY:#x}
.equ FRAME, {FRAME_AT:#x}
.equ TICKS, {TICKS:#x}
.equ MENU_STATE, {MENU_STATE:#x}
.equ OFF_ACTIVE, {OFF_ACTIVE:#x}
.equ OFF_FILE, {OFF_FILE:#x}
.equ OFF_SHOWN, {OFF_SHOWN:#x}
.equ OFF_TOTAL, {OFF_TOTAL:#x}
.equ M_INV, {M_INV:#x}
.equ LEDS, {LEDS:#x}
.equ LEDS_OFF, {LEDS_OFF:#x}
.equ DIM_OFF, {DIM_OFF:#x}
.equ LIGHT_R, {LIGHT_R:#x}
.equ LIGHT_G, {LIGHT_G:#x}
.equ LIGHT_B, {LIGHT_B:#x}
.equ GPIO, {GPIO:#x}
.equ SLICE, {SLICE_MS}
.equ SHORT, {SHORT_MS}
.equ EARLY, {EARLY_MS}
.equ SLOT, {SLOT}
.equ FADE_AT, {FADE_AT}
.equ FADE2_AT, {FADE2_AT}
.equ TUBE_AT, {TUBE_AT}
.equ LINE_AT, {LINE_AT}
.equ DOT_AT, {DOT_AT}
.equ DARK_AT, {DARK_AT}
.equ LINE_X, {64 - LINE_W // 2}
.equ LINE_W, {LINE_W}
.equ DOT_X, {64 - DOT_W // 2}
.equ DOT_W, {DOT_W}
.equ DIFF_N, {len(wave_diff())}

.org {CODE_AT:#x}

; Entered instead of the call of the wait function in the power-off handler (0xC0038A54), r0 = milliseconds.
; Returns what the wait returns. Eight registers are pushed, a multiple of eight bytes as the stack is kept.
; r9 = what draws a moment: draw (Blechy), play_draw (the user's animation) or draw_none (the firmware's box stays).
power_off_wait:
    push {{r4, r5, r6, r7, r8, r9, r10, lr}}
    mov r6, r0
    cmp r6, #0
    ble plain
    bl killed
    cmp r0, #0
    bne plain
    mov r0, #1
    ldr r1, =OFF_ACTIVE
    str r0, [r1]
    bl play_begin
    ldr r9, =draw
    cmp r0, #0
    ldrgt r9, =play_draw
    movgt r6, r0
    ldrlt r9, =draw_none
    ldr r8, =TICKS
    ldr r8, [r8]
    add r5, r8, r6
    sub r7, r6, #EARLY
    mov r4, #0
wait_loop:
    ldr r0, =TICKS
    ldr r0, [r0]
    sub r0, r0, r8
    add r1, r7, #EARLY
    sub r1, r1, r6
    cmp r1, r0
    movgt r0, r1
    blx r9
    ldr r0, =TICKS
    ldr r0, [r0]
    sub r0, r5, r0
    cmp r0, #0
    ble wait_done
    cmp r0, r7
    movgt r1, #SHORT
    movle r1, #SLICE
    cmp r0, r1
    movgt r0, r1
    sub r6, r6, r0
    bl WAIT
    mov r4, r0
    cmp r6, #0
    bgt wait_loop
wait_done:
    mov r0, #0x4000             ; past the end of every picture: dark
    blx r9
    bl dark
    mov r0, r4
    pop {{r4, r5, r6, r7, r8, r9, r10, pc}}
plain:
    mov r0, r6
    pop {{r4, r5, r6, r7, r8, r9, r10, lr}}
    b WAIT
draw_none:
    bx lr

; LEDs off and locked, dim flag cleared, display light off: the handler's calls after the power hold, in its order
dark:
    push {{r4, lr}}
    ldr r0, =LEDS
    ldr r0, [r0]
    cmp r0, #0
    blne LEDS_OFF
    bl DIM_OFF
    ldr r4, =GPIO
    mov r0, r4
    mov r1, #0
    bl LIGHT_R
    mov r0, r4
    mov r1, #0
    bl LIGHT_G
    mov r0, r4
    mov r1, #0
    bl LIGHT_B
    pop {{r4, pc}}

; r0 = 1 when EXIT was held at power-on (or the panel object is not there yet)
killed:
    ldr r0, =PANEL
    ldr r0, [r0]
    cmp r0, #0
    moveq r0, #1
    bxeq lr
    ldr r0, [r0, #0x18]
    tst r0, #KILL
    movne r0, #1
    moveq r0, #0
    bx lr

; r0 = ms into the wait: the picture of that moment into the display buffer (sequence() in power_off.py)
draw:
    push {{r4, r5, r6, r7, r8, lr}}
    mov r4, r0
    ldr r5, =DISPLAY
    ldr r1, =LINE_AT
    cmp r4, r1
    bge dr_lines
; the waving picture: the frame, and the arm of the second pose in every odd slot and from the fade on
    mov r0, r5
    ldr r1, =FRAME
    mov r2, #128
dr_copy:
    ldmia r1!, {{r3, r12}}
    stmia r0!, {{r3, r12}}
    subs r2, r2, #1
    bne dr_copy
    ldr r1, =FADE_AT
    cmp r4, r1
    bge dr_arm
    mov r0, r4
    mov r1, #0
dr_slot:
    cmp r0, #SLOT
    subge r0, r0, #SLOT
    eorge r1, r1, #1
    bge dr_slot
    cmp r1, #0
    beq dr_flip
dr_arm:
    ldr r1, =diff
    mov r2, #DIFF_N
dr_arm_loop:
    ldr r3, [r1], #4
    strb r3, [r5, r3, lsr #8]
    subs r2, r2, #1
    bne dr_arm_loop
    ldr r1, =FADE_AT
    cmp r4, r1
    blt dr_flip
    ldr r1, =TUBE_AT
    cmp r4, r1
    bge dr_tube
; the fade: clear the bits under the Bayer threshold, one mask byte per x % 4
    ldr r1, =FADE2_AT
    cmp r4, r1
    ldr r6, =mask_fade
    addge r6, r6, #4                ; mask_fade2 follows
    mov r0, #0
dr_fade:
    ldrb r2, [r5, r0]
    and r3, r0, #3
    ldrb r3, [r6, r3]
    bic r2, r2, r3
    strb r2, [r5, r0]
    add r0, r0, #1
    cmp r0, #1024
    blt dr_fade
    b dr_flip
; the tube: row 4 of every page of the odd columns pressed into rows 28 to 35, the rest dark
dr_tube:
    mov r0, #0
dr_tube_col:
    mov r2, #0
    tst r0, #1
    beq dr_tube_put
    mov r1, #7
dr_tube_bit:
    add r3, r0, r1, lsl #7
    ldrb r3, [r5, r3]
    mov r3, r3, lsr #4
    and r3, r3, #1
    orr r2, r3, r2, lsl #1
    subs r1, r1, #1
    bge dr_tube_bit
dr_tube_put:
    add r12, r5, r0
    mov r3, #0
    mov r1, #0
dr_tube_clear:
    strb r3, [r12, r1]
    add r1, r1, #128
    cmp r1, #1024
    blt dr_tube_clear
    and r3, r2, #15
    mov r3, r3, lsl #4
    strb r3, [r12, #384]
    mov r3, r2, lsr #4
    strb r3, [r12, #512]
    add r0, r0, #1
    cmp r0, #128
    blt dr_tube_col
    b dr_flip
; a line, a dot, then dark: rows 31 and 32 lit over the width
dr_lines:
    mov r0, r5
    mov r1, #0
    mov r2, #0
    mov r3, #0
    mov r12, #0
    mov r6, #128
dr_clear:
    stmia r0!, {{r1, r2, r3, r12}}
    stmia r0!, {{r1, r2, r3, r12}}
    subs r6, r6, #4
    bne dr_clear
    ldr r1, =DARK_AT
    cmp r4, r1
    bge dr_flip
    ldr r1, =DOT_AT
    cmp r4, r1
    movlt r0, #LINE_X
    movlt r1, #LINE_W
    movge r0, #DOT_X
    movge r1, #DOT_W
    add r0, r5, r0
    mov r2, #0x80
    mov r3, #1
dr_line:
    strb r2, [r0, #384]
    strb r3, [r0, #512]
    add r0, r0, #1
    subs r1, r1, #1
    bne dr_line
; dark either way: complemented unless the BLECH menu is armed with DISPLAY INVERT ON
dr_flip:
    ldr r0, =MENU_STATE
    ldr r1, [r0]
    cmp r1, #1
    bne dr_not
    ldr r1, [r0, #M_INV]
    cmp r1, #0
    bne dr_out
dr_not:
    mov r0, r5
    mov r2, #256
dr_not_loop:
    ldr r3, [r0]
    mvn r3, r3
    str r3, [r0], #4
    subs r2, r2, #1
    bne dr_not_loop
dr_out:
    pop {{r4, r5, r6, r7, r8, pc}}
.align 2
mask_fade:
    .byte {", ".join(str(b) for b in fade_mask(FADE))}
mask_fade2:
    .byte {", ".join(str(b) for b in fade_mask(FADE2))}
.align 2
diff:
{diff}
.pool
""" + emergency_source() + play_source()


def play_source():
    """The user's own animation, a third section; it goes on in `draw` and `dr_flip` of the first."""
    return f"""
.equ ANIM_SLOT, {ANIM_SLOT:#x}
.equ PBUF, {PBUF:#x}
.equ APPLY, {APPLY:#x}
.equ UDIV, {UDIV:#x}
.equ PLAY_TENTHS, {PLAY_MAX_MS // 100}

.org {PLAY_AT:#x}

; r0 = how long the user's animation plays in ms, its picture 0 in PBUF; 0 without one or when it asks for Blechy; -1 when it asks
; for no picture. OFF_ACTIVE is 1 before OFF_FILE is read, so the runtime, which clears OFF_FILE before it looks at OFF_ACTIVE,
; never reads a file into ANIM_SLOT while it plays.
play_begin:
    push {{r4, lr}}
    ldr r0, =OFF_FILE
    ldr r0, [r0]
    cmp r0, #1
    bne pb_none
    ldr r4, =ANIM_SLOT
    ldrb r0, [r4, #14]
    tst r0, #4
    bne pb_none
    tst r0, #2
    bne pb_off
    ldr r0, =PBUF
    add r1, r4, #16
    mov r2, #1024
pb_copy:
    ldr r3, [r1], #4
    str r3, [r0], #4
    subs r2, r2, #4
    bne pb_copy
    ldr r1, =OFF_SHOWN
    str r2, [r1]
    ldrb r0, [r4, #15]
    cmp r0, #0
    moveq r0, #PLAY_TENTHS
    cmp r0, #PLAY_TENTHS
    movhi r0, #PLAY_TENTHS
    mov r1, #100
    mul r0, r1, r0
    ldr r1, =OFF_TOTAL
    str r0, [r1]
    pop {{r4, pc}}
pb_off:
    ldr r1, =OFF_ACTIVE
    mov r0, #0
    str r0, [r1]
    mvn r0, #0
    pop {{r4, pc}}
pb_none:
    mov r0, #0
    pop {{r4, pc}}

; r0 = ms into the wait: picture ms * N / total into the display buffer, reached by writing the lists up to it over PBUF, only
; forward. Dark at the end. Goes on in dr_flip, which pops what is pushed here.
play_draw:
    ldr r1, =OFF_TOTAL
    ldr r1, [r1]
    cmp r0, r1
    movge r0, #0x4000
    bge draw
    push {{r4, r5, r6, r7, r8, lr}}
    ldr r4, =ANIM_SLOT
    ldrb r2, [r4, #6]
    ldrb r3, [r4, #7]
    orr r2, r2, r3, lsl #8
    mul r0, r2, r0
    bl UDIV
    mov r7, r0
    ldr r5, =OFF_SHOWN
    ldr r6, [r5]
    ldrb r2, [r4, #10]
    ldrb r3, [r4, #11]
    orr r2, r2, r3, lsl #8
    add r8, r4, r2              ; the list table: entry k makes picture k + 1
pd_next:
    cmp r6, r7
    bhs pd_shown
    add r2, r8, r6, lsl #1
    ldrb r0, [r2]
    ldrb r3, [r2, #1]
    orr r0, r0, r3, lsl #8
    add r0, r4, r0
    ldr r1, =PBUF
    ldr r12, =APPLY
    blx r12
    add r6, r6, #1
    b pd_next
pd_shown:
    str r6, [r5]
    ldr r5, =DISPLAY
    ldr r1, =PBUF
    mov r0, r5
    mov r2, #1024
pd_copy:
    ldr r3, [r1], #4
    str r3, [r0], #4
    subs r2, r2, #4
    bne pd_copy
    b dr_flip
.pool
"""


def emergency_source():
    """The emergency exit, a second section; it calls `dark` and `killed` of the first."""
    return f"""
.equ E_STATE, {E_STATE:#x}
.equ E_START, {E_START}
.equ E_LAST, {E_LAST}
.equ E_WAIT, {E_WAIT}
.equ E_FLASH, {E_FLASH}
.equ DATA_WAIT, {DATA_WAIT:#x}
.equ DONE_WAIT, {DONE_WAIT:#x}
.equ FLASH_REST, {FLASH_WRITE + 4:#x}
.equ FLASH_LOCK_COUNT, {SEMAPHORES + 16 * (FLASH_LOCK - 1) + 0xC:#x}
.equ HOLD_OFF, {HOLD_OFF:#x}
.equ HOLD_MS, {HOLD_MS}
.equ STUCK_MS, {STUCK_MS}
.equ GAP_MS, {GAP_MS}
.equ DARK_MS, {DARK_MS}

.org {EMERGENCY_AT:#x}

; PeriodicTask, every 2 ms while the power key is held, in place of the cmp r3, #0 after r3 = CommandTask's busy byte.
; Returns r3 and the flags of that compare; r0 to r2 and r12 are free there.
emergency_tick:
    cmp r3, #0
    bxeq lr
    push {{r3, r4, r5, lr}}
    ldr r4, =TICKS
    ldr r4, [r4]
    ldr r5, =E_STATE
    ldr r0, [r5, #E_LAST]
    str r4, [r5, #E_LAST]
    sub r0, r4, r0
    cmp r0, #GAP_MS
    strhi r4, [r5, #E_START]
    ldr r0, [r5, #E_START]
    sub r0, r4, r0
    ldr r1, =HOLD_MS
    cmp r0, r1
    blo et_out
    bl killed
    cmp r0, #0
    bne et_out
; the driver waits on the card for at least STUCK_MS (0 and the erased word are no wait)
    ldr r0, [r5, #E_WAIT]
    cmp r0, #0
    beq et_out
    cmn r0, #1
    beq et_out
    sub r0, r4, r0
    ldr r1, =STUCK_MS
    cmp r0, r1
    blo et_out
; no flash write in any task, the flash lock free
    ldr r0, [r5, #E_FLASH]
    cmn r0, #1
    bne et_out
    ldr r0, =FLASH_LOCK_COUNT
    ldr r0, [r0]
    cmp r0, #0
    beq et_out
    str r4, [r5, #E_START]
    bl dark
    mov r0, #DARK_MS
    bl WAIT
    ldr r0, =GPIO
    mov r1, #1
    bl HOLD_OFF
et_out:
    pop {{r3, r4, r5, lr}}
    cmp r3, #0
    bx lr

; in place of the driver's calls of its two waits on the card: the tick of the start in E_WAIT, 0 after; r0 to r3 pass through
emergency_data_wait:
    push {{r4, lr}}
    bl wait_start
    bl DATA_WAIT
    b wait_end
emergency_done_wait:
    push {{r4, lr}}
    bl wait_start
    bl DONE_WAIT
wait_end:
    ldr r4, =E_STATE
    mov r12, #0
    str r12, [r4, #E_WAIT]
    pop {{r4, pc}}
wait_start:
    ldr r12, =TICKS
    ldr r12, [r12]
    ldr r4, =E_STATE
    str r12, [r4, #E_WAIT]
    bx lr

; the first word of the flash write branches here: E_FLASH counts down per write in progress, the erased word is none.
; Two tasks can write the flash, so the count runs with interrupts off.
emergency_flash_write:
    push {{r4, r5, r6, lr}}
    ldr r5, =E_STATE
    .word 0xE10F4000            ; mrs r4, cpsr
    orr r6, r4, #0x80
    .word 0xE121F006            ; msr cpsr_c, r6
    ldr r6, [r5, #E_FLASH]
    sub r6, r6, #1
    str r6, [r5, #E_FLASH]
    .word 0xE121F004            ; msr cpsr_c, r4
    bl flash_write_body
    .word 0xE10F4000            ; mrs r4, cpsr
    orr r6, r4, #0x80
    .word 0xE121F006            ; msr cpsr_c, r6
    ldr r6, [r5, #E_FLASH]
    add r6, r6, #1
    str r6, [r5, #E_FLASH]
    .word 0xE121F004            ; msr cpsr_c, r4
    pop {{r4, r5, r6, pc}}
flash_write_body:
    push {{r3, r4, r5, r6, r7, r8, r9, r10, r11, lr}}
    b FLASH_REST
.pool
"""


FIRMWARE_PLACES = ["PANEL", "WAIT_CALL", "WAIT_FUNC", "TICKS", "LEDS", "LEDS_OFF", "DIM_OFF", "LIGHT_R", "LIGHT_G", "LIGHT_B",
                   "BUSY_SITE", "DATA_WAIT", "DATA_CALL_R", "DATA_CALL_W", "DONE_WAIT", "DONE_CALL_R", "DONE_CALL_W", "FLASH_WRITE",
                   "SEMAPHORES", "HOLD_OFF", "UDIV"]     # DISPLAY keeps its address in the synth (the entry says "same")


def use_build(build):
    """For the synth the firmware's places have their own addresses (data/synth-map/); the code and the picture stay where they are."""
    synthaddr.use(globals(), FIRMWARE_PLACES + ["DISPLAY"], build)


def build_code():
    """The picture code: (address, bytes, symbols of both sections)."""
    code = arm.assemble(source())
    (at, data), _, _ = code.sections
    return at, data, code.symbols


def build_emergency():
    """The emergency exit's section: (address, bytes)."""
    _, (at, data), _ = arm.assemble(source()).sections
    return at, data


def build_play():
    """The section of the user's own animation: (address, bytes)."""
    _, _, (at, data) = arm.assemble(source()).sections
    return at, data


def emergency_originals():
    """[(site, the firmware's word there)] of the emergency exit's hooks, for the build use_build() set."""
    return [(BUSY_SITE, 0xE3530000),                                       # cmp r3, #0
            (DATA_CALL_R, bl_word(DATA_CALL_R, DATA_WAIT)), (DATA_CALL_W, bl_word(DATA_CALL_W, DATA_WAIT)),
            (DONE_CALL_R, bl_word(DONE_CALL_R, DONE_WAIT)), (DONE_CALL_W, bl_word(DONE_CALL_W, DONE_WAIT)),
            (FLASH_WRITE, FLASH_FIRST)]


def emergency_hooks(symbols):
    """[(site, original word, new word, kind, chain, note)] of the emergency exit."""
    (busy, cmp_r3), (dr, dr_w), (dw, dw_w), (nr, nr_w), (nw, nw_w), (fw, fw_w) = emergency_originals()
    data, done = symbols["emergency_data_wait"], symbols["emergency_done_wait"]
    rows = [(busy, cmp_r3, bl_word(busy, symbols["emergency_tick"]), "instruction", "power-key",
             "the compare of CommandTask's busy byte in PeriodicTask's power key count: the same compare, and held 8 s while the card driver hangs in a wait the power hold falls, without the save")]
    for site, original, to, what in ((dr, dr_w, data, "data wait, block read"), (dw, dw_w, data, "data wait, block write"),
                                     (nr, nr_w, done, "DATDNE wait, block read"), (nw, nw_w, done, "DATDNE wait, block write")):
        rows.append((site, original, bl_word(site, to), "call", "card-wait",
                     f"the card driver's {what}: the same call, with the tick of its start kept for the emergency exit"))
    rows.append((fw, fw_w, b_word(fw, symbols["emergency_flash_write"]), "instruction", "flash-write",
                 "the first word of the flash write: the same write, counted, so the emergency exit never cuts one"))
    return rows


def file_offset(addr):
    return addr - RAM + HEADER


def bl_word(at, target):
    return struct.unpack("<I", struct.pack("<I", 0xEB000000 | ((target - (at + 8)) >> 2) & 0xFFFFFF))[0]


def b_word(at, target):
    return 0xEA000000 | ((target - (at + 8)) >> 2) & 0xFFFFFF


def start_phase(symbols, e_at, e_code):
    """What runs before the main screen: the flash write's hook and the routine it branches to, with its literal pool."""
    routine = symbols["emergency_flash_write"]
    return [{"file": file_offset(FLASH_WRITE), "length": 4,
             "why": "the first word of every flash write, also at start, now branches to the emergency exit's counter"},
            {"file": file_offset(routine), "length": e_at + len(e_code) - routine,
             "why": "the counter of the flash writes in progress and the literal pool of the section: a flash write at start runs through them"}]


def build_patch(vsb, build="hacktribe"):
    """The patch as a dict; `vsb` is the user's file, read for the hashes of the replaced bytes."""
    use_build(build)
    at, code, symbols = build_code()
    if at != CODE_AT or at + len(code) > CODE_END:
        raise SystemExit(f"code is {len(code):#x} bytes, room for {CODE_END - CODE_AT:#x}")
    frame = frame_bytes(frame_pixels())
    if FRAME_AT + len(frame) > FRAME_END:
        raise SystemExit("the picture does not fit")

    def was(addr, n):
        return vsb[file_offset(addr):file_offset(addr) + n]

    def free(addr, n):
        if was(addr, n) != b"\xff" * n:
            raise SystemExit(f"{addr:#x}..{addr + n:#x} is not free in this VSB")
        return sha(was(addr, n))

    if struct.unpack("<I", was(WAIT_CALL, 4))[0] != bl_word(WAIT_CALL, WAIT_FUNC):
        raise SystemExit("the wait call of the power-off handler is not where the patch expects it in this VSB")
    hook = struct.pack("<I", bl_word(WAIT_CALL, symbols["power_off_wait"]))
    e_at, e_code = build_emergency()
    if e_at != EMERGENCY_AT or e_at + len(e_code) > EMERGENCY_END:
        raise SystemExit(f"the emergency exit is {len(e_code):#x} bytes, room for {EMERGENCY_END - EMERGENCY_AT:#x}")
    p_at, p_code = build_play()
    if p_at != PLAY_AT or p_at + len(p_code) > PLAY_END:
        raise SystemExit(f"the user's animation is {len(p_code):#x} bytes, room for {PLAY_END - PLAY_AT:#x}")
    free(E_STATE, 16)
    free(OFF_ACTIVE, OFF_END - OFF_ACTIVE)
    load_bar_id = "load-bar-synth" if build == "synth" else "load-bar"
    e_changes, e_hooks = [], []
    for site, original, word, kind, chain, note in emergency_hooks(symbols):
        if struct.unpack("<I", was(site, 4))[0] != original:
            raise SystemExit(f"{site:#x} is not the word the emergency exit expects in this VSB")
        e_changes.append({"file": file_offset(site), "bytes": struct.pack("<I", word).hex(), "expect": sha(was(site, 4)), "note": note})
        e_hooks.append({"site": f"0x{site:08X}", "kind": kind, "chain": chain, "position": "replace" if kind == "call" else "before",
                        "swallow": False, "note": note})
    return {
        "format": "gelumpe-patch", "version": 1, "id": "power-off",
        "name": "Blechy beim Ausschalten",
        "builds": ["synth"] if build == "synth" else ["hacktribe", "stock"],
        "changes": [
            {"file": file_offset(CODE_AT), "bytes": code.hex(), "expect": free(CODE_AT, len(code)),
             "note": "power-off picture: the wait of the power-off handler draws the moment of the sequence every 2 ms"},
            {"file": file_offset(FRAME_AT), "bytes": frame.hex(), "expect": free(FRAME_AT, len(frame)),
             "note": "the power-off picture, 1024 bytes of display buffer: Blechy waving and his line"},
            {"file": file_offset(WAIT_CALL), "bytes": hook.hex(), "expect": sha(was(WAIT_CALL, 4)),
             "note": "the wait call of the power-off handler goes through the picture code"},
            {"file": file_offset(EMERGENCY_AT), "bytes": e_code.hex(), "expect": free(EMERGENCY_AT, len(e_code)),
             "note": "emergency exit: the power key held 8 s while a command waits on a card that does not answer lets go of the power hold"},
            {"file": file_offset(PLAY_AT), "bytes": p_code.hex(), "expect": free(PLAY_AT, len(p_code)),
             "note": "the user's own power-off animation (Media/poweroff.blla) from RAM: its pictures once, at most 3 s"},
            *e_changes,
        ],
        "hooks": [
            {"site": f"0x{WAIT_CALL:08X}", "kind": "call", "chain": "power-off",
             "position": "replace", "swallow": False,
             "note": "does the original wait in slices of 2 ms and draws between them, up to 3 s with the user's own animation, then turns the LEDs and the display light off with the calls the handler makes after the power hold; with EXIT held at power-on it is the original wait"},
            *e_hooks,
        ],
        "startPhase": start_phase(symbols, e_at, e_code),
        "ram": [ramdecl.area(OFF_ACTIVE, OFF_END - OFF_ACTIVE, "1 while the sequence runs, read by the look of the loading bar; whether ANIM_SLOT holds the user's animation, the picture shown, its time",
                             "tools/patch/power_off.py:OFF_END"),
                ramdecl.area(E_STATE, 16, "the emergency exit: start and last tick of the count, start of the card wait, flash writes in progress",
                             "tools/patch/power_off.py:E_STATE")],
        "shares": [ramdecl.share(ANIM_SLOT, ANIM_SLOT_BYTES, load_bar_id, "read only: the user's power-off animation, read there once the loading animation is over", "tools/patch/power_off.py:ANIM_SLOT"),
                   ramdecl.share(PBUF, 1024, load_bar_id, "the picture of the user's animation, once the loading animation is over", "tools/patch/power_off.py:PBUF")],
    }


def main():
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--vsb", required=True, type=Path)
    p.add_argument("--build", choices=["hacktribe", "synth"], default="hacktribe", help="synth: the blue Electribe 2's file, with the places of data/synth-map/")
    p.add_argument("--out", type=Path)
    p.add_argument("--png", type=Path, help="write the picture as the LCD shows it")
    p.add_argument("--listing", action="store_true")
    a = p.parse_args()
    raw = a.vsb.read_bytes()
    if len(raw) != 0x200100:
        raise SystemExit("a VSB has 0x200100 bytes")
    use_build(a.build)
    patch = build_patch(raw, a.build)
    if a.listing:
        at, code, symbols = build_code()
        print(f"section {at:#x} + {len(code):#x} bytes")
        for name, addr in sorted(symbols.items(), key=lambda kv: kv[1]):
            print(f"  {addr:#010x} {name}")
    if a.png:
        write_png(a.png, frame_pixels())
    text = json.dumps(patch, indent=1) + "\n"
    if a.out:
        a.out.write_text(text)
    elif not a.listing and not a.png:
        sys.stdout.write(text)


if __name__ == "__main__":
    main()
