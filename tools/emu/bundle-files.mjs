/** The list in bundle-files.json with its "*.ext" entries expanded; paths are relative to the repository's root. */
import { readFileSync, readdirSync } from "node:fs";
import { fileURLToPath } from "node:url";

export const ROOT = fileURLToPath(new URL("../../", import.meta.url));
const list = JSON.parse(readFileSync(new URL("bundle-files.json", import.meta.url), "utf8"));

export const modules = list.modules;
export const androidModules = list.androidModules;
export const native = list.native;
export const desktopNative = list.desktopNative;
/** { version, commit } */
export const unicorn = list.unicorn;
/** OpenSSL's modules stay out of every bundle: its Apache licence does not go with GPL-2.0-only. hashlib has its own code for our hashes. */
export const withoutOpenssl = ["_ssl", "_hashlib"];
/** [source, folder in the frozen bundle] */
export const data = list.data.flatMap(([source, target]) => {
  const glob = /^(.+)\/\*(\.\w+)$/.exec(source);
  return glob ? readdirSync(ROOT + glob[1]).filter(f => f.endsWith(glob[2])).sort().map(f => [`${glob[1]}/${f}`, target]) : [[source, target]];
});
