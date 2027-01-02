// The SD card in the phone. CardPlugin.kt keeps the folder the person opened once and copies files; what may be read and
// written is decided in card_tree.rs. The commands carry the names of the desktop app's (card.rs, save.rs, blech_card.rs).
use std::path::PathBuf;
use std::sync::Mutex;

use serde::{Deserialize, Serialize};
use tauri::plugin::{Builder, PluginHandle, TauriPlugin};
use tauri::{
    ipc::{Request, Response},
    AppHandle, Manager, WebviewWindow, Wry,
};

use crate::card::{allow, Entry};
use crate::card_folder::{self as folder, Folders, Item, Row, Tree};
use crate::card_tree as tree;
use crate::open_file::sent_to_card;
use crate::save::{folder_of, sized, Candidate};

/// A card of the phone: `root` is the address of the opened folder.
#[derive(Clone, Deserialize, Serialize)]
pub struct Card {
    root: String,
    volume: String,
}

/// The card opened just now; `korg` false when the folder is not a card's, the app keeps no hold of it then.
#[derive(Deserialize, Serialize)]
pub struct Added {
    card: Card,
    korg: bool,
}

struct Phone {
    handle: PluginHandle<Wry>,
    /// The card Blechy looks at (card_pick).
    picked: Mutex<Option<Card>>,
    /// Files pass between here and CardPlugin.kt through one file in the cache, so one at a time.
    transfer: Mutex<PathBuf>,
}

#[derive(Serialize)]
struct Target<'a> {
    root: &'a str,
    path: &'a str,
    file: String,
}

#[derive(Deserialize)]
struct Cards {
    cards: Vec<Card>,
}

#[derive(Deserialize)]
struct MaybeAdded {
    card: Option<Card>,
    #[serde(default)]
    korg: bool,
}

#[derive(Deserialize)]
struct Entries {
    found: bool,
    entries: Vec<Item>,
}

struct PhoneCard<'a> {
    phone: &'a Phone,
    root: &'a str,
}

impl PhoneCard<'_> {
    fn copy(&self, command: &str, path: &str, file: &std::path::Path) -> Result<(), String> {
        self.phone
            .ask::<serde_json::Value>(
                command,
                Target {
                    root: self.root,
                    path,
                    file: file.display().to_string(),
                },
            )
            .map(|_| ())
    }
}

impl Tree for PhoneCard<'_> {
    fn entries(&self, dir: &str) -> Result<Option<Vec<Item>>, String> {
        let answer: Entries = self.phone.ask(
            "entries",
            Target {
                root: self.root,
                path: dir,
                file: String::new(),
            },
        )?;
        Ok(answer.found.then_some(answer.entries))
    }

    fn read(&self, path: &str) -> Result<Vec<u8>, String> {
        let file = self.phone.transfer.lock().map_err(|e| e.to_string())?;
        let bytes = self
            .copy("read", path, &file)
            .and_then(|_| std::fs::read(&*file).map_err(|e| e.to_string()));
        let _ = std::fs::remove_file(&*file);
        bytes
    }

    fn write(&self, path: &str, bytes: &[u8]) -> Result<(), String> {
        let file = self.phone.transfer.lock().map_err(|e| e.to_string())?;
        let done = std::fs::write(&*file, bytes)
            .map_err(|e| e.to_string())
            .and_then(|_| self.copy("write", path, &file));
        let _ = std::fs::remove_file(&*file);
        done
    }

    fn remove(&self, path: &str) -> Result<(), String> {
        self.copy("remove", path, std::path::Path::new(""))
    }
}

impl Folders for PhoneCard<'_> {
    fn make_folder(&self, path: &str) -> Result<(), String> {
        self.copy("folder", path, std::path::Path::new(""))
    }

    /// The new name goes where the other commands name the app's own file.
    fn rename(&self, path: &str, name: &str) -> Result<(), String> {
        self.copy("rename", path, std::path::Path::new(name))
    }
}

impl Phone {
    fn ask<T: serde::de::DeserializeOwned>(
        &self,
        command: &str,
        args: impl Serialize,
    ) -> Result<T, String> {
        self.handle
            .run_mobile_plugin(command, args)
            .map_err(|e| e.to_string())
    }

    fn cards(&self) -> Result<Vec<Card>, String> {
        Ok(self.ask::<Cards>("cards", ())?.cards)
    }

