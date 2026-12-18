/**
 * Crawler files for the published site. The app's tabs live in the URL hash, which search engines do not index, and
 * most AI crawlers do not run scripts, so Features and Changelogs also go out as plain HTML.
 */
import { mkdirSync, writeFileSync } from "node:fs";
import { join } from "node:path";
import { FEATURES } from "../site/app/features.mjs";
import de from "../site/app/i18n-de.mjs";
import en from "../site/app/i18n-en.mjs";
import { RELEASE_NOTES } from "../data/release-notes.mjs";

export const SITE = "https://gelumpe.morgenschiss.de/";
const REPO = "https://github.com/KuhlerBuhler/kuhlers-gelumpe";

const esc = s => String(s).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;");

/** The release notes' Markdown subset: paragraphs, "- " lists, **bold** and `code`. */
export function notesHtml(md) {
  const inline = s => esc(s).replace(/\*\*([^*]+)\*\*/g, "<strong>$1</strong>").replace(/`([^`]+)`/g, "<code>$1</code>");
  const out = [];
  let list = false;
  for (const line of md.split("\n")) {
    const item = /^\s*[-*] (.*)$/.exec(line);
    if (item) {
      if (!list) out.push("<ul>");
      list = true;
      out.push(`<li>${inline(item[1])}</li>`);
      continue;
    }
    if (list) out.push("</ul>");
    list = false;
    if (line.trim()) out.push(`<p>${inline(line.trim())}</p>`);
  }
  if (list) out.push("</ul>");
  return out.join("\n");
}

const TABLES = { de, en };
/** The text of `key` in `lang`, German where that table has none, as the app's t() does. */
const tr = (lang, key) => TABLES[lang][key] ?? de[key];

const KEYS = {
  features: { title: "seo.features.title", description: "seo.features.description", heading: "nav.features" },
  changelog: { title: "seo.changelog.title", description: "seo.changelog.description", heading: "nav.changelog" },
};
const PATH = { de: "", en: "en/" };
const url = (lang, page) => `${SITE}${PATH[lang]}${page}/`;

function page(lang, name, body) {
  const t = key => esc(tr(lang, key));
  const other = lang === "de" ? "en" : "de";
  const root = lang === "de" ? "../" : "../../";
  return `<!doctype html>
<html lang="${lang}">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>${t(KEYS[name].title)}</title>
  <meta name="description" content="${t(KEYS[name].description)}" />
  <link rel="canonical" href="${url(lang, name)}" />
  <link rel="alternate" hreflang="de" href="${url("de", name)}" />
  <link rel="alternate" hreflang="en" href="${url("en", name)}" />
  <link rel="alternate" hreflang="x-default" href="${url("en", name)}" />
  <meta property="og:type" content="website" />
  <meta property="og:site_name" content="${t("nav.brand")}" />
  <meta property="og:title" content="${t(KEYS[name].title)}" />
  <meta property="og:description" content="${t(KEYS[name].description)}" />
  <meta property="og:url" content="${url(lang, name)}" />
  <meta property="og:image" content="${SITE}img/og.png" />
  <meta name="twitter:card" content="summary_large_image" />
  <link rel="icon" type="image/png" sizes="32x32" href="${root}img/favicon-32.png" />
  <link rel="stylesheet" href="${root}design/colors.min.css" />
  <link rel="stylesheet" href="${root}design/root.min.css" />
  <style>.cee-seo-page{max-width:var(--page-max);margin:0 auto;padding:var(--space-12) var(--page-gutter);display:flex;flex-direction:column;gap:var(--space-3)}.cee-seo-page h2{margin-top:var(--space-8)}.cee-seo-nav{display:flex;flex-wrap:wrap;gap:var(--space-4)}</style>
</head>
<body>
  <main class="cee-seo-page">
  <nav class="cee-seo-nav"><a href="${root}#${name}">${t("seo.open")}</a><a href="${REPO}/releases/latest">${t("seo.download")}</a><a href="${url(other, name)}" hreflang="${other}">${esc(TABLES[other]["language.name"])}</a></nav>
  <h1>${t(KEYS[name].heading)}</h1>
  <p>${t("seo.intro")}</p>
${body}
  <p><a href="${REPO}">${t("seo.source")}</a></p>
  </main>
</body>
</html>
`;
}

function featuresBody(lang) {
  const t = key => esc(tr(lang, key));
  const out = [];
  let group = "";
  for (const f of FEATURES) {
    if (f.group !== group) out.push(`  <h2>${t(f.group)}</h2>`);
    group = f.group;
    out.push(`  <h3 id="${esc(f.id)}">${t(f.title)}</h3>`);
    if (f.text) out.push(`  <p>${t(f.text)}</p>`);
    if (f.how) out.push(`  <p><strong>${t("seo.how")}:</strong> ${t(f.how)}</p>`);
    if (f.where?.length) out.push(`  <p><strong>${t("seo.where")}:</strong> ${f.where.map(w => t(`device.${w}`)).join(", ")}</p>`);
  }
  return out.join("\n");
}

function changelogBody(lang) {
  return RELEASE_NOTES.map(r => {
    const notes = r[lang] ?? r.de;
    return `  <h2 id="v${esc(r.version)}">${esc(r.version)}</h2>\n${notes ? notesHtml(notes) : `<p>${esc(tr(lang, "seo.noNotes"))}</p>`}`;
  }).join("\n");
}

/** Writes the crawler files into `dist`; returns the URLs listed in sitemap.xml. */
export function writeSeoFiles(dist) {
  const urls = [SITE];
  for (const lang of ["de", "en"]) {
    for (const [name, body] of [["features", featuresBody], ["changelog", changelogBody]]) {
      const dir = join(dist, PATH[lang], name);
      mkdirSync(dir, { recursive: true });
      writeFileSync(join(dir, "index.html"), page(lang, name, body(lang)));
      urls.push(url(lang, name));
    }
  }
  writeFileSync(join(dist, "robots.txt"), `User-agent: *\nAllow: /\n\nSitemap: ${SITE}sitemap.xml\n`);
  writeFileSync(join(dist, "sitemap.xml"), `<?xml version="1.0" encoding="UTF-8"?>
<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
${urls.map(u => `  <url><loc>${u}</loc></url>`).join("\n")}
</urlset>
`);
  const link = (lang, label, href, text) => `- [${tr(lang, label)}${lang === "en" ? "" : ` (${tr(lang, "language.name")})`}](${href})${text ? `: ${tr(lang, text)}` : ""}`;
  writeFileSync(join(dist, "llms.txt"), [
    `# ${en["nav.brand"]}`, "", `> ${en["seo.intro"]}`, "",
    link("en", "nav.features", url("en", "features"), "seo.features.description"),
    link("en", "nav.changelog", url("en", "changelog"), "seo.changelog.description"),
    link("en", "nav.scripts", `${SITE}docs/plugins.en.md`),
    link("de", "nav.features", url("de", "features"), "seo.features.description"),
    link("de", "nav.changelog", url("de", "changelog"), "seo.changelog.description"),
    link("en", "seo.download", `${REPO}/releases/latest`),
    link("en", "seo.source", REPO),
    "",
  ].join("\n"));
  return urls;
}
