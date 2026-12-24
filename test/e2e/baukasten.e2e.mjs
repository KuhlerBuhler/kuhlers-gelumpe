import { test, before, after } from "node:test";
import assert from "node:assert/strict";
import { setUp, go } from "./harness.mjs";
import { fakeService, TOKEN } from "./support/fake-emu.mjs";
import { makeFirmwareWithArrays, makeRecord } from "../helpers.mjs";
import { readUnits } from "../../src/node.mjs";
import { readFx } from "../../src/fx-v2.mjs";
import { parseCollection } from "../../src/fx-collection.mjs";
import { severeViolations } from "./support/axe.mjs";

// The Baukasten needs no firmware to build an effect: a ready one or an empty one, knobs, a name, a file. Only the
// collection for the card asks for the firmware, and then makes the records from it.
let h;
let fake;
const units = readUnits();
before(async () => {
  h = await setUp();
  fake = await fakeService(new URL(h.url).origin, { sdDir: h.dir });
});
after(async () => {
  fake.server.closeAllConnections?.();
  fake.server.close();
  await h.tearDown();
});

async function open(page) {
  await page.goto(`${h.url}#baukasten`);
  await page.locator("#cee-bk-fx-catalog li").first().waitFor();
}
const openCard = (page, list, name) => page.locator(`${list} li`, { hasText: name }).locator(".ui-card-link").click();

