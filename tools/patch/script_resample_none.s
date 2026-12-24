; RESAMPLING is the blue's (script_resample.s); the Sampler's builds have Korg's own.
rs_input:
    mov r0, #0
    bx lr
rs_input_end:
rs_halt:
rs_frame:
rs_ip_drop:
    bx lr
menu_text_rs:
    b menu_text_done
menu_value_rs:
menu_value_record:
    b menu_value_done
menu_keys_rs:
    b menu_keys_done
menu_exit_rs:
    mov r0, #1
    b menu_exit_screen
menu_count_rs:
    mov r0, #1
    bx lr
