//! One file of data/ai-models.json: loaded into `<name>.part`, compared with its SHA-256, then given its name. A stopped
//! or broken load goes on where it ended, a file that arrives wrong is deleted.

use std::fs::{self, OpenOptions};
use std::io::{Read, Write};
use std::path::{Path, PathBuf};
use std::sync::atomic::{AtomicBool, Ordering};
use std::time::Duration;

use sha2::{Digest, Sha256};

use super::lock::File;

const TRIES: u32 = 4;

pub fn place(root: &Path, file: &File) -> PathBuf {
    root.join("files").join(&file.path)
}

fn part(root: &Path, file: &File) -> PathBuf {
    let mut path = place(root, file).into_os_string();
    path.push(".part");
    path.into()
}

fn size(path: &Path) -> u64 {
    fs::metadata(path).map_or(0, |m| m.len())
}

/// A file only gets its name after the comparison, so its size is enough here.
pub fn complete(root: &Path, file: &File) -> bool {
    size(&place(root, file)) == file.size
}

/// How much of the file is there.
pub fn present(root: &Path, file: &File) -> u64 {
    if complete(root, file) {
        return file.size;
    }
    size(&part(root, file)).min(file.size)
}

/// With what lies next to it under its name: a half loaded one, and the networks the worker wrote from it.
pub fn delete(root: &Path, file: &File) {
    let path = place(root, file);
    let _ = fs::remove_file(&path);
    let (Some(folder), Some(name)) = (path.parent(), path.file_name()) else {
        return;
    };
    let own = format!("{}.", name.to_string_lossy());
    for entry in fs::read_dir(folder).into_iter().flatten().flatten() {
        if entry.file_name().to_string_lossy().starts_with(&own) {
            let _ = fs::remove_file(entry.path());
        }
    }
}

pub fn agent() -> ureq::Agent {
    ureq::AgentBuilder::new()
        .user_agent("kuhlers-gelumpe")
        .timeout_connect(Duration::from_secs(15))
        .timeout_read(Duration::from_secs(30))
        .build()
}

/// Loads what is missing of `file`; `progress` hears how much of it is there.
pub fn fetch(
    agent: &ureq::Agent,
    root: &Path,
    file: &File,
    cancel: &AtomicBool,
    progress: &dyn Fn(u64),
) -> Result<(), String> {
    if complete(root, file) {
        return Ok(());
    }
    let path = part(root, file);
    fs::create_dir_all(path.parent().ok_or("failed")?).map_err(|_| "write")?;
    let mut tries = 0;
    while size(&path) < file.size {
        let before = size(&path);
        match receive(agent, &path, file, cancel, progress) {
            Ok(()) => {}
            Err(code) if code == "network" => {
                // A connection that brought something may break as often as it likes.
                tries = if size(&path) > before { 1 } else { tries + 1 };
                if tries >= TRIES {
                    return Err(code);
                }
                std::thread::sleep(Duration::from_millis(400 * u64::from(tries)));
            }
            Err(code) => return Err(code),
        }
    }
    if hash(&path, cancel)? != file.sha256 {
        let _ = fs::remove_file(&path);
        return Err("checksum".into());
    }
    fs::rename(&path, place(root, file)).map_err(|_| "write".into())
}

fn stopped(cancel: &AtomicBool) -> Result<(), String> {
    match cancel.load(Ordering::SeqCst) {
        true => Err("cancelled".into()),
        false => Ok(()),
    }
}

fn receive(
    agent: &ureq::Agent,
    path: &Path,
    file: &File,
    cancel: &AtomicBool,
    progress: &dyn Fn(u64),
) -> Result<(), String> {
    stopped(cancel)?;
    let mut there = size(path);
    let mut request = agent.get(&file.url);
    if there + file.offset > 0 {
        let to = match file.offset {
            0 => String::new(),
            offset => (offset + file.size - 1).to_string(),
        };
        request = request.set("Range", &format!("bytes={}-{to}", file.offset + there));
    }
    let answer = request.call().map_err(|_| "network")?;
    let append = answer.status() == 206;
    // A server that does not know ranges sends the whole file again.
    if !append {
        if file.offset > 0 {
            return Err("network".into());
        }
        there = 0;
    }
    let mut out = OpenOptions::new()
        .create(true)
        .write(true)
        .append(append)
        .truncate(!append)
        .open(path)
        .map_err(|_| "write")?;
    let mut reader = answer.into_reader().take(file.size - there);
    let mut buffer = vec![0u8; 256 * 1024];
    loop {
        stopped(cancel)?;
        let n = reader.read(&mut buffer).map_err(|_| "network")?;
        if n == 0 {
            break;
        }
        out.write_all(&buffer[..n]).map_err(|_| "write")?;
        there += n as u64;
        progress(there);
    }
    match there == file.size {
        true => Ok(()),
        false => Err("network".into()),
    }
}

fn hash(path: &Path, cancel: &AtomicBool) -> Result<String, String> {
    let mut source = fs::File::open(path).map_err(|_| "write")?;
    let mut sum = Sha256::new();
    let mut buffer = vec![0u8; 1024 * 1024];
    loop {
        stopped(cancel)?;
        match source.read(&mut buffer).map_err(|_| "write")? {
            0 => return Ok(format!("{:x}", sum.finalize())),
            n => sum.update(&buffer[..n]),
        }
    }
}

#[cfg(test)]
pub mod tests {
    use super::*;
    use std::io::{BufRead, BufReader};
    use std::net::TcpListener;
    use std::sync::{Arc, Mutex};

