# SPDX-License-Identifier: GPL-2.0-only
"""The RAM watch (ramwatch.py) on made-up machines: an SH-3 core with code from the assembler (tools/esx/patch/sh.py)
that reads, writes and runs in a small window, no firmware. What a run on the user's own files found is in
docs/messungen/2026-12-06-esx-ram-frei.md."""

import struct
import sys
import types
import unittest
from pathlib import Path

import ramwatch as R
import sh3

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "patch"))
import sh  # noqa: E402

RAM, SIZE = 0x0C000000, 0x20000
LO, HI = 0x0C010000, 0x0C014000            # the watched window: four pages
CODE = f"""
        mov.l   =0x{LO + 0x10:08X},r1
        mov.b   @r1,r0
        mov.l   =0x{LO + 0x1010:08X},r2
        mov.l   r0,@r2
        mov.l   =0x{LO + 0x2000:08X},r3
        jsr     @r3
        nop
        mov.l   =0x{LO + 0x3000:08X},r2
        mov.w   r0,@r2
stop:   bra     stop
        nop
        .pool
"""


class Board:
    """The parts of a Machine the watch uses: the core and the chip's DMA mover."""

    def __init__(self):
        self.core = sh3.Core()
        self.ram = self.core.map(RAM, SIZE)
        self.core.write(RAM, sh.assemble(CODE, RAM).bytes)
        self.core.write(LO + 0x2000, sh.assemble("rts\nnop", LO + 0x2000).bytes)
        self.core.write(LO + 0x10, b"\x55")
        self.moved = []
        self.chip = types.SimpleNamespace(dma_move=lambda *transfer: self.moved.append(transfer))
        self.core.reset()
        self.core.regs.pc = RAM
        self.core.regs.r[15] = RAM + 0x8000

    def step(self, n):
        self.core.run(n)


NAMED = [("first page", LO, LO + 0x1000), ("one word", LO + 0x1010, LO + 0x1014), ("code page", LO + 0x2000, LO + 0x3000)]


class Watch(unittest.TestCase):
    def test_reads_writes_and_runs_count_by_page_and_by_named_range(self):
        b = Board()
        w = R.Watch(b, NAMED, LO, HI)
        b.step(20)
        got = w.take()
        self.assertEqual(got["pages"]["read"], {LO: 1})
        self.assertEqual(got["pages"]["written"], {LO + 0x1000: 1, LO + 0x3000: 1}, "0x00000055 and 0x0055 over zeros")
        self.assertEqual(got["pages"]["ran"], {LO + 0x2000: 4}, "rts and its delay slot")
        self.assertEqual(got["named"]["first page"], {"read": 1, "ran": 0, "written": 0})
        self.assertEqual(got["named"]["one word"], {"read": 0, "ran": 0, "written": 1})
        self.assertEqual(got["named"]["code page"], {"read": 0, "ran": 4, "written": 0})
        self.assertEqual(w.take(), {"pages": {"read": {}, "ran": {}, "written": {}},
                                    "named": {n: {"read": 0, "ran": 0, "written": 0} for n, _, _ in NAMED},
                                    "first": {}, "spots": {}}, "nothing new")

    def test_from_the_floor_on_the_first_byte_of_each_kind_and_in_spots_every_byte_written(self):
        b = Board()
        w = R.Watch(b, NAMED, LO, HI, floor=LO + 0x1011, spots=("one word", "code page"))
        b.step(20)
        w.set_phase("next")
        self.assertEqual(w.phases["bootloader"]["first"], {"written": LO + 0x1013, "ran": LO + 0x2000},
                         "the word's last byte, 0x55, the first written from the floor on; the read lies below it")
        self.assertEqual(w.phases["bootloader"]["spots"], {"one word": [LO + 0x1013], "code page": []})
        b.core.write(LO + 0x2010, b"\x01\x02")
        w.stop()
        self.assertEqual(w.phases["next"]["spots"], {"one word": [], "code page": [LO + 0x2010, LO + 0x2011]})
        rows = R.summary(w, LO + 0x2000)
        self.assertEqual(rows[0]["first_behind"], {"read": None, "ran": "0x0C012000", "written": "0x0C011013"})
        self.assertEqual(rows[1]["written_at"], {"one word": [], "code page": [["0x0C012010", "0x0C012012"]]})

    def test_phases_get_what_happened_in_them_and_dma_through_the_window_is_noted(self):
        b = Board()
        w = R.Watch(b, NAMED, LO, HI)
        b.step(4)                                  # the read and the write of the word
        w.set_phase("second")
        b.step(20)
        b.chip.dma_move(RAM, LO + 0x100, 4, 2, 4, 4)
        b.chip.dma_move(LO + 0x1000, 0x0C001000, 2, 1, 0, 2)
        b.chip.dma_move(RAM, RAM + 0x100, 4, 2, 4, 4)
        w.stop()
        self.assertEqual(list(w.phases), ["bootloader", "second"])
        self.assertEqual(w.phases["bootloader"]["named"]["one word"]["written"], 1)
        self.assertEqual(w.phases["bootloader"]["named"]["code page"]["ran"], 0)
        self.assertEqual(w.phases["second"]["named"]["code page"]["ran"], 4)
        self.assertEqual(w.dma, [("second", "written", LO + 0x100, LO + 0x108), ("second", "read", LO + 0x1000, LO + 0x1002)])
        self.assertEqual(len(b.moved), 3, "the board still moves every transfer")
        rows = R.summary(w, LO + 0x2000)
        self.assertEqual([r["phase"] for r in rows], ["bootloader", "second"])
        self.assertEqual(rows[1]["touched_behind"]["ran"], [["0x0C012000", "0x0C013000"]])
        self.assertEqual(rows[1]["touched_behind"]["written"], [["0x0C013000", "0x0C014000"]])
        self.assertEqual(rows[1]["ranges"]["first page"]["dma"], 1)
        self.assertEqual(R.exact(w, LO, LO + 0x1000), {"read": 1, "ran": 0, "written": 0, "dma": 1})

    def test_a_poisoned_range_is_flipped_and_a_write_of_the_old_value_shows(self):
        b = Board()
        b.core.write(LO + 0x1010, b"\x00\x00\x00\x55")   # what the code writes stands there already
        w = R.Watch(b, NAMED, LO, HI)
        b.step(4)
        self.assertEqual(w.take()["named"]["one word"]["written"], 0, "a plain run does not see the write")
        b = Board()
        b.core.write(LO + 0x1010, b"\x00\x00\x00\x55")
        R.flip(b, [(LO + 0x1010, LO + 0x1014)])
        self.assertEqual(b.core.read(LO + 0x1010, 4), b"\xff\xff\xff\xaa")
        w = R.Watch(b, NAMED, LO, HI)
        b.step(4)
        self.assertEqual(w.take()["named"]["one word"]["written"], 4, "the poisoned run does")


