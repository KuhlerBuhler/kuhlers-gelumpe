# SPDX-License-Identifier: GPL-2.0-only
"""Checks a patched OS of the ESX-1 has to pass in the emulator before it is handed out, as tools/emu/check.py does for
the Electribe 2 (docs/esx-emulator.md, "Startphase und Prüfung vor dem Export").

Only the patched copy is booted. A changed byte that affects the start is itself executed or read on the way, so it
shows up in the start phase of the patched copy; one that is never reached cannot change the start.

    tools/emu/.venv/bin/python tools/esx/emu/check.py --base ESX0102N.BSS --patched NEW.BSS --fw-dir /path/to/firmware
        [--nand own.nand] [--boot-nand own.nand] [--allow 0x2F4:8] [--allow-code 0x1A2C:4] [--foreign]

--fw-dir is the folder with the bootloader (.BFS) and the DSP program (.BDS) the copy starts with; a .BSS there is
not used, so the copy may lie beside the original. Every start puts the copy into its NAND first, as the emulator does
with a NAND file (Machine.put_firmware). --boot-nand is a user's own internal NAND for the start scenarios only; the DSP cases run on the --nand one (a new NAND
made from the firmware without), as on the Electribe 2.

--quick runs only the start scenarios (the kill switch among them) and the DSP interface; --cases runs them and the cases
of the named modules (CASE_MODULES), an empty --cases is --quick. A quick or partial result is never a full check.

--allow is data of the copy that may be read at start (file offset and length). --allow-code is an explicit exception
to the start phase rule: start-phase code a patch replaces on purpose. Every exception is listed in the result.
--foreign is for a patch that is not ours (IPS, bsdiff), as on the Electribe 2: it changes start code by nature and says
nothing about it, so the start phase is not checked at all; every other check, the boots included, stays. Every
copy, also with --quick, has to pass the DSP interface cases (dsp_cases.py). While it runs, check.py writes one JSON line
{"progress": ...} per finished task to stderr (tools/emu/progress.py); stdout is only the result.

The kill switch is STOP/CANCEL held from power on (tools/esx/patch/kill_switch.py): every copy has to start with it as
without it, and with the provider in the copy its kill word must hold 0 (`kill_switch`, a scenario of bootmap.py).

What the Electribe 2's check has and this one has not: --flash and --hardware (one ESX-1, its NAND is --nand),
"dsp_stream" (the DSP program is a file of its own, the .BDS; a .BSS holds none), the update offer and the panel update
(the bootloader's start modes ND VerUp and Pannel here).
"""

import argparse
import hashlib
import json
import struct
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.append(str(Path(__file__).resolve().parents[2] / "emu"))   # what the check shares with the Electribe 2

import bootcache  # noqa: E402
import check_shards  # noqa: E402
import firmware  # noqa: E402
import lifetime  # noqa: E402
import parallel  # noqa: E402
import progress as progress_lib  # noqa: E402
import shard_weights  # noqa: E402
import taskcache  # noqa: E402
from bootmap import IMAGE, IMAGE_SIZE, combine, expected_modes, scenario_names  # noqa: E402
from dsp_cases import GROUPS as DSP_GROUPS  # noqa: E402
from kill_switch_cases import GROUPS as KILLSWITCH_GROUPS, has_hooks as has_killswitch, word_text  # noqa: E402

HEADER = firmware.HEADER
PAYLOAD = IMAGE_SIZE - HEADER          # the OS with its header is 0x1000 sectors (Firmware.os_sectors)
ROOT = Path(__file__).resolve().parents[3]
WEIGHTS = Path(__file__).with_name("shard-weights.json")     # shard_weights.py's profile of the ESX-1's tasks
# The ids every full report has: what CORE in tools/patch/check_sets.mjs is for the Electribe 2, whose "dsp_stream" has no
# counterpart here.
CORE = ("header", "boot:normal", "kill_switch", "dsp_boot_once", "start_phase")
# The start with SHIFT held takes the DSP program from the card (start mode 0 with the flag 0x0C01FBC4); the scenarios
# have no card in the slot, and the OS then gets to its main loop without booting the DSP (gemessen im Emulator).
DSP_FROM_CARD = ("start_mode:SHIFT",)
# The start modes that start the OS: 0 (normal, also with SHIFT), 4 (PATTERN+SAMPLE), 9 (REC+PartEdit) and 17
# (SysVerUp); every other way stays in the bootloader (gemessen im Emulator,
# docs/messungen/2026-12-02-esx-startphase.md, "Startwege"). The Electribe 2 needs no such list: every way of it starts
# its app and boots the DSP.
OS_MODES = (0, 4, 9, 17)


