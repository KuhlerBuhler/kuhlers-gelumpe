# SPDX-License-Identifier: GPL-2.0-only
"""The ESX-1 machine with the user's own firmware: skipped without ESX_FW_DIR (a folder with the .BFS,
.BSS and .BDS files), a failure with ESX_EMU_REQUIRED=1. Nothing of the firmware is compared or kept in the repository;
the cases that start the same way take the start from the boot cache (bootcache.py, $GELUMPE_CACHE_DIR, as
machine.py does: a new NAND at 2.5 s, the NAND of All Init at 0.8 s).

    ESX_FW_DIR=/path python -m unittest test_esx_firmware      (from tools/esx/emu)
"""
import contextlib
import io
import json
import os
import random
import struct
import sys
import tempfile
import unittest
from pathlib import Path

import bootcache
import cardstore
import fat12
import firmware
import machine
import runner
import sh3
import ssfdc
import startmodes

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "patch"))
import sh  # noqa: E402  (the assembler, for the stub below)

FOLDER = os.environ.get("ESX_FW_DIR")
REQUIRED = os.environ.get("ESX_EMU_REQUIRED") == "1"


def fw_or_skip(test):
    if not FOLDER:
        if REQUIRED:
            test.fail("ESX_EMU_REQUIRED=1 but no ESX_FW_DIR")
        test.skipTest("no ESX_FW_DIR")
    return firmware.Firmware.find(FOLDER)


def start_mode(fw, keys=(), straps=machine.STRAPS):
    m = machine.Machine(fw, keys=keys, straps=straps)
    m.add_exit(m.profile.after_mode)
    stop = m.run(1.0)
    assert stop == sh3.STOP_EXIT, sh3.STOP_NAMES[stop]
    return m.core.regs.r[0]


def press(m, key, hold=0.15, after=0.3):
    """Presses and releases one key."""
    t = m.time()
    machine.run_keys(m, hold + after, [(t, {key}), (t + hold, set())])


def no_clock(messages):
    """MIDI messages without the clock (F8), which the OS sends in between."""
    return [msg for msg in messages if msg != b"\xf8"]


def global_page(m, steps):
    """Opens the global menu and goes `steps` pages down (down arrow, Page vv); returns the display."""
    press(m, (11, 4))
    for _ in range(steps):
        press(m, (8, 4))
    return m.lcd.lines()


def card_menu(m):
    """GLOBAL, then SHIFT held and row 7, column 4: the OS's card menu; returns the display."""
    press(m, (11, 4))
    t = m.time()
    machine.run_keys(m, 0.7, [(t, {(0, 1)}), (t + 0.1, {(0, 1), (7, 4)}), (t + 0.25, {(0, 1)}), (t + 0.35, set())])
    return m.lcd.lines()


def cli(*argv):
    """machine.py's command line in this process: its exit code and its report."""
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        code = machine.main(list(argv))
    return code, json.loads(out.getvalue())


def startmodes_frames(screens):
    """The screens whose line 2 stood for a while, as the scroller shows them (one frame every 0.3 s)."""
    out = []
    for i, (t, a, b) in enumerate(screens):
        until = screens[i + 1][0] if i + 1 < len(screens) else t + 1
        if until - t >= 0.1 and (not out or out[-1][2] != b):
            out.append((t, a, b))
    return out


class Firmware(unittest.TestCase):
    def test_the_files_check_out(self):
        fw = fw_or_skip(self)
        self.assertEqual((fw.bfs.model, fw.bss.model), (firmware.MODEL_ESX1, firmware.MODEL_ESX1))
        self.assertEqual(len(fw.os_sectors()), 0x1000 * 512)
        if fw.bds:
            self.assertEqual(len(fw.dsp_sectors()), 0x780 * 512)


