# SPDX-License-Identifier: GPL-2.0-only
"""Korg's dialogs and messages with lang-de (docs/firmware-sprache.md, docs/geraetetests/firmware-sprache.md section 6.2).

The screen walk of lang_shown never reaches these texts. Each scenario here brings one of them up with the keys a player
uses (or the state that causes it: no card, a locked card, a low battery, an external clock) and watches the drawing as
lang_shown.layout_task does: no German text past the display, none over another text, and the expected German texts
drawn, none of their English originals. `gallery` writes the display of every step as a PNG.

    tools/emu/.venv/bin/python tools/emu/lang_dialogs.py cases --patched NEW.VSB [--flash dump.bin]
    tools/emu/.venv/bin/python tools/emu/lang_dialogs.py gallery --patched NEW.VSB --out DIR
"""

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

import card_error_cases  # noqa: E402
import cardstore  # noqa: E402
import lang_cases  # noqa: E402
from battery_percent_cases import BATTERY_MODEL  # noqa: E402
import lang_shown  # noqa: E402
import menu_cases as mc  # noqa: E402
import parallel  # noqa: E402
import synthaddr  # noqa: E402
from firmware import build_of  # noqa: E402
from machine import load_flash  # noqa: E402
from sdcard import MemoryMedium, SDCard  # noqa: E402
from theme_screens import TEXT, Caller  # noqa: E402

DATA_UTILITY = 14            # the screen with "press [Enter]" over the DATA UTILITY list
SHIFT, REC, PLAY = 0x0A, 0x00, 0x02
GLOBAL_PTR = 0xC033E6A0      # seq_timing_probe: global settings, +44 clock mode
CLOCK_MODE_CHANGED = 0xC009A860
SAMPLER_DU = {"export_all_pattern": 1, "import_sample": 8, "export_sample": 9, "factory_reset": 12}


def sampler(payload):
    return build_of(payload) != "blue" and not synthaddr.is_synth(payload)


class Run:
    """A booted device for one scenario. Every time a text of `wanted` is drawn the display is kept, as the panel shows
    it, at the end of that time slice (`shots`); `shot(name)` keeps it at once."""

    SLICE = 0.05

    def __init__(self, payload, flash, wanted=(), card=True, files=None, adapter=True, write_protect=False, samples=False):
        import unicorn
        dev = mc.boot(payload, flash, card=False, adapter=adapter)
        if samples:
            files = {f"KORG/{cardstore.card_folder(payload)}/Sample/e2sSample.all": card_error_cases.SAMPLES}
        self.card = None
        if card:
            self.card = SDCard(MemoryMedium(mc.card_image(files)), write_protect=write_protect)
            dev.m.insert_card(self.card)
            dev.run(2.0)
        self.dev = Caller(payload, flash, 0, machine=dev.m)
        self.shots, self.pending, self.kept, self.seen = [], [], set(), set()
        wanted = set(wanted)

        def at_text(u, address, size, user):
            text = lang_shown._cstring(u, u.reg_read(dev.m.A.UC_ARM_REG_R0)).decode("latin1")
            self.seen.add(text)
            if text in wanted and text not in self.kept:
                self.kept.add(text)
                self.pending.append(text)
        at = self.dev.a(TEXT)
        self.dev.m.uc.hook_add(unicorn.UC_HOOK_CODE, at_text, begin=at, end=at)
        self.dev.m.uc.ctl_flush_tb()
        whole = self.dev.run

        def run(seconds):
            end = self.dev.m.time_ns / 1e9 + seconds
            while end - self.dev.m.time_ns / 1e9 > 1e-4:
                before = self.dev.m.time_ns
                whole(min(self.SLICE, end - self.dev.m.time_ns / 1e9))
                if self.dev.m.time_ns == before:
                    raise RuntimeError("emulator clock stopped")
                if self.pending:
                    self.shot(self.pending[0])
                    self.pending.clear()
        self.dev.run = run

    def shot(self, name):
        fb = mc.frame(self.dev)
        self.shots.append((name, (bytes(b ^ 0xFF for b in fb) if self.dev.m.lcd_reverse else fb).hex()))

    def press(self, key, wait=0.4):
        self.dev.press(key, wait=wait)

    def shift(self, key, wait=1.0):
        self.dev.m.press(SHIFT, True)
        self.dev.run(0.1)
        self.dev.press(key, wait=0.2)
        self.dev.m.press(SHIFT, False)
        self.dev.run(wait)

    def data_utility(self, n):
        mc.go(self.dev, DATA_UTILITY)
        self.press("menu")
        for _ in range(n):
            self.press("edit_next", 0.25)


