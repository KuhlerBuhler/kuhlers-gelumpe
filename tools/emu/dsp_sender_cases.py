"""Emulator cases of the dsp-sender patch (tools/patch/dsp_sender.py): ds_send makes the same host-port and ready-line
accesses as Korg's sender, in the same order.

- korg_bus_equal: Korg's sender of the original firmware and ds_send of the patched copy, each in its own bare CPU with the
  same arguments and the same answers of the status register and the ready line (some polls see "not ready"), write and
  read the same addresses with the same values in the same order and return with the same r0-r3, r12 and sp. 300 generated calls: 0 to 79
  halfwords, every DSP address and stride.
  Without sample swap in the copy the 0x80 bytes below the entry sp are equal afterwards too: callers read them as
  uninitialised locals, and some of those halfwords go to the DSP as padding.
- ticks_where_korg_ticks: with sample swap in the copy, ds_send calls native_scope_tick at the same points as Korg's
  sender with sample swap's poll hooks (run in the same copy by EXIT held at power-on, which hands over to Korg's body),
  and leaves the same 0x80 bytes below the entry sp.
- runs_while_playing: the copy starts with the DSP model, plays a pad and the pattern; every call of Korg's sender runs
  in ds_send (none hands over), and the DSP model sees no broken transfer.

    tools/emu/.venv/bin/python tools/emu/dsp_sender_cases.py --base ORIGINAL.VSB --vsb PATCHED.VSB
"""

import argparse
import json
import random
import struct
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools" / "patch"))
sys.path.insert(0, str(Path(__file__).parent))

import unicorn  # noqa: E402
from unicorn import arm_const as R  # noqa: E402

import dsp_sender as spec  # noqa: E402
import synthaddr  # noqa: E402
from machine import load_flash  # noqa: E402

IMAGE = 0xC0000000
STACK = 0xC3F00000
SOURCE = 0xC2000000
KEYS = 0xC2100000
STOP = 0xC2200000
PORT = 0x60000000
CALLS = 300
DEPTH = 0x80                                   # the words below the entry sp the sender may leave


def for_build(payload):
    spec.use_build("synth" if synthaddr.is_synth(payload) else "hacktribe")


def word(payload, addr):
    return struct.unpack_from("<I", payload, addr - IMAGE)[0]


def has_hooks(payload):
    """True when Korg's sender goes on in ds_send."""
    for_build(payload)
    w = word(payload, spec.SITE)
    return w >> 24 == 0xEA and spec.CODE_AT <= spec.branch_target(spec.SITE, w) < spec.CODE_END


def entry(name, ok, detail):
    return {"id": f"dspsender:{name}", "ok": bool(ok), "detail": str(detail)}


def scope_of(payload):
    """(words, tick) when the copy holds sample swap's poll hooks, else None."""
    sites = [word(payload, s) for s in spec.poll_sites()]
    if sites == spec.plain_words() or synthaddr.is_synth(payload):
        return None
    return spec.sample_swap_scope()


def symbols_of(payload):
    """ds_send's labels, after checking that the copy holds exactly this build of it."""
    scope = scope_of(payload)
    at, code, symbols = spec.build_code(scope)
    if payload[at - IMAGE:at - IMAGE + len(code)] != code:
        raise AssertionError(f"the code at {at:#x} is not this build of ds_send")
    return symbols, scope


def stack_diff(korg, mine):
    """The first words below the entry sp E where ds_send leaves something else than Korg's sender."""
    diff = [(DEPTH - k, struct.unpack_from("<I", korg, k)[0], struct.unpack_from("<I", mine, k)[0])
            for k in range(0, DEPTH, 4) if korg[k:k + 4] != mine[k:k + 4]]
    return "the stack differs, " + ", ".join(f"E-{at:#x} Korg {a:#x} ds_send {b:#x}" for at, a, b in diff[:4])


def stream(rng, bit, odds):
    while True:
        value = rng.getrandbits(16)
        yield (value | bit) if rng.random() < odds else (value & ~bit)


