; SPDX-License-Identifier: GPL-2.0-or-later
; What sample_wave.s has for the Samplers, on the blue Electribe 2 (tools/patch/sample_wave.py): its oscillators have no wave the CPU
; can read, so the windows of the knobs draw the envelope and the calculated wave.

sw_loaded:
    mov r0, #0
    bx lr
sw_pages:
sw_decay_sample:
    b sw_closed
sw_osc_edit:
    b sw_osc_wave
sw_gather:
    ldr r0, [r4, #MODE]
    tst r0, #SHAPE
    bne sw_shape
    b sw_tone
sw_scan:
sw_passed:
    bx lr
