import { test, before, after } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { setUp, connectReal, sdMenu } from "./harness.mjs";
import { fakeService, TOKEN } from "./support/fake-emu.mjs";
import { makeFirmware } from "../helpers.mjs";
import { file } from "../support/sample-file.mjs";
import { parseSampleFile } from "../../src/sample-file.mjs";

// The page SD-Karte (site/app/card-files.mjs) in Chrome against the simulated device (src/card-sim.mjs) and cards the test plays.
let h;
before(async () => { h = await setUp(); h.file("system.vsb", await makeFirmware()); });
after(async () => { await h.tearDown(); });

const FIRMWARE = "KORG/blechtribe/System/SYSTEM.VSB";
const SAMPLES = "KORG/blechtribe/Sample/e2sSample.all";
const text = s => Array.from(new TextEncoder().encode(s));
const CARD = { [FIRMWARE]: text("firmware"), [SAMPLES]: text("samples"), "KORG/blechtribe/settings.bin": [1, 2, 3], "Notes/set.txt": text("one\r\ntwo\r\n"), "Notes/take.wav": Array(5000).fill(7), "Notes/Old": null, "readme.txt": text("hi") };

const names = page => page.locator(".cee-card-name").allTextContents();
const onCard = (page, path) => page.evaluate(p => { const f = window.__ceeFiles.get(p); return f ? Array.from(f) : null; }, path);
const tile = (page, name) => page.locator(`.cee-card-tile[data-name="${name}"]`);
const press = (page, name) => tile(page, name).locator("button.cee-card-name").click();
/** What the page offers for a file or folder: its dialog, opened by the tile or by the dots of a folder. */
const offers = async (page, name) => {
  const dots = tile(page, name).locator(".cee-card-more");
  if (await dots.count()) await dots.click(); else await press(page, name);
  return page.locator("#cee-card-actions");
};
const act = async (page, name, what) => (await offers(page, name)).locator(`[data-act=${what}]`).click();
const make = async (page, what) => { await page.click("#cee-card-new"); await page.locator(`#cee-card-make [data-act=${what}]`).click(); };
/** The Samples page: the names in its list, and removing the sample on a slot as the page shows it. */
const sampleNames = page => page.locator(".cee-sf-row .cee-sf-name input").evaluateAll(all => all.map(i => i.value));
const dropSample = async (page, slot) => { await page.locator(`.cee-sf-table tr[data-slot="${slot - 1}"] .cee-sf-menu-cell button`).click(); await page.getByRole("menuitem", { name: "Entfernen" }).click(); };
const said = (page, part) => page.locator("#app-toasts .cee-toast", { hasText: part }).first().waitFor();
const dialog = page => page.locator("dialog[open]").last();
const answer = (page, label) => dialog(page).getByRole("button", { name: label, exact: true }).click();
const listed = (page, want) => page.waitForFunction(w => [...document.querySelectorAll(".cee-card-name")].map(n => n.textContent).join() === w && !document.querySelector("#cee-card-reload").disabled, want.join());

/** The cards themselves stand on the page as folders, nothing of what is on them. */
const cardsAre = async (page, want) => {
  await page.waitForFunction(w => [...document.querySelectorAll('.cee-card-tile[data-kind="card"]')].map(n => n.dataset.name).join() === w, want.join());
  for (const id of ["#cee-card-upload", "#cee-card-new", "#cee-card-back"]) assert.equal(await page.locator(id).isVisible(), false, id);
};

/** The page with the simulated Electribe attached and its card holding `files`, the tab SD-Karte open. */
async function open({ files = CARD, query = "cardfiles", folder = null } = {}) {
  const page = await h.page({ device: true });
  await page.goto(`${h.url}?${query}#device`);
  await page.evaluate(() => window.__ceeStubReady);
  await page.evaluate(all => { for (const [p, b] of Object.entries(all)) window.__ceeFiles?.put(p, b); }, files);
  await connectReal(page);
  await page.click("#cee-tab-card");
  if (folder) { await press(page, folder); await page.waitForFunction(f => document.querySelector("#cee-card-path [aria-current]").textContent === f, folder); }
  return page;
}

test("on the website the page says where the card is edited, and nothing else of it shows", async () => {
  const page = await h.page();
  await page.route("**/emu.json", route => route.fulfill({ status: 404, contentType: "text/html", body: "Not found" }));
  await page.goto(`${h.url}#card`);
  const note = page.locator("#cee-card-web");
  await note.waitFor();
  assert.match(await note.textContent(), /in der App GELUMPE/);
  assert.equal(await note.locator("a").getAttribute("href"), "https://github.com/KuhlerBuhler/kuhlers-gelumpe/releases/latest");
  for (const id of ["#cee-card-connect", "#cee-card-old", "#cee-card-list", "#cee-card-upload"]) assert.equal(await page.locator(id).isVisible(), false, id);
  assert.deepEqual(page.errors.filter(e => !/status of 404/.test(e)), []);
});

test("without a device it says to connect one, with an older firmware where the new one is", async () => {
  const page = await h.page();
  await page.goto(`${h.url}#card`);
  await page.locator("#cee-card-connect").waitFor();
  assert.equal(await page.locator("#cee-card-web").isVisible(), false);
  const old = await open({ query: "card" });
  await old.locator("#cee-card-old").waitFor();
  assert.equal(await old.locator("#cee-card-list").isVisible(), false);
  await old.locator("#cee-card-old button").click();
  assert.equal(await old.locator("#cee-area-patcher").isVisible(), true);
});

test("folders open by a click and by the path, with sizes and the room that is left", async () => {
  const page = await open();
  await listed(page, ["KORG", "Notes", "readme.txt"]);
  assert.match(await tile(page, "readme.txt").locator(".cee-card-meta").textContent(), /^2 B$/);
  assert.match(await page.locator("#cee-card-summary").textContent(), /^Einträge: 3\. Frei: /);
  await press(page, "Notes");
  await listed(page, ["Old", "set.txt", "take.wav"]);
  assert.deepEqual(await page.locator("#cee-card-path button").allTextContents(), ["SD-Karte", "Notes"]);
  await press(page, "Old");
  await page.locator("#cee-card-path button", { hasText: "Old" }).waitFor();
  assert.equal(await page.locator("#cee-card-upload").isVisible(), true, "an empty folder takes files too");
  await page.click("#cee-card-back");
  await listed(page, ["Old", "set.txt", "take.wav"]);
  await page.locator("#cee-card-path button").first().click();
  await listed(page, ["KORG", "Notes", "readme.txt"]);
  assert.equal(await page.locator("#cee-card-back").isVisible(), false);
  assert.deepEqual(page.errors, []);
});

test("a file comes to the computer as it is on the card", async () => {
  const page = await open({ folder: "Notes" });
  const got = page.waitForEvent("download");
  await act(page, "take.wav", "download");
  const file = await got;
  assert.equal(file.suggestedFilename(), "take.wav");
  assert.deepEqual([...readFileSync(await file.path())], CARD["Notes/take.wav"]);
});

test("files are uploaded, an existing one only after the question", async () => {
  const page = await open({ folder: "Notes" });
  const pick = async (name, bytes) => page.setInputFiles("#cee-card-file", { name, mimeType: "application/octet-stream", buffer: Buffer.from(bytes) });
  await pick("new.bin", Array(9000).fill(3));
  await said(page, "new.bin ist auf der Karte");
  await listed(page, ["new.bin", "Old", "set.txt", "take.wav"].sort((a, b) => (a === "Old" ? -1 : b === "Old" ? 1 : a.localeCompare(b))));
  assert.deepEqual(await onCard(page, "Notes/new.bin"), Array(9000).fill(3));
  await pick("take.wav", [1]);
  await answer(page, "Abbrechen");
  assert.equal((await onCard(page, "Notes/take.wav")).length, 5000);
  await pick("take.wav", [1]);
  await answer(page, "Ersetzen");
  await said(page, "take.wav ist auf der Karte");
  assert.deepEqual(await onCard(page, "Notes/take.wav"), [1]);
  await pick("Grüße.txt", [2]);
  assert.match(await dialog(page).textContent(), /Gruesse\.txt/);
  await dialog(page).locator("input").fill("Gruesse.txt");
  await answer(page, "Hochladen");
  await said(page, "Gruesse.txt ist auf der Karte");
  assert.equal(await onCard(page, "KORG/blechtribe/upload.tmp"), null);
  assert.deepEqual(page.errors, []);
});

test("a stopped upload leaves the file that was there", async () => {
  const page = await open({ folder: "Notes", query: "cardfiles&latency=30" });
  await page.setInputFiles("#cee-card-file", { name: "take.wav", mimeType: "audio/wav", buffer: Buffer.alloc(3000000, 9) });
  await answer(page, "Ersetzen");
  await page.click("#cee-card-cancel");
  await page.locator("#cee-card-cancel").waitFor({ state: "hidden" });
  assert.equal((await onCard(page, "Notes/take.wav")).length, 5000);
  assert.equal(await onCard(page, "KORG/blechtribe/upload.tmp"), null);
});

test("without the desktop app a text file is edited in the page and keeps its line ends", async () => {
  const page = await open({ folder: "Notes" });
  assert.deepEqual(await (await offers(page, "take.wav")).locator("[data-act]").evaluateAll(all => all.map(b => b.dataset.act)), ["download", "rename", "delete"]);
  await page.keyboard.press("Escape");
  await act(page, "set.txt", "edit");
  const area = page.locator("#cee-card-text");
  assert.equal(await area.inputValue(), "one\ntwo\n");
  await area.fill("one\nthree\n");
  await page.keyboard.press("Escape");
  await answer(page, "Abbrechen");
  assert.equal(await area.inputValue(), "one\nthree\n", "Escape asks before it throws the change away");
  await page.click("#cee-card-editor-save");
  await said(page, "set.txt ist auf der Karte");
  assert.deepEqual(await onCard(page, "Notes/set.txt"), text("one\r\nthree\r\n"));
  assert.equal(await page.locator("#cee-card-editor").count(), 0);
});

/** The desktop app's side of a file that is open in a program (src-tauri/src/open_file.rs): `window.__copies`, saved to by save(). */
const inApp = page => page.evaluate(() => {
  const copies = window.__copies = [];
  globalThis.__TAURI__ = { core: { invoke: async (command, body, options) => {
    if (command === "file_open") return copies.push({ name: decodeURIComponent(options.headers["x-file-name"]), bytes: [...body], saves: 0 }) - 1;
    const copy = copies[body.id];
    return command === "file_open_state" ? `${copy.saves}` : Uint8Array.from(copy.bytes).buffer;
  } } };
});
const save = (page, i, bytes) => page.evaluate(([n, b]) => { window.__copies[n].bytes = b; window.__copies[n].saves++; }, [i, bytes]);

