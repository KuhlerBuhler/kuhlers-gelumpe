/**
 * Where the Recordings page gets the takes from. A source is `{ kind, name, list(), read(take), remove? }`: `list` gives
 * `{ name, size, info }`, `read` a Blob, null when the take went to the computer's own program instead.
 */

/** Up to this size a take plays in the page, which holds all of it in memory: 23 minutes. */
const IN_PAGE = 256 * 1024 * 1024;

/** The recordings of the Electribe's USB sound in the music folder of this computer (src-tauri/src/sound/files.rs). */
export const computerSource = invoke => ({
  kind: "computer",
  name: "",
  async list() {
    const { files } = await invoke("recordings_list");
    return files.map(({ name, bytes, length }) => ({ name, size: bytes, info: { seconds: length / 1000 } }));
  },
  async read({ name, size }) {
    if (size > IN_PAGE) { await invoke("recordings_open", { name }); return null; }
    return new Blob([await invoke("recordings_read", { name })], { type: "audio/wav" });
  },
  remove: ({ name }) => invoke("recordings_delete", { name }),
  openFolder: () => invoke("recordings_open", { name: null }),
});
