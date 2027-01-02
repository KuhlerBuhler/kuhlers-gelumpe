//! Writes the networks of a published Spleeter model as ONNX files, for the phone, where no Python runs. The files are
//! byte for byte those of tools/ai/splitter.py (with tf_checkpoint.py and onnx_file.py), which explains the network.

use std::collections::HashMap;
use std::fs::{self, File};
use std::io::Read;
use std::path::{Path, PathBuf};

use flate2::read::GzDecoder;

pub const FRAMES: usize = 512;
pub const BINS: usize = 1024;
const MAGIC: u64 = 0xDB47_7524_8B80_FB57;
const FLOAT: u64 = 1;

type Result<T> = std::result::Result<T, String>;

/// The names of the stems in the order of their networks in the checkpoint.
pub fn stems(count: usize) -> &'static [&'static str] {
    match count {
        2 => &["vocals", "accompaniment"],
        4 => &["vocals", "drums", "bass", "other"],
        _ => &["vocals", "piano", "drums", "bass", "other"],
    }
}

// ---- Checkpoint ------------------------------------------------------------------------

fn varint(data: &[u8], at: &mut usize) -> Result<u64> {
    let mut value = 0;
    for shift in (0..64).step_by(7) {
        let byte = *data.get(*at).ok_or("checkpoint: cut off")?;
        *at += 1;
        value |= u64::from(byte & 0x7F) << shift;
        if byte < 0x80 {
            return Ok(value);
        }
    }
    Err("checkpoint: number too long".into())
}

fn bytes<'a>(data: &'a [u8], at: &mut usize, size: u64) -> Result<&'a [u8]> {
    let end = usize::try_from(size).ok().and_then(|s| at.checked_add(s));
    let part = end.and_then(|end| data.get(*at..end));
    let part = part.ok_or("checkpoint: cut off")?;
    *at += part.len();
    Ok(part)
}

/// The numbers and the nested parts of a protobuf message by field number.
#[derive(Default)]
struct Message<'a> {
    numbers: HashMap<u64, u64>,
    parts: Vec<(u64, &'a [u8])>,
}

fn message(data: &[u8]) -> Result<Message<'_>> {
    let mut read = Message::default();
    let mut at = 0;
    while at < data.len() {
        let key = varint(data, &mut at)?;
        match key & 7 {
            0 => {
                let value = varint(data, &mut at)?;
                read.numbers.insert(key >> 3, value);
            }
            1 => drop(bytes(data, &mut at, 8)?),
            2 => {
                let size = varint(data, &mut at)?;
                read.parts.push((key >> 3, bytes(data, &mut at, size)?));
            }
            5 => drop(bytes(data, &mut at, 4)?),
            kind => return Err(format!("checkpoint: field kind {kind}")),
        }
    }
    Ok(read)
}

/// The keys and values of a block of the index, a LevelDB table.
fn block<'a>(index: &'a [u8], handle: &[u8]) -> Result<Vec<(Vec<u8>, &'a [u8])>> {
    let mut at = 0;
    let mut start = varint(handle, &mut at)? as usize;
    let body = bytes(index, &mut start, varint(handle, &mut at)?)?;
    if index.get(start) != Some(&0) {
        return Err("checkpoint: compressed index".into());
    }
    let restarts = body.last_chunk::<4>().ok_or("checkpoint: cut off")?;
    let end = (u32::from_le_bytes(*restarts) as usize)
        .checked_mul(4)
        .and_then(|size| body.len().checked_sub(size + 4))
        .ok_or("checkpoint: cut off")?;
    let (mut at, mut key, mut found) = (0, Vec::new(), Vec::new());
    while at < end {
        let shared = varint(body, &mut at)? as usize;
        let fresh = varint(body, &mut at)?;
        let length = varint(body, &mut at)?;
        key.truncate(shared);
        key.extend_from_slice(bytes(body, &mut at, fresh)?);
        found.push((key.clone(), bytes(body, &mut at, length)?));
    }
    Ok(found)
}