    /// The card `root` names, one `cards` lists.
    fn card(&self, root: &str) -> Result<Card, String> {
        self.cards()?
            .into_iter()
            .find(|c| c.root == root)
            .ok_or("Diese Karte ist nicht mehr da.".into())
    }

    fn tree<'a>(&'a self, card: &'a Card) -> PhoneCard<'a> {
        PhoneCard {
            phone: self,
            root: &card.root,
        }
    }

    /// The card `card_pick` took, an error once it is out of the phone.
    fn picked(&self) -> Result<Card, String> {
        let picked = self.picked.lock().map_err(|e| e.to_string())?.clone();
        self.card(&picked.ok_or("Es ist keine Karte gewählt.")?.root)
    }
}

pub fn init() -> TauriPlugin<Wry> {
    Builder::<Wry>::new("card")
        .setup(|app, api| {
            let handle = api.register_android_plugin("de.kbproductions.gelumpe", "CardPlugin")?;
            let cache = app.path().app_cache_dir()?;
            std::fs::create_dir_all(&cache)?;
            app.manage(Phone {
                handle,
                picked: Mutex::new(None),
                transfer: Mutex::new(cache.join("card-transfer")),
            });
            Ok(())
        })
        .build()
}

/// Runs `job` off the main thread: Android answers there, and a card can be slow.
async fn on_card<T: Send + 'static>(
    window: &WebviewWindow,
    app: AppHandle,
    job: impl FnOnce(&Phone) -> Result<T, String> + Send + 'static,
) -> Result<T, String> {
    allow(window)?;
    tauri::async_runtime::spawn_blocking(move || job(&app.state::<Phone>()))
        .await
        .map_err(|e| e.to_string())?
}

/// Lets the person open the folder of a card; None when they call it off.
#[tauri::command]
pub async fn card_add(window: WebviewWindow, app: AppHandle) -> Result<Option<Added>, String> {
    on_card(&window, app, |phone| {
        let MaybeAdded { card, korg } = phone.ask("add", ())?;
        Ok(card.map(|card| Added { card, korg }))
    })
    .await
}

#[tauri::command]
pub async fn blech_cards(window: WebviewWindow, app: AppHandle) -> Result<Vec<Card>, String> {
    on_card(&window, app, |phone| phone.cards()).await
}

#[tauri::command]
pub async fn blech_card_write(
    window: WebviewWindow,
    app: AppHandle,
    root: String,
    folder: String,
    name: String,
    bytes: Vec<u8>,
) -> Result<String, String> {
    on_card(&window, app, move |phone| {
        let card = phone.card(&root)?;
        tree::write_blech(&phone.tree(&card), &folder, &name, &bytes)
    })
    .await
}

#[tauri::command]
pub async fn blech_card_exports(
    window: WebviewWindow,
    app: AppHandle,
    root: String,
) -> Result<Vec<String>, String> {
    on_card(&window, app, move |phone| {
        let card = phone.card(&root)?;
        let found = tree::exports(&phone.tree(&card))?;
        Ok(found.into_iter().map(|(path, _)| path).collect())
    })
    .await
}

#[tauri::command]
pub async fn blech_card_read(
    window: WebviewWindow,
    app: AppHandle,
    root: String,
    path: String,
) -> Result<Response, String> {
    on_card(&window, app, move |phone| {
        let card = phone.card(&root)?;
        tree::read_export(&phone.tree(&card), &path)
    })
    .await
    .map(Response::new)
}

#[tauri::command]
pub async fn save_cards(
    window: WebviewWindow,
    app: AppHandle,
    target: String,
) -> Result<Vec<Candidate>, String> {
    let folder = folder_of(&target)?;
    on_card(&window, app, move |phone| {
        let mut out = Vec::new();
        for card in phone.cards()? {
            out.extend(tree::candidate(
                &phone.tree(&card),
                &card.root,
                &card.volume,
                folder,
            )?);
        }
        Ok(out)
    })
    .await
}

#[tauri::command]
pub async fn save_card(
    window: WebviewWindow,
    app: AppHandle,
    root: String,
    target: String,
    bytes: Vec<u8>,
) -> Result<String, String> {
    sized(&bytes)?;
    let folder = folder_of(&target)?;
    on_card(&window, app, move |phone| {
        let card = phone.card(&root)?;
        let path = tree::write_firmware(&phone.tree(&card), folder, &bytes)?;
        Ok(format!("{}/{path}", card.volume))
    })
    .await
}

