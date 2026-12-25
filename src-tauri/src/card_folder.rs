//! Every folder and file of an SD card in the computer, the phone or a reader (site/app/mounted-card.mjs): what the page
//! SD-Karte does over USB with the card in the device. A path starts at the card's top folder ("KORG/blechtribe/System").
//! On a computer the card is a mounted volume with a KORG folder (`Mounted`), on Android a document tree (card_android.rs).

use serde::{Deserialize, Serialize};
#[cfg(desktop)]
use std::{
    fs,
    io::Write,
    path::{Path, PathBuf},
    time::UNIX_EPOCH,
};
#[cfg(desktop)]
use tauri::{
    ipc::{Request, Response},
    WebviewWindow,
};

use crate::blech_card::EXPORT_LIMIT;
use crate::card::names;
#[cfg(desktop)]
use crate::{
    blech_card::cards,
    card::{allow, resolve},
    open_file::sent_to_card,
    save::mounted,
};

#[derive(Clone, Debug, Deserialize)]
pub struct Item {
    pub name: String,
    pub dir: bool,
    pub size: u64,
    pub modified: u64,
}

pub trait Tree {
    /// What lies in the folder `dir`, "" for the top; None when there is no such folder.
    fn entries(&self, dir: &str) -> Result<Option<Vec<Item>>, String>;
    fn read(&self, path: &str) -> Result<Vec<u8>, String>;
    /// Writes over the file at `path` or makes it, with the folders on the way.
    fn write(&self, path: &str, bytes: &[u8]) -> Result<(), String>;
    /// Deletes a file, or a folder with all that is in it.
    fn remove(&self, path: &str) -> Result<(), String>;
}

/// A tree whose folders and names can change too.
pub trait Folders: Tree {
    fn make_folder(&self, path: &str) -> Result<(), String>;
    /// Gives the file or folder `path` the name `name` in the same folder.
    fn rename(&self, path: &str, name: &str) -> Result<(), String>;
}

#[derive(Debug, PartialEq, Serialize)]
pub struct Row {
    name: String,
    folder: bool,
    size: u64,
    modified: u64,
}

/// The name a file has until all of it is on the card.
const PART: &str = "gelumpe.tmp";

fn split(path: &str) -> (&str, &str) {
    path.rsplit_once('/').unwrap_or(("", path))
}

fn beside(path: &str, name: &str) -> String {
    match split(path) {
        ("", _) => name.into(),
        (dir, _) => format!("{dir}/{name}"),
    }
}

/// What `path` names, None when it is not there.
pub(crate) fn item(tree: &impl Tree, path: &str) -> Result<Option<Item>, String> {
    let (dir, name) = split(path);
    let items = tree.entries(dir)?.unwrap_or_default();
    let exact = items.iter().position(|i| i.name == name);
    let near = || {
        items
            .iter()
            .position(|i| i.name.to_lowercase() == name.to_lowercase())
    };
    Ok(exact.or_else(near).map(|at| items[at].clone()))
}

pub fn list(tree: &impl Tree, path: &str) -> Result<Vec<Row>, String> {
    if !path.is_empty() {
        names(path)?;
    }
    let items = tree
        .entries(path)?
        .ok_or(format!("Den Ordner {path} gibt es nicht."))?;
    Ok(items
        .into_iter()
        .map(|i| Row {
            name: i.name,
            folder: i.dir,
            size: i.size,
            modified: i.modified,
        })
        .collect())
}

pub fn read(tree: &impl Tree, path: &str) -> Result<Vec<u8>, String> {
    names(path)?;
    let file = item(tree, path)?
        .filter(|i| !i.dir)
        .ok_or(format!("{path} gibt es nicht."))?;
    if file.size > EXPORT_LIMIT {
        return Err(format!("{path} ist zu groß."));
    }
    tree.read(path)
}

