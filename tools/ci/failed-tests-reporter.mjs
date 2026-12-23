/** node --test reporter for tools/ci/e2e-retry.mjs: one JSON line per failed test or suite. */
export default async function* failedTests(source) {
  for await (const { type, data } of source) {
    if (type !== "test:fail") continue;
    yield JSON.stringify({ file: data.file ?? null, name: data.name, kind: data.details?.type ?? null,
      error: data.details?.error?.failureType ?? null }) + "\n";
  }
}
