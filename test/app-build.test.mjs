import { test } from "node:test";
import assert from "node:assert/strict";
import { appBuildArgs } from "../tools/app-build.mjs";

test("with the signing key the build makes the updater files as tauri.conf.json says", () => {
  assert.deepEqual(appBuildArgs(["--bundles", "nsis"], { TAURI_SIGNING_PRIVATE_KEY: "key" }), ["tauri", "build", "--bundles", "nsis"]);
});

test("without the key, or with the empty secret of a fork, the updater files are switched off", () => {
  for (const env of [{}, { TAURI_SIGNING_PRIVATE_KEY: "" }]) {
    const args = appBuildArgs(["--bundles", "dmg"], env);
    assert.deepEqual(args.slice(0, 4), ["tauri", "build", "--bundles", "dmg"]);
    assert.deepEqual(args.slice(4, 5), ["--config"]);
    assert.deepEqual(JSON.parse(args[5]), { bundle: { createUpdaterArtifacts: false } });
  }
});
