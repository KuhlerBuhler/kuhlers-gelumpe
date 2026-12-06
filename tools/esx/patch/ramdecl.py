# SPDX-License-Identifier: GPL-2.0-only
"""The RAM entries of a patch of the ESX-1 (`ram`, `shares`; src/ramspans.mjs), written the same way by every builder.

The same shape as tools/patch/ramdecl.py of the Electribe 2's builders, written for this program: the ESX-1's
builders import nothing from tools/patch."""


def area(at, length, what, source):
    """RAM of the patch's own: `source` is "<builder>:<SYMBOL>", where its size is set."""
    return {"at": f"{at:#010X}".replace("0X", "0x"), "length": length, "what": what, "source": source}


def share(at, length, owner, what, source):
    """A word that lies in an area the patch `owner` declares."""
    return {**area(at, length, what, source), "with": owner}
