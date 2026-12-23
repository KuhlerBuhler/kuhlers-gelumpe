menu_toplevel:
    ldr r3, =MENU_STATE
    ldr r3, [r3, #M_ON]
    cmp r3, #1
    bne synth_toplevel_native
    cmp r5, #MENU_SCREEN
    bne synth_toplevel_native
    ldr r3, =MENU_STATE         ; RESAMPLING's view and RECORD's are no menu MENU goes back to: it keeps the one before (rs_back)
    ldr r3, [r3, #M_LEVEL]
    cmp r3, #M_LEVEL_RS
    cmpne r3, #M_LEVEL_RECORD
    strne r5, [r4, #0x50]
synth_toplevel_native:
    ldr r3, [r4, #0x1c]
    ldr pc, =0xC0061DE0
.pool
