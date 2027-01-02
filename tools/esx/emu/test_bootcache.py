# SPDX-License-Identifier: GPL-2.0-only
"""The ESX-1's boot cache (bootcache.py): its files are those of tools/emu/cachefiles.py, a key changes with every input
of a start and with the model's source (the .py files of the ESX-1's machine and what they import, the SH-3 core's
sh3.c), GELUMPE_CACHE=off keeps nothing, and prune goes by age. On the made-up board of test_snapshot; no firmware. The
files go into a temporary folder."""

import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import bootcache
import cachefiles
import cardstore
import firmware
from test_snapshot import BOOT, FW, MORE, PROGRAM, Board, board, digest, image, korg

HERE = Path(__file__).resolve().parent


def boot_key(**change):
    """The key of a start on the made-up board, with `change` to its inputs."""
    args = dict(fw=FW, nand=image(), keys=(), seconds=1.0, card=None, cls=Board, observer=None, global_defaults=True)
    args.update(change)
    return bootcache._boot_key(**args)


class Cache(unittest.TestCase):
    """The cache on, in a temporary folder, its memory empty."""

    def setUp(self):
        self.folder = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.folder, True)
        env = mock.patch.dict(os.environ, {"GELUMPE_CACHE_DIR": str(self.folder), "GELUMPE_CACHE": ""})
        env.start()
        self.addCleanup(env.stop)
        memory = mock.patch.object(cachefiles, "_memory", {})
        memory.start()
        self.addCleanup(memory.stop)

    def files(self, kind):
        """The files kept for `kind`; not the lock file _once leaves where there is fcntl (Linux, macOS)."""
        folder = self.folder / kind
        return sorted(p.name for p in folder.iterdir() if p.suffix != ".lock") if folder.is_dir() else []


class Shared(unittest.TestCase):
    def test_the_files_are_the_ones_of_cachefiles(self):
        for name in ("enabled", "cache_dir", "digest", "read", "write", "prune", "_once", "_memory"):
            self.assertIs(getattr(bootcache, name), getattr(cachefiles, name), name)
        self.assertEqual(Path(cachefiles.__file__).resolve().parent, HERE.parents[1] / "emu")

    def test_the_task_cache_takes_cachefiles_and_never_this_bootcache(self):
        """parallel.py loads taskcache.py; with tools/esx/emu first on the path, `import bootcache` there would be this one."""
        import taskcache
        self.assertIs(taskcache.cachefiles, cachefiles)
        self.assertNotIn("bootcache", vars(taskcache))
        self.assertEqual(Path(sys.modules["bootcache"].__file__).resolve().parent, HERE)


class SourceHash(unittest.TestCase):
    """The app's frozen service has no source to read: build-sidecar.mjs stamps the hash of tools/esx/emu (its .py
    files and sh3.c) and tools/esx/patch into the bundle, and the keys take that. In a made-up
    folder."""

    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.here = Path(self.folder.name) / "emu"
        self.here.mkdir()
        (Path(self.folder.name) / "patch").mkdir()
        for p in (mock.patch.object(bootcache, "HERE", self.here), mock.patch.object(bootcache, "_source", None),
                  mock.patch.dict(bootcache._models, clear=True)):
            p.start()
            self.addCleanup(p.stop)

    def hash(self, *folders):
        bootcache._source = None
        return bootcache.source_hash(*folders)

    def test_a_change_to_a_module_to_the_core_or_to_the_assembler_changes_the_hash(self):
        files = {self.here / "machine.py": "a = 1\n", self.here / "sh3.c": "int a;\n",
                 self.here.parent / "patch" / "sh.py": "b = 1\n"}
        for path, text in files.items():
            path.write_text(text)
        before = self.hash("patch")
        for path in files:
            path.write_text(files[path] + "\n")
            self.assertNotEqual(self.hash("patch"), before, path.name)
            before = self.hash("patch")
        (self.here / "notes.txt").write_text("x")
        self.assertEqual(self.hash("patch"), before, "only the source counts")

    def test_frozen_the_hash_is_the_stamp_of_the_build(self):
        (self.here / bootcache.STAMP).write_text("ab" * 32 + "\n")
        with mock.patch.object(sys, "frozen", True, create=True):
            self.assertEqual(self.hash(), "ab" * 32)
            self.assertEqual(self.hash("patch"), "ab" * 32)
        (self.here / bootcache.STAMP).write_text("cd" * 32)
        with mock.patch.object(sys, "frozen", True, create=True):
            self.assertEqual(self.hash(), "cd" * 32, "a new build gives new keys")

    def test_frozen_without_a_stamp_is_an_error_not_a_hash_of_nothing(self):
        with mock.patch.object(sys, "frozen", True, create=True):
            with self.assertRaises(FileNotFoundError):
                self.hash()

    def test_frozen_the_model_is_the_stamp_and_the_core(self):
        """No source file is looked for (none is there); another stamp or another core is another model."""
        def model():
            bootcache._models.clear()
            bootcache._source = None
            return bootcache.model_hash("machine")

        (self.here / bootcache.STAMP).write_text("ab" * 32)
        with mock.patch.object(sys, "frozen", True, create=True):
            first = model()
            self.assertEqual(model(), first)
            self.assertEqual(bootcache._models[("machine",)][1], frozenset())
            (self.here / bootcache.STAMP).write_text("cd" * 32)
            self.assertNotEqual(model(), first, "a new build")
            second = model()
            with mock.patch.object(bootcache.sh3, "core_id", lambda: "sh3-000000000000"):
                self.assertNotEqual(model(), second, "another sh3.c")


