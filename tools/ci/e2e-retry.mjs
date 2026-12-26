#!/usr/bin/env node
/**
 * Runs one shard of the browser tests and runs the tests that failed once more, in the same job. A test that passes the
 * second time is a flake: the job stays green and a warning names it. A test that fails twice fails the job.
 *
 *   node tools/ci/e2e-retry.mjs 1/4      the shard of "test/e2e/*.e2e.mjs" (node --test --test-shard)
 */
import { spawnSync } from "node:child_process";
import { mkdtempSync, readFileSync, existsSync } from "node:fs";
import { tmpdir } from "node:os";
import { join, relative } from "node:path";
import { fileURLToPath } from "node:url";

const root = fileURLToPath(new URL("../../", import.meta.url));
const reporter = fileURLToPath(new URL("./failed-tests-reporter.mjs", import.meta.url));
// More failures than this are a broken change, not a flake: running them again only costs time.
export const MAX_RETRIED = 5;

/** What to run again from the reporter's lines: whole files, and single tests by name per file; null if it cannot be. */
export function retryPlan(lines) {
  const whole = new Set();
  const tests = new Map();
  for (const line of lines) {
    if (!line.trim()) continue;
    const { file, name, kind, error } = JSON.parse(line);
    if (!file || file.includes("/e2e/support/")) return null;   // a support file has no tests of its own, running it always passes
    // A suite that failed because a test in it failed, and a test its failing parent cancelled, follow from another line.
    if (error === "subtestsFailed" || error === "cancelledByParent") continue;
    // A file that failed as a whole comes as a test named after its path; as a name pattern that would match nothing.
    if (kind === "test" && !name.endsWith(".mjs")) {
      if (!tests.has(file)) tests.set(file, new Set());
      tests.get(file).add(name);
    } else whole.add(file);   // a hook of a suite, or the file itself
  }
  for (const file of whole) tests.delete(file);
  const count = whole.size + [...tests.values()].reduce((n, s) => n + s.size, 0);
  if (count === 0 || count > MAX_RETRIED) return null;
  return { whole: [...whole].sort(), tests: [...tests].map(([file, names]) => ({ file, names: [...names].sort() })) };
}

const escape = s => s.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");

function run(args, failedFile) {
  const r = spawnSync(process.execPath, ["--test", "--test-timeout=300000", "--test-reporter=spec", "--test-reporter-destination=stdout",
    `--test-reporter=${reporter}`, `--test-reporter-destination=${failedFile}`, ...args], { cwd: root, stdio: "inherit" });
  return r.status === 0;
}

function report(name, failedAgain) {
  console.log(failedAgain ? `::error::failed twice: ${name}` : `::warning::flaky, passed on the second run: ${name}`);
}

const failedLines = file => existsSync(file) ? readFileSync(file, "utf8").split("\n") : [];
const rel = file => relative(root, file);

if (process.argv[1] === fileURLToPath(import.meta.url)) {
  const shard = process.argv[2];
  if (!/^\d+\/\d+$/.test(shard ?? "")) throw new Error("usage: e2e-retry.mjs I/N");
  const dir = mkdtempSync(join(tmpdir(), "e2e-retry-"));
  const first = join(dir, "first.jsonl");
  if (run([`--test-shard=${shard}`, "test/e2e/*.e2e.mjs"], first)) process.exit(0);
  const plan = retryPlan(failedLines(first));
  if (!plan) {
    console.log(`::error::the failures of shard ${shard} are not run again (more than ${MAX_RETRIED}, or not tied to a test file).`);
    process.exit(1);
  }
  console.log(`\nRunning the failed tests once more.`);
  const second = join(dir, "second.jsonl");
  let ok = true;
  if (plan.whole.length) ok = run(plan.whole, `${second}.whole`) && ok;
  if (plan.tests.length) {
    const patterns = plan.tests.flatMap(t => t.names).map(n => `--test-name-pattern=^${escape(n)}$`);
    ok = run([...patterns, ...plan.tests.map(t => t.file)], `${second}.tests`) && ok;
  }
  const again = new Set([...failedLines(`${second}.whole`), ...failedLines(`${second}.tests`)].filter(l => l.trim())
    .map(l => JSON.parse(l)).flatMap(f => [rel(f.file ?? ""), `${rel(f.file ?? "")}: ${f.name}`]));
  for (const file of plan.whole) report(`${rel(file)} (whole file)`, again.has(rel(file)));
  for (const t of plan.tests) for (const n of t.names) report(`${rel(t.file)}: ${n}`, again.has(`${rel(t.file)}: ${n}`));
  process.exit(ok ? 0 : 1);
}
