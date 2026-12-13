; Boot loader for e2sPlugin.all (SD:KORG/blechtribe/Plugin). The wrapper replaces
; `add r0, sp, #4` at 0xC0038D68, right after the method that loads e2sSample.all.

; The first instruction of the command that loads e2sSample.all (0xC0038D34, `mov r3, #0`): runs before the sample loader, which is
; the 1.1 seconds of the start in which the window "Loading" is up. The card is mounted long before (the start's question for the file,
; 0xC0035440 at 0xC002AE60, mounts it at about 86 ms) and the panel object exists, so the menu is armed and its settings are read here:
; the look (backlight colour, bottom LEDs, display polarity) holds from about 350 ms on and through the samples loading, not only after
; them. Reading the card earlier, behind that question in the start task (0xC002AE68, about 123 ms), was tried and does not work: the
; first file open there waits for the card driver forever (measured, docs/messungen/2026-10-16-blech-look-frueh.md).
; MEDIA_LOAD: tools/patch/load_bar.py:MEDIA_CODE
.equ MEDIA_LOAD, 0xC01AD000
; SPLASH_SYNC: tools/patch/splash_editor.py:SYNC_ENTRY
.equ SPLASH_SYNC, 0xC01A250C
script_early_hook:
    push {r0-r12, lr}
    .word 0xE10FC000 ; mrs r12, cpsr
    push {r12, lr}
    bl menu_arm_load
    bl bootmenu_start           ; MENU held at power-on: a firmware from the card, before anything of the start writes
    bl migrate_start
    ldr r12, =MEDIA_LOAD        ; the loading animation from the card (tools/patch/load_bar.py:media_load), after the migration
    ldr r0, [r12]               ; moved the old folders; FF when the patch load-bar is not in the set
    cmn r0, #1
    beq early_media_done
    ldr r0, =HOOK_CARD+CARD_FIL
    ldr r1, =HOOK_CARD+CARD_BR
    blx r12
early_media_done:
    ldr r12, =SPLASH_SYNC       ; the start image from the card (tools/patch/splash_editor.py:splash_sync): Media/splash.bmp
    ldr r0, [r12]               ; into flash when it differs; FF when the patch splash-editor is not in the set
    cmn r0, #1
    blxne r12
    pop {r12, lr}
    .word 0xE12FF00C ; msr cpsr_cxsf, r12
    pop {r0-r12, lr}
    mov r3, #0
    ldr pc, =0xC0038D38
.pool
script_early_end:

script_card_hook:
    push {r0-r12, lr}
    .word 0xE10FC000 ; mrs r12, cpsr
    push {r12, lr}
    bl menu_arm_load
    bl egg_sample_boot          ; the egg's sample BLECH onto 499 behind the library once the egg is unlocked
    bl paint_boot               ; DRAW WAVE's wave onto 498 (script_paint_osc.s)
    ldrb r0, [r4, #0x18]        ; the loader's result, as 0xC0038D64 stored it (r4 is the command, kept by menu_arm_load)
    bl migrate_folders
    ldr r0, =HOOK_RUNTIME
    bl blechy_boot
    ldr r0, =HOOK_RUNTIME
    bl script_card_load
    bl fx_card_load
    bl menu_recount
    pop {r12, lr}
    .word 0xE12FF00C ; msr cpsr_cxsf, r12
    pop {r0-r12, lr}
    add r0, sp, #4
    ldr pc, =0xC0038D6C
.pool
script_card_wrapper_end:


; ---- the backlight colour at power-on: the hook of this build, the rest is script_boot_light.s
.equ FLASH_GET, 0xC0029A40      ; the flash object (it exists from about 56 ms)
.equ FLASH_READ, 0xC0029A74     ; (object, destination, address, length)
.equ FLASH_WRITE, 0xC0029AB8    ; (object, address, length, source): erases and writes the 4 KiB sectors under the firmware's lock, 1 written

; 0xC00289D8 in the start, `cmp r0, #0x124`: right behind the firmware's first flash read (the mark at 0x220000, about 59 ms) on the
; way of the normal start (the start modes branch off before). The held keys are known and the flash answers; the start image is not
; drawn yet (59.3 ms). With EXIT held, a panel update or no valid Globals in the flash nothing happens.
boot_light_hook:
    push {lr}
    bl boot_light_set
    pop {lr}
    cmp r0, #0x124
    ldr pc, =0xC00289DC
.pool
