# SPDX-License-Identifier: GPL-2.0-only
"""DATA UTILITY groups, native child states and flat escape paths."""
import hashlib
import struct

from unicorn import UC_HOOK_CODE
from unicorn.arm_const import UC_ARM_REG_R1, UC_ARM_REG_R2

import fat32
import machine
import menu_cases as mc
import sampleset
import synthaddr
import synth_probe as sp
from data_utility import DUG_STATE, SET_TITLE, goto_du_function, native_state

LEVEL = 11
NAMES = ('PATTERN', 'AUDIO', 'SAMPLE', 'BLECH', 'SYSTEM')
KINDS = {42: 'EXPORT ALL CUSTOM', 3: 'EXPORT ALL PLUGINS', 43: 'EXPORT ALL EFFECTS',
         40: 'SET INIT PATTERN', 68: 'IMPORT SAMPLE', 69: 'SAMPLE EDIT', 75: 'EXPORT PCM'}
NATIVE_TITLES = ('EXPORT PATTERN', 'EXPORT ALL PATTERN', 'IMPORT PATTERN', 'IMPORT ALL PATTERN',
                 'INITIALIZE PATTERN', 'EXPORT AUDIO', 'EXPORT P.SET AUDIO', 'EXPORT CHAIN AUDIO',
                 'IMPORT SAMPLE', 'EXPORT SAMPLE', 'EXPORT ALL SAMPLE', 'CARD FORMAT', 'FACTORY RESET', 'SOFTWARE UPDATE')


def entry(name, ok, detail):
    return {'id': f'menu:du_groups_{name}', 'ok': bool(ok), 'detail': str(detail)}


def groups():
    pages = mc.du_pages()
    return [list(range(5)) + ([128 | 40] if 'SET INIT PATTERN' in pages else []),
            [5, 6, 7], [128 | 68, 128 | 69] + [128 | 75] * mc.PCM_PAGE if mc.US_PAGE else [8, 9, 10],
            [128 | kind for kind in (42, 3, 43) if KINDS[kind] in pages],
            [mc.DU_FUNCS - 3, mc.DU_FUNCS - 2, mc.DU_FUNCS - 1]]


def title_for(dev, code):
    if code & 128:
        return KINDS[code & 127]
    return NATIVE_TITLES[code + (3 if dev.synth and code >= 8 else 0)]


class Titles:
    def __init__(self, dev):
        self.dev = dev
        self.last = ''
        at = dev.a(SET_TITLE)
        self.hook = dev.m.uc.hook_add(UC_HOOK_CODE, self.drawn, begin=at, end=at)

    def drawn(self, uc, *_):
        at = uc.reg_read(UC_ARM_REG_R1)
        self.last = bytes(uc.mem_read(at, 128)).split(b'\0')[0].decode('latin-1')

    def current(self):
        if self.dev.screen()['number'] == mc.MENU:
            return mc.text(self.dev, mc.S_TITLE)
        return self.last


def current(dev, titles):
    screen = dev.screen()['number']
    return (screen, mc.state(dev, mc.S_LEVEL) if screen == mc.MENU else None,
            mc.counter(dev), titles.current())


def open_groups(dev, group=0):
    mc.go(dev, 14)
    mc.press(dev, 'menu', wait=.4)
    if dev.screen()['number'] != mc.MENU or mc.state(dev, mc.S_LEVEL) != LEVEL:
        return False
    for _ in range(5):
        if mc.state(dev, mc.S_PAGE) == group:
            return True
        mc.press(dev, 'edit_next', wait=.2)
    return False


def open_entry(dev, group, index):
    if not open_groups(dev, group):
        return False
    mc.press(dev, 'menu', wait=.4)
    for _ in range(8):
        if mc.counter(dev) == (index, len(groups()[group])):
            return True
        mc.press(dev, 'edit_next', wait=.2)
    return False


