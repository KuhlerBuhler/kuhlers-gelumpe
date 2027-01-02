# SPDX-License-Identifier: GPL-2.0-only
"""Emulator checks for the loading animation on the blue Electribe (tools/patch/load_bar.py --build synth, load-bar-synth.json).

check.py runs `cases` on every patched copy whose frame flush (0xC0073D10) branches into the shared bar section. The blue loads its
PCM from the flash before the scheduler runs, with or without a card, and the user samples of e2sSample.all inside that load: the
animation plays from that load's start, with a card, without one and without the file, every picture in order behind the progress,
the finale, and the main screen as it is after the overlay. With a card the progress covers the user samples too. A Media/loading.blla
on the card is played. While it plays no key, pad, knob, touch or MIDI message changes anything (case_input). With EXIT held at
power-on nothing of it runs.

    tools/emu/.venv/bin/python tools/emu/loadbar_synth_cases.py cases --patched NEW.VSB [--flash dump.bin] [--only N]
"""
import argparse
import json
import struct
import sys
from pathlib import Path

ROOT = Path(getattr(sys, "_MEIPASS", "") or Path(__file__).resolve().parents[2])
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools" / "patch"))
sys.path.insert(0, str(Path(__file__).parent))

import load_bar as spec  # noqa: E402
import synthaddr  # noqa: E402
from user_samples import USER_MAX  # noqa: E402
import synth_probe as sp  # noqa: E402
import lifetime  # noqa: E402
import machine  # noqa: E402
import parallel  # noqa: E402
from machine import load_flash  # noqa: E402
from loadbar_cases import (A_FILE, KILL, P_SHOWN, S_DONE, S_MAX, Run, blla, case_input_locked, end_hold, mismatches, paced, small_lists)  # noqa: E402

IMAGE = 0xC0000000
FLUSH, FLUSH_FUNC = synthaddr.tr(spec.FLUSH), synthaddr.tr(spec.FLUSH_FUNC)
PCM_CALL, PCM_FUNC = synthaddr.tr(spec.PCM_CALL), synthaddr.tr(spec.PCM_FUNC)
BAR_INIT_FUNC, BAR_STEP_FUNC = synthaddr.tr(spec.BAR_INIT_FUNC), synthaddr.tr(spec.BAR_STEP_FUNC)
BAR_INIT_CALLS = tuple(synthaddr.tr(a) for a in spec.BAR_INIT_CALLS)
BAR_STEP_CALLS = tuple(synthaddr.tr(a) for a in spec.BAR_STEP_CALLS)


def has_hooks(payload):
    """True when the frame flush of the blue branches into the bar section."""
    if len(payload) < FLUSH - IMAGE + 4:
        return False
    word = struct.unpack_from("<I", payload, FLUSH - IMAGE)[0]
    if word >> 24 != 0xEA:
        return False
    off = (word & 0xFFFFFF) | (0xFF000000 if word & 0x800000 else 0)
    return spec.BAR_CODE <= (FLUSH + 8 + (off << 2)) & 0xFFFFFFFF < spec.BAR_CODE_END


def entry(name, ok, detail):
    return {"id": f"loadbarsynth:{name}", "ok": bool(ok), "detail": str(detail)}


def without_overlay(payload):
    """The same copy with the patch's calls put back to the firmware's own (the load, the bar's init and steps, the flush)."""
    out = bytearray(payload)
    for site, func, link in ((PCM_CALL, PCM_FUNC, True), (FLUSH, FLUSH_FUNC, False),
                             *((site, BAR_INIT_FUNC, True) for site in BAR_INIT_CALLS),
                             *((site, BAR_STEP_FUNC, True) for site in BAR_STEP_CALLS)):
        word = (0xEB000000 if link else 0xEA000000) | (((func - (site + 8)) >> 2) & 0xFFFFFF)
        struct.pack_into("<I", out, site - IMAGE, word)
    return bytes(out)


class BlueRun(Run):
    PCM_FUNC = PCM_FUNC


def pcm_flash(flash):
    return flash if flash is not None else sp.blank_synth_flash(machine, sp.build_bank(sp.synthetic_waves()))


def played(run, name):
    """The animation from the load's start to its end over the main screen, as with the red's card; the last picture stands
    END_MS when the animation has an end loop."""
    if run.state()[0] not in (1, 2):
        return [entry(f"{name}_plays", False, f"the overlay never expected the load (state {run.state()[0]:#x}), main screen at {run.main_at and round(run.main_at)} ms")]
    out, frames, _ = paced(run, name, cut=True)
    for e in out:
        e["id"] = e["id"].replace("loadbar:", "loadbarsynth:")
    loops = struct.unpack_from("<H", run.anim(), 8)[0]
    _, first, bad = mismatches(run, held=True)
    end, _ = end_hold(run, frames, struct.unpack_from("<H", run.anim(), 6)[0])
    start = run.bar_start
    out.append(entry(f"{name}_plays", first is not None and start is not None and start + spec.START_MS <= first and not bad and run.main_at is not None
                     and first <= run.main_at
                     and run.over_at is not None and run.state()[0] == 2 and run.over_at <= run.main_at + spec.HOLD_MS + 200
                     and end is not None and (spec.END_MS - 60 if loops else 0) <= end <= spec.END_MS + 200 and not run.m.asserts,
                     f"the load began at {start and round(start)} ms, the first picture came at {first and round(first)} ms (the start image "
                     f"stays {spec.START_MS} ms); main screen at "
                     f"{run.main_at and round(run.main_at)} ms, the overlay over at {run.over_at and round(run.over_at)} ms (state {run.state()[0]:#x}), "
                     f"the last picture stood {end and round(end)} ms" + (f"; frames that differ at {bad[:5]} ms" if bad else "")))
    return out


