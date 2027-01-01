# SPDX-License-Identifier: GPL-2.0-only
"""Emulator cases of USB AUDIO (FEATURES of the BLECH menu, tools/patch/script_usb_audio.s): with the setting on the device enrols with a
second USB interface, whose endpoint 2 sends sound to the GELUMPE app next to MIDI on Korg's interface 0.

Off (the default, and with EXIT held at power-on) the computer sees Korg's device: one interface, one enrolment, no answer to the
requests of the second interface. The setting is kept as version 7 of the settings file and works from the next start.

CaptureModel stands in for the DSP's capture ring and writes a known tone, frame n: left (n * 601 as int16) >> 3, right n as uint16 (on the synth
n on both channels, it has one). The host (musb.py) reads the sound over the emulated controller, so every frame can be compared; `faults` holds
what the controller would not get along with.

    python3 tools/emu/usb_audio_cases.py --vsb PATCHED.VSB [--flash FLASH.BIN]
"""
import argparse
import contextlib
import json
import random
import struct
import sys
import zlib
from pathlib import Path

import unicorn

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools" / "patch"))
sys.path.insert(0, str(Path(__file__).parent))
sys.path.append(str(ROOT / "tools" / "device"))   # last, so tools/emu/backlight.py wins

import blech_sysex as spec  # noqa: E402
import cardstore  # noqa: E402
import dsp_model  # noqa: E402
import fat32  # noqa: E402
import menu_cases as mc  # noqa: E402
import musb  # noqa: E402
import synth_update_probe  # noqa: E402
import synthaddr  # noqa: E402
import update_guard_cases  # noqa: E402
import usbfile  # noqa: E402
from machine import load_flash  # noqa: E402
from sdcard import MemoryMedium, SDCard  # noqa: E402
from splash_cases import Dev  # noqa: E402
from tools.patch import script_hooks  # noqa: E402
from usb_link import Line  # noqa: E402

UA = script_hooks.USB_AUDIO
UA_ON, UA_SET, UA_LOST = UA, UA + 4, UA + 28     # script_usb_audio.s
IDENTITY = bytes.fromhex("f07e7f0601f7")         # answered by Korg's firmware
CONFIG_TABLE = 0xC00A40B4                        # Korg's descriptors: +0xC the High Speed configuration
UL_GAPS = UA + 0xAC                              # script_usb_sound.s
WAITING, SOUND, BLOCKED, NO_TAP = 0, 1, 2, 3     # UL_STATE there
AUDIO_SERVICE = script_hooks.AUDIO_SERVICE       # +4 the source a plugin asks for, +8 the tick of its last call, +12 the service's status
AU_RUNS = (0, 3)                                 # OK and FILLING of tools/patch/spectrum/capture.s
TITLE = "USB AUDIO"
BLECH_FILE = "/KORG/blechtribe/Sample/placeholder"
GET_DEVICE = bytes.fromhex("8006000100001200")
GET_MS_STRING = bytes.fromhex("8006ee0300001200")
GET_MS_COMPAT = bytes.fromhex("c022000004002800")
GET_MS_GUID = bytes.fromhex("c122010005009200")
GET_SOUND = bytes.fromhex("c122000001001000")
FRAMES_A_SECOND = 48000
CLICK = 0xC0014198                               # Korg's metronome click, r0 = 1 on the first beat of a bar
SET_METRONOME = 0xC00471B0                       # (globals, 0 off to 4 on)
GLOBALS = 0xC0691324
STOP, PLAY = 0x01, 0x02                          # keys
CLICK_MARK = int.from_bytes(b"CLK", "little")    # script_usb_sound.s:UL_CLICK_MARK
CLICK_OFF = 96                                   # 2 ms: a tick of the OS and the way to the DSP's pointer
TRANSFER_BYTES = 300_000                         # a file read and written while the sound runs, about 15 s of device time


def entry(name, ok, detail):
    return {"id": f"sysex:usb_audio_{name}", "ok": bool(ok), "detail": str(detail)}


def settings_file(version, generation=1):
    """A settings file with everything at its default but IDLE SAVE, which is ON; version 7 has USB AUDIO on."""
    head = struct.pack("<IBBBBIII", 0x54455347, version, 0, 0, 0, generation, 2, mc.look_word())
    return head + struct.pack("<I", zlib.crc32(head) & 0xFFFFFFFF)


