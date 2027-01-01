import { test, before, after } from "node:test";
import assert from "node:assert/strict";
import { setUp, sdMenu, connectReal, go } from "./harness.mjs";
import { aiApp } from "./support/ai-app.mjs";
import { aiStatus } from "../support/ai-status.mjs";

let h;
before(async () => { h = await setUp(); });
after(async () => { await h.tearDown(); });

const selectedTab = page => page.locator("#cee-areas [aria-selected='true']").getAttribute("data-tab");

test("the device drawing carries no brand name", async () => {
  const page = await h.page();
  await page.goto(`${h.url}#emu`);
  assert.doesNotMatch(await page.locator("#cee-e2").innerHTML(), /korg|electribe sampler/i);
});

test("the sidebar lists only the entries, the navbar names the open page, up and down walk the list", async () => {
  const page = await h.page();
  await page.goto(h.url);
  assert.equal(await selectedTab(page), "start");
  assert.deepEqual(await page.locator("#cee-areas [role=tab]:visible").allTextContents(), ["Startseite", "Features", "Blechy", "Firmware Patcher", "Emulator", "Plugins", "Studio", "SD-Karte", "Backups", "Zubehör", "Katalog", "Dateien", "Editor", "Discord", "Support me"]);
  assert.deepEqual(await page.locator("#cee-sidebar .cee-nav-group").allTextContents(), ["Willkommen", "Gerät", "Sample Manager", "Social"]);
  // What the eye reads from top to bottom, the pages that are not built yet included; those cannot be opened.
  const rows = await page.locator("#cee-sidebar .cee-nav-item:visible, #cee-sidebar .cee-nav-group").evaluateAll(all => all.map(n => [n.getBoundingClientRect().top, n.textContent.trim(), n.disabled ?? null]).sort((a, b) => a[0] - b[0]).map(([, text, off]) => (off ? `(${text})` : text)));
  assert.deepEqual(rows, [
    "Willkommen", "Startseite", "Features", "Blechy",
    "Gerät", "Firmware Patcher", "Emulator", "Plugins", "Studio", "SD-Karte", "(Recordings)", "Backups", "Zubehör",
    "Sample Manager", "Katalog", "Dateien", "Editor",
    "Social", "Discord", "(Blech2Gether)", "(OnlyBlech)", "Support me",
  ]);
  assert.equal(await page.locator("#cee-soon-recordings").getAttribute("title"), "Kommt noch");
  await page.click("#cee-tab-patcher");
  assert.equal(await page.locator("#cee-nav-title").textContent(), "Firmware Patcher");
  assert.equal(await page.locator("#cee-area-patcher").getAttribute("hidden"), null);
  await page.keyboard.press("ArrowDown");
  assert.equal(await selectedTab(page), "emu");
  await page.keyboard.press("ArrowUp");
  await page.keyboard.press("ArrowUp");
  assert.equal(await selectedTab(page), "rescue");
  await page.click("#cee-sd-menu-button");
  assert.equal(await selectedTab(page), "rescue");
  assert.deepEqual((await page.locator("#cee-sd-menu button:visible").allTextContents()).map(text => text.trim()), ["Nicht angemeldet", "Erweiterte Einstellungen"], "logged out");
  await page.click("#cee-menu-account");
  assert.equal(await selectedTab(page), "account");
  assert.equal(await page.locator("#cee-nav-title").textContent(), "Mein Account");
  assert.equal(await page.locator("#cee-account-login").isDisabled(), true);
  // The open page has no entry in the list, so the first entry keeps the list reachable with the Tab key.
  assert.equal(await page.locator("#cee-tab-start").getAttribute("tabindex"), "0");
  await go(page, "changelog");
  assert.equal(await page.locator("#cee-tab-patcher").getAttribute("tabindex"), "0");
  await page.click("#cee-brand");
  await page.waitForFunction(() => document.querySelector("#cee-areas [aria-selected='true']")?.dataset.tab === "start");
});

test("Pattern-Werkzeuge and Samples are not offered: no tab, and #ptools and #samples land on the start page", async () => {
  const page = await h.page();
  for (const id of ["ptools", "samples"]) {
    await page.goto(`${h.url}#${id}`);
    assert.equal(await page.locator(`#cee-tab-${id}`).count(), 0, `${id} has no tab`);
    assert.equal(await selectedTab(page), "start", `#${id} does not open the page`);
    assert.equal(await page.locator(`#cee-area-${id}`).isVisible(), false);
  }
  await page.evaluate(() => localStorage.setItem("cee.area", "samples"));
  await page.goto(h.url);
  assert.equal(await selectedTab(page), "start", "a remembered hidden page is ignored");
  await page.goto(`${h.url}?labs#ptools`);
  assert.equal(await selectedTab(page), "ptools", "with ?labs the pages stay reachable for tests");
  assert.deepEqual(await page.locator("#cee-areas [role=tab]:visible").allTextContents(), ["Startseite", "Features", "Blechy", "Firmware Patcher", "Emulator", "Plugins", "Studio", "SD-Karte", "Backups", "Zubehör", "Katalog", "Dateien", "Editor", "Discord", "Support me", "Pattern-Werkzeuge", "Samples"]);
});

