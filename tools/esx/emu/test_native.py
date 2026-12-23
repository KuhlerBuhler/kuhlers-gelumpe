# SPDX-License-Identifier: GPL-2.0-only
"""The build of the C parts (native.py): the library's name changes with the source, CC and the flags of either
compiler, so a changed flag never loads a library built without it, and the flags reach the compile line. A library
built ahead (the app's, the container's) is loaded by its name before anything is built. The build itself is replaced
here; only the case that loads a copy of the real core needs a C compiler, as test_sh3."""

import ctypes
import os
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import native
import sh3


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
                self.assertFalse(native.library_path(source).exists(), "not built yet")
                first = native.library(source)
            self.assertEqual(Path(first), native.library_path(source), "library_path names the library library loads")
            with mock.patch.dict(native._LOADED, clear=True):
                self.assertEqual(native.library(source), first, "the same flags load the library built before")
            with mock.patch.dict(native._LOADED, clear=True), mock.patch.object(native, "MSVC_FLAGS", ["/Od"]), \
                    mock.patch.object(native, "CC_FLAGS", ["-O0"]):
                other = native.library(source)
            self.assertNotEqual(other, first)
            self.assertEqual(len(built), 2, "built once per set of flags")
            self.assertTrue(all(Path(p).exists() for p in (first, other)))


def unload(lib):
    """Lets go of a loaded library, so its file can be deleted (Windows keeps a loaded DLL open)."""
    import _ctypes
    (_ctypes.FreeLibrary if os.name == "nt" else _ctypes.dlclose)(lib._handle)


