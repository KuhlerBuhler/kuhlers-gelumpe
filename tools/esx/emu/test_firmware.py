# SPDX-License-Identifier: GPL-2.0-only
"""The firmware files and where their places sit (firmware.py). The first tests run on made-up files with code from
the assembler (tools/esx/patch/sh.py), no Korg data. The last ones look at the user's own files (ESX_FW_DIR), skipped
without them, a failure when ESX_EMU_REQUIRED=1."""

import os
import struct
import sys
import unittest
from pathlib import Path

import firmware as F

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "patch"))
import sh  # noqa: E402

FOLDER = os.environ.get("ESX_FW_DIR")
REQUIRED = os.environ.get("ESX_EMU_REQUIRED") == "1"

# A made-up bootloader: the copy routine at COPY (two copies to RAM and a clear, in the form of Korg's), the normal
# start at START (loads the OS to OS_BASE, jumps to OS_ENTRY) and a routine in flash at SRC that runs from RAM.
COPY, START, SRC, RAM = 0xA0001000, 0xA0001200, 0xA0004000, 0x0C001000
OS_BASE, OS_ENTRY = 0x0C080000, 0x0C081000
COPY_CODE = f"""
        mov.l   =0x{RAM:08X},r6
        mov.l   =0x{RAM + 0x400:08X},r4
        mov.l   =0x{SRC:08X},r5
        bra     c1
        nop
l1:     mov.b   @r5+,r2
        mov.b   r2,@r6
        add     #1,r6
c1:     cmp/hs  r4,r6
        bf      l1
        mov.l   =0x0C002000,r2
        mov.l   =0x0C003000,r6
        bra     c2
        mov     #0,r7
l2:     mov.b   r7,@r2
        add     #1,r2
c2:     cmp/hs  r6,r2
        bf      l2
        mov.l   =0x0C004000,r6
        mov.l   =0x0C004000,r4
        mov.l   =0x{SRC:08X},r5
        bra     c3
        nop
l3:     mov.b   @r5+,r2
        mov.b   r2,@r6
        add     #1,r6
c3:     cmp/hs  r4,r6
        bf      l3
        rts
        nop
        .pool
"""
START_CODE = f"""
        mov.l   =0x{OS_BASE:08X},r4
        mov.l   =0x0C008696,r2
        jsr     @r2
        nop
        tst     r0,r0
        bt      fail
        mov.l   =0x{OS_ENTRY:08X},r2
        jmp     @r2
        nop
fail:   bra     fail
        nop
        mov     #1,r3
        mov     #2,r3
        mov     #3,r3
        mov     #4,r3
        mov     #5,r3
        mov     #6,r3
        mov     #7,r3
        mov     #8,r3
        mov     #9,r3
        mov     #10,r3
        mov     #11,r3
        mov     #12,r3
        mov     #13,r3
        mov     #14,r3
        mov     #15,r3
        mov     #16,r3
        mov     #17,r3
        mov     #18,r3
        mov     #19,r3
        mov     #20,r3
        mov     #21,r3
        .pool
"""


def routine(n, length=40):
    """Made-up code that differs by `n`: a push, a call, a branch and a pc-relative load among plain words."""
    lines = ["sts.l pr,@-r15", "mov.l =0x0C0B1234,r1", "jsr @r1", "nop", "bra next", "nop", "next: bt next"]
    lines += [f"mov #{(n * 7 + i) % 100},r{i % 8}" for i in range(length)]
    return "\n".join(lines + ["rts", "nop", ".pool"])


def korg(kind, payload, version="01020000", model=F.MODEL_ESX1):
    """A file as Korg's look: header with the ESX-1's model, then the content; the 32-bit words add up to 0."""
    data = bytearray(b"KORG" + model.to_bytes(4, "big") + kind.ljust(4).encode() + version.encode() + bytes(12) + payload)
    data[28:32] = (-sum(struct.unpack(f">{len(data) // 4}I", data)) & 0xFFFFFFFF).to_bytes(4, "big")
    return bytes(data)


def place(payload, offset, code):
    payload[offset:offset + len(code)] = code


def signature(code, origin):
    """The signature of made-up code at its first halfword, wherever it is put."""
    return F.sign(sh.assemble(code, origin).bytes + bytes(F.WINDOW * 2), 0)


