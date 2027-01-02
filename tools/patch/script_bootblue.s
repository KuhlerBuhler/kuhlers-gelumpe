; The boot menu of the red builds starts a blue firmware file (script_bootmenu.s:bm_load hands over a file whose header is not the
; Sampler's). The blue then runs from RAM only, with its own sounds and with the flash locked:
; - its sounds come from KORG/blechtribe/PCM/PCM.VSB on the card, Korg's own format for them (0x100 bytes of header, the 8 MiB of
;   the blue's flash behind 0x800000). They are loaded to BB_BANK, which the blue never touches, and bb_read hands them out instead
;   of the red's factory samples in the flash;
; - its driver of the flash writes nothing and reports a failed write, so WRITE, a settings change, power off or an update inside
;   the blue leave the red's flash as it is;
; - the check of the flash's mark takes the red's mark: the word at 0xC0027114 gives the blue's device type for it
;   (docs/messungen/2026-11-08-rot-als-blau.md).
; The words change in RAM only (BM_BUF), never on the card. A file whose words at these places differ is refused.
.equ BB_BANK, 0xC2800000        ; between the plugin pool and BM_HIGH; on the red the sample swap uses it once e2sSample.all loads
.equ BB_FILE, 0xC27FFF00        ; BB_BANK - 0x100: the header of PCM.VSB
.equ BB_SIZE, 0x800100
.equ BB_CODE, 0xC27FF000        ; bb_read, copied
.equ BB_FLASH, 0x800000         ; where the blue reads its sounds in the flash
.equ BB_TO_BANK, 0xC2000000     ; BB_BANK - BB_FLASH

; r4 = the state, r5 = BM_HIGH, the file in BM_BUF with the right size. Returns r0 = 0 when the image is ready for bm_go, else the
; message. Clobbers r1 to r3 and r12.
bm_blue:
    push {r6, r7, lr}
    ldr r0, =BM_BUF
    ldr r1, =bb_header
    mov r2, #0x28
    bl bm_same
    cmp r0, #0
    beq bb_kind
    ldr r0, =BM_BUF+0x100       ; vectors and reset path up to the call of main
    ldr r1, =BM_IMAGE
    mov r2, #0x78
    bl bm_same
    cmp r0, #0
    beq bb_kind
    ldr r1, =bb_words
bb_check:
    ldr r2, [r1], #12
    cmp r2, #0
    beq bb_open
    ldr r3, [r2]
    ldr r12, [r1, #-8]
    cmp r3, r12
    beq bb_check
bb_kind:
    ldr r0, =bm_t_kind
    b bb_out
bb_open:
    add r0, r5, #BM_FIL
    ldr r1, =bb_path
    mov r2, #1
    ldr r12, =FS_OPEN
    bl card_call
    cmp r0, #0
    ldrne r0, =bb_t_none
    bne bb_out
    str r0, [r5, #BM_BR]
    add r0, r5, #BM_FIL
    ldr r1, =BB_FILE
    ldr r2, =BB_SIZE+1          ; one more than the size: a longer file reads more
    add r3, r5, #BM_BR
    ldr r12, =FS_READ
    bl card_call
    mov r6, r0
    add r0, r5, #BM_FIL
    ldr r12, =FS_CLOSE
    bl card_call
    cmp r6, #0
    ldrne r0, =bm_t_read
    bne bb_out
    ldr r0, [r5, #BM_BR]
    ldr r1, =BB_SIZE
    cmp r0, r1
    bne bb_wrong
    ldr r0, =BB_BANK
    ldr r1, =bb_mark
    mov r2, #12
    bl bm_same
    cmp r0, #0
    beq bb_wrong
    ldr r0, =BB_BANK            ; all 16-bit words of the bank add up to 0, as the blue checks it at its start
    mov r1, #BB_FLASH           ; 8 MiB, the same number
    mov r3, #0
bb_sum:
    ldr r2, [r0], #4
    add r3, r3, r2
    add r3, r3, r2, lsr #16
    subs r1, r1, #4
    bne bb_sum
    movs r3, r3, lsl #16
    bne bb_wrong
    ldr r1, =bb_words
bb_patch:
    ldr r2, [r1], #12
    cmp r2, #0
    beq bb_copy
    ldr r3, [r1, #-4]
    str r3, [r2]
    b bb_patch
bb_copy:                        ; bm_stub cleans the data cache and drops the instruction cache before the jump
    ldr r1, =bb_read
    ldr r2, =BB_CODE
    mov r3, #bb_read_end-bb_read
bb_copy_word:
    subs r3, r3, #4
    ldr r0, [r1, r3]
    str r0, [r2, r3]
    bne bb_copy_word
    mov r0, #0
    b bb_out
bb_wrong:
    ldr r0, =bb_t_wrong
bb_out:
    pop {r6, r7, pc}
.pool

; Runs at BB_CODE in the blue, in place of its flash driver's read (driver, flash address, length, destination): 1 = read. The
; sounds come from BB_BANK, everything else goes on into the driver behind the two words the patch took.
.align 4
bb_read:
    cmp r1, #BB_FLASH
    bhs bb_ram
    push {r11, lr}
    add r11, sp, #4
    ldr r12, =0xC0019DDC
    bx r12
bb_ram:
    add r1, r1, #BB_TO_BANK
bb_next:
    cmp r2, #0
    beq bb_done
    orr r12, r1, r3
    tst r12, #3
    bne bb_byte
    cmp r2, #4
    blo bb_byte
    ldr r12, [r1], #4
    str r12, [r3], #4
    sub r2, r2, #4
    b bb_next
bb_byte:
    ldrb r12, [r1], #1
    strb r12, [r3], #1
    sub r2, r2, #1
    b bb_next
bb_done:
    mov r0, #1
    bx lr
.pool
bb_read_end:

bb_words:                       ; address in BM_BUF, the word of Korg's blue 2.02 there, the new word; 0 ends the list
    .word BM_BUF+0x100+0x27114, 0x03A00F49, 0x059F000C   ; the flash's mark: moveq r0, #0x124 -> ldreq r0, =0x123
    .word BM_BUF+0x100+0x19DD4, 0xE92D4800, 0xE51FF004   ; the driver's read: ldr pc, [pc, #-4]
    .word BM_BUF+0x100+0x19DD8, 0xE28DB004, BB_CODE
    .word BM_BUF+0x100+0x19EA4, 0xE92D4800, 0xE3A00000   ; the driver's erase and write: mov r0, #0 (failed)
    .word BM_BUF+0x100+0x19EA8, 0xE28DB004, 0xE12FFF1E   ; bx lr
    .word 0, 0, 0
bb_header:
    .ascii "KORG SYSTEM FILE"
    .ascii "E2"
    .byte 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0
    .ascii "SYSTEM"
    .byte 0, 0
bb_mark:
    .ascii "KORGelec2PCM"
bb_path:
    .asciz "SD:KORG/blechtribe/PCM/PCM.VSB"
bb_t_none:
    .asciz "NO PCM.VSB ON CARD"
bb_t_wrong:
    .asciz "WRONG PCM.VSB"
.align 4
