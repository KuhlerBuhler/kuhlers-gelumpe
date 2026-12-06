# SPDX-License-Identifier: GPL-2.0-only
"""Direct native DATA UTILITY navigation for emulator probes."""
import struct

from unicorn import UC_HOOK_CODE
from unicorn.arm_const import UC_ARM_REG_R1

from splash_cases import SWITCH_SCREEN
from tools.patch.script_hooks import DUG_STATE

DU_LAST_AT = 0xC0691228
SET_TITLE = 0xC00857E4
NATIVE_STATES = {
    'export pattern': 0, 'export all pattern': 1, 'import pattern': 2,
    'import all pattern': 3, 'initialize pattern': 4, 'export audio': 5,
    'export p.set audio': 6, 'export chain audio': 7, 'import sample': 8,
    'export sample': 9, 'export all sample': 10, 'card format': 11,
    'factory reset': 12, 'software update': 13,
}


def native_state(dev, title):
    """The native list state for a title on this firmware build."""
    state = NATIVE_STATES[title.lower()]
    if dev.synth:
        if 8 <= state <= 10:
            raise ValueError(f'{title} is a BLECH page on the synth')
        if state >= 11:
            state -= 3
    return state


def goto_du_function(dev, state):
    """Open a native function through its ring page and return the title it draws."""
    if not 0 <= state < (11 if dev.synth else 14):
        raise ValueError(f'not a native DATA UTILITY state: {state}')
    titles = []

    def drawn(uc, *_):
        address = uc.reg_read(UC_ARM_REG_R1)
        titles.append(bytes(uc.mem_read(address, 128)).split(b'\0')[0].decode('latin-1'))

    at = dev.a(SET_TITLE)
    hook = dev.m.uc.hook_add(UC_HOOK_CODE, drawn, begin=at, end=at)
    try:
        dev.m.uc.mem_write(DUG_STATE, bytes(4))
        if dev.screen()['number'] != 14:
            dev.call(SWITCH_SCREEN, 14, 0)
            dev.run(0.4)
        dev.m.uc.mem_write(dev.a(DU_LAST_AT), struct.pack('<I', state))
        dev.call(SWITCH_SCREEN, 15, 0)
        dev.run(0.4)
    finally:
        dev.m.uc.hook_del(hook)
    if dev.screen()['number'] != 15 or not titles:
        raise AssertionError(f'DATA UTILITY {state} did not draw: {dev.screen()}, {titles}')
    return titles[-1]
