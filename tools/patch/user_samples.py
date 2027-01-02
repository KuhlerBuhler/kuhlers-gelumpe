# SPDX-License-Identifier: GPL-2.0-or-later
"""Builds the user samples patch for the blue Electribe 2, Korg's synth firmware 2.02
(docs/messungen/2026-11-12-blau-sample-import.md, docs/messungen/2026-10-15-synth-samples.md).

The blue has no IMPORT SAMPLE. Its PCM waves come from the flash at every start and are written into the DSP's memory, and a
voice only gets a start address, a loop and a pitch word. This patch loads the samples of the card's sample file, the same
`KORG/<folder>/Sample/e2sSample.all` the red Electribe and the app write, right after the factory waves, into a free window of
the DSP's SDRAM, and lists them as oscillators of a new group `[User]` behind `[Audio In]`.

The idea that the blue's DSP has room for samples of one's own came from the Omnitribe project; nothing of it is used here
(its source was gone, 12.11.2026), the numbers are our own measurements.

What changes in the firmware:

  0xC00473D0  `mov r0, r6` at the end of the PCM load (r6 = the bank loaded) becomes a call of `load`, which reads the
              sample file and returns with r0 = r6.
  oscillators the table of 409 records (0xC00BEB48, 32 bytes each) is copied into free image space at patch time (a copy
              change, from the user's own VSB) and gets 504 records behind it, empty until a sample fills them. [User] n is
              always slot 500 + n of the sample file and record 408 + n. The 10 literals of the table point to the copy. An
              empty record has Korg's silent wave 0: a pattern that points to it plays nothing.
  bounds      the 11 places that refuse an index above 408 take 0x390; the places that step through the list (next group,
              previous group, a group's start, the knob's step and its wrap) go past the empty records and end at the last
              sample.
  per part    the firmware keeps 3 bytes per oscillator and part (A and B, and a flag) in an array of 16 x 409 x 3 bytes at
              0xC056CF96. It moves to free RAM with room for the new records: 9 literals of its address, 9 of its stride.
  group name  the table of the 14 group names (0xC00CABD8) is copied and gets "[User]" as the 15th, the name lookup
              accepts group 14.

A sample needs: RIFF/WAVE with fmt (PCM, 16 bit, mono or stereo, which is averaged), data, and the sampler's `esli` record
in the `korg` chunk for name, start, loop, end and one-shot (without it: the whole sample, one-shot, named USER). It is
written as 16-bit mono at its own rate (the pitch word carries the rate, root key C4), into the samples' own window of the DSP's
SDRAM (USER_PCM to PCM_END), 64 bytes of zeros behind each. One that does not fit or is not readable is left out
and counted; the others go on and keep their numbers. At most USER_MAX samples, from the slots 501 to 999.
At the end of a load that left one out, the firmware's error window opens as on the red (sample_errors.py): "Sample <n>" of
the first one and why, until EXIT; 0xC00595F8 and 0xC005964C give its title and line our text for our code 0x40.

With EXIT held at power-on, without a bank or without the file, nothing loads and the list is Korg's, 409 records.

DELETE SAMPLE (us_delete, the vector's +40) marks a sample's slot empty in the file's head; its bytes stay as dead room until the
app writes the file again. The load still finishes a copy through the swap file e2sSample.del that an older BLECH's DELETE left
when a power cut interrupted it (del_recover).

A voice of the blue plays at most VOICE_MAX bytes of a sample (docs/hintergrund/blau-resampling.md): IMPORT SAMPLE refuses a
longer WAV with E_ROOM (memory full), a take of RESAMPLING stops there, a longer sample of the file plays up to there. The pads of IMPORT SAMPLE's browser play a WAV through
us_preview (the vector's +48): its values go into the DSP like a take, us_rec_write 0 throws it away.

    python3 tools/patch/user_samples.py --vsb SYSTEM.VSB [--out data/patches/user-samples-synth.json]
"""

import argparse
import hashlib
import json
import math
import struct
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

import arm  # noqa: E402

HEADER = 0x100
RAM = 0xC0000000

USER_MAX = 64                   # samples loaded at most (UT)
OSC_COUNT = 409                 # Korg's records
OSC_LAST = OSC_COUNT - 1        # 0x198, the largest index Korg's code accepts
MAX_INDEX = 0x390               # the largest index the patched code accepts: 504 records behind Korg's, an ARM immediate
FIRST_USER, LAST_USER = 500, 998   # the slots of 501 to 999 (docs/hintergrund/sample-datei.md)
USER_NUMBERS = LAST_USER - FIRST_USER + 1   # [User] 1 to 499: [User] n is slot 499 + n and record OSC_LAST + n, always
TAKE_K = USER_NUMBERS + 1       # the record a kept take or a previewed WAV plays from, not in the list
EMPTY_K = TAKE_K + 1            # a record that stays empty: what a deleted sample's record gets
OSC_STRIDE = 0x20
USER_GROUP = 14                 # [Kick] is 0, [Audio In] 13
TEMPLATE = 0                    # a PCM record whose A/B ranges and defaults a sample gets (SubBeef, wave 0x32)
TEMPLATE_AT = TEMPLATE * 0x20

# ---- the places of Korg's synth 2.02 (docs/messungen/2026-10-15-synth-samples.md, 2026-11-12-blau-sample-import.md)
OSC_TABLE_OLD = 0xC00BEB48
TABLE_LITERALS = [0xC003B954, 0xC003B98C, 0xC003BA48, 0xC006B4C8, 0xC0070E18, 0xC0086C0C, 0xC0086CF0, 0xC0086DA4,
                  0xC0087068, 0xC00871D4]
BOUND_SITES = [0xC0086BEC, 0xC0086C68, 0xC0086D24, 0xC0087034, 0xC0087218, 0xC00872AC, 0xC00872E0, 0xC0087318,
               0xC008735C, 0xC00873A4, 0xC00873F0]   # cmp rX, #0x198: the index is refused above it
NEXT_GROUP = 0xC003B93C         # cmp r0, #0x198 in the scan to the next group (the function has pushed lr)
PREV_GROUP = 0xC003BA3C         # mov r1, #0x198: the scan to the previous group wraps to the last record
GROUP_START = 0xC003B958        # ldr r3, =the table: the head of the way back to a group's first record, r1 = an index of it
GROUP_START_ON = 0xC003B95C
STEP = 0xC003BB3C               # addmi r4, r4, #0x198 after `adds r4, r7, r4`: the knob's step and its wrap, to 0xC003BB54
STEP_DONE = 0xC003BB78
PAGE_NUMBER = 0xC006B8EC        # add r1, r1, #1: the OSC TYPE page shows the index + 1
AB_OLD = 0xC056CF96             # 16 parts x 409 x 3 bytes
AB_LITERALS = [0xC00871D0, 0xC008724C, 0xC00872A0, 0xC00872D8, 0xC0087310, 0xC0087340, 0xC0087388, 0xC00873D4, 0xC0087420]
AB_STRIDE_LITERALS = [0xC00871CC, 0xC0087248, 0xC00872A4, 0xC00872D4, 0xC008730C, 0xC008733C, 0xC0087384, 0xC00873D0,
                      0xC008741C]
GROUP_NAMES_OLD = 0xC00CABD8    # 14 pointers to "[Kick]" .. "[Audio In]"
GROUP_LITERAL = 0xC006B4CC
GROUP_CMP = 0xC006B4A4          # cmp r3, #0xd: a larger group gets the default text
HOOK = 0xC00473D0               # mov r0, r6 at the end of the PCM load
PANEL = 0xC033E8F8              # pointer to the panel object, +0x18 the keys held at power-on
KILL_SWITCH = 0x2000            # EXIT held at power-on
FOLDER = 0xC003256C             # (string object, id): the card folder the update reads from (0xC0035308 calls it)
FOLDER_ID = 0x123
ANIM_ENTRY = 0xC01D8000         # tools/patch/load_bar.py:BAR_CODE, `b bar_progress` where the set has the loading animation
STRING_FREE = 0xC008CF4C        # frees that string object (0xC003531C)
F_OPEN, F_READ, F_CLOSE, F_LSEEK = 0xC008A6B8, 0xC008A8CC, 0xC008AF34, 0xC008AF5C
DSP_PORT = 0xC0011554           # () -> the object of the DSP host port
DSP_WRITE = 0xC00105A4          # (port, DSP byte address, source, count of 16-bit words, a multiple of 16)
MSVS, MSPR, MSRL, SMPR = 0xC034DE68, 0xC0351E68, 0xC0348664, 0xC0353E74
COUNT_INST, COUNT_MSPR, COUNT_MSRL, COUNT_SMPR = 0xC0353E68, 0xC0353E6C, 0xC0359E74, 0xC034DE64
LIMIT_INST, LIMIT_MSRL = 0x200, 0x600   # what the arrays hold (MSVS and MSPR 512, MSRL and SMPR 1536)
DSP_BASE = 0x365AE0             # the first PCM byte in the DSP
USER_PCM = 0x01382000           # the samples' own window: free SDRAM behind the DSP's effect buffers and code (data/dsp-ram.mjs)
PCM_END = 0x01D00000            # its end: the DSP's first SDRAM heap
ONE_SHOT = 0x10000
SMPR_FLAGS = 0x34               # what the probe's appended instrument plays with (synth_probe.py demo)
ROOT_KEY = 60
ROOT_WORD = ROOT_KEY * 256

# ---- our places in the free image run of the synth (0xC01217F4 to 0xC01FFFF0, data/patch-ram.mjs)
CODE_AT = 0xC0128000
CODE_END = 0xC0128F00
GROUP_NAMES = 0xC0128F00        # 15 pointers
OSC_TABLE = 0xC0129000          # (MAX_INDEX + 1) x 32 bytes, to 0xC0130220
USER_OSC = OSC_TABLE + OSC_COUNT * OSC_STRIDE   # the record of [User] 1
EMPTY_REC = USER_OSC + (EMPTY_K - 1) * OSC_STRIDE
MAP = 0xC0130400                # a byte per [User] number: 0 free, 1 to USER_MAX its UT record, MAP_LEFT_OUT a sample the start left out
MAP_LEN = 0x200
MAP_LEFT_OUT = 0xFF
AB_ARRAY = 0xC01E8000           # 16 x (MAX_INDEX + 1) x 3 bytes, to 0xC01F2B30
AB_STRIDE = (MAX_INDEX + 1) * 3
STATE = 0xC0133000              # run time state, 0x100
PATH = 0xC0133100               # the path of the sample file, 0x100
FIL = 0xC0133200                # the FatFs file object, 0x400
HDR = 0xC0134000                # the 4096-byte head of the sample file
BUF = 0xC0135000                # a block of PCM, 16 KiB and the zeros behind the last one
BLOCK = 0x4000
BUF_LEN = BLOCK + 0x100
SLOTS = 1020

S_LOADED, S_REJECTED, S_NEXT, S_LAST, S_BR, S_STATUS, S_PORT = 0x00, 0x04, 0x08, 0x0C, 0x10, 0x14, 0x18
S_START, S_LOOP, S_END, S_ONESHOT, S_BYTES = 0x1C, 0x20, 0x24, 0x28, 0x2C
S_HEAD = 0x30                   # 44 bytes of the WAV's head
S_ESLI = 0x60                   # "korg", size, "esli", size, 80 bytes of the record
ESLI_READ = 96
S_NAME = 0xC0                   # 16 bytes
S_MODE = 0xD0                   # 0: a sample's table records are appended; 1: they are written over those at S_IX
S_IX = 0xD4                     # u16 each: the SMPR, MSRL, MSPR and instrument record of the sample being loaded
S_FLAGS = 0xDC                  # byte 0 bit 0 REVERSE (esli[54]), byte 1 PLAY LEVEL +12 dB (esli[66]), byte 2 TUNE (esli[77], i8)
S_DECLICK = 0xE0                # byte: DECLICK (esli[53] bit 0)
S_K = 0xE4                      # the [User] number whose records are written, TAKE_K for a take
ERR = 0xC0133600                # the first sample left out and the two lines of the error window, 0x80
E_SLOT, E_WHY, E_VAL, E_OPEN, E_TITLE, E_TEXT = 0x00, 0x04, 0x08, 0x0C, 0x20, 0x40   # E_OPEN: 1 while the window waits for the screens
ERR_TITLE, ERR_TEXT = ERR + E_TITLE, ERR + E_TEXT
R_READ, R_WAV, R_TAG, R_CHANNELS, R_BITS, R_RATE, R_BIG, R_FULL = 1, 2, 3, 4, 5, 6, 7, 8
OPEN_WINDOW = 0xC0074384        # (window, value): opens a firmware window; the red's 0xC0083DB0
WINDOW_LISTENER = 0xC056B614    # -> what takes the open messages, 0 before the user interface task built its screens; +0x70 a byte, not 0 when it listens
UI_BUILT = 0xC0028324           # the user interface task, its screens built: bl UI_NEXT
UI_NEXT = 0xC00012A8
ERROR_WINDOW = 0x1A             # the error window (the red's 0x1B); its class 0xC0059578 takes the code as value
OUR_CODE = 0x40                 # the code we open it with; the class knows codes up to 30 and would say "Unknown Error."
OUR_CODE_TEXT = OUR_CODE - 1     # what r7 holds at the line: the class steps it down by one first
ALLOC = 0xC0026240
WINDOW_TITLE = 0xC00595F8       # bl ALLOC for the title object, r7 = the code, r9 = the title
WINDOW_TEXT = 0xC005964C        # bl ALLOC for the line, r7 = the code - 1, r8 = the line
ST_NOBANK, ST_EXIT, ST_NOFILE, ST_NOTALL, ST_OK = 1, 2, 3, 4, 5

# ---- IMPORT SAMPLE and SAMPLE EDIT at run time (the BLECH menu calls them through the vector at CODE2)
HW_DSP_WRITE = 0xC000FB44       # (DSP byte address, source, count of 16-bit words): DSP_WRITE under the firmware's lock, for tasks
DSP_READ = 0xC00103B8           # (port, DSP byte address, destination, count of 16-bit words, [sp] 2): the red's 0xC0014AFC
HW_DSP_READ = 0xC000FAB4        # (DSP byte address, destination, count of 16-bit words, 2): DSP_READ under the lock (red 0xC00141F8)
F_WRITE, F_MKDIR = 0xC008AB10, 0xC008B510
FIL_SIZE = 0x0C                 # the file size in a FatFs file object
FA_READ_WRITE, FA_OPEN_ALWAYS = 0x03, 0x10
FR_NO_PATH = 5
ESLI_LEN = 1172
KORG_LEN = 8 + ESLI_LEN         # the korg chunk's size field: "esli", size, the record
RIFF_FIXED = 4 + 24 + 8 + 8 + KORG_LEN   # the RIFF size of a mono sample without its values
TUNE_SHIFT = 8                  # a TUNE step in the pitch word (1/256 semitone): a semitone, not yet measured on the red
CODE2 = 0xC013A000              # the run time code, to CODE2_END
CODE2_END = 0xC013E000
UT = 0xC013E000                 # per loaded sample 64 bytes, USER_MAX of them, S_LOADED in use; MAP says which number has which
U_SLOT, U_CH, U_IX, U_ENTRY, U_ESLI, U_BYTES, U_BASE = 0x00, 0x02, 0x04, 0x0C, 0x10, 0x14, 0x18
U_START, U_LOOP, U_END, U_RATE, U_FLAGS = 0x1C, 0x20, 0x24, 0x28, 0x2C   # U_FLAGS: S_FLAGS, byte 3 one-shot
U_DECLICK = 0x30                # byte: DECLICK, the points it plays are moved to a quiet frame (U_FLAGS + 4 for the menu)
RT = 0xC013F000                 # run time state, 0x100
RT_RUN, RT_SRC, RT_K, RT_BR, RT_DATA, RT_DSIZE, RT_CH, RT_BYTES = 0x00, 0x04, 0x08, 0x0C, 0x10, 0x14, 0x18, 0x1C
RT_FRAME, RT_RATE, RT_M, RT_BLOCKB, RT_ENTRY, RT_SLOT, RT_REJ = 0x20, 0x24, 0x28, 0x2C, 0x30, 0x34, 0x3C
RT_NEXT, RT_CHUNK, RT_FMT, RT_WAV = 0x40, 0x48, 0x50, 0x60     # 8, 16 and 44 bytes
SRC_FIL = 0xC013F100            # the FatFs file object of the WAV being imported, 0x400
ESLI_BUF = 0xC013F500           # the korg chunk being written or the head of one being changed, 0x4A4
WAV_DIR = 0xC013FA00            # IMPORT SAMPLE's browser (the BLECH menu): its folder, 0x80, then the chosen file's path, 0x80
DC_BUF = 0xC013FB00             # DECLICK's window read from the DSP: the frame before it, then 257 frames, 0x210 bytes
DC_SPAN = 2 << 7                # DECLICK looks 128 frames (2 bytes each) before and after a point, as on the red
RUN_END = 0xC013FE00
E_OK, E_OFF, E_SRC, E_FMT, E_ROOM, E_FILE, E_CARD, E_FULL, E_K = range(9)
# ---- RESAMPLING: the DSP writes the take itself (blue_resampling_dsp.py), the ARM sets where and reads how far
REC_LINE = 0x01F12100           # the DSP's cache line of control words: +16 the marker, +20 POS, +24 END
REC_MAGIC = 0x53455242          # "BRES", there when the DSP code is loaded
REC_POS, REC_END_AT, REC_MARK = 20, 24, 16
REC_END = PCM_END - 0x80        # a take stops here: its zeros and the next sample's 32-byte start still fit the window
RT_REC, RT_LINE = 0xC0, 0xE0    # where the running take started (0: none), the control line as last read or written
RT_TAKE, RT_TAKEB, RT_TAKEK = 0xC4, 0xC8, 0xCC   # the stopped take kept for WRITE: its DSP address, bytes, TAKE_K (0: none)
RT_CNT = 0xD0                   # u16 each: COUNT_SMPR, COUNT_MSRL, COUNT_MSPR and COUNT_INST before the kept take's records
# the bytes of a sample a voice plays at most: 10.88 s of 16-bit mono at 48 kHz. With blue_long_samples.py the DSP counts a place up
# to 0x100000; the largest step (key 128 of the lowest pitch word, 3250 bytes) still fits below it
VOICE_MAX = 0xFF000
F_START, F_LOOP, F_END, F_TUNE, F_LEVEL, F_REVERSE, F_ONESHOT, F_DECLICK = range(8)
# ---- DELETE SAMPLE marks the slot empty in the head (us_delete); del_recover finishes a swap file of an older BLECH
FA_READ, FA_CREATE_WRITE, FA_CREATE_RW = 0x01, 0x0A, 0x0B   # FA_CREATE_ALWAYS makes a file anew: the FatFs's only way to shorten one
DEL_BLOCK = 0x2000              # a block of the copy and of the read back: BUF holds two
RT_X = 0x8C                     # 36 bytes: source file, its offset, other file, its offset, 0 copy or 1 compare, bytes left; the second part
WAVE_NONE = 0                   # Korg's silent oscillator (0xC00828C4 sends the DSP block 0xC00CD818); a number no wave has crashes the DSP
EMPTY_RECORD = struct.pack("<16sBBH", b"", USER_GROUP, 0, WAVE_NONE) + bytes.fromhex("0000 007f 0001") + bytes(6)


