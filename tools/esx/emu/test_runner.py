# SPDX-License-Identifier: GPL-2.0-only
"""The limits of the routine runs (runner.py): a routine writes only its case's result and the stack, reads the NAND
port no further than the page it was given, and must return. On routines assembled here; no firmware needed."""

import sys
import unittest
from pathlib import Path

import runner

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "patch"))
import sh  # noqa: E402  (the assembler)

# Each routine stores or reads one thing and returns r4 in r0.
ROUTINES = {
    "result": f"mov.l =0x{runner.RESULT:08X},r1\nmov.l r4,@r1",
    "beside": f"mov.l =0x{runner.RESULT + 0x40:08X},r1\nmov.l r4,@r1",
    "sdram": f"mov.l =0x{runner.SDRAM + 0x800:08X},r1\nmov.l r4,@r1",
    "stack": "mov.l r4,@-r15\nmov.l @r15+,r2",
    "nand": f"mov.l =0x{runner.NAND_PORT:08X},r1\nmov.b @r1,r2\nmov.b @r1,r2",
    "spin": "spin: bra spin\nnop",
}
AT = {name: runner.SDRAM + 0x100 * i for i, name in enumerate(ROUTINES)}
LOW = bytearray(0x1000)
for name, code in ROUTINES.items():
    code = sh.assemble(f"{code}\nrts\nmov r4,r0\n.pool\n", AT[name]).bytes
    LOW[AT[name] - runner.SDRAM:AT[name] - runner.SDRAM + len(code)] = code
LOW = bytes(LOW)
RESULT = (runner.RESULT, runner.RESULT + 4)


class Limits(unittest.TestCase):
    def test_the_result_and_the_stack_take_writes(self):
        m = runner.Machine(LOW)
        self.assertEqual(m.call(AT["result"], (0x12345678,), RESULT), 0x12345678)
        self.assertEqual((m.writes, m.read(runner.RESULT, 4)), ([(runner.RESULT, 4)], bytes.fromhex("12345678")))
        self.assertEqual(m.call(AT["stack"], (5,), RESULT), 5)
        self.assertEqual(m.writes, [], "the stack is no result")

    def test_a_write_beside_the_result_or_into_the_bootloaders_ram_fails(self):
        for name, addr in (("beside", runner.RESULT + 0x40), ("sdram", runner.SDRAM + 0x800)):
            with self.subTest(name), self.assertRaisesRegex(ValueError, f"Unexpected SH-3 write at 0x{addr:08x}"):
                runner.Machine(LOW).call(AT[name], (1,), RESULT)

    def test_the_nand_port_gives_the_page_and_no_byte_more(self):
        self.assertEqual(runner.Machine(LOW).call(AT["nand"], (7,), feed=b"\x01\x02"), 7)
        with self.assertRaisesRegex(ValueError, "read the NAND port past the page"):
            runner.Machine(LOW).call(AT["nand"], (7,), feed=b"\x01")

    def test_a_routine_that_does_not_return_fails(self):
        with self.assertRaisesRegex(ValueError, "Routine did not return"):
            runner.Machine(LOW).call(AT["spin"], ())


if __name__ == "__main__":
    unittest.main()
