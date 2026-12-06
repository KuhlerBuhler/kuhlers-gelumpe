# SPDX-License-Identifier: GPL-2.0-only
"""The start phase of the ESX-1 (bootmap.py), as tools/emu/test_bootmap.py for the Electribe 2: it ends where the main
loop begins, not at the end of a poll slice; held keys are let go of at startmodes.HOLD_S; the core marks the OS code
that ran and the image bytes read before the main loop; the scenarios are the ways of startmodes.py. On stand-in
machines and on a board with a made-up bootloader and OS assembled here; no firmware needed."""

import sys
import unittest
from pathlib import Path
from unittest import mock

import bootmap
import firmware
import machine
import ssfdc
import startmodes
from test_timer import korg

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "patch"))
import sh  # noqa: E402  (the assembler)


class BoundaryMachine:
    """Stands in for the Probe: its main loop begins at `main_at` seconds, or never."""
    main_at = 0.023

    def __init__(self, fw, nand=None, keys=(), straps=machine.STRAPS):
        self.time_ns = 0
        self.asserts = []
        self.main = False
        self.keys = set(keys)
        self.slices = []                 # (from, to, keys held) of every run_until
        self.released = None

    def time(self):
        return self.time_ns / 1e9

    def press(self, key, down=True):
        if not down:
            self.keys.discard(key)
            self.released = self.time_ns

    def run_until(self, seconds):
        self.slices.append((self.time_ns, round(seconds * 1e9), bool(self.keys)))
        if self.main_at is not None and seconds >= self.main_at:
            self.time_ns, self.main = round(self.main_at * 1e9), True      # the exit at the main loop ends the run there
        else:
            self.time_ns = round(seconds * 1e9)


class TraceBoundary(unittest.TestCase):
    def test_the_start_phase_stops_at_the_main_loop_not_at_the_end_of_a_slice(self):
        for slice_s in (0.002, 0.1):
            with self.subTest(slice_s=slice_s), mock.patch.object(bootmap, "Probe", BoundaryMachine), \
                    mock.patch.object(bootmap, "SLICE_S", slice_s):
                m = bootmap.run(None)
                self.assertTrue(m.main)
                self.assertEqual(m.time_ns, 23_000_000)

    def test_a_way_without_main_loop_keeps_its_whole_observation_and_ends_at_its_time(self):
        with mock.patch.object(bootmap, "Probe", BoundaryMachine), mock.patch.object(BoundaryMachine, "main_at", None), \
                mock.patch.object(bootmap, "SLICE_S", 0.3):
            m = bootmap.run(None, seconds=1.0)
        self.assertFalse(m.main)
        self.assertEqual(m.time_ns, 1_000_000_000, "the last slice ends at the way's time, not past it")

    def test_held_keys_are_let_go_of_at_hold_s_whatever_the_slice(self):
        for slice_s in (0.002, 0.07):
            with self.subTest(slice_s=slice_s), mock.patch.object(bootmap, "Probe", BoundaryMachine), \
                    mock.patch.object(BoundaryMachine, "main_at", None), mock.patch.object(bootmap, "SLICE_S", slice_s):
                m = bootmap.run(None, keys=((9, 5), (10, 5)), seconds=0.5)
            self.assertEqual(m.released, round(startmodes.HOLD_S * 1e9))
            self.assertFalse([s for s in m.slices if s[2] and s[1] > round(startmodes.HOLD_S * 1e9)],
                             "no slice runs past HOLD_S with the keys held")


# A made-up firmware: the bootloader in flash chooses start mode 3 and jumps into the OS in the image window; the OS
# reads a literal and a half word of the image, skips one instruction, and jumps to its main loop, which reads more.
ENTRY = bootmap.IMAGE + 0x1000
DATA = bootmap.IMAGE + 0x2000
MAIN = bootmap.IMAGE + 0x3000
LATE = bootmap.IMAGE + 0x2100
BOOT = sh.assemble(f"""
        mov     #3,r0
mode:   mov.l   =0x{ENTRY:08X},r1
        jmp     @r1
        nop
        .pool
""", 0xA0000000)
OS = sh.assemble(f"""
entry:  mov.l   data_at,r2
        mov.w   @r2,r3
        bra     go
        add     #1,r3
skipped: nop
go:     mov.l   main_at,r1
        jmp     @r1
        nop
        .align 4
data_at: .long 0x{DATA:08X}
main_at: .long 0x{MAIN:08X}
""", ENTRY)
LOOP = sh.assemble(f"""
main:   mov.l   late_at,r2
        mov.w   @r2,r3
spin:   bra     spin
        nop
        .align 4
late_at: .long 0x{LATE:08X}
""", MAIN)