test("the start page names no page in the navbar; the other pages do, and every page has the settings menu", async () => {
  const page = await h.page();
  await page.goto(`${h.url}#start`);
  assert.equal(await page.locator("#cee-nav-title").isVisible(), false, "the start page has its own big title");
  assert.equal(await page.locator("#cee-sd-menu-button").isVisible(), true);
  await page.click("#cee-tab-patcher");
  assert.equal(await page.locator("#cee-nav-title").isVisible(), true);
  assert.equal(await page.locator("#cee-sd-menu-button").isVisible(), true);
  await page.click("#cee-sd-menu-button");
  assert.equal(await page.locator("#cee-menu-emu").isVisible(), false, "the emulator's rows are on its page only");
  await page.keyboard.press("Escape");
  await go(page, "settings");
  await page.waitForFunction(() => document.querySelector("#cee-tab-settings")?.getAttribute("aria-selected") === "true");
});

test("the settings menu of the emulator page has the mode switch: off is the emulator, on the real device", async () => {
  const page = await h.page({ device: true });
  await page.goto(`${h.url}#emu`);
  await page.evaluate(() => window.__ceeStubReady);
  assert.equal(await page.locator("#cee-nav-title").isVisible(), false);
  assert.equal(await page.locator("#cee-sd-menu-button").isVisible(), true);
  assert.equal(await page.locator("#cee-sd-menu-button").getAttribute("aria-label"), "Einstellungen");
  assert.equal(await page.locator(".cee-mode-title").textContent(), "Emulator");
  assert.equal(await page.locator("#cee-sd-menu #cee-mode-switch").count(), 1, "the mode switch sits in the settings menu, not in the bar");
  assert.equal(await page.locator("#cee-mode-switch").isChecked(), false);
  assert.equal(await page.locator("#cee-mode-menu").count(), 0, "no menu any more");
  assert.equal(await page.locator("#cee-sd-menu").isVisible(), false, "the settings menu starts shut");
  assert.equal(await page.locator("#cee-nav-state").getByRole("button").count(), 0, "the emulator page has no controls of its own in the bar, they are in the settings menu");
  await page.focus("#cee-sd-menu-button");
  await page.keyboard.press("Enter");
  assert.equal(await page.getAttribute("#cee-sd-menu-button", "aria-expanded"), "true", "the button opens the menu");
  assert.deepEqual((await page.locator("#cee-sd-menu").getByRole("button").allTextContents()).map(text => text.trim()), ["Nicht angemeldet", "Eigenes Fenster", "Emulator zurücksetzen", "Erweiterte Einstellungen"], "the account first, then the emulator's own window and its reset, the settings page last");
  assert.equal(await page.locator("#cee-sd-menu #cee-sd-inserted").count(), 1, "and the card's switch");
  assert.deepEqual(await page.locator("#cee-sd-menu").getByRole("radio").evaluateAll(all => all.map(r => [r.value, r.checked])), [["e2", true], ["esx", false]], "under the account the choice of the emulated device");
  assert.equal(await page.evaluate(() => document.activeElement.id), "cee-menu-account", "the focus goes to the first row");
  await page.keyboard.press("Escape");
  assert.equal(await page.locator("#cee-sd-menu").isVisible(), false, "Escape shuts it");
  assert.equal(await page.evaluate(() => document.activeElement.id), "cee-sd-menu-button", "and gives the focus back to the button");
  await page.click("#cee-sd-menu-button");
  await page.mouse.click(5, 300);
  assert.equal(await page.locator("#cee-sd-menu").isVisible(), false, "a click outside shuts it");
  await page.click("#cee-sd-menu-button");
  const rows = () => page.locator("#cee-sd-menu").locator("input, button").evaluateAll(all =>
    all.filter(n => n.getClientRects().length).map(n => [n.id || n.value, !n.matches(":disabled")]));
  const names = async () => (await rows()).map(([name]) => name);
  const usable = async () => (await rows()).filter(([, on]) => on).map(([name]) => name);
  const all = await names();
  assert.deepEqual(all, ["cee-menu-account", "e2", "esx", "cee-mode-switch", "cee-sd-inserted", "cee-emu-pop", "cee-emu-reset", "cee-menu-settings"]);
  await page.focus("#cee-mode-switch");
  await page.keyboard.press("Space");
  assert.equal(await page.locator("#cee-mode-switch").isChecked(), true);
  assert.equal(await page.locator(".cee-mode-title").textContent(), "Echtes Gerät", "the title says the mode");
  await page.locator("#cee-usb[data-state=connected]").waitFor({ state: "attached" });
  assert.equal(await page.locator("#cee-sd-menu").isVisible(), true, "a changed setting leaves the menu open");
  assert.equal(await page.evaluate(() => document.activeElement.id), "cee-mode-switch", "and the focus on the switch");
  assert.deepEqual(await names(), all, "the real device has the same options in the same order");
  assert.deepEqual(await usable(), ["cee-menu-account", "cee-mode-switch", "cee-menu-settings"], "of the emulator's rows only the way back has an effect there");
  assert.equal(await page.locator("#cee-emu-model-e2 input").isChecked(), true, "a greyed choice keeps its state");
  assert.equal(await page.locator("#cee-nav-state").getByRole("button").count(), 0, "no connect or disconnect button: the switch is the connection");
  assert.equal(await page.locator("#cee-area-emu #cee-e2").isVisible(), true, "the real device is shown in the emulator's drawing");
  assert.equal(await page.getAttribute("#cee-tab-emu", "data-active"), "", "the sidebar still marks the emulator entry");
  await page.keyboard.press("Escape");
  await page.click("#cee-sd-menu-button");
  await page.focus("#cee-mode-switch");
  await page.keyboard.press("Space");
  assert.equal(await page.locator("#cee-mode-switch").isChecked(), false);
  assert.equal(await page.getAttribute("#cee-tab-emu", "data-active"), null, "off is the emulator again");
  assert.equal(await page.locator("#cee-sd-menu").isVisible(), true);
  assert.equal(await page.evaluate(() => document.activeElement.id), "cee-mode-switch");
  assert.equal(await page.locator("#cee-emu-model-e2 input").isEnabled(), true);
  await page.click("#cee-tab-patcher");
  assert.equal(await page.locator("#cee-sd-menu").isVisible(), false, "another page shuts it");
});

