; TRANSFER: the box over the whole display while a computer writes a file onto the card over USB (FILE BEGIN, PLUGIN BEGIN and FILE
; COPY of tools/patch/blech_sysex.py): "TRANSFER:", the file's name below it, a bar and the percent.
; The commands run in CommandTask and only note what happened (transfer_note, reached through TR_VEC); the box is drawn by the UI task
; at the end of the frame hook, over whatever the screen, a window or an app drew, and only bytes that differ go into the frame
; buffer. The percent needs the total, which the host announces with the command TRANSFER (0x77). Without it (an older app) the box
; shows the name and a piece that runs through the bar, and no number.
; The box goes TR_DONE_MS after the last announced byte, at once when the host announces 0, and when nothing came for TR_LOST_MS
; (TR_OLD_MS without a total, where no end is announced). A DATA message on its way in counts as a sign of life.
; While it shows, keys, pads, encoder, knobs and touchpad stay away from the firmware (idle_input in script_hooks.s, which also takes
; care of releases); the power key goes through, and the Power Off window is not covered.
; A file read (FILE READ, FILE READ STREAM, CARD READ) shows the same box with "READING:", and only when the host announced it: TRANSFER
; with bit 31 set in the total. Reads nobody announced leave the display alone. A pattern plays on and PLAY and STOP go through;
; everything else waits as with a write.
; A running pattern, take or recording is stopped with the box's first frame, as DATA UTILITY does it: Korg's stop that also locks the
; transport (its byte +0x30E), so neither PLAY nor a MIDI start gets through; the lock goes with the box, and nothing starts again by
; itself. A BEGIN is answered once the lock is set, so no block is written while it runs.
; TR_AT lies in the state of blech_sysex.py (its STATE + 0xB0), FF at power-on until transfer_arm.
.equ TR_KIND, 0                 ; the file being written, its number in file_path + 1; 0: none
.equ TR_TOTAL, 4                ; the bytes the host announced, 0: unknown
.equ TR_DONE, 8                 ; the bytes on the card since then
.equ TR_TICK, 12                ; the OS tick of the last sign of life
.equ TR_SHOWN, 16               ; 1 while the box is on the display
.equ TR_BYTES, 20               ; the byte count of the message coming in, at the frame before
.equ TR_HELD, 24                ; 1 while the lock of the transport is ours
.equ TR_READ, 28                ; not 0: the announced total is a read, the port it came from (1 DIN, 2 USB)
.equ TR_READ_NAME, 32           ; the name of the file CARD reads, 23 bytes and a zero
.equ TR_READS, 0x40             ; transfer_note: r0 above this is a read of file r0 - 0x41, CARD's is TR_CARD_FILE
.equ TR_CARD_FILE, 14
.equ TR_UPLOAD, 14              ; TR_KIND of a CARD upload
.equ TR_CARD_PATH, 0xC01F420C   ; card_files.py CD_WORK + 12: "SD:/" and the path of the running CARD request
.equ TR_TRANSPORT, 0xC0030D28   ; -> the transport object: +0x308 its state, 0 stopped, +0x30E its lock
.equ TR_HALT, 0xC0082FE8        ; (transport object): stops it and sets the lock
.equ TR_WAITS, 50               ; a BEGIN waits for the stop at most this often, 5 ms each
.equ TR_MAGIC, 0x52454658       ; "XFER", in front of the address of transfer_note at TR_VEC
.equ TR_DONE_MS, 500
.equ TR_OLD_MS, 2000
.equ TR_LOST_MS, 6000
.equ TR_SLOW_MS, 20000          ; a read over DIN: a block of 32 KiB is 12 s on the line
.equ TR_STATE, 0xC0191000       ; blech_sysex.py STATE, its message buffer 0x100 behind it
.equ TR_S_MODE, 0x1C            ; blech_sysex.py S_MODE: not 0 while the DATA of a file is due
.equ TR_BUF_SIZE, 0x9300
.equ TR_NAME, 0xC019F300        ; blech_sysex.py FILE_NAME: the name in a PLUGIN BEGIN
.equ TR_DESC, 0xC033E6CC        ; the firmware's receive state: where the bytes go, bytes left, bytes in
.equ TR_TEXT_MAX, 122
.equ TR_BAR_X, 8
.equ TR_BAR_W, 112
.equ TR_BOX, 248                ; the stack of transfer_draw_box: 0 the columns of the name, 128 those of the percent, 160 its text,
.equ TR_TITLE, 176              ; 164 where the fill starts, 168 where it ends, 172 the percent's width, 176 the columns of the title,
                                ; 240 its first column, 244 its width
