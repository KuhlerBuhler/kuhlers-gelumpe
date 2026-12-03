import { test } from "node:test";
import assert from "node:assert/strict";
import { emuBase, emuFragment, emuHash, emuOwnPath, parseEmuLink } from "../site/app/emu-link.mjs";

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
