# SPDX-License-Identifier: GPL-2.0-or-later
"""Reference of DRAW WAVE's render (tools/patch/script_paint_render.s), bit for bit: 128 points drawn on the touchpad become one
loop of 512 samples on sample 499 (index 498).

The points are bytes, 128 the middle. Harmonics 1 to 32 of the 128 points, a 128-point DFT in Q15 with a quarter-wave sine
table, are summed again over 512 samples: the loop holds no DC and nothing above harmonic 32, so the drawn corners do not
alias. The sum is shifted into 16 bits by the bound of its coefficients, then scaled so that its peak is 32393 (-0.1 dBFS).
The default wave, while a pattern has none drawn, is the sine those points describe: 128 + (sin512(4k) >> 8).

Only 32-bit products, as the runtime's assembler knows no smull: the coefficients fit 2^29, the sum 2^31.
"""

import math

POINTS = 128
SAMPLES = 512
HARMONICS = 32
PEAK = 32393
QUARTER = [round(32767 * math.sin(math.pi / 2 * j / 128)) for j in range(129)]


def sin512(i):
    """Q15 sine of i / 512 of a turn."""
    j = i & 127
    if i & 128:
        j = 128 - j
    v = QUARTER[j]
    return -v if i & 256 else v


def cos512(i):
    return sin512(i + 128)


def default_points():
    return [128 + (sin512(4 * k) >> 8) for k in range(POINTS)]


def coefficients(points):
    """[(a', b')] of harmonics 1 to 32: the sums >> 16."""
    out = []
    for h in range(1, HARMONICS + 1):
        a = b = 0
        for k, p in enumerate(points):
            x = p - 128
            a += x * cos512(4 * h * k)
            b += x * sin512(4 * h * k)
        out.append((a >> 16, b >> 16))
    return out


def render(points, harmonics=HARMONICS):
    """The 512 signed 16-bit samples of one loop, from harmonics 1 to `harmonics` (OSC EDIT, script_paint_osc.s paint_bright)."""
    coef = [c if h < harmonics else (0, 0) for h, c in enumerate(coefficients(points))]
    bound = sum(abs(a) + abs(b) for a, b in coef)
    if bound == 0:
        return [0] * SAMPLES
    shift = 0
    while (1 << shift) < bound:
        shift += 1
    pcm = []
    for i in range(SAMPLES):
        y = 0
        for h, (a, b) in enumerate(coef, 1):
            y += b * sin512(h * i) + a * cos512(h * i)
        pcm.append(y >> shift)
    peak = max(abs(v) for v in pcm)
    if peak == 0:
        return pcm
    k = (PEAK << 15) // peak
    return [(v * k) >> 15 for v in pcm]


def bright(osc_edit):
    """OSC EDIT 0 to 127 -> the harmonics the wave plays, 32 to 1 (paint_bright)."""
    return 32 - min(osc_edit, 127) * 31 // 127


def table_words():
    """QUARTER as .word lines, two halfwords a word (the low half the even index), padded to 130 entries."""
    t = QUARTER + [0]
    return "\n".join("    .word " + ", ".join(f"{t[j] | t[j + 1] << 16:#x}" for j in range(i, min(i + 16, len(t)), 2))
                     for i in range(0, len(t), 16))
