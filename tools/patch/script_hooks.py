# SPDX-License-Identifier: GPL-2.0-or-later
"""Link input and UI frame hooks with the native VM into an isolated FF area."""
from dataclasses import dataclass
import sys
from pathlib import Path
import struct
import hashlib
import re
from .arm import assemble
from .ramdecl import area, share
from .script_vm import build as build_vm
from . import spectrum
from . import lang_texts
from . import synthaddr
from . import ifx_quiet_dsp
from . import build_mode
from . import rec_chain

BLECHY_BLOCK = 0xC0184000
BLECHY_BLOCK_END = 0xC0186800
BLECHY_FILE = Path(getattr(sys, '_MEIPASS', '') or Path(__file__).resolve().parents[2]) / 'data' / 'script' / 'blechy-block.hex'   # frozen: unpacked next to the code
CODE_START = 0xC01A6000         # the first code area: only the menu copies at its end (MENU_TABLE) are written; the loading
                                # animation (tools/patch/load_bar.py:ANIM_SLOT) uses it up to MENU_TABLE
CODE_AT = CODE_START
INPUT = 0xC01F8000
CARD = 0xC01F7000
CODE_END = 0xC01AE000
MORE_START = 0xC018D000          # the second code area, now a reserve; free (FF) in all three images, behind the idle insert effect
MORE_END = 0xC018FF00
BOOTMENU_AT = 0xE00              # the boot menu's state behind the folder copy's in MG_WORK (script_bootmenu.s:BM_AT)
BOOTBLUE, BOOTBLUE_END = 0xC27FF000, 0xC3000000              # script_bootblue.s:BB_CODE to the end of BB_BANK, in the sample swap's upper RAM too
BOOTMENU_HIGH, BOOTMENU_HIGH_END = 0xC3BF0000, 0xC3E20000   # script_bootmenu.s:BM_HIGH to BM_STACK, in the sample swap's upper RAM
AUDIO_SERVICE = MORE_START       # korg.audio capture service (script_audio_service.s:AU_REQUEST): the heap context, the source asked for,
AUDIO_SERVICE_END = AUDIO_SERVICE + 16   # the tick of the last call, the last status; FF at power-on is no context and off. MORE2 is full
MENU_ITEMS = AUDIO_SERVICE_END     # the pages of korg.menu.add (script_menu.s:MENU_ITEMS_MAX entries of 40 bytes), FF at power-on
MENU_ITEMS_END = MENU_ITEMS + 12 * 40
TOUCH_LOCK_Y = MENU_ITEMS_END    # korg.touchLockY (script_hw.s:TL_RAW): the Y written into touch messages, the plugin that locks and its
TOUCH_LOCK_Y_END = TOUCH_LOCK_Y + 12   # checksum; FF at power-on is no lock
DATA_FILE = TOUCH_LOCK_Y_END      # korg.file.read and korg.file.write (script_data.s:DF_BLOCK): the heap block of the data file, its size,
DATA_FILE_END = DATA_FILE + 16   # 1 while it waits for the card, the frame of the last write; FF at power-on is no block
MORE2_START = 0xC0188A00         # the third code area, now a reserve; free (FF) in all three images, in the unused end of the page
MORE2_END = 0xC0188F00           # of the tap motion patch (its code ends at 0xC018852C, its state sits at 0xC0188F00)
SETTINGS_RAM = MORE2_START       # its start since 1.3.8: the two buffers of the settings file (SETTINGS_MAX each, 0x120) and the
SETTINGS_RAM_END = SETTINGS_RAM + 2 * 0x120 + 64 * 4   # checksum list of the BLECH menu (MENU_MAX_TRUST words); behind it
LIST_WORK = SETTINGS_RAM_END     # the work area of the list of MANAGE PLUGINS since 1.3.8: folder object, file info, long name, path,
LIST_WORK_END = LIST_WORK + 0x150   # the place of each listed file and the flag of a longer folder (script_menu.s:LIST_WORK_SIZE)
KNOB_HOLD = LIST_WORK_END        # korg.knobHold (script_hw.s:KH_FREE): the free knobs (two words unused since API 19); FF at power-on
KNOB_HOLD_END = KNOB_HOLD + 12   # is all knobs free and no owner
KEY_PASS = KNOB_HOLD_END         # korg.passKeys (script_hw.s:KP_PASS): the keys that reach the firmware while an app is open and
KEY_PASS_END = KEY_PASS + 16     # the keys whose press did; FF at power-on is the defaults
TOUCH_LOCK = KEY_PASS_END        # korg.touchLockX (script_hw.s:TL_RAW): the X written into touch messages, the plugin that locks and its
TOUCH_LOCK_END = TOUCH_LOCK + 12 # checksum; FF at power-on is no lock
KEY_HOLD = TOUCH_LOCK_END        # korg.keyHold (script_hw.s:KY_FREE): the free keys, the keys whose press was kept, the free MIDI types, STOP held;
KEY_HOLD_END = KEY_HOLD + 24     # FF at power-on is all keys free
PRESS_KEY = KEY_HOLD_END         # korg.pressKey (script_hw.s:PK_UP): the keys whose release goes out in the next frame, inverted, so
PRESS_KEY_END = PRESS_KEY + 8    # FF at power-on is none
SIM_INPUT = PRESS_KEY_END        # korg.keyDown, korg.padDown, korg.touch (script_hw.s:SI_UP): what a plugin holds down on the panel, inverted,
SIM_INPUT_END = SIM_INPUT + 20   # the plugin that holds it and its checksum; FF at power-on is nothing down
EGG_WORK = SIM_INPUT_END         # the egg on the page VERSION (script_egg.s:M_EGG), zeroed when the menu is armed (menu_arm); FF before,
EGG_WORK_END = EGG_WORK + 20     # which the egg reads as off. MENU_STATE is full. Nothing left as a reserve
assert EGG_WORK_END == MORE2_END
METER_SENT = DATA_FILE_END       # the meter LEDs (script_menu.s:meter_dedupe_hook): per LED the brightness and mode last sent, bit 16 set;
METER_SENT_END = METER_SENT + 48 # FF at power-on matches nothing
LOAD_METER = METER_SENT_END      # LOAD METER (script_load_meter.s:LM_*): the stamp of the idle loop, the sum of sleep, the frame's reading,
LOAD_METER_END = LOAD_METER + 40 # the value shown and the armed word; FF at power-on is no stamp, no reading and not armed
IDLE = LOAD_METER_END            # IDLE POWER SAVE (script_idle.s:IS_*): the tick of the last touch, the stage, the percent kept,
IDLE_END = IDLE + 52             # a plugin's backlight, the keys and pads that woke or are down, the knobs' last values; FF before menu_arm
GLIDE = IDLE_END                 # BPM GLIDE (script_glide.s:GL_*): the transport, pattern and step of the last frame, the chain and the
GLIDE_END = GLIDE + 84           # confirmed pattern being glided to; FF at power-on is not started
MEDIA_LIST = GLIDE_END           # korg.file.count, name and picture (script_media.s): the list of each kind, 64 entries of 32 bytes;
MEDIA_LIST_END = MEDIA_LIST + 2 * 64 * 32   # MS_COUNT says how many are good
MEDIA_WORK = MEDIA_LIST_END      # the progress picture of a .blla built so far, or the pixels of a .bmp on their way
MEDIA_WORK_END = MEDIA_WORK + 1024
MEDIA_BUF = MEDIA_WORK_END       # the readers of a .blla: its lists and its list table
MEDIA_BUF_BYTES = 512
MEDIA_TBUF = MEDIA_BUF + MEDIA_BUF_BYTES
MEDIA_TBUF_BYTES = 128
MEDIA_STATE = MEDIA_TBUF + MEDIA_TBUF_BYTES   # the counts, the checked .blla and its header, the two readers (script_media.s:MS_*);
MEDIA_END = MEDIA_STATE + 64     # FF at power-on is nothing listed, no file checked and no picture built
CARD_CLOCK = MEDIA_END           # the card time left out of the frame budget in this frame (script_media.s:card_timed); FF at power-on
CARD_CLOCK_END = CARD_CLOCK + 4  # is the whole allowance used, the first frame sets it to 0
BATT = CARD_CLOCK_END            # BATTERY % (script_battery.s:BP_*): the smoothed reading, its tick, the percent shown and drawn,
BATT_END = BATT + 28             # whether a reading is held, the card symbol's columns and card flag last drawn; FF at power-on is no reading yet
LANG_TEXTS = BATT_END           # the text table the BLECH menu reads its texts from (tools/patch/lang_texts.py:lang_arm): English, or
LANG_TEXTS_END = LANG_TEXTS + 4  # lang-de's German table; set by menu_arm_load before any text is drawn
DECLICK = LANG_TEXTS_END         # DECLICK (script_sample_edit.s:DC_ENTRIES): the next play table row to look at, at +4 when "saved" of
DECLICK_END = DECLICK + 16 + 64 * 32 + 1040   # SAMPLE EDIT's pages started (SE_SAVED), 64 entries of the moved points, the
                                 # window as read; FF at power-on is no entry. The Sampler's builds only
RESERVE_SLOTS = 64               # the first two slots behind DECLICK: the state of DATA UTILITY's groups (open pull request, 32 bytes) and of the IMPORT SAMPLE
DUG_STATE = DECLICK_END          # pad preview (open pull request, 192 bytes), each in a slot of its own so neither takes the other's address.
DUG_STATE_END = DUG_STATE + RESERVE_SLOTS   # A feature that needs more than its slot moves the reserve behind them, it never reuses a slot
PREVIEW = DUG_STATE_END
PREVIEW_END = PREVIEW + 4 * RESERVE_SLOTS
PAINT = PREVIEW_END              # DRAW WAVE (script_paint_render.s:PO_*): its state, the touch, the DSP address of its wave, the points drawn,
PAINT_END = PAINT + 0x594        # the coefficients, the PCM and the random state; FF at power-on is "not started". The Sampler's builds only
IFX_QUIET = MORE_END - 12 - 160  # IFX sleep's state (script_ifx_quiet.s:IQ_BYTES), right before WRITE_CLOCK
WRITE_CLOCK = MORE_END - 12       # the firmware write time left out of the frame budget in this frame (script_media.s:write_timed); FF at
WRITE_CLOCK_END = MORE_END - 8    # power-on is the whole allowance used. The reserve behind PAINT_END (PREVIEW_END on the synth) ends at USB_REPLY
USB_REPLY = IFX_QUIET - 264      # a SysEx reply over USB (script_usb_reply.s:UR_SENDING): the ring it goes into, the count of waiting messages and
USB_REPLY_END = IFX_QUIET         # UR_MAX of them, 4 bytes each; FF at power-on is no reply. The end of the reserve
UR_MAX = (USB_REPLY_END - USB_REPLY - 8) // 4
CARD_LOCK = MORE_END - 8          # the card driver lock (script_card_lock.s:CARD_LOCK): the task that is in Korg's card driver, 0 or FF
CARD_LOCK_END = MORE_END          # (power-on) when free, and a word kept free
MORE3_START = 0xC0150300         # the code area of the runtime: the VM and all our code; 0xC015027C to 0xC0170000 is FF in all three images,
MORE3_END = 0xC0170000           # no patch touches it and the emulator never writes it (measured 2026-10-28)
MORE4_START = 0xC014B400         # the second code section of the runtime: the rarely run files of the runtime (code2_files in build())
MORE4_END = 0xC014EE00           # sit here; 0xC014B300 to 0xC014EE00 is FF in all three images (Hacktribe, red, blue), the update guard's code starts at the
                                 # end; Hacktribe's groove table (file 0x143C00, 96 slots of 0x140) is user data up to 0xC014B300, its empty slots are FF too
LANG = 0xC016DC00                # the top 9 KiB of MORE3 hold the texts and glyphs of the optional patch lang-de (tools/lang/),
LANG_END = MORE3_END             # so the runtime's code stops below it; lang-de uses 7760 bytes on Hacktribe (measured 2026-12-14),
                                 # tools/lang/lang_patch.mjs stops the build when it runs past LANG_END
RUNTIME = 0xC01AE000
POOL = 0xC276F000                # the plugin pool, in RAM above the image (data/patch-ram.mjs HIGH_RUNS), between the sample swap's
                                 # LIST and its upper cache (sample_swap.py:PLUGIN_POOL); the loader zeroes entries and variables
