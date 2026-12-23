# SPDX-License-Identifier: GPL-2.0-only
"""Boot-stream safety checks for the blue resampling DSP patch, on synthetic streams."""
import hashlib
import json
from pathlib import Path
import re
import struct
import unittest
from unittest.mock import patch

from tools.dsp import dsp_extract
from tools.patch import blue_resampling_dsp as rec
from tools.patch import recording_dsp as red
from tools.patch import recording_reader
from tools.patch import script_hooks
from tools.patch import user_samples as us

ROOT = Path(__file__).resolve().parents[2]

MANIFEST = ROOT / 'data/patches/blue-resampling-dsp-synth.json'


class BlueResamplingDspTests(unittest.TestCase):
    def setUp(self):
        self.raw = bytearray(b'\xFF' * 0x200100)
        first = rec.boot_header(1, 0xFFA00000, 0x2000) + bytes(0x2000)
        heaps = rec.boot_header(1, rec.HEAP_TABLE, 60) + bytes(60)
        remaining = rec.STREAM_LEN - len(first) - len(heaps) - 32
        stream = first + heaps + rec.boot_header(1, 0x00100000, remaining) + bytes(remaining) + rec.boot_header(0x8001, 0xFFA00000)
        start = rec.file_offset(rec.STREAM)
        self.raw[start:start + len(stream)] = stream
        struct.pack_into('<I', self.raw, rec.file_offset(rec.LENGTH_WORD), len(stream))
        self.hashes = {a: hashlib.sha256(bytes(10)).hexdigest() for a in rec.HOOK_HASHES}
        self.program = {'code': bytes(rec.PROGRAM_SIZE), 'hooks': [(a, b'\x11' * 10) for a in rec.HOOK_HASHES]}

    def build(self, raw=None, program=None):
        with patch.object(rec, 'HOOK_HASHES', self.hashes):
            return rec.build_patch(self.raw if raw is None else raw, self.program if program is None else program)

    def test_stream_loads_the_own_block_before_the_same_final_entry(self):
        manifest = self.build()
        out = bytearray(self.raw)
        for change in manifest['changes']:
            data, offset = bytes.fromhex(change['bytes']), change['file']
            self.assertEqual(change['expect'], hashlib.sha256(out[offset:offset + len(data)]).hexdigest())
            out[offset:offset + len(data)] = data
        length = struct.unpack_from('<I', out, rec.file_offset(rec.LENGTH_WORD))[0]
        blocks = list(dsp_extract.parse(out, start=rec.STREAM, length=length))
        self.assertEqual((blocks[-2][3], blocks[-2][4], blocks[-2][6]), (rec.CODE, rec.PROGRAM_SIZE, self.program['code']))
        self.assertEqual((blocks[-1][2], blocks[-1][3], blocks[-1][4]), (0x8001, 0xFFA00000, 0))
        self.assertEqual(manifest['builds'], ['synth'])
        self.assertLessEqual(rec.FINAL_HEADER + 32 + rec.PROGRAM_SIZE, rec.RESERVE_END)

    def test_occupied_append_area_and_different_upload_length_are_rejected(self):
        for address, value in [(rec.FINAL_HEADER + 16, 0), (rec.LENGTH_WORD, 0)]:
            with self.subTest(address=hex(address)):
                raw = bytearray(self.raw)
                raw[rec.file_offset(address)] = value
                with self.assertRaises(ValueError):
                    self.build(raw)

    def test_changed_instructions_are_rejected(self):
        raw = bytearray(self.raw)
        raw[rec.payload_offset(list(dsp_extract.parse(raw, start=rec.STREAM, length=rec.STREAM_LEN)), 0xFFA0185A)] = 1
        with self.assertRaisesRegex(ValueError, 'instructions'):
            self.build(raw)

    def test_a_dsp_block_or_heap_cannot_overlap_the_program(self):
        raw = bytearray(self.raw)
        start = rec.file_offset(rec.STREAM) + 16 + 0x2000
        raw[start:start + 16] = rec.boot_header(1, rec.CODE - 4, 60)
        with self.assertRaisesRegex(ValueError, 'already uses'):
            self.build(raw)
        raw = bytearray(self.raw)
        struct.pack_into("<III", raw, rec.payload_offset(list(dsp_extract.parse(raw, start=rec.STREAM, length=rec.STREAM_LEN)), rec.HEAP_TABLE), rec.CODE - 4, rec.PROGRAM_SIZE + 4, 0)
        with self.assertRaisesRegex(ValueError, 'heap'):
            self.build(raw)

    def test_checked_in_manifest_tracks_its_sources_and_control_line(self):
        manifest = json.loads(MANIFEST.read_text())
        for path in rec.SOURCES:
            self.assertEqual(manifest['sources'][path], hashlib.sha256((ROOT / path).read_bytes()).hexdigest(), path)
        code = bytes.fromhex(next(c['bytes'] for c in manifest['changes'] if c['note'].startswith('own')))[:rec.PROGRAM_SIZE]
        line = code[rec.STATE - rec.CODE:]
        self.assertEqual(len(line), 32)                     # one cache line, the ARM writes it whole
        self.assertEqual(struct.unpack_from('<I', line, rec.MAGIC_ADDRESS - rec.STATE)[0], rec.MAGIC)
        self.assertEqual(struct.unpack_from('<II', line, rec.POS - rec.STATE), (0, 0))    # no take before the ARM starts one
        self.assertEqual(struct.unpack_from('<I', line, rec.RECORD_MAGIC_ADDRESS - rec.STATE)[0], rec.RECORD_MAGIC)

    def test_resampling_and_recording_share_the_line_without_a_word_in_common(self):
        self.assertEqual(rec.RECORD_MAGIC, red.MAGIC)
        resampling = {rec.MAGIC_ADDRESS, rec.POS, rec.END}
        # what the recording's reader writes: the four words at STATE at its start, the enable word at its end (recording_reader.s)
        written = {rec.STATE + 4 * i for i in range(4)}
        self.assertIn(rec.RECORD_ENABLE, written)
        self.assertFalse((written | {rec.RECORD_MAGIC_ADDRESS}) & resampling)
        text = recording_reader.source('synth')
        equ = {m.group(1): int(m.group(2), 16) for m in re.finditer(r'^\.equ (RR_\w+), (0x[0-9a-f]+)', text, re.M)}
        self.assertEqual((equ['RR_TAP_STATE'], equ['RR_CAPTURE'], equ['RR_ENABLE'], equ['RR_MAGIC_ADDRESS'], equ['RR_MAGIC']),
                         (rec.STATE, rec.CAPTURE, rec.RECORD_ENABLE, rec.RECORD_MAGIC_ADDRESS, rec.RECORD_MAGIC))

    def test_the_arm_side_uses_the_same_control_line(self):
        self.assertEqual((us.REC_LINE, us.REC_MAGIC), (rec.STATE, rec.MAGIC))
        self.assertEqual((us.REC_LINE + us.REC_POS, us.REC_LINE + us.REC_END_AT, us.REC_LINE + us.REC_MARK),
                         (rec.POS, rec.END, rec.MAGIC_ADDRESS))
        self.assertLess(us.REC_END + 0x80, us.PCM_END + 1)     # the zeros behind a take stay in the window
        self.assertLess(us.REC_END, 0x01E00000)                 # takes go where the DSP does not cache data

    def test_the_view_uses_the_same_places(self):
        text = (ROOT / 'tools/patch/script_resample.s').read_text()
        equ = {m.group(1): int(m.group(2), 0) for m in re.finditer(r'^\.equ (RS_\w+), (0x[0-9A-Fa-f]+|\d+)', text, re.M)}
        self.assertEqual((equ['RS_DSP_LINE'], equ['RS_MAGIC'], equ['RS_REC_END'], equ['RS_DSP_BASE']),
                         (us.REC_LINE, us.REC_MAGIC, us.REC_END, us.DSP_BASE))
        self.assertEqual((equ['RS_US_NEXT'], equ['RS_HW_DSP_READ']), (us.STATE + us.S_NEXT, us.HW_DSP_READ))
        engine = [equ[k] for k in ('RS_PART', 'RS_PART_OSC', 'RS_PART_SHOT', 'RS_OSC_WAVE', 'RS_OSC_MODE', 'RS_LED_STATE')]
        self.assertEqual(sorted(script_hooks.RESAMPLE_SYNTH), sorted([us.HW_DSP_READ, us.STATE + us.S_NEXT] + engine))
        self.assertEqual(equ['RS_OSC_FIRST'], us.OSC_LAST)     # [User] n is the oscillator OSC_LAST + n
        self.assertLessEqual(equ['RS_LINE'] + 32, script_hooks.PREVIEW_END - script_hooks.PREVIEW)


if __name__ == '__main__':
    unittest.main()
