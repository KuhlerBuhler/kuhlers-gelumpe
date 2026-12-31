/**
 * A file in a program of this computer, through the desktop app (src-tauri/src/open_file.rs): the app keeps a copy, opens it and says when
 * the program has saved it. A browser and the Android app have no such copy.
 */
const invoke = (...args) => globalThis.__TAURI__.core.invoke(...args);

/** The page runs in the app, on a computer or the phone. */
export const inApp = () => !!globalThis.__TAURI__?.core?.invoke;
export const canOpen = () => inApp() && !globalThis.__GELUMPE_MOBILE;

/** Opens the bytes as the file `name`; resolves to what the other two know the copy by. */
export const openFile = (name, bytes) => invoke("file_open", bytes, { headers: { "x-file-name": encodeURIComponent(name) } });

/** A text that is another one after each save; null while the file is not there. */
export const openedState = id => invoke("file_open_state", { id });

export const readOpened = async id => new Uint8Array(await invoke("file_open_read", { id }));
