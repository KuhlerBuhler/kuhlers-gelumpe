"""Emulator checks for the egg on the page VERSION of the BLECH menu (tools/patch/script_egg.s).

MENU five times in a row on VERSION starts the show, four times does nothing; the LEDs blink at most 3 times a second, the pads
go red, blue, purple; the display light walks the colour wheel; the display shows the word and the start image by turns; EXIT
goes back to VERSION, the first time through NEW SAMPLE 500 Unlocked for two seconds. The unlock is Global byte 251, which the
firmware keeps in the flash at switch-off (0x2300F7), and it stays there after a restart. menu_cases runs these as one part.

With the egg-sample patch (red and Hacktribe, tools/patch/egg_sample.py) the show first loads BLECH onto sample 500 (index 499):
its name, its metadata and its PCM in the DSP (the DSP model's image, word for word the reference decoder's), the voice's slot
lookup gives it an entry. Without room in the DSP memory the page says NOT ENOUGH STORAGE, no show runs, nothing is loaded and
the unlock byte stays; once there is room again the next try loads it. Saved sample libraries exclude the egg;
an unlocked start loads its built-in PCM.

    tools/emu/.venv/bin/python tools/emu/egg_cases.py --patched NEW.VSB
"""
import argparse
import json
import struct
import sys
from collections import Counter
from pathlib import Path

import unicorn

sys.path.insert(0, str(Path(__file__).parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "patch"))
import menu_cases as mc  # noqa: E402
import last_pattern_cases  # noqa: E402
import egg_sample  # noqa: E402
import ht_osc_cases as hc  # noqa: E402
import fat32  # noqa: E402
import sample_swap  # noqa: E402
from dsp_model import DspModel  # noqa: E402
from sdcard import MemoryMedium, SDCard  # noqa: E402
from splash_cases import Dev, SWITCH_SCREEN  # noqa: E402

M_EGG = mc.script_hooks.EGG_WORK         # the egg's state byte (script_egg.s:M_EGG)
EGG_SLOT = 251                          # *GLOBALS + 251
EGG_FLASH = 0x2300F7                    # that byte in the flash (byte 247 of the Globals block at 0x230000)
UNLOCKED = 0x5A
SINGLE, PAD1_RED, PAD1_BLUE = 18, 44, 45   # REC, the two LEDs of pad 1 (data/script/names.mjs)
STEP = 0.05                              # the look every 50 ms


def egg(dev):
    return dev.read(M_EGG, 1)[0]


def unlock_byte(dev):
    at = mc.synthaddr.tr(mc.POWER_SAVE_OBJECT) if mc.synthaddr.is_synth(dev.payload) else mc.POWER_SAVE_OBJECT
    globals_at = dev.u32(at)
    return dev.read(globals_at + EGG_SLOT, 1)[0] if globals_at else None


def lit(fb):
    return sum(bin(b).count("1") for b in fb)


def presses(dev, n):
    for _ in range(n):
        mc.press(dev, "menu", wait=0.15)


def watch(dev, seconds):
    """Every STEP: (REC, pad 1 red, pad 1 blue, backlight levels, lit pixels of the frame buffer)."""
    out = []
    for _ in range(int(seconds / STEP)):
        dev.run(STEP)
        leds = dev.m.leds
        out.append((leds.get(SINGLE, 0), leds.get(PAD1_RED, 0), leds.get(PAD1_BLUE, 0),
                    tuple(mc.state(dev, mc.S_BL_R + 4 * k) for k in range(3)), lit(mc.frame(dev))))
    return out


def flashes_per_second(values, seconds):
    ons = sum(1 for a, b in zip(values, values[1:]) if not a and b)
    return ons / seconds


def colours(samples):
    """The colours pad 1 showed, in order, one per lit stretch. The pad's two LEDs can go out in two flushes of the LED queue, a
    frame apart: red or blue straight into purple, with no dark look between, is one purple step."""
    out = []
    for red, blue in samples:
        colour = {(True, False): "red", (False, True): "blue", (True, True): "purple"}.get((bool(red), bool(blue)))
        if colour == "purple" and out and out[-1] in ("red", "blue"):
            out[-1] = "purple"
        elif colour and (not out or out[-1] != colour):
            out.append(colour)
        elif not colour and out and out[-1] != "off":
            out.append("off")
    return [c for c in out if c != "off"]


