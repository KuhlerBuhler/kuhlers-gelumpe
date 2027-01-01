# SPDX-License-Identifier: GPL-2.0-only
"""The check of the USB AUDIO test tone (tools/device/usb_audio_read.py), without a device."""
import struct
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import usb_audio_read  # noqa: E402


def frames(numbers):
    return b"".join(struct.pack("<hH", struct.unpack("<h", struct.pack("<H", n * 601 & 0xFFFF))[0] >> 3, n & 0xFFFF) for n in numbers)


class ToneTest(unittest.TestCase):
    def test_whole_tone_over_the_counter_wrap(self):
        tone = usb_audio_read.Tone()
        tone.feed(frames(range(65000, 65536)))
        tone.feed(frames(range(65536, 66200)))
        self.assertEqual((tone.frames, tone.gaps, tone.missing, tone.wrong), (1200, 0, 0, 0))

    def test_gap_and_wrong_frame_are_counted(self):
        tone = usb_audio_read.Tone()
        tone.feed(frames(range(0, 128)))
        tone.feed(frames(range(256, 384)), "second transfer")
        tone.feed(struct.pack("<hH", 1, 384))
        self.assertEqual((tone.gaps, tone.missing, tone.wrong), (1, 128, 1))
        self.assertEqual(tone.where, ["second transfer"])


if __name__ == "__main__":
    unittest.main()
