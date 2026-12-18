"""Native SysEx capacity, in-place packing and command bounds on synthetic data."""
import struct
import sys
from pathlib import Path
from importlib.util import find_spec
import unittest
from unittest.mock import patch
import zlib

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools.patch.sysex_fixture import NativeSysex, SCRATCH, TARGET_END, encode, exercise, generator, payload


@unittest.skipUnless(find_spec('unicorn'), 'Unicorn not installed')
class SysexBufferTests(unittest.TestCase):
    def cache_machine(self, build='hacktribe', control=0x5107D):
        import unicorn
        machine = NativeSysex(build=build)
        b = machine.spec
        machine.uc.mem_map(b.EXEC_START + 0x4000000, 0x1000)
        events, pending = [], {}
        def store(uc, access, address, size, value, _):
            if control & 5 != 5:
                uc.mem_write(address + 0x4000000, (value & ((1 << (size*8))-1)).to_bytes(size, 'little'))
        def cache(uc, address, size, _):
            word = struct.unpack('<I', uc.mem_read(address, 4))[0]
            if word == 0xEE110F10:
                uc.reg_write(machine.a.UC_ARM_REG_R0, control)
                uc.reg_write(machine.a.UC_ARM_REG_PC, address + 4)
            elif word == 0xEE070F3A:
                line = uc.reg_read(machine.a.UC_ARM_REG_R0)
                self.assertTrue(b.EXEC_START <= line < b.EXEC_END and line & 31 == 0)
                pending[line] = bytes(uc.mem_read(line, 32))
                events.append(('clean', line))
                uc.reg_write(machine.a.UC_ARM_REG_PC, address + 4)
            elif word == 0xEE070F9A:
                for line, data in pending.items():
                    uc.mem_write(line + 0x4000000, data)
                pending.clear()
                events.append(('drain', 0))
                uc.reg_write(machine.a.UC_ARM_REG_PC, address + 4)
            elif word & 0x0F100010 == 0x0E000010 and (word >> 8) & 15 == 15:
                self.fail('WRITE DATA must not change CP15 configuration')
        machine.uc.hook_add(unicorn.UC_HOOK_MEM_WRITE, store, begin=b.EXEC_START, end=b.EXEC_END-1)
        for start, end in ((b.CODE_AT, b.CODE_END), (b.SAMPLE_AT, b.SAMPLE_END)):
            machine.uc.hook_add(unicorn.UC_HOOK_CODE, cache, begin=start, end=end-1)
        return machine, events, pending

    def test_exec_uploads_are_published_before_the_write_ack(self):
        for build in ('hacktribe', 'stock'):
            m, events, pending = self.cache_machine(build)
            b = m.spec
            for offset, count in ((0, 1024), (5, 64), (1023, 1), (1, 31)):
                with self.subTest(build=build, offset=offset, count=count):
                    initial = payload(1024)
                    m.uc.mem_write(b.EXEC_START, initial)
                    m.uc.mem_write(b.EXEC_START + 0x4000000, initial)
                    events.clear()
                    data, start = b'E' * count, b.EXEC_START + offset
                    self.assertEqual(struct.unpack_from('<I', m.words(b.FUNC_BEGIN, start, count, zlib.crc32(data)))[0], b.STATUS_OK)
                    self.assertEqual(struct.unpack('<4I', m.request(b.FUNC_DATA, data)), (b.STATUS_OK, start, count, zlib.crc32(data)))
                    self.assertEqual(bytes(m.uc.mem_read(start + 0x4000000, count)), data,
                                     'WRITE ACK must include physical publication of EXEC bytes')
                    self.assertEqual(events, [('clean', address) for address in range(start & ~31, start + count, 32)] + [('drain', 0)])
                    self.assertEqual(pending, {})
            m.check_guards()

    def test_exec_publication_excludes_other_ram_files_and_rejected_writes(self):
        m, events, pending = self.cache_machine()
        b, data = m.spec, b'own generated data'
        for start in (0xC3000000,):
            m.words(b.FUNC_BEGIN, start, len(data), zlib.crc32(data))
            self.assertEqual(struct.unpack_from('<I', m.request(b.FUNC_DATA, data))[0], b.STATUS_OK)
            self.assertEqual(events, [])
        m.words(b.FUNC_FBEGIN, 0, len(data), zlib.crc32(data))
        self.assertEqual(struct.unpack_from('<I', m.request(b.FUNC_DATA, data))[0], b.STATUS_OK)
        self.assertEqual(events, [])
        m.words(b.FUNC_BEGIN, b.EXEC_START, len(data), zlib.crc32(data) ^ 1)
        self.assertEqual(struct.unpack_from('<I', m.request(b.FUNC_DATA, data))[0], b.STATUS_BAD_CRC)
        self.assertEqual(events, [])
        for start, length in ((b.EXEC_START - 1, 2), (b.EXEC_END, 1)):
            self.assertEqual(struct.unpack_from('<I', m.words(b.FUNC_BEGIN, start, length, 0))[0], b.STATUS_REFUSED)
        self.assertEqual(events, [])
        self.assertEqual(pending, {})
        # The synth's table opens the stub buffer as the Sampler's does, its mirror and its edges stay closed.
        synth, synth_events, _ = self.cache_machine('synth')
        self.assertEqual(struct.unpack_from('<I', synth.words(synth.spec.FUNC_BEGIN, b.EXEC_START, 32, 0))[0], b.STATUS_OK)
        for start, length in ((b.EXEC_START - 1, 2), (b.EXEC_END, 1), (b.EXEC_START + b.MIRROR, 4)):
            self.assertEqual(struct.unpack_from('<I', synth.words(synth.spec.FUNC_BEGIN, start, length, 0))[0], b.STATUS_REFUSED)
        self.assertEqual(synth_events, [])

    def test_disabled_cache_skips_cleaning_old_lines_and_drains_exec_writes(self):
        for control in (0, 1, 4):
            m, events, pending = self.cache_machine(control=control)
            b, data = m.spec, b'own code bytes'
            m.words(b.FUNC_BEGIN, b.EXEC_START + 3, len(data), zlib.crc32(data))
            self.assertEqual(struct.unpack_from('<I', m.request(b.FUNC_DATA, data))[0], b.STATUS_OK)
            self.assertEqual(events, [('drain', 0)])
            self.assertEqual(pending, {})
    def test_current_protocol_matrix_on_both_native_ports(self):
        machine = NativeSysex()
        result = exercise(machine)
        self.assertGreater(result['cases'], 400)
        self.assertEqual(machine.spec.MAX_BLOCK, 32768)
        self.assertFalse(machine.locked)

    def test_released_area_is_untouched_by_maximum_file_reply(self):
        machine = NativeSysex(freed_start=TARGET_END)
        b = machine.spec
        data = payload(b.MAX_BLOCK)
        machine.files[machine.folder + 'System/SYSTEM.VSB'] = bytearray(data)
        reply = machine.words(b.FUNC_FREAD, 0, len(data))
        self.assertEqual(reply[20:], data)
        machine.check_guards()

    def test_capacity_covers_every_length_header_and_alignment(self):
        b = generator()
        self.assertEqual(b.MAX_BLOCK, 32768)
        self.assertEqual(b.BUF_END, TARGET_END)
        self.assertGreaterEqual(b.FILE_AREA - b.BUF_END, 19456)
        self.assertEqual(b.BUF_END & 255, 0)
        for header in (16, 20):
            for length in range(b.MAX_BLOCK + 1):
                raw = header + length
                groups = (raw + 6) // 7
                start = ((b.BUFFER_REQUIRED - length) & ~3) - header
                self.assertGreaterEqual(start, 7 + groups)
                self.assertLessEqual(8 + raw + groups, b.BUFFER_REQUIRED)
        with patch.object(b, 'BUF_END', b.BUF + b.BUFFER_REQUIRED - 1):
            with self.assertRaisesRegex(SystemExit, 'buffer is too small'):
                b.build_patch(b'', b'', 'hacktribe')

    def test_crc_pending_and_range_errors_do_not_escape_the_buffer(self):
        m = NativeSysex()
        b = m.spec
        self.assertIsNone(m.request(b.FUNC_DATA, b'x'))
        data = payload(b.MAX_BLOCK)
        m.words(b.FUNC_BEGIN, 0xc3000000, len(data), zlib.crc32(data) ^ 1)
        self.assertEqual(struct.unpack_from('<I', m.request(b.FUNC_DATA, data))[0], b.STATUS_BAD_CRC)
        self.assertIsNone(m.request(b.FUNC_DATA, data))
        m.words(b.FUNC_BEGIN, 0xc3000000, 1, zlib.crc32(b'x'))
        failed = m.words(b.FUNC_BEGIN, b.BUF, 1, zlib.crc32(b'x'))
        self.assertEqual(struct.unpack_from('<I', failed)[0], b.STATUS_REFUSED)
        self.assertIsNone(m.request(b.FUNC_DATA, b'x'))
        for function in (b.FUNC_READ, b.FUNC_FLASH, b.FUNC_FREAD):
            # bits 31 and 30 of a FILE offset select the sample file's temp file, whose limit is 256 MiB: 0xd8000000 is past it
            # (with bit 29 as well it is the recordings, which count the offset in 8 bytes, test_recordings_*)
            for address, length in ((0xdffffff0 if function == b.FUNC_FREAD else 0xfffffff0, 32), (0xd8000000 if function == b.FUNC_FREAD else 0xc8000000, 1)):
                reply = m.words(function, address, length)
                self.assertEqual(struct.unpack_from('<I', reply)[0], b.STATUS_RANGE)
        m.check_guards()

    def test_recordings_use_the_recorders_own_state_and_folder(self):
        import re
        from tools.patch import blech_sysex as b, recording_runtime, script_hooks
        self.assertEqual(b.NATIVE_RECORDING, script_hooks.NATIVE_RECORDING)
        self.assertEqual((b.NR_CONTEXT, b.NR_NUMBER), (recording_runtime.PUBLIC_FIELDS['CONTEXT'], recording_runtime.PUBLIC_FIELDS['NUMBER']))
        runtime = (ROOT / 'tools/patch/recording_runtime.s').read_text()
        self.assertEqual(int(re.search(r'\.equ NR_MAGIC, (0x[0-9A-Fa-f]+)', runtime).group(1), 16), b.NR_MAGIC)
        writer = (ROOT / 'tools/patch/recording_writer.s').read_text()
        self.assertIn('"SD:Recordings"', writer)
        self.assertIn('"SD:Recordings/REC0000.WAV"', writer)
        self.assertIn(f'ldr r7, ={b.REC_MAX}', writer)
        self.assertLessEqual(b.FILE_FIL2 + 0x224, b.REC_NUM)
        self.assertLessEqual(b.REC_NUM + 4, b.REC_AT)

    def test_recordings_read_list_busy_and_refusals(self):
        m = NativeSysex()
        b = m.spec
        take = payload(3000)
        m.files['SD:Recordings/REC0007.WAV'] = bytearray(take)
        m.files['SD:Recordings/REC0012.WAV'] = bytearray(b'x' * 44)
        m.files['SD:Recordings/REC0000.WAV'] = bytearray(b'zero')
        m.files['SD:Recordings/NOTES.TXT'] = bytearray(b'no')
        m.files['SD:Recordings/REC12AB.WAV'] = bytearray(b'no')

        def fread(offset, number, length):
            reply = m.words(b.FUNC_FREAD, b.FILE_REC | offset // 8, number << 16 | length)
            return struct.unpack_from('<5I', reply), reply[20:]

        # a take, by its number, from an offset in 8 bytes; the size alone with length 0
        head, data = fread(16, 7, 100)
        self.assertEqual(head, (0, 16, 100, zlib.crc32(take[16:116]), 3000))
        self.assertEqual(data, take[16:116])
        self.assertEqual(m.io[0], ['FS_OPEN', 'SD:Recordings/REC0007.WAV', 1])
        self.assertEqual(fread(2992, 7, 0x100)[1], take[2992:])
        self.assertEqual(fread(0, 7, 0)[0], (0, 0, 0, 0, 3000))
        self.assertEqual(fread(0, 9999, 4)[0][0], b.STATUS_FILE)
        self.assertEqual(fread(0, 10000, 4)[0][0], b.STATUS_RANGE)
        self.assertEqual(fread(0, 7, b.MAX_BLOCK + 1)[0][0], b.STATUS_RANGE)
        m.io.clear()
        fread(0, 1234, 0)
        self.assertEqual(m.io[0][1], 'SD:Recordings/REC1234.WAV')

        # the list: number 0, 8 bytes per take in folder order, its size in the header; REC0000 and other names left out
        head, data = fread(0, 0, 64)
        self.assertEqual(head[0], 0)
        self.assertEqual(head[4], 16)
        self.assertEqual(struct.unpack('<4I', data), (7, 3000, 12, 44))
        self.assertEqual(fread(8, 0, 8)[1], struct.pack('<II', 12, 44))
        self.assertEqual(fread(16, 0, 8)[0][2], 0)
        self.assertEqual(fread(0, 0, 12)[0][0], b.STATUS_RANGE)
        self.assertEqual(m.io[-1], ['FS_CLOSEDIR'])

        # the take being written is busy, older ones are not
        m.write_word(b.NATIVE_RECORDING, b.NR_MAGIC)
        m.write_word(b.NATIVE_RECORDING + b.NR_CONTEXT, 0x1234)
        m.write_word(b.NATIVE_RECORDING + b.NR_NUMBER, 12)
        self.assertEqual(fread(0, 12, 8)[0][0], b.STATUS_BUSY)
        self.assertEqual(fread(0, 13, 8)[0][0], b.STATUS_BUSY)
        self.assertEqual(fread(0, 7, 8)[0][0], 0)
        self.assertEqual(struct.unpack('<4I', fread(0, 0, 16)[1]), (7, 3000, 12 | 1 << 31, 44))
        m.write_word(b.NATIVE_RECORDING + b.NR_CONTEXT, 0)
        self.assertEqual(fread(0, 12, 8)[0][0], 0)

        # no folder: status 6 with the FatFs result
        del m.files['SD:Recordings/REC0007.WAV'], m.files['SD:Recordings/REC0012.WAV']
        for name in [f for f in m.files if f.startswith('SD:Recordings/')]:
            del m.files[name]
        self.assertEqual(fread(0, 0, 8)[0][:4], (b.STATUS_FILE, 0, 0, 5))

        # read only: no other FILE command takes bit 29, so a take can not be written, copied, deleted or checked
        before = dict(m.files)
        m.files['SD:Recordings/REC0001.WAV'] = bytearray(b'keep')
        for function, words in ((b.FUNC_FBEGIN, (b.FILE_REC | 0, 4, zlib.crc32(b'keep'))),
                                (b.FUNC_COPY, (b.FILE_REC, b.FILE_SAMPLE, 4)), (b.FUNC_COPY, (b.FILE_SAMPLE, b.FILE_REC, 4)), (b.FUNC_DELETE, (b.FILE_REC,)), (b.FUNC_CRC, (b.FILE_REC, 4))):
            reply = m.words(function, *words)
            self.assertNotEqual(struct.unpack_from('<I', reply)[0], 0, hex(function))
        self.assertEqual(m.files['SD:Recordings/REC0001.WAV'], b'keep')
        self.assertTrue(set(before) <= set(m.files))
        m.check_guards()

    def test_file_eof_short_io_failures_and_names(self):
        m = NativeSysex()
        b = m.spec
        path = m.folder + 'System/SYSTEM.VSB'
        m.files[path] = bytearray(b'abc')
        for offset, length, expected in ((1, b.MAX_BLOCK, b'bc'), (3, 1, b''), (4, 0, b'')):
            reply = m.words(b.FUNC_FREAD, offset, length)
            self.assertEqual(struct.unpack_from('<5I', reply), (0, offset, len(expected), zlib.crc32(expected), 3))
            self.assertEqual(reply[20:], expected)
        m.short_read = 1
        self.assertEqual(m.words(b.FUNC_FREAD, 0, 3)[20:], b'a')
        m.short_read = None
        data = payload(32)
        for failed in ('FS_OPEN', 'FS_LSEEK', 'FS_READ', 'FS_CLOSE'):
            m.failures = {failed: 1}
            reply = m.words(b.FUNC_FREAD, 0, 1)
            self.assertEqual(struct.unpack_from('<I', reply)[0], b.STATUS_FILE, failed)
        m.failures = {}
        for failed in ('FS_OPEN', 'FS_LSEEK', 'FS_WRITE', 'FS_READ', 'FS_CLOSE'):
            m.words(b.FUNC_FBEGIN, 0, len(data), zlib.crc32(data))
            m.failures = {failed: 1}
            reply = m.request(b.FUNC_DATA, data)
            self.assertEqual(struct.unpack_from('<I', reply)[0], b.STATUS_FILE, failed)
            m.failures = {}
        m.words(b.FUNC_FBEGIN, 0, len(data), zlib.crc32(data))
        m.short_write = 1
        self.assertEqual(struct.unpack_from('<I', m.request(b.FUNC_DATA, data))[0], b.STATUS_FILE)
        m.short_write = None
        m.words(b.FUNC_FBEGIN, 0, len(data), zlib.crc32(data))
        m.corrupt_read = True
        self.assertEqual(struct.unpack_from('<I', m.request(b.FUNC_DATA, data))[0], b.STATUS_VERIFY)
        m.corrupt_read = False
        for name in (b'', b'../x', b'a/b', b'a.b', b'a\x00b', b'\xff'):
            reply = m.request(b.FUNC_PBEGIN, struct.pack('<III', 0, 1, 0) + name.ljust(16, b'\0'))
            self.assertEqual(struct.unpack_from('<I', reply)[0], b.STATUS_RANGE)
        for offset, length, expected in ((b.FILE_LIMIT - 1, 1, 0), (b.FILE_LIMIT, 1, b.STATUS_RANGE), (b.FILE_LIMIT - 1, 2, b.STATUS_RANGE)):
            reply = m.words(b.FUNC_FBEGIN, offset, length, 0)
            self.assertEqual(struct.unpack_from('<I', reply)[0], expected)
        m.check_guards()

    def test_flash_fault_exit_and_original_dispatch(self):
        m = NativeSysex()
        b = m.spec
        m.failures = {'FLASH_READ': 1}
        self.assertEqual(struct.unpack_from('<I', m.words(b.FUNC_FLASH, 0, b.FLASH_MAX))[0], b.STATUS_FLASH)
        for function in (0, 0x1c, 0x68, 0x7f):
            self.assertEqual(m.call('classify_hook', m.message, function), 0x7777)
            m.uc.mem_write(m.message, bytes([function]))
            m.call('process_hook', m.message)
        self.assertEqual(len(m.fallback), 8)
        for function in range(0x52, 0x58):      # Hacktribe's commands are dropped in both hooks
            self.assertEqual(m.call('classify_hook', m.message, function), 0)
            m.uc.mem_write(m.message, bytes([function]))
            m.call('process_hook', m.message)
        self.assertEqual(len(m.fallback), 8)
        m.write_word(m.panel + 0x18, b.KILL_SWITCH)
        for function in range(0x52, 0x58):      # with EXIT held at power-on they go on, all but the flash write
            expected = 0 if function == 0x56 else 0x7777
            self.assertEqual(m.call('classify_hook', m.message, function), expected)
            m.uc.mem_write(m.message, bytes([function]))
            m.call('process_hook', m.message)
        self.assertEqual(len(m.fallback), 18)
        for function, request in ((b.FUNC_INFO, b''), (b.FUNC_READ, struct.pack('<II', 0xc3000000, 1)), (b.FUNC_FREAD, bytes(8))):
            self.assertIsNone(m.request(function, request))
        m.check_guards()

    def test_packing_equals_the_reference_for_every_length_and_alignment(self):
        m = NativeSysex()
        b = m.spec
        source = payload(b.MAX_BLOCK)
        m.uc.mem_write(SCRATCH, source)
        lengths = [*range(0, 80), 255, 256, 257, 1000, 4097, b.MAX_BLOCK - 1, b.MAX_BLOCK]
        for length in lengths:
            for skew in (s for s in (0, 1, 3) if s + length <= b.MAX_BLOCK):
                target = b.BUF + 0x40 + skew
                m.uc.mem_write(target - 8, b'\xcc' * (8 + len(encode(source[:length])) + 8))
                end = m.call('pack', target, SCRATCH + skew, length)
                want = encode(source[skew:skew + length])
                self.assertEqual(end, target + len(want), (length, skew))
                self.assertEqual(bytes(m.uc.mem_read(target, len(want))), want, (length, skew))
                self.assertEqual(bytes(m.uc.mem_read(target - 8, 8)), b'\xcc' * 8)
                self.assertEqual(bytes(m.uc.mem_read(target + len(want), 8)), b'\xcc' * 8, (length, skew))

    def test_crc_equals_zlib_for_every_length_alignment_and_chaining(self):
        m = NativeSysex()
        b = m.spec
        source = payload(b.MAX_BLOCK)
        m.uc.mem_write(SCRATCH, source)
        for blank in (b'\x00', b'\xff'):             # the table is made again after a start (FF) and in the fixture (0)
            m.uc.mem_write(b.CRC_TABLE, blank * 1024)
            for length in [*range(0, 70), 255, 256, 4097, b.MAX_BLOCK]:
                for skew in (s for s in (0, 1, 2, 3) if s + length <= b.MAX_BLOCK):
                    self.assertEqual(m.call('crc32', SCRATCH + skew, length), zlib.crc32(source[skew:skew + length]), (length, skew))
        table = struct.unpack('<256I', bytes(m.uc.mem_read(b.CRC_TABLE, 1024)))
        reference = []
        for i in range(256):
            c = i
            for _ in range(8):
                c = (c >> 1) ^ (0xEDB88320 if c & 1 else 0)
            reference.append(c)
        self.assertEqual(list(table), reference)
        state, at = 0xFFFFFFFF, 7
        for part in (5, 1, 70, 3, 0, 4):
            m.uc.reg_write(m.a.UC_ARM_REG_R2, state)
            m.uc.reg_write(m.a.UC_ARM_REG_R0, SCRATCH + at)
            at += part
            m.uc.reg_write(m.a.UC_ARM_REG_R1, part)
            m.uc.reg_write(m.a.UC_ARM_REG_SP, m.stack)
            m.uc.reg_write(m.a.UC_ARM_REG_LR, m.stop)
            m.uc.emu_start(m.symbols['crc_feed'], m.stop, count=1000000)
            state = m.uc.reg_read(m.a.UC_ARM_REG_R2)
        self.assertEqual(state ^ 0xFFFFFFFF, zlib.crc32(source[7:at]))
        m.check_guards()

    def test_a_request_decoded_during_the_card_read_does_not_change_the_reply(self):
        for build in ('hacktribe', 'stock'):
            m = NativeSysex(build=build)
            b = m.spec
            contents = payload(b.MAX_BLOCK + 40)
            m.files[m.folder + 'System/SYSTEM.VSB'] = bytearray(contents)
            for first, second in ((b.MAX_BLOCK, 100), (777, b.MAX_BLOCK), (4096, 4096)):
                def next_request():
                    m.write_word(b.STATE + b.S_REQ, 0x1234)
                    m.write_word(b.STATE + b.S_REQ + 4, second)
                m.during_read = next_request
                reply = m.words(b.FUNC_FREAD, 5, first)
                m.during_read = None
                status, offset, count, crc, size = struct.unpack_from('<5I', reply)
                self.assertEqual((status, offset, count, size), (0, 5, first, len(contents)), (build, first, second))
                self.assertEqual(reply[20:], contents[5:5 + first])
                self.assertEqual(crc, zlib.crc32(contents[5:5 + first]))
            m.check_guards()

    def test_info_says_that_requests_may_be_sent_ahead(self):
        m = NativeSysex()
        b = m.spec
        words = struct.unpack('<6I', m.request(b.FUNC_INFO))
        self.assertTrue(words[2] & b.FLAG_PIPELINE)
        self.assertEqual(b.STREAM_MAX, 8)

    def test_stream_answers_each_block_like_a_plain_read(self):
        for build in ('hacktribe', 'synth'):
            m = NativeSysex(build=build)
            b = m.spec
            contents = payload(70000)
            for which, name in ((0, 'SYSTEM.VSB'), (b.FILE_OTHER, 'ORIGINAL.BIN')):
                m.files[m.folder + 'System/' + name] = bytearray(contents)
                for offset, length, count in ((3, 20000, 3), (0, 1, 8), (69000, 700, 4), (60000, 32768, 5), (0, 100, 1)):
                    replies = m.stream(which | offset, length, count)
                    expected, at = [], offset
                    while len(expected) < count and at < len(contents) + 1:
                        part = contents[at:at + length]
                        expected.append((at, part))
                        at += length
                        if len(part) < length:
                            break
                    self.assertEqual(len(replies), len(expected), (build, offset, length, count))
                    for reply, (at, part) in zip(replies, expected):
                        self.assertEqual(struct.unpack_from('<5I', reply), (0, at, len(part), zlib.crc32(part), len(contents)))
                        self.assertEqual(reply[20:], part)

    def test_stream_refuses_a_count_outside_one_to_the_maximum_and_a_failure_ends_it(self):
        m = NativeSysex()
        b = m.spec
        m.files[m.folder + 'System/SYSTEM.VSB'] = bytearray(payload(5000))
        for count in (0, b.STREAM_MAX + 1, 0xFFFFFFFF):
            replies = m.stream(0, 100, count)
            self.assertEqual(len(replies), 1)
            self.assertEqual(struct.unpack_from('<I', replies[0])[0], b.STATUS_RANGE)
        replies = m.stream(0, b.MAX_BLOCK + 1, 3)
        self.assertEqual([struct.unpack_from('<I', r)[0] for r in replies], [b.STATUS_RANGE])
        m.failures = {'FS_OPEN': 1}
        self.assertEqual([struct.unpack_from('<I', r)[0] for r in m.stream(0, 100, 4)], [b.STATUS_FILE])
        m.failures = {}
        replies = m.words(b.FUNC_FREAD, 0, 100)
        self.assertEqual(struct.unpack_from('<5I', replies)[:3], (0, 0, 100))
        self.assertEqual(len(m.sent), 6)        # a plain read after an unfinished stream gives one answer
        m.check_guards()

    def test_folder_prefix_stays_within_the_file_workspace(self):
        m = NativeSysex()
        b = m.spec
        for count in (0, 62, 63, 64):
            prefix = 'x' * count
            m.uc.mem_write(m.folder_at, prefix.encode() + b'\0')
            path = prefix[:63] + 'System/SYSTEM.VSB'
            m.files[path] = bytearray(b'x')
            reply = m.words(b.FUNC_FREAD, 0, 1)
            self.assertEqual(struct.unpack_from('<I', reply)[0], b.STATUS_OK)
            self.assertEqual(reply[20:], b'x')
            m.check_guards()


if __name__ == '__main__':
    unittest.main()
