"""The IFX sleep controller in native ARM, over generated memory."""
from functools import lru_cache
import struct
import unittest

from tools.patch import script_hooks
from tools.patch.test_script_vm import contract_data, UNICORN_AVAILABLE

if UNICORN_AVAILABLE:
    import unicorn
    from unicorn import arm_const as arm


@lru_cache(None)
def runtime(build):
    return script_hooks.build(contract_data()['include'], build=build)


class Controller:
    def __init__(self, build='hacktribe', patched=True, corrupt=False):
        self.built = runtime(build)
        self.s = self.built.symbols
        self.uc = unicorn.Uc(unicorn.UC_ARCH_ARM, unicorn.UC_MODE_ARM)
        self.uc.ctl_set_cpu_model(arm.UC_CPU_ARM_926)
        self.uc.mem_map(0xC0000000, 0x1000000)
        for at, data in self.built.sections:
            self.uc.mem_write(at, data)
        self.state = self.s['IFX_QUIET']
        self.uc.mem_write(self.state, b'\xff' * self.s['IQ_BYTES'])
        self.pattern = 0xC0A00000
        self.write(self.s['SC_PATPTR'], self.pattern)
        self.dsp = {}
        self.writes = []
        self.transfers = []
        self.offs = []
        self.pairs = set()
        self.corrupt = corrupt
        self.failed_read = False
        self.failed_voice_read = False
        self.header_read_fault = None
        self.voice_read_limit = None
        self.voice_reads = []
        if patched:
            self.write(self.s['IQ_MARK'], self.s['IQ_MARK_WORD'])
        self.stub(self.s['HW_DSP_WRITE'], self.host_write)
        self.stub(self.s['IQ_DSP_READ'], self.host_read)
        self.stub(self.s['SC_PART_OBJ'], self.part_object)
        self.stub(self.s['IQ_PART_OFF'], self.part_off)
        if build != 'synth':
            self.stub(self.s['IQ_OWNS'], self.owns)
            self.stub(self.s['IQ_PAIRED'], self.paired)
        for p in range(16):
            obj = self.obj(p)
            self.uc.mem_write(obj + self.s['IQ_PARTNO'], bytes([p]))
        self.uc.mem_write(self.s['IQ_NOTE_BACK'], bytes.fromhex('7040bde8'))
        self.now(10000)

    def read(self, at):
        return struct.unpack('<I', self.uc.mem_read(at, 4))[0]

    def write(self, at, value):
        self.uc.mem_write(at, struct.pack('<I', value & 0xFFFFFFFF))

    def dsp_word(self, at):
        return struct.unpack('<I', bytes(self.dsp.get(at + i, 0) for i in range(4)))[0]

    def regs(self):
        return [self.uc.reg_read(arm.UC_ARM_REG_R0 + i) for i in range(4)]

    def stub(self, at, callback):
        self.uc.mem_write(at, bytes.fromhex('1eff2fe1'))
        self.uc.hook_add(unicorn.UC_HOOK_CODE, lambda *_: callback(), begin=at, end=at)

    def host_write(self):
        target, source, count, _ = self.regs()
        data = bytes(self.uc.mem_read(source, count * 2))
        self.writes.append((target, data))
        self.transfers.append(('write', target, len(data)))
        if count < 16:
            return      # the firmware's host write (red 0xC0014C34) returns without a transfer below 16 halfwords
        for i, value in enumerate(data):
            self.dsp[target + i] = value

    def host_read(self):
        source, target, count, width = self.regs()
        self.transfers.append(('read', source, count * 2))
        assert width == 2
        voice = 0xFF900EAC <= source < 0xFF900EAC + 24 * 0x68
        if voice:
            self.voice_reads.append((source, count))
            if self.failed_voice_read:
                return
        if self.failed_read:
            return
        data = bytearray(self.dsp.get(source + i, 0) for i in range(count * 2))
        if self.corrupt and self.s['IQ_DSP_CODE'] <= source < self.s['IQ_DSP_STATE']:
            data[0] ^= 1
        if source == self.s['IQ_DSP_STATE'] and count == 4:
            if self.header_read_fault == 'corrupt':
                data[0] ^= 1
            elif self.header_read_fault == 'truncated':
                data = data[:2]
        if voice and self.voice_read_limit is not None:
            data = data[:self.voice_read_limit]
        self.uc.mem_write(target, bytes(data))

    def voice(self, index, part, active=True):
        for offset, value in ((0, int(active)), (100, 2 * part)):
            at = 0xFF900EAC + index * 0x68 + offset
            for byte, value in enumerate(struct.pack('<I', value)):
                self.dsp[at + byte] = value

    def obj(self, part):
        return 0xC0800000 + 0x200 * part

    def part_object(self):
        p = self.uc.reg_read(arm.UC_ARM_REG_R0)
        self.uc.reg_write(arm.UC_ARM_REG_R0, self.obj(p))

    def part_off(self):
        p, pair, *_ = self.regs()
        self.offs.append((p, pair))

    def owns(self):
        obj = self.uc.reg_read(arm.UC_ARM_REG_R0)
        p = (obj - self.obj(0)) // 0x200
        self.uc.reg_write(arm.UC_ARM_REG_R0, int(not (p & 1 and p - 1 in self.pairs)))

    def paired(self):
        obj = self.uc.reg_read(arm.UC_ARM_REG_R0)
        self.uc.reg_write(arm.UC_ARM_REG_R0, int((obj - self.obj(0)) // 0x200 in self.pairs))

    def call(self, symbol, *args):
        self.uc.reg_write(arm.UC_ARM_REG_SP, 0xC0FF0000)
        self.uc.reg_write(arm.UC_ARM_REG_LR, 0xC0FE0000)
        for i, value in enumerate(args):
            self.uc.reg_write(arm.UC_ARM_REG_R0 + i, value)
        self.uc.emu_start(self.s[symbol], 0xC0FE0000, count=2000000)
        if self.uc.reg_read(arm.UC_ARM_REG_PC) != 0xC0FE0000:
            raise AssertionError(f'{symbol} did not return')

    def now(self, value):
        self.write(self.s['OS_TICKS'], value)

    def mute(self, part, muted=True):
        self.uc.mem_write(self.pattern + 0x805 + part * 0x330, bytes([int(muted)]))

    def quiet(self, part, value=240000):
        at = self.s['IQ_DSP_STATE'] + 0x100 + 4 * part
        for i, byte in enumerate(struct.pack('<I', value)):
            self.dsp[at + i] = byte

    def tick(self):
        self.call('ifx_quiet_tick')

    def stereo(self, part):
        self.pairs.add(part)
        self.uc.mem_write(self.obj(part) + 0x39, b'\x03')


@unittest.skipUnless(UNICORN_AVAILABLE, 'Unicorn is required')
class NativeController(unittest.TestCase):
    def test_ready_halfword_is_published_only_after_the_header_reads_back(self):
        for build in ('hacktribe', 'stock', 'synth'):
            with self.subTest(build=build):
                c = Controller(build)
                c.tick()
                flag = c.s['IQ_DSP_STATE'] + 0x30
                writes = [(at, data) for at, data in c.writes if at == flag]
                self.assertEqual(writes[0], (flag, struct.pack('<II', 1, 0) + bytes(24)))
                published = c.transfers.index(('write', flag, 32))
                read_back = c.transfers.index(('read', c.s['IQ_DSP_STATE'], 8))
                header_write = c.transfers.index(('write', c.s['IQ_DSP_STATE'], 32))
                self.assertLess(header_write, read_back)
                self.assertLess(read_back, published)
                self.assertFalse(any(kind == 'write' and (c.s['IQ_DSP_CODE'] <= address <= c.s['IQ_DSP_STATE'])
                                     for kind, address, _ in c.transfers[published + 1:]))
                self.assertEqual(c.read(c.state + c.s['IQ_READY']), 1)

    def test_every_host_write_is_long_enough_to_reach_the_dsp(self):
        for build in ('hacktribe', 'stock', 'synth'):
            with self.subTest(build=build):
                c = Controller(build)
                c.tick()
                c.mute(3)
                c.now(15000)
                c.tick()
                self.assertTrue(all(len(data) >= 32 for _, data in c.writes))
                code, state = c.s['IQ_DSP_CODE'], c.s['IQ_DSP_STATE']
                self.assertEqual((c.dsp_word(state), c.dsp_word(state + 4)), (c.dsp_word(code), c.dsp_word(code + 4)))
                self.assertEqual(c.dsp_word(state + 0x30), 1)
                self.assertEqual(c.dsp_word(state + 0x34), 1 << 3)

    def test_newly_eligible_parts_reach_the_dsp_one_per_tick(self):
        # A new mask bit costs the DSP an extra store; 16 at once in an IFX ramp sample exceed its budget.
        for build in ('hacktribe', 'stock', 'synth'):
            with self.subTest(build=build):
                c = Controller(build)
                c.tick()
                for part in range(16):
                    c.mute(part)
                c.now(15000)
                masks = []
                for _ in range(17):
                    c.tick()
                    masks.append(c.dsp_word(c.s['IQ_DSP_STATE'] + 0x34))
                self.assertEqual(masks, [(2 << n) - 1 for n in range(16)] + [0xFFFF])

    def test_bad_header_readback_never_arms_or_sleeps(self):
        for build in ('hacktribe', 'stock', 'synth'):
            for mode in ('corrupt', 'truncated'):
                with self.subTest(build=build, fault=mode):
                    c = Controller(build)
                    c.header_read_fault = mode
                    c.tick()
                    self.assertEqual(c.read(c.state + c.s['IQ_READY']), 2)
                    flag = c.s['IQ_DSP_STATE'] + 0x30
                    self.assertFalse(any(at == flag for at, _ in c.writes))
                    c.mute(0)
                    c.quiet(0)
                    c.now(20000)
                    c.tick()
                    self.assertEqual(c.offs, [])
                    self.assertFalse(any(at == flag for at, _ in c.writes))

    def test_busy_helper_preserves_stack_and_callee_registers(self):
        c = Controller()
        c.voice(23, 15)
        for i in range(4, 12):
            c.uc.reg_write(arm.UC_ARM_REG_R0 + i, 0x12340000 + i)
        before = [c.uc.reg_read(arm.UC_ARM_REG_R0 + i) for i in range(4, 12)]
        c.call('ifx_quiet_busy')
        self.assertEqual(c.uc.reg_read(arm.UC_ARM_REG_R0), 1 << 15)
        self.assertEqual(c.uc.reg_read(arm.UC_ARM_REG_SP), 0xC0FF0000)
        self.assertEqual([c.uc.reg_read(arm.UC_ARM_REG_R0 + i) for i in range(4, 12)], before)

    def test_partial_gate_or_routing_reads_block_sleep(self):
        for limit in (2, 102):
            with self.subTest(bytes_read=limit):
                c = Controller()
                c.tick()
                c.mute(0)
                c.now(15000)
                c.tick()
                c.quiet(0)
                c.voice(0, 0)
                c.voice_read_limit = limit
                c.now(15040)
                c.tick()
                self.assertEqual(c.offs, [])

    def test_active_voice_blocks_its_part_until_the_gate_is_zero(self):
        for build in ('hacktribe', 'stock', 'synth'):
            with self.subTest(build=build):
                c = Controller(build)
                c.tick()
                c.mute(3)
                c.now(15000)
                c.tick()
                c.quiet(3)
                c.voice(0, 3)
                c.now(15040)
                c.tick()
                self.assertEqual(c.offs, [])
                self.assertEqual(len(c.voice_reads), 24)
                c.voice(0, 3, False)
                c.now(15080)
                c.tick()
                self.assertEqual(c.offs, [(3, 0)])

    def test_failed_voice_read_and_invalid_routing_never_sleep(self):
        for mode in ('failed', 'odd', 'outside'):
            with self.subTest(mode=mode):
                c = Controller()
                c.tick()
                c.mute(0)
                c.now(15000)
                c.tick()
                c.quiet(0)
                if mode == 'failed':
                    c.failed_voice_read = True
                else:
                    c.voice(0, 0)
                    route = 1 if mode == 'odd' else 32
                    for byte, value in enumerate(struct.pack('<I', route)):
                        c.dsp[0xFF900EAC + 100 + byte] = value
                c.now(15040)
                c.tick()
                self.assertEqual(c.offs, [])

    def test_voice_bank_is_read_once_only_when_a_part_can_sleep(self):
        c = Controller()
        c.tick()
        c.mute(0)
        c.mute(3)
        c.now(15000)
        c.tick()
        c.quiet(0, 239999)
        c.quiet(3, 239999)
        c.now(15040)
        c.tick()
        self.assertEqual(c.voice_reads, [])
        c.quiet(0)
        c.quiet(3)
        c.now(15080)
        c.tick()
        self.assertEqual(c.offs, [(0, 0), (3, 0)])
        self.assertEqual(len(c.voice_reads), 24)
        self.assertTrue(all(count == 52 for _, count in c.voice_reads))
        c.tick()
        self.assertEqual(len(c.voice_reads), 24)

    def test_stereo_partner_active_voice_blocks_both_parts(self):
        c = Controller()
        c.stereo(0)
        c.tick()
        c.mute(0)
        c.mute(1)
        c.now(15000)
        c.tick()
        c.quiet(0)
        c.quiet(1)
        c.voice(7, 1)
        c.now(15040)
        c.tick()
        self.assertEqual(c.offs, [])
        c.voice(7, 1, False)
        c.now(15080)
        c.tick()
        self.assertEqual(c.offs, [(0, 1)])

    def test_requires_mute_note_age_and_current_quiet_counter(self):
        for build in ('hacktribe', 'stock', 'synth'):
            with self.subTest(build=build):
                c = Controller(build)
                c.tick()
                c.mute(0)
                c.quiet(0)
                c.now(14999)
                c.tick()
                self.assertEqual(c.offs, [])
                c.now(15000)
                c.tick()
                self.assertEqual(c.offs, [], 'a newly eligible bit cannot consume a stale counter')
                c.now(15040)
                c.quiet(0, 239999)
                c.tick()
                self.assertEqual(c.offs, [])
                c.quiet(0)
                c.now(15080)
                c.tick()
                self.assertEqual(c.offs, [(0, 0)])
                c.tick()
                self.assertEqual(c.offs, [(0, 0)])

    def test_upload_is_verified_before_activation_and_happens_once(self):
        c = Controller()
        c.tick()
        uploads = [data for at, data in c.writes if at == c.s['IQ_DSP_CODE']]
        self.assertEqual(len(uploads), 1)
        activation = [i for i, (at, data) in enumerate(c.writes) if at == c.s['IQ_DSP_STATE'] and len(data) == 32]
        self.assertEqual(len(activation), 1)
        self.assertEqual(c.writes[activation[0]][1], uploads[0][:8] + bytes(24))
        c.tick()
        self.assertEqual(len([1 for at, _ in c.writes if at == c.s['IQ_DSP_CODE']]), 1)
        broken = Controller(corrupt=True)
        broken.tick()
        self.assertFalse(any(at == broken.s['IQ_DSP_STATE'] for at, _ in broken.writes))

    def test_pending_effect_reset_prevents_part_sleep(self):
        c = Controller()
        c.tick()
        c.mute(0)
        c.now(15000)
        c.tick()
        c.quiet(0)
        for i, value in enumerate(struct.pack('<I', 1)):
            c.dsp[c.s['IQ_DSP_STATE'] + 0x18 + i] = value
        c.now(15040)
        c.tick()
        self.assertEqual(c.offs, [])
        for i in range(4):
            c.dsp[c.s['IQ_DSP_STATE'] + 0x18 + i] = 0
        c.tick()
        self.assertEqual(c.offs, [(0, 0)])

    def test_without_patch_or_failed_counter_read_never_sleeps(self):
        c = Controller(patched=False)
        c.tick()
        self.assertEqual(c.writes, [])
        c = Controller()
        c.tick()
        c.mute(0)
        c.now(15000)
        c.tick()
        c.quiet(0)
        c.failed_read = True
        c.now(15040)
        c.tick()
        self.assertEqual(c.offs, [])

    def test_pattern_change_restarts_the_note_wait(self):
        c = Controller()
        c.tick()
        c.mute(0)
        c.quiet(0)
        c.now(15000)
        c.tick()
        c.pattern += 0x4000
        c.write(c.s['SC_PATPTR'], c.pattern)
        c.mute(0)
        c.now(15040)
        c.tick()
        c.now(19000)
        c.tick()
        self.assertEqual(c.offs, [])

    def test_pattern_number_change_at_the_same_pointer_restarts_the_wait(self):
        c = Controller()
        c.tick()
        c.mute(0)
        c.quiet(0)
        c.now(15000)
        c.tick()
        c.write(c.s['HW_PATTERN'], 1)
        c.now(15040)
        c.tick()
        self.assertEqual(c.offs, [])

    def test_stereo_requires_both_parts_and_one_call_owns_the_pair(self):
        c = Controller()
        c.stereo(0)
        c.tick()
        c.mute(0)
        c.quiet(0)
        c.quiet(1)
        c.now(15000)
        c.tick()
        c.now(15040)
        c.tick()
        self.assertEqual(c.offs, [])
        c.mute(1)
        c.tick()
        c.now(15080)
        c.quiet(1, 200000)
        c.tick()
        self.assertEqual(c.offs, [])
        c.quiet(1)
        c.now(15120)
        c.tick()
        self.assertEqual(c.offs, [(0, 1)])
        c.now(15160)
        c.call('ifx_quiet_note_hook', c.obj(1), 0, 0)
        self.assertEqual(c.read(c.state + c.s['IQ_SLEEP']) & 3, 0)
        c.tick()
        self.assertEqual(c.offs, [(0, 1)])

    def test_note_hook_preserves_registers_and_flags_and_restarts_the_wait(self):
        for build in ('hacktribe', 'stock', 'synth'):
            with self.subTest(build=build):
                c = Controller(build)
                c.tick()
                c.mute(0)
                c.now(15000)
                c.tick()
                c.quiet(0)
                c.now(15040)
                c.tick()
                self.assertEqual(c.offs, [(0, 0)])
                c.now(15100)
                for i in range(13):
                    c.uc.reg_write(arm.UC_ARM_REG_R0 + i, 0x12340000 + i)
                c.uc.reg_write(arm.UC_ARM_REG_R0, c.obj(0))
                c.uc.reg_write(arm.UC_ARM_REG_CPSR, 0xA0000013)
                before = [c.uc.reg_read(arm.UC_ARM_REG_R0 + i) for i in range(13)]
                c.call('ifx_quiet_note_hook')
                self.assertEqual([c.uc.reg_read(arm.UC_ARM_REG_R0 + i) for i in range(13)], before)
                self.assertEqual(c.uc.reg_read(arm.UC_ARM_REG_CPSR), 0xA0000013)
                self.assertEqual(c.read(c.state + c.s['IQ_LAST']), 15100)
                self.assertEqual(c.read(c.state + c.s['IQ_SLEEP']) & 1, 0)
                c.tick()
                self.assertEqual(c.offs, [(0, 0)])


if __name__ == '__main__':
    unittest.main()
