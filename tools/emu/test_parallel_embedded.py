# SPDX-License-Identifier: GPL-2.0-only
"""parallel.py as the Android app runs it: one process, next to a service that dates the files of the user's card."""

import os
import sys
import threading
import time
import unittest
import unittest.mock
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import check_stop  # noqa: E402
import fat32  # noqa: E402
import parallel  # noqa: E402

NOW = 1_700_000_000.0


def clocks():
    """A task: the time it sees, and the time another thread of the process sees meanwhile."""
    other = []
    t = threading.Thread(target=lambda: other.append(fat32.clock()))
    t.start()
    t.join()
    return fat32.clock(), other[0]


def where(n):
    return n, os.getpid(), parallel.shared["firmware"], id(parallel)


def endless():
    for _ in range(3000):
        check_stop.check()
        time.sleep(0.01)


class ParallelEmbeddedTest(unittest.TestCase):
    TASK = ("test_parallel_embedded", "clocks", ())

    def test_only_the_check_itself_sees_the_fixed_time(self):
        with unittest.mock.patch.object(fat32, "clock", lambda: NOW):
            self.assertEqual(parallel.run_tasks([self.TASK], {}, jobs=1), [(parallel.CARD_CLOCK, NOW)])
            self.assertEqual(fat32.clock(), NOW)

    def test_without_semaphores_the_tasks_run_in_this_process(self):
        with unittest.mock.patch.object(parallel, "ProcessPoolExecutor", side_effect=NotImplementedError("sem_open")):
            done = []
            out = parallel.run_tasks([self.TASK] * 2, {}, jobs=2, on_done=lambda i, _: done.append(i))
        self.assertEqual([r[0] for r in out], [parallel.CARD_CLOCK] * 2)
        self.assertEqual(done, [0, 1])

    def test_without_semaphores_a_cancel_ends_the_run_before_the_next_task(self):
        begun = []

        def stop(index, _):
            begun.append(index)
            raise check_stop.Stopped

        with unittest.mock.patch.object(parallel, "ProcessPoolExecutor", side_effect=NotImplementedError("sem_open")), \
                self.assertRaises(check_stop.Stopped):
            parallel.run_tasks([self.TASK] * 3, {}, jobs=2, on_done=stop)
        self.assertEqual(begun, [0])

    @unittest.skipIf(sys.version_info < (3, 14), "interpreters as workers need Python 3.14")
    def test_the_app_spreads_the_tasks_over_interpreters_of_this_process(self):
        with unittest.mock.patch.dict(os.environ, {"GELUMPE_EMBEDDED": "1"}), \
                unittest.mock.patch.object(parallel, "multiprocessing", None):
            out = parallel.run_tasks([("test_parallel_embedded", "where", (n,)) for n in range(4)], {"firmware": b"x"}, jobs=2)
        self.assertEqual([r[:3] for r in out], [(n, os.getpid(), b"x") for n in range(4)])
        self.assertNotIn(id(parallel), {r[3] for r in out}, "not in the interpreter of the service")

    @unittest.skipIf(sys.version_info < (3, 14), "interpreters as workers need Python 3.14")
    def test_a_stop_reaches_the_tasks_that_run(self):
        self.addCleanup(check_stop.request, False)
        threading.Timer(0.5, check_stop.request).start()
        start = time.monotonic()
        with unittest.mock.patch.dict(os.environ, {"GELUMPE_EMBEDDED": "1"}), self.assertRaises(check_stop.Stopped):
            parallel.run_tasks([("test_parallel_embedded", "endless", ())] * 3, {}, jobs=2)
        self.assertLess(time.monotonic() - start, 10)

    def test_an_exception_of_on_done_ends_the_run_before_the_next_task(self):
        done = []

        def stop(index, _):
            done.append(index)
            raise KeyError("cancelled")

        with self.assertRaises(KeyError):
            parallel.run_tasks([self.TASK] * 3, {}, jobs=1, on_done=stop)
        self.assertEqual(done, [0])
        self.assertEqual(parallel.shared, {})


if __name__ == "__main__":
    unittest.main()
