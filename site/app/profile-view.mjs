import { profileWebUrl } from "../../src/account-profile.mjs";
import { el } from "./fields.mjs";
import { t } from "./i18n.mjs";

export function renderProfile(root, profile, { avatarUrl = "", preview = false } = {}) {
  const identity = el("div", { className: "ui-row" });
  if (avatarUrl) identity.append(el("img", { className: "cee-profile-avatar", src: avatarUrl, alt: "", width: 48, height: 48, referrerPolicy: "no-referrer" }));
  identity.append(el("bdi", { className: "cee-profile-name", textContent: profile.display_name }));
  root.replaceChildren(identity);
  if (!preview && profile.visibility === "private") {
    root.append(el("p", { className: "cee-note", textContent: t("profile.privateNotice") }));
    return;
  }
  if (profile.bio) root.append(el("p", { className: "cee-profile-bio", textContent: profile.bio }));
  const cards = el("ul", { className: "ui-card-grid cee-profile-link-grid" });
  for (const link of profile.links) {
    const url = profileWebUrl(link.url);
    if (!url) continue;
    cards.append(el("li", { className: "ui-card" }, [
      el("a", { className: "ui-card-title ui-card-link", textContent: link.title || url.hostname, href: url.href, target: "_blank", rel: "noopener noreferrer" }),
      el("small", { className: "muted", textContent: url.hostname }),
    ]));
  }
  if (cards.childElementCount) root.append(cards);
}
