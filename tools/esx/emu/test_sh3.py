# SPDX-License-Identifier: GPL-2.0-only
"""The SH-3 core against the programming manual: no firmware, the programs are assembled here.

    python -m unittest test_sh3        (from tools/esx/emu; needs a C compiler, see native.py)
"""
import random
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'patch'))
import sh  # noqa: E402
import sh3  # noqa: E402
from sh3 import SR_BL, SR_IMASK, SR_MD, SR_RB, SR_S, SR_T  # noqa: E402

RAM = 0x0C000000
CODE = 0x8C000100       # P1, cached, the same SDRAM as RAM
DATA = 0x0C008000
VBR = 0x8C004000        # exception handlers at VBR + 0x100 and + 0x600


class Machine:
    """A core with 128 KiB of SDRAM; everything else is a logged callback."""

    def __init__(self):
        self.log = []
        self.values = {}
        self.on_write = None
        self.core = sh3.Core(self.mmio)
        self.core.map(RAM, 0x20000)
        self.core.reset()
        self.core.set_sr(SR_MD | SR_IMASK)          # privileged, bank 0, not blocked
        self.regs = self.core.regs
        self.regs.vbr = VBR
        self.regs.stop_on = 0

    def mmio(self, addr, value, size, write):
        self.log.append((addr, value, size, write))
        if write and self.on_write:
            self.on_write(addr, value, size)
        return self.values.get(addr, 0)

    def load(self, text, origin=CODE):
        code = sh.assemble(text, origin)
        for address, data in code.sections:
            self.core.write(address, data)
        self.symbols = code.symbols
        self.regs.pc = origin
        self.core.clear_exits()
        if 'done' in code.symbols:
            self.core.add_exit(code.symbols['done'])
        return code

    def run(self, text=None, count=100_000, origin=CODE):
        if text is not None:
            self.load(text, origin)
        return self.core.run(count)

    @property
    def r(self):
        return self.regs.r

    def t(self):
        return self.regs.sr & SR_T


def u32(x):
    return x & 0xFFFFFFFF


def s32(x):
    x &= 0xFFFFFFFF
    return x - (1 << 32) if x & 0x80000000 else x


class DataTransfer(unittest.TestCase):
    def test_immediates_and_pc_relative_loads(self):
        m = Machine()
        stop = m.run("""
            mov #-1,r0
            mov #127,r1
            mov.w half,r2
            mov.l word,r3
            mova word,r0
            mov r0,r4
            mov #-128,r0
        done: nop
            .align 4
        word: .long 0x12345678
        half: .word 0x8000
        """)
        self.assertEqual(stop, sh3.STOP_EXIT)
        self.assertEqual(m.r[0], 0xFFFFFF80)
        self.assertEqual(m.r[1], 127)
        self.assertEqual(m.r[2], 0xFFFF8000, 'mov.w sign-extends')
        self.assertEqual(m.r[3], 0x12345678)
        self.assertEqual(m.r[4], m.symbols['word'])

    def test_loads_and_stores_in_every_addressing_mode(self):
        m = Machine()
        m.regs.gbr = DATA + 0x100
        m.run(f"""
            mov.l =0x{DATA:x},r1
            mov.l =0x89ABCDEF,r2
            mov.l r2,@r1           ! +0
            mov.w r2,@(r0,r1)      ! r0 = 0: overwrites +0
            mov #8,r0
            mov.b r2,@(r0,r1)      ! +8
            mov r1,r3
            add #16,r3
            mov.l r2,@-r3          ! +12
            mov r1,r4
            mov.b @r4+,r5          ! sign-extended 0xCD, r4 + 1
            mov.w @(2,r1),r0       ! 0xCDEF -> r0
            mov r0,r6
            mov.l r2,@(20,r1)      ! +20
            mov.l @(20,r1),r7
            mov #-1,r0
            mov.b r0,@(1,r1)       ! +1 = 0xFF
            mov r2,r0
            mov.l r0,@(4,gbr)      ! GBR + 4 (with GBR only R0 moves)
            mov.b @(4,gbr),r0
            mov r0,r8
            mov r1,r9
            mov.l @r9+,r9          ! n == m: the loaded value, no increment
        done: nop
        """)
        self.assertEqual(m.core.read(DATA, 2), b'\xcd\xff', 'mov.w then mov.b at +1')
        self.assertEqual(m.core.read(DATA + 8, 1), b'\xef')
        self.assertEqual(m.core.read32(DATA + 12), 0x89ABCDEF)
        self.assertEqual(m.r[3], DATA + 12, '@-Rn decrements')
        self.assertEqual(m.r[5], 0xFFFFFFCD)
        self.assertEqual(m.r[4], DATA + 1)
        self.assertEqual(m.r[6], 0xFFFFCDEF)
        self.assertEqual(m.r[7], 0x89ABCDEF)
        self.assertEqual(m.core.read32(DATA + 0x104), 0x89ABCDEF)
        self.assertEqual(m.r[8], 0xFFFFFF89)
        self.assertEqual(m.r[9], m.core.read32(DATA))

    def test_store_with_predecrement_of_the_same_register_stores_the_old_value(self):
        m = Machine()
        m.run(f"""
            mov.l =0x{DATA + 8:x},r1
            mov.l r1,@-r1
        done: nop
        """)
        self.assertEqual(m.r[1], DATA + 4)
        self.assertEqual(m.core.read32(DATA + 4), DATA + 8)

    def test_p0_p1_p2_and_p3_are_the_same_memory(self):
        m = Machine()
        m.run("""
            mov.l =0x0C008000,r1
            mov.l =0xAC008000,r2
            mov.l =0xCC008000,r3
            mov #42,r0
            mov.l r0,@r1
            mov.l @r2,r4
            mov.l @r3,r5
        done: nop
        """)
        self.assertEqual((m.r[4], m.r[5]), (42, 42))

    def test_swap_extract_and_extend(self):
        m = Machine()
        m.run("""
            mov.l =0x11223344,r1
            swap.b r1,r2
            swap.w r1,r3
            mov.l =0xAABBCCDD,r4
            mov r4,r5
            xtrct r1,r5
            exts.b r4,r6
            exts.w r4,r7
            extu.b r4,r8
            extu.w r4,r9
            sett
            movt r10
        done: nop
        """)
        self.assertEqual([m.r[i] for i in (2, 3, 5, 6, 7, 8, 9, 10)],
                         [0x11224433, 0x33441122, 0x3344AABB, 0xFFFFFFDD, 0xFFFFCCDD, 0xDD, 0xCCDD, 1])


