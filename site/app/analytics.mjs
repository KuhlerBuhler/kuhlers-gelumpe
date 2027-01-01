import { ANALYTICS_CONFIG } from "./analytics-config.mjs";
import { analyticsReady } from "../../src/analytics-config.mjs";
import { PRESETS } from "../../data/script/presets.mjs";
import { FX_CATALOG, MOD_CATALOG } from "../../data/fx/catalog.mjs";
import { LOOPS, SHOTS, MODELS_FOR } from "../../src/sound-words.mjs";
import { ACCESSORIES } from "../../data/accessories.mjs";
import { FLOW } from "../../data/rescue.mjs";
import de from "./i18n-de.mjs";

const WEB_ORIGIN = "https://gelumpe.morgenschiss.de";
const CONSENT_SCOPE = 3;
const ACCOUNT_STATES = new Set(["signed_in", "signed_out", "unknown"]);
const ENDPOINT = "https://eu.i.posthog.com/i/v0/e/";
const CONSENT_KEY = "cee.analytics.consent";
const ID_KEY = "cee.analytics.id";
const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;
const FEATURES = new Set(["plugins", "effects", "modulations", "firmware", "patterns", "samples", "sample_set", "splash", "loading_animation", "rescue", "support",
  "sample_generator", "stems", "sample_editor", "usb_sound", "backup", "emulator"]);
const ROUTES = new Set(["usb", "sd", "file_picker", "download", "emulator"]);
export const isTransferRoute = route => ROUTES.has(route);
export const isAnalyticsFeature = feature => FEATURES.has(feature);
const OUTCOMES = new Set(["success", "cancelled", "error", "initiated", "unavailable"]);
const STEPS = new Set(["compile", "probe", "patch", "lint", "connect", "transfer", "import", "export", "preview", "start", "stop", "check",
  "generate", "split", "download", "open", "listen", "record", "create"]);
const PAGES = new Set(["start", "pattern", "patterns", "fx", "effects", "baukasten", "scripts", "plugins", "emu", "emulator", "console", "samples", "sampleset", "sample-catalog", "sample-editor", "stems", "sample-ai", "generated", "recordings", "rescue", "patcher", "about", "support", "settings", "mod", "modulations", "splash", "anim", "loading-anim", "loading", "levels", "device", "changelog", "features", "discord", "ptools", "accessories", "backups", "card", "account", "profile"]);
const PRODUCTS = new Set(ACCESSORIES.filter(entry => entry.link).map(entry => entry.id));
const HELP_TOPICS = new Set(Object.keys(FLOW));
const CATALOG_IDS = new Set(["custom", "all", ...PRESETS.map(p => p.id), ...FX_CATALOG.map(p => p.id), ...MOD_CATALOG.map(p => p.id)]);
export const COUNTRY_CODES = Object.freeze("AD AE AF AG AI AL AM AO AQ AR AS AT AU AW AX AZ BA BB BD BE BF BG BH BI BJ BL BM BN BO BQ BR BS BT BV BW BY BZ CA CC CD CF CG CH CI CK CL CM CN CO CR CU CV CW CX CY CZ DE DJ DK DM DO DZ EC EE EG EH ER ES ET FI FJ FK FM FO FR GA GB GD GE GF GG GH GI GL GM GN GP GQ GR GS GT GU GW GY HK HM HN HR HT HU ID IE IL IM IN IO IQ IR IS IT JE JM JO JP KE KG KH KI KM KN KP KR KW KY KZ LA LB LC LI LK LR LS LT LU LV LY MA MC MD ME MF MG MH MK ML MM MN MO MP MQ MR MS MT MU MV MW MX MY MZ NA NC NE NF NG NI NL NO NP NR NU NZ OM PA PE PF PG PH PK PL PM PN PR PS PT PW PY QA RE RO RS RU RW SA SB SC SD SE SG SH SI SJ SK SL SM SN SO SR SS ST SV SX SY SZ TC TD TF TG TH TJ TK TL TM TN TO TR TT TV TW TZ UA UG UM US UY UZ VA VC VE VG VI VN VU WF WS YE YT ZA ZM ZW".split(" "));
const SAMPLE_KINDS = new Set(["custom", ...SHOTS.map(({ id }) => `shot-${id}`), ...LOOPS.map(({ id }) => `loop-${id}`)]);
const SOUND_MODELS = new Set(Object.values(MODELS_FOR).flat());
const STEM_MODELS = new Set(["stems-2", "stems-4", "stems-5"]);
const EMULATORS = new Set(["e2", "esx"]);
const OPERATION_ITEMS = {
  sample_generator: { generate: SAMPLE_KINDS, download: SOUND_MODELS },
  stems: { split: STEM_MODELS, download: STEM_MODELS },
  emulator: { start: EMULATORS },
};
const COUNTRIES = new Set(COUNTRY_CODES);

