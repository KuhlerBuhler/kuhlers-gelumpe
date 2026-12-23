import { el } from "./fields.mjs";
import { t } from "./i18n.mjs";
import { toast } from "./toast.mjs";

const MAX_LINKS = 3;
const MAX_BIO = 240;
const MAX_TITLE = 60;
const MAX_URL = 2048;
const draftKey = id => `cee.profile.draft.${id}`;

function webUrl(value) {
  try {
    const url = new URL(value);
    if ((url.protocol === "https:" || url.protocol === "http:") && !url.username && !url.password) return url;
  } catch { /* Invalid URL. */ }
  return null;
}

function readDraft(id) {
  try {
    const saved = JSON.parse(localStorage.getItem(draftKey(id)));
    if (typeof saved?.bio === "string" && Array.isArray(saved.links)) {
      return {
        bio: saved.bio.slice(0, MAX_BIO),
        links: saved.links.filter(link => typeof link?.title === "string" && typeof link.url === "string"
          && link.url.length <= MAX_URL && webUrl(link.url))
          .slice(0, MAX_LINKS).map(link => ({ title: link.title.slice(0, MAX_TITLE), url: link.url })),
      };
    }
  } catch { /* Storage can be blocked. */ }
  return { bio: "", links: [] };
}

export function forgetProfileDraft(id) {
  try { localStorage.removeItem(draftKey(id)); } catch { /* Storage can be blocked. */ }
}

export function openProfileDraft(user, currentUser) {
  const saved = readDraft(user.id);
  const title = el("h2", { id: "cee-profile-title", className: "ui-dialog-title", textContent: t("profile.mine") });
  const dialog = el("dialog", { id: "cee-profile-dialog", className: "ui-dialog ui-dialog-wide" });
  dialog.setAttribute("aria-labelledby", title.id);
  dialog.addEventListener("close", () => dialog.remove(), { once: true });
  const button = (key, onclick) => el("button", { type: "button", className: "btn", textContent: t(key), onclick });
  const close = button("common.close", () => dialog.close());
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

  const bio = el("textarea", { className: "textarea", rows: 4, maxLength: MAX_BIO, value: saved.bio });
  const list = el("ul", { className: "cee-profile-link-list" });
  const add = button("profile.addLink", () => addRow({ title: "", url: "" }).focus());
  const form = el("form", { id: "cee-profile-edit", className: "ui-tabpanel ui-section", tabIndex: 0 });
  const submit = el("button", { type: "submit", className: "btn primary", textContent: t("common.save") });
  submit.setAttribute("form", form.id);
  const preview = el("div", { id: "cee-profile-preview", className: "ui-tabpanel ui-section", tabIndex: 0, hidden: true });
  const tabs = el("div", { className: "ui-tabs", role: "tablist" });
  tabs.setAttribute("aria-label", t("profile.mine"));
  for (const [panel, key, selected] of [[form, "common.edit", true], [preview, "plugins.preview", false]]) {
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
      url.setCustomValidity(!url.value || webUrl(url.value) ? "" : t("profile.invalidLink"));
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
      bio: bio.value.trim(),
      links: Array.from(list.children, row => {
        const [titleInput, url] = row.querySelectorAll("input");
        return { title: titleInput.value.trim(), url: url.value.trim() };
      }),
    };
  }
  function renderPreview() {
    const profile = draft();
    const cards = el("ul", { className: "ui-card-grid cee-profile-link-grid" });
    for (const link of profile.links) {
      const url = webUrl(link.url);
      if (!url) continue;
      cards.append(el("li", { className: "ui-card" }, [
        el("a", { className: "ui-card-title ui-card-link", textContent: link.title || url.hostname, href: url.href, target: "_blank", rel: "noopener noreferrer" }),
        el("small", { className: "muted", textContent: url.hostname }),
      ]));
    }
    preview.replaceChildren(identity(), ...(profile.bio ? [el("p", { className: "cee-profile-bio", textContent: profile.bio })] : []),
      ...(cards.childElementCount ? [cards] : []));
  }
  saved.links.forEach(addRow);
  form.append(identity(), field("profile.bio", bio), el("div", { className: "ui-section" }, [
    el("h3", { className: "ui-section-title", textContent: t("profile.links") }), list, el("div", { className: "ui-row" }, add),
  ]));
  form.addEventListener("submit", event => {
    event.preventDefault();
    if (currentUser()?.id !== user.id) { dialog.close(); return; }
    try {
      localStorage.setItem(draftKey(user.id), JSON.stringify(draft()));
      toast(t("profile.saved"), "ok");
    } catch { toast(t("profile.saveError"), "error"); }
  });
  dialog.append(el("div", { className: "ui-dialog-box" }, [
    el("header", { className: "ui-dialog-head" }, [title, close]),
    el("div", { className: "ui-dialog-body" }, [
      el("p", { className: "cee-note", textContent: t("profile.local") }), tabs, form, preview,
    ]),
    el("footer", { className: "ui-dialog-foot" }, submit),
  ]));
  document.body.append(dialog);
  window.ui.tabs(tabs, { hash: false, onChange(id) {
    submit.hidden = id !== form.id;
    if (id === preview.id) renderPreview();
  } });
  window.ui.openDialog(dialog);
  return dialog;
}
