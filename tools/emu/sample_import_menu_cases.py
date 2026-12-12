"""Exercise WAV import through the native Sampler menu on a generated SD card: MENU on Korg's slot chooser writes the
sample into the card library only. The swap loads it when the live pattern plays the slot or a part selects it, and
never evicts another sample for it."""
import argparse
import json
import struct
from pathlib import Path
from unittest.mock import patch

import swap_cases as c
import lifetime

IMPORT_CALL = 0xC0038DE0
IMPORT_STATUS = 0xC0038DE4
NATIVE_RESERVE = 0xC004EDF0
NATIVE_NAME = 0xC0099788
TARGET = 502
DEST = 0xC00F9CCC               # IMPORT SAMPLE's destination number (the slot plus one)
DEST_NAMED = 0xC006A2C8
ERROR_TEXT = 0xC0063144        # the error window has loaded the text for the code in r9
PCM_MAX = 0x1900000 - 32        # the most PCM bytes one sample may have (the DSP's user bank less the swap's guard)
MEMORY_FULL = 0x21
DEST_USED = 0xC007DEAC          # the firmware's own test: 1 when the slot's sample is in the DSP         # the selector has the name of the slot it shows in r0


def not_the_wave(dsp):
    """The DSP writes outside DRAW WAVE's fixed place: its loop is rendered at the first frame after the main screen and again
    when a part's OSC EDIT changes it, which with code moved can land inside a case; no import writes there."""
    return {at: v for at, v in dsp.items() if not c.DRAWN_WAVE_AT <= at < c.DRAWN_WAVE_AT + 1024}


def ready(box):
    return box.until(lambda: box.u32(c.spec.BOOT_LEASE) == 0 and box.m.screen() == 1, 30.0, 0.2)


def full_dsp(box):
    """Korg's import finds no room in the DSP; returns the cursor values seen when it returns."""
    cursor = box.u32(c.CURSOR)
    seen = []

    def model(uc, at, *_):
        if at == IMPORT_CALL:
            uc.mem_write(c.CURSOR, struct.pack("<I", c.spec.FIRMWARE["DSP_END"]))
        else:
            seen.append(box.u32(c.CURSOR))
            uc.mem_write(c.CURSOR, struct.pack("<I", cursor))

    for at in (IMPORT_CALL, IMPORT_STATUS):
        box.m.uc.hook_add(c.unicorn.UC_HOOK_CODE, model, begin=at, end=at)
    return seen


def import_to_card(box):
    """Import the WAV from the menu (MENU, slot chooser, MENU) and wait until the card library holds it."""
    found = c.steps_on(box, "import sample", [("menu", 1), ("turn1", 1), ("menu", 1), ("turn2", 1), ("menu", 3)])
    done = box.until(lambda: box.u32(c.spec.IMPORT_LOCK) == 0 and box.u32(c.spec.FILE_OWNER) == 0, 20.0)
    return found, done


def library(box, path):
    volume = c.fat32.Volume(bytes(box.m.mmc.card.medium.data))
    try:
        return volume.read(path)
    except c.fat32.NotFound:
        return b""
    finally:
        volume.close()


