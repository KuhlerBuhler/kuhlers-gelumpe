#!/usr/bin/env node
/**
 * Write the source archive of the Unicorn the apps ship; the GPL wants it offered next to them.
 *
 *   node tools/emu/unicorn-source.mjs FOLDER      FOLDER/unicorn-<version>-source.tar.gz
 *
 * Needs git and network. The pinned commit (bundle-files.json) stands for the content.
 */
import { spawnSync } from "node:child_process";
import { mkdirSync, mkdtempSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { join, resolve } from "node:path";
import { unicorn } from "./bundle-files.mjs";

if (!process.argv[2]) {
  console.error("Aufruf: node tools/emu/unicorn-source.mjs <Ordner>");
  process.exit(1);
}
const folder = resolve(process.argv[2]);
const file = join(folder, `unicorn-${unicorn.version}-source.tar.gz`);
mkdirSync(folder, { recursive: true });
const clone = mkdtempSync(join(tmpdir(), "unicorn-source-"));
const git = (...args) => {
  const r = spawnSync("git", ["-C", clone, ...args], { stdio: ["ignore", "ignore", "inherit"] });
  if (r.error || r.status !== 0) throw new Error(`git ${args[0]} schlug fehl${r.error ? `: ${r.error.message}` : ""}`);
};
try {
  git("init", "-q");
  git("fetch", "-q", "--depth", "1", "https://github.com/unicorn-engine/unicorn", unicorn.commit);
  git("archive", "--format=tar.gz", `--prefix=unicorn-${unicorn.version}/`, "-o", file, unicorn.commit);
} finally {
  rmSync(clone, { recursive: true, force: true });
}
console.log(file);