POOL_END = POOL + 0x20000
FREED = 0xC01D7000               # the pool's old place up to CARD, FF in the image and free for code (docs/patcher.md)
IQ_PAYLOAD_AT = 0xC01D8800       # the DSP program IFX sleep uploads (script_ifx_quiet.s), in the 128 KiB kept for code behind
IQ_PAYLOAD_END = 0xC01D9000      # the loading animation (load_bar.py:BAR_CODE_END)
USB_CODE = 0xC01DE200            # the third code section of the runtime (code3_files in build()): USB AUDIO, between the power-off
USB_CODE_END = 0xC01DFC00        # animation (power_off.py) and its state
USB_AUDIO = USB_CODE_END           # USB AUDIO (script_usb_audio.s:UA_*): what runs, the setting, the frames, the descriptor sent; FF at
USB_AUDIO_END = 0xC01E0000       # power-on is off. In the same 128 KiB, right before REC over a chain (rec_chain.py)
UL_RING = POOL_END                # USB AUDIO's frames on their way to the computer, between the plugin pool and the sample swap's
UL_RING_BYTES = 0x8000           # upper cache (script_usb_sound.s:UL_FRAMES, sample_swap.py:USB_RING_END)
END = 0xC01FFFF0
RAM_BASE = 0xC0000000
LITERALS = ((0xC0083710,0xC031BB2C),)
MENU_MORE = 0xC01D6DE0           # more state of the BLECH menu, right before MENU_STATE
MENU_STATE = 0xC01D6E00
MENU_TABLE = 0xC01ADF00         # the copies sit at the end of the code area: the table (Sampler 180 + 4, synth 148 + 4 bytes), then
MENU_VTABLE = 0xC01ADFB8        # the class table (72 bytes) up to RUNTIME; they were at 0xC01ADE00 and 0xC01ADF00, the code needed the room
MENU_TABLE_SOURCE = (0xC00F9CD8, 180, 'e1e06a3d074b86a6f2a1e9421671a802a6532c0e6448a4fd2d38925cf755a538')
MENU_VTABLE_SOURCE = (0xC00E3440, 72, '40898334ac0dd1700b7ae70e32534163b25bb80dd3737ad0a2062c10b4934823')
SITES = ((0xC002837C,0xE5D03018,'script_input_hook'),
         (0xC00836FC,0xE59F000C,'script_frame_hook'),
         (0xC0038D68,0xE28D0004,'script_card_hook'),
         (0xC004C1B4,0xE92D4070,'script_save_hook'),
         (0xC004C28C,0xE92D40F8,'script_write_hook'),
         (0xC006E8D8,0xE351000A,'menu_toplevel'),
         (0xC006F094,0xE92D4038,'menu_write'),
         (0xC008A83C,0xE3A03000,'menu_counter_new'),
         (0xC008A8A8,0xE92D4010,'menu_counter_set'),
         (0xC0016C98,0xE92D4800,'bl_set_red'),
         (0xC0016CE0,0xE92D4800,'bl_set_green'),
         (0xC0016D28,0xE92D4800,'bl_set_blue'),
         (0xC00289F4,0xE92D4070,'bl_pwm_hook'),
         (0xC0088284,0xE5D03B98,'led_meter_hook'),
         (0xC0087608,0xE3520000,'meter_dedupe_hook'),
         (0xC00161A4,0xE51B3010,'lcd_invert_hook'),
         (0xC0064430,0xE92D4038,'menu_event_right'),
         (0xC0067754,0xE3A0000A,'menu_pattern_left'),
         (0xC0067720,0xE3A00007,'menu_pattern_right'),
         (0xC0065B8C,0xE3A00003,'menu_part_left'),
         (0xC0064C20,0xE3E01000,'menu_global_prev'),
         (0xC0064C28,0xE3A01001,'menu_global_next'),
         (0xC00623C0,0xE92D4010,'menu_du_prev'),
         (0xC0062448,0xE92D4010,'menu_du_next'),
         (0xC0061F2C,0xE5902020,'dug_korg_exit'),
         (0xC00624F4,0xE3A0000F,'dug_ring_first'),
         (0xC0062518,0xE3A0000F,'dug_ring_last'),
         # CATEGORY (script_menu.s): slots 4 and 5 (EDIT left and right) of SAMPLE EDIT's pages, push {r4, r5, r6, lr}; the synth has none
         (0xC0069BB8,0xE92D4070,'se_prev'),
         (0xC0069C88,0xE92D4070,'se_next'),
         (0xC0038D34,0xE3A03000,'script_early_hook'),
         (0xC00289D8,0xE3500F49,'boot_light_hook'),
         # KEY PADS (script_shortcuts.s): the parameter window's draw function calls its title, value and mark functions here
         (0xC008A1C8,0xEBFFB95D,'kp_title_hook'),
         (0xC008A1F4,0xEBFFBB0C,'kp_value_hook'),
         (0xC008A244,0xEBFFB868,'kp_check_hook'),
         # KEY PADS octave (script_shortcuts.s, kp_key): the calls of the KEY getter where a note gets the KEY added (the step's
         # note at playback, the pad's note in KEYBOARD mode) or taken off (a recorded note, the pad that lights for a step)
         (0xC005A2B8,0xEBFFC032,'kp_key_play_hook'),
         (0xC005AE00,0xEBFFBD60,'kp_key_live_hook'),
         (0xC00607A8,0xEBFFA6F6,'kp_key_rec_hook'),
         (0xC0088784,0xEBFF06FF,'kp_key_led_hook'),
         # FILTER TOGGLE (script_shortcuts.s): the filter key handler's path that sets the type, mov r0, #8 (FT_BACK goes on behind it);
         # Hacktribe has its own handler (FILTER_TOGGLE_HACKTRIBE), Korg's stays unused there
         (0xC006FDEC,0xE3A00008,'ft_select'),
         # AUTO SAVE (script_menu.s): SWITCH_SCREEN's bl to the screen manager behind the check that the screen changes
         (0xC0083D7C,0xEBFEA4B1,'autosave_switch_hook'),
         # korg.midi (script_midi.s): the MIDI receive loop's call of the handler of a channel message
         (0xC002B2D8,0xEB004208,'script_midi_in_hook'),
         # USB AUDIO (script_usb_audio.s): PeriodicTask's bl 0xC0025568 (every 2 ms), and in Korg's USB driver the interrupt handler
         # behind EOIR (mov r3, #0) and the entries (push {fp, lr}) of the endpoint setup and of the two dispatchers of control requests
         (0xC002A824,0xEBFFEB4F,'ua_tick_hook'),
         (0xC0020114,0xE3A03000,'ua_irq_hook'),
         (0xC0019970,0xE92D4800,'ua_ep_hook'),
         (0xC00231E8,0xE92D4800,'ua_setup_hook'),
         (0xC00234A0,0xE92D4800,'ua_answer_hook'),
         # USB AUDIO (script_usb_sound.s): the entry of Korg's metronome click, whose only caller is the sequencer
         (0xC0014198,0xE92D4800,'ul_click_hook'),
         # korg.audio (script_audio_service.s): CommandTask's call of its command handler, bl 0xC002D844; the synth has no capture
         (0xC002A628,0xEB000C85,'audio_command_hook'),
         # the Patterns folder (script_patterns.s): EXPORT PATTERN's and EXPORT ALL PATTERN's bl 0xC0035720 (the folder string)
         (0xC00371B0,0xEBFFF95A,'pat_export_hook'),
         (0xC002E084,0xEB001DA5,'pat_export_all_hook'),
         # IMPORT PATTERN's and IMPORT ALL PATTERN's browser step: ldr r0, [r6] in front of the browser's open (the folder)
         (0xC0031400,0xE5960000,'pat_browse_hook'),
         # LOAD METER (script_load_meter.s): the idle loop's store of 1 into the idle word in front of wfi, and the IRQ entry's
         # store of the word + 1, and the idle loop's store of 0 behind wfi (docs/messungen/2026-11-14-energie-befunde.md, 0.1)
         (0xC00017F0,0xE5863000,'load_idle_hook'),
         (0xC000159C,0xE5820000,'load_irq_hook'),
         (0xC0001820,0xE5863000,'load_wake_hook'),
         # card init (script_menu.s): the call in Korg's ACMD41 loop that checks the card is still in, bl 0xC001CAE8
         (0xC001AEB4,0xEB00070B,'acmd41_round_hook'),
         # DECLICK (script_sample_edit.s): the voice start's sub r0, r0, #1 behind its read of the play table row; the synth has none
         (0xC0099BC8,0xE2400001,'dc_note_hook'),
         (0xC0098604,0xE92D4070,'ifx_quiet_note_hook'),
         # SAMPLE EDIT (script_sample_edit.s): the firmware's test whether a slot holds a sample, mov r1, r1, lsl #16; the egg's
         # sample on 500 counts as empty there; the synth has none
         (0xC007DEAC,0xE1A01801,'se_has_sample'),
         # SAMPLE EDIT (script_sample_edit.s): the last store of a sample's values as stored, strb r0, [r6, #0xD]; the synth has none
         (0xC004CD40,0xE5C6000D,'se_stored_hook'),
         # DRAW WAVE (script_paint_osc.s): Korg's scan for the first loaded sample, ldr r3, [pc, #0x44]; the synth has none
         (0xC004E26C,0xE59F3044,'paint_first_sample'),
         # CUT GROUPS (script_cut.s): NOTE_ON's push, the Part menu's way to STEP EDIT from its last page, STEP EDIT's EDIT left
         (0xC005AD44,0xE92D4FF0,'cut_note_on'),
         (0xC0065B20,0xE3A00013,'cut_part_right'),
         (0xC006BCAC,0xE92D4038,'cut_step_left'),
         # Build Mode (script_build_preset.s): the source pattern of COPY PART, as the screen opens, shows and turns it, then as Copy
         # Part and its motion half read the chosen number (bl 0xC00818D8) and a pattern of the bank (bl 0xC004A350); the synth has none
         (0xC006712C,0xE5C40040,'bcs_open'),
         (0xC00661C4,0xE92D401F,'bcs_show'),
         (0xC0066324,0xE0213195,'bcs_turn'),
         (0xC00667E4,0xEB006C3B,'bcs_live_part'),
         (0xC0058FEC,0xEB00A239,'bcs_live_motion'),
         (0xC0066830,0xEBFF8EC6,'bcs_stereo'),
         (0xC006687C,0xEBFF8EB3,'bcs_part'),
         (0xC0059074,0xEBFFC4B5,'bcs_motion'),
         # the card driver lock (script_card_lock.s): Korg's card read and write and its card init, push {r4, r5, lr}
         (0xC003FC64,0xE92D4030,'card_drv_rw'),
         (0xC003FD38,0xE92D4030,'card_drv_init'),
         # the driver's two loops on a busy card (script_card_lock.s): their bl 0xC0018368, the delay of 1 us
         (0xC0018310,0xEB000014,'card_busy_done'),
         (0xC00178E0,0xEB0002A0,'card_busy_command'),
         # USB replies (script_usb_reply.s): the USB half of the three senders of a short message (bl to the ring's put), the USB case of the
         # sender of a buffer (beq), and the USB half of the timer interrupt's clock sender (b)
         (0xC0027788,0xEBFFF519,'usb_note3_hook'),
         (0xC00277C4,0xEBFFF50A,'usb_note2_hook'),
         (0xC0027820,0xEBFFF4F3,'usb_note1_hook'),
         (0xC0027850,0x0A000006,'usb_reply_hook'),
         (0xC0027F30,0xEAFFF49C,'usb_clock_hook'),
         # Korg's note start asks how full the output rings are (bl)
         (0xC005B434,0xEBFF3280,'note_fill_hook'))
USB_REPLY_SYNTH_WORDS = {'usb_note3_hook': 0xEBFFF4DF, 'usb_note2_hook': 0xEBFFF4D0, 'usb_note1_hook': 0xEBFFF4B9, 'usb_clock_hook': 0xEAFFF45E,
                         'note_fill_hook': 0xEBFF4645}
FILTER_TOGGLE_HACKTRIBE = 0xC01501F0
# The parameter window per build: the three calls above and the functions they call, and the observers of the window that a
# message {code, value} opens with (docs/messungen/2026-11-07-key-pads-eingebaut.md). Red has the Sampler's addresses.
# KP_KEY_*_AT: the four calls of the KEY getter (ldrb r0, [r0, #0x2B]) in note arithmetic, see the sites above
# (docs/messungen/2026-11-15-key-pads-transpose.md).
KEY_PADS_SAMPLER = dict(KP_TITLE_AT=0xC008A1C8, KP_TITLE_FN=0xC0078744, KP_VALUE_AT=0xC008A1F4, KP_VALUE_FN=0xC0078E2C,
                        KP_CHECK_AT=0xC008A244, KP_CHECK_FN=0xC00783EC, KP_WINDOW=0xC03487EC,
                        KP_KEY_PLAY_AT=0xC005A2B8, KP_KEY_LIVE_AT=0xC005AE00, KP_KEY_REC_AT=0xC00607A8, KP_KEY_LED_AT=0xC0088784)
KEY_PADS_SYNTH = dict(KP_TITLE_AT=0xC0079AD8, KP_TITLE_FN=0xC006B404, KP_VALUE_AT=0xC0079B04, KP_VALUE_FN=0xC006B864,
                      KP_CHECK_AT=0xC0079B5C, KP_CHECK_FN=0xC006B454, KP_WINDOW=0xC0348500,
                      KP_KEY_PLAY_AT=0xC0050EAC, KP_KEY_LIVE_AT=0xC0051960, KP_KEY_REC_AT=0xC0057260, KP_KEY_LED_AT=0xC0078968)
KEY_PADS_SYNTH_WORDS = {'kp_title_hook': 0xEBFFC649, 'kp_value_hook': 0xEBFFC756, 'kp_check_hook': 0xEBFFC63C,
                        'kp_key_play_hook': 0xEBFFCD75, 'kp_key_live_hook': 0xEBFFCAC8, 'kp_key_rec_hook': 0xEBFFB488,
                        'kp_key_led_hook': 0xEBFF2EC6}
# Words that change to a plain value instead of a branch: the screen factory's bound and its table literal; then the page counter
# of two DATA UTILITY windows, which Korg's firmware builds with a fixed index one below the function's place in the list: SOFTWARE
# UPDATE (14) showed 13, FACTORY RESET's number, and IMPORT SAMPLE (9) showed 8 (docs/messungen/2026-11-23-data-utility-zaehler.md).
# DRAW WAVE's fixed place: the top 1024 bytes of the DSP sample memory. Korg's free count 0xC004E218 is the literal DSP_LIMIT
# minus the allocation pointer 0xC00F9C80, the same word on red and Hacktribe; lowered by the loop, no import, recording or
# loader at start reaches the place, and no sample's import lands behind DRAWN WAVE.
DSP_LIMIT_AT, DSP_LIMIT = 0xC004E238, 0x01C65EC0
DRAWN_WAVE_AT = DSP_LIMIT - 1024
WORDS = ((0xC006E664,0xE350002C,0xE350002D),
         (0xC006E68C,0xC00F9CD8,MENU_TABLE),
         (0xC006C58C,0xE3A0100C,0xE3A0100D),
         (0xC006AD64,0xE3A01007,0xE3A01008),
         (DSP_LIMIT_AT,DSP_LIMIT,DRAWN_WAVE_AT))
# Vtable slots of the menu class that point into our code (offset in the table, symbol).
VTABLE_OVER = ((8,'menu_slot_exit'),(12,'menu_slot_keys'),(16,'menu_slot_prev'),(20,'menu_slot_next'),(24,'menu_slot_enter'),(40,'menu_slot_value'))
# The Sampler's builds also take slot 1, the deleting destructor: leaving SAMPLE EDIT's pages of level 9 sets the pads back
# (script_sample_edit.s:menu_slot_delete); the synth keeps the firmware's.
VTABLE_OVER_SAMPLER = VTABLE_OVER + ((4,'menu_slot_delete'),)

# korg.seq.setPatternValue (script_seq.s:pattern_setters): per build and PATTERN_FIELDS name (data/script/contract.mjs) the firmware
# function that sets the value as the device's own edit does, and the offset from the pattern object it gets in r0; r1 gets the
# byte (the value clamped to PATTERN_WRITES, from the units of korg.read.patternValue), r2 1. A third number is a lower top for
# the byte on this build: the synth's MFX TYPE page goes to 31, the Sampler's to 39. A field without an entry writes nothing. Measured in the emulator, the menu page or key that changes the field calls the function
# (docs/messungen/2026-11-03-live-schreibwege.md); red has the Sampler's addresses, the synth its own. Function 1 is no
# firmware setter: the glue stores the value as a halfword at the offset in the pattern in RAM, as the SYNC GROUP page does.
# Since API 24 a third number may carry more than the top (pattern_setter_actions): ALTERNATE(i) calls the setter as the
# ALTERNATE pages of the Pattern menu do, (pattern object, i, byte, 1). Function 2 is no setter either: the glue presses the key
# (the second number, as korg.pressKey) when the byte at the third number of the pattern in RAM differs from the value, so MFX HOLD
# changes as its key changes it, with LED, effect and touchpad. CC(id) sends the byte after the setter as the touchpad sends it,
# the MIDI CC sender's id on the global channel (docs/messungen/2026-11-08-plugin-api24-part-cc.md).
# Function 3 (API 27) is MFX 2 of the current pattern through the patch mfx-switch (pattern_value_mfx2): the second number is the
# MFX type setter, called while MFX 2 is active so the patch's own hook stores the type, the table entry is written otherwise.
PATTERN_SETTER_FIELDS = ('tempo','swing','length','beat','key','scale','chordSet','level','mfxType','chainTo','chainRepeat','gateArp','syncGroup',
                         'alternate1314','alternate1516','mfxHold','mfxPadX','mfxPadY','mfx2Type')