def header_check(base, patched):
    """(ok, detail): the 32-byte header is the base's, and the 32-bit words of the copy add up to 0 as firmware.py and
    the bootloader's update (0x0C00808A) want them."""
    same = base[:HEADER] == patched[:HEADER]
    total = sum(struct.unpack(f">{len(patched) // 4}I", patched)) & 0xFFFFFFFF
    if same and not total:
        return True, "der 32-Byte-Kopf der .BSS ist unverändert, ihre 32-Bit-Wörter ergeben 0"
    return False, "; ".join(([] if same else ["der 32-Byte-Kopf der .BSS ist geändert"])
                            + ([] if not total else [f"die 32-Bit-Wörter der .BSS ergeben 0x{total:08x}, nicht 0"]))


def into_os(name):
    """Whether a scenario's way starts the OS; normal and normal_blank are start mode 0."""
    return expected_modes().get(name, 0) in OS_MODES


def start_files(folder):
    """The bytes of the bootloader (.BFS) and of the DSP program (.BDS, None without one) in `folder`, each checked as
    firmware.read_part checks it. A .BSS there is not looked at: the copy is --patched and may lie beside the
    original."""
    found = firmware.find_files(folder, ("BFS", "BDS"))
    if not found["BFS"]:
        raise firmware.FirmwareError(f"{Path(folder)} braucht eine .BFS-Datei.")
    out = []
    for kind, path in found.items():
        data = path.read_bytes() if path else None
        if data is not None:
            firmware.read_part(data, kind, path.name, path)
        out.append(data)
    return tuple(out)


def load_error(bfs, patched, bds):
    """Why the emulator cannot start the copy (the word sum, the places of the profile), or None."""
    try:
        firmware.identify(firmware.Firmware.from_bytes(bfs, patched, bds))
    except ValueError as error:                       # FirmwareError, ProfileError
        return str(error)
    return None


def changed_runs(base, patched):
    """Changed bytes as [file offset, length] runs."""
    runs, i = [], 0
    while i < PAYLOAD:
        if base[i] != patched[i]:
            j = i
            while j < PAYLOAD and base[j] != patched[j]:
                j += 1
            runs.append([HEADER + i, j - i])
            i = j
        else:
            i += 1
    return runs


def overlaps(runs, ranges, allow=()):
    """Parts of the runs (file offsets) inside the ranges (RAM, [start, end)), minus allowed file spans."""
    hits = []
    for file, length in runs:
        lo, hi = IMAGE + file - HEADER, IMAGE + file - HEADER + length
        for s, e in ranges:
            a, b = max(lo, s), min(hi, e)
            if a >= b:
                continue
            # A hit may cross from one allowed span into the next; only what no span covers is left.
            left = [(a - IMAGE + HEADER, b - IMAGE + HEADER)]
            for at, n in allow:
                left = [piece for fa, fb in left
                        for piece in ((fa, min(fb, at)), (max(fa, at + n), fb)) if piece[0] < piece[1]]
            hits.extend([fa, fb - fa] for fa, fb in left)
    return hits


