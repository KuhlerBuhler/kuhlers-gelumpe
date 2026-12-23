# SPDX-License-Identifier: GPL-2.0-only
"""The WAV player (BLECH > PLAY WAV, tools/patch/player.s) on a virtual card, from the panel keys to the DSP's output.

The firmware's own FatFs, SD driver and DSP host port run as ARM code. PlayerModel stands in for the DSP: it reads the ring
at 48 kHz as recording_dsp.s does and keeps every frame it adds to the output. The Blackfin code itself is checked bit for
bit by tools/dsp/player_probe.py. The Sampler builds only: the blue has no player. No device access.

    PYTHONPATH=tools/patch tools/emu/.venv/bin/python tools/emu/player_cases.py --vsb BLECH.VSB [--group N] [--png DIR]
"""
import argparse
import io
import json
from pathlib import Path
import random
import struct
import sys
import wave

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(Path(__file__).parent)]
import fat32
import menu_cases as mc
from recording_cases import CaptureModel, HW_TRANSPORT, choose_record, has_hooks as has_recording, sample
from sdcard import MemoryMedium, SDCard
from splash_cases import Dev, user_flash
from tools.patch import recording_dsp as dsp_spec, recording_runtime, script_hooks
from tools.patch.synthaddr import is_synth

PLAYER = script_hooks.PLAYER
FIELDS = dict(REQUEST=4, PHASE=8, ERROR=12, CONTEXT=16, POSITION=20, TOTAL=24, LEVEL=28, GAPS=32)     # player.s:PL_*
E_CARD, E_NO_CARD, E_RATE, E_BITS = 1, 2, 4, 5
FOLDER = '/Recordings/'
RATE = 48000


def has_player(payload):
    return not is_synth(payload) and has_recording(payload) and b'PLAY WAV\0' in payload


def entry(name, ok, detail):
    return {'id': 'wav_player:' + name, 'ok': bool(ok), 'detail': str(detail)}


def noise(frames, seed, peak=32767):
    rng = random.Random(seed)
    return b''.join(struct.pack('<hh', rng.randint(-peak, peak), rng.randint(-peak, peak)) for _ in range(frames))


def wav(data, channels=2, rate=RATE, width=2):
    out = io.BytesIO()
    with wave.open(out, 'wb') as file:
        file.setnchannels(channels)
        file.setframerate(rate)
        file.setsampwidth(width)
        file.writeframes(data)
    return out.getvalue()


