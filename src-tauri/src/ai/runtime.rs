//! Python and the packages of an engine, unpacked once from the loaded archives and then used by every model of that
//! engine. The archives go after that. A folder only gets its name when it is whole. The phone needs no Python: its
//! package is the library of ONNX Runtime alone.

use std::fs;
use std::path::{Path, PathBuf};
use std::process::Command;
use std::sync::atomic::AtomicBool;

use flate2::read::DeflateDecoder;
use sha2::{Digest, Sha256};

use super::download::{self, agent, complete, fetch, place, present};
use super::lock::{File, Plan};

/// Python and the packages take about this many times their download on the disk.
const UNPACKED: u64 = 5;
/// The file of an engine without Python, in the folder of its packages.
pub fn library_name(engine: &str) -> &'static str {
    match engine {
        "litert-app" => "libLiteRt.so",
        _ => "libonnxruntime.so",
    }
}

/// A command that opens no console window on Windows and takes nothing over from the app's own surroundings.
pub fn quiet(program: impl AsRef<std::ffi::OsStr>) -> Command {
    let mut command = Command::new(program);
    // The AppImage points these at its own libraries.
    for name in ["LD_LIBRARY_PATH", "LD_PRELOAD", "PYTHONHOME", "PYTHONPATH"] {
        command.env_remove(name);
    }
    #[cfg(windows)]
    {
        use std::os::windows::process::CommandExt;
        const CREATE_NO_WINDOW: u32 = 0x0800_0000;
        command.creation_flags(CREATE_NO_WINDOW);
    }
    command
}

fn run(command: &mut Command) -> Result<(), String> {
    match command.output() {
        Ok(output) if output.status.success() => Ok(()),
        Ok(output) => {
            eprintln!("ai: {}", String::from_utf8_lossy(&output.stderr));
            Err("unpack".into())
        }
        Err(error) => {
            eprintln!("ai: {error}");
            Err("unpack".into())
        }
    }
}

/// The library of ONNX Runtime from its package, where it lies as a raw deflate stream.
fn inflate(from: &Path, to: &Path) -> Result<(), String> {
    let packed = fs::File::open(from).map_err(|_| "unpack")?;
    let mut out = fs::File::create(to).map_err(|_| "write")?;
    std::io::copy(&mut DeflateDecoder::new(packed), &mut out).map_err(|_| "unpack")?;
    // Android loads no library that can still be written to.
    let mut rights = out.metadata().map_err(|_| "write")?.permissions();
    rights.set_readonly(true);
    fs::set_permissions(to, rights).map_err(|_| "write".into())
}

/// Fills `folder` under another name first. A half one from a crash is replaced.
fn whole(folder: &Path, fill: impl FnOnce(&Path) -> Result<(), String>) -> Result<(), String> {
    let mut half = folder.as_os_str().to_owned();
    half.push(".part");
    let half = PathBuf::from(half);
    let _ = fs::remove_dir_all(&half);
    fs::create_dir_all(&half).map_err(|_| "write")?;
    let result = fill(&half).and_then(|()| fs::rename(&half, folder).map_err(|_| "write".into()));
    if result.is_err() {
        let _ = fs::remove_dir_all(&half);
    }
    result
}

