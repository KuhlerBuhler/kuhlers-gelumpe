import { test } from "node:test";
import assert from "node:assert/strict";
import { hasApk, installedApp, isNewer, newerRelease, releaseVersion, unseenNews, showNews, installRelease } from "../site/app/update.mjs";

test("version comparison is numeric, not textual", () => {
  assert.equal(isNewer("v0.10.0", "0.9.9"), true);
  assert.equal(isNewer("v1.0.0", "1.0.0"), false);
  assert.equal(isNewer("0.1.0", "v0.1.1"), false);
  assert.equal(isNewer("1.0", "1.0.1"), false);
});

test("a beta comes before its version and after the one before", () => {
  assert.equal(isNewer("1.5.0", "1.5.0-beta.12"), true);
  assert.equal(isNewer("1.5.0-beta.12", "1.5.0"), false);
  assert.equal(isNewer("1.5.0-beta.12", "1.4.10"), true);
  assert.equal(isNewer("1.5.0-beta.13", "1.5.0-beta.12"), true);
  assert.equal(isNewer("1.5.0-beta.9", "1.5.0-beta.12"), false);
  assert.equal(isNewer("1.5.0-beta.12", "1.5.0-beta.12"), false);
  assert.equal(isNewer("1.6.0-beta.1", "1.5.0"), true);
});

const answer = (ok, body) => async () => ({ ok, json: async () => body });

const STABLE = { tag_name: "v1.4.11", html_url: "https://github.com/x/y/releases/tag/v1.4.11", prerelease: false };
const BETA = { tag_name: "beta", name: "1.5.0-beta.12", html_url: "https://github.com/x/y/releases/tag/beta", prerelease: true };
const both = async url => ({ ok: true, json: async () => (url.endsWith("/releases/latest") ? STABLE : BETA) });

test("the beta counts only with the switch on, and the newer of the two wins", async () => {
  assert.equal(await newerRelease("1.4.10", both), STABLE);
  assert.equal(await newerRelease("1.4.10", both, { beta: true }), BETA);
  assert.equal(await newerRelease("1.5.0-beta.12", both, { beta: true }), null);
  const newer = { ...STABLE, tag_name: "v1.5.0" };
  assert.equal(await newerRelease("1.5.0-beta.12", async url => ({ ok: true, json: async () => (url.endsWith("/latest") ? newer : BETA) })), newer, "switched off, the release after the beta comes by itself");
});

test("only the prerelease beta with a beta version in its name is a beta", () => {
  assert.equal(releaseVersion(BETA), "1.5.0-beta.12");
  assert.equal(releaseVersion({ ...BETA, prerelease: false }), null);
  assert.equal(releaseVersion({ ...BETA, name: "Beta" }), null);
  assert.equal(releaseVersion(STABLE), "v1.4.11");
});

const withApk = (release, version) => ({ ...release, assets: [{ name: "Kuhlers.GELUMPE_1.4.11_x64.dmg" }, { name: `Kuhlers.GELUMPE_${version}_arm64.apk` }] });

test("on Android a release counts only with the APK of exactly its version", async () => {
  assert.equal(hasApk(withApk(BETA, "1.5.0-beta.12")), true);
  assert.equal(hasApk(withApk(STABLE, "1.4.11")), true);
  assert.equal(hasApk(withApk(BETA, "1.5.0-beta.11")), false, "the APK of the beta before");
  assert.equal(hasApk(BETA), false);
  assert.equal(hasApk(null), false);
  const github = beta => async url => ({ ok: true, json: async () => (url.endsWith("/releases/latest") ? withApk(STABLE, "1.4.11") : beta) });
  const ready = withApk(BETA, "1.5.0-beta.12");
  assert.equal(await newerRelease("1.4.10", github(ready), { beta: true, apk: true }), ready);
  assert.equal((await newerRelease("1.4.10", github(BETA), { beta: true, apk: true })).tag_name, "v1.4.11", "the beta waits for its APK, the release does not");
  assert.equal(await newerRelease("1.4.10", both, { beta: true, apk: true }), null);
});

test("the installed app is the desktop app or the Android app, never a browser", () => {
  assert.deepEqual(installedApp({ __GELUMPE_APP: { version: "1.4.0" } }), { version: "1.4.0" });
  assert.deepEqual(installedApp({ __GELUMPE_MOBILE: { version: "1.5.0", platform: "android" } }), { version: "1.5.0", platform: "android" });
  assert.equal(installedApp({}), undefined);
});

test("a newer release is returned, an older or equal one is not", async () => {
  const release = { tag_name: "v0.2.0", html_url: "https://github.com/x/y/releases/tag/v0.2.0" };
  assert.deepEqual(await newerRelease("0.1.0", answer(true, release)), release);
  assert.equal(await newerRelease("0.2.0", answer(true, release)), null);
});

test("404 of a private repository, a network error or odd JSON mean no news", async () => {
  assert.equal(await newerRelease("0.1.0", answer(false, {})), null);
  assert.equal(await newerRelease("0.1.0", async () => { throw new Error("offline"); }), null);
  assert.equal(await newerRelease("0.1.0", answer(true, { tag_name: 5 })), null);
});

const NEWS = [{ version: "1.3.0", items: ["a"] }, { version: "1.4.0", items: ["b", "c"] }];