class Keys(unittest.TestCase):
    def key(self, **change):
        return boot_key(**change)

    def test_another_process_finds_the_same_keys(self):
        """Python hashes strings anew in every process, which orders a frozenset of them, lifetime.py keeps the pid of the
        process that started it, pickle notes on a class that it pickled one of its objects, the core is loaded only
        when a machine is made, a process loads the modules in its own order and from its own spelling of the folder,
        and machine.py on the command line is loaded twice (as __main__ and as the `machine` bootcache imports): none
        of that may reach a key, or no other process would find the file. In one process a machine is made and
        snapshotted first, in the others the key comes first, after other modules from the folder in forward slashes,
        or after machine.py as `python machine.py` loads it. Each in a process of its own: the board's model includes
        test_snapshot.py, whose test classes in this process carry what unittest noted on them when they ran."""
        key = "import bootcache, test_bootcache as t; print(t.boot_key(), bootcache._power_on_key(t.board(), '1.0'))"
        cli = ("import contextlib, io, sys, types\n"
               "cli = sys.modules['__main__'] = types.ModuleType('__main__')\n"
               f"cli.__file__ = sys.argv[0] = {str(HERE / 'machine.py')!r}\n"
               "sys.argv[1:] = ['--help']\n"
               "try:\n"
               "    with contextlib.redirect_stdout(io.StringIO()):\n"
               "        exec(compile(open(cli.__file__, 'rb').read(), cli.__file__, 'exec'), vars(cli))\n"
               "except SystemExit:\n"
               "    pass\n")
        ways = {"a machine made and snapshotted first": f"import test_snapshot; test_snapshot.board().snapshot(); {key}",
                "the key first": key,
                "other modules first, the folder in forward slashes":
                    f"import sys; sys.path.insert(0, {HERE.as_posix()!r}); import startmodes, runner, lcd, machine; {key}",
                "machine.py on the command line": f"{cli}{key}"}
        env = {**os.environ, "GELUMPE_CACHE": "", "PYTHONHASHSEED": "random"}
        runs = {name: subprocess.Popen([sys.executable, "-c", code], cwd=HERE, env=env, stdout=subprocess.PIPE,
                                       stderr=subprocess.PIPE, text=True) for name, code in ways.items()}
        keys = {}
        for name, run in runs.items():
            out, err = run.communicate()
            self.assertEqual(run.returncode, 0, err)
            keys[name] = tuple(out.split())
            self.assertEqual(len(keys[name]), 2, out)
        self.assertEqual(len(set(keys.values())), 1, keys)

    def test_a_start_is_keyed_by_each_of_its_inputs(self):
        base = self.key()
        self.assertEqual(self.key(), base, "the same inputs, the same key")
        other = firmware.Firmware.from_bytes(korg(b"BFS ", PROGRAM + bytes(-len(PROGRAM) % 4) + bytes(4)), korg(b"BSS ", bytes(0x100)))
        bss = firmware.Firmware.from_bytes(korg(b"BFS ", PROGRAM + bytes(-len(PROGRAM) % 4)), korg(b"BSS ", bytes(0x104)))
        bds = firmware.Firmware.from_bytes(korg(b"BFS ", PROGRAM + bytes(-len(PROGRAM) % 4)), korg(b"BSS ", bytes(0x100)),
                                           korg(b"BDS ", bytes(0x100)))

        class Other(Board):
            pass

        changes = {"another bootloader": dict(fw=other), "another OS": dict(fw=bss), "a DSP program": dict(fw=bds),
                   "another NAND": dict(nand=image(0x20)), "a NAND made from the firmware": dict(nand=None),
                   "without the global defaults": dict(global_defaults=False), "a card": dict(card=image(0x10)),
                   "keys held": dict(keys={(9, 2)}), "another device time": dict(seconds=1.5), "another class": dict(cls=Other)}
        keys = {name: self.key(**change) for name, change in changes.items()}
        self.assertEqual(len(set(keys.values()) | {base}), len(changes) + 1, keys)
        self.assertNotEqual(self.key(card=image(0x10)), self.key(card=image(0x20)), "another card")

    def test_a_card_from_a_folder_of_the_host_is_never_kept(self):
        self.assertIsNone(self.key(card=cardstore.CardImage(0xE6)))

    def test_the_model_is_the_esx_source_and_the_sh3_core(self):
        """A copy of tools/esx/emu and of what it shares from tools/emu: a change to the machine, to a module it imports,
        to a shared module or to the core gives another hash; a module the machine does not import does not."""
        with tempfile.TemporaryDirectory() as tmp:
            # resolved: on macOS the temporary folder is a link (/var to /private/var), the model keeps real paths
            root = Path(tmp).resolve()
            esx, emu = root / "esx" / "emu", root / "emu"
            esx.mkdir(parents=True)
            emu.mkdir()
            for f in HERE.glob("*.py"):
                shutil.copy(f, esx)
            for name in ("cachefiles", "flashstore", "lifetime"):
                shutil.copy(HERE.parents[1] / "emu" / f"{name}.py", emu)
            with mock.patch.object(bootcache, "HERE", esx):

                def model():
                    bootcache._models.clear()
                    return bootcache.model_hash("machine")

                before = model()
                self.assertEqual(model(), before)
                seen = bootcache._models[("machine",)][1]
                self.assertIn(esx / "nand.py", seen)
                self.assertIn(emu / "cachefiles.py", seen)
                self.assertNotIn(esx / "test_lcd.py", seen)
                for path in (esx / "test_lcd.py", esx / "startmodes.py"):
                    path.write_text(path.read_text() + "\n# a change\n")
                    self.assertEqual(model(), before, f"{path.name} is not part of the model")
                for path in (esx / "machine.py", esx / "nand.py", emu / "flashstore.py"):
                    path.write_text(path.read_text() + "\n# a change\n")
                    self.assertNotEqual(model(), before, path.name)
                    before = model()
                with mock.patch.object(bootcache.sh3, "core_id", lambda: "sh3-000000000000"):
                    self.assertNotEqual(model(), before, "another sh3.c")
        bootcache._models.clear()

    def test_a_run_from_power_on_is_keyed_by_the_machine_as_it_stands(self):
        with mock.patch.dict(os.environ, {"GELUMPE_CACHE": ""}):
            base = bootcache._power_on_key(board(), "1.0")
            self.assertIsNotNone(base)
            self.assertEqual(bootcache._power_on_key(board(), "1.0"), base)
            changed = {"time": (board(), "1.5"), "keys": (board(keys={(9, 2)}), "1.0")}
            m = board()
            m.knob((0, 0), 7)
            changed["knob"] = (m, "1.0")
            m = board()
            m.internal.image.raw[5000] = 0
            changed["NAND"] = (m, "1.0")
            m = board()
            m.card.image.raw[5000] = 0
            changed["card"] = (m, "1.0")
            m = board()
            m.core.write(0x0C100000, b"\x01")
            changed["SDRAM"] = (m, "1.0")
            m = board()
            m.add_exit(0xA0000010)
            changed["exit"] = (m, "1.0")
            m = Board(firmware.Firmware.from_bytes(korg(b"BFS ", PROGRAM + bytes(-len(PROGRAM) % 4)),
                                                   korg(b"BSS ", bytes(range(16)) * 16)), internal=image(), card=image(0x10))
            m.knob((2, 3), 0x155)
            m.dial(2)
            changed["another OS file, the same NAND"] = (m, "1.0")     # another Effect switch table, as a board() else
            m = board()
            m.profile = firmware.Profile("other", values=m.profile.values)
            changed["another profile"] = (m, "1.0")
            keys = {name: bootcache._power_on_key(*args) for name, args in changed.items()}
            self.assertEqual(len(set(keys.values()) | {base}), len(changed) + 1, keys)
            ran = board()
            ran.run(0.0001)
            folder = Board(FW, internal=image(), card=cardstore.CardImage(0xE6))
            for name, m in (("it ran", ran), ("a card from a folder", folder)):
                self.assertIsNone(bootcache._power_on_key(m, "1.0"), name)
            with mock.patch.dict(os.environ, {"GELUMPE_CACHE": "off"}):
                self.assertIsNone(bootcache._power_on_key(board(), "1.0"))