def check(base, patched, bfs, bds=None, nand=None, allow=(), allow_code=(), jobs=None, progress=None, quick=False,
          boot_nand=None, cases=None, shard=None, reports=None, metrics=None, foreign=False):
    """base and patched are whole .BSS files, bfs and bds the files of the bootloader and the DSP program the copy starts
    with, nand and boot_nand raw images of the internal NAND or None. Returns {ok, checks, changed}. `boot_nand` is the
    NAND the start scenarios boot from (default `nand`); the DSP cases run on `nand`. `cases` (names of case modules)
    runs only the cases of these modules; an empty list is the same as `quick`. `foreign` (a patch that is not ours)
    leaves out the start phase check.

    The boots it needs do not depend on each other and run side by side (parallel.py). Each task's result is kept with
    the files it used (taskcache.py), so an unchanged copy is not checked twice and a change runs only the tasks it
    touches; where that cache is off (the app's frozen service) the whole result is kept for the same files and the same
    emulator source (bootcache.py), and then `progress` hears nothing, as on the Electribe 2. `progress(snapshot)` is
    called when the run starts and after every finished task (progress.py)."""
    if len(base) != HEADER + PAYLOAD or len(patched) != HEADER + PAYLOAD:
        raise ValueError("a .BSS has a 32-byte header and 0x1FFFE0 bytes of content")
    if shard is not None or reports is not None or metrics is not None or taskcache.enabled():
        # each task is kept with the files it used (taskcache.py); the rest of the check is quick
        return _check(base, patched, bfs, bds, nand, allow, allow_code, jobs, progress, quick, boot_nand, cases, shard,
                      reports, metrics, foreign)
    kind = "check-quick" if quick or cases == [] else "check" if cases is None else "check-cases:" + ",".join(sorted(cases))
    kind += ":foreign" if foreign else ""
    return bootcache.cached_result(
        kind, (bytes(base), bytes(patched), bytes(bfs), bytes(bds) if bds else b"", bytes(nand) if nand else b"",
               sorted(map(tuple, allow)), sorted(map(tuple, allow_code)))
        + ((bytes(boot_nand),) if boot_nand is not None else ()),
        lambda: _check(base, patched, bfs, bds, nand, allow, allow_code, jobs, progress, quick, boot_nand, cases,
                       foreign=foreign))


def start_phase_checks(runs, ranges, allow, allow_code, foreign=False):
    """The start phase check and its listed exceptions. A foreign patch (not ours) gets none: it changes start code by
    nature, and whether that copy starts the boots above already say."""
    if foreign:
        return []
    code = overlaps(runs, ranges["code"], allow_code)
    data = overlaps(runs, ranges["data"], [*allow, *allow_code])
    checks = [{"id": "start_phase", "ok": not code and not data,
               "detail": "keine Änderung in Code oder Daten der Startphase" if not code and not data else
               {"code": [[f"0x{a:x}", n] for a, n in code], "data": [[f"0x{a:x}", n] for a, n in data]}}]
    if allow_code:
        checks.append({"id": "start_phase_exceptions", "ok": True, "detail": "ausdrücklich erlaubt, im Patch begründet: "
                       + ", ".join(f"0x{at:x}+{n}" for at, n in allow_code)})
    return checks


