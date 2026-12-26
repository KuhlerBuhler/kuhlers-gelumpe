# SPDX-License-Identifier: GPL-2.0-or-later
"""CARD, the SysEx command for the whole SD card: the fifth code section of tools/patch/blech_sysex.py, which assembles it with the rest.

One request, 0x78, always CARD_REQ bytes: four words (operation, a, b, c) and a text. The text is a path from the root of the card,
"KORG/blechtribe/System", names in the firmware's code page 932, zero bytes behind; RENAME puts the new name behind that zero byte.
The answer 0x7C is five words: status, a word, a word, a word, a word, as each operation says below. With status 6 the fourth word is
the FatFs result.

    LIST    a = first entry                 -> 0, next entry (LIST_END: no more), bytes, their CRC-32, 0; then the entries: size, date
                                               and time as FAT keeps them (date in the low half), attribute byte, name, zero bytes to
                                               the next word
    READ    a = offset, b = length, c = blocks (1 to CARD_STREAM)
                                            -> per block 0, offset, bytes, their CRC-32, size of the file; then the bytes. Ends early at the
                                               end of the file
    SPACE                                   -> 0, op, free clusters (-1: the card does not say), sectors of a cluster, clusters in all
    BEGIN   a = offset, b = length, c = CRC -> answered as FILE BEGIN (0x6E); WRITE DATA brings the bytes. They go into UPLOAD, whatever the
                                               text says: it is the name on the display. Offset and length 0: UPLOAD is made empty at
                                               once and no WRITE DATA follows; with status 6 the length word is the FatFs result
    COMMIT  a = size, b = date and time (0: keep), c = 1: may replace
                                            -> UPLOAD becomes the file at the path
    RENAME                                  -> the file or folder gets the new name, in its folder
    DELETE                                  -> a file, or a folder with nothing in it
    MKDIR                                   -> a folder

No operation writes under the name a file has: a transfer that stops leaves UPLOAD behind and nothing else. FatFs of the firmware has no
f_rename, and the synth's no f_unlink, so COMMIT, RENAME and DELETE work on the folder entries with FatFs' own building blocks:

- COMMIT takes UPLOAD's entry away first and then writes the target's. Between the two the data belongs to no entry: a power cut costs
  the new file, which the computer still has, and leaves the old one whole. At no time two entries lead to one chain of clusters, which
  the next cut of one of them would hand to another file.
- RENAME makes the new entry first, so a power cut never loses the file; it can leave both names. DELETE and COMMIT look for
  such a twin in the folder and then take only the entry, not the data.

The sample file (the sample swap keeps it open) and the folders on the way to it are refused, compared by their entry on the card and
not by the text, so that a short name does not get around it.
"""

FUNC_CARD, REPLY_CARD = 0x78, 0x7C
FLAG_CARD = 0x80000             # INFO: CARD is there. Bit 18 (0x40000) belongs to the takes of the native recording
OP_LIST, OP_READ, OP_SPACE, OP_BEGIN, OP_COMMIT, OP_RENAME, OP_DELETE, OP_MKDIR = range(8)
CARD_REQ = 512
CARD_TEXT = CARD_REQ - 16
CARD_STREAM = 8                 # blocks one READ answers
LIST_END = 0xFFFFFFFF
LIST_BYTES = 0x2000             # the entries of one answer stop behind this
UPLOAD_FILE = 13                # which file of file_path: UPLOAD. 11 belongs to the native recording
UPLOAD = "KORG/blechtribe/upload.tmp"
STATUS_BUSY = 7                 # a recording onto the card runs

CARD_AT = 0xC01F3000            # free (FF) in all three images, in the 128 KiB kept for code (docs/patcher.md)
CARD_END = 0xC01F4000
CARD_RAM = 0xC01F4000           # the request, its copy, three FatFs folder objects, the paths
CARD_RAM_END = 0xC01F4C00
RECORDING = 0xC018FCC4          # the native recording's state: "NRC1", then the running take's context, 0 when none
RECORDING_MAGIC = 0x3152434E
SWAP_AUX = 0xC2767E00           # sample_swap.py AUX, its marks A_CMDCARD (+172) and A_UICARD (+176), see script_card_gate.s
CMDCARD_ON, UICARD_ON = 0x43505753, 0x44524143
OS_WAIT = 0xC0000B78            # (ms), the Sampler's

