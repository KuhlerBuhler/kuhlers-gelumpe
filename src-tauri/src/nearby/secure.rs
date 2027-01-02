//! The encrypted line between two apps. Bluetooth's own pairing is not used: every connection starts with a Noise handshake
//! (XX, X25519, ChaCha20-Poly1305, SHA-256) in which both sides prove their long-term key. Two apps that meet for the first
//! time also derive a six-digit code that both screens show. Somebody in the middle ends up with two different codes and has
//! one guess in a million: each side fixes its share of the code before it knows the other's (commitment).

use std::io::{self, Read, Write};
use std::sync::{Arc, Mutex};

use sha2::{Digest, Sha256};
use snow::{Builder, StatelessTransportState};

const PATTERN: &str = "Noise_XX_25519_ChaChaPoly_SHA256";
/// Both sides mix this in: another version of the protocol fails in the handshake, not later.
const PROLOGUE: &[u8] = b"gelumpe-nearby-1";
/// What Noise adds to every message.
const TAG: usize = 16;
/// The largest text of one frame. Small enough that a cancel gets through quickly on a slow line.
pub const FRAME: usize = 8 * 1024;

/// The two directions of a connection and what cuts it from any thread; a cut ends a blocked read and write.
pub struct Link {
    pub reader: Box<dyn Read + Send>,
    pub writer: Box<dyn Write + Send>,
    pub close: Closer,
}

pub type Closer = Arc<dyn Fn() + Send + Sync>;

/// Cuts all connections of a session, also one that joins after the cut.
#[derive(Clone, Default)]
pub struct Cut(Arc<Mutex<(bool, Vec<Closer>)>>);

impl Cut {
    pub fn add(&self, close: Closer) {
        let mut all = self.0.lock().expect("cut");
        if all.0 {
            close();
        }
        all.1.push(close);
    }

    pub fn closer(&self) -> Closer {
        let all = self.0.clone();
        Arc::new(move || {
            let mut all = all.lock().expect("cut");
            all.0 = true;
            all.1.iter().for_each(|close| close());
        })
    }
}

fn broken(what: impl ToString) -> io::Error {
    io::Error::new(io::ErrorKind::InvalidData, what.to_string())
}

/// This app's long-term key.
#[derive(Clone)]
pub struct Identity {
    pub private: [u8; 32],
}

impl Identity {
    pub fn new() -> io::Result<Self> {
        let pair = Builder::new(PATTERN.parse().map_err(broken)?)
            .generate_keypair()
            .map_err(broken)?;
        Self::from_bytes(&pair.private).ok_or_else(|| broken("key"))
    }

    pub fn from_bytes(bytes: &[u8]) -> Option<Self> {
        Some(Self {
            private: bytes.try_into().ok()?,
        })
    }
}

fn write_frame(w: &mut dyn Write, bytes: &[u8]) -> io::Result<()> {
    let len = u16::try_from(bytes.len()).map_err(broken)?;
    // One write per frame: some transports send a packet for each.
    let mut frame = Vec::with_capacity(bytes.len() + 2);
    frame.extend_from_slice(&len.to_be_bytes());
    frame.extend_from_slice(bytes);
    w.write_all(&frame)?;
    w.flush()
}

fn read_frame(r: &mut dyn Read) -> io::Result<Vec<u8>> {
    let mut len = [0; 2];
    r.read_exact(&mut len)?;
    let len = u16::from_be_bytes(len) as usize;
    if len > FRAME + TAG {
        return Err(broken("frame too long"));
    }
    let mut bytes = vec![0; len];
    r.read_exact(&mut bytes)?;
    Ok(bytes)
}

pub struct Tx {
    state: Arc<StatelessTransportState>,
    nonce: u64,
    writer: Box<dyn Write + Send>,
}

impl Tx {
    pub fn send(&mut self, text: &[u8]) -> io::Result<()> {
        if text.len() > FRAME {
            return Err(broken("frame too long"));
        }
        let mut out = vec![0; text.len() + TAG];
        let n = self
            .state
            .write_message(self.nonce, text, &mut out)
            .map_err(broken)?;
        self.nonce += 1;
        write_frame(&mut *self.writer, &out[..n])
    }
}

pub struct Rx {
    state: Arc<StatelessTransportState>,
    nonce: u64,
    reader: Box<dyn Read + Send>,
}

impl Rx {
    /// The next text. A frame that was changed, repeated or left out on the way fails.
    pub fn recv(&mut self) -> io::Result<Vec<u8>> {
        let frame = read_frame(&mut *self.reader)?;
        let mut out = vec![0; frame.len()];
        let n = self
            .state
            .read_message(self.nonce, &frame, &mut out)
            .map_err(broken)?;
        self.nonce += 1;
        out.truncate(n);
        Ok(out)
    }
}

pub struct Secured {
    pub tx: Tx,
    pub rx: Rx,
    /// The long-term public key the other side has proved.
    pub peer: [u8; 32],
    /// The same on both sides of this one connection, and only there.
    pub hash: Vec<u8>,
}

/// `first`: this side opened the connection. `bond`: both sides have to name the same, or it fails.
pub fn handshake(
    reader: Box<dyn Read + Send>,
    writer: Box<dyn Write + Send>,
    me: &Identity,
    bond: &[u8],
    first: bool,
) -> io::Result<Secured> {
    let (mut reader, mut writer) = (reader, writer);
    let prologue = [PROLOGUE, bond].concat();
    let builder = Builder::new(PATTERN.parse().map_err(broken)?)
        .local_private_key(&me.private)
        .map_err(broken)?
        .prologue(&prologue)
        .map_err(broken)?;
    let mut noise = if first {
        builder.build_initiator()
    } else {
        builder.build_responder()
    }
    .map_err(broken)?;
    let mut buf = [0; 256];
    while !noise.is_handshake_finished() {
        if noise.is_my_turn() {
            let n = noise.write_message(&[], &mut buf).map_err(broken)?;
            write_frame(&mut *writer, &buf[..n])?;
        } else {
            let frame = read_frame(&mut *reader)?;
            noise.read_message(&frame, &mut buf).map_err(broken)?;
        }
    }
    let peer = noise
        .get_remote_static()
        .and_then(|k| k.try_into().ok())
        .ok_or_else(|| broken("no key"))?;
    let hash = noise.get_handshake_hash().to_vec();
    let state = Arc::new(noise.into_stateless_transport_mode().map_err(broken)?);
    Ok(Secured {
        tx: Tx {
            state: state.clone(),
            nonce: 0,
            writer,
        },
        rx: Rx {
            state,
            nonce: 0,
            reader,
        },
        peer,
        hash,
    })
}

pub type Share = [u8; 32];

pub fn share() -> io::Result<Share> {
    let mut bytes = [0; 32];
    getrandom::fill(&mut bytes).map_err(broken)?;
    Ok(bytes)
}

/// What the opening side sends before it sees the other's share.
pub fn commitment(share: &Share) -> [u8; 32] {
    Sha256::new()
        .chain_update(b"gelumpe-commit")
        .chain_update(share)
        .finalize()
        .into()
}

/// The six digits both screens show, from the connection and both shares.
pub fn code(hash: &[u8], opener: &Share, answerer: &Share) -> String {
    let sum = Sha256::new()
        .chain_update(b"gelumpe-code")
        .chain_update(hash)
        .chain_update(opener)
        .chain_update(answerer)
        .finalize();
    let n = u64::from_be_bytes(sum[..8].try_into().expect("8 bytes")) % 1_000_000;
    format!("{n:06}")
}
