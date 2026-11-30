"""ds_send (tools/patch/dsp_sender.py) against a model of Korg's sender, without firmware bytes.

The model below is Korg's sender 0xC00146B4 as read from the code: the reads and writes of the host port and the ready
line in their order. The emulator case tools/emu/dsp_sender_cases.py runs the real one against ds_send."""
import json
import random
import struct
import unittest
from pathlib import Path

import unicorn
from unicorn import arm_const as R

import dsp_sender as p

STACK = 0xC3F00000
SOURCE = 0xC2000000
KEYS = 0xC2100000
STOP = 0xC2200000
TICK_STUB = 0xC2300000
PORT = 0x60000000
DEPTH = 0x80                                              # the words below the entry sp the sender may leave


def reference(count, address, stride, words, gpio, status, tick):
    """Korg's sender: the accesses in order and what it returns in r0. `gpio` and `status` give the values its reads see."""
    ops = []

    def poll_gpio():
        if tick:
            ops.append(("tick",))
        value = next(gpio)
        ops.append(("r", p.GPIO + p.IN_DATA67, value))
        return value

    def poll_status():
        if tick:
            ops.append(("tick",))
        value = next(status)
        ops.append(("r", PORT + 2, value))
        return value

    result, last = 0, 0
    while not poll_gpio() & 2:
        pass
    while not poll_status() & 0x80:
        pass
    for value in (0xAB, address & 0xFFFF, address >> 16, count & 0xFFFF, stride & 0xFFFF, 0, 0):
        ops.append(("w", PORT + 2, value))
    while not poll_status() & 1:
        if not poll_gpio() & 2:
            result = 1
            break
    left, at = count & 0xFFFF, 0
    while left:
        block = 16 if left >= 16 else left
        while poll_gpio() & 2:
            pass
        result, last = 1, block
        for word in words[at:at + block]:
            ops.append(("w", PORT, word))
        at += block
        left -= block
    # what the registers hold when it returns: r1 untouched, r2 the length of the last block (its header's 0 without
    # blocks), r3 the remaining count 0; callers' uninitialised stack slots pick these up and send them to the DSP
    return ops, (result, address, last, 0)