class Cpu:
    """A bare ARM with one firmware image, the host port and the GPIO block as answered by the streams."""

    def __init__(self, payload, tick=None):
        self.uc = unicorn.Uc(unicorn.UC_ARCH_ARM, unicorn.UC_MODE_ARM)
        self.uc.mem_map(IMAGE, 0x04000000)
        self.uc.mem_write(IMAGE, bytes(payload))
        self.uc.mmio_map(PORT, 0x1000, self.port_read, None, self.port_write, None)
        self.uc.mmio_map(spec.GPIO, 0x1000, self.gpio_read, None, self.gpio_write, None)
        self.ops = []
        self.native = 0
        if tick is not None:
            self.uc.hook_add(unicorn.UC_HOOK_CODE, lambda *_: self.ops.append(("tick",)), begin=tick, end=tick)

    def put(self, addr, value):
        self.uc.mem_write(addr, struct.pack("<I", value & 0xFFFFFFFF))

    def port_read(self, uc, offset, size, _d):
        value = next(self.status) if offset == 2 else 0
        self.ops.append(("r", PORT + offset, size, value))
        return value

    def port_write(self, uc, offset, size, value, _d):
        self.ops.append(("w", PORT + offset, size, value & 0xFFFF))

    def gpio_read(self, uc, offset, size, _d):
        value = next(self.gpio) if offset == spec.IN_DATA67 else 0
        self.ops.append(("r", spec.GPIO + offset, size, value))
        return value

    def gpio_write(self, uc, offset, size, value, _d):
        self.ops.append(("w", spec.GPIO + offset, size, value))

    def send(self, start, count, address, stride, words, gpio, status, pushed=False):
        """Korg's calling convention from `start`; with `pushed` the caller's push {fp, lr} is already done."""
        self.ops = []
        self.gpio, self.status = gpio, status
        self.uc.mem_write(SOURCE, b"".join(struct.pack("<H", w) for w in words) + b"\0" * 64)
        sp = STACK - 0x100
        self.put(sp, 0xFFFF0000 | stride)
        noise = random.Random(count * 7919 + address)
        self.uc.mem_write(sp - DEPTH, bytes(noise.getrandbits(8) for _ in range(DEPTH)))
        if pushed:
            sp -= 8
            self.put(sp, 0x1111)                       # fp
            self.put(sp + 4, STOP)                     # lr
        for reg, value in ((R.UC_ARM_REG_R0, PORT), (R.UC_ARM_REG_R1, address), (R.UC_ARM_REG_R2, SOURCE),
                           (R.UC_ARM_REG_R3, 0x55AA0000 | count), (R.UC_ARM_REG_SP, sp), (R.UC_ARM_REG_LR, STOP),
                           (R.UC_ARM_REG_R11, 0x1111), (R.UC_ARM_REG_R12, 0x7777)):
            self.uc.reg_write(reg, value)
        self.uc.emu_start(start, STOP, count=500000)
        if self.uc.reg_read(R.UC_ARM_REG_PC) != STOP:
            raise AssertionError(f"the sender did not return (pc {self.uc.reg_read(R.UC_ARM_REG_PC):#x})")
        # what it leaves below the entry sp: callers read it as uninitialised locals and send some of it to the DSP
        self.stack = bytes(self.uc.mem_read(STACK - 0x100 - DEPTH, DEPTH))
        # r0, sp, then r1-r3 and r12: callers' uninitialised stack slots pick those up and send them to the DSP
        return tuple(self.uc.reg_read(r) for r in (R.UC_ARM_REG_R0, R.UC_ARM_REG_SP, R.UC_ARM_REG_R1, R.UC_ARM_REG_R2,
                                                   R.UC_ARM_REG_R3, R.UC_ARM_REG_R12))


def calls(seed):
    rng = random.Random(seed)
    for i in range(CALLS):
        count = rng.choice([0, 1, 15, 16, 17, 32, 33, 64, rng.randrange(0, 80)])
        odds = rng.choice([0.5, 0.3, 0.8])
        yield (i, count, rng.getrandbits(32), rng.getrandbits(16), [rng.getrandbits(16) for _ in range(count)], odds,
               rng.getrandbits(32))


def streams(seed, odds):
    return stream(random.Random(seed), 2, odds), stream(random.Random(seed + 1), 0x81, 1 - odds / 2)


def case_korg_bus_equal(base, payload, flash):
    for_build(payload)
    try:
        symbols, scope = symbols_of(payload)
    except AssertionError as error:
        return [entry("korg_bus_equal", False, error)]
    korg, mine = Cpu(base), Cpu(payload)
    ops = 0
    for i, count, address, stride, words, odds, seed in calls(0x5EED):
        want = korg.send(spec.SENDER, count, address, stride, words, *streams(seed, odds))
        got = mine.send(spec.SITE, count, address, stride, words, *streams(seed, odds), pushed=True)
        theirs = [op for op in korg.ops]
        # with sample swap the original's stack lacks its wrappers' pushes; ticks_where_korg_ticks compares that one
        if scope is None and mine.stack != korg.stack:
            return [entry("korg_bus_equal", False, f"call {i} ({count} halfwords): {stack_diff(korg.stack, mine.stack)}")]
        if mine.ops != theirs or got != want:
            first = next((k for k, (a, b) in enumerate(zip(mine.ops, theirs)) if a != b), min(len(mine.ops), len(theirs)))
            return [entry("korg_bus_equal", False,
                          f"call {i} ({count} halfwords): access {first} differs, Korg {theirs[first:first + 3]}, "
                          f"ds_send {mine.ops[first:first + 3]}; r0, sp, r1-r3, r12 Korg {[hex(v) for v in want]}, "
                          f"ds_send {[hex(v) for v in got]}")]
        ops += len(theirs)
    return [entry("korg_bus_equal", True, f"{CALLS} calls, {ops} accesses equal in address, size, value and order, r0-r3, r12 and sp "
                                          f"equal" + ("" if scope else f", the {DEPTH:#x} bytes below the entry sp equal"))]


