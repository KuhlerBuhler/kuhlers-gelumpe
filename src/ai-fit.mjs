/**
 * Which model of the Stem Extractor and Sample AI fits a computer. The desktop app reads the computer
 * (src-tauri/src/ai/hardware.rs) and lists the models of data/ai-models.json with what is still to load; the pages show
 * what comes out here.
 */
const GB = 1024 ** 3;
/** Unpacking needs more than the download itself, and some room should stay. */
const ROOM = 1.3;

/** The model each tool recommends, the strongest first: a computer takes the first one it has the memory and the engine for. */
const FIRST_CHOICE = {
  stems: [
    { id: "stems-4", ram: 8, cores: 4 },
    { id: "stems-2", ram: 0, cores: 0 },
  ],
  // The large sound model is meant for the Mac's graphics unit; a processor alone gets the small one.
  samples: [
    { id: "sound-medium", ram: 16, cores: 4, engine: "mlx" },
    { id: "sound-sfx", ram: 0, cores: 0 },
  ],
};

/** Memory as it is sold: the system reports a little less than the 16 GB on the box. */
export const memoryGb = bytes => Math.round(bytes / GB);

/**
 * How a model fits: "ok", "installed", or why not: "system" (nothing runs it here), "memory" (the computer has too
 * little), "space" (too little room on the disk).
 */
export function fitOf(model, { hardware, free }) {
  if (!model.engine) return "system";
  if (model.installed) return "installed";
  if (memoryGb(hardware.memory) < model.ram) return "memory";
  if (free < model.missing * ROOM + (model.room ?? 0)) return "space";
  return "ok";
}

/** The id of the model to recommend for a tool, null when none runs on this computer. */
export function recommended(tool, status) {
  const { hardware } = status;
  const pick = FIRST_CHOICE[tool].find(({ id, ram, cores, engine }) => {
    const model = status.models.find(m => m.id === id);
    return model && ["ok", "installed"].includes(fitOf(model, status)) &&
      memoryGb(hardware.memory) >= ram && hardware.cores >= cores && (!engine || model.engine === engine);
  });
  return pick?.id ?? null;
}

/** The model a job runs with: the one picked last while it is there, else the recommended one, else any that is there. */
export function modelFor(tool, status, picked) {
  const there = status.models.filter(m => m.tool === tool && m.installed).map(m => m.id);
  return [picked, recommended(tool, status)].find(id => there.includes(id)) ?? there[0] ?? null;
}
