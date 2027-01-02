# SPDX-License-Identifier: GPL-2.0-only
"""Checks of the blue's long samples patch on a synthetic DSP stream and its checked-in manifest."""
import hashlib
import json
from pathlib import Path
import unittest
from unittest.mock import patch

from tools.patch import blue_long_samples as long
from tools.patch import blue_resampling_dsp as rec
from tools.patch import user_samples as us

ROOT = Path(__file__).resolve().parents[2]
MANIFEST = ROOT / 'data/patches/blue-long-samples-synth.json'


class BlueLongSamplesTests(unittest.TestCase):
    def setUp(self):
        self.raw = bytearray(b'\xFF' * 0x200100)
        first = rec.boot_header(1, 0xFFA00000, 0x8000) + bytes(0x8000)
        rest = rec.STREAM_LEN - len(first) - 32
        stream = first + rec.boot_header(1, 0x00100000, rest) + bytes(rest) + rec.boot_header(0x8001, 0xFFA00000)
        start = rec.file_offset(rec.STREAM)
        self.raw[start:start + len(stream)] = stream
        self.sites = {a: (n, hashlib.sha256(bytes(n)).hexdigest(), text, note) for a, (n, _, text, note) in long.SITES.items()}
        self.code = {a: b'\x11' * n for a, (n, *_) in long.SITES.items()}

    def build(self, raw=None, code=None):
        with patch.object(long, 'SITES', self.sites):
            return long.build_patch(self.raw if raw is None else raw, self.code if code is None else code)

    def test_every_site_is_replaced_in_place(self):
        first = rec.file_offset(rec.STREAM) + 16 - 0xFFA00000
        self.assertEqual([(c['file'], len(c['bytes']) // 2) for c in self.build()['changes']],
                         [(first + a, n) for a, (n, *_) in long.SITES.items()])

    def test_other_instructions_and_lengths_are_rejected(self):
        for address in long.SITES:
            with self.subTest(address=hex(address)):
                raw = bytearray(self.raw)
                raw[rec.file_offset(rec.STREAM) + 16 + address - 0xFFA00000] = 1
                with self.assertRaisesRegex(ValueError, f'{address:#x}'):
                    self.build(raw)
                with self.assertRaisesRegex(ValueError, f'{address:#x}'):
                    self.build(code={**self.code, address: b'\x11'})

    def test_checked_in_manifest_tracks_its_sources(self):
        manifest = json.loads(MANIFEST.read_text())
        for path in long.SOURCES:
            self.assertEqual(manifest['sources'][path], hashlib.sha256((ROOT / path).read_bytes()).hexdigest(), path)
        self.assertEqual([(len(c['bytes']) // 2, c['expect']) for c in manifest['changes']],
                         [(n, expect) for n, expect, *_ in long.SITES.values()])

    def test_a_voice_cannot_step_past_the_phase(self):
        # the largest step is key 128 of the lowest pitch word: a place below VOICE_MAX plus one step stays in 32 bits
        largest = 2 * 2 ** (128 / 12)
        self.assertLess((us.VOICE_MAX + largest) * 4096, 1 << 32)

if __name__ == '__main__':
    unittest.main()
