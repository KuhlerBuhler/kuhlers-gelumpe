# SPDX-License-Identifier: GPL-2.0-only
"""The on-chip peripherals (sh7709s.py) on a bare core: ports, interrupt controller, timers, DMA, SCIF and
A/D converter. No firmware needed."""

import unittest

import sh3
import sh7709s


class Peripherals(unittest.TestCase):
    def setUp(self):
        self.core = sh3.Core()
        self.drive = {"G": 0x5A}
        self.changed = []
        self.chip = sh7709s.Chip(self.core, 4, drive=lambda p: self.drive.get(p, 0xFF),
                                 changed=self.changed.append)

    def test_ports_read_the_latch_on_outputs_and_the_board_on_inputs(self):
        self.chip.write(0xA400010C, 0x0055, 2)    # PGCR: G0-G3 output, G4-G7 other function
        self.chip.write(0xA400012C, 0x0F, 1)
        self.assertEqual(self.chip.read(0xA400012C, 1), 0x5F)
        self.assertEqual(self.changed, ["G", "G"])

    def test_timer_underflow_raises_its_interrupt_at_its_priority(self):
        self.chip.write(0xFFFFFEE2, 0x7000, 2)    # IPRA: TMU0 at 7
        self.chip.write(0xFFFFFE94, 99, 4)        # TCOR0
        self.chip.write(0xFFFFFE98, 99, 4)        # TCNT0
        self.chip.write(0xFFFFFE9C, 0x20, 2)      # UNIE, Pclk/4
        self.chip.write(0xFFFFFE92, 1, 1)         # start
        at = self.chip.next_event(0)
        self.assertEqual(at, 100 * 4 * 4, "100 steps of Pclk/4, four CPU cycles per Pclk")
        self.chip.advance(at - 50)
        self.assertEqual(self.core.regs.irq_level, 0)
        self.chip.advance(at + 1)
        self.assertEqual((self.core.regs.irq_level, self.core.regs.irq_intevt), (7, 0x400))
        self.assertTrue(self.chip.read(0xFFFFFE9C, 2) & 0x100, "UNF")
        self.chip.write(0xFFFFFE9C, 0x20, 2)      # the handler clears UNF
        self.assertEqual(self.core.regs.irq_level, 0)

    def test_a_timer_write_asks_the_board_to_plan_anew(self):
        calls = []
        chip = sh7709s.Chip(self.core, 4, retime=lambda: calls.append(1))
        chip.write(0xFFFFFE98, 5, 4)              # TCNT0
        chip.write(0xFFFFFE92, 1, 1)              # TSTR
        chip.read(0xFFFFFE98, 4)
        self.assertEqual(len(calls), 2, "writes move the next underflow, reads do not")

    def test_a_dma_transfer_ends_after_its_units_and_raises_dei(self):
        moved = []
        chip = sh7709s.Chip(self.core, 4, dma=lambda *t: moved.append(t), dma_unit=10)
        chip.write(0xA400001A, 0x7000, 2)         # IPRE: DMAC at 7
        chip.write(0xA4000020, 0xA8000000, 4)     # SAR0: the DSP port, as the OS sets it (0x0C0884EA)
        chip.write(0xA4000024, 0xAC0F0670, 4)     # DAR0
        chip.write(0xA4000028, 402, 4)            # DMATCR0
        chip.write(0xA4000060, 1, 2)              # DMAOR: DME
        chip.write(0xA400002C, 0x404D, 4)         # CHCR0: destination up, words, IE, DE
        self.assertEqual(chip.next_event(0), 4020, "402 units of 10 cycles")
        chip.advance(4019)
        self.assertEqual(moved, [])
        chip.advance(4020)
        self.assertEqual(moved, [(0xA8000000, 0xAC0F0670, 2, 402, 0, 2)])
        self.assertEqual((chip.read(0xA400002C, 4) & 2, chip.read(0xA4000024, 4), chip.read(0xA4000028, 4)),
                         (2, 0xAC0F0670 + 804, 0), "TE, DAR moved on, count done")
        self.assertEqual((self.core.regs.irq_level, chip.read(0xA4000000, 4)), (7, 0x800), "DEI0")
        chip.write(0xA400002C, 0x4048, 4)         # the handler disables the channel and clears TE (0x0C08858C)
        self.assertEqual((self.core.regs.irq_level, chip.next_event(5000)), (0, None))

    def test_a_dma_write_asks_the_board_to_plan_anew_only_when_a_transfer_ends_sooner(self):
        calls = []
        chip = sh7709s.Chip(self.core, 4, retime=lambda: calls.append(chip.now), dma_unit=10)
        chip.write(0xA4000060, 1, 2)              # DMAOR: DME
        for channel, count in ((0, 100), (1, 400), (2, 50)):
            base = 0xA4000020 + 0x10 * channel
            chip.write(base + 8, count, 4)        # DMATCR: nothing runs yet
            chip.write(base + 0xC, 0x4001, 4)     # CHCR: DE, the transfer starts
        self.assertEqual(calls, [0, 0], "channel 0 and channel 2 end first when they start, channel 1 after channel 0")
        chip.write(0xA400002C, 0x4000, 4)         # channel 0 stops: no transfer ends sooner
        self.assertEqual((len(calls), chip.next_event(0)), (2, 500))

    def test_a_timer_counts_at_the_rate_of_its_last_tcr_write(self):
        self.chip.write(0xFFFFFE98, 9, 4)         # TCNT0
        self.chip.write(0xFFFFFE9C, 0x20, 2)      # UNIE, Pclk/4
        self.chip.write(0xFFFFFE92, 1, 1)         # start
        self.assertEqual(self.chip.next_event(0), 10 * 4 * 4)
        self.chip.write(0xFFFFFE9C, 0x21, 2)      # Pclk/16
        self.assertEqual(self.chip.next_event(0), 10 * 16 * 4)

    def test_the_transmitter_asks_for_data_while_tie_is_set(self):
        self.chip.write(0xA400001A, 0x0050, 2)    # IPRE: SCIF at 5
        self.chip.write(0xA4000154, 0x80 | 0x20, 2)
        self.assertEqual((self.core.regs.irq_level, self.chip.read(0xA4000000, 4)), (5, 0x960), "TXI2")
        self.chip.write(0xA4000156, 0xF8, 1)
        self.chip.write(0xA4000154, 0x20, 2)      # nothing left to send: TIE off
        self.assertEqual((self.core.regs.irq_level, self.chip.tx), (0, [0xF8]))

    def test_the_higher_priority_wins_and_intevt2_names_it(self):
        self.chip.write(0xA4000016, 0x000C, 2)    # IPRC: IRQ0 at 12
        self.chip.write(0xFFFFFEE2, 0x7000, 2)
        self.chip.raise_("TUNI0")
        self.chip.irq(0)
        self.assertEqual((self.core.regs.irq_level, self.chip.read(0xA4000000, 4)), (12, 0x600))
        self.chip.write(0xA4000004, 0xFE, 1)      # IRR0: clear IRQ0
        self.assertEqual((self.core.regs.irq_level, self.chip.read(0xA4000000, 4)), (7, 0x400))

    def test_serial_port_and_converter(self):
        self.chip.write(0xA4000156, 0x90, 1)
        self.assertEqual(self.chip.tx, [0x90])
        self.assertEqual(self.chip.read(0xA4000158, 2) & 0x60, 0x60, "transmit empty")
        self.chip.analog[1] = 0x3FF
        self.chip.write(0xA4000090, 0x20, 1)      # ADST
        self.assertTrue(self.chip.read(0xA4000090, 1) & 0x80, "ADF")
        self.assertEqual((self.chip.read(0xA4000084, 1), self.chip.read(0xA4000086, 1)), (0xFF, 0xC0))

    def test_other_registers_are_storage_and_noted_once(self):
        self.chip.write(0xFFFFFF60, 0x000B, 2)
        self.assertEqual(self.chip.read(0xFFFFFF60, 2), 0x000B)
        self.assertEqual(list(self.chip.unknown), [(0xFFFFFF60, 2, "W"), (0xFFFFFF60, 2, "R")])


if __name__ == "__main__":
    unittest.main()