def cases(payload, flash=None):
    return (show_cases(payload, flash) + auto_save_cases(payload, flash) + sample_cases(payload, flash)
            + library_cases(payload, flash))


NAMES = 0xC047B08C              # the firmware's name table, 32 bytes a slot: +0x10 the category, +0x12 the wave number
META = 0xC036AD88               # its metadata, 0x45C a physical index: +0 DSP byte address, +4 PCM bytes, +11 loaded, +16 rate
PLAY = 0xC0362EE8               # its play table, 16 bytes a physical index: +0 the DSP start
CURSOR = 0xC00F9C80             # the DSP allocation pointer
DSP_TOP = 0x01C65EC0            # the free memory is this minus the cursor (0xC004E218)
ROW_OF = 0xC004E2F0             # (wave number minus 50) -> the physical index
VOICE_SLOT = 0xC0099788         # the voice's slot lookup: the slot's entry or 0
SAMPLE_TEST = 0xC007DEAC        # the firmware's test whether a slot holds a sample (model, slot): SELECT SAMPLE steps by it
TRANSPORT = 0xC06BC318          # not 0 while the sequencer plays or records


def has_egg_sample(payload):
    at = egg_sample.EGG_CODE + 4 - 0xC0000000
    return payload[at:at + 4] == egg_sample.EGG_MAGIC.to_bytes(4, "little")


def slot_499(dev):
    """(name, category, loaded byte, DSP address, PCM bytes, rate, play table start) of index 499."""
    rec = dev.read(NAMES + egg_sample.SLOT * 32, 32)
    name = rec[:16].split(b"\0")[0].decode("latin-1")
    wave = rec[0x12] | rec[0x13] << 8
    row = dev.call(ROW_OF, wave - 50)
    meta = META + 0x45C * row
    return (name, rec[0x10], dev.read(meta + 11, 1)[0], dev.u32(meta), dev.u32(meta + 4), dev.u32(meta + 16),
            dev.u32(PLAY + 16 * row))


