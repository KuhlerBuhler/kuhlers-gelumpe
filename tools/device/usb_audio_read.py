# SPDX-License-Identifier: GPL-2.0-or-later
"""Read the sound of USB AUDIO (tools/patch/script_usb_audio.s) from an Electribe: interface 1, bulk IN endpoint 2, 16 bit stereo at
48000 frames a second. Counts the rate, the gaps and the frames that are not the test tone; MIDI on interface 0 stays untouched.

    python3 usb_audio_read.py info              # the interfaces the device shows; claims nothing
    python3 usb_audio_read.py read [SECONDS]    # reads the test tone, 10 seconds by default; exit code 1 when something is wrong

Uses libusb 1.0 through ctypes (macOS: brew install libusb, Linux: libusb-1.0-0). The test tone is frame n: left (n * 601 as int16) >> 3,
right n as uint16, so a gap shows as a jump of the right side.
"""
import argparse
import ctypes
import ctypes.util
import struct
import sys
import time

KORG, ELECTRIBES = 0x0944, (0x012E, 0x012D)
INTERFACE, ENDPOINT, RATE = 1, 0x82, 48000
TRANSFER = 16 * 512
TIMEOUT_MS = 1000
LIBUSB_TIMEOUT = -7


class Tone:
    """Checks the bytes of the test tone as they come: `frames`, `gaps`, `missing` frames in them, `wrong` frames of another left side.
    `where` holds what `feed` was told about the transfer of each gap."""

    def __init__(self):
        self.frames = self.gaps = self.missing = self.wrong = 0
        self.next = None
        self.where = []

    def feed(self, data, about=None):
        for left, right in struct.iter_unpack("<hH", data):
            if self.next is not None and right != self.next:
                self.gaps += 1
                self.missing += (right - self.next) & 0xFFFF
                self.where.append(about)
            step = right * 601 & 0xFFFF
            if left != (step - 0x10000 if step & 0x8000 else step) >> 3:
                self.wrong += 1
            self.next = (right + 1) & 0xFFFF
            self.frames += 1


class EndpointDescriptor(ctypes.Structure):
    _fields_ = [("bLength", ctypes.c_uint8), ("bDescriptorType", ctypes.c_uint8), ("bEndpointAddress", ctypes.c_uint8),
                ("bmAttributes", ctypes.c_uint8), ("wMaxPacketSize", ctypes.c_uint16), ("bInterval", ctypes.c_uint8),
                ("bRefresh", ctypes.c_uint8), ("bSynchAddress", ctypes.c_uint8), ("extra", ctypes.c_void_p), ("extra_length", ctypes.c_int)]


class InterfaceDescriptor(ctypes.Structure):
    _fields_ = [("bLength", ctypes.c_uint8), ("bDescriptorType", ctypes.c_uint8), ("bInterfaceNumber", ctypes.c_uint8),
                ("bAlternateSetting", ctypes.c_uint8), ("bNumEndpoints", ctypes.c_uint8), ("bInterfaceClass", ctypes.c_uint8),
                ("bInterfaceSubClass", ctypes.c_uint8), ("bInterfaceProtocol", ctypes.c_uint8), ("iInterface", ctypes.c_uint8),
                ("endpoint", ctypes.POINTER(EndpointDescriptor)), ("extra", ctypes.c_void_p), ("extra_length", ctypes.c_int)]


class Interface(ctypes.Structure):
    _fields_ = [("altsetting", ctypes.POINTER(InterfaceDescriptor)), ("num_altsetting", ctypes.c_int)]


class ConfigDescriptor(ctypes.Structure):
    _fields_ = [("bLength", ctypes.c_uint8), ("bDescriptorType", ctypes.c_uint8), ("wTotalLength", ctypes.c_uint16),
                ("bNumInterfaces", ctypes.c_uint8), ("bConfigurationValue", ctypes.c_uint8), ("iConfiguration", ctypes.c_uint8),
                ("bmAttributes", ctypes.c_uint8), ("MaxPower", ctypes.c_uint8), ("interface", ctypes.POINTER(Interface)),
                ("extra", ctypes.c_void_p), ("extra_length", ctypes.c_int)]


