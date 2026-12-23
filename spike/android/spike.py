"""Tries, one step after the other, what the emulator needs inside an Android app, and serves the report on 127.0.0.1:8741."""
import json
import os
import platform
import secrets
import sys
import threading
import time
import traceback
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlparse

APP = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(APP / "tools" / "emu"), str(APP / "tools" / "patch"), str(APP / "tools" / "dsp"), str(APP / "site")]
REPORT = {"steps": [], "server": None, "page": None, "done": False}


def memory():
    rows = dict(line.split(":", 1) for line in open("/proc/self/status") if ":" in line)
    return {k: int(rows[k].split()[0]) // 1024 for k in ("VmRSS", "VmHWM", "VmSwap") if k in rows}


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_GET(self):
        url = urlparse(self.path)
        if url.path == "/page":
            REPORT["page"] = unquote(url.query)
        body = json.dumps({**REPORT, "memory_mib": memory()}, ensure_ascii=False).encode()
        self.send_response(200)
        self.send_header("Access-Control-Allow-Origin", "http://tauri.localhost")
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


def step(name):
    def run(f):
        start = time.perf_counter()
        try:
            detail, ok = f(), True
        except BaseException as error:
            detail, ok = f"{type(error).__name__}: {error} | {traceback.format_exc().splitlines()[-3:]}", False
        REPORT["steps"].append({"name": name, "ok": ok, "detail": f"{detail} ({time.perf_counter() - start:.2f} s)"})
        print(name, ok, detail, flush=True)
        return f
    return run


threading.Thread(target=ThreadingHTTPServer(("127.0.0.1", 8741), Handler).serve_forever, daemon=True).start()


@step("Python")
def _():
    group = [l.split(":")[-1].strip() for l in open("/proc/self/cgroup") if "cpuset" in l]
    return f"{platform.python_version()} {sys.platform}, Kerne {len(os.sched_getaffinity(0))}, cpuset {group}, Hauptthread {threading.current_thread() is threading.main_thread()}"


@step("Erweiterungsmodule aus dem App-Ordner")
def _():
    import _ctypes, _hashlib, _socket, mmap, zlib  # noqa: E401, F401
    return Path(_ctypes.__file__).name


@step("Signale")
def _():
    import signal
    signal.signal(signal.SIGTERM, signal.getsignal(signal.SIGTERM))


@step("Unicorn: ein ARM-Befehl")
def _():
    import unicorn
    from unicorn import arm_const as A
    uc = unicorn.Uc(unicorn.UC_ARCH_ARM, unicorn.UC_MODE_ARM)
    uc.mem_map(0x10000, 0x1000)
    uc.mem_write(0x10000, bytes.fromhex("2a00a0e3"))        # mov r0, #42
    uc.emu_start(0x10000, 0x10004)
    assert uc.reg_read(A.UC_ARM_REG_R0) == 42, uc.reg_read(A.UC_ARM_REG_R0)
    return f"r0 = 42, Unicorn {unicorn.__version__}"


def loop(words, count, hook=False):
    import struct
    import unicorn
    uc = unicorn.Uc(unicorn.UC_ARCH_ARM, unicorn.UC_MODE_ARM)
    uc.mem_map(0x10000, 0x1000)
    uc.mmio_map(0x20000, 0x1000, lambda u, o, s, d: 0, None, lambda u, o, s, v, d: None, None)
    uc.mem_write(0x10000, struct.pack(f"<{len(words)}I", *words))
    start = time.perf_counter()
    uc.emu_start(0x10000, 0, count=0, timeout=2_000_000) if not count else uc.emu_start(0x10000, 0x10000 + 4 * len(words))
    return time.perf_counter() - start


@step("Tempo: 200 Mio. Befehle ohne Python")
def _():
    # mov r1, #100000000 (0x05F5E100); subs r1, r1, #1; bne
    s = loop([0xE30E1100, 0xE34015F5, 0xE2511001, 0x1AFFFFFD], 1)
    return f"{200 / s:.0f} Mio./s"


@step("Tempo: 200.000 Lesezugriffe ueber Python")
def _():
    # mov r1, #200000 (0x30D40); mov r2, #0x20000; ldr r0, [r2]; subs r1, r1, #1; bne
    s = loop([0xE3001D40, 0xE3401003, 0xE3A02802, 0xE5920000, 0xE2511001, 0x1AFFFFFC], 1)
    return f"{0.2 / s:.2f} Mio./s"


@step("Prozess-Pool (nur anlegen)")
def _():
    from concurrent.futures import ProcessPoolExecutor
    ProcessPoolExecutor(1)         # only made: a worker that hangs would hide the steps after it
    return "Pool laesst sich anlegen"


@step("Karte mit 1 GiB im Speicher")
def _():
    import fat32
    before = memory()
    img = fat32.format_image(1024 << 20)
    made = memory()
    img[::4096] = b"\x01" * len(img[::4096])
    return f"vorher {before}, angelegt {made}, voll beschrieben {memory()} MiB"


@step("Emulator-Module")
def _():
    import check, machine, server  # noqa: E401, F401
    return "machine, check und server geladen"


REPORT["done"] = True
port, token = 8742, secrets.token_urlsafe(24)
os.environ["E2_EMU_TOKEN"] = token
REPORT["server"] = {"port": port, "token": token}
sys.argv = ["server.py", "--port", str(port)]
try:
    import server
    server.main()
except BaseException as error:
    REPORT["steps"].append({"name": "Emulator-Dienst", "ok": False, "detail": repr(error)})
threading.Event().wait()
