//! What the app does on an SD card it reaches through Android's document tree instead of a path (card_android.rs): the same
//! places and the same checks as card.rs, save.rs and blech_card.rs on a computer. A path starts at the card's top
//! folder ("KORG/blechtribe/System/SYSTEM.VSB"); the tree finds its names in any letters.

use serde::Deserialize;

use crate::blech_card::{is_backup, is_export, takes};
use crate::card::{is_vsb, media_file, names, skip_dir, Entry, DEPTH, LIMIT};
use crate::save::{Candidate, FILE};

const NO_KORG: &str = "Auf der Karte fehlt der Ordner KORG.";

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
    fn remove(&self, path: &str) -> Result<(), String>;
}

/// What `path` names, None when it is not there.
fn item(tree: &impl Tree, path: &str) -> Result<Option<Item>, String> {
    let (dir, name) = path.rsplit_once('/').unwrap_or(("", path));
    let items = tree.entries(dir)?.unwrap_or_default();
    let exact = items.iter().position(|i| i.name == name);
    let near = || {
        items
            .iter()
            .position(|i| i.name.to_lowercase() == name.to_lowercase())
    };
    Ok(exact.or_else(near).map(|at| items[at].clone()))
}

fn is_folder(tree: &impl Tree, path: &str) -> Result<bool, String> {
    Ok(item(tree, path)?.is_some_and(|i| i.dir))
}

fn sorted(mut items: Vec<Item>) -> Vec<Item> {
    items.sort_by(|a, b| a.name.cmp(&b.name));
    items
}

/// The card as a place for the SYSTEM.VSB of KORG/`folder`, None when it has no such folder.
pub fn candidate(
    tree: &impl Tree,
    root: &str,
    volume: &str,
    folder: &str,
) -> Result<Option<Candidate>, String> {
    let dir = format!("KORG/{folder}");
    if !is_folder(tree, &dir)? {
        return Ok(None);
    }
    let system = format!("{dir}/System");
    let file = format!("{system}/{FILE}");
    Ok(Some(Candidate {
        root: root.into(),
        volume: volume.into(),
        path: format!("{volume}/{file}"),
        system_exists: is_folder(tree, &system)?,
        vsb_exists: item(tree, &file)?.is_some(),
    }))
}

/// Writes the SYSTEM.VSB of KORG/`folder`, a folder that has to be there; the path written.
pub fn write_firmware(tree: &impl Tree, folder: &str, bytes: &[u8]) -> Result<String, String> {
    let dir = format!("KORG/{folder}");
    if !is_folder(tree, &dir)? {
        return Err(format!("Auf der Karte fehlt {dir}."));
    }
    let file = format!("{dir}/System/{FILE}");
    tree.write(&file, bytes)?;
    Ok(file)
}

/// Writes a file BLECHTRIBE reads into KORG/blechtribe/`folder`; the path written.
pub fn write_blech(
    tree: &impl Tree,
    folder: &str,
    name: &str,
    bytes: &[u8],
) -> Result<String, String> {
    takes(folder, name, bytes)?;
    if !is_folder(tree, "KORG")? {
        return Err(NO_KORG.into());
    }
    let file = format!("KORG/blechtribe/{folder}/{name}");
    tree.write(&file, bytes)?;
    Ok(file)
}

/// The exports of an Electribe on the card, as blech_card.rs lists them, each with its size.
pub fn exports(tree: &impl Tree) -> Result<Vec<(String, u64)>, String> {
    let shown = |items: Option<Vec<Item>>| {
        let mut items = sorted(items.unwrap_or_default());
        items.retain(|i| !i.name.starts_with('.'));
        items
    };
    let Some(korg) = tree.entries("KORG")? else {
        return Err(NO_KORG.into());
    };
    let mut out = Vec::new();
    for firmware in shown(Some(korg)).into_iter().filter(|i| i.dir) {
        let dir = format!("KORG/{}", firmware.name);
        let (folders, files): (Vec<_>, Vec<_>) =
            shown(tree.entries(&dir)?).into_iter().partition(|i| i.dir);
        for file in files.iter().filter(|f| is_backup(&f.name)) {
            out.push((format!("{dir}/{}", file.name), file.size));
        }
        for folder in folders
            .iter()
            .filter(|f| ["patterns", "sample"].contains(&f.name.to_lowercase().as_str()))
        {
            let dir = format!("{dir}/{}", folder.name);
            for file in shown(tree.entries(&dir)?) {
                if !file.dir && is_export(&folder.name, &file.name) {
                    out.push((format!("{dir}/{}", file.name), file.size));
                }
            }
        }
    }
    Ok(out)
}

