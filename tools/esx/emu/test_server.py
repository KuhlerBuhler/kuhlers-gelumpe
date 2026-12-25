# SPDX-License-Identifier: GPL-2.0-only
"""The local ESX-1 service, run against a stand-in machine: no firmware, no C compiler, no SH-3 core;
only EmbeddedTest runs the core."""

import base64
import contextlib
import http.client
import io
import json
import os
import signal
import socket
import stat
import struct
import subprocess
import sys
import tempfile
import threading
import time
import types
import unittest
import unittest.mock
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import server as server_module  # noqa: E402
from server import Emulator, FIRMWARE_SIZE, KEY_HOLD_NS, MISSING_COMPILER, serve  # noqa: E402
import cachefiles  # noqa: E402
import check as check_module  # noqa: E402
import fat12  # noqa: E402
import firmware  # noqa: E402
from firmware import ProfileError  # noqa: E402
from flashstore import FlashStore  # noqa: E402
import machine  # noqa: E402
import native  # noqa: E402
import sh3  # noqa: E402
import ssfdc  # noqa: E402
from cardstore import CardStore  # noqa: E402
from http_service import Conflict  # noqa: E402
from startmodes import HOLD_S  # noqa: E402

ORIGIN = "http://127.0.0.1:8737"
TOKEN = "test-token"
SMALL = 0xE6                          # an 8 MiB NAND: room for the OS and the DSP program, quick to write
BFS, BSS = slice(0, 0x80000), slice(0x80000, 0x280000)     # the parts of an upload
BDS = slice(0x280000, FIRMWARE_SIZE)
ND_VERUP = [[9, 5], [10, 5]]          # PATTERN + StepEdit held at power on (startmodes.WAYS)
POLL_S = 0.05                         # how often a test's server looks for its shutdown (serve_forever: 0.5 s)


def korg(kind, size, version="0102", fill=0, model=firmware.MODEL_ESX1):
    """A file of `size` bytes in Korg's form: the head with the model (the ESX-1's), its type and version, then made-up
    content; the 32-bit words add up to 0. Nothing of Korg's."""
    data = bytearray(b"KORG" + model.to_bytes(4, "big") + kind + version.encode() + bytes(16))
    data += bytes([fill]) * (size - len(data))
    data[28:32] = (-sum(struct.unpack(f">{len(data) // 4}I", data)) & 0xFFFFFFFF).to_bytes(4, "big")
    return bytes(data)


def files(os_version="0102", dsp_version="0102"):
    """The upload: .BFS, .BSS and .BDS one after the other, in the sizes of the ESX-1's."""
    return (korg(b"BFS ", 0x80000, "0101", 1) + korg(b"BSS ", 0x200000, os_version, int(os_version[2:]))
            + korg(b"BDS\0", 0xF0000, dsp_version, 0x40 + int(dsp_version[2:])))


def parts(data):
    return firmware.Firmware.from_bytes(data[:0x80000], data[0x80000:0x280000], data[0x280000:])


UPDATE = korg(b"BSS ", 0x200000, "0103", 3)     # a made-up OS update, SYSTEM.BSS on the card


class FakeLcd:
    def __init__(self):
        self.lines = [bytearray(b" " * 8), bytearray(b" " * 6)]
        self.cgram = bytearray(64)
        self.on = True

    def codes(self):
        return bytes(self.lines[0]), bytes(self.lines[1])


class FakeChip:
    """The card's chip (nand.Nand): its programs and erases."""

    def __init__(self, image):
        self.image, self.log = image, []


class FakeMachine:
    """Counts its steps on the display, lights one LED, and can be told to write its NAND or to fail like the
    firmware. `internal` is the NAND it was given (machine.Machine's internal.image), None for none."""

    def __init__(self, fw, internal=None, fault_after=None):
        self.fw = fw
        self.internal = types.SimpleNamespace(image=internal, dirty=False) if internal is not None else None
        self.time_ns = 0
        self.lcd = FakeLcd()
        self.asserts = []
        self.fault_after = fault_after
        self.steps = 0
        self.calls = []
        self.pressed = []                   # (device time ns, key, down) of every press and release
        self.drained = 0
        self.card = None
        self.boot_after = None              # steps until the main loop; None: there from the start
        self.write_at = None                # the step in which the firmware writes its NAND

    @property
    def booted(self):
        return self.boot_after is None or self.steps >= self.boot_after

    def run_until(self, seconds):
        self.time_ns = round(seconds * 1e9)
        self.steps += 1
        self.lcd.lines[0][:] = f"{self.steps:8d}".encode()
        if self.write_at == self.steps and self.internal is not None:
            self.internal.image.raw[5000] ^= 0xFF
            self.internal.dirty = True
        if self.fault_after and self.steps >= self.fault_after:
            self.asserts.append({"kind": "fault", "code": "0xe0", "pc": "0x0c0cbce4", "addr": "0x0c000001"})

    def leds(self):
        return {(0, 7)} if self.steps > 1 else set()

    def midi_out(self):
        self.drained += 1
        return []

    def press(self, key, down=True):
        self.calls.append(("press", key, down))
        self.pressed.append((self.time_ns, key, down))

    def knob(self, knob, value):
        self.calls.append(("knob", knob, value))

    def dial(self, steps):
        self.calls.append(("dial", steps))

    def effect(self, fx_type):
        self.calls.append(("effect", fx_type))

    def insert_card(self, image):
        self.card = FakeChip(image)

    def eject_card(self):
        self.card = None


class Http:
    """Requests and the event stream, as a page sends and reads them."""

    def request(self, method, path, body=b"", headers=None, token=TOKEN, origin=ORIGIN, host=None):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        h = {"Host": host or f"127.0.0.1:{self.port}"}
        if origin: h["Origin"] = origin
        if token: h["X-Emu-Token"] = token
        h.update(headers or {})
        conn.request(method, path, body=body, headers=h)
        r = conn.getresponse()
        data = r.read()
        conn.close()
        return r, json.loads(data) if data and r.getheader("Content-Type") == "application/json" else data

    def events(self, wanted, timeout=3, then=None):
        """Read the event stream until `wanted(seen)`; `then` runs once the stream is open."""
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=timeout)
        conn.request("GET", f"/events?token={TOKEN}", headers={"Host": f"127.0.0.1:{self.port}", "Origin": ORIGIN})
        r = conn.getresponse()
        self.assertEqual(r.status, 200)
        self.assertEqual(r.getheader("Access-Control-Allow-Origin"), ORIGIN)
        if then:
            then()
        seen, kind, deadline = {}, None, time.monotonic() + timeout
        while time.monotonic() < deadline and not wanted(seen):
            line = r.fp.readline().decode().strip()
            if line.startswith("event: "): kind = line[7:]
            elif line.startswith("data: "): seen.setdefault(kind, []).append(json.loads(line[6:]))
        conn.close()
        return seen

    def wait_for(self, check, timeout=3):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline and not check():
            time.sleep(0.02)
        self.assertTrue(check())

    def boot(self, data=None):
        self.assertEqual(self.request("POST", "/firmware", body=data or files())[0].status, 200)
        self.assertEqual(self.request("POST", "/start", body=b"{}")[0].status, 200)


class Service(Http, unittest.TestCase):
    """A service over a stand-in machine; `emulator(factory)` makes its Emulator."""

    def emulator(self, factory):
        return Emulator(factory)

    def setUp(self):
        self.machines = []
        self.fault_after = None
        self.boot_after = None

        def factory(fw, internal):
            m = FakeMachine(fw, internal, self.fault_after)
            m.boot_after = self.boot_after
            self.machines.append(m)
            return m

        self.factory = factory
        known = unittest.mock.patch.object(server_module, "identify", lambda fw: types.SimpleNamespace())
        known.start()                       # the made-up files are no build the profile knows: taken as one
        self.addCleanup(known.stop)
        self.server, _, self.emu = serve(0, token=TOKEN, origins={ORIGIN}, emulator=self.emulator(factory))
        self.port = self.server.server_address[1]
        threading.Thread(target=self.server.serve_forever, args=(POLL_S,), daemon=True).start()

    def tearDown(self):
        self.emu.stop()
        self.server.shutdown()
        self.server.server_close()


