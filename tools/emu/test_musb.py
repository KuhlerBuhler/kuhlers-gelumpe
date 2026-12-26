# SPDX-License-Identifier: GPL-2.0-only
"""USB0 and its host (musb.py), driven through the registers the way the firmware's driver does it."""

import pickle
import unittest

import musb
from musb import (CSR0_REG, DATAEND, INTMASKEDR, INTMSKSETR, EOIR, POWER, RXCSR1, RXPKTRDY0, SERVICEDRXPKTRDY, SRC_EP0,
                  SRC_RESET, SRC_RX1, SRC_TX1, TXCSR1, TXPKTRDY0, UNDERRUN)

FIFO1 = musb.FIFO0 + 4


class Firmware:
    """What the driver writes at its start and how it answers EP0, in a few lines."""

    def __init__(self):
        self.u = musb.MUSB()
        self.now = 0
        self.endpoints()
        self.u.write(INTMSKSETR, 0x40203, 4, 0)
        self.u.write(POWER, 0x61, 1, 0)           # SOFTCONN, HSEN, ENSUSPM

    def endpoints(self):
        """At the start, and again after a bus reset, which clears the registers."""
        self.u.write(musb.INDEX, 1, 1, self.now)
        self.u.write(0x410, 0x200, 2, self.now)   # TXMAXP
        self.u.write(0x412, 0xA000, 2, self.now)  # TXCSR: AUTOSET, TX mode
        self.u.write(0x414, 0x200, 2, self.now)   # RXMAXP
        self.u.write(0x416, 0x8000, 2, self.now)  # RXCSR: AUTOCLEAR

    def run(self, until, answer=None):
        """Let device time pass; take each interrupt as the handler does (read, clear all, EOI) and answer EP0."""
        while True:
            self.u.service(self.now)
            if self.u.irq():
                pending = self.u.read(INTMASKEDR, 4, self.now)
                self.u.write(musb.INTCLRR, 0xFFFFFFFF, 4, self.now)
                self.u.write(EOIR, 0, 4, self.now)
                if pending & SRC_RESET:
                    self.endpoints()
                if pending & SRC_EP0:
                    self.ep0(answer)
                continue
            if self.u.wake > until:
                break
            self.now = max(self.now, self.u.wake)
        self.now = until

    def ep0(self, answer):
        csr = self.u.read(CSR0_REG, 2, self.now)
        if not csr & RXPKTRDY0:
            return
        setup = self.u.read(musb.FIFO0, 4, self.now).to_bytes(4, "little") + self.u.read(musb.FIFO0, 4, self.now).to_bytes(4, "little")
        data = (answer or {}).get(setup[1:4])
        if not setup[0] & 0x80:
            self.u.write(CSR0_REG, SERVICEDRXPKTRDY | DATAEND, 2, self.now)
            return
        if data is None:                          # a descriptor it does not have: STALL, as the driver does
            self.u.write(CSR0_REG, SERVICEDRXPKTRDY | musb.SENDSTALL0, 2, self.now)
            return
        self.u.write(CSR0_REG, SERVICEDRXPKTRDY, 2, self.now)
        data = data[:int.from_bytes(setup[6:8], "little")]
        for b in data:
            self.u.write(musb.FIFO0 + 3, b, 1, self.now)
        self.u.write(CSR0_REG, TXPKTRDY0 | DATAEND, 2, self.now)


DEVICE = bytes.fromhex("120100020000004044092e01000101020001")
CONFIG = bytes.fromhex("09021b00010100c000" "090400000201030000" "090501020002000000")


