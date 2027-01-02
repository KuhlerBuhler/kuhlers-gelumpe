import { el } from "./fields.mjs";
import { text as messageText } from "../../src/text.mjs";
import { t } from "./i18n.mjs";
import { toast } from "./toast.mjs";

import { MAX_LINKS, MAX_BIO, MAX_TITLE, MAX_URL, profileWebUrl } from "../../src/account-profile.mjs";
import { ACCOUNT_CONFIG } from "./account-config.mjs";
import { renderProfile } from "./profile-view.mjs";

const draftKey = id => `cee.profile.draft.${id}`;

function readDraft(id) {
  try {
    const saved = JSON.parse(localStorage.getItem(draftKey(id)));
    if (typeof saved?.bio === "string" && Array.isArray(saved.links)) {
      return {
        bio: saved.bio.slice(0, MAX_BIO),
        links: saved.links.filter(link => typeof link?.title === "string" && typeof link.url === "string"
          && link.url.length <= MAX_URL && profileWebUrl(link.url))
          .slice(0, MAX_LINKS).map(link => ({ title: link.title.slice(0, MAX_TITLE), url: link.url })),
      };
    }
  } catch { /* Storage can be blocked. */ }
  return { bio: "", links: [] };
}

export function forgetProfileDraft(id) {
  try { localStorage.removeItem(draftKey(id)); } catch { /* Storage can be blocked. */ }
}

