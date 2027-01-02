#!/usr/bin/env node
/**
 * What the pull request behind a merge commit has already checked, for the push run of .github/workflows/verify-patches.yml.
 * GitHub keeps the caches of a pull request from develop, so its results come from the artifacts of its own run.
 *
 *   node tools/ci/pr-results.mjs <merge commit> <key>      needs GITHUB_TOKEN (actions: read, pull-requests: read)
 *
 * Prints, for $GITHUB_OUTPUT:
 *   passed=<run>    that run passed every case module on the same files (verify-key.mjs): nothing is left to check
 *   results=<run>   that run's task results; tools/emu/taskcache.py takes each one only for the same firmware and files
 * A line is missing when there is no such run, and the check runs as usual. The results are pickled, so they are only
 * taken from a run of this workflow on a branch of this repository.
 */
import { fileURLToPath } from "node:url";

const WORKFLOW = "verify-patches.yml";

/** The merged pull request of this repository that made the commit, or undefined. */
export function mergedPull(pulls, sha, repo) {
  return pulls.find(p => p.merged_at && p.merge_commit_sha === sha && p.head.repo?.full_name === repo);
}

/** The passed runs of the pull request's branch, newest first; older ones belong to an earlier use of the branch name. */
export function passedRuns(runs, pull, repo) {
  return runs
    .filter(r => r.event === "pull_request" && r.conclusion === "success" && r.path.split("@")[0] === `.github/workflows/${WORKFLOW}`)
    .filter(r => r.head_repository?.full_name === repo && r.head_branch === pull.head.ref && r.created_at >= pull.created_at)
    .sort((a, b) => (a.created_at < b.created_at ? 1 : -1));
}

/** { passed, results } from the runs, newest first, each with the names of its artifacts that are still there. */
export function choose(runs, key) {
  return {
    passed: runs.find(r => r.artifacts.includes(`verify-passed-${key}`))?.id,
    results: runs.find(r => r.artifacts.some(name => name.startsWith("task-done-")))?.id,
  };
}

async function api(path) {
  const response = await fetch(`https://api.github.com/repos/${process.env.GITHUB_REPOSITORY}${path}`, {
    headers: {
      Accept: "application/vnd.github+json",
      Authorization: `Bearer ${process.env.GITHUB_TOKEN}`,
      "X-GitHub-Api-Version": "2022-11-28",
    },
  });
  if (!response.ok) throw new Error(`${path}: ${response.status} ${await response.text()}`);
  return response.json();
}

async function artifacts(run) {
  const names = [];
  for (let page = 1; ; page++) {
    const { artifacts: list } = await api(`/actions/runs/${run}/artifacts?per_page=100&page=${page}`);
    names.push(...list.filter(a => !a.expired).map(a => a.name));
    if (list.length < 100) return names;
  }
}

if (process.argv[1] === fileURLToPath(import.meta.url)) {
  const [sha, key] = process.argv.slice(2);
  if (!/^[0-9a-f]{40}$/.test(sha ?? "") || !/^[0-9a-f]{64}$/.test(key ?? "")) throw new Error("usage: pr-results.mjs <merge commit> <key>");
  const repo = process.env.GITHUB_REPOSITORY;
  let pull;
  // The push run can start before GitHub lists the pull request at its merge commit.
  for (let i = 0; i < 4 && !pull; i++) {
    if (i) await new Promise(done => setTimeout(done, 5000));
    pull = mergedPull(await api(`/commits/${sha}/pulls?per_page=100`), sha, repo);
  }
  if (!pull) {
    console.error(`${sha}: no merged pull request of ${repo}`);
  } else {
    const query = `event=pull_request&status=success&per_page=100&branch=${encodeURIComponent(pull.head.ref)}`;
    const { workflow_runs } = await api(`/actions/workflows/${WORKFLOW}/runs?${query}`);
    const runs = [];
    for (const { id } of passedRuns(workflow_runs, pull, repo).slice(0, 10)) runs.push({ id, artifacts: await artifacts(id) });
    const found = choose(runs, key);
    console.error(`pull request ${pull.number}: ${runs.length} passed runs, same files checked in ${found.passed ?? "none"}, task results in ${found.results ?? "none"}`);
    for (const [name, id] of Object.entries(found)) if (id) console.log(`${name}=${id}`);
  }
}
