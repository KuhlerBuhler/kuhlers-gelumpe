# SPDX-License-Identifier: GPL-2.0-only
"""Local service that runs the emulated ESX-1 for the editor page.

The page uploads the user's own three firmware files, starts them and receives the display as a stream of
server-sent events. The service listens on 127.0.0.1 (GELUMPE_HOST or --host) and answers only requests that carry
the token printed at start and come from an allowed origin; that guard, the answers and the way out
come from tools/emu/http_service.py. Only the Python standard library is used, and the SH-3 core (sh3.c),
which is built on first use (native.py): the service starts without a C compiler, and starting the device then says
that one is missing.
"""

import argparse
import base64
import collections
import json
import os
import queue
import shutil
import sys
import threading
import time
from pathlib import Path
from urllib.parse import parse_qs, urlparse

sys.path.insert(0, str(Path(__file__).resolve().parent))
# http_service.py, lifetime.py, cachefiles.py and flashstore.py from tools/emu
sys.path.append(str(Path(__file__).resolve().parents[2] / "emu"))

import cachefiles  # noqa: E402
from cardstore import CARD_MB, SYSTEM, CardError, CardStore, default_dir  # noqa: E402
from firmware import MODEL_ESX1, Firmware, ProfileError, identify, read_part  # noqa: E402
from flashstore import FlashError  # noqa: E402
import http_service  # noqa: E402
from http_service import Conflict  # noqa: E402
from machine import Machine, NAND_BYTES, firmware_shas, load_nand, nand_store, with_patterns  # noqa: E402
import native  # noqa: E402
import sh3  # noqa: E402
import ssfdc  # noqa: E402
from startmodes import HOLD_S  # noqa: E402

MISSING_COMPILER = ("Der SH-3-Kern lässt sich nicht bauen: einen C-Compiler installieren oder CC setzen "
                    "(docs/esx-emulator.md, \"Bauen\").")
# The three files of the firmware as one upload, in this order: the bootloader fills the 512 KiB flash, the OS and the
# DSP program their areas of the internal NAND (firmware.Firmware.os_sectors and dsp_sectors).
FIRMWARE_PARTS = (("BFS", 0x80000), ("BSS", 0x200000), ("BDS", 0xF0000))
FIRMWARE_SIZE = sum(size for _, size in FIRMWARE_PARTS)
BSS_AT, BSS_SIZE = FIRMWARE_PARTS[0][1], FIRMWARE_PARTS[1][1]   # where the OS lies in an upload, and its size
STEP_S = 0.02               # device time run between display checks
UNPACED_STATUS_NS = 20_000_000   # without pacing the status carries the device time this often
KNOBS = 14                  # knob index = group * 4 + channel; (3,2) and (3,3) are not used on the ESX-1 (machine.KNOBS)
HANG_S = 2.0
# "ELECTRIBE SX" scrolls by one character every 0.3 s while the OS loads: with this much more loading, "ELECTRIBE" passes
# once. How long the device loads is not measured (Modellannahme).
LOADING_S = 4.4
# A key keeps each state at least this long in device time before the next change of it goes to the machine. A click on
# the page sends its press and its release back to back; given in one step, the key would be down for no device time,
# and the OS takes a press only from 0.5 ms on and a second press only 5 ms after the release
# (docs/messungen/2026-12-02-esx-front.md). Modellannahme: a short tap of a finger.
KEY_HOLD_NS = 100_000_000


def build_failure(error):
    """The answer to a core that cannot be built (native.BuildError): the setup hint only when there is no compiler
    (native.NoCompiler); a build that failed is named, so it is not taken for a missing compiler. What the compiler said
    goes to stderr (the log)."""
    print(error, file=sys.stderr, flush=True)
    if isinstance(error, native.NoCompiler):
        return MISSING_COMPILER
    return f"Der SH-3-Kern ließ sich nicht bauen: {str(error).splitlines()[0].rstrip(':')}."


def core_missing():
    """Neither a built SH-3 core (one built ahead, as the app and the container bring it, or one built here before)
    nor a compiler to build it (native.library): a CC that names no program is none. The Android app always brings one;
    whether it works is what selftest finds."""
    if os.environ.get("GELUMPE_NATIVE_DIR"):
        return False
    if native.prebuilt_path(sh3.SOURCE).is_file() or native.library_path(sh3.SOURCE).exists():
        return False
    cc = os.environ.get("CC")
    return shutil.which(cc) is None if cc else native.compiler() is None


def core_warning():
    """What the service says about the SH-3 core at its start, or None. Neither a core nor a compiler is
    MISSING_COMPILER. A core built ahead, as the app and the container bring it, is loaded here: one that does
    not load (built for another processor, without a function of
    sh3.c) says so in the log, and sidecar-smoke.mjs and the container's test fail on it. Any other core is loaded or
    built at the first start."""
    if core_missing():
        return MISSING_COMPILER
    ready = native.prebuilt_path(sh3.SOURCE)
    if ready.is_file():
        try:
            sh3.load()
        except (OSError, AttributeError, RuntimeError) as error:
            return f"Der SH-3-Kern {ready.name} lässt sich nicht laden: {error}"
    return None


