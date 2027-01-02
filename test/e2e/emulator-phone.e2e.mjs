import { test, before, after } from "node:test";
import assert from "node:assert/strict";
import { setUp, go, pickModel } from "./harness.mjs";
import { fakeService, fakeEsxService, TOKEN, ESX_TOKEN } from "./support/fake-emu.mjs";
import { makeEsxPart } from "../helpers.mjs";

// The page in the Android app: each device's service comes from the app's commands (src-tauri/src/emulator.rs), stood in for here.
const open = [];
let h;
before(async () => { h = await setUp(); });
after(async () => {
  for (const fake of open) end(fake);
  await h.tearDown();
});

function end(fake) {
  fake.server.closeAllConnections();
  fake.server.close();
}

/** `app.services` are the services the app has started, `app.why` is what it says about one that is gone; `app.calls` has each command and its device. */
async function phonePage() {
  const app = { calls: [], services: [], why: "stopped", error: null };
  const page = await h.page();
  await page.exposeFunction("phoneInvoke", async (command, { device } = {}) => {
    app.calls.push(device ? `${command} ${device}` : command);
    if (command === "emulator_ended") return { ok: app.why };
    if (command !== "emulator_start") return { error: "unbekannt" };
    if (app.error) return { error: app.error };
    const fake = await (device === "esx" ? fakeEsxService : fakeService)(new URL(h.url).origin);
    open.push(fake);
    app.services.push(fake);
    return { ok: { port: fake.port, token: device === "esx" ? ESX_TOKEN : TOKEN } };
  });
  await page.addInitScript(() => {
    window.__GELUMPE_MOBILE = { version: "0.0.0", platform: "android" };
    window.__TAURI__ = { core: { Channel: class {}, invoke: async (command, args) => {
      const { ok, error } = await window.phoneInvoke(command, args);
      if (error) throw error;
      return ok;
    } } };
  });
  await page.goto(h.url);
  await go(page, "emu");
  await page.setInputFiles("#cee-emu-vsb", h.file("system.vsb", new Uint8Array(0x200100)));
  await page.locator("#cee-emu-vsb ~ .ui-dropzone-files", { hasText: "erkannt" }).waitFor();
  const starts = (device = "e2") => app.calls.filter(c => c === `emulator_start ${device}`).length;
  const running = () => page.locator("#cee-emu-status", { hasText: "läuft" }).waitFor();
  return { page, app, starts, running };
}

test("phone: no file field names a type Android knows next to one it does not, its chooser would hide the second", async () => {
  const { page } = await phonePage();
  for (const [area, id] of [["anim", "cee-anim-file"], ["own-ifx", "cee-bk-open"]]) {
    await go(page, area);
    await page.locator(`#${id}`).waitFor({ state: "attached" });
  }
  // the windows that add to a catalog have a field only while they are open
  await go(page, "sample-catalog");
  await page.click("#cee-cat-new");
  await page.locator("#cee-add-files").waitFor({ state: "attached" });
  const known = /^(image\/.*|\.(gif|png|jpe?g|webp|bmp|json|zip|wav))$/i;
  const mixed = await page.locator("input[type=file][accept]").evaluateAll((fields, source) => fields
    .filter(f => new Set(f.accept.split(",").map(x => new RegExp(source, "i").test(x))).size > 1).map(f => `${f.id}: ${f.accept}`), known.source);
  assert.deepEqual(mixed, []);
});

test("phone: the power key starts the service, and nothing starts before it", async () => {
  const { page, app, starts, running } = await phonePage();
  assert.equal(starts(), 0);
  assert.equal(await page.locator("#cee-emu-pop").evaluate(n => n.hidden), true, "no second window on a phone");
  await page.click("#cee-e2-power");
  await running();
  assert.equal(starts(), 1);
  assert.equal(app.services[0].seen.firmware, 0x200100);
  await go(page, "settings");
  await page.click("#cee-emu-log");
  assert.equal(app.calls.at(-1), "emulator_log", "the log goes to another app");
});

test("phone: the device keeps its proportions, fits the width and no label runs into another", async () => {
  const { page } = await phonePage();
  for (const [width, height] of [[360, 780], [412, 892], [892, 412]]) {
    await page.setViewportSize({ width, height });
    const { ratio, share, covered, over } = await page.evaluate(() => {
      const body = document.querySelector("#cee-e2 .cee-e2-body").getBoundingClientRect();
      const labels = [...document.querySelectorAll("#cee-e2 :is(.cee-e2-control .cee-e2-label, .cee-e2-section-name)")].map(n => {
        const range = document.createRange();
        range.selectNodeContents(n);
        return [n.textContent, range.getBoundingClientRect()];
      });
      const covered = [];
      labels.forEach(([a, p], i) => labels.forEach(([b, q], j) => {
        if (i < j && p.left < q.right && q.left < p.right && p.top < q.bottom - 1 && q.top < p.bottom - 1) covered.push(`${a} / ${b}`);
      }));
      return { ratio: body.width / body.height, share: body.width / innerWidth, covered, over: document.documentElement.scrollWidth - innerWidth };
    });
    assert.ok(Math.abs(ratio - 1021 / 568) < 0.02, `${width}: ${ratio}`);
    if (width < height) assert.ok(share > 0.85, `${width}: the device takes ${share} of the width`);
    assert.deepEqual(covered, [], `${width}`);
    assert.ok(over <= 0, `${width}: the page is ${over} px too wide`);
  }
});