def card(files):
    image = fat32.format_image(64 * 1024 * 1024)
    volume = fat32.Volume(image)
    for path, data in files.items():
        volume.write(path, data)
    volume.close()
    return SDCard(MemoryMedium(bytearray(image)))


class CaptureModel(dsp_model.DspModel):
    """The DSP's capture ring (mailbox command 0x37) of 100 ms at 48000 frames a second; the word at the master is the tone."""
    SAMPLER = dict(state=0xFF9031D0, ring=0x01C722A0, input=0xFF802878, master=0xFF802888)
    SYNTH = dict(state=0xFF9031C8, ring=0x01371EC0, input=0xFF802810, master=0x01F12108)
    BYTES, MARKER = 19200, 0x01F12110

    def __init__(self, machine):
        super().__init__(machine)
        self.at = self.SYNTH if self.synth else self.SAMPLER
        self.on, self.n, self.starts = False, 0, []
        for offset, value in ((0, 0), (4, self.BYTES), (8, self.at["ring"]), (12, self.at["input"])):
            self.put(self.at["state"] + offset, value)
        if self.synth:
            self.put(self.MARKER, int.from_bytes(b"BRES", "little"))
        else:
            self.sampling(False)

    def sampling(self, on):
        """Korg's SAMPLING or RESAMPLING: the capture stays on and stands still."""
        self.advance()
        self.put(self.at["state"] + 40, int(on))

    def frame(self):
        return int(self.m.time_ns) * FRAMES_A_SECOND // 10**9

    def source(self):
        return self.word(self.at["state"] + 12)

    def advance(self):
        now, first = self.frame(), self.n
        self.n = now
        if not self.on or (not self.synth and self.word(self.at["state"] + 40)):
            return
        at, ring = self.word(self.at["state"] + 8), self.at["ring"]
        for n in range(first, now):
            if self.source() != self.at["master"]:
                word = 0
            elif self.synth:
                word = (n & 0xFFFF) << 16
            else:
                left, right = struct.unpack("<HH", tone(n, 1))
                word = left << 16 | right
            self.put(at, word)
            at = ring + (at - ring + 4) % self.BYTES
        self.put(self.at["state"] + 8, at)

    def answers(self, addr):
        self.advance()
        return self.at["state"] <= addr < self.at["state"] + 44 or super().answers(addr)

    def _flush(self):
        self.advance()
        super()._flush()

    def message(self, words):
        super().message(words)
        if words[1] == 0x37:
            self.on, part = bool(words[2]), words[3]
            self.starts.append(part if self.on else None)
            self.put(self.at["state"], int(self.on))
            if self.on:
                self.put(self.at["state"] + 8, self.at["ring"])
                self.put(self.at["state"] + 12, self.at["input"] if not part else 0xFF90197C + 0x118 * (part - 1) if part < 17 else 0xFF901A98 + 0x230 * (part - 17))


def start(payload, flash, version, held=0, files=None):
    """A device started on mains with a settings file of `version` on its card, on a computer since before power-on."""
    dev = Dev(payload, flash, held, adapter=True)
    CaptureModel.attach(dev.m)
    dev.m.insert_card(card({BLECH_FILE: b"1", mc.SETTINGS_PATHS[0]: settings_file(version), **(files or {})}))
    line = Line.__new__(Line)
    line.dev, line.m, line.transport, line.queue = dev, dev.m, "usb", []
    dev.m.usb_connect()
    dev.run(start_seconds(payload))
    return dev, line


def start_seconds(payload):
    return 10.0 if synthaddr.is_synth(payload) else 2.0


def ask(dev, setup):
    """The end of one more control request: (data, stalled), None when the device did not answer."""
    usb = dev.m.usb
    before = len(usb.requests)
    usb.request(setup, int.from_bytes(setup[6:8], "little"), dev.m.time_ns)
    dev.run(0.05)
    return usb.requests[before][1:] if len(usb.requests) > before else None


def enrolments(usb):
    """How often the host configured the device."""
    return sum(1 for setup, _, stalled in usb.requests if setup[:2] == b"\x00\x09" and not stalled)


def interfaces(config):
    return [bytes(config[at:at + config[at]]) for at in musb.descriptors(config or b"") if config[at + 1] == 4]


