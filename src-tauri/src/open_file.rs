//! A file of the Electribe's card in a program of this computer (site/app/open-file.mjs): the page hands over its bytes, the app
//! puts them into a folder of their own below the system's temporary folder and opens them. The page then asks for the state of
//! the copy and reads it back once the program has saved it. Only kinds of files that a program shows are opened; a script or
//! a program from the card would be started by the same call.

#[cfg(desktop)]
use std::{
    fs,
    path::{Path, PathBuf},
    process::Command,
    sync::Mutex,
    time::{Duration, SystemTime, UNIX_EPOCH},
};

use tauri::ipc::{InvokeBody, Request};
#[cfg(desktop)]
use tauri::{ipc::Response, State, WebviewWindow};

#[cfg(desktop)]
use crate::midi::trusted_origin;

/// `%XX` back to bytes; the page sends the file name URI-encoded because a header carries ASCII only.
fn decode(text: &str) -> String {
    let raw = text.as_bytes();
    let mut out = Vec::with_capacity(raw.len());
    let mut i = 0;
    while i < raw.len() {
        let hex = |b: u8| (b as char).to_digit(16).map(|d| d as u8);
        match (
            raw[i],
            raw.get(i + 1).copied().and_then(hex),
            raw.get(i + 2).copied().and_then(hex),
        ) {
            (b'%', Some(hi), Some(lo)) => {
                out.push(hi << 4 | lo);
                i += 3;
            }
            (b, _, _) => {
                out.push(b);
                i += 1;
            }
        }
    }
    String::from_utf8_lossy(&out).into_owned()
}

/// The name and the bytes of a file the page sends as the body of a command.
pub fn sent_file(request: &Request<'_>) -> Result<(Option<String>, Vec<u8>), String> {
    // A raw body where the WebView passes one; Android's IPC bridge may hand it over as a JSON array of bytes.
    let bytes: Vec<u8> = match request.body() {
        InvokeBody::Raw(bytes) => bytes.clone(),
        InvokeBody::Json(value) => serde_json::from_value(value.clone())
            .map_err(|_| "Es kam keine Datei an.".to_string())?,
    };
    let name = request
        .headers()
        .get("x-file-name")
        .and_then(|v| v.to_str().ok())
        .map(decode)
        .filter(|n| !n.is_empty() && !n.contains('/'));
    Ok((name, bytes))
}

/// Who opens a kind of file: the program the person chose for it, or the text editor. The second is for texts whose kind may
/// have no program, or one that runs them (Windows starts a .js file).
#[cfg(desktop)]
#[derive(Debug, PartialEq, Clone, Copy)]
enum Program {
    Own,
    TextEditor,
}

/// The kinds of files, in the same words as OUTSIDE in site/app/card-files.mjs; None for any other.
#[cfg(desktop)]
fn program_for(name: &str) -> Option<Program> {
    let (_, kind) = name.rsplit_once('.')?;
    match kind.to_ascii_lowercase().as_str() {
        "txt" | "csv" | "wav" | "aif" | "aiff" | "mid" | "bmp" | "png" | "jpg" | "jpeg" | "gif" => {
            Some(Program::Own)
        }
        "md" | "json" | "ini" | "cfg" | "conf" | "log" | "xml" | "yml" | "yaml" | "js" | "mjs"
        | "nfo" => Some(Program::TextEditor),
        _ => None,
    }
}

#[cfg(desktop)]
fn launch(path: &Path, program: Program) -> Result<(), String> {
    let text = program == Program::TextEditor;
    let failed = |e: String| format!("Es ließ sich kein Programm dafür starten: {e}");
    if cfg!(target_os = "macos") {
        let mut open = Command::new("open");
        if text {
            open.arg("-t");
        }
        let status = open.arg(path).status().map_err(|e| failed(e.to_string()))?;
        return if status.success() {
            Ok(())
        } else {
            Err(failed(status.to_string()))
        };
    }
    let mut open = if !cfg!(windows) {
        Command::new("xdg-open")
    } else if text {
        Command::new("notepad")
    } else {
        let mut open = Command::new("rundll32");
        open.arg("url.dll,FileProtocolHandler");
        open
    };
    open.arg(path)
        .spawn()
        .map(|_| ())
        .map_err(|e| failed(e.to_string()))
}

/// The copies opened since the start of the app; the page names one by its place in the list.
#[cfg(desktop)]
#[derive(Default)]
pub struct Opened(Mutex<Vec<PathBuf>>);

/// Copies of earlier days go when the next file is opened, not at the end of the app: a program may still hold them.
#[cfg(desktop)]
const KEPT: Duration = Duration::from_secs(7 * 24 * 60 * 60);

#[cfg(desktop)]
fn forget_old(base: &Path) {
    let Ok(entries) = fs::read_dir(base) else {
        return;
    };
    for entry in entries.flatten() {
        let age = entry
            .metadata()
            .and_then(|m| m.modified())
            .ok()
            .and_then(|t| t.elapsed().ok());
        if age.is_some_and(|a| a > KEPT) {
            let _ = fs::remove_dir_all(entry.path());
        }
    }
}

