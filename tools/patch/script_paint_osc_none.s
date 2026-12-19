; The blue Electribe has no user samples and no DRAW WAVE (script_paint_osc.s): every touch is the firmware's.
paint_frame:
    bx lr

paint_input:
    mov r0, #0
    bx lr
paint_input_end:

paint_osc_edit:
    mov r0, #0
    bx lr

paint_osc_value:
    mov r0, #0
    bx lr

str_po_bright:
    .byte 0

.align 4
PAINT_SHOWN:
    .word 0
