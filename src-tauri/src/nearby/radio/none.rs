//! Systems without a radio layer. Windows offers apps no L2CAP channels.

use super::{Found, OnLink, Trouble};
use crate::nearby::secure::Link;

pub struct Look;

impl Look {
    pub fn start() -> Result<Self, Trouble> {
        Err(Trouble::Off)
    }

    pub fn seen(&self) -> Vec<Found> {
        vec![]
    }

    pub fn dial(&self, _id: &str) -> Result<Link, Trouble> {
        Err(Trouble::Gone)
    }
}

pub struct Door;

impl Door {
    pub fn open(_name: &str, _on_link: OnLink) -> Result<Self, Trouble> {
        Err(Trouble::Off)
    }

    pub fn is_open(&self) -> bool {
        false
    }
}