def pattern_page(r, screen, until):
    """Step EDIT to the right on `screen` until `until` is drawn."""
    mc.go(r.dev, screen)
    for _ in range(40):
        if until in r.seen:
            return True
        r.press("edit_next", 0.25)
    return until in r.seen


def scales(r):
    mc.go(r.dev, 3)
    for _ in range(40):
        page = mc.counter(r.dev)
        if page and page[0] == 8:
            break
        r.press("edit_next", 0.25)
    for _ in range(40):
        r.dev.turn(1, wait=0.3)


def export_sample(r):
    r.data_utility(SAMPLER_DU["export_sample"])
    for _ in range(3):
        r.press("menu", 0.6)
        r.dev.turn(1, wait=0.4)
    r.press("menu", 8.0)
    r.press("menu", 1.0)


def import_not_wav(r):
    r.data_utility(SAMPLER_DU["import_sample"])
    r.press("menu", 0.6)
    for _ in range(3):
        r.dev.turn(1, wait=0.4)
        r.press("menu", 1.0)


def write_protect(r):
    r.data_utility(SAMPLER_DU["export_all_pattern"])
    r.press("menu", 1.0)


def factory_reset(r):
    r.data_utility(SAMPLER_DU["factory_reset"])
    r.press("menu", 0.6)
    r.press("exit", 0.6)


def stop_sequencer(r):
    r.press(PLAY, 0.5)
    r.data_utility(SAMPLER_DU["import_sample"])
    r.press("menu", 0.6)


def event_rec(r):
    if not pattern_page(r, 3, "EVENT REC / PLAY"):
        return
    r.press("menu", 1.0)
    r.press(REC, 1.0)
    r.press(PLAY, 2.0)
    r.press(PLAY, 1.0)
    r.press("menu", 1.0)
    r.press("exit", 1.0)


def external_clock(r):
    glob = r.dev.u32(GLOBAL_PTR)
    r.dev.m.uc.mem_write(glob + 44, bytes([3]))
    r.dev.call(CLOCK_MODE_CHANGED, 3)
    r.dev.run(0.3)
    event_rec(r)
    r.shift(REC)


def calibration(r):
    for title in ("XY-KALIBRIERUNG", "XY CALIBRATION"):
        if pattern_page(r, 9, title):
            break
    r.press("menu", 1.0)
    for x, y in ((0, 0), (1023, 1023), (1023, 0), (0, 1023)):
        r.dev.m.send([5, x >> 8, x & 0xFF, y >> 8, y & 0xFF])
        r.dev.run(0.6)
        r.press("menu", 1.0)


def low_battery(r):
    table = r.dev.u32(r.dev.u32(BATTERY_MODEL) + 0x318)
    empty = r.dev.read(table + 3, 1)[0]
    r.dev.m.battery(empty + 1)
    r.dev.run(2.0)


# (name, scenario, Run arguments, builds it runs on: None for all, "sampler" for HT and red, German text it must draw)
SCENARIOS = [
    ("scales", scales, {}, None, "Dur-Blues"),
    ("export_sample", export_sample, {"samples": True}, "sampler", "SAMPLE-EXPORT"),
    ("import_bad_wav", import_not_wav, {"files": {"x.wav": b"not a wav file" * 64, "y.txt": b"text"}}, "sampler", "Karte: Fehler"),
    ("write_protect", write_protect, {"write_protect": True}, "sampler", "Schreibschutz an"),
    ("factory_reset", factory_reset, {}, "sampler", "Ganz sicher?"),
    ("stop_sequencer", stop_sequencer, {}, "sampler", "Sequencer stoppen?"),
    ("event_rec", event_rec, {}, None, "Rec bereit!"),
    ("external_clock", external_clock, {}, "sampler", "Clock nicht intern"),
    ("calibration", calibration, {}, None, "1: unten links"),
    ("low_battery", low_battery, {"adapter": False}, None, "Batterie schwach"),
]


