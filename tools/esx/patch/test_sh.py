# SPDX-License-Identifier: GPL-2.0-only
"""The SH-3 assembler: encodings, layout and errors. No firmware needed but for the last class.

    python -m unittest test_sh          (from tools/esx/patch)

AgainstCapstone checks every instruction form against Capstone when it is installed (pip install capstone). With
ESX_FW_DIR set as well, AgainstTheFirmware reassembles every instruction of the user's own OS (.BSS), as test_arm.py
does with the Electribe 2's firmware.
"""
import os
import re
import sys
import unittest
from pathlib import Path

import sh

sys.path.append(str(Path(__file__).resolve().parents[1] / "emu"))   # firmware.py reads the user's .BSS

try:
    import capstone
except ImportError:  # the byte checks still run
    capstone = None


def word(text, origin=0x0C001000):
    return int.from_bytes(sh.assemble(text, origin).bytes, "big")


class Encodings(unittest.TestCase):
    def test_words_as_the_manual_encodes_them(self):
        cases = {
            "mov.l @(8,r15),r4": 0x54F2, "mov.l r4,@(4,r2)": 0x1241, "mov #-44,r0": 0xE0D4, "add #-1,r0": 0x70FF,
            "mov.w r1,@r0": 0x2011, "mov.b @r0,r0": 0x6000, "mov.l @r15+,r14": 0x6EF6, "mov.l r14,@-r15": 0x2FE6,
            "mov.b @(r0,r6),r0": 0x006C, "mov.b r0,@(14,r14)": 0x80EE, "mov.b @(14,r14),r0": 0x84EE,
            "mov.l r0,@(8,gbr)": 0xC202, "mov.w @(4,gbr),r0": 0xC502, "tst #16,r0": 0xC810, "and #159,r0": 0xC99F,
            "tst.b #1,@(r0,gbr)": 0xCC01, "sts.l pr,@-r15": 0x4F22, "lds.l @r15+,pr": 0x4F26, "jsr @r3": 0x430B,
            "jmp @r0": 0x402B, "rts": 0x000B, "rte": 0x002B, "nop": 0x0009, "ldc r2,vbr": 0x422E,
            "stc ssr,r0": 0x0032, "stc.l r0_bank,@-r15": 0x4F83, "ldc.l @r15+,r0_bank": 0x4F87, "ldc r1,r7_bank": 0x41FE,
            "stc r3_bank,r2": 0x02B2, "braf r0": 0x0023, "bsrf r5": 0x0503, "shad r3,r0": 0x403C, "shld r1,r2": 0x421D,
            "dt r14": 0x4E10, "cmp/hs r4,r6": 0x3642, "cmp/eq #-1,r0": 0x88FF, "div1 r0,r1": 0x3104, "div0u": 0x0019,
            "mac.l @r1+,@r2+": 0x021F, "mac.w @r1+,@r2+": 0x421F, "trapa #32": 0xC320, "tas.b @r4": 0x441B,
            "sts macl,r1": 0x011A, "lds r1,mach": 0x410A, "swap.w r1,r2": 0x6219, "xtrct r1,r2": 0x221D, "pref @r3": 0x0383,
        }
        for text, expected in cases.items():
            self.assertEqual(word(text), expected, text)

    def test_aliases(self):
        self.assertEqual(word("muls r1,r2"), word("muls.w r1,r2"))
        self.assertEqual(word("mac @r1+,@r2+"), word("mac.w @r1+,@r2+"))
        self.assertEqual(word("bt.s 0x0C001000", 0x0C001000), word("bt/s 0x0C001000", 0x0C001000))
        self.assertEqual(word("MOV.L @(8,R15),R4"), 0x54F2, "case does not matter")

    def test_pc_relative_and_branch_targets(self):
        self.assertEqual(word("mov.l 0xA0000094,r0", 0xA0000010), 0xD020, "(pc + 4) & ~3, then the disp in longs")
        self.assertEqual(word("mov.l 0xA0000094,r0", 0xA0000012), 0xD020, "the same long from the next address")
        self.assertEqual(word("mov.w 0xA00000D4,r1", 0xA0000012), 0x915F, "pc + 4, then the disp in words")
        self.assertEqual(word("mova 0xA0002234,r0", 0xA000219C), 0xC725)
        self.assertEqual(word("mov.l @(12,pc),r1"), 0xD103, "an explicit displacement counts in bytes")
        self.assertEqual(word("bra 0xA0000010", 0xA0000000), 0xA006)
        self.assertEqual(word("bsr 0xA0002008", 0xA0002144), 0xBF60)
        self.assertEqual(word("bf 0xA0000066", 0xA0000062), 0x8B00)
        self.assertEqual(word("bt/s .", 0x0C001000), 0x8DFE, ". is the address of the line")


