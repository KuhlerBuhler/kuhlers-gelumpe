/**
 * Shared set-up for the browser tests: the static server, a browser, and a
 * scratch directory for generated files. Uses the installed Chrome unless
 * E2E_CHANNEL says otherwise, so no browser download is needed.
 */
import { afterEach } from "node:test";
import { writeFileSync, readFileSync } from "node:fs";
import { join } from "node:path";
import { fileURLToPath } from "node:url";
import { launchBrowser } from "./support/browser.mjs";
import { startServer } from "../../tools/serve.mjs";
import { ACCESSORY_IMAGES } from "../../data/accessories.mjs";
import { tempDir } from "../support/lifetime.mjs";

const SUPPORT = fileURLToPath(new URL("./support/", import.meta.url));

const PIXEL = Buffer.from("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAAAAAA6fptVAAAACklEQVR4nGNoAAAAggCBd81ytgAAAABJRU5ErkJggg==", "base64");

// A page left open keeps its timers running (the device page reads the LEDs four times a second), so the pages of
// earlier tests slow the later ones down. No test hands a page on to the next one.
const open = new Set();
afterEach(async () => {
  const contexts = [...open];
  open.clear();
  await Promise.all(contexts.map(async c => {
    // A route handler still at work when its page closes rejects, and node --test counts that against the whole file.
    await c.unrouteAll({ behavior: "ignoreErrors" }).catch(() => {});
    await c.close().catch(() => {});
  }));
});

/**
 * @param {(dir: string) => Array<[string, string]>} [routes] more served paths, built from the scratch directory
 * @param {{realDevices?: boolean, emu?: {port: number, token: string}, publicOrigin?: string | true}} [options]
 *   `realDevices`: the page knows the measured builds by their signatures, for a test against the emulator running the user's own firmware.
 *   `emu` and `publicOrigin` put the page behind a reverse proxy: `true` for the origin the page is then served at
 */
export async function setUp(routes = () => [], { realDevices = false, emu = null, publicOrigin = "" } = {}) {
  const dir = tempDir("cee-e2e-");
  const extra = [
    ["/test-support/files/", `${dir}/`],
    ["/test-support/", SUPPORT],
    ...(realDevices ? [] : [["/data/devices.mjs", join(SUPPORT, "devices.mjs")]]),
    ...routes(dir),
  ];
  // The test files run side by side, so a port picked at random can already be taken.
  let port;
  let server;
  for (let attempt = 0; !server; attempt++) {
    port = 19000 + Math.floor(Math.random() * 20000);
    const origin = publicOrigin === true ? `http://127.0.0.1:${port}` : publicOrigin;
    try { server = await startServer(port, { extra, emu, publicOrigin: origin }); } catch (error) { if (attempt >= 20 || error.code !== "EADDRINUSE") throw error; }
  }
  let browser;
  try {
    browser = await launchBrowser();
  } catch (error) {
    server.close();
    throw error;
  }
  return {
    url: `http://127.0.0.1:${port}/`,
    browser,
    dir,
    file(name, bytes) {
      const path = join(dir, name);
      writeFileSync(path, bytes);
      return path;
    },
    /** `autoConnect`: the page connects to a plugged-in Electribe by itself; off here, the tests turn the switch "Echtes Gerät" on. */
    async page({ device = false, autoConnect = false } = {}) {
      const context = await browser.newContext({ acceptDownloads: true, locale: "de-DE" });
      open.add(context);
      if (!autoConnect) await context.addInitScript(() => {
        try {
          const saved = JSON.parse(localStorage.getItem("cee.settings") ?? "{}") ?? {};
          if (!("autoConnect" in saved)) localStorage.setItem("cee.settings", JSON.stringify({ ...saved, autoConnect: false }));
        } catch { /* blocked storage: the default holds */ }
      });
      // Chrome has a save dialog the tests cannot answer: the pages take the download, a test that wants the dialog stubs it.
      await context.addInitScript(() => { delete window.showSaveFilePicker; });
      context.setDefaultTimeout(20_000);
      // The changelog page asks GitHub for the releases; tests never reach the network and see none.
      await context.route("https://api.github.com/**", route => route.fulfill({ status: 200, contentType: "application/json", body: "[]" }));
      // The page Zubehör shows the shop's product pictures; tests get one grey pixel for each.
      await context.route(`${ACCESSORY_IMAGES}**`, route => route.fulfill({ status: 200, contentType: "image/png", headers: { "access-control-allow-origin": "*" }, body: PIXEL }));
      const page = await context.newPage();
      if (device) await page.addInitScript(() => { window.__ceeStubReady = import("/test-support/install.mjs"); });
      const errors = [];
      page.on("pageerror", e => errors.push(e.message));
      page.on("console", m => { if (m.type() === "error") errors.push(m.text()); });
      page.errors = errors;
      return page;
    },
    async download(page, click) {
      const [download] = await Promise.all([page.waitForEvent("download"), click()]);
      return new Uint8Array(readFileSync(await download.path()));
    },
    async tearDown() {
      await browser.close();
      server.close();
    },
  };
}

