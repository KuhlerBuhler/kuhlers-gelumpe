; USB AUDIO's sound on the synth build: the mono value that the code of blue-resampling-dsp leaves in each frame.
.equ UL_CAPTURE, 0x01F12108     ; blue_resampling_dsp.py:CAPTURE
.equ UL_MARKER, 0x01F12110      ; blue_resampling_dsp.py:MAGIC_ADDRESS
.equ UL_DSP_STATE, 0xFF9031C8
.equ UL_SOURCE, 0xFF9031D4
.equ UL_DSP_RING, 0x01371EC0
.equ UL_INPUT, 0xFF802810
.equ UL_INFO_HALFWORDS, 8
.equ UL_LAYOUT, UL_MONO
.equ UL_CHANNELS, 1
.equ UL_FW_SEND, 0xC001251C     ; (command, argument, argument): takes no lock
ul_tap:
    push {r3, lr}
    ldr r0, =UL_MARKER
    add r1, r4, #UL_TEMP
    mov r2, #2
    mov r3, #UL_AS_READ
    bl ul_fetch
    ldr r0, [r4, #UL_TEMP]
    ldr r1, =RS_MAGIC
    cmp r0, r1
    movne r0, #0
    moveq r0, #1
    pop {r3, pc}
ul_start:
    mov r1, #1
    b ul_command
ul_stop:
    mov r1, #0
ul_command:                     ; -> r0 1
    push {r3, r5, r6, lr}
    mov r5, r1
    mov r0, #1
    bl UL_FW_LOCK
    mov r0, #0x37
    mov r1, r5
    mov r2, #0
    bl UL_FW_SEND
    mov r0, #1
    bl UL_FW_UNLOCK
    mov r0, #1
    pop {r3, r5, r6, pc}
ul_blocked:
    mov r0, #0
    bx lr
.pool