ALTERNATE = lambda i: (i + 1) << 16
CC = lambda cc: cc << 24
_MFX_HOLD_KEY = (2, 7, 65)
_SYNC_GROUP_STORE = (1, 0x3B80)
_SAMPLER_SETTERS = {'tempo': (0xC004A80C, 0), 'swing': (0xC004A594, 0), 'length': (0xC004A560, 0), 'beat': (0xC004A4F8, 0),
                    'key': (0xC004A6FC, 0), 'scale': (0xC004A77C, 0), 'chordSet': (0xC004A534, 0), 'level': (0xC004A698, 0),
                    'mfxType': (0xC0048A64, 0x4004), 'chainTo': (0xC004A5B0, 0), 'chainRepeat': (0xC004A5D4, 0),
                    'gateArp': (0xC004A5F8, 0), 'syncGroup': _SYNC_GROUP_STORE,
                    'alternate1314': (0xC004A614, 0, ALTERNATE(0)), 'alternate1516': (0xC004A614, 0, ALTERNATE(1)),
                    'mfxHold': _MFX_HOLD_KEY, 'mfxPadX': (0xC0048924, 0x4004, CC(0xF)), 'mfxPadY': (0xC0048984, 0x4004, CC(0x10)),
                    'mfx2Type': (3, 0xC0048A64)}
PATTERN_SETTERS = {
    'hacktribe': _SAMPLER_SETTERS,
    'stock': _SAMPLER_SETTERS,
    'synth': {'tempo': (0xC00448EC, 0), 'swing': (0xC0044674, 0), 'length': (0xC0044640, 0), 'beat': (0xC00445F8, 0),
              'key': (0xC00447DC, 0), 'scale': (0xC004485C, 0), 'chordSet': (0xC0044614, 0), 'level': (0xC0044778, 0),
              'mfxType': (0xC0042CBC, 0x4004, 31), 'chainTo': (0xC0044690, 0), 'chainRepeat': (0xC00446B4, 0),
              'gateArp': (0xC00446D8, 0), 'syncGroup': _SYNC_GROUP_STORE,
              'alternate1314': (0xC00446F4, 0, ALTERNATE(0)), 'alternate1516': (0xC00446F4, 0, ALTERNATE(1)),
              'mfxHold': _MFX_HOLD_KEY, 'mfxPadX': (0xC0042B7C, 0x4004, CC(0xF)), 'mfxPadY': (0xC0042BDC, 0x4004, CC(0x10)),
              'mfx2Type': (3, 0xC0042CBC, 31)},
}

# korg.seq.setPartValue (script_seq.s:part_setters): per build and PART_FIELDS name the firmware's direct setter of a part
# value, called with (pattern object + 0x400C, part, value, 1) as the Part menu, the MFX SEND, AMP EG and IFX ON keys and the IFX
# encoder's part edit call it; it writes the pattern and the sound engine's copy. Fields without one go through the part edit
# (PART_WRITES). The second number is what the glue does around the call (PART_MODES), the third its argument.
# Measured in the emulator (docs/messungen/2026-11-06-plugin-api21-pattern-parts.md,
# docs/messungen/2026-11-07-plugin-api23-part-writes.md); red has the Sampler's addresses.
PART_SETTER_FIELDS = ('sample','filterType','cutoff','resonance','egInt','modType','modSpeed','modDepth','attack','decay','level',
                      'pan','ifxOn','ifxType','ifxEdit','pitch','glide','voiceAssign','oscEdit','mfxSend','ampEg',
                      'lastStep','motionMode','padVelocity','scaleMode','priority','grooveType','grooveDepth')
# 0 the call alone; 1 key: afterwards, for the selected part, the key's message (argument) to the observers of the part panel,
# which lights the key's LED (the filter type has no setter: the part edit, then the message {0, type} the LPF, HPF and BPF keys
# send); 2 on/off: the setter without its own report, then the value as 127 or 0 to the firmware's parameter set (argument bits
# 0 to 7 the parameter, 8 to 15 the key's message), as the IFX ON and MFX SEND keys do; 3 top: the value clamped to the byte
# at the argument, the immediate of the setter's own `cmp r2, #top` (the IFX type count minus one, which the effect catalog
# raises), then the setter or, without one, the part edit; 4 sample: the slot clamped to 0 to the argument and taken only when the SAMPLE knob would stop on it (HW_SAMPLE_NEXT),
# then the part edit with the whole slot number
PART_MODES = {'plain': 0, 'key': 1, 'ifxOn': 2, 'top': 3, 'sample': 4}
_SAMPLER_PART_SETTERS = {'voiceAssign': (0xC00493A0, 'plain', 0), 'mfxSend': (0xC00496D4, 'ifxOn', 0x112),
                         'filterType': (0, 'key', 0),
                         'ampEg': (0xC0049664, 'key', 2), 'ifxOn': (0xC0049DEC, 'ifxOn', 0x311),
                         'ifxType': (0, 'top', 0xC0049EF0), 'sample': (0, 'sample', 999),
                         'lastStep': (0xC0048CE8, 'plain', 0), 'motionMode': (0xC0049410, 'plain', 0),
                         'padVelocity': (0xC0049478, 'plain', 0), 'scaleMode': (0xC00492A0, 'plain', 0),
                         'priority': (0xC00494E8, 'plain', 0), 'grooveType': (0xC0049DA4, 'top', 0xC0049DA4),
                         'grooveDepth': (0xC0049D7C, 'plain', 0)}
PART_SETTERS = {
    'hacktribe': _SAMPLER_PART_SETTERS,
    'stock': _SAMPLER_PART_SETTERS,
    'synth': {'voiceAssign': (0xC0043560, 'plain', 0), 'mfxSend': (0xC00437F0, 'ifxOn', 0x112), 'ampEg': (0xC0043780, 'key', 2),
              'filterType': (0, 'key', 0),
              'ifxOn': (0xC0043F08, 'ifxOn', 0x311), 'ifxType': (0, 'top', 0xC004400C),
              'sample': (0, 'sample', 999),     # no HW_SAMPLE_NEXT: no samples, the part edit is not called
              'lastStep': (0xC0042EC4, 'plain', 0), 'motionMode': (0xC00435D0, 'plain', 0),
              'padVelocity': (0xC0043638, 'plain', 0), 'scaleMode': (0xC0043460, 'plain', 0),
              'priority': (0xC00436A8, 'plain', 0), 'grooveType': (0xC0043EC0, 'top', 0xC0043EC0),
              'grooveDepth': (0xC0043E98, 'plain', 0)},
}
# what the knob, encoder or key of a field sends as MIDI CC, the same on all builds: the id the firmware's CC sender takes
# (HW_CC: MIDI object, part + 1, id, raw), +0x100 for a signed field (the value + 64), +0x200 for an on/off one (127 or 0); the
# raw value is the CC value times two, as the knob passes it. Fields without one send nothing, as their encoder or menu page
# (docs/messungen/2026-11-08-plugin-api24-part-cc.md)
PART_CC = {'level': 0xA, 'pan': 0x10B, 'pitch': 0x102, 'glide': 0x3, 'oscEdit': 0x4, 'cutoff': 0x5, 'resonance': 0x6,
           'egInt': 0x107, 'modDepth': 0x8, 'modSpeed': 0x9, 'attack': 0xC, 'decay': 0xD, 'ifxEdit': 0xE, 'ifxOn': 0x211,
           'mfxSend': 0x212}
# the fields whose control passes flag 1 to the part edit (the SAMPLE, MOD and IFX encoders; the filter keys call its dispatcher
# with 1 directly): the glue does the same, so the dispatcher refreshes the sound engine; bit 10 of PS_CC
# (docs/messungen/2026-11-09-plugin-part-dsp.md)
PART_REFRESH = ('sample', 'modType', 'ifxType', 'filterType')
# the firmware's functions and pointers the modes need, per build: the parameter set the knobs and the IFX ON and MFX SEND keys
# call (part + 1, parameter, value, 1), the pointer to the part panel whose observers light the keys, the SAMPLE knob's search for
# the next slot it stops on (slot, direction) -> slot, whether a slot holds a sliced sample (slot) -> nonzero, the MIDI object and
# the CC sender the knobs call; 0 where a build has none (the synth has no samples)
PART_HELPERS = {
    'hacktribe': dict(HW_PARAM_SET=0xC0059720, HW_KEY_PANEL=0xC03487E4, HW_SAMPLE_NEXT=0xC0040D50, HW_SAMPLE_SLICED=0xC004E478, HW_MIDI_OBJ=0xC0045320, HW_CC=0xC00405EC),
    'stock': dict(HW_PARAM_SET=0xC0059720, HW_KEY_PANEL=0xC03487E4, HW_SAMPLE_NEXT=0xC0040D50, HW_SAMPLE_SLICED=0xC004E478, HW_MIDI_OBJ=0xC0045320, HW_CC=0xC00405EC),
    'synth': dict(HW_PARAM_SET=0xC005013C, HW_KEY_PANEL=0xC03484F8, HW_SAMPLE_NEXT=0, HW_SAMPLE_SLICED=0, HW_MIDI_OBJ=0xC003F640, HW_CC=0xC003B224),
}


def part_setter_actions(build):
    """The .equ values of the part setter table: PS_SET_i the function (0 for a field that goes through the part edit), PS_MODE_i
    what the glue does around it (PART_MODES) and PS_ARG_i its argument; and the helpers of PART_HELPERS."""
    setters = PART_SETTERS[build]
    unknown = set(setters) - set(PART_SETTER_FIELDS)
    if unknown:
        raise ValueError(f'part setters for unknown fields: {sorted(unknown)}')
    out = dict(PART_HELPERS[build])
    for i, name in enumerate(PART_SETTER_FIELDS):
        address, mode, arg = setters.get(name, (0, 'plain', 0))
        out[f'PS_SET_{i}'], out[f'PS_MODE_{i}'], out[f'PS_ARG_{i}'] = address, PART_MODES[mode], arg
        out[f'PS_CC_{i}'] = PART_CC.get(name, 0) | (0x400 if name in PART_REFRESH else 0)
    return out


def pattern_setter_actions(build):
    """The .equ values of the setter table: PV_SET_i the function, PV_ARG_i the offset of its r0 from the pattern object, PV_TOP_i
    the byte's top on this build in bits 0 to 15 (0 for the field's own), ALTERNATE's index + 1 in bits 16 to 23, CC's id in bits
    24 to 31; for function 2 the key and the byte's offset in the pattern; 0, 0 and 0 for a field without a setter."""
    setters = PATTERN_SETTERS[build]
    unknown = set(setters) - set(PATTERN_SETTER_FIELDS)
    if unknown:
        raise ValueError(f'pattern setters for unknown fields: {sorted(unknown)}')
    out = {}
    for i, name in enumerate(PATTERN_SETTER_FIELDS):
        address, arg, top = (*setters.get(name, (0, 0)), 0)[:3]
        out[f'PV_SET_{i}'], out[f'PV_ARG_{i}'], out[f'PV_TOP_{i}'] = address, arg, top
    return out


@dataclass(frozen=True)
class RuntimeProfile:
    build: str
    sites: tuple
    words: tuple
    literals: tuple
    table: tuple
    vtable: tuple
    screen: int
    ring_first: int
    ring_total: int
    actions: dict

    @property
    def vtable_over(self):
        return VTABLE_OVER if self.build == 'synth' else VTABLE_OVER_SAMPLER

    def hooks(self, hooks):
        addresses = {name: address for address, _, name in self.sites}
        places = {address: addresses[name] for address, _, name in SITES if name in addresses}
        places.update({old[0]: new[0] for old, new in zip(WORDS, self.words)})
        return [{**hook, 'site': f'0x{places[int(hook["site"],16)]:08X}'}
                for hook in hooks if int(hook['site'],16) in places]


def ifx_quiet_actions(build):
    payload = ifx_quiet_dsp.payload(build)
    marker, word = ifx_quiet_dsp.arm_marker(build)
    if len(payload) % 4 or IQ_PAYLOAD_AT + len(payload) > IQ_PAYLOAD_END:
        raise ValueError('the IFX payload exceeds its code area')
    return dict(IFX_QUIET=IFX_QUIET, IQ_PAYLOAD=IQ_PAYLOAD_AT, IQ_PAYLOAD_BYTES=len(payload),
                IQ_DSP_CODE=ifx_quiet_dsp.CODE, IQ_DSP_STATE=ifx_quiet_dsp.STATE,
                IQ_MARK=marker, IQ_MARK_WORD=word, IQ_SYNTH=int(build == 'synth'),
                IQ_PARTNO=0x30 if build == 'synth' else 0x31,
                IQ_DSP_READ=0xC000FAB4 if build == 'synth' else 0xC00141F8,
                IQ_DSP_UNITS=0xFF9007CC,          # two bytes a part: the units of its first and second effect field
                IQ_PART_ON=0xC0081650 if build == 'synth' else 0xC0093988,
                IQ_PART_OFF=0xC0081680 if build == 'synth' else 0xC0093A20,
                IQ_NOTE_BACK=0xC0085B84 if build == 'synth' else 0xC0098608,
                IQ_OWNS=0 if build == 'synth' else 0xC009B138,
                IQ_PAIRED=0 if build == 'synth' else 0xC009B124)


