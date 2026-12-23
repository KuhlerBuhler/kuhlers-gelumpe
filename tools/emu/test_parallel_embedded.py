# SPDX-License-Identifier: GPL-2.0-only
"""parallel.py as the Android app runs it: one process, next to a service that dates the files of the user's card."""

import sys
import threading
import unittest
import unittest.mock
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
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