class Booted(Cache):
    def test_a_start_is_kept_in_memory_and_in_a_file_and_goes_on_as_one_from_power_on(self):
        straight = Board(FW, internal=image(), card=image(0x10))
        straight.run_until(BOOT + MORE)
        first, _ = bootcache.booted(FW, image(), seconds=BOOT, card=image(0x10), cls=Board)
        self.assertEqual(len(self.files("boot")), 1, "the start was kept in a file")
        second, _ = bootcache.booted(FW, image(), seconds=BOOT, card=image(0x10), cls=Board)      # from memory
        cachefiles._memory.clear()
        nand, card = image(), image(0x10)
        third, _ = bootcache.booted(FW, nand, seconds=BOOT, card=card, cls=Board)                 # from the file
        self.assertIs(third.internal.image, nand, "the caller's images become the machine's")
        self.assertIs(third.card.image, card)
        self.assertEqual(digest(second, report=False), digest(first, report=False))
        self.assertEqual(digest(third, report=False), digest(first, report=False))
        for m in (first, third):
            m.run_until(BOOT + MORE)
            self.assertEqual(digest(m), digest(straight))

    def test_with_the_cache_off_nothing_is_kept_or_read(self):
        with mock.patch.dict(os.environ, {"GELUMPE_CACHE": "off"}):
            m, _ = bootcache.booted(FW, image(), seconds=BOOT, cls=Board)
            bootcache.power_on(board(), BOOT)
        self.assertAlmostEqual(m.time(), BOOT)
        self.assertEqual(list(self.folder.iterdir()), [])
        self.assertEqual(cachefiles._memory, {})

    def test_a_card_from_a_folder_boots_for_real_every_time(self):
        for _ in range(2):
            m, _ = bootcache.booted(FW, image(), seconds=BOOT, card=cardstore.CardImage(0xE6), cls=Board)
            self.assertAlmostEqual(m.time(), BOOT)
        self.assertEqual(self.files("boot"), [])

    def test_a_run_with_an_assert_is_not_kept(self):
        m = Board(FW, internal=image(), card=image(0x10))
        m.asserts.append({"kind": "halt", "code": "test", "pc": "0", "addr": "0"})      # as a halt of the firmware
        bootcache.power_on(m, BOOT)
        self.assertEqual(self.files("power-on"), [])


