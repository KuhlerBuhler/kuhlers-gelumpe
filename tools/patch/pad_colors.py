"""Builds the pad colour patch for firmware 2.02 (Hacktribe and Korg's build): the pads' red and blue get colours of the user's choice.

The firmware lights a pad with two LEDs, red (0x2C + 2n) and blue (0x2D + 2n). Red is what the pad shows (the part plays, the
pad is held, a step), blue the selected part; both together are pink. The patch sends other LEDs for the same meaning:

    PART colour      what the firmware shows in red: red, blue or pink
    SELECT colour    what it shows in blue: red, blue or pink, never the PART colour
    both at once     the colour that is left (pink pads and a blue cursor overlap in red), or the OVERLAP colour chosen in the
                     BLECH menu (device 18.10.)

Chords (device 18.10.): in SEQUENCER mode a step of a Poly part that starts 2 or more notes takes pink as its PART colour (the
colour that is left when PART or SELECT is pink), so the pads show where chords play. For that the pads go through the colours
also with the firmware's red and blue; every other pad then gets exactly the firmware's values. On the synth too, measured in the
emulator on 24.10. (docs/messungen/2026-10-24-blau-shortcuts-akkorde.md).

Tied notes (device wish 17.10.): in SEQUENCER mode a step that continues the note of the step before it (both on, that one's gate
TIE, the same first note) is the tail of a tied note: it takes the same pink at a half, a quarter and from the third step on an
eighth of the brightness, so the trigger stands out and the tail shows how far the note is held. When the firmware sends a pad,
the pads behind it go out again where their tail changed (a tie set on one step changes the next pad, which the firmware does not
send). Sampler only, with the chords.

The selected pad (Pascal's wish 08.12.): in SEQUENCER mode the firmware lights the pad of the selected part in blue (manager +
0xB60; Part < and Part > move it, a pad in TRIGGER mode selects its part). On it the colours of a step swap: one note and a tail
take the overlap (the colour left, pink, at full brightness), a chord the PART colour (red), an empty step stays in SELECT.

The viewed pattern (decision 29.10., docs/messungen/2026-10-29-vorschau-pads.md): while the pattern switch shows another pattern
on the pads (its display cell is not the pattern in RAM's accessor), every pad of PART MUTE and SEQUENCER takes the chords' colour,
the cursor over a lit pad the colour that is left, so the pads of the viewed pattern differ from the playing one's.

The firmware's own values stay as they are (the LED manager's first table and its copy); only what goes to the panel changes, at
the one place every LED message passes (0xC00876A8, the end of 0xC00875F4, branch to the sender 0xC0087578). When one LED of a pad
changes, the other may have to change too (it takes the overlap colour or gives it back), so the hook sends that one as well.
With the default colours (red, blue) or no setting written only the chords change; with EXIT held at power-on nothing does. Nothing goes to flash.

Power save: while the firmware dims the backlight (its flag 0xC00F9310, set by 0xC0028AB4), every LED goes out dimmed by the
BLECH page POWER SAVE, LED DIMMING (stages 5 brightest to 1 dimmest, 0 off, 2 when never set, on a curve the eye sees in even
steps, LED_DIM_KEEP; the
panel takes levels: the plugin Pulsieren pulses smoothly on the device, 18.10.); the knob LEDs too, unless KNOB LEDS is OFF (then dark, as without power
save; device test 15.11.: they went dark in power save whatever KNOB LEDS said, and ON did not bring them back). The hook at the start
of 0xC0028AB4 runs the firmware's function and sends every LED again when the state changed, so the pads dim and come back
at once. With EXIT held at power-on nothing of this happens.

KNOB LEDS (BLECH page under CUSTOMIZATION, LED; wish 12.11.): OFF sends the five knob LEDs 0 to 4 (VALUE, SAMPLE/OSC, CUTOFF,
MOD TYPE, IFX TYPE) dark, whatever the firmware wants there; the firmware's own values stay, ON sends them again (in power save
dimmed like every other LED). The word
S_KNOB is FF (never written, ON) until the menu reads the settings file, so with EXIT held at power-on they light as stock.

    python3 tools/patch/pad_colors.py --vsb SYSTEM.VSB [--out data/patches/pad-colors.json]
    python3 tools/patch/pad_colors.py --vsb BLUE.VSB --build synth [--out data/patches/pad-colors-synth.json]

The blue Electribe 2 (the synth) has the same LED manager and the same power save switch, instruction for instruction
(data/synth-map/pad-colors.json); its build uses those places and keeps the code and the state where they are.
"""

import argparse
import hashlib
import json
import re
import struct
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

import arm  # noqa: E402
import ramdecl  # noqa: E402
import synthaddr  # noqa: E402

HEADER = 0x100
RAM = 0xC0000000

CODE_AT = 0xC018B000            # free (FF) in the image, behind the dice (0xC018A000 to 0xC018B000)
CODE_END = 0xC018BF00            # up to the state (0xC018BE00 until the tie cache, 14.11.)
STATE = 0xC018BF00              # run time state, in RAM only; FF there means "nothing"
STATE_END = 0xC018BF90
S_SETTING, S_SENT = 0, 0x10     # the setting word; 32 bytes: the brightness last sent for each pad LED
PC_SETTING = STATE + S_SETTING  # the BLECH menu writes PART | SELECT << 4 (0 red, 1 blue, 2 pink); FFFFFFFF never written
RED, BLUE, PINK = 0, 1, 2

S_CPASS = 0x40                  # byte: 1 inside pc_tail with the tie cache's key not yet checked, 2 checked, else the cache is not used
S_CKEY = 0x44                   # the key the cached results belong to (even; FFFFFFFF never written)
S_CVALID = 0x48                 # bit n: the result for pad n is in S_CACHE
S_CACHE = 0x4C                  # 16 words: pc_chord's result for each pad
S_IDLE = 0x8C                   # byte: the percent IDLE POWER SAVE keeps (script_idle.s:PC_IDLE writes it), FF never written
_PC_IDLE = re.search(r"\.equ PC_IDLE, PC_CODE \+ (0x[0-9A-Fa-f]+)", Path(__file__).with_name("script_idle.s").read_text())
assert _PC_IDLE and CODE_AT + int(_PC_IDLE[1], 16) == STATE + S_IDLE < STATE_END, "script_idle.s:PC_IDLE must be STATE + S_IDLE"
# LED DIMMING: the page shows the brightness the LEDs keep in power save as a stage 0 to 5 (Pascal's decision 08.12.: 5 the brightest,
# 1 the dimmest that still lights, 0 off; until then the page counted the other way, 0 not dimmed to 5 darkest, and before 03.12.
# it showed percent). The patch keeps a code 0 to 11 in bits 12 to 15 of the setting word, the percent a BLECH up to 1.4.x dimmed
# by (LED_DIM_PERCENT; 0, a setting never written, was 75). Each code goes out as the stage nearest to it (LED_DIM_STEP, a tie takes
# the lighter stage, 75 and never written the default stage 2, only 100 is off, as it was in 1.4.x), so a file from before shows its
# stage at once and keeps its bytes until the next WRITE stores the stage's own code (LED_DIM_CODE). The part of the brightness a
# stage keeps, in 256ths, (brightness * keep + 255) >> 8 (LED_DIM_LEVEL, also the levels of a tie's tail, pc_stages): the panel shows
# 128 to 255 alike (device 01.12.: 0 to 50 percent of a linear scale looked undimmed), so the curve starts at 96 for 10 percent and
# every further 10 percent keeps 0.7 of the one before (perceptual, not linear). The stages take every second point of it, 0, 10,
# 30, 50, 70 percent, so each keeps about half of the one above; 2 is the 50 percent of 1.5 test builds (23 of 255).
LED_DIM_PERCENT = (75, 80, 90, 100, 0, 10, 20, 30, 40, 50, 60, 70)
LED_DIM_STEPS = (100, 70, 50, 30, 10, 0)        # the percent each stage 0 to 5 dims by
LED_DIM_DEFAULT = 2
LED_DIM_STEP = tuple(LED_DIM_DEFAULT if p == 75 else 0 if p == 100 else
                     min(range(1, len(LED_DIM_STEPS)), key=lambda k: (abs(LED_DIM_STEPS[k] - p), -k)) for p in LED_DIM_PERCENT)