/// Takes the card `root` (one blech_cards names) for the commands below; the name to show.
#[tauri::command]
pub async fn card_pick(
    window: WebviewWindow,
    app: AppHandle,
    root: String,
) -> Result<String, String> {
    on_card(&window, app, move |phone| {
        let card = phone.card(&root)?;
        let volume = card.volume.clone();
        *phone.picked.lock().map_err(|e| e.to_string())? = Some(card);
        Ok(volume)
    })
    .await
}

#[tauri::command]
pub async fn card_list(window: WebviewWindow, app: AppHandle) -> Result<Vec<Entry>, String> {
    on_card(&window, app, |phone| {
        tree::list(&phone.tree(&phone.picked()?))
    })
    .await
}

#[tauri::command]
pub async fn card_read(
    window: WebviewWindow,
    app: AppHandle,
    path: String,
) -> Result<Response, String> {
    on_card(&window, app, move |phone| {
        tree::read(&phone.tree(&phone.picked()?), &path)
    })
    .await
    .map(Response::new)
}

#[tauri::command]
pub async fn card_exists(
    window: WebviewWindow,
    app: AppHandle,
    path: String,
) -> Result<bool, String> {
    on_card(&window, app, move |phone| {
        tree::exists(&phone.tree(&phone.picked()?), &path)
    })
    .await
}

#[tauri::command]
pub async fn card_move(
    window: WebviewWindow,
    app: AppHandle,
    from: String,
    to: String,
) -> Result<(), String> {
    on_card(&window, app, move |phone| {
        tree::move_file(&phone.tree(&phone.picked()?), &from, &to)
    })
    .await
}

#[tauri::command]
pub async fn card_write(
    window: WebviewWindow,
    app: AppHandle,
    path: String,
    bytes: Vec<u8>,
) -> Result<(), String> {
    on_card(&window, app, move |phone| {
        tree::write_media(&phone.tree(&phone.picked()?), &path, &bytes)
    })
    .await
}

#[tauri::command]
pub async fn card_folder_list(
    window: WebviewWindow,
    app: AppHandle,
    root: String,
    path: String,
) -> Result<Vec<Row>, String> {
    on_card(&window, app, move |phone| {
        let card = phone.card(&root)?;
        folder::list(&phone.tree(&card), &path)
    })
    .await
}

#[tauri::command]
pub async fn card_folder_make(
    window: WebviewWindow,
    app: AppHandle,
    root: String,
    path: String,
) -> Result<(), String> {
    on_card(&window, app, move |phone| {
        let card = phone.card(&root)?;
        folder::make_folder(&phone.tree(&card), &path)
    })
    .await
}

#[tauri::command]
pub async fn card_file_read(
    window: WebviewWindow,
    app: AppHandle,
    root: String,
    path: String,
) -> Result<Response, String> {
    on_card(&window, app, move |phone| {
        let card = phone.card(&root)?;
        folder::read(&phone.tree(&card), &path)
    })
    .await
    .map(Response::new)
}

#[tauri::command]
pub async fn card_file_write(
    window: WebviewWindow,
    app: AppHandle,
    request: Request<'_>,
) -> Result<(), String> {
    let sent = sent_to_card(&request)?;
    on_card(&window, app, move |phone| {
        let card = phone.card(&sent.root)?;
        folder::write(&phone.tree(&card), &sent.path, &sent.bytes, sent.replace)
    })
    .await
}

#[tauri::command]
pub async fn card_rename(
    window: WebviewWindow,
    app: AppHandle,
    root: String,
    path: String,
    name: String,
) -> Result<(), String> {
    on_card(&window, app, move |phone| {
        let card = phone.card(&root)?;
        folder::rename(&phone.tree(&card), &path, &name)
    })
    .await
}

#[tauri::command]
pub async fn card_delete(
    window: WebviewWindow,
    app: AppHandle,
    root: String,
    path: String,
) -> Result<(), String> {
    on_card(&window, app, move |phone| {
        let card = phone.card(&root)?;
        folder::delete(&phone.tree(&card), &path)
    })
    .await
}
