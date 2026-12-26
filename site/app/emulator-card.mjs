/**
 * The emulator's card as one of the cards of the page SD-Karte: a folder of the emulator service, read and changed through its routes
 * under /sd (tools/emu/server.py). A card that is in comes out for a change and goes in again, which the service does.
 */
import { MountedCard } from "./mounted-card.mjs";
import { t } from "./i18n.mjs";

const ROUTES = {
  card_folder_list: ["GET", "files"], card_file_read: ["GET", "file"], card_folder_make: ["POST", "folder"],
  card_rename: ["POST", "rename"], card_delete: ["POST", "delete"],
};

export class EmulatorCard extends MountedCard {
  /** `api(method, path, body)` asks the service and resolves to its answer, bytes or an object; `root` tells one card in the emulator from the next. */
  constructor(api, root) {
    super({ root, volume: t("card.inEmulator") });
    this.api = api;
    this.top = this.top.up(0);
  }

  async ask(method, route, query, body) {
    try { return await this.api(method, `/sd/${route}?${new URLSearchParams(query)}`, body); }
    catch (e) { throw e.status === 409 ? new Error(t("card.emulatorBusy")) : e; }
  }

  async call(name, { path, name: to = "" }) {
    const [method, route] = ROUTES[name];
    const answer = await this.ask(method, route, { path, name: to });
    if (route !== "files") return answer;
    this.space = { free: answer.free, total: answer.total };
    return answer.entries;
  }

  put(path, bytes, replace) { return this.ask("POST", "file", { path: path.text, replace: replace ? "1" : "0" }, bytes); }
}
