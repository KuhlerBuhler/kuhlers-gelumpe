/**
 * The dialog of the emulator's power key while the shown device has no firmware (emulator.mjs): Korg's original, which the
 * app loads from Korg's server (korg_firmware, src-tauri/src/korg.rs), or a file of the user's own; then the device starts.
 * A browser only downloads Korg's zip, since Korg's server does not hand it to the page, and the user picks the zip here.
 */
import { el } from "./fields.mjs";
import { icon } from "./icons.mjs";
import { KORG_DOWNLOADS } from "../../src/patcher.mjs";
import { t, tNodes } from "./i18n.mjs";

const ZIP_NAMES = { red: "electribe_sampler_system_v202.zip", blue: "electribe_system_v202.zip", esx: "ESX_V102.zip" };

/**
 * `take(files)` takes files ([{name, bytes}]) as the file chooser does and gives true when the device can start with them,
 * `start()` switches it on, `pick()` opens the file chooser. `korg` false leaves out Korg's download: the emulator's own
 * window in the app may not load it.
 */
export function firmwareDialog({ take, start, pick, korg = true }) {
  const native = () => globalThis.__TAURI__?.core?.invoke;
  let model = "e2";
  let hardware = "red";
  let run = 0;                  // a download that ends after the dialog closed is dropped

  const title = el("h2", { className: "ui-dialog-title", id: "cee-emu-firmware-title", textContent: t("emu.firmware.title") });
  const close = el("button", { type: "button", className: "btn icon ui-dialog-close", title: t("common.close") }, [icon("x")]);
  close.setAttribute("aria-label", t("common.close"));
  close.setAttribute("data-ui-dialog-close", "");
  const lead = el("p", { id: "cee-emu-firmware-lead" });
  const radios = ["red", "blue"].map(value => el("input", { type: "radio", name: "cee-emu-firmware-device", value, checked: value === hardware, onchange: () => { hardware = value; render(); } }));
  const devices = el("div", { className: "ui-segmented", id: "cee-emu-firmware-device", role: "radiogroup" }, radios.map(radio =>
    el("label", { className: "ui-segmented-option" }, [radio, el("span", { textContent: t(`patcher.device.${radio.value}`) })])));
  devices.setAttribute("aria-label", t("patcher.wiz.device"));
  const licence = el("a", { className: "cee-text-link", id: "cee-emu-firmware-licence", target: window.__GELUMPE_APP ? "_self" : "_blank", rel: "noopener noreferrer", textContent: t("patcher.korg.licence.link") });
  const load = el("button", { type: "button", className: "btn cee-primary", id: "cee-emu-firmware-load", textContent: t(native() ? "emu.firmware.load" : "emu.firmware.download"), autofocus: true });
  const licenceNote = el("p", { className: "muted" }, tNodes("emu.firmware.licence", { link: licence, button: load.textContent }));
  const own = el("button", { type: "button", className: "btn", id: "cee-emu-firmware-own", textContent: t("emu.firmware.own") });
  const note = el("p", { id: "cee-emu-firmware-note", role: "status", hidden: true });
  for (const node of [load, licenceNote]) node.hidden = !korg;

  const dialog = el("dialog", { className: "ui-dialog", id: "cee-emu-firmware" });
  dialog.setAttribute("aria-labelledby", title.id);
  dialog.append(el("div", { className: "ui-dialog-box" }, [
    el("header", { className: "ui-dialog-head" }, [title, close]),
    el("div", { className: "ui-dialog-body cee-emu-firmware-body" }, [lead, devices, licenceNote, note]),
    el("footer", { className: "ui-dialog-foot" }, [own, load]),
  ]));
  document.body.append(dialog);

  const device = () => (model === "esx" ? "esx" : hardware);
  const say = (text, busy = false) => {
    note.textContent = text;
    note.hidden = !text;
    load.disabled = busy;
    own.disabled = busy;
    for (const radio of radios) radio.disabled = busy;
  };
  function render() {
    lead.textContent = t(model === "esx" ? "emu.firmware.lead.esx" : "emu.firmware.lead");
    devices.hidden = !korg || model === "esx";
    licence.href = KORG_DOWNLOADS[device()].page;
    for (const radio of radios) radio.checked = radio.value === hardware;
  }

  /** Takes the files, and starts the device with them; the dialog stays open while they are not what it needs. */
  async function use(files) {
    if (!await take(files)) return;
    dialog.close();
    start();
  }

  load.addEventListener("click", async () => {
    const wanted = device();
    if (!native()) {
      el("a", { href: KORG_DOWNLOADS[wanted].file, target: "_blank", rel: "noopener noreferrer" }).click();
      say(t("emu.firmware.started"));
      return;
    }
    const mine = ++run;
    say(t("patcher.korg.loading"), true);
    try {
      const bytes = new Uint8Array(await native()("korg_firmware", { device: wanted }));
      if (mine !== run) return;
      say("");
      await use([{ name: ZIP_NAMES[wanted], bytes }]);
    } catch (e) {
      if (mine === run) say(t("patcher.korg.failed", { error: e?.message ?? e }));
    }
  });
  own.addEventListener("click", pick);
  dialog.addEventListener("close", () => { run++; say(""); });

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
