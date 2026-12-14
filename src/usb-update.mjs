/**
 * The firmware update over USB (tools/patch/blech_sysex.py, FILE READ and FILE BEGIN): the editor reads the update file from
 * the card of the connected Electribe, the patcher puts BLECH on it, and the result goes back as KORG/<folder>/System/SYSTEM.VSB.
 * The flash is written by Korg's own update afterwards, started on the device; nothing here writes the flash.
 *
 * A patched file cannot be patched again, so the unpatched one is kept beside it as ORIGINAL.BIN the first time; every later
 * update starts from that. A file that already has BLECH is updated in place (src/blech-update.mjs) or its original rebuilt (restoreOriginal in src/patcher.mjs).
 */
import { BLECH } from "./protocol.mjs";
import { text, TextError } from "./text.mjs";
import { sha256 } from "./firmware.mjs";

/**
 * What SYSTEM.VSB or ORIGINAL.BIN is made when its copy did not come back whole: this many zero bytes. The firmware has no rename and no
 * delete for these two files and FILE BEGIN cannot make an empty one, so this is the nearest to no file: Korg's own header check (no
 * "KORG") refuses it on every firmware, update-guard by its size too, and fetchUpdateFile takes it for a missing file.
 */
export const VOID_SIZE = 0x100;

/** Why the connected device cannot do it, as a text (src/text.mjs); null when it can. */
export function unsupported(info) {
  if (!info) return text("usbupdate.noBlech");
  if (!(info.flags & BLECH.FLAG_FILE)) return text("usbupdate.tooOld");
  return null;
}

/** The device's BLECH INFO for its own model byte, and the block size set on the sender. */
export async function prepare(session) {
  const model = session.device?.model;
  if (model == null) throw new TextError("usbupdate.notConnected");
  const info = await session.sender.blechInfo(model);
  const why = unsupported(info);
  if (why) throw new TextError(why.key);
  if (!session.sender.blech) session.sender.blech = { maxBlock: info.maxBlock, pipeline: !!(info.flags & BLECH.FLAG_PIPELINE), model };
  return model;
}

/**
 * The file the update starts from: ORIGINAL.BIN when the card has one, else SYSTEM.VSB.
 * @returns {Promise<{bytes: Uint8Array, fromOriginal: boolean}>}
 */
export function fetchUpdateFile(session, onProgress) {
  return session.exclusive(async () => {
    const model = await prepare(session);
    const kept = await session.sender.fileSize(model, true);
    if (kept && kept !== VOID_SIZE) return { bytes: await session.sender.fileRead(kept, model, onProgress, true), fromOriginal: true };
    const size = await session.sender.fileSize(model);
    if (!size || size === VOID_SIZE) throw new TextError("usbupdate.noVsb");
    return { bytes: await session.sender.fileRead(size, model, onProgress), fromOriginal: false };
  });
}

/**
 * `bytes` as SYSTEM.VSB (`other`: ORIGINAL.BIN), then read back whole and checked by size and SHA-256. The firmware reads every block back
 * already, this catches what that cannot: a send that stops halfway, a block that went to the wrong place. On any failure the file is made
 * VOID_SIZE zero bytes, so SOFTWARE UPDATE finds nothing to flash instead of a broken file, and the error goes on. There is no temp file and
 * rename: the firmware has neither (tools/patch/blech_sysex.py), and the first block at offset 0 makes the file anew anyway.
 */
async function writeChecked(sender, bytes, model, onProgress, other = false) {
  try {
    await sender.fileWrite(bytes, model, onProgress, other);
    const size = await sender.fileSize(model, other);
    if (size !== bytes.length) throw new TextError("usbupdate.verify");
    if (await sha256(await sender.fileRead(size, model, undefined, other)) !== await sha256(bytes)) throw new TextError("usbupdate.verify");
  } catch (e) {
    try { await sender.fileWrite(new Uint8Array(VOID_SIZE), model, undefined, other); }
    catch { /* the line is gone: the file stays short, which update-guard refuses by its size */ }
    throw e;
  }
}

/**
 * The patched file as SYSTEM.VSB; with `original` (the first time) the unpatched one goes beside it as ORIGINAL.BIN first. Each is read
 * back and checked before the next step; SYSTEM.VSB is not touched when ORIGINAL.BIN did not come back whole.
 */
