//! A line made of GATT values, for a side without L2CAP channels (Windows). The side that connects writes to `UP` and hears
//! `DOWN`. Every value is a packet: its kind, a running number and the bytes. Windows may hand values over in another order than
//! they came in, so the number puts them back.

use std::collections::{BTreeMap, HashMap, VecDeque};
use std::io::{self, Read, Write};
use std::sync::{Arc, Condvar, Mutex};
use std::thread;
use std::time::{Duration, Instant};

use super::OnLink;
use crate::nearby::secure::Link;

pub const UP: u128 = 0x6e8b5a12_2c1d_4f6e_9a57_0d6b1c7e1225;
pub const DOWN: u128 = 0x6e8b5a13_2c1d_4f6e_9a57_0d6b1c7e1225;
/// In the card, where a channel number would be.
pub const NO_CHANNEL: u16 = 0;

const DATA: u8 = 0;
/// The first packet of each side. The caller's names the room a value has, which the other side cannot ask for everywhere.
const OPEN: u8 = 1;
const END: u8 = 2;
const HEAD: usize = 2;
/// The largest value GATT allows, and the smallest a connection has room for.
const ROOM: std::ops::RangeInclusive<usize> = 20..=512;
/// A session has at most 128 KB on its way; a stranger who sends more is cut off.
const MOST_WAITING: usize = 1 << 20;
const MOST_AHEAD: u8 = 64;
/// A packet that is missing for so long is lost.
const LATE: Duration = Duration::from_secs(5);
/// For the other side to end the line as well, so that the last packets have arrived before the connection goes.
const GOODBYE: Duration = Duration::from_secs(1);

/// Sends one value and returns when the next may follow. It holds the connection until it is dropped.
pub type Post = Box<dyn FnMut(&[u8]) -> io::Result<()> + Send>;

#[derive(Default)]
struct Waiting {
    /// The number the next packet must have.
    next: u8,
    ahead: BTreeMap<u8, Vec<u8>>,
    gap: Option<Instant>,
    bytes: VecDeque<u8>,
    opened: bool,
    ended: bool,
}

/// Where a radio puts the values it receives.
#[derive(Clone, Default)]
pub struct Inlet(Arc<(Mutex<Waiting>, Condvar)>);

/// Whether a value starts a new line.
fn opens(packet: &[u8]) -> bool {
    packet.first() == Some(&OPEN)
}

impl Inlet {
    pub fn feed(&self, packet: &[u8]) {
        let [_, number, ..] = packet else { return };
        let mut w = self.0 .0.lock().expect("inlet");
        let ahead = number.wrapping_sub(w.next);
        // Half of the numbers lie behind: packets that were there already.
        if w.ended || ahead >= 128 {
            return;
        }
        w.ahead.insert(*number, packet.to_vec());
        while let Some(packet) = {
            let next = w.next;
            w.ahead.remove(&next)
        } {
            w.next = w.next.wrapping_add(1);
            match packet[0] {
                DATA => w.bytes.extend(&packet[HEAD..]),
                OPEN => w.opened = true,
                _ => w.ended = true,
            }
        }
        w.gap = (!w.ahead.is_empty()).then(|| w.gap.unwrap_or_else(Instant::now));
        w.ended |= ahead > MOST_AHEAD || w.bytes.len() > MOST_WAITING;
        self.0 .1.notify_all();
    }

    /// The connection is gone.
    pub fn end(&self) {
        self.0 .0.lock().expect("inlet").ended = true;
        self.0 .1.notify_all();
    }

    /// Waits until `done` or the end of the line; false when it took too long.
    fn until(&self, wait: Duration, done: impl Fn(&Waiting) -> bool) -> bool {
        let guard = self.0 .0.lock().expect("inlet");
        let going = |w: &mut Waiting| !w.ended && !done(w);
        let (_guard, late) = self
            .0
             .1
            .wait_timeout_while(guard, wait, going)
            .expect("inlet");
        !late.timed_out()
    }
}

impl Read for Inlet {
    fn read(&mut self, buf: &mut [u8]) -> io::Result<usize> {
        let mut w = self.0 .0.lock().expect("inlet");
        while w.bytes.is_empty() && !w.ended {
            w = match w.gap {
                None => self.0 .1.wait(w).expect("inlet"),
                Some(since) if since.elapsed() >= LATE => {
                    w.ended = true;
                    return Err(io::ErrorKind::InvalidData.into());
                }
                Some(_) => self.0 .1.wait_timeout(w, LATE).expect("inlet").0,
            };
        }
        w.bytes.read(buf)
    }
}

