# SPDX-License-Identifier: GPL-2.0-only
"""The virtual SD card: one fixed folder on the host that the emulated Electribe sees as its card.

The folder (~/.gelumpe/sd/card, or GELUMPE_SD_DIR, or --sd-dir) is what the user
looks into with the file manager. Cards can hold Korg samples, so it lives in the
user's home and nowhere near a checkout. Inserting the card copies the folder
into a FAT32 image in memory, which is the medium the firmware reads and writes
(sdcard.py). While the card is inserted the folder is write-protected, and
whatever the firmware changes in the image is mirrored into it: a second after
the last write, and when the card is taken out. Nothing here deletes a file
the card did not contain when it went in.

Beside it, in copy/, lies the copy of a real card while the emulator works on one: the page brings it file by file and
writes the changes back (site/app/card-copy.mjs). As long as it is there it takes the place of the emulator's own card.
"""

import hashlib
import json
import mmap
import os
import re
import shutil
import stat
import subprocess
import sys
import threading
import time
from pathlib import Path

import fat32
from fat32 import Volume, open_volume
from firmware import is_synth

MIB = 1024 * 1024
CARD_MB = 1024                # the size at which the firmware's CARD FORMAT accepts the card (measured, 2026-10-10)
IDLE_S = 1.0                  # mirror the card once the firmware has been quiet this long
STALE_S = 60.0                # ... or at the latest this long after the first unmirrored change
BUSY_S = 2.0                  # a write this recent counts as "the firmware is working on the card"
SKIP_LIMIT = 50               # how many skipped files a clone report lists
FILE_LIMIT = (1 << 32) - 1
DEFAULT_FOLDER = "hacktribe"
LAYOUT = ("Sample", "System")  # folders the firmware keeps below KORG/<name>/; System is where SOFTWARE UPDATE looks
FOLDER_OK = re.compile(r"(?=.{1,32}\Z)[A-Za-z0-9_.-]+(?: [A-Za-z0-9_.-]+)*")   # a folder name below KORG/, single spaces inside
SYNTH_FOLDER_WORD = 0x325B4       # payload offset of the synth's pool word for the path of device type 0x123
FILE_MAX = 256 * MIB          # the largest file that passes through the page (EXPORT_LIMIT in src-tauri/src/blech_card.rs)
LEFTOVERS = ("Thumbs.db", "desktop.ini")     # what file managers leave behind, never on the card
FOLDER_NAME = re.compile(rb"KORG/([A-Za-z0-9_. -]{1,32})/\x00")   # Korg's own build keeps its files in "electribe sampler", with a space


def default_dir():
    return Path(os.environ.get("GELUMPE_SD_DIR") or Path.home() / ".gelumpe" / "sd")


class CardError(Exception):
    """A request the store cannot do; the message is for the user."""


def card_folder(firmware):
    """The folder below KORG/ this firmware uses: the path literal that sits just before "e2sSample.all"."""
    data = bytes(firmware)
    payload = data[0x100:] if len(data) == 0x200100 else data
    if is_synth(payload):
        # the path function of the synth takes its folder from this pool word (tools/patch/blechtribe.py): KORG/electribe/,
        # or KORG/blechtribe/ with BLECH
        at = int.from_bytes(payload[SYNTH_FOLDER_WORD:SYNTH_FOLDER_WORD + 4], "little") - 0xC0000000
        found = FOLDER_NAME.match(payload, at) if 0 <= at < len(payload) else None
        if not found or found[1] not in (b"electribe", b"blechtribe"):
            raise CardError("Der gemessene Kartenordner der blauen Firmware fehlt.")
        return found[1].decode("ascii")
    end = data.find(b"e2sSample.all\x00")
    if end < 0:
        return DEFAULT_FOLDER
    found = FOLDER_NAME.findall(data[max(0, end - 0x200):end])
    return found[-1].decode("ascii") if found else DEFAULT_FOLDER


