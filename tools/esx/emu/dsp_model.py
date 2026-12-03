# SPDX-License-Identifier: GPL-2.0-only
"""A model of the ESX-1's DSP for checks, not for sound, as tools/emu/dsp_model.py is for the Electribe 2.

The emulator does not run the DSP's own program (the .BDS, for a DSP of NEC's uPD7721x family, hergeleitet in
docs/messungen/2026-12-02-esx-startphase.md). The machine answers the host port as a mailbox (machine.py, Machine.dsp)
and stays the answer to every read. This model only listens: to what the CPU writes to the host port, to the DSP's
reset and to the DMA that feeds the DSP every frame, so a check can ask the DSP's side of a question (dsp_cases.py,
bootmap.py) instead of hooking one firmware routine.

Host port (machine.py): HDT, the data, at 0xA8000000, HST, the status, at 0xA8000002; in 8-bit mode +1 is the high
byte. PH7 is the DSP's reset, low = reset: the bootloader pulls it low at power-on, the OS's DSP loader lets go of it
(0x0C087C44, 0x0C087C6E). What the OS then sends, as the uPD7721x takes it in its host boot (hergeleitet):

    boot     in 8-bit mode the number of instructions, low byte then high byte, then the word for HST, low byte then
             high byte, all to HDT (0x0C088A8C, 0x0C088A96); then the instructions in 16-bit mode, each as two words,
             bits 15-0 first (0x0C088AEE). OS 1.02 sends 5562 instructions and HST 0x0C00
    data     every word after that, until the next reset, is for the program it booted (its data memories): counted
    frame    each frame DMA channel 0 takes 402 words from HDT (the audio task 0x0C088478), the CPU writes 0xAAAA to
             HDT and channel 1 sends 1000 words (the DEI0 handler 0x0C08858C)

A transfer the DSP would not take as sent is a fault: a byte or a word before the boot's header is whole (no reset
before it, or a header cut short), a reset while a boot still waits for instructions ("short"), a byte after the header
("mode"), a write to the port at another address than HDT ("port"), a frame that goes out without the 0xAAAA in
front, or comes in while the last one has not gone out ("frame").

    from dsp_model import DspModel
    dsp = DspModel.attach(machine)
    ...                               # run the firmware
    dsp.boots, dsp.frames, dsp.faults
"""

import machine as board

HDT, HST = 0x00, 0x02           # offsets of the host port: data, status; +1 the high byte in 8-bit mode
RESET = 0x80                    # PH7: the DSP's reset, low = reset
HEADER_BYTES = 4                # instructions low, high, HST low, high
WORDS_PER_INSTRUCTION = 2
MARK = 0xAAAA                   # what the CPU writes between a frame's words in and its words out


def _dsp_port(addr):
    return 0x08000000 <= addr & 0x1FFFFFFF < 0x0C000000


