"""The WAV player's CommandTask half (player.s) on a synthetic DSP ring, card and heap."""
from pathlib import Path
import random
import re
import struct
import unittest

from tools.patch import player, recording_dsp
from tools.patch.arm import assemble
from tools.patch.script_hooks import PLAYER, PLAYER_END
try:
    from unicorn import UC_ARCH_ARM, UC_HOOK_CODE, UC_MODE_ARM, Uc
    from unicorn.arm_const import (UC_ARM_REG_CPSR, UC_ARM_REG_LR, UC_ARM_REG_PC, UC_ARM_REG_R0, UC_ARM_REG_R1,
                                   UC_ARM_REG_R2, UC_ARM_REG_R3, UC_ARM_REG_R4, UC_ARM_REG_R12, UC_ARM_REG_SP)
    UNICORN = True
except ImportError:
    UNICORN = False

HERE = Path(__file__).parent
CODE, DATA, HEAP, STACK, RETURN = 0x100000, 0x210000, 0x400000, 0x3F0000, 0x3FF000
EQUATES = dict(PLAYER=DATA, MENU_STATE=DATA + 0x1000, SCREEN_MANAGER=DATA + 0x2000, REC_SD_INPUT=DATA + 0x3000,
               REC_SD_DETECT=0x10, OS_TICKS=DATA + 0x4000, LIST_PATH=DATA + 0x5000, MENU_SCREEN=45, RR_PORT=100,
               RR_AS_READ=0, FF_FSIZE=12, FS_OPEN=1, FS_READ=2, FS_LSEEK=3, FS_CLOSE=4, M_LEVEL=8, M_STATUS=12,
               M_SPLASH_OPEN=16, M_IS_STEP=17, M_SPLASH_SEL=20, M_TITLE=0x40, M_VALUE=0x60)
MODELS = ['card_call', 'rec_reader_fetch', 'rec_reader_write', 'model_alloc', 'model_free', 'nr_enabled']
UNUSED = ['menu_text_splash_status', 'menu_text_splash_pick', 'menu_brw_mode', 'menu_value_splash_page', 'menu_value_done',
          'menu_keys_done', 'menu_show', 'nr_card_action', 'splash_pick']


def cut(name, first, last):
    """The lines of a source from one label up to another."""
    text = (HERE / name).read_text()
    return text[re.search(rf'^{first}:', text, re.M).start():re.search(rf'^{last}:', text, re.M).start()]


def program():
    equates = ''.join(f'.equ {name}, {value:#x}\n' for name, value in EQUATES.items())
    stubs = ''.join(f'{name}:\n    bx lr\n' for name in MODELS + UNUSED)
    helpers = (cut('script_glide.s', 'glide_divide', 'glide_value') + cut('recording_format.s', 'nr_text_copy', 'nr_menu_text')
               + cut('script_menu.s', 'menu_copy16', 'menu_export_custom') + cut('script_menu.s', 'menu_dec', 'menu_powers')
               + '\nmenu_powers:\n    .word 10000000, 1000000, 100000, 10000, 1000, 100, 10, 1\n.pool\n')
    source = equates + stubs + helpers + player.source()
    return assemble(source.replace('=MG_ALLOC', '=model_alloc').replace('=MG_FREE', '=model_free'), origin=CODE)


def wav(data, channels=2, rate=48000, bits=16, tag=1, size=None, before=b''):
    align = channels * bits // 8
    head = struct.pack('<HHIIHH', tag if tag != 0xFFFE else 0xFFFE, channels, rate, rate * align, align, bits)
    if tag == 0xFFFE:
        head += struct.pack('<HHI', 22, bits, 3) + struct.pack('<H', 1) + bytes.fromhex('000000001000800000aa00389b71')
    body = b'WAVE' + before + b'fmt ' + struct.pack('<I', len(head)) + head
    body += b'data' + struct.pack('<I', len(data) if size is None else size) + data
    return b'RIFF' + struct.pack('<I', len(body)) + body


def noise(count, seed=1):
    return random.Random(seed).randbytes(count)


