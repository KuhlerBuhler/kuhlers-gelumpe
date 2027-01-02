#!/usr/bin/env node
/**
 * Short commands for what repeats all day while working on this repository (AGENTS.md, "Short commands").
 * It starts no tests: those keep their own entry points.
 */
import { spawnSync } from "node:child_process";
import { existsSync, symlinkSync } from "node:fs";
import { dirname, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";

const USAGE = `node tools/gel.mjs <command>

  pr N                     state of a pull request and every check that is not green
  log N [lines]            the lines around the errors of its red checks (default 40 per check)
  search QUESTION [-n 5]   ask the grepai index where or how something works, one line per hit
  worktree BRANCH          new worktree from origin/develop under .claude/worktrees, ready to work in
  build IN.VSB OUT.VSB [--blue] [--beta X.Y.Z] [options of tools/patch/apply.mjs]
                           runtime patches and the BLECH set in one go, prints the check command`;

const ROOT = resolve(dirname(fileURLToPath(import.meta.url)), "..");
const GREEN = new Set(["SUCCESS", "SKIPPED", "NEUTRAL"]);
const VERSION_FILES = ["data/patches/blech-version.json", "data/patches/blech-version-synth.json"];

/** What a check ended with; "" while it runs. */
export const outcome = check => (check.conclusion || check.state || "").toUpperCase();

/** A check that ran again counts once, with its last run. */
export function lastRuns(checks) {
  const last = new Map();
  for (const check of [...checks].sort((a, b) => (a.startedAt ?? "").localeCompare(b.startedAt ?? ""))) {
    last.set(`${check.workflowName ?? ""}/${check.name ?? check.context}`, check);
  }
  return [...last.values()];
}

/** The lines around each error of a job log, without time stamps and colours. */
export function errorLines(log, limit = 40) {
  const lines = log.split("\n").map(line => line.replace(/^\uFEFF?\d{4}-\d\d-\d\dT\S+Z ?/, "").replace(/\x1b\[[\d;]*m/g, "").trimEnd());
  const keep = new Set();
  lines.forEach((line, i) => {
    if (!/^\s*not ok |^##\[error\]|AssertionError|Traceback|panicked at|^error(\[|:)/.test(line)) return;
    for (let j = Math.max(0, i - 2); j < Math.min(lines.length, i + 8); j++) keep.add(j);
  });
  return [...keep].sort((a, b) => a - b).slice(0, limit).map(i => lines[i].slice(0, 220));
}

function read(program, args, cwd = ROOT) {
  const run = spawnSync(program, args, { cwd, encoding: "utf8", maxBuffer: 1 << 28 });
  if (run.error?.code === "ENOENT") throw new Error(`${program} is not installed.`);
  if (run.status !== 0) throw new Error((run.stderr || run.stdout || `${program} failed`).trim().slice(0, 600));
  return run.stdout;
}

function show(program, args, cwd = ROOT) {
  const run = spawnSync(program, args, { cwd, stdio: "inherit" });
  if (run.status !== 0) throw new Error(`${program} ${args[0]} failed.`);
}

function pullRequest(number) {
  if (!/^\d+$/.test(number ?? "")) throw new Error("Which pull request? Give its number.");
  const pr = JSON.parse(read("gh", ["pr", "view", number, "--json", "state,isDraft,mergeStateStatus,title,statusCheckRollup"]));
  return { ...pr, checks: lastRuns(pr.statusCheckRollup) };
}

const commands = {
  pr([number]) {
    const { state, isDraft, mergeStateStatus, title, checks } = pullRequest(number);
    const open = checks.filter(check => !GREEN.has(outcome(check)));
    console.log(`#${number} ${state}${isDraft ? " draft" : ""} ${mergeStateStatus}  ${title}\n${checks.length - open.length} of ${checks.length} checks green`);
    for (const check of open) console.log(`  ${outcome(check) || "RUNNING"}  ${check.name ?? check.context}`);
  },

  log([number, lines]) {
    const red = pullRequest(number).checks.filter(check => outcome(check) === "FAILURE");
    if (!red.length) console.log("No red check.");
    for (const check of red) {
      const job = /\/job\/(\d+)/.exec(check.detailsUrl ?? "")?.[1];
      console.log(`== ${check.name ?? check.context}`);
      if (job) console.log(errorLines(read("gh", ["api", "--allow-escape-sequences", `repos/{owner}/{repo}/actions/jobs/${job}/logs`]), Number(lines) || 40).join("\n"));
    }
  },

  search(args) {
    const at = args.indexOf("-n"), limit = at < 0 ? "5" : args.splice(at, 2)[1];
    if (!args.length) throw new Error("Ask a question, in English.");
    const found = JSON.parse(read("grepai", ["search", args.join(" "), "--json", "--limit", limit]));
    for (const hit of Array.isArray(found) ? found : found.results ?? []) {
      const first = (hit.content ?? "").split("\n").find(line => /\w{3}/.test(line) && !line.startsWith("File:")) ?? "";
      console.log(`${hit.file_path}:${hit.start_line}-${hit.end_line}  ${first.trim().slice(0, 110)}`);
    }
  },

  worktree([branch]) {
    if (!/^[\w.-]+\/[\w./-]+$/.test(branch ?? "")) throw new Error("Give the new branch with its kind, such as feat/new-effect.");
    const main = dirname(resolve(ROOT, read("git", ["rev-parse", "--git-common-dir"]).trim()));
    const dir = join(main, ".claude/worktrees", branch.split("/").slice(1).join("-"));
    read("git", ["fetch", "-q", "origin", "develop"]);
    read("git", ["worktree", "add", "-q", "--no-track", "-b", branch, dir, "origin/develop"]);
    for (const shared of ["node_modules", "tools/emu/.venv"]) {
      if (existsSync(join(main, shared)) && !existsSync(join(dir, shared))) symlinkSync(join(main, shared), join(dir, shared));
    }
    show("node", ["tools/patch/ensure-runtime.mjs"], dir);
    console.log(dir);
  },

  build([from, to, ...rest]) {
    if (!from || !to) throw new Error("Give the original SYSTEM.VSB and the file to write.");
    const blue = rest.includes("--blue"), at = rest.indexOf("--beta");
    const beta = at < 0 ? null : rest.splice(at, 2)[1];
    if (at >= 0 && !/^\d+\.\d+\.\d+$/.test(beta ?? "")) throw new Error("--beta needs a version such as 1.5.0.");
    if (beta && read("git", ["status", "--porcelain", "--", ...VERSION_FILES])) throw new Error("The version patches have changes of their own, commit them first.");
    show("node", ["tools/patch/ensure-runtime.mjs", "--force"]);
    try {
      if (beta) show("node", ["tools/patch/blech_version.mjs", beta, "--beta"]);
      const set = `data/patches/blech${blue ? "-synth" : ""}.json`;
      show("node", ["tools/patch/apply.mjs", "--vsb", resolve(from), "--set", set, ...rest.filter(arg => arg !== "--blue"), "--out", resolve(to)]);
    } finally {
      if (beta) read("git", ["restore", "--", ...VERSION_FILES]);
    }
  },
};

if (process.argv[1] && resolve(process.argv[1]) === fileURLToPath(import.meta.url)) {
  const [name, ...args] = process.argv.slice(2);
  if (!Object.hasOwn(commands, name ?? "")) {
    console.log(USAGE);
    process.exitCode = name && name !== "help" && name !== "-h" ? 1 : 0;
  } else {
    try { commands[name](args); } catch (error) { console.error(error.message); process.exitCode = 1; }
  }
}
