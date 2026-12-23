; card_error_box -> r0 = 1 while the firmware's error box says "Card Error", else 0. Clobbers r1.
.equ CARD_ERR_CODE, 0xC00F9CC8   ; tools/patch/load_bar.py:ERR_CODE
.align 4

card_error_box:
    ldr r1, =CARD_ERR_CODE
    ldr r1, [r1]
    cmp r1, #4
    moveq r0, #1
    movne r0, #0
    bx lr
.pool