def navigation_cases(payload, flash=None):
    dev = mc.boot(payload, flash, adapter=True)
    titles = Titles(dev)
    out = []
    opened = open_groups(dev)
    out.append(entry('opens', opened and current(dev, titles) == (mc.MENU, LEVEL, (0, 5), 'PATTERN'), current(dev, titles)))
    if not opened:
        return out
    seen = []
    for _ in range(6):
        seen.append(current(dev, titles))
        mc.press(dev, 'edit_next', wait=.2)
    wanted = [(mc.MENU, LEVEL, (i % 5, 5), NAMES[i % 5]) for i in range(6)]
    out.append(entry('ring', seen == wanted and mc.tab(dev) == 'Data Util', seen))
    for delta in (1, -1):
        old = mc.state(dev, mc.S_PAGE)
        dev.turn(delta, wait=.25)
        shown = current(dev, titles)
        out.append(entry(f'wheel_{delta}', shown == (mc.MENU, LEVEL, ((old + delta) % 5, 5), NAMES[(old + delta) % 5]), shown))
    for group, codes in enumerate(groups()):
        open_groups(dev, group)
        mc.press(dev, 'menu', wait=.4)
        shown = []
        for _ in codes:
            shown.append(current(dev, titles))
            mc.press(dev, 'edit_next', wait=.25)
        start = shown[0][2][0]
        ordered = codes[start:] + codes[:start]
        expected = [(mc.MENU if code & 128 else 15, mc.LEVEL_DU if code & 128 else None,
                     ((start + i) % len(codes), len(codes)), title_for(dev, code)) for i, code in enumerate(ordered)]
        out.append(entry(f'entries_{NAMES[group].lower()}', shown == expected and current(dev, titles) == shown[0], shown))
        mc.press(dev, 'edit_prev', wait=.25)
        backward = current(dev, titles)
        mc.press(dev, 'edit_next', wait=.25)
        out.append(entry(f'wrap_{NAMES[group].lower()}', current(dev, titles) == shown[0] and backward == shown[-1], (backward, current(dev, titles))))
        mc.press(dev, 'exit', wait=.3)
        back = current(dev, titles)
        mc.press(dev, 'exit', wait=.3)
        out.append(entry(f'exit_{NAMES[group].lower()}', back == (mc.MENU, LEVEL, (group, 5), NAMES[group]) and dev.screen()['number'] == 14 and dev.u32(DUG_STATE) == 0, (back, dev.screen(), dev.u32(DUG_STATE))))
    open_entry(dev, 4, 2)
    mc.press(dev, 'exit', wait=.3)
    mc.press(dev, 'exit', wait=.3)
    mc.press(dev, 'menu', wait=.3)
    out.append(entry('remembers_group', current(dev, titles) == (mc.MENU, LEVEL, (4, 5), 'SYSTEM'), current(dev, titles)))
    mc.press(dev, 'menu', wait=.3)
    out.append(entry('remembers_native_entry', current(dev, titles) == (15, None, (2, 3), 'SOFTWARE UPDATE'), current(dev, titles)))
    if mc.INIT_PAGE:
        open_entry(dev, 0, 5)
        mc.press(dev, 'exit', wait=.3)
        mc.press(dev, 'exit', wait=.3)
        mc.press(dev, 'menu', wait=.3)
        mc.press(dev, 'menu', wait=.3)
        out.append(entry('remembers_blech_entry', current(dev, titles) == (mc.MENU, mc.LEVEL_DU, (5, 6), 'SET INIT PATTERN'), current(dev, titles)))
    out.append(entry('navigation_no_asserts', not dev.m.asserts, dev.m.asserts))
    return out


def sample_start(payload, flash=None):
    """What mc.boot takes for a start with two samples on the card that loses no event of Korg's queue."""
    files = {**mc.CARD_FOLDER, '/KORG/blechtribe/Sample/e2sSample.all': sampleset.build({500: ('ONE', 120), 501: ('TWO', 160)})}
    seconds = 4.0 if synthaddr.is_synth(payload) else 1.2
    return {'files': files, 'seconds': seconds, 'step': mc.steady_step(payload, flash, files, seconds)}