test("the emulator page has no options in the sidebar: the firmware goes on its display, the SD card's switch is in the settings menu", async () => {
  const page = await h.page();
  await page.goto(`${h.url}#emu`);
  assert.deepEqual(await page.locator("#cee-sub-emu button").allTextContents(), ["Konsole"], "only the console folds out under the entry");
  assert.equal(await page.locator("#cee-sd-menu #cee-sd-open").getAttribute("hidden"), "", "the SD card's files are on their own page");
  assert.equal(await page.locator("#cee-sd-menu #cee-sd-inserted").count(), 1, "its switch is there");
  assert.equal(await page.locator(".cee-main #cee-e2-power").isVisible(), true, "the power key stays in the page");
  assert.equal(await page.locator(".cee-main #cee-emu-offer").isVisible(), true, "a switched-off device offers the firmware on its display");
  assert.match(await page.locator("#cee-emu-offer").textContent(), /SYSTEM\.VSB/);
  assert.equal(await page.locator("#cee-emu-status").textContent().then(t => /npm run emu/.test(t)), false, "nobody is asked to run a command");
  assert.equal(await page.locator("#cee-emu-start").count(), 0, "no start button: the power key looks for the emulator");
  await page.click("#cee-tab-patcher");
  assert.deepEqual(await page.locator(".cee-nav-sub:visible button").allTextContents(), ["Changelogs"], "the patcher shows the changelogs");
  await page.click("#cee-tab-start");
  assert.equal(await page.locator(".cee-nav-sub:visible").count(), 0, "Startseite shows no options");
  await page.click("#cee-tab-scripts");
  assert.deepEqual(await page.locator("#cee-sub-scripts button").allTextContents(), ["Katalog", "Editor", "Dokumentation"], "Plugins shows its pages as sub-items");
  assert.equal(await page.getAttribute("#cee-sub-scripts", "aria-label"), "Optionen Plugins");
  await page.click("#cee-tab-emu");
  assert.equal(await page.locator("#cee-sub-scripts").isVisible(), false, "the options of Plugins go with its page");
});

test("on a static host (the website) the emulator page points to the app instead of showing the device", async () => {
  const page = await h.page();
  // GitHub Pages has no page server behind it: /emu.json is a 404 there.
  await page.route("**/emu.json", route => route.fulfill({ status: 404, contentType: "text/html", body: "Not found" }));
  await page.goto(`${h.url}#emu`);
  const note = page.locator("#cee-emu-web");
  await note.waitFor();
  assert.match(await note.textContent(), /läuft in der App GELUMPE/);
  const link = note.locator("a");
  assert.equal(await link.textContent(), "GELUMPE herunterladen");
  assert.equal(await link.getAttribute("href"), "https://github.com/KuhlerBuhler/kuhlers-gelumpe/releases/latest");
  assert.equal(await page.locator("#cee-emu-device").isVisible(), false, "no device drawing and no power key");
  assert.equal(await page.locator(".cee-main #cee-e2-power").isVisible(), false);
  await sdMenu(page);
  assert.equal(await page.locator("#cee-emu-model").isVisible(), false, "no device to choose either");
  // The browser itself logs the 404 of /emu.json, as it does on the website; nothing else may fail.
  const errors = page.errors.filter(e => !/status of 404/.test(e));
  assert.equal(errors.length, 0, errors.join("\n"));
});

test("the page started by npm start keeps the device: its server answers /emu.json, even with no emulator", async () => {
  const page = await h.page();
  const asked = page.waitForResponse(res => res.url().endsWith("/emu.json"));
  await page.goto(`${h.url}#emu`);
  assert.equal((await asked).ok(), true);
  await page.locator(".cee-main #cee-e2-power").waitFor();
  // The answer has been read once the page had a turn to act on it.
  await page.evaluate(() => new Promise(r => setTimeout(r, 200)));
  assert.equal(await page.locator("#cee-emu-web").isVisible(), false);
  assert.equal(await page.locator("#cee-emu-device").isVisible(), true);
  await sdMenu(page);
  assert.equal(await page.locator("#cee-sd-menu #cee-emu-model").isVisible(), true, "the switch between the Electribe 2 and the ESX-1");
});

test("the sidebar stays put while the page scrolls", async () => {
  const page = await h.page();
  await page.setViewportSize({ width: 1280, height: 500 });
  await page.goto(`${h.url}#plugins`);
  await page.evaluate(() => window.scrollTo(0, document.documentElement.scrollHeight));
  assert.ok(await page.evaluate(() => window.scrollY) > 0, "the page scrolls");
  assert.equal(Math.abs(Math.round((await page.locator("#cee-sidebar").boundingBox()).y)), 0);
  assert.equal(await page.locator("#cee-tab-start").isVisible(), true);
});

test("another page starts at the top, not where the last one was scrolled to", async () => {
  const page = await h.page();
  await page.setViewportSize({ width: 1280, height: 500 });
  await page.goto(`${h.url}#plugins`);
  await page.evaluate(() => window.scrollTo(0, document.documentElement.scrollHeight));
  assert.ok(await page.evaluate(() => window.scrollY) > 0, "the page scrolls");
  await page.click("#cee-tab-features");
  assert.equal(await page.evaluate(() => window.scrollY), 0);
});