/// Writes `bytes` as `path` into a folder that is there. A file of that name stays as it is until the new one is whole on
/// the card and reads back the same.
pub fn write(tree: &impl Folders, path: &str, bytes: &[u8], replace: bool) -> Result<(), String> {
    names(path)?;
    let (dir, name) = split(path);
    if tree.entries(dir)?.is_none() {
        return Err(format!("Den Ordner {dir} gibt es nicht."));
    }
    let old = item(tree, path)?;
    if old.as_ref().is_some_and(|i| i.dir || !replace) {
        return Err(format!("{path} gibt es schon."));
    }
    let part = beside(path, PART);
    let arrived = tree.write(&part, bytes).and_then(|_| {
        if tree.read(&part)? == bytes {
            Ok(())
        } else {
            Err(format!("{path} kam nicht richtig auf der Karte an."))
        }
    });
    if let Err(error) = arrived {
        let _ = tree.remove(&part);
        return Err(error);
    }
    if let Some(old) = old {
        tree.remove(&beside(path, &old.name))?;
    }
    tree.rename(&part, name)
}

/// A taken `name` is refused; the same name in other letters goes through PART, which some systems need.
pub fn rename(tree: &impl Folders, path: &str, name: &str) -> Result<(), String> {
    names(path)?;
    let to = beside(path, name);
    if names(name)?.len() != 1 {
        return Err(format!("{name} ist kein Name."));
    }
    if split(path).1.to_lowercase() == name.to_lowercase() {
        tree.rename(path, PART)?;
        return tree.rename(&beside(path, PART), name);
    }
    if item(tree, &to)?.is_some() {
        return Err(format!("{to} gibt es schon."));
    }
    tree.rename(path, name)
}

/// Deletes a file or an empty folder. One that is gone already is not an error.
pub fn delete(tree: &impl Tree, path: &str) -> Result<(), String> {
    names(path)?;
    match item(tree, path)? {
        None => Ok(()),
        Some(i) if i.dir && !tree.entries(path)?.unwrap_or_default().is_empty() => {
            Err(format!("Der Ordner {path} ist nicht leer."))
        }
        Some(_) => tree.remove(path),
    }
}

pub fn make_folder(tree: &impl Folders, path: &str) -> Result<(), String> {
    names(path)?;
    if item(tree, path)?.is_some() {
        return Err(format!("{path} gibt es schon."));
    }
    tree.make_folder(path)
}

/// A card mounted in the computer, by its top folder.
#[cfg(desktop)]
pub struct Mounted(PathBuf);

#[cfg(desktop)]
impl Mounted {
    /// The card `root` in `roots`, one with a KORG folder.
    pub fn find(roots: &[PathBuf], root: &str) -> Result<Self, String> {
        cards(roots)
            .into_iter()
            .find(|c| c.root == root)
            .map(|c| Mounted(c.root.into()))
            .ok_or("Diese Karte ist nicht mehr da.".into())
    }

    fn at(&self, path: &str) -> Result<PathBuf, String> {
        resolve(&self.0, path, false)?.ok_or(format!("{path} gibt es nicht."))
    }
}

#[cfg(desktop)]
fn failed(path: &str) -> impl Fn(std::io::Error) -> String + '_ {
    move |e| format!("{path}: {e}")
}

#[cfg(desktop)]
fn is_dir(path: &Path) -> bool {
    fs::symlink_metadata(path).is_ok_and(|m| m.is_dir())
}

#[cfg(desktop)]
impl Tree for Mounted {
    fn entries(&self, dir: &str) -> Result<Option<Vec<Item>>, String> {
        let folder = if dir.is_empty() {
            Some(self.0.clone())
        } else {
            resolve(&self.0, dir, false)?
        };
        let Some(folder) = folder.filter(|f| is_dir(f)) else {
            return Ok(None);
        };
        let mut out = Vec::new();
        for entry in fs::read_dir(&folder).map_err(failed(dir))?.flatten() {
            let Ok(meta) = entry.metadata() else { continue };
            if !meta.is_dir() && !meta.is_file() {
                continue;
            }
            let modified = meta
                .modified()
                .ok()
                .and_then(|t| t.duration_since(UNIX_EPOCH).ok());
            out.push(Item {
                name: entry.file_name().to_string_lossy().into_owned(),
                dir: meta.is_dir(),
                size: if meta.is_dir() { 0 } else { meta.len() },
                modified: modified.map_or(0, |d| d.as_millis() as u64),
            });
        }
        Ok(Some(out))
    }

