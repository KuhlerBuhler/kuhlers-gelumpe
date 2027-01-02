#!/usr/bin/env python3
"""Check that a file is Korg's original SYSTEM.VSB 2.02 for the electribe in front of the user.

Usage: python3 check-vsb.py SYSTEM.VSB [red|blue]
Exit 0 = fine, 1 = not usable (message in German on stdout).
The hashes are src/patcher.mjs STOCK_SHA256 (red Sampler) and SYNTH_SHA256 (blue synth); the head names the model
as in src/firmware.mjs ("E2S" = red, "E2" = blue).
"""
import hashlib, sys

VSB_SIZE = 0x200100
KORG_202 = {
    "1d0f0689d5a12c8a8bde9f821f2a59adc5f6cd6012ddb201ebb192b72468a646": "red",
    "41fc5f1c33209ef381d1c9fef21a72380bcd8d3431c9c1350a964f5c619ab8b8": "blue",
}
NAMES = {"red": "rote Electribe Sampler (e2s)", "blue": "blaue Electribe 2 (e2)"}


def check(data, want=None):
    """Returns (ok, message)."""
    if len(data) != VSB_SIZE:
        return False, (f"Das ist keine SYSTEM.VSB: sie muss genau {VSB_SIZE} Bytes groß sein, diese hat {len(data)}. "
                       "Lade Korgs Original-Firmware für dein Modell neu herunter.")
    model = KORG_202.get(hashlib.sha256(data).hexdigest())
    if not model:
        if data[0x10:0x12] != b"E2":
            return False, "Die Datei sieht nicht nach einer Electribe-Firmware aus. Nimm Korgs Original-SYSTEM.VSB."
        return False, ("Das ist nicht Korgs Original-Firmware 2.02 (vielleicht Hacktribe, BLECHTRIBE oder eine "
                       "veränderte Datei). Für die Rettung bitte Korgs Original-SYSTEM.VSB nehmen.")
    if want and want != model:
        return False, (f"Die Datei ist für die {NAMES[model]}, vor dir liegt die {NAMES[want]}. "
                       "Lade die Firmware für dein Modell herunter.")
    return True, f"Korgs Original-Firmware 2.02 für die {NAMES[model]}."


def main():
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    with open(sys.argv[1], "rb") as f:
        ok, msg = check(f.read(), sys.argv[2] if len(sys.argv) > 2 else None)
    print(msg)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
