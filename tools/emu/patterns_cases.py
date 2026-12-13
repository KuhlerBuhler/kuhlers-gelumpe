"""Emulator cases of the Patterns folder (tools/patch/script_patterns.s, plan 2026-11-14-patterns-ordner): EXPORT PATTERN and
EXPORT ALL PATTERN of DATA UTILITY write into KORG/blechtribe/Patterns, a card without that folder gets it, and IMPORT PATTERN's
and IMPORT ALL PATTERN's browser opens there (the card's root when the folder is missing). A backup in that folder is never
read at power-on: the start writes no pattern and the bank stays as the flash has it. Red and Hacktribe only; on the blue
neither is built yet, the groups report that and pass.

The groups run inside migrate_cases (GROUPS there), which check.py runs on every BLECH set.

    python3 tools/emu/patterns_cases.py --vsb PATCHED.VSB
"""

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools" / "patch"))
sys.path.insert(0, str(Path(__file__).parent))

import unicorn  # noqa: E402
import fat32  # noqa: E402
import menu_cases  # noqa: E402
import synthaddr  # noqa: E402
import lifetime  # noqa: E402

DATA_UTIL = 14                  # the screen of the menu Data Util; MENU enters its list (screen 15) at EXPORT PATTERN
FOLDER = "/KORG/blechtribe/Patterns"
EXPORT_AT = 0xC00371B0          # EXPORT PATTERN's call of the folder string, branched to pat_export_hook by the runtime
SINGLE_SIZE = 0x4100            # a .e2spat: header 0x100 and one pattern
ALL_SIZE = 0x10100 + 250 * 0x4000
BACKUP = f"{FOLDER}/electribe_sampler_allpattern.e2sallpat"
BANK = 0xC08B2940               # the 250 patterns in RAM, 0x4000 each (0xC004A350), read from the flash at about 80 ms
BLOCK = 0x4000
PATTERN_WRITE = 0xC004C28C      # (_, n, source, copy): the firmware's pattern write, slot and flash
PATTERN_PTR = 0xC033E6A4        # the pattern being edited, its block from +4


def entry(name, ok, detail):
    return {"id": f"patterns:{name}", "ok": bool(ok), "detail": str(detail)}


def redirected(payload):
    """True when EXPORT PATTERN's call is a branch into our code (the runtime of a red or Hacktribe set)."""
    if synthaddr.is_synth(payload):
        return False
    word = int.from_bytes(payload[EXPORT_AT - 0xC0000000:EXPORT_AT - 0xC0000000 + 4], "little")
    return word >> 24 == 0xEA


def files(dev):
    volume = fat32.Volume(bytes(dev.m.mmc.card.medium.data))
    try:
        return {path: e.size for path, e in volume.walk() if not e.attr & 0x10}
    finally:
        volume.close()


def open_function(dev, keys):
    """The keys of a walk start with MENU and EDIT right once per function before the one they open; the native list is opened
    at that function (the ring's MENU opens BLECH's groups) -> the keys after it. "again" in them opens that function anew."""
    assert keys[0] == "menu"
    rest = keys[1:]
    state = 0
    while rest and rest[0] == "edit_next":
        state += 1
        rest = rest[1:]
    menu_cases.goto_du_function(dev, state)
    return [(state if key == "again" else key) for key in rest]


def export(payload, flash, keys, seconds):
    dev = menu_cases.boot(payload, flash, files=menu_cases.CARD_FOLDER, adapter=True)
    for key in open_function(dev, keys):
        menu_cases.press(dev, key, wait=0.8)
    dev.run(seconds)
    return dev


def case_export(payload, flash):
    if not redirected(payload):
        return [entry("export_not_in_this_build", True, "the blue keeps the firmware's export folder")]
    dev = export(payload, flash, ("menu", "menu", "menu"), 0.5)
    single = files(dev)
    pats = {p: s for p, s in single.items() if p.endswith(".e2spat")}
    out = [entry("export_pattern_writes_into_patterns", list(pats) == [f"{FOLDER}/001_Init Pattern.e2spat"]
                 and list(pats.values()) == [SINGLE_SIZE] and not dev.m.asserts, pats)]
    dev = export(payload, flash, ("menu", "edit_next", "menu", "menu", "menu"), 15)
    every = {p: s for p, s in files(dev).items() if p.endswith(".e2sallpat")}
    out.append(entry("export_all_writes_into_patterns", every == {f"{FOLDER}/electribe_sampler_allpattern.e2sallpat": ALL_SIZE}
                     and not dev.m.asserts, every))
    return out


