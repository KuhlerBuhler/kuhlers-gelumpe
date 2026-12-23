# SPDX-License-Identifier: GPL-2.0-only
"""The display light: three GPIO pins the firmware drives, GPIO 6.3, 6.4 and 6.5 for red, green and blue.

A level of 0 or 15 is a plain pin; a level between is a software PWM of 16 ticks of 0.5 ms, one period of
8 ms (measured in the emulator 2026-11-10: red at 5 rises every 8000 us and stays on for 2500 us). Power save
lights red and green in turn, each once every 27 ms. The eye, and the page, see the mean: each pin's share
of on-time over the last WINDOW_NS, for a fast PWM cut to whole periods (from rising edge to rising edge), so its
level is steady. A light switched on or off is there within that time, and a PWM that begins or ends shows no colour the
firmware did not set.

Until the firmware first writes one of the pins the display is lit white, as the bootloader leaves it: seen on the red device,
an empty white display between the power switch and the start image.
"""

import math

PINS = (0x08, 0x10, 0x20)     # bits of GPIO register pair 3: red, green, blue
MASK = 0x38
WINDOW_NS = 30_000_000        # longer than any PWM period the firmware uses (power save: 27 ms)


class Pin:
    def __init__(self, level):
        self.level = level
        self.edges = [(-math.inf, level)]     # (device ns, level from then on), back to the one that holds WINDOW_NS ago
        self.rise = -math.inf     # device ns of the last rising edge
        self.period = math.inf    # ns between the last two

    def change(self, t_ns, level):
        if level == self.level:
            return
        if level:
            self.rise, self.period = t_ns, t_ns - self.rise
        self.level = level
        self.edges.append((t_ns, level))
        while self.edges[1][0] <= t_ns - WINDOW_NS:
            del self.edges[0]

    def value(self, t_ns):
        """Share of on-time in the whole periods that fit the window; in the window itself where fewer than two do."""
        span = WINDOW_NS // self.period * self.period if self.period <= WINDOW_NS / 2 else WINDOW_NS
        lit, end = 0, t_ns
        for at, level in reversed(self.edges):
            start = min(end, max(at, t_ns - span))
            if level:
                lit += end - start
            end = start
        return lit / span


class Backlight:
    def __init__(self):
        self.pins = [Pin(True) for _ in PINS]

    def write(self, t_ns, state):
        """The pins after a write of the firmware that touched them, `state` the bits of MASK."""
        for pin, bit in zip(self.pins, PINS):
            pin.change(t_ns, bool(state & bit))

    def state(self):
        """The bits of MASK as last written."""
        return sum(bit for pin, bit in zip(self.pins, PINS) if pin.level)

    def off(self, t_ns):
        """Power gone: the light is dark."""
        self.pins = [Pin(False) for _ in PINS]

    def levels(self, t_ns):
        """Red, green and blue as the eye sees them, 0 to 255 each."""
        return [round(pin.value(t_ns) * 255) for pin in self.pins]
