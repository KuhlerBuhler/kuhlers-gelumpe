import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync, readdirSync } from "node:fs";

// The Linux desktop app (WebKitGTK) builds its file dialog filter from the MIME types in `accept` alone and drops the
// extensions: ".e2fx,application/json" shows only JSON files, so a .e2fx file (text/plain there) is hidden. Without a MIME
// type it sets no filter and every file shows. So an `accept` names extensions or MIME types, never both.
const dir = new URL("../site/app/", import.meta.url);
const sources = [
  ["site/index.html", readFileSync(new URL("../site/index.html", import.meta.url), "utf8")],
  ...readdirSync(dir).filter(f => f.endsWith(".mjs")).map(f => [`site/app/${f}`, readFileSync(new URL(f, dir), "utf8")]),
];

test("no file input mixes extensions and MIME types in accept", () => {
  const found = [];
  for (const [name, text] of sources) {
    for (const m of text.matchAll(/accept(?:\s*:\s*|=)"([^"]*)"/g)) {
      const tokens = m[1].split(",").map(s => s.trim()).filter(Boolean);
      found.push(m[1]);
      const ext = tokens.some(s => s.startsWith("."));
      const mime = tokens.some(s => s.includes("/"));
      assert.ok(!(ext && mime), `${name}: accept="${m[1]}" mixes extensions and MIME types; WebKitGTK would hide the extensions`);
    }
  }
  assert.ok(found.length > 10, "the scan finds the app's file inputs");
});
