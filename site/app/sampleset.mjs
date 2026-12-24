/**
 * The Samples page: the samples on the card (KORG/<folder>/Sample/e2sSample.all), listed, added and removed. The file comes
 * from a card reader or from the connected Electribe over USB (src/usb-sample-file.mjs). Changes are staged and written in one
 * go; a sample can move to another slot, what is removed leaves no gap (src/sample-file.mjs).
 */
import { beginTransfer } from "./analytics-transfer.mjs";
import { el } from "./fields.mjs";
import { stateText } from "./state.mjs";
import { toastFor } from "./toast.mjs";
import { saveFile } from "./save-file.mjs";
import { parseSampleFile, planChange, applyPlan, entryFromWav, freeSlot, cleanSampleName, blueLoad, wavChunks, SampleFileError, FIRST_USER, LAST_USER, BLUE_MAX } from "../../src/sample-file.mjs";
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
/** The blue Electribe 2 (model byte 0x23 in the search reply) loads less of the same file than the red (blueLoad). */
const BLUE_MODEL = 0x23;
const SKIP = { slot: "sampleset.blue.skip.slot", format: "sampleset.blue.skip.format", room: "sampleset.blue.skip.room", max: "sampleset.blue.skip.max" };
const format = s => t("sampleset.format", { rate: number(s.rate / 1000, { useGrouping: false }), bits: s.bits, channels: s.channels === 2 ? t("sampleset.stereo") : t("sampleset.mono") });

