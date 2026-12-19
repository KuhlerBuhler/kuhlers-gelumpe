"""The app's emulator is a PyInstaller onefile build (build-sidecar.mjs). Frozen, every module sits flat in the temporary
folder sys._MEIPASS (on Windows %LOCALAPPDATA%\\Temp\\_MEIxxxx), so Path(__file__).resolve().parents[2] is %LOCALAPPDATA%
and a data file read from there is missing (issue #782: the preset cases looked for AppData\\Local\\data\\patches\\fx-catalog.json).

This test lays the modules and the --add-data files of build-sidecar.mjs out the same way, two folders below a stand-in for
%LOCALAPPDATA%, and reads the data files the check's cases read, in a fresh interpreter that believes it is frozen."""
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
EMU = ROOT / "tools" / "emu"
FOLDERS = ("tools/emu", "tools/patch", "tools/doom", "tools/dsp", "tools/device")   # build-sidecar.mjs --paths

PROBE = r"""
import sys
sys.frozen = True
sys._MEIPASS = sys.argv[1]
sys.path.insert(0, sys._MEIPASS)
import preset_cases, sysex_trace, egg_sample
assert preset_cases.CATALOG.is_file(), preset_cases.CATALOG
assert preset_cases.json.loads(preset_cases.CATALOG.read_text())["presets"]
assert sysex_trace.closed_regions("red") and sysex_trace.closed_regions("ht")
assert egg_sample.read_wav()
from pathlib import Path
assert all((Path(sys._MEIPASS) / "data" / "lang" / "de" / f"korg-{b}.json").is_file() for b in ("hacktribe", "stock", "synth"))   # check.py LANG_TEXTS
print("ok")
"""


def bundle(mei):
    """The onefile bundle's layout: the modules flat, the data where --add-data puts it."""
    for folder in FOLDERS:
        for f in sorted((ROOT / folder).glob("*.py")):
            if not (mei / f.name).exists():
                shutil.copy(f, mei / f.name)
    build = (EMU / "build-sidecar.mjs").read_text()
    pairs = re.findall(r'"--add-data", `\$\{path\("([^"]+)"\)\}\$\{sep\}([^`]+)`', build)
    if 'readdirSync(path("../patch")).filter(f => /\\.s$/.test(f))' in build:
        pairs += [(f"../patch/{f.name}", "tools/patch") for f in (ROOT / "tools" / "patch").glob("*.s")]
    assert any(src.endswith("data/patches") for src, _ in pairs), "the add-data list was not read"
    for src, dst in pairs:
        source, target = (EMU / src).resolve(), mei / dst
        target.mkdir(parents=True, exist_ok=True)
        if source.is_dir():
            shutil.copytree(source, target, dirs_exist_ok=True)
        else:
            shutil.copy(source, target / source.name)


class FrozenBundleTest(unittest.TestCase):
    def test_cases_read_their_data_from_the_bundle(self):
        with tempfile.TemporaryDirectory() as tmp:
            local = Path(tmp).resolve() / "Local"            # stands in for %LOCALAPPDATA%
            mei = local / "Temp" / "_MEI1"
            mei.mkdir(parents=True)
            bundle(mei)
            r = subprocess.run([sys.executable, "-I", "-c", PROBE, str(mei)], cwd=local, capture_output=True, text=True,
                               timeout=120)
            self.assertEqual(r.returncode, 0, r.stderr.replace(tmp, "<tmp>")[-2000:])
            self.assertEqual(r.stdout.strip(), "ok")


if __name__ == "__main__":
    unittest.main()