class ServiceTest(Service):
    def test_refuses_without_token_from_other_origins_and_hosts(self):
        self.assertEqual(self.request("GET", "/status", token=None)[0].status, 401)
        self.assertEqual(self.request("GET", "/status", token="wrong")[0].status, 401)
        self.assertEqual(self.request("GET", "/status", origin="https://example.com")[0].status, 403)
        self.assertEqual(self.request("GET", "/status", host="evil.example:80")[0].status, 403)
        r, status = self.request("GET", "/status")
        self.assertEqual((r.status, status["state"]), (200, "empty"))
        self.assertEqual(self.request("POST", "/start", token=None)[0].status, 401)
        self.assertEqual(self.request("GET", "/events", token=None)[0].status, 401)
        self.assertEqual(self.request("GET", "/nowhere")[0].status, 404)
        self.assertEqual(self.request("POST", "/midi")[0].status, 404, "no MIDI route: no page takes it")
        self.assertEqual(self.request("POST", "/check", token=None)[0].status, 401)
        self.assertEqual(self.request("GET", "/check/progress", origin="https://example.com")[0].status, 403)

    def test_preflight_names_the_page_and_allows_the_token_header(self):
        r, _ = self.request("OPTIONS", "/firmware", token=None)
        self.assertEqual(r.status, 204)
        self.assertEqual(r.getheader("Access-Control-Allow-Origin"), ORIGIN)
        self.assertIn("X-Emu-Token", r.getheader("Access-Control-Allow-Headers"))
        self.assertEqual(self.request("OPTIONS", "/firmware", token=None, origin="https://example.com")[0].status, 403)

    def test_uploads_are_checked_before_anything_runs(self):
        r, body = self.request("POST", "/firmware", body=b"\0" * 100)
        self.assertEqual(r.status, 400)
        self.assertIn("genau 3604480 Byte", body["error"])
        good = files()
        swapped = good[0x80000:0x100000] + good[:0x80000] + good[0x100000:]
        r, body = self.request("POST", "/firmware", body=swapped)
        self.assertEqual((r.status, body["error"]), (400, "Die .BFS-Datei ist eine BSS-Datei, keine BFS-Datei."))
        broken = bytearray(good)
        broken[0x100000] ^= 1
        r, body = self.request("POST", "/firmware", body=bytes(broken))
        self.assertEqual(r.status, 400)
        self.assertIn("beschädigt", body["error"])
        r, body = self.request("POST", "/start", body=b"{}")
        self.assertEqual((r.status, body["error"]), (400, "Erst die Firmware laden."))
        r, body = self.request("POST", "/nand", body=b"\0" * 10)
        self.assertEqual(r.status, 400)
        self.assertIn("NAND-Abbild hat genau", body["error"])
        self.assertEqual(self.machines, [])
        self.assertEqual(self.request("GET", "/status")[1]["state"], "empty")

    def test_bodies_over_their_limit_are_refused_and_the_connection_closed(self):
        # The length the page announces decides; the service answers before it reads a byte of the body.
        for path, limit in (("/firmware", FIRMWARE_SIZE), ("/nand", machine.NAND_BYTES), ("/input", 1024), ("/start", 1024),
                            ("/check", 2 * FIRMWARE_SIZE)):
            r, body = self.request("POST", path, body=b"\0", headers={"Content-Length": str(limit + 1)})
            self.assertEqual((r.status, body["error"]), (413, "Die Datei ist zu groß."), path)
        self.assertEqual(self.request("POST", "/input", body=b" " * 1025)[0].status, 413)
        self.assertEqual(self.request("GET", "/status")[0].status, 200, "and the service answers the next request")

    def test_the_export_check_gets_both_os_files_the_files_they_start_with_and_the_allowed_spans(self):
        calls = []
        self.emu.checker = lambda base, patched, bfs, bds, allow, allow_code, boot_nand=None, progress=None: calls.append(
            (base, patched, bfs, bds, allow, allow_code, boot_nand)) or {"ok": True, "checks": [], "changed": []}
        original = files()
        r, body = self.request("POST", "/check", body=original)
        self.assertEqual(r.status, 400)
        self.assertIn("Original und Kopie", body["error"])
        copy = bytearray(original)
        copy[BSS.start + 0x1000] ^= 1                       # its word sum is check.py's to judge (header)
        copy = bytes(copy)
        r, body = self.request("POST", "/check?allow=0x2F4:8", body=original + copy)
        self.assertEqual((r.status, body), (200, {"ok": True, "checks": [], "changed": []}))
        self.assertEqual(calls, [(original[BSS], copy[BSS], original[BFS], original[BDS], [(0x2F4, 8)], [], None)],
                         "no NAND kept: the start scenarios boot from a new one")
        calls.clear()
        self.request("POST", "/check?allow=0x2F4:8&allowCode=0x1A2C:4,0x1B00:44", body=original + copy)
        self.assertEqual(calls[0][4:6], ([(0x2F4, 8)], [(0x1A2C, 4), (0x1B00, 44)]), "start-phase code a patch asked for reaches check.py")
        self.assertEqual(self.request("POST", "/check?allowCode=1", body=original + copy)[0].status, 400)
        self.assertEqual(self.request("POST", "/check?allow=1:2:3", body=original + copy)[0].status, 400)
        for at in (BFS.start + 0x40, BDS.start + 0x40):
            other = bytearray(copy)
            other[at] ^= 1
            r, body = self.request("POST", "/check", body=original + bytes(other))
            self.assertEqual(r.status, 400, at)
            self.assertIn("nur in der .BSS", body["error"])
        broken = bytearray(original)
        broken[BSS.start + 0x100] ^= 1
        r, body = self.request("POST", "/check", body=bytes(broken) * 2)
        self.assertEqual(r.status, 400)
        self.assertIn("beschädigt", body["error"], "the original is read as the firmware it is")
        self.assertEqual(len(calls), 1)

    def test_a_foreign_patch_and_a_quick_check_reach_check_py_only_when_asked(self):
        calls = []
        self.emu.checker = lambda base, patched, bfs, bds, allow, allow_code, boot_nand=None, progress=None, **flags: calls.append(flags) or {"ok": True, "checks": []}
        pair = files() * 2
        for query in ("", "?foreign=1", "?foreign=0", "?quick=1"):
            self.request("POST", "/check" + query, body=pair)
        self.assertEqual(calls, [{}, {"foreign": True}, {}, {"quick": True}], "without the flag the start phase stays checked")

    def test_check_progress_follows_the_run_and_ends_done_or_failed(self):
        self.assertEqual(self.request("GET", "/check/progress")[1], {"state": "idle"})
        self.assertEqual(self.request("GET", "/check/progress", token=None)[0].status, 401)
        seen = []
        snapshot = {"total": 2, "done": 1, "ok": 1, "fail": 0, "groups": [{"id": "bootmap", "name": "Start", "total": 2, "done": 1, "state": "running", "ok": 1, "fail": 0}]}

        def checker(base, patched, bfs, bds, allow, allow_code, boot_nand=None, progress=None):
            progress(snapshot)
            seen.append(self.request("GET", "/check/progress")[1])
            return {"ok": True, "checks": [], "changed": []}

        self.emu.checker = checker
        self.assertEqual(self.request("POST", "/check", body=files() * 2)[0].status, 200)
        self.assertEqual(seen, [{"state": "running", **snapshot}], "a client polling during the run gets the latest snapshot")
        self.assertEqual(self.request("GET", "/check/progress")[1], {"state": "done", **snapshot})

        def broken(*args, boot_nand=None, progress=None):
            raise RuntimeError("boom")

        self.emu.checker = broken
        self.assertEqual(self.request("POST", "/check", body=files() * 2)[0].status, 500)
        self.assertEqual(self.request("GET", "/check/progress")[1]["state"], "failed")

    def test_one_check_at_a_time(self):
        running, go = threading.Event(), threading.Event()

        def checker(*args, boot_nand=None, progress=None):
            running.set()
            go.wait(5)
            return {"ok": True, "checks": [], "changed": []}

        self.emu.checker = checker
        first = threading.Thread(target=lambda: self.request("POST", "/check", body=files() * 2))
        first.start()
        self.assertTrue(running.wait(5))
        r, body = self.request("POST", "/check", body=files() * 2)
        go.set()
        first.join(10)
        self.assertEqual((r.status, body["error"]), (400, "Es läuft schon eine Prüfung."))
        self.assertEqual(self.request("POST", "/check", body=files() * 2)[0].status, 200, "and the next one runs once it is done")

    def test_the_real_check_runs_the_cases_on_a_new_nand_and_the_starts_on_the_given_one(self):
        with unittest.mock.patch.object(check_module, "check", return_value={"ok": True}) as run:
            server_module.real_check(b"base", b"copy", b"bfs", b"bds", [(1, 2)], [(3, 4)], boot_nand=b"own", foreign=True)
        self.assertEqual(run.call_args.args, (b"base", b"copy", b"bfs", b"bds", None, [(1, 2)], [(3, 4)]))
        self.assertEqual({k: run.call_args.kwargs[k] for k in ("boot_nand", "quick", "foreign")},
                         {"boot_nand": b"own", "quick": False, "foreign": True})

    def test_keys_held_at_power_on_go_after_the_hold_time_as_startmodes_lets_go(self):
        self.request("POST", "/firmware", body=files())
        r, status = self.request("POST", "/start", body=json.dumps({"held": ND_VERUP}).encode())
        self.assertEqual((r.status, status["state"]), (200, "running"))
        m = self.machines[0]
        self.wait_for(lambda: len(m.pressed) == 4)
        self.assertEqual(m.pressed[:2], [(0, (9, 5), True), (0, (10, 5), True)], "down before the first instruction")
        self.assertEqual(sorted(m.pressed[2:]), [(round(HOLD_S * 1e9), (9, 5), False), (round(HOLD_S * 1e9), (10, 5), False)])
        for body in (b"", b"{}", b'{"held": []}'):
            self.assertEqual(self.request("POST", "/start", body=body)[0].status, 200, body)
            m = self.machines[-1]
            self.wait_for(lambda: m.time_ns > HOLD_S * 1e9)
            self.assertEqual(m.pressed, [], "without held keys the start is the one it was")

    def test_the_knobs_and_the_effect_switch_stand_from_power_on_where_the_page_draws_them(self):
        self.request("POST", "/firmware", body=files())
        controls = [{"kind": "knob", "index": 7, "value": 305}, {"kind": "effect", "value": 11}]
        self.assertEqual(self.request("POST", "/start", body=json.dumps({"controls": controls}).encode())[0].status, 200)
        self.assertEqual(self.machines[0].calls[:2], [("knob", (1, 3), 305), ("effect", 11)])
        for controls in ([{"kind": "knob", "index": 14, "value": 0}], [{"kind": "power", "down": True}], [7], {}):
            r, answer = self.request("POST", "/start", body=json.dumps({"controls": controls}).encode())
            self.assertEqual(r.status, 400, controls)
        self.assertEqual(len(self.machines), 1, "a refused start starts nothing")

    def test_a_held_key_the_page_lets_go_of_is_the_pages_from_then_on(self):
        self.request("POST", "/firmware", body=files())
        self.request("POST", "/start", body=b'{"held": [[9, 5]]}')
        self.request("POST", "/input", body=b'{"kind": "button", "row": 9, "column": 5, "down": false}')
        m = self.machines[0]
        self.wait_for(lambda: m.time_ns > HOLD_S * 1e9)
        self.assertEqual([(key, down) for _, key, down in m.pressed], [((9, 5), True), ((9, 5), False)], "let go once")
        self.assertGreaterEqual(m.pressed[1][0], KEY_HOLD_NS, "a key held from power on keeps its state as long as a click")

    def test_held_keys_are_checked_as_controls_are(self):
        self.request("POST", "/firmware", body=files())
        refused = {
            b'{"held": [[16, 0]]}': "button: row muss zwischen 0 und 15 liegen.",
            b'{"held": [[9, 6]]}': "button: column muss zwischen 0 und 5 liegen.",
            b'{"held": [[9, true]]}': "button: column muss zwischen 0 und 5 liegen.",
            b'{"held": [9, 5]}': "Eine gehaltene Taste ist [Zeile, Spalte].",
            b'{"held": [[9, 5, 1]]}': "Eine gehaltene Taste ist [Zeile, Spalte].",
            b'{"held": {"9": 5}}': 'Der Start nimmt {"held": [[Zeile, Spalte], ...]}, die Tasten, die beim Einschalten gehalten sind.',
            b'[]': 'Der Start nimmt {"held": [[Zeile, Spalte], ...]}, die Tasten, die beim Einschalten gehalten sind.',
        }
        for body, text in refused.items():
            r, answer = self.request("POST", "/start", body=body)
            self.assertEqual((r.status, answer["error"]), (400, text), body)
        self.assertEqual(self.request("POST", "/start", body=b"{not json")[0].status, 400)
        self.assertEqual(self.machines, [], "nothing started")

    def test_the_status_names_the_firmware_by_its_versions_and_files(self):
        data = files(os_version="0102")
        r, status = self.request("POST", "/firmware", body=data)
        self.assertEqual((r.status, status["state"]), (200, "loaded"))
        fw = parts(data)
        self.assertEqual(status["firmware"], {
            "build": "esx", "reason": None, "versions": {"bootloader": "1.01", "os": "1.02", "dsp": "1.02"},
            "sha256": {"bootloader": fw.bfs.sha256, "os": fw.bss.sha256, "dsp": fw.bds.sha256}})

    def test_firmware_the_emulator_does_not_know_is_loaded_and_says_why(self):
        def unknown(fw):
            raise ProfileError("Das ist keine ESX-1-Firmware, die der Emulator kennt: main_loop fehlt.")

        with unittest.mock.patch.object(server_module, "identify", unknown):
            r, status = self.request("POST", "/firmware", body=files())
        self.assertEqual(r.status, 200)
        self.assertEqual((status["firmware"]["build"], status["firmware"]["reason"]),
                         (None, "Das ist keine ESX-1-Firmware, die der Emulator kennt: main_loop fehlt."))

    def test_runs_the_firmware_and_streams_display_and_leds(self):
        self.boot()
        status = self.emu.status
        self.assertEqual((status["state"], status["booted"]), ("running", True))
        seen = self.events(lambda s: len(s.get("display", [])) >= 2 and {"7": 255} in s.get("leds", []))
        display = base64.b64decode(seen["display"][-1])
        self.assertEqual(len(display), 8 + 6 + 64, "the codes of both lines, then the CGRAM")
        self.assertRegex(display[:8].decode(), r"^ *\d+$", "the step count the stand-in shows")
        self.assertEqual(seen["leds"][-1], {"7": 255}, "row 0, bit 7: row * 8 + bit")
        self.assertEqual(seen["status"][0]["state"], "running", "a page that comes later gets the status first")
        m = self.machines[0]
        self.assertEqual((m.fw.bss.version, m.internal), ("0102", None), "no NAND kept: the machine makes a new one")

    def test_a_display_switched_off_shows_nothing(self):
        self.boot()
        m = self.machines[0]
        m.lcd.on = False
        seen = self.events(lambda s: s.get("display") and base64.b64decode(s["display"][-1])[:14] == b" " * 14)
        self.assertEqual(base64.b64decode(seen["display"][-1])[:14], b" " * 14)

    def test_never_runs_faster_than_the_device(self):
        self.request("POST", "/firmware", body=files())
        start = time.monotonic()
        self.request("POST", "/start", body=b"{}")
        time.sleep(0.5)
        self.request("POST", "/stop")
        device_s = self.machines[0].time_ns / 1e9
        self.assertLessEqual(device_s, time.monotonic() - start + 0.05)
        self.assertEqual(self.emu.status["state"], "stopped")

    def test_the_speed_is_reported_every_second(self):
        self.boot()
        seen = self.events(lambda s: any(x["speed"] is not None for x in s.get("status", [])), timeout=4)
        speed = [x["speed"] for x in seen["status"] if x["speed"] is not None][0]
        self.assertGreater(speed, 0.2, "the stand-in costs nothing: near 1 unless the computer is very busy")
        self.assertLessEqual(speed, 1.05, "paced: never faster than the device")

    def test_midi_out_is_taken_every_step(self):
        self.boot()
        m = self.machines[0]
        self.wait_for(lambda: m.steps >= 5)
        self.request("POST", "/stop")
        self.assertEqual(m.drained, m.steps, "chip.tx does not grow while no page takes the MIDI")

    def test_the_status_says_when_the_main_loop_began(self):
        self.boot_after = 10
        self.request("POST", "/firmware", body=files())
        _, started = self.request("POST", "/start", body=b"{}")
        self.assertEqual(started["booted"], False)
        self.wait_for(lambda: self.emu.status["booted"])
        self.request("POST", "/start", body=b"{}")
        self.assertEqual(self.emu.status["booted"], False, "a restart starts the wait again")

    def test_a_core_that_cannot_be_built_is_named_in_the_answer_and_the_status(self):
        def no_compiler(fw, internal):
            raise native.NoCompiler("no C compiler found (tried /nowhere/cc); set CC")

        self.emu.factory = no_compiler
        self.request("POST", "/firmware", body=files())
        with contextlib.redirect_stderr(io.StringIO()) as log:
            r, body = self.request("POST", "/start", body=b"{}")
        self.assertEqual((r.status, body["error"]), (500, MISSING_COMPILER))
        self.assertIn("C-Compiler installieren oder CC setzen", MISSING_COMPILER)
        status = self.request("GET", "/status")[1]
        self.assertEqual((status["state"], status["error"]), ("loaded", MISSING_COMPILER))
        self.assertIn("/nowhere/cc", log.getvalue(), "what the build said goes to the log")
        self.emu.factory = self.factory
        r, status = self.request("POST", "/start", body=b"{}")
        self.assertEqual((r.status, status["state"], status["error"]), (200, "running", None))

    def test_a_build_that_fails_is_named_and_not_taken_for_a_missing_compiler(self):
        def broken_build(fw, internal):
            raise native.BuildError("cl failed for sh3.c:\nsh3.c(1): error C2143: syntax error")

        self.emu.factory = broken_build
        self.request("POST", "/firmware", body=files())
        with contextlib.redirect_stderr(io.StringIO()) as log:
            r, body = self.request("POST", "/start", body=b"{}")
        text = "Der SH-3-Kern ließ sich nicht bauen: cl failed for sh3.c."
        self.assertEqual((r.status, body["error"]), (500, text))
        self.assertEqual(self.request("GET", "/status")[1]["error"], text)
        self.assertIn("error C2143", log.getvalue(), "what the compiler said goes to the log")

    def test_a_check_whose_core_cannot_be_built_says_so_before_any_start(self):
        for error, text in ((native.NoCompiler("no C compiler found (tried /nowhere/cc); set CC"), MISSING_COMPILER),
                            (native.BuildError("cl failed for sh3.c:\nsh3.c(1): error C2143: syntax error"),
                             "Der SH-3-Kern ließ sich nicht bauen: cl failed for sh3.c.")):
            def checker(*args, boot_nand=None, progress=None):
                raise error

            self.emu.checker = checker
            with self.subTest(error=type(error).__name__), contextlib.redirect_stderr(io.StringIO()) as log:
                r, body = self.request("POST", "/check", body=files() * 2)
                self.assertEqual((r.status, body["error"]), (500, text))
                self.assertIn(str(error).splitlines()[-1], log.getvalue(), "what the build said goes to the log")
        self.assertEqual(self.request("GET", "/status")[1]["state"], "empty", "nothing started")

    def test_in_the_android_app_the_device_stands_still_during_a_check_with_its_nand_saved(self):
        self.boot()
        m, saves, moved, saved = self.machines[0], [], {}, {}

        def steps_within(seconds):
            before, end = m.steps, time.monotonic() + seconds
            while m.steps == before and time.monotonic() < end:
                time.sleep(0.01)
            return m.steps - before

        def checker(*args, boot_nand=None, progress=None):
            time.sleep(0.2)
            moved[self.emu.pause_for_check] = steps_within(0.3 if self.emu.pause_for_check else 20)
            saved[self.emu.pause_for_check] = len(saves)
            cachefiles._memory[("test", "x")] = b"snapshot"
            return {"ok": True, "checks": []}

        self.addCleanup(cachefiles.forget)
        self.emu.checker = checker
        self.request("POST", "/check", body=files() * 2)
        self.assertGreater(moved[False], 0, "on the desktop it runs on")
        self.assertIn(("test", "x"), cachefiles._memory)
        self.emu.pause_for_check = True
        with unittest.mock.patch.object(self.emu, "save_nand", saves.append):
            self.request("POST", "/check", body=files() * 2)
        self.assertGreater(saved[True], 0, "the NAND is on disk before the check")
        self.assertEqual(moved[True], 0)
        self.assertEqual(cachefiles._memory, {})
        self.assertGreater(steps_within(20), 0)
        self.assertEqual(self.emu.status["state"], "running")

    def test_another_failure_to_start_is_a_500_with_its_text(self):
        def broken(fw, internal):
            raise RuntimeError("kaputt")

        self.emu.factory = broken
        self.request("POST", "/firmware", body=files())
        r, body = self.request("POST", "/start", body=b"{}")
        self.assertEqual((r.status, body["error"]), (500, "Emulator konnte nicht starten: kaputt"))

    def test_controls_become_calls_on_the_machine(self):
        self.boot()
        for cmd in [{"kind": "button", "row": 9, "column": 5, "down": True}, {"kind": "button", "row": 9, "column": 5, "down": False},
                    {"kind": "knob", "index": 3, "value": 1023}, {"kind": "knob", "index": 6, "value": 0},
                    {"kind": "encoder", "index": 0, "delta": -2}, {"kind": "effect", "value": 15},
                    {"kind": "power", "down": False}]:
            r, body = self.request("POST", "/input", body=json.dumps(cmd).encode())
            self.assertEqual(r.status, 200, body)
        m = self.machines[0]
        self.wait_for(lambda: len(m.calls) == 6)
        self.assertEqual(m.calls, [("press", (9, 5), True), ("press", (9, 5), False), ("knob", (0, 3), 1023),
                                   ("knob", (1, 2), 0), ("dial", -2), ("effect", 15)])
        self.assertEqual(self.emu.status["state"], "running", "letting go of the power switch does nothing")

    def test_a_click_reaches_the_machine_as_a_press_held_for_a_while(self):
        """A click on the page sends its press and its release back to back. Given to the machine in the same step, the
        OS would never see the key down; each state of a key lasts KEY_HOLD_NS of device time, the inputs keep their order."""
        self.boot()
        m = self.machines[0]
        self.wait_for(lambda: m.steps >= 2)
        for cmd in [{"kind": "button", "row": 11, "column": 4, "down": True}, {"kind": "button", "row": 11, "column": 4, "down": False},
                    {"kind": "button", "row": 11, "column": 4, "down": True}, {"kind": "knob", "index": 3, "value": 7},
                    {"kind": "button", "row": 11, "column": 4, "down": False}]:
            self.assertEqual(self.request("POST", "/input", body=json.dumps(cmd).encode())[0].status, 200)
        self.wait_for(lambda: len(m.calls) == 5)
        self.assertEqual(m.calls, [("press", (11, 4), True), ("press", (11, 4), False), ("press", (11, 4), True),
                                   ("knob", (0, 3), 7), ("press", (11, 4), False)], "in the order they came")
        times = [t for t, _, _ in m.pressed]
        self.assertTrue(all(b - a >= KEY_HOLD_NS for a, b in zip(times, times[1:])), times)

    def test_controls_out_of_range_are_refused_in_german(self):
        self.boot()
        refused = {
            json.dumps({"kind": "button", "row": 16, "column": 0, "down": True}): "button: row muss zwischen 0 und 15 liegen.",
            json.dumps({"kind": "button", "row": 9, "column": 6, "down": True}): "button: column muss zwischen 0 und 5 liegen.",
            json.dumps({"kind": "button", "row": 9, "column": 5, "down": 1}): "button: down muss ja oder nein sein.",
            json.dumps({"kind": "knob", "index": 14, "value": 0}): "knob: index muss zwischen 0 und 13 liegen.",
            json.dumps({"kind": "knob", "index": 0, "value": 1024}): "knob: value muss zwischen 0 und 1023 liegen.",
            json.dumps({"kind": "encoder", "index": 1, "delta": 1}): "encoder: index muss 0 sein, die ESX-1 hat einen Drehgeber.",
            json.dumps({"kind": "encoder", "index": False, "delta": 1}): "encoder: index muss 0 sein, die ESX-1 hat einen Drehgeber.",
            json.dumps({"kind": "encoder", "index": 0.0, "delta": 1}): "encoder: index muss 0 sein, die ESX-1 hat einen Drehgeber.",
            json.dumps({"kind": "encoder", "index": 0, "delta": 17}): "encoder: delta muss zwischen -16 und 16 liegen.",
            json.dumps({"kind": "effect", "value": 16}): "effect: value muss zwischen 0 und 15 liegen.",
            json.dumps({"kind": "pad", "index": 0, "down": True}): "Unbekanntes Bedienelement.",
            json.dumps([]): "Eine Eingabe ist ein Objekt.",
        }
        for cmd, text in refused.items():
            r, body = self.request("POST", "/input", body=cmd.encode())
            self.assertEqual((r.status, body["error"]), (400, text), cmd)
        self.assertEqual(self.request("POST", "/input", body=b"{not json")[0].status, 400)
        self.assertEqual(self.machines[0].calls, [])

    def test_controls_need_a_running_device(self):
        self.request("POST", "/firmware", body=files())
        r, body = self.request("POST", "/input", body=b'{"kind": "knob", "index": 0, "value": 1}')
        self.assertEqual((r.status, body["error"]), (400, "Die ESX-1 läuft nicht."))

    def test_the_power_switch_turns_the_device_off_and_on(self):
        self.boot()
        self.wait_for(lambda: self.machines[0].steps >= 3)
        seen = self.events(lambda s: any(x["state"] == "off" for x in s.get("status", [])),
                           then=lambda: self.request("POST", "/input", body=b'{"kind": "power", "down": true}'))
        self.assertEqual(seen["leds"][-1], {}, "the LEDs go out")
        self.assertEqual(base64.b64decode(seen["display"][-1])[:14], b" " * 14, "the display goes blank")
        self.assertEqual(self.emu.status["state"], "off")
        r, body = self.request("POST", "/input", body=b'{"kind": "power", "down": false}')
        self.assertEqual((r.status, self.emu.status["state"]), (200, "off"), "letting go of the switch that turned it off does nothing")
        later = self.events(lambda s: "leds" in s)
        self.assertEqual(base64.b64decode(later["display"][-1])[:14], b" " * 14, "a page that comes later sees it blank too")
        r, body = self.request("POST", "/input", body=b'{"kind": "button", "row": 9, "column": 5, "down": true}')
        self.assertEqual(r.status, 400)
        self.request("POST", "/input", body=b'{"kind": "power", "down": true}')
        self.assertEqual(self.emu.status["state"], "running")
        self.assertEqual(len(self.machines), 2, "switching on boots a fresh device")

    def test_the_state_never_becomes_hung(self):
        self.emu.hang_s = 0.1
        self.boot()
        m = self.machines[0]
        while m.steps < 40:
            time.sleep(0.01)
        self.assertEqual(self.emu.status["state"], "running", "no sign of life is known for the ESX-1, so none is missed")

    def test_a_sign_of_life_that_stops_would_report_a_hang(self):
        """A sign of life (alive) that stops counting turns the state to "hung" after hang_s, with the message."""
        self.emu.hang_s = 0.1
        with unittest.mock.patch.object(Emulator, "alive", staticmethod(lambda m: min(m.steps, 3))):
            self.boot()
            seen = self.events(lambda s: any(x["state"] == "hung" for x in s.get("status", [])))
        hung = [x for x in seen["status"] if x["state"] == "hung"][0]
        self.assertIn("hängt vermutlich", hung["error"])

    def test_a_fault_of_the_firmware_stops_the_device_and_says_where(self):
        self.fault_after = 3
        self.boot()
        seen = self.events(lambda s: any(x["state"] == "crashed" for x in s.get("status", [])))
        crashed = [x for x in seen["status"] if x["state"] == "crashed"][0]
        self.assertEqual(crashed["error"], "CPU-Fehler: Code 0xe0 bei 0x0c0cbce4, Adresse 0x0c000001.")

    def test_the_halts_of_the_firmware_read_as_german_sentences(self):
        self.assertEqual(server_module.assert_text({"kind": "halt", "code": "dsp_halt", "pc": "0x0c0881c4", "addr": "0x0c0881b0"}),
                         "Die Firmware hält an: dsp_halt bei 0x0c0881c4.")
        self.assertEqual(server_module.assert_text({"kind": "double", "code": "0x1e0", "pc": "0x0c000000", "addr": "0x0"}),
                         "Doppelter CPU-Fehler, am Gerät ein Neustart: Code 0x1e0 bei 0x0c000000, Adresse 0x0.")


