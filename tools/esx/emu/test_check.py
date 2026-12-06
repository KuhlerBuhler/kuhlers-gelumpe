# SPDX-License-Identifier: GPL-2.0-only
"""The check of a patched OS of the ESX-1 (check.py), as the Electribe 2's test_check_overlaps, test_check_foreign and
the check part of test_check_shards: the header and its word sum, the start phase and its exceptions, a foreign patch
without it, the start scenarios, the kill switch and the DSP once, the cases of the kill switch in task order, shards that join to the
unsharded result, the whole result kept where the task cache is off. Without firmware on stand-in task results; with
the own firmware (ESX_FW_DIR) a copy equal to the base, one with a changed byte of start code, one with a broken word
sum and one with an allowed change of start data. Without ESX_FW_DIR those cases are skipped, with ESX_EMU_REQUIRED=1
that is a failure. The firmware cases keep their task results in a temporary folder."""

import importlib
import json
import os
import struct
import tempfile
import unittest
from unittest import mock

import bootmap
import check
import check_shards
import firmware
import kill_switch_cases
import startmodes
from test_timer import korg

FOLDER = os.environ.get("ESX_FW_DIR")
START_PHASE_CHECKS = check.start_phase_checks
REQUIRED = os.environ.get("ESX_EMU_REQUIRED") == "1"
I, H = bootmap.IMAGE, check.HEADER
EVERYWHERE = [(0, 1 << 40)]
# The ways that start the OS in Korg's OS 1.02 (measured: docs/messungen/2026-12-02-esx-startphase.md).
OS_WAYS = {"normal", "normal_blank", "start_mode:normal", "start_mode:SHIFT", "start_mode:PATTERN+SAMPLE",
           "start_mode:REC+PartEdit", "start_mode:SysVerUp", "kill_switch"}
KS = kill_switch_cases.spec


def bss(payload=None):
    return korg(b"BSS ", bytes(check.PAYLOAD) if payload is None else payload)


def with_sum(data):
    """The file with its last word set so that the 32-bit words add up to 0 again."""
    data = bytearray(data)
    total = sum(struct.unpack(f">{len(data) // 4}I", data)) & 0xFFFFFFFF
    last = int.from_bytes(data[-4:], "big")
    data[-4:] = ((last - total) & 0xFFFFFFFF).to_bytes(4, "big")
    return bytes(data)


class Header(unittest.TestCase):
    def test_the_header_must_stay_and_the_words_add_up_to_0(self):
        base = bss()
        self.assertTrue(check.header_check(base, base)[0])
        changed = bytearray(base)
        changed[12] ^= 1                                  # the version
        ok, detail = check.header_check(base, with_sum(changed))
        self.assertFalse(ok)
        self.assertIn("Kopf", detail)
        broken = bytearray(base)
        broken[H + 4] ^= 1
        ok, detail = check.header_check(base, bytes(broken))
        self.assertFalse(ok)
        self.assertIn("ergeben 0x", detail)