class Prebuilt(unittest.TestCase):
    """A library built ahead (build-sidecar.mjs, the Dockerfile) is loaded by its name next to the source, frozen from
    the bundle's root, before anything is built; a name of another source or another platform is not."""

    def test_the_name_is_the_source_by_its_core_id_and_the_platform(self):
        self.assertEqual(native.prebuilt_name(sh3.SOURCE),
                         f"sh3-{sh3.core_id()[4:]}-{native.platform_tag()}{native._suffix()}")
        with tempfile.TemporaryDirectory() as work:
            lf, crlf, other = Path(work) / "lf" / "part.c", Path(work) / "crlf" / "part.c", Path(work) / "part.c"
            for path, code in ((lf, b"int f(void)\n{ return 1; }\n"), (crlf, b"int f(void)\r\n{ return 1; }\r\n"),
                               (other, b"int f(void)\n{ return 2; }\n")):
                path.parent.mkdir(exist_ok=True)
                path.write_bytes(code)
            before = native.prebuilt_name(lf)
            self.assertEqual(native.prebuilt_name(crlf), before, "the line ends do not count")
            self.assertNotEqual(native.prebuilt_name(other), before, "the source does")
            with mock.patch.object(native, "platform_tag", return_value="linux-other"):
                self.assertNotEqual(native.prebuilt_name(lf), before, "the processor does")
                self.assertIn("-linux-other.", native.prebuilt_name(lf))

    def test_the_processor_is_the_interpreters(self):
        """On Windows platform.machine() names the PC's processor (WMI), not the one Python runs as: an x64 Python on an
        ARM PC, as the app's x64 service there, would look for an arm64 library its bundle does not have. There the
        interpreter's platform counts; elsewhere platform.machine() is the process's."""
        with mock.patch.object(native.sys, "platform", "win32"), \
                mock.patch.object(native.platform, "machine", return_value="ARM64"):
            for python, tag in (("win-amd64", "win32-amd64"), ("win-arm64", "win32-arm64"), ("win32", "win32-x86")):
                with mock.patch.object(native.sysconfig, "get_platform", return_value=python):
                    self.assertEqual(native.platform_tag(), tag)
        with mock.patch.object(native.sys, "platform", "linux"), \
                mock.patch.object(native.platform, "machine", return_value="aarch64"):
            self.assertEqual(native.platform_tag(), "linux-aarch64")

    def test_a_library_built_ahead_next_to_the_source_is_loaded_and_nothing_is_built(self):
        """A copy of the core built here, under the name of one built ahead next to a copy of sh3.c: library loads it,
        works with it and builds nothing, with no library of this host in the temporary folder either."""
        built = Path(native.library(sh3.SOURCE)._name)
        with tempfile.TemporaryDirectory() as work, tempfile.TemporaryDirectory() as home:
            work = Path(work).resolve()  # on macOS the temporary folder is a link (/var to /private/var)
            source = work / "sh3.c"
            shutil.copy(sh3.SOURCE, source)
            ready = work / native.prebuilt_name(source)
            shutil.copy(built, ready)

            def build(*_):
                raise AssertionError("nothing is built when a library built ahead is there")

            with mock.patch.dict(native._LOADED, clear=True), mock.patch.object(native, "_build", build), \
                    mock.patch.object(native.tempfile, "gettempdir", return_value=home):
                lib = native.library(source)
                try:
                    self.assertEqual(Path(lib._name), ready)
                    self.assertIs(native.library(source), lib, "loaded once")
                    self.assertEqual(lib.sh3_state_size(), ctypes.sizeof(sh3.State), "the core itself")
                    self.assertFalse((Path(home) / "gelumpe-esx").exists())
                finally:
                    unload(lib)

    def test_frozen_the_library_comes_from_the_bundle(self):
        with tempfile.TemporaryDirectory() as bundle, tempfile.TemporaryDirectory() as home:
            source = Path(bundle) / "src" / "part.c"
            source.parent.mkdir()
            source.write_bytes(b"int f(void) { return 1; }\n")
            with mock.patch.object(native.sys, "_MEIPASS", bundle, create=True):
                ready = Path(bundle) / native.prebuilt_name(source)
                self.assertEqual(native.prebuilt_path(source), ready, "the bundle's root, not next to the source")
                ready.write_bytes(b"")
                with mock.patch.dict(native._LOADED, clear=True), mock.patch.object(native.ctypes, "CDLL", Path), \
                        mock.patch.object(native.tempfile, "gettempdir", return_value=home), \
                        mock.patch.object(native, "_build", side_effect=AssertionError("built")):
                    self.assertEqual(native.library(source), ready)

    @unittest.skipIf(os.name == "nt", "the Android app's libraries are .so files")
    def test_in_the_android_app_the_library_is_the_apps_and_belongs_to_the_source(self):
        """GELUMPE_NATIVE_DIR names a path inside the APK, so nothing looks for a file there; the source's SHA-256 in the
        library says what it was built from."""
        def build(folder, digest):
            stamped = Path(folder) / "stamped.c"
            stamped.write_text(f'const char gelumpe_source_sha256[] = "{digest}";\nint answer(void) {{ return 42; }}\n')
            native._build(stamped, Path(folder) / "libgelumpe_part.so", folder)

        with tempfile.TemporaryDirectory() as work:
            source = Path(work).resolve() / "part.c"
            source.write_text("the source the library is built from\n")
            with mock.patch.dict(os.environ, {"GELUMPE_NATIVE_DIR": work}):
                for digest, says in ((None, "libgelumpe_part.so"), ("0" * 64, "another part.c")):
                    if digest:
                        build(work, digest)
                    with mock.patch.dict(native._LOADED, clear=True), self.assertRaisesRegex(native.BuildError, says):
                        native.library(source)
            other = Path(work) / "app"
            other.mkdir()
            build(other, native.hashlib.sha256(source.read_bytes()).hexdigest())
            with mock.patch.dict(os.environ, {"GELUMPE_NATIVE_DIR": str(other)}), mock.patch.dict(native._LOADED, clear=True):
                lib = native.library(source)
                self.assertEqual(lib.answer(), 42)
                unload(lib)

    def test_a_name_of_another_source_or_platform_is_ignored(self):
        built = []

        def build(source, target, work):
            built.append(Path(target).name)
            Path(target).write_bytes(b"")

        with tempfile.TemporaryDirectory() as work, tempfile.TemporaryDirectory() as home:
            source = Path(work) / "part.c"
            source.write_bytes(b"int f(void) { return 1; }\n")
            name = native.prebuilt_name(source)
            stale = [name.replace(name.split("-")[1], "000000000000"), name.replace(native.platform_tag(), "other-arch"),
                     name.replace(native._suffix(), ".old")]
            for n in stale:
                (Path(work) / n).write_bytes(b"")
            with mock.patch.dict(native._LOADED, clear=True), mock.patch.object(native.ctypes, "CDLL", Path), \
                    mock.patch.object(native.tempfile, "gettempdir", return_value=home), \
                    mock.patch.object(native, "_build", build):
                self.assertEqual(native.library(source), native.library_path(source), "built here instead")
            self.assertEqual(len(built), 1)

    def test_prebuild_leaves_the_library_under_its_name_and_nothing_else(self):
        def build(source, target, work):
            Path(work, "part.obj").write_bytes(b"")
            Path(target).write_bytes(b"library")

        with tempfile.TemporaryDirectory() as work:
            work = Path(work).resolve()  # on macOS the temporary folder is a link (/var to /private/var)
            source = work / "part.c"
            source.write_bytes(b"int f(void) { return 1; }\n")
            out = work / "out"
            with mock.patch.object(native, "_build", build):
                ready = native.prebuild(source, out)
            self.assertEqual(ready, out / native.prebuilt_name(source))
            self.assertEqual(sorted(p.name for p in out.iterdir()), [ready.name])
            self.assertEqual(ready.read_bytes(), b"library")


class Compiler(unittest.TestCase):
    def test_a_cc_that_names_no_program_is_no_compiler_not_a_failed_build(self):
        for cc in ("/nowhere/cc", "/nowhere/cl.exe"):
            with self.subTest(cc=cc), tempfile.TemporaryDirectory() as work, mock.patch.dict(os.environ, {"CC": cc}):
                with self.assertRaises(native.NoCompiler) as caught:
                    native._build(Path(work) / "part.c", Path(work) / "part.dll", Path(work))
                self.assertIn(cc, str(caught.exception))
                self.assertIsInstance(caught.exception, native.BuildError)


if __name__ == "__main__":
    unittest.main()
