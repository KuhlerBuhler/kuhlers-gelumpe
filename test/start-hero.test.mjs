import { test } from "node:test";
import assert from "node:assert/strict";
import { fallAt, getFor, startGet, RELEASE_PAGE, nextTitle, shortVersion } from "../site/app/start-hero.mjs";
import { VERSION } from "../data/app-version.mjs";
import { LANGUAGES } from "../site/app/i18n.mjs";

const start = { x: 600, y: 500 };
const end = { x: 640, y: 1100 };
const hold = 400;
const at = scroll => fallAt({ start, end, hold, scroll, size: 72 });

test("Blechy rides up with the page, standing, until he reaches the hold line", () => {
  for (const scroll of [0, 50, 100]) {
    const p = at(scroll);
    assert.equal(p.y, start.y - scroll);
    assert.equal(p.x, start.x);
    assert.equal(p.standing, true);
    assert.equal(p.turn, 0);
  }
});

test("past the hold line he falls, spinning, and never moves up on the screen", () => {
  let last = -Infinity;
  for (let scroll = 101; scroll < 500; scroll += 7) {
    const p = at(scroll);
    if (p.standing) break;
    assert.ok(p.y >= last, `y ${p.y} at ${scroll}`);
    assert.ok(p.turn > 0 && p.turn < 360);
    last = p.y;
  }
});

test("he lands on the card and stays there: his screen spot follows the card from then on", () => {
  const far = at(2000);
  assert.equal(far.standing, true);
  assert.equal(far.turn, 360);
  assert.equal(far.x, end.x);
  assert.equal(far.y, end.y - 2000);
  // where the fall ends, the falling path meets the card's spot
  let s = 100;
  while (!at(s + 1).standing) s++;
  assert.ok(Math.abs(at(s).y - (end.y - s)) < 3, "no jump at the landing");
});

const release = ["GELUMPE_1.5.0_aarch64.dmg", "GELUMPE_1.5.0_x64.dmg", "GELUMPE_1.5.0_x64-setup.exe", "GELUMPE_1.5.0_amd64.AppImage", "BLECH.patch"]
  .map(name => ({ name, browser_download_url: `https://example.invalid/${name}` }));
const withApk = [...release, { name: "GELUMPE_1.5.0_universal.apk", browser_download_url: "https://example.invalid/app.apk" }];

test("the second button: install in the app, the app file in a browser, nothing on an iPhone", () => {
  assert.deepEqual(getFor({ inApp: true, system: "windows", assets: release }), { href: "#patcher", key: "start.get.install", file: false });
  assert.deepEqual(getFor({ inApp: true, system: "android", assets: null }), { href: "#patcher", key: "start.get.install", file: false }, "the Android app installs too");
  assert.deepEqual(getFor({ inApp: false, system: "windows", assets: release }), { href: "https://example.invalid/GELUMPE_1.5.0_x64-setup.exe", key: "changelog.app.windows", file: true });
  assert.deepEqual(getFor({ inApp: false, system: "linux", assets: release }), { href: "https://example.invalid/GELUMPE_1.5.0_amd64.AppImage", key: "changelog.app.linux", file: true });
  assert.deepEqual(getFor({ inApp: false, system: "mac", assets: null }), { href: "#changelog", key: "start.get.mac", file: false }, "a Mac picks its chip on the changelogs");
  assert.deepEqual(getFor({ inApp: false, system: "windows", assets: null }), { href: RELEASE_PAGE, key: "start.get.app", file: false }, "GitHub unreachable: the release page");
  assert.equal(getFor({ inApp: false, system: "android", assets: release }), null, "no APK yet: no button");
  assert.deepEqual(getFor({ inApp: false, system: "android", assets: withApk }), { href: "https://example.invalid/app.apk", key: "changelog.app.android", file: true });
  assert.equal(getFor({ inApp: false, system: "ios", assets: withApk }), null);
  assert.equal(getFor({ inApp: false, system: null, assets: release }), null);
});

function fakeLink() {
  const text = { dataset: {}, textContent: "" };
  const attrs = {};
  return {
    text, hidden: true, href: "",
    querySelector: () => text,
    set target(v) { attrs.target = v; }, get target() { return attrs.target; },
    set rel(v) { attrs.rel = v; }, get rel() { return attrs.rel; },
    removeAttribute: name => { delete attrs[name]; },
  };
}

test("the button looks the newest release up and links its file; a failed lookup keeps the release page", async () => {
  const asked = [];
  const ok = async url => { asked.push(url); return { ok: true, json: async () => ({ assets: release }) }; };
  const link = fakeLink();
  await startGet(link, { inApp: false, system: "windows", fetchImpl: ok });
  assert.equal(asked.length, 1);
  assert.equal(link.hidden, false);
  assert.equal(link.href, "https://example.invalid/GELUMPE_1.5.0_x64-setup.exe");
  assert.equal(link.text.dataset.i18n, "changelog.app.windows");
  assert.equal(link.text.textContent, "App für Windows");
  assert.equal(link.target, undefined, "a file downloads in place");

  const down = fakeLink();
  await startGet(down, { inApp: false, system: "linux", fetchImpl: async () => { throw new Error("offline"); } });
  assert.equal(down.href, RELEASE_PAGE);
  assert.equal(down.target, "_blank");

  const app = fakeLink();
  await startGet(app, { inApp: true, system: "mac", fetchImpl: async () => assert.fail("the app needs no lookup") });
  assert.equal(app.href, "#patcher");
  assert.ok(app.text.textContent.includes(`BLECHTRIBE ${shortVersion(VERSION)}`), "the button names the version it installs");
  assert.deepEqual(["1.5.0", "1.5.0-beta.131", "1.4.11", "1.10.0"].map(shortVersion), ["1.5", "1.5", "1.4.11", "1.10"]);

  const phone = fakeLink();
  await startGet(phone, { inApp: false, system: "ios", fetchImpl: async () => assert.fail("an iPhone needs no lookup") });
  assert.equal(phone.hidden, true);
});

test("the title's sentences come round and round, one per visit", () => {
  assert.deepEqual([-1, 0, 1, 9].map(i => nextTitle(i, 10)), [0, 1, 2, 0]);
});

test("in every language the blue part ends with its word, so no punctuation can slip onto a line of its own", async () => {
  for (const [id] of LANGUAGES) {
    const table = (await import(`../site/app/i18n-${id}.mjs`)).default;
    const sentences = Object.entries(table).filter(([key, value]) => key.startsWith("start.title.") && value.includes("cee-start-hl"));
    assert.equal(sentences.length, 9, id);
    for (const [key, value] of sentences) assert.match(value, /<\/em>( |$)/, `${id} ${key}`);
  }
});

test("a single sentence stays where it is", () => {
  assert.equal(nextTitle(0, 1), 0);
  assert.equal(nextTitle(0, 0), 0);
});
