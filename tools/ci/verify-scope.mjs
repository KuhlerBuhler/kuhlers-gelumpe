#!/usr/bin/env node
/**
 * Which case modules of tools/emu/check.py a feature pull request has to run, from the files it changes. The
 * workflow .github/workflows/verify-patches.yml passes the answer to `verify-patches.mjs --cases`; the start scenarios
 * run always.
 *
 *   git diff --name-only origin/develop...HEAD | node tools/ci/verify-scope.mjs      prints "all" or menu_cases,remote_cases
 *
 * A file the workflow's `paths:` filter does not take changes no patched copy and no check, so it adds nothing. Every
 * other file has to be in TABLE; a file that is not, or that the table maps to ALL (the shared core), means every case
 * module. Unknown means all, never less.
 *
 * The ESX-1 has a check of its own in the same workflow (job verify-esx, .github/workflows/esx-firmware-check.yml).
 * ESX_PATHS lists what it is made of; the files that only it is made of start no case and, on their own, not the
 * Electribe 2's check (e2Paths).
 */
import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";

const root = fileURLToPath(new URL("../../", import.meta.url));

export const ALL = "all";

/** A glob of the workflow's `paths:` as a RegExp: `**` is any path, `*` stays inside one folder. */
const glob = g => new RegExp(`^${g.replace(/[.+?^${}()|[\]\\]/g, "\\$&").replace(/\*\*/g, "\0").replace(/\*/g, "[^/]*").replace(/\0/g, ".*")}$`);

/** What only the ESX-1's check is made of: its tools, its tests, its action and its workflow. */
const ESX_OWN = ["tools/esx/**", "test/esx-*.test.mjs", ".github/workflows/esx-firmware-check.yml", ".github/actions/esx-firmware-input/**"];

/**
 * What the ESX-1's check is made of, as globs like the workflow's `paths:`: its own files, the modules of tools/emu its
 * tools load (test/verify-scope.test.mjs follows their imports), the environment its action installs, the
 * fingerprints of its three files and the workflow that calls it. The workflow's `paths:` lists them too, so a push
 * starts it; workflowPaths() reads that one list, which holds the Electribe 2's as well, so the ESX-1's own list is here.
 */
export const ESX_PATHS = [...ESX_OWN,
  "tools/emu/cachefiles.py", "tools/emu/check_shards.py", "tools/emu/check_stop.py", "tools/emu/fat32.py", "tools/emu/flashstore.py",
  "tools/emu/http_service.py", "tools/emu/lifetime.py", "tools/emu/parallel.py", "tools/emu/progress.py",
  "tools/emu/shard_weights.py", "tools/emu/taskcache.py", "tools/emu/requirements.txt", "tools/ci/firmware-matrix.mjs",
  ".github/workflows/verify-patches.yml"];

/** The case modules check.py runs (CASE_MODULES there; test/verify-scope.test.mjs keeps both the same). */
export const CASE_MODULES = ["mfx_cases", "splash_cases", "menu_cases", "pswitch_cases", "rec_chain_cases", "tap_motion_cases",
  "note_assist_cases", "dice_cases", "cut_groups_cases", "ifx_idle_cases", "shortcut_cases", "migrate_cases", "boot_menu_cases", "fx_card_cases",
  "remote_cases", "loadbar_cases", "loadbar_synth_cases", "sample_error_cases", "sample_category_cases", "synth_filter_cases", "sysex_cases", "swap_cases", "blackfin_swap_cases", "last_pattern_cases",
  "init_pattern_cases", "stereo_pad_cases", "tube_cases", "ifx_quiet_cases", "native_ifx_quiet_cases", "ht_osc_cases", "grooves_scales_cases", "beat_eighth_cases", "touch_scale_zero_cases", "touch_sync_cases", "value_popup_cases", "transfer_cases", "card_file_cases", "voice_refresh_cases", "sample_wave_cases", "import_slots_cases", "paint_osc_cases", "paint_osc_dsp_cases", "import_preview_cases", "update_guard_cases", "power_off_cases", "preset_cases", "card_error_cases", "user_samples_cases", "blue_resampling_cases", "dev_mode_cases", "lang_cases", "build_mode_cases"];