export function openProfileDraft(user, saved, account) {
  const initial = saved.profile_id === null ? readDraft(user.id) : saved;
  let profileId = saved.profile_id, saving = false, visitorRevision = 0;
  let currentTab = "cee-profile-edit";
  const title = el("h2", { id: "cee-profile-title", className: "ui-dialog-title", textContent: t("profile.mine") });
  const dialog = el("dialog", { id: "cee-profile-dialog", className: "ui-dialog ui-dialog-wide" });
  dialog.setAttribute("aria-labelledby", title.id);
  dialog.addEventListener("close", () => dialog.remove(), { once: true });
  const button = (key, onclick) => el("button", { type: "button", className: "btn", textContent: t(key), onclick });
  const close = button("common.close", () => dialog.close());
  dialog.addEventListener("cancel", event => { if (saving) event.preventDefault(); });
  function identity() {
    const name = el("bdi", { className: "cee-profile-name", textContent: user.display_name });
    const row = el("div", { className: "ui-row" });
    if (user.avatar_url) row.append(el("img", { className: "cee-profile-avatar", src: user.avatar_url, alt: "", width: 48, height: 48, referrerPolicy: "no-referrer" }));
    row.append(name);
    return row;
  }
  function field(key, input) {
    return el("label", { className: "ui-field" }, [el("span", { className: "ui-field-label", textContent: t(key) }), input]);
  }

  const bio = el("textarea", { className: "textarea", rows: 4, maxLength: MAX_BIO, value: initial.bio });
  const visibility = el("select", { className: "select" }, [
    el("option", { value: "private", textContent: t("profile.private") }),
    el("option", { value: "public", textContent: t("profile.public") }),
  ]);
  visibility.value = saved.visibility;
  const list = el("ul", { className: "cee-profile-link-list" });
  const add = button("profile.addLink", () => addRow({ title: "", url: "" }).focus());
  const form = el("form", { id: "cee-profile-edit", className: "ui-tabpanel ui-section", tabIndex: 0 });
  const submit = el("button", { type: "submit", className: "btn cee-primary", textContent: t("common.save") });
  submit.setAttribute("form", form.id);
  const preview = el("div", { id: "cee-profile-preview", className: "ui-tabpanel ui-section", tabIndex: 0, hidden: true });
  const visitor = el("div", { id: "cee-profile-visitor", className: "ui-tabpanel ui-section", tabIndex: 0, hidden: true });
  const tabs = el("div", { className: "ui-tabs", role: "tablist" });
  tabs.setAttribute("aria-label", t("profile.mine"));
  for (const [panel, key, selected] of [[form, "common.edit", true], [preview, "plugins.preview", false], [visitor, "profile.visitor", false]]) {
    const tab = el("button", { id: `${panel.id}-tab`, type: "button", className: "ui-tab", role: "tab", tabIndex: selected ? 0 : -1, textContent: t(key) });
    tab.dataset.tab = panel.id;
    tab.setAttribute("aria-controls", panel.id);
    tab.setAttribute("aria-selected", String(selected));
    panel.setAttribute("role", "tabpanel");
    panel.setAttribute("aria-labelledby", tab.id);
    tabs.append(tab);
  }
  function addRow(link) {
    const row = el("li", { className: "cee-profile-link-row" });
    const titleInput = el("input", { type: "text", className: "input", maxLength: MAX_TITLE, value: link.title });
    const url = el("input", { type: "url", className: "input", maxLength: MAX_URL, required: true, value: link.url });
    function validate() {
      url.setCustomValidity(!url.value || profileWebUrl(url.value) ? "" : t("profile.invalidLink"));
    }
    url.addEventListener("input", validate);
    const remove = button("common.remove", () => {
      const neighbor = row.nextElementSibling ?? row.previousElementSibling;
      row.remove();
      add.disabled = false;
      (neighbor?.querySelector("input[type=url]") ?? add).focus();
    });
    row.append(field("profile.linkTitle", titleInput), field("profile.linkUrl", url), remove);
    list.append(row);
    add.disabled = list.children.length >= MAX_LINKS;
    return url;
  }
  function draft() {
    return {
      visibility: visibility.value,
      bio: bio.value.trim(),
      links: Array.from(list.children, row => {
        const [titleInput, url] = row.querySelectorAll("input");
        return { title: titleInput.value.trim(), url: url.value.trim() };
      }),
    };
  }
  async function renderVisitor() {
    const revision = ++visitorRevision;
    visitor.replaceChildren();
    if (!profileId) {
      visitor.append(el("p", { className: "cee-note", textContent: t("profile.saveFirst") }));
      return;
    }
    visitor.setAttribute("aria-busy", "true");
    const origin = ACCOUNT_CONFIG.requestBase ? location.origin : "https://gelumpe.morgenschiss.de";
    const shareUrl = new URL(`/profile.html#${profileId}`, origin);
    const link = el("a", { className: "btn", href: shareUrl.href, target: "_blank", rel: "noopener noreferrer", textContent: t("profile.openVisitor") });
    visitor.append(el("div", { className: "ui-row" }, link));
    try {
      const profile = await account.visitorProfile(profileId);
      if (revision !== visitorRevision || !dialog.open) return;
      const view = el("div", { className: "ui-section" });
      renderProfile(view, profile);
      visitor.prepend(view);
    } catch (error) {
      if (revision === visitorRevision && dialog.open) toast(messageText(error.message === "not_found" ? "profile.notFound" : "profile.loadError"), "error");
    } finally { if (revision === visitorRevision) visitor.removeAttribute("aria-busy"); }
  }
  initial.links.forEach(addRow);
  form.append(identity(), field("profile.bio", bio), el("div", { className: "ui-section" }, [
    el("h3", { className: "ui-section-title", textContent: t("profile.links") }), list, el("div", { className: "ui-row" }, add),
  ]), field("profile.visibility", visibility), el("p", { className: "cee-note", textContent: t("profile.visibilityHint") }));
  function saveState(active) {
    saving = active;
    submit.disabled = close.disabled = active;
    dialog.toggleAttribute("data-ui-static", active);
    form.setAttribute("aria-busy", String(active));
    for (const control of form.elements) control.disabled = active;
    add.disabled = active || list.children.length >= MAX_LINKS;
  }
  form.addEventListener("submit", async event => {
    event.preventDefault();
    if (saving) return;
    const value = draft();
    saveState(true);
    try {
      const result = await account.ownProfile(user.id, value);
      profileId = result.profile_id;
      forgetProfileDraft(user.id);
      if (dialog.open) toast(t("profile.saved"), "ok");
      if (dialog.open && currentTab === visitor.id) void renderVisitor();
    } catch {
      if (dialog.open) toast(messageText("profile.saveError"), "error");
    } finally { saveState(false); }
  });
  dialog.append(el("div", { className: "ui-dialog-box" }, [
    el("header", { className: "ui-dialog-head" }, [title, close]),
    el("div", { className: "ui-dialog-body" }, [
      tabs, form, preview, visitor,
    ]),
    el("footer", { className: "ui-dialog-foot" }, submit),
  ]));
  document.body.append(dialog);
  window.ui.tabs(tabs, { hash: false, onChange(id) {
    submit.hidden = id !== form.id;
    currentTab = id;
    if (id === preview.id) renderProfile(preview, { ...draft(), display_name: user.display_name }, { avatarUrl: user.avatar_url, preview: true });
    if (id === visitor.id) void renderVisitor();
    else visitorRevision++;
  } });
  window.ui.openDialog(dialog);
  return dialog;
}
