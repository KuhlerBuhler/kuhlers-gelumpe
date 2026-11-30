# SPDX-License-Identifier: GPL-2.0-only
"""The ESX-1 machine with the user's own firmware: skipped without ESX_FW_DIR (a folder with the .BFS,
.BSS and .BDS files), a failure with ESX_EMU_REQUIRED=1. Nothing of the firmware is kept or compared.

    ESX_FW_DIR=/path python -m unittest test_esx_firmware      (from tools/esx/emu)
"""
import os
import random
import sys
import unittest
from pathlib import Path

import fat12
import firmware
import machine
import sh3
import ssfdc
import startmodes

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "patch"))
import sh  # noqa: E402  (the assembler, for the stub below)

FOLDER = os.environ.get("ESX_FW_DIR")
REQUIRED = os.environ.get("ESX_EMU_REQUIRED") == "1"
MAIN_AFTER_MODE = 0xA000218C       # bootloader main, right after the start mode came back in r0
ECC_PAGE = 0x0C0010EC              # bootloader: read 256 bytes from the NAND port with their ECC
OS_START = 0x0C080000


def fw_or_skip(test):
    if not FOLDER:
        if REQUIRED:
            test.fail("ESX_EMU_REQUIRED=1 but no ESX_FW_DIR")
        test.skipTest("no ESX_FW_DIR")
    return firmware.Firmware.find(FOLDER)


def start_mode(fw, keys=(), straps=machine.STRAPS):
    m = machine.Machine(fw, keys=keys, straps=straps)
    m.core.add_exit(MAIN_AFTER_MODE)
    stop = m.run(1.0)
    assert stop == sh3.STOP_EXIT, sh3.STOP_NAMES[stop]
    return m.core.regs.r[0]


def press(m, key, hold=0.15, after=0.3):
    """Presses and releases one key."""
    t = m.time()
    machine.run_keys(m, hold + after, [(t, {key}), (t + hold, set())])


def no_clock(data):
    """MIDI bytes without the clock (0xF8), which the OS sends in between."""
    return bytes(b for b in data if b != 0xF8)