class StartPhase(unittest.TestCase):
    def test_changed_runs_are_file_offsets_behind_the_header(self):
        base = bytes(check.PAYLOAD)
        patched = bytearray(base)
        patched[0x10:0x13] = b"abc"
        patched[-1] = 1
        self.assertEqual(check.changed_runs(base, bytes(patched)), [[H + 0x10, 3], [H + check.PAYLOAD - 1, 1]])

    def test_a_run_is_where_the_os_has_it_in_ram(self):
        ranges = [(I + 0x1000, I + 0x1004)]
        self.assertEqual(check.overlaps([(H + 0x1002, 4)], ranges), [[H + 0x1002, 2]])
        self.assertEqual(check.overlaps([(H + 0x1004, 4)], ranges), [])

    def test_only_the_uncovered_parts_are_left(self):
        self.assertEqual(check.overlaps([(0x100, 8)], EVERYWHERE, [(0x102, 2)]), [[0x100, 2], [0x104, 4]])
        self.assertEqual(check.overlaps([(0x180bcf, 0x1f)], EVERYWHERE, [(0x180b7c, 0x5c), (0x180bd8, 0x20)]), [])

    def test_a_change_in_start_code_fails_unless_the_patch_names_it(self):
        ranges = {"code": EVERYWHERE, "data": []}
        fails = check.start_phase_checks([(0x1100, 4)], ranges, [], [])
        self.assertEqual([(c["id"], c["ok"], c["detail"]) for c in fails],
                         [("start_phase", False, {"code": [["0x1100", 4]], "data": []})])
        named = check.start_phase_checks([(0x1100, 4)], ranges, [], [(0x1100, 4)])
        self.assertEqual([(c["id"], c["ok"]) for c in named], [("start_phase", True), ("start_phase_exceptions", True)])

    def test_allowed_data_and_allowed_code_both_count_for_data(self):
        ranges = {"code": [], "data": EVERYWHERE}
        self.assertTrue(check.start_phase_checks([(0x200, 2)], ranges, [(0x200, 2)], [])[0]["ok"])
        self.assertTrue(check.start_phase_checks([(0x200, 2)], ranges, [], [(0x200, 2)])[0]["ok"])

    def test_a_foreign_patch_has_no_start_phase_check(self):
        ranges = {"code": EVERYWHERE, "data": EVERYWHERE}
        self.assertEqual(check.start_phase_checks([(0x1100, 4)], ranges, [], [], foreign=True), [])


def with_kill_switch():
    """A made-up copy whose init calls the kill switch's code: the provider in it, as check.py sees it."""
    payload = bytearray(check.PAYLOAD)
    at = KS.KEY_INIT_WORD - I
    payload[at:at + 4] = KS.CODE_AT.to_bytes(4, "big")
    return with_sum(bss(bytes(payload)))


def scenario(name, uploads=None, mode=None, asserts=(), events=None, kill=None):
    """A stand-in scenario_task result as Korg's OS 1.02 gives it."""
    os_way = name in OS_WAYS
    if events is None:
        events = {"start_mode": 37.9, **({"os_entry": 250.2, "main_screen": 2237.2} if os_way else {})}
    if uploads is None:
        uploads = [2123.4] if os_way and name != "start_mode:SHIFT" else []
    return {"blocks": {I + 0x600: 4}, "image_read": bytes(bootmap.IMAGE_SIZE), "events_ms": events,
            "panel": {"mode": bootmap.expected_modes().get(name, 0) if mode is None else mode, "keys": [], "kill": kill},
            "asserts": list(asserts), "dsp_uploads_ms": uploads}


DSP = [{"id": "dsp:start_reaches_the_dsp", "ok": True, "detail": ""}, {"id": "dsp:transfers_are_well_formed", "ok": True, "detail": ""}]
KILL_CASES = [[{"id": "killswitch:armed", "ok": True, "detail": ""}], [{"id": "killswitch:next_start", "ok": True, "detail": ""}]]


