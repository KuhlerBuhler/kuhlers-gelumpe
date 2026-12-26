#!/usr/bin/env node
/**
 * Check the BLECH copies the patcher makes from known SYSTEM.VSB files once, here, and write their hashes to
 * data/patches/verified.json. The patcher skips the emulator check for exactly these copies (src/patcher.mjs,
 * verifiedReport): same input, same result, same boots. On a slow PC the check takes more than an hour.
 *
 *   npm run verify:patches -- ~/rot/SYSTEM.VSB ~/blau/SYSTEM.VSB ~/hacktribe/SYSTEM.VSB
 *
 * Every file is patched exactly as the page does it (the set for its build, applyPatches) and checked with
 * tools/emu/check.py. Only copies that pass go in, and the list is replaced, so a run after a patch change
 * drops the old results. Only hashes go into the repository, never firmware.
 *
 * A folder instead of a file is the ESX-1's (docs/esx-patcher.md, "Geprüfte Kopien"): its .BFS, .BSS and .BDS, one of
 * each. Its .BSS is patched with the set data/patches/blech-esx.json (or --esx-set) and checked with
 * tools/esx/emu/check.py, the bootloader and the DSP program from the folder. Its entry keys the whole upload, the three
 * files one after the other as the ESX-1's service takes them (ESX_KINDS), before and after; it has no hardware. While
 * there is no set file, the folder gets a note and no entry, and a run that checked nothing leaves the file as it was.
 * Without --merge a run replaces the entries of the device it has results for and keeps the other's (joinResults): the
 * workflow's runs keep the ESX-1's entries, a run on a folder keeps the Electribe 2's.
 *
 *   --merge             keep the entries of other inputs in the file, replace only those of the files checked now
 *   --results FILE...   take the entries from verified.json files of earlier runs instead of checking (the workflow
 *                       .github/workflows/verify-patches.yml joins its three jobs this way)
 *   --cases LIST        check only, write nothing: the start scenarios and the cases of the named modules (check.py
 *                       --cases, comma-separated, empty = --quick, "all" = every case); the workflow's runs on pull
 *                       requests into develop. Entries in verified.json always mean the full check, except those with
 *                       hardware "blue": Hacktribe for the blue gives the same copy as Hacktribe, so its cases run there
 *                       and here only the start scenarios on the blue's flash, whatever --cases says.
 *   --shard I/N --output FILE   run one task partition and write its result, without updating verified.json
 *   --join-shards DIR          validate and combine every partition against this input; --cases still writes nothing
 *   --esx-set FILE      the ESX-1's set instead of data/patches/blech-esx.json; it has to be there
 *
 * A pair that is already in the file with the same set and checks keeps its old date, so a run that changes nothing
 * leaves the file byte for byte as it was.
 */
