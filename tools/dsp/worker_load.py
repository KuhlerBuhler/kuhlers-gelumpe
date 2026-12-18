#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Where the DSP worker's time goes in a coupled ARM/DSP scene, and how fast it runs against real time.

record   boots the firmware in the coupled emulator (ARM and BFIN9 worker) up to the main screen, sets the
         scene and writes every worker request with a hash of its answer (the format of qemu_blocks.py). Two
         markers bound the measured window; a snapshot of all registers, L1 and 32 MiB SDRAM follows it.
profile  plays a recording back and cuts the advances of the window into slices of --slice cycles. After each
         slice it takes PC, IPEND and SP, so every sample stands for the same DSP time. The report sorts the
         samples into interrupt levels and tasks (by stack) and into the RTOS core, the audio code and the rest.
time     plays a recording back as recorded and takes the wall time of the advance requests (op 18 and 20) of
         the window: the worker alone against real time, without the ARM emulator. With --skipped it reports
         the cycles of the window the QEMU worker passed over as idle rounds instead (its statistics file,
         written on every request, would spoil the time).

profile and time check every answer against the recording, the snapshot included, so a run that reports ok
left the DSP in the recorded state.

Scenes: idle (main screen, sequencer stopped, the pattern the firmware starts with) and full (IFX ON and MFX
SEND on all 16 parts, notes on all of them, playing).

The modules of tools/emu come over PYTHONPATH:

    export PYTHONPATH=tools/emu
    tools/emu/.venv/bin/python tools/dsp/worker_load.py record SYSTEM.VSB --worker WORKER --scene full --trace T.gz
    tools/emu/.venv/bin/python tools/dsp/worker_load.py profile --worker WORKER --trace T.gz
    tools/emu/.venv/bin/python tools/dsp/worker_load.py time --worker WORKER --trace T.gz
