# Agent instructions

Shared instructions for every agent working in this repository (Claude, Codex, others).
Kuhler's GELUMPE is the app for BLECHTRIBE, a firmware patch for the Korg Electribe 2 (red
Sampler and blue Synth, firmware 2.02, Korg's original or Hacktribe). It patches the user's own
`SYSTEM.VSB` (Firmware Patcher), runs it in an emulator, brings a device back (the Blechy page, `#rescue`), edits effects
(Studio), writes plugins for the device and puts changes on the device only after a linter and the
emulator have checked them. What it does and why is in [README.md](README.md) and
[docs/README.md](docs/README.md). Read the page that matches your task before you start; do not
duplicate its content here.

Where the code lives:

| Part | Where |
|---|---|
| The page (the app's UI) | `site/index.html`, `site/app/*.mjs`, `site/app.css`, `site/app/*.css` |
| UI texts, eleven languages | `site/app/i18n-<lang>.mjs`, loaded by `site/app/i18n.mjs` |
| Firmware Patcher and rescue page | `site/app/patcher.mjs`, `site/app/rescue.mjs`, `src/patch.mjs`, `tools/patch/apply.mjs` |
| Browser logic (formats, linter, patcher, plugin compiler) | `src/`, `src/script/` |
| Plugin API contract (`API_VERSION`, calls, events) | `data/script/contract.mjs`, catalog in `data/script/presets.mjs` |
| Device knowledge | `data/map/` (fields), `data/findings.mjs` (behaviour), `data/patches/*.json` (built patches) |
| Firmware patches (ARM assembler and Python builders) | `tools/patch/` (`script_*.s` is the runtime: menu, VM, plugin API) |
| Emulator and its cases | `tools/emu/`, cases in `tools/emu/*_cases.py` |
| ESX-1 emulator (SH-3 core, board, service, start phase and check) and its assembler | `tools/esx/emu/` (the service shares `tools/emu/http_service.py`, the check `taskcache.py`, `progress.py`, `check_shards.py` and `shard_weights.py`), assembler in `tools/esx/patch/` |
| CI helpers | `tools/ci/`, `.github/workflows/` |
| Desktop and Android app (Tauri) | `src-tauri/` |
| The app's design system | `site/design/`, its example page in `tools/designsystem/` |
| Stem Extractor and Sample Generator (workers, model list) | `tools/ai/`, `src-tauri/src/ai/` |
| Release notes | `release-notes/X.Y.Z.md`, built into `data/release-notes.mjs` |

## Setup

Node 20 or newer, Python 3.10 or newer for the emulator. Details, environment variables and the
emulator setup are in [docs/development.md](docs/development.md) and [docs/emulator.md](docs/emulator.md).

```bash
npm ci               # Playwright and CodeMirror sources for the browser tests
npm run setup:emu    # tools/emu/.venv with Unicorn
```

A fresh git worktree has neither `node_modules` nor `tools/emu/.venv`. Run both commands there, or
symlink the venv of the main checkout (`ln -s <main>/tools/emu/.venv tools/emu/.venv`): the patch tools
and `tools/verify-patches.mjs` start `tools/emu/.venv/bin/python` and fail without it. Both are
gitignored; never commit them or a symlink to them.

In VS Code, F5 runs `npm start` and opens the editor at `http://127.0.0.1:8737` (`.vscode/launch.json`, `.vscode/tasks.json`).

## Short commands

Use these instead of writing the steps out again. A step you write out for the third time belongs in `tools/gel.mjs`.

```bash
node tools/gel.mjs pr 1232                         # state of a pull request and every check that is not green
node tools/gel.mjs log 1232                        # the errors of its red checks, without the rest of the log
node tools/gel.mjs search "who lets the pad go"    # where or how something works, asks the grepai index
node tools/gel.mjs worktree feat/new-effect        # worktree from origin/develop with node_modules, venv and runtime patches
node tools/gel.mjs build SYSTEM.VSB BLECH.VSB      # runtime patches plus the BLECH set; --blue, --beta X.Y.Z
```

`pr` and `log` need `gh`, `search` needs [grepai](https://github.com/yoanbernabeu/grepai) with an index of this repository.

## Build and test

```bash
npm test             # everything that runs without hardware and without Korg data
npm run test:e2e     # the page in Chrome against the simulated device
npm run test:all     # unit and browser tests side by side
npm run test:emu     # emulator tests, need E2_VSB (E2_STOCK_VSB, E2_BLUE_VSB for the other builds)
E2_VSB=/path/SYSTEM.VSB E2_PATTERNS=/path/backup.e2sallpat npm run test:local   # own files
ESX_FW_DIR=/path/folder ESX_EMU_REQUIRED=1 node --test test/esx-emu.test.mjs test/esx-emulator.test.mjs test/esx-emulator-service.test.mjs test/esx-emulator-update.test.mjs   # ESX-1 emulator and its service with its own .BFS, .BSS, .BDS
node --test test/docs.test.mjs   # after a change to README*, AGENTS.md or docs/
```

Every local test entry point first waits until the machine is quiet (`tools/load-gate.mjs`, CPUs below 80 % busy
over a 2 s sample and at least 10 % memory free, not the load average) and gives up after 20 minutes; `GELUMPE_LOAD_GATE=off` skips it, see [docs/development.md](docs/development.md).

Run `npm test` and `npm run test:e2e` before you call something done. Never mark a fix as
done without a failing test that now passes or a check in the browser or emulator. On a loaded
machine use `GELUMPE_JOBS=2 node --test --test-concurrency=1 "test/*.test.mjs"`.

Before the first push of a change:

- When the change alters behaviour, search `test/` and `tools/emu/*_cases.py` for cases that still expect the old
  behaviour (old value, text or limit) and update them in the same commit.
- Rebuild the generated files the change affects and commit the tracked ones: `node tools/patch-layout.mjs --write`
  after a change in code length, `node tools/release-notes.mjs build` after a change in `release-notes/`.
- Run the few test files that cover the change, not the whole suite; CI runs the rest.

Firmware patches are checked in the emulator with your own original `SYSTEM.VSB` (never in the repo):

```bash
node tools/patch/apply.mjs --vsb SYSTEM.VSB --set data/patches/blech.json --out BLECH.VSB   # prints the check.py command
tools/emu/.venv/bin/python tools/emu/check.py --base SYSTEM.VSB --patched BLECH.VSB --quick   # start scenarios only, minutes
tools/emu/.venv/bin/python tools/emu/check.py --base SYSTEM.VSB --patched BLECH.VSB --cases menu_cases   # start scenarios plus these case modules
tools/emu/.venv/bin/python tools/esx/emu/check.py --base ESX0102N.BSS --patched NEW.BSS --fw-dir /path/folder   # ESX-1: a changed OS, start ways, start phase, DSP
```

Cases on the executed DSP code (`blackfin_swap_cases`, `blackfin_cases`) need a Blackfin worker built outside the
repository (`tools/dsp/build_qemu.py ~/gelumpe-dsp/worker`); how to build, choose and run it is in
[docs/emulator.md](docs/emulator.md), "Blackfin-Worker: QEMU oder GNU". A worker test that fails locally but
not in CI usually means a worker built from older `tools/dsp/` sources: rebuild it before you look for a bug.

The full `check.py` (all case modules) takes hours on a loaded machine. Locally run `--quick` and the
case modules your change touches; CI runs the rest (see below). The blue Electribe uses
`data/patches/blech-synth.json` and its own original. Stop a hanging run by its PID, never with
`pkill -f check.py`: other sessions may run their own.

## Hard rules

- **No Korg data in the repository, ever.** No firmware image, no slice of one, no factory
  pattern, no sample, not even as a test fixture. `*.VSB`, the ESX-1 firmware files (`*.BFS`,
  `*.BSS`, `*.BDS`), its user data (`*.BUS`) and NAND images of the ESX-1 emulator (`*.nand`), pattern backups and sample
  files are gitignored. Tests build their own data
  (`test/helpers.mjs`). The Korg data guard closes a pull request that carries any.
- `.e2/factory-profile.json` is derived from the user's firmware and gitignored for the same reason.
- `thoughts/` is local working state and gitignored: never add files from it.
- **Never send anything to a real device without the owner's consent.** The emulator is the
  place to try things first. The bootloader is never touched.
- Everything in `src/` except `node.mjs` must run in a browser. No `node:` imports outside
  `src/node.mjs`, `bin/`, `tools/` and `test/`.
- **The device map in `data/map/` describes every field once.** Evidence takes one of four
  forms, enforced by `test/map.test.mjs`: `measure:<date>/<name>` with a file in
  `docs/messungen/`, `factory-check:<name>` with a check in `test/factory-checks.mjs`,
  `korg-spec:<section>`, or `derived:<source>`. A pointer at a document is not evidence.
  Behaviour knowledge goes into `data/findings.mjs`. `src/layout.mjs` is only a view, add no
  numbers to it. `data/map/fx-params.mjs` is generated by `node tools/units-to-map.mjs`, never
  edit it by hand. See [docs/geraetekarte.md](docs/geraetekarte.md).
- **Records are edited, never built**, and the 7-bit packing needs care with lengths that leave
  a remainder of six. Both traps are explained in [docs/geraetekarte.md](docs/geraetekarte.md).
- Own CSS classes carry the prefix `cee-`. Standard `ui-*` classes are not redefined. Use
  tokens instead of raw colours or pixel values. Read [DESIGN.md](DESIGN.md) before UI work: it lists
  the tokens, the spacing levels and the components of the page.
- `site/design/` is the app's own design system, with its own rules and components. Change tokens and
  `ui-*` components there, and keep `site/design/COMPONENTS.md` in line.
- Infos, warnings and errors go to the toast (`site/app/toast.mjs`), never as a line in the page. A toast says only what
  the page does not show by itself: none for a connection, a rename, a deletion or a cancel. A
  progress line of a running step may stay in the page.
  Fixed content that stands in for a view that cannot work here (the emulator tab on the website,
  a help text that belongs to the page) is not a message and stays in the page as `cee-note`.
- **Every UI text goes through `t()`.** A new key goes into `site/app/i18n-de.mjs` and into all ten
  other tables with the same `{placeholders}` and markup; German text in `site/index.html` sits next to
  its `data-i18n` key. `test/i18n.test.mjs` fails on hard-coded text and on a key missing in any language. The first part of a
  key is all lowercase (`card.phone.pick`, not `phoneCard.pick`), the test does not see other keys.
  The effect catalog and the device map keep their German text in `data/`; `localize()` looks it up by that text in
  `site/app/i18n-<lang>-device.mjs`. A changed or new text needs its entry in all ten, `test/fx-catalog-text.test.mjs`
  names what is missing.
- A file field's `accept` names extensions or MIME types, never both (Linux app, `test/file-accept.test.mjs`). The chooser of
  the Android app hides the app's own file types such as `.blla` next to a known type: build such a field with `fileAccept()` from
  `site/app/fields.mjs`.
- Device menu paths are written as `Menü -> BLECH -> CUSTOMIZATION`, app paths by the sidebar group:
  `Gerät -> Studio`.
- The firmware writes its settings to the SD card (`KORG/blechtribe/`). The one exception are the BLECH
  settings: the flash is their main store (two sectors `0x7FD000` and `0x7FE000`), every save goes there, with a card
  in as well (only when the values differ from what the flash holds); a card settings file wins at start, and a card
  swapped in after a start with a card is written there only after MENU on its "SAVE TO FLASH?" prompt or the next change
  ([docs/messungen/2026-11-13-einstellungen-flash.md](docs/messungen/2026-11-13-einstellungen-flash.md)).
  Do not add other flash writes. AUTO SAVE only triggers the firmware's own save of the Global values into its own
  sector, the path WRITE and power-off use; that sector is written more often, and its wear on a device
  is not measured ([docs/messungen/2026-11-09-auto-save.md](docs/messungen/2026-11-09-auto-save.md)).
- Usage analytics require explicit, revocable opt-in and a complete approved configuration; see
  [docs/analytics.md](docs/analytics.md). Never transmit private file contents, names or paths, or gameplay data
  through app analytics.
- **The design system page** `tools/designsystem/` (`/designsystem/` on the local server) shows the tokens and
  components with the app's own CSS and modules. A new component gets an example there. The page is a dev route
  (`DEV_ROUTES` in `tools/serve.mjs`), never part of `site/`, the website or the app; `test/design.test.mjs` holds that.
- A new linter rule has a severity and a message that says what was observed. Not seen on
  hardware yet means `warn`, not `error` ([docs/linter.md](docs/linter.md)).
- Every address was measured on hardware with firmware 2.02 and Hacktribe. Hold a claim against
  the factory presets of the same unit before it becomes a rule or a map entry.

## Docs

Where things live: [docs/README.md](docs/README.md) is the index, [docs/glossary.md](docs/glossary.md) explains the
terms. Both have English twins, [docs/README.en.md](docs/README.en.md) and [docs/glossary.en.md](docs/glossary.en.md). The knowledge itself stays in `docs/`, do not copy it into this file.

The docs are written in the author's own voice, in German. README, `docs/README.md`, `docs/glossary.md`, `docs/plugins.md`,
every page in `docs/plugins/`, `docs/patcher.md` and `docs/original-zurueck.md` have English twins (`*.en.md`); change both.
`docs/plugins.fr.md` is only a French start page that leads to the English pages.
Link a technical term to the glossary on its first use in a page (`[VSB](glossary.md#vsb)`; an English page links
`glossary.en.md`), and add a term to both glossaries when a new page needs one. The anchor ids are the same in both
languages, German headings carry an explicit `<a id="...">`, so keep the id when you rename a heading. The English
index lists the `.en.md` twin where one exists, else the German page.
The privacy and provider-notice drafts may contain the explicitly approved public operator name and contact address.
Other docs name no person other than in the sentence that explains the project name, and they carry no
agent working vocabulary. No em or en dashes anywhere, no absolute personal paths, relative links only.
`test/docs.test.mjs` fails on dead links, absolute user paths, those names and dashes, and on a
`korg.*` call that a German plugin page names but its English twin does not.
Mark facts as measured, derived or open, and keep measurement files at their paths, because
`data/` and `test/` point at them. A new file in `docs/messungen/` gets a line in its README, under its topic.
Docs state what holds now; before and after belong in commits and release notes. Ideas that are not built go to
`docs/ideen.md`, not into the feature pages.

## Firmware patches

- **Core features are built into the firmware**, with a switch under `Menü -> BLECH -> FEATURES`
  (Key Pads, Filter Toggle, LAST PATTERN, STEREO 1 PAD, AUTO SAVE, GLIDE CHAIN, GLIDE SWITCH). A catalog plugin is for extras, not
  for playing features. Screens use the firmware's own look: its value window for a value, the file
  browser for a list, never a hand-drawn screen.
- A new patch is `tools/patch/<name>.py` (builder), `data/patches/<name>.json` (and `-synth.json` for
  the blue), an entry in the set `data/patches/blech.json` or `blech-synth.json`, cases in
  `tools/emu/<name>_cases.py`, a row in the table of [docs/patcher.md](docs/patcher.md) and a
  measurement in `docs/messungen/`. Add the case module to `tools/ci/verify-scope.mjs`;
  `test/verify-scope.test.mjs` fails otherwise. Give the case module's id prefix an area in
  `TEST_AREAS` (`data/rescue.mjs`); `test/rescue.test.mjs` fails otherwise.
  When you register the case module in `tools/emu/check.py`, also collect its result into the report
  (`done.pop(0)` and `checks.extend`): a started group whose result is never collected shifts the result list,
  and the start evaluation fails with `KeyError: 'blocks'` in `bootmap.combine`.
- A patch that changes the DSP boot stream fails the start check `dsp_stream` unless its JSON is listed in
  `DSP_PATCHES` in `tools/emu/check.py`. List it only after the QEMU DSP core shows the patch's OFF setting
  bit-identical (`tools/dsp/tube_qemu.py`).
- DSP code that polls a word the ARM writes over the host port has to drop its cache line first (`FLUSHINV`, see `poll_state`
  in `tools/patch/ifx_quiet_dsp.s`): the DSP caches the page `0x01F00000`. The QEMU worker has no data cache, so the emulator
  stays green while the device never sees the write.
- The DSP has 10752 cycles per sample for everything. Measure new code in the audio path on a file patched with the whole BLECH
  set, not on Korg's original (`tools/dsp/ifx_quiet_qemu.py --budget`, case `ifx-native:budget`); the numbers are in
  [docs/messungen/2026-11-24-ifx-dsp-last.md](docs/messungen/2026-11-24-ifx-dsp-last.md).
- `tools/patch/arm.py` has no character literals: `#'0'` is read as the number 0 (`#'7'` as 7), not as ASCII,
  and without an error. Write `#0x30`. It also has no `.hword`; use `.word` or `.byte`.
  A second `.equ` of the same name overwrites the first without an error, and the runtime's `script_*.s` files share one symbol
  table: give the constants of a module their own prefix (`BLD_`, `KEYS_`). `EV_` names are the plugin event numbers.
- The runtime patches (`data/patches/script-runtime*.json`) are built, not committed: `npm test`,
  `npm start`, `npm run serve`, `build:site`, `build:sidecar`, `check_sets.mjs` and `verify-patches.mjs`
  build what is missing or older than the sources (`tools/patch/ensure-runtime.mjs`); by hand
  `node tools/patch/ensure-runtime.mjs --force`. Never commit them. Other patches keep their file in
  `data/patches/` and have their builder next to them in `tools/patch/`.
- Runtime code lives in MORE3 (`tools/patch/script_hooks.py`). New RAM goes into an area declared in
  `ram_areas()` or the patch's `ram` list; `test/patch-ram.test.mjs` fails when two patches claim the
  same RAM. A word inside a block that is already in use collides silently, check the block first. The test sees only your
  tree: before you take a free area, search the branches of the open firmware pull requests for it too
  (`git grep -nE '0xC01[0-9A-F]{5}' origin/<branch> -- tools/patch`).
- Memory in the DSP address space is declared under `dspRam` in the patch JSON (exactly this key, another one is not checked) and
  has to lie in a free run of `data/dsp-ram.mjs`.
- Code hooked into a task that runs from power-on (for example CommandTask at `0xC002A628`) already runs in the start phase, even
  when it returns at once. Declare its span in `startPhase` in `tools/patch/script_hooks.py` and add it to
  `test_public_patch_manifest` in `tools/patch/test_script_hooks.py`, else the start check `start_phase` fails.
  On the path that runs during the start it loads no literal (`ldr rX, =...`): the check counts it as changed data that the start
  reads. Build the address with `mov` and `orr`, and expect the patch's own RAM to read `0xFF` there (`tools/patch/rec_chain.py`).
- A new or moved hook of `pattern-switch` goes into `WORDS` in `test/pattern-switch.test.mjs`.
- After adding or moving a sample-swap hook site, update `data/hooks.mjs` and `SITES` in
  `test/sample-swap.test.mjs`; when the code length changes, run `node tools/patch-layout.mjs --write` and commit
  `data/patch-layout.json`. The unit tests fail otherwise.
- An address on the blue Electribe goes through `tools/patch/synthaddr.py`; an emulator case that pokes
  firmware RAM has to translate its address the same way.
- Runtime code that uses red or Hacktribe addresses with no blue twin goes into its own `tools/patch/script_*.s`
  with a `script_*_none.s` stub for the synth build (file list in `tools/patch/script_hooks.py`). In a shared
  file the synth build stops with "the synth build has no entry for".
- `data/patches/verified.json` holds the checksums of patched copies that passed the full check (`hardware: "blue"`: the start scenarios). Do not
  edit it by hand: the workflow Verify patches writes it on the release pull request. Locally
  `node tools/verify-patches.mjs <stock> <synth> <hacktribe>` does the same with the original files.

## Plugin API

- `data/script/contract.mjs` is the one source. Ids are never reused or renumbered; a new call, event
  or error goes at the end of its list and raises `API_VERSION` (its `since`). `test/script-contract.test.mjs`
  pins the numbers.
- A plugin write acts like the hardware: the same MIDI CC the knob or key sends, the same window the
  firmware shows (a plugin may switch the window off). Prove a new write against the hardware path in
  the emulator, with a case in `tools/emu/plugin_api<N>_cases.py`.
- That includes the way to the sound engine. A part write (`script_seq_set_part_value_glue` in
  `tools/patch/script_seq.s`) does the part edit, then the parameter set (`HW_PARAM_SET` in
  `tools/patch/script_hooks.py`) for knob values and CUTOFF, the dispatcher refresh (flag 1, `PART_REFRESH`)
  for `sample`, `modType`, `ifxType` and `filterType`, and the part panel message for the filter LEDs, as the
  control does. A twin probe compares these calls, not only pattern RAM, screen, LEDs and MIDI
  ([docs/messungen/2026-11-09-plugin-part-dsp.md](docs/messungen/2026-11-09-plugin-part-dsp.md)).
- Document every new call, property, event and setting in `data/plugin-docs/reference.mjs`: one entry with a short example in
  the recommended way of writing (state is a property, `korg.tempo = 1200`; actions are calls), on the page it belongs to
  (`data/plugin-docs/pages.mjs`). Sentence and ranges come from the contract and its texts. Then run
  `node tools/plugin-reference.mjs` and `node tools/plugin-coverage.mjs`; they write the parts between
  `<!-- reference -->` and similar marks in [docs/plugins/](docs/plugins/), the text around them is written by hand.
  `test/plugin-reference.test.mjs` fails on a missing entry, an example that does not run, or a page that is out of date.
- An older way of writing stands only on [docs/plugins/old-calls.md](docs/plugins/old-calls.md) (`OLD_CALLS`). How the runtime
  works inside is in [docs/hintergrund/plugin-technik.md](docs/hintergrund/plugin-technik.md).

## Branches, pull requests and releases

- Feature pull requests go to `develop`. `main` only takes the release pull request `release/X.Y.Z`
  (or `develop`) -> `main`, which the workflow Release merge merges after an approval and green checks.
  A fix that a running release needs goes to `develop` first and then as its own pull request to
  `release/X.Y.Z`.
- English commit messages and PR descriptions, using the template in `.github/pull_request_template.md`.
  State what changed and why, and what was tested on a real device and what not. Do not add AI
  attribution lines.
- A pull request that may go in once CI is green gets the label `automerge` (`gh pr create ... --label automerge`):
  the workflow Automerge merges it when `unit`, `browser`, `guard` and `patches` pass. Do not poll CI or merge by hand.
  The label only acts on pull requests to `develop`; one to `release/X.Y.Z` is merged by hand once every check is
  green: `gh pr merge <n> --merge --admin --match-head-commit <sha>`.
  Leave the label off when the change waits for a device or listening test.
- On a pull request to `develop`, Verify patches runs `check.py --quick` on all four originals, plus the case modules that
  `tools/ci/verify-scope.mjs` maps to the changed files on Hacktribe, red and blue. Hacktribe for the blue gives the same copy
  as Hacktribe and runs only the start scenarios, also in the full check on the release pull request.
- Verify patches does not run a check twice. Each task of `check.py` keeps its result with the files it used
  (`tools/emu/taskcache.py`, the cache `verify-tasks-v4-*`, one per original); a later run takes it while those files and the
  patched copy are the same, so a merge of develop runs only the tasks whose files or firmware changed. All shards of a run
  read one copy of that cache (job `task-cache`) and give the kept tasks no weight, so the tasks that run are spread over the shards. A changed patch
  changes the patched copy and runs every task of that original. On top, a passed check leaves a marker keyed by
  everything the check is made of (`tools/ci/verify-key.mjs`: the workflow's `paths:` plus the lock files, and the
  case selection); the next run with the same key skips the check and `patches` still passes. The push run of develop
  after a merge asks for both from the merged pull request (`tools/ci/pr-results.mjs`, artifacts kept for 14 days): the same
  files with every case module passed there skips the check, else only the tasks without a kept result run. A file the run makes
  and deletes in the temp directory is no task input; any other file a task opened that is gone keeps no result.
  Forks never take or write either cache.
- What GitHub runs on every pull request. Do not run these on the Mac, push and read the PR checks instead
  (`gh pr checks <n>`); locally run only a single red case or what no workflow covers.

  | Check | Workflow | What it runs |
  |---|---|---|
  | `unit` | Test | `node --test "test/*.test.mjs"` (2 shards), DESIGN.md lint; docs-only PRs get a short docs run |
  | `browser` | Test | `node --test "test/e2e/*.e2e.mjs"` (4 shards) |
  | `dsp` | Test | `tools/dsp/qemu_worker_tests.sh alle` against a freshly built QEMU worker, when DSP files change |
  | `docker` | Test | `docker compose up --build`, checks page, emulator and card folder answer |
  | `native-midi` | Test | sidecar build and smoke, `cargo fmt`/`test`/`clippy` in `src-tauri/`, Linux, macOS and Windows, when app, emulator or patch files change |
  | `patches` | Verify patches | `check.py --quick` on all four originals, scoped case modules on Hacktribe, red and blue, start phase, fx card, boot menu between red and blue, DSP tube; the ESX-1's own check (`verify-esx`) when its files change; full check on the release PR |
  | `guard` | Korg data guard | `tools/korg-guard.mjs` over the changed files |

  Patch space report runs when patches or tests change: it reports the free room in the image and runs the tests that need
  Korg's files. Fork pull requests run the firmware check only after the label `safe-to-test` (Fork firmware check). The
  other workflows (Automerge, Beta, Android beta, Release, Release merge, Build apps, Build Android, Container image, Pages,
  Discord release, Sync develop, Update pull requests, Delete merged branch) merge, build or publish and test nothing.
- A branch does not have to be current with develop to be merged; merge develop in only when you need its changes.
  Never rebase or force-push a shared branch.
- Never solve a merge conflict in `data/patch-layout.json` by hand, the file is generated: take either side, solve the other
  conflicts, then run `node tools/patch/ensure-runtime.mjs --force` and `node tools/patch-layout.mjs --write` and commit it.
- Firmware changes that touch the same patches (`data/patches/`, `tools/patch/`, `tools/emu/*_cases.py`) go one
  after the other or in one pull request, not in parallel. App changes may run in parallel.
- A release: `node tools/set-version.mjs X.Y.Z`, notes in `release-notes/X.Y.Z.md` (German, then
  `## English`), `node tools/release-notes.mjs build` (the Test workflow also commits the rebuilt file on PR branches). Details in
  [docs/development.md](docs/development.md), "Release".