test("in the desktop app a file opens in a program, and what it saves goes on the card after the question", async () => {
  const page = await open({ folder: "Notes" });
  await inApp(page);
  assert.deepEqual(await (await offers(page, "take.wav")).locator("[data-act]").evaluateAll(all => all.map(b => b.dataset.act)), ["open", "download", "rename", "delete"]);
  await page.keyboard.press("Escape");
  await act(page, "set.txt", "open");
  await said(page, "set.txt ist in einem anderen Programm offen");
  assert.deepEqual(await page.evaluate(() => window.__copies[0]), { name: "set.txt", bytes: CARD["Notes/set.txt"], saves: 0 });

  await save(page, 0, text("one\r\nthree\r\n"));
  await dialog(page).getByText("Notes/set.txt").waitFor();
  await answer(page, "Abbrechen");
  assert.deepEqual(await onCard(page, "Notes/set.txt"), CARD["Notes/set.txt"]);

  await save(page, 0, text("four"));
  await page.evaluate(() => { window.__ceeFiles.busy = true; });
  await answer(page, "Speichern");
  await said(page, "nimmt gerade auf");
  await page.evaluate(() => { window.__ceeFiles.busy = false; });
  await answer(page, "Speichern");
  await said(page, "set.txt ist auf der Karte");
  assert.deepEqual(await onCard(page, "Notes/set.txt"), text("four"), "what did not reach the card is asked about again");

  await make(page, "text");
  await dialog(page).locator("input").fill("list.txt");
  await answer(page, "Anlegen");
  await said(page, "list.txt ist in einem anderen Programm offen");
  await save(page, 1, text("Kick"));
  await answer(page, "Speichern");
  await listed(page, ["Old", "list.txt", "set.txt", "take.wav"]);
  assert.deepEqual(await onCard(page, "Notes/list.txt"), text("Kick"));

  await page.locator("#cee-card-path button").first().click();
  for (const f of ["KORG", "blechtribe"]) await press(page, f);
  assert.deepEqual(await (await offers(page, "settings.bin")).locator("[data-act]").evaluateAll(all => all.map(b => b.dataset.act)), ["open", "download", "rename", "delete"]);
  await page.keyboard.press("Escape");
  await press(page, "Sample");
  assert.deepEqual(await (await offers(page, "e2sSample.all")).locator("[data-act]").evaluateAll(all => all.map(b => b.dataset.act)), ["open", "download"], "the device refuses to write the samples this way");
  assert.deepEqual(page.errors, []);
});

test("folders and text files are made, names changed, files deleted after the question", async () => {
  const page = await open({ folder: "Notes" });
  await make(page, "folder");
  await dialog(page).locator("input").fill("a:b");
  await answer(page, "Anlegen");
  await page.waitForFunction(() => /Zeichen :/.test([...document.querySelectorAll("dialog[open]")].at(-1)?.textContent ?? ""));
  await dialog(page).locator("input").fill("Live");
  await answer(page, "Anlegen");
  await listed(page, ["Live", "Old", "set.txt", "take.wav"]);
  await make(page, "text");
  await dialog(page).locator("input").fill("list.txt");
  await answer(page, "Anlegen");
  await page.locator("#cee-card-text").fill("Kick");
  await page.click("#cee-card-editor-save");
  await listed(page, ["Live", "Old", "list.txt", "set.txt", "take.wav"]);
  await act(page, "list.txt", "rename");
  await dialog(page).locator("input").fill("set.txt");
  await answer(page, "Umbenennen");
  await said(page, "set.txt gibt es in diesem Ordner schon");
  await act(page, "list.txt", "rename");
  await dialog(page).locator("input").fill("order.txt");
  await answer(page, "Umbenennen");
  await listed(page, ["Live", "Old", "order.txt", "set.txt", "take.wav"]);
  await act(page, "order.txt", "delete");
  await answer(page, "Abbrechen");
  assert.ok(await onCard(page, "Notes/order.txt"));
  await act(page, "order.txt", "delete");
  await answer(page, "Löschen");
  await listed(page, ["Live", "Old", "set.txt", "take.wav"]);
  await page.locator("#cee-card-path button").first().click();
  await listed(page, ["KORG", "Notes", "readme.txt"]);
  await act(page, "Notes", "delete");
  await answer(page, "Löschen");
  await said(page, "Im Ordner Notes liegt noch etwas");
  assert.deepEqual(page.errors, []);
});

test("what the device lives from is guarded: samples have their page, a firmware file its size and a warning", async () => {
  const page = await open();
  await tile(page, "KORG").waitFor();
  assert.equal(await tile(page, "KORG").locator(".cee-card-more").count(), 0, "the folder of the device is neither renamed nor deleted");
  for (const f of ["KORG", "blechtribe", "System"]) { await press(page, f); await page.waitForFunction(n => document.querySelector("#cee-card-path [aria-current]").textContent === n, f); }
  await page.setInputFiles("#cee-card-file", { name: "SYSTEM.VSB", mimeType: "application/octet-stream", buffer: Buffer.alloc(500) });
  assert.match(await dialog(page).textContent(), /SOFTWARE UPDATE/);
  await answer(page, "Ersetzen");
  await said(page, "Die Größe stimmt nicht");
  assert.deepEqual(await onCard(page, FIRMWARE), text("firmware"));
  await act(page, "SYSTEM.VSB", "delete");
  assert.match(await dialog(page).textContent(), /SOFTWARE UPDATE/);
  await answer(page, "Abbrechen");
  await page.locator("#cee-card-path button").nth(2).click();
  await press(page, "Sample");
  await tile(page, "e2sSample.all").waitFor();
  const samples = await offers(page, "e2sSample.all");
  assert.deepEqual(await samples.locator("[data-act]").evaluateAll(all => all.map(b => b.dataset.act)), ["open", "download"]);
  await page.evaluate(b => window.__ceeCard.set("e2sSample.all", Uint8Array.from(b)), Array.from(file({ 500: "Kick", 501: "Snare" })));
  await samples.locator("[data-act=open]").click();
  assert.equal(await page.locator("#cee-area-sampleset").isVisible(), true);
  await page.locator(".cee-sf-row").first().waitFor();
  assert.deepEqual(await sampleNames(page), ["Kick", "Snare"]);

  await page.locator("#cee-sf-job").waitFor({ state: "hidden" });
  await dropSample(page, 501);
  await page.click("#cee-tab-card");
  await act(page, "e2sSample.all", "open");
  assert.equal(await page.locator("#cee-sf-job").isVisible(), false);
  assert.deepEqual(await sampleNames(page), ["Snare"], "a change that is not written yet stays");
});

