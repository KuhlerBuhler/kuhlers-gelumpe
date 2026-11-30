# SPDX-License-Identifier: GPL-2.0-only
"""The build of the C parts (native.py): the library's name changes with the source, CC and the flags of either
compiler, so a changed flag never loads a library built without it, and the flags reach the compile line. No compiler
needed: the build itself is replaced here."""

import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import native


class Name(unittest.TestCase):
    def test_the_name_changes_with_source_cc_and_flags_and_with_nothing_else(self):
        code = b"int f(void) { return 1; }\n"
        with mock.patch.dict(os.environ, {"CC": ""}):
            first = native.digest(code)
            self.assertEqual(native.digest(code), first)
            self.assertNotEqual(native.digest(code + b"\n"), first, "the source")
            with mock.patch.dict(os.environ, {"CC": "clang"}):
                self.assertNotEqual(native.digest(code), first, "CC")
            with mock.patch.object(native, "MSVC_FLAGS", native.MSVC_FLAGS + ["/GL"]):
                self.assertNotEqual(native.digest(code), first, "a flag of cl")
            with mock.patch.object(native, "CC_FLAGS", ["-O3"]):
                self.assertNotEqual(native.digest(code), first, "a flag of gcc and clang")
            self.assertEqual(native.digest(code), first)

    def test_the_flags_reach_the_compile_line(self):
        self.assertEqual(native.command(True, "cl", "sh3.c", "sh3.dll"),
                         ["cl", "/nologo", *native.MSVC_FLAGS, "/LD", "/Fesh3.dll", "sh3.c"])
        self.assertEqual(native.command(False, "cc", "sh3.c", "sh3.so"),
                         ["cc", *native.CC_FLAGS, "-shared", "-fPIC", "-o", "sh3.so", "sh3.c"])
        self.assertEqual(native.CC_FLAGS, ["-O2"])

    def test_a_changed_flag_builds_a_new_library_beside_the_old_one(self):
        built = []

        def build(source, target, work):
            built.append(Path(target).name)
            Path(target).write_bytes(b"")

        with tempfile.TemporaryDirectory() as home, mock.patch.object(native.tempfile, "gettempdir", return_value=home), \
                mock.patch.object(native, "_build", build), mock.patch.object(native.ctypes, "CDLL", Path):
            source = Path(home) / "part.c"
            source.write_bytes(b"int f(void) { return 1; }\n")
            with mock.patch.dict(native._LOADED, clear=True):
                first = native.library(source)
            with mock.patch.dict(native._LOADED, clear=True):
                self.assertEqual(native.library(source), first, "the same flags load the library built before")
            with mock.patch.dict(native._LOADED, clear=True), mock.patch.object(native, "MSVC_FLAGS", ["/Od"]), \
                    mock.patch.object(native, "CC_FLAGS", ["-O0"]):
                other = native.library(source)
            self.assertNotEqual(other, first)
            self.assertEqual(len(built), 2, "built once per set of flags")
            self.assertTrue(all(Path(p).exists() for p in (first, other)))


if __name__ == "__main__":
    unittest.main()