"""
import argparse
import collections
import gzip
import hashlib
import json
import os
from pathlib import Path
import re
import struct
import tempfile
import time

from blackfin_backend import BlackfinBackend, BlackfinPort, BackendError, _ROMCall
from blackfin_rom import SysControl
from firmware import identify
from load_meter_cases import heavy
from machine import Machine, blank_flash
from qemu_blocks import CORE_HZ, HEADER, OK, ROM, SNAPSHOT, Recorder, answer_digest, entries, progress
from splash_cases import Dev

WINDOW_BEGIN, WINDOW_END = 3, 4         # marker kinds; 1 and 2 are the snapshot markers of qemu_blocks.py
PATTERN = 0xC033E6A4                    # -> the pattern in RAM, + 4 the pattern block (fx_level_cases.py)
PART_BASE, PART_STRIDE, MFX_SEND, IFX_ON, IFX_TYPE = 0x800, 0x330, 27, 32, 33
KEY_IFX_ON, KEY_MFX_SEND = 0x21, 0x1A
IPEND = 0xFFE02108
SP = 14
# The DSP program, the same bytes in Korg 2.02 and Hacktribe 2.02 (docs/hintergrund/blackfin.md).
POLL_STACKS = (0x01E01000, 0x01E02000)  # stacks of the two tasks that ask the RTOS for an event and yield in turn
RTOS = (0xFFA09400, 0xFFA0C000)         # event entries, queues, locks, task switch
AUDIO = (0xFFA00000, 0xFFA09400)        # the SPORT interrupt and the audio engine in L1
PROGRESS = 'dsp-echtzeit'


class Tape(Recorder):
    """The recorder of qemu_blocks.py without its snapshot per audio block."""

    def __init__(self, out):
        super().__init__(out, 0, 64)

    def after_advance(self, backend):
        pass

    def window(self, kind, milliseconds):
        self.out.write(HEADER.pack(0, kind, 0, milliseconds, 0, SNAPSHOT, bytes(32)))


def part_byte(dev, part, field):
    return dev.read(dev.u32(PATTERN) + 4 + PART_BASE + part * PART_STRIDE + field, 1)[0]


def key(dev, code):
    dev.m.press(code, True)
    dev.run(0.08)
    dev.m.press(code, False)
    dev.run(0.25)


def scene_full(dev):
    """IFX ON and MFX SEND on every part with the panel's own keys (a pad picks the part), then notes on all
    16 parts and PLAY (load_meter_cases.heavy)."""
    for part in range(16):
        dev.m.send([4, part, 0, 100, 1])
        dev.run(0.05)
        dev.m.send([4, part, 0, 0, 0])
        dev.run(0.15)
        for field, code in ((IFX_ON, KEY_IFX_ON), (MFX_SEND, KEY_MFX_SEND)):
            if not part_byte(dev, part, field):
                key(dev, code)
            if not part_byte(dev, part, field):
                raise BackendError(f'part {part + 1}: the key did not switch field {field}')
    heavy(dev)


def record(vsb, worker, trace, scene, seconds, boot_limit=12.0, settle=1.0):
    raw = vsb.read_bytes()
    if len(raw) != 0x200100:
        raise ValueError('expected a complete SYSTEM.VSB')
    payload = raw[0x100:]
    report = dict(scene=scene, firmware_sha256=hashlib.sha256(payload).hexdigest())
    with gzip.open(trace, 'wb', compresslevel=1) as out:
        tape = Tape(out)
        tape.install()
        try:
            # Noise on the input: the DSP takes a random value from it at its start and waits on silence
            # for ever (docs/emulator.md).
            with BlackfinPort(worker, operating=True, timeout=15, rom=SysControl(),
                              sport=dict(core_hz=CORE_HZ, input='lcg'), host_transport='fifo') as port:
                machine = Machine(payload, flash=blank_flash(), profile=identify(payload), dsp_backend=port)
                progress(PROGRESS, 0, 4)
                while not machine.booted and machine.time_ns < boot_limit * 1e9 and not machine.asserts:
                    machine.run_until(machine.time_ns / 1e9 + .05)
                if not machine.booted:
                    raise BackendError(f'no main screen after {machine.time_ns / 1e9:.1f} s, screen {machine.screen()}')
                machine.finish_boot(boot_limit)
                report.update(boot_ns=machine.time_ns)
                dev = Dev(payload, machine=machine)
                dev.run(0.5)
                progress(PROGRESS, 1, 4)
                if scene == 'full':
                    scene_full(dev)
                dev.run(settle)
                progress(PROGRESS, 2, 4)
                first = port.backend.sport_status()['tx_frames']
                begin_ns = machine.time_ns
                tape.window(WINDOW_BEGIN, round(seconds * 1000))
                dev.run(seconds)
                tape.window(WINDOW_END, 0)
                progress(PROGRESS, 3, 4)
                sport = port.backend.sport_status()
                report.update(build=machine.profile.build, window_ns=machine.time_ns - begin_ns,
                              arm_time_ns=machine.time_ns, assertions=machine.asserts,
                              seqstat=port.backend.register(47), tx_frames=sport['tx_frames'] - first,
                              tx_hash=f"{sport['tx_hash']:#010x}",
                              parts=[dict(ifx_on=part_byte(dev, part, IFX_ON), ifx_type=part_byte(dev, part, IFX_TYPE),
                                          mfx_send=part_byte(dev, part, MFX_SEND)) for part in range(16)])
                tape.inside = True
                tape.snapshot(port.backend, full=True)
                progress(PROGRESS, 4, 4)
        finally:
            tape.uninstall()
    report.update(ok=not report.get('assertions') and report.get('seqstat') == 0, trace_bytes=trace.stat().st_size)
    return report


def ask(backend, op, address, count, data, extra):
    """One recorded request; the outcome and the bytes its recorded hash was taken over."""
    try:
        return OK, BlackfinBackend._request(backend, op, address, count, data, extra)
    except _ROMCall as call:
        return ROM, (struct.pack('<I', call.steps) + struct.pack('<I', call.caller)
                     + str(sorted(call.registers.items())).encode())


class Sampler:
    """Takes PC, IPEND and SP every `cycles` DSP cycles of the window."""

    def __init__(self, cycles):
        self.cycles = self.left = cycles
        self.samples = []
        self.instructions = 0

    def advance(self, backend, cycles, ready):
        """Op 18 over `cycles` in slices that end on the sample grid; the answer of the whole advance."""
        if not cycles:
            return BlackfinBackend._request(backend, 18, 0, ready)
        executed, left = 0, cycles
        while left:
            now = min(left, self.left)
            answer = BlackfinBackend._request(backend, 18, now, ready)
            _elapsed, steps, pc, idle, host = struct.unpack('<5I', answer[:20])
            executed += steps
            left -= now
            self.left -= now
            if not self.left:
                self.left = self.cycles
                ipend = struct.unpack('<I', BlackfinBackend._request(backend, 1, IPEND, 4))[0]
                self.samples.append((pc, ipend, backend.register(SP)))
        self.instructions += executed
        return struct.pack('<5I', cycles, executed, pc, idle, host) + answer[20:]

    def request(self, backend, op, address, count, data):
        """The answer the worker gives to an advance (op 18) or a poll ahead (op 20), run in slices."""
        if op == 18:
            return self.advance(backend, address, count)
        ready, word, *steps = struct.unpack(f'<I4s{address}I', data)
        done = changed = 0
        host = count
        for cycles in steps:
            answer = self.advance(backend, cycles, ready)
            host = struct.unpack('<I', answer[16:20])[0]
            done += 1
            if host != count or ready and answer[20:] != word:
                changed = 1
                break
        return struct.pack('<3I', done, changed, host)


def advanced(op, address, data, answer):
    """The cycles an answered advance request ran."""
    if op == 18:
        return address
    steps = struct.unpack(f'<{address}I', data[8:])
    return sum(steps[:struct.unpack('<I', answer[:4])[0]])


def skipped(prefix):
    """Cycles the QEMU worker has passed over as idle rounds so far (its BLECH_HYBRID_STATS file), None for a
    worker that writes none."""
    for file in Path(prefix).parent.glob(Path(prefix).name + '.*'):
        found = re.search(r'(\d+) cycles skipped', file.read_text())
        if found:
            return int(found.group(1))
    return None


def play(worker, trace, sampler=None, statistics=None):
    """Sends the recording to `worker` and compares every answer. Returns the report with the window's cycles,
    requests and the wall time of its advance requests. `statistics` is the prefix of the worker's statistics
    file; the report then has the cycles passed over in the window."""
    backend = BlackfinBackend(worker, operating=True, timeout=15)
    inside, window_ms = False, 0
    cycles = requests = advances = 0
    wall = 0.0
    passed = [None, None]
    try:
        for index, (op, address, count, extra, data, outcome, digest) in enumerate(entries(trace)):
            if outcome == SNAPSHOT:
                if address == WINDOW_BEGIN:
                    inside, window_ms = True, extra
                elif address == WINDOW_END:
                    inside = False
                if statistics and address in (WINDOW_BEGIN, WINDOW_END):
                    # the file is written at the start of a run request: one of no cycles brings it up to date
                    BlackfinBackend._request(backend, 18, 0, 0)
                    passed[address == WINDOW_END] = skipped(statistics)
                continue
            requests += 1
            moving = inside and op in (18, 20) and outcome == OK
            started = time.perf_counter()
            if moving and sampler:
                got, answer = OK, sampler.request(backend, op, address, count, data)
            else:
                got, answer = ask(backend, op, address, count, data, extra)
            if moving:
                wall += time.perf_counter() - started
                advances += 1
                cycles += advanced(op, address, data, answer)
                if advances % 2000 == 0 and window_ms:
                    progress(PROGRESS, min(window_ms, cycles * 1000 // CORE_HZ), window_ms)
            answered = answer_digest(op, address, answer) if got == OK else hashlib.sha256(answer).digest()
            if got != outcome or answered != digest:
                return dict(ok=False, first_difference=dict(index=index, op=op, address=f'{address:#x}', count=count,
                                                            in_window=inside, outcome=dict(recorded=outcome, got=got)))
    finally:
        backend.close()
    if not cycles:
        return dict(ok=False, error='the recording has no window')
    report = dict(ok=True, requests=requests, window_cycles=cycles, window_seconds=round(cycles / CORE_HZ, 4),
                  advance_requests=advances, advance_wall_seconds=round(wall, 3))
    if statistics:
        if None in passed:
            return dict(ok=False, error='the worker wrote no idle statistics (GNU worker, or a QEMU worker without idle skip)')
        report.update(skipped_cycles=passed[1] - passed[0], skipped_percent=share(passed[1] - passed[0], cycles))
    return report


def within(pc, span):
    return span[0] <= pc < span[1]


def code(pc):
    if within(pc, RTOS):
        return 'rtos'
    if within(pc, AUDIO):
        return 'audio'
    return 'other'


def share(count, total):
    return round(100 * count / total, 2)


def summary(samples, top=12):
    """Interrupt samples by the level that runs (the lowest set bit of IPEND above the global disable bit); task
    samples by the page of their stack, each split into the RTOS core, the audio code and the rest. The two
    polling tasks (POLL_STACKS) are the upper bound of the idle share: they also run when an event is there."""
    total = len(samples)
    levels, tasks, places = collections.Counter(), collections.defaultdict(collections.Counter), collections.Counter()
    for pc, ipend, sp in samples:
        active = [level for level in range(15) if level != 4 and ipend >> level & 1]
        if active:
            context = f'ivg{active[0]}'
            levels[context] += 1
        else:
            context = f'task@{sp & ~0xFFF:#010x}'
            tasks[context][code(pc)] += 1
        places[context, pc & ~0x3F] += 1
    in_tasks = sum(sum(kinds.values()) for kinds in tasks.values())
    kinds, polling = collections.Counter(), collections.Counter()
    for name, counts in tasks.items():
        kinds.update(counts)
        if within(int(name[5:], 16), POLL_STACKS):
            polling.update(counts)
    return dict(samples=total,
                interrupt_percent=share(total - in_tasks, total),
                interrupt_levels={name: share(count, total) for name, count in levels.most_common()},
                task_percent=share(in_tasks, total),
                task_code={name: share(kinds[name], total) for name in ('rtos', 'audio', 'other')},
                polling_tasks_percent=share(sum(polling.values()), total),
                polling_tasks_code={name: share(polling[name], total) for name in ('rtos', 'audio', 'other')},
                tasks={name: dict(percent=share(sum(counts.values()), total),
                                  **{kind: share(count, total) for kind, count in counts.most_common()})
                       for name, counts in sorted(tasks.items(), key=lambda item: -sum(item[1].values()))},
                top=[dict(context=context, address=f'{address:#010x}', percent=share(count, total))
                     for (context, address), count in places.most_common(top)])


def profile(worker, trace, slice_cycles, keep=None):
    sampler = Sampler(slice_cycles)
    result = play(worker, trace, sampler)
    if result['ok']:
        result.update(slice_cycles=slice_cycles, instructions=sampler.instructions,
                      cycles_per_instruction=round(result['window_cycles'] / max(1, sampler.instructions), 3),
                      **summary(sampler.samples))
        del result['advance_wall_seconds']
        if keep:
            keep.write_text(json.dumps(sampler.samples))
    return result


def timed(worker, trace, count_skipped=False):
    if count_skipped:
        with tempfile.TemporaryDirectory() as work:
            os.environ['BLECH_HYBRID_STATS'] = prefix = str(Path(work) / 'worker')
            result = play(worker, trace, statistics=prefix)
        if result['ok']:
            del result['advance_wall_seconds']
        return result
    result = play(worker, trace)
    if result['ok']:
        result.update(slower_than_real_time=round(result['advance_wall_seconds'] / result['window_seconds'], 2),
                      cycles_per_second=round(result['window_cycles'] / result['advance_wall_seconds']))
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    modes = parser.add_subparsers(dest='mode', required=True)
    one = modes.add_parser('record', help='run a coupled scene and write its worker requests')
    one.add_argument('vsb', type=Path)
    one.add_argument('--scene', choices=('idle', 'full'), required=True)
    one.add_argument('--seconds', type=float, default=2.0, help='model time of the measured window (default 2)')
    one.add_argument('--boot-limit', type=float, default=12.0, help='model seconds the start may take (default 12)')
    two = modes.add_parser('profile', help='sample PC, IPEND and SP over the window of a recording')
    two.add_argument('--slice', type=int, default=4001, help='DSP cycles between two samples (default 4001)')
    two.add_argument('--samples', type=Path, help='also write the samples here as JSON: [pc, ipend, sp]')
    three = modes.add_parser('time', help='wall time of the window of a recording')
    three.add_argument('--skipped', action='store_true',
                       help='report the cycles passed over as idle rounds instead of the time (QEMU worker)')
    for mode in (one, two, three):
        mode.add_argument('--worker', type=Path, required=True, help='BFIN9 worker (GNU or QEMU)')
        mode.add_argument('--trace', type=Path, required=True, help='the recording')
    args = parser.parse_args()
    try:
        if args.mode == 'record':
            if not .1 <= args.seconds <= 30:
                parser.error('--seconds must be between 0.1 and 30')
            result = record(args.vsb, args.worker, args.trace, args.scene, args.seconds, args.boot_limit)
        elif args.mode == 'profile':
            if not 100 <= args.slice <= 1000000:
                parser.error('--slice must be between 100 and 1000000')
            result = profile(args.worker, args.trace, args.slice, args.samples)
        else:
            result = timed(args.worker, args.trace, args.skipped)
    except (OSError, BackendError, ValueError) as error:
        result = dict(ok=False, error=str(error))
    print(json.dumps(result, indent=2))
    return 0 if result['ok'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
