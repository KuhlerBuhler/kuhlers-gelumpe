# SPDX-License-Identifier: GPL-2.0-only
"""The half of a local emulator service that knows no device: who may use it, how it answers, how it ends.

A service runs one emulated device on a thread of its own and adds the routes for it (server.py for the Electribe 2).
What does not depend on the device is here, so the guard in front of every service is one piece of code: a service
listens on 127.0.0.1 (GELUMPE_HOST or --host, a container needs 0.0.0.0) and answers only requests that carry the
token printed at start and come from an allowed origin, because any web page in the browser can reach 127.0.0.1.
Every answer is JSON, errors are {"error": German text}; /status and /events (server-sent events) are the same for
every device. Only the Python standard library is used.
"""

import _thread
import hmac
import json
import os
import queue
import secrets
import signal
import sys
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import check_stop
import lifetime

HARD_EXIT_S = 10


class Conflict(Exception):
    """Fine request, wrong moment: the answer is 409 and the message says what to do first."""


class Events:
    """The status of a service and the stream of events to every page that listens."""

    def __init__(self):
        self.lock = threading.Lock()
        self.clients = []
        self.lagging = set()                # clients that lost an LED change: they get the whole table before the next one
        self.status = {}

    def greeting(self):
        """What a page gets first when it starts listening: the status, then what the device shows (a service adds it)."""
        return [("status", self.status)]

    def report(self):
        """What GET /status answers: the status; a service may add what only a request asks for."""
        return self.status

    def subscribe(self):
        q = queue.Queue(maxsize=256)
        with self.lock:
            self.clients.append(q)
        for event in self.greeting():
            q.put(event)
        return q

    def unsubscribe(self, q):
        with self.lock:
            if q in self.clients:
                self.clients.remove(q)
            self.lagging.discard(q)

    def publish(self, kind, data, table=None):
        """An event to every page. A slow page skips frames; one that missed LED changes gets `table`, the whole LED table,
        before the next ones, so it never shows a state the firmware did not send."""
        with self.lock:
            for q in self.clients:
                try:
                    if table is not None and q in self.lagging:
                        q.put_nowait(("leds", table))
                        self.lagging.discard(q)
                    q.put_nowait((kind, data))
                except queue.Full:
                    if table is not None:
                        self.lagging.add(q)

    def set_status(self, **changes):
        self.status = {**self.status, **changes}
        self.publish("status", self.status)


class Handler(BaseHTTPRequestHandler):
    """The checks and answers every route shares, and the routes every service has: GET /status and /events. A service
    subclasses it with `get(path)` and `post(path)` for its own routes, which run once the request has passed the checks."""
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt, *args):
        pass

    # ---- checks ----------------------------------------------------------
    def _origin(self):
        return self.headers.get("Origin")

    def _allowed(self, need_token=True):
        port = self.server.server_address[1]
        if self.headers.get("Host") not in (f"127.0.0.1:{port}", f"localhost:{port}"):
            return self._fail(403, "Falscher Host.")
        origin = self._origin()
        if origin is not None and origin not in self.server.origins:
            return self._fail(403, "Diese Seite darf den Emulator nicht steuern.")
        if need_token:
            given = parse_qs(urlparse(self.path).query).get("token", [""])[0] or self.headers.get("X-Emu-Token", "")
            if not hmac.compare_digest(given.encode(), self.server.token.encode()):
                return self._fail(401, "Schlüssel fehlt oder ist falsch.")
        return True

    def _cors(self):
        origin = self._origin()
        if origin in self.server.origins:
            self.send_header("Access-Control-Allow-Origin", origin)
            self.send_header("Vary", "Origin")

    def _send(self, code, body, ctype="application/json", headers=None):
        data = body if isinstance(body, bytes) else json.dumps(body).encode()
        self.send_response(code)
        self._cors()
        for k, v in (headers or {}).items():
            self.send_header(k, v)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def _fail(self, code, message):
        self._send(code, {"error": message})
        return False

    def _body(self, limit):
        try:
            n = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            n = -1
        if n < 0 or n > limit:
            self.close_connection = True       # the unread body would be parsed as the next request
            self._fail(413, "Die Datei ist zu groß.")
            return None
        return self.rfile.read(n)

    # ---- routes ----------------------------------------------------------
    def do_OPTIONS(self):
        if not self._allowed(need_token=False):
            return
        self.send_response(204)
        self._cors()
        self.send_header("Access-Control-Allow-Methods", "GET, POST")
        self.send_header("Access-Control-Allow-Headers", "Content-Type, X-Emu-Token")
        self.send_header("Access-Control-Allow-Private-Network", "true")
        self.send_header("Content-Length", "0")
        self.end_headers()

    def do_GET(self):
        if not self._allowed():
            return
        path = urlparse(self.path).path
        if path == "/status":
            return self._send(200, self.server.service.report())
        if path == "/events":
            return self._events()
        self.get(path)

    def do_POST(self):
        if not self._allowed():
            return
        self.post(urlparse(self.path).path)

    def get(self, path):
        """A GET route of the device, past the checks."""
        self._fail(404, "Unbekannter Pfad.")

    def post(self, path):
        """A POST route of the device, past the checks."""
        self._fail(404, "Unbekannter Pfad.")

    def _events(self):
        service = self.server.service
        q = service.subscribe()              # before the headers: a client that has them is already on the list and misses no event
        try:
            self.send_response(200)
            self._cors()
            self.send_header("Content-Type", "text/event-stream")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Connection", "keep-alive")
            self.end_headers()
            while True:
                try:
                    kind, data = q.get(timeout=15)
                    chunk = f"event: {kind}\ndata: {json.dumps(data)}\n\n"
                except queue.Empty:
                    chunk = ": keep-alive\n\n"
                self.wfile.write(chunk.encode())
                self.wfile.flush()
        except ConnectionError:           # the page went away: a broken pipe, a reset, or on Windows an abort
            pass
        finally:
            service.unsubscribe(q)
            self.close_connection = True


