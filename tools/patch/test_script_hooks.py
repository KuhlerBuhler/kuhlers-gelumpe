"""Native input and frame hooks over synthetic RAM only."""
import hashlib
import itertools
import json
import pathlib
import struct
import sys
import unittest
import zlib
from functools import lru_cache

ROOT=pathlib.Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path: sys.path.insert(0,str(ROOT))

from tools.patch.test_script_vm import BareMachine, contract_data, blob, UNICORN_AVAILABLE
from tools.patch import load_bar, mfx_switch, script_hooks
from tools.patch.script_hooks import BLECHY_BLOCK, DUG_STATE, KEY_HOLD, KEY_PASS, KNOB_HOLD, MENU_STATE, METER_SENT, PRESS_KEY, RAM_BASE, RUNTIME, SIM_INPUT, SIM_INPUT_END, SITES, TOUCH_LOCK, TOUCH_LOCK_Y, TOUCH_LOCK_Y_END, WORDS, build
READY_SENT=next(f['offset'] for f in contract_data()['pool']['fields'] if f['name']=='readySent')
try:
    from unicorn import UC_HOOK_CODE
    from unicorn.arm_const import UC_ARM_REG_CPSR, UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3, UC_ARM_REG_R4, UC_ARM_REG_R12, UC_ARM_REG_SP, UC_ARM_REG_LR, UC_ARM_REG_PC
except ModuleNotFoundError:
    pass

@lru_cache(None)
def hook_runtime():
    """One build per process: a build takes seconds and the machines of about 100 tests only read it."""
    return build(contract_data()['include'])

class SharedWordTests(unittest.TestCase):
    def test_load_bar_reads_the_app_picture_where_it_is(self):
        """tools/patch/load_bar.py leaves a frame equal to the open app's picture without the look; it names the address itself."""
        for name in ('hacktribe','stock'):
            built=build(contract_data()['include'],build=name)
            self.assertEqual(load_bar.APP_PICTURE,RUNTIME+built.symbols['RT_DISPLAY'],name)

    def test_mfx2_constants_match_the_patch_mfx_switch(self):
        """mfx2Type reads and writes the table of tools/patch/mfx_switch.py through its entry at CODE_AT: id, b table_load, default, b killed (file offsets count the 0x100 byte VSB header)."""
        self.assertEqual(script_hooks.MFX2_ENTRY,mfx_switch.CODE_AT)
        self.assertEqual(script_hooks.MFX2_RECORD_ID,mfx_switch.RECORD_ID)
        self.assertEqual(script_hooks.MFX2_TABLE,mfx_switch.RECBUF+8)
        self.assertEqual(script_hooks.MFX2_STATE,mfx_switch.STATE)
        for name in ('mfx-switch.json','mfx-switch-synth.json'):
            changes=json.loads((ROOT/'data'/'patches'/name).read_text())['changes']
            entry=[bytes.fromhex(c['bytes']) for c in changes if c['file']==mfx_switch.CODE_AT-0xC0000000+0x100]
            self.assertEqual(len(entry),1,name)
            ident,load,default,killed=struct.unpack_from('<IIII',entry[0])
            self.assertEqual(ident,mfx_switch.RECORD_ID,name)
            self.assertEqual((load>>24,killed>>24),(0xEA,0xEA),name)
            self.assertEqual(default,mfx_switch.DEFAULT_TYPE,name)

def redraw(machine):
    """The firmware's redraw byte where the runtime has to set it, the screen manager's +0x5C (tick argument +0x4C), and the byte at
    0xC06C226C, the manager of our own cards: the test's manager sits elsewhere, so a fixed address shows up as (0, 1)."""
    manager=machine.read(0xC03404C0)
    return bytes(machine.uc.mem_read(manager+0x5C,1))[0],bytes(machine.uc.mem_read(0xC06C226C,1))[0]


@unittest.skipUnless(UNICORN_AVAILABLE,'Unicorn is required for native hook tests')
def recording_tap(machine,present=True):
    """The marker of the recording's DSP block in the boot stream (NR_TAP_MARK), which nr_enabled looks for; without it the word another block or an empty image has."""
    at=machine.symbols['NR_TAP_MARK']
    if not any(begin<=at<=last for begin,last,_ in machine.uc.mem_regions()): machine.uc.mem_map(at&~0xFFF,0x1000)
    machine.write(at,machine.symbols['RR_MAGIC'] if present else 0xFFFFFFFF)

