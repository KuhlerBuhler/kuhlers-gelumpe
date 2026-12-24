/**
 * The Samples page: the samples on the card (KORG/<folder>/Sample/e2sSample.all), listed, added and removed. The file comes
 * from a card reader or from the connected Electribe over USB (src/usb-sample-file.mjs). Changes are staged and written in one
 * go; what is removed leaves no gap (src/sample-file.mjs).
 */
import { beginTransfer } from "./analytics-transfer.mjs";
import { el } from "./fields.mjs";
import { stateText } from "./state.mjs";
import { toastFor } from "./toast.mjs";
import { saveFile } from "./save-file.mjs";
import { parseSampleFile, planChange, applyPlan, entryFromWav, freeSlot, cleanSampleName, blueLoad, blueNumber, wavChunks, SampleFileError, FIRST_USER, LAST_USER, BLUE_MAX } from "../../src/sample-file.mjs";
import { readDeviceSamples, downloadDeviceSamples, writeDeviceChange, needsCompaction, inspectTemp, finishTemp, discardTemp, SwapInterrupted } from "../../src/usb-sample-file.mjs";
import { t, tNodes } from "./i18n.mjs";
import { dropzoneClear } from "./dropzone-clear.mjs";
import { number } from "../../src/text.mjs";
import { loopPanel, optimizeSwitch } from "./loop-panel.mjs";
import { optimizeWav, OptimizeSkip } from "../../src/sample-optimize.mjs";
/** An error of this page opens Blechy at its topic (data/rescue.mjs). */
const toast = toastFor("h:wavs");

const restart = () => t("sampleset.restart");

const size = bytes => (bytes >= 1048576 ? `${number(Number((bytes / 1048576).toFixed(1)), { useGrouping: false, minimumFractionDigits: 1, maximumFractionDigits: 1 })} MB` : `${Math.max(1, Math.round(bytes / 1024))} KB`);
const seconds = s => `${s.frames && s.rate ? number(Number((s.frames / s.rate).toFixed(2)), { useGrouping: false, minimumFractionDigits: 2, maximumFractionDigits: 2 }) : "0"} s`;
/** The blue Electribe 2 (model byte 0x23 in the search reply) loads the file through the user samples patch, differently from the red. */
const BLUE_MODEL = 0x23;
const MODEL_KEY = "cee.sampleset.model";
const readModel = () => { try { return localStorage.getItem(MODEL_KEY) === "blue"; } catch { return false; } };
const writeModel = blue => { try { localStorage.setItem(MODEL_KEY, blue ? "blue" : "red"); } catch { /* blocked: the choice lasts this visit */ } };
/** Room as seconds of 16-bit mono at 48 kHz, the rate most samples have. */
const seconds48 = bytes => number(Math.floor(bytes / 96000), { useGrouping: false });
const SKIP = { slot: "sampleset.blue.skip.slot", format: "sampleset.blue.skip.format", room: "sampleset.blue.skip.room", max: "sampleset.blue.skip.max" };
const format = s => t("sampleset.format", { rate: number(s.rate / 1000, { useGrouping: false }), bits: s.bits, channels: s.channels === 2 ? t("sampleset.stereo") : t("sampleset.mono") });