LED_DIM_CODE = tuple(LED_DIM_PERCENT.index(75 if k == LED_DIM_DEFAULT else p) for k, p in enumerate(LED_DIM_STEPS))
LED_DIM_LEVEL = tuple(0 if p == 100 else 255 if p == 0 else round(96 * 0.7 ** ((p - 10) / 10)) for p in LED_DIM_STEPS)
LED_DIM_KEEP = tuple(LED_DIM_LEVEL[k] for k in LED_DIM_STEP)
assert all(LED_DIM_STEP[c] == k for k, c in enumerate(LED_DIM_CODE)), "a stage's own code must read back as that stage"
assert LED_DIM_LEVEL == (0, 11, 23, 47, 96, 255), LED_DIM_LEVEL
# A tie's tail (pc_chord, pm_colour): its share of the brightness goes out as the stage nearest to it on the same curve (the
# geometric middle between two stages splits them), never below stage 1, so a pad whose note still sounds never looks dark
# (tester report 08.12.: on long ties the last pads of a tail fell to 31 and 15 of 255 and looked dark).
TAIL_SPLITS = tuple(round((LED_DIM_LEVEL[k] * LED_DIM_LEVEL[k + 1]) ** 0.5) for k in range(len(LED_DIM_LEVEL) - 2, 0, -1))


def tail_level(value):
    """The brightness a tail with share `value` of the firmware's brightness (0 to 255) goes out with: the nearest lit stage."""
    for split, level in zip(TAIL_SPLITS + (0,), LED_DIM_LEVEL[:0:-1]):
        if value >= split:
            return level


def led_dim(value, step, idle=100):
    """The brightness a LED goes out with while dimmed: LED DIMMING stage `step` 0 to 5 (rounded up, so a lit LED stays lit unless
    the stage is 0), with IDLE POWER SAVE keeping `idle` percent the darker of the two."""
    return (value * min(LED_DIM_KEEP[LED_DIM_CODE[step]], idle * 41 >> 4) + 255) >> 8


KILL_SWITCH = 0x2000            # EXIT held at power-on (bit 13, measured on the device 10.10.)

SEND_TAIL = 0xC00876A8          # b 0xC0087578: the end of the LED manager's send function, the message is built
SEND_TAIL_WORD = 0xEAFFFFB2
SENDER = 0xC0087578             # (sender object, message): sends message[0] (LED) with brightness message[2] to the panel
DIM_SWITCH = 0xC0028AB4         # (dim): the firmware's power save switch, ldr r3, [pc, #0x44] (its flag 0xC00F9310)
DIM_SWITCH_WORD = 0xE59F3044
DIM_BODY = 0xC0028AB8           # the rest of it: sets the flag and returns, or clears it and lights the backlight
S_DIM = 0x38                    # the power save state the LEDs were last sent for
S_PEND = 0x3C                   # 1: every LED is due to go out again, from the next LED message of the firmware on (pc_tail)
S_KNOB = 0x04                   # KNOB LEDS: 0 OFF (the knob LEDs go out dark), anything else ON (FF: never written)
DIM_FLAG = 0xC00F9310           # byte: not 0 while the firmware dims for power save (the literal behind the switch)
FIRMWARE_PLACES = ["SEND_TAIL", "SENDER", "DIM_SWITCH", "DIM_BODY", "DIM_FLAG"]
BUILD = "hacktribe"


def use_build(build):
    """For the synth the firmware's places have their own addresses (data/synth-map/); the code and the state stay where they are."""
    global BUILD
    BUILD = build
    synthaddr.use(globals(), FIRMWARE_PLACES, build)


def sha(data):
    return hashlib.sha256(data).hexdigest()