class NandTest(Service):
    """The internal NAND as a file (machine.nand_store), here an 8 MiB one: what the start and the firmware change is
    written back every second while it runs and when it stops."""

    def emulator(self, factory):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.size = len(ssfdc.Image(SMALL).raw)
        self.store = FlashStore(Path(self.tmp.name) / "nand", machine.NAND_FILE, self.size)

        def made(fw, internal):                 # without a file, a new NAND from the firmware (Machine.internal_image)
            return factory(fw, internal if internal is not None else machine.Machine.internal_image(fw, SMALL, global_defaults=False))
        return Emulator(made, nand_store=self.store)

    def kept(self):
        return ssfdc.Image.load(self.store.path.read_bytes())

    def test_what_the_firmware_writes_is_in_the_file_within_a_second_and_when_it_stops(self):
        self.boot()
        m = self.machines[0]
        self.assertFalse(self.store.path.exists(), "a new NAND is only written once something changed it")
        m.write_at = m.steps + 2
        self.wait_for(lambda: self.store.path.exists(), timeout=2.5)
        self.assertEqual(self.store.path.read_bytes(), bytes(m.internal.image.raw))
        m.internal.image.raw[6000] ^= 0xFF
        m.internal.dirty = True
        self.request("POST", "/stop")
        self.assertEqual(self.store.path.read_bytes(), bytes(m.internal.image.raw), "the last change, saved on stop")
        self.assertEqual(self.request("POST", "/start", body=b"{}")[0].status, 200)
        self.assertEqual(bytes(self.machines[1].internal.image.raw), bytes(m.internal.image.raw), "the next start boots from it")

    def test_a_kept_nand_gets_the_os_of_the_loaded_files_and_keeps_it(self):
        old = parts(files(os_version="0101"))
        self.store.save(machine.Machine.internal_image(old, SMALL, global_defaults=False).raw)
        self.boot(files(os_version="0102"))
        self.request("POST", "/stop")
        self.assertEqual(self.kept().read(0, 0x1000), parts(files()).os_sectors(), "the start put the loaded OS in")
        before = self.store.path.read_bytes()
        self.request("POST", "/start", body=b"{}")
        self.request("POST", "/stop")
        self.assertEqual(self.store.path.read_bytes(), before, "an ordinary start writes nothing")

    def test_a_nand_file_of_another_size_is_left_alone_and_the_start_says_why(self):
        self.store.path.write_bytes(b"short")
        self.request("POST", "/firmware", body=files())
        r, body = self.request("POST", "/start", body=b"{}")
        self.assertEqual(r.status, 400)
        self.assertIn("hat 5 Byte", body["error"])
        self.assertIn("nicht überschrieben", body["error"])
        self.assertEqual(self.store.path.read_bytes(), b"short")

    def test_a_reset_starts_from_a_new_nand_and_keeps_the_old_one(self):
        own = machine.Machine.internal_image(parts(files()), SMALL, global_defaults=False)
        own.write(machine.PATTERN_SECTOR, b"\x21" * ssfdc.PAGE)
        self.store.save(own.raw)
        self.boot()
        r, status = self.request("POST", "/reset", body=b"{}")
        self.assertEqual((r.status, status["state"]), (200, "running"))
        read = [m.internal.image.read(machine.PATTERN_SECTOR, 1) for m in self.machines]
        self.assertEqual(read, [b"\x21" * ssfdc.PAGE, b"\xff" * ssfdc.PAGE])
        self.assertEqual(self.store.backup.read_bytes(), bytes(own.raw))

    def test_a_nand_that_cannot_be_saved_is_named_in_the_status(self):
        self.boot()
        m = self.machines[0]
        with unittest.mock.patch.object(self.store, "save", side_effect=PermissionError(13, "Zugriff verweigert")):
            m.write_at = m.steps + 2
            self.wait_for(lambda: self.emu.status["error"] is not None, timeout=2.5)
        self.assertEqual(self.emu.status["error"], "Das NAND konnte nicht gespeichert werden: Zugriff verweigert")
        self.assertTrue(m.internal.dirty, "tried again later")

    def test_the_export_check_boots_its_start_scenarios_from_the_nand_file(self):
        kept = machine.Machine.internal_image(parts(files()), SMALL, global_defaults=False).raw
        self.store.save(kept)
        calls = []
        self.emu.checker = lambda *args, boot_nand=None, progress=None: calls.append(boot_nand) or {"ok": True, "checks": []}
        self.assertEqual(self.request("POST", "/check", body=files() * 2)[0].status, 200)
        self.assertEqual(calls, [bytes(kept)], "the user's own NAND, as the device has it")
        self.assertEqual(self.store.path.read_bytes(), bytes(kept), "and the file stays as it is")

    def test_an_update_in_the_last_run_stays_in_the_nand_file(self):
        """The start does not put the loaded OS back over what ND VerUp wrote (RestartAfterUpdateTest)."""
        self.boot(files())
        self.request("POST", "/stop")
        new = parts(files(os_version="0103"))
        m = self.machines[0]
        m.internal.image.write(0, new.os_sectors())          # what ND VerUp does, in the last run
        self.store.save(m.internal.image.raw)
        self.request("POST", "/start", body=b"{}")
        self.request("POST", "/stop")
        self.assertEqual(self.machines[1].fw.bss.version, "0103")
        self.assertEqual(self.kept().read(0, 0x1000), new.os_sectors())


