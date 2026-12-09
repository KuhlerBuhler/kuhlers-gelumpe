"""check-vsb.py against synthetic files, and rescue.sh's read-back gate against a fake OpenOCD (no Pi, no device)."""
import hashlib, importlib.util, os, re, shutil, stat, subprocess, sys, tempfile, unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(HERE)))
sys.path.insert(0, HERE)  # press2.py imports jt from its own folder
_spec = importlib.util.spec_from_file_location("check_vsb", os.path.join(HERE, "check-vsb.py"))
cv = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(cv)


def vsb(model="red", fill=0):
    data = bytearray([fill]) * cv.VSB_SIZE
    data[0x10:0x13] = b"E2S" if model == "red" else b"E2\0"
    return bytes(data)


class CheckVsb(unittest.TestCase):
    def test_hashes_match_the_patcher(self):
        src = open(os.path.join(ROOT, "src", "patcher.mjs")).read()
        stock = re.search(r'STOCK_SHA256 = "([0-9a-f]{64})"', src).group(1)
        synth = re.search(r'SYNTH_SHA256 = "([0-9a-f]{64})"', src).group(1)
        self.assertEqual(cv.KORG_202, {stock: "red", synth: "blue"})

    def test_wrong_size(self):
        ok, msg = cv.check(b"\0" * 0x200000)
        self.assertFalse(ok)
        self.assertIn("keine SYSTEM.VSB", msg)

    def test_not_electribe(self):
        ok, msg = cv.check(b"\0" * cv.VSB_SIZE)
        self.assertFalse(ok)
        self.assertIn("nicht nach einer Electribe", msg)

    def test_changed_file_is_not_korg(self):
        ok, msg = cv.check(vsb("red", 0x11))
        self.assertFalse(ok)
        self.assertIn("nicht Korgs Original", msg)

    def test_korg_file_and_model(self):
        red, blue = vsb("red"), vsb("blue")
        saved = dict(cv.KORG_202)
        try:
            cv.KORG_202.clear()
            cv.KORG_202.update({hashlib.sha256(red).hexdigest(): "red", hashlib.sha256(blue).hexdigest(): "blue"})
            self.assertTrue(cv.check(red, "red")[0])
            self.assertTrue(cv.check(blue)[0])
            ok, msg = cv.check(red, "blue")
            self.assertFalse(ok)
            self.assertIn("für die rote", msg)
        finally:
            cv.KORG_202.clear()
            cv.KORG_202.update(saved)


FAKE_OC = r'''
import os, re, shutil, sys
log = open("oc.log", "a")
for c in sys.argv[1:]:
    log.write(c + "\n")
    print(">", c)
    if "arm mrc 15 0 2 0 0" in c:
        print(os.environ.get("FAKE_TTB", "0x8001c000"))
    if c == "capture {reg pc}":
        print("pc (/32): " + os.environ.get("FAKE_PC", "0xc0001234"))
    if "load_image" in c and os.environ.get("FAKE_LOADERR") and "0xc0010000" in c:
        print("Error: JTAG error while reading cpsr")
    elif "load_image" in c:
        print("downloaded 65536 bytes in 9.5s (6.7 KiB/s)")
    m = re.search(r"dump_image (\S+) (0x[0-9a-f]+) (\d+)", c)
    if m:
        off, n = int(m.group(2), 16) - 0xC0000000, int(m.group(3))
        data = bytearray(open(os.environ["FAKE_SRC"], "rb").read()[off:off + n])
        bad = 70000 - off  # a flipped bit in the second piece
        if os.environ.get("FAKE_CORRUPT") and 0 <= bad < n:
            data[bad] ^= 0x04
        open(m.group(1), "wb").write(data)
'''
FAKE_SUDO = '''#!/bin/sh
echo "$*" >> sudo.log
case "$*" in
  *openocd*) echo "Info : [omapl138.arm] Examination succeed" ;;
esac
exit 0
'''


