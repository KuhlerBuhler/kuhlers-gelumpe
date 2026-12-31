//! What this computer has: system, chip, memory, graphics card and free space. The page recommends a model by it
//! (src/ai-fit.mjs).

use std::path::Path;
use std::sync::OnceLock;

use serde::Serialize;

use super::runtime::quiet;

#[derive(Clone, Debug, Default, PartialEq, Serialize)]
pub struct Hardware {
    /// The key of data/ai-models.json, such as "macos-aarch64".
    pub platform: &'static str,
    /// The system as the user knows it, such as "macOS 27.0".
    pub system: String,
    /// The first number of the macOS version; 0 elsewhere.
    #[serde(skip)]
    pub major: u32,
    pub chip: String,
    pub cores: usize,
    pub memory: u64,
    pub graphics: Option<Graphics>,
}

#[derive(Clone, Debug, PartialEq, Serialize)]
pub struct Graphics {
    pub name: String,
    /// Its own memory in bytes; None when it uses the computer's.
    pub memory: Option<u64>,
}

const PLATFORM: &str = if cfg!(all(target_os = "macos", target_arch = "aarch64")) {
    "macos-aarch64"
} else if cfg!(all(target_os = "macos", target_arch = "x86_64")) {
    "macos-x86_64"
} else if cfg!(all(target_os = "windows", target_arch = "x86_64")) {
    "windows-x86_64"
} else if cfg!(all(target_os = "linux", target_arch = "x86_64")) {
    "linux-x86_64"
} else if cfg!(all(target_os = "android", target_arch = "aarch64")) {
    "android-aarch64"
} else {
    "other"
};

/// Read once: nothing of it changes while the app runs, and some systems take a second to answer.
pub fn read() -> Hardware {
    static READ: OnceLock<Hardware> = OnceLock::new();
    READ.get_or_init(|| Hardware {
        platform: PLATFORM,
        cores: std::thread::available_parallelism().map_or(1, |n| n.get()),
        ..system()
    })
    .clone()
}

/// What a program prints; empty when it is not there.
fn output(program: &str, args: &[&str]) -> String {
    quiet(program)
        .args(args)
        .output()
        .map(|o| String::from_utf8_lossy(&o.stdout).trim().to_string())
        .unwrap_or_default()
}

#[cfg(target_os = "macos")]
fn system() -> Hardware {
    let version = output("/usr/bin/sw_vers", &["-productVersion"]);
    let of = |name| output("/usr/sbin/sysctl", &["-n", name]);
    let chip = of("machdep.cpu.brand_string");
    let graphics = if cfg!(target_arch = "aarch64") {
        Some(Graphics {
            name: chip.clone(),
            memory: None,
        })
    } else {
        mac_graphics(&output(
            "/usr/sbin/system_profiler",
            &["SPDisplaysDataType", "-json"],
        ))
    };
    Hardware {
        major: version
            .split('.')
            .next()
            .and_then(|n| n.parse().ok())
            .unwrap_or(0),
        system: format!("macOS {version}"),
        memory: of("hw.memsize").parse().unwrap_or(0),
        chip,
        graphics,
        ..Hardware::default()
    }
}

/// The strongest card of `system_profiler SPDisplaysDataType -json`; its memory reads like "4 GB".
#[cfg(any(target_os = "macos", test))]
fn mac_graphics(json: &str) -> Option<Graphics> {
    let read: serde_json::Value = serde_json::from_str(json).ok()?;
    let cards = read["SPDisplaysDataType"].as_array()?.iter();
    let memory = |card: &serde_json::Value| {
        let (amount, unit) = card["spdisplays_vram"].as_str()?.split_once(' ')?;
        let unit = if unit == "GB" { 1 << 30 } else { 1 << 20 };
        Some(amount.parse::<u64>().ok()? * unit)
    };
    cards
        .filter_map(|card| {
            Some(Graphics {
                name: card["sppci_model"].as_str()?.into(),
                memory: memory(card),
            })
        })
        .max_by_key(|card| card.memory)
}

