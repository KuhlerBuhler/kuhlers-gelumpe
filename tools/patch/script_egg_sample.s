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

; Command task, the start (script_card_hook) right after e2sSample.all loaded: once the egg is unlocked (Global byte EGG_SLOT is
; EGG_UNLOCKED, script_egg.s) BLECH goes onto 499 at every start. No room, or 499 holds a sample already: nothing, no message. With
; EXIT held at power-on (the KILL bit) nothing happens. Keeps r4 to r11.
egg_sample_boot:
    ldr r0, =PANEL
    ldr r0, [r0]
    cmp r0, #0
    bxeq lr
    cmn r0, #1
    bxeq lr
    ldr r0, [r0, #0x18]
    tst r0, #KILL_MASK
    bxne lr
    ldr r0, =GLOBALS_PTR
    ldr r0, [r0]
    cmp r0, #0
    bxeq lr
    ldrb r0, [r0, #EGG_SLOT]
    cmp r0, #EGG_UNLOCKED
    bxne lr
    b egg_sample_load
.pool
egg_sample_boot_end:
