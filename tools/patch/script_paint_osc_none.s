; The blue Electribe has no user samples and no DRAW WAVE (script_paint_osc.s): every touch is the firmware's.
paint_frame:
    bx lr

paint_input:
    mov r0, #0
    bx lr
paint_input_end:

.align 4
PAINT_SHOWN:
    .word 0
