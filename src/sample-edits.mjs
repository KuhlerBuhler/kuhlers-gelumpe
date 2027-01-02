/**
 * The staged changes to a sample file, as the Samples page shows them: every sample as an item with its slot and its editable values,
 * undo and redo, and what planChange needs to write them. Nothing here touches the file.
 */
import { parseSampleFile, planChange, entryFromWav, editEntry, recordFields, wavChunks, FIRST_USER, LAST_USER, HEADER } from "./sample-file.mjs";
import { optimizeWav, OptimizeSkip } from "./sample-optimize.mjs";

/** The values of a sample that can change; `level` is +12 dB, `loop` its loop start as the record has it. */
const FIELDS = ["slot", "name", "category", "tune", "level", "oneShot", "loop"];
const FACTS = ["rate", "bits", "channels", "frames", "tagNo", "layout", "dataSize", "length", "problem"];
const pick = (from, keys) => Object.fromEntries(keys.map(k => [k, from[k]]));
const isUserSlot = slot => slot >= FIRST_USER && slot <= LAST_USER;

/** One entry as a file of its own, so the parser can read its facts. */
function entryAsFile(entry, slot) {
  const out = new Uint8Array(HEADER + entry.length);
  out.set(new TextEncoder().encode("e2s sample all"), 0);
  out[14] = 0x1a;
  new DataView(out.buffer).setUint32(16 + 4 * slot, HEADER, true);
  out.set(entry, HEADER);
  return out;
}

const is24Bit = wav => { const { fmt } = wavChunks(wav); return fmt?.size >= 16 && wav[fmt.at + 14] === 24; };

const loopBytes = head => new DataView(head.buffer, head.byteOffset).getUint32(44, true);

let ids = 0;
/** An item for a sample of a parsed file; `first` holds the values it has in the file, `entry` where it lies there. */
function itemOf(sample) {
  const values = { slot: sample.slot, name: sample.name, ...(sample.record ? { ...recordFields(sample.record.bytes), loop: loopBytes(sample.record.bytes) } : { category: null, tune: 0, level: false, oneShot: true, loop: 0 }) };
  return { id: ++ids, ...pick(sample, FACTS), ...values, first: values, entry: sample, editable: !!sample.record && !sample.problem };
}

/**
 * An item for a WAV that is not in the file yet. The WAV is kept: a blue Electribe that connects later takes no optimized one, and the
 * item is made again without it. `skip` says why it was not optimized ("bits" or "tune").
 */
export function itemFromWav(wav, slot, name, { optimize = false } = {}) {
  let from = wav, tune, skip = null;
  if (optimize) {
    try { ({ wav: from, tune } = optimizeWav(is24Bit(wav) ? entryFromWav(wav, slot, name) : wav)); }
    catch (e) { if (!(e instanceof OptimizeSkip)) throw e; skip = e.reason; }
  }
  const bytes = entryFromWav(from, slot, name, { tune });
  return { ...itemOf(parseSampleFile(entryAsFile(bytes, slot)).samples[0]), entry: null, bytes, wav, optimize, skip };
}

/** The same place in `next`, which holds the audio of `item` at another length. */
const loopAt = (loop, item, next) => Math.round((loop / (2 * item.channels)) * (next.frames / item.frames)) * 2 * next.channels;

