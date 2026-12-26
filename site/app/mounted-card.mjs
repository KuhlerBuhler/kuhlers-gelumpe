/**
 * The files of an SD card that is not in the Electribe but in the computer, the phone or a reader, through the app
 * (src-tauri/src/card_folder.rs, on a phone card_android.rs). The functions below are those of src/card-files.mjs: each takes the
 * connected Electribe or a MountedCard, so the page SD-Karte does the same with both.
 */
import * as usb from "../../src/card-files.mjs";
import { BLECH } from "../../src/protocol.mjs";
import { SendError } from "../../src/sender.mjs";
import { TextError } from "../../src/text.mjs";
import { onPhone } from "./phone-card.mjs";

const { CardPath, cardRole } = usb;
const EXISTS = 8;                    // FatFs FR_EXIST, as the device answers
const NOT_EMPTY = 7;                 // FatFs FR_DENIED
const lower = name => name.toLowerCase();

export class MountedCard {
  /** `{ root, volume }` as findCards (target.mjs) gives it. */
  constructor({ root, volume }, scope = globalThis) {
    this.root = root;
    this.volume = volume;
    this.scope = scope;
    /** Free and all bytes, where the card says it. */
    this.space = null;
    /** Android opens no folder above KORG for an app, so on a phone the card starts there. */
    this.top = onPhone(scope) ? CardPath.of("KORG") : new CardPath();
  }

  async call(name, args, options) {
    try { return await this.scope.__TAURI__.core.invoke(name, args, options); } catch (e) { throw e instanceof Error ? e : new Error(String(e)); }
  }

  /** Nothing else reads this card, unlike the line to the device. */
  reserve() { return () => {}; }

  async list(path) {
    const rows = await this.call("card_folder_list", { root: this.root, path: path.text });
    return rows.map(({ name, folder, size, modified }) => ({ name, raw: [], size, folder, when: modified ? new Date(modified) : null }));
  }

  async write(path, bytes, { replace = false } = {}) {
    if (bytes.length > usb.MAX_FILE) throw new TextError("card.tooLarge");
    if (cardRole(path.text) === "firmware" && bytes.length !== BLECH.FILE_LIMIT) throw new TextError("card.wrongFirmwareSize");
    await this.put(path, bytes, replace);
    if (cardRole(path.text) !== "samples") return;
    const there = new Uint8Array(await this.call("card_file_read", { root: this.root, path: path.text }));
    if (there.length !== bytes.length || there.some((b, i) => b !== bytes[i])) throw new TextError("card.verify");
  }

  put(path, bytes, replace) {
    const text = encodeURIComponent;
    return this.call("card_file_write", bytes, { headers: { "x-card-root": text(this.root), "x-card-path": text(path.text), "x-card-replace": replace ? "1" : "0" } });
  }

  async rename(path, name) {
    const target = path.up().named(name);
    if (lower(name) !== lower(path.name) && (await this.list(path.up())).some(row => lower(row.name) === lower(name))) throw new SendError("card", name, { code: EXISTS });
    await this.call("card_rename", { root: this.root, path: path.text, name });
    return target;
  }

  async delete(path, folder) {
    if (folder && (await this.list(path)).length) throw new SendError("card", path.name, { code: NOT_EMPTY });
    await this.call("card_delete", { root: this.root, path: path.text });
  }
}

const mounted = from => from instanceof MountedCard;

export const cardUsable = from => mounted(from) || usb.cardUsable(from);
/** The folder the card's path starts with. */
export const topOf = from => (mounted(from) ? from.top : new CardPath());
export const readFolder = async (from, path) => (mounted(from) ? usb.inOrder(await from.list(path)) : usb.readFolder(from, path));
export const readSpace = async from => (mounted(from) ? from.space : usb.readSpace(from));
export const readCardFile = async (from, path, options) => (mounted(from) ? new Uint8Array(await from.call("card_file_read", { root: from.root, path: path.text })) : usb.readCardFile(from, path, options));
export const writeCardFile = (from, path, bytes, options) => (mounted(from) ? from.write(path, bytes, options) : usb.writeCardFile(from, path, bytes, options));
export const renameCard = (from, path, name) => (mounted(from) ? from.rename(path, name) : usb.renameCard(from, path, name));
export const deleteCard = (from, path, folder) => (mounted(from) ? from.delete(path, folder) : usb.deleteCard(from, path));
export const makeCardFolder = (from, path, name) => (mounted(from) ? from.call("card_folder_make", { root: from.root, path: path.named(name).text }) : usb.makeCardFolder(from, path, name));
