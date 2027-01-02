# SPDX-License-Identifier: GPL-2.0-only
"""A small SH-3 assembler (big endian) for the ESX-1, the counterpart of tools/patch/arm.py.

The ESX-1 runs a Hitachi SH7709S. This assembler covers its whole integer instruction set (it has no
FPU) and says so when it meets anything else. It reads GNU syntax as Capstone prints it, so every line
can be checked against a disassembler:

    mov.l @(8,r15),r4    mov #-1,r0    bsr label    mov.l =0x0C002CDE,r2    jsr @r2

Beyond the instruction set: labels (`name:`), `.equ NAME, value`, `.org addr` (a new section),
`.word` (16 bits, as in GNU as for SH), `.long` (32 bits), `.byte`, `.ascii`, `.asciz`, `.space n`,
`.align n` (to n bytes, as in arm.py), `.pool` (place the literals of `mov.l =value,rn` here; otherwise
they end up at the end of their section) and `!` or `;` comments. Expressions are Python arithmetic over
numbers and symbols; `.` is the address of the line. In the delay slot of a branch it refuses, with the line, an
instruction that changes the PC and a load relative to the PC (CHANGES_PC, PC_RELATIVE).

    code = assemble(text, origin=0x0C0B0000)   # -> Assembled(sections, symbols)
"""

import re
import struct
from dataclasses import dataclass

REG = {f"r{i}": i for i in range(16)}
CONTROL = ("sr", "gbr", "vbr", "ssr", "spc")
SYSTEM = ("mach", "macl", "pr")


class AsmError(Exception):
    pass


@dataclass
class Assembled:
    sections: list          # [(address, bytes)], one per .org
    symbols: dict
    origin: int

    @property
    def bytes(self):
        """The code of a source without .org."""
        if len(self.sections) != 1:
            raise AsmError("this source has several sections")
        return self.sections[0][1]


# ---- the instruction forms ---------------------------------------------------------------------
# (mnemonic, operand kinds, base opcode, one code per operand saying where its value goes)
#   n, m        register in bits 11-8, 7-4          bank  R0_BANK-R7_BANK in bits 6-4
#   s8, u8      signed, unsigned 8-bit immediate     b8, b12  branch target
#   dB/dW/dL_m, dL_n   @(disp,Rn): disp in bits 3-0 (scaled), the register in m or n
#   gB, gW, gL  @(disp,GBR), 8-bit scaled disp       pW, pL  PC-relative word or long (label or @(disp,PC))
#   -           no bits (r0, a control register)
FORMS = []


def _form(mnemonic, kinds, base, codes):
    FORMS.append((mnemonic, tuple(kinds), base, tuple(codes)))


for _name, _op in {"mov": 0x6003, "add": 0x300C, "addc": 0x300E, "addv": 0x300F, "cmp/eq": 0x3000, "cmp/hs": 0x3002,
                   "cmp/ge": 0x3003, "cmp/hi": 0x3006, "cmp/gt": 0x3007, "cmp/str": 0x200C, "div1": 0x3004,
                   "div0s": 0x2007, "dmuls.l": 0x300D, "dmulu.l": 0x3005, "exts.b": 0x600E, "exts.w": 0x600F,
                   "extu.b": 0x600C, "extu.w": 0x600D, "mul.l": 0x0007, "muls.w": 0x200F, "mulu.w": 0x200E,
                   "neg": 0x600B, "negc": 0x600A, "sub": 0x3008, "subc": 0x300A, "subv": 0x300B, "and": 0x2009,
                   "not": 0x6007, "or": 0x200B, "tst": 0x2008, "xor": 0x200A, "shad": 0x400C, "shld": 0x400D,
                   "swap.b": 0x6008, "swap.w": 0x6009, "xtrct": 0x200D}.items():
    _form(_name, ("r", "r"), _op, ("m", "n"))
