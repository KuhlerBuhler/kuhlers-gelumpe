/**
 * The dialog of the emulator's power key while the shown device has no firmware (emulator.mjs): it takes a file of the
 * user's own and starts the device with it, and opens Korg's support page for the original, with Korg's licence and zip.
 */
import { el } from "./fields.mjs";
import { icon } from "./icons.mjs";
import { KORG_DOWNLOADS } from "../../src/patcher.mjs";
import { t } from "./i18n.mjs";

/**
 * `take(files)` takes files ([{name, bytes}]) as the file chooser does and gives true when the device can start with them,
 * `start()` switches it on, `pick()` opens the file chooser. `korg` false leaves out Korg's page: the emulator's own
 * window in the app opens no outside page.
 */
export function firmwareDialog({ take, start, pick, korg = true }) {
  let model = "e2";
  let hardware = "red";

  const title = el("h2", { className: "ui-dialog-title", id: "cee-emu-firmware-title", textContent: t("emu.firmware.title") });
  const close = el("button", { type: "button", className: "btn icon ui-dialog-close", title: t("common.close") }, [icon("x")]);
  close.setAttribute("aria-label", t("common.close"));
  close.setAttribute("data-ui-dialog-close", "");
  const lead = el("p", { id: "cee-emu-firmware-lead" });
  const radios = ["red", "blue"].map(value => el("input", { type: "radio", name: "cee-emu-firmware-device", value, checked: value === hardware, onchange: () => { hardware = value; render(); } }));
  const devices = el("div", { className: "ui-segmented", id: "cee-emu-firmware-device", role: "radiogroup" }, radios.map(radio =>
    el("label", { className: "ui-segmented-option" }, [radio, el("span", { textContent: t(`patcher.device.${radio.value}`) })])));
  devices.setAttribute("aria-label", t("patcher.wiz.device"));
  const page = el("a", { className: "btn cee-primary", id: "cee-emu-firmware-page", target: window.__GELUMPE_APP ? "_self" : "_blank", rel: "noopener noreferrer", textContent: t("emu.firmware.page"), autofocus: true });
  const own = el("button", { type: "button", className: "btn", id: "cee-emu-firmware-own", textContent: t("emu.firmware.own") });
  const note = el("p", { id: "cee-emu-firmware-note", role: "status", hidden: true });
  page.hidden = !korg;

  const dialog = el("dialog", { className: "ui-dialog", id: "cee-emu-firmware" });
  dialog.setAttribute("aria-labelledby", title.id);
  dialog.append(el("div", { className: "ui-dialog-box" }, [
    el("header", { className: "ui-dialog-head" }, [title, close]),
    el("div", { className: "ui-dialog-body cee-emu-firmware-body" }, [lead, devices, note]),
    el("footer", { className: "ui-dialog-foot" }, [own, page]),
  ]));
  document.body.append(dialog);

  const device = () => (model === "esx" ? "esx" : hardware);
  function render() {
    lead.textContent = t(model === "esx" ? "emu.firmware.lead.esx" : "emu.firmware.lead");
    devices.hidden = !korg || model === "esx";
    page.href = KORG_DOWNLOADS[device()].page;
    for (const radio of radios) radio.checked = radio.value === hardware;
  }

  /** Takes the files, and starts the device with them; the dialog stays open while they are not what it needs. */
  async function use(files) {
    if (!await take(files)) return;
    dialog.close();
    start();
  }

  page.addEventListener("click", () => {
    note.textContent = t("emu.firmware.opened", { button: own.textContent });
    note.hidden = false;
  });
  own.addEventListener("click", pick);
  dialog.addEventListener("close", () => { note.hidden = true; });

  return {
    get open() { return dialog.open; },
    use,
    show(shown) {
      model = shown;
      render();
      if (window.ui?.openDialog) window.ui.openDialog(dialog); else dialog.showModal();
    },
  };
}
