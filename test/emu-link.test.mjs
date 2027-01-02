import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { appLog, emuBase, emuFragment, emuHash, emuOwnPath, parseEmuLink, phoneEmulator, withService } from "../site/app/emu-link.mjs";

const withPage = (origin, work) => {
  globalThis.location = { origin };
  try {
    return work();
  } finally {
    delete globalThis.location;
  }
};

test("the emulator is reached at its own port, or through the page's path behind a proxy", () => {
  withPage("https://blech.example", () => {
    assert.equal(emuBase({ port: 8740, token: "k" }), "http://127.0.0.1:8740");
    assert.equal(emuBase({ port: 8740, token: "k", path: "/emu-service" }), "https://blech.example/emu-service");
    assert.equal(emuBase({ port: 8740, token: "k", path: "/emu-service/" }), "https://blech.example/emu-service", "no double slash before a route");
    assert.equal(emuBase(null), "");
  });
});

test("a path that leaves the page's origin is no link: key and firmware stay here", () => {
  withPage("https://blech.example", () => {
    for (const path of ["//evil.example/x", "/\\evil.example/x", "https://evil.example/x", "evil.example/x"]) {
      assert.equal(emuOwnPath(path), null, path);
      assert.equal(parseEmuLink(`#emu=${path}:k`), null, path);
      assert.equal(emuBase({ path, token: "k" }), "", path);
    }
    assert.equal(emuOwnPath("/emu-service"), "/emu-service");
    assert.equal(emuBase({ path: "//evil.example/x", token: "k" }), "", "a server answer is checked too");
  });
});

test("a link is a port or a path on this page, nothing else", () => {
  withPage("https://blech.example", () => {
    assert.deepEqual(parseEmuLink("#emu=8740:k"), { port: 8740, token: "k" });
    assert.deepEqual(parseEmuLink("#foo&emu=/emu-service:k"), { path: "/emu-service", token: "k" });
    assert.deepEqual(parseEmuLink("#emu=/emu-service/:k"), { path: "/emu-service", token: "k" }, "a trailing slash is not a route");
    assert.equal(parseEmuLink("#emu"), null);
    assert.equal(parseEmuLink(""), null);
  });
});

test("the emulator's own window carries the path when there is one, else the port", () => {
  assert.equal(emuHash({ port: 8740, token: "k" }), "8740:k");
  assert.equal(emuHash({ port: 8740, token: "k", path: "/emu-service" }), "/emu-service:k");
});

test("the ESX-1's service is the esx part of the link, by port or by path on this page", () => {
  withPage("https://blech.example", () => {
    assert.deepEqual(parseEmuLink("#emu=8740:k&esx=8741:x"), { port: 8740, token: "k", esx: { port: 8741, token: "x" } });
    assert.deepEqual(parseEmuLink("#esx=8741:x"), { esx: { port: 8741, token: "x" } }, "the ESX-1's service alone");
    assert.deepEqual(parseEmuLink("#emu=/emu-service:k&esx=/esx-service:x").esx, { path: "/esx-service", token: "x" });
    assert.deepEqual(parseEmuLink("#emu=8740:k&esx=//evil.example/x:x"), { port: 8740, token: "k" }, "an esx part that leads elsewhere is dropped");
    assert.equal(emuBase({ esx: { port: 8741, token: "x" } }), "", "a link without the Electribe 2's service has no base");
    assert.equal(emuBase({ port: 8741, token: "x" }), "http://127.0.0.1:8741");
    assert.equal(emuFragment({ port: 8740, token: "k", esx: { port: 8741, token: "x" } }), "emu=8740:k&esx=8741:x");
    assert.equal(emuFragment({ esx: { path: "/esx-service", token: "x" } }), "esx=/esx-service:x");
    assert.equal(emuFragment(null), "");
  });
});

test("the desktop app opens the page with both links in the form read here", () => {
  // src-tauri/src/desktop.rs: page_url and the link names of its two services; its tokens are 22 of [A-Za-z0-9_-] (token).
  const app = readFileSync(new URL("../src-tauri/src/desktop.rs", import.meta.url), "utf8");
  assert.match(app, /"index\.html#\{emu\}=\{port\}:\{token\}&\{esx\}=\{esx_port\}:\{esx_token\}"/);
  assert.match(app, /let \(emu, esx\) = \(E2\.link, ESX\.link\);/);
  assert.match(app, /static E2: Kind = Kind \{[^}]*link: "emu",/);
  assert.match(app, /static ESX: Kind = Kind \{[^}]*link: "esx",/);
  withPage("tauri://localhost", () => {
    assert.deepEqual(parseEmuLink("#emu=49152:Ab_9-cdEFghIJklMNopQRs&esx=49153:zz-YY_00aaBBccDDeeFFgg"), {
      port: 49152, token: "Ab_9-cdEFghIJklMNopQRs", esx: { port: 49153, token: "zz-YY_00aaBBccDDeeFFgg" },
    });
  });
});

test("the app's messages name the log the app writes for that device's service", async () => {
  const read = rel => readFileSync(new URL(rel, import.meta.url), "utf8");
  const app = read("../src-tauri/src/desktop.rs");
  for (const [kind, which] of [["E2", "e2"], ["ESX", "esx"]]) {
    const log = appLog(which).replace(/\./g, "\\.");
    assert.match(app, new RegExp(`static ${kind}: Kind = Kind \\{[^}]*log: "${log}",`), `${kind}: ${appLog(which)}`);
  }
  assert.notEqual(appLog("esx"), appLog("e2"));
  const de = (await import("../site/app/i18n-de.mjs")).default;
  const page = read("../site/app/emulator.mjs") + read("../site/app/sdcard.mjs");
  for (const key of ["emu.start.app", "emu.api.app", "sd.appEmuDown", "sd.appEmuSilent"]) {
    assert.match(de[key], /~\/\.gelumpe\/\{log\}\.$/, key);
    assert.match(page, new RegExp(`t\\("${key.replace(/\./g, "\\.")}", \\{ log: appLog\\(`), `${key} gets its log`);
  }
});

test("only the Android app has services of its own to start", async () => {
  const asked = [];
  const __TAURI__ = { core: { invoke: async (command, args) => { asked.push([command, args?.device]); return { port: 1, token: "k" }; } } };
  assert.equal(phoneEmulator({}), null);
  assert.equal(phoneEmulator({ __TAURI__ }), null, "the desktop app starts its service itself");
  assert.deepEqual(await phoneEmulator({ __TAURI__, __GELUMPE_MOBILE: {} }).start("e2"), { port: 1, token: "k" });
  await phoneEmulator({ __TAURI__, __GELUMPE_MOBILE: {} }).ended("esx");
  await phoneEmulator({ __TAURI__, __GELUMPE_MOBILE: {} }).card("esx");
  await phoneEmulator({ __TAURI__, __GELUMPE_MOBILE: {} }).log();
  assert.deepEqual(asked, [["emulator_start", "e2"], ["emulator_ended", "esx"], ["emulator_card", "esx"], ["emulator_log", undefined]]);
});

test("the link takes and loses the service of one device and keeps the other's", () => {
  const e2 = { port: 1, token: "a" }, esx = { port: 2, token: "b" };
  assert.deepEqual(withService(null, "esx", esx), { esx });
  assert.deepEqual(withService({ esx }, "e2", e2), { ...e2, esx });
  assert.deepEqual(withService({ ...e2, esx }, "e2", null), { esx });
  assert.deepEqual(withService({ ...e2, esx }, "esx", null), e2);
  assert.equal(withService(e2, "e2", null), null);
});