/// The bytes of `path`, one `exports` lists.
pub fn read_export(tree: &impl Tree, path: &str) -> Result<Vec<u8>, String> {
    let (_, size) = exports(tree)?
        .into_iter()
        .find(|(p, _)| p == path)
        .ok_or(format!("{path} gibt es nicht."))?;
    if size > crate::blech_card::EXPORT_LIMIT {
        return Err(format!("{path} ist zu groß."));
    }
    tree.read(path)
}

/// Every .VSB file on the card, without system folders.
pub fn list(tree: &impl Tree) -> Result<Vec<Entry>, String> {
    let mut out = Vec::new();
    let mut open = vec![(String::new(), 0)];
    while let Some((dir, depth)) = open.pop() {
        for item in sorted(tree.entries(&dir)?.unwrap_or_default()) {
            let path = if dir.is_empty() {
                item.name.clone()
            } else {
                format!("{dir}/{}", item.name)
            };
            if item.dir {
                if depth < DEPTH && !skip_dir(&item.name) {
                    open.push((path, depth + 1));
                }
            } else if is_vsb(&item.name) {
                out.push(Entry {
                    path,
                    size: item.size,
                    modified: item.modified,
                });
            }
        }
    }
    Ok(out)
}

pub fn read(tree: &impl Tree, path: &str) -> Result<Vec<u8>, String> {
    names(path)?;
    let file = item(tree, path)?
        .filter(|i| !i.dir)
        .ok_or(format!("{path} gibt es nicht."))?;
    if file.size > LIMIT {
        return Err(format!("{path} ist zu groß für eine SYSTEM.VSB."));
    }
    tree.read(path)
}

pub fn exists(tree: &impl Tree, path: &str) -> Result<bool, String> {
    names(path)?;
    Ok(item(tree, path)?.is_some())
}

/// Moves the file `from` to `to`; a taken `to` is refused. The old file goes only after the new one reads back the same.
pub fn move_file(tree: &impl Tree, from: &str, to: &str) -> Result<(), String> {
    if exists(tree, to)? {
        return Err(format!("{to} gibt es schon, ich schreib nicht drüber."));
    }
    let bytes = read(tree, from)?;
    tree.write(to, &bytes)?;
    if tree.read(to)? != bytes {
        return Err(format!("{from} kam nicht richtig unter {to} an."));
    }
    tree.remove(from)
}