// The case modules other case modules import helpers from: a change there runs the importers too
// (test/verify-scope.test.mjs reads the imports and fails when one is missing).
const MENU_USERS = ["menu_cases", "update_guard_cases", "shortcut_cases", "migrate_cases", "boot_menu_cases", "fx_card_cases", "remote_cases",
  "last_pattern_cases", "init_pattern_cases", "power_off_cases", "stereo_pad_cases", "tube_cases", "beat_eighth_cases", "ht_osc_cases", "grooves_scales_cases", "card_error_cases", "dev_mode_cases", "import_slots_cases", "lang_cases", "sample_category_cases", "sysex_cases", "ifx_idle_cases", "synth_filter_cases",
  "tap_motion_cases", "touch_sync_cases", "user_samples_cases", "blue_resampling_cases", "voice_refresh_cases", "sample_wave_cases", "cut_groups_cases", "paint_osc_cases", "import_preview_cases", "transfer_cases", "card_file_cases", "build_mode_cases"];
const PSWITCH_USERS = ["pswitch_cases", "rec_chain_cases", "tap_motion_cases", "touch_sync_cases", "note_assist_cases", "ifx_idle_cases", "shortcut_cases", "transfer_cases",
  "synth_filter_cases", "beat_eighth_cases", "menu_cases", "remote_cases", "value_popup_cases", "cut_groups_cases", "paint_osc_cases"];
const MFX_USERS = [...new Set(["mfx_cases", "preset_cases", "stereo_pad_cases", "tube_cases", "touch_scale_zero_cases", "ht_osc_cases", "grooves_scales_cases", "sample_category_cases",
  ...PSWITCH_USERS, ...MENU_USERS])];