test("the news since the version last seen, or only this version's after the first start", () => {
  assert.deepEqual(unseenNews("1.4.0", "1.2.0", NEWS).map(n => n.version), ["1.3.0", "1.4.0"]);
  assert.deepEqual(unseenNews("1.4.0", "1.3.0", NEWS).map(n => n.version), ["1.4.0"]);
  assert.deepEqual(unseenNews("1.4.0", "1.4.0", NEWS), []);
  assert.deepEqual(unseenNews("1.3.0", null, NEWS).map(n => n.version), ["1.3.0"]);
  assert.deepEqual(unseenNews("1.3.1", null, NEWS), [], "a patch release without news says nothing");
});

test("the news shows once, as a toast, and never in a browser", () => {
  const store = new Map();
  const storage = { getItem: k => store.get(k) ?? null, setItem: (k, v) => store.set(k, v) };
  const shown = [];
  const toast = (...args) => shown.push(args);
  showNews(toast, { version: "1.4.0" }, storage);
  showNews(toast, { version: "1.4.0" }, storage);
  showNews(toast, undefined, storage);
  assert.equal(shown.length, 1);
  assert.equal(shown[0][0], "BLECHTRIBE 1.4 ist da. Was neu ist, steht unter Changelogs.");
  assert.deepEqual(shown[0].slice(1), ["info", { long: true }]);
});

test("the toast names the newest unseen version, also when the notes run newest first", () => {
  const store = new Map([["gelumpe.newsSeen", "1.4.5"]]);
  const storage = { getItem: k => store.get(k) ?? null, setItem: (k, v) => store.set(k, v) };
  const shown = [];
  showNews((...args) => shown.push(args), { version: "1.4.7" }, storage);
  assert.equal(shown[0][0], "BLECHTRIBE 1.4.7 ist da. Was neu ist, steht unter Changelogs.");
  assert.deepEqual(unseenNews("1.4.7", "1.4.5").map(n => n.version), ["1.4.7", "1.4.6"], "the app's own release notes are the source");
});

const RELEASE = { tag_name: "v1.3.2", html_url: "https://github.com/x/y/releases/tag/v1.3.2" };

function fakeCore(run) {
  class Channel {}
  return { Channel, invoke: async (command, args) => run(command, args) };
}

test("the install shows the progress, then says what happens next", async () => {
  const labels = [], toasts = [], pages = [];
  const core = fakeCore((command, args) => {
    assert.equal(command, "update_install");
    assert.equal(args.tag, "v1.3.2");
    args.events.onmessage({ stage: "download", received: 50, total: 200 });
    args.events.onmessage({ stage: "install" });
    return { file: "/Users/x/Downloads/a.dmg", quits: false };
  });
  const ok = await installRelease(RELEASE, { core, toast: (...a) => toasts.push(a), label: t => labels.push(t), openPage: u => pages.push(u) });
  assert.equal(ok, true);
  assert.deepEqual(labels, ["Lade …", "Lade … 25 %", "Installation startet …", "Installation geöffnet"]);
  assert.equal(toasts.length, 1);
  assert.equal(toasts[0][1], "ok");
  assert.deepEqual(pages, []);
});

test("on Android the entry is as before once the system's install dialog is open", async () => {
  const labels = [], toasts = [], pages = [];
  const core = fakeCore((command, args) => {
    args.events.onmessage({ stage: "download", received: 100, total: 200 });
    args.events.onmessage({ stage: "install", inPlace: false });
    return { file: null, quits: false, restarts: false };
  });
  const ok = await installRelease(BETA, { core, toast: (...a) => toasts.push(a), label: t => labels.push(t), openPage: u => pages.push(u) });
  assert.equal(ok, true);
  assert.deepEqual(labels, ["Lade …", "Lade … 50 %", "Installation startet …", "Neue Version verfügbar"]);
  assert.deepEqual([toasts, pages], [[], []]);
});

test("an update in place says the app restarts", async () => {
  const labels = [], toasts = [], pages = [];
  const core = fakeCore((command, args) => {
    args.events.onmessage({ stage: "download", received: 100, total: 200 });
    args.events.onmessage({ stage: "install", inPlace: true });
    return { file: null, quits: true, restarts: true };
  });
  const ok = await installRelease(RELEASE, { core, toast: (...a) => toasts.push(a), label: t => labels.push(t), openPage: u => pages.push(u) });
  assert.equal(ok, true);
  assert.deepEqual(labels, ["Lade …", "Lade … 50 %", "Wird installiert, die App startet gleich neu …", "App startet neu"]);
  assert.deepEqual(toasts, [["Die neue Version ist installiert. Die App startet neu.", "ok"]]);
  assert.deepEqual(pages, []);
});

test("a failure shows the error and falls back to the release page", async () => {
  const labels = [], toasts = [], pages = [];
  const core = fakeCore(() => { throw "Das Release hat keine Datei für dieses System."; });
  const ok = await installRelease(RELEASE, { core, toast: (...a) => toasts.push(a), label: t => labels.push(t), openPage: u => pages.push(u) });
  assert.equal(ok, false);
  assert.equal(labels.at(-1), "Neue Version verfügbar");
  assert.equal(toasts[0][1], "error");
  assert.match(toasts[0][0], /Das Release hat keine Datei/);
  assert.equal(toasts[0][2].errorCode, "update.failed");
  assert.deepEqual(pages, [RELEASE.html_url]);
});

test("without the desktop bridge the release page opens", async () => {
  const pages = [];
  assert.equal(await installRelease(RELEASE, { core: undefined, toast() {}, openPage: u => pages.push(u) }), false);
  assert.deepEqual(pages, [RELEASE.html_url]);
});