def sha(data):
    return hashlib.sha256(data).hexdigest()


SOURCE = """
.org {CODE_AT:#x}

; ===================================================== the load, at the end of the PCM load (r6 = the bank loaded)
load:
    push {{r4, r5, r6, r7, r8, r9, r10, r11, lr}}
    ldr r11, =STATE
    mov r0, #0
    str r0, [r11, #{S_LOADED}]
    str r0, [r11, #{S_REJECTED}]
    mov r0, #{OSC_LAST:#x}
    str r0, [r11, #{S_LAST}]
    ldr r1, =RT                 ; no take runs or is kept (the image holds 0xFF there)
    mov r0, #0
    str r0, [r1, #{RT_REC}]
    str r0, [r1, #{RT_TAKEK}]
    mov r0, #{ST_NOBANK}
    str r0, [r11, #{S_STATUS}]
    cmp r6, #0
    beq ld_out
    mov r0, #{ST_EXIT}
    str r0, [r11, #{S_STATUS}]
    ldr r0, =PANEL
    ldr r0, [r0]
    cmp r0, #0
    beq ld_go
    ldr r0, [r0, #0x18]
    tst r0, #{KILL_SWITCH:#x}
    bne ld_out
ld_go:
    bl make_path
    bl del_recover
    ldr r0, =FIL
    mov r1, #0
    mov r2, #0x400
ld_clear:
    subs r2, r2, #4
    str r1, [r0, r2]
    bne ld_clear
    ldr r1, =PATH
    mov r2, #1                  ; FA_READ
    bl {F_OPEN:#x}
    cmp r0, #0
    movne r0, #{ST_NOFILE}
    strne r0, [r11, #{S_STATUS}]
    bne ld_out
    mov r0, #0
    ldr r1, =HDR
    mov r2, #0x1000
    bl read_at
    cmp r0, #0
    bne ld_bad
    ldr r1, =HDR
    ldr r0, [r1]
    ldr r2, =0x20733265         ; "e2s "
    cmp r0, r2
    ldreq r0, [r1, #4]
    ldreq r2, =0x706d6173       ; "samp"
    cmpeq r0, r2
    bne ld_bad
    mov r0, #{ST_OK}
    str r0, [r11, #{S_STATUS}]
    bl free_start
    bl {DSP_PORT:#x}
    str r0, [r11, #{S_PORT}]
    ldr r10, ={FIRST_USER}
ld_slot:
    ldr r1, =HDR + 16
    ldr r4, [r1, r10, lsl #2]
    cmp r4, #0
    beq ld_next
    bl load_one
    ldr r1, =MAP + 1 - {FIRST_USER} ; a sample left out: its number is taken all the same
    ldrb r0, [r1, r10]
    cmp r0, #0
    moveq r0, #{MAP_LEFT_OUT:#x}
    strbeq r0, [r1, r10]
ld_next:
    add r10, r10, #1
    ldr r0, ={LAST_USER}
    cmp r10, r0
    bls ld_slot
    b ld_close
ld_bad:
    mov r0, #{ST_NOTALL}
    str r0, [r11, #{S_STATUS}]
ld_close:
    ldr r0, =FIL
    bl {F_CLOSE:#x}
    ldr r0, [r11, #{S_REJECTED}]
    cmp r0, #0
    blne err_window
ld_out:
    pop {{r4, r5, r6, r7, r8, r9, r10, r11, lr}}
    mov r0, r6
    bx lr

; ===================================================== the error window: the first sample left out, as on the red (sample_errors.py)
; Builds "Sample <n>" and the reason, then opens the firmware's error window with our code; the window stays until EXIT.
; The user interface task may still wait for the end of this load (load_bar.py:ui_gate): the firmware drops an open message nobody
; listens to and refuses every later one, so the window then opens in ui_built.
err_window:
    push {{r4, lr}}
    ldr r4, =ERR
    ldr r0, =t_title
    add r1, r4, #{E_TITLE}
    ldr r2, [r4, #{E_SLOT}]
    add r2, r2, #1
    bl fill
    ldr r2, [r4, #{E_WHY}]
    ldr r0, =t_other
    cmp r2, #{R_WAV}
    ldreq r0, =t_bad
    cmp r2, #{R_TAG}
    ldreq r0, =t_tag
    cmp r2, #{R_CHANNELS}
    ldreq r0, =t_channels
    cmp r2, #{R_BITS}
    ldreq r0, =t_bits
    cmp r2, #{R_RATE}
    ldreq r0, =t_rate
    cmp r2, #{R_BIG}
    ldreq r0, =t_big
    cmp r2, #{R_FULL}
    ldreq r0, =t_full
    add r1, r4, #{E_TEXT}
    ldr r2, [r4, #{E_VAL}]
    bl fill
    mov r0, #1
    str r0, [r4, #{E_OPEN}]
    bl err_open
    pop {{r4, pc}}

; Opens the window that waits, once the screens listen. The start and the user interface task both come here, the swap lets one of
; them open it.
err_open:
    push {{r4, lr}}
    ldr r1, ={WINDOW_LISTENER:#x}
    ldr r1, [r1]
    cmp r1, #0
    ldrbne r1, [r1, #0x70]
    cmpne r1, #0
    beq eo_out
    ldr r1, =ERR
    add r1, r1, #{E_OPEN}
    mov r0, #0
    .word 0xE1010090            ; swp r0, r0, [r1]
    cmp r0, #1                  ; the image holds 0xFF there
    moveq r0, #{ERROR_WINDOW:#x}
    moveq r1, #{OUR_CODE:#x}
    bleq {OPEN_WINDOW:#x}
eo_out:
    pop {{r4, pc}}

ui_built:                       ; the call behind the user interface task's screens (r0 = its argument)
    push {{r0, lr}}
    bl err_open
    pop {{r0, lr}}
    b {UI_NEXT:#x}

; r0 = a template, r1 = where to write it, r2 = a number: the template is copied, a # becomes the number
fill:
    push {{r4, lr}}
    mov r4, r2
fill_next:
    ldrb r3, [r0], #1
    cmp r3, #0x23
    beq fill_number
    strb r3, [r1], #1
    cmp r3, #0
    bne fill_next
    pop {{r4, pc}}
fill_number:
    push {{r0}}
    mov r0, r4
    bl put_decimal
    pop {{r0}}
    b fill_next

; r0 = a number (cut at 999999), r1 = where to write it; r1 moves behind the digits
put_decimal:
    ldr r2, =1000000
    cmp r0, r2
    subhs r0, r2, #1
    mov r3, #0
    mov r2, #0
    ldr ip, =100000
pd100000:
    cmp r0, ip
    subhs r0, r0, ip
    addhs r2, r2, #1
    bhs pd100000
    orrs r3, r3, r2
    addne r2, r2, #0x30
    strbne r2, [r1], #1
    mov r2, #0
    ldr ip, =10000
pd10000:
    cmp r0, ip
    subhs r0, r0, ip
    addhs r2, r2, #1
    bhs pd10000
    orrs r3, r3, r2
    addne r2, r2, #0x30
    strbne r2, [r1], #1
    mov r2, #0
    ldr ip, =1000
pd1000:
    cmp r0, ip
    subhs r0, r0, ip
    addhs r2, r2, #1
    bhs pd1000
    orrs r3, r3, r2
    addne r2, r2, #0x30
    strbne r2, [r1], #1
    mov r2, #0
    ldr ip, =100
pd100:
    cmp r0, ip
    subhs r0, r0, ip
    addhs r2, r2, #1
    bhs pd100
    orrs r3, r3, r2
    addne r2, r2, #0x30
    strbne r2, [r1], #1
    mov r2, #0
    ldr ip, =10
pd10:
    cmp r0, ip
    subhs r0, r0, ip
    addhs r2, r2, #1
    bhs pd10
    orrs r3, r3, r2
    addne r2, r2, #0x30
    strbne r2, [r1], #1
    add r0, r0, #0x30
    strb r0, [r1], #1
    bx lr

window_title:                   ; the call that makes the window's title object (r0 = its size), r7 = the code, r9 the title
    cmp r7, #{OUR_CODE:#x}
    ldreq r9, =ERR_TITLE
    b {ALLOC:#x}
window_text:                    ; the same for its line, r7 = the code - 1, r8 the line
    cmp r7, #{OUR_CODE_TEXT:#x}
    ldreq r8, =ERR_TEXT
    b {ALLOC:#x}

t_title:
    .asciz "Sample #"
t_tag:
    .asciz "not PCM, tag #"
t_channels:
    .asciz "# channels, max 2"
t_bits:
    .asciz "# bit, use 16"
t_rate:
    .asciz "# Hz not usable"
t_big:
    .asciz "too big for memory"
t_full:
    .asciz "too many samples"
t_bad:
    .asciz "bad WAV file"
t_other:
    .asciz "cannot be loaded"
.align 2
.pool

; The loading animation's progress (tools/patch/load_bar.py:bar_progress, its entry at ANIM_ENTRY) with the file's position,
; when the set has it (FF without). Keeps every register.
us_progress:
    push {{r0, r1, r2, r3, r12, lr}}
    ldr r12, ={ANIM_ENTRY:#x}
    ldr r0, [r12]
    cmn r0, #1
    ldrne r0, =FIL
    blxne r12
    pop {{r0, r1, r2, r3, r12, pc}}

; PATH = the update's folder (the firmware's own function) + "Sample/e2sSample.all"
make_path:
    push {{r4, lr}}
    sub sp, sp, #0x10
    mov r0, sp
    ldr r1, ={FOLDER_ID:#x}
    bl {FOLDER:#x}
    ldr r1, [sp]
    ldr r0, =PATH
    mov r2, #0x3F
mp_folder:
    ldrb r3, [r1], #1
    cmp r3, #0
    beq mp_tail
    strb r3, [r0], #1
    subs r2, r2, #1
    bne mp_folder
mp_tail:
    ldr r1, =sample_name
mp_copy:
    ldrb r3, [r1], #1
    strb r3, [r0], #1
    cmp r3, #0
    bne mp_copy
    mov r0, sp
    bl {STRING_FREE:#x}
    add sp, sp, #0x10
    pop {{r4, pc}}

; r0 = file offset, r1 = destination, r2 = bytes: r0 = 0 when they all came
read_at:
    push {{r4, r5, lr}}
    mov r4, r1
    mov r5, r2
    mov r1, r0
    ldr r0, =FIL
    bl {F_LSEEK:#x}
    cmp r0, #0
    bne ra_fail
    ldr r0, =FIL
    mov r1, r4
    mov r2, r5
    add r3, r11, #{S_BR}
    bl {F_READ:#x}
    cmp r0, #0
    bne ra_fail
    ldr r0, [r11, #{S_BR}]
    subs r0, r0, r5
    pop {{r4, r5, pc}}
ra_fail:
    mov r0, #1
    pop {{r4, r5, pc}}

; S_NEXT = the start of the samples' own window
free_start:
    ldr r2, ={USER_PCM:#x}
    str r2, [r11, #{S_NEXT}]
    bx lr

; ===================================================== one sample, r4 = its offset in the file, r10 = its slot; keeps r10 and r11
load_one:
    push {{r10, lr}}
    sub r0, r10, #{FIRST_USER}
    add r0, r0, #1
    str r0, [r11, #{S_K}]
    ldr r0, [r11, #{S_MODE}]
    cmp r0, #1
    beq lo_head
    ldr r0, [r11, #{S_LOADED}]
    cmp r0, #{USER_MAX}
    bhs lo_rej_full
lo_head:
    mov r0, r4
    add r1, r11, #{S_HEAD}
    mov r2, #44
    bl read_at
    cmp r0, #0
    bne lo_rej_read
    add r5, r11, #{S_HEAD}
    ldr r0, [r5]
    ldr r1, =0x46464952         ; "RIFF"
    cmp r0, r1
    ldreq r0, [r5, #8]
    ldreq r1, =0x45564157       ; "WAVE"
    cmpeq r0, r1
    ldreq r0, [r5, #12]
    ldreq r1, =0x20746d66       ; "fmt "
    cmpeq r0, r1
    ldreq r0, [r5, #16]
    cmpeq r0, #16
    ldreq r0, [r5, #36]
    ldreq r1, =0x61746164       ; "data"
    cmpeq r0, r1
    bne lo_rej_wav
    ldr r0, [r5, #20]           ; format 1 (PCM), 1 or 2 channels
    mov r7, r0, lsr #16
    mov r0, r0, lsl #16
    cmp r0, #0x10000
    bne lo_rej_tag
    cmp r7, #1
    cmpne r7, #2
    bne lo_rej_channels
    ldr r0, [r5, #32]           ; block align, bits
    mov r0, r0, lsr #16
    cmp r0, #16
    bne lo_rej_bits
    ldr r8, [r5, #24]           ; rate
    cmp r8, #1000
    blo lo_rej_rate
    ldr r0, =192000
    cmp r8, r0
    bhi lo_rej_rate
    ldr r9, [r5, #40]           ; data bytes
    sub r0, r7, #1
    mov r6, r9, lsr r0          ; bytes as 16-bit mono: data / channels, whole values
    bic r6, r6, #1
    cmp r6, #4
    blo lo_rej_wav
    str r6, [r11, #{S_BYTES}]
    ; the esli record behind the data: name, start, loop, end, one-shot
    sub r0, r6, #2
    str r0, [r11, #{S_END}]
    str r0, [r11, #{S_LOOP}]
    mov r0, #0
    str r0, [r11, #{S_START}]
    str r0, [r11, #{S_FLAGS}]
    strb r0, [r11, #{S_DECLICK}]
    mov r0, #1
    str r0, [r11, #{S_ONESHOT}]
    ldr r0, =0x52455355         ; "USER"
    str r0, [r11, #{S_NAME}]
    mov r0, #0
    str r0, [r11, #{S_NAME} + 4]
    str r0, [r11, #{S_NAME} + 8]
    str r0, [r11, #{S_NAME} + 12]
    add r0, r4, #44
    add r0, r0, r9
    and r1, r9, #1
    add r0, r0, r1
    add r1, r11, #{S_ESLI}
    mov r2, #{ESLI_READ}
    bl read_at
    cmp r0, #0
    bne lo_stream
    add r5, r11, #{S_ESLI}
    ldr r0, [r5]
    ldr r1, =0x67726f6b         ; "korg"
    cmp r0, r1
    ldreq r0, [r5, #8]
    ldreq r1, =0x696c7365       ; "esli"
    cmpeq r0, r1
    bne lo_stream
    add r5, r5, #16             ; the record
    ldrb r0, [r5, #54]          ; REVERSE, PLAY LEVEL, TUNE
    and r0, r0, #1
    ldrb r1, [r5, #66]
    cmp r1, #0
    orrne r0, r0, #0x100
    ldrb r1, [r5, #77]
    orr r0, r0, r1, lsl #16
    str r0, [r11, #{S_FLAGS}]
    ldrb r0, [r5, #53]          ; DECLICK
    and r0, r0, #1
    strb r0, [r11, #{S_DECLICK}]
    add r0, r5, #2
    add r1, r11, #{S_NAME}
    mov r2, #15
lo_name:
    ldrb r3, [r0], #1
    strb r3, [r1], #1
    cmp r3, #0
    beq lo_named
    subs r2, r2, #1
    bne lo_name
lo_named:
    mov r3, #0
lo_name_zero:                   ; up to 16 bytes in all: the zero behind the name already counts
    strb r3, [r1], #1
    subs r2, r2, #1
    bgt lo_name_zero
    ; start, loop and end as byte offsets of a value (of both channels in a stereo file); outside the sample the defaults stay
    ldr r0, [r5, #48]
    ldr r1, [r5, #44]
    ldr r2, [r5, #40]
    cmp r7, #2
    moveq r0, r0, lsr #1
    moveq r1, r1, lsr #1
    moveq r2, r2, lsr #1
    bic r0, r0, #1
    bic r1, r1, #1
    bic r2, r2, #1
    sub r3, r6, #2
    cmp r0, r3
    bhi lo_stream
    cmp r1, r0
    bhi lo_stream
    cmp r2, r0
    bhi lo_stream
    str r2, [r11, #{S_START}]
    str r1, [r11, #{S_LOOP}]
    str r0, [r11, #{S_END}]
    ldrb r0, [r5, #52]
    str r0, [r11, #{S_ONESHOT}]
lo_stream:
    ; the room: the values, 64 bytes of zeros, on 32 bytes, before the window's end
    ldr r0, [r11, #{S_NEXT}]
    add r1, r6, #0x5F
    bic r1, r1, #0x1F
    add r1, r0, r1
    ldr r2, ={PCM_END:#x}
    cmp r1, r2
    bhi lo_rej_big
    ; the tables have room
    ldr r0, =COUNT_INST
    ldr r0, [r0]
    cmp r0, #{LIMIT_INST:#x}
    bhs lo_rej_full
    ldr r0, =COUNT_MSPR
    ldr r0, [r0]
    cmp r0, #{LIMIT_INST:#x}
    bhs lo_rej_full
    ldr r0, =COUNT_MSRL
    ldr r0, [r0]
    cmp r0, #{LIMIT_MSRL:#x}
    bhs lo_rej_full
    ldr r0, =COUNT_SMPR
    ldr r0, [r0]
    cmp r0, #{LIMIT_MSRL:#x}
    bhs lo_rej_full
    ; the values, a block at a time; r9 = data bytes left (whole frames), r5 = where in the DSP
    mov r0, r7, lsl #1
    sub r0, r0, #1
    bic r9, r9, r0
    ldr r5, [r11, #{S_NEXT}]
    add r0, r4, #44
    ldr r1, =BUF
    mov r2, #0
    bl read_at                  ; only the seek: 0 bytes
    cmp r0, #0
    bne lo_rej_read
lo_block:
    mov r8, #{BLOCK:#x}
    cmp r9, r8
    movlo r8, r9
    bl rev_seek
    ldr r0, =FIL
    ldr r1, =BUF
    mov r2, r8
    add r3, r11, #{S_BR}
    bl {F_READ:#x}
    cmp r0, #0
    bne lo_rej_read
    ldr r0, [r11, #{S_BR}]
    cmp r0, r8
    bne lo_rej_read
    sub r9, r9, r8
    cmp r7, #2
    bne lo_mono
    ; stereo: (left + right) / 2, in place
    ldr r0, =BUF
    mov r1, r0
    mov r2, r8, lsr #2
lo_mix:
    ldrb r3, [r0], #1
    ldrb ip, [r0], #1
    orr r3, r3, ip, lsl #8
    mov r3, r3, lsl #16
    ldrb ip, [r0], #1
    ldrb lr, [r0], #1
    orr ip, ip, lr, lsl #8
    mov ip, ip, lsl #16
    mov r3, r3, asr #16
    add r3, r3, ip, asr #16
    mov r3, r3, asr #1          ; (left + right) / 2, rounded down
    strb r3, [r1], #1
    mov r3, r3, lsr #8
    strb r3, [r1], #1
    subs r2, r2, #1
    bne lo_mix
    mov r8, r8, lsr #1
lo_mono:
    bl pcm_fx
    cmp r9, #0
    bne lo_write
    ; the last block: 64 bytes of zeros behind it, then on 32 bytes
    ldr r0, =BUF
    add r1, r8, #0x5F
    bic r1, r1, #0x1F
    mov r2, #0
lo_zero:
    strb r2, [r0, r8]
    add r8, r8, #1
    cmp r8, r1
    blo lo_zero
lo_write:
    ldr r0, [r11, #{S_PORT}]
    mov r1, r5
    ldr r2, =BUF
    mov r3, r8, lsr #1
    bl dsp_put
    add r5, r5, r8
    bl us_progress
    cmp r9, #0
    bne lo_block
    bl add_tables
    bl note_user
    bl dc_load
    str r5, [r11, #{S_NEXT}]
    pop {{r10, pc}}
lo_rej_read:                    ; a read of the card failed
    mov r0, #{R_READ}
    mov r1, #0
    b lo_rej_why
lo_rej_wav:                     ; not a RIFF/WAVE with fmt and data, or no values
    mov r0, #{R_WAV}
    mov r1, #0
    b lo_rej_why
lo_rej_tag:                     ; r0 = the format tag << 16
    mov r1, r0, lsr #16
    mov r0, #{R_TAG}
    b lo_rej_why
lo_rej_channels:
    mov r0, #{R_CHANNELS}
    mov r1, r7
    b lo_rej_why
lo_rej_bits:                    ; r0 = bits per sample
    mov r1, r0
    mov r0, #{R_BITS}
    b lo_rej_why
lo_rej_rate:
    mov r0, #{R_RATE}
    mov r1, r8
    b lo_rej_why
lo_rej_big:
    mov r0, #{R_BIG}
    mov r1, #0
    b lo_rej_why
lo_rej_full:                    ; USER_MAX samples are loaded, or the firmware's sample tables are full
    mov r0, #{R_FULL}
    mov r1, #0
; r0 = the reason, r1 = its value: the first sample left out is remembered with its slot (pushed r10) for the error window
lo_rej_why:
    ldr r2, [r11, #{S_REJECTED}]
    cmp r2, #0
    bne lo_reject
    ldr r3, =ERR
    ldr r2, [sp]
    str r2, [r3, #{E_SLOT}]
    str r0, [r3, #{E_WHY}]
    str r1, [r3, #{E_VAL}]
lo_reject:
    ldr r0, [r11, #{S_REJECTED}]
    add r0, r0, #1
    str r0, [r11, #{S_REJECTED}]
    pop {{r10, pc}}

; ===================================================== the tables: SMPR, MSRL, MSPR, MSVS, the counts and the oscillator record
add_tables:
    push {{r4, r5, r6, r7, r8, r9, lr}}
    ldr r0, [r11, #{S_HEAD} + 24]   ; the pitch word, for a one-shot's loop and the MSRL record
    bl pitch_word
    ldr r1, [r11, #{S_FLAGS}]   ; TUNE
    mov r1, r1, lsl #8
    mov r1, r1, asr #24
    add r9, r0, r1, lsl #{TUNE_SHIFT}
    ; start, loop and end as byte offsets of the sample, checked against its length
    ldr r6, [r11, #{S_BYTES}]
    sub r6, r6, #2              ; the last value
    ldr r2, [r11, #{S_END}]
    cmp r2, r6
    movhi r2, r6
    cmp r2, #0
    moveq r2, r6
    bic r2, r2, #1
    ldr r0, [r11, #{S_START}]
    cmp r0, r2
    movhi r0, #0
    bic r0, r0, #1
    ldr r1, [r11, #{S_LOOP}]
    cmp r1, r0
    movlo r1, r0
    cmp r1, r2
    movhi r1, r2
    bic r1, r1, #1
    str r0, [r11, #{S_START}]
    str r1, [r11, #{S_LOOP}]
    str r2, [r11, #{S_END}]
    ldr r3, [r11, #{S_ONESHOT}]
    cmp r3, #0
    movne r1, r2
    sub r1, r1, r0              ; loop, end: from the start
    sub r2, r2, r0
    ldr r3, [r11, #{S_NEXT}]
    add r0, r3, r0              ; the start in the DSP
    cmp r2, #{VOICE_MAX:#x}     ; a longer sample of the file plays its first VOICE_MAX bytes
    movhi r2, #{VOICE_MAX:#x}
    cmp r1, r2
    movhi r1, r2
    cmp r1, r2
    ldr r3, ={SMPR_FLAGS:#x}
    orreq r3, r3, #{ONE_SHOT:#x}
    moveq ip, r9
    bleq oneshot_tail
    ldr r4, =COUNT_SMPR
    mov ip, #{S_IX}
    bl tab_ix
    mov r5, r4
    ldr ip, =SMPR
    add ip, ip, r5, lsl #4
    str r0, [ip]
    str r1, [ip, #4]
    str r2, [ip, #8]
    str r3, [ip, #12]
    ; MSRL: 127, 0, sample, pitch word, FFFF
    mov r0, r9
    ldr r4, =COUNT_MSRL
    mov ip, #{S_IX} + 2
    bl tab_ix
    mov r6, r4
    ldr ip, =MSRL
    add ip, ip, r6, lsl #3
    mov r1, #0x7F
    strb r1, [ip]
    mov r1, #0
    strb r1, [ip, #1]
    strb r5, [ip, #2]
    mov r1, r5, lsr #8
    strb r1, [ip, #3]
    strb r0, [ip, #4]
    mov r1, r0, lsr #8
    strb r1, [ip, #5]
    mov r1, #0xFF
    strb r1, [ip, #6]
    strb r1, [ip, #7]
    ; MSPR: the first 8 characters of the name, the layer, 0
    ldr r4, =COUNT_MSPR
    mov ip, #{S_IX} + 4
    bl tab_ix
    mov r7, r4
    ldr ip, =MSPR
    add ip, ip, r7, lsl #4
    ldr r0, [r11, #{S_NAME}]
    str r0, [ip]
    ldr r0, [r11, #{S_NAME} + 4]
    str r0, [ip, #4]
    str r6, [ip, #8]
    mov r0, #0
    str r0, [ip, #12]
    ; MSVS: the template instrument's record, one zone over all keys to the new MSPR, the template's level in all four
    ldr r0, =OSC_TABLE + {TEMPLATE_AT:#x} + 0x12
    ldrb r1, [r0]
    ldrb r2, [r0, #1]
    orr r1, r1, r2, lsl #8
    sub r1, r1, #0x32
    ldr r0, =MSVS
    add r1, r0, r1, lsl #5
    ldr r4, =COUNT_INST
    mov ip, #{S_IX} + 6
    bl tab_ix
    mov r8, r4
    add ip, r0, r8, lsl #5
    mov r2, #0
ms_copy:
    ldr r3, [r1, r2]
    str r3, [ip, r2]
    add r2, r2, #4
    cmp r2, #32
    bne ms_copy
    mov r2, #0x7F
    strb r2, [ip, #8]
    strb r2, [ip, #9]
    strb r2, [ip, #10]
    strb r2, [ip, #11]
    ldrb r2, [ip, #0x18]
    ldrb r3, [ip, #0x19]
    mov r1, #0
ms_zone:
    add r0, ip, r1, lsl #1
    strb r7, [r0, #0x10]
    mov r9, r7, lsr #8
    strb r9, [r0, #0x11]
    strb r2, [r0, #0x18]
    strb r3, [r0, #0x19]
    add r1, r1, #1
    cmp r1, #4
    bne ms_zone
    ; the oscillator record of the number S_K: the template's, the name, group [User], the wave of the instrument
    ldr r0, [r11, #{S_K}]
    add r0, r0, #{OSC_LAST:#x}
    ldr ip, =OSC_TABLE
    add r1, ip, #{TEMPLATE_AT:#x}
    add ip, ip, r0, lsl #5
    mov r2, #0
os_copy:
    ldr r3, [r1, r2]
    str r3, [ip, r2]
    add r2, r2, #4
    cmp r2, #32
    bne os_copy
    ldr r0, [r11, #{S_NAME}]
    str r0, [ip]
    ldr r0, [r11, #{S_NAME} + 4]
    str r0, [ip, #4]
    ldr r0, [r11, #{S_NAME} + 8]
    str r0, [ip, #8]
    ldr r0, [r11, #{S_NAME} + 12]
    bic r0, r0, #0xFF000000
    str r0, [ip, #12]
    mov r0, #{USER_GROUP}
    strb r0, [ip, #0x10]
    add r0, r8, #0x32
    strb r0, [ip, #0x12]
    mov r0, r0, lsr #8
    strb r0, [ip, #0x13]
    pop {{r4, r5, r6, r7, r8, r9, pc}}

; r1 = r2 = a one-shot's end, from its start, ip = its pitch word -> r1 = the start of its last min_loop(word) bytes (or of the
; sample, when shorter); r2 = the end, 2 bytes on when the sample is a single value. The blue's DSP needs a loop longer than a
; voice's step: it holds the step under the loop's length (Korg's DSP at 0xFFA071E8), so a loop of 0 bytes makes the step -1
; and the voice ends at once, silent. The loop is Korg's minimum loop length of the red for the sample's key (os_min), the step
; up to key 128, so no note is held back. A one-shot voice (SMPR flag bit 16) ends at the loop's first turn, so the tail plays
; once. Keeps r0, r3 to r11.
oneshot_tail:
    movs ip, ip, asr #8
    movmi ip, #0
    cmp ip, #127
    movgt ip, #127
    ldr r1, =os_min
    add r1, r1, ip, lsl #1
    ldrh r1, [r1]
    subs r1, r2, r1
    movlo r1, #0
    cmp r1, r2
    addeq r2, r2, #2
    bx lr
os_min:                         ; min_loop() per key 0 to 127, u16
{OS_MIN}

; r0 = rate -> r0 = 256 * (ROOT_KEY + 12 * log2(48000 / rate)), 1/256 semitone
pitch_word:
    push {{r4, lr}}
    bl log2q
    mov r4, r0
    ldr r0, =48000
    bl log2q
    sub r0, r0, r4
    mov r0, r0, asr #4
    ldr r1, =3072
    mul r2, r0, r1
    mov r0, r2, asr #12
    add r0, r0, #{ROOT_WORD:#x}
    pop {{r4, pc}}

; r0 = x (1 or more) -> r0 = log2(x) in 1/65536; uses r1 to r3 and ip
log2q:
    mov r1, #0
    mov r2, r0
lq_int:
    cmp r2, #1
    movhi r2, r2, lsr #1
    addhi r1, r1, #1
    bhi lq_int
    rsbs r2, r1, #15
    movpl r3, r0, lsl r2
    rsbmi r2, r2, #0
    movmi r3, r0, lsr r2
    mov r0, r1, lsl #16
    mov r2, #0x8000
lq_frac:
    mul ip, r3, r3
    mov r3, ip, lsr #15
    cmp r3, #0x10000
    movhs r3, r3, lsr #1
    orrhs r0, r0, r2
    movs r2, r2, lsr #1
    bne lq_frac
    bx lr

.pool
sample_name:
.asciz "Sample/e2sSample.all"
user_group:
.asciz "[User]"

; ===================================================== run time: IMPORT SAMPLE and SAMPLE EDIT, and what the load shares with them
.org {CODE2:#x}
; The vector the BLECH menu calls (fixed places): us_import, us_set, us_store, then a mark that the code is there, us_info and
; where the browser of IMPORT SAMPLE keeps its folder.
us_api:
    b us_import
    b us_set
    b us_store
    .word 0x53554C42            ; "BLUS"
    b us_info
    .word {WAV_DIR:#x}
    b us_rec_start
    b us_rec_stop
    b us_rec_pos
    b us_rec_write
    b us_delete
    b us_free
    b us_preview
    b us_step
    b us_first

; ----------------------------------------------------- the list: Korg's records, then the [User] numbers with a sample
; r0 = a [User] number -> r0 = its UT record, or 0 when no sample is loaded there. Clobbers r1 only.
ut_of:
    cmp r0, #{TAKE_K}
    ldr r1, =MAP
    ldrblo r0, [r1, r0]
    movhs r0, #0
    sub r0, r0, #1
    cmp r0, #{USER_MAX}
    ldrlo r1, =UT
    addlo r0, r1, r0, lsl #6
    movhs r0, #0
    bx lr

; S_LAST = the last index of the list: the record of the last number with a sample, 408 without one. Clobbers r0 to r2.
list_end:
    ldr r1, =MAP
    ldr r0, ={USER_NUMBERS}
le_find:
    ldrb r2, [r1, r0]
    sub r2, r2, #1
    cmp r2, #{USER_MAX}
    blo le_out
    subs r0, r0, #1
    bne le_find
le_out:
    add r0, r0, #{OSC_LAST:#x}
    str r0, [r11, #{S_LAST}]
    bx lr

; -> ip = the last index of the list; before the load it is not written yet (FF in the image), then 408
list_last:
    ldr ip, =STATE_LAST
    ldr ip, [ip]
    cmp ip, #{MAX_INDEX:#x}
    movhi ip, #{OSC_LAST:#x}
    bx lr

; r0 = an index -> flags ls when it is in the list. Clobbers r2.
osc_listed:
    cmp r0, #{OSC_LAST:#x}
    bxls lr
    ldr r2, =MAP - {OSC_LAST:#x}
    ldrb r2, [r2, r0]
    sub r2, r2, #1
    cmp r2, #{USER_MAX} - 1
    bx lr

; stands for `cmp r0, #0x198` in the scan to the next group, r0 = the next index, r3 = the record before it: both move on over
; empty [User] records; le while the list goes on
next_group_cmp:
    push {{lr}}
    bl list_last
ng_next:
    cmp r0, ip
    popgt {{pc}}
    bl osc_listed
    bls ng_listed
    add r0, r0, #1
    add r3, r3, #{OSC_STRIDE}
    b ng_next
ng_listed:
    cmp r0, ip
    pop {{pc}}

prev_group_last:                ; stands for `mov r1, #0x198`
    push {{lr}}
    bl list_last
    mov r1, ip
    pop {{pc}}

; stands for the head of the firmware's way back to a group's first record, r1 = an index -> r0: in [User] the first number with a
; sample, or r1 when none lies before it
group_start:
    cmp r1, #{OSC_LAST:#x}
    ldrls r3, =OSC_TABLE
    bls {GROUP_START_ON:#x}
    push {{lr}}
    ldr r0, ={OSC_COUNT}
gs_next:
    cmp r0, r1
    pophs {{pc}}
    bl osc_listed
    popls {{pc}}
    add r0, r0, #1
    b gs_next

; stands for `add r1, r1, #1` where the OSC TYPE page makes its number, r1 = an index: [User] n shows its slot, 500 + n
page_number:
    cmp r1, #{OSC_LAST:#x}
    addls r1, r1, #1
    addhi r1, r1, #500 - {OSC_LAST}
    bx lr

; r7 = the index, r4 = index + the knob's steps -> r4 = the index that many places on in the list, round its ends
step_wrap:
    push {{r5, lr}}
    bl list_last
    sub r5, r4, r7
    mov r0, r7
sw_steps:
    cmp r5, #0
    beq sw_out
    blt sw_down
    sub r5, r5, #1
sw_up:
    add r0, r0, #1
    cmp r0, ip
    movhi r0, #0
    bl osc_listed
    bhi sw_up
    b sw_steps
sw_down:
    add r5, r5, #1
sw_back:
    subs r0, r0, #1
    movmi r0, ip
    bl osc_listed
    bhi sw_back
    b sw_steps
sw_out:
    mov r4, r0
    pop {{r5, pc}}

; r0 = a [User] number: its oscillator record empty, silent and without a name. Clobbers r0 to r3.
osc_empty:
    ldr r1, =USER_OSC - {OSC_STRIDE}
    add r1, r1, r0, lsl #5
    ldr r0, =EMPTY_REC
    mov r2, #{OSC_STRIDE}
oe_copy:
    subs r2, r2, #4
    ldr r3, [r0, r2]
    str r3, [r1, r2]
    bne oe_copy
    bx lr

; r0 = a [User] number, r1 = steps, up or down: the menu's dial over the numbers with a sample -> r0 = the number that many of
; them on, at most the last or the first; from a number without one (or 0 steps there) the next above, else the last below;
; 0 when there is none. Keeps r4 to r11.
us_step:
    push {{r4, r5, r6, lr}}
    mov r4, r0
    mov r5, r1
    ldr r6, ={USER_NUMBERS}
    cmp r4, r6
    movhi r4, r6
uv_steps:
    cmp r5, #0
    beq uv_out
    mov r0, r4
    bgt uv_up
    add r5, r5, #1
    bl us_below
    b uv_moved
uv_up:
    sub r5, r5, #1
    bl us_above
uv_moved:
    cmp r0, #0
    movne r4, r0
    bne uv_steps
uv_out:
    mov r0, r4
    bl ut_of
    cmp r0, #0
    movne r0, r4
    popne {{r4, r5, r6, pc}}
    mov r0, r4
    bl us_above
    cmp r0, #0
    moveq r0, r4
    bleq us_below
    pop {{r4, r5, r6, pc}}

; r0 = a [User] number, r6 = USER_NUMBERS -> r0 = the next number above or below it with a sample, 0 for none. Clobbers r1 to r3.
us_above:
    ldr r1, =MAP
ua_next:
    add r0, r0, #1
    cmp r0, r6
    movhi r0, #0
    bxhi lr
    ldrb r2, [r1, r0]
    sub r2, r2, #1
    cmp r2, #{USER_MAX}
    bxlo lr
    b ua_next
us_below:
    ldr r1, =MAP
ub_next:
    subs r0, r0, #1
    movls r0, #0
    bxls lr
    ldrb r2, [r1, r0]
    sub r2, r2, #1
    cmp r2, #{USER_MAX}
    bxlo lr
    b ub_next

; -> r0 = the first free [User] number: no sample in the list nor in the file there; 0 when every number has one. Clobbers r1 to r3.
us_first:
    ldr r1, =MAP
    ldr r2, ={USER_NUMBERS}
    mov r0, #1
uf_next:
    ldrb r3, [r1, r0]
    cmp r3, #0
    bxeq lr
    add r0, r0, #1
    cmp r0, r2
    bls uf_next
    mov r0, #0
    bx lr

; r4 = the address of a table's count, ip = the place in STATE of the record's index -> r4 = the record's index. Appending
; (S_MODE 0) takes the count, raises it and keeps the index there; S_MODE 1 takes the index kept. Keeps r0 to r3.
tab_ix:
    push {{r0, r1}}
    ldr r0, [r11, #{S_MODE}]
    cmp r0, #1
    ldrheq r4, [r11, ip]
    beq tx_out
    ldr r0, [r4]
    add r1, r0, #1
    str r1, [r4]
    strh r0, [r11, ip]
    mov r4, r0
tx_out:
    pop {{r0, r1}}
    bx lr

; the load's block (r8 bytes, r9 left before it, r4 the entry): REVERSE reads the blocks from the end
rev_seek:
    ldrb r0, [r11, #{S_FLAGS}]
    tst r0, #1
    bxeq lr
    add r1, r4, #44
    add r1, r1, r9
    sub r1, r1, r8
    ldr r0, =FIL
    b {F_LSEEK:#x}

; r8 bytes of 16-bit mono in BUF: PLAY LEVEL +12 dB times 4 held in the 16-bit range, REVERSE turns the block round
pcm_fx:
    ldr r0, [r11, #{S_FLAGS}]
    tst r0, #0x100
    beq pf_rev
    ldr r1, =BUF
    add r2, r1, r8
    ldr ip, =0x7FFF
pf_gain:
    cmp r1, r2
    bhs pf_rev
    ldrsh r3, [r1]
    mov r3, r3, lsl #2
    cmp r3, ip
    movgt r3, ip
    cmn r3, #0x8000
    mvnlt r3, ip
    strh r3, [r1], #2
    b pf_gain
pf_rev:
    tst r0, #1
    bxeq lr
    ldr r1, =BUF
    add r2, r1, r8
    sub r2, r2, #2
pf_swap:
    cmp r1, r2
    bxhs lr
    ldrh r3, [r1]
    ldrh ip, [r2]
    strh ip, [r1], #2
    strh r3, [r2], #-2
    b pf_swap

; DSP_WRITE's arguments: at start the firmware's writer, at run time (RT_RUN 1) the one under the firmware's lock
dsp_put:
    ldr ip, =RT
    ldr ip, [ip, #{RT_RUN}]
    cmp ip, #1
    bne {DSP_WRITE:#x}
    mov r0, r1
    mov r1, r2
    mov r2, r3
    b {HW_DSP_WRITE:#x}

; behind add_tables: the UT record of the [User] number S_K (its own, or the next one for a number without a sample, which MAP and
; the list then have), slot r10, entry r4, at S_NEXT in the DSP. Keeps r4 to r11.
note_user:
    push {{lr}}
    ldr r0, [r11, #{S_K}]
    bl ut_of
    movs r1, r0
    bne nu_fill
    ldr r2, [r11, #{S_LOADED}]
    ldr r1, =UT
    add r1, r1, r2, lsl #6
    add r2, r2, #1
    str r2, [r11, #{S_LOADED}]
    ldr r3, =MAP
    ldr r0, [r11, #{S_K}]
    strb r2, [r3, r0]
nu_fill:
    strh r10, [r1, #{U_SLOT}]
    ldrh r0, [r11, #{S_HEAD} + 22]
    strb r0, [r1, #{U_CH}]
    ldr r0, [r11, #{S_IX}]
    str r0, [r1, #{U_IX}]
    ldr r0, [r11, #{S_IX} + 4]
    str r0, [r1, #{U_IX} + 4]
    str r4, [r1, #{U_ENTRY}]
    ldr r0, [r11, #{S_HEAD} + 40]
    add r2, r4, #44
    add r2, r2, r0
    and r0, r0, #1
    add r2, r2, r0
    add r2, r2, #16
    str r2, [r1, #{U_ESLI}]
    ldr r0, [r11, #{S_BYTES}]
    str r0, [r1, #{U_BYTES}]
    ldr r0, [r11, #{S_NEXT}]
    str r0, [r1, #{U_BASE}]
    ldr r0, [r11, #{S_START}]
    str r0, [r1, #{U_START}]
    ldr r0, [r11, #{S_LOOP}]
    str r0, [r1, #{U_LOOP}]
    ldr r0, [r11, #{S_END}]
    str r0, [r1, #{U_END}]
    ldr r0, [r11, #{S_HEAD} + 24]
    str r0, [r1, #{U_RATE}]
    ldr r0, [r11, #{S_FLAGS}]
    bic r0, r0, #0xFF000000
    ldr r2, [r11, #{S_ONESHOT}]
    cmp r2, #0
    orrne r0, r0, #0x01000000
    str r0, [r1, #{U_FLAGS}]
    ldrb r0, [r11, #{S_DECLICK}]
    strb r0, [r1, #{U_DECLICK}]
    pop {{lr}}
    b list_end

; behind note_user: a sample with DECLICK gets the moved points into its SMPR record (add_tables wrote the stored ones). Keeps r4 to r11.
dc_load:
    ldrb r1, [r11, #{S_DECLICK}]
    cmp r1, #0
    bxeq lr
    push {{r4, lr}}
    ldr r0, [r11, #{S_K}]
    bl ut_of
    mov r4, r0
    bl smpr_put
    pop {{r4, pc}}

; ----------------------------------------------------- IMPORT SAMPLE
; r0 = the path of a WAV file, r1 = the [User] number it goes to, 1 to USER_NUMBERS. A number that has a sample gets the new one
; (the old one's bytes stay in the file and the DSP until the next start).
; -> r0 = E_OK, or what stopped it. The file is written first and the head last; the sample plays at once.
us_import:
    push {{r4, r5, r6, r7, r8, r9, r10, r11, lr}}
    ldr r11, =STATE
    ldr r10, =RT
    str r0, [r10, #{RT_SRC}]
    str r1, [r10, #{RT_K}]
    mov r0, #1
    str r0, [r10, #{RT_RUN}]
    ldr r0, =SRC_FIL
    bl fil_clear
    ldr r0, =FIL
    bl fil_clear
    bl ui_ready
    cmp r0, #0
    bne ui_close
    bl k_room
    cmp r0, #0
    bne ui_close
    ldr r0, =SRC_FIL
    ldr r1, [r10, #{RT_SRC}]
    mov r2, #1                  ; FA_READ
    bl {F_OPEN:#x}
    cmp r0, #0
    movne r0, #{E_SRC}
    bne ui_close
    bl ui_parse
    cmp r0, #0
    bne ui_close
    bl ui_voice
    bne ui_close
    ldr r0, [r11, #{S_NEXT}]    ; room in the DSP: the values, 64 bytes of zeros, on 32 bytes
    ldr r1, [r10, #{RT_M}]
    add r1, r1, #0x5F
    bic r1, r1, #0x1F
    add r0, r0, r1
    ldr r1, ={PCM_END:#x}
    cmp r0, r1
    movhi r0, #{E_ROOM}
    bhi ui_close
    bl ui_open_all
    cmp r0, #0
    bne ui_close
    bl ui_slot
    cmp r0, #0
    bne ui_close
    bl ui_name
    bl ui_write
    cmp r0, #0
    bne ui_close
    ldr r0, =SRC_FIL
    bl {F_CLOSE:#x}
    bl ui_live
    cmp r0, #0
    bne ui_close
    ldr r0, [r10, #{RT_SLOT}]   ; the head last: the slot's offset
    mov r0, r0, lsl #2
    add r0, r0, #16
    ldr r1, =HDR
    add r1, r1, r0
    ldr r2, [r10, #{RT_ENTRY}]
    str r2, [r1]
    mov r2, #4
    bl write_at
    cmp r0, #0
    movne r0, #{E_CARD}
ui_close:
    mov r4, r0
    ldr r0, =SRC_FIL
    bl {F_CLOSE:#x}
    ldr r0, =FIL
    bl {F_CLOSE:#x}
    mov r0, r4
    pop {{r4, r5, r6, r7, r8, r9, r10, r11, pc}}

; -> r0 = 0 when the [User] number RT_K can take a sample: it has one, or the list and the tables have room for one more; else
; E_K (no such number) or E_FULL
k_room:
    push {{lr}}
    ldr r0, [r10, #{RT_K}]
    sub r1, r0, #1
    ldr r2, ={USER_NUMBERS}
    cmp r1, r2
    movhs r0, #{E_K}
    pophs {{pc}}
    bl ut_of
    cmp r0, #0
    movne r0, #0
    popne {{pc}}
    ldr r0, [r11, #{S_LOADED}]
    cmp r0, #{USER_MAX}
    movhs r0, #{E_FULL}
    pophs {{pc}}
    pop {{lr}}
    b rs_room

; -> r0 = 0 and Z set when a voice plays the parsed WAV's values to their end (RT_M up to VOICE_MAX), else E_ROOM
ui_voice:
    ldr r0, [r10, #{RT_M}]
    cmp r0, #{VOICE_MAX:#x}
    movls r0, #0
    movhi r0, #{E_ROOM}
    cmp r0, #0
    bx lr

; r0 = a file object: cleared, as the load clears its own before f_open
fil_clear:
    mov r1, #0
    mov r2, #0x400
fc_loop:
    subs r2, r2, #4
    str r1, [r0, r2]
    bne fc_loop
    bx lr

; -> r0 = 0 when the start's load left the tables in a state to add to (a file was read, or there was none), else E_OFF/E_FILE
ui_ready:
    ldr r0, [r11, #{S_STATUS}]
    cmp r0, #{ST_OK}
    moveq r0, #0
    bxeq lr
    cmp r0, #{ST_NOTALL}
    moveq r0, #{E_FILE}
    bxeq lr
    cmp r0, #{ST_NOFILE}
    movne r0, #{E_OFF}
    bxne lr
    push {{lr}}
    bl free_start               ; the load stopped before it set where the samples start
    mov r0, #{ST_OK}
    str r0, [r11, #{S_STATUS}]
    mov r0, #0
    pop {{pc}}

; r0 = offset, r1 = destination, r2 = bytes of the WAV being imported; r3 = another file object from src_at_fil -> r0 = 0 when all came
src_at:
    ldr r3, =SRC_FIL
src_at_fil:
    push {{r4, r5, r6, lr}}
    mov r4, r1
    mov r5, r2
    mov r6, r3
    mov r1, r0
    mov r0, r6
    bl {F_LSEEK:#x}
    cmp r0, #0
    bne sa_fail
    mov r0, r6
    mov r1, r4
    mov r2, r5
    add r3, r10, #{RT_BR}
    bl {F_READ:#x}
    cmp r0, #0
    bne sa_fail
    ldr r0, [r10, #{RT_BR}]
    subs r0, r0, r5
    pop {{r4, r5, r6, pc}}
sa_fail:
    mov r0, #1
    pop {{r4, r5, r6, pc}}

; r0 = offset in the sample file (-1: where the last write ended), r1 = source, r2 = bytes -> r0 = 0 when all were written
write_at:
    push {{r4, r5, lr}}
    mov r4, r1
    mov r5, r2
    cmn r0, #1
    beq wa_write
    mov r1, r0
    ldr r0, =FIL
    bl {F_LSEEK:#x}
    cmp r0, #0
    bne wa_fail
wa_write:
    ldr r0, =FIL
    mov r1, r4
    mov r2, r5
    add r3, r10, #{RT_BR}
    bl {F_WRITE:#x}
    cmp r0, #0
    bne wa_fail
    ldr r0, [r10, #{RT_BR}]
    subs r0, r0, r5
    pop {{r4, r5, pc}}
wa_fail:
    mov r0, #1
    pop {{r4, r5, pc}}

; r0 / r1 (r1 > 0) -> r0 = quotient, r1 = remainder; uses r2, r3 and ip
udiv:
    mov r2, r1
    mov r3, #1
ud_shift:
    cmp r2, r0, lsr #1
    movls r2, r2, lsl #1
    movls r3, r3, lsl #1
    bls ud_shift
    mov ip, #0
ud_sub:
    cmp r0, r2
    subhs r0, r0, r2
    addhs ip, ip, r3
    movs r3, r3, lsr #1
    movne r2, r2, lsr #1
    bne ud_sub
    mov r1, r0
    mov r0, ip
    bx lr

; the WAV's chunks: fmt before data; PCM (or extensible), 16 or 24 bit, 1 or 2 channels, 1 to 192 kHz -> r0 = 0, E_SRC or E_FMT
ui_parse:
    push {{r4, r5, r6, lr}}
    mov r0, #0
    add r1, r10, #{RT_FMT}      ; the first 12 bytes go where the fmt chunk will
    mov r2, #12
    bl src_at
    cmp r0, #0
    bne up_src
    ldr r0, [r10, #{RT_FMT}]
    ldr r1, =0x46464952         ; "RIFF"
    cmp r0, r1
    ldreq r0, [r10, #{RT_FMT} + 8]
    ldreq r1, =0x45564157       ; "WAVE"
    cmpeq r0, r1
    bne up_src
    mov r4, #12                 ; where the chunk is
    mov r5, #0                  ; 1 once fmt was read
    ldr r6, =SRC_FIL
    ldr r6, [r6, #{FIL_SIZE}]
up_walk:
    add r0, r4, #8
    cmp r0, r6
    bhi up_src
    mov r0, r4
    add r1, r10, #{RT_CHUNK}
    mov r2, #8
    bl src_at
    cmp r0, #0
    bne up_src
    ldr r0, [r10, #{RT_CHUNK}]
    ldr r1, =0x20746d66         ; "fmt "
    cmp r0, r1
    beq up_fmt
    ldr r1, =0x61746164         ; "data"
    cmp r0, r1
    beq up_data
up_next:
    ldr r0, [r10, #{RT_CHUNK} + 4]
    cmp r0, r6
    bhs up_src
    add r0, r0, #1
    bic r0, r0, #1
    add r4, r4, r0
    add r4, r4, #8
    b up_walk
up_fmt:
    ldr r0, [r10, #{RT_CHUNK} + 4]
    cmp r0, #16
    blo up_src
    add r0, r4, #8
    add r1, r10, #{RT_FMT}
    mov r2, #16
    bl src_at
    cmp r0, #0
    bne up_src
    mov r5, #1
    b up_next
up_data:
    cmp r5, #0
    beq up_src
    add r0, r4, #8
    str r0, [r10, #{RT_DATA}]
    ldr r1, [r10, #{RT_CHUNK} + 4]
    sub r0, r6, r0              ; a data chunk that says more than the file holds: what is there
    cmp r1, r0
    movhi r1, r0
    str r1, [r10, #{RT_DSIZE}]
    ldrh r0, [r10, #{RT_FMT}]
    cmp r0, #1
    ldrne r1, =0xFFFE
    cmpne r0, r1
    bne up_fmt_bad
    ldrh r4, [r10, #{RT_FMT} + 2]
    cmp r4, #1
    cmpne r4, #2
    bne up_fmt_bad
    ldr r0, [r10, #{RT_FMT} + 4]
    cmp r0, #1000
    blo up_fmt_bad
    ldr r1, =192000
    cmp r0, r1
    bhi up_fmt_bad
    str r0, [r10, #{RT_RATE}]
    ldrh r5, [r10, #{RT_FMT} + 14]
    cmp r5, #16
    cmpne r5, #24
    bne up_fmt_bad
    mov r5, r5, lsr #3
    mul r1, r5, r4
    str r4, [r10, #{RT_CH}]
    str r5, [r10, #{RT_BYTES}]
    str r1, [r10, #{RT_FRAME}]
    ldr r0, [r10, #{RT_DSIZE}]
    bl udiv
    mov r0, r0, lsl #1          ; bytes as 16-bit mono
    cmp r0, #4
    blo up_fmt_bad
    str r0, [r10, #{RT_M}]
    mov r0, #{BLOCK:#x}         ; a block of whole frames, 16 of them a step: as 16-bit mono a block fills whole 32-byte lines
    ldr r1, [r10, #{RT_FRAME}]
    bl udiv
    bic r0, r0, #15
    ldr r1, [r10, #{RT_FRAME}]
    mul r2, r0, r1
    str r2, [r10, #{RT_BLOCKB}]
    mov r0, #0
    pop {{r4, r5, r6, pc}}
up_src:
    mov r0, #{E_SRC}
    pop {{r4, r5, r6, pc}}
up_fmt_bad:
    mov r0, #{E_FMT}
    pop {{r4, r5, r6, pc}}

; the sample file, open to read and write (never made anew: FatFs here cannot shorten it); a missing one gets its head, a
; missing folder Sample is made -> r0 = 0, E_CARD or E_FILE; HDR holds the head, RT_ENTRY where a new sample goes
ui_open_all:
    push {{r4, lr}}
    bl make_path
    ldr r0, =FIL
    ldr r1, =PATH
    mov r2, #{FA_READ_WRITE} + {FA_OPEN_ALWAYS}
    bl {F_OPEN:#x}
    cmp r0, #{FR_NO_PATH}
    bne uo_opened
    bl ui_mkdir
    ldr r0, =FIL
    bl fil_clear
    ldr r0, =FIL
    ldr r1, =PATH
    mov r2, #{FA_READ_WRITE} + {FA_OPEN_ALWAYS}
    bl {F_OPEN:#x}
uo_opened:
    cmp r0, #0
    movne r0, #{E_CARD}
    popne {{r4, pc}}
    ldr r4, =FIL
    ldr r4, [r4, #{FIL_SIZE}]
    cmp r4, #0
    bne uo_head
    ldr r0, =HDR                ; a new file: the head without samples
    mov r1, #0
    mov r2, #0x1000
uo_zero:
    subs r2, r2, #4
    str r1, [r0, r2]
    bne uo_zero
    ldr r1, =head_magic
    ldmia r1, {{r1, r2, r3, ip}}
    stmia r0, {{r1, r2, r3, ip}}
    mov r0, #0
    ldr r1, =HDR
    mov r2, #0x1000
    bl write_at
    cmp r0, #0
    movne r0, #{E_CARD}
    popne {{r4, pc}}
    mov r4, #0x1000
    b uo_size
uo_head:
    mov r0, #0
    ldr r1, =HDR
    mov r2, #0x1000
    ldr r3, =FIL
    bl src_at_fil
    cmp r0, #0
    bne uo_bad
    ldr r1, =HDR
    ldr r0, [r1]
    ldr r2, =0x20733265         ; "e2s "
    cmp r0, r2
    ldreq r0, [r1, #4]
    ldreq r2, =0x706d6173       ; "samp"
    cmpeq r0, r2
    bne uo_bad
uo_size:
    add r4, r4, #1
    bic r4, r4, #1
    str r4, [r10, #{RT_ENTRY}]
    mov r0, #0
    pop {{r4, pc}}
uo_bad:
    mov r0, #{E_FILE}
    pop {{r4, pc}}

; PATH without its last part: the folder Sample, made
ui_mkdir:
    push {{r4, lr}}
    ldr r0, =PATH
    mov r4, #0
um_find:
    ldrb r1, [r0], #1
    cmp r1, #0x2F
    subeq r4, r0, #1
    cmp r1, #0
    bne um_find
    cmp r4, #0
    popeq {{r4, pc}}
    strb r1, [r4]
    ldr r0, =PATH
    bl {F_MKDIR:#x}
    mov r1, #0x2F
    strb r1, [r4]
    pop {{r4, pc}}

; RT_SLOT: the slot of [User] k -> r0 = 0, or E_FILE when the list has the number as free and the file has a sample there
ui_slot:
    ldr r0, [r10, #{RT_K}]
    add r1, r0, #{FIRST_USER}
    sub r1, r1, #1
    str r1, [r10, #{RT_SLOT}]
    ldr r2, =MAP
    ldrb r2, [r2, r0]
    cmp r2, #0
    movne r0, #0
    bxne lr
    ldr r2, =HDR + 16
    ldr r2, [r2, r1, lsl #2]
    cmp r2, #0
    moveq r0, #0
    movne r0, #{E_FILE}
    bx lr

; S_NAME: the file's name without folder and extension, at most 15 characters
ui_name:
    ldr r0, [r10, #{RT_SRC}]
    mov r1, r0
un_find:
    ldrb r2, [r0], #1
    cmp r2, #0x2F
    cmpne r2, #0x3A             ; a file in the card's root: "SD:name.wav"
    moveq r1, r0
    cmp r2, #0
    bne un_find
    add r3, r11, #{S_NAME}
    mov r2, #0
    str r2, [r3]
    str r2, [r3, #4]
    str r2, [r3, #8]
    str r2, [r3, #12]
    mov r2, #15
un_copy:
    ldrb r0, [r1], #1
    cmp r0, #0
    cmpne r0, #0x2E
    bxeq lr
    strb r0, [r3], #1
    subs r2, r2, #1
    bne un_copy
    bx lr

; the RIFF head of a mono sample of RT_M bytes at RT_RATE, written at RT_ENTRY -> r0 = 0 when written; r4 = RT_WAV, r5 = RT_M
uw_head:
    push {{lr}}
    add r4, r10, #{RT_WAV}
    ldr r5, [r10, #{RT_M}]
    ldr r0, =0x46464952         ; "RIFF"
    str r0, [r4]
    ldr r0, ={RIFF_FIXED}
    add r0, r0, r5
    str r0, [r4, #4]
    ldr r0, =0x45564157         ; "WAVE"
    str r0, [r4, #8]
    ldr r0, =0x20746d66         ; "fmt "
    str r0, [r4, #12]
    mov r0, #16
    str r0, [r4, #16]
    ldr r0, =0x00010001         ; PCM, mono
    str r0, [r4, #20]
    ldr r0, [r10, #{RT_RATE}]
    str r0, [r4, #24]
    mov r0, r0, lsl #1
    str r0, [r4, #28]
    ldr r0, =0x00100002         ; 2 bytes a frame, 16 bits
    str r0, [r4, #32]
    ldr r0, =0x61746164         ; "data"
    str r0, [r4, #36]
    str r5, [r4, #40]
    ldr r0, [r10, #{RT_ENTRY}]
    mov r1, r4
    mov r2, #44
    bl write_at
    pop {{pc}}

; the entry at RT_ENTRY: RIFF head, the values as 16-bit mono, the korg chunk -> r0 = 0, E_CARD or E_SRC
ui_write:
    push {{r4, r5, r8, r9, lr}}
    bl uw_head
    cmp r0, #0
    bne uw_card
    ldr r0, [r10, #{RT_DATA}]   ; the source at its values (a read of 0 bytes)
    ldr r1, =BUF
    mov r2, #0
    bl src_at
    cmp r0, #0
    bne uw_src
    mov r0, r5, lsr #1          ; whole frames
    ldr r1, [r10, #{RT_FRAME}]
    mul r9, r0, r1
uw_block:
    cmp r9, #0
    beq uw_esli
    ldr r8, [r10, #{RT_BLOCKB}]
    cmp r9, r8
    movlo r8, r9
    ldr r0, =SRC_FIL
    ldr r1, =BUF
    mov r2, r8
    add r3, r10, #{RT_BR}
    bl {F_READ:#x}
    cmp r0, #0
    bne uw_src
    ldr r0, [r10, #{RT_BR}]
    cmp r0, r8
    bne uw_src
    sub r9, r9, r8
    bl to_mono16
    mov r2, r0
    mvn r0, #0
    ldr r1, =BUF
    bl write_at
    cmp r0, #0
    bne uw_card
    b uw_block
uw_esli:
    bl ui_esli
    mvn r0, #0
    ldr r1, =ESLI_BUF
    ldr r2, ={KORG_LEN} + 8
    bl write_at
    cmp r0, #0
    bne uw_card
    pop {{r4, r5, r8, r9, pc}}
uw_card:
    mov r0, #{E_CARD}
    pop {{r4, r5, r8, r9, pc}}
uw_src:
    mov r0, #{E_SRC}
    pop {{r4, r5, r8, r9, pc}}

; BUF, r8 bytes of whole frames -> 16-bit mono in place (24 bit: the upper 16; stereo: (left + right) / 2 rounded down, as
; the load) -> r0 = bytes
to_mono16:
    push {{r4, r5, lr}}
    ldr r0, =BUF
    mov r1, r0
    add r2, r0, r8
    ldr r4, [r10, #{RT_CH}]
    ldr r5, [r10, #{RT_BYTES}]
tm_frame:
    cmp r0, r2
    bhs tm_done
    cmp r5, #3
    addeq r0, r0, #1
    ldrb r3, [r0], #1
    ldrb ip, [r0], #1
    orr r3, r3, ip, lsl #8
    mov r3, r3, lsl #16
    mov r3, r3, asr #16
    cmp r4, #2
    bne tm_put
    cmp r5, #3
    addeq r0, r0, #1
    ldrb ip, [r0], #1
    ldrb lr, [r0], #1
    orr ip, ip, lr, lsl #8
    mov ip, ip, lsl #16
    add r3, r3, ip, asr #16
    mov r3, r3, asr #1
tm_put:
    strb r3, [r1], #1
    mov r3, r3, lsr #8
    strb r3, [r1], #1
    b tm_frame
tm_done:
    ldr r0, =BUF
    sub r0, r1, r0
    pop {{r4, r5, pc}}

; ESLI_BUF: the korg chunk of a new sample, the fields of tools/emu/sampleset.py (measured against the red's export)
ui_esli:
    push {{r4, r5, lr}}
    ldr r4, =ESLI_BUF
    mov r0, #0
    ldr r1, ={KORG_LEN} + 8
ue_zero:
    subs r1, r1, #4
    str r0, [r4, r1]
    bne ue_zero
    ldr r0, =0x67726f6b         ; "korg"
    str r0, [r4]
    ldr r0, ={KORG_LEN}
    str r0, [r4, #4]
    ldr r0, =0x696c7365         ; "esli"
    str r0, [r4, #8]
    ldr r0, ={ESLI_LEN}
    str r0, [r4, #12]
    add r4, r4, #16
    ldr r5, [r10, #{RT_SLOT}]
    strh r5, [r4]
    strh r5, [r4, #78]
    add r0, r11, #{S_NAME}
    add r1, r4, #2
    mov r2, #16
ue_name:
    ldrb r3, [r0], #1
    strb r3, [r1], #1
    subs r2, r2, #1
    bne ue_name
    mov r0, #2                  ; category
    strh r0, [r4, #18]
    mov r0, r5
    mov r1, #100
    bl udiv
    ldr r0, =0x226
    add r0, r0, r1
    strh r0, [r4, #20]
    mov r0, #0x7F
    strb r0, [r4, #25]
    mov r0, #1
    strb r0, [r4, #27]
    strb r0, [r4, #52]          ; one-shot
    strb r0, [r4, #64]
    strb r0, [r4, #67]
    ldr r0, =0x42E6
    strh r0, [r4, #34]
    ldr r0, =0xFFFF
    strh r0, [r4, #36]
    ldr r1, [r10, #{RT_M}]
    sub r0, r1, #2
    str r0, [r4, #44]           ; loop
    str r0, [r4, #48]           ; end
    str r1, [r4, #60]
    ldr r0, =0x04B0
    strh r0, [r4, #68]
    ldr r0, [r10, #{RT_RATE}]
    str r0, [r4, #72]
    pop {{r4, r5, pc}}

; the entry just written, into the DSP and the tables as the load does it (reading it back from the card): a number without a
; sample gets records behind the others, one with a sample its own written over -> r0 = 0 or E_FULL (no room in the tables)
ui_live:
    push {{r4, r5, r6, r7, r8, r9, r10, lr}}
    ldr r0, [r10, #{RT_K}]
    bl ut_of
    cmp r0, #0
    movne r2, #1
    moveq r2, #0
    str r2, [r11, #{S_MODE}]
    ldrne r2, [r0, #{U_IX}]
    strne r2, [r11, #{S_IX}]
    ldrne r2, [r0, #{U_IX} + 4]
    strne r2, [r11, #{S_IX} + 4]
    ldr r4, [r10, #{RT_ENTRY}]
    ldr r10, [r10, #{RT_SLOT}]
    bl reload
    pop {{r4, r5, r6, r7, r8, r9, r10, pc}}
.pool

; load_one at run time: r4 = the entry, r10 = its slot, S_MODE and S_IX set; S_REJECTED and S_MODE as they were before
; -> r0 = 0 or E_FULL. Clobbers r4 to r10.
reload:
    push {{lr}}
    ldr r0, =RT
    ldr r1, [r11, #{S_REJECTED}]
    str r1, [r0, #{RT_REJ}]
    bl load_one
    ldr r10, =RT
    mov r0, #0
    str r0, [r11, #{S_MODE}]
    ldr r1, [r11, #{S_REJECTED}]
    ldr r2, [r10, #{RT_REJ}]
    str r2, [r11, #{S_REJECTED}]
    cmp r1, r2
    movne r0, #{E_FULL}
    pop {{pc}}

; ----------------------------------------------------- SAMPLE EDIT
; r0 = [User] number, r1 = F_START, F_LOOP, F_END (byte offsets of a value), F_TUNE (-63 to 63), F_LEVEL (0, 1: +12 dB),
; F_REVERSE (0, 1), F_ONESHOT (0, 1), r2 = the value -> r0 = E_OK or what stopped it. Points and TUNE take effect at the next note
; and are kept in RAM until us_store; ONE SHOT plays from the next note and stores the record at once; PLAY LEVEL and REVERSE
; store the sample's record and load its values again, in their place.
us_set:
    push {{r4, r5, r6, r7, r8, r9, r10, r11, lr}}
    ldr r11, =STATE
    ldr r10, =RT
    mov r3, #1
    str r3, [r10, #{RT_RUN}]
    mov r5, r1
    bl ut_of
    mov r1, r5
    movs r4, r0
    moveq r0, #{E_K}
    beq ss_out
    cmp r1, #{F_TUNE}
    blo ss_point
    beq ss_tune
    cmp r1, #{F_ONESHOT}
    beq ss_oneshot
    cmp r1, #{F_DECLICK}
    beq ss_declick
    cmp r1, #{F_LEVEL}
    moveq r1, #1
    movne r1, #0
    cmp r2, #0
    movne r2, #1
    add r3, r4, #{U_FLAGS}
    strb r2, [r3, r1]
    bl store_one
    cmp r0, #0
    bne ss_out
    bl make_path
    ldr r0, =FIL
    bl fil_clear
    ldr r0, =FIL
    ldr r1, =PATH
    mov r2, #1                  ; FA_READ
    bl {F_OPEN:#x}
    cmp r0, #0
    movne r0, #{E_FILE}
    bne ss_out
    ldr r0, [r11, #{S_NEXT}]
    str r0, [r10, #{RT_NEXT}]
    ldr r0, [r4, #{U_BASE}]
    str r0, [r11, #{S_NEXT}]
    ldr r0, [r4, #{U_IX}]
    str r0, [r11, #{S_IX}]
    ldr r0, [r4, #{U_IX} + 4]
    str r0, [r11, #{S_IX} + 4]
    mov r0, #1
    str r0, [r11, #{S_MODE}]
    ldrh r10, [r4, #{U_SLOT}]
    ldr r4, [r4, #{U_ENTRY}]
    bl reload
    mov r4, r0
    ldr r0, [r10, #{RT_NEXT}]
    str r0, [r11, #{S_NEXT}]
    ldr r0, =FIL
    bl {F_CLOSE:#x}
    mov r0, r4
    b ss_out
ss_point:
    add r3, r4, #{U_START}
    str r2, [r3, r1, lsl #2]
    bl smpr_put
    mov r0, #0
    b ss_out
ss_tune:
    strb r2, [r4, #{U_FLAGS} + 2]
    bl msrl_put
    bl smpr_put                 ; a one-shot's loop follows the key
    mov r0, #0
    b ss_out
ss_oneshot:                     ; one-shot: the SMPR record loops its last min_loop() bytes (smpr_put), the file keeps the loop point
    cmp r2, #0
    movne r2, #1
    strb r2, [r4, #{U_FLAGS} + 3]
    bl smpr_put
    bl store_one
    b ss_out
ss_declick:                     ; DECLICK: the moved points from the next note, the record stored at once
    cmp r2, #0
    movne r2, #1
    strb r2, [r4, #{U_DECLICK}]
    bl smpr_put
    bl store_one
ss_out:
    pop {{r4, r5, r6, r7, r8, r9, r10, r11, pc}}

; r4 = a UT record: its points kept within the sample and written to its SMPR record (as add_tables does); with DECLICK the
; record gets the moved points, the UT record and the file keep the ones set
smpr_put:
    push {{r5, lr}}
    bl ut_word                  ; the pitch word, for a one-shot's loop
    mov r5, r0
    ldr r2, [r4, #{U_END}]
    ldr r3, [r4, #{U_BYTES}]
    sub r3, r3, #2
    cmp r2, r3
    movhi r2, r3
    bic r2, r2, #1
    ldr r0, [r4, #{U_START}]
    cmp r0, r2
    movhi r0, r2
    bic r0, r0, #1
    ldr r1, [r4, #{U_LOOP}]
    cmp r1, r0
    movlo r1, r0
    cmp r1, r2
    movhi r1, r2
    bic r1, r1, #1
    str r0, [r4, #{U_START}]
    str r1, [r4, #{U_LOOP}]
    str r2, [r4, #{U_END}]
    ldrb r3, [r4, #{U_DECLICK}]
    cmp r3, #0
    blne dc_points
    ldrb r3, [r4, #{U_FLAGS} + 3]
    cmp r3, #0
    movne r1, r2
    sub r1, r1, r0
    sub r2, r2, r0
    ldr r3, [r4, #{U_BASE}]
    add r0, r3, r0
    ldr r3, ={SMPR_FLAGS:#x}
    cmp r2, #{VOICE_MAX:#x}     ; as add_tables
    movhi r2, #{VOICE_MAX:#x}
    cmp r1, r2
    movhi r1, r2
    cmp r1, r2
    orreq r3, r3, #{ONE_SHOT:#x}
    moveq ip, r5
    bleq oneshot_tail
    ldrh r5, [r4, #{U_IX}]
    ldr ip, =SMPR
    add ip, ip, r5, lsl #4
    str r0, [ip]
    str r1, [ip, #4]
    str r2, [ip, #8]
    str r3, [ip, #12]
    pop {{r5, pc}}

; DECLICK. r4 = a UT record, r0, r1, r2 = start, loop, end (byte offsets in the sample, in order) -> the moved ones. START
; between the sample's first frame and END, END between the moved start and the last frame, LOOP START between the two moved
; ones; a loop on the start or the end follows it. Keeps r4 to r11.
dc_points:
    push {{r4, r5, r6, r7, r8, r9, r10, lr}}
    ldr r5, [r4, #{U_BASE}]
    ldr r6, [r4, #{U_BYTES}]
    add r6, r6, r5
    sub r6, r6, #2              ; r6 = the last frame
    add r7, r5, r0              ; r7, r8, r9 = start, loop, end in the DSP
    add r8, r5, r1
    add r9, r5, r2
    mov r0, r7
    mov r1, r5
    mov r2, r9
    bl dc_snap
    mov r10, r0                 ; r10 = the moved start
    mov r0, r9
    mov r1, r10
    mov r2, r6
    bl dc_snap
    mov r6, r0                  ; r6 = the moved end
    cmp r8, r7
    moveq r0, r10
    beq dc_points_loop
    cmp r8, r9
    moveq r0, r6
    beq dc_points_loop
    mov r0, r8
    mov r1, r10
    mov r2, r6
    bl dc_snap
dc_points_loop:
    sub r1, r0, r5
    sub r0, r10, r5
    sub r2, r6, r5
    pop {{r4, r5, r6, r7, r8, r9, r10, pc}}

; r0 = a point (DSP bytes), r1 the lowest and r2 the highest frame it may move to -> r0 the frame it moves to: within 128 frames
; the nearest one where the wave crosses zero (0, or the sign changed from the frame before), ties to the earlier one; without a
; crossing the frame of the smallest |value|, ties to the nearer one. The red's rule (script_sample_edit.s dc_snap), mono.
dc_snap:
    push {{r4, r5, r6, r7, r8, r9, r10, r11, lr}}
    sub sp, sp, #8
    mov r4, r0
    sub r5, r4, #{DC_SPAN:#x}  ; r5 = the window's first frame
    cmp r5, r1
    movlt r5, r1
    add r6, r4, #{DC_SPAN:#x}  ; r6 = its last
    cmp r6, r2
    movgt r6, r2
    cmp r5, r6
    bgt dc_snap_keep
    cmp r5, r1                  ; r7: read from the frame before the window, unless that is outside the sample
    subgt r7, r5, #2
    movle r7, r5
    ldr r8, =DC_BUF + 4
    sub r1, r8, r5
    add r1, r1, r7
    mov r0, r7
    add r2, r6, #2
    sub r2, r2, r7
    mov r2, r2, lsr #1
    bl dc_read
    cmp r7, r5                  ; no frame before: the first frame stands for it, no sign change there
    ldrheq r0, [r8]
    strheq r0, [r8, #-2]
    mov r7, r8                  ; r7 the frame in the buffer, r5 its DSP address
    mvn r9, #0                  ; r9 the distance of the nearest crossing, r8 its frame
    mvn r10, #0                 ; r10 the smallest level, [sp] its frame, [sp, #4] its distance
    str r4, [sp]
    str r9, [sp, #4]
dc_snap_frame:
    ldrsh r0, [r7]
    ldrsh r1, [r7, #-2]
    eor r1, r1, r0              ; negative: the sign changed from the frame before, or the frame is 0
    cmp r0, #0
    mvneq r1, #0
    subs r12, r5, r4
    rsblt r12, r12, #0
    cmp r1, #0
    bge dc_snap_level
    cmp r12, r9
    movlo r9, r12
    movlo r8, r5
dc_snap_level:
    cmp r0, #0
    rsblt r0, r0, #0
    cmp r0, r10
    bhi dc_snap_next
    blo dc_snap_quiet
    ldr r1, [sp, #4]
    cmp r12, r1
    bhs dc_snap_next
dc_snap_quiet:
    mov r10, r0
    str r5, [sp]
    str r12, [sp, #4]
dc_snap_next:
    add r5, r5, #2
    add r7, r7, #2
    cmp r5, r6
    ble dc_snap_frame
    cmn r9, #1
    movne r0, r8
    ldreq r0, [sp]
    add sp, sp, #8
    pop {{r4, r5, r6, r7, r8, r9, r10, r11, pc}}
dc_snap_keep:
    mov r0, r4
    add sp, sp, #8
    pop {{r4, r5, r6, r7, r8, r9, r10, r11, pc}}

; r0 = DSP byte address, r1 = destination, r2 = 16-bit words: at start the firmware's reader on the load's port, at run time
; (RT_RUN 1) the one under the firmware's lock, as dsp_put
dc_read:
    push {{r4, lr}}
    sub sp, sp, #8
    mov r3, #2
    ldr ip, =RT
    ldr ip, [ip, #{RT_RUN}]
    cmp ip, #1
    bne dc_read_start
    bl {HW_DSP_READ:#x}
    b dc_read_out
dc_read_start:
    str r3, [sp]
    mov r3, r2
    mov r2, r1
    mov r1, r0
    ldr r0, =STATE
    ldr r0, [r0, #{S_PORT}]
    bl {DSP_READ:#x}
dc_read_out:
    add sp, sp, #8
    pop {{r4, pc}}

; r4 = a UT record: the pitch word of its rate and TUNE into its MSRL record
msrl_put:
    push {{lr}}
    bl ut_word
    ldrh r1, [r4, #{U_IX} + 2]
    ldr r2, =MSRL
    add r2, r2, r1, lsl #3
    strb r0, [r2, #4]
    mov r0, r0, lsr #8
    strb r0, [r2, #5]
    pop {{pc}}

; r4 = a UT record -> r0 = the pitch word of its rate and TUNE. Uses r1 to r3 and ip
ut_word:
    push {{lr}}
    ldr r0, [r4, #{U_RATE}]
    bl pitch_word
    ldrsb r1, [r4, #{U_FLAGS} + 2]
    add r0, r0, r1, lsl #{TUNE_SHIFT}
    pop {{pc}}

; r0 = [User] number: its points, ONE SHOT, PLAY LEVEL, REVERSE and TUNE into its esli record in the file -> r0 = E_OK or what stopped it
us_store:
    push {{r4, r5, r6, r7, r8, r9, r10, r11, lr}}
    ldr r11, =STATE
    ldr r10, =RT
    bl ut_of
    movs r4, r0
    moveq r0, #{E_K}
    blne store_one
    pop {{r4, r5, r6, r7, r8, r9, r10, r11, pc}}

; -> r0 = the room left in the window (S_NEXT up to REC_END), 0 when that is not known or nothing is left; one take gets at most
; VOICE_MAX of it. A start without a
; sample file has not set where the samples start yet (S_NEXT FF): this does, as a take or an import would. Keeps r4 to r11.
us_free:
    push {{r11, lr}}
    ldr r11, =STATE
    bl ui_ready
    cmp r0, #0
    movne r0, #0
    popne {{r11, pc}}
    ldr r0, [r11, #{S_NEXT}]
    ldr r1, ={REC_END:#x}
    subs r0, r1, r0
    movls r0, #0                ; S_NEXT FF (not known) borrows too
    pop {{r11, pc}}

; r0 = [User] number -> r0 = its name in the oscillator list (16 bytes), "not loaded" for a sample of the file the start left out, 0
; for a free number, r1 = how many samples are loaded, r2 = its UT record or 0. Keeps r4 to r11.
us_info:
    push {{r4, lr}}
    mov r4, r0
    bl ut_of
    mov r2, r0
    ldr r1, =STATE
    ldr r1, [r1, #{S_LOADED}]
    cmp r2, #0
    ldrne r0, =USER_OSC - {OSC_STRIDE}
    addne r0, r0, r4, lsl #5
    popne {{r4, pc}}
    cmp r4, #{TAKE_K}
    ldrlo r3, =MAP
    ldrblo r0, [r3, r4]
    cmp r0, #0
    ldrne r0, =left_out_name
    pop {{r4, pc}}

; r4 = a UT record -> r0 = E_OK, E_FILE (no file, or no esli record where the load found one) or E_CARD
store_one:
    push {{r5, lr}}
    ldr r0, [r11, #{S_STATUS}]  ; a DELETE SAMPLE the start has to finish: the file does not match the list yet
    cmp r0, #{ST_NOTALL}
    moveq r0, #{E_FILE}
    popeq {{r5, pc}}
    bl make_path
    ldr r0, =FIL
    bl fil_clear
    ldr r0, =FIL
    ldr r1, =PATH
    mov r2, #{FA_READ_WRITE}
    bl {F_OPEN:#x}
    cmp r0, #0
    movne r0, #{E_FILE}
    popne {{r5, pc}}
    ldr r0, [r4, #{U_ESLI}]
    sub r0, r0, #16
    ldr r1, =ESLI_BUF
    mov r2, #{ESLI_READ}
    ldr r3, =FIL
    bl src_at_fil
    ldr r5, =ESLI_BUF
    cmp r0, #0
    bne so_bad
    ldr r0, [r5]
    ldr r1, =0x67726f6b         ; "korg"
    cmp r0, r1
    ldreq r0, [r5, #8]
    ldreq r1, =0x696c7365       ; "esli"
    cmpeq r0, r1
    bne so_bad
    add r5, r5, #16
    ldrb r3, [r4, #{U_CH}]      ; a stereo file counts both channels
    sub r3, r3, #1
    ldr r0, [r4, #{U_START}]
    mov r0, r0, lsl r3
    str r0, [r5, #40]
    ldr r0, [r4, #{U_LOOP}]
    mov r0, r0, lsl r3
    str r0, [r5, #44]
    ldr r0, [r4, #{U_END}]
    mov r0, r0, lsl r3
    str r0, [r5, #48]
    ldrb r0, [r5, #54]
    bic r0, r0, #1
    ldrb r1, [r4, #{U_FLAGS}]
    orr r0, r0, r1
    strb r0, [r5, #54]
    ldrb r0, [r4, #{U_FLAGS} + 1]
    strb r0, [r5, #66]
    ldrb r0, [r4, #{U_FLAGS} + 2]
    strb r0, [r5, #77]
    ldrb r0, [r5, #53]          ; DECLICK in bit 0, the other bits as the file had them
    bic r0, r0, #1
    ldrb r1, [r4, #{U_DECLICK}]
    orr r0, r0, r1
    strb r0, [r5, #53]
    ldrb r0, [r5, #52]          ; one-shot: 0 off; on keeps a nonzero byte the file had
    ldrb r1, [r4, #{U_FLAGS} + 3]
    cmp r1, #0
    moveq r0, #0
    cmpne r0, #0
    moveq r0, r1
    strb r0, [r5, #52]
    ldr r0, [r4, #{U_ESLI}]
    sub r0, r0, #16
    ldr r1, =ESLI_BUF
    mov r2, #{ESLI_READ}
    bl write_at
    cmp r0, #0
    movne r0, #{E_CARD}
    b so_close
so_bad:
    mov r0, #{E_FILE}
so_close:
    mov r5, r0
    ldr r0, =FIL
    bl {F_CLOSE:#x}
    mov r0, r5
    pop {{r5, pc}}

; ----------------------------------------------------- RESAMPLING
; The DSP writes the take (blue_resampling_dsp.py): one 16-bit mono value per frame at POS while POS < END. The ARM reads
; and writes the DSP's control line as a whole (the host port moves 16-bit words in multiples of 16) and only ever moves
; POS while END is 0, so the DSP never writes outside [S_NEXT, REC_END).

; -> r0 = E_OK when the take runs from S_NEXT; E_OFF (the start's load left nothing to add to, or the DSP code is not
; there), E_ROOM (no room left in the window), E_FULL (the tables are full) or E_SRC (a take is running)
us_rec_start:
    push {{r10, r11, lr}}
    ldr r11, =STATE
    ldr r10, =RT
    mov r0, #1
    str r0, [r10, #{RT_RUN}]
    ldr r0, [r10, #{RT_REC}]
    cmp r0, #0
    movne r0, #{E_SRC}
    bne rs_out
    bl ui_ready
    cmp r0, #0
    bne rs_out
    bl rs_room
    cmp r0, #0
    bne rs_out
    bl rs_read
    add r1, r10, #{RT_LINE}
    ldr r0, [r1, #{REC_MARK}]
    ldr r2, ={REC_MAGIC:#x}
    cmp r0, r2
    movne r0, #{E_OFF}
    bne rs_out
    ldr r0, [r11, #{S_NEXT}]
    ldr r2, ={REC_END:#x}
    add r3, r0, #{VOICE_MAX:#x}     ; a take stops where a voice stops playing, or at the window's end
    cmp r3, r2
    movlo r2, r3
    add r3, r0, #4              ; two values at least
    cmp r3, r2
    movhi r0, #{E_ROOM}
    bhi rs_out
    str r0, [r10, #{RT_REC}]
    str r0, [r1, #{REC_POS}]    ; POS lies below END in the line: the DSP sees it before END
    str r2, [r1, #{REC_END_AT}]
    bl rs_write
    mov r0, #{E_OK}
rs_out:
    pop {{r10, r11, pc}}

; -> r0 = the bytes the running take has, r1 = 1 when it has stopped at the window's end (or none runs)
us_rec_pos:
    push {{r4, r10, lr}}
    ldr r10, =RT
    ldr r4, [r10, #{RT_REC}]
    cmp r4, #0
    moveq r0, #0
    moveq r1, #1
    popeq {{r4, r10, pc}}
    bl rs_read
    add r3, r10, #{RT_LINE}
    ldr r0, [r3, #{REC_POS}]
    ldr r2, [r3, #{REC_END_AT}]
    cmp r0, r2
    movhs r1, #1
    movlo r1, #0
    sub r0, r0, r4
    pop {{r4, r10, pc}}

; r0 = 0 throws the take away, else it is kept. Stops the take, writes 64 zeros or more behind it and fills the records of TAKE_K
; (48 kHz, from its start to its end, one-shot), named RESAMPLE; the oscillator OSC_LAST + TAKE_K plays it from the next note.
; It stays in the DSP only and no [User] number has it until us_rec_write.
; -> r0 = E_OK, E_SRC (no take, or under two values) or E_FULL, r1 = its bytes
us_rec_stop:
    push {{r4, r5, r6, r7, r8, r9, r10, r11, lr}}
    ldr r11, =STATE
    ldr r10, =RT
    str r0, [r10, #{RT_K}]
    mov r6, #0
    ldr r4, [r10, #{RT_REC}]
    cmp r4, #0
    moveq r0, #{E_SRC}
    beq rp_out
    bl rs_read
    add r1, r10, #{RT_LINE}
    mov r0, #0
    str r0, [r1, #{REC_END_AT}] ; END 0 stops the take; POS goes back as read, a value written since is cut off
    ldr r5, [r1, #{REC_POS}]
    bl rs_write
    mov r0, #0
    str r0, [r10, #{RT_REC}]
    sub r6, r5, r4
    ldr r0, =48000
    str r0, [r10, #{RT_RATE}]
; r4 = where the values start in the DSP, r5 their end, r6 their bytes, RT_K and RT_RATE: us_preview's WAV comes in here
rp_take:
    ; zeros from POS on: its 32 bytes read back and cleared behind it, then 0x60 more; the next sample starts behind them
    bic r7, r5, #0x1F
    mov r0, r7
    ldr r1, =BUF
    mov r2, #16
    mov r3, #2
    bl {HW_DSP_READ:#x}
    ldr r1, =BUF
    and r0, r5, #0x1F
    mov r2, #0
rp_zero:
    strb r2, [r1, r0]
    add r0, r0, #1
    cmp r0, #0x80
    blo rp_zero
    mov r0, r7
    ldr r1, =BUF
    mov r2, #0x40
    bl {HW_DSP_WRITE:#x}
    add r7, r7, #0x80
    cmp r6, #4
    movlo r0, #{E_SRC}
    blo rp_out
    ldr r0, [r10, #{RT_K}]
    cmp r0, #0
    moveq r0, #{E_OK}           ; thrown away: the room stays free
    beq rp_out
    bl rs_room
    cmp r0, #0
    bne rp_out
    str r4, [r10, #{RT_TAKE}]
    str r6, [r10, #{RT_TAKEB}]
    str r6, [r11, #{S_BYTES}]
    mov r0, #0
    str r0, [r11, #{S_START}]
    str r0, [r11, #{S_LOOP}]
    str r0, [r11, #{S_FLAGS}]
    strb r0, [r11, #{S_DECLICK}]
    str r0, [r11, #{S_NAME} + 8]
    str r0, [r11, #{S_NAME} + 12]
    sub r0, r6, #2
    str r0, [r11, #{S_END}]
    mov r0, #1
    str r0, [r11, #{S_ONESHOT}]
    ldr r0, [r10, #{RT_RATE}]
    str r0, [r11, #{S_HEAD} + 24]
    ldr r0, =0x41534552         ; "RESA"
    str r0, [r11, #{S_NAME}]
    ldr r0, =0x454C504D         ; "MPLE"
    str r0, [r11, #{S_NAME} + 4]
    mov r0, #0
    str r0, [r11, #{S_MODE}]
    mov r0, #{TAKE_K}
    str r0, [r11, #{S_K}]
    str r0, [r10, #{RT_TAKEK}]
    str r4, [r11, #{S_NEXT}]    ; add_tables takes the sample's start from S_NEXT
    ldr r0, =COUNT_SMPR         ; the counts before its records: they go back when the take goes
    ldr r1, =COUNT_MSRL
    ldr r2, =COUNT_MSPR
    ldr r3, =COUNT_INST
    ldr r0, [r0]
    ldr r1, [r1]
    ldr r2, [r2]
    ldr r3, [r3]
    strh r0, [r10, #{RT_CNT}]
    strh r1, [r10, #{RT_CNT} + 2]
    strh r2, [r10, #{RT_CNT} + 4]
    strh r3, [r10, #{RT_CNT} + 6]
    bl add_tables
    str r7, [r11, #{S_NEXT}]
    mov r0, #{E_OK}
rp_out:
    mov r1, r6
    pop {{r4, r5, r6, r7, r8, r9, r10, r11, pc}}

; -> r0 = 0 when the tables have room for one more sample, else E_FULL
rs_room:
    ldr r0, =COUNT_INST
    ldr r0, [r0]
    cmp r0, #{LIMIT_INST:#x}
    bhs rr_full
    ldr r0, =COUNT_MSPR
    ldr r0, [r0]
    cmp r0, #{LIMIT_INST:#x}
    bhs rr_full
    ldr r0, =COUNT_MSRL
    ldr r0, [r0]
    cmp r0, #{LIMIT_MSRL:#x}
    bhs rr_full
    ldr r0, =COUNT_SMPR
    ldr r0, [r0]
    cmp r0, #{LIMIT_MSRL:#x}
    movlo r0, #0
    bxlo lr
rr_full:
    mov r0, #{E_FULL}
    bx lr

; the DSP's control line to RT_LINE and back (r10 = RT); clobber r0 to r3 and ip
rs_read:
    push {{lr}}
    ldr r0, ={REC_LINE:#x}
    add r1, r10, #{RT_LINE}
    mov r2, #16
    mov r3, #2
    bl {HW_DSP_READ:#x}
    pop {{pc}}

rs_write:
    push {{lr}}
    ldr r0, ={REC_LINE:#x}
    add r1, r10, #{RT_LINE}
    mov r2, #16
    bl {HW_DSP_WRITE:#x}
    pop {{pc}}

.pool

; r0 = where the kept take goes: a [User] number, or 0 to throw it away. WRITE puts it into the sample file as RESnnnn (nnnn its
; slot) and loads it into the number as an import does, from the same place in the DSP. Throwing away frees the take's room. Both
; give the take's table records back; when WRITE fails the take stays kept.
; -> r0 = E_OK, E_SRC (no take kept), E_K, E_OFF, E_FILE, E_CARD or E_FULL
us_rec_write:
    push {{r4, r5, r6, r7, r8, r9, r10, r11, lr}}
    ldr r11, =STATE
    ldr r10, =RT
    mov r1, #1
    str r1, [r10, #{RT_RUN}]
    str r0, [r10, #{RT_K}]
    ldr r4, [r10, #{RT_TAKEK}]
    cmp r4, #0
    moveq r0, #{E_SRC}
    beq rw_out
    ldr r1, [r10, #{RT_TAKE}]   ; nothing may have been loaded behind the take: its room and its table records are the last
    ldr r2, [r10, #{RT_TAKEB}]
    add r1, r1, r2
    bic r1, r1, #0x1F
    add r1, r1, #0x80
    ldr r2, [r11, #{S_NEXT}]
    cmp r1, r2
    movne r0, #{E_K}
    bne rw_out
    cmp r0, #0
    beq rw_drop
    bl k_room
    cmp r0, #0
    bne rw_out
    ldr r0, =FIL
    bl fil_clear
    bl ui_ready
    cmp r0, #0
    bne rw_close
    ldr r0, [r10, #{RT_TAKEB}]
    str r0, [r10, #{RT_M}]
    ldr r0, =48000
    str r0, [r10, #{RT_RATE}]
    bl ui_open_all
    cmp r0, #0
    bne rw_close
    bl ui_slot
    cmp r0, #0
    bne rw_close
    bl rw_name
    bl rw_body
    cmp r0, #0
    bne rw_close
    mov r0, #0
    bl take_counts
    ldr r5, [r11, #{S_NEXT}]
    ldr r0, [r10, #{RT_TAKE}]   ; the load writes the same values in the same place and the number's records
    str r0, [r11, #{S_NEXT}]
    bl ui_live
    movs r4, r0
    strne r5, [r11, #{S_NEXT}]
    movne r0, #1
    blne take_counts
    movs r0, r4
    bne rw_close
    str r0, [r10, #{RT_TAKEK}]
    mov r0, #{TAKE_K}
    bl osc_empty
    ldr r0, [r10, #{RT_SLOT}]   ; the head last: the slot's offset
    mov r0, r0, lsl #2
    add r0, r0, #16
    ldr r1, =HDR
    add r1, r1, r0
    ldr r2, [r10, #{RT_ENTRY}]
    str r2, [r1]
    mov r2, #4
    bl write_at
    cmp r0, #0
    movne r0, #{E_CARD}
rw_close:
    mov r4, r0
    ldr r0, =FIL
    bl {F_CLOSE:#x}
    mov r0, r4
rw_out:
    pop {{r4, r5, r6, r7, r8, r9, r10, r11, pc}}
rw_drop:
    bl take_counts
    ldr r0, [r10, #{RT_TAKE}]
    str r0, [r11, #{S_NEXT}]
    mov r0, #0
    str r0, [r10, #{RT_TAKEK}]
    mov r0, #{TAKE_K}
    bl osc_empty
    mov r0, #{E_OK}
    b rw_out

; the counts of the firmware's sample tables as before the kept take, r0 = 0, or with its records, r0 = 1. Clobbers r1 and r2.
take_counts:
    ldrh r1, [r10, #{RT_CNT}]
    add r1, r1, r0
    ldr r2, =COUNT_SMPR
    str r1, [r2]
    ldrh r1, [r10, #{RT_CNT} + 2]
    add r1, r1, r0
    ldr r2, =COUNT_MSRL
    str r1, [r2]
    ldrh r1, [r10, #{RT_CNT} + 4]
    add r1, r1, r0
    ldr r2, =COUNT_MSPR
    str r1, [r2]
    ldrh r1, [r10, #{RT_CNT} + 6]
    add r1, r1, r0
    ldr r2, =COUNT_INST
    str r1, [r2]
    bx lr

; S_NAME: "RES" and the sample number of RT_SLOT (slot + 1) in four digits
rw_name:
    push {{r4, r5, lr}}
    add r4, r11, #{S_NAME}
    mov r0, #0
    str r0, [r4, #8]
    str r0, [r4, #12]
    ldr r0, =0x00534552         ; "RES"
    str r0, [r4]
    str r0, [r4, #4]            ; the digits go over the zeros
    ldr r0, [r10, #{RT_SLOT}]
    add r0, r0, #1
    mov r5, #6
rn_digit:
    mov r1, #10
    bl udiv
    add r1, r1, #0x30
    strb r1, [r4, r5]
    sub r5, r5, #1
    cmp r5, #3
    bhs rn_digit
    pop {{r4, r5, pc}}

; the entry at RT_ENTRY from the take in the DSP: RIFF head, the values read back in blocks, the korg chunk -> r0 = 0 or E_CARD
rw_body:
    push {{r4, r5, r8, r9, lr}}
    bl uw_head
    cmp r0, #0
    bne rb_card
    ldr r9, [r10, #{RT_M}]
    ldr r4, [r10, #{RT_TAKE}]
rb_block:
    cmp r9, #0
    beq rb_esli
    mov r8, #{BLOCK:#x}
    cmp r9, r8
    movlo r8, r9
    mov r0, r4                  ; whole 32-byte lines: the take starts on one, BUF has room behind the block
    ldr r1, =BUF
    add r2, r8, #0x1F
    bic r2, r2, #0x1F
    mov r2, r2, lsr #1
    mov r3, #2
    bl {HW_DSP_READ:#x}
    mvn r0, #0
    ldr r1, =BUF
    mov r2, r8
    bl write_at
    cmp r0, #0
    bne rb_card
    add r4, r4, r8
    sub r9, r9, r8
    b rb_block
rb_esli:
    bl ui_esli
    mvn r0, #0
    ldr r1, =ESLI_BUF
    ldr r2, ={KORG_LEN} + 8
    bl write_at
    cmp r0, #0
    popeq {{r4, r5, r8, r9, pc}}
rb_card:
    mov r0, #{E_CARD}
    pop {{r4, r5, r8, r9, pc}}

.pool

; ----------------------------------------------------- IMPORT SAMPLE: the pads play a WAV before the import
; r0 = the path of a WAV -> r0 = E_OK when its values (16-bit mono, as the import makes them) are in the DSP behind the samples
; and the oscillator OSC_LAST + TAKE_K plays them, one-shot, from the next note; kept like a take (RT_TAKEK), us_rec_write 0
; throws it away and gives its room and its table records back. Nothing goes to the card. E_OFF (not ready, a take runs or is
; kept), E_SRC (no such file or not a WAV), E_FMT, E_ROOM (longer than a voice plays, or no room in the window) or E_FULL.
us_preview:
    push {{r4, r5, r6, r7, r8, r9, r10, r11, lr}}
    ldr r11, =STATE
    ldr r10, =RT
    str r0, [r10, #{RT_SRC}]
    mov r0, #1
    str r0, [r10, #{RT_RUN}]
    ldr r0, [r10, #{RT_REC}]
    ldr r1, [r10, #{RT_TAKEK}]
    orrs r0, r0, r1
    movne r0, #{E_OFF}
    bne pp_out
    bl ui_ready
    cmp r0, #0
    bne pp_out
    bl rs_room
    cmp r0, #0
    bne pp_out
    ldr r0, =SRC_FIL
    bl fil_clear
    ldr r0, =SRC_FIL
    ldr r1, [r10, #{RT_SRC}]
    mov r2, #{FA_READ}
    bl {F_OPEN:#x}
    cmp r0, #0
    movne r0, #{E_SRC}
    bne pp_out
    bl ui_parse
    cmp r0, #0
    bne pp_close
    bl ui_voice
    bne pp_close
    ldr r4, [r11, #{S_NEXT}]    ; r4: where the values go
    ldr r6, [r10, #{RT_M}]      ; r6: their bytes
    add r0, r6, #0x9F           ; the values, then up to 0x80 bytes of zeros from their last 32-byte line on
    add r0, r4, r0
    ldr r1, ={PCM_END:#x}
    cmp r0, r1
    movhi r0, #{E_ROOM}
    bhi pp_close
    ldr r0, [r10, #{RT_DATA}]   ; the source at its values (a read of 0 bytes)
    ldr r1, =BUF
    mov r2, #0
    bl src_at
    cmp r0, #0
    movne r0, #{E_SRC}
    bne pp_close
    mov r0, r6, lsr #1          ; whole frames
    ldr r1, [r10, #{RT_FRAME}]
    mul r9, r0, r1              ; r9: the source's bytes left
    mov r5, r4                  ; r5: where the next block goes
pp_block:
    cmp r9, #0
    beq pp_done
    ldr r8, [r10, #{RT_BLOCKB}]
    cmp r9, r8
    movlo r8, r9
    ldr r0, =SRC_FIL
    ldr r1, =BUF
    mov r2, r8
    add r3, r10, #{RT_BR}
    bl {F_READ:#x}
    cmp r0, #0
    bne pp_src
    ldr r0, [r10, #{RT_BR}]
    cmp r0, r8
    bne pp_src
    sub r9, r9, r8
    bl to_mono16
    mov r7, r0                  ; a block fills whole 32-byte lines (ui_parse), the last one gets zeros to its line's end
    ldr r1, =BUF
    add r1, r1, r7
    mov r2, #0
    add r3, r7, #0x1F
    bic r3, r3, #0x1F
pp_pad:
    cmp r7, r3
    strblo r2, [r1], #1
    addlo r7, r7, #1
    blo pp_pad
    mov r0, r5
    ldr r1, =BUF
    mov r2, r3, lsr #1
    bl {HW_DSP_WRITE:#x}
    add r5, r5, r3
    b pp_block
pp_done:
    ldr r0, =SRC_FIL
    bl {F_CLOSE:#x}
    add r5, r4, r6              ; the values' end; the zeros behind it and the records as for a take
    mov r0, #{TAKE_K}
    str r0, [r10, #{RT_K}]
    b rp_take
pp_src:
    mov r0, #{E_SRC}
pp_close:
    mov r4, r0
    ldr r0, =SRC_FIL
    bl {F_CLOSE:#x}
    mov r0, r4
pp_out:
    pop {{r4, r5, r6, r7, r8, r9, r10, r11, pc}}

.pool

; ----------------------------------------------------- DELETE SAMPLE
; The sample is only marked as deleted: its slot's offset in the head becomes 0, one write of 4 bytes, so the list loses it at
; once. Its bytes stay in the file as dead room, as the old entry of a sample an import replaced does, until the app writes the
; file again (it packs the entries, src/sample-file.mjs planChange). The 2.02 FatFs has no f_truncate, so shrinking the file
; here meant writing it whole twice (about 12 s per MB). A swap file e2sSample.del of an older BLECH that did that is still
; finished at start (del_recover).

; r0 = [User] number -> r0 = E_OK when its slot is empty in the head and the number is free: its oscillator is silent, the list goes
; past it, every other number stays as it is; E_K (no such sample), E_OFF (not ready, a take runs),
; E_FILE (no file, or its head does not point where the load found the sample) or E_CARD (the head could not be written)
us_delete:
    push {{r4, r5, r6, r7, r8, r9, r10, r11, lr}}
    ldr r11, =STATE
    ldr r10, =RT
    mov r9, r0
    bl ut_of
    movs r4, r0
    moveq r0, #{E_K}
    beq ud_out
    ldr r0, [r10, #{RT_REC}]
    cmp r0, #0
    movne r0, #{E_OFF}
    bne ud_out
    bl ui_ready
    cmp r0, #0
    bne ud_out
    ldr r0, =FIL
    bl fil_clear
    bl make_path
    ldr r0, =FIL
    ldr r1, =PATH
    mov r2, #{FA_READ_WRITE}
    bl {F_OPEN:#x}
    cmp r0, #0
    movne r0, #{E_FILE}
    bne ud_out
    ldr r0, =FIL
    mov r1, #0
    ldr r2, =HDR
    mov r3, #0x1000
    ldr ip, ={F_READ:#x}
    bl fat_io
    cmp r0, #0
    movne r0, #{E_CARD}
    bne ud_close
    ldr r1, =HDR
    ldr r0, [r1]
    ldr r2, =0x20733265         ; "e2s "
    cmp r0, r2
    ldreq r0, [r1, #4]
    ldreq r2, =0x706d6173       ; "samp"
    cmpeq r0, r2
    movne r0, #{E_FILE}
    bne ud_close
    ldrh r6, [r4, #{U_SLOT}]
    add r6, r6, #4              ; r6: the slot's place in the head, (slot + 4) words
    ldr r5, [r1, r6, lsl #2]    ; r5: the entry's offset
    ldr r0, [r4, #{U_ENTRY}]
    cmp r0, r5
    cmpeq r5, #0
    moveq r0, #{E_FILE}
    beq ud_close
    cmp r0, r5
    movne r0, #{E_FILE}
    bne ud_close
    mov r0, #0
    str r0, [r1, r6, lsl #2]
    mov r0, r6, lsl #2
    add r1, r1, r0
    mov r2, #4
    bl write_at
    cmp r0, #0
    movne r0, #{E_CARD}
    bne ud_close
    ldr r0, =FIL                ; f_close syncs the head to the card
    bl {F_CLOSE:#x}
    cmp r0, #0
    movne r0, #{E_CARD}
    bne ud_out
    ldr r5, =MAP                ; UT stays without gaps: its last record moves into the place of the one that goes (r4)
    ldr r6, [r11, #{S_LOADED}]
    sub r6, r6, #1
    str r6, [r11, #{S_LOADED}]
    ldr r1, =UT
    add r1, r1, r6, lsl #6
    ldrh r2, [r1, #{U_SLOT}]
    sub r2, r2, #{FIRST_USER}
    add r2, r2, #1
    ldrb r0, [r5, r9]
    strb r0, [r5, r2]
    mov r0, #0
    strb r0, [r5, r9]
    mov r2, #64
ud_move:
    subs r2, r2, #4
    ldr r0, [r1, r2]
    str r0, [r4, r2]
    bne ud_move
    mov r0, r9
    bl osc_empty
    bl list_end
    mov r0, #{E_OK}
    b ud_out
ud_close:
    mov r4, r0
    ldr r0, =FIL
    bl {F_CLOSE:#x}
    mov r0, r4
ud_out:
    pop {{r4, r5, r6, r7, r8, r9, r10, r11, pc}}

; r0 = source file, r1 = other file, r2 = bytes from offset 0 of both: copied (del_copy) or compared (del_cmp) -> r0 = 0 when all went
del_cmp:
    mov r3, #1
    b dw_go
del_copy:
    mov r3, #0
dw_go:
    add ip, r10, #{RT_X}
    str r0, [ip]
    str r1, [ip, #8]
    str r3, [ip, #16]
    str r2, [ip, #20]
    mov r0, #0
    str r0, [ip, #4]
    str r0, [ip, #12]
; RT_X: source file and offset, other file and offset, 0 copy or 1 compare, bytes -> r0 = 0 when every block was moved or equal
del_move:
    push {{r4, r5, r6, lr}}
    add r4, r10, #{RT_X}
dm_loop:
    ldr r5, [r4, #20]
    cmp r5, #0
    moveq r0, #0
    popeq {{r4, r5, r6, pc}}
    cmp r5, #{DEL_BLOCK:#x}
    movhi r5, #{DEL_BLOCK:#x}
    ldr r0, [r4]
    ldr r1, [r4, #4]
    ldr r2, =BUF
    mov r3, r5
    ldr ip, ={F_READ:#x}
    bl fat_io
    cmp r0, #0
    bne dm_out
    ldr r6, [r4, #16]
    ldr r0, [r4, #8]
    ldr r1, [r4, #12]
    cmp r6, #0
    ldreq r2, =BUF
    ldreq ip, ={F_WRITE:#x}
    ldrne r2, =BUF + {DEL_BLOCK:#x}
    ldrne ip, ={F_READ:#x}
    mov r3, r5
    bl fat_io
    cmp r0, #0
    bne dm_out
    cmp r6, #0
    beq dm_next
    ldr r0, =BUF
    add r1, r0, #{DEL_BLOCK:#x}
    mov r2, r5
dm_cmp:
    subs r2, r2, #1
    bmi dm_next
    ldrb r3, [r0, r2]
    ldrb ip, [r1, r2]
    cmp r3, ip
    beq dm_cmp
    mov r0, #1
    b dm_out
dm_next:
    ldr r0, [r4, #4]
    add r0, r0, r5
    str r0, [r4, #4]
    ldr r0, [r4, #12]
    add r0, r0, r5
    str r0, [r4, #12]
    ldr r0, [r4, #20]
    sub r0, r0, r5
    str r0, [r4, #20]
    b dm_loop
dm_out:
    pop {{r4, r5, r6, pc}}

; r0 = file object, r1 = offset, r2 = buffer, r3 = bytes, ip = F_READ or F_WRITE -> r0 = 0 when all were moved
fat_io:
    push {{r4, r5, r6, r7, r8, lr}}
    mov r4, r0
    mov r5, r2
    mov r6, r3
    mov r7, ip
    bl {F_LSEEK:#x}
    cmp r0, #0
    bne fi_fail
    mov r0, r4
    mov r1, r5
    mov r2, r6
    add r3, r10, #{RT_BR}
    blx r7
    cmp r0, #0
    bne fi_fail
    ldr r0, [r10, #{RT_BR}]
    subs r0, r0, r6
    pop {{r4, r5, r6, r7, r8, pc}}
fi_fail:
    mov r0, #1
    pop {{r4, r5, r6, r7, r8, pc}}

; PATH -> ESLI_BUF: the swap file, the same path ending in "del" instead of "all". Keeps r3 to r11.
del_path:
    ldr r0, =PATH
    ldr r1, =ESLI_BUF
dp_copy:
    ldrb r2, [r0], #1
    strb r2, [r1], #1
    cmp r2, #0
    bne dp_copy
    mov r2, #0x64               ; "d"
    strb r2, [r1, #-4]
    mov r2, #0x65               ; "e"
    strb r2, [r1, #-3]
    mov r2, #0x6C               ; "l"
    strb r2, [r1, #-2]
    bx lr

; the swap file made anew, empty (its name stays on the card: no f_unlink). Keeps r4 to r11.
del_empty:
    push {{r4, lr}}
    ldr r0, =SRC_FIL
    bl fil_clear
    ldr r0, =SRC_FIL
    ldr r1, =ESLI_BUF
    mov r2, #{FA_CREATE_WRITE}
    bl {F_OPEN:#x}
    ldr r0, =SRC_FIL
    bl {F_CLOSE:#x}
    pop {{r4, pc}}

; the complete swap file (ESLI_BUF) over PATH: PATH made anew, copied, closed, read back, then the swap file emptied -> r0 = 0,
; or 1 when something failed (the swap file stays complete). Needs r10 = RT. Keeps r4 to r11.
del_finish:
    push {{r4, r5, r6, lr}}
    ldr r0, =SRC_FIL
    bl fil_clear
    ldr r0, =FIL
    bl fil_clear
    ldr r0, =SRC_FIL
    ldr r1, =ESLI_BUF
    mov r2, #{FA_READ}
    bl {F_OPEN:#x}
    cmp r0, #0
    bne df_close
    ldr r4, =SRC_FIL
    ldr r4, [r4, #{FIL_SIZE}]
    ldr r0, =FIL
    ldr r1, =PATH
    mov r2, #{FA_CREATE_RW}
    bl {F_OPEN:#x}
    cmp r0, #0
    bne df_close
    ldr r0, =SRC_FIL
    ldr r1, =FIL
    mov r2, r4
    bl del_copy
    cmp r0, #0
    bne df_close
    ldr r0, =FIL
    bl {F_CLOSE:#x}
    mov r5, r0
    ldr r0, =FIL
    bl fil_clear
    ldr r0, =FIL
    ldr r1, =PATH
    mov r2, #{FA_READ}
    bl {F_OPEN:#x}
    orrs r0, r0, r5
    bne df_close
    ldr r0, =FIL
    ldr r0, [r0, #{FIL_SIZE}]
    cmp r0, r4
    bne df_close
    ldr r0, =SRC_FIL
    ldr r1, =FIL
    mov r2, r4
    bl del_cmp
    mov r6, r0
    ldr r0, =FIL
    bl {F_CLOSE:#x}
    ldr r0, =SRC_FIL
    bl {F_CLOSE:#x}
    movs r0, r6
    movne r0, #1
    popne {{r4, r5, r6, pc}}
    bl del_empty
    mov r0, #0
    pop {{r4, r5, r6, pc}}
df_close:
    ldr r0, =FIL
    bl {F_CLOSE:#x}
    ldr r0, =SRC_FIL
    bl {F_CLOSE:#x}
    mov r0, #1
    pop {{r4, r5, r6, pc}}

; at start, behind make_path: a swap file of DELETE SAMPLE with its head mark (its first 8 bytes those of a head) is complete,
; its copy over the sample file is finished before the load reads it. Keeps every register but r0 to r3 and ip.
del_recover:
    push {{r4, r5, r6, r7, r8, r9, r10, r11, lr}}
    ldr r10, =RT
    bl del_path
    ldr r0, =SRC_FIL
    bl fil_clear
    ldr r0, =SRC_FIL
    ldr r1, =ESLI_BUF
    mov r2, #{FA_READ}
    bl {F_OPEN:#x}
    cmp r0, #0
    bne dr_out
    ldr r0, =SRC_FIL
    ldr r1, [r0, #{FIL_SIZE}]
    cmp r1, #0x1000
    blo dr_close
    mov r1, #0
    ldr r2, =BUF
    mov r3, #16
    ldr ip, ={F_READ:#x}
    bl fat_io
    cmp r0, #0
    bne dr_close
    ldr r1, =BUF
    ldr r0, [r1]
    ldr r2, =0x20733265         ; "e2s "
    cmp r0, r2
    ldreq r0, [r1, #4]
    ldreq r2, =0x706d6173       ; "samp"
    cmpeq r0, r2
    bne dr_close
    ldr r0, =SRC_FIL
    bl {F_CLOSE:#x}
    bl del_finish
    b dr_out
dr_close:
    ldr r0, =SRC_FIL
    bl {F_CLOSE:#x}
dr_out:
    pop {{r4, r5, r6, r7, r8, r9, r10, r11, pc}}

.pool
.align 2
head_magic:
.ascii "e2s sample all"
.byte 0x1A, 0
left_out_name:
.asciz "not loaded"
"""

