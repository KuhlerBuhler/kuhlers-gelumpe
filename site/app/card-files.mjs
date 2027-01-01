/**
 * The whole card as folders and files: in the connected Electribe over USB (src/card-files.mjs), or in the computer, the phone or a
 * reader (mounted-card.mjs), or the emulator's card (emulator-card.mjs). Works in the app only; the website shows a sentence with the
 * way to the app instead.
 */
import { el } from "./fields.mjs";
import { text as messageText } from "../../src/text.mjs";
import { icon } from "./icons.mjs";
import { toastFor } from "./toast.mjs";
import { choose } from "./choose.mjs";
import { EmulatorCard } from "./emulator-card.mjs";
import { saveFile } from "./save-file.mjs";
import { openNearby } from "./nearby.mjs";
import { canOpen, openedState, openFile, readOpened } from "./open-file.mjs";
import { DOWNLOAD } from "./emulator.mjs";
import { locale, t } from "./i18n.mjs";
import { showJob, size } from "./job.mjs";
import { SendError } from "../../src/sender.mjs";
import { CardPath, cardRole, MAX_FILE, nameProblem } from "../../src/card-files.mjs";
import { parseSampleFile, SampleFileError } from "../../src/sample-file.mjs";
import { cardUsable, deleteCard, makeCardFolder, MountedCard, readCardFile, readFolder, readSpace, renameCard, topOf, writeCardFile } from "./mounted-card.mjs";
import { addPhoneCard, onPhone } from "./phone-card.mjs";
import { findCards } from "./target.mjs";

const toast = toastFor("app");
/** Files the page opens in its own editor where no program of the computer can (open-file.mjs), up to this size. */
const TEXT = /\.(txt|md|json|csv|ini|cfg|conf|log|xml|yml|yaml|js|mjs|nfo)$/i;
const TEXT_MAX = 0x10000;
const LOOK_MS = 1000;                // how often the opened copies are looked at
const FIND_MS = 2000;                // how often the page looks for a card while it is open
const EXISTS = 8;                    // FatFs FR_EXIST
const NOT_EMPTY = 7;                 // FatFs FR_DENIED, what f_unlink says to a folder that holds something

/** What a file is edited with elsewhere in the app: its path on the card, the page's tab and its name. */
const PAGES = [
  [/^KORG\/[^/]+\/System\/SYSTEM\.VSB$/i, "patcher", "nav.patcher"],
  [/\/Media\/[^/]+\.bmp$/i, "splash", "nav.splash"],
  [/\.blla$/i, "anim", "nav.anim"],
  [/\/Plugin\/[^/]+$/i, "scripts", "nav.scripts"],
];

/** A sample file: the one the device reads, or a copy of it in another folder or under a longer name. */
const SAMPLE_FILE = /e2sSample[^/]*\.all$/i;

/** The picture of a file by its name; anything else is a plain sheet. */
const KINDS = [
  [TEXT, "fileText"],
  [/\.(wav|aif|aiff|all)$/i, "wave"],
  [/\.(bmp|png|jpe?g|gif)$/i, "image"],
  [/\.blla$/i, "film"],
  [/\.(e2s?pat|e2s?allpat)$/i, "grid"],
  [/\.(vsb|bin)$/i, "chip"],
];

