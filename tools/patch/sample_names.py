# SPDX-License-Identifier: GPL-2.0-or-later
"""Names from canonical sample metadata, independent of DSP residency."""

READS = (0xC0035B3C, 0xC0035BA4, 0xC0035C08, 0xC0035CF8, 0xC0035DA8,
         0xC0035DE8, 0xC0035E18)


def source():
    return SOURCE


def dest_source():
    """IMPORT SAMPLE's destination test, placed apart from SOURCE where code room is left."""
    return DEST_SOURCE


def dest_name_source():
    """IMPORT SAMPLE's destination name, placed apart from SOURCE where code room is left."""
    return DEST_NAME_SOURCE


def collection_checks_source():
    """The two checks of the boot name pass, placed apart from SOURCE where code room is left."""
    return COLLECTION_CHECKS_SOURCE


def parser_read_source():
    """The parser's read for the name pass, placed apart from SOURCE where code room is left."""
    return PARSER_READ_SOURCE


SOURCE = r'''
; The native name getter keeps its candidate string in r4 and only tests r0's sign.
ss_name:
    push {r1-r3, r5, r12, lr}
    bl NAME_LOADED
    cmp r0, #0
    bge name_out
    mov r5, r0
    ldr r12, =ST
    ldr r1, [r12, #MODE]
    cmp r1, #1
    bne name_native
    ldr r1, =FILE_OWNER + 8
    ldr r1, [r1]
    cmp r1, #0
    bne name_native
    ldr r1, =NAMES + 12
    sub r0, r4, r1
    mov r0, r0, lsr #5
    bl loadable
    cmp r0, #0
    movne r0, #0
    bne name_out
name_native:
    mov r0, r5
name_out:
    pop {r1-r3, r5, r12, pc}
.pool

; The collection loader has finished its PCM reads; r0 is its still-open FIL.
names_close:
    push {r4-r6, r11, r12, lr}
    mov r4, r0
    mov r5, #0
    ldr r11, =ST
    ldr r0, [r11, #MODE]
    cmp r0, #1
    cmpeq r7, #0
    bne names_close_file
    mov r0, r4
    mov r1, #0
    bl F_LSEEK
    cmp r0, #0
    bne names_close_bad_index
    mov r0, r4
    ldr r1, =HDR
    mov r2, #4096
    add r3, r11, #GOT
    bl F_READ
    cmp r0, #0
    bne names_close_bad_index
    ldr r0, [r11, #GOT]
    cmp r0, #4096
    bne names_close_bad_index
    ; Only the name is checked here: an offset that points outside the file costs its own slot in names_read, not
    ; the whole collection (the firmware's own loader goes on past such an entry as well).
    bl names_header_name
    cmp r0, #0
    movne r5, #4
    bne names_close_file
    mov r0, r4
    bl names_read
    mov r5, r0
    b names_close_file
names_close_bad_index:
    mov r5, #4
names_close_file:
    mov r0, r4
    bl F_CLOSE
    orrs r5, r5, r0
    beq names_closed
    ldr r0, [r11, #MODE]
    cmp r0, #1
    moveq r0, #2
    streq r0, [r11, #MODE]
    ldr r0, =BOOT_LEASE
    ldr r0, [r0]
    cmp r0, #0
    blne owner_uncertain
names_closed:
    mov r0, r5
    pop {r4-r6, r11, r12, pc}
.pool

; r0 open FIL under its caller's library lease, r11 state. Returns 0 or I/O status 4.
names_read:
    push {r4-r8, lr}
    mov r4, r0
    bl anchor_for
    mov r5, #0
    ldr r6, [r11, #GEN]
names_slot:
    mov r0, r5
    bl indexed
    cmp r0, #0
    beq names_next
    mov r0, r5
    bl resident
    cmp r0, #0
    bne names_next
    ldr r1, =HDR + 16
    ldr r1, [r1, r5, lsl #2]
    mov r0, r4
    bl F_LSEEK
    cmp r0, #0
    bne names_io_error
    mov r0, r4
    mov r1, r5
    bl anchor_note
    mov r0, #1
    str r0, [r11, #PREP]
    mov r0, r4
    ldr r1, =DESC
    mvn r2, #0
    mov r3, #0
    bl PARSER
    mov r7, r0
    mov r0, #0
    str r0, [r11, #PREP]
    ldr r0, [r11, #GEN]
    cmp r0, r6
    bne names_io_error
    cmp r7, #4
    beq names_cut
    cmp r7, #0x7e
    bne names_bad_record
    ldr r1, =DESC
    ldrh r0, [r1]
    cmp r0, r5
    bne names_bad_record
    .word 0xE10F8000
    orr r0, r8, #0x80
    .word 0xE121F000
    ldr r0, [r11, #GEN]
    cmp r0, r6
    bne names_stale
    mov r0, r5
    bl resident
    cmp r0, #0
    bne names_published
    ldr r0, =NAMES + 12
    add r0, r0, r5, lsl #5
    ldr r1, =DESC + 2
    mov r2, #16
names_copy:
    ldrb r3, [r1], #1
    strb r3, [r0], #1
    subs r2, r2, #1
    bne names_copy
names_published:
    .word 0xE121F008
    b names_next
names_stale:
    .word 0xE121F008
    b names_io_error
names_cut:
    ; A read error with the file pointer at the end: the record runs past the end of the file (cut, or its offset points
    ; behind the end). Only this slot fails; a read error inside the file stays an I/O error.
    mov r0, r4
    bl names_past_end
    cmp r0, #0
    beq names_io_error
names_bad_record:
    mov r0, r5
    bl set_failed
names_next:
    add r5, r5, #1
    ldr r0, =LAST_USER
    cmp r5, r0
    bls names_slot
    mov r0, #0
    pop {r4-r8, pc}
names_io_error:
    mov r0, #4
    pop {r4-r8, pc}
.pool
'''