def cases(payload, *, missing=False, large=False, close_failure=False, live_target=False, flash=None):
    samples = {500: ("existing", 1000)}
    if large:
        samples.update(c.sampleset.sized(24, 26 * 1024 * 1024, first=520))
    original = c.sampleset.build({} if missing else samples)
    wave = c.plain_wav(20000)
    pcm = wave[44:]
    path = f"KORG/{c.cardstore.card_folder(payload)}/Sample/e2sSample.all"

    def remove_library(box):
        volume = c.fat32.Volume(box.m.mmc.card.medium.data)
        try:
            volume.delete(path)
        finally:
            volume.close()

    # live_target: part 2 of the live pattern already plays the slot the import fills
    box = c.Box(payload, flash, samples, [500, TARGET] if live_target else [500], extra={"/imp.wav": wave.hex()},
                record_dsp=True, before_boot=remove_library if missing else None)
    resident_before = box.residents()
    started = ready(box)
    targets, statuses, reserves, leases = [], [], [], []
    close_failed = []
    cursor = box.u32(c.CURSOR)
    cursor_during_import = []
    for address, register, rows in (
        (IMPORT_CALL, box.m.A.UC_ARM_REG_R1, targets),
        (IMPORT_STATUS, box.m.A.UC_ARM_REG_R0, statuses),
        (NATIVE_RESERVE, box.m.A.UC_ARM_REG_R0, reserves),
    ):
        def trace(uc, *_args, register=register, rows=rows):
            rows.append(uc.reg_read(register))
        box.m.uc.hook_add(c.unicorn.UC_HOOK_CODE, trace, begin=address, end=address)
    def streaming(*_):
        leases.append(box.u32(c.spec.IMPORT_LOCK))

    def model_full_dsp(uc, at, *_):
        if at == IMPORT_CALL:
            uc.mem_write(c.CURSOR, struct.pack("<I", c.spec.FIRMWARE["DSP_END"]))
        else:
            cursor_during_import.append(box.u32(c.CURSOR))
            uc.mem_write(c.CURSOR, struct.pack("<I", cursor))

    stream = box.sym["import_read"]
    box.m.uc.hook_add(c.unicorn.UC_HOOK_CODE, streaming, begin=stream, end=stream)
    if large:
        for at in (IMPORT_CALL, IMPORT_STATUS):
            box.m.uc.hook_add(c.unicorn.UC_HOOK_CODE, model_full_dsp, begin=at, end=at)
    if close_failure:
        def fail_source_close(uc, *_):
            if leases and not close_failed and uc.reg_read(box.m.A.UC_ARM_REG_R0) == c.spec.FIL:
                close_failed.append(True)
                uc.reg_write(box.m.A.UC_ARM_REG_R0, 1)
                uc.reg_write(box.m.A.UC_ARM_REG_PC, uc.reg_read(box.m.A.UC_ARM_REG_LR))

        close = c.spec.FIRMWARE["F_CLOSE"]
        box.m.uc.hook_add(c.unicorn.UC_HOOK_CODE, fail_source_close, begin=close, end=close)
    # the boot's last DSP upload (0x1C65AC0, from 0xC004EF8C) lands a few ms around ready(), as code layout decides
    box.run(0.5)
    before = dict(box.dsp)
    steps = [("menu", 1), ("turn1", 1), ("menu", 1), ("turn2", 1), ("menu", 3), ("menu", 1)]
    found = c.steps_on(box, "import sample", steps)
    # with the flash busy time modelled, appending to a large library outlasts the menu waits: let the import finish first
    box.until(lambda: box.u32(c.spec.IMPORT_LOCK) == 0, 30.0)
    box.to_main()
    mode_after_import = box.state("MODE")
    volume = c.fat32.Volume(bytes(box.m.mmc.card.medium.data))
    try:
        library = volume.read(path)
    except c.fat32.NotFound:
        library = b""
    finally:
        volume.close()
    entry_at = struct.unpack_from("<I", library, 16 + TARGET * 4)[0] if len(library) >= 4096 else 0
    expected = bytearray(original)
    if entry_at:
        struct.pack_into("<I", expected, 16 + TARGET * 4, entry_at)
    on_card = (entry_at == len(original) and library[:entry_at] == expected
               and library[entry_at:entry_at + 4] == b"RIFF"
               and library[entry_at + 44:entry_at + 44 + len(pcm)] == pcm)
    # the import only writes the card; the swap loads the slot when the live pattern plays it, never by evicting
    if live_target:
        box.until(lambda: box.resident(TARGET), 10.0)
    still_unloaded = not box.resident(TARGET)
    no_dsp_write = not reserves and not_the_wave(before) == not_the_wave(box.dsp)
    at_import = live_target and on_card
    loaded_at_import = box.resident(TARGET) and box.dsp_bytes(*box.extent(TARGET)) == pcm
    kept = set(resident_before) <= set(box.residents())
    dsp_as_expected = kept and (loaded_at_import if at_import else still_unloaded and no_dsp_write)
    name = box.dev.call(NATIVE_NAME, TARGET)
    visible = (name == c.NAMES + TARGET * 32 + 12
               and bytes(box.m.uc.mem_read(name, 4)) == b"imp\0")
    loaded_on_demand = False
    if on_card and visible and not live_target:
        part = box.dev.call(c.spec.FIRMWARE["PART"], 0)
        if missing:
            box.set_parts(box.u32(c.PATPTR) + 4, [TARGET])
            box.m.uc.mem_write(box.u32(part + 8) + 8, struct.pack("<H", TARGET))
            box.dev.call(0xC0099FFC, part)
        else:
            box.m.send([1, 1, 0, 1, 0])
        loaded_on_demand = (
            box.until(lambda: box.resident(TARGET) and box.u16(part + 0x34) == TARGET, 5.0)
            and box.dsp_bytes(*box.extent(TARGET)) == pcm
        )
    rebooted_pcm = None
    if large and on_card:
        image = bytes(box.m.mmc.card.medium.data)
        with patch.object(c, "card", lambda *args, **kwargs: c.SDCard(c.MemoryMedium(bytearray(image)))):
            # the boot loads the large sample from the card first: 13.8 s on the red build
            reboot = c.Box(payload, flash, samples, [TARGET], record_dsp=True, boot_limit_s=30.0)
        rebooted_pcm = (ready(reboot) and reboot.resident(TARGET) and reboot.dsp_bytes(*reboot.extent(TARGET)) == pcm
                        and not reboot.m.asserts)
    released = box.u32(c.spec.IMPORT_LOCK) == 0 and box.u32(c.spec.FILE_OWNER) == 0
    locked_while_streaming = bool(leases) and all(value == 1 for value in leases)
    details = dict(mode_after_import=mode_after_import, started=started, found=found, targets=targets, statuses=statuses,
                   card_unchanged=library == original, card_pcm_exact=on_card,
                   initially_unloaded=still_unloaded, no_dsp_write=no_dsp_write, loaded_at_import=loaded_at_import,
                   name_visible=visible, loaded_on_demand=loaded_on_demand, residents_kept=kept,
                   file_bytes=len(library), modelled_full_cursor=cursor_during_import,
                   rebooted_pcm=rebooted_pcm, lock_released=released, close_failed=bool(close_failed),
                   locked_while_streaming=locked_while_streaming, asserts=box.m.asserts)
    case = ("creates_the_first_library" if missing else "extends_a_large_library" if large
            else "recovers_a_failed_source_close" if close_failure else "fills_a_slot_the_pattern_plays" if live_target
            else "appends")
    loads = "loads_it_without_eviction" if live_target else "only_loads_on_selection"
    return [c.entry(f"native_wav_import_{case}_and_{loads}",
                    started and found and targets == [TARGET] and statuses == [4 if close_failure else 0]
                    and mode_after_import == 1 and bool(close_failed) == close_failure and on_card
                    and dsp_as_expected and visible and (loaded_on_demand or live_target)
                    and locked_while_streaming and released and not box.m.asserts
                    and (not large or len(original) > 50 * 1024 * 1024 and rebooted_pcm
                         and cursor_during_import == [c.spec.FIRMWARE["DSP_END"]]), details)]


