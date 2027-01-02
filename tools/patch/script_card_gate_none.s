; The blue has no sample swap: the runtime's FatFs calls go straight to the function (script_card_gate.s on the red builds).
.align 4

card_call:
    bx r12
card_call_end:
