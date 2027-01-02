# SPDX-License-Identifier: GPL-2.0-only
"""Builds the C parts of the ESX emulator once per source and host and loads them with ctypes.

The compiler: `$CC` if set, else `cc` on Linux and macOS. On Windows `cl` from the PATH, else the
newest Visual Studio with the C++ tools (found with vswhere), else `gcc`. The library goes to the
temporary directory under a name made from the source, the host and the flags of both kinds of compiler,
so a changed source or a changed flag is built anew.

A library built ahead comes first: one next to the source (in the app's frozen service the bundle's root,
sys._MEIPASS) named after the source's hash and the platform (`prebuilt_name`) is loaded without a compiler.
build-sidecar.mjs and the Dockerfile build it with `prebuild`, so the app and the container bring their core.
"""

import ctypes
import hashlib
import os
import platform
import shutil
import subprocess
import sys
import sysconfig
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


def platform_tag():
    """The system and processor of this Python, as the name of a library built ahead carries it: win32-amd64,
    win32-arm64, linux-x86_64, linux-aarch64, darwin-arm64, darwin-x86_64. On Windows the processor comes from the
    interpreter (sysconfig): platform.machine() names the PC's there, so an x64 Python on an ARM PC would look for an
    arm64 library it cannot load. Elsewhere platform.machine() is the process's (an Intel Python under Rosetta says
    x86_64)."""
    if sys.platform == 'win32':
        python = sysconfig.get_platform()
        machine = 'x86' if python == 'win32' else python.removeprefix('win-')
    else:
        machine = platform.machine().lower()
    return f'{sys.platform}-{machine}'


def prebuilt_name(source):
    """The name of a library built ahead for the C file `source`: its stem, the start of the SHA-256 of the source
    with LF line ends (sh3.core_id, so a checkout with CRLF names the same one), the platform and the suffix, such as
    sh3-0123456789ab-win32-amd64.dll. Another source or another platform is another name, which nothing loads."""
    source = Path(source)
    code = source.read_bytes().replace(b'\r\n', b'\n')
    return f'{source.stem}-{hashlib.sha256(code).hexdigest()[:12]}-{platform_tag()}{_suffix()}'


def prebuilt_path(source):
    """Where a library built ahead for the C file `source` sits, there or not: next to the source, and in the app's
    frozen service in the bundle's root (sys._MEIPASS), where build-sidecar.mjs puts it and sh3.c."""
    source = Path(source).resolve()
    return Path(getattr(sys, '_MEIPASS', '') or source.parent) / prebuilt_name(source)


def prebuild(source, folder):
    """Builds the library for the C file `source` into `folder` under its prebuilt name, for the app's frozen service
    (build-sidecar.mjs) and the container (Dockerfile), and returns its path. Raises BuildError without a compiler."""
    source = Path(source).resolve()
    folder = Path(folder).resolve()   # absolute: the compiler runs in a work folder inside it
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / prebuilt_name(source)
    work = Path(tempfile.mkdtemp(prefix=f'{source.stem}-', dir=folder))
    try:
        partial = work / f'{source.stem}{_suffix()}'
        _build(source, partial, work)
        os.replace(partial, target)
    finally:
        shutil.rmtree(work, ignore_errors=True)
    return target


def _app_library(source, folder):
    """The library the Android app brings for the C file `source`: libgelumpe_<stem>.so in `folder`, a path inside the
    APK that only the loader can open. build-android.mjs compiles the SHA-256 of the source into it. Raises BuildError
    when it does not load or was built from another source: a phone has no compiler."""
    name = f'libgelumpe_{source.stem}.so'
    try:
        lib = ctypes.CDLL(str(Path(folder) / name))
        built_from = (ctypes.c_char * 65).in_dll(lib, 'gelumpe_source_sha256').value.decode('ascii', 'replace')
    except (OSError, ValueError) as error:
        raise BuildError(f'{name}: {error}') from error
    if built_from != hashlib.sha256(source.read_bytes()).hexdigest():
        raise BuildError(f'{name} was built from another {source.name}')
    return lib


def library(source):
    """The loaded library for the C file `source`: the one built ahead (prebuilt_path) when it is there, else the one
    built on this host, built now if need be. Raises BuildError without a compiler. In the Android app it is the one in
    GELUMPE_NATIVE_DIR (_app_library)."""
    source = Path(source).resolve()
    if source not in _LOADED:
        app = os.environ.get('GELUMPE_NATIVE_DIR')
        if app:
            _LOADED[source] = _app_library(source, app)
            return _LOADED[source]
        ready = prebuilt_path(source)
        if ready.is_file():
            _LOADED[source] = ctypes.CDLL(str(ready))
            return _LOADED[source]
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
