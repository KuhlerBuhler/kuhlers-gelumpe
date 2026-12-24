import { BUNDLED_PRIVACY_URL } from "../../src/analytics-config.mjs";
import { el } from "./fields.mjs";
import { language, t } from "./i18n.mjs";
import { toast } from "./toast.mjs";
import { analyticsAvailable, analyticsIdentity, COUNTRY_CODES, getConsent, getCountry, privacyUrl, setConsent, subscribeConsent } from "./analytics.mjs";

const panels = new Set();
let offered = false;

subscribeConsent(() => {
  for (const panel of panels) {
    if (!panel.node.isConnected) { panels.delete(panel); continue; }
    panel.update();
  }
});

function privacyControl() {
  const url = privacyUrl() || BUNDLED_PRIVACY_URL;
  if (url !== BUNDLED_PRIVACY_URL) return el("a", { className: "cee-text-link", href: url, target: "_blank", rel: "noopener noreferrer", textContent: t("analytics.privacy") });
  const button = el("button", { type: "button", className: "btn", textContent: t("analytics.privacy") });
  button.addEventListener("click", () => {
    const title = el("h2", { id: "cee-analytics-privacy-title", className: "ui-dialog-title", textContent: t("analytics.privacy") });
    const dialog = el("dialog", { className: "ui-dialog ui-dialog-wide" });
    dialog.setAttribute("aria-labelledby", title.id);
    const close = el("button", { type: "button", className: "btn", textContent: t("common.close"), onclick: () => dialog.close() });
    const frame = el("iframe", { className: "cee-analytics-privacy-frame", title: t("analytics.privacy"), src: `${url}#${language() === "de" ? "de" : "en"}` });
    dialog.append(el("div", { className: "ui-dialog-box" }, [
      el("header", { className: "ui-dialog-head" }, [title, close]),
      el("div", { className: "ui-dialog-body" }, frame),
    ]));
    dialog.addEventListener("close", () => dialog.remove(), { once: true });
    document.body.append(dialog);
    if (window.ui?.openDialog) window.ui.openDialog(dialog); else dialog.showModal();
  });
  return button;
}

function preferences(prefix, withIdentity = false) {
  const available = analyticsAvailable();
  const app = el("input", { type: "checkbox", id: `${prefix}-app`, checked: getConsent().app, disabled: !available });
  app.setAttribute("role", "switch");
  app.setAttribute("aria-describedby", `${prefix}-app-help`);
  const necessary = el("input", { type: "checkbox", id: `${prefix}-necessary`, checked: true, disabled: true });
  necessary.setAttribute("role", "switch");
  necessary.setAttribute("aria-describedby", `${prefix}-necessary-help`);
  const device = el("input", { type: "checkbox", id: `${prefix}-device`, checked: false, disabled: true });
  device.setAttribute("role", "switch");
  device.setAttribute("aria-describedby", `${prefix}-device-help`);
  let countries;
  try { countries = new Intl.DisplayNames([language()], { type: "region" }); } catch { /* the code stays readable */ }
  const country = el("select", { className: "select", id: `${prefix}-country`, disabled: !available || !getConsent().app }, [
    el("option", { value: "", textContent: t("analytics.country.auto") }),
    ...COUNTRY_CODES.map(code => el("option", { value: code, textContent: countries?.of(code) ?? code })).sort((a, b) => a.textContent.localeCompare(b.textContent, language())),
  ]);
  country.value = getCountry();
  app.addEventListener("change", () => { country.disabled = !available || !app.checked; });
  const identity = el("input", { className: "input", type: "text", id: `${prefix}-identity`, readOnly: true });
  const identityRow = el("div", { className: "cee-settings" }, [
    el("label", { htmlFor: identity.id, textContent: t("analytics.identity") }),
    identity,
    el("p", { className: "ui-field-help", textContent: t("analytics.identity.hint") }),
  ]);
  const choice = (input, label, hint, id) => el("label", { className: "ui-switch" }, [
    input,
    el("span", { className: "ui-switch-track", ariaHidden: "true" }),
    el("span", { className: "ui-switch-text" }, [
      t(label),
      el("span", { className: "ui-switch-hint", id, textContent: t(hint) }),
    ]),
  ]);
  const content = el("div", { className: "cee-settings" }, [
    el("p", { textContent: t("analytics.intro") }),
    choice(necessary, "analytics.necessary", "analytics.necessaryHint", `${prefix}-necessary-help`),
    choice(app, "analytics.app.label", "analytics.app.hint", `${prefix}-app-help`),
    el("div", { className: "ui-field" }, [el("label", { className: "ui-field-label", htmlFor: country.id, textContent: t("analytics.country") }), country]),
    el("p", { className: "muted", textContent: t("analytics.exclusions") }),
    choice(device, "analytics.device.label", "analytics.device.hint", `${prefix}-device-help`),
    ...(!available ? [el("p", { className: "muted", textContent: t("analytics.unavailable") })] : []),
    privacyControl(),
    ...(withIdentity ? [identityRow] : []),
  ]);
  const save = el("button", { type: "button", className: "btn", id: `${prefix}-save`, disabled: !available, textContent: t("analytics.save") });
  const reject = el("button", { type: "button", className: "btn", id: `${prefix}-reject`, disabled: !available, textContent: t(withIdentity ? "analytics.reject" : "analytics.decline") });
  const accept = el("button", { type: "button", className: "btn", id: `${prefix}-accept-all`, disabled: !available, textContent: t("analytics.acceptAll") });
  const actions = el("div", { className: "cee-analytics-actions" }, [reject, save, accept]);
  const update = () => {
    app.checked = getConsent().app;
    country.disabled = !available || !app.checked;
    country.value = getCountry();
    identity.value = analyticsIdentity() ?? "";
    identityRow.hidden = !identity.value;
  };
  update();
  const panel = { node: content, update };
  panels.add(panel);
  const persist = allowed => {
    if (!analyticsAvailable()) return;
    const selectedCountry = country.value;
    const saved = setConsent({ app: allowed, device: false, country: selectedCountry });
    update();
    toast(t(saved.persisted ? "analytics.saved" : "analytics.notSaved"), saved.persisted ? "ok" : "warn");
  };
  return { content, actions, save, reject, accept, persist, release: () => panels.delete(panel), app };
}