test("the effect catalog filters by category and search, by keyboard too, and fits a phone; the modulations have their own", async () => {
  const page = await h.page();
  await page.setViewportSize({ width: 375, height: 812 });
  await open(page);
  const cards = page.locator("#cee-bk-fx-catalog .ui-card");
  const names = () => cards.locator("h3").allTextContents();
  const tags = async () => [...new Set(await cards.locator(".cee-catalog-category").allTextContents())];
  const chips = page.locator("#cee-bk-fx-catalog-filter .cee-catalog-chip");
  const chip = text => chips.filter({ hasText: text });
  assert.deepEqual(await chips.allTextContents(), ["Alle", "Hall", "Echo", "Filter", "Bewegung", "Distortion", "Dynamik", "Klang"], "only categories the catalog has");
  assert.deepEqual(await page.locator("#cee-bk-fx-catalog .cee-catalog-group-title").allTextContents(), ["Hall", "Echo", "Filter", "Bewegung", "Distortion", "Dynamik", "Klang"]);
  for (const n of await page.locator("#cee-bk-fx-catalog .cee-catalog-group").evaluateAll(list => list.map(g => g.querySelectorAll(".ui-card").length))) assert.ok(n <= 5, `a group shows at most five effects: ${n}`);
  const overflow = () => page.evaluate(() => { const main = document.querySelector(".cee-main"); return Math.max(document.documentElement.scrollWidth - innerWidth, main.scrollWidth - main.clientWidth); });
  assert.ok(await overflow() <= 0, "no sideways scrolling at 375 px");
  const onScreen = c => { const r = c.getBoundingClientRect(); return r.left >= 0 && r.right <= innerWidth; };
  assert.equal(await chips.evaluateAll(list => new Set(list.map(c => c.getBoundingClientRect().top)).size), 1, "the chips are one row");
  await chip("Klang").focus();
  assert.ok(await chip("Klang").evaluate(onScreen), "the last chip comes into view with the focus");
  await chip("Klang").click();
  assert.ok(await chip("Klang").evaluate(onScreen), "and stays there when chosen");
  await chip("Alle").click();
  assert.ok(await chip("Alle").evaluate(onScreen));
  const size = async s => page.locator(s).first().evaluate(n => parseFloat(getComputedStyle(n).fontSize));
  const [title, group, card] = [await size("#cee-bk-page-catalog h1"), await size("#cee-bk-fx-catalog .cee-catalog-group-title"), await size("#cee-bk-fx-catalog h3")];
  assert.ok(title > group && group > card, `page title, category and card go down in size: ${title}, ${group}, ${card}`);
  const top = s => page.locator(s).evaluate(n => n.getBoundingClientRect().top);
  assert.equal(await page.locator("#cee-bk-page-catalog h1").textContent(), "Katalog", "the title does not repeat the switch");
  assert.ok(await top("#cee-bk-page-catalog h1") < await top("#cee-bk-tab-fx"), "the switch is below the title");
  assert.equal(await page.locator("#cee-navbar #cee-bk-mine-open").count(), 0, "Meine Effekte is not in the top bar");
  assert.equal(await page.locator("#cee-bk-page-catalog .cee-catalog-head #cee-bk-mine-open").textContent(), "Meine Effekte");
  const link = await page.locator("#cee-bk-page-catalog .cee-bk-editor-link").evaluate(n => { const c = getComputedStyle(n), p = getComputedStyle(n.parentElement); return [c.display, c.borderTopWidth, c.paddingLeft, c.fontSize === p.fontSize]; });
  assert.deepEqual(link, ["inline", "0px", "0px", true], "Editor in the sentence is a link, not a button");

  // Mehr anzeigen by keyboard: the rest of the group, the focus on the first new card.
  const echo = page.locator("#cee-bk-fx-catalog .cee-catalog-group", { has: page.locator("#cee-bk-fx-catalog-group-Echo") });
  await echo.locator(".cee-catalog-more").focus();
  await page.keyboard.press("Enter");
  assert.ok(await echo.locator(".ui-card").count() > 5);
  assert.equal(await page.evaluate(() => document.activeElement.textContent), await echo.locator("h3").nth(5).textContent());

  // A category by keyboard.
  await chip("Hall").focus();
  await page.keyboard.press("Space");
  assert.equal(await chip("Hall").getAttribute("aria-pressed"), "true");
  assert.equal(await chip("Alle").getAttribute("aria-pressed"), "false");
  assert.deepEqual(await names(), ["Big Hall", "Plate Reverb", "Small Plate"]);
  assert.equal(await page.locator("#cee-bk-fx-catalog .cee-catalog-group").count(), 0, "flat, not grouped");
  assert.ok(await overflow() <= 0);

  // The choice stays when an effect was opened, and works together with the search.
  await openCard(page, "#cee-bk-fx-catalog", "Big Hall");
  await page.click("#cee-bk-detail-back");
  assert.equal(await chip("Hall").getAttribute("aria-pressed"), "true");
  await chip("Distortion").click();
  assert.deepEqual(await tags(), ["Distortion"]);
  await page.fill("#cee-bk-fx-catalog-search", "kick");
  const kicks = await names();
  assert.ok(kicks.includes("Hardtekk Kick"), kicks.join(", "));
  assert.deepEqual(await tags(), ["Distortion"], "search and category together");
  await page.fill("#cee-bk-fx-catalog-search", "plate");
  assert.equal(await cards.count(), 0);
  assert.equal(await page.locator("#cee-bk-fx-catalog-none").textContent(), "Kein Effekt passt zur Suche.");
  assert.equal(await page.locator("#cee-bk-fx-catalog-none").isVisible(), true);
  await chip("Alle").click();
  assert.ok((await names()).includes("Plate Reverb"), "the search goes on in all categories");
  await page.fill("#cee-bk-fx-catalog-search", "");
  assert.equal(await page.locator("#cee-bk-fx-catalog .cee-catalog-group").count(), 7, "back to the groups");

  // Modulationen on the same page.
  await page.locator("#cee-bk-tab-mod").click();
  assert.equal(await page.locator("#cee-bk-fx-catalog").isVisible(), false);
  const mods = page.locator("#cee-bk-mod-catalog-filter .cee-catalog-chip");
  assert.deepEqual(await mods.allTextContents(), ["Alle", "Filter", "Tonhöhe"]);
  await mods.filter({ hasText: "Tonhöhe" }).click();
  assert.deepEqual([...new Set(await page.locator("#cee-bk-mod-catalog .cee-catalog-category").allTextContents())], ["Tonhöhe"]);
  assert.deepEqual(page.errors, []);
});

