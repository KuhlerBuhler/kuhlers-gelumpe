"""usbfile.py against a stand-in device in Python: blocks, streams, the BEGIN sent ahead, and the way back to block by block."""
import struct
import tempfile
import unittest
import zlib
from pathlib import Path

import usbfile as u
from flash_dump import dec, enc


class Device:
    """FILE READ, FILE READ STREAM, FILE BEGIN and DATA on one file; `lose` is the index of an answer that never arrives."""

    def __init__(self, data=b"", flags=0x1BFF, lose=None, block=4096, on_data=None):
        self.file = bytearray(data)
        self.flags, self.block, self.lose = flags, block, lose
        self.sent, self.outbox, self.pending, self.answers = [], [], None, 0
        self.totals = []                            # what TRANSFER announced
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
        elif func == 0x77:
            self.totals.append(struct.unpack_from("<I", words)[0])
            out.append(self.frame(0x7F, struct.pack("<2I", 0, self.totals[-1])))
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

    def test_the_total_is_announced_where_the_firmware_takes_it(self):
        device = Device(flags=0x21BFF)
        u.write(link(device), 0, self.data, block=4096)
        self.assertEqual((device.totals, device.sent[1]), ([len(self.data)], 0x77))
        self.assertEqual(bytes(device.file), self.data)
        old = Device(flags=0x1BFF)
        u.write(link(old), 0, self.data, block=4096)
        self.assertEqual(old.totals, [])

    def test_a_write_that_stops_announces_the_end(self):
        device = Device(flags=0x21BFF, on_data=lambda d, k: 6 if k == 2 else 0)
        with self.assertRaises(SystemExit):
            u.write(link(device), 0, self.data, block=4096)
        self.assertEqual(device.totals, [len(self.data), 0])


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


class BootDevice(Device):
    """The firmware files of the boot menu as src/device.mjs bootCommand keeps them: PLUGIN BEGIN with bit 31 declares a block of
    KORG/blechtribe/System/<name>.VSB (never SYSTEM, up to the size of a VSB), length 0 deletes it; FOLDER LIST answers ".", "..", then the
    files. `folder` False is a card without that folder."""

    def __init__(self, files=None, model=0x24, folder=True, **kw):
        super().__init__(flags=kw.pop("flags", 0x3BFF), **kw)
        self.model, self.folder = model, folder
        self.files = {k: bytearray(v) for k, v in (files or {}).items()}

    def frame(self, func, words):
        return [0xF0, 0x42, 0x30, 0, 1, self.model, func, *enc(words), 0xF7]

    def handle(self, message):
        if message[:3] == [0xF0, 0x42, 0x50]:
            return [[0xF0, 0x42, 0x50, 0x01, 0, 0, self.model, 1, 0, 0, 2, 2, 0, 0, 0xF7]]
        func, words = message[6], dec(message[7:-1])
        if func == 0x75:
            self.sent.append(func)
            index = struct.unpack_from("<I", words)[0]
            rows = [(".", 0, 0x10), ("..", 0, 0x10), *((k, len(v), 0x20) for k, v in self.files.items())]
            if not self.folder:
                return [self.frame(0x7D, struct.pack("<4I", 6, index, 0, 5) + bytes(64))]
            if index >= len(rows):
                return [self.frame(0x7D, struct.pack("<4I", 3, index, 0, 0) + bytes(64))]
            name, n, attribute = rows[index]
            return [self.frame(0x7D, struct.pack("<4I", 0, index, n, attribute) + name.encode().ljust(64, b"\0"))]
        if func == 0x67:
            self.sent.append(func)
            offset, n, crc = struct.unpack_from("<3I", words)
            raw = bytes(words[12:28])
            name = raw.rstrip(b"\0").decode("latin1")
            plain = offset & 0x7FFFFFFF
            if not (offset & u.BOOT and not u.boot_name_problem(name) and raw[len(name):] == bytes(16 - len(name)) and plain + n <= u.VSB_SIZE):
                return [self.frame(0x6E, struct.pack("<3I", 3, plain, n))]
            file = f"{name}.VSB"
            if n == 0:
                had = self.files.pop(file, None)
                return [self.frame(0x6E, struct.pack("<3I", 0 if had is not None else 6, plain, 0))]
            self.pending = (file, plain, n, crc)
            return [self.frame(0x6E, struct.pack("<3I", 0, plain, n))]
        if func == 0x63 and self.pending and isinstance(self.pending[0], str):
            self.sent.append(func)
            file, offset, n, crc = self.pending
            self.pending = None
            assert zlib.crc32(words[:n]) == crc
            if offset == 0:
                self.files[file] = bytearray()
            self.files[file][offset:offset + n] = words[:n]
            self.datas += 1
            status = self.on_data(self, self.datas) if self.on_data else 0
            return [self.frame(0x6B, struct.pack("<4I", status or 0, offset, n, zlib.crc32(words[:n])))]
        return super().handle(message)