.equ TR_PIECE, 24

; From fx_card_load at power-on. Clobbers r0 to r2.
transfer_arm:
    ldr r0, =TR_VEC
    ldr r1, =TR_MAGIC
    ldr r2, =transfer_note
    stmia r0, {r1, r2}
    ldr r0, =TR_AT
    mov r1, #0
    str r1, [r0, #TR_KIND]
    str r1, [r0, #TR_TOTAL]
    str r1, [r0, #TR_DONE]
    str r1, [r0, #TR_SHOWN]
    str r1, [r0, #TR_HELD]
    str r1, [r0, #TR_READ]
    str r1, [r0, #TR_READ_NAME+20]
    bx lr
.pool
transfer_arm_end:

; CommandTask. r0 = 0xFF: the host announced r1 bytes (0: it is done or gives up), bit 31 for a read, r2 = the port. r0 above TR_READS: a
; block of file r0 - 0x41 was read, r1 = where it ends in the file. r0 = 1 to 14: file r0 - 1 is being written, r1
; more bytes of it are on the card (0 at a BEGIN, which waits here until the sequencer stands). r0 = 0: a sign of life only. Clobbers r0 to r3 and r12.
transfer_note:
    mov r12, r2
    ldr r2, =TR_AT
    ldr r3, =LM_OS_TICKS
    ldr r3, [r3]
    cmp r0, #0xFF
    beq transfer_note_total
    cmp r0, #0
    bne transfer_note_file
    str r3, [r2, #TR_TICK]
    bx lr
transfer_note_total:
    mov r0, #0
    str r3, [r2, #TR_TICK]
    str r0, [r2, #TR_DONE]
    movs r1, r1, lsl #1
    movcc r12, #0
    cmp r1, #0
    moveq r12, #0
    str r12, [r2, #TR_READ]
    mov r1, r1, lsr #1
    str r1, [r2, #TR_TOTAL]
    streq r0, [r2, #TR_KIND]
    bx lr
transfer_note_file:
    cmp r0, #TR_READS
    bhi transfer_note_read
    str r3, [r2, #TR_TICK]
    ldr r12, [r2, #TR_DONE]
    cmp r1, #0
    bne transfer_note_add
    ldr r3, [r2, #TR_READ]      ; a write behind an announced read: that total is not about it either
    cmp r3, #0
    strne r1, [r2, #TR_TOTAL]
    strne r1, [r2, #TR_READ]
    ldr r3, [r2, #TR_TOTAL]
    cmp r12, r3                 ; a BEGIN behind the last announced byte: the total is not about it
    strhs r1, [r2, #TR_TOTAL]
transfer_note_add:
    add r12, r12, r1
    str r12, [r2, #TR_DONE]
    str r0, [r2, #TR_KIND]
    cmp r1, #0
    bxne lr
    push {r4, lr}
    mov r4, #TR_WAITS
transfer_wait:
    ldr r12, =TR_TRANSPORT
    blx r12
    ldrb r0, [r0, #0x30E]       ; the lock is set behind the stop; the state is no sign, it stays 12 with a take to keep
    cmp r0, #0
    bne transfer_stands
    subs r4, r4, #1
    bmi transfer_stands
    mov r0, #5
    ldr r12, =OS_WAIT
    blx r12
    b transfer_wait
transfer_stands:
    pop {r4, pc}

transfer_note_read:
    ldr r12, [r2, #TR_READ]
    cmp r12, #0
    cmpne r1, #0
    bxeq lr                     ; not announced, or only the size asked for
    push {r4, lr}
    ldr r12, [r2, #TR_DONE]
    ldr r4, [r2, #TR_TOTAL]
    cmp r12, r4
    bhs transfer_read_out       ; the announced file is through, this is another one
    str r3, [r2, #TR_TICK]
    cmp r1, r12                 ; a block asked for again counts once
    strhi r1, [r2, #TR_DONE]
    sub r0, r0, #TR_READS
    cmp r0, #TR_CARD_FILE+1
    bne transfer_read_kind
    ldr r1, =TR_CARD_PATH
    ldr r3, [r2, #TR_KIND]      ; an upload read back for its check keeps the name it will get
    cmp r3, #TR_UPLOAD
    bne transfer_read_name
    ldr r3, [r1, #20]           ; "SD:/KORG/blechtribe/upload.tmp"
    ldr r4, =0x6F6C7075
    cmp r3, r4
    ldreq r3, [r1, #24]
    ldreq r4, =0x742E6461
    cmpeq r3, r4
    beq transfer_read_out
transfer_read_name:
    mov r4, r1
transfer_read_find:
    ldrb r3, [r4], #1
    cmp r3, #0x2F
    moveq r1, r4
    cmp r3, #0
    bne transfer_read_find
    add r12, r2, #TR_READ_NAME
    mov r4, #23
transfer_read_copy:
    ldrb r3, [r1], #1
    strb r3, [r12], #1
    cmp r3, #0
    beq transfer_read_kind
    subs r4, r4, #1
    bne transfer_read_copy
transfer_read_kind:
    str r0, [r2, #TR_KIND]
transfer_read_out:
    pop {r4, pc}
.pool

; UI task, the last to draw in the frame hook. Keeps r4 to r11.
transfer_frame:
    push {r4-r11, lr}
    ldr r4, =TR_AT
    ldr r0, [r4, #TR_KIND]
    sub r0, r0, #1
    cmp r0, #TR_CARD_FILE+1
    bhs transfer_hide
    ldr r7, =LM_OS_TICKS
    ldr r7, [r7]
    ldr r1, =TR_STATE           ; the DATA of a file on its way in: its count moves
    ldr r0, [r1, #TR_S_MODE]
    cmp r0, #0
    beq transfer_age
    ldr r2, =TR_DESC
    ldr r0, [r2]
    sub r0, r0, r1
    sub r0, r0, #0x100
    cmp r0, #TR_BUF_SIZE
    bhs transfer_age
    ldr r0, [r2, #8]
    ldr r1, [r4, #TR_BYTES]
    cmp r0, r1
    strne r0, [r4, #TR_BYTES]
    strne r7, [r4, #TR_TICK]
transfer_age:
    ldr r5, [r4, #TR_TOTAL]
    ldr r6, [r4, #TR_DONE]
    ldr r1, [r4, #TR_TICK]
    sub r1, r7, r1
    cmp r5, #0
    moveq r2, #TR_OLD_MS
    beq transfer_limit
    ldr r2, =TR_LOST_MS
    ldr r3, [r4, #TR_READ]
    cmp r3, #1
    ldreq r2, =TR_SLOW_MS
    cmp r6, r5
    movhs r6, r5
    movhs r2, #TR_DONE_MS
transfer_limit:
    cmp r1, r2                  ; signed: a note after the tick was read is no time at all
    ble transfer_draw
    mov r0, #0                  ; over, and a total not reached is forgotten
    str r0, [r4, #TR_KIND]
    str r0, [r4, #TR_TOTAL]
    str r0, [r4, #TR_DONE]
    str r0, [r4, #TR_READ]
transfer_hide:
    ldr r0, [r4, #TR_SHOWN]
    cmp r0, #1
    bne transfer_out
    mov r0, #0
    str r0, [r4, #TR_SHOWN]
    bl transfer_unlock          ; PLAY works again; the sequencer stays stopped
    ldr r1, =SCREEN_MANAGER     ; the firmware draws its own screen again
    ldr r1, [r1]
    cmp r1, #0
    cmnne r1, #1
    movne r2, #1
    strbne r2, [r1, #UI_REDRAW_AT]
transfer_out:
    pop {r4-r11, pc}

transfer_draw:
    mov r0, #1
    str r0, [r4, #TR_SHOWN]
    ldr r1, =SCREEN_MANAGER
    ldr r1, [r1]
    cmp r1, #0
    cmnne r1, #1
    beq transfer_out
    ldr r0, [r4, #TR_READ]
    cmp r0, #0
    bne transfer_draw_read
    bl transfer_halt
    b transfer_draw_window
transfer_draw_read:             ; the write before it may have left its lock
    bl transfer_unlock
transfer_draw_window:
    ldr r1, =SCREEN_MANAGER
    ldr r1, [r1]
    ldr r0, [r1, #0x24]
    cmp r0, #0
    beq transfer_draw_box
    ldr r0, [r1, #0x30]
    cmp r0, #WK_INDEX+3         ; the Power Off window
    beq transfer_out
transfer_draw_box:
    sub sp, sp, #TR_BOX
    mov r0, #0
    mov r1, #0
transfer_zero:
    str r0, [sp, r1]
    add r1, r1, #4
    cmp r1, #TR_BOX
    blo transfer_zero
    cmp r5, #0
    bne transfer_percent
    mov r0, r7, lsr #4          ; no total: a piece runs through the bar, about 60 columns a second
    mov r1, #TR_BAR_W+TR_PIECE
    bl egg_div
    str r1, [sp, #168]
    subs r1, r1, #TR_PIECE
    movmi r1, #0
    str r1, [sp, #164]
    b transfer_title
transfer_percent:
    cmp r5, #0x1000000          ; 100 times the bytes stays in 32 bits
    movhs r5, r5, lsr #8
    movhs r6, r6, lsr #8
    mov r1, #100
    mul r0, r6, r1
    mov r1, r5
    bl egg_div
    mov r6, r0                  ; the percent
    mov r1, #TR_BAR_W
    mul r0, r6, r1
    mov r1, #100
    bl egg_div
    str r0, [sp, #168]
    add r5, sp, #160
    cmp r6, #100
    moveq r0, #0x31
    strbeq r0, [r5], #1
    subeq r6, r6, #100
    cmpne r6, #10
    blo transfer_ones
    mov r0, r6                  ; the tens, also the 0 of 100
    mov r1, #10
    bl egg_div
    mov r6, r1
    add r0, r0, #0x30
    strb r0, [r5], #1
transfer_ones:
    add r0, r6, #0x30
    strb r0, [r5], #1
    mov r0, #0x25
    strb r0, [r5]               ; four characters fill the word; the one behind it, where the fill starts, is 0
    add r0, sp, #160
    add r1, sp, #128
    add r2, sp, #160
    bl transfer_text
    add r0, sp, #128
    sub r0, r1, r0
    sub r0, r0, #1
    str r0, [sp, #172]
transfer_title:
    ldr r0, [r4, #TR_READ]
    cmp r0, #0
    ldreq r0, =str_transfer
    ldrne r0, =str_reading
    add r1, sp, #TR_TITLE
    add r2, sp, #240
    bl transfer_text
    add r0, sp, #TR_TITLE+1
    sub r0, r1, r0
    str r0, [sp, #244]
    rsb r0, r0, #128
    mov r0, r0, lsr #1
    str r0, [sp, #240]
    mov r1, sp
    add r2, sp, #TR_TEXT_MAX
    bl transfer_name
    mov r8, sp
    sub r8, r1, r8
    sub r8, r8, #1              ; the name's width, cut at the edge if it must be
    cmp r8, #TR_TEXT_MAX
    movhi r8, #TR_TEXT_MAX
    rsb r9, r8, #128
    mov r9, r9, lsr #1          ; its first column
    mov r10, #0
    mov r11, #0                 ; 1 once a byte of the frame buffer changed
transfer_column:                ; r5 = rows 0 to 31, r6 = rows 32 to 63
    cmp r10, #0                 ; the frame with full corners: so the look (load_bar.py, restyle_reference) sees one box around it all,
    cmpne r10, #127             ; cuts its corners and leaves the bar and the edge alone
    mvneq r5, #0
    mvneq r6, #0
    beq transfer_store
    mov r5, #1
    mov r6, #0x80000000
    ldr r0, [sp, #240]
    ldr r1, [sp, #244]
    sub r0, r10, r0
    cmp r0, r1
    addlo r0, r0, #TR_TITLE
    ldrblo r0, [sp, r0]
    orrlo r5, r5, r0, lsl #7    ; the title in rows 7 to 13
    sub r0, r10, r9
    cmp r0, r8
    ldrblo r0, [sp, r0]
    orrlo r5, r5, r0, lsl #19   ; the name in rows 19 to 25
    ldr r1, [sp, #172]
    rsb r0, r1, #128
    sub r0, r10, r0, lsr #1
    cmp r0, r1
    addlo r0, r0, #128
    ldrblo r0, [sp, r0]
    orrlo r6, r6, r0, lsl #19   ; the percent in rows 51 to 57
    subs r0, r10, #TR_BAR_X     ; the bar in rows 32 to 44
    cmp r0, #TR_BAR_W
    bhs transfer_store
    cmp r0, #0
    cmpne r0, #TR_BAR_W-1
    beq transfer_filled
    ldr r1, [sp, #164]
    cmp r0, r1
    blo transfer_outline
    ldr r1, [sp, #168]
    cmp r0, r1
    bhs transfer_outline
transfer_filled:
    ldr r7, =0x1FFF
    orr r6, r6, r7
transfer_outline:
    orr r6, r6, #1
    orr r6, r6, #0x1000
transfer_store:
    ldr r2, =MG_VRAM
    add r2, r2, r10
    mov r3, #8
transfer_page:
    ldrb r0, [r2]
    and r1, r5, #0xFF
    cmp r0, r1
    strbne r1, [r2]
    movne r11, #1
    mov r5, r5, lsr #8
    cmp r3, #5
    moveq r5, r6
    add r2, r2, #128
    subs r3, r3, #1
    bne transfer_page
    add r10, r10, #1
    cmp r10, #128
    blo transfer_column
    add sp, sp, #TR_BOX
    cmp r11, #0
    beq transfer_out
    mov r0, #0
    mov r1, #0
    mov r2, #127
    mov r3, #63
    ldr r12, =MG_MARK
    blx r12
    b transfer_out
.pool

; Every frame of the box: stops the sequencer and locks it, unless a screen of the firmware (DATA UTILITY) holds the lock already.
; Clobbers r0 to r3 and r12.
transfer_halt:
    push {lr}
    ldr r12, =TR_TRANSPORT
    blx r12
    ldrb r1, [r0, #0x30E]
    cmp r1, #0
    bne transfer_halted
    mov r1, #1
    str r1, [r4, #TR_HELD]
    bl rs_halt                  ; a take of the blue's RESAMPLING ends too; keeps r0
    ldr r12, =TR_HALT
    blx r12
transfer_halted:
    pop {pc}

; Takes the lock of transfer_halt away when it is ours. Clobbers r0 to r3 and r12.
transfer_unlock:
    ldr r1, [r4, #TR_HELD]
    cmp r1, #1
    bxne lr
    push {lr}
    mov r1, #0
    str r1, [r4, #TR_HELD]
    ldr r12, =TR_TRANSPORT
    blx r12
    mov r1, #0
    strb r1, [r0, #0x30E]
    pop {pc}
.pool

; r4 = TR_AT, r1 and r2 as transfer_text: the name of the file. Clobbers r0, r3 and r12.
transfer_name:
    push {r5, lr}
    ldr r5, [r4, #TR_KIND]
    sub r5, r5, #1
    cmp r5, #TR_CARD_FILE+1
    movhs r5, #0
    ldr r3, =transfer_names
    ldr r0, [r3, r5, lsl #3]
    bl transfer_text
    ldr r3, =transfer_names+4
    ldr r0, [r3, r5, lsl #3]
    cmp r0, #0
    blne transfer_text
    pop {r5, pc}

; r0 = text, r1 = where its next column goes, r2 = the end of the room: the 5 x 7 font without its blank columns, one free column
; behind each character. -> r1 behind the last free column; columns past the room are counted, not written. Clobbers r0, r3 and r12.
transfer_text:
    push {r4-r6, lr}
transfer_char:
    ldrb r3, [r0], #1
    cmp r3, #0
    popeq {r4-r6, pc}
    sub r3, r3, #32
    cmp r3, #98
    movhs r3, #31
    add r3, r3, r3, lsl #2
    ldr r4, =SCRIPT_FONT
    add r4, r4, r3
    mov r5, #5
    mov r6, r1
transfer_glyph:
    ldrb r12, [r4], #1
    cmp r12, #0
    beq transfer_blank
    cmp r1, r2
    strblo r12, [r1]
    add r1, r1, #1
transfer_blank:
    subs r5, r5, #1
    bne transfer_glyph
    cmp r1, r6
    addeq r1, r1, #2            ; the space
    add r1, r1, #1
    b transfer_char
.pool
.align 4
transfer_names:                 ; by the file's number (blech_sysex.py file_path): the name, what comes behind it; 5 and 6 are no file, 11 and 12 are never written
    .word transfer_system, 0, transfer_original, 0, TR_NAME, transfer_blech, transfer_sample, 0, transfer_sample, 0
    .word 0, 0, 0, 0, TR_NAME, transfer_vsb, transfer_fx, 0, TR_NAME, transfer_bmp, TR_NAME, transfer_blla
    .word 0, 0, 0, 0, TR_NAME, 0      ; 13: a file for anywhere on the card, the name CARD's BEGIN gives (card_files.py)
    .word TR_AT+TR_READ_NAME, 0       ; 14: the file CARD reads
str_transfer:
    .asciz "TRANSFER:"
str_reading:
    .asciz "READING:"
transfer_system:
    .asciz "SYSTEM.VSB"
transfer_original:
    .asciz "ORIGINAL.BIN"
transfer_sample:                ; the temp file of a change is the sample file to come
    .asciz "e2sSample.all"
transfer_fx:
    .asciz "e2sFx.all"
transfer_blech:
    .asciz ".blech"
transfer_vsb:
    .asciz ".VSB"
transfer_bmp:
    .asciz ".bmp"
transfer_blla:
    .asciz ".blla"
.align 4