export function createAnalyticsSettings() {
  const p = preferences("cee-analytics-settings", true);
  p.save.addEventListener("click", () => p.persist(p.app.checked));
  p.reject.addEventListener("click", () => p.persist(false));
  p.accept.addEventListener("click", () => p.persist(true));
  return el("section", { className: "ui-section", id: "cee-analytics-settings" }, [
    el("div", { className: "ui-section-head" }, el("h2", { className: "ui-section-title", textContent: t("analytics.title") })),
    p.content,
    p.actions,
  ]);
}

/** Offers a choice once per page load; closing the dialog grants nothing. */
export function offerAnalyticsConsent() {
  if (offered || !analyticsAvailable() || getConsent().decided) return;
  offered = true;
  const p = preferences("cee-analytics-choice");
  p.app.checked = false;
  const dialog = el("dialog", { className: "ui-dialog cee-analytics-consent", id: "cee-analytics-consent" });
  dialog.setAttribute("aria-labelledby", "cee-analytics-consent-title");
  const title = el("h2", { className: "ui-dialog-title", id: "cee-analytics-consent-title", textContent: t("analytics.title") });
  const close = el("button", { type: "button", className: "btn", textContent: t("common.close") });
  const settings = el("button", { type: "button", className: "btn", id: "cee-analytics-choice-settings", textContent: t("nav.settings") });
  const summary = el("div", { className: "ui-section" }, [
    el("p", { className: "ui-dialog-text", textContent: t("analytics.banner") }),
    privacyControl(),
  ]);
  const body = el("div", { className: "ui-dialog-body" }, summary);
  let detailed = false;
  function showDetails(show) {
    detailed = show;
    body.replaceChildren(show ? p.content : summary);
    settings.hidden = show;
    p.save.hidden = !show;
    title.textContent = t(show ? "analytics.settingsTitle" : "analytics.title");
    close.textContent = t(show ? "analytics.back" : "common.close");
    if (show) p.app.focus();
    else settings.focus();
  }
  close.addEventListener("click", () => { if (detailed) showDetails(false); else dialog.close(); });
  settings.addEventListener("click", () => showDetails(true));
  p.actions.insertBefore(settings, p.save);
  p.save.hidden = true;
  dialog.append(el("div", { className: "ui-dialog-box" }, [
    el("header", { className: "ui-dialog-head" }, [title, close]),
    body,
    el("footer", { className: "ui-dialog-foot" }, p.actions),
  ]));
  p.save.addEventListener("click", () => { p.persist(p.app.checked); dialog.close(); });
  p.reject.addEventListener("click", () => { p.persist(false); dialog.close(); });
  p.accept.addEventListener("click", () => { p.persist(true); dialog.close(); });
  dialog.addEventListener("close", () => { p.release(); dialog.remove(); }, { once: true });
  document.body.append(dialog);
  if (window.ui?.openDialog) window.ui.openDialog(dialog);
  else dialog.showModal();
}