# FatFs inside the firmware, Sampler addresses. The same code in the synth (fwmap)
FAT_PLACES = {
    "FAT_MOUNTED": 0xC009C0F0,  # chk_mounted(&fs, &path, write): the drive is taken off the path
    "FAT_FOLLOW": 0xC009CF2C,   # follow_path(dir, path)
    "FAT_WINDOW": 0xC009BFE0,   # move_window(fs, sector): writes a changed one back first
    "FAT_SDI": 0xC009C778,      # dir_sdi(dir, index)
    "FAT_NEXT": 0xC009CB7C,     # dir_next(dir, stretch)
    "FAT_REGISTER": 0xC009D498, # dir_register(dir)
    "FAT_DIR_READ": 0xC009D7EC, # dir_read(dir, volume label)
    "FAT_REMOVE_CHAIN": 0xC009DA34,
    "FAT_SYNC": 0xC009BEE0,     # sync(fs)
    "FAT_CLUSTER": 0xC009BE1C,  # ld_clust(fs type, entry)
}


def lock_code(synth):
    """The card for one operation: the marks of script_card_gate.s, which the runtime's own card calls and the sample swap keep. The synth
    has no swap and its runtime no such gate."""
    if synth:
        return "card_lock:\ncard_unlock:\n    bx lr\n"
    return f"""
; Keeps r4 to r11. No command holds the mark at its end, so one that is there already was left by a round that never ended.
card_lock:
    push {{r4, r5, lr}}
    ldr r4, ={SWAP_AUX:#x}
    ldr r0, ={CMDCARD_ON:#x}
    str r0, [r4, #172]
    mov r5, #2000
card_lock_wait:
    ldr r0, [r4, #176]
    ldr r1, ={UICARD_ON:#x}
    cmp r0, r1
    popne {{r4, r5, pc}}
    mov r0, #1
    bl {OS_WAIT:#x}
    subs r5, r5, #1
    bne card_lock_wait
    pop {{r4, r5, pc}}
card_unlock:                    ; touches r1 and r2 only
    ldr r1, ={SWAP_AUX:#x}
    mov r2, #0
    str r2, [r1, #172]
    bx lr
"""


