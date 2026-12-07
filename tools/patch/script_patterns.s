
; ---- the Patterns folder (red and Hacktribe; plan 2026-11-14-patterns-ordner)
; EXPORT PATTERN and EXPORT ALL PATTERN build their path as drive + 0xC0035720(type) + name + "." + extension, where 0xC0035720
; puts "KORG/blechtribe/" into a std::string (the folder string of the blechtribe patch). Both calls of it are sent here instead:
; the same string with "Patterns/" behind it. The folder is made first (f_mkdir, "exists" is no error to us), so a card whose
; KORG/blechtribe has no Patterns yet exports too. Nothing else of the firmware's export changes.
.equ PF_STRING, 0xC00A324C      ; std::string(this, const char *, allocator *), what 0xC0035720 calls
.equ PF_EXPORT_AT, 0xC00371B0   ; EXPORT PATTERN: bl 0xC0035720
.equ PF_EXPORT_ALL_AT, 0xC002E084   ; EXPORT ALL PATTERN: bl 0xC0035720

pat_export_hook:
    ldr lr, =PF_EXPORT_AT+4
    b pat_folder
pat_export_all_hook:
    ldr lr, =PF_EXPORT_ALL_AT+4
; r0 = the std::string to construct, r1 = the device type (unused: the folder string is the same for both). Returns r0 as 0xC0035720.
pat_folder:
    push {r0, r1, r4, lr}
    mov r4, r0
    ldr r0, =pf_dir
    ldr r12, =FS_MKDIR
    bl card_call
    mov r0, r4
    ldr r1, =pf_path
    add r2, sp, #4
    ldr r12, =PF_STRING
    blx r12
    mov r0, r4
    add sp, sp, #4
    pop {r1, r4, pc}
.pool
pf_dir:
    .asciz "SD:KORG/blechtribe/Patterns"
pf_path:
    .asciz "KORG/blechtribe/Patterns/"
.align 4

; ---- IMPORT PATTERN and IMPORT ALL PATTERN open in the Patterns folder (red and Hacktribe)
; Korg's file browser is one object ([0xC03405CC]) that keeps its folder, a std::string at +0x18, from one import to the next.
; The import's browser step 0xC00313B8 opens that folder (+8 of the browser's vtable, 0xC003D978) when the import starts and
; again after each MENU on a folder or on Upper Folder. Its ldr r0, [r6] in front of that call is sent here: when the folder is
; still the one the last open read (same string and length, so nothing was walked since), the import starts anew and the folder
; becomes SD:/KORG/blechtribe/Patterns. A walk changes the string, so it is left as it is. A card without the folder: the open
; fails with FR_NO_PATH and Korg's browser goes back to SD: on its own. Not after IMPORT SAMPLE's browser moved the folder (it
; shares the object but not this step): then the import opens where that browser was.
; The import does not take the chosen file's path from the browser's folder: it keeps its own folder string, PB_LEVELS ("SD:"
; from 0xC0060FE0, "/" and the name added per folder at 0xC0061110), and copies it into its file list's folder, PB_LIST (the list
; at 0xC0345ECC, +0x318). The list's 0xC003CA08 builds folder + "/" + name, which goes to 0xC0340588 for f_open. So the start runs
; the open itself and then copies the browser's folder into both, Patterns or the SD: of a card without it: with the browser's
; folder alone the import opened SD:/<name> and f_open gave FR_NO_FILE.
.equ PB_AT, 0xC0031400          ; ldr r0, [r6]: the browser object, in front of its open
.equ PB_ASSIGN, 0xC00A26C0      ; std::string::assign(this, const char *), as Korg's browser takes SD: with it
.equ PB_LEVELS, 0xC0691224      ; the import's own folder string, copied into PB_LIST on each walk (same on red and Hacktribe)
.equ PB_LIST, 0xC03461E4        ; the file list's folder, the one 0xC003CA08 builds the file path from (same on red and Hacktribe)
.equ PB_PTR, 4                  ; in KNOB_HOLD, the two words unused since API 19: the folder string of the last open
.equ PB_LEN, 8                  ; and its length; FF from power-on, so the first import after it opens in Patterns too

pat_browse_hook:
    push {r4-r7, lr}
    ldr r5, [r6]
    add r4, r5, #0x18
    ldr r7, =KNOB_HOLD
    ldr r0, [r4]
    ldr r1, [r0, #-12]          ; the length, in front of the characters (Korg's std::string keeps it there)
    ldr r2, [r7, #PB_PTR]
    ldr r3, [r7, #PB_LEN]
    cmn r2, #1
    beq pb_fresh
    cmp r0, r2
    cmpeq r1, r3
    bne pb_note
pb_fresh:
    mov r0, r4
    ldr r1, =pb_path
    ldr r12, =PB_ASSIGN
    blx r12
    bl pb_remember
    ldr r0, [r6]                ; Korg's open, here, so that its folder afterwards (Patterns, or SD: without it) can be copied
    ldr r3, [r0]
    ldr r3, [r3, #8]
    blx r3
    mov r5, r0
    ldr r0, =PB_LEVELS
    ldr r1, [r4]
    ldr r12, =PB_ASSIGN
    blx r12
    ldr r0, =PB_LIST
    ldr r1, [r4]
    ldr r12, =PB_ASSIGN
    blx r12
    mov r0, r5
    pop {r4-r7, lr}
    ldr pc, =PB_AT+0x10         ; behind the open: its result in r0
pb_note:
    bl pb_remember
    pop {r4-r7, lr}
    ldr r0, [r6]
    ldr pc, =PB_AT+4
pb_remember:
    ldr r0, [r4]
    ldr r1, [r0, #-12]
    str r0, [r7, #PB_PTR]
    str r1, [r7, #PB_LEN]
    bx lr
.pool
pb_path:
    .asciz "SD:/KORG/blechtribe/Patterns"
.align 4