def made_up(main_loop=MAIN):
    """The made-up firmware and its profile (main_loop where the start is done)."""
    code = BOOT.bytes + bytes(-len(BOOT.bytes) % 4)
    fw = firmware.Firmware.from_bytes(korg(b"BFS ", code), korg(b"BSS ", bytes(0x100)))
    profile = firmware.Profile("test", sites={"after_mode": BOOT.symbols["mode"], "main_loop": main_loop},
                               values={"os_base": bootmap.IMAGE, "os_entry": ENTRY, "rotary_table": bootmap.IMAGE})
    return fw, profile


class Board(bootmap.Probe):
    """The Probe with the made-up OS in the image window, as the bootloader would have loaded it, and `kill_word` (made
    up) in the kill switch's word."""
    kill_word = 0

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.core.write(ENTRY, OS.bytes)
        self.core.write(MAIN, LOOP.bytes)
        self.core.write(bootmap.kill_switch.KILL_WORD, self.kill_word.to_bytes(4, "big"))


def start(main_loop=MAIN, seconds=0.01, kill_word=0):
    fw, profile = made_up(main_loop)
    with mock.patch.object(bootmap, "Probe", Board), mock.patch.object(firmware, "identify", return_value=profile),             mock.patch.object(Board, "kill_word", kill_word):
        return bootmap.run(fw, ssfdc.Image(0xE6), seconds=seconds)


def marked(mask):
    return {bootmap.IMAGE + i for i, b in enumerate(bytes(mask)) if b}


class MadeUpStart(unittest.TestCase):
    def test_the_os_code_that_ran_and_the_bytes_it_read_before_the_main_loop(self):
        m = start()
        s = OS.symbols
        self.assertTrue(m.main and m.booted)
        self.assertEqual(m.mode, 3, "r0 where the bootloader chose its start mode")
        self.assertEqual(list(m.events), ["start_mode", "os_entry", "main_screen"])
        self.assertEqual(bootmap.runs(bytes(m.ran)), {ENTRY: s["skipped"] - ENTRY, s["go"]: 6},
                         "both bytes of every instruction, the delay slot's too; not the one skipped, not the main loop")
        reads = {DATA, DATA + 1} | set(range(s["data_at"], s["data_at"] + 8))
        self.assertEqual(marked(m.read), reads, "the literals and the half word; nothing the main loop reads")
        # Run on in the main loop: the watch ended at its first instruction, what it runs and reads is not marked.
        before, ran = m.cycles(), marked(m.ran)
        m.clear_exits()
        m.run_until(m.time() + 0.001)
        self.assertGreater(m.cycles(), before)
        self.assertEqual((marked(m.ran), marked(m.read)), (ran, reads), "not MAIN, not LATE")
        self.assertEqual(m.core.watched, (None, None))

    def test_the_slice_does_not_move_the_end(self):
        default = bootmap.SLICE_S
        short = start()
        with mock.patch.object(bootmap, "SLICE_S", 0.1):
            long = start()
        self.assertEqual(default, 0.002)
        self.assertEqual((long.cycles(), bytes(long.ran), bytes(long.read)), (short.cycles(), bytes(short.ran), bytes(short.read)))

    def test_a_start_that_never_gets_to_its_main_loop_keeps_what_ran_up_to_its_time(self):
        m = start(main_loop=MAIN + 0x100, seconds=0.001)
        self.assertFalse(m.main)
        cycle = round(0.001 * machine.CPU_HZ)
        self.assertIn(m.cycles(), (cycle, cycle + 1), "its time (a cycle later in the main loop's delay slot)")
        self.assertIn(MAIN, marked(m.ran))
        self.assertIn(LATE, marked(m.read))
        self.assertNotIn("main_screen", m.events)

    def test_the_kill_word_is_reported_as_what_it_says_never_as_its_value(self):
        ks = bootmap.kill_switch
        for word, said in ((ks.ARMED, "armed"), (0, "held"), (0x12345678, "other")):
            with self.subTest(word=hex(word)):
                panel = start(kill_word=word).panel_state()
                self.assertEqual(panel["kill"], said)
                self.assertNotIn(str(word) if word else "0x", repr(panel), "without the provider the word is Korg's")

    def test_the_task_result_carries_masks_ranges_names_and_times_only(self):
        m = start()
        result = {"blocks": bootmap.runs(bytes(m.ran)), "image_read": bytes(m.read), "events_ms": m.events_ms(),
                  "panel": m.panel_state(), "asserts": m.asserts, "dsp_uploads_ms": m.dsp_model.uploads_ms()}
        self.assertEqual(result["panel"], {"mode": 3, "keys": [], "kill": "held"}, "the kill switch's word as the main loop began")
        self.assertIsNone(start(main_loop=MAIN + 0x100, seconds=0.001).panel_state()["kill"], "no main loop, no word")
        self.assertEqual(result["dsp_uploads_ms"], [])
        self.assertEqual(len(result["image_read"]), bootmap.IMAGE_SIZE)
        self.assertLessEqual(set(result["image_read"]), {0, 1})


