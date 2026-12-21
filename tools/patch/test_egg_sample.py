"""Tests for the egg sample (egg_sample.py): the ADPCM coder against itself and the WAV, the pieces against the free runs, and
with Unicorn installed the ARM decoder against the Python reference decoder, bit for bit, in both builds' layouts.
"""

import struct
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

import egg_sample  # noqa: E402
from tools.patch import script_hooks  # noqa: E402

try:
    import unicorn
    from unicorn import arm_const
except ImportError:
    unicorn = None


def frozen_free_runs():
    """data/patch-ram.mjs FREE_RUNS and STOCK_FREE_RUNS, read from the file."""
    text = (egg_sample.ROOT / "data" / "patch-ram.mjs").read_text()
    import re
    return [(int(a, 16), int(b, 16)) for a, b in re.findall(r"start:\s*(0x[0-9A-Fa-f]+),\s*end:\s*(0x[0-9A-Fa-f]+)", text)]


class Coder(unittest.TestCase):
    def test_wav_is_one_second_mono_at_32k(self):
        samples = egg_sample.read_wav()
        self.assertEqual(len(samples), 32000)

    def test_blob_is_half_a_byte_a_sample(self):
        self.assertEqual(len(egg_sample.encode(egg_sample.read_wav())), 16000)

    def test_decoder_follows_encoder(self):
        samples = egg_sample.read_wav()
        decoded = egg_sample.decode(egg_sample.encode(samples), len(samples))
        self.assertEqual(len(decoded), len(samples))
        err = max(abs(a - b) for a, b in zip(samples, decoded))
        self.assertLess(err, 12000, "ADPCM follows the signal")
        mean = sum(abs(a - b) for a, b in zip(samples, decoded)) / len(samples)
        self.assertLess(mean, 400)

    def test_clamps_at_both_ends(self):
        loud = [32767] * 200 + [-32768] * 200
        decoded = egg_sample.decode(egg_sample.encode(loud), len(loud))
        self.assertEqual(max(decoded), 32767)
        self.assertEqual(min(decoded), -32768)

    def test_template_fields(self):
        t = egg_sample.record_template()
        self.assertEqual(len(t), 80)
        self.assertEqual(struct.unpack_from("<H", t, 0)[0], 499)
        self.assertEqual(t[2:7], b"BLECH")
        self.assertEqual(struct.unpack_from("<I", t, 60)[0], 64000)
        self.assertEqual(struct.unpack_from("<I", t, 72)[0], 32000)
        self.assertEqual(struct.unpack_from("<H", t, 78)[0], 499)


class Placement(unittest.TestCase):
    def test_pieces_cover_the_blob_inside_free_runs(self):
        blob = egg_sample.encode(egg_sample.read_wav())
        free = frozen_free_runs()
        for build in ("hacktribe", "stock"):
            code, symbols, pieces = egg_sample.place(blob, build, 32000)
            self.assertEqual(b"".join(d for _, d in pieces), blob, build)
            spans = [(egg_sample.EGG_CODE, egg_sample.EGG_CODE + len(code))] + [(a, a + len(d)) for a, d in pieces]
            for lo, hi in spans:
                self.assertTrue(any(a <= lo and hi <= b for a, b in free), f"{build} {lo:#x}..{hi:#x} in no free run")
                self.assertFalse(lo < egg_sample.LANG[1] and egg_sample.LANG[0] < hi, f"{build} {lo:#x} in lang-de")
            spans.sort()
            for (a, b), (c, d) in zip(spans, spans[1:]):
                self.assertLessEqual(b, c, f"{build} pieces overlap")
            table = symbols["egg_table"] - egg_sample.EGG_CODE
            count = struct.unpack_from("<I", code, table + 12)[0]
            self.assertEqual(count, len(pieces))
            for i, (addr, data) in enumerate(pieces):
                self.assertEqual(struct.unpack_from("<II", code, table + 16 + 8 * i), (addr, len(data)))

    def test_entry_words(self):
        code, symbols, _ = egg_sample.place(egg_sample.encode(egg_sample.read_wav()), "hacktribe", 32000)
        self.assertEqual(struct.unpack_from("<I", code, 4)[0], egg_sample.EGG_MAGIC)
        for i, name in ((0, "egg_load"), (2, "egg_decode"), (3, "egg_voice")):
            word = struct.unpack_from("<I", code, 4 * i)[0]
            self.assertEqual(word >> 24, 0xEA)
            off = word & 0xFFFFFF
            off = off - (1 << 24) if off & 0x800000 else off
            self.assertEqual(egg_sample.EGG_CODE + 4 * i + 8 + 4 * off, symbols[name], name)