def occupied_case(payload, flash=None):
    samples = {500: ("offload", 1000), 505: ("active", 1000), 520: ("unused", 10000)}
    before = c.sampleset.build(samples)
    box = c.Box(payload, flash, samples, [505], cap=0x4000,
                extra={"/imp.wav": c.plain_wav(2000).hex()}, record_dsp=True)
    path = f"KORG/{c.cardstore.card_folder(payload)}/Sample/e2sSample.all"
    pcm_before = dict(box.dsp)
    resident_before = box.resident(500)
    status = []

    def outcome(uc, *_):
        status.append(uc.reg_read(box.m.A.UC_ARM_REG_R0))

    box.m.uc.hook_add(c.unicorn.UC_HOOK_CODE, outcome, begin=IMPORT_STATUS, end=IMPORT_STATUS)
    found = c.steps_on(box, "import sample", [("menu", 1), ("turn1", 1), ("menu", 1), ("menu", 3)])
    volume = c.fat32.Volume(bytes(box.m.mmc.card.medium.data))
    try:
        unchanged = volume.read(path) == before
    finally:
        volume.close()
    no_dsp_write = not_the_wave(box.dsp) == not_the_wave(pcm_before) and not box.resident(500)
    return c.entry("native_wav_import_refuses_an_unconfirmed_occupied_card_slot",
                   found and not resident_before and unchanged and no_dsp_write
                   and status == [4] and not box.m.asserts,
                   dict(found=found, initially_resident=resident_before, card_unchanged=unchanged,
                        no_dsp_write=no_dsp_write, status=status, asserts=box.m.asserts))



