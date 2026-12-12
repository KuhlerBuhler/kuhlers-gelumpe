# SPDX-License-Identifier: GPL-2.0-only
"""The kill switch's builder (kill_switch.py) on a made-up .BSS that has the OS 1.02's places and nothing else of it, its
code on the SH-3 core, and with the own firmware (ESX_FW_DIR) a fresh build against data/patches/kill-switch-esx.json."""

import json
import os
import struct
import sys
import unittest
from pathlib import Path

import kill_switch as K

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "emu"))
import native  # noqa: E402

ROOT = Path(__file__).resolve().parents[3]
FOLDER = os.environ.get("ESX_FW_DIR")
REQUIRED = os.environ.get("ESX_EMU_REQUIRED") == "1"
REST_POOL = 0x0C0CA940            # where the made-up key init keeps the address of its table


def made_up(changes=()):
    """A .BSS of 2 MiB with the places the builder looks at: the load of the pool word into r2 and the jsr behind it,
    the pool word with the key init, the key init's load of its table. `changes` are (address, bytes) on top."""
    content = bytearray(K.SIZE - K.HEADER)
    put = lambda addr, data: content.__setitem__(slice(addr - K.BASE, addr - K.BASE + len(data)), data)
    disp = lambda load, word: (word - ((load + 4) & ~3)) // 4
    put(K.KEY_INIT_LOAD, struct.pack(">HHH", 0xD200 | disp(K.KEY_INIT_LOAD, K.KEY_INIT_WORD), K.JSR_R2, 0x0009))
    put(K.KEY_INIT_WORD, struct.pack(">I", K.KEY_INIT))
    put(K.KEY_REST_LOAD, struct.pack(">H", 0xD600 | disp(K.KEY_REST_LOAD, REST_POOL)))
    put(REST_POOL, struct.pack(">I", K.KEY_REST))
    for addr, data in changes:
        put(addr, data)
    head = b"KORG" + struct.pack(">I", 0x71) + b"BSS 01020000" + bytes(12)
    data = bytearray(head + content)
    total = sum(struct.unpack(f">{len(data) // 4}I", data)) & 0xFFFFFFFF
    data[-4:] = ((-total + int.from_bytes(data[-4:], "big")) & 0xFFFFFFFF).to_bytes(4, "big")
    return bytes(data)


