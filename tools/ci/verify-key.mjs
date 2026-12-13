#!/usr/bin/env node
/**
 * The key of one patch check: a hash over everything the check is made of at a commit, and what it checks. Two commits
 * with the same key run the same check on the same files, so .github/workflows/verify-patches.yml keeps a marker under
 * this key once a check passed and skips the next check with the same key (a push that changed only the page, a merge
 * of develop that brought nothing the check reads).
 *
 *   node tools/ci/verify-key.mjs <commit> <full> <cases>      prints the key, 64 hex digits
 *
 * The files are the workflow's `paths:` filter (workflowPaths in verify-scope.mjs, the same list that lets a pull request
 * skip the check altogether) and the lock files of the tools it installs. Their content comes from git (blob ids), so the
 * key needs no checkout of the files themselves. A path the filter does not take changes no patched copy and no check;
 * the firmware inputs are pinned by their SHA-256 in src/patcher.mjs, which the filter takes.
 */
import { execFileSync } from "node:child_process";
import { createHash } from "node:crypto";
import { fileURLToPath } from "node:url";
import { workflowPaths } from "./verify-scope.mjs";

/** Bump to make every marker unreachable (a change to what the key leaves out, e.g. the runner's tools). */
export const VERSION = "verify-key-v1";

/** Files outside the filter that still change what the check runs: the installed Node and Python packages. */
export const EXTRA = ["package-lock.json", "package.json", "tools/emu/requirements.txt"];

/** The key from `git ls-tree -r` lines ("mode type blob\tpath") of a commit. */
export function verifyKey(tree, { full, cases }, relevant = workflowPaths()) {
  if (typeof full !== "boolean" || typeof cases !== "string") throw new Error("full must be boolean and cases a string");
  const entries = tree.split("\0").filter(Boolean).map(line => {
    const tab = line.indexOf("\t");
    return [line.slice(tab + 1), line.slice(0, tab)];
  }).filter(([path]) => relevant(path) || EXTRA.includes(path)).sort(([a], [b]) => (a < b ? -1 : a > b ? 1 : 0));
  if (!entries.length) throw new Error("no file of the check in the tree");
  const h = createHash("sha256");
  h.update(`${VERSION}\0full=${full}\0cases=${cases}\0`);
  for (const [path, meta] of entries) h.update(`${meta}\t${path}\0`);
  return h.digest("hex");
}

if (process.argv[1] === fileURLToPath(import.meta.url)) {
  const [commit, full, cases = "all"] = process.argv.slice(2);
  if (!commit || !["true", "false"].includes(full)) throw new Error("usage: verify-key.mjs <commit> <true|false> <cases>");
  const tree = execFileSync("git", ["ls-tree", "-r", "-z", commit], { encoding: "utf8", maxBuffer: 256 * 1024 * 1024 });
  console.log(verifyKey(tree, { full: full === "true", cases }));
}