for _name, _op in {"movt": 0x0029, "cmp/pz": 0x4011, "cmp/pl": 0x4015, "dt": 0x4010, "rotl": 0x4004, "rotr": 0x4005,
                   "rotcl": 0x4024, "rotcr": 0x4025, "shal": 0x4020, "shar": 0x4021, "shll": 0x4000, "shlr": 0x4001,
                   "shll2": 0x4008, "shlr2": 0x4009, "shll8": 0x4018, "shlr8": 0x4019, "shll16": 0x4028,
                   "shlr16": 0x4029, "braf": 0x0023, "bsrf": 0x0003}.items():
    _form(_name, ("r",), _op, ("n",))
for _name, _op in {"jmp": 0x402B, "jsr": 0x400B, "tas.b": 0x401B, "pref": 0x0083}.items():
    _form(_name, ("@r",), _op, ("n",))
for _name, _op in {"clrmac": 0x0028, "clrs": 0x0048, "clrt": 0x0008, "sets": 0x0058, "sett": 0x0018, "ldtlb": 0x0038,
                   "nop": 0x0009, "rte": 0x002B, "rts": 0x000B, "sleep": 0x001B, "div0u": 0x0019}.items():
    _form(_name, (), _op, ())

_form("mov", ("imm", "r"), 0xE000, ("s8", "n"))
_form("add", ("imm", "r"), 0x7000, ("s8", "n"))
_form("cmp/eq", ("imm", "r0"), 0x8800, ("s8", "-"))
for _name, _op in {"and": 0xC900, "or": 0xCB00, "xor": 0xCA00, "tst": 0xC800}.items():
    _form(_name, ("imm", "r0"), _op, ("u8", "-"))
for _name, _op in {"and.b": 0xCD00, "or.b": 0xCF00, "xor.b": 0xCE00, "tst.b": 0xCC00}.items():
    _form(_name, ("imm", "@(r0,gbr)"), _op, ("u8", "-"))
_form("trapa", ("imm",), 0xC300, ("u8",))

for _s, (_st, _ld, _dec, _inc, _r0st, _r0ld) in {"b": (0x2000, 0x6000, 0x2004, 0x6004, 0x0004, 0x000C),
                                                 "w": (0x2001, 0x6001, 0x2005, 0x6005, 0x0005, 0x000D),
                                                 "l": (0x2002, 0x6002, 0x2006, 0x6006, 0x0006, 0x000E)}.items():
    _form(f"mov.{_s}", ("r", "@r"), _st, ("m", "n"))
    _form(f"mov.{_s}", ("@r", "r"), _ld, ("m", "n"))
    _form(f"mov.{_s}", ("r", "@-r"), _dec, ("m", "n"))
    _form(f"mov.{_s}", ("@r+", "r"), _inc, ("m", "n"))
    _form(f"mov.{_s}", ("r", "@(r0,r)"), _r0st, ("m", "n"))
    _form(f"mov.{_s}", ("@(r0,r)", "r"), _r0ld, ("m", "n"))
_form("mov.b", ("r0", "@(d,r)"), 0x8000, ("-", "dB_m"))
_form("mov.w", ("r0", "@(d,r)"), 0x8100, ("-", "dW_m"))
_form("mov.l", ("r", "@(d,r)"), 0x1000, ("m", "dL_n"))
_form("mov.b", ("@(d,r)", "r0"), 0x8400, ("dB_m", "-"))
_form("mov.w", ("@(d,r)", "r0"), 0x8500, ("dW_m", "-"))
_form("mov.l", ("@(d,r)", "r"), 0x5000, ("dL_m", "n"))
for _s, _st, _ld in (("b", 0xC000, 0xC400), ("w", 0xC100, 0xC500), ("l", 0xC200, 0xC600)):
    _form(f"mov.{_s}", ("r0", "@(d,gbr)"), _st, ("-", "g" + _s.upper()))
    _form(f"mov.{_s}", ("@(d,gbr)", "r0"), _ld, ("g" + _s.upper(), "-"))