class DspModel:
    """What the CPU told the DSP over the host port and by DMA."""

    def __init__(self, machine):
        if getattr(machine, 'dsp_backend', None) is not None:
            raise ValueError('a DSP model cannot replace DSP backend responses')
        self.m = machine
        self.resets = 0             # times the DSP's reset was let go of
        self.boots = []             # {"ms", "instructions", "hst", "words"} for every boot, in order
        self.data_words = 0         # words for the booted program, after its instructions
        self.frames = []            # [ms, words in, whether 0xAAAA came between, words out] for every frame, in order
        self.faults = []            # (device time in ms, kind, detail) for every transfer the DSP would not take as sent
        self._held = None           # the reset: True while low, None before the first write of port H
        self._header = None         # the bytes of a boot's header, after a reset; None when none is expected
        self._header_ms = None

        port, handlers = machine._dsp_port, machine.core.handlers

        def on_port(addr, value, size, write):
            if write:
                self.write(addr & 0xFF, value, size)
            return port(addr, value, size, write)
        for i, handler in enumerate(handlers):
            if handler == port:
                handlers[i] = on_port

        move = machine.chip.dma_move

        def on_dma(src, dst, unit, count, src_step, dst_step):
            if _dsp_port(src) and src_step == 0:
                self.frame_in(count)
            if _dsp_port(dst) and dst_step == 0:
                self.frame_out(count)
            return move(src, dst, unit, count, src_step, dst_step)
        machine.chip.dma_move = on_dma

        changed = machine.chip.ports.changed

        def on_changed(port_name):
            if port_name == "H":
                self.reset_pin(machine.chip.ports.level(board.PORT_H) & RESET == 0)
            return changed(port_name)
        machine.chip.ports.changed = on_changed

    @classmethod
    def attach(cls, machine):
        """The model of this machine, made on first use (one listener per machine)."""
        model = getattr(machine, "dsp_model", None)
        if model is None:
            model = machine.dsp_model = cls(machine)
        return model

    def _now(self):
        return round(self.m.time_ns / 1e6, 2)

    def fault(self, kind, detail):
        self.faults.append((self._now(), kind, detail))

    # ---- the host port -------------------------------------------------------------
    def reset_pin(self, low):
        """The level of the DSP's reset after a write of port H."""
        if low and self._held is False and self.boots and self.waiting():
            b = self.boots[-1]
            self.fault("short", f"{b['words']} of {b['instructions'] * WORDS_PER_INSTRUCTION} boot words")
        if self._held and not low:
            self.resets += 1
            self._header, self._header_ms = [], None
        self._held = low

    def waiting(self):
        """Whether the last boot still waits for instructions."""
        return bool(self.boots) and self.boots[-1]["words"] < self.boots[-1]["instructions"] * WORDS_PER_INSTRUCTION

    def write(self, offset, value, size):
        """One write of the CPU to the host port. A fault names where and what kind, never the value written: that
        may be a word of the DSP program (the .BDS), and faults go into the check's result."""
        if offset & ~1 != HDT:
            self.fault("port", f"a write at +0x{offset:02X}")
            return
        if size == 1:
            if self._header is None:
                self.fault("mode" if self.boots else "header", f"a byte at +{offset}")
                return
            if offset != len(self._header) % 2:
                self.fault("header", f"byte {len(self._header)} at +{offset}")
            if self._header_ms is None:
                self._header_ms = self._now()
            self._header.append(value & 0xFF)
            if len(self._header) == HEADER_BYTES:
                h = self._header
                self.boots.append({"ms": self._header_ms, "instructions": h[0] | h[1] << 8, "hst": h[2] | h[3] << 8,
                                   "words": 0})
                self._header = None
            return
        if self._header is not None or not self.boots:
            self.fault("header", "a word before a whole header")
            return
        if self.waiting():
            self.boots[-1]["words"] += 1
        elif self.frames and self.frames[-1][2] is None and self.frames[-1][3] is None:
            if value != MARK:
                self.fault("frame", f"another word where 0x{MARK:04X} belongs")
            self.frames[-1][2] = value == MARK
        else:
            self.data_words += 1

    # ---- the frames ----------------------------------------------------------------
    def frame_in(self, count):
        if self.frames and self.frames[-1][3] is None:
            self.fault("frame", f"words in at {self.frames[-1][0]} ms went out with no frame")
        self.frames.append([self._now(), count, None, None])

    def frame_out(self, count):
        if not self.frames or self.frames[-1][3] is not None or self.frames[-1][2] is None:
            self.fault("frame", f"{count} words out without words in and 0x{MARK:04X} before them")
            self.frames.append([self._now(), None, None, count])
            return
        self.frames[-1][3] = count

    # ---- what a check asks ---------------------------------------------------------
    def uploads_ms(self):
        """Device times (ms) of every boot, the start of its header."""
        return [b["ms"] for b in self.boots]

    def whole_frames(self):
        """The frames whose words went in and out (the last one may still be under way)."""
        return [f for f in self.frames if f[1] is not None and f[3] is not None]
