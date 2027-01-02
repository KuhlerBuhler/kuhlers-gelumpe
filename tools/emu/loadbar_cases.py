# SPDX-License-Identifier: GPL-2.0-only
"""Emulator checks for the loading animation and the look (tools/patch/load_bar.py, tools/art/loading).

check.py runs `cases` on every patched copy that carries the patch's hooks. With a card and an
e2sSample.all Blechy draws the line while the samples load, whatever the start image: every frame is the
picture of the loading animation (tools/patch/loading_anim.picture) for the key in the state, the progress counts up
with the bytes read and never past them, from 95 percent the finale plays, no frame shows the window "Loading nnn%"
and the display stays dark through the switch to DISPLAY INVERT. A custom animation in the slot is played when it
passes the checks, a broken one leaves the default. While it plays no key, pad, knob, touch or MIDI message changes
anything (case_input_locked). Without a card or without e2sSample.all Korg's build loads the PCM from
the flash, and the animation plays over that load by the same rules (case_no_card); on Hacktribe, which loads nothing there,
with EXIT held at power-on and on every rescue path nothing of it runs. The
reference for "as it was" is the same copy with EXIT held at power-on, where no hook of the patch does anything.

    tools/emu/.venv/bin/python tools/emu/loadbar_cases.py cases --patched NEW.VSB [--flash dump.bin]
    tools/emu/.venv/bin/python tools/emu/loadbar_cases.py shots --patched NEW.VSB --png-dir DIR [--flash dump.bin]
    tools/emu/.venv/bin/python tools/emu/loadbar_cases.py app --patched NEW.VSB --expect expect.json [--flash dump.bin]
"""

import argparse
import hashlib
import json
import struct
import sys
from pathlib import Path

ROOT = Path(getattr(sys, "_MEIPASS", "") or Path(__file__).resolve().parents[2])   # the app's frozen service unpacks its data files here
sys.path.insert(0, str(ROOT / "tools" / "patch"))
sys.path.insert(0, str(Path(__file__).parent))

import unicorn  # noqa: E402
import cardstore  # noqa: E402
import fat32  # noqa: E402
import load_bar as spec  # noqa: E402
import loading_anim  # noqa: E402
import sampleset  # noqa: E402
import synth_probe  # noqa: E402
import machine  # noqa: E402
from machine import blank_flash, load_flash  # noqa: E402
from sdcard import MemoryMedium, SDCard  # noqa: E402
from splash_cases import SPLASH, Dev, display_of  # noqa: E402
from frame_match import matches_pages  # noqa: E402
import lifetime  # noqa: E402
import livepattern  # noqa: E402
import parallel  # noqa: E402
import power_off  # noqa: E402
import synthaddr  # noqa: E402
from machine import pin  # noqa: E402
# The case modules that import this one are imported inside the functions that use them: at the top they would be an import cycle.

IMAGE = 0xC0000000
KILL = spec.KILL_SWITCH
S_EXPECT, S_CUR, S_MAX, S_DONE, S_FRAME, S_MODE, S_DRAWN, S_KEY, S_LAST = (4 * i for i in range(9))
# the animation's state words (load_bar.py A_FILE, A_SHOWN, R_POS, R_NEXT, P_SHOWN); state() puts them behind the nine above
VARS = ((0, "A_FILE"), (20, "A_SHOWN"), (24, "R_POS"), (28, "R_NEXT"), (44, "P_SHOWN"))
A_FILE, A_SHOWN, R_POS, R_NEXT, P_SHOWN = range(9, 14)
SAMPLE = 0.01                   # seconds of device time between two looks at the display
LOADER = spec.LOAD_FUNC
PCM_BANK, PCM_BANK_SIZE = 0x800000, 0x800000   # the PCM in the flash the start loads without e2sSample.all; no_card_pcm fills it with 350 sines
FLASH_SKIP = 0xC002AE74         # the start's branch past the load from the flash when e2sSample.all is there
_card = {}


def has_hooks(payload):
    """True when the flush of the frame function branches into the patch's code."""
    word = struct.unpack_from("<I", payload, spec.FLUSH - IMAGE)[0]
    if word >> 24 != 0xEA:
        return False
    off = (word & 0xFFFFFF) | (0xFF000000 if word & 0x800000 else 0)
    target = (spec.FLUSH + 8 + (off << 2)) & 0xFFFFFFFF
    return spec.CODE_AT <= target < spec.CODE_END or spec.BAR_CODE <= target < spec.BAR_CODE_END


def flash_loads(payload):
    """True when the start loads the PCM from the flash without a card or e2sSample.all (Korg's build; Hacktribe skips it with
    a b at FLASH_SKIP)."""
    return struct.unpack_from("<I", payload, FLASH_SKIP - IMAGE)[0] >> 28 != 0xE


def card_with(folder, samples=16, seconds=4, table=None, media=None):
    """A formatted card with an e2sSample.all of `samples` samples, together `seconds` of audio, or of `table` (slot: (name,
    frames)) when given, and `media` as Media/loading.blla when given (made once per process)."""
    key = (folder, samples, seconds, repr(table), media and hashlib.sha1(media).hexdigest())
    if key not in _card:
        image = fat32.format_image(64 * 1024 * 1024)
        volume = fat32.Volume(image)
        if samples or table:
            data = sampleset.build(table or sampleset.sized(samples, int(seconds * 48000)))
            volume.write(f"KORG/{folder}/Sample/e2sSample.all", data)
            _card[("size",) + key[:4]] = len(data)
        if media is not None:
            volume.write(f"KORG/{folder}/Media/loading.blla", media)
        volume.close()
        _card[key] = bytes(image)
    return SDCard(MemoryMedium(bytearray(_card[key])))


def file_size(folder, samples=16, seconds=4, table=None):
    """The size of the e2sSample.all card_with made."""
    return _card.get(("size", folder, samples, seconds, repr(table)))


assert (machine.LOAD_BAR_STATE, machine.LOAD_BAR_CODE, machine.LOAD_BAR_READY) == (spec.STATE, spec.BAR_CODE, spec.ANIM_VARS + 56) \
    and f".equ B_LAST, {machine.LOAD_BAR_B_LAST} " in spec.SOURCE, "Machine.finish_boot and the splash boot cases look at the overlay"


class WatchedDev(Dev):
    """Runs the machine on exactly as asked. Dev.run first lets Korg's own build load its user data unseen (Machine.finish_boot,
    300 ms with a card and e2sSample.all, 6 s without a card), which would hide the start image, the first overlay frames and
    Korg's own loading bar from the looks every 10 ms; here the looks begin at power-on, as they do on Hacktribe, where finish_boot does nothing."""

    def run(self, seconds):
        self.m.run_until(self.m.time_ns / 1e9 + seconds)


def without_overlay(payload):
    """The same copy with the calls the overlay hooks put back to the firmware's own functions (STAT, the text update, the two
    reads, the loader, the flush), so everything else of the set stays and the difference to the copy is the overlay's alone.
    A run with EXIT held switches off every patch of the set, which is a different question."""
    out = bytearray(payload)
    for site, func, link in ((spec.STAT_CALL, spec.STAT_FUNC, True), (spec.PROGRESS_CALL, spec.PROGRESS_FUNC, True),
                             *((site, spec.READ_FUNC, True) for site in spec.READ_CALLS),
                             (spec.LOAD_CALL, spec.LOAD_FUNC, True), (spec.FLUSH, spec.FLUSH_FUNC, False), (spec.PCM_CALL, spec.PCM_FUNC, True),
                             *((site, spec.BAR_INIT_FUNC, True) for site in spec.BAR_INIT_CALLS),
                             *((site, spec.BAR_STEP_FUNC, True) for site in spec.BAR_STEP_CALLS)):
        word = (0xEB000000 if link else 0xEA000000) | (((func - (site + 8)) >> 2) & 0xFFFFFF)
        struct.pack_into("<I", out, site - IMAGE, word)
    return bytes(out)