class Usb:
    def __init__(self):
        path = ctypes.util.find_library("usb-1.0") or "/opt/homebrew/lib/libusb-1.0.dylib"
        try:
            self.lib = ctypes.CDLL(path)
        except OSError as missing:
            raise SystemExit("libusb 1.0 is not installed") from missing
        self.lib.libusb_open_device_with_vid_pid.restype = ctypes.c_void_p
        self.lib.libusb_get_device.restype = ctypes.c_void_p
        self.lib.libusb_error_name.restype = ctypes.c_char_p
        self.context = ctypes.c_void_p()
        self.check(self.lib.libusb_init(ctypes.byref(self.context)), "libusb_init")
        for product in ELECTRIBES:
            handle = self.lib.libusb_open_device_with_vid_pid(self.context, KORG, product)
            if handle:
                self.handle = ctypes.c_void_p(handle)
                return
        raise SystemExit("no Electribe on USB, or no right to open it")

    def check(self, code, what):
        if code < 0:
            raise SystemExit(f"{what}: {self.lib.libusb_error_name(code).decode()}")
        return code

    def interfaces(self):
        """(number, class, [endpoint addresses]) of every interface, from the descriptor the system holds."""
        config = ctypes.POINTER(ConfigDescriptor)()
        device = ctypes.c_void_p(self.lib.libusb_get_device(self.handle))
        self.check(self.lib.libusb_get_active_config_descriptor(device, ctypes.byref(config)), "configuration descriptor")
        rows = []
        for i in range(config.contents.bNumInterfaces):
            alt = config.contents.interface[i].altsetting[0]
            rows.append((alt.bInterfaceNumber, alt.bInterfaceClass, [alt.endpoint[k].bEndpointAddress for k in range(alt.bNumEndpoints)]))
        self.lib.libusb_free_config_descriptor(config)
        return rows

    def read(self, seconds, feed):
        """Reads EP2 for `seconds`, gives the bytes to `feed`, with them the times of this transfer and the one before:
        (seconds since the start, [(ms the computer was away before it, ms it took), ...]). Returns (seconds measured, timeouts)."""
        self.check(self.lib.libusb_claim_interface(self.handle, INTERFACE), "claim interface 1")
        try:
            buffer, got, timeouts = (ctypes.c_ubyte * TRANSFER)(), ctypes.c_int(), 0
            # What waited in the device before the first read is older than the measurement.
            for _ in range(4):
                self.lib.libusb_bulk_transfer(self.handle, ENDPOINT, buffer, TRANSFER, ctypes.byref(got), TIMEOUT_MS)
            begun = came = time.monotonic()
            last = (0.0, 0.0)
            while time.monotonic() - begun < seconds:
                asked = time.monotonic()
                code = self.lib.libusb_bulk_transfer(self.handle, ENDPOINT, buffer, TRANSFER, ctypes.byref(got), TIMEOUT_MS)
                if code == LIBUSB_TIMEOUT:
                    timeouts += 1
                else:
                    self.check(code, "read endpoint 2")
                away, came = asked - came, time.monotonic()
                this = (round(away * 1000, 1), round((came - asked) * 1000, 1))
                feed(bytes(buffer[:got.value & -64]), (round(came - begun, 2), [last, this]))
                last = this
            return time.monotonic() - begun, timeouts
        finally:
            self.lib.libusb_release_interface(self.handle, INTERFACE)

    def close(self):
        self.lib.libusb_close(self.handle)
        self.lib.libusb_exit(self.context)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("what", choices=("info", "read"))
    parser.add_argument("seconds", nargs="?", type=float, default=10.0)
    args = parser.parse_args()
    usb = Usb()
    try:
        rows = usb.interfaces()
        for number, kind, endpoints in rows:
            print(f"interface {number}: class {kind:02X}, endpoints {' '.join(f'{e:02X}' for e in endpoints) or 'none'}")
        if args.what == "info":
            return 0
        if (INTERFACE, 0xFF, [ENDPOINT]) not in rows:
            raise SystemExit("no sound interface: USB AUDIO is off, or the firmware has none")
        tone = Tone()
        took, timeouts = usb.read(args.seconds, tone.feed)
        rate = tone.frames / took
        print(f"{tone.frames} frames in {took:.1f} s: {rate:.0f} a second; {tone.gaps} gaps with {tone.missing} frames missing, "
              f"{tone.wrong} wrong frames, {timeouts} timeouts")
        for at, transfers in tone.where[:20]:
            print(f"  gap at {at} s: " + ", then ".join(f"away {away} ms, transfer {took} ms" for away, took in transfers))
        return 0 if tone.gaps == tone.wrong == timeouts == 0 and abs(rate / RATE - 1) < 0.01 else 1
    finally:
        usb.close()


if __name__ == "__main__":
    sys.exit(main())