test("phone: held sideways the whole device is on the screen, larger with the top bar folded away", async () => {
  const { page } = await phonePage();
  await page.setViewportSize({ width: 860, height: 380 });
  const device = async () => {
    await page.waitForTimeout(300);
    return page.evaluate(async () => {
      // On a busy machine the area still moves its last fraction of a pixel into place after that.
      await Promise.all(document.getAnimations().filter(a => a.effect.getComputedTiming().endTime !== Infinity).map(a => a.finished));
      const r = document.querySelector("#cee-e2 .cee-e2-body").getBoundingClientRect();
      const pad = getComputedStyle(document.querySelector("#cee-e2 .cee-e2-pad"));
      return { top: r.top, bottom: r.bottom, width: r.width, bar: document.querySelector("#cee-navbar").offsetHeight, scrolls: document.documentElement.scrollHeight > innerHeight, round: parseFloat(pad.borderRadius) / parseFloat(pad.width) };
    });
  };
  const open = await device();
  assert.ok(open.top >= open.bar && open.bottom <= 380 && !open.scrolls, JSON.stringify(open));
  // The empty test file earns an error message, and that lies above the button.
  await page.evaluate(() => document.querySelector("#app-toasts").replaceChildren());
  await page.click("#cee-nav-fold");
  const folded = await device();
  assert.equal(folded.bar, 0);
  assert.ok(folded.top >= 0 && folded.bottom <= 380 && !folded.scrolls && folded.width > open.width * 1.15, JSON.stringify({ open, folded }));
  assert.ok(folded.round < 0.25, `the pads stay rounded squares: ${folded.round}`);
  await page.click("#cee-nav-fold");
  assert.deepEqual(await device(), open);
  await page.setViewportSize({ width: 380, height: 860 });
  assert.ok((await device()).round < 0.25);
  assert.equal(await page.locator("#cee-nav-fold").isVisible(), false);
});

test("phone: held sideways the background reaches the edges and every control keeps clear of the camera", async () => {
  const { page } = await phonePage();
  await page.setViewportSize({ width: 780, height: 360 });
  const cdp = await page.context().newCDPSession(page);
  const camera = 40;
  const places = async insets => {
    await cdp.send("Emulation.setSafeAreaInsetsOverride", { insets });
    await page.waitForTimeout(300);
    return page.evaluate(() => {
      const box = selector => { const r = document.querySelector(selector).getBoundingClientRect(); return [r.left, r.right]; };
      return { ground: box(".cee-bg"), bar: box("#cee-navbar"), menu: box(".cee-menu"), fold: box("#cee-nav-fold"), device: box("#cee-e2 .cee-e2-body"), over: document.documentElement.scrollWidth - innerWidth };
    });
  };
  for (const [side, insets] of [["left", { left: camera }], ["right", { right: camera }]]) {
    const at = await places(insets);
    const text = `${side}: ${JSON.stringify(at)}`;
    for (const edge of [at.ground, at.bar]) assert.ok(edge[0] <= 0 && edge[1] >= 780, text);
    for (const control of [at.menu, at.fold, at.device]) {
      if (side === "left") assert.ok(control[0] >= camera, text);
      else assert.ok(control[1] <= 780 - camera, text);
    }
    assert.ok(at.over <= 0, text);
  }
  await page.evaluate(() => document.querySelector("#app-toasts").replaceChildren());
  await page.click("#cee-nav-fold");
  for (const insets of [{}, { left: camera }, { right: camera }]) {
    const at = await places(insets);
    const text = `folded, ${JSON.stringify({ insets, ...at })}`;
    assert.ok(at.device[0] >= (insets.left ?? 0) && at.device[1] <= at.fold[0], text);
    assert.ok(at.device[1] - at.device[0] > 600 && at.over <= 0, text);
  }
});

test("phone: a crashed service is started again on its new port with the same firmware, once", async () => {
  const { page, app, starts, running } = await phonePage();
  await page.click("#cee-e2-power");
  await running();
  app.why = "crashed";
  end(app.services[0]);
  await page.waitForFunction(() => document.querySelector("#cee-e2").dataset.power !== "on");
  await running();
  assert.equal(starts(), 2);
  assert.equal(app.services[1].seen.firmware, 0x200100, "the new service gets the firmware again");
  end(app.services[1]);
  while (app.calls.filter(c => c === "emulator_ended e2").length < 2) await page.waitForTimeout(50);
  await page.waitForTimeout(500);
  assert.equal(starts(), 2, "a firmware that takes the service down again is not started a third time");
});