export { analyticsReady };

function propertiesFor(event, source) {
  if (!source || typeof source !== "object") return null;
  if (event === "account_sign_in") return {};
  if (event === "account_state_observed") {
    return ACCOUNT_STATES.has(source.account_state) ? { account_state: source.account_state } : null;
  }
  if (event === "accessory_viewed" || event === "accessory_clicked") {
    return PRODUCTS.has(source.item_id) ? { item_id: source.item_id } : null;
  }
  if (event === "rescue_choice") {
    const { topic, answer } = source;
    if (!HELP_TOPICS.has(topic)) return null;
    if (typeof answer !== "string" || !FLOW[topic].choices?.some(c => (c.id ?? c.label) === answer)) return null;
    return { topic, answer };
  }
  if (event === "toast_error") {
    const { error_code, topic } = source;
    const code = typeof error_code === "string" && Object.hasOwn(de, error_code) ? error_code : "unclassified";
    return { error_code: code, topic: HELP_TOPICS.has(topic) ? topic : "app" };
  }
  const props = {};
  const operation = event === "operation_result" || event === "operation_started";
  const operationItemIds = operation && FEATURES.has(source.feature) && STEPS.has(source.step)
    ? OPERATION_ITEMS[source.feature]?.[source.step] : null;
  const choices = { feature: FEATURES, route: ROUTES, outcome: OUTCOMES, item_id: operationItemIds ?? CATALOG_IDS, step: STEPS, page: PAGES, connection: new Set(["real_device", "emulator", "none"]), effect_kind: new Set(["ifx", "mfx"]), error_code: new Set(["cancelled", "unavailable", "failed"]) };
  for (const [key, choicesForKey] of Object.entries(choices)) {
    if (source[key] === undefined) continue;
    if (!choicesForKey.has(source[key])) return null;
    props[key] = source[key];
  }
  if (source.attempt_id !== undefined) {
    if (!UUID.test(source.attempt_id)) return null;
    props.attempt_id = source.attempt_id;
  }
  if (source.count !== undefined) {
    if (!Number.isInteger(source.count) || source.count < 0 || source.count > 65535) return null;
    props.count = source.count;
  }
  if (source.slot !== undefined) {
    if (!Number.isInteger(source.slot) || source.slot < 0 || source.slot > 1023) return null;
    props.slot = source.slot;
  }
  switch (event) {
    case "page_viewed":
      if (ACCOUNT_STATES.has(source.account_state)) props.account_state = source.account_state;
      return props.page ? props : null;
    case "catalog_item_viewed": return props.feature && props.item_id ? props : null;
    case "transfer_started": return props.feature && props.route ? props : null;
    case "transfer_result": return props.feature && props.route && props.outcome ? props : null;
    case "operation_started": return props.feature && props.step && props.attempt_id ? props : null;
    case "operation_result": return props.feature && props.step && props.outcome ? props : null;
    default: return null;
  }
}

function browserStorage() {
  try { return globalThis.localStorage; } catch { return null; }
}