test("Studio is open without firmware; three sub-pages; a card opens in the editor and saves under Meine Effekte", async () => {
  const page = await h.page();
  await open(page);
  assert.equal(await page.getAttribute("#cee-tab-baukasten", "aria-disabled"), null, "no firmware needed");
  assert.deepEqual(await page.locator("#cee-baukasten-pages button").allTextContents(), ["FX Creator", "Modulation Creator", "Export all"]);
  assert.equal(await page.locator("#cee-bk-fx-catalog-group-Echo").textContent(), "Echo", "the effects stand by category, as in the plugin catalog");
  const first = page.locator("#cee-bk-fx-catalog li", { hasText: "Short Delay" });
  assert.equal(await first.locator(".cee-catalog-category").textContent(), "Echo", "the tag under the title");
  assert.equal(await first.locator(".cee-catalog-creator").textContent(), "von Kuhler Buhler", "and the creator at the bottom, as on a plugin's card");
  assert.equal(await first.locator(".cee-creator-link").getAttribute("href"), "https://www.instagram.com/kuhler_buhler/", "the creator's name links to their profile");
  assert.equal(await first.locator(".btn").count(), 0, "the whole card opens it, no button");
  await openCard(page, "#cee-bk-fx-catalog", "Short Delay");
  // A catalog effect has its own page like a plugin: what it is, three buttons, its values read only.
  await page.locator("#cee-bk-detail-blocks .cee-knob").first().waitFor();
  assert.equal(await page.locator("#cee-bk-detail-title").textContent(), "Short Delay");
  assert.deepEqual(await page.locator("#cee-bk-detail-head .actions .btn").allTextContents(), ["Herunterladen", "Aufs Gerät", "Als eigenen Effekt bearbeiten"]);
  assert.equal(await page.locator("#cee-bk-detail-load").isDisabled(), true, "no device and no emulator: nothing to load onto");
  assert.equal(await page.getAttribute("#cee-bk-detail-load", "title"), "Weder Emulator noch Gerät verbunden. Schalte den Emulator ein oder verbinde die Electribe.");
  assert.equal(await page.locator("#cee-bk-detail-blocks input[type=range]:not(:disabled)").count(), 0, "the catalog's values are read only");
  assert.equal(await page.locator(".cee-shelf-tabs").isVisible(), false);
  await page.click("#cee-bk-detail-own");
  await page.locator("#cee-bk-blocks .cee-knob").first().waitFor();
  assert.equal(await page.locator("#cee-bk-page-editor").isVisible(), true);
  assert.equal(await page.inputValue("#cee-bk-fx-name"), "Short Delay", "the title is the name");
  assert.equal(await page.locator("#cee-bk-where").isVisible(), false, "where it works is chosen only for a new one");
  assert.equal(await page.locator("#cee-bk-blocks .cee-knob").count(), 23, "every parameter of Mod Delay has a knob");
  assert.deepEqual(await page.locator("#cee-bk-blocks .cee-bk-knob-group h5").allTextContents(), ["Mix und Pegel", "Delay und Zeit", "Modulation", "Klang", "EQ"], "the knobs stand in groups that belong together, none folded");
  assert.equal(await page.locator(".cee-shelf-tabs").isVisible(), false, "with an effect open there is no switch to Modulationen");
  assert.equal(await page.locator("#cee-bk-fx-help").isVisible(), false, "an effect with its blocks needs no explanation");
  assert.equal(await page.locator("#cee-bk-blocks details").count(), 0);
  // A knob a control moves shows the stretch as a ring; the preview turns it without keeping the value.
  assert.ok(await page.locator("#cee-bk-blocks .cee-knob-mapped").count() > 0, "the knobs the Steuerung moves carry a ring");
  // On a master effect the switch is the touchpad being held: one value released, one held.
  assert.match(await page.locator("#cee-bk-map .cee-sentence").first().textContent(), /steuert.*losgelassen.*gedrückt/);
  assert.equal(await page.locator("#cee-bk-map select option:checked", { hasText: "Touchpad gedrückt" }).count(), 2);
  await page.click("#cee-bk-map-preview");
  await page.locator("#cee-bk-preview[open] #cee-bk-preview-pad").waitFor();
  const before = await page.inputValue("#cee-bk-p-0-off_l_delay_time-value");
  const pad = await page.locator("#cee-bk-preview-pad").boundingBox();
  await page.mouse.move(pad.x + pad.width * 0.95, pad.y + pad.height / 2);
  await page.mouse.down();
  assert.notEqual(await page.inputValue("#cee-bk-p-0-off_l_delay_time-value"), before, "touching the pad moves the knob in the editor too");
  await page.mouse.up();
  assert.equal(await page.inputValue("#cee-bk-p-0-off_l_delay_time-value"), before, "letting go puts it back");
  await page.locator("#cee-bk-preview .ui-dialog-foot .btn").click();
  assert.equal(await page.inputValue("#cee-bk-p-0-off_l_delay_time"), before, "the preview keeps nothing");
  // The closing preview gives the focus back while it fades; typing into the name before that cut it to "Mein" in CI.
  await page.locator("#cee-bk-preview").waitFor({ state: "hidden" });
  await page.fill("#cee-bk-fx-name", "Mein Delay");
  assert.equal(await page.inputValue("#cee-bk-fx-name"), "Mein Delay");
  // an own effect says what it does and who made it
  await page.fill("#cee-bk-fx-description", "Mein kurzes Echo.");
  await page.fill("#cee-bk-fx-creator", "Jemand");
  await page.fill("#cee-bk-fx-creatorUrl", "http://nicht-sicher.example");
  await page.click("#cee-bk-fx-save");
  await page.locator("#app-toasts .cee-toast", { hasText: "https://" }).waitFor();
  await page.fill("#cee-bk-fx-creatorUrl", "https://example.org/jemand");
  // a knob set without dragging (a change event only) counts as well: a user test lost such a value
  await page.locator("#cee-bk-p-0-fb_depth").evaluate(n => { n.value = "70"; n.dispatchEvent(new Event("change")); });
  await page.fill("#cee-bk-p-0-dry_wet-value", "40");
  assert.equal(await page.inputValue("#cee-bk-p-0-dry_wet"), "40", "a typed value turns the knob");
  await page.click("#cee-bk-fx-save");
  await page.locator("#app-toasts .cee-toast", { hasText: "Gespeichert: „Mein Delay“ steht unter Meine Effekte" }).waitFor();
  await page.click("#cee-bk-fx-save");
  await go(page, "own-fx");
  assert.equal(await page.locator("#cee-bk-mine li").count(), 1, "saving again changes the same one");
  assert.equal(await page.locator("#cee-nav-title").textContent(), "StudioMeine Effekte");
  await page.click("#cee-bk-tab-mod");
  assert.equal(await page.locator("#cee-nav-title").textContent(), "StudioMeine Modulationen", "the switch leads to the own modulations");
  assert.equal(await page.locator("#cee-bk-mine li").count(), 0, "the effect is not under Meine Modulationen");
  assert.equal(await page.locator("#cee-bk-mine-empty").textContent(), "Noch keine Modulation gespeichert. Nimm eine aus dem Katalog oder bau eine im Editor.");
  assert.equal(await page.locator("#cee-bk-mine-empty .cee-bk-editor-link").textContent(), "Editor");
  await page.click("#cee-bk-mine-empty .cee-bk-editor-link");
  assert.equal(await page.isVisible("#cee-bk-page-editor"), true, "the word Editor in the empty text opens the editor page");
  assert.equal(await page.getAttribute("#cee-baukasten-page-editor-mod", "aria-current"), "", "the sidebar entry follows");
  assert.equal(await page.getAttribute("#cee-baukasten-page-editor", "aria-current"), null);
  await page.click("#cee-tab-baukasten");
  await page.click("#cee-bk-page-catalog .cee-bk-editor-link");
  assert.equal(await page.isVisible("#cee-bk-page-editor"), true, "the catalog lead links to the editor too");
  await go(page, "own-mod");
  assert.equal(await page.locator(".cee-bk-page:not([hidden]) .cee-bk-title").first().textContent(), "Meine Modulationen");
  await go(page, "own-fx");
  const download = page.waitForEvent("download");
  await page.click("#cee-baukasten-page-editor");
  await page.click("#cee-bk-fx-download");
  const file = await download;
  assert.equal(file.suggestedFilename(), "Mein-Delay.e2fx");
  const text = (await (await file.createReadStream()).toArray()).join("");
  const read = readFx(text, units);
  assert.equal(read.ok, true, read.reason);
  assert.equal(read.preset.stages[0].params.fb_depth, 70);
  assert.equal(read.preset.stages[0].params.dry_wet, 40, "a typed value is saved");
  assert.equal(read.preset.creatorUrl, "https://example.org/jemand", "the words go into the file");
  assert.equal(read.preset.description, "Mein kurzes Echo.");
  await go(page, "own-fx");
  assert.equal(await page.locator("#cee-bk-mine .cee-creator-link").first().getAttribute("href"), "https://example.org/jemand");
  assert.deepEqual(page.errors, []);
});

