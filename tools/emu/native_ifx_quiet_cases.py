"""Native IFX signal, reset and budget checks of the complete patched DSP program."""
import hashlib
import json
import os
from pathlib import Path
import struct
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'dsp'))
import ifx_quiet_qemu as probe
import blackfin_worker
from blackfin_backend import BackendError, BlackfinPort
from blackfin_rom import SysControl
from firmware import identify
from ifx_quiet_cases import has_hooks
from machine import Machine, blank_flash, hardware_flash
import parallel
from tools.patch import ifx_quiet_dsp, script_hooks

ROOT = Path(getattr(sys, '_MEIPASS', '') or Path(__file__).resolve().parents[2])
MODES = ('start', 'on', 'off', 'ramp', 'cold', 'reset', 'budget', 'beat')


def has_native_ifx_quiet(payload):
    return has_hooks(payload) and (blackfin_worker.find() is not None or os.environ.get('GELUMPE_DSP_REQUIRED') == '1')


def reference_program(original, patched, patch):
    """Keep the other selected DSP patches while undoing this patch's guarded changes."""
    reference = bytearray(patched)
    for change in patch['changes']:
        at, data = change['file'], bytes.fromhex(change['bytes'])
        if hashlib.sha256(original[at:at + len(data)]).hexdigest() != change['expect']:
            raise ValueError(f'IFX patch expects another original at {at:#x}')
        if patched[at:at + len(data)] != data:
            raise ValueError(f'incomplete IFX patch at {at:#x}')
        reference[at:at + len(data)] = original[at:at + len(data)]
    return bytes(reference)


def start(payload, flash, worker, seconds=4):
    """The ARM runtime and the QEMU DSP start together: the runtime uploads its code over the firmware's host port
    (which drops writes below 16 halfwords), reads it back and arms the DSP."""
    build = identify(payload).build
    if flash is None:
        flash = hardware_flash('blue') if build == 'synth' else blank_flash()
    own = ifx_quiet_dsp.payload(build)
    runtime = script_hooks.ifx_quiet_actions(build)['IFX_QUIET']
    with BlackfinPort(worker, operating=True, timeout=30, rom=SysControl(), sport=dict(core_hz=516096000, input='lcg'),
                      host_transport='fifo') as port:
        m = Machine(payload, flash=flash, dsp_backend=port)
        while m.time_ns < seconds * 1e9 and not m.asserts and m.powered:
            m.run_until(min(seconds, m.time_ns / 1e9 + .005))
        dsp = port.backend
        # IFX ON off on a sounding part: the audio loop marks its field dirty, the DSP's own main loop has to clear it.
        at = probe.TARGETS['blue' if build == 'synth' else 'red']['part']
        dsp.write(at, struct.pack('<I', 1))
        dsp.write(at + 4 * probe.IFX_ON, bytes(8))
        end = m.time_ns / 1e9 + 1
        while m.time_ns < end * 1e9 and not m.asserts and m.powered:
            m.run_until(min(end, m.time_ns / 1e9 + .005))
        dirty, off = struct.unpack('<II', dsp.read(ifx_quiet_dsp.STATE + 0x18, 8))
        row = dict(dirty=dirty, off=off,
                   booted=m.booted, assertions=m.asserts,
                   ready=struct.unpack('<I', bytes(m.uc.mem_read(runtime, 4)))[0],
                   armed=struct.unpack('<H', dsp.read(ifx_quiet_dsp.STATE + 0x30, 2))[0],
                   entries=dsp.read(ifx_quiet_dsp.STATE, 8) == own[:8],
                   code=dsp.read(ifx_quiet_dsp.CODE, len(own)) == own)
    row['ok'] = bool(row['booted'] and not row['assertions'] and row['ready'] == 1 and row['armed'] == 1
                     and row['entries'] and row['code'] and row['off'] & 1 and not row['dirty'])
    return row


def cases_task(index):
    mode = MODES[index]
    worker = blackfin_worker.find()
    if worker is None:
        return [dict(id=f'ifx-native:{mode}', ok=False, detail='a Blackfin worker is required')]
    payload = parallel.shared['payload']
    build = identify(payload).build
    name = 'ifx-quiet-synth.json' if build == 'synth' else 'ifx-quiet.json'
    patch = json.loads((ROOT / 'data/patches' / name).read_text())
    try:
        reference = reference_program(bytes(0x100) + parallel.shared['base'], bytes(0x100) + payload, patch)
        if mode == 'start':
            report = start(payload, parallel.shared['flash'], worker)
        elif mode == 'reset':
            report = probe.reset(reference, patch, build, worker)
        elif mode == 'budget':
            report = dict(units=[probe.budget(reference, patch, build, worker, unit) for unit in probe.BUDGET_UNITS])
        elif mode == 'beat':
            report = probe.beat(reference, patch, build, worker)
        else:
            # The silence monitor costs every enabled part; the IFX off savings are measured without it.
            report = probe.compare(reference, patch, build, worker, monitor_mask=0 if mode == 'off' else 0xFFFF, mode=mode)
        rows = report.get('units', [report])
        return [dict(id=f"ifx-native:{mode}:{row.get('unit', 'all')}", ok=bool(row['ok']),
                     detail=json.dumps(row, sort_keys=True)) for row in rows]
    except (BackendError, ValueError, KeyError) as error:
        return [dict(id=f'ifx-native:{mode}', ok=False, detail=str(error))]