def made_up(bss_at=0x30000, ram_routine=True, copy_code=COPY_CODE):
    """(Firmware, sites) of a made-up build: the bootloader's copies, its start, a routine copied to RAM, an OS place."""
    bfs, bss = bytearray(0x10000), bytearray(0x40000)
    place(bfs, COPY - F.FLASH, sh.assemble(copy_code, COPY).bytes)
    place(bfs, START - F.FLASH, sh.assemble(START_CODE, START).bytes)
    if ram_routine:
        place(bfs, SRC - F.FLASH + 0x100, sh.assemble(routine(1), RAM + 0x100).bytes)
    place(bss, bss_at, sh.assemble(routine(2), OS_BASE + bss_at).bytes)
    fw = F.Firmware.from_bytes(korg("BFS", bytes(bfs), "01010000"), korg("BSS", bytes(bss)))
    sites = (F.Site("copies", "bfs", COPY, F.sign(fw.bfs.payload, COPY - F.FLASH), reads=(("copies", 0, "copies"),)),
             F.Site("os_start", "bfs", START, F.sign(fw.bfs.payload, START - F.FLASH),
                    reads=(("os_base", 0, "literal"), ("os_entry", 0xC, "literal"))),
             F.Site("ram", "bfs", RAM + 0x100, signature(routine(1), RAM + 0x100)),
             F.Site("os", "bss", OS_BASE + 0x30000, signature(routine(2), OS_BASE + 0x30000), entry=4,
                    reads=(("pointer", 2, "literal"),)))
    return fw, sites


class Signatures(unittest.TestCase):
    def test_branch_targets_and_pc_relative_offsets_do_not_count(self):
        code = sh.assemble("bra a\nnop\nbsr a\nnop\nbt a\nbf a\nbt/s a\nnop\nbf/s a\nnop\nmov.w @(4,pc),r1\nmov.l @(8,pc),r2\n"
                           "mova @(12,pc),r0\na: nop", 0x1000).bytes
        moved = sh.assemble("bra a\nnop\nbsr a\nnop\nbt a\nbf a\nbt/s a\nnop\nbf/s a\nnop\nmov.w @(40,pc),r1\nmov.l @(80,pc),r2\n"
                            "mova @(120,pc),r0\nnop\nnop\nnop\na: nop", 0x1000).bytes
        self.assertEqual([F.mask_word(w) for w in F.halfwords(code)][:13], [F.mask_word(w) for w in F.halfwords(moved)][:13])
        self.assertNotEqual(F.halfwords(code)[:13], F.halfwords(moved)[:13], "the words themselves differ")

    def test_registers_immediates_and_other_offsets_count(self):
        pairs = (("mov.l @(4,pc),r1", "mov.l @(4,pc),r2"), ("mov.w @(4,pc),r1", "mov.w @(4,pc),r3"),
                 ("add #1,r1", "add #2,r1"), ("mov.l @(4,r1),r2", "mov.l @(8,r1),r2"), ("mov #1,r0", "mov #2,r0"),
                 ("cmp/eq #1,r0", "cmp/eq #2,r0"), ("mov.b @(1,r1),r0", "mov.b @(2,r1),r0"))
        for a, b in pairs:
            (x,), (y,) = F.halfwords(sh.assemble(a, 0).bytes), F.halfwords(sh.assemble(b, 0).bytes)
            self.assertNotEqual(F.mask_word(x), F.mask_word(y), f"{a} / {b}")

    def test_the_signature_does_not_depend_on_where_the_code_sits(self):
        a, b = bytearray(0x400), bytearray(0x400)
        place(a, 0x40, sh.assemble(routine(3), 0x0C000040).bytes)
        place(b, 0x1A2, sh.assemble(routine(3), 0x0C0001A2).bytes)
        self.assertEqual(F.sign(bytes(a), 0x40), F.sign(bytes(b), 0x1A2))
        self.assertEqual(F.search(bytes(b), {F.sign(bytes(a), 0x40)}), {F.sign(bytes(a), 0x40): [0x1A2]})