EQUS = ["STATE", "ERR", "ERR_TITLE", "ERR_TEXT", "PATH", "FIL", "HDR", "BUF", "PANEL", "OSC_TABLE", "MSVS", "MSPR", "MSRL", "SMPR",
        "COUNT_INST", "COUNT_MSPR", "COUNT_MSRL", "COUNT_SMPR", "UT", "RT", "SRC_FIL", "ESLI_BUF", "DC_BUF", "MAP", "USER_OSC",
        "EMPTY_REC"]


def min_loop(word):
    """The shortest loop, in bytes, for a sample with pitch word `word` (1/256 semitone): Korg's own minimum loop length of the
    red Sampler 2.02 (table at 0xC00E9234, first halfword of 6 bytes per key, picked by word >> 8 at 0xC0099738), the step of a
    voice at key 128 in whole frames. A one-shot loops this many bytes at its end (oneshot_tail)."""
    key = min(max(word >> 8, 0), 127)
    return 2 * math.ceil(2 ** ((128 - key) / 12))


def source():
    names = {k: v for k, v in globals().items() if k.isupper() and isinstance(v, int)}
    head = "".join(f".equ {name}, {globals()[name]:#x}\n" for name in EQUS) + f".equ STATE_LAST, {STATE + S_LAST:#x}\n"
    os_min = "\n".join("    .byte " + ", ".join(f"{min_loop(k << 8) & 0xFF}, {min_loop(k << 8) >> 8}" for k in range(row, row + 8))
                        for row in range(0, 128, 8))
    return head + SOURCE.format(**names, OS_MIN=os_min)