class Ecc(unittest.TestCase):
    def test_korgs_page_routine_agrees_with_ssfdc_ecc(self):
        """Korg's routine computes the two line parity bytes the other way round than they are stored. It runs
        as runner.py runs it, from the RAM parts the bootloader's own copy routine leaves."""
        fw = fw_or_skip(self)
        m = machine.Machine(fw)
        p = m.profile
        m.add_exit(p.after_mode)
        m.run(1.0)                                  # the bootloader has copied itself to RAM by now
        low = runner.ram_parts(fw, p)
        for ram, end, _ in p.copies:
            self.assertEqual(m.core.read(ram, end - ram), low[ram - runner.SDRAM:end - runner.SDRAM], f"0x{ram:08x}")
        rng = random.Random(5)
        for page in [bytes(256), b"\xff" * 256, bytes(range(256))] + [bytes(rng.randrange(256) for _ in range(256)) for _ in range(20)]:
            r = runner.Machine(low)
            r.call(p.site("ecc_page"), (runner.RESULT, runner.RESULT + 0x100), (runner.RESULT, runner.RESULT + 0x103), page)
            korg = r.read(runner.RESULT + 0x100, 3)
            self.assertEqual(bytes([korg[1], korg[0], korg[2]]), ssfdc.ecc(page))
            self.assertEqual(r.read(runner.RESULT, 256), page)


