#!/usr/bin/env python3
"""Find which jumper wire is which JTAG signal on the electribe J9 header.

GND must sit right. The five signal wires may sit in any order on the Pi pins 23, 29, 31, 33 and 37
(GPIO 11, 5, 6, 13, 26). The script tries every assignment of TCK/TMS/TDI/TDO/TRST to these GPIOs,
resets the TAP and reads the IDCODE. A valid ICEPick IDCODE of the AM1802 (0x?b7d102f, see ../am1802.cfg)
is a hit when a pattern sent on TDI also comes back on TDO. A second pass leaves TRST out, for boards where that wire is missing.

Only reads: the target is never written. Each try drives the pins for well under a millisecond and puts every
pin back to input afterwards, so a wrongly driven pin fights the target's TDO only briefly. A 330 ohm resistor in
series with each signal wire limits that current further.

Usage (device switched on, OpenOCD not running):
  sudo python3 find-pins.py [--out found.cfg] [--wait SECONDS]
Exit code 0 = found and cfg written, 1 = nothing found.
"""
import argparse, itertools, mmap, os, struct, subprocess, sys, time

PINS = (11, 5, 6, 13, 26)
HEADER = {11: 23, 5: 29, 6: 31, 13: 33, 26: 37}
ICEPICK_ID, ID_MASK = 0x0B7D102F, 0x0FFFFFFF
PATTERN = 0x5AC3_0F96  # zeros and ones on TDI, so a TRST wire taken for TDI resets the TAP and fails
GPFSEL, GPSET0, GPCLR0, GPLEV0 = 0x00, 0x1C, 0x28, 0x34


class Gpio:
    def __init__(self):
        fd = os.open("/dev/gpiomem", os.O_RDWR | os.O_SYNC)
        self.m = mmap.mmap(fd, 4096)
        os.close(fd)

    def _rd(self, off):
        return struct.unpack_from("<I", self.m, off)[0]

    def _wr(self, off, val):
        struct.pack_into("<I", self.m, off, val)

    def mode(self, pin, out):
        off, sh = GPFSEL + 4 * (pin // 10), 3 * (pin % 10)
        self._wr(off, (self._rd(off) & ~(7 << sh)) | ((1 if out else 0) << sh))

    def set(self, pin, val):
        self._wr(GPSET0 if val else GPCLR0, 1 << pin)

    def get(self, pin):
        return (self._rd(GPLEV0) >> pin) & 1

    def all_input(self):
        for p in PINS:
            self.mode(p, False)


def read_idcode(g, tck, tms, tdi, tdo, trst, hold_reset=False):
    """Reset the TAP, shift 64 bits through the 32 bit IDCODE register with PATTERN on TDI.

    Returns (idcode, echo): the first 32 bits out, then PATTERN again if TDI is the right wire. The IDCODE alone
    does not depend on TDI, so without the echo TDI and TRST could be swapped unnoticed."""
    outs = [tck, tms, tdi] + ([trst] if trst is not None else [])
    try:
        for p in outs:
            g.set(p, 0)
            g.mode(p, True)
        g.set(tdi, 1)
        if trst is not None:
            g.set(trst, 0)
            time.sleep(0.0002)
            g.set(trst, 0 if hold_reset else 1)

        def clock(tms_val):
            g.set(tms, tms_val)
            g.set(tck, 1)
            g.set(tck, 0)

        for _ in range(6):
            clock(1)  # Test-Logic-Reset, IDCODE selected
        for v in (0, 1, 0, 0):
            clock(v)  # Run-Test/Idle, Select-DR, Capture-DR, Shift-DR
        val = 0
        for i in range(64):
            val |= g.get(tdo) << i
            g.set(tdi, (PATTERN >> i) & 1 if i < 32 else 1)
            clock(0)
        for _ in range(6):
            clock(1)
        return val & 0xFFFFFFFF, val >> 32
    finally:
        g.all_input()


def valid(res):
    return res[0] & ID_MASK == ICEPICK_ID and res[1] == PATTERN


def scan(g):
    for with_trst in (True, False):
        roles = 5 if with_trst else 4
        for perm in itertools.permutations(PINS, roles):
            tck, tms, tdi, tdo = perm[:4]
            trst = perm[4] if with_trst else None
            ids = [read_idcode(g, tck, tms, tdi, tdo, trst) for _ in range(2)]
            if ids[0] == ids[1] and valid(ids[0]):
                if trst is not None and valid(read_idcode(g, tck, tms, tdi, tdo, trst, hold_reset=True)):
                    trst = None  # the TAP answers with that wire held low: it is not TRST, leave it out
                return dict(tck=tck, tms=tms, tdi=tdi, tdo=tdo, trst=trst), ids[0][0]
    return None, None


def write_cfg(path, m):
    lines = ["# electribe 2 header J9 with a Raspberry Pi 4 as the bitbang adapter. Written by find-pins.py."]
    for name in ("tck", "tms", "tdi", "tdo", "trst"):
        p = m[name]
        lines.append(f"#   {name.upper():5} " + (f"GPIO{p:<3} pin {HEADER[p]}" if p is not None else "not connected"))
    lines += [
        "adapter driver bcm2835gpio",
        "bcm2835gpio peripheral_base 0xFE000000",
        "bcm2835gpio speed_coeffs 236181 60",
    ]
    lines += [f"adapter gpio {n} {m[n]}" for n in ("tck", "tms", "tdi", "tdo")]
    if m["trst"] is not None:
        lines.append(f"adapter gpio trst {m['trst']}")
    lines += ["transport select jtag", "set CHIPNAME omapl138", "source [find am1802.cfg]"]
    lines.append("reset_config trst_only trst_push_pull" if m["trst"] is not None else "reset_config none")
    with open(path, "w") as f:
        f.write("\n".join(lines) + "\n")


def main():
    ap = argparse.ArgumentParser(description="Find the JTAG wire order on J9")
    ap.add_argument("--out", default=os.path.join(os.path.dirname(os.path.abspath(__file__)), "found.cfg"))
    ap.add_argument("--wait", type=float, default=0, help="keep scanning this many seconds until the device is on")
    a = ap.parse_args()
    if subprocess.run(["pgrep", "-x", "openocd"], capture_output=True).returncode == 0:
        sys.exit("OpenOCD läuft noch. Erst beenden: sudo pkill openocd")
    subprocess.run(["pinctrl", "set", ",".join(map(str, PINS)), "ip", "pd"], check=False)
    g = Gpio()
    end = time.time() + a.wait
    try:
        while True:
            m, idc = scan(g)
            if m or time.time() >= end:
                break
            print("Noch keine Antwort. Ist das Gerät eingeschaltet? Ich suche weiter...")
            time.sleep(1)
    finally:
        g.all_input()
        subprocess.run(["pinctrl", "set", ",".join(map(str, PINS)), "ip", "pn"], check=False)
    if not m:
        print("Keine Verbindung zur CPU: sitzt das GND-Kabel auf J9? Ist das Gerät eingeschaltet? J9, nicht J10.")
        return 1
    print(f"CPU gefunden (IDCODE {idc:#010x}). Kabelreihenfolge:")
    for name in ("tck", "tms", "tdi", "tdo", "trst"):
        p = m[name]
        print(f"  {name.upper():5} " + (f"GPIO{p} (pin {HEADER[p]})" if p is not None else "nicht gesteckt"))
    write_cfg(a.out, m)
    print("Gespeichert in", a.out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