class Build(unittest.TestCase):
    def test_the_patch_hooks_the_key_init_and_keeps_its_word_in_the_free_run(self):
        patch = K.build_patch(made_up())
        self.assertEqual((patch["id"], patch["builds"]), ("kill-switch", ["esx"]))
        code, pool = patch["changes"]
        self.assertEqual(code["file"], K.CODE_AT - K.BASE + K.HEADER)
        self.assertEqual(pool, {"file": K.KEY_INIT_WORD - K.BASE + K.HEADER, "bytes": f"{K.CODE_AT:08x}",
                                "expect": K.sha(struct.pack(">I", K.KEY_INIT)), "note": pool["note"]})
        self.assertLessEqual(K.CODE_AT + len(code["bytes"]) // 2, K.KILL_WORD, "the code leaves the kill word alone")
        self.assertTrue(K.FREE_RUN[0] <= K.CODE_AT and K.CODE_END <= K.FREE_RUN[1])
        self.assertEqual(patch["hooks"], [{"site": "0x0C0CB69C", "kind": "literal", "chain": "start", "position": "after",
                                           "swallow": False, "note": patch["hooks"][0]["note"]}])
        self.assertEqual([s["file"] for s in patch["startPhase"]], [pool["file"], code["file"]])
        self.assertEqual(patch["ram"], [{"at": "0x0C1AA43C", "length": 4, "what": patch["ram"][0]["what"],
                                         "source": "tools/esx/patch/kill_switch.py:KILL_WORD"}])

    def test_a_base_without_the_places_is_refused_by_what_differs(self):
        cases = (
            ([(K.KEY_INIT_WORD, struct.pack(">I", 0x0C0CA8A0))], "does not hold the key init"),
            ([(K.KEY_INIT_LOAD + 0x40, struct.pack(">H", 0xD100 | ((K.KEY_INIT_WORD - ((K.KEY_INIT_LOAD + 0x44) & ~3)) // 4)))],
             "is loaded at"),
            ([(K.KEY_INIT_LOAD + 2, struct.pack(">H", 0x430B))], "no jsr @r2"),
            ([(0x0C0D0000, struct.pack(">I", K.KEY_INIT_WORD))], "a word of the OS names the pool word"),
            ([(REST_POOL, struct.pack(">I", K.KEY_REST + 0x10))], "does not keep its rest state"),
            ([(K.KILL_WORD, struct.pack(">I", K.ARMED))], "holds ARMED"),
        )
        for changes, reason in cases:
            with self.subTest(reason=reason), self.assertRaisesRegex(SystemExit, reason):
                K.build_patch(made_up(changes))
        older = bytearray(made_up())
        older[15] = ord("1")
        with self.assertRaises(SystemExit):
            K.build_patch(bytes(older))

    def test_a_later_patch_gets_the_share_and_the_test_of_the_kill_word(self):
        self.assertEqual(K.kill_share("tools/esx/patch/x.py:KILL"),
                         {"at": "0x0C1AA43C", "length": 4, "what": K.kill_share("x:y")["what"],
                          "source": "tools/esx/patch/x.py:KILL", "with": "kill-switch"})
        text = K.kill_test("orig")
        self.assertIn("cmp/eq", text)
        self.assertIn("bf      orig", text)
        K.sh.assemble(text + "\norig: rts\nnop\n.pool", K.CODE_AT)


@unittest.skipUnless(native.compiler(), "no C compiler for the SH-3 core")
class OnTheCore(unittest.TestCase):
    """ks_init on the SH-3 core, with a key init that returns at once and the rest state of row 9 set by the test."""

    def run_init(self, rest):
        import sh3
        core = sh3.Core()
        core.map(0x0C000000, 0x300000)
        code, symbols = K.build_code()
        core.write(K.CODE_AT, code)
        core.write(K.KEY_INIT, K.sh.assemble("rts\nnop", K.KEY_INIT).bytes)
        core.write(K.KEY_REST + K.KILL_KEY[0], bytes([rest]))
        core.write32(K.KILL_WORD, 0x12345678)
        back = 0x0C001000
        core.write(back, K.sh.assemble("nop\nnop", back).bytes)
        core.reset()
        core.regs.pc, core.regs.pr, core.regs.r[15] = symbols["ks_init"], back, 0x0C002000
        core.add_exit(back)
        self.assertEqual(core.run(200), sh3.STOP_EXIT)
        return core.read32(K.KILL_WORD), core.regs.r[15]

    def test_released_the_word_is_armed_and_held_it_is_0(self):
        self.assertEqual(self.run_init(0x9F), (K.ARMED, 0x0C002000), "nothing held, the stack as it was")
        self.assertEqual(self.run_init(0x9F & ~0x08), (0, 0x0C002000), "STOP/CANCEL held: column 3 reads 0")
        self.assertEqual(self.run_init(0x9F & ~0x04), (K.ARMED, 0x0C002000), "PLAY held does not stop the patches")


class OwnFirmware(unittest.TestCase):
    def test_a_fresh_build_from_the_own_bss_is_the_committed_patch(self):
        if not FOLDER:
            if REQUIRED:
                self.fail("ESX_EMU_REQUIRED=1 but no ESX_FW_DIR")
            self.skipTest("no ESX_FW_DIR")
        bss = next(p for p in Path(FOLDER).iterdir() if p.suffix.upper() == ".BSS")
        committed = json.loads((ROOT / "data" / "patches" / "kill-switch-esx.json").read_text(encoding="utf-8"))
        self.assertEqual(K.build_patch(bss.read_bytes()), committed)


if __name__ == "__main__":
    unittest.main()
