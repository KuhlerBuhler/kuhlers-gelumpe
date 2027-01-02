# SPDX-License-Identifier: GPL-2.0-only
"""The computer's MIDI ports for a device tool, on an emulated Electribe: `ask` and `pipe` as tools/device/usbfile.py's Link takes them
(led_show.mido_ask, usbfile.mido_pipe), over USB (musb.py) or over DIN.

    line = Line(dev, "usb")
    link = usbfile.Link(line.ask, line.pipe())
    usbfile.put(link, 0, data)

Every wait is device time: `receive(seconds)` runs the device until an answer comes or the seconds have passed, and it looks for one as
often as the tool's own loop does on a computer (mido_pipe every 0.5 ms, mido_ask every 5 ms). Over USB the host keeps one port: an
answer `ask` took is not waiting a second time in the pipe, which usbfile.Link then finds empty when it drops the echoes.
"""

ASK_POLL = 0.005        # led_show.mido_ask: time.sleep(0.005) between looks
PIPE_POLL = 0.0005      # usbfile.mido_pipe: time.sleep(0.0005)
ASK_WAIT = 6.0          # led_show.mido_ask gives up after 6 s


class Line:
    def __init__(self, dev, transport="usb"):
        if transport not in ("usb", "din"):
            raise ValueError(transport)
        self.dev, self.m, self.transport = dev, dev.m, transport
        self.queue = []
        if transport == "usb":
            self.m.usb_connect()
            self.dev.run(0.5)                # the host's 100 ms before the bus reset, then the enumeration
            if self.m.usb.phase != "configured":
                raise RuntimeError(f"USB: the device was not configured (host at {self.m.usb.phase})")

    def _poll(self):
        self.queue += self.m.usb_midi_out() if self.transport == "usb" else self.m.midi_out()
        if self.m.asserts:
            raise SystemExit(f"emulator: firmware assertion {self.m.asserts[0]}")

    def send(self, message):
        if self.transport == "usb":
            self.m.usb_midi(bytes(message))
        else:
            self.m.midi(bytes(message))

    def receive(self, seconds, poll=PIPE_POLL):
        end = self.m.time_ns + seconds * 1e9
        while True:
            self._poll()
            if self.queue:
                return list(self.queue.pop(0))
            if self.m.time_ns >= end:
                return None
            before = self.m.time_ns
            self.dev.run(min(poll, (end - self.m.time_ns) / 1e9))
            # A rest shorter than the float clock can step (1.9e-15 s at 15.25 s: run_until's target rounds back onto time_ns)
            # or a device that stopped lets no time pass; the wait ends there instead of looping forever.
            if self.m.time_ns == before:
                end = before

    def ask(self, message):
        self._poll()
        self.queue.clear()
        self.send(message)
        got = self.receive(ASK_WAIT, ASK_POLL)
        if got is None:
            raise SystemExit("no answer; stopping")
        return got

    def pipe(self):
        return self.send, self.receive