def case_ticks_where_korg_ticks(base, payload, flash):
    for_build(payload)
    try:
        symbols, scope = symbols_of(payload)
    except AssertionError as error:
        return [entry("ticks_where_korg_ticks", False, error)]
    if scope is None:
        return [entry("ticks_where_korg_ticks", True, "no sample swap in this copy, nothing ticks")]
    tick = scope[1]
    fast, korg = Cpu(payload, tick), Cpu(payload, tick)
    for cpu, keys in ((fast, 0), (korg, spec.KILL_SWITCH)):
        cpu.put(spec.PANEL, KEYS)
        cpu.put(KEYS + 0x18, keys)
        cpu.uc.hook_add(unicorn.UC_HOOK_CODE, lambda uc, *_a, c=cpu: setattr(c, "native", c.native + 1),
                        begin=symbols["ds_native"], end=symbols["ds_native"])
    ticks = sent = 0
    for i, count, address, stride, words, odds, seed in calls(0x71C):
        want = korg.send(spec.SITE, count, address, stride, words, *streams(seed, odds), pushed=True)
        got = fast.send(spec.SITE, count, address, stride, words, *streams(seed, odds), pushed=True)
        if fast.stack != korg.stack:
            return [entry("ticks_where_korg_ticks", False, f"call {i} ({count} halfwords): {stack_diff(korg.stack, fast.stack)}")]
        if fast.ops != korg.ops or got != want:
            first = next((k for k, (a, b) in enumerate(zip(fast.ops, korg.ops)) if a != b), min(len(fast.ops), len(korg.ops)))
            return [entry("ticks_where_korg_ticks", False,
                          f"call {i} ({count} halfwords): access {first} differs, Korg {korg.ops[first:first + 3]}, "
                          f"ds_send {fast.ops[first:first + 3]}")]
        ticks += sum(op == ("tick",) for op in korg.ops)
        sent += count > 0
    ok = fast.native == 0 and korg.native == sent and ticks > 0
    return [entry("ticks_where_korg_ticks", ok,
                  f"{CALLS} calls, {ticks} ticks at the same points, the stack below them left alike; Korg's body ran "
                  f"{korg.native} of {sent} times with EXIT held, {fast.native} times without")]


def case_runs_while_playing(base, payload, flash):
    for_build(payload)
    from dsp_model import DspModel
    from menu_cases import card_image
    from pswitch_cases import KEYS as PANEL_KEYS
    from sdcard import MemoryMedium, SDCard
    from splash_cases import Dev
    try:
        symbols, _ = symbols_of(payload)
    except AssertionError as error:
        return [entry("runs_while_playing", False, error)]
    dev = Dev(payload, flash)
    m = dev.m
    dsp = DspModel.attach(m)
    m.insert_card(SDCard(MemoryMedium(card_image())))
    seen = {"calls": 0, "fast": 0, "native": 0, "empty": 0}
    for name, at in (("calls", spec.SENDER), ("fast", symbols["ds_fast"]), ("native", symbols["ds_native"]),
                     ("empty", symbols["ds_korg"])):
        m.uc.hook_add(unicorn.UC_HOOK_CODE, lambda *_a, k=name: seen.__setitem__(k, seen[k] + 1), begin=at, end=at)
    dev.run(3.0)
    m.send([4, 0, 0, 100, 1])
    dev.run(0.1)
    m.send([4, 0, 0, 0, 0])
    dev.run(0.3)
    dev.press(PANEL_KEYS["play"], 1.5)
    dev.press(PANEL_KEYS["play"], 0.5)
    ok = seen["calls"] > 1000 and seen["fast"] + seen["empty"] == seen["calls"] and not seen["native"] and not dsp.faults and not m.asserts
    return [entry("runs_while_playing", ok,
                  f"{seen['calls']} calls of Korg's sender, {seen['fast']} in ds_send, {seen['empty']} without halfwords, "
                  f"{seen['native']} handed over; "
                  f"{dsp.messages} mailbox messages, faults {dsp.faults[:3]}, asserts {m.asserts[:2]}")]


GROUPS = (case_korg_bus_equal, case_ticks_where_korg_ticks, case_runs_while_playing)


def group_entries(base, payload, flash, i):
    return GROUPS[i](base, payload, flash)


def cases_task(i):
    """group_entries in a worker (parallel.py)."""
    import parallel
    return group_entries(parallel.shared["base"], parallel.shared["payload"], parallel.shared["flash"], i)


def cases(base, payload, flash=None):
    return [e for i in range(len(GROUPS)) for e in group_entries(base, payload, flash, i)]


def main():
    import lifetime
    lifetime.load_gate()
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--base", required=True, type=Path, help="the original the copy was made from")
    p.add_argument("--vsb", required=True, type=Path)
    p.add_argument("--flash", type=Path, nargs="+")
    p.add_argument("--group", type=int, help="run one group only (index into GROUPS)")
    a = p.parse_args()
    base = a.base.read_bytes()[0x100:]
    payload = a.vsb.read_bytes()[0x100:]
    flash = load_flash(a.flash) if a.flash else None
    result = group_entries(base, payload, flash, a.group) if a.group is not None else cases(base, payload, flash)
    print(json.dumps(result, indent=1))
    sys.exit(0 if all(e["ok"] for e in result) else 1)


if __name__ == "__main__":
    main()