    /// A folder of its own for one test, deleted at its end.
    pub struct Folder(pub PathBuf);
    impl Folder {
        pub fn new(name: &str) -> Self {
            let dir =
                std::env::temp_dir().join(format!("gelumpe-ai-{name}-{}", std::process::id()));
            let _ = fs::remove_dir_all(&dir);
            fs::create_dir_all(&dir).unwrap();
            Self(dir)
        }
    }
    impl Drop for Folder {
        fn drop(&mut self) {
            let _ = fs::remove_dir_all(&self.0);
        }
    }

    /// Serves `/moved` as a redirect to `/file`; `cut` ends the first answers after that many bytes. Returns the address
    /// and the ranges asked for.
    pub fn server(
        body: Vec<u8>,
        cuts: Vec<usize>,
        ranges: bool,
    ) -> (String, Arc<Mutex<Vec<String>>>) {
        let listener = TcpListener::bind("127.0.0.1:0").unwrap();
        let base = format!("http://{}", listener.local_addr().unwrap());
        let asked = Arc::new(Mutex::new(Vec::new()));
        let heard = asked.clone();
        std::thread::spawn(move || {
            let mut cuts = cuts.into_iter();
            for stream in listener.incoming() {
                let mut stream = stream.unwrap();
                let lines: Vec<String> = BufReader::new(stream.try_clone().unwrap())
                    .lines()
                    .map_while(Result::ok)
                    .take_while(|line| !line.is_empty())
                    .collect();
                if lines[0].contains("/moved") {
                    let _ = stream.write_all(b"HTTP/1.1 302 Found\r\nLocation: /file\r\nContent-Length: 0\r\nConnection: close\r\n\r\n");
                    continue;
                }
                let range = lines.iter().find_map(|l| {
                    let (name, value) = l.split_once(": bytes=")?;
                    name.eq_ignore_ascii_case("range")
                        .then(|| value.split('-').next().unwrap_or_default().to_string())
                });
                heard
                    .lock()
                    .unwrap()
                    .push(range.clone().unwrap_or_default());
                let from = range.filter(|_| ranges).map_or(0, |r| r.parse().unwrap());
                let status = if from > 0 {
                    "206 Partial Content"
                } else {
                    "200 OK"
                };
                let rest = &body[from..];
                let _ = write!(
                    stream,
                    "HTTP/1.1 {status}\r\nContent-Length: {}\r\nConnection: close\r\n\r\n",
                    rest.len()
                );
                let _ =
                    stream.write_all(&rest[..cuts.next().unwrap_or(rest.len()).min(rest.len())]);
            }
        });
        (base, asked)
    }

    pub fn file(url: String, path: &str, body: &[u8]) -> File {
        File {
            path: path.into(),
            url,
            offset: 0,
            size: body.len() as u64,
            sha256: format!("{:x}", Sha256::digest(body)),
        }
    }

    fn body() -> Vec<u8> {
        (0..700_000u32).map(|n| (n * 7 % 251) as u8).collect()
    }

    #[test]
    fn a_broken_connection_goes_on_where_it_ended() {
        let root = Folder::new("resume");
        let (base, asked) = server(body(), vec![300_000], true);
        let file = file(format!("{base}/moved"), "a/model.bin", &body());
        let heard = Mutex::new(0);
        fetch(&agent(), &root.0, &file, &AtomicBool::new(false), &|n| {
            *heard.lock().unwrap() = n
        })
        .unwrap();
        assert_eq!(fs::read(place(&root.0, &file)).unwrap(), body());
        assert_eq!(*heard.lock().unwrap(), file.size);
        assert_eq!(*asked.lock().unwrap(), ["", "300000"]);
        assert!(!part(&root.0, &file).exists());
    }

    #[test]
    fn a_server_without_ranges_starts_over() {
        let root = Folder::new("no-range");
        let (base, _) = server(body(), vec![300_000], false);
        let file = file(format!("{base}/file"), "model.bin", &body());
        fetch(&agent(), &root.0, &file, &AtomicBool::new(false), &|_| {}).unwrap();
        assert_eq!(fs::read(place(&root.0, &file)).unwrap(), body());
    }

    #[test]
    fn a_wrong_file_is_deleted() {
        let root = Folder::new("wrong");
        let (base, _) = server(vec![1; 5000], vec![], true);
        let file = file(format!("{base}/file"), "model.bin", &[2; 5000]);
        let result = fetch(&agent(), &root.0, &file, &AtomicBool::new(false), &|_| {});
        assert_eq!(result, Err("checksum".into()));
        assert_eq!(present(&root.0, &file), 0);
        assert!(!complete(&root.0, &file));
    }

    #[test]
    fn stopping_keeps_what_is_there() {
        let root = Folder::new("stop");
        let (base, asked) = server(body(), vec![], true);
        let file = file(format!("{base}/file"), "model.bin", &body());
        let cancel = AtomicBool::new(false);
        let result = fetch(&agent(), &root.0, &file, &cancel, &|_| {
            cancel.store(true, Ordering::SeqCst)
        });
        assert_eq!(result, Err("cancelled".into()));
        let there = present(&root.0, &file);
        assert!(there > 0 && there < file.size);
        cancel.store(false, Ordering::SeqCst);
        fetch(&agent(), &root.0, &file, &cancel, &|_| {}).unwrap();
        assert_eq!(asked.lock().unwrap()[1], there.to_string());
        assert_eq!(fs::read(place(&root.0, &file)).unwrap(), body());
    }

    #[test]
    fn no_server_is_a_network_error() {
        let root = Folder::new("offline");
        let port = TcpListener::bind("127.0.0.1:0")
            .unwrap()
            .local_addr()
            .unwrap()
            .port();
        let file = file(format!("http://127.0.0.1:{port}/file"), "model.bin", b"x");
        let result = fetch(&agent(), &root.0, &file, &AtomicBool::new(false), &|_| {});
        assert_eq!(result, Err("network".into()));
    }
}