class Checks(unittest.TestCase):
    """check.check on stand-in task results: no firmware, no core."""

    def setUp(self):
        for p in (mock.patch.object(check_shards, "source_identity", return_value="source"),
                  mock.patch.object(check, "load_error", return_value=None)):
            p.start()
            self.addCleanup(p.stop)
        self.changes = {}

    def fake_run(self, tasks, *args, **kwargs):
        self.tasks = tasks
        return [DSP if t[0] == "dsp_cases" else KILL_CASES[t[2][0]] if t[0] == "kill_switch_cases"
                else self.changes.get(t[2][0], scenario(t[2][0])) for t in tasks]

    def run_check(self, **options):
        image = bss()
        with mock.patch.dict(os.environ, {"GELUMPE_CACHE": "off"}), mock.patch.object(check.parallel, "run_tasks", self.fake_run):
            return check.check(image, options.pop("patched", image), b"BFS", None, **options)

    def test_every_way_passes_and_the_report_has_the_core_ids(self):
        result = self.run_check()
        ids = [c["id"] for c in result["checks"]]
        self.assertTrue(result["ok"], [c for c in result["checks"] if not c["ok"]])
        self.assertEqual(ids, ["header", "boot:normal"] + [f"start_mode:{w[0]}" for w in startmodes.WAYS]
                         + ["kill_switch", "dsp_boot_once", "start_phase", "dsp:start_reaches_the_dsp", "dsp:transfers_are_well_formed"])
        self.assertLessEqual(set(check.CORE), set(ids))
        self.assertEqual(result["changed"], [])

    def test_with_an_own_nand_the_new_one_boots_too(self):
        result = self.run_check(boot_nand=b"own")
        boot = {c["id"]: c["detail"] for c in result["checks"] if c["id"].startswith("boot:")}
        self.assertEqual(boot, {"boot:normal": "bootet bis zur Hauptschleife mit dem eigenen NAND",
                                "boot:normal_blank": "bootet bis zur Hauptschleife mit einem neuen NAND"})

    def test_the_dsp_once_on_every_way_into_the_os_never_on_the_bootloaders(self):
        for name, uploads in (("start_mode:PATTERN+SAMPLE", [1.0, 2.0]), ("start_mode:SysVerUp", []),
                              ("start_mode:FlsVerUp", [1.0]), ("start_mode:SHIFT", [1.0])):
            with self.subTest(name=name):
                self.changes = {name: scenario(name, uploads)}
                entry = next(c for c in self.run_check()["checks"] if c["id"] == "dsp_boot_once")
                self.assertFalse(entry["ok"])
                self.assertEqual(entry["detail"], {name: uploads})

    def test_a_way_into_the_os_gets_to_its_main_loop_and_no_other_way_goes_into_the_os(self):
        bootloader = {"start_mode": 37.9}
        into_the_os = {"start_mode": 37.9, "os_entry": 250.2}
        for name, events, uploads, failed in (
                ("start_mode:PATTERN+SAMPLE", bootloader, [], ["start_mode:PATTERN+SAMPLE", "dsp_boot_once"]),
                ("start_mode:SHIFT", into_the_os, [], ["start_mode:SHIFT"]),
                ("start_mode:SysVerUp", into_the_os, [2136.8], ["start_mode:SysVerUp"]),
                ("start_mode:FlsVerUp", {**into_the_os, "main_screen": 2237.2}, [], ["start_mode:FlsVerUp"])):
            with self.subTest(name=name):
                self.changes = {name: scenario(name, uploads, events=events)}
                result = self.run_check()
                self.assertEqual([c["id"] for c in result["checks"] if not c["ok"]], failed)
                self.assertFalse(result["ok"])
        self.assertEqual({n for n in bootmap.scenario_names(b"own") if check.into_os(n)}, OS_WAYS)

    def test_a_way_that_chose_another_mode_or_asserted_fails(self):
        self.changes = {"start_mode:ND VerUp": scenario("start_mode:ND VerUp", mode=0),
                        "normal": scenario("normal", asserts=[{"kind": "fault"}])}
        failed = [c["id"] for c in self.run_check()["checks"] if not c["ok"]]
        self.assertEqual(failed, ["boot:normal", "start_mode:ND VerUp"])

    def test_the_kill_switch_is_a_normal_start_and_with_the_provider_its_word_holds_0(self):
        self.changes = {"kill_switch": scenario("kill_switch", kill="other")}
        result = self.run_check()
        entry = next(c for c in result["checks"] if c["id"] == "kill_switch")
        self.assertEqual((entry["ok"], entry["detail"]), (True, "mit STOP/CANCEL gehalten normaler Start bis zur Hauptschleife, ohne Notschalter in der Kopie"))
        self.changes = {"kill_switch": scenario("kill_switch", kill="held")}
        entry = next(c for c in self.run_check(patched=with_kill_switch())["checks"] if c["id"] == "kill_switch")
        self.assertEqual((entry["ok"], entry["detail"]), (True, "mit STOP/CANCEL gehalten normaler Start bis zur Hauptschleife, das Wort des Notschalters ist 0"))
        for bad in (scenario("kill_switch", kill="armed"), scenario("kill_switch", kill="other"), scenario("kill_switch", kill=None),
                    scenario("kill_switch", mode=2, kill="held"),
                    scenario("kill_switch", kill="held", events={"start_mode": 37.9, "os_entry": 250.2})):
            with self.subTest(panel=bad["panel"], events=bad["events_ms"]):
                self.changes = {"kill_switch": bad}
                entry = next(c for c in self.run_check(patched=with_kill_switch())["checks"] if c["id"] == "kill_switch")
                self.assertFalse(entry["ok"])
                self.assertNotRegex(entry["detail"], "0x", "the word itself is never in the report")
        self.changes = {"kill_switch": scenario("kill_switch", kill="other")}
        entry = next(c for c in self.run_check(patched=with_kill_switch())["checks"] if c["id"] == "kill_switch")
        self.assertEqual(entry["detail"], "mit STOP/CANCEL gehalten normaler Start bis zur Hauptschleife, das Wort des "
                                          "Notschalters ist weder 0 noch scharf", "the provider's code did not write it")

    def test_the_kill_word_is_reported_as_what_it_says_never_as_its_value(self):
        self.assertEqual([KS.word_state(w) for w in (KS.ARMED, 0, 0x12345678, None)], ["armed", "held", "other", None])
        self.assertEqual([kill_switch_cases.word_text(s) for s in ("armed", "held", "other", None)],
                         ["scharf", "0", "weder 0 noch scharf", "keine Hauptschleife"])

    def test_a_copy_with_the_provider_runs_its_cases_first_and_they_come_back_in_task_order(self):
        result = self.run_check(patched=with_kill_switch())
        self.assertEqual([t[0] for t in self.tasks[:3]], ["kill_switch_cases", "kill_switch_cases", "dsp_cases"])
        ids = [c["id"] for c in result["checks"]]
        self.assertEqual(ids[ids.index("start_phase") + 1:], ["killswitch:armed", "killswitch:next_start",
                                                              "dsp:start_reaches_the_dsp", "dsp:transfers_are_well_formed"])
        for options in ({"quick": True}, {"cases": []}):
            with self.subTest(options=options):
                self.run_check(patched=with_kill_switch(), **options)
                self.assertNotIn("kill_switch_cases", [t[0] for t in self.tasks], "--quick runs no cases")
        partial = self.run_check(patched=with_kill_switch(), cases=["kill_switch_cases"])
        self.assertEqual(partial["checks"][-1]["id"], "partial")
        self.run_check()
        self.assertNotIn("kill_switch_cases", [t[0] for t in self.tasks], "no provider, no cases")
        self.assertEqual(check.CASE_MODULES, ("kill_switch_cases",))
        self.assertTrue(kill_switch_cases.has_hooks(with_kill_switch()))
        self.assertFalse(kill_switch_cases.has_hooks(bss()))

    def test_quick_and_an_empty_case_list_say_so(self):
        for options in ({"quick": True}, {"cases": []}):
            with self.subTest(options=options):
                self.assertEqual(self.run_check(**options)["checks"][-1]["id"], "quick")
        self.assertEqual(check.case_list(""), [])
        with self.assertRaises(check.argparse.ArgumentTypeError):
            check.case_list("menu_cases")

    def test_a_copy_the_emulator_cannot_load_fails_without_a_boot(self):
        broken = bytearray(bss())
        broken[H + 8] ^= 1
        with mock.patch.object(check, "load_error", return_value="die Wörter ergeben nicht 0"), \
                mock.patch.object(check.parallel, "run_tasks", side_effect=AssertionError("a boot ran")):
            result = check.check(bss(), bytes(broken), b"BFS")
        self.assertEqual([(c["id"], c["ok"]) for c in result["checks"]], [("header", False), ("boot:normal", False)])
        self.assertEqual(result["changed"], [["0x28", 1]])
        self.assertFalse(result["ok"])

    def test_shards_join_to_the_unsharded_result_and_the_join_runs_nothing(self):
        ordinary = self.run_check()
        parts = [self.run_check(shard=(i, 2)) for i in range(1, 3)]
        self.assertTrue(all(p["passed"] and p["format"] == "gelumpe-check-shard" for p in parts))
        self.assertEqual(sum(len(p["tasks"]) for p in parts), len(bootmap.scenario_names(None)) + len(check.DSP_GROUPS))
        with mock.patch.object(check.parallel, "run_tasks", side_effect=AssertionError("join ran a task")):
            merged = check.check(bss(), bss(), b"BFS", reports=json.loads(json.dumps(parts)))
        self.assertEqual(merged, ordinary)
        with self.assertRaises(ValueError):
            check.check(bss(), bss(), b"BFS", allow=[(0x100, 2)], reports=parts)

    def test_a_foreign_patch_keeps_every_check_but_the_start_phase_and_joins_only_with_foreign_shards(self):
        own = [c["id"] for c in self.run_check()["checks"]]
        foreign = self.run_check(foreign=True)
        self.assertEqual([c["id"] for c in foreign["checks"]], [i for i in own if i != "start_phase"])
        self.assertTrue(foreign["ok"])
        parts = {flag: [self.run_check(foreign=flag, shard=(i, 2)) for i in range(1, 3)] for flag in (False, True)}
        with mock.patch.object(check.parallel, "run_tasks", side_effect=AssertionError("join ran a task")):
            self.assertEqual(check.check(bss(), bss(), b"BFS", foreign=True, reports=parts[True]), foreign)
            with self.assertRaises(ValueError):
                check.check(bss(), bss(), b"BFS", foreign=True, reports=parts[False])
            with self.assertRaises(ValueError):
                check.check(bss(), bss(), b"BFS", reports=parts[True])

    def test_without_the_task_cache_the_whole_result_is_kept_for_the_same_files(self):
        """The app's frozen service has no task cache (taskcache.enabled): as on the Electribe 2, the result of a check is
        kept whole (bootcache.cached_result), per files, NAND and kind of check, in a temporary folder here."""
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        runs = []

        def run(*args, **kwargs):
            runs.append(args)
            return {"ok": True, "checks": [{"id": "header", "ok": True, "detail": "Kopf gleich"}], "changed": []}

        with mock.patch.dict(os.environ, {"GELUMPE_CACHE_DIR": folder.name, "GELUMPE_CACHE": ""}), \
                mock.patch.object(check.bootcache.cachefiles, "_memory", {}), \
                mock.patch.object(check.taskcache, "enabled", return_value=False), mock.patch.object(check, "_check", run):
            first = check.check(bss(), bss(), b"BFS", boot_nand=b"own")
            self.assertEqual(check.check(bss(), bss(), b"BFS", boot_nand=b"own"), first)
            self.assertEqual(len(runs), 1, "the same files ask once")
            for options in ({"quick": True}, {"foreign": True}, {"boot_nand": b"other"}, {"allow": [(0x100, 2)]},
                            {"bds": b"BDS"}):
                with self.subTest(options=options):
                    check.check(bss(), bss(), b"BFS", **{"boot_nand": b"own", **options})
            self.assertEqual(len(runs), 6, "each kind of check and each input has its own result")
            with mock.patch.object(check.taskcache, "enabled", return_value=True):
                check.check(bss(), bss(), b"BFS", boot_nand=b"own")
            self.assertEqual(len(runs), 7, "with the task cache the tasks are kept, not the result")

    def test_a_shard_measures_its_partition(self):
        part = self.run_check(shard=(1, 4))
        partition = part["metrics"][0]
        self.assertEqual((partition["kind"], partition["index"], partition["count"], partition["tasks"]),
                         ("partition", 1, 4, len(part["tasks"])))

    def test_a_boot_result_travels_as_ranges_without_bytes(self):
        task = ("bootmap", "scenario_task", ("normal",))
        result = scenario("normal")
        result["image_read"] = bytes([0, 1, 1]) + bytes(bootmap.IMAGE_SIZE - 3)
        part = check_shards.report("identity", [task], 1, 1, [result])
        self.assertNotIn("image_read", part["tasks"][0]["result"])
        self.assertEqual(part["tasks"][0]["result"]["read_ranges"], [[1, 3]])
        self.assertEqual(check_shards.join("identity", [task], json.loads(json.dumps([part])), read_size=bootmap.IMAGE_SIZE),
                         [result])

    def test_the_weights_cover_every_task(self):
        # weights_for gives a task the profile does not know the largest known weight; so every task has to be in it, the
        # cases of every CASE_MODULES module as check.py queues them for a copy with its patch included. A row with
        # "samples": 0 is a stand-in until the next profile (tools/emu/shard_weights.py), which drops any task it did not
        # measure, so this test fails then until the task ran.
        key = check.shard_weights.task_key
        known = {key(row["task"]) for row in json.loads(check.WEIGHTS.read_text())["tasks"]}
        cases = [(name, "cases_task", (i,)) for name in check.CASE_MODULES
                 for i in range(len(importlib.import_module(name).GROUPS))]
        self.assertTrue(cases)
        for nand in (None, b"own"):
            with self.subTest(nand=nand):
                tasks = cases + [("dsp_cases", "cases_task", (i,)) for i in range(len(check.DSP_GROUPS))]
                tasks += [("bootmap", "scenario_task", (n,)) for n in bootmap.scenario_names(nand)]
                self.assertEqual({key(t) for t in tasks} - known, set())
                weights = check.shard_weights.weights_for(tasks, check.WEIGHTS)
                self.assertEqual(len(weights), len(tasks))
                self.assertTrue(all(type(w) is int and w > 0 for w in weights))


