/**
 * The desktop app's side of the Stem Extractor and Sample Generator (src-tauri/src/ai.rs) without a model: a load and a job
 * move on a step with every ai_status, and what comes out are short tones. `window.__ai` holds the state for a test to
 * read or to change; `fail` is the code the next load or job ends with.
 */
export async function aiApp(page, status, results = {}) {
  await page.addInitScript(({ status, results }) => {
    const STEPS = 4;
    const ai = window.__ai = { status, results: { stems: [], samples: [], ...results }, asked: [], song: 0, fail: null, hold: false };
    const model = id => ai.status.models.find(m => m.id === id);
    /** A second of a tone as 16 bit stereo WAV, another pitch for each name. */
    const tone = (name, seconds) => {
      const rate = 44100;
      const frames = Math.round(rate * seconds);
      const view = new DataView(new ArrayBuffer(44 + frames * 4));
      const tag = (at, text) => [...text].forEach((c, i) => view.setUint8(at + i, c.charCodeAt(0)));
      tag(0, "RIFF"); view.setUint32(4, 36 + frames * 4, true); tag(8, "WAVEfmt "); view.setUint32(16, 16, true);
      view.setUint16(20, 1, true); view.setUint16(22, 2, true); view.setUint32(24, rate, true); view.setUint32(28, rate * 4, true);
      view.setUint16(32, 4, true); view.setUint16(34, 16, true); tag(36, "data"); view.setUint32(40, frames * 4, true);
      const pitch = 110 * (1 + (name.charCodeAt(0) % 7));
      for (let i = 0; i < frames; i++) for (const side of [0, 2]) view.setInt16(44 + i * 4 + side, 6000 * Math.sin((2 * Math.PI * pitch * i) / rate), true);
      return view.buffer;
    };
    const step = () => {
      const { install, job } = ai.status;
      if (ai.hold) return;
      if (install && !install.error) {
        install.done = Math.min(install.total, install.done + install.total / STEPS);
        if (ai.fail) { install.error = ai.fail; ai.fail = null; model(install.model).missing = install.total - install.done; }
        else if (install.done >= install.total) { Object.assign(model(install.model), { installed: true, missing: 0 }); ai.status.install = null; }
      }
      if (job && !job.error && !job.result) {
        job.progress = Math.min(1, job.progress + 1 / STEPS);
        if (ai.fail) { job.error = ai.fail; ai.fail = null; }
        else if (job.progress >= 1) {
          const { order } = job;
          job.result = String(1700000000000 + ai.asked.length);
          ai.results[job.tool].unshift({ id: job.result, title: order.title, model: order.model, created: Number(job.result), took: 1100, seconds: order.seconds || 1, bytes: 176444, ...(job.tool === "stems" ? { stems: model(order.model).stems } : { seed: order.seed }), ...order.notes });
        }
      }
    };
    const commands = {
      ai_status: () => { step(); return structuredClone(ai.status); },
      ai_install: ({ model: id }) => { const m = model(id); ai.status.install = { model: id, done: m.size - m.missing, total: m.size, unpacking: false, error: null }; },
      ai_install_stop: () => { ai.status.install.error = "cancelled"; model(ai.status.install.model).missing = ai.status.install.total - ai.status.install.done; },
      ai_remove: ({ model: id }) => { const m = model(id); Object.assign(m, { installed: false, missing: m.size }); },
      ai_song: (bytes, options) => { if (options.headers["x-first"]) ai.song = 0; ai.song += bytes.length; },
      ai_start: ({ order }) => { ai.status.job = { tool: model(order.model).tool, model: order.model, title: order.title, order, progress: 0, started: Date.now(), error: null, result: null }; },
      ai_stop: () => { ai.status.job = null; },
      ai_results: ({ tool }) => structuredClone(ai.results[tool]),
      ai_result_read: async ({ tool, id, name }) => {
        const { seconds, files } = ai.results[tool].find(r => r.id === id);
        return files ? (await fetch(`${files}${name}.wav`)).arrayBuffer() : tone(name, seconds);
      },
      ai_result_remove: ({ tool, id }) => { ai.results[tool] = ai.results[tool].filter(r => r.id !== id); },
    };
    window.__TAURI__ = { core: { Channel: class {}, invoke: async (command, args, options) => {
      if (!(command in commands)) throw new Error(`no ${command} in this test`);
      if (command !== "ai_status") ai.asked.push([command, args instanceof Uint8Array ? args.length : args]);
      return commands[command](args, options);
    } } };
  }, { status, results });
}
