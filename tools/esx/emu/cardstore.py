# SPDX-License-Identifier: GPL-2.0-only
"""The SmartMedia card: one fixed folder on the host that the emulated ESX-1 sees as the card in its slot.

The folder (~/.gelumpe/sm/card, or GELUMPE_SM_DIR, or --sm-dir) is what the user looks into with the file
manager. A card can hold Korg's files, so it lives in the user's home and nowhere near a checkout. Inserting the
card copies the folder into a FAT12 card image in memory (fat12.py, 64 MiB), which is the medium the card's NAND
chip reads and writes (nand.py). Only the root folder: the ESX-1's card has no subfolders (fat12.py), and a host
name that is no 8.3 name goes on the card in its 8.3 form and comes back under the name it had. While the card is
inserted the folder is write-protected, and whatever the firmware changes on the card is mirrored into it: a second
after the last write, and when the card is taken out. Nothing here deletes or overwrites a file the card did not
contain when it went in; only put_system replaces SYSTEM.BSS, and keeps one that differs in a subfolder. The scheme is
the Electribe 2's virtual SD card (tools/emu/cardstore.py).
"""

import hashlib
import os
import stat
import subprocess
import sys
import threading
import time
from pathlib import Path

import fat12
import ssfdc

MIB = 1024 * 1024
# 64 MiB, the largest card fat12.py lays out (Modellannahme: whether the ESX-1 takes a larger one is not checked)
CARD_DEVICE = 0x76
CARD_MB = ssfdc.DEVICES[CARD_DEVICE][0] // MIB
IDLE_S = 1.0                  # mirror the card once the firmware has been quiet this long
STALE_S = 60.0                # ... or at the latest this long after the first unmirrored change
BUSY_S = 2.0                  # a write this recent counts as "the firmware is working on the card"
SKIP_LIMIT = 50               # how many skipped files a clone report lists
SYSTEM = "SYSTEM.BSS"         # the OS update ND VerUp takes from the card root (docs/esx-emulator.md, "SmartMedia-Karte")
KEPT = "vorher"               # the subfolder that keeps an earlier SYSTEM.BSS; a subfolder never reaches the card


def default_dir():
    return Path(os.environ.get("GELUMPE_SM_DIR") or Path.home() / ".gelumpe" / "sm")


class CardError(Exception):
    """A request the store cannot do; the message is for the user."""


def open_in_file_manager(path):
    """Show a folder in the file manager of this computer, as the Electribe 2's card folder (tools/emu/cardstore.py)."""
    if sys.platform == "win32":
        os.startfile(str(path))                       # noqa: S606 - a fixed folder of ours
        return
    command = ["open", str(path)] if sys.platform == "darwin" else ["xdg-open", str(path)]
    try:
        subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                         start_new_session=True)
    except OSError as error:
        raise CardError(f"Der Dateimanager ließ sich nicht öffnen ({error.strerror}). Der Ordner ist {path}.") from None


class CardImage(ssfdc.Image):
    """The medium the card's chip reads and writes (nand.py), kept in memory; `on_saved` mirrors it out. The chip
    calls `touch` after every program and erase."""

    def __init__(self, device, on_saved=None):
        super().__init__(device)
        self.lock = threading.RLock()
        self.saving = threading.Lock()
        self.on_saved = on_saved
        self.dirty = False
        self.generation = 0
        self.dirty_since = 0.0
        self.last_write = 0.0       # monotonic time of the last change, 0 if none since inserting

    def touch(self):
        now = time.monotonic()
        with self.lock:
            if not self.dirty:
                self.dirty, self.dirty_since = True, now
            self.generation += 1
            self.last_write = now

    def snapshot(self):
        """The raw image as it is now. A page the chip programs is one slice assignment, so it is never torn."""
        with self.lock:
            return bytes(self.raw)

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

    def busy(self):
        return bool(self.last_write) and time.monotonic() - self.last_write < BUSY_S


def _fat_name(name):
    """A host file name made fit for the card: an 8.3 name in capitals, other characters become _."""
    stem, dot, ext = name.rpartition(".")
    if not dot or not stem:
        stem, ext = name, ""

    def fit(part, size):
        return "".join(c if c in fat12.NAME_CHARS else "_" for c in part.upper())[:size]

    stem, ext = fit(stem, 8) or "_", fit(ext, 3)
    return f"{stem}.{ext}" if ext else stem


def _on_card(path):
    """Whether clone_folder puts this entry of the folder's root on the card."""
    return (not path.name.startswith(".") and path.name not in ("Thumbs.db", "desktop.ini")
            and not path.is_symlink() and path.is_file())


def _signature(data):
    return len(data), hashlib.sha256(data).digest()