def _check(base, patched, bfs, bds, nand, allow, allow_code, jobs, progress=None, quick=False, boot_nand=None, cases=None,
           shard=None, reports=None, metrics=None, foreign=False):
    """base and patched are whole .BSS files. Returns {ok, checks, changed}. `quick` runs only what keeps the device
    safe: the start scenarios (normal start, start from a new NAND, every start mode, the kill switch, DSP once, start
    phase) and the DSP interface (dsp_cases.py), not the cases of the patches. `cases` limits the cases to these modules
    (CASE_MODULES); an empty list is `quick`."""
    if cases is not None and not cases:
        quick = True
    checks = []

    def add(name, ok, detail):
        checks.append({"id": name, "ok": bool(ok), "detail": detail})

    add("header", *header_check(base, patched))
    runs = changed_runs(base[HEADER:], patched[HEADER:])
    error = load_error(bfs, patched, bds)
    if error is not None:
        # A copy the emulator cannot load does not start: the boots would not tell more.
        add("boot:normal", False, f"die Kopie lässt sich nicht laden, also nicht starten: {error}")
        return {"ok": False, "checks": checks, "changed": [[f"0x{a:x}", n] for a, n in runs]}
    want = lambda has: not quick and (cases is None or has.__module__ in cases) and has(patched)
    # longest first: the cases of the patches (CASE_MODULES), then the DSP interface and the start scenarios
    tasks = []
    if want(has_killswitch):
        tasks += [("kill_switch_cases", "cases_task", (i,)) for i in range(len(KILLSWITCH_GROUPS))]
    tasks += [("dsp_cases", "cases_task", (i,)) for i in range(len(DSP_GROUPS))]
    boot = nand if boot_nand is None else boot_nand
    names = scenario_names(boot)
    tasks += [("bootmap", "scenario_task", (name,)) for name in names]
    data = {"bfs": bfs, "bss": patched, "bds": bds, "nand": nand, "boot_nand": boot, "base": base}
    if shard is not None or reports is not None:
        weights = shard_weights.weights_for(tasks, WEIGHTS)
        config = {"allow": sorted(map(tuple, allow)), "allow_code": sorted(map(tuple, allow_code)), "quick": quick, "cases": cases,
                  **({"foreign": True} if foreign else {}),
                  "partition": {"algorithm": "lpt-v1", "weights": weights},
                  "runtime": taskcache.inputs("check-shard", {}), "header": base[:HEADER].hex(), "patched_header": patched[:HEADER].hex()}
        fingerprint = check_shards.identity(data, tasks, config, check_shards.source_identity(ROOT))
        if shard is not None:
            if reports is not None:
                raise ValueError("a check cannot run and join shards together")
            index, count = shard
            assigned = check_shards.indices(len(tasks), index, count, weights=weights)
            selected = [tasks[i] for i in assigned]
            tracker = progress_lib.Tracker(selected, parallel.workers(len(selected)) if jobs is None else jobs, progress) if progress else None
            measured = []

            def measured_task(event):
                measured.append(event)
                if metrics:
                    metrics(event)

            measured_task({"kind": "partition", "algorithm": "lpt-v1", "index": index, "count": count,
                           "tasks": len(assigned), "estimated_ms": sum(weights[i] for i in assigned)})
            result = parallel.run_tasks(selected, data, jobs, tracker.done if tracker else None,
                                        cache="check", on_queue=tracker.queued if tracker else None,
                                        on_metrics=measured_task)
            part = check_shards.report(fingerprint, tasks, index, count, result, weights=weights)
            part["metrics"] = measured
            return part
        done = check_shards.join(fingerprint, tasks, reports, read_size=IMAGE_SIZE, weights=weights)
    else:
        tracker = progress_lib.Tracker(tasks, parallel.workers(len(tasks)) if jobs is None else jobs, progress) if progress else None
        done = parallel.run_tasks(tasks, data, jobs, tracker.done if tracker else None,
                                  cache="check", on_queue=tracker.queued if tracker else None,
                                  **({"on_metrics": metrics} if metrics else {}))
    killswitch = [c for _ in range(len(KILLSWITCH_GROUPS) if want(has_killswitch) else 0) for c in done.pop(0)]
    dsp = [c for _ in range(len(DSP_GROUPS)) for c in done.pop(0)]
    ranges, report = combine(dict(zip(names, done)))

    for name in ("normal", "normal_blank"):
        if name in report:
            r = report[name]
            add(f"boot:{name}", not r["asserts"] and "main_screen" in r["events_ms"],
                "bootet bis zur Hauptschleife" + (" mit dem eigenen NAND" if name == "normal" and boot else
                                                  " mit einem neuen NAND" if name == "normal_blank" else ""))
    for name, mode in expected_modes().items():
        r = report[name]
        # A way into the OS gets to its main loop; any other one never jumps into the OS (OS_MODES).
        way = {"os_entry", "main_screen"} <= r["events_ms"].keys() if into_os(name) else "os_entry" not in r["events_ms"]
        add(name, not r["asserts"] and (r["panel"] or {}).get("mode") == mode and way,
            f"Startmodus {mode} ({name.split(':', 1)[1]}) erreichbar, "
            + ("bootet bis zur Hauptschleife" if into_os(name) else "bleibt im Bootloader"))
    # The kill switch: STOP/CANCEL held from power on is a normal start; with the provider its word holds 0, the value
    # the provider writes for the key (as the Electribe 2 wants EXIT's bit in RAM). The report never holds the word itself.
    r = report["kill_switch"]
    provider = has_killswitch(patched)
    kill = (r["panel"] or {}).get("kill")
    add("kill_switch", not r["asserts"] and (r["panel"] or {}).get("mode") == 0 and "main_screen" in r["events_ms"]
        and (not provider or kill == "held"),
        "mit STOP/CANCEL gehalten normaler Start bis zur Hauptschleife"
        + (f", das Wort des Notschalters ist {word_text(kill)}" if provider else ", ohne Notschalter in der Kopie"))
    once = {name: 1 if into_os(name) and name not in DSP_FROM_CARD else 0 for name in report}
    wrong = {name: r["dsp_uploads_ms"] for name, r in report.items() if len(r["dsp_uploads_ms"]) != once[name]}
    add("dsp_boot_once", not wrong,
        "das DSP-Programm wird auf jedem Startweg ins OS genau einmal geladen (mit SHIFT von der Karte, ohne Karte "
        "nicht), auf den Wegen, die im Bootloader bleiben, nie" if not wrong else wrong)
    checks.extend(start_phase_checks(runs, ranges, allow, allow_code, foreign))
    checks.extend(killswitch)
    checks.extend(dsp)
    if cases and not quick:
        add("partial", True, "Teilprüfung: Start und Rettungswege, Tests nur aus " + ", ".join(sorted(cases)))
    if quick:
        add("quick", True, "Kurzprüfung: Start und Rettungswege; die Tests der einzelnen Funktionen liefen nicht")
    return {"ok": all(c["ok"] for c in checks), "checks": checks,
            "changed": [[f"0x{a:x}", n] for a, n in runs]}


