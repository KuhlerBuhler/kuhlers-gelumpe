//! The Electribe's SD card put straight into the computer, as a target next to the device over USB (site/app/target.mjs).
//! The app looks for a KORG folder on every mounted volume (the same volumes save.rs looks at) and writes only into a
//! folder BLECHTRIBE reads below KORG/blechtribe/. The page names the folder and the file name, never a path of its own:
//! the folder is one of FOLDERS, the name a plain one with that folder's ending.

use std::ffi::OsStr;
use std::fs;
use std::io::{Read, Write};
use std::path::{Path, PathBuf};

use serde::Serialize;
use tauri::ipc::Response;
use tauri::WebviewWindow;

use crate::card::child;
use crate::midi::trusted_origin;
use crate::save::mounted;

/// The folders below KORG/blechtribe/ a file may go to, each with the ending its files have. Plugin: the plugin files
/// MANAGE PLUGINS lists (ARCHIVE.folder in data/script/contract.mjs).
const FOLDERS: [(&str, &str); 1] = [("Plugin", ".blech")];
/// The longest file name without its ending (BLECH.NAME_MAX in src/protocol.mjs).
const NAME_MAX: usize = 16;
/// A plugin file is a few KiB; nothing far larger is written.
const LIMIT: usize = 1 << 20;

/// A mounted volume with a KORG folder: its top folder (given back to blech_card_write) and the name to show.
#[derive(Serialize, Debug, PartialEq)]
pub struct Card {
    pub root: String,
    pub volume: String,
}

fn volume_name(root: &Path) -> String {
    root.file_name()
        .map(|n| n.to_string_lossy().into_owned())
        .unwrap_or_else(|| root.display().to_string())
}

/// The volumes in `roots` that have a KORG folder (any letters, no links).
pub fn cards(roots: &[PathBuf]) -> Vec<Card> {
    roots
        .iter()
        .filter(|root| child(root, "KORG").is_some())
        .map(|root| Card {
            root: root.display().to_string(),
            volume: volume_name(root),
        })
        .collect()
}

/// The ending files in `folder` must have; an error for a folder not in FOLDERS.
fn ending_of(folder: &str) -> Result<&'static str, String> {
    FOLDERS
        .iter()
        .find(|(f, _)| *f == folder)
        .map(|(_, e)| *e)
        .ok_or(format!("{folder} ist kein Ordner von BLECHTRIBE."))
}

/// Whether `name` is a file name BLECHTRIBE takes in a folder with `ending`: 1 to 16 letters, digits, "_" or "-", then the ending.
fn plain_name(name: &str, ending: &str) -> bool {
    name.strip_suffix(ending).is_some_and(|stem| {
        !stem.is_empty()
            && stem.len() <= NAME_MAX
            && stem
                .bytes()
                .all(|b| b.is_ascii_alphanumeric() || b == b'_' || b == b'-')
    })
}

/// The folder in `dir` named `name`, made when it is missing; it has to stay inside `dir`.
fn folder_in(dir: &Path, name: &str) -> Result<PathBuf, String> {
    let found = match child(dir, name) {
        Some(found) => found,
        None => {
            let made = dir.join(name);
            fs::create_dir(&made)
                .map_err(|e| format!("Den Ordner {name} konnte ich nicht anlegen: {e}"))?;
            made
        }
    };
    let real_dir = dir.canonicalize().map_err(|e| e.to_string())?;
    let real = found.canonicalize().map_err(|e| e.to_string())?;
    if real.parent() != Some(real_dir.as_path()) {
        return Err(format!("{name} liegt nicht auf der Karte."));
    }
    Ok(found)
}