def global_page(m, steps):
    """Opens the global menu and goes `steps` pages down (down arrow, Page vv); returns the display."""
    press(m, (11, 4))
    for _ in range(steps):
        press(m, (8, 4))
    return m.lcd.lines()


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
        """Korg's routine computes the two line parity bytes the other way round than they are stored."""
        fw = fw_or_skip(self)
        m = machine.Machine(fw)
        m.core.add_exit(MAIN_AFTER_MODE)
        m.run(1.0)                                  # the bootloader has copied itself to RAM by now
        feed = []
        core = sh3.Core(lambda addr, value, size, write: feed.pop(0) if addr == 0xB4000000 and not write else 0)
        core.map(0x0C000000, 0x200000, data=m.core.read(0x0C000000, 0x30000))
        rng = random.Random(5)
        for page in [bytes(256), b"\xff" * 256, bytes(range(256))] + [bytes(rng.randrange(256) for _ in range(256)) for _ in range(20)]:
            feed[:] = page
            core.reset()
            core.set_sr(sh3.SR_MD | sh3.SR_IMASK)
            r = core.regs
            r.r[4], r.r[5], r.r[15], r.pr, r.pc = 0x0C100000, 0x0C100200, 0x0C1FFF00, 0x0C1F0000, ECC_PAGE
            core.clear_exits()
            core.add_exit(0x0C1F0000)
            self.assertEqual(core.run(100_000), sh3.STOP_EXIT)
            korg = core.read(0x0C100200, 3)
            self.assertEqual(bytes([korg[1], korg[0], korg[2]]), ssfdc.ecc(page))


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
        stop = m.run(0.4)
        self.assertNotIn(stop, (sh3.STOP_FAULT, sh3.STOP_DOUBLE))
        self.assertEqual(m.core.regs.vbr, OS_START, "the OS runs: its vector base is set (it also calls bootloader code)")
        line1, _ = m.lcd.codes()
        self.assertEqual(line1[:4], bytes([10, 11, 12, 13]), "the logo: codes 10 to 13, custom characters 2 to 5")
        self.assertTrue(any(m.lcd.cgram[16:48]), "the OS defined them")
        self.assertEqual(m.unknown, {}, "no bus access left unserved")
        self.assertEqual(m.internal.log, [], "nothing written to the NAND")

    def test_the_os_loads_the_dsp_and_reaches_the_main_screen(self):
        """With an empty user area the OS runs its Recovery, loads the DSP program and shows pattern A.01."""
        fw = fw_or_skip(self)
        m = machine.Machine(fw)
        m.run(3.2)
        texts = {line for _, line, _ in m.screens}
        self.assertIn("Recovery", texts)
        self.assertEqual(m.lcd.lines(), ("--------", "A.01  "))
        self.assertGreater(m.dsp_words, 0, "the DSP program went to the host port")
        self.assertGreater(m.dsp_frames, 0, "the DSP frame interrupt runs")
        self.assertGreater(len(m.internal.log), 0, "the Recovery wrote the user area")

    def test_all_init_writes_the_user_area_and_the_next_start_is_a_normal_one(self):
        """WRITE + SOLO at power on, confirmed with row 9 column 2 (0x0C0096CA): the OS writes the user area
        with its header (0x0C097550). Started again from that NAND, it checks the header (0x0C0A7510) and
        goes straight to the main screen: no Recovery, nothing written."""
        fw = fw_or_skip(self)
        m = machine.Machine(fw)
        schedule = [machine.parse_keys(s) for s in ("0=9,0+11,3", "0.3=", "0.5=9,2", "0.8=")]
        machine.run_keys(m, 5.2, schedule)
        self.assertIn("All Init", {line for _, line, _ in m.screens})
        self.assertEqual(m.lcd.lines()[1], "A.01  ")
        head = m.internal.image.read(0x3000)
        self.assertEqual((head[:4], head[7]), (b"KORG", firmware.MODEL_ESX1), "the user area has its header")
        again = machine.Machine(fw, internal=ssfdc.Image.load(bytes(m.internal.image.raw)))
        again.run(1.0)
        self.assertNotIn("Recovery", {line for _, line, _ in again.screens})
        self.assertEqual(again.lcd.lines()[1], "A.01  ")
        self.assertEqual(again.internal.log, [], "a normal start writes nothing")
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
        self.assertIn(0xF8, again.chip.tx, "MIDI clock")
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
            m2 = machine.Machine(fw, internal=ssfdc.Image.load(bytes(m.internal.image.raw)))
            m2.run(1.0)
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
                m2.chip.receive(bytes([0xFA]))
                for _ in range(20):
                    m2.chip.receive(bytes([0xF8]))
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
        m = machine.Machine(fw)
        m.run(3.0)
        self.assertEqual(m.lcd.lines(), ("--------", "A.01  "))
        sent = len(m.chip.tx)
        m.run(0.5)
        self.assertEqual(set(m.chip.tx[sent:]), {0xF8}, "at rest only the MIDI clock: no notes, no controllers")
        for knob, cc in (((0, 3), 74), ((2, 0), 10), ((3, 0), 7), ((2, 3), 71)):   # Cutoff, Pan, Level, Resonance
            sent = len(m.chip.tx)
            machine.run_keys(m, 0.3, [], knobs=[(m.time(), knob, 0x3FF)])
            self.assertEqual(no_clock(m.chip.tx[sent:])[:2], bytes([0xB0, cc]), f"{knob}: CC{cc} on channel 1")
        m.chip.receive(bytes([0xC0, 5]))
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
        sent = len(m.chip.tx)
        machine.run_keys(m, 0.6, [], knobs=[(m.time(), (1, 2), 0x100)])
        self.assertTrue(any(0x90 <= b < 0xA0 for b in m.chip.tx[sent:]), "the ribbon touched plays the arpeggiator")
        # Without the global block every MIDI channel byte is 0xFF: controllers 0xFF, program change ignored.
        blank = machine.Machine(fw, global_defaults=False)
        blank.run(3.0)
        blank.chip.receive(bytes([0xC0, 5]))
        blank.run(0.3)
        self.assertEqual(blank.lcd.lines()[1], "A.01  ")
        sent = len(blank.chip.tx)
        machine.run_keys(blank, 0.3, [], knobs=[(blank.time(), (2, 3), 0x3FF)])
        self.assertEqual(no_clock(blank.chip.tx[sent:])[:2], bytes([0xBF, 0xFF]))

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
            self.assertIn("Complete|UpDate", startmodes.settled(m.screens, m.time()), name)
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
        m.core.add_exit(check)
        self.assertEqual(m.run(1.0), sh3.STOP_EXIT)
        saved = m.core.read(check, len(hook))
        m.core.write(stub_at, stub)
        m.core.write(check, hook)
        m.core.clear_exits()
        m.core.add_exit(stub_at)
        self.assertEqual(m.run(0.01), sh3.STOP_EXIT)
        m.core.clear_exits()
        m.core.write(check, saved)                 # the stub returns to the real check
        m.run(3.0)
        frames = [b for _, a, b in startmodes_frames(m.screens)]
        self.assertEqual(frames[:7], ["      ", "     E", "    EL", "   ELE", "  ELEC", " ELECT", "ELECTR"],
                         "the blank first frame of the start screen, then one step every 0.3 s")

    def test_where_a_run_is_split_changes_nothing(self):
        """Every interrupt comes at its exact cycle: one run and four runs end in the same state."""
        fw = fw_or_skip(self)
        whole = machine.Machine(fw)
        whole.run(3.2)
        parts = machine.Machine(fw)
        parts.core.add_exit(0x0C0CF220)            # and the kernel's delay as an exit address on top
        end = int(3.2 * machine.CPU_HZ)
        while parts.cycles() < end:
            parts.run(min(0.8, (end - parts.cycles()) / machine.CPU_HZ))
        self.assertEqual(whole.core.read(0x0C000000, 32 << 20), parts.core.read(0x0C000000, 32 << 20))
        self.assertEqual((whole.dsp_words, whole.dsp_frames, whole.lcd.lines()), (parts.dsp_words, parts.dsp_frames, parts.lcd.lines()))


if __name__ == "__main__":
    unittest.main()