for _kind in ("expr", "@(d,pc)"):
    _form("mov.w", (_kind, "r"), 0x9000, ("pW", "n"))
    _form("mov.l", (_kind, "r"), 0xD000, ("pL", "n"))
    _form("mova", (_kind, "r0"), 0xC700, ("pL", "-"))
_form("mov.l", ("lit", "r"), 0xD000, ("pL", "n"))
_form("mac.l", ("@r+", "@r+"), 0x000F, ("m", "n"))
_form("mac.w", ("@r+", "@r+"), 0x400F, ("m", "n"))
for _name, _op in {"bt": 0x8900, "bf": 0x8B00, "bt/s": 0x8D00, "bf/s": 0x8F00}.items():
    _form(_name, ("expr",), _op, ("b8",))
_form("bra", ("expr",), 0xA000, ("b12",))
_form("bsr", ("expr",), 0xB000, ("b12",))
for _reg, (_ldc, _ldcl, _stc, _stcl) in {"sr": (0x400E, 0x4007, 0x0002, 0x4003), "gbr": (0x401E, 0x4017, 0x0012, 0x4013),
                                         "vbr": (0x402E, 0x4027, 0x0022, 0x4023), "ssr": (0x403E, 0x4037, 0x0032, 0x4033),
                                         "spc": (0x404E, 0x4047, 0x0042, 0x4043)}.items():
    _form("ldc", ("r", _reg), _ldc, ("n", "-"))
    _form("ldc.l", ("@r+", _reg), _ldcl, ("n", "-"))
    _form("stc", (_reg, "r"), _stc, ("-", "n"))
    _form("stc.l", (_reg, "@-r"), _stcl, ("-", "n"))
_form("ldc", ("r", "rb"), 0x408E, ("n", "bank"))
_form("ldc.l", ("@r+", "rb"), 0x4087, ("n", "bank"))
_form("stc", ("rb", "r"), 0x0082, ("bank", "n"))
_form("stc.l", ("rb", "@-r"), 0x4083, ("bank", "n"))
for _reg, (_lds, _ldsl, _sts, _stsl) in {"mach": (0x400A, 0x4006, 0x000A, 0x4002), "macl": (0x401A, 0x4016, 0x001A, 0x4012),
                                         "pr": (0x402A, 0x4026, 0x002A, 0x4022)}.items():
    _form("lds", ("r", _reg), _lds, ("n", "-"))
    _form("lds.l", ("@r+", _reg), _ldsl, ("n", "-"))
    _form("sts", (_reg, "r"), _sts, ("-", "n"))
    _form("sts.l", (_reg, "@-r"), _stsl, ("-", "n"))

ALIASES = {"muls": "muls.w", "mulu": "mulu.w", "mac": "mac.w", "bt.s": "bt/s", "bf.s": "bf/s"}
MNEMONICS = {f[0] for f in FORMS}
DELAYED = {"bra", "bsr", "braf", "bsrf", "jmp", "jsr", "rts", "rte", "bt/s", "bf/s"}
# What may not stand in the delay slot of a DELAYED instruction. One that changes the PC is a slot illegal instruction,
# the CPU takes an exception instead of running it. A load relative to the PC (mov.w and mov.l from a label, @(disp,PC)
# or =value, and mova) is refused there too: from which address it counts in a slot is only derived for the SH-3
# (docs/messungen/2026-11-29-esx-sh3-kern.md), and a patch can always load before the branch.
CHANGES_PC = DELAYED | {"bt", "bf", "trapa"}
PC_RELATIVE = ("expr", "@(d,pc)", "lit")            # first operands of mov.w, mov.l and mova that read relative to the PC