impl Plan<'_> {
    fn python_folder(&self, root: &Path) -> Option<PathBuf> {
        let name = format!("python-{}", &self.python?.sha256[..8]);
        Some(root.join("runtime").join(name))
    }

    /// The Python program.
    pub fn python(&self, root: &Path) -> Option<PathBuf> {
        let program = if cfg!(windows) {
            "python/python.exe"
        } else {
            "python/bin/python3"
        };
        Some(self.python_folder(root)?.join(program))
    }

    /// The folder with the engine's packages.
    pub fn site(&self, root: &Path) -> PathBuf {
        let mut sum = Sha256::new();
        for file in self.packs {
            sum.update(&file.sha256);
        }
        let sum = format!("{:x}", sum.finalize());
        root.join("runtime")
            .join(format!("site-{}-{}", self.engine, &sum[..8]))
    }

    fn archives(&self, root: &Path) -> Vec<&File> {
        let there = self.python_folder(root).is_some_and(|f| f.is_dir());
        let python = self.python.filter(|_| !there);
        let packs = if self.site(root).is_dir() {
            &[]
        } else {
            self.packs
        };
        python.into_iter().chain(packs).collect()
    }

    pub fn size(&self) -> u64 {
        let files = self.packs.iter().chain(self.files.values());
        files.chain(self.python).map(|f| f.size).sum()
    }

    /// How much is still to be loaded.
    pub fn missing(&self, root: &Path) -> u64 {
        let files = self.archives(root).into_iter().chain(self.files.values());
        files.map(|f| f.size - present(root, f)).sum()
    }

    pub fn installed(&self, root: &Path) -> bool {
        self.archives(root).is_empty() && self.files.values().all(|f| complete(root, f))
    }

    /// Loads and unpacks what is missing; `tell` hears (there, all, unpacking).
    pub fn install(
        &self,
        root: &Path,
        free: u64,
        cancel: &AtomicBool,
        tell: &dyn Fn(u64, u64, bool),
    ) -> Result<(), String> {
        let total = self.size();
        let mut there = total - self.missing(root);
        tell(there, total, false);
        let archives = self.archives(root);
        let unpacked: u64 = archives.iter().map(|f| f.size * UNPACKED).sum();
        if free < self.missing(root) + unpacked + self.room {
            return Err("space".into());
        }
        let agent = agent();
        for file in archives.iter().copied().chain(self.files.values()) {
            there -= present(root, file);
            fetch(&agent, root, file, cancel, &|now| {
                tell(there + now, total, false)
            })?;
            there += file.size;
        }
        if !archives.is_empty() {
            tell(there, total, true);
            self.unpack(root)?;
            for file in archives {
                download::delete(root, file);
            }
        }
        Ok(())
    }

    fn unpack(&self, root: &Path) -> Result<(), String> {
        let python = self.python.zip(self.python_folder(root));
        if let Some((python, folder)) = python.filter(|(_, folder)| !folder.is_dir()) {
            // Windows brings its own tar; another one in the PATH may read "C:" as a computer's name.
            let tar = match std::env::var_os("SystemRoot") {
                Some(windows) if cfg!(windows) => {
                    PathBuf::from(windows).join("System32").join("tar.exe")
                }
                _ => "tar".into(),
            };
            let archive = place(root, python);
            whole(&folder, |half| {
                run(quiet(&tar).arg("-xzf").arg(&archive).arg("-C").arg(half))
            })?;
        }
        let site = self.site(root);
        if !site.is_dir() {
            whole(&site, |half| {
                self.packs
                    .iter()
                    .try_for_each(|pack| match self.python(root) {
                        Some(python) => run(quiet(python)
                            .args(["-I", "-m", "zipfile", "-e"])
                            .arg(place(root, pack))
                            .arg(half)),
                        None => inflate(&place(root, pack), &half.join(library_name(self.engine))),
                    })
            })?;
        }
        Ok(())
    }

    /// Deletes what only this model needs, not what one of the `others` that is loaded shares with it.
    pub fn remove(&self, root: &Path, others: &[Plan]) -> Result<(), String> {
        let used: Vec<&Plan> = others.iter().filter(|p| p.installed(root)).collect();
        for file in self.files.values() {
            let shared = |p: &&Plan| p.files.values().any(|f| f.path == file.path);
            if !used.iter().any(shared) {
                download::delete(root, file);
            }
        }
        for file in self.packs.iter().chain(self.python) {
            download::delete(root, file);
        }
        let site = self.site(root);
        if !used.iter().any(|p| p.site(root) == site) {
            let _ = fs::remove_dir_all(site);
        }
        if used.is_empty() {
            let _ = fs::remove_dir_all(root.join("runtime"));
        }
        Ok(())
    }
}

#[cfg(all(test, unix))]
mod tests {
    use super::download::tests::{file, server, Folder};
    use super::*;
    use std::collections::BTreeMap;
    use std::io::Read;
    use std::os::unix::fs::PermissionsExt;

    /// An archive like the real one, whose "Python" copies the wheel it is told to unpack into the folder.
    fn python(root: &Path) -> Vec<u8> {
        let bin = root.join("made/python/bin");
        fs::create_dir_all(&bin).unwrap();
        fs::write(bin.join("python3"), "#!/bin/sh\ncp \"$5\" \"$6/\"\n").unwrap();
        fs::set_permissions(bin.join("python3"), fs::Permissions::from_mode(0o755)).unwrap();
        let archive = root.join("made.tar.gz");
        run(Command::new("tar")
            .arg("-czf")
            .arg(&archive)
            .arg("-C")
            .arg(root.join("made"))
            .arg("python"))
        .unwrap();
        fs::read(archive).unwrap()
    }

    fn served(path: &str, body: Vec<u8>) -> File {
        let (base, _) = server(body.clone(), vec![], true);
        file(format!("{base}/file"), path, &body)
    }