function platform() {
  const value = globalThis.navigator?.userAgentData?.platform ?? globalThis.navigator?.platform ?? "";
  if (globalThis.__GELUMPE_MOBILE) return "android";
  if (/win/i.test(value)) return "windows";
  if (/mac/i.test(value)) return "macos";
  if (/linux/i.test(value)) return "linux";
  if (/iphone|ipad/i.test(value)) return "ios";
  return "other";
}

// PostHog uses the timestamp in a UUIDv7 to identify a web session.
function sessionId(time, random) {
  const stamp = time.toString(16).padStart(12, "0");
  return `${stamp.slice(0, 8)}-${stamp.slice(8)}-7${random.slice(15)}`;
}

export function createAnalytics({ config = {}, storage = browserStorage(), fetch: send = globalThis.fetch?.bind(globalThis), uuid = () => globalThis.crypto.randomUUID(), now = () => new Date(), context = () => ({}) } = {}) {
  const available = analyticsReady(config);
  const listeners = new Set(), pending = new Map();
  let choice = { app: false, device: false, decided: false }, country = "", identity = null;
  let storedIdentityAllowed = true;
  let webSession = null;
  let currentPage = null;
  function read(key) { try { return storage?.getItem(key) ?? null; } catch { return null; } }
  function write(key, value) { try { if (!storage) return false; storage.setItem(key, value); return true; } catch { return false; } }
  function remove(key) { try { if (!storage) return false; storage.removeItem(key); return true; } catch { return false; } }
  function stop() {
    for (const [controller, timer] of pending) { clearTimeout(timer); controller.abort(); }
    webSession = null;
    currentPage = null;
    pending.clear(); identity = null; storedIdentityAllowed = remove(ID_KEY); country = "";
  }
  function notify() { for (const listener of listeners) { try { listener(getConsent()); } catch { /* observers cannot affect the choice */ } } }
  function persist() { return write(CONSENT_KEY, JSON.stringify({ version: config.policyVersion, scope: CONSENT_SCOPE, ...choice, country, at: now().toISOString() })); }
  function refreshConsent() {
    let saved, raw;
    try { raw = read(CONSENT_KEY); saved = JSON.parse(raw); } catch { saved = null; }
    if (available && saved?.version === config.policyVersion && saved.decided === true && (!saved.app || saved.scope === CONSENT_SCOPE) && write(CONSENT_KEY, raw)) {
      choice = { app: saved.app === true, device: false, decided: true };
      country = choice.app && COUNTRIES.has(saved.country) ? saved.country : "";
      if (!choice.app) stop();
    } else { choice = { app: false, device: false, decided: false }; stop(); }
    notify();
  }
  function getConsent() { return { ...choice }; }
  function setConsent(next = {}) {
    choice = { app: available && next.app === true, device: false, decided: true };
    if (!choice.app) { stop(); remove(CONSENT_KEY); }
    else if (next.country === "" || COUNTRIES.has(next.country)) country = next.country;
    const persisted = persist(); notify();
    return { ...getConsent(), persisted };
  }
  function getCountry() { return country; }
  function setCountry(code) {
    if (!choice.app || (code !== "" && !COUNTRIES.has(code))) return;
    country = code; persist(); notify();
  }
  function analyticsIdentity() {
    if (!choice.app) return null;
    const stored = identity ?? (storedIdentityAllowed ? read(ID_KEY) : null);
    return UUID.test(stored ?? "") ? stored : null;
  }
  function track(event, source = {}) {
    try {
      if (!available || !choice.app || typeof send !== "function" || pending.size >= 8) return false;
      const props = propertiesFor(event, source);
      if (!props) return false;
      const hadIdentity = analyticsIdentity();
      identity = hadIdentity ?? uuid();
      if (!UUID.test(identity)) { identity = null; return false; }
      write(ID_KEY, identity);
      const extra = context() ?? {};
      const language = typeof extra.language === "string" && /^(de|en|fr|es|it|pt|nl|pl|ru|cs|uk)$/.test(extra.language) ? extra.language : "unknown";
      const appVersion = /^[0-9]+\.[0-9]+\.[0-9]+(?:[-.][A-Za-z0-9.-]+)?$/.test(config.appVersion) ? config.appVersion : "development";
      const common = { app_version: appVersion, platform: platform(), client: globalThis.__GELUMPE_MOBILE ? "android" : globalThis.__TAURI__ ? "desktop" : "web", language, schema_version: 2, consent_version: config.policyVersion, country_source: country ? "user" : "ip", $process_person_profile: false };
      if (["red", "blue", "hacktribe", "unknown"].includes(extra.model)) common.model = extra.model;
      common.connection = ["real_device", "emulator", "none"].includes(extra.connection) ? extra.connection : "none";
      if (typeof extra.firmware_version === "string" && /^\d{1,2}\.\d{1,2}(?:\.\d{1,2})?$/.test(extra.firmware_version)) common.firmware_version = extra.firmware_version;
      if (country) { common.$geoip_disable = true; common.$geoip_country_code = country; }
      if (event === "page_viewed") currentPage = props.page;
      if (event === "toast_error" && currentPage) props.page = currentPage;
      const timestamp = now();
      const events = [{ event, properties: props }];
      if (event === "page_viewed" && common.client === "web" && globalThis.location?.origin === WEB_ORIGIN) {
        const time = timestamp.getTime();
        if (!webSession || time - webSession.last >= 30 * 60_000 || time - webSession.start >= 24 * 60 * 60_000) {
          webSession = { id: sessionId(time, uuid()), start: time };
        }
        webSession.last = time;
        const path = props.page === "start" ? "/" : `/${props.page}`;
        events.push({ event: "$pageview", properties: {
          $session_id: webSession.id, $current_url: `${WEB_ORIGIN}${path}`,
          $host: globalThis.location.hostname, $pathname: path, $lib: "web", page: props.page,
        } });
      }
      for (const entry of events) {
        if (pending.size >= 8) break;
        const controller = new AbortController();
        const timer = setTimeout(() => { pending.delete(controller); controller.abort(); }, 5000);
        timer.unref?.();
        pending.set(controller, timer);
        let request;
        try {
          request = send(ENDPOINT, { method: "POST", headers: { "Content-Type": "application/json" }, credentials: "omit", referrerPolicy: "no-referrer", signal: controller.signal,
            body: JSON.stringify({ api_key: config.projectKey, event: entry.event, timestamp: timestamp.toISOString(), properties: { ...common, ...entry.properties, distinct_id: identity } }),
          });
        } catch { clearTimeout(timer); pending.delete(controller); return false; }
        Promise.resolve(request).catch(() => {}).finally(() => { clearTimeout(timer); pending.delete(controller); });
      }
      if (!hadIdentity) notify();
      return true;
    } catch { return false; }
  }
  refreshConsent();
  return { track, getConsent, setConsent, getCountry, setCountry, analyticsIdentity, refreshConsent,
    analyticsAvailable: () => available, privacyUrl: () => available ? config.privacyUrl : "",
    subscribeConsent(listener) { listeners.add(listener); return () => listeners.delete(listener); },
  };
}

let deviceContext = {};
export function setAnalyticsContext(next = {}) { deviceContext = { model: next.model, firmware_version: next.firmware_version, connection: next.connection }; }
export function connectionEnvironment() { return deviceContext.connection ?? "none"; }
const client = createAnalytics({ config: ANALYTICS_CONFIG, context: () => ({ ...deviceContext, language: globalThis.document?.documentElement.lang?.split("-")[0] }) });
export const { track, getConsent, setConsent, getCountry, setCountry, analyticsIdentity, analyticsAvailable, privacyUrl, subscribeConsent } = client;
globalThis.addEventListener?.("storage", event => {
  if (event.key === CONSENT_KEY || event.key === ID_KEY || event.key === null) client.refreshConsent();
});
