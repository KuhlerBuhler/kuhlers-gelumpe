# SPDX-License-Identifier: GPL-2.0-or-later
"""The WAV player: constants of the DSP ring for player.s, which streams a WAV from the card into it (Sampler builds only)."""
from pathlib import Path
from . import recording_dsp


def source(build='hacktribe'):
    if build == 'synth':
        return Path(__file__).with_name('player_none.s').read_text()
    constants = dict(PL_RING=recording_dsp.PLAY_RING, PL_RING_HIGH=recording_dsp.PLAY_RING & 0xFF000000,
                     PL_RING_LOW=recording_dsp.PLAY_RING & 0xFFFFFF, PL_RING_BYTES=recording_dsp.PLAY_RING_END - recording_dsp.PLAY_RING,
                     PL_CONTROL=recording_dsp.PLAY_CONTROL, PL_POINTER=recording_dsp.PLAY_POINTER)
    text = '\n'.join(f'.equ {name}, {value:#x}' for name, value in constants.items())
    return text + '\n' + Path(__file__).with_suffix('.s').read_text()
