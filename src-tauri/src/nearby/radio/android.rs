//! Android, through NearbyPlugin.kt. The plugin hands over one end of a socket pair for every channel; for a line of GATT values
//! each packet of the pair is one value.

use std::io::{self, Read, Write};
use std::net::Shutdown;
use std::os::fd::FromRawFd;
use std::os::unix::net::UnixStream;
use std::path::Path;
use std::sync::atomic::{AtomicBool, Ordering};
use std::sync::{Arc, OnceLock};
use std::thread;
use std::time::Duration;

use serde::{de::DeserializeOwned, Deserialize, Serialize};
use tauri::plugin::{Builder, PluginHandle, TauriPlugin};
use tauri::Wry;

use super::gatt::{self, Inlet, Post};
use super::{Found, OnLink, Trouble};
use crate::nearby::inbox::clean_label;
use crate::nearby::secure::Link;

static PLUGIN: OnceLock<PluginHandle<Wry>> = OnceLock::new();

pub fn init() -> TauriPlugin<Wry> {
    Builder::<Wry>::new("nearby")
        .setup(|_, api| {
            let handle = api.register_android_plugin("de.kbproductions.gelumpe", "NearbyPlugin")?;
            let _ = PLUGIN.set(handle);
            Ok(())
        })
        .build()
}

fn call<T: DeserializeOwned>(command: &str, args: impl Serialize) -> Result<T, Trouble> {
    let plugin = PLUGIN.get().ok_or(Trouble::Off)?;
    plugin.run_mobile_plugin(command, args).map_err(|e| {
        use tauri::plugin::mobile::PluginInvokeError::InvokeRejected;
        let word = match e {
            InvokeRejected(e) => e.message.unwrap_or_default(),
            other => other.to_string(),
        };
        match word.as_str() {
            "off" | "missing" => Trouble::Off,
            "gone" => Trouble::Gone,
            _ => Trouble::Other(word),
        }
    })
}

type Nothing = serde_json::Value;

const ANSWER: Duration = Duration::from_secs(10);
const LARGEST_VALUE: usize = 512;

#[derive(Deserialize)]
struct Channel {
    fd: i32,
    /// This side has opened a line of values that hold so many bytes.
    room: Option<usize>,
    /// The other side has opened a line of values.
    #[serde(default)]
    values: bool,
}

/// This side's end of the pair. The plugin hangs up when it is shut.
struct Values(UnixStream);

impl Drop for Values {
    fn drop(&mut self) {
        let _ = self.0.shutdown(Shutdown::Both);
    }
}

impl Values {
    fn post(self) -> Post {
        Box::new(move |packet| match (&self.0).write(packet)? {
            n if n == packet.len() => Ok(()),
            _ => Err(io::ErrorKind::WriteZero.into()),
        })
    }
}

fn next_value(stream: &mut UnixStream) -> Option<Vec<u8>> {
    let mut value = vec![0; LARGEST_VALUE];
    let n = stream.read(&mut value).ok().filter(|n| *n > 0)?;
    value.truncate(n);
    Some(value)
}

fn feed(inlet: &Inlet, mut stream: UnixStream) {
    while let Some(value) = next_value(&mut stream) {
        inlet.feed(&value);
    }
    inlet.end();
}

impl Channel {
    fn stream(&self) -> UnixStream {
        // SAFETY: the plugin has detached this descriptor and hands it over exactly once; every channel calls this once.
        unsafe { UnixStream::from_raw_fd(self.fd) }
    }

    /// Hands the link of a channel somebody has opened to `on_link`.
    fn arrive(self, on_link: &Arc<OnLink>) -> io::Result<()> {
        if !self.values {
            on_link(self.link()?);
            return Ok(());
        }
        let mut stream = self.stream();
        let values = Values(stream.try_clone()?);
        let on_link = on_link.clone();
        thread::spawn(move || {
            let inlet = Inlet::default();
            let Some(first) = next_value(&mut stream) else {
                return;
            };
            if let Ok(link) = gatt::answer(&inlet, &first, values.post()) {
                on_link(link);
                feed(&inlet, stream);
            }
        });
        Ok(())
    }

    fn link(self) -> io::Result<Link> {
        let stream = self.stream();
        if let Some(room) = self.room {
            let (inlet, values) = (Inlet::default(), Values(stream.try_clone()?));
            let into = inlet.clone();
            thread::spawn(move || feed(&into, stream));
            return gatt::call(&inlet, room, values.post(), ANSWER);
        }
        let handle = stream.try_clone()?;
        Ok(Link {
            reader: Box::new(stream.try_clone()?),
            writer: Box::new(stream),
            close: Arc::new(move || {
                let _ = handle.shutdown(Shutdown::Both);
            }),
        })
    }
}

/// Looks for other apps as long as it lives.
pub struct Look;

impl Look {
    pub fn start() -> Result<Self, Trouble> {
        call::<Nothing>("ready", ())?;
        call::<Nothing>("look", ())?;
        Ok(Self)
    }

    pub fn seen(&self) -> Vec<Found> {
        #[derive(Deserialize)]
        struct Seen {
            devices: Vec<Found>,
        }
        let seen = call::<Seen>("seen", ()).map(|s| s.devices);
        let clean = |f: Found| Found {
            name: clean_label(&f.name),
            ..f
        };
        seen.unwrap_or_default().into_iter().map(clean).collect()
    }

    pub fn dial(&self, id: &str) -> Result<Link, Trouble> {
        #[derive(Serialize)]
        struct Dial<'a> {
            id: &'a str,
        }
        let channel = call::<Channel>("dial", Dial { id })?;
        channel.link().map_err(|e| Trouble::Other(e.to_string()))
    }
}

impl Drop for Look {
    fn drop(&mut self) {
        let _ = call::<Nothing>("unlook", ());
    }
}

/// Lets other apps find and connect to this one as long as it lives.
pub struct Door(Arc<AtomicBool>);

impl Door {
    /// The phone advertises its own name: Android has no way to give another one.
    pub fn open(_name: &str, on_link: OnLink) -> Result<Self, Trouble> {
        call::<Nothing>("ready", ())?;
        call::<Nothing>("open", ())?;
        let open = Arc::new(AtomicBool::new(true));
        let (flag, on_link) = (open.clone(), Arc::new(on_link));
        thread::spawn(move || {
            while let Ok(channel) = call::<Channel>("accept", ()) {
                let _ = channel.arrive(&on_link);
            }
            flag.store(false, Ordering::SeqCst);
        });
        Ok(Self(open))
    }

    /// False once Bluetooth was switched off.
    pub fn is_open(&self) -> bool {
        self.0.load(Ordering::SeqCst)
    }
}

impl Drop for Door {
    fn drop(&mut self) {
        let _ = call::<Nothing>("shut", ());
    }
}

pub fn device_name() -> Option<String> {
    #[derive(Deserialize)]
    struct Named {
        name: String,
    }
    call::<Named>("name", ()).ok().map(|n| n.name)
}

/// Moves a received file into the phone's Downloads and tells the name it has there.
pub fn keep(path: &Path, name: &str) -> Result<String, Trouble> {
    #[derive(Serialize)]
    struct Keep<'a> {
        path: &'a Path,
        name: &'a str,
    }
    #[derive(Deserialize)]
    struct Kept {
        name: String,
    }
    call::<Kept>("keep", Keep { path, name }).map(|k| k.name)
}