@unittest.skipIf(unicorn is None, "unicorn missing")
class ArmDecoder(unittest.TestCase):
    def run_decoder(self, build, samples, blob):
        code, symbols, pieces = egg_sample.place(blob, build, len(samples))
        mu = unicorn.Uc(unicorn.UC_ARCH_ARM, unicorn.UC_MODE_ARM)
        base = 0xC0100000
        mu.mem_map(base, 0x200000)
        mu.mem_write(egg_sample.EGG_CODE, code)
        for addr, data in pieces:
            mu.mem_write(addr, data)
        dst, stack, stop = 0x10000000, 0x20000000, 0x30000000
        mu.mem_map(dst, 0x100000)
        mu.mem_map(stack - 0x10000, 0x10000)
        mu.mem_map(stop, 0x1000)
        mu.reg_write(arm_const.UC_ARM_REG_SP, stack)
        mu.reg_write(arm_const.UC_ARM_REG_LR, stop)
        mu.reg_write(arm_const.UC_ARM_REG_R0, dst)
        mu.emu_start(symbols["egg_decode"], stop, count=20_000_000)
        self.assertEqual(mu.reg_read(arm_const.UC_ARM_REG_R0), 0, "all samples written")
        out = mu.mem_read(dst, 2 * len(samples))
        return list(struct.unpack(f"<{len(samples)}h", out)), bytes(mu.mem_read(dst + 2 * len(samples), 4))

    def test_bit_exact_in_both_layouts(self):
        samples = egg_sample.read_wav()
        blob = egg_sample.encode(samples)
        want = egg_sample.decode(blob, len(samples))
        for build in ("hacktribe", "stock"):
            got, after = self.run_decoder(build, samples, blob)
            self.assertEqual(got, want, build)
            self.assertEqual(after, b"\0\0\0\0", f"{build}: nothing written past the end")

    def test_voice_flags(self):
        code, symbols, _ = egg_sample.place(egg_sample.encode(egg_sample.read_wav()), "hacktribe", 32000)
        mu = unicorn.Uc(unicorn.UC_ARCH_ARM, unicorn.UC_MODE_ARM)
        mu.mem_map(0xC0100000, 0x200000)
        mu.mem_write(egg_sample.EGG_CODE, code)
        mu.mem_map(0x30000000, 0x1000)
        for slot, ls in ((0, True), (420, True), (421, False), (497, False), (498, True), (499, True), (500, False), (998, False)):
            mu.reg_write(arm_const.UC_ARM_REG_R0, slot)
            mu.reg_write(arm_const.UC_ARM_REG_LR, 0x30000000)
            mu.emu_start(symbols["egg_voice"], 0x30000000)
            cpsr = mu.reg_read(arm_const.UC_ARM_REG_CPSR)
            z, c = bool(cpsr >> 30 & 1), bool(cpsr >> 29 & 1)
            self.assertEqual((not c) or z, ls, slot)

    def test_pick_steps_over_499_and_500(self):
        code, symbols, _ = egg_sample.place(egg_sample.encode(egg_sample.read_wav()), "hacktribe", 32000)
        mu = unicorn.Uc(unicorn.UC_ARCH_ARM, unicorn.UC_MODE_ARM)
        mu.mem_map(0xC0100000, 0x200000)
        mu.mem_write(egg_sample.EGG_CODE, code)
        mu.mem_map(0x30000000, 0x1000)
        for old, new, want in ((498, 499, 501), (498, 500, 501), (497, 500, 501), (501, 500, 498), (501, 499, 498), (502, 500, 498), (489, 499, 501),
                               (509, 499, 498), (275, 999, 999), (498, 497, 497), (501, 502, 502), (498, 501, 501)):
            mu.mem_write(0x30000100, struct.pack("<I", old))
            mu.reg_write(arm_const.UC_ARM_REG_R1, new)
            mu.reg_write(arm_const.UC_ARM_REG_R4, 0x30000100)
            mu.reg_write(arm_const.UC_ARM_REG_LR, 0x30000000)
            mu.emu_start(symbols["egg_pick"], 0x30000000)
            self.assertEqual(struct.unpack("<I", mu.mem_read(0x30000100, 4))[0], want, (old, new))

    def test_paint_dsp_word_is_the_runtimes(self):
        self.assertEqual(egg_sample.PAINT_DSP_AT, script_hooks.PAINT + 4)


if __name__ == "__main__":
    unittest.main()