# The modules whose cases _check runs, one has_* test each; its __module__ is the name --cases takes.
CASE_MODULES = ("kill_switch_cases",)


def case_list(text):
    names = [n.strip() for n in text.split(",") if n.strip()]
    unknown = [n for n in names if n not in CASE_MODULES]
    if unknown:
        raise argparse.ArgumentTypeError(f"unknown case module(s): {', '.join(unknown)}; known: {', '.join(CASE_MODULES) or 'none'}")
    return names


def span(text):
    at, n = text.split(":")
    return int(at, 0), int(n, 0)


def shard_number(text):
    try:
        index, count = map(int, text.split("/"))
        check_shards.indices(0, index, count)
        return index, count
    except (TypeError, ValueError) as error:
        raise argparse.ArgumentTypeError("a shard is I/N with 1 <= I <= N") from error


def main():
    lifetime.load_gate()
    lifetime.exit_with_parent()      # ends with the test run that started this, also when that is killed
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--base", required=True, type=Path, help="the OS as it was (.BSS)")
    p.add_argument("--patched", required=True, type=Path, help="the patched OS (.BSS)")
    p.add_argument("--fw-dir", required=True, help="folder with the own .BFS and .BDS the copy starts with; a .BSS there is not used")
    p.add_argument("--nand", type=Path, help="raw image of the internal NAND for the DSP cases and, without --boot-nand, the starts")
    p.add_argument("--boot-nand", type=Path, help="own internal NAND for the start scenarios only, not the cases")
    p.add_argument("--allow", action="append", default=[], type=span, metavar="FILE:LEN",
                   help="data that may be read at start, by file offset in the .BSS")
    p.add_argument("--quick", action="store_true", help="only the start scenarios and the DSP interface, not the cases of the patches")
    p.add_argument("--cases", type=case_list, metavar="MODULE,...",
                   help="the start scenarios and only the cases of these modules, e.g. kill_switch_cases; empty = --quick")
    p.add_argument("--allow-code", action="append", default=[], type=span, metavar="FILE:LEN",
                   help="start-phase code a patch replaces on purpose, by file offset in the .BSS")
    p.add_argument("--foreign", action="store_true",
                   help="a patch that is not ours (IPS, bsdiff): the start phase is not checked, everything else is")
    mode = p.add_mutually_exclusive_group()
    mode.add_argument("--shard", type=shard_number, metavar="I/N", help="run one deterministic partition, without a complete verdict")
    mode.add_argument("--join", nargs="+", type=Path, metavar="RESULT", help="validate and combine every partition with these firmware inputs")
    p.add_argument("--report", type=Path, help="also write the result with the .BSS's sha256 here")
    a = p.parse_args()
    bootcache.prune()
    try:
        bfs, bds = start_files(a.fw_dir)
    except firmware.FirmwareError as error:
        print(error, file=sys.stderr)
        return 1
    patched = a.patched.read_bytes()
    result = check(a.base.read_bytes(), patched, bfs, bds, a.nand.read_bytes() if a.nand else None, a.allow, a.allow_code,
                   progress=progress_lib.to_stderr, quick=a.quick, boot_nand=a.boot_nand.read_bytes() if a.boot_nand else None,
                   cases=a.cases, shard=a.shard, reports=[json.loads(path.read_text()) for path in a.join] if a.join else None,
                   metrics=lambda event: print(json.dumps({"metrics": event}), file=sys.stderr, flush=True), foreign=a.foreign)
    print(json.dumps(result, indent=1, ensure_ascii=False))
    if a.report:
        a.report.write_text(json.dumps({"bss_sha256": hashlib.sha256(patched).hexdigest(), "ok": bool(result.get("ok")),
                                        "quick": bool(a.quick), "partial": bool(a.cases or a.shard), "result": result},
                                       indent=1, ensure_ascii=False))
    return 0 if (result["passed"] if a.shard and "passed" in result else result["ok"]) else 1


if __name__ == "__main__":
    import multiprocessing
    multiprocessing.freeze_support()
    sys.exit(main())