class Lookup(unittest.TestCase):
    def test_places_in_flash_in_the_copies_to_ram_and_in_the_os_are_found_and_read(self):
        fw, sites = made_up()
        p = F.identify(fw, sites, ("copies", "os_start", "ram", "os"))
        self.assertEqual((p.moved, p.missing, p.build), ((), (), "1.01/1.02/-"))
        self.assertEqual(p.copies, ((RAM, RAM + 0x400, SRC),), "the clear and the empty copy are no copies")
        self.assertEqual(p.sites, {"copies": COPY, "os_start": START, "ram": RAM + 0x100, "os": OS_BASE + 0x30004})
        self.assertEqual(p.values, {"os_base": OS_BASE, "os_entry": OS_ENTRY, "pointer": 0x0C0B1234})
        self.assertEqual(p.checks["ram"], (RAM + 0x100, sites[2].sig), "a RAM place is checked where it runs")

    def test_a_place_that_moved_is_found_and_said_to_have_moved(self):
        fw, sites = made_up(bss_at=0x31002)
        p = F.identify(fw, sites, ("copies", "os_start", "os"))
        self.assertEqual((p.sites["os"], p.moved), (OS_BASE + 0x31006, ("os",)))

    def test_a_missing_required_place_is_refused_by_name_and_an_optional_one_reported(self):
        fw, sites = made_up(ram_routine=False)
        with self.assertRaisesRegex(F.ProfileError, "keine ESX-1-Firmware, die der Emulator kennt: ram fehlt"):
            F.identify(fw, sites, ("copies", "os_start", "ram"))
        p = F.identify(fw, sites, ("copies", "os_start"))
        self.assertEqual((p.missing, sorted(p.sites)), (("ram",), ["copies", "os", "os_start"]))
        with self.assertRaisesRegex(F.ProfileError, "ram fehlt in dieser Firmware"):
            p.site("ram")

    def test_a_place_that_sits_twice_is_refused(self):
        fw, sites = made_up(bss_at=0x31000)
        bss = bytearray(fw.bss.payload)
        place(bss, 0x38000, bss[0x31000:0x31100])
        fw = F.Firmware.from_bytes(korg("BFS", fw.bfs.payload), korg("BSS", bytes(bss)))
        with self.assertRaisesRegex(F.ProfileError, "os ist mehrfach da"):
            F.identify(fw, sites, ("copies", "os_start", "os"))

    def test_without_the_copy_table_ram_and_os_places_cannot_be_found(self):
        fw, sites = made_up()
        broken = COPY_CODE.replace("add     #1,r6\nc1:", "add     #2,r6\nc1:")
        other, _ = made_up(copy_code=broken)
        bad = (F.Site("copies", "bfs", COPY, F.sign(other.bfs.payload, COPY - F.FLASH), reads=(("copies", 0, "copies"),)),) + sites[1:]
        with self.assertRaisesRegex(F.ProfileError, "copies: Die Kopierschleife des Bootloaders hat bei 0xa0001000"):
            F.identify(other, bad, ("copies",))

    def test_a_code_place_is_intact_while_its_window_is_unchanged(self):
        fw, sites = made_up()
        p = F.identify(fw, sites, ())
        ram = bytearray(0x200)
        ram[0x100:0x200] = fw.bfs.payload[SRC - F.FLASH + 0x100:SRC - F.FLASH + 0x200]
        read = lambda at, n: bytes(ram[at - RAM:at - RAM + n])
        self.assertTrue(p.intact("ram", read))
        ram[0x13E] ^= 1
        self.assertFalse(p.intact("ram", read))


# The three places of the patch system, made up here: nothing but the loads and the number sit where the reads of
# firmware.SITES look (bss_clear: four literals at 0x0, 0x2, 0x10 and 0x12; kernel_pool: literals at 0x16 and 0x22, a
# number at 0x24; key_init: a literal at 0xE with a call behind it), among other code. OS_DATA holds the two words the
# pool's place reads.
CLEAR, POOL, KEYS, OS_DATA = 0x0C081000, 0x0C081100, 0x0C081200, 0x0C081400
CLEAR_CODE = """
        mov.l   =0x0C0E2000,r1
        mov.l   =0x0C140000,r3
        mov     #0,r0
        mov     #9,r7
        add     #2,r7
        nop
        mov     r7,r8
        nop
        mov.l   =0x0C140400,r4
        mov.l   =0x0C150000,r5
        rts
        nop
        .pool
"""
POOL_CODE = f"""
        sts.l   pr,@-r15
        mov     #3,r1
        mov     #5,r2
        add     r1,r2
        nop
        nop
        mov.l   =0x0C0B5678,r3
        jsr     @r3
        nop
        mov     #7,r4
        nop
        mov.l   =0x{OS_DATA:08X},r8
        mov.l   @r8,r9
        nop
        nop
        nop
        nop
        mov.l   =0x{OS_DATA + 0x10:08X},r11
        mov     #40,r0
        mov.l   @(r0,r11),r12
        lds.l   @r15+,pr
        rts
        nop
        .pool
"""
KEYS_CODE = """
        sts.l   pr,@-r15
        mov     #1,r4
        mov.l   =0x0C0B1000,r1
        jsr     @r1
        nop
        mov     #2,r4
        nop
        mov.l   =0x0C0B2000,r6
        jsr     @r6
        nop
        lds.l   @r15+,pr
        rts
        nop
        .pool
"""


