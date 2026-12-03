import { json, sameOrigin, cookie, getUser } from "../_lib/auth.js";
// Logout raises session_ver, so a copied cookie stops working too (this also signs the user out on other devices).
export async function onRequestPost({ request, env }) {
  if (!sameOrigin(request)) return json({ ok: false, error: "Bad origin" }, 403);
  const u = await getUser(request, env);
  if (u) await env.DB.prepare("UPDATE users SET session_ver = session_ver + 1 WHERE email = ?").bind(u.email).run();
  return json({ ok: true }, 200, { "Set-Cookie": cookie("", 0, request) });
}