def _split(text):
    """Operands split at top-level commas (not inside parentheses)."""
    out, depth, cur = [], 0, ""
    for ch in text:
        if ch == "(":
            depth += 1
        elif ch == ")":
            depth -= 1
        if ch == "," and depth == 0:
            out.append(cur.strip())
            cur = ""
        else:
            cur += ch
    if cur.strip():
        out.append(cur.strip())
    return out


def classify(text):
    """(kind, value) of one operand; values that are expressions stay text until pass 2."""
    t = text.strip()
    low = t.lower().replace(" ", "")
    if low in REG:
        return "r", REG[low]
    m = re.fullmatch(r"r([0-7])_bank", low)
    if m:
        return "rb", int(m.group(1))
    if low in CONTROL or low in SYSTEM:
        return low, None
    if t.startswith("#"):
        return "imm", t[1:].strip()
    if t.startswith("="):
        return "lit", t[1:].strip()
    if low.startswith("@"):
        body = low[1:]
        if body in REG:
            return "@r", REG[body]
        if body.endswith("+") and body[:-1] in REG:
            return "@r+", REG[body[:-1]]
        if body.startswith("-") and body[1:] in REG:
            return "@-r", REG[body[1:]]
        if body.startswith("(") and body.endswith(")"):
            parts = _split(t.strip()[1:].strip()[1:-1])
            if len(parts) == 2:
                first, base = parts[0].strip(), parts[1].strip().lower()
                if first.lower() in REG and first.lower() != "r0":
                    raise AsmError(f"cannot read the operand {text!r}: only r0 indexes")
                if base in REG:
                    return ("@(r0,r)", REG[base]) if first.lower() == "r0" else ("@(d,r)", (first, REG[base]))
                if base == "gbr":
                    return ("@(r0,gbr)", None) if first.lower() == "r0" else ("@(d,gbr)", first)
                if base == "pc":
                    return "@(d,pc)", first
        raise AsmError(f"cannot read the operand {text!r}")
    return "expr", t


def _matches(kind, operand):
    k, v = operand
    if kind == "r0":
        return k == "r" and v == 0
    return k == kind


