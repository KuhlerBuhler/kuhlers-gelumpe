# SPDX-License-Identifier: GPL-2.0-or-later
"""Builds the BLECH SysEx patch (docs/messungen/2026-10-15-blech-sysex.md) for firmware 2.02, Hacktribe and Korg's own build.

BLECH's own commands for reading and writing RAM over MIDI, in large blocks, each block with a CRC-32 and an answer that
says how it went. They work on Korg's original with BLECH too, which has none of Hacktribe's commands 0x52 to 0x57, and
they are written here from the protocol up, nothing of Hacktribe's code is used. The message is Korg's frame,
F0 42 3n 00 01 24 <function> <7-bit packed words> F7, with n the global channel.

RAM writes wholly inside the first KiB EXEC workspace clean their 32-byte D-cache lines when MMU and D-cache are on,
then drain the write buffer before computing the readback CRC. Other destinations receive no cache maintenance.

    function  from the host                                      answer function
    0x60      INFO: nothing                                      0x68
    0x61      READ: address, length                              0x69  status, address, length, CRC-32, the bytes
    0x62      WRITE BEGIN: address, length, CRC-32 of the bytes  0x6A  status, address, length
    0x63      WRITE DATA: the bytes, as many as BEGIN said       0x6B  status, address, length, CRC-32 read back
    0x64      FLASH READ: address, length                        0x6C  status, address, length, CRC-32, the bytes
    0x65      FILE READ: offset, length (0 for the size only)    0x6D  status, offset, length, CRC-32, file size, the bytes
    0x66      FILE BEGIN: offset, length, CRC-32 of the bytes    0x6E  status, offset, length; WRITE DATA follows
    0x67      PLUGIN BEGIN: offset, length, CRC-32, 16 bytes name 0x6E  status, offset, length; WRITE DATA follows
    0x6F      EXEC: address, argument                            0x70  status, address, what the code returned in r0
    0x75      FOLDER LIST: index, folder (0 System, 1 Media)     0x7D  status, index, size, attribute, 64 bytes name
    0x76      FX SLOT: kind (1 insert, 2 master), slot           0x7E  status, kind, slot, the menu's length now
    0x77      TRANSFER: total bytes of the file write (0 ends)   0x7F  status, total

EXEC runs code the editor wrote before (KORG.exec, src/korg.mjs): only at a word in the stub buffer of data/exec.mjs
(EXEC_START to EXEC_END), and only where the table lets the editor write; the synth's table opens the stub buffer as the
Sampler's does, and INFO says so with bit 16 of its flags (a synth BLECH from before refuses both). It drains the write buffer and clears the instruction cache itself, then calls the address with the
argument in r0; the code follows the ARM calling convention. Status 2 for an address it refuses.

PLUGIN BEGIN writes a plugin file, SD:KORG/blechtribe/Plugin/<name>.blech, where MANAGE PLUGINS of the BLECH menu lists it
(tools/patch/script_menu.s). The name is 1 to 16 letters, digits, "_" or "-", zero bytes after it; anything else is refused
with status 3, so no path can be built from it. Otherwise it works like FILE BEGIN (offset 0 makes the file anew, the block is
read back from the card for the CRC).

With bit 31 of the offset set, PLUGIN BEGIN writes SD:KORG/blechtribe/System/<name>.VSB instead, a firmware file the boot
menu (tools/patch/script_bootmenu.s) lists; the name SYSTEM is refused, offset plus length never passes 0x200100, and a
length of 0 deletes the file. FOLDER LIST answers entry number index of that folder, status 3 past the last one.

With bit 30 of the offset set (bit 31 clear), PLUGIN BEGIN writes a start image or a loading animation into
SD:KORG/blechtribe/Media/ instead: <name>.bmp, or <name>.blla with bit 29 as well, the folder the start (splash_sync, media_load)
and korg.file.* read. Offset plus length never passes MEDIA_LIMIT, the largest .blla the firmware reads (a valid .bmp is at most
0x600 bytes); a length of 0 deletes the file, a missing folder is made at offset 0. No other suffix and no other folder can be
named. FOLDER LIST with 1 as its second word lists Media instead of System; bit 15 of the INFO flags says both are there.

FX SLOT asks for room for an effect on a slot past the menu, before the editor writes its record there (the Baukasten's live
loading): the slot as the menu shows it, 1 to 100. The runtime (tools/patch/fx_card.s, fx_slot_request) grows the insert or the
master menu in RAM to that slot the way the start does for e2sFx.all, never shorter, and the answer says ok and how long the
menu is now. Status 3 for a kind or slot out of range, 2 when the menu cannot grow (no preset tables, another build, a runtime
that left no entry at FX_SLOT_VEC). Nothing is written to the flash; the next start has the firmware's length again.

TRANSFER is for the box the display shows while a file is written (tools/patch/script_transfer.s): the host says before the first
block how many bytes the whole write has, so the box can show percent, and 0 when it gives up. Every BEGIN names the file to the
runtime, every WRITE DATA, FILE COPY chunk and FILE CRC chunk counts, through the address the runtime leaves behind TR_MAGIC at
TR_VEC at power-on. A BEGIN and the start of a FILE COPY return only once the runtime stopped the sequencer. A host that never sends TRANSFER gets the box without percent. Bit 17 of the INFO flags says it is there.

The two FILE commands reach exactly two files of the card, chosen by bit 31 of the offset: the update file
KORG/<folder>/System/SYSTEM.VSB (bit clear) and beside it ORIGINAL.BIN (bit set), where the editor keeps the unpatched file the
next update starts from (a patched file cannot be patched again; not .VSB, so no updater takes it). The path is built
with the firmware's own function the update uses (0xC0035720, "KORG/blechtribe/" on the Sampler with BLECH, "KORG/electribe/"
on the synth), so the file lands where Korg's update looks for it. A FILE BEGIN at offset 0 makes the file anew (and the folders of its path
when one is missing, as on the blue's card), every other writes into the existing one; every block is read back from the card and its CRC sent. Offset plus length never passes
0x200100, the size of a VSB. Bit 29 of the offset chooses the Doom files instead: SD:/KORG/blechtribe/Doom/doom.bin (bit 31 clear)
and doom.wad (bit 31 set), the paths the Doom loader opens (tools/doom/runtime_abi.h); they are written like the update file (offset 0
makes the file anew, a missing folder is made) but may be as large as the sample file, and INFO says so with bit 8 of its flags, which
the blue Electribe 2 does not set (its set has no Doom loader). Bits 30 and 29 together name the effect collection
SD:KORG/blechtribe/Presets/e2sFx.all, which FILE READ reads up to the sample file's limit and FILE BEGIN writes like the update file
(offset 0 makes it anew, a missing Presets folder is made, every block read back) up to FX_LIMIT, the largest collection
src/fx-collection.mjs can make; bit 11 of the INFO flags says so, on the blue Electribe 2 as well, whose loader reads the file
too. A firmware from before answers out of range to the write (and one before #553 to the read). With bit 31 as well the bits
name no file. Status 6 is a card error (no card, no file, card full);
FILE READ and the DATA of a file write then carry the FatFs result in their CRC word, 0x80 for a card put in after a start without
one (the FILE commands do not touch it, as the BLECH menu does not) and 0x81 for a write the card took only in part. The firmware's update writes the flash
from that file when the user starts it; nothing here writes the flash.

Every field is a 32-bit little endian word (the status too), the words are packed as every Electribe SysEx payload is
(src/bytes.mjs). The status is 0 for ok, 1 for a CRC that does not match, 2 for refused, 3 for out of range, 5 when the bytes
read back after the copy differ. A BEGIN that is answered with 0 declares one DATA message; a DATA message without it is not
taken in at all. The firmware refuses by its own table (the protection of data/protected.mjs, src/sysex-table.mjs): outside
the RAM window of 128 MiB, in every region a write must not touch (the table says which windows of a region the editor may write),
and in the mirror of such a region. The commands touch RAM only; there is no command that writes the flash.

Two hooks, none in the start phase and none that does anything before the main screen:
  0xC0026A8C  the function that sorts a SysEx function byte into how many bytes follow and where they go; our four
              function bytes are taken here, the receive state machine then decodes the bytes straight into a buffer
  0xC0026418  the function that runs a received message in CommandTask; ours are run here

Every message of ours is decoded into our own buffer first, checked against its CRC, and only then copied to the address. A
reply is built in the same buffer, packed in place from the end, and sent through the firmware's own reply path (the lock that
keeps the parser quiet while it goes out, the output queues of USB and DIN, the port the request came in on).

With EXIT held at power-on both hooks pass everything on: the four function bytes are not taken and the device is silent
to them, as with Korg's original without the patch (docs/patcher.md, "Notschalter").

Hacktribe's commands 0x52 to 0x57 read and write RAM, read and write the flash and run code, with no check of the address
(docs/messungen/2026-10-24-hacktribe-flash.md); 0x53, 0x54 and 0x56 also rewrite a pattern slot each time. The editor does
all of it through the commands above, so both hooks drop them: the function byte is not taken and the message never runs.
With EXIT held at power-on they pass again for Hacktribe's own tools, all but 0x56, the flash write, which is the one
command that can damage the device and stays dropped.

    python3 tools/patch/blech_sysex.py --vsb SYSTEM.VSB --table table.bin --build hacktribe|stock [--out data/patches/blech-sysex.json]

The table is made by tools/patch/blech_sysex.mjs from data/protected.mjs, one for each build (the regions the editor writes
differ: Hacktribe keeps its presets in two tables, Korg's build scattered). Every address is a RAM address of the measured
build; the file offset in the VSB is address - 0xC0000000 + 0x100.
"""

import argparse
import hashlib
import json
import struct
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

import arm  # noqa: E402
import ramdecl  # noqa: E402
import fwmap  # noqa: E402

HEADER = 0x100
RAM = 0xC0000000

CODE_AT = 0xC0172100            # free (FF) in the image, behind Hacktribe's code (ends 0xC01720B0) and clear of every other patch
CODE_END = 0xC0173000           # the Sync Group's buffer of the pattern switch begins here (data/patches/pattern-switch.json)
SAMPLE_AT = 0xC017B950          # the sample file commands: free (FF) behind the second block of the preset tables
SAMPLE_END = 0xC017C000         # the preset tables' IFX pointers begin here (tools/patch/preset_tables.py:ARRAY_IFX)
BOOT_AT = 0xC01F5C00            # the firmware files of the boot menu: free (FF) at the end of the 128 KiB kept for code (docs/patcher.md),
BOOT_END = 0xC01F6000           # right in front of the sample swap's SEEK_CODE, so that the middle of that run stays in one piece
TABLE_AT = 0xC0173800           # the protection table, 412 bytes today (src/sysex-table.mjs)
TABLE_END = 0xC0174000
CODE3_AT = 0xC0173E90           # the third section, the tail of the table's room (0x170 bytes): the loops of the 7-bit packing and the CRC-32; the table ends below it
CODE3_END = TABLE_END
CRC_TABLE = 0xC019F800          # the 256 words of the CRC-32 of a byte, made at the first use in the file area (FILE_AREA_END is above it)
STATE = 0xC0191000              # run time state, in RAM only (behind the synth filters' 0xC0190000 to 0xC0190100)
STATE_END = 0xC0191100
BUF = 0xC0191100                # the buffer a message is decoded into and a reply is packed in
MAX_BLOCK = 0x8000              # bytes in one READ or WRITE DATA
MAX_REPLY_HEADER = 20
# Packed frame, its group bytes, and up to three bytes lost aligning the raw source.
BUFFER_REQUIRED = MAX_BLOCK + MAX_REPLY_HEADER + (MAX_BLOCK + MAX_REPLY_HEADER + 6) // 7 + 8 + 3
BUF_END = BUF + ((BUFFER_REQUIRED + 255) & ~255)
FILE_AREA = 0xC019F000          # FatFs file object (0x224 bytes, measured), the count of bytes read or written, the path
FILE_AREA_END = 0xC01A0000
FILE_LIMIT = 0x200100           # offset plus length of a FILE command: the size of a VSB
FILE_OTHER = 0x80000000         # bit 31 of a FILE offset: ORIGINAL.BIN instead of SYSTEM.VSB
FILE_SAMPLE = 0x40000000        # bit 30 of a FILE offset: the sample file Sample/e2sSample.all, with bit 31 as well Sample/e2sSample.tmp
FILE_FX = 0x60000000            # bits 30 and 29 of a FILE offset: the effect collection KORG/blechtribe/Presets/e2sFx.all
FX_LIMIT = 0x500000             # offset plus length of a FILE write of e2sFx.all: 255 + 255 + 72 entries with their longest text (src/fx-collection.mjs MAX_FILE)
FILE_REC = 0xE0000000           # bits 31, 30 and 29 of a FILE READ offset: a take in SD:Recordings (number in the length word), read only
REC_AT = 0xC01F5800             # the recordings' code: free (FF) in the 128 KiB kept for code (docs/patcher.md), right in front of BOOT_AT
REC_END = 0xC01F5C00
REC_FILE = 11                   # which file of file_path: the take REC_NUM (sel_file never makes 11, its 9 is the bits of FILE_REC)
REC_NUM = 0xC019F6F0            # the number of the take a FILE READ reads, for its path
REC_MAX = 9999                  # REC0001.WAV to REC9999.WAV (tools/patch/recording_writer.s)
NATIVE_RECORDING = 0xC018FCC4   # the native recording's public state (tools/patch/script_hooks.py, recording_runtime.py PUBLIC_FIELDS)
NR_MAGIC, NR_CONTEXT, NR_NUMBER = 0x3152434E, 4, 28   # its marker, the context of a running take (0 when none), the number it writes
FILE_DOOM = 0x20000000          # bit 29 of a FILE offset: the Doom program KORG/blechtribe/Doom/doom.bin, with bit 31 as well doom.wad (with bit 30 e2sFx.all)
SAMPLE_LIMIT = 0x10000000       # offset plus length of a FILE command on the sample file (256 MiB)
COPY_MAX = 0x40000              # bytes one FILE COPY or FILE CRC works on
COPY_CHUNK = 0x4000             # bytes the copy moves at once through BUF
FILE_FIL2 = FILE_AREA + 0x400   # the second FatFs file object, for FILE COPY
FR_CARD_NEVER = 0x80            # not a FatFs code: older releases answered it for a card put in after a start without one
FR_SHORT = 0x81                 # not a FatFs code: f_write wrote fewer bytes than asked (the card is full)
NAME_MAX = 16                   # characters of a plugin file's name (PLUGIN BEGIN)
BOOT_FILE = 7                   # which file of file_path: SD:KORG/blechtribe/System/<FILE_NAME>.VSB (PLUGIN BEGIN with bit 31); sel_file never makes 7
LIST_SIZE = 80                  # the words of a FOLDER LIST answer: status, index, size, attribute, then 64 bytes of the name
LIST_NAME = 64
LIST_MAX = 0x10000              # FOLDER LIST answers out of range from this index on
LIST_MEDIA = 1                  # the second word of FOLDER LIST: KORG/blechtribe/Media instead of System
FILE_MEDIA = 0x40000000         # bit 30 of a PLUGIN BEGIN offset: SD:KORG/blechtribe/Media/<name>.bmp, with bit 29 as well <name>.blla
FILE_BLLA = 0x20000000
MEDIA_BMP, MEDIA_BLLA = 9, 10   # which file of file_path for the two (sel_file never makes 9 or more)
OFF_FILE = 0xC01A5BF4           # tools/patch/power_off.py:OFF_FILE, whether the user's power-off animation is in RAM
OFF_WAIT = 16                   # frames until the runtime reads Media/poweroff.blla again (tools/patch/script_poweroff.s), 0.6 s
MEDIA_LIMIT = 0x4000            # offset plus length of a Media file: MAX_BYTES of a .blla (tools/patch/loading_anim.py)
FL_DIR = FILE_FIL2              # FOLDER LIST: the FatFs folder object, the FILINFO and the long name it fills, in the second file object's room
FL_INFO = FILE_FIL2 + 0x40      # (FILE COPY is the only other user; one command runs at a time)
FL_LFN = FILE_FIL2 + 0x80

