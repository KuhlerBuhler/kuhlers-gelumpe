"""usbfile.py against a stand-in device in Python: blocks, streams, the BEGIN sent ahead, and the way back to block by block."""
import struct
import sys
import unittest
import zlib
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import usbfile as u  # noqa: E402
from flash_dump import dec, enc  # noqa: E402


class Device:
    """FILE READ, FILE READ STREAM, FILE BEGIN and DATA on one file; `lose` is the index of an answer that never arrives."""

    def __init__(self, data=b"", flags=0x1BFF, lose=None, block=4096, on_data=None):
        self.file = bytearray(data)
        self.flags, self.block, self.lose = flags, block, lose
        self.sent, self.outbox, self.pending, self.answers = [], [], None, 0
        self.on_data, self.datas = on_data, 0       # on_data(device, k): called after the k-th DATA was taken; a status it returns is answered instead

    def frame(self, func, words):
        return [0xF0, 0x42, 0x30, 0, 1, 0x24, func, *enc(words), 0xF7]

    def read(self, offset, n):
        offset &= 0x1FFFFFFF                        # the selector bits name the file; this stand-in has one
        part = bytes(self.file[offset:offset + n])
        return self.frame(0x6D, struct.pack("<5I", 0, offset, len(part), zlib.crc32(part), len(self.file)) + part)

    def handle(self, message):
        if message[:3] == [0xF0, 0x42, 0x50]:
            return [[0xF0, 0x42, 0x50, 0x01, 0, 0, 0x24, 1, 0, 0, 2, 2, 0, 0, 0xF7]]
        func, words = message[6], dec(message[7:-1])
        self.sent.append(func)
        out = []
        if func == 0x60:
            out.append(self.frame(0x68, struct.pack("<6I", 0, 1, self.flags, self.block, 0, 4096)))
        elif func == 0x65:
            out.append(self.read(*struct.unpack_from("<II", words)))
        elif func == 0x74:
            offset, n, count = struct.unpack_from("<III", words)
            for k in range(count):
                out.append(self.read(offset + k * n, n))
        elif func == 0x66:
            self.pending = struct.unpack_from("<3I", words)
            out.append(self.frame(0x6E, struct.pack("<3I", 0, self.pending[0], self.pending[1])))
        elif func == 0x63 and self.pending:
            offset, n, crc = self.pending
            offset &= 0x1FFFFFFF
            self.pending = None
            assert zlib.crc32(words[:n]) == crc
            if offset == 0:
                self.file = bytearray()
            self.file[offset:offset + n] = words[:n]
            self.datas += 1
            status = self.on_data(self, self.datas) if self.on_data else 0
            out.append(self.frame(0x6B, struct.pack("<4I", status or 0, offset, n, zlib.crc32(words[:n]))))
        return out

    def ask(self, message):
        got = self.handle(message)
        return got[0]

    def send(self, message):
        for reply in self.handle(message):
            self.answers += 1
            if self.lose != self.answers - 1:
                self.outbox.append(reply)

    def receive(self, seconds):
        return self.outbox.pop(0) if self.outbox else None


class SharedPort(Device):
    """The real host opens the SOUND port twice, once for asking and once for the pipe: the pipe's input also sees every answer to a question."""

    def ask(self, message):
        got = self.handle(message)
        self.outbox.extend(got)
        return got[0]


def link(device, pipe=True):
    return u.Link(device.ask, (device.send, device.receive) if pipe else None)