class _Assembler:
    def __init__(self, text, origin):
        self.origin = origin
        self.symbols = {}
        self.items = []             # (kind, data, line, pc)
        self.sections = []          # [first item, last item + 1, address]
        self.pool_refs = []         # items of mov.l =value, pending a pool
        self.literal = {}           # item index -> literal address
        self.parse(text)

    # ---- pass 1: lay out -----------------------------------------------------------------------
    def parse(self, text):
        pc = self.origin
        self.sections.append([0, None, pc])
        for n, raw in enumerate(text.splitlines(), 1):
            line = re.split(r"[!;]", raw, maxsplit=1)[0].strip()
            while True:
                m = re.match(r"([A-Za-z_][\w.]*)\s*:\s*", line)
                if not m:
                    break
                name = m.group(1)
                if name in self.symbols:
                    raise AsmError(f"line {n}: {name} is defined twice")
                self.symbols[name] = pc
                line = line[m.end():]
            if line:
                pc += self.directive(line, n, pc)
        pc += self.flush_pool(pc)
        self.sections[-1][1] = len(self.items)

    def directive(self, line, n, pc):
        head, _, rest = line.partition(" ")
        head = head.strip().lower()
        rest = rest.strip()
        if head == ".org":
            start = pc
            pc += self.flush_pool(pc)
            self.sections[-1][1] = len(self.items)
            self.sections.append([len(self.items), None, self.value(rest, n, pc)])
            return self.sections[-1][2] - start
        if head == ".equ":
            name, _, expr = rest.partition(",")
            self.symbols[name.strip()] = self.value(expr, n, pc)
            return 0
        if head == ".pool":
            return self.flush_pool(pc)
        if head == ".align":
            pad = (-pc) % self.value(rest, n, pc)
            self.items.append(("space", pad, n, pc))
            return pad
        if head == ".space":
            k = self.value(rest, n, pc)
            self.items.append(("space", k, n, pc))
            return k
        if head in (".long", ".word", ".byte"):
            values = _split(rest)
            size = {".long": 4, ".word": 2, ".byte": 1}[head]
            self.items.append((head, values, n, pc))
            return size * len(values)
        if head in (".ascii", ".asciz"):
            data = self.string(rest, n) + (b"\0" if head == ".asciz" else b"")
            self.items.append(("bytes", data, n, pc))
            return len(data)
        if head.startswith("."):
            raise AsmError(f"line {n}: unknown directive {head}")
        if pc % 2:
            raise AsmError(f"line {n}: an instruction at the odd address {pc:#x}")
        self.items.append(("insn", (head, rest), n, pc))
        if ALIASES.get(head, head) == "mov.l" and rest.lstrip().startswith("="):
            self.pool_refs.append(len(self.items) - 1)
        return 2

    def flush_pool(self, pc):
        """Literal longs for the pending mov.l =value lines, placed at `pc`."""
        if not self.pool_refs:
            return 0
        start = pc
        if pc % 4:
            self.items.append(("space", (-pc) % 4, 0, pc))
            pc += (-pc) % 4
        pool = {}
        for idx in self.pool_refs:
            expr = _split(self.items[idx][1][1])[0].strip()[1:].strip()
            if expr not in pool:
                pool[expr] = pc
                self.items.append((".long", [expr], self.items[idx][2], pc))
                pc += 4
            self.literal[idx] = pool[expr]
        self.pool_refs = []
        return pc - start

    @staticmethod
    def string(text, n):
        m = re.fullmatch(r'"((?:[^"\\]|\\.)*)"', text.strip())
        if not m:
            raise AsmError(f"line {n}: a string in double quotes, please")
        return m.group(1).encode("latin1").decode("unicode_escape").encode("latin1")

    # ---- expressions ---------------------------------------------------------------------------
    def value(self, expr, n, pc):
        expr = re.sub(r"(?<![\w.])\.(?![\w.])", "__here__", str(expr).strip())
        names = {**self.symbols, "__here__": pc}
        try:
            return int(eval(expr, {"__builtins__": {}}, names))  # noqa: S307: our own source text
        except NameError as e:
            raise AsmError(f"line {n}: unknown symbol in {expr!r}") from e
        except SyntaxError as e:
            raise AsmError(f"line {n}: cannot read {expr!r}") from e

    # ---- pass 2: encode ------------------------------------------------------------------------
    def encode(self):
        out = []
        for first, last, address in self.sections:
            blob = bytearray()
            branch = None               # (line, mnemonic) of a delayed instruction whose slot is the next instruction
            for idx in range(first, last):
                kind, data, n, pc = self.items[idx]
                if kind == "insn":
                    if branch:
                        self.slot(data, n, *branch)
                    mnemonic = ALIASES.get(data[0], data[0])
                    branch = (n, mnemonic) if mnemonic in DELAYED else None
                elif kind != "space" or data:
                    branch = None       # data after a branch: its slot is no instruction of the source
                if kind == "space":
                    blob += bytes(data)
                elif kind == "bytes":
                    blob += data
                elif kind in (".long", ".word", ".byte"):
                    size, fmt = {".long": (4, ">I"), ".word": (2, ">H"), ".byte": (1, ">B")}[kind]
                    for v in data:
                        x = self.value(v, n, pc)
                        if not -(1 << (8 * size - 1)) <= x < (1 << 8 * size):
                            raise AsmError(f"line {n}: {v} does not fit {kind}")
                        blob += struct.pack(fmt, x & ((1 << 8 * size) - 1))
                else:
                    blob += struct.pack(">H", self.instruction(idx, data, n, pc))
            out.append((address, bytes(blob)))
        return out

    @staticmethod
    def slot(data, n, branch_line, branch):
        """Refuses what may not stand in the delay slot of `branch` (CHANGES_PC, PC_RELATIVE)."""
        head, rest = data
        mnemonic = ALIASES.get(head, head)
        where = f"in the delay slot of {branch} (line {branch_line})"
        if mnemonic in CHANGES_PC:
            raise AsmError(f"line {n}: {head} changes the PC and stands {where}; the CPU takes it as a slot illegal "
                           "instruction")
        operands = _split(rest)
        if mnemonic in ("mov.w", "mov.l", "mova") and operands and classify(operands[0])[0] in PC_RELATIVE:
            raise AsmError(f"line {n}: {head} {rest} reads relative to the PC and stands {where}; load it before "
                           "the branch")

    def instruction(self, idx, data, n, pc):
        head, rest = data
        mnemonic = ALIASES.get(head, head)
        if mnemonic not in MNEMONICS:
            raise AsmError(f"line {n}: unknown instruction {head}")
        operands = [classify(o) for o in _split(rest)]
        for name, kinds, base, codes in FORMS:
            if name == mnemonic and len(kinds) == len(operands) and all(_matches(k, o) for k, o in zip(kinds, operands)):
                op = base
                for code, (kind, v) in zip(codes, operands):
                    op |= self.field(code, kind, v, idx, n, pc)
                return op
        raise AsmError(f"line {n}: {head} {rest} is no SH-3 instruction")

    def field(self, code, kind, v, idx, n, pc):
        def scaled(byte_disp, scale, bits, what):
            if byte_disp % scale or not 0 <= byte_disp // scale < (1 << bits):
                raise AsmError(f"line {n}: {what} {byte_disp} is out of range or not a multiple of {scale}")
            return byte_disp // scale

        if code == "-":
            return 0
        if code == "n":
            return v << 8
        if code == "m":
            return v << 4
        if code == "bank":
            return v << 4
        if code in ("s8", "u8"):
            x = self.value(v, n, pc)
            lo, hi = (-128, 127) if code == "s8" else (0, 255)
            if not lo <= x <= hi:
                raise AsmError(f"line {n}: #{v} is outside {lo}..{hi}")
            return x & 0xFF
        if code in ("dB_m", "dW_m", "dL_m", "dL_n"):
            expr, reg = v
            scale = {"B": 1, "W": 2, "L": 4}[code[1]]
            disp = scaled(self.value(expr, n, pc), scale, 4, "the displacement")
            return disp | (reg << (8 if code.endswith("n") else 4))
        if code in ("gB", "gW", "gL"):
            return scaled(self.value(v, n, pc), {"B": 1, "W": 2, "L": 4}[code[1]], 8, "the GBR displacement")
        if code in ("pW", "pL"):
            scale = 2 if code == "pW" else 4
            if kind == "@(d,pc)":
                return scaled(self.value(v, n, pc), scale, 8, "the PC displacement")
            target = self.literal[idx] if kind == "lit" else self.value(v, n, pc)
            base = pc + 4 if scale == 2 else (pc + 4) & ~3
            if target % scale:
                raise AsmError(f"line {n}: {v} at {target:#x} is not aligned to {scale}")
            return scaled(target - base, scale, 8, "the distance to the literal at" if kind == "lit" else "the distance to")
        if code in ("b8", "b12"):
            target = self.value(v, n, pc)
            diff = target - (pc + 4)
            bits = 8 if code == "b8" else 12
            if diff % 2 or not -(1 << (bits - 1)) <= diff // 2 < (1 << (bits - 1)):
                raise AsmError(f"line {n}: {v} at {target:#x} is out of reach of the branch at {pc:#x}")
            return (diff // 2) & ((1 << bits) - 1)
        raise AsmError(f"line {n}: no encoder {code}")


def assemble(text, origin=0):
    """Assemble `text` for load address `origin`."""
    a = _Assembler(text, origin)
    return Assembled(a.encode(), dict(a.symbols), origin)