class FirmwareFolder(unittest.TestCase):
    """--fw-dir gives the bootloader and the DSP program; a .BSS there, also the copy beside the original, is not used."""

    def folder(self, *names):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        for name in names:
            kind = name.rsplit(".", 1)[1].encode() + b" "
            with open(os.path.join(d.name, name), "wb") as f:
                f.write(korg(kind, name.encode().ljust(16, b"\0")))
        return d.name

    def main(self, folder, *more):
        """check.main as the documented call, with the copy beside the original; check.check itself does not run."""
        argv = ["check.py", "--base", os.path.join(folder, "ESX0102N.BSS"), "--patched", os.path.join(folder, "NEU.BSS"),
                "--fw-dir", folder, *more]
        with mock.patch.object(check.sys, "argv", argv), mock.patch.object(check.lifetime, "load_gate"), \
                mock.patch.object(check.lifetime, "exit_with_parent"), mock.patch.object(check.bootcache, "prune"), \
                mock.patch.object(check, "check", return_value={"ok": True, "checks": [], "changed": []}) as run, \
                mock.patch("sys.stdout"), mock.patch("sys.stderr") as err:
            code = check.main()
        return code, run, "".join(c.args[0] for c in err.write.call_args_list)

    def test_the_bootloader_and_the_dsp_program_come_from_the_folder_beside_two_bss(self):
        folder = self.folder("ESX0101F.BFS", "ESX0102N.BSS", "NEU.BSS", "ESX0102D.BDS")
        code, run, _ = self.main(folder)
        self.assertEqual(code, 0)
        bfs, bds = run.call_args.args[2:4]
        self.assertEqual((bfs[32:44], bds[32:44]), (b"ESX0101F.BFS", b"ESX0102D.BDS"))
        self.assertFalse(run.call_args.kwargs["foreign"])
        self.assertTrue(self.main(folder, "--foreign")[1].call_args.kwargs["foreign"], "--foreign reaches the check")

    def test_a_folder_without_a_bootloader_is_a_message_not_a_traceback(self):
        code, run, err = self.main(self.folder("ESX0102N.BSS", "ESX0102D.BDS"))
        self.assertEqual(code, 1)
        run.assert_not_called()
        self.assertIn("braucht eine .BFS-Datei", err)


