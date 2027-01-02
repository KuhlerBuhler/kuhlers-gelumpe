# Design System

Referenz für Farben, Schrift, Radien und Bewegung von GELUMPE. Abstände und die `cee-*`-Bausteine der App stehen in der
[DESIGN.md](../../DESIGN.md) im Hauptordner. Diese Datei **dokumentiert** die Tokens,
die **Quelle der Wahrheit ist der CSS-Code**:

- `colors.min.css`: semantische Farb-Tokens (`--color-*`)
- `root.min.css`: Aliase, Maße, Typo, Standard-Komponenten
- `COMPONENTS.md`: Komponenten-Nutzung (Buttons, Cards, Forms, …)

Regel: neue Werte (Farbe, Radius, Spacing, Font) müssen auf ein hier/dort definiertes
Token zurückgehen. Kein Inline-Literal wie `#cbd5e1` oder `14px`, wenn ein Token existiert.
Fehlt ein Token, erst in `colors.min.css`/`root.min.css` anlegen, dann referenzieren.

## Ein Farbschema, keine Themes

Es gibt **ein** dunkles Schema für die ganze App: Hintergrund fast reines Schwarz, Eisblau als einziger Akzent, Flächen
und Rahmen aus Weiß mit wenig Deckkraft.

## Farb-Tokens (`colors.min.css`)

### Hintergründe
| Token | Wert |
|-------|------|
| `--color-bg-page` | `#0a0a0b` (Seiten-Hintergrund) |
| `--color-bg-page-alt` | `#0e0e10` (Navbar) |
| `--color-bg-page-deep` | `#050505` |
| `--color-bg-popover` | `#121212f1` |

### Flächen / Surfaces
| Token | Wert | Verwendung |
|-------|------|------------|
| `--color-surface-panel` | `rgba(255,255,255,.06)` | Panels, Suche, Grundfläche der Karten (in der App `--cee-card` aus `app.css`) |
| `--color-surface-panel-alt` | `rgba(255,255,255,.04)` | kleine Kacheln, Listen-Container |
| `--color-surface-item` | `rgba(255,255,255,.14)` | |
| `--color-surface-item-muted` | `rgba(255,255,255,.08)` | Avatar, Icon-Hintergrund |
| `--color-surface-item-strong` | `rgba(255,255,255,.17)` | |
| `--color-surface-item-bright` | `rgba(255,255,255,.20)` | |

### Rahmen
| Token | Wert | Verwendung |
|-------|------|------------|
| `--color-border-strong` | `rgba(255,255,255,.16)` | Standard-Border von Panels, Knöpfen und Eingaben |
| `--color-border-muted` | `rgba(255,255,255,.10)` | Navbar-Linie, Achsen, Trenner |
| `--color-border-faint` | `rgba(255,255,255,.08)` | Listen-Trenner mobil |
| `--color-border-dashed` | `rgba(255,255,255,.22)` | gestrichelte Karten und Ablagefelder |

### Text
| Token | Wert | Verwendung |
|-------|------|------------|
| `--color-text-primary` | `#f4f4f5` | Primärtext |
| `--color-text-secondary` | `rgba(255,255,255,.72)` | Fließtext, Beschreibungen |
| `--color-text-muted` | `rgba(255,255,255,.55)` | Meta, Achsen (bleibt über 4.5:1) |

### Akzent (Eis-Platin)
| Token | Wert | Verwendung |
|-------|------|------------|
| `--color-accent-primary` | `#9ec3d1` | Icons, Balken, gewählter Tab und Chip, Hauptaktion |
| `--color-accent-primary-soft` | `#cfe1e8` | Link-Hover |
| `--color-accent-primary-contrast` | `#0b1417` | Text auf Akzent-Fläche (aktiver Filter-Chip) |
| `--color-accent-secondary` | `#c4c8cf` | Titan-Silber: zweite Diagramm-Serie |
| `--color-focus-ring` | `#88c0d0` | Fokusring, 2px, 2px Abstand |

### Status
| Token | Wert | Verwendung |
|-------|------|------------|
| `--color-status-ok` | `#22c55e` | Erfolg, Füllstand in Ordnung |
| `--color-status-ok-text` | `#4ade80` | Text bei Erfolg |
| `--color-status-error` | `#ef4444` | Fehler |
| `--color-status-error-text` | `#fca5a5` | Text bei Fehler |
| `--color-status-warn` | `#f59e0b` | Warnung |
| `--color-status-warn-text` | `#fcd34d` | Text bei Warnung |

Status nie nur über die Farbe zeigen: immer Icon **und** Wort (`stateText` in `site/app/state.mjs`), ohne Punkt und Pille.

### Daten

| Token | Wert | Zweck |
|---|---|---|
| `--chart-1..4` | Eis, Titan, Grün, Gold | Serienfarben |
| `--data-seq-1..5` | `#2f5d7c` bis `#d9694f` | sequentielle Skala kalt nach warm (Heatmap) |
| `--data-empty` | `rgba(255,255,255,.05)` | Zelle ohne Wert |

### Buttons (Glass)
Buttons bleiben transparent, die Border zeigt die Semantik: `btn primary` = grün,
`btn danger` = rot, default = neutral. Die Hauptaktion einer Seite ist `btn cee-primary` (`app.css`) mit Border in der
Akzentfarbe.

## Typografie

| Rolle | Schrift | Einsatz |
|-------|---------|---------|
| Display | **Sora** 700 | Überschriften h1/h2 |
| Text | **IBM Plex Sans** 400/500/600 | alles andere |
| Zahlen | **IBM Plex Mono** 500 | Code, Zeitangaben, Messwerte, Werte des Geräts |