class UsbFile(unittest.TestCase):
    def setUp(self):
        self.data = bytes((i * 31 + (i >> 8)) & 255 for i in range(4096 * 19 + 700))
        self._sleep, u.time.sleep = u.time.sleep, lambda s: None

    def tearDown(self):
        u.time.sleep = self._sleep

    def test_get_streams_whole_blocks_and_reads_the_rest_singly(self):
        device = Device(self.data)
        self.assertEqual(u.read(link(device), 0, len(self.data)), self.data)
        self.assertEqual(device.sent.count(0x74), 3)       # 8 + 8 + 3 blocks
        self.assertEqual(device.sent.count(0x65), 1)

    def test_without_the_flag_or_the_pipe_it_is_block_by_block(self):
        for device, pipe in ((Device(self.data, flags=0x0BFF), True), (Device(self.data), False)):
            self.assertEqual(u.read(link(device, pipe), 0, len(self.data)), self.data)
            self.assertEqual(device.sent.count(0x74), 0)

    def test_a_lost_answer_ends_the_stream_and_the_rest_is_read_singly(self):
        device = Device(self.data, lose=3)
        self.assertEqual(u.read(link(device), 0, len(self.data)), self.data)
        self.assertEqual(device.sent.count(0x74), 1)
        self.assertGreater(device.sent.count(0x65), 8)

    def test_put_sends_the_next_begin_behind_the_data_and_the_file_is_what_was_sent(self):
        device = Device(flags=0x1BFF)
        u.write(link(device), 0, self.data, block=4096)
        self.assertEqual(bytes(device.file), self.data)
        self.assertEqual(device.sent[1:5], [0x66, 0x63, 0x66, 0x63])
        plain = Device(flags=0x0BFF)
        u.write(link(plain), 0, self.data, block=4096)
        self.assertEqual(bytes(plain.file), self.data)
        self.assertEqual(plain.sent[1:5], [0x66, 0x63, 0x66, 0x63])

    def test_answers_the_pipe_saw_while_asking_are_not_taken_for_its_own(self):
        device = SharedPort(self.data)
        self.assertEqual(u.read(link(device), 0, len(self.data)), self.data)
        device = SharedPort(flags=0x1BFF)
        u.write(link(device), 0, self.data, block=4096)
        self.assertEqual(bytes(device.file), self.data)



class Put(unittest.TestCase):
    """put: written, read back whole and compared by SHA-256; SYSTEM.VSB and ORIGINAL.BIN are made VOID when that fails."""

    def setUp(self):
        self.data = bytes((i * 7 + 3) & 255 for i in range(2048 * 9 + 100))
        self.old = bytes(5000)
        self._sleep, u.time.sleep = u.time.sleep, lambda s: None
        u.print = lambda *a, **k: None

    def tearDown(self):
        u.time.sleep = self._sleep
        del u.print

    def test_success_reads_the_whole_file_back(self):
        device = Device(self.old)
        u.put(link(device), 0, self.data)
        self.assertEqual(bytes(device.file), self.data)
        self.assertGreater(device.sent.count(0x65) + device.sent.count(0x74), 1)

    def test_on_a_port_opened_twice_the_file_is_written_and_read_back(self):
        device = SharedPort(self.old)
        u.put(link(device), 0, self.data)
        self.assertEqual(bytes(device.file), self.data)

    def test_a_card_error_mid_transfer_leaves_void(self):
        device = Device(self.old, on_data=lambda d, k: 6 if k == 3 else 0)
        with self.assertRaises(SystemExit):
            u.put(link(device), 0, self.data)
        self.assertEqual(bytes(device.file), u.VOID)

    def test_ctrl_c_mid_transfer_leaves_void(self):
        def stop(d, k):
            if k == 4:
                d.on_data = None
                raise KeyboardInterrupt
        device = Device(self.old, on_data=stop)
        with self.assertRaises(KeyboardInterrupt):
            u.put(link(device, pipe=False), u.ORIGINAL, self.data)
        self.assertEqual(bytes(device.file), u.VOID)

    def test_other_bytes_on_the_card_leave_void(self):
        def flip(d, k):
            if k == 5:
                d.file[2048 * 2 + 10] ^= 0xFF          # a block that landed wrong after its own CRC was fine
        device = Device(self.old, on_data=flip)
        with self.assertRaises(SystemExit) as caught:
            u.put(link(device), 0, self.data)
        self.assertIn("differ", str(caught.exception))
        self.assertEqual(bytes(device.file), u.VOID)

    def test_the_effect_collection_is_not_made_void(self):
        device = Device(self.old, on_data=lambda d, k: 6 if k == 2 else 0)
        with self.assertRaises(SystemExit):
            u.put(link(device), u.FX, self.data)
        self.assertNotEqual(bytes(device.file), u.VOID)


if __name__ == "__main__":
    unittest.main()
