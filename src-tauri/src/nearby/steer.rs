//! Steering: a phone's drawing stands for the device at this computer. Short texts of the two pages go both ways over the
//! private line until one side ends it; what they mean only the pages know (site/app/steer.mjs).

use std::sync::atomic::Ordering;
use std::sync::mpsc::RecvTimeoutError;
use std::time::Instant;

use super::session::{
    Control, Error, In, Line, Me, Peer, ReceiverScreen, SenderScreen, Session, DATA,
};

/// So many missed signs of life end the session.
const MISSED: u32 = 4;

/// What both pages get from the session.
pub struct Pages<'a> {
    pub started: &'a dyn Fn(&Peer),
    pub deliver: &'a dyn Fn(String),
}

/// Asks the other app to be steered from here; returns why it ended.
pub fn steer(line: Line, me: &Me, first: bool, screen: &dyn SenderScreen, pages: &Pages) -> Error {
    let run = || -> Result<(), Error> {
        let mut s = Session::open(line, me, first)?;
        s.confirm_code(screen)?;
        screen.waiting(&s.peer);
        s.say(&Control::Steer)?;
        s.accepted()?;
        s.remember();
        s.pass_on(pages)
    };
    run().err().unwrap_or(Error::Lost)
}

impl Session<'_> {
    /// Lets the other app steer. A person allows it once per app, and again whenever the digits had to be compared.
    pub(super) fn be_steered(
        &mut self,
        screen: &dyn ReceiverScreen,
        pages: &Pages,
    ) -> Result<(), Error> {
        if self.code.is_some() || !self.me.book.steers(&self.peer.key) {
            screen.steer(&self.peer);
            match self.next(self.me.patience.person)? {
                In::Answer(true) => {}
                In::Answer(false) => {
                    self.say_last(&Control::Decline);
                    return Err(Error::Declined);
                }
                _ => return Err(Error::Protocol),
            }
            self.peer.steers = true;
        }
        self.remember();
        self.say(&Control::Accept)?;
        self.pass_on(pages)
    }

    fn pass_on(&mut self, pages: &Pages) -> Result<(), Error> {
        (pages.started)(&self.peer);
        let alive = self.me.patience.alive;
        let (mut said, mut heard) = (Instant::now(), Instant::now());
        loop {
            if heard.elapsed() > alive * MISSED {
                return Err(Error::Silent);
            }
            if said.elapsed() >= alive {
                self.say(&Control::Alive)?;
                said = Instant::now();
            }
            let wait = alive.saturating_sub(said.elapsed());
            self.watch.set(wait + self.me.patience.step);
            let got = if self.stop.load(Ordering::SeqCst) {
                In::Stop
            } else {
                match self.inbox.recv_timeout(wait) {
                    Ok(got) => got,
                    Err(RecvTimeoutError::Timeout) => continue,
                    Err(RecvTimeoutError::Disconnected) => In::Gone,
                }
            };
            match self.sort(got)? {
                In::Pass(text) => {
                    self.put(DATA, text.as_bytes())?;
                    said = Instant::now();
                }
                In::Data(bytes) => {
                    heard = Instant::now();
                    (pages.deliver)(String::from_utf8(bytes).map_err(|_| Error::Protocol)?);
                }
                In::Control(Control::Alive) => heard = Instant::now(),
                In::Answer(_) => {}
                _ => return Err(Error::Protocol),
            }
        }
    }
}
