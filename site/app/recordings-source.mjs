/**
 * Where the Recordings page gets the takes from: the connected Electribe over USB, or its SD card in this computer. The desktop app
 * finds a mounted card itself (src-tauri/src/blech_card.rs); in the browser the person picks the card's folder. Each source is
 * `{ kind, name, list(), read(take, onProgress, signal), remove? }`: `list` gives `{ number, name, size, busy, head }`, `read` a Blob,
 * and `remove` is there only where a take can be deleted (over USB the firmware reads takes only).
 */
import { listDeviceTakes, readDeviceTake, takeNumber, TAKE_FOLDER, TAKE_HEAD } from "../../src/recordings.mjs";
import { child, pickFiles } from "./card-access.mjs";
import { findCards } from "./target.mjs";
import { t } from "./i18n.mjs";

const newestFirst = takes => takes.sort((a, b) => b.number - a.number);

export const deviceSource = session => ({
  kind: "device",
  name: "",
  list: () => listDeviceTakes(session),
  read: (take, onProgress, signal) => readDeviceTake(session, take, onProgress, signal),
});

function appSource(invoke, { root, volume }) {
  const call = async (name, args) => {
    try { return await invoke(name, { root, ...args }); } catch (e) { throw e instanceof Error ? e : new Error(String(e)); }
  };
  return {
    kind: "card",
    name: volume,
    list: async () => newestFirst((await call("blech_takes")).map(take => ({ ...take, number: takeNumber(take.name), busy: false, head: Uint8Array.from(take.head) }))),
    read: async take => new Blob([await call("blech_take_read", { name: take.name })], { type: "audio/wav" }),
    remove: take => call("blech_take_delete", { name: take.name }),
  };
}

async function fileTake(file) {
  return { number: takeNumber(file.name), name: file.name, size: file.size, busy: false, head: new Uint8Array(await file.slice(0, TAKE_HEAD).arrayBuffer()), file };
}

/** The card, or its Recordings folder itself, through a folder handle. */
export function folderSource(root) {
  let dir = null;
  return {
    kind: "card",
    name: root.name,
    async list() {
      dir = await child(root, TAKE_FOLDER) ?? root;
      const takes = [];
      for await (const [name, handle] of dir.entries()) if (handle.kind === "file" && takeNumber(name)) takes.push(await fileTake(await handle.getFile()));
      return newestFirst(takes);
    },
    read: async take => take.file,
    remove: take => dir.removeEntry(take.name),
  };
}

/** The card, or its Recordings folder, read through a folder input: the browser gives no way to delete there. */
export function filesSource(list) {
  const files = [...list].filter(file => {
    const names = (file.webkitRelativePath || file.name).split("/");
    return takeNumber(file.name) && (names.length <= 2 || (names.length === 3 && names[1].toLowerCase() === TAKE_FOLDER.toLowerCase()));
  });
  return {
    kind: "card",
    name: list[0]?.webkitRelativePath?.split("/")[0] ?? "",
    list: async () => newestFirst(await Promise.all(files.map(fileTake))),
    read: async take => take.file,
  };
}

/** The card in this computer as a source, null when the person cancels. Call it straight from the click: the browser opens its dialog only then. */
export async function cardSource(scope = globalThis) {
  const invoke = scope.__TAURI__?.core?.invoke;
  if (invoke) {
    const cards = await findCards(scope);
    if (cards.length === 1) return appSource(invoke, cards[0]);
    throw new Error(cards.length ? t("target.several", { list: cards.map(c => c.volume).join(", ") }) : t("recordings.card.none"));
  }
  if (typeof scope.showDirectoryPicker !== "function") return pickFiles(scope.document, filesSource);
  try {
    return folderSource(await scope.showDirectoryPicker({ id: "gelumpe-card", mode: "readwrite" }));
  } catch (e) {
    if (e?.name === "AbortError") return null;
    throw e;
  }
}
