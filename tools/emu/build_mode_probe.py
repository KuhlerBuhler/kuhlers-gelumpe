# SPDX-License-Identifier: GPL-2.0-only
"""Measurements behind Build Mode's design (docs/hintergrund/build-mode.md), one per name.

    tools/emu/.venv/bin/python tools/emu/build_mode_probe.py <name> --patched NEW.VSB
"""

import argparse
import array
import contextlib
import json
import math
import os
import struct
import sys
import tempfile
import threading
import time
from pathlib import Path

import blackfin_swap_cases
import blackfin_worker
import build_mode_rig as rig
import node_json
from blackfin_backend import BlackfinPort
from blackfin_rom import SysControl
from tools.patch import script_hooks

c = rig.c


def node_requests():
    """Every answer this module asks Node for (node_json.py); tools/emu/node_results.py collects them."""
    return node_json.compiled({}, probed=True)


def runtime_symbols(payload):
    include = node_requests()["include"]
    return script_hooks.build(include, build=c.firmware.identify(bytes(payload)).build).symbols


def booted(payload, **kw):
    return rig.Box(payload, None, {500: ("first", 2001), 501: ("second", 4001)}, [500], **kw)


def probe_start(payload):
    """The start without Korg's sampling window: transport states, the window at the end and what EXIT leaves."""
    box = booted(payload)
    cursor = box.u32(c.CURSOR)
    out = dict(before=dict(tword=box.tword(), window=box.window(), running=box.running(), cursor=cursor))
    started = box.start_take()
    out["started"] = dict(result=started, tword=box.tword(), window=box.window(),
                          limit=[box.m.dsp_mem.get(rig.DSP_LIMIT), box.m.dsp_mem.get(rig.DSP_LIMIT + 2)])
    box.run(0.3)
    out["recording"] = dict(tword=box.tword(), window=box.window(), running=box.running())
    pcm = rig.tone(1500)
    box.feed_take(pcm, cursor)
    box.dev.call(rig.STOP_TAKE, box.transport_at)
    out["stopped"] = dict(tword=box.tword(), window=box.window(), cursor=box.u32(c.CURSOR) - cursor)
    box.run(0.5)
    out["later"] = dict(tword=box.tword(), window=box.window(), running=box.running(), text=box.text())
    for n in range(3):
        box.tap("exit", 0.5)
        out[f"exit{n + 1}"] = dict(tword=box.tword(), window=box.window(), running=box.running(),
                                   cursor=box.u32(c.CURSOR) - cursor, screen=box.m.screen())
    out["asserts"] = list(map(str, box.m.asserts))
    return out


