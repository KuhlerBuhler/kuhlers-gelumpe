import { test } from "node:test";
import assert from "node:assert/strict";
import { mkdtempSync, readFileSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { writeSeoFiles, notesHtml, SITE } from "../tools/site-seo.mjs";

test("the crawler files list every generated page, and each page points to its other language", () => {
  const dir = mkdtempSync(join(tmpdir(), "seo-"));
  try {
    const urls = writeSeoFiles(dir);
    const sitemap = readFileSync(join(dir, "sitemap.xml"), "utf8");
    for (const u of urls) assert.match(sitemap, new RegExp(`<loc>${u}</loc>`));
    assert.match(readFileSync(join(dir, "robots.txt"), "utf8"), new RegExp(`Sitemap: ${SITE}sitemap.xml`));
    const en = readFileSync(join(dir, "en/features/index.html"), "utf8");
    assert.match(en, /<html lang="en">/);
    assert.match(en, new RegExp(`<link rel="canonical" href="${SITE}en/features/" />`));
    assert.match(en, new RegExp(`hreflang="de" href="${SITE}features/"`));
    assert.match(readFileSync(join(dir, "features/index.html"), "utf8"), /<html lang="de">/);
    assert.match(readFileSync(join(dir, "en/changelog/index.html"), "utf8"), /<h2 id="v1\.4\.10">/);
  } finally {
    rmSync(dir, { recursive: true, force: true });
  }
});

test("release notes come out as escaped HTML", () => {
  assert.equal(notesHtml("**Fixed**\n- a <b> `c`\n\nend"), "<p><strong>Fixed</strong></p>\n<ul>\n<li>a &lt;b&gt; <code>c</code></li>\n</ul>\n<p>end</p>");
});
