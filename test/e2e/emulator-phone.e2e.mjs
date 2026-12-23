import { test, before, after } from "node:test";
import assert from "node:assert/strict";
import { setUp, go } from "./harness.mjs";
import { fakeService, TOKEN } from "./support/fake-emu.mjs";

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
});

test("phone: held upright, no key of the device is under 22 px and none covers another", async () => {
  const { page } = await phonePage();
  for (const width of [360, 412]) {
    await page.setViewportSize({ width, height: 800 });
    const { small, covered, over } = await page.evaluate(() => {
      const nodes = [...document.querySelectorAll("#cee-e2 .cee-e2-at")].filter(n => n.matches("button, .cee-e2-control, .cee-e2-touchpad") && n.offsetParent);
      const box = nodes.map(n => n.getBoundingClientRect());
      const name = n => n.id || n.textContent;
      const covered = [];
      box.forEach((a, i) => box.forEach((b, j) => {
        if (i < j && a.left < b.right - 1 && b.left < a.right - 1 && a.top < b.bottom - 1 && b.top < a.bottom - 1) covered.push(`${name(nodes[i])} / ${name(nodes[j])}`);
      }));
      return { small: nodes.filter((n, i) => Math.min(box[i].width, box[i].height) < 22).map(name), covered, over: document.documentElement.scrollWidth - innerWidth, count: nodes.length };
    });
    assert.deepEqual(small, [], `${width}`);
    assert.deepEqual(covered, [], `${width}`);
    assert.ok(over <= 0, `${width}: the page is ${over} px too wide`);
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

test("phone: a start that fails says why", async () => {
  const { page, app } = await phonePage();
  app.error = "Diese App enthält keinen Emulator.";
  await page.click("#cee-e2-power");
  await page.getByText("Der Emulator startet nicht: Diese App enthält keinen Emulator.").first().waitFor();
});