def reference_stack(before, count, address, last, tick, fp):
    """The words below the entry sp E as Korg's sender leaves them (count > 0), from `before`, the words it found
    there: its frame (fp = E - 4), then what its last W4 poll leaves below its sp E-0x30: the ready test 0xC00145F0
    (push {fp, lr}, its r0, the fp and locals of the three calls behind it) and, with sample swap, the wrapper's
    push {r0-r3, r12, lr} and native_scope_tick's push {r2, lr}. Index i is the word at E - 4 * (i + 1)."""
    words = list(before)
    e = STACK - 0x100

    def put(offset, value):
        words[offset // -4 - 1] = value & 0xFFFFFFFF

    def put_half(offset, value):                            # the word's high half: the halfword at offset + 2
        i = offset // -4 - 1
        words[i] = (words[i] & 0xFFFF) | (value & 0xFFFF) << 16

    r2 = 0 if count <= 16 else last + 16                  # Korg's r2 at the last W4: the descriptor's 0, else the
    put(-4, STOP)                                          # halfwords left before the block before
    put(-8, fp)
    put_half(-0xc, last)
    put(-0x10, last)
    put(-0x14, PORT + 2)
    put(-0x18, PORT + 2)
    put(-0x1c, PORT)
    put(-0x24, PORT)
    put(-0x28, address)
    put(-0x2c, SOURCE + 2 * count)
    put_half(-0x30, 0)
    put(-0x34, p.W4_GPIO + 4)
    put(-0x38, e - 4)
    put(-0x3c, PORT)
    put(-0x44, e - 0x34)
    put(-0x4c, p.GPIO)
    put(-0x54, 0xC031BB20)
    if tick:
        put(-0x40, r2)
        put(-0x48, PORT)
        put(-0x50, r2)
    return words


def stream(rng, bit, ready_odds):
    """Values of a register whose `bit` is set with the given odds, other bits random."""
    while True:
        value = rng.getrandbits(16)
        yield (value | bit) if rng.random() < ready_odds else (value & ~bit)


class Harness:
    def __init__(self, sites, scope=None, keys=0, panel=True):
        self.uc = unicorn.Uc(unicorn.UC_ARCH_ARM, unicorn.UC_MODE_ARM)
        self.uc.mem_map(0xC0000000, 0x04000000)
        self.ops = []
        self.uc.mmio_map(PORT, 0x1000, self.port_read, None, self.port_write, None)
        self.uc.mmio_map(p.GPIO, 0x1000, self.gpio_read, None, self.gpio_write, None)
        at, code, self.symbols = p.build_code(scope)
        self.uc.mem_write(at, code)
        # One GPIO read after the 35 instructions of Korg's ready-call chain.
        ready = p.arm.assemble("\n".join([f".org {p.READY:#x}"] + ["nop"] * 33 + [
            f"ldr r0, ={p.GPIO:#x}", f"ldr r0, [r0, #{p.IN_DATA67:#x}]",
            "tst r0, #2", "mov r0, #0", "moveq r0, #1", "bx lr", ".pool",
        ]))
        for address, data in ready.sections:
            self.uc.mem_write(address, data)
        self.put(p.SENDER, 0xE92D4800)                        # push {fp, lr}
        self.put(p.SITE, p.b_word(p.SITE, self.symbols["ds_send"]))
        self.put(p.BODY, 0xE1A00000)                          # Korg's body: the case stops there
        for site, word in zip(p.poll_sites(), sites):
            self.put(site, word)
        self.put(p.PANEL, KEYS if panel else 0)
        self.put(KEYS + 0x18, keys)
        self.tick = scope[1] if scope else None
        if self.tick is not None:
            # native_scope_tick running a transfer: push {r2, lr} and back, then it clobbers what it may (r0-r3, r12)
            stub = [0xE92D4004, 0xE8BD4004, 0xE3A00055, 0xE3A01066, 0xE3A02077, 0xE3A03088, 0xE3A0C099, 0xE12FFF1E]
            self.uc.mem_write(self.tick, b"".join(struct.pack("<I", w) for w in stub))
            self.uc.hook_add(unicorn.UC_HOOK_CODE, lambda *_: self.ops.append(("tick",)), begin=self.tick, end=self.tick)
        self.native = False
        self.uc.hook_add(unicorn.UC_HOOK_CODE, self.at_body, begin=p.BODY, end=p.BODY)

    def put(self, addr, word):
        self.uc.mem_write(addr, struct.pack("<I", word & 0xFFFFFFFF))

    def at_body(self, uc, *_):
        self.native = True
        uc.emu_stop()

    def port_read(self, uc, offset, size, _data):
        value = next(self.status) if offset == 2 else 0
        self.ops.append(("r", PORT + offset, value))
        return value

    def port_write(self, uc, offset, size, value, _data):
        self.ops.append(("w", PORT + offset, value & 0xFFFF))

    def gpio_read(self, uc, offset, size, _data):
        value = next(self.gpio) if offset == p.IN_DATA67 else 0
        self.ops.append(("r", p.GPIO + offset, value))
        return value

    def gpio_write(self, uc, offset, size, value, _data):
        self.ops.append(("w", p.GPIO + offset, value))

    def send(self, count, address, stride, words, gpio, status):
        self.ops = []
        self.native = False
        self.gpio, self.status = gpio, status
        self.uc.mem_write(SOURCE, b"".join(struct.pack("<H", w) for w in words) + b"\0" * 64)
        sp = STACK - 0x100
        self.put(sp, 0xFFFF0000 | stride)                     # [sp] stride, the high half is noise Korg ignores
        self.before = [random.Random(count * 7919 + address).getrandbits(32) for _ in range(DEPTH // 4)]
        self.uc.mem_write(sp - DEPTH, b"".join(struct.pack("<I", w) for w in reversed(self.before)))
        saved = {r: 0x1000 + i for i, r in enumerate((R.UC_ARM_REG_R4, R.UC_ARM_REG_R5, R.UC_ARM_REG_R6, R.UC_ARM_REG_R7,
                                                       R.UC_ARM_REG_R8, R.UC_ARM_REG_R9, R.UC_ARM_REG_R10, R.UC_ARM_REG_R11))}
        for reg, value in saved.items():
            self.uc.reg_write(reg, value)
        for reg, value in ((R.UC_ARM_REG_R0, PORT), (R.UC_ARM_REG_R1, address), (R.UC_ARM_REG_R2, SOURCE),
                           (R.UC_ARM_REG_R3, 0xABCD0000 | count), (R.UC_ARM_REG_SP, sp), (R.UC_ARM_REG_LR, STOP),
                           (R.UC_ARM_REG_R12, 0x7777)):
            self.uc.reg_write(reg, value)
        self.uc.emu_start(p.SENDER, STOP, count=200000)
        if self.native:
            return None
        assert self.uc.reg_read(R.UC_ARM_REG_PC) == STOP
        assert self.uc.reg_read(R.UC_ARM_REG_SP) == sp, "the stack is back where the caller left it"
        for reg, value in saved.items():
            assert self.uc.reg_read(reg) == value, f"callee-saved register {reg} changed"
        assert self.uc.reg_read(R.UC_ARM_REG_R12) == 0x7777, "r12 as the caller left it, as Korg's sender leaves it"
        assert self.uc.reg_read(R.UC_ARM_REG_LR) == p.W4_GPIO + 4, "lr as Korg's last W4 poll leaves it"
        image = self.uc.mem_read(sp - DEPTH, DEPTH)
        self.after = [struct.unpack_from("<I", image, DEPTH - 4 * (i + 1))[0] for i in range(DEPTH // 4)]
        return tuple(self.uc.reg_read(r) for r in (R.UC_ARM_REG_R0, R.UC_ARM_REG_R1, R.UC_ARM_REG_R2, R.UC_ARM_REG_R3))


def calls(seed, n=200):
    rng = random.Random(seed)
    for i in range(n):
        count = rng.choice([0, 1, 2, 15, 16, 17, 31, 32, 33, 48, 64, rng.randrange(0, 80)])
        address = rng.getrandbits(32)
        stride = rng.getrandbits(16)
        words = [rng.getrandbits(16) for _ in range(count)]
        odds = rng.choice([0.5, 0.3, 0.8])
        yield i, count, address, stride, words, odds, rng.getrandbits(32)


class DspSenderTest(unittest.TestCase):
    def setUp(self):
        p.use_build("hacktribe")

    def tearDown(self):
        p.use_build("hacktribe")

    def compare(self, harness, tick, seed):
        for i, count, address, stride, words, odds, s in calls(seed):
            mine = (stream(random.Random(s), 2, odds), stream(random.Random(s + 1), 0x81, 1 - odds / 2))
            theirs = (stream(random.Random(s), 2, odds), stream(random.Random(s + 1), 0x81, 1 - odds / 2))
            result = harness.send(count, address, stride, words, *mine)
            if count == 0:
                self.assertIsNone(result, "no halfwords: Korg's sender as it is")
                self.assertEqual(harness.ops, [])
                continue
            expected, want = reference(count, address, stride, words, *theirs, tick)
            self.assertEqual(harness.ops, expected, f"call {i}: count {count}")
            self.assertEqual(result, want, f"call {i}: r0 to r3")
            stack = reference_stack(harness.before, count, address, want[2], tick, 0x1007)  # the caller's fp, r11 as send sets it
            for k, (got, wanted) in enumerate(zip(harness.after, stack)):
                self.assertEqual(got, wanted, f"call {i}: count {count}, the word at E-{4 * (k + 1):#x}")

    def test_same_accesses_as_korg_with_korgs_polls(self):
        self.compare(Harness(p.plain_words()), False, 1)

    def test_same_accesses_and_ticks_with_sample_swaps_polls(self):
        scope = p.sample_swap_scope()
        self.compare(Harness(scope[0], scope), True, 2)

    def test_exit_at_power_on_runs_korgs_sender(self):
        h = Harness(p.plain_words(), keys=p.KILL_SWITCH)
        self.assertIsNone(h.send(16, 0x1234, 2, list(range(16)), stream(random.Random(1), 2, 0.5), stream(random.Random(2), 0x81, 1)))
        self.assertEqual(h.ops, [])
        sp = h.uc.reg_read(R.UC_ARM_REG_SP)
        self.assertEqual(sp, STACK - 0x100 - 8, "Korg's push {fp, lr} only")
        self.assertEqual(h.uc.reg_read(R.UC_ARM_REG_R11), sp + 4, "fp as Korg's add fp, sp, #4 sets it")
        self.assertEqual([h.uc.reg_read(r) for r in (R.UC_ARM_REG_R0, R.UC_ARM_REG_R1, R.UC_ARM_REG_R2, R.UC_ARM_REG_R3)],
                         [PORT, 0x1234, SOURCE, 0xABCD0010])
        self.assertEqual(h.uc.reg_read(R.UC_ARM_REG_R4), 0x1000, "r4-r10 restored")

    def test_a_panel_not_yet_there_does_not_stop_it(self):
        h = Harness(p.plain_words(), panel=False)
        self.assertIsNotNone(h.send(1, 0, 2, [7], stream(random.Random(1), 2, 0.5), stream(random.Random(2), 0x81, 1)))

    def test_other_words_at_a_poll_site_run_korgs_sender(self):
        for i in range(len(p.poll_sites())):
            sites = p.plain_words()
            sites[i] ^= 4
            h = Harness(sites)
            self.assertIsNone(h.send(16, 0, 2, [0] * 16, stream(random.Random(1), 2, 0.5), stream(random.Random(2), 0x81, 1)), i)
            self.assertEqual(h.ops, [])

    def test_sample_swaps_polls_need_the_scoped_build(self):
        scope = p.sample_swap_scope()
        h = Harness(scope[0])
        self.assertIsNone(h.send(16, 0, 2, [0] * 16, stream(random.Random(1), 2, 0.5), stream(random.Random(2), 0x81, 1)))

    def test_the_blue_build(self):
        p.use_build("synth")
        self.assertNotEqual(p.SITE, 0xC00146B8)
        self.compare(Harness(p.plain_words()), False, 3)

    def test_sample_swap_scope_is_the_wrappers_tick(self):
        words, tick = p.sample_swap_scope()
        self.assertEqual(len(words), 5)
        self.assertTrue(all(w >> 24 == 0xEB for w in words))
        self.assertGreater(tick, 0xC0100000)

    def test_the_patch_files_are_what_the_builder_makes(self):
        """The red file carries sample swap's poll words; when sample-swap.json changes, ds_send would quietly hand every
        call back to Korg's body, so the file has to be built again."""
        root = Path(__file__).resolve().parents[2]
        for build, name, scope in (("hacktribe", "dsp-sender.json", p.sample_swap_scope), ("synth", "dsp-sender-synth.json", lambda: None)):
            p.use_build(build)
            at, code, symbols = p.build_code(scope())
            changes = json.loads((root / "data/patches" / name).read_text())["changes"]
            self.assertEqual(changes[0]["bytes"], code.hex(), name)
            self.assertEqual(changes[1]["bytes"], struct.pack("<I", p.b_word(p.SITE, symbols["ds_send"])).hex(), name)

    def test_halfword_encodings(self):
        self.assertEqual(p.ldrh(3, 3), "    .word 0xe1d330b0")
        self.assertEqual(p.strh(2, 3), "    .word 0xe1c320b0")
        self.assertEqual(p.ldrh(0, 7, 2, post=True), "    .word 0xe0d700b2")
        self.assertEqual(p.ldrh(0, 13, 36), "    .word 0xe1dd02b4")


class PostedBus(Harness):
    """The host port with posted writes: a data write reaches the DSP's 16-halfword FIFO `cost` instructions after the
    one before it while the CPU goes on, and only a write buffer drain waits for them. The ready line (bit 1 high = not
    ready) can lag a full FIFO by `ready_lag` instructions; the DSP empties it DRAIN instructions later. A write
    into a full FIFO is lost. Korg's sender polls about 240 instructions after a block's first write (16 halfwords at
    12 instructions, then the ready test's three calls), so it tolerates a write latency up to that."""
    DRAIN = 30

    def __init__(self, sites, cost, ready_lag=0):
        super().__init__(sites)
        self.cost = cost
        self.ready_lag = ready_lag
        self.uc.hook_add(unicorn.UC_HOOK_CODE, self.step)

    def step(self, uc, address, size, _data):
        self.now += 1
        if struct.unpack("<I", uc.mem_read(address, 4))[0] == p.DRAIN_WRITE_BUFFER:
            self.now = max([self.now] + self.posted)
        self.settle()

    def settle(self):
        while self.posted and self.posted[0] <= self.now:
            at = self.posted.pop(0)
            if self.fifo == 16:
                self.lost += 1
            else:
                self.fifo += 1
                if self.fifo == 16:
                    self.empty_at = at + self.DRAIN
                    self.busy_at = at + self.ready_lag
        if self.empty_at is not None and self.empty_at <= self.now:
            self.fifo, self.empty_at = 0, None

    def port_write(self, uc, offset, size, value, _data):
        if offset == 0:
            self.posted.append(max([self.now] + self.posted) + self.cost)
        super().port_write(uc, offset, size, value, _data)

    def gpio_read(self, uc, offset, size, _data):
        self.settle()
        descriptor = sum(1 for op in self.ops if op[0] == "w" and op[1] == PORT + 2) >= 7
        busy = self.fifo and (not self.ready_lag or self.now >= self.busy_at)
        self.gpio = iter([0 if descriptor and not busy else 2])
        return super().gpio_read(uc, offset, size, _data)

    def run(self, count):
        self.now, self.posted, self.fifo, self.empty_at, self.lost = 0, [], 0, None, 0
        self.busy_at = float("inf")
        self.send(count, 0x1234, 2, list(range(count)), None, iter(lambda: 0x81, None))
        self.now += 1000
        self.settle()
        return self.lost


class PostedWritesTest(unittest.TestCase):
    def setUp(self):
        p.use_build("hacktribe")

    def test_no_block_goes_into_a_full_fifo(self):
        """The next block's ready poll must not see the line as the previous block's writes found it."""
        for cost in (10, 40, 100, 200):
            for count in (17, 32, 64):
                self.assertEqual(PostedBus(p.plain_words(), cost).run(count), 0, f"{count} halfwords, writes {cost} apart")

    def test_ready_line_can_lag_behind_the_drained_writes(self):
        for build in ("hacktribe", "synth"):
            p.use_build(build)
            for lag in (10, 20, 29):
                for count in (17, 32, 64):
                    with self.subTest(build=build, lag=lag, count=count):
                        self.assertEqual(PostedBus(p.plain_words(), 10, ready_lag=lag).run(count), 0)


if __name__ == "__main__":
    unittest.main()
