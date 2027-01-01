import { el } from "./fields.mjs";
import { text as messageText } from "../../src/text.mjs";
import { t } from "./i18n.mjs";
import { toast } from "./toast.mjs";
import { ACCOUNT_CONFIG } from "./account-config.mjs";
import { createAccountClient } from "./account-client.mjs";

export function accountPage(root, { client = createAccountClient({ config: ACCOUNT_CONFIG }), onState = () => {}, onSignIn = () => {}, onDelete = () => {}, onProfile = () => {}, onSettings = () => {} } = {}) {
  let statusKnown = false;
  let busy = false, loginUrl = "", polling = false, revision = 0;
  const button = (id, key, run, danger = false) => el("button", { id, type: "button", className: `btn${danger ? " danger" : ""}`, textContent: t(key), disabled: busy, onclick: run });
  function errorToast(error) {
    if (error.message === "cancelled") return;
    const key = ({ denied: "account.denied", expired: "account.expired", unavailable: "account.unavailable", storage_unavailable: "account.storageUnavailable", persistence_unavailable: "account.persistenceUnavailable" })[error.message] ?? "account.error";
    toast(messageText(key), "error");
  }
  async function act(action, focus) {
    const current = ++revision;
    busy = true; render();
    try { await action(); } catch (error) { if (current === revision) errorToast(error); }
    finally {
      if (current === revision) {
        busy = false; render();
        if (focus !== false) root.querySelector(focus ?? "#cee-account-login, #cee-account-logout")?.focus();
      }
    }
  }
  function login() {
    if (busy || loginUrl || polling || client.session() || !client.available()) return;
    return act(async () => { loginUrl = (await client.begin()).login_url; }, "#cee-account-continue");
  }
  function logout() {
    if (busy || !client.session()) return;
    return act(async () => { await client.logout(); statusKnown = true; });
  }
  async function cancel() {
    loginUrl = ""; polling = false;
    await act(() => client.cancel());
  }
  async function finish() {
    if (polling) return;
    const current = ++revision;
    polling = true;
    // Keep the clicked link mounted until the browser has followed its default action.
    queueMicrotask(() => { if (current === revision) render(); });
    let signedIn = false;
    try { signedIn = !!(await client.complete()); } catch (error) { if (current === revision) errorToast(error); }
    finally {
      if (current === revision) {
        polling = false; loginUrl = ""; render();
        if (signedIn) onSignIn();
        root.querySelector("#cee-account-logout, #cee-account-login")?.focus();
      }
    }
  }
  async function remove() {
    if (!window.ui?.confirm || !(await window.ui.confirm({ title: t("account.deleteTitle"), text: t("account.deleteText"), confirmLabel: t("account.delete"), danger: true }))) return;
    const id = client.session()?.user.id;
    await act(async () => {
      await client.deleteAccount();
      statusKnown = true;
      if (id) onDelete(id);
    });
  }
  function render() {
    const session = client.session();
    const head = el("h2", { className: "ui-sr-only", textContent: t("nav.account") });
    const intro = el("p", { textContent: t("account.intro") });
    const body = el("div", { className: "ui-section" });
    if (session) {
      const identity = el("div", { className: "ui-row" });
      if (session.user.avatar_url) identity.append(el("img", { src: session.user.avatar_url, alt: "", width: 48, height: 48, referrerPolicy: "no-referrer" }));
      identity.append(el("p", { id: "cee-account-name", textContent: t("account.signedIn", { name: session.user.display_name }) }));
      const key = session.permissions.admin ? "account.admin" : session.permissions.moderator ? "account.moderator" : "account.member";
      body.append(identity, el("p", { id: "cee-account-role", textContent: t(key) }), el("p", { className: "muted", textContent: t("account.sessionHint") }),
        el("div", { className: "ui-page-actions" }, [button("cee-account-profile", "profile.mine", onProfile), button("cee-account-settings", "nav.settings", onSettings), button("cee-account-logout", "account.logout", () => logout()), button("cee-account-delete", "account.delete", remove, true)]));
    } else if (loginUrl) {
      const link = el("a", { id: "cee-account-continue", className: "btn", href: loginUrl, target: "_blank", rel: "noopener noreferrer", textContent: t("account.continue"), onclick: () => { void finish(); } });
      body.append(el("p", { role: "status", textContent: t("account.waiting") }), el("div", { className: "ui-page-actions" }, [link, button("cee-account-cancel", "common.cancel", cancel)]));
    } else {
      const loginButton = button("cee-account-login", "account.login", login);
      loginButton.disabled = busy || !client.available();
      body.append(el("p", { textContent: t("account.privacy") }), el("p", { className: "muted", textContent: t("account.sessionHint") }), loginButton);
      if (!client.available()) body.append(el("p", { className: "muted", textContent: t("account.unavailable") }));
    }
    root.replaceChildren(head, intro, body);
    if (busy && !loginUrl) body.append(el("p", { role: "status", textContent: t("account.checking") }));
    root.setAttribute("aria-busy", String(busy));
    onState({ user: session?.user, accountState: session ? "signed_in" : statusKnown ? "signed_out" : "unknown" });
  }
  async function restore() {
    if (!client.available() || busy || loginUrl || polling) return;
    await act(async () => {
      statusKnown = false;
      await client.restore();
      statusKnown = true;
    }, false);
  }
  globalThis.addEventListener?.("pagehide", () => { void client.cancel().catch(() => {}); });
  globalThis.addEventListener?.("focus", () => { void restore(); });
  globalThis.document?.addEventListener("visibilitychange", () => { if (!document.hidden) void restore(); });
  render();
  void restore();
  return { opened: restore, user: () => client.session()?.user, ownProfile: client.ownProfile, visitorProfile: client.visitorProfile };
}