def build_code():
    """The load at CODE_AT; the run time code (IMPORT SAMPLE, SAMPLE EDIT) at CODE2 is `build_code2`."""
    code = arm.assemble(source())
    (at, data), _ = code.sections
    return at, data, code.symbols


def build_code2():
    code = arm.assemble(source())
    _, (at, data) = code.sections
    return at, data


def file_offset(addr):
    return addr - RAM + HEADER


def branch(at, target, link=False):
    return struct.pack("<I", (0xEB000000 if link else 0xEA000000) | (((target - (at + 8)) >> 2) & 0xFFFFFF))


def hex_addr(addr):
    return f"{addr:#010X}".replace("0X", "0x")


def build_patch(vsb):
    """The patch as a dict; `vsb` is the user's file, read for the hashes of the replaced bytes."""
    at, code, symbols = build_code()
    if at != CODE_AT or at + len(code) > CODE_END:
        raise SystemExit(f"code is {len(code):#x} bytes, room for {CODE_END - CODE_AT:#x}")
    at2, code2 = build_code2()
    if at2 != CODE2 or at2 + len(code2) > CODE2_END:
        raise SystemExit(f"run time code is {len(code2):#x} bytes, room for {CODE2_END - CODE2:#x}")

    def was(addr, n):
        return vsb[file_offset(addr):file_offset(addr) + n]

    def word(addr):
        return struct.unpack("<I", was(addr, 4))[0]

    def need(addr, value, what):
        if word(addr) != value:
            raise SystemExit(f"{addr:#x}: {what} is not where the patch expects it in this VSB (Korg's synth 2.02 only)")

    for a in TABLE_LITERALS:
        need(a, OSC_TABLE_OLD, "a literal of the oscillator table")
    for a in BOUND_SITES:
        if word(a) & 0x0FF0FFFF != 0x03500F66:
            raise SystemExit(f"{a:#x}: no `cmp rX, #0x198` in this VSB")
    need(NEXT_GROUP, 0xE3500F66, "cmp r0, #0x198")
    need(PREV_GROUP, 0xE3A01F66, "mov r1, #0x198")
    need(GROUP_START, 0xE59F302C, "ldr r3, [pc, #0x2c]")
    need(STEP, 0x42844F66, "addmi r4, r4, #0x198")
    need(PAGE_NUMBER, 0xE2811001, "add r1, r1, #1")
    need(STEP_DONE, 0xE59F3058, "the step's end")
    for a in AB_LITERALS:
        need(a, AB_OLD, "a literal of the per-part array")
    for a in AB_STRIDE_LITERALS:
        need(a, OSC_COUNT * 3, "the per-part stride")
    need(GROUP_LITERAL, GROUP_NAMES_OLD, "the literal of the group names")
    need(GROUP_CMP, 0xE353000D, "cmp r3, #0xd")
    need(HOOK, 0xE1A00006, "mov r0, r6")
    for addr, n in ((CODE_AT, CODE_END - CODE_AT), (GROUP_NAMES, 0x100), (OSC_TABLE, (MAX_INDEX + 1) * OSC_STRIDE), (MAP, MAP_LEN),
                    (AB_ARRAY, 16 * AB_STRIDE), (STATE, BUF + BUF_LEN - STATE), (CODE2, RUN_END - CODE2)):
        if was(addr, n) != b"\xff" * n:
            raise SystemExit(f"{addr:#x} is not free in this VSB")

    def raw(addr, data, note):
        return {"file": file_offset(addr), "bytes": data.hex(), "expect": sha(was(addr, len(data))), "note": note}

    def copy(addr, source_addr, n, note):
        return {"file": file_offset(addr), "copy": {"file": file_offset(source_addr), "length": n, "expect": sha(was(source_addr, n))},
                "expect": sha(was(addr, n)), "note": note}

    changes = [raw(CODE_AT, code, "the load of the sample file, the list's end for the three places that walk the list, the path and the group name"),
               raw(CODE2, code2, "IMPORT SAMPLE and SAMPLE EDIT at run time, called by the BLECH menu; REVERSE, PLAY LEVEL and the record of each [User] sample for the load")]
    changes.append(copy(OSC_TABLE, OSC_TABLE_OLD, OSC_COUNT * OSC_STRIDE, "the oscillator table, copied from the VSB to where it has room for the [User] records"))
    changes.append(raw(USER_OSC, EMPTY_RECORD * (MAX_INDEX + 1 - OSC_COUNT), "the [User] records, empty and silent until a sample fills them"))
    changes.append(raw(MAP, bytes(MAP_LEN), "which [User] numbers have a sample: none before the load"))
    changes.append(copy(GROUP_NAMES, GROUP_NAMES_OLD, 14 * 4, "the 14 group names, copied from the VSB"))
    changes.append(raw(GROUP_NAMES + 14 * 4, struct.pack("<I", symbols["user_group"]), "the 15th group name, [User]"))
    for a in TABLE_LITERALS:
        changes.append(raw(a, struct.pack("<I", OSC_TABLE), "a literal of the oscillator table points to the copy"))
    changes.append(raw(GROUP_LITERAL, struct.pack("<I", GROUP_NAMES), "the group names' literal points to the copy"))
    changes.append(raw(GROUP_CMP, struct.pack("<I", 0xE353000E), "the name lookup accepts group 14"))
    for a in BOUND_SITES:
        changes.append(raw(a, struct.pack("<I", (word(a) & ~0xFFF) | 0xFE4), "the index is refused above 0x390 instead of 0x198"))
    for a in AB_LITERALS:
        changes.append(raw(a, struct.pack("<I", AB_ARRAY), "the per-part A/B array moves to room for the [User] records"))
    for a in AB_STRIDE_LITERALS:
        changes.append(raw(a, struct.pack("<I", AB_STRIDE), "its stride per part, 3 bytes per record"))
    changes.append(raw(NEXT_GROUP, branch(NEXT_GROUP, symbols["next_group_cmp"], True), "the scan to the next group ends at the list's end"))
    changes.append(raw(PREV_GROUP, branch(PREV_GROUP, symbols["prev_group_last"], True), "the scan to the previous group wraps to the list's end"))
    changes.append(raw(GROUP_START, branch(GROUP_START, symbols["group_start"]), "the way back to the start of [User] ends at its first sample"))
    changes.append(raw(STEP, branch(STEP, symbols["step_wrap"], True) + branch(STEP + 4, STEP_DONE),
                       "the knob's steps count the numbers with a sample and wrap at the list's end"))
    changes.append(raw(PAGE_NUMBER, branch(PAGE_NUMBER, symbols["page_number"], True), "the OSC TYPE page shows the slot 501 to 999 of a [User] sample"))
    changes.append(raw(HOOK, branch(HOOK, symbols["load"], True), "the end of the PCM load calls the load of the sample file"))
    for site, stub, note in ((WINDOW_TITLE, "window_title", "the title object of the error window: our code gets \"Sample <n>\""),
                             (WINDOW_TEXT, "window_text", "the line of the error window: our code gets the reason")):
        need(site, struct.unpack("<I", branch(site, ALLOC, True))[0], "the call that makes a text object of the error window")
        changes.append(raw(site, branch(site, symbols[stub], True), note))
    need(UI_BUILT, struct.unpack("<I", branch(UI_BUILT, UI_NEXT, True))[0], "the user interface task's call behind its screens")
    changes.append(raw(UI_BUILT, branch(UI_BUILT, symbols["ui_built"], True), "the user interface task opens the error window that waits for its screens"))

    return {
        "format": "gelumpe-patch", "version": 1, "id": "user-samples", "builds": ["synth"],
        "name": "Eigene Samples: e2sSample.all von der Karte als Oszillatoren der Gruppe [User]",
        "changes": changes,
        "hooks": [
            {"site": hex_addr(HOOK), "kind": "instruction", "chain": "pcm-loaded", "position": "replace", "swallow": False,
             "note": "the load of the sample file runs at the end of the PCM load and returns the firmware's result"},
            {"site": hex_addr(NEXT_GROUP), "kind": "instruction", "chain": "osc-next-group", "position": "replace", "swallow": True,
             "note": "the list ends at the last sample"},
            {"site": hex_addr(PREV_GROUP), "kind": "instruction", "chain": "osc-prev-group", "position": "replace", "swallow": True,
             "note": "the list ends at the last sample"},
            {"site": hex_addr(GROUP_START), "kind": "instruction", "chain": "osc-group-start", "position": "replace", "swallow": False,
             "note": "the group [User] starts at its first sample"},
            *({"site": hex_addr(site), "kind": "instruction", "chain": "user-sample-errors", "position": "before", "swallow": False,
               "note": "the error window of a skipped sample gets our two lines"} for site in (WINDOW_TITLE, WINDOW_TEXT)),
            {"site": hex_addr(UI_BUILT), "kind": "call", "chain": "ui-task-start", "position": "before", "swallow": False,
             "note": "the error window of a skipped sample opens when the screens are built after the load"},
            {"site": hex_addr(STEP), "kind": "instruction", "chain": "osc-step", "position": "replace", "swallow": True,
             "note": "the knob goes past empty [User] numbers and wraps at the last sample"},
            {"site": hex_addr(PAGE_NUMBER), "kind": "instruction", "chain": "osc-page-number", "position": "replace", "swallow": True,
             "note": "the page shows the slot of a [User] sample"},
        ],
        "startPhase": [
            {"file": file_offset(HOOK), "length": 4, "why": "the end of the PCM load at start now calls the loader"},
            {"file": file_offset(UI_BUILT), "length": 4, "why": "the user interface task opens the window of a skipped sample once its screens are built"},
            {"file": file_offset(CODE_AT), "length": len(code), "why": "the loader runs at start: it reads e2sSample.all, writes the DSP and the wave tables, reads the held keys"},
            {"file": file_offset(CODE2), "length": len(code2), "why": "the loader calls the run time code's helpers at start: table index, REVERSE, PLAY LEVEL, the DSP writer, the record per sample"},
            {"file": file_offset(OSC_TABLE), "length": (MAX_INDEX + 1) * OSC_STRIDE,
             "why": "the moved oscillator table: the loader fills the [User] records, the first pattern's oscillators are read from it"},
            *({"file": file_offset(a), "length": 4, "why": "the oscillator table moved: the first pattern's oscillators are read through this literal"}
              for a in TABLE_LITERALS),
            *({"file": file_offset(a), "length": 4, "why": "the oscillator check takes the [User] records; it runs when the first pattern loads"}
              for a in BOUND_SITES),
            *({"file": file_offset(a), "length": 4, "why": "the per-part array moved; the first pattern's oscillators are set through this literal"}
              for a in AB_LITERALS + AB_STRIDE_LITERALS),
        ],
        "ram": [
            {"at": hex_addr(AB_ARRAY), "length": 16 * AB_STRIDE, "what": "the per-part array of A, B and a flag per oscillator, moved from 0xC056CF96 with room for the [User] records",
             "source": "tools/patch/user_samples.py:AB_ARRAY"},
            {"at": hex_addr(STATE), "length": 0x100, "what": "run time state: samples loaded and left out, the next DSP address, the list's end, the result, the WAV head and esli record of the sample being loaded",
             "source": "tools/patch/user_samples.py:STATE"},
            {"at": hex_addr(ERR), "length": 0x80, "what": "the first sample left out at start, its reason, and the two lines of the error window", "source": "tools/patch/user_samples.py:ERR"},
            {"at": hex_addr(PATH), "length": 0x100, "what": "the path of the sample file", "source": "tools/patch/user_samples.py:PATH"},
            {"at": hex_addr(FIL), "length": 0x400, "what": "the FatFs file object", "source": "tools/patch/user_samples.py:FIL"},
            {"at": hex_addr(HDR), "length": 0x1000, "what": "the head of the sample file, an offset per slot", "source": "tools/patch/user_samples.py:HDR"},
            {"at": hex_addr(BUF), "length": BUF_LEN, "what": "a block of PCM on its way to the DSP and the zeros behind the last one", "source": "tools/patch/user_samples.py:BUF"},
            {"at": hex_addr(UT), "length": USER_MAX * 64, "what": "per [User] sample: slot, table records, file places, DSP start, points, rate, REVERSE, PLAY LEVEL, TUNE", "source": "tools/patch/user_samples.py:UT"},
            {"at": hex_addr(RT), "length": 0x100, "what": "run time state of IMPORT SAMPLE and SAMPLE EDIT", "source": "tools/patch/user_samples.py:RT"},
            {"at": hex_addr(SRC_FIL), "length": 0x400, "what": "the FatFs file object of the WAV being imported", "source": "tools/patch/user_samples.py:SRC_FIL"},
            {"at": hex_addr(ESLI_BUF), "length": WAV_DIR - ESLI_BUF, "what": "the korg chunk being written, or the head of an esli record being changed", "source": "tools/patch/user_samples.py:ESLI_BUF"},
            {"at": hex_addr(WAV_DIR), "length": DC_BUF - WAV_DIR, "what": "IMPORT SAMPLE's browser: the folder it shows and the path of the file chosen", "source": "tools/patch/user_samples.py:WAV_DIR"},
            {"at": hex_addr(DC_BUF), "length": RUN_END - DC_BUF, "what": "DECLICK: the window around a point, read from the DSP", "source": "tools/patch/user_samples.py:DC_BUF"},
        ],
    }


def main():
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--vsb", required=True, type=Path)
    p.add_argument("--out", type=Path)
    p.add_argument("--listing", action="store_true")
    a = p.parse_args()
    raw = a.vsb.read_bytes()
    if len(raw) != 0x200100:
        raise SystemExit("a VSB has 0x200100 bytes")
    patch = build_patch(raw)
    if a.listing:
        at, code, symbols = build_code()
        print(f"section {at:#x} + {len(code):#x} bytes")
        for name, addr in sorted(symbols.items(), key=lambda kv: kv[1]):
            print(f"  {addr:#010x} {name}")
    text = json.dumps(patch, indent=1) + "\n"
    if a.out:
        a.out.write_text(text)
    elif not a.listing:
        sys.stdout.write(text)


if __name__ == "__main__":
    main()