struct Variable<'a> {
    shape: Vec<usize>,
    values: &'a [u8],
}

struct Checkpoint<'a>(HashMap<String, Variable<'a>>);

impl<'a> Checkpoint<'a> {
    /// The float variables of model.index and model.data-00000-of-00001.
    fn read(index: &[u8], data: &'a [u8]) -> Result<Self> {
        let footer = index.last_chunk::<48>().ok_or("checkpoint: cut off")?;
        if footer[40..] != MAGIC.to_le_bytes() {
            return Err("checkpoint: not an index file".into());
        }
        let mut at = 0;
        varint(footer, &mut at)?;
        varint(footer, &mut at)?;
        let mut variables = HashMap::new();
        for (_, handle) in block(index, &footer[at..])? {
            for (key, value) in block(index, handle)? {
                let entry = message(value)?;
                let number = |field| entry.numbers.get(&field).copied().unwrap_or(0);
                if key.is_empty() || number(1) != FLOAT {
                    continue;
                }
                let mut shape = Vec::new();
                for (_, part) in entry.parts.iter().filter(|(field, _)| *field == 2) {
                    for (_, dim) in message(part)?.parts.iter().filter(|(field, _)| *field == 2) {
                        let size = message(dim)?.numbers.get(&1).copied().unwrap_or(0);
                        shape.push(size as usize);
                    }
                }
                let mut offset = number(4) as usize;
                let values = bytes(data, &mut offset, number(5))?;
                if shape.iter().product::<usize>() * 4 != values.len() {
                    return Err("checkpoint: shape and size differ".into());
                }
                let name = String::from_utf8_lossy(&key).into_owned();
                variables.insert(name, Variable { shape, values });
            }
        }
        Ok(Self(variables))
    }

    fn get(&self, layer: &str, position: usize, part: &str) -> Result<&Variable<'a>> {
        let name = match position {
            0 => format!("{layer}/{part}"),
            _ => format!("{layer}_{position}/{part}"),
        };
        self.0
            .get(&name)
            .ok_or_else(|| format!("checkpoint: no {name}"))
    }
}

// ---- ONNX ------------------------------------------------------------------------------

fn put_varint(out: &mut Vec<u8>, mut value: u64) {
    while value > 0x7F {
        out.push(value as u8 | 0x80);
        value >>= 7;
    }
    out.push(value as u8);
}

fn put_number(out: &mut Vec<u8>, field: u64, value: u64) {
    put_varint(out, field << 3);
    put_varint(out, value);
}

fn put_data(out: &mut Vec<u8>, field: u64, value: &[u8]) {
    put_varint(out, field << 3 | 2);
    put_varint(out, value.len() as u64);
    out.extend_from_slice(value);
}

enum Attribute {
    Float(f32),
    Int(u64),
    Ints(&'static [u64]),
}
use Attribute::{Float, Int, Ints};

fn tensor(name: &str, shape: &[usize], values: &[u8]) -> Vec<u8> {
    let mut out = Vec::with_capacity(values.len() + 64);
    for size in shape {
        put_number(&mut out, 1, *size as u64);
    }
    put_number(&mut out, 2, 1);
    put_data(&mut out, 8, name.as_bytes());
    put_data(&mut out, 9, values);
    out
}

fn value_info(name: &str, shape: &[usize]) -> Vec<u8> {
    let (mut dims, mut kind, mut typed, mut out) = (vec![], vec![], vec![], vec![]);
    for size in shape {
        let mut dim = Vec::new();
        put_number(&mut dim, 1, *size as u64);
        put_data(&mut dims, 1, &dim);
    }
    put_number(&mut kind, 1, 1);
    put_data(&mut kind, 2, &dims);
    put_data(&mut typed, 1, &kind);
    put_data(&mut out, 1, name.as_bytes());
    put_data(&mut out, 2, &typed);
    out
}

#[derive(Default)]
struct Graph {
    nodes: Vec<Vec<u8>>,
    tensors: Vec<Vec<u8>>,
}

impl Graph {
    fn constant(&mut self, shape: &[usize], values: &[u8]) -> String {
        let name = format!("w{}", self.tensors.len());
        self.tensors.push(tensor(&name, shape, values));
        name
    }

