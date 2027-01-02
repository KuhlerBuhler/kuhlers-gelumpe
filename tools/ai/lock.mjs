#!/usr/bin/env node
// Writes data/ai-models.json: every file the Stem Extractor and Sample Generator load on the user's computer, with its address,
// size and SHA-256. The app loads nothing that is not in there (src-tauri/src/ai/). Run it after changing a version
// below: node tools/ai/lock.mjs
//
// The numbers come from the publishers: PyPI's metadata for the wheels, the release's SHA256SUMS for Python, Spleeter's
// checksum.json, the LFS hashes of the Hugging Face repository. The small source files of stable-audio-3 and the part of
// the Android package the phone loads are read and hashed here.

import { createHash } from "node:crypto";
import { writeFileSync } from "node:fs";

const PYTHON = { version: "3.12.16", release: "20261215" };
const SA3 = {
  repo: "stabilityai/stable-audio-3-optimized",
  revision: "30cb2644da54bfa63275d1bc7f1fa67fc718680f",
  source: "4007b6f2987bcb760626c2b4ae3e3541753984e9",
};
const SPLEETER = "v1.4.0";

const PLATFORMS = {
  "macos-aarch64": { triple: "aarch64-apple-darwin", wheel: /macosx_\d+_\d+_(arm64|universal2)\.whl$/ },
  "macos-x86_64": { triple: "x86_64-apple-darwin", wheel: /macosx_\d+_\d+_(x86_64|universal2)\.whl$/ },
  "windows-x86_64": { triple: "x86_64-pc-windows-msvc", wheel: /win_amd64\.whl$/ },
  "linux-x86_64": { triple: "x86_64-unknown-linux-gnu", wheel: /manylinux[^/]*_x86_64\.whl$/ },
};

// The phone runs the networks without Python (src-tauri/src/ai/splitter.rs, generator.rs) and needs one library of each package.
const ANDROID = {
  onnx: { name: "onnxruntime", version: "1.32.0", library: "jni/arm64-v8a/libonnxruntime.so",
    url: "https://repo1.maven.org/maven2/com/microsoft/onnxruntime/onnxruntime-android/1.32.0/onnxruntime-android-1.32.0.aar" },
  "litert-app": { name: "litert", version: "2.5.0", library: "jni/arm64-v8a/libLiteRt.so",
    url: "https://dl.google.com/dl/android/maven2/com/google/ai/edge/litert/litert/2.5.0/litert-2.5.0.aar" },
};

const NUMPY = ["numpy", "2.5.5"];
const LITERT = [
  ["ai-edge-litert", "2.5.0"], NUMPY, ["sentencepiece", "0.2.3"], ["ml-dtypes", "0.7.0"], ["protobuf", "7.37.1"],
  ["flatbuffers", "26.12.11"], ["typing-extensions", "4.16.0"], ["tqdm", "4.70.2"],
];
// The packages of each engine per platform. ONNX Runtime 1.23.2 is the last one with an Intel Mac wheel.
const ENGINES = {
  onnx: {
    "macos-aarch64": [["onnxruntime", "1.32.0"], NUMPY],
    "macos-x86_64": [["onnxruntime", "1.23.2"], NUMPY],
    "windows-x86_64": [["onnxruntime", "1.32.0"], NUMPY],
    "linux-x86_64": [["onnxruntime", "1.32.0"], NUMPY],
  },
  mlx: {
    "macos-aarch64": [["mlx", "0.33.0"], ["mlx-metal", "0.33.0"], NUMPY, ["sentencepiece", "0.2.3"]],
  },
  litert: { "macos-aarch64": LITERT, "windows-x86_64": LITERT, "linux-x86_64": LITERT },
};

const get = async (url, as = "json") => {
  const answer = await fetch(url);
  if (!answer.ok) throw new Error(`${url}: ${answer.status}`);
  return answer[as]();
};

const macVersion = name => Number(/macosx_(\d+)_/.exec(name)?.[1] || 0);

/** The wheel of a package for a platform; on the Mac the one that runs on the oldest system. */
async function wheel([name, version], platform) {
  const { urls } = await get(`https://pypi.org/pypi/${name}/${version}/json`);
  const fits = urls.filter(({ filename }) => /-(cp312-cp312|cp3\d+-abi3|py3-none|py2\.py3-none)-/.test(filename) &&
    (filename.endsWith("-any.whl") || PLATFORMS[platform].wheel.test(filename)));
  fits.sort((a, b) => a.filename.endsWith("-any.whl") - b.filename.endsWith("-any.whl") ||
    macVersion(a.filename) - macVersion(b.filename));
  if (!fits.length) throw new Error(`${name} ${version}: no wheel for ${platform}`);
  const { filename, url, size, digests } = fits[0];
  return { path: `packs/${filename}`, url, size, sha256: digests.sha256 };
}