def native_cases(payload, flash=None):
    out = []
    synth = synthaddr.is_synth(payload)
    start = sample_start(payload, flash)
    # Separate boots keep pending native export jobs out of another function's input path.
    for name in ('EXPORT PATTERN', 'EXPORT ALL PATTERN', 'IMPORT PATTERN', 'IMPORT ALL PATTERN',
                 'INITIALIZE PATTERN', 'EXPORT AUDIO', 'EXPORT P.SET AUDIO',
                 'EXPORT CHAIN AUDIO', 'CARD FORMAT', 'FACTORY RESET', 'SOFTWARE UPDATE') + (() if synth else ('IMPORT SAMPLE', 'EXPORT SAMPLE')):
        dev = mc.boot(payload, flash, adapter=True, **start)
        mc.after_loading_animation(dev)
        titles = Titles(dev)
        code = native_state(dev, name)
        group, index = next((g, codes.index(code)) for g, codes in enumerate(groups()) if code in codes)
        if not open_entry(dev, group, index):
            out.append(entry('native_' + name.lower().replace(' ', '_'), False, current(dev, titles)))
            continue
        made = []
        at = 0xC007A114 if synth else 0xC008A840
        dev.m.uc.hook_add(UC_HOOK_CODE, lambda uc, *_: made.append((uc.reg_read(UC_ARM_REG_R1), uc.reg_read(UC_ARM_REG_R2))), begin=at, end=at)
        mc.press(dev, 'menu', wait=.5)
        entered = (dev.screen(), mc.counter(dev), dev.u32(DUG_STATE), titles.current())
        if name == 'IMPORT PATTERN':
            obj = mc.screen_object(dev)
            before = dev.u32(obj + 0x20)
            mc.press(dev, 'edit_next', wait=.25)
            allowed = (11, 12) if synth else (14, 15)
            after = dev.u32(obj + 0x20)
            out.append(entry('substate_edit', before in allowed and after in allowed and mc.counter(dev) == (index, len(groups()[group]))
                             and dev.u32(DUG_STATE) == group + 1, (before, after, mc.counter(dev))))
            mc.press(dev, 'edit_prev', wait=.2)
            mc.press(dev, 'menu', wait=.4)
            child = (dev.screen()['number'], mc.counter(dev), dev.u32(DUG_STATE))
            out.append(entry('import_pattern_picker', child == (17, (index, len(groups()[group])), group + 1), child))
        if name in ('IMPORT SAMPLE', 'IMPORT ALL PATTERN'):
            expected_screen = (32 if synth else 39) if name == 'IMPORT SAMPLE' else (35 if synth else 43)
            out.append(entry('child_' + name.lower().replace(' ', '_'), entered[0]['number'] == expected_screen and entered[2] == group + 1 and entered[1] == (index, len(groups()[group])), entered))
        if name == 'SOFTWARE UPDATE':
            out.append(entry('software_update_question', bool(entered[0]['window']) and made[:1] == [(index, len(groups()[group]))], (entered, made)))
        if name == 'INITIALIZE PATTERN':
            out.append(entry('initialize_pattern_question', dev.u32(mc.screen_object(dev) + 0x20) == (17 if synth else 20), entered))
        if name == 'CARD FORMAT':
            out.append(entry('card_format_question', dev.u32(mc.screen_object(dev) + 0x20) == (15 if synth else 18), entered))
        mc.press(dev, 'exit', wait=.4)
        after = current(dev, titles)
        if name == 'EXPORT AUDIO':
            ok = after[0] == 14
        elif name == 'EXPORT SAMPLE' and entered[0]['number'] == 15 and entered[3] == name:
            # with the sample swap on, MENU on EXPORT SAMPLE opens nothing, the same in the flat list; EXIT then leaves the page for its group
            ok = after[0] == mc.MENU and after[2] == (group, len(groups()))
        else:
            ok = after == (15, None, (index, len(groups()[group])), name)
        out.append(entry('native_' + name.lower().replace(' ', '_'), ok and not dev.m.asserts, (entered, after, dev.m.asserts)))
    if synth:
        sample_flash = flash if flash is not None else sp.blank_synth_flash(machine, sp.build_bank(sp.synthetic_waves()))
        dev = mc.boot(payload, sample_flash, adapter=True, seconds=4.0, files={**mc.CARD_FOLDER, '/KORG/blechtribe/Sample/e2sSample.all': sampleset.build({500: ('ONE', 120), 501: ('TWO', 160)})})
        mc.after_loading_animation(dev)
        titles = Titles(dev)
        reached = open_entry(dev, 2, 1)
        mc.press(dev, 'menu', wait=.4)
        inside = current(dev, titles)
        mc.press(dev, 'edit_next', wait=.25)
        next_page = current(dev, titles)
        mc.press(dev, 'exit', wait=.4)
        back = current(dev, titles)
        mc.press(dev, 'exit', wait=.3)
        up = current(dev, titles)
        out.append(entry('blue_sample_edit', reached and inside == (mc.MENU, 10, (0, 10), 'SELECT SAMPLE')
                         and next_page == (mc.MENU, 10, (1, 10), 'START POINT')
                         and back == (mc.MENU, mc.LEVEL_DU, (1, len(groups()[2])), 'SAMPLE EDIT')
                         and up == (mc.MENU, LEVEL, (2, 5), 'SAMPLE') and not dev.m.asserts,
                         (inside, next_page, back, up, dev.m.asserts)))
    return out