test("phone: a service the person or Android ended stays off until the power key", async () => {
  for (const [why, text] of [["stopped", "noch nicht gestartet"], ["memory", "Arbeitsspeicher"]]) {
    const { page, app, starts, running } = await phonePage();
    await page.click("#cee-e2-power");
    await running();
    app.why = why;
    end(app.services[0]);
    await page.locator("#cee-emu-status", { hasText: text }).waitFor();
    assert.equal(starts(), 1, why);
    await page.click("#cee-e2-power");
    await running();
    assert.equal(starts(), 2, why);
    assert.equal(app.services[1].seen.firmware, 0x200100, why);
  }
});

test("phone: the firmware check starts the service by itself", async () => {
  const { page, app, starts } = await phonePage();
  const check = () => page.evaluate(async () => {
    const { emulatorPanel } = await import("/app/emulator.mjs");
    window.panel ??= emulatorPanel(document.createElement("div"));
    return window.panel.check(new Uint8Array(4), new Uint8Array(4), [], [], () => {}).then(report => report.ok, e => e.message);
  });
  app.error = "kein Platz";
  assert.match(await check(), /startet nicht: kein Platz/);
  app.error = null;
  assert.equal(await check(), true);
  assert.equal(starts(), 2);
  assert.equal(app.services[0].seen.check.length, 8);
});

test("phone: a start that fails says why", async () => {
  const { page, app } = await phonePage();
  app.error = "Diese App enthält keinen Emulator.";
  await page.click("#cee-e2-power");
  await page.getByText("Der Emulator startet nicht: Diese App enthält keinen Emulator.").first().waitFor();
});

const ESX_FILES = ["BFS", "BSS", "BDS"].map(kind => [`ESX0102.${kind}`, makeEsxPart(kind, { size: 512 })]);
const esxOn = page => page.waitForFunction(() => document.querySelector("#cee-esx").dataset.power === "on");

test("phone: the ESX-1 has a service of its own, next to the Electribe 2's", async () => {
  const { page, app, starts, running } = await phonePage();
  await page.click("#cee-e2-power");
  await running();
  await page.setInputFiles("#cee-emu-vsb", ESX_FILES.map(([name, bytes]) => h.file(name, bytes)));
  await page.click("#cee-esx-power");
  await esxOn(page);
  assert.deepEqual([starts("e2"), starts("esx")], [1, 1]);
  assert.equal(app.services[1].seen.firmware, 3 * 512);
  await page.click("#cee-sd-menu-button");
  await page.click("#cee-sd-open");
  assert.equal(app.calls.at(-1), "emulator_card esx", "the phone's file manager shows the card");
  assert.deepEqual(app.services[1].seen.sdCalls, [], "the service has no file manager to open");
  await pickModel(page, "e2");
  await page.click("#cee-e2-power");
  await running();
  assert.deepEqual([starts("e2"), starts("esx")], [1, 1], "both services stay");
});

test("phone: a crash of the ESX-1's service leaves the Electribe 2's alone", async () => {
  const { page, app, starts, running } = await phonePage();
  await page.click("#cee-e2-power");
  await running();
  await page.setInputFiles("#cee-emu-vsb", ESX_FILES.map(([name, bytes]) => h.file(name, bytes)));
  await page.click("#cee-esx-power");
  await esxOn(page);
  app.why = "crashed";
  end(app.services[1]);
  await page.waitForFunction(() => document.querySelector("#cee-esx").dataset.power !== "on");
  await esxOn(page);
  assert.equal(starts("esx"), 2);
  assert.equal(app.services[2].seen.firmware, 3 * 512, "the new service gets the firmware again");
  await pickModel(page, "e2");
  await page.click("#cee-e2-power");
  await running();
  assert.equal(starts("e2"), 1);
});

test("phone: a crash before the start was answered: the new service gets the firmware, the late answer does not count", async () => {
  const { page, app, starts } = await phonePage();
  await page.setInputFiles("#cee-emu-vsb", ESX_FILES.map(([name, bytes]) => h.file(name, bytes)));
  let answer;
  const late = new Promise(ok => { answer = ok; });
  await page.route("**/start", async route => {
    const response = await route.fetch();
    await late;
    await route.fulfill({ response });
  }, { times: 1 });
  await page.click("#cee-esx-power");
  await esxOn(page);
  app.why = "crashed";
  end(app.services[0]);
  await page.waitForFunction(() => document.querySelector("#cee-esx").dataset.power !== "on");
  await page.waitForTimeout(500);
  answer();
  await esxOn(page);
  assert.equal(starts("esx"), 2);
  assert.equal(app.services[1].seen.firmware, 3 * 512);
});