test("on a phone the sidebar is a drawer behind the menu button and the page does not scroll sideways", async () => {
  const page = await h.page();
  await page.setViewportSize({ width: 375, height: 812 });
  await page.goto(h.url);
  assert.equal(await page.locator("#cee-tab-emu").isVisible(), false);
  await page.click("#cee-menu");
  assert.equal(await page.getAttribute("#cee-menu", "aria-expanded"), "true");
  await page.click("#cee-tab-emu");
  assert.equal(await page.getAttribute("#cee-menu", "aria-expanded"), "false", "choosing a page closes the drawer");
  assert.equal(await page.locator("#cee-area-emu").isVisible(), true);
  await page.click("#cee-menu");
  await page.keyboard.press("Escape");
  assert.equal(await page.getAttribute("#cee-menu", "aria-expanded"), "false");
  await page.click("#cee-menu");
  assert.equal(await page.locator("#cee-tab-sampleset").isVisible(), true, "the entries are in the drawer");
  assert.ok((await page.locator("#cee-sidebar").boundingBox()).width <= 375 * 0.85 + 1);
  await page.mouse.click(370, 400);
  assert.equal(await page.getAttribute("#cee-menu", "aria-expanded"), "false", "a tap beside the drawer closes it");
  for (const tab of ["start", "emu", "device", "patcher", "fx", "patterns", "scripts"]) {
    await page.evaluate(id => { location.hash = id; }, tab);
    const wide = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
    assert.equal(wide, 0, `${tab} scrolls sideways by ${wide}px`);
  }
});

test("going back on a phone closes what is open, takes one step, then the page before, and leaves only on the start page", async () => {
  const page = await h.page();
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto(h.url);
  const back = () => page.evaluate(() => window.__GELUMPE_BACK());
  const open = async tab => { await page.click("#cee-menu"); await page.click(`#cee-tab-${tab}`); };
  const shown = id => page.locator(id).evaluate(n => n.getClientRects().length > 0);
  assert.equal(await back(), false, "the start page has nothing before it");
  await open("features");
  await open("baukasten");
  await page.click("#cee-menu");
  assert.equal(await back(), true);
  assert.equal(await page.getAttribute("#cee-menu", "aria-expanded"), "false", "the drawer goes first");
  await page.click("#cee-sd-menu-button");
  assert.equal(await back(), true);
  assert.equal(await shown("#cee-sd-menu"), false);
  assert.equal(await selectedTab(page), "baukasten");
  await page.evaluate(() => { location.hash = "splash"; });
  await page.waitForFunction(() => !document.querySelector("#cee-area-splash").hidden);
  assert.equal(await back(), true);
  assert.equal(await selectedTab(page), "baukasten", "up to the page it belongs to");
  await page.evaluate(() => { document.body.append(Object.assign(document.createElement("dialog"), { id: "probe" })); document.querySelector("#probe").showModal(); });
  assert.equal(await back(), true);
  assert.equal(await page.evaluate(() => document.querySelector("#probe").open), false);
  assert.equal(await selectedTab(page), "baukasten");
  await open("scripts");
  assert.equal(await back(), true);
  assert.equal(await selectedTab(page), "baukasten", "the page before, not once more the one already left");
  assert.equal(await back(), true);
  assert.equal(await selectedTab(page), "features");
  assert.equal(await back(), true);
  assert.equal(await selectedTab(page), "start");
  assert.equal(await back(), false);
  // Opened on another page, the app goes to the start page before it leaves.
  await page.goto(`${h.url}?again#about`);
  assert.equal(await back(), true);
  assert.equal(await selectedTab(page), "start");
  assert.equal(await back(), false);
  assert.deepEqual(page.errors, []);
});

test("a page does not repeat the name that stands in the navbar", async () => {
  const page = await h.page();
  await aiApp(page, aiStatus());
  await page.goto(h.url);
  const repeated = () => page.evaluate(() => {
    const names = [...document.querySelector("#cee-nav-title").childNodes].map(n => n.textContent);
    return [...document.querySelectorAll("main :is(h1, h2)")].filter(n => n.getClientRects().length && !n.closest(".ui-sr-only") && names.includes(n.textContent)).map(n => n.textContent);
  });
  const open = async id => {
    await page.evaluate(to => { location.hash = to; }, id);
    await page.waitForFunction(to => !document.querySelector(`#cee-area-${to}`).hidden, id);
  };
  for (const id of ["scripts", "splash", "anim", "sample-editor", "stems", "sample-ai", "account", "settings"]) {
    await open(id);
    assert.deepEqual(await repeated(), [], id);
    assert.ok(await page.locator(`#cee-area-${id} :is(h1, h2)`).count(), `${id} still has a heading for screen readers`);
  }
  await open("anim");
  await page.click("#cee-anim-from-presets");
  assert.deepEqual(await repeated(), [], "the presets under Animationen");
  assert.deepEqual(page.errors, []);
});