def runtime_profile(build):
    if build not in ('hacktribe', 'stock', 'synth'):
        raise ValueError(f'unknown runtime build: {build}')
    if build != 'synth':
        ft_at = FILTER_TOGGLE_HACKTRIBE if build == 'hacktribe' else 0xC006FDEC
        sites = tuple((ft_at if name == 'ft_select' else address, expected, name) for address, expected, name in SITES)
        return RuntimeProfile(build, sites, WORDS, LITERALS, MENU_TABLE_SOURCE, MENU_VTABLE_SOURCE,
                              45, 29, 29, dict(HW_PANEL_KEY=0xC0042BB8, HW_KNOB=0xC0040A50, HW_PART_SELECT=0xC0081BB4,
                                              # korg.seq.setPartValue: the part edit the knobs call, its object, the observers of the parameter window
                                              HW_PART_EDIT=0xC0048460, HW_PART_EDITOR=0xC034886C, HW_PARAM_WINDOW=0xC03487EC,
                                              HW_MUTE_OBJECT=0xC06CA798 if build == 'stock' else 0xC06CA760,
                                              POWER_HOLD_MASK=0x08000000, SHORTCUTS=1, REMOTE=1, HW_ENCODER=0xC00419B4,
                                              SC_LEDMGR=0xC0345A1C, SC_PLAYER=0xC002FAFC, SC_PLAYER_PTR=0xC034029C, SC_PATPTR=0xC033E6A4,
                                              SC_BANK=0xC08B2940, SC_MARKS=rec_chain.MARKS_AT, SC_LOAD=0xC004AB84, SC_PART_OBJ=0xC009AF20, SC_PART_SOUND=0xC0099FFC, SC_SILENCE=0xC009B5D8, SC_LEDSEND=0xC00875F4,
                                              MG_WORK=0xC0190100, MG_MKDIR=0xC009EB00, FS_UNLINK=0xC009E9B8, MG_GETFREE=0xC009E85C, MG_ALLOC=0xC0028DCC, MG_FREE=0xC0028DD4,
                                              MG_VRAM=0xC031B310, MG_MARK=0xC001531C, MG_BLUE=0, MG_LCD=0, MG_FLUSH=0, LCD_FLUSH_ALL=0, SYNC_GROUP_AT=0x3B80,
                                              # the collection on the card (fx_card.s): which build it is for, and the modulation table this build reads
                                              FX_BUILD=2 if build == 'stock' else 1, FX_MODS=0xC00D81EC if build == 'stock' else 0xC019FFFC,
                                              BUILD_BASE=4 if build == 'stock' else 0,
                                              # TUBE (script_menu.s): the host port write, the caller's P0.L halfword in the DSP boot stream in RAM and
                                              # its value with the patch tube-curve (tools/patch/tube_curve.py; test_tube_curve.py checks both)
                                              HW_DSP_WRITE=0xC0014284, TUBE_MARK=0xC0131F90, TUBE_MARK_ON=0x2186,
                                              # DATA UTILITY's list: its functions (counter "n/14"), and the bits of our pages there the build has (script_menu.s, menu_du_mask)
                                              DU_PAGES=14, DU_BUILT=7, US_STATE=0, US_API=0, US_SURE=0, FT_BACK=ft_at+4,
                                              # SAMPLE EDIT's pages (screen 38) and their counter "n/10"; CATEGORY is one more (script_menu.s)
                                              SE_SCREEN=38, SE_PAGES=10,
                                              # DEV MODE: the word BLECH's SysEx code reads (tools/patch/blech_sysex.py DEV_FLAG); 0 where the build has no page
                                              DEV_FLAG=0xC01910FC,
                                              # FX SLOT: where the runtime leaves the address of fx_slot_request for BLECH's SysEx code (blech_sysex.py FX_SLOT_VEC)
                                              FX_SLOT_VEC=0xC01910F4,
                                              # TRANSFER (script_transfer.s): its state and the entry of transfer_note in the state of BLECH's SysEx code (blech_sysex.py TR_AT, TR_VEC)
                                              TR_AT=0xC01910B0, TR_VEC=0xC01910EC,
                                              PO_DSP_TOP=DRAWN_WAVE_AT, PO_CURSOR=0xC00F9C80,
                                              # Korg's "Working..." window (script_menu.s, menu_working): the screen manager's window open
                                              # (object + 0x10, index, argument) and close (object + 0x10), the window's index in the screen factory
                                              WK_OPEN=0xC006E9A0, WK_CLOSE=0xC006EFD0, WK_INDEX=25, **ifx_quiet_actions(build), **KEY_PADS_SAMPLER, **pattern_setter_actions(build), **part_setter_actions(build)))   # the value of BLECH > VERSION, an offset into base_names
    sites = []
    for address, expected, name in SITES:
        if name in ('script_early_hook', 'audio_command_hook', 'pat_export_hook', 'pat_export_all_hook', 'pat_browse_hook', 'se_prev', 'se_next', 'dc_note_hook', 'se_has_sample', 'se_stored_hook', 'bcs_open', 'bcs_show', 'bcs_turn', 'bcs_live_part', 'bcs_live_motion', 'bcs_stereo', 'bcs_part', 'bcs_motion', 'paint_first_sample'):
            continue
        if name == 'boot_light_hook':
            address, expected = 0xC0025E48, 0xE1500003
        elif name == 'script_card_hook':
            address, expected = 0xC0028170, 0xE5D43004
        elif name == 'menu_toplevel':
            address, expected = 0xC0061DDC, 0xE594301C
        elif name == 'ft_select':
            address = 0xC0062F14
        elif name == 'autosave_switch_hook':
            address, expected = synthaddr.tr(address), 0xEBFED795   # bl 0xC002A1AC, the synth's screen manager getter
        elif name == 'script_midi_in_hook':
            address, expected = synthaddr.tr(address), 0xEB00383F   # bl 0xC0036540, the synth's handler of a channel message
        elif name == 'ua_tick_hook':
            address, expected = synthaddr.tr(address), 0xEBFFE4FE   # bl 0xC0020E90
        elif name == 'ifx_quiet_note_hook':
            address = 0xC0085B80
        elif name in USB_REPLY_SYNTH_WORDS:
            address, expected = synthaddr.tr(address), USB_REPLY_SYNTH_WORDS[name]
        elif name in KEY_PADS_SYNTH_WORDS:
            address, expected = KEY_PADS_SYNTH[name.replace('kp_', 'KP_').replace('_hook', '_AT').upper()], KEY_PADS_SYNTH_WORDS[name]
        else:
            address = synthaddr.tr(address)
        sites.append((address, expected, name))
    return RuntimeProfile(build, tuple(sites),
        ((0xC0061B68,0xE3500024,0xE3500025), (0xC0061B90,0xC00DFA68,MENU_TABLE),
         (0xC005FC50,0xE3A01007,0xE3A0100A), (0xC005E0D8,0xE3A01001,0xE3A01002)),
        tuple((synthaddr.tr(address), synthaddr.tr(value)) for address, value in LITERALS),
        (0xC00DFA68,148,'a65f40522347f45bab9a10802914b4a69900ab66e455c279c57c8aa4f48368fd'),
        (0xC00C9BD8,72,'9890f118100188fed55d3f35b6cc98c22191484ac62c8e1b55fb0794c0089277'),
        37, 28, 28, dict(HW_PANEL_KEY=0xC003D158, HW_KNOB=0xC003B688, HW_PART_SELECT=0xC0072338, HW_MUTE_OBJECT=0xC0596DF8,
        # korg.seq.setPartValue: the part edit the knobs call, its object, the observers of the parameter window
        # (docs/messungen/2026-11-08-plugin-api24-part-cc.md)
        HW_PART_EDIT=0xC0042700, HW_PART_EDITOR=0xC0348570, HW_PARAM_WINDOW=0xC0348500,
        POWER_HOLD_MASK=0, SHORTCUTS=1, REMOTE=1, HW_ENCODER=0,
        SC_LEDMGR=synthaddr.tr(0xC0345A1C), SC_PLAYER=synthaddr.tr(0xC002FAFC), SC_PLAYER_PTR=synthaddr.tr(0xC034029C), SC_PATPTR=synthaddr.tr(0xC033E6A4),
        SC_BANK=synthaddr.tr(0xC08B2940), SC_MARKS=rec_chain.MARKS_AT, SC_LOAD=synthaddr.tr(0xC004AB84), SC_PART_OBJ=synthaddr.tr(0xC009AF20), SC_PART_SOUND=synthaddr.tr(0xC0099FFC), SC_SILENCE=synthaddr.tr(0xC009B5D8), SC_LEDSEND=synthaddr.tr(0xC00875F4),
        # the folder copy of the first start: f_mkdir, f_getfree, new, delete and the mark of a changed region are the Sampler's
        # functions, 16 masked words equal (fwmap); the frame buffer has the same address; MG_FLUSH (MG_LCD, 2 or 3, 0) sends the
        # frame buffer, as Korg's PCM loader does for its bar (docs/messungen/2026-10-29-blau-ordner-uebernehmen.md)
        # LCD_FLUSH_ALL (MG_LCD, 1): every page sent, also where it equals the copy last sent, as the display's start does (0xC00117F4)
        MG_WORK=0xC0190100, MG_MKDIR=0xC008B510, FS_UNLINK=0, MG_GETFREE=0xC008B3B4, MG_ALLOC=0xC0026240, MG_FREE=0xC0026248,
        MG_VRAM=0xC031B310, MG_MARK=0xC0010BD8, MG_BLUE=1, MG_LCD=0xC031BB2C, MG_FLUSH=0xC001168C, LCD_FLUSH_ALL=0xC001185C, SYNC_GROUP_AT=0x3B80, BUILD_BASE=8, DU_PAGES=11, DU_BUILT=71, US_STATE=0xC0133000, US_API=0xC013A000, US_SURE=0xC0058774, FT_BACK=0xC0062F18, DEV_FLAG=0, SE_SCREEN=0, SE_PAGES=10,
        HW_DSP_WRITE=0xC000FB44, TUBE_MARK=0xC01176D6, TUBE_MARK_ON=0x20F6,
        # Korg's "Working..." window: the synth's window open and close, its index (24: the factory has one screen less there)
        WK_OPEN=0xC0061E4C, WK_CLOSE=0xC0061EB4, WK_INDEX=24,
        # the collection on the card (fx_card.s): Korg's red modulation table, at the synth's address (data/synth-map/preset-tables.json)
        FX_BUILD=3, FX_MODS=synthaddr.tr(0xC00D81EC), FX_SLOT_VEC=0xC01910F4, TR_AT=0xC01910B0, TR_VEC=0xC01910EC, **ifx_quiet_actions(build), **KEY_PADS_SYNTH, **pattern_setter_actions(build), **part_setter_actions(build)))   # power hold is not measured on the synth; the EXIT shortcuts are (docs/messungen/2026-10-24-blau-shortcuts-akkorde.md)


def blechy_block():
    """The compiled block of Blechy, the app built into BLECH (data/script/blechy-block.hex, made by tools/blechy-build.mjs)."""
    return bytes.fromhex(''.join(BLECHY_FILE.read_text().split()))

