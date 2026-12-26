//! Interface 1 of the Electribe: the sound on the bulk endpoint 0x82 and the question for its state. MIDI on interface 0 stays untouched.

use std::sync::atomic::{AtomicBool, Ordering::Relaxed};
use std::time::Duration;

use nusb::transfer::{Bulk, ControlIn, ControlType, In, Recipient};
#[cfg(not(target_os = "android"))]
use nusb::DeviceInfo;
use nusb::{Device, ErrorKind, Interface, MaybeFuture};

#[cfg(target_os = "android")]
pub use super::android::device;

#[cfg(not(target_os = "android"))]
const KORG: u16 = 0x0944;
/// The red and the blue Electribe 2.
#[cfg(not(target_os = "android"))]
const ELECTRIBES: [u16; 2] = [0x012E, 0x012D];
const INTERFACE: u8 = 1;
#[cfg(not(target_os = "android"))]
const VENDOR_CLASS: u8 = 0xFF;
const ENDPOINT: u8 = 0x82;
/// 11 ms of sound a transfer, 170 ms of them with the system: that long the thread may be late.
const TRANSFER: usize = 2048;
const TRANSFERS: usize = 16;
/// Two packets wait in the device from the last time somebody read.
const STALE: usize = 1024;

/// The device's state 2: a plugin or Korg's own sampling has the sound, the computer gets silence.
pub const BLOCKED: u8 = 2;

/// A click of the Electribe's metronome, which its sound over USB does not have (tools/patch/script_usb_sound.s, ul_click_hook).
#[derive(Clone, Copy, Debug, PartialEq)]
pub struct Click {
    /// So many frames behind the ones that came before it.
    pub ahead: i32,
    /// The first beat of a bar.
    pub first: bool,
}

const CLICK: usize = 8;

/// A transfer: its sound and the click behind it. Sound comes in full packets of `packet` bytes. A short one is a message and ends
/// the transfer; one this app does not know is left out, so a later firmware may send more kinds.
fn split(bytes: &[u8], packet: usize) -> (&[u8], Option<Click>) {
    let (sound, rest) = bytes.split_at(bytes.len() - bytes.len() % packet);
    let click = match *rest {
        [b'C', b'L', b'K', first, a, b, c, d] if rest.len() == CLICK => Some(Click {
            ahead: i32::from_le_bytes([a, b, c, d]),
            first: first != 0,
        }),
        _ => None,
    };
    (sound, click)
}

/// The answer to the vendor request 0x22 of interface 1 (tools/patch/script_usb_audio.s, ua_answer_sound).
#[derive(Clone, Copy, Debug, PartialEq)]
pub struct Answer {
    /// 0 nobody reads, 1 sound, 2 blocked, 3 the DSP has no tap, 4 the DSP does not answer.
    pub state: u8,
    /// How often the device came too late for the DSP's ring.
    pub late: u32,
    /// Frames it left out because nobody fetched them.
    pub lost: u32,
}

fn parse(bytes: &[u8]) -> Option<Answer> {
    if bytes.len() < 16 || bytes[0] != 1 {
        return None;
    }
    let word =
        |at: usize| u32::from_le_bytes([bytes[at], bytes[at + 1], bytes[at + 2], bytes[at + 3]]);
    Some(Answer {
        state: bytes[1],
        late: word(4),
        lost: word(8),
    })
}

#[cfg(not(target_os = "android"))]
fn electribe() -> Option<DeviceInfo> {
    nusb::list_devices()
        .wait()
        .ok()?
        .find(|d| d.vendor_id() == KORG && ELECTRIBES.contains(&d.product_id()))
}

#[cfg(not(target_os = "android"))]
fn has_sound(device: &DeviceInfo) -> bool {
    device
        .interfaces()
        .any(|i| i.interface_number() == INTERFACE && i.class() == VENDOR_CLASS)
}

/// Looks at what the system lists, opens nothing.
#[cfg(not(target_os = "android"))]
pub fn device() -> &'static str {
    match electribe() {
        None => "none",
        Some(d) if has_sound(&d) => "ready",
        Some(_) => "off",
    }
}

