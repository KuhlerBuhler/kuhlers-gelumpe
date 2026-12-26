//! Sending a file straight to another GELUMPE nearby (docs/development.md, "Von App zu App"). The protocol knows no radio:
//! session.rs works on any two-way line, so its tests need no hardware.

pub mod commands;
pub mod inbox;
pub mod lan;
pub mod radio;
pub mod secure;
pub mod session;
pub mod steer;
#[cfg(desktop)]
pub mod terminal;

#[cfg(test)]
mod tests;