def case_import_browser(payload, flash):
    """IMPORT PATTERN and IMPORT ALL PATTERN open Korg's browser in Patterns. A walk is Korg's own (Upper Folder goes to SD:, the
    browser counts its levels itself and the start skipped them), leaving the import and starting it again opens Patterns again,
    and a card without the folder gets Korg's own way back to SD:."""
    if not redirected(payload):
        return [entry("import_not_in_this_build", True, "the blue keeps the firmware's export folder")]

    def walk(files, keys, read=None):
        dev = menu_cases.boot(payload, flash, files=files, adapter=True)
        opened = []
        name = lambda uc: dev.read(uc.reg_read(unicorn.arm_const.UC_ARM_REG_R1), 96).split(b"\0")[0].decode("latin-1")
        dev.m.uc.hook_add(unicorn.UC_HOOK_CODE, lambda uc, a, s, d: opened.append(name(uc)),
                          begin=0xC009E660, end=0xC009E660)                             # f_opendir
        if read is not None:
            dev.m.uc.hook_add(unicorn.UC_HOOK_CODE, lambda uc, a, s, d: read.append(name(uc)),
                              begin=menu_cases.FS_OPEN, end=menu_cases.FS_OPEN)
        for key in open_function(dev, keys):
            if key == "turn":
                dev.turn(1, 0.8)
            elif isinstance(key, int):
                menu_cases.goto_du_function(dev, key)
            else:
                menu_cases.press(dev, key, wait=0.8)
        return dev, opened

    patterns = "SD:/KORG/blechtribe/Patterns"
    with_folder = {**menu_cases.CARD_FOLDER, f"{FOLDER}/001_Init Pattern.e2spat": bytes(SINGLE_SIZE)}
    # IMPORT PATTERN (3/18): Patterns, Upper Folder, out of the import and into it again
    dev, opened = walk(with_folder, ("menu", "edit_next", "edit_next", "menu", "menu", "menu", "exit", "exit", "again", "menu", "menu"))
    out = [entry("import_opens_patterns_and_again_after_leaving", opened == [patterns, "SD:", patterns] and not dev.m.asserts, opened)]
    dev, opened = walk(with_folder, ("menu", "edit_next", "edit_next", "edit_next", "menu"))
    out.append(entry("import_all_opens_patterns", opened == [patterns] and not dev.m.asserts, opened))
    dev, opened = walk(menu_cases.CARD_FOLDER, ("menu", "edit_next", "edit_next", "edit_next", "menu"))
    out.append(entry("import_without_the_folder_opens_the_root", opened == [patterns, "SD:"] and not dev.m.asserts, opened))
    # the chosen file is read where the browser showed it (#590: the import built SD:/<name> from its own folder string)
    single, every = "001_Init Pattern.e2spat", "electribe_sampler_allpattern.e2sallpat"
    whole = backup(bytes(250 * BLOCK), 2)
    for label, files, keys, want in (
            ("import_reads_the_file_in_patterns", with_folder,
             ("menu", "edit_next", "edit_next", "menu", "menu", "turn", "menu"), f"{patterns}/{single}"),
            ("import_all_reads_the_file_in_patterns", {**menu_cases.CARD_FOLDER, BACKUP: whole},
             ("menu", "edit_next", "edit_next", "edit_next", "menu", "turn", "menu"), f"{patterns}/{every}"),
            ("import_without_the_folder_reads_the_root", {**menu_cases.CARD_FOLDER, f"/{single}": bytes(SINGLE_SIZE)},
             ("menu", "edit_next", "edit_next", "menu", "menu", "turn", "menu"), f"SD:/{single}")):
        read = []
        dev, _ = walk(files, keys, read)
        out.append(entry(label, want in read and not dev.m.asserts, read))
    return out


def backup(bank, count):
    """A .e2sallpat with the first `count` patterns of `bank`: header with KORG, the globals area left empty."""
    return b"KORG" + bytes(0xFC) + bytes(0x10000) + bytes(bank[:count * BLOCK])


def case_sample_browser(payload, flash):
    """The sample browser keeps its folder after a preview and an import, including repeated KORG entry."""
    if not redirected(payload):
        return [entry("sample_browser_not_redirected", True, "the blue has no Patterns browser hook")]
    import import_preview_cases as preview
    import swap_cases as swap

    wave = swap.plain_wav(preview.SHORT)
    box = swap.Box(payload, flash, swap.small(range(500, 506)), [500, 501],
                   extra={"/OUTSIDE/DEEP/TARGET.WAV": wave.hex(), "/KORG/MARKER.WAV": wave.hex()})
    opened = []

    def directory(uc, *_):
        at = uc.reg_read(box.m.A.UC_ARM_REG_R1)
        opened.append(bytes(uc.mem_read(at, 1024)).split(b"\0")[0].decode("latin1"))

    box.m.uc.hook_add(unicorn.UC_HOOK_CODE, directory, begin=0xC009E660, end=0xC009E660)
    menu_cases.for_build(payload)
    box.data_utility("import sample")
    box.tap("menu", .6)
    initial = list(opened)
    for folder in ("OUTSIDE", "DEEP"):
        preview.goto(box, folder)
        box.tap("menu", .6)
    preview.goto(box, "TARGET.WAV")
    preview.pad(box, 0)
    loaded = preview.bound(box)
    preview.release(box, 0)
    box.tap("menu", .5)
    for _ in range(20):
        delta = 507 - box.u32(0xC00F9CCC)
        if not delta:
            break
        box.dev.turn(max(-100, min(100, delta)), .1)
    destination = box.u32(0xC00F9CCC)
    box.tap("menu", 3)
    imported = box.until(lambda: box.u32(swap.spec.IMPORT_LOCK) == 0 and preview.step(box) == 2, 20)
    box.tap("menu", .6)
    for _ in range(2):
        if ".." not in preview.names(box):
            break
        preview.goto(box, "..")
        box.tap("menu", .6)
    attempts = []
    for _ in range(10):
        preview.goto(box, "KORG")
        box.tap("menu", .6)
        good = "MARKER.WAV" in preview.names(box)
        attempts.append((good, bytes(box.m.uc.mem_read(box.u32(preview.LIST + 0x318), 256)).split(b"\0")[0].decode("latin1")))
        if good:
            preview.goto(box, "..")
            box.tap("menu", .6)
    return [entry("sample_browser_starts_at_root", initial == ["SD:"], initial),
            entry("sample_preview_then_import", loaded and destination == 507 and imported,
                  f"preview {loaded}, destination {destination}, completed {imported}"),
            entry("sample_import_keeps_korg_accessible", all(good for good, _ in attempts),
                  f"attempts {attempts}, opened {opened}"),
            entry("sample_browser_no_assertion", not box.m.asserts, box.m.asserts)]