test("a copy of the sample file opens on the Samples page and is written back to its own place", async () => {
  const COPY = "Backup/e2sSample alt.all";
  const page = await open({ files: { [SAMPLES]: text("samples"), [COPY]: Array.from(file({ 500: "Kick", 501: "Snare" })), "Backup/e2sSample leer.all": text("nothing") }, folder: "Backup" });
  await page.evaluate(b => window.__ceeCard.set("e2sSample.all", Uint8Array.from(b)), Array.from(file({ 500: "Hat" })));
  const shown = () => sampleNames(page);
  assert.deepEqual(await (await offers(page, "e2sSample alt.all")).locator("[data-act]").evaluateAll(all => all.map(b => b.dataset.act)), ["open", "download", "rename", "delete"]);
  await page.locator("#cee-card-actions [data-act=open]").click();
  await page.locator("#cee-area-sampleset .cee-sf-row").first().waitFor();
  assert.deepEqual(await shown(), ["Kick", "Snare"]);
  assert.match(await page.locator("#cee-sf-summary").textContent(), /^Backup\/e2sSample alt\.all: 2 Samples/);
  await dropSample(page, 501);
  await page.click("#cee-sf-save");
  assert.match(await dialog(page).textContent(), /Backup\/e2sSample alt\.all auf der Karte speichern/);
  await answer(page, "Schreiben");
  await said(page, "Backup/e2sSample alt.all ist auf der Karte");
  assert.deepEqual(parseSampleFile(Uint8Array.from(await onCard(page, COPY))).samples.map(s => s.name), ["Snare"]);
  assert.equal(await page.evaluate(() => window.__ceeCard.get("e2sSample.all").length), file({ 500: "Hat" }).length, "the file of the device is left alone");

  await dropSample(page, 502);
  await page.click("#cee-tab-card");
  await page.locator("#cee-card-path button").first().click();
  for (const f of ["KORG", "blechtribe", "Sample"]) await press(page, f);
  await act(page, "e2sSample.all", "open");
  await answer(page, "Abbrechen");
  assert.equal(await page.locator("#cee-area-card").isVisible(), true, "a change to the copy is not lost without a question");
  await act(page, "e2sSample.all", "open");
  await answer(page, "Verwerfen");
  await page.waitForFunction(() => [...document.querySelectorAll(".cee-sf-name input")].map(i => i.value).join() === "Hat");
  await page.locator("#cee-sf-job").waitFor({ state: "hidden" });

  await page.click("#cee-tab-card");
  await page.locator("#cee-card-path button").first().click();
  await press(page, "Backup");
  await act(page, "e2sSample leer.all", "open");
  await said(page, "Kopf");
  assert.equal(await page.locator("#cee-area-card").isVisible(), true);
  assert.deepEqual(page.errors, []);
});

test("a running recording, a full card and a pulled cable end in a message, not in a dead page", async () => {
  const page = await open({ folder: "Notes" });
  await page.evaluate(() => { window.__ceeFiles.busy = true; });
  await act(page, "take.wav", "delete");
  await answer(page, "Löschen");
  await said(page, "nimmt gerade auf");
  await page.evaluate(() => { window.__ceeFiles.busy = false; window.__ceeFiles.free = 0; });
  await page.click("#cee-card-reload");
  await page.waitForFunction(() => /Frei: 0 B/.test(document.querySelector("#cee-card-summary").textContent));
  await page.setInputFiles("#cee-card-file", { name: "big.wav", mimeType: "audio/wav", buffer: Buffer.alloc(5000) });
  await said(page, "big.wav passt nicht auf die Karte");
  await page.evaluate(() => { const out = window.__ceeSim.access.outputs.get("sim-out"); out.state = "disconnected"; window.__ceeSim.access.onstatechange?.({ port: out }); });
  await page.locator("#cee-card-connect").waitFor();
  assert.equal(await page.locator("#cee-card-list").isVisible(), false);
});

