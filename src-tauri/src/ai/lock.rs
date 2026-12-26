//! data/ai-models.json, written by tools/ai/lock.mjs: every file this app may load for the two AI pages.

use std::collections::BTreeMap;
use std::sync::OnceLock;

use serde::Deserialize;

#[derive(Deserialize, Clone, Debug)]
pub struct File {
    /// Its place below `ai/files`.
    pub path: String,
    pub url: String,
    /// Where it begins in what the address serves: a phone needs one of the libraries in the package of ONNX Runtime.
    #[serde(default)]
    pub offset: u64,
    pub size: u64,
    pub sha256: String,
}

#[derive(Deserialize)]
pub struct Pack {
    /// The oldest macOS its packages run on.
    #[serde(default, rename = "minOs")]
    pub min_os: u32,
    pub files: Vec<File>,
}

#[derive(Deserialize)]
pub struct Variant {
    pub engine: String,
    /// Memory in GB, where it differs from the model's.
    pub ram: Option<u64>,
    /// Bytes of storage for what the engine makes from the files at the first run.
    #[serde(default)]
    pub room: u64,
    pub files: BTreeMap<String, File>,
}

#[derive(Deserialize)]
pub struct Model {
    pub id: String,
    pub tool: String,
    #[serde(default)]
    pub stems: Vec<String>,
    pub ram: u64,
    pub variants: Vec<Variant>,
}

#[derive(Deserialize)]
pub struct Lock {
    pub python: BTreeMap<String, File>,
    pub engines: BTreeMap<String, BTreeMap<String, Pack>>,
    pub models: Vec<Model>,
}

pub fn lock() -> &'static Lock {
    static LOCK: OnceLock<Lock> = OnceLock::new();
    LOCK.get_or_init(|| {
        serde_json::from_str(include_str!("../../../data/ai-models.json"))
            .expect("data/ai-models.json")
    })
}

impl Lock {
    pub fn model(&self, id: &str) -> Option<&Model> {
        self.models.iter().find(|m| m.id == id)
    }
}

impl Model {
    /// What the first engine that runs on this computer needs; None when there is none.
    pub fn plan(&'static self, platform: &str, major: u32) -> Option<Plan<'static>> {
        let lock = lock();
        let python = lock.python.get(platform);
        self.variants.iter().find_map(|variant| {
            let pack = lock.engines.get(&variant.engine)?.get(platform)?;
            (pack.min_os <= major || !platform.starts_with("macos")).then(|| Plan {
                engine: &variant.engine,
                python,
                packs: &pack.files,
                files: &variant.files,
                ram: variant.ram.unwrap_or(self.ram),
                room: variant.room,
            })
        })
    }
}

/// Everything one model needs on one computer.
#[derive(Clone, Copy)]
pub struct Plan<'a> {
    pub engine: &'a str,
    /// None on the phone, where the app itself runs the networks (splitter.rs).
    pub python: Option<&'a File>,
    pub packs: &'a [File],
    pub files: &'a BTreeMap<String, File>,
    pub ram: u64,
    pub room: u64,
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn every_file_has_a_fixed_hash_and_a_plain_place() {
        let lock = lock();
        let packs = lock.engines.values().flat_map(|e| e.values());
        let files = lock
            .python
            .values()
            .chain(packs.flat_map(|p| &p.files))
            .chain(
                lock.models
                    .iter()
                    .flat_map(|m| m.variants.iter().flat_map(|v| v.files.values())),
            );
        for file in files {
            assert_eq!(file.sha256.len(), 64, "{}", file.path);
            assert!(file.url.starts_with("https://"), "{}", file.url);
            assert!(file.size > 0);
            assert!(
                !file.path.contains("..") && !file.path.starts_with('/'),
                "{}",
                file.path
            );
        }
    }

    #[test]
    fn each_system_gets_the_engine_that_runs_there() {
        let engine = |id: &str, platform: &str, major: u32| {
            lock()
                .model(id)
                .unwrap()
                .plan(platform, major)
                .map(|plan| plan.engine)
        };
        assert_eq!(engine("sound-sfx", "macos-aarch64", 15), Some("mlx"));
        assert_eq!(engine("sound-sfx", "macos-aarch64", 13), Some("litert"));
        assert_eq!(engine("sound-sfx", "windows-x86_64", 0), Some("litert"));
        assert_eq!(engine("sound-sfx", "macos-x86_64", 15), None);
        assert_eq!(engine("stems-4", "macos-x86_64", 13), Some("onnx"));
        assert_eq!(engine("stems-4", "macos-aarch64", 12), None);
        assert_eq!(engine("stems-4", "linux-x86_64", 0), Some("onnx"));
        assert_eq!(engine("stems-4", "linux-aarch64", 0), None);
        assert_eq!(engine("stems-4", "android-aarch64", 0), Some("onnx"));
        assert_eq!(
            engine("sound-sfx", "android-aarch64", 0),
            Some("litert-app")
        );
        assert_eq!(engine("sound-music", "android-aarch64", 0), None);
    }
}