def fallback_cases(payload, flash=None):
    out = []
    dev = mc.boot(payload, flash, adapter=True)
    titles = Titles(dev)
    open_entry(dev, 0, 0)
    foreign = mc.DU_FUNCS - 3
    dev.m.uc.mem_write(mc.screen_object(dev) + 0x20, struct.pack('<I', foreign))
    mc.press(dev, 'edit_next', wait=.3)
    shown = current(dev, titles)
    out.append(entry('foreign_entry_goes_flat', dev.u32(DUG_STATE) == 0 and shown[:3] == (15, None, (foreign + 1, mc.DU_FUNCS + len(mc.du_pages()))), shown))
    open_entry(dev, 0, 2)
    dev.m.uc.mem_write(mc.screen_object(dev) + 0x25, b'\0')
    mc.press(dev, 'exit', wait=.3)
    out.append(entry('restricted_exit_ignores_stale_group', dev.screen()['number'] == 14 and dev.u32(DUG_STATE) == 0,
                     (dev.screen(), dev.u32(DUG_STATE))))
    open_entry(dev, 1, 0)
    mc.go(dev, 1)
    cleared_main = dev.u32(DUG_STATE)
    open_entry(dev, 4, 0)
    mc.go(dev, 14)
    out.append(entry('leaving_clears_group', cleared_main == 0 and dev.u32(DUG_STATE) == 0, (cleared_main, dev.u32(DUG_STATE))))
    expected = 'SOFTWARE UPDATE'
    actual = goto_du_function(dev, native_state(dev, expected))
    out.append(entry('direct_probe_title', actual == expected and dev.u32(DUG_STATE) == 0, actual))
    repeated = goto_du_function(dev, native_state(dev, 'CARD FORMAT'))
    actual = goto_du_function(dev, native_state(dev, expected))
    out.append(entry('direct_probe_repeated', repeated == 'CARD FORMAT' and actual == expected and dev.u32(DUG_STATE) == 0, (repeated, actual)))
    no_card = mc.boot(payload, flash, adapter=True, card=False)
    mc.go(no_card, 14)
    mc.press(no_card, 'menu', wait=.3)
    shown = (no_card.screen(), mc.counter(no_card), mc.state(no_card, mc.S_ON))
    out.append(entry('restricted_flat', shown[0]['number'] == 15 and shown[1] == (0, 3) and shown[2] == 1 and no_card.u32(DUG_STATE) == 0 and not no_card.m.asserts, shown))
    killed = mc.boot(payload, flash, held=mc.KILL, adapter=True)
    mc.go(killed, 14)
    mc.press(killed, 'menu', wait=.3)
    shown = (killed.screen(), mc.counter(killed), mc.state(killed, mc.S_ON))
    out.append(entry('unarmed_flat', shown[0]['number'] == 15 and shown[1] == (0, mc.DU_FUNCS) and shown[2] != 1 and not killed.m.asserts, shown))
    held = mc.boot(payload, flash, held=0x140000, adapter=True, seconds=6.0)
    panel = held.m.u32(held.m.profile.value('panel'))
    held_mode = held.m.u32(panel + 0x20)
    shown = (held.screen(), mc.counter(held), mc.state(held, mc.S_ON), held_mode)
    out.append(entry('held_start_native', shown[0]['number'] == 15 and shown[1] == (mc.DU_FUNCS - 1, mc.DU_FUNCS)
                     and shown[2] != 1 and shown[3] == 8 and not held.m.asserts, shown))
    held_bare = mc.boot(payload, flash, held=0x140000, adapter=True, card=False, seconds=6.0)
    panel = held_bare.m.u32(held_bare.m.profile.value('panel'))
    held_mode = held_bare.m.u32(panel + 0x20)
    shown = (held_bare.screen(), mc.counter(held_bare), mc.state(held_bare, mc.S_ON), held_mode)
    out.append(entry('held_restricted_flat', shown[0]['number'] == 15 and shown[1] == (0, 3)
                     and shown[2] != 1 and shown[3] == 8 and not held_bare.m.asserts, shown))
    if mc.INIT_PAGE:
        without = bytearray(payload)
        without[mc.INIT_CODE - mc.IMAGE:mc.INIT_CODE - mc.IMAGE + 4] = b'\xff' * 4
        plain = mc.boot(without, flash, adapter=True)
        plain_titles = Titles(plain)
        open_entry(plain, 0, 4)
        before = current(plain, plain_titles)
        mc.press(plain, 'edit_next', wait=.3)
        after = current(plain, plain_titles)
        out.append(entry('no_init_pattern', before == (15, None, (4, 5), 'INITIALIZE PATTERN') and after == (15, None, (0, 5), 'EXPORT PATTERN') and not plain.m.asserts, (before, after)))
    playing = mc.boot(payload, flash, adapter=True)
    playing.press(0x02, wait=.3)
    mc.go(playing, 14)
    mc.press(playing, 'menu', wait=.3)
    question = (playing.screen()['number'], playing.read(mc.screen_object(playing) + 0x25, 1)[0], playing.u32(DUG_STATE), playing.u32(0xC06BC318))
    mc.press(playing, 'exit', wait=.3)
    declined = (playing.screen()['number'], playing.u32(0xC06BC318))
    mc.go(playing, 14)
    mc.press(playing, 'menu', wait=.3)
    mc.press(playing, 'menu', wait=.4)
    confirmed = (playing.screen()['number'], mc.state(playing, mc.S_LEVEL), playing.u32(0xC06BC318))
    out.append(entry('stop_sequencer_confirmation', question[:2] == (14, 1) and question[2] not in range(1, 6) and question[3] == 1 and declined == (14, 1)
                     and confirmed == (mc.MENU, LEVEL, 0) and not playing.m.asserts,
                     (question, declined, confirmed, playing.m.asserts)))
    return out


