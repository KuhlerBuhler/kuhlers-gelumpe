"""find-pins.py against a software JTAG target: an IEEE 1149.1 TAP with the AM1802 ICEPick IDCODE behind
randomly swapped wires, in place of the Pi GPIO layer."""
import importlib.util, itertools, os, random, tempfile, unittest

HERE = os.path.dirname(os.path.abspath(__file__))
_spec = importlib.util.spec_from_file_location("find_pins", os.path.join(HERE, "find-pins.py"))
fp = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(fp)

IDCODE = 0x1B7D102F  # ICEPick, version nibble 1 (am1802.cfg ignores the version)
NEXT = {  # state: (next with TMS=0, next with TMS=1)
    "TLR": ("RTI", "TLR"), "RTI": ("RTI", "SELDR"), "SELDR": ("CAPDR", "SELIR"), "CAPDR": ("SHDR", "EX1DR"),
    "SHDR": ("SHDR", "EX1DR"), "EX1DR": ("PADR", "UPDR"), "PADR": ("PADR", "EX2DR"), "EX2DR": ("SHDR", "UPDR"),
    "UPDR": ("RTI", "SELDR"), "SELIR": ("CAPIR", "TLR"), "CAPIR": ("SHIR", "EX1IR"), "SHIR": ("SHIR", "EX1IR"),
    "EX1IR": ("PAIR", "UPIR"), "PAIR": ("PAIR", "EX2IR"), "EX2IR": ("SHIR", "UPIR"), "UPIR": ("RTI", "SELDR"),
}


class FakeTarget:
    """Pi side GPIO API (mode/set/get/all_input) wired to a TAP. wiring maps GPIO -> signal name or None.

    trst_pull: level the board pulls an undriven TRST to (1 = TAP runs, 0 = held in reset).
    stuck_tdo: None for a powered device, 0 or 1 for a device that is off.
    """

    def __init__(self, wiring, trst_pull=1, stuck_tdo=None):
        self.wiring, self.trst_pull, self.stuck = wiring, trst_pull, stuck_tdo
        self.out, self.level = {}, {}
        self.state, self.dr, self.tck = "TLR", 0, 0

    def _sig(self, name, default):
        for pin, sig in self.wiring.items():
            if sig == name and self.out.get(pin):
                return self.level.get(pin, 0)
        return default

    def _step(self):
        if self.stuck is not None:
            return
        if self._sig("trst", self.trst_pull) == 0:
            self.state = "TLR"
            return
        tck = self._sig("tck", 0)
        if tck and not self.tck:  # rising edge: capture/shift, then move
            tms, tdi = self._sig("tms", 1), self._sig("tdi", 1)
            if self.state == "CAPDR":
                self.dr = IDCODE
            elif self.state == "SHDR":
                self.dr = (self.dr >> 1) | (tdi << 31)
            self.state = NEXT[self.state][tms]
        self.tck = tck

    def mode(self, pin, out):
        self.out[pin] = out
        self._step()

    def set(self, pin, val):
        self.level[pin] = val
        self._step()

    def get(self, pin):
        if self.wiring.get(pin) != "tdo":
            return self.level.get(pin, 0) if self.out.get(pin) else 0
        if self.stuck is not None:
            return self.stuck
        return self.dr & 1 if self.state == "SHDR" else 1

    def all_input(self):
        for p in fp.PINS:
            self.mode(p, False)


class FindPins(unittest.TestCase):
    def wiring(self, rng, with_trst=True):
        sigs = ["tck", "tms", "tdi", "tdo", "trst" if with_trst else None]
        pins = list(fp.PINS)
        rng.shuffle(pins)
        return dict(zip(pins, sigs))

    def check(self, wiring, m, trst_expected=True):
        for pin, sig in wiring.items():
            if sig:
                self.assertEqual(m[sig], pin, sig)
        if not trst_expected:
            self.assertIsNone(m["trst"])

    def test_every_order_is_found(self):
        for perm in itertools.permutations(fp.PINS):
            wiring = dict(zip(perm, ["tck", "tms", "tdi", "tdo", "trst"]))
            m, idc = fp.scan(FakeTarget(wiring, trst_pull=0))
            self.assertEqual(idc, IDCODE)
            self.check(wiring, m)

    def test_known_pi4_wiring(self):
        wiring = {11: "tck", 5: "tms", 6: "tdi", 13: "tdo", 26: "trst"}
        m, _ = fp.scan(FakeTarget(wiring, trst_pull=0))
        self.assertEqual(m, dict(tck=11, tms=5, tdi=6, tdo=13, trst=26))

    def test_trst_not_plugged(self):
        rng = random.Random(7)
        for _ in range(20):
            wiring = self.wiring(rng, with_trst=False)
            m, idc = fp.scan(FakeTarget(wiring, trst_pull=1))
            self.assertEqual(idc, IDCODE)
            self.check(wiring, m, trst_expected=False)

    def test_device_off_gives_no_hit(self):
        rng = random.Random(3)
        for stuck in (0, 1):
            m, idc = fp.scan(FakeTarget(self.wiring(rng), stuck_tdo=stuck))
            self.assertIsNone(m)
            self.assertIsNone(idc)

    def test_pins_left_as_inputs(self):
        t = FakeTarget(self.wiring(random.Random(1)), trst_pull=0)
        fp.scan(t)
        self.assertFalse(any(t.out.values()))

    def test_cfg_matches_pi4_format(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "found.cfg")
            fp.write_cfg(path, dict(tck=11, tms=5, tdi=6, tdo=13, trst=26))
            got = [l for l in open(path).read().splitlines() if not l.startswith("#")]
            want = [l for l in open(os.path.join(HERE, "pi4.cfg")).read().splitlines() if not l.startswith("#")]
            self.assertEqual(got, want)
            fp.write_cfg(path, dict(tck=11, tms=5, tdi=6, tdo=13, trst=None))
            text = open(path).read()
            self.assertNotIn("adapter gpio trst", text)
            self.assertIn("reset_config none", text)


if __name__ == "__main__":
    unittest.main()
