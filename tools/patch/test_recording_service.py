"""Native reader-to-WAV worker with a synthetic DSP and fault-injecting FatFs."""
import io
from pathlib import Path
import struct
import sys
import unittest
import wave

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
from tools.patch.test_recording_writer import Writer, UNICORN
from tools.patch.test_recording_reader import HostPort, Reader, pcm
if UNICORN:
    from unicorn import UC_HOOK_CODE
    from unicorn.arm_const import UC_ARM_REG_CPSR


class Recorder(Writer):
    get, put, info, tick, capture = Reader.get, Reader.put, Reader.info, Reader.tick, Reader.capture

    def __init__(self, capacity=131072, code=None, build='hacktribe'):
        from tools.patch.recording_service import build as build_service
        super().__init__(code=code if code is not None else build_service(build=build, origin=0x100000))
        dsp_targets = {self.s('RR_FW_' + name): name for name in ('WRITE_RAW', 'GET', 'LOCK', 'UNLOCK', 'BEGIN', 'END')}
        for page in {a & ~4095 for a in dsp_targets} | {self.s('RR_TICKS') & ~4095}:
            if not 0x100000 <= page < 0x110000:
                self.uc.mem_map(page, 4096)
        self.targets.update(dsp_targets)
        self.memory, self.after_read, self.initial_frames, self.end_failures = {}, None, [], 0
        self.lock_depth = 0
        self.on_fat = None
        self.require_irq_enabled = False
        self.put(self.s('RR_MAGIC_ADDRESS'), struct.pack('<I', self.s('RR_MAGIC')))
        self.info(1, self.s('RR_DSP_BYTES'))
        self.info(2, self.s('RR_DSP_RING'))
        self.info(3, self.s('RR_INPUT'))
        for address in dsp_targets:
            self.uc.mem_write(address, struct.pack('<I', 0xE12FFF1E))
            self.uc.hook_add(UC_HOOK_CODE, self.dsp, begin=address, end=address)
        self.port = HostPort(self)
        self.write(self.s('RC_RING'), self.pcm)
        self.write(self.s('RC_CAPACITY'), capacity)
        self.write(self.s('RC_CHANNELS'), 2)

    def dsp(self, *args):
        if self.require_irq_enabled:
            assert not self.uc.reg_read(UC_ARM_REG_CPSR) & 0xC0
        Reader.firmware(self, *args)

    def fat(self, uc, address, size, data):
        name = self.targets[address]
        if self.require_irq_enabled:
            assert not self.uc.reg_read(UC_ARM_REG_CPSR) & 0xC0
        super().fat(uc, address, size, data)
        if self.on_fat:
            self.on_fat(name)

    def rr(self, name, value=None):
        offset = self.s('RC_READER') + self.s(name)
        if value is not None:
            self.write(offset, value)
        return self.read(offset)

    def command(self, start):
        return self.call('recorder_command', start)

    def pump(self):
        return self.call('recorder_pump')

    def finish(self):
        self.assert_command_stop()
        for _ in range(64):
            self.pump()
            if not self.field('RC_ACTIVE'):
                return self.field('RC_ERROR')
        raise AssertionError('recorder did not finish')

    def assert_command_stop(self):
        assert self.command(0) == 0


