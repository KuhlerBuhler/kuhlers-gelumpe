; EXPORT PCM of the blue Electribe (DATA UTILITY, group SAMPLE): the sounds Korg put into its flash as KORG/blechtribe/PCM/PCM.VSB,
; Korg's own format for them (0x100 bytes of header, then the 8 MiB behind flash address 0x800000). The boot menu of the red reads
; this file when it starts a blue firmware (script_bootblue.s). It only reads the flash. The red has script_pcm_export_none.s.
.equ PX_FLASH, 0x800000
.equ PX_STEP, 0x10000
.equ PX_NONE, 0x5A              ; M_STATUS: the flash holds no sounds of the blue (a blue firmware flashed on a red)

; Sets M_STATUS: 0x53 exported, PX_NONE, 0x20 + code of the failing FatFs call otherwise. UI task, with "Working..." open.
menu_export_pcm:
    push {r4-r8, lr}
    ldr r5, =HOOK_CARD
    add r6, r5, #CARD_FIL
    ldr r7, =BM_BUF             ; free once the boot menu is over
    mov r8, #PX_FLASH
    bl px_read
    mov r0, r7
    ldr r1, =px_mark
    mov r2, #12
    bl bm_same
    cmp r0, #0
    moveq r0, #PX_NONE
    beq px_status
    mov r0, r6
    ldr r1, =px_path
    bl card_create
    cmp r0, #0
    bne px_fail
    mov r0, r7
    mov r1, #0
    mov r2, #0x100
px_clear:
    subs r2, r2, #4
    str r1, [r0, r2]
    bne px_clear
    ldr r1, =px_header
    mov r2, #0x40
px_head:
    subs r2, r2, #4
    ldr r3, [r1, r2]
    str r3, [r0, r2]
    bne px_head
    mov r2, #0x100
    bl px_write
    bne px_close
px_next:
    bl px_read
    mov r2, #PX_STEP
    bl px_write
    bne px_close
    add r8, r8, #PX_STEP
    cmp r8, #PX_FLASH*2
    blo px_next
    mov r0, #0
px_close:
    mov r4, r0
    mov r0, r6
    ldr r12, =FS_CLOSE
    bl card_call
    cmp r4, #0
    movne r0, r4
    cmp r0, #0
    moveq r0, #0x53
    beq px_status
px_fail:
    add r0, r0, #0x20
px_status:
    ldr r4, =MENU_STATE
    str r0, [r4, #M_STATUS]
    pop {r4-r8, pc}

; The step at flash address r8 into r7. Clobbers r0 to r3 and r12.
px_read:
    push {r4, lr}
    bl FLASH_GET
    mov r1, r7
    mov r2, r8
    mov r3, #PX_STEP
    bl FLASH_READ
    pop {r4, pc}

; r2 bytes at r7 into the file -> r0 = 0 and the flag Z, or the error (2 for a full card).
px_write:
    push {r4, lr}
    mov r4, r2
    mov r0, r6
    mov r1, r7
    add r3, r5, #CARD_BR
    ldr r12, =FS_WRITE
    bl card_call
    cmp r0, #0
    popne {r4, pc}
    ldr r3, [r5, #CARD_BR]
    cmp r3, r4
    movne r0, #2
    cmp r0, #0
    pop {r4, pc}
.pool
.align 4
px_header:
    .ascii "KORG SYSTEM FILE"
    .ascii "E2"
    .byte 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0
    .ascii "PCM"
    .byte 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0
    .word PX_FLASH
px_mark:
    .ascii "KORGelec2PCM"
px_path:
    .asciz "SD:KORG/blechtribe/PCM/PCM.VSB"
.align 4
