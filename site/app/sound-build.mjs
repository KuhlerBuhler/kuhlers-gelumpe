/** Building a new sample file from sounds of the catalog: every sound gets a slot, and those a pattern file plays keep the one they had. */
import { PatternFile, parseSinglePattern } from "../../src/pattern.mjs";
import { assignSlots, entryFor, movePlace, usedSlots } from "../../src/sample-catalog.mjs";
import { BLUE_MAX, FIRST_USER, LAST_USER, SAMPLE_MAX, applyPlan, blueLoad, emptySampleFile, parseSampleFile, planChange } from "../../src/sample-file.mjs";
import { iconButton } from "./controls.mjs";
import { el } from "./fields.mjs";
import { icon } from "./icons.mjs";
import { t } from "./i18n.mjs";
import { size } from "./job.mjs";
import { PLACE_SYMBOL, jobDialog, wayButtons } from "./job-dialog.mjs";
import { saveFile } from "./save-file.mjs";
import { cell, factsOf, line, searched, soundTable, soundVoice, titleOf } from "./sound-rows.mjs";
import { sayWritten, writePlan } from "./sound-save.mjs";
import { stateText } from "./state.mjs";
import { toastFor } from "./toast.mjs";

const toast = toastFor("h:wavs");
const PICKS = 50;
const memory = sound => sound.frames * sound.channels * 2;

/**
 * @param {{ root: HTMLElement, sounds: ReturnType<import("./my-sounds.mjs").mySounds>, add: ReturnType<import("./sound-import.mjs").soundImport>, setName: (set: object) => string,
 *   places: () => Promise<import("./sample-places.mjs").SamplePlace[]>, samples: { pending: Function, written: Function }, openSamples: () => void,
 *   restart: () => (() => Promise<void>)|null, close: () => void }} options
 */
