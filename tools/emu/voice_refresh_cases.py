# SPDX-License-Identifier: GPL-2.0-only
"""Emulator cases of the voice-refresh patch (tools/patch/voice_refresh.py, docs/messungen/2026-12-03-voice-refresh.md).

The device boots without flash data, so the pattern is the firmware's own template, and a pad held down makes part 1 sound
at rest. The cases watch what the VoiceTask's round robin service does with that part: a visit ("V", the service reaches
the part), the question for ended voices ("P") and a refresh that was due ("R"), and every message at the mailbox wrapper.
At rest one visit in REST_EVERY runs, and it sends all five periodic messages; a knob turn brings the new level to the DSP
and two more full visits; the release phase and the note's end are never left out; with EXIT held at power-on every visit
runs and the patch's memory stays untouched.

    PYTHONPATH=tools/patch tools/emu/.venv/bin/python tools/emu/voice_refresh_cases.py --vsb PATCHED.VSB [--only N]
"""

import argparse
import collections
import json
import struct
from pathlib import Path

import unicorn
from unicorn import arm_const

import lifetime
import menu_cases
import parallel
import voice_refresh as spec

IMAGE = 0xC0000000
FLAGS = 0xC06914F8              # a halfword per part: 0x8000 sounding, 0x1000 refresh due, 0x100 release phase
PART_OBJ = 0xC009AF20           # (index) the part object
LEVEL_SLOT = 741                # part 1's level at the DSP (tools/emu/dsp_model.py: 0x2C2 + 0x6D * part + 0x23)
PERIODIC = (0, 0x2B, 0x2C, 0x2D, 0x30)
PAD, KNOB, LEVEL_KNOB = 4, 2, 0  # panel messages: a pad (number, 0, velocity, down), a knob (number, 0, value, 0)
BOOT = 3.0
WINDOW = 0.25                   # seconds counted; the service reaches a single sounding part every 0.5 ms


def has_hooks(payload):
    """True when the round robin service's poll call goes to the patch's code."""
    word = struct.unpack_from("<I", payload, spec.VISIT_CALL - IMAGE)[0]
    if word >> 24 != 0xEB:
        return False
    off = (word & 0xFFFFFF) | (0xFF000000 if word & 0x800000 else 0)
    return spec.CODE_AT <= (spec.VISIT_CALL + 8 + (off << 2)) & 0xFFFFFFFF < spec.CODE_END


def entry(name, ok, detail):
    return {"id": f"voicerefresh:{name}", "ok": bool(ok), "detail": str(detail)}


class Watch:
    """A booted device with pad 1 held, and what the round robin service does with part 1 since the last clear():
    events ("V", flags), ("P",), ("R",) and ("S", command, last word) in the order they happen."""

    def __init__(self, payload, held=0):
        self.dev = menu_cases.boot(payload, None, held=held, adapter=True, seconds=BOOT)
        self.events = []
        uc = self.dev.m.uc
        obj = self.dev.call(PART_OBJ, 0)
        reg = uc.reg_read

        def visit(*_):
            if reg(arm_const.UC_ARM_REG_R0) == obj:
                self.events.append(("V", self.flags()))

        def poll(*_):
            if reg(arm_const.UC_ARM_REG_R0) == obj:
                self.events.append(("P",))

        def refresh(*_):
            if reg(arm_const.UC_ARM_REG_R0) == obj and self.flags() & spec.DUE:
                self.events.append(("R",))

        def send(*_):
            words = struct.unpack(f"<{reg(arm_const.UC_ARM_REG_R3) & 0xFFFF}H", self.dev.read(reg(arm_const.UC_ARM_REG_R2), 2 * (reg(arm_const.UC_ARM_REG_R3) & 0xFFFF)))
            if len(words) > 2 and words[1] in PERIODIC:
                self.events.append(("S", words[1], words[-1], words[3] if len(words) > 3 else None))

        for at, hook in ((spec.VISIT_CALL, visit), (spec.POLL, poll), (spec.REFRESH, refresh), (spec.SEND, send)):
            uc.hook_add(unicorn.UC_HOOK_CODE, hook, begin=at, end=at)
        uc.ctl_flush_tb()
        self.pad(True)
        self.dev.run(0.5)

    def flags(self):
        return struct.unpack("<H", self.dev.read(FLAGS, 2))[0]

    def pad(self, down):
        self.dev.m.send([PAD, 0, 0, 100 if down else 0, 1 if down else 0])

    def run(self, seconds):
        """Runs the device and returns what happened in that time."""
        self.events.clear()
        self.dev.run(seconds)
        return list(self.events)

    @staticmethod
    def kinds(events):
        return "".join(e[0] for e in events if e[0] != "S")

    @staticmethod
    def levels(events):
        return [e[2] for e in events if e[0] == "S" and e[1] == 0 and e[3] == LEVEL_SLOT]


