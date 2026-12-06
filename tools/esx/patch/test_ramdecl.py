# SPDX-License-Identifier: GPL-2.0-only
"""The RAM entries a builder of the ESX-1 writes: exactly the shape src/ramspans.mjs reads. No firmware needed.

    python -m unittest test_ramdecl          (from tools/esx/patch)
"""
import json
import unittest

import ramdecl


class Entries(unittest.TestCase):
    def test_an_area_is_at_length_what_and_source(self):
        self.assertEqual(ramdecl.area(0x0C1AA400, 8, "w", "tools/esx/patch/x.py:W"),
                         {"at": "0x0C1AA400", "length": 8, "what": "w", "source": "tools/esx/patch/x.py:W"})

    def test_the_address_is_eight_hex_digits_in_capitals_after_a_small_x(self):
        self.assertEqual(ramdecl.area(0x1000, 4, "w", "x:W")["at"], "0x00001000")
        self.assertEqual(ramdecl.area(0x0C27FFD8, 4, "w", "x:W")["at"], "0x0C27FFD8")

    def test_a_share_adds_the_owner_as_with(self):
        self.assertEqual(ramdecl.share(0x0C1AA404, 4, "kill-switch", "word", "tools/esx/patch/x.py:KILL"),
                         {"at": "0x0C1AA404", "length": 4, "what": "word", "source": "tools/esx/patch/x.py:KILL",
                          "with": "kill-switch"})

    def test_the_keys_come_in_the_order_the_patch_files_keep(self):
        entry = ramdecl.share(0x0C1AA404, 4, "a", "word", "x:W")
        self.assertEqual(list(entry), ["at", "length", "what", "source", "with"])
        self.assertEqual(json.dumps(entry), '{"at": "0x0C1AA404", "length": 4, "what": "word", "source": "x:W", "with": "a"}')


if __name__ == "__main__":
    unittest.main()
