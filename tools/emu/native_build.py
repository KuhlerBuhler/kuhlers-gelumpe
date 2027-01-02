# SPDX-License-Identifier: GPL-2.0-or-later
"""Small C helpers (arm_core.c, arm_tick.c, tools/dsp/blackfin_channel.c), loaded with ctypes: prebuilt from GELUMPE_NATIVE_DIR
(the Android app loads code only from its library folder) or from the frozen desktop service's own folder, as a user's computer
has no C compiler, else built once per source and host into the temp directory. Callers keep a Python path for when neither works."""
import ctypes
import hashlib
import os
import platform
import subprocess
import sys
import tempfile
from pathlib import Path

# No fused multiply-add: GCC contracts a * b + c on arm64 but not on x86-64, and the device clock would then differ by host.
FLAGS = ('-O2', '-ffp-contract=off', '-shared', '-fPIC')
LIBS = ('-lm',)   # after the source; Android's linker finds the math functions only when the library names libm
_LOADED = {}
_WAY = {}


def ways():
    """{helper: "prebuilt", "built" or "python"} for every helper asked for so far."""
    return dict(_WAY)


def _prebuilt(name, code):
    """libgelumpe_<name>.so from GELUMPE_NATIVE_DIR or the frozen service (sys._MEIPASS), or None unless it was built from this
    source: build-android.mjs and build-sidecar.mjs compile the source's SHA-256 into it."""
    folder = os.environ.get('GELUMPE_NATIVE_DIR') or getattr(sys, '_MEIPASS', None)
    if not folder:
        return None
    try:
        lib = ctypes.CDLL(str(Path(folder) / f'libgelumpe_{name}.so'))
        digest = (ctypes.c_char * 65).in_dll(lib, 'gelumpe_source_sha256').value.decode('ascii', 'replace')
    except (OSError, ValueError):
        return None
    return lib if digest == hashlib.sha256(code).hexdigest() else None


def _build(source, code):
    digest = hashlib.sha1(code + ' '.join(FLAGS + LIBS).encode() + platform.platform().encode()).hexdigest()[:12]
    target = Path(tempfile.gettempdir()) / f'gelumpe-{source.stem}-{digest}.so'
    try:
        if not target.exists():
            partial = target.with_name(f'{target.name}.{os.getpid()}')
            subprocess.run([os.environ.get('CC', 'cc'), *FLAGS, '-o', str(partial), str(source), *LIBS],
                           check=True, capture_output=True, timeout=120)
            os.replace(partial, target)
        return ctypes.CDLL(str(target))
    except (OSError, subprocess.SubprocessError):
        return None


def library(source):
    """The shared library for `source`, or None when there is no prebuilt one and it cannot be built."""
    source = Path(source)
    if source not in _LOADED:
        lib, way = None, 'python'
        try:
            code = source.read_bytes()
        except OSError:
            code = None
        if code is not None:
            lib = _prebuilt(source.stem, code)
            way = 'prebuilt'
            if lib is None:
                lib = _build(source, code)
                way = 'built' if lib is not None else 'python'
        _LOADED[source] = lib
        _WAY[source.stem] = way
    return _LOADED[source]