class Helpers(unittest.TestCase):
    def test_first_change_is_the_first_differing_byte_of_the_slice(self):
        old = bytes(0x20)
        for at in (0, 7, 8, 0x1F):
            new = bytearray(old)
            new[at] = 0x80
            new[0x1F] |= 1
            self.assertEqual(R.first_change(bytes(new), old, 0, 0x20), at)
            self.assertEqual(R.first_change(bytes(new), old, at + 1, 0x20), None if at == 0x1F else 0x1F)
        self.assertIsNone(R.first_change(old, old, 0, 0x20))
        self.assertEqual(R.byte_runs([3, 4, 5, 9]), [[3, 6], [9, 10]])

    def test_the_canary_is_every_words_address_xor_the_pattern(self):
        b = Board()
        R.canary(b, LO + 0x20, LO + 0x30)
        self.assertEqual(struct.unpack(">4I", b.core.read(LO + 0x20, 0x10)),
                         tuple(a ^ 0x5A5AA5A5 for a in range(LO + 0x20, LO + 0x30, 4)))
        self.assertEqual(b.core.read(LO + 0x30, 4), bytes(4), "only the range")

    def test_the_fingerprint_tells_writes_to_other_pages_apart_not_only_their_number(self):
        def machine(pages):
            log = lambda entries: types.SimpleNamespace(log=list(entries))
            return types.SimpleNamespace(screen_log=[], boot_ms=739.3, asserts=[], internal=log((0x10, p) for p in pages),
                                         card=log([]), lcd=types.SimpleNamespace(lines=lambda: ["", ""]))
        a, b = R.fingerprint(machine([1, 2])), R.fingerprint(machine([1, 3]))
        self.assertEqual(a["nand_writes"], b["nand_writes"])
        self.assertNotEqual(a, b)
        self.assertEqual(a, R.fingerprint(machine([1, 2])))

    def test_changed_counts_every_byte_of_a_range_that_starts_and_ends_inside_a_page(self):
        old = bytes(0x3000)
        new = bytearray(old)
        for at in (0x3AF, 0x3B0, 0xFFF, 0x1000, 0x13AF, 0x2001, 0x2FFF):
            new[at] = 1
        self.assertEqual(R.changed(bytes(new), old, 0x3B0, 0x2002), 5, "0x3B0, 0xFFF, 0x1000, 0x13AF and 0x2001")
        self.assertEqual(R.changed(bytes(new), old, 0, 0x3000), 7)
        self.assertEqual(R.changed(bytes(new), old, 0x1001, 0x13AF), 0)

    def test_page_runs_and_what_stays_untouched(self):
        self.assertEqual(R.page_runs([5, 3, 4, 9]), [(0x3000, 0x6000), (0x9000, 0xA000)])
        self.assertEqual(R.page_runs([3, 5], gap=1), [(0x3000, 0x6000)])
        self.assertEqual(R.untouched(0x100, 0x1000, [(0x200, 0x300), (0x0, 0x180), (0xF00, 0x2000)]),
                         [(0x180, 0x200), (0x300, 0xF00)])
        self.assertEqual(R.untouched(0x100, 0x200, []), [(0x100, 0x200)])

    def test_pointers_are_words_with_a_value_in_the_range_and_the_loads_that_take_them(self):
        code = sh.assemble("mov.l =0x0C1B0000,r1\nmov.l @r1,r0\nrts\nnop\n.pool", 0x0C080000).bytes
        payload = code + struct.pack(">II", 0x0C1B0004, 0x0C300000)
        found = R.pointers(payload, 0x0C080000, 0x0C1AA3B0, 0x0C280000)
        self.assertEqual([(p["value"], bool(p["loaded_by"])) for p in found], [(0x0C1B0000, True), (0x0C1B0004, False)])
        self.assertEqual(found[0]["loaded_by"], [0x0C080000])

    def test_two_runs_of_a_way_are_the_same_only_when_times_fingerprint_and_log_agree(self):
        a = {"os_entry_ms": 250.2, "main_ms": 739.3, "fingerprint": {"screens": 3}, "log": [{"phase": "x"}]}
        self.assertTrue(R.same_run(a, dict(a)))
        self.assertFalse(R.same_run(a, {**a, "main_ms": 739.4}))
        self.assertFalse(R.same_run(a, {**a, "fingerprint": {"screens": 4}}))


if __name__ == "__main__":
    unittest.main()