def sample_cases(payload, flash=None):
    if not has_egg_sample(payload):
        return []
    out = []

    def add(name, ok, detail):
        out.append({"id": f"menu:egg_sample_{name}", "ok": bool(ok), "detail": detail})

    samples = egg_sample.read_wav()
    want = egg_sample.decode(egg_sample.encode(samples), len(samples))
    dev = mc.boot(payload, flash)
    dev.payload = payload
    dsp = DspModel.attach(dev.m)
    before = unlock_byte(dev)
    empty = slot_499(dev)
    add("locked_start_loads_nothing", before != UNLOCKED and empty[2] == 0 and dev.u32(egg_sample.EGG_DSP_AT) == 0,
        f"unlock byte {before}, 499 at the start {empty}")
    cursor = dev.u32(CURSOR)
    mc.goto_top(dev, mc.LIST_VERSION)
    shown = mc.texts_of(dev)

    dev.m.uc.mem_write(CURSOR, (DSP_TOP - 64000 + 2).to_bytes(4, "little"))     # two bytes short of the room the sample needs
    mark = len(dsp.uploads)
    presses(dev, 5)
    dev.run(0.3)
    refused = (egg(dev), mc.texts_of(dev), unlock_byte(dev), dev.u32(CURSOR), slot_499(dev)[2], len(dsp.uploads) - mark)
    add("no_room_message_and_stays_locked",
        refused == (2, ("NOT ENOUGH STORAGE", "free up space", "and try again"), before, DSP_TOP - 64000 + 2, 0, 0),
        f"egg, texts, unlock byte, cursor, loaded, uploads {refused}")
    dev.run(4.2)
    add("no_room_message_ends", (egg(dev), mc.texts_of(dev)) == (0, shown), f"4.5 s later {egg(dev)} {mc.texts_of(dev)}")

    dev.m.uc.mem_write(CURSOR, cursor.to_bytes(4, "little"))                     # room again, but the sequencer plays
    dev.m.uc.mem_write(TRANSPORT, (1).to_bytes(4, "little"))
    mark = len(dsp.uploads)
    presses(dev, 5)
    dev.run(0.3)
    busy = (egg(dev), mc.texts_of(dev), unlock_byte(dev), dev.u32(CURSOR), slot_499(dev)[2], len(dsp.uploads) - mark)
    add("playing_says_stop_play", busy == (2, ("NEW SAMPLE 500", "stop PLAY", ""), before, cursor, 0, 0),
        f"egg, texts, unlock byte, cursor, loaded, uploads {busy}")
    dev.run(4.2)
    dev.m.uc.mem_write(TRANSPORT, (0).to_bytes(4, "little"))
    mark = len(dsp.uploads)
    presses(dev, 5)
    dev.run(0.3)
    loaded = slot_499(dev)
    span = dsp.uploaded(mark)
    got = dsp.samples(loaded[3], len(want))
    add("retry_loads_the_sample",
        egg(dev) == 1 and unlock_byte(dev) == UNLOCKED and loaded[:3] == ("BLECH", egg_sample.CATEGORY, 1)
        and loaded[3] == cursor and loaded[4:7] == (64000, egg_sample.RATE, cursor) and dev.u32(CURSOR) == cursor + 64000,
        f"before {empty}, after {loaded}, cursor {cursor:#x} then {dev.u32(CURSOR):#x}, unlock byte {unlock_byte(dev)}")
    add("pcm_in_dsp_is_the_decoded_sample",
        span == (cursor, cursor + 64000) and got == want,
        f"uploads {span and tuple(hex(a) for a in span)}, {sum(1 for a, b in zip(got, want) if a != b)} of {len(want)} words differ")
    add("voice_finds_slot_500", dev.call(VOICE_SLOT, egg_sample.SLOT) != 0 and dev.call(VOICE_SLOT, 498) == 0,
        f"entry of 499 {dev.call(VOICE_SLOT, egg_sample.SLOT):#x}, of 498 {dev.call(VOICE_SLOT, 498):#x}")
    mc.press(dev, "exit", wait=0.3)
    dev.run(2.2)
    mark = len(dsp.uploads)
    presses(dev, 5)
    dev.run(0.3)
    again = (egg(dev), dev.u32(CURSOR), len(dsp.uploads) - mark)
    mc.press(dev, "exit", wait=0.3)
    add("later_shows_load_nothing", again == (1, cursor + 64000, 0) and not dev.m.asserts, f"egg, cursor, uploads {again}")

    swapping = dev.u32(sample_swap.STATE + sample_swap.OFF['MODE']) in (1, 2)
    dev.call(SWITCH_SCREEN, 14, 0)                                      # DATA UTILITY > EXPORT ALL SAMPLE
    dev.run(0.4)
    mc.press(dev, "menu")
    for _ in range(10):
        mc.press(dev, "edit_next")
    mc.press(dev, "menu", wait=1.0)
    mc.press(dev, "menu", wait=1.0)
    dev.run(30)
    card = bytes(dev.m.mmc.card.medium.data)
    volume = fat32.Volume(card)
    try:
        exported = volume.read(f"/KORG/{hc.folder(payload)}/e2sSample.all")
    except fat32.FatError:
        exported = b""
    finally:
        volume.close()
    at = struct.unpack_from("<I", exported, 16 + 4 * egg_sample.SLOT)[0] if len(exported) > 16 + 4 * 1000 else 0
    d = exported.find(b"data", at) if at else -1
    pcm = exported[d + 8:d + 8 + struct.unpack_from("<I", exported, d + 4)[0]] if d >= 0 else b""
    at = struct.unpack_from("<I", exported, 16 + 4 * egg_sample.SLOT)[0] if len(exported) > 16 + 4 * 1000 else None
    if swapping:
        code = dev.u32(mc.load_bar.ERR_CODE)
        add("export_is_refused", not exported and code == 0x40,
            f"{len(exported)} bytes exported, warning code {code:#x}")
    else:
        add("export_leaves_it_out", exported.startswith(b"e2s sample all") and at == 0,
            f"{len(exported)} bytes exported, index of 499 {at}")

    kept = last_pattern_cases.switch_off(dev)                           # the firmware keeps the unlock in the flash
    if kept is None or kept[EGG_FLASH] != UNLOCKED:
        add("unlocked_start_loads_it", False, "no switch-off with the unlock in the flash")
        return out
    dev = Dev(payload, kept, 0)
    dev.payload = payload
    dsp = DspModel.attach(dev.m)
    dev.m.insert_card(SDCard(MemoryMedium(card)))
    dev.run(10)
    restarted = slot_499(dev)
    got = dsp.samples(restarted[3], len(want))
    add("unlocked_start_loads_it",
        restarted[:3] == ("BLECH", egg_sample.CATEGORY, 1) and restarted[4:6] == (64000, egg_sample.RATE) and got == want
        and dev.u32(egg_sample.EGG_DSP_AT) == restarted[3] and egg(dev) in (0, 0xFF) and not dev.m.asserts,
        f"after the start {restarted}, {sum(1 for a, b in zip(got, want) if a != b)} words differ, egg {egg(dev)}")

    dev = Dev(payload, kept, 0)                                         # the same start with the DSP memory full
    dev.payload = payload
    calls = []

    def full(uc, *_):
        calls.append(True)
        uc.mem_write(CURSOR, (DSP_TOP - 64000 + 2).to_bytes(4, "little"))
    dev.m.uc.hook_add(unicorn.UC_HOOK_CODE, full, begin=egg_sample.EGG_CODE, end=egg_sample.EGG_CODE)
    dev.m.insert_card(SDCard(MemoryMedium(card)))
    dev.run(10)
    skipped = slot_499(dev)
    add("full_start_skips_it_silently",
        calls and skipped[2] == 0 and dev.m.screen() == 1 and egg(dev) in (0, 0xFF) and not dev.m.asserts,
        f"egg_load called {len(calls)}, 499 {skipped}, screen {dev.m.screen()}, egg {egg(dev)}")
    return out