# STATE: +0 pending (the magic below when a BEGIN waits for its DATA), +4 address, +8 length, +12 CRC,
# +0x10 a request as decoded, +0x20 the words of a short reply, +0x40 where a short reply is packed
S_STREAM, S_SOFF, S_SLEN = 0xA0, 0xA4, 0xA8        # FILE READ STREAM: blocks left, the FILE offset word of the next one, the length of a block
S_PENDING, S_ADDR, S_LEN, S_CRC, S_REQ, S_MODE, S_RAW, S_OUT = 0, 4, 8, 12, 0x10, 0x1C, 0x20, 0x40   # S_MODE 1: the declared write goes to SYSTEM.VSB, 2 to ORIGINAL.BIN
PENDING_MAGIC = 0x444E4550      # "PEND": the image is FF where it has not been written, so 0 and FF both mean nothing waits

FUNC_INFO, FUNC_READ, FUNC_BEGIN, FUNC_DATA, FUNC_FLASH, FUNC_FREAD, FUNC_FBEGIN, FUNC_PBEGIN, FUNC_EXEC = 0x60, 0x61, 0x62, 0x63, 0x64, 0x65, 0x66, 0x67, 0x6F
FUNC_COPY, FUNC_DELETE, FUNC_CRC, FUNC_STREAM, FUNC_LIST, FUNC_SLOT, FUNC_TRANSFER = 0x71, 0x72, 0x73, 0x74, 0x75, 0x76, 0x77
REPLY_INFO, REPLY_READ, REPLY_BEGIN, REPLY_DATA, REPLY_FLASH, REPLY_FREAD, REPLY_FBEGIN, REPLY_EXEC = 0x68, 0x69, 0x6A, 0x6B, 0x6C, 0x6D, 0x6E, 0x70
REPLY_COPY, REPLY_DELETE, REPLY_CRC, REPLY_LIST, REPLY_SLOT, REPLY_TRANSFER = 0x79, 0x7A, 0x7B, 0x7D, 0x7E, 0x7F
STATUS_OK, STATUS_BAD_CRC, STATUS_REFUSED, STATUS_RANGE, STATUS_FLASH, STATUS_VERIFY, STATUS_FILE, STATUS_BUSY = 0, 1, 2, 3, 4, 5, 6, 7
PROTOCOL_VERSION = 1
FLAGS = 0x7FBFF                 # bit 0 read, bit 1 write, bit 2 CRC-32, bit 3 FLASH READ (read only, no flash write exists), bit 4 the update file, bit 5 plugin files, bit 6 EXEC, bit 7 the sample file (FILE COPY, DELETE, CRC), bit 8 the Doom files, bit 9 DEV MODE, bit 11 e2sFx.all is written, bit 12 requests may be sent ahead, bit 13 the firmware files of the boot menu, bit 14 FX SLOT, bit 15 the Media files, bit 16 the stub buffer takes WRITE and EXEC, bit 17 TRANSFER, bit 18 the recordings are read (bit 10 is FLAG_DEV_ON)
FLAG_DOOM = 0x100               # not on the blue Electribe 2: its set has no Doom loader (data/patches/blech-synth.json), so the files would do nothing there
FLAG_DEV = 0x200                # the build has DEV MODE (the Sampler's BLECH menu); FLAG_DEV_ON, set in INFO at run time, says it is on
FLAG_DEV_ON = 0x400
FLAG_FX_WRITE = 0x800           # FILE BEGIN takes e2sFx.all; a firmware without it answers out of range
FLAG_PIPELINE = 0x1000          # FILE READ STREAM (0x74) is there, and a request that comes right behind the one being answered is queued, not lost
FLAG_BOOT_FILES = 0x2000        # PLUGIN BEGIN with bit 31 writes and deletes KORG/blechtribe/System/<name>.VSB, FOLDER LIST (0x75) lists that folder; not on the blue Electribe 2, whose boot menu reads only files put on the card by hand
FLAG_FX_SLOT = 0x4000           # FX SLOT (0x76) grows the effect menus on request
FLAG_MEDIA_FILES = 0x8000       # PLUGIN BEGIN with bit 30 writes and deletes KORG/blechtribe/Media/<name>.bmp or .blla, FOLDER LIST lists Media; on the blue too, whose start reads Media/splash.bmp
FLAG_STUB = 0x10000             # WRITE and EXEC reach the stub buffer (EXEC_START): the keys from the computer; set on every build, missing in a synth BLECH from before, whose table opened nothing there
FLAG_REC = 0x40000              # FILE READ reads the takes in SD:Recordings and lists them (FILE_REC)
FLAG_TRANSFER = 0x20000         # TRANSFER (0x77) takes the total of a file write, for the percent of the box on the display (tools/patch/script_transfer.s)
STREAM_MAX = 8                  # blocks one FILE READ STREAM answers; not in INFO, whose reply stays 24 bytes for the tools that unpack it whole
DEV = True                      # False on the blue Electribe 2: its menu has no DEV MODE page, so its code is left out
DEV_FLAG = STATE + 0xFC         # DEV_MAGIC while DEV MODE is on; the image holds FF there, so every start begins with it off
DEV_MAGIC = 0x4D564544          # "DEVM"
FX_SLOT_VEC = STATE + 0xF4      # the runtime puts FX_SLOT_MAGIC and the address of fx_slot_request here at power-on (fx_card.s); FF in the image
FX_SLOT_MAGIC = 0x544F4C53      # "SLOT"
TR_AT = STATE + 0xB0            # the state of the TRANSFER box, 28 bytes, kept by the runtime (script_transfer.s)
TR_VEC = STATE + 0xEC           # the runtime puts TR_MAGIC and the address of transfer_note here at power-on; FF in the image
TR_MAGIC = 0x52454658           # "XFER"
DEV_OPEN = 0x200                # region flag bit 9: with DEV MODE on, a write may go into this region (firmware image only)
IMAGE_END = 0xC0200000          # a write below this goes into the running code: it is copied with interrupts masked, then the caches are synced
EXEC_START, EXEC_END = 0xC1000000, 0xC1000400   # the stub buffer of data/exec.mjs (stubAt, stubAt + stubSize)
HACKTRIBE_FIRST, HACKTRIBE_FLASH_WRITE = 0x52, 0x56   # Hacktribe's commands are 0x52 to 0x57
FLASH_MAX = 0x1000              # bytes in one FLASH READ: the sector size, the largest piece the firmware's own flash code takes at once
FLASH_LIMIT = 0x1000000         # the end of the 16 MiB flash; a request from 0x1000000 on hung the device (docs/speicherbereiche.md), so none reaches it

CLASSIFY_HOOK = 0xC0026A8C      # cmp r1, #0x1c, the first instruction of the function that sorts the function byte
CLASSIFY_WORD = 0xE351001C
CLASSIFY_BACK = 0xC0026A90
PROCESS_HOOK = 0xC0026418       # push {r0-r6, lr}, the first instruction of the function that runs a received message
PROCESS_WORD = 0xE92D407F
PROCESS_BACK = 0xC002641C

PANEL = 0xC033E6F8              # pointer to the panel object, +0x18 the keys held at power-on
KILL_SWITCH = 0x2000            # EXIT held at power-on (bit 13)
DESC = 0xC033E6CC               # where the receive state machine puts the bytes: pointer, bytes left, bytes in, +0x10 and +0x11 the packing state
FLAG = 0xC033E6C9               # set when a message is complete, so that the F7 after it hands the message on
CHANNEL = 0xC00F930F            # the global channel, 0 to 15
PORT_OF = 0xC0026260            # r0 = message, returns 1 (USB), 2 (DIN) or -1 from where the message came in
TX_BEGIN = 0xC0027D54           # takes the lock that keeps the parser quiet while a reply goes out
TX_SEND = 0xC0027834            # (r0 unused, r1 = bytes, r2 = length, r3 = port) puts the bytes into the output queue of the port
TX_END = 0xC0027D6C
MODEL = 0x24                    # the model byte of the frame: 0x24 on the Sampler, 0x23 on the blue Electribe 2 (the device search of its firmware answers it)
FLASH_OBJ = 0xC0029A40          # returns the flash object (the one the MFX 2 patch reads its table with)
FLASH_READ = 0xC0029A74         # (object, destination, flash address, length): takes the firmware's lock, calls the driver, 1 on success
FS_OPEN, FS_READ, FS_WRITE, FS_CLOSE, FS_LSEEK = 0xC009DB60, 0xC009DD74, 0xC009DFB8, 0xC009E3DC, 0xC009E404   # FatFs (docs/hintergrund/virtuelle-sd.md)
FS_UNLINK = 0xC009E9B8          # f_unlink(path); the image has no f_truncate and no f_rename (docs/hintergrund/sample-datei.md)
FS_MKDIR = 0xC009EB00           # FatFs f_mkdir: the blue's card has no KORG/blechtribe until something makes it
FS_OPENDIR, FS_READDIR, FS_CLOSEDIR = 0xC009E660, 0xC009E740, 0xC009E728   # FatFs f_opendir, f_readdir, f_closedir (the boot menu's, tools/patch/script_menu.s)
FOLDER = 0xC0035720             # (string object, id): the card folder the update reads from, "KORG/blechtribe/" with BLECH (measured)
FOLDER_ID = 0x124               # the id the update passes (0x123 in the synth)
STRING_FREE = 0xC00A21D4        # frees such a string object, as the update does after reading it
FIL_SIZE = 0x0C                 # the file size in a FatFs file object (measured on both builds)
WINDOW = (0xC0000000, 0xC8000000)
MIRROR = 0x4000000


def sha(data):
    return hashlib.sha256(data).hexdigest()


def fast_code():
    """The third section. `pack` takes the whole groups of seven bytes, unrolled, and leaves the rest to `pack_group`. `crc_feed`
    is the CRC-32 (polynomial 0xEDB88320, the one of zlib) a byte at a time from a table of 256 words, four bytes to a round; the
    table is made on the first use, after every start (the file area holds FF there, and `crc_feed` looks at the second word)."""
    group = "".join(f"""    ldrb r5, [r1, #{i}]
    tst r5, #0x80
    orrne r4, r4, #{1 << i}
    bic r5, r5, #0x80
    strb r5, [r0, #{i + 1}]
""" for i in range(7))
    step = """    ldrb r4, [r0], #1
    eor r4, r4, r2
    and r4, r4, #255
    ldr r4, [r3, r4, lsl #2]
    eor r2, r4, r2, lsr #8
"""
    return f"""
.org {CODE3_AT:#x}
; r0 = where to put it, r1 = the bytes, r2 = how many; returns r0 behind the packed bytes. Seven bytes become eight: the high bits
; of the seven first, then the seven with bit 7 cleared. Reads a byte and writes the one behind it, as pack_group does, so that
; packing in place works the same. Touches r3 to r6 and r12.
pack:
    cmp r2, #7
    blo pack_group
pack_fast:
    mov r4, #0
{group}    strb r4, [r0]
    add r0, r0, #8
    add r1, r1, #7
    sub r2, r2, #7
    cmp r2, #7
    bhs pack_fast
    b pack_group

; r0 = the bytes, r1 = their count, r2 = the running CRC state (0xFFFFFFFF at the start, the CRC-32 is its complement); returns it in r2.
; Touches r0, r1, r3 and r12.
crc_feed:
    push {{r4, r5, lr}}
    ldr r3, =CRC_TABLE
    ldr r4, [r3, #4]
    ldr r5, =0x77073096
    cmp r4, r5
    blne crc_make
    and r5, r1, #3
crc_head:
    cmp r5, #0
    beq crc_groups
{step}    sub r5, r5, #1
    b crc_head
crc_groups:
    bic r1, r1, #3
    cmp r1, #0
    beq crc_end
crc_group:
{step * 4}    subs r1, r1, #4
    bne crc_group
crc_end:
    pop {{r4, r5, pc}}
.pool
"""


def unlink_body():
    if FS_UNLINK is None:
        # the synth's FatFs has no f_unlink: the file is made anew and closed, so it is left empty (size 0, which the editor
        # reads as no file); a missing one is made empty, a missing folder is status 6
        return """    push {r4, lr}
    mov r1, r0
    ldr r0, =FILE_FIL
    mov r2, #0x0A               ; FA_CREATE_ALWAYS | FA_WRITE
    bl FS_OPEN
    cmp r0, #0
    popne {r4, pc}
    ldr r0, =FILE_FIL
    bl FS_CLOSE
    pop {r4, pc}"""
    return f"    b {FS_UNLINK:#x}"


def info_dev():
    """INFO: FLAG_DEV_ON joins the flags while DEV MODE is on."""
    if not DEV:
        return ""
    return """    ldr r2, =DEV_FLAG
    ldr r2, [r2]
    ldr r12, =DEV_MAGIC
    cmp r2, r12
    orreq r3, r3, #FLAG_DEV_ON
"""


