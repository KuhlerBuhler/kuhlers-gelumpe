/**
 * Where the Recordings page gets the takes from. A source is `{ kind, name, list(), read(take), remove? }`: `list` gives
 * `{ name, size, info }`, `read` a Blob, null when the take went to the computer's own program instead. `openFolder` and `save` only where
 * there is such a way out of the app.
 */
import { toast } from "./toast.mjs";
import { t } from "./i18n.mjs";
import { onPhone } from "./phone-card.mjs";

/** Up to this size a take plays in the page, which holds all of it in memory: 23 minutes. */
const IN_PAGE = 256 * 1024 * 1024;

const files = invoke => ({
  name: "",
  async list() {
    const { files } = await invoke("recordings_list");
    return files.map(({ name, bytes, length }) => ({ name, size: bytes, info: { seconds: length / 1000 } }));
  },
  remove: ({ name }) => invoke("recordings_delete", { name }),
});

/** The recordings of the Electribe's USB sound in the music folder of this computer (src-tauri/src/sound/files.rs). */
const computerSource = invoke => ({
  ...files(invoke),
  kind: "computer",
  async read({ name, size }) {
    if (size > IN_PAGE) { await invoke("recordings_open", { name }); return null; }
    return new Blob([await invoke("recordings_read", { name })], { type: "audio/wav" });
  },
  openFolder: () => invoke("recordings_open", { name: null }),
});

/** The same on a phone, where they lie in the app's own files: no folder to open, a copy goes where the system's save dialog says. */
const phoneSource = invoke => ({
  ...files(invoke),
  kind: "phone",
  /** Piece by piece, and each piece leaves the page's memory as a Blob, so the length does not matter. */
  async read({ name }) {
    const pieces = [];
    for (let from = 0; ;) {
      const piece = new Blob([await invoke("recordings_read", { name, from })]);
      if (!piece.size) return new Blob(pieces, { type: "audio/wav" });
      pieces.push(piece);
      from += piece.size;
    }
  },
  async save({ name }) {
    if (await invoke("recordings_save", { name })) toast(t("save.doneMobile", { name }), "ok");
  },
});

export const recordingsSource = invoke => (onPhone() ? phoneSource : computerSource)(invoke);
