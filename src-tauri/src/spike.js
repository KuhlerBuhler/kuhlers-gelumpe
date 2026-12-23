
// Throwaway: a line at the bottom with what the service measures while the firmware runs.
addEventListener("DOMContentLoaded", () => {
  const line = document.createElement("div");
  line.style.cssText = "position:fixed;left:0;right:0;bottom:0;z-index:99999;padding:4px 8px;font:12px monospace;background:#000;color:#0f0;pointer-events:none;white-space:pre-wrap";
  line.textContent = "Messung: noch kein Emulator";
  document.body.append(line);
  let port = 0, start = 0, booted = "", speeds = [];
  setInterval(async () => {
    let link = null;
    try { link = JSON.parse(sessionStorage.getItem("cee.emu")); } catch {}
    if (!link) { line.textContent = "Messung: noch kein Emulator"; return; }
    try {
      const s = await (await fetch(`http://127.0.0.1:${link.port}/status`, { headers: { "X-Emu-Token": link.token } })).json();
      if (s.state !== "running") { start = 0; booted = ""; speeds = []; }
      else {
        start ||= performance.now();
        if (s.booted && !booted) booted = `${((performance.now() - start) / 1000).toFixed(1)} s`;
        if (typeof s.speed === "number") speeds.push(s.speed);
      }
      const sorted = [...speeds].sort((a, b) => a - b);
      line.textContent = `${s.state} | Hauptbildschirm: ${booted || "-"} | Tempo jetzt ${s.speed ?? "-"}, Mitte ${sorted[sorted.length >> 1] ?? "-"}, min ${sorted[0] ?? "-"} (${speeds.length}) | Gerätezeit ${s.device_ms} ms${s.error ? " | " + s.error : ""}`;
    } catch (e) { line.textContent = `Messung: ${e.message}`; }
  }, 500);
});