/** Select a preset after its record has arrived from the connected session. */
export async function pickPreset(page, slot, prefix = "cee") {
  const id = `${prefix}-fx-slot`;
  const name = (await page.locator(`#${id} option[value='${slot}']`).textContent()).replace(/^\d+\s+/, "");
  if (await page.locator(`#${id}`).inputValue() !== String(slot)) await page.selectOption(`#${id}`, String(slot));
  await page.waitForFunction(({ prefix, name }) =>
    document.querySelector(`#${prefix}-fx-editor input[type=text]`)?.value === name,
  { prefix, name });
}

/** Open the settings menu of the emulator in the navbar, unless it is open already. */
export async function sdMenu(page) {
  if (await page.locator("#cee-sd-menu").isHidden()) await page.click("#cee-sd-menu-button");
}

/** Choose the emulated device, "e2" or "esx", in the settings menu, and shut the menu again. */
export async function pickModel(page, id) {
  await sdMenu(page);
  await page.click(`#cee-emu-model-${id}`);
  await page.keyboard.press("Escape");
}

/** Click "Echtes Gerät" in the settings menu, and shut the menu again. */
export async function flipMode(page) {
  await sdMenu(page);
  await page.locator("#cee-mode-switch").click({ force: true });
  await page.locator("#cee-mode-switch").press("Escape");
}

/** Pages without an entry of their own in the sidebar, and the clicks that lead to them. */
const WAYS = {
  console: ["#cee-tab-emu", "#cee-emu-page-console"],
  changelog: ["#cee-tab-patcher", "#cee-patcher-page-changelog"],
  settings: ["#cee-account-button", "#cee-account-menu-settings"],
  "own-plugins": ["#cee-tab-scripts", "#cee-scripts-page-catalog", "#cee-plugins-mine"],
  "plugin-docs": ["#cee-tab-scripts", "#cee-scripts-page-docs"],
  splash: ["#cee-tab-baukasten", "#cee-baukasten-page-splash"],
  anim: ["#cee-tab-baukasten", "#cee-baukasten-page-anim"],
  "own-ifx": ["#cee-tab-baukasten", "#cee-studio-card-ifx .ui-card-link"],
  "own-mfx": ["#cee-tab-baukasten", "#cee-studio-card-mfx .ui-card-link"],
  "own-mod": ["#cee-tab-baukasten", "#cee-studio-card-mod .ui-card-link"],
  "ifx-presets": ["#cee-tab-baukasten", "#cee-studio-card-ifx .ui-card-link", "#cee-bk-from-presets"],
  "mfx-presets": ["#cee-tab-baukasten", "#cee-studio-card-mfx .ui-card-link", "#cee-bk-from-presets"],
  "mod-presets": ["#cee-tab-baukasten", "#cee-studio-card-mod .ui-card-link", "#cee-bk-from-presets"],
};

/** Open a page the way a person does: the sidebar entry, or the switch "Echtes Gerät" in the settings menu. */
export async function go(page, id) {
  if (WAYS[id]) {
    for (const step of WAYS[id]) await page.click(step);
    if (id === "splash" || id === "anim") await page.locator(`#cee-area-${id}`).waitFor();   // these change the address, the page follows
    return;
  }
  if (id !== "device") {
    if (id === "emu" && await page.locator("#cee-mode").isVisible()) {
      if (await page.locator("#cee-mode-switch").isChecked()) await flipMode(page);
      return;
    }
    // Presets and Modulationen have no sidebar entry any more, only their address
    if (["fx", "mod"].includes(id)) await page.evaluate(tab => { location.hash = tab; }, id);
    else await page.click(`#cee-tab-${id}`);
    return;
  }
  if (!(await page.locator("#cee-mode").isVisible())) await page.click("#cee-tab-emu");
  // On, the switch connects; a connect that fails turns it off again at once, so it is clicked, not checked.
  if (!(await page.locator("#cee-mode-switch").isChecked())) await flipMode(page);
}

/** Turn on "Echtes Gerät" as a person does: the app connects to the Electribe; resolves once the device page shows the connection. */
export async function connectReal(page) {
  await go(page, "device");
  await page.locator("#cee-usb[data-state=connected]").waitFor({ state: "attached" });
}

/** Turn "Echtes Gerät" off: the connection ends and the emulator page opens. */
export async function disconnectReal(page) {
  await flipMode(page);
  await page.locator("#cee-usb[data-state=connected]").waitFor({ state: "detached" });
}
