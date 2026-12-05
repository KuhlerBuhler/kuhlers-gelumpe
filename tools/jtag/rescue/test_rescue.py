"""check-vsb.py against synthetic files, and rescue.sh's read-back gate against a fake OpenOCD (no Pi, no device)."""
import hashlib, importlib.util, os, re, shutil, stat, subprocess, tempfile, unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(HERE)))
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
        print("0x8001c000")
    m = re.search(r"dump_image (\S+) 0xc0000000 (\d+)", c)
    if m:
        data = bytearray(open(os.environ["FAKE_SRC"], "rb").read()[:int(m.group(2))])
        if os.environ.get("FAKE_CORRUPT"):
            data[12345] ^= 0x04
        open(m.group(1), "wb").write(data)
'''
FAKE_SUDO = '''#!/bin/sh
case "$*" in
  *openocd*) echo "Info : [omapl138.arm] Examination succeed" ;;
esac
exit 0
'''


class RescueReadback(unittest.TestCase):
    def run_rescue(self, corrupt):
        with tempfile.TemporaryDirectory() as d:
            shutil.copy(os.path.join(HERE, "rescue.sh"), d)
            open(os.path.join(d, "oc.py"), "w").write(FAKE_OC)
            bindir = os.path.join(d, "bin")
            os.mkdir(bindir)
            sudo = os.path.join(bindir, "sudo")
            open(sudo, "w").write(FAKE_SUDO)
            os.chmod(sudo, os.stat(sudo).st_mode | stat.S_IEXEC)
            image = os.path.join(d, "image.bin")
            open(image, "wb").write(os.urandom(64 * 1024))
            env = dict(os.environ, PATH=bindir + os.pathsep + os.environ["PATH"], FAKE_SRC=image)
            if corrupt:
                env["FAKE_CORRUPT"] = "1"
            r = subprocess.run(["bash", os.path.join(d, "rescue.sh"), image], env=env, capture_output=True, text=True)
            return r, open(os.path.join(d, "oc.log")).read()

    def test_good_readback_starts_the_image(self):
        r, log = self.run_rescue(corrupt=False)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("fehlerfrei", r.stdout)
        self.assertIn("reg pc 0xc0000000", log)

    def test_bad_readback_stops_before_start(self):
        r, log = self.run_rescue(corrupt=True)
        self.assertEqual(r.returncode, 3, r.stdout + r.stderr)
        self.assertIn("Kabel prüfen (Wackelkontakt?)", r.stdout)
        self.assertNotIn("reg pc", log)


if __name__ == "__main__":
    unittest.main()
