; USB AUDIO's sound on the Sampler builds: the master behind the master effects and the limiter, both channels in one word.
.equ UL_CAPTURE, 0xFF802888
.equ UL_DSP_STATE, 0xFF9031D0
.equ UL_SOURCE, 0xFF9031DC
.equ UL_DSP_RING, 0x01C722A0
.equ UL_INPUT, 0xFF802878
.equ UL_INFO_HALFWORDS, 22
.equ UL_LAYOUT, UL_STEREO
.equ UL_CHANNELS, 2
.equ UL_FW_BEGIN, 0xC0014368    ; (source): Korg's start of the capture, 0 the input
.equ UL_FW_END, 0xC00143E4
ul_tap:
    mov r0, #1
    bx lr
ul_start:
    mov r0, #0
    b UL_FW_BEGIN
ul_stop:
    push {r3, lr}
    bl UL_FW_END
    mov r0, #1
    pop {r3, pc}
; -> r0 1 while a plugin asks for korg.audio (script_audio_service.s)
ul_blocked:
    ldr r2, =AUDIO_SERVICE
    ldr r0, [r2, #AU_REQUEST]
    sub r0, r0, #1
    cmp r0, #24
    movhs r0, #0
    bxhs lr
    ldr r0, =LM_OS_TICKS
    ldr r0, [r0]
    ldr r1, [r2, #AU_LEASE_TICK]
    sub r0, r0, r1
    cmp r0, #AU_LEASE
    movhs r0, #0
    movlo r0, #1
    bx lr
.pool