#[cfg(target_os = "linux")]
fn system() -> Hardware {
    let read = |path| std::fs::read_to_string(path).unwrap_or_default();
    let nvidia = nvidia_graphics(&output(
        "nvidia-smi",
        &[
            "--query-gpu=name,memory.total",
            "--format=csv,noheader,nounits",
        ],
    ));
    Hardware {
        system: field(&read("/etc/os-release"), "PRETTY_NAME", '=')
            .unwrap_or("Linux")
            .trim_matches('"')
            .into(),
        chip: field(&read("/proc/cpuinfo"), "model name", ':')
            .unwrap_or_default()
            .into(),
        memory: memory(),
        graphics: nvidia.or_else(|| pci_graphics(&output("lspci", &[]))),
        ..Hardware::default()
    }
}

#[cfg(target_os = "android")]
fn system() -> Hardware {
    let of = |name| output("getprop", &[name]);
    let named = [of("ro.soc.manufacturer"), of("ro.soc.model")];
    let chip = named.join(" ").trim().to_string();
    Hardware {
        system: format!("Android {}", of("ro.build.version.release")),
        // Named since Android 12.
        chip: if chip.is_empty() {
            of("ro.hardware")
        } else {
            chip
        },
        memory: memory(),
        ..Hardware::default()
    }
}

/// MemTotal of /proc/meminfo in bytes.
#[cfg(any(target_os = "linux", target_os = "android"))]
fn memory() -> u64 {
    let text = std::fs::read_to_string("/proc/meminfo").unwrap_or_default();
    field(&text, "MemTotal", ':')
        .and_then(|v| v.split(' ').next()?.parse::<u64>().ok())
        .unwrap_or(0)
        * 1024
}

/// The value of the first line that starts with `name`.
#[cfg(any(target_os = "linux", target_os = "android", test))]
fn field<'a>(text: &'a str, name: &str, sign: char) -> Option<&'a str> {
    text.lines().find_map(|line| {
        let (key, value) = line.split_once(sign)?;
        (key.trim() == name).then_some(value.trim())
    })
}

/// "NVIDIA GeForce RTX 3060, 12288" from nvidia-smi.
#[cfg(any(target_os = "linux", target_os = "windows", test))]
fn nvidia_graphics(text: &str) -> Option<Graphics> {
    let (name, memory) = text.lines().next()?.rsplit_once(',')?;
    Some(Graphics {
        name: name.trim().into(),
        memory: Some(memory.trim().parse::<u64>().ok()? << 20),
    })
}

#[cfg(any(target_os = "linux", test))]
fn pci_graphics(text: &str) -> Option<Graphics> {
    let line = text
        .lines()
        .find(|l| l.contains("VGA") || l.contains("3D controller"))?;
    Some(Graphics {
        name: line.split(": ").nth(1)?.into(),
        memory: None,
    })
}

#[cfg(target_os = "windows")]
fn system() -> Hardware {
    // The card's own entry in the registry: Win32_VideoController ends at 4 GB.
    const ASK: &str = "[Console]::OutputEncoding=[Text.Encoding]::UTF8;\
        $s=Get-CimInstance Win32_OperatingSystem;$c=Get-CimInstance Win32_Processor|Select-Object -First 1;\
        $m=(Get-CimInstance Win32_ComputerSystem).TotalPhysicalMemory;\
        $g=Get-ItemProperty 'HKLM:\\SYSTEM\\CurrentControlSet\\Control\\Class\\{4d36e968-e325-11ce-bfc1-08002be10318}\\0*' -ErrorAction SilentlyContinue|\
        Where-Object {$_.DriverDesc}|Sort-Object {[uint64]$_.'HardwareInformation.qwMemorySize'} -Descending|Select-Object -First 1;\
        @{system=$s.Caption;chip=$c.Name;memory=[uint64]$m;card=$g.DriverDesc;cardMemory=[uint64]$g.'HardwareInformation.qwMemorySize'}|ConvertTo-Json -Compress";
    let mut hardware = windows_answer(&output(
        "powershell.exe",
        &["-NoProfile", "-NonInteractive", "-Command", ASK],
    ));
    let nvidia = nvidia_graphics(&output(
        "nvidia-smi",
        &[
            "--query-gpu=name,memory.total",
            "--format=csv,noheader,nounits",
        ],
    ));
    hardware.graphics = nvidia.or(hardware.graphics);
    hardware
}

