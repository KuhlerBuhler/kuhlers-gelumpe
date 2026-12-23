
addEventListener("load", async () => {
  const box = document.createElement("pre");
  box.style.cssText = "position:fixed;inset:0;z-index:2147483647;margin:0;padding:16px;overflow:auto;background:#fff;color:#000;font:13px monospace;white-space:pre-wrap;overflow-wrap:anywhere";
  document.body.append(box);
  const say = t => { box.textContent += t + "\n"; };
  const call = (name, args) => window.__TAURI__.core.invoke(name, args);
  const status = (a, headers) => fetch(`http://127.0.0.1:${a.port}/status`, { headers });
  const step = async (name, f) => { const t = Date.now(); try { say(`OK    ${name}: ${await f()} (${Date.now() - t} ms)`); } catch (e) { say(`FEHLT ${name}: ${e}`); } };
  say("GELUMPE Emulator-Dienst, Test\n");
  let a;
  await step("Start", async () => { a = await call("emulator_start"); return "Port " + a.port; });
  if (!a) return;
  await step("Status", async () => { const j = await (await status(a, { "X-Emu-Token": a.token })).json(); return JSON.stringify({ selftest: j.selftest, helpers: j.helpers, state: j.state }); });
  await step("Ohne Schlüssel (401)", async () => { const s = (await status(a, {})).status; if (s !== 401) throw s; return s; });
  await step("Falscher Schlüssel (401)", async () => { const s = (await status(a, { "X-Emu-Token": "x" })).status; if (s !== 401) throw s; return s; });
  await step("Zweiter Start, gleicher Dienst", async () => { const b = await call("emulator_start"); if (b.port !== a.port) throw "anderer Port"; return b.port; });
  await step("Beenden", async () => { await call("emulator_stop"); for (let i = 0; i < 100; i++) { try { await status(a, { "X-Emu-Token": a.token }); } catch { return "beendet"; } await new Promise(r => setTimeout(r, 100)); } throw "läuft noch"; });
  await step("Neustart", async () => { a = await call("emulator_start"); return "Port " + a.port; });
  say("\nFertig. Der Dienst endet 60 s nach der letzten Nutzung von selbst, die Benachrichtigung verschwindet dann.");
});
