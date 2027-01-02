/**
 * Every download of the app goes through here, so each one says that it happened: the browser and the app window save
 * without a word, and a second click then looks like the first one hung.
 */
import { el } from "./fields.mjs";
import { text as messageText } from "../../src/text.mjs";
import { toast } from "./toast.mjs";
import { t } from "./i18n.mjs";
import { beginTransfer } from "./analytics-transfer.mjs";

/**
 * @param {Uint8Array|string} bytes
 * @param {string} name file name the user gets
 * @param {{type?: string, note?: string, analytics?: object, transfer?: Function}} [options] note: what to do with the file, appended to the toast
 */
export function saveFile(bytes, name, { type = "application/octet-stream", note = "", analytics, transfer } = {}) {
  if (globalThis.__GELUMPE_MOBILE) return saveMobile(bytes, name, note, analytics, transfer);
  const finish = transfer ?? beginTransfer({ ...analytics, route: "download" });
  try {
    const url = URL.createObjectURL(new Blob([bytes], { type }));
    const a = el("a", { href: url, download: name });
    document.body.append(a);
    a.click();
    a.remove();
    setTimeout(() => URL.revokeObjectURL(url), 10_000);
    toast((note ? t("save.doneNote", { name, note }) : t("save.done", { name })), "ok", { long: !!note });
    finish("initiated");
  } catch (e) {
    finish("error", { error_code: "failed" });
    throw e;
  }
}

/**
 * The Android WebView drops a blob link: the app asks the system's save dialog for a place and writes the file there
 * (file_save in src-tauri/src/mobile.rs). Cancelling says nothing.
 */
async function saveMobile(bytes, name, note, analytics, transfer) {
  const finish = transfer ?? beginTransfer({ ...analytics, route: "file_picker" });
  const body = typeof bytes === "string" ? new TextEncoder().encode(bytes) : bytes;
  try {
    const saved = await globalThis.__TAURI__.core.invoke("file_save", body, { headers: { "x-file-name": encodeURIComponent(name) } });
    finish(saved ? "success" : "cancelled");
    if (saved) toast((note ? t("save.doneMobileNote", { name, note }) : t("save.doneMobile", { name })), "ok", { long: !!note });
    return { saved: !!saved };
  } catch (e) {
    finish("error", { error_code: "failed" });
    toast(messageText("save.failed", { name, error: e?.message ?? String(e) }), "error");
    return { saved: false, failed: true };
  }
}
