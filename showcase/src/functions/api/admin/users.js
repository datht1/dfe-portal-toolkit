// Account administration for users in group "admin". All changes are logged in admin_log.
// GET  -> list accounts (no hashes) + known groups.   POST {action, ...} -> create | reset | update | delete.
// New and reset passwords are random, hashed here, and returned ONCE in the response to the admin.
import { getUser, json, sameOrigin, pbkdf2Hex, safeEqual, countAttempt } from "../../_lib/auth.js";
import { CATALOG } from "../../_lib/catalog.js";

const LOGIN = /^([a-z0-9][a-z0-9._-]{2,40}|[a-z0-9._%+'-]{1,64}@[a-z0-9.-]{1,190}\.[a-z]{2,24})$/;
const GROUP = /^(\*|[a-z0-9][a-z0-9_-]{0,40})$/;

function cleanGroups(v) {
  const gs = String(v || "").split(",").map((g) => g.trim().toLowerCase()).filter(Boolean);
  if (gs.length > 20 || gs.some((g) => !GROUP.test(g))) return null;
  return [...new Set(gs)].join(",");
}
const cleanText = (v, n) => String(v || "").replace(/[\u0000-\u001f\u007f<>]/g, "").trim().slice(0, n);

function newPassword() {
  const abc = "ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz23456789-_.!@#$";   // exactly 64 symbols (review N6)
  if (abc.length !== 64) throw new Error("alphabet must have 64 symbols");
  const b = new Uint8Array(20); crypto.getRandomValues(b);
  return [...b].map((x) => abc[x % abc.length]).join("");     // 64 symbols: no modulo bias
}
async function hashFor(env, pw) {
  const iter = Math.min(Math.max(parseInt(env.PBKDF2_ITER || "100000", 10) || 100000, 10000), 100000);
  const s = new Uint8Array(16); crypto.getRandomValues(s);
  const salt = [...s].map((x) => x.toString(16).padStart(2, "0")).join("");
  return { hash: await pbkdf2Hex(pw, salt, iter), salt, iter };
}
async function log(env, admin, action, target, detail) {
  await env.DB.prepare("INSERT INTO admin_log (ts, admin, action, target, detail) VALUES (?, ?, ?, ?, ?)")
    .bind(Math.floor(Date.now() / 1000), admin, action, target, detail || "").run();
}
async function adminOr404(request, env) {
  if (env.ADMIN_HOST && new URL(request.url).hostname !== env.ADMIN_HOST) return null;   // only on the Access-protected host
  const u = await getUser(request, env);
  return u && u.groups.has("admin") ? u : null;
}
async function adminCount(env, exceptLogin) {
  const r = await env.DB.prepare("SELECT COUNT(*) AS n FROM users WHERE active = 1 AND pw_hash IS NOT NULL AND (',' || groups || ',') LIKE '%,admin,%' AND email != ?")
    .bind(exceptLogin || "").first();
  return r ? r.n : 0;
}

export async function onRequestGet({ request, env }) {
  const me = await adminOr404(request, env);
  if (!me) return json({ ok: false, error: "Not found" }, 404);
  const rows = await env.DB.prepare("SELECT email AS login, name, org, groups, active, created_at, last_login, (pw_hash IS NOT NULL) AS has_password FROM users ORDER BY email").all();
  const caseGroups = [...new Set(CATALOG.cases.flatMap((c) => c.groups || []))];
  const recent = await env.DB.prepare("SELECT ts, admin, action, target, detail FROM admin_log ORDER BY ts DESC LIMIT 30").all();
  return json({ ok: true, me: me.email, users: rows.results || [], groups: ["*", "admin", ...new Set(["sales", ...caseGroups])], log: recent.results || [] });
}

// Every change needs the admin's own password (review N2): a script running on this site (e.g. inside a report page)
// cannot drive the admin API on its own. Wrong passwords count towards the same lockout as the login.
async function reauth(env, me, pw) {
  const now = Math.floor(Date.now() / 1000);
  if (await countAttempt(env.DB, "a:" + me.email, now, 5)) return "locked";
  const row = await env.DB.prepare("SELECT pw_hash, pw_salt, pw_iter FROM users WHERE email = ?").bind(me.email).first();
  if (!row || !row.pw_hash || typeof pw !== "string" || !pw || pw.length > 1024) return "bad";
  const got = await pbkdf2Hex(pw, row.pw_salt, Math.min(Math.max(row.pw_iter | 0, 10000), 100000));
  if (!safeEqual(got, row.pw_hash)) return "bad";
  await env.DB.prepare("DELETE FROM login_attempts WHERE key = ?").bind("a:" + me.email).run();
  return "ok";
}
const randomVer = () => { const b = new Uint32Array(1); crypto.getRandomValues(b); return (b[0] % 2000000000) + 2; };   // review N1

export async function onRequestPost({ request, env }) {
  if (!sameOrigin(request)) return json({ ok: false, error: "Bad origin" }, 403);
  const me = await adminOr404(request, env);
  if (!me) return json({ ok: false, error: "Not found" }, 404);
  let b;
  try { b = await request.json(); } catch { return json({ ok: false, error: "Bad request" }, 400); }
  if (!b || typeof b !== "object") return json({ ok: false, error: "Bad request" }, 400);
  const ra = await reauth(env, me, b.admin_password);
  if (ra === "locked") return json({ ok: false, error: "Too many wrong passwords. Try again in 15 minutes." }, 429);
  if (ra !== "ok") return json({ ok: false, error: "Your password is required for changes (and must be correct)" }, 403);
  const login = String(b.login || "").trim().toLowerCase();
  if (!LOGIN.test(login)) return json({ ok: false, error: "Login must be a username (3-41 chars: a-z 0-9 . _ -) or an email address" }, 400);
  const now = Math.floor(Date.now() / 1000);
  const existing = await env.DB.prepare("SELECT email, groups, active FROM users WHERE email = ?").bind(login).first();

  if (b.action === "create") {
    if (existing) return json({ ok: false, error: "That login already exists" }, 409);
    const groups = cleanGroups(b.groups);
    if (groups === null) return json({ ok: false, error: "Bad group list" }, 400);
    const pw = newPassword(); const h = await hashFor(env, pw);
    try {
      await env.DB.prepare("INSERT INTO users (email, name, org, groups, active, session_ver, created_at, pw_hash, pw_salt, pw_iter) VALUES (?, ?, ?, ?, 1, ?, ?, ?, ?, ?)")
        .bind(login, cleanText(b.name, 100), cleanText(b.org, 100), groups, randomVer(), now, h.hash, h.salt, h.iter).run();
    } catch (e) { return json({ ok: false, error: "That login already exists" }, 409); }   // concurrent create
    await log(env, me.email, "create", login, "groups=" + groups);
    return json({ ok: true, login, password: pw });
  }
  if (!existing) return json({ ok: false, error: "No such login" }, 404);
  if (b.action === "reset") {
    const pw = newPassword(); const h = await hashFor(env, pw);
    await env.DB.prepare("UPDATE users SET pw_hash = ?, pw_salt = ?, pw_iter = ?, session_ver = session_ver + 1 WHERE email = ?").bind(h.hash, h.salt, h.iter, login).run();
    await env.DB.prepare("DELETE FROM login_attempts WHERE key = ?").bind("e:" + login).run();
    await log(env, me.email, "reset-password", login, "");
    return json({ ok: true, login, password: pw });
  }
  if (b.action === "update") {
    const groups = b.groups === undefined ? existing.groups : cleanGroups(b.groups);
    if (groups === null) return json({ ok: false, error: "Bad group list" }, 400);
    if (b.active !== undefined && typeof b.active !== "boolean") return json({ ok: false, error: "active must be true or false" }, 400);   // N7
    const active = b.active === undefined ? existing.active : (b.active ? 1 : 0);
    const losesAdmin = (existing.active === 1 && (existing.groups || "").split(",").includes("admin")) && (!active || !groups.split(",").includes("admin"));
    // N3: the "another active admin remains" check is part of the same UPDATE, so two admins cannot race past it
    const guard = losesAdmin ? " AND (SELECT COUNT(*) FROM users u2 WHERE u2.active = 1 AND u2.pw_hash IS NOT NULL AND (',' || u2.groups || ',') LIKE '%,admin,%' AND u2.email != users.email) > 0" : "";
    const res = await env.DB.prepare("UPDATE users SET groups = ?, active = ?, name = COALESCE(?, name), org = COALESCE(?, org), session_ver = session_ver + ? WHERE email = ?" + guard)
      .bind(groups, active, b.name === undefined ? null : cleanText(b.name, 100), b.org === undefined ? null : cleanText(b.org, 100),
            active === existing.active && groups === existing.groups ? 0 : 1, login).run();
    if (!res.meta || res.meta.changes !== 1) return json({ ok: false, error: "Keep at least one active admin" }, 409);
    await log(env, me.email, "update", login, `groups=${groups} active=${active}`);
    return json({ ok: true });
  }
  if (b.action === "delete") {
    if (login === me.email) return json({ ok: false, error: "You cannot delete your own account" }, 409);
    const isAdmin = (existing.groups || "").split(",").includes("admin") && existing.active === 1;
    const guard = isAdmin ? " AND (SELECT COUNT(*) FROM users u2 WHERE u2.active = 1 AND u2.pw_hash IS NOT NULL AND (',' || u2.groups || ',') LIKE '%,admin,%' AND u2.email != users.email) > 0" : "";
    const res = await env.DB.prepare("DELETE FROM users WHERE email = ?" + guard).bind(login).run();
    if (!res.meta || res.meta.changes !== 1) return json({ ok: false, error: "Keep at least one active admin" }, 409);
    await env.DB.prepare("DELETE FROM login_attempts WHERE key = ?").bind("e:" + login).run();
    await log(env, me.email, "delete", login, "");
    return json({ ok: true });
  }
  return json({ ok: false, error: "Unknown action" }, 400);
}