def policy_dev():
    """A region with DEV_OPEN is passed over in the first pass while DEV MODE is on; the mirror pass still refuses it, and so
    do the closed regions inside it, which lack the bit."""
    if not DEV:
        return ""
    return """    tst r3, #DEV_OPEN
    beq policy_class
    ldr r2, =DEV_FLAG
    ldr r2, [r2]
    ldr r12, =DEV_MAGIC
    cmp r2, r12
    beq policy_region
policy_class:
"""


def data_copy():
    """The copy of WRITE DATA. Into the image (only possible with DEV MODE on) with IRQ and FIQ masked, so no task runs half
    old, half new code, then the write buffer drained and the instruction cache cleared. CommandTask runs privileged (EXEC's
    cache code needs that too)."""
    if not DEV:
        return "    bl memcpy\n"
    return """    ldr r3, =IMAGE_END
    cmp r0, r3
    bhs data_copy_plain
    .word 0xE10F4000            ; mrs r4, cpsr
    orr r3, r4, #0xC0
    .word 0xE121F003            ; msr cpsr_c, r3: IRQ and FIQ off
    bl memcpy
    mov r0, #0
    .word 0xEE070F9A            ; mcr p15, 0, r0, c7, c10, 4: drain the write buffer
    .word 0xEE070F15            ; mcr p15, 0, r0, c7, c5, 0: clear the instruction cache
    .word 0xE121F004            ; msr cpsr_c, r4: back as before
    b data_copied
data_copy_plain:
    bl memcpy
data_copied:
"""


def boot_code():
    """The fourth section: the firmware files of the boot menu (tools/patch/script_bootmenu.s), KORG/blechtribe/System/<name>.VSB.
    PLUGIN BEGIN with bit 31 of the offset names one: `boot_name` makes it file 7, refuses the name SYSTEM (any case, so that
    SYSTEM.VSB is never reached; ORIGINAL.BIN never is, the suffix is .VSB) and a write past FILE_LIMIT, and deletes the file
    when the length is 0. FOLDER LIST (0x75) answers one entry of the folder at a time. FX SLOT (0x76) sits here too, for the room."""
    return f"""
.org {BOOT_AT:#x}
; Called from pb_named, the name checked into FILE_NAME, r8 = the offset word with bit 31, r9 = the length. Returns r5 = {BOOT_FILE};
; r8 = -1 for a name or a range it refuses (fbegin_checked answers out of range then). A length of 0 deletes the file with the
; firmware's f_unlink and answers here, as FILE BEGIN answers: status 0, or 6 when the card says no (also a file that is not there).
boot_name:
    mov r5, #{BOOT_FILE}
    ldr r0, =FILE_NAME
    ldr r1, [r0]
    ldr r2, =0xDFDFDFDF         ; letters to upper case; no other character of a name turns into a letter
    and r1, r1, r2
    ldr r3, =0x54535953         ; "SYST"
    cmp r1, r3
    ldrbeq r1, [r0, #4]
    biceq r1, r1, #0x20
    cmpeq r1, #0x45             ; "E"
    ldrbeq r1, [r0, #5]
    biceq r1, r1, #0x20
    cmpeq r1, #0x4D             ; "M"
    ldrbeq r1, [r0, #6]
    cmpeq r1, #0
    mvneq r8, #0
    bxeq lr
    bic r0, r8, #0x80000000
    adds r0, r0, r9
    mvncs r8, #0
    bxcs lr
    ldr r1, =FILE_LIMIT
    cmp r0, r1
    mvnhi r8, #0
    bxhi lr
    cmp r9, #0
    bxne lr
    bl boot_path
bn_unlink:
    ldr r0, =FILE_PATH
    bl fs_unlink
    cmp r0, #0
    moveq r0, #{STATUS_OK}
    movne r0, #{STATUS_FILE}
    bic r8, r8, #0x80000000
    b fbegin_reply

; Called from pb_named, the name checked into FILE_NAME, r8 = the offset word with bit 30, r9 = the length. Returns r5 = {MEDIA_BMP}
; (.bmp) or {MEDIA_BLLA} (.blla, bit 29) and r8 = the offset; r8 = -1 for bit 31 as well or a range past MEDIA_LIMIT (fbegin_checked
; answers out of range then). A length of 0 deletes the file and answers here, as boot_name does.
media_name:
    tst r8, #0x80000000
    mvnne r8, #0
    bxne lr
    mov r5, #{MEDIA_BMP}
    tst r8, #{FILE_BLLA:#x}
    movne r5, #{MEDIA_BLLA}
    bic r8, r8, #{FILE_MEDIA | FILE_BLLA:#x}
    adds r0, r8, r9
    mvncs r8, #0
    bxcs lr
    cmp r0, #{MEDIA_LIMIT:#x}
    mvnhi r8, #0
    bxhi lr
    cmp r9, #0
    bxne lr
    mov r0, r5
    bl media_path
    b bn_unlink

; file_path for 7 and up: 8 e2sFx.all (doom_path copies it), {BOOT_FILE} the boot menu's folder, {MEDIA_BMP} and {MEDIA_BLLA} SD:KORG/blechtribe/Media/<FILE_NAME>
; with .bmp or .blla, {REC_FILE} a take of the native recording (rec_path, which touches r12 too). Touches r0 to r3.
path_high:
    cmp r0, #8
    ldreq r1, =fx_name
    beq dp_go
    cmp r0, #{BOOT_FILE}
    beq boot_path
    cmp r0, #{REC_FILE}
    beq rec_path
media_path:
    ldr r1, =media_prefix
    ldr r2, =media_bmp
    cmp r0, #{MEDIA_BLLA}
    bne named_path
    ldr r2, =media_blla
    ldr r3, =OFF_FILE           ; written, read back or deleted now: the runtime looks for poweroff.blla again a moment later
    mvn r0, #{OFF_WAIT - 1}
    str r0, [r3]
    b named_path

; file_path for {BOOT_FILE}: SD:KORG/blechtribe/System/<FILE_NAME>.VSB into FILE_PATH, the folder the boot menu lists. Touches r0 to r3.
boot_path:
    ldr r1, =boot_prefix
    ldr r2, =boot_suffix
; r1 = the folder with its slash, r2 = the suffix: FILE_PATH = r1, FILE_NAME, r2
named_path:
    ldr r0, =FILE_PATH
bp_prefix:
    ldrb r3, [r1], #1
    cmp r3, #0
    strbne r3, [r0], #1
    bne bp_prefix
    ldr r1, =FILE_NAME
bp_name:
    ldrb r3, [r1], #1
    cmp r3, #0
    strbne r3, [r0], #1
    bne bp_name
    mov r1, r2
bp_suffix:
    ldrb r3, [r1], #1
    strb r3, [r0], #1
    cmp r3, #0
    bne bp_suffix
    bx lr

; FOLDER LIST: an index n and a folder ({LIST_MEDIA} Media, any other System). Answers entry n of SD:KORG/blechtribe/System or Media in folder order (0 the first; folders and every name
; count, the editor picks the .VSB files): status, n, size, attribute, then {LIST_NAME} bytes of the name, the long one when there is one
; and it fits, else the short one, zero bytes behind. Status 3 when the folder has no entry n, 6 when the card says no, the FatFs
; result in the attribute word then (FR_NO_PATH: no folder).
do_flist:
    ldr r8, [r6, #S_REQ]
    ldr r10, [r6, #S_REQ + 4]   ; read now: a request queued behind this one may take S_REQ while the card answers
    ldr r11, =BUF_END - {LIST_SIZE}
    mov r1, #0
    mov r2, #{LIST_SIZE}
fl_zero:
    subs r2, r2, #4
    str r1, [r11, r2]
    bne fl_zero
    str r8, [r11, #4]
    mov r4, #{STATUS_RANGE}
    cmp r8, #{LIST_MAX:#x}
    bhs fl_reply
    mov r4, #{STATUS_FILE}
    ldr r0, =FL_DIR
    ldr r1, =boot_folder
    cmp r10, #{LIST_MEDIA}
    ldreq r1, =media_folder
    bl FS_OPENDIR
    cmp r0, #0
    strne r0, [r11, #12]
    bne fl_reply
    mov r9, r8                  ; entries still to pass
fl_next:
    ldr r1, =FL_INFO
    ldr r0, =FL_LFN
    str r0, [r1, #0x18]         ; FILINFO: long name pointer +0x18, its size +0x1C
    mov r2, #{LIST_NAME}
    str r2, [r1, #0x1C]
    mov r2, #0
    strb r2, [r0]
    ldr r0, =FL_DIR
    bl FS_READDIR
    cmp r0, #0
    strne r0, [r11, #12]
    bne fl_close
    ldr r1, =FL_INFO
    ldrb r0, [r1, #9]           ; the short name: empty at the end of the folder
    cmp r0, #0
    moveq r4, #{STATUS_RANGE}
    beq fl_close
    subs r9, r9, #1
    bpl fl_next
    ldr r0, [r1]                ; size +0, attribute +8
    str r0, [r11, #8]
    ldrb r0, [r1, #8]
    str r0, [r11, #12]
    ldr r2, =FL_LFN
    ldrb r0, [r2]
    cmp r0, #0
    addeq r2, r1, #9
    add r0, r11, #16
    mov r3, #{LIST_NAME - 1}
fl_copy:
    ldrb r12, [r2], #1
    cmp r12, #0
    strbne r12, [r0], #1
    subsne r3, r3, #1
    bne fl_copy
    mov r4, #{STATUS_OK}
fl_close:
    ldr r0, =FL_DIR
    bl FS_CLOSEDIR
fl_reply:
    str r4, [r11]
    mov r0, #{REPLY_LIST}
    mov r1, r11
    mov r2, #{LIST_SIZE}
    ldr r3, =BUF
    b reply_tail

; FX SLOT: kind, slot. The runtime's fx_slot_request (tools/patch/fx_card.s) checks both and grows the menu; it left its address
; behind FX_SLOT_MAGIC at FX_SLOT_VEC at power-on. Without that entry the answer is refused and the menus stay as they are.
; Answers status, kind, slot and the length of that menu now (0 when refused here).
do_fxslot:
    mov r4, #{STATUS_REFUSED}
    mov r9, #0
    ldr r2, =FX_SLOT_VEC
    ldr r3, [r2]
    ldr r12, =FX_SLOT_MAGIC
    cmp r3, r12
    bne fxs_reply
    ldr r12, [r2, #4]
    tst r12, #3
    bne fxs_reply
    ldr r0, [r6, #S_REQ]
    ldr r1, [r6, #S_REQ + 4]
    blx r12                     ; -> r0 the status, r1 the menu's length
    mov r4, r0
    mov r9, r1
fxs_reply:
    add r11, r6, #S_RAW
    str r4, [r11]
    ldr r0, [r6, #S_REQ]
    str r0, [r11, #4]
    ldr r0, [r6, #S_REQ + 4]
    str r0, [r11, #8]
    str r9, [r11, #12]
    mov r0, #{REPLY_SLOT}
    mov r1, r11
    mov r2, #16
    add r3, r6, #S_OUT
    b reply_tail

; TRANSFER: the bytes the host is about to write in this and the coming file writes and copies, 0 when it is done or gives up. For the
; box on the display (tools/patch/script_transfer.s), nothing else reads it. Answers status and the number.
do_transfer:
    ldr r1, [r6, #S_REQ]
    mov r0, #0xFF
    bl transfer_note
    mov r0, #{STATUS_OK}
    str r0, [r6, #S_RAW]
    str r1, [r6, #S_RAW + 4]
    mov r0, #{REPLY_TRANSFER}
    add r1, r6, #S_RAW
    mov r2, #8
    add r3, r6, #S_OUT
    b reply_tail

; From data_file, Z set when the block reads back right: r5 = which file, r9 = its bytes.
transfer_data:
    add r0, r5, #1
    mov r1, r9
    bleq transfer_note
    b data_reply

; r0 and r1 for the runtime's transfer_note, which left its address behind TR_MAGIC at TR_VEC at power-on. Touches nothing but the flags.
transfer_note:
    push {{r0, r1, r2, r3, r12, lr}}
    ldr r12, =TR_VEC
    ldr r2, [r12]
    ldr r3, =TR_MAGIC
    cmp r2, r3
    ldreq r12, [r12, #4]
    blxeq r12
    pop {{r0, r1, r2, r3, r12, pc}}
.pool
boot_folder:
    .asciz "SD:KORG/blechtribe/System"
boot_prefix:
    .asciz "SD:KORG/blechtribe/System/"
boot_suffix:
    .asciz ".VSB"
media_folder:
    .asciz "SD:KORG/blechtribe/Media"
media_prefix:
    .asciz "SD:KORG/blechtribe/Media/"
media_bmp:
    .asciz ".bmp"
media_blla:
    .asciz ".blla"
.align 4
"""