SOURCE = """
.equ KNOB_LAST, 4             ; LEDs 0 to 4: the five knob LEDs (docs/messungen/2026-10-13-led-inventur.md)
.equ PANEL, 0xC033E6F8          ; pointer to the panel object, +0x18 the keys held at power-on
.equ SENDER, @SENDER@
.equ MSG_AT, 0xB4C              ; manager + 0xB4C: the message {LED, flag, brightness}; + 0xB54 the sender object
.equ SENDOBJ_AT, 0xB54
.equ LED_VALUE, 0x4E            ; manager + 0x4E + 8 * led: the brightness the firmware wants
.equ LED_PAD_FIRST, 0x2C
.equ KILL, @KILL@
.equ STATE, @STATE@
.equ S_SETTING, @S_SETTING@
.equ S_SENT, @S_SENT@
.equ S_MSG, 0x30                ; our own message for the other LED of a pad
.equ S_DIM, @S_DIM@             ; the power save state the LEDs were last sent for (FF at start)
.equ S_PEND, @S_PEND@           ; 1 while every LED is due to go out again (set at start, done by the next pass through pc_tail)
.equ S_KNOB, @S_KNOB@           ; KNOB LEDS: 0 OFF, anything else ON
.equ S_CPASS, @S_CPASS@         ; the tie cache (pch_cache): pass state, key, valid bits, 16 results
.equ S_CKEY, @S_CKEY@
.equ S_CVALID, @S_CVALID@
.equ S_CACHE, @S_CACHE@
.equ S_IDLE, @S_IDLE@           ; the percent of IDLE POWER SAVE (script_idle.s), 100 and FF keep all
.equ MGR, 0xC03404C0            ; pointer to the screen manager, +0x2C the screen that is up (1 the main screen)
.equ LED_MODE_AT, 0x4F          ; manager + 0x4F + 8 * led: the second byte of the message
.equ METER_FIRST, 0x4C          ; the bottom RGB LEDs 0x4C to 0x57: the meter's own, not sent again here
.equ DIM_FLAG, 0xC00F9310       ; byte: not 0 while the firmware dims the backlight for power save
.equ DIM_BODY, @DIM_BODY@
.equ LED_COUNT, 0x58            ; LEDs 0 to 87

.equ LEDMGR_PTR, 0xC0345A1C
.equ CHORD, @CHORD@             ; 1: the steps of a poly part that start 2 or more notes show pink in SEQUENCER mode (device 18.10.)
.equ CHORD_PATTERN, @CHORD_PATTERN@ ; pointer to the pattern in RAM, its file at + 4
.equ VIEW_CELL, @VIEW_CELL@     ; pointer to the pattern's accessor the display reads (tools/patch/pattern_switch.py), +4 the pattern it shows
.equ CHORD_MODEL, @CHORD_MODEL@ ; pointer to the sequencer model, + 0x344 the bar section the pads show (0 to 3)
.equ MODE_AT, 0xB58             ; manager + 0xB58: the pad mode (4 SEQUENCER), + 0xB60 the selected part
.equ PART_AT, 0xB60
.equ PCH_UNIFORM, 0            ; local word in pc_chord's stack frame
.equ PCH_SLOT, 4               ; local word: pad + 1 whose result pch_out puts in the tie cache, 0 none
.equ LED_SEND, 0xC00875F4       ; (manager, led, force)

.org @CODE_AT@
; ===================================================== the BLECH menu's entries (script_menu.s, PC_CODE)
    b pc_from_look              ; +0  (look word of the settings file): the colours from bits 2 to 3 and 29 to 30
    b pc_to_look                ; +4  -> those bits for the current colours
    b pc_step                   ; +8  (kind 24 PAD COLOR or 25 SELECT COLOR, steps of the dial): the next colour
    b pc_texts                  ; +12 (kind) -> r0 = title, r1 = the colour's name
    b pc_over_set               ; +16 (OVERLAP 0 the colour left, 1 red, 2 blue, 3 pink): stored, the pads sent again later
    b pc_over_get               ; +20 -> r0 = OVERLAP
    b pc_keep_set               ; +24 (LED DIMMING code 0 to 11, LED_DIM_CODE; 0 the default stage 2): stored, the LEDs sent again later
    b pc_keep_get               ; +28 -> r0 = the LED DIMMING code (script_menu.s:led_dim_step turns it into the stage)
b pc_colour_get             ; +32 (kind 24 PAD COLOR or 25 SELECT COLOR) -> r0 = its colour, 0 red, 1 blue, 2 pink
b pc_colour_set             ; +36 (kind, colour): stored, the pads sent again later; a colour the other kind has swaps the two
b pc_knob_set               ; +40 (KNOB LEDS 1 OFF or 0 ON, r1 = 1 send them now): stored
b pc_knob_get               ; +44 -> r0 = 1 when KNOB LEDS is OFF (0 ON, as menu_pc_call returns where the set has no pad colours)
b pc_send_all               ; +48 every LED sent again now (a page changed OVERLAP or LED DIMMING)

; r0 = 1 OFF or 0 ON, r1 = 1 from a page or a plugin (the five knob LEDs go out at once), 0 from the settings file (the menu reads it
; before the LED manager runs at start: every LED goes out again with the next LED message, as pc_set does). Keeps r4 to r11.
pc_knob_set:
    ldr r12, =STATE
    cmp r0, #0
    moveq r0, #1
    movne r0, #0
    str r0, [r12, #S_KNOB]
    cmp r1, #0
    moveq r0, #1
    streq r0, [r12, #S_PEND]
    bxeq lr
    mov r0, #0
    mov r1, #KNOB_LAST + 1
    b pc_send_leds

; r0 = the first LED, r1 = the one behind the last: each goes out again through the firmware's send function (and so through
; pc_tail). Keeps r4 to r11.
pc_send_leds:
    push {r4, r5, r6, lr}
    mov r5, r0
    mov r6, r1
    ldr r4, =LEDMGR_PTR
    ldr r4, [r4]
psl_led:
    cmp r4, #0
    cmpne r5, r6
    beq psl_out
    mov r0, r4
    mov r1, r5
    mov r2, #1
    bl LED_SEND
    add r5, r5, #1
    b psl_led
psl_out:
    pop {r4, r5, r6, pc}

; From a page of the menu (OVERLAP, LED DIMMING): every LED goes out again at once through the firmware's send function and so
; through pc_tail, in the new setting. The resend S_PEND leaves for later waits for the main screen, so in the menu the LEDs kept
; the old setting until the menu was left (device test 15.11.). Keeps r4 to r11.
pc_send_all:
    ldr r12, =STATE
    mov r0, #0
    str r0, [r12, #S_PEND]
    mov r1, #LED_COUNT
    b pc_send_leds

pc_knob_get:
    ldr r12, =STATE
    ldr r0, [r12, #S_KNOB]
    cmp r0, #0
    moveq r0, #1
    movne r0, #0
    bx lr

; r0 = an LED, r2 = its brightness -> r2 = 0 when it is a knob LED and KNOB LEDS is OFF. Keeps every other register.
pc_knob_dark:
    cmp r0, #KNOB_LAST
    bxhi lr
    push {r12}
    ldr r12, =STATE
    ldr r12, [r12, #S_KNOB]
    cmp r12, #0
    moveq r2, #0
    pop {r12}
    bx lr

; -> r0 = PART, r1 = SELECT; never written (or nonsense) is red and blue. Clobbers r12.
pc_colours:
    ldr r12, =STATE
    ldr r12, [r12, #S_SETTING]
    and r0, r12, #15
    mov r1, r12, lsr #4
    and r1, r1, #15
    cmp r0, #2
    cmpls r1, #2
    bhi pcc_default
    cmp r0, r1
    bxne lr
pcc_default:
    mov r0, #0
    mov r1, #1
    bx lr

; r0 = PART, r1 = SELECT: stored only. At start (the settings file) nothing may be sent yet: on the synth the menu reads the
; settings before the LED manager runs, and a send from there never came back (emulator, 18.10.); the firmware sends the pads
; itself once its screen is up, through pc_tail and so in these colours. Keeps r1 to r11.
pc_set:
    orr r0, r0, r1, lsl #4
    ldr r12, =STATE
    ldr r1, [r12, #S_SETTING]   ; OVERLAP (bits 8 to 9) stays; never written is none
    cmn r1, #1
    moveq r1, #0
    and r1, r1, #0xF300         ; and the LED DIMMING code (bits 12 to 15)
    orr r0, r0, r1
    str r0, [r12, #S_SETTING]
    mov r0, #1
    str r0, [r12, #S_PEND]
    bx lr

; r0 = PART, r1 = SELECT: stored, and every pad LED sent again (a page of the menu changed them). Keeps r4 to r11.
pc_store:
    orr r0, r0, r1, lsl #4
    ldr r12, =STATE
    ldr r1, [r12, #S_SETTING]
    cmn r1, #1
    moveq r1, #0
    and r1, r1, #0xF300
    orr r0, r0, r1
    str r0, [r12, #S_SETTING]
    mov r0, #LED_PAD_FIRST
    mov r1, #LED_PAD_FIRST + 32
    b pc_send_leds

; SELECT in the file is 0 blue, 1 red, 2 pink, so that a file without it (0) is the firmware's blue
; r0 = OVERLAP 0 to 3: into bits 8 to 9 of the setting word, the colours as they are; the pads go out again with the next
; LED message (S_PEND), as at start. Keeps r1 to r11.
pc_over_set:
    ldr r12, =STATE
    ldr r2, [r12, #S_SETTING]
    cmn r2, #1
    moveq r2, #0x10             ; never written: red and blue
    bic r2, r2, #0x300
    and r0, r0, #3
    orr r2, r2, r0, lsl #8
    str r2, [r12, #S_SETTING]
    mov r2, #1
    str r2, [r12, #S_PEND]
    bx lr

pc_over_get:
    ldr r12, =STATE
    ldr r0, [r12, #S_SETTING]
    cmn r0, #1
    moveq r0, #0
    mov r0, r0, lsr #8
    and r0, r0, #3
    bx lr

; r0 = the LED DIMMING code 0 to 11 (LED_DIM_CODE): into bits 12 to 15 of the setting word; the LEDs go out again with the next LED
; message (S_PEND). Keeps r1 to r11.
pc_keep_set:
    ldr r12, =STATE
    ldr r2, [r12, #S_SETTING]
    cmn r2, #1
    moveq r2, #0x10
    bic r2, r2, #0xF000
    cmp r0, #11
    movhi r0, #0
    orr r2, r2, r0, lsl #12
    str r2, [r12, #S_SETTING]
    mov r2, #1
    str r2, [r12, #S_PEND]
    bx lr

pc_keep_get:
    ldr r12, =STATE
    ldr r0, [r12, #S_SETTING]
    cmn r0, #1
    moveq r0, #0
    mov r0, r0, lsr #12
    and r0, r0, #15
    cmp r0, #11
    movhi r0, #0
    bx lr

; r0 = kind 24 (PART) or 25 (SELECT) -> r0 = its colour. Keeps r2 to r11.
pc_colour_get:
    push {lr}
    mov r2, r0
    bl pc_colours
    cmp r2, #24
    movne r0, r1
    pop {pc}

; r0 = kind 24 (PART) or 25 (SELECT), r1 = the colour 0 to 2: stored as pc_set stores it (the pads go out again with the next LED
; message). PART and SELECT are never the same: when the colour is the other kind's, that one takes this kind's old colour.
; Keeps r4 to r11.
pc_colour_set:
    push {lr}
    mov r2, r0
    mov r3, r1
    bl pc_colours
    cmp r2, #24
    bne pcs_select
    cmp r3, r1
    moveq r1, r0
    mov r0, r3
    b pcs_store
pcs_select:
    cmp r3, r0
    moveq r0, r1
    mov r1, r3
pcs_store:
    bl pc_set
    pop {pc}

pc_from_look:
    mov r1, r0, lsr #29
    and r1, r1, #3
    ldr r2, =sel_from_file
    ldrb r1, [r2, r1]
    mov r0, r0, lsr #2
    and r0, r0, #3
    cmp r0, #2
    movhi r0, #0
    cmp r0, r1
    moveq r0, #0
    moveq r1, #1
    b pc_set

pc_to_look:
    push {lr}
    bl pc_colours
    ldr r2, =sel_from_file      ; the table is its own inverse
    ldrb r1, [r2, r1]
    mov r0, r0, lsl #2
    orr r0, r0, r1, lsl #29
    pop {pc}

pc_step:
    push {r4, r5, r6, lr}
    mov r4, r0
    cmp r1, #0
    movgt r5, #1
    movle r5, #2                ; down is two steps up, modulo 3
    bl pc_colours
    cmp r4, #24
    moveq r6, r0                ; the colour that moves
    movne r6, r1
    moveq r3, r1                ; the one it may not take
    movne r3, r0
    add r6, r6, r5
    cmp r6, #3
    subhs r6, r6, #3
    cmp r6, r3
    addeq r6, r6, r5
    cmp r6, #3
    subhs r6, r6, #3
    cmp r4, #24
    moveq r0, r6
    movne r1, r6
    bl pc_store
    pop {r4, r5, r6, pc}

pc_texts:
    push {r4, lr}
    mov r4, r0
    bl pc_colours
    cmp r4, #24
    movne r0, r1
    ldr r2, =colour_names
    ldr r1, [r2, r0, lsl #2]
    cmp r4, #24
    ldreq r0, =str_pad
    ldrne r0, =str_select
    pop {r4, pc}

sel_from_file:
    .byte 1, 0, 2, 0
str_pad:
    .asciz "PAD COLOR"
str_select:
    .asciz "SELECT COLOR"
str_red:
    .asciz "RED"
str_blue:
    .asciz "BLUE"
str_pink:
    .asciz "PINK"
.align 4
colour_names:
    .word str_red, str_blue, str_pink

; r0 = the setting word when the colours are not the default and the patch is on, else -1. Clobbers r0 to r2 and r12.
pc_active:
    ldr r12, =PANEL
    ldr r12, [r12]
    cmp r12, #0
    beq pa_no
    ldr r0, [r12, #0x18]
    tst r0, #KILL
    bne pa_no
    ldr r12, =STATE
    ldr r0, [r12, #S_SETTING]
    and r1, r0, #15             ; PART
    mov r2, r0, lsr #4
    and r2, r2, #15             ; SELECT
    cmp r1, #2
    bhi pa_no
    cmp r2, #2
    bhi pa_no
    cmp r1, r2
    beq pa_no
    mov r12, r0, lsr #8         ; an OVERLAP other than the colour left or pink differs from the firmware even with red and blue
    and r12, r12, #3
    cmp r12, #1
    cmpne r12, #2
    beq pa_yes
    cmp r1, #0                  ; red and blue are what the firmware does
    cmpeq r2, #1
    beq pa_no
pa_yes:
    mov r0, r0, lsl #22
    mov r0, r0, lsr #22
    bx lr
pa_no:
    mvn r0, #0
    bx lr

; r4 = manager, r8 = the red LED of a pad, r6 = setting -> r0 = red to send, r1 = blue to send. Clobbers r2, r3, r12.
pc_map:
    push {r6, r7, lr}
    bl pc_chord
    mov r7, r0                          ; 3 to 258: a tail step
    cmp r0, #0
    bne pm_chord
    mov r12, r6, lsl #22                ; the firmware's red and blue without OVERLAP: its own values, as they are
    mov r12, r12, lsr #22
    cmp r12, #0x10
    bne pm_go
    add r12, r4, r8, lsl #3
    ldrb r0, [r12, #LED_VALUE]
    ldrb r1, [r12, #LED_VALUE + 8]
    pop {r6, r7, pc}
pm_chord:                               ; a chord: pink as the PART colour, or the colour left when PART or SELECT is pink
    cmp r7, #2                          ; a pad of the viewed pattern: the same colour, the cursor over a lit pad in the
    beq pm_chord_part                   ; overlap colour, so the selected part still shows whether it is lit
    add r12, r4, r8, lsl #3             ; the selected pad swaps the colours of a step (Pascal's wish 08.12.): on a tail as on
    ldrb r3, [r12, #LED_VALUE + 8]      ; one note, the firmware's red and blue (the colour left, full brightness), on a chord
    cmp r3, #0                          ; the PART colour (the chord's own colour left would hide the cursor, device 20.10.)
    beq pm_chord_part
    cmp r7, #1
    bne pm_go
    ldrb r2, [r12, #LED_VALUE]
    cmp r3, r2
    movhi r2, r3
    and r0, r6, #15
    b pm_colour
pm_chord_part:
    and r0, r6, #15
    mov r1, r6, lsr #4
    and r1, r1, #15
    cmp r0, #2
    cmpne r1, #2
    moveq r2, #3
    subeq r2, r2, r0
    subeq r2, r2, r1
    movne r2, #2
    bic r6, r6, #15
    orr r6, r6, r2
pm_go:
    add r12, r4, r8, lsl #3
    ldrb r2, [r12, #LED_VALUE]          ; what the firmware wants in red
    ldrb r3, [r12, #LED_VALUE + 8]      ; and in blue
    and r0, r6, #15                     ; PART
    mov r1, r6, lsr #4                  ; SELECT
    and r1, r1, #15
    cmp r2, #0
    beq pm_blue
    cmp r3, #0
    beq pm_part
    mov r12, r6, lsr #8                 ; both: OVERLAP when chosen, else the colour that is left, 3 - PART - SELECT
    ands r12, r12, #3
    subne r12, r12, #1
    cmpne r12, r0                       ; an OVERLAP equal to PART would hide the cursor: the colour left instead
    movne r0, r12
    bne pm_both
    rsb r0, r0, #3
    sub r0, r0, r1
pm_both:
    cmp r3, r2
    movhi r2, r3                        ; brightness: the brighter of the two
    b pm_colour
pm_part:
    b pm_colour
pm_blue:
    cmp r3, #0
    moveq r0, #0
    beq pm_colour
    mov r0, r1
    mov r2, r3
pm_colour:                              ; r0 = colour, r2 = brightness
    cmp r7, #3                          ; a tail step without the cursor on it: its share of the brightness
    blo pm_lit
    cmp r3, #0
    bne pm_lit
    cmp r2, #0
    beq pm_lit
    sub r12, r7, #2
    mul r2, r12, r2
    mov r2, r2, lsr #8
    ldr r12, =pc_stages                 ; on the nearest stage of LED DIMMING's curve, at least stage 1 (TAIL_SPLITS)
pm_stage:
    ldrb r1, [r12], #2
    cmp r2, r1
    blo pm_stage
    ldrb r2, [r12, #-1]
pm_lit:
    mov r1, #0
    cmp r0, #1                          ; blue or pink: the blue LED
    movhs r1, r2
    cmp r0, #1                          ; red or pink: the red LED
    moveq r0, #0
    movne r0, r2
    pop {r6, r7, pc}

; r4 = manager, r8 = the red LED of a pad -> in SEQUENCER mode, for the pad's step of the selected part (in the bar section the
; pads show): r0 = 1 when the part is Poly 1 or 2 and 2 or more notes start on the step; r0 = 3 to 258 when no
; note starts there but notes tied over from the steps before still sound (device wish 17.10. and 19.10.): the brightness is
; (r0 - 2) / 256 of the firmware's, the sum over those notes of how much of each one is still to come (a note held over L steps
; gives its k-th step behind the trigger (L - k) / L), so a tail fades out over its length (pm_colour puts it on the lit stages of
; LED DIMMING, at least stage 1) and two notes that overlap add up;
; else 0. A note is tied from the step before when both steps are on, that one's gate is TIE (127) and both hold the note.
; While another pattern is viewed (tools/patch/pattern_switch.py: the display's accessor is not the one of the pattern in RAM)
; every pad of PART MUTE and SEQUENCER shows that pattern: r0 = 2, the chord's colour, so its pads differ from the playing
; pattern's (Pascal's decision 29.10.).
; Inside pc_tail the results of the steps' pass are kept per pad (pch_cache) until the part's bytes, the part, the pattern or the bar
; section change. Clobbers r0 to r3 and r12. Writes only its stack frame and the tie cache.
pc_chord:
    mov r0, #CHORD
    cmp r0, #0
    bxeq lr
    push {r4-r11, lr}
@CHORD_STACK@
    ldr r0, [r4, #MODE_AT]
    cmp r0, #0
    cmpne r0, #4
    bne pch_no
    ldr r2, =CHORD_PATTERN
    ldr r2, [r2]
    ldr r3, =VIEW_CELL
    ldr r3, [r3]
    cmp r2, #0
    cmpne r3, #0
    beq pch_live
    add r2, r2, #0x4000         ; the accessor inside the pattern in RAM
    add r2, r2, #0xC
    cmp r2, r3
    movne r0, #2
    bne pch_out
pch_live:
    ldr r0, [r4, #MODE_AT]
    cmp r0, #4
    bne pch_no
    ldr r1, [r4, #PART_AT]
    cmp r1, #16
    bhs pch_no
    ldr r2, =CHORD_PATTERN
    ldr r2, [r2]
    ldr r3, =VIEW_CELL
    ldr r3, [r3]
    cmp r3, #0
    ldrne r3, [r3, #4]          ; viewing the next pattern: the steps shown are its steps
    cmpne r3, #0
    movne r2, r3
    cmp r2, #0
    beq pch_no
    mov r3, #0x330
    mul r0, r1, r3
    add r2, r2, r0
    add r2, r2, #0x800
    add r2, r2, #4                      ; the part in the pattern file
    ldrb r7, [r2, #2]                   ; voice assign: 0 Mono 1, 1 Mono 2, 2 Poly 1, 3 Poly 2
    add r5, r2, #0x30                   ; its first step: on, gate, velocity, trigger, 4 notes (0 empty), 12 bytes each
    ldr r0, =CHORD_MODEL
    ldr r0, [r0]
    cmp r0, #0
    beq pch_no
    ldr r0, [r0, #0x344]
    and r0, r0, #3
    bl pch_cache                        ; the result kept from an earlier pass over the same steps
    cmn r1, #1
    movne r0, r1
    bne pch_out
    sub r1, r8, #LED_PAD_FIRST
    mov r1, r1, lsr #1
    add r1, r1, r0, lsl #4              ; the step of the pad
    mov r3, #12
    mul r0, r1, r3
    add r2, r5, r0                      ; r2 = the step, r1 = its number
    ldrb r0, [r2]
    cmp r0, #0
    beq pch_no
    mov r9, #0                          ; the tails, 256 = the firmware's brightness
    mov r10, #0                         ; 1 when a note starts here
@CHORD_LOCAL@
    mov r6, #4
pch_note:
    ldrb r8, [r2, r6]
    cmp r8, #0
    beq pch_note_next
    mov r0, r2
    mov r11, r1
    mov r3, #0                          ; how many steps back the note was triggered (at most 16 looked at)
pch_back:
    cmp r3, #16
    bhs pch_back_done
    bl pch_tied
    cmp r12, #0
    beq pch_back_done
    add r3, r3, #1
    sub r0, r0, #12
    sub r11, r11, #1
    b pch_back
pch_back_done:
    cmp r3, #0
@CHORD_START@
    add r0, r2, #12
    add r11, r1, #1
    mov r5, #0                          ; how many steps it is held beyond this one
pch_fwd:
    cmp r11, #64
    bhs pch_fwd_done
    cmp r5, #16
    bhs pch_fwd_done
    bl pch_tied
    cmp r12, #0
    beq pch_fwd_done
    add r5, r5, #1
    add r0, r0, #12
    add r11, r11, #1
    b pch_fwd
pch_fwd_done:
@CHORD_FRACTION@
@CHORD_SHARE@
    add r9, r9, r4
pch_note_next:
    add r6, r6, #1
    cmp r6, #8
    blo pch_note
    cmp r10, #0
    bne pch_starts
pch_tails:
    cmp r9, #0
    beq pch_no
    cmp r9, #256
    movhi r9, #256
    add r0, r9, #2
    b pch_out
pch_starts:                             ; a chord: 2 or more notes start here, a note tied over from the step before does not
    cmp r7, #2                          ; count (user report on 1.4.10: legato on a Poly part lit one new note pink)
    blo pch_no
    mov r9, #0
    mov r6, #4
pchs_note:
    ldrb r8, [r2, r6]
    cmp r8, #0
    beq pchs_next
    mov r0, r2
    mov r11, r1
    bl pch_tied
    cmp r12, #0
    addeq r9, r9, #1
pchs_next:
    add r6, r6, #1
    cmp r6, #8
    blo pchs_note
    cmp r9, #2
    movhs r0, #1
    bhs pch_out
pch_no:
    mov r0, #0
pch_out:
    ldr r1, [sp, #PCH_SLOT]
    cmp r1, #0
    blne pch_store
@CHORD_UNSTACK@
    pop {r4-r11, pc}

; r0 = a step, r11 = its number, r8 = a note -> r12 = 1 when the step holds the note tied over from the step before. Clobbers r4.
; The note is present in the current step going backward, or in the preceding step going forward.
; On the sampler, unequal note words clear the caller-owned [sp, #PCH_UNIFORM].
pch_tied:
    mov r12, #0
    cmp r11, #0
    bxeq lr
    ldrb r4, [r0]
    cmp r4, #0
    bxeq lr
    ldrb r4, [r0, #-12]
    cmp r4, #0
    bxeq lr
    ldrb r4, [r0, #-11]
    cmp r4, #127
    bxne lr
@CHORD_EQUAL@
    ldrb r4, [r0, #-8]
    cmp r4, r8
    ldrbne r4, [r0, #-7]
    cmpne r4, r8
    ldrbne r4, [r0, #-6]
    cmpne r4, r8
    ldrbne r4, [r0, #-5]
    cmpne r4, r8
    bxne lr
    ldrb r4, [r0, #4]
    cmp r4, r8
    ldrbne r4, [r0, #5]
    cmpne r4, r8
    ldrbne r4, [r0, #6]
    cmpne r4, r8
    ldrbne r4, [r0, #7]
    cmpne r4, r8
    moveq r12, #1
    bx lr

; The tie cache. pc_chord's result for a pad depends on the part's 0x330 bytes (voice assign, the 64 steps), on which part of which
; pattern they are (their address) and on the bar section; the first lookup in a pass through pc_tail sums all of that into a key
; and forgets every result when it differs. Outside pc_tail (S_CPASS not 1 or 2, FF at start) nothing is kept.
; r0 = bar section, r2 = the part, r8 = the pad's red LED -> r1 = the kept result, or -1 (then [caller's sp, #PCH_SLOT] = pad + 1
; while a pass is on). Keeps r0, r2, r5, r7, r8; clobbers r3, r4, r6, r12.
pch_cache:
    push {r0, r2, lr}
    ldr r12, =STATE
    ldrb r1, [r12, #S_CPASS]
    cmp r1, #1
    beq pcc_key
    cmp r1, #2
    bne pcc_none
pcc_look:
    sub r3, r8, #LED_PAD_FIRST
    mov r3, r3, lsr #1                  ; the pad, 0 to 15
    ldr r1, [r12, #S_CVALID]
    mov r4, #1
    tst r1, r4, lsl r3
    beq pcc_miss
    add r1, r12, #S_CACHE
    ldr r1, [r1, r3, lsl #2]
    pop {r0, r2, pc}
pcc_miss:
    add r3, r3, #1
    str r3, [sp, #12 + PCH_SLOT]
pcc_none:
    mvn r1, #0
    pop {r0, r2, pc}
pcc_key:
    mov r1, #2
    strb r1, [r12, #S_CPASS]
    eor r1, r0, r2                      ; the section and the part's address
    bic r3, r2, #3
    add r4, r3, #0x334                  ; the part's bytes, a word more for an unaligned start
pcc_sum:
    ldr r6, [r3], #4
    add r1, r6, r1, ror #27             ; add, not eor: with eor the same bit changed in two words 32 apart would cancel
    cmp r3, r4
    blo pcc_sum
    bic r1, r1, #1                      ; even, so never the FFFFFFFF of the start
    ldr r6, [r12, #S_CKEY]
    cmp r6, r1
    beq pcc_look
    str r1, [r12, #S_CKEY]
    mov r6, #0
    str r6, [r12, #S_CVALID]
    b pcc_look

; r0 = pc_chord's result, r1 = pad + 1 -> kept in the tie cache while the pass is on. Keeps r0; clobbers r1 to r3 and r12.
pch_store:
    ldr r12, =STATE
    ldrb r3, [r12, #S_CPASS]
    cmp r3, #2
    bxne lr
    sub r1, r1, #1
    add r3, r12, #S_CACHE
    str r0, [r3, r1, lsl #2]
    ldr r3, [r12, #S_CVALID]
    mov r2, #1
    orr r3, r3, r2, lsl r1
    str r3, [r12, #S_CVALID]
    bx lr
@CHORD_RATIOS@

; r4 = manager, r8 = the red LED of a pad that the firmware just sent, r6 = setting or -1, r9 = dimming. In SEQUENCER mode the
; other pads go out again where they changed: a tie set or taken away on a step changes the length of the note, so the tail
; before the step as well as behind it (tester report 08.12.: a step turned off in the middle of a tie left the pads before it
; in the old brightness), and the firmware sends only the pad it touched. Keeps r4 to r11.
pc_follow:
    mov r0, #CHORD
    cmp r0, #0
    bxeq lr
    ldr r0, [r4, #MODE_AT]
    cmp r0, #4
    bxne lr
    push {r5, r6, r7, r8, lr}
    cmn r6, #1
    moveq r6, #0x10                     ; the firmware's own colours: red and blue
    mov r5, r8                          ; the pad the firmware sends: pc_tail does that one
    mov r8, #LED_PAD_FIRST - 2
pf_next:
    add r8, r8, #2
    cmp r8, #LED_PAD_FIRST + 32
    bhs pf_out
    cmp r8, r5
    beq pf_next
    bl pc_map
    cmp r9, #0
    beq pf_mapped
    mov r2, r0
    bl pc_quarter
    mov r0, r2
    mov r2, r1
    bl pc_quarter
    mov r1, r2
pf_mapped:
    mov r7, r1
    mov r1, r0
    mov r0, r8
    bl pf_send
    mov r1, r7
    add r0, r8, #1
    bl pf_send
    b pf_next
pf_out:
    pop {r5, r6, r7, r8, pc}

; r0 = a pad LED, r1 = brightness, r4 = manager: sent when it is not what went out last. Clobbers r0 to r3 and r12.
pf_send:
    ldr r12, =STATE + S_SENT
    sub r2, r0, #LED_PAD_FIRST
    ldrb r3, [r12, r2]
    cmp r3, r1
    bxeq lr
    strb r1, [r12, r2]
    ldr r2, =STATE + S_MSG
    strb r0, [r2]
    strb r1, [r2, #2]
    push {lr}
    ldr r0, [r4, #SENDOBJ_AT]
    mov r1, r2
    bl SENDER
    pop {pc}

; -> r0 = 1 while the LEDs go out dimmed: the firmware dims for power save, or IDLE POWER SAVE keeps less than all (S_IDLE, the
; runtime's script_idle.s writes it). Clobbers r12.
pc_dimming:
    ldr r12, =STATE
    ldrb r0, [r12, #S_IDLE]
    cmp r0, #100
    movlo r0, #1
    bxlo lr
; -> r0 = 1 while the firmware dims for power save and EXIT was not held at power-on. Clobbers r12.
pc_fw_dimming:
    ldr r12, =PANEL
    ldr r12, [r12]
    cmp r12, #0
    beq pd_no
    ldr r0, [r12, #0x18]
    tst r0, #KILL
    bne pd_no
    ldr r12, =DIM_FLAG
    ldrb r0, [r12]
    cmp r0, #0
    movne r0, #1
    bx lr
pd_no:
    mov r0, #0
    bx lr

; r2 = brightness -> r2 = the part LED DIMMING keeps of it (rounded up, so a lit LED stays lit unless the stage is 0, off).
; The code (bits 12 to 15 of the setting word, device wish 19.10.) picks the 256ths kept from pc_keep, the keep of the stage
; nearest to it on a curve the eye sees in even steps (LED_DIM_KEEP in pad_colors.py); code 0, also a setting never written, is
; the default stage 2. That is in the firmware's
; power save; IDLE POWER SAVE keeps S_IDLE percent, and with both the darker of the two goes out. Keeps every other register.
pc_quarter:
    push {r0, r1, r12, lr}
    mov r1, #256                ; not in the firmware's power save: 256 keeps every value
    bl pc_fw_dimming
    cmp r0, #0
    beq pq_idle
    bl pc_keep_get
    ldr r1, =pc_keep
    ldrb r1, [r1, r0]
pq_idle:
    ldr r12, =STATE
    ldrb r0, [r12, #S_IDLE]
    mov r12, #41                ; percent -> 256ths: * 41 >> 4, exact for the 100, 75, 50, 25 and 0 of IDLE POWER SAVE
    mul r0, r12, r0
    mov r0, r0, lsr #4
    cmp r0, r1
    movlo r1, r0
    mul r0, r2, r1
    add r0, r0, #255
    mov r2, r0, lsr #8
    pop {r0, r1, r12, pc}
pc_keep:                        ; 256ths kept for the codes 0 to 11 (LED_DIM_KEEP): each the keep of its stage
    .byte @PC_KEEP@
pc_stages:                      ; a tail's share -> its stage: pairs of the lowest share and the level, brightest first (TAIL_SPLITS)
    .byte @PC_STAGES@
.align 4

; Entered by the branch at the end of the send function: r0 = sender object, r1 = message (manager + 0xB4C), lr = its caller.
pc_tail:
    push {r0, r1, r4, r5, r6, r7, r8, r9, lr}
    ldr r12, =STATE                     ; a pass: the tie cache checks its key once, at the first lookup
    mov r0, #1
    strb r0, [r12, #S_CPASS]
    ldr r5, [sp, #4]
    bl pc_dimming
    mov r9, r0
    bl pc_active
    mov r6, r0
    ldr r12, =STATE
    ldr r0, [r12, #S_PEND]
    cmp r0, #1
    bne pt_message
    ldr r0, =MGR                        ; not before the main screen: during the start the panel queue does not take a whole round
    ldr r0, [r0]                        ; (on the synth the start hung, emulator 18.10.)
    cmp r0, #0
    beq pt_message
    ldr r0, [r0, #0x2C]
    cmp r0, #1
    bne pt_message
    mov r0, #0
    str r0, [r12, #S_PEND]
    bl pc_resend
pt_message:
    cmn r6, #1
    bne pt_colours
    mov r0, #CHORD                      ; the firmware's own colours: a pad goes through the colours (as red and blue) only when it
    cmp r0, #0                          ; is a step with a chord, or when its other LED shows what the firmware does not want (a
    beq pt_dim_only                     ; chord that was pink); every other message goes out as it is, nothing more is sent
    ldr r0, =PANEL
    ldr r0, [r0]
    cmp r0, #0
    beq pt_dim_only
    ldr r0, [r0, #0x18]
    tst r0, #KILL
    bne pt_dim_only
    ldrb r7, [r5]
    sub r8, r7, #LED_PAD_FIRST
    cmp r8, #31
    bhi pt_dim_only
    sub r4, r5, #0xB40
    sub r4, r4, #0xC                    ; manager = message - 0xB4C
    bic r8, r8, #1
    add r8, r8, #LED_PAD_FIRST          ; the pad's red LED
    bl pc_chord
    cmp r0, #0
    bne pt_chord
    eor r0, r7, #1                      ; the other LED: what the firmware wants there (dimmed) against what went out last
    add r12, r4, r0, lsl #3
    ldrb r2, [r12, #LED_VALUE]
    cmp r9, #0
    blne pc_quarter
    sub r0, r0, #LED_PAD_FIRST
    ldr r12, =STATE + S_SENT
    ldrb r1, [r12, r0]
    cmp r1, r2                          ; FF (nothing noted yet) is no exception: it is also full brightness, the blue of a pink pad
    beq pt_dim_only                     ; whose step went off or stopped being a chord stayed lit (user report on 1.4.10)
pt_chord:
    mov r6, #0x10
    b pt_colours
pt_dim_only:
    ldrb r2, [r5, #2]
    ldrb r0, [r5]
    bl pc_knob_dark             ; the knob LEDs: dark with KNOB LEDS OFF, else dimmed like every other LED (device test 15.11.)
    cmp r9, #0
    blne pc_quarter
pt_dim_store:
    strb r2, [r5, #2]
pt_record:
    ldrb r0, [r5]               ; a pad LED that goes out as it is: noted, so pt_colours knows what the panel shows
    sub r0, r0, #LED_PAD_FIRST
    cmp r0, #31
    bhi pt_stock
    ldr r12, =STATE + S_SENT
    strb r2, [r12, r0]
    ldr r12, =PANEL             ; and the tails behind it follow (not with EXIT held at power-on)
    ldr r12, [r12]
    cmp r12, #0
    beq pt_stock
    ldr r12, [r12, #0x18]
    tst r12, #KILL
    bne pt_stock
    sub r4, r5, #0xB40
    sub r4, r4, #0xC
    bic r8, r0, #1
    add r8, r8, #LED_PAD_FIRST
    bl pc_follow
    b pt_stock
pt_colours:
    sub r4, r5, #0xB40
    sub r4, r4, #0xC                    ; manager = message - 0xB4C
    ldrb r7, [r5]                       ; the LED
    sub r8, r7, #LED_PAD_FIRST
    cmp r8, #31
    bhi pt_dim_only
    bic r8, r8, #1
    add r8, r8, #LED_PAD_FIRST          ; the pad's red LED
    bl pc_map
    cmp r9, #0
    beq pt_mapped
    mov r2, r0
    bl pc_quarter
    mov r0, r2
    mov r2, r1
    bl pc_quarter
    mov r1, r2
pt_mapped:
    ldr r12, =STATE + S_SENT
    cmp r7, r8
    moveq r2, r0                        ; this LED's brightness
    movne r2, r1
    moveq r3, r1                        ; the other LED's
    movne r3, r0
    strb r2, [r5, #2]
    sub r0, r7, #LED_PAD_FIRST
    strb r2, [r12, r0]
    eor r7, r7, #1                      ; the other LED of the pad
    sub r0, r7, #LED_PAD_FIRST
    ldrb r1, [r12, r0]
    cmp r1, r3
    beq pt_send
    strb r3, [r12, r0]
    ldr r1, =STATE + S_MSG
    strb r7, [r1]
    strb r3, [r1, #2]
    ldr r0, [r4, #SENDOBJ_AT]
    bl SENDER
pt_send:
    bl pc_follow
pt_stock:
    ldr r12, =STATE                     ; the pass is over: no lookup outside it trusts the cache
    mov r0, #0
    strb r0, [r12, #S_CPASS]
    pop {r0, r1, r4, r5, r6, r7, r8, r9, lr}
    b SENDER

; Inside pc_tail (the firmware's own sending path, so from a task that may send): every LED but the meter's goes out again as the
; manager holds it, mapped and dimmed as pc_tail does. r5 = the message the firmware is sending, r6 = setting or -1, r9 = dimming.
; Keeps r5, r6, r9.
pc_resend:
    push {r4, r7, r8, r10, r11, lr}
    sub r4, r5, #0xB40
    sub r4, r4, #0xC                    ; manager = message - 0xB4C
    mov r10, #0
pr_led:
    cmp r10, #METER_FIRST               ; the meter's LEDs 0x4C to 0x57 are the last twelve
    bhs pr_out
    add r12, r4, r10, lsl #3
    ldrb r2, [r12, #LED_VALUE]          ; what the firmware wants
    ldrb r11, [r12, #LED_MODE_AT]
    sub r8, r10, #LED_PAD_FIRST
    cmp r8, #31
    bhi pr_dim
    cmn r6, #1
    beq pr_dim
    bic r8, r8, #1
    add r8, r8, #LED_PAD_FIRST          ; a pad: the colours, as pc_tail maps them
    bl pc_map
    cmp r10, r8
    moveq r2, r0
    movne r2, r1
pr_dim:
    cmp r9, #0
    blne pc_quarter
    mov r0, r10
    bl pc_knob_dark
    sub r8, r10, #LED_PAD_FIRST
    cmp r8, #31
    ldrls r12, =STATE + S_SENT
    strbls r2, [r12, r8]
    ldr r1, =STATE + S_MSG
    strb r10, [r1]
    strb r11, [r1, #1]
    strb r2, [r1, #2]
    ldr r0, [r4, #SENDOBJ_AT]
    bl SENDER
    add r10, r10, #1
    b pr_led
pr_out:
    pop {r4, r7, r8, r10, r11, pc}

; Replaces the first instruction of the firmware's power save switch (r0 = 1 dim, 0 not): runs the function, then sends
; every LED again when the dimming changed, so they take or leave the quarter brightness at once.
pc_dim_switch:
    push {r4, r5, lr}
    ldr r3, =DIM_FLAG                   ; the replaced instruction loads this literal
    bl DIM_BODY
    bl pc_fw_dimming
    ldr r12, =STATE
    ldr r1, [r12, #S_DIM]
    cmp r0, r1
    beq pds_out
    str r0, [r12, #S_DIM]
    cmn r1, #1                          ; the first call (FF) comes during the start: nothing is sent from here (on the synth a send
    moveq r1, #1                        ; from there never came back, 18.10.); the next LED message of the firmware sends them all again
    streq r1, [r12, #S_PEND]
    beq pds_out
    mov r0, #0
    mov r1, #LED_COUNT
    bl pc_send_leds
pds_out:
    pop {r4, r5, pc}

.align 4
lit_pool:
.pool
"""