class Encoding(unittest.TestCase):
    def test_sysex_round_trip(self):
        for msg in (bytes.fromhex("f04250001cf7"), bytes.fromhex("f07ef7"), bytes.fromhex("f0f7"), bytes.fromhex("f0010203f7")):
            events = musb.midi_events(msg)
            self.assertEqual(len(events) % 4, 0)
            self.assertEqual(musb.midi_bytes(events), msg)
            self.assertTrue(all(events[i] in (4, 5, 6, 7) for i in range(0, len(events), 4)))

    def test_channel_and_realtime(self):
        events = musb.midi_events(bytes.fromhex("903c40c005f8"))
        self.assertEqual(events, bytes.fromhex("09903c40" "0cc00500" "0ff80000"))
        self.assertEqual(musb.midi_bytes(events), bytes.fromhex("903c40c005f8"))


class Enumeration(unittest.TestCase):
    def test_host_configures_at_high_speed(self):
        fw = Firmware()
        fw.u.connect(0)
        self.assertEqual(fw.u.timer_at, musb.ATTACH_NS)
        fw.run(0.5e9, {b"\x06\x00\x01": DEVICE, b"\x06\x00\x02": CONFIG, b"\x06\x00\x03": bytes.fromhex("04030904")})
        self.assertEqual(fw.u.phase, "configured")
        self.assertTrue(fw.u.hs)
        self.assertEqual(fw.u.device_desc, DEVICE)
        self.assertEqual(fw.u.config_desc, CONFIG)
        self.assertEqual(fw.u.requests[-1][0], bytes.fromhex("0009010000000000"))

    def test_reset_is_raised_once_until_eoi(self):
        fw = Firmware()
        fw.u.connect(0)
        fw.u.service(musb.ATTACH_NS)
        self.assertTrue(fw.u.src & SRC_RESET)
        self.assertTrue(fw.u.irq())
        self.assertFalse(fw.u.irq())
        fw.u.write(EOIR, 0, 4, musb.ATTACH_NS)
        self.assertTrue(fw.u.irq())         # still pending: raised again


def configured():
    fw = Firmware()
    fw.u.connect(0)
    fw.run(0.5e9, {b"\x06\x00\x01": DEVICE, b"\x06\x00\x02": CONFIG})
    assert fw.u.phase == "configured"
    return fw