/// Writes `bytes` as `name` into KORG/blechtribe/`folder` on the card `root`, one of `roots`; blechtribe and `folder`
/// are made when they are missing, a file of that name there is replaced. Gives the full path written.
pub fn write(
    roots: &[PathBuf],
    root: &str,
    folder: &str,
    name: &str,
    bytes: &[u8],
) -> Result<String, String> {
    let ending = ending_of(folder)?;
    if !plain_name(name, ending) {
        return Err(format!("{name} ist kein Dateiname für {folder}."));
    }
    if bytes.is_empty() || bytes.len() > LIMIT {
        return Err(format!("{name} ist zu groß oder leer."));
    }
    let root = roots
        .iter()
        .find(|r| r.as_os_str() == OsStr::new(root))
        .ok_or("Diese Karte ist nicht mehr da.")?;
    let korg = child(root, "KORG").ok_or("Auf der Karte fehlt der Ordner KORG.")?;
    let dir = folder_in(&folder_in(&korg, "blechtribe")?, folder)?;
    let file = dir.join(name);
    if fs::symlink_metadata(&file).is_ok_and(|m| !m.is_file()) {
        return Err(format!("{} ist keine Datei.", file.display()));
    }
    let mut out = fs::File::create(&file)
        .map_err(|e| format!("{} ließ sich nicht schreiben: {e}", file.display()))?;
    out.write_all(bytes)
        .and_then(|_| out.sync_all())
        .map_err(|e| format!("{} ließ sich nicht schreiben: {e}", file.display()))?;
    Ok(file.display().to_string())
}

/// The folder of the native recording's takes at the root of the card, and how much of a take holds its WAV header.
const TAKES: &str = "Recordings";
const TAKE_HEAD: u64 = 512;

/// A take on the card: its file name, its size and its first bytes, from which the page reads the length.
#[derive(Serialize, Debug, PartialEq)]
pub struct Take {
    pub name: String,
    pub size: u64,
    pub head: Vec<u8>,
}

/// Whether `name` is the file name of a take: REC, four digits, .WAV.
fn take_name(name: &str) -> bool {
    let name = name.to_ascii_uppercase();
    name.strip_prefix("REC")
        .and_then(|rest| rest.strip_suffix(".WAV"))
        .is_some_and(|n| n.len() == 4 && n != "0000" && n.bytes().all(|b| b.is_ascii_digit()))
}

/// The Recordings folder of the card `root`, one of `roots`; None when the card has none.
fn takes_folder(roots: &[PathBuf], root: &str) -> Result<Option<PathBuf>, String> {
    let root = roots
        .iter()
        .find(|r| r.as_os_str() == OsStr::new(root))
        .ok_or("Diese Karte ist nicht mehr da.")?;
    match child(root, TAKES) {
        Some(_) => folder_in(root, TAKES).map(Some),
        None => Ok(None),
    }
}

/// The takes on the card `root`; other files, folders and links in Recordings are left out.
pub fn takes(roots: &[PathBuf], root: &str) -> Result<Vec<Take>, String> {
    let Some(dir) = takes_folder(roots, root)? else {
        return Ok(Vec::new());
    };
    let mut out = Vec::new();
    for entry in fs::read_dir(&dir).map_err(|e| e.to_string())?.flatten() {
        let name = entry.file_name().to_string_lossy().into_owned();
        if !take_name(&name) || !entry.file_type().is_ok_and(|kind| kind.is_file()) {
            continue;
        }
        let file = fs::File::open(entry.path()).map_err(|e| format!("{name}: {e}"))?;
        let size = file.metadata().map_err(|e| format!("{name}: {e}"))?.len();
        let mut head = Vec::new();
        file.take(TAKE_HEAD)
            .read_to_end(&mut head)
            .map_err(|e| format!("{name}: {e}"))?;
        out.push(Take { name, size, head });
    }
    Ok(out)
}

