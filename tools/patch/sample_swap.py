# SPDX-License-Identifier: GPL-2.0-or-later
"""Builds BLECH's sample swap (docs/ideen/25-mehr-sample-speicher.md) for the red Sampler 2.02, Korg's build and Hacktribe.

An e2sSample.all larger than the DSP's user bank (25 MiB) no longer stops the load at "Memory Full". At start the loader
reads the file's header and only the samples the current pattern uses, for every file size. While the device runs, the patch keeps the DSP
holding what the playing pattern needs plus the pattern that comes next (the chosen one, else the chain target), and loads
the rest from the card when a pattern needs it. A pattern switch waits for missing samples while they can fit alongside
the current pattern. If they cannot fit, the switch comes at the normal sequence end and the missing samples load after it;
their parts stay silent until then. The main screen's lower line shows the count, e.g. "NEXT:002 1/3", and a small counter in the
top left corner ("1/3", the firmware's font 0 next to the tempo) shows it for the waiting pattern or, with none waiting, for the one
that plays, until everything is loaded. It is drawn only on the main screen without a window, never in a menu.

While a pattern plays, the samples of the neighbouring patterns and of the chain target are read ahead into free ARM RAM,
so a later switch copies RAM to DSP instead of reading the card. Menus keep the cache and the loading; the sample screens
(SAMPLE EDIT, import, the BLECH menu opened from them), windows (sampling, every question) and the screen that took the
firmware's work buffer drop it, and the next PLAY on a free screen starts filling it again. A sample the swap cannot load
(missing from the file, failed) does not hold a switch: its part stays silent, as without the swap. A sum over each cached sample is checked before
the sample is entered into its slot, so a cache written by someone else is never used.

    python3 tools/patch/sample_swap.py --vsb SYSTEM.VSB [--out data/patches/sample-swap.json]

The swap is on unless EXIT is held at power-on, also for a file that would fit into the user bank: the start loads the
current pattern's samples, the rest comes when a pattern, a part or the OSC knob needs it. WRITE on SAMPLE EDIT's added pages
(CATEGORY, ONE SHOT, REVERSE, DECLICK) and the confirmed TURN MONO write the sample into e2sSample.all, PCM included; EXIT
without WRITE saves nothing. Korg's WRITE, recording, resampling, import and delete write it at once. A save the card refuses
is tried again. Native DSP transaction
guards initialize at library entry unless cold-start EXIT selects the native path. Resource acquisition yields with a one-second deadline. Native sample transfers and transactions in the swap's own
task-bound step have protocol deadlines; unrelated native commands retain their original protocol waits.
A DSP row the user changed since the start (sampling, resampling, a sample edit) is never evicted: the loader's and the
swap's rows keep a signature (SIG), and only a row that still matches it may leave the DSP. EXPORT ALL SAMPLE copies an .all
loaded with IMPORT SAMPLE over e2sSample.all (export_list). With e2sSample.all itself as the library, or the swap failed, it is
refused ("Warning / Samples Auto-Saved"): the changes are in the file already, and the DSP may hold only part of it.
The blue Synth is refused: its RAM places are not mapped.

Hooks (the same addresses in both builds, checked byte for byte):
  0xC0038D50  the boot existence check: keep the library path before the loader can skip an absent file
  0xC0038DE0  the native WAV command: a user slot goes into the library, then Korg's import loads it into the DSP;
              a factory slot (below 500) goes to Korg's import alone
  0xC00364F4  after the library loader's prologue: a latched DSP fault refuses the load before clearing sample metadata
  0xC0036510  the loader's f_open: the swap goes on unless EXIT is held, the path is kept
  0xC00366D8  the loader's loop, before the seek of a slot: samples the current pattern does not use are skipped
  0xC003621C  the sample parser after the format checks: for the swap's own reads it returns with the slot's descriptor;
              a slot of the file keeps its DECLICK and REVERSE byte
  0xC00369F0  the work buffer giver: drops the cache
  0xC00836F4  the UI task's frame (25 Hz): drops the cache off the main screen or under a window on it (the sampling
              mode is one), starts a fill session at PLAY, posts a step
  0xC002D684  the command task's dispatch: the posted step runs there, where the firmware does all its card work;
              it works for 15 ms while the sequencer runs and for a frame (40 ms) while it is stopped
  0xC005F1D4  the sequence end's switch: a pattern whose samples are not ready is not switched to
  0xC0079A74  the chain's switch: the same for the chain target, with the repeat counter kept at its last round
  0xC0039FB0  EXPORT ALL SAMPLE's f_open: copies an imported list, else refused while the swap is on or failed
  0xC0039FBC  EXPORT ALL SAMPLE's FatFs code mapper: the refusal shows "Warning / Samples Auto-Saved"
  PICK_SITES  SAMPLE EDIT's sample choice: a slot the file holds counts as holding a sample, loaded or not, and the
              swap loads the one SAMPLE EDIT shows
Boot recovery precedes the collection's open. The slot writer appends verified records and commits their index through a
recovery journal. Native WAV import into a user slot requires a stopped transport and an empty slot. Nothing is written to flash.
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
import build_mode  # noqa: E402
import build_orders  # noqa: E402
import ramdecl  # noqa: E402
import sample_swap_io  # noqa: E402
import sample_store  # noqa: E402
import sample_snapshot  # noqa: E402
import native_sample_persistence  # noqa: E402
import sample_import  # noqa: E402
import native_sample_import  # noqa: E402
import sample_names  # noqa: E402
import sample_owner  # noqa: E402
import sample_protection  # noqa: E402
import sample_pcm  # noqa: E402
import native_dsp_scope  # noqa: E402
import native_dsp_acquire  # noqa: E402
import capture_fault  # noqa: E402
import sample_export_fault  # noqa: E402
import sample_free  # noqa: E402
import sample_errors  # noqa: E402
sys.path.append(str(Path(__file__).parent.parent / 'emu'))
import firmware  # noqa: E402

HEADER = 0x100
RAM = 0xC0000000

# Code and state in FF runs of both builds that no patch of the BLECH set uses (data/patch-ram.mjs).
CODE1, CODE1_END = 0xC019E000, 0xC019F000
CODE2, CODE2_END = 0xC018A4E0, 0xC018AF00
CODE3, CODE3_END = 0xC0187800, 0xC0188000
TRANSPORT, TRANSPORT_END = 0xC01897D0, 0xC0189F00
NO_SAVE_CODE = 0xC0189D00
STORE_CODE, STORE_CODE_END = 0xC019A400, 0xC019C400
PROTECTION_CODE, PROTECTION_CODE_END = 0xC019C400, 0xC019E000
PERSISTENCE_CODE, PERSISTENCE_CODE_END = 0xC0186800, 0xC0187800
SEEK_CODE, SEEK_CODE_END = 0xC01F6000, 0xC01F7000  # the end of the 128 KiB kept for code (docs/patcher.md), the slot seek anchors
STATE, STATE_END = 0xC0188800, 0xC0188A00
FILE_OWNER, BOOT_LEASE = STATE + 0x1E4, STATE + 0x1F4
IMPORT_LOCK = BOOT_LEASE + 4
PREVIEW = IMPORT_LOCK + 4      # the IMPORT SAMPLE preview (tools/patch/script_preview.s): 1 cut the WAV to 5 s, then 0x80000000 | its
                                # DSP bytes; 2 while ss_preview_place may evict; 0 or FF otherwise. Bit 30: the cursor moved
                                # off, sample_pcm.py stops the parser at its next chunk
# RAM above the interrupt stack, never touched by the firmware in any measured phase (docs/messungen/2026-10-22-ram-frei.md).
HIGH, HIGH_END = 0xC274F000, 0xC4000000
STAGE = HIGH                    # 96 KiB of file bytes for one chunk, then 16-bit PCM
FIL = 0xC2767100                # the swap's own FatFs file object
DESC = 0xC2767400               # a slot's descriptor as the parser built it
DESC2 = 0xC2767900              # the copy the firmware's slot entry may change
AUX = 0xC2767E00                # screen words of the swap (LIVE_AUX, LIVE_SCREEN, LIVE_LINE), behind DESC2's 1172 bytes
HDR = 0xC2768000                # the file's 4096-byte header: 16 bytes of name, then the slot offsets
DIR = 0xC2769000                # per slot 16 bytes: cache entry, PCM bytes, sum, generation
PROTECTION = DIR + 16000        # bitmap and scan cursor after the cache's 1000 records
PROTECTION_REV = PROTECTION + sample_protection.REV
LIST = 0xC276D000               # active DSP extents while a place is searched
EVICT = LIST + 8 * 999          # per DSP row one bit while no_room's check runs: a sample the swap may move out
SIG = HIGH_END - 0x1000         # per slot one word: the signature of the row as the file loaded it, 0 for none
ANCHOR = SIG - 0x2000           # per slot the offset a seek went to and the file's cluster there, 0 0 for none
ANCHOR_TAG = ANCHOR + 8000      # the file the table is for: first cluster, the mount's last cluster given out, mount number
PLUGIN_POOL, PLUGIN_POOL_END = 0xC276F000, 0xC278F000   # the plugin runtime's pool (script_hooks.py:POOL), not the swap's
assert EVICT + 128 <= PLUGIN_POOL
USB_RING_END = PLUGIN_POOL_END + 0x8000   # USB AUDIO's frames behind the pool (script_hooks.py:UL_RING), not the swap's
ARENA_U, ARENA_U_END = USB_RING_END, ANCHOR
PERSIST_CONTEXT = ARENA_U
PERSIST_RAW = PERSIST_CONTEXT + sample_snapshot.SIZE
# The firmware's work buffer (giver 0xC00369F0): borrowed only while the cache is valid.
ARENA_L, ARENA_L_END = 0xC1010000, 0xC273AA40

DSP_GUARD = 32
CAP_DEFAULT = 0x1900000 - DSP_GUARD
CHUNK = 0x10000                 # DSP bytes per chunk, the transport's largest call
CHUNK_PLAY = 0x4000             # DSP bytes per chunk while the sequencer plays: a unit then holds the command task ~5 ms
CMD_QUEUE = 0xC034057C          # the command post's object; its +8 is the ring (0xC002D5D8, 0xC002D4C8)
BUDGET = 150_000_000 // 1000 * 15  # timer 3 ticks (150 MHz) one command task step may work for: 15 ms
BUDGET_STOPPED = 150_000_000 // 1000 * 40  # the same with the sequencer stopped: one UI frame, so the frame's next post
                                           # is waiting when the step ends and a load's steps follow without a pause
MSG = 0x7E                      # the step's command number; the firmware's table ends at 44
MAIN = 1                        # the main screen
BLECH_MENU = 45                 # the BLECH menu; it counts as the screen it was opened from
SAMPLE_SCREENS = (37, 39)       # SAMPLE EDIT's list, its pages and IMPORT SAMPLE's browser: the swap waits there
HDR_MAGIC = 0x20733265          # "e2s ", the first word of the file's header
AUX_WORDS = dict(A_BORROW=0, A_BASE=4, A_SHOWN=8, A_SCREEN=12, A_TEXT=16, A_SAVE=32,
                 A_NOSAVE_MAGIC=164, A_RETRY=168, A_CMDCARD=172, A_UICARD=176, A_NOSAVE=192,
                 A_ASKED=320, A_NOROOM=324, A_ROOM=328, A_BLOCKED=332, A_CTEXT=336, A_CORNER=344)
# A_ASKED: bit n while part n's sample was last set by a part update (the SAMPLE knob, a plugin), not by a pattern load, with
# ASKED_MAGIC in the upper half. A_NOROOM: NOROOM_MAGIC in the upper half and a slot a selection asked for that no place
# holds (command task to UI frame). A_ROOM: 1 when the last place found no room even with every evictable sample gone.
# A_BLOCKED: target waiting behind a pattern allocation without room, FF when none.
# A_CTEXT: 8 bytes, the corner counter's text (6 bytes at most) and its frame count in the last one. A_CORNER: the count the corner shows (loaded | needed << 16), 0 for none.
ASKED_MAGIC, NOROOM_MAGIC = 0xA500, 0x5A00
ERROR_WINDOW = 0x1B             # the firmware's error window on the red (user_samples.py: the blue's 0x1A)
# The card between the swap and the runtime's tasks (tools/patch/script_card_gate.s): FatFs and Korg's card driver have no lock.
# A_CMDCARD holds CMDCARD_ON while a swap round in the command task may use the card (save step, step), A_UICARD holds
# UICARD_ON while another task is inside one FatFs call of the runtime. Any other value means free (high RAM is not cleared).
CMDCARD_ON, UICARD_ON = 0x43505753, 0x44524143   # "SWPC", "CARD"
SAVE_REQUESTS = AUX + AUX_WORDS["A_SAVE"]   # 1024 bits, a slot to save; set by tools/patch/script_sample_edit.s (SE_SAVE)
NO_SAVE_MAGIC = 0x4E534156
# 1024 bits, valid with NO_SAVE_MAGIC at A_NOSAVE_MAGIC; bit n blocks auto-save of slot n.
NO_SAVE = AUX + AUX_WORDS["A_NOSAVE"]
assert (DESC2 + 1172 <= AUX and AUX + AUX_WORDS["A_TEXT"] + 16 <= SAVE_REQUESTS
        and SAVE_REQUESTS + 128 <= AUX + AUX_WORDS["A_NOSAVE_MAGIC"]
        and AUX + AUX_WORDS["A_NOSAVE_MAGIC"] + 4 <= AUX + AUX_WORDS["A_RETRY"]
        and AUX + AUX_WORDS["A_RETRY"] + 4 <= AUX + AUX_WORDS["A_CMDCARD"]
        and AUX + AUX_WORDS["A_UICARD"] + 4 <= NO_SAVE and NO_SAVE + 128 <= AUX + AUX_WORDS["A_ASKED"]
        and AUX + AUX_WORDS["A_BLOCKED"] + 4 <= AUX + AUX_WORDS["A_CTEXT"]
        and AUX + AUX_WORDS["A_CTEXT"] + 8 <= AUX + AUX_WORDS["A_CORNER"] and AUX + AUX_WORDS["A_CORNER"] + 4 <= HDR)
# A card seek or read the swap retries on a freshly opened file before the card counts as faulty: FatFs keeps a disk error
# in the handle (FIL + 7), so every later call on it fails, though the card itself works again.
CARD_RETRIES = 3
KILL = 0x2000                   # EXIT held at power-on
EXPORT_REFUSED = 0x7F           # export_refuse's result, beyond FatFs' codes
EXPORT_RESULT = 0x80            # export_list's result: this plus the firmware's own error code, 0 for a finished export
CARD_FULL = 6                   # the firmware's error code for a card without room

# State words (STATE + offset). FF at power-on; the loader's f_open hook sets them when the swap goes on.
FIELDS = """MODE GEN SESSION WASPLAY POSTED REQ FILE FILEGEN PREP P_LEN P_BITS P_FBYTES J_STATE J_SLOT J_SRC J_DST
J_LEN J_DONE J_BITS J_BASE J_ENTRY J_SUM J_GEN J_STAGED J_TICKS CPTR CGEN CFILL PFULL LASTRUN T0 GOT HDRFOR
TSTATE STAT_COUNT STAT_BYTES STAT_TICKS STAT_SRC INSTEP INSTEP_TASK""".split()
OFF = {name: 4 * i for i, name in enumerate(FIELDS)}
FAILED = 0xA0                   # 1024 bits, a slot that cannot be loaded
PROT = 0x120                    # 32 half words: the live pattern's and the target's samples
PATH = 0x160                    # the current sample library path, 128 bytes
NATIVE_SCOPE = STATE + PATH + 128
assert 4 * len(FIELDS) <= FAILED and PATH + 128 <= STATE_END - STATE
assert NATIVE_SCOPE + 4 == FILE_OWNER

# The corner counter's text origin and the rectangle cleared for it (the main screen's top left, font 0: rows 1 to 7 at y 0).
CORNER_X, CORNER_Y, CORNER_W, CORNER_H = 1, 0, 34, 9

FIRST_USER, LAST_USER = 500, 998
SAMPLE_COUNT = LAST_USER + 1
SAMPLE_COUNT_AT = 0xC004E3C4

FIRMWARE = dict(
    F_OPEN=0xC009DB60, F_READ=0xC009DD74, F_LSEEK=0xC009E404, F_CLOSE=0xC009E3DC,
    F_WRITE=0xC009DFB8, F_UNLINK=0xC009E9B8, CARD_FREE=0xC003536C, EXPORT_PROGRESS=0xC0039A80,
    PARSER=0xC0035B10, RESERVE=0xC004EDF0, DELETE=0xC004E558, POST=0xC002D5D8, STORED=0xC004CC50,
    PLAYER=0xC002FAFC, PSEL=0xC00431F0, TRANSPORT=0xC0030D28, REPEATS=0xC004A3D8,
    PART=0xC009AF20, PART_UPDATE=0xC0099FFC, VOICE_USED=0xC009115C, VOICES=0xC06916A0,
    SAMPLE_LOADED=0xC004E3CC, NAME_LOADED=0xC0099634,
    DEST_USED=0xC007DEAC, DEST_NAME=0xC007E2F0, DEST_NAME_BUF=0xC069133C, STRNCPY=0xC000ACF4,
    PATPTR=0xC033E6A4, BANK=0xC08B2940, PANEL=0xC033E6F8,
    NAMES=0xC047B080, META=0xC036AD88, PLAYBACK=0xC0362EE8,
    MAP_A=0xC035738C, MAP_B=0xC035F06C, MAP_C=0xC0350644,
    CURSOR=0xC00F9C80, DSP_MIN=0x365EC0, DSP_END=0x1C65EC0, TIMER=0x01F0D000,
    SWITCH=0xC0079AA8, SKIP_NEXT=0xC0036708, PARSE_OUT=0xC00363F0,
    PART_EDIT=0xC0048460, PART_EDITOR=0xC034886C, OPEN_WINDOW=0xC0083DB0,
    VALUE_WINDOW=0xC00E34F0,    # class of the knob's value window (OSC/sample name); + 0x48 the one of a parameter
)

# The firmware's sample choice by the dial asks "does this slot hold a sample" (0xC007DEAC, the DSP's loaded flag META + 11)
# at each slot it may stop on: inside its next-used (0xC007DF24) and previous-used (0xC007DFA8) searches, in the three dial
# handlers (0xC007E4E4, 0xC007E778, 0xC007EC74; SAMPLE EDIT's first page is 0xC007EC74), in the entry's start slot
# (0xC007F208) and in the slot the picker draws (0xC007E024, which would draw the next used slot instead).
PICK_SITES = (0xC007DF48, 0xC007DF80, 0xC007DFD4, 0xC007DFF0, 0xC007E048, 0xC007E518, 0xC007E7A8, 0xC007ECA8, 0xC007F228)
PAGES_SCREEN = 38               # SAMPLE EDIT's pages; the first one chooses the sample
SE_MODEL_PTR = 0xC0345A08       # the sample model's pointer (0xC0035AD8 creates it): +0x3FC the slot SAMPLE EDIT shows

# (site, original word or None for a bl whose target must be `calls`, calls, stub, link, start phase, note)
SITES = [
    (0xC0038D50, None, 0xC0035440, "native_library_path", True, True,
     "the boot path is kept even when no sample library exists"),
    (native_sample_import.CALL, None, native_sample_import.NATIVE, "bld_wav_import", True, False,
     "WAV import appends to the library and defers PCM until selection"),
    (0xC0039708, 0xE1A06826, None, "native_save_command", False, False,
     "sample WRITE confirms its snapshot only after the card transaction"),
    (0xC00395B8, None, 0xC0035994, "native_delete_command", False, False,
     "confirmed sample deletion commits the card index before native cleanup"),
    (0xC00364F4, 0xE24DDD21, None, "ss_library", False, True,
     "a latched DSP fault refuses a library load before the native metadata reset"),
    (0xC0036510, None, 0xC009DB60, "ss_fopen", True, True,
     "the loader's f_open goes through the hook, which turns the swap on unless EXIT is held at power-on"),
    (0xC0036748, None, 0xC009E3DC, "ss_library_close", True, True,
     "a failed native collection close leaves the catalogue uncertain"),
    (0xC0036760, 0xE1A00004, None, "ss_library_finish", False, True,
     "the collection loader resolves and releases its file lease after returning"),
    (0xC00366D8, 0xE28D001C, None, "ss_skip", False, True,
     "the loader skips a slot the current pattern does not use while the swap is on"),
    (0xC00366FC, None, 0xC0035B10, "ss_boot_parse", True, True,
     "successful collection entries establish a baseline for their exact parser call"),
    (0xC003621C, 0xE59D1008, None, "ss_parse", False, True,
     "the sample parser returns with the descriptor when the swap reads a slot for itself"),
    (0xC00369F0, 0xE59F3008, None, "ss_giver", False, True,
     "the work buffer giver drops the swap's cache before it hands the buffer out"),
    (0xC00836F4, 0xE1A00004, None, "ss_frame", True, True,
     "the UI frame drops the cache off the main screen and posts the swap's step"),
    (0xC002D684, 0xE3A03001, None, "ss_cmd", False, True,
     "the command task's dispatch runs the swap's step for its own command number"),
    (0xC005F1D4, None, 0xC0079AA8, "ss_gate_seq", True, False,
     "the sequence end does not switch to a pattern whose samples are not loaded yet"),
    (0xC0079A74, 0xE5840318, None, "ss_gate_chain", False, False,
     "the chain does not switch to a target whose samples are not loaded yet; its counter stays at the last round"),
    (0xC0099FFC, 0xE92D4038, None, "ss_part_update", False, True,
     "the part update keeps its actual sample until the requested PCM is resident"),
    (0xC0099D88, 0xE5903008, None, "ss_part_bind", False, True,
     "direct part binding waits for an indexed sample to finish loading"),
    (0xC008205C, 0xE1A0100D, None, "ss_selection", False, True,
     "an accepted pattern choice releases a previously deferred swap target"),
    (0xC0040DB4, None, 0xC004E3CC, "ss_choice", True, True,
     "the OSC iterator includes indexed user samples before their PCM is loaded"),
    (0xC00997CC, None, 0xC0099634, "ss_name", True, True,
     "the name getter includes indexed names without claiming PCM residency"),
    *[(site, None, 0xC007DEAC, "ss_pick_used", True, True,
       "SAMPLE EDIT's sample choice steps through every slot e2sSample.all holds, loaded or not, failed or not")
      for site in PICK_SITES],
    (0xC006A2A4, None, 0xC007DEAC, "ss_dest_used", True, False,
     "IMPORT SAMPLE's destination counts a slot the swap holds on the card as used"),
    (0xC006A2C4, None, 0xC007E2F0, "ss_dest_name", True, False,
     "IMPORT SAMPLE's destination shows the name of a slot the swap holds on the card"),
    (0xC0086DB4, None, 0xC003F7D0, "ss_next_text", True, True,
     "the main screen's lower line shows how many samples of the next pattern are loaded while they load"),
    (0xC0039FB0, None, 0xC009DB60, "ss_export_open", True, False,
     "EXPORT ALL SAMPLE copies an imported list as a whole; the DSP holds only part of it"),
    (0xC0039FBC, None, 0xC0035428, "ss_export_code", True, False,
     "EXPORT ALL SAMPLE shows the result of the copy, or that the samples are saved already"),
]
SITES += [(site, None, FIRMWARE['F_READ'], 'names_parser_read', True, True,
           'metadata parser reads require the full requested length') for site in sample_names.READS]
SITES += [(site, original, calls, label, True, True, f"bounded native DSP transaction: {label}")
          for site, original, calls, label in native_dsp_scope.HOOKS]
SITES += [(site, capture_fault.ORIGINALS.get(site), 0xC004EF94 if site == 0xC0082DA8 else None,
           label, False, True, f"native capture fault propagation: {label}") for site, label in capture_fault.HOOKS]
SITES += [(site, sample_export_fault.ORIGINALS[site], None, label, False, True,
           f"native sample export fault propagation: {label}") for site, label in sample_export_fault.HOOKS]
SITES += [(site, original, None, label, False, True, 'physical sample mutation protection')
          for site, original, label, *_ in sample_protection.MUTATIONS + sample_protection.STORES]
SITES += [(site, original, None, label, False, True, 'native PCM operation failure propagation')
          for site, original, label in sample_pcm.HOOKS]
SITES += [(site, None, calls, stub, True, False, note) for site, calls, stub, note in sample_free.HOOKS]

# Native calls and the layouts they read, compared byte for byte in both red builds.
CALLED = (
    (0xC0040D50, 0x90, "logical sample iterator through its eligibility gate"),
    (0xC004E3CC, 0x28, "native physical sample loaded predicate"),
    (0xC0099788, 0x70, "native sample name getter"),
    (0xC0099634, 0x5C, "native name residency predicate"),
    (0xC00369F0, 0x10, "giver"),
    (0xC004A3D8, 0x0C, "chain repeat count"),
    (0xC0079768, 0x10, "chain counter reset"),
    (0xC003B7FC, 0x1C, "event builder of the command post"),
    (0xC009DB60, 0xB00, "FatFs open, read, write, close and seek"),
    (0xC009E9B8, 0x148, "FatFs unlink"),
    (0xC004E1F4, 0x14, "sample descriptor initializer"),
    (0xC009115C, 0x34, "voice allocation state"),
    (0xC009AF20, 0x38, "part table getter"),
    (0xC00998B4, 0x90, "voice sample binding"),
    (0xC0091F5C, 0xD0, "voice pool layout"),
    (0xC004E558, 0x68, "CPU-only sample deletion"),
    (0xC004E2F0, 0x34, "physical sample lookup"),
    (0xC0099D88, 0x320, "part sample binding and update"),
    (0xC0081F50, 0x11C, "accepted pattern selection"),
    (0xC00818D8, 0x08, "pattern selector's number"),
    (0xC0086D30, 0x90, "main screen's lower line: dirty flag at +0x14, its text at +0x50"),
    (0xC0039FA0, 0x2C, "full sample export: default path, f_open and its error return"),
    (0xC0039A80, 0xA8, "full sample export: percent from the progress object's done and total bytes"),
    (0xC003536C, 0x7C, "free bytes of the card, with the firmware's own error code"),
    (0xC0048460, 0x40, "part edit the SAMPLE knob calls (editor, part | 0x10, 0, field, value, refresh)"),
    (0xC0083DB0, 0x40, "window opener (window, value)"),
    (0xC007DF24, 0x100, "the sample choice's next-used and previous-used slot searches"),
) + sample_free.CALLED


def halfword(source):
    """ldrh/strh with an immediate or register offset as .word lines; the assembler knows no half word transfers."""
    def one(m):
        op, rd, rn, off = m.group(1), int(m.group(3)), int(m.group(4)), m.group(5)
        cond = {None: 0xE, "eq": 0, "ne": 1}[m.group(2)] << 28
        load = op == "ldrh"
        if off is None or off.startswith("#"):
            imm = int(off[1:], 0) if off else 0
            assert 0 <= imm < 256, m.group(0)
            word = cond | 0x01C000B0 | load << 20 | rn << 16 | rd << 12 | (imm >> 4) << 8 | imm & 15
        else:
            word = cond | 0x018000B0 | load << 20 | rn << 16 | rd << 12 | int(off[1:])
        return f".word {word:#010x}"
    return re.sub(r"\b(ldrh|strh)(eq|ne)? r(\d+), \[r(\d+)(?:, (#\w+|r\d+))?\]", one, source)


def equs(screens):
    names = {**FIRMWARE, "SCREENS": screens, "ST": STATE, "CODE1": CODE1, "CODE2": CODE2, "CODE3": CODE3,
             "STORE_CODE": STORE_CODE, "STAGE": STAGE, "FIL": FIL, "DESC": DESC, "DESC2": DESC2,
             "PROTECTION_CODE": PROTECTION_CODE, "PERSISTENCE_CODE": PERSISTENCE_CODE, "NO_SAVE_CODE": NO_SAVE_CODE, "SEEK_CODE": SEEK_CODE,
             "ORDERS_CODE": build_mode.ORDERS_CODE,
             "PROTECTION_REV": PROTECTION_REV,
             "HDR": HDR, "DIR": DIR, "LIST": LIST, "SIG": SIG, "ANCHOR": ANCHOR, "ANCHOR_TAG": ANCHOR_TAG, "ARENA_U": ARENA_U, "ARENA_U_END": ARENA_U_END, "ARENA_L": ARENA_L,
             "ARENA_L_END": ARENA_L_END, "CHUNK": CHUNK, "CHUNK_PLAY": CHUNK_PLAY, "CMD_QUEUE": CMD_QUEUE, "BUDGET": BUDGET, "BUDGET_STOPPED": BUDGET_STOPPED, "MSG": MSG, "MAIN": MAIN, "KILL": KILL, "CARD_RETRIES": CARD_RETRIES,
             "FAILED": FAILED, "PROT": PROT, "PATH": PATH, "STATE_WORDS": len(FIELDS),
             "LAST_USER": LAST_USER, "SAMPLE_COUNT": SAMPLE_COUNT, "CAP_DEFAULT": CAP_DEFAULT,
             "EVICT": EVICT, "ASKED_MAGIC": ASKED_MAGIC, "ASKED_HIGH": ASKED_MAGIC << 16, "NOROOM_MAGIC": NOROOM_MAGIC,
             "NOROOM_HIGH": NOROOM_MAGIC << 16, "ERROR_WINDOW": ERROR_WINDOW,
             "DSP_GUARD": DSP_GUARD,
             "BUSY": sample_swap_io.BUSY, "STALE": sample_swap_io.STALE, "FILE_OWNER": FILE_OWNER, "BOOT_LEASE": BOOT_LEASE,
             "CMDCARD_ON": CMDCARD_ON, "UICARD_ON": UICARD_ON,
             "NATIVE_SCOPE": NATIVE_SCOPE, "PV_WORD": PREVIEW - STATE,
             "AUX": AUX, "CORNER_X": CORNER_X, "CORNER_Y": CORNER_Y, "CORNER_W": CORNER_W, "CORNER_H": CORNER_H, "BLECH_MENU": BLECH_MENU, "PAGES_SCREEN": PAGES_SCREEN, "SE_MODEL_PTR": SE_MODEL_PTR, "SAMPLE_FIRST": SAMPLE_SCREENS[0], "SAMPLE_SPAN": SAMPLE_SCREENS[1] - SAMPLE_SCREENS[0],
             "HDR_MAGIC": HDR_MAGIC, "NO_SAVE_MAGIC": NO_SAVE_MAGIC, **AUX_WORDS,
             "ERR_TITLE": sample_errors.STATE + sample_errors.S_TITLE, "ERR_TEXT": sample_errors.STATE + sample_errors.S_TEXT,
             "ERR_OURS": sample_errors.OUR_CODE, "EXPORT_REFUSED": EXPORT_REFUSED, "EXPORT_RESULT": EXPORT_RESULT,
             "CARD_FULL": CARD_FULL, "EXPORT_MAP": 0xC0035428,
             "FILE_READ": sample_owner.READ, "FILE_RECOVER": sample_owner.RECOVER, **OFF}
    return "".join(f".equ {k}, {v:#x}\n" for k, v in names.items())


SOURCE = r"""
.org CODE1
ss_cap:
    .word CAP_DEFAULT
