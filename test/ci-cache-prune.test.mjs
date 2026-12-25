import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { family, stale } from "../tools/ci/cache-prune.mjs";

test("cache families: Rust, sidecar and Android keys group without their hashes, other keys stay out", () => {
  assert.equal(family("v0-rust-tauri-Linux-x64-0c0b627b-052a9f60"), "v0-rust-tauri-Linux-x64");
  assert.equal(family("v0-rust-android-release-apk-Linux-x64-0c0b627b-a58a0c47"), "v0-rust-android-release-apk-Linux-x64");
  assert.equal(family(`sidecar-Windows-X64-py3.12.10-${"e".repeat(64)}`), "sidecar-Windows-X64");
  assert.equal(family(`gradle-android-${"a".repeat(64)}`), "gradle-android");
  assert.equal(family(`android-emulator-${"b".repeat(64)}`), "android-emulator");
  for (const key of ["verify-tasks-v3-red-1.develop.50409146521-1", "verify-passed-6b572e57", `node-cache-Linux-x64-npm-${"d".repeat(64)}`,
    `dsp-worker-v1-Linux-X64-${"5".repeat(64)}`]) {
    assert.equal(family(key), null, key);
  }
});

test("only the newest cache of a family on a ref is kept", () => {
  const caches = [
    { id: 1, ref: "refs/heads/develop", key: "v0-rust-tauri-Linux-x64-0c0b627b-a58a0c47", created_at: "2026-12-09T10:00:00Z" },
    { id: 2, ref: "refs/heads/develop", key: "v0-rust-tauri-Linux-x64-0c0b627b-052a9f60", created_at: "2026-12-18T10:00:00Z" },
    { id: 3, ref: "refs/heads/develop", key: "v0-rust-tauri-Windows_NT-x64-40524fec-a58a0c47", created_at: "2026-12-09T10:00:00Z" },
    { id: 4, ref: "refs/heads/main", key: "v0-rust-tauri-Linux-x64-0c0b627b-a58a0c47", created_at: "2026-12-01T10:00:00Z" },
    { id: 5, ref: "refs/heads/develop", key: "verify-tasks-v3-red-1.develop.1-1", created_at: "2026-12-01T10:00:00Z" },
  ];
  assert.deepEqual(stale(caches).map(cache => cache.id), [1]);
});

test("check and native-midi share one Rust cache, and only develop and main save caches", () => {
  const read = name => readFileSync(new URL(`../.github/workflows/${name}`, import.meta.url), "utf8");
  const saveIf = "save-if: ${{ github.ref == 'refs/heads/develop' || github.ref == 'refs/heads/main' }}";
  for (const name of ["build-apps.yml", "test.yml", "android-beta.yml", "build-android.yml"]) {
    const workflow = read(name);
    const uses = workflow.match(/uses: Swatinem\/rust-cache@v2/g).length;
    assert.equal(workflow.split(saveIf).length - 1, uses, `${name}: every rust-cache step saves only on develop and main`);
  }
  const apps = read("build-apps.yml");
  assert.ok(!/uses: actions\/cache@/.test(apps), "build-apps.yml: restore and save the sidecar separately");
  for (const name of ["build-android.yml", "android-beta.yml"]) {
    const workflow = read(name);
    assert.ok(!/uses: actions\/cache@/.test(workflow), `${name}: restore and save the caches separately`);
    const saves = workflow.split("uses: actions/cache/save@").slice(1);
    assert.equal(saves.length, 2, name);
    for (const step of saves) {
      assert.match(step.split("\n")[1], /if: .*&& \(github\.ref == 'refs\/heads\/develop' \|\| github\.ref == 'refs\/heads\/main'\)$/, name);
    }
  }
  assert.match(read("test.yml"), /shared-key: tauri/);
  assert.match(apps, /shared-key: tauri/);
});