class Server(ThreadingHTTPServer):
    """The HTTP server of one service: its routes (a Handler subclass), the service behind them (an Events), the token
    and the origins allowed to use it."""
    daemon_threads = True

    def __init__(self, address, handler, service, token, origins):
        self.service, self.token, self.origins = service, token, set(origins)
        super().__init__(address, handler)

    def handle_error(self, request, client_address):
        # A page that went away is no error, and its traceback could hit the end of the process and abort it.
        if not isinstance(sys.exc_info()[1], ConnectionError):
            super().handle_error(request, client_address)


def serve(handler, service, port, token=None, origins=(), host="127.0.0.1"):
    """The server of `service` with the routes of `handler`, not serving yet. Returns it, the token (a new one when none
    is given) and the service."""
    token = token or secrets.token_urlsafe(16)
    return Server((host, port), handler, service, token, origins), token, service


def allowed_origins(page, extra=()):
    """The origins whose pages may use a service: the editor page, as 127.0.0.1 and as localhost, and the desktop app,
    which attaches to a running service (service.json) from its own origin; the token still guards it."""
    return {page, page.replace("127.0.0.1", "localhost"), "tauri://localhost", "http://tauri.localhost",
            "https://tauri.localhost", *extra}


def announce(folder, port, token):
    """Port and token for the desktop app in <folder>/service.json, owner only. Returns the file, which the service
    removes when it leaves (withdraw)."""
    path = Path(folder) / "service.json"
    try:
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w") as f:
            # version: the desktop app that started us; another version does not reuse this service.
            json.dump({"port": port, "token": token, "pid": os.getpid(), "version": os.environ.get("GELUMPE_APP_VERSION")}, f)
    except OSError as error:
        print(f"service.json: {error}", file=sys.stderr)
    return path


def withdraw(path):
    """Removes the service.json of announce."""
    try:
        Path(path).unlink()
    except OSError:
        pass


def leave_on_signals():
    """SIGINT, SIGTERM and SIGHUP end the service through the KeyboardInterrupt path of its main(), which saves what the device
    keeps (its card and its storage)."""
    def leave(*_):
        # If the way out hangs (a stuck machine thread), do not stay behind as a process nobody owns.
        hard_exit()
        check_stop.request()               # the exit waits for the workers of a running check
        # A second signal, such as "stop" tapped twice or Ctrl+C passed on by the starter, must not break off the save below.
        for name in ("SIGINT", "SIGTERM", "SIGHUP"):
            if hasattr(signal, name):
                signal.signal(getattr(signal, name), signal.SIG_IGN)
        raise KeyboardInterrupt            # unwinds to the save in main(), also for kill and a closed terminal

    for name in ("SIGINT", "SIGTERM", "SIGHUP"):
        # A service started in the background ignores Ctrl+C, and that stays so.
        if hasattr(signal, name) and not (name == "SIGINT" and signal.getsignal(signal.SIGINT) == signal.SIG_IGN):
            signal.signal(getattr(signal, name), leave)


def watch_parent(pids):
    """Stop this service when any of the processes that started it (the desktop app, a test run, the
    launcher script) is gone, however it ended."""
    def stop():
        # Both end in the KeyboardInterrupt path of main(), which saves card and flash. SIGTERM has a
        # handler of ours; interrupt_main does nothing when the parent started us with SIGINT ignored.
        # On Windows nothing else ends a way out that hangs, and a service left behind is what the next app
        # finds in service.json, so the same hard exit as leave_on_signals.
        if sys.platform == "win32":
            hard_exit()
            _thread.interrupt_main()
        else:
            os.kill(os.getpid(), signal.SIGTERM)

    lifetime.watch(pids, stop)


IDLE_S = 60                 # the Android app: the service ends this long after its last use


def watch_idle(service, seconds, step=1.0):
    """Stop this service once nothing has used it for `seconds`; it leaves like after a SIGTERM."""
    def run():
        used = time.monotonic()
        while time.monotonic() - used < seconds:
            time.sleep(step)
            if service.in_use:
                used = time.monotonic()
        os.kill(os.getpid(), signal.SIGTERM)

    threading.Thread(target=run, daemon=True).start()


LOG_MAX = 1 << 20           # bytes of the Android app's log


def watch_log(fd, limit, step=10.0):
    """Empty the log behind `fd` (opened with O_APPEND) whenever it has grown past `limit` bytes."""
    def run():
        while True:
            time.sleep(step)
            size = os.fstat(fd).st_size
            if size > limit:
                os.ftruncate(fd, 0)
                os.write(fd, f"Protokoll geleert, es war {size} Bytes groß\n".encode())

    threading.Thread(target=run, daemon=True).start()


def hard_exit():
    """Ends the process after HARD_EXIT_S, for when the way out (saving card and flash) hangs."""
    timer = threading.Timer(HARD_EXIT_S, os._exit, (1,))
    timer.daemon = True
    timer.start()


def inside_temp(path):
    """Whether `path` is a folder below the system's temporary folder, not that folder itself."""
    return Path(tempfile.gettempdir()).resolve() in Path(path).resolve().parents