    fn vector(&mut self, variable: &Variable) -> String {
        self.constant(&variable.shape, variable.values)
    }

    /// TensorFlow's order [height, width, a, b] as [b, a, height, width].
    fn kernel(&mut self, variable: &Variable) -> Result<String> {
        let [height, width, a, b] = variable.shape[..] else {
            return Err("checkpoint: not a kernel".into());
        };
        let mut turned = Vec::with_capacity(variable.values.len());
        for b_at in 0..b {
            for a_at in 0..a {
                for spot in 0..height * width {
                    let at = ((spot * a + a_at) * b + b_at) * 4;
                    turned.extend_from_slice(&variable.values[at..at + 4]);
                }
            }
        }
        Ok(self.constant(&[b, a, height, width], &turned))
    }

    fn node(&mut self, kind: &str, inputs: &[&str], attributes: &[(&str, Attribute)]) -> String {
        let output = format!("n{}", self.nodes.len() + 1);
        let mut node = Vec::new();
        for input in inputs {
            put_data(&mut node, 1, input.as_bytes());
        }
        put_data(&mut node, 2, output.as_bytes());
        put_data(&mut node, 4, kind.as_bytes());
        for (name, value) in attributes {
            let mut attribute = Vec::new();
            put_data(&mut attribute, 1, name.as_bytes());
            let kind = match value {
                Float(value) => {
                    put_varint(&mut attribute, 2 << 3 | 5);
                    attribute.extend_from_slice(&value.to_le_bytes());
                    1
                }
                Int(value) => {
                    put_number(&mut attribute, 3, *value);
                    2
                }
                Ints(values) => {
                    for value in *values {
                        put_number(&mut attribute, 8, *value);
                    }
                    7
                }
            };
            put_number(&mut attribute, 20, kind);
            put_data(&mut node, 5, &attribute);
        }
        self.nodes.push(node);
        output
    }

