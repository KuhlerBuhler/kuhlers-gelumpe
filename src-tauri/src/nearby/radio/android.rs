//! Android, through NearbyPlugin.kt. The plugin hands over one end of a socket pair for every channel.

use std::net::Shutdown;
use std::os::fd::FromRawFd;
use std::os::unix::net::UnixStream;
use std::path::Path;
use std::sync::atomic::{AtomicBool, Ordering};
use std::sync::{Arc, OnceLock};
use std::thread;

use serde::{de::DeserializeOwned, Deserialize, Serialize};
use tauri::plugin::{Builder, PluginHandle, TauriPlugin};
use tauri::Wry;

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

#[derive(Deserialize)]
struct Channel {
    fd: i32,
}

impl Channel {
    fn link(self) -> std::io::Result<Link> {
        // SAFETY: the plugin has detached this descriptor and hands it over exactly once.
        let stream = unsafe { UnixStream::from_raw_fd(self.fd) };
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
        let flag = open.clone();
        thread::spawn(move || {
            while let Ok(channel) = call::<Channel>("accept", ()) {
                if let Ok(link) = channel.link() {
                    on_link(link);
                }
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