export function storeUpdateFile(session, patched, original, onProgress) {
  return session.exclusive(async () => {
    // nothing at or under VOID_SIZE is a firmware: refused before the card is touched, so an old SYSTEM.VSB is not emptied for it
    if (!(patched?.length > VOID_SIZE) || (original && !(original.length > VOID_SIZE))) throw new TextError("usbboot.notVsb");
    const model = await prepare(session);
    const total = patched.length + (original?.length ?? 0);
    if (original) await writeChecked(session.sender, original, model, done => onProgress?.(done, total), true);
    const base = original?.length ?? 0;
    await writeChecked(session.sender, patched, model, done => onProgress?.(base + done, total));
  });
}

/** The name a plugin file gets on the card: its own id when that is a valid name, else the id with every other character as "-", cut to 16. */
export function pluginFileName(id) {
  const name = String(id ?? "").replace(/[^A-Za-z0-9_-]/g, "-").slice(0, BLECH.NAME_MAX);
  return name || "plugin";
}

/** A .blech onto the card of the connected device, as KORG/blechtribe/Plugin/<name>.blech; MANAGE PLUGINS in the BLECH menu lists it. */
export function storePlugin(session, id, bytes, onProgress) {
  return session.exclusive(async () => {
    const model = await prepare(session);
    const info = await session.sender.blechInfo(model);
    if (!(info.flags & BLECH.FLAG_PLUGIN)) throw new TextError("usbupdate.pluginsTooOld");
    const name = pluginFileName(id);
    try {
      await session.sender.pluginWrite(bytes, name, model, onProgress);
    } catch (e) {
      // the firmware does not make the folder itself (docs/plugins.md); a card error at the first block is most likely that
      if (e.status === BLECH.STATUS.FILE) throw new TextError("usbupdate.noPluginFolder");
      throw e;
    }
    return name;
  });
}

/**
 * Doom onto the card of the connected device: `wad` as KORG/blechtribe/Doom/doom.wad, then `bin` as doom.bin beside it, where the
 * Doom loader reads them (SHIFT + TAP at power-on). doom.bin goes last, so a send that stops halfway leaves no complete pair; both
 * sizes are asked again at the end. `onProgress(done, total)` in bytes of both files, `signal` stops it between two blocks.
 */
export function storeDoom(session, { bin, wad }, onProgress, signal) {
  return session.exclusive(async () => {
    const model = await prepare(session);
    const info = await session.sender.blechInfo(model);
    // the blue Electribe 2 never says it: its set has no Doom loader
    if (!(info.flags & BLECH.FLAG_DOOM)) throw new TextError(session.device?.model === 0x23 ? "usbdoom.blue" : "usbdoom.tooOld");
    const total = wad.length + bin.length;
    await session.sender.doomFileWrite(wad, model, done => onProgress?.(done, total), true, signal);
    await session.sender.doomFileWrite(bin, model, done => onProgress?.(wad.length + done, total), false, signal);
    if (await session.sender.doomFileSize(model, true) !== wad.length || await session.sender.doomFileSize(model) !== bin.length) throw new TextError("usbdoom.size");
  });
}

/**
 * A name typed by the user as the device takes it for a firmware file of the boot menu: spaces become "-", letters lose their accents,
 * everything but letters, digits, "_" and "-" goes, cut to NAME_MAX. Null when nothing is left, or for SYSTEM, the name of the update
 * file itself, which the device refuses in any case.
 */
export function bootFileName(input) {
  const name = String(input ?? "").normalize("NFD").replace(/[̀-ͯ]/g, "").replace(/ß/g, "ss").trim()
    .replace(/\s+/g, "-").replace(/[^A-Za-z0-9_-]/g, "").slice(0, BLECH.NAME_MAX);
  return name && name.toUpperCase() !== "SYSTEM" ? name : null;
}

/** The device's INFO, refused with a text when it keeps no firmware files for the boot menu (an older BLECH, or the blue Electribe 2). */
async function bootFilesReady(session) {
  const model = await prepare(session);
  const info = await session.sender.blechInfo(model);
  if (!(info.flags & BLECH.FLAG_BOOT_FILES)) throw new TextError(model === 0x23 ? "usbboot.blue" : "usbboot.tooOld");
  return model;
}

/**
 * The firmware files on the card of the connected device, KORG/blechtribe/System/*.VSB, the ones the boot menu lists (MENU held at power-on):
 * `{ file, name, size, system }` in folder order, `system` for SYSTEM.VSB (the update file, never deleted from here), `name` the part the
 * device takes for a delete, null for a name it does not (written with a card reader).
 */