class Boot(unittest.TestCase):
    def test_start_modes_follow_the_keys(self):
        fw = fw_or_skip(self)
        self.assertEqual(start_mode(fw), 0, "no key: the normal start")
        self.assertEqual(start_mode(fw, keys={(0, 1), (9, 4)}), 11, "SHIFT + PartEdit: the flash version")
        self.assertEqual(start_mode(fw, keys={(8, 5), (8, 4)}), 17, "Page ^^ + Page vv: system update")
        self.assertEqual(start_mode(fw, straps=()), 18, "without the contact in row 6: a factory mode")

    def test_every_start_way_chooses_its_mode_and_none_faults(self):
        """startmodes.py over all ways, in this process (a process pool would start unittest again)."""
        fw = fw_or_skip(self)
        for way in startmodes.WAYS:
            r = startmodes.run_way(fw, None, way, 0.4)
            self.assertTrue(r["ok"], r)
            self.assertEqual(r["nand_writes"], 0, f"{r['name']}: nothing is written before a confirmation")

    def test_the_bootloader_loads_the_os_from_nand_and_the_os_shows_the_logo(self):
        fw = fw_or_skip(self)
        m = machine.Machine(fw)
        m.add_exit(m.profile.value("os_entry"))
        self.assertEqual(m.run(0.4), sh3.STOP_EXIT, "the bootloader jumps into the OS where its code says")
        m.clear_exits()
        stop = m.run_until(0.4)
        self.assertNotIn(stop, (sh3.STOP_FAULT, sh3.STOP_DOUBLE))
        self.assertEqual(m.core.regs.vbr, m.profile.os_base, "the OS runs: its vector base is set (it also calls bootloader code)")
        line1, _ = m.lcd.codes()
        self.assertEqual(line1[:4], bytes([10, 11, 12, 13]), "the logo: codes 10 to 13, custom characters 2 to 5")
        self.assertTrue(any(m.lcd.cgram[16:48]), "the OS defined them")
        self.assertEqual(m.unknown, {}, "no bus access left unserved")
        self.assertEqual(m.internal.log, [], "nothing written to the NAND")

    def test_the_os_loads_the_dsp_and_reaches_the_main_screen(self):
        """With an empty user area the OS runs its Recovery, loads the DSP program and shows pattern A.01. The start
        is done when the main loop begins (the profile's main_loop): at 2.24 s, and the main screen follows at once."""
        fw = fw_or_skip(self)
        m = machine.Machine(fw)
        m.add_exit(m.profile.site("recovery"))
        self.assertEqual(m.run(3.2), sh3.STOP_EXIT, "the start check leads to the Recovery")
        m.clear_exits()
        m.run_until(3.2)
        texts = {line for _, line, _ in m.screen_log}
        self.assertIn("Recovery", texts)
        self.assertEqual(m.lcd.lines(), ("--------", "A.01  "))
        self.assertEqual(m.asserts, [])
        self.assertTrue(m.booted)
        self.assertTrue(2237 <= m.boot_ms <= 2239, m.boot_ms)
        main = next(t for t, _, line in m.screen_log if line == "A.01  ")
        self.assertTrue(0 < main * 1000 - m.boot_ms < 1, "the main loop draws the main screen in its first pass")
        self.assertGreater(m.dsp_words, 0, "the DSP program went to the host port")
        self.assertGreater(m.dsp_frames, 0, "the DSP frame interrupt runs")
        self.assertGreater(len(m.internal.log), 0, "the Recovery wrote the user area")

    def test_a_dsp_that_reports_an_error_stops_the_loader_and_the_run(self):
        """The DSP loader waits for status bit 6 and stops for good when bit 2 is set as well (the profile's
        dsp_halt): the machine notes that as an assert and runs no further."""
        fw = fw_or_skip(self)

        class Failing(machine.Machine):
            def dsp(self, offset, value, write):
                return 0x0044 if offset == 2 and not write else super().dsp(offset, value, write)

        m = Failing(fw)
        self.assertEqual(m.run(3.0), sh3.STOP_EXIT)
        halt = m.profile.site("dsp_halt")
        self.assertEqual([(a["kind"], a["code"], a["pc"]) for a in m.asserts], [("halt", "dsp_halt", f"{halt:#010x}")])
        self.assertFalse(m.booted)
        at = m.time()
        m.run(0.1)
        self.assertEqual(m.time(), at, "nothing runs after the halt")

    def test_a_nand_without_patterns_gets_the_ones_of_all_init(self):
        """Also one that was started before: the Recovery writes no patterns. The OS then shows an empty pattern at its
        own values and not the erased sectors, which it reads as tempo 300 with ROLL (row 1, bit 6) on."""
        fw = fw_or_skip(self)
        def leds(m):
            m.leds()
            m.run(0.1)
            return m.leds()
        old, _ = bootcache.booted(fw, seconds=2.5)
        self.assertEqual(old.lcd.lines(), ("--------", "A.01  "))
        self.assertIn((1, 6), leds(old))
        before = bytes(old.internal.image.raw)
        made = machine.with_patterns(old.internal.image, fw)
        self.assertEqual(bytes(old.internal.image.raw), before, "the image given stays as it was")
        self.assertEqual(int.from_bytes(made.read(machine.PATTERN_SECTOR)[8:10], "big"), 120 * 128, "tempo 120")
        self.assertEqual(made.read(0, machine.PATTERN_SECTOR), old.internal.image.read(0, machine.PATTERN_SECTOR),
                         "OS, DSP program and globals")
        m = machine.Machine(fw, internal=made)
        m.run(1.0)
        self.assertTrue(730 <= m.boot_ms <= 750, f"no Recovery: {m.boot_ms}")
        self.assertEqual(m.lcd.lines(), ("        ", "A.01  "))
        self.assertNotIn((1, 6), leds(m))

    def test_all_init_writes_the_user_area_and_the_next_start_is_a_normal_one(self):
        """WRITE + SOLO at power on, confirmed with row 9 column 2 (0x0C0096CA): the OS writes the user area
        with its header (0x0C097550). Started again from that NAND, it checks the header (0x0C0A7510) and
        goes straight to the main screen: no Recovery, nothing written."""
        fw = fw_or_skip(self)
        m = machine.Machine(fw)
        schedule = [machine.parse_keys(s) for s in ("9,0+11,3@0", "@0.3", "9,2@0.5", "@0.8")]
        machine.run_keys(m, 5.2, schedule)
        self.assertIn("All Init", {line for _, line, _ in m.screen_log})
        self.assertEqual(m.lcd.lines()[1], "A.01  ")
        head = m.internal.image.read(0x3000)
        self.assertEqual((head[:4], head[7]), (b"KORG", firmware.MODEL_ESX1), "the user area has its header")
        kept = bytes(m.internal.image.raw)
        self.assertIs(machine.with_patterns(m.internal.image, fw), m.internal.image, "patterns that are there stay")
        self.assertEqual(bytes(m.internal.image.raw), kept)
        # with_patterns runs only the routine behind this and must make the same: all but the sum in the header, which
        # covers other memory too, and what the buffer still held behind each pattern (0x10B8 bytes in 16 sectors).
        def written(image):
            patterns = image.read(machine.PATTERN_SECTOR, 256 * 16)
            header = image.read(machine.SAMPLE_SECTOR)
            return ([patterns[k * 0x2000:][:0x10B8] for k in range(256)], header[:12] + header[16:],
                    image.read(0, machine.PATTERN_SECTOR), image.read(0x2800, 0x800), image.read(0x3001, 0xD000 - 1))
        made = machine.with_patterns(machine.Machine.internal_image(fw), fw)
        for name, ours, korgs in zip(("patterns", "header", "firmware", "songs", "samples"), written(made),
                                     written(m.internal.image)):
            self.assertTrue(ours == korgs, name)
        again = machine.Machine(fw, internal=ssfdc.Image.load(bytes(m.internal.image.raw)))
        again.add_exit(again.profile.site("recovery"))
        self.assertEqual(again.run(1.0), sh3.STOP_LIMIT, "no Recovery")
        again.clear_exits()
        self.assertNotIn("Recovery", {line for _, line, _ in again.screen_log})
        self.assertEqual(again.lcd.lines()[1], "A.01  ")
        self.assertEqual(again.internal.log, [], "a normal start writes nothing")
        self.assertTrue(730 <= again.boot_ms <= 750, again.boot_ms)
        # On the main screen the panel works: the LEDs at the pins are the OS's LED buffer (0x0C14F6F0),
        # GLOBAL (row 11, column 4) opens the global menu and lights its LED, and the MIDI clock goes out.
        # Each DSP frame the OS reads 402 words from the DSP by DMA and sends 1000 back (0x0C088478,
        # 0x0C08858C); a send that has not ended by the next frame counts in 0x0C0E0998.
        errors, words, frames = again.core.read(0x0C0E0998, 4), again.dsp_words, again.dsp_frames
        again.run(0.3)
        self.assertEqual(again.core.read(0x0C0E0998, 4), errors, "every transfer to the DSP ended within its frame")
        self.assertGreaterEqual(again.dsp_words - words, 1000 * (again.dsp_frames - frames - 1))
        buffer = again.core.read(0x0C14F6F0, machine.LED_ROWS)
        again.leds()
        again.run(0.1)
        self.assertEqual(again.leds(), {(r, b) for r in range(machine.LED_ROWS) for b in range(8) if buffer[r] >> b & 1})
        machine.run_keys(again, 0.6, [(again.time(), {(11, 4)}), (again.time() + 0.3, set())])
        self.assertEqual(again.lcd.lines()[0], "Metronom")
        self.assertIn((0, 2), again.leds())
        self.assertIn(b"\xf8", again.midi_out(), "MIDI clock")
        # A knob: group 2, channel 3 is knob 4 (table 0x0C0D0730); turned, the OS shows its parameter.
        t = again.time()
        machine.run_keys(again, 0.5, [], [(t, (2, 3), 0x3FF), (t + 0.2, (2, 3), 0)])
        self.assertEqual(again.lcd.lines(), ("Resonanc", "000   "))
        self.assertEqual(again.internal.image.read(machine.GLOBAL_SECTOR), machine.Machine.global_sector(fw),
                         "All Init leaves the global block alone")
        # MIDI in: Start and clock from outside do what PLAY (row 9, column 2) does, once Clock is Auto (the OS
        # default is Int): GLOBAL, three times the down arrow, the dial up twice, back with PATTERN.
        playing = {(5, 3), (6, 3), (7, 3)}
        for start in ("key", "midi"):
            m2, _ = bootcache.booted(fw, ssfdc.Image.load(bytes(m.internal.image.raw)), seconds=0.8)
            m2.run_until(1.0)
            if start == "midi":
                self.assertEqual(global_page(m2, 3), ("Clock   ", "Int   "))
                machine.run_keys(m2, 0.6, [], dial=[(m2.time(), 2)])
                self.assertEqual(m2.lcd.lines(), ("Clock   ", "Auto  "))
                press(m2, (9, 5))
            m2.leds()
            m2.run(0.1)
            before = m2.leds()
            if start == "key":
                press(m2, (9, 2))
            else:
                self.assertTrue(m2.midi(bytes([0xFA])))
                for _ in range(20):
                    m2.midi(bytes([0xF8]))
                    m2.run(0.02)
            m2.leds()
            m2.run(0.1)
            self.assertTrue(playing <= m2.leds() - before, start)
            self.assertEqual(list(m2.chip.rx), [], "the OS took every byte")

    def test_the_global_block_sets_midi_and_the_panel_works_on_it(self):
        """The global block (sector 0x17E0) with the OS's own defaults: knobs send their controllers on MIDI
        channel 1, program change 6 on channel 1 picks A.06, the menu shows its settings, the dial changes them,
        the Effect switch picks an effect, and the ribbon at rest keeps the arpeggiator quiet."""
        fw = fw_or_skip(self)
        m, _ = bootcache.booted(fw, seconds=2.5)
        m.run_until(3.0)
        self.assertEqual(m.lcd.lines(), ("--------", "A.01  "))
        m.midi_out()
        m.run(0.5)
        self.assertEqual(set(m.midi_out()), {b"\xf8"}, "at rest only the MIDI clock: no notes, no controllers")
        for knob, cc in (((0, 3), 74), ((2, 0), 10), ((3, 0), 7), ((2, 3), 71)):   # Cutoff, Pan, Level, Resonance
            machine.run_keys(m, 0.3, [], knobs=[(m.time(), knob, 0x3FF)])
            self.assertEqual(no_clock(m.midi_out())[0][:2], bytes([0xB0, cc]), f"{knob}: CC{cc} on channel 1")
        self.assertTrue(m.midi(bytes([0xC0, 5])))
        m.run(0.3)
        self.assertEqual(m.lcd.lines()[1], "A.06  ", "program change 6 on channel 1")
        self.assertEqual(global_page(m, 4), ("MIDI Ch ", "01    "))
        machine.run_keys(m, 0.6, [], dial=[(m.time(), 3)])
        self.assertEqual(m.lcd.lines(), ("MIDI Ch ", "04    "), "three steps up, each counted")
        machine.run_keys(m, 0.5, [], dial=[(m.time(), -2)])
        self.assertEqual(m.lcd.lines(), ("MIDI Ch ", "02    "), "two steps down, each counted")
        machine.run_keys(m, 0.6, [], dial=[(m.time(), -3)])
        self.assertEqual(m.lcd.lines(), ("MIDI Ch ", "01    "), "it stops at channel 1")
        press(m, (9, 5))
        machine.run_keys(m, 0.4, [], effect=[(m.time(), 9)])
        self.assertEqual(m.lcd.lines(), ("PitchSft", "FX1   "), "Effect switch: FX type 9")
        m.midi_out()
        machine.run_keys(m, 0.6, [], knobs=[(m.time(), (1, 2), 0x100)])
        self.assertTrue(any(0x90 <= msg[0] < 0xA0 for msg in m.midi_out()), "the ribbon touched plays the arpeggiator")
        # Without the global block every MIDI channel byte is 0xFF: controllers 0xFF, program change ignored.
        blank, _ = bootcache.booted(fw, seconds=2.5, global_defaults=False)
        blank.run_until(3.0)
        self.assertTrue(blank.midi(bytes([0xC0, 5])))
        blank.run(0.3)
        self.assertEqual(blank.lcd.lines()[1], "A.01  ")
        sent = len(blank.chip.tx)
        machine.run_keys(blank, 0.3, [], knobs=[(blank.time(), (2, 3), 0x3FF)])
        self.assertEqual(bytes(b for b in blank.chip.tx[sent:] if b != 0xF8)[:2], bytes([0xBF, 0xFF]),
                         "channel 0xFF: the status byte 0xBF, then controller 0xFF, which no MIDI parser takes")

    def test_knobs_that_stand_elsewhere_at_power_on_change_nothing_and_signed_ones_show_minus_63_to_63(self):
        """The page's start positions (data/panel-esx.mjs `start`) held from power on: the main screen comes up and no
        controller goes out. Then the numbers knobRaw sends for -63, -20, -1, 0, 1, 20 and 63 on EG INT."""
        fw = fw_or_skip(self)
        m = machine.Machine(fw)
        for knob in ((0, 0), (0, 1), (0, 3), (1, 1), (2, 1), (3, 0)):
            m.knob(knob, 0x3FF)
        for knob in ((2, 2), (2, 3), (3, 1)):
            m.knob(knob, 0)
        m.effect(11)
        m.run_until(2.5)
        self.assertEqual(m.lcd.lines()[1], "A.01  ")
        m.midi_out()
        m.run(0.3)
        self.assertEqual(set(m.midi_out()), {b"\xf8"}, "at rest only the MIDI clock")
        shown = []
        for raw in (0, 305, 430, 512, 597, 722, 1023):
            machine.run_keys(m, 0.1, [], knobs=[(m.time(), (1, 3), raw)])
            shown.append(int(m.lcd.lines()[1]))
        self.assertEqual(shown, [-63, -20, -1, 0, 1, 20, 63])

    def test_the_card_updates_write_os_and_dsp_as_the_emulator_lays_them_out(self):
        """ND VerUp and DSPVerUp with the own files on a card: Korg's update code writes the OS and the DSP program
        into the internal NAND exactly where and how Machine.internal_image puts them."""
        fw = fw_or_skip(self)
        card = fat12.Card.new(0x75)
        card.add(fw.bss.path.name, fw.bss.header + fw.bss.payload)
        card.add(fw.bds.path.name, fw.bds.header + fw.bds.payload)
        model = machine.Machine.internal_image(fw)
        for name, sectors in (("ND VerUp", (fw.OS_SECTOR, 0x1000)), ("DSPVerUp", (fw.DSP_SECTOR, 0x780))):
            way = next(w for w in startmodes.WAYS if w[0] == name)
            internal = ssfdc.Image(model.device).format()            # nothing in the NAND but what the update writes
            m = machine.Machine(fw, internal=internal, card=ssfdc.Image.load(bytes(card.image.raw)), keys=set(way[1]))
            machine.run_keys(m, 6.0, [(startmodes.HOLD_S, set())])
            self.assertIn("Complete|UpDate", startmodes.settled(m.screen_log, m.time()), name)
            self.assertEqual(m.internal.image.read(*sectors), model.read(*sectors), name)

    def test_the_scroller_runs_while_the_start_loads(self):
        """The start screen scrolls ELECTRIBE SX under the logo while the OS loads (cyclic handler 3, every 300
        kernel ticks of 1 ms, 0x0C0B2AA2). With an empty user area that phase is too short for a second frame, so
        a stub of our own lets the init task sleep 3 s at the start check (0x0C0C71C8) before it goes on."""
        fw = fw_or_skip(self)
        m = machine.Machine(fw)
        stub_at, check = 0x0DF00000, 0x0C0C71C8
        stub = sh.assemble(f"""
                sts.l   pr,@-r15
                mov     #30,r8
        loop:   mov.l   =0x0C009B96,r1          ! the bootloader's delay, which the OS hooks to a kernel sleep
                mov.l   =100000,r4
                jsr     @r1
                nop
                dt      r8
                bf      loop
                lds.l   @r15+,pr
                mov.l   =0x{check:08X},r1
                jmp     @r1
                nop
                .pool
        """, stub_at).bytes
        hook = sh.assemble(f"mov.l =0x{stub_at:08X},r1\njmp @r1\nnop\n.pool\n", check).bytes
        m.add_exit(check)
        self.assertEqual(m.run(1.0), sh3.STOP_EXIT)
        saved = m.core.read(check, len(hook))
        m.core.write(stub_at, stub)
        m.core.write(check, hook)
        m.clear_exits()
        m.add_exit(stub_at)
        self.assertEqual(m.run(0.01), sh3.STOP_EXIT)
        m.clear_exits()
        m.core.write(check, saved)                 # the stub returns to the real check
        m.run(3.0)
        frames = [b for _, a, b in startmodes_frames(m.screen_log)]
        self.assertEqual(frames[:7], ["      ", "     E", "    EL", "   ELE", "  ELEC", " ELECT", "ELECTR"],
                         "the blank first frame of the start screen, then one step every 0.3 s")

    def test_where_a_run_is_split_changes_nothing(self):
        """Every interrupt and every input comes at its exact cycle: one run and a run cut into pieces end in the same
        state, with a knob, two dial steps and the Effect switch on the way and cuts between the dial's states."""
        fw = fw_or_skip(self)
        inputs = dict(knobs=[(2.9, (2, 3), 0x3FF)], dial=[(3.0, 2)], effect=[(3.05, 9)])
        whole = machine.Machine(fw)
        machine.run_keys(whole, 3.2, [], **inputs)
        parts = machine.Machine(fw)
        parts.add_exit(0x0C0CF220)                 # and the kernel's delay as an exit address on top
        schedule = machine.schedule(**inputs)
        for at in sorted({0.8, 1.6, 2.4, 3.0021, 3.0059, 3.0123, 3.2} | {when for when, _, _ in schedule}):
            while parts.cycles() < round(at * machine.CPU_HZ):
                parts.run_until(at)
            for when, kind, what in schedule:
                if when == at:
                    machine.take(parts, kind, what)
        self.assertEqual(whole.core.read(0x0C000000, 32 << 20), parts.core.read(0x0C000000, 32 << 20))
        self.assertEqual((whole.cycles(), whole.dsp_words, whole.dsp_frames, whole.lcd.lines(), whole.dial_pins, whole.boot_ms),
                         (parts.cycles(), parts.dsp_words, parts.dsp_frames, parts.lcd.lines(), parts.dial_pins, parts.boot_ms))
        self.assertEqual(whole.lcd.lines()[0], "PitchSft", "the Effect switch reached the OS")