def code(places, synth):
    """The section's source. `places`: FAT_PLACES for the build. It uses the names blech_sysex.source() defines."""
    equ = "\n".join(f".equ {name}, {at:#x}" for name, at in places.items())
    return f"""
{equ}
.equ CD_REQ, {CARD_RAM:#x}
.equ CD_WORK, {CARD_RAM + 0x200:#x}
.equ CD_WORK_END, {CARD_RAM + 0x400:#x}
.equ CD_LFN, {CARD_RAM + 0x400:#x}      ; 256 UTF-16 units, one buffer for the three folder objects
.equ CD_A, {CARD_RAM + 0x600:#x}        ; FatFs DIR: fs +0, index +6, first cluster +8, sector +0x10, entry +0x14, short name +0x18, long +0x1C,
.equ CD_B, {CARD_RAM + 0x640:#x}        ; index of its first long entry +0x20 (0xFFFF: none); the short name's 12 bytes at +0x24
.equ CD_T, {CARD_RAM + 0x680:#x}
.equ CD_SAVE, {CARD_RAM + 0x6C0:#x}     ; a folder entry
.equ CD_INFO, {CARD_RAM + 0x6E0:#x}     ; FILINFO
.equ CD_PATH, {CARD_RAM + 0x700:#x}
.org {CARD_AT:#x}
; From classify_ours, r0 = S_REQ, r1 = the function, r2 = the bytes to come, r3 = DESC, r4 = the parser: CARD has its own room.
card_classify:
    cmp r1, #{FUNC_CARD}
    ldreq r0, =CD_REQ
    moveq r2, #{CARD_REQ}
    b classify_receive

; file_path for 5 and up
card_path:
    cmp r0, #{UPLOAD_FILE}
    bne path_high
    ldr r1, =card_upload
    b path_copy

; The last of process_ours: r5 = the function, r6 = STATE, r7 = the port.
card_command:
    cmp r5, #{FUNC_CARD}
    bne do_data
    ldr r4, =CD_WORK            ; a request queued behind this one is taken into CD_REQ while the card answers
    mov r0, r4
    ldr r1, =CD_REQ
    mov r2, #{CARD_REQ}
    bl memcpy
    ldmia r4, {{r5, r8, r9, r10}}
    ldr r0, =0x2F3A4453         ; "SD:/" in front of the text
    str r0, [r4, #12]
    add r11, r4, #12            ; r11 = the path from here on
    add r0, r4, #16
    mov r1, #0
    bl card_text
    mov r4, r1                  ; behind the path
    cmp r0, #0
    bne card_range
    cmp r5, #{OP_MKDIR}
    bhi card_range
    cmp r5, #{OP_LIST}
    beq card_list
    cmp r5, #{OP_READ}
    beq card_read
    cmp r5, #{OP_SPACE}
    beq card_space
    ldr r0, ={RECORDING:#x}
    ldmia r0, {{r0, r1}}
    ldr r2, ={RECORDING_MAGIC:#x}
    cmp r0, r2
    bne card_free
    cmp r1, #0
    bne card_busy
card_free:
    cmp r5, #{OP_BEGIN}
    beq card_begin
    bl card_lock
    cmp r5, #{OP_RENAME}
    blo card_commit
    beq card_rename
    cmp r5, #{OP_DELETE}
    beq card_delete
    mov r0, r11
    bl FS_MKDIR
    b card_done

card_busy:
    mov r0, #{STATUS_BUSY}
    cmp r5, #{OP_BEGIN}
    beq fbegin_reply
    mov r4, r0
    b card_failed
card_range:
    mov r4, #3
    mov r0, r4
    cmp r5, #{OP_BEGIN}
    beq fbegin_reply
card_failed:
    mov r9, #0
; r4 = the status, r5, r8, r9, r10 = the words behind it
card_reply:
    add r1, r6, #S_RAW
    stmia r1, {{r4, r5, r8, r9, r10}}
    mov r0, #{REPLY_CARD}
    mov r2, #20
    add r3, r6, #S_OUT
    b reply_tail

; The end of what changes the card: r0 = the FatFs result.
card_done:
    mov r9, r0
    bl card_unlock
    cmp r9, #0
    moveq r4, #0
    movne r4, #6
    b card_reply
card_refused:                   ; the sample file, or a folder on the way to it
    bl card_unlock
    mov r4, #2
    b card_failed
card_no_name:
    mov r0, #6                  ; FR_INVALID_NAME
    b card_done
card_denied:
    mov r0, #7                  ; FR_DENIED
    b card_done
card_exists:
    mov r0, #8                  ; FR_EXIST
    b card_done
.pool

; r8 = offset, r9 = length, r10 = CRC-32: a FILE BEGIN of {UPLOAD}, the text is the name on the display.
card_begin:
    mov r3, #0
    str r3, [r6]
    ldr r0, =FILE_NAME
    add r1, r11, #4
    mov r2, #NAME_MAX
card_name:
    ldrb r3, [r1], #1
    strb r3, [r0], #1
    cmp r3, #0
    beq card_named
    subs r2, r2, #1
    bne card_name
    strb r2, [r0]
card_named:
    str r10, [r6, #S_REQ + 8]
    mov r5, #{UPLOAD_FILE}
    orrs r3, r8, r9
    bne fbegin_checked
    bl card_lock                ; nothing to write: UPLOAD is made empty here, no WRITE DATA follows
    mov r0, r5
    bl file_path
    bl card_empty
    cmp r0, #5                  ; FR_NO_PATH
    bne card_emptied
    bl make_folders
    bl card_empty
card_emptied:
    cmp r0, #0
    movne r9, r0
    movne r0, #6
    bl card_unlock
    b fbegin_reply
; the file in FILE_PATH, empty: r0 = the FatFs result
card_empty:
    push {{lr}}
    ldr r0, =FILE_FIL
    ldr r1, =FILE_PATH
    mov r2, #0x0A               ; FA_CREATE_ALWAYS | FA_WRITE
    bl fs_open
    cmp r0, #0
    popne {{pc}}
    ldr r0, =FILE_FIL
    bl FS_CLOSE
    pop {{pc}}

card_space:
    bl card_lock
    sub sp, sp, #8
    str r11, [sp, #4]
    mov r0, sp
    add r1, sp, #4
    mov r2, #0
    bl FAT_MOUNTED
    ldr r3, [sp]
    add sp, sp, #8
    cmp r0, #0
    bne card_done
    ldr r8, [r3, #0x10]         ; free clusters, as FSINFO on the card says or a count found them
    ldrb r9, [r3, #2]
    ldr r10, [r3, #0x18]
    sub r10, r10, #2
    cmp r8, r10
    mvnhi r8, #0
    bl card_unlock
    mov r4, #0
    b card_reply

; r8 = the first entry asked for
card_list:
    bl card_lock
    ldr r0, =CD_T
    mov r1, r11
    bl FS_OPENDIR
    cmp r0, #0
    bne card_list_failed
    ldr r9, =BUF_END - MAX_BLOCK        ; the entries: 0x1000 bytes and more behind the start of the packed answer
    mov r10, r9
    mov r5, #0                  ; entries read
card_list_next:
    ldr r1, =CD_INFO
    ldr r0, =CD_PATH            ; the path is in the folder object by now, its room takes the long name
    str r0, [r1, #0x18]
    mov r2, #0x200
    str r2, [r1, #0x1C]
    mov r2, #0
    strb r2, [r0]
    ldr r0, =CD_T
    bl FS_READDIR
    cmp r0, #0
    bne card_list_closed
    ldr r1, =CD_INFO
    ldrb r0, [r1, #9]
    cmp r0, #0
    mvneq r5, #0                ; the end of the folder
    beq card_list_end
    add r5, r5, #1
    cmp r5, r8
    bls card_list_next
    cmp r0, #0x2E               ; "." and ".."
    beq card_list_next
    ldmia r1, {{r2, r3}}
    stmia r10!, {{r2, r3}}
    ldrb r0, [r1, #8]
    strb r0, [r10], #1
    ldr r2, =CD_PATH
    ldrb r0, [r2]
    cmp r0, #0                  ; no long name, or one with a letter the code page lacks
    addeq r2, r1, #9
card_list_name:
    ldrb r0, [r2], #1
    strb r0, [r10], #1
    cmp r0, #0
    bne card_list_name
card_list_pad:
    tst r10, #3
    strbne r0, [r10], #1
    bne card_list_pad
    sub r0, r10, r9
    cmp r0, #{LIST_BYTES:#x}
    blo card_list_next
card_list_end:
    ldr r0, =CD_T
    bl FS_CLOSEDIR
    bl card_unlock
    sub r8, r10, r9
    mov r0, r9
    mov r1, r8
    bl crc32
    mov r3, r0
    sub r1, r9, #20
    mov r0, #0
    str r0, [r1]
    str r5, [r1, #4]
    str r8, [r1, #8]
    str r3, [r1, #12]
    str r0, [r1, #16]
    mov r0, #{REPLY_CARD}
    add r2, r8, #20
    ldr r3, =BUF
    b reply_tail
card_list_closed:
    mov r9, r0
    ldr r0, =CD_T
    bl FS_CLOSEDIR
    mov r0, r9
card_list_failed:
    mov r5, r8
    mov r8, #0
    b card_done
.pool

; r8 = offset, r9 = length, r10 = blocks
card_read:
    mov r5, r8
    ldr r0, =MAX_BLOCK
    cmp r9, r0
    subls r1, r10, #1
    cmpls r1, #{CARD_STREAM - 1}
    bhi card_read_range
    mul r0, r9, r10
    adds r0, r0, r8
    bcs card_read_range
card_read_block:
    bl card_lock
    ldr r0, =FILE_BR
    mov r1, #0
    str r1, [r0]
    ldr r0, =FILE_FIL
    mov r1, r11
    mov r2, #1                  ; FA_READ
    bl fs_open
    cmp r0, #0
    bne card_read_failed
    ldr r4, =BUF_END
    sub r4, r4, r9
    bic r4, r4, #3
    ldr r0, =FILE_FIL
    mov r1, r8
    bl FS_LSEEK
    cmp r0, #0
    bne card_read_closed
    cmp r9, #0
    beq card_read_ok
    ldr r0, =FILE_FIL
    mov r1, r4
    mov r2, r9
    ldr r3, =FILE_BR
    bl FS_READ
    cmp r0, #0
    bne card_read_closed
card_read_ok:
    ldr r0, =FILE_FIL
    ldr r5, [r0, #FIL_SIZE]
    bl FS_CLOSE
    bl card_unlock
    ldr r1, =FILE_BR
    ldr r1, [r1]
    add r1, r1, r8
    mov r0, #TR_READ_CARD
    bl transfer_note            ; the box on the display, for a read the host announced
    mov r0, r4
    ldr r1, =FILE_BR
    ldr r1, [r1]
    bl crc32
    sub r1, r4, #20
    ldr r4, =FILE_BR
    ldr r4, [r4]
    mov r2, #0
    str r2, [r1]
    str r8, [r1, #4]
    str r4, [r1, #8]
    str r0, [r1, #12]
    str r5, [r1, #16]
    mov r0, #{REPLY_CARD}
    add r2, r4, #20
    ldr r3, =BUF
    bl send_reply
    cmp r4, r9
    bne process_done
    add r8, r8, r9
    subs r10, r10, #1
    bne card_read_block
    b process_done
card_read_closed:
    mov r4, r0
    ldr r0, =FILE_FIL
    bl FS_CLOSE
    mov r0, r4
card_read_failed:
    mov r5, r8                  ; the block that failed
    mov r8, #0
    b card_done
card_read_range:
    mov r8, #0
    b card_range

; ---- the folder entries ---------------------------------------------------------------------------------------------
; Each returns a FatFs result in r0 where nothing else is said, and keeps r4 to r11.

; r0 = a folder object, r1 = a path: its entry. 4 (FR_NO_FILE) when only the last name is missing: the object is then ready for FAT_REGISTER.
card_find:
    push {{r1, r4, lr}}
    mov r4, r0
    mov r1, sp
    mov r2, #1
    bl FAT_MOUNTED
    cmp r0, #0
    bne card_found
    add r0, r4, #0x24
    str r0, [r4, #0x18]
    ldr r0, =CD_LFN
    str r0, [r4, #0x1C]
    mov r0, r4
    ldr r1, [sp]
    bl FAT_FOLLOW
card_found:
    pop {{r1, r4, pc}}

; r0 = a folder object: the sector of its entry into the window
card_sector:
    ldr r1, [r0, #0x10]
    ldr r0, [r0]
    b FAT_WINDOW

; r0 = a folder object: its entry into CD_SAVE
card_save:
    push {{r4, lr}}
    mov r4, r0
    bl card_sector
    cmp r0, #0
    popne {{r4, pc}}
    ldr r0, =CD_SAVE
    ldr r1, [r4, #0x14]
    mov r2, #32
    bl memcpy
    mov r0, #0
    pop {{r4, pc}}

; r0 = a folder object: attribute, times, first cluster and size of CD_SAVE into its entry; the name stays
card_patch:
    push {{r4, lr}}
    mov r4, r0
    bl card_sector
    cmp r0, #0
    popne {{r4, pc}}
    ldr r0, [r4, #0x14]
    ldr r1, =CD_SAVE
    ldrb r2, [r1, #11]
    strb r2, [r0, #11]
    add r0, r0, #13             ; byte 12 says how the short name is written
    add r1, r1, #13
    mov r2, #19
    bl copy_bytes
    ldr r0, [r4]
    mov r1, #1
    strb r1, [r0, #4]           ; the window has to be written
    mov r0, #0
    pop {{r4, pc}}

; r0 = a folder object: takes its entry away, the long name's entries first (dir_remove)
card_remove:
    push {{r4, r5, lr}}
    mov r4, r0
    ldrh r5, [r4, #6]
    ldrh r1, [r4, #0x20]
    ldr r2, =0xFFFF
    cmp r1, r2
    moveq r1, r5
    bl FAT_SDI
card_remove_next:
    cmp r0, #0
    popne {{r4, r5, pc}}
    mov r0, r4
    bl card_sector
    cmp r0, #0
    popne {{r4, r5, pc}}
    ldr r0, [r4, #0x14]
    mov r1, #0xE5
    strb r1, [r0]
    ldr r0, [r4]
    mov r1, #1
    strb r1, [r0, #4]
    ldrh r0, [r4, #6]
    cmp r0, r5
    movhs r0, #0
    pophs {{r4, r5, pc}}
    mov r0, r4
    mov r1, #0
    bl FAT_NEXT
    b card_remove_next

; r0 = a folder object, r1 = a first cluster: CD_T becomes that folder, its first entry
card_open:
    ldr r2, =CD_T
    ldr r3, [r0]
    str r3, [r2]
    str r1, [r2, #8]
    add r3, r2, #0x24
    str r3, [r2, #0x18]
    ldr r3, =CD_LFN
    str r3, [r2, #0x1C]
    mov r0, r2
    mov r1, #0
    b FAT_SDI

; r0 = a folder object, r1 = the first cluster of its entry: r0 = 1 when another entry of the folder begins there too, or when the folder
; cannot be read. Takes CD_T and CD_LFN.
card_twin:
    push {{r4, r5, r6, lr}}
    mov r4, r0
    mov r5, r1
    ldr r6, =CD_T
    ldr r1, [r4, #8]
    bl card_open
card_twin_next:
    cmp r0, #0
    bne card_twin_end
    mov r0, r6
    mov r1, #0
    bl FAT_DIR_READ
    cmp r0, #0
    bne card_twin_end
    bl card_same
    beq card_twin_pass
    ldr r0, [r6]
    ldrb r0, [r0]
    ldr r1, [r6, #0x14]
    bl FAT_CLUSTER
    cmp r0, r5
    moveq r0, #1
    popeq {{r4, r5, r6, pc}}
card_twin_pass:
    mov r0, r6
    mov r1, #0
    bl FAT_NEXT
    b card_twin_next
card_twin_end:
    subs r0, r0, #4             ; FR_NO_FILE: the end of the folder
    movne r0, #1
    pop {{r4, r5, r6, pc}}

; r4 = a folder object: Z set when CD_T has the same entry. Touches r0 to r2.
card_same:
    ldr r0, =CD_T
    ldr r1, [r0, #0x10]
    ldr r2, [r4, #0x10]
    cmp r1, r2
    ldreq r1, [r0, #0x14]
    ldreq r2, [r4, #0x14]
    cmpeq r1, r2
    bx lr

; r0 = a folder object: r0 = 1 when its entry is the sample file or a folder on the way to it. Takes CD_T and CD_LFN.
card_guard:
    push {{r4, lr}}
    mov r4, r0
    mov r0, #3
    bl file_path
card_guard_next:
    ldr r0, =CD_T
    ldr r1, =FILE_PATH
    bl card_find
    cmp r0, #0
    bne card_guard_up
    bl card_same
    moveq r0, #1
    popeq {{r4, pc}}
card_guard_up:                  ; the folder it is in
    ldr r1, =FILE_PATH
    mov r2, #0
card_guard_char:
    ldrb r0, [r1], #1
    cmp r0, #0x2F
    subeq r2, r1, #1
    cmp r0, #0
    bne card_guard_char
    cmp r2, #0
    moveq r0, #0
    popeq {{r4, pc}}
    strb r0, [r2]
    b card_guard_next
.pool

; r0 = a text in CD_WORK, r1 = 1 for a single name: r0 = 0 when FatFs takes it as it stands, r1 = behind its zero byte. A control character
; would end the path for FatFs, "." and ".." would leave the folder, and names of nothing but dots and spaces are cut to nothing.
card_text:
    push {{r4, r5, r6, lr}}
    mov r4, r1
    mov r5, #0                  ; characters of this name
    mov r6, #0                  ; those that are no dot and no space
    ldr r12, =CD_WORK_END
card_text_char:
    cmp r0, r12
    bhs card_text_bad
    ldrb r2, [r0], #1
    cmp r2, #0
    cmpne r2, #0x2F
    beq card_text_name
    cmp r2, #0x20
    blo card_text_bad
    cmp r2, #0x22               ; the characters FatFs refuses, and the backslash, a separator to it
    cmpne r2, #0x2A
    cmpne r2, #0x3A
    cmpne r2, #0x3C
    cmpne r2, #0x3E
    cmpne r2, #0x3F
    cmpne r2, #0x5C
    cmpne r2, #0x7C
    cmpne r2, #0x7F
    beq card_text_bad
    add r5, r5, #1
    cmp r2, #0x20
    cmpne r2, #0x2E
    movne r6, #1
    sub r3, r2, #0x81           ; the first of two bytes: 0x81 to 0x9F, 0xE0 to 0xFC. The second may be a backslash
    cmp r3, #0x1F
    subhs r3, r2, #0xE0
    cmphs r3, #0x1D
    bhs card_text_char
    cmp r0, r12
    bhs card_text_bad
    ldrb r2, [r0], #1
    cmp r2, #0x40
    bhs card_text_char
card_text_bad:
    mov r0, #1
    pop {{r4, r5, r6, pc}}
card_text_name:
    cmp r5, #0
    beq card_text_empty
    cmp r6, #0
    beq card_text_bad
card_text_next:
    mov r5, #0
    mov r6, #0
    cmp r2, #0
    moveq r1, r0
    moveq r0, #0
    popeq {{r4, r5, r6, pc}}
    cmp r4, #0
    beq card_text_char
    b card_text_bad
card_text_empty:
    cmp r4, #0
    beq card_text_next
    b card_text_bad

{lock_code(synth)}
.pool

; r8 = the size UPLOAD has to have, r9 = its date and time, r10 = 1: may replace. r4 is the old file's first cluster when there is one.
card_commit:
    ldr r0, =CD_A
    ldr r1, =card_upload
    bl card_find
    cmp r0, #0
    ldreq r0, =CD_A
    bleq card_save
    cmp r0, #0
    bne card_done
    ldr r0, =CD_SAVE
    ldr r1, [r0, #28]
    cmp r1, r8
    beq card_commit_whole
    bl card_unlock
    mov r4, #5
    b card_failed
card_commit_whole:
    cmp r9, #0
    movne r1, r9, lsr #16
    strhne r1, [r0, #22]
    strhne r9, [r0, #24]
    ldr r0, =CD_B
    mov r1, r11
    bl card_find
    cmp r0, #4
    beq card_commit_new
    cmp r0, #0
    bne card_done
    ldr r4, =CD_B
    ldr r0, [r4, #0x14]
    cmp r0, #0                  ; the root of the card
    beq card_no_name
    ldr r1, =CD_A
    ldr r2, [r1, #0x10]
    ldr r3, [r4, #0x10]
    cmp r2, r3
    ldreq r2, [r1, #0x14]
    cmpeq r2, r0
    beq card_no_name            ; UPLOAD itself
    tst r10, #1
    beq card_exists
    mov r0, r4
    bl card_sector
    cmp r0, #0
    bne card_done
    ldr r1, [r4, #0x14]
    ldrb r0, [r1, #11]
    tst r0, #0x11               ; a folder, or read only
    bne card_denied
    ldr r0, [r4]
    ldrb r0, [r0]
    bl FAT_CLUSTER
    mov r10, r0
    mov r0, r4
    bl card_guard
    cmp r0, #0
    bne card_refused
    mov r0, r4
    mov r1, r10
    cmp r1, #0
    blne card_twin
    cmp r0, #1
    moveq r10, #0
    ldr r0, =CD_A
    bl card_remove
    cmp r0, #0
    ldreq r0, [r4]
    bleq FAT_SYNC
    cmp r0, #0
    moveq r0, r4
    bleq card_patch
    b card_free_chain
card_commit_new:
    ldr r4, =CD_B
    ldr r0, =CD_A
    bl card_remove
    cmp r0, #0
    ldreq r0, [r4]
    bleq FAT_SYNC
    cmp r0, #0
    bne card_done
    mov r0, r4
    bl FAT_REGISTER
    cmp r0, #0
    bne card_commit_full
    mov r0, r4
    bl card_patch
    mov r10, #0
; r0 = the result so far, r4 = a folder object, r10 = the first cluster of what is no longer needed, 0: nothing. The entries go onto the card
; first, then the clusters are free.
card_free_chain:
    cmp r0, #0
    ldreq r0, [r4]
    bleq FAT_SYNC
    cmp r0, #0
    bne card_done
    cmp r10, #0
    beq card_done
    ldr r0, [r4]
    mov r1, r10
    bl FAT_REMOVE_CHAIN
    cmp r0, #0
    ldreq r0, [r4]
    bleq FAT_SYNC
    b card_done
card_commit_full:               ; no room for the name: the clusters of UPLOAD are free again
    mov r8, r0
    ldr r0, [r4]
    ldrb r0, [r0]
    ldr r1, =CD_SAVE
    bl FAT_CLUSTER
    movs r1, r0
    ldrne r0, [r4]
    blne FAT_REMOVE_CHAIN
    ldr r0, [r4]
    bl FAT_SYNC
    mov r0, r8
    b card_done
.pool

; r4 = the new name, behind the path
card_rename:
    mov r0, r4
    mov r1, #1
    bl card_text
    cmp r0, #0
    beq card_rename_path
    bl card_unlock
    b card_range
card_rename_path:               ; CD_PATH = the folder of the path, the new name
    ldr r1, =CD_PATH
    mov r3, r11
    mov r2, r1
card_rename_folder:
    ldrb r0, [r3], #1
    strb r0, [r1], #1
    cmp r0, #0x2F
    moveq r2, r1
    cmp r0, #0
    bne card_rename_folder
card_rename_name:
    ldrb r0, [r4], #1
    strb r0, [r2], #1
    cmp r0, #0
    bne card_rename_name
    ldr r4, =CD_A
    bl card_take
    ldr r0, =CD_B
    ldr r1, =CD_PATH
    bl card_find
    cmp r0, #4
    beq card_rename_new
    cmp r0, #0
    bne card_done
    ldr r1, =CD_B               ; the same entry: the name only changes between large and small letters
    ldr r2, [r1, #0x10]
    ldr r3, [r4, #0x10]
    cmp r2, r3
    ldreq r2, [r1, #0x14]
    ldreq r3, [r4, #0x14]
    cmpeq r2, r3
    bne card_exists
card_rename_new:
    ldr r0, =CD_B
    bl FAT_REGISTER
    cmp r0, #0
    ldreq r0, =CD_B
    bleq card_patch
    cmp r0, #0
    moveq r0, r4
    bleq card_remove
    mov r10, #0
    b card_free_chain

card_delete:
    ldr r4, =CD_A
    bl card_take
    ldr r1, =CD_SAVE
    ldrb r0, [r1, #11]
    tst r0, #1
    bne card_denied
    ldr r0, [r4]
    ldrb r0, [r0]
    bl FAT_CLUSTER
    mov r10, r0
    ldr r1, =CD_SAVE
    ldrb r0, [r1, #11]
    tst r0, #0x10
    beq card_delete_entry
    cmp r10, #0
    beq card_denied
    mov r0, r4
    mov r1, r10
    bl card_open
    cmp r0, #0
    ldreq r0, =CD_T
    moveq r1, #2                ; behind "." and ".."
    bleq FAT_SDI
    cmp r0, #0
    ldreq r0, =CD_T
    moveq r1, #0
    bleq FAT_DIR_READ
    cmp r0, #0
    beq card_denied
    cmp r0, #4
    bne card_done
card_delete_entry:
    mov r0, r4
    mov r1, r10
    cmp r1, #0
    blne card_twin
    cmp r0, #1
    moveq r10, #0
    mov r0, r4
    bl card_remove
    b card_free_chain

; r4 = CD_A: the entry of the path into it and into CD_SAVE; answers itself when there is none, for the root and for what is guarded.
card_take:
    push {{lr}}
    mov r0, r4
    mov r1, r11
    bl card_find
    cmp r0, #0
    bne card_take_failed
    ldr r0, [r4, #0x14]
    cmp r0, #0
    moveq r0, #6
    beq card_take_failed
    mov r0, r4
    bl card_save
    cmp r0, #0
    bne card_take_failed
    mov r0, r4
    bl card_guard
    cmp r0, #0
    popeq {{pc}}
    add sp, sp, #4
    b card_refused
card_take_failed:
    add sp, sp, #4
    b card_done
.pool
card_upload:
    .asciz "SD:{UPLOAD}"
.align 4
"""
