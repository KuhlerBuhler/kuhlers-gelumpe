; The WAV player: streams a WAV of SD:Recordings from the card into the DSP ring that recording_dsp.s adds to the output, behind
; the master effect and the tube curve and in front of the recording's tap.
; UiTask picks the file, sets the level and posts requests; CommandTask alone owns the context, the file and the ring
; (player_service, behind nr_service). FatFs goes through card_call. The sample swap, the recording's writer and the SysEx file
; commands run in CommandTask as well, so none of them is in the middle of a card call when a step starts.
; 48 kHz, 16 bit, mono or stereo. At level 100 the DSP adds the file's sample values unchanged.
.equ PL_MAGIC, 0
.equ PL_REQUEST, 4              ; 1 start PL_PATH, 2 stop
.equ PL_PHASE, 8                ; 0 stopped, 1 plays, 3 opens the file
.equ PL_ERROR, 12               ; PL_E_*, why the last start or playback ended, 0 none
.equ PL_CONTEXT, 16             ; the heap block, CommandTask's
.equ PL_POSITION, 20            ; frames played
.equ PL_TOTAL, 24               ; frames of the file, kept after the end
.equ PL_LEVEL, 28               ; 0 to 100
.equ PL_GAPS, 32                ; frames the ring was empty before the end of the file
.equ PL_TURNED, 36              ; OS tick of the last turn of the dial, 0 when the value line shows the time
.equ PL_DRAWN, 40               ; what player_frame drew last
.equ PL_PATH, 48
.equ PL_PATH_BYTES, 64          ; "SD:Recordings/" and a name of at most 31 characters (menu_dir_next)
.equ PL_MARK, 0x31594C50        ; "PLY1"
.equ PL_LEVEL_MS, 1200          ; how long the value line shows LEVEL behind a turn of the dial

.equ PL_E_CARD, 1
.equ PL_E_NO_CARD, 2
.equ PL_E_NOT_WAV, 3
.equ PL_E_RATE, 4
.equ PL_E_BITS, 5
.equ PL_E_CHANNELS, 6
.equ PL_E_EMPTY, 7
.equ PL_E_MEMORY, 8
.equ PL_E_DSP, 9

; The context. RR_PORT of the recording's reader lies in it (rec_reader_fetch wants its timeout mark there).
.equ PC_READER, 0
.equ PC_FIL, 160
.equ PC_COUNT, 736              ; f_read's result
.equ PC_CHANNELS, 740
.equ PC_LEFT, 744               ; bytes of the data chunk not read yet
.equ PC_WRITE, 748              ; the ring offset the next frame goes to
.equ PC_WRITTEN, 752            ; bytes put into the ring
.equ PC_SENT, 756               ; the control word sent last
.equ PC_EMPTY, 760              ; the DSP's empty count at the start
.equ PC_DSP, 764                ; PLAY_POINTER and PLAY_EMPTY as read
.equ PC_WORD, 772               ; the control word on its way
.equ PC_RAW, 776                ; the heap block as the heap gave it; the context is aligned to a cache line for the card driver
.equ PC_BUFFER, 800
.equ PC_BLOCK, 16384            ; bytes of the ring filled with one card read
.equ PC_HALF, 8192
.equ PC_SIZE, PC_BUFFER + PC_BLOCK + 32
.equ PC_ZERO_WORDS, 200
.equ PC_PIECE, 4096             ; bytes per hold of the DSP lock
.equ PC_BLOCKS, 4               ; blocks per step at most
.equ PC_GUARD, 64               ; the ring never fills up to the read pointer: equal means empty
.equ PC_CHUNKS, 64              ; chunks looked at before "data"
.align 4

; -> r0 = the public state, zeroed at the first use. Clobbers r1 to r3.
pl_init:
    .word 0xE10F3000                 ; mrs r3, cpsr
    orr r1, r3, #0xC0
    .word 0xE121F001                 ; msr cpsr_c, r1
    ldr r0, =PLAYER
    ldr r1, [r0]
    ldr r2, =PL_MARK
    cmp r1, r2
    beq pl_init_done
    mov r1, #0
    mov r2, #PL_PATH+PL_PATH_BYTES-4
pl_init_zero:
    str r1, [r0, r2]
    subs r2, r2, #4
    bpl pl_init_zero
    mov r1, #100
    str r1, [r0, #PL_LEVEL]
    ldr r1, =PL_MARK
    str r1, [r0]
pl_init_done:
    .word 0xE121F003                 ; msr cpsr_c, r3
    bx lr
.pool

; -> r0 = 1 (NE) while the player plays or is about to, else 0 (EQ). Clobbers r1 to r3.
pl_active:
    push {lr}
    bl pl_init
    ldr r1, [r0, #PL_REQUEST]
    ldr r2, [r0, #PL_PHASE]
    mov r0, #0
    cmp r1, #1
    moveq r0, #1
    beq pl_active_done
    cmp r1, #2
    beq pl_active_done
    cmp r2, #0
    movne r0, #1
pl_active_done:
    cmp r0, #0
    pop {pc}

; ---- CommandTask

player_service:
    push {r4-r9, lr}
    bl pl_init
    mov r4, r0
    .word 0xE10F2000                 ; mrs r2, cpsr
    orr r1, r2, #0xC0
    .word 0xE121F001                 ; msr cpsr_c, r1
    ldr r6, [r4, #PL_REQUEST]
    mov r1, #0
    str r1, [r4, #PL_REQUEST]
    cmp r6, #1
    moveq r1, #3
    streq r1, [r4, #PL_PHASE]
    .word 0xE121F002                 ; msr cpsr_c, r2
    ldr r5, [r4, #PL_CONTEXT]
    cmp r5, #0
    beq pl_service_idle
    cmp r6, #0
    beq pl_service_run
    mov r0, #0
    bl pl_close
pl_service_idle:
    cmp r6, #1
    bleq pl_open
    pop {r4-r9, pc}
pl_service_run:
    bl pl_step
    pop {r4-r9, pc}

; r4 public state, r5 context: one step of a playback. Clobbers r0 to r3, r6 to r9 and r12.
pl_step:
    push {lr}
    bl pl_card_ok
    cmp r0, #0
    bne pl_step_close
    bl pl_korg_screen
    movne r0, #0
    bne pl_step_close
    bl pl_sync
    cmp r0, #0
    bne pl_step_close
    ldr r0, [r5, #PC_LEFT]
    cmp r0, #0
    bne pl_step_fill
    ldr r1, [r5, #PC_DSP]            ; all of it is in the ring and played: the end
    ldr r2, [r5, #PC_WRITE]
    add r2, r2, #PL_RING_HIGH
    add r2, r2, #PL_RING_LOW
    cmp r1, r2
    moveq r0, #0
    beq pl_step_close
    ldr r0, [r5, #PC_DSP+4]
    str r0, [r5, #PC_EMPTY]          ; empty from here on is the end, not a gap
    b pl_step_level
pl_step_fill:
    ldr r0, [r5, #PC_DSP+4]
    ldr r1, [r5, #PC_EMPTY]
    sub r0, r0, r1
    str r0, [r4, #PL_GAPS]
    mov r9, #PC_BLOCKS
pl_step_block:
    bl pl_fill
    cmp r0, #0
    bne pl_step_close
    cmp r6, #0
    beq pl_step_level
    bl pl_control
    subs r9, r9, #1
    bne pl_step_block
pl_step_level:
    bl pl_control
    pop {pc}
pl_step_close:
    bl pl_close
    pop {pc}

; -> r0 = 0, or PL_E_NO_CARD without a card. Clobbers r1.
pl_card_ok:
    ldr r0, =REC_SD_INPUT
    ldr r0, [r0]
    tst r0, #REC_SD_DETECT
    moveq r0, #0
    movne r0, #PL_E_NO_CARD
    bx lr

; NE on a screen of DATA UTILITY of the firmware (15 to 44): its card functions call FatFs without card_call, so the player is off
; there. DATA UTILITY stops the sequencer as well. Clobbers r1 and r2.
pl_korg_screen:
    ldr r1, =SCREEN_MANAGER
    ldr r1, [r1]
    cmp r1, #0
    cmnne r1, #1
    beq pl_korg_screen_no
    ldr r1, [r1, #0x2C]
    cmp r1, #15
    blo pl_korg_screen_no
    cmp r1, #MENU_SCREEN
    bhs pl_korg_screen_no
    cmp r1, #0
    bx lr
pl_korg_screen_no:
    cmp r1, r1
    bx lr
.pool

; r4, r5: reads the DSP's pointer and empty count -> PL_POSITION; r0 = 0 or PL_E_DSP. Clobbers r1 to r3 and r12.
; The pointer never passes the end of what was written, so the bytes still in the ring give the position without counting laps.
pl_sync:
    push {r4, r6, lr}
    mov r6, r4
    mov r4, r5
    ldr r0, =PL_POINTER
    add r1, r5, #PC_DSP
    mov r2, #4
    mov r3, #RR_AS_READ
    bl rec_reader_fetch
    ldr r0, [r5, #PC_READER+RR_PORT]
    cmp r0, #0
    movne r0, #PL_E_DSP
    bne pl_sync_done
    bl pl_queued
    ldr r1, [r5, #PC_WRITTEN]
    sub r1, r1, r0
    mov r1, r1, lsr #2
    ldr r0, [r6, #PL_TOTAL]
    cmp r1, r0                       ; the last block is filled up with silence
    movhi r1, r0
    str r1, [r6, #PL_POSITION]
    mov r0, #0
pl_sync_done:
    pop {r4, r6, pc}

; r5 -> r0 = bytes in the ring the DSP has not played yet. Clobbers r1.
pl_queued:
    ldr r0, [r5, #PC_WRITE]
    add r0, r0, #PL_RING_HIGH
    add r0, r0, #PL_RING_LOW
    ldr r1, [r5, #PC_DSP]
    subs r0, r0, r1
    addmi r0, r0, #PL_RING_BYTES
    bx lr
.pool

; r4, r5: the control word (level in the high half, the ring's end in units of 32 bytes in the low one) goes to the DSP when it
; changed. The DSP takes any mix of an old and a new half (recording_dsp.s). Clobbers r0 to r3 and r12.
pl_control:
    push {lr}
    ldr r0, [r4, #PL_LEVEL]          ; the level's square, so the dial follows the ear: 0x8000 at 100, never 0, which is stop
    mul r1, r0, r0
    mov r0, r1, lsl #15
    ldr r1, =10000
    bl glide_divide
    cmp r0, #0
    moveq r0, #1
    rsb r0, r0, #0
    mov r0, r0, lsl #16
    ldr r1, [r5, #PC_WRITE]
    add r1, r1, #PL_RING_HIGH
    add r1, r1, #PL_RING_LOW
    mov r1, r1, lsl #11
    orr r0, r0, r1, lsr #16
pl_control_send:                     ; r0 = the word
    ldr r1, [r5, #PC_SENT]
    cmp r0, r1
    popeq {pc}
    str r0, [r5, #PC_SENT]
    str r0, [r5, #PC_WORD]
    ldr r0, =PL_CONTROL
    add r1, r5, #PC_WORD
    mov r2, #2
    bl rec_reader_write
    pop {pc}
.pool

; r4, r5: one block from the card into the ring -> r0 = 0 or an error, r6 = the bytes put in, 0 with no room or no data left.
; Clobbers r1 to r3, r7, r8 and r12.
pl_fill:
    push {lr}
    ldr r7, [r5, #PC_LEFT]
    cmp r7, #0
    beq pl_fill_none
    bl pl_queued
    mov r1, #PL_RING_BYTES
    sub r1, r1, #PC_GUARD
    sub r6, r1, r0
    cmp r6, #PC_BLOCK                ; whole blocks only: a card read for a few frames costs as much as one for a block
    blo pl_fill_none
    mov r6, #PC_BLOCK
    ldr r8, [r5, #PC_CHANNELS]
    add r1, r5, #PC_BUFFER
    mov r2, r6
    cmp r8, #1                       ; mono: read into the upper half, then spread over the whole block
    addeq r1, r1, #PC_HALF
    moveq r2, r6, lsr #1
    cmp r2, r7
    movhi r2, r7
    mov r8, r2
    bl pl_read
    cmp r0, #0
    popne {pc}
    ldr r6, [r5, #PC_COUNT]
    cmp r6, r8                       ; shorter than its header says: what is there is the rest
    subeq r7, r7, r6
    movne r7, #0
    str r7, [r5, #PC_LEFT]
    ldr r8, [r5, #PC_CHANNELS]
    cmp r8, #1
    biceq r6, r6, #1
    bicne r6, r6, #3
    add r1, r5, #PC_BUFFER
    bne pl_fill_pad
    add r2, r1, #PC_HALF
    mov r3, r6
    b pl_fill_mono_check
pl_fill_mono:
    ldrh r0, [r2], #2
    orr r0, r0, r0, lsl #16
    str r0, [r1], #4
    sub r3, r3, #2
pl_fill_mono_check:
    cmp r3, #0
    bne pl_fill_mono
    mov r6, r6, lsl #1
    add r1, r5, #PC_BUFFER
pl_fill_pad:                         ; silence up to a whole unit of the control word
    mov r0, #0
pl_fill_pad_next:
    tst r6, #31
    strne r0, [r1, r6]
    addne r6, r6, #4
    bne pl_fill_pad_next
    cmp r6, #0
    beq pl_fill_none
    ldr r7, [r5, #PC_WRITE]
    mov r8, r6
    push {r9, r10}
    add r9, r5, #PC_BUFFER
pl_fill_piece:
    mov r10, r8
    cmp r10, #PC_PIECE
    movhi r10, #PC_PIECE
    rsb r1, r7, #PL_RING_BYTES
    cmp r10, r1
    movhi r10, r1
    add r0, r7, #PL_RING_HIGH
    add r0, r0, #PL_RING_LOW
    mov r1, r9
    mov r2, r10, lsr #1
    bl rec_reader_write
    add r9, r9, r10
    add r7, r7, r10
    cmp r7, #PL_RING_BYTES
    movhs r7, #0
    subs r8, r8, r10
    bne pl_fill_piece
    pop {r9, r10}
    str r7, [r5, #PC_WRITE]
    ldr r0, [r5, #PC_WRITTEN]
    add r0, r0, r6
    str r0, [r5, #PC_WRITTEN]
    mov r0, #0
    pop {pc}
pl_fill_none:
    mov r6, #0
    mov r0, #0
    pop {pc}
.pool

; r5 context, r1 target, r2 bytes -> r0 = 0 (PC_COUNT the bytes read) or PL_E_CARD. Clobbers r1 to r3 and r12.
pl_read:
    push {lr}
    add r0, r5, #PC_FIL
    add r3, r5, #PC_COUNT
    ldr r12, =FS_READ
    bl card_call
    cmp r0, #0
    movne r0, #PL_E_CARD
    pop {pc}

; r5 context, r1 target, r2 bytes -> r0 = 0 when all of them came, else an error.
pl_read_all:
    push {r6, lr}
    mov r6, r2
    bl pl_read
    cmp r0, #0
    popne {r6, pc}
    ldr r1, [r5, #PC_COUNT]
    cmp r1, r6
    movne r0, #PL_E_NOT_WAV
    pop {r6, pc}
.pool

; r4 public state: opens PL_PATH, reads its header, fills the ring and lets the DSP play. Clobbers r0 to r3, r5 to r9 and r12.
pl_open:
    push {lr}
    mov r0, #0
    str r0, [r4, #PL_ERROR]
    str r0, [r4, #PL_POSITION]
    str r0, [r4, #PL_TOTAL]
    str r0, [r4, #PL_GAPS]
    bl nr_enabled
    cmp r0, #0
    moveq r0, #PL_E_DSP
    beq pl_open_error
    bl pl_card_ok
    cmp r0, #0
    bne pl_open_error
    ldr r0, =PC_SIZE
    ldr r12, =MG_ALLOC
    blx r12
    cmp r0, #0
    moveq r0, #PL_E_MEMORY
    beq pl_open_error
    mov r6, r0
    add r5, r0, #31
    bic r5, r5, #31
    mov r0, r5
    mov r1, #0
    mov r2, #PC_ZERO_WORDS
pl_open_zero:
    str r1, [r0], #4
    subs r2, r2, #1
    bne pl_open_zero
    str r6, [r5, #PC_RAW]
    str r5, [r4, #PL_CONTEXT]
    add r0, r5, #PC_FIL
    add r1, r4, #PL_PATH
    mov r2, #1
    ldr r12, =FS_OPEN
    bl card_call
    cmp r0, #0
    movne r0, #PL_E_CARD
    bne pl_open_free
    bl pl_header
    cmp r0, #0
    bne pl_open_close
    ldr r0, =PL_RING                 ; stopped since the last playback, the DSP's pointer rests at the start of the ring
    str r0, [r5, #PC_DSP]
    mov r9, #PC_BLOCKS
pl_open_block:
    bl pl_fill
    cmp r0, #0
    bne pl_open_close
    cmp r6, #0
    beq pl_open_play
    subs r9, r9, #1
    bne pl_open_block
pl_open_play:
    bl pl_sync
    cmp r0, #0
    bne pl_open_close
    ldr r0, [r5, #PC_DSP+4]
    str r0, [r5, #PC_EMPTY]
    ldr r0, [r5, #PC_WRITE]          ; the end first, with the level still at stop: the level then starts it
    add r0, r0, #PL_RING_HIGH
    add r0, r0, #PL_RING_LOW
    mov r0, r0, lsl #11
    mov r0, r0, lsr #16
    bl pl_control_word
    bl pl_control
    mov r0, #1
    str r0, [r4, #PL_PHASE]
    pop {pc}
pl_open_close:
    bl pl_close
    pop {pc}
pl_open_free:
    bl pl_free
    pop {pc}
pl_open_error:
    str r0, [r4, #PL_ERROR]
    mov r0, #0
    str r0, [r4, #PL_PHASE]
    pop {pc}
.pool

; r0 = a control word, r5 context: sends it. Clobbers r0 to r3 and r12.
pl_control_word:
    push {lr}
    b pl_control_send

; r0 = an error or 0, r4, r5: stops the DSP's player, closes the file and gives the memory back. Clobbers r0 to r3 and r12.
pl_close:
    push {r0, lr}
    mov r0, #0
    bl pl_control_word
    add r0, r5, #PC_FIL
    ldr r12, =FS_CLOSE
    bl card_call
    pop {r0, lr}
pl_free:
    push {r0, lr}
    mov r1, #0
    str r1, [r4, #PL_CONTEXT]
    ldr r0, [r5, #PC_RAW]
    ldr r12, =MG_FREE
    blx r12
    pop {r0, lr}
    str r0, [r4, #PL_ERROR]
    mov r0, #0
    str r0, [r4, #PL_POSITION]
    str r0, [r4, #PL_PHASE]
    bx lr
.pool

; r4, r5 with the file just opened: reads the chunks up to "data" -> r0 = 0 or an error; PC_CHANNELS, PC_LEFT, PL_TOTAL set, the
; file at the first sample. Clobbers r1 to r3, r6 to r9 and r12.
pl_header:
    push {lr}
    add r1, r5, #PC_BUFFER
    mov r2, #12
    bl pl_read_all
    cmp r0, #0
    popne {pc}
    ldr r0, [r5, #PC_BUFFER]
    ldr r1, =0x46464952              ; "RIFF"
    cmp r0, r1
    ldreq r0, [r5, #PC_BUFFER+8]
    ldreq r1, =0x45564157            ; "WAVE"
    cmpeq r0, r1
    bne pl_header_bad
    mov r6, #12
    mov r9, #PC_CHUNKS
pl_header_chunk:
    subs r9, r9, #1
    beq pl_header_bad
    add r1, r5, #PC_BUFFER
    mov r2, #8
    bl pl_read_all
    cmp r0, #0
    popne {pc}
    add r6, r6, #8
    ldr r0, [r5, #PC_BUFFER]
    ldr r7, [r5, #PC_BUFFER+4]
    ldr r1, =0x61746164              ; "data"
    cmp r0, r1
    beq pl_header_data
    ldr r1, =0x20746D66              ; "fmt "
    cmp r0, r1
    bne pl_header_skip
    cmp r7, #16
    blo pl_header_bad
    add r1, r5, #PC_BUFFER
    mov r2, r7
    cmp r2, #40
    movhi r2, #40
    bl pl_read_all
    cmp r0, #0
    popne {pc}
    bl pl_format
    cmp r0, #0
    popne {pc}
pl_header_skip:
    and r0, r7, #1
    add r7, r7, r0
    adds r6, r6, r7
    bcs pl_header_bad
    ldr r0, [r5, #PC_FIL+FF_FSIZE]
    cmp r6, r0
    bhs pl_header_bad
    add r0, r5, #PC_FIL
    mov r1, r6
    ldr r12, =FS_LSEEK
    bl card_call
    cmp r0, #0
    movne r0, #PL_E_CARD
    popne {pc}
    b pl_header_chunk
pl_header_data:
    ldr r8, [r5, #PC_CHANNELS]
    cmp r8, #0
    beq pl_header_bad
    ldr r0, [r5, #PC_FIL+FF_FSIZE]
    sub r0, r0, r6
    cmp r7, #0                       ; no size: a take that lost power before its header was finished
    cmpne r7, r0
    movhi r7, r0
    moveq r7, r0
    cmp r8, #1
    biceq r7, r7, #1
    bicne r7, r7, #3
    moveq r0, r7, lsr #1
    movne r0, r7, lsr #2
    str r7, [r5, #PC_LEFT]
    str r0, [r4, #PL_TOTAL]
    cmp r0, #0
    moveq r0, #PL_E_EMPTY
    movne r0, #0
    pop {pc}
pl_header_bad:
    mov r0, #PL_E_NOT_WAV
    pop {pc}
.pool

; r5, the "fmt " chunk in PC_BUFFER, r7 its size -> r0 = 0 or an error, PC_CHANNELS set. Clobbers r1 and r2.
pl_format:
    add r2, r5, #PC_BUFFER
    ldrh r0, [r2]
    ldr r1, =0xFFFE                  ; the extensible form names the format at +24
    cmp r0, r1
    bne pl_format_tag
    cmp r7, #40
    movlo r0, #PL_E_NOT_WAV
    bxlo lr
    ldrh r0, [r2, #24]
pl_format_tag:
    cmp r0, #1                       ; PCM
    movne r0, #PL_E_BITS
    bxne lr
    ldrh r1, [r2, #14]
    cmp r1, #16
    movne r0, #PL_E_BITS
    bxne lr
    ldr r0, [r2, #4]
    ldr r1, =48000
    cmp r0, r1
    movne r0, #PL_E_RATE
    bxne lr
    ldrh r1, [r2, #2]
    sub r0, r1, #1
    cmp r0, #1
    movhi r0, #PL_E_CHANNELS
    bxhi lr
    str r1, [r5, #PC_CHANNELS]
    mov r0, #0
    bx lr
.pool

; ---- UiTask: the page PLAY WAV of the BLECH menu (kind 77, script_menu.s), a row of level 1 so it opens while a pattern plays.
; ENTER opens the browser of SD:Recordings (M_SPLASH_OPEN, M_BRW_WAV 2), ENTER on a file plays it and opens the view of the player
; (M_IS_STEP): the name, the time and the rest, the dial is the level, ENTER stops and starts, EXIT goes back to the files. The
; playback goes on outside the menu.

; -> r0 = 1 when the build and the set have the player, so the row is there. Clobbers r1 to r3.
pl_row:
    b nr_enabled

; -> r0 = 1 (NE) while the view of the player is open. Clobbers r1.
pl_viewing:
    ldr r1, =MENU_STATE
    ldr r0, [r1, #M_LEVEL]
    cmp r0, #1
    ldrbeq r0, [r1, #M_SPLASH_OPEN]
    ldrbeq r1, [r1, #M_IS_STEP]
    andeq r0, r0, r1
    movne r0, #0
    cmp r0, #0
    bx lr
.pool

; the texts of the page, from menu_texts_fill (r5 = MENU_STATE)
pl_text:
    add r0, r5, #M_TITLE
    ldr r1, =pl_str_page
    bl menu_copy
    ldrb r0, [r5, #M_SPLASH_OPEN]
    cmp r0, #0
    beq menu_text_splash_status
    ldrb r0, [r5, #M_IS_STEP]
    cmp r0, #0
    bne pl_text_view
    mov r0, #2
    bl menu_brw_mode
    b menu_text_splash_pick
pl_text_view:
    bl pl_init
    mov r4, r0
    add r1, r4, #PL_PATH
    mov r2, r1
pl_text_name:                        ; the name behind the last slash, without its suffix
    ldrb r0, [r2], #1
    cmp r0, #0x2F
    moveq r1, r2
    cmp r0, #0
    bne pl_text_name
    sub r3, r2, r1
    sub r3, r3, #5
    cmp r3, #14
    movhi r3, #14
    add r0, r5, #M_TITLE
    bl menu_copy_loop
    add r0, r5, #M_VALUE
    bl pl_value_text
    pop {r4, r5, r6, r7, pc}

; r0 = destination, r4 = public state: LEVEL behind a turn of the dial, an error, the time and the rest, or the length when stopped.
pl_value_text:
    push {r6, r7, lr}
    mov r6, r0
    bl pl_level_shown
    beq pl_value_state
    mov r0, r6
    ldr r1, =pl_str_level
    bl nr_text_copy
    ldr r1, [r4, #PL_LEVEL]
    bl menu_dec
    pop {r6, r7, pc}
pl_value_state:
    ldr r7, [r4, #PL_PHASE]
    ldr r1, [r4, #PL_ERROR]
    cmp r7, #3
    ldreq r1, =pl_str_opening
    beq pl_value_copy
    cmp r1, #0
    beq pl_value_time
    ldr r0, =pl_errors
    sub r1, r1, #1
    ldr r1, [r0, r1, lsl #2]
pl_value_copy:
    mov r0, r6
    bl nr_text_copy
    pop {r6, r7, pc}
pl_value_time:
    mov r0, r6
    cmp r7, #0
    ldreq r1, =pl_str_stop
    bleq nr_text_copy
    cmp r7, #0
    ldrne r1, [r4, #PL_POSITION]
    ldreq r1, [r4, #PL_TOTAL]
    bl pl_time
    cmp r7, #0
    beq pl_value_end
    mov r1, #32
    strb r1, [r0], #1
    mov r1, #45
    strb r1, [r0], #1
    ldr r1, [r4, #PL_TOTAL]
    ldr r2, [r4, #PL_POSITION]
    sub r1, r1, r2
    bl pl_time
pl_value_end:
    mov r1, #0
    strb r1, [r0]
    pop {r6, r7, pc}
.pool

; r0 = destination, r1 = frames -> "m:ss" there, r0 behind it (no zero). Clobbers r1 to r3 and r12.
pl_time:
    push {r6, r7, lr}
    mov r6, r0
    mov r0, r1
    ldr r1, =48000
    bl glide_divide
    mov r7, r0
    mov r1, #60
    bl glide_divide
    mov r1, #60
    mul r2, r0, r1
    sub r7, r7, r2
    mov r1, r0
    mov r0, r6
    bl menu_dec
    mov r1, #58
    strb r1, [r0], #1
    mov r1, r7
    bl nr_pair
    pop {r6, r7, pc}

; r4 = public state -> NE while the value line shows the level. Clobbers r0 and r1.
pl_level_shown:
    ldr r0, [r4, #PL_TURNED]
    cmp r0, #0
    bxeq lr
    ldr r1, =OS_TICKS
    ldr r1, [r1]
    sub r1, r1, r0
    ldr r0, =PL_LEVEL_MS
    cmp r1, r0
    movhs r0, #0
    strhs r0, [r4, #PL_TURNED]
    cmp r0, #0
    bx lr
.pool

; the dial on the page, from menu_slot_value (r5 = its steps, r6 = MENU_STATE)
pl_value:
    bl pl_viewing
    beq menu_value_splash_page
    bl pl_init
    ldr r1, [r0, #PL_LEVEL]
    adds r1, r1, r5
    movmi r1, #0
    cmp r1, #100
    movgt r1, #100
    str r1, [r0, #PL_LEVEL]
    ldr r1, =OS_TICKS
    ldr r1, [r1]
    sub r1, r1, #1                   ; never 0 and never ahead of the clock
    orr r1, r1, #1
    str r1, [r0, #PL_TURNED]
    b menu_value_done

; ENTER on the page, from menu_slot_keys (r6 = the key)
pl_keys:
    cmp r6, #0x09
    bne menu_keys_done
    ldr r5, =MENU_STATE
    mov r0, #0
    str r0, [r5, #M_STATUS]
    ldrb r0, [r5, #M_SPLASH_OPEN]
    cmp r0, #0
    bne pl_keys_open
    mov r0, #1
    strb r0, [r5, #M_SPLASH_OPEN]
    bl pl_active                     ; something plays: its view, else the files
    strb r0, [r5, #M_IS_STEP]
    b menu_keys_done
pl_keys_open:
    ldrb r0, [r5, #M_IS_STEP]
    cmp r0, #0
    bne pl_keys_view
    bl nr_card_action
    bne menu_keys_done
    mov r0, #2
    bl menu_brw_mode
    ldr r0, [r5, #M_SPLASH_SEL]
    bl splash_pick
    cmp r0, #0
    beq menu_keys_done
    bl pl_init
    .word 0xE10F6000                 ; mrs r6, cpsr
    orr r1, r6, #0xC0
    .word 0xE121F001                 ; msr cpsr_c, r1
    add r0, r0, #PL_PATH
    ldr r1, =LIST_PATH
    mov r2, #PL_PATH_BYTES
pl_keys_path:
    subs r2, r2, #1
    ldrb r3, [r1, r2]
    strb r3, [r0, r2]
    bne pl_keys_path
    .word 0xE121F006                 ; msr cpsr_c, r6
    mov r0, #1
    strb r0, [r5, #M_IS_STEP]
    b pl_keys_post
pl_keys_view:
    bl pl_active
    moveq r0, #1
    movne r0, #2
pl_keys_post:
    mov r6, r0
    bl pl_init
    mov r1, #0
    str r1, [r0, #PL_TURNED]
    str r6, [r0, #PL_REQUEST]
    b menu_keys_done
.pool

; Every UI frame: the view of the player follows the second, the state and the end of the LEVEL display.
player_frame:
    push {r4, r5, lr}
    bl pl_viewing
    beq player_frame_done
    ldr r5, =SCREEN_MANAGER
    ldr r5, [r5]
    cmp r5, #0
    cmnne r5, #1
    beq player_frame_done
    ldr r0, [r5, #0x2C]
    cmp r0, #MENU_SCREEN
    ldreq r0, [r5, #0x24]
    cmpeq r0, #0
    bne player_frame_done
    bl pl_init
    mov r4, r0
    ldr r0, [r4, #PL_POSITION]
    ldr r1, =48000
    bl glide_divide
    ldr r1, [r4, #PL_PHASE]
    orr r0, r0, r1, lsl #28
    ldr r1, [r4, #PL_ERROR]
    orr r0, r0, r1, lsl #24
    push {r0}
    bl pl_level_shown
    pop {r0}
    orrne r0, r0, #0x800000
    ldr r1, [r4, #PL_DRAWN]
    cmp r0, r1
    beq player_frame_done
    str r0, [r4, #PL_DRAWN]
    ldr r0, [r5, #0x20]
    cmp r0, #0
    blne menu_show
player_frame_done:
    pop {r4, r5, pc}
.pool

pl_errors:
    .word pl_str_card, pl_str_no_card, pl_str_not_wav, pl_str_rate, pl_str_bits, pl_str_channels, pl_str_empty, pl_str_memory, pl_str_dsp
pl_str_page: .asciz "PLAY WAV"
pl_str_level: .asciz "LEVEL "
pl_str_opening: .asciz "Opening..."
pl_str_stop: .asciz "Stop "
pl_str_card: .asciz "Card error"
pl_str_no_card: .asciz "No card"
pl_str_not_wav: .asciz "Not a WAV"
pl_str_rate: .asciz "48 kHz only"
pl_str_bits: .asciz "16 bit only"
pl_str_channels: .asciz "Mono/stereo"
pl_str_empty: .asciz "Empty file"
pl_str_memory: .asciz "No memory"
pl_str_dsp: .asciz "No DSP player"
pl_str_folder: .asciz "SD:Recordings"
pl_str_prefix: .asciz "SD:Recordings/"
.align 4
player_code_end:
