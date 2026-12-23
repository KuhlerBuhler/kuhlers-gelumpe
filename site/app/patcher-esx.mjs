/**
 * The Patcher's way for the ESX-1 (docs/esx-patcher.md, "Die Seite Patcher"), behind the wizard's card ESX-1 of the
 * Patcher page (patcher.mjs): the three files of its firmware, a patch on its OS (.BSS) in the browser, the check in the
 * ESX-1's own emulator service, then SYSTEM.BSS for the root of the SmartMedia card, which ND VerUp (PATTERN and STEP
 * EDIT at power on) puts into the device. Logic: src/patcher.mjs.
 */
import { el } from "./fields.mjs";
import { stateText } from "./state.mjs";
import { icon } from "./icons.mjs";
import { esxOutline } from "./esx-art.mjs";
import { toast } from "./toast.mjs";
import { dropzoneClear } from "./dropzone-clear.mjs";
import { saveFile } from "./save-file.mjs";
import { saveAs, saveWay } from "./save-target.mjs";
import { applyPatches, patchesPresent } from "../../src/patch.mjs";
import { readAnyPatch, applyAnyPatch, itemsOf, isForeign } from "../../src/anypatch.mjs";
import { esxPart, esxUpload, ESX_KINDS, ESX_MODEL } from "../../src/firmware.mjs";
import { isZip, unzipEntries } from "../../src/zip.mjs";
import { RELEASE_NOTES } from "../../data/release-notes.mjs";
import { number } from "../../src/text.mjs";
import { t, tNodes } from "./i18n.mjs";
import { wayOf, classify, loadBlechSet, itemsFor, checkName, checkDetail, checkProgress, clock, newFlow, step, allowed, verifiedReport, goalsFor, goalMismatch, patchLabel, VERIFIED_URL, ESX_SET_URL, ESX_KILL_SWITCH_URL, ESX_SYSTEM, ESX_OS_SIZE, KORG_DOWNLOADS } from "../../src/patcher.mjs";
import { mark, choiceItem, choiceGroup, choiceCard, markChoices, cardText } from "./patcher-cards.mjs";

const tick = () => new Promise(r => setTimeout(r, 0));

/** The goals of the ESX-1 (goalsFor), each with its name and the line under it. */
const GOALS = {
  blech: ["patcher.esx.goal.blech", "patcher.esx.goal.blech.note"],
  original: ["patcher.wiz.original", "patcher.esx.goal.original.note"],
};
/** How much of the check runs; the lines say what the ESX-1's check (tools/esx/emu/check.py) runs. */
const TESTS = [
  ["none", "patcher.test.none", "patcher.test.none.note"],
  ["quick", "patcher.test.quick", "patcher.esx.test.quick.note"],
  ["full", "patcher.test.full", "patcher.esx.test.full.note"],
];

/** What the verdict says of the taken .BSS; null for Korg's OS 1.02, which the way takes. */
function verdictText(input, items) {
  switch (input.kind) {
    case "esx": return null;
    case "blech":
    case "partial": return { tone: "warn", word: t(input.kind === "partial" ? "patcher.verdict.partial" : "patcher.esx.verdict.patched"), text: t("patcher.esx.verdict.patched.text", { patches: input.present.map(id => t(items.find(p => p.id === id)?.label ?? id)).join(", ") }) };
    case "wrong-size": return { tone: "error", word: t("patcher.verdict.size"), text: t("patcher.esx.verdict.size", { size: number(input.size), expected: number(ESX_OS_SIZE) }) };
    default: return { tone: "error", word: t("patcher.verdict.unknown"), text: t("patcher.esx.verdict.unknown", { reason: input.reasons[0] ?? t("patcher.verdict.unknown.reason") }) };
  }
}

/**
 * The ESX-1's way. `emulator` is the emulator area (emulator.mjs), `show(id)` brings an area up, `onBack()` goes back to
 * the wizard's first page. Gives its node, which the Patcher page holds, and open() and close().
 */
export function esxPatcher({ emulator, show = () => {}, onBack = () => {} }) {
  let flow = newFlow();
  let goal = null;
  let view = -1;                // -1 the goal page, then the steps of the way, 0 to 3
  let files = null;             // the three files as taken: {BFS, BSS, BDS}, each {name, bytes, version}
  let passed = null;            // the .BSS that passed the check (or Korg's own on the way back): what is saved
  let set;                      // BLECH-ESX (ESX_SET_URL) with its patches, once asked for; null when there is none
  let setLoad = null;           // the one request for it, which every caller of loadSet waits for
  let ownPatch = null;          // a patch the user brought (readAnyPatch)
  let patchSource = "own";      // "latest" once BLECH-ESX loads with patches for the ESX-1
  let source = "original";      // step 1: Korg's firmware loaded for the user, or "own" files
  let downloadStarted = false;  // the browser started Korg's zip: the field for it opens
  let testChoice = "quick";
  let taking = 0;
  let saving = false;
  let hint = null;

  /** BLECH-ESX has patches for the ESX-1: only then is "Neuste Version" offered. */
  const hasSet = () => !!set && itemsFor(set, "esx").length > 0;
  const isOriginal = () => goal === "original";
  /** The steps of the way this goal goes: back to the original has nothing to patch or test. */
  const views = () => (isOriginal() ? [0, 3] : [0, 1, 2, 3]);
  const mismatch = () => (goal ? goalMismatch(goal, flow, "esx") : null);

  const way = el("ol", { className: "cee-patch-way", id: "cee-patch-esx-way" });
  way.setAttribute("aria-label", t("patcher.way"));

  // The goal: BLECH-ESX, or Korg's OS back; a card only chooses, Weiter goes on.
  const goalGroup = choiceGroup("cee-patch-esx-goals", t("patcher.wiz.goal"));
  goalGroup.replaceChildren(...goalsFor(null, "esx").map(({ id }) => choiceCard(`cee-patch-esx-goal-${id}`, id, cardText(...GOALS[id]), pickGoal)));
  const goalPanel = el("div", { className: "cee-patch-panel", id: "cee-patch-esx-goal", tabIndex: -1 }, [
    el("h2", { className: "cee-patch-ask", textContent: t("patcher.wiz.goal") }), goalGroup,
  ]);

  // Step 1: Korg's firmware, loaded on Weiter as on the Electribe 2's way (patcher.mjs), or the user's own three files,
  // as the emulator takes them (emulator.mjs takeEsx).
  const native = () => globalThis.__TAURI__?.core?.invoke;
  const sourceGroup = choiceGroup("cee-patch-esx-source", t("patcher.source.ask"));
  const pickOrigin = value => { source = value; render(); };
  sourceGroup.replaceChildren(
    choiceCard("cee-patch-esx-source-original", "original", [esxOutline(t("patcher.wiz.esx")), el("span", { className: "ui-card-body" }, cardText("patcher.source.original", native() ? "patcher.korg.native" : "patcher.korg.zip"))], pickOrigin, { device: "esx" }),
    choiceCard("cee-patch-esx-source-own", "own", cardText("patcher.source.own", "patcher.esx.source.own.note"), pickOrigin));
  const sourceBox = el("section", { className: "cee-patch-choice", id: "cee-patch-esx-source-box" }, [el("h2", { className: "cee-patch-ask", textContent: t("patcher.source.ask") }), sourceGroup]);
  const licenceNote = el("p", { className: "muted", id: "cee-patch-esx-licence-note" }, tNodes("patcher.korg.licence.weiter", {
    link: el("a", { className: "cee-text-link", id: "cee-patch-esx-licence-link", href: KORG_DOWNLOADS.esx.page, target: window.__GELUMPE_APP ? "_self" : "_blank", rel: "noopener noreferrer", textContent: t("patcher.korg.licence.link") }),
  }));
  const lead = el("p", { className: "cee-patch-lead", id: "cee-patch-esx-lead" });
  const fileInput = el("input", { type: "file", className: "ui-dropzone-input", id: "cee-patch-esx-file", multiple: true, accept: ".BFS,.bfs,.BSS,.bss,.BDS,.bds,.ZIP,.zip" });
  const fileInfo = el("span", { className: "ui-dropzone-files", id: "cee-patch-esx-file-info" });
  const drop = el("label", { className: "ui-dropzone" }, [
    fileInput,
    el("span", { className: "ui-dropzone-title" }, [el("span", { className: "ui-dropzone-drag", textContent: t("patcher.esx.drop.drag") }), t("common.pick")]),
    el("span", { className: "ui-dropzone-hint", textContent: t("patcher.esx.drop.hint") }),
    fileInfo,
  ]);
  const goalHint = el("p", { className: "muted", id: "cee-patch-esx-goal-hint", hidden: true });
  // What the taken .BSS is not, said in the toast; the box keeps it for screen readers and tests.
  const verdictBox = el("div", { className: "cee-patch-verdict ui-sr-only", id: "cee-patch-esx-verdict", role: "status" });
  let toldVerdict = "";
  let closeVerdict = () => {};

  // Step 2: BLECH-ESX of this version, while there is one, or a patch of the user's own. Without a set its card is not in
  // the group at all (render), so the arrow keys never land on it.
  const release = RELEASE_NOTES[0].version;
  const patchGroup = choiceGroup("cee-patch-esx-patch", t("patcher.patch.ask"));
  const latestItem = choiceCard("cee-patch-esx-patch-latest", "latest", [el("strong", { className: "ui-card-title", textContent: t("patcher.patch.latest") }), el("span", { textContent: t("patcher.esx.patch.latest.note", { version: release }) })], pickSource);
  const ownItem = choiceCard("cee-patch-esx-patch-own", "own", cardText("patcher.esx.patch.own", "patcher.esx.patch.own.note"), pickSource);
  patchGroup.replaceChildren(ownItem);
  const noSet = el("p", { className: "muted", id: "cee-patch-esx-no-set", textContent: t("patcher.esx.noSet"), hidden: true });
  const blechInput = el("input", { type: "file", className: "ui-dropzone-input", id: "cee-patch-esx-blech-file" });
  const blechInfo = el("span", { className: "ui-dropzone-files", id: "cee-patch-esx-blech-info" });
  const blechDrop = el("label", { className: "ui-dropzone", id: "cee-patch-esx-blech-drop" }, [
    blechInput,
    el("span", { className: "ui-dropzone-title" }, [el("span", { className: "ui-dropzone-drag", textContent: t("patcher.blech.drag") }), t("common.pick")]),
    el("span", { className: "ui-dropzone-hint", textContent: t("patcher.esx.blech.hint") }),
    blechInfo,
  ]);
  const planList = el("ul", { className: "cee-patch-plan", id: "cee-patch-esx-plan" });
  const plan = el("div", { className: "cee-patch-plan-box" }, [el("p", { className: "cee-patch-lead", textContent: t("patcher.plan") }), planList]);

  // Step 3: no test (with the consent), the quick check (the default) or the full one.
  const testInputs = TESTS.map(([value, name, sub]) => {
    const radio = el("input", { type: "radio", name: "cee-patch-esx-test", value, checked: value === testChoice, className: "ui-sr-only" });
    radio.addEventListener("change", () => { if (radio.checked) { testChoice = value; render(); } });
    return { value, radio, label: choiceItem([el("label", { className: "ui-card ui-card--selected" }, [radio, el("strong", { className: "ui-card-title", textContent: t(name) }), el("span", { textContent: t(sub) }), mark()])]) };
  });
  const testGroup = el("ul", { className: "ui-card-grid", id: "cee-patch-esx-test" }, testInputs.map(input => input.label));
  testGroup.setAttribute("role", "radiogroup");
  testGroup.setAttribute("aria-label", t("patcher.test.title"));
  const consent = el("input", { type: "checkbox", id: "cee-patch-esx-consent" });
  consent.addEventListener("change", () => render());
  const consentBox = el("label", { className: "cee-patch-consent", id: "cee-patch-esx-consent-box", hidden: true }, [consent, el("span", { textContent: t("patcher.esx.consent") })]);
  const testBox = el("div", { className: "cee-patch-test-box", id: "cee-patch-esx-test-box" }, [el("h2", { className: "cee-patch-usb-title", textContent: t("patcher.test.title") }), testGroup, consentBox]);
  const bar = el("div", { className: "ui-progress cee-patch-bar", id: "cee-patch-esx-bar", hidden: true });
  const note = el("p", { className: "muted", id: "cee-patch-esx-note", role: "status", hidden: true });
  const groupList = el("ul", { className: "cee-patch-groups", id: "cee-patch-esx-groups", hidden: true });
  const checkList = el("ul", { className: "ui-list", id: "cee-patch-esx-checks" });
  const detailsTitle = el("summary", { id: "cee-patch-esx-details-title" });
  const checksBox = el("details", { className: "ui-details", id: "cee-patch-esx-details", hidden: true }, [detailsTitle, el("div", { className: "ui-details-body" }, [checkList])]);

  // Step 4: SYSTEM.BSS for the root of the card; no card finder, a SmartMedia card has no folder of the device to know it by.
  const untested = el("span", { id: "cee-patch-esx-untested", hidden: true, textContent: t("patcher.esx.untested") });
  const target = el("div", { className: "cee-patch-target", id: "cee-patch-esx-target" }, [
    el("p", { className: "cee-patch-lead", textContent: t("patcher.esx.target") }),
    el("p", { className: "cee-patch-path", id: "cee-patch-esx-path", textContent: ESX_SYSTEM }),
    el("p", { className: "cee-note", id: "cee-patch-esx-after" }, [untested, t("patcher.esx.after")]),
  ]);
  const download = el("button", { type: "button", className: "btn lg cee-primary cee-patch-download", id: "cee-patch-esx-download", disabled: true });
  const afraid = el("button", { type: "button", className: "btn", id: "cee-patch-esx-afraid", textContent: t("patcher.afraid"), disabled: true });
  const result = el("div", { className: "actions cee-patch-result", id: "cee-patch-esx-result", hidden: true }, [download, afraid]);
  const saveNote = el("p", { className: "muted", id: "cee-patch-esx-save-note", role: "status", hidden: true });
  const done = el("section", { className: "cee-patch-done", id: "cee-patch-esx-done", hidden: true });

  const fileField = dropzoneClear(fileInput, () => {
    if (allowed(flow).busy) { render(); return; }
    files = null; passed = null;
    dispatch({ type: "reset" });
  }).node;
  const blechField = dropzoneClear(blechInput, () => { ownPatch = null; anew(); }).node;
  const blechBox = el("section", { className: "cee-patch-choice", id: "cee-patch-esx-blech" }, [
    el("h2", { className: "cee-patch-ask", textContent: t("patcher.patch.ask") }), patchGroup, noSet, blechField,
  ]);
  const panels = [
    [sourceBox, licenceNote, lead, fileField, goalHint, verdictBox],
    [blechBox, plan],
    [testBox, bar, note, groupList, checksBox],
    [target, result, saveNote, done],
  ].map((children, i) => el("div", { className: "cee-patch-panel", id: `cee-patch-esx-step-${i + 1}`, tabIndex: -1, hidden: true }, children));
  const back = el("button", { type: "button", className: "btn", id: "cee-patch-esx-back", textContent: t("patcher.back") });
  const next = el("button", { type: "button", className: "btn cee-primary", id: "cee-patch-esx-next", textContent: t("patcher.next"), disabled: true });
  const run = el("button", { type: "button", className: "btn cee-primary", id: "cee-patch-esx-run", textContent: t("patcher.run"), hidden: true });
  // The page's title stands above both ways (patcher.mjs).
  const node = el("div", { className: "cee-patch", id: "cee-patch-esx", hidden: true }, [
    way,
    goalPanel,
    ...panels,
    el("div", { className: "cee-patch-nav", id: "cee-patch-esx-nav" }, [back, next, run]),
  ]);

  /** The furthest step the flow allows: a file taken opens step 2, a patch chosen step 3, a passed copy step 4. */
  function reach() {
    if (mismatch()) return 0;
    const p = flow.phase;
    if (p === "passed" || p === "downloaded") return 3;
    if (p === "ready" || p === "failed" || p === "patching" || p === "checking") return (patchSource === "latest" && hasSet()) || ownPatch ? 2 : 1;
    return 0;
  }

  /** Weiter on step 1 loads Korg's file, never over files that already lead on. */
  const loadsKorg = () => view === 0 && source === "original" && reach() === 0;

  function goTo(to) {
    view = to;
    render();
    const panel = view < 0 ? goalPanel : panels[view];
    panel.focus({ preventScroll: true });
    panel.scrollIntoView?.({ block: "nearest" });
  }

  const dispatch = event => {
    flow = step(flow, event);
    // a run shows its check; a new file or a failed patch goes back as far as the flow still allows
    if (allowed(flow).busy) view = 2;
    render();
  };

  /** Another goal, or another patch, is another copy: a file taken is taken anew, Korg's own goes on for the way back. */
  function anew() {
    passed = null;
    if (flow.input && !allowed(flow).busy) dispatch({ type: "input", input: flow.input });
    if (isOriginal()) makeOriginal();
    render();
  }

  function pickGoal(value) {
    if (allowed(flow).busy || value === goal) return;
    goal = value;
    anew();
  }

  function pickSource(value) {
    if (allowed(flow).busy || value === patchSource || (value === "latest" && !hasSet())) return;
    patchSource = value;
    if (value === "latest") ownPatch = null;
    anew();
  }

  /** Back to Korg's OS: the .BSS taken goes on the card as it is; classify took it as Korg's 1.02 by its SHA-256. */
  function makeOriginal() {
    if (flow.phase !== "ready" || mismatch()) return;
    passed = files.BSS.bytes;
    dispatch({ type: "original" });
  }

  back.addEventListener("click", () => {
    if (allowed(flow).busy) return;
    if (view < 0) { onBack(); return; }
    const at = views().indexOf(view);
    goTo(at > 0 ? views()[at - 1] : -1);
  });
  /**
   * Korg's zip for the ESX-1: the app loads it and takes the files, which the emulator gets as well while it has none; a
   * browser only downloads it, since Korg's server does not hand it to the page, and the user drops it into the field.
   */
  async function fromKorg() {
    if (!native()) {
      el("a", { href: KORG_DOWNLOADS.esx.file, target: window.__GELUMPE_APP ? "_self" : "_blank", rel: "noopener noreferrer" }).click();
      downloadStarted = true;
      toast(t("patcher.korg.started"), "info");
      return;
    }
    const close = toast(t("patcher.korg.loading"), "info", { stay: true });
    try {
      const zip = new Uint8Array(await native()("korg_firmware", { device: "esx" }));
      if (await take([{ name: "ESX_V102.zip", bytes: zip }]) && emulator.keepEsx?.(files)) toast(t("patcher.esx.korg.kept"), "info");
    } catch (e) {
      toast(t("patcher.korg.failed", { error: e?.message ?? e }), "error");
    } finally {
      close();
    }
  }

  next.addEventListener("click", async () => {
    if (view < 0) { if (goal) goTo(0); return; }
    if (allowed(flow).busy || taking) return;
    if (loadsKorg()) {
      taking++;
      render();
      try { await fromKorg(); } finally { taking--; render(); }
      if (reach() === 0) return;
    }
    const to = views()[views().indexOf(view) + 1];
    if (to !== undefined && to <= reach()) goTo(to);
  });

  /** BLECH-ESX, asked for once, also by a file taken while the answer is out; a set that is not there or cannot be read is none, and the way offers only an own patch. */
  function loadSet() {
    setLoad ??= (async () => {
      try {
        set = await loadBlechSet(async url => {
          const res = await fetch(url);
          if (!res.ok) throw new Error(t("patcher.loadFailed", { url }));
          return res.json();
        }, ESX_SET_URL);
      } catch {
        set = null;
      }
      if (hasSet() && !ownPatch) patchSource = "latest";
      return set;
    })();
    return setLoad;
  }

  /** The list of copies that passed already (data/patches/verified.json, keyed by the whole upload); without it every copy is checked. */
  async function loadVerified() {
    try {
      const res = await fetch(VERIFIED_URL);
      return res.ok ? await res.json() : null;
    } catch {
      return null;
    }
  }

  /** The ESX-1's files out of a zip, the macOS copies left aside; any other file as it is. */
  async function unpacked({ name, bytes }) {
    if (!isZip(bytes)) return [{ name, bytes }];
    const entries = await unzipEntries(bytes, path => /\.(BFS|BSS|BDS)$/i.test(path) && !path.startsWith("__MACOSX/"));
    return entries.map(entry => ({ name: entry.name.split("/").pop(), bytes: entry.bytes }));
  }

  /**
   * The three files in any order, or a zip with them, each by its head; the .BSS is classified, the other two go to the
   * emulator as they are. True when the .BSS is Korg's OS 1.02.
   */
  async function take(chosen) {
    const list = [];
    for (const file of chosen) {
      try { list.push(...await unpacked(file)); } catch (e) { toast(t("patcher.zip.error", { file: file.name, error: e.message }), "error"); return false; }
    }
    const parts = {};
    for (const { name, bytes } of list) {
      const part = esxPart(bytes);
      const wrong = !part ? t("emu.esx.notPart", { name })
        : part.model !== ESX_MODEL ? t("emu.esx.model", { name, model: `0x${part.model.toString(16)}` })
          : part.kind !== "BSS" && !part.sumOk ? t("emu.esx.sum", { name })
            : parts[part.kind] ? t("emu.esx.twice", { kind: part.kind }) : null;
      if (wrong) { toast(wrong, "error"); return false; }
      parts[part.kind] = { name, bytes, version: part.version };
    }
    const missing = ESX_KINDS.filter(kind => !parts[kind]);
    if (missing.length) { toast(t("emu.esx.missing", { missing: missing.map(kind => `.${kind}`).join(", ") }), "error"); return false; }
    const input = await classify(parts.BSS.bytes, (await loadSet())?.patches ?? []);
    files = parts;
    passed = null;
    dispatch({ type: "input", input });
    if (isOriginal()) makeOriginal();
    const wrong = mismatch();
    if (wrong) toast(t(wrong), "error");
    return input.kind === "esx";
  }

  fileInput.addEventListener("change", async () => {
    const chosen = [...(fileInput.files ?? [])];
    fileInput.value = "";           // choosing the same files again, after they changed, must still fire
    if (!chosen.length) return;
    taking++;
    render();
    try { await take(await Promise.all(chosen.map(async f => ({ name: f.name, bytes: new Uint8Array(await f.arrayBuffer()) })))); } finally { taking--; render(); }
  });

  blechInput.addEventListener("change", async () => {
    const file = blechInput.files?.[0];
    blechInput.value = "";
    if (!file) return;
    try {
      ownPatch = await readAnyPatch(new Uint8Array(await file.arrayBuffer()));
    } catch (e) {
      ownPatch = null;
      toast(t("patcher.blech.wrong", { file: file.name, error: e.message }), "error");
    }
    anew();
  });

  /** What goes on the .BSS: BLECH-ESX, or the patches of the user's own file. */
  function planItems() {
    if (!files || flow.origin !== "esx") return [];
    if (patchSource === "own") return ownPatch ? itemsOf(ownPatch, files.BSS.bytes, patchLabel) : [];
    return hasSet() ? itemsFor(set, "esx") : [];
  }

  // The service reports how far the check is (GET /check/progress); polled while the check runs.
  let toasted = null;
  let startedAt = 0;
  let latest = null;
  let clockTimer = null;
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
  const stopClock = () => { if (clockTimer) { clearInterval(clockTimer); clockTimer = null; } };
  function startClock() {
    startedAt = Date.now();
    latest = null;
    clockTimer = setInterval(showProgress, 1000);
    showProgress();
  }

  /** One short line for a check that ran and did not pass; the list of all checks sits behind the disclosure. */
  function failureLine(report) {
    const bad = report.checks.filter(c => !c.ok);
    if (!bad.length) return t("patcher.failed");
    const check = t(checkName(bad[0].id, "esx"));
    return bad.length > 1 ? t("patcher.failed.many", { check, more: bad.length - 1 }) : t("patcher.failed.one", { check });
  }

  function renderProgress(can) {
    const checking = flow.phase === "checking";
    if (checking && !clockTimer) startClock();
    if (!checking) { stopClock(); groupList.hidden = true; }
    // an untested copy has no bar and no "bestanden": nothing ran; Korg's own OS is no copy of the patcher at all
    const ok = (flow.phase === "passed" || flow.phase === "downloaded") && !flow.untested && !flow.original;
    bar.hidden = !(can.busy || ok);
    bar.dataset.tone = ok ? "ok" : "";
    if (ok) window.ui?.setProgress(bar, 100, t("patcher.progress.label"), { valueText: t("patcher.check.ok") });
    else if (flow.phase === "patching") window.ui?.setProgress(bar, null, t("patcher.patching"));
    const failed = flow.report && !flow.report.ok ? failureLine(flow.report) : null;
    note.hidden = !can.busy;
    if (flow.phase === "patching") note.textContent = t("patcher.patching");
    // a result is told once, as a toast; the line is only for the run itself
    const said = ok ? [t("patcher.passed"), "ok"] : can.busy ? null : flow.error ? [t(flow.error), "error"] : failed ? [failed, "error"] : null;
    const key = said ? `${flow.phase}|${said[0]}` : null;
    if (key !== toasted) { toasted = key; if (said) toast(said[0], said[1]); }
  }

  function render() {
    const can = allowed(flow);
    if (view >= 0) view = Math.min(view, reach());
    const inGoal = view < 0;
    goalPanel.hidden = !inGoal;
    markChoices(goalGroup, goal);
    way.hidden = inGoal;
    const shown = views();
    way.replaceChildren(...wayOf(flow).flatMap((s, i) => {
      if (!shown.includes(i)) return [];
      const state = s.state === "error" ? "error" : i === view ? "current" : i < reach() || s.state === "done" ? "done" : "todo";
      const li = el("li", { className: "cee-patch-way-step" }, [el("span", { className: "cee-patch-way-n", textContent: state === "done" ? "✓" : String(shown.indexOf(i) + 1) }), el("span", { textContent: t(s.label) })]);
      li.dataset.state = state;
      if (state === "current") li.setAttribute("aria-current", "step");
      return [li];
    }));
    panels.forEach((p, i) => { p.hidden = inGoal || i !== view; });

    markChoices(sourceGroup, source);
    const ownSource = source === "own";
    licenceNote.hidden = ownSource;
    lead.hidden = !ownSource;
    drop.hidden = !ownSource && !downloadStarted && !flow.input;
    lead.textContent = t(isOriginal() ? "patcher.esx.original.lead" : "patcher.esx.lead");
    // the field says which files it holds and what the .BSS is; the change handler empties the input
    const held = files && flow.input ? t("patcher.held", { file: ESX_KINDS.map(kind => files[kind].name).join(", "), found: flow.origin === "esx" ? t("patcher.esx.found") : t("patcher.found.none") }) : "";
    drop.toggleAttribute("data-selected", true);
    drop.toggleAttribute("data-filled", !!held);
    fileInfo.textContent = held;
    fileInput.disabled = can.busy;
    const v = flow.input ? verdictText(flow.input, set?.items ?? []) : null;
    const said = v && flow.input.sha256 ? t("patcher.verdict.sha", { text: v.text, sha: flow.input.sha256.slice(0, 8) }) : v?.text ?? "";
    verdictBox.replaceChildren(...(v ? [stateText(v.tone, v.word), el("span", { textContent: ` ${said}` })] : []));
    verdictBox.hidden = !v;
    // a new file brings a new verdict: the toast of the old one goes, so two verdicts never stand side by side
    if (said !== toldVerdict) { closeVerdict(); closeVerdict = v ? toast(said, v.tone === "error" ? "error" : "info", { stay: true }) : () => {}; }
    toldVerdict = said;
    goalHint.hidden = inGoal || view !== 0 || !mismatch();
    goalHint.textContent = mismatch() ? t(mismatch()) : "";

    // BLECH-ESX's card is in the group only while there is a set; the group changes only then, so the focus stays
    if ((latestItem.parentNode === patchGroup) !== hasSet()) patchGroup.replaceChildren(...(hasSet() ? [latestItem, ownItem] : [ownItem]));
    noSet.hidden = set === undefined || hasSet();
    markChoices(patchGroup, patchSource);
    blechDrop.hidden = patchSource !== "own";
    blechInput.disabled = patchSource !== "own" || can.busy;
    blechInfo.textContent = ownPatch ? t(ownPatch.label) : "";
    blechDrop.toggleAttribute("data-filled", !!ownPatch);
    planList.replaceChildren(...planItems().map(p => el("li", { textContent: t(p.label) })));

    back.disabled = can.busy;
    next.hidden = !inGoal && (view === 3 || (view === 2 && reach() < 3));
    next.disabled = inGoal ? !goal : can.busy || taking > 0 || (view >= reach() && !loadsKorg());
    run.hidden = inGoal || view !== 2;
    run.disabled = !can.patch || (patchSource === "latest" ? !hasSet() : !ownPatch) || (testChoice === "none" && !consent.checked);
    run.textContent = t(flow.phase === "failed" || flow.phase === "passed" || flow.phase === "downloaded" ? "patcher.run.again" : testChoice === "none" ? "patcher.run.untested" : "patcher.run");
    for (const input of testInputs) { input.radio.checked = input.value === testChoice; input.radio.disabled = can.busy; }
    consentBox.hidden = testChoice !== "none";
    renderProgress(can);
    const checks = flow.report?.checks ?? [];
    checksBox.hidden = !checks.length;
    detailsTitle.textContent = t("patcher.checks", { count: checks.length });
    checkList.replaceChildren(...checks.map(c => el("li", { className: "ui-row" }, [
      stateText(c.skipped ? "info" : c.ok ? "ok" : "error", t(c.skipped ? "patcher.check.skipped" : c.ok ? "patcher.check.ok" : "patcher.check.failed")), el("strong", { textContent: ` ${t(checkName(c.id, "esx"))}` }), el("span", { className: "ui-break muted", textContent: ` ${t(checkDetail(c.detail))}` }),
    ])));

    result.hidden = !can.download;
    download.disabled = !can.download || saving;
    download.textContent = t(saveWay() === "download" ? "patcher.esx.download" : "patcher.esx.save");
    afraid.disabled = !can.test;
    // the update test runs a copy of the patcher; Korg's own OS needs none
    afraid.hidden = !!flow.original;
    untested.hidden = !flow.untested;
    done.hidden = flow.phase !== "downloaded";
  }

  /** The patch onto the .BSS, then the check in the ESX-1's emulator; afterwards `passed` holds the copy when it passed. */
  async function patchAndCheck() {
    if (!allowed(flow).patch) return;
    const items = planItems();
    dispatch({ type: "patching", patches: items });
    passed = null;
    try {
      await tick();
      const from = files.BSS.bytes;
      const res = ownPatch ? await applyAnyPatch(from, ownPatch) : await applyPatches(from, (await loadSet()).patches);
      if (!res.ok) {
        for (const p of items) {
          const own = res.reasons.filter(r => r.startsWith(`${p.id}:`)).map(r => r.slice(p.id.length + 2));
          dispatch({ type: "patch", id: p.id, ok: false, detail: own.length ? own.join(" ") : t("patcher.patch.waiting") });
        }
        throw new Error(t("patcher.esx.patch.failed", { reasons: res.reasons.join(" ") }));
      }
      for (const p of items) {
        const n = res.spans.filter(s => s.patch === p.id).length;
        dispatch({ type: "patch", id: p.id, ok: true, detail: n === 1 ? t("patcher.patch.spots.one", { count: n }) : t("patcher.patch.spots.many", { count: n }) });
      }
      if (testChoice === "none") {
        passed = res.bytes;
        dispatch({ type: "untested" });
        goTo(3);
        return;
      }
      dispatch({ type: "checking" });
      await tick();
      // the ESX-1's service checks whole uploads (POST /firmware's form): the user's files, then the same with the copy
      const original = esxUpload(files);
      const copy = esxUpload({ ...files, BSS: { ...files.BSS, bytes: res.bytes } });
      // a copy checked before needs no run; otherwise the quick check (start and rescue paths) or the full one
      const report = (testChoice === "quick" ? await verifiedReport(original, copy, await loadVerified()) : null)
        ?? await emulator.check(original, copy, res.allow, res.allowCode, snapshot => { latest = snapshot; showProgress(); }, { quick: testChoice === "quick", foreign: isForeign(ownPatch), device: "esx" });
      if (report.ok) passed = res.bytes;
      dispatch({ type: "checked", report });
    } catch (e) {
      // the patching stopped, or the emulator did not run the check
      dispatch({ type: "error", message: e.message });
    }
  }

  run.addEventListener("click", patchAndCheck);

  /**
   * Whether `bss` carries the kill switch (data/patches/kill-switch-esx.json), by its bytes as the check looks: whichever
   * patch file put it there. False when the file cannot be read.
   */
  async function carriesKillSwitch(bss) {
    try {
      const res = await fetch(ESX_KILL_SWITCH_URL);
      return res.ok && (await patchesPresent(bss, [await res.json()]))[0].present;
    } catch {
      return false;
    }
  }

  /**
   * The guide once the file is saved: the root of the card, the only .BSS there, ND VerUp and what the display says. The
   * way out (STOP/CANCEL) only with the kill switch in the copy (`exit`): without it the key does nothing.
   */
  function buildDone(where, exit) {
    const file = () => el("code", { textContent: ESX_SYSTEM });
    done.replaceChildren(
      el("h2", { textContent: t(flow.original ? "patcher.done.original.title" : "patcher.esx.done.title") }),
      el("p", { id: "cee-patch-esx-saved" }, where ? tNodes("patcher.done.savedAt", { path: el("code", { textContent: where }) }) : [t("patcher.done.saved")]),
      el("ol", { className: "cee-patch-guide" }, [
        el("li", { id: "cee-patch-esx-guide-backup", textContent: t("patcher.esx.done.backup") }),
        el("li", { id: "cee-patch-esx-guide-bss" }, tNodes("patcher.esx.done.bss", { file: file() })),
        el("li", { textContent: t("patcher.esx.done.insert") }),
        el("li", { id: "cee-patch-esx-guide-verup", textContent: t("patcher.esx.done.verup") }),
        el("li", { textContent: t("patcher.esx.done.power") }),
        el("li", { id: "cee-patch-esx-guide-error", textContent: t("patcher.esx.done.error") }),
      ]),
      ...(exit ? [el("p", { className: "cee-patch-exit", id: "cee-patch-esx-exit" }, [el("strong", { textContent: t("patcher.done.exit.title") }), t("patcher.esx.done.exit")])] : []),
    );
  }

  download.addEventListener("click", async () => {
    if (!passed || !allowed(flow).download || saving) return;
    saveNote.hidden = true;
    saving = true;
    download.disabled = true;
    try {
      const out = await saveAs(passed, ESX_SYSTEM, { download: saveFile });
      if (!out.saved) {
        saveNote.textContent = t("patcher.save.cancelled");
        saveNote.hidden = false;
        return;
      }
      const exit = !flow.original && await carriesKillSwitch(passed);
      dispatch({ type: "downloaded" });
      buildDone(out.where, exit);
    } catch (e) {
      toast(e?.message ?? String(e), "error");
    } finally {
      saving = false;
      render();
    }
  });

  function showHint() {
    hint?.remove();
    document.getElementById("cee-patch-hint")?.remove();
    const close = el("button", { type: "button", className: "btn icon", id: "cee-patch-hint-close", ariaLabel: t("patcher.hint.close"), title: t("patcher.hint.close") }, [icon("x")]);
    hint = el("div", { className: "cee-patch-hint", id: "cee-patch-hint", role: "note" }, [el("p", { textContent: t("patcher.esx.hint") }), close]);
    close.addEventListener("click", () => { hint.remove(); hint = null; });
    document.getElementById("cee-area-emu").prepend(hint);
  }

  // The update test: the user's own files in the emulator, the copy alone as SYSTEM.BSS on its card, the ESX-1 off; the
  // person holds PATTERN and STEP EDIT on the drawing and switches it on.
  afraid.addEventListener("click", async () => {
    if (!passed || !allowed(flow).test || flow.original) return;
    afraid.disabled = true;
    try {
      await emulator.rehearseEsxUpdate(files, passed);
      showHint();
      show("emu");
    } catch (e) {
      toast(e.message, "error");
    } finally {
      afraid.disabled = !allowed(flow).test;
    }
  });

  return {
    node,
    /** Shows the way at its goal page; BLECH-ESX is asked for once, "Neuste Version" comes when it loads. */
    open() {
      node.hidden = false;
      goTo(-1);
      loadSet().then(() => render());
    },
    close() {
      node.hidden = true;
    },
  };
}