    fn model(self, output: &str) -> Vec<u8> {
        let shape = [1, 2, FRAMES, BINS];
        let size: usize = self.tensors.iter().map(Vec::len).sum();
        let mut graph = Vec::with_capacity(size + 64 * 1024);
        for node in &self.nodes {
            put_data(&mut graph, 1, node);
        }
        put_data(&mut graph, 2, b"spleeter");
        for tensor in self.tensors {
            put_data(&mut graph, 5, &tensor);
        }
        put_data(&mut graph, 11, &value_info("mix", &shape));
        put_data(&mut graph, 12, &value_info(output, &shape));
        let mut operators = Vec::new();
        put_data(&mut operators, 1, b"");
        put_number(&mut operators, 2, 15);
        let mut out = Vec::with_capacity(graph.len() + 64);
        put_number(&mut out, 1, 8);
        put_data(&mut out, 2, b"gelumpe");
        put_data(&mut out, 7, &graph);
        put_data(&mut out, 8, &operators);
        out
    }
}

// ---- Network ---------------------------------------------------------------------------

/// The ONNX file of network `index` of a model with `count` stems.
fn unet(variables: &Checkpoint, index: usize, count: usize) -> Result<Vec<u8>> {
    let elu = count > 2;
    let graph = &mut Graph::default();
    let normalised = |graph: &mut Graph, x: &str, position: usize| -> Result<String> {
        let mut inputs = vec![x.to_string()];
        for part in ["gamma", "beta", "moving_mean", "moving_variance"] {
            let values = variables.get("batch_normalization", index * 12 + position, part)?;
            inputs.push(graph.vector(values));
        }
        let inputs: Vec<&str> = inputs.iter().map(String::as_str).collect();
        Ok(graph.node("BatchNormalization", &inputs, &[("epsilon", Float(1e-3))]))
    };
    let mut skips = Vec::new();
    let mut x = "mix".to_string();
    for level in 0..6 {
        let position = index * 7 + level;
        let kernel = graph.kernel(variables.get("conv2d", position, "kernel")?)?;
        let bias = graph.vector(variables.get("conv2d", position, "bias")?);
        let convolved = graph.node(
            "Conv",
            &[&x, &kernel, &bias],
            &[
                ("strides", Ints(&[2, 2])),
                ("pads", Ints(&[1, 1, 2, 2])),
                ("kernel_shape", Ints(&[5, 5])),
            ],
        );
        if level < 5 {
            x = normalised(graph, &convolved, level)?;
            x = match elu {
                true => graph.node("Elu", &[&x], &[("alpha", Float(1.0))]),
                false => graph.node("LeakyRelu", &[&x], &[("alpha", Float(0.2))]),
            };
            skips.push(convolved);
        } else {
            x = convolved;
        }
    }
    for level in 0..6 {
        let position = index * 6 + level;
        let kernel = graph.kernel(variables.get("conv2d_transpose", position, "kernel")?)?;
        let bias = graph.vector(variables.get("conv2d_transpose", position, "bias")?);
        x = graph.node(
            "ConvTranspose",
            &[&x, &kernel, &bias],
            &[
                ("strides", Ints(&[2, 2])),
                ("pads", Ints(&[1, 1, 2, 2])),
                ("kernel_shape", Ints(&[5, 5])),
            ],
        );
        x = match elu {
            true => graph.node("Elu", &[&x], &[("alpha", Float(1.0))]),
            false => graph.node("Relu", &[&x], &[]),
        };
        x = normalised(graph, &x, 6 + level)?;
        if let Some(skip) = skips.pop() {
            x = graph.node("Concat", &[&skip, &x], &[("axis", Int(1))]);
        }
    }
    let kernel = graph.kernel(variables.get("conv2d", index * 7 + 6, "kernel")?)?;
    let bias = graph.vector(variables.get("conv2d", index * 7 + 6, "bias")?);
    x = graph.node(
        "Conv",
        &[&x, &kernel, &bias],
        &[
            ("dilations", Ints(&[2, 2])),
            ("pads", Ints(&[3, 3, 3, 3])),
            ("kernel_shape", Ints(&[4, 4])),
        ],
    );
    // The model with 5 stems shares the mix out by a softmax over all of them (splitter.rs).
    if count != 5 {
        x = graph.node("Sigmoid", &[&x], &[]);
        x = graph.node("Mul", &[&x, "mix"], &[]);
    }
    Ok(std::mem::take(graph).model(&x))
}

/// The paths of the stems' ONNX files, written from the archive the first time.
pub fn networks(archive: &Path, count: usize) -> Result<Vec<PathBuf>> {
    let beside = |end: String| {
        let mut path = archive.as_os_str().to_owned();
        path.push(end);
        PathBuf::from(path)
    };
    let paths: Vec<PathBuf> = stems(count)
        .iter()
        .map(|stem| beside(format!(".{stem}.onnx")))
        .collect();
    if paths.iter().all(|path| path.is_file()) {
        return Ok(paths);
    }
    let (mut index, mut data) = (Vec::new(), Vec::new());
    let mut packed = tar::Archive::new(GzDecoder::new(File::open(archive).map_err(|_| "missing")?));
    for entry in packed.entries().map_err(|e| e.to_string())? {
        let mut entry = entry.map_err(|e| e.to_string())?;
        let path = entry.path().map_err(|e| e.to_string())?.into_owned();
        let into = match path.file_name().and_then(|name| name.to_str()) {
            Some("model.index") => &mut index,
            Some("model.data-00000-of-00001") => &mut data,
            _ => continue,
        };
        into.reserve_exact(entry.size() as usize);
        entry.read_to_end(into).map_err(|e| e.to_string())?;
    }
    let variables = Checkpoint::read(&index, &data)?;
    for (at, path) in paths.iter().enumerate() {
        let half = path.with_extension("onnx.part");
        fs::write(&half, unet(&variables, at, count)?).map_err(|_| "write")?;
        fs::rename(&half, path).map_err(|_| "write")?;
    }
    Ok(paths)
}