/** The app's side of cards in the computer or the phone (src-tauri/src/card_folder.rs): `window.__cards`, files by their path, folders null. */
const withCards = (page, cards, { mobile = false, next = null } = {}) => page.addInitScript(({ cards, mobile, next }) => {
  if (mobile) window.__GELUMPE_MOBILE = true;
  window.__cards = cards;
  const run = {
    blech_cards: () => window.__cards.map(({ root, volume }) => ({ root, volume })),
    card_add: () => { if (next?.korg) window.__cards.push(next.card); return next && { card: { root: next.card.root, volume: next.card.volume }, korg: next.korg }; },
    card_folder_list: (files, { path }) => {
      const rows = new Map();
      for (const [at, bytes] of Object.entries(files)) {
        if (path && !at.startsWith(`${path}/`)) continue;
        const [name, ...more] = at.slice(path ? path.length + 1 : 0).split("/");
        rows.set(name, { name, folder: more.length > 0 || bytes === null, size: more.length || !bytes ? 0 : bytes.length, modified: 1766620800000 });
      }
      return [...rows.values()];
    },
    card_folder_make: (files, { path }) => { files[path] = null; },
    card_file_read: (files, { path }) => Uint8Array.from(files[path]).buffer,
    card_rename: (files, { path, name }) => { files[[...path.split("/").slice(0, -1), name].join("/")] = files[path]; delete files[path]; },
    card_delete: (files, { path }) => { delete files[path]; },
  };
  window.__TAURI__ = { core: { invoke: async (command, args, options) => {
    const sent = options?.headers && Object.fromEntries(Object.entries(options.headers).map(([k, v]) => [k, decodeURIComponent(v)]));
    const card = window.__cards.find(c => c.root === (sent?.["x-card-root"] ?? args?.root));
    if (command === "card_file_write") { card.files[sent["x-card-path"]] = [...args]; (card.replaced ??= []).push(sent["x-card-replace"]); return null; }
    if (!run[command]) throw command;
    if (/^card_(f|r|d)/.test(command)) { if (!card) throw "Diese Karte ist nicht mehr da."; return run[command](card.files, args); }
    return run[command]();
  } } };
}, { cards, mobile, next });
const inCard = (page, i = 0) => page.evaluate(n => window.__cards[n].files, i);
const READER = () => ({ root: "/Volumes/NO NAME", volume: "NO NAME", files: { "KORG/blechtribe/System/SYSTEM.VSB": [1], "Notes/set.txt": [104, 105], "Notes/Old/a.txt": [1], "readme.txt": [1, 2] } });

test("a card in the computer is read and changed like the one in the device", async () => {
  const page = await h.page();
  await withCards(page, [READER()]);
  await page.goto(`${h.url}#card`);
  await listed(page, ["KORG", "Notes", "readme.txt"]);
  for (const id of ["#cee-card-connect", "#cee-card-path", "#cee-card-back", "#cee-card-add"]) assert.equal(await page.locator(id).isVisible(), false, id);
  assert.equal(await page.locator("#cee-card-summary").textContent(), "Einträge: 3.");
  await press(page, "Notes");
  await listed(page, ["Old", "set.txt"]);

  const pick = bytes => page.setInputFiles("#cee-card-file", { name: "Käse.bin", mimeType: "application/octet-stream", buffer: Buffer.from(bytes) });
  await pick([7, 8]);
  await dialog(page).locator("input").fill("Kaese.bin");
  await answer(page, "Hochladen");
  await said(page, "Kaese.bin ist auf der Karte");
  assert.deepEqual((await inCard(page))["Notes/Kaese.bin"], [7, 8]);
  await page.setInputFiles("#cee-card-file", { name: "set.txt", mimeType: "text/plain", buffer: Buffer.from([9]) });
  await answer(page, "Ersetzen");
  await said(page, "set.txt ist auf der Karte");
  assert.deepEqual((await inCard(page))["Notes/set.txt"], [9]);
  assert.deepEqual(await page.evaluate(() => window.__cards[0].replaced), ["0", "1"]);

  await act(page, "Kaese.bin", "rename");
  await dialog(page).locator("input").fill("SET.txt");
  await answer(page, "Umbenennen");
  await said(page, "SET.txt gibt es");
  assert.deepEqual((await inCard(page))["Notes/Kaese.bin"], [7, 8]);
  await act(page, "Old", "delete");
  await answer(page, "Löschen");
  await said(page, "Im Ordner Old liegt noch etwas");
  assert.deepEqual((await inCard(page))["Notes/Old/a.txt"], [1]);
  await act(page, "Kaese.bin", "delete");
  await answer(page, "Löschen");
  await listed(page, ["Old", "set.txt"]);

  await page.evaluate(() => { window.__cards = []; });
  await page.locator("#cee-card-connect").waitFor();
  assert.equal(await page.locator("#cee-card-list").isVisible(), false, "a pulled card is not shown any more");
});

test("on the phone the card is chosen on this page and starts in its folder KORG", async () => {
  const page = await h.page();
  await withCards(page, [], { mobile: true, next: { korg: true, card: { root: "content://card", volume: "SD", files: { "KORG/blechtribe/System/SYSTEM.VSB": [1], "KORG/notes.txt": [1, 2] } } } });
  await page.goto(`${h.url}#card`);
  assert.match(await page.locator("#cee-card-connect").textContent(), /im Handy/);
  await page.click("#cee-card-add");
  await answer(page, "SD-Karte wählen");
  await listed(page, ["blechtribe", "notes.txt"]);
  assert.equal(await page.locator("#cee-card-add").isVisible(), false);
  assert.equal(await page.locator("#cee-card-back").isVisible(), false);
  await press(page, "blechtribe");
  await listed(page, ["System"]);
  assert.deepEqual(await page.locator("#cee-card-path button").allTextContents(), ["SD-Karte", "blechtribe"]);
  await page.setInputFiles("#cee-card-file", { name: "a.bin", mimeType: "application/octet-stream", buffer: Buffer.from([5]) });
  await said(page, "a.bin ist auf der Karte");
  assert.deepEqual((await inCard(page))["KORG/blechtribe/a.bin"], [5]);
  await page.click("#cee-card-back");
  await listed(page, ["blechtribe", "notes.txt"]);
});