class Bulk(unittest.TestCase):
    def test_out_waits_until_the_packet_is_read(self):
        fw = configured()
        fw.u.send(bytes(1024), fw.now)
        fw.run(fw.now + 1e6)
        self.assertEqual(fw.u.packets_out, 1)
        self.assertEqual(fw.u.read(0x518, 2, fw.now), 512)
        self.assertTrue(fw.u.src & SRC_RX1 or fw.u.read(RXCSR1, 2, fw.now) & 1)
        for _ in range(128):                  # AUTOCLEAR: reading RXMAXP bytes clears RXPKTRDY
            fw.u.read(FIFO1, 4, fw.now)
        self.assertFalse(fw.u.read(RXCSR1, 2, fw.now) & 1)
        fw.run(fw.now + 1e6)
        self.assertEqual(fw.u.packets_out, 2)

    def test_autoset_sends_a_full_packet_and_raises_tx(self):
        fw = configured()
        fw.u.write(musb.INTCLRR, 0xFFFFFFFF, 4, fw.now)
        for _ in range(128):
            fw.u.write(FIFO1, 0x07F7F7F7, 4, fw.now)
        self.assertTrue(fw.u.read(TXCSR1, 2, fw.now) & 1)
        fw.u.service(fw.now)                      # the host takes it in the next microframe, which this is
        fw.u.service(fw.now + musb.wire_ns(512))
        self.assertEqual(len(fw.u.received), 512)
        self.assertFalse(fw.u.txcsr[1] & 1)
        self.assertTrue(fw.u.src & SRC_TX1)

    def test_a_finished_packet_shows_at_the_next_register_read(self):
        # the ISR reads INTMASKEDR and clears every bit: an IN that ended before the read has to be in it, even with no
        # slice boundary (service call) in between
        fw = configured()
        fw.u.write(musb.INTCLRR, 0xFFFFFFFF, 4, fw.now)
        for _ in range(128):
            fw.u.write(FIFO1, 0, 4, fw.now)
        fw.u.service(fw.now)                      # the IN starts
        done = fw.u.flight[1]
        self.assertTrue(fw.u.read(INTMASKEDR, 4, done) & SRC_TX1)

    def test_underrun_comes_back_a_microframe_after_it_is_cleared(self):
        fw = configured()
        self.assertTrue(fw.u.read(TXCSR1, 2, fw.now) & UNDERRUN)
        fw.u.write(TXCSR1, 0xA000, 2, fw.now)
        self.assertFalse(fw.u.read(TXCSR1, 2, fw.now) & UNDERRUN)
        later = (fw.now // musb.MICROFRAME_NS + 1) * musb.MICROFRAME_NS
        self.assertTrue(fw.u.read(TXCSR1, 2, later) & UNDERRUN)

    def test_no_underrun_without_a_host(self):
        fw = Firmware()
        self.assertFalse(fw.u.read(TXCSR1, 2, 10e9) & UNDERRUN)

    def test_state_pickles(self):
        fw = configured()
        fw.u.send(bytes(8), fw.now)
        copy = pickle.loads(pickle.dumps(fw.u))
        self.assertEqual(copy.__dict__.keys(), fw.u.__dict__.keys())
        self.assertEqual(copy.out, fw.u.out)


class SoundEndpoint(unittest.TestCase):
    """Endpoint 2 IN, as script_usb_audio.s sets it up."""

    CONFIG = bytes.fromhex("09021900010100c000" "0904000001ff000000" "07058202000200")

    def device(self, size=0x16, place=136, maxp=512):
        fw = configured()
        u = fw.u
        u.config_desc = self.CONFIG
        for reg, value, width in ((musb.INDEX, 1, 1), (musb.TXFIFOSZ, 6, 1), (musb.RXFIFOSZ, 6, 1), (musb.TXFIFOADDR, 72, 2), (musb.RXFIFOADDR, 8, 2),
                                  (musb.INDEX, 2, 1), (musb.TXFIFOSZ, size, 1), (musb.TXFIFOADDR, place, 2), (0x520, maxp, 2), (musb.INTRTXE, 7, 2)):
            u.write(reg, value, width, 0)
        u.write(INTMSKSETR, musb.SRC_TX2, 4, 0)
        return fw

    def packet(self, fw, byte):
        for _ in range(128):
            fw.u.write(musb.FIFO0 + 8, byte * 0x01010101, 4, fw.now)
        fw.u.write(0x522, 0x2001, 2, fw.now)

    def test_two_buffers_take_two_packets_and_the_host_reads_them_in_order(self):
        fw = self.device()
        self.packet(fw, 1)
        self.assertFalse(fw.u.read(0x522, 2, fw.now) & musb.TXPKTRDY, "the second buffer is free")
        self.packet(fw, 2)
        self.assertTrue(fw.u.read(0x522, 2, fw.now) & musb.TXPKTRDY)
        fw.u.read_sound(True, fw.now)
        fw.run(fw.now + 1_000_000)
        self.assertEqual(bytes(fw.u.sound), b"\1" * 512 + b"\2" * 512)
        self.assertEqual(fw.u.faults, [])

    def test_a_setup_the_chip_would_not_send_with_is_a_fault(self):
        for change, fault in ((dict(place=72), "shares FIFO RAM"), (dict(size=0x13), "no room"), (dict(maxp=64), "TXMAXP 64")):
            with self.subTest(change):
                fw = self.device(**change)
                self.packet(fw, 1)
                fw.u.read_sound(True, fw.now)
                fw.run(fw.now + 1_000_000)
                self.assertEqual(bytes(fw.u.sound), b"")
                self.assertTrue(any(fault in f for f in fw.u.faults), fw.u.faults)


if __name__ == "__main__":
    unittest.main()
