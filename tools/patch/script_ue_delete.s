; DELETE SAMPLE, the last page of the blue's SAMPLE EDIT (level 10, page UE_DELETE; the Sampler's builds have
; script_ue_delete_none.s; the file and the list are user-samples' us_delete): ENTER or WRITE asks "Are You Sure ?", ENTER or WRITE on the question takes the sample out of the list (user-samples' DELETE:
; its slot in the file's head is marked empty, the bytes stay until the app packs the file), EXIT takes the question back. The page then shows the sample that moved into the number; without
; a sample left it goes back to its page of DATA UTILITY. What the dial changed on the sample is not stored first: it goes.
menu_keys_ue_delete:
    ldr r5, =MENU_STATE
    ldr r0, [r5, #M_PAGE]
    cmp r0, #UE_DELETE
    bne menu_keys_done
    ldr r0, [r5, #M_STATUS]
    cmp r0, #SE_ASK
    beq menu_keys_ue_sure
    ldrb r0, [r5, #M_UE]
    and r0, r0, #0x7F
    bl menu_us_info
    cmp r0, #0
    movne r0, #SE_ASK
    strne r0, [r5, #M_STATUS]
    b menu_keys_done
menu_keys_ue_sure:
    cmp r6, #0x0E               ; WRITE or MENU (ENTER) says yes
    cmpne r6, #0x09
    bne menu_keys_done
    bl menu_us_api
    movs r6, r0
    moveq r0, #1                ; E_OFF
    beq menu_keys_ue_said
    bl menu_working             ; one write of 4 bytes to the file's head, then the list moves up
    ldrb r0, [r5, #M_UE]
    and r0, r0, #0x7F
    add r12, r6, #40
    blx r12
    mov r6, r0
    bl menu_working_end
    movs r0, r6
    bne menu_keys_ue_said
    mov r0, #0
    bl menu_us_info             ; r1 = how many [User] samples are left
    ldrb r0, [r5, #M_UE]
    and r0, r0, #0x7F
    cmp r0, r1
    movhi r0, r1
    strb r0, [r5, #M_UE]
    mov r0, #UE_DELETED
    str r0, [r5, #M_STATUS]
    cmp r1, #0
    bne menu_keys_done
    mov r0, #M_LEVEL_DU         ; none left: back to SAMPLE EDIT's page of DATA UTILITY, as EXIT goes
    str r0, [r5, #M_LEVEL]
    mov r0, #0
    str r0, [r5, #M_LISTED]
    bl menu_du_count
    sub r0, r0, #2              ; the last but one, as at menu_exit_ue
    str r0, [r5, #M_PAGE]
    str r0, [r5, #M_ENTER]
    b menu_keys_done
menu_keys_ue_said:
    add r0, r0, #0x60
    str r0, [r5, #M_STATUS]
    b menu_keys_done
; "Are You Sure ?" through Korg's literal, so the lang-de patch's text shows where it turned it
menu_text_ue_sure:
    add r0, r5, #M_VALUE
    ldr r1, =US_SURE
    ldr r1, [r1]
    b menu_text_status_go
.pool