test("with the Electribe and a card there the person chooses between them", async () => {
  const page = await h.page({ device: true });
  await withCards(page, [READER()]);
  await page.goto(`${h.url}?cardfiles#device`);
  await page.evaluate(() => window.__ceeStubReady);
  await page.evaluate(() => window.__ceeFiles.put("device.txt", [1]));
  await connectReal(page);
  await page.click("#cee-tab-card");
  await cardsAre(page, ["In der Electribe", "NO NAME"]);
  await press(page, "In der Electribe");
  await tile(page, "device.txt").waitFor();
  await page.click("#cee-card-back");
  await press(page, "NO NAME");
  await listed(page, ["KORG", "Notes", "readme.txt"]);
  await press(page, "Notes");
  await listed(page, ["Old", "set.txt"]);
  assert.deepEqual(await page.locator("#cee-card-path button").allTextContents(), ["SD-Karte", "NO NAME", "Notes"]);
  await page.locator("#cee-card-path button", { hasText: "NO NAME" }).click();
  await listed(page, ["KORG", "Notes", "readme.txt"]);
  await page.locator("#cee-card-path button", { hasText: "SD-Karte" }).click();
  await cardsAre(page, ["In der Electribe", "NO NAME"]);
  await press(page, "In der Electribe");
  await tile(page, "device.txt").waitFor();
  assert.equal(await tile(page, "Notes").count(), 0);
});

/** A running emulator service with its card, and the page linked to it; `cards` are in the computer or the phone. */
async function withEmulator(t, cards = [], { hooks = {}, ...phone } = {}) {
  const fake = await fakeService(new URL(h.url).origin);
  Object.assign(fake.hooks, hooks);
  t.after(() => fake.server.close());
  const page = await h.page();
  await withCards(page, cards, phone);
  await page.goto(`${h.url}#emu=${fake.port}:${TOKEN}`);
  return { page, fake };
}
/** Turns the switch of the emulator's card and leaves the page to its questions. */
const turn = async page => {
  await sdMenu(page);
  await page.waitForFunction(() => !document.querySelector("#cee-sd-inserted").disabled);
  await page.locator("label:has(#cee-sd-inserted)").click();
};
const cardIs = (page, inside) => page.waitForFunction(want => { const s = document.querySelector("#cee-sd-inserted"); return s.checked === want && !s.disabled; }, inside);
const question = page => page.locator("#cee-sd-save .ui-dialog-text").allTextContents();
const KORG = () => ({ root: "/Volumes/MINE", volume: "MINE", files: { "KORG/blechtribe/settings.bin": [1, 2], "KORG/blechtribe/old.txt": [3], "KORG/blechtribe/name.txt": [2], "KORG/blechtribe/Sample": null, "KORG/.DS_Store": [9], "Notes/set.txt": [4] } });
/** Puts the card MINE into the emulator as a copy. */
const insertMine = async page => {
  await turn(page);
  await page.locator("#cee-sd-choose").getByRole("button", { name: "MINE" }).click();
  await cardIs(page, true);
};

test("the emulator's card is read and changed on the page like any other", async t => {
  const { page, fake } = await withEmulator(t);
  await page.click("#cee-tab-card");
  await listed(page, ["KORG"]);
  assert.deepEqual(await page.locator("#cee-card-path button").allTextContents(), ["SD-Karte", "Im Emulator"], "a card that is alone opens by itself");
  await page.click("#cee-card-back");
  await cardsAre(page, ["Im Emulator"]);
  await press(page, "Im Emulator");
  await listed(page, ["KORG"]);
  assert.equal(await page.locator("#cee-card-connect").isVisible(), true, "how to get to a real card stays there");
  assert.match(await page.locator("#cee-card-summary").textContent(), /900 MB/);
  await press(page, "KORG");
  await press(page, "hacktribe");
  await listed(page, ["Pattern", "own.txt"]);
  await page.setInputFiles("#cee-card-file", { name: "new.bin", mimeType: "application/octet-stream", buffer: Buffer.from([7, 8]) });
  await said(page, "new.bin ist auf der Karte");
  assert.deepEqual(fake.card.own["KORG/hacktribe/new.bin"], [7, 8]);
  await act(page, "new.bin", "rename");
  await dialog(page).locator("input").fill("other.bin");
  await answer(page, "Umbenennen");
  await listed(page, ["Pattern", "other.bin", "own.txt"]);
  assert.deepEqual([...await h.download(page, () => act(page, "other.bin", "download"))], [7, 8]);
  fake.hooks.cardBusy = true;
  await act(page, "other.bin", "delete");
  await answer(page, "Löschen");
  await said(page, "Die Electribe im Emulator schreibt gerade auf die Karte");
  fake.hooks.cardBusy = false;
  await act(page, "other.bin", "delete");
  await answer(page, "Löschen");
  await listed(page, ["Pattern", "own.txt"]);
  await make(page, "folder");
  await dialog(page).locator("input").fill("Neu");
  await dialog(page).locator("input").press("Enter");
  await listed(page, ["Neu", "Pattern", "own.txt"]);
  assert.equal(fake.card.own["KORG/hacktribe/Neu"], null);
});