def scenario_task(i, german, wanted):
    payload, flash = parallel.shared["payload"], parallel.shared["flash"]
    name, act, kw, _, _ = SCENARIOS[i]
    r = Run(payload, flash, wanted, **kw)
    seen = lang_shown.watch(r.dev, german, lambda: act(r), name)
    return {"name": name, "shots": r.shots, "seen": sorted(r.seen), **seen}


def runs(payload, flash=None):
    texts = lang_cases.korg(payload)
    german = sorted({e["text"] for e in texts.values() if "text" in e})
    wanted = sorted({e["text"] for e in texts.values() if "text" in e and not e.get("fonts")})
    picked = [i for i, s in enumerate(SCENARIOS) if s[3] is None or sampler(payload)]
    tasks = [("lang_dialogs", "scenario_task", (i, german, wanted)) for i in picked]
    return parallel.run_tasks(tasks, {"payload": payload, "flash": flash})


def cases(payload, flash=None, shots=None):
    """With lang-de, each scenario: it does not crash, draws its German text, no German text over the edge or another
    text, and no English original of a translated text. `shots` gets every kept display as (scenario, text, frame)."""
    texts = lang_cases.korg(payload)
    if not lang_cases.has_page(payload) or not lang_cases.has_lang(payload) or not any("text" in e for e in texts.values()):
        return []
    german = {e["text"] for e in texts.values() if "text" in e}
    english = {lang_cases.cstring(payload, a).decode("latin-1") for a, e in texts.items() if "text" in e} - german
    expected = {s[0]: s[4] for s in SCENARIOS}
    out = []
    for run in runs(payload, flash):
        name = run["name"]
        drawn = any(expected[name] in t for t in run["seen"])
        shown_en = sorted({t for t in run["seen"] if t in english})
        bad = [tuple(p) for p in run["problems"]] + ([("crash", run["crashed"])] if run["crashed"] else [])
        out.append(lang_cases.entry(f"dialog_{name}", drawn and not bad and not shown_en,
                                    bad or shown_en or (f"{expected[name]!r} drawn, clean" if drawn else f"{expected[name]!r} not drawn")))
        if shots is not None:
            shots += [(name, text, bytes.fromhex(frame)) for text, frame in run["shots"]]
    return out


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("cmd", choices=["cases", "gallery"])
    p.add_argument("--patched", required=True)
    p.add_argument("--flash")
    p.add_argument("--out")
    a = p.parse_args()
    payload = Path(a.patched).read_bytes()[mc.HEADER:]
    flash = load_flash(a.flash) if a.flash else None
    shots = [] if a.cmd == "gallery" else None
    out = cases(payload, flash, shots)
    print(json.dumps(out, indent=1, ensure_ascii=False))
    if shots is not None:
        folder = Path(a.out or "lang-gallery")
        folder.mkdir(parents=True, exist_ok=True)
        for name, text, frame in shots:
            png(frame, folder / f"{name}-{''.join(c if c.isalnum() else '_' for c in text.strip())}.png")
    sys.exit(0 if all(c["ok"] for c in out) else 1)


def png(shown, path, scale=4):
    import struct
    import zlib
    rows = b""
    for y in range(64):
        line = b"".join(b"\x30" if (shown[(y // 8) * 128 + x] >> (y % 8)) & 1 else b"\xc8" for x in range(128) for _ in range(scale))
        rows += (b"\0" + line) * scale

    def chunk(t, d):
        return struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d) & 0xFFFFFFFF)
    Path(path).write_bytes(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", 128 * scale, 64 * scale, 8, 0, 0, 0, 0))
                           + chunk(b"IDAT", zlib.compress(rows)) + chunk(b"IEND", b""))


if __name__ == "__main__":
    main()