@unittest.skipUnless(UNICORN, 'Unicorn is required for the native recording worker')
class RecordingServiceTests(unittest.TestCase):
    def test_synth_records_one_pcm_channel_from_q31_capture(self):
        m = Recorder(build='synth')
        m.write(m.s('RC_CHANNELS'), 1)
        self.assertEqual(m.command(1), 0)
        self.assertEqual(m.pump(), 0)
        captured = []
        for step in range(3):
            words = [((step * 2000 + n) * 104729) & 0xFFFFFFFF for n in range(2000)]
            captured += words
            m.capture(words, elapsed=40)
            self.assertEqual(m.pump(), 0)
        self.assertEqual(m.finish(), 0)
        data = bytes(m.files['SD:Recordings/REC0001.WAV'])
        with wave.open(io.BytesIO(data)) as wav:
            self.assertEqual((wav.getnchannels(), wav.getframerate(), wav.getsampwidth()), (1, 48000, 2))
            self.assertEqual(wav.getnframes(), len(captured))
            self.assertEqual(wav.readframes(wav.getnframes()), b''.join(struct.pack('<H', w >> 16) for w in captured))
        self.assertFalse(m.handles)

    def test_file_limit_splits_frames_without_an_empty_following_file(self):
        for words in ([0x12345678], [0x12345678, 0x90ABCDEF]):
            with self.subTest(frames=len(words)):
                m = Recorder()
                m.command(1)
                self.assertEqual(m.pump(), 0)
                # Exercise the real 32-bit limit without allocating a 4-GiB mock file.
                m.write(m.s('RW_DATA_BYTES'), m.s('RW_MAX_DATA') - 4)
                m.capture(words, elapsed=20)
                self.assertEqual(m.finish(), 0)
                self.assertEqual(m.field('RC_DROPPED'), 0)
                self.assertEqual(m.field('RW_NUMBER'), len(words))
                first = m.files['SD:Recordings/REC0001.WAV']
                self.assertEqual(first[-4:], pcm(words[:1]))
                self.assertEqual(struct.unpack_from('<I', first, 508)[0], m.s('RW_MAX_DATA'))
                self.assertEqual(len(m.files), len(words))
                if len(words) == 2:
                    self.assertEqual(m.files['SD:Recordings/REC0002.WAV'][512:], pcm(words[1:]))
                self.assertFalse(m.handles)

    def test_a_take_only_appends_and_the_header_is_written_once_at_stop(self):
        m = Recorder()
        m.command(1)
        self.assertEqual(m.pump(), 0)
        m.on_fat = lambda name: m.tick(m.tick() + {'WRITE': 3, 'SYNC': 50}.get(name, 0))
        opened = len(m.events)
        for _ in range(130):
            m.capture([0x12345678] * 2000, elapsed=40)
            self.assertEqual(m.pump(), 0)
        names = [e[0] for e in m.events[opened:] if e[0] != 'READ']
        self.assertEqual(set(names), {'WRITE'})
        self.assertEqual((m.field('RC_CHECKPOINT'), m.field('RC_PIECE_TICKS'), m.field('RC_CHECK_TICKS')), (0, 3, 0))
        self.assertEqual(m.finish(), 0)
        names = [e[0] for e in m.events[opened:] if e[0] != 'READ']
        self.assertEqual(names.count('LSEEK'), 2)
        self.assertEqual(names[-6:], ['SYNC', 'LSEEK', 'WRITE', 'LSEEK', 'SYNC', 'CLOSE'])

    def test_a_card_error_at_stop_stays_visible_and_closes_the_file(self):
        m = Recorder()
        m.command(1)
        self.assertEqual(m.pump(), 0)
        m.sync_fault = (2, 3)
        for _ in range(20):
            m.capture([0x12345678] * 2000, elapsed=40)
            self.assertEqual(m.pump(), 0)
        self.assertEqual(m.finish(), m.s('RW_IO'))
        self.assertEqual(m.field('RC_ERROR'), m.s('RW_IO'))
        self.assertEqual(m.field('RW_FS_ERROR'), 3)
        self.assertEqual(m.rr('RR_OWNED'), 0)
        self.assertEqual(m.field('RC_ACTIVE'), 0)
        self.assertFalse(m.handles)

    def test_commands_only_post_requests_and_the_worker_writes_exact_pcm(self):
        m = Recorder()
        self.assertEqual(m.command(1), 0)
        self.assertFalse(m.events)
        self.assertEqual(m.call('recorder_busy'), 1)
        self.assertEqual(m.pump(), 0)
        self.assertEqual(m.field('RC_ACTIVE'), 1)
        captured = []
        for step in range(130):
            words = [((step * 2000 + n) * 104729) & 0xFFFFFFFF for n in range(2000)]
            captured += words
            m.capture(words, elapsed=40)
            self.assertEqual(m.pump(), 0)
        saved = m.durable['SD:Recordings/REC0001.WAV']
        with wave.open(io.BytesIO(saved)) as wav:
            self.assertEqual(wav.getnframes(), 0)
        self.assertEqual(m.finish(), 0)
        self.assertEqual(m.call('recorder_busy'), 0)
        data = bytes(m.files['SD:Recordings/REC0001.WAV'])
        with wave.open(io.BytesIO(data)) as wav:
            self.assertEqual((wav.getnchannels(), wav.getnframes()), (2, len(captured)))
            self.assertEqual(wav.readframes(wav.getnframes()), pcm(captured))
        self.assertEqual(data[512:], pcm(captured))
        self.assertFalse(m.handles)
        writes = [e for e in m.events if e[0] == 'WRITE' and len(e) == 4]
        piece = m.s('RC_PIECE')
        self.assertTrue(any(e[2] == piece for e in writes))
        self.assertTrue(all(e[2] <= piece for e in writes))

    def test_worker_requires_space_for_two_storage_blocks(self):
        m = Recorder(capacity=65536)
        self.assertEqual(m.command(1), 0)
        self.assertEqual(m.pump(), m.s('RW_BAD_ARG'))
        self.assertFalse(m.files)
        self.assertEqual(m.field('RC_ACTIVE'), 0)

    def test_busy_sampling_or_missing_dsp_patch_creates_no_file(self):
        for fault in ('sampling', 'capture', 'patch'):
            with self.subTest(fault=fault):
                m = Recorder()
                if fault == 'sampling':
                    m.info(10, 1)
                elif fault == 'capture':
                    m.info(0, 1)
                else:
                    m.put(m.s('RR_MAGIC_ADDRESS'), bytes(4))
                self.assertEqual(m.command(1), 0)
                self.assertNotEqual(m.pump(), 0)
                self.assertFalse(m.files)
                self.assertEqual(m.field('RC_ACTIVE'), 0)
                self.assertNotIn(('END',), m.events)

    def test_stop_posted_while_the_worker_claims_start_is_preserved(self):
        m = Recorder()
        m.uc.reg_write(UC_ARM_REG_CPSR, 0x60000013)
        m.require_irq_enabled = True
        self.assertEqual(m.command(1), 0)
        pending = fired = False
        def interrupt(uc, address, size, data):
            nonlocal pending, fired
            if address == m.s('recorder_claim_loaded'):
                pending = True
            if pending and not fired and not uc.reg_read(UC_ARM_REG_CPSR) & 0x80:
                fired = True
                if m.field('RC_ACTIVE') or m.field('RC_REQUEST') == 1:
                    m.write(m.s('RC_REQUEST'), 2)
        hook = m.uc.hook_add(UC_HOOK_CODE, interrupt)
        try:
            for _ in range(4):
                m.pump()
        finally:
            m.uc.hook_del(hook)
        self.assertTrue(fired)
        self.assertEqual(m.field('RC_ACTIVE'), 0)
        self.assertEqual(m.call('recorder_busy'), 0)
        self.assertFalse(m.handles)
        self.assertEqual(m.uc.reg_read(UC_ARM_REG_CPSR) & 0xC0, 0)

    def test_stop_during_file_open_is_not_lost(self):
        m = Recorder()
        def stop(name):
            if name == 'OPEN':
                m.write(m.s('RC_REQUEST'), 2)
        m.on_fat = stop
        self.assertEqual(m.command(1), 0)
        self.assertEqual(m.pump(), 0)
        for _ in range(4):
            m.pump()
        self.assertEqual(m.field('RC_ACTIVE'), 0)
        self.assertFalse(m.handles)
        self.assertIn(('END',), m.events)

    def test_stop_before_first_worker_call_cancels_the_start(self):
        m = Recorder()
        self.assertEqual(m.command(1), 0)
        self.assertEqual(m.command(0), 0)
        self.assertEqual(m.pump(), 0)
        self.assertFalse(m.events)
        self.assertFalse(m.files)
        self.assertEqual(m.call('recorder_busy'), 0)

    def test_partial_pcm_write_stops_capture_and_reports_discarded_bytes(self):
        m = Recorder()
        self.assertEqual(m.command(1), 0)
        self.assertEqual(m.pump(), 0)
        m.write_fault = (2, 0, 7)
        for _ in range(10):
            m.capture([0x12345678] * 2000, elapsed=40)
            m.pump()
            if m.field('RC_ACTIVE') != 1:
                break
        for _ in range(4):
            m.pump()
        self.assertEqual(m.field('RC_ERROR'), m.s('RW_FULL'))
        self.assertGreater(m.field('RC_DROPPED'), 0)
        self.assertEqual(m.rr('RR_OWNED'), 0)
        self.assertFalse(m.handles)
        self.assertEqual(m.field('RC_ACTIVE'), 0)
        data = next(iter(m.files.values()))
        self.assertEqual(struct.unpack_from('<I', data, 508)[0], 4)

    def test_slow_card_block_is_split_so_the_reader_keeps_its_deadline(self):
        # 64 KiB take 240 ms on this card: over twice the DSP ring, 30 ms per piece.
        m = Recorder()
        self.assertEqual(m.command(1), 0)
        self.assertEqual(m.pump(), 0)
        captured, counter = [], [0]
        def produce(milliseconds):
            words = [((counter[0] + n) * 2654435761) & 0xFFFFFFFF for n in range(48 * milliseconds)]
            counter[0] += len(words)
            captured.extend(words)
            m.capture(words, elapsed=milliseconds)
        def slow(name):
            event = m.events[-1]
            if name == 'WRITE' and event[0] == 'WRITE' and len(event) == 4 and event[2] > 512:
                produce(-(-event[2] * 240 // 65536))
        m.on_fat = slow
        for _ in range(60):
            produce(40)
            self.assertEqual(m.pump(), 0)
        self.assertGreater(m.write_number, 16)
        m.on_fat = None
        self.assertEqual(m.finish(), 0)
        self.assertEqual(m.field('RC_DROPPED'), 0)
        data = bytes(m.files['SD:Recordings/REC0001.WAV'])
        with wave.open(io.BytesIO(data)) as wav:
            self.assertEqual(wav.getnframes(), len(captured))
            self.assertEqual(wav.readframes(wav.getnframes()), pcm(captured))

    def test_slow_card_write_leaves_a_counted_silent_gap_and_the_take_goes_on(self):
        m = Recorder()
        self.assertEqual(m.command(1), 0)
        self.assertEqual(m.pump(), 0)
        def stall(name):
            if name == 'WRITE' and m.write_number == 2:
                m.capture([0xAABBCCDD] * 5280, elapsed=110)
        m.on_fat = stall
        for _ in range(10):
            m.capture([0x12345678] * 2000, elapsed=40)
            m.pump()
            if m.write_number >= 2:
                break
        for _ in range(4):
            m.capture([0x12345678] * 2000, elapsed=40)
            self.assertEqual(m.pump(), 0)
        self.assertEqual((m.rr('RR_GAPS'), m.field('RC_ERROR'), m.field('RC_ACTIVE'), m.rr('RR_OWNED')), (1, 0, 1, 1))

    def test_second_reader_shares_the_ring_and_stop_waits_for_it(self):
        # The UiTask frame (nr_reader_frame) reads through recorder_poll too, so a card write that blocks CommandTask
        # longer than the DSP ring no longer starves the reader. One claim word keeps the two readers apart.
        m = Recorder()
        self.assertEqual(m.command(1), 0)
        self.assertEqual(m.pump(), 0)
        captured = [0x11110000 + n for n in range(2000)]
        m.capture(captured, elapsed=20)
        before = m.rr('RR_PRODUCED')
        self.assertEqual(m.call('recorder_poll'), 0)
        self.assertGreater(m.rr('RR_PRODUCED'), before)
        self.assertEqual(m.field('RC_POLLER'), 0)
        m.write(m.s('RC_POLLER'), 1)                     # the other task is reading now
        more = [0x22220000 + n for n in range(2000)]
        captured += more
        m.capture(more, elapsed=20)
        before = m.rr('RR_PRODUCED')
        self.assertEqual(m.call('recorder_poll'), 0)
        self.assertEqual(m.rr('RR_PRODUCED'), before)
        m.assert_command_stop()
        for _ in range(3):
            m.pump()
            self.assertEqual((m.field('RC_ACTIVE'), m.rr('RR_OWNED')), (2, 1))
            self.assertEqual(m.call('recorder_poll'), 0)  # no new read once the stop is posted
            self.assertEqual(m.rr('RR_PRODUCED'), before)
        m.write(m.s('RC_POLLER'), 0)
        self.assertEqual(m.finish(), 0)
        with wave.open(io.BytesIO(bytes(m.files['SD:Recordings/REC0001.WAV']))) as wav:
            self.assertEqual(wav.readframes(wav.getnframes()), pcm(captured))
        self.assertFalse(m.handles)

    def test_close_and_capture_stop_failures_remain_busy_until_retried(self):
        for failure in ('file', 'capture'):
            with self.subTest(failure=failure):
                m = Recorder()
                self.assertEqual(m.command(1), 0)
                self.assertEqual(m.pump(), 0)
                if failure == 'file':
                    m.close_failures = 1
                else:
                    m.end_failures = 1
                self.assertEqual(m.command(0), 0)
                self.assertNotEqual(m.pump(), 0)
                self.assertEqual(m.call('recorder_busy'), 1)
                self.assertEqual(m.command(1), m.s('RW_BAD_STATE'))
                for _ in range(4):
                    m.pump()
                self.assertEqual(m.call('recorder_busy'), 0)
                self.assertFalse(m.handles)
                self.assertEqual(m.rr('RR_OWNED'), 0)

    def test_failed_rollover_does_not_reuse_a_previous_write_count(self):
        m = Recorder()
        self.assertEqual(m.command(1), 0)
        self.assertEqual(m.pump(), 0)
        m.write(m.s('RW_DATA_BYTES'), m.s('RW_MAX_DATA'))
        m.write(m.s('RW_NUMBER'), 9999)
        m.rr('RR_PRODUCED', 65536)
        self.assertEqual(m.pump(), m.s('RW_NO_NAME'))
        for _ in range(4):
            m.pump()
        self.assertEqual(m.field('RC_DROPPED'), 65536)
        self.assertEqual(m.rr('RR_CONSUMED'), 65536)
        self.assertEqual(m.field('RC_ERROR'), m.s('RW_NO_NAME'))

    def test_next_recording_uses_a_new_file_and_resets_stream_counters(self):
        m = Recorder()
        for index in (1, 2):
            self.assertEqual(m.command(1), 0)
            self.assertEqual(m.pump(), 0)
            m.capture([0x12345678] * 1000)
            self.assertEqual(m.pump(), 0)
            self.assertEqual(m.finish(), 0)
            self.assertEqual(m.field('RW_NUMBER'), index)
            self.assertEqual(m.field('RW_DATA_BYTES'), 4000)
        self.assertEqual(len(m.files), 2)

    def test_terminal_capture_faults_write_a_labelled_cue_without_inventing_lost_pcm(self):
        for failure, reason, label in (('foreign', 2, b'Capture lost'),):   # a late read is no longer terminal
            m = Recorder()
            m.command(1)
            m.pump()
            m.capture([0x12345678] * 1000, elapsed=20)
            m.pump()
            m.info(3, m.s('RR_INPUT'))
            m.tick(m.tick() + m.s('RR_MIN_TICKS'))     # the next read that is due sees it
            for _ in range(8):
                m.pump()
                if not m.field('RC_ACTIVE'):
                    break
            self.assertNotEqual(m.field('RC_ERROR'), 0)
            self.assertEqual(m.field('RW_MARKER'), reason)
            data = bytes(m.files['SD:Recordings/REC0001.WAV'])
            self.assertEqual(data[12:16], b'cue ')
            self.assertIn(label + b'\0', data[:512])
            with wave.open(io.BytesIO(data)) as wav:
                self.assertEqual(wav.readframes(wav.getnframes()), pcm([0x12345678] * wav.getnframes()))
            self.assertEqual(struct.unpack_from('<I', data, 44)[0], (len(data) - 512) // 4)


if __name__ == '__main__':
    unittest.main()
