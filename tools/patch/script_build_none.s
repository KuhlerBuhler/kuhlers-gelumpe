; Build Mode is on the red firmwares only (script_build.s); the blue answers "not there" to the shared runtime files.
bld_state:
    mov r0, #0
    bx lr
bld_state_end:

bld_leds_held:
    mov r0, #0
    bx lr

bld_present:
    mov r0, #0
    cmp r0, #1
    bx lr
bld_present_end:

build_input:
    mov r0, #0
    bx lr
build_input_end:

bld_app_mask:
    bx lr

bld_copy_source:
    bx lr

build_frame:
    bx lr
build_frame_end:

bld_enter:
    bx lr

str_build_title:
    .asciz "BUILD MODE"
.align 4
