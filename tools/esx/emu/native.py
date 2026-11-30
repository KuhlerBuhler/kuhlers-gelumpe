# SPDX-License-Identifier: GPL-2.0-only
"""Builds the C parts of the ESX emulator once per source and host and loads them with ctypes.

The compiler: `$CC` if set, else `cc` on Linux and macOS. On Windows `cl` from the PATH, else the
newest Visual Studio with the C++ tools (found with vswhere), else `gcc`. The library goes to the
temporary directory under a name made from the source and the host, so a changed source is built anew.
"""

import ctypes
import hashlib
import os
import platform
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

_LOADED = {}


class BuildError(RuntimeError):
    """No compiler was found, or the build failed."""


def _suffix():
    return '.dll' if os.name == 'nt' else '.dylib' if sys.platform == 'darwin' else '.so'


def _vcvars():
    """vcvars64.bat of the newest Visual Studio with the C++ tools, or None."""
    root = os.environ.get('ProgramFiles(x86)', r'C:\Program Files (x86)')
    vswhere = Path(root) / 'Microsoft Visual Studio' / 'Installer' / 'vswhere.exe'
    if not vswhere.exists():
        return None
    found = subprocess.run([str(vswhere), '-latest', '-products', '*', '-requires',
                            'Microsoft.VisualStudio.Component.VC.Tools.x86.x64', '-property', 'installationPath'],
                           capture_output=True, text=True, timeout=60).stdout.strip()
    if not found:
        return None
    bat = Path(found.splitlines()[0]) / 'VC' / 'Auxiliary' / 'Build' / 'vcvars64.bat'
    return bat if bat.exists() else None


def _msvc_env(bat, work):
    """The environment vcvars64.bat sets up, read back with `set`."""
    script = work / 'env.bat'
    script.write_text(f'@echo off\r\ncall "{bat}" >nul\r\nset\r\n', encoding='ascii')
    out = subprocess.run(['cmd', '/d', '/c', str(script)], capture_output=True, text=True, timeout=120).stdout
    env = dict(os.environ)
    for line in out.splitlines():
        key, sep, value = line.partition('=')
        if sep and key:
            env[key] = value
    return env


def compiler():
    """A short description of the compiler that would be used, or None when there is none."""
    cc = os.environ.get('CC')
    if cc:
        return cc
    if os.name != 'nt':
        return 'cc' if shutil.which('cc') else None
    if shutil.which('cl'):
        return 'cl'
    bat = _vcvars()
    if bat:
        return f'cl ({bat.parents[3].name})'
    return 'gcc' if shutil.which('gcc') else None


def _build(source, target, work):
    cc = os.environ.get('CC')
    msvc = (cc and Path(cc).stem.lower() == 'cl') or (not cc and os.name == 'nt' and (shutil.which('cl') or _vcvars()))
    if msvc:
        env = dict(os.environ)
        exe = cc or shutil.which('cl')
        if not exe:
            env = _msvc_env(_vcvars(), work)
            exe = shutil.which('cl', path=env.get('PATH', env.get('Path')))
        if not exe:
            raise BuildError('vcvars64.bat set up no cl.exe')
        cmd = [exe, '/nologo', '/O2', '/LD', f'/Fe{target}', str(source)]
    else:
        exe = cc or ('gcc' if os.name == 'nt' else 'cc')
        if not shutil.which(exe):
            raise BuildError(f'no C compiler found (tried {exe}); set CC')
        env = dict(os.environ)
        cmd = [exe, '-O2', '-shared', '-fPIC', '-o', str(target), str(source)]
    done = subprocess.run(cmd, cwd=work, env=env, capture_output=True, text=True, timeout=300)
    if done.returncode != 0 or not Path(target).exists():
        raise BuildError(f'{Path(cmd[0]).name} failed for {Path(source).name}:\n{done.stdout}{done.stderr}')


def library(source):
    """The built and loaded library for the C file `source`. Raises BuildError without a compiler."""
    source = Path(source).resolve()
    if source not in _LOADED:
        host = f'{platform.platform()}|{platform.machine()}|{sys.maxsize}|{os.environ.get("CC", "")}'
        digest = hashlib.sha256(source.read_bytes() + host.encode()).hexdigest()[:12]
        home = Path(tempfile.gettempdir()) / 'gelumpe-esx'
        home.mkdir(exist_ok=True)
        target = home / f'{source.stem}-{digest}{_suffix()}'
        if not target.exists():
            work = Path(tempfile.mkdtemp(prefix=f'{source.stem}-', dir=home))
            try:
                partial = work / f'{source.stem}{_suffix()}'
                _build(source, partial, work)
                try:
                    os.replace(partial, target)
                except OSError:
                    if not target.exists():       # another process won the race and holds the file open
                        raise
            finally:
                shutil.rmtree(work, ignore_errors=True)
        _LOADED[source] = ctypes.CDLL(str(target))
    return _LOADED[source]