/// Writes `bytes` as `name` into a new folder below `base`.
#[cfg(desktop)]
fn put(base: &Path, name: &str, bytes: &[u8]) -> Result<PathBuf, String> {
    if name.starts_with('.') || name.contains(['/', '\\', ':', '\0']) {
        return Err(format!("{name} ist kein Dateiname."));
    }
    let failed = |e: std::io::Error| format!("{name} ließ sich nicht zwischenspeichern: {e}");
    let now = SystemTime::now()
        .duration_since(UNIX_EPOCH)
        .map_err(|e| e.to_string())?;
    let dir = base.join(format!("{}-{}", std::process::id(), now.as_nanos()));
    fs::create_dir_all(&dir).map_err(failed)?;
    let path = dir.join(name);
    fs::write(&path, bytes).map_err(failed)?;
    Ok(path)
}

/// What changes when a program saves the file; None while it is not there.
#[cfg(desktop)]
fn state_of(path: &Path) -> Option<String> {
    let meta = fs::metadata(path).ok().filter(|m| m.is_file())?;
    let when = meta.modified().ok()?.duration_since(UNIX_EPOCH).ok()?;
    Some(format!("{}-{}", when.as_nanos(), meta.len()))
}

#[cfg(desktop)]
fn allow(window: &WebviewWindow) -> Result<(), String> {
    let address = window.url().map_err(|e| e.to_string())?;
    if trusted_origin(window.label(), address.as_str()) {
        Ok(())
    } else {
        Err("Nur das lokale Hauptfenster darf Dateien öffnen.".into())
    }
}

#[cfg(desktop)]
fn copy(opened: &State<'_, Opened>, id: usize) -> Result<PathBuf, String> {
    opened
        .0
        .lock()
        .map_err(|e| e.to_string())?
        .get(id)
        .cloned()
        .ok_or("Diese Datei ist nicht geöffnet.".into())
}

/// Opens the sent file in a program; the number the other two commands know it by.
#[cfg(desktop)]
#[tauri::command]
pub async fn file_open(
    window: WebviewWindow,
    opened: State<'_, Opened>,
    request: Request<'_>,
) -> Result<usize, String> {
    allow(&window)?;
    let (name, bytes) = sent_file(&request)?;
    let name = name.ok_or("Der Dateiname fehlt.")?;
    let program = program_for(&name).ok_or(format!("{name} lässt sich hier nicht öffnen."))?;
    let path = tauri::async_runtime::spawn_blocking(move || {
        let base = std::env::temp_dir().join("gelumpe-open");
        forget_old(&base);
        let path = put(&base, &name, &bytes)?;
        launch(&path, program)?;
        Ok::<_, String>(path)
    })
    .await
    .map_err(|e| e.to_string())??;
    let mut all = opened.0.lock().map_err(|e| e.to_string())?;
    all.push(path);
    Ok(all.len() - 1)
}

#[cfg(desktop)]
#[tauri::command]
pub async fn file_open_state(
    window: WebviewWindow,
    opened: State<'_, Opened>,
    id: usize,
) -> Result<Option<String>, String> {
    allow(&window)?;
    Ok(state_of(&copy(&opened, id)?))
}

#[cfg(desktop)]
#[tauri::command]
pub async fn file_open_read(
    window: WebviewWindow,
    opened: State<'_, Opened>,
    id: usize,
) -> Result<Response, String> {
    allow(&window)?;
    let path = copy(&opened, id)?;
    let bytes = tauri::async_runtime::spawn_blocking(move || fs::read(path))
        .await
        .map_err(|e| e.to_string())?
        .map_err(|e| e.to_string())?;
    Ok(Response::new(bytes))
}

#[cfg(all(test, desktop))]
mod tests {
    use super::*;

    #[test]
    fn only_files_a_program_shows() {
        assert_eq!(program_for("set.TXT"), Some(Program::Own));
        assert_eq!(program_for("take.wav"), Some(Program::Own));
        assert_eq!(program_for("plugin.js"), Some(Program::TextEditor));
        for bad in [
            "x.command",
            "x.exe",
            "x.bat",
            "x.sh",
            "x.app",
            "x.lnk",
            "x.desktop",
            "x.txt.exe",
            "SYSTEM.VSB",
            "x.html",
            "txt",
            "x.",
        ] {
            assert_eq!(program_for(bad), None, "{bad}");
        }
    }

    #[test]
    fn a_copy_has_its_own_folder_and_shows_when_it_was_saved() {
        let base = std::env::temp_dir().join(format!("gelumpe-open-test-{}", std::process::id()));
        let one = put(&base, "Notiz (1), Köln.txt", b"one").unwrap();
        let two = put(&base, "Notiz (1), Köln.txt", b"two").unwrap();
        assert_ne!(one, two);
        assert_eq!(fs::read(&one).unwrap(), b"one");
        let before = state_of(&one).unwrap();
        assert_eq!(state_of(&one).unwrap(), before);
        fs::write(&one, b"three").unwrap();
        assert_ne!(state_of(&one).unwrap(), before);
        fs::remove_file(&one).unwrap();
        assert_eq!(state_of(&one), None);
        for bad in ["../x.txt", "a\\b.txt", "C:x.txt", ".x.txt"] {
            assert!(put(&base, bad, b"x").is_err(), "{bad}");
        }
        forget_old(&base);
        assert!(two.exists());
        let _ = fs::remove_dir_all(&base);
    }

    #[test]
    fn names_come_back_from_the_header() {
        assert_eq!(decode("Gr%C3%BC%C3%9Fe%20100%25.txt"), "Grüße 100%.txt");
    }
}
