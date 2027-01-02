//! Where a received file goes. The other side names it, so the name is only a suggestion: no folders, nothing a system
//! treats specially, nothing that hides its real ending. The bytes land in a file of their own next to the goal and get
//! the name only once size and checksum fit; a name that is taken gets a number, nothing is written over.

use std::fs::{self, File, OpenOptions};
use std::io::{self, Write};
use std::path::{Path, PathBuf};

use sha2::{Digest, Sha256};

const PART: (&str, &str) = (".gelumpe-", ".part");
/// In characters; every file system the app writes to takes 255 bytes.
const LONGEST: usize = 60;
const FALLBACK: &str = "GELUMPE";

/// Characters that show nothing or turn the reading direction: they can make "x.exe" look like "exe.wav".
fn hidden(c: char) -> bool {
    c.is_control()
        || matches!(c, '\u{200b}'..='\u{200f}' | '\u{202a}'..='\u{202e}' | '\u{2060}'..='\u{206f}' | '\u{feff}' | '\u{61c}')
}

/// A name for the screen: one line, no hidden characters, not endless.
pub fn clean_label(raw: &str) -> String {
    let text: String = raw.chars().filter(|c| !hidden(*c)).take(40).collect();
    text.trim().to_string()
}

/// A plain file name on every system out of whatever came in.
pub fn clean_name(raw: &str) -> String {
    let last = raw.rsplit(['/', '\\']).next().unwrap_or_default();
    let text: String = last
        .chars()
        .filter(|c| !hidden(*c))
        .map(|c| if r#"<>:"|?*"#.contains(c) { '_' } else { c })
        .collect();
    let text = text
        .trim_start_matches(['.', ' '])
        .trim_end_matches(['.', ' ']);
    let (stem, kind) = match text.rsplit_once('.') {
        Some((stem, kind)) if !stem.is_empty() && kind.chars().count() <= 12 => (stem, Some(kind)),
        _ => (text, None),
    };
    let mut stem: String = stem.chars().take(LONGEST).collect();
    stem.truncate(stem.trim_end().len());
    if stem.is_empty() {
        stem = FALLBACK.into();
    }
    // Windows takes these for devices, with any ending.
    let device = stem
        .split('.')
        .next()
        .unwrap_or_default()
        .trim_end()
        .to_ascii_uppercase();
    let numbered = |p: &str| {
        device.strip_prefix(p).is_some_and(|n| {
            n.chars().count() == 1 && n.chars().all(|c| c.is_ascii_digit() || "¹²³".contains(c))
        })
    };
    if ["CON", "PRN", "AUX", "NUL"].contains(&device.as_str()) || numbered("COM") || numbered("LPT")
    {
        stem.insert(0, '_');
    }
    match kind {
        Some(kind) => format!("{stem}.{kind}"),
        None => stem,
    }
}

/// `name` for the first try, then "name (2)", "name (3)".
fn numbered(name: &str, n: usize) -> String {
    if n < 2 {
        return name.into();
    }
    match name.rsplit_once('.') {
        Some((stem, kind)) if !stem.is_empty() => format!("{stem} ({n}).{kind}"),
        _ => format!("{name} ({n})"),
    }
}

/// A file on its way in. Dropped before `finish`, it leaves nothing behind.
pub struct Incoming {
    dir: PathBuf,
    name: String,
    part: PathBuf,
    file: Option<File>,
    size: u64,
    got: u64,
    sum: Sha256,
}

impl Incoming {
    pub fn begin(dir: &Path, name: &str, size: u64) -> io::Result<Self> {
        fs::create_dir_all(dir)?;
        let mut tag = [0; 8];
        getrandom::fill(&mut tag).map_err(|e| io::Error::other(e.to_string()))?;
        let part = dir.join(format!(
            "{}{:016x}{}",
            PART.0,
            u64::from_be_bytes(tag),
            PART.1
        ));
        let file = OpenOptions::new()
            .write(true)
            .create_new(true)
            .open(&part)?;
        Ok(Self {
            dir: dir.into(),
            name: clean_name(name),
            part,
            file: Some(file),
            size,
            got: 0,
            sum: Sha256::new(),
        })
    }

    pub fn write(&mut self, bytes: &[u8]) -> io::Result<u64> {
        self.got += bytes.len() as u64;
        if self.got > self.size {
            return Err(io::Error::new(
                io::ErrorKind::InvalidData,
                "more than announced",
            ));
        }
        self.sum.update(bytes);
        self.file.as_mut().expect("open").write_all(bytes)?;
        Ok(self.got)
    }

    /// Checks size and checksum and gives the file its name; where it is now.
    pub fn finish(mut self, sum: &[u8]) -> io::Result<PathBuf> {
        if self.got != self.size || self.sum.clone().finalize().as_slice() != sum {
            return Err(io::Error::new(io::ErrorKind::InvalidData, "checksum"));
        }
        // Closed before the rename: Windows moves no open file.
        self.file.take().expect("open").sync_all()?;
        for n in 1..10_000 {
            let goal = self.dir.join(numbered(&self.name, n));
            // Takes the name first, so that nothing that appears meanwhile is replaced.
            match OpenOptions::new().write(true).create_new(true).open(&goal) {
                Ok(_) => {
                    return match fs::rename(&self.part, &goal) {
                        Ok(()) => Ok(goal),
                        Err(e) => {
                            let _ = fs::remove_file(&goal);
                            Err(e)
                        }
                    }
                }
                Err(e) if e.kind() == io::ErrorKind::AlreadyExists => {}
                Err(e) => return Err(e),
            }
        }
        Err(io::ErrorKind::AlreadyExists.into())
    }
}

impl Drop for Incoming {
    fn drop(&mut self) {
        self.file = None;
        let _ = fs::remove_file(&self.part);
    }
}

/// Removes what a crash or a power cut left of earlier transfers. Only while none runs.
pub fn sweep(dir: &Path) {
    for entry in fs::read_dir(dir).into_iter().flatten().flatten() {
        let name = entry.file_name().to_string_lossy().into_owned();
        let tag = name
            .strip_prefix(PART.0)
            .and_then(|n| n.strip_suffix(PART.1));
        if tag.is_some_and(|t| t.len() == 16 && t.chars().all(|c| c.is_ascii_hexdigit())) {
            let _ = fs::remove_file(entry.path());
        }
    }
}
