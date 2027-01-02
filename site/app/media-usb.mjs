/**
 * The button beside "Auf die Karte schreiben" that puts a start image or a loading animation over USB onto the card of the connected
 * Electribe (src/usb-update.mjs storeMediaFile). It is there only while the connected BLECHTRIBE takes the file.
 */
import { el } from "./fields.mjs";
import { text as messageText } from "../../src/text.mjs";
import { icon } from "./icons.mjs";
import { t } from "./i18n.mjs";
import { mediaOverUsb, storeMediaFile } from "../../src/usb-update.mjs";

/**
 * `file` the name in the Media folder (or a function that gives it), `bytes()` the file or null (or a promise of it), `session()` the connected session or null, `enabled()` false while the
 * page has nothing to write, `done(file)` the toast text after a write. Call `render()` when the session or `enabled()` may have changed.
 */
export function mediaUsbButton({ id, file, bytes, session, enabled = () => true, toast, done }) {
  const node = el("button", { type: "button", className: "btn", id, hidden: true }, [icon("usb"), t("media.usb.write")]);
  let busy = false;
  const name = () => (typeof file === "function" ? file() : file);

  function render() {
    node.hidden = !mediaOverUsb(session(), name());
    node.disabled = busy || !enabled();
  }

  node.addEventListener("click", async () => {
    const s = session();
    const target = name();
    if (!s || busy || !mediaOverUsb(s, target)) return;
    const data = await bytes();
    if (!data) return;
    busy = true;
    render();
    const release = s.reserve({ wait: true });
    try {
      await storeMediaFile(s, target, data);
      toast(done(target), "ok");
    } catch (e) {
      toast(messageText("media.usb.failed", { error: e?.message ?? String(e) }), "error");
    } finally {
      release();
      busy = false;
      render();
    }
  });
  render();
  return { node, render };
}
