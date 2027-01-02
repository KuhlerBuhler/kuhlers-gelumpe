//! One job at a time: the song or the description goes to tools/ai/worker.py (on the phone to splitter.rs), its messages come back as lines of JSON,
//! and what it made moves to `results/<tool>/<id>/` together with an info.json for the page.

use std::fs::{self, OpenOptions};
use std::io::{BufRead, BufReader, Read, Write};
use std::path::{Path, PathBuf};
#[cfg(desktop)]
use std::process::Stdio;
use std::time::{SystemTime, UNIX_EPOCH};

use serde::{Deserialize, Serialize};
use serde_json::{json, Map, Value};

use super::download::place;
use super::hardware::Hardware;
use super::lock::{Model, Plan};
#[cfg(desktop)]
use super::runtime::quiet;

/// What runs a job: Python on a computer, the app itself on the phone.
#[cfg(target_os = "android")]
pub use super::splitter::Worker as Child;
#[cfg(desktop)]
pub use std::process::Child;

/// The worker's files, part of the app.
#[cfg(desktop)]
const WORKER: [(&str, &str); 5] = [
    ("worker.py", include_str!("../../../tools/ai/worker.py")),
    ("splitter.py", include_str!("../../../tools/ai/splitter.py")),
    (
        "generator.py",
        include_str!("../../../tools/ai/generator.py"),
    ),
    (
        "onnx_file.py",
        include_str!("../../../tools/ai/onnx_file.py"),
    ),
    (
        "tf_checkpoint.py",
        include_str!("../../../tools/ai/tf_checkpoint.py"),
    ),
];
/// Ten minutes of 16 bit stereo at 44100 Hz, and a little.
const SONG_LIMIT: u64 = 44_100 * 4 * 605;
const PROMPT_LIMIT: usize = 600;
const LONGEST: f64 = 30.0;

/// What the page asks for.
#[derive(Deserialize)]
#[serde(rename_all = "camelCase")]
pub struct Order {
    pub model: String,
    /// The song's name, or the description of the sample.
    pub title: String,
    /// Seconds of the sample to make.
    #[serde(default)]
    pub seconds: f64,
    #[serde(default)]
    pub seed: u32,
    /// What the page wants to read again with the result, such as the song's tempo.
    #[serde(default)]
    pub notes: Map<String, Value>,
}

/// The running job, or the last one until the page has taken it away.
#[derive(Clone, Serialize)]
pub struct Job {
    pub tool: &'static str,
    pub model: String,
    pub title: String,
    pub progress: f64,
    /// When it began, in milliseconds since 1970.
    pub started: u64,
    pub error: Option<String>,
    /// The id of what it made.
    pub result: Option<String>,
    #[serde(skip)]
    pub stopped: bool,
}

fn now() -> u64 {
    SystemTime::now()
        .duration_since(UNIX_EPOCH)
        .map_or(0, |d| d.as_millis() as u64)
}

impl Job {
    pub fn new(model: &'static Model, order: &Order) -> Self {
        Self {
            tool: &model.tool,
            model: order.model.clone(),
            title: order.title.clone(),
            progress: 0.0,
            started: now(),
            error: None,
            result: None,
            stopped: false,
        }
    }

    pub fn running(&self) -> bool {
        self.error.is_none() && self.result.is_none()
    }
}

fn work(root: &Path) -> PathBuf {
    root.join("work")
}

fn failed<T>(_: T) -> String {
    "failed".into()
}

/// Puts a piece of the song into the work folder.
pub fn song(root: &Path, first: bool, bytes: &[u8]) -> Result<(), String> {
    let folder = work(root);
    fs::create_dir_all(&folder).map_err(|_| "write")?;
    let path = folder.join("song.pcm");
    let there = match first {
        true => 0,
        false => fs::metadata(&path).map_or(0, |m| m.len()),
    };
    if there + bytes.len() as u64 > SONG_LIMIT {
        return Err("long".into());
    }
    let mut out = OpenOptions::new()
        .create(true)
        .write(true)
        .append(!first)
        .truncate(first)
        .open(path)
        .map_err(|_| "write")?;
    out.write_all(bytes).map_err(|_| "write".into())
}