test("a sample file goes onto the emulator's card, the first one and one over it, a broken one does not", async t => {
  const { page, fake } = await withEmulator(t);
  Object.assign(fake.card.own, { "KORG/blechtribe": null, "KORG/blechtribe/Sample": null });
  const pick = bytes => page.setInputFiles("#cee-card-file", { name: "e2sSample.all", mimeType: "application/octet-stream", buffer: Buffer.from(bytes) });
  await page.click("#cee-tab-card");
  for (const f of ["KORG", "blechtribe", "Sample"]) await press(page, f);
  await listed(page, []);
  await pick(text("no samples"));
  await said(page, "Das ist keine e2sSample.all");
  assert.equal(fake.card.own[SAMPLES], undefined);
  await pick(file({ 500: "Kick" }));
  await said(page, "Auf die Karte geschrieben");
  await listed(page, ["e2sSample.all"]);
  await pick(file({ 500: "Kick", 501: "Snare" }));
  await answer(page, "Ersetzen");
  const inFile = () => parseSampleFile(Uint8Array.from(fake.card.own[SAMPLES])).samples.map(s => s.name);
  for (let i = 0; i < 100 && inFile().length < 2; i++) await page.waitForTimeout(50);
  assert.deepEqual(inFile(), ["Kick", "Snare"]);
});

test("a real card that comes in stands beside the emulator's, each as a folder", async t => {
  const { page } = await withEmulator(t);
  await page.click("#cee-tab-card");
  await listed(page, ["KORG"]);
  await page.evaluate(card => { window.__cards.push(card); }, READER());
  await cardsAre(page, ["NO NAME", "Im Emulator"]);
  assert.equal(await page.locator("#cee-card-connect").isVisible(), false);
  await press(page, "Im Emulator");
  await listed(page, ["KORG"]);
  await page.click("#cee-card-back");
  await press(page, "NO NAME");
  await listed(page, ["KORG", "Notes", "readme.txt"]);
  await page.evaluate(() => { window.__cards = []; });
  await listed(page, ["KORG"]);
  assert.deepEqual(await page.locator("#cee-card-path button").allTextContents(), ["SD-Karte", "Im Emulator"]);
});

test("on the phone the real card is still to be chosen beside the emulator's, and then goes into it", async t => {
  const { page, fake } = await withEmulator(t, [], { mobile: true, next: { korg: true, card: { ...KORG(), root: "content://card" } } });
  await page.evaluate(() => { document.querySelector("#cee-tab-card").click(); });
  await listed(page, ["KORG"]);
  await page.click("#cee-card-add");
  await answer(page, "SD-Karte wählen");
  await tile(page, "blechtribe").waitFor();
  assert.equal(await page.locator("#cee-card-add").isVisible(), false);
  await page.evaluate(() => { document.querySelector("#cee-tab-emu").click(); });
  await insertMine(page);
  assert.equal(fake.card.note.root, "content://card");
});

test("without a card of one's own the emulator's goes in without a question", async t => {
  const { page, fake } = await withEmulator(t);
  await turn(page);
  await cardIs(page, true);
  assert.equal(await page.locator("dialog[open]").count(), 0);
  assert.deepEqual(fake.seen.sdCalls, ["/sd/insert"]);
});

test("a service that takes no copy, like the ESX-1's, is not offered one's own card", async t => {
  const { page, fake } = await withEmulator(t, [KORG()], { hooks: { cardSize: 0 } });
  await turn(page);
  await cardIs(page, true);
  assert.deepEqual(fake.seen.sdCalls, ["/sd/insert"]);
});

test("one's own card goes into the emulator as a copy, and its changes come back after the question", async t => {
  const { page, fake } = await withEmulator(t, [KORG()]);
  await insertMine(page);
  assert.deepEqual(fake.card.copy, { "KORG/blechtribe": null, "KORG/blechtribe/settings.bin": [1, 2], "KORG/blechtribe/old.txt": [3], "KORG/blechtribe/name.txt": [2], "KORG/blechtribe/Sample": null }, "the folder KORG without the computer's hidden files");
  await page.click("#cee-tab-card");
  await press(page, "Im Emulator");
  await listed(page, ["KORG"]);

  fake.card.copy["KORG/blechtribe/settings.bin"] = [5, 6];
  fake.card.copy["KORG/blechtribe/Pattern"] = null;
  fake.card.copy["KORG/blechtribe/Pattern/new.txt"] = [7];
  fake.card.copy["KORG/blechtribe/NAME.txt"] = [2];
  for (const gone of ["old.txt", "name.txt", "Sample"]) delete fake.card.copy[`KORG/blechtribe/${gone}`];
  await page.click("#cee-tab-emu");
  await turn(page);
  await page.locator("#cee-sd-save").waitFor();
  assert.deepEqual(await question(page), ["Wird ersetzt: KORG/blechtribe/settings.bin", "Kommt dazu: KORG/blechtribe/NAME.txt, KORG/blechtribe/Pattern/new.txt", "Wird gelöscht: KORG/blechtribe/Sample, KORG/blechtribe/old.txt"]);
  assert.deepEqual(await inCard(page), KORG().files, "nothing is written before the answer");
  await answer(page, "Auf MINE speichern");
  await said(page, "Die Änderungen sind auf MINE");
  assert.deepEqual(await inCard(page), {
    "KORG/blechtribe/settings.bin": [5, 6], "KORG/.DS_Store": [9], "Notes/set.txt": [4], "KORG/blechtribe/Pattern": null, "KORG/blechtribe/Pattern/new.txt": [7],
    "KORG/blechtribe/name.txt": [2], "KORG/blechtribe/NAME.txt": [2],      // one file on a real card: written over, so not deleted after that
  });
  assert.equal(fake.card.copy, null);
  assert.deepEqual(fake.card.own["KORG/hacktribe/own.txt"], [1], "the emulator has its own card back");
});