/// Writes a small file into KORG/blechtribe/Media.
pub fn write_media(tree: &impl Tree, path: &str, bytes: &[u8]) -> Result<(), String> {
    media_file(path, bytes)?;
    tree.write(path, bytes)
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::cell::RefCell;
    use std::collections::BTreeMap;

    /// A card in memory: files by their path, names in any letters like FAT.
    #[derive(Default)]
    struct Card {
        files: RefCell<BTreeMap<String, Vec<u8>>>,
        spoils: bool,
    }

    impl Card {
        fn with(paths: &[&str]) -> Self {
            let card = Card::default();
            for path in paths {
                card.files
                    .borrow_mut()
                    .insert(path.to_string(), path.as_bytes().to_vec());
            }
            card
        }
        fn key(&self, path: &str) -> Option<String> {
            let files = self.files.borrow();
            let near = |k: &&String| k.to_lowercase() == path.to_lowercase();
            files.keys().find(near).cloned()
        }
        fn paths(&self) -> Vec<String> {
            self.files.borrow().keys().cloned().collect()
        }
    }

    impl Tree for Card {
        fn entries(&self, dir: &str) -> Result<Option<Vec<Item>>, String> {
            let prefix = if dir.is_empty() {
                String::new()
            } else {
                format!("{}/", dir.to_lowercase())
            };
            let mut out: BTreeMap<String, Item> = BTreeMap::new();
            for (path, bytes) in self.files.borrow().iter() {
                if !path.to_lowercase().starts_with(&prefix) {
                    continue;
                }
                let rest = &path[prefix.len()..];
                let (name, dir) = match rest.split_once('/') {
                    Some((name, _)) => (name, true),
                    None => (rest, false),
                };
                out.insert(
                    name.into(),
                    Item {
                        name: name.into(),
                        dir,
                        size: bytes.len() as u64,
                        modified: 7,
                    },
                );
            }
            Ok((!out.is_empty()).then(|| out.into_values().collect()))
        }
        fn read(&self, path: &str) -> Result<Vec<u8>, String> {
            let key = self.key(path).ok_or("missing")?;
            Ok(self.files.borrow()[&key].clone())
        }
        fn write(&self, path: &str, bytes: &[u8]) -> Result<(), String> {
            let key = self.key(path).unwrap_or(path.into());
            let bytes = if self.spoils { &bytes[1..] } else { bytes };
            self.files.borrow_mut().insert(key, bytes.to_vec());
            Ok(())
        }
        fn remove(&self, path: &str) -> Result<(), String> {
            let key = self.key(path).ok_or("missing")?;
            self.files.borrow_mut().remove(&key);
            Ok(())
        }
    }

    #[test]
    fn a_card_fits_only_with_the_folder_of_the_firmware() {
        let card = Card::with(&["KORG/hacktribe/system/System.vsb", "KORG/blechtribe/x.txt"]);
        let found = candidate(&card, "content://a", "SD", "hacktribe")
            .unwrap()
            .unwrap();
        assert_eq!(found.path, "SD/KORG/hacktribe/System/SYSTEM.VSB");
        assert!(found.system_exists && found.vsb_exists);
        let fresh = candidate(&card, "content://a", "SD", "blechtribe")
            .unwrap()
            .unwrap();
        assert!(!fresh.system_exists && !fresh.vsb_exists);
        assert_eq!(
            candidate(&card, "content://a", "SD", "electribe").unwrap(),
            None
        );
        assert!(write_firmware(&card, "electribe", b"new").is_err());
        write_firmware(&card, "hacktribe", b"new").unwrap();
        assert_eq!(
            card.read("KORG/hacktribe/system/System.vsb").unwrap(),
            b"new"
        );
    }

    #[test]
    fn a_plugin_goes_only_into_its_folder_on_a_card() {
        let card = Card::with(&["KORG/hacktribe/x"]);
        assert_eq!(
            write_blech(&card, "Plugin", "Echo-1.blech", b"p").unwrap(),
            "KORG/blechtribe/Plugin/Echo-1.blech"
        );
        assert!(write_blech(&card, "System", "Echo-1.blech", b"p").is_err());
        assert!(write_blech(&card, "Plugin", "../x.blech", b"p").is_err());
        let other = Card::with(&["DCIM/a.jpg"]);
        assert!(write_blech(&other, "Plugin", "Echo-1.blech", b"p").is_err());
    }

    #[test]
    fn a_backup_takes_the_exports_and_nothing_else() {
        let card = Card::with(&[
            "KORG/electribe sampler/all.e2sallpat",
            "KORG/electribe sampler/note.txt",
            "KORG/blechtribe/Patterns/b.e2sallpat",
            "KORG/blechtribe/Sample/E2SSAMPLE.ALL",
            "KORG/blechtribe/Sample/kick.wav",
            "KORG/blechtribe/Old/c.e2sallpat",
        ]);
        let paths: Vec<_> = exports(&card)
            .unwrap()
            .into_iter()
            .map(|(p, _)| p)
            .collect();
        assert_eq!(
            paths,
            [
                "KORG/blechtribe/Patterns/b.e2sallpat",
                "KORG/blechtribe/Sample/E2SSAMPLE.ALL",
                "KORG/electribe sampler/all.e2sallpat"
            ]
        );
        assert!(read_export(&card, "KORG/blechtribe/Sample/kick.wav").is_err());
        assert!(!read_export(&card, &paths[0]).unwrap().is_empty());
    }

    #[test]
    fn the_look_for_firmware_files_leaves_out_system_folders() {
        let card = Card::with(&[
            "SYSTEM.VSB",
            "KORG/hacktribe/System/SYSTEM.VSB",
            "System Volume Information/a.vsb",
            "KORG/._b.vsb",
        ]);
        let mut paths: Vec<_> = list(&card).unwrap().into_iter().map(|e| e.path).collect();
        paths.sort();
        assert_eq!(paths, ["KORG/hacktribe/System/SYSTEM.VSB", "SYSTEM.VSB"]);
    }

    #[test]
    fn a_move_keeps_the_old_file_until_the_new_one_is_whole() {
        let card = Card::with(&["SYSTEM.VSB", "KORG/hacktribe/System/OLD.VSB"]);
        assert!(move_file(&card, "SYSTEM.VSB", "KORG/hacktribe/System/old.vsb").is_err());
        assert!(move_file(&card, "SYSTEM.VSB", "KORG/../x.vsb").is_err());
        move_file(&card, "SYSTEM.VSB", "KORG/hacktribe/System/SYSTEM.VSB").unwrap();
        assert_eq!(
            card.paths(),
            [
                "KORG/hacktribe/System/OLD.VSB",
                "KORG/hacktribe/System/SYSTEM.VSB"
            ]
        );
        let bad = Card {
            spoils: true,
            ..Card::with(&["SYSTEM.VSB", "KORG/x"])
        };
        assert!(move_file(&bad, "SYSTEM.VSB", "KORG/SYSTEM.VSB").is_err());
        assert!(exists(&bad, "SYSTEM.VSB").unwrap());
    }

    #[test]
    fn the_media_folder_takes_small_files_only() {
        let card = Card::with(&["KORG/x"]);
        write_media(&card, "KORG/blechtribe/Media/start.bmp", b"bmp").unwrap();
        assert!(write_media(&card, "KORG/blechtribe/System/SYSTEM.VSB", b"x").is_err());
    }
}