export function samplesFilePage(root, { device = null } = {}) {
  let source = "file";
  let busy = false;
  let base = null;
  let parsed = null;
  let removed = new Set();
  let added = [];
  /** Samples of the file that go to another slot: old slot, new slot. */
  let moved = new Map();
  /** The slot of the row whose move field is open. */
  let moving = null;
  /** A blue Electribe is connected: the list says what it will not load. */
  let blue = false;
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
  const blueSummary = el("p", { className: "muted", id: "cee-sf-blue-summary" });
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
  root.replaceChildren(el("div", { className: "actions" }, [fromDevice, download]), dropzone(pick, "sampleset.drop.drag", "sampleset.drop.hint"), intro, wavZone, optimize.node, loopBar, loop.node, job, summary, blueSummary, list, actions);

  /** A new entry out of the WAV as dropped; the WAV is kept, a blue that connects later takes no optimized one. */
  function addedEntry(wav, slot, name, wantOptimize = false) {
    let source = wav;
    let tune;
    let skip = null;
    if (wantOptimize && !blue) {
      try { ({ wav: source, tune } = optimizeWav(deep(wav) ? entryFromWav(wav, slot, name) : wav)); } catch (e) { if (!(e instanceof OptimizeSkip)) throw e; skip = e.reason; }
    }
    const bytes = entryFromWav(source, slot, name, { tune });
    const probe = parseSampleFile(entryAsFile(bytes, slot)).samples[0];
    return { slot, name, wav, optimize: wantOptimize, skip, bytes, rate: probe.rate, bits: probe.bits, channels: probe.channels, frames: probe.frames, tagNo: probe.tagNo, layout: probe.layout, dataSize: probe.dataSize };
  }

  /** Adds one WAV as a new sample in the first free slot; false when it is refused, null when no slot is left. */
  function addWav(wav, fileName, wantOptimize = false) {
    const slot = freeSlot(taken());
    if (slot === null) { toast(t("sampleset.full", { first: FIRST_USER + 1, last: LAST_USER + 1 }), "error"); return null; }
    try {
      const name = cleanSampleName(fileName.replace(/\.wav$/i, "")) || `Sample${slot + 1}`;
      const entry = addedEntry(wav, slot, name, wantOptimize);
      added.push(entry);
      if (entry.skip) toast(t(entry.skip === "tune" ? "optimizer.skipTune" : "optimizer.skipBits", { name: fileName }), "info");
      return true;
    } catch (e) {
      toast(t("sampleset.rejected", { name: fileName, error: e.message }), "error");
      return false;
    }
  }

  const taken = () => new Set([...parsed.samples.filter(s => !removed.has(s.slot)).map(s => moved.get(s.slot) ?? s.slot), ...added.map(a => a.slot)]);
  const dirty = () => removed.size > 0 || moved.size > 0 || added.length > 0;
  const change = () => planChange(base, parsed, { remove: removed, renumber: moved, add: added.map(a => ({ slot: a.slot, bytes: a.bytes })) });
  const discard = () => { removed = new Set(); moved = new Map(); added = []; moving = null; };

  /** Whether a sample can go to `slot`; says why not. */
  function slotFree(slot) {
    if (!taken().has(slot)) return true;
    toast(t("samplefile.slotTaken", { slot: slot + 1 }), "error");
    return false;
  }

  /** Puts the sample of a row on another slot, or says why that slot does not take it. */
  function moveTo(row, slot) {
    if (!Number.isInteger(slot)) { toast(t("sampleset.move.slot", { first: FIRST_USER + 1, last: LAST_USER + 1 }), "error"); return; }
    if (slot < FIRST_USER || slot > LAST_USER) { toast(t("samplefile.slotRange", { slot: slot + 1 }), "error"); return; }
    if (slot !== row.slot) {
      if (!slotFree(slot)) return;
      if (row.state === "new") added = added.map(a => (a.slot === row.slot ? addedEntry(a.wav, slot, a.name, a.optimize) : a));
      else if (slot === row.was) moved.delete(row.was);
      else moved.set(row.was, slot);
    }
    moving = null;
    render();
    list.querySelector(`[data-move="${slot + 1}"]`)?.focus();
  }

  /** The field for the new slot in a row, with the first free slot in it. */
  function moveForm(row) {
    const input = el("input", { type: "number", className: "input cee-num", min: FIRST_USER + 1, max: LAST_USER + 1, step: 1, value: String((freeSlot(taken()) ?? row.slot) + 1) });
    input.setAttribute("aria-label", t("sampleset.move.slot", { first: FIRST_USER + 1, last: LAST_USER + 1 }));
    const form = el("form", { className: "ui-row-actions cee-sf-move", noValidate: true }, [
      input,
      el("button", { type: "submit", className: "btn sm cee-primary", textContent: t("sampleset.move") }),
      el("button", { type: "button", className: "btn sm", textContent: t("common.cancel"), onclick: () => { moving = null; render(); } }),
    ]);
    form.addEventListener("submit", e => { e.preventDefault(); moveTo(row, input.valueAsNumber - 1); });
    return form;
  }

  const session = () => (device?.session && !device.session.sender.disconnected ? device.session : null);

  function render() {
    list.replaceChildren();
    blueSummary.hidden = !blue || !parsed;
    fromDevice.disabled = download.disabled = busy || !session();
    pick.disabled = busy;
    wavs.disabled = !parsed || busy;
    wavZone.hidden = optimize.node.hidden = actions.hidden = loopBar.hidden = !parsed;
    optimize.blue(blue);
    loop.blue(blue);
    if (!parsed) loop.close();
    save.textContent = source === "device" ? t("sampleset.device.write") : t("common.save");
    save.disabled = reset.disabled = !dirty() || busy;
    list.hidden = !parsed?.samples.length && !added.length;
    if (!parsed) { summary.textContent = ""; return; }
    const kept = parsed.samples.filter(s => !removed.has(s.slot));
    const plan = change();
    summary.textContent = (dirty() ? t("sampleset.summary.changed", { count: kept.length + added.length, size: size(plan.size), before: size(parsed.size) }) : t("sampleset.summary", { count: kept.length + added.length, size: size(plan.size) }));
    const rows = [
      ...parsed.samples.map(s => ({ ...s, was: s.slot, slot: moved.get(s.slot) ?? s.slot, state: removed.has(s.slot) ? "removed" : moved.has(s.slot) ? "moved" : "kept" })),
      ...added.map(a => ({ slot: a.slot, name: a.name, rate: a.rate, bits: a.bits, channels: a.channels, frames: a.frames, tagNo: a.tagNo, layout: a.layout, dataSize: a.dataSize, length: a.bytes.length, problem: null, state: "new" })),
    ].sort((a, b) => a.slot - b.slot);
    const load = blue ? blueLoad(rows.filter(r => r.state !== "removed")) : null;
    if (load) blueSummary.textContent = t("sampleset.blue.summary", { loaded: load.loaded, count: kept.length + added.length, free: size(Math.max(0, load.room - load.used)) });
    for (const s of rows) {
      const skip = s.problem || s.state === "removed" ? undefined : load?.skip.get(s.slot);
      const button = el("button", { type: "button", className: "btn sm", textContent: s.state === "removed" ? t("sampleset.keep") : t("common.remove"), disabled: busy });
      button.dataset.slot = String(s.slot + 1);
      button.addEventListener("click", () => {
        if (s.state === "new") added = added.filter(a => a.slot !== s.slot);
        else if (removed.has(s.was)) { if (!slotFree(s.was)) return; removed.delete(s.was); }
        else { moved.delete(s.was); removed.add(s.was); }
        moving = null;
        render();
      });
      let move = null;
      if (s.state === "moved") move = el("button", { type: "button", className: "btn sm", textContent: t("sampleset.move.undo", { slot: s.was + 1 }), disabled: busy, onclick: () => { if (slotFree(s.was)) { moved.delete(s.was); render(); } } });
      else if (s.state === "new" || (s.state === "kept" && s.record)) move = el("button", { type: "button", className: "btn sm", textContent: t("sampleset.move"), disabled: busy, onclick: () => { moving = s.slot; render(); list.querySelector(".cee-sf-move input")?.select(); } });
      if (move) move.dataset.move = String(s.slot + 1);
      const row = el("li", { className: "ui-row cee-sf-row" }, [
        el("span", { className: "ui-row-icon cee-sf-nr", textContent: String(s.slot + 1) }),
        el("span", { className: "ui-row-text" }, [
          el("span", { className: "ui-row-title cee-sf-name", textContent: s.name || t("sampleset.noName") }),
          s.problem ? null : el("span", { className: "ui-row-meta", textContent: `${format(s)}, ${seconds(s)}, ${size(s.length)}` }),
          skip ? el("span", { className: "ui-row-meta cee-sf-skip", textContent: t(SKIP[skip], { max: BLUE_MAX, first: FIRST_USER + 1 }) }) : null,
          s.state === "moved" ? el("span", { className: "ui-row-meta cee-sf-patterns", textContent: t("sampleset.moved.patterns", { from: s.was + 1, to: s.slot + 1 }) }) : null,
        ]),
        moving === s.slot && move && !busy ? moveForm(s) : el("div", { className: "ui-row-actions" }, [
          s.problem ? stateText("error", s.problem) : s.state === "removed" ? stateText("warn", t("sampleset.removing")) : s.state === "new" ? stateText("ok", t("sampleset.new")) : s.state === "moved" ? stateText("ok", t("sampleset.moved")) : null,
          move,
          button,
        ]),
      ]);
      row.dataset.state = s.state;
      list.append(row);
    }
  }

  function load(bytes) {
    source = "file";
    base = bytes;
    parsed = parseSampleFile(bytes);
    discard();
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
      base = got.header;
      parsed = got.parsed;
      discard();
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
    const plan = change();
    const rebuild = needsCompaction(parsed, plan);
    const finish = beginTransfer({ feature: "sample_set", route: "usb" });
    const yes = await window.ui?.confirm({
      title: t("sampleset.device.confirm.title"),
      text: t("sampleset.device.confirm.text", { added: added.length, removed: removed.size, moved: moved.size, rebuild: rebuild ? t("sampleset.device.confirm.rebuild") : "", restart: restart() }),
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
    const out = applyPlan(base, change());
    saveFile(out, "e2sSample.all", { analytics: { feature: "sample_set" }, note: restart() });
    load(out);
  });
  reset.addEventListener("click", () => { discard(); render(); });
  /** A connected Electribe says which one it is: the blue's search reply carries model 0x23. */
  const sessionChanged = () => {
    const connected = session()?.device?.model === BLUE_MODEL;
    if (connected !== blue) {
      blue = connected;
      added = added.map(a => addedEntry(a.wav, a.slot, a.name, a.optimize));
    }
    render();
  };
  sessionChanged();
  return { sessionChanged };
}

/** Whether a WAV has more than 16 bits. */
function deep(wav) {
  const fmt = wavChunks(wav).fmt;
  return fmt?.size >= 16 && wav[fmt.at + 14] === 24;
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