class UploadedNandTest(Service):
    """POST /nand without a NAND file (tests and tools): the next start boots from it."""

    def test_an_uploaded_nand_is_what_the_next_start_boots_from(self):
        image = machine.Machine.internal_image(parts(files()), machine.INTERNAL_DEVICE, global_defaults=False)
        self.request("POST", "/firmware", body=files())
        seen = self.events(lambda s: s.get("nand"), then=lambda: self.assertEqual(
            self.request("POST", "/nand", body=bytes(image.raw))[0].status, 200))
        self.assertEqual(seen["nand"], [{"loaded": True}])
        self.assertEqual(self.request("POST", "/start", body=b"{}")[0].status, 200)
        self.assertEqual(bytes(self.machines[0].internal.image.raw), bytes(image.raw))


class CardServiceTest(Http, unittest.TestCase):
    """The /sd routes, over a SmartMedia folder in a temporary directory."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name) / "sm"
        self.machines = []
        self.opened = []
        self.store = CardStore(self.root, opener=self.opened.append)

        def factory(fw, internal):
            m = FakeMachine(fw, internal)
            self.machines.append(m)
            return m

        known = unittest.mock.patch.object(server_module, "identify", lambda fw: types.SimpleNamespace())
        known.start()
        self.addCleanup(known.stop)
        self.server, _, self.emu = serve(0, token=TOKEN, origins={ORIGIN}, emulator=Emulator(factory, cards=self.store))
        self.port = self.server.server_address[1]
        threading.Thread(target=self.server.serve_forever, args=(POLL_S,), daemon=True).start()

    def tearDown(self):
        self.emu.stop()
        self.server.shutdown()
        self.server.server_close()
        self.store.close()
        for where, dirs, names in os.walk(self.tmp.name):
            for n in dirs:
                os.chmod(os.path.join(where, n), 0o755)
            for n in names:
                os.chmod(os.path.join(where, n), 0o644)
        self.tmp.cleanup()

    @property
    def card(self):
        return self.root / "card"

    def test_every_route_needs_the_token_the_page_origin_and_the_host(self):
        for method, path in [("GET", "/sd"), ("POST", "/sd/insert"), ("POST", "/sd/eject"), ("POST", "/sd/open"), ("POST", "/sd/system")]:
            self.assertEqual(self.request(method, path, token=None)[0].status, 401, (method, path))
            self.assertEqual(self.request(method, path, origin="https://example.com")[0].status, 403, (method, path))
            self.assertEqual(self.request(method, path, host="evil.example:80")[0].status, 403, (method, path))
        self.assertEqual(self.request("GET", "/sd")[0].status, 200)
        self.assertEqual(self.request("GET", "/sd/files")[0].status, 404, "the folder is browsed in the file manager")
        self.assertEqual(self.request("POST", "/sd/card")[0].status, 404, "no lock switch and no faults")

    def test_without_a_card_folder_the_routes_say_so(self):
        server, _, _ = serve(0, token=TOKEN, origins={ORIGIN}, emulator=Emulator(lambda fw, internal: FakeMachine(fw, internal)))
        threading.Thread(target=server.serve_forever, args=(POLL_S,), daemon=True).start()
        self.port, kept = server.server_address[1], self.port
        try:
            r, body = self.request("GET", "/sd")
            self.assertEqual(r.status, 404)
            self.assertIn("Kartenordner", body["error"])
            self.assertEqual(self.request("POST", "/sd/insert")[0].status, 404)
            # no body: the answer comes before it is read, and 2 MiB unread would break the connection under Windows
            self.assertEqual(self.request("POST", "/sd/system")[0].status, 404)
        finally:
            server.shutdown()
            server.server_close()
            self.port = kept
        with self.assertRaises(Conflict):
            Emulator().put_system(UPDATE)

    def test_the_card_starts_out_of_the_slot_with_an_empty_folder(self):
        r, state = self.request("GET", "/sd")
        self.assertEqual(r.status, 200)
        self.assertEqual(state, {"available": True, "folder": str(self.card), "inserted": False, "running": False,
                                 "busy": False, "error": None, "card": None, "stats": None})
        self.assertEqual(list(self.card.iterdir()), [])
        self.assertIsNone(self.request("GET", "/status")[1]["card"])

    def test_open_shows_the_folder_in_the_file_manager(self):
        r, body = self.request("POST", "/sd/open")
        self.assertEqual((r.status, body["folder"]), (200, str(self.card)))
        self.assertEqual(self.opened, [self.card])

    def test_a_card_has_no_options(self):
        for bad in (b'{"writeProtect": true}', b"[1]", b"[]", b"{not json"):
            self.assertEqual(self.request("POST", "/sd/insert", body=bad)[0].status, 400, bad)
        self.assertEqual(self.request("POST", "/sd/insert", body=b'{"x": 1}')[1]["error"], "Die SmartMedia-Karte hat keine Optionen.")
        self.assertFalse(self.request("GET", "/sd")[1]["inserted"])
        r, state = self.request("POST", "/sd/insert", body=b"{}")
        self.assertEqual((r.status, state["inserted"], state["card"]), (200, True, {"mib": 64}))

    def test_the_card_goes_into_the_machine_with_the_folder_as_its_files(self):
        (self.card / "USER.ESX").write_bytes(b"song" * 100)
        self.assertEqual(self.request("POST", "/sd/insert")[0].status, 200)
        self.assertEqual(self.request("GET", "/status")[1]["card"], {"name": "SmartMedia-Karte"})
        self.boot()
        m = self.machines[0]
        self.assertIs(m.card.image, self.store.image, "the machine got the card")
        self.assertEqual(fat12.open_card(m.card.image).read("USER.ESX"), b"song" * 100)

    def test_the_card_goes_in_and_out_while_the_device_runs(self):
        self.boot()
        m = self.machines[0]
        self.assertIsNone(m.card)
        r, state = self.request("POST", "/sd/insert")
        self.assertEqual((r.status, state["inserted"], state["running"]), (200, True, True))
        self.assertIsNotNone(m.card, "the running machine got the card")
        self.assertEqual(self.request("GET", "/status")[1]["card"], {"name": "SmartMedia-Karte"})
        r, state = self.request("POST", "/sd/eject")
        self.assertEqual((r.status, state["inserted"]), (200, False))
        self.assertIsNone(m.card, "the machine lost it")
        self.assertIsNone(self.request("GET", "/status")[1]["card"])

    def test_what_the_firmware_wrote_is_in_the_folder_after_the_card_comes_out(self):
        self.request("POST", "/sd/insert")
        self.boot()
        fat12.open_card(self.machines[0].card.image).write("USER.ESX", b"saved")
        self.assertEqual(self.request("POST", "/sd/eject")[0].status, 200)
        self.assertEqual((self.card / "USER.ESX").read_bytes(), b"saved")
        self.assertIsNone(self.request("GET", "/sd")[1]["error"])

    def test_a_card_right_after_a_firmware_write_is_reported_busy(self):
        self.request("POST", "/sd/insert")
        self.boot()
        m = self.machines[0]
        seen = self.events(lambda s: any(x["written"] == 1 and x["busy"] for x in s.get("sd", [])), then=lambda: (
            m.card.log.append(("program", 64)), m.card.image.touch()))
        self.assertTrue(any(x["written"] == 1 and x["busy"] for x in seen["sd"]), "the page hears about card writes")
        state = self.request("GET", "/sd")[1]
        self.assertEqual((state["busy"], state["stats"]), (True, {"written": 1}))

    def test_stopping_the_device_writes_the_card_back(self):
        self.request("POST", "/sd/insert")
        self.boot()
        image = self.machines[0].card.image
        fat12.open_card(image).write("USER.ESX", b"on stop")
        image.touch()
        self.request("POST", "/stop")
        self.assertEqual((self.card / "USER.ESX").read_bytes(), b"on stop")

    def test_the_os_update_goes_into_the_card_root_and_the_card_goes_in(self):
        self.assertEqual(self.request("POST", "/sd/system", body=b"\0" * 10)[0].status, 400, "only a whole .BSS")
        r, body = self.request("POST", "/sd/system", body=korg(b"BDS\0", 0x200000))
        self.assertEqual((r.status, body["error"]), (400, "Die .BSS-Datei ist eine BDS-Datei, keine BSS-Datei."))
        broken = bytearray(UPDATE)
        broken[0x100] ^= 1
        r, body = self.request("POST", "/sd/system", body=bytes(broken))
        self.assertEqual(r.status, 400)
        self.assertIn("beschädigt", body["error"])
        r, body = self.request("POST", "/sd/system", body=korg(b"BSS ", 0x200000, "0103", 3, model=0x72))
        self.assertEqual((r.status, body["error"]), (400, "Das ist keine Firmware der ESX-1 (Modell 0x72)."),
                         "the OS of another Korg model, as POST /firmware refuses it")
        self.assertEqual(self.request("POST", "/sd/system", body=b"\0", headers={"Content-Length": str(0x200001)})[0].status, 413)
        self.assertEqual(list(self.card.iterdir()), [])
        r, state = self.request("POST", "/sd/system", body=UPDATE)
        self.assertEqual((r.status, state["inserted"], state["system"]), (200, True, "SYSTEM.BSS"))
        self.assertEqual((self.card / "SYSTEM.BSS").read_bytes(), UPDATE)
        self.assertEqual(fat12.open_card(self.store.image).read("SYSTEM.BSS"), UPDATE, "on the card the update reads")
        self.assertEqual(self.request("GET", "/status")[1]["card"], {"name": "SmartMedia-Karte"})

    def test_a_new_update_reaches_the_running_device_and_the_one_before_is_kept(self):
        (self.card / "USER.ESX").write_bytes(b"song")
        newer = korg(b"BSS ", 0x200000, "0104", 4)
        self.request("POST", "/sd/insert")
        self.boot()
        m = self.machines[0]
        r, state = self.request("POST", "/sd/system", body=UPDATE)
        self.assertEqual((r.status, state["inserted"], state["running"]), (200, True, True))
        r, state = self.request("POST", "/sd/system", body=newer)
        self.assertEqual(r.status, 200)
        self.assertEqual(fat12.open_card(m.card.image).read("SYSTEM.BSS"), newer, "the running machine got the card again")
        self.assertEqual((self.card / "SYSTEM.BSS").read_bytes(), newer)
        self.assertEqual((self.card / "vorher" / "SYSTEM-vorher.BSS").read_bytes(), UPDATE)
        self.assertEqual((self.card / "USER.ESX").read_bytes(), b"song")
        self.assertEqual(sorted(name for name, _ in fat12.open_card(m.card.image).files()), ["SYSTEM.BSS", "USER.ESX"],
                         "the kept one is in a subfolder, which never reaches the card")

    def test_another_bss_in_the_folder_is_named_and_left_where_it_is(self):
        (self.card / "esx0102n.bss").write_bytes(b"mine")
        r, body = self.request("POST", "/sd/system", body=UPDATE)
        self.assertEqual(r.status, 400)
        self.assertIn("esx0102n.bss", body["error"])
        self.assertEqual([p.name for p in self.card.iterdir()], ["esx0102n.bss"])
        self.assertEqual((self.card / "esx0102n.bss").read_bytes(), b"mine")

    def test_a_refused_update_leaves_the_card_in_the_running_device(self):
        (self.card / "ESX0102N.BSS").write_bytes(b"mine")
        self.request("POST", "/sd/insert")
        self.boot()
        m = self.machines[0]
        image = m.card.image
        r, body = self.request("POST", "/sd/system", body=UPDATE)
        self.assertEqual((r.status, body["error"]), (400, "Im Kartenordner darf nur SYSTEM.BSS als .BSS liegen. Weitere "
                                                           "Dateien: ESX0102N.BSS"))
        state = self.request("GET", "/sd")[1]
        self.assertEqual((state["inserted"], state["running"]), (True, True))
        self.assertIs(m.card.image, image, "the card was never taken out")
        self.assertEqual([p.name for p in self.card.iterdir()], ["ESX0102N.BSS"])

    def test_a_folder_too_big_for_the_card_is_refused(self):
        with open(self.card / "big.bin", "wb") as f:
            f.truncate(65 * 1024 * 1024)
        r, body = self.request("POST", "/sd/insert")
        self.assertEqual(r.status, 400)
        self.assertIn("größer als die Karte (64 MiB)", body["error"])
        self.assertFalse(self.request("GET", "/sd")[1]["inserted"])


class UnpacedTest(Service):
    """--unthrottled (for tests): as fast as the CPU goes, with the device time in the status."""

    def emulator(self, factory):
        return Emulator(factory, pace=False)

    def test_runs_ahead_of_the_device_and_reports_its_time(self):
        self.request("POST", "/firmware", body=files())
        start = time.monotonic()
        self.request("POST", "/start", body=b"{}")
        deadline = time.monotonic() + 3
        while self.emu.status["device_ms"] < 2000 and time.monotonic() < deadline:
            time.sleep(0.01)
        wall = time.monotonic() - start
        self.request("POST", "/stop")
        self.assertGreaterEqual(self.emu.status["device_ms"], 2000, "two device seconds passed")
        self.assertLess(wall, 1.5, f"in {wall:.2f} s of wall time: not paced")


class RestartAfterUpdateTest(Service):
    """An update from the card (ND VerUp, DSPVerUp) rewrites the OS or the DSP program in the internal NAND; the next
    start runs that, not the files loaded first, and does not write them back over it."""

    def emulator(self, factory):
        def made(fw, internal):
            return factory(fw, internal if internal is not None else machine.Machine.internal_image(fw, SMALL, global_defaults=False))
        return Emulator(made, pace=False)

    def run_update(self, os_sectors=None, dsp_sectors=None):
        """Load and start the files, then do to the NAND what an update from the card would."""
        self.boot(files())
        self.emu.stop()
        image = self.machines[0].internal.image
        if os_sectors is not None:
            image.write(0, os_sectors)
        if dsp_sectors is not None:
            image.write(0x1000, dsp_sectors)

    def test_a_restart_after_an_nd_verup_runs_the_new_os_and_says_which(self):
        new = parts(files(os_version="0103"))
        self.run_update(os_sectors=new.os_sectors())
        r, status = self.request("POST", "/start", body=b"{}")
        self.assertEqual(r.status, 200)
        self.assertEqual(self.machines[1].fw.bss.sha256, new.bss.sha256)
        self.assertEqual((status["firmware"]["versions"]["os"], status["firmware"]["sha256"]["os"]), ("1.03", new.bss.sha256))
        self.assertEqual(status["firmware"]["sha256"]["bootloader"], parts(files()).bfs.sha256, "the bootloader stays")

    def test_a_restart_after_a_dsp_update_runs_the_new_dsp_program(self):
        new = parts(files(dsp_version="0103"))
        self.run_update(dsp_sectors=new.dsp_sectors())
        _, status = self.request("POST", "/start", body=b"{}")
        self.assertEqual(self.machines[1].fw.bds.sha256, new.bds.sha256)
        self.assertEqual(status["firmware"]["versions"], {"bootloader": "1.01", "os": "1.02", "dsp": "1.03"})

    def test_a_restart_without_an_update_runs_the_same_files(self):
        self.run_update()
        self.request("POST", "/start", body=b"{}")
        self.assertEqual(self.machines[1].fw.bss.sha256, parts(files()).bss.sha256)

    def test_an_os_the_profile_does_not_know_is_not_taken(self):
        self.run_update(os_sectors=parts(files(os_version="0103")).os_sectors())

        def unknown(fw):
            raise ProfileError("main_loop fehlt.")

        with unittest.mock.patch.object(server_module, "identify", unknown):
            self.request("POST", "/start", body=b"{}")
        self.assertEqual(self.machines[1].fw.bss.version, "0102")

    def test_a_half_written_update_is_not_taken(self):
        half = bytearray(parts(files(os_version="0103")).os_sectors())
        half[0x100000:] = b"\xff" * (len(half) - 0x100000)
        self.run_update(os_sectors=bytes(half))
        self.request("POST", "/start", body=b"{}")
        self.assertEqual(self.machines[1].fw.bss.version, "0102", "the loaded files stay in charge")

    def test_loading_files_beats_an_update_of_the_run_before(self):
        self.run_update(os_sectors=parts(files(os_version="0103")).os_sectors())
        self.boot(files(os_version="0104"))
        self.assertEqual(self.machines[1].fw.bss.version, "0104")


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class ProcessTest(unittest.TestCase):
    """The service as its own process: service.json, a start without a C compiler, the way out."""

    def start(self, tmp, env=None, extra=()):
        port = free_port()
        proc = subprocess.Popen([sys.executable, str(Path(server_module.__file__)), "--port", str(port),
                                 "--sm-dir", str(Path(tmp) / "sm"), "--nand-dir", str(Path(tmp) / "nand"), *extra],
                                env={**os.environ, "ESX_EMU_TOKEN": TOKEN, **(env or {})},
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, encoding="utf-8")
        self.addCleanup(lambda: (proc.poll() is None and proc.kill(), proc.wait(20), proc.stdout.close(), proc.stderr.close()))
        announce = Path(tmp) / "sm" / "service.json"
        deadline = time.monotonic() + 30
        while time.monotonic() < deadline:
            try:
                return proc, port, json.loads(announce.read_text())
            except (OSError, ValueError):
                if proc.poll() is not None:
                    self.fail(f"the service ended: {proc.stderr.read()}")
                time.sleep(0.05)
        self.fail("no service.json")

    def test_the_service_announces_itself_in_the_smartmedia_folder_for_its_owner_only(self):
        with tempfile.TemporaryDirectory() as tmp:
            proc, port, info = self.start(tmp, {"GELUMPE_APP_VERSION": "9.9.9"})
            self.assertEqual((info["port"], info["token"], info["version"]), (port, TOKEN, "9.9.9"))
            self.assertIsInstance(info["pid"], int)
            if os.name == "posix":
                self.assertEqual(stat.S_IMODE((Path(tmp) / "sm" / "service.json").stat().st_mode), 0o600)
            proc.terminate()
            proc.wait(20)
            out = proc.stdout.read()
            self.assertIn(f"ESX-1-Emulator läuft auf http://127.0.0.1:{port} (App 9.9.9)", out)
            self.assertIn(f"Editor öffnen: http://127.0.0.1:8737/#esx={port}:{TOKEN}", out)
            self.assertIn(f"Das NAND ist die Datei {Path(tmp) / 'nand' / 'esx.nand'}", out)

    def test_it_starts_without_a_c_compiler_and_builds_nothing_at_start(self):
        with tempfile.TemporaryDirectory() as tmp:
            own = Path(tmp) / "temp"
            own.mkdir()
            env = {"CC": str(Path(tmp) / "no-such-cc"), "TEMP": str(own), "TMP": str(own), "TMPDIR": str(own)}
            proc, port, info = self.start(tmp, env)
            self.assertEqual(info["port"], port)
            self.assertFalse((own / "gelumpe-esx").exists(), "no core built or looked for before a start")
            proc.terminate()
            proc.wait(20)
            self.assertIn(f"Achtung: {MISSING_COMPILER}", proc.stderr.read(), "it says so at the start")

    def test_a_cc_that_names_no_program_counts_as_no_compiler(self):
        with unittest.mock.patch.object(native, "library_path", lambda source: Path("/nowhere/sh3.dll")):
            with unittest.mock.patch.dict(os.environ, {"CC": "/nowhere/cc"}):
                self.assertTrue(server_module.core_missing())
            with unittest.mock.patch.dict(os.environ, {"CC": sys.executable}):
                self.assertFalse(server_module.core_missing(), "a program that is there counts, built or not")

    def test_a_core_built_ahead_counts_without_a_compiler(self):
        """The app and the container bring their core (native.prebuilt_path): then no compiler is missing."""
        with tempfile.TemporaryDirectory() as tmp:
            ready = Path(tmp) / "sh3-ready.dll"
            ready.write_bytes(b"")
            with unittest.mock.patch.object(native, "library_path", lambda source: Path("/nowhere/sh3.dll")), \
                    unittest.mock.patch.dict(os.environ, {"CC": "/nowhere/cc"}):
                with unittest.mock.patch.object(native, "prebuilt_path", lambda source: ready):
                    self.assertFalse(server_module.core_missing())
                self.assertTrue(server_module.core_missing(), "without it")

    def test_a_core_built_ahead_is_loaded_at_the_start_and_one_that_does_not_load_is_named(self):
        """core_warning loads the core the app and the container bring: a file under its name that is no library for
        this system is named with what the system said; one that loads says nothing; neither a core nor a compiler is
        MISSING_COMPILER."""
        with tempfile.TemporaryDirectory() as tmp:
            ready = Path(tmp) / native.prebuilt_name(sh3.SOURCE)
            ready.write_bytes(b"no library")
            with unittest.mock.patch.object(native, "prebuilt_path", lambda source: ready):
                with unittest.mock.patch.object(sh3, "_lib", None), \
                        unittest.mock.patch.dict(native._LOADED, clear=True):
                    warning = server_module.core_warning()
                said = f"Der SH-3-Kern {ready.name} lässt sich nicht laden: "
                self.assertTrue((warning or "").startswith(said), warning)
                with unittest.mock.patch.object(sh3, "load", lambda: None):
                    self.assertIsNone(server_module.core_warning())
            with unittest.mock.patch.object(native, "prebuilt_path", lambda source: Path(tmp) / "none.dll"), \
                    unittest.mock.patch.object(native, "library_path", lambda source: Path("/nowhere/sh3.dll")), \
                    unittest.mock.patch.dict(os.environ, {"CC": "/nowhere/cc"}):
                self.assertEqual(server_module.core_warning(), MISSING_COMPILER)

    def test_ephemeral_refuses_a_folder_outside_the_temporary_folder_and_leaves_it_alone(self):
        folder = Path.home() / ".gelumpe-test-ephemeral-esx-must-not-exist"
        run = subprocess.run([sys.executable, str(Path(server_module.__file__)), "--ephemeral", "--sm-dir", str(folder),
                              "--port", "0"], capture_output=True, text=True, encoding="utf-8", timeout=30)
        self.assertEqual(run.returncode, 1, run.stderr)
        self.assertIn("--ephemeral", run.stderr)
        self.assertFalse(folder.exists())

    @unittest.skipIf(os.name == "nt", "Windows has no SIGTERM to send; terminate() ends the process at once there")
    def test_sigterm_takes_the_card_out_into_its_folder_and_withdraws_service_json(self):
        with tempfile.TemporaryDirectory() as tmp:
            proc, port, _ = self.start(tmp)
            conn = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
            conn.request("POST", "/sd/insert", body=b"{}", headers={"Host": f"127.0.0.1:{port}", "X-Emu-Token": TOKEN})
            self.assertEqual(conn.getresponse().status, 200)
            conn.close()
            card = Path(tmp) / "sm" / "card"
            self.assertFalse(os.access(card, os.W_OK), "the folder is the card's while it is in")
            proc.send_signal(signal.SIGTERM)
            self.assertEqual(proc.wait(20), 0)
            self.assertFalse((Path(tmp) / "sm" / "service.json").exists())
            self.assertTrue(os.access(card, os.W_OK), "the card came out")


@unittest.skipIf(os.name == "nt", "the Android app's mode; it ends itself with SIGTERM")
class EmbeddedTest(unittest.TestCase):
    """The service inside the Android app: a home folder of its own, the key in no log and no file."""

    # Calls main() instead of running the file as the app's starter does, so that a test can change the module first.
    START = ("import sys; sys.path.insert(0, sys.argv.pop(1)); "
             "import server; server.http_service.IDLE_S = float(sys.argv.pop(1)); sys.exit(server.main())")

    def start(self, tmp, idle, **more):
        self.port = free_port()
        env = {k: v for k, v in os.environ.items() if not k.startswith(("GELUMPE_", "ESX_"))}
        env |= {"HOME": tmp, "GELUMPE_EMBEDDED": "1", "GELUMPE_JOBS": "1", "ESX_EMU_TOKEN": TOKEN,
                "GELUMPE_SM_DIR": f"{tmp}/sm", "GELUMPE_NAND_DIR": f"{tmp}/nand", "GELUMPE_CACHE_DIR": f"{tmp}/cache", **more}
        proc = subprocess.Popen([sys.executable, "-c", self.START, str(Path(server_module.__file__).parent), str(idle), "--port", str(self.port)],
                                env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8")
        self.addCleanup(lambda: (proc.poll() is None and proc.kill(), proc.wait(20), proc.stdout.close()))
        return proc

    def get(self, path="/status"):
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=30)
        c.request("GET", path, headers={"Origin": "http://tauri.localhost", "X-Emu-Token": TOKEN})
        return c, c.getresponse()

    def status(self):
        deadline = time.monotonic() + 60
        while time.monotonic() < deadline:
            try:
                c, answer = self.get()
                with contextlib.closing(c):
                    return json.loads(answer.read())
            except OSError:
                time.sleep(0.05)
        self.fail("the service does not answer")

    def test_it_tests_the_core_keeps_the_key_to_itself_and_ends_when_idle_but_not_while_a_page_listens(self):
        with tempfile.TemporaryDirectory() as tmp:
            proc = self.start(tmp, 2)
            self.assertEqual(self.status()["selftest"], {"ok": True, "core": sh3.core_id(), "error": None})
            c, _events = self.get("/events")
            time.sleep(4)
            self.assertIsNone(proc.poll(), "a page listens")
            c.close()
            _events.close()
            out = proc.communicate(timeout=40)[0]
            self.assertEqual(proc.returncode, 0, out)
            self.assertNotIn(TOKEN, out)
            self.assertFalse((Path(tmp) / "sm" / "service.json").exists())

    def test_a_core_that_does_not_load_is_in_the_status(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.start(tmp, 60, GELUMPE_NATIVE_DIR=f"{tmp}/base.apk!/lib/arm64-v8a")
            found = self.status()["selftest"]
            self.assertFalse(found["ok"])
            self.assertIn("libgelumpe_sh3.so", found["error"])


if __name__ == "__main__":
    unittest.main()
