import { createAccountClient } from "./account-client.mjs";
import { text as messageText } from "../../src/text.mjs";
import { ACCOUNT_CONFIG } from "./account-config.mjs";
import { el } from "./fields.mjs";
import { loadLanguage, systemLanguage, t, translate } from "./i18n.mjs";
import { renderProfile } from "./profile-view.mjs";
import { toast } from "./toast.mjs";

const client = createAccountClient({ config: ACCOUNT_CONFIG });
const root = document.getElementById("cee-visitor-profile");
let revision = 0;

await loadLanguage(systemLanguage());
translate();

async function loadProfile() {
  const current = ++revision;
  root.replaceChildren();
  root.setAttribute("aria-busy", "true");
  try {
    const profile = await client.visitorProfile(location.hash.slice(1));
    if (current === revision) renderProfile(root, profile);
  } catch (error) {
    if (current !== revision) return;
    if (error.message === "not_found") root.append(el("p", { className: "cee-note", textContent: t("profile.notFound") }));
    else {
      toast(messageText("profile.loadError"), "error");
      root.append(el("div", { className: "ui-row" }, el("button", {
        type: "button", className: "btn", textContent: t("profile.retry"), onclick: loadProfile,
      })));
    }
  } finally { if (current === revision) root.removeAttribute("aria-busy"); }
}

window.addEventListener("hashchange", loadProfile);
void loadProfile();