def made_up_os():
    """(Firmware, sites) of a made-up build whose OS has the three places of the patch system, found through the
    bootloader's start as made_up's are."""
    bfs, bss = bytearray(0x10000), bytearray(0x2000)
    place(bfs, COPY - F.FLASH, sh.assemble(COPY_CODE, COPY).bytes)
    place(bfs, START - F.FLASH, sh.assemble(START_CODE, START).bytes)
    for at, code in ((CLEAR, CLEAR_CODE), (POOL, POOL_CODE), (KEYS, KEYS_CODE)):
        place(bss, at - OS_BASE, sh.assemble(code, at).bytes)
    struct.pack_into(">I", bss, OS_DATA - OS_BASE, 0x0C150000)
    struct.pack_into(">I", bss, OS_DATA + 0x10 + 40 - OS_BASE, 0x24000)
    fw = F.Firmware.from_bytes(korg("BFS", bytes(bfs), "01010000"), korg("BSS", bytes(bss)))
    sites = (F.Site("copies", "bfs", COPY, F.sign(fw.bfs.payload, COPY - F.FLASH), reads=(("copies", 0, "copies"),)),
             F.Site("os_start", "bfs", START, F.sign(fw.bfs.payload, START - F.FLASH),
                    reads=(("os_base", 0, "literal"), ("os_entry", 0xC, "literal"))))
    sites += tuple(F.Site(s.name, "bss", at, F.sign(fw.bss.payload, at - OS_BASE), s.entry, s.reads)
                   for s, at in zip(F.SITES[-3:], (CLEAR, POOL, KEYS)))
    return fw, sites


class PatchPlaces(unittest.TestCase):
    def test_the_os_ram_and_the_key_init_come_out_of_the_code(self):
        fw, sites = made_up_os()
        self.assertEqual([s.name for s in sites[2:]], ["bss_clear", "kernel_pool", "key_init"])
        p = F.identify(fw, sites, ("copies", "os_start", "bss_clear", "kernel_pool", "key_init"))
        self.assertEqual((p.site("bss_clear"), p.site("kernel_pool"), p.site("key_init")), (CLEAR, POOL + 0x16, KEYS + 0xE))
        word = p.value("key_init_word")
        self.assertEqual(F.os_ram(fw, p), {"bss": ((0x0C0E2000, 0x0C140000), (0x0C140400, 0x0C150000)),
                                           "pool": (0x0C150000, 0x0C174000),
                                           "key_init": {"word": word, "target": 0x0C0B2000}})
        self.assertTrue(KEYS < word < KEYS + 0x40 and word % 4 == 0, "the pool word behind the code")
        self.assertEqual(F.os_word(fw, p, word), 0x0C0B2000, "the pool word holds the key init")
        self.assertEqual(p.value("pool_size_field"), 40)

    def test_a_read_of_the_wrong_kind_of_instruction_is_refused(self):
        code = sh.assemble("nop\nmov #-3,r1\nmov.l =0x0C0B2000,r2\nrts\nnop\n.pool", 0x0C080000).bytes
        self.assertEqual(F.read_value(code, 2, 0x0C080002, "imm"), -3)
        with self.assertRaisesRegex(F.ProfileError, "setzt keine Zahl"):
            F.read_value(code, 0, 0x0C080000, "imm")
        with self.assertRaisesRegex(F.ProfileError, "kein pc-relativer Ladebefehl"):
            F.read_value(code, 0, 0x0C080000, "pool")
        self.assertEqual(F.read_value(code, 4, 0x0C080004, "literal"), 0x0C0B2000)

    def test_a_build_without_the_places_still_has_a_profile_and_says_what_is_missing(self):
        fw, sites = made_up()
        p = F.identify(fw, sites, ())
        with self.assertRaisesRegex(F.ProfileError, "bss_start fehlt in dieser Firmware"):
            F.os_ram(fw, p)