class HookTests(unittest.TestCase):
    def test_group_counter_constructor_only_uses_the_selected_entry_with_an_armed_active_group(self):
        machine, _ = self.machine()
        machine.write(DUG_STATE, 5)
        machine.write(DUG_STATE + 4, 13)
        for armed, active, index, total, expected in [(0, 5, 0, 14, 0), (1, 0, 0, 14, 0),
                (1, 5, 0, 14, 13), (1, 5, 2, 14, 2), (1, 5, 0, 3, 0)]:
            machine.write(MENU_STATE, armed)
            machine.write(DUG_STATE, active)
            self.assertEqual(machine.call('dug_constructor_index', 0, index, total)[1], expected)

    def machine(self):
        built = hook_runtime()
        machine = BareMachine(built.vm)
        machine.runtime = built.layout['runtime']
        machine.arena = built.layout['pool']
        machine.uc.mem_map(built.layout['pool'],built.layout['poolEnd']-built.layout['pool'])    # the pool lies above the image
        # the code area (VM and all our code, from MORE3_START) is mapped with 1 MiB by BareMachine, which also holds
        # the block of Blechy (0xC0184000) and the folder copy's work area (MG_WORK), read by every input
        for address,data in built.sections[len(built.vm.sections):]:
            if not any(begin<=address and address+len(data)-1<=last for begin,last,_ in machine.uc.mem_regions()):
                machine.uc.mem_map(address&~0xFFF,(address+len(data)-(address&~0xFFF)+0xFFF)&~0xFFF)    # the second code area (MORE4_START) lies below the VM's page
            machine.uc.mem_write(address,data)
        machine.symbols.update(built.symbols)
        machine.call('script_runtime_init',machine.runtime,machine.arena,131072)
        machine.call('lang_arm')    # the menu's texts load through LANG_TEXTS, which the early hook sets on the device
        machine.uc.mem_write(MENU_STATE,b'\xff'*0x200)    # an unarmed menu reads FF, as in the image
        machine.uc.mem_write(KEY_PASS,b'\xff'*(SIM_INPUT_END-KEY_PASS))    # FF as in the image: keys at their defaults, no lock, hold, press or key down
        machine.uc.mem_write(TOUCH_LOCK_Y,b'\xff'*(TOUCH_LOCK_Y_END-TOUCH_LOCK_Y))    # no Y lock, FF as in the image
        machine.uc.mem_write(0xC01AD000,b'\xff'*16)    # the loading animation's entries (load_bar.py:MEDIA_CODE), FF: no load-bar in the set
        machine.uc.mem_map(0xC0028000,4096)
        machine.uc.mem_map(0xC0083000,4096)
        machine.write(0xC0083710,0xC031BB2C)
        machine.uc.mem_map(0xC033E000,4096)
        machine.uc.mem_map(0xC0340000,4096)
        machine.uc.mem_map(0xC0345000,4096)    # the LED manager's pointer (0xC0345A1C), 0: the unsaved WRITE LED stays out
        machine.uc.mem_map(0xC0310000,0x10000)
        machine.uc.mem_map(0x01E26000,4096)
        machine.uc.mem_map(0xC0131000,8192)    # DSP patch markers, zero without the matching DSP patches
        recording_tap(machine,False)
        machine.uc.mem_map(0xC0362000,0x5000)    # the play table (0xC0362EE8, 999 rows of 16), 0: no sample with DECLICK, declick_frame computes nothing
        machine.write(0x01E26070,2)    # the card switch (GPIO 4.1) high: no card, menu_card_watch reads nothing
        for at,size in [(0xC0690000,0x2000),(0xC06A2000,0x1000),(0xC06B2000,0x5000),(0xC06BC000,0x1000),(0xC06C2000,0x1000)]: machine.uc.mem_map(at,size)   # 0xC06A292C the OS tick count the clock reads
        machine.write(0xC033E6F8,machine.input+0x1000)
        machine.write(0xC03404C0,machine.input+0x2000)
        machine.write(machine.input+0x202C,1)
        machine.write(machine.runtime+96,1)
        machine.uc.reg_write(UC_ARM_REG_CPSR,0xA0000013)
        return machine,built

    def post(self,machine,event,args=()):
        machine.uc.mem_write(machine.input+0x4000,struct.pack('<4i',event,*(list(args)+[0]*3)[:3]))
        return machine.call('script_ring_post',machine.runtime,machine.input+0x4000)[0]

    def test_ring_order_coalescing_overflow_and_wrap(self):
        machine,_ = self.machine()
        self.assertEqual(self.post(machine,5,[2,10]),1)
        self.assertEqual(self.post(machine,5,[2,700]),1)
        self.assertEqual(machine.read(machine.runtime+104),1)
        for i in range(63): self.assertEqual(self.post(machine,3,[i]),1)
        self.assertEqual(self.post(machine,3,[1]),0)
        self.assertEqual(machine.read(machine.runtime+20),1)
        for i in range(64):
            self.assertEqual(machine.call('script_ring_take',machine.runtime,machine.input+0x5000)[0],1)
            data = struct.unpack('<4i',machine.uc.mem_read(machine.input+0x5000,16))
            self.assertEqual(data[:3],(5,2,700) if i==0 else (3,i-1,0))
        self.assertEqual(machine.call('script_ring_take',machine.runtime,machine.input+0x5000)[0],0)
        machine.write(machine.runtime+104,0xffffffff)
        machine.write(machine.runtime+108,0xffffffff)
        self.assertEqual(self.post(machine,3,[7]),1)
        self.assertEqual(machine.read(machine.runtime+104),0)
        self.assertEqual(machine.call('script_ring_take',machine.runtime,machine.input+0x5000)[0],1)
        self.assertEqual(machine.read(machine.runtime+108),0)

    def input(self,machine,msg,mark=0):
        ptr = machine.input+0x3000
        data = bytearray(32)
        data[12:17] = bytes(msg[:5])
        data[19] = mark
        if len(msg)>5: data[24:26] = bytes(msg[5:7])
        machine.uc.mem_write(ptr,bytes(data))
        original = [ptr]+[0x12345000+i for i in range(1,13)]
        for i,value in enumerate(original): machine.uc.reg_write(UC_ARM_REG_R0+i,value)
        machine.uc.reg_write(UC_ARM_REG_SP,machine.stack+0xF0000)
        machine.uc.reg_write(UC_ARM_REG_LR,machine.stop)
        machine.uc.reg_write(UC_ARM_REG_CPSR,0xA0000013)
        hook = machine.uc.hook_add(UC_HOOK_CODE,lambda uc,*_:uc.emu_stop(),begin=machine.stop,end=machine.stop)
        try:
            machine.uc.emu_start(machine.symbols['script_input_hook'],0xC0028380,count=10000)
        finally:
            machine.uc.hook_del(hook)
        pc = machine.uc.reg_read(UC_ARM_REG_PC)
        self.assertIn(pc,[0xC0028380,machine.stop])
        self.assertEqual(machine.uc.reg_read(UC_ARM_REG_CPSR),0xA0000013)
        self.assertEqual(machine.uc.reg_read(UC_ARM_REG_SP),machine.stack+0xF0000)
        self.assertEqual(machine.uc.reg_read(UC_ARM_REG_LR),machine.stop)
        observed = [machine.uc.reg_read(UC_ARM_REG_R0+i) for i in range(13)]
        if pc==0xC0028380: original[3] = data[24]
        self.assertEqual(observed,original)
        return pc

    def test_input_normalization_and_capture(self):
        cases=[([0,4,1,0,0],(3,4,0,0)),([0,4,0,0,0],(4,4,0,0)),
            ([1,2,0,255,0],(6,2,-1,0)),([2,3,1,244,0],(5,3,500,0)),
            ([4,6,0,100,1],(7,6,1,100)),([5,1,144,1,144],(8,400,400,1))]
        for message,want in cases:
            with self.subTest(message=message):
                machine,_ = self.machine()
                machine.write(machine.runtime+148,0x37)
                self.assertEqual(self.input(machine,message),machine.stop)
                self.assertEqual(machine.call('script_ring_take',machine.runtime,machine.input+0x5000)[0],1)
                self.assertEqual(struct.unpack('<4i',machine.uc.mem_read(machine.input+0x5000,16)),want)

    def test_a_remapped_key_reaches_firmware_and_ring_as_the_other_key_while_its_owner_is_armed(self):
        machine,built = self.machine()
        remap = built.layout['card']+built.symbols['RP_AT']
        owner, blob = machine.input+0x6000, machine.input+0x6100
        machine.write(machine.runtime,owner); machine.write(owner,0); machine.write(owner+4,blob); machine.write(owner+12,2)
        machine.write(blob+12,0x5EED1234)
        machine.write(remap,owner); machine.write(remap+4,0x5EED1234); machine.write(remap+8,17 | 16 << 8)
        machine.write(machine.runtime+148,0)
        def send(message):
            pc = self.input(machine,message)
            key = machine.uc.mem_read(machine.input+0x3000+13,1)[0]
            taken = machine.call('script_ring_take',machine.runtime,machine.input+0x5000)[0]
            ring = struct.unpack('<4i',machine.uc.mem_read(machine.input+0x5000,16)) if taken else None
            return pc,key,ring
        self.assertEqual(send([0,17,1,0,0]),(0xC0028380,16,(3,16,0,0)))
        self.assertEqual(send([0,17,0,0,0]),(0xC0028380,16,(4,16,0,0)))
        self.assertEqual(send([0,3,1,0,0])[1],3,'another key stays')
        self.assertEqual(send([4,17,0,100,1])[1],17,'a pad with the same number is no key')
        machine.write(owner+12,3)
        self.assertEqual(send([0,17,1,0,0])[1],17,'owner switched off: no remap')
        machine.write(owner+12,2); machine.write(machine.runtime,0)
        self.assertEqual(send([0,17,1,0,0])[1],17,'owner no longer in the list: no remap')
        machine.write(machine.runtime,owner); machine.write(blob+12,0x5EED1235)
        self.assertEqual(send([0,17,1,0,0])[1],17,'another block at the owner address: no remap')
        machine.write(blob+12,0x5EED1234)
        self.assertEqual(send([0,17,1,0,0])[1],16)
        machine.write(remap,0xFFFFFFFF)
        self.assertEqual(send([0,17,1,0,0])[1],17,'FF at power-on: no remap')
        machine.write(remap,0)
        self.assertEqual(send([0,17,1,0,0])[1],17,'no remap set')

    def test_a_touch_position_says_whether_it_is_the_first_of_its_touch(self):
        machine,_ = self.machine()
        machine.write(machine.runtime+148,0x37)
        steps=[([0,34,1,0,0],(3,34,0,0)),                # the press, no position yet
            ([5,1,144,2,88],(8,400,600,1)),              # the first position after the press
            ([5,1,150,2,90],(8,406,602,0)),
            ([5,1,160,2,92],(8,416,604,0)),
            ([0,34,0,0,0],(4,34,0,0)),                   # the release
            ([5,0,10,0,20],(8,10,20,1)),                 # a position with no press first: still the first
            ([5,0,11,0,21],(8,11,21,0)),
            ([0,34,1,0,0],(3,34,0,0)),                   # a press while one touch is still down starts a new one
            ([5,0,12,0,22],(8,12,22,1)),
            ([0,34,0,0,0],(4,34,0,0)),
            ([0,5,1,0,0],(3,5,0,0)),                     # another key leaves the touch alone
            ([5,0,13,0,23],(8,13,23,1))]
        for message,want in steps:
            with self.subTest(message=message):
                self.input(machine,message)
                self.assertEqual(machine.call('script_ring_take',machine.runtime,machine.input+0x5000)[0],1)
                self.assertEqual(struct.unpack('<4i',machine.uc.mem_read(machine.input+0x5000,16)),want)

    def test_guards_reserved_types_flags_and_exit(self):
        cases=[dict(armed=0),dict(armed=2),dict(boot=0x2000),dict(panel=0),dict(panel=0xffffffff),dict(flags=[1,0]),dict(flags=[0,1])]
        for config in cases:
            with self.subTest(config=config):
                machine,_ = self.machine()
                machine.write(machine.runtime+148,0xffffffff)
                machine.write(machine.runtime+96,config.get('armed',1))
                machine.write(machine.input+0x1018,config.get('boot',0))
                if 'panel' in config: machine.write(0xC033E6F8,config['panel'])
                self.assertEqual(self.input(machine,[2,0,0,10,0]+config.get('flags',[0,0])),0xC0028380)
                self.assertEqual(machine.read(machine.runtime+104),0)
        for type in [3,6,7,8,255]:
            machine,_ = self.machine()
            machine.write(machine.runtime+148,0xffffffff)
            self.assertEqual(self.input(machine,[type,0,0,0,0]),0xC0028380)
            self.assertEqual(machine.read(machine.runtime+104),0)
        machine,_ = self.machine()
        machine.write(machine.runtime+148,0x37)
        self.assertEqual(self.input(machine,[0,13,1,0,0]),0xC0028380)

    def event_script(self,machine):
        code=[0,1,1,5,0,0,0,5,1,0,0,4,2,0,1,1,10,5,2,0,0]
        error,entry=machine.load(blob(code,vars=3,stack=2,
            handlers=[(1,0,1),(3,1,7),(2,0,11)]))
        self.assertEqual(error,0)
        self.assertEqual(machine.run(entry,0),0)
        return entry

    def test_ready_gate_order_and_repeated_frame(self):
        machine,_=self.machine()
        entry=self.event_script(machine)
        self.post(machine,3,[7])
        machine.write(machine.input+0x202C,0)
        self.assertEqual(machine.call('script_frame_run',machine.runtime)[0],0)
        self.assertEqual(machine.variables(entry),[0,0,0])
        self.assertEqual(machine.read(machine.runtime+108),0)
        machine.write(machine.input+0x202C,1)
        machine.call('script_frame_run',machine.runtime)
        self.assertEqual(machine.variables(entry),[1,7,1])
        self.assertEqual(machine.read(entry+READY_SENT),1)
        machine.write(machine.input+0x202C,4)
        machine.call('script_frame_run',machine.runtime)
        self.assertEqual(machine.variables(entry),[1,7,2])

    def test_short_handlers_share_budget_and_resume_without_disabling_others(self):
        for start in [0,149999984]:
            with self.subTest(start=start):
                machine,_=self.machine()
                machine.write(machine.timer,start)
                entries=[]
                for _ in range(3):
                    error,entry=machine.load(blob([0,33,2,0,9,0],stack=1,
                        handlers=[(2,0,1)]))
                    self.assertEqual(error,0)
                    self.assertEqual(machine.run(entry,0),0)
                    entries.append(entry)
                def advance(uc,address,size,_):
                    if machine.read(machine.runtime+116)==1 and machine.read(machine.runtime+84)==2:
                        machine.write(machine.timer,(machine.read(machine.timer)+500000)%150000000)
                machine.uc.hook_add(UC_HOOK_CODE,advance,
                    begin=machine.symbols['op_halt'],end=machine.symbols['op_halt'])
                machine.call('script_frame_run',machine.runtime)
                self.assertEqual([machine.read(e+12) for e in entries],[2,3,2])
                self.assertEqual(machine.read(entries[1]+16),7)
                self.assertEqual(machine.read(machine.runtime+120),entries[2])
                self.assertEqual(machine.read(machine.runtime+156),1)
                self.assertEqual(len(machine.calls),2)
                machine.call('script_frame_run',machine.runtime)
                self.assertEqual(len(machine.calls),3)
                self.assertEqual(machine.read(entries[2]+12),2)
                self.assertEqual(machine.read(machine.runtime+144),3)

    def test_a_firmware_write_moves_the_frame_start_by_its_time_up_to_the_cap(self):
        """write_timed (FIRMWARE_WRITES): the glue's r0 and r1 come back, the ticks it took move RT_FRAME_START and RT_STARTED
        forward until WRITE_CLOCK holds SCRIPT_WRITE_TICKS in the frame, then the time counts; the card clock stays as it is."""
        cap, period = hook_runtime().symbols['SCRIPT_WRITE_TICKS'], 150000000
        for start in [1000, period - 2000000]:
            with self.subTest(start=start):
                machine,_=self.machine()
                glue = 0x700000 + 0xFF0000
                machine.uc.mem_write(glue, struct.pack('<I', 0xE12FFF1E))     # bx lr
                took = [0]
                def slow(uc,address,size,_):
                    machine.write(machine.timer,(machine.read(machine.timer)+took[0])%period)
                    uc.reg_write(UC_ARM_REG_R0,0xAB0000|uc.reg_read(UC_ARM_REG_R0)); uc.reg_write(UC_ARM_REG_R1,0)
                machine.uc.hook_add(UC_HOOK_CODE,slow,begin=glue,end=glue)
                frame, started = machine.symbols['RT_FRAME_START'], machine.symbols['RT_STARTED']
                machine.write(machine.timer,start)
                machine.write(machine.runtime+frame,start); machine.write(machine.runtime+started,start)
                machine.write(script_hooks.WRITE_CLOCK,0); machine.write(script_hooks.CARD_CLOCK,0)
                used = 0
                for ticks in [1000000,1500000,1000000,500000]:
                    took[0] = ticks
                    machine.uc.reg_write(UC_ARM_REG_R12,glue)
                    self.assertEqual(machine.call('write_timed',0x12,0x34,0x56,0x78),(0xAB0012,0))
                    used = min(cap, used + ticks)
                    self.assertEqual(machine.read(script_hooks.WRITE_CLOCK),used)
                    self.assertEqual(machine.read(machine.runtime+frame),(start+used)%period)
                    self.assertEqual(machine.read(machine.runtime+started),(start+used)%period)
                self.assertEqual(used,cap)
                self.assertEqual(machine.read(script_hooks.CARD_CLOCK),0)

    def test_ring_interrupt_window_and_cpsr_restore(self):
        machine,_=self.machine()
        lengths=[]; current=[0]
        def observe(uc,address,size,_):
            if uc.reg_read(UC_ARM_REG_CPSR)&128: current[0]+=1
            elif current[0]: lengths.append(current[0]);current[0]=0
        machine.uc.hook_add(UC_HOOK_CODE,observe)
        for flags in [0xA0000013,0x60000013,0xA0000093]:
            machine.uc.reg_write(UC_ARM_REG_CPSR,flags)
            self.post(machine,5,[2,30])
            self.assertEqual(machine.uc.reg_read(UC_ARM_REG_CPSR),flags)
            machine.call('script_ring_take',machine.runtime,machine.input+0x5000)
            self.assertEqual(machine.uc.reg_read(UC_ARM_REG_CPSR),flags)
        self.assertTrue(lengths)
        self.assertLess(max(lengths),60)

    def test_frame_hook_preserves_registers_flags_and_original_literal(self):
        for armed in [0,1,2,0xffffffff]:
            for literal in [0xC031BB2C,0xC031C100]:
                with self.subTest(armed=armed,literal=literal):
                    machine,_=self.machine()
                    machine.write(machine.runtime+96,armed)
                    machine.write(0xC0083710,literal)
                    original=[0x33445500+i for i in range(13)]
                    for i,value in enumerate(original): machine.uc.reg_write(UC_ARM_REG_R0+i,value)
                    machine.uc.reg_write(UC_ARM_REG_SP,machine.stack+0xF0000)
                    machine.uc.reg_write(UC_ARM_REG_LR,machine.stop)
                    machine.uc.reg_write(UC_ARM_REG_CPSR,0x60000013)
                    machine.uc.emu_start(machine.symbols['script_frame_hook'],0xC0083700,count=100000)
                    original[0]=literal
                    self.assertEqual([machine.uc.reg_read(UC_ARM_REG_R0+i) for i in range(13)],original)
                    self.assertEqual(machine.uc.reg_read(UC_ARM_REG_SP),machine.stack+0xF0000)
                    self.assertEqual(machine.uc.reg_read(UC_ARM_REG_LR),machine.stop)
                    self.assertEqual(machine.uc.reg_read(UC_ARM_REG_CPSR),0x60000013)

    def test_pending_event_keeps_arguments_and_queue_for_next_frame(self):
        machine,_=self.machine()
        entries=[self.event_script(machine) for _ in range(3)]
        self.post(machine,3,[7])
        self.post(machine,3,[9])
        def advance(uc,address,size,_):
            if machine.read(machine.runtime+116)==1 and machine.read(machine.runtime+84)==3:
                machine.write(machine.timer,(machine.read(machine.timer)+500000)%150000000)
        machine.uc.hook_add(UC_HOOK_CODE,advance,
            begin=machine.symbols['op_halt'],end=machine.symbols['op_halt'])
        machine.call('script_frame_run',machine.runtime)
        self.assertEqual([machine.variables(e)[1] for e in entries],[7,7,0])
        self.assertEqual(machine.read(machine.runtime+120),entries[2])
        self.assertEqual(machine.read(machine.runtime+128),7)
        self.assertEqual(machine.read(machine.runtime+108),1)
        machine.call('script_frame_run',machine.runtime)
        self.assertEqual(machine.variables(entries[2])[1],7)
        self.assertEqual(machine.read(machine.runtime+108),2)
        self.assertEqual(machine.read(entries[1]+12),3)
        self.assertEqual(machine.read(entries[2]+12),2)

    def test_newly_posted_events_wait_for_next_cycle_snapshot(self):
        machine,_=self.machine()
        entry=self.event_script(machine)
        self.post(machine,3,[7])
        posted=[False]
        def enqueue(uc,address,size,_):
            if machine.read(machine.runtime+84)==3 and not posted[0]:
                head=machine.read(machine.runtime+104)
                at=machine.runtime+machine.symbols['RT_RING']+(head&63)*16
                machine.uc.mem_write(at,struct.pack('<4i',3,9,0,0))
                machine.write(machine.runtime+104,head+1)
                posted[0]=True
        machine.uc.hook_add(UC_HOOK_CODE,enqueue,
            begin=machine.symbols['op_halt'],end=machine.symbols['op_halt'])
        machine.call('script_frame_run',machine.runtime)
        self.assertEqual(machine.variables(entry),[1,7,1])
        self.assertEqual(machine.read(machine.runtime+104),2)
        self.assertEqual(machine.read(machine.runtime+108),1)
        machine.call('script_frame_run',machine.runtime)
        self.assertEqual(machine.variables(entry),[1,9,2])

    def test_new_import_waits_for_own_ready_after_pending_cycle(self):
        machine,_=self.machine()
        entries=[]
        for _ in range(3):
            error,entry=machine.load(blob([0,33,2,0,9,0],stack=1,handlers=[(2,0,1)]))
            self.assertEqual(error,0)
            self.assertEqual(machine.run(entry,0),0)
            entries.append(entry)
        advancing=[True]
        def advance(uc,address,size,_):
            if advancing[0] and machine.read(machine.runtime+116)==1 and machine.read(machine.runtime+84)==2:
                machine.write(machine.timer,(machine.read(machine.timer)+500000)%150000000)
        machine.uc.hook_add(UC_HOOK_CODE,advance,
            begin=machine.symbols['op_halt'],end=machine.symbols['op_halt'])
        machine.call('script_frame_run',machine.runtime)
        imported=self.event_script(machine)
        advancing[0]=False
        machine.call('script_frame_run',machine.runtime)
        self.assertEqual(machine.variables(imported),[0,0,0])
        self.assertEqual(machine.read(imported+READY_SENT),0)
        machine.call('script_frame_run',machine.runtime)
        self.assertEqual(machine.variables(imported),[1,0,1])
        self.assertEqual(machine.read(imported+READY_SENT),1)

    def test_fuel_fault_does_not_stop_other_scripts(self):
        machine,_=self.machine()
        loop=blob([0,28,1,0],handlers=[(2,0,1)])
        error,bad=machine.load(loop)
        self.assertEqual(error,0)
        self.assertEqual(machine.run(bad,0),0)
        healthy=self.event_script(machine)
        machine.write(machine.runtime+24,100)
        machine.call('script_frame_run',machine.runtime)
        self.assertEqual(machine.read(bad+12),3)
        self.assertEqual(machine.read(bad+16),1)
        self.assertEqual(machine.variables(healthy),[1,0,1])
        self.assertEqual(machine.read(machine.runtime+156),0)

    # ---- apps: korg.app, the open app, EXIT, frame and event filters, take and release ----

    def apps_base(self,machine,built):
        return machine.runtime+built.symbols['RT_APPS']

    def app_script(self,machine):
        """A script with an open handler (variable 0), a close handler (1) and a frame handler (2), each counting."""
        count=lambda slot: [4,slot,0,1,1,10,5,slot,0,0]
        code=[0]+count(0)+count(1)+count(2)
        error,entry=machine.load(blob(code,vars=3,stack=2,handlers=[(20,0,1),(21,0,11),(2,0,21)]))
        self.assertEqual(error,0)
        self.assertEqual(machine.run(entry,0),0)
        return entry

    def declare(self,machine,built,entries,groups=None):
        base=self.apps_base(machine,built)
        machine.write(base+4,len(entries))
        for i,entry in enumerate(entries):
            machine.write(base+8+12*i,entry)
            machine.write(base+8+12*i+4,machine.input+0x7000)
            machine.write(base+8+12*i+8,(groups or [0]*len(entries))[i])
        return base

    def drain(self,machine):
        out=[]
        while machine.call('script_ring_take',machine.runtime,machine.input+0x5000)[0]:
            out.append(struct.unpack('<4I',machine.uc.mem_read(machine.input+0x5000,16)))
        return out

    def test_exit_closes_the_open_app_before_any_plugin_sees_it(self):
        machine,built=self.machine()
        entry=self.app_script(machine)
        base=self.declare(machine,built,[entry])
        machine.write(base,entry)
        machine.write(machine.runtime+148,0xffffffff)
        self.assertEqual(self.input(machine,[0,13,1,0,0]),0xC0028380,'EXIT still reaches the firmware')
        self.assertEqual(machine.read(base),0,'the app is closed')
        self.assertEqual(self.drain(machine),[(21,entry,0,0)],'the app is told, no plugin sees the key')
        self.assertEqual(self.input(machine,[0,13,1,0,0]),0xC0028380)
        self.assertEqual(self.drain(machine),[(3,13,0,0)],'with no app open EXIT is an ordinary key for the plugins')

    def test_the_buttons_belong_to_the_open_app_but_encoders_and_pads_do_not(self):
        machine,built=self.machine()
        entry=self.app_script(machine)
        base=self.declare(machine,built,[entry])
        self.assertEqual(self.input(machine,[0,4,1,0,0]),0xC0028380,'a button passes on without an open app')
        self.drain(machine)
        machine.write(base,entry)
        self.assertEqual(self.input(machine,[0,4,1,0,0]),machine.stop,'the open app swallows the buttons')
        self.assertEqual(self.drain(machine),[(3,4,0,0)],'and the plugins still see them')
        self.assertEqual(self.input(machine,[1,0,0,255,0]),0xC0028380,'an encoder is not swallowed')
        self.assertEqual(self.input(machine,[4,5,0,100,1]),0xC0028380,'a pad is not swallowed')

    def test_app_events_reach_their_own_script_and_frame_only_an_open_app(self):
        machine,built=self.machine()
        one,two,plain=self.app_script(machine),self.app_script(machine),self.app_script(machine)
        base=self.declare(machine,built,[one,two])
        machine.write(machine.input+0x202C,1)
        machine.call('script_frame_run',machine.runtime)
        counts=lambda e: machine.variables(e)
        self.assertEqual([counts(one)[2],counts(two)[2],counts(plain)[2]],[0,0,1],'a closed app gets no frame, a plugin that is no app does')
        self.assertEqual(machine.call('script_app_open',0)[0],1)
        self.assertEqual(machine.read(base),one)
        machine.call('script_frame_run',machine.runtime)
        machine.call('script_frame_run',machine.runtime)
        self.assertEqual([counts(one)[0],counts(two)[0]],[1,0],'only the opened app got open')
        self.assertEqual([counts(one)[2],counts(two)[2],counts(plain)[2]],[2,0,3])
        self.assertEqual(machine.call('script_app_open',1)[0],0,'one app is open at a time')
        self.assertEqual(self.input(machine,[0,13,1,0,0]),0xC0028380)
        machine.call('script_frame_run',machine.runtime)
        self.assertEqual([counts(one)[1],counts(two)[1],counts(one)[2]],[1,0,2],'close reached the app, and its frames stopped')

    def test_open_needs_an_armed_plugin_clears_the_picture_and_marks_it_active(self):
        machine,built=self.machine()
        entry=self.app_script(machine)
        base=self.declare(machine,built,[entry])
        machine.uc.mem_write(machine.runtime+built.symbols['RT_DISPLAY'],b'\xaa'*1024)
        machine.write(entry+12,1)
        self.assertEqual(machine.call('script_app_open',0)[0],0,'a paused plugin does not open')
        self.assertEqual(machine.read(base),0)
        machine.write(entry+12,2)
        self.assertEqual(machine.call('script_app_open',5)[0],0,'no such app')
        self.assertEqual(machine.call('script_app_open',0)[0],1)
        self.assertEqual(bytes(machine.uc.mem_read(machine.runtime+built.symbols['RT_DISPLAY'],1024)),bytes(1024))
        self.assertEqual(machine.read(machine.runtime+180),1)
        self.assertEqual(self.drain(machine),[(20,entry,0,0)])
        machine.call('script_app_close',machine.runtime)
        self.assertEqual((machine.read(base),self.drain(machine)),(0,[(21,entry,0,0)]))
        self.assertEqual(redraw(machine),(1,0),'closing makes the firmware repaint its main screen')
        machine.call('script_app_close',machine.runtime)
        self.assertEqual(self.drain(machine),[],'closing nothing says nothing')

    def test_pad_hold_keeps_pads_from_the_firmware_and_ends_with_the_app_or_the_last_plugin(self):
        machine,built=self.machine()
        entry=self.app_script(machine)
        self.declare(machine,built,[entry])
        machine.write(entry+12,2)
        machine.write(machine.runtime+148,0x2)
        mask=lambda: machine.read(machine.runtime+148)
        press,release=[4,6,0,100,1],[4,6,0,0,0]
        self.assertEqual(self.input(machine,press),0xC0028380,'without the hold the pad reaches the firmware')
        self.assertEqual(self.input(machine,release),0xC0028380)
        self.assertEqual([e[0] for e in self.drain(machine)],[7,7])
        self.assertEqual(machine.call('script_pad_hold_glue',1),(0,0))
        self.assertEqual(mask(),0x12,'the pad bit, the other bits stay')
        self.assertEqual(self.input(machine,press),machine.stop,'held: the firmware does not get the pad')
        self.assertEqual(mask(),0x12|1<<22,'the pad is marked: its release stays away from the firmware too')
        self.assertEqual(self.input(machine,release),machine.stop)
        self.assertEqual(mask(),0x12)
        self.assertEqual([e[0] for e in self.drain(machine)],[7,7],'the plugin still gets both')
        self.assertEqual(self.input(machine,[0,24,1,0,0]),0xC0028380,'keys are not held')
        self.drain(machine)
        # the hold ends while the pad is down: its release still stays away, the next press goes through
        self.assertEqual(self.input(machine,press),machine.stop)
        self.assertEqual(machine.call('script_pad_hold_glue',0),(0,0))
        self.assertEqual(mask(),0x2|1<<22)
        self.assertEqual(self.input(machine,release),machine.stop)
        self.assertEqual(mask(),0x2)
        self.assertEqual(self.input(machine,press),0xC0028380)
        # the hold starts while the pad is down: its release reaches the firmware that saw the press
        machine.call('script_pad_hold_glue',1)
        self.assertEqual(self.input(machine,release),0xC0028380)
        self.assertEqual(mask(),0x12)
        self.drain(machine)
        self.assertEqual(machine.call('script_app_open',0)[0],1)
        machine.call('script_app_close',machine.runtime)
        self.assertEqual(mask(),0x2,'closing the app gives the pads back')
        self.assertEqual([e[0] for e in self.drain(machine)],[20,21],'the app got open and close')
        self.assertEqual(self.input(machine,press),0xC0028380)
        self.assertEqual(self.input(machine,release),0xC0028380)
        machine.call('script_pad_hold_glue',1)
        machine.call('holds_sync',machine.runtime,0)
        self.assertEqual(mask(),0x12,'an armed plugin keeps the hold')
        machine.write(entry+12,3)
        machine.call('holds_sync',machine.runtime,0)
        self.assertEqual(mask(),0x2,'a plugin that faulted lets the pads go')

    def test_knob_hold_keeps_a_knob_from_the_firmware_and_knob_gives_it_a_value(self):
        machine,built=self.machine()
        entry=self.app_script(machine)
        self.declare(machine,built,[entry])
        machine.write(entry+12,2)
        machine.write(KNOB_HOLD,0xFFFFFFFF)    # FF at power-on: every knob free
        osc,level=[2,9,0,136,0],[2,0,0,40,0]
        self.assertEqual(self.input(machine,osc),0xC0028380,'without the hold the knob reaches the firmware')
        self.drain(machine)
        self.assertEqual(machine.call('script_knob_hold_glue',9,1),(0,0))
        self.assertEqual(machine.read(KNOB_HOLD),0xFFFFFFFF^1<<9)
        self.assertEqual(self.input(machine,osc),machine.stop,'held: the firmware does not get the knob')
        self.assertEqual(self.input(machine,level),0xC0028380,'the other knobs go through')
        self.assertEqual([e[:3] for e in self.drain(machine)],[(5,9,136),(5,0,40)],'the plugin still gets the held knob')
        self.assertEqual(machine.read(machine.runtime+built.symbols['RT_KNOBS']+9*4),136)
        machine.call('script_app_close',machine.runtime)
        self.assertEqual(machine.read(KNOB_HOLD),0xFFFFFFFF^1<<9,'closing an app keeps the hold')
        machine.call('holds_sync',machine.runtime,0)
        self.assertEqual(machine.read(KNOB_HOLD),0xFFFFFFFF^1<<9,'an armed owner keeps the hold')
        self.assertEqual(machine.call('script_knob_hold_glue',9,0),(0,0))
        self.assertEqual(machine.read(KNOB_HOLD),0xFFFFFFFF)
        self.assertEqual(self.input(machine,osc),0xC0028380)
        machine.call('script_knob_hold_glue',9,1)
        machine.write(entry+12,3)
        machine.call('holds_sync',machine.runtime,0)
        self.assertEqual(machine.read(KNOB_HOLD),0xFFFFFFFF,'a plugin that faulted lets the knobs go')
        # korg.knob calls the firmware's knob handler with the index and the value
        machine.uc.mem_map(0xC0040000,4096)
        machine.uc.mem_write(0xC0040A50,struct.pack('<I',0xE12FFF1E))
        seen=[]
        machine.uc.hook_add(UC_HOOK_CODE,lambda uc,*_:seen.append((uc.reg_read(UC_ARM_REG_R0),uc.reg_read(UC_ARM_REG_R1))),begin=0xC0040A50,end=0xC0040A50)
        self.assertEqual(machine.call('script_knob_glue',9,136),(0,0))
        self.assertEqual(seen,[(9,136)])

    def test_pass_keys_lets_chosen_keys_reach_the_firmware_while_an_app_is_open(self):
        machine,built=self.machine()
        entry=self.app_script(machine)
        self.declare(machine,built,[entry])
        machine.write(entry+12,2)
        key=lambda code,down: [0,code,down,0,0]
        firmware=0xC0028380
        self.assertEqual(self.input(machine,key(10,1)),firmware,'no app open: every key reaches the firmware')
        self.assertEqual(self.input(machine,key(10,0)),firmware)
        self.assertEqual(machine.call('script_app_open',0)[0],1)
        self.assertEqual(self.input(machine,key(10,1)),machine.stop,'an open app keeps SHIFT')
        self.assertEqual(self.input(machine,key(10,0)),machine.stop)
        self.assertEqual(self.input(machine,key(2,1)),firmware,'PLAY passes by default')
        self.assertEqual(self.input(machine,key(2,0)),firmware)
        self.assertEqual(machine.call('script_pass_keys_glue',10,1),(0,0))
        self.assertEqual(machine.call('script_pass_keys_glue',2,0),(0,0))
        self.assertEqual(machine.call('script_pass_keys_glue',33,1),(0,0))
        self.assertEqual(self.input(machine,key(10,1)),firmware,'passed on: SHIFT reaches the firmware')
        self.assertEqual(self.input(machine,key(2,1)),machine.stop,'kept: PLAY stays with the app')
        self.assertEqual(self.input(machine,key(33,1)),firmware,'a key of the second word')
        self.assertEqual(self.input(machine,key(32,1)),machine.stop)
        # the plugin changes its mind while the key is down: the release follows its press
        machine.call('script_pass_keys_glue',10,0)
        self.assertEqual(self.input(machine,key(10,0)),firmware,'the firmware saw the press, so it gets the release')
        self.assertEqual(self.input(machine,key(10,1)),machine.stop)
        self.assertEqual(self.input(machine,key(10,0)),machine.stop)
        machine.call('script_pass_keys_glue',2,1)
        self.assertEqual(self.input(machine,key(2,0)),firmware,'a key that passes now passes its release')
        self.assertEqual(self.input(machine,key(13,1)),firmware,'EXIT still closes the app')
        self.assertEqual([machine.read(KEY_PASS),machine.read(KEY_PASS+4)],[0xFFFFFFFF,0xFFFFFFFF],'closing the app resets the keys')
        self.drain(machine)

    def test_touch_lock_x_gives_the_firmware_a_fixed_x_and_the_plugins_the_real_one(self):
        machine,built=self.machine()
        entry=self.app_script(machine)
        self.declare(machine,built,[entry])
        machine.write(entry+12,2)
        firmware=0xC0028380
        touch=[5,1,144,1,144]                       # X 400, Y 400
        sent=lambda: bytes(machine.uc.mem_read(machine.input+0x3000+0x0d,2))
        self.assertEqual(self.input(machine,touch),firmware)
        self.assertEqual(sent(),bytes([1,144]),'no lock: the X of the finger')
        self.assertEqual(machine.call('script_touch_lock_x_glue',64),(0,0))
        self.assertEqual(machine.read(TOUCH_LOCK),64<<3)
        self.assertEqual(machine.read(TOUCH_LOCK+4),entry,'the plugin that locked')
        self.assertEqual(self.input(machine,touch),firmware,'the touch still reaches the firmware')
        self.assertEqual(sent(),bytes([2,0]),'raw 512: (512 >> 4) * 2 = 64 in Master FX and Touch Scale, 512 >> 3 = 64 in Gate Arp')
        self.assertEqual(bytes(machine.uc.mem_read(machine.input+0x3000+0x0f,2)),bytes([1,144]),'Y stays that of the finger')
        machine.call('script_touch_lock_x_glue',127)
        self.input(machine,touch)
        self.assertEqual(sent(),bytes([3,0xF8]),'raw 1016: 126 in Master FX and Touch Scale, 127 in Gate Arp')
        self.assertEqual([e[1] for e in self.drain(machine)],[400,400,400],'the plugins get the real X')
        self.input(machine,[0,4,1,0,0])
        self.assertEqual(bytes(machine.uc.mem_read(machine.input+0x3000+0x0d,2)),bytes([4,1]),'a key is not touched')
        machine.call('script_touch_lock_guard',machine.runtime)
        self.assertNotEqual(machine.read(TOUCH_LOCK),0xFFFFFFFF,'an armed owner keeps the lock')
        self.assertEqual(machine.call('script_touch_lock_x_glue',0xFFFFFFFF),(0,0))
        self.assertEqual(machine.read(TOUCH_LOCK),0xFFFFFFFF)
        self.input(machine,touch)
        self.assertEqual(sent(),bytes([1,144]),'-1 lets go')
        machine.call('script_touch_lock_x_glue',10)
        machine.write(entry+12,3)
        machine.call('script_touch_lock_guard',machine.runtime)
        self.assertEqual(machine.read(TOUCH_LOCK),0xFFFFFFFF,'a plugin that faulted lets go')
        self.drain(machine)

    def test_touch_lock_y_gives_the_firmware_a_fixed_y_apart_from_the_x_lock(self):
        machine,built=self.machine()
        entry=self.app_script(machine)
        self.declare(machine,built,[entry])
        machine.write(entry+12,2)
        firmware=0xC0028380
        touch=[5,1,144,1,144]                       # X 400, Y 400
        at=lambda off: bytes(machine.uc.mem_read(machine.input+0x3000+off,2))
        self.assertEqual(machine.call('script_touch_lock_y_glue',64),(0,0))
        self.assertEqual(machine.read(TOUCH_LOCK_Y),64<<3)
        self.assertEqual(machine.read(TOUCH_LOCK_Y+4),entry,'the plugin that locked')
        self.assertEqual(machine.read(TOUCH_LOCK),0xFFFFFFFF,'the X lock stays free')
        self.assertEqual(self.input(machine,touch),firmware,'the touch still reaches the firmware')
        self.assertEqual(at(0x0f),bytes([2,0]),'raw 512: Y 64')
        self.assertEqual(at(0x0d),bytes([1,144]),'X stays that of the finger')
        machine.call('script_touch_lock_y_glue',127)
        machine.call('script_touch_lock_x_glue',10)
        self.input(machine,touch)
        self.assertEqual((at(0x0d),at(0x0f)),(bytes([0,80]),bytes([3,0xF8])),'both locks at once')
        self.assertEqual([e[1:3] for e in self.drain(machine)],[(400,400)]*2,'the plugins get the real X and Y')
        machine.call('script_touch_lock_x_glue',0xFFFFFFFF)
        self.input(machine,[0,4,1,0,0])
        self.assertEqual(at(0x0f),bytes([0,0]),'a key is not touched')
        machine.call('script_touch_lock_guard',machine.runtime)
        self.assertNotEqual(machine.read(TOUCH_LOCK_Y),0xFFFFFFFF,'an armed owner keeps the lock')
        self.assertEqual(machine.call('script_touch_lock_y_glue',0xFFFFFFFF),(0,0))
        self.assertEqual(machine.read(TOUCH_LOCK_Y),0xFFFFFFFF)
        self.input(machine,touch)
        self.assertEqual(at(0x0f),bytes([1,144]),'-1 lets go')
        machine.call('script_touch_lock_y_glue',10)
        machine.call('script_touch_lock_x_glue',10)
        machine.write(entry+12,3)
        machine.call('script_touch_lock_guard',machine.runtime)
        self.assertEqual([machine.read(TOUCH_LOCK_Y),machine.read(TOUCH_LOCK)],[0xFFFFFFFF]*2,'a plugin that faulted lets go of both')
        self.drain(machine)

    def test_key_hold_keeps_a_key_from_the_firmware_without_an_app_and_pairs_its_release(self):
        machine,built=self.machine()
        entry=self.app_script(machine)
        self.declare(machine,built,[entry])
        machine.write(entry+12,2)
        key=lambda code,down: [0,code,down,0,0]
        firmware=0xC0028380
        self.assertEqual(self.input(machine,key(2,1)),firmware,'PLAY down before the hold')
        self.assertEqual(machine.call('script_key_hold_glue',2,1),(0,0))
        self.assertEqual(machine.read(KEY_HOLD),0xFFFFFFFF^1<<2)
        self.assertEqual(self.input(machine,key(2,0)),firmware,'the firmware saw the press, so it gets the release')
        self.assertEqual(self.input(machine,key(2,1)),machine.stop,'held: no app open and still kept')
        self.assertEqual(self.input(machine,key(10,1)),firmware,'other keys pass')
        self.assertEqual(self.input(machine,key(10,0)),firmware)
        machine.call('script_key_hold_glue',2,0)
        self.assertEqual(self.input(machine,key(2,0)),machine.stop,'the release of a kept press is kept as well')
        self.assertEqual(self.input(machine,key(2,1)),firmware)
        self.assertEqual(self.input(machine,key(2,0)),firmware)
        machine.call('script_key_hold_glue',33,1)
        self.assertEqual(machine.read(KEY_HOLD+4),0xFFFFFFFF^1<<1,'a key of the second word')
        self.assertEqual(self.input(machine,key(33,1)),machine.stop)
        self.assertEqual(self.input(machine,key(32,1)),firmware)
        error=contract_data()['error']['API_ARG']
        self.assertEqual(machine.call('script_key_hold_glue',13,1)[1],error,'EXIT is never held')
        self.assertEqual(self.input(machine,key(13,1)),firmware)
        machine.call('holds_sync',machine.runtime,0)
        self.assertEqual(machine.read(KEY_HOLD+4),0xFFFFFFFF^1<<1,'an armed owner keeps the hold')
        machine.write(entry+12,3)
        machine.call('holds_sync',machine.runtime,0)
        self.assertEqual([machine.read(KEY_HOLD),machine.read(KEY_HOLD+4)],[0xFFFFFFFF,0xFFFFFFFF],'a plugin that faulted lets the keys go')
        self.assertEqual(self.input(machine,key(33,0)),machine.stop,'the kept press keeps its release')
        self.drain(machine)

    def test_holds_of_several_plugins_fold_by_any_and_each_plugin_changes_only_its_own(self):
        machine,built=self.machine()
        a=self.app_script(machine)
        b=self.app_script(machine)
        for entry in (a,b): machine.write(entry+12,2)
        for address in (KEY_HOLD,KEY_HOLD+4,KNOB_HOLD): machine.write(address,0xFFFFFFFF)
        machine.write(machine.runtime+148,0x2)
        mask=lambda: machine.read(machine.runtime+148)
        free=lambda: (machine.read(KEY_HOLD),machine.read(KEY_HOLD+4),machine.read(KNOB_HOLD))
        as_plugin=lambda entry: machine.write(machine.runtime+built.symbols['RT_ENTRY'],entry)
        key=lambda code,down: [0,code,down,0,0]
        firmware=0xC0028380
        error=contract_data()['error']['API_ARG']
        everything=0xFFFFFFFF
        as_plugin(a)
        self.assertEqual(machine.call('script_key_mask_glue',1<<2|1<<5,1),(0,0))
        self.assertEqual(free(),(everything^(1<<2|1<<5),everything^1,everything),'a mask keeps keys 2, 5 and 32')
        as_plugin(b)
        machine.call('script_key_hold_glue',2,1)
        machine.call('script_key_hold_glue',9,1)
        self.assertEqual(free()[0],everything^(1<<2|1<<5|1<<9),'a second plugin adds to the first')
        machine.call('script_key_hold_glue',2,0)
        self.assertEqual(free()[0],everything^(1<<2|1<<5|1<<9),'letting go in one plugin keeps the key while the other holds it')
        self.assertEqual(self.input(machine,key(2,1)),machine.stop,'kept: the firmware does not get it')
        self.assertEqual(self.input(machine,key(3,1)),firmware,'a key nobody holds')
        self.assertEqual(self.input(machine,key(3,0)),firmware)
        self.drain(machine)
        machine.call('script_key_hold_glue',9,0)
        self.assertEqual(free()[0],everything^(1<<2|1<<5),'what b held alone is free again')
        self.assertEqual(machine.call('script_key_mask_glue',1<<13,0)[1],error,'EXIT is refused in a mask')
        as_plugin(a)
        machine.call('script_key_mask_glue',0,0)
        self.assertEqual(free(),(everything,everything,everything),'an empty mask lets go of a plugin\'s keys')
        machine.call('script_key_mask_glue',0,3)
        self.assertEqual(free()[1],everything^3,'keys 32 and 33')
        machine.write(a+12,3)
        machine.call('holds_sync',machine.runtime,0)
        self.assertEqual(free(),(everything,everything,everything),'a plugin that faulted lets all of its keys go')
        machine.write(a+12,2)
        # knobs and pads: the same fold
        as_plugin(a)
        machine.call('script_knob_hold_glue',9,1)
        machine.call('script_pad_hold_glue',1)
        as_plugin(b)
        machine.call('script_knob_hold_glue',9,1)
        machine.call('script_knob_hold_glue',3,1)
        machine.call('script_pad_hold_glue',1)
        self.assertEqual(machine.read(KNOB_HOLD),everything^(1<<9|1<<3))
        self.assertEqual(mask(),0x12)
        machine.call('script_knob_hold_glue',9,0)
        machine.call('script_pad_hold_glue',0)
        self.assertEqual(machine.read(KNOB_HOLD),everything^(1<<9|1<<3),'a still holds knob 9')
        self.assertEqual(mask(),0x12,'a still holds the pads')
        machine.write(a+12,3)
        machine.call('holds_sync',machine.runtime,0)
        self.assertEqual((machine.read(KNOB_HOLD),mask()),(everything^1<<3,0x2),'b holds knob 3, nobody the pads')
        machine.write(a+12,2)
        as_plugin(a)
        machine.call('script_pad_hold_glue',1)
        as_plugin(b)
        machine.call('script_pad_hold_glue',1)
        machine.call('hold_pads_release',0)
        self.assertEqual(mask(),0x2,'an app closing gives the pads back from every plugin')
        self.assertEqual((machine.read(a+built.symbols['SCRIPT_ENTRY_HOLDS']+12),machine.read(b+built.symbols['SCRIPT_ENTRY_HOLDS']+12)),(0,0))
        self.assertEqual(machine.read(KNOB_HOLD),everything^(1<<9|1<<3),'the knob holds stay')

    def test_press_key_posts_a_marked_press_and_the_next_frame_its_release(self):
        machine,built=self.machine()
        entry=self.app_script(machine)
        self.declare(machine,built,[entry])
        machine.write(entry+12,2)
        posted,full=[],[False]
        def rm_post(uc,*_):
            posted.append((uc.reg_read(UC_ARM_REG_R0),uc.reg_read(UC_ARM_REG_R1)))
            uc.reg_write(UC_ARM_REG_R0,0 if full[0] else 1)
            uc.reg_write(UC_ARM_REG_PC,uc.reg_read(UC_ARM_REG_LR))
        at=machine.symbols['rm_post']
        machine.uc.hook_add(UC_HOOK_CODE,rm_post,begin=at,end=at)
        mark=0xB7000000
        self.assertEqual(machine.call('script_press_key_glue',2),(0,0))
        self.assertEqual(posted,[(0x10200,mark)],'PLAY down, marked')
        self.assertEqual(machine.read(PRESS_KEY),0xFFFFFFFF^1<<2)
        self.assertEqual(machine.call('script_press_key_glue',2),(0,0))
        self.assertEqual(len(posted),1,'pressed again before the release: not twice')
        full[0]=True
        machine.call('script_press_key_tick')
        self.assertEqual(posted[1:],[(0x200,mark)])
        self.assertEqual(machine.read(PRESS_KEY),0xFFFFFFFF^1<<2,'a full queue keeps the release for the next frame')
        full[0]=False
        machine.call('script_frame_run',machine.runtime)
        self.assertEqual(posted[2:],[(0x200,mark)],'the frame hook sends it')
        self.assertEqual(machine.read(PRESS_KEY),0xFFFFFFFF)
        machine.call('script_press_key_tick')
        self.assertEqual(len(posted),3,'nothing pending: nothing sent')
        machine.call('script_press_key_glue',33)
        machine.call('script_press_key_tick')
        self.assertEqual(posted[3:],[(0x12100,mark),(0x2100,mark)])
        self.assertEqual(machine.call('script_press_key_glue',13),(0,0),'EXIT is pressed as well since API 25')
        machine.call('script_press_key_tick')
        self.assertEqual(posted[5:],[(0x10D00,mark),(0xD00,mark)])
        # the marked message reaches the firmware past remap, hold, app and plugins
        machine.call('script_key_hold_glue',2,1)
        self.assertEqual(machine.call('script_app_open',0)[0],1)
        self.drain(machine)
        self.assertEqual(self.input(machine,[0,2,1,0,0],mark=0xB7),0xC0028380,'a held key, an open app: the press goes through')
        self.assertEqual(self.input(machine,[0,2,0,0,0],mark=0xB7),0xC0028380)
        self.assertEqual(self.drain(machine),[],'no plugin sees it')
        self.assertEqual(self.input(machine,[0,2,1,0,0]),machine.stop,'without the mark the hold keeps it')

    def test_panel_calls_post_marked_messages_and_let_go_when_the_plugin_stops(self):
        machine,built=self.machine()
        entry=self.app_script(machine)
        base=self.declare(machine,built,[entry])
        machine.write(entry+12,2)
        machine.write(machine.runtime+built.symbols['RT_ENTRY'],entry)
        posted,full,noted=[],[False],[]
        def rm_post(uc,*_):
            posted.append((uc.reg_read(UC_ARM_REG_R0),uc.reg_read(UC_ARM_REG_R1)))
            uc.reg_write(UC_ARM_REG_R0,0 if full[0] else 1)
            uc.reg_write(UC_ARM_REG_PC,uc.reg_read(UC_ARM_REG_LR))
        at=machine.symbols['rm_post_quiet']
        machine.uc.hook_add(UC_HOOK_CODE,rm_post,begin=at,end=at)
        note=machine.symbols['rm_held_note']
        machine.uc.hook_add(UC_HOOK_CODE,lambda uc,*_: noted.append(1),begin=note,end=note)
        mark=0xB7000000
        words=lambda: tuple(machine.read(SIM_INPUT+4*i) for i in range(3))
        none=(0xFFFFFFFF,0xFFFFFFFF,0xFFFFFFFF)
        self.assertEqual(words(),none,'FF: nothing down')
        self.assertEqual(machine.call('script_key_down_glue',10),(0,0))
        self.assertEqual(machine.call('script_key_down_glue',10),(0,0))
        self.assertEqual(posted,[(0x10A00,mark)],'SHIFT down once, marked')
        self.assertEqual(words()[0],0xFFFFFFFF^1<<10)
        self.assertEqual((machine.read(SIM_INPUT+12),machine.read(SIM_INPUT+16)),(entry,machine.read(machine.read(entry+built.symbols['SCRIPT_ENTRY_BLOB'])+12)),'the plugin that holds it')
        machine.call('script_key_up_glue',10)
        machine.call('script_key_up_glue',10)
        self.assertEqual(posted[1:],[(0xA00,mark)],'up once')
        machine.call('script_key_up_glue',2)
        self.assertEqual(len(posted),2,'an up without a down sends nothing')
        machine.call('script_pad_down_glue',3,100)
        machine.call('script_pad_up_glue',3)
        self.assertEqual(posted[2:],[(0x64000304,mark|1),(0x304,mark)],'pad 4 velocity 100 on, then velocity 0 off')
        machine.call('script_encoder_glue',2,0xFFFFFFFF)
        machine.call('script_encoder_glue',4,5)
        machine.call('script_encoder_glue',1,0)
        self.assertEqual(posted[4:],[(0xFF000201,mark),(0x05000401,mark)],'CUTOFF -1, IFX +5, a delta of 0 sends nothing')
        machine.call('script_touch_glue',400,700)
        machine.call('script_touch_glue',1023,0)
        machine.call('script_touch_glue',0xFFFFFFFF,0)
        machine.call('script_touch_glue',0xFFFFFFFF,0)
        self.assertEqual(posted[6:],[(0x12200,mark),(0x02900105,mark|0xBC),(0xFF0305,mark),(0x2200,mark)],
                         'the touchpad key at the first position only, the positions as xh xl yh yl, one release')
        self.assertEqual(words(),none)
        self.assertEqual(noted,[],'the remote does not note them: its release after 10 s leaves them alone')
        full[0]=True
        machine.call('script_pad_down_glue',0,1)
        self.assertEqual(words(),none,'a full queue: nothing down')
        full[0]=False
        machine.call('script_key_down_glue',33)
        machine.call('script_pad_down_glue',15,127)
        machine.call('script_touch_glue',10,10)
        machine.call('script_sim_input_guard',machine.runtime)
        self.assertNotEqual(words(),none,'an armed owner keeps what it holds')
        machine.write(entry+12,3)
        del posted[:]
        machine.call('script_sim_input_guard',machine.runtime)
        self.assertEqual(posted,[(0x2100,mark),(0x2200,mark),(0xF04,mark)],'a plugin that faulted lets go of key 33, the touchpad and pad 16')
        self.assertEqual(words(),none)
        machine.write(entry+12,2)
        machine.write(base,entry)
        del posted[:]
        machine.call('script_key_down_glue',13)
        self.assertEqual(machine.read(base),0,'EXIT closes the open app')
        self.assertEqual(posted,[(0x10D00,mark)],'and goes to the firmware')
        machine.call('script_key_up_glue',13)

    def test_the_app_closes_when_the_main_screen_is_gone(self):
        machine,built=self.machine()
        entry=self.app_script(machine)
        base=self.declare(machine,built,[entry])
        machine.write(base,entry)
        machine.write(machine.runtime+100,1)        # the main screen has been seen
        machine.write(machine.input+0x202C,3)
        machine.call('script_frame_run',machine.runtime)
        self.assertEqual(machine.read(base),0)
        machine.write(machine.input+0x202C,1)
        machine.call('script_frame_run',machine.runtime)
        self.assertEqual(machine.variables(entry)[1],1,'the app got close')

    def test_the_app_survives_the_screen_switch_that_is_still_on_its_way(self):
        machine,built=self.machine()
        entry=self.app_script(machine)
        base=self.declare(machine,built,[entry])
        machine.write(machine.runtime+100,1)
        machine.write(machine.input+0x202C,45)         # the menu is still the screen: the switch to the main screen is a queued message
        self.assertEqual(machine.call('script_app_open',0)[0],1)
        for frame in range(3):
            machine.call('script_frame_run',machine.runtime)
            self.assertEqual(machine.read(base),entry,'still open in frame %d'%frame)
        machine.call('script_frame_run',machine.runtime)
        self.assertEqual(machine.read(base),0,'a screen that never comes closes the app after the grace')
        self.assertEqual(machine.call('script_app_open',0)[0],1)
        machine.write(machine.input+0x202C,1)
        for frame in range(6): machine.call('script_frame_run',machine.runtime)
        self.assertEqual(machine.read(base),entry,'with the main screen up the app stays open')

    def call_glue(self,machine,built,name,group,entry):
        machine.uc.mem_write(machine.input+0x6000,name.encode()+bytes(32-len(name)))
        machine.uc.mem_write(machine.input+0x6040,group.encode()+bytes(32-len(group)))
        machine.write(machine.runtime+88,entry)
        return machine.call('script_app_glue',machine.input+0x6000,machine.input+0x6040)

    def test_korg_app_registers_each_script_once_in_a_group_and_refuses_a_seventeenth(self):
        machine,built=self.machine()
        base=self.apps_base(machine,built)
        self.assertEqual(self.call_glue(machine,built,'Snake','GAMES',0x1000),(0,0))
        self.assertEqual(self.call_glue(machine,built,'Other','TOOLS',0x1000),(0,0),'the same script is the same app')
        self.assertEqual(self.call_glue(machine,built,'Klicker','TOOLS',0x2000),(1,0))
        self.assertEqual([machine.read(base+4),machine.read(base+8),machine.read(base+8+12+8)],[2,0x1000,1])
        self.assertEqual(machine.read(base+8+4),machine.input+0x6000,'the name stays in the block that holds it')
        error=contract_data()['error']['API_ARG']
        self.assertEqual(self.call_glue(machine,built,'X','MUSIC',0x3000),(0,error))
        self.assertEqual(self.call_glue(machine,built,'','GAMES',0x3000),(0,error))
        self.assertEqual(self.call_glue(machine,built,'X','GAMESX',0x3000),(0,error),'the group is compared whole')
        for i in range(14): self.assertEqual(self.call_glue(machine,built,'A%d'%i,'TOOLS',0x4000+i)[0],2+i)
        machine.write(MENU_STATE+36,0)
        self.assertEqual(self.call_glue(machine,built,'Late','GAMES',0x5000),(0xffffffff,0))
        self.assertEqual(machine.read(base+4),16)
        self.assertEqual(machine.read(MENU_STATE+36),0x37,'the import page says that no app place is left')

    def test_take_and_release(self):
        machine,built=self.machine()
        base=self.apps_base(machine,built)
        manager=machine.read(0xC03404C0)
        entry=self.app_script(machine)
        other=self.app_script(machine)
        machine.write(machine.runtime+88,other)
        machine.write(manager+0x2c,3)
        self.assertEqual(machine.call('script_display_take_glue')[0],0,'not while another screen shows')
        machine.write(manager+0x2c,1)
        machine.uc.mem_write(machine.runtime+built.symbols['RT_DISPLAY'],b'\xaa'*1024)
        self.assertEqual(machine.call('script_display_take_glue'),(1,0))
        self.assertEqual(machine.read(base),other)
        self.assertEqual(bytes(machine.uc.mem_read(machine.runtime+built.symbols['RT_DISPLAY'],1024)),bytes(1024))
        self.assertEqual(machine.call('script_display_take_glue')[0],1,'taking it twice is the same take')
        machine.write(machine.runtime+88,entry)
        self.assertEqual(machine.call('script_display_take_glue')[0],0,'one owner at a time')
        machine.call('script_display_release_glue')
        self.assertEqual(machine.read(base),other,'only the owner can release')
        machine.write(machine.runtime+88,other)
        machine.call('script_display_release_glue')
        self.assertEqual(machine.read(base),0)
        self.declare(machine,built,[entry])
        machine.write(machine.runtime+88,entry)
        self.assertEqual(machine.call('script_display_take_glue')[0],0,'an app is opened from the menu, not by itself')
        machine.write(machine.runtime+88,other)
        machine.call('script_display_take_glue')
        self.assertEqual(self.input(machine,[0,13,1,0,0]),0xC0028380)
        self.assertEqual(machine.read(base),0,'EXIT ends a takeover like it closes an app')
        self.assertEqual(redraw(machine),(1,0),'the firmware repaints its main screen whole')
        self.assertEqual(self.drain(machine),[(21,other,0,0)])

    def test_public_patch_manifest_has_only_own_changes_and_registered_hooks(self):
        built=build(contract_data()['include'])
        patch=built.patch_manifest()
        self.assertEqual((patch['format'],patch['version'],patch['id']),('gelumpe-patch',1,'script-runtime'))
        self.assertEqual(len(patch['changes']),len(built.sections)+len(SITES)+len(WORDS)+3)
        for change,(address,data) in zip(patch['changes'],built.sections):
            self.assertEqual(change['file'],address-RAM_BASE+0x100)
            self.assertEqual(change['bytes'],data.hex())
            self.assertEqual(change['expect'],hashlib.sha256(b'\xff'*len(data)).hexdigest())
        first=len(built.sections)
        for change,(address,word,_) in zip(patch['changes'][first:first+len(SITES)],built.profile.sites):   # the build's sites (FILTER TOGGLE differs on Hacktribe)
            self.assertEqual(change['file'],address-RAM_BASE+0x100)
            self.assertEqual(change['expect'],hashlib.sha256(struct.pack('<I',word)).hexdigest())
            self.assertEqual(int.from_bytes(bytes.fromhex(change['bytes']),'little')>>24,0xea)
        self.assertEqual(len(patch['hooks']),40)
        self.assertEqual((patch['hooks'][3]['site'],patch['hooks'][3]['chain']),('0xC004C1B4','save'))
        self.assertEqual(patch['hooks'][0]['chain'],['key-dispatch','pattern-set'])
        self.assertEqual(patch['hooks'][0]['swallow'],True)
        self.assertEqual(patch['hooks'][1]['chain'],'frame')
        self.assertEqual(patch['hooks'][1]['position'],'after')
        self.assertEqual((patch['hooks'][2]['site'],patch['hooks'][2]['chain']),('0xC0038D68','start'))
        card=sum(built.symbols[end]-built.symbols[start] for start,end in [('script_early_hook','script_early_end'),('boot_light_hook','boot_light_end'),('script_card_hook','script_card_wrapper_end'),('script_card_load','script_card_load_end'),('script_save_hook','script_save_hook_end'),('script_write_hook','script_write_hook_end')])
        self.assertEqual(len(patch['startPhase']),130)
        pairs=[('script_input_hook','script_input_pass_end'),('script_input_literals','script_input_literals_end'),
            ('script_frame_hook','script_frame_wrapper_end'),('script_frame_run','frame_gate_open'),('frame_return','script_frame_return_end'),
            ('script_ring_post','script_frame_hook'),('script_clock_update','script_play_glue'),('script_app_glue','script_display_take_glue')]
        pairs+=[('blechy_boot','blechy_boot_end'),('menu_arm','menu_arm_end'),('menu_arm_load','menu_arm_load_end'),('menu_settings_load','menu_settings_end'),('menu_needs_confirm','menu_confirm'),('menu_recount','menu_recount_end'),('menu_event_right','menu_hooks_end'),('card_widget','card_frame'),('battery_model','battery_put'),('batt_put_pool','card_widget'),('card_frame_out','batt_percent_glyph'),('led_meter_hook','look_hooks_end'),
            ('shortcut_input','shortcut_tick'),('pv_where','preview_input_end'),('rs_input','rs_input_end'),('preview_command','pvc_idle_end'),('pvc_pool','pvc_pool_end'),('kp_input','kp_tick'),('shortcut_pool','shortcut_end'),('egg_sample_load','egg_sample_boot_end'),('bootmenu_start','bootmenu_end'),('migrate_start','migrate_end'),('fx_card_load','fx_card_load_end'),('transfer_arm','transfer_arm_end'),('script_popup_input','script_popup_frame'),('remap_input','events_post'),('objects_row','objects_end'),('audio_service','audio_columns'),('load_idle_hook','load_meter_frame'),('se_has_sample','se_has_end'),('lang_arm','lang_end'),('card_call','card_call_end'),('card_drv_rw','card_drv_end'),('paint_boot','paint_frame'),('paint_pool','paint_end'),('paint_input','paint_input_end'),('pi_pass','paint_line')]
        pairs+=[('rec_writer_open','nr_runtime_end'),('pl_init','pl_step'),('nr_format','nr_format_end'),('nr_requires_capture','nr_capture_apps_end'),('audio_command_hook','nr_command_end'),('nr_setup_enter','nr_ui_end'),('nr_defer','nr_card_code_end'),('nr_frame','nr_frame_end')]   # native recording (recording_*.s)
        spans=sum(built.symbols[end]-built.symbols[start] for start,end in pairs)
        self.assertEqual(sum(span['length'] for span in patch['startPhase']),spans+len(SITES)*4+2*4+184+4+card+len(built.sections[-1][1])+len(built.sections[0][1]))
        size=lambda change: len(change['bytes'])//2 if 'bytes' in change else change['copy']['length']
        written=set()
        for change in patch['changes']: written.update(range(change['file'],change['file']+size(change)))
        for span in patch['startPhase']:
            self.assertTrue(set(range(span['file'],span['file']+span['length']))<=written)
            self.assertGreater(len(span['why']),10)
        self.assertNotIn('expected',str(patch))

    def test_builder_rejects_original_literal_and_area_changes(self):
        built=build(contract_data()['include'])
        base=bytearray(b'\xff'*0x200100)
        for address,value,_ in built.profile.sites:
            struct.pack_into('<I',base,address-RAM_BASE+0x100,value)
        for address,value,_ in WORDS:
            struct.pack_into('<I',base,address-RAM_BASE+0x100,value)
        struct.pack_into('<I',base,0xC0083710-RAM_BASE+0x100,0xC031BB2C)
        patched=built.apply(base)
        for address,_,name in built.profile.sites:
            word=struct.unpack_from('<I',patched,address-RAM_BASE+0x100)[0]
            self.assertEqual(word>>24,0xea)
        for address in [0xC0083710,built.layout['code'],built.layout['runtime'],built.layout['card'],built.layout['input']]:
            changed=bytearray(base)
            changed[address-RAM_BASE+0x100]^=1
            with self.subTest(address=address),self.assertRaises(ValueError): built.apply(changed)

    def test_the_pool_lies_above_the_image_in_the_sample_swaps_gap(self):
        built=build(contract_data()['include'])
        self.assertGreaterEqual(built.layout['pool'],0xC0200000)
        self.assertEqual(built.layout['poolEnd'],script_hooks.POOL_END)
        swap=(ROOT/'tools/patch/sample_swap.py').read_text()
        self.assertIn(f"PLUGIN_POOL, PLUGIN_POOL_END = {built.layout['pool']:#X}, {built.layout['poolEnd']:#X}".replace('0X','0x'),swap)

    # ---- Blechy, the app built into BLECH: his block lies in the image, outside the pool ----

    def arm_menu(self,machine,level=0):
        """The BLECH menu armed (EXIT was not held), at `level` of its screen."""
        machine.uc.mem_write(MENU_STATE,bytes(0x200))
        machine.write(MENU_STATE,1)
        machine.write(MENU_STATE+0xE0,level)
        return MENU_STATE

    def booted(self,machine,built):
        self.arm_menu(machine)
        machine.write(machine.runtime+96,0xffffffff)
        self.assertEqual(machine.call('blechy_boot',machine.runtime)[0],1)
        return machine.read(machine.runtime)

    def test_a_block_can_stay_outside_the_pool(self):
        machine,built=self.machine()
        block=built.sections[-1][1]
        error,entry=machine.call('script_load_block_ex',machine.runtime,BLECHY_BLOCK,len(block),1)
        self.assertEqual(error,0)
        size=built.symbols['SCRIPT_ENTRY_SIZE']
        vars=struct.unpack_from('<I',block,built.symbols['HDR_VAR_COUNT'])[0]
        self.assertEqual((machine.read(entry+4),machine.read(entry+8)),(BLECHY_BLOCK,entry+size),'the entry points at the image, its variables follow the entry')
        self.assertEqual(machine.read(machine.runtime+16),size+vars*4,'only the entry and the variables take room in the pool')
        _,copied=machine.call('script_load_block_ex',machine.runtime,BLECHY_BLOCK,len(block),0)
        _,again=machine.call('script_load_block',machine.runtime,BLECHY_BLOCK,len(block))
        self.assertEqual(machine.read(again+4),again+size,'script_load_block copies the block into the pool as before')
        self.assertEqual(machine.read(machine.runtime+16),size+vars*4+2*(size+len(block)+vars*4))

    def test_the_boot_without_an_armed_menu_changes_nothing(self):
        machine,built=self.machine()
        machine.call('script_runtime_init',machine.runtime,machine.arena,131072)
        machine.write(machine.runtime+96,0xffffffff)
        machine.write(machine.runtime,0xffffffff)
        self.assertEqual(machine.call('blechy_boot',machine.runtime)[0],0,'the menu reads FF: EXIT was held')
        self.assertEqual((machine.read(machine.runtime),machine.read(machine.runtime+96)),(0xffffffff,0xffffffff))

    def test_the_boot_loads_him_registers_him_hidden_runs_his_start_and_arms_the_runtime(self):
        machine,built=self.machine()
        entry=self.booted(machine,built)
        base=self.apps_base(machine,built)
        self.assertEqual(machine.read(entry+12),2,'his start body ran')
        self.assertEqual(machine.read(machine.runtime+96),1)
        hidden=built.symbols['SCRIPT_APPS_BUILTIN_GROUP']
        self.assertEqual([machine.read(base),machine.read(base+4),machine.read(base+8),machine.read(base+16)],[0,1,entry,hidden],'app 0 of a group no menu lists')
        self.assertEqual(machine.read(base+12),machine.read(entry+4)+built.symbols['HDR_NAME'])
        self.assertEqual(self.drain(machine),[],'booting posts nothing')

    def test_he_is_no_plugin_of_the_card_for_the_menu_the_store_and_the_leds(self):
        machine,built=self.machine()
        him=self.booted(machine,built)
        self.assertEqual(machine.call('menu_entry',0)[0],0,'no page of the PLUGINS group is his')
        machine.call('menu_recount')
        self.assertEqual(machine.read(MENU_STATE+40),0,'he is not counted')
        plugin=self.event_script(machine)
        self.assertEqual(machine.read(him),plugin,'the plugin of the card follows him in the list')
        self.assertEqual(machine.call('menu_entry',0)[0],plugin)
        self.assertEqual(machine.call('menu_entry',1)[0],0)
        machine.call('menu_recount')
        self.assertEqual(machine.read(MENU_STATE+40),1)

    def test_the_card_can_be_loaded_behind_him_and_a_damaged_file_leaves_him_alone(self):
        machine,built=self.machine()
        him=self.booted(machine,built)
        self.assertEqual(machine.read(him+12),2)
        self.assertEqual(machine.call('blechy_boot',machine.runtime)[0],1,'the loader starts over with him alone')
        again=machine.read(machine.runtime)
        self.assertEqual((machine.read(again),machine.read(again+12),machine.read(machine.runtime+4)),(0,2,again),'one entry, started again, armed')
        self.assertEqual(machine.read(machine.runtime+96),1)

    def test_the_app_limit_for_plugins_stays_sixteen_with_him_in_the_table(self):
        machine,built=self.machine()
        self.booted(machine,built)
        base=self.apps_base(machine,built)
        for i in range(16): self.assertEqual(self.call_glue(machine,built,'A%d'%i,'TOOLS',0x4000+i)[0],1+i)
        self.assertEqual(self.call_glue(machine,built,'Late','GAMES',0x5000),(0xffffffff,0))
        self.assertEqual(machine.read(base+4),17)
        self.assertEqual(self.call_glue(machine,built,'Blechy','GAMES',machine.read(base+8)),(0,0),'his own call only names him')
        self.assertEqual(machine.read(base+8+8),built.symbols['SCRIPT_APPS_BUILTIN_GROUP'],'and his group stays hidden')

    def page(self,machine,screen=0x2D,level=3):
        self.arm_menu(machine,level)
        machine.write(machine.input+0x202C,screen)
        machine.write(machine.runtime+100,1)

    def test_he_opens_on_his_page_and_closes_when_the_firmware_leaves_it(self):
        machine,built=self.machine()
        him=self.booted(machine,built)
        base=self.apps_base(machine,built)
        self.page(machine)
        machine.call('blechy_follow')
        self.assertEqual(machine.read(base),him,'landing on the page opens him')
        self.assertEqual(self.drain(machine),[(20,him,0,0)],'he is told he is open')
        self.assertEqual(machine.read(machine.runtime+180),1,'the display is his')
        machine.call('blechy_follow')
        self.assertEqual(self.drain(machine),[],'once')
        for frame in range(6): machine.call('script_frame_run',machine.runtime)
        self.assertEqual(machine.read(base),him,'he stays open for as long as the page shows, with no grace to run out')
        machine.write(machine.input+0x202C,3)
        machine.call('script_frame_run',machine.runtime)
        self.assertEqual(machine.read(base),0,'any other screen closes him')
        self.assertEqual(redraw(machine),(1,0),'and the firmware repaints')
        machine.write(machine.input+0x202C,0x2D)
        machine.call('script_frame_run',machine.runtime)
        self.assertEqual(machine.read(base),him,'a second landing opens him again')

    def test_he_does_not_open_on_the_other_pages_of_the_menu_or_with_the_menu_off(self):
        machine,built=self.machine()
        him=self.booted(machine,built)
        base=self.apps_base(machine,built)
        for level in (0,1,2):
            self.page(machine,0x2D,level)
            machine.call('script_frame_run',machine.runtime)
            self.assertEqual(machine.read(base),0,'level %d of the screen is a menu'%level)
        self.page(machine,0x2D,3)
        machine.write(self.arm_menu(machine,3),0xffffffff)
        machine.call('script_frame_run',machine.runtime)
        self.assertEqual(machine.read(base),0,'an unarmed menu has no page of his')

    def test_his_page_does_not_close_a_plugin_app_and_a_plugin_app_does_not_close_him(self):
        machine,built=self.machine()
        him=self.booted(machine,built)
        base=self.apps_base(machine,built)
        app=self.app_script(machine)
        machine.write(base+4,2)
        machine.write(base+8+12,app)
        machine.write(base+8+12+4,machine.input+0x7000)
        machine.write(base+8+12+8,0)
        self.page(machine,1,0)
        machine.write(machine.runtime+100,1)
        self.assertEqual(machine.call('script_app_open',1)[0],1)
        machine.call('script_frame_run',machine.runtime)
        self.assertEqual(machine.read(base),app,'on the main screen the follower leaves the plugin app alone')
        machine.call('script_app_close',machine.runtime)
        frames=machine.variables(app)[2]
        self.page(machine)
        machine.call('script_frame_run',machine.runtime)
        machine.call('script_frame_run',machine.runtime)
        self.assertEqual(machine.read(base),him)
        self.assertEqual(machine.variables(app)[2],frames,'a closed app gets no frame')

    def test_the_keys_and_the_wheels_reach_the_firmware_on_his_page_and_only_the_touchpad_reaches_the_plugins(self):
        machine,built=self.machine()
        him=self.booted(machine,built)
        self.page(machine)
        machine.write(machine.runtime+148,0xffffffff)
        machine.call('script_frame_run',machine.runtime)
        self.drain(machine)
        for message,seen in [([0,0x0C,1,0,0],[]),([0,13,1,0,0],[]),([0,2,1,0,0],[]),([1,0,0,255,0],[]),([4,5,0,100,1],[]),
                             ([0,34,1,0,0],[(3,34,0,0)]),([5,1,144,2,88],[(8,400,600,1)]),([0,34,0,0,0],[(4,34,0,0)])]:
            with self.subTest(message=message):
                self.assertEqual(self.input(machine,message),0xC0028380,'the firmware gets everything: EDIT pages on, EXIT leaves')
                self.assertEqual(self.drain(machine),seen)
        self.page(machine,0x2D,0)
        self.assertEqual(self.input(machine,[0,34,1,0,0]),0xC0028380)
        self.assertEqual(self.drain(machine),[],'the other pages of the menu show the plugins nothing, as before')

    def test_meter_dedupe_sends_only_a_change(self):
        """meter_dedupe_hook at 0xC0087608: an unforced send of a meter LED (0x4C to 0x57) whose brightness and second message byte
        equal the last one returns from the send function, a change or a forced send goes the send path with r3 = LED + 9, any
        other LED, an unarmed menu and the loading screen go on at 0xC008760C with the flags of cmp r2, #0; the loading screen
        forgets the LED's word."""
        machine,_ = self.machine()
        machine.uc.mem_map(0xC0087000,4096)
        manager = machine.input+0x6000
        machine.uc.mem_write(manager,bytes(0xC00))
        machine.uc.mem_write(METER_SENT,b'\xff'*48)
        def send(led,force,bright,mode=1):
            machine.uc.mem_write(manager+0x4E+8*led,bytes([bright,mode]))
            frame = machine.stack+0xF0000
            machine.uc.mem_write(frame,struct.pack('<4I',0x33,manager,0x55,machine.stop))
            for reg,value in ((UC_ARM_REG_R0,manager),(UC_ARM_REG_R1,led),(UC_ARM_REG_R2,force),(UC_ARM_REG_R3,0),(UC_ARM_REG_R4,manager)):
                machine.uc.reg_write(reg,value)
            machine.uc.reg_write(UC_ARM_REG_SP,frame)
            machine.uc.reg_write(UC_ARM_REG_CPSR,0x60000013)
            stops = [machine.uc.hook_add(UC_HOOK_CODE,lambda uc,*_:uc.emu_stop(),begin=at,end=at) for at in (0xC008760C,0xC008764C,machine.stop)]
            try:
                machine.uc.emu_start(machine.symbols['meter_dedupe_hook'],machine.stop,count=200)
            finally:
                for stop in stops: machine.uc.hook_del(stop)
            pc = machine.uc.reg_read(UC_ARM_REG_PC)
            self.assertEqual(machine.uc.reg_read(UC_ARM_REG_R4),manager)
            self.assertEqual(machine.uc.reg_read(UC_ARM_REG_R1),led)
            if pc==0xC008760C:
                self.assertEqual(bool(machine.uc.reg_read(UC_ARM_REG_CPSR)&0x40000000),force==0)
                self.assertEqual(machine.uc.reg_read(UC_ARM_REG_SP),frame)
                return 'pass'
            if pc==0xC008764C:
                self.assertEqual(machine.uc.reg_read(UC_ARM_REG_R3),led+9)
                self.assertEqual(machine.uc.reg_read(UC_ARM_REG_SP),frame)
                return 'send'
            self.assertEqual(pc,machine.stop)
            self.assertEqual(machine.uc.reg_read(UC_ARM_REG_SP),frame+16)
            return 'skip'
        word = lambda led: machine.read(METER_SENT+4*(led-0x4C))
        self.assertEqual(send(0x50,0,100),'pass')    # unarmed (FF): the firmware's way, nothing kept
        self.assertEqual(send(0x50,1,100),'pass')
        self.assertEqual(word(0x50),0xFFFFFFFF)
        machine.write(MENU_STATE,1)
        screens = machine.read(0xC03404C0)
        machine.write(screens+0x2C,0)                # the loading screen: the firmware's way
        self.assertEqual(send(0x50,0,100),'pass')
        machine.write(0xC03404C0,0)                  # no screen manager yet
        self.assertEqual(send(0x50,0,100),'pass')
        machine.write(0xC03404C0,0xFFFFFFFF)
        self.assertEqual(send(0x50,0,100),'pass')
        machine.write(0xC03404C0,screens)
        machine.write(screens+0x2C,1)                # the main screen
        self.assertEqual(word(0x50),0xFFFFFFFF)
        self.assertEqual(send(0x10,0,100),'pass')    # not a meter LED
        self.assertEqual(send(0x4B,0,100),'pass')
        self.assertEqual(send(0x58,0,100),'pass')
        self.assertEqual(send(0x50,0,100),'send')
        self.assertEqual(word(0x50),0x10000|1<<8|100)
        self.assertEqual(send(0x50,0,100),'skip')
        self.assertEqual(send(0x51,0,100),'send')    # each LED has its own word
        self.assertEqual(send(0x50,0,101),'send')
        self.assertEqual(send(0x50,0,101,2),'send')  # the mode counts too
        self.assertEqual(send(0x50,0,101,2),'skip')
        self.assertEqual(send(0x50,1,101,2),'send')  # forced: always
        self.assertEqual(send(0x50,0,1),'send')      # brightness 1 goes out (Korg's compare would keep it back)
        self.assertEqual(send(0x50,0,1),'skip')
        machine.uc.mem_write(manager+0xb78,b'\x01')  # the firmware's power save darkens the meter: brightness 0 is sent once
        self.assertEqual(send(0x50,0,1),'send')
        self.assertEqual(word(0x50),0x10000|1<<8)
        self.assertEqual(send(0x50,0,77),'skip')
        machine.uc.mem_write(manager+0xb78,b'\x00')
        self.assertEqual(send(0x50,0,77),'send')
        self.assertEqual(send(0x57,0,0),'send')
        self.assertEqual(send(0x57,0,0),'skip')
        self.assertEqual(send(0x4C,0,0),'send')
        machine.write(screens+0x2C,0)                # a send on the loading screen goes out unchecked and forgets the word,
        self.assertEqual(send(0x4C,0,50),'pass')     # so back on a screen the same value as before goes out again
        self.assertEqual(word(0x4C),0xFFFFFFFF)
        self.assertEqual(word(0x57),0x10000|1<<8)
        machine.write(screens+0x2C,1)
        self.assertEqual(send(0x4C,0,0),'send')


