/** Starts the installed Chrome, or what E2E_CHANNEL names. On Android that is Termux's Chromium, Playwright knows no channel there. */
import { spawnSync } from "node:child_process";

const android = process.platform === "android";
// Playwright has no cache folder for its own browsers on Android and throws while it loads.
if (android) process.env.PLAYWRIGHT_BROWSERS_PATH ||= "0";
const { chromium } = await import("playwright");

export function launchBrowser() {
  const channel = process.env.E2E_CHANNEL;
  if (!android) return chromium.launch({ channel: channel || "chrome" });
  if (channel) throw new Error(`E2E_CHANNEL=${channel}: there are no browser channels on Android, unset it to use Termux's Chromium`);
  const executablePath = spawnSync("sh", ["-c", "command -v chromium-browser"], { encoding: "utf8" }).stdout.trim();
  if (!executablePath) throw new Error("Chromium is missing: pkg install x11-repo && pkg install chromium");
  return chromium.launch({ executablePath, args: ["--no-sandbox"] });
}
