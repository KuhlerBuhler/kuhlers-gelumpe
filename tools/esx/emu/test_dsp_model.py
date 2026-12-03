# SPDX-License-Identifier: GPL-2.0-only
"""The ESX-1's DSP model (dsp_model.py) takes the host port as the DSP would, as tools/emu/test_dsp_model.py for the
Electribe 2: boots, the words for the booted program, the frames and what it would not take. With a stand-in machine:
no firmware, no core."""

import unittest
from types import SimpleNamespace

import machine
from dsp_model import MARK, DspModel

HDT = 0xA8000000


class Board:
    """The parts of machine.Machine the model listens to: the bus handlers with the host port, the DMA's mover and port
    H with the DSP's reset on PH7."""

    def __init__(self):
        self.time_ns = 0
        self.port_calls = []
        self.moved = []
        self.ph = 0x6F                              # PH7 low: the DSP in reset, as the bootloader leaves it
        self.core = SimpleNamespace(handlers=[self._dsp_port] * 64)
        ports = SimpleNamespace(changed=lambda port: None, level=lambda i: self.ph if i == machine.PORT_H else 0xFF)
        self.chip = SimpleNamespace(dma_move=lambda *transfer: self.moved.append(transfer), ports=ports)

    def _dsp_port(self, addr, value, size, write):
        self.port_calls.append((addr, value, size, write))
        return 0x0040

    # what the CPU does
    def write(self, value, size=2, offset=0):
        return self.core.handlers[HDT >> 26](HDT + offset, value, size, True)

    def read_status(self):
        return self.core.handlers[HDT >> 26](HDT + 2, 0, 2, False)

    def reset(self, low):
        self.ph = (self.ph & 0x7F) | (0 if low else 0x80)
        self.chip.ports.changed("H")

    def boot(self, instructions, hst=0x0C00, words=None):
        self.reset(True)
        self.reset(False)
        for i, b in enumerate((instructions & 0xFF, instructions >> 8, hst & 0xFF, hst >> 8)):
            self.write(b, 1, i % 2)
        for _ in range(2 * instructions if words is None else words):
            self.write(0x1234)

    def frame(self, words_in=402, mark=MARK, words_out=1000):
        self.chip.dma_move(HDT, 0x0C0F0670, 2, words_in, 0, 2)
        if mark is not None:
            self.write(mark)
        self.chip.dma_move(0x0C0EFE9C, HDT, 2, words_out, 2, 0)


class Boot(unittest.TestCase):
    def test_a_boot_its_program_and_the_words_for_it(self):
        b = Board()
        dsp = DspModel.attach(b)
        b.time_ns = 2_123_400_000
        b.boot(3)
        for _ in range(5):
            b.write(0)
        self.assertEqual(dsp.boots, [{"ms": 2123.4, "instructions": 3, "hst": 0x0C00, "words": 6}])
        self.assertEqual((dsp.resets, dsp.data_words, dsp.faults), (1, 5, []))
        self.assertEqual(dsp.uploads_ms(), [2123.4])

    def test_the_machine_still_answers_and_sees_every_access(self):
        b = Board()
        DspModel.attach(b)
        b.boot(1)
        self.assertEqual(b.read_status(), 0x0040, "the mailbox stays the answer")
        self.assertEqual(len(b.port_calls), 4 + 2 + 1)
        self.assertIs(DspModel.attach(b), b.dsp_model, "one listener per machine")

    def test_a_reset_while_the_instructions_are_still_coming_cuts_the_boot_short(self):
        b = Board()
        dsp = DspModel.attach(b)
        b.boot(3, words=4)
        b.reset(True)
        self.assertEqual([f[1] for f in dsp.faults], ["short"])
        b.reset(False)
        self.assertEqual(dsp.resets, 2)

    def test_words_and_bytes_where_the_dsp_takes_none(self):
        b = Board()
        dsp = DspModel.attach(b)
        b.write(0x1234)                                  # no reset, no header
        b.boot(1)
        b.write(0x12, 1)                                 # a byte after the header
        b.write(0x0C00, 2, 2)                            # HST is never written
        self.assertEqual([f[1] for f in dsp.faults], ["header", "mode", "port"])

    def test_a_header_byte_at_the_wrong_half_is_a_fault(self):
        b = Board()
        dsp = DspModel.attach(b)
        b.reset(True)
        b.reset(False)
        b.write(1, 1, 1)
        self.assertEqual([f[1] for f in dsp.faults], ["header"])

    def test_a_dsp_backend_is_not_answered_for(self):
        b = Board()
        b.dsp_backend = object()
        with self.assertRaises(ValueError):
            DspModel(b)


class Frames(unittest.TestCase):
    def test_a_frame_is_its_words_in_the_mark_and_its_words_out(self):
        b = Board()
        dsp = DspModel.attach(b)
        b.boot(1)
        b.frame()
        b.frame()
        b.chip.dma_move(0x0C000000, 0x0C001000, 4, 16, 4, 4)          # memory to memory: no frame
        b.chip.dma_move(HDT, 0x0C0F0670, 2, 402, 0, 2)                  # the last one still under way
        self.assertEqual(dsp.whole_frames(), [[0.0, 402, True, 1000]] * 2)
        self.assertEqual((len(dsp.frames), dsp.faults, dsp.data_words), (3, [], 0))
        self.assertEqual(len(b.moved), 6, "every transfer still moves")

    def test_a_frame_out_of_order_is_a_fault(self):
        b = Board()
        dsp = DspModel.attach(b)
        b.boot(1)
        faults = lambda: len(dsp.faults)
        b.frame(mark=None)
        self.assertEqual(faults(), 1, "out without the mark")
        b.chip.dma_move(HDT, 0x0C0F0670, 2, 402, 0, 2)
        b.chip.dma_move(HDT, 0x0C0EFB74, 2, 402, 0, 2)
        self.assertEqual(faults(), 2, "in again before the last went out")
        b.write(0x5555)
        self.assertEqual(faults(), 3, "another word where the mark belongs")
        self.assertEqual({f[1] for f in dsp.faults}, {"frame"})


class Result(unittest.TestCase):
    def test_no_fault_and_no_frame_holds_a_value_the_cpu_wrote(self):
        """Words at the port may be the DSP program's; faults and frames go into check.py's result."""
        b = Board()
        dsp = DspModel.attach(b)
        b.write(0xBEEF)                                  # a word before any header
        b.write(0xA5, 1)                                 # a byte before any header
        b.boot(1)
        b.write(0x7E, 1)                                 # a byte after the header
        b.write(0xC0DE, 2, 2)                            # not HDT
        b.frame(mark=0x5A5A)
        self.assertEqual([f[1] for f in dsp.faults], ["header", "header", "mode", "port", "frame"])
        text = repr((dsp.faults, dsp.frames)).upper()
        for value in ("BEEF", "A5", "7E", "C0DE", "5A5A", "48879", "165", "126", "49374", "23130"):
            self.assertNotIn(value, text)
        self.assertEqual(dsp.frames[-1][1:], [402, False, 1000])


if __name__ == "__main__":
    unittest.main()
