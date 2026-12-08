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

const TEXT = {
  de: {
    features: { title: "Features von blechtribe, der Firmware für die Korg Electribe 2", heading: "Was blechtribe kann",
      description: "Alle Funktionen von blechtribe, der kostenlosen Firmware für die Korg Electribe 2 und den Electribe 2 Sampler: was sie tun und wie du sie am Gerät erreichst." },
    changelog: { title: "Changelogs von blechtribe und Kuhler's GELUMPE", heading: "Changelogs",
      description: "Was sich in jeder Version von blechtribe, der Firmware für die Korg Electribe 2, und der App Kuhler's GELUMPE geändert hat." },
    how: "So geht's", where: "Gerät", open: "App öffnen", download: "App herunterladen", source: "Quellcode auf GitHub",
    other: "English", noNotes: "Für diese Version gibt es keine Notizen.",
    intro: "blechtribe ist eine kostenlose Firmware für die Korg Electribe 2 (Sampler, rot) und die Electribe 2 (Synth, blau). Sie läuft auf Korgs Original-Firmware 2.02. Kuhler's GELUMPE ist die App dazu: Firmware-Patcher, Editor und Emulator.",
  },
  en: {
    features: { title: "Features of blechtribe, the firmware for the Korg Electribe 2", heading: "What blechtribe can do",
      description: "Every function of blechtribe, the free firmware for the Korg Electribe 2 and Electribe 2 Sampler: what it does and how to reach it on the device." },
    changelog: { title: "Changelogs of blechtribe and Kuhler's GELUMPE", heading: "Changelogs",
      description: "What changed in each version of blechtribe, the firmware for the Korg Electribe 2, and the app Kuhler's GELUMPE." },
    how: "How", where: "Device", open: "Open the app", download: "Download the app", source: "Source code on GitHub",
    other: "Deutsch", noNotes: "There are no notes for this version.",
    intro: "blechtribe is a free firmware for the Korg Electribe 2 Sampler (red) and the Electribe 2 synth (blue). It runs on Korg's original firmware 2.02. Kuhler's GELUMPE is its app: firmware patcher, editor and emulator.",
  },
};

const PATH = { de: "", en: "en/" };
const url = (lang, page) => `${SITE}${PATH[lang]}${page}/`;

function page(lang, name, body) {
  const t = TEXT[lang];
  const other = lang === "de" ? "en" : "de";
  const root = lang === "de" ? "../" : "../../";
  return `<!doctype html>
<html lang="${lang}">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>${esc(t[name].title)}</title>
  <meta name="description" content="${esc(t[name].description)}" />
  <link rel="canonical" href="${url(lang, name)}" />
  <link rel="alternate" hreflang="de" href="${url("de", name)}" />
  <link rel="alternate" hreflang="en" href="${url("en", name)}" />
  <link rel="alternate" hreflang="x-default" href="${url("en", name)}" />
  <meta property="og:type" content="website" />
  <meta property="og:site_name" content="Kuhler's GELUMPE" />
  <meta property="og:title" content="${esc(t[name].title)}" />
  <meta property="og:description" content="${esc(t[name].description)}" />
  <meta property="og:url" content="${url(lang, name)}" />
  <meta property="og:image" content="${SITE}img/og.png" />
  <meta name="twitter:card" content="summary_large_image" />
  <link rel="icon" type="image/png" sizes="32x32" href="${root}img/favicon-32.png" />
  <style>body{font:16px/1.5 system-ui,sans-serif;max-width:46rem;margin:2rem auto;padding:0 1rem;color:#222}h2{margin-top:2rem}img{max-width:100%;height:auto}code{font-size:.95em}</style>
</head>
<body>
  <p><a href="${root}#${name}">${esc(t.open)}</a> · <a href="${REPO}/releases/latest">${esc(t.download)}</a> · <a href="${url(other, name)}" hreflang="${other}">${esc(t.other)}</a></p>
  <h1>${esc(t[name].heading)}</h1>
  <p>${esc(t.intro)}</p>
${body}
  <p><a href="${REPO}">${esc(t.source)}</a></p>
</body>
</html>
`;
}

function featuresBody(lang) {
  const table = lang === "de" ? de : en;
  const tr = key => table[key] ?? de[key];
  const t = TEXT[lang];
  const out = [];
  let group = "";
  for (const f of FEATURES) {
    if (f.group !== group) out.push(`  <h2>${esc(tr(f.group))}</h2>`);
    group = f.group;
    out.push(`  <h3 id="${esc(f.id)}">${esc(tr(f.title))}</h3>`);
    if (f.text) out.push(`  <p>${esc(tr(f.text))}</p>`);
    if (f.how) out.push(`  <p><strong>${esc(t.how)}:</strong> ${esc(tr(f.how))}</p>`);
    if (f.where?.length) out.push(`  <p><strong>${esc(t.where)}:</strong> ${f.where.map(w => esc(tr(`device.${w}`))).join(", ")}</p>`);
  }
  return out.join("\n");
}

function changelogBody(lang) {
  return RELEASE_NOTES.map(r => {
    const notes = r[lang] ?? r.de;
    return `  <h2 id="v${esc(r.version)}">${esc(r.version)}</h2>\n${notes ? notesHtml(notes) : `<p>${esc(TEXT[lang].noNotes)}</p>`}`;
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
  writeFileSync(join(dist, "llms.txt"), `# Kuhler's GELUMPE

> ${TEXT.en.intro} It is free and open source (AGPL-3.0). The app runs in the browser on this site or as a download for macOS, Windows and Linux.

## Pages

- [Features](${url("en", "features")}): every blechtribe function and how to reach it on the device
- [Changelogs](${url("en", "changelog")}): what changed in each version
- [Plugin API](${SITE}docs/plugins.en.md): how to write plugins for blechtribe
- [Features (Deutsch)](${url("de", "features")})
- [Changelogs (Deutsch)](${url("de", "changelog")})

## Links

- [Download the app](${REPO}/releases/latest)
- [Source code and README](${REPO})
`);
  return urls;
}