async function python() {
  const base = `https://github.com/astral-sh/python-build-standalone/releases/download/${PYTHON.release}`;
  const sums = new Map((await get(`${base}/SHA256SUMS`, "text")).trim().split("\n").map(line => line.split(/\s+/).reverse()));
  const files = {};
  for (const [platform, { triple }] of Object.entries(PLATFORMS)) {
    const name = `cpython-${PYTHON.version}+${PYTHON.release}-${triple}-install_only_stripped.tar.gz`;
    const url = `${base}/${encodeURIComponent(name)}`;
    const head = await fetch(url, { method: "HEAD" });
    if (!head.ok || !sums.has(name)) throw new Error(`${name}: ${head.status}`);
    files[platform] = { path: `packs/${name}`, url, size: Number(head.headers.get("content-length")), sha256: sums.get(name) };
  }
  return files;
}

/** Bytes `from` to `to` (without it) of an address. */
async function part(url, from, to) {
  const answer = await fetch(url, { headers: { Range: `bytes=${from}-${to - 1}` } });
  if (answer.status !== 206) throw new Error(`${url}: ${answer.status} for a part`);
  return Buffer.from(await answer.arrayBuffer());
}

/** Where a library for the phone lies in its package, a ZIP file: the packed bytes without the ZIP's own headers. */
async function androidLibrary({ name: title, version, library, url }) {
  const head = await fetch(url, { method: "HEAD" });
  const length = Number(head.headers.get("content-length"));
  if (!head.ok || !length) throw new Error(`${url}: ${head.status}`);
  const end = await part(url, Math.max(length - 65536, 0), length);
  const name = end.indexOf(library, end.indexOf("PK\x01\x02", 0, "latin1"));
  const entry = name - 46;
  if (name < 0 || end.readUInt32LE(entry) !== 0x02014b50 || end.readUInt16LE(entry + 10) !== 8) throw new Error(`${library}: not in the package`);
  const size = end.readUInt32LE(entry + 20);
  const local = end.readUInt32LE(entry + 42);
  const header = await part(url, local, local + 30);
  const offset = local + 30 + header.readUInt16LE(26) + header.readUInt16LE(28);
  const sha256 = createHash("sha256").update(await part(url, offset, offset + size)).digest("hex");
  return { path: `packs/${title}-${version}-android-arm64.deflate`, url, offset, size, sha256 };
}

async function engines() {
  const out = {};
  for (const [engine, platforms] of Object.entries(ENGINES)) {
    out[engine] = {};
    for (const [platform, packages] of Object.entries(platforms)) {
      const files = [];
      for (const each of packages) files.push(await wheel(each, platform));
      const mac = platform.startsWith("macos") ? { minOs: Math.max(...files.map(file => macVersion(file.path))) } : {};
      out[engine][platform] = { ...mac, files };
    }
  }
  for (const [engine, library] of Object.entries(ANDROID)) (out[engine] ??= {})["android-aarch64"] = { files: [await androidLibrary(library)] };
  return out;
}

async function spleeter() {
  const sums = await get(`https://github.com/deezer/spleeter/releases/download/${SPLEETER}/checksum.json`);
  const models = [];
  for (const [count, stems, ram] of [
    [2, ["vocals", "accompaniment"], 4],
    [4, ["vocals", "drums", "bass", "other"], 4],
    [5, ["vocals", "piano", "drums", "bass", "other"], 8],
  ]) {
    const url = `https://github.com/deezer/spleeter/releases/download/${SPLEETER}/${count}stems.tar.gz`;
    const head = await fetch(url, { method: "HEAD" });
    if (!head.ok) throw new Error(`${url}: ${head.status}`);
    models.push({
      id: `stems-${count}`, tool: "stems", stems, ram,
      variants: [{
        engine: "onnx",
        files: { model: { path: `spleeter/${SPLEETER}/${count}stems.tar.gz`, url, size: Number(head.headers.get("content-length")), sha256: sums[`${count}stems`] } },
      }],
    });
  }
  return models;
}

