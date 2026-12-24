import { test, before, after } from "node:test";
import assert from "node:assert/strict";
import { setUp, go, connectReal } from "./harness.mjs";
import { makeFirmware } from "../helpers.mjs";

let h;
before(async () => { h = await setUp(); h.file("system.vsb", await makeFirmware()); });
after(async () => { await h.tearDown(); });

// A picture made in the page itself: left half black, right half white.
async function dropPicture(page) {
  await page.evaluate(async () => {
    const c = document.createElement("canvas");
    c.width = 256;
    c.height = 128;
    const g = c.getContext("2d");
    g.fillStyle = "#fff";
    g.fillRect(0, 0, 256, 128);
    g.fillStyle = "#000";
    g.fillRect(0, 0, 128, 128);
    const blob = await new Promise(r => c.toBlob(r, "image/png"));
    const dt = new DataTransfer();
    dt.items.add(new File([blob], "half.png", { type: "image/png" }));
    const input = document.getElementById("cee-splash-file");
    input.files = dt.files;
    input.dispatchEvent(new Event("change"));
  });
  await page.locator("#cee-splash-work:not([hidden])").waitFor();
}

test("Startbild: a picture becomes <its name>.bmp, black is drawn, the guide names the menu", async () => {
  const page = await h.page();
  await page.goto(h.url);
  await go(page, "splash");
  assert.equal(await page.locator("#cee-nav-title").textContent(), "StudioSplash ScreenKatalog");
  assert.equal(await page.locator("#cee-splash-page-editor").isHidden(), true, "the editor is a page of its own, not below the gallery");
  await page.click("#cee-splash-make");
  assert.equal(await page.locator("#cee-splash-page-gallery").isHidden(), true);
  assert.equal(await page.locator("#cee-splash-download").isDisabled(), true, "nothing to download before a picture");
  await dropPicture(page);
  const download = page.waitForEvent("download");
  await page.locator("#cee-splash-download").click();
  const file = await download;
  assert.equal(file.suggestedFilename(), "half.bmp", "named after the picture, never splash.bmp, the card's copy of the start image in use");
  assert.equal(await page.locator("#cee-splash-download").textContent(), "half.bmp herunterladen");
  const bytes = await (await file.createReadStream()).toArray().then(parts => Buffer.concat(parts));
  assert.equal(bytes.length, 1086);
  assert.equal(bytes.subarray(0, 2).toString(), "BM");
  assert.match(await page.locator("#app-toasts .cee-toast").last().textContent(), /„half\.bmp“ gespeichert/, "every download says that it happened");
  // top row, bottom-up file: the last row of pixel data; left 64 pixels drawn (bit 1), right 64 empty
  const top = bytes.subarray(62 + 63 * 16, 62 + 64 * 16);
  assert.deepEqual([...top], [...Array(8).fill(0xff), ...Array(8).fill(0)]);
  assert.match(await page.locator("#cee-splash-steps").textContent(), /KORG\/blechtribe\/Media\//, "the file goes to the Media folder");
  assert.match(await page.locator("#cee-splash-steps").textContent(), /Menü -> BLECH -> CUSTOMIZATION -> SPLASH -> SPLASH IMPORT/);
  assert.equal(await page.locator("#cee-splash-write").isEnabled(), true, "and can go straight to the card");
  assert.deepEqual(page.errors, []);
});

test("Startbild: with a BLECHTRIBE on USB the picture goes straight onto its card, without one there is no USB button", async () => {
  const off = await h.page();
  await off.goto(h.url);
  await go(off, "splash");
  await off.click("#cee-splash-make");
  await dropPicture(off);
  assert.equal(await off.locator("#cee-splash-usb").isHidden(), true, "nothing about USB without a device");
  assert.equal(await off.locator("#cee-anim-usb").count(), 1);
  assert.equal(await off.locator("#cee-anim-usb").isHidden(), true);

  const page = await h.page({ device: true });
  await page.goto(`${h.url}?card#device`);
  await page.evaluate(() => window.__ceeStubReady);
  await connectReal(page);
  await go(page, "splash");
  await page.click("#cee-splash-make");
  assert.equal(await page.locator("#cee-splash-usb").isDisabled(), true, "nothing to send before a picture");
  await dropPicture(page);
  assert.equal(await page.locator("#cee-splash-usb").isEnabled(), true);
  await page.click("#cee-splash-usb");
  const toast = page.locator("#app-toasts .cee-toast", { hasText: "ist auf der Karte der Electribe" });
  await toast.waitFor();
  assert.match(await toast.textContent(), /half\.bmp .*Menü -> BLECH -> CUSTOMIZATION -> SPLASH -> SPLASH IMPORT/, "says how it becomes the start image");
  const file = await page.evaluate(() => Array.from(window.__ceeCard.get("Media/half.bmp") ?? []));
  assert.equal(file.length, 1086);
  assert.equal(String.fromCharCode(file[0], file[1]), "BM");
  assert.deepEqual([...await page.evaluate(() => [...window.__ceeCard.keys()])], ["Media/half.bmp"], "nothing else of the card is written, splash.bmp neither");
  assert.deepEqual(page.errors, []);
});

test("Startbild: a stored Image Viewer page from before 1.5 opens the start images, which name the Media folder for the Image Viewer", async () => {
  const page = await h.page();
  await page.goto(h.url);
  await page.evaluate(() => localStorage.setItem("cee.design.page", "pics"));
  await page.reload();
  await go(page, "splash");
  assert.equal(await page.locator("#cee-splash-page-gallery").isVisible(), true);
  assert.equal(await page.locator("#cee-design-panel-pics").count(), 0);
  assert.equal(await page.evaluate(() => localStorage.getItem("cee.design.page")), "images", "the gone page is not kept");
  assert.equal(await page.locator("#cee-splash-steps").isVisible(), false, "the steps start folded");
  await page.locator("#cee-splash-howto > summary").click();
  assert.equal(await page.locator("#cee-splash-steps").isVisible(), true, "a click on the row opens them");
  assert.ok((await page.locator("#cee-splash-howto").boundingBox()).y < (await page.locator("#cee-splash-gallery").boundingBox()).y, "above the gallery");
  assert.match(await page.locator("#cee-splash-steps").textContent(), /Image Viewer \(BLECH -> PLUGINS\) zeigt jede \.bmp in KORG\/blechtribe\/Media\//);
  assert.equal(await page.locator("#cee-splash-section .ui-pill, #cee-splash-section .cee-status, #cee-splash-section .ui-chip").count(), 0, "plain text, no pill or chip");
  assert.deepEqual(page.errors, []);
});

test("Startbild: the gallery has the sixteen pictures of the app as cards with their maker, a card opens its page with <title>.bmp and Bearbeiten, an own picture stays in this browser", async () => {
  const page = await h.page();
  await page.goto(h.url);
  await go(page, "splash");
  const items = page.locator("#cee-splash-gallery > li");
  assert.equal(await items.count(), 16);
  assert.match(await items.first().textContent(), /BLECHTRIBE\s*Standard\s*von Kuhler Buhler/, "the standard picture first, to get it back after SPLASH RESET");
  assert.match(await page.locator("#cee-splash-item-hardtekk").textContent(), /HARDTEKK\s*von Acey/, "a picture from Discord names its maker");
  assert.equal(await items.first().locator("button").count(), 1, "no buttons on a card: the title's button covers it, like a plugin card");
  await items.first().locator(".ui-card-link").click();
  assert.equal(await page.locator("#cee-splash-detail-title").textContent(), "BLECHTRIBE");
  assert.equal(await page.locator("#cee-splash-page-gallery").isHidden(), true);
  const download = page.waitForEvent("download");
  await page.click("#cee-splash-detail-download");
  const file = await download;
  assert.equal(file.suggestedFilename(), "BLECHTRIBE.bmp");
  const bytes = await (await file.createReadStream()).toArray().then(parts => Buffer.concat(parts));
  assert.equal(bytes.length, 1086);
  assert.ok(bytes.subarray(62).some(b => b !== 0) && bytes.subarray(62).some(b => b !== 0xff), "a picture, not an empty card");
  await page.click("#cee-splash-detail-back");
  await items.nth(1).locator(".ui-card-link").click();
  await page.click("#cee-splash-detail-edit");
  await page.locator("#cee-splash-work:not([hidden])").waitFor();
  assert.equal(await page.locator("#cee-splash-page-editor").isVisible(), true);
  await dropPicture(page);
  await page.click("#cee-splash-keep");
  assert.equal(await page.locator("#cee-splash-page-gallery").isVisible(), true, "kept, back in the gallery");
  assert.equal(await items.count(), 17);
  assert.match(await items.last().textContent(), /half\s*Eigenes/);
  await page.reload();
  await go(page, "splash");
  assert.equal(await items.count(), 17, "kept across a reload");
  await items.last().locator(".ui-card-link").click();
  await page.click("#cee-splash-detail-remove");
  assert.equal(await items.count(), 16);
  assert.deepEqual(page.errors, []);
});

test("Startbild: the X on the picture field drops the pending picture and the field takes the next one", async () => {
  const page = await h.page();
  await page.goto(h.url);
  await go(page, "splash");
  await page.click("#cee-splash-make");
  const zone = page.locator(".ui-dropzone:has(#cee-splash-file)");
  const x = page.locator(".cee-dropzone-wrap:has(#cee-splash-file) > .cee-dropzone-clear");
  assert.equal(await zone.locator(".cee-dropzone-clear").count(), 0, "the X is a sibling of the label, not in it");
  assert.equal(await x.isVisible(), false, "no picture, no X");
  await dropPicture(page);
  assert.equal(await x.isVisible(), true);
  assert.equal(await zone.locator(".ui-dropzone-files").textContent(), "half");
  await x.click();
  assert.equal(await x.isVisible(), false);
  assert.equal(await zone.locator(".ui-dropzone-files").textContent(), "");
  assert.equal(await page.locator("#cee-splash-work").isHidden(), true, "the preview goes with the picture");
  assert.equal(await page.locator("#cee-splash-download").isDisabled(), true);
  assert.equal(await page.locator("#cee-splash-file").evaluate(n => n.files.length), 0);
  await dropPicture(page);
  assert.equal(await x.isVisible(), true, "a new picture can come in");
  assert.deepEqual(page.errors, []);
});