export function samplesFilePage(root, { device = null } = {}) {
  let source = "file";               // "file" on the computer, "device" the one the Electribe reads, "card" a copy of it on the card
  let copy = null;                   // that copy: { path, read, write }
  let busy = false;
  let base = null;
  let parsed = null;
  let removed = new Set();
  let added = [];
  let blue = readModel();
  // Both files come in through the design's upload field (ui-dropzone): click to pick or drop on it.
  const dropzone = (input, drag, hint, onClear) => {
    el("label", { className: "ui-dropzone" }, [
      input,
      el("span", { className: "ui-dropzone-title" }, [el("span", { className: "ui-dropzone-drag", textContent: t(drag) }), t("common.pick")]),
      el("span", { className: "ui-dropzone-hint", textContent: t(hint) }),
      el("span", { className: "ui-dropzone-files" }),
    ]);
    return dropzoneClear(input, onClear).node;
  };
  const pick = el("input", { type: "file", className: "ui-dropzone-input", id: "cee-sf-file", accept: ".all,.ALL" });
  const wavs = el("input", { type: "file", className: "ui-dropzone-input", id: "cee-sf-wav", accept: ".wav,.WAV", multiple: true, disabled: true });
  const fromDevice = el("button", { type: "button", className: "btn cee-primary", id: "cee-sf-device", textContent: t("sampleset.device.read"), disabled: true, onclick: () => loadFromDevice() });
  const download = el("button", { type: "button", className: "btn", id: "cee-sf-download", textContent: t("sampleset.device.download"), disabled: true, onclick: () => downloadFromDevice() });
  const save = el("button", { type: "button", className: "btn cee-primary", id: "cee-sf-save", textContent: t("common.save"), disabled: true });
  const job = el("div", { className: "ui-job", id: "cee-sf-job", hidden: true });
  const reset = el("button", { type: "button", className: "btn", id: "cee-sf-reset", textContent: t("sampleset.reset"), disabled: true });
  const summary = el("p", { className: "muted", id: "cee-sf-summary", role: "status" });
  const list = el("ul", { className: "ui-list cee-sf-list", id: "cee-sf-list", hidden: true });
  const intro = el("p", { className: "cee-sf-intro" }, [
    ...tNodes("sampleset.intro", { path: el("code", { textContent: "KORG/…/Sample/e2sSample.all" }), restart: restart() }),
  ]);
  // Red or blue: the blue takes 16-bit samples only and has room for far fewer (tools/patch/user_samples.py), so what is
  // added is made 16-bit mono for it and the list says what it will load.
  const modelTabs = [["red", "patcher.device.red"], ["blue", "patcher.device.blue"]].map(([id, key]) => {
    const input = el("input", { type: "radio", name: "cee-sf-model", value: id, checked: (id === "blue") === blue, onchange: () => setModel(id === "blue") });
    return el("label", { className: "ui-segmented-option", id: `cee-sf-model-${id}` }, [input, el("span", { textContent: t(key) })]);
  });
  const modelSwitch = el("div", { className: "ui-segmented", role: "radiogroup", id: "cee-sf-model" }, modelTabs);
  modelSwitch.setAttribute("aria-label", t("sampleset.model"));
  const blueNote = el("p", { className: "muted", id: "cee-sf-blue-note" });
  const wavZone = dropzone(wavs, "sampleset.wav.drag", "sampleset.wav.hint", () => { added = []; render(); });
  const actions = el("div", { className: "actions" }, [save, reset]);
  // A track becomes a loop in the panel below; the loop is added like a WAV that was dropped.
  const loopFile = el("input", { type: "file", id: "cee-sf-loop-file", accept: "audio/*", hidden: true });
  const loopButton = el("button", { type: "button", className: "btn", id: "cee-sf-loop", textContent: t("loop.button"), onclick: () => loopFile.click() });
  const loop = loopPanel({ onApply: (wav, name, optimize) => { if (addWav(wav, name, optimize)) { render(); loop.close(); } } });
  const optimize = optimizeSwitch("cee-sf-optimize");
  const loopBar = el("div", { className: "actions" }, [loopButton, loopFile]);
  loopFile.addEventListener("change", () => {
    const file = loopFile.files?.[0];
    loopFile.value = "";
    if (file) loop.open(file);
  });
  root.replaceChildren(modelSwitch, el("div", { className: "actions" }, [fromDevice, download]), dropzone(pick, "sampleset.drop.drag", "sampleset.drop.hint"), intro, blueNote, wavZone, optimize.node, loopBar, loop.node, job, summary, list, actions);

  /** A new entry out of the WAV as dropped, made for the model chosen; the WAV is kept so a switch of the model can make it again. */
  function addedEntry(wav, slot, name, wantOptimize = false) {
    let source = wav;
    let tune;
    let skip = null;
    if (wantOptimize && !blue) {
      try { ({ wav: source, tune } = optimizeWav(wav)); } catch (e) { if (!(e instanceof OptimizeSkip)) throw e; skip = e.reason; }
    }
    const bytes = entryFromWav(source, slot, name, { blue, tune });
    const probe = parseSampleFile(entryAsFile(bytes, slot)).samples[0];
    return { slot, name, wav, optimize: wantOptimize, skip, bytes, rate: probe.rate, bits: probe.bits, channels: probe.channels, frames: probe.frames, tagNo: probe.tagNo, layout: probe.layout, dataSize: probe.dataSize };
  }

  /** Adds one WAV as a new sample in the first free slot; false when it is refused, null when no slot is left. */
  function addWav(wav, fileName, wantOptimize = false) {
    const slot = freeSlot(new Set([...taken(), ...added.map(a => a.slot)]));
    if (slot === null) { toast(t("sampleset.full", { first: FIRST_USER + 1, last: LAST_USER + 1 }), "error"); return null; }
    try {
      const name = cleanSampleName(fileName.replace(/\.wav$/i, "")) || `Sample${slot + 1}`;
      const entry = addedEntry(wav, slot, name, wantOptimize);
      added.push(entry);
      if (entry.skip) toast(t(entry.skip === "tune" ? "optimizer.skipTune" : "optimizer.skipBits", { name: fileName }), "info");
      const fmt = wavChunks(wav).fmt.at;
      const deep = wav[fmt + 14] !== 16 || wav[fmt + 2] !== 1;
      if (blue && deep) toast(t("sampleset.blue.converted", { name: fileName }), "info");
      else if (!blue && (entry.bits === 24 || entry.channels === 2)) toast(t("sampleset.unchecked", { name: fileName, bits: entry.bits }), "info");
      return true;
    } catch (e) {
      toast(t("sampleset.rejected", { name: fileName, error: e.message }), "error");
      return false;
    }
  }

  function setModel(to) {
    blue = to;
    writeModel(to);
    added = added.map(a => addedEntry(a.wav, a.slot, a.name, a.optimize));
    for (const input of modelSwitch.querySelectorAll("input")) input.checked = (input.value === "blue") === to;
    render();
  }

  const taken = () => new Set([...parsed.samples.filter(s => !removed.has(s.slot)).map(s => s.slot), ...added.map(a => a.slot)]);
  const dirty = () => removed.size > 0 || added.length > 0;

  const session = () => (device?.session && !device.session.sender.disconnected ? device.session : null);

  function render() {
    list.replaceChildren();
    blueNote.hidden = !blue;
    blueNote.textContent = blue ? t("sampleset.blue.note", { max: BLUE_MAX, first: FIRST_USER + 1, second: FIRST_USER + 2 }) : "";
    fromDevice.disabled = download.disabled = busy || !session();
    pick.disabled = busy;
    wavs.disabled = !parsed || busy;
    wavZone.hidden = optimize.node.hidden = actions.hidden = loopBar.hidden = !parsed;
    optimize.blue(blue);
    loop.blue(blue);
    if (!parsed) loop.close();
    save.textContent = source === "file" ? t("common.save") : t("sampleset.device.write");
    save.disabled = reset.disabled = !dirty() || busy;
    list.hidden = !parsed?.samples.length && !added.length;
    if (!parsed) { summary.textContent = ""; return; }
    const kept = parsed.samples.filter(s => !removed.has(s.slot));
    const plan = planChange(base, parsed, { remove: removed, add: added.map(a => ({ slot: a.slot, bytes: a.bytes })) });
    summary.textContent = (dirty() ? t("sampleset.summary.changed", { count: kept.length + added.length, size: size(plan.size), before: size(parsed.size) }) : t("sampleset.summary", { count: kept.length + added.length, size: size(plan.size) }));
    if (copy) summary.textContent = `${copy.path}: ${summary.textContent}`;
    const rows = [
      ...parsed.samples.map(s => ({ ...s, state: removed.has(s.slot) ? "removed" : "kept" })),
      ...added.map(a => ({ slot: a.slot, name: a.name, rate: a.rate, bits: a.bits, channels: a.channels, frames: a.frames, tagNo: a.tagNo, layout: a.layout, dataSize: a.dataSize, length: a.bytes.length, problem: null, state: "new" })),
    ].sort((a, b) => a.slot - b.slot);
    const load = blue ? blueLoad(rows.filter(r => r.state !== "removed")) : null;
    if (load) summary.textContent += ` ${t("sampleset.blue.summary", { loaded: load.loaded, max: BLUE_MAX, free: size(Math.max(0, load.room - load.used)), seconds: seconds48(Math.max(0, load.room - load.used)) })}`;
    for (const s of rows) {
      const button = el("button", { type: "button", className: "btn sm", textContent: s.state === "removed" ? t("sampleset.keep") : t("common.remove"), disabled: busy });
      button.dataset.slot = String(s.slot + 1);
      button.addEventListener("click", () => {
        if (s.state === "new") added = added.filter(a => a.slot !== s.slot);
        else if (removed.has(s.slot)) removed.delete(s.slot); else removed.add(s.slot);
        render();
      });
      const row = el("li", { className: "ui-row cee-sf-row" }, [
        el("span", { className: "ui-row-icon cee-sf-nr", textContent: String(s.slot + 1) }),
        el("span", { className: "ui-row-text" }, [
          el("span", { className: "ui-row-title cee-sf-name", textContent: s.name || t("sampleset.noName") }),
          s.problem ? null : el("span", { className: "ui-row-meta", textContent: `${load && s.state !== "removed" && !load.skip.has(s.slot) ? `[User] ${blueNumber(s.slot)}, ` : ""}${format(s)}, ${seconds(s)}, ${size(s.length)}` }),
        ]),
        el("div", { className: "ui-row-actions" }, [
          s.problem ? stateText("error", s.problem) : s.state === "removed" ? stateText("warn", t("sampleset.removing")) : load?.skip.has(s.slot) ? stateText("warn", t(SKIP[load.skip.get(s.slot)], { max: BLUE_MAX, first: FIRST_USER + 1 })) : s.state === "new" ? stateText("ok", t("sampleset.new")) : null,
          button,
        ]),
      ]);
      row.dataset.state = s.state;
      list.append(row);
    }
  }

  function load(bytes, from = null) {
    parsed = parseSampleFile(bytes);
    source = from ? "card" : "file";
    copy = from;
    base = bytes;
    removed = new Set();
    added = [];
    render();
  }

  /** The progress of a running job in the page: its phase and how far it is; `cancel` adds a button that stops it. */
  function progress(name, cancel) {
    job.hidden = false;
    const bar = el("div", { className: "ui-progress", role: "progressbar" }, [el("span", { className: "ui-progress-bar" })]);
    bar.setAttribute("aria-valuemin", "0");
    bar.setAttribute("aria-valuemax", "100");
    const meta = el("span", { className: "ui-job-meta" });
    const stop = cancel ? el("div", { className: "ui-job-actions" }, el("button", { type: "button", className: "btn", id: "cee-sf-cancel", textContent: t("common.cancel"), onclick: cancel })) : null;
    job.replaceChildren(el("div", { className: "ui-job-head" }, [el("span", { className: "ui-job-name", textContent: name }), stop]), bar, meta);
    return {
      step(phase, done, total) { window.ui?.setProgress(bar, total ? Math.round((done / total) * 100) : 0, name); meta.textContent = phase; },
      end() { job.hidden = true; job.replaceChildren(); },
    };
  }

  /**
   * Runs `work` with the buttons held; a thrown error becomes a toast, a cancel through `stop` a short note. The session is
   * reserved meanwhile: the sidebar's LED and display reads keep away, and one that is running is waited for instead of refusing.
   */
  async function busyWith(name, work, stop) {
    busy = true;
    render();
    const release = session()?.reserve({ wait: true }) ?? (() => {});
    const p = progress(name, stop && (() => stop.abort()));
    try { return await work(p); }
    catch (e) {
      if (stop?.signal.aborted) { toast(t("common.aborted"), "info"); return undefined; }
      toast(e instanceof SampleFileError || e instanceof SwapInterrupted ? e.message : `${name}: ${e.message}`, "error");
      return undefined;
    } finally {
      release();
      p.end();
      busy = false;
      render();
    }
  }

  /** Reads the list from the Electribe. A temp file of an interrupted swap is dealt with first. */
  async function loadFromDevice() {
    const s = session();
    if (!s) return;
    await busyWith(t("sampleset.device.reading"), async p => {
      let got = await readDeviceSamples(s, (done, total) => p.step(t("sampleset.device.readStep", { done, total }), done, total));
      if (got.temp) {
        const state = await inspectTemp(s);
        if (state === "finished") {
          const yes = await window.ui?.confirm({ title: t("sampleset.temp.finished.title"), text: t("sampleset.temp.finished.text"), confirmLabel: t("sampleset.temp.finished.confirm") });
          if (yes) {
            await finishTemp(s, q => p.step(q.phase, q.done, q.total));
            toast(t("sampleset.temp.finishedDone", { restart: restart() }), "ok");
            got = await readDeviceSamples(s);
          } else toast(t("sampleset.temp.kept"), "info");
        } else if (state === "broken") {
          const yes = await window.ui?.confirm({ title: t("sampleset.temp.broken.title"), text: t("sampleset.temp.broken.text"), confirmLabel: t("sampleset.temp.broken.confirm"), danger: true });
          if (yes) await discardTemp(s);
        }
      }
      source = "device";
      copy = null;
      base = got.header;
      parsed = got.parsed;
      removed = new Set();
      added = [];
      toast(t("sampleset.device.read.done", { count: parsed.samples.length }), "ok");
    });
  }

  /** The whole sample file of the card as a file on the computer, checked block by block and as a whole before it is saved. */
  async function downloadFromDevice() {
    const s = session();
    if (!s) return;
    const stop = new AbortController();
    const got = await busyWith(t("sampleset.device.downloading"), p => downloadDeviceSamples(s, (done, total) => p.step(t("sampleset.device.downloadStep", { done: size(done), total: size(total) }), done, total), stop.signal), stop);
    if (got === null) { toast(t("sampleset.device.downloadNone"), "info"); return; }
    if (!got) return;
    const broken = got.parsed.samples.filter(x => x.problem).length;
    if (broken) toast(t("sampleset.device.downloadProblems", { count: broken }), "info", { stay: true });
    saveFile(got.bytes, "e2sSample.all", { analytics: { feature: "sample_set" } });
  }

  async function saveToDevice() {
    const s = session();
    if (!s) { toast(t("sampleset.device.gone"), "error"); return; }
    const plan = planChange(base, parsed, { remove: removed, add: added.map(a => ({ slot: a.slot, bytes: a.bytes })) });
    const rebuild = needsCompaction(parsed, plan);
    const finish = beginTransfer({ feature: "sample_set", route: "usb" });
    const yes = await window.ui?.confirm({
      title: t("sampleset.device.confirm.title"),
      text: t("sampleset.device.confirm.text", { added: added.length, removed: removed.size, rebuild: rebuild ? t("sampleset.device.confirm.rebuild") : "", restart: restart() }),
      confirmLabel: t("sampleset.device.confirm.label"),
    });
    if (!yes) { finish("cancelled"); return; }
    const ok = await busyWith(t("sampleset.device.write"), async p => {
      await writeDeviceChange(s, parsed, plan, q => p.step(q.phase, q.done, q.total));
      return true;
    });
    finish(ok ? "success" : "error");
    if (ok) {
      toast(t("sampleset.device.written", { restart: restart() }), "ok");
      await loadFromDevice();
    } else if (session()) await loadFromDevice();
  }

  /** Writes the changed copy back to its place on the card. */
  async function saveToCard() {
    if (!session()) { toast(t("sampleset.device.gone"), "error"); return; }
    const to = copy;
    const out = applyPlan(base, planChange(base, parsed, { remove: removed, add: added.map(a => ({ slot: a.slot, bytes: a.bytes })) }));
    if (!(await window.ui?.confirm({ title: t("card.changed.title", { name: to.path }), text: t("card.replace.text"), confirmLabel: t("sampleset.device.confirm.label") }))) return;
    const stop = new AbortController();
    const ok = await busyWith(t("sampleset.device.write"), async p => {
      await to.write(session(), out, (done, total) => p.step(t("card.step", { done: size(done), total: size(total) }), done, total), stop.signal);
      return true;
    }, stop);
    if (!ok) return;
    load(out, to);
    toast(t("card.written", { name: to.path }), "ok");
  }

  /**
   * Shows a sample file of the card: `from` is a copy, null the file the device reads. Asks before changes to another file are lost.
   * @returns {Promise<boolean>} whether this page has something to show for it
   */
  async function openFromCard(from) {
    if (busy) return true;
    if (dirty()) {
      if (from ? copy?.path === from.path : source === "device") return true;
      if (!(await window.ui?.confirm({ title: t("card.discard.title"), text: t("card.discard.text"), confirmLabel: t("card.discard.confirm"), danger: true }))) return false;
    }
    if (!from) { void loadFromDevice(); return true; }
    const bytes = await from.read();
    if (!bytes) return false;
    try { load(bytes, from); }
    catch (e) { toast(e instanceof SampleFileError ? e.message : t("sampleset.unreadable", { error: e.message }), "error"); return false; }
    toast(t("sampleset.read", { name: from.path, count: parsed.samples.length }), "ok");
    return true;
  }

  pick.addEventListener("change", async () => {
    const file = pick.files?.[0];
    pick.value = "";
    if (!file) return;
    try {
      load(new Uint8Array(await file.arrayBuffer()));
      toast(t("sampleset.read", { name: file.name, count: parsed.samples.length }), "ok");
    } catch (e) {
      toast(e instanceof SampleFileError ? e.message : t("sampleset.unreadable", { error: e.message }), "error");
    }
  });

  wavs.addEventListener("change", async () => {
    const files = [...(wavs.files ?? [])];
    wavs.value = "";
    for (const file of files) {
      if (await addWav(new Uint8Array(await file.arrayBuffer()), file.name, optimize.input.checked) === null) break;
    }
    render();
  });

  save.addEventListener("click", () => {
    if (source === "device") { saveToDevice(); return; }
    if (source === "card") { saveToCard(); return; }
    const plan = planChange(base, parsed, { remove: removed, add: added.map(a => ({ slot: a.slot, bytes: a.bytes })) });
    const out = applyPlan(base, plan);
    saveFile(out, "e2sSample.all", { analytics: { feature: "sample_set" }, note: restart() });
    load(out);
  });
  reset.addEventListener("click", () => { removed = new Set(); added = []; render(); });
  /** A connected Electribe says which one it is: the blue's search reply carries model 0x23. */
  const sessionChanged = () => {
    const model = session()?.device?.model;
    if (model != null && (model === BLUE_MODEL) !== blue) setModel(model === BLUE_MODEL);
    else render();
  };
  sessionChanged();
  return { sessionChanged, openFromCard };
}

/** One entry as a file of its own, so the parser can read its facts. */
function entryAsFile(entry, slot) {
  const out = new Uint8Array(4096 + entry.length);
  out.set(new TextEncoder().encode("e2s sample all"), 0);
  out[14] = 0x1a;
  const at = 16 + 4 * slot;
  out[at] = 4096 & 255; out[at + 1] = 4096 >> 8;
  out.set(entry, 4096);
  return out;
}
