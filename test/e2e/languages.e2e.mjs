import { test, before, after } from "node:test";
import assert from "node:assert/strict";
import { setUp, go } from "./harness.mjs";
import en from "../../site/app/i18n-en.mjs";
import de from "../../site/app/i18n-de.mjs";
import { LANGUAGES } from "../../site/app/i18n.mjs";

let h;
before(async () => { h = await setUp(); });
after(async () => { await h.tearDown(); });

test("a browser in English gets the English app, and the choice in the settings switches it after a fresh start of the page", async () => {
  const context = await h.browser.newContext({ locale: "en-US" });
  const page = await context.newPage();
  const errors = [];
  page.on("pageerror", e => errors.push(e.message));
  await page.goto(h.url);
  await go(page, "settings");
  await page.locator("#cee-area-settings:not([hidden]) #cee-set-language").waitFor();
  assert.equal(await page.locator("html").getAttribute("lang"), "en");
  assert.equal(await page.locator("#cee-settings-title").textContent(), en["settings.title"]);
  await Promise.all([page.waitForEvent("load"), page.selectOption("#cee-set-language", "de")]);
  await page.waitForFunction(text => document.getElementById("cee-settings-title")?.textContent === text, de["settings.title"]);
  assert.equal(await page.locator("html").getAttribute("lang"), "de");
  assert.deepEqual(errors, []);
  await context.close();
});

test("the cancel button of a question speaks the chosen language", async () => {
  const context = await h.browser.newContext({ locale: "en-US" });
  const page = await context.newPage();
  await page.goto(h.url);
  await page.waitForFunction(() => document.documentElement.lang === "en");
  const shown = await page.evaluate(async ids => {
    const { loadLanguage } = await import(new URL("app/i18n.mjs", document.baseURI));
    const cancel = ask => {
      ask({ title: "?" });
      const dialog = [...document.querySelectorAll("dialog[open]")].at(-1);
      const text = dialog.querySelector("button[value=cancel]").textContent;
      dialog.close();
      return text;
    };
    const out = { start: cancel(window.ui.confirm) };
    for (const id of ids) {
      await loadLanguage(id);
      out[id] = [cancel(window.ui.confirm), cancel(window.ui.prompt)];
    }
    return out;
  }, LANGUAGES.map(([id]) => id));
  assert.equal(shown.start, en["common.cancel"]);
  for (const [id] of LANGUAGES) {
    const word = (await import(`../../site/app/i18n-${id}.mjs`)).default["common.cancel"];
    assert.deepEqual(shown[id], [word, word], id);
  }
  await context.close();
});

test("the settings button in the sidebar opens the settings, whose language list names every language in its own words", async () => {
  const context = await h.browser.newContext({ locale: "de-DE", viewport: { width: 1280, height: 800 } });
  const page = await context.newPage();
  const errors = [];
  page.on("pageerror", e => errors.push(e.message));
  await page.goto(`${h.url}#patcher`);
  assert.equal(await page.locator("#cee-lang-button").count(), 0, "no language menu in the navbar any more");
  await go(page, "settings");
  await page.locator("#cee-set-language").waitFor();
  assert.deepEqual(await page.locator("#cee-set-language option").evaluateAll(list => list.map(o => o.value)), LANGUAGES.map(([id]) => id));
  assert.equal(await page.locator("#cee-set-language").inputValue(), "de");
  assert.deepEqual(errors, []);
  await context.close();
});

test("anchors land below the navbar, also when it wraps on a phone", async () => {
  for (const viewport of [{ width: 1280, height: 800 }, { width: 390, height: 844 }]) {
    const context = await h.browser.newContext({ locale: "de-DE", viewport });
    const page = await context.newPage();
    await page.goto(`${h.url}#scripts`);
    await page.locator("#cee-scripts").waitFor();
    const { top, bottom } = await page.evaluate(() => {
      document.getElementById("cee-plugin-catalog").scrollIntoView({ block: "start", behavior: "instant" });
      return { top: document.getElementById("cee-plugin-catalog").getBoundingClientRect().top, bottom: document.querySelector(".cee-navbar").getBoundingClientRect().bottom };
    });
    assert.ok(top >= bottom, `${viewport.width}: the target at ${top} is under the navbar ending at ${bottom}`);
    await context.close();
  }
});

