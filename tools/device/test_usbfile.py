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

    def __init__(self, data=b"", flags=0x1BFF, lose=None, block=4096):
        self.file = bytearray(data)
        self.flags, self.block, self.lose = flags, block, lose
        self.sent, self.outbox, self.pending, self.answers = [], [], None, 0

    def frame(self, func, words):
        return [0xF0, 0x42, 0x30, 0, 1, 0x24, func, *enc(words), 0xF7]

    def read(self, offset, n):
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
            self.pending = None
            assert zlib.crc32(words[:n]) == crc
            if offset == 0:
                self.file = bytearray()
            self.file[offset:offset + n] = words[:n]
            out.append(self.frame(0x6B, struct.pack("<4I", 0, offset, n, zlib.crc32(words[:n]))))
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


if __name__ == "__main__":
    unittest.main()
