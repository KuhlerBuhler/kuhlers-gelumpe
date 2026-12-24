# SPDX-License-Identifier: GPL-2.0-only
"""Shared rig of the Build Mode probes and cases: a booted red copy and a synthetic resampling take.

The take writes generated PCM into the DSP model and hands Korg's finalizer the end address the DSP would report, so no
audio runs. `build_mode_probe.py resample_bf` runs the executed DSP core.
"""

import struct

import unicorn

import menu_cases
import swap_cases as c
from tools.patch import arm, build_mode

START_TAKE, STOP_TAKE = 0xC0082F1C, 0xC0082D40
TRANSPORT = 0xC0030D28              # returns the transport object
SOURCE_MANAGER = 0xC0035AD8         # returns the source manager
CHANNELS_AT, SOURCE_AT = 0x704, 0x708
TWORD_AT = 0x308                    # in the transport object: 0 stop, 1 play, 10 ready, 11 records, 12 done
READY, RECORDS, DONE = 10, 11, 12
DSP_LIMIT, DSP_TARGET, DSP_END = 0xFF903208, 0xFF903204, 0xFF903210
SAMPLING_WINDOW = 0x2A
TASK_AT = "save_requested"          # runs in the CommandTask once per swap round, before any owner is taken
LEASE = 0xC27A0000
LED_MANAGER, LED_SEND = 0xC0345A1C, 0xC00875F4     # (manager, led, force); +0x4E + 8 * led the brightness, +0xB98 1 while it holds them back
CLOCK_MODE_CHANGED, CLOCK_MODE_AT = 0xC009A860, 44  # what GLOBAL calls after a change; the setting in the global block
KEY = dict(c.KEYS, write=0x0E, left=0x08, right=0x0C, part_left=0x0B, part_right=0x0F, bar1=0x1C, bar2=0x1D, bar3=0x1E, bar4=0x1F, pattern_set=0x1B)


def tone(frames, channels=1, peak=12000, silence=(0, 0)):
    """A deterministic ramp per channel with silent frames at the start and the end."""
    out = bytearray()
    head, tail = silence
    for i in range(frames):
        for channel in range(channels):
            quiet = i < head or i >= frames - tail
            value = 0 if quiet else ((i * (37 + 6 * channel)) % (2 * peak)) - peak or 1
            out += struct.pack("<h", value)
    return bytes(out)