/// Starts the job; also returns what the result's info.json says about it.
pub fn spawn(
    root: &Path,
    model: &Model,
    plan: &Plan,
    hardware: &Hardware,
    order: &Order,
) -> Result<(Child, Map<String, Value>), String> {
    let folder = work(root);
    let out = folder.join("out");
    let _ = fs::remove_dir_all(&out);
    fs::create_dir_all(&out).map_err(|_| "write")?;
    let task = match model.tool.as_str() {
        "stems" => "split",
        _ => "generate",
    };
    let title: String = order.title.trim().chars().take(PROMPT_LIMIT).collect();
    if task == "generate" && (title.is_empty() || !(0.5..=LONGEST).contains(&order.seconds)) {
        return Err("failed".into());
    }
    let files: Map<String, Value> = plan
        .files
        .iter()
        .map(|(name, file)| (name.clone(), json!(place(root, file))))
        .collect();
    let task = json!({
        "task": task, "engine": plan.engine, "site": plan.site(root), "files": files, "stems": model.stems,
        "input": folder.join("song.pcm"), "out": out, "prompt": title, "seconds": order.seconds, "seed": order.seed,
        // The other half stays for the app and everything else on this computer.
        "threads": (hardware.cores / 2).max(1),
    });
    let child = begin(root, plan, task)?;
    let mut info = order.notes.clone();
    info.insert("title".into(), title.into());
    info.insert("model".into(), order.model.clone().into());
    if model.tool == "samples" {
        info.insert("seed".into(), order.seed.into());
    }
    Ok((child, info))
}

#[cfg(target_os = "android")]
fn begin(_: &Path, _: &Plan, task: Value) -> Result<Child, String> {
    Child::start(task).map_err(failed)
}

#[cfg(desktop)]
fn begin(root: &Path, plan: &Plan, task: Value) -> Result<Child, String> {
    let folder = work(root);
    fs::write(folder.join("job.json"), task.to_string()).map_err(|_| "write")?;
    let worker = root.join("worker");
    fs::create_dir_all(&worker).map_err(|_| "write")?;
    for (name, text) in WORKER {
        fs::write(worker.join(name), text).map_err(|_| "write")?;
    }
    let log = fs::File::create(folder.join("worker.log")).map_err(|_| "write")?;
    quiet(plan.python(root).ok_or("missing")?)
        .arg("-I")
        .arg(worker.join("worker.py"))
        .arg(folder.join("job.json"))
        .stdin(Stdio::null())
        .stdout(Stdio::piped())
        .stderr(log)
        .spawn()
        .map_err(failed)
}

/// Reads the worker's messages to the end: what it made, or the code of what went wrong.
pub fn follow(
    output: Option<impl Read>,
    progress: impl Fn(f64),
) -> Result<Map<String, Value>, String> {
    let mut answer = Err("failed".into());
    for line in output.into_iter().flat_map(|o| BufReader::new(o).lines()) {
        let Ok(message) = line
            .map_err(failed)
            .and_then(|l| serde_json::from_str::<Value>(&l).map_err(failed))
        else {
            continue;
        };
        if let Some(share) = message["progress"].as_f64() {
            progress(share);
        }
        if let Some(done) = message["done"].as_object() {
            answer = Ok(done.clone());
        }
        if let Some(code) = message["error"].as_str() {
            eprintln!("ai: {}", message["detail"].as_str().unwrap_or(code));
            answer = Err(code.into());
        }
    }
    answer
}