/** `device`: devicePanel. `web()`: resolves to true on the website, where no app stands behind the page. `go(tab)` opens another page, `openSamples(copy)` a sample file on its page. `emulatorCard()` resolves to the emulator's card, or null. */
export function cardFilesPage(root, { device, web, go, openSamples, emulatorCard = async () => null }) {
  let onWebsite = false;
  let shown = false;
  let busy = false;
  let path = new CardPath();
  let rows = null;
  let space = null;
  let readFrom = null;
  let cards = [];                    // the cards in the computer or the phone, the emulator's last
  let chosen = null;                 // the one of `sources` that is open
  let picked = false;                // the person went into it
  let above = false;                 // the person went up to the cards, also when there is only the emulator's
  let finding = null;
  const opened = [];                 // the copies a program has open: { id, from, target, bytes, last, done }
  let looking = false;
  let nearby = null;                 // sends a file to another app, where this one can
  openNearby().then(api => { nearby = api; });

  const cabled = () => (device?.session && !device.session.sender.disconnected ? device.session : null);
  const sources = () => [cabled(), ...cards].filter(cardUsable);
  const emulated = source => source instanceof EmulatorCard;
  /** Whether the cards stand as folders above their files. One's own only card needs no such step. */
  const several = all => all.length > 1 || all.some(emulated);
  /** The open card, null while the cards themselves are shown. A card that is alone opens by itself. */
  const session = () => {
    const all = sources();
    if (all.includes(chosen)) return chosen;
    return all.length === 1 && !(above && emulated(all[0])) ? all[0] : null;
  };
  /** With another card there all of them are shown, unless the person went into one or is in the middle of something. */
  const makeRoom = () => {
    if (chosen && !sources().includes(chosen)) { chosen = null; picked = false; }
    if (!picked && !busy && sources().length > 1 && !document.querySelector("dialog[open]")) chosen = null;
  };
  const button = (id, name, label, onclick) => el("button", { type: "button", className: "btn", id, onclick }, [icon(name), el("span", { textContent: t(label) })]);

  const webNote = el("p", { className: "cee-note", id: "cee-card-web", hidden: true }, [
    `${t("card.web.text")} `,
    el("a", { className: "cee-text-link", href: DOWNLOAD, target: "_blank", rel: "noopener", textContent: t("emu.web.link") }),
  ]);
  const oldNote = el("p", { className: "cee-note", id: "cee-card-old", hidden: true }, [
    `${t("card.old.text")} `,
    el("button", { type: "button", className: "cee-text-link", textContent: t("nav.patcher"), onclick: () => go("patcher") }),
  ]);
  const hint = el("p", { className: "muted", id: "cee-card-connect", textContent: t(onPhone() ? "card.connectPhone" : "card.connect") });
  const add = el("button", { type: "button", className: "btn", id: "cee-card-add", textContent: t("card.phone.pick"), onclick: () => addCard() });
  const crumbs = el("nav", { className: "cee-card-path", id: "cee-card-path" });
  crumbs.setAttribute("aria-label", t("card.path"));
  const pick = el("input", { type: "file", id: "cee-card-file", multiple: true, hidden: true });
  const iconButton = (id, name, label, onclick) => {
    const b = el("button", { type: "button", className: "btn icon", id, title: t(label), onclick }, [icon(name)]);
    b.setAttribute("aria-label", t(label));
    return b;
  };
  const back = iconButton("cee-card-back", "chevronLeft", "card.back", () => (path.parts.length > topOf(session()).parts.length ? openFolder(path.up()) : showCards()));
  const make = button("cee-card-new", "plus", "card.new", () => chooseNew());
  make.setAttribute("aria-haspopup", "dialog");
  const reload = iconButton("cee-card-reload", "refresh", "card.reload", () => refresh());
  const upload = el("button", { type: "button", className: "ui-card-title ui-card-link", id: "cee-card-upload", textContent: t("card.upload"), onclick: () => pick.click() });
  const uploadTile = el("li", { className: "ui-card ui-card--dashed cee-card-tile" }, [
    el("span", { className: "cee-card-icon" }, [icon("upload")]),
    upload,
    el("span", { className: "cee-card-meta cee-card-drop", textContent: t("card.dropHint") }),
  ]);
  const job = el("div", { className: "ui-job", id: "cee-card-job", hidden: true });
  const summary = el("p", { className: "muted", id: "cee-card-summary", role: "status" });
  const list = el("ul", { className: "ui-card-grid cee-card-tiles", id: "cee-card-list", tabIndex: -1 });
  const bar = el("div", { className: "cee-card-bar" }, [back, el("div", { className: "cee-card-where" }, [crumbs, summary]), make, reload]);
  const view = el("div", { className: "cee-card-view" }, [bar, job, list, pick]);
  root.replaceChildren(el("p", { textContent: t("card.intro") }), webNote, oldNote, hint, add, view);

  /**
   * Runs `work(session, step, signal)` with the page held; with a `name` it shows its progress and can be stopped. The session is
   * reserved meanwhile, as on the Samples page, so the sidebar's reads keep away. Resolves to undefined after an error, which became a toast.
   */
  async function run(work, name = null) {
    const s = session();
    if (busy || !s) return undefined;
    busy = true;
    const stop = new AbortController();
    const release = s.reserve({ wait: true }) ?? (() => {});
    const step = name ? showJob(job, name, { id: "cee-card-cancel", cancel: () => stop.abort() }) : null;
    render();
    try { return await work(s, step, stop.signal); }
    catch (e) {
      if (!stop.signal.aborted) toast(messageText("card.failed", { error: e.message }), "error");
      return undefined;
    } finally {
      release();
      job.hidden = true;
      job.replaceChildren();
      busy = false;
      render();
    }
  }

  const readHere = async (s, to = path) => {
    rows = await readFolder(s, to);
    path = to;
    readFrom = chosen = s;
    try { space = await readSpace(s); } catch { space = null; }
  };
  const refresh = () => run(s => readHere(s, readFrom === s ? path : topOf(s)));
  async function openFolder(to) {
    picked = true;
    if (await run(async s => { await readHere(s, to); return true; })) (crumbs.hidden ? list : crumbs.querySelector("[aria-current]"))?.focus({ preventScroll: true });
  }

  function openCard(source) {
    chosen = source;
    above = false;
    render();
    void openFolder(topOf(source));
  }
  function showCards() {
    chosen = null;
    picked = false;
    above = true;
    render();
    list.focus({ preventScroll: true });
  }

  const ask = options => window.ui?.confirm(options);
  const found = name => rows?.find(r => r.name.toLowerCase() === name.toLowerCase());

  /** Asks for a name until the card can hold it; null when it is called off. */
  async function askName({ title, value, confirmLabel, text }) {
    let note = text;
    for (let name = value; ;) {
      name = (await window.ui?.prompt({ title, label: t("card.name"), value: name, text: note, confirmLabel }))?.trim();
      if (name === undefined || name === null) return null;
      const problem = nameProblem(name);
      if (!problem) return name;
      note = problem.message;
    }
  }

  async function makeFolder() {
    const name = await askName({ title: t("card.newFolder"), value: "", confirmLabel: t("card.create") });
    if (name === null) return;
    await run(async s => { await makeCardFolder(s, path, name); await readHere(s); });
  }

  async function makeText() {
    const name = await askName({ title: t("card.newText"), value: t("card.newTextName"), confirmLabel: t("card.create") });
    if (name === null) return;
    if (found(name)) { toast(messageText("card.nameTaken", { name }), "error"); return; }
    const target = path.named(name);
    if (canOpen()) { await openCopy(session(), target, new Uint8Array()); return; }
    editText(name, "", text => store(target, new TextEncoder().encode(text), new Date(), false));
  }

  /** The question before a file changes that the device needs, or null when it is an ordinary one. */
  function roleText(target) {
    const role = cardRole(target.text);
    return role === "firmware" ? t("card.role.firmware") : role ? t("card.role.device") : null;
  }

  async function store(target, bytes, when, replace) {
    const done = await run(async (s, step, signal) => {
      await writeCardFile(s, target, bytes, { replace, when, onProgress: step, signal });
      await readHere(s);
      return true;
    }, t("card.writing", { name: target.name }));
    if (done) toast(cardRole(target.text) === "samples" ? t("sampleset.device.written", { restart: t("sampleset.restart") }) : t("card.written", { name: target.name }), "ok");
    return !!done;
  }

  /** One dropped or picked file; false stops the rest. */
  async function uploadOne(file) {
    let name = file.name;
    if (nameProblem(name)) {
      name = await askName({ title: t("card.upload"), value: name, confirmLabel: t("card.upload"), text: nameProblem(name).message });
      if (name === null) return false;
    }
    const target = path.named(name);
    const role = cardRole(target.text);
    // The device swaps its sample file through its own commands, which the Samples page sends. In a card of the computer or the emulator it is a file.
    if (role === "samples" && !(session() instanceof MountedCard)) { toast(messageText("card.role.samples", { page: t("nav.groupSamples") }), "error"); return true; }
    if (file.size > MAX_FILE) { toast(messageText("card.tooLarge"), "error"); return true; }
    if (space?.free != null && file.size > space.free) { toast(messageText("card.noRoom", { name, size: size(file.size), free: size(space.free) }), "error"); return false; }
    if (role === "samples") {
      try { parseSampleFile(new Uint8Array(await file.arrayBuffer())); }
      catch (e) { toast(e instanceof SampleFileError ? e.message : messageText("sampleset.unreadable", { error: e.message }), "error"); return true; }
    }
    const there = found(name);
    if (there?.folder) { toast(messageText("card.nameTaken", { name }), "error"); return true; }
    if ((there || role === "firmware") && !(await ask({
      title: there ? t("card.replace.title", { name }) : t("card.upload"),
      text: [there ? t("card.replace.text") : null, roleText(target)].filter(Boolean).join(" "),
      confirmLabel: there ? t("card.replace.confirm") : t("card.upload"),
      danger: true,
    }))) return true;
    return store(target, new Uint8Array(await file.arrayBuffer()), new Date(file.lastModified), !!there);
  }

  async function uploadAll(files) {
    for (const file of files) if (!(await uploadOne(file))) break;
  }

  async function downloadRow(row) {
    const bytes = await run((s, step, signal) => readCardFile(s, path.entry(row), { onProgress: step, signal }), t("card.reading", { name: row.name }));
    if (bytes) saveFile(bytes, row.name);
  }

  async function sendRow(row) {
    const bytes = await run((s, step, signal) => readCardFile(s, path.entry(row), { onProgress: step, signal }), t("card.reading", { name: row.name }));
    if (bytes) nearby.send(bytes, row.name);
  }

  async function openRow(row) {
    const target = path.entry(row);
    const from = session();
    const bytes = await run((s, step, signal) => readCardFile(s, target, { onProgress: step, signal }), t("card.reading", { name: row.name }));
    if (bytes) await openCopy(from, target, bytes);
  }

  /** The Samples page shows the file the device reads through its own commands, any other as `{ path, mounted, read, write }`. */
  function openSampleFile(row) {
    const target = path.entry(row);
    const mounted = session() instanceof MountedCard ? session() : null;
    return openSamples(!mounted && cardRole(target.text) === "samples" ? null : {
      path: target.text,
      mounted: !!mounted,
      /** Tells the card's own sample file from the same one elsewhere (sample-places.mjs). */
      root: mounted && cardRole(target.text) === "samples" ? mounted.root : undefined,
      read: () => run((s, step, signal) => readCardFile(s, target, { onProgress: step, signal }), t("card.reading", { name: row.name })),
      write: async (s, bytes, onProgress, signal) => {
        const to = mounted ?? s;
        await writeCardFile(to, target, bytes, { replace: true, onProgress, signal });
        if (session() !== to) return;
        await readHere(to, path);
        render();
      },
    });
  }

  /** Opens `bytes` in a program; what the program saves goes to `target` on the card `from` after a question. */
  async function openCopy(from, target, bytes) {
    try {
      const id = await openFile(target.name, bytes);
      const state = await openedState(id);
      opened.push({ id, from, target, bytes, last: state, done: state });
    } catch (e) { toast(messageText("card.openFailed", { name: target.name, error: e?.message ?? String(e) }), "error"); return; }
    toast(t("card.opened", { name: target.name }), "info");
    if (opened.length === 1) setInterval(look, LOOK_MS);
  }

  /** Asks about each copy that was saved and is the same for two looks. One that did not reach the card is asked about again. */
  async function look() {
    if (looking || busy || !cardUsable(session()) || document.querySelector("dialog[open]")) return;
    looking = true;
    try {
      for (const copy of opened) {
        if (copy.from instanceof MountedCard ? copy.from !== session() : session() instanceof MountedCard) continue;
        const state = await openedState(copy.id);
        const settled = state !== null && state === copy.last;
        copy.last = state;
        if (!settled || state === copy.done) continue;
        const bytes = await readOpened(copy.id);
        if (!(bytes.length === copy.bytes.length && bytes.every((b, i) => b === copy.bytes[i])) && await ask({
          title: t("card.changed.title", { name: copy.target.name }),
          text: [t("card.changed.text", { path: copy.target.text }), roleText(copy.target)].filter(Boolean).join(" "),
          confirmLabel: t("common.save"),
        })) {
          if (!(await store(copy.target, bytes, new Date(), true))) return;
          copy.bytes = bytes;
        }
        copy.done = state;
      }
    } catch { /* the program has the file locked: the next look reads it */ }
    finally { looking = false; }
  }

  async function editRow(row) {
    const target = path.entry(row);
    const bytes = await run((s, step, signal) => readCardFile(s, target, { onProgress: step, signal }), t("card.reading", { name: row.name }));
    if (!bytes) return;
    let text;
    try { text = new TextDecoder("utf-8", { fatal: true, ignoreBOM: true }).decode(bytes); }
    catch { toast(messageText("card.notText", { name: row.name }), "error"); return; }
    const windows = text.includes("\r\n");       // a textarea keeps "\n" only
    editText(row.name, text, next => store(target, new TextEncoder().encode(windows ? next.replaceAll("\n", "\r\n") : next), new Date(), true), roleText(target));
  }

  /** The text editor; `save(text)` resolves to true once the file is on the card, until then the dialog keeps what was typed. */
  function editText(name, text, save, warning = null) {
    const area = el("textarea", { className: "input cee-card-text", id: "cee-card-text", spellcheck: false, value: text });
    area.setAttribute("aria-label", name);
    const before = area.value;
    const dialog = el("dialog", { className: "ui-dialog ui-dialog-wide", id: "cee-card-editor" });
    dialog.setAttribute("aria-labelledby", "cee-card-editor-title");
    dialog.setAttribute("data-ui-static", "");
    const close = async () => {
      if (area.value === before || await ask({ title: t("card.discard.title"), text: t("card.discard.text"), confirmLabel: t("card.discard.confirm"), danger: true })) dialog.close();
    };
    const ok = el("button", { type: "button", className: "btn primary", id: "cee-card-editor-save", textContent: t("common.save") });
    const cancel = el("button", { type: "button", className: "btn", textContent: t("common.cancel"), onclick: close });
    ok.addEventListener("click", async () => {
      ok.disabled = cancel.disabled = area.readOnly = true;
      if (await save(area.value)) dialog.close();
      ok.disabled = cancel.disabled = area.readOnly = false;
    });
    dialog.addEventListener("cancel", e => { e.preventDefault(); if (!cancel.disabled) void close(); });
    dialog.addEventListener("close", () => dialog.remove(), { once: true });
    dialog.append(el("div", { className: "ui-dialog-box" }, [
      el("header", { className: "ui-dialog-head" }, el("h2", { className: "ui-dialog-title", id: "cee-card-editor-title", textContent: name })),
      el("div", { className: "ui-dialog-body" }, [warning && el("p", { className: "ui-dialog-text", textContent: warning }), area]),
      el("footer", { className: "ui-dialog-foot" }, [cancel, ok]),
    ]));
    document.body.append(dialog);
    if (window.ui?.openDialog) window.ui.openDialog(dialog); else dialog.showModal();
    area.focus();
  }

  async function renameRow(row) {
    const target = path.entry(row);
    const name = await askName({ title: t("card.rename.title", { name: row.name }), value: row.name, confirmLabel: t("card.rename.confirm"), text: roleText(target) ?? undefined });
    if (name === null || name === row.name) return;
    await run(async s => {
      try { await renameCard(s, target, name); }
      catch (e) { if (e instanceof SendError && e.code === EXISTS) { toast(messageText("card.nameTaken", { name }), "error"); return; } throw e; }
      await readHere(s);
    });
  }

  async function deleteRow(row) {
    const target = path.entry(row);
    if (!(await ask({
      title: t("card.delete.title", { name: row.name }),
      text: [t(row.folder ? "card.delete.folder" : "card.delete.file"), roleText(target)].filter(Boolean).join(" "),
      confirmLabel: t("card.delete.confirm"),
      danger: true,
    }))) return;
    await run(async s => {
      try { await deleteCard(s, target, row.folder); }
      catch (e) { if (row.folder && e instanceof SendError && e.code === NOT_EMPTY) { toast(messageText("card.folderFull", { name: row.name }), "error"); return; } throw e; }
      await readHere(s);
    });
  }

  const chooseNew = () => choose("cee-card-make", t("card.new"), null, [
    ["folder", "folder", t("card.newFolder"), makeFolder],
    ["text", "fileText", t("card.newText"), makeText],
  ]);

  /** The samples have their own page, and the folders the device looks into keep their names. */
  const locked = (row, target) => cardRole(target.text) === "samples" || (row.folder && /^KORG(\/blechtribe(\/Sample)?)?$/i.test(target.text));

  function chooseFor(row) {
    const target = path.entry(row);
    const fixed = locked(row, target);
    const samples = !row.folder && SAMPLE_FILE.test(row.name);
    const page = row.folder ? null : PAGES.find(([pattern]) => pattern.test(target.text));
    const date = row.when ? new Intl.DateTimeFormat(locale(), { dateStyle: "medium", timeStyle: "short" }).format(row.when) : null;
    choose("cee-card-actions", row.name, [row.folder ? t("card.folder") : size(row.size), date].filter(Boolean).join(", "), [
      samples ? ["open", "popout", t("common.open"), () => openSampleFile(row)] : row.folder ? null : canOpen() ? ["open", "popout", t("common.open"), () => openRow(row)]
        : TEXT.test(row.name) && row.size <= TEXT_MAX && ["edit", "fileText", t("common.edit"), () => editRow(row)],
      page ? ["page", "popout", t("card.openPage", { page: t(page[2]) }), () => go(page[1])] : null,
      row.folder ? null : ["download", "download", t("card.download"), () => downloadRow(row)],
      row.folder || !nearby ? null : ["send", "bluetooth", t("nearby.button"), () => sendRow(row)],
      fixed ? null : ["rename", "pencil", t("card.rename.confirm"), () => renameRow(row)],
      fixed ? null : ["delete", "trash", t("card.delete.confirm"), () => deleteRow(row), true],
    ]);
  }

  /** One folder or file: a click opens the folder, or what can be done with the file. */
  function tile(row) {
    const target = path.entry(row);
    const name = el("button", { type: "button", className: "ui-card-title ui-card-link cee-card-name", textContent: row.name, disabled: busy, onclick: () => (row.folder ? openFolder(target) : chooseFor(row)) });
    if (!row.folder) name.setAttribute("aria-haspopup", "dialog");
    let more = null;
    if (row.folder && !locked(row, target)) {
      more = el("button", { type: "button", className: "btn icon cee-card-more", title: t("card.more", { name: row.name }), disabled: busy, onclick: () => chooseFor(row) }, [icon("dots")]);
      more.setAttribute("aria-label", more.title);
      more.setAttribute("aria-haspopup", "dialog");
    }
    const node = el("li", { className: "ui-card cee-card-tile" }, [
      el("span", { className: "cee-card-icon" }, [icon(row.folder ? "folder" : KINDS.find(([pattern]) => pattern.test(row.name))?.[1] ?? "file")]),
      name,
      el("span", { className: "cee-card-meta", textContent: row.folder ? t("card.folder") : size(row.size) }),
      more,
    ]);
    node.dataset.name = row.name;
    node.dataset.kind = row.folder ? "folder" : "file";
    return node;
  }

  /** A card among the others: a click opens it. */
  function cardTile(source) {
    const node = el("li", { className: "ui-card cee-card-tile" }, [
      el("span", { className: "cee-card-icon" }, [icon("sdCard")]),
      el("button", { type: "button", className: "ui-card-title ui-card-link cee-card-name", textContent: titleOf(source), disabled: busy, onclick: () => openCard(source) }),
      el("span", { className: "cee-card-meta", textContent: t("card.root") }),
    ]);
    node.dataset.name = titleOf(source);
    node.dataset.kind = "card";
    return node;
  }
  const titleOf = source => (source instanceof MountedCard ? source.volume : t("card.inDevice"));

  function render() {
    const s = session();
    if (readFrom && readFrom !== s) { rows = space = readFrom = null; path = topOf(s); }
    const all = sources();
    add.hidden = onWebsite || !onPhone() || cards.some(c => !emulated(c));
    add.disabled = busy;
    webNote.hidden = !onWebsite;
    oldNote.hidden = onWebsite || !!s || !cabled() || cardUsable(cabled());
    hint.hidden = onWebsite || !!cabled() || cards.some(c => !emulated(c));
    view.hidden = onWebsite || !all.length;
    bar.hidden = !s;
    for (const b of [upload, make]) b.disabled = busy || !rows;
    back.disabled = reload.disabled = busy;
    if (view.hidden) { list.replaceChildren(); return; }
    if (!s) {
      list.hidden = false;
      list.replaceChildren(...all.map(cardTile));
      return;
    }
    const depth = topOf(s).parts.length;
    const top = several(all) ? [t("card.root"), titleOf(s)] : [t("card.root")];
    const parts = [...top, ...path.parts.slice(depth)];
    back.hidden = crumbs.hidden = parts.length === 1;
    crumbs.replaceChildren(...parts.map((name, i) => {
      const b = el("button", { type: "button", className: "cee-text-link", textContent: name, disabled: busy, onclick: () => (i < top.length - 1 ? showCards() : openFolder(path.up(depth + i - top.length + 1))) });
      if (i === parts.length - 1) b.setAttribute("aria-current", "location");
      return b;
    }));
    list.hidden = !rows;
    list.replaceChildren(uploadTile, ...(rows ?? []).map(tile));
    const left = space?.free != null ? ` ${t("card.space", { free: size(space.free), total: size(space.total) })}` : "";
    summary.textContent = rows ? (rows.length ? t("card.count", { count: rows.length }) : t("card.empty")) + left : busy ? t("card.loading") : "";
  }

  /** Looks for cards; one that stays keeps its object, so what the page shows of it stays too. */
  async function find() {
    if (busy) return;
    let found;
    try { found = [...(await findCards()).map(c => cards.find(k => k.root === c.root) ?? new MountedCard(c)), await emulatorCard()].filter(Boolean); } catch { return; }
    if (busy || (found.length === cards.length && found.every((c, i) => c === cards[i]))) return;
    cards = found;
    if (picked && emulated(chosen)) chosen = cards.find(emulated) ?? null;   // another card went into the emulator
    makeRoom();
    render();
    readIfShown();
  }

  async function addCard() {
    try {
      const added = await addPhoneCard();
      if (!added) return;
      await find();
      chosen = cards.find(c => c.root === added.root) ?? chosen;
      picked = true;
      render();
      readIfShown();
    } catch (e) { toast(e?.message ?? String(e), "error"); }
  }

  const readIfShown = () => { if (shown && !onWebsite && !busy && !rows && session()) void refresh(); };

  pick.addEventListener("change", () => {
    const files = [...(pick.files ?? [])];
    pick.value = "";
    void uploadAll(files);
  });
  view.addEventListener("dragover", e => { if (!busy && rows && e.dataTransfer?.types.includes("Files")) { e.preventDefault(); view.dataset.drag = ""; } });
  view.addEventListener("dragleave", e => { if (!view.contains(e.relatedTarget)) delete view.dataset.drag; });
  view.addEventListener("drop", e => {
    delete view.dataset.drag;
    if (busy || !rows || !e.dataTransfer?.files.length) return;
    e.preventDefault();
    const folders = [...e.dataTransfer.items].map(i => i.webkitGetAsEntry?.()?.isDirectory);
    const files = [...e.dataTransfer.files].filter((_, i) => !folders[i]);
    if (folders.some(Boolean)) toast(t("card.noFolders"), "info");
    void uploadAll(files);
  });

  render();
  web().then(yes => { onWebsite = yes; render(); });
  return {
    sessionChanged() { makeRoom(); render(); readIfShown(); },
    /** The page is open now, or another one is. */
    select(open) {
      shown = open;
      clearInterval(finding);
      if (open) { void find(); finding = setInterval(find, FIND_MS); }
      readIfShown();
    },
  };
}