class Box(c.Box):
    """swap_cases.Box with the transport, the windows and a synthetic take."""

    def __init__(self, *args, **kw):
        super().__init__(*args, **kw)
        if self.m.dsp_backend is None:
            self.m.dsp_mem.update(self.dsp)
            self.dsp = self.m.dsp_mem       # what the swap writes is what the firmware's card save reads
            self._keep_recorder_words()

    def _keep_recorder_words(self):
        """What is written to the DSP's recording words can be read back, as on the DSP."""
        write = self.m.write

        def kept(address, value):
            transfer = self.m.dsp_xfer
            if address == c.DSP_DATA and transfer and transfer[0] == 0xAB and transfer[2] > 0 and transfer[1] >> 8 == DSP_LIMIT >> 8:
                self.m.dsp_mem[transfer[1]] = value & 0xFFFF
            return write(address, value)
        self.m.write = kept

    def tap(self, name, wait=0.4, hold=0.1):
        self.m.press(KEY[name], True)
        self.run(hold)
        self.m.press(KEY[name], False)
        self.run(wait)

    def transport(self):
        return self.dev.call(TRANSPORT)

    def tword(self):
        return self.u32(self.transport_at + TWORD_AT)

    @property
    def transport_at(self):
        if not hasattr(self, "_transport"):
            self._transport = self.transport()
        return self._transport

    def window(self):
        """The object of the open window, 0 when none is open."""
        return self.u32(self.u32(0xC03404C0) + 0x24)

    def set_source(self, stereo):
        manager = self.dev.call(SOURCE_MANAGER)
        self.m.uc.mem_write(manager + CHANNELS_AT, struct.pack("<I", int(stereo)))
        self.m.uc.mem_write(manager + SOURCE_AT, struct.pack("<I", 1))

    def start_take(self, stereo=False, variant=0):
        self.set_source(stereo)
        return self.dev.call(START_TAKE, self.transport_at, variant)

    def feed_take(self, pcm, start):
        """What the DSP leaves behind after recording `pcm` from `start` on."""
        end = start + len(pcm)
        self.m.dsp_mem[DSP_END], self.m.dsp_mem[DSP_END + 2] = end & 0xFFFF, end >> 16
        for at in range(0, len(pcm), 2):
            self.m.dsp_mem[start + at] = struct.unpack_from("<H", pcm, at)[0]

    def fake_take(self, pcm, stereo=False):
        """Record `pcm`: returns (slot, extent) of the row the finalizer made; slot is None without one."""
        before = set(self.residents(range(c.spec.SAMPLE_COUNT)))
        start = self.u32(c.CURSOR)
        if self.start_take(stereo) != 1:
            return None, None
        self.feed_take(pcm, start)
        self.dev.call(STOP_TAKE, self.transport_at)
        new = [s for s in self.residents(range(c.spec.SAMPLE_COUNT)) if s not in before]
        return (new[0], self.extent(new[0])) if len(new) == 1 else (None, None)

    def in_command_task(self, source, *args):
        """Run test-only code once in the CommandTask, between two swap steps. r11 holds the swap's state block."""
        body = f"push {{r4-r12, lr}}\nldr r11, ={c.spec.STATE:#x}\n{source}\npop {{r4-r12, pc}}\n.pool"
        c.install_probe(self, body)
        return self.dev.call(c.PROBE_PAGE, *args, at=self.sym[TASK_AT])

    def export(self, slot, at):
        """Korg's descriptor export: (status, DSP start, PCM bytes); 0x4A0 bytes go to `at`."""
        words = at + 0x4A0
        status = self.in_command_task("sub sp, sp, #8\nmov r4, #0\nstr r4, [sp]\nldr r12, =0xC004EBD4\nblx r12\nadd sp, sp, #8",
                                      slot, at, words, words + 4)
        return status, self.u32(words), self.u32(words + 4)

    def read_dsp(self, to, start, size):
        return self.in_command_task("call transfer", 0, to, start, (size + 1) // 2)

    def put_entry(self, slot, at, pcm, descriptor, bad_sum=False):
        """A cache entry at `at` for `slot`, as the swap's own fill leaves it."""
        padded = pcm.ljust((len(pcm) + 31) & ~31, b"\0")
        self.m.uc.mem_write(at, bytes(descriptor) + padded)
        total = sum(struct.unpack(f"<{(0x4A0 + len(padded)) // 4}I", bytes(descriptor) + padded)) & 0xFFFFFFFF
        self.m.uc.mem_write(c.spec.DIR + slot * 16, struct.pack("<4I", at, len(pcm), total ^ int(bad_sum), self.state("GEN")))

    def install(self, slot):
        """The swap's installer for a slot with a cache entry; returns its answer, the job then runs in the swap's steps."""
        return self.in_command_task("call start_install", slot)

    def delete_row(self, slot):
        """Delete a slot's row without touching the card, in the frame persist_delete has at that place."""
        return self.in_command_task(f"""mov r4, r0
call persist_enter
cmp r0, #0
bne refused
mov r5, #0
add lr, pc, #8
push {{r4-r10, r11, r12, lr}}
ldr r12, ={self.sym['persist_delete_row']:#x}
bx r12
refused:
back:""", slot)

    def points(self, slot):
        """The play table's row: DSP start, length to the end, loop."""
        row = self.meta_index(slot)
        return [self.u32(c.PLAYBACK + row * 16 + 4 * i) for i in range(4)]

    # ---- Build Mode's block (tools/patch/build_mode.py:WORDS)
    def word(self, name):
        offset, width = build_mode.WORDS[name]
        return int.from_bytes(self.m.uc.mem_read(build_mode.BLOCK + offset, width), "little")

    def set_word(self, name, value):
        offset, width = build_mode.WORDS[name]
        self.m.uc.mem_write(build_mode.BLOCK + offset, (value & (1 << 8 * width) - 1).to_bytes(width, "little"))

    def post_order(self, order, slot=0, entry=0):
        """Post an order in the order script_build.s writes the words."""
        assert self.word("ORDER") in (0, 0xFF), "an order is still open"
        for name in ("ODONE", "OWAIT", "TRIES", "OSUM", "OPHASE", "RESULT", "CANCEL"):
            self.set_word(name, 0)
        self.set_word("OSLOT", slot)
        self.set_word("OENTRY", entry)
        self.set_word("OSEQ", self.word("OSEQ") + 1)
        self.set_word("ORDER", order)

    def take_result(self, limit=8.0):
        """Wait for the open order's result and close it; 0 when none came."""
        self.until(lambda: self.word("RESULT") != 0, limit, 0.02)
        result = self.word("RESULT")
        if result:
            self.set_word("ORDER", 0)
            self.set_word("RESULT", 0)
        return result

    def order(self, order, slot=0, entry=0, limit=8.0):
        self.post_order(order, slot, entry)
        return self.take_result(limit)

    def save_locked(self, slot):
        """True when the automatic saving leaves the slot alone."""
        return bool(self.m.uc.mem_read(c.spec.NO_SAVE + slot // 8, 1)[0] >> slot % 8 & 1)

    # ---- its surface
    def live(self):
        """The live pattern block."""
        return bytes(self.m.uc.mem_read(self.u32(c.PATPTR) + 4, build_mode.PATTERN_BYTES))

    def open_menu_page(self):
        """BLECH > FEATURES > BUILD MODE, its last page."""
        menu_cases.for_build(self.payload)
        menu_cases.goto_group(self.dev, menu_cases.GROUP_FEATURES, 0)
        self.tap("left", 0.3)
        return menu_cases.texts_of(self.dev)

    def enter(self, limit=15.0):
        """Open Build Mode from its page; True when the surface is ready."""
        self.open_menu_page()
        self.tap("menu", 0.1)
        return self.until(lambda: self.word("ACTIVE") == 1 and self.word("WSTEP") == 0xFF, limit)

    def leave(self, limit=15.0):
        """EXIT to the start page, EXIT, MENU; True when everything is given back."""
        for _ in range(3):
            if self.word("PROMPT") == 1:
                break
            self.tap("exit", 0.4)
        self.tap("menu", 0.1)
        return self.until(lambda: self.word("ACTIVE") == self.word("LOW") == 0xFFFFFFFF, limit)

    def counted(self, address):
        """A list that grows by one at every run of the code at `address`."""
        hits = []
        self.m.uc.hook_add(unicorn.UC_HOOK_CODE, lambda *_: hits.append(self.now()), begin=address, end=address)
        self.m.uc.ctl_flush_tb()
        return hits

    def turn(self, clicks, wait=0.3):
        self.dev.turn(clicks, wait)

    def pad(self, index, wait=0.3, hold=0.1):
        self.m.send([4, index, 0, 100, 1])
        self.run(hold)
        self.m.send([4, index, 0, 0, 0])
        self.run(wait)

    def chord(self, held, name, wait=0.4):
        """`name` pressed while `held` is down."""
        self.m.press(KEY[held], True)
        self.run(0.1)
        self.tap(name, 0.1)
        self.m.press(KEY[held], False)
        self.run(wait)

    def lights(self):
        """{LED: brightness} as the panel gets them, filled from now on."""
        sent, uc = {}, self.m.uc

        def at(*_):
            manager, led = uc.reg_read(self.m.A.UC_ARM_REG_R0), uc.reg_read(self.m.A.UC_ARM_REG_R1)
            if not uc.mem_read(manager + 0xB98, 1)[0]:
                sent[led] = uc.mem_read(manager + 0x4E + 8 * led, 1)[0]
        uc.hook_add(unicorn.UC_HOOK_CODE, at, begin=LED_SEND, end=LED_SEND)
        uc.ctl_flush_tb()
        return sent

    def free_memory(self, size=None):
        """The firmware counts `size` bytes of free sample memory from now on; None: what there really is."""
        at = build_mode.FIRMWARE["FREE_NATIVE"]
        if not hasattr(self, "_free_native"):
            self._free_native = bytes(self.m.uc.mem_read(at, 16))
        code = self._free_native if size is None else arm.assemble(f"ldr r0, ={size}\nbx lr\n.pool", origin=at).bytes
        self.m.uc.mem_write(at, code)
        self.m.uc.ctl_flush_tb()

    def picture(self, path):
        self.dev.png(str(path))

    # ---- a take of Build Mode
    def idle(self, limit=15.0):
        """True when no step of Build Mode runs any more."""
        return self.until(lambda: self.word("WSTEP") == 0xFF and self.word("BUSY") == 0, limit)

    def recording(self, limit=5.0):
        """Wait until the transport records; False when it does not."""
        return self.until(lambda: self.tword() == RECORDS, limit, 0.01)

    def recording_end(self):
        """Where in its memory the DSP stops a recording."""
        return self.m.dsp_mem[DSP_LIMIT] | self.m.dsp_mem[DSP_LIMIT + 2] << 16

    def feed_recording(self, number=0):
        """What the DSP leaves behind when it stops at the end address the take gave it. Returns the PCM, another one per `number`."""
        start, stereo = self.u32(c.CURSOR), self.word("SET") & 1
        frames = (self.recording_end() - start) // (4 if stereo else 2)
        pcm = tone(frames, 2 if stereo else 1, 9000 + 500 * number, (300 + number, 500))
        self.feed_take(pcm, start)
        return pcm

    def record(self, number=0, limit=20.0):
        """WRITE, the take, and what comes behind it; returns the take's PCM, or None when none started."""
        self.tap("write", 0.0)
        if not self.recording():
            return None
        pcm = self.feed_recording(number)
        self.idle(limit)
        return pcm

    def row(self, step):
        """(entry, PCM bytes, pattern, flags, start, end, loop, room) of a step in the table in the lease."""
        at = build_mode.TABLE + 64 * (step - 1 + self.word("HASBASE"))
        words = struct.unpack("<16I", self.m.uc.mem_read(at, 64))
        return words[0], words[1], words[2], words[5], words[6], words[7], words[8], words[9]

    def result(self, step):
        """The PCM of a step's result in the lease, None without one."""
        entry, size = self.row(step)[:2]
        return bytes(self.m.uc.mem_read(entry + 0x4A0, size)) if entry else None

    def on_dsp(self, slot, size):
        return self.dsp_bytes(self.extent(slot)[0], size) if self.resident(slot) else None


class ClockedBox(Box):
    """A box whose MIDI IN carries a clock once `clock` was called."""
    pulse_ns = None

    def clock(self, bpm):
        """An external clock at `bpm`, None for the box's own."""
        self.m.uc.mem_write(self.u32(0xC033E6A0) + CLOCK_MODE_AT, bytes([3 if bpm else 0]))
        self.dev.call(CLOCK_MODE_CHANGED, 3 if bpm else 0)
        self.pulse_ns = 60e9 / bpm / 24 if bpm else None
        self.next_ns = self.m.time_ns + 1e6

    def run(self, seconds):
        if self.pulse_ns is None:
            super().run(seconds)
            return
        end = self.m.time_ns + seconds * 1e9
        while self.next_ns < end:
            if self.next_ns > self.m.time_ns:
                super().run((self.next_ns - self.m.time_ns) / 1e9)
            self.m.midi(b"\xf8")
            self.next_ns += self.pulse_ns
        if end > self.m.time_ns:
            super().run((end - self.m.time_ns) / 1e9)