def korg_config(dev):
    """The High Speed configuration in the firmware's own table."""
    return dev.read(dev.u32(dev.a(CONFIG_TABLE) + 0xC), 83)


def tone(first, count):
    return b"".join(struct.pack("<hH", struct.unpack("<h", struct.pack("<H", n * 601 & 0xFFFF))[0] >> 3, n & 0xFFFF)
                    for n in range(first, first + count))


def heard(dev, sound):
    """(frames of silence in front, frames of the DSP's tone behind it, True when none of those is missing or wrong)."""
    sound = sound[:len(sound) // 4 * 4]
    frames = [sound[at:at + 4] for at in range(0, len(sound), 4)]
    silent = next((i for i, f in enumerate(frames) if any(f)), len(frames))
    if silent == len(frames):
        return silent, 0, False
    first, count = struct.unpack("<H", frames[silent][2:])[0], len(frames) - silent
    want = b"".join(struct.pack("<HH", n & 0xFFFF, n & 0xFFFF) for n in range(first, first + count)) if dev.m.dsp_model.synth else tone(first, count)
    return silent, count, sound[silent * 4:] == want


def status(dev):
    """(state, channels, gaps, frames left out, frames made) as the app asks for it, None when the device does not answer."""
    data, stalled = ask(dev, GET_SOUND) or (b"", True)
    if stalled or len(data) != 16 or data[0] != 1:
        return None
    return data[1], data[2], *struct.unpack_from("<III", data, 4)


def off_cases(payload, flash):
    """Off and EXIT held at power-on: Korg's descriptors, one enrolment, no second interface to ask."""
    out = []
    for name, version, held in (("off", 3, 0), ("exit_held", 7, spec.KILL_SWITCH)):
        dev, _ = start(payload, flash, version, held)
        usb = dev.m.usb
        korg = korg_config(dev)
        first = bytes(usb.config_desc or b"")
        device = ask(dev, GET_DEVICE)
        extra = [ask(dev, setup) for setup in (GET_MS_STRING, GET_MS_COMPAT, GET_MS_GUID, GET_SOUND)]
        usb.read_sound(True, dev.m.time_ns)
        dev.run(0.2)
        out.append(entry(name, usb.phase == "configured" and first == korg and device and device[0][12:14] == b"\0\1" and enrolments(usb) == 1 and len(interfaces(first)) == 1
                         and all(e == (b"", True) for e in extra) and not usb.sound and not any(ep == 2 for ep, _ in usb.fifo_place)
                         and dev.u32(UA_ON) != 1 and not dev.m.dsp_model.starts and not dev.m.asserts,
                         f"Korg's configuration unchanged {first == korg}, enrolled {enrolments(usb)} time(s), requests of the second "
                         f"interface {extra}, {len(usb.sound)} bytes of sound, captures {dev.m.dsp_model.starts}, asserts {dev.m.asserts}"))
    return out


def on_cases(payload, flash):
    """On: both interfaces, the requests of the second one, Windows' driver description, a halt and its end."""
    out = []
    dev, _ = start(payload, flash, 7)
    usb = dev.m.usb
    korg = korg_config(dev)
    config = bytes(usb.config_desc or b"")
    want = korg[:2] + struct.pack("<HB", 99, 2) + korg[5:] + bytes.fromhex("0904010001ff000000" "07058202000200")
    out.append(entry("two_interfaces", usb.phase == "configured" and config == want and enrolments(usb) == 2 and not dev.m.asserts,
                     f"enrolled {enrolments(usb)} time(s), configuration {config.hex()}, asserts {dev.m.asserts}"))
    device = ask(dev, GET_DEVICE)
    out.append(entry("device_release", device and not device[1] and len(device[0]) == 18 and device[0][:2] == b"\x12\x01"
                     and device[0][8:10] == b"\x44\x09" and device[0][12:14] == b"\1\1" and not dev.m.asserts,
                     f"device {device and device[0].hex()}: Windows keeps its answer about release 1.00, Korg's"))
    string, compat, guid = (ask(dev, setup) for setup in (GET_MS_STRING, GET_MS_COMPAT, GET_MS_GUID))
    named = guid and guid[0][10 + 10 + 42 + 4:].decode("utf-16-le", "replace").rstrip("\0")
    out.append(entry("windows_driver", string == (b"\x12\x03" + "MSFT100".encode("utf-16-le") + b"\x22\x00", False)
                     and compat and len(compat[0]) == 40 and compat[0][16] == 1 and compat[0][18:24] == b"WINUSB"
                     and guid and len(guid[0]) == 146 == int.from_bytes(guid[0][:4], "little") and named[:1] == "{" and named[-1:] == "}"
                     and not dev.m.asserts, f"string {string}, compatible ID {compat}, interface GUID {named}"))
    halted = [ask(dev, bytes.fromhex(s)) for s in ("0203000082000000", "8200000082000200", "0201000082000000", "8200000082000200",
                                                   "010b000001000000", "810a000001000100", "010b010001000000")]
    out.append(entry("requests", halted == [(b"", False), (b"\1\0", False), (b"", False), (b"\0\0", False), (b"", False), (b"\0", False), (b"", True)]
                     and not dev.m.asserts, f"halt, status, clear, status, alternate 0, get, alternate 1: {halted}"))
    usb.read_sound(True, dev.m.time_ns)
    dev.run(0.5)
    sound = bytes(usb.sound)
    out.append(entry("sound_after_halt", len(sound) > 40000 and not usb.faults and not dev.m.asserts, f"{len(sound)} bytes, faults {usb.faults}"))
    return out


def cable_cases(payload, flash):
    """The cable comes out and in while the computer reads the sound: the device goes on, enrols again and sends the sound and MIDI. The second time
    the bus reset comes at the worst moment, when the sender is about to look at endpoint 2 and the driver has not seen the reset."""
    out = []
    dev, _ = start(payload, flash, 7)
    usb = dev.m.usb
    usb.read_sound(True, dev.m.time_ns)
    dev.run(0.2)
    read, hit = usb.read, []

    def reset_first(off, size, now):
        if off == musb.EP_REGS + 0x20 and usb.phase == "attach":
            usb.timer_at = usb.wake = now
            hit.append(now)
        return read(off, size, now)

    for name in ("cable_out_and_in", "bus_reset_while_sending"):
        ticks, begun, before = dev.u32(mc.OS_TICKS), dev.m.time_ns, enrolments(usb)
        usb.disconnect()
        dev.run(0.3)
        if name == "bus_reset_while_sending":
            usb.read = reset_first
        dev.m.usb_connect()
        dev.run(0.5)
        usb.read = read
        usb.sound.clear()
        list(dev.m.usb_midi_out())
        dev.m.usb_midi(IDENTITY)
        dev.run(0.2)
        answer, sound = dev.m.usb_midi_out(), bytes(usb.sound[:len(usb.sound) // 4 * 4])
        silent, count, same = heard(dev, sound)
        late = (dev.m.time_ns - begun) / 1e6 - (dev.u32(mc.OS_TICKS) - ticks)
        out.append(entry(name, usb.phase == "configured" and enrolments(usb) == before + 1 and silent < 5000 and count > 7500 and same
                         and answer and abs(late) < 20 and bool(hit) == (name == "bus_reset_while_sending") and not usb.faults and not dev.m.asserts,
                         f"{usb.phase}, enrolled {enrolments(usb) - before} time(s) more, {silent} frames of silence, then {count} of sound all as sent {same}, MIDI answers {len(answer)}, the OS clock "
                         f"stood still {late:.0f} ms, reset in front of the sender {len(hit)}, faults {usb.faults}, asserts {dev.m.asserts}"))
    return out


class Traffic:
    """MIDI clock at 120 BPM and notes from the computer while `dev` runs: the next note 100 ms after the last, once the firmware
    heard that one (a card write holds MIDI back for a moment). A note not heard within 2 s counts as missed."""

    def __init__(self, dev, channel):
        self.dev, self.channel, self.sent, self.missed, self.clocks = dev, channel, 0, 0, 0
        self.next_clock = self.next_note = dev.m.time_ns
        self.late_at = float("inf")
        self.plain, dev.run = dev.run, self.run

    def run(self, seconds):
        end = self.dev.m.time_ns + seconds * 1e9
        while self.dev.m.time_ns < end:
            now = self.dev.m.time_ns + 1000      # a rest below run_until's float step lets no time pass
            if now >= self.next_clock:
                self.dev.m.usb_midi(b"\xf8")
                self.clocks, self.next_clock = self.clocks + 1, self.next_clock + 60e9 / 120 / 24
            if now >= self.next_note:
                self.note(now)
            self.plain(max(1e-6, (min(end, self.next_clock, self.next_note) - self.dev.m.time_ns) / 1e9))

    def heard(self):
        """A note is a touch for IDLE SAVE: its last touch moves on from the minute ago written before the note."""
        return self.dev.u32(mc.OS_TICKS) - self.dev.u32(script_hooks.IDLE) & 0xFFFFFFFF < 30000

    def note(self, now):
        if self.sent and not self.heard():
            if now < self.late_at:
                self.next_note = now + 5e6
                return
            self.missed += 1
        self.dev.m.uc.mem_write(script_hooks.IDLE, struct.pack("<I", self.dev.u32(mc.OS_TICKS) - 60000 & 0xFFFFFFFF))
        note = 0x3C + self.sent % 12
        self.dev.m.usb_midi(bytes([0x90 | self.channel, note, 100, 0x80 | self.channel, note, 0]))
        self.sent, self.next_note, self.late_at = self.sent + 1, now + 100e6, now + 2e9


def tone_cases(payload, flash):
    """Every frame of the sound arrives while MIDI clock, notes and a file go over interface 0; a computer that reads no sound costs MIDI nothing."""
    out = []
    folder = cardstore.card_folder(bytes(payload))
    path = f"KORG/{folder}/System/SYSTEM.VSB"
    old = random.Random(20261224).randbytes(TRANSFER_BYTES)
    dev, line = start(payload, flash, 7, files={path: old})
    usb = dev.m.usb
    link = usbfile.Link(line.ask, line.pipe())
    unread = usbfile.size(link, 0)
    out.append(entry("midi_without_a_reader", unread == len(old) and link.flags & spec.FLAG_USB_AUDIO and not usb.sound and not dev.m.asserts,
                     f"nothing reads the sound: usbfile.py sizes says {unread}, INFO flags {link.flags:#x}"))
    usb.read_sound(True, dev.m.time_ns)
    dev.run(0.3)
    skipped, lost = len(usb.sound), dev.u32(UA_LOST)      # packets from before the computer read
    skipped -= skipped % 4
    del usb.sound[:skipped]
    traffic, begun = Traffic(dev, link.channel), dev.m.time_ns
    got = usbfile.read(link, 0, len(old))
    replaced = None
    with contextlib.redirect_stdout(sys.stderr):
        try:
            usbfile.put(link, 0, old[::-1])
        except SystemExit as e:
            replaced = str(e)
    during = f"{traffic.missed} of {traffic.sent}"
    dev.run(2.5)
    traffic.sent = traffic.missed = 0
    dev.run(2.0)
    seconds = (dev.m.time_ns - begun) / 1e9
    sound = bytes(usb.sound[:len(usb.sound) // 4 * 4])
    silent, count, same = heard(dev, sound)
    late = dev.m.dsp_model.frame() - struct.unpack("<H", sound[-2:])[0] & 0xFFFF if sound else 0
    gaps = dev.u32(UL_GAPS)
    rate = count / seconds
    written = fat32.Volume(dev.m.mmc.card.medium.data).read(path) == old[::-1]
    out.append(entry("sound_bit_exact", same and not silent and not gaps and late < 2400 and abs(rate - FRAMES_A_SECOND) < 200 and dev.u32(UA_LOST) == lost and not usb.faults and not dev.m.asserts,
                     f"{count} frames in {seconds:.1f} s of device time, {rate:.0f} a second, all as the DSP made them {same}, the ring read too late {gaps} times, "
                     f"the last frame {late / 48:.0f} ms old, left out {dev.u32(UA_LOST) - lost}, "
                     f"faults {usb.faults}, asserts {dev.m.asserts}"))
    out.append(entry("files_and_notes_meanwhile", got == old and replaced is None and written and not traffic.missed and traffic.sent > 15,
                     f"read {len(got)} bytes right {got == old}, SYSTEM.VSB written {written} ({replaced or 'no error'}), "
                     f"{during} notes missed during the files (with USB AUDIO off as well), {traffic.missed} of {traffic.sent} after, {traffic.clocks} clocks sent"))
    return out


def reader_cases(payload, flash):
    """The capture runs only while a computer reads the sound, and gives way: to a plugin's korg.audio, to Korg's sampling, to a DSP without the tap."""
    out = []
    dev, _ = start(payload, flash, 7)
    usb, dsp = dev.m.usb, dev.m.dsp_model
    before = status(dev), list(dsp.starts)
    usb.read_sound(True, dev.m.time_ns)
    dev.run(0.5)
    silent, count, same = heard(dev, bytes(usb.sound))
    reads = status(dev), dsp.on, dsp.source() == dsp.at["master"]
    usb.read_sound(False, dev.m.time_ns)
    dev.run(1.5)
    pause = dsp.on
    dev.run(1.0)
    stopped = status(dev), dsp.on
    usb.sound.clear()
    usb.read_sound(True, dev.m.time_ns)
    dev.run(0.5)
    again = heard(dev, bytes(usb.sound)[4096:])           # behind the two packets that waited in the controller
    channels = 1 if dsp.synth else 2
    out.append(entry("runs_while_read", before[0] and before[0][:3] == (WAITING, channels, 0) and not before[1] and reads[0][:3] == (SOUND, channels, 0) and reads[1:] == (True, True)
                     and same and silent < 5000 and pause and stopped[0][0] == WAITING and not stopped[1] and again[2] and again[1] > 10000 and dsp.starts == [0, None, 0]
                     and not dsp.faults and not usb.faults and not dev.m.asserts,
                     f"before {before}, reading {reads} with {silent} frames of silence, then {count} right {same}; 1.5 s after the last read the capture runs {pause}, "
                     f"1 s later {stopped}, read again {again}, starts and stops {dsp.starts}, faults {dsp.faults} {usb.faults}, asserts {dev.m.asserts}"))
    if dsp.synth:
        dev, _ = start(payload, flash, 7)
        usb, dsp = dev.m.usb, dev.m.dsp_model
        dsp.put(dsp.MARKER, 0)
        usb.read_sound(True, dev.m.time_ns)
        dev.run(0.5)
        state, sound = status(dev), bytes(usb.sound)
        out.append(entry("dsp_without_the_tap", state and state[0] == NO_TAP and not dsp.starts and len(sound) > 40000 and not any(sound) and not dev.m.asserts,
                         f"{state}, starts {dsp.starts}, {len(sound)} bytes, silent {not any(sound)}, asserts {dev.m.asserts}"))
        return out

    def plugin(seconds):
        """A plugin that asks for part 1's sound every 100 ms -> the service's status."""
        for _ in range(round(seconds * 10)):
            dev.m.uc.mem_write(AUDIO_SERVICE + 4, struct.pack("<II", 1, dev.u32(mc.OS_TICKS)))
            dev.run(0.1)
        return dev.u32(AUDIO_SERVICE + 12)

    def round_trip(name, take, give, stops):
        """Something else takes the capture and gives it back."""
        first = len(dsp.starts)
        took = take(), status(dev)[0], dsp.source() == dsp.at["master"], dsp.starts[first:]
        usb.sound.clear()
        dev.run(0.2)
        quiet = bytes(usb.sound)[4096:]
        give()
        usb.sound.clear()
        dev.run(0.6)
        silent, count, same = heard(dev, bytes(usb.sound)[4096:])
        out.append(entry(name, took[1] == BLOCKED and took[3] == stops and len(quiet) > 20000 and not any(quiet) and same and count > 15000 and status(dev)[0] == SOUND
                         and not dsp.faults and not usb.faults and not dev.m.asserts,
                         f"result, state, our source, starts and stops {took}, silent meanwhile {not any(quiet)}; given back: {silent} frames of silence, then {count} right "
                         f"{same}, {dsp.starts[first:]}, asserts {dev.m.asserts}"))
        return took

    def end_plugin():
        dev.m.uc.mem_write(AUDIO_SERVICE + 4, struct.pack("<I", 0xFFFFFFFF))

    took = round_trip("yields_to_a_plugin", lambda: plugin(0.5), end_plugin, [None, 1])
    out.append(entry("plugin_gets_its_sound", took[0] in AU_RUNS and not took[2], f"korg.audio status {took[0]}, the capture is still ours {took[2]}"))
    round_trip("yields_to_sampling", lambda: (dsp.sampling(True), dev.run(0.3))[1], lambda: dsp.sampling(False), [])
    return out


def page_cases(payload, flash):
    """The page USB AUDIO of FEATURES: OFF by default, WRITE keeps ON as version 7, the next start enrols with it, OFF writes an older version again."""
    out = []
    wait = 10.0 if synthaddr.is_synth(payload) else 1.2
    dev = mc.boot(payload, flash, files=mc.CARD_FOLDER, adapter=True, seconds=wait)
    place = mc.feature_pages().index(TITLE)

    def show(d):
        mc.goto_group(d, mc.GROUP_FEATURES, place)
        return mc.texts_of(d)[:2]

    def newest(d):
        return max(mc.settings_raw(d.m.mmc.card.medium.data).values(), key=lambda r: struct.unpack_from("<I", r, 8)[0], default=b"")

    default = show(dev)
    dev.turn(1, wait=0.4)
    turned = mc.texts_of(dev)[:2]
    mc.press(dev, "write", wait=0.6)
    dev.run(3.0)
    record = newest(dev)
    out.append(entry("page", default == (TITLE, "OFF") and turned[0] == TITLE and turned[1].startswith("ON") and turned[1] != "ON" and dev.u32(UA_ON) != 1
                     and record[4:5] == b"\x07" and not dev.m.asserts,
                     f"{default}, turned up {turned}, still off in this run, file version {record[4:5].hex()}"))
    image = bytes(dev.m.mmc.card.medium.data)
    again = Dev(payload, bytes(dev.m.flash.mem), 0, adapter=True)
    again.m.insert_card(SDCard(MemoryMedium(bytearray(image))))
    again.run(wait)
    mc.keep_awake(again)
    again.m.usb_connect()
    again.run(0.6)
    both = len(interfaces(again.m.usb.config_desc))
    shown = show(again)
    again.turn(-1, wait=0.4)
    down = mc.texts_of(again)[:2]
    mc.press(again, "write", wait=0.6)
    again.run(3.0)
    record = newest(again)
    out.append(entry("next_start", both == 2 and shown == (TITLE, "ON") and down[1].startswith("OFF") and down[1] != "OFF" and record[4] & 0x1F < 7 and not again.m.asserts,
                     f"{both} interfaces, {shown}, turned down {down}, file version {record[4:5].hex()}"))
    newer = Dev(payload, flash, 0, adapter=True)
    newer.m.insert_card(card({BLECH_FILE: b"1", mc.SETTINGS_PATHS[0]: settings_file(8)}))
    newer.run(wait)
    out.append(entry("newer_file_is_off", newer.u32(UA_SET) == 0 and newer.u32(mc.STATE + mc.S_GEN) == 1 and not newer.m.asserts,
                     f"version 8: setting {newer.u32(UA_SET)}, generation read {newer.u32(mc.STATE + mc.S_GEN)}"))
    return out


def update_cases(payload, flash):
    """SOFTWARE UPDATE from the card with USB AUDIO on, a computer reading the sound: the whole image is written."""
    update_guard_cases.for_build(payload)
    image = update_guard_cases.whole(payload)
    files = {f"/KORG/{f}/System/SYSTEM.VSB": update_guard_cases.header(payload) + image for f in update_guard_cases.FOLDERS}
    files[mc.SETTINGS_PATHS[0]] = settings_file(7)
    rig = synth_update_probe.Rig(payload, update_guard_cases.start_flash(payload, None), files, None, "ua")
    m, usb = rig.m, rig.m.usb
    m.usb_connect()
    main = synth_update_probe.boot_to_main(rig)
    usb.read_sound(True, m.time_ns)
    rig.run(0.5)
    heard = len(usb.sound)
    rig.to_software_update([])
    base, begun, presses = rig.flash_busy(), m.time_ns, 0
    low, high = synth_update_probe.FIRMWARE
    while m.time_ns - begun < 120e9 and m.powered and not m.asserts:
        if rig.flash_busy() == base and presses < 5:
            rig.press("menu", 1.5)
            presses += 1
        rig.run(0.5)
        if rig.flash_busy()[0] > base[0] + 100 and bytes(m.flash.mem[low:high]) == image:
            break
    done = bytes(m.flash.mem[low:high]) == image
    return [entry("software_update", main and heard > 40000 and done and not m.asserts,
                  f"{heard} bytes of sound before, {rig.flash_busy()[0] - base[0]} erases, the new image is in the flash {done}, "
                  f"{(m.time_ns - begun) / 1e9:.0f} s, asserts {m.asserts}")]


def metronome_cases(payload, flash):
    """The metronome of the device clicks: each click goes into the stream as a packet of its own, and names the frame the DSP made at that moment.
    Also while a file comes in over MIDI; with the metronome off, and while nobody reads, there is no such packet."""
    out = []
    dev, line = start(payload, flash, 7, files={f"KORG/{cardstore.card_folder(bytes(payload))}/System/SYSTEM.VSB": bytes(TRANSFER_BYTES)})
    usb, dsp, clicks = dev.m.usb, dev.m.dsp_model, []
    link = usbfile.Link(line.ask, line.pipe())
    at = dev.a(CLICK)
    dev.m.uc.hook_add(unicorn.UC_HOOK_CODE, lambda uc, *_: clicks.append((dsp.frame(), uc.reg_read(dev.m.A.UC_ARM_REG_R0))), begin=at, end=at)

    def metronome(value):
        dev.call(SET_METRONOME, dev.u32(GLOBALS), value)

    def play(seconds, meanwhile=None):
        """(clicks of the firmware, how far the frame each packet names is from the one made at its click, the accents of both)"""
        clicks.clear()
        usb.marks.clear()
        first = len(usb.sound)
        dev.press(PLAY, seconds)
        if meanwhile:
            meanwhile()
        dev.press(STOP, 1.0)
        named = []
        for bytes_before, packet in usb.marks:
            mark, ahead = struct.unpack("<Ii", packet)
            frame = bytes_before // 4 + ahead
            named.append((struct.unpack_from("<H", usb.sound, frame * 4 + 2)[0], mark >> 24, ahead, mark & 0xFFFFFF))
        off = [(made - frame + 0x8000 & 0xFFFF) - 0x8000 for (frame, *_), (made, _) in zip(named, clicks)]
        good = (len(named) == len(clicks) and all(abs(o) <= CLICK_OFF for o in off) and [n[1] for n in named] == [c[1] for c in clicks]
                and all(n[3] == CLICK_MARK and 0 < n[2] < FRAMES_A_SECOND // 20 for n in named))
        return good, f"{len(clicks)} clicks, {len(named)} packets, off by {off} frames, sent ahead by {[n[2] for n in named]}, accents {[n[1] for n in named]}, bytes {len(usb.sound) - first}"

    metronome(4)
    play(1.2)
    unread = len(clicks), len(usb.marks)
    usb.read_sound(True, dev.m.time_ns)
    dev.run(0.3)
    del usb.sound[:len(usb.sound) % 4]
    good, detail = play(4.5)
    accents = [c[1] for c in clicks]
    out.append(entry("metronome_on_its_frame", good and len(clicks) >= 6 and accents[:5] == [1, 0, 0, 0, 1] and unread[0] and not unread[1]
                     and not usb.faults and not dev.m.asserts,
                     f"{detail}; nobody reads: {unread[0]} clicks, {unread[1]} packets; faults {usb.faults}, asserts {dev.m.asserts}"))
    good, detail = play(0.2, lambda: usbfile.read(link, 0, TRANSFER_BYTES))
    out.append(entry("metronome_during_a_file", good and len(clicks) >= 2 and not usb.faults and not dev.m.asserts, detail))
    metronome(0)
    good, detail = play(1.5)
    out.append(entry("metronome_off", good and not clicks and not dev.m.asserts, detail))
    return out


GROUPS = (off_cases, on_cases, cable_cases, tone_cases, metronome_cases, reader_cases, page_cases, update_cases)   # each boots its own devices, so they run side by side


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--vsb", required=True)
    parser.add_argument("--flash")
    parser.add_argument("--group", choices=[g.__name__ for g in GROUPS])
    args = parser.parse_args()
    raw = Path(args.vsb).read_bytes()
    payload = raw[0x100:] if len(raw) == 0x200100 else raw
    flash = load_flash(args.flash) if args.flash else None
    mc.for_build(payload)
    out = [e for g in GROUPS if args.group in (None, g.__name__) for e in g(payload, flash)]
    print(json.dumps(out, indent=1, ensure_ascii=False))
    return 0 if all(e["ok"] for e in out) else 1


if __name__ == "__main__":
    sys.exit(main())
