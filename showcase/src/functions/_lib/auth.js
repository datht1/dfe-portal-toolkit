// DFE-TECH showcase - authentication helpers (Cloudflare Pages Functions, Web Crypto only).
// Passwords: PBKDF2-SHA256 (Workers allow at most 100000 iterations). Sessions: HMAC-SHA256 signed cookie,
// checked against the users table on every protected request (disable / revoke take effect at once).
import { CATALOG } from "./catalog.js";

export const COOKIE = "__Host-dfe_session";   // __Host-: Secure, Path=/, no Domain (F12)
export const SESSION_SECONDS = 8 * 3600;
const enc = new TextEncoder();

export const b64u = (buf) => btoa(String.fromCharCode(...new Uint8Array(buf))).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
export const unb64u = (s) => Uint8Array.from(atob(s.replace(/-/g, "+").replace(/_/g, "/") + "===".slice((s.length + 3) % 4)), (c) => c.charCodeAt(0));
const hex = (buf) => [...new Uint8Array(buf)].map((b) => b.toString(16).padStart(2, "0")).join("");
const unhex = (h) => Uint8Array.from(h.match(/../g) || [], (x) => parseInt(x, 16));

export function safeEqual(a, b) {            // constant time for equal-length strings
  if (typeof a !== "string" || typeof b !== "string" || a.length !== b.length) return false;
  let r = 0;
  for (let i = 0; i < a.length; i++) r |= a.charCodeAt(i) ^ b.charCodeAt(i);
  return r === 0;
}

export async function pbkdf2Hex(password, saltHex, iterations) {
  const key = await crypto.subtle.importKey("raw", enc.encode(password), "PBKDF2", false, ["deriveBits"]);
  const bits = await crypto.subtle.deriveBits({ name: "PBKDF2", hash: "SHA-256", salt: unhex(saltHex), iterations }, key, 256);
  return hex(bits);
}

async function hmacKey(secret) {
  if (!secret || secret.length < 32) throw new Error("SESSION_SECRET missing or shorter than 32 characters");
  return crypto.subtle.importKey("raw", enc.encode(secret), { name: "HMAC", hash: "SHA-256" }, false, ["sign", "verify"]);
}

export async function makeToken(env, email, ver) {
  const payload = b64u(enc.encode(JSON.stringify({ e: email, v: ver, x: Math.floor(Date.now() / 1000) + SESSION_SECONDS })));
  const sig = await crypto.subtle.sign("HMAC", await hmacKey(env.SESSION_SECRET), enc.encode(payload));
  return payload + "." + b64u(sig);
}

export function readCookie(request, name) {
  const h = request.headers.get("Cookie") || "";
  for (const part of h.split(/;\s*/)) {
    const i = part.indexOf("=");
    if (i > 0 && part.slice(0, i) === name) return part.slice(i + 1);
  }
  return null;
}

export async function getUser(request, env) {
  const tok = readCookie(request, COOKIE);
  if (!tok || tok.length > 2048) return null;
  const [payload, sig] = tok.split(".");
  if (!payload || !sig) return null;
  let ok = false, data;
  try {
    ok = await crypto.subtle.verify("HMAC", await hmacKey(env.SESSION_SECRET), unb64u(sig), enc.encode(payload));
    data = JSON.parse(new TextDecoder().decode(unb64u(payload)));
  } catch { return null; }
  if (!ok || !data || typeof data.e !== "string" || !(data.x > Date.now() / 1000)) return null;
  const row = await env.DB.prepare("SELECT email, name, org, groups, active, session_ver FROM users WHERE email = ?").bind(data.e).first();
  if (!row || row.active !== 1 || row.session_ver !== data.v) return null;
  return { email: row.email, name: row.name || row.email, org: row.org || "", groups: new Set((row.groups || "").split(",").map((g) => g.trim()).filter(Boolean)) };
}

// Access rules of private cases are read from D1 (table case_access), not from this deployment's catalog, so an old
// deployment URL (<hash>.<project>.pages.dev) cannot keep rules that were changed later (review F4).
export async function canView(user, entry, env) {
  if (!entry) return false;
  if (entry.public) return true;
  if (!user) return false;
  if (user.groups.has("*")) return true;
  const row = await env.DB.prepare("SELECT groups, users FROM case_access WHERE slug = ?").bind(entry.slug).first();
  if (!row) return false;
  const users = (row.users || "").split(",").map((s) => s.trim()).filter(Boolean);
  if (users.includes(user.email)) return true;
  return (row.groups || "").split(",").map((g) => g.trim()).filter(Boolean).some((g) => user.groups.has(g));
}

export const caseBySlug = (slug) => CATALOG.cases.find((c) => c.slug === slug);

export const SEC = {
  "X-Content-Type-Options": "nosniff", "Referrer-Policy": "strict-origin-when-cross-origin", "X-Frame-Options": "SAMEORIGIN",
  "Permissions-Policy": "camera=(), microphone=(), geolocation=()", "Strict-Transport-Security": "max-age=31536000",
};
export function json(obj, status = 200, extra = {}) {
  return new Response(JSON.stringify(obj), { status, headers: { "Content-Type": "application/json; charset=utf-8", "Cache-Control": "no-store", ...SEC, ...extra } });
}

export function sameOrigin(request) {         // CSRF guard for POST: the browser's Origin must be this site
  const o = request.headers.get("Origin");
  return o !== null && o === new URL(request.url).origin;
}

export function cookie(value, maxAge, request) {
  const secure = new URL(request.url).protocol === "https:" || new URL(request.url).hostname === "localhost";
  return `${COOKIE}=${value}; Path=/; HttpOnly; SameSite=Lax; Max-Age=${maxAge}${secure ? "; Secure" : ""}`;
}

// Count the attempt FIRST, in one atomic statement, then decide (review F2: no read-check-write race).
export async function countAttempt(db, key, now, max) {
  const r = await db.prepare(
    "INSERT INTO login_attempts (key, fails, first_at, locked_until) VALUES (?1, 1, ?2, 0) " +
    "ON CONFLICT(key) DO UPDATE SET " +
    " fails = CASE WHEN ?2 - first_at >= ?3 AND locked_until <= ?2 THEN 1 ELSE fails + 1 END, " +
    " first_at = CASE WHEN ?2 - first_at >= ?3 AND locked_until <= ?2 THEN ?2 ELSE first_at END, " +
    " locked_until = CASE WHEN locked_until > ?2 THEN locked_until " +
    "   WHEN (CASE WHEN ?2 - first_at >= ?3 THEN 1 ELSE fails + 1 END) > ?4 THEN ?2 + ?5 ELSE 0 END " +
    "RETURNING locked_until").bind(key, now, 15 * 60, max, 15 * 60).first();
  return r && r.locked_until > now;
}