test("the page title and the sidebar toggle share one centre line in the navbar, expanded and folded", async () => {
  const page = await h.page();
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto(`${h.url}#rescue`);
  const centres = () => page.evaluate(() => {
    const mid = s => { const r = document.querySelector(s).getBoundingClientRect(); return r.top + r.height / 2; };
    return { bar: mid(".cee-navbar"), title: mid("#cee-nav-title"), toggle: mid("#cee-collapse"), brand: mid("#cee-brand") };
  });
  const c = await centres();
  for (const key of ["title", "toggle", "brand"]) assert.ok(Math.abs(c[key] - c.bar) <= 1, `expanded: ${key} at ${c[key]}, navbar centre ${c.bar}`);
  await page.click("#cee-collapse");
  await page.waitForFunction(() => ![".cee-right", "#cee-sidebar", "#cee-collapse", "#cee-brand", "#cee-side-body"].some(s => document.querySelector(s).getAnimations().some(a => !(a instanceof CSSTransition))));
  const f = await centres();
  for (const key of ["title", "toggle"]) assert.ok(Math.abs(f[key] - f.bar) <= 1, `folded: ${key} at ${f[key]}, navbar centre ${f.bar}`);
  const edge = await page.evaluate(() => ({
    toggle: document.querySelector("#cee-collapse").getBoundingClientRect().left,
    inset: parseFloat(getComputedStyle(document.querySelector(".cee-navbar")).paddingRight),
    title: document.querySelector("#cee-nav-title").getBoundingClientRect().left,
    toggleRight: document.querySelector("#cee-collapse").getBoundingClientRect().right,
  }));
  assert.equal(edge.toggle, edge.inset, "folded, the toggle sits at the left edge, in the navbar's own inset");
  assert.ok(edge.title > edge.toggleRight && edge.title - edge.toggleRight <= 24, `the title follows right after the toggle (${edge.title - edge.toggleRight}px)`);
});

test("folded, the title is gone for eye and keyboard; the fold animates, but not with reduced motion or a remembered fold", async () => {
  const page = await h.page();
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto(`${h.url}#rescue`);
  await page.click("#cee-collapse");
  assert.ok(await page.evaluate(() => [".cee-right", "#cee-sidebar", "#cee-collapse", "#cee-brand", "#cee-side-body"].some(s => document.querySelector(s).getAnimations().some(a => !(a instanceof CSSTransition)))), "folding moves");
  await page.waitForFunction(() => document.querySelector(".cee-app").hasAttribute("data-collapsed") && ![".cee-right", "#cee-sidebar", "#cee-collapse", "#cee-brand", "#cee-side-body"].some(s => document.querySelector(s).getAnimations().some(a => !(a instanceof CSSTransition))));
  assert.equal(await page.locator("#cee-brand").isVisible(), false);
  await page.locator("#cee-collapse").focus();
  await page.keyboard.press("Shift+Tab");
  assert.notEqual(await page.evaluate(() => document.activeElement?.id), "cee-brand", "the folded title takes no focus");
  assert.equal(await page.locator("#cee-collapse").getAttribute("aria-expanded"), "false");
  await page.reload();
  assert.equal(await page.evaluate(() => document.querySelector(".cee-app").hasAttribute("data-collapsed")), true, "the fold is remembered");
  assert.equal(await page.evaluate(() => [".cee-right", "#cee-sidebar", "#cee-collapse", "#cee-brand", "#cee-side-body"].some(s => document.querySelector(s).getAnimations().some(a => !(a instanceof CSSTransition)))), false, "a remembered fold stands without moving");
  await page.click("#cee-collapse");
  await page.waitForFunction(() => !document.querySelector(".cee-app").hasAttribute("data-collapsed") && ![".cee-right", "#cee-sidebar", "#cee-collapse", "#cee-brand", "#cee-side-body"].some(s => document.querySelector(s).getAnimations().some(a => !(a instanceof CSSTransition))));
  assert.equal(await page.locator("#cee-brand").isVisible(), true, "unfolded, the title is back");
  await page.emulateMedia({ reducedMotion: "reduce" });
  await page.click("#cee-collapse");
  assert.equal(await page.evaluate(() => document.querySelector(".cee-app").hasAttribute("data-collapsed")), true, "with reduced motion it folds at once");
  assert.equal(await page.evaluate(() => [".cee-right", "#cee-sidebar", "#cee-collapse", "#cee-brand", "#cee-side-body"].some(s => document.querySelector(s).getAnimations().some(a => !(a instanceof CSSTransition)))), false, "and nothing moves");
  assert.deepEqual(page.errors, []);
});

test("the drawer slides in under 60rem and Esc still closes it", async () => {
  const page = await h.page();
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto(h.url);
  await page.click("#cee-menu");
  assert.match(await page.locator("#cee-sidebar").evaluate(n => getComputedStyle(n).transitionProperty), /transform/, "the drawer slides");
  await page.waitForFunction(() => !document.querySelector("#cee-sidebar").getAnimations().length);
  assert.equal(await page.locator("#cee-sidebar").evaluate(n => n.getBoundingClientRect().left), 0, "open, it stands at the left edge");
  await page.keyboard.press("Escape");
  assert.equal(await page.locator("#cee-sidebar").getAttribute("data-open"), null);
  await page.waitForFunction(() => getComputedStyle(document.querySelector("#cee-sidebar")).visibility === "hidden");
  assert.deepEqual(page.errors, []);
});

test("the device drawing fits its box: no sideways scrollbar under the electribe, at any window size", async () => {
  const page = await h.page();
  await page.goto(`${h.url}#emu`);
  for (const [width, height] of [[1440, 900], [1280, 800], [1642, 986], [1920, 1080], [1100, 900]]) {
    await page.setViewportSize({ width, height });
    const over = await page.locator(".cee-e2-viewport").evaluate(n => n.scrollWidth - n.clientWidth);
    assert.equal(over, 0, `${width} x ${height}: the drawing is ${over}px wider than its box`);
  }
});