class MediaDevice(BootDevice):
    """The Media folder as the firmware keeps it: PLUGIN BEGIN with bit 30 (.bmp), bit 29 as well (.blla), at most MEDIA_LIMIT bytes."""

    def __init__(self, files=None, **kw):
        super().__init__(files, flags=kw.pop("flags", 0x3BFF | u.FLAG_MEDIA_FILES), **kw)

    def handle(self, message):
        if message[:3] == [0xF0, 0x42, 0x50]:
            return super().handle(message)
        func, words = message[6], dec(message[7:-1])
        if func == 0x75:
            assert struct.unpack_from("<I", words, 4)[0] == u.MEDIA_FOLDER
        if func != 0x67:
            return super().handle(message)
        self.sent.append(func)
        offset, n, crc = struct.unpack_from("<3I", words)
        plain = offset & 0x1FFFFFFF
        file = bytes(words[12:28]).rstrip(b"\0").decode("latin1") + (".blla" if offset & u.BLLA else ".bmp")
        if not offset & u.MEDIA or offset & u.BOOT or plain + n > u.MEDIA_LIMIT:
            return [self.frame(0x6E, struct.pack("<3I", 3, plain, n))]
        if n == 0:
            return [self.frame(0x6E, struct.pack("<3I", 0 if self.files.pop(file, None) is not None else 6, plain, 0))]
        self.pending = (file, plain, n, crc)
        return [self.frame(0x6E, struct.pack("<3I", 0, plain, n))]


class Media(unittest.TestCase):
    """media put, list and delete as the app's mediaFileWrite does them (src/usb-update.mjs)."""

    def setUp(self):
        self.data = b"BLLA" + bytes(i & 255 for i in range(5000))
        self._sleep, u.time.sleep = u.time.sleep, lambda s: None
        u.print = lambda *a, **k: None

    def tearDown(self):
        u.time.sleep = self._sleep
        del u.print

    def test_put_list_and_delete(self):
        for name in ("loading.blla", "splash.bmp"):
            device = MediaDevice({"other.bmp": b"x"})
            u.media_put(link(device), name, self.data)
            self.assertEqual(bytes(device.files[name]), self.data)
            self.assertEqual(u.media_list(link(device)), [("other.bmp", 1), (name, len(self.data))])
            u.media_delete(link(device), name)
            self.assertEqual(list(device.files), ["other.bmp"])

    def test_an_old_file_stays_without_replace(self):
        device = MediaDevice({"loading.blla": b"old"})
        with self.assertRaises(SystemExit):
            u.media_put(link(device), "LOADING.blla", self.data)
        self.assertEqual(bytes(device.files["loading.blla"]), b"old")
        u.media_put(link(device), "loading.blla", self.data, replace=True)
        self.assertEqual(bytes(device.files["loading.blla"]), self.data)

    def test_refused_before_anything_is_sent(self):
        for name, data in (("a.txt", self.data), ("a/b.blla", self.data), ("a.blla", b"BMxx"), ("a.bmp", b""), ("a.bmp", bytes(u.MEDIA_LIMIT + 1))):
            device = MediaDevice()
            with self.assertRaises(SystemExit):
                u.media_put(link(device), name, data)
            self.assertNotIn(0x67, device.sent)
        with self.assertRaises(SystemExit):
            u.media_put(link(MediaDevice(flags=0x3BFF)), "a.blla", self.data)

    def test_a_failed_write_deletes_the_half_file(self):
        device = MediaDevice(on_data=lambda d, n: 1 if n == 2 else 0)
        with self.assertRaises(SystemExit):
            u.media_put(link(device), "loading.blla", self.data)
        self.assertEqual(device.files, {})