test("a new insert effect: two blocks from the palette, a name; Meine Effekte opens it again and the trash can asks first", async () => {
  const page = await h.page();
  await open(page);
  await page.click("#cee-baukasten-page-editor");
  await page.click("#cee-bk-new-ifx");
  assert.equal(await page.locator("#cee-bk-blocks .ui-card").count(), 2, "an insert effect has two blocks");
  // Abbrechen goes back to the start; with nothing changed it does not ask.
  await page.click("#cee-bk-fx-cancel");
  await page.locator("#cee-bk-fx-start").waitFor();
  assert.equal(await page.locator("#cee-bk-fx-builder").isVisible(), false, "Abbrechen closes the new effect");
  await page.click("#cee-bk-new-ifx");
  await page.click("#cee-bk-fx-save");
  await page.locator("#app-toasts .cee-toast", { hasText: "mindestens einen Baustein" }).waitFor();
  await page.locator("#cee-bk-block-1").getByRole("button", { name: "Baustein wählen" }).click();
  await page.locator("#cee-bk-palette[open]").waitFor();
  assert.ok(await page.locator("#cee-bk-palette .cee-bk-group h3").count() >= 4, "the blocks come by group");
  await page.locator("#cee-bk-palette .cee-bk-unit", { hasText: "Chorus" }).click();
  await page.locator("#cee-bk-block-1 h4", { hasText: "Chorus" }).waitFor();
  // What fails behind another block (measured, data/findings.mjs) cannot be picked for block 2.
  await page.locator("#cee-bk-block-2").getByRole("button", { name: "Baustein wählen" }).click();
  const ringMod = page.locator("#cee-bk-palette .cee-bk-unit:disabled", { hasText: "Bleibt an zweiter Stelle stumm" }).filter({ hasText: "Ringmodulator" });
  assert.equal(await ringMod.count(), 1, "the ring modulator is silent in block 2 and cannot be picked there");
  assert.equal(await page.locator("#cee-bk-palette .cee-bk-unit:not(:disabled)", { hasText: "Lo-Fi (Decimator)" }).count(), 1, "the stage2-memory patch frees the decimator in block 2");
  // Freed on purpose for a test, it can be picked; the switch says the risk.
  await page.locator("label.ui-switch:has(#cee-bk-risky)").click();
  assert.equal(await page.locator("#cee-bk-palette .cee-bk-unit:not(:disabled)", { hasText: "Ringmodulator" }).count(), 1, "freed, the ring modulator can be picked in block 2");
  await page.locator("label.ui-switch:has(#cee-bk-risky)").click();
  assert.equal(await ringMod.count(), 1, "switched off, it is barred again");
  await page.locator("#cee-bk-palette .ui-dialog-foot .btn").click();
  // Parameters stop where the device stops (data/map/fx-params.mjs), and a control can be added.
  assert.equal(await page.getAttribute("#cee-bk-p-0-dry_wet", "max"), "100");
  const rows = await page.locator("#cee-bk-map .cee-fxmap-row").count();
  await page.click("#cee-bk-map-add");
  assert.equal(await page.locator("#cee-bk-map .cee-fxmap-row").count(), rows + 1, "Steuerung hinzufügen adds a row");
  await page.click("#cee-bk-fx-save");
  await page.locator("#app-toasts .cee-toast", { hasText: "Namen" }).waitFor();
  await page.fill("#cee-bk-fx-name", "Breit");
  await page.click("#cee-bk-fx-save");
  await go(page, "own-fx");
  const own = page.locator("#cee-bk-mine li", { hasText: "Breit" });
  assert.match(await own.textContent(), /Insert-Effekt/);
  await own.locator(".ui-card-link").click();
  assert.equal(await page.inputValue("#cee-bk-fx-name"), "Breit");
  assert.deepEqual(await severeViolations(page), [], "axe, the editor with a block");
  await go(page, "own-fx");
  await own.getByRole("button", { name: "Breit löschen" }).click();
  const dialog = page.locator("dialog.ui-dialog[open]");
  await dialog.getByRole("button", { name: "Abbrechen" }).click();
  assert.equal(await own.count(), 1, "cancel keeps it");
  await own.getByRole("button", { name: "Breit löschen" }).click();
  await dialog.getByRole("button", { name: "Löschen" }).click();
  await own.waitFor({ state: "detached" });
  assert.deepEqual(page.errors, []);
});

