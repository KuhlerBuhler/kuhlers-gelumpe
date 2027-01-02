//! The fast lane: a TCP connection between two apps that already talk over the private line and are in the same network.
//! One side listens for a moment and tells its addresses over that line. The connection starts with a handshake of its own,
//! bound to the running session, so nobody else in the network can take it over.

use std::io;
use std::net::{IpAddr, Ipv4Addr, SocketAddr, SocketAddrV4, TcpListener, TcpStream};
use std::sync::atomic::{AtomicBool, Ordering};
use std::sync::mpsc::{channel, RecvTimeoutError};
use std::sync::Arc;
use std::thread;
use std::time::{Duration, Instant};

use super::secure::{self, Closer, Identity, Rx, Tx};
use super::session::Watch;

const MOST_ADDRESSES: usize = 8;
/// A stranger who connects and says nothing holds the listener up for this long.
const GREETING: Duration = Duration::from_secs(1);
const PAUSE: Duration = Duration::from_millis(20);
const READY: &[u8] = b"ready";

/// Which addresses this app names, and which of the other side's it connects to.
#[derive(Clone, Copy)]
pub struct Lan {
    pub mine: fn() -> Vec<Ipv4Addr>,
    pub allowed: fn(&Ipv4Addr) -> bool,
}

pub const LAN: Lan = Lan {
    mine: own_addresses,
    allowed: is_local,
};

fn is_local(ip: &Ipv4Addr) -> bool {
    ip.is_private() || ip.is_link_local()
}

fn own_addresses() -> Vec<Ipv4Addr> {
    let all = if_addrs::get_if_addrs().unwrap_or_default();
    all.iter()
        .filter_map(|i| match i.ip() {
            IpAddr::V4(ip) if is_local(&ip) => Some(ip),
            _ => None,
        })
        .collect()
}

pub enum End {
    Listen(TcpListener),
    Dial(Vec<SocketAddrV4>),
}

impl Lan {
    pub fn listen(&self) -> Option<(TcpListener, Vec<SocketAddrV4>)> {
        let mut ips = (self.mine)();
        ips.truncate(MOST_ADDRESSES);
        if ips.is_empty() {
            return None;
        }
        let listener = TcpListener::bind((Ipv4Addr::UNSPECIFIED, 0)).ok()?;
        listener.set_nonblocking(true).ok()?;
        let port = listener.local_addr().ok()?.port();
        let at = ips.iter().map(|ip| SocketAddrV4::new(*ip, port)).collect();
        Some((listener, at))
    }

    /// The other side names the addresses: only local ones are ever dialled.
    pub fn dial(&self, at: &[SocketAddrV4]) -> Option<End> {
        let at: Vec<_> = at
            .iter()
            .filter(|a| (self.allowed)(a.ip()))
            .take(MOST_ADDRESSES)
            .copied()
            .collect();
        (!at.is_empty()).then_some(End::Dial(at))
    }
}

/// The session a lane belongs to.
pub struct Bond {
    pub identity: Identity,
    pub peer: [u8; 32],
    pub hash: Vec<u8>,
    pub sends: bool,
}

pub struct Lane {
    pub tx: Tx,
    pub rx: Rx,
    pub close: Closer,
}

/// Tries until `until`; None means the file goes over the line that is there already.
pub fn join(end: End, bond: &Bond, until: Instant, stop: &AtomicBool) -> Option<Lane> {
    let going = || !stop.load(Ordering::SeqCst) && Instant::now() < until;
    match end {
        End::Listen(listener) => {
            while going() {
                match listener.accept() {
                    Ok((stream, _)) => {
                        if let Some(lane) = greet(stream, false, bond, until) {
                            return Some(lane);
                        }
                    }
                    Err(_) => thread::sleep(PAUSE),
                }
            }
        }
        End::Dial(at) => {
            let (tx, streams) = channel();
            for address in at {
                let tx = tx.clone();
                thread::spawn(move || {
                    let left = until.saturating_duration_since(Instant::now());
                    if let Ok(stream) = TcpStream::connect_timeout(&SocketAddr::V4(address), left) {
                        let _ = tx.send(stream);
                    }
                });
            }
            drop(tx);
            while going() {
                match streams.recv_timeout(PAUSE) {
                    Ok(stream) => {
                        if let Some(lane) = greet(stream, true, bond, until) {
                            return Some(lane);
                        }
                    }
                    Err(RecvTimeoutError::Timeout) => {}
                    Err(RecvTimeoutError::Disconnected) => return None,
                }
            }
        }
    }
    None
}

fn greet(stream: TcpStream, first: bool, bond: &Bond, until: Instant) -> Option<Lane> {
    let left = until.saturating_duration_since(Instant::now());
    // On macOS and Windows a connection inherits this from its listener.
    stream.set_nonblocking(false).ok()?;
    stream.set_nodelay(true).ok()?;
    let handle = stream.try_clone().ok()?;
    let close: Closer = Arc::new(move || {
        let _ = handle.shutdown(std::net::Shutdown::Both);
    });
    let watch = Watch::new(close.clone(), left.min(GREETING));
    let lane = shake(stream, first, bond, close);
    (watch.in_time()).then_some(lane.ok()).flatten()
}

fn shake(stream: TcpStream, first: bool, bond: &Bond, close: Closer) -> io::Result<Lane> {
    let reader = Box::new(stream.try_clone()?);
    let line = secure::handshake(reader, Box::new(stream), &bond.identity, &bond.hash, first)?;
    let (mut tx, mut rx) = (line.tx, line.rx);
    let stranger = || io::Error::from(io::ErrorKind::PermissionDenied);
    if line.peer != bond.peer {
        return Err(stranger());
    }
    // The sender asks last: once it has its answer, both sides know that both directions work.
    if bond.sends {
        tx.send(READY)?;
    }
    if rx.recv()? != READY {
        return Err(stranger());
    }
    if !bond.sends {
        tx.send(READY)?;
    }
    Ok(Lane { tx, rx, close })
}
