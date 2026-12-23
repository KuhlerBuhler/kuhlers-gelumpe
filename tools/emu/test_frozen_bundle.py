"""The app's emulator is a PyInstaller onefile build (build-sidecar.mjs). Frozen, every module sits flat in the temporary
folder sys._MEIPASS (on Windows %LOCALAPPDATA%\\Temp\\_MEIxxxx), so Path(__file__).resolve().parents[2] is %LOCALAPPDATA%
and a data file read from there is missing (issue #782: the preset cases looked for AppData\\Local\\data\\patches\\fx-catalog.json).

This test lays the modules and the data files of bundle-files.json out the same way, two folders below a stand-in for
%LOCALAPPDATA%, and reads the data files the check's cases read, in a fresh interpreter that believes it is frozen."""
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
EMU = ROOT / "tools" / "emu"
FILES = json.loads((EMU / "bundle-files.json").read_text())      # what build-sidecar.mjs bundles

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
    """The onefile bundle's layout: the modules flat, the data where the list puts it."""
    for folder in FILES["modules"]:
        for f in sorted((ROOT / folder).glob("*.py")):
            if not (mei / f.name).exists():
                shutil.copy(f, mei / f.name)
    for src, dst in FILES["data"]:
        target = mei / dst
        target.mkdir(parents=True, exist_ok=True)
        for source in ROOT.glob(src):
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

    def test_the_check_loads_from_the_files_the_android_app_gets(self):
        """build-android.mjs keeps every file's own place; a folder missing in the list shows up here, not on the phone."""
        with tempfile.TemporaryDirectory() as tmp:
            app = Path(tmp)
            for folder in FILES["modules"]:
                (app / folder).mkdir(parents=True)
                for f in (ROOT / folder).glob("*.py"):
                    if not f.name.startswith("test_"):
                        shutil.copy(f, app / folder / f.name)
            for src, _ in FILES["data"]:
                for source in ROOT.glob(src):
                    target = app / source.relative_to(ROOT)
                    target.parent.mkdir(parents=True, exist_ok=True)
                    (shutil.copytree if source.is_dir() else shutil.copy)(source, target)
            r = subprocess.run([sys.executable, "-B", "-c", "import check"], cwd=app / "tools" / "emu", capture_output=True, text=True, timeout=120)
            self.assertEqual(r.returncode, 0, r.stderr[-2000:])


if __name__ == "__main__":
    unittest.main()
