/** The Patcher page: the user's own SYSTEM.VSB, BLECH patched on in the browser, checked in the emulator, then offered for download. Logic: src/patcher.mjs. The ESX-1's way: patcher-esx.mjs. */
import { e2Outline } from "./e2-art.mjs";
import { esxOutline } from "./esx-art.mjs";
import { esxPatcher } from "./patcher-esx.mjs";
import { mark, choiceGroup, choiceCard, choiceItem, markChoices, cardText } from "./patcher-cards.mjs";
import { el, fileAccept } from "./fields.mjs";
import { stateText } from "./state.mjs";
import { icon } from "./icons.mjs";
import { toastFor } from "./toast.mjs";
import { dropzoneClear } from "./dropzone-clear.mjs";
import { saveFile } from "./save-file.mjs";
import { sendButton } from "./nearby.mjs";
import { saveAs, saveWay, findCards, saveToCard, sameCards } from "./save-target.mjs";
import { addPhoneCard, onPhone } from "./phone-card.mjs";
import { beginTransfer } from "./analytics-transfer.mjs";
import { track } from "./analytics.mjs";
import { applyPatches } from "../../src/patch.mjs";
import { readAnyPatch, applyAnyPatch, itemsOf, isForeign } from "../../src/anypatch.mjs";
import { VERSION } from "../../data/app-version.mjs";
import { storeUpdateFile, storeBootFile, listBootFiles, deleteBootFile, bootFileName } from "../../src/usb-update.mjs";
import { buildOf, hardwareOf } from "../../src/firmware.mjs";
import { t, tNodes } from "./i18n.mjs";
import { number, text as messageText } from "../../src/text.mjs";
import { isZip, unzipEntry } from "../../src/zip.mjs";
import { wayOf, classify, convertStock, KORG_DOWNLOADS, withHead, headFor, folderOf, choosesDevice, hardwareOfFlow, sampleFolder, loadBlechSet, itemsFor, checkName, checkDetail, checkProgress, clock, newFlow, step, allowed, verifiedReport, VERIFIED_URL, BLECH_FOLDER, VSB_SIZE, STOCK_SHA256, HACKTRIBE_PATCH_URL, HACKTRIBE_PATCH_RAW, BLECH_SET_URL, BLECH_SYNTH_SET_URL, USB_NAME_URLS, LANG_DE_URLS, optionFor, patchLabel, runsHacktribe, runningFolder, goalsFor, goalMismatch, korgBlueForSampler } from "../../src/patcher.mjs";
import { testFailure } from "../../data/rescue.mjs";
import { RESCUE_EVENT } from "./rescue.mjs";
/** An error of this page opens Blechy at its topic (data/rescue.mjs). */
const toast = toastFor("h:install");

const STYLE = new URL("./patcher.css", import.meta.url).href;

/** Where the update test put the file, in the words of the device. */
const hintFor = folder => t("patcher.hint", { folder });


const tick = () => new Promise(r => setTimeout(r, 0));

/** What the verdict line says for a file that cannot be patched or is ready. */
/** What the dropped file was taken for, after its name in the field. */
const FOUND = { hacktribe: "patcher.found.hacktribe", stock: "patcher.found.stock", synth: "patcher.found.synth" };

function verdict(flow, items, waiting = false) {
  const { input } = flow;
  if (!input) return null;
  const v = verdictText(input, items, waiting);
  // every "not this file" names the file by its checksum, so a screenshot tells support what was dropped
  return v && input.sha256 ? { ...v, text: t("patcher.verdict.sha", { text: v.text, sha: input.sha256.slice(0, 8) }) } : v;
}

function verdictText(input, items, waiting) {
  const size = number(input.size);
  switch (input.kind) {
    // A file the page takes says nothing: the user knows what was dropped, the button and the route say what comes next.
    case "hacktribe":
    case "synth":
    case "stock": return null;
    case "blech":
    case "partial": return { tone: "warn", word: t("patcher.verdict.blech"), text: t(input.onHacktribe ? "patcher.verdict.blech.hacktribe" : waiting ? "patcher.verdict.blech.licence" : "patcher.verdict.blech.text") };
    case "wrong-size": return { tone: "error", word: t("patcher.verdict.size"), text: t("patcher.verdict.size.text", { size, expected: number(VSB_SIZE) }) };
    default: return { tone: "error", word: t("patcher.verdict.unknown"), text: t("patcher.verdict.unknown.text", { reason: input.reasons[0] ?? t("patcher.verdict.unknown.reason") }) };
  }
}

/** `onTest(failure)` hears the last test as testFailure (data/rescue.mjs) gives it: null when it passed, for the Rettung page. */
/** The toast key for a USB action without a MIDI session: the cable can be in while the app is not connected. */
/** An Electribe on the cable without a session; also one that stopped answering, a click tries it again. */
const listed = state => state === "present" || state === "silent";

export function notConnectedKey(state) {
  return listed(state) ? "patcher.usb.notSession" : "patcher.usb.notConnected";
}

