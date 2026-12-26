# SPDX-License-Identifier: GPL-2.0-or-later
"""Imported first by a tool of tools/device that needs a module of tools/patch (synthaddr.py): puts that folder on sys.path,
appended, not first, as hot_patch.py does, so tools/device/backlight.py never hides tools/emu/backlight.py."""
import sys
from pathlib import Path

PATCH = str(Path(__file__).resolve().parents[1] / "patch")
if PATCH not in sys.path:
    sys.path.append(PATCH)
