"""DRAW WAVE's render: the ARM code of script_paint_render.s against the reference paint_osc.py, bit for bit, in Unicorn."""

import random
import re
import struct
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

import arm  # noqa: E402
import paint_osc  # noqa: E402
import sample_swap  # noqa: E402

try:
    import unicorn
    from unicorn import arm_const
except ImportError:
    unicorn = None

CODE = 0xC0150000
PAINT = 0xC0180000
STACK = 0xC01F0000
STOP = 0x30000000


def assembled():
    source = f".org {CODE:#x}\n" + Path(__file__).with_name("script_paint_render.s").read_text()
    code = arm.assemble(source)
    (at, data), = code.sections
    return at, data, code.symbols


class Reference(unittest.TestCase):
    def test_table_in_the_code_is_the_quarter_wave(self):
        at, data, symbols = assembled()
        off = symbols["paint_sine"] - at
        self.assertEqual(list(struct.unpack_from("<129H", data, off)), paint_osc.QUARTER)

    def test_default_is_a_sine(self):
        pcm = paint_osc.render(paint_osc.default_points())
        self.assertLessEqual(paint_osc.PEAK - 8, max(pcm))
        self.assertLessEqual(max(pcm), paint_osc.PEAK)
        self.assertEqual(pcm[0], 0)
        self.assertGreater(pcm[128], 32000)
        self.assertLess(pcm[384], -32000)

    def test_bright_runs_from_32_to_1(self):
        self.assertEqual([paint_osc.bright(v) for v in (0, 64, 127, 200)], [32, 17, 1, 1])

    def test_one_harmonic_is_a_sine(self):
        pcm = paint_osc.render([255] * 64 + [0] * 64, 1)
        full = paint_osc.render([255] * 64 + [0] * 64)
        self.assertTrue(all(abs(pcm[i] + pcm[i + 256]) <= 4 for i in range(256)), "half a turn on is the negative")
        self.assertLessEqual(paint_osc.PEAK - 8, max(pcm))
        self.assertNotEqual(pcm, full)

    def test_flat_is_silent(self):
        for v in (0, 128, 255):
            self.assertEqual(paint_osc.render([v] * 128), [0] * 512)


@unittest.skipIf(unicorn is None, "unicorn missing")
class ArmRender(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.at, cls.code, cls.symbols = assembled()

    def machine(self):
        mu = unicorn.Uc(unicorn.UC_ARCH_ARM, unicorn.UC_MODE_ARM)
        mu.mem_map(0xC0100000, 0x100000)
        mu.mem_map(STOP, 0x1000)
        mu.mem_write(self.at, self.code)
        return mu

    def run_render(self, points, harmonics=None):
        mu = self.machine()
        mu.mem_write(PAINT, b"\xff" * 0x5A0)
        mu.mem_write(PAINT + 16, bytes(points))
        if harmonics is not None:
            mu.mem_write(PAINT + 11, bytes([harmonics]))        # PO_H
        mu.reg_write(arm_const.UC_ARM_REG_R4, PAINT)
        mu.reg_write(arm_const.UC_ARM_REG_SP, STACK)
        mu.reg_write(arm_const.UC_ARM_REG_LR, STOP)
        count = [0]
        mu.hook_add(unicorn.UC_HOOK_CODE, lambda *_: count.__setitem__(0, count[0] + 1))
        mu.emu_start(self.symbols["paint_render"], STOP)
        self.assertEqual(mu.reg_read(arm_const.UC_ARM_REG_R4), PAINT)
        pcm = list(struct.unpack("<512h", mu.mem_read(PAINT + 400, 1024)))
        self.assertEqual(bytes(mu.mem_read(PAINT + 400 + 1024, 16)), b"\xff" * 16, "nothing written past the loop")
        return pcm, count[0]

    def test_bit_exact(self):
        rnd = random.Random(7)
        cases = {"default": paint_osc.default_points(), "square": [255] * 64 + [0] * 64, "saw": [2 * k for k in range(128)],
                 "impulse": [255] + [128] * 127, "flat": [128] * 128, "top": [255] * 128, "quiet": [128 + (k % 3) for k in range(128)],
                 "noise": [rnd.randrange(256) for _ in range(128)], "hard": [rnd.choice((0, 255)) for _ in range(128)]}
        for name, points in cases.items():
            got, _ = self.run_render(points)
            self.assertEqual(got, paint_osc.render(points), name)

    def test_bit_exact_with_fewer_harmonics(self):
        """OSC EDIT's brightness: PO_H harmonics stay, the rest drop out; 0 and FF keep all 32."""
        rnd = random.Random(11)
        cases = {"square": [255] * 64 + [0] * 64, "saw": [2 * k for k in range(128)],
                 "noise": [rnd.randrange(256) for _ in range(128)]}
        for name, points in cases.items():
            for h in (1, 2, 5, 17, 31, 32):
                got, _ = self.run_render(points, h)
                self.assertEqual(got, paint_osc.render(points, h), f"{name} {h}")
            for h in (0, 0xFF):
                got, _ = self.run_render(points, h)
                self.assertEqual(got, paint_osc.render(points), f"{name} {h}")

    def test_instructions_per_render(self):
        _, count = self.run_render(paint_osc.default_points())
        self.assertLess(count, 500_000, count)

    def test_sin(self):
        mu = self.machine()
        for i in (0, 1, 64, 127, 128, 129, 255, 256, 300, 383, 384, 511, 512, 700):
            mu.reg_write(arm_const.UC_ARM_REG_R0, i)
            mu.reg_write(arm_const.UC_ARM_REG_LR, STOP)
            mu.emu_start(self.symbols["paint_sin"], STOP)
            got = mu.reg_read(arm_const.UC_ARM_REG_R0)
            self.assertEqual(got - (1 << 32) if got & 0x80000000 else got, paint_osc.sin512(i), i)


class Places(unittest.TestCase):
    def test_swap_header_is_the_swaps(self):
        source = Path(__file__).with_name("script_paint_osc.s").read_text()
        value = re.search(r"^\.equ PO_SWAP_HDR, (0x[0-9A-Fa-f]+)", source, re.M).group(1)
        self.assertEqual(int(value, 16), sample_swap.HDR)
        self.assertEqual(sample_swap.HDR_MAGIC, 0x20733265)


if __name__ == "__main__":
    unittest.main()