def source():
    """The assembler text. For the synth the firmware's places are written as the Sampler's and translated as a whole (synthaddr.source)."""
    sampler = globals().get("_SAMPLER_ADDRESSES", {})
    place = lambda name: sampler.get(name, globals()[name])
    text = SOURCE
    for key, value in chord_source().items():
        text = text.replace(f"@{key}@", value)
    for key, value in {"KILL": f"{KILL_SWITCH:#x}", "STATE": f"{STATE:#x}", "CODE_AT": f"{CODE_AT:#x}", "S_SETTING": S_SETTING,
                       "S_SENT": S_SENT, "SENDER": f"{place('SENDER'):#x}", "S_DIM": f"{S_DIM:#x}", "DIM_BODY": f"{place('DIM_BODY'):#x}",
                       "S_PEND": f"{S_PEND:#x}", "S_KNOB": f"{S_KNOB:#x}",
                       "S_CPASS": f"{S_CPASS:#x}", "S_CKEY": f"{S_CKEY:#x}", "S_CVALID": f"{S_CVALID:#x}", "S_CACHE": f"{S_CACHE:#x}",
                       "S_IDLE": f"{S_IDLE:#x}", "PC_KEEP": ", ".join(map(str, LED_DIM_KEEP)),
                       "PC_STAGES": ", ".join(f"{split}, {level}" for split, level in zip(TAIL_SPLITS + (0,), LED_DIM_LEVEL[:0:-1]))}.items():
        text = text.replace(f"@{key}@", str(value))
    if BUILD == "synth":
        text = synthaddr.source(text, own=[(CODE_AT, CODE_END), (STATE, STATE_END)])
    # the chord colour reads the pattern and the sequencer model (docs/messungen/2026-10-19-poly-pads-pink.md); on the synth both
    # through their entries in data/synth-map/, voice assign is byte 2 of the part there too (docs/messungen/2026-10-24-blau-shortcuts-akkorde.md)
    chord = {"CHORD": 1, "CHORD_PATTERN": f"{synthaddr.tr(0xC033E6A4):#x}", "CHORD_MODEL": f"{synthaddr.tr(0xC0348884):#x}", "VIEW_CELL": f"{synthaddr.tr(0xC0691388):#x}"} if BUILD == "synth" \
        else {"CHORD": 1, "CHORD_PATTERN": "0xC033E6A4", "CHORD_MODEL": "0xC0348884", "VIEW_CELL": "0xC0691388"}
    for key, value in chord.items():
        text = text.replace(f"@{key}@", str(value))
    return text


