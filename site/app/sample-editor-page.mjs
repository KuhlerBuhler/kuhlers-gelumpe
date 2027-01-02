/**
 * The page Editor: a sound goes in, is cut and shaped on its waveform (sound-editor.mjs) and saved wherever it is needed.
 */
import { el } from "./fields.mjs";
import { t } from "./i18n.mjs";
import { iconButton } from "./controls.mjs";
import { toastFor } from "./toast.mjs";
import { dropzoneClear } from "./dropzone-clear.mjs";
import { secondsText } from "./sound-save.mjs";
import { soundEditor, soundJob } from "./sound-editor.mjs";
import { beginOperation } from "./analytics-transfer.mjs";
import { toWav16 } from "../../src/loop-cut.mjs";
import { NAME_MAX } from "../../src/sample-file.mjs";

const toast = toastFor("h:wavs");
export const RATE = 48000;
const MAX_SECONDS = 600;
const plainName = file => file.replace(/\.[^.]*$/, "");

/** The file as one or two channels at 48 kHz, null when it is too long. */
export async function decodeFile(file) {
  const Offline = globalThis.OfflineAudioContext ?? globalThis.webkitOfflineAudioContext;
  const sound = await new Offline(2, 1, RATE).decodeAudioData(await file.arrayBuffer());
  if (sound.duration > MAX_SECONDS) return null;
  return Array.from({ length: Math.min(2, sound.numberOfChannels) }, (_, c) => sound.getChannelData(c));
}

/**
 * @param {HTMLElement} root
 * @param {{ save: ReturnType<import("./sound-save.mjs").soundSaver> }} options
 * @returns {{ select: (on: boolean) => void, open: (file: File, options?: { bpm?: number|null }) => Promise<void> }}
 *   select: whether the page is the open one; open: takes a sound of another page
 */
export function sampleEditorPage(root, { save, toStems }) {
  let shown = false;
  let fileName = "";
  /** The file that is being looked at; a newer one makes the older run end without a result. */
  let token = null;

  // ---- The parts of the page ---------------------------------------------------------------
  const pick = el("input", { type: "file", className: "ui-dropzone-input", id: "cee-edit-file", accept: "audio/*" });
  const zone = el("label", { className: "ui-dropzone" }, [
    pick,
    el("span", { className: "ui-dropzone-title" }, [el("span", { className: "ui-dropzone-drag", textContent: t("loop.drop.drag") }), t("common.pick")]),
    el("span", { className: "ui-dropzone-hint", textContent: t("loop.drop.hint") }),
    el("span", { className: "ui-dropzone-files" }),
  ]);
  const pickZone = el("div", {}, zone);
  dropzoneClear(pick);

  const job = soundJob("cee-edit-job");
  const editor = soundEditor({ id: "cee-edit", job, active: () => shown && !document.querySelector("dialog[open]"), actions: toStems ? [[t("stems.open"), () => toStems(new File([toWav16(editor.channels, RATE)], `${plainName(fileName)}.wav`, { type: "audio/wav" }))]] : [] });
  const title = el("h1", { className: "cee-home-title cee-loop-name", id: "cee-edit-name" });
  const other = iconButton("cee-edit-other", "swap", t("backup.other"));
  other.addEventListener("click", () => pick.click());
  const head = el("div", {}, [title, other]);
  // Without a sound the title would repeat the page name of the navbar.
  const showName = name => { title.textContent = name || t("plugins.page.editor"); head.className = name ? "cee-loop-head" : "ui-sr-only"; other.hidden = !name; };

  const saveButton = el("button", { type: "button", className: "btn cee-primary", id: "cee-edit-save", textContent: t("common.save"), onclick: () => void saveSound() });
  const result = el("div", { className: "cee-sec" }, [editor.node, el("div", { className: "actions" }, saveButton)]);
  const showResult = on => { result.hidden = editor.node.hidden = !on; };
  showResult(false);
  showName("");
  root.replaceChildren(el("div", { className: "cee-sec" }, [head, pickZone, job.node, result]));

  // ---- Files -------------------------------------------------------------------------------
  async function mayDrop() {
    return !editor.dirty || !!await window.ui?.confirm({ title: t("card.discard.title"), text: t("editor.discard"), confirmLabel: t("card.discard.confirm"), danger: true });
  }

  /** bpm: the tempo of the song a track comes from. */
  async function open(file, { bpm = null } = {}) {
    if (!await mayDrop()) return;
    editor.halt();
    const finish = beginOperation("sample_editor", "open");
    const mine = token = {};
    const say = (text, percent) => job.show(t("loop.analysing"), text, percent);
    const fail = text => { job.node.hidden = true; pickZone.hidden = !!fileName; showResult(!!fileName); showName(fileName); finish("error"); toast(text, "error"); };
    pickZone.hidden = true;
    showResult(false);
    job.node.hidden = false;
    showName(file.name);
    say(t("loop.step.read"));
    let sound;
    try { sound = await decodeFile(file); } catch { sound = undefined; }
    if (token !== mine) { finish("cancelled"); return; }
    if (!sound?.[0]?.length && sound !== null) { fail(t("loop.unreadable", { name: file.name })); return; }
    if (sound === null) { fail(t("loop.tooLong")); return; }
    if (!await editor.load(sound, { rate: RATE, bpm, say })) { finish("cancelled"); return; }
    finish("success");
    fileName = file.name;
    job.node.hidden = true;
    showResult(true);
  }
  pick.addEventListener("change", () => {
    const file = pick.files?.[0];
    pick.value = "";
    if (file) void open(file);
  });

  async function saveSound() {
    editor.stop();
    const name = plainName(fileName);
    const { channels, picked, bpm } = editor;
    const length = channels[0].length;
    const parts = [{ id: "all", label: t("editor.save.all", { length: secondsText(length / RATE) }), name: name.slice(0, NAME_MAX), frames: length, channels: channels.length, sound: () => channels }];
    if (picked) {
      const ending = editor.looping() && bpm ? `_${Math.round(bpm)}` : "";
      const frames = picked.to - picked.from;
      const part = { id: "pick", label: t("editor.save.pick", { length: secondsText(frames / RATE) }), name: `${name.slice(0, NAME_MAX - ending.length)}${ending}`, frames, channels: channels.length, sound: editor.pickedSound };
      if (editor.looping()) parts.unshift(part); else parts.push(part);
    }
    if (await save({ rate: RATE, parts, bpm })) editor.saved();
  }

  return {
    open,
    select(on) {
      shown = on;
      if (!on) editor.stop();
    },
  };
}