async function stableAudio() {
  const tree = new Map((await get(`https://huggingface.co/api/models/${SA3.repo}/tree/${SA3.revision}?recursive=true`))
    .map(entry => [entry.path, entry]));
  const weight = path => {
    const entry = tree.get(path);
    if (!entry?.lfs) throw new Error(`${path}: not in ${SA3.repo}`);
    return { path: `sa3/${SA3.revision.slice(0, 8)}/${path}`, url: `https://huggingface.co/${SA3.repo}/resolve/${SA3.revision}/${path}`, size: entry.lfs.size, sha256: entry.lfs.oid };
  };
  const source = async path => {
    const url = `https://raw.githubusercontent.com/Stability-AI/stable-audio-3/${SA3.source}/${path}`;
    const bytes = Buffer.from(await get(url, "arrayBuffer"));
    return { path: `sa3/src-${SA3.source.slice(0, 8)}/${path.split("/").pop()}`, url, size: bytes.length, sha256: createHash("sha256").update(bytes).digest("hex") };
  };
  // The licence asks that a copy of it and of the notice lies with the model.
  const paper = async path => {
    const url = `https://huggingface.co/${SA3.repo}/resolve/${SA3.revision}/${path}`;
    const bytes = Buffer.from(await get(url, "arrayBuffer"));
    return { path: `sa3/${SA3.revision.slice(0, 8)}/${path}`, url, size: bytes.length, sha256: createHash("sha256").update(bytes).digest("hex") };
  };
  const papers = { licence: await paper("LICENSE.md"), notice: await paper("NOTICE"), gemma: await paper("LICENSE_GEMMA.md") };
  const mlx = async (dit, model, decoder) => ({
    pipeline: await source("optimized/mlx/models/defs/sa3_pipeline.py"),
    encoder: await source("optimized/mlx/models/defs/t5gemma_mlx.py"),
    sampler: await source(`optimized/mlx/models/defs/${model}.py`),
    decoder: await source(`optimized/mlx/models/defs/same_${decoder}_decoder.py`),
    dit: weight(`MLX/dit_${dit}_f16.npz`),
    same: weight(`MLX/same_${decoder}_decoder_f32.npz`),
    t5: weight("MLX/t5gemma_f16.npz"),
  });
  const litert = async (dit, decoder) => ({
    pipeline: await source("optimized/tflite/models/defs/tflite_pipeline.py"),
    sampler: await source("optimized/tflite/scripts/rung_dit.py"),
    decoder: await source("optimized/tflite/scripts/rung_decoder.py"),
    dit: weight(`tflite/sa3-${dit}/dit_fp32.tflite`),
    same: weight(`tflite/same-${decoder}/dec_w8a8.tflite`),
    t5: weight("tflite/t5gemma/encoder_fp16.tflite"),
    tokenizer: weight("tokenizer.model"),
  });
  // What the engines write beside the files: their weights in another order, and on the phone the shorter text encoder.
  const MADE_ON_PHONE = 1_010_000_000;
  const phone = dit => ({
    engine: "litert-app", ram: 4, room: MADE_ON_PHONE,
    files: {
      dit: weight(`tflite/sa3-${dit}/dit_w8a8.tflite`),
      same: weight("tflite/same-s/dec_w8a8.tflite"),
      t5: weight("tflite/t5gemma/encoder_fp16.tflite"),
      tokenizer: weight("tokenizer.model"),
      ...papers,
    },
  });
  const model = async (id, [mlxName, mlxModel, tfliteName, decoder], ram, more = []) => ({
    id, tool: "samples", ram, licence: "stability",
    variants: [
      { engine: "mlx", files: { ...await mlx(mlxName, mlxModel, decoder), ...papers } },
      { engine: "litert", room: weight(`tflite/sa3-${tfliteName}/dit_fp32.tflite`).size, files: { ...await litert(tfliteName, decoder), ...papers } },
      ...more,
    ],
  });
  return [
    await model("sound-sfx", ["sm-sfx", "dit_mlx", "sm-sfx", "s"], 8, [phone("sm-sfx")]),
    await model("sound-music", ["sm-music", "dit_mlx", "sm-music", "s"], 8),
    await model("sound-medium", ["medium", "dit_mlx_medium", "m", "l"], 16),
  ];
}

const lock = { python: await python(), engines: await engines(), models: [...await spleeter(), ...await stableAudio()] };
writeFileSync(new URL("../../data/ai-models.json", import.meta.url), `${JSON.stringify(lock, null, 1)}\n`);
const sum = files => Math.round(Object.values(files).reduce((all, file) => all + file.size, 0) / 1e6);
for (const [engine, platforms] of Object.entries(lock.engines))
  for (const [platform, pack] of Object.entries(platforms)) console.log(engine, platform, `${sum(pack.files)} MB`, pack.minOs ? `macOS ${pack.minOs}+` : "");
for (const each of lock.models) for (const { engine, files } of each.variants) console.log(each.id, engine, `${sum(files)} MB`);