    fn read(&self, path: &str) -> Result<Vec<u8>, String> {
        fs::read(self.at(path)?).map_err(failed(path))
    }

    fn write(&self, path: &str, bytes: &[u8]) -> Result<(), String> {
        let target = resolve(&self.0, path, true)?.ok_or(format!("{path} gibt es nicht."))?;
        let mut out = fs::File::create(target).map_err(failed(path))?;
        out.write_all(bytes)
            .and_then(|_| out.sync_all())
            .map_err(failed(path))
    }

    fn remove(&self, path: &str) -> Result<(), String> {
        let at = self.at(path)?;
        if is_dir(&at) {
            fs::remove_dir(at).map_err(failed(path))
        } else {
            fs::remove_file(at).map_err(failed(path))
        }
    }
}

#[cfg(desktop)]
impl Folders for Mounted {
    fn make_folder(&self, path: &str) -> Result<(), String> {
        fs::create_dir(self.at(path)?).map_err(failed(path))
    }

    fn rename(&self, path: &str, name: &str) -> Result<(), String> {
        let from = self.at(path)?;
        fs::rename(&from, from.with_file_name(name)).map_err(failed(path))
    }
}

#[cfg(desktop)]
async fn on_card<T: Send + 'static>(
    window: &WebviewWindow,
    root: String,
    job: impl FnOnce(&Mounted) -> Result<T, String> + Send + 'static,
) -> Result<T, String> {
    allow(window)?;
    tauri::async_runtime::spawn_blocking(move || job(&Mounted::find(&mounted(), &root)?))
        .await
        .map_err(|e| e.to_string())?
}

#[cfg(desktop)]
#[tauri::command]
pub async fn card_folder_list(
    window: WebviewWindow,
    root: String,
    path: String,
) -> Result<Vec<Row>, String> {
    on_card(&window, root, move |card| list(card, &path)).await
}

#[cfg(desktop)]
#[tauri::command]
pub async fn card_folder_make(
    window: WebviewWindow,
    root: String,
    path: String,
) -> Result<(), String> {
    on_card(&window, root, move |card| make_folder(card, &path)).await
}

#[cfg(desktop)]
#[tauri::command]
pub async fn card_file_read(
    window: WebviewWindow,
    root: String,
    path: String,
) -> Result<Response, String> {
    on_card(&window, root, move |card| read(card, &path))
        .await
        .map(Response::new)
}

/// The bytes are the command's body, the card and the path stand in its headers (sent_to_card).
#[cfg(desktop)]
#[tauri::command]
pub async fn card_file_write(window: WebviewWindow, request: Request<'_>) -> Result<(), String> {
    let sent = sent_to_card(&request)?;
    on_card(&window, sent.root, move |card| {
        write(card, &sent.path, &sent.bytes, sent.replace)
    })
    .await
}

#[cfg(desktop)]
#[tauri::command]
pub async fn card_rename(
    window: WebviewWindow,
    root: String,
    path: String,
    name: String,
) -> Result<(), String> {
    on_card(&window, root, move |card| rename(card, &path, &name)).await
}

#[cfg(desktop)]
#[tauri::command]
pub async fn card_delete(window: WebviewWindow, root: String, path: String) -> Result<(), String> {
    on_card(&window, root, move |card| delete(card, &path)).await
}

#[cfg(all(test, desktop))]
mod tests {
    use super::*;

