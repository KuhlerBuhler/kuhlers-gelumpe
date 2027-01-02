/** What the emulator setup needs on Android (Termux), where PyPI has no Unicorn package and pip builds it from source. */
import { spawnSync } from "node:child_process";
import { lstatSync, symlinkSync } from "node:fs";
import { join } from "node:path";

export const PACKAGES = { python3: "python", cmake: "cmake", clang: "clang", make: "make" };
const installed = tool => !spawnSync(tool, ["--version"], { stdio: "ignore" }).error;

/** The Termux packages that are missing for the build. */
export const missingPackages = (has = installed) => Object.keys(PACKAGES).filter(tool => !has(tool)).map(tool => PACKAGES[tool]);

/** Unicorn's binding looks for libunicorn.so on Android, the build installs only libunicorn.so.2. */
export function linkUnicorn(lib) {
  const link = join(lib, "libunicorn.so");
  if (!lstatSync(link, { throwIfNoEntry: false })) symlinkSync("libunicorn.so.2", link);
}