export function patcherPage(root, { emulator, show = () => {}, session = () => null, usbState = () => "unknown", connect = async () => {}, onTarget = () => {}, onTest = () => {} }) {
  if (!document.querySelector("link[data-cee-patcher]")) {
    const css = el("link", { rel: "stylesheet", href: STYLE });
    css.setAttribute("data-cee-patcher", "");
    document.head.append(css);
  }

  let flow = newFlow();
  let original = null;          // the file as the user dropped it: what the trial runs, before the update
  let input = null;             // the bytes the patches go on: the dropped file, or Korg's original turned into Hacktribe's
  let stockFile = null;         // Korg's original as dropped, and what classify made of it, to go back to on the other route
  let passed = null;            // the patched copy that passed the check
  let bootBusy = false;         // a write, delete or list of the boot menu's firmware files is under way
  let failure = null;           // what the last run that did not pass is about (testFailure), for Blechy
  // An error of the patcher leads to the Rettung page by name, at the node of what failed (FLOW in data/rescue.mjs).
  const testHelp = () => (failure ? (failure.group ? `test:${failure.group}` : "test") : null);
  const toRescue = help => ({ helpLabel: t("patcher.toRescue"), ...(help ? { help } : {}) });
  let blech = null;             // the BLECH set (data/patches/blech.json) with its patches parsed, once loaded
  let ownPatch = null;          // a patch the user brought instead of the set of this version (readAnyPatch): { kind, bytes, label, ... }
  let source = "original";      // step 1: Korg's firmware loaded for the user, or "own" file
  let patchSource = "latest";   // step 2: the set of this version, or "own" patch file
  let taking = 0;               // files being read and classified: Weiter must not load Korg's over the one that is on its way
  let downloadStarted = false;  // the browser started Korg's zip: the field for it opens
  let usbNames = null;          // the variants of the optional patch usb-name, once loaded
  let langDes = null;           // the variants of the optional patch lang-de, once loaded
  let hint = null;
  let pending = null;          // a changed or patched file of Korg's, waiting for the licence so Korg's original can take its place: { bytes }
  let taken = null;             // what classify made of the file taken last, to take it anew when the goal changes

  const fileInput = el("input", { type: "file", className: "ui-dropzone-input", id: "cee-patch-file", accept: fileAccept(".VSB,.vsb") });
  const fileInfo = el("span", { className: "ui-dropzone-files", id: "cee-patch-file-info" });
  let fileName = "";            // the name of the file the page holds, said in the field
  const dropHint = el("span", { className: "ui-dropzone-hint" });
  const drop = el("label", { className: "ui-dropzone" }, [
    fileInput,
    el("span", { className: "ui-dropzone-title" }, [el("span", { className: "ui-dropzone-drag", textContent: t("patcher.drop.drag") }), t("common.pick")]),
    dropHint,
    fileInfo,
  ]);

  // Korg's System Updater holds the SYSTEM.VSB. The card only shows which file comes, it is no control: the licence box
  // below and Weiter load it. The app loads the zip itself (korg_firmware); the browser has Korg's zip downloaded and
  // the user drops it into the field. Korg's page with its agreement is the link in the licence box.
  const native = () => globalThis.__TAURI__?.core?.invoke;
  const licence = el("input", { type: "checkbox", id: "cee-patch-korg-licence" });
  // The "Original Firmware" card of step 1 carries the Electribe whose file Weiter loads and says how that file comes.
  let originalOutline = e2Outline(t("patcher.device.red"));
  const originalNote = el("span", { id: "cee-patch-source-original-note" });
  function renderKorg() {
    originalNote.textContent = t(!licence.checked && !acceptsLicence() ? "patcher.korg.needLicence" : native() ? "patcher.korg.native" : "patcher.korg.zip");
    const next = e2Outline(t(`patcher.device.${korgDevice()}`));
    originalOutline.replaceWith(next);
    originalOutline = next;
    const card = document.getElementById("cee-patch-source-original");
    if (card) card.dataset.device = korgDevice();
  }
  licence.addEventListener("change", () => render());
  licence.addEventListener("change", () => {
    if (!licence.checked || !pending || !native()) return;
    const waiting = pending;
    pending = null;
    take(waiting.bytes);
  });
  // Opt-in, under Korg's licence: hacktribe-2.patch straight from Hacktribe's repository, ticked when the wizard's target
  // needs Hacktribe (docs/ideen/86-patcher-startseite.md). convertStock still checks the result against Hacktribe's hash.
  const fetchHt = el("input", { type: "checkbox", id: "cee-patch-hacktribe-fetch" });
  const fetchHtBox = el("label", { className: "cee-check", id: "cee-patch-hacktribe-fetch-box", hidden: true }, [fetchHt, el("span", {}, tNodes("patcher.korg.hacktribe", { file: el("code", { textContent: "hacktribe-2.patch" }) }))]);
  const korgLead = el("p", { className: "cee-patch-lead", id: "cee-patch-korg-lead" });
  // Why Weiter waits on the first step: neither the licence for Korg's file nor a file of the user's own.
  const korgHint = el("p", { className: "muted", id: "cee-patch-korg-hint", textContent: t("patcher.korg.nextHint"), hidden: true });
  // With "Eigene Firmware" and no file yet: what Weiter waits for.
  const ownHint = el("p", { className: "muted", id: "cee-patch-own-hint", textContent: t("patcher.source.ownHint"), hidden: true });
  // A file that does not fit the goal the wizard named: Weiter waits, the toast said why when it came in.
  const goalHint = el("p", { className: "muted", id: "cee-patch-goal-hint", textContent: t("patcher.goal.hint"), hidden: true });
  const licenceLink = id => el("a", { className: "cee-text-link", id, href: KORG_DOWNLOADS.red.page, target: window.__GELUMPE_APP ? "_self" : "_blank", rel: "noopener noreferrer", textContent: t("patcher.korg.licence.link") });
  // Korg's file is loaded for the user on Weiter, which is the acceptance: the sentence says so; the box is for a file that needs Korg's own
  const licenceNote = el("p", { className: "muted", id: "cee-patch-korg-licence-note" }, tNodes("patcher.korg.licence.weiter", { link: licenceLink("cee-patch-korg-licence-note-link") }));
  const licenceBox = el("label", { className: "cee-check", id: "cee-patch-korg-licence-box" }, [licence, el("span", {}, tNodes("patcher.korg.licence", { link: licenceLink("cee-patch-korg-licence-link") }))]);
  const korg = el("div", { className: "cee-patch-korg", id: "cee-patch-korg" }, [
    korgLead,
    licenceNote,
    licenceBox,
    korgHint,
  ]);
  const usbNote = el("p", { className: "muted", id: "cee-patch-usb-note", role: "status", hidden: true });
  const usbPut = el("button", { type: "button", className: "btn cee-primary", id: "cee-patch-usb-put", textContent: t("patcher.usb.put"), hidden: true });
  const way = el("ol", { className: "cee-patch-way", id: "cee-patch-way" });
  way.setAttribute("aria-label", t("patcher.way"));
  // What the dropped file is not, said in the toast; the box only keeps it for screen readers and tests.
  const verdictBox = el("div", { className: "cee-patch-verdict ui-sr-only", id: "cee-patch-verdict", role: "status" });
  let toldVerdict = "";
  let closeVerdict = () => {};
  const synthSet = el("p", { className: "muted", id: "cee-patch-synth-set", hidden: true });
  // Hacktribe is the Sampler's code: it is made from Korg's red file (or brought as a Hacktribe file), never from the blue one.
  const blueHacktribe = el("p", { className: "muted", id: "cee-patch-blue-hacktribe", hidden: true },
    t("patcher.blueHacktribe"));
  // A copy with Hacktribe runs on the red and the blue: the user says which, the cable says it too when one is connected.
  // the Electribes as on the Korg cards of step 1: drawn in lines in the colour of the case
  const deviceInputs = [["red", t("patcher.device.red")], ["blue", t("patcher.device.blue")]].map(([value, name]) => {
    const radio = el("input", { type: "radio", name: "cee-patch-device", value, className: "ui-sr-only" });
    radio.addEventListener("change", () => { if (radio.checked) chooseDevice(value); });
    const card = el("label", { className: "ui-card ui-card--media ui-card--selected" }, [
      radio, e2Outline(name), el("span", { className: "ui-card-body" }, [el("strong", { className: "ui-card-title", textContent: name })]), mark(),
    ]);
    card.dataset.media = "side";
    card.dataset.device = value;
    return { value, radio, label: el("li", {}, [card]) };
  });
  const deviceGroup = el("ul", { className: "ui-card-grid", id: "cee-patch-device" }, deviceInputs.map(d => d.label));
  deviceGroup.setAttribute("role", "radiogroup");
  deviceGroup.setAttribute("aria-label", t("patcher.device.label"));
  const deviceNote = el("p", { className: "muted", id: "cee-patch-device-note" });
  const deviceBox = el("section", { className: "cee-patch-choice", id: "cee-patch-device-box", hidden: true }, [
    el("p", { className: "cee-patch-lead", textContent: t("patcher.device.lead") }), deviceGroup, deviceNote,
  ]);
  let cable = null;             // "red" or "blue": what the Electribe connected over USB said it is, null when none is or it cannot tell
  // Step 2 chooses what goes on the file: BLECHTRIBE of this version or any own .patch file, and on Korg's original Hacktribe as well.
  // The version of the BLECH set this app carries is the app's own (tools/set-version.mjs), a beta's included.
  const release = VERSION;
  const blechInput = el("input", { type: "file", className: "ui-dropzone-input", id: "cee-patch-blech-file", disabled: true });
  const blechInfo = el("span", { className: "ui-dropzone-files", id: "cee-patch-blech-info" });
  const blechDrop = el("label", { className: "ui-dropzone", id: "cee-patch-blech-drop" }, [
    blechInput,
    el("span", { className: "ui-dropzone-title" }, [el("span", { className: "ui-dropzone-drag", textContent: t("patcher.blech.drag") }), t("common.pick")]),
    el("span", { className: "ui-dropzone-hint", textContent: t("patcher.blech.hint") }),
    blechInfo,
  ]);
  // Optional, off by default: the computer sees the Electribe as "Electribe 3" (docs/ideen/69-geraetename.md).
  const usbName = el("input", { type: "checkbox", id: "cee-patch-usb-name" });
  usbName.addEventListener("change", () => { passed = null; dispatch({ type: "options" }); });
  const usbNameNote = el("p", { className: "muted", id: "cee-patch-usb-name-note", textContent: t("patcher.usbName.note") });
  // The language of the device menus (docs/firmware-sprache.md): English as Korg ships it, or German with the patch lang-de.
  // A choice of two, not a box to tick, so English is a choice the user sees and keeps.
  const LANGS = [["en", "patcher.lang.en", "patcher.lang.en.note"], ["de", "patcher.lang.de", "patcher.lang.de.note"]];
  const langInputs = LANGS.map(([value, text, sub]) => {
    const radio = el("input", { type: "radio", name: "cee-patch-lang", id: `cee-patch-lang-${value}`, value, checked: value === "en", className: "ui-sr-only" });
    radio.addEventListener("change", () => { if (radio.checked) { passed = null; dispatch({ type: "options" }); } });
    const li = el("li", {}, [el("label", { className: "ui-card ui-card--selected" }, [radio, el("strong", { className: "ui-card-title", textContent: t(text) }), el("span", { textContent: t(sub) }), mark()])]);
    li.setAttribute("role", "none");
    return { value, radio, label: li };
  });
  const [langEn, langDe] = langInputs.map(input => input.radio);
  const langGroup = el("ul", { className: "ui-card-grid", id: "cee-patch-lang" }, langInputs.map(input => input.label));
  langGroup.setAttribute("role", "radiogroup");
  langGroup.setAttribute("aria-label", t("patcher.lang.title"));
  const langNote = el("p", { className: "muted", id: "cee-patch-lang-note", textContent: t("patcher.lang.note") });
  const langBox = el("div", { className: "cee-patch-lang-box", id: "cee-patch-lang-box" }, [
    el("p", { className: "cee-patch-lang-title", textContent: t("patcher.lang.title") }), langGroup, langNote,
  ]);
  const blechBox = el("section", { className: "cee-patch-choice", id: "cee-patch-blech" }, [
    blechDrop,
    el("label", { className: "cee-check", id: "cee-patch-usb-name-box" }, [usbName, el("span", { textContent: t("patcher.usbName") })]),
    usbNameNote,
    langBox,
  ]);
  const withHacktribe = el("input", { type: "checkbox", id: "cee-patch-hacktribe-use" });
  withHacktribe.addEventListener("change", () => chooseRoute(withHacktribe.checked ? "hacktribe" : "direct"));
  const routePick = el("label", { className: "cee-check", id: "cee-patch-route-pick" }, [withHacktribe, el("span", { textContent: t("patcher.route.hacktribe") })]);
  const routeNote = el("p", { className: "muted", id: "cee-patch-route-note", textContent: t("patcher.route.note") });
  const routeBox = el("section", { className: "cee-patch-choice", id: "cee-patch-route", hidden: true }, [routePick, routeNote]);
  const patchInput = el("input", { type: "file", className: "ui-dropzone-input", id: "cee-patch-hacktribe-file" });
  const patchInfo = el("span", { className: "ui-dropzone-files", id: "cee-patch-hacktribe-info" });
  const patchDrop = el("label", { className: "ui-dropzone" }, [
    patchInput,
    el("span", { className: "ui-dropzone-title" }, [el("span", { className: "ui-dropzone-drag", textContent: t("patcher.hacktribe.drag") }), t("common.pick")]),
    el("span", { className: "ui-dropzone-hint", textContent: t("patcher.hacktribe.hint") }),
    patchInfo,
  ]);
  let patchName = "";           // the hacktribe-2.patch the original was turned into Hacktribe with, said in its field
  const patchBox = el("div", { className: "cee-patch-needs", id: "cee-patch-needs" }, [
    el("p", {}, tNodes("patcher.hacktribe.needs", { link: el("a", { className: "cee-text-link", id: "cee-patch-hacktribe-link", href: HACKTRIBE_PATCH_URL, target: "_blank", rel: "noopener noreferrer", textContent: "hacktribe-2.patch" }) })),
    patchDrop,
  ]);
  routeBox.append(patchBox);
  const run = el("button", { type: "button", className: "btn cee-primary", id: "cee-patch-run", textContent: t("patcher.run"), hidden: true });
  // How much of the emulator test runs: none (with consent), the quick one of today, or the full run that once took 90 minutes.
  const TESTS = [
    ["none", "patcher.test.none", "patcher.test.none.note"],
    ["quick", "patcher.test.quick", "patcher.test.quick.note"],
    ["full", "patcher.test.full", "patcher.test.full.note"],
  ];
  let testChoice = "quick";
  // the same cards as every choice of the patcher: the chosen one framed in the accent with a tick on its corner
  const testInputs = TESTS.map(([value, text, sub]) => {
    const radio = el("input", { type: "radio", name: "cee-patch-test", value, checked: value === testChoice, className: "ui-sr-only" });
    radio.addEventListener("change", () => { if (radio.checked) { testChoice = value; render(); } });
    return { value, radio, label: choiceItem([el("label", { className: "ui-card ui-card--selected" }, [radio, el("strong", { className: "ui-card-title", textContent: t(text) }), el("span", { textContent: t(sub) }), mark()])]) };
  });
  const testGroup = el("ul", { className: "ui-card-grid", id: "cee-patch-test" }, testInputs.map(input => input.label));
  testGroup.setAttribute("role", "radiogroup");
  testGroup.setAttribute("aria-label", t("patcher.test.title"));
  const consent = el("input", { type: "checkbox", id: "cee-patch-consent" });
  consent.addEventListener("change", () => render());
  const consentBox = el("label", { className: "cee-check", id: "cee-patch-consent-box", hidden: true }, [consent,
    el("span", { textContent: t("patcher.consent") })]);
  const testBox = el("div", { className: "cee-patch-test-box", id: "cee-patch-test-box" }, [el("h2", { className: "cee-subtitle", textContent: t("patcher.test.title") }), testGroup, consentBox]);
  // Hacktribe takes the samples away (docs/messungen/2026-11-06-hacktribe-samples.md): the way on waits for the box.
  const htAck = el("input", { type: "checkbox", id: "cee-patch-ht-ack" });
  htAck.addEventListener("change", () => render());
  const htWarn = el("section", { className: "cee-patch-warn", id: "cee-patch-ht-warn", hidden: true }, [
    el("h2", { className: "cee-subtitle cee-patch-warn-title", textContent: t("patcher.htWarn.title") }),
    el("p", { textContent: t("patcher.htWarn.slots") }),
    el("p", { textContent: t("patcher.htWarn.backup") }),
    el("p", {}, tNodes("patcher.htWarn.done", { rescue: el("a", { className: "cee-text-link", id: "cee-patch-ht-rescue", href: "#rescue", textContent: t("nav.rescue") }) })),
    el("label", { className: "cee-check", id: "cee-patch-ht-ack-box" }, [htAck, el("span", { textContent: t("patcher.htWarn.ack") })]),
  ]);
  const htWizWarn = el("p", { className: "cee-patch-warn-line", id: "cee-patch-wiz-ht-warn", textContent: t("patcher.htWarn.wiz"), hidden: true });
  /** A copy with Hacktribe goes onto an Electribe that does not run it yet: Korg's original or BLECH, or a dropped Hacktribe file the wizard did not name. */
  const installsHt = () => {
    if (flow.origin === "stock") return flow.route === "hacktribe" && !hasHt();
    return flow.origin === "hacktribe" && !hasHt();
  };
  const htReady = () => !installsHt() || htAck.checked;
  const planList = el("ul", { className: "cee-patch-plan", id: "cee-patch-plan" });
  const plan = el("div", { className: "cee-patch-plan-box" }, [
    el("p", { className: "cee-patch-lead", textContent: t("patcher.plan") }),
    planList,
  ]);
  const bar = el("div", { className: "ui-progress cee-patch-bar", id: "cee-patch-bar", hidden: true });
  const groupList = el("ul", { className: "cee-patch-groups", id: "cee-patch-groups", hidden: true });
  let checkRun = 0;             // counts the checks, so that a cancel ends only its own
  const cancel = el("button", { type: "button", className: "btn", id: "cee-patch-cancel", textContent: t("common.cancel"), hidden: true });
  cancel.addEventListener("click", async () => {
    cancel.disabled = true;
    const mine = checkRun;
    // again until the check is over: the first one may come before the service has the files
    while (flow.phase === "checking" && checkRun === mine) {
      await emulator.cancelCheck().catch(() => {});
      await new Promise(r => setTimeout(r, 1000));
    }
  });
  const checkList = el("ul", { className: "ui-list", id: "cee-patch-checks" });
  // a red test keeps its way to the Blechy page after the toast is gone
  const failRescue = el("a", { className: "cee-text-link", id: "cee-patch-fail-rescue", href: "#rescue", textContent: t("nav.rescue") });
  failRescue.addEventListener("click", () => window.dispatchEvent(new CustomEvent(RESCUE_EVENT, { detail: { message: failureLine(flow.report), to: testHelp() } })));
  const failHelp = el("p", { id: "cee-patch-fail-help", hidden: true }, tNodes("patcher.failed.rescue", { rescue: failRescue }));
  const checksBox = el("details", { className: "ui-details", id: "cee-patch-details", hidden: true }, [el("summary", { id: "cee-patch-details-title" }), el("div", { className: "ui-details-body" }, [checkList])]);
  const note = el("p", { className: "muted", id: "cee-patch-note", role: "status", hidden: true });
  // The main action of step 4 on its own row and large: it downloads the file, "save" alone made people look for something else.
  const download = el("button", { type: "button", className: "btn lg cee-primary cee-patch-download", id: "cee-patch-download", textContent: t("patcher.download"), disabled: true });
  // Step 4 names where the file goes before anything is saved: big, so it can be read off while copying.
  const targetPath = el("p", { className: "cee-patch-path", id: "cee-patch-path" });
  // Before the copy goes onto the device: what to do when it does not start (in step 1 only a file is loaded, nothing can break).
  const untested = el("span", { id: "cee-patch-untested", hidden: true, textContent: t("patcher.untested") });
  const after = el("p", { className: "cee-note", id: "cee-patch-after" }, [
    untested,
    ...tNodes("patcher.after", { rescue: el("a", { className: "cee-text-link", id: "cee-patch-rescue", href: "#rescue", textContent: t("nav.rescue") }) }),
  ]);
  const targetLead = el("p", { className: "cee-patch-lead", id: "cee-patch-target-lead" });
  const targetNot = el("p", { className: "muted", id: "cee-patch-target-not", textContent: t("patcher.target.not") });
  const originalHead = el("p", { className: "muted", id: "cee-patch-original-head", textContent: t("patcher.original.head"), hidden: true });
  const target = el("div", { className: "cee-patch-target", id: "cee-patch-target" }, [targetLead, targetPath, targetNot, originalHead, after]);
  const afraid = el("button", { type: "button", className: "btn", id: "cee-patch-afraid", textContent: t("patcher.afraid"), disabled: true });
  // In the app: the Electribe card it finds mounted, with the full place of the file; the save dialog stays beside it.
  const cardLead = el("p", { id: "cee-patch-sd-lead" });
  const cardPick = el("ul", { className: "ui-card-grid", id: "cee-patch-sd-pick", role: "radiogroup", hidden: true });
  cardPick.setAttribute("aria-labelledby", "cee-patch-sd-lead");
  const cardPath = el("p", { className: "cee-patch-path", id: "cee-patch-sd-path", hidden: true });
  const cardOver = el("p", { className: "muted", id: "cee-patch-sd-over", textContent: t("patcher.card.overwrite"), hidden: true });
  const cardSystem = el("p", { className: "muted", id: "cee-patch-sd-system", textContent: t("patcher.card.system"), hidden: true });
  const cardBox = el("div", { className: "cee-patch-sd", id: "cee-patch-sd", hidden: true }, [cardLead, cardPick, cardPath, cardOver, cardSystem]);
  const cardSave = el("button", { type: "button", className: "btn lg cee-primary cee-patch-download", id: "cee-patch-sd-save", textContent: t("patcher.card.save"), hidden: true });
  // a phone finds a card only after its folder was opened once
  const cardAdd = el("button", { type: "button", className: "btn lg", id: "cee-patch-sd-add", textContent: t("card.phone.pick"), hidden: true });
  const saveNote = el("p", { className: "muted", id: "cee-patch-save-note", role: "status", hidden: true });
  const send = sendButton("cee-patch-send", () => ({ bytes: passed, name: "SYSTEM.VSB" }));
  const result = el("div", { className: "actions cee-patch-result", id: "cee-patch-result", hidden: true }, [cardSave, cardAdd, download, usbPut, send, afraid]);
  const done = el("section", { className: "ui-card ui-card--static", id: "cee-patch-done", hidden: true });
  // A second firmware for the boot menu (MENU held at power-on): the checked copy goes beside SYSTEM.VSB under a name of its own, nothing
  // is flashed; the list shows what the card holds there and deletes what is not SYSTEM.VSB.
  const bootName = el("input", { className: "input", id: "cee-patch-boot-name", type: "text", maxLength: 16, spellcheck: false, autocomplete: "off", placeholder: t("patcher.boot.placeholder") });
  bootName.setAttribute("aria-describedby", "cee-patch-boot-rule");
  const bootPut = el("button", { type: "button", className: "btn", id: "cee-patch-boot-put", textContent: t("patcher.boot.put") });
  const bootLoad = el("button", { type: "button", className: "btn", id: "cee-patch-boot-load", textContent: t("patcher.boot.load") });
  const bootNote = el("p", { className: "muted", id: "cee-patch-boot-note", role: "status", hidden: true });
  const bootList = el("ul", { className: "ui-list", id: "cee-patch-boot-list", hidden: true });
  const bootBox = el("section", { className: "ui-card ui-card--static", id: "cee-patch-boot", hidden: true }, [
    el("h2", { className: "ui-card-title", textContent: t("patcher.boot.title") }),
    el("p", { className: "cee-patch-lead", textContent: t("patcher.boot.lead") }),
    el("div", { className: "ui-field cee-patch-boot-field" }, [
      el("label", { className: "ui-field-label", htmlFor: "cee-patch-boot-name", textContent: t("patcher.boot.name") }), bootName,
      el("p", { className: "ui-field-help", id: "cee-patch-boot-rule", textContent: t("patcher.boot.rule") }),
    ]),
    el("div", { className: "actions" }, [bootPut, bootLoad]),
    bootNote,
    bootList,
  ]);

  // The wizard in front of the way: Electribe 2 or ESX-1, which case, which firmware runs on it, then what to do. A card
  // chooses and goes on. The answers pick what step 1 shows, set the route and the device the flow needs, and take out of
  // the later steps what they ruled out (goalsFor, goalMismatch). A file dropped without them (tests) shows everything.
  const wiz = { step: 0, model: null, device: null, firmware: null, goal: null };
  /** The step where the way begins, after the wizard's four pages. */
  const WAY = 4;
  // the ESX-1 has a way of its own (patcher-esx.mjs); each is drawn in the colour of a case
  const WIZ_MODELS = [
    ["e2", "emu.model.e2", "patcher.wiz.e2.note"],
    ["esx", "patcher.wiz.esx", "patcher.wiz.sampler"],
  ];
  // the first Electribes (grey synth, black sampler) take the same firmware as the blue and the red
  const WIZ_DEVICES = [
    ["blue", "blue", "patcher.device.blue", "patcher.wiz.synth"],
    ["red", "red", "patcher.device.red", "patcher.wiz.sampler"],
    ["grey", "blue", "patcher.wiz.grey", "patcher.wiz.synth"],
    ["black", "red", "patcher.wiz.black", "patcher.wiz.sampler"],
  ];
  const WIZ_FIRMWARES = {
    korg: ["patcher.wiz.fw.korg", () => "patcher.wiz.korg"],
    ht: ["patcher.wiz.fw.ht", () => (hwOf() === "blue" ? "patcher.wiz.htBlue" : "patcher.wiz.ht")],
    blech: ["patcher.wiz.fw.blech", () => "patcher.wiz.fw.blech.note"],
    blechHt: ["patcher.wiz.fw.blechHt", () => "patcher.wiz.fw.blechHt.note"],
  };
  const hwOf = () => (WIZ_DEVICES.find(d => d[0] === wiz.device)?.[1] ?? "red");
  /** Hacktribe runs on the Electribe now, by the wizard's second page. */
  const hasHt = () => runsHacktribe(wiz.firmware);
  /** The goal is BLECH with Hacktribe. */
  const wantsHt = () => wiz.goal === "blechHt";
  /** The goal builds BLECH from a firmware file: with or without Hacktribe. */
  const patching = () => wiz.goal === "blech" || wiz.goal === "blechHt";
  const isOriginal = () => wiz.goal === "original";
  const GOALS = {
    blech: ["patcher.wiz.blech", () => (hasHt() ? "patcher.wiz.blech.dropHt" : "patcher.wiz.becomes")],
    blechHt: ["patcher.wiz.blechHt", () => (hasHt() ? "patcher.wiz.becomes.onHt" : "patcher.wiz.becomes.ht")],
    original: ["patcher.wiz.original", () => "patcher.wiz.original.note"],
  };
  /** The line under the BLECH that runs already: it is built anew. */
  const FRESH = { blech: "patcher.wiz.fresh.note", blechHt: "patcher.wiz.fresh.noteHt" };
  /** The Electribe takes a file over USB only from a BLECH that runs on it (src/usb-update.mjs, unsupported). */
  const takesUsb = () => !wiz.firmware || wiz.firmware === "blech" || wiz.firmware === "blechHt";

  /** A card of this page: the page shows the choice at once. */
  const card = (id, value, children, onPick, options) => choiceCard(id, value, children, v => { onPick(v); render(); }, options);

  /** A card of the wizard: the answer opens the next question. */
  const wizCard = (id, value, children, onPick, options) => choiceCard(id, value, children, v => { onPick(v); wizNext(); }, options);
  const wizModels = choiceGroup("cee-patch-wiz-models", t("patcher.wiz.device"), { leads: true });
  wizModels.replaceChildren(...WIZ_MODELS.map(([id, name, sub]) => wizCard(`cee-patch-wiz-${id}`, id,
    [(id === "esx" ? esxOutline : e2Outline)(t(name)), el("span", { className: "ui-card-body" }, cardText(name, sub))],
    value => { wiz.model = value; }, { device: "neutral" })));
  const wizDevices = choiceGroup("cee-patch-wiz-devices", t("patcher.wiz.color"), { leads: true });
  wizDevices.replaceChildren(...WIZ_DEVICES.map(([id, , name, sub]) => wizCard(`cee-patch-wiz-${id}`, id,
    [e2Outline(t(name)), el("span", { className: "ui-card-body" }, cardText(name, sub))],
    value => { if (wiz.device !== value) { wiz.device = value; wiz.firmware = null; wiz.goal = null; } }, { device: id })));
  const wizFirmwares = choiceGroup("cee-patch-wiz-firmwares", t("patcher.wiz.firmware"), { leads: true });
  function renderFirmwares() {
    wizFirmwares.replaceChildren(...Object.entries(WIZ_FIRMWARES).map(([id, [name, sub]]) => wizCard(`cee-patch-wiz-fw-${id}`, id,
      cardText(name, sub()), value => { if (wiz.firmware !== value) { wiz.firmware = value; wiz.goal = null; } })));
  }
  const wizGoals = choiceGroup("cee-patch-wiz-goals", t("patcher.wiz.goal"), { leads: true });
  function renderGoals() {
    wizGoals.replaceChildren(...goalsFor(wiz.firmware, hwOf()).map(({ id, locked }) => {
      const [name, sub] = GOALS[id];
      const line = locked ?? (id === wiz.firmware ? FRESH[id] : sub());
      return wizCard(`cee-patch-wiz-${id}`, id, cardText(name, line), value => { wiz.goal = value; }, { locked });
    }));
  }
  /** What the page of the wizard asks has an answer that can be taken. */
  const wizChosen = () => [wiz.model, wiz.device, wiz.firmware, wiz.goal][wiz.step] != null;
  const wizPanels = [
    [el("h2", { className: "ui-section-title", textContent: t("patcher.wiz.device") }), wizModels],
    [el("h2", { className: "ui-section-title", textContent: t("patcher.wiz.color") }), wizDevices, el("p", { className: "muted", id: "cee-patch-wiz-card", textContent: t("patcher.wiz.card") })],
    [el("h2", { className: "ui-section-title", textContent: t("patcher.wiz.firmware") }), wizFirmwares],
    [el("h2", { className: "ui-section-title", textContent: t("patcher.wiz.goal") }), wizGoals, el("p", { className: "muted", id: "cee-patch-wiz-keeps", textContent: t("patcher.wiz.keeps") }), htWizWarn],
  ].map((children, i) => el("div", { className: "cee-patch-panel", id: `cee-patch-wiz-${i}`, tabIndex: -1, hidden: i > 0 }, children));
  // Step 1 asks which firmware the patches go on: Korg's (loaded for the user, the default) or the user's own file.
  const sourceGroup = choiceGroup("cee-patch-source", t("patcher.source.ask"));
  sourceGroup.replaceChildren(
    card("cee-patch-source-original", "original", [originalOutline, el("span", { className: "ui-card-body" }, [el("strong", { className: "ui-card-title", textContent: t("patcher.source.original") }), originalNote])], value => { source = value; }, { device: "red" }),
    card("cee-patch-source-own", "own", cardText("patcher.source.own", "patcher.source.own.note"), value => { source = value; }));
  const sourceBox = el("section", { className: "cee-patch-choice", id: "cee-patch-source-box", hidden: true }, [el("h2", { className: "ui-section-title", textContent: t("patcher.source.ask") }), sourceGroup]);
  // Step 2 asks which patch goes on: the set of this version (the default) or a patch file of the user's own.
  const patchGroup = choiceGroup("cee-patch-patch", t("patcher.patch.ask"));
  patchGroup.replaceChildren(...[["latest", "patcher.patch.latest", "patcher.patch.latest.note"], ["own", "patcher.patch.own", "patcher.patch.own.note"]]
    .map(([id, name, sub]) => card(`cee-patch-patch-${id}`, id, id === "latest" ? [el("strong", { className: "ui-card-title", textContent: t(name) }), el("span", { textContent: t(sub, { version: release }) })] : cardText(name, sub), value => {
      if (allowed(flow).busy) return;
      patchSource = value;
      if (value === "latest") ownPatch = null;
    })));
  blechBox.prepend(el("h2", { className: "ui-section-title", textContent: t("patcher.patch.ask") }), patchGroup);

  // One panel per step of the way; Zurück and Weiter move between them, the flow decides how far Weiter may go.
  const panels = [
    [sourceBox, korg, fetchHtBox, drop, ownHint, goalHint, verdictBox],
    [htWarn, blechBox, routeBox, deviceBox, plan, synthSet, blueHacktribe],
    [testBox, bar, note, cancel, groupList, failHelp, checksBox],
    [target, cardBox, result, usbNote, saveNote, bootBox, done],
  ].map((children, i) => el("div", { className: "cee-patch-panel", id: `cee-patch-step-${i + 1}`, tabIndex: -1, hidden: i > 0 }, children));
  const back = el("button", { type: "button", className: "btn", id: "cee-patch-back", textContent: t("patcher.back"), hidden: true });
  const next = el("button", { type: "button", className: "btn cee-primary", id: "cee-patch-next", textContent: t("patcher.next"), disabled: true });
  let view = 0;
  // The cards the app found for the goal's folder (src-tauri/src/save.rs), the one picked when several fit, the poll.
  let cards = [];
  let chosenCard = null;
  let cardTimer = 0;
  let scanning = false;
  let saving = false;
  const cardOf = () => cards.find(c => c.root === chosenCard) ?? (cards.length === 1 ? cards[0] : null);

  // One title for the page, above both ways: the Electribe 2's and the ESX-1's.
  const title = el("h1", { className: "cee-patch-title ui-sr-only", textContent: t("nav.patcher") });
  const navRow = el("div", { className: "cee-patch-nav", id: "cee-patch-nav" }, [back, next, run]);
  const page = el("div", { className: "cee-patch" }, [
    way,
    ...wizPanels,
    ...panels,
    navRow,
  ]);
  // The ESX-1 is no Electribe 2: its card on the wizard's first page hands over to its own way, Zurück there comes back.
  const esx = esxPatcher({ emulator, show, onBack: () => { esx.close(); page.hidden = false; wizGo(0); } });
  root.replaceChildren(title, page, esx.node);

  /** The key of why the taken file does not fit the wizard's goal, or null. */
  const mismatch = () => (wiz.goal ? goalMismatch(wiz.goal, flow, hwOf()) : null);
  /** The steps of the way this goal goes: back to the original has nothing to patch or test. */
  const views = () => (isOriginal() ? [0, 3] : [0, 1, 2, 3]);

  /** The furthest step the flow allows: a file taken opens step 2, the patches chosen step 3 (test and run), a passed copy step 4. */
  function reach() {
    if (mismatch()) return 0;
    const p = flow.phase;
    if (p === "passed" || p === "downloaded") return 3;
    if (p === "needs-patch") return 1;
    if (p === "ready" || p === "failed" || p === "patching" || p === "checking") return patchSource === "latest" || ownPatch ? 2 : 1;
    return 0;
  }

  function go(to) {
    view = to;
    render();
    panels[view].focus({ preventScroll: true });
    panels[view].scrollIntoView?.({ block: "nearest" });
  }
  function wizGo(to) {
    wiz.step = to;
    if (to === 2) renderFirmwares();
    if (to === 3) renderGoals();
    if (to === WAY) view = 0;
    render();
    const panel = to < WAY ? wizPanels[to] : panels[view];
    panel.focus({ preventScroll: true });
    panel.scrollIntoView?.({ block: "nearest" });
  }

  /** The goal is chosen: step 1 offers what it needs, the Hacktribe download is ticked when it needs that, a file taken fits it. */
  function pickGoal() {
    htAck.checked = false;
    fetchHt.checked = wantsHt();
    // a file that went back to Korg's original under another goal is taken anew
    if (flow.original && !isOriginal() && taken) { passed = null; dispatch({ type: "input", input: taken }); }
    wizGo(WAY);
    fitFlow();
    if (fetchHt.checked) fetchHacktribe();
  }

  /** Korg's original on the route the goal asks for, a copy with Hacktribe for the Electribe the wizard named. */
  function fitFlow() {
    if (!patching() && !isOriginal()) return;
    if (stockFile && flow.origin === "stock") chooseRoute(wantsHt() ? "hacktribe" : "direct");
    if (patching() && choosesDevice(flow) && !cable) chooseDevice(hwOf());
    if (isOriginal()) makeOriginal();
  }

  /** Back to Korg's firmware: Korg's own file as it is, on the blue under Hacktribe with the Sampler head its update takes. */
  async function makeOriginal() {
    if (flow.phase !== "ready" || mismatch()) return;
    let bytes = input;
    if (hwOf() === "blue" && hasHt()) {
      const res = await korgBlueForSampler(input);
      if (!res.ok) { toast(messageText("patcher.goal.wrong.original", { device: t(`patcher.device.${hwOf()}`) }), "error"); return; }
      bytes = res.bytes;
    }
    passed = bytes;
    dispatch({ type: "original" });
  }

  back.addEventListener("click", () => {
    if (allowed(flow).busy) return;
    if (wiz.step < WAY) { if (wiz.step > 0) wizGo(wiz.step - 1); return; }
    const at = views().indexOf(view);
    if (at > 0) go(views()[at - 1]);
    else wizGo(wiz.goal ? 3 : 0);
  });
  /** The Electribe whose Korg file step 1 loads: the red one for Hacktribe, else the one the wizard named. */
  const korgDevice = () => (wantsHt() ? "red" : hwOf());
  /** Step 1 asks which firmware to take: the goals that build on a firmware file. */
  const asksSource = () => patching() || isOriginal();
  /** Weiter on Korg's firmware is the acceptance of Korg's licence, the sentence under the cards says so. */
  const acceptsLicence = () => asksSource() && source === "original";
  /** Weiter on step 1 loads Korg's file: with the licence (or the acceptance by Weiter), and never over a file the user gave (or one waiting). */
  const loadsKorg = () => wiz.step === WAY && view === 0 && reach() === 0 && (!flow.input || (!!mismatch() && mismatch() !== "patcher.goal.wrong.blue")) && !pending && !korg.hidden && (licence.checked || acceptsLicence());

  /** In the browser Korg's zip is downloaded as a file: Korg's server does not hand it to the page, the user drops it in. */
  function downloadKorg(device) {
    const a = el("a", { href: KORG_DOWNLOADS[device].file, target: window.__GELUMPE_APP ? "_self" : "_blank", rel: "noopener noreferrer" });
    a.click();
    downloadStarted = true;
    toast(t("patcher.korg.started"), "info");
  }

  /** The next step of the way, when the flow allows it. */
  const goOn = () => {
    const to = views()[views().indexOf(view) + 1];
    if (to !== undefined && to <= reach()) go(to);
  };

  /** From an answer of the wizard to its next question, after the goal to the way. */
  function wizNext() {
    if (!wizChosen()) return;
    if (wiz.step === 0 && wiz.model === "esx") { render(); page.hidden = true; esx.open(); return; }
    if (wiz.step === WAY - 1) pickGoal();
    else wizGo(wiz.step + 1);
  }

  next.addEventListener("click", async () => {
    if (wiz.step < WAY) { wizNext(); return; }
    if (allowed(flow).busy || taking) return;
    if (loadsKorg()) {
      licence.checked = true;
      if (!native()) { downloadKorg(korgDevice()); render(); return; }
      next.disabled = true;
      await fromKorg(korgDevice());
      render();
      goOn();
      return;
    }
    goOn();
  });

  async function loadPatches(build = input ? buildOf(input) : "hacktribe") {
    const setUrl = build === "synth" ? BLECH_SYNTH_SET_URL : BLECH_SET_URL;
    if (blech?.setUrl === setUrl) return blech;
    blech = { ...await loadBlechSet(async url => {
      const res = await fetch(url);
      if (!res.ok) throw new Error(t("patcher.loadFailed", { url }));
      return res.json();
    }, setUrl), setUrl };
    return blech;
  }

  /** The variants of an optional patch, parsed. */
  const loadVariants = urls => Promise.all(urls.map(async url => {
    const res = await fetch(url);
    if (!res.ok) throw new Error(t("patcher.loadFailed", { url }));
    return res.json();
  }));

  /** The optional patches the user picked, in the variant for the input's build. */
  async function options() {
    if (!input) return [];
    const picked = [];
    if (usbName.checked) picked.push(optionFor(usbNames ??= await loadVariants(USB_NAME_URLS), buildOf(input)));
    if (langDe.checked) {
      const patch = optionFor(langDes ??= await loadVariants(LANG_DE_URLS), buildOf(input));
      if (!patch) throw new Error(t("patcher.langDe.failed"));
      picked.push(patch);
    }
    return picked.filter(Boolean);
  }

  /** The list of copies that passed already; without it every copy is checked. */
  async function loadVerified() {
    try {
      const res = await fetch(VERIFIED_URL);
      return res.ok ? await res.json() : null;
    } catch {
      return null;
    }
  }

  const dispatch = event => {
    flow = step(flow, event);
    // A run shows its check; a new file or a failed patch goes back as far as the flow still allows.
    if (allowed(flow).busy) view = 2;
    render();
  };

  // The emulator service reports how far the check is (tools/emu/progress.py); the page polls it while the check request runs.
  // Until the first report is in, or with a service that has none, the bar just runs without a value.
  let toasted = null;
  let startedAt = 0;
  let latest = null;
  const showProgress = () => {
    const p = checkProgress(latest);
    const elapsed = clock(Date.now() - startedAt);
    note.textContent = p ? t("patcher.progress", { text: p.text, elapsed }) : t("patcher.progress.running", { elapsed });
    window.ui?.setProgress(bar, p ? p.value : null, t("patcher.progress.label"));
    groupList.hidden = !p;
    groupList.replaceChildren(...(p?.groups ?? []).map(g => {
      const li = el("li", {}, [el("span", { textContent: g.name }), el("span", { className: "cee-patch-group-state", textContent: t(g.text) })]);
      li.dataset.state = g.state;
      return li;
    }));
  };
  let clockTimer = null;
  const stopClock = () => { if (clockTimer) { clearInterval(clockTimer); clockTimer = null; } };
  function startClock() {
    startedAt = Date.now();
    latest = null;
    clockTimer = setInterval(showProgress, 1000);
    showProgress();
  }

  function renderProgress(can) {
    const checking = flow.phase === "checking";
    if (checking && !clockTimer) startClock();
    cancel.hidden = !checking;
    if (!checking) cancel.disabled = false;
    if (!checking) { stopClock(); groupList.hidden = true; }
    // an untested copy has no bar and no "bestanden": nothing ran; Korg's original is no copy of the patcher at all
    const passed_ = (flow.phase === "passed" || flow.phase === "downloaded") && !flow.untested && !flow.original;
    bar.hidden = !(can.busy || passed_);
    bar.dataset.tone = passed_ ? "ok" : "";
    if (passed_) window.ui?.setProgress(bar, 100, t("patcher.progress.label"), { valueText: t("patcher.check.ok") });
    else if (flow.phase === "patching") window.ui?.setProgress(bar, null, t("patcher.patching"));
    const failed = flow.report && !flow.report.ok ? failureLine(flow.report) : null;
    note.hidden = !can.busy;
    if (flow.phase === "patching") note.textContent = t("patcher.patching");
    // A result is told once, as a toast; the line is only for the run itself.
    const result = passed_ ? [t("patcher.passed"), "ok"] : can.busy ? null : flow.error ? [t(flow.error), "error"] : failed ? [failed, "error"] : null;
    const key = result ? `${flow.phase}|${result[0]}` : null;
    // an error's "Frag Blechy" goes straight to what this failure means
    if (key !== toasted) { toasted = key; if (result) toast(result[0], result[1], result[1] === "error" ? toRescue(testHelp()) : {}); }
  }

  /** One short line for a check that ran and did not pass; the list of all checks sits behind the disclosure. */
  function failureLine(report) {
    const bad = report.checks.filter(c => !c.ok);
    if (!bad.length) return t("patcher.failed");
    return bad.length > 1 ? t("patcher.failed.many", { check: checkName(bad[0].id), more: bad.length - 1 }) : t("patcher.failed.one", { check: checkName(bad[0].id) });
  }

  function render() {
    const can = allowed(flow);
    view = Math.min(view, reach());
    // the way shows the steps this goal goes, numbered as they come
    const shown = views();
    way.replaceChildren(...wayOf(flow).flatMap((s, i) => {
      if (!shown.includes(i)) return [];
      const state = s.state === "error" ? "error" : i === view ? "current" : i < reach() || s.state === "done" ? "done" : "todo";
      const li = el("li", { className: "cee-patch-way-step" }, [el("span", { className: "cee-patch-way-n", textContent: state === "done" ? "✓" : String(shown.indexOf(i) + 1) }), el("span", { textContent: t(s.label) })]);
      li.dataset.state = state;
      if (state === "current") li.setAttribute("aria-current", "step");
      return [li];
    }));
    const inWiz = wiz.step < WAY;
    wizPanels.forEach((p, i) => { p.hidden = wiz.step !== i; });
    markChoices(wizModels, wiz.model);
    markChoices(wizDevices, wiz.device);
    markChoices(wizFirmwares, wiz.firmware);
    markChoices(wizGoals, wiz.goal);
    way.hidden = inWiz;
    panels.forEach((p, i) => { p.hidden = inWiz || i !== view; });
    // Step 1 shows Korg's file of the Electribe that fits the goal. Without a goal (a file dropped before the wizard) it
    // shows everything.
    const goal = wiz.goal;
    const ask = asksSource();
    sourceBox.hidden = !ask;
    markChoices(sourceGroup, source);
    markChoices(patchGroup, patchSource);
    renderKorg();
    // with the source asked: Korg's firmware is loaded for the user, the field is for their own file (or Korg's zip the browser downloaded)
    const ownSource = ask && source === "own";
    drop.hidden = ask && !ownSource && !downloadStarted && !flow.input && !pending;
    korg.hidden = ask && ownSource && !pending;
    licenceNote.hidden = !acceptsLicence();
    licenceBox.hidden = ask && !pending;
    // from Korg's original the field takes the one file that fits: the Electribe's own, or the red's for Hacktribe;
    // only BLECH with Hacktribe onto a Hacktribe that runs takes the user's Hacktribe file as well
    const korgOnly = isOriginal() || (patching() && !(wantsHt() && hasHt()));
    dropHint.textContent = korgOnly ? t("patcher.drop.hint.korg", { device: t(`patcher.device.${korgDevice()}`) }) : t("patcher.drop.hint");
    // the licence is that of the Korg file Weiter loads: the blue's for the blue synth, the red's for the red and for Hacktribe
    for (const a of korg.querySelectorAll("#cee-patch-korg-licence-note-link, #cee-patch-korg-licence-link")) a.href = KORG_DOWNLOADS[korgDevice()]?.page ?? KORG_DOWNLOADS.red.page;
    fetchHtBox.hidden = !wantsHt();
    korgLead.hidden = ask && patching();
    korgLead.replaceChildren(...(isOriginal()
      ? tNodes("patcher.original.lead", { device: t(`patcher.device.${hwOf()}`), file: el("code", { textContent: "SYSTEM.VSB" }) })
      : tNodes("patcher.korg.lead", { file: el("code", { textContent: "SYSTEM.VSB" }), folder: el("code", { textContent: "KORG/…/System/" }) })));
    back.hidden = wiz.step === 0;
    back.disabled = can.busy;
    // the wizard's cards go on by themselves; back on an answered question Weiter keeps the answer
    next.hidden = inWiz ? !wizChosen() : view === 3 || (view === 2 && reach() < 3);
    navRow.hidden = inWiz && back.hidden && next.hidden;
    // on the way Weiter waits for what the flow needs
    next.disabled = !inWiz && (can.busy || taking > 0 || (view >= reach() && !loadsKorg()) || (view === 1 && !htReady()));
    korgHint.hidden = inWiz || view !== 0 || reach() > 0 || !!flow.input || !!pending || korg.hidden || licence.checked || ask;
    ownHint.hidden = inWiz || view !== 0 || !ownSource || reach() > 0 || !!flow.input || !!pending;
    goalHint.hidden = inWiz || view !== 0 || !mismatch();
    // the file in the field is the wrong one: say why, and that Weiter fetches the right one from Korg when it can
    if (mismatch()) goalHint.textContent = `${t(mismatch(), { device: t(`patcher.device.${korgDevice()}`) })} ${t(loadsKorg() ? "patcher.goal.hintKorg" : "patcher.goal.hint")}`;
    planList.replaceChildren(...planItems().map(p => el("li", { textContent: t(p.label) })));
    blechInput.disabled = patchSource === "latest" || can.busy;
    blechDrop.hidden = patchSource === "latest";
    usbName.disabled = can.busy;
    for (const radio of [langEn, langDe]) radio.disabled = can.busy;
    blechInfo.textContent = ownPatch ? t(ownPatch.label) : "";
    blechDrop.toggleAttribute("data-filled", !!ownPatch);
    // The field says which file it holds and what it is; pick() empties the input, so ui.js cannot show the name.
    const found = flow.origin === "hacktribe" && flow.input?.hardware === "blue" ? t("patcher.found.hacktribeBlue") : FOUND[flow.origin] && t(FOUND[flow.origin]);
    const held = flow.input && fileName ? t("patcher.held", { file: fileName, found: found ?? t("patcher.found.none") }) : "";
    drop.toggleAttribute("data-selected", true);
    drop.toggleAttribute("data-filled", !!held);
    fileInfo.textContent = held;
    const v = verdict(flow, blech?.items ?? [], !!pending);
    verdictBox.replaceChildren(...(v ? [stateText(v.tone, v.word), el("span", { textContent: ` ${v.text}` }), ...(v.link ? [" ", el("a", { className: "cee-text-link", href: v.link[1], target: "_blank", rel: "noopener noreferrer", textContent: v.link[0] })] : [])] : []));
    verdictBox.hidden = !v;
    // A new file brings a new verdict: the toast of the old one goes, so two verdicts never stand side by side.
    if ((v?.text ?? "") !== toldVerdict) { closeVerdict(); closeVerdict = v ? toast(v.text, v.tone === "error" ? "error" : "warn", { ...toRescue("normal:patch") }) : () => {}; }
    toldVerdict = v?.text ?? "";
    // the goal decides whether Hacktribe goes on: then only the field for hacktribe-2.patch is left of the route
    routeBox.hidden = flow.origin !== "stock" || (!!goal && flow.route !== "hacktribe");
    routePick.hidden = !!goal;
    routeNote.hidden = !!goal;
    htWarn.hidden = !installsHt();
    // the goal page warns while it offers to put Hacktribe on an Electribe that does not run it
    htWizWarn.hidden = hasHt() || !wizGoals.querySelector("#cee-patch-wiz-blechHt:not([aria-disabled=true])");
    synthSet.hidden = flow.origin !== "synth";
    blueHacktribe.hidden = flow.origin !== "synth" || !!goal;
    // The wizard's first page already names the Electribe: asked again only when the file came in without it,
    // or when the file or the cable says another one than the user named.
    const named = !!wiz.device && flow.device === hwOf() && !(cable && cable !== flow.device);
    deviceBox.hidden = !flow.origin || named;
    for (const d of deviceInputs) { d.radio.checked = d.value === flow.device; d.radio.disabled = can.busy || !choosesDevice(flow); }
    deviceNote.textContent = !flow.origin ? "" : [
      !choosesDevice(flow) ? (flow.device === "blue" ? t("patcher.device.only.blue") : t("patcher.device.only.red")) :
      flow.device === "blue" ? (flow.origin === "stock" ? t("patcher.device.head.stock") : t("patcher.device.head.hacktribe")) : "",
      cable && cable !== flow.device ? (cable === "blue" ? t("patcher.device.cable.blue") : t("patcher.device.cable.red")) : "",
    ].filter(Boolean).join(" ");
    if (!synthSet.hidden) synthSet.textContent = t("patcher.synthSet", { patches: itemsFor(blech, "synth").map(p => t(p.label)).join(", ") });
    withHacktribe.checked = flow.route === "hacktribe";
    withHacktribe.disabled = can.busy;
    // open on the whole Hacktribe route, so the field shows the file it took and takes another one
    patchBox.toggleAttribute("data-disabled", flow.route !== "hacktribe");
    patchInput.disabled = can.busy || flow.route !== "hacktribe";
    const converted = flow.route === "hacktribe" && flow.phase !== "needs-patch" && !!patchName;
    patchInfo.textContent = converted ? t("patcher.hacktribe.converted", { file: patchName }) : "";
    patchDrop.toggleAttribute("data-filled", converted);
    run.hidden = inWiz || view !== 2;
    run.disabled = !can.patch || !htReady() || (patchSource !== "latest" && !ownPatch) || (testChoice === "none" && !consent.checked);
    run.textContent = flow.phase === "failed" || flow.phase === "passed" || flow.phase === "downloaded" ? t("patcher.run.again") : testChoice === "none" ? t("patcher.run.untested") : t("patcher.run");
    for (const input of testInputs) { input.radio.checked = input.value === testChoice; input.radio.disabled = can.busy; }
    consentBox.hidden = testChoice !== "none";
    const folder = targetFolder();
    targetLead.textContent = t("patcher.target");
    targetPath.textContent = `${folder}SYSTEM.VSB`;
    // a running BLECH reads its own folder; only a first BLECH must not go there
    targetNot.hidden = folder === `KORG/${BLECH_FOLDER}/System/` || isOriginal();
    originalHead.hidden = !(isOriginal() && hwOf() === "blue" && hasHt());
    untested.hidden = !flow.untested;
    fileInput.disabled = can.busy;

    renderProgress(can);

    const checks = flow.report?.checks ?? [];
    checksBox.hidden = !checks.length;
    failHelp.hidden = !flow.report || flow.report.ok;
    document.getElementById("cee-patch-details-title").textContent = t("patcher.checks", { count: checks.length });
    checkList.replaceChildren(...checks.map(c => el("li", { className: "ui-row" }, [
      stateText(c.skipped ? "info" : c.ok ? "ok" : "error", t(c.skipped ? "patcher.check.skipped" : c.ok ? "patcher.check.ok" : "patcher.check.failed")), el("strong", { textContent: ` ${t(checkName(c.id))}` }), el("span", { className: "ui-break muted", textContent: ` ${t(checkDetail(c.detail))}` }),
    ])));

    result.hidden = !can.download;
    // the ways out side by side: the card the app finds, the Electribe on the cable, the download
    usbPut.hidden = !onCable() || !takesUsb();
    usbPut.disabled = !can.download || !htReady();
    // the boot menu is the red's (and Hacktribe's): the blue one starts no file from the card
    bootBox.hidden = !can.download || !onCable() || hwOf() === "blue";
    bootPut.disabled = !can.download || !htReady() || bootBusy;
    download.disabled = !can.download || !htReady() || saving;
    send.disabled = !can.download || !htReady();
    // in the app the card it finds comes first; it looks for one only while this step is on screen
    const cardWay = (saveWay() === "app" || onPhone()) && !!can.download;
    cardBox.hidden = !cardWay;
    renderCards(cardWay);
    watchCards(cardWay && !inWiz && view === 3);
    afraid.disabled = !can.test;
    // the update test runs the dropped file; it stands for the device only when it is made for the same Electribe
    afraid.hidden = !rehearsable() || !!flow.original;
    done.hidden = flow.phase !== "downloaded";
  }

  /** What goes on the file: the set of this version for its build, or the patches of the BLECH.patch the user brought. */
  function planItems() {
    // one line per patch: the variant for this firmware (a BLECH.patch carries one per build)
    const extra = !input ? [] : [
      ...(usbName.checked ? [{ id: "usb-name", label: t("patcher.usbName") }] : []),
      ...(langDe.checked ? [{ id: "lang-de", label: t("patcher.langDe") }] : []),
    ];
    if (ownPatch) return input ? [...itemsOf(ownPatch, base(), patchLabel), ...extra] : [];
    return blech && input ? [...itemsFor(blech, buildOf(input)), ...extra] : [];
  }

  blechInput.addEventListener("change", async () => {
    const file = blechInput.files?.[0];
    blechInput.value = "";
    if (!file) return;
    try {
      ownPatch = await readAnyPatch(new Uint8Array(await file.arrayBuffer()));
    } catch (e) {
      ownPatch = null;
      toast(messageText("patcher.blech.wrong", { file: file.name, error: e.message }), "error");
    }
    render();
  });

  async function pick(file) {
    fileInput.value = "";           // choosing the same path again, after it changed, must still fire
    taking++;
    render();
    try { await takeFile(file.name, new Uint8Array(await file.arrayBuffer())); } finally { taking--; render(); }
  }

  /** A dropped or downloaded file: a VSB as it is, Korg's zip with the SYSTEM.VSB taken out of it. */
  async function takeFile(name, bytes) {
    if (isZip(bytes)) {
      let entry;
      try { entry = await unzipEntry(bytes); } catch (e) { toast(messageText("patcher.zip.error", { file: name, error: e.message }), "error"); return; }
      if (!entry) { toast(messageText("patcher.zip.none", { file: name }), "error"); return; }
      fileName = `${name} › SYSTEM.VSB`;
      await take(entry.bytes);
      return;
    }
    fileName = name;
    await take(bytes);
  }

  /** Korg's zip for `device`, loaded by the app itself after the licence was accepted, straight into the field. */
  async function fromKorg(device) {
    const close = toast(t("patcher.korg.loading"), "info", { stay: true });
    try {
      const zip = new Uint8Array(await native()("korg_firmware", { device }));
      close();
      await takeFile(device === "red" ? "electribe_sampler_system_v202.zip" : "electribe_system_v202.zip", zip);
    } catch (e) {
      close();
      toast(messageText("patcher.korg.failed", { error: e?.message ?? e }), "error");
    }
  }

  async function classifyFile(bytes) {
    // a file of the ESX-1 goes its own way, through the wizard's card ESX-1
    if (buildOf(bytes) === "esx") return { kind: "unknown", size: bytes.length, sha256: await sha256(bytes), reasons: [t("patcher.reason.esxHere")], present: [] };
    try {
      return await classify(bytes, (await loadPatches(buildOf(bytes))).patches);
    } catch (e) {
      return { kind: "unknown", size: bytes.length, reasons: [e.message], present: [] };
    }
  }

  /**
   * A file of Korg's 2.02 that is changed or has BLECH on it (`changed`, "stock" or "synth"): the app
   * loads Korg's own file for that Electribe and goes on with it. Hacktribe is never loaded. null without the app or the
   * licence (the file then waits in `pending` for the licence), or when what came is not Korg's original.
   */
  async function fetchOriginal(changed, dropped) {
    if (!native()) return null;
    if (!licence.checked) { pending = { bytes: dropped }; return null; }
    const device = changed === "synth" ? "blue" : "red";
    const close = toast(t("patcher.korg.loading"), "info", { stay: true });
    try {
      const zip = new Uint8Array(await native()("korg_firmware", { device }));
      const entry = isZip(zip) ? await unzipEntry(zip) : null;
      close();
      const kind = entry ? await classifyFile(entry.bytes) : null;
      if (kind?.kind === changed) return { bytes: entry.bytes, kind };
      toast(messageText("patcher.korg.failed", { error: t("patcher.korg.notOriginal") }), "error");
    } catch (e) {
      close();
      toast(messageText("patcher.korg.failed", { error: e?.message ?? e }), "error");
    }
    return null;
  }

  async function take(bytes) {
    pending = null;
    let kind = await classifyFile(bytes);
    // a patched file is no base: Korg's original takes its place, and a Hacktribe one waits for the user's own original
    const patched = kind.kind === "blech" || kind.kind === "partial";
    if (patched && buildOf(bytes) === "hacktribe") kind = { ...kind, onHacktribe: true };
    const korgs = kind.changed ?? (patched && !kind.onHacktribe ? buildOf(bytes) : null);
    if (korgs) {
      const fetched = await fetchOriginal(korgs, bytes);
      if (fetched) {
        bytes = fetched.bytes;
        kind = fetched.kind;
        toast(t("patcher.korg.fetched"), "ok");
      } else if (kind.changed && (!native() || !licence.checked)) {
        kind = { ...kind, reasons: [t("patcher.reason.withFetch", { reason: kind.reasons[0] })] };
      }
    }
    input = bytes;
    original = bytes;
    stockFile = kind.kind === "stock" ? { bytes, kind } : null;
    passed = null;
    taken = kind;
    wiz.step = WAY;
    dispatch({ type: "input", input: kind });
    // a file the goal ruled out stays in the field; Weiter waits, or fetches Korg's file, and the toast says which file the goal needs
    const wrong = mismatch();
    if (wrong) toast(messageText(wrong, { device: t(`patcher.device.${korgDevice()}`) }), "error");
    fitFlow();
    await askCable();
  }

  /** What the Electribe on the cable is, red or blue; it picks the device for a copy with Hacktribe. */
  async function askCable() {
    const s = session();
    try { cable = s?.hardware ? await s.hardware() : null; } catch { cable = null; }
    // the cable knows best; without one the Electribe named on the wizard's first page
    const want = cable ?? (patching() ? hwOf() : null);
    if (want && choosesDevice(flow) && want !== flow.device) dispatch({ type: "device", device: want });
    else render();
  }

  function chooseDevice(device) {
    if (allowed(flow).busy) return;
    passed = null;
    dispatch({ type: "device", device });
  }

  /** The bytes the patches go on: the input with the head the device takes (headFor), by what runs on it now. */
  const base = () => (headFor(flow, wiz.firmware) ? withHead(input, headFor(flow, wiz.firmware)) : input);

  /** Where the file goes on the card: the folder of the firmware that runs, as the wizard was told, else the file's own. */
  const targetFolder = () => (wiz.firmware ? runningFolder(wiz.firmware, hwOf()) : folderOf(flow));

  const rehearsable = () => !!original && (flow.device !== "blue" || flow.origin === "synth" || hardwareOf(original) === "blue");

  function chooseRoute(route) {
    if (!stockFile || route === flow.route || allowed(flow).busy) return;
    input = stockFile.bytes;
    passed = null;
    dispatch({ type: "route", route, input: stockFile.kind });
    htAck.checked = false;
    if (route === "hacktribe" && fetchHt.checked) fetchHacktribe();
  }

  /** hacktribe-2.patch straight from Hacktribe's repository onto this computer; without network the field in step 2 stays. */
  let fetchingHt = false;
  async function fetchHacktribe() {
    if (fetchingHt || flow.phase !== "needs-patch") return;
    fetchingHt = true;
    const close = toast(t("patcher.hacktribe.loading"), "info", { stay: true });
    try {
      const res = await fetch(HACKTRIBE_PATCH_RAW);
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      const bytes = new Uint8Array(await res.arrayBuffer());
      close();
      if (flow.route === "hacktribe" && !allowed(flow).busy) await convertWith("hacktribe-2.patch", bytes);
    } catch (e) {
      close();
      toast(messageText("patcher.hacktribe.failed", { error: e?.message ?? e }), "error");
    } finally {
      fetchingHt = false;
    }
  }
  fetchHt.addEventListener("change", () => { if (fetchHt.checked) fetchHacktribe(); });

  async function pickPatch(file) {
    const bytes = new Uint8Array(await file.arrayBuffer());
    patchInput.value = "";
    await convertWith(file.name, bytes);
  }

  /** Korg's original and a hacktribe-2.patch (dropped or loaded) to Hacktribe, checked against Hacktribe's hash. */
  async function convertWith(name, bytes) {
    await tick();
    // another patch file after a conversion starts the route anew
    if (flow.phase !== "needs-patch") dispatch({ type: "route", route: "hacktribe", input: stockFile.kind });
    const res = await convertStock(stockFile.bytes, bytes);
    if (!res.ok) { dispatch({ type: "convert-failed", message: res.reason }); return; }
    patchName = name;
    input = res.bytes;
    passed = null;
    dispatch({ type: "converted", input: { kind: "hacktribe", size: res.bytes.length, reasons: [], present: [] }, detail: `SHA-256 ${res.sha256.slice(0, 12)}…` });
  }

  patchInput.addEventListener("change", () => {
    const file = patchInput.files?.[0];
    if (file && flow.route === "hacktribe" && !allowed(flow).busy) pickPatch(file);
  });

  fileInput.addEventListener("change", () => {
    const file = fileInput.files?.[0];
    if (file) pick(file);
  });

  // X on the three fields: each forgets only what its own file brought in
  dropzoneClear(fileInput, () => {
    if (allowed(flow).busy) { render(); return; }
    pending = null; input = null; original = null; stockFile = null; passed = null; taken = null;
    fileName = ""; patchName = "";
    htAck.checked = false;
    dispatch({ type: "reset" });
  });
  dropzoneClear(blechInput, () => { ownPatch = null; render(); });
  dropzoneClear(patchInput, () => {
    if (!stockFile || allowed(flow).busy) { render(); return; }
    input = stockFile.bytes; passed = null; patchName = ""; htAck.checked = false;
    dispatch({ type: "route", route: "hacktribe", input: stockFile.kind });
  });

  run.addEventListener("click", () => patchAndCheck());

  /** Applies the set to the input and checks the copy in the emulator; afterwards `passed` holds it when it passed. */
  async function patchAndCheck() {
    if (!allowed(flow).patch) return;
    checkRun++;
    dispatch({ type: "patching", patches: planItems(), runs: wiz.firmware });
    passed = null;
    failure = null;
    let step = "patch";
    try {
      const items = planItems();
      await tick();
      const from = base();
      const extra = await options();
      let res = ownPatch ? await applyAnyPatch(from, ownPatch) : await applyPatches(from, [...(await loadPatches()).patches, ...extra]);
      // a BLECH.patch is checked against its own hashes first; the optional patches go on top of its result
      if (ownPatch && res.ok && extra.length) {
        const more = await applyPatches(res.bytes, extra);
        res = more.ok ? { ...more, spans: [...res.spans, ...more.spans], allow: [...res.allow, ...more.allow], allowCode: [...res.allowCode, ...more.allowCode] } : more;
      }
      if (!res.ok) {
        for (const p of items) {
          const own = res.reasons.filter(r => r.startsWith(`${p.id}:`)).map(r => r.slice(p.id.length + 2));
          // lang-de's reasons are hashes of Korg's bytes; the user needs to hear that it fits only BLECH's own files
          const detail = own.length && p.id === "lang-de" ? t("patcher.langDe.failed") : own.length ? own.join(" ") : t("patcher.patch.waiting");
          dispatch({ type: "patch", id: p.id, ok: false, detail });
        }
        failure = { group: "patch" };
        throw new Error(t("patcher.patch.failed", { reasons: res.reasons.join(" ") }));
      }
      track("operation_result", { feature: "firmware", step: "patch", outcome: "success" });
      for (const p of items) {
        const n = res.spans.filter(s => s.patch === p.id).length;
        dispatch({ type: "patch", id: p.id, ok: true, detail: n === 1 ? t("patcher.patch.spots.one", { count: n }) : t("patcher.patch.spots.many", { count: n }) });
      }
      if (testChoice === "none") {
        passed = res.bytes;
        dispatch({ type: "untested" });
        go(3);
        return;
      }
      step = "check";
      dispatch({ type: "checking" });
      await tick();
      // a copy checked before needs no run; otherwise the quick check (start and rescue paths) or the full one
      const hardware = hardwareOfFlow(flow);
      const report = (testChoice === "quick" ? await verifiedReport(from, res.bytes, await loadVerified(), hardware) : null)
        ?? await emulator.check(from, res.bytes, res.allow, res.allowCode, snapshot => { latest = snapshot; showProgress(); }, { quick: testChoice === "quick", hardware, foreign: isForeign(ownPatch) });
      if (report.cancelled) {
        dispatch({ type: "cancelled" });
        return;
      }
      if (report.ok) passed = res.bytes;
      // a red check no group knows still is a red test: Blechy then asks which kind it was
      failure = report.ok ? null : testFailure(report) ?? { group: null };
      onTest(failure);
      track("operation_result", { feature: "firmware", step: "check", outcome: report.ok ? "success" : "error" });
      dispatch({ type: "checked", report });
    } catch (e) {
      track("operation_result", { feature: "firmware", step, outcome: "error", error_code: "failed" });
      // the patching stopped, or the emulator did not run the test
      failure ??= { group: "run" };
      onTest(failure);
      dispatch({ type: "error", message: e.message });
    }
  }

  /**
   * The guide after the file is out: `usb` when the app wrote it to the card over USB, `sd` when it wrote it onto the
   * mounted card, else saved for the card; `where` is the full path when the app knows it.
   */
  function buildDone(way = "card", where = null) {
    const folder = targetFolder();
    onTarget(folder);
    const saved = way === "card" ? el("p", { id: "cee-patch-saved" }, where
      ? tNodes("patcher.done.savedAt", { path: el("code", { textContent: where }) })
      : [t("patcher.done.saved")]) : null;
    const onCard = () => tNodes("patcher.done.card.vsb", { file: el("code", { textContent: "SYSTEM.VSB" }), path: el("code", { textContent: where ?? "" }) });
    const backup = el("li", { id: "cee-patch-guide-backup" }, tNodes("patcher.done.backup", { patterns: el("a", { className: "cee-text-link", href: "#patterns", textContent: t("rescue.link.patterns") }) }));
    if (flow.original) {
      // back to Korg's: the file alone in the running firmware's folder, afterwards Korg's firmware reads its own folder again
      const reads = sampleFolder(hwOf() === "blue" ? "synth" : "stock");
      const from = wiz.firmware === "ht" ? sampleFolder("hacktribe") : `KORG/${BLECH_FOLDER}/`;
      done.replaceChildren(
        el("h2", { className: "ui-card-title", textContent: t("patcher.done.original.title") }),
        ...[saved].filter(Boolean),
        el("ol", { className: "cee-patch-guide" }, [
          backup,
          el("li", { id: "cee-patch-guide-vsb" }, way === "sd" ? onCard() : tNodes(way === "usb" ? "patcher.done.usb.vsb" : "patcher.done.original.vsb", { file: el("code", { textContent: "SYSTEM.VSB" }), folder: el("code", { textContent: folder }) })),
          way === "usb" ? null : el("li", { textContent: t("patcher.done.insert") }),
          el("li", { textContent: t("patcher.done.update") }),
          el("li", { textContent: t("patcher.done.power") }),
          el("li", { id: "cee-patch-guide-after" }, tNodes("patcher.done.original.after", { reads: el("code", { textContent: reads }), from: el("code", { textContent: from }) })),
        ].filter(Boolean)),
      );
      return;
    }
    // the samples lie where the running firmware keeps them: under Hacktribe in its folder, even when the new file is made from Korg's
    const old = sampleFolder(hasHt() ? "hacktribe" : flow.origin);
    // Korg's firmware of the blue keeps the synth's files, which the Sampler code cannot read: nothing to copy then;
    // a BLECH that runs already reads KORG/blechtribe/, nothing to copy either
    const moves = blech?.items.some(p => p.id === "blechtribe") && !(flow.origin === "stock" && flow.device === "blue") && !(wiz.firmware === "blech" || wiz.firmware === "blechHt");
    // with the runtime the device asks at the first start and copies the folder itself (script_migrate.s)
    const asks = moves && blech.items.some(p => p.id === "script-runtime");
    const copy = (key) => el("li", { id: "cee-patch-guide-copy" }, tNodes(key, {
      from: el("code", { textContent: old }), to: el("code", { textContent: `KORG/${BLECH_FOLDER}/` }), reads: el("code", { textContent: `KORG/${BLECH_FOLDER}/` }),
    }));
    done.replaceChildren(
      el("h2", { className: "ui-card-title", textContent: t("patcher.done.title") }),
      ...[saved].filter(Boolean),
      el("ol", { className: "cee-patch-guide" }, [
        backup,
        moves && !asks ? copy("patcher.done.copy") : null,
        el("li", { id: "cee-patch-guide-vsb" }, way === "sd" ? onCard() : tNodes(way === "usb" ? "patcher.done.usb.vsb" : moves ? "patcher.done.vsb.moved" : "patcher.done.vsb", { file: el("code", { textContent: "SYSTEM.VSB" }), folder: el("code", { textContent: folder }) })),
        way === "usb" ? null : el("li", { textContent: t("patcher.done.insert") }),
        way !== "usb" && folder === "KORG/electribe/System/" ? el("li", { textContent: t("patcher.done.only") }) : null,
        el("li", { textContent: t("patcher.done.update") }),
        el("li", { textContent: t("patcher.done.power") }),
        asks ? copy("patcher.done.copy.asks") : null,
      ].filter(Boolean)),
      el("p", { className: "cee-patch-exit" }, [el("strong", { textContent: t("patcher.done.exit.title") }), ...tNodes("patcher.done.exit", { rescue: el("a", { className: "cee-text-link", href: "#rescue", textContent: t("nav.rescue") }) })]),
    );
  }

  const percent = (done, total) => Math.round(done * 100 / total);

  /** The checked copy onto the card as SYSTEM.VSB. */
  async function storeToDevice(s) {
    const finish = beginTransfer({ feature: "firmware", route: "usb" });
    try {
      await storeUpdateFile(s, passed, (done, total) => { usbNote.textContent = t("patcher.usb.writing", { percent: percent(done, total) }); });
      usbNote.hidden = true;
      toast(t("patcher.usb.done"), "ok", { long: true });
      dispatch({ type: "downloaded" });
      buildDone("usb");
      finish("success");
    } catch (e) { finish("error", { error_code: "failed" }); throw e; }
  }

  const megabytes = bytes => number(bytes / 0x100000, { maximumFractionDigits: 1 });

  /** The firmware files of the card in the list, each but SYSTEM.VSB with a button that deletes it. */
  function drawBootFiles(files) {
    bootList.hidden = false;
    if (!files.length) { bootList.replaceChildren(el("li", { className: "muted", textContent: t("patcher.boot.none") })); return; }
    bootList.replaceChildren(...files.map(f => {
      const remove = el("button", { type: "button", className: "btn sm", textContent: t("patcher.boot.delete"), disabled: !f.name });
      if (!f.name) remove.title = t(f.system ? "patcher.boot.system" : "patcher.boot.foreign");
      remove.hidden = f.system;
      remove.addEventListener("click", async () => {
        const yes = window.ui?.confirm ? await window.ui.confirm({ title: t("patcher.boot.delete.title", { file: f.file }), text: t("patcher.boot.delete.text"), confirmLabel: t("patcher.boot.delete"), danger: true }) : true;
        if (!yes) return;
        await bootRun(async s => { await deleteBootFile(s, f.name); toast(t("patcher.boot.deleted", { file: f.file }), "ok"); });
      });
      return el("li", { className: "ui-row" }, [
        el("span", { className: "ui-row-text" }, [
          el("strong", { className: "ui-row-title", textContent: f.file }),
          el("span", { className: "ui-row-meta", textContent: f.system ? t("patcher.boot.system") : t("patcher.boot.size", { mb: megabytes(f.size) }) }),
        ]),
        el("div", { className: "ui-row-actions" }, [remove]),
      ]);
    }));
  }

  /** The Electribe is plugged in or connected: its USB ways show, a click connects first when no session runs. */
  const onCable = () => !!session() || listed(usbState());

  /** The session, after connecting as the switch "Echtes Gerät" does when only the cable is there. */
  async function cableSession() {
    if (!session() && listed(usbState())) {
      try { await connect(); } finally { render(); }
    }
    return session();
  }

  /** One USB job of the boot box, then the list again; errors as a toast. */
  async function bootRun(job) {
    if (bootBusy) return;
    bootBusy = true;
    bootPut.disabled = bootLoad.disabled = true;
    const s = await cableSession();
    if (!s) {
      bootBusy = false;
      bootLoad.disabled = false;
      bootPut.disabled = !passed || !allowed(flow).download || !htReady();
      toast(messageText(notConnectedKey(usbState())), "error", { help: "notfound" });
      return;
    }
    const release = s.reserve({ wait: true });
    try {
      await job(s);
      bootNote.textContent = t("patcher.boot.reading");
      bootNote.hidden = false;
      drawBootFiles(await listBootFiles(s));
    } catch (e) {
      toast(e.text ?? e.message, "error");
    } finally {
      release();
      bootNote.hidden = true;
      bootBusy = false;
      bootLoad.disabled = false;
      bootPut.disabled = !passed || !allowed(flow).download || !htReady();
    }
  }

  bootLoad.addEventListener("click", () => bootRun(async () => {}));

  bootPut.addEventListener("click", async () => {
    if (!passed || !allowed(flow).download || !htReady()) return;
    const name = bootFileName(bootName.value);
    if (!name) { toast(messageText("usbboot.badName"), "error"); bootName.focus(); return; }
    bootName.value = name;
    await bootRun(async s => {
      const finish = beginTransfer({ feature: "firmware", route: "usb" });
      try {
        const there = (await listBootFiles(s)).some(f => f.file.toUpperCase() === `${name}.VSB`.toUpperCase());
        if (there && window.ui?.confirm && !await window.ui.confirm({ title: t("patcher.boot.replace.title", { file: `${name}.VSB` }), text: t("patcher.boot.replace.text"), confirmLabel: t("patcher.boot.replace") })) { finish("cancelled"); return; }
        bootNote.hidden = false;
        const file = await storeBootFile(s, name, passed, (done, total) => { bootNote.textContent = t("patcher.usb.writing", { percent: percent(done, total) }); });
        finish("success");
        toast(t("patcher.boot.done", { file }), "ok", { long: true });
      } catch (e) { finish("error", { error_code: "failed" }); throw e; }
    });
  });

  usbPut.addEventListener("click", async () => {
    if (!passed || !allowed(flow).download || !htReady()) return;
    usbPut.disabled = true;
    const s = await cableSession();
    if (!s) {
      usbPut.disabled = !allowed(flow).download || !htReady();
      toast(messageText(notConnectedKey(usbState())), "error", { help: "notfound" });
      return;
    }
    usbNote.hidden = false;
    // A background read (the screen follow polls every second) may be on the line: wait for it, do not be refused as "busy".
    const release = s.reserve({ wait: true });
    try {
      await storeToDevice(s);
    } catch (e) {
      usbNote.hidden = true;
      toast(e.text ?? e.message, "error", toRescue("start"));
    } finally {
      release();
      usbPut.disabled = !allowed(flow).download || !htReady();
    }
  });

  function drawPick() {
    const card = cardOf();
    cardPick.replaceChildren(...(cards.length > 1 ? cards.map(c => {
      const input = el("input", { type: "radio", name: "cee-patch-sd", value: c.root, checked: c === card, className: "ui-sr-only" });
      input.addEventListener("change", () => { chosenCard = c.root; renderCards(true); });
      return choiceItem([el("label", { className: "ui-card ui-card--selected" }, [input, el("strong", { className: "ui-card-title", textContent: c.volume }), el("span", { className: "ui-break", textContent: c.path }), mark()])]);
    }) : []));
  }

  function renderCards(on) {
    const card = on ? cardOf() : null;
    cardLead.textContent = t(!cards.length ? (onPhone() ? "patcher.card.phone" : "patcher.card.none") : cards.length > 1 ? "patcher.card.several" : "patcher.card.found");
    cardPick.hidden = cards.length < 2;
    cardPath.hidden = !card;
    cardPath.textContent = card?.path ?? "";
    cardOver.hidden = !card?.vsbExists;
    cardSystem.hidden = !card || card.systemExists;
    cardSave.hidden = !card;
    cardAdd.hidden = !on || !onPhone() || !!cards.length;
    cardSave.disabled = !card || saving || !allowed(flow).download || !htReady();
    // with a card found the dialog is the second way; without, the save button stays the main action
    download.textContent = t(card ? "patcher.save.elsewhere" : saveWay() === "download" ? "patcher.download" : "patcher.save");
    download.classList.toggle("cee-primary", !card);
    download.classList.toggle("lg", !card);
    download.classList.toggle("cee-patch-download", !card);
  }

  async function scanCards() {
    // a tab in the back looks for nothing
    if (scanning || !root.getClientRects().length) return;
    scanning = true;
    let found;
    try { found = await findCards(targetFolder()); } catch { found = []; } finally { scanning = false; }
    if (!cardTimer || sameCards(found, cards)) return;
    cards = found;
    if (!cards.some(c => c.root === chosenCard)) chosenCard = null;
    drawPick();
    renderCards(!cardBox.hidden);
  }

  cardAdd.addEventListener("click", async () => {
    const folder = targetFolder();
    try {
      if (!await addPhoneCard()) return;
      if ((await findCards(folder)).length) await scanCards();
      else toast(messageText("patcher.card.noFolder", { folder }), "error");
    } catch (e) {
      toast(e?.message ?? String(e), "error");
    }
  });

  /** Looks for the card about every 2 s while the save step is up, so a card put in later shows by itself. */
  function watchCards(on) {
    if (on && !cardTimer) {
      cardTimer = setInterval(scanCards, 2000);
      scanCards();
    }
    if (!on && cardTimer) {
      clearInterval(cardTimer);
      cardTimer = 0;
      cards = [];
      chosenCard = null;
      drawPick();
    }
  }

  download.addEventListener("click", async () => {
    if (!passed || !allowed(flow).download || !htReady() || saving) return;
    saveNote.hidden = true;
    saving = true;
    download.disabled = true;
    try {
      const out = await saveAs(passed, "SYSTEM.VSB", { download: saveFile, analytics: { feature: "firmware" } });
      if (!out.saved) {
        saveNote.textContent = t("patcher.save.cancelled");
        saveNote.hidden = false;
        return;
      }
      dispatch({ type: "downloaded" });
      buildDone("card", out.where);
    } catch (e) {
      toast(e?.message ?? String(e), "error");
    } finally {
      saving = false;
      render();
    }
  });

  cardSave.addEventListener("click", async () => {
    const card = cardOf();
    if (!card || !passed || !allowed(flow).download || !htReady() || saving) return;
    saveNote.hidden = true;
    saving = true;
    cardSave.disabled = true;
    try {
      const where = await saveToCard(card, targetFolder(), passed, globalThis, { feature: "firmware" });
      dispatch({ type: "downloaded" });
      buildDone("sd", where);
    } catch (e) {
      toast(messageText("patcher.card.failed", { error: e?.message ?? String(e) }), "error");
    } finally {
      saving = false;
      render();
      scanCards();
    }
  });

  function showHint(folder) {
    hint?.remove();
    const close = el("button", { type: "button", className: "btn icon", id: "cee-patch-hint-close", ariaLabel: t("patcher.hint.close"), title: t("patcher.hint.close") }, [icon("x")]);
    hint = el("div", { className: "cee-note cee-patch-hint", id: "cee-patch-hint", role: "note" }, [el("p", { textContent: hintFor(folder) }), close]);
    close.addEventListener("click", () => { hint.remove(); hint = null; });
    document.getElementById("cee-area-emu").prepend(hint);
  }

  afraid.addEventListener("click", async () => {
    if (!passed || !allowed(flow).test || !rehearsable()) return;
    afraid.disabled = true;
    try {
      showHint(await emulator.rehearseUpdate(original, passed));
      show("emu");
    } catch (e) {
      toast(e.text ?? e.message, "error");
    } finally {
      afraid.disabled = !allowed(flow).test;
    }
  });

  render();
  return { update: render };
}