@dataclass
class BuiltHooks:
    vm: object
    sections: list
    symbols: dict
    layout: dict
    profile: RuntimeProfile
    asm: object = None

    def texts(self):
        """{label: {address, text, refs, other}} of every string with a label: the words that hold its address
        (literals and .word tables), and in `other` the words that compute with it (a language patch cannot move those)."""
        a=self.asm
        labels={name:address for name,address in a.symbols.items() if address in a.strings and re.search(rf'^\s*{name}:',self.source,re.M)}
        out={name:dict(address=address,text=a.strings[address].rstrip(b'\0').decode('latin-1'),refs=[],other=[]) for name,address in labels.items()}
        for at,expr in a.words:
            if expr in out:
                out[expr]['refs'].append(at)
            else:
                for name in re.findall(r'[A-Za-z_]\w*',expr):
                    if name in out:
                        out[name]['other'].append(at)
        return out

    def lang_manifest(self):
        """What lang-de needs of this runtime: the numbered labels and their key, the address of every labelled string and
        the string labels of each numbered table (tools/lang/lang_patch.mjs)."""
        texts=self.texts()
        own=lang_texts.strings(self.source)
        return dict(key=f'{lang_texts.key(self.lang_labels):#010x}',labels=self.lang_labels,
            strings={name:f'{texts[name]["address"]:#010x}' for name in own if name in texts},
            tables=lang_texts.tables(self.source,set(self.lang_labels)))

    def manifest(self):
        return dict(layout=self.layout.copy(),hooks=[dict(address=address,
            expected=expected,target=self.symbols[name],name=name) for address,expected,name in self.profile.sites],
            literals=[dict(address=address,expected=word) for address,word in self.profile.literals],
            regions=[dict(address=address,size=len(data)) for address,data in self.sections])

    def patch_manifest(self):
        changes=[dict(file=address-RAM_BASE+0x100,bytes=data.hex(),
            expect=hashlib.sha256(b'\xff'*len(data)).hexdigest()) for address,data in self.sections]
        for address,word,name in self.profile.sites:
            data=assemble(f'b {self.symbols[name]}',origin=address).bytes
            changes.append(dict(file=address-RAM_BASE+0x100,bytes=data.hex(),
                expect=hashlib.sha256(struct.pack('<I',word)).hexdigest()))
        for address,old,new in self.profile.words:
            changes.append(dict(file=address-RAM_BASE+0x100,bytes=struct.pack('<I',new).hex(),
                expect=hashlib.sha256(struct.pack('<I',old)).hexdigest()))
        changes.extend(self.menu_copy_changes())
        spans=[(address,address+4,'Eingangs-, Rahmen-, Karten- oder Menüstelle verzweigt in den gesicherten Rückweg.')
               for address,_,_ in self.profile.sites]
        spans+=[(address,address+4,'Grenze und Tabellenverweis der Bildschirmfabrik, jeder Bildschirmwechsel liest sie.')
                for address,_,_ in self.profile.words[:2]]   # the counter words run only in their windows, not in the start
        spans.append((MENU_TABLE,MENU_TABLE+self.profile.table[1]+4,'Kopie der Bildschirmtabelle mit einem Eintrag mehr, die Fabrik liest sie schon für den Hauptbildschirm.'))
        block=self.sections[-1]
        spans.append((block[0],block[0]+len(block[1]),'Der Block von Blechy, der eingebauten App, liegt im Abbild: der Lader prüft ihn (Prüfsumme, Befehle) und liest seine Konstanten, sobald das Menü scharf ist.'))
        vm=self.sections[0]
        spans.append((vm[0],vm[0]+len(vm[1]),'Die VM (Laden, Prüfen, Befehle und ihre Tabellen) läuft beim Start: Blechy wird mit ihr geladen, geprüft und gestartet, und ein Plugin von der Karte läuft mit ihr genauso.'))
        for start,end,why in [
            ('script_input_hook','script_input_pass_end','Der Eingangsfilter erhält Register, prüft den Laufzeitschalter, sortiert (mit Blechy ist die Laufzeit schon beim Start scharf) die Panel-Nachrichten, legt Ereignisse in den Ring, führt den verdrängten Befehl aus und kehrt ins Original zurück.'),
            ('bld_state','bld_present_end','Build Mode: ob es offen ist und ob der Satz es hat, reine Abfragen fester Worte.'),
            ('build_input','build_input_end','Build Mode zählt die Tasten nur, solange es offen ist; beim Start gibt es jede Nachricht weiter.'),
            ('build_frame','build_frame_end','Build Mode prüft je Rahmen ein Wort und kehrt zurück, solange es zu ist.'),
            ('script_input_literals','script_input_literals_end','Eigene Literale für Laufzeitschalter und ursprünglichen Eingaberückweg.'),
            ('script_frame_hook','script_frame_wrapper_end','Rahmenhaken erhält Register und Flags und lädt den ursprünglichen Managerzeiger.'),
            ('script_ring_post','script_frame_hook','Der Ereignisring: Eingaben und Ereignisse einreihen und abholen.'),
            ('script_frame_run','frame_gate_open','Der Rahmenhaken prüft den Laufzeitschalter, die Zähler und das erste Hauptbild vor allen Plugin-Zugriffen; mit Blechy ist er schon beim Start scharf.'),
            ('script_clock_update','script_play_glue','Uhr und lesende Aufrufe (millis, Sequencerzustand): Blechys Rumpf und jeder Rahmen benutzen sie.'),
            ('script_app_glue','script_display_take_glue','korg.app: Blechys Rumpf meldet sich an, der Eintrag steht schon da.'),
            ('frame_return','script_frame_return_end','Rahmenrückweg samt eigenen Literalen im beobachteten Startblock.'),
            ('script_save_hook','script_save_hook_end','Speicher-Haken erhält Register, meldet das Ereignis und führt den verdrängten Befehl aus.'),
            ('script_write_hook','script_write_hook_end','Der Haken am Pattern-Schreiben erhält Register, meldet das Ereignis write mit dem Pattern und führt den verdrängten Befehl aus.'),
            ('script_early_hook','script_early_end','Der Haken vor dem Sample-Lader (erster Befehl des Ladebefehls) erhält Register und Flags, schaltet das Menü scharf und liest die Einstellungen, damit das Aussehen schon beim Laden gilt, und führt den verdrängten Befehl aus.'),
            ('boot_light_hook','boot_light_end','Die Farbe des Hintergrundlichts beim Einschalten: hinter dem ersten Lesen des Flash prüft der Haken Panel, EXIT und Panel-Update, liest 12 Byte der Globals im Flash (Marke GLED) und setzt nur die drei Pins des Lichts; die Haken der Lichtfunktionen lassen sie bis zum Scharfschalten so.'),
            ('script_card_hook','script_card_wrapper_end','Start-Wrapper erhält Register und Flags, prüft den Notschalter vor Menü und Plugins und führt den verdrängten nativen Befehl aus.'),
            ('script_card_load','script_card_load_end','Kartenlader prüft Panel und EXIT, öffnet die Plugin-Datei und kehrt ohne Karte oder Datei zurück.'),
            ('fx_card_load','fx_card_load_end','Der Lader der Sammeldatei e2sFx.all trägt zuerst Kennwort und Adresse von fx_slot_request für SysEx FX SLOT ein, prüft dann Panel und EXIT, liest die Datei erst ganz zur Prüfung und schreibt nur dann Presets und Modulationen ins RAM; ohne Karte, Datei oder bei einem Fehler kehrt er zurück, ohne Presets zu schreiben.'),
            ('transfer_arm','transfer_arm_end','fx_card_load ruft beim Start transfer_arm: legt Kennwort und Adresse von transfer_note für die Anzeige TRANSFER ab und leert ihren Zustand; rechnet nur im eigenen RAM.'),
            ('menu_arm','menu_arm_end','Das Menü prüft Panel, EXIT und Panel-Update, bevor es seinen Zustand initialisiert und sich scharf schaltet.'),
            ('menu_arm_load','menu_arm_load_end','Schaltet das Menü scharf und liest die Einstellungen genau einmal.'),
            ('menu_settings_load','menu_settings_end','Die Einstellungsdatei wird vor den Plugins gelesen; fehlt sie oder ist sie beschädigt, gelten die Voreinstellungen.'),
            ('objects_row','objects_end','Nach den Einstellungen prüft der Objektbaum jeden gespeicherten Wert gegen seinen Bereich und klemmt oder setzt ihn zurück (Tabelle, Zähler).'),
            ('blechy_boot','blechy_boot_end','Blechy, die eingebaute App, wird vor dem Kartenlader geladen, startet und schaltet die Laufzeit scharf, auch ohne Karte; mit EXIT beim Einschalten ist das Menü unscharf und die Funktion kehrt sofort zurück.'),
            ('menu_needs_confirm','menu_confirm','Der Kartenlader fragt für jedes geladene Plugin, ob es erst auf eine Zustimmung wartet; ohne Plugins läuft das nicht.'),
            ('menu_recount','menu_recount_end','Nach dem Laden zählt das Menü die Plugins und stellt die Seitenzahl ein.'),
            ('led_meter_hook','look_hooks_end','Die Haken der Anpassung (untere LEDs, Hintergrundlicht, Software-PWM, Display umkehren, Senden der Pegel-LEDs nur bei Änderung) geben die Firmware sofort zurück, wenn das Menü nicht scharf ist oder die Firmware das Licht für Power Save dimmt.'),
            ('shortcut_input','shortcut_tick','Die EXIT-Shortcuts, KEY PADS und FILTER TOGGLE im Eingangsfilter: prüfen Panel und EXIT beim Einschalten, merken sich EXIT und SHIFT und lassen jede Meldung durch, solange weder EXIT noch KEYBOARD (KEY PADS an) auf dem Hauptbildschirm gehalten wird; ein Pad, dessen Anschlag KEY PADS nahm, behält auch sein Loslassen.'),
            ('pv_where','preview_input_end','Das Vorhören von IMPORT SAMPLE im Eingangsfilter: mit scharfem Menü liest es jede Panel-Meldung schon vor dem Hauptbildschirm; außerhalb des Dateibrowsers von IMPORT SAMPLE lässt es sie nach dem Blick auf den Bildschirm durch.'),
            ('rs_input','rs_input_end','RESAMPLING im Eingangsfilter: jede Panel-Meldung geht an ihm vorbei; vor dem Hauptbildschirm ist es nicht bereit und lässt jede Meldung nach dem Blick auf Klasse, Taste und seinen Zustand durch.'),
            ('preview_command','pvc_idle_end','Der Befehlsrahmen von IMPORT SAMPLE (hinter jeder Runde des Befehlsverteilers): ohne Vorhören gibt er nach dem Blick auf seinen Zustand sofort zurück.'),
            ('pvc_pool','pvc_pool_end','Literale des Befehlsrahmens von IMPORT SAMPLE; der erste, der Zustand des Vorhörens, wird beim Start gelesen.'),
            ('kp_input','kp_tick','KEY PADS und FILTER TOGGLE im Eingangsfilter: mit scharfem Menü liest es jede Panel-Meldung schon vor dem Hauptbildschirm und lässt sie durch, solange KEYBOARD nicht gehalten wird; eine Filtertaste geht immer durch, FILTER TOGGLE merkt sich nur, ob SHIFT dabei gehalten war.'),
            ('shortcut_pool','shortcut_end','Literale der EXIT-Shortcuts, von KEY PADS und FILTER TOGGLE.'),
            ('egg_sample_load','egg_sample_boot_end','Der Kartenhaken ruft egg_sample_boot direkt nach e2sSample.all: es prüft Panel, EXIT und das Global-Byte des Eis; erst wenn das Ei freigeschaltet ist, springt egg_sample_load in den Lader des Patches egg-sample, der BLECH bei jedem Start auf Sample 500 legt.'),
            ('paint_boot','paint_frame','Der Kartenhaken ruft paint_boot nach egg_sample_boot: es prüft Panel, EXIT, den Patch egg-sample, ob auf Sample 499 schon ein Sample liegt oder in e2sSample.all steht, und den freien DSP-Speicher; dann legt es DRAWN WAVE (1024 Byte, still) mit dem Import der Firmware auf 499. Die Welle rechnet erst paint_frame nach dem Hauptbildschirm.'),
            ('paint_pool','paint_end','Literale von DRAW WAVE und der Datensatz von DRAWN WAVE, die paint_boot beim Start liest.'),
            ('paint_input','paint_input_end','Der Haken im Eingangsfilter gibt jede Panel-Meldung an die Firmware weiter, die kein Druck auf das Touchpad bei geladener DRAWN WAVE ist; ohne DRAW WAVE (blau) jede.'),
            ('pi_pass','paint_line','Rückgabe des Eingangsfilters von DRAW WAVE: die Meldung geht an die Firmware.'),
            ('bootmenu_start','bootmenu_end','Das Boot-Menü: vor dem Sample-Lader (auf der blauen im Kartenhaken vor der Ordnerübernahme) prüft es Panel und die Tasten beim Einschalten; nur mit MENU allein liest es den Ordner KORG/blechtribe/System und wartet auf Tasten (Eingangsfilter und Rahmenhaken lesen seinen Schalter). Ohne MENU kehrt es sofort zurück, schreibt nie den Flash.'),
            ('migrate_start','migrate_end','Die Übernahme des alten Kartenordners: vor dem Sample-Lader prüft sie Panel und EXIT und die Ordner der Karte; nur wenn blechtribe keine e2sSample.all hat, aber ein hacktribe- oder electribe-sampler-Ordner, fragt sie auf dem Display (Eingangsfilter und Rahmenhaken lesen ihren Schalter) und kopiert auf MENU; nach dem Lader fragt sie so nach der Pattern-Sicherung (auf der blauen: blechtribe keine .e2allpat, aber KORG/electribe). Fehlende Unterordner von KORG/blechtribe legt sie auf der blauen hier an, auf der roten im ersten Rahmen auf dem Hauptbildschirm, in dem kein Schritt des Sample Swap die Karte hält.'),
            ('script_popup_input','script_popup_frame','Der Popup-Haken im Eingangsfilter: jede Panel-Meldung geht an ihm vorbei; er liest nur das Tastenereignis und kehrt ohne gehaltenes EXIT oder ohne offenes Popup sofort zurück.'),
            ('remap_input','events_post','Die Tastenumleitung (korg.input.remap) im Eingangsfilter: jede Panel-Meldung geht an ihr vorbei; sie liest ihren Zustand im Arbeitsbereich der Karte und die Liste der Plugins und ändert höchstens den Tastencode einer Tastenmeldung, wenn ein laufendes Plugin eine Umleitung gesetzt hat.'),
            ('load_idle_hook','load_meter_frame','Die zwei Haken der Lastanzeige (Leerlaufschleife vor wfi, IRQ-Eingang) laufen vom ersten IRQ an: sie merken sich nur Timer3 und zählen den Schlaf, gezeichnet wird erst im Rahmenhaken mit dem Schalter.'),
            ('audio_command_hook','audio_columns','Der Haken an CommandTask ruft erst den ursprünglichen Befehlshandler und dann den Dienst von korg.audio; ohne Anfrage eines Plugins kehrt der Dienst ohne Firmware-Aufruf zurück.'),
            ('menu_event_right','menu_hooks_end','Rücksprünge der Menüstellen: Nachbarn im Ring, Spitzenebene, WRITE, Seitenzähler und der Bildschirmwechsel (AUTO SAVE) laufen schon vor dem Hauptbildschirm vorbei und lassen die Firmware ohne scharfes Menü unverändert.'),
            ('card_widget','card_frame','Der Bildschirmwechsel setzt mit scharfem Menü schon beim ersten Wechsel zum Hauptbildschirm den Platz des Kartensymbols (BATTERY %): er sucht Korgs Widget, setzt x und dessen Neuzeichnen-Byte und leert die alten Spalten; ohne scharfes Menü kehrt er sofort zurück.'),
            ('battery_model','battery_put','Der Platz des Kartensymbols fragt beim ersten Wechsel zum Hauptbildschirm, ob die Akku-Zahl gezeigt wird: liest nur Menü-Schalter, Stromquelle, BATTERY TYPE und Korgs Schwellentabelle, prüft jeden Zeiger und schreibt nichts.'),
            ('batt_put_pool','card_widget','Literale der Akku-Abfrage, die der Bildschirmwechsel beim Start liest.'),
            ('se_has_sample','se_has_end','Der Test "liegt ein Sample im Platz" (0xC007DEAC) läuft schon beim Laden der Samples: für 499 prüft er, ob dort das Sample des Eies liegt, für 498, ob dort DRAWN WAVE liegt, sonst führt er den verdrängten Befehl aus.'),
            ('se_stored_hook','se_stored_end','Die Firmware legt schon beim Laden der Samples je Platz die gespeicherten Werte ab (0xC004CC50): der Haken führt den verdrängten Befehl aus und schreibt Kategorie und Byte 15 der Spieltabelle in die zwei freien Byte des Eintrags.'),
            ('lang_arm','lang_end','menu_arm_load ruft lang_arm: es liest den Kopf von lang-de und setzt LANG_TEXTS auf die deutsche oder die englische Tabelle, die das Menü ab dann liest.'),
            ('card_frame_out','batt_percent_glyph','Literale des Kartensymbol-Platzes, die der Bildschirmwechsel beim Start liest.'),
            ('ua_start','ua_end','USB AUDIO: der 2-ms-Tick von PeriodicTask und der USB-Treiber laufen ab dem Einschalten durch die Haken; ohne die Einstellung (oder mit EXIT) geben sie nach dem Blick auf UA_ON sofort zurück, mit ihr meldet ua_start das Gerät einmal neu an und sendet, sobald ein Rechner den Ton liest.'),
            ('card_call','card_call_end','Jeder FatFs-Aufruf der Laufzeit geht über card_call, auch die beim Start (Boot-Menü, Einstellungen, Plugins, Pattern-Sicherung): vor dem Scheduler ruft es die Funktion direkt; danach setzt es eine Marke in den Bildschirmwörtern des Sample Swap und wartet höchstens, solange eine Swap-Runde die Karte hat (auf der blauen nur der Sprung).'),
            ('card_drv_rw','card_drv_end','Korgs Lesen, Schreiben und Karteninit verzweigen in die Treibersperre, auch beim Start: ein Task zur Zeit gibt dem Kartentreiber eine Anfrage, vor dem Scheduler und mit gesperrten Interrupts läuft der Aufruf durch. Ist die Karte länger beschäftigt, schläft der Treiber je Runde 1 ms.'),
            ('usb_clock_hook','usb_clock_end','Die MIDI-Clock des Timer-Interrupts für USB geht durch usb_clock_hook, auch im Start: ohne laufende USB-Antwort springt es direkt in die verdrängte Funktion.'),
        ]:
            if start in self.symbols and end in self.symbols:
                spans.append((self.symbols[start],self.symbols[end],why))
        if any(address==DSP_LIMIT_AT for address,_,_ in self.profile.words):
            spans.append((DSP_LIMIT_AT,DSP_LIMIT_AT+4,'Korgs Grenze des DSP-Speichers, um den festen Platz von DRAWN WAVE gesenkt: der Lader von e2sSample.all fragt beim Start den freien Speicher (0xC004E218), der sie liest.'))
        menu_hooks=[dict(site=f'{address:#010X}'.replace('0X','0x'),kind='instruction',chain=chain,position='before',swallow=swallow)
            for address,chain,swallow in [
            (0xC006E8D8,'menu-top-level',False),(0xC006F094,'menu-write',True),(0xC008A83C,'menu-counter',False),(0xC008A8A8,'menu-counter',False),
            (0xC0064430,'menu-ring',False),(0xC0067754,'menu-ring',False),(0xC0067720,'menu-ring',False),(0xC0065B8C,'menu-ring',False),
            (0xC0065B20,'menu-ring',False),(0xC006BCAC,'menu-ring',False),(0xC005AD44,'note-on',False),
            (0xC0064C20,'global-screen',False),(0xC0064C28,'global-screen',False),(0xC00623C0,'data-util-screen',False),(0xC0062448,'data-util-screen',False),
            (0xC0061F2C,'data-util-screen',False),(0xC00624F4,'data-util-screen',False),(0xC0062518,'data-util-screen',False),
            (0xC0069BB8,'sample-edit-screen',False),(0xC0069C88,'sample-edit-screen',False)]]
        menu_hooks+=[dict(site='0xC0088284',kind='instruction',chain='led-meter',position='before',swallow=True)]
        menu_hooks+=[dict(site='0xC0087608',kind='instruction',chain='led-send',position='before',swallow=True)]
        menu_hooks+=[dict(site=f'0x{address:08X}',kind='instruction',chain='backlight',position='before',swallow=False)
            for address in (0xC0016C98,0xC0016CE0,0xC0016D28,0xC00289F4)]
        menu_hooks+=[dict(site='0xC00161A4',kind='instruction',chain='lcd-invert',position='before',swallow=False)]
        menu_hooks+=[dict(site='0xC0083D7C',kind='instruction',chain='screen-switch',position='before',swallow=False)]
        menu_hooks+=[dict(site='0xC006E664',kind='instruction',chain='menu-ring',position='replace',swallow=False),
            dict(site='0xC006E68C',kind='literal',chain='menu-ring',position='replace',swallow=False)]
        menu_hooks+=[dict(site='0xC0038D34',kind='instruction',chain='start',position='before',swallow=False)]
        menu_hooks+=[dict(site='0xC00289D8',kind='instruction',chain='start',position='before',swallow=False)]
        menu_hooks+=[dict(site='0xC0098604',kind='instruction',chain='part-note',position='before',swallow=False)]
        load_bar='load-bar-synth' if self.profile.build == 'synth' else 'load-bar'
        return dict(format='gelumpe-patch',version=1,id='script-runtime',
            name='Plugin-Laufzeit mit Eingangsfilter und Rahmenhaken',builds=[self.profile.build],changes=changes,
            startPhase=[dict(file=start-RAM_BASE+0x100,length=end-start,why=why) for start,end,why in spans],
            ram=self.ram_areas(),shares=[share(self.symbols['PS_SETTING'],4,'pattern-switch',
                'the pattern switch setting word the BLECH menu writes, in the state of the pattern switch','tools/patch/script_menu.s:PS_SETTING'),
                share(self.symbols['HW_PS_STATE']+4,8,'pattern-switch',
                'read only: the confirmed flag and number of the pattern switch, which korg.nextPattern reads','tools/patch/script_hw.s:HW_PS_STATE'),
                share(rec_chain.MARKS_AT,rec_chain.MARKS_SIZE,'pattern-switch',
                'read only: which patterns are newer in RAM than in the flash after a chain recording','tools/patch/rec_chain.py:MARKS_AT'),
                share(self.symbols['TM_SETTING'],4,'tap-motion',
                'the TAP motion setting word the BLECH menu writes, in the state of the TAP motion patch','tools/patch/script_menu.s:TM_SETTING'),
                share(self.symbols['NA_SETTING'],4,'note-assistant',
                'the note assistant setting word the BLECH menu writes, in the state of the note assistant','tools/patch/script_menu.s:NA_SETTING'),
                share(self.symbols['TS_SETTING'],4,'touch-sync',
                'the TOUCH BPM SYNC setting word the BLECH menu writes, in the state of the patch touch-sync','tools/patch/script_menu.s:TS_SETTING'),
                share(self.symbols['OFF_ACTIVE'],8,'power-off',
                "whether the power-off draws, and whether the user's power-off animation is in RAM",'tools/patch/script_poweroff.s:OFF_FILE'),
                share(self.symbols['OFF_SLOT'],self.symbols['OFF_SLOT_BYTES'],load_bar,
                "the user's power-off animation, read once the loading animation is over",'tools/patch/script_poweroff.s:OFF_SLOT'),
                share(self.symbols['OFF_LOADING'],4,load_bar,
                'read only: whether the loading animation still plays','tools/patch/script_poweroff.s:OFF_LOADING'),
                *([share(BOOTMENU_HIGH,BOOTMENU_HIGH_END-BOOTMENU_HIGH,'sample-swap',
                'the boot menu (MENU held at power-on): folder objects, names, the firmware file and the start code, used only before e2sSample.all loads','tools/patch/script_bootmenu.s:BM_HIGH'),
                share(BOOTBLUE,BOOTBLUE_END-BOOTBLUE,'sample-swap',
                'the boot menu starting a blue firmware file: the read of its flash driver and its sounds (PCM.VSB), used only before e2sSample.all loads; the blue then runs on them','tools/patch/script_bootblue.s:BB_CODE'),
                share(build_mode.BLOCK,build_mode.BLOCK_BYTES,'build-mode',
                'Build Mode: its state, the steps and options, the order to the sample swap','tools/patch/script_build.s:build_frame')]
                  if self.profile.build != 'synth' else [])],
            hooks=self.profile.hooks([dict(site='0xC002837C',kind='instruction',chain=['key-dispatch','pattern-set'],
                position='before',swallow=True),dict(site='0xC00836FC',kind='instruction',
                chain='frame',position='after',swallow=False),dict(site='0xC0038D68',kind='instruction',
                chain='start',position='before',swallow=False),dict(site='0xC004C1B4',kind='instruction',
                chain='save',position='before',swallow=False),dict(site='0xC004C28C',kind='instruction',
                chain='pattern-write',position='before',swallow=self.profile.build != 'synth'),dict(site='0xC002B2D8',kind='instruction',
                chain='midi-in',position='before',swallow=True),dict(site='0xC002A628',kind='call',
                chain='command-task',position='after',swallow=False)]+menu_hooks))

    def ram_areas(self):
        layout=self.layout
        return [area(layout['runtime'],layout['runtimeSize'],'runtime: control block, stacks, ring, LED, display buffer, knobs, app table (RT_* layout)','tools/patch/script_hooks.py:RUNTIME'),
            area(MENU_MORE,MENU_STATE-MENU_MORE,'more state of the BLECH menu: intensity, save light, meter and overlap colours, the power save tables of the backlight, byte 7 of a version 4 settings file; the last bytes are the EXIT shortcuts (EXIT held, save and reset asked for); on the synth the [User] numbers of IMPORT SAMPLE and SAMPLE EDIT too','tools/patch/script_menu.s:MX_INTENS'),
            area(MENU_STATE,0x200,'state of the BLECH menu','tools/patch/script_hooks.py:MENU_STATE'),
            area(layout['pool'],layout['poolEnd']-layout['pool'],'plugin pool, SCRIPT_POOL_BYTES','tools/patch/script_hooks.py:POOL'),
            area(layout['card'],layout['input']-layout['card'],'work area of the card loader: file object, state, plugin list of the import page, the key commands of KORG.press, the record of korg.remapKey and the word korg.seq marks a written frame with','tools/patch/script_hooks.py:CARD'),
            area(layout['input'],END-layout['input'],'block buffer for file reads, the two store images lie in it','tools/patch/script_hooks.py:INPUT'),
            area(layout['codeEnd'],LANG-layout['codeEnd'],'the rest of the code area, kept free for the code of the plugin API to grow into','tools/patch/script_hooks.py:LANG'),
            area(layout['code2End'],MORE4_END-layout['code2End'],'the rest of the second code area, kept free for the code of the plugin API to grow into','tools/patch/script_hooks.py:MORE4_END'),
            area(AUDIO_SERVICE,AUDIO_SERVICE_END-AUDIO_SERVICE,'korg.audio.capture, spectrum, frequency and wave: the heap context of the capture service (103424 bytes, taken on the first request and kept until power-off), the source asked for, the tick of the last call and the last status','tools/patch/script_audio_service.s:AU_REQUEST'),
            area(MENU_ITEMS,MENU_ITEMS_END-MENU_ITEMS,'pages of the plugins in the BLECH menu, 12 entries of 40 bytes','tools/patch/script_hooks.py:MENU_ITEMS'),
            area(TOUCH_LOCK_Y,TOUCH_LOCK_Y_END-TOUCH_LOCK_Y,'korg.touchLockY: the Y the input filter writes into touch messages, the plugin that locks it and the checksum of its block','tools/patch/script_hw.s:TL_RAW'),
            area(DATA_FILE,DATA_FILE_END-DATA_FILE,'korg.file.read and korg.file.write: the heap block that holds one data file of one plugin, its size, the flag of a write that waits for the card and the frame of the last write','tools/patch/script_data.s:DF_BLOCK'),
            area(METER_SENT,METER_SENT_END-METER_SENT,'the meter LEDs: per LED the brightness and mode last sent to the panel, so the LED manager sends only a change','tools/patch/script_menu.s:meter_dedupe_hook'),
            area(LOAD_METER,LOAD_METER_END-LOAD_METER,'LOAD METER: the stamp of the idle loop, the sum of sleep, the frame\'s reading, the value shown and the armed word','tools/patch/script_load_meter.s:LM_STAMP'),
            area(IDLE,IDLE_END-IDLE,'IDLE POWER SAVE: the tick of the last touch, the stage shown, the percent the LEDs keep, a plugin\'s backlight held, the keys and pads whose release is swallowed or that are down, the knobs\' last values','tools/patch/script_idle.s:IS_LAST'),
            area(GLIDE,GLIDE_END-GLIDE,'BPM GLIDE: the transport, pattern and step of the last frame, the switches, the chain and the confirmed pattern the tempo glides to','tools/patch/script_glide.s:GL_INIT'),
            area(MEDIA_LIST,MEDIA_END-MEDIA_LIST,'korg.file.count, name and picture: the list of the start images and of the loading animations in Media/ (64 entries of 32 bytes each), the picture being built, the buffers of the two readers of a .blla, the counts and the header of the checked .blla','tools/patch/script_media.s:MS_COUNT'),
            area(CARD_CLOCK,CARD_CLOCK_END-CARD_CLOCK,'the card time left out of the frame budget in this frame (CARD_READS in data/script/contract.mjs)','tools/patch/script_media.s:card_timed'),
            area(BATT,BATT_END-BATT,'BATTERY %: the smoothed battery reading, the tick of its last step, the percent shown and the percent drawn, whether a reading is held, the card symbol\'s columns and card flag as last drawn on the main screen','tools/patch/script_battery.s:BP_AVG'),
            area(USB_AUDIO,USB_AUDIO_END-USB_AUDIO,'USB AUDIO: whether interface 1 is there, the setting, the frames made, sent and left out, the configuration descriptor as sent, the task that reads the sound from the DSP','tools/patch/script_usb_audio.s:UA_ON'),
            area(UL_RING,UL_RING_BYTES,'USB AUDIO: the frames read from the DSP, on their way to the computer','tools/patch/script_hooks.py:UL_RING'),
            area(layout['code3End'],USB_CODE_END-layout['code3End'],'the rest of the third code area, kept free for USB AUDIO to grow into','tools/patch/script_hooks.py:USB_CODE_END'),
            area(LANG_TEXTS,LANG_TEXTS_END-LANG_TEXTS,'the text table of the BLECH menu: the English one of the runtime or the German one of lang-de','tools/patch/lang_texts.py:lang_arm'),
            *([area(DECLICK,DECLICK_END-DECLICK,'DECLICK: the next play table row to look at, the milliseconds "saved" of SAMPLE EDIT\'s pages started at, 64 entries of a sample\'s points and the points it plays at, the window of the sample read from the DSP','tools/patch/script_sample_edit.s:DC_ENTRIES')]
              if self.profile.build != 'synth' else []),
            *([area(LANG_TEXTS_END,DUG_STATE-LANG_TEXTS_END,'the sample edit state the synth does not have, kept free as a reserve','tools/patch/script_hooks.py:LANG_TEXTS_END')]
              if self.profile.build == 'synth' else []),
            area(DUG_STATE,DUG_STATE_END-DUG_STATE,'DATA UTILITY: active group, last entry, five group cursors and available entries','tools/patch/script_du_groups.s:DUG_ACTIVE'),
            *([area(PREVIEW,PREVIEW_END-PREVIEW,'IMPORT SAMPLE pad preview: its state, the WAV asked for, the slot it loaded into, the pad mode and part selected before, the pads held, the WAV\'s path','tools/patch/script_preview.s:PV_STATE')]
              if self.profile.build != 'synth' else
              [area(PREVIEW,PREVIEW_END-PREVIEW,'RESAMPLING in the slot of the IMPORT SAMPLE pad preview: whether it is there, the request of the input, the step, the [User] number, the key held, the view, the frames drawn, the bytes of the take and the DSP\'s control line','tools/patch/script_resample.s:RS_STATE')]),
            *([area(PAINT,PAINT_END-PAINT,'DRAW WAVE: its state, the touch that paints, the DSP address of its wave, the points last drawn, the coefficients, the PCM of the wave and the state of its random waves','tools/patch/script_paint_render.s:PO_STATE'),
               area(PAINT_END,USB_REPLY-PAINT_END,'the second code area of the runtime, empty since its code moved to MORE3_START, kept free as a reserve','tools/patch/script_hooks.py:PAINT_END'),
               area(layout['buildEnd'],build_mode.CODE_END-layout['buildEnd'],'the rest of the code area of Build Mode, kept free for it to grow into','tools/patch/build_mode.py:CODE_END')]
              if self.profile.build != 'synth' else
              [area(PREVIEW_END,USB_REPLY-PREVIEW_END,'the second code area of the runtime, empty since its code moved to MORE3_START, kept free as a reserve','tools/patch/script_hooks.py:PREVIEW_END')]),
            area(WRITE_CLOCK,WRITE_CLOCK_END-WRITE_CLOCK,'the firmware write time left out of the frame budget in this frame (FIRMWARE_WRITES in data/script/contract.mjs)','tools/patch/script_media.s:write_timed'),
            area(USB_REPLY,USB_REPLY_END-USB_REPLY,'a SysEx reply over USB: the ring it goes into, the count and the short MIDI messages that wait for its end','tools/patch/script_usb_reply.s:UR_SENDING'),
            area(CARD_LOCK,CARD_LOCK_END-CARD_LOCK,'the card driver lock: the task that is in Korg\'s card driver (read, write or card init), and a word kept free','tools/patch/script_card_lock.s:CARD_LOCK'),
            area(self.symbols['IFX_QUIET'],self.symbols['IQ_BYTES'],'IFX sleep: note timestamps, pattern, sleep mask and host read buffer','tools/patch/script_ifx_quiet.s:IQ_BYTES'),
            area(SETTINGS_RAM,SETTINGS_RAM_END-SETTINGS_RAM,'the two buffers of the settings file of the BLECH menu and its checksum list (allowed plugins, plugins switched off)','tools/patch/script_hooks.py:SETTINGS_RAM'),
            area(LIST_WORK,LIST_WORK_END-LIST_WORK,'work area of the list of MANAGE PLUGINS: folder object, file info, long name, path, the place of each listed file in the folder, the flag of more files than the list holds','tools/patch/script_menu.s:LIST_WORK'),
            area(KNOB_HOLD,KNOB_HOLD_END-KNOB_HOLD,'korg.knobHold: a bit per knob that reaches the firmware, folded from the plugins\' holds; the other two words are unused since API 19','tools/patch/script_hw.s:KH_FREE'),
            area(KEY_PASS,KEY_PASS_END-KEY_PASS,'korg.passKeys: a bit per key that reaches the firmware while an app is open, and a bit per key whose press did','tools/patch/script_hw.s:KP_PASS'),
            area(TOUCH_LOCK,TOUCH_LOCK_END-TOUCH_LOCK,'korg.touchLockX: the X the input filter writes into touch messages, the plugin that locks it and the checksum of its block','tools/patch/script_hw.s:TL_RAW'),
            area(KEY_HOLD,KEY_HOLD_END-KEY_HOLD,'korg.keyHold and korg.keyMask: a bit per key that reaches the firmware, folded from the plugins\' holds, a bit per key whose press was kept, a bit per MIDI message type that reaches the firmware (korg.midi.hold, script_midi.s:MIDI_FREE); the low byte of the last word counts the frames STOP is held (script_shortcuts.s:SH_STATE)','tools/patch/script_hw.s:KY_FREE'),
            area(PRESS_KEY,PRESS_KEY_END-PRESS_KEY,'korg.pressKey: a bit per key whose release goes to the firmware in the next frame','tools/patch/script_hw.s:PK_UP'),
            area(SIM_INPUT,SIM_INPUT_END-SIM_INPUT,'korg.keyDown, korg.padDown and korg.touch: a bit per key, the touchpad and a bit per pad a plugin holds down, the plugin that holds them and the checksum of its block','tools/patch/script_hw.s:SI_UP'),
            area(EGG_WORK,EGG_WORK_END-EGG_WORK,'the egg on the page VERSION: its state bytes, the milliseconds it started at, the blink step last sent, the menu screen object','tools/patch/script_egg.s:M_EGG')]+(
            [area(self.profile.actions['MG_WORK'],BOOTMENU_AT,'work area of the folder copy at the first start: state, file and folder objects, paths','tools/patch/script_migrate.s:MG_ACTIVE'),
             area(self.profile.actions['MG_WORK']+BOOTMENU_AT,0xF00-BOOTMENU_AT,'state of the boot menu (MENU held at power-on): active word, key, choice, count, phase, message, the buttons down','tools/patch/script_bootmenu.s:BM_AT')]
            if self.profile.actions.get('MG_WORK') else [])+(
            [area(BOOTMENU_HIGH,BOOTMENU_HIGH_END-BOOTMENU_HIGH,'the boot menu (MENU held at power-on): folder objects, names, the firmware file and the start code; the blue has no sample swap','tools/patch/script_bootmenu.s:BM_HIGH'),
             area(BOOTBLUE,BOOTBLUE_END-BOOTBLUE,'the sounds and the flash read of a blue that a red\'s boot menu started; free on a blue Electribe','tools/patch/script_bootblue.s:BB_CODE')]
            if self.profile.build == 'synth' else [])

    def menu_copy_changes(self):
        table_at,table_len,table_hash=self.profile.table
        vt_at,vt_len,vt_hash=self.profile.vtable
        ff=lambda n: hashlib.sha256(b'\xff'*n).hexdigest()
        over=[dict(at=at,bytes=struct.pack('<I',self.symbols[name]).hex()) for at,name in self.profile.vtable_over]
        return [dict(file=MENU_TABLE-RAM_BASE+0x100,copy=dict(file=table_at-RAM_BASE+0x100,length=table_len,expect=table_hash),expect=ff(table_len)),
            dict(file=MENU_TABLE+table_len-RAM_BASE+0x100,bytes=struct.pack('<I',self.symbols['menu_factory']).hex(),expect=ff(4)),
            dict(file=MENU_VTABLE-RAM_BASE+0x100,copy=dict(file=vt_at-RAM_BASE+0x100,length=vt_len,expect=vt_hash),over=over,expect=ff(vt_len))]

    def apply(self, image):
        output = bytearray(image)
        for address,expected in [(address,word) for address,word,_ in self.profile.sites]+[(address,old) for address,old,_ in self.profile.words]+list(self.profile.literals):
            offset=address-RAM_BASE+0x100
            if offset+4>len(output) or struct.unpack_from('<I',output,offset)[0]!=expected:
                raise ValueError(f'original hook instruction differs at {address:#x}')
        for start,end in [(MENU_TABLE,CODE_END),(MORE_START,MORE_END),(MORE2_START,MORE2_END),(MORE3_START,self.layout['codeEnd']),(MORE4_START,self.layout['code2End']),(USB_CODE,self.layout['code3End']),(RUNTIME,self.layout['runtimeEnd']),(self.layout['runtimeEnd'],FREED),(IQ_PAYLOAD_AT,IQ_PAYLOAD_END),(CARD,END),(BLECHY_BLOCK,BLECHY_BLOCK+len(self.sections[-1][1]))]+([(build_mode.CODE,self.layout['buildEnd'])] if 'buildEnd' in self.layout else []):
            offset=start-RAM_BASE+0x100
            if offset<0 or offset+end-start>len(output) or any(value!=255 for value in output[offset:offset+end-start]):
                raise ValueError(f'script area is not FF at {start:#x}')
        for address,data in self.sections:
            offset=address-RAM_BASE+0x100
            output[offset:offset+len(data)]=data
        for address,_,name in self.profile.sites:
            instruction=assemble(f'b {self.symbols[name]}',origin=address).bytes
            offset=address-RAM_BASE+0x100
            output[offset:offset+4]=instruction
        for address,_,new in self.profile.words:
            offset=address-RAM_BASE+0x100
            output[offset:offset+4]=struct.pack('<I',new)
        table_at,table_len,_=self.profile.table
        vt_at,vt_len,_=self.profile.vtable
        offset=MENU_TABLE-RAM_BASE+0x100
        output[offset:offset+table_len]=image[table_at-RAM_BASE+0x100:table_at-RAM_BASE+0x100+table_len]
        output[offset+table_len:offset+table_len+4]=struct.pack('<I',self.symbols['menu_factory'])
        vtable=bytearray(image[vt_at-RAM_BASE+0x100:vt_at-RAM_BASE+0x100+vt_len])
        for at,name in self.profile.vtable_over:
            vtable[at:at+4]=struct.pack('<I',self.symbols[name])
        offset=MENU_VTABLE-RAM_BASE+0x100
        output[offset:offset+vt_len]=vtable
        return bytes(output)