class Player:
    built = None

    def __init__(self, content=b''):
        Player.built = Player.built or program()
        self.symbols = Player.built.symbols
        self.uc = Uc(UC_ARCH_ARM, UC_MODE_ARM)
        self.uc.mem_map(0x100000, 0x400000)
        for address, data in Player.built.sections:
            self.uc.mem_write(address, data)
        for name in MODELS:
            address = self.symbols[name]
            self.uc.hook_add(UC_HOOK_CODE, lambda uc, at, size, data, call=getattr(self, name): call(), begin=address, end=address)
        self.content, self.position, self.open, self.fail_read = content, 0, 0, None
        self.blocks, self.memory_left, self.enabled, self.port_dead = 0, True, 1, False
        self.dsp = {self.s('PL_CONTROL'): 0, self.s('PL_POINTER'): 0x12345678, self.s('PL_POINTER') + 4: 77}
        self.ring = bytearray(self.s('PL_RING_BYTES'))
        self.out = bytearray()
        self.play(0)

    def s(self, name):
        return self.symbols[name]

    def reg(self, register, value=None):
        if value is None:
            return self.uc.reg_read(register)
        self.uc.reg_write(register, value & 0xFFFFFFFF)

    def read(self, address):
        return struct.unpack('<I', self.uc.mem_read(address, 4))[0]

    def write(self, address, value):
        self.uc.mem_write(address, struct.pack('<I', value & 0xFFFFFFFF))

    def field(self, name, value=None):
        if value is not None:
            self.write(DATA + self.s(name), value)
        return self.read(DATA + self.s(name))

    def call(self, name, r0=0, r4=0):
        for register, value in ((UC_ARM_REG_SP, STACK), (UC_ARM_REG_LR, RETURN), (UC_ARM_REG_R0, r0), (UC_ARM_REG_R4, r4),
                                (UC_ARM_REG_CPSR, 0x13)):
            self.reg(register, value)
        self.uc.emu_start(self.s(name), RETURN)
        assert self.reg(UC_ARM_REG_PC) == RETURN and self.reg(UC_ARM_REG_SP) == STACK
        assert not self.reg(UC_ARM_REG_CPSR) & 0xC0
        return self.reg(UC_ARM_REG_R0)

    # the models: FatFs behind card_call, the host port, the heap
    def card_call(self):
        function, buffer, count = self.reg(UC_ARM_REG_R12), self.reg(UC_ARM_REG_R1), self.reg(UC_ARM_REG_R2)
        result = 0
        if function == 1:
            self.path = bytes(self.uc.mem_read(buffer, 64)).split(b'\0')[0].decode()
            self.position, self.open = 0, self.open + 1
            self.write(self.reg(UC_ARM_REG_R0) + EQUATES['FF_FSIZE'], len(self.content))
        elif function == 2:
            if self.fail_read is not None and self.position >= self.fail_read:
                result = 1
            else:
                data = self.content[self.position:self.position + count]
                self.uc.mem_write(buffer, data)
                self.position += len(data)
                self.write(self.reg(UC_ARM_REG_R3), len(data))
        elif function == 3:
            self.position = buffer
        else:
            self.open -= 1
        self.reg(UC_ARM_REG_R0, result)

    def rec_reader_write(self):
        address, source, count = self.reg(UC_ARM_REG_R0), self.reg(UC_ARM_REG_R1), self.reg(UC_ARM_REG_R2) * 2
        assert count <= self.s('PC_PIECE')
        data, base = bytes(self.uc.mem_read(source, count)), self.s('PL_RING')
        if address == self.s('PL_CONTROL'):
            self.dsp[address] = struct.unpack('<I', data)[0]
        else:
            assert base <= address and address + count <= base + len(self.ring)
            self.ring[address - base:address - base + count] = data

    def rec_reader_fetch(self):
        address, target = self.reg(UC_ARM_REG_R0), self.reg(UC_ARM_REG_R1)
        if self.port_dead:
            self.write(self.reg(UC_ARM_REG_R4) + EQUATES['RR_PORT'], 1)
            return
        for index in range(self.reg(UC_ARM_REG_R2) // 2):
            self.write(target + 4 * index, self.dsp[address + 4 * index])

    def model_alloc(self):
        self.blocks += self.memory_left
        self.reg(UC_ARM_REG_R0, HEAP + 8 if self.memory_left else 0)

    def model_free(self):
        assert self.reg(UC_ARM_REG_R0) == HEAP + 8
        self.blocks -= 1

    def nr_enabled(self):
        self.reg(UC_ARM_REG_R0, self.enabled)

    # the DSP's player (recording_dsp.s) at full level
    def play(self, frames):
        control, base = self.dsp[self.s('PL_CONTROL')], self.s('PL_RING')
        pointer, empty = self.s('PL_POINTER'), self.s('PL_POINTER') + 4
        if not control & 0x80000000:
            self.dsp[pointer] = base
            return
        for _ in range(frames):
            if (self.dsp[pointer] >> 5) & 0xFFFF == control & 0xFFFF and not self.dsp[pointer] & 31:
                self.dsp[empty] += 1
                self.out += bytes(4)
                continue
            at = self.dsp[pointer] - base
            self.out += self.ring[at:at + 4]
            self.dsp[pointer] = base + (at + 4) % len(self.ring)

    def start(self, path='SD:Recordings/REC0001.WAV'):
        self.call('pl_init')
        self.uc.mem_write(DATA + self.s('PL_PATH'), path.encode() + b'\0')
        self.field('PL_REQUEST', 1)
        self.call('player_service')

    def run(self, frames=960, steps=2000):
        for _ in range(steps):
            if not self.field('PL_PHASE'):
                return
            self.play(frames)
            self.call('player_service')
        raise AssertionError('the playback does not end')

    def released(self):
        return self.blocks == 0 and self.open == 0 and not self.dsp[self.s('PL_CONTROL')] >> 16 and not self.field('PL_CONTEXT')


@unittest.skipUnless(UNICORN, 'Unicorn is required for the WAV player')
class PlayerTests(unittest.TestCase):
    def heard(self, machine, expected):
        self.assertEqual(bytes(machine.out[:len(expected)]), expected)
        self.assertFalse(any(machine.out[len(expected):]))

    def test_a_stereo_file_longer_than_the_ring_reaches_the_dsp_unchanged(self):
        data = noise(4 * 144_003)
        m = Player(wav(data, before=b'JUNK' + struct.pack('<I', 479) + bytes(480)))
        m.start()
        self.assertEqual((m.field('PL_PHASE'), m.field('PL_TOTAL'), m.path), (1, 144_003, 'SD:Recordings/REC0001.WAV'))
        m.run()
        self.heard(m, data)
        self.assertEqual((m.field('PL_ERROR'), m.field('PL_GAPS')), (0, 0))
        self.assertTrue(m.released())

    def test_a_mono_file_plays_on_both_channels(self):
        data = noise(2 * 120_001)
        m = Player(wav(data, channels=1))
        m.start()
        m.run()
        self.heard(m, b''.join(data[i:i + 2] * 2 for i in range(0, len(data), 2)))
        self.assertEqual(m.field('PL_TOTAL'), 120_001)
        self.assertTrue(m.released())

    def test_files_of_another_format_are_refused_with_their_reason(self):
        data = noise(4096)
        cases = [('PL_E_RATE', wav(data, rate=44100)), ('PL_E_BITS', wav(data, bits=24)), ('PL_E_BITS', wav(data, tag=3)),
                 ('PL_E_CHANNELS', wav(data, channels=3)), ('PL_E_EMPTY', wav(b'')), ('PL_E_NOT_WAV', noise(4096)),
                 ('PL_E_NOT_WAV', b''), ('PL_E_NOT_WAV', wav(data)[:30]), ('PL_E_NOT_WAV', b'RIFF\0\0\0\0WAVE' + b'LIST' + bytes(4) * 900)]
        for error, content in cases:
            with self.subTest(error=error, size=len(content)):
                m = Player(content)
                m.start()
                self.assertEqual((m.field('PL_PHASE'), m.field('PL_ERROR')), (0, m.s(error)))
                self.assertTrue(m.released())
                m.play(100)
                self.assertFalse(m.out)

    def test_the_extensible_header_and_open_sizes_are_accepted(self):
        data = noise(4 * 5000)
        for content in (wav(data, tag=0xFFFE), wav(data, size=0), wav(data, size=0xFFFFFFFF), wav(data, size=len(data) + 4000)):
            m = Player(content)
            m.start()
            self.assertEqual(m.field('PL_TOTAL'), 5000)
            m.run()
            self.heard(m, data)

    def test_stop_silences_the_dsp_and_a_new_start_begins_at_the_first_sample(self):
        data = noise(4 * 100_000)
        m = Player(wav(data))
        m.start()
        for _ in range(20):
            m.play(960)
            m.call('player_service')
        self.assertEqual(m.field('PL_POSITION'), 19_200)
        m.field('PL_REQUEST', 2)
        m.call('player_service')
        self.assertEqual((m.field('PL_PHASE'), m.field('PL_ERROR')), (0, 0))
        self.assertTrue(m.released())
        m.play(1)
        m.out.clear()
        m.start()
        m.run()
        self.heard(m, data)

    def test_a_start_while_a_file_plays_replaces_it(self):
        first, second = noise(4 * 60_000), noise(4 * 30_000, 2)
        m = Player(wav(first))
        m.start()
        m.play(5000)
        m.content = wav(second)
        m.field('PL_REQUEST', 1)
        m.call('player_service')
        self.assertEqual((m.blocks, m.open, m.field('PL_TOTAL')), (1, 1, 30_000))

    def test_a_pulled_card_and_a_read_error_end_the_playback(self):
        for error in ('PL_E_NO_CARD', 'PL_E_CARD'):
            m = Player(wav(noise(4 * 300_000)))
            m.start()
            m.play(48_000)
            if error == 'PL_E_NO_CARD':
                m.write(EQUATES['REC_SD_INPUT'], EQUATES['REC_SD_DETECT'])
            else:
                m.fail_read = 0
            m.call('player_service')
            self.assertEqual((m.field('PL_PHASE'), m.field('PL_ERROR')), (0, m.s(error)))
            self.assertTrue(m.released())

    def test_the_level_scales_and_never_reads_as_stop(self):
        m = Player(wav(noise(4 * 200_000)))
        m.start()
        for level, expected in ((100, 0x8000), (50, 0x10000 - 8192), (1, 0x10000 - 3), (0, 0xFFFF)):
            m.field('PL_LEVEL', level)
            m.call('player_service')
            self.assertEqual(m.dsp[m.s('PL_CONTROL')] >> 16, expected)
        self.assertEqual(m.field('PL_PHASE'), 1)

    def test_a_late_step_leaves_a_counted_gap_and_no_wrong_sample(self):
        data = noise(4 * 150_000)
        m = Player(wav(data))
        m.start()
        filled = 4 * m.s('PC_BLOCK') // 4
        m.play(filled + 100)
        m.call('player_service')
        self.assertEqual(m.field('PL_GAPS'), 100)
        m.run()
        self.assertEqual(bytes(m.out[:4 * filled]), data[:4 * filled])
        self.assertEqual(bytes(m.out[4 * (filled + 100):4 * (150_000 + 100)]), data[4 * filled:])

    def test_missing_memory_a_missing_tap_and_a_dead_port_are_reported(self):
        for error, change in (('PL_E_MEMORY', dict(memory_left=False)), ('PL_E_DSP', dict(enabled=0)), ('PL_E_DSP', dict(port_dead=True))):
            m = Player(wav(noise(40_000)))
            for name, value in change.items():
                setattr(m, name, value)
            m.start()
            self.assertEqual((m.field('PL_PHASE'), m.field('PL_ERROR')), (0, m.s(error)))
            self.assertTrue(m.released())

    def test_data_utility_ends_the_playback(self):
        m = Player(wav(noise(4 * 200_000)))
        m.write(EQUATES['SCREEN_MANAGER'], DATA + 0x6000)
        m.start()
        for screen, phase in ((1, 1), (45, 1), (9, 1), (15, 0)):
            m.write(DATA + 0x6000 + 0x2C, screen)
            m.call('player_service')
            self.assertEqual(m.field('PL_PHASE'), phase)
        self.assertTrue(m.released())

    def test_the_value_line_shows_time_rest_level_and_errors(self):
        m = Player()
        m.call('pl_init')

        def text(**fields):
            for name, value in fields.items():
                m.field(name, value)
            m.call('pl_value_text', r0=DATA + 0x7000, r4=DATA)
            return bytes(m.uc.mem_read(DATA + 0x7000, 32)).split(b'\0')[0].decode()

        self.assertEqual(text(PL_PHASE=1, PL_TOTAL=48000 * 225, PL_POSITION=48000 * 12 + 5), '0:12 -3:32')
        self.assertEqual(text(PL_PHASE=0), 'Stop 3:45')
        self.assertEqual(text(PL_PHASE=3), 'Opening...')
        self.assertEqual(text(PL_PHASE=0, PL_ERROR=m.s('PL_E_RATE')), '48 kHz only')
        m.write(EQUATES['OS_TICKS'], 5000)
        self.assertEqual(text(PL_TURNED=4500, PL_LEVEL=96), 'LEVEL 96')
        m.write(EQUATES['OS_TICKS'], 6000)
        self.assertEqual(text(), '48 kHz only')

    def test_the_public_state_fits_its_ram(self):
        m = Player()
        self.assertEqual(m.s('PL_PATH') + m.s('PL_PATH_BYTES'), PLAYER_END - PLAYER)
        self.assertEqual(recording_dsp.PLAY_RING % 32, 0)


if __name__ == '__main__':
    unittest.main()