def admission_case(payload, flash=None):
    samples = {500: ("existing", 1000)}
    before = c.sampleset.build(samples)
    box = c.Box(payload, flash, samples, [500], extra={"/imp.wav": c.plain_wav(2000).hex()})
    transport = box.u32(0xC03405BC)
    transport_state = box.u32(transport + 0x308)
    started = []

    def native_start(*_):
        started.append(True)

    box.m.uc.hook_add(c.unicorn.UC_HOOK_CODE, native_start, begin=0xC0082F20, end=0xC0082F20)
    box.m.uc.mem_write(c.spec.IMPORT_LOCK, struct.pack("<I", 1))
    rejected_start = box.dev.call(0xC0082F1C, transport, 0)
    lock_after_start = box.u32(c.spec.IMPORT_LOCK)
    box.m.uc.mem_write(c.spec.IMPORT_LOCK, struct.pack("<I", 0))
    statuses = []

    def active_capture(uc, at, *_):
        if at == IMPORT_CALL:
            uc.mem_write(transport + 0x308, struct.pack("<I", 11))
        else:
            statuses.append(uc.reg_read(box.m.A.UC_ARM_REG_R0))
            uc.mem_write(transport + 0x308, struct.pack("<I", transport_state))

    for at in (IMPORT_CALL, IMPORT_STATUS):
        box.m.uc.hook_add(c.unicorn.UC_HOOK_CODE, active_capture, begin=at, end=at)
    steps = [("menu", 1), ("turn1", 1), ("menu", 1), ("turn2", 1), ("menu", 3)]
    found = c.steps_on(box, "import sample", steps)
    volume = c.fat32.Volume(bytes(box.m.mmc.card.medium.data))
    try:
        unchanged = volume.read(f"KORG/{c.cardstore.card_folder(payload)}/Sample/e2sSample.all") == before
    finally:
        volume.close()
    released = box.u32(c.spec.IMPORT_LOCK) == 0 and box.u32(c.spec.FILE_OWNER) == 0
    blocked = rejected_start == 0 and not started and lock_after_start == 1
    box.dev.call(0xC0083DB0, 42, 0)
    box.run(0.2)
    normal_start = box.dev.call(0xC0082F1C, transport, 0)
    started_after_import = (normal_start == 1 and started == [True] and box.u32(transport + 0x308) == 11
                            and box.u32(c.spec.IMPORT_LOCK) == 0)
    return c.entry("import_and_native_capture_exclude_each_other",
                   blocked and found and statuses == [4] and unchanged
                   and released and started_after_import and not box.m.asserts,
                   dict(capture_blocked=blocked, found=found, import_statuses=statuses,
                        card_unchanged=unchanged, lock_released=released,
                        normal_capture_still_starts=started_after_import, asserts=box.m.asserts))


