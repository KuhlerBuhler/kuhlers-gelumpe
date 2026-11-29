; ---- the egg's sample on red and Hacktribe: the code of egg_sample.py at EGG_SAMPLE loads BLECH onto sample 500 (index 499)
.equ EGG_SAMPLE, 0xC01AD200     ; egg_sample.py:EGG_CODE, +0 egg_load, +4 the magic word
.equ EGG_SAMPLE_MAGIC, 0x53474745

; -> r0 0 the sample now lies on 499, 1 nothing to load (499 holds a sample already, or the set has no egg-sample patch), 2 the DSP
; memory has no room for it, 3 the sequencer runs or SAMPLE EDIT is busy. Keeps r4 to r11.
egg_sample_load:
    ldr r0, =EGG_SAMPLE+4
    ldr r0, [r0]
    ldr r1, =EGG_SAMPLE_MAGIC
    cmp r0, r1
    movne r0, #1
    bxne lr
    ldr r12, =EGG_SAMPLE
    bx r12
.pool
