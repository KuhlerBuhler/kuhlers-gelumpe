; Build Mode, the tools at the end of the ring: SAVE PRESET, LOAD PRESET and PLUGINS (docs/hintergrund/build-mode.md). A preset
; is a pattern file as EXPORT PATTERN writes it, with the step's options in the unused part of its header. UI task; the card is
; read and written while the sequencer stands (bld_halted), through a buffer at the lower end of the lease.
.equ PS_COUNT, 0                ; BLD_PRESET: the names in the list
.equ PS_PICK, 4                 ; the one shown
.equ PS_SURE, 12                ; 1: REPLACE PRESET was answered with yes
.equ PS_SUM, 16                 ; bld_live_sum of a pattern that loading a preset may replace without asking
.equ PS_BR, 20
.equ PS_NAME, 24                ; 16 bytes: the name saved or loaded last
.equ PS_APPS, 0x28              ; PLUGINS: how many there are and the one shown, side by side as PS_COUNT and PS_PICK
.equ PS_APP, 0x2C
.equ PS_PATH, 0x40
.equ PS_FIL, 0x80               ; up to 0x300 bytes; reading the folder and an open file never overlap in time
.equ PS_DIR, 0x80
.equ PS_INFO, 0xC0              ; FILINFO: attribute +8, short name +9, long name pointer +0x18 and its size +0x1C
.equ PS_LFN, 0x100
.equ PS_ITEM, 36                ; BLD_PRESETS: the name without its ending, the short name at PS_SHORT
.equ PS_SHORT, 22
.equ PS_MAX, 48
.equ PS_HEAD, 0x100
.equ PS_FILE, 0x4100
.equ PS_MARK, 0x31444C42        ; "BLD1" at 0x24 of the header, SEL, SET and FADE at 0x28, LOOP at 0x2C
.equ PS_PART, 0x330
.equ PS_PARTS, 0x800
.equ PS_STEPS, 0x30             ; in a part: 64 steps of 12 bytes, the first byte is 1 when it plays
.equ PS_CHAIN, 0x3B00           ; in a pattern: the pattern it goes on to
.equ PS_FR_NOT_READY, 3
.equ PS_FR_NOT_ENABLED, 12
.equ BLD_CURRENT_OBJECT, 0xC00431F0
.equ BCS_BUILD, 250             ; COPY PART's source: the workspace, behind the numbers of the 250 patterns
.equ BCS_OPEN_AT, 0xC006712C    ; the places the hooks replace (SITES in script_hooks.py)
.equ BCS_SHOW_AT, 0xC00661C4
.equ BCS_TURN_AT, 0xC0066324
.equ BCS_STORE_AT, 0xC006633C   ; the dial's store of the new source, r1
.equ BCS_LIVE_PART_AT, 0xC00667E4
.equ BCS_LIVE_MOTION_AT, 0xC0058FEC
.equ BCS_STEREO_AT, 0xC0066830
.equ BCS_PART_AT, 0xC006687C
.equ BCS_MOTION_AT, 0xC0059074
.equ BCS_BANK_PATTERN, 0xC004A350   ; (r0 the bank, r1 a number) -> r0 the pattern
.equ BLD_SET_LINE, 0xC0085828   ; (r0 a line, r1 its text)
.equ BLD_CURRENT_PATTERN, 0xC00818D8 ; (r0 that object) -> r0 the number of the live pattern
.align 4