/// The path of the take `name` on the card `root`, a plain file in its Recordings folder.
fn take_file(roots: &[PathBuf], root: &str, name: &str) -> Result<PathBuf, String> {
    if !take_name(name) {
        return Err(format!("{name} ist keine Aufnahme."));
    }
    takes_folder(roots, root)?
        .map(|dir| dir.join(name))
        .filter(|file| fs::symlink_metadata(file).is_ok_and(|m| m.is_file()))
        .ok_or(format!("{name} ist nicht mehr auf der Karte."))
}

pub fn take_read(roots: &[PathBuf], root: &str, name: &str) -> Result<Vec<u8>, String> {
    fs::read(take_file(roots, root, name)?).map_err(|e| format!("{name}: {e}"))
}

pub fn take_delete(roots: &[PathBuf], root: &str, name: &str) -> Result<(), String> {
    fs::remove_file(take_file(roots, root, name)?).map_err(|e| format!("{name}: {e}"))
}

fn allow(window: &WebviewWindow) -> Result<(), String> {
    let address = window.url().map_err(|e| e.to_string())?;
    if !trusted_origin(window.label(), address.as_str()) {
        return Err("Nur das lokale Hauptfenster darf auf die Karte schreiben.".into());
    }
    Ok(())
}

/// The mounted volumes with a KORG folder. Reads only.
#[tauri::command]
pub async fn blech_cards(window: WebviewWindow) -> Result<Vec<Card>, String> {
    allow(&window)?;
    tauri::async_runtime::spawn_blocking(|| cards(&mounted()))
        .await
        .map_err(|e| e.to_string())
}

/// Writes one file into KORG/blechtribe/`folder` on the card `root` (one blech_cards named); the full path written.
#[tauri::command]
pub async fn blech_card_write(
    window: WebviewWindow,
    root: String,
    folder: String,
    name: String,
    bytes: Vec<u8>,
) -> Result<String, String> {
    allow(&window)?;
    tauri::async_runtime::spawn_blocking(move || write(&mounted(), &root, &folder, &name, &bytes))
        .await
        .map_err(|e| e.to_string())?
}

/// The takes of the native recording on the card `root` (one blech_cards named). Reads only.
#[tauri::command]
pub async fn blech_takes(window: WebviewWindow, root: String) -> Result<Vec<Take>, String> {
    allow(&window)?;
    tauri::async_runtime::spawn_blocking(move || takes(&mounted(), &root))
        .await
        .map_err(|e| e.to_string())?
}

/// The bytes of one take on the card `root`.
#[tauri::command]
pub async fn blech_take_read(
    window: WebviewWindow,
    root: String,
    name: String,
) -> Result<Response, String> {
    allow(&window)?;
    tauri::async_runtime::spawn_blocking(move || take_read(&mounted(), &root, &name))
        .await
        .map_err(|e| e.to_string())?
        .map(Response::new)
}

/// Deletes one take from the card `root`; the page asks the person before.
#[tauri::command]
pub async fn blech_take_delete(
    window: WebviewWindow,
    root: String,
    name: String,
) -> Result<(), String> {
    allow(&window)?;
    tauri::async_runtime::spawn_blocking(move || take_delete(&mounted(), &root, &name))
        .await
        .map_err(|e| e.to_string())?
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::sync::atomic::{AtomicUsize, Ordering};

    fn volume(name: &str) -> PathBuf {
        static N: AtomicUsize = AtomicUsize::new(0);
        let dir = std::env::temp_dir()
            .join(format!(
                "gelumpe-blech-card-{}-{}",
                std::process::id(),
                N.fetch_add(1, Ordering::SeqCst)
            ))
            .join(name);
        let _ = fs::remove_dir_all(&dir);
        fs::create_dir_all(&dir).unwrap();
        dir
    }

    #[test]
    fn only_volumes_with_a_korg_folder_are_cards() {
        let card = volume("E2 CARD");
        fs::create_dir_all(card.join("korg/hacktribe")).unwrap();
        let stick = volume("STICK");
        let found = cards(&[card.clone(), stick]);
        assert_eq!(
            found,
            [Card {
                root: card.display().to_string(),
                volume: "E2 CARD".into()
            }]
        );
    }

    #[test]
    fn takes_are_listed_read_and_deleted_and_nothing_else() {
        let card = volume("TAKES");
        let roots = [card.clone()];
        let root = card.display().to_string();
        assert_eq!(takes(&roots, &root).unwrap(), []);
        let dir = card.join("recordings");
        fs::create_dir_all(dir.join("REC0009.WAV")).unwrap();
        fs::write(dir.join("REC0002.WAV"), vec![7u8; 600]).unwrap();
        for other in ["REC0000.WAV", "REC12.WAV", "._REC0002.WAV", "notes.txt"] {
            fs::write(dir.join(other), b"x").unwrap();
        }
        let found = takes(&roots, &root).unwrap();
        assert_eq!(found.len(), 1);
        assert_eq!(
            (found[0].name.as_str(), found[0].size),
            ("REC0002.WAV", 600)
        );
        assert_eq!(found[0].head, vec![7u8; 512]);
        assert_eq!(take_read(&roots, &root, "REC0002.WAV").unwrap().len(), 600);
        for bad in ["notes.txt", "../REC0002.WAV", "REC0009.WAV", "REC0003.WAV"] {
            assert!(take_delete(&roots, &root, bad).is_err(), "{bad}");
        }
        assert!(take_delete(&roots, "/elsewhere", "REC0002.WAV").is_err());
        take_delete(&roots, &root, "REC0002.WAV").unwrap();
        assert_eq!(takes(&roots, &root).unwrap(), []);
        assert!(dir.join("notes.txt").exists());
    }

    #[test]
    fn a_plugin_goes_into_the_plugin_folder_made_on_the_way() {
        let card = volume("CARD");
        fs::create_dir_all(card.join("KORG/hacktribe")).unwrap();
        let roots = [card.clone()];
        let root = card.display().to_string();
        let path = write(&roots, &root, "Plugin", "Echo_1.blech", b"one").unwrap();
        let file = card
            .join("KORG")
            .join("blechtribe")
            .join("Plugin")
            .join("Echo_1.blech");
        assert_eq!(path, file.display().to_string());
        assert_eq!(fs::read(&file).unwrap(), b"one");
        // the folder in other letters is used, and the file replaced
        fs::rename(
            card.join("KORG/blechtribe/Plugin"),
            card.join("KORG/blechtribe/plugin"),
        )
        .unwrap();
        write(&roots, &root, "Plugin", "Echo_1.blech", b"two").unwrap();
        assert_eq!(
            fs::read(card.join("KORG/blechtribe/plugin/Echo_1.blech")).unwrap(),
            b"two"
        );
    }

    #[test]
    fn nothing_outside_the_allowed_folders_and_names() {
        let card = volume("CARD");
        fs::create_dir_all(card.join("KORG")).unwrap();
        let roots = [card.clone()];
        let root = card.display().to_string();
        for (folder, name) in [
            ("System", "SYSTEM.VSB"),
            ("../x", "a.blech"),
            ("Plugin", "../a.blech"),
            ("Plugin", "a.blech/b.blech"),
            ("Plugin", "a.txt"),
            ("Plugin", ".blech"),
            ("Plugin", "seventeen_chars_x.blech"),
            ("Plugin", "a b.blech"),
        ] {
            assert!(
                write(&roots, &root, folder, name, b"x").is_err(),
                "{folder}/{name}"
            );
        }
        assert!(write(&roots, &root, "Plugin", "a.blech", b"").is_err());
        assert!(write(&roots, "/elsewhere", "Plugin", "a.blech", b"x").is_err());
        let bare = volume("BARE");
        assert!(write(
            std::slice::from_ref(&bare),
            &bare.display().to_string(),
            "Plugin",
            "a.blech",
            b"x"
        )
        .is_err());
        assert!(!bare.join("KORG").exists());
    }
}
