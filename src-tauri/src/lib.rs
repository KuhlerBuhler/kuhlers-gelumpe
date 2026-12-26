pub mod account;
#[cfg(desktop)]
pub mod ai;
pub mod blech_card;
pub mod card;
pub mod card_folder;
#[cfg(any(target_os = "android", test))]
mod card_tree;
pub mod korg;
pub mod links;
pub mod midi;
pub mod nearby;
pub mod open_file;
pub mod save;
#[cfg(any(target_os = "macos", target_os = "linux", target_os = "android"))]
pub mod sound;
pub mod update;

#[cfg(target_os = "android")]
mod card_android;
#[cfg(target_os = "android")]
mod emulator;
#[cfg(mobile)]
mod mobile;
