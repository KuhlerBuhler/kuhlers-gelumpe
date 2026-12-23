# SPDX-License-Identifier: GPL-2.0-only
"""The user's wish to end a check: one byte that all threads and interpreters of this process see (parallel.py)."""

import ctypes

_flag = ctypes.c_ubyte(0)


class Stopped(Exception):
    """The check was ended before its result."""


def address():
    return ctypes.addressof(_flag)


def attach(at):
    """In another interpreter of the same process: use the byte at `at`, which address() gave there."""
    global _flag
    _flag = ctypes.c_ubyte.from_address(at)


def request(on=True):
    _flag.value = on


def requested():
    return bool(_flag.value)


def check():
    if _flag.value:
        raise Stopped