def source():
    return f"""
.equ PANEL, {PANEL:#x}
.equ FX_SLOT_VEC, {FX_SLOT_VEC:#x}
.equ FX_SLOT_MAGIC, {FX_SLOT_MAGIC:#x}
.equ TR_VEC, {TR_VEC:#x}
.equ TR_MAGIC, {TR_MAGIC:#x}
.equ KILL, {KILL_SWITCH:#x}
.equ DESC, {DESC:#x}
.equ FLAG, {FLAG:#x}
.equ CHANNEL, {CHANNEL:#x}
.equ PORT_OF, {PORT_OF:#x}
.equ TX_BEGIN, {TX_BEGIN:#x}
.equ TX_SEND, {TX_SEND:#x}
.equ TX_END, {TX_END:#x}
.equ MODEL, {MODEL:#x}
.equ FLASH_OBJ, {FLASH_OBJ:#x}
.equ FLASH_READ, {FLASH_READ:#x}
.equ FS_OPEN, {FS_OPEN:#x}
.equ FS_READ, {FS_READ:#x}
.equ FS_WRITE, {FS_WRITE:#x}
.equ FS_CLOSE, {FS_CLOSE:#x}
.equ FS_LSEEK, {FS_LSEEK:#x}
.equ FS_MKDIR, {FS_MKDIR:#x}
.equ FS_OPENDIR, {FS_OPENDIR:#x}
.equ FS_READDIR, {FS_READDIR:#x}
.equ FS_CLOSEDIR, {FS_CLOSEDIR:#x}
.equ FL_DIR, {FL_DIR:#x}
.equ FL_INFO, {FL_INFO:#x}
.equ FL_LFN, {FL_LFN:#x}
.equ FOLDER, {FOLDER:#x}
.equ FOLDER_ID, {FOLDER_ID:#x}
.equ STRING_FREE, {STRING_FREE:#x}
.equ FIL_SIZE, {FIL_SIZE:#x}
.equ FILE_FIL, {FILE_AREA:#x}
.equ FILE_BR, {FILE_AREA + 0x240:#x}
.equ FILE_PATH, {FILE_AREA + 0x280:#x}
.equ FILE_NAME, {FILE_AREA + 0x300:#x}
.equ OFF_FILE, {OFF_FILE:#x}
.equ FILE_FR, {FILE_AREA + 0x244:#x}
.equ FR_SHORT, {FR_SHORT:#x}
.equ NAME_MAX, {NAME_MAX}
.equ FILE_LIMIT, {FILE_LIMIT:#x}
.equ FX_LIMIT, {FX_LIMIT:#x}
.equ SAMPLE_LIMIT, {SAMPLE_LIMIT:#x}
.equ COPY_MAX, {COPY_MAX:#x}
.equ COPY_CHUNK, {COPY_CHUNK:#x}
.equ FILE_FIL2, {FILE_FIL2:#x}
.equ REC_NUM, {REC_NUM:#x}
.equ REC_MAX, {REC_MAX}
.equ NATIVE_RECORDING, {NATIVE_RECORDING:#x}
.equ NR_MAGIC, {NR_MAGIC:#x}
.equ NR_CONTEXT, {NR_CONTEXT}
.equ NR_NUMBER, {NR_NUMBER}
.equ REC_FILE, {REC_FILE}
.equ S_MODE, {S_MODE}
.equ FLASH_MAX, {FLASH_MAX:#x}
.equ FLASH_LIMIT, {FLASH_LIMIT:#x}
.equ CLASSIFY_BACK, {CLASSIFY_BACK:#x}
.equ PROCESS_BACK, {PROCESS_BACK:#x}
.equ TABLE, {TABLE_AT:#x}
.equ STATE, {STATE:#x}
.equ BUF, {BUF:#x}
.equ BUF_END, {BUF_END:#x}
.equ MAX_BLOCK, {MAX_BLOCK:#x}
.equ MAGIC, {PENDING_MAGIC:#x}
.equ WIN_START, {WINDOW[0]:#x}
.equ WIN_END, {WINDOW[1]:#x}
.equ MIRROR, {MIRROR:#x}
.equ HALF, {WINDOW[0] + MIRROR:#x}
.equ S_ADDR, {S_ADDR}
.equ S_LEN, {S_LEN}
.equ S_CRC, {S_CRC}
.equ S_REQ, {S_REQ}
.equ S_RAW, {S_RAW}
.equ S_OUT, {S_OUT}
.equ FLAGS, {FLAGS}
.equ DEV_FLAG, {DEV_FLAG:#x}
.equ DEV_MAGIC, {DEV_MAGIC:#x}
.equ DEV_OPEN, {DEV_OPEN:#x}
.equ FLAG_DEV_ON, {FLAG_DEV_ON:#x}
.equ IMAGE_END, {IMAGE_END:#x}
.equ EXEC_START, {EXEC_START:#x}
.equ EXEC_END, {EXEC_END:#x}
.equ HT_FIRST, {HACKTRIBE_FIRST:#x}
.equ HT_FLASH_WRITE, {HACKTRIBE_FLASH_WRITE:#x}
.equ VERSION, {PROTOCOL_VERSION}
.equ CRC_TABLE, {CRC_TABLE:#x}
.equ S_STREAM, {S_STREAM}
.equ S_SOFF, {S_SOFF}
.equ S_SLEN, {S_SLEN}
.equ STREAM_MAX, {STREAM_MAX}

.org {CODE_AT:#x}

; ---- hook 1: the function byte ------------------------------------------------------------------------------------
; Entered instead of the first instruction of the function at 0xC0026A8C. r0 = the parser's state object, r1 = the function byte.
; It returns the state the parser goes on in. For anything but our function bytes and Hacktribe's it is the original instruction and the original function.
classify_hook:
    sub r2, r1, #0x60
    cmp r2, #8
    blo classify_ours
    cmp r1, #{FUNC_EXEC}
    beq classify_ours
    sub r2, r1, #{FUNC_COPY}
    cmp r2, #7
    blo classify_ours
    sub r2, r1, #HT_FIRST
    cmp r2, #6
    blo classify_hacktribe
classify_original:
    cmp r1, #0x1c
    b CLASSIFY_BACK

; Hacktribe's 0x52 to 0x57 go on only with EXIT held at power-on, the flash write 0x56 never
classify_hacktribe:
    cmp r1, #HT_FLASH_WRITE
    beq classify_drop
    push {{r0, lr}}
    bl killed                   ; touches r0 only
    mov r12, r0
    pop {{r0, lr}}
    cmp r12, #0
    bne classify_original
classify_drop:
    strb r1, [r0]
    mvn r3, #0
    strb r3, [r0, #0x10]
    mov r0, #0
    bx lr

classify_ours:
    push {{r4, lr}}
    mov r4, r0
    strb r1, [r4, #0x10]
    strb r1, [r4]
    bl killed
    cmp r0, #0
    bne classify_reject
    ldr r3, =DESC
    ldr r12, =STATE
    cmp r1, #0x60
    beq classify_empty
    cmp r1, #0x63
    beq classify_data
    add r0, r12, #S_REQ
    cmp r1, #0x62
    cmpne r1, #0x66
    moveq r2, #12
    movne r2, #8
    cmp r1, #0x67
    moveq r2, #12+NAME_MAX
    cmp r1, #{FUNC_COPY}
    moveq r2, #12
    cmp r1, #{FUNC_STREAM}
    moveq r2, #12
    cmp r1, #{FUNC_DELETE}
    cmpne r1, #{FUNC_TRANSFER}
    moveq r2, #4
    cmp r1, #{FUNC_CRC}
    moveq r2, #8
    b classify_receive
classify_data:
    ldr r2, [r12]
    ldr r0, =MAGIC
    cmp r2, r0
    bne classify_reject
    ldr r2, [r12, #S_LEN]
    ldr r0, =BUF
classify_receive:
    str r0, [r4, #4]
    str r0, [r3]
    str r2, [r3, #4]
    mov r2, #0
    str r2, [r3, #8]
    strb r2, [r3, #0x10]
    strb r2, [r3, #0x11]
    mov r0, #0x1e
    pop {{r4, pc}}
classify_empty:
    ldr r3, =FLAG
    mov r2, #1
    strb r2, [r3]
    mov r0, #0
    pop {{r4, pc}}
classify_reject:
    mvn r3, #0
    strb r3, [r4, #0x10]
    mov r0, #0
    pop {{r4, pc}}
.pool

; r0 = 1 when EXIT was held at power-on (or the panel object is not there yet); touches r0 only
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
.pool

; ---- hook 2: the message --------------------------------------------------------------------------------------------
; Entered instead of the first instruction of the function at 0xC0026418, r0 = the received message, byte 0 its function.
; Hacktribe's 0x52 to 0x57 are dropped here as in the first hook, should one get this far: with EXIT held at power-on they run, 0x56 never.
process_hook:
    ldrb r12, [r0]
    cmp r12, #HT_FLASH_WRITE
    bxeq lr
    sub r12, r12, #HT_FIRST
    cmp r12, #6
    blo process_hacktribe
    ldrb r12, [r0]
    cmp r12, #{FUNC_EXEC}
    beq process_ours
    sub r12, r12, #{FUNC_COPY}
    cmp r12, #7
    blo process_ours
    add r12, r12, #{FUNC_COPY - 0x60}
    cmp r12, #8
    blo process_ours
process_original:
    push {{r0, r1, r2, r3, r4, r5, r6, lr}}
    b PROCESS_BACK

process_hacktribe:
    push {{r0, lr}}
    bl killed                   ; touches r0 only
    mov r12, r0
    pop {{r0, lr}}
    cmp r12, #0
    bne process_original
    bx lr

process_ours:
    push {{r3, r4, r5, r6, r7, r8, r9, r10, r11, lr}}
    mov r4, r0
    bl killed
    cmp r0, #0
    bne process_done
    ldrb r5, [r4]
    ldr r6, =STATE
    mov r0, r4
    bl PORT_OF
    mov r7, r0
    cmp r5, #0x60
    beq do_info
    cmp r5, #0x61
    beq do_read
    cmp r5, #0x62
    beq do_begin
    cmp r5, #0x64
    beq do_flash
    cmp r5, #0x65
    beq do_fread
    cmp r5, #0x66
    beq do_fbegin
    cmp r5, #0x67
    beq do_pbegin
    cmp r5, #{FUNC_COPY}
    beq do_fcopy
    cmp r5, #{FUNC_DELETE}
    beq do_fdelete
    cmp r5, #{FUNC_CRC}
    beq do_fcrc
    cmp r5, #{FUNC_STREAM}
    beq do_fstream
    cmp r5, #{FUNC_EXEC}
    beq do_exec
    cmp r5, #{FUNC_LIST}
    beq do_flist
    cmp r5, #{FUNC_SLOT}
    beq do_fxslot
    cmp r5, #{FUNC_TRANSFER}
    beq do_transfer
    b do_data
process_done:
    pop {{r3, r4, r5, r6, r7, r8, r9, r10, r11, pc}}
.pool

; INFO: status, version, flags, largest block, CRC-32 of the table, 0
do_info:
    add r8, r6, #S_RAW
    mov r3, #0
    str r3, [r8]
    mov r3, #VERSION
    str r3, [r8, #4]
    ldr r3, =FLAGS
{info_dev()}    str r3, [r8, #8]
    ldr r3, =MAX_BLOCK
    str r3, [r8, #12]
    ldr r0, =TABLE
    ldr r1, [r0]
    add r1, r1, r1, lsl #1
    ldr r2, [r0, #4]
    add r2, r2, r2, lsl #2
    add r1, r1, r2
    add r1, r1, #2
    lsl r1, r1, #2
    bl crc32
    str r0, [r8, #16]
    ldr r3, =FLASH_MAX
    str r3, [r8, #20]
    mov r0, #{REPLY_INFO}
    mov r1, r8
    mov r2, #24
    add r3, r6, #S_OUT
    b reply_tail

; READ: the bytes go into the end of BUF behind four words, the CRC is taken over that copy, the reply is packed in place
do_read:
    ldr r8, [r6, #S_REQ]
    ldr r9, [r6, #S_REQ + 4]
    mov r0, r8
    mov r1, r9
    mov r2, #0
    bl policy
    cmp r0, #0
    bne read_failed
    ldr r10, =BUF_END
    sub r10, r10, r9
    bic r10, r10, #3
    mov r0, r10
    mov r1, r8
    mov r2, r9
    bl memcpy
    mov r0, r10
    mov r1, r9
    bl crc32
    sub r11, r10, #16
    str r0, [r11, #12]
    mov r3, #0
    str r3, [r11]
    str r8, [r11, #4]
    str r9, [r11, #8]
    mov r0, #{REPLY_READ}
    mov r1, r11
    add r2, r9, #16
    ldr r3, =BUF
    b reply_tail
read_failed:
    add r11, r6, #S_RAW
    str r0, [r11]
    str r8, [r11, #4]
    str r9, [r11, #8]
    mov r3, #0
    str r3, [r11, #12]
    mov r0, #{REPLY_READ}
    mov r1, r11
    mov r2, #16
    add r3, r6, #S_OUT
    b reply_tail

; FLASH READ: address, length. Reads the flash through the firmware's own read function into the end of BUF, like READ does with RAM,
; and answers status, address, length, CRC-32 and the bytes. The only thing that is checked is the range: 1 to FLASH_MAX bytes,
; wholly below FLASH_LIMIT (no carry). Nothing here writes or erases; the reply is the whole effect. Status 3 range, 4 the flash
; function did not report success.
do_flash:
    ldr r8, [r6, #S_REQ]
    ldr r9, [r6, #S_REQ + 4]
    mov r4, #{STATUS_RANGE}
    cmp r9, #0
    beq flash_failed
    ldr r3, =FLASH_MAX
    cmp r9, r3
    bhi flash_failed
    adds r0, r8, r9
    bcs flash_failed
    ldr r3, =FLASH_LIMIT
    cmp r0, r3
    bhi flash_failed
    ldr r10, =BUF_END
    sub r10, r10, r9
    bic r10, r10, #3
    bl FLASH_OBJ
    mov r1, r10
    mov r2, r8
    mov r3, r9
    bl FLASH_READ
    cmp r0, #1
    movne r4, #{STATUS_FLASH}
    bne flash_failed
    mov r0, r10
    mov r1, r9
    bl crc32
    sub r11, r10, #16
    str r0, [r11, #12]
    mov r3, #0
    str r3, [r11]
    str r8, [r11, #4]
    str r9, [r11, #8]
    mov r0, #{REPLY_FLASH}
    mov r1, r11
    add r2, r9, #16
    ldr r3, =BUF
    b reply_tail
flash_failed:
    add r11, r6, #S_RAW
    str r4, [r11]
    str r8, [r11, #4]
    str r9, [r11, #8]
    mov r3, #0
    str r3, [r11, #12]
    mov r0, #{REPLY_FLASH}
    mov r1, r11
    mov r2, #16
    add r3, r6, #S_OUT
    b reply_tail
.pool

; WRITE BEGIN: the range is checked now, so that a refusal comes before the bytes are sent, and kept for the DATA that follows
do_begin:
    ldr r8, [r6, #S_REQ]
    ldr r9, [r6, #S_REQ + 4]
    ldr r10, [r6, #S_REQ + 8]
    mov r3, #0
    str r3, [r6]
    str r3, [r6, #S_MODE]
    mov r0, r8
    mov r1, r9
    mov r2, #1
    bl policy
    cmp r0, #0
    bne begin_reply
    str r8, [r6, #S_ADDR]
    str r9, [r6, #S_LEN]
    str r10, [r6, #S_CRC]
    ldr r3, =MAGIC
    str r3, [r6]
begin_reply:
    add r11, r6, #S_RAW
    str r0, [r11]
    str r8, [r11, #4]
    str r9, [r11, #8]
    mov r0, #{REPLY_BEGIN}
    mov r1, r11
    mov r2, #12
    add r3, r6, #S_OUT
    b reply_tail
.pool

; EXEC: address, argument. Only a word of the stub buffer that the table lets the editor write; the write buffer is drained and the
; instruction cache cleared first, so the code just written is what runs. Answers status, address and r0 of the code (0 when refused).
do_exec:
    ldr r8, [r6, #S_REQ]
    mov r9, #0
    mov r4, #{STATUS_REFUSED}
    tst r8, #3
    bne exec_reply
    ldr r3, =EXEC_START
    cmp r8, r3
    blo exec_reply
    ldr r3, =EXEC_END - 4
    cmp r8, r3
    bhi exec_reply
    mov r0, r8
    mov r1, #4
    mov r2, #1
    bl policy
    cmp r0, #0
    bne exec_reply
    .word 0xEE070F9A            ; mcr p15, 0, r0, c7, c10, 4: drain the write buffer (r0 is 0)
    .word 0xEE070F15            ; mcr p15, 0, r0, c7, c5, 0: clear the instruction cache
    ldr r0, [r6, #S_REQ + 4]
    blx r8
    mov r9, r0
    mov r4, #{STATUS_OK}
exec_reply:
    add r11, r6, #S_RAW
    str r4, [r11]
    str r8, [r11, #4]
    str r9, [r11, #8]
    mov r0, #{REPLY_EXEC}
    mov r1, r11
    mov r2, #12
    add r3, r6, #S_OUT
    b reply_tail
.pool

; WRITE DATA: CRC of what arrived, the range again, the copy, the CRC of what is there now
do_data:
    ldr r0, [r6]
    ldr r1, =MAGIC
    cmp r0, r1
    bne process_done
    ldr r8, [r6, #S_ADDR]
    ldr r9, [r6, #S_LEN]
    ldr r10, [r6, #S_CRC]
    mov r0, #0
    str r0, [r6]
    ldr r0, =BUF
    mov r1, r9
    bl crc32
    mov r11, r0
    cmp r11, r10
    movne r4, #{STATUS_BAD_CRC}
    bne data_reply
    ldr r0, [r6, #S_MODE]
    sub r0, r0, #1
    cmp r0, #{MEDIA_BLLA + 1}                 ; a file of file_path (0 to {MEDIA_BLLA}); S_MODE 0 (a RAM write) makes it -1
    blo data_file
    mov r0, r8
    mov r1, r9
    mov r2, #1
    bl policy
    movs r4, r0
    movne r11, #0
    bne data_reply
    mov r0, r8
    ldr r1, =BUF
    mov r2, r9
{data_copy()}    bl upload_crc
    mov r11, r0
    cmp r11, r10
    moveq r4, #{STATUS_OK}
    movne r4, #{STATUS_VERIFY}
    b data_reply
; the declared write goes to the update file: written, closed, then read back from the card for the CRC
data_file:
    ldr r5, [r6, #S_MODE]
    sub r5, r5, #1              ; which file
    mov r0, #0
    str r0, [r6, #S_MODE]
    mov r0, r5
    bl file_path
    ldr r0, =FILE_FIL
    ldr r1, =FILE_PATH
    cmp r8, #0
    moveq r2, #0x0A             ; FA_CREATE_ALWAYS | FA_WRITE: the first block makes the file anew
    movne r2, #0x03             ; FA_OPEN_EXISTING | FA_READ | FA_WRITE
    cmp r5, #3
    moveq r2, #0x13             ; the sample file: opened or made, never cut by a block at offset 0 (that one is its header)
    bl fs_open
    cmp r0, #0
    beq data_file_open
    cmp r0, #5                  ; FR_NO_PATH on the first block: make the folders of the path, then once more
    cmpeq r8, #0
    bne data_file_error
    bl make_folders
    ldr r0, =FILE_FIL
    ldr r1, =FILE_PATH
    mov r2, #0x0A
    bl fs_open
    cmp r0, #0
    bne data_file_error
data_file_open:
    ldr r0, =FILE_FIL
    mov r1, r8
    bl FS_LSEEK
    cmp r0, #0
    bne data_file_close
    ldr r0, =FILE_FIL
    ldr r1, =BUF
    mov r2, r9
    ldr r3, =FILE_BR
    bl FS_WRITE
    cmp r0, #0
    bne data_file_close
    ldr r0, =FILE_BR
    ldr r0, [r0]
    cmp r0, r9
    movne r0, #FR_SHORT
    bne data_file_close
    ldr r0, =FILE_FIL
    bl FS_CLOSE
    cmp r0, #0
    bne data_file_error
    mov r0, r8
    mov r1, r9
    mov r2, r5
    bl file_read_back
    cmp r0, #0
    bne data_file_fr
    ldr r0, =BUF_END
    sub r0, r0, r9
    bic r0, r0, #3
    mov r1, r9
    bl crc32
    mov r11, r0
    cmp r11, r10
    moveq r4, #{STATUS_OK}
    movne r4, #{STATUS_VERIFY}
    b transfer_data             ; counts the block when it is on the card, then data_reply
data_file_close:
    mov r4, r0
    ldr r0, =FILE_FIL
    bl FS_CLOSE
    mov r0, r4
    b data_file_error
data_file_fr:
    ldr r0, =FILE_FR
    ldr r0, [r0]
data_file_error:
    mov r4, #{STATUS_FILE}
    mov r11, r0                 ; with status 6 the CRC word carries the FatFs result, or FR_SHORT
data_reply:
    add r0, r6, #S_RAW
    str r4, [r0]
    str r8, [r0, #4]
    str r9, [r0, #8]
    str r11, [r0, #12]
    mov r1, r0
    mov r0, #{REPLY_DATA}
    mov r2, #16
    add r3, r6, #S_OUT
reply_tail:
    bl send_reply
    b process_done
.pool

.pool

; FILE BEGIN: offset, length, CRC: the range is checked now and the write declared for the file; the DATA that follows carries the bytes
do_fbegin:
    ldr r8, [r6, #S_REQ]
    ldr r9, [r6, #S_REQ + 4]
    ldr r10, [r6, #S_REQ + 8]
    mov r3, #0
    str r3, [r6]
    bl sel_file                 ; which file into r5 (the function byte is not needed any more), the offset into r8
fbegin_checked:
    ldr r10, [r6, #S_REQ + 8]
    mov r0, #{STATUS_RANGE}
    cmp r9, #0
    beq fbegin_reply
    ldr r3, =MAX_BLOCK
    cmp r9, r3
    bhi fbegin_reply
    adds r3, r8, r9
    bcs fbegin_reply
    ldr r2, =FILE_LIMIT
    cmp r5, #3
    ldrhs r2, =SAMPLE_LIMIT
    cmp r5, #8
    ldreq r2, =FX_LIMIT
    cmp r3, r2
    bhi fbegin_reply
    str r8, [r6, #S_ADDR]
    str r9, [r6, #S_LEN]
    str r10, [r6, #S_CRC]
    add r0, r5, #1
    str r0, [r6, #S_MODE]
    mov r1, #0
    bl transfer_note            ; the box on the display
    ldr r3, =MAGIC
    str r3, [r6]
    mov r0, #{STATUS_OK}
fbegin_reply:
    add r11, r6, #S_RAW
    str r0, [r11]
    str r8, [r11, #4]
    str r9, [r11, #8]
    mov r0, #{REPLY_FBEGIN}
    mov r1, r11
    mov r2, #12
    add r3, r6, #S_OUT
    b reply_tail

; PLUGIN BEGIN: offset, length, CRC, the name. The name is checked and kept for the path, then it is a FILE BEGIN of file 2.
do_pbegin:
    ldr r8, [r6, #S_REQ]
    ldr r9, [r6, #S_REQ + 4]
    mov r3, #0
    str r3, [r6]
    add r1, r6, #S_REQ + 12      ; the name as received (it reaches over S_MODE and S_RAW, both written only after it is copied)
    ldr r2, =FILE_NAME
    mov r3, #0                   ; characters
    mov r0, #{STATUS_RANGE}
pb_char:
    ldrb r12, [r1, r3]
    cmp r12, #0
    beq pb_end
    cmp r12, #0x2D               ; "-"
    cmpne r12, #0x5F             ; "_"
    beq pb_ok
    sub r10, r12, #0x30
    cmp r10, #10
    blo pb_ok
    orr r10, r12, #0x20
    sub r10, r10, #0x61
    cmp r10, #26
    bhs fbegin_reply
pb_ok:
    strb r12, [r2, r3]
    add r3, r3, #1
    cmp r3, #NAME_MAX
    blo pb_char
pb_end:
    cmp r3, #0
    beq fbegin_reply
    mov r12, #0
    strb r12, [r2, r3]
pb_rest:                         ; zero bytes only behind the name
    cmp r3, #NAME_MAX
    bhs pb_named
    ldrb r12, [r1, r3]
    cmp r12, #0
    bne fbegin_reply
    add r3, r3, #1
    b pb_rest
pb_named:
    mov r5, #2
    tst r8, #0x40000000          ; bit 30: a Media file (media_name, which may answer itself)
    blne media_name
    tst r8, #0x80000000          ; bit 31: a firmware file of the boot menu (boot_name, which may answer itself)
    blne boot_name
    bic r8, r8, #0x80000000
    str r8, [r6, #S_REQ]
    b fbegin_checked

; FILE READ: offset, length (0 asks for the size only). The bytes go into the end of BUF behind five words, like READ;
; at the end of the file fewer come back, the length word says how many.
do_fread:
    ldr r8, [r6, #S_REQ]
    ldr r9, [r6, #S_REQ + 4]
    mov r0, #0
    str r0, [r6, #S_STREAM]
fread_go:
    str r8, [r6, #S_SOFF]
    str r9, [r6, #S_SLEN]
    bl sel_file                 ; which file, the offset into r8
    mov r11, r5
    cmp r11, #9
    beq rec_fread               ; bits 31, 30 and 29: a take in SD:Recordings
    mov r4, #{STATUS_RANGE}
    mov r5, #0
    ldr r3, =MAX_BLOCK
    cmp r9, r3
    bhi fread_failed
    adds r3, r8, r9
    bcs fread_failed
    ldr r2, =FILE_LIMIT
    cmp r11, #3
    ldrhs r2, =SAMPLE_LIMIT
    cmp r3, r2
    bhi fread_failed
fread_file:
    mov r0, r8
    mov r1, r9
    mov r2, r11
    mov r10, r9                 ; the length asked for: S_REQ may hold the next request by the time the card has answered
    bl file_read_back
fread_back:
    mov r4, r0
    ldr r5, =FILE_FIL
    ldr r5, [r5, #FIL_SIZE]
    cmp r4, #0
    movne r5, #0
    bne fread_failed
    ldr r9, =FILE_BR
    ldr r9, [r9]
    ldr r3, =BUF_END
    sub r10, r3, r10
    bic r10, r10, #3
    mov r0, r10
    mov r1, r9
    bl crc32
    sub r11, r10, #20
    str r0, [r11, #12]
    mov r3, #0
    str r3, [r11]
    str r8, [r11, #4]
    str r9, [r11, #8]
    str r5, [r11, #16]
    mov r0, #{REPLY_FREAD}
    mov r1, r11
    add r2, r9, #20
    ldr r3, =BUF
    bl send_reply
    ldr r0, [r6, #S_STREAM]     ; a stream goes on with the next block, unless this one was the last or came up short (end of the file)
    subs r0, r0, #1
    bls process_done
    str r0, [r6, #S_STREAM]
    ldr r1, [r6, #S_SLEN]
    cmp r9, r1
    bne process_done
    ldr r8, [r6, #S_SOFF]
    add r8, r8, r1
    mov r9, r1
    b fread_go
fread_failed:
    add r11, r6, #S_RAW
    str r4, [r11]
    str r8, [r11, #4]
    mov r3, #0
    str r3, [r11, #8]
    cmp r4, #{STATUS_FILE}
    ldreq r3, =FILE_FR          ; with status 6 the CRC word carries the FatFs result
    ldreq r3, [r3]
    str r3, [r11, #12]
    str r5, [r11, #16]
    mov r0, #{REPLY_FREAD}
    mov r1, r11
    mov r2, #20
    add r3, r6, #S_OUT
    b reply_tail
.pool

; FILE READ STREAM: offset, length, count (1 to STREAM_MAX). The same answer as FILE READ for each of count blocks, one behind the other, from
; this one request: the host sends nothing while they come, so no request of its can arrive while a reply holds the parser. It ends early
; with the block that comes up short (end of the file) or with a failure, which is answered as FILE READ answers it.
do_fstream:
    ldr r8, [r6, #S_REQ]
    ldr r9, [r6, #S_REQ + 4]
    ldr r0, [r6, #S_REQ + 8]
    str r0, [r6, #S_STREAM]
    sub r1, r0, #1
    cmp r1, #STREAM_MAX
    blo fread_go
    mov r4, #{STATUS_RANGE}
    mov r5, #0
    b fread_failed

; r0 = offset, r1 = length, r2 = which file: its bytes from there into the end of BUF (rounded down to a word, as READ does), the
; count in FILE_BR and the size in the file object; returns r0 = 0, or STATUS_FILE when the card says no, its FatFs result in
; FILE_FR. Keeps r4 to r11.
file_read_back:
    push {{r4, r5, r6, lr}}
    mov r4, r0
    mov r5, r1
    mov r0, r2
    bl file_path
    ldr r0, =FILE_BR
    mov r1, #0
    str r1, [r0]
    ldr r0, =FILE_FIL
    ldr r1, =FILE_PATH
    mov r2, #1                  ; FA_READ
    bl fs_open
    cmp r0, #0
    bne frb_error
    ldr r0, =FILE_FIL
    mov r1, r4
    bl FS_LSEEK
    cmp r0, #0
    bne frb_close
    cmp r5, #0
    beq frb_done
    ldr r1, =BUF_END
    sub r1, r1, r5
    bic r1, r1, #3
    ldr r0, =FILE_FIL
    mov r2, r5
    ldr r3, =FILE_BR
    bl FS_READ
    cmp r0, #0
    bne frb_close
frb_done:
    ldr r0, =FILE_FIL
    bl FS_CLOSE
    cmp r0, #0
    bne frb_error
    mov r0, #0
    pop {{r4, r5, r6, pc}}
frb_close:
    mov r4, r0
    ldr r0, =FILE_FIL
    bl FS_CLOSE
    mov r0, r4
frb_error:
    ldr r1, =FILE_FR
    str r0, [r1]
    mov r0, #{STATUS_FILE}
    pop {{r4, r5, r6, pc}}

; ---- the reply -------------------------------------------------------------------------------------------------------
; r0 = function, r1 = the words, r2 = their length in bytes, r3 = where the message is built; r7 = the port. The words may lie
; in the same buffer, at least one byte behind where the message starts and the further behind the more words there are: the
; packing writes eight bytes for seven and never reaches the words it has not read yet.
send_reply:
    push {{r4, r5, r6, r8, r9, lr}}
    mov r8, r3
    mov r9, r0
    mov r4, r3
    mov r12, #0xf0
    strb r12, [r4], #1
    mov r12, #0x42
    strb r12, [r4], #1
    ldr r12, =CHANNEL
    ldrb r12, [r12]
    and r12, r12, #0x0f
    orr r12, r12, #0x30
    strb r12, [r4], #1
    mov r12, #0
    strb r12, [r4], #1
    mov r12, #1
    strb r12, [r4], #1
    mov r12, #MODEL
    strb r12, [r4], #1
    strb r9, [r4], #1
    mov r0, r4
    bl pack
    mov r12, #0xf7
    strb r12, [r0], #1
    sub r5, r0, r8
    bl TX_BEGIN
    mov r1, r8
    mov r2, r5
    mov r3, r7
    bl TX_SEND
    bl TX_END
    pop {{r4, r5, r6, r8, r9, pc}}
.pool

; The packing of the last bytes, fewer than seven, and the general case; `pack` (third section) takes the whole groups first.
; r0 = where to put it, r1 = the bytes, r2 = how many; returns r0 behind the packed bytes. Touches r3 to r6 and r12.
pack_group:
    cmp r2, #0
    bxle lr
    cmp r2, #7
    movge r3, #7
    movlt r3, r2
    mov r4, #0
    mov r5, #0
pack_byte:
    ldrb r6, [r1, r5]
    tst r6, #0x80
    movne r12, #1
    orrne r4, r4, r12, lsl r5
    and r6, r6, #0x7f
    add r12, r0, r5
    strb r6, [r12, #1]
    add r5, r5, #1
    cmp r5, r3
    blt pack_byte
    strb r4, [r0]
    add r0, r0, r3
    add r0, r0, #1
    add r1, r1, r3
    sub r2, r2, r3
    b pack_group

; r0 = to, r1 = from, r2 = how many (not 0); whole words when all three allow it. Touches r0 to r3.
memcpy:
    orr r3, r0, r1
    orr r3, r3, r2
    tst r3, #3
    bne copy_bytes
copy_words:
    ldr r3, [r1], #4
    str r3, [r0], #4
    subs r2, r2, #4
    bne copy_words
    bx lr
copy_bytes:
    ldrb r3, [r1], #1
    strb r3, [r0], #1
    subs r2, r2, #1
    bne copy_bytes
    bx lr

; r0 = a start, r1 = a length, r2 = 1 for a write; returns r0 = 0 for yes, 2 for refused, 3 for out of range.
; The range has to lie in the RAM window and be 1 to MAX_BLOCK bytes. A write may not touch a region of the table unless the whole
; range lies in one window of that region's class; a read is refused only in regions that are refused for reads. A write is checked
; a second time for its mirror in the other half of the window, where no window counts.
policy:
    push {{r4, r5, r6, r7, r8, r9, r10, r11, lr}}
    cmp r1, #0
    beq policy_range
    ldr r3, =MAX_BLOCK
    cmp r1, r3
    bhi policy_range
    adds r4, r0, r1
    bcs policy_range
    ldr r3, =WIN_START
    cmp r0, r3
    blo policy_range
    ldr r3, =WIN_END
    cmp r4, r3
    bhi policy_range
    mov r9, r0
    mov r8, r2
    mov r5, r0
    mov r6, r4
    mov r7, #0
policy_spot:
    ldr r10, =TABLE
    ldr r11, [r10]
    add r10, r10, #8
policy_region:
    cmp r11, #0
    beq policy_next
    sub r11, r11, #1
    ldr r12, [r10]
    ldr r2, [r10, #4]
    ldr r3, [r10, #8]
    add r10, r10, #12
    cmp r6, r12
    bls policy_region
    cmp r5, r2
    bhs policy_region
    cmp r8, #0
    bne policy_hit
    tst r3, #0x100
    beq policy_region
policy_hit:
    cmp r7, #0
    bne policy_refused
{policy_dev()}    ands r2, r3, #0xff
    beq policy_refused
    mov r0, r9
    bl in_window
    cmp r0, #0
    beq policy_refused
    b policy_region
policy_next:
    cmp r7, #0
    bne policy_yes
    cmp r8, #0
    beq policy_yes
    mov r7, #1
    ldr r3, =MIRROR
    ldr r12, =HALF
    cmp r9, r12
    addlo r5, r9, r3
    subhs r5, r9, r3
    add r6, r5, r1
    b policy_spot
policy_yes:
    mov r0, #0
    pop {{r4, r5, r6, r7, r8, r9, r10, r11, pc}}
policy_refused:
    mov r0, #2
    pop {{r4, r5, r6, r7, r8, r9, r10, r11, pc}}
policy_range:
    mov r0, #3
    pop {{r4, r5, r6, r7, r8, r9, r10, r11, pc}}
.pool

; r0 = a start, r1 = a length, r2 = class bits; returns r0 = 1 when the range lies wholly in one window of the table that has one
; of those bits. A window run is count windows of width bytes, stride apart; the offset is cut down by whole strides.
in_window:
    push {{r3, r4, r5, r6, r7, r8, lr}}
    ldr r3, =TABLE
    ldr r4, [r3]
    ldr r5, [r3, #4]
    add r4, r4, r4, lsl #1
    add r3, r3, #8
    add r3, r3, r4, lsl #2
window_loop:
    cmp r5, #0
    beq window_no
    ldr r4, [r3, #16]
    tst r4, r2
    beq window_next
    ldr r4, [r3]
    subs r4, r0, r4
    blo window_next
    ldr r6, [r3, #8]
    ldr r7, [r3, #12]
window_index:
    cmp r7, #0
    beq window_next
    cmp r4, r6
    blo window_here
    sub r4, r4, r6
    sub r7, r7, #1
    b window_index
window_here:
    ldr r8, [r3, #4]
    add r4, r4, r1
    cmp r4, r8
    bls window_yes
window_next:
    add r3, r3, #20
    sub r5, r5, #1
    b window_loop
window_yes:
    mov r0, #1
    pop {{r3, r4, r5, r6, r7, r8, pc}}
window_no:
    mov r0, #0
    pop {{r3, r4, r5, r6, r7, r8, pc}}
.pool
; file_path for 5 and 6 (7 and up go on to path_high, which comes back to dp_go for e2sFx.all): the fixed paths of the Doom files into
; FILE_PATH. Here because the sample section below is full (on the synth to the last byte).
doom_path:
    cmp r0, #{BOOT_FILE}
    bhs path_high
    ldr r1, =doom_bin_name
    cmp r0, #6
    ldreq r1, =doom_wad_name
dp_go:
    ldr r0, =FILE_PATH
dp_copy:
    ldrb r3, [r1], #1
    strb r3, [r0], #1
    cmp r3, #0
    bne dp_copy
    bx lr
.pool
doom_bin_name:
    .asciz "SD:/KORG/blechtribe/Doom/doom.bin"
doom_wad_name:
    .asciz "SD:/KORG/blechtribe/Doom/doom.wad"
fx_name:
    .asciz "SD:KORG/blechtribe/Presets/e2sFx.all"
.align 4

; f_unlink(r0 = path) of the firmware; the blue Electribe 2's image has none, there it fails with 1 (FR_DISK_ERR)
fs_unlink:
{unlink_body()}
.pool

; f_open(r0 = file object, r1 = path, r2 = mode) of the firmware
fs_open:
    b FS_OPEN


; The sample file commands sit apart from the rest, in the free run behind the preset tables' second block, so that the code above
; keeps its room (the Sync Group's buffer of the pattern switch starts at 0xC0173000).
.org {SAMPLE_AT:#x}
; r0 = the bytes, r1 = how many; returns r0 = CRC-32 (the one of zlib). Touches r0 to r3 and r12.
crc32:
    push {{lr}}
    mvn r2, #0
    bl crc_feed
    mvn r0, r2
    pop {{pc}}

; r3 = CRC_TABLE: makes its 256 words, the CRC of each byte. Touches r4, r5 and r12; keeps r1.
crc_make:
    push {{r1, lr}}
    ldr r12, =0xEDB88320
    mov r4, #0
crc_entry:
    mov r5, r4
    mov r1, #8
crc_bit:
    movs r5, r5, lsr #1
    eorcs r5, r5, r12
    subs r1, r1, #1
    bne crc_bit
    str r5, [r3, r4, lsl #2]
    add r4, r4, #1
    cmp r4, #256
    blo crc_entry
    pop {{r1, pc}}

; r8 = destination, r9 = length; returns the CRC in r0. Here for room: the code above is full.
upload_crc:
    cmp r9, #0
    beq upload_crc_args
    ldr r0, =EXEC_START
    cmp r8, r0
    blo upload_crc_args
    adds r1, r8, r9
    bcs upload_crc_args
    ldr r0, =EXEC_END
    cmp r1, r0
    bhi upload_crc_args
    .word 0xEE110F10
    and r0, r0, #5
    cmp r0, #5
    bne upload_drain
    bic r0, r8, #31
upload_clean:
    .word 0xEE070F3A
    add r0, r0, #32
    cmp r0, r1
    blo upload_clean
upload_drain:
    mov r0, #0
    .word 0xEE070F9A
upload_crc_args:
    mov r0, r8
    mov r1, r9
    b crc32
.pool

; ---- the sample file ------------------------------------------------------------------------------------------------
; r0 = a FILE offset with its selector bits: r0 = 3 (Sample/e2sSample.all, bit 30 only) or 4 (Sample/e2sSample.tmp, bits 30 and 31),
; r1 = the offset; r0 = 0 when the word names no sample file. Touches r0 and r1.
sel_decode:
    bic r1, r0, #0xC0000000
    tst r0, #{FILE_DOOM}         ; with bit 29 it is e2sFx.all or a take, never a sample file
    movne r0, #0
    bxne lr
    tst r0, #{FILE_SAMPLE}
    moveq r0, #0
    bxeq lr
    tst r0, #{FILE_OTHER:#x}
    movne r0, #4
    moveq r0, #3
    bx lr

; FILE COPY: source and target, each a FILE offset with its selector bits (one of the two sample files, not the same), and a length of
; 1 to COPY_MAX. The bytes go from the source to the target through BUF in pieces of COPY_CHUNK, both files open at once; the target is
; opened or made and never cut. Answers status, the bytes copied and the CRC-32 of them. Status 2 for a selector that is no sample file,
; 3 for a range, 6 when the card says no (also a card that is full).
do_fcopy:
    sub sp, sp, #0x20            ; 0 source file, 4 its offset, 8 target file, 12 its offset, 16 left, 20 CRC state, 24 copied
    mvn r5, #0
    str r5, [sp, #20]
    mov r5, #0
    str r5, [sp, #24]
    mov r4, #{STATUS_REFUSED}
    ldr r0, [r6, #S_REQ]
    bl sel_decode
    cmp r0, #0
    beq copy_reply
    str r0, [sp]
    str r1, [sp, #4]
    ldr r0, [r6, #S_REQ + 4]
    bl sel_decode
    cmp r0, #0
    beq copy_reply
    str r0, [sp, #8]
    str r1, [sp, #12]
    ldr r2, [sp]
    cmp r0, r2
    beq copy_reply
    mov r4, #{STATUS_RANGE}
    ldr r9, [r6, #S_REQ + 8]
    cmp r9, #0
    beq copy_reply
    ldr r3, =COPY_MAX
    cmp r9, r3
    bhi copy_reply
    ldr r2, =SAMPLE_LIMIT
    ldr r1, [sp, #4]
    add r1, r1, r9
    cmp r1, r2
    bhi copy_reply
    ldr r1, [sp, #12]
    add r1, r1, r9
    cmp r1, r2
    bhi copy_reply
    mov r4, #{STATUS_FILE}
    ldr r0, [sp]
    bl file_path
    ldr r0, =FILE_FIL
    ldr r1, =FILE_PATH
    mov r2, #1                  ; FA_READ
    bl fs_open
    cmp r0, #0
    bne copy_reply
    ldr r0, =FILE_FIL
    ldr r1, [sp, #4]
    bl FS_LSEEK
    cmp r0, #0
    bne copy_close1
    ldr r0, =FILE_FIL           ; a source that ends before the length asked for is refused before the target is made
    ldr r0, [r0, #FIL_SIZE]
    ldr r1, [sp, #4]
    add r1, r1, r9
    cmp r0, r1
    movlo r4, #{STATUS_RANGE}
    blo copy_close1
    ldr r0, [sp, #8]
    bl file_path
    ldr r0, =FILE_FIL2
    ldr r1, =FILE_PATH
    mov r2, #0x13               ; FA_OPEN_ALWAYS | FA_READ | FA_WRITE
    bl fs_open
    cmp r0, #0
    bne copy_close1
    ldr r0, =FILE_FIL2
    ldr r1, [sp, #12]
    bl FS_LSEEK
    cmp r0, #0
    bne copy_close2
    str r9, [sp, #16]
    mov r10, #0                 ; first with no byte, as a BEGIN: the sequencer stops before the first write
copy_note:
    ldr r0, [sp, #8]            ; the chunk counts for the box on the display
    add r0, r0, #1
    mov r1, r10
    bl transfer_note
    ldr r0, [sp, #16]
    sub r0, r0, r10
    str r0, [sp, #16]
    ldr r10, [sp, #16]
    cmp r10, #0
    beq copy_done
    ldr r3, =COPY_CHUNK
    cmp r10, r3
    movhi r10, r3
    ldr r0, =FILE_FIL
    ldr r1, =BUF
    mov r2, r10
    ldr r3, =FILE_BR
    bl FS_READ
    cmp r0, #0
    bne copy_close2
    ldr r0, =FILE_BR
    ldr r0, [r0]
    cmp r0, r10
    movne r4, #{STATUS_RANGE}   ; the source ends before the length asked for
    bne copy_close2
    ldr r0, =BUF
    mov r1, r10
    ldr r2, [sp, #20]
    bl crc_feed
    str r2, [sp, #20]
    ldr r0, =FILE_FIL2
    ldr r1, =BUF
    mov r2, r10
    ldr r3, =FILE_BR
    bl FS_WRITE
    cmp r0, #0
    bne copy_close2
    ldr r0, =FILE_BR
    ldr r0, [r0]
    cmp r0, r10
    bne copy_close2
    ldr r0, [sp, #24]
    add r0, r0, r10
    str r0, [sp, #24]
    b copy_note
copy_done:
    ldr r0, =FILE_FIL2
    bl FS_CLOSE
    cmp r0, #0
    bne copy_close1
    ldr r0, =FILE_FIL
    bl FS_CLOSE
    cmp r0, #0
    moveq r4, #{STATUS_OK}
    b copy_reply
copy_close2:
    ldr r0, =FILE_FIL2
    bl FS_CLOSE
copy_close1:
    ldr r0, =FILE_FIL
    bl FS_CLOSE
copy_reply:
    ldr r2, [sp, #20]
    mvn r2, r2
    ldr r3, [sp, #24]
    add sp, sp, #0x20
    add r11, r6, #S_RAW
    str r4, [r11]
    str r3, [r11, #4]
    str r2, [r11, #8]
    mov r0, #{REPLY_COPY}
    mov r1, r11
    mov r2, #12
    add r3, r6, #S_OUT
    b reply_tail
.pool

; FILE DELETE: a FILE offset with its selector bits (one of the two sample files, the offset is ignored). Deletes that file with the
; firmware's own f_unlink; on the synth, which has none, the file is left empty (size 0, as the editor reads a missing file). Answers
; status and the word asked. Status 2 for a selector that is no sample file, 6 when the card says no (a missing file counts, except on
; the synth, where it is made empty).
do_fdelete:
    mov r4, #{STATUS_REFUSED}
    ldr r0, [r6, #S_REQ]
    bl sel_decode
    cmp r0, #0
    beq delete_reply
    bl file_path
    ldr r0, =FILE_PATH
    bl fs_unlink
    cmp r0, #0
    moveq r4, #{STATUS_OK}
    movne r4, #{STATUS_FILE}
delete_reply:
    add r11, r6, #S_RAW
    str r4, [r11]
    ldr r3, [r6, #S_REQ]
    str r3, [r11, #4]
    mov r0, #{REPLY_DELETE}
    mov r1, r11
    mov r2, #8
    add r3, r6, #S_OUT
    b reply_tail

; FILE CRC: offset with its selector bits and a length of 1 to COPY_MAX. Reads that range of the sample file from the card in pieces
; and answers status, offset, the bytes read and their CRC-32, without sending them. Status 2, 3 and 6 as FILE COPY; 3 also when the
; file ends before the length asked for.
do_fcrc:
    sub sp, sp, #8               ; 0 CRC state, 4 bytes read
    mvn r5, #0
    str r5, [sp]
    mov r5, #0
    str r5, [sp, #4]
    mov r8, #0
    mov r4, #{STATUS_REFUSED}
    ldr r0, [r6, #S_REQ]
    bl sel_decode
    cmp r0, #0
    beq fcrc_reply
    mov r8, r1
    mov r4, #{STATUS_RANGE}
    ldr r9, [r6, #S_REQ + 4]
    cmp r9, #0
    beq fcrc_reply
    ldr r3, =COPY_MAX
    cmp r9, r3
    bhi fcrc_reply
    ldr r2, =SAMPLE_LIMIT
    add r1, r8, r9
    cmp r1, r2
    bhi fcrc_reply
    mov r4, #{STATUS_FILE}
    bl file_path
    ldr r0, =FILE_FIL
    ldr r1, =FILE_PATH
    mov r2, #1                  ; FA_READ
    bl fs_open
    cmp r0, #0
    bne fcrc_reply
    ldr r0, =FILE_FIL
    mov r1, r8
    bl FS_LSEEK
    cmp r0, #0
    bne fcrc_close
    mov r10, r9
fcrc_loop:
    cmp r10, #0
    beq fcrc_ok
    ldr r3, =COPY_CHUNK
    mov r5, r10
    cmp r5, r3
    movhi r5, r3
    ldr r0, =FILE_FIL
    ldr r1, =BUF
    mov r2, r5
    ldr r3, =FILE_BR
    bl FS_READ
    cmp r0, #0
    bne fcrc_close
    ldr r0, =FILE_BR
    ldr r0, [r0]
    cmp r0, r5
    movne r4, #{STATUS_RANGE}
    bne fcrc_close
    ldr r0, =BUF
    mov r1, r5
    ldr r2, [sp]
    bl crc_feed
    str r2, [sp]
    ldr r0, [sp, #4]
    add r0, r0, r5
    str r0, [sp, #4]
    sub r10, r10, r5
    mov r0, #0
    bl transfer_note            ; a sign of life for the box on the display
    b fcrc_loop
fcrc_ok:
    mov r4, #{STATUS_OK}
fcrc_close:
    ldr r0, =FILE_FIL
    bl FS_CLOSE
fcrc_reply:
    ldr r2, [sp]
    mvn r2, r2
    ldr r3, [sp, #4]
    add sp, sp, #8
    add r11, r6, #S_RAW
    str r4, [r11]
    str r8, [r11, #4]
    str r3, [r11, #8]
    str r2, [r11, #12]
    mov r0, #{REPLY_CRC}
    mov r1, r11
    mov r2, #16
    add r3, r6, #S_OUT
    b reply_tail

; r8 = a FILE offset with its selector bits; returns r5 = which file (0 SYSTEM.VSB, 1 ORIGINAL.BIN, 3 e2sSample.all, 4 e2sSample.tmp,
; 5 doom.bin, 6 doom.wad, 8 e2sFx.all) and r8 = the offset. Bits 30 and 29 name e2sFx.all, with bit 31 as well no file: r8 = -1
; then, which every range check refuses. Touches nothing else.
sel_file:
    mov r5, r8, lsr #31
    tst r8, #{FILE_SAMPLE}
    addne r5, r5, #3
    tst r8, #{FILE_DOOM}
    addne r5, r5, #5
    bic r8, r8, #0xE0000000
    cmp r5, #9
    mvnhs r8, #0
    bx lr

; The paths of the FILE commands moved here from the first section, to give it room.
; r0 = which: FILE_PATH = the update's folder (the firmware's own function, as the update builds it) + "System/SYSTEM.VSB", or
; "System/ORIGINAL.BIN" for 1, "Sample/e2sSample.all" for 3 and "Sample/e2sSample.tmp" for 4; for 2 the plugin file
; SD:KORG/blechtribe/Plugin/<FILE_NAME>.blech, for 5 and 6 the path the Doom loader opens, SD:/KORG/blechtribe/Doom/doom.bin and
; doom.wad (tools/doom/runtime_abi.h), for 8 the effect collection the start loads, SD:KORG/blechtribe/Presets/e2sFx.all
; (tools/patch/fx_card.s), for REC_FILE the take REC_NUM, SD:Recordings/REC<4 digits>.WAV (FILE READ only). Keeps r4 to r11.
file_path:
    cmp r0, #2
    beq plugin_path
    cmp r0, #5
    bhs doom_path
    push {{r4, r5, lr}}
    mov r4, r0
    sub sp, sp, #0x10
    mov r0, sp
    ldr r1, =FOLDER_ID
    bl FOLDER
    ldr r1, [sp]
    ldr r0, =FILE_PATH
    mov r2, #0x3F               ; at most 63 characters of the folder
fp_folder:
    ldrb r3, [r1], #1
    cmp r3, #0
    beq fp_tail
    strb r3, [r0], #1
    subs r2, r2, #1
    bne fp_folder
fp_tail:
    ldr r1, =update_name
    cmp r4, #1
    ldreq r1, =original_name
    cmp r4, #3
    ldreq r1, =sample_name
    cmp r4, #4
    ldreq r1, =sample_tmp_name
fp_name:
    ldrb r3, [r1], #1
    strb r3, [r0], #1
    cmp r3, #0
    bne fp_name
    mov r0, sp
    bl STRING_FREE
    add sp, sp, #0x10
    pop {{r4, r5, pc}}
plugin_path:
    ldr r0, =FILE_PATH
    ldr r1, =plugin_prefix
pp_prefix:
    ldrb r3, [r1], #1
    cmp r3, #0
    strbne r3, [r0], #1
    bne pp_prefix
    ldr r1, =FILE_NAME
pp_name:
    ldrb r3, [r1], #1
    cmp r3, #0
    strbne r3, [r0], #1
    bne pp_name
    ldr r1, =plugin_suffix
pp_suffix:
    ldrb r3, [r1], #1
    strb r3, [r0], #1
    cmp r3, #0
    bne pp_suffix
    bx lr
plugin_prefix:
    .asciz "SD:KORG/blechtribe/Plugin/"
plugin_suffix:
    .asciz ".blech"
.align 4
update_name:
    .asciz "System/SYSTEM.VSB"
original_name:
    .asciz "System/ORIGINAL.BIN"
sample_name:
    .asciz "Sample/e2sSample.all"
sample_tmp_name:
    .asciz "Sample/e2sSample.tmp"
.align 4
.pool
{fast_code()}
{boot_code()}

; The takes of the native recording, read only, and make_folders. A fifth section, in front of the boot menu's: the others have no room left.
.org {REC_AT:#x}
; FILE READ with bits 31, 30 and 29 of the offset: the rest of the offset counts in 8 bytes (takes reach 4 GiB), the length word
; carries the take's number in bits 16 and up. Number 1 to REC_MAX reads SD:Recordings/REC<number>.WAV like the update file, with
; STATUS_BUSY for the take being written; number 0 reads the list of the folder instead, 8 bytes per take: its number (bit 31 set
; while it is being written) and its size, offset and length in whole entries. The file size of the answer is the list's.
rec_fread:
    mov r0, #0
    str r0, [r6, #S_STREAM]      ; a take is read one block a request: FILE READ STREAM would count the next offset in bytes
    ldr r8, [r6, #S_SOFF]
    bic r8, r8, #0xE0000000
    mov r8, r8, lsl #3
    ldr r9, [r6, #S_SLEN]
    mov r10, r9, lsr #16
    bic r9, r9, #0xFF000000
    bic r9, r9, #0x00FF0000      ; the length alone
    mov r4, #{STATUS_RANGE}
    mov r5, #0
    ldr r3, =MAX_BLOCK
    cmp r9, r3
    bhi fread_failed
    adds r3, r8, r9
    bcs fread_failed
    ldr r3, =REC_MAX
    cmp r10, r3
    bhi fread_failed
    cmp r10, #0
    beq rec_list
    mov r0, r10
    bl rec_busy
    cmp r0, #0
    movne r4, #{STATUS_BUSY}
    bne fread_failed
    ldr r0, =REC_NUM
    str r10, [r0]
    mov r11, #{REC_FILE}
    b fread_file

; r0 = a take's number -> r0 = 1 while a take runs and the number is the one it writes or above (the writer counts up from the
; published number, recording_writer.s rec_open_next), else 0. Clobbers r1 to r3.
rec_busy:
    ldr r1, =NATIVE_RECORDING
    ldr r2, [r1]
    ldr r3, =NR_MAGIC
    cmp r2, r3
    bne rb_idle
    ldr r2, [r1, #NR_CONTEXT]
    cmp r2, #0
    beq rb_idle
    ldr r2, [r1, #NR_NUMBER]
    cmp r0, r2
    movhs r0, #1
    bxhs lr
rb_idle:
    mov r0, #0
    bx lr

; The list: SD:Recordings read with the firmware's f_opendir and f_readdir, the folder object in FILE_FIL, the file info in
; FILE_FIL2 (short names: REC0001.WAV is one), every entry named REC<4 digits>.WAV but REC0000 counted.
rec_list:
    tst r9, #7
    bne fread_failed
    ldr r0, =FILE_FIL2
    mov r1, #0
    str r1, [r0, #0x18]          ; no long name
    str r1, [r0, #0x1C]
    ldr r0, =FILE_FIL
    ldr r1, =rec_folder
    ldr r12, =FS_OPENDIR
    blx r12
    cmp r0, #0
    bne rl_failed
    ldr r10, =BUF_END
    sub r10, r10, r9
    bic r10, r10, #3             ; where the answer takes the bytes from (do_fread)
    mov r4, #0                   ; bytes of the list so far (r7 is the port)
rl_next:
    ldr r0, =FILE_FIL
    ldr r1, =FILE_FIL2
    ldr r12, =FS_READDIR
    blx r12
    cmp r0, #0
    bne rl_close_failed
    ldr r1, =FILE_FIL2
    ldrb r0, [r1, #9]
    cmp r0, #0
    beq rl_end
    add r1, r1, #9
    ldr r2, =rec_pattern
    mov r3, #0
rl_char:
    ldrb r12, [r2], #1
    ldrb r0, [r1], #1
    cmp r12, #0x23               ; "#": a digit
    bne rl_fixed
    sub r0, r0, #0x30
    cmp r0, #9
    bhi rl_next
    add r3, r3, r3, lsl #2
    add r3, r0, r3, lsl #1
    b rl_char
rl_fixed:
    cmp r0, r12
    bne rl_next
    cmp r12, #0
    bne rl_char
    cmp r3, #0
    beq rl_next
    subs r5, r4, r8              ; its place in the window asked for
    blo rl_count
    cmp r5, r9
    bhs rl_count
    add r5, r10, r5
    mov r11, r3
    mov r0, r3
    bl rec_busy
    orr r0, r11, r0, lsl #31
    ldr r1, =FILE_FIL2
    ldr r1, [r1]                 ; the size in the file info
    stmia r5, {{r0, r1}}
rl_count:
    add r4, r4, #8
    b rl_next
rl_end:
    ldr r0, =FILE_FIL
    ldr r12, =FS_CLOSEDIR
    blx r12
    subs r0, r4, r8
    movlo r0, #0
    cmp r0, r9
    movhi r0, r9
    ldr r1, =FILE_BR
    str r0, [r1]
    ldr r1, =FILE_FIL
    str r4, [r1, #FIL_SIZE]
    mov r10, r9                  ; the length asked for, from which the answer finds the bytes (do_fread)
    mov r0, #0
    b fread_back
rl_close_failed:
    ldr r1, =FILE_FR
    str r0, [r1]
    ldr r0, =FILE_FIL
    ldr r12, =FS_CLOSEDIR
    blx r12
    b rl_status
rl_failed:
    ldr r1, =FILE_FR
    str r0, [r1]
rl_status:
    mov r4, #{STATUS_FILE}
    mov r5, #0
    b fread_failed

; file_path for {REC_FILE}: SD:Recordings/REC<REC_NUM in four digits>.WAV, the path recording_writer.s gives a take. Keeps r4 to r11.
rec_path:
    ldr r0, =FILE_PATH
    ldr r1, =rec_prefix
rp_prefix:
    ldrb r3, [r1], #1
    cmp r3, #0
    strbne r3, [r0], #1
    bne rp_prefix
    ldr r1, =REC_NUM
    ldr r1, [r1]
    ldr r2, =rec_places
rp_place:
    ldr r3, [r2], #4
    mov r12, #0x30
rp_digit:
    cmp r1, r3
    subhs r1, r1, r3
    addhs r12, r12, #1
    bhs rp_digit
    strb r12, [r0], #1
    cmp r3, #1
    bne rp_place
    ldr r1, =rec_suffix
rp_suffix:
    ldrb r3, [r1], #1
    strb r3, [r0], #1
    cmp r3, #0
    bne rp_suffix
    bx lr
; f_mkdir of every folder on the way to the file in FILE_PATH, cut at each "/" in place; an existing one answers FR_EXIST.
make_folders:
    push {{r4, lr}}
    ldr r4, =FILE_PATH
mf_next:
    ldrb r0, [r4], #1
    cmp r0, #0
    popeq {{r4, pc}}
    cmp r0, #0x2F
    bne mf_next
    mov r0, #0
    strb r0, [r4, #-1]
    ldr r0, =FILE_PATH
    bl FS_MKDIR
    mov r0, #0x2F
    strb r0, [r4, #-1]
    b mf_next
.align 4
rec_places:
    .word 1000, 100, 10, 1
rec_folder:
    .asciz "SD:Recordings"
rec_prefix:
    .asciz "SD:Recordings/REC"
rec_suffix:
    .asciz ".WAV"
rec_pattern:
    .asciz "REC####.WAV"
.align 4
.pool

"""


