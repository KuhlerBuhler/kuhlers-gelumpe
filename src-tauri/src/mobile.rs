// The Android app: the page in one window. emulator.rs starts the emulator service for it. MIDI is
// the WebView's own Web MIDI, which wry grants; the native commands below have no driver here (midi/none.rs). The page
// learns from `window.__GELUMPE_MOBILE` that it runs here (site/app/midi.mjs, site/app/save-file.mjs) and which version
// this is (site/app/update.mjs).
use std::io::Read;
use std::sync::Arc;

use tauri::ipc::Request;
use tauri::{AppHandle, WebviewUrl, WebviewWindow, WebviewWindowBuilder};
use tauri_plugin_dialog::DialogExt;
use tauri_plugin_fs::{FsExt, OpenOptions};

use crate::links::outside;
use crate::midi::{self, trusted_origin, Config as MidiConfig, MidiService, NativeDriver};
use crate::open_file::sent_file;
use crate::sound;

/// Every download of the page: the system's save dialog picks the place (a content URI of the Storage Access
/// Framework), the fs plugin writes it. False when the person cancels.
#[tauri::command]
async fn file_save(
    window: WebviewWindow,
    app: AppHandle,
    request: Request<'_>,
) -> Result<bool, String> {
    let address = window.url().map_err(|e| e.to_string())?;
    if !trusted_origin(window.label(), address.as_str()) {
        return Err("Nur das lokale Hauptfenster darf speichern.".into());
    }
    let (name, bytes) = sent_file(&request)?;
    let name = name.unwrap_or_else(|| "download".into());
    tauri::async_runtime::spawn_blocking(move || save(&app, &name, &bytes[..]))
        .await
        .map_err(|e| e.to_string())?
}

/// Asks for the place and copies `from` there.
fn save(app: &AppHandle, name: &str, mut from: impl Read) -> Result<bool, String> {
    let Some(path) = app.dialog().file().set_file_name(name).blocking_save_file() else {
        return Ok(false);
    };
    let mut options = OpenOptions::new();
    options.read(false).write(true).create(true).truncate(true);
    let mut file = app
        .fs()
        .open(path.clone(), options)
        .map_err(|e| format!("{name} ließ sich nicht anlegen: {e}"))?;
    std::io::copy(&mut from, &mut file)
        .map_err(|e| format!("{name} ließ sich nicht schreiben: {e}"))?;
    drop(file);
    // Android's Downloads provider notes a file's size when the fs plugin detaches the descriptor, before the first
    // byte is written, and other apps then read only that much. Opening it again makes the provider note the full size.
    let mut again = OpenOptions::new();
    again.read(false).append(true);
    let _ = app.fs().open(path, again);
    Ok(true)
}

/// A recording of the sound over USB, as file_save does it. It may be too long to come from the page.
#[tauri::command]
async fn recordings_save(
    window: WebviewWindow,
    app: AppHandle,
    name: String,
) -> Result<bool, String> {
    let address = window.url().map_err(|e| e.to_string())?;
    if !trusted_origin(window.label(), address.as_str()) {
        return Err("Nur das lokale Hauptfenster darf speichern.".into());
    }
    tauri::async_runtime::spawn_blocking(move || save(&app, &name, sound::recording(&name)?))
        .await
        .map_err(|e| e.to_string())?
}

#[tauri::mobile_entry_point]
pub fn run() {
    tauri::Builder::default()
        .manage(MidiService::new(
            Arc::new(NativeDriver),
            MidiConfig::default(),
        ))
        .manage(crate::nearby::commands::Nearby::default())
        .manage(crate::ai::Ai::default())
        .invoke_handler(tauri::generate_handler![
            crate::account::account_session_read,
            crate::account::account_session_write,
            crate::account::account_session_clear,
            midi::midi_list,
            midi::midi_open,
            midi::midi_send,
            midi::midi_ack,
            midi::midi_read,
            midi::midi_close,
            crate::korg::korg_firmware,
            crate::card_android::card_add,
            crate::card_android::card_pick,
            crate::card_android::card_list,
            crate::card_android::card_read,
            crate::card_android::card_exists,
            crate::card_android::card_move,
            crate::card_android::card_write,
            crate::card_android::card_folder_list,
            crate::card_android::card_folder_make,
            crate::card_android::card_file_read,
            crate::card_android::card_file_write,
            crate::card_android::card_rename,
            crate::card_android::card_delete,
            crate::card_android::save_cards,
            crate::card_android::save_card,
            crate::card_android::blech_cards,
            crate::card_android::blech_card_write,
            crate::card_android::blech_card_exports,
            crate::card_android::blech_card_read,
            file_save,
            sound::sound_state,
            sound::sound_listen,
            sound::sound_volume,
            sound::sound_record,
            sound::sound_record_stop,
            sound::recordings_list,
            sound::recordings_read,
            sound::recordings_delete,
            recordings_save,
            crate::emulator::emulator_start,
            crate::emulator::emulator_stop,
            crate::emulator::emulator_ended,
            crate::emulator::emulator_card,
            crate::emulator::emulator_log,
            crate::nearby::commands::nearby_state,
            crate::nearby::commands::nearby_look,
            crate::nearby::commands::nearby_receive,
            crate::nearby::commands::nearby_host,
            crate::nearby::commands::nearby_steer,
            crate::nearby::commands::nearby_listen,
            crate::nearby::commands::nearby_pass,
            crate::nearby::commands::nearby_send,
            crate::nearby::commands::nearby_answer,
            crate::nearby::commands::nearby_close,
            crate::ai::ai_status,
            crate::ai::ai_install,
            crate::ai::ai_install_stop,
            crate::ai::ai_remove,
            crate::ai::ai_song,
            crate::ai::ai_start,
            crate::ai::ai_stop,
            crate::ai::ai_results,
            crate::ai::ai_result_read,
            crate::ai::ai_result_remove,
            crate::update::update_install
        ])
        .plugin(tauri_plugin_dialog::init())
        .plugin(tauri_plugin_fs::init())
        .plugin(crate::emulator::init())
        .plugin(crate::nearby::radio::android::init())
        .plugin(crate::card_android::init())
        .plugin(sound::android::init())
        .setup(|app| {
            let version = app.package_info().version.to_string();
            let handle = app.handle().clone();
            let updated = handle.clone();
            tauri::async_runtime::spawn_blocking(move || crate::update::forget_apk(&updated));
            WebviewWindowBuilder::new(app, "main", WebviewUrl::App("index.html".into()))
                .initialization_script(format!(
                    "window.__GELUMPE_MOBILE = {{ version: \"{version}\", platform: \"android\", usbSound: true }};"
                ))
                // The WebView has no second window, so a link with target="_blank" arrives here too.
                .on_navigation(move |url| {
                    if outside(url) {
                        crate::emulator::browse(&handle, url.to_string());
                        return false;
                    }
                    true
                })
                .build()?;
            Ok(())
        })
        .run(tauri::generate_context!())
        .expect("Die App ließ sich nicht starten.");
}