class Files(unittest.TestCase):
    def test_a_file_that_is_not_korgs_or_not_whole_is_refused_in_german(self):
        good = korg("BSS", bytes(64))
        with self.assertRaisesRegex(F.FirmwareError, "ist keine Systemdatei von Korg"):
            F.read_part(b"KORX" + good[4:], "BSS")
        with self.assertRaisesRegex(F.FirmwareError, "ist eine BSS-Datei, keine BFS-Datei"):
            F.read_part(good, "BFS")
        with self.assertRaisesRegex(F.FirmwareError, "ergeben nicht 0, die Datei ist beschädigt"):
            F.read_part(good[:-1] + b"\x01", "BSS")
        with self.assertRaisesRegex(F.FirmwareError, "keine Firmware der ESX-1"):
            F.Firmware.from_bytes(korg("BFS", bytes(64), model=0x72), good)

    def test_an_empty_folder_name_is_refused_not_taken_as_the_current_folder(self):
        for empty in ("", " ", None):
            with self.subTest(folder=empty), self.assertRaisesRegex(F.FirmwareError, "Kein Ordner mit der Firmware angegeben"):
                F.Firmware.find(empty)

    def test_the_os_and_the_dsp_program_lie_in_the_nand_as_the_bootloader_reads_them(self):
        fw = F.Firmware.from_bytes(korg("BFS", bytes(64)), korg("BSS", bytes(0x200000 - 32)), korg("BDS", bytes(0xF0000 - 32)))
        self.assertEqual(fw.os_sectors()[-32:], fw.bss.header, "the OS's header behind its content")
        self.assertEqual(fw.dsp_sectors()[:32], fw.bds.header, "the DSP file as it is")
        self.assertEqual(fw.versions(), {"bootloader": "1.02", "os": "1.02", "dsp": "1.02"})


class OwnFiles(unittest.TestCase):
    def firmware(self):
        if not FOLDER:
            if REQUIRED:
                self.fail("ESX_EMU_REQUIRED=1 but no ESX_FW_DIR")
            self.skipTest("no ESX_FW_DIR")
        return F.Firmware.find(FOLDER)

    def test_every_place_sits_once_where_it_usually_is(self):
        fw = self.firmware()
        p = F.identify(fw)
        self.assertEqual((p.moved, p.missing, p.build), ((), (), "1.01/1.02/1.02"))
        for part in ("bfs", "bss"):
            mine = [s for s in F.SITES if s.part == part]
            hits = F.search(getattr(fw, part).payload, {s.sig for s in mine})
            for s in mine:
                with self.subTest(site=s.name):
                    usual = F.offset_of(part, s.at, len(getattr(fw, part).payload), p.copies, p.os_base)
                    self.assertEqual(hits.get(s.sig), [usual], "found once, at its usual place")
        self.assertEqual(
            (p.after_mode, p.site("ecc_page"), p.site("word_sum"), p.site("dsp_halt"), p.site("recovery"), p.main_loop),
            (0xA000218C, 0x0C0010EC, 0x0C0080B2, 0x0C0881C4, 0x0C0C719E, 0x0C0CBCEA))
        self.assertEqual((p.os_base, p.value("os_entry"), p.global_defaults, p.rotary_table),
                         (0x0C080000, 0x0C081000, 0x0C0DADAC, 0x0C0E046A))
        self.assertIn((0x0C000004, 0x0C009E38, 0xA0002684), p.copies, "the bootloader's code in RAM")

    def test_the_os_ram_and_the_start_hook_are_read_out_of_the_os(self):
        fw = self.firmware()
        p = F.identify(fw)
        self.assertEqual((p.site("bss_clear"), p.site("kernel_pool"), p.site("key_init")), (0x0C0CC4EC, 0x0C0CC902, 0x0C0CB60E))
        self.assertEqual(F.os_ram(fw, p), {"bss": ((0x0C0ED9F0, 0x0C179B74), (0x0C179B74, 0x0C17A3AF)),
                                           "pool": (0x0C17A3B0, 0x0C1AA3B0),
                                           "key_init": {"word": 0x0C0CB69C, "target": 0x0C0CA89A}})

    def test_a_build_with_one_place_changed_is_refused_with_its_name(self):
        fw = self.firmware()
        bss = bytearray(fw.bss.payload)
        main = next(s for s in F.SITES if s.name == "main_loop")
        bss[main.at - 0x0C080000 + 0x9] ^= 0x01         # its jsr @r2 becomes lds r2,mach (in memory only)
        changed = F.Firmware(fw.bfs, F.Part(None, "BSS", fw.bss.model, fw.bss.version, fw.bss.header, bytes(bss)))
        with self.assertRaisesRegex(F.ProfileError, "keine ESX-1-Firmware, die der Emulator kennt: main_loop fehlt"):
            F.identify(changed)


if __name__ == "__main__":
    unittest.main()