test("the drawing sits at the same height on the emulator page and on the real device page", async () => {
  const page = await h.page({ device: true });
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto(`${h.url}#emu`);
  await page.evaluate(() => window.__ceeStubReady);
  const top = async id => {
    await page.waitForFunction(id => document.querySelector("#cee-areas [aria-selected='true']")?.dataset.tab === id, id);
    await page.locator(".cee-e2-body").first().waitFor();
    await page.evaluate(() => Promise.all(document.getAnimations().map(a => a.finished.catch(() => {}))));
    return page.evaluate(() => Math.round([...document.querySelectorAll(".cee-e2-body")].find(n => n.getBoundingClientRect().height > 0).getBoundingClientRect().top));
  };
  const emu = await top("emu");
  await connectReal(page);
  assert.equal(await top("device"), emu, "the lines for screen readers above it take no room");
});

test("the welcome has its sections in heading order and the donate link opens outside the app", async () => {
  const page = await h.page();
  await page.goto(h.url);
  assert.deepEqual(await page.locator("#cee-start-welcome h2").allTextContents(), ["Das steckt im GELUMPE", "Wie installiere ich BLECHTRIBE?", "Geht was schief?", "Unterstütz den Entwickler"]);
  assert.equal(await page.getAttribute("#cee-start-rescue-more", "href"), "#rescue", "Geht was schief? has its button to the rescue page");
  assert.equal(await page.getAttribute("#cee-start-more", "href"), "#features", "the button leads to the page of all functions");
  await page.click("#cee-start-more");
  assert.equal(await page.locator("#cee-feature-dice canvas.cee-catalog-thumb").count(), 1, "a function on the Features page carries its picture");
  await page.waitForFunction(() => {
    const d = document.querySelector("#cee-feature-dice canvas").getContext("2d").getImageData(0, 0, 128, 64).data;
    return new Set(Array.from({ length: d.length / 4 }, (_, i) => d[i * 4])).size === 2;
  }, null, { timeout: 5000 });
  const card = page.locator("#cee-feature-dice");
  assert.deepEqual(await card.evaluate(c => [...c.children].map(n => n.className || n.tagName)), ["cee-lcd cee-catalog-thumb ui-card-media", "H3", "P", "cee-feature-how", "cee-feature-where"], "picture, name, text, what to press, then the devices at the foot");
  assert.deepEqual(await card.locator(".cee-feature-where li").allTextContents(), ["Rot", "Blau"]);
  await page.goto(h.url);
  assert.equal(await page.getAttribute("#cee-donate-start", "href"), "#support", "donating leads to the page Support me first");
  assert.equal(await page.getAttribute("#cee-support-paypal", "target"), "_blank");
  const app = await h.page();
  await app.addInitScript(() => { window.__GELUMPE_APP = { version: "0.0.0" }; });
  await app.goto(h.url);
  for (const id of ["#cee-support-paypal", "#cee-support-issues", "#cee-support-instagram"]) assert.equal(await app.getAttribute(id, "target"), "_self", "in the app the navigation is caught and opened in the browser");
  assert.equal(await app.getAttribute("#cee-patch-korg-licence-link", "target"), "_self", "Korg's page with its licence, the one link outside on the patcher's first step");
});

test("the personal intro lives on the hidden about page, reached from the start page", async () => {
  const page = await h.page();
  await page.goto(h.url);
  assert.equal(await page.locator("#cee-start-page").getByText("Entwicklungspsychose").count(), 0, "the intro left the start page");
  assert.equal(await page.locator("#cee-tab-about").isVisible(), false, "no entry in the list");
  await page.click("#cee-start-about");
  await page.waitForFunction(() => document.querySelector("#cee-areas [aria-selected='true']")?.dataset.tab === "about");
  assert.equal(await page.locator("#cee-nav-title").textContent(), "Über das Projekt");
  assert.equal(await page.locator("#cee-about-page h1").textContent(), "Wat wird'n ditte hier? Korg verkuhlen or wa?");
  assert.equal(await page.locator("#cee-tab-start").getAttribute("data-active"), "", "the entry Startseite stays marked");
  await page.click("#cee-tab-start");
  await page.evaluate(() => { location.hash = "about"; });
  await page.waitForFunction(() => document.querySelector("#cee-areas [aria-selected='true']")?.dataset.tab === "about");
  await page.goto(`${h.url}#about`);
  await page.reload();
  assert.equal(await selectedTab(page), "about", "the address opens it too");
  assert.deepEqual(page.errors, []);
});

test("the app opens on the start page although its address carries the emulator link; the browser goes to the emulator", async () => {
  const app = await h.page();
  await app.addInitScript(() => { window.__GELUMPE_APP = { version: "1.2.0" }; });
  await app.goto(`${h.url}#emu=1:x`);
  await app.waitForFunction(() => document.documentElement.dataset.ceeReady === "1");
  assert.equal(await app.locator("#cee-areas [aria-selected='true']").getAttribute("data-tab"), "start");
  const page = await h.page();
  await page.goto(`${h.url}#emu=1:x`);
  await page.waitForFunction(() => document.documentElement.dataset.ceeReady === "1");
  assert.equal(await page.locator("#cee-areas [aria-selected='true']").getAttribute("data-tab"), "emu");
});

test("the settings page names the app's version in the app, and has no such line in the browser", async () => {
  const page = await h.page();
  await page.goto(`${h.url}#settings`);
  await page.locator("#cee-settings-title").waitFor({ state: "attached" });
  assert.equal(await page.locator("#cee-version").count(), 0);
  const app = await h.page();
  await app.addInitScript(() => { window.__GELUMPE_APP = { version: "1.2.0" }; });
  await app.goto(`${h.url}#settings`);
  assert.equal(await app.locator("#cee-version").textContent(), "App-Version 1.2.0");
});