def library_cases(payload, flash=None):
    """With a sample library on the card: the unlocked start loads 499 behind the library, and BLECH's own saving of another slot
    (a WAV import kept with WRITE) leaves 499 out of e2sSample.all."""
    if not has_egg_sample(payload):
        return []
    import swap_cases as c                                              # the swap's card and boot (imported here: it is large)
    import sample_import_menu_cases as menu
    from unittest.mock import patch
    out = []

    def add(name, ok, detail):
        out.append({"id": f"menu:egg_sample_{name}", "ok": bool(ok), "detail": detail})

    samples = egg_sample.read_wav()
    want = struct.pack(f"<{len(samples)}h", *egg_sample.decode(egg_sample.encode(samples), len(samples)))
    path = f"KORG/{c.cardstore.card_folder(payload)}/Sample/e2sSample.all"
    users = {500: ("existing", 1000)}
    extra = {"/imp.wav": c.plain_wav(20000).hex()}

    def index(data, slot):
        return struct.unpack_from("<I", data, 16 + 4 * slot)[0] if len(data) >= 4096 else None

    box = c.Box(payload, flash, users, [500], extra=extra)            # unlock once, the switch-off keeps it in the flash
    menu.ready(box)
    mc.for_build(box.payload)
    mc.keep_awake(box.dev)
    mc.goto_top(box.dev, mc.LIST_VERSION)
    presses(box.dev, 5)
    box.run(0.3)
    mc.press(box.dev, "exit", wait=0.3)
    box.run(2.2)
    kept = last_pattern_cases.switch_off(box.dev)
    if kept is None or kept[EGG_FLASH] != UNLOCKED:
        add("unlocked_start_loads_it_behind_the_library", False, "no switch-off with the unlock in the flash")
        return out
    image = bytes(box.m.mmc.card.medium.data)
    with patch.object(c, "card", lambda *_a, **_k: c.SDCard(c.MemoryMedium(bytearray(image)))):
        box = c.Box(payload, kept, users, [500], extra=extra, record_dsp=True)
    menu.ready(box)
    loaded = slot_499(box.dev)
    add("unlocked_start_loads_it_behind_the_library",
        loaded[:3] == ("BLECH", egg_sample.CATEGORY, 1) and box.resident(500)
        and box.dsp_bytes(loaded[3], len(want)) == want and not box.m.asserts,
        f"499 {loaded}, 500 loaded {box.resident(500)}")

    dev = box.dev                                                       # SAMPLE EDIT never shows the egg's sample on 500
    box.to_main()
    dev.call(c.SWITCH_SCREEN, 37, 0)
    box.run(0.4)
    model = dev.call(0xC0035AD8)
    tests = (dev.call(SAMPLE_TEST, model, egg_sample.SLOT), dev.call(SAMPLE_TEST, model, 500))
    dev.call(0xC007EC74, model, 500 - dev.u32(model + 0x3FC), 1)
    box.tap("menu", 0.5)
    seen = []
    for step in (-1, -1, 1, 1):
        dev.turn(step)
        box.run(0.3)
        seen.append(dev.u32(model + 0x3FC))
    add("sample_edit_skips_it", tests == (0, 1) and seen == [500] * 4 and not box.m.asserts,
        f"the firmware's sample test of 499 and 500 {tests}, SELECT SAMPLE's dial from 500 {seen}")
    box.tap("exit", 0.5)

    mc.for_build(box.payload)
    mc.keep_awake(box.dev)
    found, opened = menu.import_to_card(box)                            # BLECH saves another slot: WAV import
    box.to_main()
    data = menu.library(box, path)
    add("saving_another_slot_leaves_it_out",
        found and opened and index(data, menu.TARGET) and index(data, egg_sample.SLOT) == 0 and not box.m.asserts,
        f"import found {found}, opened {opened}, index of {menu.TARGET} {index(data, menu.TARGET)}, of 499 {index(data, egg_sample.SLOT)}")
    return out


