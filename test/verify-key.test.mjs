import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { EXTRA, verifyKey } from "../tools/ci/verify-key.mjs";

const root = fileURLToPath(new URL("../", import.meta.url));
const line = (path, blob) => `100644 blob ${blob}\t${path}`;
const tree = (...lines) => `${lines.join("\0")}\0`;
const base = [line("tools/patch/dice.py", "a1"), line("src/patcher.mjs", "b2"), line("site/app/main.mjs", "c3"), line("docs/x.md", "d4")];
const key = (lines, opts = { full: false, cases: "all" }) => verifyKey(tree(...lines), opts);

test("a file the check does not read leaves the key as it is", () => {
  const changed = base.map(l => (l.endsWith("site/app/main.mjs") ? line("site/app/main.mjs", "ff") : l));
  assert.equal(key(changed), key(base));
  assert.equal(key([...base, line("thoughts/new.md", "ee")]), key(base));
});

test("a file of the check, a new one, a gone one or a lock file changes the key", () => {
  assert.notEqual(key(base.map(l => (l.includes("dice.py") ? line("tools/patch/dice.py", "a9") : l))), key(base));
  assert.notEqual(key([...base, line("tools/emu/new_cases.py", "e5")]), key(base));
  assert.notEqual(key(base.filter(l => !l.includes("dice.py"))), key(base));
  for (const f of EXTRA) assert.notEqual(key([...base, line(f, "99")]), key(base), f);
});

test("what is checked is part of the key", () => {
  assert.notEqual(key(base, { full: false, cases: "menu_cases" }), key(base, { full: false, cases: "all" }));
  assert.notEqual(key(base, { full: true, cases: "all" }), key(base, { full: false, cases: "all" }));
});

test("the workflow takes the key script as one of its paths and uses it", () => {
  const workflow = readFileSync(`${root}.github/workflows/verify-patches.yml`, "utf8");
  assert.match(workflow, /- "tools\/ci\/verify-key\.mjs"/);
  assert.match(workflow, /node tools\/ci\/verify-key\.mjs HEAD false "\$CASES"/);
});