export function soundBuild({ root, sounds, add, setName, places, samples, openSamples, restart, close }) {
  let all = [];
  let sets = [];
  let picked = new Set();
  /** The patterns the file is for: the name of their file and the slots they play. */
  let patterns = null;
  /** Sample files that fill the slots of the patterns, after the chosen one. */
  let fill = [];
  let list = [];
  let moved = new Map();
  let left = [];
  const voice = soundVoice({ read: sounds.read, onError: e => toast(e.message, "error") });

  const back = el("button", { type: "button", className: "btn", id: "cee-build-back", textContent: t("patcher.back"), onclick: () => { voice.stop(); close(); } });
  const save = el("button", { type: "button", className: "btn cee-primary", id: "cee-build-save", textContent: t("common.save"), onclick: () => { voice.stop(); void write(); } });
  const like = el("select", { className: "select", id: "cee-build-like", onchange: () => { fill = []; assign(); } });
  like.setAttribute("aria-label", t("sounds.slots"));
  const input = el("input", { type: "file", id: "cee-build-pattern-file", accept: ".e2sallpat,.e2spat,.e2allpat,.e2pat", hidden: true, onchange: async () => {
    const file = input.files?.[0];
    input.value = "";
    if (!file) return;
    try {
      const bytes = new Uint8Array(await file.arrayBuffer());
      const one = bytes.length === 0x100 + 0x4000;
      const parsed = one ? null : PatternFile.parse(bytes, { blue: true });
      patterns = { name: file.name, used: usedSlots(one ? [parseSinglePattern(bytes)] : Array.from({ length: parsed.count }, (_, i) => parsed.pattern(i + 1))) };
      assign();
    } catch (e) { toast(e?.message ?? String(e), "error"); }
  } });
  const pattern = el("button", { type: "button", className: "btn", id: "cee-build-pattern", onclick: () => { if (patterns) { patterns = null; fill = []; assign(); } else input.click(); } });
  const roomText = el("span");
  const count = el("span", { id: "cee-build-count", role: "status" });
  const meter = el("div", { className: "ui-meter" });
  meter.dataset.size = "lg";
  const notes = el("div", { className: "cee-sf-skips", id: "cee-build-notes" });
  const { table, body } = soundTable("cee-build-list", [["nr", t("sampleset.col.slot")], ["hear", null], ["wave", t("sampleset.col.wave")], ["name", t("sampleset.col.name")], ["facts", t("sounds.col.facts")]]);
  const page = el("div", { className: "cee-sec", id: "cee-build" }, [
    el("div", { className: "ui-section-head" }, el("h1", { className: "cee-home-title", textContent: t("sounds.build") })),
    el("div", { className: "actions" }, [back, save]),
    el("div", { className: "cee-sf-tool-row" }, [like, pattern, input]),
    el("div", { className: "cee-sf-room" }, [el("div", { className: "cee-sf-room-text" }, [count, roomText]), meter, notes]),
    table,
  ]);

  const used = () => patterns?.used ?? new Map();
  const gaps = () => [...used().keys()].filter(slot => !list.some(p => p.slot === slot)).sort((a, b) => a - b);

  function assign() {
    const given = assignSlots(all, picked, { keep: like.value !== "", sets: [...(like.value ? [Number(like.value)] : []), ...fill], used: used() });
    list = given.places;
    left = given.left;
    moved = new Map(given.moved.map(m => [m.to, m.from]));
    render();
  }

  /** The window that puts a sound of the catalog on an empty slot. */
  function choose(slot) {
    const job = jobDialog({ id: "cee-build-choose", title: t("editor.slot.at", { slot: slot + 1 }), toast });
    const hits = el("ul", { className: "cee-cat-hits" });
    const search = el("input", { type: "search", className: "input", placeholder: t("sounds.search"), ariaLabel: t("sounds.search"), spellcheck: false, autocomplete: "off", oninput: show });
    function show() {
      hits.replaceChildren(...all.filter(searched(search.value)).slice(0, PICKS).map(sound => el("li", {}, el("button", { type: "button", className: "btn", onclick: () => {
        list = [...list.filter(p => p.sound.id !== sound.id), { sound, origin: null, slot }].sort((a, b) => a.slot - b.slot);
        job.dialog.close();
        render();
      } }, [el("span", { textContent: titleOf(sound) }), el("span", { className: "muted", textContent: factsOf(sound).join(", ") })]))));
    }
    show();
    job.page([search, hits]);
    void job.open();
    search.focus();
  }

  const playedBy = slot => { const by = used().get(slot); return by ? t("sounds.usedBy", { count: by.length }) : null; };

  function placeRow(place) {
    const { sound, slot } = place;
    const { button, canvas } = voice.controls(sound);
    const name = place.origin && sound.changed?.name === undefined ? place.origin.name || titleOf(sound) : titleOf(sound);
    const nr = el("input", { type: "number", className: "input", min: FIRST_USER + 1, max: LAST_USER + 1, step: 1, value: String(slot + 1), ariaLabel: `${t("sampleset.col.slot")}, ${name}`, onchange: () => {
      const next = movePlace(list, slot, nr.valueAsNumber - 1);
      if (next) { list = next; moved.delete(slot); } else toast(t("sampleset.move.slot", { first: FIRST_USER + 1, last: LAST_USER + 1 }), "error");
      render();
    } });
    const drop = iconButton("", "x", t("sounds.leaveOut", { name }));
    drop.addEventListener("click", () => { voice.stop(); list = list.filter(p => p !== place); render(); });
    const note = [moved.has(slot) ? t("sounds.moved", { slot: moved.get(slot) + 1 }) : null, playedBy(slot)].filter(Boolean).join(", ");
    return line("", [cell("nr", nr), cell("hear", button), cell("wave", canvas), cell("name", [el("span", { className: "cee-cat-name", textContent: name }), el("div", { className: "cee-sf-note", textContent: note })]), cell("facts", factsOf(sound).join(", ")), cell("menu-cell", drop)]);
  }
  function gapRow(slot) {
    const plus = iconButton("", "plus", t("sampleset.free.add", { slot: slot + 1 }));
    const row = line("cee-sf-free", [cell("nr", String(slot + 1)), cell("hear", plus), cell("name", [t("sampleset.free"), el("div", { className: "cee-sf-note", textContent: playedBy(slot) })])]);
    row.addEventListener("click", () => choose(slot));
    return row;
  }

  function render() {
    voice.stop();
    voice.clear();
    const open = gaps();
    const items = list.map(({ sound, slot }) => ({ slot, problem: null, bits: 16, channels: sound.channels, rate: sound.rate, frames: sound.frames }));
    const total = list.reduce((sum, p) => sum + memory(p.sound), 0);
    const blue = blueLoad(items);
    pattern.replaceChildren(...(patterns ? [icon("x"), el("span", { textContent: patterns.name })] : [t("sounds.patterns")]));
    pattern.title = pattern.ariaLabel = patterns ? t("sounds.patterns.drop", { name: patterns.name }) : t("sounds.patterns");
    count.textContent = t("sampleset.summary", { count: list.length });
    roomText.textContent = t(total > SAMPLE_MAX ? "sampleset.room.swap" : "sampleset.room", { used: size(total), total: size(SAMPLE_MAX) });
    window.ui?.setMeter(meter, Math.min(100, (total / SAMPLE_MAX) * 100), { label: t("sampleset.room.label"), valueText: roomText.textContent, warnAt: 90 });
    const fetch = el("button", { type: "button", className: "btn sm", id: "cee-build-fill", textContent: t("sounds.gaps.fill"), onclick: async () => {
      const set = await add.open({ only: new Set(open) });
      if (set === null) return;
      [all, sets] = await Promise.all([sounds.list(), sounds.sets()]);
      fill.push(set);
      assign();
    } });
    notes.replaceChildren(...[
      open.length ? el("div", { className: "cee-sf-skip" }, [stateText("warn", t("sounds.gaps", { count: open.length })), fetch]) : null,
      left.length ? stateText("warn", t("sounds.left", { count: left.length, max: LAST_USER - FIRST_USER + 1 })) : null,
      blue.skip.size ? el("p", { className: "muted", textContent: t("sounds.blue", { loaded: blue.loaded, count: list.length, max: BLUE_MAX }) }) : null,
    ].filter(Boolean));
    save.disabled = !list.length;
    body.replaceChildren(...[...list.map(p => [p.slot, () => placeRow(p)]), ...open.map(slot => [slot, () => gapRow(slot)])].sort((a, b) => a[0] - b[0]).map(([, row]) => row()));
    table.hidden = !body.children.length;
    voice.draw(list.map(p => p.sound));
  }

  /** The samples as entries of a sample file. */
  async function entries(step) {
    const out = [];
    for (const [i, place] of list.entries()) {
      step(titleOf(place.sound), i, list.length);
      out.push({ slot: place.slot, bytes: entryFor(place, await sounds.read(place.sound.id)) });
    }
    return out;
  }

  async function write() {
    const job = jobDialog({ id: "cee-build-to", title: t("editor.save.to"), toast });
    let there = [];
    const show = () => job.page([wayButtons([
      ...there.map(place => [place.kind, PLACE_SYMBOL[place.kind], place.name, () => void into(place)]),
      ["file", "download", t("sounds.file"), async () => {
        const made = await job.run(t("sounds.building"), async step => { const empty = emptySampleFile(); return applyPlan(empty, planChange(empty, parseSampleFile(empty), { add: await entries(step) })); });
        if (!made) { show(); return; }
        saveFile(made, "e2sSample.all", { type: "application/octet-stream", analytics: { feature: "sample_set" } });
        job.dialog.close();
      }],
    ])]);
    async function into(place) {
      if (samples.pending(place.root)) { job.dialog.close(); openSamples(); toast(t("sounds.pending"), "info"); return; }
      const release = place.reserve();
      try {
        const state = await job.run(t("editor.reading", { place: place.name }), step => place.open(step));
        if (!state) { show(); return; }
        // Samples below the user slots are no part of the catalog and stay as they are.
        const old = state.parsed.samples.filter(s => s.slot >= FIRST_USER && s.slot <= LAST_USER).map(s => s.slot);
        if (old.length && !await window.ui?.confirm({ title: t("sounds.replaceAll.title", { place: place.name }), text: t("sounds.replaceAll.text", { count: old.length }), confirmLabel: t("sounds.replaceAll.confirm"), danger: true })) { show(); return; }
        const plan = await job.run(t("sounds.building"), async step => planChange(state.header, state.parsed, { remove: old, add: await entries(step) }));
        if (!plan || !await writePlan({ place, state, plan, run: job.run, samples })) { show(); return; }
        job.dialog.close();
        await sayWritten({ place, restart, done: t("sounds.written", { count: list.length, place: place.name, restart: t("sampleset.restart") }), ask: t("sounds.restart.text") });
      } finally { release(); }
    }
    show();
    void job.open();
    void places().then(found => { there = found; if (job.dialog.querySelector("[data-way]")) show(); });
  }
  let width = 0;
  new ResizeObserver(() => { if (table.clientWidth !== width) { width = table.clientWidth; voice.draw(list.map(p => p.sound)); } }).observe(table);

  return {
    stop: voice.stop,
    /** @param {{ sounds: object[], sets: object[], picked: Set<number> }} what the catalog, and the ids of the sounds to build from */
    open(what) {
      ({ sounds: all, sets, picked } = what);
      patterns = null;
      fill = [];
      const from = new Map();
      for (const sound of all) if (picked.has(sound.id)) for (const { set, slot } of sound.origins) if (slot !== null) from.set(set, (from.get(set) ?? 0) + 1);
      const ordered = [...from].sort((a, b) => b[1] - a[1]).map(([id]) => sets.find(set => set.id === id));
      like.replaceChildren(...[...ordered.map(set => [set.id, t("sounds.slots.like", { name: setName(set) })]), ["", t("sounds.slots.new")]].map(([value, textContent]) => el("option", { value: String(value), textContent })));
      like.hidden = !ordered.length;
      root.replaceChildren(page);
      assign();
    },
  };
}