class Layout(unittest.TestCase):
    def test_literal_pool_at_the_end_aligned_and_shared(self):
        code = sh.assemble("""
            mov.l =0x12345678,r1
            mov.l =0x12345678,r2
            mov.l =target,r3
            rts
            nop
        target:
        """, 0x0C001000)
        data = code.bytes
        self.assertEqual(len(data), 10 + 2 + 8, "five instructions, two bytes to align, two literals")
        words = [int.from_bytes(data[i:i + 2], "big") for i in range(0, 10, 2)]
        pool = 0x0C00100C
        self.assertEqual(words[0], 0xD100 | (pool - 0x0C001004) // 4)
        self.assertEqual(words[1], 0xD200 | (pool - 0x0C001004) // 4, "the same value shares one literal")
        self.assertEqual(int.from_bytes(data[12:16], "big"), 0x12345678)
        self.assertEqual(int.from_bytes(data[16:20], "big"), code.symbols["target"])
        self.assertEqual(code.symbols["target"], 0x0C00100A, "the label before the pool")

    def test_pool_directive_places_the_literals(self):
        code = sh.assemble("""
            mov.l =1,r0
            bra over
            nop
            .pool
        over:
            nop
        """, 0)
        self.assertEqual(code.symbols["over"], 12)
        self.assertEqual(code.bytes[8:12], (1).to_bytes(4, "big"))

    def test_sections_data_and_symbols(self):
        code = sh.assemble("""
            .equ BASE, 0x0C002000
            .org BASE
        start: .word 0x8000, -1
            .long start, 0xCAFEF00D
            .byte 1, 255
            .ascii "ab\\n"
            .asciz "c"
            .align 4
        here: .space 3
        there:
            .org 0x0C003000
            nop
        """, 0x0C001000)
        self.assertEqual(code.sections[0], (0x0C001000, b""))
        address, data = code.sections[1]
        self.assertEqual(address, 0x0C002000)
        self.assertEqual(data[:12], bytes.fromhex("8000ffff0c002000cafef00d"))
        self.assertEqual(data[12:19], b"\x01\xffab\nc\x00")
        self.assertEqual(code.symbols["here"], 0x0C002000 + 20, ".align 4 pads to the next multiple of 4 bytes")
        self.assertEqual(code.symbols["there"], code.symbols["here"] + 3)
        self.assertEqual(code.sections[2], (0x0C003000, b"\x00\x09"))
        with self.assertRaisesRegex(sh.AsmError, "several sections"):
            code.bytes

    def test_comments(self):
        self.assertEqual(sh.assemble("nop ! one\nnop ; two\n! three", 0).bytes, b"\x00\x09\x00\x09")


class Errors(unittest.TestCase):
    def fails(self, text, pattern, origin=0x0C001000):
        with self.assertRaisesRegex(sh.AsmError, pattern):
            sh.assemble(text, origin)

    def test_what_the_sh_3_cannot_do_is_refused(self):
        self.fails("frob r1", "unknown instruction")
        self.fails("mov.l r2,@(4,gbr)", "no SH-3 instruction")
        self.fails("mov.b r1,@(4,r2)", "no SH-3 instruction")
        self.fails("mov #128,r0", r"outside -128\.\.127")
        self.fails("and #-1,r0", r"outside 0\.\.255")
        self.fails("mov.l @(64,r1),r2", "out of range")
        self.fails("mov.l @(6,r1),r2", "multiple of 4")
        self.fails("mov.l @r1,r2,r3", "no SH-3 instruction")
        self.fails("mov.l @(r1,r2),r3", "cannot read the operand")

    def test_distances_are_checked(self):
        self.fails("bt far\n.space 300\nfar: nop", "out of reach")
        self.fails("bra far\n.space 5000\nfar: nop", "out of reach")
        self.fails("mov.l lit,r1\n.align 4\n.space 1100\nlit: .long 1", "out of range")
        self.fails("mov.l lit,r1\nnop\nnop\nlit: .word 1", "not aligned")
        self.fails("mov.l back,r1\n.align 4\nback: .long 0\nmov.l back,r1", "out of range")

    def test_layout_mistakes(self):
        self.fails(".byte 1\nnop", "odd address")
        self.fails("a: nop\na: nop", "defined twice")
        self.fails(".frobnicate 1", "unknown directive")
        self.fails("bra nowhere", "unknown symbol")
        self.fails(".word 70000", "does not fit")


class DelaySlots(unittest.TestCase):
    """The SH-3's rule for the instruction after a delayed branch (sh.DELAYED), with the line it stands on."""

    def test_an_instruction_that_changes_the_pc_is_refused_in_a_slot(self):
        for branch in ("bra x", "bsr x", "braf r1", "bsrf r1", "jmp @r2", "jsr @r2", "rts", "rte", "bt/s x", "bf.s x"):
            name = sh.ALIASES.get(branch.split()[0], branch.split()[0])
            for slot in ("bra x", "bsr x", "braf r3", "bsrf r3", "jmp @r4", "jsr @r4", "rts", "rte", "bt x", "bf x",
                         "bt/s x", "bf.s x", "trapa #1"):
                pattern = (rf"^line 3: {re.escape(slot.split()[0])} changes the PC and stands in the delay slot of "
                           rf"{re.escape(name)} \(line 2\)")
                with self.subTest(branch=branch, slot=slot), self.assertRaisesRegex(sh.AsmError, pattern):
                    sh.assemble(f"x: nop\n{branch}\n{slot}", 0x0C001000)

    def test_a_load_relative_to_the_pc_is_refused_in_a_slot(self):
        for slot in ("mov.l lit,r1", "mov.w half,r1", "mov.l @(4,pc),r1", "mov.w @(2,pc),r1", "mov.l =0x12345678,r1",
                     "mova lit,r0", "mova @(4,pc),r0"):
            pattern = r"^line 2: .* reads relative to the PC and stands in the delay slot of jsr \(line 1\)"
            with self.subTest(slot=slot), self.assertRaisesRegex(sh.AsmError, pattern):
                sh.assemble(f"jsr @r2\n{slot}\nnop\n.align 4\nlit: .long 1\nhalf: .word 2", 0x0C001000)

    def test_a_plain_instruction_in_a_slot_assembles_as_before(self):
        cases = {"jsr @r2\nnop": 0x420B0009, "rts\nmov r1,r0": 0x000B6013, "bra .\nmov.l @(8,r15),r4": 0xAFFE54F2,
                 "bt/s .\nadd #-1,r0": 0x8DFE70FF, "jmp @r0\nmov.l r14,@-r15": 0x402B2FE6,
                 "rte\nldc r1,r7_bank": 0x002B41FE}
        for text, expected in cases.items():
            self.assertEqual(int.from_bytes(sh.assemble(text, 0x0C001000).bytes, "big"), expected, text)

    def test_only_the_next_instruction_is_the_slot(self):
        """The instruction behind the slot, the instruction after a branch that is not delayed (bt, bf), and data or a
        pool after a branch are no slot of the source."""
        sh.assemble("jsr @r2\nnop\nmov.l =1,r1\nbt x\nmov.l lit,r0\nx: nop\n.align 4\nlit: .long 1", 0x0C001000)
        sh.assemble("mov.l =1,r0\nbra over\nnop\n.pool\nover: nop", 0)
        sh.assemble("bra over\n.word 0x0009\nover: mova lit,r0\nnop\n.align 4\nlit: .long 1", 0)
        sh.assemble(".align 4\nbra x\n.align 2\nx: nop", 0x0C001000)
        with self.assertRaisesRegex(sh.AsmError, "line 3: rts changes the PC"):
            sh.assemble("bra x\n.align 2\nrts\nx: nop", 0x0C001000)   # an alignment of no bytes leaves the slot as it is


class AgainstCapstone(unittest.TestCase):
    """Every form, assembled and disassembled again, reads the same."""

    def test_every_form_disassembles_to_its_source(self):
        try:
            import capstone as cs
        except ImportError:
            self.skipTest("capstone is not installed")
        md = cs.Cs(cs.CS_ARCH_SH, cs.CS_MODE_SH3 | cs.CS_MODE_BIG_ENDIAN)
        org = 0x0C001000
        regs = {"r": ["r3", "r10"], "r0": ["r0", "r0"], "@r": ["@r5", "@r12"], "@r+": ["@r6+", "@r13+"],
                "@-r": ["@-r7", "@-r14"], "@(r0,r)": ["@(r0,r4)", "@(r0,r9)"], "@(r0,gbr)": ["@(r0,gbr)"] * 2,
                "rb": ["r3_bank", "r6_bank"]}
        disp = {"dB_m": 7, "dW_m": 14, "dL_m": 60, "dL_n": 44, "gB": 100, "gW": 200, "gL": 400}
        target = {"b8": org + 4 - 40, "b12": org + 4 + 1000, "pL": org + 4 + 60, "pW": org + 4 + 30}

        def sample(kind, code, i):
            if kind in regs:
                return regs[kind][i]
            if kind in sh.CONTROL or kind in sh.SYSTEM:
                return kind
            if kind == "imm":
                return "#-5" if code == "s8" else "#200"
            if kind == "@(d,r)":
                return f"@({disp[code]},{'r2' if i == 0 else 'r11'})"
            if kind == "@(d,gbr)":
                return f"@({disp[code]},gbr)"
            return hex(target[code])

        def norm(text):
            return re.sub(r"-?(0x[0-9a-f]+|\d+)", lambda m: str(int(m.group(0), 0)), text.lower().replace(" ", ""))

        checked = 0
        for mnemonic, kinds, _, codes in sh.FORMS:
            if "lit" in kinds or "@(d,pc)" in kinds:
                continue                       # the same encodings as the label forms
            src = f"{mnemonic} {','.join(sample(k, c, i) for i, (k, c) in enumerate(zip(kinds, codes)))}".strip()
            got = list(md.disasm(sh.assemble(src, org).bytes, org))
            self.assertTrue(got, f"Capstone does not decode {src}")
            self.assertEqual(norm(f"{got[0].mnemonic} {got[0].op_str}"), norm(src))
            checked += 1
        self.assertGreater(checked, 150)


@unittest.skipUnless(os.environ.get("ESX_FW_DIR") and capstone, "needs ESX_FW_DIR and capstone")
class AgainstTheFirmware(unittest.TestCase):
    """Every instruction of the OS's code that the assembler claims to support must come out as the same halfword.
    Reads the user's own .BSS (firmware.py); nothing of it is kept, only counts are printed."""

    def test_roundtrip(self):
        import firmware
        found = firmware.find_files(os.environ["ESX_FW_DIR"], ("BSS",))["BSS"]
        if found is None:
            self.skipTest("no .BSS in ESX_FW_DIR")
        part = firmware.read_part(found.read_bytes(), "BSS", found.name)
        md = capstone.Cs(capstone.CS_ARCH_SH, capstone.CS_MODE_SH3 | capstone.CS_MODE_BIG_ENDIAN)
        # The OS's code: the file from its 32-byte head to 0x6DA10, at 0x0C080000 in RAM. Behind it the RAM the OS
        # clears and its kernel pool start (docs/messungen/2026-12-06-esx-ausgleichswort.md).
        code = part.payload[:0x6DA10 - firmware.HEADER]
        done = skipped = 0
        bad = []
        for off in range(0, len(code), 2):
            address = 0x0C080000 + off
            ins = next(md.disasm(code[off:off + 2], address), None)
            if ins is None:
                continue
            text = f"{ins.mnemonic} {ins.op_str}"
            try:
                got = sh.assemble(text, address).bytes
            except sh.AsmError:
                skipped += 1           # what Capstone decodes for later SuperH cores, in data that looks like code
                continue
            done += 1
            if got != code[off:off + 2]:
                bad.append((hex(address), ins.mnemonic))
        print(f"\n{done} instructions of the OS reassembled, {len(bad)} differ, {skipped} not SH-3", file=sys.stderr)
        self.assertGreater(done, 150_000, "the assembler covers the code of the OS")
        self.assertEqual(bad, [], f"{len(bad)} mismatches out of {done}: {bad[:5]}")


if __name__ == "__main__":
    unittest.main()