def open_in_file_manager(path):
    """Show a folder in the file manager of this computer."""
    if sys.platform == "win32":
        os.startfile(str(path))                       # noqa: S606 - a fixed folder of ours
        return
    command = ["open", str(path)] if sys.platform == "darwin" else ["xdg-open", str(path)]
    try:
        subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                         start_new_session=True)
    except OSError as error:
        raise CardError(f"Der Dateimanager ließ sich nicht öffnen ({error.strerror}). Der Ordner ist {path}.") from None


def _write_json(path, obj):
    tmp = path.with_name(path.name + ".tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(obj, f, indent=2, sort_keys=True)
        f.write("\n")
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, path)


class CardImage:
    """The medium the card model reads and writes (sdcard.py), kept in memory; `on_saved` mirrors it out."""

    def __init__(self, data, on_saved=None):
        self.data = data
        self.lock = threading.RLock()
        self.saving = threading.Lock()
        self.on_saved = on_saved
        self.dirty = False
        self.written = set()        # the sectors the firmware wrote since the last mirroring
        self.generation = 0
        self.dirty_since = 0.0
        self.last_write = 0.0       # monotonic time of the last change, 0 if none since loading

    @property
    def sectors(self):
        return len(self.data) // 512

    def read(self, lba):
        with self.lock:
            return bytes(self.data[lba * 512:(lba + 1) * 512])

    def write(self, lba, block):
        with self.lock:
            self.data[lba * 512:(lba + 1) * 512] = block
            self.written.add(lba)
            self.touch()

    def touch(self):
        now = time.monotonic()
        with self.lock:
            if not self.dirty:
                self.dirty, self.dirty_since = True, now
            self.generation += 1
            self.last_write = now

    def busy(self):
        return self.last_write and time.monotonic() - self.last_write < BUSY_S

    def snapshot(self):
        with self.lock:
            return bytes(self.data)

    def save(self):
        """Mirror the image out if it changed. Returns whether it did."""
        with self.saving:
            with self.lock:
                if not self.dirty:
                    return False
                generation = self.generation
            if self.on_saved:
                self.on_saved(self)
            with self.lock:
                if generation == self.generation:
                    self.dirty = False
        return True

    def due(self):
        now = time.monotonic()
        return self.dirty and (now - self.last_write >= IDLE_S or now - self.dirty_since >= STALE_S)


def _fat_name(name):
    """A host file name made fit for FAT: forbidden characters become _, trailing dots and spaces go."""
    fixed = "".join("_" if c in fat32.LFN_BAD else c for c in name).strip(" ").rstrip(". ")
    while len(fixed.encode("utf-16-le")) // 2 > fat32.NAME_MAX:
        fixed = fixed[:-1]
    return fixed or "_"


def clone_folder(volume, folder, origins=None):
    """Copy a host folder into a mounted volume, once. Returns a report; nothing in the folder is changed.
    `origins`, when given, is filled with card path -> path in the folder, for names FAT made different."""
    report = {"files": 0, "bytes": 0, "folders": 0, "renamed": 0, "skipped": []}

    def skip(path, why):
        report["skipped"].append({"path": str(path), "why": why})

    def walk(host, card_path):
        try:
            names = sorted(os.listdir(host), key=str.casefold)
        except OSError as error:
            skip(host, f"nicht lesbar: {error.strerror}")
            return
        used = set()
        for raw in names:
            child = Path(host) / raw
            if raw.startswith(".") or raw in LEFTOVERS:
                continue                                   # hidden files and what file managers leave behind
            if child.is_symlink():
                skip(child, "Verknüpfung, wird nicht verfolgt")
                continue
            name = _fat_name(raw)
            if name.casefold() in used:
                skip(child, "Name nach dem Anpassen doppelt")
                continue
            used.add(name.casefold())
            if name != raw:
                report["renamed"] += 1
            target = card_path.rstrip("/") + "/" + name
            if origins is not None:
                origins[target] = child.relative_to(folder).as_posix()
            if child.is_dir():
                volume.mkdir(target)
                report["folders"] += 1
                walk(child, target)
            elif child.is_file():
                try:
                    size = child.stat().st_size
                    if size > FILE_LIMIT:
                        skip(child, "größer als 4 GiB")
                        continue
                    volume.write(target, child.read_bytes())
                except OSError as error:
                    skip(child, f"nicht lesbar: {error.strerror}")
                    continue
                report["files"] += 1
                report["bytes"] += size
            else:
                skip(child, "weder Datei noch Ordner")

    walk(folder, "/")
    report["skipped"] = report["skipped"][:SKIP_LIMIT] if len(report["skipped"]) <= SKIP_LIMIT else \
        report["skipped"][:SKIP_LIMIT] + [{"path": "...", "why": f"{len(report['skipped']) - SKIP_LIMIT} weitere"}]
    return report


