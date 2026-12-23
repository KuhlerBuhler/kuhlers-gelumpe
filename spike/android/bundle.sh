#!/bin/bash
# Lays out assets/python.zip and jniLibs for the spike. Usage: bundle.sh PYTHON_PREFIX LIBUNICORN UNICORN_SITE STRIP
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd); repo=$(cd "$here/../.." && pwd); prefix=$1; main=$here/app/src/main
work=$(mktemp -d); libs=$main/jniLibs/arm64-v8a; mkdir -p "$libs" "$main/assets" "$work/lib" "$work/app/spike" "$work/app/site"
cp "$prefix"/lib/libpython3.14.so "$prefix"/lib/lib{crypto,ssl,sqlite3}_python.so "$libs/"
cp "$2" "$libs/libunicorn.so"
cp -r "$prefix/lib/python3.14" "$work/lib/"
(cd "$work/lib/python3.14" && rm -rf test idlelib tkinter turtledemo ensurepip config-3.14-* && find . -name __pycache__ -prune -exec rm -rf {} +)
cp -r "$3"/unicorn "$3"/unicorn-*.dist-info "$work/app/site/"; rm -rf "$work"/app/site/unicorn/{lib,include}
(cd "$repo" && git ls-files tools/emu tools/patch tools/dsp tools/doom tools/device data/patches data/synth-map data/lang/de data/script data/traces data/emu data/egg assets/blechy | tar cf - -T -) | tar xf - -C "$work/app"
cp "$here/spike.py" "$work/app/spike/"
find "$libs" "$work/lib" -name '*.so' -exec "$4" --strip-unneeded {} +
rm -f "$main/assets/python.zip"; (cd "$work" && zip -qr9 "$main/assets/python.zip" .)
ls -l "$libs" "$main/assets"
