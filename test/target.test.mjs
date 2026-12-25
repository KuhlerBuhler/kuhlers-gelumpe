import { test } from "node:test";
import assert from "node:assert/strict";
import { chooseTarget, sendPlugin, targetLabel, findCards, PLUGIN_FOLDER } from "../site/app/target.mjs";
import { pickCard } from "../site/app/card-access.mjs";
import { ARCHIVE } from "../data/script/contract.mjs";

const bytes = Uint8Array.of(0x42, 0x4c, 0x45, 0x43);

function app(answers) {
  const asked = [];
  const invoke = async (command, args) => {
    asked.push([command, args]);
    const a = answers[command];
    return typeof a === "function" ? a(args) : a;
  };
  return { asked, __TAURI__: { core: { invoke } } };
}

test("the plugin folder on a card is the one the device reads", () => {
  assert.equal(`KORG/blechtribe/${PLUGIN_FOLDER}`, ARCHIVE.folder);
});

test("target: a connected device wins, the app is not asked for a card", async () => {
  const session = { device: { model: 0x24 } };
  const scope = app({ blech_cards: [{ root: "/Volumes/E2", volume: "E2" }] });
  assert.deepEqual(await chooseTarget({ session, scope }), { kind: "device", session });
  assert.deepEqual(scope.asked, []);
});

test("target in the app: one card found is the target, none or several say why", async () => {
  const one = await chooseTarget({ scope: app({ blech_cards: [{ root: "/Volumes/E2", volume: "E2" }] }) });
  assert.equal(one.kind, "card");
  assert.equal(one.card.name, "E2");
  assert.deepEqual(await chooseTarget({ scope: app({ blech_cards: [] }) }), { kind: "none", why: "target.none" });
  assert.deepEqual(await chooseTarget({ scope: app({ blech_cards: [{ root: "/a", volume: "A" }, { root: "/b", volume: "B" }] }) }),
    { kind: "none", why: "target.several", cards: ["A", "B"] });
});

const KORG = { root: "content://card/tree/1234-ABCD%3AKORG", volume: "SD card" };
/** The Android app; `ok` is the answer to the sentence that says which folder to open. */
const phone = (answers, ok = true) => ({ ...app(answers), __GELUMPE_MOBILE: { platform: "android" }, ui: { confirm: async () => ok } });
const commands = scope => scope.asked.map(([command]) => command);

test("on a phone a card opened before is the target without a question", async () => {
  const scope = phone({ blech_cards: [KORG] });
  const target = await chooseTarget({ scope });
  assert.deepEqual([target.kind, target.card.name], ["card", "SD card"]);
  assert.deepEqual(commands(scope), ["blech_cards"]);
});

test("on a phone without a known card the person opens its folder, and the file goes there", async () => {
  const scope = phone({ blech_cards: [], card_add: { card: KORG, korg: true } });
  await sendPlugin(await chooseTarget({ scope }), "Echo 1", bytes);
  assert.deepEqual(commands(scope), ["blech_cards", "card_add", "blech_card_write"]);
  assert.equal(scope.asked.at(-1)[1].root, KORG.root);
  assert.equal(targetLabel(null, [], scope), "plugins.toCard");
});

test("on a phone a folder that is not opened is no error, a folder without KORG is one", async () => {
  const no = phone({ blech_cards: [] }, false);
  assert.deepEqual(await chooseTarget({ scope: no }), { kind: "cancelled" });
  assert.deepEqual(commands(no), ["blech_cards"]);
  assert.deepEqual(await chooseTarget({ scope: phone({ blech_cards: [], card_add: null }) }), { kind: "cancelled" });
  await assert.rejects(chooseTarget({ scope: phone({ blech_cards: [], card_add: { card: KORG, korg: false } }) }), /KORG/);
});

test("on a phone Blechy looks at the card the app finds", async () => {
  const scope = phone({ blech_cards: [KORG], card_pick: "SD card", card_exists: true });
  const card = await pickCard(scope);
  assert.deepEqual([card.name, card.writable, await card.exists("SYSTEM.VSB")], ["SD card", true, true]);
  assert.deepEqual(scope.asked[1], ["card_pick", { root: KORG.root }]);
  assert.equal(await pickCard(phone({ blech_cards: [] }, false)), null);
});

test("a browser sees no card", async () => {
  assert.deepEqual(await findCards({}), []);
  assert.deepEqual(await chooseTarget({ scope: {} }), { kind: "none", why: "target.none" });
});

test("a plugin onto the card the app found: the app gets the card, the folder and the file name", async () => {
  const scope = app({ blech_cards: [{ root: "/Volumes/E2", volume: "E2" }], blech_card_write: "/Volumes/E2/KORG/blechtribe/Plugin/Echo-1.blech" });
  const target = await chooseTarget({ scope });
  assert.equal(await sendPlugin(target, "Echo 1", bytes), "Echo-1");
  assert.deepEqual(scope.asked.at(-1), ["blech_card_write", { root: "/Volumes/E2", folder: "Plugin", name: "Echo-1.blech", bytes: [...bytes] }]);
});

test("a plugin onto the device goes over USB as before", async () => {
  const written = [];
  const session = {
    device: { model: 0x24 },
    exclusive: fn => fn(),
    sender: {
      blech: { maxBlock: 256 },
      blechInfo: async () => ({ flags: 0xffffffff, maxBlock: 256 }),
      pluginWrite: async (b, name) => written.push([name, b]),
    },
  };
  assert.equal(await sendPlugin({ kind: "device", session }, "Echo", bytes), "Echo");
  assert.deepEqual(written, [["Echo", bytes]]);
});

test("the send button: Aufs Gerät with a device, Auf die Karte with a card, gone with neither", () => {
  const card = [{ root: "/Volumes/E2", volume: "E2" }];
  assert.equal(targetLabel({ device: { model: 0x24 } }, card), "plugins.toDevice");
  assert.equal(targetLabel(null, card), "plugins.toCard");
  assert.equal(targetLabel(null, []), null);
});

test("a card the app cannot write to gives an Error with the app's words", async () => {
  const scope = app({ blech_cards: [{ root: "/Volumes/E2", volume: "E2" }], blech_card_write: () => Promise.reject("Diese Karte ist nicht mehr da.") });
  const target = await chooseTarget({ scope });
  await assert.rejects(sendPlugin(target, "Echo", bytes), { message: "Diese Karte ist nicht mehr da." });
  const gone = app({ blech_cards: () => Promise.reject("kein Zugriff") });
  await assert.rejects(chooseTarget({ scope: gone }), { message: "kein Zugriff" });
});