def firmware_of(data):
    """The firmware in one upload: its three files one after the other, .BFS, .BSS and .BDS, each as it is. Every part
    is read as a file of its own (firmware.read_part: Korg's head, the type it names, the word sum) and the three as the
    ESX-1's (the model in the head)."""
    if len(data) != FIRMWARE_SIZE:
        raise ValueError(f"Die Firmware der ESX-1 sind ihre drei Dateien hintereinander, .BFS, .BSS und .BDS, zusammen "
                         f"genau {FIRMWARE_SIZE} Byte; das hier hat {len(data)}.")
    parts, at = [], 0
    for kind, size in FIRMWARE_PARTS:
        parts.append(read_part(data[at:at + size], kind))
        at += size
    return Firmware(*parts)


def panel_input(cmd):
    """One control used on the page, as the call on the machine that makes it (machine.py): (method, arguments).
    Keys by scan row and column, knobs by group * 4 + channel with the 10-bit value of the converter, the dial by its
    steps, the Effect switch by its FX type."""
    kind = cmd.get("kind")

    def number(key, low, high):
        v = cmd.get(key)
        if not isinstance(v, int) or isinstance(v, bool) or not low <= v <= high:
            raise ValueError(f"{kind}: {key} muss zwischen {low} und {high} liegen.")
        return v

    def flag(key):
        v = cmd.get(key)
        if not isinstance(v, bool):
            raise ValueError(f"{kind}: {key} muss ja oder nein sein.")
        return v

    if kind == "button":
        return "press", ((number("row", 0, 15), number("column", 0, 5)), flag("down"))
    if kind == "knob":
        index = number("index", 0, KNOBS - 1)
        return "knob", ((index // 4, index % 4), number("value", 0, 1023))
    if kind == "encoder":
        index = cmd.get("index")
        if not isinstance(index, int) or isinstance(index, bool) or index != 0:
            raise ValueError("encoder: index muss 0 sein, die ESX-1 hat einen Drehgeber.")
        return "dial", (number("delta", -16, 16),)
    if kind == "effect":
        return "effect", (number("value", 0, 15),)
    if kind == "power":
        return "power", (flag("down"),)
    raise ValueError("Unbekanntes Bedienelement.")


def held_keys(body):
    """The keys POST /start holds from power on, {"held": [[row, column], ...]}, each checked as /input checks a key;
    an empty body or one without "held" holds none."""
    request = json.loads(body or b"{}")
    held = request.get("held", []) if isinstance(request, dict) else None
    if not isinstance(held, list):
        raise ValueError("Der Start nimmt {\"held\": [[Zeile, Spalte], ...]}, die Tasten, die beim Einschalten gehalten sind.")
    keys = []
    for key in held:
        if not isinstance(key, list) or len(key) != 2:
            raise ValueError("Eine gehaltene Taste ist [Zeile, Spalte].")
        keys.append(panel_input({"kind": "button", "row": key[0], "column": key[1], "down": True})[1][0])
    return tuple(dict.fromkeys(keys))


def standing_controls(body):
    """How the knobs and the Effect switch stand at power on, POST /start's {"controls": [input, ...]}, each as /input
    takes it; without it they stand as machine.py leaves them."""
    request = json.loads(body or b"{}")
    controls = request.get("controls", []) if isinstance(request, dict) else None
    if not isinstance(controls, list) or not all(isinstance(c, dict) and c.get("kind") in ("knob", "effect") for c in controls):
        raise ValueError("Beim Einschalten stehen nur Regler und der Effect-Schalter fest: {\"controls\": [{\"kind\": \"knob\", ...}, ...]}.")
    return [panel_input(c) for c in controls]


def assert_text(a):
    """What stopped the firmware (machine.Machine.asserts), as the page shows it."""
    if a["kind"] == "halt":
        return f"Die Firmware hält an: {a['code']} bei {a['pc']}."
    what = "Doppelter CPU-Fehler, am Gerät ein Neustart" if a["kind"] == "double" else "CPU-Fehler"
    return f"{what}: Code {a['code']} bei {a['pc']}, Adresse {a['addr']}."


def real_machine(fw, internal, loading_s=0):
    if internal is None:
        internal = Machine.internal_image(fw)
    filled = with_patterns(internal, fw)
    m = Machine(fw, internal=filled)
    m.internal.dirty = filled is not internal       # the NAND file keeps them
    if loading_s:
        m.lengthen_loading(loading_s)
    return m


def machine_at_device_pace(fw, internal):
    return real_machine(fw, internal, loading_s=LOADING_S)


def real_check(base, patched, bfs, bds, allow, allow_code=(), boot_nand=None, progress=None, quick=False, foreign=False):
    from check import check   # lazy: loads every case module
    return check(base, patched, bfs, bds, None, allow, allow_code, progress=progress, quick=quick, boot_nand=boot_nand,
                 foreign=foreign)


class Emulator(http_service.Events):
    """One emulated ESX-1, run on its own thread, paced to device time."""

    def __init__(self, factory=real_machine, checker=real_check, hang_s=HANG_S, cards=None, nand_store=None, pace=True):
        super().__init__()
        self.factory = factory
        self.checker = checker
        self.checking = threading.Lock()
        self.check_progress = {"state": "idle"}     # GET /check/progress: the last snapshot of check.py's progress, see progress.py
        self.pace = pace                    # False: as fast as the CPU goes (tests), device time is then what a client waits on
        self.cards = cards                  # the SmartMedia folder (cardstore.CardStore)
        self.nand_store = nand_store        # the NAND file the device boots from and writes back to (machine.nand_store)
        self.nand = None                    # an uploaded NAND when there is no file (POST /nand)
        self.build, self.build_reason = None, None     # "esx" when the profile knows the firmware (firmware.identify)
        self.hang_s = hang_s
        self.firmware = None                # the loaded firmware.Firmware
        self.machine = None
        self.ran = None                     # (machine, firmware) of the last run, to see whether an update rewrote the NAND
        self.thread = None
        self.running = False
        self.card_lock = threading.RLock()  # starting the device and changing a card exclude each other
        self.leds = {}                      # the LED table last published, as the page has it
        self.inputs = queue.Queue()
        self.card_ops = queue.Queue()       # card changes for the running machine
        self.pause_for_check = False        # the Android app: the device stands still while a check has the processor
        self.selftest = None                # what selftest() found, in the Android app only
        self.status = {"state": "empty", "booted": False, "speed": None, "device_ms": 0, "error": None, "card": self.card_summary(), "firmware": None}

    # ---- events --------------------------------------------------------------
    def greeting(self):
        events = super().greeting()
        m = self.machine
        if m is not None:
            events.append(("display", self._display(m, powered=self.status["state"] != "off")))
            events.append(("leds", dict(self.leds)))
        return events

    def report(self):
        return {**self.status, **({"selftest": self.selftest} if self.selftest else {})}

    @staticmethod
    def _display(m, powered=True):
        """What the display shows: the character codes of its two lines (8 and 6), then the 64 bytes of its own
        characters (CGRAM, five dots a row in the low bits), base64. A display switched off, or an ESX-1 switched off at
        its power switch, shows spaces."""
        line1, line2 = m.lcd.codes()
        codes = line1 + line2 if powered and m.lcd.on else b" " * len(line1 + line2)
        return base64.b64encode(codes + bytes(m.lcd.cgram)).decode("ascii")

    @staticmethod
    def alive(m):
        """What shows the firmware still runs: None, because no counter of the ESX-1 is known to stop when its OS
        hangs (its CPU never sleeps, docs/esx-emulator.md); so its state never becomes "hung"."""
        return None

    # ---- card ----------------------------------------------------------------
    def card_summary(self):
        """The inserted card as the page shows it in the status, or None."""
        if self.cards is None or not self.cards.inserted:
            return None
        return {"name": "SmartMedia-Karte"}

    @property
    def live(self):
        return self.status["state"] in ("running", "hung")

    @property
    def in_use(self):
        """The firmware runs, a check runs or a page listens (http_service.watch_idle)."""
        return self.live or self.checking.locked() or bool(self.clients)

    def card_busy(self):
        """The firmware wrote to the inserted card a moment ago, so the folder may be between two writes."""
        image = self.cards.image if self.cards is not None else None
        return bool(self.live and image is not None and image.busy())

    def insert_card(self, inserted, options=None):
        """The card goes in or comes out, also while the ESX-1 runs: the OS reads the card-detect pin each time it goes
        to the card and notices then (machine.Machine.insert_card). The change reaches the machine between two steps.
        The card has no options: the emulator models neither its write protection nor faults (docs/esx-emulator.md)."""
        if inserted and options not in (None, {}):
            raise ValueError("Die SmartMedia-Karte hat keine Optionen.")
        with self.card_lock:
            if inserted:
                self.cards.insert()
                self._card_change(lambda m: m.insert_card(self.cards.image))
            else:
                self._card_change(lambda m: m.eject_card())
                self.cards.eject()
        self.set_status(card=self.card_summary())

    def _card_change(self, change):
        """Apply `change(machine)` on the machine's own thread while it runs; when it does not, the next start
        puts the card in."""
        if not self.live or self.machine is None:
            return
        done = threading.Event()
        self.card_ops.put((change, done))
        if not done.wait(timeout=5) and self.running:
            raise Conflict("Die ESX-1 hat die Karte nicht übernommen. Gleich noch einmal.")

    def put_system(self, data):
        """The OS update onto the card as SYSTEM.BSS in its root, where ND VerUp (PATTERN + StepEdit held at power on)
        takes it, and the card in: the way an update is tested. Only a whole .BSS of the ESX-1 that reads as one
        (firmware.read_part: Korg's head, the type, the word sum; the model as Firmware checks it); what else lies in the
        folder stays where it is, and another .BSS there is refused before the card comes out (cardstore.put_system)."""
        if self.cards is None:
            raise Conflict("Dieser Dienst hat keinen Kartenordner.")
        if len(data) != BSS_SIZE:
            raise ValueError(f"Eine .BSS hat genau {BSS_SIZE} Byte, diese hat {len(data)}.")
        model = read_part(data, "BSS").model
        if model != MODEL_ESX1:
            raise ValueError(f"Das ist keine Firmware der ESX-1 (Modell {hex(model)}).")
        with self.card_lock:
            self.cards.refuse_other_systems()       # a refusal leaves the card where it is
            if self.cards.inserted:
                self.insert_card(False)
            self.cards.put_system(bytes(data))
            self.insert_card(True)

    def sd_state(self):
        c = self.cards
        if c is None:
            return {"available": False}
        chip = getattr(self.machine, "card", None) if self.live else None
        return {"available": True, "folder": str(c.dir), "inserted": c.inserted, "running": self.live,
                "busy": self.card_busy(), "error": c.sync_error, "card": {"mib": CARD_MB} if c.inserted else None,
                "stats": {"written": len(chip.log)} if chip is not None else None}

    def save_cards(self):
        if self.cards is not None:
            try:
                self.cards.flush()
            except OSError as error:
                self.set_status(error=f"Die Karte konnte nicht gespeichert werden: {error.strerror}")

    # ---- control -------------------------------------------------------------
    def load_firmware(self, data):
        fw = firmware_of(data)
        self.stop()
        self.ran = None                     # what an earlier run did to the NAND does not apply to these files
        self.firmware = fw
        self._identify()
        self.set_status(state="loaded", error=None, firmware=self.firmware_summary())

    def _identify(self):
        try:
            identify(self.firmware)
            self.build, self.build_reason = "esx", None
        except ProfileError as error:
            self.build, self.build_reason = None, str(error)

    def firmware_summary(self):
        """What the page is told about the loaded firmware: whether the emulator knows it (build "esx", else None and
        the reason; starting it says why), the versions and the SHA-256 of the three files."""
        fw = self.firmware
        return {"build": self.build, "reason": self.build_reason, "versions": fw.versions(),
                "sha256": dict(zip(("bootloader", "os", "dsp"), firmware_shas(fw)))}

    def load_nand(self, data):
        """Replace the internal NAND (tests and tools; the page offers no import). With a NAND file, it is the new
        content of that file."""
        if len(data) != NAND_BYTES:
            raise ValueError(f"Ein NAND-Abbild hat genau {NAND_BYTES} Byte, dieses hat {len(data)}.")
        self.stop()
        if self.nand_store is not None:
            self.nand_store.save(data)
        else:
            self.nand = bytes(data)
        self.publish("nand", {"loaded": True})

    def reset_nand(self):
        """Start over with a new NAND made from the firmware: patterns, songs and samples go, the card stays. The file is
        kept as a backup (FlashStore.set_aside). A running device starts again."""
        running, thread = self.status["state"] in ("running", "hung"), self.thread
        self.stop()
        if thread is not None and thread.is_alive():      # it writes its NAND back when it ends
            raise ValueError("Der Emulator hält gerade nicht an. Versuch es gleich nochmal.")
        if self.nand_store is not None:
            try:
                self.nand_store.set_aside()
            except FlashError as error:
                raise ValueError(str(error)) from None
        self.nand = None
        if running:
            self.start()

    def current_nand(self):
        """What the device boots from: the NAND file, else an uploaded image, else None (a new NAND is made from the
        firmware, machine.Machine.internal_image)."""
        if self.nand_store is None:
            return ssfdc.Image.load(self.nand) if self.nand is not None else None
        try:
            return load_nand(self.nand_store)
        except FlashError as error:
            raise ValueError(str(error)) from None

    def save_nand(self, m):
        """Write the NAND file back if the firmware or the start changed the NAND."""
        internal = getattr(m, "internal", None)
        if self.nand_store is None or internal is None or not internal.dirty:
            return
        internal.dirty = False
        try:
            self.nand_store.save(internal.image.raw)
        except OSError as error:
            internal.dirty = True
            self.set_status(error=f"Das NAND konnte nicht gespeichert werden: {error.strerror}")

    def adopt_update(self):
        """A restart runs what the NAND holds, like the device: when an update from the card (ND VerUp for the OS,
        DSPVerUp for the DSP program) rewrote it during the last run and the result is a file the emulator knows, that
        is the firmware now, and the start leaves it in the NAND (Machine.put_firmware writes only what differs). The
        OS counts when the profile finds its places with it (firmware.identify), the DSP program when it reads as a
        whole .BDS (head and word sum; the profile does not look at it). The bootloader stays: its flash is not
        written (FlsVerUp ends with an error)."""
        if self.ran is None:
            return
        m, fw = self.ran
        self.ran = None
        internal = getattr(m, "internal", None)
        if internal is None:
            return
        bss, bds = fw.bss, fw.bds
        os_sectors = fw.os_sectors()
        data = internal.image.read(fw.OS_SECTOR, len(os_sectors) // ssfdc.PAGE)
        if data != os_sectors:
            try:
                part = read_part(data[-32:] + data[:-32], "BSS")      # the NAND holds the content first, the head at its end
                identify(Firmware(fw.bfs, part, fw.bds))
                bss = part
            except ValueError:                  # FirmwareError or ProfileError: an update that did not finish
                pass
        if fw.bds is not None:
            dsp_sectors = fw.dsp_sectors()
            data = internal.image.read(fw.DSP_SECTOR, len(dsp_sectors) // ssfdc.PAGE)
            if data != dsp_sectors:
                try:
                    bds = read_part(data, "BDS")
                except ValueError:
                    pass
        if (bss, bds) == (fw.bss, fw.bds):
            return
        self.firmware = Firmware(fw.bfs, bss, bds)
        self._identify()
        self.set_status(firmware=self.firmware_summary())

    def check(self, pair, allow, allow_code=(), quick=False, foreign=False):
        """Export check (check.py) of the original upload and its patched copy, sent one after the other, each .BFS, .BSS
        and .BDS as POST /firmware takes them; only the .BSS may differ. The start scenarios boot from the NAND the device
        boots from (current_nand), the user's own; the cases run on a new NAND made from the copy, as in CI: they expect
        what All Init leaves, not the user's patterns. One check at a time; `quick` only the start scenarios and the DSP
        interface; `foreign` (a patch that is not ours) without the start phase check."""
        if len(pair) != 2 * FIRMWARE_SIZE:
            raise ValueError(f"Die Prüfung braucht Original und Kopie, je {FIRMWARE_SIZE} Byte (.BFS, .BSS und .BDS).")
        base, patched = bytes(pair[:FIRMWARE_SIZE]), bytes(pair[FIRMWARE_SIZE:])
        firmware_of(base)
        bss = slice(BSS_AT, BSS_AT + BSS_SIZE)
        if base[:BSS_AT] != patched[:BSS_AT] or base[bss.stop:] != patched[bss.stop:]:
            raise ValueError("Original und Kopie dürfen sich nur in der .BSS unterscheiden; .BFS und .BDS sind dieselben.")
        if not self.checking.acquire(blocking=False):
            raise ValueError("Es läuft schon eine Prüfung.")
        self.check_progress = {"state": "running"}
        try:
            boot = self.current_nand()
            result = self.checker(base[bss], patched[bss], base[:BSS_AT], base[bss.stop:], allow, allow_code,
                                  boot_nand=bytes(boot.raw) if boot is not None else None,
                                  progress=lambda snapshot: setattr(self, "check_progress", {"state": "running", **snapshot}),
                                  **({"quick": True} if quick else {}), **({"foreign": True} if foreign else {}))
            self.check_progress = {**self.check_progress, "state": "done"}
            return result
        except BaseException:
            self.check_progress = {**self.check_progress, "state": "failed"}
            raise
        finally:
            try:
                if self.pause_for_check:
                    cachefiles.forget()      # the snapshots of the boots are a lot of memory for a phone
            finally:
                self.checking.release()

    def start(self, held=(), controls=()):
        """Start the loaded firmware. `held` are keys (scan row, column) held from power on, let go after HOLD_S as
        startmodes.py lets go of them, or before by /input: so the page reaches the bootloader's start modes.
        `controls` are the calls that put the knobs and the Effect switch where they stand (standing_controls)."""
        if self.firmware is None:
            raise ValueError("Erst die Firmware laden.")
        self.stop()
        self.adopt_update()
        with self.card_lock:
            internal = self.current_nand()
            wrote = Machine.put_firmware(internal, self.firmware) if internal is not None else []
            try:
                self.machine = self.factory(self.firmware, internal)
            except native.BuildError as error:
                self.set_status(error=build_failure(error))
                raise
            if wrote:
                self.machine.internal.dirty = True      # the file keeps the OS and DSP program the start put into it
            self.ran = (self.machine, self.firmware)
            if self.cards is not None and self.cards.inserted:
                self.machine.insert_card(self.cards.image)
            for name, args in controls:
                getattr(self.machine, name)(*args)
            for key in held:
                self.machine.press(key, True)
            self.inputs = queue.Queue()
            self.card_ops = queue.Queue()
            self.leds = {}
            self.running = True
            self.thread = threading.Thread(target=self._run, args=(self.machine, held), daemon=True)
            self.thread.start()
            # booted: the OS's main loop began (machine.py); the page reads it from the status.
            self.set_status(state="running", booted=self.machine.booted, error=None, device_ms=0, speed=None)

    def stop(self):
        self.running = False
        t = self.thread
        if t is not None and t is not threading.current_thread():
            t.join(timeout=5)
        self.thread = None
        if self.status["state"] == "running":
            self.set_status(state="stopped")
        self.save_cards()

    def input(self, cmd):
        name, args = panel_input(cmd)
        if name == "power" and not args[0]:
            return                             # letting go of the switch does nothing, also once it switched the device off
        if self.status["state"] != "running":
            if name == "power" and self.firmware is not None:
                self.start()                   # switching on a device that is off starts it
                return
            raise ValueError("Die ESX-1 läuft nicht.")
        self.inputs.put((name, args))

    def _run(self, m, held=()):
        wall0, dev0 = time.monotonic(), m.time_ns
        last_display, last_report, report_ns = None, wall0, dev0
        status_ns = dev0
        alive_count, alive_ns = self.alive(m), dev0
        last_sd = None
        waiting = collections.deque()           # inputs taken from the page, in their order, not yet given to the machine
        changed = {key: m.time_ns for key in held}     # key -> device time (ns) its state last changed
        held = set(held)                        # held from power on until HOLD_S, unless the page changed them before
        paused = False
        try:
            while self.running and m is self.machine:
                while not self.inputs.empty():
                    waiting.append(self.inputs.get_nowait())
                while waiting:
                    name, args = waiting[0]
                    if name == "press" and args[0] in changed and m.time_ns - changed[args[0]] < KEY_HOLD_NS:
                        break                   # the key has not kept its last state for KEY_HOLD_NS: it and all after it wait
                    waiting.popleft()
                    if name == "press":
                        changed[args[0]] = m.time_ns
                        held.discard(args[0])   # the page took the key over
                    if name == "power":
                        # The power switch: no firmware holds the power on the ESX-1, it is off at once (Modellannahme):
                        # the display blank, the LEDs dark.
                        self.running = False
                        self.leds = {}
                        self.publish("display", self._display(m, powered=False))
                        self.publish("leds", {})
                        self.set_status(state="off", error=None)
                        return
                    getattr(m, name)(*args)
                while not self.card_ops.empty():
                    change, done = self.card_ops.get_nowait()
                    change(m)
                    done.set()
                if self.pause_for_check and self.checking.locked():     # the device stands still, its time too
                    if not paused:              # Android may end the process during the check
                        paused = True
                        self.save_nand(m)
                    time.sleep(0.05)
                    wall0, dev0 = time.monotonic(), m.time_ns
                    last_report, report_ns = wall0, dev0
                    continue
                paused = False
                end = m.time_ns / 1e9 + STEP_S
                if held and end >= HOLD_S:
                    m.run_until(HOLD_S)         # the keys held from power on go at HOLD_S, as in startmodes.py
                    for key in held:
                        m.press(key, False)
                        changed[key] = m.time_ns
                    held = set()
                else:
                    m.run_until(end)
                m.midi_out()                    # no page takes the ESX-1's MIDI out yet; taken so chip.tx stays small
                if not self.status["booted"] and m.booted:
                    self.set_status(booted=True)
                display = self._display(m)
                if display != last_display:
                    self.publish("display", display)
                    last_display = display
                leds = {row * 8 + bit: 255 for row, bit in sorted(m.leds())}    # lit in this step (Machine.leds)
                if leds != self.leds:
                    self.leds = leds
                    self.publish("leds", leds)
                image = self.cards.image if self.cards is not None else None
                chip = m.card
                if image is not None and chip is not None:
                    sd = (len(chip.log), bool(image.busy()))
                    if sd != last_sd:
                        last_sd = sd
                        self.publish("sd", {"written": sd[0], "busy": sd[1]})
                count = self.alive(m)
                if count != alive_count:
                    alive_count, alive_ns = count, m.time_ns
                    if self.status["state"] == "hung":
                        self.set_status(state="running", error=None)
                elif count is not None and m.time_ns - alive_ns > self.hang_s * 1e9 and self.status["state"] == "running":
                    self.set_status(state="hung", error=f"Die Firmware zeigt seit {self.hang_s:g} s kein Lebenszeichen; sie hängt vermutlich.")
                if m.asserts:
                    self.running = False
                    self.set_status(state="crashed", error=assert_text(m.asserts[0]))
                    return
                if self.pace:
                    ahead = (m.time_ns - dev0) / 1e9 - (time.monotonic() - wall0)
                    if ahead > 0:
                        time.sleep(ahead)          # never faster than the device
                    elif ahead < -0.1:
                        wall0, dev0 = time.monotonic(), m.time_ns   # behind: carry on in real time, no catching up
                elif m.time_ns - status_ns >= UNPACED_STATUS_NS:    # a test waits for device time, so it is told often
                    self.set_status(device_ms=round(m.time_ns / 1e6))
                    status_ns = m.time_ns
                now = time.monotonic()
                if now - last_report >= 1:
                    self.save_nand(m)
                    speed = (m.time_ns - report_ns) / 1e9 / (now - last_report)
                    self.set_status(device_ms=round(m.time_ns / 1e6), speed=round(speed, 2))
                    last_report, report_ns = now, m.time_ns
        except Exception as error:             # the firmware or a model failed
            self.running = False
            self.set_status(state="crashed", error=f"Emulator angehalten: {error}")
        finally:
            self.save_cards()                   # a card is written back whenever the device stops
            self.save_nand(m)


def make_handler(emu):
    """The ESX-1's routes, behind the checks of http_service.Handler (host, origin, token)."""
    class Handler(http_service.Handler):
        # ---- SmartMedia card -------------------------------------------------
        def _sd(self, method, path):
            """Everything under /sd. Errors of the card layers become the status codes a page can act on."""
            try:
                self._sd_route(method, path)
            except Conflict as error:
                self._fail(409, str(error))
            except (CardError, ValueError, json.JSONDecodeError) as error:
                self._fail(400, str(error))

        def _sd_route(self, method, path):
            cards = emu.cards
            if cards is None:
                return self._fail(404, "Dieser Dienst hat keinen Kartenordner.")
            if method == "GET" and path == "/sd":
                return self._send(200, emu.sd_state())
            if method == "POST" and path in ("/sd/insert", "/sd/eject"):
                body = self._body(65536)
                if body is None:
                    return
                emu.insert_card(path == "/sd/insert", json.loads(body or b"{}") if path == "/sd/insert" else None)
                return self._send(200, emu.sd_state())
            if method == "POST" and path == "/sd/system":
                body = self._body(BSS_SIZE)
                if body is None:
                    return
                emu.put_system(body)
                return self._send(200, {**emu.sd_state(), "system": SYSTEM})
            if method == "POST" and path == "/sd/open":
                if self._body(1024) is None:
                    return
                return self._send(200, {"folder": cards.open_folder()})
            self._fail(404, "Unbekannter Pfad.")

        def get(self, path):
            if path == "/sd" or path.startswith("/sd/"):
                return self._sd("GET", path)
            if path == "/check/progress":
                return self._send(200, emu.check_progress)
            self._fail(404, "Unbekannter Pfad.")

        def post(self, path):
            if path.startswith("/sd/"):
                return self._sd("POST", path)
            try:
                if path == "/firmware":
                    body = self._body(FIRMWARE_SIZE)
                    if body is None: return
                    emu.load_firmware(body)
                elif path == "/nand":
                    body = self._body(NAND_BYTES)
                    if body is None: return
                    emu.load_nand(body)
                elif path == "/reset":
                    if self._body(1024) is None: return
                    emu.reset_nand()
                elif path == "/start":
                    body = self._body(1024)
                    if body is None: return
                    emu.start(held_keys(body), standing_controls(body))
                elif path == "/stop":
                    if self._body(1024) is None: return
                    emu.stop()
                elif path == "/check":
                    body = self._body(2 * FIRMWARE_SIZE)
                    if body is None: return
                    query = parse_qs(urlparse(self.path).query)
                    spans = {key: [tuple(int(x, 0) for x in s.split(":")) for s in query.get(key, [""])[0].split(",") if s]
                             for key in ("allow", "allowCode")}
                    if any(len(a) != 2 for lst in spans.values() for a in lst):
                        raise ValueError("allow und allowCode sind Listen aus Stelle:Länge.")
                    return self._send(200, emu.check(body, spans["allow"], spans["allowCode"], quick=query.get("quick", [""])[0] == "1",
                                                     foreign=query.get("foreign", [""])[0] == "1"))
                elif path == "/input":
                    body = self._body(1024)
                    if body is None: return
                    cmd = json.loads(body or b"{}")
                    if not isinstance(cmd, dict):
                        raise ValueError("Eine Eingabe ist ein Objekt.")
                    emu.input(cmd)
                else:
                    return self._fail(404, "Unbekannter Pfad.")
            except (ValueError, json.JSONDecodeError) as error:
                return self._fail(400, str(error))
            except native.BuildError as error:
                # start() put build_failure's text into the status; a check that needs the core says it here
                return self._fail(500, emu.status["error"] if path == "/start" else build_failure(error))
            except Exception as error:
                return self._fail(500, f"Emulator konnte nicht starten: {error}")
            self._send(200, emu.status)

    return Handler


def serve(port=8741, token=None, origins=(), emulator=None, host="127.0.0.1"):
    emu = emulator or Emulator()
    return http_service.serve(make_handler(emu), emu, port, token, origins, host)


def selftest():
    """Whether the SH-3 core loads in this process and runs an instruction."""
    try:
        core = sh3.Core()
        ram = 0x0C000000
        core.map(ram, 1 << 16, data=(0xE02A).to_bytes(2, "big") + (0x0009).to_bytes(2, "big") * 8)     # mov #42, r0; nop
        core.regs.pc = ram
        core.run(4)
        ok = core.regs.r[0] == 42
        core.close()
        return {"ok": ok, "core": sh3.core_id(), "error": None if ok else "Der SH-3-Befehl lieferte ein falsches Ergebnis."}
    except Exception as error:             # whatever fails here is what the page has to show
        return {"ok": False, "core": None, "error": f"{type(error).__name__}: {error}"}


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--port", type=int, default=8741)
    parser.add_argument("--host", default=os.environ.get("GELUMPE_HOST", "127.0.0.1"),
                        help="address to listen on; 0.0.0.0 in a container, whose published port reaches "
                             "this address and not 127.0.0.1. Default GELUMPE_HOST, else 127.0.0.1")
    parser.add_argument("--page", default="http://127.0.0.1:8737",
                        help="origin of the editor page allowed to use the emulator")
    parser.add_argument("--allow-origin", action="append", default=[])
    parser.add_argument("--sm-dir", type=Path,
                        help="where the SmartMedia card lives; default GELUMPE_SM_DIR, else ~/.gelumpe/sm")
    parser.add_argument("--nand-dir", type=Path,
                        help="where the internal NAND lives (esx.nand); default GELUMPE_NAND_DIR, else nand/ next to the card folder")
    parser.add_argument("--unthrottled", action="store_true",
                        help="for tests: run as fast as the CPU goes instead of in device time; the status then reports the device time every 20 ms of it")
    parser.add_argument("--parent-pid", type=int, action="append", default=[],
                        help="stop when this process ends, however it ended; the desktop app and the tests pass their own. Repeatable")
    parser.add_argument("--ephemeral", action="store_true",
                        help="for tests: delete the card folder and the NAND folder when the service ends. "
                             "Needs --sm-dir inside the temporary folder; the NAND then lives in <sm-dir>/nand")
    args = parser.parse_args()
    # The Android app runs this in a process of its own and passes the key itself: it goes into no log and no file.
    embedded = os.environ.get("GELUMPE_EMBEDDED") == "1"
    warning = core_warning()
    if warning:
        print(f"Achtung: {warning}", file=sys.stderr, flush=True)
    if args.ephemeral and not (args.sm_dir and http_service.inside_temp(args.sm_dir)
                               and (not args.nand_dir or http_service.inside_temp(args.nand_dir))):
        print("--ephemeral deletes folders, so --sm-dir (and --nand-dir) must be given and lie inside the temporary folder.", file=sys.stderr)
        return 1
    page = args.page.rstrip("/")
    origins = http_service.allowed_origins(page, args.allow_origin)
    try:
        store = CardStore(args.sm_dir or default_dir())
    except (CardError, OSError) as error:
        print(f"Kartenordner: {error}", file=sys.stderr)
        return 1
    try:
        nand = nand_store(args.nand_dir or (store.root / "nand" if args.ephemeral else None), store.root)
    except OSError as error:
        print(f"NAND-Ordner: {error}", file=sys.stderr)
        store.close()
        return 1
    server, token, emu = serve(args.port, token=os.environ.get("ESX_EMU_TOKEN"), origins=origins, host=args.host,
                               emulator=Emulator(real_machine if args.unthrottled else machine_at_device_pace,
                                                 cards=store, nand_store=nand, pace=not args.unthrottled))
    emu.pause_for_check = embedded
    http_service.leave_on_signals()
    if args.parent_pid:
        http_service.watch_parent(args.parent_pid)
    shown = args.host if args.host not in ("0.0.0.0", "::") else "127.0.0.1"
    print(f"ESX-1-Emulator läuft auf http://{shown}:{args.port}" + (f" (App {os.environ['GELUMPE_APP_VERSION']})" if os.environ.get("GELUMPE_APP_VERSION") else ""))
    print(f"Die Karte ist der Ordner {store.dir}")
    print(f"Das NAND ist die Datei {nand.path}")
    announce = None
    if embedded:
        emu.selftest = selftest()
        print(f"Selbsttest: {emu.selftest}", flush=True)
        http_service.watch_idle(emu, http_service.IDLE_S)
        http_service.watch_log(1, http_service.LOG_MAX)
    else:
        # The ESX-1's part of the page's link (site/app/emu-link.mjs), next to the Electribe 2's `emu=`.
        print(f"Editor öffnen: {page}/#esx={args.port}:{token}", flush=True)
        announce = http_service.announce(store.root, args.port, token)   # port and token for the desktop app, gone when we leave
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        if announce:
            http_service.withdraw(announce)
        emu.stop()                         # joins the machine thread, which writes the card and the NAND back
        store.close()
        if args.ephemeral:
            for folder in (nand.dir, store.root):
                shutil.rmtree(folder, ignore_errors=True)
    return 0


if __name__ == "__main__":
    import multiprocessing
    multiprocessing.freeze_support()       # the frozen service's check workers start from this same binary (parallel.py)
    sys.exit(main())