def probe_slots(payload):
    """Export and read a take, throw it away, write it to a slot no file knows, set its points and delete it."""
    box = booted(payload, record_dsp=True)
    cursor, uc, lease = box.u32(c.CURSOR), box.m.uc, rig.LEASE
    pcm = rig.tone(6001)
    take, extent = box.fake_take(pcm)
    out = dict(take=take, extent_ok=extent == (cursor, len(pcm)))
    box.until(box.window, 1.0)
    status, start, size = box.export(take, lease)
    out["export"] = dict(status=status, start_ok=start == cursor, size=size, expected=len(pcm))
    descriptor = bytes(uc.mem_read(lease, 0x4A0))
    out["descriptor"] = dict(head=descriptor[:64].hex())
    out["read"] = dict(status=box.read_dsp(lease + 0x4A0, start, size),
                       equal=bytes(uc.mem_read(lease + 0x4A0, size)) == pcm)
    out["save_marks"] = bytes(uc.mem_read(c.spec.NO_SAVE, 128)).hex().count("1")
    box.tap("exit", 0.5)
    out["dropped"] = dict(resident=box.resident(take), cursor_back=box.u32(c.CURSOR) == cursor,
                          tword=box.tword(), player=box.running(), window=box.window())
    slot = 700
    for bad in (True, False):
        patched = bytearray(descriptor)
        patched[0:2] = slot.to_bytes(2, "little")
        patched[20:22] = uc.mem_read(c.NAMES + slot * 32 + 30, 2)      # the slot's own import number, which RESERVE copies back
        uc.mem_write(c.spec.NO_SAVE + slot // 8, bytes([uc.mem_read(c.spec.NO_SAVE + slot // 8, 1)[0] | 1 << slot % 8]))
        box.put_entry(slot, lease, pcm, patched, bad)
        generation = box.state("GEN")
        answer = box.install(slot)
        done = box.until(lambda: box.state("J_STATE") == 0, 3.0)
        row = dict(answer=answer, done=done, resident=box.resident(slot), mode=box.state("MODE"),
                   generation=box.state("GEN") - generation, cursor=box.u32(c.CURSOR) - cursor)
        if row["resident"]:
            row["pcm_equal"] = box.dsp_bytes(*box.extent(slot))[:len(pcm)] == pcm
            row["extent"] = box.extent(slot)[1]
            row["name"] = bytes(uc.mem_read(c.NAMES + slot * 32 + 12, 16)).decode("latin-1")
            row["overlap_free"] = box.no_overlap()[0]
        out["bad_sum" if bad else "installed"] = row
    out["points"] = dict(before=box.points(slot))
    for name, at, delta in (("start", 0xC004E63C, 100), ("loop", 0xC004E7E8, 300), ("end", 0xC004E710, 5000), ("start_again", 0xC004E63C, 50)):
        out["points"][name] = dict(result=box.dev.call(at, slot, delta), row=box.points(slot))
    out["deleted"] = dict(answer=box.delete_row(slot), resident=box.resident(slot), cursor=box.u32(c.CURSOR) - cursor,
                          marked=bool(uc.mem_read(c.spec.NO_SAVE + slot // 8, 1)[0] >> slot % 8 & 1))
    out["asserts"] = list(map(str, box.m.asserts))
    return out


def probe_pattern(payload):
    """Put the live pattern away, load Korg's empty one with four bars, and bring the first back."""
    box = booted(payload)
    uc, live = box.m.uc, box.u32(c.PATPTR) + 4
    block = lambda: bytes(uc.mem_read(live, 0x4000))
    push_values = runtime_symbols(payload)["sc_push_values"]
    differ = lambda a, b: [hex(i) for i in range(0x4000) if a[i] != b[i]][:24]

    def load(data):
        uc.mem_write(live, data)
        box.dev.call(0xC004AB84, live - 4, live, 1)
        for part in range(16):
            box.dev.call(0xC0099FFC, box.dev.call(0xC009AF20, part))
            box.dev.call(push_values, part)
        box.run(0.3)

    before = block()
    empty = bytearray(uc.mem_read(0xC00CFF58, 0x4000))
    out = dict(template=dict(head=bytes(empty[:16]).hex(), length=empty[37], beat=empty[38], tempo=int.from_bytes(empty[34:36], "little"),
                             part1_sample=int.from_bytes(empty[0x808:0x80A], "little"), mute=empty[0x801]))
    load(bytes(empty))
    out["empty_loaded_differs"] = differ(block(), empty)
    out["length_setter"] = box.dev.call(0xC004A560, live - 4, 3, 1)
    box.run(0.2)
    out["length"] = block()[37]
    out["title"] = box.text()[:9]
    load(before)
    out["back_differs"] = differ(block(), before)
    out["parts"] = [box.u16(box.dev.call(0xC009AF20, p) + 0x34) for p in range(3)]
    out["asserts"] = list(map(str, box.m.asserts))
    return out


def take_shape(pcm):
    """What a mono take holds: length, peak, first and last frame that is not silent."""
    values = struct.unpack(f"<{len(pcm) // 2}h", pcm[:len(pcm) // 2 * 2])
    loud = [i for i, v in enumerate(values) if abs(v) > 8]
    return dict(frames=len(values), peak=max(map(abs, values), default=0), first=loud[0] if loud else None, last=loud[-1] if loud else None)


def correlation(a, b):
    n = min(len(a), len(b))
    a, b = a[:n], b[:n]
    norm = math.sqrt(sum(x * x for x in a) * sum(y * y for y in b))
    return sum(x * y for x, y in zip(a, b)) / norm if norm else 0.0


def show_boot(box):
    """Prints the model time while the machine starts: with the executed DSP that takes minutes."""
    def watch():
        while box.m.screen() != 1:
            print(f"boot {box.now():.2f} s, screen {box.m.screen()}", file=sys.stderr, flush=True)
            time.sleep(20)
    threading.Thread(target=watch, daemon=True).start()


@contextlib.contextmanager
def executed_dsp():
    """(port, file its output goes to) of a worker that runs the DSP's program."""
    with tempfile.TemporaryDirectory() as work:
        capture = Path(work) / "tx.raw"
        os.environ["BLECH_SPORT_TX_CAPTURE"] = str(capture)
        # the firmware does not finish its start on an input of zeros; one 24-bit step up and down is silence in 16 bits
        quiet = Path(work) / "rx.raw"
        quiet.write_bytes(array.array("i", [0x100] * 4 + [-0x100] * 4).tobytes())
        os.environ["BLECH_SPORT_RX_SOURCE"] = str(quiet)
        with BlackfinPort(blackfin_worker.find(), operating=True, timeout=60, rom=SysControl(),
                          sport=dict(core_hz=blackfin_swap_cases.CORE_HZ, input="file"), host_transport="fifo") as port:
            yield port, capture


def executed_box(payload, port, cap=None):
    return rig.Box(payload, blackfin_swap_cases.blank_flash(), {500: ("first", 12000), 501: ("second", 4001)}, [500] + [0] * 15,
                   cap=cap, before_boot=show_boot, dsp_backend=port, boot_limit_s=60)


def probe_resample_bf(payload):
    """Korg's resampling in the executed DSP: the end word, the click, the offset of step 1 and a take of fixed length."""
    out = {}
    with executed_dsp() as (port, capture):
        word = lambda at: int.from_bytes(dsp.read(at, 4), "little")
        regs = lambda: {hex(at): hex(word(at)) for at in (0xFF9031F8, 0xFF9031FC, 0xFF903200, 0xFF903204, 0xFF903208, *range(0xFF90320C, 0xFF903228, 4))}
        box = executed_box(payload, port, blackfin_swap_cases.CAP)
        dsp = port.backend     # there once the firmware has sent the DSP its program
        uc, live = box.m.uc, box.u32(c.PATPTR) + 4
        top = word(rig.DSP_LIMIT)
        out["booted"] = dict(seconds=box.now(), regs=regs())
        show = lambda: print(json.dumps(out, default=str), flush=True)
        show()

        def steps(on):
            for part in range(16):
                for step in range(64):
                    uc.mem_write(live + 0x830 + 0x330 * part + 12 * step, b"\0")
            if on:
                uc.mem_write(live + 0x830, bytes([1, 96, 96, 0, 0x3D]))
            box.dev.call(0xC004AB84, live - 4, live, 1)
            box.run(0.1)

        def write_end(end):
            box.dev.call(0xC00141F8, rig.DSP_LIMIT, 0xC1008000, 16, 2)
            uc.mem_write(0xC1008000, struct.pack("<I", end))
            box.dev.call(0xC0014284, rig.DSP_LIMIT, 0xC1008000, 16)

        def take(name, seconds, metronome, on, limit=None, before=False):
            box.dev.call(0xC00471B0, box.u32(0xC0691324), metronome, 1)
            steps(on)
            start = box.u32(c.CURSOR)

            def set_end():
                write_end(start + limit)
            if limit and before:
                set_end()
            tx = dsp.sport_status()["tx_frames"]
            started = box.start_take(variant=1)
            if limit and not before:
                set_end()
            row = dict(started=started, after_start=regs(), step=box.u32(0xC06904B0))
            box.run(seconds)
            row.update(running=regs(), tword=box.tword(), step_later=box.u32(0xC06904B0))
            tx_end = dsp.sport_status()["tx_frames"]
            box.dev.call(rig.STOP_TAKE, box.transport_at)
            row["stopped"] = dict(regs=regs(), tword=box.tword(), bytes=box.u32(c.CURSOR) - start)
            box.until(box.window, 1.0)
            pcm = dsp.read(start, min(box.u32(c.CURSOR) - start, 400000) & ~3)
            row["take"] = take_shape(pcm)
            with open(capture, "rb") as file:
                words = os.path.getsize(capture) // max(dsp.sport_status()["tx_frames"], 1) // 4
                file.seek(tx * words * 4)
                heard = array.array("i", file.read((tx_end - tx) * words * 4))
            if TAKES:
                (TAKES / f"{name}.take").write_bytes(pcm)
                (TAKES / f"{name}.out").write_bytes(heard.tobytes())
                row["output_words"] = words
            row["output_peak"] = max((abs(v) for v in heard), default=0) / 2 ** 31
            if on:
                first = row["take"]["first"] or 0
                values = struct.unpack(f"<{len(pcm) // 2}h", pcm)
                source = struct.unpack("<12000h", c.wav_pcm(500, 12000))
                row["source_first"] = take_shape(c.wav_pcm(500, 12000))["first"]
                row["match"] = max(((round(abs(correlation(values[first + lag:first + lag + 6000], source[:6000])), 4), lag)
                                    for lag in range(-min(first, 40), 41)), default=None)
            box.tap("exit", 0.5)
            row["dropped"] = dict(tword=box.tword(), cursor_back=box.u32(c.CURSOR) == start, window=box.window())
            out[name] = row
            show()

        take("sample", 0.6, 0, True)
        take("silent_pattern", 0.6, 0, False)
        take("click_on_silent_pattern", 0.6, 4, False)
        for value in (1, 2, 3):
            take(f"rec{value - 1}_on_silent_pattern", 0.6, value, False)
            take(f"rec{value - 1}_sample", 0.6, value, True)
        take("limit_before_start", 0.4, 0, True, limit=19200, before=True)
        write_end(top)
        out["end_put_back"] = regs()
        take("after_it", 0.4, 0, True)
        out["asserts"] = list(map(str, box.m.asserts))
    return out


def probe_layers_bf(payload):
    """Build Mode in the executed DSP: step 1 records a sample, step 2 records nothing but the result of step 1."""
    out = {}
    with executed_dsp() as (port, _):
        box = executed_box(payload, port)
        uc, live = box.m.uc, box.u32(c.PATPTR) + 4
        out["entered"] = box.enter()
        uc.mem_write(live + 0x808, struct.pack("<H", 500))
        uc.mem_write(live + 0x830, bytes([1, 96, 96, 1, 0x3D]))
        box.dev.call(0xC004AB84, live - 4, live, 1)
        out["loaded"] = box.until(lambda: box.resident(500), 10.0)
        results = []
        for step in (1, 2):
            box.tap("write", 0.0)
            row = dict(records=box.recording(), idle=box.idle(), prompt=box.word("PROMPT"), note=box.word("NOTE"))
            pcm = box.result(step)
            out[f"step_{step}"] = row
            if pcm is None:
                break
            row.update(take_shape(pcm), step_data=bytes(uc.mem_read(live + 0x830, 8)).hex())
            results.append(struct.unpack(f"<{len(pcm) // 2}h", pcm))
            if TAKES:
                (TAKES / f"layer{step}.take").write_bytes(pcm)
            print(json.dumps(out, default=str), flush=True)
            if step == 1:
                box.tap("write", 0.0)
                out["continued"] = box.idle()
        if len(results) == 2:
            first, second = results
            out["match"] = max((round(abs(correlation(second[200 + lag:12200 + lag], first[200:12200])), 4), lag) for lag in range(-150, 151, 1))
        out["asserts"] = list(map(str, box.m.asserts))
    return out


TAKES = None
PROBES = {name[6:]: f for name, f in list(globals().items()) if name.startswith("probe_")}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("name", choices=sorted(PROBES))
    parser.add_argument("--patched", required=True, type=Path)
    parser.add_argument("--takes", type=Path, help="folder for the PCM of each take and of the output beside it")
    args = parser.parse_args()
    global TAKES
    TAKES = args.takes
    print(json.dumps(PROBES[args.name](args.patched.read_bytes()[c.HEADER:]), indent=1, ensure_ascii=False, default=str))


if __name__ == "__main__":
    main()
