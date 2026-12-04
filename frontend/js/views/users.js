// Copyright (c) 2026 Muhammad Ahmar. See LICENSE.
// users.js - accounts by invitation (SRS FR-31, FR-32, FR-34, FR-45). Administrators invite people by e-mail and set the role;
// the person activates the account and chooses their own password. Roles are only ever changed here.
import { get, post, patch, del } from "../api.js";
import { h, icon, clear, toast, modal, confirmBox, field, selectBox, setBusy, fmtDateTime, toggle, skeletons } from "../ui.js";

const ROLES = [["Guard", "Security guard"], ["Admin", "Administrator"]];

export default async function mount(ctx) {
  ctx.setHeader("Users", "Who can sign in, and what they may do");
  const body = h("tbody");
  const invite = h("button", { class: "btn btn-primary" }, icon("plus", "sm"), "Invite user");
  const legacy = h("button", { class: "btn" }, icon("lock", "sm"), "Create with password");
  const status = h("div", { class: "small muted" });
  ctx.root.append(h("div", { class: "stack stagger" },
    h("div", { class: "card flat" }, h("div", { class: "row wrap" },
      h("p", { class: "muted small grow" }, "Invite a person by e-mail and choose their role. They receive a secure, single-use link to activate the account and choose their own password. Google sign-in only works for people invited here."),
      legacy, invite), status),
    h("div", { class: "card pad0" }, h("div", { class: "table-wrap" }, h("table", { class: "tbl" }, h("thead", {}, h("tr", {}, ["User", "Status", "Role", "Active", "Last sign-in", ""].map((t) => h("th", {}, t)))), body)))));

  const chip = (cls, t) => h("span", { class: "chip " + cls }, t);
  async function load() {
    clear(body).append(h("tr", {}, h("td", { colspan: 6 }, ...skeletons(2, 44))));
    try {
      const [users, prov] = await Promise.all([get("/api/users"), get("/api/auth/providers")]);
      status.textContent = `E-mail sending: ${prov.email ? "configured" : "not configured (invitation links will be shown to you to share)"} · Google sign-in: ${prov.google ? "configured" : "not configured"}`;
      clear(body);
      users.forEach((u) => {
        const self = u.username.toLowerCase() === ctx.me.username.toLowerCase(), pending = u.status === "invited";
        const role = selectBox(ROLES, u.role); role.style.minWidth = "160px";
        role.addEventListener("change", async () => { try { await patch(`/api/users/${u.id}`, { role: role.value }); toast("Role changed", "ok"); } catch (e) { toast(e.message, "bad"); role.value = u.role; } });
        const tg = toggle("", !!u.enabled, async (v) => { try { await patch(`/api/users/${u.id}`, { enabled: v }); toast(v ? "Account enabled" : "Account disabled and signed out", "ok"); } catch (e) { toast(e.message, "bad"); tg.input.checked = !v; } });
        if (self) { tg.input.disabled = true; role.title = "You are signed in as this user"; }
        const acts = h("div", { class: "row gap-s", style: { justifyContent: "flex-end", flexWrap: "wrap" } });
        if (pending) {
          const re = h("button", { class: "btn btn-sm" }, icon("refresh", "sm"), "Resend"); re.addEventListener("click", () => resend(u, re));
          const cancel = h("button", { class: "btn btn-sm btn-danger" }, "Cancel invitation");
          cancel.addEventListener("click", async () => { if (await confirmBox({ title: `Cancel the invitation for ${u.email}?`, message: "The link stops working and the pending account is removed.", confirmText: "Cancel invitation", danger: true })) { try { await del(`/api/users/${u.id}`); toast("Invitation cancelled", "ok"); load(); } catch (e) { toast(e.message, "bad"); } } });
          acts.append(re, cancel);
        } else {
          const em = h("button", { class: "btn btn-sm", title: "Change the e-mail address used for invitations, reset links and Google sign-in" }, icon("edit", "sm"), "E-mail"); em.addEventListener("click", () => emailDialog(u));
          const reset = h("button", { class: "btn btn-sm" }, icon("lock", "sm"), "Reset password"); reset.addEventListener("click", () => resetDialog(u));
          const rm = h("button", { class: "btn btn-sm btn-danger icon-btn", "aria-label": "Delete user", disabled: self }, icon("trash", "sm"));
          rm.addEventListener("click", async () => { if (await confirmBox({ title: "Delete " + u.username + "?", message: "They will no longer be able to sign in. Their past actions stay in the audit history.", confirmText: "Delete", danger: true })) { try { await del(`/api/users/${u.id}`); toast("User deleted", "ok"); load(); } catch (e) { toast(e.message, "bad"); } } });
          acts.append(em, reset, rm);
        }
        const st = pending ? (u.invite_expired ? chip("bad", "Invitation expired") : chip("warn", "Invited · not activated")) : chip("ok", "Active");
        body.append(h("tr", {},
          h("td", {}, h("b", {}, u.full_name || u.username), self ? h("span", { class: "chip info", style: { marginLeft: "8px" } }, "you") : null,
            h("div", { class: "tiny faint" }, u.email ? `${u.email} · ${u.username}` : `${u.username} · no e-mail set`), u.must_change_password ? h("div", { class: "tiny faint" }, "must choose a new password at next sign-in") : null),
          h("td", {}, st, u.google_linked ? h("div", { class: "tiny faint" }, "Google linked") : null, pending && u.invite_expires_at ? h("div", { class: "tiny faint" }, (u.invite_expired ? "expired " : "valid until ") + fmtDateTime(u.invite_expires_at)) : null),
          h("td", {}, role), h("td", {}, tg.el), h("td", { class: "small muted" }, u.last_login ? fmtDateTime(u.last_login) : "Never"), h("td", {}, acts)));
      });
    } catch (e) { clear(body); toast(e.message, "bad"); }
  }

  function showResult(r, email) {
    if (r.email_sent) { toast(`Invitation e-mailed to ${email}`, "ok"); return; }
    const link = h("input", { class: "input", readonly: true, value: r.activation_link, "aria-label": "Activation link" });
    const copy = h("button", { class: "btn btn-sm" }, "Copy link"); copy.addEventListener("click", async () => { try { await navigator.clipboard.writeText(r.activation_link); toast("Link copied", "ok"); } catch { link.select(); } });
    modal({ title: "Invitation created, e-mail not sent", subtitle: r.email_error || "E-mail is not configured.",
      body: h("div", { class: "col" }, h("p", { class: "small muted" }, `Send this single-use link to ${email} yourself. It expires automatically. Set up e-mail in Settings to send invitations automatically.`), link, copy),
      actions: (m) => [h("button", { class: "btn btn-primary", onclick: () => m.close() }, "Done")] });
  }
  async function resend(u, btn) { setBusy(btn, true); try { showResult(await post(`/api/users/${u.id}/resend-invite`), u.email); load(); } catch (e) { toast(e.message, "bad"); } finally { setBusy(btn, false); } }

  function emailDialog(u) {
    const em = h("input", { class: "input", type: "email", value: u.email || "", placeholder: "name@example.com", maxlength: "120" }), err = h("div", { class: "err-text", role: "alert" });
    modal({ title: "Change e-mail", subtitle: `${u.username}. The linked Google account is unlinked and must sign in again.`, body: h("div", { class: "col" }, field("E-mail address", em), err),
      actions: (m) => { const b = h("button", { class: "btn btn-primary" }, "Save"); b.addEventListener("click", async () => { setBusy(b, true); try { await patch(`/api/users/${u.id}`, { email: em.value.trim() }); toast("E-mail saved", "ok"); m.close(); load(); } catch (e) { err.textContent = e.message; setBusy(b, false); } }); return [h("button", { class: "btn", onclick: () => m.close() }, "Cancel"), b]; } });
  }
  function resetDialog(u) {
    const pw = h("input", { class: "input", type: "text", autocomplete: "off", placeholder: "Temporary password" }); const err = h("div", { class: "err-text", role: "alert" });
    modal({ title: "Reset password", subtitle: `${u.username} will have to choose a new password at the next sign-in.`, body: h("div", { class: "col" }, field("Temporary password", pw, "At least 8 characters with a letter and a digit."), err),
      actions: (m) => { const b = h("button", { class: "btn btn-primary" }, "Set password"); b.addEventListener("click", async () => { setBusy(b, true); try { await patch(`/api/users/${u.id}`, { new_password: pw.value }); toast("Password reset", "ok"); m.close(); load(); } catch (e) { err.textContent = e.message; setBusy(b, false); } }); return [h("button", { class: "btn", onclick: () => m.close() }, "Cancel"), b]; } });
  }
  invite.addEventListener("click", () => {
    const nm = h("input", { class: "input", autocomplete: "off", placeholder: "Full name", maxlength: "80" }), em = h("input", { class: "input", type: "email", autocomplete: "off", placeholder: "name@ul.edu.pk", maxlength: "120" });
    const role = selectBox(ROLES, "Guard"); const err = h("div", { class: "err-text", role: "alert" });
    modal({ title: "Invite user", subtitle: "They get an e-mail with a single-use activation link and choose their own password.", body: h("div", { class: "col" }, field("Full name", nm), field("E-mail address", em, "The invitation is sent here. Google sign-in must use this same address."), field("Role", role, "Only administrators can change a role later."), err),
      actions: (m) => { const b = h("button", { class: "btn btn-primary" }, "Send invitation"); b.addEventListener("click", async () => { setBusy(b, true); try { const r = await post("/api/users/invite", { name: nm.value.trim(), email: em.value.trim(), role: role.value }); m.close(); showResult(r, em.value.trim()); load(); } catch (e) { err.textContent = e.message; setBusy(b, false); } }); return [h("button", { class: "btn", onclick: () => m.close() }, "Cancel"), b]; } });
  });
  legacy.addEventListener("click", () => {
    const un = h("input", { class: "input", autocomplete: "off", placeholder: "e.g. guard.ali", maxlength: "30" }), pw = h("input", { class: "input", autocomplete: "off", placeholder: "Temporary password" });
    const role = selectBox(ROLES, "Guard"); const err = h("div", { class: "err-text", role: "alert" });
    modal({ title: "Create with a temporary password", subtitle: "For people without an e-mail address. They choose their own password at the first sign-in.", body: h("div", { class: "col" }, field("Username", un, "3–30 letters, digits, dot, dash or underscore"), field("Temporary password", pw, "At least 8 characters with a letter and a digit."), field("Role", role), err),
      actions: (m) => { const b = h("button", { class: "btn btn-primary" }, "Create user"); b.addEventListener("click", async () => { setBusy(b, true); try { await post("/api/users", { username: un.value.trim(), password: pw.value, role: role.value }); toast("User created", "ok"); m.close(); load(); } catch (e) { err.textContent = e.message; setBusy(b, false); } }); return [h("button", { class: "btn", onclick: () => m.close() }, "Cancel"), b]; } });
  });
  await load();
}