def clone_folder(card, folder, origins=None):
    """Copy the files of a host folder's root into a card, once. Returns a report; nothing in the folder is changed.
    `origins`, when given, is filled with card name -> name in the folder, for names the card made different."""
    report = {"files": 0, "bytes": 0, "renamed": 0, "skipped": []}

    def skip(path, why):
        report["skipped"].append({"path": str(path), "why": why})

    try:
        names = sorted(os.listdir(folder), key=str.casefold)
    except OSError as error:
        skip(folder, f"nicht lesbar: {error.strerror}")
        names = []
    used = set()
    for raw in names:
        child = Path(folder) / raw
        if raw.startswith(".") or raw in ("Thumbs.db", "desktop.ini"):
            continue                                       # hidden files and what file managers leave behind (_on_card)
        if child.is_symlink():
            skip(child, "Verknüpfung, wird nicht verfolgt")
            continue
        if child.is_dir():
            skip(child, "Ordner: die Karte der ESX-1 hat nur den Hauptordner")
            continue
        if not child.is_file():
            skip(child, "weder Datei noch Ordner")
            continue
        name = _fat_name(raw)
        if name in used:
            skip(child, "8.3-Name nach dem Anpassen doppelt")
            continue
        used.add(name)
        try:
            data = child.read_bytes()
        except OSError as error:
            skip(child, f"nicht lesbar: {error.strerror}")
            continue
        card.write(name, data)
        if name != raw:
            report["renamed"] += 1
        if origins is not None:
            origins[name] = raw
        report["files"] += 1
        report["bytes"] += len(data)
    report["skipped"] = report["skipped"][:SKIP_LIMIT] if len(report["skipped"]) <= SKIP_LIMIT else \
        report["skipped"][:SKIP_LIMIT] + [{"path": "...", "why": f"{len(report['skipped']) - SKIP_LIMIT} weitere"}]
    return report


