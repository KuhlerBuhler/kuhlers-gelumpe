import { test, before, after } from "node:test";
import assert from "node:assert/strict";
import { setUp, go } from "./harness.mjs";
import { fakeService, TOKEN } from "./support/fake-emu.mjs";
import { makeEsxPart } from "../helpers.mjs";

// The page in the Android app: the service comes from the app's commands (src-tauri/src/emulator.rs), stood in for here.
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

/** `app.start` throws or gives a new service, `app.why` is what the app says about one that is gone. */
async function phonePage() {
  const app = { calls: [], services: [], why: "stopped", error: null };
  const page = await h.page();
  await page.exposeFunction("phoneInvoke", async command => {
    app.calls.push(command);
    if (command === "emulator_ended") return { ok: app.why };
    if (command !== "emulator_start") return { error: "unbekannt" };
    if (app.error) return { error: app.error };
    const fake = await fakeService(new URL(h.url).origin);
    open.push(fake);
    app.services.push(fake);
    return { ok: { port: fake.port, token: TOKEN } };
  });
  await page.addInitScript(() => {
    window.__GELUMPE_MOBILE = { version: "0.0.0", platform: "android" };
    window.__TAURI__ = { core: { Channel: class {}, invoke: async command => {
      const { ok, error } = await window.phoneInvoke(command);
      if (error) throw error;
      return ok;
    } } };
  });
  await page.goto(h.url);
  await go(page, "emu");
  await page.setInputFiles("#cee-emu-vsb", h.file("system.vsb", new Uint8Array(0x200100)));
  await page.locator("#cee-emu-vsb ~ .ui-dropzone-files", { hasText: "erkannt" }).waitFor();
  const starts = () => app.calls.filter(c => c === "emulator_start").length;
  const running = () => page.locator("#cee-emu-status", { hasText: "läuft" }).waitFor();
  return { page, app, starts, running };
}

test("phone: the power key starts the service, and nothing starts before it", async () => {
  const { page, app, starts, running } = await phonePage();
  assert.equal(starts(), 0);
  assert.equal(await page.locator("#cee-emu-pop").evaluate(n => n.hidden), true, "no second window on a phone");
  await page.click("#cee-e2-power");
  await running();
  assert.equal(starts(), 1);
  assert.equal(app.services[0].seen.firmware, 0x200100);
  await page.click("#cee-sd-menu-button");
  await page.click("#cee-sd-open");
  assert.equal(app.calls.at(-1), "emulator_card", "the phone's file manager shows the card");
  assert.deepEqual(app.services[0].seen.sdCalls, [], "the service has no file manager to open");
  await page.click("#cee-settings-button");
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
    return page.evaluate(() => {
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
  while (app.calls.filter(c => c === "emulator_ended").length < 2) await page.waitForTimeout(50);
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

test("phone: the ESX-1 says that it runs in the app on a computer, and the Electribe 2's service stays off", async () => {
  const { page, starts } = await phonePage();
  await page.setInputFiles("#cee-emu-vsb", ["BFS", "BSS", "BDS"].map(kind => h.file(`ESX0102.${kind}`, makeEsxPart(kind, { size: 512 }))));
  await page.click("#cee-esx-power");
  await page.getByText("Die ESX-1 läuft im Emulator nur in der App am Rechner.").first().waitFor();
  assert.equal(starts(), 0);
});