DEST_SOURCE = r'''
; IMPORT SAMPLE's destination selector shows a slot's name only when the firmware's test 0xC007DEAC (PCM in the DSP)
; passes. A sample the swap keeps on the card counts as used too, so its slot shows its name instead of looking free.
; r0 selector list, r1 slot.
ss_dest_used:
    push {r1-r4, r12, lr}
    mov r4, r1
    bl DEST_USED
    cmp r0, #0
    bne dest_used_out
    mov r0, r4
    bl dest_listed
dest_used_out:
    pop {r1-r4, r12, pc}

; r0 slot: 1 when the swap holds the slot's sample on the card (indexed, not failed). Clobbers r1-r3, r12.
dest_listed:
    ldr r12, =ST
    ldr r1, [r12, #MODE]
    cmp r1, #1
    bne dest_none
    ldr r1, =FILE_OWNER + 8
    ldr r1, [r1]
    cmp r1, #0
    beq loadable
dest_none:
    mov r0, #0
    bx lr
.pool

'''

DEST_NAME_SOURCE = r'''
; r0 list, r1 slot: the firmware's name for a resident sample, else the name the swap read from the card into the
; name table, copied into the firmware's own 17-byte name buffer.
ss_dest_name:
    push {r4, r5, lr}
    mov r4, r0
    mov r5, r1
    bl DEST_USED
    cmp r0, #0
    mov r0, r4
    mov r1, r5
    popne {r4, r5, lr}
    bne DEST_NAME
    ldr r0, =DEST_NAME_BUF
    ldr r1, =NAMES + 12
    add r1, r1, r5, lsl #5
    mov r2, #16
    bl STRNCPY
    ldr r0, =DEST_NAME_BUF
    mov r1, #0
    strb r1, [r0, #16]
    pop {r4, r5, pc}

.pool
'''

PARSER_READ_SOURCE = r'''
names_parser_read:
    push {r4-r6, lr}
    mov r4, r3
    mov r5, r2
    bl F_READ
    cmp r0, #0
    bne names_read_return
    ldr r6, =ST
    ldr r6, [r6, #PREP]
    cmp r6, #1
    bne names_read_return
    ldr r6, [r4]
    cmp r6, r5
    movne r0, #1
names_read_return:
    pop {r4-r6, pc}
.pool

'''

COLLECTION_CHECKS_SOURCE = r'''
; r0 = 0 when HDR starts with the collection's name "e2s sample all", 0x1A, 0. Clobbers r1 to r3 and r12.
names_header_name:
    ldr r0, =HDR
    ldmia r0, {r0-r3}
    ldr r12, =0x20733265
    cmp r0, r12
    ldreq r12, =0x706D6173
    cmpeq r1, r12
    ldreq r12, =0x6120656C
    cmpeq r2, r12
    ldreq r12, =0x001A6C6C
    cmpeq r3, r12
    moveq r0, #0
    movne r0, #1
    bx lr

; r0 FIL: 1 when its pointer stands at or behind the end of the file (FatFs: +8 pointer, +12 size), else 0. Clobbers r1.
names_past_end:
    ldr r1, [r0, #12]
    ldr r0, [r0, #8]
    cmp r0, r1
    movhs r0, #1
    movlo r0, #0
    bx lr
.pool
'''
