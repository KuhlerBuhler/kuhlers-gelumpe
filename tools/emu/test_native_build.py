#!/usr/bin/env python3
"""The C helpers come prebuilt from GELUMPE_NATIVE_DIR (the Android app), are built here, or are missing (native_build.py)."""
import hashlib
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import native_build

CC = os.environ.get("CC") or shutil.which("cc")


class NativeBuild(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.dir = Path(folder.name)
        self.native = self.dir / "native"
        self.native.mkdir()
        self.source = self.dir / "toy.c"
        self.source.write_text("int toy(void) { return 1; }\n")
        for patch in (mock.patch.dict(os.environ, {"GELUMPE_NATIVE_DIR": str(self.native)}),
                      mock.patch.dict(native_build._LOADED, clear=True), mock.patch.dict(native_build._WAY, clear=True),
                      mock.patch.object(tempfile, "tempdir", str(self.dir))):
            patch.start()
            self.addCleanup(patch.stop)

    def prebuild(self, digest):
        """A library as build-android.mjs makes it; toy() returns 2, so a test sees which one was loaded."""
        c = self.dir / "prebuilt.c"
        c.write_text(f'int toy(void) {{ return 2; }}\nconst char gelumpe_source_sha256[] = "{digest}";\n')
        subprocess.run([CC, "-shared", "-fPIC", "-o", str(self.native / "libgelumpe_toy.so"), str(c)], check=True)

    def digest(self):
        return hashlib.sha256(self.source.read_bytes()).hexdigest()

    @unittest.skipUnless(CC, "no C compiler")
    def test_a_prebuilt_helper_of_this_source_is_loaded(self):
        self.prebuild(self.digest())
        with mock.patch.dict(os.environ, {"CC": "/nonexistent/cc"}):
            self.assertEqual(native_build.library(self.source).toy(), 2)
        self.assertEqual(native_build.ways(), {"toy": "prebuilt"})

    @unittest.skipUnless(CC, "no C compiler")
    def test_the_frozen_service_loads_the_helper_from_its_bundle(self):
        self.prebuild(self.digest())
        del os.environ["GELUMPE_NATIVE_DIR"]            # setUp's patch puts the environment back
        with mock.patch.dict(os.environ, {"CC": "/nonexistent/cc"}), mock.patch.object(sys, "_MEIPASS", str(self.native), create=True):
            self.assertEqual(native_build.library(self.source).toy(), 2)
        self.assertEqual(native_build.ways(), {"toy": "prebuilt"})

    @unittest.skipUnless(CC, "no C compiler")
    def test_a_prebuilt_helper_of_another_source_is_not_used(self):
        self.prebuild("0" * 64)
        self.assertEqual(native_build.library(self.source).toy(), 1)
        self.assertEqual(native_build.ways(), {"toy": "built"})

    @unittest.skipUnless(CC, "no C compiler")
    def test_a_prebuilt_helper_without_a_hash_is_not_used(self):
        subprocess.run([CC, "-shared", "-fPIC", "-o", str(self.native / "libgelumpe_toy.so"), str(self.source)], check=True)
        self.assertEqual(native_build.library(self.source).toy(), 1)
        self.assertEqual(native_build.ways(), {"toy": "built"})

    @unittest.skipUnless(CC, "no C compiler")
    def test_without_a_prebuilt_helper_it_is_built(self):
        self.assertEqual(native_build.library(self.source).toy(), 1)
        self.assertEqual(native_build.ways(), {"toy": "built"})

    def test_without_a_compiler_the_caller_keeps_python(self):
        with mock.patch.dict(os.environ, {"CC": "/nonexistent/cc"}):
            self.assertIsNone(native_build.library(self.source))
        self.assertEqual(native_build.ways(), {"toy": "python"})

    def test_a_missing_source_is_no_error(self):
        self.source.unlink()
        self.assertIsNone(native_build.library(self.source))
        self.assertEqual(native_build.ways(), {"toy": "python"})


if __name__ == "__main__":
    unittest.main()