/// The way out. Dropping it ends the line for the other side.
struct Outlet {
    post: Option<Post>,
    number: u8,
    room: usize,
    inlet: Inlet,
}

fn packet(kind: u8, number: u8, bytes: &[u8]) -> Vec<u8> {
    [&[kind, number], bytes].concat()
}

impl Outlet {
    fn say(&mut self, kind: u8, bytes: &[u8]) -> io::Result<()> {
        let packet = packet(kind, self.number, bytes);
        self.number = self.number.wrapping_add(1);
        self.post.as_mut().expect("post")(&packet)
    }
}

impl Write for Outlet {
    fn write(&mut self, buf: &[u8]) -> io::Result<usize> {
        if self.inlet.0 .0.lock().expect("inlet").ended {
            return Err(io::ErrorKind::BrokenPipe.into());
        }
        let n = buf.len().min(self.room - HEAD);
        self.say(DATA, &buf[..n])?;
        Ok(n)
    }

    fn flush(&mut self) -> io::Result<()> {
        Ok(())
    }
}

impl Drop for Outlet {
    fn drop(&mut self) {
        let (mut post, number, inlet) = (self.post.take(), self.number, self.inlet.clone());
        thread::spawn(move || {
            if let Some(post) = &mut post {
                let _ = post(&packet(END, number, &[]));
                inlet.until(GOODBYE, |_| false);
            }
        });
    }
}

fn link(inlet: &Inlet, outlet: Outlet) -> Link {
    let cut = inlet.clone();
    Link {
        reader: Box::new(inlet.clone()),
        writer: Box::new(outlet),
        close: Arc::new(move || cut.end()),
    }
}

/// Opens a line over a connection that stands, with room for `room` bytes in a value.
pub fn call(inlet: &Inlet, room: usize, post: Post, wait: Duration) -> io::Result<Link> {
    let room = room.clamp(*ROOM.start(), *ROOM.end());
    let mut outlet = Outlet {
        post: Some(post),
        number: 0,
        room,
        inlet: inlet.clone(),
    };
    outlet.say(OPEN, &(room as u16).to_be_bytes())?;
    // Until the other side has answered, a packet could overtake the first one.
    let answered = inlet.until(wait, |w| w.opened);
    if !answered || !inlet.0 .0.lock().expect("inlet").opened {
        return Err(io::ErrorKind::TimedOut.into());
    }
    Ok(link(inlet, outlet))
}

/// Takes the line that starts with `first`.
pub fn answer(inlet: &Inlet, first: &[u8], post: Post) -> io::Result<Link> {
    let [OPEN, _, high, low, ..] = first else {
        return Err(io::ErrorKind::InvalidData.into());
    };
    let room = u16::from_be_bytes([*high, *low]) as usize;
    let mut outlet = Outlet {
        post: Some(post),
        number: 0,
        room: room.clamp(*ROOM.start(), *ROOM.end()),
        inlet: inlet.clone(),
    };
    inlet.feed(first);
    outlet.say(OPEN, &[])?;
    Ok(link(inlet, outlet))
}

/// The lines at an open door, by the id of the device that has opened them.
#[derive(Clone, Default)]
pub struct Lines(Arc<Mutex<HashMap<String, Inlet>>>);

impl Lines {
    /// Takes a value from `id`. One that starts a line is answered over what `post` gives, on a thread of its own: the system
    /// may wait for this call before it sends anything.
    pub fn heard(
        &self,
        id: &str,
        packet: &[u8],
        on_link: &Arc<OnLink>,
        post: impl FnOnce() -> Option<Post> + Send + 'static,
    ) {
        let mut lines = self.0.lock().expect("lines");
        if !opens(packet) {
            if let Some(inlet) = lines.get(id) {
                inlet.feed(packet);
            }
            return;
        }
        let inlet = Inlet::default();
        if let Some(old) = lines.insert(id.into(), inlet.clone()) {
            old.end();
        }
        let (on_link, first) = (on_link.clone(), packet.to_vec());
        thread::spawn(move || {
            if let Some(link) = post().and_then(|post| answer(&inlet, &first, post).ok()) {
                on_link(link);
            }
        });
    }

