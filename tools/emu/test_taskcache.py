# SPDX-License-Identifier: GPL-2.0-only
"""A kept task result is taken only while its inputs and every file its task used are unchanged (taskcache.py,
parallel.run_tasks with `cache`). Runs without firmware and without Unicorn."""

import os
import shutil
import subprocess
import sys
import tempfile
import textwrap
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import fat32  # noqa: E402
import parallel  # noqa: E402
import taskcache  # noqa: E402

TOY_A = '''
import uuid
from pathlib import Path

def cases_task(i):
    text = (Path(__file__).parent / "toy_data.txt").read_text()
    return [{"id": f"a{i}", "ok": True, "nonce": uuid.uuid4().hex, "text": text}]
'''
TOY_B = '''
import uuid
import fat32

def cases_task():
    return [{"id": "b", "ok": True, "nonce": uuid.uuid4().hex, "clock": fat32.clock()}]
'''
TOY_C = '''
def cases_task():
    raise RuntimeError("broken")


class Stubborn(Exception):
    def __init__(self, errno):              # like Unicorn's UcError: no args kept, so a pickle cannot build it again
        super().__init__()
        self.errno = errno

    def __str__(self):
        return f"code {self.errno}"


def raise_task():
    raise Stubborn(7)
'''
TOY_D = '''
import os
import tempfile
import uuid

def cases_task():
    tempfile.tempdir = None             # the first gettempdir() of a process opens and deletes a probe file
    tempfile.gettempdir()
    fd, path = tempfile.mkstemp()       # and a file the task makes and deletes itself
    os.close(fd)
    with open(path, "w") as f:
        f.write("scratch")
    os.remove(path)
    return [{"id": "d", "ok": True, "nonce": uuid.uuid4().hex}]
'''
TOY_E = '''
import uuid
import blackfin_worker

def cases_task(i):
    return [{"id": f"e{i}", "ok": blackfin_worker.find() is not None, "nonce": uuid.uuid4().hex}]
'''