    struct Disk(PathBuf);
    impl Disk {
        fn new(name: &str) -> Self {
            let dir = std::env::temp_dir()
                .join(format!("gelumpe-card-folder-{name}-{}", std::process::id()));
            let _ = fs::remove_dir_all(&dir);
            fs::create_dir_all(dir.join("CARD/KORG/blechtribe/System")).unwrap();
            fs::write(dir.join("secret.txt"), "not on the card").unwrap();
            Disk(dir)
        }
        fn card(&self) -> Mounted {
            let root = self.0.join("CARD");
            Mounted::find(std::slice::from_ref(&root), &root.display().to_string()).unwrap()
        }
        fn names(&self, path: &str) -> Vec<String> {
            let mut out: Vec<String> = list(&self.card(), path)
                .unwrap()
                .into_iter()
                .map(|r| r.name)
                .collect();
            out.sort();
            out
        }
    }
    impl Drop for Disk {
        fn drop(&mut self) {
            let _ = fs::remove_dir_all(&self.0);
        }
    }

    #[test]
    fn files_and_folders_are_made_changed_and_deleted() {
        let disk = Disk::new("all");
        let card = disk.card();
        write(&card, "a.txt", b"one", false).unwrap();
        assert!(write(&card, "A.TXT", b"two", false).is_err(), "taken");
        assert_eq!(read(&card, "a.txt").unwrap(), b"one");
        write(&card, "a.txt", b"two", true).unwrap();
        assert_eq!(read(&card, "a.txt").unwrap(), b"two");
        assert_eq!(disk.names(""), ["KORG", "a.txt"], "nothing half is left");

        make_folder(&card, "Songs").unwrap();
        assert!(make_folder(&card, "songs").is_err());
        write(&card, "Songs/b.bin", &[1, 2], false).unwrap();
        assert!(delete(&card, "Songs").is_err(), "not empty");
        assert_eq!(disk.names("Songs"), ["b.bin"]);

        write(&card, "Songs/c.bin", &[3], false).unwrap();
        assert!(rename(&card, "Songs/b.bin", "C.BIN").is_err(), "taken");
        rename(&card, "Songs/b.bin", "B.bin").unwrap();
        assert_eq!(disk.names("Songs"), ["B.bin", "c.bin"]);
        delete(&card, "Songs/B.bin").unwrap();
        delete(&card, "Songs/c.bin").unwrap();
        delete(&card, "Songs/c.bin").unwrap();
        delete(&card, "Songs").unwrap();
        assert_eq!(disk.names(""), ["KORG", "a.txt"]);
    }

    #[test]
    fn nothing_outside_the_card_is_reached() {
        let disk = Disk::new("outside");
        let card = disk.card();
        for path in ["../secret.txt", "KORG/../../secret.txt", "/etc/hosts", ""] {
            assert!(read(&card, path).is_err(), "{path}");
            assert!(write(&card, path, b"x", true).is_err(), "{path}");
            assert!(delete(&card, path).is_err(), "{path}");
        }
        assert!(list(&card, "..").is_err());
        write(&card, "a.txt", b"one", false).unwrap();
        for name in ["../a.txt", "KORG/a.txt", ".."] {
            assert!(rename(&card, "a.txt", name).is_err(), "{name}");
        }
        assert!(write(&card, "Missing/a.txt", b"x", false).is_err());
        assert_eq!(disk.names(""), ["KORG", "a.txt"]);
        let outside = disk.0.display().to_string();
        assert!(
            Mounted::find(&[disk.0.join("CARD")], &outside).is_err(),
            "only a card the app found"
        );
    }

    #[cfg(unix)]
    #[test]
    fn a_link_on_the_card_is_not_followed() {
        let disk = Disk::new("link");
        std::os::unix::fs::symlink(&disk.0, disk.0.join("CARD/out")).unwrap();
        std::os::unix::fs::symlink(disk.0.join("secret.txt"), disk.0.join("CARD/s.txt")).unwrap();
        assert_eq!(disk.names(""), ["KORG"]);
        assert!(list(&disk.card(), "out").is_err());
        assert!(read(&disk.card(), "out/secret.txt").is_err());
        assert!(read(&disk.card(), "s.txt").is_err());
    }
}