    #[test]
    fn a_model_is_loaded_unpacked_shared_and_deleted() {
        let folder = Folder::new("install");
        let root = &folder.0.join("ai");
        let interpreter = served("packs/python.tar.gz", python(&folder.0));
        let packs = [served("packs/engine.whl", vec![5; 4000])];
        let shared = served("model/text.bin", vec![1; 9000]);
        let of = |own: File| {
            BTreeMap::from([
                ("own".to_string(), own),
                ("text".to_string(), shared.clone()),
            ])
        };
        let (first, second) = (
            of(served("model/a.bin", vec![2; 7000])),
            of(served("model/b.bin", vec![3; 6000])),
        );
        let plan = |files| Plan {
            engine: "test",
            python: Some(&interpreter),
            packs: &packs,
            files,
            ram: 0,
            room: 0,
        };
        let (first, second) = (plan(&first), plan(&second));
        let go = AtomicBool::new(false);

        assert_eq!(first.missing(root), first.size());
        assert_eq!(
            first.install(root, 1000, &go, &|_, _, _| {}),
            Err("space".into())
        );
        let heard = std::sync::Mutex::new(Vec::new());
        first
            .install(root, u64::MAX, &go, &|done, total, unpacking| {
                heard.lock().unwrap().push((done, total, unpacking))
            })
            .unwrap();
        let heard = heard.into_inner().unwrap();
        assert_eq!(heard.last(), Some(&(first.size(), first.size(), true)));
        assert!(heard.windows(2).all(|pair| pair[0].0 <= pair[1].0));
        assert!(first.installed(root) && first.missing(root) == 0);
        assert!(first.site(root).join("engine.whl").is_file());
        assert!(!place(root, &packs[0]).exists());

        assert_eq!(second.missing(root), 6000);
        second.install(root, u64::MAX, &go, &|_, _, _| {}).unwrap();
        let written =
            place(root, first.files.get("own").unwrap()).with_extension("bin.vocals.onnx");
        fs::write(&written, [0; 10]).unwrap();
        first.remove(root, &[second]).unwrap();
        assert!(!written.exists());
        assert!(second.installed(root) && !first.installed(root));
        assert_eq!(first.missing(root), 7000);
        second.remove(root, &[first]).unwrap();
        assert!(!root.join("runtime").exists());
        assert_eq!(second.missing(root), second.size());
    }

    #[test]
    fn the_phone_loads_a_part_of_a_package_and_unpacks_the_library() {
        let folder = Folder::new("library");
        let root = &folder.0;
        let library: Vec<u8> = (0..200_000u32).map(|n| (n / 7) as u8).collect();
        let mut packed = Vec::new();
        flate2::read::DeflateEncoder::new(&library[..], flate2::Compression::fast())
            .read_to_end(&mut packed)
            .unwrap();
        let package = [&[1; 300][..], &packed, &[2; 500]].concat();
        let (base, asked) = server(package, vec![], true);
        let pack = File {
            offset: 300,
            ..file(format!("{base}/file"), "packs/library.deflate", &packed)
        };
        let files = BTreeMap::new();
        let plan = Plan {
            engine: "test",
            python: None,
            packs: std::slice::from_ref(&pack),
            files: &files,
            ram: 0,
            room: 0,
        };
        let go = AtomicBool::new(false);
        plan.install(root, u64::MAX, &go, &|_, _, _| {}).unwrap();
        let unpacked = plan.site(root).join(library_name(plan.engine));
        assert!(plan.installed(root) && !place(root, &pack).exists());
        assert_eq!(fs::read(&unpacked).unwrap(), library);
        assert!(fs::metadata(&unpacked).unwrap().permissions().readonly());
        assert_eq!(asked.lock().unwrap().len(), 1);
        plan.remove(root, &[]).unwrap();
        assert!(!root.join("runtime").exists());
    }

    #[test]
    fn a_broken_archive_leaves_nothing_unpacked() {
        let folder = Folder::new("broken");
        let interpreter = served("packs/python.tar.gz", vec![9; 500]);
        let files = BTreeMap::new();
        let plan = Plan {
            engine: "test",
            python: Some(&interpreter),
            packs: &[],
            files: &files,
            ram: 0,
            room: 0,
        };
        let result = plan.install(&folder.0, u64::MAX, &AtomicBool::new(false), &|_, _, _| {});
        assert_eq!(result, Err("unpack".into()));
        assert!(!plan.installed(&folder.0));
    }
}