FIRMWARE_PLACES = ["CLASSIFY_HOOK", "CLASSIFY_BACK", "PROCESS_HOOK", "PROCESS_BACK", "PANEL", "DESC", "FLAG", "CHANNEL", "PORT_OF",
                   "TX_BEGIN", "TX_SEND", "TX_END", "FLASH_OBJ", "FLASH_READ", "FS_OPEN", "FS_READ", "FS_WRITE", "FS_CLOSE", "FS_LSEEK",
                   "FS_MKDIR", "FOLDER", "STRING_FREE", "FS_OPENDIR", "FS_READDIR", "FS_CLOSEDIR"]
CODE_PLACES = ["CLASSIFY_HOOK", "PROCESS_HOOK", "TX_BEGIN", "TX_SEND", "TX_END", "FLASH_READ"]   # their 16 words must equal the Sampler's


def use_build(build, ref=None, vsb=None):
    """For the synth the places of the firmware are not where the Sampler has them: find each by the Sampler's address
    (tools/patch/fwmap.py, which needs the Sampler's VSB `ref`) and refuse a code place whose words differ. The code
    of the patch and the places in free runs stay as they are (the synth's free run covers the Sampler's)."""
    if build != "synth":
        return {}
    if ref is None:
        raise SystemExit("the synth build needs --ref, the Sampler's SYSTEM.VSB, to find the places")
    globals()["MODEL"] = 0x23
    globals()["FOLDER_ID"] = 0x123           # the id the synth's update passes to its folder function (0xC0035304 loads it)
    globals()["FLAGS"] = FLAGS & ~FLAG_DOOM & ~FLAG_DEV & ~FLAG_BOOT_FILES
    globals()["DEV"] = False                 # no DEV MODE page in the synth's menu
    mapped = fwmap.FirmwareMap(fwmap.load(ref), vsb[HEADER:])
    found = {}
    for name in FIRMWARE_PLACES:
        try:
            found[name] = mapped.at(globals()[name])
            if name in CODE_PLACES and not mapped.same_code(globals()[name]):
                raise SystemExit(f"{name}: the code at {globals()[name]:#x} is not the same in the synth")
        except fwmap.Unmapped as error:
            raise SystemExit(f"{name}: {error}")
    globals().update(found)
    try:
        found["FS_UNLINK"] = globals()["FS_UNLINK"] = mapped.at(FS_UNLINK)
        if not mapped.same_code(FS_UNLINK):
            raise fwmap.Unmapped("not the same code")
    except fwmap.Unmapped:
        globals()["FS_UNLINK"] = None            # compiled out of the synth's FatFs: FILE DELETE leaves the file empty instead
    return found