test("export: places per slot, a drop swaps two, the trash can empties one; Exportieren asks for the device's firmware, reads an e2sFx.all back", async () => {
  const page = await h.page();
  await open(page);
  await page.click("#cee-bk-tab-mod");
  await openCard(page, "#cee-bk-mod-catalog", "Filter Wobble");
  // A catalog modulation has its own page too: read only, Aufs Gerät not yet, editing makes it an own one.
  await page.locator("#cee-bk-detail-mod").waitFor();
  assert.equal(await page.locator("#cee-bk-detail-title").textContent(), "Filter Wobble");
  assert.equal(await page.locator("#cee-bk-detail-load").isDisabled(), true, "a modulation cannot go on the device live yet");
  assert.ok(await page.locator("#cee-bk-detail-mod li").count() > 0, "the slots that move something are listed");
  await page.click("#cee-bk-detail-own");
  await page.locator("#cee-bk-curve button", { hasText: "Dreieck" }).click();
  assert.equal(await page.getAttribute("#cee-bk-curve button[data-value='2']", "aria-checked"), "true");
  await page.click("#cee-bk-mod-save");
  await page.locator("#app-toasts .cee-toast", { hasText: "steht unter Meine Modulationen" }).waitFor();
  await go(page, "own-mod");
  assert.equal(await page.locator("#cee-bk-mine li", { hasText: "Filter Wobble" }).count(), 1, "a saved modulation is under Meine Modulationen");
  await go(page, "own-fx");
  assert.equal(await page.locator("#cee-bk-mine li", { hasText: "Filter Wobble" }).count(), 0, "and not under Meine Effekte");
  await page.click("#cee-tab-baukasten");
  await page.click("#cee-bk-tab-fx");
  await openCard(page, "#cee-bk-fx-catalog", "Short Delay");
  await page.click("#cee-bk-detail-own");
  await page.locator("#cee-bk-blocks .cee-knob").first().waitFor();

  await page.click("#cee-baukasten-page-export");
  assert.equal(await page.locator("#cee-nav-state #cee-bk-collection").isVisible(), true, "Exportieren sits in the navbar");
  assert.equal(await page.locator("#cee-bk-slots-ifx li").count(), 100, "the insert places first");
  assert.equal(await page.locator("#cee-bk-tab-fx").isVisible(), false, "no Effekte/Modulationen switch: the file holds all three");
  assert.equal(await page.locator("#cee-bk-slots-mfx").count(), 0, "one kind of place at a time");
  await page.click("#cee-bk-export-tab-mfx");
  await page.selectOption("#cee-bk-slot-mfx-3", { label: "Short Delay" });
  await page.locator("#cee-bk-slots-mfx li[data-slot='3'] .cee-bk-grip").dragTo(page.locator("#cee-bk-slots-mfx li[data-slot='100']"));
  assert.equal(await page.locator("#cee-bk-slot-mfx-100 option:checked").textContent(), "Short Delay", "A takes the place of B");
  assert.equal(await page.locator("#cee-bk-slot-mfx-3 option:checked").textContent(), "Werks-Preset", "and B the place of A");
  // What another place holds is not offered again; the place's own choice stays in its list.
  assert.equal(await page.locator("#cee-bk-slot-mfx-1 option", { hasText: "Short Delay" }).count(), 1, "the own Short Delay sits on place 100, the catalog one is left");
  assert.equal(await page.locator("#cee-bk-slot-mfx-100 option", { hasText: "Short Delay" }).count(), 2, "and stays in its own place's list");
  const other = await page.locator("#cee-bk-slot-mfx-1 optgroup[label=Katalog] option").first().textContent();
  assert.equal(await page.locator("#cee-bk-slot-mfx-3 option", { hasText: other }).count(), 1);
  await page.selectOption("#cee-bk-slot-mfx-1", { label: other });
  assert.equal(await page.locator("#cee-bk-slot-mfx-3 option", { hasText: other }).count(), 0, "a pick is gone from the other places");
  await page.getByRole("button", { name: "Master-Effekt Platz 1 leeren" }).click();
  assert.equal(await page.locator("#cee-bk-slot-mfx-3 option", { hasText: other }).count(), 1, "emptied: offered again");
  assert.equal(await page.locator("#cee-bk-slot-mfx-1 option:checked").textContent(), "Werks-Preset");
  // The catalog's effects go on a place too, without saving them as own ones first.
  await page.click("#cee-bk-export-tab-ifx");
  assert.ok(await page.locator("#cee-bk-slot-ifx-2 optgroup[label=Katalog] option").count() > 0, "the catalog's insert effects are offered");
  const fromCatalog = await page.locator("#cee-bk-slot-ifx-2 optgroup[label=Katalog] option").first().textContent();
  await page.selectOption("#cee-bk-slot-ifx-2", { label: fromCatalog });
  await page.click("#cee-bk-export-tab-mod");
  assert.equal(await page.locator("#cee-bk-slots-ifx").count(), 0, "Modulationen show only their places");
  await page.selectOption("#cee-bk-slot-mod-5", { label: "Filter Wobble" });
  // The file is for the firmware on the device, which the user names; the emulator's firmware plays no part.
  await page.click("#cee-bk-collection");
  await page.locator("#app-toasts .cee-toast", { hasText: "welche Firmware auf deiner Electribe" }).waitFor();
  await page.click("#cee-bk-firmware-hacktribe");
  await page.click("#cee-bk-collection");
  await page.locator("#app-toasts .cee-toast", { hasText: "kann nur die App selbst laden" }).waitFor();

  const vsb = await makeFirmwareWithArrays([
    { kind: "mfx", slot: 1, record: makeRecord("mfx", { name: "Mod Delay", devices: { mfx: 0x3b } }) },
    { kind: "ifx", slot: 1, record: makeRecord("ifx", { name: "Chorus", devices: { ifx1: 0x11 } }) },
  ], { patched: true });
  await page.goto(`${h.url}?vsb#emu=${fake.port}:${TOKEN}`);
  await page.setInputFiles("#cee-emu-vsb", h.file("system.vsb", vsb));
  await page.locator("#cee-emu-vsb ~ .ui-dropzone-files", { hasText: "erkannt" }).waitFor();
  await page.click("#cee-tab-baukasten");
  await page.click("#cee-baukasten-page-export");
  assert.equal(await page.isChecked("#cee-bk-firmware-hacktribe input"), true, "the choice is remembered");
  // Korg's original named for the device, a Hacktribe file given: refused, not built for the wrong device
  await page.click("#cee-bk-firmware-stock");
  await page.setInputFiles("#cee-bk-firmware-file", h.file("SYSTEM.VSB", vsb));
  await page.click("#cee-bk-collection");
  await page.locator("#app-toasts .cee-toast", { hasText: "nicht Korgs Original" }).waitFor();
  await page.click("#cee-bk-firmware-hacktribe");
  // A factory preset moves like an own one: Mod Delay from place 1 to place 2, as its record, not rebuilt.
  await page.click("#cee-bk-export-tab-mfx");
  await page.locator("#cee-bk-slots-mfx li[data-slot='1'] .cee-bk-slot-factory", { hasText: "Mod Delay" }).waitFor();
  await page.locator("#cee-bk-slots-mfx li[data-slot='1'] .cee-bk-grip").dragTo(page.locator("#cee-bk-slots-mfx li[data-slot='2']"));
  assert.equal(await page.locator("#cee-bk-slot-mfx-2 option:checked").textContent(), "Werks-Preset von Platz 1: Mod Delay");
  const bytes = await h.download(page, () => page.click("#cee-bk-collection"));
  const read = parseCollection(bytes);
  assert.equal(read.ok, true, read.reason);
  assert.equal(read.build, "hacktribe", "the build the user named");
  const moved = read.entries.find(e => e.kind === "mfx" && e.index === 1);
  assert.equal(readFx(moved.text, units).preset.name, "Mod Delay", "place 2 holds the factory preset of place 1");
  const others = read.entries.filter(e => e !== moved && !(e.kind === "mfx" && e.index === 0));
  assert.deepEqual(others.map(e => [e.kind, e.index]).sort(), [["ifx", 1], ["mfx", 99], ["mod", 4]], "every place at its index, 0-based, a catalog effect as well");

  // the file read back: a fresh browser gets the effects and their places
  await page.evaluate(() => { localStorage.removeItem("cee.baukasten"); localStorage.removeItem("cee.baukasten.slots"); });
  await page.reload();
  await page.click("#cee-tab-baukasten");
  await page.click("#cee-baukasten-page-export");
  await page.setInputFiles("#cee-bk-all", h.file("e2sFx.all", bytes));
  await page.locator("#app-toasts .cee-toast", { hasText: `${read.entries.length} Einträge` }).waitFor();
  await page.click("#cee-bk-export-tab-mfx");
  assert.equal(await page.locator("#cee-bk-slot-mfx-100 option:checked").textContent(), "Short Delay");
  await page.click("#cee-bk-export-tab-ifx");
  assert.equal(await page.locator("#cee-bk-slot-ifx-2 option:checked").textContent(), fromCatalog, "the catalog effect comes back on its place");
  assert.equal(await page.locator("#cee-bk-slot-ifx-2 option:checked").evaluate(o => o.parentElement.label), "Katalog", "as the catalog's, not as an own copy");
  assert.deepEqual(page.errors, []);
});