class Ranges(unittest.TestCase):
    def test_combine_joins_the_code_and_ors_the_reads_of_every_scenario(self):
        a = {"blocks": {bootmap.IMAGE: 4}, "image_read": bytes([1, 0, 0, 0]) + bytes(bootmap.IMAGE_SIZE - 4),
             "events_ms": {"main_screen": 1.0}, "panel": {"mode": 0, "keys": []}, "asserts": [], "dsp_uploads_ms": [0.5]}
        b = {"blocks": {bootmap.IMAGE + 4: 2, bootmap.IMAGE + 16: 2}, "image_read": bytes([0, 1, 0, 1]) + bytes(bootmap.IMAGE_SIZE - 4),
             "events_ms": {}, "panel": {"mode": 1, "keys": ["9,5"]}, "asserts": [], "dsp_uploads_ms": []}
        ranges, report = bootmap.combine({"normal": a, "start_mode:FlsVerUp": b})
        I = bootmap.IMAGE
        self.assertEqual(ranges, {"code": [[I, I + 6], [I + 16, I + 18]], "data": [[I, I + 2], [I + 3, I + 4]]})
        self.assertEqual(report["normal"]["bytes"], 4)
        self.assertEqual(report["start_mode:FlsVerUp"]["blocks"], 2)

    def test_runs_and_merge(self):
        self.assertEqual(bootmap.runs(bytes([0, 1, 1, 0, 1])), {bootmap.IMAGE + 1: 2, bootmap.IMAGE + 4: 1})
        self.assertEqual(bootmap.merge({10: 4, 12: 4, 20: 1}), [[10, 16], [20, 21]])


class Scenarios(unittest.TestCase):
    def test_every_way_of_startmodes_is_a_scenario_with_its_keys_and_straps(self):
        names = [name for name, _ in bootmap.scenarios()]
        self.assertEqual(names, ["normal", "normal_blank"] + [f"start_mode:{w[0]}" for w in startmodes.WAYS] + ["kill_switch"])
        opts = dict(bootmap.scenarios())
        self.assertEqual(opts["start_mode:ND VerUp"], dict(nand="own", keys=((9, 5), (10, 5)), straps=frozenset(machine.STRAPS)))
        self.assertEqual(opts["start_mode:factory 18"]["straps"], frozenset(), "the factory modes open the fixed contact")
        self.assertEqual(bootmap.expected_modes()["start_mode:TubeGain"], 20)
        self.assertEqual(opts["kill_switch"], dict(nand="own", keys=((9, 3),), hold_s=bootmap.SECONDS),
                         "STOP/CANCEL held until the main loop, past the OS's key init")
        self.assertNotIn("kill_switch", bootmap.expected_modes(), "no start mode of its own")

    def test_without_an_own_nand_the_normal_start_is_already_the_one_from_a_new_nand(self):
        self.assertNotIn("normal_blank", bootmap.scenario_names(None))
        self.assertIn("normal_blank", bootmap.scenario_names(b"nand"))

    def test_an_own_nand_gets_the_firmware_put_into_it_and_a_new_one_is_made(self):
        fw, _ = made_up()
        with mock.patch.object(machine.Machine, "put_firmware") as put:
            self.assertIsNone(bootmap.nand_for("new", ssfdc.Image(0xE6).raw, fw))
            image = bootmap.nand_for("own", bytes(ssfdc.Image(0xE6).raw), fw)
        put.assert_called_once_with(image, fw)


if __name__ == "__main__":
    unittest.main()