# The Global menu's setters, by the byte of the Global block they write: (Sampler = Hacktribe and red, synth). The object tree
# (script_objects.s) calls the one of a leaf with apply "setter" as (the Global object, the value, 1), as the menu does. Measured
# in docs/messungen/2026-11-03-live-schreibwege.md and listed per field in data/map/global.mjs (`live.setter`); a test holds the two equal.
GLOBAL_SETTERS = {
    16: (0xC00471B0, 0xC004147C), 17: (0xC00471C0, 0xC004148C), 18: (0xC00471F8, 0xC00414C4), 19: (0xC00475BC, 0xC0041888),
    20: (0xC0047230, 0xC00414FC), 27: (0xC00472D8, 0xC00415A4), 28: (0xC00472E8, 0xC00415B4), 29: (0xC0047380, 0xC004164C),
    30: (0xC0047584, 0xC0041850), 31: (0xC00475CC, 0xC0041898), 32: (0xC00472F8, 0xC00415C4), 33: (0xC0047308, 0xC00415D4),
    36: (0xC0047788, 0xC0041A54), 37: (0xC0047348, 0xC0041614), 38: (0xC004754C, 0xC0041818), 40: (0xC00473D4, 0xC00416A0),
    41: (0xC0047454, 0xC0041720), 42: (0xC004748C, 0xC0041758), 43: (0xC00474E0, 0xC00417AC),
}
OBJECT_BASE_GLOBAL = 3
# korg.system.device: 0 Hacktribe, 1 Korg's red Sampler, 2 Korg's blue Synth
BUILD_DEVICES = {'hacktribe': 0, 'stock': 1, 'synth': 2}
# The patch mfx-switch (tools/patch/mfx_switch.py, same addresses on every build): its entry block at CODE_AT (RECORD_ID, then a
# branch to its table load, then the default type), the table at RECBUF + 8 and its state words. test_script_hooks.py checks them.
MFX2_ENTRY, MFX2_RECORD_ID, MFX2_TABLE, MFX2_STATE = 0xC01A5000, int.from_bytes(b'MFX2', 'little'), 0xC01A5D08, 0xC01A5C00
MFX2_S_SCALE = 48                       # its state word S_SCALE
OBJECT_APPLY_SETTER = 3