test("a copy without changes goes without a question", async t => {
  const { page, fake } = await withEmulator(t, [KORG()]);
  await insertMine(page);
  await turn(page);
  await cardIs(page, false);
  assert.equal(await page.locator("dialog[open]").count(), 0);
  assert.equal(fake.card.copy, null);
  assert.deepEqual(await inCard(page), KORG().files);
});

test("a card that changed meanwhile or is gone is not written over unasked", async t => {
  const { page, fake } = await withEmulator(t, [KORG()]);
  // A busy browser reports a closed dialog late; the next question still comes only once the last one is gone.
  await page.evaluate(() => window.addEventListener("close", e => {
    if (!e.isTrusted) return;
    e.stopImmediatePropagation();
    setTimeout(() => e.target.dispatchEvent(new Event("close")), 500);
  }, true));
  await insertMine(page);
  fake.card.copy["KORG/blechtribe/settings.bin"] = [5, 6];
  await page.evaluate(() => { window.__away = window.__cards; window.__cards = []; });
  await turn(page);
  await page.locator("#cee-sd-save").waitFor();
  assert.match((await question(page))[0], /^MINE ist gerade nicht da/);
  assert.equal(await dialog(page).getByRole("button", { name: "Auf MINE speichern" }).count(), 0);
  await page.evaluate(() => { window.__cards = window.__away; window.__cards[0].files["KORG/blechtribe/settings.bin"] = [8, 8, 8]; });
  await answer(page, "Noch einmal suchen");
  await page.locator("#cee-sd-save [data-act=save]").waitFor();
  assert.match((await question(page))[0], /^Auf MINE liegt nicht mehr dasselbe/);

  // Changed again while the question stands: it is asked anew, nothing is written.
  await page.evaluate(() => { window.__cards[0].files["KORG/late.txt"] = [1]; });
  await answer(page, "Auf MINE speichern");
  await page.locator("#cee-sd-save [data-act=save]").waitFor();
  assert.deepEqual((await inCard(page))["KORG/blechtribe/settings.bin"], [8, 8, 8]);

  await page.locator("#cee-sd-save .ui-dialog-close").click();
  await said(page, "Die Änderungen für MINE bleiben im Emulator");
  assert.deepEqual(fake.card.copy["KORG/blechtribe/settings.bin"], [5, 6]);
  await turn(page);
  await cardIs(page, true);
  assert.equal(await page.locator("dialog[open]").count(), 0, "the waiting copy goes in again");
  await said(page, "Im Emulator steckt eine Kopie von MINE");
  await turn(page);
  await page.locator("#cee-sd-save").waitFor();
  await answer(page, "Änderungen verwerfen");
  await cardIs(page, false);
  assert.equal(fake.card.copy, null);
  assert.deepEqual((await inCard(page))["KORG/blechtribe/settings.bin"], [8, 8, 8]);
});

test("what the file manager adds to the copy while the question stands is asked about too, not lost", async t => {
  const { page, fake } = await withEmulator(t, [KORG()]);
  await insertMine(page);
  fake.card.copy["KORG/one.txt"] = [1];
  await turn(page);
  await page.locator("#cee-sd-save").waitFor();
  fake.card.copy["KORG/two.txt"] = [2];
  await answer(page, "Auf MINE speichern");
  await page.locator("#cee-sd-save .ui-dialog-text", { hasText: "Kommt dazu: KORG/one.txt, KORG/two.txt" }).waitFor();
  fake.card.copy["KORG/three.txt"] = [3];
  await answer(page, "Änderungen verwerfen");
  await page.locator("#cee-sd-save .ui-dialog-text", { hasText: "KORG/three.txt" }).waitFor();
  await answer(page, "Auf MINE speichern");
  await said(page, "Die Änderungen sind auf MINE");
  const files = await inCard(page);
  assert.deepEqual(["one", "two", "three"].map(n => files[`KORG/${n}.txt`]), [[1], [2], [3]]);
});

test("changes an earlier run left in the emulator are asked about when the page finds it", async t => {
  const { page, fake } = await withEmulator(t, [KORG()]);
  await insertMine(page);
  fake.card.copy["KORG/new.txt"] = [1];
  fake.card.inserted = false;
  await page.reload();
  await page.locator("#cee-sd-save").waitFor();
  assert.deepEqual(await question(page), ["Kommt dazu: KORG/new.txt"]);
  await answer(page, "Auf MINE speichern");
  await said(page, "Die Änderungen sind auf MINE");
  assert.deepEqual((await inCard(page))["KORG/new.txt"], [1]);
});

test("a card that does not fit stays out, and so does one the person stops", async t => {
  const { page, fake } = await withEmulator(t, [KORG()], { hooks: { cardSize: 65536 } });
  await turn(page);
  await page.locator("#cee-sd-choose").getByRole("button", { name: "MINE" }).click();
  await said(page, "Der Ordner KORG auf MINE ist zu groß für den Emulator");
  await cardIs(page, false);
  assert.deepEqual(fake.seen.sdCalls, []);
  await turn(page);
  await page.locator("#cee-sd-choose .ui-dialog-close").click();
  await cardIs(page, false);
  assert.deepEqual(fake.seen.sdCalls, []);
  await turn(page);
  await page.locator("#cee-sd-choose").getByRole("button", { name: "Karte vom Emulator" }).click();
  await cardIs(page, true);
  assert.deepEqual(fake.seen.sdCalls, ["/sd/insert"]);
});