@unittest.skipUnless(UNICORN_AVAILABLE, 'Unicorn is required for native settings tests')
class MenuSettingsTests(unittest.TestCase):
    def test_off_flags_survive_mixed_settings_and_pad_calls(self):
        for build_name in ('hacktribe', 'stock', 'synth'):
            built = build(contract_data()['include'], build=build_name)
            machine = BareMachine(built.vm)
            for address, data in built.sections:
                for page in range(address & ~4095, (address + len(data) + 4095) & ~4095, 4096):
                    if not any(a <= page <= b for a, b, _ in machine.uc.mem_regions()):
                        machine.uc.mem_map(page, 4096)
                machine.uc.mem_write(address, data)
            machine.symbols.update(built.symbols)
            symbols = machine.symbols
            state = symbols['MENU_STATE']
            opened = []
            knob = [0]                  # +44 of pad-colors: 1 when KNOB LEDS is OFF
            def glue(uc, address, size, _):
                if address == symbols['menu_pc_call']:
                    offset = uc.reg_read(UC_ARM_REG_R1)
                    uc.reg_write(UC_ARM_REG_R0, {20: 2, 28: 13, 4: 0x120, 44: knob[0]}[offset])
                    uc.reg_write(UC_ARM_REG_R1, 0xdeadbeef)
                    uc.reg_write(UC_ARM_REG_R2, 0xa5a5a5a5)
                    uc.reg_write(UC_ARM_REG_PC, uc.reg_read(UC_ARM_REG_LR))
                elif address == symbols['FS_OPEN']:
                    opened.append(bytes(uc.mem_read(symbols['MENU_FILE_A'], 24)))
                    uc.reg_write(UC_ARM_REG_PC, machine.stop)
            for page in (symbols['FS_OPEN'] & ~4095, symbols['MENU_FILE_A'] & ~4095, symbols['LP_CODE'] & ~4095):
                if not any(a <= page <= b for a, b, _ in machine.uc.mem_regions()):
                    machine.uc.mem_map(page, 4096)
            machine.uc.mem_map(0x01E26000, 4096)                # the card switch (GPIO 4.1) low: a card is in, the save goes to the file
            if not any(a <= 0xC06A2000 <= b for a, b, _ in machine.uc.mem_regions()):
                machine.uc.mem_map(0xC06A2000, 4096)            # script_card_gate.s: CG_STARTED 0, no scheduler, card_call goes straight to FatFs
            machine.write(symbols['LP_CODE'], 0xFFFFFFFF)       # a set without the patch last-pattern
            machine.write(symbols['SP_CODE'], 0xFFFFFFFF)       # a set without the patch stereo-pad
            machine.uc.hook_add(UC_HOOK_CODE, glue, begin=symbols['menu_pc_call'], end=symbols['menu_pc_call'])
            machine.uc.hook_add(UC_HOOK_CODE, glue, begin=symbols['FS_OPEN'], end=symbols['FS_OPEN'])
            machine.write(symbols['HOOK_RUNTIME'] + symbols['RT_HEAD'], 0)
            for run, mfx, pc, na, tm in itertools.product(range(2), range(2), range(2), range(2), range(3)):
                with self.subTest(build=build_name, run=run, mfx=mfx, pc=pc, na=na, tm=tm):
                    machine.uc.mem_write(state - 32, bytes(544))
                    machine.uc.mem_write(state + symbols['M_IDLE'], bytes([1]))   # IDLE SAVE ON: no bit in byte 7
                    for name, value in [('M_SET_RUN', run), ('M_SET_MFX', mfx), ('M_PC', pc), ('M_NA', na), ('M_TM', tm), ('M_KP', 1), ('M_FT', 1), ('M_AS', 1)]:
                        machine.write(state + symbols[name], value)
                    for name, value in [('MX_INTENS', 9), ('MX_SAVE', 5)]:
                        machine.uc.mem_write((state + symbols[name]) & 0xffffffff, bytes([value]))
                    machine.uc.mem_write((state + symbols['MX_METER']) & 0xffffffff, bytes([1, 2, 3, 4]))
                    opened.clear()
                    machine.call('menu_settings_save')
                    self.assertEqual(len(opened), 1)
                    data = opened[0]
                    expected = run | (mfx << 1) | ((1-pc) << 2) | ((tm == 0) << 3) | ((1-na) << 4) | ((tm == 2) << 5)
                    expected |= (6 << 8) | (5 << 12) | ((1 | (2 << 3) | (3 << 6) | (4 << 9)) << 16)
                    expected |= (2 << 28) | (1 << 6) | (1 << 31)
                    self.assertEqual(struct.unpack_from('<I', data, 12)[0], expected)
                    self.assertEqual(struct.unpack_from('<I', data, 16)[0], 0x80000120)
                    self.assertEqual(struct.unpack_from('<I', data, 20)[0], zlib.crc32(data[:20]))
                    self.assertEqual(data[5], 0)
            # with the patch stereo-pad, STEREO 1 PAD OFF is bit 2 of byte 5; byte 7 (the count's high byte) stays 0
            for setting, byte5 in ((0, 4), (1, 0), (0xFFFFFFFF, 0)):
                with self.subTest(build=build_name, stereo=setting):
                    machine.write(symbols['SP_CODE'], 0xE59FC08C)
                    machine.write(symbols['SP_SETTING'], setting)
                    opened.clear()
                    machine.call('menu_settings_save')
                    self.assertEqual((opened[0][5], opened[0][7]), (byte5, 0))
            machine.write(symbols['SP_CODE'], 0xFFFFFFFF)
            # with the patch last-pattern, LAST PATTERN OFF is bit 3 of byte 5, next to METER LOUD RAINBOW (bit 0)
            for setting, loud, byte5 in ((0, 0, 8), (0, 8, 9), (1, 8, 1), (0xFFFFFFFF, 0, 0)):
                with self.subTest(build=build_name, last=setting, loud=loud):
                    machine.write(symbols['LP_CODE'], 0xE1A04000)
                    machine.write(symbols['LP_SETTING'], setting)
                    machine.uc.mem_write((state + symbols['MX_METER']) & 0xffffffff, bytes([1, 2, 3, loud]))
                    opened.clear()
                    machine.call('menu_settings_save')
                    self.assertEqual((opened[0][5], opened[0][7]), (byte5, 0))
            machine.write(symbols['LP_CODE'], 0xFFFFFFFF)
            # KNOB LEDS OFF (pad-colors) is bit 6 of byte 5, next to METER LOUD RAINBOW (bit 0)
            for off, loud, byte5 in ((1, 0, 0x40), (1, 8, 0x41), (0, 8, 1)):
                with self.subTest(build=build_name, knob=off, loud=loud):
                    knob[0] = off
                    machine.uc.mem_write((state + symbols['MX_METER']) & 0xffffffff, bytes([1, 2, 3, loud]))
                    opened.clear()
                    machine.call('menu_settings_save')
                    self.assertEqual((opened[0][5], opened[0][7]), (byte5, 0))
            knob[0] = 0
            machine.uc.mem_write((state + symbols['MX_METER']) & 0xffffffff, bytes([1, 2, 3, 4]))
            # both patches: STEREO 1 PAD OFF (bit 2) and LAST PATTERN OFF (bit 3) stay next to METER LOUD RAINBOW (bit 0)
            machine.write(symbols['SP_CODE'], 0xE59FC08C)
            machine.write(symbols['SP_SETTING'], 0)
            machine.write(symbols['LP_CODE'], 0xE1A04000)
            machine.write(symbols['LP_SETTING'], 0)
            machine.uc.mem_write((state + symbols['MX_METER']) & 0xffffffff, bytes([1, 2, 3, 8]))
            opened.clear()
            machine.call('menu_settings_save')
            self.assertEqual((opened[0][5], opened[0][7]), (0xD, 0))
            # KEY PADS OFF is bit 4 of byte 5, next to them
            machine.write(state + symbols['M_KP'], 0)
            opened.clear()
            machine.call('menu_settings_save')
            self.assertEqual((opened[0][5], opened[0][7]), (0x1D, 0))
            # FILTER TOGGLE OFF is bit 5
            machine.write(state + symbols['M_FT'], 0)
            opened.clear()
            machine.call('menu_settings_save')
            self.assertEqual((opened[0][5], opened[0][7]), (0x3D, 0))
            # AUTO SAVE OFF is bit 7
            machine.write(state + symbols['M_AS'], 0)
            opened.clear()
            machine.call('menu_settings_save')
            self.assertEqual((opened[0][5], opened[0][7]), (0xBD, 0))
            machine.write(state + symbols['M_AS'], 1)
            machine.write(state + symbols['M_FT'], 1)
            machine.write(state + symbols['M_KP'], 1)
            machine.write(symbols['SP_CODE'], 0xFFFFFFFF)
            machine.write(symbols['LP_CODE'], 0xFFFFFFFF)

if __name__=='__main__': unittest.main()
