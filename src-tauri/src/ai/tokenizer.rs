//! Splits a description into the numbers that T5Gemma knows, as SentencePiece does with this model: pairs of pieces
//! join in the order of their scores, and a character without a piece becomes its bytes.

use std::collections::HashMap;

const NORMAL: u64 = 1;
const FIXED: u64 = 4;

pub struct Tokenizer {
    pieces: HashMap<Vec<u8>, (i32, f32)>,
    /// Pieces that are found in the text before anything joins, such as several line breaks.
    fixed: HashMap<Vec<u8>, i32>,
    longest: usize,
}

/// One field of a protobuf message: its number and its value or bytes.
enum Field<'a> {
    Number(u64),
    Bytes(&'a [u8]),
}

fn number(data: &mut &[u8]) -> Option<u64> {
    let mut value = 0u64;
    for shift in (0..64).step_by(7) {
        let (&byte, rest) = data.split_first()?;
        *data = rest;
        value |= u64::from(byte & 0x7f) << shift;
        if byte < 0x80 {
            return Some(value);
        }
    }
    None
}

fn field<'a>(data: &mut &'a [u8]) -> Option<(u64, Field<'a>)> {
    let key = number(data)?;
    let length = match key & 7 {
        0 => return Some((key >> 3, Field::Number(number(data)?))),
        1 => 8,
        2 => usize::try_from(number(data)?).ok()?,
        5 => 4,
        _ => return None,
    };
    let (bytes, rest) = data.split_at_checked(length)?;
    *data = rest;
    Some((key >> 3, Field::Bytes(bytes)))
}

impl Tokenizer {
    pub fn new(mut model: &[u8]) -> Option<Self> {
        let (mut pieces, mut fixed) = (HashMap::new(), HashMap::new());
        let mut id = 0;
        while !model.is_empty() {
            let (1, Field::Bytes(mut entry)) = field(&mut model)? else {
                continue;
            };
            let (mut text, mut score, mut kind) = (Vec::new(), 0.0, NORMAL);
            while !entry.is_empty() {
                match field(&mut entry)? {
                    (1, Field::Bytes(bytes)) => text = bytes.to_vec(),
                    (2, Field::Bytes(bytes)) => score = f32::from_le_bytes(bytes.try_into().ok()?),
                    (3, Field::Number(value)) => kind = value,
                    _ => {}
                }
            }
            if kind == FIXED {
                fixed.insert(text.clone(), id);
            }
            pieces.insert(text, (id, score));
            id += 1;
        }
        let longest = fixed.keys().map(Vec::len).max().unwrap_or(0);
        (id > 0).then_some(Self {
            pieces,
            fixed,
            longest,
        })
    }

    pub fn encode(&self, text: &str) -> Vec<i32> {
        let text = text.replace(' ', "\u{2581}");
        // Each piece and whether it stays as it is.
        let mut parts: Vec<(&str, bool)> = Vec::new();
        let mut rest = text.as_str();
        while let Some(first) = rest.chars().next() {
            let known = (1..=self.longest.min(rest.len())).rev().find(|&n| {
                rest.is_char_boundary(n) && self.fixed.contains_key(&rest.as_bytes()[..n])
            });
            let (piece, after) = rest.split_at(known.unwrap_or(first.len_utf8()));
            parts.push((piece, known.is_some()));
            rest = after;
        }
        // Ends in `text`, so that two neighbours join without a copy.
        let mut start = 0;
        let mut spans: Vec<(usize, usize, bool)> = Vec::with_capacity(parts.len());
        for (piece, stays) in parts {
            spans.push((start, start + piece.len(), stays));
            start += piece.len();
        }
        let score = |pair: &[(usize, usize, bool)]| match pair {
            [(from, _, false), (_, to, false)] => self
                .pieces
                .get(&text.as_bytes()[*from..*to])
                .map(|(_, score)| *score),
            _ => None,
        };
        loop {
            let mut best: Option<(usize, f32)> = None;
            for (at, pair) in spans.windows(2).enumerate() {
                if let Some(score) = score(pair) {
                    if best.is_none_or(|(_, top)| score > top) {
                        best = Some((at, score));
                    }
                }
            }
            let Some((at, _)) = best else { break };
            spans[at].1 = spans[at + 1].1;
            spans.remove(at + 1);
        }
        let mut ids = Vec::with_capacity(spans.len());
        for (from, to, _) in spans {
            let piece = &text.as_bytes()[from..to];
            match self.pieces.get(piece) {
                Some((id, _)) => ids.push(*id),
                None => ids.extend(piece.iter().filter_map(|byte| {
                    let name = format!("<0x{byte:02X}>").into_bytes();
                    self.pieces.get(&name).map(|(id, _)| *id)
                })),
            }
        }
        ids
    }
}