#[cfg(any(target_os = "windows", test))]
fn windows_answer(json: &str) -> Hardware {
    let read: serde_json::Value = serde_json::from_str(json).unwrap_or_default();
    let text = |name: &str| read[name].as_str().unwrap_or_default().trim().to_string();
    let system = text("system");
    Hardware {
        system: system.strip_prefix("Microsoft ").unwrap_or(&system).into(),
        chip: text("chip"),
        memory: read["memory"].as_u64().unwrap_or(0),
        graphics: read["card"].as_str().map(|name| Graphics {
            name: name.into(),
            memory: read["cardMemory"].as_u64().filter(|bytes| *bytes > 0),
        }),
        ..Hardware::default()
    }
}

/// The free bytes of the disk `path` lies on; 0 when the system does not say.
#[cfg(unix)]
pub fn free_space(path: &Path) -> u64 {
    use std::os::unix::ffi::OsStrExt;
    let Ok(path) = std::ffi::CString::new(path.as_os_str().as_bytes()) else {
        return 0;
    };
    // SAFETY: the path ends with a zero byte, and the call fills the structure it is given.
    unsafe {
        let mut stat: libc::statvfs = std::mem::zeroed();
        if libc::statvfs(path.as_ptr(), &mut stat) != 0 {
            return 0;
        }
        #[allow(clippy::unnecessary_cast)]
        let (blocks, size) = (stat.f_bavail as u64, stat.f_frsize as u64);
        blocks * size
    }
}

#[cfg(windows)]
pub fn free_space(path: &Path) -> u64 {
    use std::os::windows::ffi::OsStrExt;
    #[link(name = "kernel32")]
    extern "system" {
        fn GetDiskFreeSpaceExW(
            directory: *const u16,
            available: *mut u64,
            total: *mut u64,
            free: *mut u64,
        ) -> i32;
    }
    let path: Vec<u16> = path.as_os_str().encode_wide().chain([0]).collect();
    let mut available = 0;
    // SAFETY: the path ends with a zero, the two results nobody wants may be null.
    let answered = unsafe {
        GetDiskFreeSpaceExW(
            path.as_ptr(),
            &mut available,
            std::ptr::null_mut(),
            std::ptr::null_mut(),
        )
    };
    match answered {
        0 => 0,
        _ => available,
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn this_computer_answers() {
        let hardware = read();
        assert!(hardware.cores > 0);
        assert!(hardware.memory > 1 << 30, "{hardware:?}");
        assert!(!hardware.system.is_empty() && !hardware.chip.is_empty());
        assert!(free_space(&std::env::temp_dir()) > 0);
    }

    #[test]
    fn windows_tells_system_memory_and_card() {
        let read = windows_answer(
            r#"{"chip":"AMD Ryzen 5 5600X 6-Core Processor   ","memory":34276900864,"card":"NVIDIA GeForce RTX 3060","system":"Microsoft Windows 11 Pro","cardMemory":12884901888}"#,
        );
        assert_eq!(read.system, "Windows 11 Pro");
        assert_eq!(read.chip, "AMD Ryzen 5 5600X 6-Core Processor");
        assert_eq!(read.graphics.unwrap().memory, Some(12 << 30));
        assert_eq!(windows_answer("").memory, 0);
        let none = windows_answer(r#"{"card":null,"cardMemory":0}"#);
        assert_eq!(none.graphics, None);
    }

    #[test]
    fn linux_and_intel_macs_name_their_card() {
        assert_eq!(
            nvidia_graphics("NVIDIA GeForce RTX 3060, 12288\n"),
            Some(Graphics {
                name: "NVIDIA GeForce RTX 3060".into(),
                memory: Some(12 << 30)
            })
        );
        assert_eq!(nvidia_graphics(""), None);
        let pci = "00:00.0 Host bridge: Intel\n00:02.0 VGA compatible controller: Intel Corporation UHD Graphics 620 (rev 07)";
        assert_eq!(
            pci_graphics(pci).unwrap().name,
            "Intel Corporation UHD Graphics 620 (rev 07)"
        );
        assert_eq!(
            field("MemTotal:       16303428 kB\n", "MemTotal", ':'),
            Some("16303428 kB")
        );
        let mac = r#"{"SPDisplaysDataType":[{"sppci_model":"Intel UHD Graphics 630","spdisplays_vram_shared":"1536 MB"},{"sppci_model":"AMD Radeon Pro 5300M","spdisplays_vram":"4 GB"}]}"#;
        assert_eq!(
            mac_graphics(mac),
            Some(Graphics {
                name: "AMD Radeon Pro 5300M".into(),
                memory: Some(4 << 30)
            })
        );
    }
}