def case_browser_owner(payload, flash):
    """A Pattern -> Sample -> Pattern round opens Patterns with matching folder state."""
    if not redirected(payload):
        return [entry("browser_owner_not_redirected", True, "the blue has no Patterns browser hook")]
    import import_preview_cases as preview
    import swap_cases as swap

    box = swap.Box(payload, flash, swap.small(range(500, 506)), [500, 501],
                   extra={f"{FOLDER}/VERIFY.e2spat": bytes(SINGLE_SIZE).hex(),
                          "/OUTSIDE/DEEP/TARGET.WAV": swap.plain_wav(100).hex()})
    menu_cases.for_build(payload)
    box.data_utility("import pattern")
    box.tap("menu", .5)
    box.tap("menu", .5)
    first = "VERIFY.e2spat" in preview.names(box)
    box.to_main()
    box.data_utility("import sample")
    box.tap("menu", .5)
    if ".." in preview.names(box):
        preview.goto(box, "..")
        box.tap("menu", .5)
    for folder in ("OUTSIDE", "DEEP"):
        preview.goto(box, folder)
        box.tap("menu", .5)
    box.to_main()
    box.data_utility("import pattern")
    box.tap("menu", .5)
    box.tap("menu", .5)
    path = lambda at: bytes(box.m.uc.mem_read(box.u32(at), 256)).split(b"\0")[0].decode("latin1")
    paths = [path(0xC0691224), path(preview.LIST + 0x318)]
    return [entry("pattern_after_sample_owns_its_folder", first and "VERIFY.e2spat" in preview.names(box)
                  and paths == ["SD:" + FOLDER] * 2 and not box.m.asserts,
                  f"first {first}, folders {paths}, names {preview.names(box)}, assertions {box.m.asserts}")]


def start(payload, files, held=0, seconds=1.5):
    """Power-on with `files` on the card, noting every pattern write; runs past the first pattern selection."""
    dev = menu_cases.Dev(payload, None, held)
    dev.m.adapter = True
    dev.m.insert_card(menu_cases.SDCard(menu_cases.MemoryMedium(menu_cases.card_image(files))))
    writes = []
    dev.m.uc.hook_add(unicorn.UC_HOOK_CODE, lambda uc, a, s, d: writes.append(uc.reg_read(unicorn.arm_const.UC_ARM_REG_R1)),
                      begin=PATTERN_WRITE, end=PATTERN_WRITE)
    dev.m.run_until(seconds)
    return dev, writes


def changed(bank, patterns):
    out = bytearray(bank)
    for n in patterns:
        out[n * BLOCK + 0x100] ^= 0x55
    return out


def case_boot_keeps_flash(payload, flash):
    """A backup in Patterns that differs from the flash changes nothing at power-on: only IMPORT ALL PATTERN loads it."""
    if not redirected(payload):
        return [entry("boot_keeps_flash_not_in_this_build", True, "the blue reads no backup at power-on")]
    menu_cases.for_build(payload)
    plain, _ = start(payload, menu_cases.CARD_FOLDER, seconds=1.2)
    bank = plain.read(BANK, 250 * BLOCK)
    dev, writes = start(payload, {**menu_cases.CARD_FOLDER, BACKUP: backup(changed(bank, (0, 7, 249)), 250)}, seconds=3)
    ram = dev.read(BANK, 250 * BLOCK)
    return [entry("boot_with_backup_writes_no_pattern", writes == [] and ram == bank and not dev.m.asserts,
                  f"writes {writes}, bank as the flash: {ram == bank}")]


GROUPS = (case_export, case_import_browser, case_boot_keeps_flash, case_sample_browser, case_browser_owner)


def cases(payload, flash=None):
    return [e for group in GROUPS for e in group(payload, flash)]


def main():
    lifetime.load_gate()
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--vsb", required=True, type=Path)
    a = p.parse_args()
    result = cases(a.vsb.read_bytes()[0x100:])
    print(json.dumps(result, indent=1))
    sys.exit(0 if all(e["ok"] for e in result) else 1)


if __name__ == "__main__":
    main()
