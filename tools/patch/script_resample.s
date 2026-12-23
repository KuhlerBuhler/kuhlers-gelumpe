; RESAMPLING on the blue (synth builds): SHIFT + REC opens the view (level M_LEVEL_RS of the BLECH menu), PLAY starts a take and
; goes on to the firmware, which plays the pattern; STOP or REC stops it, as does the end of the room. Then the dial picks the
; [User] number, WRITE puts the take into the sample file there and EXIT throws it away. The DSP writes the take itself
; (tools/patch/blue_resampling_dsp.py); user-samples' run time code starts, stops, writes and drops it (US_API +0x18 to +0x24).
; Without that code, or without the DSP's marker, SHIFT + REC stays the firmware's.
; With the native recording there, the ready view has the page Sampling Source: the dial goes from Resampling to RECORD, whose view is
; recording_ui_synth.s's, and back. SHIFT + REC opens the source chosen last. One runs at a time: the page is only there while no
; take runs or waits, and a running recording keeps its view.
; The input task only posts requests (RS_REQ); the frame (UI task) acts on them, as only it may switch screens.
; While a take is kept and the sequencer stands, the 16 parts of the sound engine play it: each part's oscillator (+0x34 of the
; part object, which a note takes, 0xC00858D4) is the take's, set the way the firmware's own setter 0xC0086EF8 sets it, so the
; pads let the user listen before WRITE. The pattern is not touched; WRITE, EXIT, leaving the view and PLAY give every part its
; oscillator back through that setter, which reads it from the pattern. PLAY waits for that (RS_REQ 4), then goes to the firmware.
.equ RS_STATE, PREVIEW          ; the synth's IMPORT SAMPLE preview slot (script_hooks.py:PREVIEW), FF at power-on
.equ RS_ON, 0                   ; byte: FF not yet looked, 1 the run time code and the DSP's marker are there, 2 not
.equ RS_REQ, 1                  ; byte: 1 open the view, 2 start, 3 stop, 4 PLAY on a take the pads play (posted by rs_input)
.equ RS_STEP, 2                 ; byte: 0 ready, 1 a take runs, 2 a take is kept and waits for WRITE or EXIT
.equ RS_K, 3                    ; byte: the [User] number WRITE takes
.equ RS_HELD, 4                 ; byte: key + 1 of a press swallowed, so its release is swallowed too
.equ RS_OPEN, 5                 ; byte: 0 the view is not up, 1 it is, 2 asked for and not seen yet
.equ RS_TICK, 6                 ; byte: frames since the view was drawn while a take runs
.equ RS_PV, 7                   ; byte: 1 while the 16 parts play the kept take (rs_pv_on), else 0
.equ RS_BYTES, 8                ; word: the bytes of the running take as last read
.equ RS_IPREQ, 0x0C             ; byte: 1 a pad asked for the WAV the cursor of IMPORT SAMPLE's browser is on (posted by rs_input)
.equ RS_IPST, 0x0D              ; byte: 0 nothing, 2 the 16 parts play that WAV (user-samples' us_preview), 3 it did not load, M_STATUS says why
.equ RS_LEDS, 0x0E              ; byte: 1 while the view sets REC and PLAY (rs_leds), 0 when the firmware's transport has them
.equ RS_IPSEL, 0x10             ; word: M_SPLASH_SEL of that WAV
.equ RS_BACK, 0x14              ; word: the BLECH menu's level before the view, given back when it goes (rs_back)
.equ RS_BACK_PAGE, 0x18         ; word: its page
.equ RS_LINE, 0x20              ; 32 bytes: the DSP's control line, read once to look for the marker
.equ RS_DSP_LINE, 0x01F12100    ; the DSP's control line (user_samples.py:REC_LINE), +16 the marker "BRES"
.equ RS_MAGIC, 0x53455242
.equ RS_US_NEXT, 0xC0133008     ; user-samples' S_NEXT: where a take starts (user_samples.py:STATE + S_NEXT)
.equ RS_REC_END, 0x01365A60     ; where a take stops (user_samples.py:REC_END)
.equ RS_DSP_BASE, 0x00365AE0    ; the first PCM byte in the DSP (user_samples.py:DSP_BASE)
.equ RS_HW_DSP_READ, 0xC000FAB4
.equ RS_PART, 0xC0087B60        ; (part 0 to 15) -> the sound engine's part object
.equ RS_PART_OSC, 0xC0086EF8    ; (part object): its oscillator from the pattern, and the DSP's oscillator block for it
.equ RS_PART_SHOT, 0xC0086F20   ; (part object): +0x36, whether its oscillator's sample plays once
.equ RS_OSC_WAVE, 0xC0086BD0    ; (oscillator) -> its wave id
.equ RS_OSC_MODE, 0xC00828C4    ; (part object +0x30, wave id): the DSP's oscillator block for the part
.equ RS_OSC_FIRST, 0x198        ; user_samples.py:OSC_LAST: [User] n is oscillator 0x198 + n
.equ RS_BYTES_S, 96000          ; 48 kHz, 16-bit mono
.equ RS_VOICE_MAX, 0x80000      ; the bytes a voice plays at most (user_samples.py:VOICE_MAX): a take stops there
.equ RS_US_PREVIEW, 48          ; user-samples' us_preview in its vector
.equ RS_LM, 0xC0345A1C         ; -> the LED manager (docs/messungen/2026-10-14-led-zustand-ram.md): 8 bytes a LED from +0x4C, byte 1 the mode
.equ RS_LED_SEND, 0xC00875F4    ; (manager, LED, 0): sends an LED whose entry changed
.equ RS_LED_STATE, 0xC0079064   ; the synth's (manager, transport state 0 to 9): REC, PLAY and STOP as the transport has them (5: PLAY on, REC blinks)
.equ RS_PLAY_MODE, 0x95         ; manager + 0x4C + 8 * 0x09 + 1: PLAY's mode (1 on, 2 blinks); 0xF5 its second LED 0x15
.equ RS_REC_MODE, 0xDD          ; manager + 0x4C + 8 * 0x12 + 1: REC's mode
.equ RS_KEY_REC, 0
.equ RS_KEY_STOP, 1
.equ RS_KEY_PLAY, 2

; r0 = the panel's packet -> r0 = 1 when it is swallowed. Keys of class 0: REC, STOP, PLAY.
rs_input:
    push {r4, r5, r6, lr}
    mov r4, r0
    ldrb r1, [r4, #12]
    cmp r1, #4
    beq rs_in_pad
    cmp r1, #0
    bne rs_in_pass
    ldrb r5, [r4, #13]
    cmp r5, #RS_KEY_PLAY
    bhi rs_in_pass
    ldr r6, =RS_STATE
    ldrb r0, [r4, #14]
    cmp r0, #0
    bne rs_in_press
    ldrb r0, [r6, #RS_HELD]
    sub r0, r0, #1
    cmp r0, r5
    bne rs_in_pass
    mov r0, #0
    strb r0, [r6, #RS_HELD]
    b rs_in_drop
rs_in_press:
    ldrb r0, [r6, #RS_ON]
    cmp r0, #1
    bne rs_in_pass
    cmp r5, #RS_KEY_PLAY        ; the parts play the kept take: PLAY waits until the frame gave them their own back
    bne rs_in_step
    ldrb r0, [r6, #RS_PV]
    cmp r0, #1
    moveq r0, #4
    strbeq r0, [r6, #RS_REQ]
    beq rs_in_take
rs_in_step:
    ldrb r0, [r6, #RS_STEP]
    cmp r0, #1
    bne rs_in_idle
    cmp r5, #RS_KEY_PLAY        ; a take runs: STOP stops it and the pattern, REC stops it only
    beq rs_in_pass
    mov r0, #3
    strb r0, [r6, #RS_REQ]
    cmp r5, #RS_KEY_STOP
    beq rs_in_pass
    b rs_in_take
rs_in_idle:
    cmp r0, #0
    bne rs_in_shift
    ldrb r0, [r6, #RS_OPEN]
    cmp r0, #1
    bne rs_in_shift
    cmp r5, #RS_KEY_PLAY        ; the view is up: PLAY starts the take and the pattern
    moveq r0, #2
    strbeq r0, [r6, #RS_REQ]
    beq rs_in_pass
rs_in_shift:
    cmp r5, #RS_KEY_REC
    bne rs_in_pass
    ldr r0, =MENU_STATE
    ldrb r0, [r0, #KP_SHIFT]
    cmp r0, #1
    bne rs_in_pass
    mov r0, #1
    strb r0, [r6, #RS_REQ]
rs_in_take:
    add r0, r5, #1
    strb r0, [r6, #RS_HELD]
rs_in_drop:
    mov r0, #1
    pop {r4, r5, r6, pc}
rs_in_pass:
    mov r0, #0
    pop {r4, r5, r6, pc}
rs_in_pad:                      ; IMPORT SAMPLE's browser on a WAV: a press asks the frame to load it, then the pads play it
    ldr r6, =RS_STATE
    ldrb r0, [r6, #RS_ON]
    cmp r0, #0xFF
    beq rs_in_pass
    ldrb r0, [r6, #RS_IPST]
    cmp r0, #2
    beq rs_in_pass
    bl rs_ip_where
    cmp r0, #0
    beq rs_in_pass
    ldrb r0, [r6, #RS_IPST]
    cmp r0, #0
    bne rs_in_drop
    ldrb r0, [r4, #0x10]
    cmp r0, #0
    movne r0, #1
    strbne r0, [r6, #RS_IPREQ]
    b rs_in_drop
.pool
rs_input_end:

; -> r0 = 1 when IMPORT SAMPLE's browser is up on the BLECH menu's screen, its cursor on a .wav file, and the sequencer stands.
; Reads only, the input task calls it too. Clobbers r1 to r3.
rs_ip_where:
    ldr r0, =SCREEN_MANAGER
    ldr r0, [r0]
    cmp r0, #0
    cmnne r0, #1
    beq rs_ip_no
    ldr r1, [r0, #0x2C]
    cmp r1, #MENU_SCREEN
    bne rs_ip_no
    ldr r2, =MENU_STATE
    ldr r1, [r2, #M_LEVEL]
    cmp r1, #M_LEVEL_DU
    bne rs_ip_no
    ldrb r1, [r2, #M_BRW_ON]
    ldrb r3, [r2, #M_BRW_WAV]
    and r1, r1, r3
    ldrb r3, [r2, #M_SPLASH_OPEN]
    and r1, r1, r3
    cmp r1, #1
    bne rs_ip_no
    ldrb r1, [r2, #M_IS_STEP]
    cmp r1, #0
    bne rs_ip_no
    ldr r1, [r2, #M_BRW_SEL]
    ldr r3, [r2, #M_BRW_TOP]
    sub r1, r1, r3
    cmp r1, #3
    bhs rs_ip_no
    add r3, r2, #M_BRW_ROWS
    ldrb r1, [r3, r1, lsl #4]
    and r1, r1, #BRW_GLYPH
    cmp r1, #BRW_FILE
    bne rs_ip_no
    ldr r1, =HW_TRANSPORT
    ldr r1, [r1]
    cmp r1, #0
    moveq r0, #1
    bxeq lr
rs_ip_no:
    mov r0, #0
    bx lr

; the frame: the WAV the pads asked for is loaded and the parts play it; it goes when the cursor leaves it or the browser goes
rs_ip_frame:
    push {r4, r5, r6, lr}
    ldr r4, =RS_STATE
    ldr r6, =MENU_STATE
    bl rs_ip_where
    mov r5, r0
    ldrb r0, [r4, #RS_IPST]
    cmp r0, #0
    beq rs_ip_req
    cmp r5, #0
    beq rs_ip_go
    ldr r0, [r6, #M_SPLASH_SEL]
    ldr r1, [r4, #RS_IPSEL]
    cmp r0, r1
    beq rs_ip_req
rs_ip_go:
    bl rs_ip_drop
rs_ip_req:
    mov r0, #0                  ; the request, taken with the interrupts off (the input task posts it)
    .word 0xE10F2000            ; mrs r2, cpsr
    orr r1, r2, #0xC0
    .word 0xE121F001            ; msr cpsr_c, r1
    ldrb r3, [r4, #RS_IPREQ]
    strb r0, [r4, #RS_IPREQ]
    .word 0xE121F002            ; msr cpsr_c, r2
    cmp r3, #0
    cmpne r5, #0
    beq rs_ip_out
    ldrb r0, [r4, #RS_IPST]
    cmp r0, #0
    bne rs_ip_out
    ldr r0, [r6, #M_SPLASH_SEL]
    str r0, [r4, #RS_IPSEL]
    mov r0, #3
    strb r0, [r4, #RS_IPST]
    bl menu_us_api
    movs r5, r0
    beq rs_ip_out
    ldr r0, [r4, #RS_IPSEL]
    bl splash_pick              ; r3 = 0 for a file, its path at menu_wav_dir + WAV_FILE
    cmp r3, #0
    bne rs_ip_out
    ldr r0, [r5, #20]
    add r0, r0, #WAV_FILE
    add r12, r5, #RS_US_PREVIEW
    blx r12
    cmp r0, #0
    bne rs_ip_said
    mov r0, #2
    strb r0, [r4, #RS_IPST]
    bl rs_pv_on
    b rs_ip_out
rs_ip_said:                     ; what stopped it stands under the rows, as an import's result
    add r0, r0, #0x60
    str r0, [r6, #M_STATUS]
    ldr r0, =SCREEN_MANAGER
    ldr r0, [r0]
    bl rs_draw
rs_ip_out:
    pop {r4, r5, r6, pc}

; the WAV of the browser goes: the parts get their own oscillators back, user-samples throws its values away, a text of it
; goes from the page. The frame, RESAMPLING's view and ENTER of IMPORT SAMPLE call it. Keeps r4 to r11.
rs_ip_drop:
    push {r4, r5, lr}
    ldr r4, =RS_STATE
    ldrb r5, [r4, #RS_ON]
    cmp r5, #0xFF
    popeq {r4, r5, pc}
    ldrb r5, [r4, #RS_IPST]
    mov r0, #0
    strb r0, [r4, #RS_IPST]
    cmp r5, #3
    ldreq r1, =MENU_STATE
    streq r0, [r1, #M_STATUS]
    cmp r5, #2
    popne {r4, r5, pc}
    bl rs_pv_off
    bl menu_us_api
    movs r12, r0
    movne r0, #0
    addne r12, r12, #0x24
    blxne r12
    pop {r4, r5, pc}
.pool

; -> r0 = 1 when SHIFT + REC is RESAMPLING's: it is there and has a take, or RECORD is not the chosen source. The input task calls it.
rs_has_rec:
    ldr r1, =RS_STATE
    ldrb r0, [r1, #RS_ON]
    cmp r0, #1
    movne r0, #0
    bxne lr
    ldrb r0, [r1, #RS_STEP]
    cmp r0, #0
    movne r0, #1
    bxne lr
    ldr r1, =NATIVE_RECORDING
    ldr r0, [r1, #NR_SELECTED]
    cmp r0, #0
    moveq r0, #1
    movne r0, #0
    bx lr

; -> r0 = the screen object when the BLECH menu shows RESAMPLING, else 0
rs_view:
    ldr r0, =SCREEN_MANAGER
    ldr r0, [r0]
    cmp r0, #0
    cmnne r0, #1
    moveq r0, #0
    bxeq lr
    ldr r1, [r0, #0x2C]
    cmp r1, #MENU_SCREEN
    movne r0, #0
    bxne lr
    ldr r1, =MENU_STATE
    ldr r1, [r1, #M_LEVEL]
    cmp r1, #M_LEVEL_RS
    movne r0, #0
    bx lr

; r0 = a screen object or 0: the BLECH menu draws its page again
rs_draw:
    cmp r0, #0
    bxeq lr
    ldr r0, [r0, #0x20]
    cmp r0, #0
    bxeq lr
    b menu_show

; From TRANSFER's box (script_transfer.s, UI task): a running take is stopped at the next frame, as with STOP. Clobbers r1 and r2.
rs_halt:
    ldr r1, =RS_STATE
    ldrb r2, [r1, #RS_ON]
    cmp r2, #1
    ldrbeq r2, [r1, #RS_STEP]
    cmpeq r2, #1
    moveq r2, #3
    strbeq r2, [r1, #RS_REQ]
    bx lr

; the frame (UI task): the requests of rs_input, the end of the room, the view kept up to date
rs_frame:
    push {r4, r5, r6, lr}
    ldr r4, =RS_STATE
    ldrb r0, [r4, #RS_ON]
    cmp r0, #0xFF
    bleq rs_check
    bl rs_ip_frame
    ldrb r0, [r4, #RS_ON]
    cmp r0, #1
    bne rs_fr_out
    mov r0, #0                  ; the request, taken with the interrupts off (the input task posts it)
    .word 0xE10F6000            ; mrs r6, cpsr
    orr r1, r6, #0xC0
    .word 0xE121F001            ; msr cpsr_c, r1
    ldrb r5, [r4, #RS_REQ]
    strb r0, [r4, #RS_REQ]
    .word 0xE121F006            ; msr cpsr_c, r6
    ldrb r6, [r4, #RS_STEP]
    cmp r5, #1
    bne rs_fr_start
    cmp r6, #0
    bleq rs_open
    b rs_fr_run
rs_fr_start:
    cmp r5, #2
    bne rs_fr_stop
    cmp r6, #0
    bleq rs_start
    b rs_fr_run
rs_fr_stop:
    cmp r5, #3
    bne rs_fr_play
    cmp r6, #1
    bleq rs_stop
    b rs_fr_run
rs_fr_play:
    cmp r5, #4                  ; PLAY held back: the parts get their own oscillators, then the firmware gets PLAY (marked)
    bne rs_fr_run
    bl rs_pv_off
    mov r0, #RS_KEY_PLAY
    bl script_press_key_glue
rs_fr_run:
    ldrb r6, [r4, #RS_STEP]
    cmp r6, #1
    bne rs_fr_view
    bl rs_api                   ; a take runs: how far, and whether it reached the end
    cmp r0, #0
    beq rs_fr_out
    add r12, r0, #0x20
    blx r12
    str r0, [r4, #RS_BYTES]
    cmp r1, #0
    blne rs_stop
    ldrb r0, [r4, #RS_TICK]
    add r0, r0, #1
    cmp r0, #12
    movhs r0, #0
    strb r0, [r4, #RS_TICK]
    bne rs_fr_out
    bl rs_view
    bl rs_draw
    b rs_fr_out
rs_fr_view:
    bl rs_view                  ; the view went (another screen): a kept take is thrown away
    ldrb r1, [r4, #RS_OPEN]
    cmp r0, #0
    beq rs_fr_gone
    cmp r1, #2
    moveq r1, #1
    strbeq r1, [r4, #RS_OPEN]
    bl rs_pv_sync
    b rs_fr_out
rs_fr_gone:
    cmp r1, #1
    bne rs_fr_out
    bl rs_leave
rs_fr_out:
    ldrb r0, [r4, #RS_ON]
    cmp r0, #1
    bleq rs_leds
    pop {r4, r5, r6, pc}

; RS_ON: 1 when user-samples' run time code is there and the DSP has its marker, else 2
rs_check:
    push {r4, lr}
    ldr r4, =RS_STATE
    mov r0, #0
    str r0, [r4]
    str r0, [r4, #4]
    str r0, [r4, #RS_BYTES]
    str r0, [r4, #RS_IPREQ]
    str r0, [r4, #RS_IPSEL]
    mov r0, #2
    strb r0, [r4, #RS_ON]
    bl menu_us_api
    cmp r0, #0
    popeq {r4, pc}
    ldr r0, =RS_DSP_LINE
    add r1, r4, #RS_LINE
    mov r2, #16
    mov r3, #2
    ldr r12, =RS_HW_DSP_READ
    blx r12
    ldr r0, [r4, #RS_LINE + 16]
    ldr r1, =RS_MAGIC
    cmp r0, r1
    moveq r0, #1
    strbeq r0, [r4, #RS_ON]
    pop {r4, pc}

; -> r0 = user-samples' vector, or 0
rs_api:
    push {lr}
    bl menu_us_api
    pop {pc}

; the view: level M_LEVEL_RS on the BLECH menu's screen
rs_open:
    push {r4, lr}
    bl rs_ip_drop               ; a WAV of IMPORT SAMPLE the pads play goes first: a take starts where it lies
    ldr r4, =RS_STATE
    mov r0, #2
    strb r0, [r4, #RS_OPEN]
    ldr r1, =MENU_STATE
    ldr r0, [r1, #M_LEVEL]      ; what MENU shows after the view: the level and page the BLECH menu had (rs_back)
    cmp r0, #M_LEVEL_RS
    cmpne r0, #M_LEVEL_RECORD
    strne r0, [r4, #RS_BACK]
    ldrne r0, [r1, #M_PAGE]
    strne r0, [r4, #RS_BACK_PAGE]
    mov r0, #M_LEVEL_RS
    str r0, [r1, #M_LEVEL]
    mov r0, #0
    str r0, [r1, #M_PAGE]
    str r0, [r1, #M_ENTER]
    str r0, [r1, #M_STATUS]
    str r0, [r1, #M_LISTED]
    bl rs_view
    cmp r0, #0
    bne rs_open_draw
    mov r0, #MENU_SCREEN
    mov r1, #0
    ldr r12, =SWITCH_SCREEN
    blx r12
    pop {r4, pc}
rs_open_draw:
    bl rs_draw
    pop {r4, pc}

; PLAY in the view: the take starts at user-samples' S_NEXT; what stopped it stands in the view
rs_start:
    push {r4, lr}
    ldr r4, =RS_STATE
    bl rs_api
    cmp r0, #0
    popeq {r4, pc}
    add r12, r0, #0x18
    blx r12
    ldr r1, =MENU_STATE
    mov r2, #0
    str r2, [r1, #M_PAGE]       ; a take runs on the first page
    cmp r0, #0
    addne r0, r0, #0x60
    str r0, [r1, #M_STATUS]
    moveq r0, #1
    strbeq r0, [r4, #RS_STEP]
    moveq r0, #0
    streq r0, [r4, #RS_BYTES]
    strbeq r0, [r4, #RS_TICK]
    bl rs_view
    bl rs_draw
    pop {r4, pc}

; the take stops and is kept as a new [User] number, which the dial starts on; the view comes back if PLAY took it away
rs_stop:
    push {r4, r5, lr}
    ldr r4, =RS_STATE
    bl rs_api
    movs r5, r0
    popeq {r4, r5, pc}
    mov r0, #0
    bl menu_us_info             ; r1 = how many [User] samples
    add r0, r1, #1
    strb r0, [r4, #RS_K]
    add r12, r5, #0x1C
    blx r12
    ldr r1, =MENU_STATE
    cmp r0, #0
    moveq r2, #2
    movne r2, #0
    strb r2, [r4, #RS_STEP]
    beq rs_stop_said
    cmp r0, #2                  ; E_SRC: under two values
    moveq r0, #0x5D
    addne r0, r0, #0x60
rs_stop_said:
    str r0, [r1, #M_STATUS]
    bl rs_open
    pop {r4, r5, pc}

; out of the view (EXIT, or another screen took it): a running take stops and a kept one is thrown away
rs_leave:
    push {r4, r5, lr}
    ldr r4, =RS_STATE
    bl rs_pv_off
    bl rs_api
    movs r5, r0
    beq rs_leave_done
    ldrb r0, [r4, #RS_STEP]
    cmp r0, #1
    moveq r0, #0
    addeq r12, r5, #0x1C
    blxeq r12
    ldrb r0, [r4, #RS_STEP]
    cmp r0, #2
    moveq r0, #0
    addeq r12, r5, #0x24
    blxeq r12
rs_leave_done:
    mov r0, #0
    strb r0, [r4, #RS_STEP]
    strb r0, [r4, #RS_OPEN]
    bl rs_back
    pop {r4, r5, pc}

; the view is gone: the BLECH menu gets its level and page back, so MENU opens what it showed before SHIFT + REC (the firmware's
; menu: script_toplevel_synth.s does not take the view as the screen MENU goes back to), and the transport its LEDs (rs_leds).
; Keeps r4 to r11.
rs_back:
    push {r4, lr}
    ldr r4, =RS_STATE
    ldr r2, =MENU_STATE
    ldr r0, [r2, #M_LEVEL]
    cmp r0, #M_LEVEL_RS
    cmpne r0, #M_LEVEL_RECORD   ; the native recording's view (recording_ui_synth.s:nr_view_publish)
    bne rs_back_leds
    ldr r0, [r4, #RS_BACK]
    cmp r0, #M_LEVEL_RS         ; never seen (FF at power-on): level 0, the page BLECH
    movhs r0, #0
    str r0, [r2, #M_LEVEL]
    ldrlo r0, [r4, #RS_BACK_PAGE]
    movhs r0, #0
    str r0, [r2, #M_PAGE]
    str r0, [r2, #M_ENTER]
    mov r0, #0
    str r0, [r2, #M_STATUS]
    str r0, [r2, #M_LISTED]
rs_back_leds:
    bl rs_leds
    pop {r4, pc}

; the frame: REC and PLAY as the red's sampling has them. The view up and ready: both blink (the red's sampling window); a take
; runs: both lit (the red's state 11; the firmware's own state 5 would blink REC). Else, once, what the transport
; says (the red's state 12 after a take: as stopped). A mode the firmware set over them is set again. Keeps r4 to r11.
rs_leds:
    push {r4, r5, r6, lr}
    ldr r4, =RS_STATE
    ldr r5, =RS_LM
    ldr r5, [r5]
    cmp r5, #0
    popeq {r4, r5, r6, pc}
    ldrb r0, [r4, #RS_STEP]
    ldrb r1, [r4, #RS_OPEN]
    cmp r0, #1
    beq rs_leds_take
    cmp r0, #0
    cmpeq r1, #0
    beq rs_leds_firmware
    cmp r0, #0
    bne rs_leds_firmware
    ldrb r0, [r5, #RS_PLAY_MODE]
    ldrb r1, [r5, #RS_REC_MODE]
    cmp r0, #2
    cmpeq r1, #2
    beq rs_leds_mine
    bl rs_leds_five
    mov r0, #2
    strb r0, [r5, #RS_PLAY_MODE]
    strb r0, [r5, #RS_PLAY_MODE + 0x60]
    mov r0, r5
    mov r1, #0x09
    mov r2, #0
    ldr r12, =RS_LED_SEND
    blx r12
    mov r0, r5
    mov r1, #0x15
    mov r2, #0
    ldr r12, =RS_LED_SEND
    blx r12
    b rs_leds_mine
rs_leds_take:                   ; the red's sampling (its state 11): PLAY and REC both lit
    ldrb r0, [r5, #RS_PLAY_MODE]
    ldrb r1, [r5, #RS_REC_MODE]
    ldrb r2, [r5, #RS_REC_MODE + 1]
    cmp r0, #1
    cmpeq r1, #1
    cmpeq r2, #0xFF
    beq rs_leds_mine
    bl rs_leds_five
    mov r0, #1                      ; REC as the red's state 11 sets it: steady, full brightness
    strb r0, [r5, #RS_REC_MODE]
    mov r0, #0xFF
    strb r0, [r5, #RS_REC_MODE + 1]
    mov r0, r5
    mov r1, #0x12
    mov r2, #0
    ldr r12, =RS_LED_SEND
    blx r12
rs_leds_mine:
    mov r0, #1
    strb r0, [r4, #RS_LEDS]
    pop {r4, r5, r6, pc}
rs_leds_firmware:
    ldrb r0, [r4, #RS_LEDS]
    cmp r0, #0
    popeq {r4, r5, r6, pc}
    mov r0, #0
    strb r0, [r4, #RS_LEDS]
    mov r0, r5
    ldr r1, =HW_TRANSPORT
    ldr r1, [r1]
    cmp r1, #9
    movhi r1, #0
    ldr r12, =RS_LED_STATE
    blx r12
    pop {r4, r5, r6, pc}
rs_leds_five:                   ; r5 = the manager: the firmware's state 5
    mov r0, r5
    mov r1, #5
    ldr r12, =RS_LED_STATE
    bx r12

; the frame: the parts play the kept take while the view is up and the sequencer stands, else their own oscillators
rs_pv_sync:
    ldr r2, =RS_STATE
    ldrb r0, [r2, #RS_STEP]
    cmp r0, #2
    ldrbeq r0, [r2, #RS_OPEN]
    cmpeq r0, #1
    ldreq r0, =HW_TRANSPORT
    ldreq r0, [r0]
    cmpeq r0, #0
    bne rs_pv_off
    ldrb r0, [r2, #RS_PV]
    cmp r0, #0
    bxne lr

; every part's oscillator is the kept take's (the last [User] number), as 0xC0086EF8 sets the pattern's
rs_pv_on:
    push {r4, r5, r6, r7, r8, lr}
    mov r0, #0
    bl menu_us_info             ; r1 = how many [User] samples
    cmp r1, #0
    popeq {r4, r5, r6, r7, r8, pc}
    add r7, r1, #RS_OSC_FIRST
    mov r0, r7
    ldr r12, =RS_OSC_WAVE
    blx r12
    mov r8, r0
    mov r5, #0
rs_pv_on_part:
    mov r0, r5
    ldr r12, =RS_PART
    blx r12
    mov r6, r0
    strh r7, [r6, #0x34]
    ldrb r0, [r6, #0x30]
    mov r1, r8
    ldr r12, =RS_OSC_MODE
    blx r12
    mov r0, r6
    ldr r12, =RS_PART_SHOT
    blx r12
    add r5, r5, #1
    cmp r5, #16
    blo rs_pv_on_part
    ldr r4, =RS_STATE
    mov r0, #1
    strb r0, [r4, #RS_PV]
    pop {r4, r5, r6, r7, r8, pc}

; every part gets its own oscillator back from the pattern, through the firmware's setter; nothing when the take is not played.
; Keeps r4 to r6.
rs_pv_off:
    push {r4, r5, r6, lr}
    ldr r4, =RS_STATE
    ldrb r0, [r4, #RS_PV]
    cmp r0, #0
    popeq {r4, r5, r6, pc}
    mov r0, #0
    strb r0, [r4, #RS_PV]
    mov r5, #0
rs_pv_off_part:
    mov r0, r5
    ldr r12, =RS_PART
    blx r12
    mov r6, r0
    ldr r12, =RS_PART_OSC
    blx r12
    mov r0, r6
    ldr r12, =RS_PART_SHOT
    blx r12
    add r5, r5, #1
    cmp r5, #16
    blo rs_pv_off_part
    pop {r4, r5, r6, pc}

; EXIT on the view (menu_exit, r4 = the menu, r1, r2, r4 and lr pushed): throw away, back to the main screen
menu_exit_rs:
    bl rs_leave
    ldr r2, =MENU_STATE
    mov r0, #0
    str r0, [r2, #M_STATUS]
    mov r0, #1
    b menu_exit_screen

; RESAMPLING (72): ready says press PLAY, or PLAY and the room a take may take when user-samples knows it; a running take says so in the title and its length and how long it may get in the value;
; a kept one "n:" and the sample there now, or that the number is new (script_menu.s:menu_us_pick). The firmware draws the
; third line on the value's row from column 28 (script_menu.s:menu_texts), so it stays empty. What user-samples said stands in
; place of the value.
menu_text_rs:
    add r0, r5, #M_TITLE
    ldr r1, =str_rs_title
    bl menu_copy
    ldr r4, =RS_STATE
    ldrb r6, [r4, #RS_STEP]
    bl menu_count_rs
    ldr r1, [r5, #M_PAGE]
    cmp r1, #0
    beq menu_text_rs_first
    add r1, r1, #1
    cmp r1, r0
    beq menu_text_rs_memory     ; the last page of the ready view, as the red's sampling window has Memory
    blo menu_text_rs_source
menu_text_rs_first:
    ldr r1, [r5, #M_STATUS]
    cmp r1, #0
    bne menu_text_status_value
    cmp r6, #1
    beq menu_text_rs_run
    cmp r6, #2
    beq menu_text_rs_kept
    add r0, r5, #M_VALUE        ; ready: "PRESS PLAY", the room stands on the page Memory
    ldr r1, =str_rs_play
menu_text_rs_play:
    bl menu_copy
    pop {r4, r5, r6, r7, pc}
menu_text_rs_source:            ; the red's page Sampling Source; RECORD there is the view of recording_format.s:nr_menu_text
    add r0, r5, #M_TITLE
    ldr r1, =nr_source_text
    bl menu_copy
    add r0, r5, #M_VALUE
    ldr r1, =str_rs_source
    b menu_text_rs_play
menu_text_rs_memory:            ; "Memory": the [User] samples' room used and all of it, "0.4/5.3 [MB]" (the red's unit, sample_free.py),
    add r0, r5, #M_TITLE        ; from where the first of them starts (the factory waves' end) to where a take stops; "---" when
    ldr r1, =str_rs_memory      ; user-samples does not know
    bl menu_copy
    bl rs_api
    movs r12, r0
    addne r12, r12, #0x2C       ; us_free finds where the factory waves end when the start had no sample file
    blxne r12
    cmp r12, #0
    beq menu_text_rs_nomem
    ldr r6, =RS_US_NEXT
    ldr r6, [r6]
    ldr r0, =RS_DSP_BASE
    cmp r6, r0
    blo menu_text_rs_nomem
    ldr r0, =RS_REC_END
    cmp r6, r0
    bhi menu_text_rs_nomem
    mov r7, r6                  ; the lowest start of a [User] sample, S_NEXT when there is none
    mov r0, #0
    bl menu_us_info             ; r1 = how many [User] samples
    mov r4, r1
menu_text_rs_low:
    cmp r4, #0
    beq menu_text_rs_mb
    mov r0, r4
    bl menu_us_info             ; r2 = its UT record, +0x18 where its PCM starts in the DSP
    sub r4, r4, #1
    cmp r2, #0
    beq menu_text_rs_low
    ldr r0, [r2, #0x18]
    ldr r1, =RS_DSP_BASE
    cmp r0, r1
    blo menu_text_rs_low
    cmp r0, r7
    movlo r7, r0
    b menu_text_rs_low
menu_text_rs_mb:
    sub r6, r6, r7
    ldr r0, =RS_REC_END
    sub r7, r0, r7
    add r1, r5, #M_VALUE
    mov r0, r6
    bl rs_mb
    mov r1, #0x2F
    strb r1, [r0], #1
    mov r1, r0
    mov r0, r7
    bl rs_mb
    ldr r1, =str_rs_mb
    b menu_text_rs_play
menu_text_rs_nomem:
    add r0, r5, #M_VALUE
    ldr r1, =str_rs_nomem
    b menu_text_rs_play
menu_text_rs_run:
    add r0, r5, #M_TITLE
    ldr r1, =str_rs_now
    bl menu_copy
    ldr r0, [r4, #RS_BYTES]
    add r1, r5, #M_VALUE
    bl rs_seconds
    mov r7, r0
    ldr r1, =RS_US_NEXT         ; FF until the first import or take where the start found no sample file: no room shown
    ldr r1, [r1]
    ldr r0, =RS_DSP_BASE
    cmp r1, r0
    blo menu_text_done
    ldr r0, =RS_REC_END
    subs r0, r0, r1
    bls menu_text_done
    cmp r0, #RS_VOICE_MAX
    movhi r0, #RS_VOICE_MAX
    mov r2, #0x2F               ; "1.2s/5.4s": how long the take is, how long it may get
    strb r2, [r7], #1
    mov r1, r7
    bl rs_seconds
    pop {r4, r5, r6, r7, pc}
menu_text_rs_kept:
    ldrb r0, [r4, #RS_K]
    bl menu_us_info             ; r0 = its name, r1 = how many (the take is the last)
    ldrb r3, [r4, #RS_K]
    cmp r3, r1
    movhs r0, #0
    mov r2, r0
    mov r1, r3
    add r0, r5, #M_VALUE
    bl menu_us_pick
    pop {r4, r5, r6, r7, pc}

; r0 = bytes of 48 kHz mono, r1 = where -> "12.3s" there, r0 behind it
rs_seconds:
    push {lr}
    ldr r2, =RS_BYTES_S / 10
    mov r3, #0
rs_sec_tenths:
    cmp r0, r2
    subhs r0, r0, r2
    addhs r3, r3, #1
    bhs rs_sec_tenths
    mov r0, r3
    bl rs_tenths
    mov r1, #0x73
    strb r1, [r0], #1
    mov r1, #0
    strb r1, [r0]
    pop {pc}

; r0 = bytes, r1 = where -> "5.3" there, MB (2^20 bytes) with one decimal, rounded down as the red's Memory line; r0 behind it
rs_mb:
    add r0, r0, r0, lsl #2
    lsr r0, r0, #19

; r0 = tenths, r1 = where -> "12.3" there, r0 behind it
rs_tenths:
    push {r4, r5, lr}
    mov r4, r1
    mov r5, r0
    mov r0, #0
rs_ten_loop:
    cmp r5, #10
    subhs r5, r5, #10
    addhs r0, r0, #1
    bhs rs_ten_loop
    mov r1, r0
    mov r0, r4
    bl menu_dec
    mov r1, #0x2E
    strb r1, [r0], #1
    add r1, r5, #0x30
    strb r1, [r0], #1
    mov r1, #0
    strb r1, [r0]
    pop {r4, r5, pc}

; -> r0 = how many pages the view has: two while it is ready (RESAMPLING and Memory), three with the native recording there (Sampling
; Source between them), one with a take running or kept. Keeps r1 to r3.
menu_count_rs:
    ldr r0, =RS_STATE
    ldrb r0, [r0, #RS_STEP]
    cmp r0, #0
    movne r0, #1
    bxne lr
    push {r1, lr}
    bl nr_enabled
    add r0, r0, #2
    pop {r1, pc}

; the dial on Sampling Source: right goes to RECORD, the view of the native recording
menu_value_rs_source:
    cmp r5, #0
    ble menu_value_done
    bl menu_count_rs            ; three only while no take runs
    ldr r1, [r6, #M_PAGE]
    cmp r0, #3
    cmpeq r1, #1
    bne menu_value_done
    ldr r2, =RS_STATE
    mov r0, #0
    strb r0, [r2, #RS_OPEN]
    str r0, [r6, #M_PAGE]
    str r0, [r6, #M_STATUS]
    mov r0, #M_LEVEL_RECORD
    str r0, [r6, #M_LEVEL]
    ldr r2, =NATIVE_RECORDING
    mov r0, #1
    str r0, [r2, #NR_SELECTED]
    b menu_value_done
; the dial on RECORD (menu_slot_value): left goes back to Resampling, not while a recording runs
menu_value_record:
    cmp r5, #0
    bge menu_value_done
    ldr r2, =RS_STATE
    ldrb r0, [r2, #RS_ON]
    cmp r0, #1
    bne menu_value_done
    bl nr_busy
    cmp r0, #0
    bne menu_value_done
    ldr r2, =NATIVE_RECORDING
    str r0, [r2, #NR_SELECTED]
    str r0, [r2, #NR_SETUP]     ; PLAY is RESAMPLING's from here
    str r0, [r6, #M_STATUS]
    mov r0, #M_LEVEL_RS
    str r0, [r6, #M_LEVEL]
    mov r0, #1
    str r0, [r6, #M_PAGE]
    ldr r2, =RS_STATE
    strb r0, [r2, #RS_OPEN]
    b menu_value_done

; the dial on a kept take: the [User] number, 1 to the take's own (the last)
menu_value_rs:
    ldr r2, =RS_STATE
    ldrb r0, [r2, #RS_STEP]
    cmp r0, #2
    bne menu_value_rs_source
    mov r0, #0
    bl menu_us_info             ; r1 = how many [User] samples
    ldr r2, =RS_STATE
    ldrb r0, [r2, #RS_K]
    adds r0, r0, r5
    movle r0, #1
    cmp r0, r1
    movhi r0, r1
    strb r0, [r2, #RS_K]
    mov r3, #0
    str r3, [r6, #M_STATUS]
    b menu_value_done

; WRITE (or MENU) on a kept take: into the sample file at the number shown; done, back to the main screen
menu_keys_rs:
    cmp r6, #0x0E
    cmpne r6, #0x09
    bne menu_keys_done
    ldr r5, =RS_STATE
    ldrb r0, [r5, #RS_STEP]
    cmp r0, #2
    bne menu_keys_done
    bl rs_pv_off                ; the parts their own oscillators back before the [User] numbers change
    bl rs_api
    movs r12, r0
    beq menu_keys_done
    ldrb r0, [r5, #RS_K]
    add r12, r12, #0x24
    blx r12
    ldr r1, =MENU_STATE
    cmp r0, #0
    addne r0, r0, #0x60
    str r0, [r1, #M_STATUS]
    bne menu_keys_done
    strb r0, [r5, #RS_STEP]
    strb r0, [r5, #RS_OPEN]
    bl rs_back
    pop {r4, r5, r6, lr}        ; the switch destroys this screen: jump, do not come back
    mov r0, #1
    mov r1, #0
    ldr pc, =SWITCH_SCREEN
.pool
str_rs_title:
    .asciz "RESAMPLING"
str_rs_play:
    .asciz "PRESS PLAY"
str_rs_mb:
    .asciz " [MB]"
str_rs_now:
    .asciz "Now Sampling!"
str_rs_source:
    .asciz "Resampling"
str_rs_memory:
    .asciz "Memory"
str_rs_nomem:
    .asciz "---"
.align 4