def folder_size(folder, cluster):
    """What the files of a folder's root would take on a card with this cluster size, and how many there are."""
    total = count = 0
    try:
        names = os.listdir(folder)
    except OSError:
        return 0, 0
    for n in names:
        path = os.path.join(folder, n)
        if n.startswith(".") or os.path.islink(path) or not os.path.isfile(path):
            continue
        try:
            size = os.stat(path).st_size
        except OSError:
            continue
        total += -(-size // cluster) * cluster
        count += 1
    return total, count


class CardStore:
    def __init__(self, root=None, flusher=True, opener=open_in_file_manager):
        self.root = Path(root) if root else default_dir()
        self.root.mkdir(parents=True, exist_ok=True)
        try:
            os.chmod(self.root, 0o700)
        except OSError:
            pass
        self._lockfile = self._claim()
        self.dir = self.root / "card"
        self.opener = opener
        self.lock = threading.RLock()
        self.sync = threading.Lock()
        self.image = None             # the CardImage while the card is inserted
        self.manifest = {}            # card name -> (signature, name in the folder) of what the card held
        self.sync_error = None
        if self.dir.is_dir():
            self._protect(False)      # a run that died with the card in leaves the folder write-protected
        else:
            self.dir.mkdir()
        self._stop = threading.Event()
        self._thread = None
        if flusher:
            self._thread = threading.Thread(target=self._flush_loop, daemon=True)
            self._thread.start()

    def _claim(self):
        """Only one emulator may own the card folder at a time: two would mirror over each other."""
        f = open(self.root / ".lock", "a+")
        try:
            import fcntl
            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except ImportError:
            pass                                           # no flock here; the check is skipped
        except OSError:
            f.close()
            raise CardError(f"Der Kartenordner {self.root} wird schon von einem anderen Emulator benutzt.")
        return f

    @property
    def inserted(self):
        return self.image is not None

    # ---- the folder ---------------------------------------------------------------
    def _protect(self, on):
        """Write-protect the folder and the files in it, or give them back; a subfolder is not on the card and stays
        as it is. Best effort: the file manager honours it."""
        try:
            files = [self.dir / n for n in os.listdir(self.dir)]
        except OSError:
            files = []
        files = [p for p in files if not os.path.islink(p) and os.path.isfile(p)]
        for p in files + [self.dir] if on else [self.dir] + files:       # the folder last when protecting
            folder = p == self.dir
            mode = (0o555 if folder else 0o444) if on else (0o755 if folder else 0o644)
            try:
                if stat.S_IMODE(os.stat(p).st_mode) != mode:
                    os.chmod(p, mode)
            except OSError:
                pass

    def refuse_other_systems(self):
        """CardError naming every other file of the root that goes on the card as a .BSS, judged by the name it gets
        there (_fat_name: also OLD.BSS1 or x.bssx, any case), whatever its size: ND VerUp wants the one .BSS of the root,
        two whole copies give FileLdEr. They are the user's, so they are neither moved nor deleted."""
        try:
            other = [p.name for p in self.dir.iterdir()
                     if _on_card(p) and p.name != SYSTEM and _fat_name(p.name).endswith(".BSS")]
        except OSError as error:
            raise CardError(f"{self.dir}: {error.strerror or error}") from None
        if other:
            raise CardError(f"Im Kartenordner darf nur {SYSTEM} als .BSS liegen. Weitere Dateien: "
                            + ", ".join(sorted(other, key=str.casefold)))

    def put_system(self, data):
        """SYSTEM.BSS into the card root, where ND VerUp looks for the OS update. Only with the card out, and only as the
        one .BSS there (refuse_other_systems)."""
        if self.inserted:
            raise CardError("Die Karte muss ausgelegt sein, damit eine Datei in den Ordner kommt.")
        target = self.dir / SYSTEM
        tmp = target.with_name(f".{SYSTEM}.gelumpe-tmp")
        with self.lock:
            self.refuse_other_systems()
            try:
                self._keep_previous(target, data)
                tmp.write_bytes(data)
                os.replace(tmp, target)
            except OSError as error:
                try:
                    tmp.unlink(missing_ok=True)         # nothing of ours stays behind in the user's folder
                except OSError:
                    pass
                raise CardError(f"{SYSTEM}: {error.strerror or error}") from None

    @staticmethod
    def _keep_previous(target, data):
        """A SYSTEM.BSS that is already there and differs stays as vorher/SYSTEM-vorher.BSS (a subfolder, which never
        reaches the card); an earlier SYSTEM-vorher.BSS is never overwritten, the next gets a number."""
        try:
            old = target.read_bytes()
        except FileNotFoundError:
            return
        if old == data:
            return
        folder = target.parent / KEPT
        folder.mkdir(exist_ok=True)
        for n in range(1, 1000):
            keep = folder / ("SYSTEM-vorher.BSS" if n == 1 else f"SYSTEM-vorher-{n}.BSS")
            try:
                if keep.read_bytes() == old:
                    return
            except FileNotFoundError:
                keep.write_bytes(old)
                return

    def open_folder(self):
        self.opener(self.dir)
        return str(self.dir)

    # ---- inserting -----------------------------------------------------------------
    def insert(self):
        """Copy the folder into a fresh card and write-protect it. Returns the clone report."""
        with self.lock:
            if self.inserted:
                return None
            image = CardImage(CARD_DEVICE, on_saved=self._mirror)
            card = fat12.Card.new(image=image)
            cluster = card.spc * fat12.SECTOR
            size, count = folder_size(self.dir, cluster)
            too_big = f"Der Kartenordner ist größer als die Karte ({CARD_MB} MiB). Nimm Dateien heraus."
            if size > card.clusters * cluster:
                raise CardError(too_big)
            if count > fat12.ROOT_ENTRIES:
                raise CardError(f"Im Kartenordner liegen {count} Dateien, auf die Karte passen {fat12.ROOT_ENTRIES}. "
                                "Nimm Dateien heraus.")
            origins = {}
            try:
                report = clone_folder(card, self.dir, origins)
            except fat12.CardFull:
                raise CardError(too_big) from None
            self.manifest = {name: (_signature(card.read(name)), origins.get(name, name)) for name, _ in card.files()}
            self.sync_error = None
            self.image = image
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
            try:
                card = fat12.open_card(ssfdc.Image(image.device, image.snapshot()))
                now, fresh = {}, {}
                for name, _ in card.files():
                    data = card.read(name)
                    now[name] = _signature(data)
                    if self.manifest.get(name, (None,))[0] != now[name]:
                        fresh[name] = data
                self.sync_error = None
                self._apply(now, fresh)                    # notes a file it could not write in sync_error
            except fat12.FatError as error:
                self.sync_error = f"Die Karte ließ sich nicht in den Ordner übernehmen: {error}"
            except Exception as error:                     # a card the firmware is formatting right now reads as nonsense
                why = getattr(error, "strerror", None) or error
                self.sync_error = f"Die Karte ließ sich nicht in den Ordner übernehmen: {why}"

    def _apply(self, now, fresh):
        self._protect(False)
        try:
            manifest = self.manifest
            for name in sorted(now):
                if manifest.get(name, (None,))[0] == now[name]:
                    continue
                known = manifest.get(name)
                rel = known[1] if known else name
                host = self.dir / rel
                if known is None and os.path.lexists(host):
                    # A file the card did not hold: one skipped as a second 8.3 name, or one put into the folder while
                    # the card is in (Windows has no read-only folders). It is the user's; the next mirror tries again.
                    self.sync_error = (f"{rel}: Im Ordner liegt schon eine Datei dieses Namens, die nicht auf der Karte "
                                       "war; sie wird nicht überschrieben.")
                    continue
                try:
                    tmp = host.with_name(f".{host.name}.gelumpe-tmp")
                    tmp.write_bytes(fresh[name])
                    os.replace(tmp, host)
                except OSError as error:
                    self.sync_error = f"{rel}: {error.strerror or error}"
                    continue
                manifest[name] = (now[name], rel)
            for name in sorted(n for n in manifest if n not in now):
                host = self.dir / manifest.pop(name)[1]
                try:
                    host.unlink()
                except OSError:
                    pass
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