/// Moves the finished sounds to the results and returns their id.
pub fn keep(
    root: &Path,
    prepared: &Map<String, Value>,
    job: &Job,
    done: Map<String, Value>,
) -> Result<String, String> {
    let results = root.join("results").join(job.tool);
    fs::create_dir_all(&results).map_err(|_| "write")?;
    let ended = now();
    let id = ended.to_string();
    let out = work(root).join("out");
    let mut info = prepared.clone();
    info.extend(done);
    info.insert("id".into(), id.clone().into());
    info.insert("created".into(), ended.into());
    info.insert("took".into(), ended.saturating_sub(job.started).into());
    let bytes: u64 = fs::read_dir(&out)
        .map_err(failed)?
        .flatten()
        .filter_map(|e| e.metadata().ok())
        .map(|m| m.len())
        .sum();
    info.insert("bytes".into(), bytes.into());
    fs::write(out.join("info.json"), Value::Object(info).to_string()).map_err(|_| "write")?;
    fs::rename(&out, results.join(&id)).map_err(|_| "write")?;
    clear(root);
    Ok(id)
}

/// The song and half finished stems are large; the log stays for support.
pub fn clear(root: &Path) {
    let _ = fs::remove_file(work(root).join("song.pcm"));
    let _ = fs::remove_dir_all(work(root).join("out"));
}

fn shelf(root: &Path, tool: &str) -> Result<PathBuf, String> {
    match tool {
        "stems" | "samples" => Ok(root.join("results").join(tool)),
        _ => Err("missing".into()),
    }
}

/// The folder of a result; its id is only digits.
pub fn result(root: &Path, tool: &str, id: &str) -> Result<PathBuf, String> {
    let plain = !id.is_empty() && id.bytes().all(|b| b.is_ascii_digit());
    plain
        .then_some(shelf(root, tool)?.join(id))
        .filter(|path| path.is_dir())
        .ok_or_else(|| "missing".into())
}

/// The file name of a sound of a result, such as "vocals".
pub fn sound(name: &str) -> Result<String, String> {
    let plain = !name.is_empty() && name.bytes().all(|b| b.is_ascii_lowercase());
    plain
        .then(|| format!("{name}.wav"))
        .ok_or_else(|| "missing".into())
}

pub fn results(root: &Path, tool: &str) -> Result<Vec<Value>, String> {
    let folders = fs::read_dir(shelf(root, tool)?)
        .into_iter()
        .flatten()
        .flatten();
    let mut found: Vec<Value> = folders
        .filter_map(|folder| {
            let text = fs::read_to_string(folder.path().join("info.json")).ok()?;
            serde_json::from_str(&text).ok()
        })
        .collect();
    found.sort_by_key(|info| std::cmp::Reverse(info["created"].as_u64()));
    Ok(found)
}

#[cfg(test)]
mod tests {
    use super::super::download::tests::Folder;
    use super::super::lock::lock;
    use super::*;

    fn order(model: &str, title: &str, seconds: f64) -> Order {
        Order {
            model: model.into(),
            title: title.into(),
            seconds,
            seed: 7,
            notes: Map::new(),
        }
    }

