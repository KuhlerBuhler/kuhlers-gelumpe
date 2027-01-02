/**
 * The page Sample Generator: what is picked, or a description, becomes a few sounds, made by a model on this device
 * (src-tauri/src/ai.rs). The newest ones stand below, all of them on a page of their own (sample-sounds.mjs).
 */
import { el } from "./fields.mjs";
import { t } from "./i18n.mjs";
import { icon } from "./icons.mjs";
import { toastFor } from "./toast.mjs";
import { aiError, aiResults } from "./ai-client.mjs";
import { progressSlot, stabilityLine, toolModel } from "./ai-models.mjs";
import { clock } from "./playback.mjs";
import { soundCards, soundsPage } from "./sample-sounds.mjs";
import { soundForm } from "./sound-form.mjs";
import { MODELS_FOR, kindOf } from "../../src/sound-words.mjs";
import { beginOperation } from "./analytics-transfer.mjs";

const toast = toastFor("h:wavs");
/** How many sounds one click makes: each comes out different. */
const TAKES = 4;
const MODELS = {
  "sound-sfx": { title: "soundai.sfx", text: "soundai.sfx.text" },
  "sound-music": { title: "soundai.music", text: "soundai.music.text" },
  "sound-medium": { title: "soundai.medium", text: "soundai.medium.text" },
};

/**
 * @param {HTMLElement} root
 * @param {{ client: ReturnType<import("./ai-client.mjs").aiClient>, all: HTMLElement, open: (id: "sample-ai" | "generated") => void, toEditor: (file: File) => void, toCatalog: (sound: { name: string, wav: Uint8Array }) => Promise<void> }} options all: where the page of all sounds goes; open: goes to one of the two pages; toEditor: opens a sound in the editor; toCatalog: asks for a catalog and puts it in
 */
export function sampleAiPage(root, { client, all, open, toEditor, toCatalog }) {
  let shown = null;

  /** The sounds one click asked for: the order, how many are done and when it began. Null when none are to come. */
  let batch = null;
  const model = toolModel(client, { tool: "samples", words: MODELS, toast, stability: true, suits: id => MODELS_FOR[form.mode].includes(id), onChange: draw });
  const go = el("button", { type: "submit", className: "btn cee-primary", id: "cee-sample-ai-go" }, [icon("sparkles"), el("span", { textContent: t("soundai.go") })]);
  const job = el("div", { className: "ui-job", id: "cee-sample-ai-job", hidden: true });
  const form = soundForm({ note: model.note, tools: [model.change, go], onPage: paged });
  const progress = progressSlot("samples", job, form.buttons);
  form.node.append(job);
  const list = el("ul", { className: "ui-card-grid cee-sounds", id: "cee-sample-ai-new" });
  const newest = el("div", { className: "cee-sec", id: "cee-sample-ai-newest", hidden: true }, [
    el("div", { className: "ui-section-head" }, [
      el("h2", { className: "ui-section-title", textContent: t("soundai.new") }),
      el("div", { className: "ui-section-actions" }, el("button", { type: "button", className: "btn sm", id: "cee-sample-ai-all", textContent: t("soundai.all"), onclick: () => open("generated") })),
    ]),
    list,
  ]);
  root.replaceChildren(el("div", { className: "cee-home cee-ai" }, [
    el("div", { className: "cee-sec" }, [el("h1", { className: "ui-sr-only", textContent: t("nav.sampleAi") }), form.node]),
    newest, stabilityLine(model.drop),
  ]));

  const options = {
    client, toast, toEditor, toCatalog,
    remove: id => results.remove(id),
    again(sound) {
      open("sample-ai");
      form.take(sound, false);
    },
    more(sound) {
      open("sample-ai");
      form.take(sound, true);
      generate();
    },
  };
  const cards = soundCards(list, { ...options, rest: () => go });
  const page = soundsPage(all, options);
  const results = aiResults(client, "samples", {
    show(sounds) {
      cards.show(sounds.filter((sound, i) => !i || (sound.batch && sound.batch === sounds[0].batch)));
      paged();
      page.show(sounds);
    },
    done() {
      if (!batch) return;
      batch.done++;
      if (batch.done < TAKES) { void next(batch); return; }
      batch.finish("success", batch.done);
      batch = null;
      draw();
      if (shown !== "sample-ai") toast(t("soundai.done"), "ok");
    },
    failed({ error }) {
      if (batch) batch.finish("error", batch.done);
      batch = null;
      draw();
      toast(aiError(error), "error");
    },
  });

  /** The sounds stand under the page that makes them, not under the questions. */
  function paged() {
    newest.hidden = !form.ready || !results.list.length;
    model.refresh();
  }

  function draw() {
    const running = client.working() && client.status.job.tool === "samples" ? client.status.job : null;
    const { order, done, began } = batch ?? { order: { notes: {} }, done: 0, began: running?.started };
    go.disabled = !!batch || !model.fits;
    form.offer(client.status);
    // Between two sounds of a batch no job runs; what stands in the place of the buttons stays.
    progress(model.load ?? ((running || batch) && {
      key: "job", name: order.notes.name ?? order.title ?? running.title, done: done + (running?.progress ?? 0), total: batch ? TAKES : 1,
      cancel: () => { if (batch) batch.finish("cancelled", batch.done); batch = null; void client.run("ai_stop"); },
      line: batch ? t("soundai.working", { at: done + 1, all: TAKES, time: clock((Date.now() - began) / 1000) }) : undefined,
    }));
  }

  /** Starts the next sound of `mine`, unless it was cancelled meanwhile. */
  async function next(mine) {
    const seed = crypto.getRandomValues(new Uint32Array(1))[0] >>> 1;
    try {
      await client.read("ai_start", { order: { ...mine.order, seed } });
      if (batch !== mine) await client.run("ai_stop");
    } catch (code) {
      if (batch === mine) { mine.finish("error", mine.done); batch = null; }
      toast(aiError(code), "error");
    }
    await client.refresh();
  }

  function generate() {
    const order = form.order();
    if (batch) return;
    const began = Date.now();
    void model.use(id => {
      const choice = order.notes.choice;
      const kind = choice && kindOf(choice);
      const finish = beginOperation("sample_generator", "generate", kind ? `${choice.mode}-${kind.id}` : "custom");
      batch = { finish, order: { ...order, model: id, notes: { ...order.notes, batch: began } }, done: 0, began: Date.now() };
      draw();
      void next(batch);
    });
  }
  form.node.addEventListener("submit", event => { event.preventDefault(); generate(); });

  return {
    /** Tells the two pages which one is open, null for neither. */
    select(id) {
      if (id === shown) return;
      cards.stop();
      page.leave();
      const first = shown === null;
      shown = id;
      if (!id || !first) return;
      void client.refresh();
      void results.load();
    },
  };
}