def object_rows(constants, build='hacktribe'):
    """The rows of the object table in script_objects.s, from the OBJ_ constants the include carries (data/script/objects.mjs).
    A leaf on the Global settings with apply "setter" gets the setter of its byte on this build (the leaf's offset is the dump
    offset plus the word in front of the block), 0 when it has none."""
    count=int(re.search(r'^\.equ OBJ_COUNT, (\S+)',constants,re.M).group(1),0)
    value=lambda i,name: int(re.search(rf'^\.equ OBJ_{i}_{name}, (\S+)',constants,re.M).group(1),0)
    def setter(i):
        if value(i,'BASE')!=OBJECT_BASE_GLOBAL or value(i,'APPLY')!=OBJECT_APPLY_SETTER: return 0
        pair=GLOBAL_SETTERS.get(value(i,'OFFSET')-4)
        return pair[1 if build=='synth' else 0] if pair else 0
    row=lambda i: f'    .word OBJ_{i}_OFFSET, OBJ_{i}_MIN, OBJ_{i}_MAX, OBJ_{i}_FACTORY\n    .byte OBJ_{i}_BASE, OBJ_{i}_TYPE, OBJ_{i}_APPLY, OBJ_{i}_FLAGS\n    .word OBJ_{i}_MIRROR, {setter(i):#x}'
    return '\n'.join(row(i) for i in range(count))

# RESAMPLING (script_resample.s) names addresses of the synth itself: its HW_DSP_READ, user-samples' S_NEXT, and for the pads on a
# kept take the part objects (0xC0087B60), the part's oscillator setter and one-shot flag, the wave id and the DSP's oscillator block,
# and the synth's transport LEDs (0xC0079064, the Sampler's 0xC008939C has states 10 to 12 for sampling)
RESAMPLE_SYNTH = [0xC000FAB4, 0xC0133008, 0xC0087B60, 0xC0086EF8, 0xC0086F20, 0xC0086BD0, 0xC00828C4, 0xC0079064]

