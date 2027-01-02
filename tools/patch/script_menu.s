; BLECH menu: an own top-level screen between Global and Data Util.
;
; Built like the Global pages screen (number 9): the constructor below is that
; constructor with our class table, tab text and page counter. The screen sits in
; the Edit ring (EDIT left and right move through its pages and on to the
; neighbours), shows one page at a time and keeps all of its state in MENU_STATE.
; Nothing here runs before the card hook has armed the menu (M_ON == 1) and EXIT
; at power-on keeps it unarmed, so the firmware stays as it was.
.equ M_ON, 0
.equ M_PAGE, 4
.equ M_ENTER, 8
.equ M_COUNT, 12
.equ M_SET_RUN, 16
.equ M_SET_MFX, 20
.equ M_EFF_RUN, 24
.equ M_EFF_MFX, 28
.equ M_GEN, 32
.equ M_STATUS, 36
.equ M_NSCRIPTS, 40
.equ M_TRUST_N, 44
.equ M_IMP_N, 48
.equ M_IMP_SEL, 52
.equ M_LISTED, 56
.equ M_ITEMS_N, 60
.equ MENU_ITEMS_MAX, 12
.equ M_LED_MODE, 0xA0
.equ M_LED_R, 0xA4
.equ M_LED_G, 0xA8
.equ M_LED_B, 0xAC
.equ M_BL_R, 0xB0
.equ M_BL_G, 0xB4
.equ M_BL_B, 0xB8
.equ M_LED_EFF, 0xBC
.equ M_LED_V, 0xC0
.equ M_BL_ON, 0xC4
.equ M_BL_PWM, 0xC8
.equ M_BL_N, 0xCC
.equ M_BL_CLR, 0xD0            ; 4 bytes: per channel (red, green, blue) the PWM tick its pin goes off, 1 to 14, 0 a plain pin
.equ MX_INTENS, -0x20          ; the 32 bytes in front of MENU_STATE: byte, INTENSITY of the backlight 0 to 15
.equ MX_SAVE, -0x1F            ; byte, SAVE LIGHT: 0 the firmware's own dim in power save, 1 to 15 the backlight at that intensity
.equ MX_OVER, -0x1E            ; byte, OVERLAP of the pad colours (0 the colour that is left)
.equ MX_METER, -0x1C           ; 4 bytes, the colours of the meter (STILL, LOW, MID, LOUD), 0 the firmware's
.equ MX_SAVE_ON, -0x18         ; byte, the backlight pins that light in power save
.equ MX_PHASE, -0x1D           ; byte, the hue of METER STILL RAINBOW, three steps every 40 ms
.equ MX_LOUD_PHASE, -0x17      ; 2 bytes (low, high), the hue of METER LOUD RAINBOW in 1/256 steps, a round a bar at the tempo
.equ METER_OFF, 9              ; METER STILL only: the still meter stays dark (bit 1 of byte 5 of the settings file)
.equ METER_RAINBOW, 8          ; METER STILL and LOUD: the colours turn round the wheel (STILL bit 30 of the settings flags, LOUD bit 0 of byte 5)
.equ MX_SAVE_CLR, -0x14        ; 4 bytes, as M_BL_CLR for power save; behind them MX_CUT_PART, M_IS_K and M_UE, -0x0F to -0x0D and -0x08 to -0x05 are free
.equ MX_FLAGS2, -0x15          ; byte, byte 7 of a version 4 settings file (FLAGS2_*), 0 without one
.equ FLAGS2_LOAD_METER, 1      ; LOAD METER on (CUSTOMIZATION)
.equ FLAGS2_IDLE_OFF, 2        ; IDLE POWER SAVE OFF in the file (POWER SAVE); clear is ON or BATTERY ONLY; in RAM M_IDLE holds the page and this bit stays clear
.equ FLAGS2_GLIDE_CHAIN, 4     ; GLIDE CHAIN on (FEATURES, script_glide.s)
.equ FLAGS2_GLIDE_SWITCH, 8    ; GLIDE SWITCH on (FEATURES, script_glide.s)
.equ FLAGS2_GLIDE, 12
.equ FLAGS2_BATT_OFF, 16       ; BATTERY % off (DISPLAY, script_battery.s); clear is on, the default, so a file with the default stays version 3
.equ FLAGS2_TUBE_SHIFT, 5     ; bits 5 to 7: TUBE (FEATURES, script_tube.s), 0 OFF (Korg's clipper), 1 to 7 ON at TUBE DRIVE 1 to 7
.equ FLAGS2_TUBE, 0xE0
.equ FLAGS2_KNOWN, 0xFF        ; the bits this firmware keeps: 0 to 4 and FLAGS2_TUBE; a bit a newer one set is dropped at the next save
.equ M_PC, 0x158              ; a word between where the two settings buffers were up to 1.3.7 (now at MENU_FILE_A, MENU_FILE_B)
.equ PS_SETTING, 0xC0180F10
.equ M_IS_STEP, 0xDC          ; byte: IMPORT SAMPLE (kind 68, the blue): 0 the browser of the .wav files, 1 the [User] number the file goes to
.equ M_IS_K, -0x0C            ; 2 bytes: that number, 1 to US_NUMBERS
.equ M_UE, -0x0A             ; 2 bytes: SAMPLE EDIT (kind 69, the blue): the [User] sample it edits, UE_DIRTY set while a point or TUNE changed since the file has it
.equ M_BRW_WAV, 0xDE          ; byte: 1 while SPLASH IMPORT's browser lists the .wav files of IMPORT SAMPLE (menu_brw_mode)
.equ UE_DIRTY, 0x8000
.equ US_NUMBERS, 499          ; [User] 1 to 499, the slots 501 to 999 of the sample file (tools/patch/user_samples.py USER_NUMBERS)
.equ US_MAGIC, 0x53554C42     ; "BLUS" behind the three branches at US_API
.equ M_SPLASH_SEL, 0x100      ; the page SPLASH IMPORT: the place of the .bmp file it shows among those in KORG/blechtribe/Media
.equ M_SPLASH_OPEN, 0x10E     ; byte: 1 while SPLASH IMPORT shows the browser of the .bmp files (ENTER opened it), 0 "press [ Enter ]"
.equ M_TM, 0x15C              ; the other word of that gap: the page TAP MOTION, 1 on (the default), 0 off, 2 once
.equ TM_SETTING, 0xC0188F00   ; the setting word of the patch tap-motion: never written (FFFFFFFF) or 1 is on, 0 is off, 2 is once
.equ M_NA, 0xFC               ; the page NOTE ASSIST, 1 on (the default), 0 off
.equ NA_SETTING, 0xC0189F00   ; the setting word of the patch note-assistant: never written (FFFFFFFF) or 1 is on, 0 is off
.equ TS_SETTING, 0xC01E0C0C   ; the setting word of the patch touch-sync, which the page TOUCH BPM SYNC shows: 1 to TS_GRIDS, else off
.equ TS_GRIDS, 6              ; 1/1, 1/2, 1/4, 1/8, 1/12, 1/16
.equ M_BRW_ROWS, 0x118        ; the list of the plugins and SPLASH IMPORT as the firmware's file browser (menu_brw_fill), in the gap of the
                              ; old settings buffers (KEY PADS has 0x108 to 0x113): the three rows shown, BRW_ROW bytes each, the icon byte
                              ; and the name as shown, zero ended
.equ M_BRW_N, 0x148           ; its rows, 0 for none
.equ M_BRW_SEL, 0x14C         ; the row the cursor is on
.equ M_BRW_TOP, 0x150         ; the row shown first
.equ M_BRW_ON, 0x154          ; byte: 0 no browser, 1 the browser with its rows, 2 the browser of an empty folder
.equ M_SPLASH_CACHE, 0x155    ; byte: 1 while LIST_TITLES holds the .bmp names of SPLASH IMPORT and M_BRW_N their number (splash_cache)
.equ M_BRW_VT, 0x160          ; the class of the browser's widget: the firmware's EDIT widget class with our draw slot, BRW_VT_WORDS words
.equ M_BRW_NOTE, 0x190        ; 32 bytes: the line under the rows in the small font, empty for none
.equ BRW_ROW, 16
.equ BRW_VT_WORDS, 12
.equ BRW_GLYPH, 0x3F          ; the icon byte: the firmware's glyph (8 its file icon), 0 for none,
.equ BRW_NOEXT, 0x40          ; the name without its extension,
.equ BRW_HOLLOW, 0x80         ; the page icon without its lines (a plugin that is not running)
.equ BRW_FILE, 8
.equ BRW_FOLDER, 9            ; the firmware's folder icon (one pixel lower than the file icon) and its Upper Folder icon
.equ BRW_UPPER, 7
.equ TITLE_FOLDER, 0x80       ; in the last byte of an entry of LIST_TITLES (IMPORT SAMPLE): the name is a folder's,
.equ TITLE_UPPER, 0x40        ; or Upper Folder; the low six bits are the length
.equ WAV_FILE, 0x80           ; IMPORT SAMPLE's browser (US_API +20): its folder at +0, the path of the entry taken at +WAV_FILE
.equ WAV_DIR_MAX, 95          ; a folder is opened only up to this length, so a name of 31 behind it still fits WAV_FILE
.equ BRW_NOTE_Y, 54
.equ M_KP, 0x104              ; the page KEY PADS, 1 on (the default), 0 off (script_shortcuts.s reads it); bit 4 of byte 5 of the settings file is OFF
.equ M_FT, 0x1C0              ; the page FILTER TOGGLE, 1 on (the default), 0 off (script_shortcuts.s reads it); bit 5 of byte 5 of the settings file is OFF
.equ M_SNAP, 0x1F8            ; AUTO SAVE: the checksum of the settings (menu_settings_crc) when the BLECH screen was entered or last written
.equ M_AS, 0x1FC              ; the page AUTO SAVE, 1 on (the default), 0 off; bit 7 of byte 5 of the settings file is OFF
.equ GLOBAL_LIVE, 0xC033E6A0  ; -> the Global object, the 0x100 bytes of the Global values at +4
.equ GLOBAL_SAVED, 0xC08A2940 ; the firmware's copy of the Global values as the flash holds them (after the start and after each save)
.equ POST_COMMAND, 0xC002D5D8 ; (command, 0, 0): posts to the firmware's command task; 0xB is the Global save WRITE posts on GLOBAL PARAMETERS
.equ GPIO_BASE, 0x01E26000
.equ GPIO_WRITE, 0xC0016BB4
.equ GPIO_IN67, 0x01E26098    ; GPIO IN_DATA67; bit 31 (GPIO 7.15) is low while the power key is held
.equ OS_WAIT, 0xC0000B78      ; (ms): the operating system's sleep
.equ POWER_HOLD_STEP_MS, 50   ; the power key during the start: read every 50 ms,
.equ POWER_HOLD_STEPS, 100    ; held for 100 reads (5 s) switches off
.equ BL_DIM_FLAG, 0xC00F9310
.equ M_INV, 0x1B8
.equ M_INV_HW, 0x1BC
.equ M_CARD, 0x1B0            ; menu_card_watch: frames in a row the card switch showed a card, CARD_DONE once its settings are read
.equ CARD_SETTLE, 8           ; 8 frames of 40 ms: out this long, a read card counts as pulled
.equ CARD_SETTLE_IN, 15       ; 15 frames of 40 ms: a card that is still going in is not read (its detect switch bounced 0.5 s after the
                              ; first contact on the device, and the card init 0.3 s after it failed: docs/messungen/2026-11-15-karte-stecken-prellen.md)
.equ CARD_DONE, 0xFF
.equ CARD_GONE, 0x80          ; CARD_GONE + n: the card read (CARD_DONE) has been out for n frames; out for CARD_SETTLE frames it is pulled
.equ CARD_PULL, 0xFD          ; menu_settings_load from menu_card_watch for a pulled card: the copy in the flash, no card read
.equ CARD_WAIT, 0x100        ; CARD_WAIT and above: a card in whose mount Korg's SD init locked out, read again at this OS tick (the bit set)
.equ CARD_RETRY_MS, 2000      ; the wait before that read; in OS ticks, not frames: the frames the locked out read held up run right after it
.equ MENU_TICKS, 0xC06A292C   ; the OS tick count, one per millisecond (script_hw.s:OS_TICKS)
.equ CARD_STUCK, 0xFC         ; the read again was locked out too: nothing more until the card is pulled
.equ CARD_INIT_MS, 2000       ; acmd41_round_hook: a card still busy this long after the first ACMD41 locks out (SD spec: ready within 1 s)
.equ M_SD_T0, 0xD4            ; acmd41_round_hook: the OS tick of the first ACMD41 round of the init running
.equ SD_INIT_LOCK, 0xC031BEEC ; Korg's SD driver: 1 once its ACMD41 loop ran out of rounds; every init after it fails at once ("No Card."), only a card
                              ; interrupt clears it, and none comes without an init (docs/messungen/2026-11-14-karte-init-sperre.md)
.equ SD_INPUT, 0x01E26070     ; GPIO IN_DATA45: bit 1 (GPIO 4.1) is low while a card is in (tools/patch/card_gate.py)
.equ SD_DETECT, 2
.equ MMC_CTL, 0x01C40000      ; MMC0 control: bit 2 WIDTH (4-bit bus)
.equ MMC_CLK, 0x01C40004      ; MMC0 clock: bit 9 DIV4, bit 8 on, bits 0-7 CLKRT; 150 MHz / ((DIV4 ? 4 : 2) * (CLKRT + 1))
.equ MMC_CLK_IDENT, 0x25D     ; 0.4 MHz, the identification clock Korg sets once at power-on, before the first card init
; The settings in the flash, the main store, with a card as well (menu_flash_read, menu_flash_save; written when the BLECH screen is left, autosave_leave): the record of
; settings.a.bin (version 3 or 4), behind it the word FLASH_TAG << 16 | generation and the CRC-32 of record and word, in one of two 4 KiB
; sectors by the parity of the generation (odd FLASH_SET_A, even FLASH_SET_B), so a torn write leaves the other copy whole.
; Both sectors have no writer in the firmware and lie outside every range an update writes (docs/messungen/2026-11-13-einstellungen-flash.md).
.equ M_FL, 0x114              ; bits 0 to 15 the generation of the newest copy in the flash, bit 16 FL_HOLD
.equ M_FL_CRC, 0x1B4          ; menu_settings_crc of what the flash holds (of the defaults at a start without a copy)
.equ FL_HOLD, 0x10000         ; the settings came from a card: the flash keeps its own until a save (menu_settings_save_card) or MENU on SAVE TO FLASH?
.equ FL_ASK, 0x20000          ; the question "SAVE TO FLASH?" of a card put in after the start is on the display (menu_ask_frame)
.equ FL_SAVE, 0x40000         ; MENU answered the question and the flash write failed: menu_ask_frame writes again every CARD_RETRY_MS
.equ M_FL_RETRY, 0xD8         ; FL_SAVE: the OS tick of the next try
; TUBE: the patch tube-curve (tools/patch/tube_curve.py) puts a tube curve in place of Korg's clipper on the master output; its routine
; reads the parameter block TUBE_PARAM, which tube_tick writes over the host port (HW_DSP_WRITE). The patch is there when the caller's
; P0.L in the DSP boot stream in RAM (TUBE_MARK) holds the routine's address (TUBE_MARK_ON); both are per build (script_hooks.py)
.equ M_TUBE_DRIVE, 0x1C5      ; byte: TUBE DRIVE 1 to 7, also while TUBE is OFF; 0 before a file with TUBE ON was read: TUBE_DEFAULT
.equ M_TUBE_SENT, 0x1C6       ; byte: the TUBE field the DSP holds plus TUBE ASYM times 8 (0 OFF: the boot stream leaves the block zero)
.equ LED_DIM_TOP, 5            ; LED DIMMING: the brightest stage of the page (led_dim_code has one byte per stage 0 to 5)
.equ M_TUBE_ASYM, 0x1C7       ; byte: TUBE ASYM 0 to 7 xor TUBE_ASYM_DEFAULT, as bits 5 to 7 of byte 4 of a version 5 settings file hold it (0 without one: the default)
.equ TUBE_DEFAULT, 5
.equ TUBE_ASYM_DEFAULT, 4    ; the TUBE ASYM a file without the field has; the field holds TUBE ASYM xor this, so the default writes no version 5
.equ TUBE_PARAM, 0xFF803FD8   ; the 10 words the ARM writes (tools/dsp/tube_model.py PARAM): gp, then a TUBE DRIVE row of tube_rows
.equ TUBE_ASYM_SHIFT, 5       ; byte 4 of a version 5 settings file: bits 0 to 4 the version, bits 5 to 7 TUBE ASYM
.equ M_IDLE, 0x156           ; byte: the page IDLE SAVE, IDLE_OFF, IDLE_ON or IDLE_BATT (the default without a settings file); script_idle.s reads it
.equ IDLE_OFF, 0
.equ IDLE_ON, 1
.equ IDLE_BATT, 2
.equ IDLE_BATT_BIT, 0x80      ; byte 6 of a version 6 settings file: bit 7 IDLE SAVE BATTERY ONLY (the count is bits 0 to 6, at most 64)
.equ M_FL_KEY, 0x157          ; byte: the key that answered the question, set by menu_ask_input: 1 EXIT, 2 MENU
.equ FLASH_SET_A, 0x7FD000
.equ FLASH_SET_B, 0x7FE000
.equ FLASH_SET_LEN, 0x120     ; SETTINGS_MAX and the 8 bytes behind it, the size of MENU_FILE_A
.equ FLASH_TAG, 0x4C46        ; "FL"
.equ LCD_PAGE_HOOK_BACK, 0xC00161A8
.equ LCD_SEND, 0xC00160C4
.equ MENU_MAX_TRUST, 64        ; the checksum list at MENU_TRUST (tools/patch/script_hooks.py:SETTINGS_RAM), 16 up to 1.3.7
.equ MENU_MAX_TRUST_V2, 16     ; the most a file of version 1 or 2 holds
.equ M_TITLE, 0x40
.equ M_VALUE, 0x60
.equ M_LINE3, 0x80
.equ SETTINGS_MAGIC, 0x54455347
.equ SETTINGS_SIZE, 24
.equ SETTINGS_SIZE_V1, 20
.equ SETTINGS_MAX, 24+4*MENU_MAX_TRUST    ; the size of each settings buffer, MENU_FILE_A and MENU_FILE_B
.equ SETTINGS_VERSION, 7      ; the newest version known, a newer one is read as this one with USB AUDIO off; 7 written only with USB AUDIO on, else 6 with IDLE SAVE BATTERY ONLY, else 5 when TUBE ASYM is not its default, else 4 when byte 7 is not 0, else 3 (a BLECH up to 1.4.6 reads that)
.equ M_STATE_WORDS, 128
.equ SWITCH_SCREEN, 0xC0083D28
.equ PC_CODE, 0xC018B000        ; the patch pad-colors (tools/patch/pad_colors.py), FF where the set does not have it; its entries:
                                ; +0 (look word) takes the colours from it, +4 -> its bits for them, +8 (kind, steps) the next colour,
                                ; +12 (kind) -> title, r1 = value text; each sends the pads again where the colours change
; INIT PATTERN: the patch init-pattern (tools/patch/init_pattern.py), FF where the set does not have it; the page writes Global byte 247
.equ INIT_CODE, 0xC014FD00
.equ GLOBALS_PTR, 0xC0691324
.equ IP_SLOT, 247
; LAST PATTERN: the patch last-pattern (tools/patch/last_pattern.py), FF where the set does not have it; the page writes its setting word
.equ LP_CODE, 0xC014FE00
.equ LP_SETTING, 0xC014FEFC     ; FFFFFFFF (never written) or 1 is on, 0 is off; bit 3 of byte 5 of the settings file is OFF
; STEREO 1 PAD: the patch stereo-pad (tools/patch/stereo_pad.py), FF where the set does not have it; the page writes its setting word
.equ SP_CODE, 0xC014FF00
.equ SP_SETTING, 0xC014FFFC     ; FFFFFFFF (never written) or 1 is on, 0 is off; bit 2 of byte 5 of the settings file is OFF
.equ VERSION_TEXT, 0xC014FCF0   ; the patch blech-version (tools/patch/blech_version.mjs): "BLECH 1.3.7", NUL padded, FF where the set does not have it
.equ MEDIA_CODE, 0xC01AD000    ; the loading animation's card entries (tools/patch/load_bar.py media_entry), FF where the set has no loading animation:
.equ MEDIA_GET, MEDIA_CODE + 4  ; -> byte 14 of Media/loading.blla as the start read it, -1 without a valid file
.equ MEDIA_SET, MEDIA_CODE + 8  ; (byte 14, FatFs file, &written) -> 0 written, -1 no file at the start, else FatFs's code
.equ LB_INPUT, MEDIA_CODE + 12 ; (panel message) -> 1 when the loading animation takes it (load_bar.py lb_input)
; DEV MODE (kind 56): the word DEV_FLAG (build profile, 0 where the build has no page) holds DEV_MAGIC while it is on; BLECH's
; SysEx code then lets a WRITE into the firmware image pass (tools/patch/blech_sysex.py). The image has FF there, so every start
; begins with it off; nothing saves it.
.equ DEV_MAGIC, 0x4D564544      ; "DEVM"
.equ SPLASH_IMPORT, 0xC01A2500 ; the splash editor's entries (tools/patch/splash_editor.py), FF where the build has no editor
.equ SPLASH_DRAW, 0xC01A2504
.equ SPLASH_RESET, 0xC01A2508
.equ M_LEVEL, 0xE0
.equ M_GROUP, 0xE4
.equ M_RAW, 0xE8
.equ M_TOP, 0xEC
.equ M_TABW, 0xF0
.equ M_DESC_TOP, 0xF4           ; DESCRIPTION with the description read (M_LISTED 2): the first line of it on the screen
.equ M_DESC_N, 0xF8             ; byte: the lines of that description
.equ M_DESC_ON, 0xF9            ; byte: 1 while the picture of the description is on the display (script_display_blit copies it)
.equ M_CAL_ON, 0xFA             ; byte: 1 while the calibration picture is on the display (script_calibrate.s)
.equ M_PSEL, 0xFB               ; byte: the plugin SELECT PLUGIN chose (level 5), counted as menu_entry counts
.equ BLOCK_DELETED_HI, 0x80     ; bit 15 of a block's header flags, set in RAM by DELETE PLUGIN: the lists and EXPORT leave the block out
.equ DESC_ROWS, 5
.equ FS_OPENDIR, 0xC009E660
.equ FS_READDIR, 0xC009E740
.equ FS_CLOSEDIR, 0xC009E728
.equ FV_CSIZE, 0x02             ; FatFs layout, the same in all three firmwares (f_open, f_read, f_readdir, dir_next): sectors of a cluster (byte),
.equ FV_ID, 0x06                ; volume id (half),
.equ FV_SSIZE, 0x0A             ; sector size (half),
.equ FV_WINSECT, 0x30           ; the sector in the volume's window,
.equ FV_WIN, 0x34               ; the window;
.equ FD_INDEX, 0x06             ; folder: index of the next entry (half),
.equ FD_CLUST, 0x0C             ; its cluster,
.equ FD_SECT, 0x10              ; its sector, 0 at the end of the folder;
.equ FF_FLAG, 0x06              ; file: fs 0, id 4 (half), flag (byte, 1 read), error 7 (byte),
.equ FF_FPTR, 0x08              ; read position,
.equ FF_FSIZE, 0x0C             ; size,
.equ FF_SCLUST, 0x10            ; start cluster,
.equ FF_CLUST, 0x14             ; cluster of the read position,
.equ FF_DSECT, 0x18             ; the sector in its buffer, 0 none,
.equ FF_DIR_SECT, 0x1C          ; the sector of its folder entry,
.equ FF_DIR_PTR, 0x20           ; the entry,
.equ FF_BUF, 0x24               ; its sector buffer
.equ LIST_DIR, LIST_WORK      ; the folder object, the file info, the long name and the path of the list live in LIST_WORK
.equ LIST_INFO, LIST_WORK+0x40  ; (tools/patch/script_hooks.py, behind the settings in MORE2), absolute addresses
.equ LIST_LFN, LIST_WORK+0x80
.equ LIST_PATH, LIST_WORK+0xC0
.equ LIST_ORD, LIST_WORK+0x100  ; byte per listed file: its place among the names menu_dir_next passes, in the order of the folder
.equ LIST_MORE, LIST_WORK+0x140 ; byte: 1 when the folder has more plugin files than LIST_MAX (the list says so on a last page); FF until read
.equ LIST_BEFORE_CLUST, LIST_WORK+0x144 ; the folder's cluster and next index before the last f_readdir (menu_dir_next, menu_list_entry)
.equ LIST_BEFORE_INDEX, LIST_WORK+0x148
.equ LIST_WORK_SIZE, 0x14C
.equ LIST_MAX, 64               ; as many as the settings' checksum list holds (MENU_MAX_TRUST)
.equ LIST_ORD_MAX, 255          ; a file behind 255 names that look like plugins is not listed (LIST_MORE)
.equ LIST_TITLES, 0x300         ; in HOOK_CARD: the plugin name in the header of each listed file, 16 bytes each, up to LIST_DESC
.equ LIST_DESC, 0x700           ; the description of the plugin open in the list (DESC_MAX_BYTES and a zero); the list reads headers here
.equ MENU_MAX_SCRIPTS, 40
.equ BLOCK_PROBED, 1
.equ M_LEVEL_BLECHY, 3        ; level 3 of the screen is not a menu: it is the page of Blechy at the end of the ring
.equ M_LEVEL_SYNC, 4          ; level 4: the page SYNC GROUP, between the Pattern menu (behind CHAIN REPEAT) and the Part menu, where the build has sync groups
.equ HAS_SYNC, SYNC_GROUP_AT != 0
.equ M_LEVEL_PLUGIN, 5        ; level 5: MANAGE PLUGINS, one page a plugin (M_PAGE is its place in the list, M_PSEL follows it)
.equ M_LEVEL_PSUB, 6          ; level 6: the pages of one plugin, opened by ENTER on its page of MANAGE PLUGINS: ACTIVE, DESCRIPTION, its own pages, REMOVE
.equ M_LEVEL_GLOBAL, 7        ; level 7: the page PLUGIN RUNTIME, shown as the last page of the firmware's GLOBAL PARAMETERS (screen 9)
.equ M_LEVEL_DU, 8            ; level 8: our pages of DATA UTILITY, shown behind the firmware's last function (screen 15)
.equ M_LEVEL_SE, 9            ; level 9: the page CATEGORY, shown as page 3 of the firmware's SAMPLE EDIT (screen 38), behind RENAME
.equ M_LEVEL_UE, 10           ; level 10: the pages of the blue's SAMPLE EDIT, opened by ENTER on its page of DATA UTILITY
.equ M_LEVEL_RS, 12           ; level 12: the blue's RESAMPLING view, opened by SHIFT + REC (script_resample.s), one page
.equ M_LEVEL_CUT, 13          ; level 13: the pages CUT and CUT BY of the selected part, behind the Part menu's last page (script_cut.s)
.equ UE_PAGES, 10             ; SELECT SAMPLE, START POINT, END POINT, LOOP START, SAMPLE TUNE, PLAY LEVEL, ONE SHOT, REVERSE, DECLICK, DELETE SAMPLE
.equ UE_DELETE, 9             ; the page DELETE SAMPLE: M_STATUS SE_ASK while it asks "Are You Sure ?" (US_SURE, the synth's literal of Korg's text)
.equ UE_DELETED, 0x5B          ; M_STATUS after DELETE SAMPLE: "deleted"
.equ SE_ENTRY, 37             ; SAMPLE EDIT's screen with "press [Enter]", where its EXIT goes
.equ SE_ASK, 0x58             ; M_STATUS on TURN MONO (level 9, script_sample_edit.s): "Are You Sure ?", the next ENTER or WRITE converts
.equ SE_DONE, 0x59            ; M_STATUS on TURN MONO: converted, the page stays until EDIT or EXIT leaves it
.equ SE_PLAYING, 0x5A         ; M_STATUS on TURN MONO: refused while the sequencer runs
.equ CUT_PAGES, 2             ; CUT and CUT BY (level 13)
.equ MENU_RING_TAIL, 1 + HAS_SYNC + CUT_PAGES   ; the page of Blechy, SYNC GROUP, CUT and CUT BY are pages the firmware's ring does not have (BLECH is M_COUNT)
.equ MENU_SYNC_AT, 15         ; the counter's index of SYNC GROUP: behind the 15 pages of the Pattern menu, the Part menu's pages move up by one
.equ MENU_CUT_AT, 23          ; the firmware's index of STEP EDIT, behind the 8 pages of the Part menu: CUT and CUT BY take it and the next, all behind move up by two
.equ MX_CUT_PART, -0x10       ; byte in front of MENU_STATE: the part the page CUT or CUT BY shows (cut_frame redraws when the selected part changes)
.equ GLOBAL_PAGES, 20         ; the pages of GLOBAL PARAMETERS (screen 9) and its counter "n/20"; PLUGIN RUNTIME is one more
.equ GLOBAL_PARAM, 0xC0691240 ; -> the Global parameter object; 0xC007B084(object, page) sets the page screen 9 opens on
.equ DU_LAST_AT, 0xC0691228   ; the function DATA UTILITY's list (screen 15) opens on
.equ PATTERN_PAGE_OBJ, 0xC0691260   ; -> the object that keeps the Pattern menu's page, 0xC007D3C0(object, page) sets it
.equ PART_PAGE_OBJ, 0xC03487E4      ; -> the object that keeps the Part menu's page (0 before the Part menu was built), 0xC007BFD0(object, page)

; ---- start: arm the menu (called from the card hook wrapper, registers saved there)
menu_arm:
    push {r4, lr}
    ldr r4, =MENU_STATE
    ldr r0, =PANEL
    ldr r0, [r0]
    cmp r0, #0
    beq menu_arm_out
    cmn r0, #1
    beq menu_arm_out
    ldr r1, [r0, #0x18]
    tst r1, #KILL_MASK
    bne menu_arm_out
    ldrb r1, [r0, #0x22]
    cmp r1, #0
    bne menu_arm_out
    mov r0, r4
    mov r1, #0
    mov r2, #M_STATE_WORDS
menu_arm_zero:
    str r1, [r0], #4
    subs r2, r2, #1
    bne menu_arm_zero
    ldr r0, =EGG_WORK           ; the egg's 20 bytes (script_egg.s), FF in the reserve before
    str r1, [r0]
    str r1, [r0, #4]
    str r1, [r0, #8]
    str r1, [r0, #12]
    str r1, [r0, #16]
    ldr r0, =USB_AUDIO
    str r1, [r0, #UA_SET]
    ldr r0, =TS_SETTING
    str r1, [r0]
    mov r0, #1
    str r0, [r4, #M_COUNT]
    ldr r1, =LOAD_METER         ; LOAD METER measures from now on (script_load_meter.s:LM_ARMED), not with EXIT held at power-on
    str r0, [r1, #LM_ARMED]
    ldr r1, =IDLE               ; IDLE POWER SAVE counts from now on (script_idle.s): stage 0, all kept, nothing swallowed or down, no knob
    ldr r2, =IDLE_TICKS         ; seen yet; with EXIT held at power-on it stays FF and nothing of it runs
    ldr r2, [r2]
    str r2, [r1, #IS_LAST]
    ldr r2, =IS_FRESH
    str r2, [r1, #IS_STAGE]
    mov r2, #0
    str r2, [r1, #IS_KEYS]
    str r2, [r1, #IS_KEYS+4]
    str r2, [r1, #IS_PADS]
    str r2, [r1, #IS_DOWN_KEYS]
    str r2, [r1, #IS_DOWN_KEYS+4]
    str r2, [r1, #IS_DOWN_PADS]
    mvn r2, #0
    str r2, [r1, #IS_KNOBS]
    str r2, [r1, #IS_KNOBS+4]
    str r2, [r1, #IS_KNOBS+8]
    str r2, [r1, #IS_KNOBS+12]
    str r2, [r1, #IS_KNOBS+16]
    mov r0, #1
    str r0, [r4, #M_SET_RUN]
    str r0, [r4, #M_SET_MFX]
    str r0, [r4, #M_EFF_RUN]
    str r0, [r4, #M_EFF_MFX]
    str r0, [r4, #M_PC]
    str r0, [r4, #M_TM]
    str r0, [r4, #M_NA]
    str r0, [r4, #M_KP]
    str r0, [r4, #M_FT]
    str r0, [r4, #M_AS]
    str r0, [r4, #M_INV]        ; DISPLAY INVERT is ON without a settings file: a light trail on dark smears less
    mov r0, #IDLE_BATT          ; IDLE SAVE is BATTERY ONLY without a settings file; a file from before keeps ON or OFF
    strb r0, [r4, #M_IDLE]
    mvn r0, #0
    str r0, [r4, #M_INV_HW]     ; -1 until the settings are read: a page written while the card is read sends no polarity (menu_arm_load sets 0)
    mov r0, #0x38
    str r0, [r4, #M_BL_ON]
    sub r0, r4, #0x20
    mov r1, #0
    mov r2, #8
menu_arm_extra:
    str r1, [r0], #4
    subs r2, r2, #1
    bne menu_arm_extra
    mov r0, #15
    strb r0, [r4, #MX_INTENS]
    mov r0, #1
    str r0, [r4, #M_ON]
menu_arm_out:
    pop {r4, pc}
.pool
menu_arm_end:

; Arms the menu and reads the settings once. A subsequent startup call leaves an armed menu intact.
menu_arm_load:
    push {lr}
    bl lang_arm
    ldr r0, =MENU_STATE
    ldr r0, [r0, #M_ON]
    cmp r0, #1
    popeq {pc}
    bl menu_arm
    bl menu_settings_load
    bl ua_start
    ldr r0, =MENU_STATE
    mov r1, #0
    str r1, [r0, #M_INV_HW]     ; the display shows normal: the next page write sends 0xA7 when the settings want it inverted
    ldr r2, =SD_INPUT
    ldr r2, [r2]
    tst r2, #SD_DETECT
    movne r1, #0                ; no card at the start: menu_card_watch reads the first one put in, as a swapped card
    bne arm_card_store
    ldr r2, =SD_INIT_LOCK       ; a card in now is read; menu_card_watch reads the next one after it is pulled, and reads once
    ldr r2, [r2]                ; more one the start's init locked out (a card still busy at power-on)
    cmp r2, #0
    moveq r1, #CARD_DONE
    beq arm_card_store
    ldr r1, =MENU_TICKS
    ldr r1, [r1]
    add r1, r1, #CARD_RETRY_MS
    orr r1, r1, #CARD_WAIT
arm_card_store:
    str r1, [r0, #M_CARD]
    bl objects_repair
    pop {pc}
.pool
menu_arm_load_end:

; ---- another card for the one pulled (#479), or the first after a start without one: its settings file is read as at the start, so every
; setting and the look (backlight, bottom LEDs, pad colours, display polarity) switch at once. The card switch (GPIO 4.1, as
; tools/patch/card_gate.py reads it) must show the card for CARD_SETTLE_IN frames in a row first. What this power-on runs with stays:
; the plugin runtime and MFX 2 (M_EFF_RUN, M_EFF_MFX) take a new value only at the next start, as after a change on their pages.
; A card without a valid settings file changes nothing (menu_load_none). Settings from a card stay out of the flash until a save (FL_HOLD) and
; the display asks "SAVE TO FLASH?" (menu_ask_frame): MENU writes them, EXIT keeps them for this power-on only. Before the card is
; read, the settings that ran without a card go to the flash when it does not hold them yet (menu_flash_sync). A card whose settings
; are held and that is out for CARD_SETTLE frames brings back the copy in the flash (CARD_PULL), what ran before the card came.
; Each read clears the lock of Korg's SD init (SD_INIT_LOCK) first. A card whose read locked it again (a card that stayed busy) is
; read once more after CARD_RETRY_MS, which mounts it; locked again, it stays CARD_STUCK until it is pulled.
; While no card is in, the MMC controller is set back to the identification clock of the power-on (MMC_CLK_IDENT).
; Called from the frame hook past the first main screen (UI task, where WRITE reads and
; writes the card as well). Clobbers r0 to r3 and r12.
menu_card_watch:
    push {r4-r8, lr}
    mov r8, #0                  ; r8 = 1: the read again of a locked out card
    ldr r4, =MENU_STATE
    ldr r0, [r4, #M_ON]
    cmp r0, #1
    bne card_watch_out
    ldr r0, =SD_INPUT
    ldr r0, [r0]
    tst r0, #SD_DETECT
    bne card_watch_gone
    ldr r0, [r4, #M_CARD]
    cmp r0, #CARD_DONE
    beq card_watch_locked
    cmp r0, #CARD_STUCK
    beq card_watch_out
    cmp r0, #CARD_WAIT
    bhs card_watch_wait
    cmp r0, #CARD_GONE          ; back before it counted as pulled: the same card, nothing changes
    movhs r0, #CARD_DONE
    bhs card_watch_store
    add r0, r0, #1
    cmp r0, #CARD_SETTLE_IN
    blo card_watch_store
card_watch_settled:
    ldr r0, =SD_INIT_LOCK       ; a card put in gets an init of its own, also after the one before it was locked out
    mov r1, #0
    str r1, [r0]
    mov r0, #CARD_DONE
    str r0, [r4, #M_CARD]
    bl menu_working             ; the card is mounted and its settings read: Working... while it takes
    mov r7, #0
    ldr r0, [r4, #M_FL]
    bic r0, r0, #FL_SAVE        ; the settings of the card before are not written any more
    str r0, [r4, #M_FL]
    tst r0, #FL_HOLD
    bne card_watch_read
    bl menu_flash_sync          ; the settings without a card are in the flash now, what a pull of this card brings back
    ldr r7, [r4, #M_FL_CRC]
card_watch_read:
    ldr r5, [r4, #M_EFF_RUN]
    ldr r6, [r4, #M_EFF_MFX]
    bl menu_settings_load
    str r5, [r4, #M_EFF_RUN]
    str r6, [r4, #M_EFF_MFX]
    mov r5, r0
    bl menu_working_end
    mov r0, r5
    cmp r8, #0
    beq card_watch_loaded
    ldr r1, =SD_INIT_LOCK
    ldr r1, [r1]
    cmp r1, #0
    movne r1, #CARD_STUCK
    strne r1, [r4, #M_CARD]
card_watch_loaded:
    cmp r0, #0
    beq card_watch_flush
    ldr r1, [r4, #M_FL]
    ldr r0, [r4, #M_FL_CRC]     ; the card's settings
    cmp r7, #0                  ; r7 = 0: they came after another card's, the flash holds neither
    orreq r1, r1, #FL_ASK
    beq card_watch_ask
    cmp r0, r7
    biceq r1, r1, #FL_HOLD      ; the same as the flash holds: nothing to ask
    orrne r1, r1, #FL_ASK
card_watch_ask:
    mov r0, #0
    strb r0, [r4, #M_FL_KEY]
    str r1, [r4, #M_FL]
    b card_watch_flush
card_watch_locked:
    ldr r0, =SD_INIT_LOCK
    ldr r0, [r0]
    cmp r0, #0
    beq card_watch_out
    ldr r0, =MENU_TICKS
    ldr r0, [r0]
    add r0, r0, #CARD_RETRY_MS
    orr r0, r0, #CARD_WAIT
    b card_watch_store
card_watch_wait:
    ldr r1, =MENU_TICKS
    ldr r1, [r1]
    subs r1, r1, r0
    bmi card_watch_out
    mov r8, #1
    b card_watch_settled
card_watch_gone:
    ldr r1, =MMC_CLK            ; Korg's init does not set the clock: the next card would be identified at the 12.5 MHz, 4-bit bus of
    ldr r0, [r1]                ; the card before, which a card may not answer (docs/messungen/2026-11-14-karte-tausch-takt.md)
    ldr r3, =MMC_CLK_IDENT
    bic r2, r0, #0x100
    cmp r2, r3
    beq card_watch_slow
    ldr r12, =MMC_CTL           ; command and data path in reset around the change, as Korg's controller init at power-on does
    ldr r2, [r12]
    orr r2, r2, #3
    str r2, [r12]
    bic r0, r0, #0x100          ; the clock is off while the divider changes, as the TRM asks
    str r0, [r1]
    bic r0, r0, #0x300
    bic r0, r0, #0xFF
    orr r0, r0, r3
    str r0, [r1]
    orr r0, r0, #0x100
    str r0, [r1]
    bic r2, r2, #7              ; out of reset, 1-bit bus
    str r2, [r12]
card_watch_slow:
    ldr r0, [r4, #M_CARD]
    cmp r0, #CARD_STUCK         ; read (CARD_DONE), locked out (CARD_STUCK) or waiting for the read again (CARD_WAIT)
    movhs r0, #CARD_GONE
    cmp r0, #CARD_GONE
    movlo r0, #0
    blo card_watch_store
    add r0, r0, #1
    cmp r0, #CARD_GONE + CARD_SETTLE
    blo card_watch_store
    mov r0, #0
    str r0, [r4, #M_CARD]
    ldr r0, [r4, #M_FL]
    tst r0, #FL_ASK             ; the question goes with the card
    bic r1, r0, #FL_ASK
    str r1, [r4, #M_FL]
    ldrne r1, =SCREEN_MANAGER
    ldrne r1, [r1]
    movne r2, #1
    strbne r2, [r1, #UI_REDRAW_AT]
    tst r0, #FL_HOLD
    beq card_watch_out
    tst r0, #FL_SAVE            ; MENU said save: what runs stays and goes to the flash, not the older copy there
    bne card_watch_out
    mov r0, #CARD_PULL
    str r0, [r4, #M_CARD]
    ldr r5, [r4, #M_EFF_RUN]
    ldr r6, [r4, #M_EFF_MFX]
    bl menu_settings_load       ; the copy in the flash; without one what runs stays and stays held
    str r5, [r4, #M_EFF_RUN]
    str r6, [r4, #M_EFF_MFX]
    mov r0, #0
    str r0, [r4, #M_CARD]
card_watch_flush:
    ldr r12, =LCD_FLUSH_ALL     ; the blue writes a page only where it differs from the one last sent: all eight now, which sends
    cmp r12, #0                 ; the new polarity (0 on the Sampler, its screen writes pages anyway)
    beq card_watch_out
    ldr r0, =MG_LCD
    mov r1, #1
    blx r12
    b card_watch_out
card_watch_store:
    str r0, [r4, #M_CARD]
card_watch_out:
    pop {r4-r8, pc}
.pool

; Korg's ACMD41 loop (0xC001AE80, in every card init) at its call that checks the card is still in, once a round. A card that stays
; busy held the task doing the init (the UI task when the menu reads) for all 50000 rounds, half a minute and more on the device
; (docs/messungen/2026-11-15-karte-tausch-haenger.md); after CARD_INIT_MS it takes Korg's own path for the last round instead:
; -13 and SD_INIT_LOCK. Clobbers r0 to r3, r12 and lr, as the call does.
; Korg sends CMD8 once and drops its answer; an SDHC card that missed it (lost or garbled while the card goes in, seen on the
; device: docs/messungen/2026-11-22-karte-cmd8-verloren.md) stays busy on ACMD41 for good. Every SD_RESTART busy rounds the
; init starts over with CMD0, CMD8 and a zero OCR as Korg's own setup does, also at the start; after SD_GIVE_UP rounds it
; takes the out-of-rounds path.
; Korg's ACMD41 (0xC001BE34) keeps the answer registers as the OCR even when the command failed: they still hold CMD55's R1
; (0x00800120 seen on the device), and the next ACMD41 sends that as its voltage window. A window with none of the card's
; voltages sends the card to the inactive state (SD spec 4.2.3), out of which only a power cycle brings it; the slot stays powered
; while the device is off (Korg's card power calls 0xC001CA98 and 0xC001CAC0 are empty), so only pulling the card helps. After a
; failed round the OCR goes back to 0: the next ACMD41 asks with an empty window, as Korg's first does.
.equ SD_RESTART, 500
.equ SD_GIVE_UP, 4000
.equ SD_OCR, 0xC031BEA4
acmd41_round_hook:
    ldr r0, [fp, #-8]           ; what this round's ACMD41 returned, 0 when it went through
    cmp r0, #0
    ldrne r0, =SD_OCR
    movne r1, #0
    strne r1, [r0]
    ldr r0, [fp, #-0xc]         ; the round, counted from 1
    ldr r1, =SD_GIVE_UP
    cmp r0, r1
    ldrhs pc, =0xC001AEA4
    mov r2, #SD_RESTART
acmd41_restart_at:
    cmp r0, r2
    beq acmd41_restart
    add r2, r2, #SD_RESTART
    cmp r2, r1
    blo acmd41_restart_at
    b acmd41_timed
acmd41_restart:
    ldr r12, =0xC001BDE4        ; CMD0
    blx r12
    ldr r0, =0x1AA
    ldr r12, =0xC001C710        ; CMD8
    blx r12
    mov r0, #10
    ldr r12, =0xC001CC28        ; Korg's delay behind CMD8
    blx r12
    ldr r0, =SD_OCR
    mov r1, #0
    str r1, [r0]
acmd41_timed:
    ldr r3, =MENU_STATE
    ldr r2, [r3, #M_ON]
    cmp r2, #1
    bne acmd41_round
    ldr r1, =MENU_TICKS
    ldr r1, [r1]
    ldr r0, [fp, #-0xc]         ; the round, counted from 1
    cmp r0, #1
    streq r1, [r3, #M_SD_T0]
    beq acmd41_round
    ldr r0, [r3, #M_SD_T0]
    sub r1, r1, r0
    cmp r1, #CARD_INIT_MS
    ldrhs pc, =0xC001AEA4
acmd41_round:
    ldr r12, =0xC001CAE8
    blx r12
    ldr pc, =0xC001AEB8
.pool

; ---- settings file: settings.a.bin and settings.b.bin alternate, the newer valid one is read.
; magic, version u16 (1 to 7), count u16 (version 4 to 7: byte 6 alone, version 6 and 7 with bit 7 IDLE SAVE BATTERY ONLY, byte 7 the second flag byte FLAGS2_*; the checksums of the foreign scripts the user allowed), generation u32, flags u32 (bit 0 scripts,
; bit 1 MFX 2, bit 2 the pattern confirmation is OFF, bit 3 TAP MOTION is OFF, bit 5 TAP MOTION is ONCE (only when bit 3 is clear), bit 4 NOTE ASSIST is OFF: a file without the bit, or no file, means ON; byte 5: bit 0 METER LOUD RAINBOW, bit 1 METER STILL OFF, bit 2 STEREO 1 PAD OFF, bit 3 LAST PATTERN OFF, bit 4 KEY PADS OFF, bit 5 FILTER TOGGLE OFF, bit 6 KNOB LEDS OFF (it was HT OSC OFF on develop for half a day before 1.4.5, no release wrote it), bit 7 AUTO SAVE OFF), version 2 to 4 only: look u32 (bits 0 to 1 bottom LED mode 0 METER 1 COLOR 2 OFF, bits 4 to 15 LED red, green, blue
; level 0 to 15 each, all zero means the stock colours, bits 16 to 27 backlight red, green, blue level 0 to 15 each, all zero
; means the stock white, bit 28 the display inverted (no file or a version 1 file: inverted), bits 2 to 3 and 29 to 30 the pad colours (tools/patch/pad_colors.py); the pages show an all-zero triple as 15 each: a missing file or a zero word is the stock state, which is what the device shows, full light), count checksums u32, CRC-32 of
; everything before it: version 1 20 to 84 bytes, version 2 24 to 88 bytes (both up to 16 checksums), version 3 24 to 280 bytes (up to
; 64, MENU_MAX_TRUST), version 4 the same as 3, version 5 the same as 4 with TUBE ASYM xor 4 (1 to 7) in bits 5 to 7 of byte 4 (the version is
; bits 0 to 4), version 6 the same as 5 with IDLE SAVE BATTERY ONLY in bit 7 of byte 6, version 7 the same as 6 and USB AUDIO is on,
; versions 8 to 13 the same as 6 with TOUCH BPM SYNC on its steps 1 to 6 (1/1 to 1/16), 14 to 19 these with USB AUDIO on as well (no other
; version has either on). Written as version 8 to 19 with TOUCH BPM SYNC on, else as 7 with USB AUDIO on, else as 6 with BATTERY ONLY, else as
; version 5 while TUBE ASYM is not its default 4, else as version 4 while byte 7 is not 0, else as version 3; versions 1 to 19 are read,
; 20 to 31 (a newer BLECH's) as version 7 with both off: what they have more is ignored, length and CRC have to be right. A
; BLECH up to 1.3.7 does not read version 3, one up to 1.4.6 not version 4, one up to 1.4.7 not version 5, one up to 1.4.8 not versions 6 and 7
; (it takes the other copy or the defaults). IDLE SAVE in a file without the bits of version 6 is ON or OFF: a file from before keeps it.
; Called from the card hook wrapper after menu_arm, before the script loader reads M_EFF_RUN.
menu_settings_load:
    push {r4-r8, lr}
    ldr r4, =MENU_STATE
    ldr r0, [r4, #M_ON]
    cmp r0, #1
    bne menu_load_out
    ldr r5, =HOOK_CARD
    add r6, r5, #CARD_FIL
    ldr r0, [r4, #M_CARD]       ; the start: the generation of the flash's copy is known even when the card wins, so a flash write
    cmp r0, #CARD_PULL          ; later overwrites the older copy
    beq menu_load_pulled
    mov r1, #0                  ; r1: the flash's copy read (0 none), r2: the card generation it was written with
    mov r2, #0
    cmp r0, #CARD_DONE
    beq menu_load_cards
    bl menu_flash_read
    movs r1, r0
    ldrne r2, [r0, #8]
menu_load_cards:
    push {r1, r2}
    ldr r0, =settings_path_a
    ldr r1, =MENU_FILE_A
    bl menu_file_read
    mov r7, r0
    ldr r0, =settings_path_b
    ldr r1, =MENU_FILE_B
    bl menu_file_read
    mov r8, r0
    ldr r0, =MENU_FILE_A
    cmp r7, #0
    beq menu_load_b
    mov r7, #1                  ; r7 = 1: the settings come from the card, 0 from the flash
    cmp r8, #0
    beq menu_load_card_pick
    ldr r1, [r0, #8]
    ldr r3, =MENU_FILE_B
    ldr r2, [r3, #8]
    cmp r2, r1
    movhi r0, r3
    b menu_load_card_pick
menu_load_b:
    cmp r8, #0
    addeq sp, sp, #8
    beq menu_load_none
    mov r7, #1
    ldr r0, =MENU_FILE_B
; The card wins at the start, unless its newest file has the card generation the flash's copy was written with: then the card
; is that copy's card, only older (a change while it could not be written: a start without a card, #518), and the flash wins.
; The next save writes the card again (the generation after it). A card written elsewhere has another generation and wins.
menu_load_card_pick:
    pop {r1, r2}
    cmp r1, #0
    beq menu_load_apply
    ldr r3, [r0, #8]
    cmp r3, r2
    bne menu_load_apply
    bl menu_flash_read          ; the flash's copy again (the card's files took its buffers)
    mov r7, #0
menu_load_apply:
    ldr r1, [r0, #8]
    str r1, [r4, #M_GEN]
    ldrb r1, [r0, #4]           ; byte 7 of version 4: the second flag byte; older versions have none
    cmp r1, #4
    ldrbhs r1, [r0, #7]
    movlo r1, #0
    and r1, r1, #FLAGS2_KNOWN
    mov r2, #IDLE_ON            ; IDLE SAVE: OFF is bit 1 of byte 7, BATTERY ONLY bit 7 of byte 6 from version 6, else ON
    ldrb r3, [r0, #4]
    and r3, r3, #0x1F
    push {r0-r2}
    mov r0, r3
    bl menu_version_read
    mov r8, r0                  ; r8 = 1: a newer version than this BLECH writes (menu_load_flash_mark)
    ldr r12, =USB_AUDIO
    str r1, [r12, #UA_SET]      ; ua_start takes it at power-on, a card put in later only changes the page
    ldr r12, =TS_SETTING
    str r2, [r12]
    pop {r0-r2}
    cmp r3, #6
    blo menu_load_idle
    ldrb r3, [r0, #6]
    tst r3, #IDLE_BATT_BIT
    movne r2, #IDLE_BATT
menu_load_idle:
    tst r1, #FLAGS2_IDLE_OFF
    movne r2, #IDLE_OFF
    strb r2, [r4, #M_IDLE]
    bic r1, r1, #FLAGS2_IDLE_OFF  ; in RAM M_IDLE alone says it
    strb r1, [r4, #MX_FLAGS2]
    movs r1, r1, lsr #FLAGS2_TUBE_SHIFT   ; TUBE ON: its TUBE DRIVE; OFF keeps the one of this power-on
    strbne r1, [r4, #M_TUBE_DRIVE]
    ldrb r1, [r0, #4]           ; TUBE ASYM: bits 5 to 7 of byte 4 from version 5 (menu_record_check lets no older version have them)
    mov r1, r1, lsr #TUBE_ASYM_SHIFT
    strb r1, [r4, #M_TUBE_ASYM]
    ldr r1, [r0, #12]
    and r2, r1, #1
    str r2, [r4, #M_SET_RUN]
    str r2, [r4, #M_EFF_RUN]
    mov r2, r1, lsr #1
    and r2, r2, #1
    str r2, [r4, #M_SET_MFX]
    str r2, [r4, #M_EFF_MFX]
    mov r2, r1, lsr #2
    and r2, r2, #1
    eor r2, r2, #1
    str r2, [r4, #M_PC]
    ldr r12, =PS_SETTING
    str r2, [r12]
    ldr r1, [r0, #12]
    mov r2, r1, lsr #3
    and r2, r2, #1
    eor r2, r2, #1
    cmp r2, #0
    tstne r1, #0x20
    movne r2, #2
    str r2, [r4, #M_TM]
    ldr r12, =TM_SETTING
    str r2, [r12]
    mov r2, r1, lsr #4
    and r2, r2, #1
    eor r2, r2, #1
    str r2, [r4, #M_NA]
    ldr r12, =NA_SETTING
    str r2, [r12]
    ldr r12, =LP_CODE
    ldr r12, [r12]
    cmn r12, #1
    beq menu_load_lp_done
    ldrb r2, [r0, #5]           ; bit 3 of byte 5: LAST PATTERN is OFF
    mov r2, r2, lsr #3
    and r2, r2, #1
    eor r2, r2, #1
    ldr r12, =LP_SETTING
    str r2, [r12]
menu_load_lp_done:
    ldr r12, =SP_CODE
    ldr r12, [r12]
    cmn r12, #1
    beq menu_load_sp_done
    ldrb r2, [r0, #5]           ; bit 2 of byte 5: STEREO 1 PAD is OFF
    mov r2, r2, lsr #2
    and r2, r2, #1
    eor r2, r2, #1
    ldr r12, =SP_SETTING
    str r2, [r12]
menu_load_sp_done:
    ldrb r2, [r0, #5]           ; bit 4 of byte 5: KEY PADS is OFF
    mov r2, r2, lsr #4
    and r2, r2, #1
    eor r2, r2, #1
    str r2, [r4, #M_KP]
    ldrb r2, [r0, #5]           ; bit 5 of byte 5: FILTER TOGGLE is OFF
    mov r2, r2, lsr #5
    and r2, r2, #1
    eor r2, r2, #1
    str r2, [r4, #M_FT]
    ldrb r2, [r0, #5]           ; bit 7 of byte 5: AUTO SAVE is OFF
    mov r2, r2, lsr #7
    and r2, r2, #1
    eor r2, r2, #1
    str r2, [r4, #M_AS]
    mov r2, r1, lsr #8          ; bits 8 to 11: 15 - INTENSITY, bits 12 to 15: SAVE LIGHT (0 in an older file: full light, the firmware's dim)
    and r2, r2, #15
    rsb r2, r2, #15
    strb r2, [r4, #MX_INTENS]
    mov r2, r1, lsr #12
    and r2, r2, #15
    strb r2, [r4, #MX_SAVE]
    mov r2, r1, lsr #16         ; bits 16 to 27: the four colours of the meter, 3 bits each, bit 30 STILL is RAINBOW
    sub r12, r4, #-MX_METER
    mov r1, #4
menu_load_meter:
    and r3, r2, #7
    strb r3, [r12], #1
    mov r2, r2, lsr #3
    subs r1, r1, #1
    bne menu_load_meter
    tst r2, #4                  ; bit 30, shifted down with the colours
    movne r3, #METER_RAINBOW
    strbne r3, [r4, #MX_METER]
    ldrb r3, [r0, #5]           ; bit 1 of byte 5: STILL is OFF (a file from before has 0 there)
    tst r3, #2
    movne r2, #METER_OFF
    strbne r2, [r4, #MX_METER]
    ldrb r3, [r0, #5]           ; bit 0 of byte 5: LOUD is RAINBOW
    tst r3, #1
    movne r3, #METER_RAINBOW
    strbne r3, [r4, #MX_METER+3]
    push {r0-r3}                ; bits 28 to 29: OVERLAP of the pad colours (the patch pad-colors keeps it)
    ldr r0, [r0, #12]
    mov r0, r0, lsr #28
    and r0, r0, #3
    mov r1, #16
    bl menu_pc_call
    ldr r0, [sp]                ; LED DIMMING (POWER SAVE): bits 6 and 7 and 31 of these flags, bit 31 of the look word (version 2 to 4)
    ldr r1, [r0, #12]
    ldrb r3, [r0, #4]
    cmp r3, #1
    ldrne r2, [r0, #16]
    moveq r2, #0
    mov r0, r1, lsr #6
    and r0, r0, #3
    tst r1, #0x80000000
    orrne r0, r0, #4
    tst r2, #0x80000000
    orrne r0, r0, #8
    mov r1, #24
    bl menu_pc_call
    ldr r0, [sp]                ; bit 6 of byte 5: KNOB LEDS is OFF (the patch pad-colors keeps it, sends nothing from here)
    ldrb r0, [r0, #5]
    mov r0, r0, lsr #6
    and r0, r0, #1
    mov r2, #0
    ldr r1, [r4, #M_CARD]       ; a card swapped or pulled after the start: the knob LEDs change now, the resend S_PEND leaves for
    cmp r1, #CARD_DONE          ; later waits for a firmware LED message on the main screen
    cmpne r1, #CARD_PULL
    moveq r2, #1
    mov r1, #40
    bl menu_pc_call
    pop {r0-r3}
    ldrb r1, [r0, #6]
    and r1, r1, #0x7F           ; bit 7 of a version 6 file is IDLE SAVE BATTERY ONLY, the count is at most 64
    str r1, [r4, #M_TRUST_N]
    ldr r2, =MENU_TRUST
    ldrb r3, [r0, #4]
    cmp r3, #1
    addeq r0, r0, #16
    beq menu_load_trust
    ldr r3, [r0, #16]
    and r12, r3, #3
    cmp r12, #2
    movhi r12, #0
    str r12, [r4, #M_LED_MODE]
    mov r12, r3, lsr #4
    and r12, r12, #15
    str r12, [r4, #M_LED_R]
    mov r12, r3, lsr #8
    and r12, r12, #15
    str r12, [r4, #M_LED_G]
    mov r12, r3, lsr #12
    and r12, r12, #15
    str r12, [r4, #M_LED_B]
    mov r12, r3, lsr #16
    and r12, r12, #15
    str r12, [r4, #M_BL_R]
    mov r12, r3, lsr #20
    and r12, r12, #15
    str r12, [r4, #M_BL_G]
    mov r12, r3, lsr #24
    and r12, r12, #15
    str r12, [r4, #M_BL_B]
    mov r12, r3, lsr #28
    and r12, r12, #1
    str r12, [r4, #M_INV]
    push {r0-r3}
    mov r0, r3
    mov r1, #0
    bl menu_pc_call
    pop {r0-r3}
    add r0, r0, #20
menu_load_trust:
    cmp r1, #0
    beq menu_load_look
    ldr r3, [r0], #4
    str r3, [r2], #4
    sub r1, r1, #1
    b menu_load_trust
menu_load_look:
    bl menu_look_apply
    ldr r0, [r4, #M_BL_ON]
    bl boot_light_save
    bl menu_orig_snap
    b menu_load_flash_mark
menu_load_none:                 ; no settings file: the copy in the flash, else the stock white, whatever colour the start took from Global byte 250
    ldr r0, [r4, #M_CARD]       ; a card put in later without one (menu_card_watch): what runs stays
    cmp r0, #CARD_DONE
    moveq r0, #0
    beq menu_load_out
    bl menu_flash_read          ; only at the start: a card put in later never brings the flash's copy back
    cmp r0, #0
    movne r7, #0
    bne menu_load_apply
    mov r7, #0
    mov r8, #0
    bl boot_light_settle
    bl menu_orig_snap           ; the defaults are what is stored then
    b menu_load_flash_mark
menu_load_pulled:               ; a held card pulled (menu_card_watch): the copy in the flash again, no card is read
    bl menu_flash_read
    cmp r0, #0
    beq menu_load_out
    mov r7, #0
    b menu_load_apply
menu_load_flash_mark:           ; what runs now is what the flash holds (r7 = 0), or it came from a card and stays out of the flash (r7 = 1)
    bl menu_settings_crc
    cmp r8, #1                  ; the flash's copy has a newer version: another checksum, so the next save writes it as this BLECH does
    cmpeq r7, #0
    mvneq r0, r0
    str r0, [r4, #M_FL_CRC]
    ldr r0, [r4, #M_FL]
    cmp r7, #0
    orrne r0, r0, #FL_HOLD
    str r0, [r4, #M_FL]
    mov r0, #1
menu_load_out:
    pop {r4-r8, pc}
.pool

; Reads both copies of the settings in the flash into MENU_FILE_A and MENU_FILE_B -> r0 = the newer valid one, 0 for none; M_FL
; takes its generation. r5 = card scratch (the checksum), r4 = MENU_STATE. Only at the start (the span of menu_settings_load).
menu_flash_read:
    push {r6-r8, lr}
    bl FLASH_GET
    ldr r1, =MENU_FILE_A
    ldr r2, =FLASH_SET_A
    mov r3, #FLASH_SET_LEN
    bl FLASH_READ
    bl FLASH_GET
    ldr r1, =MENU_FILE_B
    ldr r2, =FLASH_SET_B
    mov r3, #FLASH_SET_LEN
    bl FLASH_READ
    ldr r0, =MENU_FILE_A
    bl menu_flash_check
    mov r7, r0
    ldr r0, =MENU_FILE_B
    bl menu_flash_check
    mov r8, r0
    ldr r6, =MENU_FILE_A
    cmp r7, #0
    beq menu_flash_read_b
    cmp r8, #0
    beq menu_flash_read_take
    sub r0, r8, r7              ; both valid: the newer by the 16-bit generation, counted round
    mov r0, r0, lsl #16
    cmp r0, #0
    ble menu_flash_read_take
menu_flash_read_b:
    cmp r8, #0
    moveq r0, #0
    beq menu_flash_read_out
    mov r7, r8
    ldr r6, =MENU_FILE_B
menu_flash_read_take:
    mov r7, r7, lsl #16
    mov r7, r7, lsr #16
    str r7, [r4, #M_FL]
    mov r0, r6
menu_flash_read_out:
    pop {r6-r8, pc}

; r0 = a copy of FLASH_SET_LEN bytes from the flash -> r0 = 0x10000 | its generation when it is a whole record of version 3 or newer
; with tag and checksum, 0 otherwise (erased flash, a torn write). r5 = card scratch. Keeps r4 to r11.
menu_flash_check:
    push {r4, r6, r7, lr}
    mov r7, r0
    ldrb r0, [r7, #4]
    and r0, r0, #0x1F           ; from version 5: TUBE ASYM in bits 5 to 7 (menu_record_check checks them)
    subs r0, r0, #3
    bmi menu_flash_check_fail
    cmp r0, #3                  ; version 7 and newer: the shape of version 6
    movhi r0, #3
    ldrb r1, [r7, #7]           ; version 3: the high byte of the count; from version 4: the second flag byte, the count is byte 6 alone
    ldrb r2, [r7, #6]
    cmp r0, #3                  ; version 6: bit 7 of byte 6 is IDLE SAVE BATTERY ONLY
    andeq r2, r2, #0x7F
    cmp r0, #0
    movne r1, #0
    orr r0, r2, r1, lsl #8
    cmp r0, #MENU_MAX_TRUST
    bhi menu_flash_check_fail
    mov r6, #SETTINGS_SIZE
    add r6, r6, r0, lsl #2      ; the record with its CRC
    ldr r0, [r7, r6]
    mov r0, r0, lsr #16
    ldr r1, =FLASH_TAG
    cmp r0, r1
    bne menu_flash_check_fail
    mov r0, r7
    add r1, r6, #4
    mvn r2, #0
    bl VM_CRC_UPDATE
    mvn r2, r2
    add r1, r6, #4
    ldr r1, [r7, r1]
    cmp r2, r1
    bne menu_flash_check_fail
    mov r0, r7
    mov r1, r6
    bl menu_record_check        ; the record itself as a settings file is checked
    cmp r0, #0
    beq menu_flash_check_fail
    ldr r0, [r7, r6]
    mov r0, r0, lsl #16
    mov r0, r0, lsr #16
    orr r0, r0, #0x10000
    pop {r4, r6, r7, pc}
menu_flash_check_fail:
    mov r0, #0
    pop {r4, r6, r7, pc}
.pool

; r0 = the version of a settings record (bits 0 to 4 of byte 4) -> r1 = 1 when it has USB AUDIO on, r2 = its TOUCH BPM SYNC (0 off, 1 to
; TS_GRIDS), r0 = 1 for a version newer than this BLECH's, which has both off. Keeps every other register.
menu_version_read:
    mov r1, #0
    mov r2, #0
    cmp r0, #SETTINGS_VERSION
    moveq r1, #1
    bls menu_version_known
    sub r2, r0, #SETTINGS_VERSION
    cmp r2, #TS_GRIDS
    bls menu_version_known
    sub r2, r2, #TS_GRIDS
    cmp r2, #TS_GRIDS
    movls r1, #1
    bls menu_version_known
    mov r2, #0
    mov r0, #1
    bx lr
menu_version_known:
    mov r0, #0
    bx lr

; r0 = path, r1 = buffer of SETTINGS_MAX bytes, r5 = card scratch, r6 = file object -> r0 = 1 when the file is a valid settings file
menu_file_read:
    push {r4, r7, lr}
    mov r7, r1
    mov r1, r0
    mov r0, r6
    mov r2, #1
    ldr r12, =FS_OPEN
    bl card_call
    cmp r0, #0
    bne menu_read_fail
    mov r0, r6
    mov r1, r7
    mov r2, #SETTINGS_MAX
    add r3, r5, #CARD_BR
    ldr r12, =FS_READ
    bl card_call
    mov r4, r0
    mov r0, r6
    ldr r12, =FS_CLOSE
    bl card_call
    cmp r4, #0
    bne menu_read_fail
    ldr r4, [r5, #CARD_BR]
    b menu_record_body
; r0 = a settings record in RAM, r1 = its length (the CRC included), r5 = card scratch -> r0 = 1 when it is valid as a settings file
menu_record_check:
    push {r4, r7, lr}
    mov r7, r0
    mov r4, r1
menu_record_body:
    cmp r4, #SETTINGS_SIZE_V1
    blo menu_read_fail
    ldr r0, [r7]
    ldr r1, =SETTINGS_MAGIC
    cmp r0, r1
    bne menu_read_fail
    ldrb r0, [r7, #4]
    ldrb r1, [r7, #5]
    bics r1, r1, #0xFF          ; byte 5: only bit 0 (LOUD RAINBOW), bit 1 (STILL OFF), bit 2 (STEREO 1 PAD OFF), bit 3 (LAST PATTERN OFF), bit 4 (KEY PADS OFF), bit 5 (FILTER TOGGLE OFF), bit 6 (KNOB LEDS OFF) and bit 7 (AUTO SAVE OFF) may be set
    bne menu_read_fail
    movs r1, r0, lsr #TUBE_ASYM_SHIFT   ; bits 5 to 7 of byte 4: TUBE ASYM, only from version 5
    and r0, r0, #0x1F
    beq menu_record_version
    cmp r0, #5
    blo menu_read_fail
menu_record_version:
    subs r0, r0, #1
    bmi menu_read_fail
    cmp r0, #5                  ; version 7 and newer: the shape of version 6
    movhi r0, #5
    cmp r0, #0
    moveq r2, #SETTINGS_SIZE_V1
    movne r2, #SETTINGS_SIZE
    cmp r0, #2                  ; version 3 to 6: up to 64 checksums
    movhs r3, #MENU_MAX_TRUST
    movlo r3, #MENU_MAX_TRUST_V2
    ldrb r1, [r7, #7]
    cmp r0, #3                  ; version 4 to 6: byte 7 is the second flag byte, the count is byte 6 alone
    movhs r1, #0
    cmp r0, #5                  ; version 6: bit 7 of byte 6 is IDLE SAVE BATTERY ONLY (IDLE_BATT_BIT)
    ldrb r0, [r7, #6]
    andeq r0, r0, #0x7F
    orr r0, r0, r1, lsl #8
    cmp r0, r3
    bhi menu_read_fail
    mov r1, r0, lsl #2
    add r1, r1, r2
    cmp r4, r1
    bne menu_read_fail
    sub r4, r1, #4
    mvn r0, #0
    str r0, [r5, #CARD_CRC]
    mov r0, r7
    mov r1, r4
    bl card_crc
    ldr r0, [r5, #CARD_CRC]
    mvn r0, r0
    ldr r1, [r7, r4]
    cmp r0, r1
    bne menu_read_fail
    mov r0, #1
    pop {r4, r7, pc}
menu_read_fail:
    mov r0, #0
    pop {r4, r7, pc}
.pool

; Writes the edited settings as the next generation, in one write, to the file the newer one is not in.
; Sets M_STATUS: 1 written, 0x20 + code of the failing FatFs call otherwise.
menu_settings_crc:
    mov r0, #2
    b menu_settings_write
menu_settings_save:
    ldr r0, =SD_INPUT           ; no card: the flash takes them (M_STATUS 0x45 written, 0x46 not); held settings of a pulled card try the
    ldr r0, [r0]                ; card first, as with a card
    tst r0, #SD_DETECT
    beq menu_settings_save_card
menu_save_no_card:
    ldr r0, =MENU_STATE
    ldr r0, [r0, #M_FL]
    tst r0, #FL_HOLD
    beq menu_flash_save_status
; With a card the file is written first, then the flash, the main store (the card is a copy to carry): only when what runs is not
; what the flash holds (FL_HOLD, or a checksum other than M_FL_CRC), so a save without a change erases nothing. A flash write that
; fails is tried again (FL_SAVE, menu_ask_frame). M_STATUS stays the card's, or the flash's when the card failed.
menu_settings_save_card:
    push {r4-r6, lr}
    mov r0, #0
    bl menu_settings_write
    ldr r4, =MENU_STATE
    ldr r5, [r4, #M_STATUS]
    ldr r0, [r4, #M_FL]
    tst r0, #FL_HOLD
    bne menu_save_card_flash
    bl menu_settings_crc
    ldr r1, [r4, #M_FL_CRC]
    cmp r0, r1
    popeq {r4-r6, pc}
menu_save_card_flash:
    bl menu_flash_save_status
    ldr r0, [r4, #M_STATUS]
    cmp r0, #0x46
    ldreq r0, [r4, #M_FL]
    orreq r0, r0, #FL_SAVE
    streq r0, [r4, #M_FL]
    cmp r5, #1
    streq r5, [r4, #M_STATUS]
    pop {r4-r6, pc}
; r0 = 0: the settings file on the card, as above.
; r0 = 1: EXPORT ALL CUSTOMIZATIONS, the same record without the plugin checksums as KORG/blechtribe/e2sCustom.all; the
; generation stays, M_STATUS 0x53 when written. Nothing reads that file yet: copied over settings.a.bin it is read as settings.
; r0 = 2 (menu_settings_crc): writes nothing and returns the CRC of the record without generation and plugin checksums.
; r0 = 3 (menu_flash_save): writes nothing, builds the whole record with the generation as it is -> r0 = its length with the CRC.
menu_settings_write:
    push {r4-r11, lr}
    mov r11, r0
    cmp r11, #2
    blne menu_off_sync
    ldr r4, =MENU_STATE
    ldr r5, =HOOK_CARD
    add r6, r5, #CARD_FIL
    ldr r7, =MENU_FILE_A
    ldr r0, =SETTINGS_MAGIC
    str r0, [r7]
    mov r0, #0
    strb r0, [r7, #5]
    ldr r1, =SP_CODE
    ldr r1, [r1]
    cmn r1, #1
    beq menu_save_sp_done
    ldr r1, =SP_SETTING
    ldr r1, [r1]
    cmp r1, #0
    moveq r0, #4
    strbeq r0, [r7, #5]
menu_save_sp_done:
    ldr r9, [r4, #M_TRUST_N]
    cmp r11, #1
    cmpne r11, #2
    moveq r9, #0
    ldrb r12, [r4, #M_IDLE]     ; IDLE SAVE: OFF is bit 1 of byte 7, BATTERY ONLY bit 7 of byte 6 of a version 6 file, ON neither
    mov r0, r9
    cmp r12, #IDLE_BATT
    orreq r0, r0, #IDLE_BATT_BIT
    strb r0, [r7, #6]
    ldrb r0, [r4, #MX_FLAGS2]
    cmp r12, #IDLE_OFF
    orreq r0, r0, #FLAGS2_IDLE_OFF
    strb r0, [r7, #7]
    cmp r0, #0                  ; version 4 only with a bit in byte 7: without one the record is a version 3 file
    moveq r0, #3
    movne r0, #4
    ldrb r1, [r4, #M_TUBE_ASYM] ; version 5 only with TUBE ASYM off its default: bits 5 to 7 of byte 4 (TUBE ASYM xor 4)
    cmp r1, #0
    movne r0, #5
    cmp r12, #IDLE_BATT         ; version 6 only with BATTERY ONLY (a BLECH up to 1.4.8 does not read it)
    moveq r0, #6
    ldr r2, =USB_AUDIO
    ldr r2, [r2, #UA_SET]
    cmp r2, #1
    moveq r0, #SETTINGS_VERSION
    ldr r2, =TS_SETTING         ; versions 8 to 13 with TOUCH BPM SYNC on, 14 to 19 with USB AUDIO on as well
    ldr r2, [r2]
    sub r12, r2, #1
    cmp r12, #TS_GRIDS
    bhs menu_save_version
    cmp r0, #SETTINGS_VERSION
    add r0, r2, #SETTINGS_VERSION
    addeq r0, r0, #TS_GRIDS
menu_save_version:
    orr r0, r0, r1, lsl #TUBE_ASYM_SHIFT
    strb r0, [r7, #4]
    ldr r8, [r4, #M_GEN]
    cmp r11, #0
    addeq r8, r8, #1
    cmp r11, #2
    moveq r8, #0
    str r8, [r7, #8]
    mov r0, #0
    ldr r1, [r4, #M_SET_RUN]
    cmp r1, #0
    orrne r0, r0, #1
    ldr r1, [r4, #M_SET_MFX]
    cmp r1, #0
    orrne r0, r0, #2
    ldr r1, [r4, #M_PC]
    cmp r1, #0
    orreq r0, r0, #4
    ldr r1, [r4, #M_TM]
    cmp r1, #0
    orreq r0, r0, #8
    cmp r1, #2
    orreq r0, r0, #0x20
    ldr r1, [r4, #M_NA]
    cmp r1, #0
    orreq r0, r0, #16
    ldrb r1, [r4, #MX_INTENS]
    rsb r1, r1, #15
    orr r0, r0, r1, lsl #8
    ldrb r1, [r4, #MX_SAVE]
    orr r0, r0, r1, lsl #12
    ldrb r2, [r4, #MX_METER+3]  ; the meter's colours, colour n at bits 16 + 3n
    cmp r2, #METER_RAINBOW      ; LOUD RAINBOW: its three bits stay 0, bit 0 of byte 5 says it
    moveq r2, #0
    ldrbeq r1, [r7, #5]
    orreq r1, r1, #1
    strbeq r1, [r7, #5]
    ldrb r1, [r4, #MX_METER+2]
    orr r2, r1, r2, lsl #3
    ldrb r1, [r4, #MX_METER+1]
    orr r2, r1, r2, lsl #3
    ldrb r1, [r4, #MX_METER]
    cmp r1, #METER_OFF
    moveq r1, #0                ; OFF: the three bits of STILL stay 0, bit 1 of byte 5 says it
    ldrbeq r12, [r7, #5]
    orreq r12, r12, #2
    strbeq r12, [r7, #5]
    cmp r1, #METER_RAINBOW
    moveq r1, #0                ; RAINBOW: the three bits of STILL stay 0, bit 30 says it
    orr r2, r1, r2, lsl #3
    orr r0, r0, r2, lsl #16
    orreq r0, r0, #0x40000000
    mov r10, r0
    mov r1, #20
    bl menu_pc_call
    orr r10, r10, r0, lsl #28
    mov r1, #28                 ; LED DIMMING: bits 0 to 1 at 6 to 7, bit 2 at 31; bit 3 goes to bit 31 of the look word
    bl menu_pc_call
    and r1, r0, #3
    orr r10, r10, r1, lsl #6
    tst r0, #4
    orrne r10, r10, #0x80000000
    str r10, [r7, #12]
    ldr r1, =LP_CODE            ; LAST PATTERN OFF: bit 3 of byte 5
    ldr r1, [r1]
    cmn r1, #1
    beq menu_save_lp_done
    ldr r1, =LP_SETTING
    ldr r1, [r1]
    cmp r1, #0
    ldrbeq r1, [r7, #5]
    orreq r1, r1, #8
    strbeq r1, [r7, #5]
menu_save_lp_done:
    ldr r1, [r4, #M_KP]         ; KEY PADS OFF: bit 4 of byte 5
    cmp r1, #0
    ldrbeq r1, [r7, #5]
    orreq r1, r1, #16
    strbeq r1, [r7, #5]
    ldr r1, [r4, #M_FT]         ; FILTER TOGGLE OFF: bit 5 of byte 5
    cmp r1, #0
    ldrbeq r1, [r7, #5]
    orreq r1, r1, #32
    strbeq r1, [r7, #5]
    ldr r1, [r4, #M_AS]         ; AUTO SAVE OFF: bit 7 of byte 5
    cmp r1, #0
    ldrbeq r1, [r7, #5]
    orreq r1, r1, #128
    strbeq r1, [r7, #5]
    mov r1, #44                 ; KNOB LEDS OFF: bit 6 of byte 5 (the patch pad-colors keeps it)
    bl menu_pc_call
    cmp r0, #0
    ldrbne r1, [r7, #5]
    orrne r1, r1, #64
    strbne r1, [r7, #5]
    ldr r0, [r4, #M_LED_MODE]
    ldr r1, [r4, #M_LED_R]
    orr r0, r0, r1, lsl #4
    ldr r1, [r4, #M_LED_G]
    orr r0, r0, r1, lsl #8
    ldr r1, [r4, #M_LED_B]
    orr r0, r0, r1, lsl #12
    ldr r1, [r4, #M_BL_R]
    orr r0, r0, r1, lsl #16
    ldr r1, [r4, #M_BL_G]
    orr r0, r0, r1, lsl #20
    ldr r1, [r4, #M_BL_B]
    orr r0, r0, r1, lsl #24
    ldr r1, [r4, #M_INV]
    orr r0, r0, r1, lsl #28
    mov r10, r0
    mov r1, #4
    bl menu_pc_call
    orr r10, r10, r0
    mov r1, #28
    bl menu_pc_call
    tst r0, #8
    orrne r10, r10, #0x80000000
    str r10, [r7, #16]
    add r0, r7, #20
    ldr r1, =MENU_TRUST
    mov r2, r9
menu_save_trust:
    cmp r2, #0
    beq menu_save_trust_done
    ldr r3, [r1], #4
    str r3, [r0], #4
    sub r2, r2, #1
    b menu_save_trust
menu_save_trust_done:
    mov r10, r9, lsl #2
    add r10, r10, #20
    mvn r0, #0
    str r0, [r5, #CARD_CRC]
    mov r0, r7
    mov r1, r10
    bl card_crc
    ldr r0, [r5, #CARD_CRC]
    mvn r0, r0
    str r0, [r7, r10]
    cmp r11, #2
    popeq {r4-r11, pc}
    cmp r11, #3
    addeq r0, r10, #4
    popeq {r4-r11, pc}
    add r10, r10, #4
    ldr r1, =settings_path_a
    tst r8, #1
    ldrne r1, =settings_path_b
    cmp r11, #0
    ldrne r1, =custom_path
    mov r0, r6
    bl card_create
    cmp r0, #0
    bne menu_save_fail
    mov r0, r6
    mov r1, r7
    mov r2, r10
    add r3, r5, #CARD_BR
    ldr r12, =FS_WRITE
    bl card_call
    mov r9, r0
    mov r0, r6
    ldr r12, =FS_CLOSE
    bl card_call
    cmp r9, #0
    bne menu_save_fail_r9
    ldr r0, [r5, #CARD_BR]
    cmp r0, r10
    movne r9, #2
    bne menu_save_fail_r9
    cmp r11, #0
    movne r0, #0x53
    bne menu_save_status
    str r8, [r4, #M_GEN]
    ldr r0, [r4, #M_BL_ON]      ; the colour the file now holds is the one the next start shows (Global byte 250)
    bl boot_light_save
    bl menu_orig_snap
    bl menu_settings_crc
    str r0, [r4, #M_SNAP]
    mov r0, #1
menu_save_status:
    str r0, [r4, #M_STATUS]
    pop {r4-r11, pc}
menu_save_fail:
    mov r9, r0
menu_save_fail_r9:
    add r0, r9, #0x20
    str r0, [r4, #M_STATUS]
    pop {r4-r11, pc}

; menu_flash_save for a key (WRITE without a card, MENU on the question of a swapped card): M_STATUS 0x45 written, 0x46 the flash write failed.
menu_flash_save_status:
    push {r4, lr}
    bl menu_flash_save
    cmp r0, #0
    moveq r0, #0x46
    movne r0, #0x45
    ldr r1, =MENU_STATE
    str r0, [r1, #M_STATUS]
    ldreq r2, =MENU_TICKS       ; failed: the next try of a pending save (FL_SAVE)
    ldreq r2, [r2]
    addeq r2, r2, #CARD_RETRY_MS
    streq r2, [r1, #M_FL_RETRY]
    pop {r4, pc}
; Writes the settings as they run as the next generation to the sector the newer copy is not in -> r0 = 1 written, 0 not.
; Written, FL_HOLD ends and the flash's copy is what the pages compare with (menu_orig_snap) and the next start reads. UI task
; only (frame hook, keys), as the splash editor's WRITE: the firmware's flash write takes its lock, erases the 4 KiB sector and
; writes it again. Writes nowhere but FLASH_SET_A and FLASH_SET_B.
menu_flash_save:
    push {r4-r8, lr}
    ldr r4, =MENU_STATE
    mov r0, #3
    bl menu_settings_write      ; the record at MENU_FILE_A, r0 its length with the CRC (at most SETTINGS_MAX)
    mov r6, r0
    ldr r7, =MENU_FILE_A
    ldr r8, [r4, #M_FL]
    add r8, r8, #1
    mov r8, r8, lsl #16
    mov r8, r8, lsr #16
    ldr r0, =FLASH_TAG
    orr r0, r8, r0, lsl #16
    str r0, [r7, r6]
    mov r0, r7
    add r1, r6, #4
    mvn r2, #0
    bl VM_CRC_UPDATE
    mvn r2, r2
    add r1, r6, #4
    str r2, [r7, r1]
    bl FLASH_GET
    tst r8, #1
    ldrne r1, =FLASH_SET_A
    ldreq r1, =FLASH_SET_B
    add r2, r6, #8
    mov r3, r7
    bl FLASH_WRITE
    cmp r0, #0
    beq menu_flash_save_out
    sub sp, sp, #32             ; read back 32 bytes at a time: a write the firmware reports may not be in the flash
    mov r5, #0
menu_flash_verify:
    bl FLASH_GET
    mov r1, sp
    tst r8, #1
    ldrne r2, =FLASH_SET_A
    ldreq r2, =FLASH_SET_B
    add r2, r2, r5
    mov r3, #32
    bl FLASH_READ
    mov r3, #0
menu_flash_verify_word:
    ldr r0, [sp, r3]
    add r1, r5, r3
    ldr r1, [r7, r1]
    cmp r0, r1
    bne menu_flash_verify_bad
    add r3, r3, #4
    add r1, r5, r3
    add r2, r6, #8
    cmp r1, r2
    bhs menu_flash_verify_done
    cmp r3, #32
    blo menu_flash_verify_word
    add r5, r5, #32
    b menu_flash_verify
menu_flash_verify_bad:
    add sp, sp, #32
    mov r0, #0
    b menu_flash_save_out
menu_flash_verify_done:
    add sp, sp, #32
    str r8, [r4, #M_FL]         ; the new generation, FL_HOLD and FL_SAVE cleared
    ldr r0, [r4, #M_BL_ON]      ; the colour the copy now holds is the one the next start shows (Global byte 250)
    bl boot_light_save
    bl menu_orig_snap
    bl menu_settings_crc
    str r0, [r4, #M_FL_CRC]
    str r0, [r4, #M_SNAP]
    mov r0, #1
menu_flash_save_out:
    pop {r4-r8, pc}
.pool

; A card goes in after a time without one (menu_card_watch, FL_HOLD clear): a change not written yet (BLECH screen still open, or AUTO SAVE OFF) is written
; now, and a flash without a copy gets one, so pulling the card brings back what ran before it. r4 = MENU_STATE. Clobbers r0 to r3, r12.
menu_flash_sync:
    push {r4, lr}
    bl menu_settings_crc
    ldr r1, [r4, #M_FL_CRC]
    cmp r0, r1
    bne menu_flash_sync_write
    ldr r0, [r4, #M_FL]
    mov r0, r0, lsl #16
    cmp r0, #0                  ; generation 0: the flash holds no copy yet
    bne menu_flash_sync_out
menu_flash_sync_write:
    bl menu_flash_save
menu_flash_sync_out:
    pop {r4, pc}

; ---- the question of a card put in after the start (FL_ASK): over every screen, "SAVE TO FLASH?" in the look of the firmware's
; menus (as the question of script_migrate.s). MENU writes the card's settings to the flash (menu_flash_save_status, FL_HOLD ends;
; a write that fails is tried again, FL_SAVE),
; EXIT takes the question away and the settings run until the card is pulled or the power goes off. From the frame hook behind
; menu_card_watch (UI task). Keeps r4 to r11.
menu_ask_frame:
    push {r4-r8, lr}
    ldr r8, =MENU_STATE
    ldr r0, [r8, #M_ON]
    cmp r0, #1
    bne menu_ask_out
    ldr r0, [r8, #M_FL]
    tst r0, #FL_SAVE
    beq menu_ask_asked
    ldr r1, =MENU_TICKS
    ldr r1, [r1]
    ldr r2, [r8, #M_FL_RETRY]
    subs r1, r1, r2
    blpl menu_flash_save_status
    ldr r0, [r8, #M_FL]
menu_ask_asked:
    tst r0, #FL_ASK
    beq menu_ask_out
    ldrb r1, [r8, #M_FL_KEY]
    cmp r1, #0
    beq menu_ask_draw
    mov r2, #0
    strb r2, [r8, #M_FL_KEY]
    bic r0, r0, #FL_ASK
    cmp r1, #2
    orreq r0, r0, #FL_SAVE      ; until the flash holds them (menu_flash_save clears it)
    str r0, [r8, #M_FL]
    bleq menu_flash_save_status
    ldr r1, =SCREEN_MANAGER     ; the firmware draws its own screen again
    ldr r1, [r1]
    mov r2, #1
    strb r2, [r1, #UI_REDRAW_AT]
    b menu_ask_out
menu_ask_draw:
    bl display_clear
    ldr r4, =str_ask_title
    mov r5, #4                  ; 4 pixels from the sides, 2 from top and bottom, as the firmware's menus
    mov r6, #2
    bl display_draw_text
    ldr r4, =str_save_flash_q
    mov r5, #4
    mov r6, #20
    bl display_draw_text
    ldr r4, =str_ask_menu
    mov r5, #4
    mov r6, #45
    bl display_draw_text
    ldr r4, =str_ask_exit
    mov r5, #4
    mov r6, #55
    bl display_draw_text
    ldr r0, =DISPLAY_FB
    ldr r1, =MG_VRAM
    mov r2, #1024
menu_ask_copy:
    subs r2, r2, #4
    ldr r3, [r0, r2]
    str r3, [r1, r2]
    bne menu_ask_copy
    mov r0, #0
    mov r1, #0
    mov r2, #127
    mov r3, #63
    ldr r12, =MG_MARK
    blx r12
menu_ask_out:
    pop {r4-r8, pc}
.pool

; r0 = the panel message (type at +0x0C). While the question is up every key, the wheel, the knobs, the pads and the touch pad are
; taken (r0 = 1) and EXIT or MENU noted for menu_ask_frame, as script_migrate.s does. Clobbers r0 to r3.
menu_ask_input:
    ldr r1, =MENU_STATE
    ldr r2, [r1, #M_ON]
    cmp r2, #1
    bne menu_ask_in_pass        ; the menu not armed yet: its state reads FF as in the image
    ldr r2, [r1, #M_FL]
    tst r2, #FL_ASK
    beq menu_ask_in_pass
    ldrb r2, [r0, #0x0c]
    cmp r2, #5
    bhi menu_ask_in_pass        ; power key and mains: as always
    cmp r2, #0
    bne menu_ask_in_take
    ldrb r3, [r0, #0x0e]
    cmp r3, #0
    beq menu_ask_in_take
    ldrb r3, [r0, #0x0d]
    cmp r3, #0x0D
    moveq r2, #1
    cmp r3, #0x09
    moveq r2, #2
    cmp r2, #0
    strbne r2, [r1, #M_FL_KEY]
menu_ask_in_take:
    mov r0, #1
    bx lr
menu_ask_in_pass:
    mov r0, #0
    bx lr
.pool
; ORIG: the settings as the file holds them (the defaults without one), taken after the start's read and after each save: the record
; menu_settings_write builds, SETTINGS_SIZE bytes, copied into MENU_FILE_B (free once the file is read). menu_orig_flag compares
; the pages against it, as the firmware's own pages compare against the value stored at the start.
menu_orig_snap:
    push {lr}
    bl menu_settings_crc
    ldr r0, =MENU_FILE_A
    ldr r1, =MENU_FILE_B
    mov r2, #SETTINGS_SIZE
menu_orig_copy:
    ldr r3, [r0], #4
    str r3, [r1], #4
    subs r2, r2, #4
    bne menu_orig_copy
    pop {pc}
; Sits in the span of the start (menu_settings_load to menu_settings_end): menu_orig_snap builds the settings record at every start, with or
; without a settings file, and the start check allows only the code of that span to change.
; r0, r2 arguments, r1 = offset of the entry of the patch pad-colors -> what it returns (r0, r1); 0 where the set has no such patch.
menu_pc_call:
    ldr r12, =PC_CODE
    ldr r3, [r12]
    cmn r3, #1
    moveq r0, #0
    bxeq lr
    add r12, r12, r1
    mov r1, r2
    bx r12
.pool
; Works out what the settings of the group CUSTOMIZATION do and puts them to work: the kind and the brightness of the
; bottom LEDs (M_LED_EFF: 0 the stock meter, 1 the meter in our colour, 2 a fixed colour; M_LED_V: red, green, blue as 0 to 255)
; and the backlight (pins that may light, the tables of the software PWM), then sets the backlight now.
; Called after the settings are read and after every change on one of the pages.
menu_look_apply:
    push {r4-r8, lr}
    ldr r4, =MENU_STATE
    ldr r0, [r4, #M_LED_R]
    ldr r1, [r4, #M_LED_G]
    ldr r2, [r4, #M_LED_B]
    orr r3, r0, r1
    orr r3, r3, r2
    add r0, r0, r0, lsl #4
    add r1, r1, r1, lsl #4
    add r2, r2, r2, lsl #4
    ldr r5, [r4, #M_LED_MODE]
    cmp r5, #2
    moveq r12, #2
    moveq r0, #0
    moveq r1, #0
    moveq r2, #0
    beq look_led_store
    cmp r3, #0
    bne look_led_custom
    cmp r5, #0
    moveq r12, #0
    beq look_led_store
    mov r0, #120
    mov r1, #120
    mov r2, #120
    mov r12, #2
    b look_led_store
look_led_custom:
    cmp r5, #0
    moveq r12, #1
    movne r12, #2
look_led_store:
    cmp r5, #0                  ; METER with a colour of the meter set: the meter in four colours (3)
    bne look_led_kind
    ldr r3, [r4, #MX_METER]
    cmp r3, #0
    movne r12, #3
look_led_kind:
    strb r0, [r4, #M_LED_V]
    strb r1, [r4, #M_LED_V+1]
    strb r2, [r4, #M_LED_V+2]
    str r12, [r4, #M_LED_EFF]
    ldr r0, [r4, #M_BL_R]
    ldr r7, [r4, #M_BL_G]
    ldr r8, [r4, #M_BL_B]
    orr r3, r0, r7
    orrs r3, r3, r8
    moveq r0, #15
    moveq r7, #15
    moveq r8, #15
    push {r0, r7, r8}           ; the levels of the colour, scaled by INTENSITY for the light and by SAVE LIGHT for power save
    ldrb r1, [r4, #MX_INTENS]
    bl idle_scale
    add r5, r4, #M_BL_CLR
    bl look_triple
    str r12, [r4, #M_BL_ON]
    str r6, [r4, #M_BL_PWM]
    ldrb r1, [r4, #MX_SAVE]     ; DISPLAY LIGHT 1 to 15 lights at 3 to 15 of 15: 1 of 15 was dark on battery (device 19.10.)
    cmp r1, #0
    movne r0, #12
    mulne r2, r1, r0
    addne r2, r2, #30
    ldrne r0, =4682             ; / 14: * 4682 >> 16
    mulne r1, r2, r0
    movne r1, r1, lsr #16
    bl idle_scale
    sub r5, r4, #-MX_SAVE_CLR
    bl look_triple
    strb r12, [r4, #MX_SAVE_ON]
    add sp, sp, #12
    mov r0, #0
    str r0, [r4, #M_BL_N]
    bl menu_backlight_now
    pop {r4-r8, pc}

; r1 = intensity 0 to 15, r5 = a table of 4 bytes, the three levels of the colour at sp (the caller's push): per channel the level
; scaled by the intensity, when it needs the PWM, goes into the table -> r12 = the pins that light, r6 = 1 when a level needs the PWM.
; The table was 16 bytes (the pins per tick) and ran over M_SD_T0, M_FL_RETRY and the bytes of IMPORT SAMPLE and SAMPLE EDIT. Clobbers r0 to r3.
look_triple:
    push {r7, lr}
    mov r7, r1
    mov r3, #0
    str r3, [r5]
    mov r12, #0
    mov r6, #0
    ldr r0, [sp, #8]
    bl look_scale
    mov r3, #0x08
    bl look_channel
    ldr r0, [sp, #12]
    bl look_scale
    mov r3, #0x10
    bl look_channel
    ldr r0, [sp, #16]
    bl look_scale
    mov r3, #0x20
    bl look_channel
    pop {r7, pc}

; r0 = level 0 to 15, r7 = intensity 0 to 15 -> r0 = level * intensity / 15, rounded. Clobbers r2.
look_scale:
    mul r2, r0, r7
    add r2, r2, #7
    mov r0, #0x1100
    orr r0, r0, #0x12
    mul r0, r2, r0
    mov r0, r0, lsr #16
    bx lr

; r0 = level 0 to 15, r3 = the pin of the channel, r12 = pins that may light, r6 = 1 when a level needs the PWM,
; r5 = the table of the tick each channel's pin goes off (the pin 0x08, 0x10, 0x20 >> 4 is the channel's byte)
look_channel:
    cmp r0, #0
    bxeq lr
    orr r12, r12, r3
    cmp r0, #15
    bxhs lr
    mov r6, #1
    mov r2, r3, lsr #4
    strb r0, [r5, r2]
    bx lr
; r1 = an intensity 0 to 15 -> r1 scaled by the stage of IDLE POWER SAVE (script_idle.s): 4, 3, 2, 1 or 0 of 4 parts, rounded up,
; so a lit light stays lit until the stage goes dark. FF (before menu_arm) is no stage. Clobbers r2 and r3.
idle_scale:
    ldr r2, =IDLE
    ldrb r2, [r2, #IS_STAGE]
    cmp r2, #4
    bxhi lr
    rsb r2, r2, #4
    mul r3, r1, r2
    add r3, r3, #3
    mov r1, r3, lsr #2
    bx lr
; The backlight as the firmware sets it when the light comes back from power save: all three pins on, our setter hooks leave
; on what the settings allow. Not while the firmware dims (power save), the dim routine owns the pins then.
menu_backlight_now:
    push {r4, lr}
    ldr r0, =BL_DIM_FLAG
    ldrb r0, [r0]
    cmp r0, #0
    bne bl_now_out
    ldr r4, =GPIO_BASE
    mov r0, r4
    mov r1, #1
    bl 0xC0016C98
    mov r0, r4
    mov r1, #1
    bl 0xC0016CE0
    mov r0, r4
    mov r1, #1
    bl 0xC0016D28
bl_now_out:
    pop {r4, pc}
.pool
settings_path_a:
    .asciz "SD:KORG/blechtribe/settings.a.bin"
settings_path_b:
    .asciz "SD:KORG/blechtribe/settings.b.bin"
custom_path:
    .asciz "SD:KORG/blechtribe/e2sCustom.all"
.align 4
.pool
menu_settings_end:

; ---- hooks into the firmware: each returns to the word behind the one it replaced
; 0xC0064430, the Event menu's EDIT right: `push {r3, r4, r5, lr}` (it prepares the Pattern menu and switches to it). With the menu armed
; the ring goes on to the page BLECH first, level 0 of our screen, then Blechy (level 3), then the Pattern menu: BLECH and Blechy are the
; last two pages of the ring, behind Event (device 18.10.: BLECH sat between Global and Data Util; 29.10.: BLECH 31, Blechy 32).
menu_event_right:
    ldr r2, =MENU_STATE
    ldr r3, [r2, #M_ON]
    cmp r3, #1
    bne menu_event_right_go
    mov r3, #0
    str r3, [r2, #M_LEVEL]
    str r3, [r2, #M_ENTER]
    mov r0, #MENU_SCREEN
    mov r1, #0
    ldr pc, =SWITCH_SCREEN
menu_event_right_go:
    push {r3, r4, r5, lr}
    ldr pc, =0xC0064434
.pool
; 0xC0067754, the Pattern menu's EDIT left on its first page: `mov r0, #10` (Event), then it switches screens. With the menu armed
; the ring goes back to the page of Blechy first.
menu_pattern_left:
    ldr r2, =MENU_STATE
    ldr r3, [r2, #M_ON]
    cmp r3, #1
    movne r0, #10
    bne menu_pattern_left_go
    mov r3, #M_LEVEL_BLECHY
    str r3, [r2, #M_LEVEL]
    mov r3, #0
    str r3, [r2, #M_ENTER]
    mov r0, #MENU_SCREEN
menu_pattern_left_go:
    ldr pc, =0xC0067758
.pool
; 0xC0067720, the Pattern menu's EDIT right on its last page (CHAIN REPEAT): `mov r0, #7` (Part), then it switches screens. With the
; menu armed the page SYNC GROUP (level 4) comes first, where the build has sync groups.
menu_pattern_right:
    mov r0, #7
    ldr r2, =MENU_STATE
    ldr r3, [r2, #M_ON]
    mov r1, #HAS_SYNC
    cmp r3, #1
    cmpeq r1, #1
    moveq r3, #M_LEVEL_SYNC
    streq r3, [r2, #M_LEVEL]
    moveq r3, #0
    streq r3, [r2, #M_ENTER]
    moveq r0, #MENU_SCREEN
    ldr pc, =0xC0067724
.pool
; 0xC0065B8C, the Part menu's EDIT left on its first page: `mov r0, #3` (the Pattern menu, whose last page the code before has set).
; With the menu armed the page SYNC GROUP comes first.
menu_part_left:
    mov r0, #3
    ldr r2, =MENU_STATE
    ldr r3, [r2, #M_ON]
    mov r1, #HAS_SYNC
    cmp r3, #1
    cmpeq r1, #1
    moveq r3, #M_LEVEL_SYNC
    streq r3, [r2, #M_LEVEL]
    moveq r3, #0
    streq r3, [r2, #M_ENTER]
    moveq r0, #MENU_SCREEN
    ldr pc, =0xC0065B90
.pool
; 0xC0064C20 and 0xC0064C28, slots 4 and 5 (EDIT left and right) of GLOBAL PARAMETERS (screen 9): `mvn r1, #0` and `mov r1, #1`,
; then its step. With the menu armed EDIT left on the first page and EDIT right on the last go to PLUGIN RUNTIME (level 7), which
; shows itself as page 21 of 21. The splash editor's page (20) never comes here with EDIT left, its own slot takes that.
menu_global_prev:
    mov r1, #0
    b menu_global_edge
menu_global_next:
    mov r1, #GLOBAL_PAGES-1
menu_global_edge:
    ldr r2, =MENU_STATE
    ldr r3, [r2, #M_ON]
    cmp r3, #1
    ldreq r3, [r0, #0x2C]
    cmpeq r3, r1
    beq menu_global_out
    cmp r1, #0
    mvneq r1, #0
    movne r1, #1
    ldr pc, =0xC0064BD4
menu_global_out:
    mov r3, #M_LEVEL_GLOBAL
    str r3, [r2, #M_LEVEL]
    mov r3, #0
    str r3, [r2, #M_ENTER]
    mov r0, #MENU_SCREEN
    mov r1, #0
    ldr pc, =SWITCH_SCREEN
.pool
; 0xC00623C0 and 0xC0062448, slots 4 and 5 of DATA UTILITY's list of functions (screen 15): both start with `push {r4, lr}` and ask
; 0xC00623A8 whether the list may move now. With the menu armed and the whole list (byte 0x25; without it the firmware shows three
; functions only), EDIT left on the first function and EDIT right on the last go to our pages (level 8), on the last and the first.
menu_du_prev:
    push {r4, lr}
    mov r4, r0
    bl 0xC00623A8
    cmp r0, #0
    popeq {r4, pc}
    mov r0, r4
    mvn r1, #0
    bl dug_korg_move
    cmp r0, #0
    popne {r4, pc}
    mov r0, #0
    bl menu_du_edge
    ldr pc, =0xC00623D4
menu_du_next:
    push {r4, lr}
    mov r4, r0
    bl 0xC00623A8
    cmp r0, #0
    popeq {r4, pc}
    mov r0, r4
    mov r1, #1
    bl dug_korg_move
    cmp r0, #0
    popne {r4, pc}
    mov r0, #DU_PAGES-1
    bl menu_du_edge
    ldr pc, =0xC006245C
; r4 = the list, r0 = the function at the edge the key leaves from: returns when the list keeps the key, else switches to our
; screen and returns from the slot (its frame {r4, lr} is dropped here).
menu_du_edge:
    ldr r2, =MENU_STATE
    ldr r3, [r2, #M_ON]
    cmp r3, #1
    bxne lr
    ldrb r3, [r4, #0x25]
    cmp r3, #0
    bxeq lr
    ldr r3, [r4, #0x20]
    cmp r3, r0
    bxne lr
    cmp r0, #0
    mvneq r0, #0                ; EDIT left from the first function: our last page
    movne r0, #0
    str r0, [r2, #M_ENTER]
    mov r3, #M_LEVEL_DU
    str r3, [r2, #M_LEVEL]
    pop {r4, lr}
    mov r0, #MENU_SCREEN
    mov r1, #0
    ldr pc, =SWITCH_SCREEN
.pool
; BLECH stays a top-level screen for MENU navigation.
@MENU_TOPLEVEL@
; 0xC006F094, WRITE on every screen: `push {r3, r4, r5, lr}`. Ours does not open
; the pattern write window, except on the pages SYNC GROUP, CUT and CUT BY: they are settings of the pattern, WRITE saves the pattern as on its other pages.
menu_write:
    ldr r3, [r0, #0x1c]
    cmp r3, #MENU_SCREEN
    bne menu_write_go
    ldr r3, =MENU_STATE
    ldr r3, [r3, #M_LEVEL]
    cmp r3, #M_LEVEL_SYNC
    cmpne r3, #M_LEVEL_CUT
    bxne lr
menu_write_go:
    push {r3, r4, r5, lr}
    ldr pc, =0xC006F098
.pool
; 0xC008A83C and 0xC008A8A8, the page counters, r1 = index, r2 = total. While the menu is armed:
; - the ring's "n/29": the total grows by the page BLECH, the page of Blechy and SYNC GROUP; SYNC GROUP sits at 16 behind CHAIN
;   REPEAT, so every page from the Part menu on moves up by one; CUT and CUT BY sit behind the Part menu's last page, every page
;   from STEP EDIT on moves up by two more (BLECH is 33/34, Blechy 34/34);
; - GLOBAL PARAMETERS' "n/20" grows by PLUGIN RUNTIME, DATA UTILITY's "n/14" (the blue: "n/11") by our pages there. Only those two
;   screens and the windows of their functions count to 20 and 14 (11 on the blue).
menu_counter_new:
    push {r0, lr}
    ldr r3, =DUG_STATE
    ldr r0, [r3, #DUG_ACTIVE]
    sub r0, r0, #1
    cmp r0, #4
    blls dug_constructor_index
    bl menu_counter_fix
    pop {r0, lr}
    mov r3, #0
    ldr pc, =0xC008A840
.pool
menu_counter_set:
    push {r4, lr}
    push {r0}
    bl menu_counter_fix
    pop {r0}
    ldr pc, =0xC008A8AC
.pool
; r1, r2 as above -> r1, r2 as the counter shows them. Clobbers r0, r3 and r12.
menu_counter_fix:
    ldr r3, =MENU_STATE
    ldr r0, [r3, #M_RAW]
    cmp r0, #0
    bxne lr
    ldr r0, [r3, #M_ON]
    cmp r0, #1
    bxne lr
    cmp r2, #GLOBAL_PAGES
    addeq r2, r2, #1
    bxeq lr
    cmp r2, #SE_PAGES
    beq menu_counter_se
    cmp r2, #DU_PAGES
    beq menu_counter_du
    cmp r2, #MENU_RING_TOTAL
    bxne lr
    ldr r0, [r3, #M_COUNT]
    add r2, r2, r0
    add r2, r2, #MENU_RING_TAIL
    cmp r1, #MENU_CUT_AT
    addge r1, r1, #CUT_PAGES
    cmp r1, #MENU_SYNC_AT
    addge r1, r1, #HAS_SYNC
    bx lr
menu_counter_du:
    push {r1, lr}
    mov r0, r1
    bl dug_remember
    bl dug_find
    cmp r2, #0
    popne {r0, pc}
    pop {r1, lr}
    push {r1, lr}
    bl menu_du_count
    add r2, r0, #DU_PAGES
    pop {r1, pc}
.pool
; 0xC0083D7C in SWITCH_SCREEN (the synth's 0xC0074350): the bl to the screen manager behind the check that the screen changes,
; r3 the screen shown, r4 the one to come.
autosave_switch_hook:
    push {r0-r3, r12, lr}
    mov r0, r3
    mov r1, r4
    ldr r2, =DUG_STATE
    ldr r2, [r2, #DUG_ACTIVE]
    sub r2, r2, #1
    cmp r2, #4
    blls dug_switch_context
    bl autosave_leave
    mov r0, r4
    bl card_place               ; the card symbol's place on the screen to come (script_battery.s)
    pop {r0-r3, r12, lr}
    ldr r12, =0xC002D048
    blx r12
    ldr pc, =0xC0083D80
.pool
; r0 the screen shown, r1 the one to come. AUTO SAVE: leaving GLOBAL PARAMETERS (or PLUGIN RUNTIME behind it) while the Global
; values differ from the firmware's saved copy posts the Global save WRITE posts there; leaving the BLECH screen with settings
; whose checksum differs from the one taken on entering writes the settings file as WRITE does there.
autosave_leave:
    push {r4-r6, lr}
    ldr r4, =MENU_STATE
    ldr r2, [r4, #M_ON]
    cmp r2, #1
    bne autosave_out
    mov r5, r0
    mov r6, r1
    cmp r5, #MENU_SCREEN
    beq autosave_from_menu
    cmp r6, #MENU_SCREEN
    bne autosave_from_other
    bl menu_settings_crc
    str r0, [r4, #M_SNAP]
    b autosave_out
autosave_from_other:
    cmp r5, #9
    beq autosave_global
    b autosave_out
autosave_from_menu:
    ldr r0, =EGG_WORK           ; the egg's show ends first, so its colour of the display light never reaches the settings (script_egg.s)
    ldrb r1, [r0, #M_EGG]
    cmp r1, #1
    cmpne r1, #2
    bne autosave_menu_compare
    cmp r1, #1
    bleq egg_end
    ldr r0, =EGG_WORK
    mov r1, #0
    strb r1, [r0, #M_EGG]
autosave_menu_compare:
    ldr r2, [r4, #M_AS]
    cmp r2, #0
    beq autosave_out
    ldr r1, [r4, #M_SNAP]       ; 0: the BLECH screen came up without a switch seen, nothing to compare with
    cmp r1, #0
    beq autosave_menu_done
    bl menu_settings_crc
    ldr r1, [r4, #M_SNAP]
    cmp r0, r1
    beq autosave_menu_done
    ldr r5, [r4, #M_STATUS]     ; silent: the page shows no status for a save it did not ask for
    bl menu_settings_save       ; without a card into the flash (M_STATUS 0x45)
    ldr r0, [r4, #M_STATUS]
    cmp r0, #1
    cmpne r0, #0x45
    streq r5, [r4, #M_STATUS]
autosave_menu_done:
    ldr r2, [r4, #M_LEVEL]
    cmp r2, #M_LEVEL_GLOBAL
    bne autosave_out
    cmp r6, #9
    beq autosave_out
autosave_global:
    ldr r2, [r4, #M_AS]
    cmp r2, #0
    beq autosave_out
    ldr r0, =GLOBAL_LIVE
    ldr r0, [r0]
    cmp r0, #0
    beq autosave_out
    add r0, r0, #4
    ldr r1, =GLOBAL_SAVED
    mov r2, #0x100
autosave_compare:
    ldrb r3, [r0], #1
    ldrb r12, [r1], #1
    cmp r3, r12
    bne autosave_post
    subs r2, r2, #1
    bne autosave_compare
    b autosave_out
autosave_post:
    mov r0, #0xB
    mov r1, #0
    mov r2, #0
    ldr r12, =POST_COMMAND
    blx r12
autosave_out:
    pop {r4-r6, pc}
.pool
menu_hooks_end:

; ---- hooks of the group CUSTOMIZATION, each returns to the word behind the one it replaced.
; All of them give the firmware its way when the menu is not armed (EXIT at power-on), and the backlight ones also while
; the firmware dims the light for power save: that stays exactly as it is.
; 0xC0088284, the bottom LEDs (the level meter), called every 40 ms: r0 = LED manager, r1 = 1 meter on, 0 off.
; The stock function starts with `ldrb r3, [r0, #0xb98]` (the lock a plugin holds). r1 = 0 is the firmware's own
; switch off (Global power save with battery), it stays. Otherwise, with another look than the stock meter, the twelve
; channels are set the way the firmware does it (brightness into the target table, then 0xC00875F4), from the
; same smoothed level the meter uses (0xC0088220), so the colour follows the level.
; The firmware smooths the level only while it shows the meter; with r1 = 0 or a plugin's LED lock the hook smooths it, so
; korg.audio.level stays current.
led_meter_hook:
    cmp r1, #0
    beq led_meter_smooth
    ldrb r12, [r0, #0xb98]
    cmp r12, #0
    beq led_meter_armed
led_meter_smooth:
    push {r0-r3, r12, lr}
    ldr r2, =0xC033E4F4
    ldr r2, [r2]
    cmp r2, #0
    beq led_meter_smoothed
    sub sp, sp, #8
    ldrb r3, [r2, #0x13]
    mov r3, r3, lsl #24
    mov r3, r3, asr #23
    str r3, [sp]
    ldr r3, [r2, #0x14]
    mov r3, r3, asr #24
    mov r3, r3, lsl #1
    str r3, [sp, #4]
    mov r0, sp
    add r1, sp, #4
    bl 0xC0088220
    add sp, sp, #8
led_meter_smoothed:
    pop {r0-r3, r12, lr}
led_meter_armed:
    ldr r2, =MENU_STATE
    ldr r3, [r2, #M_ON]
    cmp r3, #1
    bne led_meter_pass
    cmp r1, #0
    beq led_meter_pass
    ldr r3, [r2, #M_LED_EFF]
    cmp r3, #0
    beq led_meter_pass
    ldrb r12, [r0, #0xb98]
    cmp r12, #0
    bne led_meter_pass
    push {r4-r10, lr}
    sub sp, sp, #8
    mov r4, r0
    mov r9, #256
    mov r10, #256
    cmp r3, #2
    beq led_meter_loop_start
    ldr r6, =0xC033E4F4
    ldr r6, [r6]
    mov r0, #0
    mov r1, #0
    cmp r6, #0
    beq led_meter_levels
    ldrb r0, [r6, #0x13]
    mov r0, r0, lsl #24
    mov r0, r0, asr #23
    ldr r1, [r6, #0x14]
    mov r1, r1, asr #24
    mov r1, r1, lsl #1
led_meter_levels:
    str r0, [sp]
    str r1, [sp, #4]
    mov r0, sp
    add r1, sp, #4
    bl 0xC0088220
    ldr r0, [sp]
    ldr r1, [sp, #4]
    ldr r3, =MENU_STATE
    ldr r3, [r3, #M_LED_EFF]
    cmp r3, #3
    beq led_meter_four
    mov r3, #191
    mul r2, r0, r0
    mov r2, r2, lsr #8
    mul r10, r2, r3
    mov r10, r10, lsr #8
    add r10, r10, #64
    mul r2, r1, r1
    mov r2, r2, lsr #8
    mul r9, r2, r3
    mov r9, r9, lsr #8
    add r9, r9, #64
led_meter_loop_start:
    ldr r6, =MENU_STATE
    add r6, r6, #M_LED_V
    mov r5, #0
    mov r7, #0
led_meter_loop:
    cmp r5, #6
    movlo r8, r9
    movhs r8, r10
    ldrb r2, [r6, r7]
    mul r3, r2, r8
    mov r3, r3, lsr #8
    cmp r3, #1                  ; never 1: see led_meter_four_loop
    moveq r3, #2
    add r0, r4, r5, lsl #3
    strb r3, [r0, #0x2ae]
    mov r0, r4
    add r1, r5, #0x4c
    mov r2, #0
    bl 0xC00875F4
    add r7, r7, #1
    cmp r7, #3
    moveq r7, #0
    add r5, r5, #1
    cmp r5, #12
    blo led_meter_loop
    add sp, sp, #8
    pop {r4-r10, pc}
; The meter in four colours (device 18.10.): per side the zone of its level as the firmware divides it (0 STILL, up to 70 LOW, up to
; 187 MID, above LOUD) gives the colour, the user's from the palette or, for a zone left at STOCK, the firmware's (white, blue,
; green, red). r0, r1 = the levels of the two sides (LEDs 6 to 11, 0 to 5).
led_meter_four:
    bl meter_rainbow
    mov r12, sp
    bl meter_colour
    mov r10, r2
    mov r0, r1
    add r12, sp, #4
    bl meter_colour
    mov r9, r2
    mov r5, #0
led_meter_four_loop:
    cmp r5, #6
    movlo r8, r9
    movhs r8, r10
    mov r0, r5
led_meter_mod3:
    cmp r0, #3
    subhs r0, r0, #3
    bhs led_meter_mod3
    ldrb r3, [r8, r0]
    cmp r3, #1                  ; never 1: 0xC00875F4 compares what it sent last with the message's mode byte (1 for these LEDs),
    moveq r3, #2                ; so after a 1 it sends nothing more and the channel sticks (emulator 22.10., the rainbow); meter_dedupe_hook
    ; fixes that, but passes on the loading screen and with EXIT held at power-on, so the rule stays
    add r0, r4, r5, lsl #3
    strb r3, [r0, #0x2ae]
    mov r0, r4
    add r1, r5, #0x4c
    mov r2, #0
    bl 0xC00875F4
    add r5, r5, #1
    cmp r5, #12
    blo led_meter_four_loop
    add sp, sp, #8
    pop {r4-r10, pc}
; r0 = level 0 to 255, r12 = 3 free bytes -> r2 = the three bytes (red, green, blue) of its colour. Keeps r1.
; A zone left at STOCK takes the colour of the LED pages when one is set, as bright as the level like the meter in our colour.
meter_colour:
    cmp r0, #0
    moveq r3, #0
    beq meter_zone
    cmp r0, #70
    movle r3, #1
    ble meter_zone
    cmp r0, #187
    movle r3, #2
    movgt r3, #3
meter_zone:
    ldr r2, =MENU_STATE
    sub r2, r2, #-MX_METER
    ldrb r2, [r2, r3]
    cmp r2, #METER_RAINBOW
    beq meter_zone_rainbow
    cmp r2, #METER_OFF
    moveq r2, #0                ; OFF: the palette's black
    beq meter_zone_palette
    cmp r2, #0
    bne meter_zone_palette
    ldr r2, =MENU_STATE
    ldr r2, [r2, #M_LED_V]
    bics r2, r2, #0xFF000000
    addeq r2, r3, #8            ; STOCK without a colour on the LED pages: the firmware's colour of the zone, behind the palette
    beq meter_zone_palette
    push {r1, r4}
    mul r3, r0, r0              ; 64 + level² * 191, as led_meter_hook does for the meter in our colour
    mov r3, r3, lsr #8
    mov r4, #191
    mul r0, r3, r4
    mov r0, r0, lsr #8
    add r0, r0, #64
    mov r1, #0
meter_zone_led:
    and r3, r2, #255
    mul r4, r3, r0
    mov r4, r4, lsr #8
    strb r4, [r12, r1]
    mov r2, r2, lsr #8
    add r1, r1, #1
    cmp r1, #3
    blo meter_zone_led
    mov r2, r12
    pop {r1, r4}
    bx lr
meter_zone_palette:
    ldr r0, =meter_palette
    add r2, r2, r2, lsl #1
    add r2, r0, r2
    bx lr
; RAINBOW of a zone (r3 = 0 STILL, else LOUD): the colour of its hue to the 3 bytes at r12 -> r2 = r12. Keeps r1.
; Round the wheel red, green, blue: three segments of 256 steps.
meter_zone_rainbow:
    ldr r2, =MENU_STATE
    cmp r3, #0
    ldrbeq r3, [r2, #MX_PHASE]
    ldrbne r3, [r2, #MX_LOUD_PHASE+1]
    push {r0, r1}
    add r3, r3, r3, lsl #1      ; 0 to 765: three segments of 256
    and r1, r3, #255            ; rising
    rsb r0, r1, #255            ; falling
    mov r3, r3, lsr #8
    mov r2, #0
    cmp r3, #1
    beq meter_rainbow_gb
    bhi meter_rainbow_br
    strb r0, [r12]              ; red to green
    strb r1, [r12, #1]
    strb r2, [r12, #2]
    b meter_rainbow_out
meter_rainbow_gb:               ; green to blue
    strb r2, [r12]
    strb r0, [r12, #1]
    strb r1, [r12, #2]
    b meter_rainbow_out
meter_rainbow_br:               ; blue to red
    strb r1, [r12]
    strb r2, [r12, #1]
    strb r0, [r12, #2]
meter_rainbow_out:
    mov r2, r12
    pop {r0, r1}
    bx lr
; The hues of RAINBOW, a step each tick (40 ms). STILL: three steps of 256, round the wheel in 86 ticks, about 3.4 s.
; LOUD: a round a bar (four beats) at the tempo, the hue in 1/256 steps: tempo/10 BPM / 60 * 0.04 s / 4 * 65536 = tempo * 1.0923,
; at 128 BPM 1.9 s a round. Keeps r0 and r1.
meter_rainbow:
    ldr r2, =MENU_STATE
    ldrb r3, [r2, #MX_METER]
    cmp r3, #METER_RAINBOW
    ldrbeq r3, [r2, #MX_PHASE]
    addeq r3, r3, #3
    strbeq r3, [r2, #MX_PHASE]
    ldrb r3, [r2, #MX_METER+3]
    cmp r3, #METER_RAINBOW
    bxne lr
    push {r0, r1}
    ldr r0, =HW_TEMPO
    ldr r0, [r0]                ; tenths of a BPM
    ldr r1, =4474               ; * 1.0923: * 4474 >> 12
    mul r3, r0, r1
    mov r3, r3, lsr #12
    ldrb r0, [r2, #MX_LOUD_PHASE]
    ldrb r1, [r2, #MX_LOUD_PHASE+1]
    orr r0, r0, r1, lsl #8
    add r0, r0, r3
    strb r0, [r2, #MX_LOUD_PHASE]
    mov r0, r0, lsr #8
    strb r0, [r2, #MX_LOUD_PHASE+1]
    pop {r0, r1}
    bx lr
led_meter_pass:
    ldrb r3, [r0, #0xb98]
    ldr pc, =0xC0088288
.pool
; 0xC0016C98, 0xC0016CE0, 0xC0016D28: the firmware's red, green and blue backlight pin, r0 = GPIO, r1 = 1 on. The firmware
; calls them with 1 wherever its normal light is due (start, back from power save), here a channel the settings keep dark
; stays off. Each starts with `push {fp, lr}`.
bl_set_red:
    ldr r2, =objects_test_mode
    ldrb r3, [r2]
    cmp r3, #0
    movne r1, #0
    bne bl_red_go
    ldr r2, =MENU_STATE
    ldr r3, [r2, #M_ON]
    cmp r3, #1
    bne bl_red_boot
    ldr r3, =BL_DIM_FLAG
    ldrb r3, [r3]
    cmp r3, #0
    bne bl_red_go
    ldr r3, [r2, #M_BL_ON]
    tst r3, #0x08
    moveq r1, #0
bl_red_go:
    push {fp, lr}
    ldr pc, =0xC0016C9C
.pool
bl_set_green:
    ldr r2, =objects_test_mode
    ldrb r3, [r2]
    cmp r3, #0
    movne r1, #0
    bne bl_green_go
    ldr r2, =MENU_STATE
    ldr r3, [r2, #M_ON]
    cmp r3, #1
    bne bl_green_boot
    ldr r3, =BL_DIM_FLAG
    ldrb r3, [r3]
    cmp r3, #0
    bne bl_green_go
    ldr r3, [r2, #M_BL_ON]
    tst r3, #0x10
    moveq r1, #0
bl_green_go:
    push {fp, lr}
    ldr pc, =0xC0016CE4
.pool
bl_set_blue:
    ldr r2, =objects_test_mode
    ldrb r3, [r2]
    cmp r3, #0
    movne r1, #0
    bne bl_blue_go
    ldr r2, =MENU_STATE
    ldr r3, [r2, #M_ON]
    cmp r3, #1
    bne bl_blue_boot
    ldr r3, =BL_DIM_FLAG
    ldrb r3, [r3]
    cmp r3, #0
    bne bl_blue_go
    ldr r3, [r2, #M_BL_ON]
    tst r3, #0x20
    moveq r1, #0
bl_blue_go:
    push {fp, lr}
    ldr pc, =0xC0016D2C
.pool
; 0xC00289F4, the firmware's dim routine, called from the 2 kHz timer interrupt (0xC0025B60): `push {r4, r5, r6, lr}`.
; A backlight colour with a level between 1 and 14 is a software PWM of 16 ticks (8 ms, 125 Hz): at tick 0 the pins of all
; lit channels go on, the pin of a channel goes off at the tick that equals its level (M_BL_CLR, a byte per channel). Levels 0 and 15 and
; the stock white need no PWM (M_BL_PWM is 0, nothing here runs). Not while the firmware dims.
bl_pwm_hook:
    ldr r2, =objects_test_mode      ; the test mode keeps the light off: no dimming, no PWM
    ldrb r3, [r2]
    cmp r3, #0
    bxne lr
    ldr r2, =MENU_STATE
    ldr r3, [r2, #M_ON]
    cmp r3, #1
    bne bl_pwm_pass
    ldr r3, =BL_DIM_FLAG
    ldrb r3, [r3]
    cmp r3, #0
    beq bl_pwm_normal
    ldrb r3, [r2, #MX_SAVE]     ; power save dims: with SAVE LIGHT the light of the colour at that intensity, else the firmware's dim
    cmp r3, #0
    beq bl_pwm_save_none
    push {r4, r5, r6, r7, r8, lr}
    mov r5, r2
    ldrb r6, [r5, #MX_SAVE_ON]
    sub r7, r5, #-MX_SAVE_CLR
    b bl_pwm_run
bl_pwm_normal:
    ldr r3, [r2, #M_BL_PWM]
    cmp r3, #0
    beq bl_pwm_pass
    push {r4, r5, r6, r7, r8, lr}
    mov r5, r2
    ldr r6, [r5, #M_BL_ON]
    add r7, r5, #M_BL_CLR
bl_pwm_run:
    ldr r4, [r5, #M_BL_N]
    add r4, r4, #1
    and r4, r4, #15
    str r4, [r5, #M_BL_N]
    cmp r4, #0
    bne bl_pwm_clear
    ldr r0, =GPIO_BASE
    mov r1, #0
    mov r2, #3
    eor r3, r6, #0x38           ; the pins that stay dark (the firmware's dim may have left one on)
    bl GPIO_WRITE
    ldr r0, =GPIO_BASE
    mov r1, #1
    mov r2, #3
    mov r3, r6
    bl GPIO_WRITE
    b bl_pwm_done               ; no pin goes off at tick 0 (a level is 1 to 14; a byte of 0 is a channel without PWM)
bl_pwm_clear:
    mov r3, #0
    ldrb r2, [r7]
    cmp r2, r4
    orreq r3, r3, #0x08
    ldrb r2, [r7, #1]
    cmp r2, r4
    orreq r3, r3, #0x10
    ldrb r2, [r7, #2]
    cmp r2, r4
    orreq r3, r3, #0x20
    cmp r3, #0
    beq bl_pwm_done
    ldr r0, =GPIO_BASE
    mov r1, #0
    mov r2, #3
    bl GPIO_WRITE
bl_pwm_done:
    pop {r4, r5, r6, r7, r8, pc}   ; the firmware's dim routine would only return (not dimming) or is replaced (SAVE LIGHT)
bl_pwm_save_none:               ; the firmware's dim, unless IDLE POWER SAVE went dark (script_idle.s): then no pin lights
    ldr r3, =IDLE
    ldrb r3, [r3, #IS_STAGE]
    cmp r3, #4
    bne bl_pwm_pass
    push {r4, r5, r6, r7, r8, lr}
    mov r5, r2
    mov r6, #0
    add r7, r5, #M_BL_CLR
    b bl_pwm_run
bl_pwm_pass:
    push {r4, r5, r6, lr}
    ldr pc, =0xC00289F8
.pool
; 0xC00161A4, the display's page write: after the commands that select the page and the column (0xB0 + page, 0x40, 0x10, 0x00,
; the data line is still low) the stock code runs `ldr r3, [fp, #-0x10]` (the display object). When the settings want the other
; polarity than the one sent last, the controller gets 0xA7 (display reversed: dark and clear swap) or 0xA6 (normal) here, once.
; Nothing else is ever sent: with the menu not armed (EXIT at power-on) the hook does nothing, otherwise it only compares
; two words once the polarity is sent (the default is ON, so the first page write after the settings are read sends 0xA7, none while
; they are read: M_INV_HW is -1 from menu_arm to the end of menu_settings_load). The firmware never sends either command itself.
lcd_invert_hook:
    ldr r2, =objects_test_mode      ; the test mode switches the display off (0xAE) and back on (0xAF), once each
    ldrb r3, [r2]
    ldr r2, =HOOK_CARD+RM_LCD_AT
    ldr r1, [r2]
    cmp r3, #0
    ldr r3, =RM_LCD_OFF
    beq lcd_test_back
    cmp r1, r3
    beq lcd_test_done
    str r3, [r2]
    mov r1, #0xAE
    b lcd_test_send
lcd_test_back:
    cmp r1, r3
    bne lcd_test_done
    mov r3, #0
    str r3, [r2]
    mov r1, #0xAF
lcd_test_send:
    push {r4, lr}
    ldr r0, [fp, #-0x10]
    bl LCD_SEND
    pop {r4, lr}
lcd_test_done:
    ldr r2, =MENU_STATE
    ldr r3, [r2, #M_ON]
    cmp r3, #1
    bne lcd_invert_pass
    ldr r3, [r2, #M_INV]
    ldr r1, [r2, #M_INV_HW]
    cmn r1, #1                      ; the settings are being read (menu_arm): the default must not flash before the file says OFF
    beq lcd_invert_pass
    cmp r3, r1
    beq lcd_invert_pass
    str r3, [r2, #M_INV_HW]
    push {r4, lr}
    cmp r3, #0
    movne r1, #0xA7
    moveq r1, #0xA6
    ldr r0, [fp, #-0x10]
    bl LCD_SEND
    pop {r4, lr}
lcd_invert_pass:
    ldr r3, [fp, #-0x10]
    ldr pc, =LCD_PAGE_HOOK_BACK
.pool
; 0xC0087608, in the LED manager's send function 0xC00875F4 (r0 = r4 manager, r1 LED, r2 force) behind the check of the lock
; a plugin holds: `cmp r2, #0`. For the twelve meter LEDs (0x4C to 0x57) the message goes out only when what the panel would
; get changed: brightness (0 while the firmware's power save darkens them, [manager+0xb78]) and the message's second byte
; (manager + 0x4F + 8 * LED), kept per LED in METER_SENT with bit 16 set (FF matches nothing). Korg's own comparison takes
; the wanted value's mode byte for the sent brightness and so sends nearly every time, about 22 times a second per LED. A
; forced send (lock released, test mode, korg.led refresh) always goes out and refreshes the word. With the menu not armed
; (EXIT at power-on) nothing changes, nor while there is no screen yet or the loading screen (0) is up: the sample loader at
; the start polls the card and is scheduled again sooner while the panel's UART interrupts come, so without them it took
; 51 ms longer in the emulator. Those sends go out unchecked and forget the LED's word, as does a plugin's korg.led on it
; (script_led_try_send), so the next send after them goes out again. The send path from 0xC008764C reads r1, r3 and r4 only.
meter_dedupe_hook:
    sub r12, r1, #0x4c
    cmp r12, #11
    bhi meter_dedupe_pass
    ldr r0, =MENU_STATE
    ldr r0, [r0, #M_ON]
    cmp r0, #1
    bne meter_dedupe_pass
    ldr r0, =SCREEN_MANAGER
    ldr r0, [r0]
    cmp r0, #0
    cmnne r0, #1
    beq meter_dedupe_forget
    ldr r0, [r0, #0x2c]
    cmp r0, #0
    beq meter_dedupe_forget
    add r3, r4, r1, lsl #3
    ldrb r0, [r4, #0xb78]
    cmp r0, #0
    ldrbeq r0, [r3, #0x4e]
    movne r0, #0
    ldrb r3, [r3, #0x4f]
    orr r0, r0, r3, lsl #8
    orr r0, r0, #0x10000
    ldr r3, =METER_SENT
    add r3, r3, r12, lsl #2
    ldr r12, [r3]
    cmp r2, #0
    bne meter_dedupe_send
    cmp r0, r12
    popeq {r3, r4, r5, pc}
meter_dedupe_send:
    str r0, [r3]
    add r3, r1, #9              ; the send path reads r3 = LED + 9
    ldr pc, =0xC008764C
meter_dedupe_forget:
    ldr r0, =METER_SENT
    mvn r3, #0                  ; r3 is set again at 0xC008760C
    str r3, [r0, r12, lsl #2]
meter_dedupe_pass:
    cmp r2, #0
    ldr pc, =0xC008760C
.pool
look_hooks_end:

; ---- the screen
; Table entry 45, factory(arg): an object of 52 bytes, built like Global's.
menu_factory:
    push {r4, lr}
    mov r0, #52
    bl 0xC0028DCC
    mov r4, r0
    bl menu_construct
    mov r0, r4
    pop {r4, pc}

; r0 = object. Global's constructor (0xC0064C30), with our vtable, tab text,
; counter and first page.
menu_construct:
    ldr r2, =MENU_VTABLE
    mov r3, #0
    push {r0, r1, r4, r5, r6, r7, r8, lr}
    str r3, [r0, #0x4]
    str r3, [r0, #0x8]
    str r3, [r0, #0xc]
    str r3, [r0, #0x10]
    str r3, [r0, #0x14]
    str r3, [r0, #0x18]
    strb r3, [r0, #0x1c]
    strb r3, [r0, #0x1d]
    str r3, [r0, #0x2c]
    strb r3, [r0, #0x30]
    str r2, [r0]
    mov r4, r0
    bl 0xC00431B8
    add r5, sp, #8
    add r6, r4, #16
    mov r0, #56
    bl 0xC0028DCC
    mov r7, r0
    bl 0xC0085464
    str r7, [r5, #-0x4]!
    mov r0, r6
    mov r1, r5
    bl 0xC00614FC
    bl 0xC00431B8
    cmp r0, #0
    addne r8, r0, #4
    moveq r8, r0
    mov r0, #204
    bl 0xC0028DCC
    mov r1, r8
    mov r7, r0
    bl 0xC00856C0
    mov r1, r5
    str r7, [r4, #0x24]
    mov r0, r6
    str r7, [sp, #0x4]
    bl 0xC00614FC
    mov r0, #60
    bl 0xC0028DCC
    ldr r1, =menu_tab
    mov r7, r0
    bl 0xC0085218
    ldr r3, =MENU_STATE
    str r7, [r3, #M_TABW]
    mov r1, r5
    mov r0, r6
    str r7, [sp, #0x4]
    bl 0xC00614FC
    bl menu_enter_page
    mov r0, #84
    bl 0xC0028DCC
    mov r7, r0
    bl menu_counter_args
    mov r0, r7
    bl 0xC008A83C
    ldr r3, =MENU_STATE
    mov r2, #0
    str r2, [r3, #M_RAW]
    mov r0, r6
    mov r1, r5
    str r7, [r4, #0x28]
    str r7, [sp, #0x4]
    bl 0xC00614FC
    ldr r3, =MENU_STATE         ; CUT and CUT BY: the firmware's part number widget ("Part:01"), as on the Part menu's pages
    ldr r3, [r3, #M_LEVEL]
    cmp r3, #M_LEVEL_CUT
    bne menu_construct_browser
    mov r0, #0x5C
    bl 0xC0028DCC
    mov r7, r0
    bl CUT_PART_WIDGET
    mov r0, r6
    mov r1, r5
    str r7, [sp, #0x4]
    bl 0xC00614FC
menu_construct_browser:
    mov r0, #56                 ; the browser's widget, last so it draws over the text lines (menu_brw_draw)
    bl 0xC0028DCC
    mov r7, r0
    bl 0xC0085464               ; built as the EDIT widget, then given the class with our draw slot
    ldr r2, [r7]
    ldr r3, =MENU_STATE+M_BRW_VT
    mov r12, #0
menu_brw_class:
    ldr r1, [r2, r12, lsl #2]
    str r1, [r3, r12, lsl #2]
    add r12, r12, #1
    cmp r12, #BRW_VT_WORDS
    blo menu_brw_class
    ldr r1, =menu_brw_draw
    str r1, [r3, #8]
    str r3, [r7]
    mov r0, r6
    mov r1, r5
    str r7, [sp, #0x4]
    bl 0xC00614FC
    ldr r0, =MENU_STATE         ; SPLASH IMPORT reads the folder again once the screen is up
    mov r1, #0
    strb r1, [r0, #M_SPLASH_CACHE]
    mov r0, r4
    bl menu_show
    bl se_pads                  ; level 9: the pads lit as on SAMPLE EDIT's own pages (script_sample_edit.s)
    mov r0, r4
    add sp, sp, #8
    pop {r4, r5, r6, r7, r8, pc}
.pool

; r0 = object. Fills the three text lines and the counter for the current page.
menu_show:
    push {r4, r5, lr}
    mov r4, r0
    ldr r5, =MENU_STATE
    mov r0, #0                  ; any other key between them: the MENU presses for the egg count from 0 again
    ldr r1, =EGG_WORK
    strb r0, [r1, #M_EGG_N]
    ldr r0, [r5, #M_PAGE]
    bl menu_texts
    bl menu_tab_text
    bl menu_desc_frame
    bl menu_brw_fill
    ldr r0, [r4, #0x24]
    add r1, r5, #M_TITLE
    bl menu_brw_text
    bl 0xC00857E4
    ldr r0, [r4, #0x24]
    add r1, r5, #M_VALUE
    bl menu_brw_text
    bl 0xC0085828
    ldr r0, [r4, #0x24]
    add r1, r5, #M_LINE3
    bl menu_brw_text
    bl 0xC0085888
    bl menu_counter_args
    ldr r0, [r4, #0x28]
    bl 0xC008A8A8
    mov r2, #0
    str r2, [r5, #M_RAW]
    bl menu_brw_mark
    ldr r0, [r5, #M_PAGE]       ; the firmware's ORIG badge (the text lines' widget draws it at the same place as on its own pages)
    bl menu_kind
    bl menu_orig_flag
    ldr r1, [r4, #0x24]
    strb r0, [r1, #0x49]
    mov r0, #1
    strb r0, [r1, #0x14]
    pop {r4, r5, pc}
.pool

; r0 = the kind of a page -> r0 = 1 when the setting the page shows is the one the file holds (menu_orig_snap), 0 when it was changed
; or the page shows no setting. Builds the record of the settings as they are (menu_settings_crc leaves it in MENU_FILE_A) and
; compares the bits of orig_masks for that kind: byte 5, byte 7, byte 6, the flags word and the look word of the record.
menu_orig_flag:
    cmp r0, #67                 ; SAMPLE EDIT's pages of level 9: against the firmware's snapshot of the sample (script_sample_edit.s)
    beq se_orig
    push {r4, r5, lr}
    mov r4, r0
    sub r0, r4, #64
    cmp r0, #2
    bls menu_orig_tube
    cmp r4, #76
    cmpne r4, #78
    beq menu_orig_version
    ldr r5, =orig_masks
menu_orig_find:
    ldrb r0, [r5]
    cmp r0, #0xFF
    beq menu_orig_no
    cmp r0, r4
    addne r5, r5, #12
    bne menu_orig_find
    bl menu_settings_crc
    ldr r0, =MENU_FILE_A
    ldr r1, =MENU_FILE_B
    ldrb r2, [r0, #5]
    ldrb r3, [r1, #5]
    eor r2, r2, r3
    ldrb r3, [r5, #1]
    ands r2, r2, r3
    bne menu_orig_no
    ldrb r2, [r0, #7]
    ldrb r3, [r1, #7]
    eor r2, r2, r3
    ldrb r3, [r5, #2]
    ands r2, r2, r3
    bne menu_orig_no
    ldrb r2, [r0, #6]
    ldrb r3, [r1, #6]
    eor r2, r2, r3
    ldrb r3, [r5, #3]
    ands r2, r2, r3
    bne menu_orig_no
    ldr r2, [r0, #12]
    ldr r3, [r1, #12]
    eor r2, r2, r3
    ldr r3, [r5, #4]
    ands r2, r2, r3
    bne menu_orig_no
    ldr r2, [r0, #16]
    ldr r3, [r1, #16]
    eor r2, r2, r3
    ldr r3, [r5, #8]
    ands r2, r2, r3
    bne menu_orig_no
    mov r0, #1
    pop {r4, r5, pc}
menu_orig_no:
    mov r0, #0
    pop {r4, r5, pc}
; USB AUDIO (76) and TOUCH BPM SYNC (78): the file's version says them
menu_orig_version:
    ldr r1, =MENU_FILE_B
    ldrb r0, [r1, #4]
    and r0, r0, #0x1F
    bl menu_version_read
    cmp r4, #76
    moveq r3, r1
    movne r3, r2
    ldreq r2, =USB_AUDIO
    ldreq r2, [r2, #UA_SET]
    ldrne r2, =TS_SETTING
    ldrne r2, [r2]
    b menu_orig_tube_cmp
; TUBE (64): ON or OFF as stored; TUBE DRIVE (65): the step the page shows (M_TUBE_DRIVE, the default before one was set) as stored,
; the default when the file holds TUBE OFF (a step set while OFF is not kept); TUBE ASYM (66): bits 5 to 7 of byte 4
menu_orig_tube:
    ldr r1, =MENU_FILE_B
    cmp r4, #66
    beq menu_orig_tube_asym
    ldrb r3, [r1, #7]
    movs r3, r3, lsr #FLAGS2_TUBE_SHIFT
    cmp r4, #64
    ldr r1, =MENU_STATE
    beq menu_orig_tube_on
    cmp r3, #0
    moveq r3, #TUBE_DEFAULT
    ldrb r2, [r1, #M_TUBE_DRIVE]
    cmp r2, #0
    moveq r2, #TUBE_DEFAULT
    b menu_orig_tube_cmp
menu_orig_tube_on:
    ldrb r2, [r1, #MX_FLAGS2]
    ands r2, r2, #FLAGS2_TUBE
    movne r2, #1
    cmp r3, #0
    movne r3, #1
    b menu_orig_tube_cmp
menu_orig_tube_asym:
    ldrb r3, [r1, #4]
    mov r3, r3, lsr #TUBE_ASYM_SHIFT
    ldr r1, =MENU_STATE
    ldrb r2, [r1, #M_TUBE_ASYM]
menu_orig_tube_cmp:
    cmp r2, r3
    moveq r0, #1
    movne r0, #0
    pop {r4, r5, pc}
.pool
; per kind (menu_texts_fill): the kind, the bits of byte 5, the bits of byte 7, the bits of byte 6, then the bits of the flags word and of the look word of the settings record
orig_masks:
    .byte 0, 0, 0, 0                  ; PLUGIN RUNTIME: bit 0 of the flags
    .word 0x00000001, 0
    .byte 1, 0, 0, 0                  ; MFX 2: bit 1
    .word 0x00000002, 0
    .byte 7, 0, 0, 0                  ; bottom LEDs: bits 0 to 1 of the look word
    .word 0, 0x00000003
    .byte 8, 0, 0, 0                  ; LED HUE, SAT, BRIGHT: the three levels of the LED colour, bits 4 to 15 of the look word
    .word 0, 0x0000FFF0
    .byte 9, 0, 0, 0
    .word 0, 0x0000FFF0
    .byte 10, 0, 0, 0
    .word 0, 0x0000FFF0
    .byte 11, 0, 0, 0                 ; the same for the backlight, bits 16 to 27
    .word 0, 0x0FFF0000
    .byte 12, 0, 0, 0
    .word 0, 0x0FFF0000
    .byte 13, 0, 0, 0
    .word 0, 0x0FFF0000
    .byte 14, 0, 0, 0                 ; DISPLAY INVERT: bit 28 of the look word
    .word 0, 0x10000000
    .byte 18, 0, 0, 0                 ; PATTERN CONFIRM: bit 2 of the flags
    .word 0x00000004, 0
    .byte 20, 0, 0, 0                 ; TAP MOTION: bits 3 and 5
    .word 0x00000028, 0
    .byte 21, 0, 0, 0                 ; NOTE ASSIST: bit 4
    .word 0x00000010, 0
    .byte 24, 0, 0, 0                 ; PAD COLOR: bits 2 to 3 of the look word
    .word 0, 0x0000000C
    .byte 25, 0, 0, 0                 ; SELECT COLOR: bits 29 to 30
    .word 0, 0x60000000
    .byte 26, 0, 0, 0                 ; INTENSITY: bits 8 to 11 of the flags
    .word 0x00000F00, 0
    .byte 27, 0, 0, 0                 ; DISPLAY LIGHT (SAVE LIGHT): bits 12 to 15
    .word 0x0000F000, 0
    .byte 28, 2, 0, 0                 ; the meter's colours, colour n at bits 16 + 3n; STILL also has bit 30 and bit 1 of byte 5 (OFF)
    .word 0x40070000, 0
    .byte 29, 0, 0, 0
    .word 0x00380000, 0
    .byte 30, 0, 0, 0
    .word 0x01C00000, 0
    .byte 31, 1, 0, 0                 ; LOUD also has bit 0 of byte 5 (RAINBOW)
    .word 0x0E000000, 0
    .byte 32, 0, 0, 0                 ; OVERLAP: bits 28 to 29 of the flags
    .word 0x30000000, 0
    .byte 34, 0, 0, 0                 ; LED DIMMING: bits 6 to 7 and 31 of the flags, bit 31 of the look word
    .word 0x800000C0, 0x80000000
    .byte 44, 4, 0, 0                 ; STEREO 1 PAD: bit 2 of byte 5
    .word 0, 0
    .byte 45, 8, 0, 0                 ; LAST PATTERN: bit 3
    .word 0, 0
    .byte 48, 16, 0, 0                ; KEY PADS: bit 4
    .word 0, 0
    .byte 49, 32, 0, 0                ; FILTER TOGGLE: bit 5
    .word 0, 0
    .byte 51, 128, 0, 0               ; AUTO SAVE: bit 7
    .word 0, 0
    .byte 53, 64, 0, 0                ; KNOB LEDS: bit 6
    .word 0, 0
    .byte 59, 0, FLAGS2_LOAD_METER, 0 ; LOAD METER: bit 0 of byte 7
    .word 0, 0
    .byte 60, 0, FLAGS2_IDLE_OFF, IDLE_BATT_BIT ; IDLE SAVE: bit 1 of byte 7 OFF, bit 7 of byte 6 BATTERY ONLY
    .word 0, 0
    .byte 61, 0, FLAGS2_GLIDE_CHAIN, 0 ; GLIDE CHAIN: bit 2 of byte 7
    .word 0, 0
    .byte 62, 0, FLAGS2_GLIDE_SWITCH, 0 ; GLIDE SWITCH: bit 3 of byte 7
    .word 0, 0
    .byte 63, 0, FLAGS2_BATT_OFF, 0 ; BATTERY %: bit 4 of byte 7, set is OFF
    .word 0, 0
    .byte 0xFF, 0, 0, 0

; ---- the list of the plugins (level 5) and SPLASH IMPORT as the firmware's file browser (DATA UTILITY, IMPORT SAMPLE: screen 39)
; The page keeps its header (tab, counter "n/N", EDIT and the status icons); the three text lines are handed an empty text and a widget of our own,
; the last of the screen, draws the rows over them with the firmware's drawing functions at the places its browser uses (the list at
; 0xC0085BB4, the cursor at 0xC0085B0C, the scroll bar at 0xC0085A0C): three rows in the big font, the file icon in front of the name,
; the name without its extension and cut as the firmware cuts it (12 characters and ".." when longer than 14), the cursor triangle on
; the left edge, the scroll bar on the right. Keys and dial move the cursor. A plugin that is not running has a blank page icon (no lines);
; what the old value line said beyond ON and OFF (ENTER=ALLOW, a fault and its line, what was done) stands under the rows in the
; small font. An empty folder of SPLASH IMPORT shows NO .BMP FILE where the firmware shows NO FILE.

; r5 = MENU_STATE, after menu_texts. Fills the rows of the browser, or switches it off on any other page (the screen is then drawn
; again as a whole, so nothing of the rows stays). Clobbers r0 to r3 and r12.
menu_brw_fill:
    push {r4, r6-r11, lr}
    ldrb r9, [r5, #M_BRW_ON]
    mov r0, #0
    strb r0, [r5, #M_BRW_NOTE]
    ldr r1, [r5, #M_LEVEL]
    cmp r1, #M_LEVEL_PLUGIN
    beq menu_brw_plugins
    ldr r0, [r5, #M_PAGE]
    bl menu_kind
    cmp r0, #22                 ; SPLASH IMPORT once ENTER opened its browser
    bne menu_brw_not_splash
    ldrb r0, [r5, #M_SPLASH_OPEN]
    cmp r0, #0
    bne menu_brw_splash
    b menu_brw_off
menu_brw_not_splash:
    cmp r0, #68                 ; IMPORT SAMPLE while it lists the .wav files (ENTER opened it, M_SPLASH_OPEN)
    bne menu_brw_off
    ldrb r0, [r5, #M_SPLASH_OPEN]
    cmp r0, #0
    beq menu_brw_off
    ldrb r0, [r5, #M_IS_STEP]
    cmp r0, #0
    beq menu_brw_splash
    b menu_brw_off_keep         ; on the number the browser stays open behind it
menu_brw_off:
    mov r0, #0
    strb r0, [r5, #M_SPLASH_OPEN]   ; any other page closes the browser of SPLASH IMPORT and IMPORT SAMPLE
menu_brw_off_keep:
    mov r0, #0
    strb r0, [r5, #M_SPLASH_CACHE]
    strb r0, [r5, #M_BRW_ON]
    cmp r9, #0
    ldrne r1, =SCREEN_MANAGER
    ldrne r1, [r1]
    movne r0, #1
    strbne r0, [r1, #UI_REDRAW_AT]
    pop {r4, r6-r11, pc}
menu_brw_plugins:               ; the value line goes under the rows when it says more than ON or OFF
    mov r0, #0
    strb r0, [r5, #M_SPLASH_CACHE]
    add r0, r5, #M_VALUE
    ldr r1, =str_on
    bl menu_brw_same
    cmp r0, #0
    addeq r0, r5, #M_VALUE
    ldreq r1, =str_off
    bleq menu_brw_same
    cmp r0, #0
    addeq r0, r5, #M_BRW_NOTE
    addeq r1, r5, #M_VALUE
    bleq menu_copy
    bl menu_page_count
    mov r6, r0
    ldr r7, [r5, #M_PAGE]
    mov r8, #1
    b menu_brw_rows
menu_brw_splash:                ; the value line goes under the rows only when it says what ENTER did
    ldr r0, [r5, #M_STATUS]
    cmp r0, #0
    addne r0, r5, #M_BRW_NOTE
    addne r1, r5, #M_VALUE
    blne menu_copy
    bl splash_cache             ; menu_text_splash_pick has read the folder and kept M_SPLASH_SEL within it
    mov r6, r0
    ldr r7, [r5, #M_SPLASH_SEL]
    mov r8, #0
menu_brw_rows:
    cmp r6, #0
    moveq r0, #2
    movne r0, #1
    strb r0, [r5, #M_BRW_ON]
    str r6, [r5, #M_BRW_N]
    str r7, [r5, #M_BRW_SEL]
    ldr r10, [r5, #M_BRW_TOP]   ; the cursor moves within the three rows, the list moves when it would leave them
    cmp r7, r10
    movlo r10, r7
    sub r0, r7, #2
    cmp r10, r0
    movlt r10, r0
    subs r0, r6, #3
    movmi r0, #0
    cmp r10, r0
    movgt r10, r0
    str r10, [r5, #M_BRW_TOP]
    add r11, r5, #M_BRW_ROWS
    ldrb r0, [r5, #M_PSEL]      ; menu_kind sets M_PSEL to each row it is asked about; the page's own stays
    push {r0}
    mov r4, #0
menu_brw_row:
    add r0, r10, r4
    mov r1, #0
    strb r1, [r11]
    strb r1, [r11, #1]
    cmp r0, r6
    bhs menu_brw_row_next
    cmp r8, #0
    beq menu_brw_row_bmp
    mov r9, r0
    bl menu_kind
    cmp r0, #47                 ; LIST FULL: a row without an icon
    ldreq r1, =str_list_full
    moveq r2, #0
    beq menu_brw_row_name
    mov r0, r9
    bl menu_psel_name
    push {r1}
    mov r0, r9
    bl menu_entry
    pop {r1}
    mov r2, #BRW_HOLLOW+BRW_FILE
    cmp r0, #0
    beq menu_brw_row_name
    ldr r3, [r0, #SCRIPT_ENTRY_STATE]
    cmp r3, #SCRIPT_STATE_ARMED
    moveq r2, #BRW_FILE
    b menu_brw_row_name
menu_brw_row_bmp:
    cmp r0, #SPLASH_CACHED
    bhs menu_brw_row_card
    mov r1, r0
    ldr r2, =HOOK_CARD+LIST_TITLES
    add r2, r2, r0, lsl #4
    ldrb r2, [r2, #15]
    tst r2, #TITLE_UPPER
    movne r2, #BRW_UPPER
    bne menu_brw_row_icon
    tst r2, #TITLE_FOLDER
    movne r2, #BRW_FOLDER
    moveq r2, #BRW_FILE+BRW_NOEXT
menu_brw_row_icon:
    strb r2, [r11]
    add r0, r11, #1
    mov r2, #1
    bl splash_cached_text
    b menu_brw_row_next
menu_brw_row_card:              ; behind the names kept: read from the folder
    bl splash_pick
    mov r1, r2
    cmp r3, #1
    moveq r2, #BRW_FOLDER
    movne r2, #BRW_FILE+BRW_NOEXT
menu_brw_row_name:
    strb r2, [r11]
    add r0, r11, #1
    bl menu_brw_cut
menu_brw_row_next:
    add r11, r11, #BRW_ROW
    add r4, r4, #1
    cmp r4, #3
    blo menu_brw_row
    pop {r0}
    strb r0, [r5, #M_PSEL]
    ldrb r0, [r5, #M_BRW_ON]
    cmp r0, #2                  ; the empty folder says only that it is empty
    moveq r0, #0
    strbeq r0, [r5, #M_BRW_NOTE]
    pop {r4, r6-r11, pc}
.pool

; r1 = one of the three text lines -> r1 = an empty text while the browser shows (the lines keep what the page says). Clobbers r2.
menu_brw_text:
    ldrb r2, [r5, #M_BRW_ON]
    cmp r2, #0
    ldrne r1, =str_brw_none
    bx lr

; r0, r1 = two zero ended texts -> r0 = 1 when they are the same, else 0. Clobbers r2 and r3.
menu_brw_same:
    ldrb r2, [r0], #1
    ldrb r3, [r1], #1
    cmp r2, r3
    movne r0, #0
    bxne lr
    cmp r2, #0
    bne menu_brw_same
    mov r0, #1
    bx lr

; r0 = destination, r1 = a name, r2 = the row's icon byte (BRW_NOEXT: the name loses its extension). Copies the name as the firmware's
; browser shows it: at most 14 characters, a longer one cut to 12 and "..". Clobbers r0 to r3 and r12.
menu_brw_cut:
    mov r3, #0
menu_brw_cut_len:
    ldrb r12, [r1, r3]
    cmp r12, #0
    addne r3, r3, #1
    bne menu_brw_cut_len
    tst r2, #BRW_NOEXT
    beq menu_brw_cut_go
    mov r2, r3
menu_brw_cut_dot:
    subs r2, r2, #1
    bmi menu_brw_cut_go
    ldrb r12, [r1, r2]
    cmp r12, #0x2E               ; '.'
    bne menu_brw_cut_dot
    mov r3, r2
menu_brw_cut_go:
    cmp r3, #14
    movhi r2, #12
    movls r2, r3
menu_brw_cut_copy:
    subs r2, r2, #1
    ldrbpl r12, [r1], #1
    strbpl r12, [r0], #1
    bpl menu_brw_cut_copy
    cmp r3, #14
    movhi r12, #0x2E
    strbhi r12, [r0], #1
    strbhi r12, [r0], #1
    mov r12, #0
    strb r12, [r0]
    bx lr

; r4 = the screen object: flags the browser's widget (the one of our class among the object's widgets) to draw at the next frame.
menu_brw_mark:
    ldr r0, [r4, #0x10]
    ldr r1, [r4, #0x14]
    ldr r2, =MENU_STATE+M_BRW_VT
menu_brw_mark_loop:
    cmp r0, r1
    bxhs lr
    ldr r3, [r0], #4
    cmp r3, #0
    beq menu_brw_mark_loop
    ldr r12, [r3]
    cmp r12, r2
    bne menu_brw_mark_loop
    mov r12, #1
    strb r12, [r3, #0x14]
    bx lr
.pool

; this = r0, the browser's widget: slot 2 of its class, called every frame by the screen manager after the text lines (it sets the
; flag at +0x14 of every widget when it draws the whole screen, menu_brw_mark sets it when the page changed). Draws what
; menu_brw_fill put down, with the calls and the places of the firmware's browser.
menu_brw_draw:
    ldrb r1, [r0, #0x14]
    cmp r1, #0
    bxeq lr
    mov r1, #0
    strb r1, [r0, #0x14]
    ldr r2, =MENU_STATE
    ldrb r1, [r2, #M_BRW_ON]
    cmp r1, #0
    bxeq lr
    push {r4-r8, lr}
    sub sp, sp, #16
    mov r4, r2
    mov r0, #0                  ; the list: its field cleared, the rows in font 2
    bl menu_brw_colour
    mov r0, #10
    mov r1, #10
    mov r2, #0x76
    mov r3, #0x36
    bl 0xC003F55C
    mov r0, #0xFF
    bl menu_brw_colour
    mov r0, #2
    str r0, [sp]
    mov r0, sp
    bl 0xC003F730
    ldrb r0, [r4, #M_BRW_ON]
    cmp r0, #2
    bne menu_brw_draw_rows
    mov r0, #0x19               ; empty: one line in the middle, as NO FILE
    str r0, [sp]
    mov r0, #0x40
    str r0, [sp, #4]
    ldrb r0, [r4, #M_BRW_WAV]
    cmp r0, #0
    ldreq r0, =str_brw_empty
    ldrne r0, =str_brw_empty_wav
    mov r1, sp
    add r2, sp, #4
    bl 0xC003F904
    b menu_brw_draw_cursor
menu_brw_draw_rows:
    add r5, r4, #M_BRW_ROWS
    mov r6, #0x0D               ; the icon's top; the name one pixel higher
menu_brw_draw_row:              ; as the firmware: colour and font again for each row (a glyph leaves its own colour), the name, then the icon
    ldrb r0, [r5, #1]
    cmp r0, #0
    beq menu_brw_draw_next
    mov r0, #0xFF
    bl menu_brw_colour
    mov r0, #2
    str r0, [sp]
    mov r0, sp
    bl 0xC003F730
    mov r0, #0
    str r0, [sp]
    add r0, r5, #1
    mov r1, #0x16
    sub r2, r6, #1
    mov r3, #0
    bl 0xC003F7D0
    ldrb r7, [r5]
    ands r0, r7, #BRW_GLYPH
    beq menu_brw_draw_next
    str r0, [sp]
    cmp r0, #BRW_FOLDER
    addeq r0, r6, #1
    movne r0, r6
    str r0, [sp, #8]
    mov r0, #10
    str r0, [sp, #4]
    mov r0, sp
    add r1, sp, #4
    add r2, sp, #8
    bl 0xC003F650
    tst r7, #BRW_HOLLOW         ; not running: the two lines inside the page of the icon cleared (blech-theme's glyph 8), a blank page
    beq menu_brw_draw_next
    mov r0, #0
    bl menu_brw_colour
    mov r0, #13
    add r1, r6, #6
    mov r2, #5
    mov r3, #3
    bl 0xC003F55C
menu_brw_draw_next:
    add r5, r5, #BRW_ROW
    add r6, r6, #12
    cmp r6, #0x0D+36
    blo menu_brw_draw_row
menu_brw_draw_cursor:           ; the cursor: its column cleared, the triangle at the row of the selected one
    mov r0, #0
    bl menu_brw_colour
    mov r0, #0
    mov r1, #10
    mov r2, #5
    mov r3, #0x36
    bl 0xC003F55C
    ldr r0, [r4, #M_BRW_N]
    cmp r0, #0
    beq menu_brw_draw_bar
    ldr r0, [r4, #M_BRW_SEL]
    ldr r1, [r4, #M_BRW_TOP]
    sub r0, r0, r1
    mov r1, #12
    mul r2, r0, r1
    add r2, r2, #0x0F
    mov r0, #10
    str r0, [sp]
    mov r0, #0
    str r0, [sp, #4]
    str r2, [sp, #8]
    mov r0, sp
    add r1, sp, #4
    add r2, sp, #8
    bl 0xC003F650
menu_brw_draw_bar:              ; the scroll bar: a frame 8 wide and 43 high, inside it the part shown when there are more than three
    mov r0, #0
    bl menu_brw_colour
    bl menu_brw_frame
    mov r0, #0xFF
    bl menu_brw_colour
    bl menu_brw_frame
    ldr r6, [r4, #M_BRW_N]
    cmp r6, #3
    ble menu_brw_draw_note
    mov r0, #0x2B
    mov r1, r6
    bl 0xC00021FC
    cmp r0, #2
    movlt r0, #2
    mov r7, r0
    ldr r8, [r4, #M_BRW_SEL]
    mov r0, #0x2B
    mul r0, r8, r0
    mov r1, r6
    bl 0xC00021FC
    add r1, r0, r7
    cmp r1, #0x2B
    rsbgt r0, r7, #0x2B
    sub r1, r6, #1
    cmp r8, r1
    rsbeq r0, r7, #0x2B
    add r0, r0, #9
    str r0, [sp, #4]
    str r7, [sp, #12]
    mov r0, #0x78
    str r0, [sp]
    mov r0, #8
    str r0, [sp, #8]
    mov r0, sp
    add r1, sp, #4
    add r2, sp, #8
    add r3, sp, #12
    bl 0xC003F4D8
menu_brw_draw_note:             ; what the old value line said beyond ON and OFF, in font 0 under the rows
    ldrb r0, [r4, #M_BRW_NOTE]
    cmp r0, #0
    beq menu_brw_draw_done
    mov r0, #0
    str r0, [sp]
    mov r0, sp
    bl 0xC003F730
    mov r0, #0
    str r0, [sp]
    add r0, r4, #M_BRW_NOTE
    mov r1, #0x16
    mov r2, #BRW_NOTE_Y
    mov r3, #0
    bl 0xC003F7D0
menu_brw_draw_done:
    add sp, sp, #16
    pop {r4-r8, pc}

; the frame of the scroll bar at its place (0xC0085A74), in the colour set
menu_brw_frame:
    push {lr}
    sub sp, sp, #20
    mov r0, #0x78
    str r0, [sp]
    mov r0, #9
    str r0, [sp, #4]
    mov r0, #8
    str r0, [sp, #8]
    mov r0, #0x2B
    str r0, [sp, #12]
    mov r0, sp
    add r1, sp, #4
    add r2, sp, #8
    add r3, sp, #12
    bl 0xC003F4D8
    add sp, sp, #20
    pop {pc}

; r0 = the colour (0 clear, 0xFF set) for the firmware's drawing functions
menu_brw_colour:
    push {r0, lr}
    mov r0, sp
    bl 0xC003F10C
    pop {r0, pc}
.pool
str_brw_empty:
    .asciz "NO .BMP FILE"
str_brw_empty_wav:
    .asciz "NO .WAV FILE"
str_upper_folder:
    .asciz "Upper Folder"
str_brw_none:
    .byte 0
    .align 4

; r0 = page. Writes the title and the value into the buffers of MENU_STATE. The firmware's third line (the unit) is drawn
; from a fixed column (28) on the row of the value, so any value wider than a character or two runs into it: it is
; never used. What a page has to say goes into the value, which has room for about 14 characters; the title row
; holds about 18.
menu_texts:
    push {r4, lr}
    bl menu_texts_fill
    pop {r4, pc}

; r0 = group -> r0 = the title buffer: a page's title is its own name, the tab on top of the screen names the group (menu_tab_text).
menu_title_prefix:
    add r0, r5, #M_TITLE
    bx lr

; The tab on top of the screen reads BLECH on the top level and the name of the group inside one. The tab widget keeps a
; pointer to its text, which points straight at the name in tab_names here (no copy, so a name may be longer than 7
; characters). r5 = MENU_STATE.
menu_tab_text:
    push {lr}
    ldr r0, [r5, #M_TABW]
    cmp r0, #0
    bne menu_tab_go
    pop {pc}
menu_tab_go:
    ldr r2, [r5, #M_LEVEL]
    mov r3, #0
    cmp r2, #2
    ldreq r3, [r5, #M_GROUP]
    addeq r3, r3, #1
    ldr r1, =tab_names
    ldr r1, [r1, r3, lsl #2]
    cmp r2, #M_LEVEL_PLUGIN     ; MANAGE PLUGINS and the pages of one plugin stay under Plugins
    cmpne r2, #M_LEVEL_PSUB
    ldreq r1, =str_tab_plugins
    cmp r2, #M_LEVEL_GLOBAL     ; PLUGIN RUNTIME and our pages of DATA UTILITY carry the tabs of those screens
    ldreq r1, =str_tab_global
    cmp r2, #M_LEVEL_DU
    cmpne r2, #M_LEVEL_DUG
    ldreq r1, =str_tab_du
    cmp r2, #M_LEVEL_SE         ; CATEGORY carries SAMPLE EDIT's own tab, the firmware's text
    ldreq r1, =se_tab
    ldreq r1, [r1]
    cmp r2, #M_LEVEL_UE         ; the blue's SAMPLE EDIT, as the red's says Sample
    cmpne r2, #M_LEVEL_RS       ; and its RESAMPLING
    ldreq r1, =str_tab_sample
    cmp r2, #M_LEVEL_SYNC       ; SYNC GROUP is a page of the pattern: its tab says so
    ldreq r1, =str_tab_pattern
    cmp r2, #M_LEVEL_CUT        ; CUT and CUT BY are pages of the Part menu
    ldreq r1, =str_tab_part
    ldr r0, [r5, #M_TABW]
    str r1, [r0, #0x38]
    pop {pc}
.pool

menu_texts_fill:
    push {r4, r5, r6, r7, lr}
    ldr r5, =MENU_STATE
    mov r1, #0
    mov r2, #23
menu_texts_clear:
    add r3, r5, #M_TITLE
    str r1, [r3, r2, lsl #2]
    subs r2, r2, #1
    bpl menu_texts_clear
    bl menu_kind
    mov r7, r1
    cmp r0, #71
    beq dug_text
    cmp r0, #0
    beq menu_text_run
    cmp r0, #1
    beq menu_text_mfx
    cmp r0, #3
    beq menu_text_export
    cmp r0, #6
    beq menu_text_item
    cmp r0, #15
    beq menu_text_app
    cmp r0, #16
    beq menu_text_group
    cmp r0, #17
    beq menu_text_ring
    cmp r0, #18
    beq menu_text_pc
    cmp r0, #19
    beq menu_text_done
    cmp r0, #20
    beq menu_text_tm
    cmp r0, #21
    beq menu_text_na
    cmp r0, #22
    beq menu_text_splash
    cmp r0, #23
    beq menu_text_splash
    cmp r0, #68
    beq menu_text_is
    cmp r0, #69
    beq menu_text_ue_entry
    cmp r0, #70
    beq menu_text_ue
    cmp r0, #72
    beq menu_text_rs
    cmp r0, #24
    beq menu_text_colour
    cmp r0, #25
    beq menu_text_colour
    cmp r0, #26
    beq menu_text_intens
    cmp r0, #27
    beq menu_text_save
    sub r1, r0, #28
    cmp r1, #3
    bls menu_text_meter
    cmp r0, #32
    beq menu_text_over
    cmp r0, #33
    beq menu_text_mg
    cmp r0, #73
    cmpne r0, #74
    beq cut_text
    cmp r0, #34
    beq menu_text_ledsave
    cmp r0, #35
    beq menu_text_splash
    cmp r0, #36
    beq menu_text_prow
    cmp r0, #52
    beq menu_text_pstate
    cmp r0, #37
    beq menu_text_pdel
    cmp r0, #47
    beq menu_text_full
    cmp r0, #38
    beq menu_text_pedit
    cmp r0, #39
    beq menu_text_pdesc
    cmp r0, #40
    beq menu_text_ip
    cmp r0, #41
    beq menu_text_version
    cmp r0, #56
    beq menu_text_dev
    cmp r0, #42
    beq menu_text_export
    cmp r0, #43
    cmpne r0, #75
    beq menu_text_export
    cmp r0, #77
    beq menu_text_build
    cmp r0, #45
    beq menu_text_lp
    cmp r0, #44
    beq menu_text_sp
    cmp r0, #48
    beq menu_text_kp
    cmp r0, #49
    beq menu_text_ft
    cmp r0, #51
    beq menu_text_as
    cmp r0, #53
    beq menu_text_knob
    cmp r0, #59
    beq menu_text_lm
    cmp r0, #60
    beq menu_text_idle
    cmp r0, #63
    beq menu_text_batt
    cmp r0, #76
    beq menu_text_usb
    cmp r0, #78
    beq menu_text_ts
    cmp r0, #61
    cmpne r0, #62
    beq menu_text_glide
    cmp r0, #57
    cmpne r0, #58
    beq menu_text_anim
    cmp r0, #64
    cmpne r0, #65
    cmpne r0, #66
    beq menu_text_tube
    cmp r0, #67
    beq menu_text_se
    cmp r0, #7
    bhs menu_text_look
    pop {r4, r5, r6, r7, pc}
; VERSION: the set's version text (the patch blech-version) as the title, the firmware this runtime is built for as the value, behind
; it what the start did with e2sFx.all ("HACKTRIBE FX"). The third row would be drawn on the row of the value, over the firmware.
menu_text_version:
    ldr r0, =EGG_WORK           ; the egg's message: NEW SAMPLE Unlocked after its first show, or why the sample did not load (script_egg.s)
    ldrb r0, [r0, #M_EGG]
    cmp r0, #2
    beq menu_text_egg
    add r0, r5, #M_TITLE
    ldr r1, =VERSION_TEXT
    ldrb r2, [r1]
    cmp r2, #0xFF
    ldreq r1, =str_blech
    bl menu_copy16
    ldr r1, =base_names
    ldr r1, [r1, #BUILD_BASE]
    add r0, r5, #M_VALUE
    bl menu_copy
    mov r4, r0
    bl fx_status_text
    cmp r1, #0
    movne r2, #0x20
    strbne r2, [r4], #1
    movne r0, r4
    blne menu_copy
    pop {r4, r5, r6, r7, pc}
menu_text_egg:
    ldr r6, =EGG_WORK           ; why the message shows (M_EGG_FIRST): 0 the unlock, 2 no room for the sample, 3 the sequencer runs
    ldrb r6, [r6, #M_EGG_FIRST]
    cmp r6, #2
    beq menu_text_egg_room
    add r0, r5, #M_TITLE
    ldr r1, =str_egg_new
    bl menu_copy
    add r0, r5, #M_VALUE
    ldr r1, =str_egg_unlocked
    cmp r6, #3
    ldreq r1, =str_egg_play
    bl menu_copy
    pop {r4, r5, r6, r7, pc}
menu_text_egg_room:
    add r0, r5, #M_TITLE
    ldr r1, =str_egg_room
    bl menu_copy
    add r0, r5, #M_VALUE
    ldr r1, =str_egg_free
    bl menu_copy
    add r0, r5, #M_LINE3
    ldr r1, =str_egg_retry
    bl menu_copy
    pop {r4, r5, r6, r7, pc}
; DEV MODE (56): ON while DEV_FLAG holds DEV_MAGIC
menu_text_dev:
    add r0, r5, #M_TITLE
    ldr r1, =str_dev
    bl menu_copy
    bl menu_dev_state
    cmp r0, #0
    ldreq r1, =str_off
    ldrne r1, =str_on
    add r0, r5, #M_VALUE
    bl menu_copy
    pop {r4, r5, r6, r7, pc}
; -> r0 = 1 when the build has DEV MODE (DEV_FLAG is not 0). Clobbers nothing else.
menu_dev_on:
    ldr r0, =DEV_FLAG
    cmp r0, #0
    movne r0, #1
    bx lr
; -> r0 = 1 while DEV MODE is on. Clobbers r1.
menu_dev_state:
    ldr r1, =DEV_FLAG
    ldr r0, [r1]
    ldr r1, =DEV_MAGIC
    cmp r0, r1
    moveq r0, #1
    movne r0, #0
    bx lr
; -> r0 = the vector of user-samples' run time code (US_API from the build profile: +0 IMPORT, +4 SET, +8 STORE, +12 US_MAGIC,
; +16 INFO, +52 STEP, +56 FIRST), 0 where the build has none or the set left it out (FF there). Clobbers r1.
menu_us_api:
    ldr r0, =US_API
    cmp r0, #0
    bxeq lr
    ldr r1, [r0, #12]
    push {r2}
    ldr r2, =US_MAGIC
    cmp r1, r2
    movne r0, #0
    pop {r2}
    bx lr
; r0 = a [User] number -> r0 = its name or 0 when there is no such sample, r1 = how many [User] samples there are, r2 = its record
; of the run time table; 0, 0 and 0 without the run time code. Clobbers r3 and r12.
menu_us_info:
    push {r4, lr}
    mov r4, r0
    bl menu_us_api
    movs r12, r0
    moveq r1, #0
    moveq r2, #0
    popeq {r4, pc}
    mov r0, r4
    add r12, r12, #16
    blx r12
    pop {r4, pc}
; r0 = a [User] number, r1 = steps -> r0 = the number with a sample that many of them on (0 steps: this one, or the nearest), 0
; without a sample. Clobbers r1 to r3 and r12.
menu_us_step:
    push {r0, r1, lr}
    bl menu_us_api
    movs r12, r0
    pop {r0, r1, lr}
    moveq r0, #0
    bxeq lr
    add r12, r12, #52
    bx r12
; -> r0 = the first free [User] number, 1 when all are taken. Clobbers r1 to r3 and r12.
menu_us_first:
    push {lr}
    bl menu_us_api
    cmp r0, #0
    addne r12, r0, #56
    blxne r12
    cmp r0, #0
    moveq r0, #1
    pop {pc}
; r0 = a [User] number, r5 = the dial's steps -> r0 = the number it goes to, 1 to US_NUMBERS. Clobbers r1.
menu_us_dial:
    ldr r1, =US_NUMBERS
    adds r0, r0, r5
    movle r0, #1
    cmp r0, r1
    movhi r0, r1
    bx lr
; r0 = 1 for the .wav files of IMPORT SAMPLE, 0 for the .bmp files of SPLASH IMPORT: what the browser lists (splash_open, splash_pick,
; splash_cache); a change drops the names kept. Clobbers r1.
menu_brw_mode:
    ldr r1, =MENU_STATE
    push {r2}
    ldrb r2, [r1, #M_BRW_WAV]
    cmp r2, r0
    strbne r0, [r1, #M_BRW_WAV]
    movne r2, #0
    strbne r2, [r1, #M_SPLASH_CACHE]
    pop {r2}
    bx lr
.pool
; the page BLECH in the ring and the groups of the list look like Data Util: the name as the title, "press  [ Enter ]" under it
menu_text_ring:
    add r0, r5, #M_TITLE
    ldr r1, =str_blech
    bl menu_copy
    b menu_text_press
menu_text_group:
    ldr r1, =group_names
    ldr r1, [r1, r7, lsl #2]
    add r0, r5, #M_TITLE
    bl menu_copy
    b menu_text_press
menu_text_build:
    add r0, r5, #M_TITLE
    ldr r1, =str_build_title
    bl menu_copy
menu_text_press:
    add r0, r5, #M_LINE3
    ldr r1, =str_press
    bl menu_copy
    pop {r4, r5, r6, r7, pc}
; EXPORT ALL CUSTOMIZATIONS, PLUGINS or EFFECTS or EXPORT PCM (kind 42, 3, 43, 75), "press  [ Enter ]" or what ENTER did
menu_text_export:
    ldr r1, =str_export
    cmp r0, #42
    ldreq r1, =str_export_custom
    cmp r0, #43
    ldreq r1, =str_export_fx
    cmp r0, #75
    ldreq r1, =str_export_pcm
    add r0, r5, #M_TITLE
    bl menu_copy
    ldr r1, [r5, #M_STATUS]
    cmp r1, #0
    bne menu_text_status_value
    b menu_text_press
; MANAGE PLUGINS: "press [ Enter ]", or what ENTER (No Plugin) or REMOVE said
menu_text_pedit:
    add r0, r5, #M_TITLE
    ldr r1, =str_pedit
    bl menu_copy
    ldr r1, [r5, #M_STATUS]
    cmp r1, #0
    bne menu_text_status_value
    b menu_text_press
; DESCRIPTION: the description of the plugin, from the file behind its block, drawn as a picture (menu_desc_frame); the value line
; under it is the plugin's state, or what went wrong reading the file. The dial scrolls.
menu_text_pdesc:
    ldr r0, [r5, #M_LISTED]
    cmp r0, #2
    blne menu_desc_load
    mov r0, r7
    bl menu_entry
    bl menu_state_text
    add r0, r5, #M_VALUE
    bl menu_copy
    ldr r1, [r5, #M_STATUS]
    cmp r1, #0
    bne menu_text_status
    pop {r4, r5, r6, r7, pc}
; LIST FULL, the last page of the list when the folder has more plugin files than it holds: says how many it shows
menu_text_full:
    add r0, r5, #M_TITLE
    ldr r1, =str_list_full
    bl menu_copy
    add r0, r5, #M_VALUE
    ldr r1, =str_list_max
    bl menu_copy
    pop {r4, r5, r6, r7, pc}
; REMOVE: "press [ Enter ]"; the first ENTER asks, the second removes the plugin and its file (menu_remove)
menu_text_pdel:
    add r0, r5, #M_TITLE
    ldr r1, =str_pdel
    bl menu_copy
    ldr r1, [r5, #M_STATUS]
    cmp r1, #0
    bne menu_text_status_value
    b menu_text_press
menu_text_item:
    ldr r6, =MENU_ITEMS
    add r6, r6, r7, lsl #5
    add r6, r6, r7, lsl #3
    mov r0, #0
    bl menu_title_prefix
    add r1, r6, #20
    bl menu_copy16
    ldr r1, [r6, #12]
    add r0, r5, #M_VALUE
    bl menu_dec
    pop {r4, r5, r6, r7, pc}
menu_text_app:
    ldr r1, =APP_STATE
    add r6, r1, #SCRIPT_APPS_TABLE
    add r6, r6, r7, lsl #3
    add r6, r6, r7, lsl #2
    ldr r0, [r6, #SCRIPT_APP_GROUP]
    add r0, r0, #1
    bl menu_title_prefix
    ldr r1, [r6, #SCRIPT_APP_NAME]
    bl menu_copy16
    ldr r6, [r6]
    ldr r2, [r6, #SCRIPT_ENTRY_STATE]
    cmp r2, #SCRIPT_STATE_ARMED
    beq menu_text_press
    ldr r1, =str_off
    cmp r2, #SCRIPT_STATE_LOADED
    ldrne r1, =str_fault
menu_text_app_value:
    add r0, r5, #M_VALUE
    bl menu_copy
    pop {r4, r5, r6, r7, pc}
; a plugin of MANAGE PLUGINS, r7 = its place in the list: its name, and its state under it (ON, OFF, ENTER=ALLOW or the fault and
; its line); the dial moves through the list, ENTER opens its pages. STATE, the second of those pages, says the same under its
; title; the dial switches the plugin there
menu_text_pstate:
    add r0, r5, #M_TITLE
    ldr r1, =str_pstate
    bl menu_copy
    b menu_text_prow_state
menu_text_prow:
    mov r0, r7
    bl menu_psel_name
    add r0, r5, #M_TITLE
    bl menu_copy16
menu_text_prow_state:
    mov r0, r7
    bl menu_entry
    movs r6, r0
    ldreq r1, =str_off          ; not loaded: OFF, as a plugin that is switched off; the dial up loads and starts it
    beq menu_text_script_value
    ldr r2, [r6, #SCRIPT_ENTRY_STATE]
    cmp r2, #SCRIPT_STATE_DISABLED
    beq menu_text_script_fault
    ldr r1, =str_on
    cmp r2, #SCRIPT_STATE_ARMED
    beq menu_text_script_value
    mov r0, r6
    bl menu_needs_confirm
    cmp r0, #0
    ldrne r1, =str_allow
    ldreq r1, =str_off
menu_text_script_value:
    add r0, r5, #M_VALUE
    bl menu_copy
    b menu_text_script_status
menu_text_script_fault:
    ldr r0, [r6, #SCRIPT_ENTRY_FAULT]
    cmp r0, #SCRIPT_ERROR_COUNT
    movhs r0, #0
    ldr r1, =SCRIPT_ERROR_NAMES
    add r1, r1, r0, lsl #4
    add r0, r5, #M_VALUE
    bl menu_copy16
    ldr r1, =str_line
    bl menu_copy
    ldr r1, [r6, #SCRIPT_ENTRY_LINE]
    cmp r1, #1000
    movhs r1, #0
    bl menu_dec
menu_text_script_status:
    ldr r1, [r5, #M_STATUS]
    cmp r1, #0
    bne menu_text_status
    b menu_text_done
; the pages of the group CUSTOMIZATION, r0 = kind 7 to 13
menu_text_look:
    mov r6, r0
    mov r0, #3
    bl menu_title_prefix
    cmp r6, #7
    beq menu_text_ledmode
    cmp r6, #14
    beq menu_text_invert
    sub r6, r6, #8
    ldr r1, =look_titles
    ldr r1, [r1, r6, lsl #2]
    bl menu_copy
    cmp r6, #3
    addlo r2, r5, #M_LED_R
    addhs r2, r5, #M_BL_R
    ldr r1, [r2]
    ldr r3, [r2, #4]
    orr r1, r1, r3
    ldr r3, [r2, #8]
    orrs r1, r1, r3
    moveq r7, #1
    movne r7, #0
    cmp r7, #0
    beq menu_text_look_hsv
    add r0, r5, #M_VALUE
    ldr r1, =str_stock_word
    bl menu_copy
    b menu_text_look_line3
menu_text_look_hsv:             ; the colour as hue (0 to 95), saturation and brightness (0 to 15); the stored values stay red, green, blue
    cmp r6, #3
    addlo r0, r5, #M_LED_R
    addhs r0, r5, #M_BL_R
    bl look_hsv_get
    cmp r6, #3
    subhs r3, r6, #3
    movlo r3, r6
    cmp r3, #0
    moveq r1, r0
    cmp r3, #2
    moveq r1, r2
    add r0, r5, #M_VALUE
    bl menu_dec
    b menu_text_look_line3
; INTENSITY (26) and SAVE LIGHT (27, 0 is the firmware's dim: STOCK)
menu_text_intens:
    add r0, r5, #M_TITLE
    ldr r1, =str_intens
    bl menu_copy
    ldrb r1, [r5, #MX_INTENS]
    add r0, r5, #M_VALUE
    bl menu_dec
    b menu_text_look_line3
menu_text_save:
    add r0, r5, #M_TITLE
    ldr r1, =str_save
    bl menu_copy
    ldrb r1, [r5, #MX_SAVE]
    add r0, r5, #M_VALUE
    cmp r1, #0
    ldreq r1, =str_stock_word
    bleq menu_copy
    blne menu_dec
    b menu_text_look_line3
; LED DIMMING (34): how bright the LEDs stay in power save, stage 5 (not dimmed) to 1 (dimmest), 0 off, from the patch pad-colors
menu_text_ledsave:
    add r0, r5, #M_TITLE
    ldr r1, =str_led_dim
    bl menu_copy
    mov r1, #28
    bl menu_pc_call
    bl led_dim_index
    mov r1, r0
    add r0, r5, #M_VALUE
    bl menu_dec
    b menu_text_look_line3
; r0 = the code pad_colors.py keeps (the percent of a BLECH up to 1.4.x, 0 never written) -> r0 = the stage 0 to 5 nearest to
; it (led_dim_step). Clobbers nothing else.
led_dim_index:
    cmp r0, #12
    movhs r0, #0
    push {r1}
    ldr r1, =led_dim_step
    ldrb r0, [r1, r0]
    pop {r1}
    bx lr
; METER STILL, LOW, MID, LOUD (28 to 31): the zone's colour from the palette, STOCK the firmware's. r1 = the zone.
menu_text_meter:
    mov r6, r1
    add r0, r5, #M_TITLE
    ldr r1, =meter_titles
    ldr r1, [r1, r6, lsl #2]
    bl menu_copy
    sub r1, r5, #-MX_METER
    ldrb r1, [r1, r6]
    ldr r2, =colour_names
    ldr r1, [r2, r1, lsl #2]
    add r0, r5, #M_VALUE
    bl menu_copy
    b menu_text_look_line3
; OVERLAP (32): the colour of a pad that is both lit and selected, from the patch pad-colors
menu_text_over:
    add r0, r5, #M_TITLE
    ldr r1, =str_over
    bl menu_copy
    mov r1, #20
    bl menu_pc_call
    ldr r2, =over_names
    ldr r1, [r2, r0, lsl #2]
    add r0, r5, #M_VALUE
    bl menu_copy
    b menu_text_look_line3
menu_text_invert:
    ldr r1, =str_invert
    bl menu_copy
    ldr r2, [r5, #M_INV]
    ldr r1, =str_off
    cmp r2, #0
    ldrne r1, =str_on
    add r0, r5, #M_VALUE
    bl menu_copy
    b menu_text_look_line3
; PAD COLOR (24) and SELECT COLOR (25): title and value come from the patch pad-colors
menu_text_colour:
    mov r1, #12
    bl menu_pc_call
    mov r6, r1
    mov r1, r0
    add r0, r5, #M_TITLE
    bl menu_copy
    mov r1, r6
    add r0, r5, #M_VALUE
    bl menu_copy
    b menu_text_look_line3

; SPLASH IMPORT (22): "press [ Enter ]" first, ENTER opens the browser of the .bmp files in KORG/blechtribe/Media (M_SPLASH_OPEN), the dial
; picks one, ENTER reads it into the start image; SPLASH DRAW (23): ENTER opens the editor; SPLASH RESET (35): ENTER drops the stored
; image, the start image of the firmware comes back
menu_text_splash:
    mov r6, r0
    mov r0, #3
    bl menu_title_prefix
    cmp r6, #22
    ldreq r1, =str_splash_import
    cmp r6, #23
    ldreq r1, =str_splash_draw
    cmp r6, #35
    ldreq r1, =str_splash_reset
    bl menu_copy
    cmp r6, #22
    bne menu_text_splash_status
    ldrb r0, [r5, #M_SPLASH_OPEN]
    cmp r0, #0
    beq menu_text_splash_status
    mov r0, #0                  ; the browser lists the .bmp files
    bl menu_brw_mode
    b menu_text_splash_pick
menu_text_splash_status:
    ldr r1, [r5, #M_STATUS]
    cmp r1, #0
    bne menu_text_status_value
    b menu_text_press
menu_text_splash_pick:          ; the name of the file the dial is on, or that the folder has none; what ENTER did goes over it.
    bl splash_cache             ; No "press  [ Enter ]": the firmware draws it on the row of the value, over the name
    ldr r1, [r5, #M_SPLASH_SEL]
    subs r2, r0, #1
    movmi r2, #0
    cmp r1, r2
    movhi r1, r2
    str r1, [r5, #M_SPLASH_SEL]
    cmp r0, #0
    beq menu_text_splash_none
    cmp r1, #SPLASH_CACHED
    bhs menu_text_splash_card   ; behind the names kept: read from the folder
    add r0, r5, #M_VALUE
    mov r2, #0
    bl splash_cached_text
    b menu_text_splash_value
menu_text_splash_none:
    add r0, r5, #M_VALUE
    ldrb r1, [r5, #M_BRW_WAV]
    cmp r1, #0
    ldreq r1, =str_splash_nofile
    ldrne r1, =str_is_nofile
    bl menu_copy
    b menu_text_splash_value
menu_text_splash_card:
    mov r0, r1
    bl splash_pick
    str r1, [r5, #M_SPLASH_SEL]
    movs r6, r0
    ldreq r1, =str_splash_nofile
    movne r1, r2
    add r0, r5, #M_VALUE
    bl menu_copy
    cmp r6, #0                  ; a longer name runs its letters into each other: it loses ".bmp" and is cut to fit
    beq menu_text_splash_value
    add r1, r5, #M_VALUE
    sub r2, r0, r1
    cmp r2, #SPLASH_SHOW
    bls menu_text_splash_value
    sub r2, r2, #4
    cmp r2, #SPLASH_SHOW
    movhi r2, #SPLASH_SHOW
    mov r3, #0
    strb r3, [r1, r2]
menu_text_splash_value:
    ldr r1, [r5, #M_STATUS]
    cmp r1, #0
    bne menu_text_status_value
    pop {r4, r5, r6, r7, pc}
; IMPORT SAMPLE (68, the blue): first the .wav files of KORG/blechtribe/Sample as SPLASH IMPORT shows its .bmp files, ENTER then
; asks for the slot the file goes to: "501:" and the sample there now, or that the slot is new (menu_us_pick)
menu_text_is:
    add r0, r5, #M_TITLE
    ldr r1, =str_import_sample
    bl menu_copy
    ldrb r0, [r5, #M_IS_STEP]
    cmp r0, #0
    bne menu_text_is_k
    ldrb r0, [r5, #M_SPLASH_OPEN]
    cmp r0, #0
    beq menu_text_splash_status ; "press  [ Enter ]" until ENTER opens the browser
    mov r0, #1
    bl menu_brw_mode
    b menu_text_splash_pick
menu_text_is_k:
    ldrh r0, [r5, #M_IS_K]
    bl menu_us_info
    mov r2, r0
    ldrh r1, [r5, #M_IS_K]
    add r0, r5, #M_VALUE
    bl menu_us_pick
    pop {r4, r5, r6, r7, pc}
.pool

; r0 = destination, r1 = a [User] number, r2 = the name of the sample there, or 0 when the number is free -> its slot as on
; the red, "502:(new)" or "501:KICK", cut to the 14 characters the value line holds. The firmware draws the third line on the value's row from column 28
; (menu_texts), so a number and its name share the value. Clobbers r0 to r3 and r12.
menu_us_pick:
    push {r4, r5, lr}
    mov r4, r0
    mov r5, r2
    add r1, r1, #500            ; [User] n is slot 500 + n
    bl menu_dec
    mov r1, #0x3A               ; ':'
    strb r1, [r0], #1
    movs r1, r5
    ldreq r1, =str_is_new
    sub r3, r0, r4
    rsb r3, r3, #14             ; "501:" leaves 10
    bl menu_copy_loop
    pop {r4, r5, pc}
.pool
; SAMPLE EDIT (69, the blue): "press  [ Enter ]", or that there is no [User] sample to edit, or what the file said at EXIT
menu_text_ue_entry:
    add r0, r5, #M_TITLE
    ldr r1, =str_sample_edit
    bl menu_copy
    ldr r1, [r5, #M_STATUS]
    cmp r1, #0
    bne menu_text_status_value
    b menu_text_press
; SAMPLE EDIT's pages (70, r7 the page): SELECT SAMPLE shows "501:" and the name (menu_us_pick); the points in sample frames, SAMPLE TUNE
; -63 to 63, PLAY LEVEL +0dB or +12dB, ONE SHOT, REVERSE and DECLICK OFF or ON; what user-samples said in place of the value
menu_text_ue:
    add r0, r5, #M_TITLE
    ldr r1, =ue_titles
    ldr r1, [r1, r7, lsl #2]
    bl menu_copy
    ldr r1, [r5, #M_STATUS]
    cmp r1, #SE_ASK
    beq menu_text_ue_sure
    cmp r1, #0
    bne menu_text_status_value
    ldrh r0, [r5, #M_UE]
    bic r0, r0, #UE_DIRTY
    bl menu_us_info
    cmp r2, #0
    popeq {r4, r5, r6, r7, pc}
    cmp r7, #0
    cmpne r7, #UE_DELETE
    bne menu_text_ue_field
    mov r2, r0
    ldrh r1, [r5, #M_UE]
    bic r1, r1, #UE_DIRTY
    add r0, r5, #M_VALUE
    bl menu_us_pick
    pop {r4, r5, r6, r7, pc}
menu_text_ue_field:
    add r0, r5, #M_VALUE
    ldr r3, =ue_fields          ; the field: F_START, F_LOOP, F_END, F_TUNE, F_LEVEL, F_REVERSE, F_ONESHOT, F_DECLICK
    ldrb r3, [r3, r7]
    cmp r3, #3
    bhs menu_text_ue_flag
    add r2, r2, #0x1C           ; U_START, U_LOOP, U_END: byte offsets of 16-bit values
    ldr r1, [r2, r3, lsl #2]
    mov r1, r1, lsr #1
    bl menu_dec
    pop {r4, r5, r6, r7, pc}
menu_text_ue_flag:
    add r2, r2, #0x2C           ; U_FLAGS: REVERSE, PLAY LEVEL, TUNE, one-shot
    cmp r3, #3
    bne menu_text_ue_switch
    ldrsb r1, [r2, #2]
    bl menu_dec
    pop {r4, r5, r6, r7, pc}
menu_text_ue_switch:
    ldr r12, =ue_flag_at
    ldrb r12, [r12, r3]
    cmp r3, #4                  ; F_LEVEL
    ldrb r3, [r2, r12]
    beq menu_text_ue_level
    cmp r3, #0
    ldreq r1, =str_off
    ldrne r1, =str_on
    b menu_text_status_go
menu_text_ue_level:
    cmp r3, #0
    ldreq r1, =str_ue_0db
    ldrne r1, =str_ue_12db
    b menu_text_status_go

; PATTERN CONFIRM: whether the pattern change waits for a second press (the patch pattern-switch reads the word PS_SETTING)
menu_text_pc:
    mov r0, #3
    bl menu_title_prefix
    ldr r1, =str_pc
    bl menu_copy
    ldr r2, [r5, #M_PC]
    ldr r1, =str_off
    cmp r2, #0
    ldrne r1, =str_on
    add r0, r5, #M_VALUE
    bl menu_copy
    b menu_text_look_line3
; TAP MOTION: whether TAP switches the recorded motion (the patch tap-motion reads the word TM_SETTING)
menu_text_tm:
    mov r0, #3
    bl menu_title_prefix
    ldr r1, =str_tm
    bl menu_copy
    ldr r2, [r5, #M_TM]
    ldr r1, =str_off
    cmp r2, #0
    ldrne r1, =str_on
    cmp r2, #2
    ldreq r1, =str_once
    add r0, r5, #M_VALUE
    bl menu_copy
    b menu_text_look_line3
; NOTE ASSIST: whether the pads show the notes that fit (the patch note-assistant reads the word NA_SETTING)
menu_text_na:
    mov r0, #3
    bl menu_title_prefix
    ldr r1, =str_na
    bl menu_copy
    ldr r2, [r5, #M_NA]
    ldr r1, =str_off
    cmp r2, #0
    ldrne r1, =str_on
    add r0, r5, #M_VALUE
    bl menu_copy
    b menu_text_look_line3
; KEY PADS: whether KEYBOARD held and a pad set the KEY of the pattern (script_shortcuts.s reads M_KP)
menu_text_kp:
    mov r0, #3
    bl menu_title_prefix
    ldr r1, =str_kp
    bl menu_copy
    ldr r2, [r5, #M_KP]
    ldr r1, =str_off
    cmp r2, #0
    ldrne r1, =str_on
    add r0, r5, #M_VALUE
    bl menu_copy
    b menu_text_look_line3
; FILTER TOGGLE: whether SHIFT and a filter key turn the part's filter off and on (script_shortcuts.s reads M_FT)
menu_text_ft:
    mov r0, #3
    bl menu_title_prefix
    ldr r1, =str_ft
    bl menu_copy
    ldr r2, [r5, #M_FT]
    ldr r1, =str_off
    cmp r2, #0
    ldrne r1, =str_on
    add r0, r5, #M_VALUE
    bl menu_copy
    b menu_text_look_line3
; TUBE (r0 = 64): the tube curve of the patch tube-curve in place of Korg's clipper on the master output, bits 5 to 7 of byte 7
; (MX_FLAGS2), 0 OFF; TUBE DRIVE (65): how hard the output drives the curve, 1 to 7, kept while TUBE is OFF (M_TUBE_DRIVE); TUBE ASYM
; (66): how much softer the positive half is, 0 to 7 (M_TUBE_ASYM)
menu_text_tube:
    mov r6, r0
    mov r0, #3
    bl menu_title_prefix
    cmp r6, #64
    ldreq r1, =str_tube
    ldrne r1, =str_tube_drive
    cmp r6, #66
    ldreq r1, =str_tube_asym
    bl menu_copy
    add r0, r5, #M_VALUE
    ldrb r2, [r5, #MX_FLAGS2]
    cmp r6, #66
    ldrbeq r2, [r5, #M_TUBE_ASYM]
    eoreq r2, r2, #TUBE_ASYM_DEFAULT
    beq menu_text_tube_digit
    cmp r6, #64
    bne menu_text_tube_drive
    ldr r1, =str_off
    tst r2, #FLAGS2_TUBE
    ldrne r1, =str_on
    bl menu_copy
    b menu_text_look_line3
menu_text_tube_drive:
    ldrb r2, [r5, #M_TUBE_DRIVE]
    cmp r2, #0
    moveq r2, #TUBE_DEFAULT
menu_text_tube_digit:
    add r2, r2, #0x30          ; '0'
    strb r2, [r0]
    mov r2, #0
    strb r2, [r0, #1]
    b menu_text_look_line3
; KNOB LEDS: whether the LEDs behind the knobs light as the firmware wants (ON) or stay dark (OFF), in the patch pad-colors
menu_text_knob:
    mov r0, #3
    bl menu_title_prefix
    ldr r1, =str_knob
    bl menu_copy
    mov r1, #44
    bl menu_pc_call
    ldr r1, =str_on
    cmp r0, #0
    ldrne r1, =str_off
    add r0, r5, #M_VALUE
    bl menu_copy
    b menu_text_look_line3
; LOAD METER: the ARM's load as two digits on the main screen's top row (script_load_meter.s), bit 0 of byte 7 (MX_FLAGS2)
menu_text_lm:
    mov r0, #3
    bl menu_title_prefix
    ldr r1, =str_lm
    bl menu_copy
    ldrb r2, [r5, #MX_FLAGS2]
    ldr r1, =str_off
    tst r2, #FLAGS2_LOAD_METER
    ldrne r1, =str_on
    add r0, r5, #M_VALUE
    bl menu_copy
    b menu_text_look_line3
; IDLE SAVE: the light and the LEDs dim after 2, 3 and 4 minutes without a touch and go dark after 5 (script_idle.s); OFF, ON
; (on the adapter too) or BATTERY ONLY (the default: on the adapter the device stays awake), M_IDLE
menu_text_idle:
    mov r0, #3
    bl menu_title_prefix
    ldr r1, =str_idle
    bl menu_copy
    ldrb r2, [r5, #M_IDLE]
    ldr r1, =str_off
    cmp r2, #IDLE_ON
    ldreq r1, =str_on
    cmp r2, #IDLE_BATT
    ldreq r1, =str_batt_only
    add r0, r5, #M_VALUE
    bl menu_copy
    b menu_text_look_line3
; BATTERY %: the battery's charge in whole percent next to LOAD METER, on battery with Alkali (script_battery.s); bit 4 of byte 7
; (MX_FLAGS2) set is OFF, so ON, the default, keeps byte 7 at 0
menu_text_batt:
    mov r0, #3
    bl menu_title_prefix
    ldr r1, =str_batt
    bl menu_copy
    ldrb r2, [r5, #MX_FLAGS2]
    ldr r1, =str_on
    tst r2, #FLAGS2_BATT_OFF
    ldrne r1, =str_off
    add r0, r5, #M_VALUE
    bl menu_copy
    b menu_text_look_line3
; USB AUDIO (script_usb_audio.s): works from the next start, as MFX 2
menu_text_usb:
    mov r0, #3
    bl menu_title_prefix
    ldr r1, =str_usb_audio
    bl menu_copy
    ldr r1, =USB_AUDIO
    ldr r6, [r1, #UA_SET]
    ldr r4, [r1, #UA_ON]
    cmp r4, #1
    movne r4, #0
    b menu_text_onoff
; TOUCH BPM SYNC: the part of the bar a touch on the pad waits for (the patch touch-sync reads the word TS_SETTING)
menu_text_ts:
    mov r0, #3
    bl menu_title_prefix
    ldr r1, =str_touch_sync
    bl menu_copy
    ldr r2, =TS_SETTING
    ldr r2, [r2]
    cmp r2, #TS_GRIDS
    movhi r2, #0
    ldr r1, =ts_values
    ldr r1, [r1, r2, lsl #2]
    add r0, r5, #M_VALUE
    bl menu_copy
    b menu_text_look_line3
ts_values:
    .word str_off, str_ts_1, str_ts_2, str_ts_4, str_ts_8, str_ts_12, str_ts_16
; GLIDE CHAIN (r0 = 61) and GLIDE SWITCH (62): the tempo glides to the next pattern's (script_glide.s), bits 2 and 3 of byte 7
menu_text_glide:
    mov r6, r0
    mov r0, #3
    bl menu_title_prefix
    cmp r6, #61
    ldreq r1, =str_glide_chain
    ldrne r1, =str_glide_switch
    moveq r6, #FLAGS2_GLIDE_CHAIN
    movne r6, #FLAGS2_GLIDE_SWITCH
    bl menu_copy
    ldrb r2, [r5, #MX_FLAGS2]
    ldr r1, =str_off
    tst r2, r6
    ldrne r1, =str_on
    add r0, r5, #M_VALUE
    bl menu_copy
    b menu_text_look_line3
; LOADING ANIM (r0 = 57: CARD plays the card's Media/loading.blla, BLECHY plays Blechy, OFF leaves the firmware's window) and
; ANIM LOOP (58): byte 14 of that file (tools/patch/load_bar.py media_set), "no file" without a valid one at the start
menu_text_anim:
    mov r6, r0
    mov r0, #3
    bl menu_title_prefix
    cmp r6, #57
    ldreq r1, =str_anim
    ldrne r1, =str_aloop
    bl menu_copy
    ldr r1, [r5, #M_STATUS]
    cmp r1, #0
    bne menu_text_status_value
    ldr r12, =MEDIA_GET
    blx r12
    ldr r1, =str_anim_nofile
    cmn r0, #1
    beq menu_text_anim_go
    cmp r6, #58
    beq menu_text_aloop
    ldr r1, =str_anim_card
    tst r0, #4
    ldrne r1, =str_anim_blechy
    tst r0, #2
    ldrne r1, =str_off
    b menu_text_anim_go
menu_text_aloop:
    ldr r1, =str_on
    tst r0, #1
    ldrne r1, =str_off
menu_text_anim_go:
    add r0, r5, #M_VALUE
    bl menu_copy
    b menu_text_look_line3
; AUTO SAVE: whether leaving GLOBAL PARAMETERS or BLECH saves what changed there (autosave_leave)
menu_text_as:
    mov r0, #3
    bl menu_title_prefix
    ldr r1, =str_as
    bl menu_copy
    ldr r2, [r5, #M_AS]
    ldr r1, =str_off
    cmp r2, #0
    ldrne r1, =str_on
    add r0, r5, #M_VALUE
    bl menu_copy
    b menu_text_look_line3
; STEREO 1 PAD: whether a stereo sample takes only its own pad (the patch stereo-pad reads the word SP_SETTING)
menu_text_sp:
    mov r0, #3
    bl menu_title_prefix
    ldr r1, =str_sp
    bl menu_copy
    ldr r2, =SP_SETTING
    ldr r2, [r2]
    ldr r1, =str_off
    cmp r2, #0
    ldrne r1, =str_on
    add r0, r5, #M_VALUE
    bl menu_copy
    b menu_text_look_line3
; LAST PATTERN: whether the device opens the pattern selected last at power-on (the patch last-pattern reads the word LP_SETTING)
menu_text_lp:
    mov r0, #3
    bl menu_title_prefix
    ldr r1, =str_lp
    bl menu_copy
    ldr r2, =LP_SETTING
    ldr r2, [r2]
    ldr r1, =str_off
    cmp r2, #0
    ldrne r1, =str_on
    add r0, r5, #M_VALUE
    bl menu_copy
    b menu_text_look_line3
; SYNC GROUP: the group of the pattern in RAM (the patch pattern-switch), OFF for 0; saved with the pattern
menu_text_mg:
    mov r0, #3
    bl menu_title_prefix
    ldr r1, =str_mg
    bl menu_copy
    bl menu_mg_at
    add r0, r5, #M_VALUE
    movs r1, r3
    ldreq r1, =str_off
    beq menu_text_app_value
    bl menu_dec
    b menu_text_look_line3
menu_text_ledmode:
    ldr r1, =str_ledmode
    bl menu_copy
    ldr r2, [r5, #M_LED_MODE]
    ldr r1, =str_meter
    cmp r2, #1
    ldreq r1, =str_color
    cmp r2, #2
    ldreq r1, =str_off
    add r0, r5, #M_VALUE
    bl menu_copy
menu_text_look_line3:
    ldr r1, [r5, #M_STATUS]
    cmp r1, #0
    bne menu_text_status
    pop {r4, r5, r6, r7, pc}
menu_text_run:
    mov r0, #0
    bl menu_title_prefix
    ldr r1, =str_runtime
    bl menu_copy
    ldr r6, [r5, #M_SET_RUN]
    ldr r4, [r5, #M_EFF_RUN]
    b menu_text_onoff
menu_text_mfx:
    add r0, r5, #M_TITLE
    ldr r1, =str_mfx
    bl menu_copy
    ldr r6, [r5, #M_SET_MFX]
    ldr r4, [r5, #M_EFF_MFX]
menu_text_onoff:
    add r0, r5, #M_VALUE
    ldr r1, =str_off
    cmp r6, #0
    ldrne r1, =str_on
    bl menu_copy
    ldr r1, [r5, #M_STATUS]
    cmp r1, #0
    bne menu_text_status
    cmp r6, #0
    movne r6, #1
    cmp r4, #0
    movne r4, #1
    cmp r6, r4
    beq menu_text_done
    add r0, r5, #M_VALUE
    ldr r1, =str_on_restart
    cmp r6, #0
    ldreq r1, =str_off_restart
    bl menu_copy
menu_text_done:
    pop {r4, r5, r6, r7, pc}
; r1 = status: in the third line (beside a short value), or as the value itself where the value is long
menu_text_status:
menu_text_status_value:
    add r0, r5, #M_VALUE
    cmp r1, #1
    ldreq r1, =str_saved
    beq menu_text_status_go
    cmp r1, #2
    bne menu_text_status_more
    ldr r1, [r5, #M_NSCRIPTS]
    bl menu_dec
    ldr r1, =str_exported
    bl menu_copy
    pop {r4, r5, r6, r7, pc}
menu_text_status_more:
    cmp r1, #0x30
    ldreq r1, =str_nothing
    beq menu_text_status_go
    cmp r1, #0x31
    ldreq r1, =str_no_files
    beq menu_text_status_go
    cmp r1, #0x32
    ldreq r1, =str_runtime_off
    beq menu_text_status_go
    cmp r1, #0x33
    ldreq r1, =str_not_script
    beq menu_text_status_go
    cmp r1, #0x34
    ldreq r1, =str_rejected
    beq menu_text_status_go
    cmp r1, #0x35
    ldreq r1, =str_duplicate
    beq menu_text_status_go
    cmp r1, #0x36
    ldreq r1, =str_pool_full
    beq menu_text_status_go
    cmp r1, #0x37
    ldreq r1, =str_apps_full
    beq menu_text_status_go
    cmp r1, #0x38
    ldreq r1, =str_noplugin
    beq menu_text_status_go
    cmp r1, #0x23
    ldreq r1, =str_nocard
    beq menu_text_status_go
    cmp r1, #0x21
    ldreq r1, =str_nocard
    beq menu_text_status_go
    cmp r1, #0x2C
    ldreq r1, =str_nocard
    beq menu_text_status_go
    cmp r1, #0x2A
    ldreq r1, =str_protected
    beq menu_text_status_go
    cmp r1, #0x24
    ldreq r1, =str_nofolder
    beq menu_text_status_go
    cmp r1, #0x5F
    ldreq r1, =str_is_nofile
    beq menu_text_status_go
    cmp r1, #0x5E
    ldreq r1, =str_ue_none
    beq menu_text_status_go
    cmp r1, #UE_DELETED
    ldreq r1, =str_ue_deleted
    beq menu_text_status_go
    cmp r1, #0x5D
    ldreq r1, =str_rs_short
    beq menu_text_status_go
    sub r2, r1, #0x60           ; IMPORT SAMPLE: user-samples' result
    cmp r2, #8
    ldrls r3, =is_texts
    ldrls r1, [r3, r2, lsl #2]
    bls menu_text_status_go
    cmp r1, #0x40
    ldreq r1, =str_splash_saved
    beq menu_text_status_go
    cmp r1, #0x41
    ldreq r1, =str_splash_nofile
    beq menu_text_status_go
    cmp r1, #0x42
    ldreq r1, =str_splash_format
    beq menu_text_status_go
    cmp r1, #0x44
    ldreq r1, =str_splash_reset_done
    beq menu_text_status_go
    cmp r1, #0x45
    ldreq r1, =str_flash_saved
    beq menu_text_status_go
    cmp r1, #0x25
    ldreq r1, =str_nofolder
    beq menu_text_status_go
    cmp r1, #0x50
    ldreq r1, =str_pdel_sure
    beq menu_text_status_go
    cmp r1, #0x51
    ldreq r1, =str_pdeleted
    beq menu_text_status_go
    cmp r1, #0x56
    ldreq r1, =str_file_stays
    beq menu_text_status_go
    cmp r1, #0x57
    ldreq r1, =str_file_moved
    beq menu_text_status_go
    cmp r1, #0x53
    ldreq r1, =str_fx_exported
    beq menu_text_status_go
    cmp r1, #0x52
    ldreq r1, =str_fx_nofile
    beq menu_text_status_go
    cmp r1, #0x54
    ldreq r1, =str_fx_bad
    beq menu_text_status_go
    cmp r1, #PX_NONE
    ldreq r1, =str_pcm_none
    beq menu_text_status_go
    ldr r1, =str_writeerr
menu_text_status_go:
    bl menu_copy
    pop {r4, r5, r6, r7, pc}
.pool

; r0 = destination, r1 = signed value (magnitude below 100 million) -> r0 = the end of the digits (the terminator is written)
menu_dec:
    push {r4}
    cmp r1, #0
    bge menu_dec_pos
    mov r2, #0x2D
    strb r2, [r0], #1
    rsb r1, r1, #0
menu_dec_pos:
    ldr r3, =menu_powers
    mov r12, #0
menu_dec_loop:
    ldr r2, [r3], #4
    mov r4, #0
menu_dec_sub:
    cmp r1, r2
    blo menu_dec_digit
    sub r1, r1, r2
    add r4, r4, #1
    b menu_dec_sub
menu_dec_digit:
    cmp r4, #0
    bne menu_dec_emit
    cmp r12, #0
    bne menu_dec_emit
    cmp r2, #1
    bne menu_dec_next
menu_dec_emit:
    add r4, r4, #0x30
    strb r4, [r0], #1
    mov r12, #1
menu_dec_next:
    cmp r2, #1
    bne menu_dec_loop
    mov r2, #0
    strb r2, [r0]
    pop {r4}
    bx lr
menu_powers:
    .word 10000000, 1000000, 100000, 10000, 1000, 100, 10, 1
.pool

; ---- korg.menu.add(label, min, max, value): r0 = label text, r1 = min, r2 = max, r3 = value
; -> r0 = the page's id (its place in the item table), -1 when all MENU_ITEMS_MAX places are taken, r1 = error code.
; The same label from the same script is the same page.
script_menu_add_glue:
    push {r4-r9, lr}
    cmp r1, r2
    bgt menu_add_bad
    mov r4, r0
    mov r8, r1
    mov r9, r2
    ldr r5, =HOOK_RUNTIME
    ldr r5, [r5, #RT_ENTRY]
    ldr r6, =MENU_ITEMS
    ldr r7, =MENU_STATE
    ldr r2, [r7, #M_ITEMS_N]
    mov r1, #0
menu_add_find:
    cmp r1, r2
    bhs menu_add_new
    add r12, r6, r1, lsl #5
    add r12, r12, r1, lsl #3
    ldr r0, [r12]
    cmp r0, r5
    bne menu_add_find_next
    push {r1, r2, r3}
    add r1, r12, #20
    mov r0, r4
    bl menu_streq
    mov r12, r0
    pop {r1, r2, r3}
    cmp r12, #0
    movne r0, r1
    bne menu_add_done
menu_add_find_next:
    add r1, r1, #1
    b menu_add_find
menu_add_new:
    cmp r2, #MENU_ITEMS_MAX
    mvnhs r0, #0
    bhs menu_add_done
    cmp r3, r8
    movlt r3, r8
    cmp r3, r9
    movgt r3, r9
    add r12, r6, r2, lsl #5
    add r12, r12, r2, lsl #3
    str r5, [r12]
    str r8, [r12, #4]
    str r9, [r12, #8]
    str r3, [r12, #12]
    mov r0, #0
    str r0, [r12, #16]
    add r0, r12, #20
    mov r1, r4
    push {r2}
    bl menu_copy16
    pop {r2}
    add r0, r2, #1
    str r0, [r7, #M_ITEMS_N]
    push {r2}
    bl menu_recount
    pop {r2}
    mov r0, r2
menu_add_done:
    mov r1, #ERR_OK
    pop {r4-r9, pc}
menu_add_bad:
    mov r0, #0
    mov r1, #ERR_API_ARG
    pop {r4-r9, pc}
.pool

; r0, r1 = two zero-terminated texts -> r0 = 1 when they are equal in their first 15 characters
menu_streq:
    mov r3, #15
menu_streq_loop:
    ldrb r2, [r0], #1
    ldrb r12, [r1], #1
    cmp r2, r12
    movne r0, #0
    bxne lr
    cmp r2, #0
    moveq r0, #1
    bxeq lr
    subs r3, r3, #1
    bne menu_streq_loop
    mov r0, #1
    bx lr


; r0 = script entry -> r0 = 1 when the block was not probed in the editor and the user has not allowed it yet
menu_needs_confirm:
    ldr r1, [r0, #SCRIPT_ENTRY_BLOB]
    ldrb r2, [r1, #HDR_FLAGS]
    tst r2, #BLOCK_PROBED
    movne r0, #0
    bxne lr
    ldr r2, =MENU_STATE
    ldr r3, [r2, #M_ON]
    cmp r3, #1
    movne r0, #1
    bxne lr
    ldr r1, [r1, #HDR_CHECKSUM]
    ldr r3, [r2, #M_TRUST_N]
    ldr r2, =MENU_TRUST
menu_needs_loop:
    cmp r3, #0
    moveq r0, #1
    bxeq lr
    ldr r12, [r2], #4
    cmp r12, r1
    moveq r0, #0
    bxeq lr
    sub r3, r3, #1
    b menu_needs_loop
.pool

; Plugins switched off stay off over a restart: the checksum list of the settings file holds, beside the checksums of the
; foreign plugins the user allowed, the inverted checksum (mvn) of every plugin that is off. The file format stays as it was
; (an older BLECH reads them as allowed checksums that match nothing). The loader does not start a plugin marked so.
; r0 = script entry -> r0 = 1 when the settings keep it off
menu_is_off:
    ldr r1, [r0, #SCRIPT_ENTRY_BLOB]
    ldr r1, [r1, #HDR_CHECKSUM]
    mvn r1, r1
    ldr r2, =MENU_STATE
    ldr r3, [r2, #M_ON]
    cmp r3, #1
    movne r0, #0
    bxne lr
    ldr r3, [r2, #M_TRUST_N]
    ldr r2, =MENU_TRUST
menu_off_loop:
    cmp r3, #0
    moveq r0, #0
    bxeq lr
    ldr r12, [r2], #4
    cmp r12, r1
    moveq r0, #1
    bxeq lr
    sub r3, r3, #1
    b menu_off_loop

; Before a save: for every loaded plugin the marker goes (every copy of it), and comes back when the plugin is off (loaded,
; allowed and not armed). Markers of plugins no longer on the card stay, like their allowed checksums, until the list is full:
; then the oldest of them makes room (menu_trust_room). Blechy is always armed, so he never gets one.
menu_off_sync:
    push {r4-r7, lr}
    ldr r4, =MENU_STATE
    ldr r5, =HOOK_RUNTIME
    ldr r5, [r5, #RT_HEAD]
    cmn r5, #1
    moveq r5, #0
menu_off_entry:
    cmp r5, #0
    beq menu_off_done
    ldr r6, [r5, #SCRIPT_ENTRY_BLOB]
    ldr r7, [r6, #HDR_CHECKSUM]
    mvn r7, r7
    ldr r1, [r4, #M_TRUST_N]
    ldr r2, =MENU_TRUST
    mov r3, #0
menu_off_find:
    cmp r3, r1
    bhs menu_off_keep
    ldr r12, [r2, r3, lsl #2]
    cmp r12, r7
    addne r3, r3, #1
    bne menu_off_find
    sub r1, r1, #1
    str r1, [r4, #M_TRUST_N]
menu_off_shift:
    cmp r3, r1
    movhs r3, #0
    bhs menu_off_find
    add r12, r3, #1
    ldr r12, [r2, r12, lsl #2]
    str r12, [r2, r3, lsl #2]
    add r3, r3, #1
    b menu_off_shift
menu_off_keep:
    ldrb r0, [r6, #HDR_FLAGS+1]     ; a block taken out (ACTIVE OFF, REMOVE) gets none: loaded again it is another entry
    tst r0, #BLOCK_DELETED_HI
    bne menu_off_next
    ldr r0, [r5, #SCRIPT_ENTRY_STATE]
    cmp r0, #SCRIPT_STATE_LOADED
    bne menu_off_next
    mov r0, r5
    bl menu_needs_confirm
    cmp r0, #0
    bne menu_off_next
    bl menu_trust_room
    cmp r0, #0
    beq menu_off_next
    ldr r1, [r4, #M_TRUST_N]
    ldr r2, =MENU_TRUST
    str r7, [r2, r1, lsl #2]
    add r1, r1, #1
    str r1, [r4, #M_TRUST_N]
menu_off_next:
    ldr r5, [r5, #SCRIPT_ENTRY_NEXT]
    b menu_off_entry
menu_off_done:
    pop {r4-r7, pc}
.pool

; A full list drops its oldest entry that no loaded plugin uses (neither its checksum nor its marker): a plugin removed from
; the card, or an older build of one. -> r0 = 1 when the list has room for one more entry. Keeps r4 to r8.
menu_trust_room:
    push {r4-r8, lr}
    ldr r4, =MENU_STATE
    ldr r1, [r4, #M_TRUST_N]
    cmp r1, #MENU_MAX_TRUST
    movlo r0, #1
    poplo {r4-r8, pc}
    ldr r6, =MENU_TRUST
    mov r7, #0
menu_room_scan:
    cmp r7, r1
    movhs r0, #0
    pophs {r4-r8, pc}
    ldr r8, [r6, r7, lsl #2]
    ldr r5, =HOOK_RUNTIME
    ldr r5, [r5, #RT_HEAD]
    cmn r5, #1
    moveq r5, #0
menu_room_live:
    cmp r5, #0
    beq menu_room_drop
    ldr r0, [r5, #SCRIPT_ENTRY_BLOB]
    ldr r0, [r0, #HDR_CHECKSUM]
    cmp r0, r8
    mvnne r0, r0
    cmpne r0, r8
    addeq r7, r7, #1
    beq menu_room_scan
    ldr r5, [r5, #SCRIPT_ENTRY_NEXT]
    b menu_room_live
menu_room_drop:
    sub r1, r1, #1
    str r1, [r4, #M_TRUST_N]
menu_room_shift:
    cmp r7, r1
    movhs r0, #1
    pophs {r4-r8, pc}
    add r12, r7, #1
    ldr r12, [r6, r12, lsl #2]
    str r12, [r6, r7, lsl #2]
    add r7, r7, #1
    b menu_room_shift
.pool

; r0 = script entry waiting for its confirmation: remember its checksum, run its start body, save the settings
menu_confirm:
    push {r4, r5, lr}
    mov r4, r0
    ldr r5, =MENU_STATE
    bl menu_trust_room
    ldr r1, [r4, #SCRIPT_ENTRY_BLOB]
    ldr r1, [r1, #HDR_CHECKSUM]
    ldr r2, [r5, #M_TRUST_N]
    cmp r2, #MENU_MAX_TRUST
    blo menu_confirm_add
    mov r2, #0
menu_confirm_shift:
    ldr r0, =MENU_TRUST
    ldr r3, [r0, r2, lsl #2]
    sub r12, r2, #1
    cmp r2, #0
    strne r3, [r0, r12, lsl #2]
    add r2, r2, #1
    cmp r2, #MENU_MAX_TRUST
    blo menu_confirm_shift
    mov r2, #MENU_MAX_TRUST-1
menu_confirm_add:
    ldr r0, =MENU_TRUST
    str r1, [r0, r2, lsl #2]
    add r2, r2, #1
    str r2, [r5, #M_TRUST_N]
    ldr r0, =HOOK_RUNTIME
    mov r1, r4
    mov r2, #EV_START
    ldr r3, =HOOK_INPUT
    ldr r12, =VM_SCRIPT_RUN_EVENT
    blx r12
    bl menu_settings_save
    pop {r4, r5, pc}
.pool

; The menu has three levels, the way Data Util has two. Level 0 is the one page BLECH in the ring of the firmware, behind Event
; ("press [ Enter ]"); ENTER opens level 1, the list of the groups FEATURES, PLUGINS and CUSTOMIZATION, and behind them the groups
; plugins add by declaring an app (korg.app): GAMES and TOOLS, each only when an app is declared in it, and last the page VERSION (the
; set's version and the firmware it is built for, no group). Each group is again "press [ Enter ]". ENTER on a group opens level 2,
; the pages of that group, M_GROUP (0 PLUGINS, 1 GAMES, 2 TOOLS, 3 CUSTOMIZATION, 4 FEATURES, 5 DISPLAY, 6 LED, 7 PAD COLOR, 8 POWER
; SAVE, 9 SPLASH). Those five are rows of CUSTOMIZATION that open their pages; EXIT there goes back to that row. FEATURES holds the
; built-in features with their switches: MFX 2, PATTERN CONFIRM, TAP MOTION, NOTE ASSIST, LAST PATTERN, STEREO 1 PAD, KEY PADS, FILTER TOGGLE, AUTO SAVE, GLIDE CHAIN, GLIDE SWITCH, TOUCH BPM SYNC and USB AUDIO (the main dial
; changes them, WRITE keeps them). ENTER on PLUGINS opens level 5 (M_LEVEL_PLUGIN) straight away, one page a plugin with its name and its
; state, the dial moves through the list as in the firmware's file browser, EXIT goes back to the row PLUGINS; the one page of the group, MANAGE PLUGINS, only shows when
; there is no plugin or after REMOVE, ENTER there opens the list again; ENTER on a plugin opens level 6 (M_LEVEL_PSUB), the pages of that plugin: ACTIVE (the dial switches
; it on and off, off takes it out of e2sPlugin.all), DESCRIPTION, the pages it added (korg.menu.add) and REMOVE. EXIT goes one level up. M_PAGE counts within the level, the counter shows only that level.
; Level 3 (M_LEVEL_BLECHY) is no menu: it is the last page of the ring, behind BLECH, on which Blechy, the app built into BLECH, shows
; himself (the frame hook opens and closes him by this level). Level 4 (M_LEVEL_SYNC) is the page SYNC GROUP between the Pattern and
; the Part menu: a setting of the pattern in RAM, saved with WRITE as the Pattern menu's pages. Levels 7 (M_LEVEL_GLOBAL, PLUGIN
; RUNTIME) and 8 (M_LEVEL_DU, the exports and SET INIT PATTERN) look like pages of GLOBAL PARAMETERS and DATA UTILITY: EDIT moves
; between them and the firmware's pages, EXIT goes where the firmware's EXIT goes there. Level 9 (M_LEVEL_SE, CATEGORY) looks like
; page 3 of SAMPLE EDIT, behind RENAME (script_sample_edit.s): EDIT goes back to the firmware's pages, EXIT to its entry screen.
; r0 = page -> r0 = kind (0 plugins runtime setting, 1 MFX 2 setting, 3 EXPORT ALL PLUGINS, 2, 4 and 5 unused, 6 a page a plugin
; added, 7 bottom LED mode, 8 LED red, 9 green, 10 blue, 11 backlight red, 12 green, 13 blue, 14 display invert, 15 an app,
; 16 a group in the list of level 1, 17 the page BLECH of level 0, 18 pattern confirm, 19 the page of Blechy, 20 TAP MOTION, 21 NOTE ASSIST, 33 SYNC GROUP of level 4, 73 CUT and 74 CUT BY of level 13,
; 36 a plugin of MANAGE PLUGINS, 37 REMOVE, 38 MANAGE PLUGINS, 39 DESCRIPTION, 40 SET INIT PATTERN, 41 VERSION, 42 EXPORT ALL
; CUSTOMIZATIONS, 43 EXPORT ALL EFFECTS, 44 STEREO 1 PAD, 45 LAST PATTERN, 47 LIST FULL, 48 KEY PADS, 49 FILTER TOGGLE, 51 AUTO SAVE, 52 ACTIVE, 53 KNOB LEDS, 55 USER SAMPLES, 56 DEV MODE, 57 LOADING ANIM, 58 ANIM LOOP, 59 LOAD METER, 60 IDLE SAVE, 61 GLIDE CHAIN, 62 GLIDE SWITCH, 76 USB AUDIO, 77 BUILD MODE, 78 TOUCH BPM SYNC, 63 BATTERY %, 64 TUBE, 65 TUBE DRIVE, 66 TUBE ASYM, 67 CATEGORY of level 9, 75 EXPORT PCM; 50 was HT OSC, 54 the row SAVE TO FLASH (taken out, the flash takes the settings by itself), 46 the page OFF of a plugin), r1 = its index (the plugin, the page, the app's table index, the group). Keeps r4 to r8.
menu_kind:
    push {r4, r5, lr}
    ldr r4, =MENU_STATE
    ldr r2, [r4, #M_LEVEL]
    mov r5, r0
    mov r1, #0
    cmp r2, #M_LEVEL_BLECHY
    moveq r0, #19
    beq menu_kind_done
    cmp r2, #M_LEVEL_SYNC
    moveq r0, #33
    beq menu_kind_done
    cmp r2, #M_LEVEL_CUT
    addeq r0, r5, #73
    beq menu_kind_done
    cmp r2, #M_LEVEL_GLOBAL
    moveq r0, #0
    beq menu_kind_done
    cmp r2, #M_LEVEL_DUG
    moveq r0, #71
    moveq r1, r5
    beq menu_kind_done
    cmp r2, #M_LEVEL_DU
    beq menu_kind_du
    cmp r2, #M_LEVEL_SE
    moveq r0, #67
    beq menu_kind_done
    cmp r2, #M_LEVEL_UE          ; the blue's SAMPLE EDIT: one kind, r1 the page
    moveq r0, #70
    moveq r1, r5
    beq menu_kind_done
    cmp r2, #M_LEVEL_RS          ; the blue's RESAMPLING
    moveq r0, #72
    beq menu_kind_done
    cmp r2, #M_LEVEL_PLUGIN
    beq menu_kind_list
    cmp r2, #M_LEVEL_PSUB
    beq menu_kind_plugin
    cmp r2, #0
    moveq r0, #17
    beq menu_kind_done
    cmp r2, #1
    bne menu_kind_group
    mov r0, #16
    cmp r5, #0
    moveq r1, #4
    beq menu_kind_done
    cmp r5, #1
    moveq r1, #0
    beq menu_kind_done
    cmp r5, #2
    moveq r1, #3
    beq menu_kind_done
    bl menu_page_count          ; VERSION is the last row of the list
    sub r0, r0, #1
    cmp r5, r0
    moveq r0, #41
    moveq r1, #0
    beq menu_kind_done
    sub r0, r0, #1              ; DEV MODE (the Sampler) in front of it
    cmp r5, r0
    bne menu_kind_rows
    bl menu_dev_on
    cmp r0, #0
    movne r0, #56
    movne r1, #0
    bne menu_kind_done
menu_kind_rows:
    sub r5, r5, #3
    mov r0, #0
    bl app_count
    cmp r0, #0
    beq menu_kind_no_games
    cmp r5, #0
    moveq r0, #16
    moveq r1, #1
    beq menu_kind_done
menu_kind_no_games:
    mov r0, #16
    mov r1, #2
    b menu_kind_done
menu_kind_du:
    bl menu_du_kind
    mov r1, #0
    b menu_kind_done
menu_kind_group:
    ldr r3, [r4, #M_GROUP]
    cmp r3, #0
    moveq r0, #38               ; PLUGINS: MANAGE PLUGINS
    beq menu_kind_done
    cmp r3, #4
    beq menu_kind_features
    cmp r3, #5                  ; DISPLAY, LED, PAD COLOR, POWER SAVE, SPLASH (5 to 9) and CUSTOMIZATION (3): the kinds of their pages from tables
    bhs menu_kind_sub
    cmp r3, #3
    bne menu_kind_apps
    ldr r1, =custom_kinds
    ldrb r0, [r1, r5]
    cmp r0, #16
    addeq r1, r5, #5            ; rows 0 to 4 open the groups 5 to 9
    movne r1, #0
    b menu_kind_done
menu_kind_sub:
    ldr r1, =sub_kinds
    sub r3, r3, #5
    add r1, r1, r3, lsl #4
    ldrb r0, [r1, r5]
    mov r1, #0
    b menu_kind_done
menu_kind_features:
    bl menu_page_count          ; BUILD MODE, where the set has it, is the last page, before it KEY PADS, FILTER TOGGLE, AUTO SAVE, GLIDE CHAIN, GLIDE SWITCH, TOUCH BPM SYNC and USB AUDIO, behind LAST PATTERN and STEREO 1 PAD where the set has them, and TUBE, TUBE DRIVE and TUBE ASYM right before them where it has tube-curve
    mov r1, #0
    mov r2, r0
    bl bld_present
    mov r0, r2
    bne menu_kind_ft_last
    sub r0, r0, #1
    cmp r5, r0
    moveq r0, #77
    beq menu_kind_done
menu_kind_ft_last:
    sub r0, r0, #1
    cmp r5, r0
    moveq r0, #76
    beq menu_kind_done
    sub r0, r0, #1
    cmp r5, r0
    moveq r0, #78
    beq menu_kind_done
    sub r0, r0, #1
    cmp r5, r0
    moveq r0, #62
    beq menu_kind_done
    sub r0, r0, #1
    cmp r5, r0
    moveq r0, #61
    beq menu_kind_done
    sub r0, r0, #1
    cmp r5, r0
    moveq r0, #51
    beq menu_kind_done
    sub r0, r0, #1
    cmp r5, r0
    moveq r0, #49
    beq menu_kind_done
    sub r0, r0, #1
    cmp r5, r0
    moveq r0, #48
    beq menu_kind_done
    mov r2, r0
    bl tube_patched
    bne menu_kind_ft_head
    sub r0, r2, #1
    cmp r5, r0
    moveq r0, #66
    beq menu_kind_done
    sub r0, r0, #1
    cmp r5, r0
    moveq r0, #65
    beq menu_kind_done
    sub r0, r0, #1
    cmp r5, r0
    moveq r0, #64
    beq menu_kind_done
menu_kind_ft_head:
    mov r0, #21
    cmp r5, #4
    moveq r0, #45               ; LAST PATTERN where the set has it, STEREO 1 PAD behind it (or at 4 without LAST PATTERN)
    ldr r12, =LP_CODE
    ldr r12, [r12]
    cmn r12, #1
    addeq r12, r5, #1
    movne r12, r5
    cmp r12, #5
    moveq r0, #44
    cmp r5, #2
    moveq r0, #20
    cmp r5, #1
    moveq r0, #18
    cmp r5, #0
    moveq r0, #1
    b menu_kind_done
menu_kind_apps:
    cmp r3, #2
    bne menu_kind_nth
    mov r0, #0
    bl app_count
    add r5, r5, r0
menu_kind_nth:
    mov r1, r5
    bl app_nth
    mov r0, #15
    b menu_kind_done
menu_kind_list:                 ; a plugin, and behind the last one LIST FULL when the folder has more files than the list holds
    bl menu_psel_total
    cmp r5, r0
    movhs r0, #47
    bhs menu_kind_done
    mov r0, #36
    mov r1, r5
    strb r5, [r4, #M_PSEL]      ; the plugin this page shows is the one ACTIVE, DESCRIPTION, REMOVE and loading are about
    b menu_kind_done
menu_kind_plugin:               ; ACTIVE, DESCRIPTION, the pages the plugin added (korg.menu.add), REMOVE
    ldrb r1, [r4, #M_PSEL]
    cmp r5, #0
    moveq r0, #52
    beq menu_kind_done
    cmp r5, #1
    moveq r0, #39
    beq menu_kind_done
    mov r0, r1
    bl menu_entry
    cmp r0, #0
    moveq r0, #37
    beq menu_kind_psel
    sub r1, r5, #2
    bl menu_item_nth
    cmp r0, #0
    movge r1, r0
    movge r0, #6
    bge menu_kind_done
    mov r0, #37                 ; REMOVE behind the pages it added
menu_kind_psel:
    ldrb r1, [r4, #M_PSEL]
menu_kind_done:
    pop {r4, r5, pc}
.pool

; -> r0 = 1 and Z set when the set has the patch tube-curve (TUBE_MARK holds TUBE_MARK_ON), else r0 = 0 and Z clear. Keeps r1 to r12.
tube_patched:
    push {r1, lr}
    ldr r1, =TUBE_MARK
    ldrb r0, [r1]
    ldrb r1, [r1, #1]
    orr r0, r0, r1, lsl #8
    ldr r1, =TUBE_MARK_ON
    cmp r0, r1
    moveq r0, #1
    movne r0, #0
    pop {r1, pc}
; Called from the frame hook past the first main screen (UI task, from where Korg's part edits write the DSP over the host port as
; well, the DSP runs by then): sends the parameter block of the TUBE field of byte 7 (MX_FLAGS2) and TUBE ASYM to TUBE_PARAM when
; they are not the ones sent last (M_TUBE_SENT), so a page's change sounds the next frame and a start with TUBE ON sends its block
; once. The block: gp (the gain of the positive half, g times the TUBE ASYM factor), then the row of tube_rows; all 0 for OFF.
; Nothing without the patch tube-curve. Clobbers r0 to r3 and r12.
tube_tick:
    push {r4, lr}
    ldr r4, =MENU_STATE
    ldr r0, [r4, #M_ON]
    cmp r0, #1
    popne {r4, pc}
    bl tube_patched
    popne {r4, pc}
    ldrb r1, [r4, #MX_FLAGS2]
    mov r1, r1, lsr #FLAGS2_TUBE_SHIFT
    ldrb r2, [r4, #M_TUBE_ASYM]
    eor r2, r2, #TUBE_ASYM_DEFAULT
    cmp r1, #0                  ; OFF sends the zero block whatever TUBE ASYM is: one key, so a start with TUBE OFF sends nothing
    moveq r2, #0
    orr r3, r1, r2, lsl #3
    ldrb r0, [r4, #M_TUBE_SENT]
    cmp r0, r3
    popeq {r4, pc}
    strb r3, [r4, #M_TUBE_SENT]
    sub sp, sp, #40
    mov r0, #0
    mov r3, #40
tube_tick_clear:
    subs r3, r3, #4
    str r0, [sp, r3]
    bne tube_tick_clear
    cmp r1, #0
    beq tube_tick_send
    ldr r3, =tube_asym
    ldr r2, [r3, r2, lsl #2]    ; the TUBE ASYM factor, Q15
    ldr r3, =tube_rows
    sub r1, r1, #1
    mov r0, #36
    mla r3, r0, r1, r3          ; the row of this TUBE DRIVE
    ldr r0, [r3, #4]            ; g, high half
    mov r0, r0, lsr #16
    mul r0, r2, r0
    mov r0, r0, lsr #15
    mov r0, r0, lsl #16
    str r0, [sp]                ; gp
    mov r1, #36
tube_tick_copy:
    subs r1, r1, #4
    ldr r0, [r3, r1]
    add r2, sp, #4
    str r0, [r2, r1]
    bne tube_tick_copy
tube_tick_send:
    ldr r0, =TUBE_PARAM         ; the DSP address, the source, 20 halfwords
    mov r1, sp
    mov r2, #20
    ldr r12, =HW_DSP_WRITE
    blx r12
    add sp, sp, #40
    pop {r4, pc}
.pool
; the row per TUBE DRIVE 1 to 7: a, g, shift, e, q7, q5, q3, q1, on (tools/dsp/tube_model.py row(); test_tube_curve.py compares)
tube_rows:
    .word 0x703D0000, 0x45300000, 0xFFFFFFFE, 0x00000004, 0x0E030000, 0xE58DFEE8, 0xF79763A9, 0x3B5D1D16, 0x00000001   ; TUBE DRIVE 1
    .word 0x6B850000, 0x6EB40000, 0xFFFFFFFE, 0x00000003, 0x11990000, 0xDEC87B93, 0xF5703244, 0x4A907459, 0x00000001   ; TUBE DRIVE 2
    .word 0x67140000, 0x59F20000, 0xFFFFFFFF, 0x00000002, 0x16060000, 0xD66FB35D, 0xF2C8C75D, 0x5D4D0AD5, 0x00000001   ; TUBE DRIVE 3
    .word 0x61AC0000, 0x45300000, 0x00000000, 0x00000002, 0x0F150000, 0xE388B415, 0xF6F2E8D5, 0x3FE65112, 0x00000001   ; TUBE DRIVE 4
    .word 0x5D6E0000, 0x6EB40000, 0x00000000, 0x00000001, 0x177D0000, 0xD3AAD57A, 0xF1E762A8, 0x6384494A, 0x00000001   ; TUBE DRIVE 5
    .word 0x58980000, 0x567D0000, 0x00000001, 0x00000001, 0x17470000, 0xD4108689, 0xF207B835, 0x62A00305, 0x00000001   ; TUBE DRIVE 6
    .word 0x53150000, 0x45300000, 0x00000002, 0x00000001, 0x17470000, 0xD4108689, 0xF207B835, 0x62A00305, 0x00000001   ; TUBE DRIVE 7
; the TUBE ASYM factor of the positive half, 0 to 7, Q15 (tools/dsp/tube_model.py ASYM_K)
tube_asym:
    .word 0x8000, 0x7A3D, 0x747B, 0x6EB8, 0x68F6, 0x6333, 0x5D71, 0x57AE

; Our pages of DATA UTILITY, in this order where the build has them: EXPORT ALL CUSTOMIZATIONS, EXPORT ALL PLUGINS, EXPORT ALL
; EFFECTS (the Sampler builds, they have the effect collection), SET INIT PATTERN (where the set has the patch init-pattern),
; IMPORT SAMPLE and SAMPLE EDIT (the blue, where the set has user-samples' run time code), EXPORT PCM (the blue).
; -> r0 = a mask, bit n set when the page of du_kinds[n] is there. Clobbers r1.
menu_du_mask:
    push {lr}
    bl menu_us_api              ; IMPORT SAMPLE and SAMPLE EDIT where the set has the run time code of user-samples (the blue)
    cmp r0, #0
    movne r0, #48
    orr r0, r0, #DU_BUILT
    ldr r1, =INIT_CODE
    ldr r1, [r1]
    cmn r1, #1
    orrne r0, r0, #8
    pop {pc}
; -> r0 = how many of our pages DATA UTILITY has. Clobbers r1 and r2.
menu_du_count:
    push {lr}
    bl menu_du_mask
    mov r1, r0
    mov r0, #0
menu_du_count_loop:
    movs r1, r1, lsr #1
    addcs r0, r0, #1
    bne menu_du_count_loop
    pop {pc}
; r0 = page of level 8 -> r0 = its kind. Clobbers r1 to r3.
menu_du_kind:
    push {r4, lr}
    mov r4, r0
    bl menu_du_mask
    mov r1, r0
    mov r0, #3
    ldr r2, =du_kinds
menu_du_kind_loop:
    cmp r1, #0
    popeq {r4, pc}
    tst r1, #1
    beq menu_du_kind_next
    subs r4, r4, #1
    ldrbmi r0, [r2]
    popmi {r4, pc}
menu_du_kind_next:
    mov r1, r1, lsr #1
    add r2, r2, #1
    b menu_du_kind_loop
.pool

; -> r0 = how many pages the current level has. Keeps r4 to r8.
menu_page_count:
    push {r4, lr}
    ldr r4, =MENU_STATE
    ldr r1, [r4, #M_LEVEL]
    cmp r1, #M_LEVEL_DUG
    moveq r0, #5
    popeq {r4, pc}
    cmp r1, #M_LEVEL_UE
    moveq r0, #UE_PAGES
    popeq {r4, pc}
    cmp r1, #M_LEVEL_RS
    bne menu_count_not_rs
    bl menu_count_rs
    pop {r4, pc}
menu_count_not_rs:
    cmp r1, #M_LEVEL_PSUB
    beq menu_count_plugin
    cmp r1, #M_LEVEL_PLUGIN
    beq menu_count_list_plugins
    cmp r1, #M_LEVEL_DU
    beq menu_count_du
    cmp r1, #M_LEVEL_SE
    beq menu_count_se
    cmp r1, #M_LEVEL_CUT
    moveq r0, #CUT_PAGES
    popeq {r4, pc}
    cmp r1, #M_LEVEL_BLECHY
    cmpne r1, #M_LEVEL_SYNC
    cmpne r1, #M_LEVEL_GLOBAL
    cmpne r1, #0
    bne menu_count_level1
    mov r0, #1
    pop {r4, pc}
menu_count_du:
    bl menu_du_count
    pop {r4, pc}
menu_count_list_plugins:        ; one page a plugin, LIST FULL behind them; never none, ENTER on MANAGE PLUGINS does not open an empty list
    bl menu_psel_total
    ldr r1, =LIST_MORE
    ldrb r1, [r1]
    cmp r1, #1                  ; LIST_WORK is FF at power-on until the list is read once
    addeq r0, r0, #1
    cmp r0, #1
    movlo r0, #1
    pop {r4, pc}
menu_count_level1:
    cmp r1, #1
    bne menu_count_group
    mov r4, #4                  ; FEATURES, PLUGINS, CUSTOMIZATION, VERSION, and GAMES and TOOLS where an app is declared in them
    mov r0, #0
    bl app_count
    cmp r0, #0
    addne r4, r4, #1
    mov r0, #1
    bl app_count
    cmp r0, #0
    addne r4, r4, #1
    bl menu_dev_on              ; and DEV MODE on the Sampler
    add r4, r4, r0
    mov r0, r4
    pop {r4, pc}
menu_count_group:
    ldr r1, [r4, #M_GROUP]
    cmp r1, #0
    beq menu_count_plugins
    cmp r1, #3
    bne menu_count_features
    mov r0, #2                  ; DISPLAY and LED
    ldr r1, =PC_CODE
    ldr r1, [r1]
    cmn r1, #1
    beq menu_count_out          ; without the pad colours there is no PAD COLOR and no splash page (the splash editor comes with them)
    add r0, r0, #2              ; PAD COLOR and POWER SAVE (its LED DIMMING is in the pad colours patch)
    ldr r1, =SPLASH_IMPORT
    ldr r1, [r1]
    cmn r1, #1
    addne r0, r0, #1            ; SPLASH (IMPORT, DRAW and RESET), where the build has the splash editor
    b menu_count_out
menu_count_features:
    cmp r1, #5
    blo menu_count_list
    ldr r0, =sub_counts
    sub r1, r1, #5
    ldrb r0, [r0, r1]
    cmp r1, #4                  ; SPLASH: LOADING ANIM and ANIM LOOP where the set has the loading animation
    bne menu_count_led
    ldr r1, =MEDIA_CODE
    ldr r1, [r1]
    cmn r1, #1
    addne r0, r0, #2
    b menu_count_out
menu_count_led:
    cmp r1, #1                  ; LED without the pad colours: no KNOB LEDS (the patch pad-colors sends the LEDs)
    bne menu_count_out
    ldr r1, =PC_CODE
    ldr r1, [r1]
    cmn r1, #1
    subeq r0, r0, #1
    b menu_count_out
menu_count_list:
    cmp r1, #3
    bls menu_count_apps
    mov r0, #11                 ; FEATURES: the four switches, KEY PADS, FILTER TOGGLE, AUTO SAVE, GLIDE CHAIN, GLIDE SWITCH, TOUCH BPM SYNC and USB AUDIO, LAST PATTERN and STEREO 1 PAD where the set has their patches, TUBE, TUBE DRIVE and TUBE ASYM (before KEY PADS) where it has tube-curve, BUILD MODE where it has build-mode
    mov r1, r0
    bl tube_patched
    addeq r1, r1, #3
    bl bld_present
    addeq r1, r1, #1
    mov r0, r1
    ldr r1, =LP_CODE
    ldr r1, [r1]
    cmn r1, #1
    addne r0, r0, #1
    ldr r1, =SP_CODE
    ldr r1, [r1]
    cmn r1, #1
    addne r0, r0, #1
    b menu_count_out
menu_count_apps:
    sub r0, r1, #1
    bl app_count
menu_count_out:
    pop {r4, pc}
menu_count_plugins:             ; MANAGE PLUGINS
    mov r0, #1
    pop {r4, pc}
menu_count_plugin:              ; a plugin that is not loaded has ACTIVE, DESCRIPTION and REMOVE, a loaded one its pages as well
    ldrb r0, [r4, #M_PSEL]
    bl menu_entry
    cmp r0, #0
    moveq r0, #3
    popeq {r4, pc}
    mvn r1, #0
    bl menu_item_nth
    add r0, r1, #3
    pop {r4, pc}
.pool

; Called by the constructor: the page M_ENTER (-1 is the last one) within the current level becomes M_PAGE. What an earlier ENTER
; said (M_STATUS) is cleared, the screen opens on "press [ Enter ]". Clobbers r0 to r3.
menu_enter_page:
    push {lr}
    ldr r3, =MENU_STATE
    mov r0, #0
    str r0, [r3, #M_LISTED]
    str r0, [r3, #M_STATUS]
    strb r0, [r3, #M_IS_STEP]
    strb r0, [r3, #M_SPLASH_OPEN]
    bl menu_page_count
    ldr r3, =MENU_STATE
    ldr r1, [r3, #M_ENTER]
    cmp r1, r0
    movhs r1, r0
    subhs r1, r1, #1
    cmp r1, #0
    movlt r1, #0
    str r1, [r3, #M_PAGE]
    pop {pc}
.pool

; -> r1 = the counter's index, r2 = its total, for the page counter. On level 0 it is the place in the ring of the firmware (31 of
; 32, the counter shows the index plus one), on level 3 (Blechy) the last place, on level 4 (SYNC GROUP) the place behind CHAIN REPEAT,
; on levels 7 and 8 the places behind GLOBAL PARAMETERS' and DATA UTILITY's own pages; below it the page within the level. Sets M_RAW
; so the counter hooks leave the numbers alone. Clobbers r0 to r3.
menu_counter_args:
    push {lr}
    ldr r3, =MENU_STATE
    mov r1, #1
    str r1, [r3, #M_RAW]
    ldr r1, [r3, #M_LEVEL]
    ldr r2, [r3, #M_COUNT]
    add r2, r2, #MENU_RING_TOTAL+MENU_RING_TAIL
    cmp r1, #M_LEVEL_SYNC
    moveq r1, #MENU_SYNC_AT
    popeq {pc}
    cmp r1, #M_LEVEL_CUT
    ldreq r1, [r3, #M_PAGE]
    addeq r1, r1, #MENU_CUT_AT+HAS_SYNC
    popeq {pc}
    cmp r1, #M_LEVEL_BLECHY
    subeq r1, r2, #1
    popeq {pc}
    cmp r1, #0
    subeq r1, r2, #2
    popeq {pc}
    cmp r1, #M_LEVEL_GLOBAL
    moveq r1, #GLOBAL_PAGES
    moveq r2, #GLOBAL_PAGES+1
    popeq {pc}
    cmp r1, #M_LEVEL_SE
    beq menu_counter_se_level
    cmp r1, #M_LEVEL_DU
    bne menu_counter_level
    bl dug_own_entry
    bl dug_find
    cmp r2, #0
    popne {pc}
    bl menu_du_count
    add r2, r0, #DU_PAGES
    ldr r3, =MENU_STATE
    ldr r1, [r3, #M_PAGE]
    add r1, r1, #DU_PAGES
    pop {pc}
menu_counter_level:
    bl menu_page_count
    mov r2, r0
    ldr r3, =MENU_STATE
    ldr r1, [r3, #M_PAGE]
    ldrb r0, [r3, #M_BRW_ON]    ; SPLASH IMPORT with files counts them, as the firmware's browser
    cmp r0, #1
    ldreq r1, [r3, #M_BRW_SEL]
    ldreq r2, [r3, #M_BRW_N]
    pop {pc}
.pool

; r0 = the group to go into (on level 1), r1 = the screen object: ENTER on level 0 opens the list, on level 1 the group. Shows the first page.
menu_go_in:
    push {r4, lr}
    mov r4, r1
    ldr r2, =MENU_STATE
    ldr r3, [r2, #M_LEVEL]
    cmp r3, #0
    bne menu_go_group
    mov r3, #1
    str r3, [r2, #M_LEVEL]
    ldr r0, [r2, #M_TOP]        ; the list opens on the group it was last left from (device 18.10.)
    b menu_go_page
menu_go_group:
    cmp r3, #2                  ; COLORS inside CUSTOMIZATION: only the group changes, M_TOP keeps the list's page
    beq menu_go_sub
    ldr r3, [r2, #M_PAGE]
    str r3, [r2, #M_TOP]
    mov r3, #2
    str r3, [r2, #M_LEVEL]
menu_go_sub:
    str r0, [r2, #M_GROUP]
    mov r0, #0
menu_go_page:
    str r0, [r2, #M_PAGE]
    str r0, [r2, #M_ENTER]
    mov r3, #0
    str r3, [r2, #M_STATUS]
    str r3, [r2, #M_LISTED]
    mov r0, r4
    bl menu_show
    pop {r4, pc}
.pool

; r0 = index -> r0 = the script entry, 0 when there is none. Blechy (his block lies outside the pool) is no page and not counted.
menu_entry:
    ldr r1, =HOOK_RUNTIME
    ldr r1, [r1, #RT_HEAD]
    cmn r1, #1
    moveq r1, #0
menu_entry_loop:
    cmp r1, #0
    moveq r0, #0
    bxeq lr
    ldr r2, [r1, #SCRIPT_ENTRY_BLOB]
    ldr r3, =HOOK_POOL
    cmp r2, r3
    blo menu_entry_next
    ldrb r3, [r2, #HDR_FLAGS+1]
    tst r3, #BLOCK_DELETED_HI
    bne menu_entry_next
    cmp r0, #0
    moveq r0, r1
    bxeq lr
    sub r0, r0, #1
menu_entry_next:
    ldr r1, [r1, #SCRIPT_ENTRY_NEXT]
    b menu_entry_loop
.pool

; r0 = script entry, r1 = n -> r0 = the index in MENU_ITEMS of the n-th page it added (korg.menu.add), -1 when it added fewer;
; r1 = how many it added. Clobbers r2, r3 and r12.
menu_item_nth:
    push {r4, r5, r6}
    ldr r2, =MENU_STATE
    ldr r2, [r2, #M_ITEMS_N]
    ldr r3, =MENU_ITEMS
    mov r12, #0
    mov r4, #0
    mvn r5, #0
menu_item_nth_loop:
    cmp r12, r2
    bhs menu_item_nth_done
    ldr r6, [r3], #40
    cmp r6, r0
    bne menu_item_nth_next
    cmp r4, r1
    moveq r5, r12
    add r4, r4, #1
menu_item_nth_next:
    add r12, r12, #1
    b menu_item_nth_loop
menu_item_nth_done:
    mov r0, r5
    mov r1, r4
    pop {r4, r5, r6}
    bx lr
.pool

; r0 = script entry, r1 = the status when done: REMOVE (0x51). As menu_drop, then back on MANAGE PLUGINS, which shows the result.
; Clobbers r0 to r3 and r12.
menu_delete:
    push {r4, lr}
    bl menu_drop
    bl menu_to_manage
    pop {r4, pc}

; r0 = script entry, r1 = the status when done (M_STATUS gets it, or the error of the write). A plugin that runs stops (as with
; ACTIVE OFF), its block is marked in RAM so the lists and EXPORT leave it out, and e2sPlugin.all is written again without it, also
; when none is left; the block stays in the pool until the next start. Clobbers r0 to r3 and r12.
menu_drop:
    push {r4, r5, lr}
    mov r5, r1
    ldr r1, [r0, #SCRIPT_ENTRY_STATE]
    cmp r1, #SCRIPT_STATE_ARMED
    moveq r1, #SCRIPT_STATE_LOADED
    streq r1, [r0, #SCRIPT_ENTRY_STATE]
    ldr r1, [r0, #SCRIPT_ENTRY_BLOB]
    ldrb r2, [r1, #HDR_FLAGS+1]
    orr r2, r2, #BLOCK_DELETED_HI
    strb r2, [r1, #HDR_FLAGS+1]
    mov r0, #1
    bl menu_export
    bl menu_recount
    ldr r4, =MENU_STATE
    ldr r0, [r4, #M_STATUS]
    cmp r0, #2
    moveq r0, r5
    str r0, [r4, #M_STATUS]
    pop {r4, r5, pc}
.pool

; ACTIVE turned up on a plugin that is not loaded: loads and starts it from its file (menu_load_psel), then writes e2sPlugin.all with
; it, so it is on again over a restart, the way ACTIVE OFF took it out. M_STATUS: 0, or what went wrong. Clobbers r0 to r3 and r12.
menu_pon:
    push {r4, r5, r6, lr}
    ldr r4, =MENU_STATE
    ldr r5, [r4, #M_NSCRIPTS]
    bl menu_load_psel
    ldr r0, [r4, #M_NSCRIPTS]
    cmp r0, r5
    pople {r4, r5, r6, pc}
    mov r0, #0
    bl menu_export
    ldr r0, [r4, #M_STATUS]
    cmp r0, #2
    moveq r0, #0
    str r0, [r4, #M_STATUS]
    pop {r4, r5, r6, pc}

; ACTIVE turned down, r0 = the loaded plugin SELECT PLUGIN chose: it stops and goes out of e2sPlugin.all (menu_drop), its *.blech
; stays on the card, and the page stays on it: M_PSEL follows it to its place among the plugins that are not loaded, so ACTIVE shows
; OFF and the dial up loads it again. A plugin without a file (only in e2sPlugin.all) would be gone for good, so it is only switched
; off; the settings keep it off over a restart (menu_off_sync). M_STATUS: 0, or the error of the write. Clobbers r0 to r3 and r12.
menu_poff:
    push {r4-r8, lr}
    ldr r4, =MENU_STATE
    mov r6, r0
    ldrb r0, [r4, #M_PSEL]
    bl menu_psel_file
    movs r5, r0
    bmi menu_poff_ram
    mov r0, r6
    mov r1, #0
    bl menu_drop
    ldr r6, [r4, #M_NSCRIPTS]
    mov r7, #0
menu_poff_place:                ; its file is the r5-th of the list: the files before it that are not loaded come before it
    cmp r7, r5
    bhs menu_poff_placed
    mov r0, r7
    bl menu_file_entry
    cmp r0, #0
    addeq r6, r6, #1
    add r7, r7, #1
    b menu_poff_place
menu_poff_placed:
    strb r6, [r4, #M_PSEL]
    pop {r4-r8, pc}
menu_poff_ram:
    ldr r1, [r6, #SCRIPT_ENTRY_STATE]
    cmp r1, #SCRIPT_STATE_ARMED
    moveq r1, #SCRIPT_STATE_LOADED
    streq r1, [r6, #SCRIPT_ENTRY_STATE]
    pop {r4-r8, pc}
.pool

; Back on the page MANAGE PLUGINS (level 2 of PLUGINS), the list on its first plugin the next time. Clobbers r0 and r1.
menu_to_manage:
    ldr r1, =MENU_STATE
    mov r0, #0
    strb r0, [r1, #M_PSEL]
    str r0, [r1, #M_PAGE]
    str r0, [r1, #M_ENTER]
    mov r0, #2
    str r0, [r1, #M_LEVEL]
    bx lr
.pool

; REMOVE of the plugin SELECT PLUGIN chose: a loaded one goes as with OFF (menu_delete), then its file is deleted from the card (f_unlink
; of the firmware), so it is no longer in the list; a plugin that is only a file loses the file. M_STATUS: 0x51 removed, 0x56 the file
; stays (the blue Electribe 2's FatFs has no f_unlink), 0x57 the folder changed since the list was read, 0x20 + the FatFs code when the
; card refuses; when e2sPlugin.all could not be written, that error and the file stays. Clobbers r0 to r3 and r12.
menu_remove:
    push {r4-r6, lr}
    ldr r4, =MENU_STATE
    ldrb r0, [r4, #M_PSEL]
    bl menu_psel_file           ; before menu_delete: the file is found by the name of the loaded block
    mov r5, r0
    ldrb r0, [r4, #M_PSEL]
    bl menu_entry
    cmp r0, #0
    beq menu_remove_file
    mov r1, #0x51
    bl menu_delete
    ldr r0, [r4, #M_STATUS]
    cmp r0, #0x51
    popne {r4-r6, pc}
    b menu_remove_unlink
menu_remove_file:
    bl menu_to_manage
menu_remove_unlink:
    mov r0, #0x51
    cmp r5, #0
    blt menu_remove_status      ; a plugin only in e2sPlugin.all has no file
    ldr r6, =FS_UNLINK          ; 0 where the build has none (tools/patch/script_hooks.py)
    cmp r6, #0
    moveq r0, #0x56
    beq menu_remove_status
    mov r0, r5
    bl menu_find_listed
    cmp r0, #0
    moveq r0, #0x57
    beq menu_remove_status
    ldr r0, =LIST_PATH
    mov r12, r6
    bl card_call
    cmp r0, #0
    addne r0, r0, #0x20
    moveq r0, #0x51
menu_remove_status:
    str r0, [r4, #M_STATUS]
    pop {r4-r6, pc}
.pool

; Counts the loaded scripts (not Blechy, whose block lies outside the pool, nor a deleted one) and sets the number of pages. Runs after the loader and after an import.
menu_recount:
    ldr r2, =MENU_STATE
    ldr r0, [r2, #M_ON]
    cmp r0, #1
    bxne lr
    ldr r0, =HOOK_RUNTIME
    ldr r0, [r0, #RT_HEAD]
    mov r1, #0
    cmn r0, #1
    moveq r0, #0
menu_recount_loop:
    cmp r0, #0
    beq menu_recount_done
    ldr r3, [r0, #SCRIPT_ENTRY_BLOB]
    ldr r12, =HOOK_POOL
    cmp r3, r12
    blo menu_recount_next
    ldrb r12, [r3, #HDR_FLAGS+1]
    tst r12, #BLOCK_DELETED_HI
    addeq r1, r1, #1
menu_recount_next:
    cmp r1, #MENU_MAX_SCRIPTS
    bhs menu_recount_done
    ldr r0, [r0, #SCRIPT_ENTRY_NEXT]
    b menu_recount_loop
menu_recount_done:
    str r1, [r2, #M_NSCRIPTS]
    mov r1, #1
    str r1, [r2, #M_COUNT]
    bx lr
.pool
menu_recount_end:

; Writes every loaded block as e2sPlugin.all in one pass (header, then the blocks as they sit in the pool), a deleted one left out.
; r0 = 1 writes the file also with no block (DELETE PLUGIN of the last one), 0 refuses that (EXPORT).
; Sets M_STATUS: 2 written, 0x30 nothing loaded, 0x20 + code of the failing FatFs call otherwise.
menu_export:
    push {r4-r11, lr}
    mov r11, r0
    ldr r4, =MENU_STATE
    ldr r5, =HOOK_CARD
    add r6, r5, #CARD_FIL
    ldr r7, =HOOK_RUNTIME
    ldr r7, [r7, #RT_HEAD]
    cmn r7, #1
    moveq r7, #0
    mov r8, #0
    mov r9, #ARCHIVE_HEADER_SIZE
    mvn r0, #0
    str r0, [r5, #CARD_CRC]
    mov r10, r7
menu_export_scan:
    cmp r10, #0
    beq menu_export_scanned
    ldr r0, [r10, #SCRIPT_ENTRY_BLOB]
    ldr r2, =HOOK_POOL
    cmp r0, r2
    blo menu_export_scan_next
    ldrb r1, [r0, #HDR_FLAGS+1]
    tst r1, #BLOCK_DELETED_HI
    bne menu_export_scan_next
    ldr r1, [r0, #HDR_TOTAL_SIZE]
    add r9, r9, r1
    add r8, r8, #1
    bl card_crc
menu_export_scan_next:
    ldr r10, [r10, #SCRIPT_ENTRY_NEXT]
    b menu_export_scan
menu_export_scanned:
    cmp r8, #0
    cmpeq r11, #0
    moveq r0, #0x30
    beq menu_export_status
    ldr r11, =MENU_FILE_A
    ldr r0, =ARCHIVE_MAGIC
    str r0, [r11]
    mov r0, #ARCHIVE_VERSION
    strb r0, [r11, #4]
    mov r0, #0
    strb r0, [r11, #5]
    strb r8, [r11, #6]
    mov r0, r8, lsr #8
    strb r0, [r11, #7]
    str r9, [r11, #8]
    ldr r0, [r5, #CARD_CRC]
    mvn r0, r0
    str r0, [r11, #12]
    mov r0, r6
    ldr r1, =export_path
    bl card_create
    cmp r0, #0
    bne menu_export_fail
    mov r0, r6
    mov r1, r11
    mov r2, #ARCHIVE_HEADER_SIZE
    add r3, r5, #CARD_BR
    ldr r12, =FS_WRITE
    bl card_call
    cmp r0, #0
    bne menu_export_close
    ldr r0, [r5, #CARD_BR]
    cmp r0, #ARCHIVE_HEADER_SIZE
    movne r0, #2
    bne menu_export_close
    mov r10, r7
menu_export_write:
    cmp r10, #0
    beq menu_export_done
    ldr r1, [r10, #SCRIPT_ENTRY_BLOB]
    ldr r2, =HOOK_POOL
    cmp r1, r2
    blo menu_export_write_next
    ldrb r2, [r1, #HDR_FLAGS+1]
    tst r2, #BLOCK_DELETED_HI
    bne menu_export_write_next
    ldr r2, [r1, #HDR_TOTAL_SIZE]
    mov r0, r6
    add r3, r5, #CARD_BR
    ldr r12, =FS_WRITE
    bl card_call
    cmp r0, #0
    bne menu_export_close
    ldr r1, [r10, #SCRIPT_ENTRY_BLOB]
    ldr r2, [r1, #HDR_TOTAL_SIZE]
    ldr r0, [r5, #CARD_BR]
    cmp r0, r2
    movne r0, #2
    bne menu_export_close
menu_export_write_next:
    ldr r10, [r10, #SCRIPT_ENTRY_NEXT]
    b menu_export_write
menu_export_done:
    mov r0, r6
    ldr r12, =FS_CLOSE
    bl card_call
    cmp r0, #0
    bne menu_export_fail
    str r8, [r4, #M_NSCRIPTS]
    bl menu_settings_save           ; and the settings, so the plugins switched off stay off (the page shows the export)
    mov r0, #2
    b menu_export_status
menu_export_close:
    mov r9, r0
    mov r0, r6
    ldr r12, =FS_CLOSE
    bl card_call
    mov r0, r9
menu_export_fail:
    add r0, r0, #0x20
menu_export_status:
    str r0, [r4, #M_STATUS]
    pop {r4-r11, pc}
export_path:
    .asciz "SD:KORG/blechtribe/Plugin/e2sPlugin.all"
.align 4
.pool
menu_export_end:

; ---- Korg's "Working..." window over the screen while work of a key or of the card watch holds the UI task (card reads and writes,
; flash writes). The firmware opens this window (WK_INDEX in the screen factory) from a message of its command task, whose work then
; runs beside the UI task; ours runs in the UI task itself, so nothing would be drawn until it ends. menu_working opens the window
; with the firmware's own call (WK_OPEN), draws the screen once with the screen manager's tick and hands the frame to the display
; flush the way every frame ends (through its call site 0xC008370C, so the look of DISPLAY INVERT applies); the 40 ms display send
; then shows it while the work waits on the card or the flash. menu_working_end closes it with the firmware's close (WK_CLOSE), only
; when it is still the window open (an error box the work opened stays). UI task only. Clobbers r0 to r3 and r12.
menu_working:
    push {r4, lr}
    ldr r4, =SCREEN_MANAGER
    ldr r4, [r4]
    cmp r4, #0
    cmnne r4, #1
    popeq {r4, pc}
    add r0, r4, #0x10
    mov r1, #WK_INDEX
    mov r2, #0
    ldr r12, =WK_OPEN
    blx r12
    mov r0, #1
    strb r0, [r4, #UI_REDRAW_AT]
    add r0, r4, #0x10
    ldr r12, =0xC006F178        ; the screen manager's tick: the screen and the window into the frame buffer
    blx r12
    ldr r0, =0xC031BB2C
    mov r1, #2
    mov r2, #0
    ldr r12, =0xC008370C        ; the frame function's tail call into the display flush
    blx r12
    pop {r4, pc}

menu_working_end:
    push {r4, lr}
    ldr r4, =SCREEN_MANAGER
    ldr r4, [r4]
    cmp r4, #0
    cmnne r4, #1
    popeq {r4, pc}
    ldr r0, [r4, #0x24]         ; the window open, and which one
    cmp r0, #0
    popeq {r4, pc}
    ldr r0, [r4, #0x30]
    cmp r0, #WK_INDEX
    popne {r4, pc}
    add r0, r4, #0x10
    ldr r12, =WK_CLOSE
    blx r12
    pop {r4, pc}
.pool

; Lists the *.blech files of KORG/blechtribe/Plugin that start with a plugin header: their plugin names go to LIST_TITLES and their
; places among the names menu_dir_next passes to LIST_ORD, up to LIST_MAX files. The file names are not kept: menu_find_listed reads
; the folder again to the place. A folder with more plugin files than that sets LIST_MORE.
menu_list:
    push {r4-r6, lr}
    ldr r4, =MENU_STATE
    ldr r5, =HOOK_CARD
    mov r0, #0
    str r0, [r4, #M_IMP_N]
    str r0, [r4, #M_IMP_SEL]
    strb r0, [r4, #M_SPLASH_CACHE]
    ldr r1, =LIST_MORE
    strb r0, [r1]
    mov r0, #1
    str r0, [r4, #M_LISTED]
    ldr r0, =import_folder
    bl menu_dir_open
    cmp r0, #0
    bne menu_list_out
    mov r6, #0
menu_list_next:
    ldr r0, =str_suffix
    bl menu_dir_next
    cmp r0, #0
    beq menu_list_done
    mov r1, r0
    bl menu_list_entry
    cmp r0, #0
    beq menu_list_skip
    ldr r0, [r4, #M_IMP_N]
    cmp r0, #LIST_MAX
    bhs menu_list_full
    cmp r6, #LIST_ORD_MAX
    bhi menu_list_full
    ldr r1, =LIST_ORD
    strb r6, [r1, r0]
    add r1, r5, #LIST_TITLES
    add r0, r1, r0, lsl #4
    bl menu_title_copy
    ldr r0, [r4, #M_IMP_N]
    add r0, r0, #1
    str r0, [r4, #M_IMP_N]
menu_list_skip:
    add r6, r6, #1
    b menu_list_next
menu_list_full:
    mov r0, #1
    ldr r1, =LIST_MORE
    strb r0, [r1]
menu_list_done:
    ldr r0, =LIST_DIR
    ldr r12, =FS_CLOSEDIR
    bl card_call
menu_list_out:
    pop {r4-r6, pc}
str_suffix:
    .asciz ".blech"
str_bmp:
    .asciz ".bmp"
str_splash_bmp:
    .asciz "splash.bmp"
splash_media:
    .asciz "SD:KORG/blechtribe/Media"
splash_media_prefix:
    .asciz "SD:KORG/blechtribe/Media/"
.equ SPLASH_CACHED, LIST_MAX    ; the .bmp names splash_cache keeps, 16 bytes each in LIST_TITLES
.equ SPLASH_SHOW, 11            ; characters of a name SPLASH IMPORT shows: 11 of the widest letter (m) end at column 124 (emulator)
import_folder:
    .asciz "SD:KORG/blechtribe/Plugin"
str_wav:
    .asciz ".wav"
sample_folder:
    .asciz "SD:KORG/blechtribe/Sample"
sample_prefix:
    .asciz "SD:KORG/blechtribe/Sample/"
import_prefix:
    .asciz "SD:KORG/blechtribe/Plugin/"
.align 4
.pool

; r0 = a folder -> r0 = the FatFs result of opening it at LIST_DIR, long names into LIST_LFN. Clobbers r1 to r3 and r12.
menu_dir_open:
    push {lr}
    ldr r1, =LIST_INFO
    ldr r2, =LIST_LFN
    str r2, [r1, #0x18]
    mov r2, #63
    str r2, [r1, #0x1C]
    mov r1, r0
    ldr r0, =LIST_DIR
    ldr r12, =FS_OPENDIR
    bl card_call
    pop {pc}

; r0 = a suffix in lower case (".blech", ".bmp") -> r0 = the next entry of the folder open at LIST_DIR that may be such a file: no folder,
; not hidden or system, not starting with a dot, up to 31 characters that end in the suffix (any case) behind at least one more
; (LIST_LFN, or the short name in LIST_INFO); 0 at the end of the folder or when it cannot be read. r0 = 0 instead: the next folder,
; with the same rules but the suffix. Clobbers r1 to r3 and r12.
menu_dir_next:
    push {r4-r7, lr}
    mov r7, r0
    ldr r4, =LIST_INFO
menu_dir_next_entry:
    ldr r6, =LIST_LFN
    mov r0, #0
    strb r0, [r6]
    ldr r0, =LIST_DIR
    ldr r1, [r0, #FD_CLUST]
    ldrh r2, [r0, #FD_INDEX]
    ldr r3, =LIST_BEFORE_CLUST
    str r1, [r3]
    strh r2, [r3, #4]
    mov r1, r4
    ldr r12, =FS_READDIR
    bl card_call
    cmp r0, #0
    bne menu_dir_next_end
    ldrb r0, [r4, #9]
    cmp r0, #0
    beq menu_dir_next_end
    ldrb r0, [r4, #8]
    cmp r7, #0                  ; folders: 0x10 set, hidden and system clear
    andeq r0, r0, #0x16
    eoreq r0, r0, #0x10
    tst r0, #0x16
    bne menu_dir_next_entry
    ldrb r0, [r6]
    cmp r0, #0
    addeq r6, r4, #9
    ldrb r0, [r6]
    cmp r0, #0x2E
    beq menu_dir_next_entry
    mov r5, #0
menu_dir_next_len:
    ldrb r0, [r6, r5]
    cmp r0, #0
    addne r5, r5, #1
    bne menu_dir_next_len
    cmp r7, #0
    beq menu_dir_next_folder
    mov r3, #0
menu_dir_next_suffix_len:
    ldrb r0, [r7, r3]
    cmp r0, #0
    addne r3, r3, #1
    bne menu_dir_next_suffix_len
    cmp r5, r3
    bls menu_dir_next_entry
    cmp r5, #31
    bhi menu_dir_next_entry
    sub r2, r5, r3
    add r2, r6, r2
    mov r1, r7
menu_dir_next_suffix:
    ldrb r0, [r2], #1
    orr r0, r0, #0x20
    ldrb r12, [r1], #1
    cmp r0, r12
    bne menu_dir_next_entry
    subs r3, r3, #1
    bne menu_dir_next_suffix
    mov r0, r6
    pop {r4-r7, pc}
menu_dir_next_folder:
    cmp r5, #31
    bhi menu_dir_next_entry
    mov r0, r6
    pop {r4-r7, pc}
menu_dir_next_end:
    mov r0, #0
    pop {r4-r7, pc}
.pool

; -> r0 = the FatFs result of opening the folder of SPLASH IMPORT at LIST_DIR, r1 = its path with the slash: KORG/blechtribe/Media.
; Clobbers r2, r3 and r12.
splash_open:
    push {lr}
    ldr r0, =MENU_STATE
    ldrb r0, [r0, #M_BRW_WAV]
    cmp r0, #0
    beq splash_open_bmp
    ldr r0, =sample_folder      ; IMPORT SAMPLE: KORG/blechtribe/Sample
    bl menu_dir_open
    ldr r1, =sample_prefix
    pop {pc}
splash_open_bmp:
    ldr r0, =splash_media
    bl menu_dir_open
    ldr r1, =splash_media_prefix
    pop {pc}

; -> r0 = the next .bmp file of the folder open at LIST_DIR (menu_dir_next), 0 at its end. splash.bmp is left out: it is the card's copy
; of the start image in use (splash_editor.py, media_write). Clobbers r1 to r3 and r12.
splash_dir_next:
    push {lr}
splash_dir_next_entry:
    ldr r0, =str_bmp
    bl menu_dir_next
    cmp r0, #0
    popeq {pc}
    ldr r1, =str_splash_bmp
    mov r2, #0
splash_dir_next_char:
    ldrb r3, [r0, r2]
    ldrb r12, [r1, r2]
    cmp r12, #0
    beq splash_dir_next_end
    orr r3, r3, #0x20
    cmp r3, r12
    popne {pc}
    add r2, r2, #1
    b splash_dir_next_char
splash_dir_next_end:
    cmp r3, #0
    popne {pc}
    b splash_dir_next_entry

; r0 = a place among the .bmp files of SPLASH IMPORT's folder (splash_open), in the order of the folder -> r0 = how many there are,
; r1 = the place taken (the last file where r0 is past it, 0 without files), r2 = the name in LIST_PATH, the path of that file,
; r3 = 0. For IMPORT SAMPLE (M_BRW_WAV) it is wav_walk's list: folders and .wav files. Clobbers r12.
splash_pick:
    ldr r12, =MENU_STATE
    ldrb r12, [r12, #M_BRW_WAV]
    cmp r12, #0
    bne wav_walk
    push {r4, r5, r6, lr}
    mov r4, r0
    mov r5, #0
    bl splash_open
    mov r6, r0
    ldr r0, =LIST_PATH
    bl menu_copy
    mov r1, r6
    mov r6, r0                  ; where the name goes
    cmp r1, #0
    bne splash_pick_out
splash_pick_next:
    bl splash_dir_next
    cmp r0, #0
    beq splash_pick_close
    cmp r5, r4
    movls r1, r0
    movls r0, r6
    blls menu_copy
    add r5, r5, #1
    b splash_pick_next
splash_pick_close:
    ldr r0, =LIST_DIR
    ldr r12, =FS_CLOSEDIR
    bl card_call
splash_pick_out:
    mov r0, r5
    subs r1, r5, #1
    movmi r1, #0
    cmp r4, r1
    movlo r1, r4
    mov r2, r6
    mov r3, #0
    pop {r4, r5, r6, pc}
.pool

; -> r0 = how many .bmp files the folder of SPLASH IMPORT holds (splash_open). Reads the folder once while SPLASH IMPORT shows (M_SPLASH_CACHE), so a step of
; the dial does not wait for the card: five passes over the folder per step left the display a second behind a fast dial
; (docs/messungen/2026-11-09-menue-liste-rad.md). The first SPLASH_CACHED names go to LIST_TITLES, which only
; the list of the plugins uses besides, and menu_list fills it again whenever that list opens: an entry is the first 15 characters
; of the name and, in its last byte, the name's length. Clobbers r1 to r3 and r12.
splash_cache:
    push {r4, r5, lr}
    ldr r4, =MENU_STATE
    ldrb r0, [r4, #M_SPLASH_CACHE]
    cmp r0, #0
    ldrne r0, [r4, #M_BRW_N]
    popne {r4, r5, pc}
    ldrb r0, [r4, #M_BRW_WAV]
    cmp r0, #0
    beq splash_cache_bmp
    bl wav_walk                 ; r0 = 0: the first entry's path, the one ENTER would take on an empty list
    mov r5, r0
    b splash_cache_done
splash_cache_bmp:
    mov r5, #0
    bl splash_open
    cmp r0, #0
    bne splash_cache_done
splash_cache_next:
    bl splash_dir_next
    cmp r0, #0
    beq splash_cache_close
    cmp r5, #SPLASH_CACHED
    bhs splash_cache_count
    ldr r1, =HOOK_CARD+LIST_TITLES
    add r1, r1, r5, lsl #4
    mov r2, #0
splash_cache_copy:
    ldrb r3, [r0, r2]
    cmp r3, #0
    beq splash_cache_len
    cmp r2, #15
    strblo r3, [r1, r2]
    add r2, r2, #1
    b splash_cache_copy
splash_cache_len:
    strb r2, [r1, #15]
splash_cache_count:
    add r5, r5, #1
    b splash_cache_next
splash_cache_close:
    ldr r0, =LIST_DIR
    ldr r12, =FS_CLOSEDIR
    bl card_call
splash_cache_done:
    str r5, [r4, #M_BRW_N]
    mov r0, #1
    strb r0, [r4, #M_SPLASH_CACHE]
    mov r0, r5
    pop {r4, r5, pc}

; r0 = destination, r1 = a place below SPLASH_CACHED, r2 = 0 for the value line (the whole name up to SPLASH_SHOW characters, a
; longer one without ".bmp" and cut to SPLASH_SHOW), 1 for a row of the browser (the name without ".bmp", longer than 14 cut to 12
; and "..", as menu_brw_cut). Clobbers r0 to r3 and r12.
splash_cached_text:
    ldr r3, =HOOK_CARD+LIST_TITLES
    add r1, r3, r1, lsl #4
    ldrb r3, [r1, #15]
    tst r3, #TITLE_FOLDER+TITLE_UPPER
    and r3, r3, #0x3F
    bne splash_cached_folder
    cmp r2, #0
    bne splash_cached_row
    cmp r3, #SPLASH_SHOW
    bls splash_cached_copy
    sub r3, r3, #4
    cmp r3, #SPLASH_SHOW
    movhi r3, #SPLASH_SHOW
    b splash_cached_copy
splash_cached_row:
    sub r3, r3, #4
    cmp r3, #14
    movhi r3, #12
    movls r2, #0
    b splash_cached_copy
splash_cached_folder:           ; a folder's name stays whole: up to SPLASH_SHOW, as a row up to 14, a longer one 12 and ".."
    cmp r2, #0
    beq splash_cached_folder_value
    cmp r3, #14
    movhi r3, #12
    movls r2, #0
    b splash_cached_copy
splash_cached_folder_value:
    cmp r3, #SPLASH_SHOW
    movhi r3, #SPLASH_SHOW
splash_cached_copy:
    subs r3, r3, #1
    ldrbpl r12, [r1], #1
    strbpl r12, [r0], #1
    bpl splash_cached_copy
    cmp r2, #0
    movne r12, #0x2E
    strbne r12, [r0], #1
    strbne r12, [r0], #1
    mov r12, #0
    strb r12, [r0]
    bx lr
.pool

; -> r0 = the folder IMPORT SAMPLE's browser shows ("SD:" the card's root, "SD:KORG/blechtribe" and so on; set to the root the first
; time), the path of the entry taken at r0 + WAV_FILE; 0 without user-samples' run time code. Clobbers r1.
menu_wav_dir:
    push {lr}
    bl menu_us_api
    cmp r0, #0
    popeq {pc}
    ldr r0, [r0, #20]
    ldrb r1, [r0]
    cmp r1, #0x53               ; 'S': set before; RAM from the VSB is FF
    popeq {pc}
    mov r1, #0x53
    strb r1, [r0]
    mov r1, #0x44
    strb r1, [r0, #1]
    mov r1, #0x3A
    strb r1, [r0, #2]
    mov r1, #0
    strb r1, [r0, #3]
    pop {pc}

; IMPORT SAMPLE's list, as the firmware's browser shows a folder: Upper Folder first when it is not the root, then the folders, then
; the .wav files, each in the order of the folder. r0 = a place in it -> r0 = how many entries, r1 = the place taken (the last where
; r0 is past it), r2 = its name, r3 = what it is: 0 a file, 1 a folder, 2 Upper Folder; for a file or folder its path at
; menu_wav_dir + WAV_FILE. The first SPLASH_CACHED names go to LIST_TITLES as splash_cache keeps them, with TITLE_FOLDER or
; TITLE_UPPER. A folder that cannot be opened (the card changed) turns into the root. Clobbers r12.
wav_walk:
    push {r4-r9, lr}
    mov r4, r0
    mov r5, #0
    mov r7, #0
    mov r9, #0
    bl menu_wav_dir
    movs r8, r0
    beq wav_walk_out
wav_walk_open:
    mov r0, r8
    bl menu_dir_open
    cmp r0, #0
    beq wav_walk_opened
    ldrb r0, [r8, #3]
    cmp r0, #0
    beq wav_walk_out
    mov r0, #0
    strb r0, [r8, #3]
    b wav_walk_open
wav_walk_opened:
    ldrb r0, [r8, #3]
    cmp r0, #0
    beq wav_walk_folders
    ldr r1, =str_upper_folder
    mov r2, #2
    bl wav_walk_one
wav_walk_folders:
    mov r6, #0
wav_walk_next:
    cmp r6, #0
    moveq r0, #0
    ldrne r0, =str_wav
    bl menu_dir_next
    cmp r0, #0
    beq wav_walk_pass
    mov r1, r0
    rsb r2, r6, #1
    bl wav_walk_one
    b wav_walk_next
wav_walk_pass:                  ; the folders, then the folder once more for the files
    ldr r0, =LIST_DIR
    ldr r12, =FS_CLOSEDIR
    bl card_call
    cmp r6, #0
    bne wav_walk_out
    mov r6, #1
    mov r0, r8
    bl menu_dir_open
    cmp r0, #0
    beq wav_walk_next
wav_walk_out:
    mov r0, r5
    subs r1, r5, #1
    movmi r1, #0
    cmp r4, r1
    movlo r1, r4
    mov r2, r9
    mov r3, r7
    pop {r4-r9, pc}

; wav_walk's entry r5 (r1 its name, r2 what it is): into LIST_TITLES while there is room, and when it is not past the place asked for
; (r4) the one taken: r7 what it is, r9 its name, its path at r8 + WAV_FILE. r5 one more. Clobbers r0 to r3 and r12.
wav_walk_one:
    push {lr}
    cmp r5, #SPLASH_CACHED
    bhs wav_walk_one_taken
    ldr r0, =HOOK_CARD+LIST_TITLES
    add r0, r0, r5, lsl #4
    mov r3, #0
wav_walk_one_copy:
    ldrb r12, [r1, r3]
    cmp r12, #0
    beq wav_walk_one_len
    cmp r3, #15
    strblo r12, [r0, r3]
    add r3, r3, #1
    b wav_walk_one_copy
wav_walk_one_len:
    cmp r2, #1
    orreq r3, r3, #TITLE_FOLDER
    cmp r2, #2
    orreq r3, r3, #TITLE_UPPER
    strb r3, [r0, #15]
wav_walk_one_taken:
    cmp r5, r4
    bhi wav_walk_one_out
    mov r7, r2
    mov r9, r1
    cmp r2, #2
    beq wav_walk_one_out
    add r0, r8, #WAV_FILE       ; the folder, a slash unless it is the root, the name
    mov r3, r8
wav_walk_one_dir:
    ldrb r12, [r3], #1
    strb r12, [r0], #1
    cmp r12, #0
    bne wav_walk_one_dir
    sub r0, r0, #1
    ldrb r12, [r0, #-1]
    cmp r12, #0x3A
    movne r12, #0x2F
    strbne r12, [r0], #1
    mov r9, r0
wav_walk_one_name:
    ldrb r12, [r1], #1
    strb r12, [r0], #1
    cmp r12, #0
    bne wav_walk_one_name
wav_walk_one_out:
    add r5, r5, #1
    pop {pc}
.pool

; r0 = what ENTER is on in IMPORT SAMPLE's list (wav_walk's r3): a folder (1, its path at WAV_FILE) is opened, unless it is longer
; than WAV_DIR_MAX; Upper Folder (2) goes one folder up. The list starts again on its first entry. Clobbers r0 to r3.
wav_enter:
    push {r4, lr}
    mov r4, r0
    bl menu_wav_dir
    cmp r0, #0
    popeq {r4, pc}
    cmp r4, #2
    beq wav_enter_up
    add r1, r0, #WAV_FILE
    mov r2, #0
wav_enter_len:
    ldrb r3, [r1, r2]
    cmp r3, #0
    addne r2, r2, #1
    bne wav_enter_len
    cmp r2, #WAV_DIR_MAX        ; least-code: a deeper folder does not open, without a word; paths of 95 characters are rare
    pophi {r4, pc}
wav_enter_copy:
    ldrb r3, [r1], #1
    strb r3, [r0], #1
    cmp r3, #0
    bne wav_enter_copy
    b wav_enter_fresh
wav_enter_up:                   ; the last slash ends the path; without one the root, "SD:"
    mov r1, #0
    mov r2, r0
wav_enter_slash:
    ldrb r3, [r2], #1
    cmp r3, #0x2F
    subeq r1, r2, #1
    cmp r3, #0
    bne wav_enter_slash
    cmp r1, #0
    addeq r1, r0, #3
    strb r3, [r1]
wav_enter_fresh:
    ldr r1, =MENU_STATE
    mov r0, #0
    strb r0, [r1, #M_SPLASH_CACHE]
    str r0, [r1, #M_SPLASH_SEL]
    str r0, [r1, #M_BRW_TOP]
    str r0, [r1, #M_STATUS]
    pop {r4, pc}
.pool

; r0 = a file's index in the list -> r0 = its name, read again from the folder at its place (LIST_ORD), with LIST_PATH its path; 0 when
; the folder has changed since the list was read and that place holds no file with the same plugin name. Uses LIST_DESC for the header.
; Clobbers r1 to r3 and r12.
menu_find_listed:
    push {r4-r6, lr}
    mov r4, r0
    ldr r1, =LIST_ORD
    ldrb r5, [r1, r4]
    ldr r0, =import_folder
    bl menu_dir_open
    cmp r0, #0
    movne r0, #0
    popne {r4-r6, pc}
menu_find_listed_next:
    ldr r0, =str_suffix
    bl menu_dir_next
    movs r6, r0
    beq menu_find_listed_close
    subs r5, r5, #1
    bpl menu_find_listed_next
menu_find_listed_close:
    ldr r0, =LIST_DIR
    ldr r12, =FS_CLOSEDIR
    bl card_call
    cmp r6, #0
    beq menu_find_listed_out
    mov r1, r6
    bl menu_list_title
    cmp r0, #0
    moveq r6, #0
    beq menu_find_listed_out
    ldr r0, =HOOK_CARD
    add r1, r0, #LIST_DESC
    add r1, r1, #HDR_NAME
    add r0, r0, #LIST_TITLES
    add r0, r0, r4, lsl #4
    mov r2, #15
menu_find_listed_same:
    ldrb r3, [r0], #1
    ldrb r12, [r1], #1
    cmp r3, r12
    movne r6, #0
    bne menu_find_listed_out
    subs r2, r2, #1
    bne menu_find_listed_same
menu_find_listed_out:
    mov r0, r6
    pop {r4-r6, pc}
.pool

; Reads the selected .blech file, loads its block, and starts it unless it waits for the user's yes. The file goes through the
; buffer of the store image, which is read back from the card afterwards (and gives the new plugin its saved values).
; Sets M_STATUS: 0 loaded, 0x31 nothing to import, 0x32 scripts are off, 0x33 not a script file, 0x34 rejected,
; 0x35 name already loaded, 0x36 memory full, 0x37 loaded but no app place left (korg.app sets it), 0x20 + code of the failing FatFs call.
menu_import:
    push {r4-r11, lr}
    ldr r4, =MENU_STATE
    ldr r5, =HOOK_CARD
    add r6, r5, #CARD_FIL
    ldr r7, =HOOK_RUNTIME
    mov r11, #0
    ldr r0, [r4, #M_IMP_N]
    cmp r0, #0
    moveq r0, #0x31
    beq menu_import_status
    ldr r0, [r4, #M_EFF_RUN]
    cmp r0, #0
    moveq r0, #0x32
    beq menu_import_status
    ldr r0, [r4, #M_IMP_SEL]
    bl menu_find_listed
    movs r1, r0
    moveq r0, #0x57
    beq menu_import_status
    bl menu_open_listed
    cmp r0, #0
    bne menu_import_fail
    mov r11, #1                 ; from here the store image is gone: read it back before returning
    ldr r9, =HOOK_INPUT
    mov r0, r6
    mov r1, r9
    ldr r2, =ARCHIVE_MAX_BLOCK
    add r3, r5, #CARD_BR
    ldr r12, =FS_READ
    bl card_call
    mov r10, r0
    mov r0, r6
    ldr r12, =FS_CLOSE
    bl card_call
    cmp r10, #0
    movne r0, r10
    bne menu_import_fail
    ldr r10, [r5, #CARD_BR]
    cmp r10, #HDR_SIZE
    movlo r0, #0x33
    blo menu_import_status
    ldr r0, [r9, #HDR_TOTAL_SIZE]
    cmp r0, r10
    movhi r0, #0x33
    bhi menu_import_status
    mov r10, r0
    ldr r0, [r7, #RT_HEAD]
    cmn r0, #1
    bne menu_import_unique
    mov r0, r7
    ldr r1, =HOOK_POOL
    ldr r2, =SCRIPT_POOL_BYTES
    ldr r12, =VM_SCRIPT_RUNTIME_INIT
    blx r12
    ldr r0, [r7, #RT_HEAD]
menu_import_unique:
    cmp r0, #0
    beq menu_import_load
    ldr r1, [r0, #SCRIPT_ENTRY_BLOB]
    ldrb r2, [r1, #HDR_FLAGS+1]
    tst r2, #BLOCK_DELETED_HI
    bne menu_import_next        ; a deleted plugin's block stays in the pool until the next start; its file can be loaded again
    ldr r2, [r1, #HDR_NAME]
    ldr r3, [r9, #HDR_NAME]
    cmp r2, r3
    bne menu_import_next
    ldr r2, [r1, #HDR_NAME+4]
    ldr r3, [r9, #HDR_NAME+4]
    cmp r2, r3
    bne menu_import_next
    ldr r2, [r1, #HDR_NAME+8]
    ldr r3, [r9, #HDR_NAME+8]
    cmp r2, r3
    bne menu_import_next
    ldr r2, [r1, #HDR_NAME+12]
    ldr r3, [r9, #HDR_NAME+12]
    cmp r2, r3
    moveq r0, #0x35
    beq menu_import_status
menu_import_next:
    ldr r0, [r0, #SCRIPT_ENTRY_NEXT]
    b menu_import_unique
menu_import_load:
    mov r0, r7
    mov r1, r9
    mov r2, r10
    ldr r12, =VM_SCRIPT_LOAD_BLOCK
    blx r12
    cmp r0, #0
    beq menu_import_loaded
    cmp r0, #ERR_POOL_BUDGET
    beq menu_import_full
    cmp r0, #ERR_VARS_BUDGET
    beq menu_import_full
    mov r0, #0x34
    b menu_import_status
menu_import_full:
    mov r0, #0x36
    b menu_import_status
menu_import_loaded:
    mov r0, #0
    str r0, [r4, #M_STATUS]         ; korg.app sets 0x37 here when all places are taken
    ldr r9, [r7, #RT_TAIL]
    mov r0, r7
    mov r1, r9
    bl script_store_load
    mov r11, #0
    mov r0, r9
    bl menu_needs_confirm
    cmp r0, #0
    bne menu_import_armed
    mov r0, r7
    mov r1, r9
    mov r2, #EV_START
    ldr r3, =HOOK_INPUT
    ldr r12, =VM_SCRIPT_RUN_EVENT
    blx r12
menu_import_armed:
    mov r0, #1
    str r0, [r7, #RT_ARMED]
    bl menu_recount
    ldr r0, [r4, #M_STATUS]
    cmp r0, #0x37
    movne r0, #0
    b menu_import_status
menu_import_fail:
    add r0, r0, #0x20
menu_import_status:
    mov r8, r0
    cmp r11, #0
    movne r0, r7
    movne r1, r11               ; 1: no plugin is handed values
    blne script_store_load
    str r8, [r4, #M_STATUS]
    pop {r4-r11, pc}
.pool

; r1 = the name of a file in KORG/blechtribe/Plugin -> r0 = the FatFs result of opening it for reading, at CARD_FIL.
; Clobbers r0 to r3 and r12.
menu_open_listed:
    push {r4, lr}
    mov r4, r1
    ldr r0, =LIST_PATH
    ldr r1, =import_prefix
    bl menu_copy
    mov r1, r4
    bl menu_copy
    ldr r0, =HOOK_CARD
    ldr r1, =LIST_PATH
    add r0, r0, #CARD_FIL
    mov r2, #1
    ldr r12, =FS_OPEN
    bl card_call
    pop {r4, pc}

; r0 = destination, r1 = bytes -> r0 = 0 when exactly that many came from the file at CARD_FIL. Clobbers r0 to r3 and r12.
menu_read_listed:
    push {r4, lr}
    mov r4, r1
    mov r2, r1
    mov r1, r0
    ldr r0, =HOOK_CARD
    add r3, r0, #CARD_BR
    add r0, r0, #CARD_FIL
    ldr r12, =FS_READ
    bl card_call
    cmp r0, #0
    popne {r4, pc}
    ldr r0, =HOOK_CARD
    ldr r0, [r0, #CARD_BR]
    subs r0, r0, r4
    pop {r4, pc}

menu_close_listed:
    ldr r0, =HOOK_CARD
    add r0, r0, #CARD_FIL
    ldr r12, =FS_CLOSE
    b card_call

; r1 = the name menu_dir_next just returned from LIST_DIR -> as menu_list_title, but the file is opened at the folder entry f_readdir
; has just read, not by its path: f_open by path walks KORG, blechtribe and the Plugin folder up to the file once more, which made the
; list grow with the square of the files. f_readdir leaves that entry in the volume's window, unless it was the last one of a cluster:
; dir_next then reads the FAT to go on, and the entry's sector is read again through the file object, from the cluster the folder was
; in before that f_readdir (LIST_BEFORE). The FIL is then filled as f_open fills it for reading. When the entry cannot be found so,
; or differs in size, date or time from the file info, the file is opened by its path as before. Clobbers r1 to r3 and r12.
menu_list_entry:
    push {r1, r4, r5, lr}
    ldr r0, =LIST_DIR
    ldr r4, [r0]                ; the volume
    ldr r2, [r0, #FD_SECT]
    ldrh r3, [r0, #FD_INDEX]
    cmp r2, #0
    beq menu_list_entry_path
    sub r3, r3, #1              ; the entry's index
    ldrh r12, [r4, #FV_SSIZE]
    sub r1, r12, #1
    and r1, r1, r3, lsl #5      ; its offset in its sector
    sub r12, r12, #32
    cmp r1, r12
    subeq r2, r2, #1            ; the last one of its sector: dir_next has moved on to the next sector
    ldr r12, [r4, #FV_WINSECT]
    cmp r12, r2
    addeq r5, r4, #FV_WIN
    beq menu_list_entry_found
    ldrh r12, [r4, #FV_SSIZE]   ; not in the window: only the last entry of a cluster, in the cluster of LIST_BEFORE
    sub r12, r12, #32
    cmp r1, r12
    bne menu_list_entry_path
    ldr r0, =LIST_BEFORE_CLUST
    ldrh r2, [r0, #LIST_BEFORE_INDEX-LIST_BEFORE_CLUST]
    eor r2, r2, r3
    ldrh r5, [r4, #FV_SSIZE]
    ldrb r12, [r4, #FV_CSIZE]
    mul lr, r5, r12             ; the bytes of a cluster
    cmp lr, r2, lsl #5
    bls menu_list_entry_path
    ldr r0, [r0]
    cmp r0, #2
    blo menu_list_entry_path
    ldr r12, =HOOK_CARD
    add r12, r12, #CARD_FIL
    str r0, [r12, #FF_SCLUST]
    str r0, [r12, #FF_CLUST]
    sub lr, lr, r5
    str lr, [r12, #FF_FPTR]     ; the start of the cluster's last sector
    mvn r0, #0
    str r0, [r12, #FF_FSIZE]
    bl menu_list_fil
    mov r0, r12
    ldr r1, =HOOK_CARD
    add r3, r1, #CARD_BR
    add r1, r1, #LIST_DESC
    mov r2, #1                  ; one byte: the whole sector comes into the FIL's buffer
    ldr r12, =FS_READ
    bl card_call
    cmp r0, #0
    bne menu_list_entry_path
    ldr r12, =HOOK_CARD
    add r12, r12, #CARD_FIL
    ldr r2, [r12, #FF_DSECT]
    add r5, r12, #FF_BUF
    ldrh r1, [r4, #FV_SSIZE]
    sub r1, r1, #32
menu_list_entry_found:
    add r5, r5, r1              ; the entry, r2 its sector
    ldr r12, =LIST_INFO
    ldr r0, [r5, #28]
    ldr r1, [r12]
    cmp r0, r1
    bne menu_list_entry_path
    ldrh r0, [r5, #22]
    ldrh r1, [r12, #6]
    cmp r0, r1
    ldrheq r0, [r5, #24]
    ldrheq r1, [r12, #4]
    cmpeq r0, r1
    bne menu_list_entry_path
    ldr r12, =HOOK_CARD
    add r12, r12, #CARD_FIL
    ldr r0, [r5, #28]
    str r0, [r12, #FF_FSIZE]
    mov r0, #0
    str r0, [r12, #FF_FPTR]
    str r2, [r12, #FF_DIR_SECT]
    str r5, [r12, #FF_DIR_PTR]
    ldrh r0, [r5, #26]          ; the start cluster, its high half only on FAT32 (type 3)
    ldrb r1, [r4]
    cmp r1, #3
    ldrheq r1, [r5, #20]
    orreq r0, r0, r1, lsl #16
    str r0, [r12, #FF_SCLUST]
    bl menu_list_fil
    add sp, sp, #4
    ldr r5, =HOOK_CARD
    b menu_list_title_read
menu_list_entry_path:
    pop {r1, r4, r5, lr}
    b menu_list_title

; r4 = the volume, r12 = the FIL -> the rest of the FIL as f_open sets it for reading: volume, its id, flag read, no error, no sector
; in the buffer yet. Clobbers r0.
menu_list_fil:
    str r4, [r12]
    ldrh r0, [r4, #FV_ID]
    strh r0, [r12, #4]
    mov r0, #1
    strh r0, [r12, #FF_FLAG]
    mov r0, #0
    str r0, [r12, #FF_DSECT]
    bx lr

; r1 = the name of a file in KORG/blechtribe/Plugin -> r0 = 1 when it starts with a plugin header, which is then at LIST_DESC.
; Clobbers r1 to r3 and r12.
menu_list_title:
    push {r4, r5, lr}
    ldr r5, =HOOK_CARD
    bl menu_open_listed
    cmp r0, #0
    bne menu_list_title_no
menu_list_title_read:
    add r0, r5, #LIST_DESC
    mov r1, #HDR_SIZE
    bl menu_read_listed
    mov r4, r0
    bl menu_close_listed
    cmp r4, #0
    bne menu_list_title_no
    ldr r0, [r5, #LIST_DESC]
    ldr r1, =SCRIPT_MAGIC
    cmp r0, r1
    bne menu_list_title_no
    mov r0, #1
    pop {r4, r5, pc}
menu_list_title_no:
    mov r0, #0
    pop {r4, r5, pc}

; r0 = destination: the plugin name of the header at LIST_DESC, 15 characters and a zero. Clobbers r0 to r3.
menu_title_copy:
    ldr r1, =HOOK_CARD
    add r1, r1, #LIST_DESC
    add r1, r1, #HDR_NAME
    mov r2, #15
menu_title_copy_loop:
    ldrb r3, [r1], #1
    strb r3, [r0], #1
    subs r2, r2, #1
    bne menu_title_copy_loop
    strb r2, [r0]
    bx lr
.pool

; r0 = a file's index in the list -> r0 = the loaded plugin (not Blechy, not a deleted one) with the name of that file, 0 when none.
; Clobbers r1 to r3 and r12.
menu_file_entry:
    push {r4, lr}
    ldr r4, =HOOK_CARD
    add r4, r4, #LIST_TITLES
    add r4, r4, r0, lsl #4
    ldr r0, =HOOK_RUNTIME
    ldr r0, [r0, #RT_HEAD]
    cmn r0, #1
    moveq r0, #0
menu_file_entry_loop:
    cmp r0, #0
    popeq {r4, pc}
    ldr r1, [r0, #SCRIPT_ENTRY_BLOB]
    ldr r2, =HOOK_POOL
    cmp r1, r2
    blo menu_file_entry_next
    ldrb r3, [r1, #HDR_FLAGS+1]
    tst r3, #BLOCK_DELETED_HI
    bne menu_file_entry_next
    add r1, r1, #HDR_NAME
    mov r2, #0
menu_file_entry_cmp:
    ldr r3, [r1, r2]
    ldr r12, [r4, r2]
    cmp r3, r12
    bne menu_file_entry_next
    add r2, r2, #4
    cmp r2, #16
    blo menu_file_entry_cmp
    pop {r4, pc}
menu_file_entry_next:
    ldr r0, [r0, #SCRIPT_ENTRY_NEXT]
    b menu_file_entry_loop

; r0 = a script entry, 0 for a plugin that is not loaded -> r1 = its state: ON, OFF (also not loaded), FAULT or ENTER=ALLOW.
; Clobbers r0 to r3 and r12.
menu_state_text:
    push {r4, lr}
    movs r4, r0
    ldreq r1, =str_off
    popeq {r4, pc}
    ldr r2, [r4, #SCRIPT_ENTRY_STATE]
    ldr r1, =str_on
    cmp r2, #SCRIPT_STATE_ARMED
    popeq {r4, pc}
    ldr r1, =str_fault
    cmp r2, #SCRIPT_STATE_DISABLED
    popeq {r4, pc}
    mov r0, r4
    bl menu_needs_confirm
    cmp r0, #0
    ldrne r1, =str_allow
    ldreq r1, =str_off
    pop {r4, pc}
.pool

; The list of PLUGIN EDIT is the loaded plugins in their order (menu_entry), then the plugins of the listed files that are not loaded,
; in the order of the files. M_PSEL counts through both.
; r0 = a plugin's index in it -> r0 = the index of its file in the list of files, -1 when it has none (a plugin only in e2sPlugin.all).
; Clobbers r1 to r3 and r12.
menu_psel_file:
    push {r4-r6, lr}
    mov r6, r0
    bl menu_entry
    mov r5, r0
    ldr r0, =MENU_STATE
    ldr r0, [r0, #M_NSCRIPTS]
    sub r6, r6, r0              ; the place among the plugins that are not loaded, when it is one
    mov r4, #0
menu_psel_file_loop:
    ldr r0, =MENU_STATE
    ldr r0, [r0, #M_IMP_N]
    cmp r4, r0
    bhs menu_psel_file_none
    mov r0, r4
    bl menu_file_entry
    cmp r5, #0
    beq menu_psel_file_free
    cmp r0, r5
    beq menu_psel_file_found
    b menu_psel_file_next
menu_psel_file_free:
    cmp r0, #0
    bne menu_psel_file_next
    cmp r6, #0
    beq menu_psel_file_found
    sub r6, r6, #1
menu_psel_file_next:
    add r4, r4, #1
    b menu_psel_file_loop
menu_psel_file_found:
    mov r0, r4
    pop {r4-r6, pc}
menu_psel_file_none:
    mvn r0, #0
    pop {r4-r6, pc}
.pool

; -> r0 = how many plugins the list of PLUGIN EDIT has. Clobbers r1 to r3 and r12.
menu_psel_total:
    push {r4, r5, lr}
    ldr r0, =MENU_STATE
    ldr r5, [r0, #M_NSCRIPTS]
    mov r4, #0
menu_psel_total_loop:
    ldr r0, =MENU_STATE
    ldr r0, [r0, #M_IMP_N]
    cmp r4, r0
    bhs menu_psel_total_done
    mov r0, r4
    bl menu_file_entry
    cmp r0, #0
    addeq r5, r5, #1
    add r4, r4, #1
    b menu_psel_total_loop
menu_psel_total_done:
    mov r0, r5
    pop {r4, r5, pc}
.pool

; r0 = a plugin's index in the list of PLUGIN EDIT -> r1 = its name, a zero terminated text: from its block, or from its file when it is
; not loaded. Clobbers r0 to r3 and r12.
menu_psel_name:
    push {r4, lr}
    mov r4, r0
    bl menu_entry
    cmp r0, #0
    ldrne r1, [r0, #SCRIPT_ENTRY_BLOB]
    addne r1, r1, #HDR_NAME
    popne {r4, pc}
    mov r0, r4
    bl menu_psel_file
    cmp r0, #0
    ldrlt r1, =str_noplugin
    poplt {r4, pc}
    ldr r1, =HOOK_CARD
    add r1, r1, #LIST_TITLES
    add r1, r1, r0, lsl #4
    pop {r4, pc}
.pool

; Loads and starts the plugin SELECT PLUGIN chose when it is not loaded (the dial up on STATE, or ENTER there), from its file. A
; plugin that loaded takes the next place among the loaded ones, which M_PSEL then points at. M_STATUS says what went wrong.
; Clobbers r0 to r3 and r12.
menu_load_psel:
    push {r4, r5, lr}
    ldr r4, =MENU_STATE
    mov r0, #0
    str r0, [r4, #M_STATUS]
    ldr r5, [r4, #M_NSCRIPTS]
    ldrb r0, [r4, #M_PSEL]
    bl menu_psel_file
    str r0, [r4, #M_IMP_SEL]
    cmp r0, #0
    movlt r0, #0x31
    strlt r0, [r4, #M_STATUS]
    poplt {r4, r5, pc}
    bl menu_import
    ldr r0, [r4, #M_NSCRIPTS]
    cmp r0, r5
    strbhi r5, [r4, #M_PSEL]
    pop {r4, r5, pc}
.pool

; The page DESCRIPTION of the plugin SELECT PLUGIN chose: its file (a plugin that is only in e2sPlugin.all has none, its description
; is empty) is read by menu_desc_open. Clobbers r0 to r3 and r12.
menu_desc_load:
    push {r4, lr}
    ldr r4, =MENU_STATE
    ldrb r0, [r4, #M_PSEL]
    bl menu_psel_file
    str r0, [r4, #M_IMP_SEL]
    cmp r0, #0
    bge menu_desc_load_file
    mov r0, #0
    ldr r1, =HOOK_CARD
    add r1, r1, #LIST_DESC
    strb r0, [r1]
    strb r0, [r4, #M_DESC_N]
    str r0, [r4, #M_DESC_TOP]
    str r0, [r4, #M_STATUS]
    mov r0, #2
    str r0, [r4, #M_LISTED]
    pop {r4, pc}
menu_desc_load_file:
    bl menu_desc_open
    pop {r4, pc}
.pool

; Reads the description behind the block of the file M_IMP_SEL (DESC_TRAILER) into LIST_DESC and marks it open (M_LISTED 2).
; M_STATUS 0x20 + the FatFs code when the file does not open. Clobbers r0 to r3 and r12.
menu_desc_open:
    push {r4-r7, lr}
    ldr r4, =MENU_STATE
    ldr r5, =HOOK_CARD
    add r6, r5, #LIST_DESC
    ldr r0, [r4, #M_IMP_SEL]
    bl menu_find_listed
    movs r1, r0
    mov r0, #0
    strb r0, [r6]
    moveq r7, #0x57
    beq menu_desc_count
    bl menu_open_listed
    cmp r0, #0
    addne r0, r0, #0x20
    bne menu_desc_status
    mov r0, r6
    mov r1, #HDR_SIZE
    bl menu_read_listed
    cmp r0, #0
    bne menu_desc_none
    ldr r7, [r6, #HDR_TOTAL_SIZE]
    sub r7, r7, #HDR_SIZE
menu_desc_skip:
    cmp r7, #0
    ble menu_desc_trailer
    mov r1, r7
    cmp r1, #0x400
    movhi r1, #0x400
    sub r7, r7, r1
    mov r0, r6
    bl menu_read_listed
    cmp r0, #0
    beq menu_desc_skip
    b menu_desc_none
menu_desc_trailer:
    mov r0, r6
    mov r1, #8
    bl menu_read_listed
    cmp r0, #0
    bne menu_desc_none
    ldr r0, [r6]
    ldr r1, =DESC_MAGIC
    cmp r0, r1
    bne menu_desc_none
    ldr r7, [r6, #4]
    ldr r1, =DESC_MAX_BYTES
    cmp r7, r1
    movhi r7, r1
    mov r0, r6
    mov r1, r7
    bl menu_read_listed
    cmp r0, #0
    strbeq r0, [r6, r7]
    beq menu_desc_close
menu_desc_none:
    mov r0, #0
    strb r0, [r6]
menu_desc_close:
    bl menu_close_listed
    mov r7, #0
    mov r0, #0
menu_desc_count:
    ldrb r1, [r6], #1
    cmp r1, #10
    addeq r0, r0, #1
    cmp r1, #0
    bne menu_desc_count
    cmp r0, #255
    movhi r0, #255
    strb r0, [r4, #M_DESC_N]
    mov r0, #0
    str r0, [r4, #M_DESC_TOP]
    mov r0, #2
    str r0, [r4, #M_LISTED]
    mov r0, r7                  ; 0, or 0x57 when the file is no longer where the list found it (no description)
menu_desc_status:
    str r0, [r4, #M_STATUS]
    pop {r4-r7, pc}
.pool

; r5 = MENU_STATE. On the page DESCRIPTION with the description read: the plugin's name, its description from M_DESC_TOP and the value
; line (its state or what was done) go into the runtime's picture, which script_display_blit puts on the display, and the three text lines of
; the firmware stay empty. When that picture was up and is no more, the firmware draws its whole screen again. Clobbers r0 to
; r3 and r12.
menu_desc_frame:
    push {r4-r8, lr}
    mov r8, r5
    ldr r0, [r8, #M_LISTED]
    cmp r0, #2
    bne menu_desc_frame_off
    ldr r0, [r8, #M_PAGE]
    bl menu_kind
    cmp r0, #39
    bne menu_desc_frame_off
    bl display_clear
    ldrb r0, [r8, #M_PSEL]
    bl menu_psel_name
    mov r4, r1
    mov r5, #4                  ; 4 pixels from the sides, 2 from top and bottom, as the firmware's menus (device 19.10.)
    mov r6, #2
    bl display_draw_text
    mov r0, #0
    mov r1, #11
    mov r2, #128
    mov r3, #1
    mov r12, #1
    bl display_fill
    mov r0, #0
    mov r1, #53
    mov r2, #128
    mov r3, #1
    mov r12, #1
    bl display_fill
    ldr r7, =HOOK_CARD
    add r7, r7, #LIST_DESC
    ldrb r0, [r8, #M_DESC_N]
    cmp r0, #0
    ldreq r4, =str_no_desc
    moveq r5, #4
    moveq r6, #13
    bleq display_draw_text
    ldr r0, [r8, #M_DESC_TOP]
menu_desc_frame_skip:
    cmp r0, #0
    beq menu_desc_frame_rows
    ldrb r1, [r7]
    cmp r1, #0
    beq menu_desc_frame_rows
    add r7, r7, #1
    cmp r1, #10
    subeq r0, r0, #1
    b menu_desc_frame_skip
menu_desc_frame_rows:
    sub sp, sp, #24
    mov r6, #13
menu_desc_frame_row:
    mov r0, #0
menu_desc_frame_char:
    ldrb r1, [r7]
    cmp r1, #0
    beq menu_desc_frame_line
    add r7, r7, #1
    cmp r1, #10
    beq menu_desc_frame_line
    cmp r0, #DESC_WIDTH
    strblo r1, [sp, r0]
    addlo r0, r0, #1
    b menu_desc_frame_char
menu_desc_frame_line:
    mov r1, #0
    strb r1, [sp, r0]
    mov r4, sp
    mov r5, #4
    bl display_draw_text
    add r6, r6, #8
    cmp r6, #13+8*DESC_ROWS
    blo menu_desc_frame_row
    add sp, sp, #24
    ldr r0, [r8, #M_DESC_TOP]   ; the scroll marks in the title row: ^ more above, v more below
    cmp r0, #0
    ldrne r4, =str_up
    movne r5, #112
    movne r6, #2
    blne display_draw_text
    ldr r0, [r8, #M_DESC_TOP]
    ldrb r1, [r8, #M_DESC_N]
    add r0, r0, #DESC_ROWS
    cmp r0, r1
    ldrlo r4, =str_down
    movlo r5, #119
    movlo r6, #2
    bllo display_draw_text
    add r4, r8, #M_VALUE
    mov r5, #4
    mov r6, #55
    bl display_draw_text
    mov r0, #0
    strb r0, [r8, #M_TITLE]
    strb r0, [r8, #M_VALUE]
    strb r0, [r8, #M_LINE3]
    mov r0, #1
    ldr r1, =HOOK_RUNTIME       ; the blit copies the picture only while the flag is set; nothing else has to have set it
    str r0, [r1, #SCRIPT_CONTROL_DISPLAY_ACTIVE]
    strb r0, [r8, #M_DESC_ON]
    pop {r4-r8, pc}
menu_desc_frame_off:
    ldrb r0, [r8, #M_DESC_ON]
    cmp r0, #0
    popeq {r4-r8, pc}
    mov r0, #0
    strb r0, [r8, #M_DESC_ON]
    ldr r1, =SCREEN_MANAGER
    ldr r1, [r1]
    mov r0, #1
    strb r0, [r1, #UI_REDRAW_AT]
    pop {r4-r8, pc}
.pool

; r0 = destination, r1 = zero-terminated source; at most 31 characters
menu_copy16:
    mov r3, #15
    b menu_copy_loop
menu_copy14:
    mov r3, #14
    b menu_copy_loop
menu_copy:
    mov r3, #31
menu_copy_loop:
    ldrb r2, [r1], #1
    cmp r2, #0
    beq menu_copy_end
    strb r2, [r0], #1
    subs r3, r3, #1
    bne menu_copy_loop
menu_copy_end:
    mov r2, #0
    strb r2, [r0]
    bx lr

menu_export_custom:
    mov r0, #1
    b menu_settings_write

; ---- slots of the class, this = r0
menu_slot_prev:
    ldr r3, =EGG_WORK           ; the egg's show and its message take no key but EXIT (script_egg.s)
    ldrb r3, [r3, #M_EGG]
    cmp r3, #1
    cmpne r3, #2
    bxeq lr
    push {r4, lr}
    mov r4, r0
    ldr r2, =MENU_STATE
    ldr r1, [r2, #M_PAGE]
    ldr r3, [r2, #M_LEVEL]
    cmp r3, #M_LEVEL_DU
    bne menu_prev_native
    bl dug_own_prev
    cmp r0, #0
    popne {r4, pc}
    ldr r2, =MENU_STATE
    ldr r1, [r2, #M_PAGE]
    ldr r3, [r2, #M_LEVEL]
menu_prev_native:
    cmp r3, #M_LEVEL_SE
    beq menu_se_prev
    cmp r1, #0
    bne menu_prev_step
    ldr r3, [r2, #M_LEVEL]
    cmp r3, #M_LEVEL_BLECHY
    beq menu_prev_blechy
    cmp r3, #M_LEVEL_SYNC
    beq menu_prev_sync
    cmp r3, #M_LEVEL_CUT
    beq cut_prev
    cmp r3, #M_LEVEL_GLOBAL
    beq menu_prev_global
    cmp r3, #M_LEVEL_DU
    beq menu_prev_du
    cmp r3, #0
    bne menu_prev_wrap
    pop {r4, lr}
    b menu_leave_left
menu_prev_wrap:
    bl menu_page_count
    mov r1, r0
    ldr r2, =MENU_STATE
menu_prev_step:
    sub r1, r1, #1
    str r1, [r2, #M_PAGE]
    str r1, [r2, #M_ENTER]
    mov r3, #0
    str r3, [r2, #M_STATUS]
    str r3, [r2, #M_LISTED]
    mov r0, r4
    bl menu_show
    pop {r4, pc}
menu_leave_left:
    mov r0, #10                 ; the page BLECH, EDIT left: back to Event
    mov r1, #0
    ldr pc, =SWITCH_SCREEN
; the page SYNC GROUP, EDIT left: back to the Pattern menu on its last page (CHAIN REPEAT), as the Part menu goes there
menu_prev_sync:
    ldr r0, =PATTERN_PAGE_OBJ
    ldr r0, [r0]
    cmp r0, #0
    movne r1, #14
    blne 0xC007D3C0
    mov r0, #3
    b menu_leave
; PLUGIN RUNTIME, EDIT left: the last page of GLOBAL PARAMETERS
menu_prev_global:
    mov r1, #GLOBAL_PAGES-1
menu_global_page:
    ldr r0, =GLOBAL_PARAM
    ldr r0, [r0]
    cmp r0, #0
    blne 0xC007B084
    mov r0, #9
    b menu_leave
; the first of our pages of DATA UTILITY, EDIT left: the firmware's last function
menu_prev_du:
    mov r1, #DU_PAGES-1
menu_du_function:
    ldr r0, =DU_LAST_AT
    str r1, [r0]
    mov r0, #15
menu_leave:                     ; r0 = the screen to switch to; this one goes
    pop {r4, lr}
    mov r1, #0
    ldr pc, =SWITCH_SCREEN
; the page of Blechy, EDIT left: back to the page BLECH (level 0 of the same screen)
menu_prev_blechy:
    mov r3, #0
    str r3, [r2, #M_LEVEL]
    str r3, [r2, #M_PAGE]
    str r3, [r2, #M_ENTER]
    bl blechy_leave
    mov r0, r4
    bl menu_show
    pop {r4, pc}
.pool

menu_slot_next:
    ldr r3, =EGG_WORK           ; the egg's show and its message take no key but EXIT (script_egg.s)
    ldrb r3, [r3, #M_EGG]
    cmp r3, #1
    cmpne r3, #2
    bxeq lr
    push {r4, lr}
    mov r4, r0
    ldr r2, =MENU_STATE
    ldr r3, [r2, #M_LEVEL]
    cmp r3, #M_LEVEL_DU
    bne menu_next_native
    bl dug_own_next
    cmp r0, #0
    popne {r4, pc}
menu_next_native:
    bl menu_page_count
    ldr r2, =MENU_STATE
    ldr r3, [r2, #M_LEVEL]
    cmp r3, #M_LEVEL_SE         ; CATEGORY and ONE SHOT are apart in SAMPLE EDIT: menu_se_next picks the next page
    beq menu_se_next
    ldr r1, [r2, #M_PAGE]
    add r1, r1, #1
    cmp r1, r0
    blo menu_next_step
    ldr r3, [r2, #M_LEVEL]
    cmp r3, #M_LEVEL_SYNC
    beq menu_next_sync
    cmp r3, #M_LEVEL_CUT
    beq cut_next
    cmp r3, #M_LEVEL_BLECHY
    beq menu_next_blechy
    cmp r3, #M_LEVEL_GLOBAL
    moveq r1, #0
    beq menu_global_page
    cmp r3, #M_LEVEL_DU
    moveq r1, #0
    beq menu_du_function
    cmp r3, #0
    beq menu_next_leave
    mov r1, #0
menu_next_step:
    str r1, [r2, #M_PAGE]
    str r1, [r2, #M_ENTER]
    mov r3, #0
    str r3, [r2, #M_STATUS]
    str r3, [r2, #M_LISTED]
    mov r0, r4
    bl menu_show
    pop {r4, pc}
menu_next_leave:               ; the page BLECH, EDIT right: the page of Blechy (level 3 of the same screen)
    mov r3, #M_LEVEL_BLECHY
    str r3, [r2, #M_LEVEL]
    mov r3, #0
    str r3, [r2, #M_PAGE]
    str r3, [r2, #M_ENTER]
    mov r0, r4
    bl menu_show
    pop {r4, pc}
; the page SYNC GROUP, EDIT right: the Part menu on its first page, as the Pattern menu goes there
menu_next_sync:
    ldr r0, =PART_PAGE_OBJ
    ldr r0, [r0]
    cmp r0, #0
    movne r1, #0
    blne 0xC007BFD0
    mov r0, #7
    b menu_leave
; the page of Blechy, the last of the ring, EDIT right: close him before the Pattern menu draws (blechy_leave), then on to the Pattern
; menu, the way the firmware's Event menu does it (its slot 0xC0064430 is hooked, so the displaced first instruction runs here and the
; rest of it from the second word)
menu_next_blechy:
    push {r0, r1, r2, r3}
    bl blechy_leave
    pop {r0, r1, r2, r3}
menu_next_pattern:
    pop {r4, lr}
    push {r3, r4, r5, lr}
    ldr pc, =0xC0064434
.pool

; r1 = steps of the main dial
menu_slot_value:
    ldr r3, =EGG_WORK           ; the egg's show and its message take no key but EXIT (script_egg.s)
    ldrb r3, [r3, #M_EGG]
    cmp r3, #1
    cmpne r3, #2
    bxeq lr
    push {r4, r5, r6, lr}
    mov r4, r0
    mov r5, r1
    ldr r6, =MENU_STATE
    ldr r0, [r6, #M_LEVEL]
    cmp r0, #M_LEVEL_DUG
    bne menu_value_not_dug
    ldr r1, [r6, #M_PAGE]
    add r1, r1, r5
menu_value_dug_wrap:
    cmp r1, #0
    addlt r1, r1, #5
    blt menu_value_dug_wrap
    cmp r1, #5
    subge r1, r1, #5
    bge menu_value_dug_wrap
    str r1, [r6, #M_PAGE]
    str r1, [r6, #M_ENTER]
    b menu_value_done
menu_value_not_dug:
    cmp r0, #M_LEVEL_PLUGIN
    beq menu_value_list
    ldr r0, [r6, #M_PAGE]
    bl menu_kind
    cmp r0, #18
    beq menu_value_pc
    cmp r0, #52
    beq menu_value_script
    cmp r0, #22
    beq menu_value_splash_page
    cmp r0, #68
    beq menu_value_is
    cmp r0, #70
    beq menu_value_ue
    cmp r0, #72
    beq menu_value_rs
    cmp r0, #20
    beq menu_value_tm
    cmp r0, #21
    beq menu_value_na
    cmp r0, #45
    beq menu_value_lp
    cmp r0, #44
    beq menu_value_sp
    cmp r0, #48
    beq menu_value_kp
    cmp r0, #49
    beq menu_value_ft
    cmp r0, #51
    beq menu_value_as
    cmp r0, #53
    beq menu_value_knob
    cmp r0, #59
    beq menu_value_lm
    cmp r0, #60
    beq menu_value_idle
    cmp r0, #63
    beq menu_value_batt
    cmp r0, #67
    beq menu_value_se
    cmp r0, #76
    beq menu_value_usb
    cmp r0, #78
    beq menu_value_ts
    cmp r0, #61
    cmpne r0, #62
    beq menu_value_glide
    cmp r0, #56
    beq menu_value_dev
    cmp r0, #57
    cmpne r0, #58
    beq menu_value_anim
    cmp r0, #64
    beq menu_value_tube
    cmp r0, #65
    beq menu_value_tube_drive
    cmp r0, #66
    beq menu_value_tube_asym
    cmp r0, #24
    beq menu_value_colour
    cmp r0, #25
    beq menu_value_colour
    mov r2, #15
    cmp r0, #26
    moveq r3, #MX_INTENS
    beq menu_value_byte
    cmp r0, #27
    moveq r3, #MX_SAVE
    beq menu_value_byte
    mov r2, #7
    cmp r0, #28
    cmpne r0, #31
    moveq r2, #METER_RAINBOW    ; STILL and LOUD have RAINBOW behind the palette
    cmp r0, #28
    moveq r2, #METER_OFF        ; STILL has OFF behind RAINBOW
    sub r3, r0, #28
    cmp r3, #3
    subls r3, r3, #-MX_METER
    bls menu_value_byte
    cmp r0, #32
    beq menu_value_over
    cmp r0, #33
    beq menu_value_mg
    cmp r0, #73
    cmpne r0, #74
    beq cut_value
    cmp r0, #34
    beq menu_value_ledsave
    cmp r0, #39
    beq menu_value_desc
    cmp r0, #40
    beq menu_value_ip
    cmp r0, #15
    bhs menu_value_done
    cmp r0, #7
    bhs menu_value_look
    mov r12, #1
    cmp r5, #0
    movle r12, #0
    cmp r0, #0
    streq r12, [r6, #M_SET_RUN]
    cmp r0, #1
    streq r12, [r6, #M_SET_MFX]
    cmp r0, #2
    bhs menu_value_script
    mov r3, #0
    str r3, [r6, #M_STATUS]
    b menu_value_done
; INTENSITY, SAVE LIGHT and the meter's colours: r3 = the byte's offset from MENU_STATE, 0 to r2, acting at once like the other look pages
menu_value_byte:
    ldrb r1, [r6, r3]
    adds r1, r1, r5
    movmi r1, #0
    cmp r1, r2
    movgt r1, r2
    strb r1, [r6, r3]
    b menu_value_look_done
; SYNC GROUP: 0 (OFF) to 999 into the pattern in RAM, at once; the pattern keeps it when it is saved
menu_value_mg:
    bl menu_mg_at
    cmp r2, #0
    beq menu_value_done
    adds r3, r3, r5
    movmi r3, #0
    ldr r1, =999
    cmp r3, r1
    movgt r3, r1
    strb r3, [r2]
    mov r3, r3, lsr #8
    strb r3, [r2, #1]
    mov r3, #0
    str r3, [r6, #M_STATUS]
    b menu_value_done
; -> r2 = the sync group's place in the pattern in RAM (0 when there is none), r3 = the group there. Clobbers r1.
menu_mg_at:
    ldr r2, =SYNC_GROUP_AT
    cmp r2, #0
    moveq r3, #0
    bxeq lr
    ldr r1, =SC_PATPTR
    ldr r1, [r1]
    cmp r1, #0
    cmnne r1, #1
    moveq r2, #0
    moveq r3, #0
    bxeq lr
    add r2, r2, r1
    add r2, r2, #4
    ldrb r3, [r2, #1]
    ldrb r1, [r2]
    orr r3, r1, r3, lsl #8
    bx lr
; OVERLAP: 0 the colour left, 1 red, 2 blue, 3 pink, in the patch pad-colors; WRITE keeps it
menu_value_over:
    mov r1, #20
    bl menu_pc_call
    adds r0, r0, r5
    movmi r0, #0
    cmp r0, #3
    movgt r0, #3
    mov r1, #16
    bl menu_pc_call
    mov r1, #48                 ; the pads show it at once, not only after the menu
    bl menu_pc_call
    b menu_value_look_done
; LED DIMMING: the dial goes through the stages 0 to 5, the patch pad-colors keeps the stage's code and sends the LEDs; WRITE keeps it
menu_value_ledsave:
    mov r1, #28
    bl menu_pc_call
    bl led_dim_index
    adds r0, r0, r5
    movmi r0, #0
    cmp r0, #LED_DIM_TOP
    movgt r0, #LED_DIM_TOP
    ldr r1, =led_dim_code       ; back to the patch's code
    ldrb r0, [r1, r0]
    mov r1, #24
    bl menu_pc_call
    mov r1, #48                 ; in power save the LEDs take the new step at once, not only after the menu (device test 15.11.)
    bl menu_pc_call
    b menu_value_look_done
; PAD COLOR and SELECT COLOR: the dial steps the colour in the patch, which skips the other page's and sends the pads; WRITE keeps it.
menu_value_colour:
    mov r2, r5
    mov r1, #8
    bl menu_pc_call
    b menu_value_look_done

; the look pages of the group CUSTOMIZATION act at once (the menu is the preview); only WRITE keeps them
menu_value_look:
    cmp r0, #7
    bne menu_value_level
    ldr r1, [r6, #M_LED_MODE]
    add r1, r1, r5
    cmp r1, #0
    movlt r1, #0
    cmp r1, #2
    movgt r1, #2
    str r1, [r6, #M_LED_MODE]
    b menu_value_look_done
menu_value_level:
    cmp r0, #14
    beq menu_value_invert
    sub r1, r0, #8              ; 0 to 5: HUE, SAT, BRIGHT of the LEDs, then of the backlight
    cmp r1, #3
    addlo r0, r6, #M_LED_R
    addhs r0, r6, #M_BL_R
    subhs r1, r1, #3
    mov r2, r5
    bl look_hsv_step
    b menu_value_look_done
menu_value_invert:
    mov r1, #1
    cmp r5, #0
    movle r1, #0
    str r1, [r6, #M_INV]
menu_value_look_done:
    mov r3, #0
    str r3, [r6, #M_STATUS]
    bl menu_look_apply
    b menu_value_done
; PATTERN CONFIRM acts at once, like the look pages: the word of the pattern switch follows, WRITE keeps it
menu_value_pc:
    mov r1, #1
    cmp r5, #0
    movle r1, #0
    str r1, [r6, #M_PC]
    ldr r2, =PS_SETTING
    str r1, [r2]
    mov r3, #0
    str r3, [r6, #M_STATUS]
    b menu_value_done
; SPLASH IMPORT: the dial walks the .bmp files once the browser is open, the text stops it at the last one
menu_value_splash_page:
    ldrb r1, [r6, #M_SPLASH_OPEN]
    cmp r1, #0
    bne menu_value_splash
    str r1, [r6, #M_STATUS]
    b menu_value_done
menu_value_splash:
    ldr r1, [r6, #M_SPLASH_SEL]
    adds r1, r1, r5
    movmi r1, #0
    str r1, [r6, #M_SPLASH_SEL]
    mov r3, #0
    str r3, [r6, #M_STATUS]
    b menu_value_done
; IMPORT SAMPLE: the browser as SPLASH IMPORT; the [User] number the file goes to, any of them
menu_value_is:
    ldrb r0, [r6, #M_IS_STEP]
    cmp r0, #0
    beq menu_value_splash_page
    ldrh r0, [r6, #M_IS_K]
    bl menu_us_dial
    strh r0, [r6, #M_IS_K]
    mov r3, #0
    str r3, [r6, #M_STATUS]
    b menu_value_done
; SAMPLE EDIT's pages. SELECT SAMPLE: the [User] numbers with a sample, what the dial changed on the one before goes into the file first.
; The points: a step of the dial moves delta * |delta| times 1/8192 of the sample (at least one frame), so a fast turn goes far;
; user-samples keeps them within the sample and in order. TUNE -63 to 63. Points and TUNE play at once and go into the file at
; EXIT or the next SELECT SAMPLE; ONE SHOT, PLAY LEVEL, REVERSE and DECLICK (the dial up ON, down OFF) store at once.
menu_value_ue:
    mov r3, #0
    str r3, [r6, #M_STATUS]
    ldr r0, [r6, #M_PAGE]
    cmp r0, #UE_DELETE          ; DELETE SAMPLE: the dial only takes the question back
    beq menu_value_done
    cmp r0, #0
    bne menu_value_ue_field
    bl menu_ue_save
    str r0, [r6, #M_STATUS]
    ldrh r0, [r6, #M_UE]
    mov r1, r5
    bl menu_us_step
    strh r0, [r6, #M_UE]
    b menu_value_done
menu_value_ue_field:
    ldr r1, =ue_fields
    ldrb r0, [r1, r0]
    push {r0}
    ldrh r0, [r6, #M_UE]
    bic r0, r0, #UE_DIRTY
    bl menu_us_info             ; r2 = its record of the run time table
    pop {r1}
    cmp r2, #0
    beq menu_value_done
    cmp r1, #3
    bhs menu_value_ue_flag
    add r3, r2, #0x1C
    ldr r0, [r3, r1, lsl #2]
    ldr r3, [r2, #0x14]         ; U_BYTES
    mov r3, r3, lsr #13
    bic r3, r3, #1
    cmp r3, #2
    movlo r3, #2
    mul r12, r5, r5
    cmp r5, #0
    rsblt r12, r12, #0
    mul r12, r3, r12
    adds r0, r0, r12
    movmi r0, #0
    b menu_value_ue_dirty
menu_value_ue_flag:
    add r3, r2, #0x2C
    cmp r1, #3
    bne menu_value_ue_switch
    ldrsb r0, [r3, #2]
    add r0, r0, r5
    cmn r0, #63
    mvnlt r0, #62
    cmp r0, #63
    movgt r0, #63
menu_value_ue_dirty:
    mov r2, r0
    ldrh r0, [r6, #M_UE]
    orr r3, r0, #UE_DIRTY
    strh r3, [r6, #M_UE]
    bic r0, r0, #UE_DIRTY
    b menu_value_ue_set
menu_value_ue_switch:
    ldr r12, =ue_flag_at
    ldrb r12, [r12, r1]
    ldrb r0, [r3, r12]
    cmp r5, #0
    movgt r2, #1
    movle r2, #0
    cmp r0, r2
    beq menu_value_done
    ldrh r0, [r6, #M_UE]
    bic r0, r0, #UE_DIRTY
menu_value_ue_set:              ; r0 = [User] number, r1 = field, r2 = value: user-samples' SET; what went wrong stands as the value
    push {r0, r1, r2}
    bl menu_us_api
    mov r12, r0
    pop {r0, r1, r2}
    cmp r12, #0
    beq menu_value_done
    add r12, r12, #4
    blx r12
    cmp r0, #0
    addne r0, r0, #0x60
    str r0, [r6, #M_STATUS]
    b menu_value_done
; -> r0 = 0, or 0x60 + what user-samples' STORE said when it failed: the points and TUNE of SAMPLE EDIT's sample go into the file
; when they changed since (UE_DIRTY). Clobbers r1 to r3 and r12.
menu_ue_save:
    push {r4, lr}
    ldr r4, =MENU_STATE
    ldrh r0, [r4, #M_UE]
    tst r0, #UE_DIRTY
    moveq r0, #0
    popeq {r4, pc}
    bic r0, r0, #UE_DIRTY
    strh r0, [r4, #M_UE]
    bl menu_us_api
    movs r12, r0
    popeq {r4, pc}
    ldrh r0, [r4, #M_UE]
    add r12, r12, #8
    blx r12
    cmp r0, #0
    addne r0, r0, #0x60
    pop {r4, pc}
; TAP MOTION acts at once as well: the word of the patch tap-motion follows, WRITE keeps it
menu_value_tm:
    ldr r1, [r6, #M_TM]
    cmp r5, #0
    addgt r1, r1, #1
    sublt r1, r1, #1
    cmp r1, #0
    movlt r1, #0
    cmp r1, #2
    movgt r1, #2
    str r1, [r6, #M_TM]
    ldr r2, =TM_SETTING
    str r1, [r2]
    mov r3, #0
    str r3, [r6, #M_STATUS]
    b menu_value_done
; NOTE ASSIST acts at once as well: the word of the patch note-assistant follows, WRITE keeps it
menu_value_na:
    mov r1, #1
    cmp r5, #0
    movle r1, #0
    str r1, [r6, #M_NA]
    ldr r2, =NA_SETTING
    str r1, [r2]
    mov r3, #0
    str r3, [r6, #M_STATUS]
    b menu_value_done
; KEY PADS acts at once, WRITE keeps it
menu_value_kp:
    mov r1, #1
    cmp r5, #0
    movle r1, #0
    str r1, [r6, #M_KP]
    mov r3, #0
    str r3, [r6, #M_STATUS]
    b menu_value_done
; FILTER TOGGLE as well
menu_value_ft:
    mov r1, #1
    cmp r5, #0
    movle r1, #0
    str r1, [r6, #M_FT]
    mov r3, #0
    str r3, [r6, #M_STATUS]
    b menu_value_done
; KNOB LEDS acts at once (the patch pad-colors sends the five knob LEDs), WRITE keeps it
menu_value_knob:
    cmp r5, #0
    movgt r0, #0
    movle r0, #1
    mov r2, #1
    mov r1, #40
    bl menu_pc_call
    mov r3, #0
    str r3, [r6, #M_STATUS]
    b menu_value_done
; LOAD METER acts at once (the frame draws or takes the digits away), WRITE keeps it: ON up, OFF down
menu_value_lm:
    ldrb r1, [r6, #MX_FLAGS2]
    cmp r5, #0
    orrgt r1, r1, #FLAGS2_LOAD_METER
    bicle r1, r1, #FLAGS2_LOAD_METER
    strb r1, [r6, #MX_FLAGS2]
    mov r3, #0
    str r3, [r6, #M_STATUS]
    b menu_value_done
; TUBE acts at once (tube_tick sends the block the next frame), WRITE keeps it: ON takes TUBE DRIVE, OFF keeps TUBE DRIVE
menu_value_tube:
    ldrb r1, [r6, #MX_FLAGS2]
    bic r1, r1, #FLAGS2_TUBE
    cmp r5, #0
    ble menu_value_tube_store
menu_value_tube_on:
    ldrb r2, [r6, #M_TUBE_DRIVE]
    cmp r2, #0
    moveq r2, #TUBE_DEFAULT
    strb r2, [r6, #M_TUBE_DRIVE]
    orr r1, r1, r2, lsl #FLAGS2_TUBE_SHIFT
menu_value_tube_store:
    strb r1, [r6, #MX_FLAGS2]
    mov r3, #0
    str r3, [r6, #M_STATUS]
    b menu_value_done
; IDLE SAVE acts at once (OFF, and BATTERY ONLY on the adapter, wake at the next frame), WRITE keeps it: OFF, ON, BATTERY ONLY
menu_value_idle:
    ldrb r1, [r6, #M_IDLE]
    cmp r5, #0
    addgt r1, r1, #1
    sublt r1, r1, #1
    cmp r1, #IDLE_OFF
    movlt r1, #IDLE_OFF
    cmp r1, #IDLE_BATT
    movgt r1, #IDLE_BATT
    strb r1, [r6, #M_IDLE]
    mov r3, #0
    str r3, [r6, #M_STATUS]
    b menu_value_done
; BATTERY % acts at once (OFF takes the digits away at the next frame), WRITE keeps it: ON up, OFF down
menu_value_batt:
    ldrb r1, [r6, #MX_FLAGS2]
    cmp r5, #0
    bicgt r1, r1, #FLAGS2_BATT_OFF
    orrle r1, r1, #FLAGS2_BATT_OFF
    strb r1, [r6, #MX_FLAGS2]
    mov r3, #0
    str r3, [r6, #M_STATUS]
    b menu_value_done
; USB AUDIO: ON up, OFF down; WRITE keeps it, ua_start reads it at the next start
menu_value_usb:
    mov r1, #0
    cmp r5, #0
    movgt r1, #1
    ldr r2, =USB_AUDIO
    str r1, [r2, #UA_SET]
    mov r3, #0
    str r3, [r6, #M_STATUS]
    b menu_value_done
; TOUCH BPM SYNC acts at once (the patch touch-sync reads the word), WRITE keeps it: OFF, 1/1, 1/2, 1/4, 1/8, 1/12, 1/16
menu_value_ts:
    ldr r2, =TS_SETTING
    ldr r1, [r2]
    cmp r1, #TS_GRIDS
    movhi r1, #0
    cmp r5, #0
    addgt r1, r1, #1
    sublt r1, r1, #1
    cmp r1, #0
    movlt r1, #0
    cmp r1, #TS_GRIDS
    movgt r1, #TS_GRIDS
    str r1, [r2]
    mov r3, #0
    str r3, [r6, #M_STATUS]
    b menu_value_done
; GLIDE CHAIN and GLIDE SWITCH act at once (the frame follows the switch), WRITE keeps them: ON up, OFF down
menu_value_glide:
    cmp r0, #61
    moveq r2, #FLAGS2_GLIDE_CHAIN
    movne r2, #FLAGS2_GLIDE_SWITCH
    ldrb r1, [r6, #MX_FLAGS2]
    cmp r5, #0
    orrgt r1, r1, r2
    bicle r1, r1, r2
    strb r1, [r6, #MX_FLAGS2]
    mov r3, #0
    str r3, [r6, #M_STATUS]
    b menu_value_done
; LOADING ANIM and ANIM LOOP write byte 14 of Media/loading.blla at once (no WRITE: the file on the card is the setting).
; LOADING ANIM steps CARD, BLECHY, OFF with the dial and stops at the ends; ANIM LOOP is ON up, OFF down. A write that fails
; shows FatFs's code as the other card pages do (0x20 + code) and keeps the value as it was.
menu_value_anim:
    mov r3, r0
    ldr r12, =MEDIA_GET
    blx r12
    cmn r0, #1
    beq menu_value_done
    mov r2, r0
    cmp r3, #58
    beq menu_value_aloop
    mov r1, #0                  ; the step now: 0 CARD, 1 BLECHY, 2 OFF
    tst r2, #4
    movne r1, #1
    tst r2, #2
    movne r1, #2
    cmp r5, #0
    addgt r1, r1, #1
    sublt r1, r1, #1
    cmp r1, #0
    movlt r1, #0
    cmp r1, #2
    movgt r1, #2
    bic r0, r2, #6
    cmp r1, #1
    orreq r0, r0, #4
    cmp r1, #2
    orreq r0, r0, #2
    b menu_value_anim_set
menu_value_aloop:
    cmp r5, #0
    biceq r0, r2, #0            ; no turn: as it is
    bicgt r0, r2, #1
    orrlt r0, r2, #1
menu_value_anim_set:
    cmp r0, r2
    beq menu_value_done
    ldr r1, =HOOK_CARD
    add r2, r1, #CARD_BR
    add r1, r1, #CARD_FIL
    ldr r12, =MEDIA_SET
    blx r12
    cmp r0, #0
    addne r0, r0, #0x20
    str r0, [r6, #M_STATUS]
    b menu_value_done
; DEV MODE acts at once and is never saved: the dial up writes DEV_MAGIC, down FF (as after the start)
menu_value_dev:
    ldr r1, =DEV_FLAG
    cmp r5, #0
    ldrgt r2, =DEV_MAGIC
    mvnle r2, #0
    str r2, [r1]
    mov r3, #0
    str r3, [r6, #M_STATUS]
    b menu_value_done
; TUBE DRIVE: 1 to 7, at once while TUBE is ON, else for the next ON
menu_value_tube_drive:
    ldrb r2, [r6, #M_TUBE_DRIVE]
    cmp r2, #0
    moveq r2, #TUBE_DEFAULT
    adds r2, r2, r5
    movle r2, #1
    cmp r2, #7
    movgt r2, #7
    strb r2, [r6, #M_TUBE_DRIVE]
    ldrb r1, [r6, #MX_FLAGS2]
    tst r1, #FLAGS2_TUBE
    bic r1, r1, #FLAGS2_TUBE
    bne menu_value_tube_on
    mov r3, #0
    str r3, [r6, #M_STATUS]
    b menu_value_done
; TUBE ASYM: 0 to 7, tube_tick sends it the next frame (with TUBE ON)
menu_value_tube_asym:
    ldrb r2, [r6, #M_TUBE_ASYM]
    eor r2, r2, #TUBE_ASYM_DEFAULT
    adds r2, r2, r5
    movmi r2, #0
    cmp r2, #7
    movgt r2, #7
    eor r2, r2, #TUBE_ASYM_DEFAULT
    strb r2, [r6, #M_TUBE_ASYM]
    mov r3, #0
    str r3, [r6, #M_STATUS]
    b menu_value_done
; AUTO SAVE acts at once
menu_value_as:
    mov r1, #1
    cmp r5, #0
    movle r1, #0
    str r1, [r6, #M_AS]
    mov r3, #0
    str r3, [r6, #M_STATUS]
    b menu_value_done
; STEREO 1 PAD acts at once as well: the word of the patch stereo-pad follows, WRITE keeps it
menu_value_sp:
    mov r1, #1
    cmp r5, #0
    movle r1, #0
    ldr r2, =SP_SETTING
    str r1, [r2]
    mov r3, #0
    str r3, [r6, #M_STATUS]
    b menu_value_done
; LAST PATTERN acts at once as well (for the next power-on): the word of the patch last-pattern follows, WRITE keeps it
menu_value_lp:
    mov r1, #1
    cmp r5, #0
    movle r1, #0
    ldr r2, =LP_SETTING
    str r1, [r2]
    mov r3, #0
    str r3, [r6, #M_STATUS]
    b menu_value_done
; ACTIVE of a plugin (kind 52, r1 its place): the dial up switches it on (loads it when it is not loaded), down switches it off and
; takes it out of e2sPlugin.all (menu_poff); a plugin from elsewhere that waits for the user's yes gets it with WRITE only
; (WRITE=ALLOW), the dial up leaves it waiting
menu_value_script:
    cmp r0, #6
    beq menu_value_item
    cmp r0, #52
    bne menu_value_done
    mov r0, r1
    bl menu_entry
    cmp r0, #0
    beq menu_value_unloaded
    mov r6, r0
    cmp r5, #0
    ble menu_value_script_off
    bl menu_needs_confirm
    cmp r0, #0
    bne menu_value_done
    mov r0, r6
    ldr r3, [r0, #SCRIPT_ENTRY_STATE]
    cmp r3, #SCRIPT_STATE_LOADED
    beq menu_value_script_on
    b menu_value_done
menu_value_script_off:
    bl menu_working             ; e2sPlugin.all is written again without it
    mov r0, r6
    bl menu_poff
    bl menu_working_end
menu_value_done:
    mov r0, r4
    bl menu_show
    pop {r4, r5, r6, pc}
menu_value_unloaded:            ; not loaded: the dial up loads and starts it (M_PSEL follows it to its new place), down does nothing
    cmp r5, #0
    ble menu_value_done
    bl menu_working             ; its file is read and started, e2sPlugin.all written with it
    bl menu_pon
    bl menu_working_end
    b menu_value_done
; the list of the plugins: the dial moves the cursor as in the firmware's file browser and stops at the ends
menu_value_list:
    bl menu_page_count
    ldr r1, [r6, #M_PAGE]
    adds r1, r1, r5
    movmi r1, #0
    cmp r1, r0
    subhs r1, r0, #1
    str r1, [r6, #M_PAGE]
    str r1, [r6, #M_ENTER]
    mov r3, #0
    str r3, [r6, #M_STATUS]
    str r3, [r6, #M_LISTED]
    b menu_value_done
menu_value_script_on:
    bl menu_script_on
    b menu_value_done
; r0 = a plugin switched off: on again. One the settings kept off at start never ran its start body (no cost recorded for it), so
; it runs now and arms it. Clobbers r0 to r3 and r12.
menu_script_on:
    ldr r1, [r0, #SCRIPT_ENTRY_MAX_COST+4*EV_START]
    cmp r1, #0
    movne r1, #SCRIPT_STATE_ARMED
    strne r1, [r0, #SCRIPT_ENTRY_STATE]
    bxne lr
    mov r1, r0
    ldr r0, =HOOK_RUNTIME
    mov r2, #EV_START
    ldr r3, =HOOK_INPUT
    ldr r12, =VM_SCRIPT_RUN_EVENT
    bx r12
menu_value_item:
    ldr r0, =MENU_ITEMS
    add r0, r0, r1, lsl #5
    add r0, r0, r1, lsl #3
    ldr r2, [r0, #4]
    ldr r3, [r0, #8]
    ldr r12, [r0, #12]
    add r12, r12, r5
    cmp r12, r2
    movlt r12, r2
    cmp r12, r3
    movgt r12, r3
    ldr r2, [r0, #12]
    cmp r12, r2
    beq menu_value_done
    str r12, [r0, #12]
    sub sp, sp, #16
    mov r2, #EV_MENU
    str r2, [sp]
    str r1, [sp, #4]
    str r12, [sp, #8]
    mov r2, #0
    str r2, [sp, #12]
    ldr r0, =HOOK_RUNTIME
    mov r1, sp
    bl script_ring_post
    add sp, sp, #16
    b menu_value_done
; DESCRIPTION: the dial scrolls it line by line
menu_value_desc:
    ldr r2, [r6, #M_LISTED]
    cmp r2, #2
    bne menu_value_done
    ldr r3, [r6, #M_DESC_TOP]
    add r3, r3, r5
    ldrb r2, [r6, #M_DESC_N]
    subs r2, r2, #DESC_ROWS
    movmi r2, #0
    cmp r3, r2
    movgt r3, r2
    cmp r3, #0
    movlt r3, #0
    str r3, [r6, #M_DESC_TOP]
    b menu_value_done
.pool

; r1 = key, r2 = 1 pressed. MENU (ENTER) goes into a group, opens an app or exports; WRITE does that and saves.
menu_slot_keys:
    cmp r2, #1
    bxne lr
    ldr r3, =EGG_WORK           ; the egg's show and its message take no key but EXIT (script_egg.s)
    ldrb r3, [r3, #M_EGG]
    cmp r3, #1
    cmpne r3, #2
    bxeq lr
    cmp r1, #0x0E
    cmpne r1, #0x09
    bxne lr
    push {r4, r5, r6, lr}
    mov r4, r0
    mov r6, r1
    ldr r0, =MENU_STATE
    ldr r0, [r0, #M_PAGE]
    bl menu_kind
    cmp r0, #71
    cmpeq r6, #0x09
    beq dug_enter
    cmp r0, #71
    beq menu_keys_done
    cmp r0, #16
    beq menu_keys_group
    cmp r0, #17
    beq menu_keys_group
    cmp r0, #15
    beq menu_keys_app
    cmp r0, #3
    beq menu_keys_export
    cmp r0, #19
    cmpne r0, #33
    cmpne r0, #73
    cmpne r0, #74
    beq menu_keys_done
    cmp r0, #22
    beq menu_keys_splash_import
    cmp r0, #68
    beq menu_keys_is
    cmp r0, #69
    beq menu_keys_ue
    cmp r0, #70
    beq menu_keys_ue_delete
    cmp r0, #72
    beq menu_keys_rs
    cmp r0, #23
    beq menu_keys_splash_draw
    cmp r0, #77
    beq menu_keys_build
    cmp r0, #35
    beq menu_keys_splash_reset
    cmp r0, #38
    beq menu_keys_pedit
    cmp r0, #37
    beq menu_keys_pdel
    cmp r0, #42
    cmpne r0, #43
    cmpne r0, #75
    beq menu_keys_export
    cmp r0, #39
    cmpne r0, #41
    cmpne r0, #55
    cmpne r0, #56               ; WRITE on DEV MODE saves nothing: it is not a setting
    beq menu_keys_done
    cmp r0, #36
    cmpeq r6, #0x09
    beq menu_keys_psub
    cmp r0, #67                 ; SAMPLE EDIT's pages of level 9 (script_sample_edit.s)
    beq menu_keys_se
    cmp r6, #0x09
    beq menu_keys_done
    cmp r0, #36
    cmpne r0, #52
    bne menu_keys_save
    mov r0, r1                  ; WRITE on a plugin (its row or STATE) that waits to be allowed allows it, on every other plugin it saves
    bl menu_entry
    cmp r0, #0
    beq menu_keys_done
    mov r5, r0
    bl menu_needs_confirm
    cmp r0, #0
    beq menu_keys_save
    ldr r0, [r5, #SCRIPT_ENTRY_STATE]
    cmp r0, #SCRIPT_STATE_LOADED
    bne menu_keys_save
    mov r0, r5
    bl menu_confirm
    b menu_keys_done
menu_keys_psub:                 ; ENTER on a plugin of MANAGE PLUGINS: its pages (level 6), ACTIVE first
    ldr r2, =MENU_STATE
    mov r0, #M_LEVEL_PSUB
    str r0, [r2, #M_LEVEL]
    mov r0, #0
    str r0, [r2, #M_PAGE]
    str r0, [r2, #M_ENTER]
    str r0, [r2, #M_STATUS]
    str r0, [r2, #M_LISTED]
    b menu_keys_done
menu_keys_group:
    cmp r0, #16                 ; the row PLUGINS: straight into the list of MANAGE PLUGINS, its one page is skipped
    cmpeq r1, #0
    beq menu_keys_plugins
    mov r0, r1
    mov r1, r4
    bl menu_go_in
    pop {r4, r5, r6, pc}
menu_keys_plugins:              ; in the group PLUGINS (level 2) as menu_go_in goes in, then as ENTER on MANAGE PLUGINS
    ldr r2, =MENU_STATE
    ldr r3, [r2, #M_PAGE]
    str r3, [r2, #M_TOP]
    mov r3, #2
    str r3, [r2, #M_LEVEL]
    mov r3, #0
    str r3, [r2, #M_GROUP]
    str r3, [r2, #M_PAGE]
    str r3, [r2, #M_ENTER]
    b menu_keys_pedit_go
menu_keys_app:
    mov r0, r1
    bl script_app_open
    cmp r0, #0
    beq menu_keys_done
    pop {r4, r5, r6, lr}
    mov r0, #1
    mov r1, #0
    ldr pc, =SWITCH_SCREEN
; MANAGE PLUGINS: ENTER reads the files of the plugin folder and opens the list of the plugins (level 5) on the one shown last,
; "No Plugin" when there is none, WRITE saves as on the other pages. ENTER or WRITE on the row PLUGINS of level 1 does the same
; (menu_keys_plugins): the page MANAGE PLUGINS only shows when there is no plugin or after REMOVE, with what it did
menu_keys_pedit:
    cmp r6, #0x09
    bne menu_keys_save
menu_keys_pedit_go:
    bl menu_working             ; every plugin file's header is read: Working... while it takes
    bl menu_list
    bl menu_working_end
    ldr r2, =MENU_STATE
    mov r0, #0
    str r0, [r2, #M_LISTED]
    str r0, [r2, #M_STATUS]
    bl menu_psel_total
    ldr r2, =MENU_STATE
    cmp r0, #0
    moveq r1, #0x38
    streq r1, [r2, #M_STATUS]
    beq menu_keys_done
    ldrb r1, [r2, #M_PSEL]
    cmp r1, r0
    movhs r1, #0
    strb r1, [r2, #M_PSEL]
    str r1, [r2, #M_PAGE]
    str r1, [r2, #M_ENTER]
    mov r0, #M_LEVEL_PLUGIN
    str r0, [r2, #M_LEVEL]
    mov r0, #0
    str r0, [r2, #M_STATUS]
    b menu_keys_done
; REMOVE: the first ENTER asks, the second removes the plugin and its file; WRITE does nothing here
menu_keys_pdel:
    cmp r6, #0x09
    bne menu_keys_done
    ldr r2, =MENU_STATE
    ldr r0, [r2, #M_STATUS]
    cmp r0, #0x50
    movne r0, #0x50
    strne r0, [r2, #M_STATUS]
    bne menu_keys_done
    bl menu_working
    bl menu_remove
    bl menu_working_end
    b menu_keys_done
menu_keys_export:               ; r0 = kind: EXPORT ALL PLUGINS (3), CUSTOMIZATIONS (42), EFFECTS (43), EXPORT PCM (75), with ENTER or WRITE
    mov r5, r0
    bl menu_working             ; the file is written on the card
    cmp r5, #42
    beq menu_keys_export_custom
    cmp r5, #43
    beq menu_keys_export_fx
    cmp r5, #75
    beq menu_keys_export_pcm
    mov r0, #0
    bl menu_export
    b menu_keys_exported
menu_keys_export_custom:
    bl menu_export_custom
    b menu_keys_exported
menu_keys_export_pcm:
    bl menu_export_pcm
    b menu_keys_exported
menu_keys_export_fx:
    bl menu_export_fx
menu_keys_exported:
    bl menu_working_end
    b menu_keys_done
menu_keys_splash_import:
    cmp r6, #0x09
    bne menu_keys_done
    ldr r1, =MENU_STATE
    ldrb r0, [r1, #M_SPLASH_OPEN]
    cmp r0, #0
    bne menu_keys_splash_pick
    mov r0, #1                  ; the first ENTER opens the browser, the file it shows is the one picked last
    strb r0, [r1, #M_SPLASH_OPEN]
    mov r0, #0
    str r0, [r1, #M_STATUS]
    b menu_keys_done
menu_keys_splash_pick:
    ldr r0, [r1, #M_SPLASH_SEL]
    bl splash_pick
    cmp r0, #0
    moveq r0, #1                ; no .bmp file there: said as the editor's no file
    beq menu_keys_splash_said
    bl menu_working
    ldr r0, =LIST_PATH
    ldr r12, =SPLASH_IMPORT
    blx r12
    mov r5, r0
    bl menu_working_end
    mov r0, r5
menu_keys_splash_said:
    ldr r1, =MENU_STATE
    cmp r0, #0                  ; stored: back on "SPLASH IMPORT" with what ENTER did; else the browser stays for another file
    strbeq r0, [r1, #M_SPLASH_OPEN]
    add r0, r0, #0x40           ; 0x40 stored, 0x41 no file, 0x42 not such a BMP, 0x43 the flash write failed
    str r0, [r1, #M_STATUS]
    b menu_keys_done
; IMPORT SAMPLE: ENTER on a file asks for the number (the first free one first), ENTER on the number imports the file there (it waits
; for the card and the DSP); what it did stands over the file's name. 0x5F no .wav file, 0x60 + user-samples' result (E_OK to E_K).
menu_keys_is:
    cmp r6, #0x09
    bne menu_keys_done
    ldr r5, =MENU_STATE
    ldrb r0, [r5, #M_SPLASH_OPEN]
    cmp r0, #0
    bne menu_keys_is_open
    mov r0, #1                  ; the first ENTER opens the browser of the .wav files
    strb r0, [r5, #M_SPLASH_OPEN]
    mov r0, #0
    str r0, [r5, #M_STATUS]
    b menu_keys_done
menu_keys_is_open:
    bl rs_ip_drop               ; a WAV the pads play goes before the number is chosen (script_resample.s)
    mov r0, #1
    bl menu_brw_mode
    ldr r0, [r5, #M_SPLASH_SEL]
    bl splash_pick              ; r0 = how many entries, r3 = what the one chosen is, its path at menu_wav_dir + WAV_FILE
    ldrb r1, [r5, #M_IS_STEP]
    cmp r1, #0
    bne menu_keys_is_go
    cmp r0, #0
    moveq r0, #0x5F
    streq r0, [r5, #M_STATUS]
    beq menu_keys_done
    cmp r3, #0                  ; a folder or Upper Folder: the list of that folder
    beq menu_keys_is_file
    mov r0, r3
    bl wav_enter
    b menu_keys_done
menu_keys_is_file:
    bl menu_us_first
    strh r0, [r5, #M_IS_K]
    mov r0, #1
    strb r0, [r5, #M_IS_STEP]
    mov r0, #0
    str r0, [r5, #M_STATUS]
    b menu_keys_done
menu_keys_is_go:
    cmp r0, #0
    moveq r3, #1
    cmp r3, #0
    movne r0, #2                ; E_SRC: the file went (or a folder is in its place now)
    bne menu_keys_is_said
    bl menu_us_api
    movs r12, r0
    moveq r0, #1                ; E_OFF
    beq menu_keys_is_said
    mov r6, r12
    bl menu_working             ; the file is read into the sample memory and written into the [User] group
    ldr r0, [r6, #20]
    add r0, r0, #WAV_FILE
    ldrh r1, [r5, #M_IS_K]
    blx r6
    mov r6, r0
    bl menu_working_end
    mov r0, r6
menu_keys_is_said:
    add r0, r0, #0x60
    str r0, [r5, #M_STATUS]
    mov r0, #0
    strb r0, [r5, #M_IS_STEP]
    b menu_keys_done
; SAMPLE EDIT: ENTER opens its pages on SELECT SAMPLE with the sample edited last (the first one the first time); 0x5E when there is
; no [User] sample
menu_keys_ue:
    cmp r6, #0x09
    bne menu_keys_done
    ldr r5, =MENU_STATE
    mov r0, #0
    bl menu_us_info             ; r1 = how many [User] samples
    cmp r1, #0
    moveq r0, #0x5E
    streq r0, [r5, #M_STATUS]
    beq menu_keys_done
    ldrh r0, [r5, #M_UE]
    bic r0, r0, #UE_DIRTY
    mov r1, #0
    bl menu_us_step
    strh r0, [r5, #M_UE]
    mov r0, #M_LEVEL_UE
    str r0, [r5, #M_LEVEL]
    mov r0, #0
    str r0, [r5, #M_PAGE]
    str r0, [r5, #M_ENTER]
    str r0, [r5, #M_STATUS]
    str r0, [r5, #M_LISTED]
    b menu_keys_done
menu_keys_splash_reset:
    cmp r6, #0x09
    bne menu_keys_done
    bl menu_working
    ldr r12, =SPLASH_RESET
    blx r12
    mov r5, r0
    bl menu_working_end
    cmp r5, #0
    moveq r0, #0x44             ; 0x44 the firmware's image is back
    movne r0, #0x43             ; else the flash write failed (or the editor is off), said as the write error
    ldr r1, =MENU_STATE
    str r0, [r1, #M_STATUS]
    b menu_keys_done
menu_keys_build:
    bl bld_enter
    b menu_keys_done
menu_keys_splash_draw:
    cmp r6, #0x09
    bne menu_keys_done
    pop {r4, r5, r6, lr}        ; the switch destroys this screen: jump, do not come back
    ldr pc, =SPLASH_DRAW
menu_keys_save:
    bl menu_working             ; the settings go to the card and the flash
    bl menu_settings_save
    bl menu_working_end
menu_keys_done:
    mov r0, r4
    bl menu_show
    pop {r4, r5, r6, pc}
.pool

; Slot 2 of the class, the firmware's handler for the keys no other slot takes (this, key, pressed): EXIT calls
; SWITCH_SCREEN(1, 0) there. Below level 0 EXIT goes one level up (out of the pages of a plugin first); on PLUGIN RUNTIME and our
; pages of DATA UTILITY it goes where the firmware's EXIT goes from GLOBAL PARAMETERS (screen 8) and from DATA UTILITY's list (14);
; every other key, and EXIT on level 0, is the firmware's own.
menu_slot_exit:
    cmp r1, #13
    cmpeq r2, #1
    bne menu_exit_stock
    ldr r3, =EGG_WORK           ; EXIT ends the egg's show or its message (script_egg.s)
    ldrb r3, [r3, #M_EGG]
    cmp r3, #1
    cmpne r3, #2
    beq egg_exit
    push {r1, r2, r4, lr}
    ldr r2, =MENU_STATE
    ldrb r3, [r2, #M_SPLASH_OPEN]   ; the browser of SPLASH IMPORT or IMPORT SAMPLE: EXIT closes it, the page stays on "press [ Enter ]"
    ldrb r12, [r2, #M_IS_STEP]      ; (IMPORT SAMPLE on the number: EXIT goes back to the files, below)
    cmp r3, #0
    moveq r12, #1
    cmp r12, #0
    beq menu_exit_splash
    ldr r3, [r2, #M_LEVEL]
    cmp r3, #0
    cmpne r3, #M_LEVEL_BLECHY
    cmpne r3, #M_LEVEL_SYNC
    cmpne r3, #M_LEVEL_CUT
    beq menu_exit_stock_pop
    mov r4, r0
    cmp r3, #M_LEVEL_DUG
    moveq r0, #14
    beq menu_exit_screen
    cmp r3, #M_LEVEL_GLOBAL
    moveq r0, #8
    beq menu_exit_screen
    cmp r3, #M_LEVEL_UE
    beq menu_exit_ue
    cmp r3, #M_LEVEL_RS
    beq menu_exit_rs
    cmp r3, #M_LEVEL_DU
    bne menu_exit_se
    ldrb r12, [r2, #M_IS_STEP]  ; IMPORT SAMPLE on the number: back to the files
    cmp r12, #0
    bne menu_exit_import_step
    bl dug_own_entry
    bl dug_return
    cmp r0, #0
    bne menu_exit_show
    mov r0, #14
    b menu_exit_screen
menu_exit_import_step:
    mov r12, #0
    strb r12, [r2, #M_IS_STEP]
    str r12, [r2, #M_STATUS]
    b menu_exit_show
menu_exit_splash:
    mov r4, r0
    mov r12, #0
    strb r12, [r2, #M_SPLASH_OPEN]
    str r12, [r2, #M_STATUS]
    b menu_exit_show
menu_exit_se:
    cmp r3, #M_LEVEL_SE
    bne menu_exit_se_not
    ldr r12, [r2, #M_STATUS]    ; TURN MONO asking "Are You Sure ?": EXIT only takes the question back, as on DELETE SAMPLE
    cmp r12, #SE_ASK
    moveq r12, #0
    streq r12, [r2, #M_STATUS]
    beq menu_exit_show
    bl se_leave                 ; what the firmware's EXIT on its SAMPLE EDIT pages runs: undo what was not written
    mov r0, #SE_ENTRY
    b menu_exit_screen
menu_exit_se_not:
    cmp r3, #M_LEVEL_PSUB
    beq menu_exit_psub
    cmp r3, #M_LEVEL_PLUGIN
    beq menu_exit_plugin
    cmp r3, #2
    bne menu_exit_up
    ldr r12, [r2, #M_GROUP]
    cmp r12, #5
    bhs menu_exit_sub
menu_exit_up:
    mov r12, #0
    str r12, [r2, #M_STATUS]
    str r12, [r2, #M_LISTED]
    cmp r3, #1                  ; out of the list: it opens on this row the next time
    ldreq r12, [r2, #M_PAGE]
    streq r12, [r2, #M_TOP]
    moveq r12, #0
    sub r3, r3, #1
    str r3, [r2, #M_LEVEL]
    cmp r3, #1
    ldreq r12, [r2, #M_TOP]
    str r12, [r2, #M_PAGE]
    str r12, [r2, #M_ENTER]
menu_exit_show:
    mov r0, r4
    bl menu_show
    pop {r1, r2, r4, pc}
menu_exit_ue:                    ; out of SAMPLE EDIT's pages: what the dial changed goes into the file, back to its page of DATA UTILITY
    ldr r12, [r2, #M_STATUS]    ; DELETE SAMPLE asking "Are You Sure ?": EXIT only takes the question back
    cmp r12, #SE_ASK
    moveq r12, #0
    streq r12, [r2, #M_STATUS]
    beq menu_exit_show
    bl menu_ue_save
    ldr r2, =MENU_STATE
    str r0, [r2, #M_STATUS]
    mov r3, #0
    str r3, [r2, #M_LISTED]
    mov r3, #M_LEVEL_DU
    str r3, [r2, #M_LEVEL]
    bl menu_du_count
    sub r0, r0, #2              ; SAMPLE EDIT is the last but one of our pages there, EXPORT PCM (always built on the blue) the last
    ldr r2, =MENU_STATE
    str r0, [r2, #M_PAGE]
    str r0, [r2, #M_ENTER]
    b menu_exit_show
menu_exit_plugin:                ; out of the list of the plugins: back to the row PLUGINS of level 1, as out of the group
    mov r3, #2
    b menu_exit_up
menu_exit_psub:                  ; out of the pages of one plugin: back to its page in the list
    mov r12, #M_LEVEL_PLUGIN
    str r12, [r2, #M_LEVEL]
    ldrb r12, [r2, #M_PSEL]
    str r12, [r2, #M_PAGE]
    str r12, [r2, #M_ENTER]
    mov r12, #0
    str r12, [r2, #M_STATUS]
    str r12, [r2, #M_LISTED]
    b menu_exit_show
menu_exit_screen:                ; r0 = the firmware's screen EXIT goes to from there
    pop {r1, r2, r4, lr}
    mov r1, #0
    ldr pc, =SWITCH_SCREEN
menu_exit_sub:                   ; out of DISPLAY, LED, PAD COLOR, POWER SAVE or SPLASH: back to its row in CUSTOMIZATION
    sub r12, r12, #5
    str r12, [r2, #M_PAGE]
    str r12, [r2, #M_ENTER]
    mov r12, #3
    str r12, [r2, #M_GROUP]
    b menu_exit_show
menu_exit_stock_pop:
    pop {r1, r2, r4, lr}
menu_exit_stock:
    ldr pc, =0xC0060F04
.pool

; MENU is the firmware's slot of its own and does not come through the key slot on a press: it is ENTER here. On VERSION it
; is counted for the egg first (egg_menu_press), the page itself does nothing with it.
menu_slot_enter:
    push {r0, lr}
    bl egg_menu_press
    cmp r0, #0
    pop {r0, lr}
    bxne lr
    mov r1, #0x09
    mov r2, #1
    b menu_slot_keys
menu_slot_none:
    bx lr

str_scripts:
    .asciz "PLUGINS"
str_mfx:
    .asciz "MFX 2"
str_blech:
    .asciz "BLECH"
str_apps:
    .asciz " apps"
str_app_one:
    .asciz " app"
str_tab_plugins:
    .asciz "Plugins"
str_tab_games:
    .asciz "Games"
str_tab_tools:
    .asciz "Tools"
str_tab_custom:
    .asciz "Custom"
str_tab_features:
    .asciz "Feature"
str_tab_pattern:
    .asciz "Pattern"
str_tab_part:
    .asciz "Part"
str_pedit:
    .asciz "MANAGE PLUGINS"
str_pdel:
    .asciz "REMOVE"
str_pstate:
    .asciz "ACTIVE"
str_noplugin:
    .asciz "No Plugin"
str_pdel_sure:
    .asciz "Enter = remove"
str_pdeleted:
    .asciz "removed"
str_file_stays:
    .asciz "file stays on card"
str_file_moved:
    .asciz "folder changed"
str_list_full:
    .asciz "LIST FULL"
str_list_max:
    .asciz "64 files shown"
str_meter_still:
    .asciz "METER STILL"
str_meter_low:
    .asciz "METER LOW"
str_meter_mid:
    .asciz "METER MID"
str_meter_loud:
    .asciz "METER LOUD"
str_over:
    .asciz "OVERLAP"
str_auto:
    .asciz "AUTO"
str_c_white:
    .asciz "WHITE"
str_c_red:
    .asciz "RED"
str_c_green:
    .asciz "GREEN"
str_c_blue:
    .asciz "BLUE"
str_c_yellow:
    .asciz "YELLOW"
str_c_cyan:
    .asciz "CYAN"
str_c_rainbow:
    .asciz "RAINBOW"
str_c_pink:
    .asciz "PINK"
str_intens:
    .asciz "INTENSITY"
str_save:
    .asciz "DISPLAY LIGHT"
str_led_dim:
    .asciz "LED DIMMING"
str_psave:
    .asciz "POWER SAVE"
str_tab_psave:
    .asciz "Power"
str_splash:
    .asciz "SPLASH"
str_tab_splash:
    .asciz "Splash"
str_stock_word:
    .asciz "STOCK"
str_tab_display:
    .asciz "Display"
str_tab_led:
    .asciz "LED"
str_tab_pads:
    .asciz "Pads"
str_display:
    .asciz "DISPLAY"
str_pads:
    .asciz "PAD COLOR"
str_press:
    .asciz "press  [ Enter ]"
str_runtime:
    .asciz "PLUGIN RUNTIME"
str_enter:
    .asciz "ENTER"
str_open_enter:
    .asciz "ENTER=OPEN"
str_no_files:
    .asciz "no files"
str_no_desc:
    .asciz "no description"
str_up:
    .asciz "^"
str_down:
    .asciz "v"
str_runtime_off:
    .asciz "plugins off"
str_not_script:
    .asciz "not a plugin"
str_rejected:
    .asciz "rejected"
str_duplicate:
    .asciz "already loaded"
str_pool_full:
    .asciz "memory full"
str_apps_full:
    .asciz "max 16 apps"
str_allow:
    .asciz "WRITE=ALLOW"
str_fault:
    .asciz "FAULT"
str_line:
    .asciz " L"
str_on_restart:
    .asciz "ON, RESTART"
str_off_restart:
    .asciz "OFF, RESTART"
str_saved:
    .asciz "saved"
str_flash_saved:
    .asciz "saved in flash"
str_ask_title:                  ; the question of a card put in after the start (menu_ask_frame)
    .asciz "CARD SETTINGS"
str_save_flash_q:
    .asciz "SAVE TO FLASH?"
str_ask_menu:
    .asciz "MENU: SAVE"
str_ask_exit:
    .asciz "EXIT: ONLY FOR NOW"
str_nocard:
    .asciz "no card"
str_protected:
    .asciz "card protected"
str_nofolder:
    .asciz "folder missing"
str_export:
    .asciz "EXPORT ALL PLUGINS"
str_export_custom:              ; EXPORT ALL CUSTOMIZATIONS does not fit the title row (about 18 characters)
    .asciz "EXPORT ALL CUSTOM"
str_export_fx:
    .asciz "EXPORT ALL EFFECTS"
str_export_pcm:                 ; the blue's sounds (script_pcm_export.s)
    .asciz "EXPORT PCM"
str_pcm_none:
    .asciz "no blue sounds"
str_fx_exported:                ; EXPORT ALL CUSTOMIZATIONS and EFFECTS
    .asciz "exported"
str_fx_nofile:
    .asciz "no e2sFx.all"
str_fx_bad:
    .asciz "bad e2sFx.all"
str_fx_loaded:                  ; VERSION, behind the firmware: what the start did with e2sFx.all; the longest ends at column 124
    .asciz "FX"
str_fx_skipped:
    .asciz "FX off"
str_fx_build:
    .asciz "FX fw?"
str_fx_tag_bad:
    .asciz "FX bad"
str_tab_global:
    .asciz "Global"
str_tab_du:
    .asciz "Data Util"
str_exported:
    .asciz " exported"
str_nothing:
    .asciz "no plugins"
str_writeerr:
    .asciz "write error"
str_ledmode:
    .asciz "BOTTOM LEDS"
str_meter:
    .asciz "METER"
str_color:
    .asciz "COLOR"
str_custom:
    .asciz "CUSTOMIZATION"
str_features:
    .asciz "FEATURES"
str_led_red:
    .asciz "LED HUE"
str_led_green:
    .asciz "LED SAT"
str_led_blue:
    .asciz "LED BRIGHT"
str_bl_red:
    .asciz "BACKLIGHT HUE"
str_bl_green:
    .asciz "BACKLIGHT SAT"
str_bl_blue:
    .asciz "BACKLIGHT BRIGHT"
str_invert:
    .asciz "DISPLAY INVERT"
str_splash_import:
    .asciz "SPLASH IMPORT"
str_splash_draw:
    .asciz "SPLASH DRAW"
str_splash_reset:
    .asciz "SPLASH RESET"
str_splash_reset_done:
    .asciz "original back"
str_splash_saved:
    .asciz "loaded"
str_splash_nofile:
    .asciz "no .bmp file"
str_splash_format:
    .asciz "not 128x64 1 bit"
str_import_sample:
    .asciz "IMPORT SAMPLE"
str_is_new:
    .asciz "(new)"
str_is_nofile:
    .asciz "no .wav file"
str_is_done:
    .asciz "imported"
str_is_off:
    .asciz "not ready"
str_is_src:
    .asciz "file not found"
str_is_fmt:
    .asciz "not supported"
str_is_room:
    .asciz "memory full"
str_is_card:
    .asciz "card error"
str_is_k:
    .asciz "bad number"
str_rs_short:
    .asciz "too short"
.align 4
str_sample_edit:
    .asciz "SAMPLE EDIT"
str_ue_select:
    .asciz "SELECT SAMPLE"
str_ue_start:
    .asciz "START POINT"
str_ue_loop:
    .asciz "LOOP START"
str_ue_end:
    .asciz "END POINT"
str_ue_tune:
    .asciz "SAMPLE TUNE"
str_ue_level:
    .asciz "PLAY LEVEL"
str_ue_reverse:
    .asciz "REVERSE"
str_ue_oneshot:
    .asciz "ONE SHOT"
str_ue_declick:
    .asciz "DECLICK"
str_ue_delete:
    .asciz "DELETE SAMPLE"
str_ue_deleted:
    .asciz "deleted"
str_ue_0db:
    .asciz "+0dB"
str_ue_12db:
    .asciz "+12dB"
str_ue_none:
    .asciz "no user sample"
str_tab_sample:
    .asciz "Sample"
.align 4
ue_titles:                      ; SAMPLE EDIT's pages (level 10), in the red's order
    .word str_ue_select, str_ue_start, str_ue_end, str_ue_loop, str_ue_tune, str_ue_level, str_ue_oneshot, str_ue_reverse, str_ue_declick
    .word str_ue_delete
ue_fields:                      ; the page's field of user-samples' SET (F_START 0 .. F_DECLICK 7), none for SELECT SAMPLE and DELETE SAMPLE
    .byte 0xFF, 0, 2, 1, 3, 4, 6, 5, 7, 0xFF
ue_flag_at:                     ; by field: the byte behind U_FLAGS a switch is in (F_LEVEL 1, F_REVERSE 0, F_ONESHOT 3, F_DECLICK 4: U_DECLICK)
    .byte 0, 0, 0, 2, 1, 0, 3, 4
.align 4
is_texts:                       ; IMPORT SAMPLE, by user-samples' result E_OK, E_OFF, E_SRC, E_FMT, E_ROOM, E_FILE, E_CARD, E_FULL, E_K
    .word str_is_done, str_is_off, str_is_src, str_is_fmt, str_is_room, str_us_bad, str_is_card, str_is_room, str_is_k
str_pc:
    .asciz "PATTERN CONFIRM"
str_tm:
    .asciz "TAP MOTION"
str_na:
    .asciz "NOTE ASSIST"
str_kp:
    .asciz "KEY PADS"
str_ft:
    .asciz "FILTER TOGGLE"
str_tube:
    .asciz "TUBE"
str_tube_drive:
    .asciz "TUBE DRIVE"
str_tube_asym:
    .asciz "TUBE ASYM"
str_as:
    .asciz "AUTO SAVE"
str_knob:
    .asciz "KNOB LEDS"
str_lm:
    .asciz "LOAD METER"
str_glide_chain:
    .asciz "GLIDE CHAIN"
str_glide_switch:
    .asciz "GLIDE SWITCH"
str_usb_audio:
    .asciz "USB AUDIO"
str_touch_sync:
    .asciz "TOUCH BPM SYNC"
str_ts_1:
    .asciz "1/1"
str_ts_2:
    .asciz "1/2"
str_ts_4:
    .asciz "1/4"
str_ts_8:
    .asciz "1/8"
str_ts_12:
    .asciz "1/12"
str_ts_16:
    .asciz "1/16"
str_idle:
    .asciz "IDLE SAVE"
str_batt:
    .asciz "BATTERY %"
str_category:
    .asciz "CATEGORY"
str_se_none:
    .asciz "---"
str_sp:
    .asciz "STEREO 1 PAD"
str_dev:
    .asciz "DEV MODE"
str_us_bad:
    .asciz "bad sample file"
str_lp:
    .asciz "LAST PATTERN"
str_mg:
    .asciz "SYNC GROUP"
str_base_hacktribe:
    .asciz "HACKTRIBE"
str_base_red:
    .asciz "KORG RED"
str_base_blue:
    .asciz "KORG BLUE"
.align 4
base_names:                     ; the value of VERSION, by BUILD_BASE (tools/patch/script_hooks.py): Hacktribe, Korg's red, Korg's blue
    .word str_base_hacktribe, str_base_red, str_base_blue
tab_names:
    .word str_blech, str_tab_plugins, str_tab_games, str_tab_tools, str_tab_custom, str_tab_features, str_tab_display, str_tab_led, str_tab_pads, str_tab_psave, str_tab_splash
group_names:
    .word str_scripts, str_group_games, str_group_tools, str_custom, str_features, str_display, str_tab_led, str_pads, str_psave, str_splash
du_kinds:                       ; our pages of DATA UTILITY (menu_du_mask): EXPORT ALL CUSTOMIZATIONS, PLUGINS, EFFECTS, SET INIT PATTERN, IMPORT SAMPLE, SAMPLE EDIT, EXPORT PCM
    .byte 42, 3, 43, 40, 68, 69, 75
custom_kinds:                   ; the rows of CUSTOMIZATION: DISPLAY, LED, PAD COLOR, POWER SAVE, SPLASH (groups 5 to 9)
    .byte 16, 16, 16, 16, 16
.align 4
sub_kinds:                      ; the kinds of the pages of DISPLAY, LED, PAD COLOR and POWER SAVE, 16 a group (device 18.10.)
    .byte 11, 12, 13, 26, 14, 59, 63, 0, 0, 0, 0, 0, 0, 0, 0, 0     ; DISPLAY: backlight red, green, blue, INTENSITY, display invert, LOAD METER, BATTERY %
    .byte 7, 8, 9, 10, 28, 29, 30, 31, 53, 0, 0, 0, 0, 0, 0, 0      ; LED: bottom LEDs, LED red, green, blue, the meter's four colours, KNOB LEDS
    .byte 24, 25, 32, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0         ; PAD COLOR: pad colour, select colour, overlap
    .byte 27, 34, 60, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0         ; POWER SAVE: DISPLAY LIGHT, LED DIMMING (device 19.10.: SAVE LIGHT under DISPLAY said too little), IDLE SAVE
    .byte 22, 23, 35, 57, 58, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0       ; SPLASH: IMPORT, DRAW, RESET (device 22.10.: three rows of their own in CUSTOMIZATION were too many), LOADING ANIM, ANIM LOOP
sub_counts:                     ; LED: KNOB LEDS, the last, only where the set has the pad colours (menu_count_features)
    .byte 7, 9, 3, 3, 3
led_dim_step:                   ; LED DIMMING: the stage 0 to 5 of each code 0 to 11 the patch keeps (pad_colors.py:LED_DIM_STEP)
    .byte 2, 1, 1, 0, 5, 4, 4, 3, 3, 2, 2, 1
led_dim_code:                   ; and the code each stage 0 to 5 stores (pad_colors.py:LED_DIM_CODE)
    .byte 3, 11, 0, 7, 5, 4
meter_palette:                  ; red, green, blue of the colours 1 to 7, then the firmware's colours of the four zones
    .byte 0, 0, 0,  160, 160, 160,  255, 0, 0,  0, 255, 0,  0, 0, 255,  255, 160, 0,  0, 200, 255,  255, 0, 160
    .byte 120, 120, 120,  0, 0, 255,  0, 255, 0,  255, 0, 0
.align 4
meter_titles:
    .word str_meter_still, str_meter_low, str_meter_mid, str_meter_loud
over_names:
    .word str_auto, str_c_red, str_c_blue, str_c_pink
colour_names:
    .word str_stock_word, str_c_white, str_c_red, str_c_green, str_c_blue, str_c_yellow, str_c_cyan, str_c_pink, str_c_rainbow, str_off
look_titles:
    .word str_led_red, str_led_green, str_led_blue, str_bl_red, str_bl_green, str_bl_blue
str_once:
    .asciz "ONCE"
str_batt_only:
    .asciz "BATTERY ONLY"
str_on:
    .asciz "ON"
str_off:
    .asciz "OFF"
str_anim:
    .asciz "LOADING ANIM"
str_aloop:
    .asciz "ANIM LOOP"
str_anim_card:
    .asciz "CARD"
str_anim_blechy:
    .asciz "BLECHY"
str_anim_nofile:
    .asciz "no file"
menu_tab:
    .asciz "BLECH"
    .align 4
menu_screen_end:
