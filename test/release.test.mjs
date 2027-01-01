import { test } from "node:test";
import assert from "node:assert/strict";
import { spawnSync } from "node:child_process";
import { createHash } from "node:crypto";
import { existsSync, mkdtempSync, readdirSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { fileURLToPath } from "node:url";
import { BASE_BRANCH, PATCH_FILES, RELEASE_COMMIT, VERSION_FILES, checkFiles, checkNotes, classifyFile, downloadBlock, parseNotes, patchFileProblems, releaseBody, compareVersions, latestVersion, nextVersion, planRelease, updaterFiles, updaterManifest, BETA_TAG, betaVersion } from "../tools/release-lib.mjs";
import { splitBody } from "../tools/discord-release.mjs";
import { betaBody, staleAssets, changeList, compareMessages } from "../tools/beta-release.mjs";
import { applyPatches } from "../src/patch.mjs";
import { applyPatchFile, buildPatchFile, parsePatchFile } from "../src/patchfile.mjs";
import { applyBsdiff } from "../tools/patch/bsdiff.mjs";
import { makeEsxPart } from "./helpers.mjs";

const set = v => [
  `Kuhlers GELUMPE_${v}_aarch64.dmg`,
  `Kuhlers GELUMPE_${v}_x64.dmg`,
  `Kuhlers GELUMPE_${v}_x64-setup.exe`,
  `Kuhlers GELUMPE_${v}_amd64.AppImage`,
  `Kuhlers GELUMPE_${v}_amd64.deb`,
  `Kuhlers.GELUMPE_${v}_arm64.apk`,
];

test("the first release is 1.0.0, later ones raise patch, minor or major", () => {
  assert.equal(nextVersion(null), "1.0.0");
  assert.equal(nextVersion(null, "major"), "1.0.0");
  assert.equal(nextVersion("1.0.0"), "1.0.1");
  assert.equal(nextVersion("1.4.9", "minor"), "1.5.0");
  assert.equal(nextVersion("1.4.9", "major"), "2.0.0");
  assert.throws(() => nextVersion("1.0.0", "huge"));
});

test("the latest tag is found numerically and odd tags are ignored", () => {
  assert.equal(latestVersion([]), null);
  assert.equal(latestVersion(["v1.9.0", "v1.10.0", "v1.2.0"]), "1.10.0");
  assert.equal(latestVersion(["nightly", "v1.0", "v2.0.0-rc1", "1.5.0"]), null);
  assert.ok(compareVersions("1.10.0", "1.9.9") > 0);
});

test("Tauri file names map to one target each", () => {
  const ids = set("1.0.0").map(n => classifyFile(n).target.id);
  assert.deepEqual(ids, ["macos-arm64", "macos-x64", "windows-x64", "linux-appimage", "linux-deb", "android-arm64"]);
  assert.equal(classifyFile("Kuhlers GELUMPE_1.0.0_x64-setup.exe").version, "1.0.0");
});

test("files that are not a release bundle are not classified", () => {
  assert.equal(classifyFile("notes.txt"), null);
  assert.equal(classifyFile("Kuhlers GELUMPE_1.0.0_x64.exe"), null);
  assert.equal(classifyFile("Kuhlers GELUMPE_1.0_amd64.deb"), null);
  assert.equal(classifyFile("Kuhlers GELUMPE_1.0.0_arm64.dmg"), null);
});

test("a complete folder of the due version has no problems", () => {
  const { files, ignored, problems } = checkFiles([...set("1.0.1"), ".DS_Store"], "1.0.1");
  assert.deepEqual(problems, []);
  assert.equal(files.length, 6);
  assert.deepEqual(ignored, [".DS_Store"]);
});

test("every missing target is named", () => {
  const names = set("1.0.0").filter(n => !n.endsWith(".deb") && !n.endsWith("x64-setup.exe"));
  const { problems } = checkFiles(names, "1.0.0");
  assert.equal(problems.length, 2);
  assert.match(problems.join("\n"), /Windows/);
  assert.match(problems.join("\n"), /\.deb/);
});

test("BLECH.patch and BLECH.bsdiff are optional assets: listed when present, no problem when absent, never ignored", () => {
  const none = checkFiles(set("1.0.0"), "1.0.0");
  assert.deepEqual(none.optional, []);
  assert.deepEqual(none.problems, []);
  const both = checkFiles([...set("1.0.0"), "BLECH-for-7cb4825c.bsdiff", "BLECH.patch", "BLECH.bsdiff", "BLECH.txt"], "1.0.0");
  assert.deepEqual(both.problems, []);
  assert.deepEqual(both.optional.map(a => a.name), ["BLECH-for-7cb4825c.bsdiff", "BLECH.patch"]);
  assert.deepEqual(both.ignored, ["BLECH.bsdiff", "BLECH.txt"], "a bsdiff without the hash of its input in the name does not go up");
  assert.equal(both.files.length, 6);
});

test("the source of Unicorn goes up with a release", () => {
  assert.deepEqual(checkFiles(["unicorn-2.1.4-source.tar.gz"], "1.2.3").optional.map(a => a.name), ["unicorn-2.1.4-source.tar.gz"]);
});

test("the ESX-1's BLECH-ESX.patch and BLECH-ESX-for-<sha8>.bsdiff are optional assets beside the Electribe 2's", () => {
  const all = checkFiles([...set("1.0.0"), "BLECH.patch", "BLECH-ESX.patch", "BLECH-ESX-for-0a1b2c3d.bsdiff", "BLECH-ESX.bsdiff", "BLECH-ESX-for-0A1B2C3D.bsdiff"], "1.0.0");
  assert.deepEqual(all.problems, []);
  assert.deepEqual(all.optional.map(a => a.name), ["BLECH.patch", "BLECH-ESX.patch", "BLECH-ESX-for-0a1b2c3d.bsdiff"]);
  assert.deepEqual(all.ignored, ["BLECH-ESX.bsdiff", "BLECH-ESX-for-0A1B2C3D.bsdiff"], "a bsdiff without the hash of its input in the name does not go up");
  assert.equal(all.files.length, 6);
});

test("a stale version is reported against the due one and against its neighbours", () => {
  const names = set("1.0.1");
  names[2] = "Kuhlers GELUMPE_1.0.0_x64-setup.exe";
  const { problems } = checkFiles(names, "1.0.1");
  assert.match(problems.join("\n"), /x64-setup\.exe: Version 1\.0\.0, fällig ist 1\.0\.1/);
  assert.match(problems.join("\n"), /verschiedenen Versionen: 1\.0\.0, 1\.0\.1/);
});

test("all files of an older version fail against the version that is due", () => {
  const { problems } = checkFiles(set("1.0.0"), "1.0.1");
  assert.equal(problems.length, 6);
});

test("two files for one target are refused", () => {
  const { problems } = checkFiles([...set("1.0.0"), "Kuhlers GELUMPE_0.9.0_amd64.deb"], "1.0.0");
  assert.equal(problems.length, 1);
  assert.match(problems[0], /mehrere Dateien/);
});

test("a bump puts set-version, the commit and the push before the release, and tags the bump commit", () => {
  const steps = planRelease({ tag: "v1.0.1", sha: "abcdef1234567", repo: "o/r", assets: ["/d/a.dmg"], older: ["v1.0.0"], bump: true });
  assert.deepEqual(steps.map(s => `${s.cmd} ${s.args[0]}`), ["node tools/set-version.mjs", "git commit", "git push", "gh release", "gh release"]);
  assert.deepEqual(steps[1].args.slice(0, 4), ["commit", "-m", "Release v1.0.1", "--"]);
  assert.deepEqual(steps[1].args.slice(4), VERSION_FILES);
  assert.equal(BASE_BRANCH, "develop");
  assert.deepEqual(steps[2].args, ["push", "origin", "HEAD:develop"], "main is protected: the bump goes to develop and reaches main with the release pull request");
  const create = steps[3].args;
  assert.equal(create[create.indexOf("--target") + 1], RELEASE_COMMIT);
  assert.ok(!create.includes("abcdef1234567"));
});

test("without a bump nothing is committed or pushed and the tag goes on HEAD", () => {
  const steps = planRelease({ tag: "v1.0.1", sha: "abcdef1234567", repo: "o/r", assets: ["/d/a.dmg"], older: [] });
  assert.equal(steps.length, 1);
  assert.equal(steps[0].args[steps[0].args.indexOf("--target") + 1], "abcdef1234567");
});

test("the plan creates the latest release first and deletes the others without touching tags", () => {
  const steps = planRelease({
    tag: "v1.0.1", sha: "abcdef1234567", repo: "o/r",
    assets: ["/d/a.dmg", "/d/b.deb"],
    older: ["v1.0.1", "v1.0.0", "v0.9.0"],
  });
  assert.equal(steps.length, 3);
  assert.deepEqual(steps[0].args.slice(0, 5), ["release", "create", "v1.0.1", "/d/a.dmg", "/d/b.deb"]);
  assert.ok(steps[0].args.includes("--latest"));
  assert.equal(steps[0].args[steps[0].args.indexOf("--discussion-category") + 1], "Announcements");
  assert.equal(steps[0].args[steps[0].args.indexOf("--target") + 1], "abcdef1234567");
  assert.deepEqual(steps.slice(1).map(s => s.args[2]), ["v1.0.0", "v0.9.0"]);
  assert.ok(steps.slice(1).every(s => s.args[1] === "delete" && !s.args.includes("--cleanup-tag")));
});

test("release notes from a file replace GitHub's generated list", () => {
  const generated = planRelease({ tag: "v1.0.1", sha: "abcdef1234567", repo: "o/r", assets: [], older: [] })[0].args;
  assert.ok(generated.includes("--generate-notes") && !generated.includes("--notes-file"));
  const own = planRelease({ tag: "v1.0.1", sha: "abcdef1234567", repo: "o/r", assets: [], older: [], notes: "/d/notes.md" })[0].args;
  assert.equal(own[own.indexOf("--notes-file") + 1], "/d/notes.md");
  assert.ok(!own.includes("--generate-notes"));
});

const U = "https://github.com/KuhlerBuhler/kuhlers-gelumpe/releases/download/v1.3.5";

test("a release needs the Android APK of its version and links it in both languages", () => {
  assert.deepEqual(checkFiles(set("1.5.0").filter(n => !n.endsWith(".apk")), "1.5.0").problems, ["Fehlt: Android (.apk)"]);
  const link = "(https://github.com/KuhlerBuhler/kuhlers-gelumpe/releases/download/v1.5.0/Kuhlers.GELUMPE_1.5.0_arm64.apk)";
  for (const lang of ["de", "en"]) assert.ok(downloadBlock("1.5.0", set("1.5.0"), lang).includes(link), lang);
  assert.ok(!downloadBlock("1.5.0", set("1.5.0").filter(n => !n.endsWith(".apk")), "de").includes("Android"));
});

test("the download block links every system with GitHub's dotted file names", () => {
  const de = downloadBlock("1.3.5", [...set("1.3.5"), "BLECH.patch"], "de");
  for (const name of ["Kuhlers.GELUMPE_1.3.5_x64-setup.exe", "Kuhlers.GELUMPE_1.3.5_aarch64.dmg", "Kuhlers.GELUMPE_1.3.5_x64.dmg", "Kuhlers.GELUMPE_1.3.5_amd64.AppImage", "Kuhlers.GELUMPE_1.3.5_amd64.deb"])
    assert.ok(de.includes(`(${U}/${name})`), name);
  assert.ok(!de.includes("Kuhlers GELUMPE_"), "no space in a link");
  assert.match(de, /^\*\*Herunterladen/);
  assert.ok(de.includes("SmartScreen") && de.includes("Apple M") && de.includes("xattr -dr com.apple.quarantine"));
  assert.ok(de.includes("brauchst du nicht"));
  assert.match(de, /\*\*Ohne App patchen\*\*\n- `BLECH\.patch`$/);
  const en = downloadBlock("1.3.5", [...set("1.3.5"), "BLECH.patch"], "en");
  assert.match(en, /^\*\*Download/);
  assert.ok(en.includes("Apple chip") && en.includes("Run anyway") && en.includes(`(${U}/Kuhlers.GELUMPE_1.3.5_amd64.deb)`));
  assert.match(en, /\*\*Patch without the app\*\*/);
});

test("a platform that is not uploaded gets no link and no dead one", () => {
  const names = set("1.3.5").filter(n => !n.endsWith("_x64.dmg") && !n.endsWith(".deb") && !n.endsWith("-setup.exe"));
  const de = downloadBlock("1.3.5", names, "de");
  assert.ok(!de.includes("Intel") && !de.includes(".deb") && !de.includes("Windows") && !de.includes("SmartScreen"));
  assert.ok(de.includes("aarch64.dmg") && de.includes("AppImage") && !de.includes(" oder "));
  const noMac = downloadBlock("1.3.5", set("1.3.5").filter(n => !n.endsWith(".dmg")), "en");
  assert.ok(!noMac.includes("xattr") && !noMac.includes("Mac"));
  assert.equal(downloadBlock("1.3.5", [], "de"), "");
  assert.ok(!downloadBlock("1.3.5", set("1.3.5"), "de").includes("BLECH"), "no patch line without the file");
});

test("the patch line names the bsdiff only when it goes up, and the version comes from the argument", () => {
  const both = downloadBlock("2.0.0", ["BLECH.patch", "BLECH-for-7cb4825c.bsdiff", "Kuhlers GELUMPE_2.0.0_x64.dmg"], "de");
  assert.ok(both.includes(".bsdiff") && both.includes("/download/v2.0.0/Kuhlers.GELUMPE_2.0.0_x64.dmg"));
  assert.ok(!downloadBlock("2.0.0", ["BLECH.patch"], "de").includes("bsdiff"));
  assert.throws(() => downloadBlock("1.0.0", [], "fr"));
});

test("the ESX-1's patch file gets a line of its own under the same heading, with its bsdiff only when that goes up", () => {
  const de = downloadBlock("1.3.5", [...set("1.3.5"), "BLECH.patch", "BLECH-ESX.patch"], "de");
  assert.match(de, /\*\*Ohne App patchen\*\*\n- `BLECH\.patch`\n- `BLECH-ESX\.patch` für die ESX-1$/);
  const en = downloadBlock("1.3.5", ["BLECH-ESX.patch", "BLECH-ESX-for-0a1b2c3d.bsdiff"], "en");
  assert.equal(en, "**Patch without the app**\n- `BLECH-ESX.patch` for the ESX-1, or the `.bsdiff` that matches the checksum of your `.BSS` (below under Assets)");
  assert.ok(!downloadBlock("1.3.5", [...set("1.3.5"), "BLECH.patch", "BLECH-ESX-for-0a1b2c3d.bsdiff"], "de").includes("ESX"), "no ESX line without its patch file");
  assert.ok(!downloadBlock("1.3.5", ["BLECH-ESX.patch", "BLECH-for-7cb4825c.bsdiff"], "de").includes("bsdiff"), "the Electribe 2's bsdiff is not the ESX-1's");
  assert.ok(!downloadBlock("1.3.5", ["BLECH.patch", "BLECH-ESX-for-0a1b2c3d.bsdiff"], "en").includes("bsdiff"), "nor the other way round");
});

const sha = bytes => createHash("sha256").update(bytes).digest("hex");
/** One change in a made-up .BSS of the ESX-1, as test/patch-file.test.mjs makes it. */
const esxPatch = base => ({
  format: "gelumpe-patch", version: 1, id: "esx-code", name: "ESX code", builds: ["esx"],
  changes: [{ file: 0x150000, bytes: "0009000b", expect: sha(base.subarray(0x150000, 0x150004)) }],
});

test("each patch file that goes up has to be built for the version that is due, the ESX-1's as the Electribe 2's", async () => {
  assert.deepEqual(PATCH_FILES, ["BLECH.patch", "BLECH-ESX.patch"]);
  const base = makeEsxPart("BSS", { size: 0x200000 });
  const bytes = await buildPatchFile(base, [esxPatch(base)], { version: "1.0.0", id: "blech-esx", name: "BLECH-ESX" });
  assert.deepEqual(await patchFileProblems([{ name: "BLECH-ESX.patch", bytes }], "1.0.0"), []);
  assert.deepEqual(await patchFileProblems([{ name: "BLECH-ESX.patch", bytes }], "1.0.1"),
    ["BLECH-ESX.patch ist für 1.0.0 gebaut, fällig ist 1.0.1: npm run build:blech-patch -- --esx ESX0102N.BSS --version 1.0.1"],
    "the hint builds the ESX-1's file, not only the Electribe 2's");
  assert.match((await patchFileProblems([{ name: "BLECH.patch", bytes: new Uint8Array(8) }], "1.0.0"))[0], /^BLECH\.patch: keine Patch-Datei/);
  assert.deepEqual(await patchFileProblems([{ name: "BLECH-ESX-for-0a1b2c3d.bsdiff", bytes: new Uint8Array(8) }], "1.0.0"), [], "a bsdiff carries no version");
});

const has = program => !spawnSync(program, ["--help"]).error;

test("build-blech-patch --esx writes BLECH-ESX.patch and the bsdiff for the .BSS, each giving the set's copy again; without a set it only says so", async t => {
  const dir = mkdtempSync(join(tmpdir(), "gelumpe-blech-esx-"));
  try {
    const base = makeEsxPart("BSS", { size: 0x200000 });
    writeFileSync(join(dir, "OS.BSS"), base);
    const tool = fileURLToPath(new URL("../tools/build-blech-patch.mjs", import.meta.url));
    // Without the Electribe 2's inputs, which npm run test:local and test:emu set: only the ESX-1's files are built.
    const env = { ...process.env, E2_VSB: "", E2_STOCK_VSB: "", E2_BLUE_VSB: "" };
    const run = (...args) => spawnSync(process.execPath, [tool, "--esx", join(dir, "OS.BSS"), "--out", join(dir, "out"), ...args], { encoding: "utf8", env });
    if (!existsSync(fileURLToPath(new URL("../data/patches/blech-esx.json", import.meta.url)))) {
      const none = run();
      assert.equal(none.status, 0, none.stderr);
      assert.match(none.stdout, /No set for the ESX-1 .*blech-esx\.json\): BLECH-ESX\.patch and its bsdiff are not built\./);
      assert.equal(existsSync(join(dir, "out")), false, "nothing is written");
    }
    const named = run("--esx-set", join(dir, "none.json"));
    assert.notEqual(named.status, 0, "a set named with --esx-set has to be there");
    assert.match(named.stderr, /none\.json/);
    assert.equal(existsSync(join(dir, "out")), false, "nothing is written");
    if (!has("bzip2")) return t.skip("no bzip2 program");
    const patch = esxPatch(base);
    writeFileSync(join(dir, "esx-code.json"), JSON.stringify(patch));
    writeFileSync(join(dir, "set.json"), JSON.stringify({ format: "gelumpe-patch-set", version: 1, id: "blech-esx", name: "BLECH-ESX", patches: [join(dir, "esx-code.json")] }));
    const built = run("--esx-set", join(dir, "set.json"), "--version", "1.2.3");
    assert.equal(built.status, 0, built.stderr);
    const direct = await applyPatches(base, [patch]);
    assert.equal(direct.ok, true, direct.reasons.join(" "));
    const bsdiff = `BLECH-ESX-for-${sha(base).slice(0, 8)}.bsdiff`;
    const out = readdirSync(join(dir, "out")).sort();
    assert.deepEqual(out, [bsdiff, "BLECH-ESX.patch"].sort());
    assert.deepEqual(checkFiles(out, "1.2.3").optional.map(a => a.name), out, "both go up");
    const file = new Uint8Array(readFileSync(join(dir, "out", "BLECH-ESX.patch")));
    assert.deepEqual([(await parsePatchFile(file)).version, (await parsePatchFile(file)).head], ["1.2.3", "esx"]);
    assert.deepEqual((await applyPatchFile(base, file)).bytes, direct.bytes);
    assert.deepEqual(applyBsdiff(base, new Uint8Array(readFileSync(join(dir, "out", bsdiff)))), direct.bytes);
  } finally {
    rmSync(dir, { recursive: true, force: true });
  }
});

const notes = "BLECH 1.3.5.\n\n**Neu**\n- Eins\n\n## English\n\nBLECH 1.3.5.\n\n**New**\n- One\n";

test("the notes file splits at the English heading", () => {
  assert.deepEqual(parseNotes(notes), { de: "BLECH 1.3.5.\n\n**Neu**\n- Eins", en: "BLECH 1.3.5.\n\n**New**\n- One" });
  assert.deepEqual(parseNotes("nur deutsch"), { de: "nur deutsch", en: null });
  assert.equal(parseNotes("a\r\n## English\r\nb").en, "b");
  assert.equal(parseNotes("a\n### English\nb").en, null, "only a level 2 heading counts");
});

test("the body is German block and notes, then the English heading with the English block and notes", () => {
  const body = releaseBody(notes, "1.3.5", [...set("1.3.5"), "BLECH.patch"]);
  const at = body.indexOf("\n## English\n");
  assert.ok(at > 0);
  const [de, en] = [body.slice(0, at), body.slice(at)];
  assert.match(de, /^\*\*Herunterladen[^]*\*\*Neu\*\*\n- Eins\n$/);
  assert.match(en, /^\n## English\n\n\*\*Download[^]*\*\*New\*\*\n- One\n$/);
  assert.ok(!de.includes("Download:") && !en.includes("Herunterladen"));
  assert.ok(body.indexOf("BLECH 1.3.5.") > body.indexOf("**Herunterladen"), "the block comes first");
  assert.equal(parseNotes(body).en.startsWith("**Download"), true);
});

test("a German-only file gives a German-only body", () => {
  assert.ok(!releaseBody("Nur deutsch.", "1.3.5", set("1.3.5")).includes("English"));
});

test("the due check wants both languages", () => {
  assert.deepEqual(checkNotes(notes), []);
  assert.equal(checkNotes("Nur deutsch.\n").length, 1);
  assert.match(checkNotes("Nur deutsch.\n")[0], /englische Teil fehlt/);
  assert.match(checkNotes("Deutsch\n\n## English\n\n  \n")[0], /leer/);
  assert.match(checkNotes("## English\n\nOnly English")[0], /deutsche Teil ist leer/);
  assert.equal(checkNotes("").length, 2);
});

const updaterSet = v => [
  ...set(v),
  `Kuhlers GELUMPE_${v}_aarch64.app.tar.gz`,
  `Kuhlers GELUMPE_${v}_x64.app.tar.gz`,
  ...[...set(v).filter(n => !n.endsWith(".dmg")), `Kuhlers GELUMPE_${v}_aarch64.app.tar.gz`, `Kuhlers GELUMPE_${v}_x64.app.tar.gz`].map(n => `${n}.sig`),
];

test("each updater platform takes its bundle of the due version with the signature beside it", () => {
  const { found, missing } = updaterFiles(updaterSet("1.5.0"), "1.5.0");
  assert.deepEqual(missing, []);
  assert.deepEqual(Object.fromEntries(found.map(f => [f.platform, f.name])), {
    "darwin-aarch64": "Kuhlers GELUMPE_1.5.0_aarch64.app.tar.gz",
    "darwin-x86_64": "Kuhlers GELUMPE_1.5.0_x64.app.tar.gz",
    "windows-x86_64": "Kuhlers GELUMPE_1.5.0_x64-setup.exe",
    "linux-x86_64": "Kuhlers GELUMPE_1.5.0_amd64.AppImage",
    "linux-x86_64-deb": "Kuhlers GELUMPE_1.5.0_amd64.deb",
  });
  for (const f of found) assert.equal(f.sig, `${f.name}.sig`);
});

test("a bundle without its signature, or of another version, gives no updater entry", () => {
  const names = updaterSet("1.5.0").filter(n => n !== "Kuhlers GELUMPE_1.5.0_amd64.deb.sig");
  assert.deepEqual(updaterFiles(names, "1.5.0").missing, ["linux-x86_64-deb"]);
  assert.equal(updaterFiles(set("1.5.0"), "1.5.0").found.length, 0, "a build without the key has no .sig");
  assert.equal(updaterFiles(updaterSet("1.4.9"), "1.5.0").found.length, 0);
});

test("latest.json names the version, the date and per platform the dotted download URL and the trimmed signature", () => {
  const manifest = updaterManifest("1.5.0", [
    { platform: "darwin-aarch64", name: "Kuhlers GELUMPE_1.5.0_aarch64.app.tar.gz", signature: "c2lnLW1hYw==\n" },
    { platform: "linux-x86_64-deb", name: "Kuhlers GELUMPE_1.5.0_amd64.deb", signature: "c2lnLWRlYg==" },
  ], "2026-12-09T10:00:00.000Z");
  assert.deepEqual(manifest, {
    version: "1.5.0",
    pub_date: "2026-12-09T10:00:00.000Z",
    platforms: {
      "darwin-aarch64": { signature: "c2lnLW1hYw==", url: "https://github.com/KuhlerBuhler/kuhlers-gelumpe/releases/download/v1.5.0/Kuhlers.GELUMPE_1.5.0_aarch64.app.tar.gz" },
      "linux-x86_64-deb": { signature: "c2lnLWRlYg==", url: "https://github.com/KuhlerBuhler/kuhlers-gelumpe/releases/download/v1.5.0/Kuhlers.GELUMPE_1.5.0_amd64.deb" },
    },
  });
});

test("the beta's latest.json points into the release beta", () => {
  const manifest = updaterManifest("1.5.0-beta.12", [
    { platform: "windows-x86_64", name: "Kuhlers GELUMPE_1.5.0-beta.12_x64-setup.exe", signature: "c2ln" },
  ], "2026-12-09T10:00:00.000Z", BETA_TAG);
  assert.equal(manifest.version, "1.5.0-beta.12");
  assert.equal(manifest.platforms["windows-x86_64"].url, "https://github.com/KuhlerBuhler/kuhlers-gelumpe/releases/download/beta/Kuhlers.GELUMPE_1.5.0-beta.12_x64-setup.exe");
});

test("a beta heads for the next minor version, or for a version with notes beyond it, and never goes down", () => {
  const tags = ["v1.4.9", "v1.4.10", "beta", "tauri-x"];
  assert.equal(betaVersion({ tags, run: 12 }), "1.5.0-beta.12");
  assert.equal(betaVersion({ tags, notes: ["1.4.9", "1.4.11"], run: 13 }), "1.5.0-beta.13", "a hotfix with notes stays behind the beta");
  assert.equal(betaVersion({ tags, notes: ["2.0.0"], run: 14 }), "2.0.0-beta.14");
  assert.equal(betaVersion({ tags: [...tags, "v1.4.11"], run: 15 }), "1.5.0-beta.15");
  assert.equal(betaVersion({ tags: [...tags, "v1.5.0"], run: 16 }), "1.6.0-beta.16");
  assert.throws(() => betaVersion({ tags, run: "" }), /Laufnummer/);
});

test("a release deletes the releases before it but keeps the beta", () => {
  const steps = planRelease({ tag: "v1.0.1", sha: "abcdef1234567", repo: "o/r", assets: [], older: ["v1.0.0", BETA_TAG] });
  const deleted = steps.filter(s => s.args[1] === "delete").map(s => s.args[2]);
  assert.deepEqual(deleted, ["v1.0.0"]);
});

test("the beta's text says both languages, and the files of the beta before go", () => {
  const body = betaBody("1.5.0-beta.12", "0123456789abcdef0123456789abcdef01234567");
  assert.match(body, /Testversion 1\.5\.0-beta\.12, gebaut aus `develop` \(0123456\)/);
  assert.equal(checkNotes(body).length, 0);
  const present = ["Kuhlers.GELUMPE_1.5.0-beta.11_aarch64.dmg", "Kuhlers.GELUMPE_1.5.0-beta.12_aarch64.dmg", "latest.json"];
  assert.deepEqual(staleAssets(present, ["Kuhlers GELUMPE_1.5.0-beta.12_aarch64.dmg", "latest.json"]), ["Kuhlers.GELUMPE_1.5.0-beta.11_aarch64.dmg"]);
});

const pr = (n, title, branch = "feat/x") => `Merge pull request #${n} from KuhlerBuhler/${branch}\n\n${title}`;

test("the change list uses the PR titles and skips inner commits and back-merges", () => {
  const { lines, more } = changeList([
    "fix: inner commit",
    pr(10, "feat(app): add thing"),
    "Merge branch 'release/1.4.11' into develop",
    pr(11, "chore: backmerge release/1.4.11 into develop", "chore/backmerge"),
    pr(12, "fix(emu): other"),
  ]);
  assert.deepEqual(lines, ["feat(app): add thing (#10)", "fix(emu): other (#12)"]);
  assert.equal(more, 0);
});

test("without PR merges the change list uses the first lines of plain commits", () => {
  const { lines } = changeList(["fix: a\n\nbody", "Merge branch 'x' into develop", "feat: b", "fix: a"]);
  assert.deepEqual(lines, ["fix: a", "feat: b"]);
  assert.deepEqual(changeList([]), { lines: [], more: 0 });
});

test("the change list is capped and counts the rest", () => {
  const { lines, more } = changeList(Array.from({ length: 30 }, (_, i) => pr(i + 1, `feat: n${i}`)));
  assert.equal(lines.length, 25);
  assert.equal(more, 5);
});

test("the beta text carries the change list in both languages and stays small enough for Discord", () => {
  const sha = "0123456789abcdef0123456789abcdef01234567";
  const body = betaBody("1.5.0-beta.12", sha, { lines: ["feat: a (#1)"], more: 3 });
  assert.match(body, /### Änderungen seit der letzten Beta\n\n- feat: a \(#1\)\n- \.\.\. und 3 weitere/);
  assert.match(body, /### Changes since the last beta\n\n- feat: a \(#1\)\n- \.\.\. and 3 more/);
  assert.equal(checkNotes(body).length, 0);
  assert.equal(betaBody("1.5.0-beta.12", sha), betaBody("1.5.0-beta.12", sha, { lines: [], more: 0 }), "no list, no heading");
  const long = changeList(Array.from({ length: 40 }, (_, i) => pr(i, "x".repeat(300))));
  for (const part of splitBody(betaBody("1.5.0-beta.12", sha, long))) assert.ok(part.length <= 4096);
});

test("a failing compare gives no messages instead of an error", () => {
  assert.equal(compareMessages("o/r", "a", "b", () => ({ status: 1, stdout: "" })), null);
  assert.deepEqual(compareMessages("o/r", "a", "b", () => ({ status: 0, stdout: '"fix: a\\n\\nbody"\n"feat: b"\n' })), ["fix: a\n\nbody", "feat: b"]);
});