    /// Ends the lines of all devices that are gone.
    pub fn keep(&self, here: impl Fn(&str) -> bool) {
        self.0.lock().expect("lines").retain(|id, inlet| {
            let stays = here(id);
            if !stays {
                inlet.end();
            }
            stays
        });
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::sync::mpsc::channel;

    /// A line whose values go through `way`, which may reorder or drop them.
    fn pair(room: usize, way: fn(Vec<Vec<u8>>) -> Vec<Vec<u8>>) -> (Link, Link) {
        let (up, down) = (Inlet::default(), Inlet::default());
        let (first_in, first) = channel();
        let far = up.clone();
        let mut held = vec![];
        let to_far: Post = Box::new(move |packet| {
            assert!(packet.len() <= room);
            if opens(packet) {
                let _ = first_in.send(packet.to_vec());
                return Ok(());
            }
            held.push(packet.to_vec());
            if held.len() == 4 || packet[0] == END {
                way(std::mem::take(&mut held))
                    .iter()
                    .for_each(|p| far.feed(p));
            }
            Ok(())
        });
        let near = down.clone();
        let answering = thread::spawn(move || {
            let first = first.recv().unwrap();
            let post: Post = Box::new(move |packet| {
                near.feed(packet);
                Ok(())
            });
            answer(&up, &first, post).unwrap()
        });
        let caller = call(&down, room, to_far, Duration::from_secs(5)).unwrap();
        (caller, answering.join().unwrap())
    }

    fn text(n: usize) -> Vec<u8> {
        (0..n).map(|i| (i * 7) as u8).collect()
    }

    #[test]
    fn bytes_arrive_in_order_although_their_values_do_not() {
        let (caller, answerer) = pair(40, |mut all| {
            all.reverse();
            all
        });
        let (mut out, mut into) = (caller.writer, answerer.reader);
        let writing = thread::spawn(move || out.write_all(&text(20_000)).unwrap());
        let mut got = vec![];
        into.read_to_end(&mut got).unwrap();
        writing.join().unwrap();
        assert_eq!(got, text(20_000));
    }

    #[test]
    fn the_answering_side_uses_the_room_the_caller_names() {
        let (caller, answerer) = pair(30, |all| all);
        let (mut out, mut into) = (answerer.writer, caller.reader);
        assert_eq!(out.write(&text(100)).unwrap(), 28);
        drop(out);
        let mut got = vec![];
        into.read_to_end(&mut got).unwrap();
        assert_eq!(got, text(28));
    }

    #[test]
    fn a_lost_value_ends_the_line_instead_of_leaving_a_hole() {
        let (caller, answerer) = pair(40, |mut all| {
            all.remove(0);
            all
        });
        let (mut out, mut into) = (caller.writer, answerer.reader);
        let _ = out.write_all(&text(152));
        let mut got = vec![];
        assert!(into.read_to_end(&mut got).is_err());
        assert!(got.is_empty());
    }

    #[test]
    fn a_cut_ends_a_waiting_read_and_further_writes() {
        let (caller, _answerer) = pair(40, |all| all);
        let (mut reader, mut writer, close) = (caller.reader, caller.writer, caller.close);
        let waiting = thread::spawn(move || reader.read(&mut [0; 8]).unwrap());
        close();
        assert_eq!(waiting.join().unwrap(), 0);
        assert!(writer.write(&[1]).is_err());
    }

    #[test]
    fn a_device_that_opens_a_new_line_or_goes_ends_its_old_one() {
        let (taken, links) = channel();
        let on_link: Arc<OnLink> = Arc::new(Box::new(move |link| taken.send(link).unwrap()));
        let lines = Lines::default();
        let post = || Some(Box::new(|_: &[u8]| Ok(())) as Post);
        let first = packet(OPEN, 0, &[0, 40]);
        let next = || links.recv_timeout(Duration::from_secs(5)).unwrap().reader;

        lines.heard("a", &first, &on_link, post);
        let mut old = next();
        lines.heard("a", &first, &on_link, post);
        let mut new = next();
        assert_eq!(old.read(&mut [0; 8]).unwrap(), 0);

        lines.heard("a", &packet(DATA, 1, b"hi"), &on_link, post);
        lines.heard("b", &packet(DATA, 1, b"no"), &on_link, post);
        let mut got = [0; 8];
        assert_eq!(new.read(&mut got).unwrap(), 2);
        assert_eq!(&got[..2], b"hi");
        lines.keep(|id| id != "a");
        assert_eq!(new.read(&mut got).unwrap(), 0);
    }

    #[test]
    fn nobody_answers() {
        let silent: Post = Box::new(|_| Ok(()));
        assert!(call(&Inlet::default(), 40, silent, Duration::from_millis(20)).is_err());
    }

    #[test]
    fn a_stranger_cannot_fill_the_memory() {
        let inlet = Inlet::default();
        for i in 0..5_000u32 {
            inlet.feed(&packet(DATA, i as u8, &[0; 500]));
        }
        let w = inlet.0 .0.lock().unwrap();
        assert!(w.ended && w.bytes.len() <= MOST_WAITING + 500);
    }
}
