# SPDX-License-Identifier: GPL-2.0-only
"""Builds the C parts of the ESX emulator once per source and host and loads them with ctypes.

The compiler: `$CC` if set, else `cc` on Linux and macOS. On Windows `cl` from the PATH, else the
newest Visual Studio with the C++ tools (found with vswhere), else `gcc`. The library goes to the
temporary directory under a name made from the source, the host and the flags of both kinds of compiler,
so a changed source or a changed flag is built anew.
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
# The optimisation flags of a build, for cl and for gcc or clang. Both lists are part of the library's name (digest).
MSVC_FLAGS = ['/O2', '/GS-', '/Ob3', '/Oi']
CC_FLAGS = ['-O2']


class BuildError(RuntimeError):
    """No compiler was found, or the build failed."""


class NoCompiler(BuildError):
    """No compiler was found: `$CC` names no program, or none of the defaults is there."""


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


def command(msvc, exe, source, target):
    """The compile line of a shared library: cl's with MSVC_FLAGS, else gcc's or clang's with CC_FLAGS."""
    if msvc:
        return [exe, '/nologo', *MSVC_FLAGS, '/LD', f'/Fe{target}', str(source)]
    return [exe, *CC_FLAGS, '-shared', '-fPIC', '-o', str(target), str(source)]


def _build(source, target, work):
    cc = os.environ.get('CC')
    if cc and not shutil.which(cc):
        raise NoCompiler(f'no C compiler found (tried {cc}); set CC')
    msvc = (cc and Path(cc).stem.lower() == 'cl') or (not cc and os.name == 'nt' and (shutil.which('cl') or _vcvars()))
    if msvc:
        env = dict(os.environ)
        exe = cc or shutil.which('cl')
        if not exe:
            env = _msvc_env(_vcvars(), work)
            exe = shutil.which('cl', path=env.get('PATH', env.get('Path')))
        if not exe:
            raise NoCompiler('vcvars64.bat set up no cl.exe')
    else:
        exe = cc or ('gcc' if os.name == 'nt' else 'cc')
        if not shutil.which(exe):
            raise NoCompiler(f'no C compiler found (tried {exe}); set CC')
        env = dict(os.environ)
    cmd = command(msvc, exe, source, target)
    done = subprocess.run(cmd, cwd=work, env=env, capture_output=True, text=True, timeout=300)
    if done.returncode != 0 or not Path(target).exists():
        raise BuildError(f'{Path(cmd[0]).name} failed for {Path(source).name}:\n{done.stdout}{done.stderr}')


def digest(code):
    """The library's name for the source bytes `code` on this host: it changes with the source, the platform, `CC`
    and the flags of either kind of compiler, so no library is used that was built another way."""
    host = f'{platform.platform()}|{platform.machine()}|{sys.maxsize}|{os.environ.get("CC", "")}'
    flags = f'{" ".join(MSVC_FLAGS)}|{" ".join(CC_FLAGS)}'
    return hashlib.sha256(code + host.encode() + flags.encode()).hexdigest()[:12]


def library_path(source):
    """Where the library for the C file `source` is kept on this host, built or not (library builds it there)."""
    source = Path(source).resolve()
    return Path(tempfile.gettempdir()) / 'gelumpe-esx' / f'{source.stem}-{digest(source.read_bytes())}{_suffix()}'


def library(source):
    """The built and loaded library for the C file `source`. Raises BuildError without a compiler."""
    source = Path(source).resolve()
    if source not in _LOADED:
        target = library_path(source)
        home = target.parent
        home.mkdir(exist_ok=True)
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
