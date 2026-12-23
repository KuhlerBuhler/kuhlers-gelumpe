# SPDX-License-Identifier: GPL-2.0-only
"""Shared rig of the Build Mode probes and cases: a booted red copy and a synthetic resampling take.

The take writes generated PCM into the DSP model and hands Korg's finalizer the end address the DSP would report, so no
audio runs. `build_mode_probe.py resample_bf` runs the executed DSP core.
"""

import struct

import swap_cases as c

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
KEY = dict(c.KEYS, write=0x0E, left=0x08, part_left=0x0B, part_right=0x0F, bar1=0x1C, bar2=0x1D, bar3=0x1E, bar4=0x1F)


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