Selbst gehostet unter `fonts/` (woff2, `latin` + `latin-ext`, SIL Open Font License). Die Seite fragt dafür keinen fremden Server.

| Element | Desktop | Mobil |
|---------|---------|-------|
| Seitentitel (`ui-page-title`) | `--text-4xl` (44px) / 700 | `--text-3xl` (32px) |
| Abschnitt (`ui-section-title`) | `--text-2xl` (26px) / 700 | `--text-xl` (20px) |
| h3 | `--text-lg` (18px) / 600 | gleich |
| Karte, Listenzeile | `--text-md` (15px) | gleich |
| klein / Meta | `--text-sm`, `-xs`, `-2xs` (14, 13, 12px) | gleich |

## Hintergrund

In den Einstellungen abschaltbar ("Hintergrund mit Partikeln"):
- **Alle Seiten:** BLECH-Look wie das README-Banner (`bg.js`): ruhiges Sternenfeld auf einem festen 1-Bit-Zellraster (quadratische Pixel, kein Anti-Aliasing, Zellgröße und Deckkraft über die `--cee-bg-*`-Tokens in `app.css`), Dither-Bänder an den Seiten und schwach gedithertes Treiben dazwischen, leichte Parallaxe zur Maus.
- **Easter Egg:** selten blinzeln die Blech-Augen aus dem Dither hoch (nur ab 640px Breite). Aus mit `data-eyes="off"` am Canvas oder `?bg-eyes=off`, sofort zum Testen mit `?bg-eyes=now`.
- **Variante:** `?bg=bands` lässt das Treiben weg, `?bg=off` blendet den Hintergrund aus.
- **Bewegung:** 12 Bilder pro Sekunde, Pause bei verstecktem Tab, bei `prefers-reduced-motion` ein statisches Bild ohne Augen.

## Radien (Komponenten)

| Komponente | Radius |
|------------|--------|
| `--radius` (global) | 24px |
| `.panel` | 20px |
| `.ui-card` | 12px (`--radius-sm`) |
| `.btn` | 14px (sm 10px, lg 16px, icon 10px) |
| `.input` / `.select` / `.textarea` | 12px |
| `.ui-chip` | 999px (Pille) |

## Regeln

1. **Tokens statt Literale.** Keine rohen Hex/rgba/px-Werte, wenn ein Token existiert.
2. **Standard-Klassen nicht re-definieren.** App-CSS darf `btn`, `ui-card`, `panel`,
   `title`, `input`, `toast`, `loader` etc. nicht überschreiben. Eigene Klassen der App
   tragen das Präfix `cee-`.
3. **Keine Farbverläufe, keine Emoji als Icons.** Flächen, Pillen, Knöpfe und Panels sind
   einfarbig (Token), nie `linear-/radial-/conic-gradient`. Erlaubt sind nur eine einfarbige
   Ebene `linear-gradient(var(--x), var(--x))` zum Übereinanderlegen und `mask-image` zum
   Ausblenden. Auch keine weichgezeichneten Farbflecken (`filter: blur` auf farbigen Flächen) als Ersatz. Icons sind Stroke-Icons im Stil von lucide (`site/app/icons.mjs`).
4. **Tipp-Flächen mindestens 44px**, auch für reine Icon-Buttons (mit `aria-label`).
5. **Vorhandene Standard-Komponente vor Eigenbau.**
6. **Nicht alles auf einmal zeigen.** Eine Seite zeigt zuerst das, was man meistens braucht:
   - Lange Listen zeigen die ersten 12 Zeilen und wachsen beim Scrollen von selbst (`growing()` in `site/app/controls.mjs`).
   - Zweitrangige Daten (Rohdaten, Vergleichswerte) stehen hinter
     einem Schalter (`ui-switch`) und sind ausgeblendet, bis man ihn einschaltet. Für ein reines
     An/Aus nie einen Chip oder Knopf nehmen.
   - Tabellen haben wenige Hauptspalten; alle weiteren Messwerte liegen in einem `ui-details`
     darunter. Werte pro Einzelschritt (pro Frage, pro Datei) werden zu einer Zeile je Objekt
     zusammengefasst, die Einzelwerte sind aufklappbar.
   - Live-Ausgaben sind ein festes Fenster mit den letzten Zeilen, kein scrollender Verlauf.

## Bewegung

Micro-Animationen sind Teil des Systems und greifen überall automatisch: Druck-Feedback,
Icons, die bei Hover ihre Aktion andeuten, versetzt pulsierende Skeletons, gestaffeltes
Aufsteigen beim Öffnen einer Seite, Einblenden beim Scrollen, `ui.busy()` für arbeitende
Knöpfe. Nur `scale`/`translate`/`rotate`/`opacity`, Druck 150 ms, Einblenden 320 ms, alles
aus bei `prefers-reduced-motion: reduce`. Details und Tabelle: `COMPONENTS.md`, "Bewegung".

## Ergänzende Maße

In `root.min.css` definiert: `--space-1/2/3/4/5/6/8/12` = 4/8/12/16/20/24/32/48px,
`--control-target-min` = 44px, `--font-size-readout` = 1.5rem für numerische Anzeigen.
Neue App-Layouts referenzieren diese Maße.

`.btn.icon` und `input`/`select`/`textarea` wachsen unter `@media (pointer: coarse)` auf
44px bzw. 16px Schriftgröße: 36px trifft sich am Finger schlecht, und unter 16px zoomt
iOS Safari beim Fokussieren die Seite. Zeigergeräte behalten die kompakte Größe.
Offen: `.btn.sm` unterschreitet 44px.
