; The blue's DSP block has no player (player.s on the Sampler builds): no page, no work.
player_none:
player_service:
player_frame:
    bx lr
player_none_end:
pl_row:
    mov r0, #0
    bx lr
pl_text:
    pop {r4, r5, r6, r7, pc}
pl_value:
    b menu_value_done
pl_keys:
    b menu_keys_done
pl_str_folder:
pl_str_prefix:
    .asciz ""
.align 4
player_code_end:
