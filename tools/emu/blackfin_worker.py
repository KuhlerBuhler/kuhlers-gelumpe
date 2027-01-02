# SPDX-License-Identifier: GPL-2.0-or-later
"""Which Blackfin worker runs.

An explicit choice wins (an argument, else BFIN_WORKER). Without one the QEMU worker built by
tools/dsp/build_qemu.py runs, and the GNU worker from tools/dsp/build_blackfin.py only when no QEMU
build exists. Both are looked up under GELUMPE_DSP (default ~/gelumpe-dsp):

    GELUMPE_DSP/worker/qemu-bfin-worker   build_qemu.py GELUMPE_DSP/worker
    GELUMPE_DSP/gnu/blackfin-worker       build_blackfin.py GELUMPE_DSP/gnu
"""
import os
from pathlib import Path
import sys

QEMU = Path('worker/qemu-bfin-worker')
GNU = Path('gnu/blackfin-worker')
_warned = False


def home():
    return Path(os.environ.get('GELUMPE_DSP') or Path.home() / 'gelumpe-dsp')


def _runnable(path):
    """taskcache.py ties a kept result to the files its task opened, and starting a program opens none. The open here ties
    it to this build of the worker; a result found without a worker is not kept."""
    try:
        with open(path, 'rb'):
            pass
    except OSError:
        return False
    return os.access(path, os.X_OK)


def find(chosen=None):
    """Path of the worker to run, or None when none is chosen or built."""
    global _warned
    chosen = chosen or os.environ.get('BFIN_WORKER')
    if chosen:
        _runnable(chosen)
        return str(chosen)
    qemu, gnu = home() / QEMU, home() / GNU
    if _runnable(qemu):
        return str(qemu)
    if _runnable(gnu):
        if not _warned:
            print(f'Blackfin: no QEMU worker at {qemu}, running the GNU worker {gnu} '
                  '(tools/dsp/build_qemu.py builds QEMU)', file=sys.stderr)
            _warned = True
        return str(gnu)
    return None
