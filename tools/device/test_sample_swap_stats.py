"""The swap watcher against a link that answers from memory made here; no device."""
import struct
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "patch"))

import sample_swap
import sample_swap_stats as stats


class Link:
    def __init__(self, states):
        self.states = list(states)
        self.reads = 0
        self.writes = 0

    memory = {}

    def read(self, address, count):
        if address != sample_swap.STATE:
            return bytes(self.memory.get(address, bytes(count)))[:count]
        self.reads += 1
        state = self.states[min(self.reads - 1, len(self.states) - 1)]
        raw = bytearray(count)
        for name, value in state.items():
            struct.pack_into("<I", raw, sample_swap.OFF[name], value)
        return bytes(raw)


class Watch(unittest.TestCase):
    def run_watch(self, states):
        t = [0.0]
        return stats.watch(Link(states), 2.0, clock=lambda: t[0], sleep=lambda s: t.__setitem__(0, t[0] + s))

    def test_reports_each_new_load_with_its_source_and_speed(self):
        on = dict(MODE=1, STAT_COUNT=4)
        card = dict(on, STAT_COUNT=5, STAT_SRC=0, STAT_BYTES=1048576, STAT_TICKS=50_000_000)
        ram = dict(on, STAT_COUNT=6, STAT_SRC=1, STAT_BYTES=1048576, STAT_TICKS=13_500_000)
        lines = self.run_watch([on, on, card, card, ram])
        self.assertEqual([l["source"] for l in lines], ["card", "ram"])
        self.assertEqual(lines[0]["mib_per_second"], 3.0)
        self.assertAlmostEqual(lines[1]["milliseconds"], 90.0)

    def test_refuses_when_the_swap_is_off(self):
        with self.assertRaises(ValueError):
            self.run_watch([dict(MODE=0)])

    def test_stops_when_the_swap_switches_itself_off(self):
        lines = self.run_watch([dict(MODE=1, STAT_COUNT=1), dict(MODE=2, STAT_COUNT=1)])
        self.assertEqual(lines, [dict(event="swap off", mode=2)])

    def test_state_report_reads_the_stop_words_with_the_swap_off(self):
        link = Link([dict(MODE=2, TSTATE=2, REQ=0xFFFFFFFF, J_SLOT=503, LASTRUN=1)])
        failed = bytearray(128)
        failed[503 // 8] |= 1 << (503 % 8)
        link.memory = {sample_swap.STATE + sample_swap.FAILED: bytes(failed),
                       sample_swap.AUX + sample_swap.AUX_WORDS["A_ROOM"]: struct.pack("<I", 1),
                       sample_swap.AUX + sample_swap.AUX_WORDS["A_BLOCKED"]: struct.pack("<I", 2),
                       sample_swap.AUX + sample_swap.AUX_WORDS["A_RETRY"]: struct.pack("<I", 3)}
        report = stats.state_report(link)
        self.assertEqual((report["MODE"], report["TSTATE"], report["J_SLOT"], report["REQ"]), (2, 2, 503, 0xFFFFFFFF))
        self.assertEqual((report["A_ROOM"], report["A_BLOCKED"], report["A_RETRY"]), (1, 2, 3))
        self.assertEqual(report["FAILED"], [503])

    def test_offline_plan_sends_nothing(self):
        self.assertIsNone(stats.main([]))


if __name__ == "__main__":
    unittest.main()