def chord_source():
    """One bounded calculation per pad; inside pc_tail its result is kept in the tie cache (pch_cache) until its inputs change."""
    parts = dict.fromkeys(("CHORD_STACK", "CHORD_LOCAL", "CHORD_SHARE", "CHORD_UNSTACK",
                           "CHORD_EQUAL", "CHORD_RATIOS"), "")
    parts.update(CHORD_STACK="    sub sp, sp, #8\n    mov r0, #0\n    str r0, [sp, #PCH_SLOT]",
                 CHORD_UNSTACK="    add sp, sp, #8",
                 CHORD_LOCAL="    mov r0, #1\n    str r0, [sp, #PCH_UNIFORM]")
    parts["CHORD_START"] = """    bne pch_has_tail
    mov r10, #1
    ldr r0, [sp, #PCH_UNIFORM]
    cmp r0, #0
    bne pch_starts
    b pch_note_next
pch_has_tail:"""
    parts["CHORD_FRACTION"] = """    sub r12, r3, #1
    add r12, r12, r12, lsl #4
    add r12, r12, r5
    ldr r0, =pc_ratios
    ldrb r4, [r0, r12]"""
    parts["CHORD_SHARE"] = """    ldr r0, [sp, #PCH_UNIFORM]
    cmp r0, #0
    beq pch_separate
    mov r0, #0
    ldrb r12, [r2, #4]
    cmp r12, #0
    addne r0, r0, #1
    ldrb r12, [r2, #5]
    cmp r12, #0
    addne r0, r0, #1
    ldrb r12, [r2, #6]
    cmp r12, #0
    addne r0, r0, #1
    ldrb r12, [r2, #7]
    cmp r12, #0
    addne r0, r0, #1
    mul r9, r0, r4
    b pch_tails
pch_separate:"""
    parts["CHORD_EQUAL"] = """    ldr r4, [r0, #4]
    ldr r12, [r0, #-8]
    cmp r4, r12
    moveq r12, #1
    bxeq lr
    mov r12, #0
    str r12, [sp, #PCH_UNIFORM]"""
    ratios = [256*(forward+1)//(back+forward+1) for back in range(1,17) for forward in range(17)]
    parts["CHORD_RATIOS"] = "\npc_ratios:\n    .byte " + ", ".join(map(str, ratios)) + "\n.align 2"
    return parts


def build_code():
    code = arm.assemble(source())
    (at, data), = code.sections
    return at, data, code.symbols


def file_offset(addr):
    return addr - RAM + HEADER


def branch(at, target):
    return struct.pack("<I", 0xEA000000 | ((target - (at + 8)) >> 2) & 0xFFFFFF)


def build_patch(vsb, build="hacktribe"):
    """The patch as a dict; `vsb` is the user's file, read for the hashes of the replaced bytes."""
    at, code, symbols = build_code()
    if at != CODE_AT or at + len(code) > CODE_END:
        raise SystemExit(f"code is {len(code):#x} bytes, room for {CODE_END - CODE_AT:#x}")

    def was(addr, n):
        return vsb[file_offset(addr):file_offset(addr) + n]

    def free(addr, n):
        if was(addr, n) != b"\xff" * n:
            raise SystemExit(f"{addr:#x}..{addr + n:#x} is not free in this VSB")
        return sha(was(addr, n))

    if struct.unpack("<I", was(SEND_TAIL, 4))[0] != SEND_TAIL_WORD:
        raise SystemExit("the LED manager's send function does not end with b 0xC0087578 in this VSB")
    if struct.unpack("<I", was(DIM_SWITCH, 4))[0] != DIM_SWITCH_WORD or struct.unpack("<I", was(DIM_SWITCH + 0x4C, 4))[0] != DIM_FLAG:
        raise SystemExit(f"the power save switch {DIM_SWITCH:#x} does not load the flag {DIM_FLAG:#x} in this VSB")
    free(STATE, STATE_END - STATE)
    return {
        "format": "gelumpe-patch", "version": 1, "id": "pad-colors", "builds": ["synth"] if build == "synth" else ["hacktribe", "stock"],
        "name": "Eigene Farben für die Pads: Part und Auswahl in Rot, Blau oder Pink (PAD COLORS); im Energiesparmodus alle LEDs gedimmt",
        "changes": [
            {"file": file_offset(CODE_AT), "bytes": code.hex(), "expect": free(CODE_AT, len(code)),
             "note": "pad colours: the hook at the end of the LED send function, and what the BLECH menu writes (PC_SETTING)"},
            {"file": file_offset(SEND_TAIL), "bytes": branch(SEND_TAIL, symbols["pc_tail"]).hex(), "expect": sha(was(SEND_TAIL, 4)),
             "note": "the branch to the sender at the end of the LED send function goes through the hook"},
            {"file": file_offset(DIM_SWITCH), "bytes": branch(DIM_SWITCH, symbols["pc_dim_switch"]).hex(), "expect": sha(was(DIM_SWITCH, 4)),
             "note": "the power save switch goes through the hook, which sends the LEDs again when the dimming changes"},
        ],
        "hooks": [
            {"site": f"{SEND_TAIL:#010X}".replace("0X", "0x"), "kind": "instruction", "chain": "led-send", "position": "replace", "swallow": False,
             "note": "sends a pad LED in the chosen colour, and the other LED of the pad when it has to change with it; every LED at a quarter while power save dims"},
            {"site": f"{DIM_SWITCH:#010X}".replace("0X", "0x"), "kind": "instruction", "chain": "backlight", "position": "replace", "swallow": False,
             "note": "runs the firmware's power save switch, then sends every LED again when the dimming changed"},
        ],
        "startPhase": [
            {"file": file_offset(SEND_TAIL), "length": 4, "why": "every LED message from the start on now passes pc_tail"},
            {"file": file_offset(CODE_AT), "length": len(code), "why": "pc_tail, pc_active and pc_dimming: at start they look at the panel object, the kill switch, the setting word and KNOB LEDS (FF until the menu writes them) and the power save flag; on battery with power save the LEDs go out at a quarter from the start, as the backlight is dimmed from the start"},
            {"file": file_offset(DIM_SWITCH), "length": 4, "why": "the firmware sets power save at start too; the hook runs its function and sends the LEDs again when the dimming changed"},
        ],
        "ram": [
            ramdecl.area(STATE, STATE_END - STATE, "run time state: PC_SETTING at +0 and KNOB LEDS at +4 for the BLECH menu, the brightness sent for each pad LED, a message, the power save state last sent, the tie cache (pass, key, valid bits, 16 results), the percent IDLE POWER SAVE keeps", "tools/patch/pad_colors.py:STATE"),
        ],
    }


def main():
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--vsb", required=True, type=Path)
    p.add_argument("--build", choices=["hacktribe", "synth"], default="hacktribe", help="synth: the blue Electribe 2's file, with the places of data/synth-map/")
    p.add_argument("--out", type=Path)
    p.add_argument("--listing", action="store_true")
    a = p.parse_args()
    raw = a.vsb.read_bytes()
    if len(raw) != 0x200100:
        raise SystemExit("a VSB has 0x200100 bytes")
    use_build(a.build)
    patch = build_patch(raw, a.build)
    if a.listing:
        at, code, symbols = build_code()
        print(f"section {at:#x} + {len(code):#x} bytes, state {STATE:#x}, setting word {PC_SETTING:#x}")
        for name, addr in sorted(symbols.items(), key=lambda kv: kv[1]):
            print(f"  {addr:#010x} {name}")
    text = json.dumps(patch, indent=1) + "\n"
    if a.out:
        a.out.write_text(text)
    elif not a.listing:
        sys.stdout.write(text)


if __name__ == "__main__":
    main()