def build_code():
    code = arm.assemble(source())
    (at, data), _, _, _, _ = code.sections
    return at, data, code.symbols


def build_sample_code():
    """The second section: the sample file commands."""
    code = arm.assemble(source())
    _, (at, data), _, _, _ = code.sections
    return at, data


def build_fast_code():
    """The third section: the 7-bit packing and the CRC-32."""
    code = arm.assemble(source())
    _, _, (at, data), _, _ = code.sections
    return at, data


def build_boot_code():
    """The fourth section: the firmware files of the boot menu."""
    code = arm.assemble(source())
    _, _, _, (at, data), _ = code.sections
    return at, data


def build_rec_code():
    """The fifth section: FILE READ of the takes in SD:Recordings."""
    code = arm.assemble(source())
    _, _, _, _, (at, data) = code.sections
    return at, data


def file_offset(addr):
    return addr - RAM + HEADER


def branch(at, target):
    return 0xEA000000 | (((target - (at + 8)) >> 2) & 0xFFFFFF)


def build_patch(vsb, table, build):
    """The patch for one build as a dict; `vsb` is the user's file, read for the hashes of the replaced bytes, `table` the bytes of src/sysex-table.mjs for that build."""
    at, code, symbols = build_code()
    if at != CODE_AT or at + len(code) > CODE_END:
        raise SystemExit(f"code is {len(code):#x} bytes, room for {CODE_END - CODE_AT:#x}")
    sample_at, sample_code = build_sample_code()
    if sample_at != SAMPLE_AT or sample_at + len(sample_code) > SAMPLE_END:
        raise SystemExit(f"the sample file commands are {len(sample_code):#x} bytes, room for {SAMPLE_END - SAMPLE_AT:#x}")
    fast_at, fast_code_bytes = build_fast_code()
    if fast_at != CODE3_AT or fast_at + len(fast_code_bytes) > CODE3_END:
        raise SystemExit(f"the packing and the CRC-32 are {len(fast_code_bytes):#x} bytes, room for {CODE3_END - CODE3_AT:#x}")
    boot_at, boot_bytes = build_boot_code()
    if boot_at != BOOT_AT or boot_at + len(boot_bytes) > BOOT_END:
        raise SystemExit(f"the firmware files of the boot menu are {len(boot_bytes):#x} bytes, room for {BOOT_END - BOOT_AT:#x}")
    if len(table) % 4 or TABLE_AT + len(table) > CODE3_AT:
        raise SystemExit(f"the table is {len(table)} bytes, room for {CODE3_AT - TABLE_AT}")
    rec_at, rec_code = build_rec_code()
    if rec_at != REC_AT or rec_at + len(rec_code) > REC_END:
        raise SystemExit(f"the recordings' code is {len(rec_code):#x} bytes, room for {REC_END - REC_AT:#x}")
    if BUF_END - BUF < BUFFER_REQUIRED:
        raise SystemExit("the buffer is too small for the largest block packed in place")

    def was(addr, n):
        return vsb[file_offset(addr):file_offset(addr) + n]

    def free(addr, n):
        if was(addr, n) != b"\xff" * n:
            raise SystemExit(f"{addr:#x}..{addr + n:#x} is not free in this VSB")
        return sha(was(addr, n))

    def hook(addr, word, target):
        if struct.unpack("<I", was(addr, 4))[0] != word:
            raise SystemExit(f"the instruction at {addr:#x} is not where the patch expects it in this VSB")
        return struct.pack("<I", branch(addr, target))

    classify = hook(CLASSIFY_HOOK, CLASSIFY_WORD, symbols["classify_hook"])
    process = hook(PROCESS_HOOK, PROCESS_WORD, symbols["process_hook"])
    return {
        "format": "gelumpe-patch", "version": 1, "id": "blech-sysex",
        "name": "BLECH SysEx: RAM und Flash lesen" if build == "synth" else "BLECH SysEx: RAM lesen und schreiben in großen Blöcken",
        "builds": [build],
        "changes": [
            {"file": file_offset(CODE_AT), "bytes": code.hex(), "expect": free(CODE_AT, len(code)),
             "note": "BLECH SysEx: the two hooks, the CRC-32, the packing, the range check and the commands"},
            {"file": file_offset(SAMPLE_AT), "bytes": sample_code.hex(), "expect": free(SAMPLE_AT, len(sample_code)),
             "note": "BLECH SysEx: FILE COPY, FILE DELETE and FILE CRC on the sample file, the paths of the FILE commands with the Doom files, and their helpers"},
            {"file": file_offset(REC_AT), "bytes": rec_code.hex(), "expect": free(REC_AT, len(rec_code)),
             "note": "BLECH SysEx: FILE READ of the takes in SD:Recordings and their list, read only"},
            {"file": file_offset(TABLE_AT), "bytes": bytes(table).hex(), "expect": free(TABLE_AT, len(table)),
             "note": "the protection table, cut from data/protected.mjs by src/sysex-table.mjs"},
            {"file": file_offset(CODE3_AT), "bytes": fast_code_bytes.hex(), "expect": free(CODE3_AT, len(fast_code_bytes)),
             "note": "BLECH SysEx: the 7-bit packing and the CRC-32, in the tail of the table's room"},
            {"file": file_offset(BOOT_AT), "bytes": boot_bytes.hex(), "expect": free(BOOT_AT, len(boot_bytes)),
             "note": "BLECH SysEx: the firmware files of the boot menu (KORG/blechtribe/System/<name>.VSB written, deleted and listed), at the end of the 128 KiB kept for code"},
            {"file": file_offset(CLASSIFY_HOOK), "bytes": classify.hex(), "expect": sha(was(CLASSIFY_HOOK, 4)),
             "note": "the first instruction of the function that sorts a SysEx function byte jumps to the hook"},
            {"file": file_offset(PROCESS_HOOK), "bytes": process.hex(), "expect": sha(was(PROCESS_HOOK, 4)),
             "note": "the first instruction of the function that runs a received message jumps to the hook"},
        ],
        "hooks": [
            {"site": f"0x{CLASSIFY_HOOK:08X}", "kind": "instruction", "chain": "sysex-request",
             "position": "before", "swallow": True,
             "note": "the function bytes 0x60 to 0x67 and 0x6F are taken here, Hacktribe's 0x52 to 0x57 are dropped, every other byte goes on to the original; with EXIT held at power-on ours are dropped and Hacktribe's but 0x56 go on"},
            {"site": f"0x{PROCESS_HOOK:08X}", "kind": "instruction", "chain": "sysex-request",
             "position": "before", "swallow": True,
             "note": "a received message with function 0x60 to 0x67 or 0x6F is run here, Hacktribe's 0x52 to 0x57 are dropped, every other goes on to the original; with EXIT held at power-on ours are dropped and Hacktribe's but 0x56 go on"},
        ],
        "ram": [
            ramdecl.area(STATE, STATE_END - STATE, "run time state: the declared write, the request as decoded, the words and the packed bytes of a short reply", "tools/patch/blech_sysex.py:STATE"),
            ramdecl.area(BUF, BUF_END - BUF, "the buffer a message is decoded into and a reply is packed in, up to MAX_BLOCK bytes of data", "tools/patch/blech_sysex.py:BUF"),
            ramdecl.area(FILE_AREA, FILE_AREA_END - FILE_AREA, "the FatFs file object, the byte count, the FatFs result, the path of the FILE commands and the CRC-32 table", "tools/patch/blech_sysex.py:FILE_AREA"),
        ],
        "shares": [ramdecl.share(OFF_FILE, 4, "power-off", "set when a .blla in Media was written or deleted: the runtime reads poweroff.blla again", "tools/patch/blech_sysex.py:OFF_FILE")],
    }