class PlayerModel(CaptureModel):
    """The player and the recording's tap of recording_dsp.s on one 48 kHz clock. The tap sees the pattern's own signal
    (own(), silence unless a case sets `loud`) plus the player."""

    def __init__(self, machine):
        super().__init__(machine)
        self.loud = False
        self.clock = self.now()
        self.heard = bytearray()        # what the player added, from the first frame after a start on
        self.taken = bytearray()        # what the recording's tap put into its ring
        self.put(dsp_spec.PLAY_POINTER, dsp_spec.PLAY_RING)
        self.put(dsp_spec.PLAY_EMPTY, 0)
        self.put(dsp_spec.PLAY_CONTROL, 0)

    def now(self):
        return int(self.m.time_ns * RATE // 1_000_000_000)

    def own(self, index):
        """Two signed 16-bit values, small enough that the sum with a quiet file never clips."""
        value = sample(index)
        return tuple((half - 0x8000) // 4 if self.loud else 0 for half in (value >> 16, value & 0xFFFF))

    def play(self):
        control, pointer = self.word(dsp_spec.PLAY_CONTROL), self.word(dsp_spec.PLAY_POINTER)
        level = control >> 16
        if not level & 0x8000:
            self.put(dsp_spec.PLAY_POINTER, dsp_spec.PLAY_RING)
            return 0, 0
        if not pointer & 31 and (pointer >> 5) & 0xFFFF == control & 0xFFFF:
            self.put(dsp_spec.PLAY_EMPTY, self.word(dsp_spec.PLAY_EMPTY) + 1)
            self.heard += bytes(4)
            return 0, 0
        frame = tuple(half * (0x10000 - level) >> 15 for half in struct.unpack('<hh', struct.pack('<I', self.word(pointer))))
        pointer += 4
        self.put(dsp_spec.PLAY_POINTER, dsp_spec.PLAY_RING if pointer == dsp_spec.PLAY_RING_END else pointer)
        self.heard += struct.pack('<hh', *frame)
        return frame

    def advance(self):
        if self.pending and self.m.time_ns >= self.pending[0]:
            words, self.pending = self.pending[1], None
            self.command(words)
        until, pointer = self.now(), self.word(self.state + 8)
        for index in range(self.clock, until):
            left, right = (a + b for a, b in zip(self.play(), self.own(index)))
            if self.active and self.word(self.state + 12) == dsp_spec.CAPTURE and self.tap_live:
                self.put(pointer, (left & 0xFFFF) << 16 | right & 0xFFFF)
                self.taken += struct.pack('<hh', left, right)
                pointer = self.ring + (pointer - self.ring + 4) % 19200
        self.clock = until
        if self.active:
            self.put(self.state + 8, pointer)


class Box:
    """A booted device with a card that holds `files` in Recordings."""

    def __init__(self, payload, files, flash=None):
        self.dev = Dev(payload, flash, adapter=True)
        mc.for_build(payload)
        self.medium = MemoryMedium(mc.card_image({FOLDER + name: data for name, data in files.items()}))
        self.dev.m.insert_card(SDCard(self.medium))
        self.dev.m.mmc.clock = lambda: self.dev.m.time_ns
        self.dsp = PlayerModel.attach(self.dev.m)
        self.dev.run(0.8)
        self.flash = user_flash(self.dev.m)

    def field(self, name):
        return self.dev.u32(PLAYER + FIELDS[name])

    def take(self, name):
        return self.dev.u32(script_hooks.NATIVE_RECORDING + recording_runtime.PUBLIC_FIELDS[name])

    def texts(self):
        return mc.texts_of(self.dev)

    def open_files(self):
        mc.goto_top(self.dev, mc.LIST_PLAYER)
        mc.press(self.dev, 'menu', 0.5)

    def start(self, limit=0.5):
        """ENTER on the selected file; -> seconds until it plays or ends with an error."""
        self.dsp.heard.clear()
        mc.press(self.dev, 'menu', 0.02)
        for step in range(int(limit / 0.01)):
            if self.field('PHASE') == 1 or self.field('ERROR'):
                return step * 0.01
            self.dev.run(0.01)
        return None

    def leave_menu(self):
        """EXIT from the view over the files, the row and the page BLECH to the pattern."""
        for _ in range(4):
            mc.press(self.dev, 'exit', 0.2)

    def wait_end(self, limit):
        end = self.dev.m.time_ns + limit * 1e9
        while self.field('PHASE') and self.dev.m.time_ns < end:
            self.dev.run(0.05)
        return self.field('PHASE') == 0

    def silent(self):
        return not self.dsp.word(dsp_spec.PLAY_CONTROL) & 0x80000000 and self.field('CONTEXT') == 0

    def healthy(self):
        return not self.dev.m.asserts and not self.dsp.faults and self.flash == user_flash(self.dev.m)

    def health(self):
        return f'assertions {self.dev.m.asserts}, DSP faults {self.dsp.faults[:3]}, user flash unchanged {self.flash == user_flash(self.dev.m)}'


def played(heard, data):
    """True when the output is the file, sample for sample, behind silence and with nothing but silence after it."""
    start = next((at for at in range(0, len(heard), 4) if heard[at:at + 4] != bytes(4)), len(heard))
    return heard[start:start + len(data)] == data and not any(heard[start + len(data):])


def file_cases(payload, flash=None, png=None):
    """A take longer than the DSP's ring, while a pattern plays; then a mono file."""
    stereo, mono = noise(3 * RATE + 777, 1), noise(RATE // 4, 2)
    box = Box(payload, {'REC0001.WAV': wav(stereo), 'REC0002.WAV': wav(mono, channels=1)}, flash)
    dev, out = box.dev, []
    dev.press(2, 0.1)                                   # PLAY
    pattern = dev.u32(HW_TRANSPORT)
    mc.goto_top(dev, mc.LIST_PLAYER)
    row = box.texts()
    mc.press(dev, 'menu', 0.5)
    files = box.texts()
    if png:
        dev.png(png / 'files.png')
    opened = box.start()
    dev.run(1.3)
    view, position, transport = box.texts(), box.field('POSITION'), dev.u32(HW_TRANSPORT)
    if png:
        dev.png(png / 'view.png')
    out.append(entry('page_opens_while_a_pattern_plays', pattern == 1 and row[0] == 'PLAY WAV' and transport == 1 and box.healthy(),
                     f'row {row}, files {files}, transport {pattern} then {transport}, {box.health()}'))
    out.append(entry('view_shows_the_time', RATE < position < 2 * RATE and '0:01' in ' '.join(view) and box.field('TOTAL') == len(stereo) // 4,
                     f'{view}, position {position} of {box.field("TOTAL")} frames'))
    ended = box.wait_end(4)
    out.append(entry('output_equals_the_file', opened is not None and ended and box.field('ERROR') == 0 and played(box.dsp.heard, stereo),
                     f'plays after {opened} s, ended {ended}, error {box.field("ERROR")}, {len(box.dsp.heard) // 4} frames out, {len(stereo) // 4} in the file'))
    out.append(entry('no_gaps', box.field('GAPS') == 0 and box.silent(), f'gaps {box.field("GAPS")}, DSP off and memory free {box.silent()}'))
    mc.press(dev, 'exit', 0.3)
    dev.turn(1, 0.3)
    box.start()
    ended = box.wait_end(3)
    both = b''.join(mono[at:at + 2] * 2 for at in range(0, len(mono), 2))
    out.append(entry('mono_plays_on_both_sides', ended and box.field('ERROR') == 0 and played(box.dsp.heard, both),
                     f'ended {ended}, error {box.field("ERROR")}, {len(box.dsp.heard) // 4} frames out, {len(both) // 4} in the file'))
    return out


def stop_cases(payload, flash=None, png=None):
    """ENTER stops and starts again from the beginning, the dial sets the level, EXIT leaves it playing."""
    data = noise(4 * RATE, 3)
    box = Box(payload, {'REC0001.WAV': wav(data)}, flash)
    dev, out = box.dev, []
    box.open_files()
    box.start()
    dev.run(0.3)
    mc.press(dev, 'menu', 0.05)
    dev.run(0.05)
    stopped = box.field('PHASE') == 0 and box.silent()
    frames = len(box.dsp.heard)
    dev.run(0.2)
    out.append(entry('enter_stops', stopped and len(box.dsp.heard) == frames and box.field('ERROR') == 0,
                     f'phase {box.field("PHASE")}, silent {stopped}, {frames // 4} frames heard, error {box.field("ERROR")}'))
    box.start()
    dev.run(0.2)
    heard = bytes(box.dsp.heard)
    out.append(entry('enter_starts_from_the_beginning', len(heard) > RATE // 2 and data.startswith(heard.lstrip(b'\0')[:4096]),
                     f'phase {box.field("PHASE")}, {len(heard) // 4} frames'))
    dev.turn(-10, 0.1)
    level, shown, control = box.field('LEVEL'), box.texts(), box.dsp.word(dsp_spec.PLAY_CONTROL)
    out.append(entry('dial_sets_the_level', level == 90 and '90' in ' '.join(shown) and 0x10000 - (control >> 16) == 90 * 90 * 0x8000 // 10000,
                     f'level {level}, {shown}, DSP control {control:#010x}'))
    if png:
        dev.png(png / 'level.png')
    box.leave_menu()
    outside = dev.screen()['number'], box.field('PHASE')
    out.append(entry('exit_leaves_it_playing', outside[0] != mc.MENU and outside[1] == 1, f'screen {outside[0]}, phase {outside[1]}'))
    out.append(entry('stop_health', box.healthy(), box.health()))
    return out


def format_cases(payload, flash=None, png=None):
    """Files the player refuses, each with its message, and a playable one after them."""
    good = noise(RATE // 5, 4)
    files = {'A44.WAV': wav(good, rate=44100), 'B24.WAV': wav(bytes(3 * 2 * 500), width=3), 'C.WAV': b'no wave file' * 40, 'D.WAV': wav(good)}
    box = Box(payload, files, flash)
    dev, out = box.dev, []
    box.open_files()
    for name, error, text in (('44100_hz', E_RATE, '48 kHz'), ('24_bit', E_BITS, '16 bit'), ('no_wav', 3, 'WAV')):
        box.start()
        dev.run(0.1)
        shown = ' '.join(box.texts()[1:])
        out.append(entry('refuses_' + name, box.field('ERROR') == error and box.field('PHASE') == 0 and text.lower() in shown.lower()
                         and box.silent() and not any(box.dsp.heard), f'error {box.field("ERROR")}, {box.texts()}, silent {box.silent()}'))
        if png:
            dev.png(png / f'refuses_{name}.png')
        mc.press(dev, 'exit', 0.3)
        dev.turn(1, 0.3)
    box.start()
    ended = box.wait_end(2)
    out.append(entry('plays_after_refused_files', ended and box.field('ERROR') == 0 and played(box.dsp.heard, good) and box.healthy(),
                     f'error {box.field("ERROR")}, {len(box.dsp.heard) // 4} frames, {box.health()}'))
    return out


def card_cases(payload, flash=None, png=None):
    """The card pulled while a file plays; then a card again."""
    data = noise(6 * RATE, 5)
    box = Box(payload, {'REC0001.WAV': wav(data)}, flash)
    dev, out = box.dev, []
    box.open_files()
    box.start()
    dev.run(0.3)
    dev.m.eject_card()
    ended = box.wait_end(6)                             # the card driver gives up on a read after 4 s
    dev.run(0.1)
    clean = box.healthy()
    heard = bytes(box.dsp.heard).lstrip(b'\0').rstrip(b'\0')
    out.append(entry('pulled_card_ends_it', ended and clean and box.field('ERROR') in (E_CARD, E_NO_CARD) and box.silent() and data.startswith(heard[:4 * (len(heard) // 4)]),
                     f'ended {ended}, error {box.field("ERROR")}, {box.texts()}, {len(heard) // 4} frames, silent {box.silent()}'))
    if png:
        dev.png(png / 'no_card.png')
    short = noise(RATE // 4, 6)
    dev.m.insert_card(SDCard(MemoryMedium(mc.card_image({FOLDER + 'REC0001.WAV': wav(short)}))))
    dev.run(1.5)
    box.flash = user_flash(dev.m)                       # a new card makes the firmware write its settings to the flash, with or without the player
    box.open_files()
    box.start()
    again = box.wait_end(2)
    out.append(entry('next_card_plays', again and box.field('ERROR') == 0 and played(box.dsp.heard, short) and box.healthy(),
                     f'ended {again}, error {box.field("ERROR")}, {len(box.dsp.heard) // 4} frames, {box.health()}'))
    return out


def record_cases(payload, flash=None, png=None):
    """A take while a file plays: the take holds the pattern plus the file, and the file is heard unchanged."""
    data = noise(6 * RATE, 7, peak=16000)
    box = Box(payload, {'REC0001.WAV': wav(data)}, flash)
    dev, out = box.dev, []
    box.dsp.loud = True
    box.open_files()
    box.start()
    box.leave_menu()
    dev.m.press(0x0A, True)                             # SHIFT+REC opens the recording view
    dev.run(0.03)
    dev.press(0, 0.05)
    dev.m.press(0x0A, False)
    dev.run(0.05)
    choose_record(dev, False)
    dev.press(2, 0.01)                                  # PLAY starts the take
    dev.run(1.0)
    both = box.take('PHASE'), box.field('PHASE')
    dev.press(1, 0.02)                                  # STOP ends it
    for _ in range(100):
        if box.take('PHASE') == 0:
            break
        dev.run(0.02)
    after = box.take('PHASE'), box.take('ERROR'), box.field('PHASE'), box.field('ERROR')
    ended = box.wait_end(7)
    volume = fat32.Volume(bytes(box.medium.data))
    try:
        content = volume.read(FOLDER + 'REC0002.WAV')
    finally:
        volume.close()
    with wave.open(io.BytesIO(content)) as file:
        take = file.readframes(file.getnframes())
    at = box.dsp.taken.find(take[:256])
    out.append(entry('record_and_play_together', both == (1, 1) and after[:2] == (0, 0) and after[3] == 0, f'phases while both run {both}, after STOP {after}'))
    out.append(entry('take_holds_pattern_and_file', len(take) > RATE * 2 and at >= 0 and box.dsp.taken[at:at + len(take)] == take,
                     f'{len(take) // 4} frames, found at frame {at // 4} of the tap'))
    out.append(entry('file_unchanged_while_recording', ended and played(box.dsp.heard, data) and box.field('GAPS') == 0 and box.healthy(),
                     f'ended {ended}, gaps {box.field("GAPS")}, {len(box.dsp.heard) // 4} frames, {box.health()}'))
    return out


GROUPS = (file_cases, stop_cases, format_cases, card_cases, record_cases)


def cases(payload, flash=None, png=None):
    return [case for group in GROUPS for case in group(payload, flash, png)] if has_player(payload) else []


def cases_task(i):
    import parallel
    return GROUPS[i](parallel.shared['payload'], parallel.shared['flash'])


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--vsb', type=Path, required=True)
    ap.add_argument('--group', type=int)
    ap.add_argument('--png', type=Path)
    args = ap.parse_args()
    payload = args.vsb.read_bytes()[0x100:]
    if not has_player(payload):
        print('no WAV player in this firmware')
        return 1
    result = cases(payload, png=args.png) if args.group is None else GROUPS[args.group](payload, None, args.png)
    print(json.dumps(result, indent=1, ensure_ascii=False))
    return 0 if result and all(e['ok'] for e in result) else 1


if __name__ == '__main__':
    sys.exit(main())