def folder_size(folder, cluster):
    """What a folder would take on a card with this cluster size, a rough upper bound for the up-front check."""
    total = 0
    for dirpath, dirnames, filenames in os.walk(folder, followlinks=False):
        dirnames[:] = [d for d in dirnames if not d.startswith(".")]
        total += cluster * 2
        for n in filenames:
            if n.startswith("."):
                continue
            try:
                size = os.lstat(os.path.join(dirpath, n)).st_size
            except OSError:
                continue
            total += -(-size // cluster) * cluster + cluster
    return total




def _signature(entry):
    return (entry.size, entry.mtime, entry.cluster)


# ---- the folder's files for the page SD-Karte. A path is the one on the card ("KORG/blechtribe/System"), names match in any
# letters as on FAT, and nothing outside the folder is reached: plain names only, no links.
def _children(folder):
    """What of a host folder the card holds (clone_folder), as its paths."""
    return [p for p in Path(folder).iterdir()
            if not p.name.startswith(".") and p.name not in LEFTOVERS and not p.is_symlink() and (p.is_dir() or p.is_file())]


def _named(folder, name):
    """The file or folder `name` in `folder`: the exact name first, else the same in other letters; None when there is none."""
    there = _children(folder)
    return next((p for p in there if p.name == name), None) or next((p for p in there if p.name.casefold() == name.casefold()), None)


def _plain(name):
    if not name or name.startswith(".") or name in LEFTOVERS or any(c in "/\\:" or c < " " for c in name):
        raise CardError(f'"{name}" ist kein Name für die Karte.')
    return name


def _place(root, path, make=False):
    """The host folder `path` lies in and its last name. `make` makes the folders on the way."""
    *folders, name = path.split("/")
    at = Path(root)
    for part in folders:
        found = _named(at, _plain(part))
        if found is None and make:
            found = at / part
            found.mkdir()
        if found is None or not found.is_dir():
            raise CardError(f"Den Ordner {'/'.join(folders)} gibt es nicht.")
        at = found
    return at, _plain(name)


def _there(root, path):
    folder, name = _place(root, path)
    return _named(folder, name)


def list_folder(root, path):
    folder = _there(root, path) if path else Path(root)
    if folder is None or not folder.is_dir():
        raise CardError(f"Den Ordner {path} gibt es nicht.")
    rows = []
    for p in _children(folder):
        info = p.stat()
        rows.append({"name": p.name, "folder": p.is_dir(), "size": 0 if p.is_dir() else info.st_size, "modified": int(info.st_mtime * 1000)})
    return rows


def read_file(root, path):
    file = _there(root, path)
    if file is None or not file.is_file():
        raise CardError(f"{path} gibt es nicht.")
    if file.stat().st_size > FILE_MAX:
        raise CardError(f"{path} ist zu groß.")
    return file.read_bytes()


def write_file(root, path, data, replace=False, make=False):
    """The bytes as the file `path`; one that is there stays until the new one is whole."""
    folder, name = _place(root, path, make)
    old = _named(folder, name)
    target = old or folder / name
    if old is None and os.path.lexists(target) or old is not None and (old.is_dir() or not replace):
        raise CardError(f"{path} gibt es schon.")
    tmp = folder / f".{name}.gelumpe-tmp"
    try:
        tmp.write_bytes(data)
        os.replace(tmp, target)
    except OSError:
        tmp.unlink(missing_ok=True)
        raise


def make_folder(root, path, make=False):
    folder, name = _place(root, path, make)
    if _named(folder, name) is not None:
        if make:
            return
        raise CardError(f"{path} gibt es schon.")
    (folder / name).mkdir()


def rename_entry(root, path, name):
    old = _there(root, path)
    if old is None:
        raise CardError(f"{path} gibt es nicht.")
    taken = _named(old.parent, _plain(name))
    if taken != old and os.path.lexists(taken or old.with_name(name)):
        raise CardError(f"{name} gibt es schon.")
    old.rename(old.with_name(name))


def delete_entry(root, path):
    """A file or an empty folder. One that is gone already is not an error."""
    old = _there(root, path)
    if old is None:
        return
    if not old.is_dir():
        old.unlink()
        return
    if _children(old):
        raise CardError(f"Der Ordner {path} ist nicht leer.")
    for left in old.iterdir():
        if left.is_file() and (left.name == ".DS_Store" or left.name.startswith("._") or left.name in LEFTOVERS):
            left.unlink()
    old.rmdir()


def _tree(root):
    """Card path -> host path of every folder and file below `root`, without the folder KORG itself."""
    found = {}

    def walk(folder, prefix):
        for p in sorted(_children(folder)):
            if prefix or p.name != "KORG":
                found[prefix + p.name] = p
            if p.is_dir():
                walk(p, f"{prefix}{p.name}/")

    walk(root, "")
    return found


def _digest(path):
    digest = hashlib.sha256()
    with open(path, "rb") as f:
        while block := f.read(MIB):
            digest.update(block)
    return digest.hexdigest()


class CardStore:
    def __init__(self, root=None, flusher=True, opener=open_in_file_manager):
        self.root = Path(root) if root else default_dir()
        self.root.mkdir(parents=True, exist_ok=True)
        try:
            os.chmod(self.root, 0o700)
        except OSError:
            pass
        self._lockfile = self._claim()
        self.own = self.root / "card"
        self.copy = self.root / "copy"
        self.copying = self.root / "copy.part"       # a copy on its way in, or one that is given up
        self.copy_note = self.root / "copy.json"
        shutil.rmtree(self.copying, ignore_errors=True)
        # the real card the copy was made of: {root, volume, files: what it held then, held: what the copy held then}
        self.source = (self._read_json(self.copy_note) or {"root": "", "volume": "", "files": {}, "held": {}}) if self.copied else None
        self.opener = opener
        self.lock = threading.RLock()
        self.sync = threading.Lock()
        self.image = None             # the CardImage while the card is inserted
        self.manifest = {}            # card path -> (signature, path in the folder, is a folder) of what the card held
        self.sync_error = None
        state = self._read_json(self.root / "state.json") or {}
        self.skeleton = [n for n in state.get("skeleton", []) if isinstance(n, str) and FOLDER_OK.fullmatch(n)]
        if self.dir.is_dir():
            self._protect(False)      # a service that died with the card in leaves the folder write-protected
        else:
            self.dir.mkdir()
            self.ensure_layout(DEFAULT_FOLDER)
        self._stop = threading.Event()
        self._thread = None
        if flusher:
            self._thread = threading.Thread(target=self._flush_loop, daemon=True)
            self._thread.start()

    def _claim(self):
        """Only one service may own the card folder at a time: two would mirror over each other."""
        f = open(self.root / ".lock", "a+")
        try:
            import fcntl
            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except ImportError:
            pass                                           # no flock here; the check is skipped
        except OSError:
            f.close()
            raise CardError(f"Der Kartenordner {self.root} wird schon von einem anderen Emulator-Dienst benutzt.")
        return f

    @staticmethod
    def _read_json(path):
        try:
            with open(path, encoding="utf-8") as f:
                return json.load(f)
        except (OSError, ValueError):
            return None

    @property
    def inserted(self):
        return self.image is not None

    @property
    def copied(self):
        return self.copy.is_dir()

    @property
    def dir(self):
        """The folder that is the card: the copy of a real card while there is one, else the emulator's own."""
        return self.copy if self.copied else self.own

    # ---- the folder ---------------------------------------------------------------
    def _protect(self, on):
        """Write-protect the whole folder, or give it back. Best effort: the file manager honours it."""
        paths = []
        for where, dirs, files in os.walk(self.dir):
            paths.extend(os.path.join(where, n) for n in files if not os.path.islink(os.path.join(where, n)))
            paths.extend(os.path.join(where, n) for n in dirs if not os.path.islink(os.path.join(where, n)))
            paths.append(where)
        dirs = {p for p in paths if os.path.isdir(p)}
        # protecting goes from the leaves to the root, giving back from the root to the leaves
        for p in sorted(paths, key=lambda p: p.count(os.sep), reverse=on):
            mode = (0o555 if p in dirs else 0o444) if on else (0o755 if p in dirs else 0o644)
            try:
                if stat.S_IMODE(os.stat(p).st_mode) != mode:
                    os.chmod(p, mode)
            except OSError:
                pass

    def ensure_layout(self, name):
        """KORG/<name>/Sample and System, the folders this firmware looks in. An empty layout made for
        another firmware is taken away again; anything with a file in it stays. A copy keeps the folders of its card."""
        if self.inserted or self.copied:
            return
        if not FOLDER_OK.fullmatch(name or ""):
            name = DEFAULT_FOLDER
        korg = self.dir / "KORG"
        with self.lock:
            for old in [n for n in self.skeleton if n != name]:
                self.skeleton.remove(old)
                for where, dirs, files in os.walk(korg / old, topdown=False):
                    if not files and not os.listdir(where):
                        os.rmdir(where)
            made = not (korg / name).exists()
            for sub in LAYOUT:
                (korg / name / sub).mkdir(parents=True, exist_ok=True)
            if made and name not in self.skeleton:
                self.skeleton.append(name)
            _write_json(self.root / "state.json", {"skeleton": self.skeleton})

    def put_system(self, name, data):
        """SYSTEM.VSB where SOFTWARE UPDATE of the firmware using KORG/<name>/ looks for it. Only with the card out."""
        if self.inserted:
            raise CardError("Die Karte muss ausgelegt sein, damit eine Datei in den Ordner kommt.")
        if not FOLDER_OK.fullmatch(name or ""):
            name = DEFAULT_FOLDER
        self.ensure_layout(name)
        target = self.dir / "KORG" / name / "System" / "SYSTEM.VSB"
        with self.lock:
            target.parent.mkdir(parents=True, exist_ok=True)
            if name == "electribe":
                other = [p.name for p in target.parent.iterdir()
                         if p.suffix.upper() == ".VSB" and p.name != "SYSTEM.VSB"]
                if other:
                    raise CardError("Im blauen System-Ordner darf nur SYSTEM.VSB liegen. Weitere Dateien: " + ", ".join(sorted(other)))
            self._keep_previous(target, data)
            tmp = target.with_name(".SYSTEM.VSB.gelumpe-tmp")
            tmp.write_bytes(data)
            os.replace(tmp, target)

    @staticmethod
    def _keep_previous(target, data):
        """A SYSTEM.VSB that is already there and differs stays as KORG/<name>/SYSTEM-vorher.VSB (outside System/, where
        the firmware does not look); an earlier SYSTEM-vorher.VSB is never overwritten, the next gets a number."""
        try:
            old = target.read_bytes()
        except FileNotFoundError:
            return
        if old == data:
            return
        folder = target.parent.parent
        for n in range(1, 1000):
            keep = folder / ("SYSTEM-vorher.VSB" if n == 1 else f"SYSTEM-vorher-{n}.VSB")
            try:
                if keep.read_bytes() == old:
                    return
            except FileNotFoundError:
                keep.write_bytes(old)
                return

    def open_folder(self):
        self.opener(self.dir)
        return str(self.dir)

    def space(self):
        """All bytes of the card and what the folder leaves of them, a lower bound (folder_size)."""
        size = CARD_MB * MIB
        return {"total": size, "free": max(0, size - folder_size(self.dir, fat32.geometry(size)[0] * 512))}

    # ---- the copy of a real card --------------------------------------------------
    def _no_copy(self):
        if self.inserted or self.copied:
            raise CardError("Im Emulator ist schon eine Karte.")

    def begin_copy(self):
        with self.lock:
            self._no_copy()
            shutil.rmtree(self.copying, ignore_errors=True)
            (self.copying / "KORG").mkdir(parents=True)

    def use_copy(self, root, volume, files):
        """The copy brought since begin_copy is whole and becomes the card. `files` is what the real card held, for the
        page to see at the end whether it changed meanwhile."""
        with self.lock:
            self._no_copy()
            held = {}
            for path, p in _tree(self.copying).items():
                info = p.stat()
                held[path] = None if p.is_dir() else [info.st_size, info.st_mtime_ns, _digest(p)]
            source = {"root": root, "volume": volume, "files": files, "held": held}
            _write_json(self.copy_note, source)
            os.replace(self.copying, self.copy)
            self.source = source

    def copy_changes(self):
        """What the copy holds that the real card did not, by its content; the order of each list is by path. `state` names
        what the copy holds now (drop_copy)."""
        if not self.copied:
            return None
        state = self._copy_state()
        held, now = self.source["held"], _tree(self.copy)
        out = {"root": self.source["root"], "volume": self.source["volume"], "files": self.source["files"], "state": state, "added": [], "changed": [], "deleted": []}
        for path, p in now.items():
            folder = p.is_dir()
            if path not in held or (held[path] is None) != folder:
                out["added"].append({"path": path, "folder": folder})
            elif not folder:
                size, stamp, digest = held[path]
                info = p.stat()
                if info.st_size != size or (info.st_mtime_ns != stamp and _digest(p) != digest):
                    out["changed"].append({"path": path, "folder": False})
        out["deleted"] = [{"path": path, "folder": was is None} for path, was in sorted(held.items())
                          if path not in now or (was is None) != now[path].is_dir()]
        return out

    def _copy_state(self):
        rows = [(path, None if p.is_dir() else (p.stat().st_size, p.stat().st_mtime_ns)) for path, p in _tree(self.copy).items()]
        return hashlib.sha256(repr(rows).encode()).hexdigest()

    def drop_copy(self, state=None):
        """The copy goes, also one that is only half here, and the emulator's own card is the card again. With `state`
        (copy_changes) only while it holds the same: its folder is open to the file manager."""
        with self.lock:
            if self.inserted:
                raise CardError("Die Karte muss ausgelegt sein.")
            if state is not None and self.copied and state != self._copy_state():
                raise CardError("In der Kopie hat sich noch etwas geändert.")
            if self.copied:
                shutil.rmtree(self.copying, ignore_errors=True)
                os.replace(self.copy, self.copying)
                self.source = None
                self.copy_note.unlink(missing_ok=True)
                self.own.mkdir(exist_ok=True)
            shutil.rmtree(self.copying, ignore_errors=True)

    # ---- inserting -----------------------------------------------------------------
    def insert(self, folder=None):
        """Copy the folder into a fresh image and write-protect it. Returns the clone report."""
        with self.lock:
            if self.inserted:
                return None
            if folder:
                self.ensure_layout(folder)
            size = CARD_MB * MIB
            cluster = fat32.geometry(size)[0] * 512
            if folder_size(self.dir, cluster) > size:
                raise CardError(f"Der Kartenordner ist größer als die Karte ({CARD_MB} MiB). Nimm Dateien heraus.")
            # A map takes memory only for the pages in use and gives it back at once; a bytearray is a whole GiB, too much for a phone.
            img = fat32.format_image(size, img=mmap.mmap(-1, size))
            origins = {}
            vol = Volume(img)
            try:
                try:
                    report = clone_folder(vol, self.dir, origins)
                except fat32.CardFull:
                    raise CardError(f"Der Kartenordner ist größer als die Karte ({CARD_MB} MiB). Nimm Dateien heraus.") from None
                self.manifest = {path: (_signature(e), origins.get(path, path.lstrip("/")), e.is_dir) for path, e in vol.walk("/")}
            finally:
                vol.close()
            self.sync_error = None
            self.image = CardImage(img, on_saved=self._mirror)
            self._protect(True)
            return report

    def eject(self):
        """Mirror what the firmware left on the card, then give the folder back."""
        with self.lock:
            image = self.image
            if image is None:
                return
            self._mirror(image)
            self.image = None
            self.manifest = {}
            self._protect(False)

    # ---- the image goes back into the folder -----------------------------------------
    def _mirror(self, image):
        with self.sync:
            if image is not self.image:
                return
            written = set()
            try:
                with image.lock:
                    written, image.written = image.written, set()
                    vol = open_volume(image.data)
                    try:
                        now, fresh = {}, {}
                        # A file written over in place can keep its size, its first cluster and, within two seconds, its date.
                        clusters = {(lba * 512 - vol.data) // vol.csz + 2 for lba in written}
                        for path, e in vol.walk("/"):
                            now[path] = (_signature(e), e.is_dir, e.mtime)
                            if not e.is_dir and (self.manifest.get(path, (None,))[0] != _signature(e)
                                                 or clusters and e.cluster and not clusters.isdisjoint(vol.chain(e.cluster))):
                                fresh[path] = vol.read(path)
                    finally:
                        vol.close()
                self._apply(now, fresh)
                self.sync_error = None
            except fat32.FatError as error:
                image.written |= written
                self.sync_error = str(error)
            except Exception as error:                     # a card the firmware is formatting right now reads as nonsense
                image.written |= written
                self.sync_error = f"Die Karte ließ sich nicht in den Ordner übernehmen: {getattr(error, 'strerror', None) or error}"

    def _apply(self, now, fresh):
        self._protect(False)
        try:
            manifest = self.manifest
            for path in sorted(now, key=lambda p: p.count("/")):
                signature, is_dir, mtime = now[path]
                if path not in fresh and path in manifest and manifest[path][0] == signature and manifest[path][2] == is_dir:
                    continue
                known = manifest.get(path)
                rel = known[1] if known else path.lstrip("/")
                host = self.dir / rel
                try:
                    if is_dir:
                        host.mkdir(parents=True, exist_ok=True)
                    else:
                        host.parent.mkdir(parents=True, exist_ok=True)
                        tmp = host.with_name(f".{host.name}.gelumpe-tmp")
                        tmp.write_bytes(fresh[path])
                        if mtime:
                            os.utime(tmp, (mtime, mtime))
                        os.replace(tmp, host)
                except OSError as error:
                    self.sync_error = f"{rel}: {error.strerror or error}"
                    continue
                manifest[path] = (signature, rel, is_dir)
            for path in sorted((p for p in manifest if p not in now), key=lambda p: p.count("/"), reverse=True):
                host = self.dir / manifest.pop(path)[1]
                try:
                    host.rmdir() if host.is_dir() and not host.is_symlink() else host.unlink()
                except OSError:
                    pass                                   # a folder with something of the user's in it stays
        finally:
            self._protect(True)

    def flush(self):
        """Mirror the card now if it changed."""
        image = self.image
        return bool(image and image.save())

    def _flush_loop(self):
        while not self._stop.wait(0.5):
            image = self.image
            if image is not None and image.due():
                try:
                    image.save()
                except Exception:
                    pass                                   # try again next round; the data is still in memory

    def close(self):
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=5)
        self.eject()
        self._lockfile.close()