def main():
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--vsb", required=True, type=Path)
    p.add_argument("--table", required=True, type=Path, help="the protection table (src/sysex-table.mjs)")
    p.add_argument("--build", required=True, choices=["hacktribe", "stock", "synth"], help="the build the table is for; the code is the same in the Sampler's two builds")
    p.add_argument("--ref", type=Path, help="for the synth: the Sampler's SYSTEM.VSB, to find the places by their Sampler addresses")
    p.add_argument("--out", type=Path)
    p.add_argument("--listing", action="store_true")
    a = p.parse_args()
    raw = a.vsb.read_bytes()
    if len(raw) != 0x200100:
        raise SystemExit("a VSB has 0x200100 bytes")
    found = use_build(a.build, a.ref, raw)
    if found and a.listing:
        for name, addr in found.items():
            print(f"  synth {name} {addr:#010x}")
    patch = build_patch(raw, a.table.read_bytes(), a.build)
    if a.listing:
        at, code, symbols = build_code()
        print(f"section {at:#x} + {len(code):#x} bytes, room for {CODE_END - CODE_AT:#x}")
        sample_at, sample_code = build_sample_code()
        print(f"section {sample_at:#x} + {len(sample_code):#x} bytes, room for {SAMPLE_END - SAMPLE_AT:#x}")
        fast_at, fast_bytes = build_fast_code()
        print(f"section {fast_at:#x} + {len(fast_bytes):#x} bytes, room for {CODE3_END - CODE3_AT:#x}")
        boot_at, boot_bytes = build_boot_code()
        print(f"section {boot_at:#x} + {len(boot_bytes):#x} bytes, room for {BOOT_END - BOOT_AT:#x}")
        rec_at, rec_code = build_rec_code()
        print(f"section {rec_at:#x} + {len(rec_code):#x} bytes, room for {REC_END - REC_AT:#x}")
        for name, addr in sorted(symbols.items(), key=lambda kv: kv[1]):
            print(f"  {addr:#010x} {name}")
    text = json.dumps(patch, indent=1) + "\n"
    if a.out:
        a.out.write_text(text)
    elif not a.listing:
        sys.stdout.write(text)


if __name__ == "__main__":
    main()