test("the Android app names its version, offers the beta once its APK is there and hands it to Android's install dialog", async () => {
  const name = version => `Kuhlers.GELUMPE_${version}_arm64.apk`;
  const beta = { tag_name: "beta", name: "1.5.0-beta.12", prerelease: true, html_url: "https://github.com/KuhlerBuhler/kuhlers-gelumpe/releases/tag/beta", assets: [] };
  const latest = { tag_name: "v1.4.11", prerelease: false, html_url: "https://github.com/KuhlerBuhler/kuhlers-gelumpe/releases/tag/v1.4.11", assets: [{ name: "Kuhlers.GELUMPE_1.4.11_x64.dmg" }] };
  const app = await h.page();
  await app.route("https://api.github.com/**", route => {
    const url = route.request().url();
    const body = url.endsWith("/releases/latest") ? latest : url.endsWith("/releases/tags/beta") ? beta : [];
    return route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify(body) });
  });
  await app.addInitScript(() => {
    window.__GELUMPE_MOBILE = { version: "1.4.10", platform: "android" };
    window.__updates = [];
    window.__TAURI__ = { core: { Channel: class {}, invoke: async (command, args) => {
      if (command !== "update_install") throw new Error(`no ${command} here`);
      window.__updates.push(args.tag);
      args.events.onmessage({ stage: "download", received: 1, total: 4 });
      await new Promise(resolve => { window.__installed = resolve; });
      return { file: null, quits: false, restarts: false };
    } } };
  });
  const checked = () => app.waitForResponse(r => r.url().endsWith("/releases/tags/beta"));
  await app.goto(`${h.url}#settings`);
  assert.equal(await app.locator("#cee-version").textContent(), "App-Version 1.4.10");
  const entry = app.locator("#cee-update");
  const hidden = () => entry.evaluate(link => link.hidden);
  const toggle = () => app.locator("#cee-set-beta").evaluate(box => box.click());
  await Promise.all([checked(), toggle()]);
  await app.waitForTimeout(200);
  assert.equal(await hidden(), true, "neither the release nor the beta has an APK yet");
  beta.assets = [{ name: name("1.5.0-beta.11") }, { name: name("1.5.0-beta.12") }];
  await toggle();
  await Promise.all([checked(), toggle()]);
  await app.waitForFunction(() => !document.getElementById("cee-update").hidden);
  await entry.evaluate(link => link.click());
  await app.waitForFunction(() => document.querySelector("#cee-update span").textContent === "Lade … 25 %");
  await app.evaluate(() => window.__installed());
  await app.waitForFunction(() => document.querySelector("#cee-update span").textContent === "Neue Version verfügbar");
  assert.deepEqual(await app.evaluate(() => window.__updates), ["beta"]);
});

test("the settings page shows the licences inside the page", async () => {
  const page = await h.page();
  await page.goto(`${h.url}#settings`);
  await page.click("#cee-licences summary");
  await page.waitForFunction(() => document.getElementById("cee-licence-text").textContent.includes("Unicorn Engine"));
  assert.match(await page.locator("#cee-licence-text").textContent(), /GNU GENERAL PUBLIC LICENSE[\s\S]*Version 2, June 1991/);
});

test("the welcome: title and its two ways on in the first screen, cards to what GELUMPE holds", async () => {
  const page = await h.page();
  await page.setViewportSize({ width: 1280, height: 800 });
  await page.goto(h.url);
  assert.equal(await page.locator("#cee-start-welcome").isVisible(), true, "nothing connected, no firmware, first visit: the welcome");
  await page.locator("#cee-start-page").evaluate(n => Promise.all(n.getAnimations({ subtree: true }).filter(a => a.timeline instanceof DocumentTimeline && a.effect?.getComputedTiming().iterations !== Infinity).map(a => a.finished.catch(() => {}))));
  for (const id of ["#cee-start-what-go", "#cee-start-get"]) {
    const box = await page.locator(id).boundingBox();
    assert.ok(box.y + box.height <= 800, `${id} is in the first screen`);
  }
  // The harness answers GitHub with no release, so a Linux browser gets the release page instead of a file.
  assert.deepEqual([await page.getAttribute("#cee-start-what-go", "href"), await page.getAttribute("#cee-start-get", "href")], ["#cee-start-what", "https://github.com/KuhlerBuhler/kuhlers-gelumpe/releases/latest"]);
  assert.deepEqual(await page.locator("#cee-start-cards a").evaluateAll(list => list.map(a => a.getAttribute("href"))), ["#patcher", "#sampleset", "#emu", "#splash", "#baukasten", "#scripts", "#rescue"]);
  assert.equal(await page.locator("#cee-start-ideas a").count(), 0, "ideas still to come lead nowhere");
  assert.equal(await page.getAttribute("#cee-start-step-firmware", "href"), "#patcher");
  assert.equal(await page.locator("#cee-start-found").isVisible(), false, "no Electribe found, no line");
  assert.equal(await page.locator("#cee-start-welcome .ui-card--media").count(), 0, "Korg's cards live on the patcher");
  assert.deepEqual(page.errors, []);
});

