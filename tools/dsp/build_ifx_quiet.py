#!/usr/bin/env python3
"""Assemble the owned IFX DSP code with a local GNU bfin-elf binutils build."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[2]


def build(binutils):
    source = ROOT / 'tools/patch/ifx_quiet_dsp.s'
    output = dict(sourceSha256=hashlib.sha256(source.read_bytes().replace(b'\r\n', b'\n')).hexdigest())
    with tempfile.TemporaryDirectory() as directory:
        work = Path(directory)
        for name, cave in (('red', 0xFFA0B89C), ('blue', 0xFFA0B684)):
            constants = dict(SYNTH=int(name == 'blue'), UNIT_BASE=0xFF9007CC, MONITOR_CAVE=cave,
                             MIX_JOIN=0xFFA01B16 if name == 'blue' else 0xFFA01B9A,
                             LOADER=0x18414 if name == 'blue' else 0x1859C,
                             PART_BASE=0xFF800AA0 if name == 'blue' else 0xFF800B08,
                             DESCRIPTORS=0x4C74 if name == 'blue' else 0x4C30,
                             PARAMETER=0x17E04 if name == 'blue' else 0x17DC4,
                             COMMIT=0x01F0E3CC if name == 'blue' else 0x01F0E468,
                             DRAIN=0x01F0E3F0 if name == 'blue' else 0x01F0E48C)
            source_text = source.read_text()
            for symbol, value in constants.items():
                source_text = source_text.replace(f'{symbol} & 0xffff', str(value & 0xFFFF)).replace(f'{symbol} >> 16', str(value >> 16))
                source_text = source_text.replace(f'(LOADER + 4) & 0xffff', str((constants['LOADER'] + 4) & 0xFFFF))
                source_text = source_text.replace(f'(LOADER + 4) >> 16', str((constants['LOADER'] + 4) >> 16))
            own_source = work / 'code.s'
            own_source.write_text(source_text)
            arguments = [argument for key, value in constants.items() for argument in ('--defsym', f'{key}={value}')]
            subprocess.run([str(binutils / 'gas/as-new'), *arguments, str(own_source), '-o', str(work / 'code.o')], check=True)
            script = work / 'code.ld'
            effect = 0xFFA0A258 if name == 'blue' else 0xFFA0A470
            script.write_text(f'SECTIONS {{ .text 0x01f18000 : {{ *(.text) }} .monitor {cave:#x} : {{ *(.monitor) }} .effect {effect:#x} : {{ *(.effect) }} .metadata 0x01f19000 : {{ *(.metadata) }} }}')
            subprocess.run([str(binutils / 'ld/ld-new'), '-T', str(script), '-o', str(work / 'code.elf'), str(work / 'code.o')], check=True)
            output[name] = {}
            for section, key in (('text', 'payload'), ('monitor', 'monitor'), ('effect', 'effect'), ('metadata', 'metadata')):
                subprocess.run([str(binutils / 'binutils/objcopy'), '-O', 'binary', '-j', '.' + section,
                                str(work / 'code.elf'), str(work / 'code.bin')], check=True)
                output[name][key] = (work / 'code.bin').read_bytes().hex()
    return output


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--binutils', required=True, type=Path)
    args = parser.parse_args()
    output = build(args.binutils.resolve())
    (ROOT / 'tools/patch/ifx_quiet_dsp-code.json').write_text(json.dumps(output, indent=2) + '\n')


if __name__ == '__main__':
    main()