class Run:
    """A device booted with a card (or none), watched every 10 ms of device time until the main screen has been up for a while.
    The live pattern uses the card's first 16 samples: the sample swap starts with the live pattern's samples only, so with
    16 samples or fewer the start loads the whole file, as the progress cases need."""

    PCM_FUNC = spec.PCM_FUNC        # the load of the PCM from the flash at the start (bar_start)

    def __init__(self, payload, flash=None, held=0, card=True, samples=16, seconds=4, panel_version=None, limit=9.0, table=None, fail_at=None, media=None):
        self.payload = bytes(payload)
        self.dev = WatchedDev(self.payload, flash, held)
        self.m = self.dev.m
        if panel_version is not None:
            self.m.panel_version = panel_version
        self.size = None
        if card:
            folder = cardstore.card_folder(self.payload)
            sd = card_with(folder, samples, seconds, table, media)
            livepattern.name(self.m, sorted(table or (sampleset.sized(samples, int(seconds * 48000)) if samples else {}))[:livepattern.PARTS])
            self.size = file_size(folder, samples, seconds, table)
            if fail_at is not None:
                FailingCard(sd, self.dev).after = fail_at
            self.m.insert_card(sd)
        self.loader = []            # (start, end) of the loader in ms of device time
        self.hook_loader()
        self.bar_start = None       # ms of device time when the start's load from the flash began
        self.m.uc.hook_add(unicorn.UC_HOOK_CODE, self.note_bar, begin=self.PCM_FUNC, end=self.PCM_FUNC)
        self.frames = []            # (ms, display bytes, state words, screen number)
        self.lcd_positions = {}
        self.main_at = None
        self.over_at = None         # when the overlay was over after the main screen had come (it may stay for the animation's end)
        t = 0.0
        while t < limit and not self.m.asserts:
            self.dev.run(SAMPLE)
            t += SAMPLE
            screen = self.dev.screen()["number"]
            self.lcd_positions[self.m.time_ns / 1e6] = (self.m.lcd_page, self.m.lcd_col)
            self.frames.append((self.m.time_ns / 1e6, self.dev.fb(), self.state(), screen, self.m.shown()))
            now = self.m.time_ns / 1e6
            if screen == 1 and self.main_at is None:
                self.main_at = now
            if self.main_at is not None and self.over_at is None and self.frames[-1][2][0] != 1:
                self.over_at = now
            if self.over_at is not None and now > max(self.main_at, self.over_at) + 300:
                break

    def note_bar(self, u, a, s, d):
        if self.bar_start is None:
            self.bar_start = self.m.time_ns / 1e6

    def hook_loader(self):
        """Notes when the sample loader starts and when it returns (the instruction after its caller's call)."""
        import unicorn
        from unicorn import arm_const as A
        uc, m, spans = self.m.uc, self.m, self.loader
        back = set()

        def leave(u, a, s, d):
            if spans and spans[-1][1] is None:
                spans[-1][1] = m.time_ns / 1e6

        def enter(u, a, s, d):
            spans.append([m.time_ns / 1e6, None])
            lr = u.reg_read(A.UC_ARM_REG_LR)
            if lr not in back:
                back.add(lr)
                u.hook_add(unicorn.UC_HOOK_CODE, leave, begin=lr, end=lr)
                u.ctl_flush_tb()
        uc.hook_add(unicorn.UC_HOOK_CODE, enter, begin=LOADER, end=LOADER)
        uc.ctl_flush_tb()

    def state(self):
        return (tuple(self.dev.u32(spec.STATE + o) for o in (S_EXPECT, S_CUR, S_MAX, S_DONE, S_FRAME, S_MODE, S_DRAWN, S_KEY, S_LAST))
                + tuple(self.dev.u32(spec.ANIM_VARS + o) for o, _ in VARS))

    def anim(self):
        """The animation the overlay plays (A_FILE), as the RAM holds it (the slot has the card's file)."""
        return bytes(self.m.uc.mem_read(self.state()[A_FILE], loading_anim.MAX_BYTES))

    def loader_ms(self):
        return None if not self.loader or self.loader[0][1] is None else self.loader[0][1] - self.loader[0][0]


def vsb_image(payload):
    return bytes(payload[SPLASH - IMAGE:SPLASH - IMAGE + 1024])


_pictures = {}


def pictures(blob, key):
    """The picture for a key of the animation `blob` and its complement (drawn while the BLECH menu is not yet armed with
    DISPLAY INVERT ON)."""
    if (blob, key) not in _pictures:
        loop = key >> 16 & 0xFF
        ref = loading_anim.picture(blob, key & 0xFFFF, loop - 1 if loop else None)
        _pictures[(blob, key)] = (ref, bytes(b ^ 0xFF for b in ref))
    return _pictures[(blob, key)]


def index(key):
    return key & 0xFFFF


def loop_of(key):
    return key >> 16 & 0xFF


def entry(name, ok, detail):
    return {"id": f"loadbar:{name}", "ok": bool(ok), "detail": str(detail)}


def overlay_frames(run, held=False):
    """The frames in which the overlay was on and had drawn; with `held` also those over the main screen (the overlay stays
    there until the animation has played to its end)."""
    return [f for f in run.frames if f[2][0] == 1 and f[2][6] == 1 and (held or f[3] != 1)]


def mismatches(run, held=False):
    """(frames looked at, first frame that showed the animation in ms, ms of the frames that are not one of its pictures).

    The display follows the state by a few frames (the pages of a new picture go out one after the other), so a frame may show
    any of the last three keys, page by page. The page currently being sent can have its prefix and suffix from different
    keys at the recorded LCD column. Before the first frame that equals one, the display shows the start image the
    firmware drew early; and the one frame in which the firmware closes its window (just before the main screen) is its own."""
    frames, recent, bad, first = overlay_frames(run, held), [], [], None
    blob = run.anim()
    for t, fb, st, _, _ in frames:
        if not recent or recent[-1][0] != st[7]:
            recent = (recent + [(st[7], pictures(blob, st[7]))])[-3:]
        candidates = [p for _, pair in recent for p in pair]
        if matches_pages(fb, candidates, run.lcd_positions[t]):
            first = first if first is not None else t
        elif first is not None and not (run.main_at and t >= run.main_at - 60 and (not held or t <= run.main_at + 150 or run.over_at is None or t >= run.over_at - 60)):
            bad.append(round(t, 1))
    return frames, first, bad


def dark_share(shown):
    return sum(bin(b).count("1") for b in shown) / 8192


