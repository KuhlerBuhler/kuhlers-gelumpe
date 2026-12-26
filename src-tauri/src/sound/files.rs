//! The recordings: WAV files in the folder GELUMPE of the user's music folder, on a phone in the app's own files.

use std::fs::{self, File, OpenOptions};
use std::io::{self, Read, Seek, SeekFrom, Write};
use std::path::{Path, PathBuf};
use std::time::UNIX_EPOCH;

use serde::Serialize;
use tauri::{ipc::Response, WebviewWindow};

use super::{allow, FRAME, RATE};
#[cfg(desktop)]
use crate::open_file::launch;

const HEADER: usize = 44;
/// So much of a recording goes to the page at once when it asks piece by piece.
const PIECE: u64 = 8 << 20;
/// The header is brought up to date this often, so a crash leaves a file that plays.
const SAVE_EVERY: u64 = RATE as u64 * FRAME as u64;

fn header(data: u64) -> [u8; HEADER] {
    // least-code: a WAV counts its bytes in 32 bit, 6.2 hours; longer recordings need RF64.
    let data = u32::try_from(data).unwrap_or(u32::MAX - HEADER as u32);
    let mut out = [0; HEADER];
    let words: [&[u8]; 13] = [
        b"RIFF",
        &(data + HEADER as u32 - 8).to_le_bytes(),
        b"WAVE",
        b"fmt ",
        &16u32.to_le_bytes(),
        &1u16.to_le_bytes(),
        &2u16.to_le_bytes(),
        &RATE.to_le_bytes(),
        &(RATE * FRAME as u32).to_le_bytes(),
        &(FRAME as u16).to_le_bytes(),
        &16u16.to_le_bytes(),
        b"data",
        &data.to_le_bytes(),
    ];
    let mut at = 0;
    for word in words {
        out[at..at + word.len()].copy_from_slice(word);
        at += word.len();
    }
    out
}

pub struct Wav {
    file: File,
    path: PathBuf,
    bytes: u64,
    saved: u64,
}

impl Wav {
    pub fn create(folder: &Path, name: &str) -> Result<Self, String> {
        let path = folder.join(checked(name)?);
        let failed = |e: io::Error| format!("{}: {e}", path.display());
        fs::create_dir_all(folder).map_err(failed)?;
        let mut file = OpenOptions::new()
            .write(true)
            .create_new(true)
            .open(&path)
            .map_err(failed)?;
        file.write_all(&header(0)).map_err(failed)?;
        Ok(Self {
            file,
            path,
            bytes: 0,
            saved: 0,
        })
    }

    pub fn add(&mut self, bytes: &[u8]) -> io::Result<()> {
        self.file.write_all(bytes)?;
        self.bytes += bytes.len() as u64;
        if self.bytes - self.saved >= SAVE_EVERY {
            self.save()?;
        }
        Ok(())
    }

    fn save(&mut self) -> io::Result<()> {
        self.file.seek(SeekFrom::Start(0))?;
        self.file.write_all(&header(self.bytes))?;
        self.file.seek(SeekFrom::End(0))?;
        self.saved = self.bytes;
        Ok(())
    }

    pub fn frames(&self) -> u64 {
        self.bytes / FRAME as u64
    }

    pub fn finish(mut self) -> io::Result<()> {
        self.save()?;
        self.file.sync_all()
    }

    pub fn discard(self) -> io::Result<()> {
        drop(self.file);
        fs::remove_file(self.path)
    }
}

/// A plain name of a WAV file, so no name leaves the folder.
fn checked(name: &str) -> Result<&str, String> {
    let plain = name.len() < 200
        && !name.starts_with('.')
        && !name.contains(['/', '\\', ':', '\0'])
        && name.to_ascii_lowercase().ends_with(".wav");
    plain
        .then_some(name)
        .ok_or_else(|| format!("{name} ist kein Name für eine Aufnahme."))
}

#[cfg(target_os = "android")]
pub use super::android::folder;

#[cfg(desktop)]
pub fn folder() -> Result<PathBuf, String> {
    let music = dirs::audio_dir().or_else(|| dirs::home_dir().map(|home| home.join("Music")));
    Ok(music.ok_or("Der Ordner für Musik fehlt.")?.join("GELUMPE"))
}

#[derive(Serialize)]
#[serde(rename_all = "camelCase")]
pub struct Entry {
    name: String,
    bytes: u64,
    /// In ms, from the size: every recording has the same format.
    length: u64,
    /// ms since 1970.
    changed: u64,
}

#[derive(Serialize)]
#[serde(rename_all = "camelCase")]
pub struct Recordings {
    folder: String,
    files: Vec<Entry>,
}

/// The newest first.
fn list(folder: &Path) -> io::Result<Vec<Entry>> {
    let entries = match fs::read_dir(folder) {
        Err(e) if e.kind() == io::ErrorKind::NotFound => return Ok(Vec::new()),
        entries => entries?,
    };
    let mut files: Vec<Entry> = entries
        .flatten()
        .filter_map(|entry| {
            let name = entry.file_name().into_string().ok()?;
            let meta = entry.metadata().ok().filter(fs::Metadata::is_file)?;
            checked(&name).ok()?;
            let changed = meta.modified().ok()?.duration_since(UNIX_EPOCH).ok()?;
            let data = meta.len().saturating_sub(HEADER as u64);
            Some(Entry {
                name,
                bytes: meta.len(),
                length: data * 1000 / SAVE_EVERY,
                changed: changed.as_millis() as u64,
            })
        })
        .collect();
    files.sort_by(|a, b| b.changed.cmp(&a.changed).then_with(|| b.name.cmp(&a.name)));
    Ok(files)
}