test("French renders device fields, effect metadata, accessible values and the plugin guide", async () => {
  const context = await h.browser.newContext({ locale: "fr-FR" });
  const page = await context.newPage();
  const errors = [];
  page.on("pageerror", e => errors.push(e.message));
  await page.goto(`${h.url}#baukasten`);
  await go(page, "mfx-presets");
  const shortDelay = page.locator("#cee-bk-mfx-catalog li", { hasText: "Short Delay" });
  assert.match(await shortDelay.innerText(), /Un écho stéréo court/);
  await shortDelay.locator(".ui-card-link").click();
  await page.locator("#cee-bk-detail-blocks .cee-knob").first().waitFor();
  assert.match(await page.locator("#cee-bk-detail-head").innerText(), /Un écho stéréo court/);
  assert.deepEqual(await page.locator("#cee-bk-detail-blocks .cee-bk-knob-group h5").allTextContents(), ["Mixage et niveaux", "Écho et durée", "Modulation", "Timbre", "EQ"]);
  assert.ok((await page.locator("#cee-bk-detail-map select option:checked").allTextContents()).includes("Pavé tactile enfoncé"));
  assert.doesNotMatch(await page.locator("#cee-bk-detail-map").innerText(), /losgelassen|gedrückt|Pegel/);

  const fields = await page.evaluate(async () => {
    const { control } = await import("/app/fields.mjs");
    const { field } = await import("/src/map/index.mjs");
    const make = (id, value) => control(field(id), () => value, () => {}).node;
    const length = make("pattern.length", 1);
    const pitch = make("part.pitch", 24);
    return {
      name: make("fx.name", "Test").querySelector("label").textContent,
      lengths: [...length.querySelectorAll(".ui-segmented-option")].map(n => n.textContent),
      pitch: pitch.querySelector("input").getAttribute("aria-valuetext"),
      help: make("fx.stage.device", 24).querySelector(".ui-field-help")?.textContent,
    };
  });
  assert.equal(fields.name, "Nom");
  assert.deepEqual(fields.lengths, ["1 mesure", "2 mesures", "3 mesures", "4 mesures"]);
  assert.equal(fields.pitch, "+6 demi-tons");
  assert.match(fields.help, /Un bloc ne se remplace jamais seul/);

  await page.click("#cee-tab-scripts");
  await go(page, "plugin-docs");
  await page.locator("#cee-docs-article h2", { hasText: "Plugins pour l’Electribe" }).waitFor();
  assert.equal(await page.locator("#cee-names-body table").count(), 3);
  await page.fill("#cee-docs-search", "sauvegarde");
  assert.ok(await page.locator("#cee-docs-article .cee-doc-section:not([hidden])").count() > 0);
  await page.fill("#cee-docs-search", "korg.keyDown");
  const reference = page.locator("#cee-docs-article .cee-doc-section:not([hidden])");
  assert.match(await reference.first().innerText(), /korg\.keyDown/);
  assert.ok(await reference.count() >= 1);
  await page.fill("#cee-docs-search", "Valeurs persistantes");
  assert.match(await page.locator("#cee-docs-article .cee-doc-section:not([hidden])").first().innerText(), /store\.a\.bin/);
  await go(page, "console");
  await page.fill("#cee-term-input", "help");
  await page.press("#cee-term-input", "Enter");
  await page.locator(".cee-term-line", { hasText: "KORG.screen.get()" }).waitFor();
  assert.match(await page.locator("#cee-term-log").innerText(), /Lire l’écran sous forme de 64 lignes/);
  assert.doesNotMatch(await page.locator("#cee-term-log").innerText(), /eine Taste drücken|Bild aufs Display/);
  assert.deepEqual(errors, []);
  await context.close();
});

test("French release notes are shown online and offline", async () => {
  const context = await h.browser.newContext({ locale: "fr-FR" });
  let releases = [{ tag_name: "v1.4.2", name: "v1.4.2", body: "Foreign release body", published_at: "2026-11-01T12:00:00Z", assets: [] }];
  await context.route("https://api.github.com/**", route => route.fulfill({ contentType: "application/json", body: JSON.stringify(releases) }));
  const page = await context.newPage();
  for (const online of [true, false]) {
    if (!online) releases = [];
    await page.goto(`${h.url}#changelog`);
    // Offline the carried notes start with newer releases that may not have a French text yet.
    const release = page.locator(".cee-release").filter({ has: page.locator("h2", { hasText: /^v1\.4\.2$/ }) });
    // Only the newest versions are shown at once; the rest come with the button.
    await page.locator(".cee-releases-older").click();
    await release.waitFor();
    assert.match(await release.innerText(), /Corrections/);
    assert.match(await release.innerText(), /vérification complète/);
    assert.doesNotMatch(await release.innerText(), /Foreign release body|Behoben/);
    if (online) await page.goto("about:blank");
  }
  await context.close();
});