def card_files(dev):
    volume = fat32.Volume(bytes(dev.m.mmc.card.medium.data))
    try:
        return {path: hashlib.sha256(volume.read(path)).hexdigest() for path, item in volume.walk() if not item.is_dir}
    finally:
        volume.close()


def same_files_cases(payload, flash=None):
    out = []
    mc.for_build(payload)
    start = sample_start(payload, flash)
    names = ('EXPORT PATTERN', 'EXPORT ALL CUSTOM') + (() if mc.US_PAGE else ('EXPORT ALL SAMPLE',))
    for name in names:
        results = []
        writes = []
        refused = []
        for grouped in (False, True):
            dev = mc.boot(payload, flash, adapter=True, **start)
            mc.after_loading_animation(dev)
            if name == 'EXPORT ALL CUSTOM':
                if grouped:
                    open_entry(dev, 3, 0)
                else:
                    mc.goto_du(dev, mc.du_pages().index(name))
            else:
                code = native_state(dev, name)
                if grouped:
                    group, index = next((g, codes.index(code)) for g, codes in enumerate(groups()) if code in codes)
                    open_entry(dev, group, index)
                else:
                    goto_du_function(dev, code)
            wrote = []
            at = dev.a(0xC009DFB8)
            dev.m.uc.hook_add(UC_HOOK_CODE, lambda *_: wrote.append(True), begin=at, end=at)
            mc.press(dev, 'menu', wait=.8)
            if name == 'EXPORT ALL SAMPLE':
                mc.press(dev, 'menu', wait=.6)
                mc.press(dev, 'menu', wait=2)
            results.append((card_files(dev), dev.m.asserts))
            writes.append(len(wrote))
            refused.append(dev.u32(mc.load_bar.ERR_CODE) == 0x40)
        # with the sample swap on (every library since it starts on), EXPORT ALL SAMPLE is refused the same way from both places
        done = all(writes) or (name == 'EXPORT ALL SAMPLE' and all(refused) and not any(writes))
        out.append(entry('same_files_' + name.lower().replace(' ', '_'), results[0][0] == results[1][0] and done and not results[0][1] and not results[1][1],
                         {'files': results, 'write_calls': writes, 'refused': refused}))
    return out