ss_preview_vector:                  ; read by the IMPORT SAMPLE preview of the runtime (script_preview.s:PV_SWAP_PLACE)
    .word ss_preview_place

; ------------------------------------------------------------- the loader at start (command task)
ss_library:
    push {r0-r4, r12, lr}
    ldr r12, =ST
    ldr r12, [r12, #TSTATE]
    cmn r12, #1
    cmpne r12, #0
    bne sl_refuse
    ldr r12, =PANEL
    ldr r12, [r12]
    cmp r12, #0
    beq sl_init
    ldr r12, [r12, #0x18]
    tst r12, #KILL
    bne sl_owner
sl_init:
    bl native_scope_init
sl_owner:
    mov r0, #FILE_RECOVER
    bl owner_acquire
    cmp r0, #0
    bne sl_refuse
    ldr r12, =BOOT_LEASE
    str r1, [r12]
    pop {r0-r4, r12, lr}
    sub sp, sp, #0x840
    b 0xC00364F8
sl_refuse:
    pop {r0-r4, r12, lr}
    mov r0, #4
    pop {r4-r11, pc}

ss_library_close:
    b names_close

ss_library_finish:
    push {r1-r3, r5, r12, lr}
    mov r5, r4
    ldr r0, =BOOT_LEASE
    ldr r0, [r0]
    cmp r0, #0
    beq slf_done
    ldr r12, =ST
    ldr r12, [r12, #TSTATE]
    cmn r12, #1
    cmpne r12, #1
    bhi slf_fault
    cmp r5, #0
    bleq owner_resolve
    b slf_release
slf_fault:
    bl owner_uncertain
    mov r5, #4
slf_release:
    ldr r0, =BOOT_LEASE
    ldr r0, [r0]
    bl owner_release
    cmp r0, #0
    movne r5, #4
    ldreq r12, =BOOT_LEASE
    moveq r0, #0
    streq r0, [r12]
slf_done:
    mov r0, r5
    pop {r1-r3, r5, r12, lr}
    b 0xC0036764

swap_reset:
    push {r8-r10, lr}
    ldr r0, =AUX
    mov r1, #0
    str r1, [r0, #A_RETRY]
    ldr r8, [r11, #MODE]
    cmp r8, #1
    cmpne r8, #2
    moveq r0, #2
    movne r0, #0
    str r0, [r11, #MODE]
    ldr r9, [r11, #TSTATE]
    ldr r10, [r11, #GEN]
    add r10, r10, #1
    str r10, [r11, #GEN]
    cmn r9, #1
    moveq r9, #0
    str r9, [r11, #TSTATE]
    mov r0, #0
    add r1, r11, #8
    mov r2, #STATE_WORDS - 2
fo_reset:
    sub r3, r1, r11
    cmp r3, #TSTATE
    cmpne r3, #FILE
    strne r0, [r1]
    add r1, r1, #4
    subs r2, r2, #1
    bne fo_reset
    mvn r0, #0
    str r0, [r11, #REQ]
    str r0, [r11, #LASTRUN]
    str r0, [r11, #FILEGEN]
    ldr r1, =ANCHOR_TAG
    str r0, [r1]                ; no file starts at this cluster: the table is nobody's
    bl clear_failed
    bl cache_reset
    bl protection_init
    bl close_reader
    cmp r0, #0
    ldreq r0, [r11, #TSTATE]
    pop {r8-r10, pc}

; Replaces the loader's bl f_open (r0 file object, r1 path, r2 mode). On unless EXIT is held at power-on.
ss_fopen:
    push {r3-r11, lr}
    mov r4, r0
    mov r5, r1
    mov r7, r2
    bl aux_init_all
    ldr r11, =ST
    bl swap_reset
    cmp r0, #0
    bne fo_fault
    cmp r5, #0
    beq fo_fault
    add r1, r11, #PATH
    mov r2, #0
fo_copy:
    ldrb r3, [r5, r2]
    strb r3, [r1, r2]
    cmp r3, #0
    beq fo_recover
    add r2, r2, #1
    cmp r2, #127
    blo fo_copy
    mov r0, #0
    strb r0, [r1]
    b fo_fault
fo_recover:
    mov r8, #0
    mov r9, #0
    ldr r0, =PANEL
    ldr r0, [r0]
    cmp r0, #0
    beq fo_journal
    ldr r0, [r0, #0x18]
    tst r0, #KILL
    movne r8, #1
    bne fo_open
fo_journal:
    mov r0, r5
    bl store_recover_boot
    cmp r0, #1
    bhi fo_fault
fo_open:
    mov r0, r4
    mov r1, r5
    mov r2, r7
    bl F_OPEN
    mov r6, r0
    cmp r8, #1
    mov r8, #0
    beq fo_mode
    cmp r6, #0
    bne fo_panel
    cmp r9, #0
    ldreq r0, [r4, #12]
    cmpeq r0, #4096
    blo fo_short
fo_panel:
    ldr r0, =PANEL
    ldr r0, [r0]
    cmp r0, #0
    beq fo_mode
    ldr r0, [r0, #0x18]
    tst r0, #KILL
    bne fo_mode
    mov r8, #1
fo_mode:
    str r8, [r11, #MODE]
    cmp r6, #0
    bne fo_out
    cmp r8, #1
    bleq boot_pool
    b fo_out
fo_short:
    mov r0, r4
    bl F_CLOSE
    cmp r0, #0
    bne fo_fault
    mov r0, r5
    bl store_recover
    cmp r0, #1
    bhi fo_fault
    mov r9, #1
    b fo_open
fo_fault:
    mov r0, #2
    str r0, [r11, #MODE]
    mov r6, #1
fo_out:
    mov r0, r6
    pop {r3-r11, pc}

; Replaces add r0, sp, #0x1c in the loader's loop (r5 the header, r8 behind the slot's offset): with the swap on, a slot the
; current pattern does not use is skipped, whatever the file's size. The header is kept for the swap.
ss_skip:
    push {r0-r3, r12, lr}
    ldr r12, =FILE_OWNER + 8
    ldr r0, [r12]
    cmp r0, #0
    beq sk_owner_ready
    ldr r12, =BOOT_LEASE
    ldr r0, [r12]
    cmp r0, #0
    blne owner_resolve
sk_owner_ready:
    ldr r12, =ST
    ldr r0, [r12, #HDRFOR]
    cmp r0, r5
    beq sk_have
    str r5, [r12, #HDRFOR]
    ldr r0, =HDR
    mov r1, r5
    mov r2, #0x1000
sk_copy:
    ldr r3, [r1], #4
    str r3, [r0], #4
    subs r2, r2, #4
    bne sk_copy
sk_have:
    ldr r0, [r12, #MODE]
    cmp r0, #1
    bne sk_load
    sub r1, r8, r5
    sub r1, r1, #0x14
    mov r1, r1, lsr #2
    ldr r0, =PATPTR
    ldr r0, [r0]
    cmp r0, #0
    beq sk_load
    add r0, r0, #0x800
    add r0, r0, #0xc
    mov r2, #16
sk_part:
    ldrh r3, [r0]
    cmp r3, r1
    beq sk_load
    add r0, r0, #0x330
    subs r2, r2, #1
    bne sk_part
    pop {r0-r3, r12, lr}
    b SKIP_NEXT
sk_load:
    pop {r0-r3, r12, lr}
    add r0, sp, #0x1c
    b 0xC00366DC

; Replaces ldr r1, [sp, #8] in the sample parser, after its format checks (r8 descriptor, r6 PCM bytes in the DSP). For the
; swap's own reads it keeps the lengths and returns 0x7E before anything of the slot or the DSP changes. A slot of the file
; (r5 < 0) also gets esli byte 53, DECLICK and REVERSE: Korg's parser copies byte 52 alone, its import takes both.
ss_parse:
    cmp r5, #0
    ldrblt r1, [sp, #0x69]
    strblt r1, [r8, #0x35]
    ldr r12, =ST
    ldr r1, [r12, #PREP]
    cmp r1, #1
    bne pr_plain
    mov r1, #0
    str r1, [r12, #PREP]
    str r6, [r12, #P_LEN]
    ldr r1, [sp, #0x20]
    str r1, [r12, #P_FBYTES]
    ldrb r1, [sp, #0x32]
    str r1, [r12, #P_BITS]
    mov r3, #0x7e
    b PARSE_OUT
pr_plain:
    ldr r1, [r12, #PV_WORD]
    cmp r1, #1
    bne pr_native
    push {r0, r2, r3}
    ldr r0, [r8, #0x48]
    add r0, r0, r0, lsl #2
    ldrb r1, [r8, #0x41]
    cmp r1, #0
    movne r1, #4
    moveq r1, #2
    mul r2, r0, r1
    cmp r6, r2
    bls pr_cut_known
    mov r6, r2
    str r2, [r8, #0x3c]
    sub r3, r2, r1
    str r3, [r8, #0x2c]
    ldr r0, [r8, #0x30]
    cmp r0, r3
    strhi r3, [r8, #0x30]
    ldrb r0, [sp, #0x3e]
    cmp r0, #24
    addeq r2, r2, r2, lsr #1
    str r2, [sp, #0x2c]
pr_cut_known:
    orr r1, r6, #0x80000000
    str r1, [r12, #PV_WORD]
    pop {r0, r2, r3}
pr_native:
    ldr r1, [sp, #8]
    b 0xC0036220

; Replaces the work buffer giver's first instruction: every user of the buffer drops the cache before it gets it.
ss_giver:
    ldr r12, =SCREENS
    ldr r12, [r12]
    cmp r12, #0
    ldrne r12, [r12, #0x2c]
    mvneq r12, #0
    ldr r3, =AUX
    str r12, [r3, #A_BORROW]
    ldr r12, =ST
    ldr r3, [r12, #GEN]
    add r3, r3, #1
    str r3, [r12, #GEN]
    mov r3, #0
    str r3, [r12, #SESSION]
    str r3, [r12, #CFILL]
    ldr r3, =0x1A00100
    str r3, [r0]
    ldr r0, =0xC0D3A940
    bx lr

; ------------------------------------------------------------- UI task, 25 Hz
; Called instead of mov r0, r4 in the frame function (r4 its object, returned in r0).
ss_frame:
    push {r0-r3, r12, lr}
    ldr r12, =ST
    ldr r0, [r12, #MODE]
    cmp r0, #1
    beq fr_on
    cmp r0, #2
    bne fr_init
    bl aux_init
    ldr r0, =AUX + A_SAVE
    add r1, r0, #128
fr_pending:
    ldr r2, [r0], #4
    cmp r2, #0
    bne fr_failed
    cmp r0, r1
    blo fr_pending
    b fr_out
fr_failed:
    ldr r12, =ST
    b fr_post
fr_on:
    bl frame_room
    bl screen_free
    cmp r0, #0
    bne fr_free
    ldr r12, =ST
    ldr r0, [r12, #SESSION]
    ldr r3, [r12, #CFILL]
    orrs r0, r0, r3
    beq fr_post
    ldr r0, [r12, #GEN]
    add r0, r0, #1
    str r0, [r12, #GEN]
    mov r0, #0
    str r0, [r12, #SESSION]
    str r0, [r12, #CFILL]
    b fr_post
fr_free:
    bl next_count
    bl TRANSPORT
    ldr r2, [r0, #0x308]
    ldr r12, =ST
    cmp r2, #1
    movne r2, #0
    ldr r3, [r12, #WASPLAY]
    str r2, [r12, #WASPLAY]
    cmp r2, #1
    bne fr_post
    cmp r3, #1
    movne r0, #1
    strne r0, [r12, #SESSION]
fr_post:
    ldr r0, [r12, #POSTED]
    cmp r0, #1
    subhi r0, r0, #1
    strhi r0, [r12, #POSTED]
    bhi fr_out
    mov r0, #50
    str r0, [r12, #POSTED]
    mov r0, #MSG
    mov r1, #0
    mov r2, #0
    bl POST
    b fr_out
fr_init:
    bl aux_init
fr_out:
    pop {r0-r3, r12, lr}
    mov r0, r4
    bx lr

; The accepted selector event supersedes an earlier deferred request.
ss_selection:
    push {r0-r3, r10-r12, lr}
    .word 0xE10FA000
    orr r0, r10, #0x80
    .word 0xE121F000
    ldr r11, =ST
    ldr r0, [r11, #MODE]
    cmp r0, #1
    bne sel_out
    cmp r5, #250
    bhs sel_out
    ldr r0, [r11, #REQ]
    cmp r0, #250
    bhs sel_out
    mvn r0, #0
    str r0, [r11, #REQ]
    bl clear_failed
sel_out:
    bl reset_room
    .word 0xE121F00A
    pop {r0-r3, r10-r12, lr}
    mov r1, sp
    b 0xC0082060

; ------------------------------------------------------------- sequencer task: the two switches
; Replaces bl 0xC0079AA8 at the sequence end (r0 the player, r1 the number to start, r2 0).
ss_gate_seq:
    push {r0-r2, r4, r5, lr}
    ldr r4, =ST
    ldr r3, [r4, #MODE]
    cmp r3, #1
    cmpne r3, #2
    bne gs_go
    ldr r3, [r0, #0x318]
    cmp r1, r3
    beq gs_go
    mov r5, r1
    mov r0, r1
    bl ready
    cmp r0, #0
    bne gs_go
    str r5, [r4, #REQ]
    ldr r0, [sp]
    ldr r3, [r0, #0x318]
    str r3, [sp, #4]
gs_go:
    pop {r0-r2, r4, r5, lr}
    b SWITCH

; Replaces str r0, [r4, #0x318] in the chain step (r0 the target, r4 the player, r6 the pattern's accessor).
ss_gate_chain:
    push {r0-r3, r12, lr}
    ldr r12, =ST
    ldr r1, [r12, #MODE]
    cmp r1, #1
    cmpne r1, #2
    bne gc_ok
    ; A selection the sequence end refused waits in REQ; as in the firmware it wins over the chain.
    ldr r1, [r12, #REQ]
    cmp r1, #250
    bhs gc_ready
    cmp r1, r0
    bne gc_hold
gc_ready:
    bl ready
    cmp r0, #0
    bne gc_ok
    ldr r0, [sp]
    ldr r12, =ST
    str r0, [r12, #REQ]
gc_hold:
    mov r0, r6
    bl REPEATS
    subs r0, r0, #1
    movmi r0, #0
    str r0, [r4, #0x31c]
    pop {r0-r3, r12, lr}
    pop {r4, r5, r6, pc}
gc_ok:
    pop {r0-r3, r12, lr}
    str r0, [r4, #0x318]
    b 0xC0079A78

; r0 = pattern: 1 when its samples are resident or cannot fit before the switch. Missing, failed and card-faulted samples
; do not hold the switch: their parts stay empty, as without the swap.
ready:
    push {r4-r6, lr}
    cmp r0, #250
    movhs r0, #1
    pophs {r4-r6, pc}
    ldr r1, =ST + TSTATE
    ldr r1, [r1]
    cmp r1, #0
    movne r0, #0
    popne {r4-r6, pc}
    ldr r1, =FILE_OWNER
    ldr r2, [r1, #8]
    ldr r1, [r1]
    cmp r2, #0
    cmpne r1, #0
    movne r0, #0
    popne {r4-r6, pc}
    ldr r4, =BANK + 0x808
    add r4, r4, r0, lsl #14
    mov r5, #16
rd_part:
    ldrh r6, [r4]
    mov r0, r6
    bl swap_slot
    cmp r0, #0
    beq rd_next
    mov r0, r6
    bl resident
    cmp r0, #0
    bne rd_next
    ldr r0, =ST + MODE
    ldr r0, [r0]
    cmp r0, #2
    beq rd_next
    ldr r0, =HDR
    ldr r0, [r0]
    ldr r1, =HDR_MAGIC
    cmp r0, r1
    bne rd_next
    mov r0, r6
    bl loadable
    cmp r0, #0
    bne ready_missing
rd_next:
    add r4, r4, #0x330
    subs r5, r5, #1
    bne rd_part
    mov r0, #1
    pop {r4-r6, pc}

; r0 = slot: 1 when it is in the file, not marked as failed and not in the DSP. Clobbers r1-r3, r12.
needs:
    push {r4, lr}
    mov r4, r0
    bl loadable
    cmp r0, #0
    popeq {r4, pc}
    mov r0, r4
    bl resident
    eor r0, r0, #1
    pop {r4, pc}

; r0 = slot: 1 for a swap slot with an offset in the header. Clobbers r1.
indexed:
    push {r4, lr}
    mov r4, r0
    bl swap_slot
    cmp r0, #0
    popeq {r4, pc}
    ldr r1, =HDR + 16
    ldr r1, [r1, r4, lsl #2]
    cmp r1, #0
    movne r0, #1
    moveq r0, #0
    pop {r4, pc}

; r0 = slot: 1 for a user slot, or for a factory slot the file holds that is neither the egg sample nor an oscillator
; (import number 49 or lower, the same limit as the firmware's import). Clobbers r1.
swap_slot:
    ldr r1, =LAST_USER
    cmp r0, r1
    bhi sw_no
    cmp r0, #500
    bhs sw_yes
    ldr r1, =499
    cmp r0, r1
    beq sw_no
    ldr r1, =HDR + 16
    ldr r1, [r1, r0, lsl #2]
    cmp r1, #0
    beq sw_no
    ldr r1, =NAMES + 30
    add r1, r1, r0, lsl #5
    ldrh r1, [r1]
    cmp r1, #50
    blo sw_no
sw_yes:
    mov r0, #1
    bx lr
sw_no:
    mov r0, #0
    bx lr

; r0 = slot: 1 for an indexed user slot that is not marked as failed. Clobbers r1-r3, r12.
loadable:
    push {r4, lr}
    mov r4, r0
    bl indexed
    cmp r0, #0
    popeq {r4, pc}
    ldr r1, =ST + FAILED
    mov r2, r4, lsr #5
    ldr r1, [r1, r2, lsl #2]
    and r2, r4, #31
    mov r3, #1
    tst r1, r3, lsl r2
    bne lo_no
    mov r0, #1
    pop {r4, pc}
lo_no:
    mov r0, #0
    pop {r4, pc}

; r0 = slot: 1 when the firmware's tables say its sample is in the DSP. Clobbers r1-r3.
resident:
    push {r12, lr}
    bl physical
    ldr r1, =SAMPLE_COUNT
    cmp r0, r1
    movhs r0, #0
    pophs {r12, pc}
    ldr r1, =0x45C
    mul r2, r0, r1
    ldr r3, =META + 11
    ldrb r0, [r3, r2]
    cmp r0, #1
    movne r0, #0
    pop {r12, pc}

; r0 PCM bytes: rounded user-bank size, or zero for an invalid sample. Clobbers r1.
pcm_size:
    cmp r0, #0
    bxeq lr
    tst r0, #1
    movne r0, #0
    bxne lr
    ldr r1, =CAP_DEFAULT
    cmp r0, r1
    movhi r0, #0
    bxhi lr
    add r0, r0, #31
    bic r0, r0, #31
    bx lr

; r0 visible slot: physical metadata index, or -1 when its mapping is invalid. Clobbers r1-r3.
physical:
    ldr r3, =SAMPLE_COUNT
    cmp r0, r3
    bhs re_no
    ldr r1, =NAMES
    add r1, r1, r0, lsl #5
    ldrh r0, [r1, #30]
; r0 cached import number: physical metadata index, or -1.
physical_import:
    ldr r3, =SAMPLE_COUNT
    subs r1, r0, #50
    bmi re_no
    cmp r1, r3
    bhs re_no
    mov r0, r3
    ldr r2, =MAP_A
    add r2, r2, r1, lsl #5
    ldrh r2, [r2, #16]
    cmp r2, r0
    bhs re_no
    ldr r3, =MAP_B
    add r3, r3, r2, lsl #4
    ldrh r3, [r3, #8]
    cmp r3, r0
    bhs re_no
    ldr r2, =MAP_C
    add r2, r2, r3, lsl #3
    ldrh r2, [r2, #2]
    cmp r2, r0
    bhs re_no
    mov r0, r2
    bx lr
re_no:
    mvn r0, #0
    bx lr

; r0 user slot: 1 when neither patterns, actual parts nor allocated voices use its physical sample.
can_evict:
    push {r4, lr}
    mov r4, r0
    bl protection_refresh
    cmp r0, #0
    movne r0, r4
    blne can_evict_prepared
    pop {r4, pc}

can_evict_prepared:
    push {r4-r8, lr}
    mov r4, r0
    bl protection_current
    cmp r0, #0
    beq ce_no
    mov r0, r4
    bl bld_swap_slot
    cmp r0, #0
    beq ce_no
    mov r0, r4
    bl resident
    cmp r0, #0
    beq ce_no
    mov r0, r4
    bl physical
    mov r5, r0
    ldr r0, =0x45C
    mul r1, r5, r0
    cmp r5, #500
    bhs ce_row
    cmp r4, #500
    bhs ce_no
    ldr r0, =META + 22
    ldrh r0, [r0, r1]
    cmp r0, r4
    bne ce_no
ce_row:
    ldr r0, =META
    ldr r0, [r0, r1]
    ldr r1, =DSP_MIN
    cmp r0, r1
    blo ce_no
    ldr r1, =DSP_END
    cmp r0, r1
    bhs ce_no
    bl bld_kept_slots
    mov r7, #32
ce_pattern:
    ldrh r0, [r6]
    add r6, r6, #2
    cmp r0, r4
    beq ce_no
    bl physical
    cmp r0, r5
    beq ce_no
    subs r7, r7, #1
    bne ce_pattern
    mov r6, #0
ce_part:
    mov r0, r6
    bl PART
    ldrh r0, [r0, #0x34]
    bl physical
    cmp r0, r5
    beq ce_no
    add r6, r6, #1
    cmp r6, #16
    blo ce_part
    ldr r6, =VOICES
    mov r7, #0
ce_voice:
    mov r0, r7
    bl VOICE_USED
    cmp r0, #0
    beq ce_next_voice
    ldr r0, [r6, #4]
    cmp r0, #0
    beq ce_no
    ldrh r0, [r6, #0x40]
    cmp r0, #50
    blo ce_next_voice
    bl physical_import
    cmn r0, #1
    beq ce_no
    cmp r0, r5
    beq ce_no
ce_next_voice:
    add r6, r6, #0x48
    add r7, r7, #1
    cmp r7, #24
    blo ce_voice
    mov r0, r5
    bl protection_dirty
    cmp r0, #0
    bne ce_no
    mov r0, #1
    pop {r4-r8, pc}
ce_no:
    mov r0, #0
    pop {r4-r8, pc}

; A snapshot candidate, rechecked by evict_unused before any metadata changes.
victim:
    push {r4, lr}
    bl protection_refresh
    cmp r0, #0
    popeq {r4, pc}
    b vi_begin
victim_prepared:
    push {r4, lr}
    bl protection_scan
    cmp r0, #0
    popeq {r4, pc}
vi_begin:
    mov r4, #0
vi_slot:
    mov r0, r4
    bl can_evict_prepared
    cmp r0, #0
    movne r0, r4
    popne {r4, pc}
    add r4, r4, #1
    ldr r0, =LAST_USER
    cmp r4, r0
    bls vi_slot
    mov r0, #0
    pop {r4, pc}

; r0 candidate slot: IRQs stay masked only across its final check and the CPU-only delete.
evict_unused:
    push {r4, lr}
    mov r4, r0
    bl protection_refresh
    cmp r0, #0
    movne r0, r4
    blne evict_prepared
    pop {r4, pc}

evict_prepared:
    push {r4, r5, r8, lr}
    mov r4, r0
    .word 0xE10F8000
    orr r1, r8, #0x80
    .word 0xE121F001
    bl protection_current
    cmp r0, #0
    moveq r4, #0
    beq eu_done
    bl swap_ok
    cmp r0, #0
    moveq r4, #0
    beq eu_done
    mov r0, r4
    bl can_evict_prepared
    cmp r0, #0
    moveq r4, #0
    beq eu_done
    ldr r1, =NAMES
    add r1, r1, r4, lsl #5
    ldrh r0, [r1, #30]
    sub r0, r0, #50
    bl DELETE
evict_deleted:
    mov r4, r0
    bl protection_removed
eu_done:
    .word 0xE121F008
    mov r0, r4
    pop {r4, r5, r8, pc}

; The OSC iterator retains its logical candidate in r4; r0 is its native import key.
ss_choice:
    push {r1-r3, r5, r12, lr}
    bl SAMPLE_LOADED
    cmp r0, #0
    bne choice_out
    ldr r12, =ST
    ldr r1, [r12, #MODE]
    cmp r1, #1
    bne choice_out
    mov r0, r4
    bl loadable
choice_out:
    pop {r1-r3, r5, r12, pc}
.pool

ss_part_update:
    push {r0-r4, r11, r12, lr}
    ldr r11, =ST
    bl part_ready
    cmp r0, #0
    beq pu_deferred
    pop {r0-r4, r11, r12, lr}
    push {r3, r4, r5, lr}
    b 0xC009A000

ss_part_bind:
    push {r0-r4, r11, r12, lr}
    ldr r11, =ST
    bl pb_ready
    cmp r0, #0
    popeq {r0-r4, r11, r12, pc}
    pop {r0-r4, r11, r12, lr}
    ldr r3, [r0, #8]
    b 0xC0099D8C

; r0 part: a part update waits for indexed PCM; a failed sample, or any after a card fault, may bind as the firmware binds
; a sample it lacks.
part_ready:
    push {r4, lr}
    mov r4, r0
    ldr r0, [r11, #MODE]
    cmp r0, #1
    cmpne r0, #2
    bne pr_yes
    ldr r0, [r4, #8]
    cmp r0, #0
    beq pr_no
    ldrh r4, [r0, #8]
    mov r0, r4
    bl indexed
    cmp r0, #0
    beq pr_yes
    ldr r0, [r11, #TSTATE]
    cmp r0, #1
    bhi pr_no
    mov r0, r4
    bl resident
    cmp r0, #0
    popne {r4, pc}
    ldr r0, [r11, #MODE]
    cmp r0, #2
    beq pr_yes
    mov r0, r4
    bl loadable
    eor r0, r0, #1
    pop {r4, pc}
pr_yes:
    mov r0, #1
    pop {r4, pc}
pr_no:
    mov r0, #0
    pop {r4, pc}

; Refresh only parts that requested the sample whose transfer just completed; first note its row as published.
apply_ready_parts:
    push {r4, lr}
    mov r4, r0
    bl mark_clean
    cmp r0, #0
    popeq {r4, pc}
    mov r0, r4
    bl refresh_ready_parts
    mov r0, #1
    pop {r4, pc}

; r0 slot. Refresh current parts without acknowledging any file version.
refresh_ready_parts:
    push {r4-r6, lr}
    mov r5, r0
    mov r4, #0
arp_part:
    mov r0, r4
    bl PART
    mov r6, r0
    ldr r1, [r0, #8]
    cmp r1, #0
    beq arp_next
    ldrh r1, [r1, #8]
    cmp r1, r5
    bne arp_next
    mov r0, r6
    bl PART_UPDATE
arp_next:
    add r4, r4, #1
    cmp r4, #16
    blo arp_part
    pop {r4-r6, pc}
.pool

; IMPORT SAMPLE preview (CommandTask, the runtime's script_preview.s through ss_preview_vector): r0 = DSP bytes, a multiple of 32
; -> r0 = a free place for them after moving out samples the live pattern does not use, 0 for none. A sleeping swap (MODE 0)
; wakes, unless EXIT was held at power-on.
ss_preview_place:
    push {r4, r11, lr}
    mov r4, r0
    ldr r11, =ST
    ldr r0, [r11, #MODE]
    cmp r0, #1
    beq spp_on
    cmp r0, #0                   ; off because the library fits: the preview wakes it, so what it moves out comes back
    bne spp_none
    ldr r0, =PANEL
    ldr r0, [r0]
    cmp r0, #0
    beq spp_none
    ldr r0, [r0, #0x18]
    tst r0, #KILL                ; not when EXIT was held at power-on
    bne spp_none
    mov r0, #1
    str r0, [r11, #MODE]
    bl boot_pool
spp_on:
    ldr r0, =PATPTR
    ldr r0, [r0]
    cmp r0, #0
    beq spp_none
    add r0, r0, #0x800
    add r0, r0, #0xc
    add r1, r11, #PROT
    bl parts16
    add r1, r11, #PROT + 32
    mvn r0, #0
    mov r2, #16
spp_target:
    strh r0, [r1]
    add r1, r1, #2
    subs r2, r2, #1
    bne spp_target
    mov r0, #2
    str r0, [r11, #PV_WORD]
    mov r0, r4
    bl place
    mov r1, #0
    str r1, [r11, #PV_WORD]
    pop {r4, r11, pc}
spp_none:
    mov r0, #0
    pop {r4, r11, pc}


; Only a screen without a window that touches no sample, in a sequencer state, may use the swap buffers or DSP allocator.
swap_ok:
    push {r4, lr}
    ldr r0, =ST
    ldr r0, [r0, #PV_WORD]
    cmp r0, #2
    beq so_yes
    bl screen_free
    cmp r0, #0
    beq so_no
    bl TRANSPORT
    cmp r0, #0
    beq so_no
    ldr r1, [r0, #0x308]
    cmp r1, #5
    bhi so_no
    ldrb r0, [r0, #0x312]
    cmp r0, #0
    bne so_flag
so_yes:
    mov r0, #1
    pop {r4, pc}
so_no:
    mov r0, #0
    pop {r4, pc}

.pool

.org CODE2
; ------------------------------------------------------------- command task: the step
; Replaces mov r3, #1 at the dispatch of the command runner (r0 the runner, r1 the event, +4 its command number).
ss_cmd:
    ldrb r12, [r1, #4]
    cmp r12, #MSG
    beq ss_save_step
    mov r3, #1
    b 0xC002D688

ss_step:
    push {r3-r11, lr}
    mov r10, #0
    ldr r11, =ST
    mov r0, #0
    str r0, [r11, #POSTED]
    ldr r0, [r11, #MODE]
    cmp r0, #1
    bne st_ret
    ldr r1, =0xc06a289c
    ldr r1, [r1]
    str r1, [r11, #INSTEP_TASK]
    str r0, [r11, #INSTEP]
    ldr r0, [r11, #TSTATE]
    cmp r0, #1
    movhi r0, #2
    strhi r0, [r11, #MODE]
    bhi st_ret
    bl swap_ok
    cmp r0, #0
    bne st_context
    bl pause_jobs
    b st_ret
st_context:
    mov r0, #FILE_READ
    bl owner_acquire
    cmp r0, #0
    bne st_ret
    mov r10, r1
    bl PLAYER
    ldr r0, [r0, #0x318]
    ldr r1, [r11, #LASTRUN]
    cmp r0, r1
    beq st_same
    str r0, [r11, #LASTRUN]
    ldr r1, [r11, #REQ]
    cmp r1, r0
    mvneq r1, #0
    streq r1, [r11, #REQ]
    bl clear_failed
    ldr r0, [r11, #PFULL]
    cmp r0, #0
    blne cache_reset
    mov r0, #0
    str r0, [r11, #PFULL]
st_same:
    ldr r0, =TIMER
    ldr r0, [r0, #0x10]
    str r0, [r11, #T0]
st_loop:
    bl cmd_waiting
    cmp r0, #0
    bne st_ret
    ldr r0, [r11, #MODE]
    cmp r0, #1
    bne st_ret
    bl swap_ok
    cmp r0, #0
    bne st_work
    bl pause_jobs
    b st_ret
st_work:
    ldr r0, [r11, #J_STATE]
    cmp r0, #1
    beq st_chunk
    bl bld_pick
    cmp r0, #0
    beq st_ret
    b st_budget
st_chunk:
    bl chunk
    cmp r0, #2
    beq st_ret
st_budget:
    bl step_spent
    cmp r0, #0
    beq st_loop
st_ret:
    cmp r10, #0
    beq st_leave
    ldr r0, [r11, #MODE]
    cmp r0, #2
    moveq r0, r10
    bleq owner_uncertain
    mov r0, r10
    bl owner_release
    cmp r0, #0
    movne r0, #2
    strne r0, [r11, #MODE]
st_leave:
    mov r1, #0
    str r1, [r11, #INSTEP]
    str r1, [r11, #INSTEP_TASK]
    pop {r3-r11, pc}

; r0 = an earlier reading of timer 3: ticks since then.
since:
    ldr r1, =TIMER
    ldr r2, [r1, #0x10]
    subs r0, r2, r0
    ldrmi r3, [r1, #0x18]
    addmi r0, r0, r3
    addmi r0, r0, #1
    bx lr

; Starts the next job: first what the live pattern misses, then what the target misses, then, while the cache may fill,
; the samples of the chain target and the two neighbours. r0 = 0 when there is nothing to do.
pick:
    push {r4-r8, lr}
    ldr r0, =PATPTR
    ldr r0, [r0]
    cmp r0, #0
    beq pk_none
    add r0, r0, #0x800
    add r0, r0, #0xc
    add r1, r11, #PROT
    bl parts16
    bl target
    mov r5, r0
    add r1, r11, #PROT + 32
    cmp r5, #250
    ldrlo r0, =BANK + 0x808
    addlo r0, r0, r5, lsl #14
    blo pk_tparts
    mvn r0, #0
    mov r2, #16
pk_none16:
    strh r0, [r1]
    add r1, r1, #2
    subs r2, r2, #1
    bne pk_none16
    b pk_scan0
pk_tparts:
    bl parts16
pk_scan0:
    add r6, r11, #PROT
    mov r7, #32
pk_scan:
    ldrh r0, [r6]
    bl needs
    cmp r0, #0
    bne pk_install
pk_skip:
    add r6, r6, #2
    subs r7, r7, #1
    bne pk_scan
    bl bld_scanned
    cmp r0, #0
    bne pk_none
    bl fill_ok
    cmp r0, #0
    beq pk_none
    ldr r0, =PATPTR
    ldr r0, [r0]
    ldr r1, =0x3B04
    ldrh r0, [r0, r1]
    sub r0, r0, #1
    bl prefetch
    cmp r0, #0
    bne pk_done
    ldr r4, [r11, #LASTRUN]
    add r0, r4, #1
    cmp r0, #250
    movhs r0, #0
    bl prefetch
    cmp r0, #0
    bne pk_done
    subs r0, r4, #1
    movmi r0, #249
    bl prefetch
    cmp r0, #0
    bne pk_done
pk_none:
    mov r0, #0
    pop {r4-r8, pc}
pk_install:
    bl pick_install
    cmp r1, #1
    beq pk_skip
    pop {r4-r8, pc}
pk_done:
    mov r0, #1
    pop {r4-r8, pc}

; r0 = pattern: starts reading the first of its samples the cache should hold. r0 = 1 when a job started or failed.
prefetch:
    push {r4, r5, r6, lr}
    cmp r0, #250
    bhs pf_none
    ldr r4, =BANK + 0x808
    add r4, r4, r0, lsl #14
    mov r5, #16
pf_part:
    ldrh r6, [r4]
    mov r0, r6
    bl needs
    cmp r0, #0
    beq pf_next
    mov r0, r6
    bl cached
    cmp r0, #0
    bne pf_next
    mov r0, r6
    bl start_prepare
    mov r0, #1
    pop {r4, r5, r6, pc}
pf_next:
    add r4, r4, #0x330
    subs r5, r5, #1
    bne pf_part
pf_none:
    mov r0, #0
    pop {r4, r5, r6, pc}

; The pattern that comes next: one the switch refused, else the chosen one, else the chain target of the live pattern; -1 none.
target:
    push {r4, lr}
    ldr r0, [r11, #REQ]
    cmp r0, #250
    blo tg_out
    bl PSEL
    ldrb r1, [r0, #0x341]
    cmp r1, #0
    ldrne r0, [r0, #0x318]
    bne tg_check
    ldr r0, =PATPTR
    ldr r0, [r0]
    cmp r0, #0
    beq tg_none
    ldr r1, =0x3B04
    ldrh r0, [r0, r1]
    sub r0, r0, #1
tg_check:
    cmp r0, #250
    blo tg_out
tg_none:
    mvn r0, #0
tg_out:
    pop {r4, pc}

; 1 when the cache may be filled: a PLAY session that nothing dropped.
fill_ok:
    push {r4, lr}
    ldr r0, [r11, #SESSION]
    cmp r0, #1
    bne fk_no
    bl swap_ok
    cmp r0, #0
    beq fk_no
    bl TRANSPORT
    ldr r0, [r0, #0x308]
    cmp r0, #1
    bne fk_no
    mov r0, #1
    pop {r4, pc}
fk_no:
    mov r0, #0
    pop {r4, pc}

job_ok:
    ldr r0, [r11, #J_STATE]
    cmp r0, #1
    movne r0, #0
    bxne lr
    push {r4, lr}
    bl swap_ok
    cmp r0, #0
    bleq pause_jobs
    pop {r4, pc}

pause_jobs:
    ldr r0, [r11, #J_STATE]
    ldr r1, [r11, #J_STAGED]
    orr r0, r0, r1
    ldr r1, [r11, #SESSION]
    orr r0, r0, r1
    ldr r1, [r11, #CFILL]
    orrs r0, r0, r1
    ldrne r0, [r11, #GEN]
    addne r0, r0, #1
    strne r0, [r11, #GEN]
    mov r0, #0
    str r0, [r11, #J_STATE]
    str r0, [r11, #J_STAGED]
    str r0, [r11, #SESSION]
    str r0, [r11, #CFILL]
    bx lr

; r0 = the first part's sample in a pattern block, r1 = 16 half words to fill.
parts16:
    mov r2, #16
p16:
    ldrh r3, [r0]
    strh r3, [r1]
    add r0, r0, #0x330
    add r1, r1, #2
    subs r2, r2, #1
    bne p16
    bx lr

; r0 = slot: 1 when the cache holds it in this generation.
cached:
    ldr r1, =DIR
    add r1, r1, r0, lsl #4
    ldr r2, [r1]
    cmp r2, #0
    beq ca_no
    ldr r2, [r1, #12]
    ldr r3, [r11, #GEN]
    cmp r2, r3
    moveq r0, #1
    bxeq lr
ca_no:
    mov r0, #0
    bx lr

clear_failed:
    add r0, r11, #FAILED
    mov r1, #0
    mov r2, #32
cf_loop:
    str r1, [r0], #4
    subs r2, r2, #1
    bne cf_loop
    bx lr

; r0 = slot
set_failed:
    add r1, r11, #FAILED
    mov r2, r0, lsr #5
    ldr r3, [r1, r2, lsl #2]
    and r0, r0, #31
    mov r12, #1
    orr r3, r3, r12, lsl r0
    str r3, [r1, r2, lsl #2]
    bx lr

cache_reset:
    ldr r0, =DIR
    add r1, r0, #16000
    mov r2, #0
cr_loop:
    str r2, [r0], #16
    cmp r0, r1
    blo cr_loop
    ldr r0, =ARENA_U
    str r0, [r11, #CPTR]
    ldr r0, [r11, #GEN]
    str r0, [r11, #CGEN]
    bx lr

; r0 dst, r1 src, r2 bytes (a multiple of 32). Each write shares the generation check's IRQ mask.
copy32:
    push {r4-r10, lr}
c32:
    .word 0xE10FE000
    orr r3, lr, #0x80
    .word 0xE121F003
    ldr r3, [r11, #J_GEN]
    ldr r4, [r11, #GEN]
    cmp r3, r4
    bne c32_stale
    ldmia r1!, {r3-r10}
    stmia r0!, {r3-r10}
    .word 0xE121F00E
    subs r2, r2, #32
    bne c32
    pop {r4-r10, pc}
c32_stale:
    .word 0xE121F00E
    pop {r4-r10, pc}

; r0 buffer, r1 bytes (a multiple of 4): r0 = their sum as words.
sum32:
    mov r2, #0
s32:
    ldr r3, [r0], #4
    add r2, r2, r3
    subs r1, r1, #4
    bne s32
    mov r0, r2
    bx lr
.pool

; ------------------------------------------------------------- the card
; r11 state. FILE is 0 when closed, 1 when open, 2 until an uncertain close succeeds.
close_reader:
    push {r4, lr}
    ldr r0, [r11, #FILE]
    cmp r0, #1
    cmpne r0, #2
    bne cr_closed
    mov r0, #2
    str r0, [r11, #FILE]
    mvn r0, #0
    str r0, [r11, #FILEGEN]
    ldr r0, =FIL
    bl F_CLOSE
    cmp r0, #0
    ; 9 FR_INVALID_OBJECT: the card was pulled and put back, the handle can never close.
    cmpne r0, #9
    movne r0, #1
    popne {r4, pc}
cr_closed:
    mov r0, #0
    str r0, [r11, #FILE]
    mvn r1, #0
    str r1, [r11, #FILEGEN]
    pop {r4, pc}
.pool

; Opens the file again when nothing is open or the cache generation moved on (the file may have changed), and reads its
; header. r0 = 0 when it is open.
ensure_file:
    push {r4, lr}
    mov r0, r10
    bl owner_readable
    cmp r0, #0
    movne r0, #1
    popne {r4, pc}
    ldr r4, [r11, #GEN]
    ldr r0, [r11, #FILE]
    cmp r0, #1
    bne ef_close
    ldr r0, [r11, #FILEGEN]
    cmp r0, r4
    moveq r0, #0
    popeq {r4, pc}
ef_close:
    bl close_reader
    cmp r0, #0
    bne ef_fail
ef_open:
    ldr r0, =FIL
    add r1, r11, #PATH
    mov r2, #1
    bl F_OPEN
    cmp r0, #0
    bne ef_fail
    ldr r0, =FIL
    bl anchor_for
    mov r0, #1
    str r0, [r11, #FILE]
    ldr r0, =FIL
    ldr r1, =HDR
    mov r2, #0x1000
    add r3, r11, #GOT
    bl F_READ
    cmp r0, #0
    bne ef_read_fail
    ldr r0, [r11, #GOT]
    cmp r0, #0x1000
    bne ef_read_fail
    mov r0, #1
    str r0, [r11, #FILE]
    str r4, [r11, #FILEGEN]
    ldr r1, [r11, #GEN]
    cmp r4, r1
    moveq r0, #0
    movne r0, #1
    pop {r4, pc}
ef_read_fail:
    bl close_reader
ef_fail:
    mov r0, r10
    bl owner_uncertain
    mov r0, #2
    str r0, [r11, #MODE]
    mov r0, #1
    pop {r4, pc}
.pool

; ------------------------------------------------------------- rows the user changed stay in the DSP
; A row the loader or the swap put into the DSP keeps the signature it had then. Import, sampling, resampling and a sample
; edit (WRITE or not yet) change the row or give the slot another one, so its signature no longer matches and the swap
; never evicts it until the next start. The file has no copy of such a row.

; r0 logical slot: metadata, playback points and name; zero means no physical row.
slot_sig:
    push {r4-r6, lr}
    mov r4, r0
    bl physical
    ldr r1, =SAMPLE_COUNT
    cmp r0, r1
    movhs r0, #0
    pophs {r4-r6, pc}
    mov r5, r0
    ldr r1, =0x45C
    mul r2, r0, r1
    ldr r1, =META
    add r1, r1, r2
    ldr r2, =0x45C / 4
    ldr r6, =2166136261
    ldr r12, =16777619
sg_meta:
    ldr r3, [r1], #4
    eor r6, r6, r3
    mul r6, r12, r6
    subs r2, r2, #1
    bne sg_meta
    ldr r1, =PLAYBACK
    add r1, r1, r5, lsl #4
    mov r2, #4
sg_playback:
    ldr r3, [r1], #4
    eor r6, r6, r3
    mul r6, r12, r6
    subs r2, r2, #1
    bne sg_playback
    ldr r1, =NAMES
    add r1, r1, r4, lsl #5
    mov r2, #8
sg_name:
    ldr r3, [r1], #4
    eor r6, r6, r3
    mul r6, r12, r6
    subs r2, r2, #1
    bne sg_name
    movs r0, r6
    moveq r0, #1
    pop {r4-r6, pc}

; r0 logical slot: 1 when its row is still the one the loader or the swap put there.
slot_clean:
    push {r4, lr}
    mov r4, r0
    bl slot_sig
    cmp r0, #0
    popeq {r4, pc}
    ldr r1, =SIG
    ldr r1, [r1, r4, lsl #2]
    cmp r0, r1
    movne r0, #0
    moveq r0, #1
    pop {r4, pc}

; Replaces the bl f_open of EXPORT ALL SAMPLE (mode create and write). While the swap is on or failed, the DSP holds only
; part of the collection: the firmware's own loop would cut it down to that. With the swap on, export_list copies the
; collection's file instead; failed, the export is refused before the file is touched (export_refuse).
ss_export_open:
    ldr r12, =ST
    ldr r12, [r12, #MODE]
    cmp r12, #1
    beq export_list
    cmp r12, #2
    bne F_OPEN
    b export_refuse
.pool

.org CODE3
; r0 = slot: the firmware's parser reads its metadata into DESC and stops before the slot or the DSP change; the file is
; then at the slot's audio. r0 = 0 when it went through.
parse:
    push {r4, lr}
    mov r4, r0
    bl ensure_file
    cmp r0, #0
    bne pa_fail
    mov r0, r4
    bl slot_seek
    cmp r0, #0
    bne pa_card_fail
    mov r0, #1
    str r0, [r11, #PREP]
    ldr r0, =FIL
    ldr r1, =DESC
    mvn r2, #0
    mov r3, #0
    bl PARSER
    mov r1, #0
    str r1, [r11, #PREP]
    cmp r0, #0x7e
    bne pa_fail
    ldr r0, [r11, #P_LEN]
    cmp r0, #0
    beq pa_fail
    ldr r0, =DESC
    ldrh r0, [r0]
    cmp r0, r4
    bne pa_fail
    mov r0, #0
    pop {r4, pc}
pa_card_fail:
    bl card_retry
    cmp r0, #0
    movne r0, #2
    popne {r4, pc}
    mov r0, #2
    str r0, [r11, #MODE]
pa_fail:
    mov r0, #1
    pop {r4, pc}

; r0 slot: starts a DSP copy from RAM or card. Returns 0 for a deferred attempt, 1 for a started job or bad source.
start_install:
    push {r4-r8, lr}
    mov r4, r0
    ldr r1, [r11, #GEN]
    str r1, [r11, #J_GEN]
    bl protection_resume
    cmp r0, #0
    popeq {r4-r8, pc}
    mov r0, r4
    bl cached
    cmp r0, #0
    beq si_card
    ldr r0, =DIR
    add r0, r0, r4, lsl #4
    ldr r6, [r0]
    ldr r7, [r0, #4]
    mov r8, #1
    mov r0, #16
    str r0, [r11, #P_BITS]
    b si_place
si_card:
    mov r0, r4
    bl parse
    ldr r1, [r11, #J_GEN]
    ldr r2, [r11, #GEN]
    cmp r1, r2
    movne r0, #0
    popne {r4-r8, pc}
    cmp r0, #2
    moveq r0, #0
    popeq {r4-r8, pc}
    cmp r0, #0
    bne si_fail
    ldr r7, [r11, #P_LEN]
    mov r6, #0
    mov r8, #0
si_place:
    mov r0, r7
    bl pcm_size
    cmp r0, #0
    beq si_fail
    bl place_install
    mov r5, r1
    ldr r1, [r11, #J_GEN]
    ldr r2, [r11, #GEN]
    cmp r1, r2
    movne r0, #0
    popne {r4-r8, pc}
    cmp r0, #0
    beq si_wait
    .word 0xE10FC000
    orr r2, r12, #0x80
    .word 0xE121F002
    push {r0, r5, r12, lr}
    mov r0, r4
    mov r1, r5
    bl allocation_ok
    cmp r0, #0
    beq si_reserve_stop
    ldr r0, [sp]
    add r1, r7, #31
    bic r1, r1, #31
    add r1, r0, r1
    ldr r2, =CURSOR
    ldr r3, [r2]
    cmp r1, r3
    strhi r1, [r2]
    str r0, [r11, #J_BASE]
    pop {r0, r5, r12, lr}
    .word 0xE121F00C
    mov r0, #0
    str r0, [r11, #J_DST]
    b job_common
si_reserve_stop:
    pop {r0, r5, r12, lr}
    .word 0xE121F00C
    mov r0, #0
    b si_wait
si_fail:
    mov r0, r4
    bl set_failed
    mov r0, #1
si_wait:
    pop {r4-r8, pc}

; r0 = slot: starts reading it from the card into the cache.
start_prepare:
    push {r4-r8, lr}
    mov r4, r0
    ldr r1, [r11, #GEN]
    str r1, [r11, #J_GEN]
    bl parse
    ldr r1, [r11, #J_GEN]
    ldr r2, [r11, #GEN]
    cmp r1, r2
    popne {r4-r8, pc}
    cmp r0, #2
    popeq {r4-r8, pc}
    cmp r0, #0
    bne sp_fail
    ldr r7, [r11, #P_LEN]
    mov r0, r7
    bl pcm_size
    cmp r0, #0
    beq sp_fail
    add r5, r0, #0x4A0
    ldr r0, [r11, #CGEN]
    ldr r1, [r11, #GEN]
    cmp r0, r1
    beq sp_have
    bl cache_reset
sp_have:
    ldr r6, [r11, #CPTR]
    ldr r0, =ARENA_U
    cmp r6, r0
    blo sp_lower
    bl bld_arena_end
    cmp r6, r1
    bhi sp_fail
    add r2, r6, r5
    cmp r2, r1
    bls sp_ok
    ldr r6, =ARENA_L
sp_lower:
    ldr r0, =ARENA_L
    cmp r6, r0
    blo sp_fail
    ldr r1, =ARENA_L_END
    add r2, r6, r5
    cmp r2, r1
    bls sp_ok
    mov r0, #1
    str r0, [r11, #PFULL]
    pop {r4-r8, pc}
sp_ok:
    ldr r0, [r11, #J_GEN]
    ldr r1, [r11, #GEN]
    cmp r0, r1
    movne r0, #0
    popne {r4-r8, pc}
    str r6, [r11, #CPTR]
    mov r0, r6
    ldr r1, =DESC
    mov r2, #0x4A0
    bl copy32
    mov r8, #0
    mov r0, #1
    str r0, [r11, #J_DST]
    str r6, [r11, #J_BASE]
    ldr r5, =PROTECTION_REV
    ldr r5, [r5]
    b job_common
sp_fail:
    mov r0, r4
    bl set_failed
    pop {r4-r8, pc}

; r4 slot, r6 cache entry (source or target), r7 PCM bytes, r8 source (0 card, 1 cache); returns for the two starters.
job_common:
    ldr r0, [r11, #J_GEN]
    ldr r1, [r11, #GEN]
    cmp r0, r1
    movne r0, #0
    popne {r4-r8, pc}
    str r4, [r11, #J_SLOT]
    str r8, [r11, #J_SRC]
    str r6, [r11, #J_ENTRY]
    str r7, [r11, #J_LEN]
    ldr r0, [r11, #P_BITS]
    str r0, [r11, #J_BITS]
    mov r0, #0
    str r0, [r11, #J_DONE]
    str r0, [r11, #J_STAGED]
    str r0, [r11, #J_TICKS]
    ldr r0, [r11, #J_DST]
    cmp r0, #1
    bne jc_zero
    ldr r0, =DESC
    mov r1, #0x4A0
    bl sum32
    b jc_sum
jc_zero:
    mov r0, #0
jc_sum:
    str r0, [r11, #J_SUM]
    mov r0, r5
    bl job_activate
    pop {r4-r8, pc}

; One chunk of the running job. r0 = 0 go on, 1 the job ended, 2 stop this step (the port is busy, or a fault).
chunk:
    push {r4-r10, lr}
    ldr r0, [r11, #J_GEN]
    ldr r1, [r11, #GEN]
    cmp r0, r1
    bne ck_end
    ldr r0, =TIMER
    ldr r9, [r0, #0x10]
    ldr r4, [r11, #J_LEN]
    ldr r5, [r11, #J_DONE]
    sub r6, r4, r5
    bl unit_size
    cmp r6, r0
    movhi r6, r0
    ldr r0, [r11, #J_STAGED]
    cmp r0, #0
    movne r6, r0
    add r7, r6, #31
    bic r7, r7, #31
    cmp r0, #0
    bne ck_out
    ldr r0, [r11, #J_SRC]
    cmp r0, #1
    beq ck_cache
    ldr r0, [r11, #J_BITS]
    cmp r0, #24
    moveq r2, r6, lsr #1
    addeq r2, r2, r6
    movne r2, r6
    mov r8, r2
    ldr r0, =FIL
    ldr r1, =STAGE
    add r3, r11, #GOT
    bl F_READ
    cmp r0, #0
    bne ck_card_fail
    ldr r0, [r11, #GOT]
    cmp r0, r8
    bne ck_card_fail
    ldr r0, [r11, #J_BITS]
    cmp r0, #24
    bne ck_pad
    ldr r0, =STAGE
    mov r1, r0
    mov r2, r6, lsr #1
ck_conv:
    ldrb r3, [r1, #1]
    ldrb r12, [r1, #2]
    strb r3, [r0], #1
    strb r12, [r0], #1
    add r1, r1, #3
    subs r2, r2, #1
    bne ck_conv
ck_pad:
    ldr r0, =STAGE
    add r1, r0, r6
    add r2, r0, r7
    mov r3, #0
ck_zero:
    cmp r1, r2
    strblo r3, [r1], #1
    blo ck_zero
    b ck_sum
ck_cache:
    ldr r1, [r11, #J_ENTRY]
    add r1, r1, #0x4A0
    add r1, r1, r5
    ldr r0, =STAGE
    mov r2, r7
    bl copy32
ck_sum:
    ldr r0, =STAGE
    mov r1, r7
    bl sum32
    ldr r1, [r11, #J_SUM]
    add r1, r1, r0
    str r1, [r11, #J_SUM]
    str r6, [r11, #J_STAGED]
ck_out:
    ldr r0, [r11, #J_GEN]
    ldr r1, [r11, #GEN]
    cmp r0, r1
    bne ck_end
    bl job_ok
    cmp r0, #0
    beq ck_defer
    ldr r0, [r11, #J_DST]
    cmp r0, #1
    beq ck_tocache
    mov r0, #1
    ldr r1, =STAGE
    ldr r2, [r11, #J_BASE]
    add r2, r2, r5
    mov r3, r7, lsr #1
    bl transfer
    cmp r0, #STALE
    beq ck_end
    cmp r0, #BUSY
    moveq r0, #2
    popeq {r4-r10, pc}
    cmp r0, #0
    beq ck_moved
    mov r0, #2
    str r0, [r11, #MODE]
    mov r0, #0
    str r0, [r11, #J_STATE]
    mov r0, #2
    pop {r4-r10, pc}
ck_tocache:
    ldr r0, [r11, #J_BASE]
    add r0, r0, #0x4A0
    add r0, r0, r5
    ldr r1, =STAGE
    mov r2, r7
    bl copy32
ck_moved:
    ldr r0, [r11, #J_GEN]
    ldr r1, [r11, #GEN]
    cmp r0, r1
    bne ck_end
    bl job_ok
    cmp r0, #0
    beq ck_defer
    add r5, r5, r6
    str r5, [r11, #J_DONE]
    mov r0, #0
    str r0, [r11, #J_STAGED]
    mov r0, r9
    bl since
    ldr r1, [r11, #J_TICKS]
    add r1, r1, r0
    str r1, [r11, #J_TICKS]
    cmp r5, r4
    movlo r0, #0
    poplo {r4-r10, pc}
    ldr r6, [r11, #J_SLOT]
    ldr r0, [r11, #J_DST]
    cmp r0, #1
    bne ck_enter
    ldr r0, =DIR
    add r0, r0, r6, lsl #4
    ldr r1, [r11, #J_BASE]
    ldr r2, [r11, #J_SUM]
    ldr r3, [r11, #J_GEN]
    str r1, [r0]
    str r4, [r0, #4]
    str r2, [r0, #8]
    str r3, [r0, #12]
    add r4, r4, #31
    bic r4, r4, #31
    add r1, r1, r4
    add r1, r1, #0x4A0
    str r1, [r11, #CPTR]
    mov r0, #1
    str r0, [r11, #CFILL]
    ldr r0, =AUX
    mov r1, #0
    str r1, [r0, #A_RETRY]
    b ck_end
ck_enter:
    ldr r0, [r11, #J_SRC]
    cmp r0, #1
    bne ck_desc_card
ck_desc_cache:
    ldr r1, [r11, #J_ENTRY]
    b ck_desc
ck_desc_card:
    ldr r1, =DESC
ck_desc:
    ldr r0, =DESC2
    mov r2, #0x4A0
    bl copy32
    ldr r0, [r11, #J_GEN]
    ldr r1, [r11, #GEN]
    cmp r0, r1
    bne ck_end
    ldr r0, [r11, #J_SRC]
    cmp r0, #1
    bne ck_publish
    ldr r0, =DESC2
    mov r1, #0x4A0
    bl sum32
    ldr r1, [r11, #J_SUM]
    add r0, r0, r1
    ldr r1, =DIR
    add r1, r1, r6, lsl #4
    ldr r1, [r1, #8]
    cmp r0, r1
    bne ck_cache_bad
ck_publish:
    bl publish
    mov r7, r1
    cmp r0, #1
    beq ck_end
    cmp r0, #2
    beq ck_defer
    bhi ck_fail
    mov r0, r6
    bl resident
    cmp r0, #0
    beq ck_fail
    mov r0, r6
    bl STORED
    ldr r0, =AUX
    mov r1, #0
    str r1, [r0, #A_RETRY]
    mov r0, r6
    mov r1, r7
    bl apply_ready_parts
    cmp r0, #0
    beq ck_end
    ldr r0, [r11, #STAT_COUNT]
    add r0, r0, #1
    str r0, [r11, #STAT_COUNT]
    str r4, [r11, #STAT_BYTES]
    ldr r0, [r11, #J_TICKS]
    str r0, [r11, #STAT_TICKS]
    ldr r0, [r11, #J_SRC]
    str r0, [r11, #STAT_SRC]
    b ck_end
ck_cache_bad:
    ldr r0, [r11, #GEN]
    add r0, r0, #1
    str r0, [r11, #GEN]
    mov r0, #0
    str r0, [r11, #SESSION]
    str r0, [r11, #CFILL]
    b ck_end
ck_defer:
    mov r0, #2
    pop {r4-r10, pc}
ck_card_fail:
    bl card_retry
    cmp r0, #0
    bne ck_end
    mov r0, #2
    str r0, [r11, #MODE]
ck_fail:
    ldr r0, [r11, #J_SLOT]
    bl set_failed
ck_end:
    mov r0, #0
    str r0, [r11, #J_STATE]
    mov r0, #1
    pop {r4-r10, pc}
.pool
"""


PUBLISH = r"""
; On success: r1 recovery token, r2 size, r3 previous mode with bit 2 set if absent.
catalogue_begin:
    mov r0, #0
    b cat_begin_enter
catalogue_begin_import:
    mov r0, #1
cat_begin_enter:
    push {r3-r8, r11, lr}
    mov r8, r0
    ldr r11, =ST
    ldr r0, [r11, #MODE]
    cmp r0, #2
    bhi cat_refuse
    ldr r0, [r11, #TSTATE]
    cmp r0, #0
    bne cat_refuse
    ldr r0, =NATIVE_SCOPE
    ldr r0, [r0]
    cmn r0, #1
    beq cat_refuse
    ldr r0, [r11, #GEN]
    cmn r0, #1
    beq cat_refuse
    ldrb r0, [r11, #PATH]
    cmp r0, #0
    cmpne r0, #255
    beq cat_refuse
    mov r0, #FILE_RECOVER
    bl owner_acquire
    cmp r0, #0
    bne cat_refuse
    mov r4, r1
    ldr r7, [r11, #MODE]
    mov r0, #2
    str r0, [r11, #MODE]
    ldr r0, [r11, #GEN]
    cmn r0, #1
    beq cat_uncertain
    add r0, r0, #1
    str r0, [r11, #GEN]
    mov r0, #0
    str r0, [r11, #J_STATE]
    str r0, [r11, #J_STAGED]
    str r0, [r11, #SESSION]
    str r0, [r11, #CFILL]
    mvn r0, #0
    str r0, [r11, #REQ]
    bl cache_reset
    bl clear_failed
    bl close_reader
    cmp r0, #0
    bne cat_uncertain
    mov r0, r8
    bl catalogue_read
    cmp r0, #0
    bne cat_uncertain
    mov r2, r1
    mov r0, #0
    mov r1, r4
    mov r3, r7
    cmp r2, #0
    orreq r3, r3, #4
    add sp, sp, #4
    pop {r4-r8, r11, pc}

; r0 token, r1 status. Native import also passes the previously empty slot (or -1) and r3 from begin.
catalogue_end_update:
    orr r3, r3, #8
    b cat_end_enter
catalogue_end:
    mvn r3, #0
catalogue_end_import:
cat_end_enter:
    push {r3-r8, r11, lr}
    mov r7, r2
    mov r8, r3
    mov r4, r0
    mov r5, r1
    ldr r11, =ST
    bl owner_check_recovery
    cmp r0, #0
    bne cat_refuse
    bl close_reader
    cmp r0, #0
    bne cat_uncertain
    bl clear_failed
    mov r0, #0
    cmn r8, #1
    beq cat_end_read
    tst r8, #4
    movne r0, #2
cat_end_read:
    bl catalogue_read
    cmp r0, #0
    bne cat_uncertain
    mov r6, r1
    mov r0, r4
    bl owner_resolve
    cmp r0, #0
    bne cat_uncertain
    ldr r0, [r11, #TSTATE]
    cmp r0, #1
    movhi r5, #4
    movhi r0, #2
    bhi cat_mode
    cmn r8, #1
    bne cat_import_mode
    mov r0, #1
cat_mode:
    str r0, [r11, #MODE]
    mov r0, r4
    bl owner_release
    cmp r0, #0
    movne r5, #4
    movne r0, #2
    strne r0, [r11, #MODE]
    mov r0, r5
    mov r1, #0
    mov r2, r6
    pop {r3-r8, r11, pc}
cat_uncertain:
    mov r0, #2
    str r0, [r11, #MODE]
    mov r0, r4
    bl owner_uncertain
    mov r0, r4
    bl owner_release
cat_refuse:
    mov r0, #4
    mov r1, #0
    pop {r3-r8, r11, pc}
.pool

; r0: 0 full catalogue, 1 index only, 2 full with absence allowed. Both 1 and 2 accept a missing file or folder.
catalogue_read:
    push {r4-r6, lr}
    mov r6, r0
    add r0, r11, #PATH
    bl store_recover
    cmp r0, #0
    bne cat_read_bad
    ldr r0, =FIL
    add r1, r11, #PATH
    mov r2, #1
    bl F_OPEN
    cmp r0, #4
    cmpne r0, #5
    bne cat_read_opened
    cmp r6, #0
    bne cat_read_absent
cat_read_opened:
    cmp r0, #0
    bne cat_read_bad
    mov r0, #1
    str r0, [r11, #FILE]
    ldr r0, =FIL
    ldr r5, [r0, #12]
    ldr r1, =HDR
    mov r2, #4096
    add r3, r11, #GOT
    bl F_READ
    mov r4, r0
    cmp r4, #0
    bne cat_read_close
    ldr r0, [r11, #GOT]
    cmp r0, #4096
    movne r4, #1
    bne cat_read_close
    ldr r0, =HDR
    mov r1, r5
    bl store_header_valid
    mov r4, r0
    cmp r4, #0
    bne cat_read_close
    cmp r6, #1
    beq cat_read_close
    ldr r0, =FIL
    bl names_read
    mov r4, r0
cat_read_close:
    bl close_reader
    orrs r0, r0, r4
    movne r0, #1
    mov r1, r5
    pop {r4-r6, pc}
cat_read_absent:
    ldr r2, =HDR
    mov r0, #0
    mov r1, #1024
cat_zero_index:
    str r0, [r2], #4
    subs r1, r1, #1
    bne cat_zero_index
    mov r1, #0
    pop {r4-r6, pc}
cat_read_bad:
    mov r0, #1
    mov r1, #0
    pop {r4-r6, pc}
.pool

; r11 state. Returns 0 committed, 1 stale, 2 paused, 3 native refusal.
publish:
    push {r4-r6, lr}
    .word 0xE10F4000
    orr r0, r4, #0x80
    .word 0xE121F000
    ldr r0, [r11, #J_GEN]
    ldr r1, [r11, #GEN]
    cmp r0, r1
    movne r0, #1
    bne pub_out
    bl job_ok
    cmp r0, #0
    moveq r0, #2
    beq pub_out
    ldr r2, =CURSOR
    ldr r5, [r2]
    ldr r0, [r11, #J_BASE]
    str r0, [r2]
    ldr r0, =DESC2
    bl RESERVE
pub_reserved:
    mov r6, r0
    ldr r1, =PROTECTION_REV
    ldr r1, [r1]
    ldr r2, =CURSOR
    ldr r3, [r2]
    cmp r5, r3
    strhi r5, [r2]
    cmp r6, #0
    moveq r0, #3
    movne r0, #0
pub_out:
    .word 0xE121F004
    pop {r4-r6, pc}
.pool
"""


PLACEMENT = r'''
; r0 = DSP bytes (a multiple of 32): a free place in the user bank, after moving out samples that neither the live pattern
; nor the target use. r0 = 0 when there is none.
place:
    mov r1, #0
    mov r2, #0
; The same with r1 as fit takes it (0 the lowest place, -1 the highest) and r2 1 to pack: the place is then the one at that end
; with every evictable sample gone (room_fit_side), and what lies there moves out first. A_ROOM is 1 when there is none.
place_toward:
    push {r4-r8, lr}
    mov r4, r0
    mov r7, r1
    mov r8, r2
    mov r5, #500
    ldr r6, =PROTECTION_REV
    ldr r6, [r6]
pl_try:
    ldr r0, =PROTECTION_REV
    ldr r0, [r0]
    cmp r0, r6
    bne pl_none
    cmp r8, #1
    bne pl_fit
    bl protection_scan
    cmp r0, #0
    popeq {r4-r8, pc}
    mov r0, r4
    mov r1, r7
    bl room_fit_side
    cmp r0, #0
    beq pl_noroom
    mov r8, r0
pl_fit:
    mov r0, r4
    mov r1, r7
    bl fit
    ldr r1, =PROTECTION_REV
    ldr r1, [r1]
    cmp r1, r6
    bne pl_none
    cmp r8, #1
    bls pl_plain
    cmp r0, r8
    beq pl_found
    subs r5, r5, #1
    beq pl_none
    bl victim_at
    b pl_out
pl_plain:
    cmp r0, #0
    bne pl_found
    bl protection_scan
    cmp r0, #0
    popeq {r4-r8, pc}
    subs r5, r5, #1
    beq pl_none
    bl victim_room
pl_out:
    cmp r0, #0
    beq pl_none
    bl evict_prepared
    cmp r0, #0
    beq pl_none
    add r6, r6, #1
    b pl_try
pl_found:
    mov r1, r6
    pop {r4-r8, pc}
pl_noroom:
    ldr r1, =AUX
    mov r0, #1
    str r0, [r1, #A_ROOM]
pl_none:
    mov r0, #0
    pop {r4-r8, pc}

; r4 DSP bytes, r8 a place (r11 ST): the first slot can_evict_prepared lets go whose sample overlaps the place, 0 for none.
victim_at:
    push {r4-r7, lr}
    add r7, r8, r4
    mov r6, #0
va_slot:
    mov r0, r6
    bl can_evict_prepared
    cmp r0, #0
    beq va_next
    mov r0, r6
    bl physical
    ldr r1, =SAMPLE_COUNT
    cmp r0, r1
    bhs va_next
    ldr r1, =0x45C
    mul r2, r0, r1
    ldr r1, =META
    add r2, r2, r1
    ldmia r2, {r0, r1}
    cmp r0, r7
    bhs va_next
    add r1, r0, r1
    cmp r1, r8
    movhi r0, r6
    pophi {r4-r7, pc}
va_next:
    add r6, r6, #1
    ldr r0, =LAST_USER
    cmp r6, r0
    bls va_slot
    mov r0, #0
    pop {r4-r7, pc}

.pool
'''


FIRST_FIT = r"""
boot_pool:
    ldr r0, =CURSOR
    ldr r1, [r0]
    ldr r2, =DSP_MIN + DSP_GUARD
    cmp r1, r2
    strlo r2, [r0]
    bx lr

; r0 = DSP bytes: the lowest 32-byte aligned place in the user bank, up to its budget, that overlaps no active sample.
first_fit:
    mov r1, #0
; The same with r1 0 for the lowest such place or -1 for the highest; 0 when there is none.
fit:
    push {r4-r10, lr}
    mov r4, r0
    mov r3, r1
    ldr r5, =LIST
    mov r6, r5
    ldr r7, =META
    mov r8, #0
    ldr r10, =DSP_MIN
ff_scan:
    ldrb r0, [r7, #11]
    cmp r0, #1
    bne ff_next
    ldr r0, [r7]
    cmp r0, r10
    blo ff_next
    ldr r1, [r7, #4]
    add r1, r0, r1
    stmia r6!, {r0, r1}
ff_next:
    ldr r0, =0x45C
    add r7, r7, r0
    add r8, r8, #1
    ldr r0, =SAMPLE_COUNT
    cmp r8, r0
    blo ff_scan
ff_tail:                        ; room_fit enters here with its own list and r3 its side
    add r10, r10, #DSP_GUARD
    ldr r9, =ss_cap
    ldr r9, [r9]
    ldr r0, =CAP_DEFAULT
    cmp r9, r0
    movhi r9, r0
    add r9, r9, r10
    mvn r12, #0
    mov r7, r10
    bl ff_try
    sub r7, r9, r4
    bic r7, r7, #31
    bl ff_try
    mov r10, r5
ff_row:                         ; the candidates: behind each active sample and in front of it
    cmp r10, r6
    bhs ff_done
    ldr r7, [r10, #4]
    add r7, r7, #31
    bic r7, r7, #31
    bl ff_try
    ldr r7, [r10], #8
    subs r7, r7, r4
    bic r7, r7, #31
    blcs ff_try
    b ff_row
ff_done:
    eor r0, r12, r3
    cmn r12, #1
    moveq r0, #0
    pop {r4-r10, pc}

; r7 a candidate (r4 bytes, r5 to r6 the list, r9 the budget's end, r3 the side): r12 = r7 eor r3 when the place lies in the
; budget, overlaps no listed sample and is nearer the side than r12's. Clobbers r0-r2, r8.
ff_try:
    ldr r0, =DSP_MIN + DSP_GUARD
    cmp r7, r0
    bxlo lr
    adds r8, r7, r4
    bxcs lr
    cmp r8, r9
    bxhi lr
    eor r0, r7, r3
    cmp r0, r12
    bxhs lr
    mov r0, r5
ft_over:
    cmp r0, r6
    bhs ft_keep
    ldmia r0!, {r1, r2}
    cmp r1, r8
    bhs ft_over
    cmp r2, r7
    bls ft_over
    bx lr
ft_keep:
    eor r12, r7, r3
    bx lr

; r0 slot, r1 its DSP bytes (r11 ST) -> r0 the end to place it from (0 low, -1 high), r1 1 to pack it there (place_toward).
; A sample of the live pattern belongs to the end its loaded samples lie nearer (the low end while none is loaded), any other
; to the other end, packed: each pattern's samples stay together, and the space the live pattern frees at a switch joins the
; free space in one piece. A sample at the high end lifts Korg's DSP cursor to the budget's end, and a recording starts at that
; cursor. So while the cursor is below the budget's end and the lowest place leaves at least the sample's own size above it,
; r0 and r1 are 0: the lowest place as it is, nothing moved out, the samples of other patterns stay loaded for a switch back.
; Clobbers r2, r3, r12.
place_side:
    push {r4-r9, lr}
    mov r4, r0
    mov r9, r1
    mvn r5, #0
    mov r6, #0
    mov r7, #0
    add r8, r11, #PROT
sd_part:
    ldrh r0, [r8]
    add r8, r8, #2
    cmp r0, r4
    moveq r7, #1
    bl physical
    ldr r1, =SAMPLE_COUNT
    cmp r0, r1
    bhs sd_next
    ldr r1, =0x45C
    mul r2, r0, r1
    ldr r1, =META
    add r2, r2, r1
    ldrb r0, [r2, #11]
    cmp r0, #1
    bne sd_next
    ldr r0, [r2]
    ldr r1, =DSP_MIN
    cmp r0, r1
    blo sd_next
    cmp r0, r5
    movlo r5, r0
    ldr r1, [r2, #4]
    add r0, r0, r1
    cmp r0, r6
    movhi r6, r0
sd_next:
    add r0, r11, #PROT + 32
    cmp r8, r0
    blo sd_part
    ldr r8, =ss_cap
    ldr r8, [r8]
    ldr r1, =CAP_DEFAULT
    cmp r8, r1
    movhi r8, r1
    ldr r1, =DSP_MIN + DSP_GUARD
    add r8, r8, r1
    mov r0, #0
    cmp r6, #0
    beq sd_side
    add r1, r1, r8
    add r2, r5, r6
    cmp r2, r1
    mvnhi r0, #0
sd_side:
    cmp r7, #0
    mvneq r0, r0
    mov r4, r0
    mov r1, #1
    ldr r0, =CURSOR
    ldr r0, [r0]
    cmp r0, r8
    bhs sd_out
    mov r0, r9
    bl first_fit
    mov r1, #1
    cmp r0, #0
    beq sd_out
    add r0, r0, r9, lsl #1
    cmp r0, r8
    movls r4, #0
    movls r1, #0
sd_out:
    mov r0, r4
    pop {r4-r9, pc}
.pool
"""


IMPORT_COMPLETION = r"""
; A previously empty slot can become indexed even if closing the source failed.
cat_import_mode:
    tst r8, #8
    bne cat_update_mode
    cmp r6, #0
    beq cat_import_unchanged
    mov r0, r7
    bl indexed
    cmp r0, #0
    movne r0, #1
    bne cat_mode
cat_import_unchanged:
    cmp r5, #0
    beq cat_uncertain
    and r0, r8, #3
    b cat_mode
cat_update_mode:
    ldr r0, =ss_cap
    ldr r0, [r0]
    add r0, r0, #4096
    cmp r6, r0
    movhi r0, #1
    andls r0, r8, #3
    b cat_mode
.pool
"""


AUTOSAVE = r"""
; EXPORT ALL SAMPLE while the swap is on: the error window of the sample error patch (code ERR_OURS) gets two lines of
; ours. Without that patch the window says "Unknown Error.".
export_refuse:
    push {lr}
    ldr r0, =ERR_TITLE
    ldr r1, =ex_title
    bl ex_copy
    ldr r0, =ERR_TEXT
    ldr r1, =ex_text
    bl ex_copy
    mov r0, #EXPORT_REFUSED
    pop {pc}
ex_copy:
    ldrb r2, [r1], #1
    strb r2, [r0], #1
    cmp r2, #0
    bne ex_copy
    bx lr
ex_title:
    .asciz "Warning"
ex_text:
    .asciz "Samples Auto-Saved"
    .align 2

; Replaces EXPORT ALL SAMPLE's bl of the FatFs code mapper: export_refuse's result goes to the window as it is, and
; export_list's EXPORT_RESULT + n is the firmware's own code n, 0 for a finished export.
ss_export_code:
    cmp r0, #EXPORT_REFUSED
    moveq r0, #ERR_OURS
    subhi r0, r0, #EXPORT_RESULT
    bxhs lr
    b EXPORT_MAP

"""

EXPORT_LIST = r"""
; EXPORT ALL SAMPLE with the swap on: r0 the firmware's closed file object, r1 the path of e2sSample.all, r8 the export's
; progress (+0x19 canceled, +0x1C bytes in all, +0x20 bytes done). The swap's library is the file IMPORT SAMPLE loaded last:
; another file than e2sSample.all is copied over it, byte for byte, and is the swap's library from then on. The two are
; compared by their first cluster, since the browser spells the same path another way. The library's own file needs no
; export: every change is in it already (export_refuse), also while the card holds no library yet. A copy that fails or is canceled leaves no e2sSample.all.
export_list:
    push {r4-r11, lr}
    sub sp, sp, #12
    mov r4, r0
    mov r5, r1
    ldr r11, =ST
    mov r6, #0
    mov r2, #1
    bl F_OPEN
    cmp r0, #4
    cmpne r0, #5
    beq xl_library
    cmp r0, #0
    bne xl_out
    ldr r6, [r4, #0x10]
    mov r0, r4
    bl F_CLOSE
    cmp r0, #0
    bne xl_out
xl_library:
    mov r0, r4
    add r1, r11, #PATH
    mov r2, #1
    bl F_OPEN
    cmp r0, #0
    beq xl_opened
    cmp r0, #4
    cmpne r0, #5
    cmpeq r6, #0
    beq xl_refuse
    b xl_out
xl_opened:
    ldr r7, [r4, #12]
    ldr r9, [r4, #0x10]
    mov r0, r4
    bl F_CLOSE
    cmp r0, #0
    bne xl_out
    cmp r6, r9
    bne xl_room
xl_refuse:
    add sp, sp, #12
    pop {r4-r11, lr}
    b export_refuse
xl_room:
    mov r0, sp
    bl CARD_FREE
    cmp r0, #0
    bne xl_mapped
    ldr r0, [sp, #4]
    ldr r1, [sp]
    cmp r0, #0
    cmpeq r1, r7
    movlo r0, #CARD_FULL
    blo xl_mapped
    bl catalogue_begin
    cmp r0, #0
    movne r0, #1
    bne xl_out
    mov r6, r1
    mov r9, r3
    mov r0, r5
    bl store_recover
    movs r10, r0
    movne r10, #1
    bne xl_end
    ldr r0, =FIL
    add r1, r11, #PATH
    mov r2, #1
    bl F_OPEN
    movs r10, r0
    bne xl_end
    mov r0, r4
    mov r1, r5
    mov r2, #10
    bl F_OPEN
    movs r10, r0
    bne xl_close
    str r7, [r8, #0x1C]
    str r10, [r8, #0x20]
xl_next:
    ldrb r0, [r8, #0x19]
    cmp r0, #0
    movne r10, #EXPORT_RESULT + 1
    bne xl_written
    ldr r0, =FIL
    ldr r1, =STAGE
    mov r2, #CHUNK
    mov r3, sp
    bl F_READ
    movs r10, r0
    bne xl_written
    ldr r2, [sp]
    cmp r2, #0
    beq xl_written
    mov r0, r4
    ldr r1, =STAGE
    add r3, sp, #4
    bl F_WRITE
    movs r10, r0
    bne xl_written
    ldr r0, [sp]
    ldr r1, [sp, #4]
    cmp r0, r1
    movne r10, #EXPORT_RESULT + CARD_FULL
    bne xl_written
    ldr r1, [r8, #0x20]
    add r1, r1, r0
    str r1, [r8, #0x20]
    mov r0, r8
    bl EXPORT_PROGRESS
    b xl_next
xl_written:
    mov r0, r4
    bl F_CLOSE
    cmp r10, #0
    moveq r10, r0
    cmp r10, #0
    movne r0, r5
    blne F_UNLINK
xl_close:
    ldr r0, =FIL
    bl F_CLOSE
    cmp r10, #0
    bne xl_end
    add r1, r11, #PATH
xl_path:
    ldrb r0, [r5], #1
    strb r0, [r1], #1
    cmp r0, #0
    bne xl_path
xl_end:
    mov r0, r6
    mov r1, r10
    mov r2, r7
    mov r3, r9
    bl catalogue_end_update
    cmp r0, #0
    bne xl_out
xl_mapped:
    add r0, r0, #EXPORT_RESULT
xl_out:
    add sp, sp, #12
    pop {r4-r11, pc}
.pool
"""

NO_SAVE_ENTRY = r"""
; Playback first: a pattern switch posts its load to the command task, which runs this step too. r0 = 1 while another
; command waits in the task's ring (head and tail of 64), so the step ends and the load runs at once. Clobbers r1.
cmd_waiting:
    ldr r0, =CMD_QUEUE
    ldr r0, [r0]
    cmp r0, #0
    ldrne r0, [r0, #8]
    cmpne r0, #0
    bxeq lr
    ldr r1, [r0, #8]
    ldr r0, [r0, #12]
    sub r0, r1, r0
    ands r0, r0, #63
    movne r0, #1
    bx lr

; r0 = the DSP bytes of one unit: CHUNK_PLAY while the transport plays, so no unit holds the command task long, else CHUNK.
unit_size:
    push {r1-r3, r12, lr}
    bl TRANSPORT
    ldr r0, [r0, #0x308]
    cmp r0, #1
    moveq r0, #CHUNK_PLAY
    movne r0, #CHUNK
    pop {r1-r3, r12, pc}
.pool
no_save_clear_row:
    push {r0-r8, lr}
    mov r4, r0
    ldr r0, =AUX + A_NOSAVE_MAGIC
    ldr r0, [r0]
    ldr r1, =NO_SAVE_MAGIC
    cmp r0, r1
    bne nsc_done
    add r0, r4, #50
    bl physical_import
    mov r4, r0
    cmn r4, #1
    beq nsc_done
    mov r5, #0
    ldr r6, =AUX + A_NOSAVE
    b nsc_word
.pool
"""

NO_SAVE_SCAN = r"""
nsc_word:
    ldr r7, [r6, r5, lsl #2]
nsc_bit:
    rsbs r8, r7, #0
    beq nsc_next
    and r8, r7, r8
    bic r7, r7, r8
    .word 0xE16F1F18            ; clz r1, r8
    rsb r1, r1, #31
    add r0, r1, r5, lsl #5
    ldr r1, =LAST_USER
    cmp r0, r1
    bhi nsc_bit
    mov r8, r0
    bl physical
    cmp r0, r4
    moveq r0, r8
    bleq no_save_clear
    b nsc_bit
nsc_next:
    add r5, r5, #1
    cmp r5, #32
    blo nsc_word
nsc_done:
    pop {r0-r8, pc}
.pool
"""

STEP_BUDGET = r"""
; r0 = 1 once the running step has used its time. While the sequencer runs that is BUDGET, so one chunk goes per frame.
; Stopped, it is a whole frame: the frame's next post is then waiting when the step ends, and the steps of a load follow
; each other without the frame's pause.
step_spent:
    push {r4, lr}
    bl TRANSPORT
    ldr r0, [r0, #0x308]
    ldr r4, =BUDGET
    cmp r0, #0
    ldreq r4, =BUDGET_STOPPED
    ldr r0, [r11, #T0]
    bl since
    cmp r0, r4
    movlo r0, #0
    movhs r0, #1
    pop {r4, pc}
.pool
"""

SLOT_SEEK = r"""
; r0 = slot: seeks the file to the slot, r0 = f_lseek's result. FatFs walks the cluster chain to get there, from the file's
; start when the slot lies before the current place. ANCHOR keeps per slot the offset and the cluster a seek ended on (the
; start pass over the names fills it, names_read). While the slot still lies at that offset, the seek starts at that
; cluster: no chain walk and no FAT sector from the card.
slot_seek:
    push {r4-r6, lr}
    ldr r4, =FIL
    ldr r5, =ANCHOR
    add r5, r5, r0, lsl #3
    ldr r6, =HDR + 16
    ldr r6, [r6, r0, lsl #2]
    ldmia r5, {r2, r3}
    cmp r2, r6
    streq r6, [r4, #8]
    streq r3, [r4, #0x14]
    mov r0, r4
    mov r1, r6
    bl F_LSEEK
    cmp r0, #0
    ldreq r12, [r4, #0x14]
    stmiaeq r5, {r6, r12}
    pop {r4-r6, pc}
.pool
"""

ANCHOR_FOR = r"""
; r0 = an open file object. The table in ANCHOR holds for one file as one mount of the card sees it: the file's first
; cluster, the last cluster the mount gave out (a new or grown file moves it) and the mount's number, kept at ANCHOR_TAG.
; With another of the three the chain may be another one, and the table starts empty.
anchor_for:
    ldr r12, =ANCHOR_TAG
    ldr r1, [r0, #0x10]
    ldr r2, [r0]
    ldrh r3, [r0, #4]
    ldr r2, [r2, #0xC]
    ldr r0, [r12]
    cmp r0, r1
    ldreq r0, [r12, #4]
    cmpeq r0, r2
    ldreq r0, [r12, #8]
    cmpeq r0, r3
    bxeq lr
    stmia r12, {r1-r3}
    b anchor_empty
.pool
"""

ANCHOR_NOTE = r"""
; r12 = ANCHOR_TAG: empties the table below it.
anchor_empty:
    mov r0, #0
    sub r1, r12, #ANCHOR_TAG - ANCHOR
ae_word:
    str r0, [r1], #4
    cmp r1, r12
    blo ae_word
    bx lr

; r0 = a file object a seek has just put at slot r1: keeps the slot's offset and the cluster.
anchor_note:
    ldr r2, =HDR + 16
    ldr r2, [r2, r1, lsl #2]
    ldr r3, [r0, #0x14]
    ldr r12, =ANCHOR
    add r12, r12, r1, lsl #3
    stmia r12, {r2, r3}
    bx lr
.pool
"""

SAVE_STEP = r"""
ss_save_step:                   ; CODE2 is full: the round is in SEEK_CODE (ROUND)
    b ss_round

"""

ROUND = r"""
; A round of the swap (save step, then the step) marks the card as the command task's first. When the runtime is inside a FatFs
; call from another task (script_card_gate.s), which the command task preempted, the round is skipped: its next post comes with
; the next frame. Otherwise that call waits for the round to end. Keeps r3 to r11 like ss_step.
ss_round:
    push {r3, lr}
    ldr r12, =AUX
    ldr r3, =CMDCARD_ON
    str r3, [r12, #A_CMDCARD]
    ldr r3, [r12, #A_UICARD]
    ldr r12, =UICARD_ON
    cmp r3, r12
    beq sv_skip
    bl bld_orders
    bl save_requested
    bl ss_step
sv_free:
    ldr r12, =AUX
    mov r3, #0
    str r3, [r12, #A_CMDCARD]
    pop {r3, pc}
sv_skip:
    ldr r12, =ST
    mov r3, #0
    str r3, [r12, #POSTED]
    b sv_free

.pool
"""

AUTO_SAVE = r"""
; Every step of the swap first saves a sample WRITE on SAMPLE EDIT's added pages asked for (CATEGORY, ONE SHOT, REVERSE, DECLICK,
; TURN MONO; script_sample_edit.s:se_save_request): once SAMPLE EDIT's own snapshot is closed, and with the transport stopped.
; A save the card refuses stays requested and is tried again at the next step, also after a card error failed the swap.
save_requested:
    push {r4-r6, r10, r11, lr}
    ldr r11, =ST
    ldr r0, [r11, #MODE]
    sub r0, r0, #1
    cmp r0, #1
    bhi sr_out
    ldr r0, =0xC0345A20
    ldrb r0, [r0]
    cmp r0, #0
    bne sr_out
    ldr r0, =NI_TRANSPORT
    ldr r0, [r0]
    cmp r0, #0
    beq sr_out
    ldr r0, [r0, #0x308]
    cmp r0, #0
    cmpne r0, #12
    bne sr_out
    ldr r5, =AUX + A_SAVE
    mov r4, #0
sr_word:
    ldr r0, [r5, r4, lsl #2]
    cmp r0, #0
    bne sr_bit
    add r4, r4, #1
    cmp r4, #32
    blo sr_word
    b sr_out
sr_bit:
    rsb r1, r0, #0
    and r1, r0, r1
    .word 0xE16F1F11            ; clz r1, r1
    rsb r6, r1, #31
    add r0, r6, r4, lsl #5
    ldr r1, =LAST_USER
    cmp r0, r1
    bhi sr_clear
    ldr r1, =AUX + A_NOSAVE_MAGIC
    ldr r1, [r1]
    ldr r2, =NO_SAVE_MAGIC
    cmp r1, r2
    bne sr_resident
    ldr r1, =AUX + A_NOSAVE
    ldr r1, [r1, r4, lsl #2]
    mov r2, #1
    tst r1, r2, lsl r6
    bne sr_clear
sr_resident:
    bl resident
    cmp r0, #0
    beq sr_clear
    add r0, r6, r4, lsl #5
    bl persist_save
    cmp r0, #0
    bne sr_out
sr_clear:
    .word 0xE10FA000            ; mrs r10, cpsr
    orr r0, r10, #0x80
    .word 0xE121F000            ; msr cpsr_c, r0
    ldr r0, [r5, r4, lsl #2]
    mov r1, #1
    bic r0, r0, r1, lsl r6
    str r0, [r5, r4, lsl #2]
    .word 0xE121F00A            ; msr cpsr_c, r10
sr_out:
    pop {r4-r6, r10, r11, pc}

no_save_clear:
    push {r0-r3}
    mov r1, r0, lsr #5
    and r0, r0, #31
    ldr r2, =AUX + A_NOSAVE
    ldr r3, [r2, r1, lsl #2]
    mov r12, #1
    bic r3, r3, r12, lsl r0
    str r3, [r2, r1, lsl #2]
    pop {r0-r3}
    bx lr


.pool
"""

CARD_RETRY = r"""
; After a card seek or read error: closes the reader so the next job opens the file again. r0 = 1 while retries are left,
; 0 when the card counts as faulty. Clobbers r0-r3, r12.
card_retry:
    push {r4, lr}
    ldr r4, =AUX
    ldr r0, [r4, #A_RETRY]
    cmp r0, #CARD_RETRIES
    movhs r0, #0
    pophs {r4, pc}
    add r0, r0, #1
    str r0, [r4, #A_RETRY]
    bl close_reader
    cmp r0, #0
    moveq r0, #1
    movne r0, #0
    pop {r4, pc}
.pool
"""

LIVE_AUX = r"""
; ------------------------------------------------------------- screens: where the swap works, the lower line
; At start also the save requests, which outlive a swap that failed later, and the no-save marks.
aux_init_all:
    ldr r0, =AUX + A_SAVE
    add r1, r0, #128
    mov r2, #0
ai_save:
    str r2, [r0], #4
    cmp r0, r1
    blo ai_save
    ldr r0, =AUX + A_NOSAVE
    add r1, r0, #128
ai_nosave:
    str r2, [r0], #4
    cmp r0, r1
    blo ai_nosave
    ldr r0, =AUX + A_NOSAVE_MAGIC
    ldr r1, =NO_SAVE_MAGIC
    str r1, [r0]
aux_init:
    ldr r0, =AUX
    mvn r1, #0
    str r1, [r0, #A_BORROW]
    str r1, [r0, #A_BASE]
    str r1, [r0, #A_BLOCKED]
    mov r1, #0
    str r1, [r0, #A_SHOWN]
    str r1, [r0, #A_SCREEN]
    str r1, [r0, #A_CORNER]
    bx lr

; Per frame: the screen the BLECH menu was opened from, a work buffer borrow ends when its screen is left, the main
; screen's object goes with the main screen.
aux_track:
    ldr r0, =SCREENS
    ldr r0, [r0]
    cmp r0, #0
    bxeq lr
    ldr r1, [r0, #0x2c]
    ldr r3, =AUX
    cmp r1, #BLECH_MENU
    strne r1, [r3, #A_BASE]
    ldr r2, [r3, #A_BORROW]
    cmp r2, r1
    mvnne r2, #0
    strne r2, [r3, #A_BORROW]
    cmp r1, #MAIN
    movne r2, #0
    strne r2, [r3, #A_SCREEN]
    strne r2, [r3, #A_CORNER]
    bx lr
.pool
"""

LIVE_SCREEN = r"""
; 1 when the current screen lets the swap load: no window (sampling and every question are windows) other than the value
; window a knob opens, not a sample screen nor the BLECH menu opened from one, not the screen that borrowed the work buffer.
; The value window's first word is VALUE_WINDOW (the OSC/sample name) or VALUE_WINDOW + 0x48 (a parameter).
screen_free:
    ldr r0, =SCREENS
    ldr r0, [r0]
    cmp r0, #0
    beq sf_no
    ldr r1, [r0, #0x24]
    cmp r1, #0
    ldrne r1, [r1]
    ldrne r3, =VALUE_WINDOW
    subsne r1, r1, r3
    cmpne r1, #0x48
    bne sf_no
    ldr r0, [r0, #0x2c]
    ldr r3, =AUX
    ldr r1, [r3, #A_BORROW]
    cmp r0, r1
    beq sf_no
    cmp r0, #BLECH_MENU
    ldreq r0, [r3, #A_BASE]
    sub r1, r0, #SAMPLE_FIRST
    cmp r1, #SAMPLE_SPAN
    bls screen_sample
    mov r0, #1
    bx lr
sf_no:
    mov r0, #0
    bx lr
.pool


; r0 = pattern: r0 its distinct samples in the DSP, r1 those plus the ones the swap can still load.
pending_count:
    push {r4-r9, lr}
    mov r7, #0
    mov r8, #0
    cmp r0, #250
    bhs pc_done
    ldr r4, =BANK + 0x808
    add r4, r4, r0, lsl #14
    mov r9, r4
    mov r5, #16
pc_part:
    ldrh r6, [r4]
    mov r0, r9
pc_dup:
    cmp r0, r4
    beq pc_new
    ldrh r1, [r0]
    cmp r1, r6
    beq pc_next
    add r0, r0, #0x330
    b pc_dup
pc_new:
    mov r0, r6
    bl swap_slot
    cmp r0, #0
    beq pc_next
    mov r0, r6
    bl resident
    cmp r0, #0
    addne r7, r7, #1
    addne r8, r8, #1
    bne pc_next
    mov r0, r6
    bl loadable
    add r8, r8, r0
pc_next:
    add r4, r4, #0x330
    subs r5, r5, #1
    bne pc_part
pc_done:
    mov r0, r7
    mov r1, r8
    pop {r4-r9, pc}
.pool
"""

LIVE_LINE = r"""
; Per frame on a free screen: while a chosen pattern's samples load, the count (loaded | needed << 16) for the lower
; line, 0 otherwise. A change marks the line for drawing.
next_count:
    push {r4, r5, lr}
    mov r4, #0
    mov r5, #0
    ldr r0, =SCREENS
    ldr r0, [r0]
    ldr r0, [r0, #0x2c]
    cmp r0, #MAIN
    bne nc_set
    bl PSEL
    ldrb r1, [r0, #0x341]
    cmp r1, #0
    beq nc_live
    ldr r0, [r0, #0x318]
    bl pending_count
    cmp r0, r1
    orrlo r4, r0, r1, lsl #16
    mov r5, r4
    b nc_set
nc_live:
    bl pending_live
    cmp r0, r1
    orrlo r5, r0, r1, lsl #16
nc_set:
    ldr r3, =AUX
    ldr r0, [r3, #A_SHOWN]
    cmp r0, r4
    beq nc_corner
    str r4, [r3, #A_SHOWN]
    ldr r0, [r3, #A_SCREEN]
    cmp r0, #0
    movne r1, #1
    strbne r1, [r0, #0x14]
nc_corner:
    mov r0, r5
    pop {r4, r5, lr}
    b corner_set
.pool

; Replaces the call that draws the main screen's lower line (r0 its text, r5 the screen, the fifth argument on the
; stack): "NEXT:nnn" plus the count instead of the pattern's name while the samples load.
ss_next_text:
    push {r1-r4, lr}
    ldr r4, =AUX
    str r5, [r4, #A_SCREEN]
    ldr r1, =ST + MODE
    ldr r1, [r1]
    cmp r1, #1
    bne nt_out
    ldr r3, [r4, #A_SHOWN]
    cmp r3, #0
    beq nt_out
    ldr r1, =nt_label
    mov r2, #0
nt_match:
    ldrb r12, [r0, r2]
    ldrb lr, [r1, r2]
    cmp r12, lr
    bne nt_out
    add r2, r2, #1
    cmp r2, #5
    blo nt_match
    add r1, r4, #A_TEXT
    mov r2, #0
nt_copy:
    ldrb r12, [r0, r2]
    cmp r12, #0
    beq nt_count
    strb r12, [r1, r2]
    add r2, r2, #1
    cmp r2, #8
    blo nt_copy
nt_count:
    mov r12, #0x20
    strb r12, [r1, r2]
    add r0, r1, r2
    add r0, r0, #1
    mov r1, r3, lsl #16
    mov r1, r1, lsr #16
    bl nt_number
    mov r12, #0x2F
    strb r12, [r0], #1
    mov r1, r3, lsr #16
    bl nt_number
    mov r12, #0
    strb r12, [r0]
    add r0, r4, #A_TEXT
nt_out:
    pop {r1-r4, lr}
    b 0xC003F7D0

; r0 destination, r1 a number below 100: its digits; r0 behind them. Keeps r3.
nt_number:
    mov r2, #0
nn_tens:
    cmp r1, #10
    subhs r1, r1, #10
    addhs r2, r2, #1
    bhs nn_tens
    cmp r2, #0
    addne r2, r2, #0x30
    strbne r2, [r0], #1
    add r1, r1, #0x30
    strb r1, [r0], #1
    bx lr
nt_label:
    .ascii "NEXT:"
.align 2
.pool
"""


CORNER = r"""
; ------------------------------------------------------------- the corner counter (main screen, top left)
; Past the tempo's left, where no main screen draws anything: "loaded/needed" of the pattern that waits (NEXT:) or, with none
; waiting, of the pattern that plays, while samples of it are still to load. The frame hook draws it into the frame buffer
; through the firmware's own text calls, behind the paint and before the runtime's overlays; the lower line's font 0.

; The pattern in RAM (its block is PATPTR's + 4): -> r0 its distinct samples in the DSP, r1 those plus the ones the swap can still load.
pending_live:
    push {r4-r9, lr}
    mov r7, #0
    mov r8, #0
    ldr r4, =PATPTR
    ldr r4, [r4]
    cmp r4, #0
    beq pc_done
    add r4, r4, #0x800
    add r4, r4, #12
    mov r9, r4
    mov r5, #16
    b pc_part

; r0 = the count to show (loaded | needed << 16, 0 none). Draws when it changed, and again every few frames so a repaint of
; the screen that wiped the corner heals. aux_track forgets the count when the main screen is left.
corner_set:
    push {r4, r5, lr}
    mov r5, r0
    ldr r4, =AUX
    ldr r0, [r4, #A_CORNER]
    cmp r0, r5
    bne cs_draw
    cmp r5, #0
    beq cs_out
    ldrb r0, [r4, #A_CTEXT + 7]
    add r0, r0, #1
    strb r0, [r4, #A_CTEXT + 7]
    tst r0, #7
    bne cs_out
cs_draw:
    str r5, [r4, #A_CORNER]
    sub sp, sp, #8
    mov r0, #0
    str r0, [sp, #4]
    add r0, sp, #4
    bl 0xC003F10C
    mov r0, #0
    mov r1, #0
    mov r2, #CORNER_W
    mov r3, #CORNER_H
    bl 0xC003F55C
    cmp r5, #0
    beq cs_done
    mov r0, #0xFF
    str r0, [sp, #4]
    add r0, sp, #4
    bl 0xC003F10C
    mov r0, #0
    str r0, [sp, #4]
    add r0, sp, #4
    bl 0xC003F730
    add r0, r4, #A_CTEXT
    mov r1, r5, lsl #16
    mov r1, r1, lsr #16
    bl nt_number
    mov r1, #0x2F
    strb r1, [r0], #1
    mov r1, r5, lsr #16
    bl nt_number
    mov r1, #0
    strb r1, [r0]
    mov r0, #0
    str r0, [sp]
    add r0, r4, #A_CTEXT
    mov r1, #CORNER_X
    mov r2, #CORNER_Y
    mov r3, #0
    bl 0xC003F7D0
cs_done:
    add sp, sp, #8
cs_out:
    pop {r4, r5, pc}
.pool
"""


NO_ROOM = r"""
; ------------------------------------------------------------- no room (docs/hintergrund/sample-swap.md, "Kein Platz")
; Before place moves anything out, room_fit asks whether the bytes fit with every evictable sample gone (first_fit over the
; rows that stay, so a gap counts only when it is in one piece). If not, nothing is moved out. A sample a selection asked for
; (the SAMPLE knob, a plugin's part write) goes back to the part's own sample and the firmware's error window says "Not Enough
; Space". A target pattern that cannot fit may switch before its missing samples load.

reset_room:
    ldr r1, =AUX
    mvn r2, #0
    str r2, [r1, #A_BLOCKED]
    bx lr

; ready's missing bank part (r4): the pending target may switch after a pattern allocation ran out of room.
ready_missing:
    ldr r1, =BANK
    sub r1, r4, r1
    mov r1, r1, lsr #14
    ldr r2, =AUX
    ldr r2, [r2, #A_BLOCKED]
    cmp r1, r2
    moveq r0, #1
    movne r0, #0
    pop {r4-r6, pc}

; -> r0 the A_ASKED bits, 0 without ASKED_MAGIC. Clobbers r1.
asked_bits:
    ldr r1, =AUX
    ldr r0, [r1, #A_ASKED]
    mov r1, r0, lsr #16
    cmp r1, #ASKED_MAGIC
    movne r0, #0
    bxne lr
    mov r0, r0, lsl #16
    mov r0, r0, lsr #16
    bx lr

; r0 a part object, r1 1 to set its A_ASKED bit, 0 to clear it. Clobbers r0-r3, r12.
asked_mark:
    push {r4, r5, lr}
    mov r5, r1
    bl part_index
    cmp r0, #16
    pophs {r4, r5, pc}
    mov r4, r0
    .word 0xE10FC000             ; mrs r12, cpsr
    orr r0, r12, #0x80
    .word 0xE121F000             ; msr cpsr_c, r0
    bl asked_bits
    mov r2, #1
    bic r0, r0, r2, lsl r4
    cmp r5, #0
    orrne r0, r0, r2, lsl r4
    orr r0, r0, #ASKED_HIGH
    ldr r1, =AUX
    str r0, [r1, #A_ASKED]
    .word 0xE121F00C             ; msr cpsr_c, r12
    pop {r4, r5, pc}

; r0 a part object -> r0 its number, 16 for none. Clobbers r1-r3, r12.
part_index:
    push {r4, r5, lr}
    mov r4, r0
    mov r5, #0
px_loop:
    mov r0, r5
    bl PART
    cmp r0, r4
    beq px_out
    add r5, r5, #1
    cmp r5, #16
    blo px_loop
px_out:
    mov r0, r5
    pop {r4, r5, pc}

; ss_part_update deferred the part: a part update asked for a sample that is not in the DSP yet.
pu_deferred:
    ldr r0, [sp]
    mov r1, #1
    bl asked_mark
    pop {r0-r4, r11, r12, pc}

; ss_part_bind, instead of bl part_ready (r0 the part): a pattern load sets its sample, no selection.
pb_ready:
    push {r0, lr}
    mov r1, #0
    bl asked_mark
    bl reset_room
    pop {r0, lr}
    b pattern_ready

; A pattern bind replaces the old sample even when the new one is absent. The native binder marks that part silent;
; refresh_ready_parts updates it after publication. An indexed sample cannot bind after a latched DSP fault.
pattern_ready:
    push {r4, lr}
    mov r4, r0
    bl part_ready
    cmp r0, #0
    popne {r4, pc}
    ldr r1, [r4, #8]
    cmp r1, #0
    popeq {r4, pc}
    ldr r1, [r11, #TSTATE]
    cmp r1, #1
    movls r0, #1
    pop {r4, pc}

; place, instead of bl victim_prepared (its r4 the bytes, r5 499 before the first eviction).
victim_room:
    ldr r0, =499
    cmp r5, r0
    bne victim_prepared
    push {lr}
    mov r0, r4
    bl room_fit
    pop {lr}
    cmp r0, #0
    bne victim_prepared
    ldr r1, =AUX
    mov r0, #1
    str r0, [r1, #A_ROOM]
    mov r0, #0
    bx lr

; r0 DSP bytes (r11 ST): first_fit's place for them with every sample can_evict_prepared lets go left out, 0 for none.
; Clobbers r0-r3, r12.
room_fit:
    mov r1, #0
room_fit_side:                  ; the same with r1 as fit takes it
    push {r4-r10, lr}
    mov r4, r0
    mov r9, r1
    ldr r0, =EVICT
    mov r1, #0
    mov r2, #32
rf_clear:
    str r1, [r0], #4
    subs r2, r2, #1
    bne rf_clear
    mov r6, #0
rf_slot:
    mov r0, r6
    bl can_evict_prepared
    cmp r0, #0
    beq rf_next
    mov r0, r6
    bl physical
    ldr r1, =SAMPLE_COUNT
    cmp r0, r1
    bhs rf_next
    mov r1, r0, lsr #5
    ldr r2, =EVICT
    ldr r3, [r2, r1, lsl #2]
    and r0, r0, #31
    mov r12, #1
    orr r3, r3, r12, lsl r0
    str r3, [r2, r1, lsl #2]
rf_next:
    add r6, r6, #1
    ldr r0, =LAST_USER
    cmp r6, r0
    bls rf_slot
    ldr r5, =LIST
    mov r6, r5
    ldr r7, =META
    mov r8, #0
    ldr r10, =DSP_MIN
rf_scan:
    ldrb r0, [r7, #11]
    cmp r0, #1
    bne rf_skip
    ldr r2, =EVICT
    mov r1, r8, lsr #5
    ldr r1, [r2, r1, lsl #2]
    and r2, r8, #31
    mov r1, r1, lsr r2
    tst r1, #1
    bne rf_skip
    ldr r0, [r7]
    cmp r0, r10
    blo rf_skip
    ldr r1, [r7, #4]
    add r1, r0, r1
    stmia r6!, {r0, r1}
rf_skip:
    ldr r0, =0x45C
    add r7, r7, r0
    add r8, r8, #1
    ldr r0, =SAMPLE_COUNT
    cmp r8, r0
    blo rf_scan
    mov r3, r9
    b ff_tail

; start_install's place (r4 its slot), from the end place_side chooses: with no room the slot goes to no_room.
place_install:
    push {r4, r5, lr}
    mov r5, r0
    ldr r1, =AUX
    mov r2, #0
    str r2, [r1, #A_ROOM]
    mov r0, r4
    mov r1, r5
    bl place_side
    mov r2, r1
    mov r1, r0
    mov r0, r5
    bl place_toward
    cmp r0, #0
    popne {r4, r5, pc}
    ldr r2, =AUX
    ldr r2, [r2, #A_ROOM]
    cmp r2, #1
    popne {r4, r5, pc}
    push {r0, r1}
    mov r0, r4
    bl no_room
    pop {r0, r1}
    pop {r4, r5, pc}

; r0 a slot no place holds (command task, r11 ST): a live part that asked for it by a part update gets it taken back by
; frame_room; a target pattern is allowed to switch before loading the rest.
no_room:
    push {r4-r6, lr}
    mov r4, r0
    bl asked_bits
    mov r5, r0
    ldr r6, =PATPTR
    ldr r6, [r6]
    cmp r6, #0
    beq nr_out
    add r6, r6, #0x800
    add r6, r6, #0xC
    mov r3, #0
nr_part:
    mov r2, #1
    tst r5, r2, lsl r3
    beq nr_next
    ldrh r2, [r6]
    cmp r2, r4
    beq nr_asked
nr_next:
    add r6, r6, #0x330
    add r3, r3, #1
    cmp r3, #16
    blo nr_part
    bl target
    cmp r0, #250
    bhs nr_out
    ldr r1, =AUX
    str r0, [r1, #A_BLOCKED]
nr_out:
    pop {r4-r6, pc}
nr_asked:
    ldr r0, =NOROOM_HIGH
    orr r0, r0, r4
    ldr r1, =AUX
    str r0, [r1, #A_NOROOM]
    pop {r4-r6, pc}

; UI frame, instead of bl aux_track: a selection no_room refused goes back to the part's own sample through the part edit
; the SAMPLE knob uses (flag 1: the sound engine follows), and the firmware's error window says "Not Enough Space" (the
; sample error patch's lines; without that patch it says "Unknown Error.").
frame_room:
    push {r4-r8, lr}
    bl aux_track
    ldr r4, =AUX
    ldr r5, [r4, #A_NOROOM]
    mov r0, r5, lsr #16
    cmp r0, #NOROOM_MAGIC
    popne {r4-r8, pc}
    mov r0, #0
    str r0, [r4, #A_NOROOM]
    mov r5, r5, lsl #16
    mov r5, r5, lsr #16
    mov r6, #0
    mov r8, #0
fm_part:
    bl asked_bits
    mov r1, #1
    tst r0, r1, lsl r6
    beq fm_next
    ldr r7, =PATPTR
    ldr r7, [r7]
    cmp r7, #0
    beq fm_next
    add r7, r7, #0x800
    add r7, r7, #0xC
    mov r1, #0x330
    mul r2, r6, r1
    add r7, r7, r2
    ldrh r7, [r7]
    cmp r7, r5
    bne fm_next
    mov r0, r6
    bl PART
    ldrh r7, [r0, #0x34]
    cmp r7, r5
    beq fm_next
    mov r1, #0
    bl asked_mark
    sub sp, sp, #8
    str r7, [sp]
    mov r0, #1
    str r0, [sp, #4]
    ldr r0, =PART_EDITOR
    ldr r0, [r0]
    orr r1, r6, #0x10
    mov r2, #0
    mov r3, #8
    bl PART_EDIT
    add sp, sp, #8
    add r8, r8, #1
fm_next:
    add r6, r6, #1
    cmp r6, #16
    blo fm_part
    cmp r8, #0
    popeq {r4-r8, pc}
    ldr r0, =ERR_TITLE
    ldr r1, =nr_title
    bl ex_copy
    ldr r0, =ERR_TEXT
    ldr r1, =nr_text
    bl ex_copy
    mov r0, #ERROR_WINDOW
    mov r1, #ERR_OURS
    bl OPEN_WINDOW
    pop {r4-r8, pc}

; pick's install (r6 its PROT entry): r0 start_install's result, r1 1 when no place holds the slot even with every evictable
; sample gone. pick then goes on to the next needed slot, so one sample without room does not keep the rest of the live
; pattern and the target from loading.
pick_install:
    push {lr}
    ldr r1, =AUX
    mov r0, #0
    str r0, [r1, #A_ROOM]
    ldrh r0, [r6]
    bl start_install
    ldr r1, =AUX
    ldr r1, [r1, #A_ROOM]
    cmp r0, #0
    movne r1, #0
    pop {pc}
.pool
nr_title:
    .asciz "Error"
nr_text:
    .asciz "Not Enough Space"
    .align 2
"""

SAMPLE_PICK = r"""
; ------------------------------------------------------------- SAMPLE EDIT: every sample of the file, loaded or not
; Replaces bl 0xC007DEAC (r0 model, r1 slot) where the sample choice tests a slot it may stop on. With the swap on, a slot with
; an offset in the file's header counts as holding a sample, also one whose load failed: it must stay reachable to be
; overwritten or deleted. DRAWN WAVE's slot 498 and the egg's 499 keep the firmware's answer. -> r0 nonzero: holds a sample.
ss_pick_used:
    push {r4, lr}
    mov r4, r1, lsl #16
    mov r4, r4, lsr #16
    bl 0xC007DEAC
    cmp r0, #0
    popne {r4, pc}
    ldr r1, =ST
    ldr r1, [r1, #MODE]
    cmp r1, #1
    popne {r4, pc}
    ldr r1, =498
    cmp r4, r1
    popeq {r4, pc}
    mov r0, r4
    bl indexed
    pop {r4, pc}

; screen_free on a sample screen, r0 the screen (the BLECH menu's base): SAMPLE EDIT's pages let the swap work while the sample
; they show is one the swap still has to load, so choosing it loads it (its parts are all set to it, pick finds it there). No
; row of that sample is in the DSP to edit yet; rows edited before keep their signature and stay. -> r0 1 when it may load.
screen_sample:
    cmp r0, #PAGES_SCREEN
    movne r0, #0
    bxne lr
    push {r4, lr}
    ldr r0, =SE_MODEL_PTR
    ldr r0, [r0]
    cmp r0, #0
    popeq {r4, pc}
    ldr r0, [r0, #0x3FC]
    ldr r1, =LAST_USER
    cmp r0, r1
    movhi r0, #0
    pophi {r4, pc}
    bl needs
    pop {r4, pc}

; swap_ok with {r4, lr} pushed, the transport's flag +0x312 set: SAMPLE EDIT's pages set it too (their constructor, and the
; BLECH menu's level 9), so there it may load what screen_sample allows. Sampling, the flag's other user, is a window and
; never gets here. -> pops with r0 1 when the step may work.
so_flag:
    ldr r0, =SCREENS
    ldr r0, [r0]
    ldr r0, [r0, #0x2c]
    ldr r3, =AUX
    cmp r0, #BLECH_MENU
    ldreq r0, [r3, #A_BASE]
    bl screen_sample
    pop {r4, pc}
.pool
"""


def source(screens):
    importer = sample_import.source(state=STATE, file=FIL, descriptor=DESC, normalizer=FIL + 0x240,
                                    prep=OFF["PREP"], bits=OFF["P_BITS"], file_bytes=OFF["P_FBYTES"])
    scope_args = dict(scope=NATIVE_SCOPE, fault=STATE + OFF['TSTATE'],
                      mode=STATE + OFF['MODE'], generation=STATE + OFF['GEN'],
                      gate=STATE + OFF['INSTEP'], gate_owner=STATE + OFF['INSTEP_TASK'],
                      current_task=native_dsp_acquire.CURRENT_TASK, owner=FILE_OWNER,
                      session=STATE + OFF['SESSION'], acquire_guard='native_resource_take')
    native = native_dsp_scope.driver_source(**scope_args, part='core')
    acquire = native_dsp_acquire.source(scope=NATIVE_SCOPE, fault=STATE + OFF['TSTATE'],
                                        mode=STATE + OFF['MODE'], generation=STATE + OFF['GEN'],
                                        gate=STATE + OFF['INSTEP'], session=STATE + OFF['SESSION'],
                                        owner=FILE_OWNER, gate_owner=STATE + OFF['INSTEP_TASK'])
    guards = capture_fault.source(STATE + OFF["TSTATE"], admit_import=True, protect_publication=True, card_slot=True,
                                  build_active=build_mode.at("ACTIVE"), build_slot=build_mode.at("SLOT_T")) + sample_export_fault.source(STATE + OFF["TSTATE"])
    main = SOURCE.replace(".org CODE2", IMPORT_COMPLETION + sample_free.source() + sample_names.dest_source() + "\n.org CODE2")
    main = main.replace(".org CODE3", sample_store.publication_source() + SAVE_STEP + sample_names.dest_name_source() + "\n.org CODE3")
    body = main + LIVE_SCREEN + "\n.org STORE_CODE\n" + sample_store.source(STAGE, defer_short=True, defer_publish=True) + importer + sample_owner.source(FILE_OWNER) + native + guards
    body += "\n.pool\n" + LIVE_LINE + sample_names.parser_read_source()
    body += "\n.org PROTECTION_CODE\n" + sample_protection.source(PROTECTION) + sample_pcm.source() + sample_names.source()
    body += AUTOSAVE
    body += acquire + native_dsp_scope.source(**scope_args, part='helpers')
    body += native_sample_import.source(native_dsp_acquire.CURRENT_TASK, IMPORT_LOCK, prepare_missing=True) + capture_fault.PUBLICATION + sample_store.short_recovery_source()
    body += AUTO_SAVE
    body += "\n.org PERSISTENCE_CODE\n" + PUBLISH + sample_store.unsealed_recovery_source()
    body += sample_snapshot.source(PERSIST_CONTEXT, raw_descriptor=PERSIST_RAW, names=FIRMWARE["NAMES"])
    body += native_sample_persistence.source(PERSIST_RAW) + STEP_BUDGET
    body += "\n.org NO_SAVE_CODE\n" + NO_SAVE_ENTRY + NO_SAVE_SCAN + LIVE_AUX + CARD_RETRY
    body += "\n.org SEEK_CODE\n" + SLOT_SEEK + ANCHOR_FOR + ANCHOR_NOTE + ROUND + sample_names.collection_checks_source() + NO_ROOM
    body += PLACEMENT + FIRST_FIT
    body += SAMPLE_PICK + CORNER + EXPORT_LIST
    body += "\n.org ORDERS_CODE\n" + build_orders.source()
    return halfword(equs(screens) + f".equ transfer, {TRANSPORT:#x}\n" + body)


def file_offset(addr):
    return addr - RAM + HEADER


def sha(data):
    return hashlib.sha256(data).hexdigest()


def screens_of(vsb):
    return firmware.identify(vsb[HEADER:]).screens


AREAS = ((CODE1, CODE1_END, "CODE1_END"), (CODE2, CODE2_END, "CODE2_END"), (CODE3, CODE3_END, "CODE3_END"),
         (STORE_CODE, STORE_CODE_END, "STORE_CODE_END"),
         (PROTECTION_CODE, PROTECTION_CODE_END, "PROTECTION_CODE_END"),
         (PERSISTENCE_CODE, PERSISTENCE_CODE_END, "PERSISTENCE_CODE_END"),
         (SEEK_CODE, SEEK_CODE_END, "SEEK_CODE_END"),
         (build_mode.ORDERS_CODE, build_mode.ORDERS_CODE_END, "AREAS"),
         (TRANSPORT, TRANSPORT_END, "TRANSPORT_END"))


def build_code(screens):
    """(sections [(address, bytes)], symbols): swap, storage and bounded transport code."""
    code = arm.assemble(source(screens), origin=CODE1)
    io, _ = sample_swap_io.build_code(origin=TRANSPORT, state=STATE + OFF["TSTATE"],
                                     write_guard=code.symbols["transfer_job_ok"])
    if TRANSPORT + len(io) > NO_SAVE_CODE:
        raise SystemExit("sample transport overlaps the no-save helpers")
    sections = [*code.sections, (TRANSPORT, io)]
    for at, data in sections:
        hi = next(hi for lo, hi, _ in AREAS if lo <= at < hi)
        if at + len(data) > hi:
            raise SystemExit(f"code at {at:#x} is {len(data):#x} bytes, room for {hi - at:#x}")
    return sections, {**code.symbols, "transfer": TRANSPORT}


def redirect(word, at, target):
    return (word & 0xFF000000) | (((target - (at + 8)) >> 2) & 0xFFFFFF)


def build_patch(vsb, build=None):
    if len(vsb) != 0x200100:
        raise SystemExit("a VSB has 0x200100 bytes")
    actual = native_dsp_scope.validate_firmware(vsb)
    native_dsp_acquire.validate_firmware(vsb)
    capture_fault.validate_firmware(vsb)
    sample_export_fault.validate_firmware(vsb)
    sample_protection.validate_firmware(vsb)
    sample_pcm.validate_firmware(vsb)
    native_sample_import.validate_firmware(vsb)
    native_sample_persistence.validate_firmware(vsb)
    if build not in (None, actual) or actual not in ("stock", "hacktribe"):
        raise SystemExit("only the mapped red Sampler builds, Korg's and Hacktribe, are supported")
    if struct.unpack_from("<I", vsb, file_offset(SAMPLE_COUNT_AT))[0] != SAMPLE_COUNT:
        raise SystemExit("the native sample table count is not the mapped count")
    if vsb[file_offset(NATIVE_SCOPE):file_offset(NATIVE_SCOPE) + 4] != bytes([255]) * 4:
        raise SystemExit("the native DSP recovery pointer is not free in this VSB")
    screens = screens_of(vsb)
    sections, symbols = build_code(screens)

    def was(addr, n=4):
        return vsb[file_offset(addr):file_offset(addr) + n]

    for at, length, what in CALLED:
        if sha(was(at, length)) != CALLED_SHA[at]:
            raise SystemExit(f"the {what} at {at:#x} is not the measured code")

    changes, start, hooks = [], [], []
    for at, data in sections:
        if was(at, len(data)) != b"\xff" * len(data):
            raise SystemExit(f"{at:#x}..{at + len(data):#x} is not free in this VSB")
        changes.append({"file": file_offset(at), "bytes": data.hex(), "expect": sha(was(at, len(data))),
                        "note": "sample swap: bounded DSP transport" if at == symbols["transfer"] else "sample swap: code"})
        start.append({"file": file_offset(at), "length": len(data),
                      "why": "the loader's hooks run while e2sSample.all loads, the frame and command hooks from the first frame on"})
    for site, original, calls, stub, link, boot, note in SITES:
        word = struct.unpack("<I", was(site))[0]
        if original is not None:
            ok = word == original
        else:
            offset = ((word & 0xFFFFFF) ^ 0x800000) - 0x800000
            ok = (word & 0x0F000000) == 0x0B000000 and site + 8 + offset * 4 == calls
        if not ok:
            raise SystemExit(f"the instruction at {site:#x} is not where the patch expects it in this VSB")
        new = redirect(0xEB000000 if link else 0xEA000000, site, symbols[stub])
        changes.append({"file": file_offset(site), "bytes": struct.pack("<I", new).hex(), "expect": sha(was(site)), "note": note})
        native = stub.startswith("native_scope_")
        guard = stub.startswith(("capture_", "export_"))
        mutation = stub.startswith('protect_')
        if boot:
            start.append({"file": file_offset(site), "length": 4,
                          "why": "native DSP calls run during boot; uninitialized transactions retain their original behavior" if native
                          else "runs before the main screen and passes on at once while the swap is off"})
        selection = stub == 'ss_selection'
        chain = "sample-swap-native-dsp" if native else "sample-swap-native-sample" if guard else "sample-swap-mutations" if mutation else "pattern-set" if selection else "sample-swap"
        hooks.append({"site": f"0x{site:08X}", "kind": "instruction", "chain": chain, "position": "after" if selection else "before",
                      "swallow": native or guard or mutation or stub in ("native_save_command", "native_delete_command", "bld_wav_import", "ss_skip", "ss_parse", "ss_cmd", "ss_gate_chain") or stub.startswith("ss_mem_"), "note": note})
    initial = sample_owner.INITIAL + bytes(8)
    if was(FILE_OWNER, len(initial)) != bytes([255]) * len(initial):
        raise SystemExit('the file ownership state is not free in this VSB')
    changes.append(dict(file=file_offset(FILE_OWNER), bytes=initial.hex(), expect=sha(was(FILE_OWNER, len(initial))),
                        note='sample catalogue and capture admission state'))
    start.append(dict(file=file_offset(FILE_OWNER), length=len(initial),
                      why='file ownership exists before the early collection loader begins recovery'))
    ram = [ramdecl.area(STATE, FILE_OWNER - STATE, "run time state of the sample swap: mode, cache generation, the running job, failed slots, the file's path", "tools/patch/sample_swap.py:STATE"),
           ramdecl.area(HIGH, PLUGIN_POOL - HIGH, "staging buffer, file object, descriptors, header, cache index and the active extents of the sample swap", "tools/patch/sample_swap.py:HIGH"),
           ramdecl.area(ARENA_U, HIGH_END - ARENA_U, "the upper cache of the sample swap, the slots' file clusters and the slot signatures", "tools/patch/sample_swap.py:ARENA_U"),
           ramdecl.area(PREVIEW, STATE_END - PREVIEW, "the word of the IMPORT SAMPLE preview: cut to 5 s, its length, place allowed", "tools/patch/sample_swap.py:PREVIEW")]
    for lo, hi, name in AREAS:
        end = max(at + len(data) for at, data in sections if lo <= at < hi)
        if end < hi:
            ram.append(ramdecl.area(end, hi - end, "unused code room of the sample swap", f"tools/patch/sample_swap.py:{name}"))
    return {
        "format": "gelumpe-patch", "version": 1, "id": "sample-swap",
        "builds": ["hacktribe", "stock"],
        "name": "Sample-Swap: größere Sample-Datei als der DSP-Speicher",
        "changes": changes,
        "startPhase": start,
        "hooks": hooks,
        "ram": ram,
        "shares": [ramdecl.share(build_mode.BLOCK, build_mode.BLOCK_BYTES, "build-mode", "Build Mode's orders, their results, the leased part of the upper cache and its two slots", "tools/patch/build_orders.py:source")],
    }


CALLED_SHA = {
    0xC0039A80: "eac2f79f812419e97f465a26c5585015d554b8757f5ca4e7554ec47e73590ff9",
    0xC003536C: "3d5627f530efad44b2a1178fe5ffe4363c7dfbcae1e5b1ffbc33b38cf5a2a540",
    0xC00818D8: "f49ed56a5db7270f58dbf77f874d11e5f5b0d86bf3f3b86f0b7f4e18e2b64fd4",
    0xC0086D30: "93882c283c517082e7c51941a0de3d3b62b7040a6c38c6581baa387018b28c6c",
    0xC0040D50: "2d9a97a5b5b36c713d880df09fe4d93524d9c5b80ceec907ba993356c62c52f6",
    0xC007DF24: "2069eab264e53c04b468a9cc1f6eb88ecb8cb1bbf8d972141b130f5264e7c7fc",
    0xC004E3CC: "c10ad0c6f7f6a269e7e8957073a340981e9ef70097015ad7ff9e70cb2962af6b",
    0xC0099788: "3dc5f17a6b72b84f8a00583177f4b09116fcc7489f59811b459b482e65dae036",
    0xC0099634: "ffc42ffdb811197531e92fa439b681b7aac3d5ca58b6553acbe6e8431c9471fb",
    0xC00369F0: "a7d23f74586936ec6866a848f54213f688dd8ce3dce2d848dfd0fa2fa72ac7d3",
    0xC004A3D8: "f0c285da7e342df0813bc2e614de39930ac11479aabcb5448e660a23d6431093",
    0xC0079768: "e8014e3bdef321b0885d7e7224608407c1f094f089a270441413b68f72928204",
    0xC003B7FC: "fd8f006c9e0687d555e18f66b74e990a56c3cf53a7b1239bf8919b320b3c6237",
    0xC009DB60: "1fee2e34672d676636cc44dfeaf6fffb0085766fe43b513f2250c023df11c2cf",
    0xC009E9B8: "c780e1a223851dc1480a08a7038091cfa03672277490b6167311edf40ad5c1c8",
    0xC004E1F4: "3c697676bad05a608c6dc09d8dde53321fe6ab01eeb6ef94055c5fb8409f32ac",
    0xC009115C: "09fe21fa4fbda3f46cb888c38bfc24ae3752427cd7b02f600b91596189ad5bb1",
    0xC009AF20: "5d6e8fdc70e16ac964ebe6353d8fded9f1d4068684f426825c0628d1198988ed",
    0xC00998B4: "827982f7904668b6486154341fd2d0bcf490d89d4c17de404abc671765bc272f",
    0xC0091F5C: "7fcc3f9b41ebdd6daa9229bdec96f133a8453d91d60a958573a748c003ef424f",
    0xC004E558: "dbf2300087233dba96787b8a3f74659ae678fffe2f61d538ea12df6a87185ddf",
    0xC004E2F0: "675b2a102036631fc0d01634272bfb9fbf536b8f9ece00d30423b6d1a3a0fcd1",
    0xC0099D88: "9ce2ec5c3423766f300330cb1ae2e0b18713d17a29761e718a3ff3d7cf7b2556",
    0xC0081F50: "23bad452aa63f8f3f1e16b4e055bef0de6aee7a82db9ad13e29a45912796f11e",
    0xC0039FA0: "68ef62c99f868a959b7e10e1e499c0e156dbf05af0596caa805038b250a141bd",
    0xC0048460: "7115c410e46544b5ab610a5f7ba31b9f75988755db4a40d44407e4cda01043d3",
    0xC0083DB0: "ca9ae5047d3b6cb7b8428af549ef20e99b90bfaef7e079b9926797815aa3d9ee",
}
CALLED_SHA.update(sample_free.CALLED_SHA)


def main():
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--vsb", required=True, type=Path)
    p.add_argument("--out", type=Path)
    a = p.parse_args()
    patch = build_patch(a.vsb.read_bytes())
    text = json.dumps(patch, indent=1, ensure_ascii=False) + "\n"
    if a.out:
        a.out.write_text(text)
    else:
        sys.stdout.write(text)


if __name__ == "__main__":
    main()