class OwnFirmware(unittest.TestCase):
    """With the own firmware: copies of the user's .BSS, made in a temporary folder and gone after."""

    def setUp(self):
        if not FOLDER:
            if REQUIRED:
                self.fail("ESX_EMU_REQUIRED=1 but no ESX_FW_DIR")
            self.skipTest("no ESX_FW_DIR")
        self.fw = firmware.Firmware.find(FOLDER)
        self.bfs, self.base, self.bds = self.fw.files()
        cache = tempfile.TemporaryDirectory()
        self.addCleanup(cache.cleanup)
        env = mock.patch.dict(os.environ, {"GELUMPE_CACHE_DIR": cache.name})
        env.start()
        self.addCleanup(env.stop)
        self.seen = []
        spy = mock.patch.object(check, "start_phase_checks", side_effect=self.spy)
        spy.start()
        self.addCleanup(spy.stop)

    def spy(self, runs, ranges, allow, allow_code, foreign=False):
        self.seen.append(ranges)
        return START_PHASE_CHECKS(runs, ranges, allow, allow_code, foreign)

    def check(self, patched, **options):
        return check.check(self.base, patched, self.bfs, self.bds, **options)

    def patched(self, changes):
        """The base with bytes changed ({file offset: byte}) and the last word of the file holding the word sum."""
        data = bytearray(self.base)
        for at, value in changes.items():
            data[at] = value
        return with_sum(data)

    def test_the_base_itself_passes_and_its_shards_join_to_the_same(self):
        result = self.check(self.base)
        self.assertEqual([c for c in result["checks"] if not c["ok"]], [])
        self.assertTrue(result["ok"])
        self.assertLessEqual(set(check.CORE), {c["id"] for c in result["checks"]})
        parts = [self.check(self.base, shard=(i, 2)) for i in range(1, 3)]
        self.assertTrue(all(p["passed"] for p in parts))
        self.assertEqual(self.check(self.base, reports=json.loads(json.dumps(parts))), result)

    def test_a_changed_byte_of_start_code_fails_the_start_phase_and_is_named(self):
        entry = firmware.identify(self.fw).value("os_entry")    # the OS's first instruction
        at = entry - I + H
        result = self.check(self.patched({at: self.base[at] ^ 0x01}))
        phase = next(c for c in result["checks"] if c["id"] == "start_phase")
        self.assertFalse(phase["ok"])
        self.assertIn([f"0x{at:x}", 1], phase["detail"]["code"])

    def test_a_broken_word_sum_fails_the_header(self):
        broken = bytearray(self.base)
        broken[H] ^= 0x01
        with mock.patch.object(check.parallel, "run_tasks", side_effect=AssertionError("a boot ran")):
            result = self.check(bytes(broken))
        header = result["checks"][0]
        self.assertEqual((header["id"], header["ok"]), ("header", False))
        self.assertIn("ergeben 0x", header["detail"])
        self.assertFalse(result["ok"])

    def test_an_allowed_change_of_start_data_passes(self):
        # A text the OS shows while it starts from a new NAND: the R of "Recovery" in small.
        at = self.base.index(b"Recovery", H)
        result = self.check(self.patched({at: ord("r")}), allow=[(at, len("Recovery"))])
        self.assertEqual([c for c in result["checks"] if not c["ok"]], [])
        self.assertTrue(any(s <= I + at - H < e for s, e in self.seen[-1]["data"]), "the text is read in the start phase")
        self.assertIn([f"0x{at:x}", 1], result["changed"])
        self.assertFalse(START_PHASE_CHECKS([[at, 1]], self.seen[-1], [], [])[0]["ok"], "without --allow it fails")


if __name__ == "__main__":
    unittest.main()
