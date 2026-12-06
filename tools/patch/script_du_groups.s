.equ M_LEVEL_DUG, 11
.equ DUG_ACTIVE, 0
.equ DUG_LAST, 4
.equ DUG_MEMORY, 8
.equ DUG_ENTRIES, 16

; r0 = group (1..5) -> r0 = available entries, r1 = count.
dug_list:
    push {r4, r5, lr}
    sub r4, r0, #1
    bl menu_du_mask
    mov r5, r0
    ldr r0, =dug_tables
    ldr r4, [r0, r4, lsl #2]
    ldr r0, =DUG_STATE+DUG_ENTRIES
    mov r1, #0
dug_list_loop:
    ldrb r2, [r4], #1
    cmp r2, #0xFF
    popeq {r4, r5, pc}
    ldrb r3, [r4], #1
    cmp r3, #0
    beq dug_list_add
    tst r5, r3
    beq dug_list_loop
dug_list_add:
    strb r2, [r0, r1]
    add r1, r1, #1
    b dug_list_loop
.pool

; r0 = entry -> r0 = entries, r1 = position, r2 = count (zero without a matching group).
dug_find:
    push {r4, lr}
    mov r4, r0
    ldr r0, =MENU_STATE
    ldr r0, [r0, #M_ON]
    cmp r0, #1
    bne dug_foreign
    ldr r0, =DUG_STATE
    ldr r0, [r0, #DUG_ACTIVE]
    sub r0, r0, #1
    cmp r0, #4
    bhi dug_foreign
    add r0, r0, #1
    bl dug_list
    mov r2, r1
    mov r1, #0
dug_find_loop:
    cmp r1, r2
    bhs dug_foreign
    ldrb r3, [r0, r1]
    cmp r3, r4
    popeq {r4, pc}
    add r1, r1, #1
    b dug_find_loop
dug_foreign:
    ldr r0, =DUG_STATE
    mov r2, #0
    str r2, [r0, #DUG_ACTIVE]
    pop {r4, pc}
.pool

dug_remember:
    ldr r3, =DUG_STATE
    str r0, [r3, #DUG_LAST]
    ldr r2, [r3, #DUG_ACTIVE]
    sub r2, r2, #1
    cmp r2, #4
    addls r3, r3, #DUG_MEMORY
    strbls r0, [r3, r2]
    bx lr
.pool

; r0 = current entry, r1 = direction -> r0 = neighbour, or FF for flat navigation.
dug_step:
    push {r4, lr}
    mov r4, r1
    bl dug_find
    cmp r2, #0
    moveq r0, #0xFF
    popeq {r4, pc}
    adds r1, r1, r4
    submi r1, r2, #1
    cmp r1, r2
    movhs r1, #0
    ldrb r0, [r0, r1]
    pop {r4, pc}

dug_own_entry:
    push {lr}
    ldr r0, =MENU_STATE
    ldr r0, [r0, #M_PAGE]
    bl menu_du_kind
    orr r0, r0, #0x80
    pop {pc}
.pool

; r0 = entry, r1 = current screen object, r2 = current screen id.
dug_open:
    push {r4-r6, lr}
    mov r4, r0
    mov r5, r1
    mov r6, r2
    bl dug_remember
    tst r4, #0x80
    bne dug_open_own
    cmp r6, #15
    bne dug_open_native
    str r4, [r5, #0x20]
    mov r0, r5
    bl 0xC0061988
    pop {r4-r6, pc}
dug_open_native:
    ldr r0, =DU_LAST_AT
    str r4, [r0]
    mov r0, #15
    b dug_open_switch
dug_open_own:
    bic r4, r4, #0x80
    mov r3, #0
dug_open_own_find:
    push {r3}
    mov r0, r3
    bl menu_du_kind
    pop {r3}
    cmp r0, r4
    addne r3, r3, #1
    bne dug_open_own_find
    ldr r1, =MENU_STATE
    mov r0, #M_LEVEL_DU
    str r0, [r1, #M_LEVEL]
    str r3, [r1, #M_PAGE]
    str r3, [r1, #M_ENTER]
    mov r0, #0
    str r0, [r1, #M_STATUS]
    str r0, [r1, #M_LISTED]
    strb r0, [r1, #M_IS_STEP]
    cmp r6, #MENU_SCREEN
    bne dug_open_own_switch
    mov r0, r5
    bl menu_show
    pop {r4-r6, pc}
dug_open_own_switch:
    mov r0, #MENU_SCREEN
dug_open_switch:
    mov r1, #0
    bl SWITCH_SCREEN
    pop {r4-r6, pc}
.pool

; The native MENU slot has already handled the transport-stop confirmation.
dug_ring_first:
    push {r1-r3, lr}
    bl dug_prepare
    pop {r1-r3, lr}
    ldr pc, =0xC00624F8
dug_ring_last:
    push {r1-r3, lr}
    bl dug_prepare
    pop {r1-r3, lr}
    ldr pc, =0xC006251C
.pool
dug_prepare:
    push {r4, r5, lr}
    ldr r0, =MENU_STATE
    ldr r0, [r0, #M_ON]
    cmp r0, #1
    bne dug_prepare_flat
    bl 0xC00626F0
    ldr r0, [r0, #0x308]
    cmp r0, #0
    beq dug_prepare_flat
    bl 0xC0030D28
    bl 0xC0082FE8
    ldr r0, =DUG_STATE
    ldr r4, [r0, #DUG_LAST]
    cmp r4, #0x80
    blo dug_prepare_native
    cmp r4, #0xFF
    blo dug_prepare_scan
dug_prepare_native:
    ldr r0, =DU_LAST_AT
    ldr r4, [r0]
dug_prepare_scan:
    mov r5, #1
dug_prepare_group:
    mov r0, r5
    bl dug_list
    mov r2, #0
dug_prepare_find:
    cmp r2, r1
    bhs dug_prepare_next
    ldrb r3, [r0, r2]
    cmp r3, r4
    beq dug_prepare_show
    add r2, r2, #1
    b dug_prepare_find
dug_prepare_next:
    add r5, r5, #1
    cmp r5, #5
    bls dug_prepare_group
    mov r5, #1
dug_prepare_show:
    bl dug_group_state
    mov r0, #MENU_SCREEN
    pop {r4, r5, pc}
dug_prepare_flat:
    ldr r0, =DUG_STATE
    mov r1, #0
    str r1, [r0, #DUG_ACTIVE]
    mov r0, #15
    pop {r4, r5, pc}
.pool

; The native list constructs its counter at zero before drawing the selected function.
dug_constructor_index:
    cmp r2, #DU_PAGES
    cmpeq r1, #0
    bxne lr
    ldr r3, =MENU_STATE
    ldr r0, [r3, #M_ON]
    cmp r0, #1
    bxne lr
    ldr r3, =DUG_STATE
    ldr r0, [r3, #DUG_ACTIVE]
    sub r0, r0, #1
    cmp r0, #4
    bxhi lr
    ldr r0, [r3, #DUG_LAST]
    cmp r0, #DU_PAGES
    movlo r1, r0
    bx lr
.pool

; r1 = next screen. Native Data Utility children retain their parent group.
dug_switch_context:
    cmp r1, #15
    cmpne r1, #MENU_SCREEN
    cmpne r1, #17
    cmpne r1, #30-MG_BLUE
    cmpne r1, #43-8*MG_BLUE
    bxeq lr
    mov r2, #MG_BLUE
    cmp r2, #0
    cmpeq r1, #39
    bxeq lr
    ldr r2, =DUG_STATE
    ldr r3, [r2, #DUG_ACTIVE]
    sub r3, r3, #1
    cmp r3, #4
    movls r3, #0
    strls r3, [r2, #DUG_ACTIVE]
    bx lr
.pool

; r5 = group (1..5): prepare its row, with no active group.
dug_group_state:
    ldr r1, =MENU_STATE
    mov r2, #M_LEVEL_DUG
    str r2, [r1, #M_LEVEL]
    sub r2, r5, #1
    str r2, [r1, #M_PAGE]
    str r2, [r1, #M_ENTER]
    mov r2, #0
    str r2, [r1, #M_STATUS]
    str r2, [r1, #M_LISTED]
    ldr r1, =DUG_STATE
    str r2, [r1, #DUG_ACTIVE]
    bx lr
.pool

; r0 = current entry -> r0 = 1 when EXIT returns to the group list.
dug_return:
    push {r5, lr}
    bl dug_find
    cmp r2, #0
    moveq r0, #0
    popeq {r5, pc}
    ldr r0, =DUG_STATE
    ldr r5, [r0, #DUG_ACTIVE]
    bl dug_group_state
    mov r0, #1
    pop {r5, pc}
.pool
dug_korg_exit:
    ldr r2, [r0, #0x20]
    ldrb r3, [r0, #0x25]
    cmp r3, #0
    bne dug_korg_exit_full
    ldr r3, =DUG_STATE
    mov r2, #0
    str r2, [r3, #DUG_ACTIVE]
    b dug_korg_exit_flat
dug_korg_exit_full:
    cmp r2, #DU_PAGES
    bhs dug_korg_exit_flat
    push {r0, lr}
    mov r0, r2
    bl dug_return
    cmp r0, #0
    pop {r0, lr}
    beq dug_korg_exit_flat
    mov r0, #MENU_SCREEN
    mov r1, #0
    ldr pc, =SWITCH_SCREEN
dug_korg_exit_flat:
    ldr r2, [r0, #0x20]
    ldr pc, =0xC0061F30
.pool

dug_enter:
    ldr r0, =MENU_STATE
    ldr r5, [r0, #M_PAGE]
    ldr r0, =DUG_STATE
    add r1, r5, #1
    str r1, [r0, #DUG_ACTIVE]
    add r0, r0, #DUG_MEMORY
    ldrb r6, [r0, r5]
    mov r0, r1
    bl dug_list
    cmp r1, #0
    bne dug_enter_available
    ldr r0, =DUG_STATE
    str r1, [r0, #DUG_ACTIVE]
    b menu_keys_done
dug_enter_available:
    ldrb r5, [r0]
dug_enter_find:
    subs r1, r1, #1
    bmi dug_enter_open
    ldrb r2, [r0, r1]
    cmp r2, r6
    moveq r5, r6
    bne dug_enter_find
dug_enter_open:
    mov r0, r5
    mov r1, r4
    mov r2, #MENU_SCREEN
    bl dug_open
    b menu_keys_done
.pool

dug_korg_move:
    push {r4, r5, lr}
    mov r4, r0
    ldrb r2, [r4, #0x25]
    cmp r2, #0
    moveq r0, #0
    popeq {r4, r5, pc}
    ldr r0, [r4, #0x20]
    bl dug_step
    cmp r0, #0xFF
    moveq r0, #0
    popeq {r4, r5, pc}
    mov r1, r4
    mov r2, #15
    bl dug_open
    mov r0, #1
    pop {r4, r5, pc}
.pool

dug_own_prev:
    mvn r1, #0
    b dug_own_move
dug_own_next:
    mov r1, #1
dug_own_move:
    push {r1, lr}
    bl dug_own_entry
    pop {r1, lr}
    push {lr}
    bl dug_step
    cmp r0, #0xFF
    moveq r0, #0
    popeq {pc}
    mov r1, r4
    mov r2, #MENU_SCREEN
    bl dug_open
    mov r0, #1
    pop {pc}
.pool

dug_text:
    ldr r1, =dug_names
    ldr r1, [r1, r7, lsl #2]
    add r0, r5, #M_TITLE
    bl menu_copy
    b menu_text_press
.pool
.align 4
dug_tables:
    .word dug_pattern, dug_audio, dug_sample, dug_blech, dug_system
dug_pattern:
    .byte 0,0,1,0,2,0,3,0,4,0,168,8,255
dug_audio:
    .byte 5,0,6,0,7,0,255
dug_sample:
    @DUG_SAMPLE@
dug_blech:
    .byte 170,1,131,2,171,4,255
dug_system:
    .byte DU_PAGES-3,0,DU_PAGES-2,0,DU_PAGES-1,0,255
.align 4
dug_names:
    .word dug_pattern_name, dug_audio_name, dug_sample_name, str_blech, dug_system_name
dug_pattern_name:
    .asciz "PATTERN"
dug_audio_name:
    .asciz "AUDIO"
dug_sample_name:
    .asciz "SAMPLE"
dug_system_name:
    .asciz "SYSTEM"
.align 4