export function listBootFiles(session) {
  return session.exclusive(async () => {
    const model = await bootFilesReady(session);
    return (await session.sender.folderList(model))
      .filter(row => !row.folder && !row.name.startsWith(".") && /\.vsb$/i.test(row.name))
      .map(row => {
        const base = row.name.slice(0, -4);
        const system = base.toUpperCase() === "SYSTEM";
        return { file: row.name, name: !system && bootFileName(base) === base ? base : null, size: row.size, system };
      });
  });
}

/**
 * `bytes`, a whole firmware file, onto the card as KORG/blechtribe/System/<name>.VSB beside SYSTEM.VSB, where the boot menu finds it; a file of
 * that name is replaced. Every block is read back by the device; at the end the size is asked from the folder. On any failure the file is
 * deleted again, so the boot menu never shows half a firmware (it would refuse one by its size anyway). Returns the file's name on the card.
 */
export function storeBootFile(session, name, bytes, onProgress, signal) {
  return session.exclusive(async () => {
    const file = bootFileName(name);
    if (!file || file !== name) throw new TextError("usbboot.badName");
    if (bytes?.length !== BLECH.FILE_LIMIT) throw new TextError("usbboot.notVsb");
    const model = await bootFilesReady(session);
    try {
      await session.sender.bootFileWrite(bytes, file, model, onProgress, signal);
      const row = (await session.sender.folderList(model)).find(r => r.name.toUpperCase() === `${file}.VSB`.toUpperCase());
      if (row?.size !== bytes.length) throw new TextError("usbboot.verify");
    } catch (e) {
      try { await session.sender.bootFileDelete(file, model); }
      catch { /* the line is gone: the file stays short, which the boot menu refuses by its size */ }
      throw e;
    }
    return `${file}.VSB`;
  });
}

/** Deletes KORG/blechtribe/System/<name>.VSB from the card; `name` as listBootFiles gives it. SYSTEM.VSB is never deleted. */
export function deleteBootFile(session, name) {
  return session.exclusive(async () => {
    if (!name || bootFileName(name) !== name) throw new TextError("usbboot.badName");
    const model = await bootFilesReady(session);
    await session.sender.bootFileDelete(name, model);
  });
}

/** "<name>.bmp" or "<name>.blla" as `{ name, blla }`, the parts PLUGIN BEGIN takes for a file of KORG/blechtribe/Media; null for any other. */
export function mediaFileParts(file) {
  const m = new RegExp(`^([A-Za-z0-9_-]{1,${BLECH.NAME_MAX}})\\.(bmp|blla)$`, "i").exec(String(file ?? ""));
  return m ? { name: m[1], blla: m[2].toLowerCase() === "blla" } : null;
}

/**
 * True when `file` (a start image .bmp or a loading animation .blla) can go over USB onto the card of the device on `session`: its BLECHTRIBE
 * says FLAG_MEDIA_FILES. A loading animation only on the Sampler, the blue Electribe 2 plays none.
 */
export function mediaOverUsb(session, file) {
  const parts = mediaFileParts(file);
  const blech = session?.device?.blech;
  if (!parts || !blech || session.sender?.disconnected || !(blech.flags & BLECH.FLAG_MEDIA_FILES)) return false;
  return !parts.blla || session.device.model !== 0x23;
}

/**
 * `bytes` as KORG/blechtribe/Media/<file> on the card of the connected device, where the start reads the start image (splash.bmp) and the
 * loading animation (loading.blla); a file of that name is replaced, a missing folder is made. Every block is read back by the device; at the
 * end the size is asked from the folder. On any failure the file is deleted again, so the start never reads half a file.
 */
export function storeMediaFile(session, file, bytes, onProgress) {
  return session.exclusive(async () => {
    const parts = mediaFileParts(file);
    if (!parts || !bytes?.length || bytes.length > BLECH.MEDIA_LIMIT) throw new RangeError(`media file ${file}, ${bytes?.length} bytes`);
    const model = await prepare(session);
    const info = await session.sender.blechInfo(model);
    if (!(info.flags & BLECH.FLAG_MEDIA_FILES)) throw new TextError("usbmedia.tooOld");
    try {
      await session.sender.mediaFileWrite(bytes, parts.name, parts.blla, model, onProgress);
      const row = (await session.sender.folderList(model, 256, BLECH.LIST_MEDIA)).find(r => r.name.toUpperCase() === file.toUpperCase());
      if (row?.size !== bytes.length) throw new TextError("usbmedia.verify");
    } catch (e) {
      try { await session.sender.mediaFileDelete(parts.name, parts.blla, model); }
      catch { /* the line is gone: the file stays as far as it came */ }
      throw e;
    }
    return file;
  });
}