def build(include, glue=None, blechy=None, build='hacktribe'):
    profile = runtime_profile(build)
    block=blechy_block() if blechy is None else blechy
    if len(block)%4 or BLECHY_BLOCK+len(block)>BLECHY_BLOCK_END:
        raise ValueError('the block of Blechy does not fit its place in the image')
    vm=build_vm(include,origin=MORE3_START,glue=glue)
    origin=(MORE3_START+len(vm.bytes)+31)&~31
    constants=include.split('.align 4',1)[0]
    constants += '\n'+ '\n'.join(f'.equ {key}, {value}' for key,value in vm.symbols.items() if key.startswith('RT_'))
    constants += '\n'+ '\n'.join(f'.equ VM_{name.upper()}, {vm.symbols[name]}' for name in ['script_run_event','script_runtime_init','script_load_block','script_load_block_ex'])
    constants += f'\n.equ VM_CRC_UPDATE, {vm.symbols["crc_update"]}'
    constants += ''.join(f'\n.equ {name.upper()}, {vm.symbols[name]}' for name in ['script_font','script_error_names'])
    constants += f'\n.equ MENU_ITEMS, {MENU_ITEMS}\n.equ MENU_STATE, {MENU_STATE}\n.equ MENU_FILE_A, {SETTINGS_RAM}\n.equ MENU_FILE_B, {SETTINGS_RAM+0x120}\n.equ MENU_TRUST, {SETTINGS_RAM+0x240}\n.equ LIST_WORK, {LIST_WORK}\n.equ KNOB_HOLD, {KNOB_HOLD}\n.equ KEY_PASS, {KEY_PASS}\n.equ TOUCH_LOCK, {TOUCH_LOCK}\n.equ TOUCH_LOCK_Y, {TOUCH_LOCK_Y}\n.equ KEY_HOLD, {KEY_HOLD}\n.equ PRESS_KEY, {PRESS_KEY}\n.equ SIM_INPUT, {SIM_INPUT}\n.equ EGG_WORK, {EGG_WORK}\n.equ DATA_FILE, {DATA_FILE}\n.equ METER_SENT, {METER_SENT}\n.equ LOAD_METER, {LOAD_METER}\n.equ IDLE, {IDLE}\n.equ GLIDE, {GLIDE}\n.equ MEDIA_LIST, {MEDIA_LIST}\n.equ MEDIA_WORK, {MEDIA_WORK}\n.equ MEDIA_BUF, {MEDIA_BUF}\n.equ MEDIA_BUF_BYTES, {MEDIA_BUF_BYTES}\n.equ MEDIA_TBUF, {MEDIA_TBUF}\n.equ MEDIA_TBUF_BYTES, {MEDIA_TBUF_BYTES}\n.equ MEDIA_STATE, {MEDIA_STATE}\n.equ CARD_CLOCK, {CARD_CLOCK}\n.equ BATT, {BATT}\n.equ DECLICK, {DECLICK}\n.equ PREVIEW, {PREVIEW}\n.equ PAINT, {PAINT}\n.equ AUDIO_SERVICE, {AUDIO_SERVICE}\n.equ MENU_TABLE, {MENU_TABLE}\n.equ MENU_VTABLE, {MENU_VTABLE}\n.equ HOOK_RUNTIME, {RUNTIME}\n.equ HOOK_POOL, {POOL}\n.equ HOOK_CARD, {CARD}\n.equ HOOK_INPUT, {INPUT}\n.equ PANEL, 0xC033E6F8\n.equ SCREEN_MANAGER, 0xC03404C0\n.equ BLECHY_BLOCK, {BLECHY_BLOCK}\n.equ BLECHY_SIZE, {len(block)}\n'
    constants += f'\n.equ DUG_STATE, {DUG_STATE}\n.equ CARD_LOCK, {CARD_LOCK}\n.equ USB_REPLY, {USB_REPLY}\n.equ USB_AUDIO, {USB_AUDIO}\n.equ UL_RING, {UL_RING}\n.equ UR_MAX, {UR_MAX}\n.equ WRITE_CLOCK, {WRITE_CLOCK}\n'
    if build != 'synth':
        constants += '\n'+build_mode.constants()
    constants += f'\n.equ MENU_SCREEN, {profile.screen}\n.equ LANG, {LANG}\n.equ LANG_TEXTS, {LANG_TEXTS}\n'
    # korg.system.device and korg.system.limits.samples (data/script/objects.mjs, INFO): the build this runtime is made for
    constants += f'.equ MFX2_ENTRY, {MFX2_ENTRY:#x}\n.equ MFX2_RECORD_ID, {MFX2_RECORD_ID:#x}\n.equ MFX2_TABLE, {MFX2_TABLE:#x}\n.equ MFX2_STATE, {MFX2_STATE:#x}\n.equ MFX2_S_SCALE, {MFX2_S_SCALE}\n'
    constants += f'.equ BUILD_DEVICE, {BUILD_DEVICES[build]}\n.equ BUILD_SAMPLES, {0 if build == "synth" else 1000}\n'
    constants += f'.equ MENU_RING_FIRST, {profile.ring_first}\n.equ MENU_RING_TOTAL, {profile.ring_total}\n'
    files = ['script_hooks.s','script_card.s','script_builtin.s','script_menu.s','script_du_groups.s',
             'script_display.s','script_store.s','script_hw.s','script_events.s','script_app.s','script_shortcuts.s','script_remote.s','script_bootmenu.s','script_migrate.s','script_file.s','script_media.s','script_calibrate.s','script_egg.s','script_load_meter.s','script_idle.s','script_glide.s','script_battery.s','script_cut.s','script_transfer.s','script_poweroff.s']
    files += ['script_ifx_quiet.s', 'fx_card.s']
    if build != 'synth':
        files += ['script_sample.s','script_sample_edit.s','script_audio_service.s','script_patterns.s','script_egg_sample.s','script_preview.s','script_resample_none.s','script_ue_delete_none.s','script_paint_render.s','script_paint_osc.s','script_bootblue.s','script_pcm_export_none.s','script_card_error.s']
    else:
        files += ['script_sample_none.s','script_sample_edit_none.s','script_audio_service_none.s','script_egg_sample_none.s','script_preview_none.s','script_resample.s','script_ue_delete.s','script_paint_osc_none.s','script_bootblue_none.s','script_pcm_export.s','script_card_error_none.s','script_build_none.s']
    files += ['script_data.s','script_timer.s','script_motion.s','script_midi.s','script_card_lock.s','script_usb_reply.s']  # back in section 1: Hacktribe's groove table leaves section 2 only 0x3A00 bytes
    read = lambda names: '\n'.join(Path(__file__).with_name(name).read_text() for name in names)
    # What runs rarely or only on a call from a plugin goes into the second code section (MORE4_START); a file added to the first list grows MORE3
    code2_files = ['script_hsv.s','script_seq.s','script_init.s','script_objects.s','script_led.s','script_audio.s']
    code2_files.append('script_card_gate_none.s' if build == 'synth' else 'script_card_gate.s')
    code3_files = ['script_usb_audio.s','script_usb_sound.s',f'script_usb_sound_{"synth" if build == "synth" else "sampler"}.s']
    source = constants+'\n'+read(files)+f'\n.org {MORE4_START:#x}\n'+read(code2_files)
    if build != 'synth':
        source += '\n'+spectrum.source()+f'\n.org {build_mode.CODE:#x}\n'+read(['script_build.s','script_build_take.s','script_build_preset.s'])
    source += f'\n.org {USB_CODE:#x}\n'+read(code3_files)
    if build == 'synth':
        source = '\n'.join(line for line in source.splitlines() if not line.lstrip().startswith(';'))
        source = synthaddr.source(source, own=[(synthaddr.FREE_FROM,0xC0200000)], keep=[0xC07FFC00,0xC07FFFF8]+RESAMPLE_SYNTH)
    variant = 'synth' if build == 'synth' else 'sampler'
    source = source.replace('@DUG_SAMPLE@', '.byte 196,16,197,32,203,64,255' if build == 'synth' else '.byte 8,0,9,0,10,0,255')
    source = source.replace('@OBJECT_ROWS@', object_rows(constants, build))
    source = source.replace('@START_WRAPPER@', read([f'script_start_{variant}.s', 'script_boot_light.s']))
    source = source.replace('@MENU_TOPLEVEL@', Path(__file__).with_name(f'script_toplevel_{variant}.s').read_text())
    lang_labels = lang_texts.index(source, lang_texts.entries())
    source = lang_texts.rewrite(source, lang_labels) + lang_texts.runtime_source(lang_labels)
    actions = '\n'.join(f'.equ {name}, {value}' for name, value in profile.actions.items())
    hooks=assemble(actions+'\n'+source,origin=origin)
    linked_glue={**(glue or {}),'API_KORG_LED':hooks.symbols['script_led_glue'],'API_KORG_MILLIS':hooks.symbols['script_clock_millis_glue'],**{f'API_KORG_{name}':hooks.symbols[f'script_{name.lower()}_glue'] for name in ['PLAY','STOP','PATTERN','TEMPO','PART','MUTE','BACKLIGHT']},'API_KORG_LED_HOLD':hooks.symbols['script_led_hold_glue'],'API_KORG_PAD_HOLD':hooks.symbols['script_pad_hold_glue'],'API_KORG_KNOB_HOLD':hooks.symbols['script_knob_hold_glue'],'API_KORG_KNOB':hooks.symbols['script_knob_glue'],'API_KORG_PASS_KEYS':hooks.symbols['script_pass_keys_glue'],'API_KORG_TOUCH_LOCK_X':hooks.symbols['script_touch_lock_x_glue'],'API_KORG_TOUCH_LOCK_Y':hooks.symbols['script_touch_lock_y_glue'],'API_KORG_KEY_HOLD':hooks.symbols['script_key_hold_glue'],'API_KORG_KEY_MASK':hooks.symbols['script_key_mask_glue'],'API_KORG_PRESS_KEY':hooks.symbols['script_press_key_glue'],**{f'API_KORG_{name}':hooks.symbols[f'script_{name.lower()}_glue'] for name in ['KEY_DOWN','KEY_UP','PAD_DOWN','PAD_UP','ENCODER','TOUCH']},'API_KORG_READ_PATTERN_BYTES':hooks.symbols['script_read_pattern_bytes_glue'],'API_KORG_MENU_ADD':hooks.symbols['script_menu_add_glue'],'API_KORG_APP':hooks.symbols['script_app_glue'],'API_KORG_FILE_FRAME':hooks.symbols['script_file_frame_timed'],**{f'API_KORG_FILE_{name}':hooks.symbols[f'script_file_{name.lower()}_timed'] for name in ['COUNT','NAME','PICTURE']},'API_KORG_GET':hooks.symbols['script_object_get_glue'],'API_KORG_SET':hooks.symbols['script_object_set_glue'],**{f'API_KORG_{name}':hooks.symbols[f'script_timer_{name.lower()}_glue'] for name in ['AFTER','EVERY','AFTER_STEPS','CANCEL']},**{f'API_KORG_READ_{name}':hooks.symbols[f'script_read_{name.lower()}_glue'] for name in ['TRANSPORT','TEMPO','PATTERN','PART','STEP','MUTE','KNOB']},'API_KORG_READ_CHAIN_MODE':hooks.symbols['script_read_chain_mode_glue'],'API_KORG_READ_VIEWED_PATTERN':hooks.symbols['script_read_viewed_pattern_glue'],'API_KORG_READ_NEXT_PATTERN':hooks.symbols['script_read_next_pattern_glue'],'API_KORG_READ_PATTERN_VALUE':hooks.symbols['script_read_pattern_value_glue'],'API_KORG_REMAP_KEY':hooks.symbols['script_remap_key_glue'],**{f'API_KORG_SEQ_{name}':hooks.symbols[f'script_seq_{name.lower()}_glue'] for name in ['SET_STEP','SET_GATE','CLEAR_PART','SET_PART_VALUE','WRITE_STEPS','SET_PATTERN_VALUE','GET_ON','GET_GATE','GET_NOTE','GET_VELOCITY']},**{f'API_KORG_STORE_{name}':hooks.symbols[f'script_store_{label}_glue'] for name,label in [('GET','get'),('SET','set'),('SAVE','save')]},**{f'API_KORG_DISPLAY_{name}':hooks.symbols[f'script_display_{label}_glue']
        for name,label in [('CLEAR','clear'),('TEXT','text'),('NUMBER','number'),('PIXEL','pixel'),('RECT','rect'),('CLEAR_RECT','clear_rect'),('TAKE','take'),('RELEASE','release'),('BITMAP','bitmap'),('TEXT_NUMBER','text_number'),('POPUPS','popups'),('CHARS','chars'),('POPUP_BEGIN','popup_begin'),('POPUP_TIMEOUT','popup_timeout'),('POPUP_SHOW','popup_show')]},'API_KORG_READ_POPUPS':hooks.symbols['script_read_popups_glue'],'API_KORG_READ_PATTERN_NAME':hooks.symbols['script_read_pattern_name_glue'],**{f'API_KORG_MOTION_{name}':hooks.symbols[f'script_motion_{name.lower()}_glue'] for name in ['LANE','DESTINATION','VALUE','SET_VALUE','CLEAR_LANE','CLEAR_PART','CLEAR_MFX','OUTPUT']},**{f'API_KORG_MIDI_{name}':hooks.symbols[f'script_midi_{name.lower()}_glue'] for name in ['CC','NOTE_ON','NOTE_OFF','PROGRAM','HOLD']},'API_KORG_AUDIO_LEVEL':hooks.symbols['script_audio_level_glue'],**{f'API_KORG_AUDIO_{name}':hooks.symbols[f'script_audio_{name.lower()}_glue'] for name in ['CAPTURE','SPECTRUM','WAVE','FREQUENCY']},'API_KORG_FILE_READ':hooks.symbols['script_file_read_timed'],'API_KORG_FILE_WRITE':hooks.symbols['script_file_write_timed'],'API_KORG_READ_SAMPLE_NAME':hooks.symbols['script_read_sample_name_glue'],'API_KORG_READ_SAMPLE_INFO':hooks.symbols['script_read_sample_info_glue'],'API_KORG_PATTERN_WRITE':hooks.symbols['script_pattern_write_glue'],'API_KORG_PART_COPY':hooks.symbols['script_part_copy_glue'],'API_KORG_READ_LED':hooks.symbols['script_read_led_glue']}
    vm=build_vm(include,origin=MORE3_START,glue=linked_glue,write_timed=hooks.symbols['write_timed'])
    runtime_end=RUNTIME+vm.symbols['SCRIPT_RUNTIME_SIZE']
    pool_end=POOL+vm.symbols['SCRIPT_POOL_BYTES']
    (first_at,first),(second_at,second),*build_sections,(third_at,third)=hooks.sections
    if first_at!=origin or origin+len(first)>LANG:
        raise ValueError(f'the code area runs over: {first_at:#x} + {len(first):#x} (limit {LANG:#x})')
    if second_at!=MORE4_START or second_at+len(second)>MORE4_END:
        raise ValueError(f'the second code area runs over: {second_at:#x} + {len(second):#x} (limit {MORE4_END:#x})')
    if third_at!=USB_CODE or third_at+len(third)>USB_CODE_END:
        raise ValueError(f'the third code area runs over: {third_at:#x} + {len(third):#x} (limit {USB_CODE_END:#x})')
    if [at for at,_ in build_sections]!=([] if build=='synth' else [build_mode.CODE]) or any(at+len(code)>build_mode.CODE_END for at,code in build_sections):
        raise ValueError(f'the code area of Build Mode runs over: {[(hex(at),hex(len(code))) for at,code in build_sections]} (limit {build_mode.CODE_END:#x})')
    if runtime_end>MENU_MORE or LANG_TEXTS_END>MORE_END or MENU_STATE+0x200>FREED or POOL<0xC0200000 or pool_end>POOL_END:
        raise ValueError(f'script code, runtime or pool exceeds its reserved area: runtime end {runtime_end:#x} (limit {MENU_MORE:#x}), pool end {pool_end:#x} (limit {POOL_END:#x})')
    s=hooks.symbols
    if s['SETTINGS_MAX']>0x120 or SETTINGS_RAM+0x240+4*s['MENU_MAX_TRUST']>SETTINGS_RAM_END:
        raise ValueError('the settings buffers or the checksum list run over their area')
    if s['STORE_IMAGE']+s['STORE_CAPACITY']>s['STORE_OTHER'] or s['STORE_OTHER']+s['STORE_CAPACITY']>END:
        raise ValueError('the store images run over the block buffer')
    if s['LIST_WORK_SIZE']>LIST_WORK_END-LIST_WORK or s['LIST_ORD']+s['LIST_MAX']>s['LIST_MORE']:
        raise ValueError('the work area of the plugin list runs over')
    if (s['LIST_TITLES']+s['LIST_MAX']*16>s['LIST_DESC']
            or s['LIST_DESC']+s['DESC_MAX_BYTES']+1>s['RM_MSG_AT'] or s['RM_INIT_AT']+4>s['RM_AT'] or s['RM_AT']+s['RM_SIZE']>s['RP_AT'] or s['RP_AT']+s['RP_SIZE']>s['SQ_AT'] or s['SQ_AT']+s['SQ_SIZE']>s.get('FX_STATE_AT',INPUT-CARD)):
        raise ValueError('the plugin list of the import page runs over the card work area')
    if s['UL_FRAMES']*4!=UL_RING_BYTES or USB_AUDIO+s['UL_END']>USB_AUDIO_END:
        raise ValueError('the state of USB AUDIO or its ring runs over')
    symbols={**vm.symbols,**hooks.symbols}
    layout=dict(code=MORE3_START,codeEnd=origin+len(first),code2=MORE4_START,code2End=second_at+len(second),code3=USB_CODE,code3End=third_at+len(third),runtime=RUNTIME,
        runtimeEnd=runtime_end,runtimeSize=vm.symbols['SCRIPT_RUNTIME_SIZE'],pool=POOL,poolEnd=pool_end,card=CARD,input=INPUT)
    if build_sections:
        layout['buildEnd']=build_sections[0][0]+len(build_sections[0][1])
    payload = ifx_quiet_dsp.payload(build)
    built=BuiltHooks(vm,vm.sections+hooks.sections+[(symbols['IQ_PAYLOAD'],payload),(BLECHY_BLOCK,block)],symbols,layout,profile,hooks)
    built.source=source
    built.lang_labels=lang_labels
    return built

def make_patch(image,include,glue=None,build_name='hacktribe'):
    built=build(include,glue=glue,build=build_name)
    return built.apply(image),built.manifest()