def light_of(dev):
    return tuple(mc.state(dev, mc.S_BL_R + 4 * k) for k in range(3))


def auto_save_cases(payload, flash=None):
    """AUTO SAVE (on by default) compares the settings, the colour of the display light among them, when the BLECH screen is left.
    A screen switch of the firmware during the show ends the show first: the settings file keeps the colour from before, and the
    Globals with the unlock are not written either (the BLECH screen was left from level 1, not GLOBAL)."""
    dev = mc.boot(payload, flash, files=mc.CARD_FOLDER)
    dev.payload = payload
    mc.goto_top(dev, mc.LIST_VERSION)
    snap = dev.u32(mc.STATE + 0x1F8)                    # M_SNAP: AUTO SAVE took the checksum on entering
    light = light_of(dev)
    card = bytes(dev.m.mmc.card.medium.data)
    mc.count_erases(dev)
    presses(dev, 5)
    dev.run(1.0)
    during = (egg(dev), light_of(dev))
    mc.go(dev, 8)                                       # the firmware switches away while the show runs
    dev.run(0.5)
    after = (egg(dev), light_of(dev), dev.m.screen())
    same = bytes(dev.m.mmc.card.medium.data) == card
    return [{"id": "menu:egg_auto_save_keeps_the_show_out",
             "ok": bool(snap != 0 and during[0] == 1 and during[1] != light and after == (0, light, 8) and same and dev.erases == []
                        and not dev.m.asserts),
             "detail": f"checksum on entering {snap:#x}, light {light}, during the show {during}, after the switch {after}, "
                       f"card {'unchanged' if same else 'written'}, erases {dev.erases}"}]


