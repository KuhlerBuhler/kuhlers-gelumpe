/**
 * node --test reporter for tools/ci/e2e-retry.mjs: one JSON line per failed test or suite. `file` is the test file that ran it
 * (`entryFile`); `data.file` is where test() was called, for a shared suite a file under test/e2e/support/.
 */
export default async function* failedTests(source) {
  for await (const { type, data } of source) {
    if (type !== "test:fail") continue;
    yield JSON.stringify({ file: data.entryFile ?? data.file ?? null, name: data.name, kind: data.details?.type ?? null,
      error: data.details?.error?.failureType ?? null }) + "\n";
  }
}