; At the way in. Clobbers r0 to r3 and r12.
bld_preset_reset:
    push {lr}
    ldr r1, =BLD_PRESET
    mov r0, #0
    str r0, [r1, #PS_COUNT]
    str r0, [r1, #PS_PICK]
    str r0, [r1, #PS_APPS]
    str r0, [r1, #PS_APP]
    str r0, [r1, #PS_SURE]
    str r0, [r1, #PS_NAME]
    str r0, [r1, #PS_NAME+4]
    str r0, [r1, #PS_NAME+8]
    str r0, [r1, #PS_NAME+12]
    bl bld_live_sum
    ldr r1, =BLD_PRESET
    str r0, [r1, #PS_SUM]
    pop {pc}

; -> r0 a sum over the live pattern without the bytes the firmware and Build Mode write themselves (bld_store_live). Clobbers
; r1 to r3.
bld_live_sum:
    ldr r1, =SC_PATPTR
    ldr r1, [r1]
    add r1, r1, #4
    ldr r2, =BLD_PATTERN_BYTES-4
    mov r0, #0
blv_word:
    ldr r3, [r1, r2]
    cmp r2, #0x3C
    andeq r3, r3, #0xFF00
    cmp r2, #0x1C
    bhi blv_add
    cmp r2, #0x10
    movhs r3, #0
blv_add:
    add r0, r3, r0, ror #27
    subs r2, r2, #4
    bpl blv_word
    bx lr
.pool

; r0 = where an empty pattern goes: the firmware's own has a beat on part 9. Clobbers r0 to r3 and r12.
bld_blank_pattern:
    push {r4, lr}
    mov r4, r0
    ldr r1, =BLD_TEMPLATE
    bl bld_copy_pattern
    add r0, r4, #PS_PARTS
    mov r2, #16
bbp_part:
    bl bld_blank_steps
    subs r2, r2, #1
    bne bbp_part
    pop {r4, pc}

; r0 a part -> r0 the next one, its steps are off. Clobbers r1, r3.
bld_blank_steps:
    add r0, r0, #PS_STEPS
    mov r3, #64
    mov r1, #0
bbs_step:
    strb r1, [r0]
    strb r1, [r0, #4]           ; its note
    add r0, r0, #12
    subs r3, r3, #1
    bne bbs_step
    bx lr

; ---- the keys. r5 the open question.
; MENU without a question on one of the tools.
bld_tool_menu:
    push {r4-r6, lr}
    ldr r4, =BLD_PRESET
    ldrb r0, [r10, #BLD_PAGE]
    cmp r0, #PG_APPS
    beq btm_app
    cmp r0, #PG_PRESAVE
    beq btm_save
    b btm_load
btm_out:
    pop {r4-r6, pc}
btm_app:
    ldr r0, [r4, #PS_APPS]
    cmp r0, #0
    beq btm_out
    ldr r1, [r4, #PS_APP]
    bl app_nth
    mov r0, r1
    bl script_app_open          ; the main screen is there already
    b btm_out
btm_save:
    mov r1, #0
btm_name:
    add r2, r4, r1
    ldr r0, [r2, #PS_NAME]
    add r2, r10, r1
    str r0, [r2, #BLD_NAME]
    add r1, r1, #4
    cmp r1, #16
    blo btm_name
    ldrb r0, [r10, #BLD_NAME]
    cmp r0, #0
    ldreq r0, =0x53455250       ; "PRESET"
    streq r0, [r10, #BLD_NAME]
    ldreq r0, =0x00005445
    streq r0, [r10, #BLD_NAME+4]
    mov r0, #0
    strb r0, [r10, #BLD_CURSOR]
    str r0, [r4, #PS_SURE]
    mov r0, #PR_PRESET
btm_ask:
    bl bld_ask
    pop {r4-r6, pc}
btm_load:
    ldr r0, [r4, #PS_COUNT]
    cmp r0, #0
    beq btm_out
    bl bld_live_sum
    ldr r1, [r4, #PS_SUM]
    cmp r0, r1
    movne r0, #PR_PRELOAD
    bne btm_ask
    mov r0, #ST_PRELOAD
btm_go:
    mov r1, #1
    strb r1, [r10, #BLD_BUSY]
    bl bld_go
    pop {r4-r6, pc}

; WRITE on the name, WRITE or MENU on REPLACE PRESET and LOAD PRESET.
bld_preset_yes:
    push {r4-r6, lr}
    ldr r4, =BLD_PRESET
    cmp r5, #PR_PRELOAD
    moveq r0, #ST_PRELOAD
    beq bpy_go
    ldrb r0, [r10, #BLD_NAME]
    cmp r0, #0
    cmpne r0, #32
    popeq {r4-r6, pc}
    cmp r5, #PR_REPLACE
    moveq r0, #1
    movne r0, #0
    str r0, [r4, #PS_SURE]
    bl bld_trim_name
    mov r0, #ST_PRESAVE
bpy_go:
    mov r1, #0
    strb r1, [r10, #BLD_PROMPT]
    b btm_go

; EXIT on one of the three.
bld_preset_no:
    cmp r5, #PR_REPLACE
    moveq r0, #PR_PRESET
    movne r0, #0
    strb r0, [r10, #BLD_PROMPT]
    bx lr

; r0 = the clicks of the dial, r1 the page.
bld_tool_wheel:
    ldr r3, =BLD_PRESET
    cmp r1, #PG_APPS
    addeq r3, r3, #PS_APPS-PS_COUNT
    cmp r1, #PG_PRESAVE
    bxeq lr
    ldr r2, [r3, #PS_PICK]
    add r0, r0, r2
    ldr r2, [r3, #PS_COUNT]
    subs r2, r2, #1
    movmi r2, #0
    cmp r0, r2
    movgt r0, r2
    cmp r0, #0
    movlt r0, #0
    str r0, [r3, #PS_PICK]
    bx lr

; ---- COPY PART of the firmware (SHIFT + pad 13). "Select Pattern" keeps the source in a byte of its screen: the workspace is the
; number BCS_BUILD there, one place before the pattern Build Mode was opened from, so every pattern stays within reach of the dial.
; In front of the constructor's store of the chosen number (r0), r4 the screen.
bcs_open:
    mov r1, r0
    bl bld_state
    cmp r0, #0
    moveq r0, r1
    movne r0, #BCS_BUILD
    strb r0, [r4, #0x40]
    ldr r12, =BCS_OPEN_AT+4
    bx r12

; In front of the function that shows the source, r0 the screen.
bcs_show:
    ldrb r1, [r0, #0x40]
    cmp r1, #BCS_BUILD
    beq bcs_build
bcs_firmware:
    push {r0, r1, r2, r3, r4, lr}   ; the replaced instruction
    ldr r12, =BCS_SHOW_AT+4
    bx r12
bcs_build:
    push {r4, lr}
    mov r4, r0
    bl bld_state
    cmp r0, #0
    beq bcs_over
    ldr r0, [r4, #0x20]
    ldr r1, =str_build_title
    ldr r12, =BLD_SET_LINE
    blx r12
    pop {r4, pc}
bcs_over:                       ; Build Mode was left meanwhile: the number is no pattern any more
    bl bcs_chosen
    strb r0, [r4, #0x40]
    mov r0, r4
    pop {r4, lr}
    b bcs_firmware

; In front of the dial's sum: r5 the clicks, r1 what one counts, r3 the source, r4 the screen.
bcs_turn:
    mul r2, r5, r1
    bl bld_state
    cmp r0, #0
    bne bcs_places
    add r1, r2, r3
    ldr r12, =BCS_TURN_AT+4
    bx r12
bcs_places:
    push {r2, r3}
    bl bcs_chosen
    mov r12, r0
    pop {r2, r3}
    cmp r3, #BCS_BUILD
    moveq r3, r12
    beq bcs_sum
    cmp r3, r12
    addge r3, r3, #1
bcs_sum:
    adds r1, r2, r3
    addmi r1, r1, #251
    cmp r1, #250
    subgt r1, r1, #251
    cmp r1, r12
    subgt r1, r1, #1
    moveq r1, #BCS_BUILD
    ldr r12, =BCS_STORE_AT
    bx r12

; -> r0 the chosen number.
bcs_chosen:
    push {lr}
    ldr r12, =BLD_CURRENT_OBJECT
    blx r12
    ldr r12, =BLD_CURRENT_PATTERN
    blx r12
    pop {pc}

; Copy Part and its motion half take the source from RAM when it is the chosen number: while Build Mode is open that number is
; BCS_BUILD for them, and the pattern Build Mode was opened from comes from BLD_HEAD, with what was not saved in it.
bcs_live_part:
    bl bcs_live
    ldr r12, =BCS_LIVE_PART_AT+4
    bx r12
bcs_live_motion:
    bl bcs_live
    ldr r12, =BCS_LIVE_MOTION_AT+4
    bx r12
bcs_live:
    push {r4, lr}
    mov r4, r0
    bl bld_state
    cmp r0, #0
    movne r0, #BCS_BUILD
    popne {r4, pc}
    mov r0, r4
    ldr r12, =BLD_CURRENT_PATTERN
    blx r12
    pop {r4, pc}

bcs_stereo:
    bl bcs_pattern
    ldr r12, =BCS_STEREO_AT+4
    bx r12
bcs_part:
    bl bcs_pattern
    ldr r12, =BCS_PART_AT+4
    bx r12
bcs_motion:
    bl bcs_pattern
    ldr r12, =BCS_MOTION_AT+4
    bx r12
; r0 the bank, r1 a number -> r0 the pattern.
bcs_pattern:
    push {r0, r1, r4, lr}
    bl bld_state
    cmp r0, #0
    beq bcs_bank
    bl bcs_chosen
    ldr r1, [sp, #4]
    cmp r0, r1
    bne bcs_bank
    pop {r0, r1, r4, lr}
    ldr r0, =BLD_HEAD
    bx lr
bcs_bank:
    pop {r0, r1}
    ldr r12, =BCS_BANK_PATTERN
    blx r12
    pop {r4, pc}

; r0 the object of a Copy Part from elsewhere (korg.part.copy): the chosen number means the workspace there. Keeps r4 to r11.
bld_copy_source:
    push {r4, lr}
    mov r4, r0
    bl bld_state
    cmp r0, #0
    popeq {r4, pc}
    bl bcs_chosen
    ldrb r1, [r4, #0x40]
    cmp r0, r1
    moveq r0, #BCS_BUILD
    strbeq r0, [r4, #0x40]
    pop {r4, pc}
.pool

; ---- the folder
; The first PS_MAX presets of the folder. Keeps r4 to r11.
bld_preset_list:
    push {r4-r7, lr}
    ldr r4, =BLD_PRESET
    ldr r5, =BLD_PRESETS
    mov r7, #0
    add r0, r4, #PS_DIR
    ldr r1, =bpl_folder
    ldr r12, =FS_OPENDIR
    bl card_call
    cmp r0, #0
    bne bpl_out
bpl_next:
    cmp r7, #PS_MAX
    beq bpl_close
    add r0, r4, #PS_INFO
    add r1, r4, #PS_LFN
    str r1, [r0, #0x18]
    mov r2, #255
    str r2, [r0, #0x1C]
    mov r2, #0
    strb r2, [r1]
    add r0, r4, #PS_DIR
    add r1, r4, #PS_INFO
    ldr r12, =FS_READDIR
    bl card_call
    cmp r0, #0
    bne bpl_close
    add r1, r4, #PS_INFO
    ldrb r0, [r1, #9]
    cmp r0, #0
    beq bpl_close
    ldrb r0, [r1, #8]
    tst r0, #0x10
    bne bpl_next
    add r6, r4, #PS_LFN
    ldrb r0, [r6]
    cmp r0, #0x2E
    beq bpl_next
    mov r0, r6
    ldr r1, =bpl_ending
    bl mg_suffix
    cmp r0, #1
    bne bpl_next
    mov r1, #0
bpl_length:
    ldrb r0, [r6, r1]
    cmp r0, #0
    addne r1, r1, #1
    bne bpl_length
    sub r1, r1, #7              ; without .e2spat
    cmp r1, #PS_SHORT-1
    movhi r1, #PS_SHORT-1
    mov r0, #0
    strb r0, [r5, r1]
bpl_long:
    subs r1, r1, #1
    ldrbpl r0, [r6, r1]
    strbpl r0, [r5, r1]
    bpl bpl_long
    add r1, r4, #PS_INFO+9
    add r2, r5, #PS_SHORT
bpl_short:
    ldrb r0, [r1], #1
    strb r0, [r2], #1
    cmp r0, #0
    bne bpl_short
    add r5, r5, #PS_ITEM
    add r7, r7, #1
    b bpl_next
bpl_close:
    add r0, r4, #PS_DIR
    ldr r12, =FS_CLOSEDIR
    bl card_call
bpl_out:
    str r7, [r4, #PS_COUNT]
    ldr r0, [r4, #PS_PICK]
    cmp r0, r7
    movhs r0, #0
    strhs r0, [r4, #PS_PICK]
    pop {r4-r7, pc}

; -> r0 the shown entry of the list. Clobbers r1.
bld_preset_shown:
    ldr r0, =BLD_PRESET
    ldr r0, [r0, #PS_PICK]
    mov r1, #PS_ITEM
    mul r0, r1, r0
    ldr r1, =BLD_PRESETS
    add r0, r0, r1
    bx lr

; r1 a name, up to 16 bytes, r2 its ending: the path. Clobbers r0 to r3.
bld_preset_path:
    push {r4, r7, lr}
    push {r1, r2}
    ldr r7, =BLD_PRESET+PS_PATH
    ldr r1, =bpl_folder
    bl bld_put_text
    mov r0, #0x2F
    strb r0, [r7], #1
    pop {r1, r2}
    mov r3, #16
bpp_name:
    ldrb r0, [r1], #1
    cmp r0, #0
    strbne r0, [r7], #1
    subsne r3, r3, #1
    bne bpp_name
    mov r1, r2
    bl bld_put_text
    mov r0, #0
    strb r0, [r7]
    pop {r4, r7, pc}
bpl_folder:
    .asciz "SD:KORG/blechtribe/Build"
bpl_ending:
    .asciz ".e2spat"
.align 4
.pool

; -> r6 the buffer, flag LO when the steps leave no room for it. Clobbers r0, r1.
bld_preset_room:
    push {lr}
    bl bld_lowest
    ldr r6, =BLD_LEASE
    sub r0, r0, r6
    cmp r0, #PS_FILE
    pop {pc}

; r1 the mode, 1 to read: opens PS_PATH -> r0 the FatFs result.
bld_preset_open:
    push {lr}
    mov r2, r1
    ldr r0, =BLD_PRESET+PS_FIL
    ldr r1, =BLD_PRESET+PS_PATH
    ldr r12, =FS_OPEN
    bl card_call
    pop {pc}
bld_preset_close:
    push {lr}
    ldr r0, =BLD_PRESET+PS_FIL
    ldr r12, =FS_CLOSE
    bl card_call
    pop {pc}

; ---- SAVE PRESET
bld_st_presave:
    push {r4-r9, lr}
    bl bld_halted
    cmp r0, #0                  ; 2: the DSP or the swap does not answer, which the card does not need
    popeq {r4-r9, pc}
    ldr r4, =BLD_PRESET
    bl bld_preset_room
    movlo r0, #NT_FULL
    blo bpv_refuse
    add r1, r10, #BLD_NAME
    ldr r2, =bpl_ending
    bl bld_preset_path
    ldr r0, [r4, #PS_SURE]
    cmp r0, #1
    beq bpv_write
    mov r1, #1
    bl bld_preset_open
    cmp r0, #4                  ; no such file, no such folder
    cmpne r0, #5
    beq bpv_write
    cmp r0, #0
    bne bpv_fail
    bl bld_preset_close
    bl bld_idle
    mov r0, #PR_REPLACE
    bl bld_ask
    pop {r4-r9, pc}
bpv_write:
    bl bld_preset_fill
    add r0, r4, #PS_FIL
    add r1, r4, #PS_PATH
    bl card_create
    cmp r0, #0
    bne bpv_fail
    add r0, r4, #PS_FIL
    mov r1, r6
    mov r2, #PS_FILE
    add r3, r4, #PS_BR
    ldr r12, =FS_WRITE
    bl card_call
    mov r5, r0
    bl bld_preset_close
    orrs r0, r0, r5
    bne bpv_fail
    ldr r0, [r4, #PS_BR]
    cmp r0, #PS_FILE
    bne bpv_fail
    mov r1, #0
bpv_name:
    add r2, r10, r1
    ldr r0, [r2, #BLD_NAME]
    add r2, r4, r1
    str r0, [r2, #PS_NAME]
    add r1, r1, #4
    cmp r1, #16
    blo bpv_name
    bl bld_live_sum
    str r0, [r4, #PS_SUM]
    bl bld_idle
    bl bld_forget_keys
    mov r0, #NT_PRESAVED
    bl bld_note
    pop {r4-r9, pc}
bpv_fail:
    cmp r0, #PS_FR_NOT_READY
    cmpne r0, #PS_FR_NOT_ENABLED
    moveq r0, #NT_CARD
    movne r0, #NT_SAVEFAILED
bpv_refuse:
    bl bld_note
    bl bld_idle
    mov r0, #PR_PRESET
    bl bld_ask
    pop {r4-r9, pc}

; The file into the buffer at r6. A part that plays slot W or T gets the empty pattern's part: outside this Build Mode those two
; are other samples or none. Keeps r4 to r6 and r10.
bld_preset_fill:
    push {r4-r9, lr}
    mov r1, #0
    mvn r2, #0
    mov r3, #0
bpf_head:
    cmp r3, #0x24
    strlo r1, [r6, r3]
    strhs r2, [r6, r3]
    add r3, r3, #4
    cmp r3, #PS_HEAD
    blo bpf_head
    ldr r0, =bpf_words
    mov r3, #0
bpf_word:
    ldr r1, [r0, r3]
    str r1, [r6, r3]
    add r3, r3, #4
    cmp r3, #0x28
    blo bpf_word
    ldrb r0, [r10, #BLD_SEL]
    strb r0, [r6, #0x28]
    ldrb r0, [r10, #BLD_SET]
    strb r0, [r6, #0x29]
    ldrb r0, [r10, #BLD_FADE]
    strb r0, [r6, #0x2A]
    ldr r0, [r10, #BLD_LOOP]
    str r0, [r6, #0x2C]
    add r5, r6, #PS_HEAD
    mov r0, r5
    ldr r1, =SC_PATPTR
    ldr r1, [r1]
    add r1, r1, #4
    bl bld_copy_pattern
    mov r1, #0
bpf_name:
    add r2, r10, r1
    ldrb r0, [r2, #BLD_NAME]
    add r2, r5, r1
    strb r0, [r2, #0x10]
    add r1, r1, #1
    cmp r1, #16
    blo bpf_name
    mov r4, #0
    add r7, r5, #PS_PARTS
    ldr r8, =BLD_TEMPLATE+PS_PARTS
bpf_part:
    ldrh r0, [r7, #8]
    ldrh r1, [r10, #BLD_SLOT_W]
    cmp r0, r1
    ldrhne r1, [r10, #BLD_SLOT_T]
    cmpne r0, r1
    bne bpf_next
    mov r2, #PS_PART
bpf_empty:
    subs r2, r2, #4
    ldr r0, [r8, r2]
    str r0, [r7, r2]
    bne bpf_empty
    mov r0, r7
    bl bld_blank_steps
    add r3, r5, #0x100          ; the part of each of the 24 motion lanes, 0 for none
    add r1, r4, #1
    mov r2, #24
bpf_lane:
    ldrb r0, [r3]
    cmp r0, r1
    moveq r0, #0
    strb r0, [r3], #1
    subs r2, r2, #1
    bne bpf_lane
bpf_next:
    add r7, r7, #PS_PART
    add r8, r8, #PS_PART
    add r4, r4, #1
    cmp r4, #16
    blo bpf_part
    pop {r4-r9, pc}
.align 4
bpf_words:
    .ascii "KORG"
    .word 0, 0, 0
    .ascii "e2sampler"
    .byte 0, 0, 0, 0, 0, 0, 0
    .word 1, PS_MARK
.pool

; ---- LOAD PRESET: the whole file first, then its check, then the live pattern
bld_st_preload:
    push {r4-r9, lr}
    bl bld_halted
    cmp r0, #0
    popeq {r4-r9, pc}
    ldr r4, =BLD_PRESET
    bl bld_preset_room
    movlo r0, #NT_FULL
    blo bpo_refuse
    bl bld_preset_shown
    mov r7, r0
    add r1, r0, #PS_SHORT
    ldr r2, =str_bn_none
    bl bld_preset_path
    mov r1, #1
    bl bld_preset_open
    cmp r0, #0
    bne bpo_fail
    add r0, r4, #PS_FIL
    mov r1, r6
    mov r2, #PS_FILE
    add r3, r4, #PS_BR
    ldr r12, =FS_READ
    bl card_call
    mov r5, r0
    bl bld_preset_close
    movs r0, r5
    bne bpo_fail
    ldr r0, [r4, #PS_BR]
    cmp r0, #PS_FILE
    bne bpo_bad
    ldr r1, =bpf_words
    ldr r0, [r6]
    ldr r2, [r1]
    cmp r0, r2
    ldreq r0, [r6, #0x10]
    ldreq r2, [r1, #0x10]
    cmpeq r0, r2
    ldreq r0, [r6, #PS_HEAD]
    ldreq r2, =0x54535450       ; PTST
    cmpeq r0, r2
    ldreq r0, =PS_HEAD+0x3BFC
    ldreq r0, [r6, r0]
    ldreq r2, =0x44455450       ; PTED
    cmpeq r0, r2
    bne bpo_bad
    ldr r0, [r6, #0x24]
    ldr r1, =PS_MARK
    cmp r0, r1
    bne bpo_plain
    ldrb r0, [r6, #0x28]
    sub r1, r0, #1
    cmp r1, #63
    bhi bpo_plain
    strb r0, [r10, #BLD_SEL]
    ldrb r0, [r6, #0x29]
    and r0, r0, #15
    strb r0, [r10, #BLD_SET]
    ldrb r0, [r6, #0x2A]
    strb r0, [r10, #BLD_FADE]
    ldr r0, [r6, #0x2C]
    str r0, [r10, #BLD_LOOP]
bpo_plain:
    add r5, r6, #PS_HEAD
    ldr r1, =PS_CHAIN
    mov r0, #0
    strh r0, [r5, r1]
    mov r0, r5
    bl bld_load_live
    ldr r0, =SC_PATPTR
    ldr r0, [r0]
    mov r1, #3                  ; four bars
    mov r2, #1
    ldr r12, =BLD_SET_LENGTH
    blx r12
    bl bld_loop_inside
    mov r1, #0
    mov r3, #1
bpo_name:
    cmp r3, #0                  ; behind the end of the name nothing but zeros
    ldrbne r3, [r7, r1]
    mov r0, r3
    add r2, r4, r1
    strb r0, [r2, #PS_NAME]
    add r1, r1, #1
    cmp r1, #16
    blo bpo_name
    bl bld_live_sum
    str r0, [r4, #PS_SUM]
    mov r0, #0
    bl bld_page_go
    mov r0, #NT_PRELOADED
    b bpo_refuse
bpo_fail:
    cmp r0, #PS_FR_NOT_READY
    cmpne r0, #PS_FR_NOT_ENABLED
    moveq r0, #NT_CARD
    beq bpo_refuse
bpo_bad:
    mov r0, #NT_NOPRESET
bpo_refuse:
    bl bld_note
    bl bld_idle
    bl bld_forget_keys
    pop {r4-r9, pc}
.pool

; ---- the pages. r8 = 24 bytes for a text, r9 the page.
bld_draw_tool:
    push {r11, lr}
    ldr r11, =BLD_PRESET
    cmp r9, #PG_APPS
    beq bdl_apps
    cmp r9, #PG_PRESAVE
    beq bdl_save
    b bdl_load
bdl_save:
    ldr r4, =str_build_presave
    mov r6, #16
    bl bld_draw_line
    mov r7, r8
    mov r1, #0
bdl_name:
    add r2, r11, r1
    ldrb r0, [r2, #PS_NAME]
    strb r0, [r8, r1]
    add r1, r1, #1
    cmp r1, #16
    blo bdl_name
    mov r0, #0
    strb r0, [r8, r1]
    mov r4, r8
    mov r6, #31
    b bdl_enter
bdl_load:
    ldr r4, =str_build_preload
    mov r6, #16
    bl bld_draw_line
    ldr r0, [r11, #PS_COUNT]
    cmp r0, #0
    ldreq r4, =str_build_nopresets
    moveq r6, #31
    beq bdl_last
    bl bld_preset_shown
    mov r4, r0
bdl_listed:
    mov r6, #31
    bl bld_draw_line
    mov r7, r8
    ldr r0, [r11, #PS_PICK]
    add r0, r0, #1
    bl bld_put_number
    mov r0, #0x2F
    strb r0, [r7], #1
    ldr r0, [r11, #PS_COUNT]
    bl bld_put_number
    mov r0, #0
    strb r0, [r7]
    mov r4, r8
    mov r6, #43
    b bdl_enter
bdl_apps:                       ; the apps in the order of the BLECH menu, GAMES before TOOLS
    ldr r4, =str_build_plugins
    mov r6, #16
    bl bld_draw_line
    add r11, r11, #PS_APPS-PS_COUNT
    mov r0, #0
    bl app_count
    mov r7, r0
    mov r0, #1
    bl app_count
    adds r0, r0, r7
    str r0, [r11, #PS_COUNT]
    ldreq r4, =str_build_noplugins
    moveq r6, #31
    beq bdl_last
    ldr r1, [r11, #PS_PICK]
    cmp r1, r0
    subhs r1, r0, #1
    str r1, [r11, #PS_PICK]
    bl app_nth
    ldr r0, =APP_STATE+SCRIPT_APPS_TABLE
    add r0, r0, r1, lsl #3
    add r0, r0, r1, lsl #2
    ldr r4, [r0, #SCRIPT_APP_NAME]
    b bdl_listed
bdl_enter:
    bl bld_draw_line
    ldr r4, =str_build_enter
    mov r6, #55
bdl_last:
    bl bld_draw_line
    pop {r11, pc}

.pool
