/** What the desktop app says about a computer and its models (ai_status in src-tauri/src/ai.rs), with the sizes of data/ai-models.json. */
import { readFileSync } from "node:fs";

const GB = 1024 ** 3;
const lock = JSON.parse(readFileSync(new URL("../../data/ai-models.json", import.meta.url), "utf8"));

/** `engine` runs the sound models on that computer, null when none does; `ram` and `free` in GB. */
export function aiStatus({ ram = 32, cores = 8, free = 100, engine = "mlx", installed = [] } = {}) {
  const phone = engine === "litert-app";
  const made = phone ? lock.models.filter(m => m.tool === "stems" || m.variants.some(v => v.engine === engine)) : lock.models;
  const models = made.map(({ id, tool, stems = [], ram: need, variants }) => {
    const runs = tool === "stems" ? "onnx" : engine;
    const variant = variants.find(v => v.engine === runs);
    const size = Object.values(variant?.files ?? {}).reduce((all, file) => all + file.size, 0);
    const there = installed.includes(id);
    return { id, tool, stems, ram: variant?.ram ?? need, engine: runs, size, missing: there ? 0 : size, room: variant?.room ?? 0, installed: there };
  });
  return {
    hardware: { platform: "macos-aarch64", system: "macOS 27.0", chip: "Apple M4", cores, memory: ram * GB, graphics: { name: "Apple M4", memory: null } },
    free: free * GB, models, install: null, job: null,
  };
}
