"""Blue recording input, task handoff and mono display over synthetic RAM."""
import unittest
from functools import lru_cache
from tools.patch.test_script_vm import BareMachine, contract_data, UNICORN_AVAILABLE
from tools.patch.test_script_hooks import recording_tap
from tools.patch.card_gate import SD_INPUT


@lru_cache(None)
def runtime():
    from tools.patch.script_hooks import build
    return build(contract_data()['include'], build='synth')


@unittest.skipUnless(UNICORN_AVAILABLE, 'Unicorn is required for recording UI tests')
class BlueRecordingTests(unittest.TestCase):
    def machine(self):
        from tools.patch.script_hooks import MENU_STATE, NATIVE_RECORDING
        b = runtime()
        m = BareMachine(b.vm)
        mapped = [(lo, hi) for lo, hi, _ in m.uc.mem_regions()]
        for at, data in b.sections[len(b.vm.sections):]:
            for page in range(at & ~4095, at + len(data), 4096):
                if not any(lo <= page <= hi for lo, hi in mapped):    # the second code area lies below the VM's pages
                    m.uc.mem_map(page, 4096)
                    mapped.append((page, page + 4095))
            m.uc.mem_write(at, data)
        m.symbols.update(b.symbols)
        m.uc.mem_write(MENU_STATE, bytes(512))
        m.uc.mem_write(NATIVE_RECORDING, b'\xff' * 76)    # as at power-on
        recording_tap(m)
        m.write(MENU_STATE + b.symbols['M_ON'], 1)
        m.uc.mem_map(b.symbols['PANEL'] & ~4095, 4096)
        m.write(b.symbols['PANEL'], m.input + 4096)
        m.uc.mem_map(SD_INPUT & ~4095, 4096)    # 0: a card is in, recording may start
        return m, b

    def packet(self, m, key=0, pressed=1, mark=0):
        m.uc.mem_write(m.input, bytes(12) + bytes([0, key, pressed, 0, 0, 0, 0, mark]))    # byte 12 the class (0: transport), 13 the key
        return m.call('nr_input', m.input)[0]

    def test_shift_record_posts_view_without_starting_or_calling_ui_from_input(self):
        from tools.patch.script_hooks import MENU_STATE, NATIVE_RECORDING
        m, b = self.machine()
        m.uc.mem_write(MENU_STATE + b.symbols['KP_SHIFT'], bytes([1]))
        self.assertEqual(self.packet(m), 1)
        self.assertEqual(m.read(NATIVE_RECORDING + b.symbols['NR_VIEW_REQUEST']), 1)
        self.assertEqual(m.read(NATIVE_RECORDING + b.symbols['NR_REQUEST']), 0)
        self.assertEqual(self.packet(m, pressed=0), 1)
        self.assertEqual(m.read(NATIVE_RECORDING + b.symbols['NR_HELD']), 0)

    def test_record_in_view_leaves_or_stops_and_play_starts_once(self):
        from tools.patch.script_hooks import NATIVE_RECORDING
        m, b = self.machine()
        field = lambda name: m.read(NATIVE_RECORDING + b.symbols[name])
        bound = lambda: m.uc.mem_read(NATIVE_RECORDING + b.symbols['NR_PLAY_BOUND'], 1)[0]
        self.assertEqual(self.packet(m), 0)                     # REC outside the view stays the firmware's
        self.assertEqual(self.packet(m, key=2), 0)              # and so does PLAY
        self.assertEqual(field('NR_REQUEST'), 0)
        m.write(NATIVE_RECORDING + b.symbols['NR_SETUP'], 1)
        self.assertEqual(self.packet(m), 1)                     # REC in the view, idle: leave it, start nothing
        self.assertEqual(field('NR_VIEW_REQUEST'), 4)
        self.assertEqual(field('NR_REQUEST'), 0)
        self.assertEqual(self.packet(m, pressed=0), 1)
        self.assertEqual(self.packet(m, key=1), 0)              # STOP is never ours
        self.assertEqual(self.packet(m, key=2), 1)              # PLAY in the view: start, leave, a PLAY of our own follows
        inject = lambda: m.uc.mem_read(NATIVE_RECORDING + b.symbols['NR_PLAY_INJECT'], 1)[0]
        self.assertEqual(inject(), b.symbols['NR_PLAY_PENDING'])
        self.assertEqual(field('NR_REQUEST'), 1)
        self.assertEqual(field('NR_VIEW_REQUEST'), 4)
        self.assertEqual(bound(), b.symbols['NR_PLAY_WAIT'])
        m.uc.mem_write(NATIVE_RECORDING + b.symbols['NR_PLAY_INJECT'], bytes([2]))    # sent (script_hooks.s:nr_play_inject_frame)
        for pressed in (1, 0):                                  # it reaches the firmware while the key is still held
            self.assertEqual(self.packet(m, key=2, pressed=pressed, mark=b.symbols['PK_MARK']), 0)
        self.assertEqual(inject(), 0)
        self.assertEqual(self.packet(m, key=2, pressed=0), 1)
        self.assertEqual(self.packet(m, key=2), 1)              # busy: no second take
        self.assertEqual(field('NR_REQUEST'), 1)
        self.assertEqual(inject(), b.symbols['NR_PLAY_PENDING'])
        self.assertEqual(self.packet(m, key=2, pressed=0), 1)
        self.assertEqual(self.packet(m), 1)                     # REC in the view stops the take
        self.assertEqual(field('NR_VIEW_REQUEST'), 2)

    def test_without_the_tap_shift_record_goes_on_to_resampling_and_the_firmware(self):
        from tools.patch.script_hooks import MENU_STATE, NATIVE_RECORDING
        m, b = self.machine()
        m.write(b.symbols['NR_TAP_MARK'], 0)
        m.uc.mem_write(MENU_STATE + b.symbols['KP_SHIFT'], bytes([1]))
        self.assertEqual(self.packet(m), 0)
        self.assertEqual(m.read(NATIVE_RECORDING + b.symbols['NR_VIEW_REQUEST']), 0)

    def resampling(self, m, b, step=0, selected=0):
        """RESAMPLING there and looked at, `step` of a take (script_resample.s:RS_STEP) and the source chosen last."""
        from tools.patch.script_hooks import NATIVE_RECORDING, PREVIEW
        m.call('nr_init')
        m.uc.mem_write(PREVIEW, bytes(64))
        m.uc.mem_write(PREVIEW + b.symbols['RS_ON'], bytes([1]))
        m.uc.mem_write(PREVIEW + b.symbols['RS_STEP'], bytes([step]))
        m.write(NATIVE_RECORDING + b.symbols['NR_SELECTED'], selected)

    def test_shift_record_opens_the_source_chosen_last_and_a_resampling_take_keeps_it(self):
        from tools.patch.script_hooks import MENU_STATE, NATIVE_RECORDING
        for step, selected, record in ((0, 0, False), (0, 1, True), (1, 1, False), (2, 1, False)):
            with self.subTest(step=step, selected=selected):
                m, b = self.machine()
                self.resampling(m, b, step, selected)
                m.uc.mem_write(MENU_STATE + b.symbols['KP_SHIFT'], bytes([1]))
                self.assertEqual(self.packet(m), int(record))
                self.assertEqual(m.read(NATIVE_RECORDING + b.symbols['NR_VIEW_REQUEST']), int(record))

    def test_source_page_stands_between_resampling_and_memory_only_with_the_tap_and_no_take(self):
        for step, tap, pages in ((0, True, 3), (0, False, 2), (1, True, 1), (2, True, 1)):
            with self.subTest(step=step, tap=tap):
                m, b = self.machine()
                self.resampling(m, b, step)
                if not tap:
                    m.write(b.symbols['NR_TAP_MARK'], 0)
                self.assertEqual(m.call('menu_count_rs')[0], pages)

    def test_mono_duration_and_recording_page(self):
        from tools.patch.script_hooks import MENU_STATE, NATIVE_RECORDING
        m, b = self.machine()
        m.call('nr_init')
        for field, value in [('NR_PHASE', 1), ('NR_BYTES', 48000 * 2 * 61), ('NR_NUMBER', 42)]:
            m.write(NATIVE_RECORDING + b.symbols[field], value)
        m.write(MENU_STATE + b.symbols['M_LEVEL'], b.symbols['M_LEVEL_RECORD'])
        self.assertEqual(m.call('menu_kind', 0)[0], 76)
        self.assertEqual(m.call('menu_page_count')[0], 1)
        m.call('menu_texts', 0)
        read = lambda name: bytes(m.uc.mem_read(MENU_STATE + b.symbols[name], 32)).split(b'\0')[0]
        self.assertEqual(read('M_TITLE'), b'REC 00:01:01')
        self.assertEqual(read('M_VALUE'), b'REC0042')
        self.assertEqual(b.symbols['RR_CHANNELS'], 1)

    def test_ui_frame_opens_view_and_clears_setup_when_play_leaves_it(self):
        from tools.patch.script_hooks import MENU_STATE, NATIVE_RECORDING
        from unicorn import UC_HOOK_CODE
        from unicorn.arm_const import UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_PC, UC_ARM_REG_LR
        m, b = self.machine()
        page = b.symbols['SCREEN_MANAGER'] & ~4095
        if page != b.symbols['PANEL'] & ~4095:
            m.uc.mem_map(page, 4096)
        for page in {b.symbols['RS_LM'] & ~4095, b.symbols['RS_STATE'] & ~4095}:    # rs_back: no LED manager (0), the menu's level
            if not any(lo <= page <= hi for lo, hi, _ in m.uc.mem_regions()):
                m.uc.mem_map(page, 4096)
        m.write(MENU_STATE + b.symbols['M_LEVEL'], 0)
        m.write(MENU_STATE + b.symbols['M_PAGE'], 3)
        manager = m.input + 8192
        m.write(b.symbols['SCREEN_MANAGER'], manager)
        m.write(manager + 0x20, m.input + 12288)
        switch = b.symbols['SWITCH_SCREEN']
        m.uc.mem_map(switch & ~4095, 4096)
        m.uc.mem_write(switch, bytes.fromhex('1eff2fe1'))
        calls = []
        def native(uc, at, size, data):
            if at == switch:
                calls.append(('screen', uc.reg_read(UC_ARM_REG_R0), uc.reg_read(UC_ARM_REG_R1)))
                m.write(manager + 0x2C, uc.reg_read(UC_ARM_REG_R0))
            else:
                calls.append(('show', uc.reg_read(UC_ARM_REG_R0)))
            uc.reg_write(UC_ARM_REG_PC, uc.reg_read(UC_ARM_REG_LR))
        for at in (switch, b.symbols['menu_show']):
            m.uc.hook_add(UC_HOOK_CODE, native, begin=at, end=at)
        m.uc.mem_write(MENU_STATE + b.symbols['KP_SHIFT'], bytes([1]))
        self.packet(m)
        self.assertEqual(calls, [])
        m.call('nr_view_frame')
        self.assertEqual(calls, [('screen', b.symbols['MENU_SCREEN'], 0), ('show', m.input + 12288)])
        self.assertEqual(m.read(NATIVE_RECORDING + b.symbols['NR_SETUP']), 1)
        self.assertEqual(m.read(NATIVE_RECORDING + b.symbols['NR_VIEW_REQUEST']), 0)
        self.assertEqual(m.read(MENU_STATE + b.symbols['M_LEVEL']), b.symbols['M_LEVEL_RECORD'])
        m.uc.mem_write(MENU_STATE + b.symbols['KP_SHIFT'], bytes([0]))
        self.packet(m, pressed=0)
        calls.clear()
        self.assertEqual(self.packet(m, key=2), 1)              # PLAY posts the take in the input, before the view closes
        self.assertEqual(m.read(NATIVE_RECORDING + b.symbols['NR_REQUEST']), 1)
        m.call('nr_view_frame')
        self.assertEqual(calls, [('screen', 1, 0)])
        self.assertEqual(m.read(NATIVE_RECORDING + b.symbols['NR_SETUP']), 1)    # the PLAY waits for the frame that sees the new screen
        m.call('nr_view_frame')
        self.assertEqual(m.read(NATIVE_RECORDING + b.symbols['NR_SETUP']), 0)
        self.assertEqual([m.read(MENU_STATE + b.symbols[name]) for name in ('M_LEVEL', 'M_PAGE')], [0, 3])   # what MENU shows is back
        self.packet(m, key=2, pressed=0)
        m.uc.mem_write(MENU_STATE + b.symbols['KP_SHIFT'], bytes([1]))
        self.packet(m)
        m.call('nr_view_frame')
        m.uc.mem_write(MENU_STATE + b.symbols['KP_SHIFT'], bytes([0]))
        self.packet(m, pressed=0)
        self.packet(m)
        m.call('nr_view_frame')
        self.assertEqual(m.read(NATIVE_RECORDING + b.symbols['NR_REQUEST']), 2)
        m.write(NATIVE_RECORDING + b.symbols['NR_REQUEST'], 0)
        self.packet(m, pressed=0)
        self.packet(m)
        m.write(manager + 0x2C, 1)
        m.call('nr_view_frame')
        self.assertEqual(m.read(NATIVE_RECORDING + b.symbols['NR_REQUEST']), 0)
        self.assertEqual(m.read(NATIVE_RECORDING + b.symbols['NR_SETUP']), 0)