class Arithmetic(unittest.TestCase):
    def test_add_and_subtract_with_carry_over_64_bits(self):
        for a, b in ((0xFFFFFFFF_FFFFFFFF, 1), (0x00000001_80000000, 0x00000002_80000000), (5, 7)):
            m = Machine()
            m.run(f"""
                mov.l ah,r1
                mov.l al,r2
                mov.l bh,r3
                mov.l bl,r4
                mov r1,r5
                mov r2,r6
                clrt
                addc r4,r6
                addc r3,r5
                mov r1,r7
                mov r2,r8
                clrt
                subc r4,r8
                subc r3,r7
            done: nop
                .align 4
            ah: .long {a >> 32}
            al: .long {a & 0xFFFFFFFF}
            bh: .long {b >> 32}
            bl: .long {b & 0xFFFFFFFF}
            """)
            self.assertEqual((m.r[5] << 32 | m.r[6]), (a + b) & (1 << 64) - 1, f'{a:#x} + {b:#x}')
            self.assertEqual((m.r[7] << 32 | m.r[8]), (a - b) & (1 << 64) - 1, f'{a:#x} - {b:#x}')

    def test_negate_with_carry_over_64_bits(self):
        m = Machine()
        m.run("""
            mov #0,r1
            mov #5,r2
            clrt
            negc r2,r4
            negc r1,r3
        done: nop
        """)
        self.assertEqual(m.r[3] << 32 | m.r[4], (-5) & (1 << 64) - 1)

    def test_overflow_flags(self):
        cases = [('addv', 0x7FFFFFFF, 1, 1), ('addv', 0x80000000, 0xFFFFFFFF, 1), ('addv', 1, 2, 0), ('addv', 0xFFFFFFFF, 1, 0),
                 ('subv', 0x80000000, 1, 1), ('subv', 0x7FFFFFFF, 0xFFFFFFFF, 1), ('subv', 5, 3, 0), ('subv', 0, 0x80000000, 1)]
        for op, n, mm, t in cases:
            m = Machine()
            m.run(f"""
                mov.l a,r1
                mov.l b,r2
                {op} r2,r1
            done: nop
                .align 4
            a: .long {n}
            b: .long {mm}
            """)
            self.assertEqual(m.t(), t, f'{op} {mm:#x} to {n:#x}')
            self.assertEqual(m.r[1], u32(n + mm if op == 'addv' else n - mm))

    def test_compares(self):
        cases = [('cmp/eq', 3, 3, 1), ('cmp/hs', 0xFFFFFFFF, 1, 1), ('cmp/hs', 1, 1, 1), ('cmp/ge', 0xFFFFFFFF, 1, 0),
                 ('cmp/hi', 1, 1, 0), ('cmp/hi', 0x80000000, 1, 1), ('cmp/gt', 0x80000000, 1, 0), ('cmp/gt', 2, 1, 1),
                 ('cmp/str', 0x12345678, 0xAB34CDEF, 1), ('cmp/str', 0x12345678, 0x21436587, 0)]
        for op, n, mm, t in cases:
            m = Machine()
            m.run(f"""
                mov.l a,r1
                mov.l b,r2
                {op} r2,r1
            done: nop
                .align 4
            a: .long {n}
            b: .long {mm}
            """)
            self.assertEqual(m.t(), t, f'{op} r2={mm:#x}, r1={n:#x}')
        for op, value, t in (('cmp/pz', 0, 1), ('cmp/pz', -1, 0), ('cmp/pl', 0, 0), ('cmp/pl', 1, 1)):
            m = Machine()
            m.run(f"mov #{value},r1\n{op} r1\ndone: nop")
            self.assertEqual(m.t(), t, f'{op} {value}')
        m = Machine()
        m.run("mov #-3,r0\ncmp/eq #-3,r0\nmovt r1\nmov #2,r2\ndt r2\nmovt r3\ndt r2\nmovt r4\ndone: nop")
        self.assertEqual((m.r[1], m.r[3], m.r[4]), (1, 0, 1))

    def test_unsigned_64_by_32_division_with_div1(self):
        rng = random.Random(7)
        for _ in range(200):
            d = rng.randrange(1, 1 << 32)
            q = rng.randrange(0, 1 << 32)
            dividend = q * d + rng.randrange(0, d)
            body = "\n".join(["rotcl r2", "div1 r0,r1"] * 32)
            m = Machine()
            m.run(f"""
                mov.l dh,r1
                mov.l dl,r2
                mov.l dv,r0
                div0u
                {body}
                rotcl r2
            done: nop
                .align 4
            dh: .long {dividend >> 32}
            dl: .long {dividend & 0xFFFFFFFF}
            dv: .long {d}
            """)
            self.assertEqual(m.r[2], dividend // d, f'{dividend:#x} / {d:#x}')

    def test_unsigned_32_by_16_division_with_div1(self):
        rng = random.Random(8)
        for _ in range(200):
            d = rng.randrange(1, 1 << 16)
            n = rng.randrange(0, d << 16)
            body = "\n".join(["div1 r0,r1"] * 16)
            m = Machine()
            m.run(f"""
                mov.l a,r1
                mov.l b,r0
                shll16 r0
                div0u
                {body}
                rotcl r1
                extu.w r1,r1
            done: nop
                .align 4
            a: .long {n}
            b: .long {d}
            """)
            self.assertEqual(m.r[1], n // d, f'{n:#x} / {d:#x}')

    def test_signed_16_by_16_division_with_div0s_and_div1(self):
        rng = random.Random(9)
        for _ in range(300):
            d = rng.choice([1, -1]) * rng.randrange(1, 1 << 15)
            n = rng.randrange(-(1 << 15), 1 << 15)
            quotient = abs(n) // abs(d) * (1 if (n < 0) == (d < 0) else -1)
            body = "\n".join(["div1 r0,r1"] * 16)
            m = Machine()
            m.run(f"""
                mov.l a,r1
                mov.l b,r0
                shll16 r0
                exts.w r1,r1
                xor r2,r2
                mov r1,r3
                rotcl r3
                subc r2,r1
                div0s r0,r1
                {body}
                exts.w r1,r1
                rotcl r1
                addc r2,r1
                exts.w r1,r1
            done: nop
                .align 4
            a: .long {u32(n)}
            b: .long {u32(d)}
            """)
            self.assertEqual(s32(m.r[1]), quotient, f'{n} / {d}')

    def test_multiplies(self):
        m = Machine()
        m.run("""
            mov.l a,r1
            mov.l b,r2
            mul.l r2,r1
            sts macl,r3
            muls.w r2,r1
            sts macl,r4
            mulu.w r2,r1
            sts macl,r5
            dmuls.l r2,r1
            sts mach,r6
            sts macl,r7
            dmulu.l r2,r1
            sts mach,r8
            sts macl,r9
        done: nop
            .align 4
        a: .long 0xFFFF8001
        b: .long 0x00037FFF
        """)
        a, b = 0xFFFF8001, 0x00037FFF
        self.assertEqual(m.r[3], u32(a * b))
        self.assertEqual(m.r[4], u32((0x8001 - 0x10000) * 0x7FFF))
        self.assertEqual(m.r[5], 0x8001 * 0x7FFF)
        self.assertEqual(m.r[6] << 32 | m.r[7], (s32(a) * s32(b)) & (1 << 64) - 1)
        self.assertEqual(m.r[8] << 32 | m.r[9], a * b)

    def mac(self, op, s, mach, macl, xs, ys):
        m = Machine()
        size = 2 if op == 'mac.w' else 4
        directive = '.word' if size == 2 else '.long'
        m.run(f"""
            mov.l =xs,r1
            mov.l =ys,r2
            mov.l =0x{mach:x},r3
            mov.l =0x{macl:x},r4
            lds r3,mach
            lds r4,macl
            {'sets' if s else 'clrs'}
            {chr(10).join([op + ' @r1+,@r2+'] * len(xs))}
            sts mach,r5
            sts macl,r6
        done: nop
            .pool
        xs: {directive} {', '.join(str(x) for x in xs)}
            .align 4
        ys: {directive} {', '.join(str(y) for y in ys)}
        """)
        return m.r[5], m.r[6], m.r[1] - m.symbols['xs']

    def test_mac_accumulates_over_64_bits(self):
        mach, macl, step = self.mac('mac.w', 0, 0, 0xFFFFFFF0, [100, -3], [2, 7])
        self.assertEqual((mach << 32 | macl), (0xFFFFFFF0 + 200 - 21), 'mac.w carries into MACH')
        self.assertEqual(step, 4)
        mach, macl, step = self.mac('mac.l', 0, 0, 0, [0x40000000, -1], [8, 5])
        self.assertEqual((mach << 32 | macl), 0x40000000 * 8 - 5)
        self.assertEqual(step, 8)

    def test_mac_saturates_with_s_set(self):
        _, macl, _ = self.mac('mac.w', 1, 0x1234, 0x7FFFFFF0, [100], [100])
        self.assertEqual(macl, 0x7FFFFFFF, 'mac.w: 32-bit saturation of MACL')
        mach, macl, _ = self.mac('mac.w', 1, 0x1234, 0x80000010, [-100], [100])
        self.assertEqual((mach, macl), (0x1234, 0x80000000), 'MACH stays')
        mach, macl, _ = self.mac('mac.l', 1, 0x00007FFF, 0xFFFFFF00, [0x10000], [0x10000])
        self.assertEqual((mach, macl), (0x00007FFF, 0xFFFFFFFF), 'mac.l: 48-bit saturation')
        mach, macl, _ = self.mac('mac.l', 1, 0xFFFF8000, 0x00000100, [-0x10000], [0x10000])
        self.assertEqual((mach, macl), (0xFFFF8000, 0x00000000))


class Logic(unittest.TestCase):
    def test_shifts_and_rotates(self):
        cases = [(5, 0x80000001, 0x00000020), (-4, 0x80000010, 0xF8000001), (-32, 0x80000000, 0xFFFFFFFF), (-32, 0x7FFFFFFF, 0)]
        for amount, value, shad in cases:
            m = Machine()
            m.run(f"""
                mov.l v,r1
                mov r1,r3
                mov #{amount},r2
                shad r2,r1
                shld r2,r3
            done: nop
                .align 4
            v: .long {value}
            """)
            shld = 0 if amount == -32 else u32(value << amount) if amount >= 0 else value >> -amount
            self.assertEqual(m.r[1], shad, f'shad {amount} of {value:#x}')
            self.assertEqual(m.r[3], shld, f'shld {amount} of {value:#x}')
        m = Machine()
        m.run("""
            mov.l v,r1
            mov r1,r2
            mov r1,r3
            mov r1,r4
            clrt
            rotcl r1
            movt r5
            rotcr r2
            movt r6
            rotl r3
            rotr r4
            mov.l v,r7
            shar r7
            mov.l v,r8
            shll16 r8
            shlr8 r8
            shlr2 r8
        done: nop
            .align 4
        v: .long 0x80000003
        """)
        # rotcl with T=0 leaves T=1, which rotcr then shifts in; rotl and rotr take the bit they push out.
        self.assertEqual([m.r[i] for i in range(1, 9)], [0x00000006, 0xC0000001, 0x00000007, 0xC0000001, 1, 1, 0xC0000001, 0xC0])

    def test_logic_with_immediates_and_gbr_bytes(self):
        m = Machine()
        m.regs.gbr = DATA
        m.run(f"""
            mov.l =0x{DATA:x},r1
            mov.l =0x0F0FF0F0,r2
            mov.l r2,@r1
            mov #1,r0
            and.b #0xFC,@(r0,gbr)
            or.b #0x01,@(r0,gbr)
            xor.b #0xFF,@(r0,gbr)
            tst.b #0x80,@(r0,gbr)
            movt r3
            mov.l =0x12345678,r0
            and #0xF0,r0
            mov r0,r4
            or #0x0F,r0
            xor #0xFF,r0
            mov r0,r5
            tst #0x80,r0
            movt r6
            mov r1,r7
            add #2,r7
            tas.b @r7
            movt r8
            tas.b @r7
            movt r9
        done: nop
        """)
        self.assertEqual(m.core.read(DATA, 4), bytes([0x0F, 0xF2, 0xF0 | 0x80, 0xF0]))
        self.assertEqual(m.r[3], 0, 'the byte is 0xF2 after the xor')
        self.assertEqual((m.r[4], m.r[5], m.r[6]), (0x70, 0x80, 0))
        self.assertEqual((m.r[8], m.r[9]), (0, 0))
        m = Machine()
        m.core.write(DATA, b'\0')
        m.run(f"mov.l =0x{DATA:x},r1\ntas.b @r1\nmovt r2\ndone: nop")
        self.assertEqual((m.r[2], m.core.read(DATA, 1)), (1, b'\x80'))


class Branches(unittest.TestCase):
    def test_conditional_branches_without_and_with_delay_slot(self):
        m = Machine()
        m.run("""
            mov #0,r1
            sett
            bt yes
            add #1,r1          ! skipped: bt has no delay slot
        yes:
            clrt
            bf/s no
            add #2,r1          ! the slot runs
            add #4,r1          ! skipped
        no:
            sett
            bf/s never
            add #8,r1          ! not taken: the slot runs as the next instruction
            add #16,r1
        never:
        done: nop
        """)
        self.assertEqual(m.r[1], 2 + 8 + 16)

    def test_calls_return_and_the_slot_runs_before_the_jump(self):
        m = Machine()
        m.run("""
            mov #0,r1
            bsr sub
            add #1,r1          ! slot of bsr
            mov.l =target,r0
            jmp @r0
            mov #0,r0          ! the target was read before the slot changed r0
            add #100,r1
        sub:
            sts pr,r2
            rts
            add #10,r1
        target:
            mov #2,r4
            braf r4            ! to the address of braf + 4 + 2: past the slot and one nop
            nop
            nop
            add #50,r1
        done: nop
        """)
        self.assertEqual(m.r[2], CODE + 6, 'PR = address of bsr + 4')
        self.assertEqual(m.r[1], 1 + 10 + 50)
        self.assertEqual(m.r[0], 0)

    def test_rts_uses_pr_from_before_its_slot(self):
        m = Machine()
        m.run("""
            bsr sub
            nop
            bra done
            nop
        sub:
            mov.l =0x8C00F000,r0
            rts
            lds r0,pr
        done: nop
        """)
        self.assertEqual(m.regs.pc, m.symbols['done'])

    def test_bsrf_returns(self):
        m = Machine()
        m.run("""
            mov #8,r0
            bsrf r0
            nop
            bra done
            nop
            nop
            nop
            rts
            mov #7,r5
        done: nop
        """)
        self.assertEqual(m.r[5], 7)

    def test_pc_relative_load_in_a_delay_slot_counts_from_the_slot(self):
        # sh.py refuses a PC-relative load in a slot, so the slot is written as its word: mov.l lit,r1 counted from the slot
        m = Machine()
        m.run("""
            bra far
            .word 0xD100 | ((lit - ((. + 4) & ~3)) // 4)
            nop
            .align 4
        lit: .long 0xCAFEF00D
            .space 64
        far:
        done: nop
        """)
        self.assertEqual(m.r[1], 0xCAFEF00D)

    def test_a_branch_in_a_delay_slot_is_a_slot_illegal_instruction(self):
        m = Machine()
        m.regs.stop_on = sh3.STOP_ON_ILLEGAL
        code = m.load("""
            nop
        branch:
            bra done
            .word 0xA000 | (((done - (. + 4)) // 2) & 0xFFF)
        done: nop
        """)                                     # the slot's bra done as a word: sh.py refuses a branch in a slot
        self.assertEqual(m.core.run(100), sh3.STOP_FAULT)
        self.assertEqual(m.regs.fault_code, sh3.EXC_SLOT)
        self.assertEqual(m.regs.pc, code.symbols['branch'], 'the fault reports the branch')


class Exceptions(unittest.TestCase):
    HANDLERS = f"""
        .org 0x{VBR + 0x100:x}
    general:
        stc ssr,r10
        stc spc,r11
        mov.l =0xFFFFFFD4,r0
        mov.l @r0,r12          ! EXPEVT
        mov.l =0xFFFFFFD0,r0
        mov.l @r0,r13          ! TRA
        stc sr,r14
        mov.l =done,r9         ! done is farther than bra reaches
        jmp @r9
        nop
        .pool
        .org 0x{VBR + 0x600:x}
    interrupt:
        stc spc,r11
        mov.l =0xFFFFFFD8,r0
        mov.l @r0,r12          ! INTEVT
        stc sr,r14
        mov.l =done,r9
        jmp @r9
        nop
        .pool
    """

    def test_trapa(self):
        m = Machine()
        m.run(f"""
            mov #0,r10
        at: trapa #0x42
            nop
        done: nop
        {self.HANDLERS}
        """)
        self.assertEqual(m.r[12], 0x160)
        self.assertEqual(m.r[13], 0x42 << 2)
        self.assertEqual(m.r[11], m.symbols['at'] + 2, 'SPC is the instruction after trapa')
        self.assertEqual(m.r[10], SR_MD | SR_IMASK)
        self.assertEqual(m.r[14] & (SR_MD | SR_RB | SR_BL | SR_IMASK), SR_MD | SR_RB | SR_BL | SR_IMASK)

    def test_illegal_instruction(self):
        m = Machine()
        m.run(f"""
        at: .word 0xFFFF
            nop
        done: nop
        {self.HANDLERS}
        """)
        self.assertEqual((m.r[12], m.r[11]), (0x180, m.symbols['at']))

    def test_address_errors_leave_the_instruction_undone(self):
        for text, code, addr in (("mov.l @r1,r2", 0x0E0, DATA + 1), ("mov.l r2,@-r1", 0x100, DATA - 3),
                                 ("mov.w @r1+,r2", 0x0E0, DATA + 1)):
            m = Machine()
            m.regs.stop_on = sh3.STOP_ON_ADDRESS
            m.load(f"mov.l =0x{DATA + 1:x},r1\nmov #5,r2\nat: {text}\ndone: nop")
            self.assertEqual(m.core.run(100), sh3.STOP_FAULT)
            self.assertEqual((m.regs.fault_code, m.regs.fault_addr), (code, addr))
            self.assertEqual(m.regs.pc, m.symbols['at'])
            self.assertEqual((m.r[1], m.r[2]), (DATA + 1, 5), text)
            m.regs.stop_on = 0
            m.load(f"mov.l =0x{DATA + 1:x},r1\nat: {text}\ndone: nop\n{self.HANDLERS}")
            m.core.run(100)
            self.assertEqual((m.r[12], m.r[11]), (code, m.symbols['at']), text)

    def test_rte_restores_sr_and_the_bank(self):
        m = Machine()
        m.run(f"""
            mov #11,r1
            mov.l =back,r2
            ldc r2,spc
            mov.l =0x{SR_MD | SR_RB | 0x50:x},r3
            ldc r3,ssr
            rte
            nop
            nop
        back:
            mov #22,r1         ! bank 1 now
            stc r1_bank,r4     ! r1 of bank 0
        done: nop
        """)
        self.assertEqual(m.regs.sr, SR_MD | SR_RB | 0x50)
        self.assertEqual((m.r[1], m.r[4]), (22, 11))
        self.assertEqual(m.regs.bank[1], 11)


class Interrupts(unittest.TestCase):
    def program(self, m, body):
        return m.load(f"""
        {body}
        done: nop
        {Exceptions.HANDLERS}
        """)

    def test_a_pending_interrupt_above_imask_is_taken(self):
        m = Machine()
        m.core.set_sr(SR_MD | 0x30)
        self.program(m, "nop\nnext: nop\nnop")
        m.regs.irq_level, m.regs.irq_intevt = 5, 0x420
        m.core.run(100)
        self.assertEqual(m.r[12], 0x420)
        self.assertEqual(m.r[11], m.symbols['next'] - 2, 'taken before the first instruction')
        self.assertEqual(m.r[14] & SR_IMASK, 0x30, 'the SH-3 leaves IMASK alone')

    def test_masked_or_blocked_interrupts_wait(self):
        for sr in (SR_MD | 0x50, SR_MD | SR_BL):
            m = Machine()
            m.core.set_sr(sr)
            self.program(m, "nop\nnop")
            m.regs.irq_level, m.regs.irq_intevt = 5, 0x420
            self.assertEqual(m.core.run(100), sh3.STOP_EXIT)
            self.assertEqual(m.regs.pc, m.symbols['done'])
            self.assertEqual(m.r[12], 0, f'SR {sr:#x}')

    def test_no_interrupt_between_a_branch_and_its_slot(self):
        m = Machine()
        m.core.set_sr(SR_MD)
        m.on_write = lambda addr, value, size: setattr(m.regs, 'irq_level', 3) or setattr(m.regs, 'irq_intevt', 0x600)
        self.program(m, """
            mov.l =0xA4000000,r1
            bra target
            mov.l r1,@r1       ! the write raises the interrupt
            nop
        target:
            nop
        """)
        m.core.run(100)
        self.assertEqual(m.r[11], m.symbols['target'], 'SPC is the branch target')

    def test_sleep_waits_for_an_interrupt(self):
        m = Machine()
        m.core.set_sr(SR_MD)
        self.program(m, "sleep\nafter: nop")
        self.assertEqual(m.core.run(100), sh3.STOP_SLEEP)
        self.assertEqual(m.core.run(100), sh3.STOP_SLEEP, 'still asleep')
        m.regs.irq_level, m.regs.irq_intevt = 1, 0x600
        m.core.run(100)
        self.assertEqual(m.r[11], m.symbols['after'])
        self.assertEqual(m.regs.sleeping, 0)


class SystemControl(unittest.TestCase):
    def test_banks_swap_with_rb(self):
        m = Machine()
        m.run(f"""
            mov #1,r0
            mov #2,r7
            mov #9,r8
            mov #3,r1
            ldc r1,r2_bank     ! r2 of the other bank
            mov.l =0x{SR_MD | SR_RB:x},r1
            ldc r1,sr
            mov r0,r5          ! bank 1: r0 is 0 here
            mov r2,r6
            mov r8,r9          ! r8 to r15 are shared
            stc r7_bank,r10
        done: nop
        """)
        self.assertEqual((m.r[5], m.r[6], m.r[9], m.r[10]), (0, 3, 9, 2))
        self.assertEqual(m.regs.bank[0], 1)

    def test_user_mode_uses_bank_0_and_traps_privileged_instructions(self):
        m = Machine()
        m.core.set_sr(SR_MD | SR_RB)
        m.r[0] = 77
        m.core.set_sr(0)
        self.assertEqual(m.regs.bank[0], 77, 'leaving privileged mode selects bank 0')
        m.regs.stop_on = sh3.STOP_ON_ILLEGAL
        user = RAM + 0x100                         # P0: user mode may not touch P1 to P4
        m.load("at: stc sr,r1\ndone: nop", origin=user)
        self.assertEqual(m.core.run(10), sh3.STOP_FAULT)
        self.assertEqual(m.regs.fault_code, sh3.EXC_ILLEGAL)
        m.load("stc gbr,r1\ndone: nop", origin=user)
        self.assertEqual(m.core.run(10), sh3.STOP_EXIT, 'GBR is not privileged')

    def test_control_and_system_registers_through_the_stack(self):
        m = Machine()
        m.run(f"""
            mov.l =0x{DATA + 0x100:x},r15
            mov.l =0x11111111,r1
            ldc r1,gbr
            ldc r1,vbr
            lds r1,pr
            lds r1,mach
            lds r1,macl
            stc.l gbr,@-r15
            stc.l vbr,@-r15
            sts.l pr,@-r15
            sts.l mach,@-r15
            sts.l macl,@-r15
            stc.l sr,@-r15
            mov #0,r2
            ldc r2,gbr
            lds r2,pr
            ldc.l @r15+,ssr
            lds.l @r15+,macl
            lds.l @r15+,mach
            lds.l @r15+,pr
            ldc.l @r15+,spc
            ldc.l @r15+,gbr
            clrmac
            sts mach,r3
        done: nop
        """)
        self.assertEqual(m.r[15], DATA + 0x100)
        self.assertEqual((m.regs.gbr, m.regs.pr, m.regs.spc, m.regs.ssr), (0x11111111, 0x11111111, 0x11111111, SR_MD | SR_IMASK))
        self.assertEqual((m.regs.mach, m.regs.macl, m.r[3]), (0, 0, 0))


class Host(unittest.TestCase):
    def test_every_other_access_goes_to_the_callback_with_its_size(self):
        m = Machine()
        m.values[0xA400012C] = 0x9F
        m.run("""
            mov.l =0xA4000130,r1
            mov #-16,r0
            mov.b r0,@r1
            mov.l =0xA400012C,r2
            mov.b @r2,r3
            mov.l =0xFFFFFE92,r4
            mov.w r0,@r4
            mov.w @r4,r5
            mov.l =0xFFFFFE94,r4
            mov.l @r4,r5
            mov.l =0xFFFFFFD4,r6
            mov.l @r6,r7       ! EXPEVT lives in the core
        done: nop
        """)
        self.assertEqual(m.log, [(0xA4000130, 0xF0, 1, True), (0xA400012C, 0, 1, False),
                                 (0xFFFFFE92, 0xFFF0, 2, True), (0xFFFFFE92, 0, 2, False), (0xFFFFFE94, 0, 4, False)])
        self.assertEqual(m.r[3], 0xFFFFFF9F, 'mov.b sign-extends the callback value too')

    def test_the_host_stops_a_run_and_errors_travel_out(self):
        m = Machine()
        m.on_write = lambda addr, value, size: setattr(m.regs, 'stop', sh3.STOP_HOST)
        m.load("mov.l =0xA4000000,r1\nmov.l r1,@r1\nafter: nop\nbra after\nnop")
        self.assertEqual(m.core.run(1000), sh3.STOP_HOST)
        self.assertEqual(m.regs.pc, m.symbols['after'])

        def boom(addr, value, size):
            raise ValueError('device model failed')
        m.on_write = boom
        m.load("mov.l =0xA4000000,r1\nmov.l r1,@r1\ndone: nop")
        with self.assertRaisesRegex(ValueError, 'device model failed'):
            m.core.run(1000)

    def test_an_area_goes_to_its_own_handler_through_every_alias(self):
        m = Machine()
        port, regs = [], []
        m.core.mmio_map(0x14000000, sh3.AREA, lambda a, v, s, w: port.append((a, w)) or 0x5A)
        m.core.mmio_map(0xF8000000, 0x08000000, lambda a, v, s, w: regs.append(a) or 7)
        m.run("""
            mov.l =0x14000000,r1
            mov.b @r1,r2
            mov.l =0xB4000000,r1
            mov.b r2,@r1
            mov.l =0xD4000010,r1
            mov.b @r1,r3
            mov.l =0xA4000000,r1
            mov.b @r1,r4
            mov.l =0xFFFFFE92,r1
            mov.w @r1,r5
            mov.l =0xF0000000,r1
            mov.l @r1,r6
        done: nop
        """)
        self.assertEqual(port, [(0x14000000, 0), (0xB4000000, 1), (0xD4000010, 0)], "P0, P2 and P3 reach area 5")
        self.assertEqual((m.r[2], m.r[3], m.r[5]), (0x5A, 0x5A, 7))
        self.assertEqual(regs, [0xFFFFFE92])
        self.assertEqual([a for a, *_ in m.log], [0xA4000000, 0xF0000000], "everything else still to mmio")
        with self.assertRaises(ValueError):
            m.core.mmio_map(0x14000000, 0x1000, None)       # not a whole area

    def test_mapped_memory_must_not_overlap(self):
        m = Machine()
        with self.assertRaisesRegex(ValueError, 'overlaps'):
            m.core.map(RAM + 0x1F000, 0x2000)
        m.core.map(RAM + 0x20000, 0x1000)                   # right behind it is fine

    def test_a_fetch_outside_memory_stops_the_run(self):
        m = Machine()
        m.load("mov.l =0xA8000000,r0\njmp @r0\nnop")
        self.assertEqual(m.core.run(100), sh3.STOP_FAULT)
        self.assertEqual((m.regs.fault_code, m.regs.fault_pc), (sh3.EXC_FETCH, 0xA8000000))

    def test_counts_instructions_slots_included_and_traces_them(self):
        m = Machine()
        m.run("nop\nbra done\nnop\ndone: nop")
        self.assertEqual(m.regs.icount, 3)
        self.assertEqual(m.core.trace(), [CODE, CODE + 2, CODE + 4])

    def test_reset_state(self):
        m = Machine()
        m.core.reset()
        self.assertEqual((m.regs.pc, m.regs.vbr, m.regs.sr), (0xA0000000, 0, SR_MD | SR_RB | SR_BL | SR_IMASK))


class Watch(unittest.TestCase):
    """Core.watch: which bytes of a window the CPU ran and read (the start phase of tools/esx/emu/bootmap.py)."""
    PROGRAM = """
        mova only_mova,r0       ! takes an address, reads nothing
        mov.l lit,r1            ! a PC-relative literal is a read
        mov.l data,r3
        mov.w @r3,r4            ! two bytes at DATA
        bra over
        add #1,r4               ! the delay slot runs
    skipped:
        mov #9,r5
    over:
        mov.l io,r6
        mov.l @r6,r7            ! goes to the callback
    done:
        nop
        .align 4
    lit: .long 0x12345678
    data: .long 0x0C008000
    io: .long 0xA4000100
    only_mova: .long 0
    """

    @staticmethod
    def marked(mask):
        """The marked bytes as RAM offsets."""
        return {i for i, b in enumerate(mask) if b}

    def test_it_marks_the_instructions_run_and_the_bytes_read(self):
        m = Machine()
        ran, read = m.core.watch(RAM, 0x20000)
        code = m.load(self.PROGRAM)
        self.assertEqual(m.core.run(100), sh3.STOP_EXIT)
        s = {k: v & 0x1FFFFFFF for k, v in code.symbols.items()}
        start = CODE & 0x1FFFFFFF
        run = set(range(start, s['skipped'])) | set(range(s['over'], s['done']))
        self.assertEqual(self.marked(ran), {a - RAM for a in run}, 'both bytes of each instruction and of the slot, '
                                                                    'not the one skipped nor the one at the exit')
        reads = {s['lit'] + i for i in range(4)} | {s['data'] + i for i in range(4)} | {s['io'] + i for i in range(4)}
        reads |= {DATA, DATA + 1}
        self.assertEqual(self.marked(read), {a - RAM for a in reads}, 'literals and data; not MOVA, a fetch or the callback')
        self.assertEqual([e for e in m.log if not e[3]], [(0xA4000100, 0, 4, 0)])

    def test_a_window_marks_only_its_own_bytes_by_physical_address(self):
        m = Machine()
        ran, read = m.core.watch(0xAC008000, 2, ran=False)     # P2: the same physical bytes as DATA
        self.assertIsNone(ran)
        m.run(self.PROGRAM)
        self.assertEqual(bytes(read), b'\x01\x01')

    def test_switched_off_it_marks_nothing_and_the_run_is_the_same(self):
        watched, plain = Machine(), Machine()
        ran, read = watched.core.watch(RAM, 0x20000)
        watched.core.watch()
        self.assertEqual(watched.core.watched, (None, None))
        for m in (watched, plain):
            self.assertEqual(m.run(self.PROGRAM), sh3.STOP_EXIT)
        self.assertEqual((self.marked(ran), self.marked(read)), (set(), set()))
        self.assertEqual((watched.regs.icount, list(watched.r), watched.log), (plain.regs.icount, list(plain.r), plain.log))

    def test_marking_does_not_change_the_run(self):
        watched, plain = Machine(), Machine()
        ran, read = watched.core.watch(RAM, 0x20000)
        for m in (watched, plain):
            self.assertEqual(m.run(self.PROGRAM), sh3.STOP_EXIT)
        self.assertTrue(self.marked(ran) and self.marked(read))
        self.assertEqual((watched.regs.icount, watched.regs.pc, list(watched.r), watched.log),
                         (plain.regs.icount, plain.regs.pc, list(plain.r), plain.log))


class Passes(unittest.TestCase):
    """The passes of a loop the core replays instead of running them (sh3.c): nothing but the time may differ."""

    # A main loop like the firmware's: two counters that go round (5 and 7 passes), a call that looks at one of five
    # queues, and work when the queue is not empty. r15 is highest in the loop itself.
    LOOP = """
            mov.l   stack, r15
            mov.l   data, r14
    head:   mov.l   @r14, r1
            add     #1, r1
            mov     #5, r2
            cmp/eq  r2, r1
            bf      one
            mov     #0, r1
    one:    mov.l   r1, @r14
            mov.l   @(4,r14), r3
            add     #1, r3
            mov     #7, r2
            cmp/eq  r2, r3
            bf      two
            mov     #0, r3
    two:    mov.l   r3, @(4,r14)
            mov.l   poll_at, r0
            jsr     @r0
            nop
            bra     head
            nop
    poll:   sts.l   pr, @-r15
            mov     #40, r5
    wait:   dt      r5
            bf      wait
            mov     r1, r0
            shll2   r0
            add     #16, r0
            mov.l   @(r0,r14), r4
            tst     r4, r4
            bt      empty
            mov     #0, r6
            mov.l   r6, @(r0,r14)
            mov.l   @(8,r14), r6
            add     r4, r6
            mov.l   r6, @(8,r14)
    empty:  lds.l   @r15+, pr
            rts
            nop
            .align 4
    stack:  .long   0x0C00F000
    data:   .long   0x0C008000
    poll_at: .long  poll
    """
    HANDLER = """
            mov.l   queue, r0
            mov     #3, r1
            mov.l   r1, @r0
            mov.l   port, r0
            mov.l   r1, @r0
            rte
            nop
            .align 4
    queue:  .long   0x0C00801C
    port:   .long   0xA4000000
    """

    def machine(self, replay=True, loop=LOOP, sr=SR_MD):
        m = Machine()
        m.core.replay(replay)
        code = sh.assemble(self.HANDLER, VBR + 0x600)
        for address, data in code.sections:
            m.core.write(address, data)
        m.load(loop)
        m.core.set_sr(sr)
        m.on_write = lambda *_: setattr(m.regs, 'irq_level', 0)
        return m

    def pair(self):
        return self.machine(), self.machine(replay=False)

    def assertSame(self, a, b, what=''):
        self.assertEqual(bytes(a.regs), bytes(b.regs), what)
        self.assertEqual(a.core.trace(), b.core.trace(), what)
        self.assertEqual(a.core.read(RAM, 0x20000), b.core.read(RAM, 0x20000), what)
        self.assertEqual(a.log, b.log, what)

    def test_a_loop_is_replayed_and_ends_in_the_same_state(self):
        a, b = self.pair()
        for m in (a, b):
            self.assertEqual(m.run(count=400_000), sh3.STOP_LIMIT)
        self.assertSame(a, b)
        self.assertGreater(a.core.replayed, 300_000)
        self.assertEqual(b.core.replayed, 0)

    def test_every_split_of_a_run_and_every_interrupt_gives_the_same(self):
        rng = random.Random(1)
        a, b = self.pair()
        for i in range(400):
            count, irq = rng.choice((1, 2, 97, 1000, 5000, rng.randrange(1, 9000))), rng.random() < 0.3
            for m in (a, b):
                if irq:
                    m.regs.irq_level, m.regs.irq_intevt = 5, 0x400
                self.assertEqual(m.run(count=count), sh3.STOP_LIMIT)
            self.assertSame(a, b, i)
        self.assertGreater(a.core.replayed, 100_000)
        self.assertGreater(a.core.read32(DATA + 8), 100, "the queue the interrupt fills was served")

    def test_an_interrupt_the_loop_lets_in_halfway_comes_at_its_instruction(self):
        loop = self.LOOP.replace("mov     #40, r5\n", """mov     #40, r5
            stc     sr, r8
            mov.l   open, r9
            ldc     r9, sr
            nop
            ldc     r8, sr
""").replace("poll_at: .long", f"open:   .long   {SR_MD:#x}\n    poll_at: .long")
        a, b = (self.machine(on, loop, SR_MD | SR_IMASK) for on in (True, False))
        rng = random.Random(2)
        for i in range(200):
            count = rng.randrange(1, 9000)
            for m in (a, b):
                if i % 3 == 0:
                    m.regs.irq_level, m.regs.irq_intevt = 5, 0x400
                m.run(count=count)
            self.assertSame(a, b, i)
        self.assertGreater(a.core.replayed, 100_000)

    def test_a_short_pass_after_a_long_one_leaves_the_last_addresses_of_both(self):
        loop = """
                mov.l   data, r14
        head:   mov.l   @r14, r1
                mov     #1, r2
                xor     r2, r1
                mov.l   r1, @r14
                mov     #25, r5
                tst     r1, r1
                bf      wait
                mov     #127, r5
        wait:   dt      r5
                bf      wait
                bra     head
                nop
                .align 4
        data:   .long   0x0C008000
        """
        a, b = (self.machine(on, loop) for on in (True, False))
        for i in range(100):
            for m in (a, b):
                m.run(count=20_000 + 7 * i)
            self.assertSame(a, b, i)
        self.assertGreater(a.core.replayed, 100_000)

    def test_memory_the_host_changes_is_seen(self):
        a, b = self.pair()
        for m in (a, b):
            m.run(count=300_000)
            m.core.write32(DATA + 16 + 8, 1000)
            m.run(count=5000)
        self.assertSame(a, b)
        self.assertEqual(a.core.read32(DATA + 8), 1000)

    def test_code_the_host_changes_runs_as_changed(self):
        a, b = self.pair()
        for m in (a, b):
            m.run(count=300_000)
            m.core.write(m.symbols['wait'] - 2, b"\xe5\x14")        # mov #20, r5
            m.run(count=5000)
        self.assertSame(a, b)

    def test_an_exit_added_inside_a_recorded_pass_stops_the_run(self):
        a, b = self.pair()
        for m in (a, b):
            m.run(count=300_000)
            m.core.add_exit(m.symbols['empty'])
            for _ in range(3):
                self.assertEqual(m.run(count=100_000), sh3.STOP_EXIT)
                self.assertEqual(m.regs.pc, m.symbols['empty'])
        self.assertSame(a, b)

    def test_a_pass_with_an_access_to_the_host_always_runs(self):
        m = self.machine()
        m.core.write32(m.symbols['data'], 0xA4001000)                 # the counters and queues are registers now
        m.run(count=100_000)
        self.assertEqual(m.core.replayed, 0)
        plain = self.machine(replay=False)
        plain.core.write32(plain.symbols['data'], 0xA4001000)
        plain.run(count=100_000)
        self.assertSame(m, plain)

    def test_a_watch_marks_what_runs_after_the_loop_was_learned(self):
        m = self.machine()
        m.run(count=300_000)
        ran, _ = m.core.watch(CODE, 0x100)
        m.run(count=2000)
        self.assertEqual(ran[m.symbols['wait'] - CODE], 1)


class InstructionSet(unittest.TestCase):
    def test_the_core_runs_exactly_the_opcodes_the_assembler_can_encode(self):
        """Two decoders written apart, the C switch and the form table of tools/esx/patch/sh.py, agree."""
        masks = {'n': 0x0F00, 'm': 0x00F0, 'bank': 0x0070, 's8': 0xFF, 'u8': 0xFF, 'b8': 0xFF, 'b12': 0x0FFF,
                 'dB_m': 0xFF, 'dW_m': 0xFF, 'dL_m': 0xFF, 'dL_n': 0x0F0F, 'gB': 0xFF, 'gW': 0xFF, 'gL': 0xFF,
                 'pW': 0xFF, 'pL': 0xFF, '-': 0}
        forms = {}
        for _, _, base, codes in sh.FORMS:
            mask = 0
            for code in codes:
                mask |= masks[code]
            forms.setdefault(mask, set()).add(base)
        m = Machine()
        r = m.regs
        wrong = []
        for op in range(0x10000):
            m.core.write(CODE, op.to_bytes(2, 'big') + b'\x00\x09')
            m.core.set_sr(SR_MD | SR_IMASK)             # before the registers: it may swap the banks
            for i in range(16):
                r.r[i] = DATA
            r.gbr, r.pr, r.spc, r.ssr, r.pc, r.sleeping = DATA, CODE, CODE, SR_MD, CODE, 0
            r.stop_on = sh3.STOP_ON_ADDRESS | sh3.STOP_ON_ILLEGAL | sh3.STOP_ON_TRAPA
            stop = m.core.run(1)
            illegal = stop == sh3.STOP_FAULT and r.fault_code in (sh3.EXC_ILLEGAL, sh3.EXC_SLOT)
            known = any((op & ~mask) in bases for mask, bases in forms.items())
            if illegal == known:
                wrong.append(f'{op:04x}')
        self.assertEqual(wrong, [], 'opcodes where core and assembler disagree')


if __name__ == '__main__':
    unittest.main()