def show_cases(payload, flash=None):
    out = []

    def add(name, ok, detail):
        out.append({"id": f"menu:egg_{name}", "ok": bool(ok), "detail": detail})

    dev = mc.boot(payload, flash)
    dev.payload = payload
    before = unlock_byte(dev)
    mc.goto_top(dev, mc.LIST_VERSION)
    shown = mc.texts_of(dev)
    presses(dev, 4)
    dev.run(0.5)
    first = before != UNLOCKED                          # a flash that was unlocked before shows no message
    add("four_presses_do_nothing", egg(dev) == 0 and mc.texts_of(dev) == shown and unlock_byte(dev) == before,
        f"egg {egg(dev)}, texts {mc.texts_of(dev)}, unlock byte {before} then {unlock_byte(dev)}")
    mc.press(dev, "edit_prev", wait=0.25)               # away and back: the count starts again
    mc.press(dev, "edit_next", wait=0.25)
    presses(dev, 1)
    add("count_starts_again_after_another_key", egg(dev) == 0 and mc.state(dev, mc.S_PAGE) == mc.LIST_VERSION,
        f"egg {egg(dev)} after 4 presses, EDIT away and back and one more")
    mc.goto_top(dev, 0)
    presses(dev, 1)                                     # MENU on another row goes into its group, no count
    mc.goto_top(dev, mc.LIST_VERSION)
    presses(dev, 5)
    started = (egg(dev), unlock_byte(dev), mc.state(dev, mc.S_LEVEL), mc.state(dev, mc.S_PAGE))
    add("five_presses_start_and_unlock", started == (1, UNLOCKED, 1, mc.LIST_VERSION), f"egg, unlock byte, level, page {started}")
    seen = watch(dev, 4.0)
    rec = [s[0] for s in seen]
    rate = flashes_per_second(rec, 4.0)
    add("leds_blink_at_most_3_a_second", 1.5 <= rate <= 3 and min(rec) == 0 and max(rec) == 255,
        f"REC lit {rate:.2f} times a second, levels {sorted(set(rec))}")
    pad = colours([(s[1], s[2]) for s in seen])
    add("pads_red_blue_purple", pad[:6] in (["red", "blue", "purple", "red", "blue", "purple"],
                                            ["blue", "purple", "red", "blue", "purple", "red"],
                                            ["purple", "red", "blue", "purple", "red", "blue"]), f"pad 1 showed {pad}")
    light = [s[3] for s in seen]
    add("display_light_walks_the_wheel", len(set(light)) >= 20 and all(max(c) == 15 for c in light),
        f"{len(set(light))} colours in 4 s, first {light[:3]}")
    pictures = [s[4] for s in seen]                     # a look can fall into the firmware's own drawing of the frame: the two
    two = [v for v, _ in Counter(pictures).most_common(2)]   # pictures shown most are the word and the image
    turns = [v for v in pictures if v in two]
    switches = sum(1 for a, b in zip(turns, turns[1:]) if a != b)
    add("word_and_start_image_by_turns", 3 <= switches <= 6 and len(two) == 2 and min(two) > 300 and len(turns) >= 0.9 * len(pictures),
        f"lit pixels {dict(Counter(pictures))}, {switches} changes between the two in 4 s")
    mc.press(dev, "exit", wait=0.3)
    message = (egg(dev), mc.texts_of(dev))
    dev.run(2.2)
    back = (egg(dev), mc.state(dev, mc.S_LEVEL), mc.state(dev, mc.S_PAGE), mc.texts_of(dev))
    settled = watch(dev, 1.0)
    want = (2, ("NEW SAMPLE 500", "Unlocked", "")) if first else (0, shown)
    add("exit_first_time_new_sample_message", message == want and back == (0, 1, mc.LIST_VERSION, shown),
        f"after EXIT {message}, 2.2 s later {back}")
    add("exit_gives_the_light_back", len(set((s[0], s[1], s[2], s[3]) for s in settled)) == 1 and not dev.m.asserts,
        f"LEDs and light over 1 s after the show {sorted(set((s[0], s[1], s[2], s[3]) for s in settled))}")
    presses(dev, 5)
    dev.run(0.5)
    again = egg(dev)
    mc.press(dev, "exit", wait=0.3)
    add("later_shows_skip_the_message", again == 1 and egg(dev) == 0 and mc.texts_of(dev) == shown,
        f"egg {again}, after EXIT {egg(dev)} {mc.texts_of(dev)}")
    kept = last_pattern_cases.switch_off(dev)
    add("unlock_kept_in_the_flash", kept is not None and kept[EGG_FLASH] == UNLOCKED,
        f"flash {EGG_FLASH:#x} after switch-off: {kept[EGG_FLASH] if kept else 'no switch-off'}")
    if kept is None:
        return out
    dev = mc.boot(payload, kept)
    dev.payload = payload
    mc.goto_top(dev, mc.LIST_VERSION)
    presses(dev, 5)
    dev.run(0.5)
    mc.press(dev, "exit", wait=0.3)
    add("unlock_survives_a_restart", unlock_byte(dev) == UNLOCKED and egg(dev) == 0 and mc.texts_of(dev) == shown,
        f"unlock byte {unlock_byte(dev)}, after the show and EXIT {egg(dev)} {mc.texts_of(dev)}")
    return out


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--patched", required=True)
    args = parser.parse_args()
    result = cases(Path(args.patched).read_bytes()[mc.HEADER:])
    print(json.dumps(result, indent=1))
    return 0 if all(c["ok"] for c in result) else 1


if __name__ == "__main__":
    sys.exit(main())
