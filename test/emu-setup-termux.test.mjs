import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync, readlinkSync, writeFileSync } from "node:fs";
import { join } from "node:path";
import { linkUnicorn, missingPackages } from "../tools/emu/termux.mjs";
import { tempDir } from "./support/lifetime.mjs";

test("the setup names the Termux packages that are missing", () => {
  assert.deepEqual(missingPackages(() => true), []);
  assert.deepEqual(missingPackages(tool => tool === "clang" || tool === "make"), ["python", "cmake"]);
});

test("Unicorn's library gets the name its binding looks for, and a second run keeps what is there", { skip: process.platform === "win32" }, () => {
  const lib = tempDir("cee-unicorn-");
  writeFileSync(join(lib, "libunicorn.so.2"), "library");
  linkUnicorn(lib);
  linkUnicorn(lib);
  assert.equal(readlinkSync(join(lib, "libunicorn.so")), "libunicorn.so.2");
  assert.equal(readFileSync(join(lib, "libunicorn.so"), "utf8"), "library");
});