def rejected_case(payload, flash, *, missing):
    samples = {500: ("existing", 1000)}
    path = f"KORG/{c.cardstore.card_folder(payload)}/Sample/e2sSample.all"
    before = None if missing else c.sampleset.build(samples)
    wave = bytearray(c.plain_wav(5000))
    struct.pack_into("<H", wave, 20, 0)

    def remove_library(box):
        volume = c.fat32.Volume(box.m.mmc.card.medium.data)
        try:
            volume.delete(path)
        finally:
            volume.close()

    box = c.Box(payload, flash, samples, [500], extra={"/imp.wav": wave.hex()},
                before_boot=remove_library if missing else None, record_dsp=True)
    started = ready(box)
    calls, statuses = [], []
    for address, register, events in ((IMPORT_CALL, box.m.A.UC_ARM_REG_R1, calls),
                                      (IMPORT_STATUS, box.m.A.UC_ARM_REG_R0, statuses)):
        def trace(uc, *_args, register=register, events=events):
            events.append(uc.reg_read(register))
        box.m.uc.hook_add(c.unicorn.UC_HOOK_CODE, trace, begin=address, end=address)
    pcm = dict(box.dsp)
    found = c.steps_on(box, "import sample",
                       [("menu", 1), ("turn1", 1), ("menu", 1), ("turn2", 1), ("menu", 3)])
    volume = c.fat32.Volume(box.m.mmc.card.medium.data)
    try:
        data = volume.read(path)
    except c.fat32.NotFound:
        data = None
    finally:
        volume.close()
    mode = box.state("MODE")
    uncertain = box.u32(c.spec.FILE_OWNER + 8)
    unchanged = before == data and pcm == box.dsp
    return c.entry("native_wav_import_rejection_preserves_" + ("missing_library" if missing else "active_swap"),
                   started and found and calls == [TARGET] and statuses == [4] and unchanged
                   and mode == 1 and uncertain == 0 and not box.m.asserts,
                   dict(found=found, targets=calls, statuses=statuses, unchanged=unchanged,
                        mode=mode, uncertain=uncertain, asserts=box.m.asserts))