class Prune(Cache):
    DAY = 86400

    def setUp(self):
        super().setUp()
        self.now = 100 * self.DAY

    def file(self, kind, key, age_days):
        path = bootcache.cache_dir(kind, key)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"x" * 10)
        t = self.now - age_days * self.DAY
        os.utime(path, (t, t))
        return path

    def test_old_files_go_new_ones_stay_whatever_their_kind(self):
        old = self.file("boot", "a", 8)                # an ESX-1 start or an Electribe 2 boot: the same folder, by age
        older = self.file("task", "b", 30)
        new = self.file("power-on", "c", 2)
        self.assertEqual(bootcache.prune(7, now=self.now), 20)
        self.assertFalse(old.exists() or older.exists())
        self.assertTrue(new.exists())

    def test_a_read_keeps_an_old_file(self):
        path = self.file("boot", "c", 30)
        self.assertEqual(bootcache.read("boot", "c"), b"x" * 10)
        bootcache.prune(7)
        self.assertTrue(path.exists(), "a file read today is in use")

    def test_once_a_day(self):
        self.file("boot", "a", 8)
        bootcache.prune(7, now=self.now)
        late = self.file("boot", "b", 8)
        self.assertEqual(bootcache.prune(7, now=self.now + self.DAY / 2), 0)
        self.assertTrue(late.exists())
        self.assertEqual(bootcache.prune(7, now=self.now + self.DAY), 10)

    def test_a_write_that_cannot_put_its_file_in_place_leaves_nothing(self):
        """On Windows the replace fails while another process reads the file or puts its own there."""
        with mock.patch.object(cachefiles.os, "replace", side_effect=PermissionError("in use")):
            bootcache.write("boot", "a", b"x" * 10)
        self.assertEqual(self.files("boot"), [], "no temporary file is left behind")
        self.assertEqual(bootcache.read("boot", "a"), b"x" * 10, "this process still has it in memory")

    def test_zero_days_or_cache_off_keeps_everything(self):
        path = self.file("boot", "a", 300)
        self.assertEqual(bootcache.prune(0, now=self.now), 0)
        with mock.patch.dict(os.environ, {"GELUMPE_CACHE": "off"}):
            self.assertEqual(bootcache.prune(7, now=self.now), 0)
        with mock.patch.dict(os.environ, {"GELUMPE_CACHE_DAYS": "0"}):
            self.assertEqual(bootcache.prune(now=self.now), 0)
        self.assertTrue(path.exists())


if __name__ == "__main__":
    unittest.main()