class TaskCacheTest(unittest.TestCase):
    def setUp(self):
        self.folder = Path(tempfile.mkdtemp())
        self.code = self.folder / "code"
        self.code.mkdir()
        for name, text in (("toy_a", TOY_A), ("toy_b", TOY_B), ("toy_c", TOY_C), ("toy_d", TOY_D), ("toy_e", TOY_E)):
            (self.code / f"{name}.py").write_text(textwrap.dedent(text))
        (self.code / "toy_data.txt").write_text("one")
        sys.path.insert(0, str(self.code))
        self.env = {k: os.environ.get(k) for k in ("GELUMPE_CACHE_DIR", "GELUMPE_CACHE", "PYTHONDONTWRITEBYTECODE")}
        os.environ["GELUMPE_CACHE_DIR"] = str(self.folder / "cache")
        os.environ.pop("GELUMPE_CACHE", None)
        os.environ.pop("PYTHONDONTWRITEBYTECODE", None)     # the workers write .pyc files, as they do on CI
        self.data = {"payload": b"firmware", "flash": None, "base": b"base"}
        self.tasks = [("toy_a", "cases_task", (1,)), ("toy_b", "cases_task", ())]

    def tearDown(self):
        sys.path.remove(str(self.code))
        for name in ("toy_a", "toy_b", "toy_c", "toy_d", "toy_e"):
            sys.modules.pop(name, None)
        for k, v in self.env.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        shutil.rmtree(self.folder, ignore_errors=True)

    def nonces(self, data=None, jobs=2, tasks=None):
        out = parallel.run_tasks(tasks or self.tasks, data or self.data, jobs, cache="test")
        return [part[0]["nonce"] for part in out], out

    def test_an_unchanged_task_is_taken_from_the_cache(self):
        first, out = self.nonces()
        self.assertEqual(out[0][0]["text"], "one")
        self.assertEqual(self.nonces()[0], first)
        self.assertEqual(self.nonces(jobs=1)[0], first, "the same with the tasks in this process")

    def test_a_task_that_asks_for_the_temp_folder_is_kept(self):
        # The first tempfile.gettempdir() of a worker tries the folder with a file it deletes at once; that file is
        # no file the task used
        tasks = [("toy_d", "cases_task", ()), ("toy_b", "cases_task", ())]
        first, _ = self.nonces(tasks=tasks)
        self.assertEqual(self.nonces(tasks=tasks)[0], first)

    def test_a_changed_file_runs_only_the_task_that_used_it(self):
        first, _ = self.nonces()
        (self.code / "toy_data.txt").write_text("two")
        again, out = self.nonces()
        self.assertNotEqual(again[0], first[0], "toy_a read the file and ran again")
        self.assertEqual(out[0][0]["text"], "two")
        self.assertEqual(again[1], first[1], "toy_b never opened it and was kept")
        (self.code / "toy_b.py").write_text(textwrap.dedent(TOY_B) + "\n# changed\n")
        third, _ = self.nonces()
        self.assertEqual(third[0], again[0])
        self.assertNotEqual(third[1], again[1], "a change to its own module runs toy_b again")

    def test_a_result_holds_only_for_the_blackfin_worker_it_ran_with(self):
        tasks = [("toy_e", "cases_task", (1,)), ("toy_e", "cases_task", (2,))]      # two, so that each gets a process of its own
        # A missing file in the temp folder counts as a file of the run, so the folder of the worker lies in the repository
        with tempfile.TemporaryDirectory(dir=Path(__file__).parent) as home, mock.patch.dict(os.environ, {"GELUMPE_DSP": home}):
            os.environ.pop("BFIN_WORKER", None)
            without, out = self.nonces(tasks=tasks)
            self.assertFalse(out[0][0]["ok"])
            self.assertFalse(set(self.nonces(tasks=tasks)[0]) & set(without), "a result without a worker is not kept")
            worker = Path(home) / "worker/qemu-bfin-worker"
            worker.parent.mkdir()
            worker.write_text("one")
            worker.chmod(0o755)
            first, out = self.nonces(tasks=tasks)
            self.assertTrue(out[0][0]["ok"])
            self.assertEqual(self.nonces(tasks=tasks)[0], first)
            worker.write_text("another build")
            self.assertFalse(set(self.nonces(tasks=tasks)[0]) & set(first), "another build of the worker runs the tasks again")

    def test_other_inputs_and_the_switch_run_everything(self):
        first, _ = self.nonces()
        other, _ = self.nonces(data={**self.data, "payload": b"another firmware"})
        self.assertTrue(all(a != b for a, b in zip(first, other)))
        os.environ["GELUMPE_CACHE"] = "off"
        off, _ = self.nonces()
        self.assertTrue(all(a != b for a, b in zip(first, off)))
        os.environ.pop("GELUMPE_CACHE")
        self.assertEqual(self.nonces()[0], first, "with the cache back on the kept results are there again")

    def test_the_variables_of_both_devices_are_in_the_key_and_quiet_ones_are_not(self):
        base = taskcache.inputs("test", self.data)
        for name in ("E2_VSB", "ESX_FW_DIR"):
            with self.subTest(name=name), mock.patch.dict(os.environ, {name: "/somewhere/else"}):
                self.assertNotEqual(taskcache.inputs("test", self.data), base)
        with mock.patch.dict(os.environ, {"GELUMPE_JOBS": "7"}):
            self.assertEqual(taskcache.inputs("test", self.data), base)

    def test_what_the_main_script_imports_is_not_what_a_worker_used(self):
        # check.py imports every case module; a worker started by spawn would run it again and list them all
        here = Path(__file__).resolve().parent
        (self.code / "main.py").write_text(textwrap.dedent(f'''
            import sys
            sys.path[:0] = [{str(here)!r}, {str(self.code)!r}]
            import toy_b  # noqa: F401
            import parallel
            if __name__ == "__main__":
                out = parallel.run_tasks([("toy_a", "cases_task", (1,)), ("toy_a", "cases_task", (2,))], {{"payload": b"x"}}, 2, cache="test")
                print(out[0][0]["nonce"])
        '''))

        def nonce():
            run = subprocess.run([sys.executable, str(self.code / "main.py")], capture_output=True, text=True, env=os.environ, timeout=120)
            self.assertEqual(run.returncode, 0, run.stderr)
            return run.stdout.strip()

        first = nonce()
        (self.code / "toy_b.py").write_text(textwrap.dedent(TOY_B) + "\n# changed\n")
        self.assertEqual(nonce(), first, "toy_a never imported toy_b")

    def test_a_file_gone_from_the_temp_directory_still_keeps_the_result(self):
        # Every Machine calls tempfile.gettempdir() (native_build.py); its probe file made every result unkept.
        # Two tasks, so each runs in a worker of its own, as on CI.
        tasks = [("toy_d", "cases_task", ()), ("toy_b", "cases_task", ())]
        first, _ = self.nonces(tasks=tasks)
        self.assertEqual(self.nonces(tasks=tasks)[0], first)

    def test_a_temp_folder_inside_the_python_prefix_is_no_part_of_python(self):
        outside, temp = ("/usr/", "/usr/tmp/run/cache/"), "/usr/tmp/"
        self.assertTrue(taskcache._skipped("/usr/lib/python3/os.py", outside, temp))
        self.assertFalse(taskcache._skipped("/usr/tmp/run/toy_data.txt", outside, temp))
        self.assertTrue(taskcache._skipped("/usr/tmp/run/cache/task/x", outside, temp), "the cache in the temp folder")
        self.assertTrue(taskcache._skipped("/tmp/copy/venv/lib/x.py", ("/tmp/copy/venv/",), "/tmp/"), "a venv in the temp folder")

    def test_a_task_that_stopped_with_an_exception_is_not_kept(self):
        tasks = [("toy_c", "cases_task", ())]
        for _ in range(2):
            out = parallel.run_tasks(tasks, self.data, 1, cache="test")
            self.assertFalse(out[0][0]["ok"])
        self.assertFalse((self.folder / "cache" / "task").exists() and any((self.folder / "cache" / "task").iterdir()))

    def test_an_exception_a_pickle_cannot_rebuild_still_reaches_the_caller(self):
        tasks = [("toy_c", "raise_task", ()), ("toy_a", "cases_task", (1,))]
        with self.assertRaisesRegex(RuntimeError, r"Stubborn: code 7"):
            parallel.run_tasks(tasks, self.data, 2)

    def test_the_card_clock_stands_while_a_task_runs(self):
        _, out = self.nonces(jobs=1)
        self.assertEqual(out[1][0]["clock"], parallel.CARD_CLOCK)
        self.assertNotEqual(fat32.clock(), parallel.CARD_CLOCK, "and runs again after it")

    def test_metrics_identify_real_workers_cache_hits_and_task_durations(self):
        cold = []
        first = parallel.run_tasks(self.tasks, self.data, 2, cache="metrics", on_metrics=cold.append)
        pool = next(row for row in cold if row["kind"] == "pool")
        self.assertEqual((pool["workers"], pool["tasks"], pool["cache_hits"]), (2, 2, 0))
        executed = [row for row in cold if row["kind"] == "task"]
        self.assertEqual(len(executed), 2)
        self.assertTrue(all(not row["cached"] and row["seconds"] >= 0 for row in executed))
        self.assertEqual({repr(row["task"]) for row in executed}, {repr(t) for t in self.tasks})
        warm = []
        self.assertEqual(parallel.run_tasks(self.tasks, self.data, 2, cache="metrics", on_metrics=warm.append), first)
        pool = next(row for row in warm if row["kind"] == "pool")
        self.assertEqual((pool["workers"], pool["cache_hits"]), (0, 2))
        self.assertTrue(all(row["cached"] for row in warm if row["kind"] == "task"))

    def test_metrics_measure_tasks_with_the_cache_disabled(self):
        os.environ["GELUMPE_CACHE"] = "off"
        metrics = []
        out = parallel.run_tasks(self.tasks, self.data, 2, on_metrics=metrics.append)
        self.assertEqual(len(out), 2)
        self.assertEqual(len([row for row in metrics if row["kind"] == "task"]), 2)
        self.assertTrue(all(row["seconds"] >= 0 for row in metrics if row["kind"] == "task"))


if __name__ == "__main__":
    unittest.main()