async fn work<T: Send + 'static>(
    window: WebviewWindow,
    work: impl FnOnce() -> Result<T, String> + Send + 'static,
) -> Result<T, String> {
    allow(&window)?;
    tauri::async_runtime::spawn_blocking(work)
        .await
        .map_err(|e| e.to_string())?
}

#[tauri::command]
pub async fn recordings_list(window: WebviewWindow) -> Result<Recordings, String> {
    work(window, || {
        let folder = folder()?;
        let files = list(&folder).map_err(|e| format!("{}: {e}", folder.display()))?;
        Ok(Recordings {
            folder: folder.display().to_string(),
            files,
        })
    })
    .await
}

/// The whole file, or the piece that begins at `from`; behind the end it is empty.
fn read(path: &Path, from: Option<u64>) -> io::Result<Vec<u8>> {
    let Some(from) = from else {
        return fs::read(path);
    };
    let mut file = File::open(path)?;
    file.seek(SeekFrom::Start(from))?;
    let mut piece = Vec::new();
    file.take(PIECE).read_to_end(&mut piece)?;
    Ok(piece)
}

/// For the player of the page. A phone asks piece by piece: Android hands an answer over in the memory of its Java side, which is small.
#[tauri::command]
pub async fn recordings_read(
    window: WebviewWindow,
    name: String,
    from: Option<u64>,
) -> Result<Response, String> {
    work(window, move || {
        read(&folder()?.join(checked(&name)?), from)
            .map(Response::new)
            .map_err(|e| format!("{name}: {e}"))
    })
    .await
}

/// A recording to copy elsewhere (recordings_save in mobile.rs).
#[cfg(target_os = "android")]
pub fn recording(name: &str) -> Result<File, String> {
    File::open(folder()?.join(checked(name)?)).map_err(|e| format!("{name}: {e}"))
}

/// Opens a recording in the program the computer plays WAV files with; without a name the folder.
#[cfg(desktop)]
#[tauri::command]
pub async fn recordings_open(window: WebviewWindow, name: Option<String>) -> Result<(), String> {
    work(window, move || {
        let folder = folder()?;
        match name {
            Some(name) => launch(&folder.join(checked(&name)?), false),
            None => launch(&folder, false),
        }
    })
    .await
}

#[tauri::command]
pub async fn recordings_delete(window: WebviewWindow, name: String) -> Result<(), String> {
    work(window, move || {
        fs::remove_file(folder()?.join(checked(&name)?)).map_err(|e| format!("{name}: {e}"))
    })
    .await
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn a_recording_is_a_wav_that_plays_at_any_moment() {
        let folder =
            std::env::temp_dir().join(format!("gelumpe-sound-test-{}", std::process::id()));
        let _ = fs::remove_dir_all(&folder);
        assert!(list(&folder).unwrap().is_empty());
        let mut wav = Wav::create(&folder, "One.wav").unwrap();
        assert!(
            Wav::create(&folder, "One.wav").is_err(),
            "a recording never replaces another one"
        );
        let second = vec![7u8; SAVE_EVERY as usize];
        wav.add(&second).unwrap();
        // One second in, before it is finished.
        let bytes = fs::read(folder.join("One.wav")).unwrap();
        assert_eq!(&bytes[40..44], &(SAVE_EVERY as u32).to_le_bytes());
        wav.add(&second[..400]).unwrap();
        assert_eq!(wav.frames(), 48100);
        wav.finish().unwrap();
        let bytes = fs::read(folder.join("One.wav")).unwrap();
        assert_eq!(bytes.len(), HEADER + SAVE_EVERY as usize + 400);
        assert_eq!(&bytes[4..8], &(bytes.len() as u32 - 8).to_le_bytes());
        assert_eq!(&bytes[40..44], &(SAVE_EVERY as u32 + 400).to_le_bytes());
        assert_eq!(
            (&bytes[..4], &bytes[8..16]),
            (&b"RIFF"[..], &b"WAVEfmt "[..])
        );
        assert_eq!(bytes[24..28], 48000u32.to_le_bytes());
        let path = folder.join("One.wav");
        assert_eq!(read(&path, None).unwrap(), bytes);
        assert_eq!(read(&path, Some(100)).unwrap(), &bytes[100..]);
        assert!(read(&path, Some(bytes.len() as u64)).unwrap().is_empty());
        let long = File::create(folder.join("Long.bin")).unwrap();
        long.set_len(PIECE + 5).unwrap();
        for (from, length) in [(0, PIECE), (PIECE, 5), (PIECE + 5, 0)] {
            let piece = read(&folder.join("Long.bin"), Some(from)).unwrap();
            assert_eq!(piece.len() as u64, length);
        }
        fs::write(folder.join("Notes.txt"), b"x").unwrap();
        let files = list(&folder).unwrap();
        assert_eq!(files.len(), 1);
        assert_eq!(files[0].length, 1002);
        fs::remove_dir_all(&folder).unwrap();
    }

    #[test]
    fn no_name_leaves_the_folder() {
        assert!(checked("Electribe 2026-12-26 15-04-05.wav").is_ok());
        for bad in [
            "../x.wav", "a/b.wav", "a\\b.wav", "C:x.wav", ".x.wav", "x.txt", "",
        ] {
            assert!(checked(bad).is_err(), "{bad}");
        }
    }

    #[test]
    fn a_very_long_recording_keeps_a_valid_header() {
        let bytes = header(u64::from(u32::MAX) + 5);
        assert_eq!(&bytes[4..8], &(u32::MAX - 8).to_le_bytes());
    }
}