def destination_names_case(payload, flash=None):
    """IMPORT SAMPLE's destination shows the name of every slot that holds a sample: a factory slot from the card file
    the swap keeps on the card, a user slot in the DSP, user slots the swap keeps on the card, and a slot just imported
    to the card."""
    # slot 300 is a factory slot whose sample the card file holds, the swap keeps it on the card like 501 to 503
    samples = {300: ("f300", 40000), **{s: (f"s{s}", 40000) for s in range(500, 506)}}
    box = c.Box(payload, flash, samples, [500], cap=0x40000, extra={"/imp.wav": c.plain_wav(20000).hex()})
    started = ready(box)
    swapped = box.state("MODE") == 1 and box.residents() == [500] and not box.resident(300)
    shown = {}

    def named(uc, *_):
        text = bytes(uc.mem_read(uc.reg_read(box.m.A.UC_ARM_REG_R0), 17)).split(b"\0")[0].decode("latin-1")
        shown[box.u32(DEST) - 1] = text

    box.m.uc.hook_add(c.unicorn.UC_HOOK_CODE, named, begin=DEST_NAMED, end=DEST_NAMED)

    def look(slots):
        found = box.data_utility("import sample")
        box.tap("menu", 1.0)
        box.dev.turn(1, 1.0)
        box.tap("menu", 1.0)
        for slot in slots:
            box.m.uc.mem_write(DEST, struct.pack("<I", slot))
            box.dev.turn(1, 0.6)
        return found

    def table(slot):
        return bytes(box.m.uc.mem_read(c.NAMES + slot * 32 + 12, 16)).split(b"\0")[0].decode("latin-1")

    # a factory slot with its sample in the DSP, when the build and the flash give one; 498 is DRAW WAVE's, the selector
    # steps over it
    factory = [slot for slot in range(497, 17, -1) if box.dev.call(DEST_USED, 0, slot)][:1]
    slots = factory + [300, 500, 501, 502, 503]
    found = look(slots)
    expected = {slot: table(slot) for slot in slots}
    before = {slot: shown.get(slot) for slot in slots}
    # import onto the free slot 506 (number 507): the card holds it, the DSP does not
    box.m.uc.mem_write(DEST, struct.pack("<I", 506))
    box.dev.turn(1, 0.6)
    box.tap("menu", 3.0)
    box.until(lambda: box.u32(c.spec.IMPORT_LOCK) == 0 and box.u32(c.spec.FILE_OWNER) == 0, 20.0)
    box.to_main()
    data = library(box, f"KORG/{c.cardstore.card_folder(payload)}/Sample/e2sSample.all")
    imported_on_card = len(data) >= 4096 and struct.unpack_from("<I", data, 16 + 506 * 4)[0] != 0 and not box.resident(506)
    shown.clear()
    found_again = look([506])
    after_import = shown.get(506)
    box.to_main()
    ok = (started and swapped and found and found_again and before == expected
          and all(expected[s] for s in slots) and imported_on_card and after_import == "imp" and not box.m.asserts)
    return c.entry("import_destination_shows_the_names_of_used_slots", ok,
                   dict(factory=factory, mode=box.state("MODE"), residents=box.residents(), expected=expected, shown=before,
                        imported_on_card=imported_on_card, shown_after_import=after_import, asserts=box.m.asserts))