class Media(unittest.TestCase):
    """The internal NAND as a file and the card from a folder (machine.py, cardstore.py)."""

    def test_an_empty_nand_folder_gets_the_nand_and_the_next_start_runs_from_it(self):
        """--nand-dir on an empty folder: a new NAND, whose Recovery writes the user area, then esx.nand is saved. The
        next start loads it as it was saved: its OS and DSP program are those of the files, so nothing is written
        before the run. The Recovery does not write the user area's header (only All Init does), so that start runs
        it again, 1 ms sooner than the first (2236.2 ms, measured)."""
        fw = fw_or_skip(self)
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp) / "nand"
            code, first = cli("--fw-dir", FOLDER, "--nand-dir", str(folder), "--seconds", "3")
            self.assertEqual(code, 0)
            self.assertTrue(2237 <= first["booted_ms"] <= 2239, first["booted_ms"])
            self.assertGreater(first["nand_writes"], 0, "the Recovery wrote the user area")
            saved = (folder / machine.NAND_FILE).read_bytes()
            self.assertEqual(len(saved), machine.NAND_BYTES)
            image = ssfdc.Image.load(machine.nand_store(folder).load())
            self.assertEqual(machine.Machine.put_firmware(image, fw), [], "OS and DSP program in it are the files'")
            self.assertEqual(bytes(image.raw), saved, "nothing written, no block moved")
            again = machine.Machine(fw, internal=image)
            again.add_exit(again.profile.site("recovery"))
            self.assertEqual(again.run(3.0), sh3.STOP_EXIT, "the Recovery again")
            again.clear_exits()
            again.run_until(3.0)
            self.assertEqual(again.lcd.lines(), ("--------", "A.01  "))
            self.assertTrue(2236 <= again.boot_ms <= 2237, again.boot_ms)
            self.assertTrue(again.internal.dirty, "and wrote the user area again")

    def test_a_card_put_in_while_the_os_runs_is_read_and_written_by_it(self):
        """The card folder (cardstore.py) goes in while the OS shows its main screen. GLOBAL, then SHIFT + row 7,
        column 4 opens the card menu, which says No Card before; with the card in, Load and All list its .ESX files,
        and Save, All, USER writes USER.ESX, dated 01.01.2003 at 0:00, which goes into the folder. Taken out, the menu says No Card again."""
        fw = fw_or_skip(self)
        with tempfile.TemporaryDirectory() as tmp:
            cards = cardstore.CardStore(Path(tmp) / "sm", flusher=False)
            try:
                (cards.dir / "a.esx").write_bytes(b"A" * 1000)          # made-up files: the OS only lists them
                (cards.dir / "song one.esx").write_bytes(b"S" * 70_000)
                m, _ = bootcache.booted(fw, seconds=2.5)
                self.assertTrue(m.booted)
                self.assertEqual(card_menu(m), ("No Card ", "Error "))
                press(m, (9, 5))                                        # PATTERN: back to the main screen
                cards.insert()
                m.insert_card(cards.image)
                self.assertEqual(card_menu(m), ("CardMenu", "Load  "))
                press(m, (7, 4))
                self.assertEqual(m.lcd.lines(), ("Load    ", "All   "))
                press(m, (7, 4), after=1.0)
                self.assertEqual(m.lcd.lines(), ("A       ", "LdFile"), "the first .ESX file of the card")
                machine.run_keys(m, 0.5, [], dial=[(m.time(), 1)])
                self.assertEqual(m.lcd.lines(), ("SONG_ONE", "LdFile"), "the next one, under its 8.3 name")
                self.assertEqual(m.card.log, [], "nothing written to the card by listing it")
                press(m, (9, 5))
                self.assertEqual(card_menu(m), ("CardMenu", "Load  "))
                machine.run_keys(m, 0.5, [], dial=[(m.time(), 1)])
                self.assertEqual(m.lcd.lines(), ("CardMenu", "Save  "))
                press(m, (7, 4))
                self.assertEqual(m.lcd.lines(), ("Save    ", "All   "))
                shown = len(m.screen_log)
                press(m, (7, 4))
                self.assertIn(("NameFile", "USER  "), [s[1:] for s in m.screen_log[shown:]], "its cursor blinks")
                press(m, (7, 4), after=1.0)
                self.assertEqual(m.lcd.lines()[0], "Metronom", "saved, back in the global menu")
                self.assertTrue(cards.flush())
                self.assertIsNone(cards.sync_error)
                card = fat12.open_card(cards.image)
                self.assertEqual(card.check(), [], "the OS's tables agree with fat12.py's")
                root = card._root()
                slot = next(i for i, key, *_ in card._entries(root) if key == b"USER    ESX")
                at = slot * 32
                self.assertEqual(struct.unpack_from("<3H", root, at + 14) + struct.unpack_from("<2H", root, at + 22),
                                 (0, 0x2E21, 0x2E21, 0, 0x2E21), "made, read and written on 01.01.2003 at 0:00")
                self.assertGreater((cards.dir / "USER.ESX").stat().st_size, 0)
                self.assertEqual((cards.dir / "song one.esx").read_bytes(), b"S" * 70_000, "left as it was")
                m.eject_card()
                cards.eject()
                press(m, (9, 5))
                self.assertEqual(card_menu(m), ("No Card ", "Error "))
                self.assertTrue((cards.dir / "USER.ESX").exists())
            finally:
                cards.close()


if __name__ == "__main__":
    unittest.main()
