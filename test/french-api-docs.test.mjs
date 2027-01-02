import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";

const read = name => readFileSync(new URL(`../docs/${name}`, import.meta.url), "utf8");
const examples = source => [...source.matchAll(/```js\n([\s\S]*?)```/g)].map(m => m[1]);

test("the French start page shows the first plugin of the English one and leads to the English pages", () => {
  const french = read("plugins.fr.md");
  assert.deepEqual(examples(french), examples(read("plugins.en.md")).slice(0, 1));
  assert.ok(french.includes("(plugins.en.md#all-pages)"));
  assert.deepEqual([...french.matchAll(/\]\((plugins\/[^)]+)\)/g)].map(m => m[1]).filter(link => !link.endsWith(".en.md")), []);
});

test("the French start page is linked from the index and both other editions", () => {
  for (const file of ["README.md", "README.en.md", "plugins.md", "plugins.en.md"]) assert.ok(read(file).includes("(plugins.fr.md)"), file);
});
