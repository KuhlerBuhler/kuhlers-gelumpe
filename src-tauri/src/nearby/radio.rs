//! Bluetooth Low Energy: finds other apps and opens a line to them. An app that receives advertises a service; whoever sends
//! reads its channel number (PSM) there and opens an L2CAP channel. Windows has none: a line from or to it goes through GATT
//! values (gatt.rs). Nothing is paired in the system, secure.rs does that part.

use std::io;

use super::secure::Link;

#[cfg(any(target_os = "macos", target_os = "linux"))]
mod desktop;
#[cfg(any(target_os = "macos", target_os = "linux"))]
pub use desktop::{Door, Look};
#[cfg(target_os = "android")]
pub mod android;
#[cfg(target_os = "android")]
pub use android::{Door, Look};
pub mod gatt;

pub const SERVICE: u128 = 0x6e8b5a10_2c1d_4f6e_9a57_0d6b1c7e1225;
/// Holds what `Card` says.
pub const CARD: u128 = 0x6e8b5a11_2c1d_4f6e_9a57_0d6b1c7e1225;
const VERSION: u8 = 1;

#[cfg(windows)]
mod windows;
#[cfg(windows)]
pub use windows::{Door, Look};
#[cfg(not(any(
    target_os = "macos",
    target_os = "linux",
    target_os = "android",
    windows
)))]
mod none;
#[cfg(not(any(
    target_os = "macos",
    target_os = "linux",
    target_os = "android",
    windows
)))]
pub use none::{Door, Look};

/// The page shows nothing of all this where it is false.
pub const SUPPORTED: bool = cfg!(any(
    target_os = "macos",
    target_os = "linux",
    target_os = "android",
    windows
));

/// Another app in reach that is ready to receive.
#[derive(Debug, Clone, PartialEq, serde::Serialize, serde::Deserialize)]
pub struct Found {
    pub id: String,
    pub name: String,
}

#[derive(Debug, Clone, PartialEq)]
pub enum Trouble {
    /// Bluetooth is off, or this app may not use it.
    Off,
    /// The device is out of reach or its app is closed.
    Gone,
    Other(String),
}

/// Takes the line somebody has opened to this app.
pub type OnLink = Box<dyn Fn(Link) + Send + Sync>;

/// What an app tells about itself before a connection is opened: the version and the channel number.
pub fn card(psm: u16) -> Vec<u8> {
    let [high, low] = psm.to_be_bytes();
    vec![VERSION, high, low]
}

/// The channel number of the other side's card. Later versions may add to its end.
pub fn read_card(card: &[u8]) -> io::Result<u16> {
    match card {
        [VERSION, high, low, ..] => Ok(u16::from_be_bytes([*high, *low])),
        _ => Err(io::ErrorKind::InvalidData.into()),
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn a_card_gives_the_channel_and_a_longer_one_too() {
        assert_eq!(read_card(&card(0x1234)).unwrap(), 0x1234);
        assert_eq!(read_card(&[1, 0, 0xC1, 9, 9]).unwrap(), 0xC1);
    }

    #[test]
    fn a_card_of_another_version_or_a_short_one_is_refused() {
        for bad in [&[][..], &[1, 0], &[2, 0, 0xC1]] {
            assert!(read_card(bad).is_err(), "{bad:?}");
        }
    }
}
