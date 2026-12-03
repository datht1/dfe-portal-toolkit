// DFE-TECH showcase - sign-in menu, private case cards, filters, login form. No innerHTML with server data.
(function () {
  "use strict";
  const $ = (s, r = document) => r.querySelector(s);
  const el = (tag, attrs = {}, kids = []) => {
    const e = document.createElement(tag);
    for (const [k, v] of Object.entries(attrs)) {
      if (k === "text") e.textContent = v; else if (k === "class") e.className = v; else e.setAttribute(k, v);
    }
    kids.forEach((k) => e.appendChild(k));
    return e;
  };
  const getJSON = async (u, opt) => { try { const r = await fetch(u, { credentials: "same-origin", ...opt }); return r.ok || r.status === 401 || r.status === 429 ? await r.json() : null; } catch { return null; } };

  async function authMenu() {
    const slot = $("#auth-slot");
    if (!slot) return null;
    const me = await getJSON("/api/me");
    slot.textContent = "";
    if (me && me.signed_in) {
      if (me.is_admin) slot.appendChild(el("a", { class: "admin-link", href: "/admin/", text: "Admin" }));
      slot.appendChild(el("span", { class: "who", text: me.name + (me.org ? " · " + me.org : "") }));
      const b = el("button", { class: "link-btn", type: "button", text: "Sign out" });
      b.addEventListener("click", async () => {
        await fetch("/api/logout", { method: "POST", credentials: "same-origin", headers: { "Content-Type": "application/json" }, body: "{}" });
        location.href = "/";
      });
      slot.appendChild(b);
    } else {
      slot.appendChild(el("a", { class: "btn-pill", href: "/login/?next=" + encodeURIComponent(location.pathname), text: "Sign in" }));
    }
    return me;
  }

  function card(c) {
    const kpis = el("div", { class: "kpis" }, (c.kpis || []).slice(0, 3).map((k) =>
      el("div", { class: "kpi" }, [el("b", { text: k.value }), el("span", { text: k.label })])));
    const chips = el("div", { class: "chips" }, (c.chips || []).map((x) => el("span", { class: "chip", text: x })));
    const a = el("a", { class: "card", href: "/cases/" + encodeURIComponent(c.slug) + "/", "data-tags": (c.filters || []).join("|") }, [
      el("div", { class: "card-media" }, [el("img", { src: "/cases/" + encodeURIComponent(c.slug) + "/hero.jpg", alt: c.title, loading: "lazy" }),
        el("span", { class: "badge private", text: "Shared with you" })]),
      el("div", { class: "body" }, [el("h2", { text: c.title }), chips, kpis])]);
    return a;
  }

  function filters() {
    const bar = $("#filters"), grid = $("#grid");
    if (!bar || !grid) return;
    const cards = [...grid.querySelectorAll(".card")];
    const tags = [...new Set(cards.flatMap((c) => (c.dataset.tags || "").split("|").filter(Boolean)))].sort();
    bar.textContent = "";
    if (tags.length < 2) { bar.hidden = true; return; }
    bar.hidden = false;
    let active = "";
    const btns = ["All", ...tags].map((t) => {
      const b = el("button", { type: "button", class: "filter", "aria-pressed": t === "All" ? "true" : "false", text: t });
      b.addEventListener("click", () => {
        active = t === "All" ? "" : t;
        btns.forEach((x) => x.setAttribute("aria-pressed", String(x === b)));
        let n = 0;
        cards.forEach((c) => { const show = !active || (c.dataset.tags || "").split("|").includes(active); c.hidden = !show; n += show; });
        const s = $("#filter-status"); if (s) s.textContent = n + (n === 1 ? " case" : " cases");
      });
      return b;
    });
    bar.appendChild(el("span", { class: "filter-label", text: "Filter:" }));
    btns.forEach((b) => bar.appendChild(b));
  }

  async function landing(me) {
    const grid = $("#grid");
    if (!grid) return;
    if (me && me.signed_in) {
      const r = await getJSON("/api/cards");
      ((r && r.cards) || []).forEach((c) => grid.prepend(card(c)));
    }
    filters();
  }

  function loginForm() {
    const f = $("#login-form");
    if (!f) return;
    const msg = $("#login-msg");
    let next = "/";
    try {                                   // only same-origin targets (review F1: "/%09/evil.example" etc.)
      const u = new URL(new URLSearchParams(location.search).get("next") || "/", location.origin);
      if (u.origin === location.origin) next = u.pathname + u.search + u.hash;
    } catch { next = "/"; }
    f.addEventListener("submit", async (ev) => {
      ev.preventDefault();
      msg.textContent = "Signing in…";
      const r = await getJSON("/api/login", { method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ email: f.login.value, password: f.password.value }) });
      if (r && r.ok) { location.href = next; return; }
      msg.textContent = (r && r.error) || "Sign-in is not available right now.";
      f.password.value = ""; f.password.focus();
    });
  }


  // ---------------- admin page (/admin/) ----------------
  async function adminPage() {
    const root = $("#admin-root");
    if (!root) return;
    const msg = $("#admin-msg"), pwBox = $("#admin-pw");
    const pwIn = $("#admin-self-pw");
    const post = async (body) => {
      if (!pwIn.value) { pwIn.focus(); return { ok: false, error: "Enter your own password at the top first (needed for every change)." }; }
      const r = await fetch("/api/admin/users", { method: "POST", credentials: "same-origin", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ ...body, admin_password: pwIn.value }) });
      let j = null; try { j = await r.json(); } catch {}
      return j || { ok: false, error: "Request failed (" + r.status + ")" };
    };
    const showPw = (login, pw) => {
      pwBox.textContent = "";
      pwBox.hidden = false;
      pwBox.appendChild(el("strong", { text: "One-time password for " + login + ": " }));
      const code = el("code", { text: pw }); pwBox.appendChild(code);
      const b = el("button", { type: "button", class: "small", text: "Copy" });
      b.addEventListener("click", async () => { try { await navigator.clipboard.writeText(pw); b.textContent = "Copied"; } catch { b.textContent = "Select and copy"; } });
      pwBox.appendChild(b);
      pwBox.appendChild(el("p", { text: "Shown only now. Send it to the user through a safe channel; it is not stored anywhere readable. Clear your clipboard history afterwards." }));
    };
    async function load() {
      const r = await fetch("/api/admin/users", { credentials: "same-origin" });
      if (!r.ok) { msg.textContent = "Admin access required."; return; }
      const d = await r.json();
      const dl = $("#group-list"); dl.textContent = ""; d.groups.forEach((g) => dl.appendChild(el("option", { value: g })));
      const tb = $("#users-body"); tb.textContent = "";
      d.users.forEach((u) => {
        const groups = el("input", { value: u.groups || "", "aria-label": "Groups of " + u.login, list: "group-list" });
        const act = (label, fn, cls) => { const b = el("button", { type: "button", class: "small " + (cls || ""), text: label }); b.addEventListener("click", fn); return b; };
        const tr = el("tr", {}, [
          el("td", {}, [el("strong", { text: u.login }), el("div", { class: "muted", text: [u.name, u.org].filter(Boolean).join(" · ") })]),
          el("td", {}, [groups]),
          el("td", { text: u.active ? "active" : "disabled" }),
          el("td", { text: u.last_login ? new Date(u.last_login * 1000).toLocaleString() : "never" }),
          el("td", { class: "row-actions" }, [
            act("Save groups", async () => { const r = await post({ action: "update", login: u.login, groups: groups.value }); msg.textContent = r.ok ? "Saved " + u.login : r.error; load(); }),
            act(u.active ? "Disable" : "Enable", async () => { const r = await post({ action: "update", login: u.login, active: !u.active }); msg.textContent = r.ok ? "Updated " + u.login : r.error; load(); }),
            act("Reset password", async () => { if (!confirmInline(tr, "Reset password of " + u.login + "?")) return; const r = await post({ action: "reset", login: u.login }); if (r.ok) showPw(r.login, r.password); else msg.textContent = r.error; load(); }),
            u.login === d.me ? el("span", { class: "muted", text: "(you)" }) :
              act("Delete", async () => { if (!confirmInline(tr, "Delete " + u.login + "? This cannot be undone.")) return; const r = await post({ action: "delete", login: u.login }); msg.textContent = r.ok ? "Deleted " + u.login : r.error; load(); }, "danger"),
          ]),
        ]);
        tb.appendChild(tr);
      });
      const lb = $("#log-body"); lb.textContent = "";
      d.log.forEach((l) => lb.appendChild(el("li", { text: new Date(l.ts * 1000).toLocaleString() + " · " + l.admin + " · " + l.action + " · " + l.target + (l.detail ? " · " + l.detail : "") })));
    }
    // two-click confirmation inside the row (no browser dialogs)
    function confirmInline(tr, text) {
      if (tr.dataset.armed === text) { delete tr.dataset.armed; return true; }
      tr.dataset.armed = text; msg.textContent = text + " Click the same button again to confirm.";
      setTimeout(() => { if (tr.dataset.armed === text) delete tr.dataset.armed; }, 8000);
      return false;
    }
    $("#create-form").addEventListener("submit", async (ev) => {
      ev.preventDefault();
      const f = ev.target;
      const r = await post({ action: "create", login: f.login.value, name: f.name.value, org: f.org.value, groups: f.groups.value });
      if (r.ok) { showPw(r.login, r.password); f.reset(); msg.textContent = "Created " + r.login; } else msg.textContent = r.error;
      load();
    });
    load();
  }

  document.addEventListener("DOMContentLoaded", async () => {
    loginForm();
    adminPage();
    const me = await authMenu();
    await landing(me);
  });
})();
