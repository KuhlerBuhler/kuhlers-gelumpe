#!/usr/bin/env node
/**
 * Assemble the static site into dist/, the frontend the app (Tauri) ships.
 *
 * Same layout as tools/serve.mjs. Only what the page needs goes in: no
 * tests, no tools, and never a firmware image.
 */
import { cpSync, mkdirSync, rmSync, readdirSync, statSync, readFileSync, writeFileSync } from "node:fs";
import { dirname, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import { ROUTES } from "./site-routes.mjs";
import { accountConfigFromEnv } from "../src/account-config.mjs";
import { ensureRuntimePatches } from "./patch/ensure-runtime.mjs";
import { writeSeoFiles } from "./site-seo.mjs";
import { analyticsBuildConfig } from "./analytics-config.mjs";

const ROOT = resolve(dirname(fileURLToPath(import.meta.url)), "..");
const DIST = join(ROOT, "dist");
const version = JSON.parse(readFileSync(join(ROOT, "package.json"), "utf8")).version;
const analytics = analyticsBuildConfig(process.env, version);
// Korg data never goes out, whatever ends up in the working tree.
const FORBIDDEN = /\.(vsb|syx|e2sallpat|e2spat|all|wav|aif|aiff)$/i;
// Node-only modules stay out of the page, and so do the design system's own
// documents: COMPONENTS.md is an overview of every component, which is what
// the editor must not publish. Of assets/blechy only the patch and the picture go out, not the sounds.
// data/egg holds the egg's sample, which only the firmware build reads and which stays exclusive to the firmware.
const SKIP = new Set(["src/node.mjs", "src/webmidi.mjs"]);
const SKIP_PATTERN = /^(site\/design\/.*\.md|assets\/blechy\/.*\.(mp3|bin)|data\/egg\/.*|docs\/(?!plugins(?:\.(?:en|fr))?\.md$|plugins\/[\w-]+(?:\.en)?\.md$).+)$/;

// data/patches goes out with the page, and the set lists the runtime patches: build what is missing first.
ensureRuntimePatches({ log: message => console.log(message) });

rmSync(DIST, { recursive: true, force: true });
for (const [prefix, dir] of ROUTES) {
  const to = join(DIST, prefix);
  mkdirSync(to, { recursive: true });
  cpSync(join(ROOT, dir), to, {
    recursive: true,
    filter: src => {
      const rel = src.slice(ROOT.length + 1).replaceAll("\\", "/"); // Windows paths, so SKIP and SKIP_PATTERN match there too
      if (SKIP.has(rel) || SKIP_PATTERN.test(rel)) return false;
      if (FORBIDDEN.test(src)) throw new Error(`refusing to publish ${rel}`);
      return true;
    },
  });
}

writeFileSync(join(DIST, "app/account-config.mjs"), `export const ACCOUNT_CONFIG = Object.freeze(${JSON.stringify(accountConfigFromEnv(process.env, version))});\n`);

writeSeoFiles(DIST);
writeFileSync(join(DIST, "app/analytics-config.mjs"), `export const ANALYTICS_CONFIG = Object.freeze(${JSON.stringify(analytics, null, 2)});\n`);

let count = 0;
const walk = d => readdirSync(d).forEach(n => {
  const p = join(d, n);
  statSync(p).isDirectory() ? walk(p) : count++;
});
walk(DIST);
console.log(`dist/: ${count} files`);