test("the emulator opens in a window of its own; the page shows a note, and Hier anzeigen or closing the window brings it back", async () => {
  const page = await h.page();
  await page.goto(`${h.url}#emu`);
  await page.locator("#cee-emu-pop").waitFor({ state: "attached" });
  await sdMenu(page);
  // what is seen, not the attribute: a display rule can show an element that is hidden
  const shown = async () => ({ device: await page.locator("#cee-emu-device").isVisible(), note: await page.locator("#cee-emu-away").isVisible() });
  assert.deepEqual(await shown(), { device: true, note: false }, "before the window opens, only the device");
  assert.equal(await page.locator(".cee-navbar #cee-sd-menu #cee-emu-pop").isVisible(), true, "the button sits in the settings menu of the navbar");
  const [win] = await Promise.all([page.context().waitForEvent("page"), page.click("#cee-emu-pop")]);
  await win.locator("#cee-emu-device").waitFor();
  assert.deepEqual(await shown(), { device: false, note: true });
  assert.equal(await page.locator("#cee-emu-away p").textContent(), "Der Emulator ist in einem eigenen Fenster geöffnet.");

  await page.click("#cee-emu-back");
  await page.locator("#cee-emu-device").waitFor({ state: "visible" });
  assert.deepEqual(await shown(), { device: true, note: false });
  await win.waitForEvent("close", { timeout: 3000 }).catch(() => {});
  assert.equal(win.isClosed(), true, "Hier anzeigen closes the window");

  await sdMenu(page);
  const [again] = await Promise.all([page.context().waitForEvent("page"), page.click("#cee-emu-pop")]);
  await again.locator("#cee-emu-device").waitFor();
  await page.locator("#cee-emu-away").waitFor();
  await again.close();
  await page.locator("#cee-emu-device").waitFor({ state: "visible", timeout: 6000 });
  assert.deepEqual(await shown(), { device: true, note: false });
  assert.deepEqual(page.errors, []);
});

test("changelogs: a new release puts a ! on the entry, opening it shows the release like GitHub and the ! goes", async () => {
  const page = await h.page();
  const releases = [{ tag_name: "v1.3.0", name: "v1.3.0", html_url: "https://github.com/KuhlerBuhler/kuhlers-gelumpe/releases/tag/v1.3.0", published_at: "2026-11-01T12:00:00Z", prerelease: false, draft: false, body: "## Neu\n- **Changelogs** im Menü\n\nMehr auf [GitHub](https://github.com/KuhlerBuhler/kuhlers-gelumpe).", assets: ["GELUMPE_1.3.0_aarch64.dmg", "GELUMPE_1.3.0_x64-setup.exe", "gelumpe_1.3.0_amd64.AppImage", "gelumpe_1.3.0_amd64.deb", "BLECH.patch", "BLECH-for-0a1b2c3d.bsdiff", "SHA256SUMS"].map(name => ({ name, browser_download_url: `https://example.invalid/${name}` })) }];
  await page.route("https://api.github.com/**", route => route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify(releases) }));
  await page.goto(h.url);
  const onEntry = page.locator("#cee-tab-patcher .cee-nav-badge");
  const onChangelogs = page.locator("#cee-patcher-page-changelog .cee-nav-badge");
  await onEntry.waitFor();
  assert.equal(await onChangelogs.isVisible(), false, "folded away under the Firmware Patcher");
  await page.click("#cee-tab-patcher");
  await onChangelogs.waitFor();
  assert.equal(await onEntry.isVisible(), false, "with the sub-items open the ! stands on Changelogs only");
  await go(page, "changelog");
  // The newest release gets the download card on top: this system's app first, the patch below.
  const card = page.locator("#cee-changelog .cee-get");
  await card.waitFor();
  assert.equal(await card.locator("h2").textContent(), "Kuhlers GELUMPE 1.3.0");
  assert.match(await card.locator(".cee-get-btn.cee-primary .cee-get-label").textContent(), /^App für (Mac mit Apple-Chip|Windows|Linux)$/);
  assert.equal(await card.locator("a[href='https://example.invalid/BLECH.patch']").count(), 1);
  // Older versions wait behind a button; GitHub's release links its heading, the carried notes have no link.
  await page.click("#cee-changelog .cee-releases-older");
  const release = page.locator("#cee-changelog .cee-release").filter({ has: page.locator("h2 a") });
  assert.equal(await release.count(), 1);
  assert.ok(await page.locator("#cee-changelog .cee-release").count() > 1, "the carried notes stand beside it");
  assert.equal(await release.locator("h2 a").textContent(), "v1.3.0", "the version is the heading and the link to GitHub");
  assert.equal(await release.locator(".cee-state").count(), 0, "no Aktuell: the newest stands on top anyway");
  assert.equal(await release.locator(".cee-release-get a").count(), 0, "the newest release's files are in the card, not in the list");
  assert.equal(await release.locator("li strong").textContent(), "Changelogs");
  assert.equal(await release.locator("a[href='https://github.com/KuhlerBuhler/kuhlers-gelumpe']").count(), 1);
  assert.equal(await page.locator(".cee-nav-badge").count(), 0);
  await page.reload();
  await page.locator("#cee-changelog .cee-release").first().waitFor({ state: "attached" });
  assert.equal(await page.locator(".cee-nav-badge").count(), 0, "seen stays seen");
  assert.deepEqual(page.errors, []);
});

test("no page draws a status pill or dot: every state is an icon and the word in the text colour", async () => {
  const page = await h.page();
  await page.goto(h.url);
  const tabs = await page.locator("#cee-areas [role=tab]").evaluateAll(l => l.map(b => b.id));
  for (const id of tabs) {
    await page.evaluate(tab => document.getElementById(tab).click(), id);
    await page.waitForTimeout(200);
    const found = await page.evaluate(() => ({
      pills: document.querySelectorAll(".cee-status, .ui-pill").length,
      boxed: [...document.querySelectorAll(".cee-state")].filter(s => { const c = getComputedStyle(s); return c.backgroundColor !== "rgba(0, 0, 0, 0)" || c.borderTopWidth !== "0px" || getComputedStyle(s, "::before").content !== "none" || !s.querySelector("svg"); }).length,
    }));
    assert.deepEqual(found, { pills: 0, boxed: 0 }, id);
  }
  assert.deepEqual(page.errors, []);
});