PCM_FILE = '/KORG/blechtribe/PCM/PCM.VSB'


def pcm_export_cases(payload):
    """EXPORT PCM (the blue): the file is the bank of the flash behind Korg's header, as the red's boot menu reads it
    (boot_menu_cases.py), a flash without a bank and a missing card write nothing, and the flash stays as it was."""
    mc.for_build(payload)
    if not mc.PCM_PAGE:
        return []
    out = []
    bank = sp.build_bank(sp.synthetic_waves())
    for name, sounds, card, said in (('writes_the_bank', bank, True, 'exported'), ('without_a_bank', None, True, 'no blue sounds')):
        dev = mc.boot(payload, sp.blank_synth_flash(machine, sounds), adapter=True, seconds=4.0, card=card)
        mc.after_loading_animation(dev)
        opened = open_entry(dev, 2, 2)
        page = (mc.text(dev, mc.S_TITLE), mc.text(dev, mc.S_LINE3))
        before = bytes(dev.m.flash.mem)
        mc.press(dev, 'menu', wait=.5)
        waited = .5
        while not mc.text(dev, mc.S_VALUE) and waited < 60:      # "Working..." stands meanwhile, the 8 MiB take their time on the card
            dev.run(.5)
            waited += .5
        shown = mc.text(dev, mc.S_VALUE)
        volume = fat32.Volume(bytes(dev.m.mmc.card.medium.data))
        files = {path: volume.read(path) for path, item in volume.walk() if not item.is_dir and '/PCM/' in path}
        volume.close()
        wrote = files.get(PCM_FILE)
        same = wrote is not None and sp.bank_of(wrote) == bank and wrote[:18] == b'KORG SYSTEM FILEE2' and wrote[0x3C:0x40] == struct.pack('<I', len(bank))
        out.append(entry('export_pcm_' + name, opened and page == ('EXPORT PCM', mc.PRESS) and shown == said and (same if sounds else not files)
                         and bytes(dev.m.flash.mem) == before and not dev.m.asserts, (page, shown, waited, {k: len(v) for k, v in files.items()}, same, dev.m.asserts)))
    return out