import { execFileSync, spawnSync } from "node:child_process";
import { existsSync, mkdtempSync, readFileSync, readdirSync, rmSync, statSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import { applyPatches } from "../src/patch.mjs";
import { ESX_KINDS, buildOf, hardwareOf, sha256 } from "../src/firmware.mjs";
import { loadBlechSet, samplerHead, withHead, optionFor, BLECH_SET_URL, BLECH_SYNTH_SET_URL, LANG_DE_URLS, VERIFIED_URL } from "../src/patcher.mjs";
import { pythonEnv } from "./emu/python-env.mjs";
import { loadGate } from "./load-gate.mjs";
import { ensureRuntimePatches } from "./patch/ensure-runtime.mjs";

const root = fileURLToPath(new URL("../", import.meta.url));
await loadGate();
ensureRuntimePatches({ log: message => console.log(message) });
const FORMAT = "gelumpe-verified";
const SHARD_FORMAT = "gelumpe-verification-shard";
/** The ESX-1's set; there is none in the repository yet (docs/esx-patcher.md, "Offen"). */
export const ESX_SET = "data/patches/blech-esx.json";
/** The ids of the ESX-1's sets end in -esx, as the names of its files in data/patches (esxPair holds that). */
const ESX_ID = /-esx$/;
/** An entry of the ESX-1's, by its set. */
export const esxEntry = r => ESX_ID.test(r.set);

const sameCheck = (a, b) => a.input === b.input && a.output === b.output && a.set === b.set && a.checks === b.checks
  && (a.hardware ?? null) === (b.hardware ?? null);
// The same input can stand twice: once checked on the red's flash, once on the blue's (hardware: "blue")
const slot = r => `${r.input}/${r.hardware ?? ""}`;

/**
 * The results to write: `fresh` and, with `merge`, the entries of `old` for other inputs. One entry per input and hardware,
 * sorted by input; a fresh entry that repeats an old one keeps the old date. Without `merge` the entries of `old` go
 * for each device `fresh` has entries of, the Electribe 2's or the ESX-1's (esxEntry); the other device's stay.
 */
export function joinResults(old, fresh, { merge = false } = {}) {
  const replaced = r => !merge && (!fresh.length || fresh.some(f => esxEntry(f) === esxEntry(r)));
  const byInput = new Map(old.filter(r => !replaced(r)).map(r => [slot(r), r]));
  for (const r of fresh) {
    const was = old.find(o => sameCheck(o, r));
    byInput.set(slot(r), was ? { ...r, date: was.date } : r);
  }
  return [...byInput.values()].sort((a, b) => slot(a).localeCompare(slot(b)));
}

export const verifiedText = results => `${JSON.stringify({ format: FORMAT, version: 1, results }, null, 1)}\n`;

/** The results of a verified.json; throws when it is not one. */
export function readResults(text, name = "verified.json") {
  const data = JSON.parse(text);
  if (data?.format !== FORMAT || data.version !== 1 || !Array.isArray(data.results)) throw new Error(`${name}: not a ${FORMAT} file`);
  return data.results;
}

export function parseOptions(argv) {
  const out = { files: [], cases: null, merge: false, fromResults: false, shard: null, output: null, joinShards: null, esxSet: null };
  const options = { "--cases": "cases", "--shard": "shard", "--output": "output", "--join-shards": "joinShards", "--esx-set": "esxSet" };
  const seen = new Set();
  for (let i = 0; i < argv.length; i++) {
    const arg = argv[i];
    if (!arg.startsWith("--")) { out.files.push(arg); continue; }
    if (seen.has(arg)) throw new Error(`repeated option: ${arg}`);
    seen.add(arg);
    if (arg === "--merge") out.merge = true;
    else if (arg === "--results") out.fromResults = true;
    else if (options[arg]) {
      if (argv[i + 1] === undefined || argv[i + 1].startsWith("--")) throw new Error(`${arg} needs a value`);
      out[options[arg]] = argv[++i];
    } else throw new Error(`unknown option: ${arg}`);
  }
  if (!out.files.length) throw new Error("an input file is required");
  if (out.fromResults && (out.cases !== null || out.shard !== null || out.output !== null || out.joinShards !== null)) {
    throw new Error("--results takes complete verified.json files only");
  }
  if (out.shard !== null) {
    const match = /^(\d+)\/(\d+)$/.exec(out.shard);
    if (!match || +match[1] < 1 || +match[1] > +match[2] || +match[2] > 64) throw new Error("--shard needs I/N with 1 <= I <= N <= 64");
    if (!out.output || out.files.length !== 1 || out.joinShards !== null || out.merge) throw new Error("--shard needs one input and --output, without --join-shards or --merge");
  } else if (out.output !== null) throw new Error("--output requires --shard");
  if (out.joinShards !== null && (!out.joinShards || out.files.length !== 1)) throw new Error("--join-shards needs a directory and one input");
  return out;
}

/** The --cases for one input (null = the full check): Hacktribe for the blue only needs the start scenarios. */
export const casesFor = (selected, blue) => blue ? "" : selected;

function validateShard(report) {
  if (report?.format !== "gelumpe-check-shard" || report.version !== 2 || report.passed !== true
    || !/^[a-f0-9]{64}$/.test(report.identity) || !Array.isArray(report.tasks)
    || !Number.isSafeInteger(report.shard?.index) || !Number.isSafeInteger(report.shard?.count)
    || report.shard.index < 1 || report.shard.index > report.shard.count || report.shard.count > 64) {
    throw new Error("not a successful gelumpe-check-shard result");
  }
  return report;
}

export function shardText(report, metadata) {
  return `${JSON.stringify({ format: SHARD_FORMAT, version: 1, ...metadata, report: validateShard(report) })}\n`;
}

export function shardReport(text, expected) {
  const data = JSON.parse(text);
  if (data?.format !== SHARD_FORMAT || data.version !== 1) throw new Error("not a verification shard file");
  for (const key of ["input", "output", "set", "hardware", "source"]) {
    if ((data[key] ?? null) !== (expected[key] ?? null)) throw new Error(`shard ${key} does not match this check`);
  }
  return validateShard(data.report);
}

function shardFiles(dir) {
  return readdirSync(dir, { withFileTypes: true }).flatMap(e => e.isDirectory() ? shardFiles(join(dir, e.name))
    : e.isFile() && e.name.endsWith(".json") ? [join(dir, e.name)] : []).sort();
}

/** The ESX-1's three files in a folder, one of each by its extension, in the order of an upload (ESX_KINDS). */
export function esxFiles(folder) {
  const names = readdirSync(folder).filter(name => statSync(join(folder, name)).isFile());
  return Object.fromEntries(ESX_KINDS.map(kind => {
    const found = names.filter(name => name.toUpperCase().endsWith(`.${kind}`));
    if (found.length !== 1) throw new Error(`${folder}: needs one .${kind} file, found ${found.length ? found.join(", ") : "none"}`);
    return [kind, new Uint8Array(readFileSync(join(folder, found[0])))];
  }));
}

const upload = (files, bss) => new Uint8Array(Buffer.concat(ESX_KINDS.map(kind => kind === "BSS" ? bss : files[kind])));

/**
 * The ESX-1's pair for a folder, patched as the page patches its .BSS: the files, applyPatches' result and the entry's
 * keys, the SHA-256 of the whole upload before and after. `setPath` is the set, by default ESX_SET; null, with a note,
 * while that one is not there. A set given by name has to be there, as the Electribe 2's.
 */
export async function esxPair(folder, setPath = null, log = console.log) {
  if (setPath === null && !existsSync(resolve(root, ESX_SET))) {
    log(`${folder}: no set for the ESX-1 (${resolve(root, ESX_SET)}), so no check and no entry`);
    return null;
  }
  const files = esxFiles(folder);
  const set = await loadBlechSet(url => JSON.parse(readFileSync(resolve(root, url), "utf8")), setPath ?? resolve(root, ESX_SET));
  if (!ESX_ID.test(set.id)) throw new Error(`the ESX-1's set ${set.id} needs an id that ends in -esx, which tells its entries in ${VERIFIED_URL}`);
  const res = await applyPatches(files.BSS, set.patches);
  const metadata = res.ok ? { input: await sha256(upload(files, files.BSS)), output: await sha256(upload(files, res.bytes)), set: set.id } : null;
  return { files, res, metadata };
}

async function check(files, selected = null, options = {}) {
  const { python, command } = pythonEnv();
  const readJson = url => JSON.parse(readFileSync(join(root, url), "utf8"));
  const span = ([at, n]) => `0x${at.toString(16)}:${n}`;
  const work = mkdtempSync(join(tmpdir(), "gelumpe-verify-"));
  const results = [];
  let failed = 0;
  let skipped = 0;

  /**
   * check.py (`script`) on the original and the patched image, written to the work folder: the entry, which goes into
   * the results, or null after a shard or when the copy did not pass (counted in `failed`).
   */
  const verify = async ({ file, label, script, ext, base, res, metadata, extra, cases }) => {
    const basePath = join(work, `base.${ext}`);
    const patchedPath = join(work, `patched.${ext}`);
    writeFileSync(basePath, base);
    writeFileSync(patchedPath, res.bytes);
    if (options.shard || options.joinShards) metadata.source = execFileSync("git", ["rev-parse", "HEAD"], { cwd: root, encoding: "utf8" }).trim();
    let mode = options.shard ? ["--shard", options.shard] : [];
    if (options.joinShards) {
      const parts = shardFiles(resolve(options.joinShards));
      if (!parts.length) throw new Error("no shard results to join");
      mode = ["--join", ...parts.map((file, index) => {
        const path = join(work, `shard-${index}.json`);
        writeFileSync(path, JSON.stringify(shardReport(readFileSync(file, "utf8"), metadata)));
        return path;
      })];
    }
    const args = [join(root, script), "--base", basePath, "--patched", patchedPath, ...extra,
      ...res.allow.flatMap(s => ["--allow", span(s)]), ...res.allowCode.flatMap(s => ["--allow-code", span(s)]),
      ...(cases === null || cases === "all" ? [] : ["--cases", cases]), ...mode];
    console.log(`${file}: ${label}, checking${cases === null ? "" : ` (cases: ${cases || "none"})`} ...`);
    const run = spawnSync(...command(python, args), { encoding: "utf8", maxBuffer: 64 * 1024 * 1024, stdio: ["ignore", "pipe", "inherit"] });
    let report = null;
    try { report = JSON.parse(run.stdout); } catch { /* reported below */ }
    if (options.shard && run.status === 0) {
      writeFileSync(resolve(options.output), shardText(report, metadata));
      console.log(`${options.output}: shard ${options.shard}, no complete verification written`);
      return null;
    }
    if (run.status !== 0 || !report?.ok || !Array.isArray(report.checks)) {
      // a shard report carries its checks per task, a full report in checks
      const checks = report?.checks ?? report?.tasks?.flatMap(t => [t.result].flat()).filter(c => typeof c?.id === "string");
      const bad = checks?.filter(c => c.ok === false).map(c => `${c.id} (${JSON.stringify(c.detail)})`);
      const named = bad?.length ? bad : [`check.py ended with ${run.status}`];
      console.error(`${file}: not passed: ${named.join(", ")}`);
      failed++;
      return null;
    }
    const { source: _, ...pair } = metadata;
    const entry = { ...pair, checks: report.checks.length, date: new Date().toISOString().slice(0, 10) };
    console.log(`${file}: ${entry.checks} checks passed, ${entry.input.slice(0, 8)} -> ${entry.output.slice(0, 8)}`);
    results.push(entry);
    return entry;
  };

  try {
    for (const file of files) {
      if (statSync(resolve(file)).isDirectory()) {
        const pair = await esxPair(resolve(file), options.esxSet ? resolve(options.esxSet) : null);
        if (!pair) {
          skipped++;
          continue;
        }
        if (!pair.res.ok) {
          console.error(`${file}: ${pair.res.reasons.join(" ")}`);
          failed++;
          continue;
        }
        await verify({ file, label: "esx", script: "tools/esx/emu/check.py", ext: "bss", base: pair.files.BSS, res: pair.res,
          metadata: pair.metadata, extra: ["--fw-dir", resolve(file)], cases: selected });
        continue;
      }
      const dropped = readFileSync(resolve(file));
      const build = buildOf(dropped);
      // Hacktribe for the blue: the page patches it with the Sampler head and checks it on the blue's flash
      const blue = build === "hacktribe" && hardwareOf(dropped) === "blue";
      const input = blue ? samplerHead(dropped) : dropped;
      const cases = casesFor(selected, blue);
      const set = await loadBlechSet(readJson, build === "synth" ? BLECH_SYNTH_SET_URL : BLECH_SET_URL);
      const res = await applyPatches(input, set.patches);
      if (!res.ok) {
        console.error(`${file}: ${res.reasons.join(" ")}`);
        failed++;
        continue;
      }
      // lang-de is optional and not in verified.json, but its effect names lie in the DSP stream: its copy gets the static
      // dsp_stream check (tools/emu/stage2_memory_check.py, the same as check.py's) once per input
      const langDe = options.shard ? null : optionFor(LANG_DE_URLS.map(readJson), build);
      if (langDe) {
        const de = await applyPatches(input, [...set.patches, langDe]);
        const basePath = join(work, "base.vsb");
        const dePath = join(work, "patched-de.vsb");
        writeFileSync(basePath, input);
        if (de.ok) writeFileSync(dePath, de.bytes);
        const run = de.ok && spawnSync(...command(python, [join(root, "tools/emu/stage2_memory_check.py"), "--base", basePath, "--patched", dePath]), { encoding: "utf8" });
        if (!de.ok || run.status !== 0) {
          console.error(`${file}: with lang-de not passed: ${de.ok ? (run.stdout || run.stderr).trim() : de.reasons.join(" ")}`);
          failed++;
          continue;
        }
        console.log(`${file}: with lang-de dsp_stream passed`);
      }
      const entry = await verify({ file, label: `${build}${blue ? " for the blue" : ""}`, script: "tools/emu/check.py", ext: "vsb",
        base: input, res, metadata: { input: await sha256(input), output: await sha256(res.bytes), set: set.id, ...(blue ? { hardware: "blue" } : {}) },
        extra: blue ? ["--hardware", "blue"] : [], cases });
      // Korg's red file with hacktribe-2.patch for the blue is the same copy with the blue head; the emulator runs only what
      // follows the head, and the header check compares the heads of input and result, so this check stands for it too
      if (entry && blue) results.push({ ...entry, input: await sha256(dropped), output: await sha256(withHead(res.bytes, "blue")) });
    }
  } finally {
    rmSync(work, { recursive: true, force: true });
  }
  return { results, failed, skipped };
}

async function main(argv) {
  const options = parseOptions(argv);
  const { files, cases, merge, fromResults } = options;
  if (cases !== null || options.shard) {
    const { failed, skipped } = await check(files, cases, options);
    if (failed) {
      console.error(`${failed} file(s) did not pass.`);
      process.exit(1);
    }
    console.log(skipped === files.length ? `nothing checked, ${VERIFIED_URL} left as it was`
      : `all passed; a partial check writes nothing to ${VERIFIED_URL}`);
    return;
  }
  const { results, failed, skipped = 0 } = fromResults
    ? { results: files.flatMap(f => readResults(readFileSync(resolve(f), "utf8"), f)), failed: 0 }
    : await check(files, null, options);
  if (failed) {
    console.error(`${failed} file(s) did not pass, ${VERIFIED_URL} left as it was.`);
    process.exit(1);
  }
  if (skipped && !results.length) {
    console.log(`nothing checked, ${VERIFIED_URL} left as it was`);
    return;
  }
  const path = join(root, VERIFIED_URL);
  const old = existsSync(path) ? readResults(readFileSync(path, "utf8"), VERIFIED_URL) : [];
  const joined = joinResults(old, results, { merge });
  writeFileSync(path, verifiedText(joined));
  console.log(`${VERIFIED_URL}: ${joined.length} copies`);
}

if (process.argv[1] === fileURLToPath(import.meta.url)) await main(process.argv.slice(2));