def progress_checks(run, frames, name):
    """The progress shown counts up and never stands above what is read: at every look its permille is at most the share
    of the file up to the end of the read under way (the loader's position, the bytes read, the end of the read)."""
    looks = [st for _, _, st, _, _ in frames if st[S_MAX // 4]]
    shown = [st[P_SHOWN] for st in looks]
    above = [(st[P_SHOWN], st[S_CUR // 4], st[R_POS], st[R_NEXT], st[S_MAX // 4]) for st in looks if not st[S_DONE // 4]
             and st[P_SHOWN] * st[S_MAX // 4] > 1000 * max(st[S_CUR // 4], st[R_POS], st[R_NEXT]) + st[S_MAX // 4]]
    steps = [b - a for a, b in zip(shown, shown[1:])]
    return [entry(f"{name}_counts_up", shown and shown == sorted(shown) and shown[0] <= 50 and shown[-1] >= 950,
                  f"the progress went from {shown[0] if shown else '?'} to {shown[-1] if shown else '?'} permille over {len(shown)} looks, never back"),
            entry(f"{name}_never_above_the_read", looks and not above,
                  f"at none of {len(looks)} looks the progress is past the end of the read under way" + (f"; it is at {above[:3]}" if above else "")),
            entry(f"{name}_size_is_the_file", run.size is not None and run.state()[S_MAX // 4] == run.size,
                  f"the size the overlay divides by is {run.state()[S_MAX // 4]}, e2sSample.all has {run.size} bytes (the loader's largest offset is less)")], steps


def finale_check(run, keys, need):
    """No loop picture before FINALE_AT percent, and from there on every look plays it. The last 5 percent are the last
    bytes of the file, often one read, and the main screen comes right after the loader, so a card of equal samples may
    give no look at them: only `need` asks for one."""
    n = struct.unpack_from("<H", run.anim(), 6)[0]
    at = loading_anim.progress_index(n, 10 * spec.FINALE_AT)
    early = [k for k in keys if index(k) < at and loop_of(k)]
    late = [k for k in keys if index(k) >= at]
    return entry("finale_from_95", (late or not need) and not early and all(loop_of(k) for k in late),
                 f"{len(late)} looks at the finale (pictures {sorted({index(k) for k in late})}, loop {sorted({loop_of(k) for k in late})}), "
                 f"none of its pictures before {spec.FINALE_AT} percent (picture {at})")


FIRST_MS = 100                  # the first picture after the loader's start: the card's file is read before it, and pages go out every 40 ms


def start_image_held(run, first):
    """(ms of looks between the start image's first showing and the first picture of the animation that show something else,
    the loader's start in ms). Until the card's Media/loading.blla was looked at the display keeps the start image: no window
    of the firmware, nothing blank. The pages of the first picture go out one after the other, so the last 50 ms may mix."""
    image = display_of(vsb_image(run.payload))
    seen = [t for t, fb, _, _, _ in run.frames if bytes(fb) == image]
    start = run.loader[0][0] if run.loader else None
    if not seen or first is None:
        return [None], start
    return [round(t) for t, fb, _, _, _ in run.frames if seen[0] <= t < first - 50 and bytes(fb) != image], start


def case_bar(payload, flash):
    """Blechy draws the line, the percent counts up with the bytes read, the finale from 95, at most 20 pictures a second, the
    display stays dark, no frame shows the window; the loader is no slower than without the patch."""
    out = []
    run = Run(payload, flash, limit=15.0)     # the overlay plays the rest of the animation over the main screen (about 8 s here)
    ref = Run(payload, flash, KILL)
    off = Run(without_overlay(payload), flash)
    frames, first, bad = mismatches(run)
    held, start = start_image_held(run, first)
    out.append(entry("overlay_frames_are_the_animation", len(frames) >= 30 and first is not None and start is not None and first <= start + FIRST_MS and not held
                     and not bad and not run.m.asserts and run.main_at is not None and run.state()[A_FILE] == spec.ANIM_DEFAULT,
                     (f"{len(frames)} looks at the display (every 10 ms) from {frames[0][0]:.0f} ms to {frames[-1][0]:.0f} ms: the start image until {first and round(first)} ms "
                      f"(the loader started at {start and round(start)} ms, limit {FIRST_MS} ms later)" + (f", other pictures at {held[:5]} ms" if held else "") + "; from then each is exactly "
                      f"the picture of the key in the state (or its complement before DISPLAY INVERT), so none shows the window; the animation is the default at "
                      f"{run.state()[A_FILE]:#x}" + (f"; frames that differ at {bad[:5]} ms" if bad else "")) if frames else "no frame of the overlay"))
    keys = [st[7] for _, _, st, _, _ in frames]
    checks, _ = progress_checks(run, frames, "percent")
    out += checks
    out.append(finale_check(run, keys, need=False))
    changes = [t for (t, _, st, _, _), prev in zip(frames[1:], frames) if st[7] != prev[2][7]]
    gaps = [round(b - a) for a, b in zip(changes, changes[1:])]
    out.append(entry("at_most_20_pictures_a_second", all(g >= spec.FRAME_MS - 10 for g in gaps) and len(changes) >= 5,
                     f"{len(changes)} new pictures, the shortest gap {min(gaps) if gaps else None} ms (looks every 10 ms, so one look of slack)"))
    shares = [dark_share(f[4]) for f in run.frames if f[3] != 1 and f[0] >= (first or 0) and f[2][0] == 1]
    out.append(entry("display_stays_dark", shares and min(shares) >= 0.6 and run.m.lcd_reverse,
                     f"from the first picture to the main screen at least {min(shares) if shares else 0:.0%} of the pixels are dark on the panel, "
                     f"also while the controller is switched to DISPLAY INVERT (reversed at the end: {run.m.lcd_reverse})"))
    # One card alone is noise: the same copy measured -0.12 % to +0.63 % with 18, 20 and 22 samples (unrelated changes elsewhere move
    # where the interrupts fall, docs/messungen/2026-10-18-ladebalken-streuung.md), so the sum over three cards is compared; the overlay
    # itself costs about half a percent there (six cards, every one of them slower), so the limit is 1 %
    pairs = [(run.loader_ms(), off.loader_ms())] + [(Run(payload, flash, samples=n).loader_ms(), Run(without_overlay(payload), flash, samples=n).loader_ms()) for n in (18, 22)]
    ok = all(m is not None and t is not None for m, t in pairs)
    mine, theirs = (sum(m for m, _ in pairs), sum(t for _, t in pairs)) if ok else (None, None)
    out.append(entry("loader_is_no_slower", ok and mine <= theirs * 1.01,
                     f"the loader ran {mine and round(mine, 1)} ms with the overlay, {theirs and round(theirs, 1)} ms in the same copy without the overlay's four calls, "
                     f"summed over cards of 16, 18 and 22 samples ({[(m and round(m, 1), t and round(t, 1)) for m, t in pairs]}); "
                     f"with EXIT held, every patch of the set off, the card of 16 took {ref.loader_ms() and round(ref.loader_ms(), 1)} ms"))
    out.append(entry("main_screen_is_no_later", run.main_at is not None and off.main_at is not None and run.main_at <= off.main_at + 20,
                     f"the main screen came at {run.main_at and round(run.main_at, 1)} ms with the overlay and at {off.main_at and round(off.main_at, 1)} ms in the same copy without it; "
                     f"with EXIT held, every patch of the set off, at {ref.main_at and round(ref.main_at, 1)} ms: the rest of the set starts later, the overlay does not"))
    after = [f for f in run.frames if f[3] == 1][-1][1]
    out.append(entry("main_screen_is_clean", after == [f for f in off.frames if f[3] == 1][-1][1] and run.state()[0] == 2,
                     "300 ms after the main screen and the overlay's end the display equals the one of the same copy without the overlay's calls, the overlay is over (state 2)"))
    stock_window = [f for f in ref.frames if f[3] == 0 and f[0] > 400]
    shown = any(fb != stock_window[0][1] for _, fb, _, _, _ in stock_window) if stock_window else False
    out.append(entry("reference_shows_the_window", shown, "with EXIT held the firmware's own window changes on the display while the samples load, so the overlay is what covers it"))
    return out


def case_off(payload, flash):
    """With EXIT held nothing is expected, nothing is drawn. Without a card or without e2sSample.all Korg's build loads the PCM
    from the flash: the animation plays over that load by the same rules as over the card's (case_no_card); Hacktribe loads
    nothing there, so nothing is expected and nothing is drawn."""
    out = []
    runs = [("exit_held", Run(payload, flash, KILL))]
    if flash_loads(payload):
        runs.append(("exit_held_no_card", Run(payload, flash, KILL, card=False)))
    else:
        none = Run(payload, flash, card=False)
        bare = Run(without_overlay(payload), flash, card=False)
        runs += [("no_card", none), ("no_sample_file", Run(payload, flash, samples=0))]
    for name, run in runs:
        untouched = run.dev.read(spec.ANIM_VARS, spec.ANIM_VARS_END - spec.ANIM_VARS) == b"\xff" * (spec.ANIM_VARS_END - spec.ANIM_VARS)
        out.append(entry(f"{name}_is_stock", run.state()[0] != 1 and run.state()[0] != 2 and run.main_at is not None and not run.m.asserts and untouched,
                         f"the patch never expects a load (state {run.state()[0]:#x}), the animation's state is untouched (FF: {untouched}), "
                         f"so no read is counted and nothing is checked or drawn, and the main screen comes at {run.main_at and round(run.main_at, 1)} ms"))
    if flash_loads(payload):
        return out
    # Korg's own build draws its own loading bar over the start image while it loads the user data (about 6 s without a card), so
    # "only the start image" holds on Hacktribe alone; what holds on both is that the overlay changes nothing: every look equals the one
    # of the same copy with the overlay's four calls put back (the last frame of a run may be missing in one of them: the end
    # of a run is 300 ms after the main screen, which the two reach within a few ms of each other). A look may come one refresh later: with
    # the user data the blue's own firmware left in its flash the first one after the main screen is 40 ms late (measured, docs/messungen/
    # 2026-10-26-blech-hacktribe-blau.md), so every look has to be one of the other copy's, not the one at the same index
    shown, bare_shown = [bytes(f[1]) for f in none.frames], [bytes(f[1]) for f in bare.frames]
    looks = set(bare_shown)
    # A code move shifts the main screen by a refresh (about 10 ms), so one copy may catch Korg's main screen half sent (its frame
    # first, then the rest) where the other shows the start image and then the whole screen. Such a look counts only while the
    # overlay has never started (state 0xffffffff) and the screen is on its way from the last start image to the final one.
    first_end = next((i for i, fb in enumerate(shown) if fb == shown[-1]), len(shown))
    last_start = max((i for i, fb in enumerate(shown[:first_end]) if fb == bare_shown[0]), default=-1)
    passing = {i for i in range(last_start + 1, first_end) if none.frames[i][2][0] == 0xFFFFFFFF}
    same = (all(fb in looks or i in passing for i, fb in enumerate(shown)) and shown[-1:] == bare_shown[-1:]
            and abs(len(shown) - len(bare_shown)) <= 2)
    out.append(entry("no_card_draws_nothing", len(shown) >= 30 and same and any(any(fb) for fb in shown),
                     f"without a card each of the {len(shown)} looks at the display from power-on to 300 ms after the main screen is one of the same copy without the overlay's calls ({len(bare_shown)} looks), "
                     f"the last one the same, so no bar, no eyes, no face and no window of the overlay"))
    return out


def case_rescue(payload, flash):
    """The panel update and the start modes get no overlay."""
    out = []
    runs = {"panel_update": Run(payload, flash, panel_version=0x95, limit=2.0), "start_mode_1": Run(payload, flash, 0x18000000, limit=2.0),
            "start_mode_8": Run(payload, flash, 0x00140000, limit=2.0), "start_mode_11": Run(payload, flash, 0x0A000000, limit=2.0),
            "update_offer": None}
    for name, run in runs.items():
        if run is None:
            continue
        out.append(entry(f"{name}_untouched", run.state()[0] not in (1, 2) and run.state()[4] in (0xFFFFFFFF, 0) and not run.m.asserts,
                         f"with the card and e2sSample.all in, the patch never expects a load on this start path (state {run.state()[0]:#x}, frames {run.state()[4]:#x})"))
    return out


def case_custom_image(payload, flash):
    """A start image of the user's own is seen until the load begins; while the samples load the animation is."""
    image = vsb_image(payload)
    other = bytes(b ^ 0x5A for b in image)
    changed = bytearray(payload)
    changed[SPLASH - IMAGE:SPLASH - IMAGE + 1024] = other
    run = Run(bytes(changed), flash)
    frames, first, bad = mismatches(run)
    pcts = [st[P_SHOWN] // 10 for _, _, st, _, _ in frames]
    before = any(fb == display_of(other) for _, fb, st, _, _ in run.frames if st[6] != 1)
    return [entry("own_image_then_the_animation", before and len(frames) >= 30 and first is not None and not bad and pcts == sorted(pcts) and pcts[-1] >= spec.FINALE_AT,
                  f"the changed image on the display before the load: {before}; then {len(frames)} looks at the animation from {pcts[0] if pcts else '?'} to "
                  f"{pcts[-1] if pcts else '?'} percent" + (f"; frames that differ at {bad[:5]} ms" if bad else ""))]


class FailingCard:
    """A card whose reads stop answering from a moment on (no answer to the read command, as a card that gave up)."""

    def __init__(self, card, dev):
        self.card, self.dev, self.after = card, dev, None
        original = card.command

        def command(idx, arg):
            if idx in (17, 18) and self.after is not None and dev.m.time_ns / 1e9 >= self.after:
                return ("timeout",)
            return original(idx, arg)
        card.command = command


def case_card_error(payload, flash):
    """A card that stops answering while the samples load: the loader ends with the card error and the overlay goes at once, so
    the firmware's window is seen (device 18.10.: the image stayed over it). The power key while the start still runs switches off
    once held for 5 s (it waited for the end of the start, batteries out was the way); a short press does nothing, where
    the firmware switches off at the end of the start."""
    import menu_cases
    from power_off_cases import POWER_KEY
    out = []
    dev = WatchedDev(bytes(payload), flash, 0)
    card = card_with(cardstore.card_folder(payload), 20, 4)
    fail = FailingCard(card, dev)
    dev.m.insert_card(card)
    ended = []
    import unicorn
    from unicorn import arm_const as A
    dev.m.uc.hook_add(unicorn.UC_HOOK_CODE, lambda u, a, s, d: ended.append((dev.m.time_ns / 1e9, u.reg_read(A.UC_ARM_REG_R0))),
                      begin=spec.LOAD_CALL + 4, end=spec.LOAD_CALL + 4)
    dev.run(0.5)
    fail.after = 0.5
    keys = []
    while not ended and dev.m.time_ns / 1e9 < 12:
        dev.run(0.05)
        keys.append(dev.u32(spec.STATE + S_KEY))
    after = []
    for _ in range(10):
        dev.run(0.05)
        if dev.u32(spec.STATE) == 1:
            after.append(dev.u32(spec.STATE + S_KEY))
    expect = dev.u32(spec.STATE)
    done = dev.u32(spec.STATE + S_DONE)
    stays = bool(after) and all(index(k) == index(after[0]) and not k >> 24 for k in after) and index(after[0]) >= max(map(index, keys or [0]))
    out.append(entry("card_error_keeps_the_overlay", ended and ended[0][1] == 4 and expect == 1 and done != 1 and stays and not dev.m.asserts,
                     f"the loader returned {ended[0][1] if ended else None} at {round(ended[0][0], 2) if ended else None} s, the overlay state is then {expect:#x} (1: still drawn), "
                     f"done {done:#x}; the picture stays at {sorted({index(k) for k in after})} over {len(after)} looks after it, not done"))
    # the firmware's box "Card Error" comes with the main screen a few seconds later; the overlay is over by then and the
    # display shows Blechy's card picture instead of the box, until EXIT. Each file the start opens on the dead card waits 4 s
    # (plugins, effects), so the box comes several seconds after the loader ended
    picture = spec.card_frame(4)
    while dev.u32(spec.ERR_CODE) != 4 and dev.m.time_ns / 1e9 < 30:
        dev.run(0.1)
    dev.run(0.2)
    boxed_over = dev.u32(spec.STATE) == 2
    ram = lambda: bytes(b for row in dev.m.fb for b in row)
    boxed = boxed_over and dev.u32(spec.ERR_CODE) == 4 and ram() == picture
    dev.press("exit")
    dev.run(0.5)
    out.append(entry("card_error_picture", boxed and dev.u32(spec.ERR_CODE) == 0x26 and ram() != picture and not dev.m.asserts,
                     f"with the box up the display is the card picture: {boxed}; after EXIT the code is {dev.u32(spec.ERR_CODE):#x} and the picture is gone"))
    if menu_cases.has_menu(payload) and not synthaddr_is_synth(payload):
        def stuck_start(kill):
            dev = WatchedDev(bytes(payload), flash, kill)
            card = card_with(cardstore.card_folder(payload), 20, 4)
            hold = FailingCard(card, dev)
            dev.m.insert_card(card)
            dev.window = []         # the firmware's power-off handler reached its one-second wait behind the "Power Off" box
            dev.m.uc.hook_add(unicorn.UC_HOOK_CODE, lambda u, a, s, d, dev=dev: dev.window.append(dev.m.time_ns / 1e9),
                              begin=power_off.WAIT_CALL, end=power_off.WAIT_CALL)
            dev.run(0.5)
            hold.after = 0.5
            dev.run(1.0)
            return dev

        def press(dev, release_after, limit=7.0):
            """The key goes down (pin GPIO 7.15 low, the panel sends 06 01) and comes up after release_after seconds, or never.
            Returns the seconds until the power went (or limit)."""
            dev.m.inputs[pin(7, 15)] = 0
            dev.m.send(POWER_KEY)
            t = 0.0
            while dev.m.powered and t < limit:
                if release_after is not None and t >= release_after:
                    dev.m.inputs[pin(7, 15)] = 1
                dev.run(0.05)
                t += 0.05
            return t

        start = stuck_start(0)
        screen = start.screen()["number"]
        t = press(start, None)
        short = stuck_start(0)
        press(short, 1.0, 10.0)
        held = stuck_start(KILL)
        t_held = press(held, None)
        out.append(entry("power_key_during_the_start", screen == 0 and not start.m.powered and 4.9 <= t <= 5.5 and not start.window
                         and short.m.powered and not short.window and not held.m.powered and held.window,
                         f"screen {screen} while the start waits on the card, off {round(t, 2)} s after the power key went down and stayed; "
                         f"let go after 1 s still on after 10 s, past the end of the start: {short.m.powered}; "
                         f"with EXIT held at power-on the firmware's way: its Power Off box at {[round(w, 2) for w in held.window]} s, "
                         f"at the end of the start, off {round(t_held, 2)} s after the key"))
    return out


def without_look(payload):
    """The same copy with the display send's page compare put back to the firmware's own function."""
    out = bytearray(payload)
    struct.pack_into("<I", out, spec.PAGE_CALL - IMAGE, 0xEB000000 | (((spec.PAGE_FUNC - (spec.PAGE_CALL + 8)) >> 2) & 0xFFFFFF))
    return bytes(out)


def case_look(payload, flash):
    """The look (tools/patch/load_bar.py, restyle_reference): with the BLECH menu armed and DISPLAY INVERT ON every frame the
    display gets is the firmware's frame with the look, exactly as the reference draws it, while the firmware's frame buffer
    stays its own; an open app, DISPLAY INVERT OFF and EXIT held at power-on get the frame as it is."""
    import menu_cases
    out = []
    ram = lambda dev: bytes(b for row in dev.m.fb for b in row)
    vram = lambda dev: dev.read(spec.VRAM_ADDR, 1024)
    looked = lambda dev: ram(dev) == spec.restyle_reference(vram(dev)) and ram(dev) != vram(dev)
    plain = lambda dev: ram(dev) == vram(dev)
    if not menu_cases.has_menu(payload):
        run = Run(payload, flash)
        return [entry("look_needs_the_menu", plain(run.dev) and run.main_at is not None and not run.m.asserts,
                      "without the plugin runtime the BLECH menu is never armed: the display shows the frame buffer as it is")]
    dev = menu_cases.boot(payload, flash, adapter=True)
    dev.run(0.3)
    bare = menu_cases.boot(without_look(payload), flash, adapter=True)
    bare.run(0.3)
    out.append(entry("look_main_screen", looked(dev) and vram(dev) == vram(bare) and plain(bare) and not dev.m.asserts,
                     "the main screen on the display is restyle_reference of the frame buffer, and the frame buffer is the one of the same copy "
                     "without the page hook (whose display shows it as it is)"))
    dev.m.send([2, 1, 0, 100, 0])
    dev.run(0.05)
    dev.m.send([2, 1, 0, 40, 0])
    dev.run(0.3)
    window = dev.screen()["window"]
    seen = looked(dev)
    for _ in range(8):      # the window redraws every 0.3 s or so: a sample between the firmware's frame and the page hook's copy is not the look yet
        if seen:
            break
        dev.run(0.05)
        seen = looked(dev)
    out.append(entry("look_value_window", window and seen, f"turning a knob opens the value window ({window:#x}), it gets the look too"))
    dev.run(1.5)
    menu_cases.go(dev, 3)
    dev.run(0.4)
    out.append(entry("look_menu_page", dev.screen()["number"] == 3 and looked(dev), f"the Pattern menu with its page tab (screen {dev.screen()['number']})"))
    menu_cases.goto_blechy(dev)
    dev.run(0.5)
    out.append(entry("look_app_untouched", menu_cases.open_app_entry(dev) != 0 and plain(dev) and any(ram(dev)),
                     "with the built-in app open on its page the display is the app's picture as it drew it"))
    menu_cases.press(dev, "exit", wait=0.6)
    menu_cases.goto_page(dev, menu_cases.PAGE_INVERT)
    dev.turn(-1, wait=0.4)
    menu_cases.go(dev, 1)
    dev.run(0.5)
    out.append(entry("look_off_with_invert_off", menu_cases.state(dev, menu_cases.S_INVERT) == 0 and plain(dev) and not dev.m.asserts,
                     "DISPLAY INVERT OFF: the main screen goes out as the firmware drew it"))
    held = menu_cases.boot(payload, flash, held=KILL, adapter=True)
    held.run(0.3)
    out.append(entry("look_off_with_exit_held", plain(held) and any(ram(held)) and not held.m.asserts, "EXIT held at power-on: the frame as it is"))
    return out


def synthaddr_is_synth(payload):
    return synthaddr.is_synth(payload)


def flash_writes(flash):
    """Counts what is erased in the flash ({"erase": [(address, size)]}) and how many bytes are programmed ("bytes")."""
    ops, erase, byte = {"erase": [], "bytes": 0}, flash.erase, flash.byte

    def erase_(size):
        ops["erase"].append((flash.addr & ~(size - 1), size))
        return erase(size)

    def byte_(b, *now):
        if flash.cmd == 0x02 and flash.wel and len(flash.buf) >= 3:
            ops["bytes"] += 1
        return byte(b, *now)

    flash.erase, flash.byte = erase_, byte_
    return ops


def case_power_while_loading(payload, flash):
    """The power key while the samples load (device 25.10.: held 30 s, the device stayed on): the panel's report of the key does
    not come in this phase, so only the pin goes down here. Held 7 s the overlay lets the power go; let go after 3 s the device
    stays on and the load goes on. Held on past the main screen while the animation still covers it, the firmware's own
    power-off switches off and saves the Global values to the flash first; the overlay does not let the power go."""
    out = []

    def run(release, seconds=40):
        at_release = None
        dev = WatchedDev(bytes(payload), flash, 0)
        # 40 s of audio: the load still runs at 7 s at the device's pace too. With 6 s it was over at about 5.5 s and the
        # firmware's own power path switched off, about 2.5 s after the main screen, not the overlay. 16 samples, all of them
        # in the live pattern (the sample swap starts with the live pattern's samples only); 400 smaller ones with 30 s read
        # longer for their headers, 16 need 40 s to still load at 7 s.
        dev.m.insert_card(card_with(cardstore.card_folder(payload), 16, seconds))
        livepattern.name(dev.m, sorted(sampleset.sized(16, seconds * 48000)))
        dev.run(0.8)
        dev.window, dev.main_at = [], None    # the firmware's power-off handler reached its one-second wait; the main screen came
        dev.m.uc.hook_add(unicorn.UC_HOOK_CODE, lambda u, a, s, d, dev=dev: dev.window.append(dev.m.time_ns / 1e9),
                          begin=power_off.WAIT_CALL, end=power_off.WAIT_CALL)
        dev.drops = []                        # the firmware's own release of the power hold
        dev.m.uc.hook_add(unicorn.UC_HOOK_CODE, lambda u, a, s, d, dev=dev: dev.drops.append(dev.m.time_ns / 1e9),
                          begin=power_off.HOLD_OFF, end=power_off.HOLD_OFF)
        dev.m.uc.ctl_flush_tb()               # the start already ran the release: its translated block would skip the new hook
        dev.ops = flash_writes(dev.m.flash)
        t0 = dev.t0 = dev.m.time_ns / 1e9
        dev.m.inputs[pin(7, 15)] = 0
        while dev.m.powered and dev.m.time_ns / 1e9 - t0 < 10:
            if release is not None and at_release is None and dev.m.time_ns / 1e9 - t0 >= release:
                dev.m.inputs[pin(7, 15)] = 1
                at_release = dev.u32(spec.STATE)
            if dev.main_at is None and dev.screen()["number"] == 1:
                dev.main_at = (round(dev.m.time_ns / 1e9 - t0, 2), dev.u32(spec.STATE))
            dev.run(0.1)
        return dev, round(dev.m.time_ns / 1e9 - t0, 1), at_release

    held, t, _ = run(None)
    # The sample loader may finish after the key is let go (state 2); what counts is that it was still loading then.
    short, _, at_release = run(3.0)
    out.append(entry("power_key_while_loading", not held.m.powered and 6.9 <= t <= 7.6 and short.m.powered
                     and at_release == 1 and short.u32(spec.STATE) in (1, 2) and not held.m.asserts and not short.m.asserts,
                     f"held: off {t} s after the key went down (the overlay still drawing); let go after 3 s: on {short.m.powered}, "
                     f"overlay state {at_release:#x} at the release, {short.u32(spec.STATE):#x} after"))
    # 20 s of audio: the main screen comes about 5 s after the key went down, the firmware's power-off and its flash save about
    # 3 s later. The overlay's own 7 s count falls between the two: had it let the power go, the save would not have run (with
    # 17 s of audio it cut in after the erase of the settings sector, before a byte was written).
    late, t_late, _ = run(None, 20)
    erased = sum(size for _, size in late.ops["erase"])
    out.append(entry("power_key_past_the_main_screen", late.main_at is not None and late.main_at[0] < 7 and late.main_at[1] == 1
                     and not late.m.powered and t_late > 7 and late.window and late.drops and erased > 0
                     and late.ops["bytes"] == erased and not late.m.asserts,
                     f"held: main screen at {late.main_at} (s after the key, overlay state), off {t_late} s after the key; the firmware's "
                     f"power-off wait at {[round(w - late.t0, 2) for w in late.window]} s, its hold releases {len(late.drops)}; flash erased "
                     f"{erased} bytes, written {late.ops['bytes']}"))
    return out


MENU_KEY, EXIT_KEY, TOUCH_KEY = 0x09, 0x0D, 34   # MENU opens the GLOBAL menu from the main screen; key 34 is the touch pad touched
HW_PART = 0xC06B2428            # the selected part (cut_groups_cases.py)
CC_CUTOFF = 74                  # a CC the parts take on the global channel: it edits the pattern in RAM
SEARCH = bytes([0xF0, 0x42, 0x50, 0x00, 0x00, 0xF7])   # Korg's search device request (sysex_cases.SEARCH)


def under_overlay(payload, flash, usb=False, samples=200):
    """A device with a fast start (on the red 16 of 200 samples, the progress jumps to the end): the overlay plays its pictures over the
    main screen for several seconds, the window in which the main screen could take input. None when it never got there."""
    dev = WatchedDev(bytes(payload), flash, 0)
    dev.m.insert_card(card_with(cardstore.card_folder(payload), samples, 4))
    livepattern.name(dev.m, sorted(sampleset.sized(samples, 4 * 48000))[:livepattern.PARTS])
    if usb:
        dev.m.usb_connect()
    for _ in range(1000):
        dev.run(SAMPLE)
        if dev.u32(spec.STATE) == 1 and dev.screen()["number"] == 1:
            return dev
    return None


def device_state(dev, part=HW_PART):
    """What an input on the main screen changes: the screen, the selected part and the pattern in RAM."""
    obj = dev.u32(livepattern.PATTERN_IN_RAM)
    return dev.screen()["number"], dev.u32(part), hashlib.sha256(dev.read(obj, 0x4004)).hexdigest()[:12]


def case_input_locked(payload, flash, samples=200):
    """While the loading animation plays every panel input does nothing (Pascal: "Waehrend die Animation da spielt, soll man gar
    nichts anderes machen koennen."): a key, the dial, a knob, a pad and the touch pad, also over the main screen while the last
    pictures play (before, MENU opened the GLOBAL menu under the overlay, which then drew on over it). MIDI over DIN and USB does
    nothing either (before, a CC edited the pattern). The power key keeps its own cases (case_power_while_loading). Once the
    overlay is over input works at once; a key held across the end does nothing until it is let go and pressed again."""
    out = []
    part = synthaddr.tr(HW_PART) if synthaddr.is_synth(payload) else HW_PART
    dev = under_overlay(payload, flash, usb=True, samples=samples)
    if dev is None:
        return [entry("input_locked_under_the_overlay", False, "the overlay never stood over the main screen")]
    m = dev.m
    checks = []

    def act(name, messages, wait=0.4):
        before = device_state(dev, part)
        for msg in messages:
            if callable(msg):
                msg()
            else:
                m.send(msg)
            dev.run(0.05)
        dev.run(wait)
        checks.append((name, dev.u32(spec.STATE) == 1, before, device_state(dev, part)))

    act("key", [[0, MENU_KEY, 1, 0, 0], [0, MENU_KEY, 0, 0, 0]])
    act("dial", [[1, 0, 0, 3, 0]])
    act("knob", [[2, 0, 0, 10, 0], [2, 0, 0, 240, 0]])
    act("pad", [[4, 5, 0, 100, 1], [4, 5, 0, 0, 0]])
    act("touch", [[0, TOUCH_KEY, 1, 0, 0], [5, 3, 0x20, 1, 0x90], [5, 3, 0x40, 1, 0x80], [0, TOUCH_KEY, 0, 0, 0]])
    act("midi_din", [lambda ch=ch: m.midi(bytes([0xB0 | ch, CC_CUTOFF, 5])) for ch in range(16)])
    act("midi_usb", [lambda: m.usb_midi(bytes(b for ch in range(16) for b in (0xB0 | ch, CC_CUTOFF, 9)))])
    for name, drawn, before, after in checks:
        out.append(entry(f"input_locked_{name}", drawn and before == after and before[0] == 1 and not m.asserts,
                         f"under the overlay (still drawing: {drawn}): screen, selected part, pattern {before} before, {after} after"))
    m.midi_out(), m.usb_midi_out()            # SysEx is the app's way to the device: it is answered under the overlay too
    m.midi(SEARCH)
    m.usb_midi(SEARCH)
    dev.run(0.4)
    din, usb = m.midi_out(), m.usb_midi_out()
    out.append(entry("input_sysex_answered_under_the_overlay", dev.u32(spec.STATE) == 1 and len(din) == 1 and len(usb) == 1
                     and not m.asserts, f"Korg's search request under the overlay: {len(din)} answer over DIN, {len(usb)} over USB"))
    m.send([0, MENU_KEY, 1, 0, 0])            # held across the end of the overlay
    dev.run(0.1)
    for _ in range(int(spec.HOLD_MS / 1000 / SAMPLE) + 200):
        if dev.u32(spec.STATE) != 1:
            break
        dev.run(SAMPLE)
    over = dev.u32(spec.STATE)
    dev.run(0.2)
    m.send([0, MENU_KEY, 1, 0, 0])            # the panel's repeat of the held key, after the end
    dev.run(0.4)
    repeat = dev.screen()["number"]
    m.send([0, MENU_KEY, 0, 0, 0])
    dev.run(0.4)
    released = dev.screen()["number"]
    out.append(entry("input_held_across_the_end_does_nothing", over == 2 and repeat == 1 and released == 1 and not m.asserts,
                     f"MENU pressed under the overlay and held: overlay state {over:#x} at the end; its repeat after the end leaves screen "
                     f"{repeat}, its release screen {released}"))
    before = device_state(dev, part)
    m.midi(bytes(b for ch in range(16) for b in (0xB0 | ch, CC_CUTOFF, 100)))
    dev.run(0.5)
    midi = device_state(dev, part)
    dev.press(MENU_KEY, wait=0.4)
    menu = dev.screen()["number"]
    out.append(entry("input_works_after_the_overlay", midi[2] != before[2] and menu not in (None, 1) and not m.asserts,
                     f"after the overlay a CC edits the pattern ({before[2]} -> {midi[2]}) and MENU opens screen {menu}"))
    held = WatchedDev(bytes(payload), flash, KILL)
    held.m.insert_card(card_with(cardstore.card_folder(payload), samples, 4))
    for _ in range(1000):
        held.run(SAMPLE)
        if held.screen()["number"] == 1:
            break
    held.run(0.3)
    held.press(MENU_KEY, wait=0.4)
    out.append(entry("input_exit_held_is_stock", held.u32(spec.STATE) not in (1, 2) and held.screen()["number"] not in (None, 1)
                     and not held.m.asserts,
                     f"EXIT held at power-on: overlay state {held.u32(spec.STATE):#x}, MENU on the main screen opens screen {held.screen()['number']}"))
    return out


# One large sample behind small ones: before, the bar jumped by its share of the file in one step and stood at 100 percent
# while it loaded. Last, so the finale has reads of its own.
SMOOTH_TABLE = {sampleset.FIRST_USER + i: (f"s{i + 1}", 480000 if i == 9 else 12000) for i in range(10)}
SMOOTH_STEP = 100               # permille: the largest step between two looks 10 ms apart that is still smooth


def case_smooth(payload, flash):
    """A card with one large sample: the progress follows the bytes read (the parser reads up to 64 KiB at a time) and runs on
    within a read at this load's rate, so it never jumps by the large sample's share, counts up, never stands above the end of
    the read under way, and divides by the size of the file."""
    run = Run(payload, flash, table=SMOOTH_TABLE, limit=15.0)
    frames, first, bad = mismatches(run)
    out, steps = progress_checks(run, frames, "smooth")
    out.append(finale_check(run, [st[7] for _, _, st, _, _ in overlay_frames(run, held=True)], need=not held_over(run)))   # the finale may play over the main screen; the hold limit may end it before 95 percent
    out[-1]["id"] = "loadbar:smooth_finale_from_95"
    share = round(1000 * 480000 / sum(f for _, f in SMOOTH_TABLE.values()))
    out.append(entry("smooth_no_jump", steps and max(steps) <= SMOOTH_STEP and first is not None and not bad and not run.m.asserts,
                     f"the largest step between two looks is {max(steps) if steps else None} permille (limit {SMOOTH_STEP}); the large sample is about {share} permille "
                     f"of the audio, which was one step before; {len(frames)} looks, each the picture of its key" + (f"; frames that differ at {bad[:5]} ms" if bad else "")))
    return out


def held_over(run):
    """True when the overlay ended because it stood HOLD_MS over the main screen, not because the pictures were through."""
    return run.main_at is not None and run.over_at is not None and run.over_at - run.main_at >= spec.HOLD_MS - 100


def paced(run, name, cut=False):
    """The pictures run behind the progress: in order, never more than one further at once, never ahead of the progress, every
    progress picture and every picture of the finale's loop shown; with `cut` the hold limit may end them early, then every
    picture up to the last one seen. (entries, the looks, the pictures behind the progress)."""
    frames, first, bad = mismatches(run, held=True)
    blob = run.anim()
    n, m = struct.unpack_from("<HH", blob, 6)
    idx = [index(st[7]) for _, _, st, _, _ in frames]
    jumps = [b - a for a, b in zip(idx, idx[1:])]
    ahead = [round(t) for t, _, st, _, _ in frames if index(st[7]) > loading_anim.progress_index(n, st[P_SHOWN])]
    loops = sorted({loop_of(st[7]) - 1 for _, _, st, _, _ in frames if loop_of(st[7])})
    behind = [loading_anim.progress_index(n, st[P_SHOWN]) - index(st[7]) for _, _, st, _, _ in frames]
    out = [entry(f"{name}_every_picture_in_order", frames and first is not None and not bad and not run.m.asserts and idx == sorted(idx)
                 and max(jumps, default=0) <= 1 and not ahead
                 and sorted(set(idx)) == list(range(n if not (cut and held_over(run)) else (idx[-1] + 1 if idx else n))),
                 f"{len(frames)} looks, pictures {idx[:1]} to {idx[-1:]}, {len(set(idx))} of {n} seen, at most {max(jumps, default=0)} further at once"
                 + (f"; ahead of the progress at {ahead[:3]} ms" if ahead else "") + (f"; frames that differ at {bad[:5]} ms" if bad else "")),
           entry(f"{name}_finale_played", loops == list(range(m)) or (cut and held_over(run)),
                 f"loop pictures {loops} of {m}" + ("; cut by the hold limit" if cut and held_over(run) else ""))]
    return out, frames, behind


def end_hold(run, frames, n):
    """(ms the last progress picture stood before the overlay was over, the loop pictures drawn over it)."""
    last = [(t, loop_of(st[7])) for t, _, st, _, _ in frames if index(st[7]) == n - 1]
    if not last or run.over_at is None:
        return None, []
    return run.over_at - last[0][0], sorted({j - 1 for _, j in last if j})


def case_paced(payload, flash):
    """A fast start (the sample swap loads only the live pattern's 16 of 200 samples, the progress jumps to the end): every
    picture up to the last is shown in turn, the overlay stays over the main screen until the last picture has stood END_MS with the
    finale's loop over it (at most HOLD_MS), then the main screen as it is. A slow start (16 samples of 40 s): the pictures keep up with
    the progress and the main screen comes after the same END_MS of the finale."""
    out = []
    fast = Run(payload, flash, samples=200, seconds=4, limit=20.0)
    off = Run(without_overlay(payload), flash, samples=200, seconds=4, limit=20.0)
    checks, frames, behind = paced(fast, "fast")
    out += checks
    at_done = [index(st[7]) for _, _, st, _, _ in frames if st[S_DONE // 4] == 1][:1]
    n = struct.unpack_from("<H", fast.anim(), 6)[0]
    clean = [f for f in fast.frames if f[3] == 1][-1][1] == [f for f in off.frames if f[3] == 1][-1][1]
    end, end_loops = end_hold(fast, frames, n)
    out.append(entry("fast_main_screen_waits", at_done and at_done[0] < n - 10 and fast.main_at is not None and fast.over_at is not None
                     and end is not None and spec.END_MS - 60 <= end <= spec.END_MS + 200 and len(end_loops) >= 2
                     and fast.over_at <= fast.main_at + spec.HOLD_MS + 200 and clean and fast.state()[0] == 2,
                     f"the load was done at picture {at_done} of {n}; the main screen came at {fast.main_at and round(fast.main_at)} ms, the overlay stayed until "
                     f"{fast.over_at and round(fast.over_at)} ms; the last picture stood {end and round(end)} ms (want {spec.END_MS}) with loop pictures {end_loops}, "
                     f"then the display equals the copy without the overlay: {clean}"))
    slow = Run(payload, flash, samples=16, seconds=40, limit=30.0)
    checks, frames, behind = paced(slow, "slow")
    out += checks
    late = slow.over_at - slow.main_at if slow.over_at is not None and slow.main_at is not None else None
    end, _ = end_hold(slow, frames, struct.unpack_from("<H", slow.anim(), 6)[0])
    out.append(entry("slow_keeps_up", frames and max(behind) <= 3 and late is not None and late <= spec.END_MS + 500
                     and end is not None and spec.END_MS - 60 <= end <= spec.END_MS + 200,
                     f"at most {max(behind, default=None)} pictures behind the progress; the overlay was over {late and round(late)} ms after the main screen, "
                     f"the last picture stood {end and round(end)} ms (want {spec.END_MS})"))
    return out


def blla(lists, n, m=0, loop_from=0, frame0=None, flags=0):
    """A loading animation file built by hand for the cases (docs/hintergrund/ladeanimation.md): `lists` are the change lists
    in file order, each a list of (offset, bytes) runs."""
    table = loading_anim.HEADER_BYTES + loading_anim.FRAME_BYTES
    at = table + 2 * len(lists)
    body, offsets = bytearray(), []
    for runs in lists:
        offsets.append(at + len(body))
        body += struct.pack("<H", len(runs))
        for off, data in runs:
            body += struct.pack("<H", off | (len(data) - 1) << 10) + bytes(data)
    head = b"BLLA" + bytes((1, loop_from)) + struct.pack("<HHHHBB", n, m, table, at + len(body), flags, 0)
    return head + bytes(frame0 or bytes(1024)) + b"".join(struct.pack("<H", o) for o in offsets) + bytes(body)


def big_file():
    """301 progress pictures, each a short stripe more, and a last list that fills the file to MAX_BYTES exactly."""
    lists = [[((k * 13) % 1000, bytes([k & 0xFF] * 8))] for k in range(1, 301)]
    rest = loading_anim.MAX_BYTES - len(blla(lists, 301))
    fill, off = [], 0
    while rest:
        cost = rest if rest <= 66 else (rest - 3 if rest in (67, 68) else 66)
        fill.append((off, bytes([0x5A] * (cost - 2))))
        rest -= cost
        off = (off + 64) % 960
    lists[-1] = lists[-1] + fill
    return blla(lists, 301)


def small_lists():
    return [[((k * 40) % 1000, bytes([0xF0 | k & 0xF] * 4))] for k in range(1, 21)]


def corrupt_files():
    """The three broken files the firmware has to refuse: wrong magic, a run past byte 1023, a list cut off by the size."""
    good = blla(small_lists(), 21)
    magic = b"BLLX" + good[4:]
    past = bytearray(good)
    first = struct.unpack_from("<H", past, struct.unpack_from("<H", past, 10)[0])[0]
    struct.pack_into("<H", past, first + 2, 1020 | 7 << 10)
    cut = bytearray(good)
    struct.pack_into("<H", cut, 12, len(good) - 3)
    return {"wrong_magic": magic, "run_past_1023": bytes(past), "list_cut_off": bytes(cut)}


def with_slot(payload, data):
    out = bytearray(payload)
    out[spec.ANIM_SLOT - IMAGE:spec.ANIM_SLOT - IMAGE + len(data)] = data
    return bytes(out)


def counted_run(payload, flash, **kw):
    """A Run that also counts the instructions of the animation's code from one call of compose to the next."""
    import unicorn
    compose = spec.build_code()[1]["compose"]
    counts, n = [], [0, None]

    class Counted(Run):
        def hook_loader(self):
            super().hook_loader()

            def step(u, a, s, d):
                if a == compose:
                    if n[1] is not None:
                        counts.append(n[0] - n[1])
                    n[1] = n[0]
                n[0] += 1
            self.m.uc.hook_add(unicorn.UC_HOOK_CODE, step, begin=spec.ANIM_CODE, end=spec.ANIM_CODE_END - 1)
            self.m.uc.ctl_flush_tb()
    return Counted(payload, flash, **kw), counts


def case_custom(payload, flash):
    """A custom animation on the card (Media/loading.blla): one at MAX_BYTES with 301 pictures is played, jumping over many pictures forward at
    once; three broken ones leave the default; one that loops while waiting plays its loop when the reads stop."""
    out = []
    big = big_file()
    if loading_anim.validate(big) is not None or len(big) != loading_anim.MAX_BYTES:
        raise SystemExit(f"the file at the limit is wrong: {loading_anim.validate(big)}, {len(big)} bytes")
    run, counts = counted_run(payload, flash, media=big, limit=25.0)
    frames, first, bad = mismatches(run, held=True)
    idx = [index(st[7]) for _, _, st, _, _ in frames]
    loading = [index(st[7]) for _, _, st, _, _ in frames if st[S_DONE // 4] != 1]
    jumps = [b - a for a, b in zip(idx, idx[1:])]
    step = (301 + 98) // 100     # once loaded the rest runs in at most 100 steps (load_bar.compose)
    out.append(entry("custom_at_the_limit", run.state()[A_FILE] == spec.ANIM_SLOT and len(frames) >= 30 and first is not None and not bad and not run.m.asserts
                     and idx == sorted(idx) and idx[0] <= 1 and loading and sorted(set(loading)) == list(range(idx[0], loading[-1] + 1)) and idx[-1] == 300
                     and max(b - a for a, b in zip(loading, loading[1:])) == 1 and max(jumps) <= step
                     and run.over_at is not None and run.over_at - run.main_at <= spec.HOLD_MS + 200,
                     f"a file of {len(big)} bytes with 301 pictures on the card is played (animation at {run.state()[A_FILE]:#x}): {len(frames)} looks, each its picture, "
                     f"pictures {idx[0] if idx else '?'} to {idx[-1] if idx else '?'}, {len(set(idx))} of them seen, one at a time while loading up to {loading[-1] if loading else '?'}, "
                     f"then at most {max(jumps) if jumps else None} further at once (limit {step}); "
                     f"main screen at {run.main_at and round(run.main_at)} ms, overlay over at {run.over_at and round(run.over_at)} ms"
                     + (f"; frames that differ at {bad[:5]} ms" if bad else "")))
    out.append(entry("custom_frame_cost", counts and max(counts) < 200000,
                     f"the animation's own code ran at most {max(counts) if counts else None} instructions from one frame to the next "
                     f"(median {sorted(counts)[len(counts) // 2] if counts else None}, {len(counts)} frames, the firmware's division not counted)"))
    for name, data in corrupt_files().items():
        why = loading_anim.validate(data)
        run = Run(payload, flash, limit=1.2, media=data)
        frames, first, bad = mismatches(run)
        out.append(entry(f"custom_{name}_shows_the_default", why and run.state()[A_FILE] == spec.ANIM_DEFAULT and frames and first is not None and not bad and not run.m.asserts,
                         f"refused ({why}): the animation is {run.state()[A_FILE]:#x} (the default {spec.ANIM_DEFAULT:#x}), "
                         f"{len(frames)} looks, each a picture of Blechy" + (f"; frames that differ at {bad[:5]} ms" if bad else "")))
    loops = [[((k * 8) % 1000, bytes([0xC3 + j] * 6))] for j, k in enumerate((3, 5, 7))]
    waiting = blla(small_lists() + loops, 21, m=3)
    run = Run(payload, flash, fail_at=0.5, limit=4.0, media=waiting)
    frames, first, bad = mismatches(run)
    since = {}
    for t, _, st, _, _ in frames:
        since.setdefault(st[P_SHOWN], t)
    looped = [(t, st[P_SHOWN]) for t, _, st, _, _ in frames if loop_of(st[7])]
    early = [round(t) for t, p in looped if t - since[p] < spec.STALL_MS - 60]
    shown = sorted({loop_of(st[7]) - 1 for _, _, st, _, _ in frames} - {-1})
    out.append(entry("custom_loop_while_waiting", run.state()[A_FILE] == spec.ANIM_SLOT and looped and not early and not bad and not run.m.asserts and len(shown) >= 2,
                     f"the reads stop at 0.5 s: from {round(looped[0][0]) if looped else None} ms the loop plays (pictures {shown}), never before the progress "
                     f"stood {spec.STALL_MS} ms" + (f"; too early at {early[:3]} ms" if early else "") + (f"; frames that differ at {bad[:5]} ms" if bad else "")))
    return out


def case_media(payload, flash):
    """Media/loading.blla on the card decides: without it Blechy plays even when the image's slot holds an animation; a file
    larger than MAX_BYTES is refused; byte 14 turns the loop off, picks Blechy or leaves the firmware's own window."""
    out = []
    good = blla(small_lists(), 21)
    run = Run(with_slot(payload, good), flash, limit=1.2)
    frames, first, bad = mismatches(run)
    out.append(entry("media_missing_plays_blechy", run.state()[A_FILE] == spec.ANIM_DEFAULT and frames and first is not None and not bad and not run.m.asserts,
                     f"no file on the card, a valid animation in the image's slot: the animation is {run.state()[A_FILE]:#x} (Blechy {spec.ANIM_DEFAULT:#x}), "
                     f"{len(frames)} looks, each his picture" + (f"; frames that differ at {bad[:5]} ms" if bad else "")))
    big = bytearray(big_file() + bytes(256))
    struct.pack_into("<H", big, 12, len(big))
    run = Run(payload, flash, limit=1.2, media=bytes(big))
    frames, first, bad = mismatches(run)
    out.append(entry("media_too_big_plays_blechy", loading_anim.validate(bytes(big)) and run.state()[A_FILE] == spec.ANIM_DEFAULT and frames and first is not None
                     and not bad and not run.m.asserts,
                     f"a file of {len(big)} bytes (limit {loading_anim.MAX_BYTES}): the animation is {run.state()[A_FILE]:#x}, Blechy, {len(frames)} looks"
                     + (f"; frames that differ at {bad[:5]} ms" if bad else "")))
    loops = [[((k * 8) % 1000, bytes([0xC3 + j] * 6))] for j, k in enumerate((3, 5, 7))]
    run = Run(payload, flash, fail_at=0.5, limit=3.0, media=blla(small_lists() + loops, 21, m=3, flags=loading_anim.NO_LOOP))
    frames, first, bad = mismatches(run)
    looped = [round(t) for t, _, st, _, _ in frames if loop_of(st[7])]
    out.append(entry("media_no_loop", run.state()[A_FILE] == spec.ANIM_SLOT and frames and not looped and not bad and not run.m.asserts,
                     f"byte 14 bit 0: the reads stop at 0.5 s, {len(frames)} looks, the loop never plays" + (f"; it did at {looped[:3]} ms" if looped else "")
                     + (f"; frames that differ at {bad[:5]} ms" if bad else "")))
    run = Run(payload, flash, limit=1.2, media=blla(small_lists(), 21, flags=loading_anim.BLECHY))
    frames, first, bad = mismatches(run)
    out.append(entry("media_blechy", run.state()[A_FILE] == spec.ANIM_DEFAULT and frames and first is not None and not bad and not run.m.asserts,
                     f"byte 14 bit 2: a valid file, the animation is {run.state()[A_FILE]:#x} (Blechy {spec.ANIM_DEFAULT:#x}), {len(frames)} looks"
                     + (f"; frames that differ at {bad[:5]} ms" if bad else "")))
    run = Run(payload, flash, media=blla(small_lists(), 21, flags=loading_anim.OFF))
    drawn = [round(t) for t, _, st, _, _ in run.frames if st[6] == 1]
    out.append(entry("media_off_shows_the_window", run.state()[0] == 2 and not overlay_frames(run) and run.main_at is not None and not run.m.asserts,
                     f"byte 14 bit 1: no look of the overlay, the overlay is over (state {run.state()[0]}), the main screen at {run.main_at and round(run.main_at)} ms"
                     + (f"; the overlay had drawn at {drawn[:3]} ms" if drawn else "")))
    return out


def app_file(payload, flash, expect):
    """An animation of the app's own (test/emulator-loading-anim.test.mjs): `expect` holds the file
    (src/loading-anim.mjs:encodeAnimation) and every picture as the app computes it (shownPicture, "index,loop", loop -1 for
    none). The file passes the checks, on the card as Media/loading.blla the overlay plays it and not Blechy, every look is one of its pictures, the app's
    pictures are the firmware's, the progress counts up and the loop plays from its percent on."""
    blob = bytes.fromhex(expect["anim"])
    out = [entry("app_file_passes_the_checks", loading_anim.validate(blob) is None and len(blob) <= loading_anim.MAX_BYTES,
                 f"the app's file of {len(blob)} bytes passes the firmware's checks; it goes on the card as Media/loading.blla")]
    run = Run(payload, flash, media=blob)
    frames, first, bad = mismatches(run)
    keys = [st[7] for _, _, st, _, _ in frames]
    seen = sorted({k & 0xFFFFFF for k in keys})
    out.append(entry("app_file_is_played", run.state()[A_FILE] == spec.ANIM_SLOT and len(frames) >= 30 and first is not None and not bad
                     and not run.m.asserts and run.main_at is not None,
                     f"the animation is {run.state()[A_FILE]:#x} (the slot {spec.ANIM_SLOT:#x}); {len(frames)} looks from {first and round(first)} ms, each a picture "
                     f"of the file for the key in the state" + (f"; frames that differ at {bad[:5]} ms" if bad else "")))
    named = lambda k: f"{index(k)},{loop_of(k) - 1 if loop_of(k) else -1}"
    n, m, _ = loading_anim._lists(blob)
    differ = [named(k) for k in seen if index(k) >= n or loop_of(k) > m or expect["pictures"].get(named(k)) != pictures(blob, k)[0].hex()]
    out.append(entry("app_pictures_are_the_firmwares", seen and not differ,
                     f"for each of the {len(seen)} keys shown ({[named(k) for k in seen]}) the app's picture equals what the overlay draws"
                     + (f"; differ: {differ[:5]}" if differ else "")))
    default = run.payload[spec.ANIM_DEFAULT - IMAGE:spec.ANIM_DEFAULT_END - IMAGE]
    n_def, m_def, _ = loading_anim._lists(default)
    blechy = {loading_anim.picture(default, k, j) for k in range(n_def) for j in (None, *range(m_def))}
    blechy |= {bytes(b ^ 0xFF for b in p) for p in blechy}
    as_blechy = [round(t) for t, fb, _, _, _ in frames if bytes(fb) in blechy]
    out.append(entry("app_not_blechy", frames and not as_blechy,
                     f"none of the {len(frames)} looks is one of Blechy's {len(blechy) // 2} pictures" + (f"; Blechy at {as_blechy[:5]} ms" if as_blechy else "")))
    loop_from = loading_anim.loop_from(blob)
    shown = [index(k) for k in keys]
    loops = [(st[P_SHOWN], loop_of(st[7])) for _, _, st, _, _ in frames if loop_of(st[7])]
    early = [p for p, _ in loops if loop_from and p < 10 * loop_from]
    out.append(entry("app_progress_and_loop", shown == sorted(shown) and len(set(shown)) >= 3 and len({j for _, j in loops}) >= 2 and not early,
                     f"progress pictures {sorted(set(shown))} in order; loop pictures {sorted({j - 1 for _, j in loops})} from "
                     f"{min((p for p, _ in loops), default=None)} permille (the file loops from {loop_from} percent)"
                     + (f"; loop too early at {early[:3]}" if early else "")))
    return out


def case_no_card(payload, flash):
    """Korg's build without a card and without e2sSample.all loads the PCM from the flash before the scheduler runs: the
    start image stays START_MS after that load's start, then the animation's first picture comes before the main screen, every picture in order behind the progress (at most one further
    per FRAME_MS, so a load shorter than the pictures ends with them behind), the finale plays,
    and the overlay ends over the main screen as with a card. Hacktribe does not load there (case_off)."""
    if not flash_loads(payload):
        return [entry("no_card_skipped", True, "this copy does not load the PCM from the flash at the start (Hacktribe): case_off covers it")]
    out = []
    bank = bytearray(flash or blank_flash())
    bank[PCM_BANK:PCM_BANK + PCM_BANK_SIZE] = synth_probe.build_bank([(f"W{i:03d}", synth_probe.sine(10000, 1 + i % 50)) for i in range(350)])
    for name, kw in (("no_card", {"card": False}), ("no_sample_file", {"samples": 0}), ("no_card_pcm", {"card": False, "flash": bytes(bank)})):
        run = Run(payload, kw.pop("flash", flash), limit=20.0, **kw)
        if run.state()[0] not in (1, 2):
            out.append(entry(f"{name}_from_the_load_start", False, f"the overlay never expected the load from the flash (state {run.state()[0]:#x}), "
                             f"main screen at {run.main_at and round(run.main_at)} ms with Korg's own bar"))
            continue
        checks, frames, behind = paced(run, name, cut=True)
        out += checks
        _, first, _ = mismatches(run, held=True)
        start = run.bar_start
        end, _ = end_hold(run, frames, struct.unpack_from("<H", run.anim(), 6)[0])
        out.append(entry(f"{name}_from_the_load_start", first is not None and start is not None and start + spec.START_MS <= first
                         and run.main_at is not None and first <= run.main_at and run.main_at is not None and run.over_at is not None and run.state()[0] == 2 and not run.m.asserts
                         and run.over_at <= run.main_at + spec.HOLD_MS + 200 and end is not None and spec.END_MS - 60 <= end <= spec.END_MS + 200,
                         f"the load from the flash began at {start and round(start)} ms, the first picture came at {first and round(first)} ms "
                         f"(the start image stays {spec.START_MS} ms, the picture comes before the main screen); "
                         f"at most {max(behind, default=None)} pictures behind the progress; main screen at {run.main_at and round(run.main_at)} ms, "
                         f"the overlay over at {run.over_at and round(run.over_at)} ms (state {run.state()[0]:#x}), the last picture stood {end and round(end)} ms"))
    return out


GROUPS = (case_bar, case_off, case_no_card, case_rescue, case_custom_image, case_card_error, case_look, case_power_while_loading, case_smooth, case_custom, case_media, case_paced,
          case_input_locked)


def group_entries(payload, flash, i):
    """check.py entries of case group i; each boots its own devices, so they can run side by side."""
    return GROUPS[i](payload, flash)


def cases_task(i):
    """group_entries in a worker (parallel.py)."""
    return group_entries(parallel.shared["payload"], parallel.shared["flash"], i)


def cases(payload, flash=None):
    return [e for i in range(len(GROUPS)) for e in group_entries(payload, flash, i)]


def shots(payload, flash, png_dir):
    """The display while the samples load, at 40 percent or more (docs/images/blech-laden.png)."""
    png_dir.mkdir(parents=True, exist_ok=True)
    run = Run(payload, flash, limit=0.0)
    for _ in range(400):
        run.dev.run(SAMPLE)
        st = run.state()
        if st[0] == 1 and st[6] == 1 and st[P_SHOWN] >= 400:
            break
    else:
        raise SystemExit("the load never got to 40 percent")
    run.dev.run(0.06)            # the display follows the state by a few frames
    run.m.png(png_dir / "blech-laden.png", scale=5)
    return {"percent": run.state()[P_SHOWN] // 10, "ms": round(run.m.time_ns / 1e6)}


def main():
    lifetime.load_gate()
    lifetime.exit_with_parent()
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("what", choices=("cases", "shots", "app"))
    p.add_argument("--expect", type=Path, help="app: the app's file and pictures (app_file)")
    p.add_argument("--png-dir", type=Path)
    p.add_argument("--patched", required=True, type=Path)
    p.add_argument("--flash", nargs="*", default=[], type=Path)
    p.add_argument("--only", type=int, help="run one group")
    a = p.parse_args()
    payload = a.patched.read_bytes()[0x100:]
    flash = load_flash(a.flash) if a.flash else None
    if a.what == "shots":
        if not a.png_dir:
            p.error("shots needs --png-dir")
        print(json.dumps(shots(payload, flash, a.png_dir), indent=1))
        return 0
    if a.what == "app":
        if not a.expect:
            p.error("app needs --expect")
        entries = app_file(payload, flash, json.loads(a.expect.read_text()))
        print(json.dumps(entries, indent=1))
        return 0 if all(e["ok"] for e in entries) else 1
    entries = group_entries(payload, flash, a.only) if a.only is not None else cases(payload, flash)
    print(json.dumps(entries, indent=1))
    return 0 if all(e["ok"] for e in entries) else 1


if __name__ == "__main__":
    sys.exit(main())
