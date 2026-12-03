import { pbkdf2Hex, safeEqual, makeToken, json, sameOrigin, cookie, SESSION_SECONDS, countAttempt } from "../_lib/auth.js";

const MAX_EMAIL = 5, MAX_IP = 30;   // attempts per login / per IP in 15 min (offices share IPs)

function ipKey(ip) {                         // IPv6: one key per /64, so rotating addresses inside it does not help
  if (ip.includes(":")) {
    const parts = ip.split("::")[0].split(":").concat(["0", "0", "0", "0"]).slice(0, 4);
    return "i6:" + parts.join(":");
  }
  return "i:" + ip;
}

export async function onRequestPost({ request, env }) {
  if (!sameOrigin(request)) return json({ ok: false, error: "Bad origin" }, 403);
  let body;
  try { body = await request.json(); } catch { return json({ ok: false, error: "Bad request" }, 400); }
  if (!body || typeof body !== "object") return json({ ok: false, error: "Bad request" }, 400);
  const email = String(body.email || "").trim().toLowerCase();
  const password = String(body.password || "");
  if (!email || email.length > 254 || !password || password.length > 1024) return json({ ok: false, error: "Wrong email or password" }, 401);
  const now = Math.floor(Date.now() / 1000);
  const kE = "e:" + email, kI = ipKey(request.headers.get("CF-Connecting-IP") || "unknown");
  const lockedE = await countAttempt(env.DB, kE, now, MAX_EMAIL);
  const lockedI = await countAttempt(env.DB, kI, now, MAX_IP);
  if (lockedE || lockedI) return json({ ok: false, error: "Too many attempts. Try again in 15 minutes." }, 429);
  const iterDefault = Math.min(Math.max(parseInt(env.PBKDF2_ITER || "100000", 10) || 100000, 10000), 100000);
  const row = await env.DB.prepare("SELECT email, pw_hash, pw_salt, pw_iter, active, session_ver FROM users WHERE email = ?").bind(email).first();
  const u = row && row.pw_hash ? row : { pw_salt: "00112233445566778899aabbccddeeff", pw_iter: iterDefault, pw_hash: "0".repeat(64) };
  const iter = Math.min(Math.max(u.pw_iter | 0, 10000), 100000);
  const got = await pbkdf2Hex(password, u.pw_salt, iter);
  if (!row || !row.pw_hash || row.active !== 1 || !safeEqual(got, row.pw_hash)) return json({ ok: false, error: "Wrong email or password" }, 401);
  await env.DB.prepare("DELETE FROM login_attempts WHERE key = ?").bind(kE).run();
  await env.DB.prepare("UPDATE users SET last_login = ? WHERE email = ?").bind(now, email).run();
  return json({ ok: true }, 200, { "Set-Cookie": cookie(await makeToken(env, email, row.session_ver), SESSION_SECONDS, request) });
}