    /// The whole way with the real files: loads the model, runs a job, lists the result, deletes the model.
    /// GELUMPE_AI_ROOT=<empty folder> GELUMPE_AI_MODEL=stems-2 GELUMPE_AI_SONG=<16 bit stereo, 44100 Hz, no header>
    /// cargo test --lib a_real_model -- --ignored --nocapture
    #[test]
    #[ignore = "loads a real model"]
    fn a_real_model_works() {
        let var = |name| std::env::var(name).unwrap_or_default();
        let root = &PathBuf::from(var("GELUMPE_AI_ROOT"));
        assert!(root.is_dir(), "GELUMPE_AI_ROOT names no folder");
        let hardware = super::super::hardware::read();
        eprintln!("{}", json!(hardware));
        let model = lock().model(&var("GELUMPE_AI_MODEL")).unwrap();
        let plan = model.plan(hardware.platform, hardware.major).unwrap();
        let free = super::super::hardware::free_space(root);
        let go = std::sync::atomic::AtomicBool::new(false);
        let began = now();
        plan.install(root, free, &go, &|_, _, _| {}).unwrap();
        eprintln!("loaded {} in {} ms", plan.size(), now() - began);
        assert!(plan.installed(root));
        if model.tool == "stems" {
            song(root, true, &fs::read(var("GELUMPE_AI_SONG")).unwrap()).unwrap();
        }
        let order = order(&model.id, "short metallic hit in an empty hall", 5.0);
        let job = Job::new(model, &order);
        let (mut child, prepared) = spawn(root, model, &plan, &hardware, &order).unwrap();
        let done = follow(child.stdout.take(), |_| {}).unwrap();
        child.wait().unwrap();
        keep(root, &prepared, &job, done).unwrap();
        eprintln!("{}", results(root, &model.tool).unwrap()[0]);
        plan.remove(root, &[]).unwrap();
        assert!(!plan.installed(root) && !root.join("runtime").exists());
    }

    #[test]
    fn the_song_comes_in_pieces_and_has_a_longest() {
        let folder = Folder::new("song");
        song(&folder.0, true, &[1; 100]).unwrap();
        song(&folder.0, false, &[2; 50]).unwrap();
        let path = work(&folder.0).join("song.pcm");
        assert_eq!(fs::metadata(&path).unwrap().len(), 150);
        song(&folder.0, true, &[3; 10]).unwrap();
        assert_eq!(fs::read(&path).unwrap(), [3; 10]);
        let file = OpenOptions::new().write(true).open(&path).unwrap();
        file.set_len(SONG_LIMIT).unwrap();
        assert_eq!(song(&folder.0, false, &[0; 4]), Err("long".into()));
    }

    #[test]
    fn the_messages_give_progress_and_the_answer() {
        let heard = std::cell::RefCell::new(Vec::new());
        let text = "{\"progress\": 0.5}\nsome library talks\n{\"done\": {\"seconds\": 5.0}}\n";
        let done = follow(Some(text.as_bytes()), |p| heard.borrow_mut().push(p)).unwrap();
        assert_eq!(done["seconds"], 5.0);
        assert_eq!(*heard.borrow(), [0.5]);
        let short = "{\"error\": \"memory\", \"detail\": \"x\"}\n";
        assert_eq!(follow(Some(short.as_bytes()), |_| {}), Err("memory".into()));
        assert_eq!(follow(Some(&b""[..]), |_| {}), Err("failed".into()));
    }

    #[test]
    fn a_finished_job_is_listed_read_and_deleted() {
        let folder = Folder::new("results");
        let root = &folder.0;
        let model = lock().model("sound-sfx").unwrap();
        let job = Job::new(model, &order("sound-sfx", "kick", 2.0));
        assert!(job.running());
        let out = work(root).join("out");
        fs::create_dir_all(&out).unwrap();
        fs::write(out.join("sound.wav"), [1; 44]).unwrap();
        let mut prepared = Map::new();
        prepared.insert("title".into(), "kick".into());
        let mut done = Map::new();
        done.insert("seconds".into(), 2.0.into());
        let id = keep(root, &prepared, &job, done).unwrap();
        let listed = results(root, "samples").unwrap();
        assert_eq!(listed[0]["title"], "kick");
        assert_eq!(listed[0]["bytes"], 44);
        assert_eq!(listed[0]["id"], id.as_str());
        assert!(result(root, "samples", &id)
            .unwrap()
            .join(sound("sound").unwrap())
            .is_file());
        assert!(results(root, "stems").unwrap().is_empty());
        for (tool, id) in [
            ("samples", ".."),
            ("samples", ""),
            ("samples", "1"),
            ("..", "1"),
        ] {
            assert!(result(root, tool, id).is_err(), "{tool} {id}");
        }
        assert!(sound("../info").is_err() && sound("info.json").is_err());
    }
}