/** The staged changes to `parsed`, whose header is `header`. */
export function sampleEdits(header, parsed) {
  const start = parsed.samples.map(itemOf);
  let items = start;
  let undone = [];
  let done = [];

  const stage = next => { done.push(items); undone = []; items = next; };
  const changedFields = item => FIELDS.filter(k => item[k] !== item.first[k]);
  const at = slot => items.find(i => i.slot === slot);

  const api = {
    get items() { return items; },
    get canUndo() { return done.length > 0; },
    get canRedo() { return undone.length > 0; },
    at,
    get: id => items.find(i => i.id === id),
    taken: () => new Set(items.map(i => i.slot)),
    undo() { if (done.length) { undone.push(items); items = done.pop(); } },
    redo() { if (undone.length) { done.push(items); items = undone.pop(); } },
    reset() { if (api.dirty()) stage(start); },

    /** New values for the items named by `ids`. */
    edit(ids, values) { stage(items.map(i => (ids.includes(i.id) ? { ...i, ...values } : i))); },
    remove(ids) { stage(items.filter(i => !ids.includes(i.id))); },
    /** Puts new items in; one that is on a slot already makes room, and its successor is marked `successor`. */
    put(added) {
      const slots = new Set(added.map(i => i.slot));
      stage([...items.filter(i => !slots.has(i.slot)), ...added.map(i => (at(i.slot) ? { ...i, successor: true, played: at(i.slot).played } : i))]);
    },
    /**
     * The slots the samples of the user slots get when they follow each other in the order of `compare`, by id, without those that stay.
     * @param {Set<number>} [skip] slots that stay free
     */
    inOrder(compare, skip = new Set()) {
      const moving = items.filter(i => isUserSlot(i.slot) && i.editable);
      const held = new Set([...skip, ...items.filter(i => !moving.includes(i)).map(i => i.slot)]);
      const to = new Map();
      let slot = FIRST_USER;
      for (const item of moving.sort(compare)) {
        while (held.has(slot)) slot++;
        if (item.slot !== slot) to.set(item.id, slot);
        slot++;
      }
      return to;
    },
    /** Gives the samples the slots of `to`, as inOrder() tells them; `played` keeps the slot the patterns have a sample on, null for none. */
    order(to) { stage(items.map(i => (to.has(i.id) ? { ...i, slot: to.get(i.id), played: api.playedSlot(i) } : i))); },
    /** The sample that patterns mean by `slot`: order() moved it, or it lies there. */
    heard(slot) { return items.find(i => i.played === slot) ?? items.find(i => i.slot === slot && i.played === undefined); },
    /** The slot the patterns have a sample on, null when they mean another one by it. */
    playedSlot(item) { const slot = item.played === undefined ? item.slot : item.played; return slot !== null && api.heard(slot) === item ? slot : null; },
    /**
     * What the patterns that play `slots` have to change after order(), the new slot by the old one. A pattern whose sample is gone
     * while another one lies on its slot gets a free one, from the last on.
     */
    patternMoves(slots) {
      const from = [...slots];
      const held = new Set([...api.taken(), ...from]);
      const moves = new Map();
      let free = LAST_USER;
      for (const slot of from) {
        const item = api.heard(slot);
        if (!item && at(slot)) while (held.has(free)) free--;
        const to = item ? item.slot : at(slot) && free >= FIRST_USER ? free-- : slot;
        if (to !== slot) moves.set(slot, to);
      }
      return moves;
    },
    /**
     * Puts an item on another slot; two user slots swap when the target is taken.
     * @returns {"moved"|"swapped"|"range"|"taken"|"same"} what came of it
     */
    move(id, slot) {
      const item = api.get(id);
      if (item.slot === slot) return "same";
      if (!isUserSlot(slot)) return "range";
      const other = at(slot);
      if (other && !(isUserSlot(item.slot) && other.editable)) return "taken";
      stage(items.map(i => (i === item ? { ...i, slot } : i === other ? { ...i, slot: item.slot } : i)));
      return other ? "swapped" : "moved";
    },
    /** Puts items on the first free user slots, in one step; says how many found one. */
    moveToFree(ids) {
      const taken = api.taken();
      const to = new Map();
      let slot = FIRST_USER;
      for (const id of ids) {
        while (taken.has(slot)) slot++;
        if (slot > LAST_USER) break;
        to.set(id, slot++);
      }
      if (to.size) stage(items.map(i => (to.has(i.id) ? { ...i, slot: to.get(i.id) } : i)));
      return to.size;
    },
    /** Makes the optimized items again, without optimizing while a blue Electribe is connected; undo and redo keep up. */
    setOptimizing(on) {
      const made = new Map();
      const again = i => {
        if (!i.wav || !i.optimize || i.skip) return i;
        if (!made.has(i)) {
          const next = itemFromWav(i.wav, i.first.slot, i.first.name, { optimize: on });
          made.set(i, { ...next, ...pick(i, FIELDS), ...pick(i, ["id", "bpm", "played", "successor"]), optimize: true, tune: i.tune + next.first.tune - i.first.tune, loop: i.loop === i.first.loop ? next.first.loop : loopAt(i.loop, i, next) });
        }
        return made.get(i);
      };
      items = items.map(again);
      done = done.map(list => list.map(again));
      undone = undone.map(list => list.map(again));
    },

    /** "new", "moved", "edited" or "kept" */
    state(item) {
      if (!item.entry) return "new";
      const changed = changedFields(item);
      return changed.includes("slot") ? "moved" : changed.length ? "edited" : "kept";
    },
    counts() {
      const states = items.map(api.state);
      const kept = items.filter(i => i.entry);
      return {
        added: states.filter(s => s === "new").length,
        moved: states.filter(s => s === "moved").length,
        edited: kept.filter(i => changedFields(i).some(k => k !== "slot")).length,
        removed: start.length - kept.length,
      };
    },
    dirty: () => Object.values(api.counts()).some(Boolean),
    plan() {
      const kept = new Map(items.filter(i => i.entry).map(i => [i.entry.slot, i]));
      return planChange(header, parsed, {
        remove: start.filter(i => !kept.has(i.entry.slot)).map(i => i.entry.slot),
        edit: [...kept].filter(([, i]) => changedFields(i).length).map(([slot, i]) => [slot, pick(i, changedFields(i))]),
        add: items.filter(i => !i.entry).map(i => ({ slot: i.slot, bytes: api.entryBytes(i, i.bytes) })),
      });
    },
    /** The bytes of an item's entry with its staged values; `raw` is the entry as it lies in the file or was made. */
    entryBytes: (item, raw) => (changedFields(item).length ? editEntry(raw, pick(item, changedFields(item))) : raw),
  };
  return api;
}