def size_limit_case(payload, flash=None, *, over, full=False):
    """A WAV with more PCM than the DSP's user bank holds is refused with Korg's own "Memory Full" window before the
    library is touched; one at the limit gets as far as the library write (store_put). Streaming 25 MiB takes 18 minutes
    in the emulator under load, so the write is cut short there unless `full` (measured once, docs/hintergrund/sample-swap.md)."""
    nbytes = PCM_MAX + 2 if over else PCM_MAX
    pcm = bytearray(nbytes)
    pcm[:4], pcm[-4:] = b"\x11\x22\x33\x44", b"\x55\x66\x77\x88"
    wave = (b"RIFF" + struct.pack("<I", 36 + nbytes) + b"WAVEfmt " + struct.pack("<IHHIIHH", 16, 1, 1, 48000, 96000, 2, 16)
            + b"data" + struct.pack("<I", nbytes) + bytes(pcm))
    samples = {500: ("existing", 1000)}
    original = c.sampleset.build(samples)
    path = f"KORG/{c.cardstore.card_folder(payload)}/Sample/e2sSample.all"
    box = c.Box(payload, flash, samples, [500], extra={"/imp.wav": wave.hex()}, record_dsp=True)
    started = ready(box)
    statuses, texts = [], []
    box.m.uc.hook_add(c.unicorn.UC_HOOK_CODE, lambda uc, *_: statuses.append(uc.reg_read(box.m.A.UC_ARM_REG_R0)),
                      begin=IMPORT_STATUS, end=IMPORT_STATUS)

    def window(uc, *_):
        texts.append(bytes(uc.mem_read(uc.reg_read(box.m.A.UC_ARM_REG_R9), 12)).split(b"\0")[0].decode("latin-1"))

    box.m.uc.hook_add(c.unicorn.UC_HOOK_CODE, window, begin=ERROR_TEXT, end=ERROR_TEXT)
    pcm_before = dict(box.dsp)
    writes = []

    def write_started(uc, *_):
        writes.append(True)
        if not over and not full:
            uc.reg_write(box.m.A.UC_ARM_REG_R0, 4)
            uc.reg_write(box.m.A.UC_ARM_REG_PC, uc.reg_read(box.m.A.UC_ARM_REG_LR))

    box.m.uc.hook_add(c.unicorn.UC_HOOK_CODE, write_started, begin=box.sym["store_put"], end=box.sym["store_put"])
    found = box.data_utility("import sample")
    for key, wait in [("menu", 1), ("turn1", 1), ("menu", 1), ("turn2", 1), ("menu", 3)]:
        box.dev.turn(int(key[4:]), wait) if key.startswith("turn") else box.tap(key, wait)
    done = box.until(lambda: bool(statuses), 400.0)
    box.run(2.0)
    left_main = box.m.screen() != 1               # the window and the browser behind it, not the main screen
    box.to_main()
    box.until(lambda: box.u32(c.spec.IMPORT_LOCK) == 0 and box.u32(c.spec.FILE_OWNER) == 0, 30.0)
    data = library(box, path)
    entry_at = struct.unpack_from("<I", data, 16 + TARGET * 4)[0] if len(data) >= 4096 else 0
    stored = (entry_at == len(original) and data[entry_at + 44:entry_at + 48] == b"\x11\x22\x33\x44"
              and data[entry_at + 44 + nbytes - 4:entry_at + 44 + nbytes] == b"\x55\x66\x77\x88")
    unchanged = data == original and pcm_before == box.dsp
    released = box.u32(c.spec.IMPORT_LOCK) == 0 and box.u32(c.spec.FILE_OWNER) == 0
    ok = (started and found and done and released and not box.m.asserts
          and ((statuses == [MEMORY_FULL] and texts == ["Memory Full"] and left_main and unchanged and not writes) if over
               else (writes == [True] and (statuses == [0] and stored and not texts if full else "Memory Full" not in texts))))
    return c.entry("native_wav_import_" + ("refuses_a_wav_over_the_user_bank" if over else "takes_a_wav_at_the_user_bank_limit" if full else "reaches_the_library_write_at_the_user_bank_limit"), ok,
                   dict(started=started, found=found, statuses=statuses, window_texts=texts, window_up=left_main,
                        card_unchanged=unchanged, card_has_wav=stored, library_writes=len(writes), file_bytes=len(data), lock_released=released,
                        asserts=box.m.asserts))


def all_cases(payload, flash=None):
    return (cases(payload, flash=flash) + cases(payload, missing=True, flash=flash)
            + [size_limit_case(payload, flash, over=True), size_limit_case(payload, flash, over=False)]
            + cases(payload, large=True, flash=flash) + cases(payload, close_failure=True, flash=flash)
            + cases(payload, live_target=True, flash=flash) + [occupied_case(payload, flash), admission_case(payload, flash),
                destination_names_case(payload, flash)])


def main():
    lifetime.load_gate()
    lifetime.exit_with_parent()
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--patched", required=True, type=Path)
    parser.add_argument("--only", choices=("limit_over", "limit_at", "limit_full", "append", "missing", "large", "close_failure", "live", "occupied", "admission", "names"))
    args = parser.parse_args()
    payload = args.patched.read_bytes()[c.HEADER:]
    picks = dict(limit_over=lambda: [size_limit_case(payload, over=True)], limit_at=lambda: [size_limit_case(payload, over=False)],
                 limit_full=lambda: [size_limit_case(payload, over=False, full=True)],
                 append=lambda: cases(payload), missing=lambda: cases(payload, missing=True),
                 large=lambda: cases(payload, large=True), close_failure=lambda: cases(payload, close_failure=True),
                 live=lambda: cases(payload, live_target=True), occupied=lambda: [occupied_case(payload)],
                 admission=lambda: [admission_case(payload)], names=lambda: [destination_names_case(payload)])
    checks = picks[args.only]() if args.only else all_cases(payload)
    print(json.dumps(checks, indent=2))
    return 0 if all(case["ok"] for case in checks) else 1


if __name__ == "__main__":
    raise SystemExit(main())