class RescueReadback(unittest.TestCase):
    def run_rescue(self, corrupt=False, loaderr=False, ttb=None, pc=None):
        with tempfile.TemporaryDirectory() as d:
            shutil.copy(os.path.join(HERE, "rescue.sh"), d)
            open(os.path.join(d, "oc.py"), "w").write(FAKE_OC)
            bindir = os.path.join(d, "bin")
            os.mkdir(bindir)
            sudo = os.path.join(bindir, "sudo")
            open(sudo, "w").write(FAKE_SUDO)
            os.chmod(sudo, os.stat(sudo).st_mode | stat.S_IEXEC)
            image = os.path.join(d, "image.bin")
            open(image, "wb").write(os.urandom(200 * 1024))  # four 64 KiB pieces, the last one short
            env = dict(os.environ, PATH=bindir + os.pathsep + os.environ["PATH"], FAKE_SRC=image)
            if corrupt:
                env["FAKE_CORRUPT"] = "1"
            if loaderr:
                env["FAKE_LOADERR"] = "1"
            if ttb:
                env.update(FAKE_TTB=ttb, FAKE_PC=pc)
            r = subprocess.run(["bash", os.path.join(d, "rescue.sh"), image], env=env, capture_output=True, text=True,
                               cwd=d)
            self.kills = open(os.path.join(d, "sudo.log")).read().count("pkill openocd")
            return r, open(os.path.join(d, "oc.log")).read()

    def test_good_readback_starts_the_image(self):
        r, log = self.run_rescue(corrupt=False)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("fehlerfrei", r.stdout)
        self.assertIn("reg pc 0xc0000000", log)
        self.assertEqual(log.count("load_image"), 4)
        self.assertIn("Lade Firmware: 4 von 4 (100 %)", r.stdout)
        self.assertIn("Prüfe Firmware: 4 von 4 (100 %)", r.stdout)
        self.assertEqual(self.kills, 1)  # OpenOCD stays for press2.py

    def test_bad_readback_stops_before_start(self):
        r, log = self.run_rescue(corrupt=True)
        self.assertEqual(r.returncode, 3, r.stdout + r.stderr)
        self.assertIn("Kabel prüfen (Wackelkontakt?)", r.stdout)
        self.assertNotIn("reg pc", log)

    def test_lost_connection_while_loading_stops(self):
        r, log = self.run_rescue(loaderr=True)
        self.assertEqual(r.returncode, 4, r.stdout + r.stderr)
        self.assertIn("Verbindung beim Laden verloren", r.stdout)
        self.assertEqual(log.count("load_image"), 2)
        self.assertNotIn("dump_image", log)
        self.assertEqual(self.kills, 2)  # a failed run frees the pins for find-pins.py

    def test_boot_loader_not_done_resumes(self):
        r, log = self.run_rescue(ttb="0x00000000", pc="0x80001000")
        self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
        self.assertIn("capture resume", log)
        self.assertNotIn("mww 0x01c21028", log)
        self.assertNotIn("load_image", log)

    def test_rom_hang_resets_by_watchdog(self):
        r, log = self.run_rescue(ttb="0x00000000", pc="0xfffd45e0")
        self.assertEqual(r.returncode, 5, r.stdout + r.stderr)
        self.assertIn("dump_image", log)  # the readings for a bug report
        self.assertLess(log.index("mww 0x01c21028 0xa5c64000"), log.index("mww 0x01c21028 0xda7e4000"))
        self.assertNotIn("load_image", log)
        self.assertEqual(self.kills, 2)


_spec2 = importlib.util.spec_from_file_location("press2", os.path.join(HERE, "press2.py"))
p2 = importlib.util.module_from_spec(_spec2)
_spec2.loader.exec_module(p2)


class Press2Way(unittest.TestCase):
    """press2.to_question against a fake screen manager: the screens Korg's 2.02 shows (emulator, jtag_keys_probe.py)."""

    def walk(self, model, card=True):
        p2.model = model
        state = {"screen": 1, "page": 0, "keys": []}
        menu_pages = [3, 10, 14]

        def press(k):
            state["keys"].append(k)
            s = state["screen"]
            if k == "menu":
                if s == 1: state["screen"] = 3
                elif s == 14: state["screen"] = 15
                elif s == 15 and card: state["screen"], state["page"] = p2.MODELS[model]["UPDATE_SCREEN"], 0x10000
                elif s == p2.MODELS[model]["UPDATE_SCREEN"]: state["page"] = p2.ASKING
            elif k == "left" and s in menu_pages[:-1]:
                state["screen"] = menu_pages[menu_pages.index(s) + 1]

        return p2.to_question(press, lambda: (state["screen"], state["page"]), say=lambda *_: None), state["keys"]

    def test_both_colours_reach_the_question_without_the_yes(self):
        for model in ("red", "blue"):
            err, keys = self.walk(model)
            self.assertIsNone(err)
            self.assertEqual(keys, ["menu", "left", "left", "menu", "left", "menu", "menu"])

    def test_no_card_stops_before_anything_is_asked(self):
        err, keys = self.walk("red", card=False)
        self.assertIn("SD-Karte", err)
        self.assertEqual(keys.count("menu"), 3)

    def test_stub_fits_and_differs_per_colour(self):
        red, blue = p2.build("red"), p2.build("blue")
        self.assertNotEqual(red, blue)
        self.assertLessEqual(p2.STUB + 4 * len(red), p2.RETPC)


class StuckAndLost(unittest.TestCase):
    """The two ways a started firmware went wrong on the red (09.12.): stuck on the "00" start screen, and OpenOCD dying."""

    def test_stuck_on_start_screen_times_out(self):
        clock = [0.0]
        tick = lambda _s: clock.__setitem__(0, clock[0] + 1)
        self.assertFalse(p2.wait_main(90, screen=lambda: (0, None), sleep=tick, now=lambda: clock[0]))
        self.assertIn("C272", p2.STUCK)

    def test_main_screen_ends_the_wait(self):
        seen = iter([(None, None), (0, None), (1, 0)])
        self.assertTrue(p2.wait_main(90, screen=lambda: next(seen), sleep=lambda _s: None))

    def test_closed_openocd_stops_instead_of_hanging(self):
        jt = sys.modules["jt"]

        class Dead:
            def sendall(self, _b): pass
            def recv(self, _n): return b""

        old, jt._s = jt._s, Dead()
        try:
            with self.assertRaises(SystemExit) as e:
                jt.cmd("halt")
            self.assertIn("ausgegangen", str(e.exception))
        finally:
            jt._s = old


if __name__ == "__main__":
    unittest.main()