def case_card(payload, flash):
    """A card with e2sSample.all: the animation plays over the PCM and the user samples, the progress divides by the PCM's weight
    plus the file's size and counts up to it, and the main screen after it equals the one of the same copy without the patch's calls."""
    flash = pcm_flash(flash)
    run = BlueRun(payload, flash, limit=15.0)
    off = BlueRun(without_overlay(payload), flash, limit=4.0)
    out = played(run, "card")
    st = run.state()
    shown = [s[P_SHOWN] for _, _, s, _, _ in run.frames if s[0] == 1 and s[6] == 1]
    out.append(entry("card_progress_covers_the_file", run.size is not None and st[S_MAX // 4] == spec.PCM_WEIGHT + run.size and st[S_DONE // 4] == 1
                     and shown and shown == sorted(shown) and shown[-1] >= 950,
                     f"the overlay divides by {st[S_MAX // 4]} (PCM {spec.PCM_WEIGHT} + e2sSample.all {run.size}); the progress went from "
                     f"{shown[:1]} to {shown[-1:]} permille, never back"))
    last = [f for f in run.frames if f[3] == 1][-1:]
    ref = [f for f in off.frames if f[3] == 1][-1:]
    out.append(entry("card_main_screen_as_it_was", last and ref and last[0][1] == ref[0][1],
                     "after the overlay the display equals the main screen of the copy without the patch's calls"))
    return out


def case_no_card(payload, flash):
    """Without a card and without e2sSample.all the blue still loads its PCM from the flash: the animation plays over it."""
    flash = pcm_flash(flash)
    out = []
    for name, kw in (("no_card", {"card": False}), ("no_sample_file", {"samples": 0})):
        run = BlueRun(payload, flash, limit=15.0, **kw)
        out += played(run, name)
        out[-1]["detail"] += f"; the animation is {run.state()[A_FILE]:#x} (Blechy {spec.ANIM_DEFAULT:#x})"
        out[-1]["ok"] = out[-1]["ok"] and run.state()[A_FILE] == spec.ANIM_DEFAULT
    return out


def case_exit(payload, flash):
    """EXIT held at power-on: the patch never expects a load, nothing of the animation is touched, the main screen comes."""
    flash = pcm_flash(flash)
    out = []
    for name, kw in (("exit_held", {}), ("exit_held_no_card", {"card": False})):
        run = BlueRun(payload, flash, KILL, limit=4.0, **kw)
        vars_ff = run.dev.read(spec.ANIM_VARS, spec.ANIM_VARS_END - spec.ANIM_VARS) == b"\xff" * (spec.ANIM_VARS_END - spec.ANIM_VARS)
        out.append(entry(f"{name}_is_stock", run.state()[0] == 0xFFFFFFFF and vars_ff and run.main_at is not None and not run.m.asserts,
                         f"state {run.state()[0]:#x}, the animation's words untouched (FF: {vars_ff}), main screen at {run.main_at and round(run.main_at)} ms"))
    return out


def case_media(payload, flash):
    """Media/loading.blla on the card is read at the load's start and played."""
    flash = pcm_flash(flash)
    run = BlueRun(payload, flash, limit=15.0, media=blla(small_lists(), 21))
    out = played(run, "media")
    out[-1]["ok"] = out[-1]["ok"] and run.state()[A_FILE] == spec.ANIM_SLOT
    out[-1]["detail"] += f"; the animation is {run.state()[A_FILE]:#x} (the card's slot {spec.ANIM_SLOT:#x})"
    return out


def case_input(payload, flash):
    """Under the animation panel input and MIDI do nothing, as on the red (loadbar_cases.case_input_locked). The card holds as many
    samples as the blue loads: one more opens the window of a skipped sample over the main screen, which takes MENU."""
    out = case_input_locked(payload, pcm_flash(flash), samples=USER_MAX)
    for e in out:
        e["id"] = e["id"].replace("loadbar:", "loadbarsynth:")
    return out


GROUPS = (case_card, case_no_card, case_exit, case_media, case_input)


def group_entries(payload, flash, i):
    return GROUPS[i](payload, flash)


def cases_task(i):
    """group_entries in a worker (parallel.py)."""
    return group_entries(parallel.shared["payload"], parallel.shared["flash"], i)


def cases(payload, flash=None):
    return [e for i in range(len(GROUPS)) for e in group_entries(payload, flash, i)]


def main():
    lifetime.load_gate()
    lifetime.exit_with_parent()
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("what", choices=("cases",))
    p.add_argument("--patched", required=True, type=Path)
    p.add_argument("--flash", nargs="*", default=[], type=Path)
    p.add_argument("--only", type=int, help="run one group")
    a = p.parse_args()
    payload = a.patched.read_bytes()[0x100:]
    flash = load_flash(a.flash) if a.flash else None
    entries = group_entries(payload, flash, a.only) if a.only is not None else cases(payload, flash)
    print(json.dumps(entries, indent=1))
    return 0 if all(e["ok"] for e in entries) else 1


if __name__ == "__main__":
    sys.exit(main())