class Boot(unittest.TestCase):
    """boot put, list and delete as the app's storeBootFile, listBootFiles and deleteBootFile (src/usb-update.mjs) do them."""

    def setUp(self):
        self.data = bytes((i * 13 + (i >> 9)) & 255 for i in range(2048 * 7 + 300))
        self.system = {"SYSTEM.VSB": bytes(300), "ORIGINAL.BIN": bytes(200)}
        self._sleep, u.time.sleep = u.time.sleep, lambda s: None
        self.printed = []
        u.print = lambda *a, **k: self.printed.append(" ".join(map(str, a)))

    def tearDown(self):
        u.time.sleep = self._sleep
        del u.print

    def cli(self, device, argv):
        """boot_main on `device` instead of the Electribe's port."""
        saved = u.mido_ask, u.mido_pipe
        u.mido_ask, u.mido_pipe = (lambda: device.ask), (lambda: (device.send, device.receive))
        try:
            u.boot_main(argv)
        finally:
            u.mido_ask, u.mido_pipe = saved

    def test_put_writes_the_file_beside_system_vsb_and_reads_its_size_back(self):
        for pipe in (True, False):
            device = BootDevice(self.system)
            u.boot_put(link(device, pipe), "Test-A", self.data)
            self.assertEqual(bytes(device.files["Test-A.VSB"]), self.data)
            self.assertEqual(bytes(device.files["SYSTEM.VSB"]), bytes(300))
            self.assertNotIn(0x66, device.sent)                # never FILE BEGIN: that writes SYSTEM.VSB or ORIGINAL.BIN
            self.assertNotIn(0x65, device.sent)                # never FILE READ: with bit 31 it reads ORIGINAL.BIN
            self.assertIn(0x75, device.sent)

    def test_put_never_sends_a_plugin_begin_ahead(self):
        # the firmware loses the name of a PLUGIN BEGIN queued behind a DATA and answers out of range (tools/patch/blech_sysex.py, S_REQ)
        device = BootDevice(self.system)
        lk = link(device)
        ahead = []
        lk.ahead = lambda message: ahead.append(message)
        u.boot_put(lk, "Test-A", self.data)
        self.assertEqual(ahead, [])
        self.assertEqual(bytes(device.files["Test-A.VSB"]), self.data)

    def test_put_on_the_command_line_takes_a_whole_vsb(self):
        device = BootDevice(self.system)
        vsb = bytes((i * 5) & 255 for i in range(u.VSB_SIZE))
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "TEST.VSB"
            path.write_bytes(vsb)
            self.cli(device, ["put", "Test-A", str(path)])
        self.assertEqual(bytes(device.files["Test-A.VSB"]), vsb)

    def test_list_gives_the_vsb_files_and_marks_the_update_file(self):
        device = BootDevice({**self.system, "Test-A.VSB": self.data, "notes.txt": b"x", ".hidden.VSB": b"y"})
        self.assertEqual(u.boot_list(link(device)), [("SYSTEM.VSB", 300, True), ("Test-A.VSB", len(self.data), False)])
        self.cli(device, ["list"])
        self.assertEqual(len(self.printed), 2)
        self.assertIn("the update file", self.printed[0])

    def test_list_of_a_card_without_the_folder_is_empty(self):
        self.assertEqual(u.boot_list(link(BootDevice(folder=False))), [])

    def test_delete_removes_the_file_and_a_missing_one_is_an_error(self):
        device = BootDevice({**self.system, "Test-A.VSB": self.data})
        self.cli(device, ["delete", "Test-A"])
        self.assertNotIn("Test-A.VSB", device.files)
        self.assertIn("SYSTEM.VSB", device.files)
        with self.assertRaises(SystemExit) as caught:
            self.cli(device, ["delete", "Test-A"])
        self.assertIn("card error", str(caught.exception))

    def test_the_name_system_and_bad_names_are_refused_before_the_port_is_opened(self):
        device = BootDevice(self.system)
        for argv in (["put", "SYSTEM", "x.VSB"], ["put", "system", "x.VSB"], ["delete", "SyStEm"], ["delete", "../x"],
                     ["delete", "a.b"], ["put", "A" * 17, "x.VSB"]):
            with self.assertRaises(SystemExit):
                self.cli(device, argv)
        self.assertEqual(device.sent, [])
        self.assertEqual(set(device.files), set(self.system))
        with self.assertRaises(SystemExit):                    # the device refuses it as well
            u.boot_put(link(device), "SYSTEM", self.data)
        self.assertEqual(bytes(device.files["SYSTEM.VSB"]), bytes(300))

    def test_a_file_of_another_size_is_refused_before_the_port_is_opened(self):
        device = BootDevice(self.system)
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "SHORT.VSB"
            path.write_bytes(bytes(1000))
            with self.assertRaises(SystemExit) as caught:
                self.cli(device, ["put", "Test-A", str(path)])
        self.assertIn(str(u.VSB_SIZE), str(caught.exception))
        self.assertEqual(device.sent, [])

    def test_a_firmware_without_the_flag_or_the_blue_one_is_refused(self):
        for device, text in ((BootDevice(flags=0x1BFF), "update it first"), (BootDevice(model=0x23, flags=0x1BFF), "blue")):
            for call in (lambda lk: u.boot_list(lk), lambda lk: u.boot_put(lk, "Test-A", self.data)):
                with self.assertRaises(SystemExit) as caught:
                    call(link(device))
                self.assertIn(text, str(caught.exception))
            self.assertNotIn(0x67, device.sent)
            self.assertNotIn(0x75, device.sent)

    def test_a_short_file_on_the_card_is_deleted_again(self):
        def cut(d, k):
            if k == 8:
                del d.files["Test-A.VSB"][-50:]                # every block came back with its CRC, the file is short all the same
        device = BootDevice(self.system, on_data=cut)
        with self.assertRaises(SystemExit) as caught:
            u.boot_put(link(device), "Test-A", self.data)
        self.assertIn("read back", str(caught.exception))
        self.assertNotIn("Test-A.VSB", device.files)
        self.assertEqual(set(device.files), set(self.system))

    def test_a_card_error_or_ctrl_c_mid_transfer_deletes_the_file(self):
        def stop(d, k):
            if k == 4:
                d.on_data = None
                raise KeyboardInterrupt
        for on_data, error in ((lambda d, k: 6 if k == 3 else 0, SystemExit), (stop, KeyboardInterrupt)):
            device = BootDevice(self.system, on_data=on_data)
            with self.assertRaises(error):
                u.boot_put(link(device, pipe=False), "Test-A", self.data)
            self.assertNotIn("Test-A.VSB", device.files)
            self.assertTrue(any("deleted" in line for line in self.printed))


if __name__ == "__main__":
    unittest.main()