/// `usb-…` names a text of the page (site/app/usb-sound.mjs).
fn refused(e: &nusb::Error) -> String {
    match e.kind() {
        ErrorKind::PermissionDenied => "usb-permission".into(),
        ErrorKind::Busy => "usb-busy".into(),
        ErrorKind::Disconnected | ErrorKind::NotFound => "usb-none".into(),
        _ => e.to_string(),
    }
}

#[cfg(not(target_os = "android"))]
fn connect() -> Result<Device, String> {
    let device = electribe().ok_or("usb-none")?;
    if !has_sound(&device) {
        return Err("usb-off".into());
    }
    device.open().wait().map_err(|e| refused(&e))
}

#[cfg(target_os = "android")]
fn connect() -> Result<Device, String> {
    Device::from_fd(super::android::open()?)
        .wait()
        .map_err(|e| refused(&e))
}

pub struct Source(Interface);

/// Asks beside the reading, on the same interface.
pub struct Question(Interface);

impl Source {
    pub fn open() -> Result<Self, String> {
        let interface = connect()?
            .claim_interface(INTERFACE)
            .wait()
            .map_err(|e| refused(&e))?;
        Ok(Self(interface))
    }

    pub fn question(&self) -> Question {
        Question(self.0.clone())
    }

    /// Reads until `stop`; an error when the device is gone.
    pub fn read(
        &self,
        stop: &AtomicBool,
        mut take: impl FnMut(&[u8], Option<Click>),
    ) -> Result<(), String> {
        let mut endpoint = self
            .0
            .endpoint::<Bulk, In>(ENDPOINT)
            .map_err(|e| e.to_string())?;
        let packet = endpoint.max_packet_size();
        for _ in 0..TRANSFERS {
            let buffer = endpoint.allocate(TRANSFER);
            endpoint.submit(buffer);
        }
        let mut stale = STALE;
        while !stop.load(Relaxed) {
            let Some(done) = endpoint.wait_next_complete(Duration::from_millis(200)) else {
                continue;
            };
            done.status.map_err(|e| e.to_string())?;
            let (sound, click) = split(&done.buffer[..], packet);
            let skip = stale.min(sound.len());
            stale -= skip;
            take(&sound[skip..], click.filter(|_| stale == 0));
            endpoint.submit(done.buffer);
        }
        Ok(())
    }
}

impl Question {
    pub fn ask(&self) -> Option<Answer> {
        let request = ControlIn {
            control_type: ControlType::Vendor,
            recipient: Recipient::Interface,
            request: 0x22,
            value: 0,
            index: u16::from(INTERFACE),
            length: 16,
        };
        let bytes = self
            .0
            .control_in(request, Duration::from_millis(500))
            .wait()
            .ok()?;
        parse(&bytes)
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn a_click_is_taken_out_of_the_sound() {
        let mut bytes = vec![7u8; 1024];
        assert_eq!(split(&bytes, 512), (&bytes[..], None));
        bytes.extend(b"CLK\x01\x80\x02\0\0");
        let click = Click {
            ahead: 640,
            first: true,
        };
        for packet in [512, 64] {
            assert_eq!(split(&bytes, packet), (&bytes[..1024], Some(click)));
            assert_eq!(split(&bytes[1024..], packet), (&[][..], Some(click)));
        }
    }

    #[test]
    fn a_message_of_a_later_firmware_is_not_played() {
        for (packet, message) in [(512, 8), (512, 64), (512, 200), (64, 8), (64, 60)] {
            let mut bytes = vec![7u8; 1024];
            bytes.extend(vec![0xEE; message]);
            assert_eq!(split(&bytes, packet), (&bytes[..1024], None), "{message}");
        }
    }

    #[test]
    fn the_devices_answer_is_read_as_the_firmware_writes_it() {
        let bytes = [1, 2, 2, 0, 3, 0, 0, 0, 0xE0, 1, 0, 0, 0, 0, 1, 0];
        assert_eq!(
            parse(&bytes),
            Some(Answer {
                state: BLOCKED,
                late: 3,
                lost: 480
            })
        );
        assert_eq!(parse(&bytes[..12]), None);
        let mut newer = bytes;
        newer[0] = 2;
        assert_eq!(parse(&newer), None);
    }
}