def case_rest(payload):
    out = []
    box = Watch(payload)
    seen = box.run(WINDOW)
    kinds = box.kinds(seen)
    visits, polls, refreshes = (kinds.count(k) for k in "VPR")
    sent = collections.Counter(e[1] for e in seen if e[0] == "S")
    out.append(entry("sounding", box.flags() & ~spec.DUE == spec.SOUNDING and visits >= 1800 * WINDOW, dict(flags=hex(box.flags()), visits=visits)))
    out.append(entry("rest_rate", abs(visits - spec.REST_EVERY * polls) <= 2 * spec.REST_EVERY and abs(polls - refreshes) <= 2 and "V" * (spec.REST_EVERY + 2) not in kinds,
                     dict(visits=visits, polls=polls, refreshes=refreshes, every=spec.REST_EVERY)))
    out.append(entry("full_visit_sends_all", all(abs(sent[c] - refreshes) <= 1 for c in PERIODIC), dict(refreshes=refreshes, sent={hex(c): sent[c] for c in PERIODIC})))
    owed = box.dev.read(spec.STATE + spec.OWED, 1)[0]
    out.append(entry("rest_state", owed == 0, dict(owed=owed)))

    box.dev.m.send([KNOB, LEVEL_KNOB, 0, 100, 0])
    old = box.levels(box.run(0.1))[-1]
    box.dev.m.send([KNOB, LEVEL_KNOB, 0, 40, 0])
    seen = box.run(0.05)
    new = next((i for i, e in enumerate(seen) if e[0] == "S" and e[1] == 0 and e[3] == LEVEL_SLOT and e[2] != old), None)
    after = box.kinds(seen[new:]) if new is not None else ""      # the two visits behind the new level run in full, then the part rests again
    out.append(entry("change_reaches_dsp", after.startswith("VPRVPR") and "VV" in after[:18], dict(old=old, levels=sorted(set(box.levels(seen))), after=after[:24])))
    out.append(entry("clean", not box.dev.m.asserts, box.dev.m.asserts[:3]))
    return out


def case_release(payload):
    box = Watch(payload)
    box.run(WINDOW)
    box.pad(False)
    seen = box.run(0.3)
    start = next((i for i, e in enumerate(seen) if e[0] == "V" and e[1] & 0x100), None)
    kinds = box.kinds(seen[start:]) if start is not None else ""
    levels = box.levels(seen)
    return [entry("release_every_visit", start is not None and "VV" not in kinds and kinds.count("R") >= kinds.count("V") >= 4, dict(kinds=kinds[:60])),
            entry("note_ends", levels and levels[-1] <= 1 and levels == sorted(levels, reverse=True) and box.flags() == 0 and not box.dev.m.asserts,
                  dict(levels=levels[-6:], flags=hex(box.flags())))]


def case_kill(payload):
    box = Watch(payload, held=spec.KILL_SWITCH)
    kinds = box.kinds(box.run(WINDOW))
    visits, polls, refreshes = (kinds.count(k) for k in "VPR")
    untouched = all(box.dev.read(at, size) == b"\xff" * size for at, size in ((spec.STATE, spec.STATE_SIZE), (spec.TABLE, spec.TABLE_SIZE)))
    return [entry("kill_switch", visits >= 1800 * WINDOW and abs(visits - polls) <= 2 and abs(visits - refreshes) <= 2 and untouched and not box.dev.m.asserts,
                  dict(visits=visits, polls=polls, refreshes=refreshes, memory_untouched=untouched))]


GROUPS = (case_rest, case_release, case_kill)


def group_entries(payload, i):
    """check.py entries of case group i; each boots its own device, so they can run side by side."""
    return GROUPS[i](payload)


def cases_task(i):
    """group_entries in a worker (parallel.py)."""
    return group_entries(parallel.shared["payload"], i)


def cases(payload):
    return [e for i in range(len(GROUPS)) for e in group_entries(payload, i)]


def main():
    lifetime.load_gate()
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--vsb", required=True, type=Path)
    p.add_argument("--only", type=int, help="run one group")
    a = p.parse_args()
    payload = a.vsb.read_bytes()[0x100:]
    entries = group_entries(payload, a.only) if a.only is not None else cases(payload)
    print(json.dumps(entries, indent=1))
    return 0 if all(e["ok"] for e in entries) else 1


if __name__ == "__main__":
    raise SystemExit(main())