/** [pattern, modules or ALL], first match wins. Patterns are anchored; `[^/]*` stays inside one folder. */
export const TABLE = [
  // tests of the tools themselves change no patched copy and no check
  [/^tools\/(emu|patch)\/test_[^/]*\.py$/, []],
  [/^tools\/emu\/(README\.md|LICENSE)$/, []],
  // the ESX-1's own files: its own check (esxPaths), no case of the Electribe 2
  [new RegExp(ESX_OWN.map(g => glob(g).source).join("|")), []],
  // the ESX-1's patch core and its patches: src/hooks.mjs and src/patch.mjs load them, but use them only for a patch
  // with builds ["esx"]; the Electribe 2's start scenarios run, no case module
  [/^data\/(hooks|patch-ram)-esx\.mjs$|^data\/patches\/[^/]*-esx\.json$/, []],

  // case modules: the module itself, and the ones that import from it
  [/^tools\/emu\/splash_cases\.py$/, ALL],
  [/^tools\/emu\/(menu_cases|du_groups_cases)\.py$/, MENU_USERS],
  [/^tools\/emu\/pswitch_cases\.py$/, PSWITCH_USERS],
  [/^tools\/emu\/mfx_cases\.py$/, MFX_USERS],
  [/^tools\/emu\/swap_cases\.py$/, ["swap_cases", "import_preview_cases", "sysex_cases", "transfer_cases", "card_file_cases", "blackfin_swap_cases", "dev_mode_cases", "fx_card_cases", "update_guard_cases", "power_off_cases", "build_mode_cases"]],
  [/^tools\/emu\/sysex_cases\.py$/, ["sysex_cases", "transfer_cases", "card_file_cases", "dev_mode_cases", "fx_card_cases", "update_guard_cases", "power_off_cases", "build_mode_cases"]],   // update_guard_cases: through synth_update_probe
  [/^tools\/emu\/shortcut_cases\.py$/, ["shortcut_cases", "ifx_idle_cases", "remote_cases"]],   // remote_cases: plugin_api33_cases imports it
  [/^tools\/emu\/preset_cases\.py$/, ["preset_cases", "fx_card_cases"]],
  // the Blackfin worker and the CI action that builds it: only the cases that run the executed DSP code (DSP_CASES in
  // firmware-matrix.mjs)
  [/^tools\/dsp\/(ifx_quiet_qemu|build_ifx_quiet)\.py$/, ["ifx_quiet_cases", "native_ifx_quiet_cases"]],
  [/^tools\/dsp\/|^\.github\/actions\/dsp-worker\//, ["blackfin_swap_cases", "paint_osc_dsp_cases", "native_ifx_quiet_cases", "blue_resampling_cases"]],
  [/^tools\/emu\/sample_import_(card|menu)_cases\.py$/, ["swap_cases"]],
  [/^tools\/emu\/native_sample_persistence_cases\.py$/, ["swap_cases"]],
  [/^tools\/patch\/native_sample_persistence\.py$/, ["swap_cases"]],
  [/^tools\/emu\/tap_motion_cases\.py$/, ["tap_motion_cases", "touch_sync_cases", "beat_eighth_cases", "remote_cases"]],
  [/^tools\/emu\/sample_error_cases\.py$/, ["sample_error_cases", "import_slots_cases", "paint_osc_cases", "import_preview_cases", "build_mode_cases"]],
  [/^tools\/emu\/ht_osc_cases\.py$/, ["ht_osc_cases", "sample_category_cases", "sample_wave_cases", "shortcut_cases", "ifx_idle_cases", "remote_cases", "paint_osc_cases"]],
  [/^tools\/emu\/sample_category_cases\.py$/, ["sample_category_cases", "sample_wave_cases"]],
  [/^tools\/emu\/tube_cases\.py$/, ["tube_cases", "remote_cases"]],   // remote_cases: plugin_api41_cases imports it
  [/^tools\/emu\/user_samples_cases\.py$/, ["user_samples_cases", "blue_resampling_cases"]],
  [/^tools\/emu\/loadbar_cases\.py$/, ["loadbar_cases", "loadbar_synth_cases", "power_off_cases"]],
  [/^tools\/emu\/update_guard_cases\.py$/, ["update_guard_cases", "power_off_cases", "sysex_cases", "transfer_cases", "card_file_cases", "dev_mode_cases", "fx_card_cases", "build_mode_cases"]],   // through usb_audio_cases, groups of sysex_cases
  [/^tools\/emu\/card_error_cases\.py$/, ["card_error_cases", "power_off_cases"]],
  [/^tools\/emu\/import_slots_cases\.py$/, ["import_slots_cases", "paint_osc_cases", "import_preview_cases", "build_mode_cases"]],
  [/^tools\/emu\/import_preview_cases\.py$/, ["import_preview_cases", "build_mode_cases"]],
  [/^tools\/emu\/ifx_quiet_cases\.py$/, ["ifx_quiet_cases", "native_ifx_quiet_cases"]],
  ...CASE_MODULES.map(m => [new RegExp(`^tools/emu/${m}\\.py$`), [m]]),
  [/^tools\/emu\/testmode_cases\.py$/, ["remote_cases"]],      // runs as a group of remote_cases
  [/^tools\/emu\/timer_cases\.py$/, ["remote_cases"]],         // runs as a group of remote_cases
  [/^tools\/emu\/plugin_edit_cases\.py$/, ["remote_cases", "shortcut_cases", "ifx_idle_cases"]],   // a group of remote_cases; shortcut_cases imports it
  [/^tools\/emu\/plugin_api15_cases\.py$/, ["remote_cases"]],   // runs as a group of remote_cases
  [/^tools\/emu\/plugin_api18_cases\.py$/, ["remote_cases"]],   // runs as a group of remote_cases
  [/^tools\/emu\/plugin_api19_cases\.py$/, ["remote_cases"]],   // runs as a group of remote_cases
  [/^tools\/emu\/global_cases\.py$/, ["remote_cases"]],         // runs as a group of remote_cases
  [/^tools\/emu\/pattern_parts_cases\.py$/, ["remote_cases"]],  // runs as a group of remote_cases
  [/^tools\/emu\/plugin_api22_cases\.py$/, ["remote_cases"]],   // runs as a group of remote_cases
  [/^tools\/emu\/plugin_api23_cases\.py$/, ["remote_cases", "shortcut_cases", "ifx_idle_cases"]],   // a group of remote_cases; shortcut_cases imports it
  [/^tools\/emu\/plugin_api24_cases\.py$/, ["remote_cases", "shortcut_cases", "ifx_idle_cases"]],   // a group of remote_cases; shortcut_cases imports it
  [/^tools\/emu\/plugin_api25_cases\.py$/, ["remote_cases"]],   // runs as a group of remote_cases
  [/^tools\/emu\/plugin_api26_cases\.py$/, ["remote_cases"]],   // runs as a group of remote_cases
  [/^tools\/emu\/plugin_api27_cases\.py$/, ["remote_cases"]],   // runs as a group of remote_cases
  [/^tools\/emu\/plugin_api28_cases\.py$/, ["remote_cases"]],   // runs as a group of remote_cases
  [/^tools\/emu\/plugin_api29_cases\.py$/, ["remote_cases"]],   // runs as a group of remote_cases
  [/^tools\/emu\/plugin_api30_cases\.py$/, ["remote_cases"]],   // runs as a group of remote_cases
  [/^tools\/emu\/plugin_api31_cases\.py$/, ["remote_cases"]],   // runs as a group of remote_cases
  [/^tools\/emu\/plugin_api31_spectrum_cases\.py$/, ["remote_cases"]],   // runs as a group of remote_cases
  [/^tools\/emu\/plugin_api32_cases\.py$/, ["remote_cases"]],   // runs as a group of remote_cases
  [/^tools\/emu\/plugin_api33_cases\.py$/, ["remote_cases"]],   // runs as a group of remote_cases
  [/^tools\/emu\/plugin_api34_cases\.py$/, ["remote_cases"]],   // runs as a group of remote_cases
  [/^tools\/emu\/plugin_api35_cases\.py$/, ["remote_cases"]],   // runs as a group of remote_cases
  [/^tools\/emu\/plugin_api36_cases\.py$/, ["remote_cases"]],   // runs as a group of remote_cases
  [/^tools\/emu\/plugin_api37_cases\.py$/, ["remote_cases"]],   // runs as a group of remote_cases
  [/^tools\/emu\/plugin_api41_cases\.py$/, ["remote_cases"]],   // runs as a group of remote_cases
  [/^tools\/emu\/plugin_api38_cases\.py$/, ["remote_cases"]],   // runs as a group of remote_cases
  [/^tools\/emu\/meter_led_cases\.py$/, ["remote_cases"]],   // runs as a group of remote_cases
  [/^tools\/emu\/load_meter_cases\.py$/, ["menu_cases", "remote_cases"]],   // a look part of menu_cases; a remote_cases group imports it
  [/^tools\/emu\/bpm_glide_cases\.py$/, ["menu_cases"]],    // runs as a look part of menu_cases
  [/^tools\/emu\/battery_percent_cases\.py$/, ["menu_cases"]],   // runs as a look part of menu_cases
  [/^tools\/emu\/plugin_catalog_api_cases\.py$/, ["remote_cases"]],   // runs as a group of remote_cases
  [/^tools\/emu\/live_write_cases\.py$/, ["remote_cases"]],   // runs as a group of remote_cases
  [/^tools\/emu\/objects_cases\.py$/, ["remote_cases"]],      // runs as a group of remote_cases
  [/^tools\/emu\/catalog_app_cases\.py$/, ["remote_cases"]],  // runs as a group of remote_cases
  [/^tools\/emu\/plugin_catalog15_cases\.py$/, ["remote_cases"]],   // runs as a group of remote_cases
  // what the case modules get from Node (node_json.py): groups of remote_cases, the modules that import them, and sysex_trace
  [/^tools\/emu\/node_json\.py$|^data\/emu\/node-results\.json$/, ["remote_cases", "shortcut_cases", "ifx_idle_cases", "sysex_cases", "transfer_cases", "card_file_cases", "dev_mode_cases", "fx_card_cases", "update_guard_cases", "power_off_cases", "build_mode_cases"]],
  [/^tools\/emu\/node_results\.py$/, []],
  // the DSP model (dsp_model.py): the case modules that ask it
  [/^tools\/emu\/dsp_model\.py$/, [...new Set([...PSWITCH_USERS, "shortcut_cases", "ht_osc_cases", "sample_category_cases", "sample_wave_cases", "ifx_idle_cases", "user_samples_cases", "blue_resampling_cases", "swap_cases", "import_preview_cases", "paint_osc_cases", "paint_osc_dsp_cases", "ifx_quiet_cases", "native_ifx_quiet_cases",
    "sysex_cases", "card_file_cases", "dev_mode_cases", "fx_card_cases", "power_off_cases", "update_guard_cases", "build_mode_cases"])]],
  // the device tools sysex_cases imports for its hot patch groups
  [/^tools\/device\/(hot_patch|make_hot_fixtures|remote_press|patch_path|flash_dump|screen_check)\.py$/, ["sysex_cases", "transfer_cases", "card_file_cases", "dev_mode_cases", "fx_card_cases", "update_guard_cases", "power_off_cases"]],
  // the DSP interface cases run with the start scenarios on every copy
  [/^tools\/emu\/dsp_cases\.py$/, []],

  // the patches and the code they build, to the cases that test them (check.py's docstring, each has_hooks)
  [/^tools\/patch\/mfx_switch\.py$|^data\/patches\/mfx-switch[^/]*\.json$/, MFX_USERS],
  [/^tools\/patch\/(splash_editor\.py|splash_synth\.mjs)$|^data\/patches\/splash-(editor|synth)[^/]*\.json$/, ["splash_cases"]],
  [/^tools\/patch\/script_(menu|du_groups)\.s$/, ["menu_cases", "shortcut_cases", "migrate_cases", "init_pattern_cases", "last_pattern_cases", "stereo_pad_cases", "tube_cases", "ht_osc_cases", "dev_mode_cases", "sample_category_cases", "cut_groups_cases"]],
  [/^tools\/patch\/script_sample_edit(_none)?\.s$/, ["sample_category_cases", "sample_wave_cases", "swap_cases"]],
  [/^tools\/patch\/script_preview(_none)?\.s$/, ["import_preview_cases"]],
  [/^tools\/patch\/script_resample(_none)?\.s$/, ["blue_resampling_cases"]],
  [/^tools\/patch\/blech_version\.mjs$|^data\/patches\/blech-version[^/]*\.json$/, ["menu_cases"]],
  [/^tools\/patch\/script_shortcuts\.s$/, ["shortcut_cases"]],
  [/^tools\/patch\/script_migrate\.s$/, ["migrate_cases", "card_error_cases"]],
  [/^tools\/patch\/script_card_lock\.s$|^data\/synth-map\/card-driver-lock\.json$/, ["card_error_cases", "swap_cases", "sysex_cases", "power_off_cases"]],
  [/^tools\/patch\/script_transfer\.s$/, ["transfer_cases", "blue_resampling_cases"]],
  [/^tools\/patch\/script_usb_reply\.s$/, ["transfer_cases", "sysex_cases", "card_file_cases"]],
  [/^tools\/patch\/script_boot(menu|blue(_none)?)\.s$/, ["boot_menu_cases"]],
  [/^tools\/patch\/script_pcm_export(_none)?\.s$/, ["menu_cases"]],
  [/^tools\/patch\/script_cut\.s$|^data\/synth-map\/cut-groups\.json$/, ["cut_groups_cases", "menu_cases"]],
  [/^tools\/patch\/script_patterns\.s$|^tools\/emu\/patterns_cases\.py$/, ["migrate_cases"]],
  [/^tools\/patch\/script_remote\.s$|^tools\/patch\/script_objects\.s$/, ["remote_cases"]],
  [/^tools\/patch\/fx_card\.s$|^src\/fx-collection\.mjs$/, ["fx_card_cases"]],
  [/^tools\/patch\/pattern_switch\.py$|^data\/patches\/pattern-switch[^/]*\.json$/, ["pswitch_cases", "rec_chain_cases"]],
  // the runtime reads its marks for the WRITE LED (sc_unsaved)
  [/^tools\/patch\/rec_chain\.py$|^data\/synth-map\/rec-chain\.json$/, ["rec_chain_cases", "pswitch_cases", "shortcut_cases"]],
  [/^tools\/patch\/tap_motion\.py$|^data\/patches\/tap-motion[^/]*\.json$/, ["tap_motion_cases"]],
  [/^tools\/patch\/touch_sync\.py$|^data\/patches\/touch-sync[^/]*\.json$|^data\/synth-map\/touch-sync\.json$/, ["touch_sync_cases"]],
  [/^tools\/patch\/note_assist\.py$|^data\/patches\/note-assistant[^/]*\.json$/, ["note_assist_cases"]],
  [/^tools\/patch\/dice\.py$|^data\/patches\/dice[^/]*\.json$/, ["dice_cases"]],
  [/^tools\/patch\/ifx_idle\.py$|^data\/patches\/ifx-idle[^/]*\.json$/, ["ifx_idle_cases"]],
  [/^tools\/patch\/(load_bar|loading_anim)\.py$|^data\/patches\/load-bar[^/]*\.json$/, ["loadbar_cases", "loadbar_synth_cases", "card_error_cases", "swap_cases", "power_off_cases"]],
  [/^tools\/patch\/sample_errors\.py$|^data\/patches\/sample-errors[^/]*\.json$/, ["sample_error_cases"]],
  [/^tools\/patch\/synth_filters\.py$|^data\/patches\/synth-filters[^/]*\.json$/, ["synth_filter_cases"]],
  [/^tools\/patch\/blech_sysex\.(py|mjs)$|^data\/patches\/blech-sysex[^/]*\.json$/, ["sysex_cases", "dev_mode_cases", "fx_card_cases", "transfer_cases", "card_file_cases"]],   // fx_card_cases writes e2sFx.all over the cable
  [/^tools\/patch\/card_files\.py$/, ["card_file_cases", "sysex_cases", "transfer_cases"]],
  [/^tools\/patch\/last_pattern\.py$|^data\/patches\/last-pattern[^/]*\.json$/, ["last_pattern_cases"]],
  [/^tools\/patch\/init_pattern\.py$|^data\/patches\/init-pattern[^/]*\.json$/, ["init_pattern_cases"]],
  [/^tools\/patch\/stereo_pad\.py$|^data\/patches\/stereo-pad[^/]*\.json$/, ["stereo_pad_cases"]],
  [/^tools\/patch\/(ifx_quiet_dsp\.(py|s)|ifx_quiet_dsp-code\.json|script_ifx_quiet\.s)$|^data\/patches\/ifx-quiet[^/]*\.json$/, ["ifx_quiet_cases", "native_ifx_quiet_cases"]],
  [/^tools\/patch\/tube_curve\.py$|^tools\/dsp\/tube_model\.py$|^data\/patches\/tube-curve[^/]*\.json$/, ["tube_cases"]],
  [/^tools\/patch\/ht_osc\.py$|^data\/patches\/ht-osc[^/]*\.json$/, ["ht_osc_cases", "paint_osc_cases"]],
  [/^tools\/patch\/grooves_scales\.py$|^data\/patches\/grooves-scales[^/]*\.json$/, ["grooves_scales_cases"]],
  [/^tools\/patch\/beat_eighth\.py$|^data\/patches\/beat-eighth[^/]*\.json$/, ["beat_eighth_cases"]],
  [/^tools\/patch\/touch_scale_zero\.py$|^data\/patches\/touch-scale-zero[^/]*\.json$/, ["touch_scale_zero_cases"]],
  [/^tools\/patch\/value_popup\.py$|^data\/patches\/value-popup[^/]*\.json$|^data\/synth-map\/value-popup\.json$/, ["value_popup_cases"]],
  [/^tools\/patch\/voice_refresh\.py$|^data\/patches\/voice-refresh[^/]*\.json$/, ["voice_refresh_cases"]],
  [/^tools\/patch\/(build_(mode|orders|bench)\.py|script_build(_take|_none)?\.s)$|^data\/patches\/build-mode\.json$|^tools\/emu\/build_mode_rig\.py$/, ["build_mode_cases"]],
  [/^tools\/patch\/(sample_wave\.(py|s)|wave_(frame|decay|draw|synth)\.s)$|^data\/patches\/sample-wave[^/]*\.json$|^data\/synth-map\/sample-wave\.json$/, ["sample_wave_cases", "sample_category_cases"]],
  [/^tools\/patch\/script_usb_(audio|sound(_sampler|_synth)?)\.s$|^data\/synth-map\/usb-audio\.json$/, ["sysex_cases", "build_mode_cases"]],   // usb_audio_cases, groups of sysex_cases
  [/^tools\/emu\/usb_audio_cases\.py$/, ["sysex_cases", "transfer_cases", "card_file_cases", "dev_mode_cases", "fx_card_cases", "update_guard_cases", "power_off_cases", "build_mode_cases"]],   // as sysex_cases.py, which imports it
  [/^tools\/patch\/usb_interrupts\.py$|^data\/patches\/usb-interrupts[^/]*\.json$|^data\/synth-map\/usb-interrupts\.json$/, ["sysex_cases"]],
  [/^tools\/patch\/event_queue\.py$|^data\/patches\/event-queue[^/]*\.json$|^data\/synth-map\/event-queue\.json$/, ["menu_cases"]],
  [/^tools\/patch\/import_slots\.py$|^data\/patches\/import-slots[^/]*\.json$/, ["import_slots_cases"]],
  // DRAW WAVE: its runtime code (in the sampler's runtime, a stub in the synth's) and the reference of its render
  [/^tools\/patch\/(paint_osc\.py|script_paint_(osc|osc_none|render)\.s)$/, ["paint_osc_cases", "paint_osc_dsp_cases"]],
  // the egg's sample: menu_cases runs egg_cases.py, whose sample cases load it
  [/^tools\/patch\/egg_sample\.py$|^tools\/patch\/script_egg_sample(_none)?\.s$|^data\/patches\/egg-sample[^/]*\.json$|^data\/egg\//, ["menu_cases", "paint_osc_cases", "paint_osc_dsp_cases"]],
  // the DSP stream check runs with the start scenarios on every copy
  [/^tools\/patch\/stage2_memory\.py$|^data\/patches\/stage2-memory[^/]*\.json$|^tools\/emu\/stage2_memory_check\.py$/, []],
  [/^tools\/patch\/update_guard\.py$|^data\/patches\/update-guard[^/]*\.json$|^data\/synth-map\/update-guard\.json$/, ["update_guard_cases"]],
  [/^tools\/patch\/power_off\.py$|^tools\/patch\/script_poweroff\.s$|^data\/patches\/power-off[^/]*\.json$|^data\/synth-map\/power-off\.json$/, ["power_off_cases"]],
  [/^tools\/patch\/user_samples\.py$|^data\/patches\/user-samples[^/]*\.json$/, ["user_samples_cases", "blue_resampling_cases", "loadbar_synth_cases"]],
  [/^tools\/patch\/(blue_resampling_dsp\.(py|s)|blue_long_samples\.py)$|^data\/patches\/blue-(resampling|long-samples)[^/]*\.json$|^tools\/emu\/blue_resampling_cases\.py$/, ["blue_resampling_cases"]],
  [/^tools\/patch\/preset_tables\.py$|^data\/patches\/preset-tables[^/]*\.json$/, ["preset_cases"]],
  [/^data\/patches\/fx-catalog\.json$/, ["preset_cases", "fx_card_cases"]],   // the catalog's effects behind the presets, and the card loader that reads the same records

  // the shared core: the script VM and its hooks, the patcher, the emulator and check.py itself. Listed so the
  // intent is written down; anything else not matched above is ALL as well.
  [/^tools\/patch\/script_(vm|hooks)\.(s|py)$/, ALL],
  [/^src\/(patch|hooks)\.mjs$/, ALL],
  [/^tools\/emu\/(machine|bootmap|check)\.py$/, ALL],
];

/** The workflow's `paths:` filter as a test: true for a file whose change starts the workflow. */
export function workflowPaths(text = readFileSync(`${root}.github/workflows/verify-patches.yml`, "utf8")) {
  const block = text.match(/^ {4}paths:\r?\n((?: {6}- .*\r?\n)+)/m)[1];
  const globs = [...block.matchAll(/- "([^"]+)"/g)].map(m => m[1]);
  const take = globs.filter(g => !g.startsWith("!")).map(glob);
  const drop = globs.filter(g => g.startsWith("!")).map(g => glob(g.slice(1)));
  return f => take.some(r => r.test(f)) && !drop.some(r => r.test(f));
}

/** True for a file whose change needs the Electribe 2's check: the workflow's paths without the ESX-1's own files. */
export function e2Paths(text) {
  const runs = workflowPaths(text);
  const own = ESX_OWN.map(glob);
  return f => runs(f) && !own.some(r => r.test(f));
}

/** True for a file whose change needs the ESX-1's check (ESX_PATHS). */
export function esxPaths() {
  const runs = ESX_PATHS.map(glob);
  return f => runs.some(r => r.test(f));
}

/** The case modules for one changed file: an array, or ALL. */
export function scopeOf(file) {
  const hit = TABLE.find(([pattern]) => pattern.test(file));
  return hit ? hit[1] : ALL;
}

/** The case modules for the changed files: ALL, or a sorted array (empty: only the start scenarios). */
export function scope(files, relevant = workflowPaths()) {
  const modules = new Set();
  for (const file of files.filter(relevant)) {
    const s = scopeOf(file);
    if (s === ALL) return ALL;
    s.forEach(m => modules.add(m));
  }
  return [...modules].sort();
}

if (process.argv[1] === fileURLToPath(import.meta.url)) {
  const args = process.argv.slice(2);
  const files = (args.length ? args : readFileSync(0, "utf8").split("\n")).map(f => f.trim()).filter(Boolean);
  const s = scope(files);
  console.log(s === ALL ? ALL : s.join(","));
}
