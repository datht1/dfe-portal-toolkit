// Guards /cases/<slug>/... . Public cases are static files. PRIVATE cases are NOT static files: they live in the
// R2 bucket bound as PRIVATE (key "<slug>/<path>") and are streamed from here only after a group check. So if the
// Function is ever bypassed (odd path, Pages "fail open" when the Functions quota is used up), no private data leaks.
// Anonymous on a non-public case: HTML -> /login/, other files -> 404. Signed in without access: 404 (no existence leak).
import { getUser, canView, caseBySlug, SEC } from "./_lib/auth.js";
import { ADMIN_HTML } from "./_lib/admin_page.js";

// CSP for our own case page (not for the ADR report, which needs inline scripts)
const CSP_PAGE = "default-src 'self'; script-src 'self'; style-src 'self' https://fonts.googleapis.com; font-src https://fonts.gstatic.com; " +
  "img-src 'self' data:; frame-src 'self'; connect-src 'self'; base-uri 'none'; form-action 'self'; frame-ancestors 'self'";
const TYPES = { html: "text/html; charset=utf-8", js: "text/javascript; charset=utf-8", css: "text/css; charset=utf-8",
  json: "application/json", png: "image/png", jpg: "image/jpeg", jpeg: "image/jpeg", gif: "image/gif", svg: "image/svg+xml",
  ico: "image/x-icon", cur: "image/x-icon", webp: "image/webp", mp4: "video/mp4", webm: "video/webm", wasm: "application/wasm",
  woff: "font/woff", woff2: "font/woff2", ttf: "font/ttf", txt: "text/plain; charset=utf-8", map: "application/json" };

async function notFound(context) {
  const r = await context.env.ASSETS.fetch(new URL("/404.html", context.request.url));
  return new Response(r.body, { status: 404, headers: { "Content-Type": "text/html; charset=utf-8", "Cache-Control": "no-store", ...SEC } });
}

// Decode %xx repeatedly, turn "\" into "/", collapse "//", resolve "." and "..": the path a file server could end up at.
function canonical(path) {
  let p = path;
  for (let i = 0; i < 3; i++) { try { const d = decodeURIComponent(p); if (d === p) break; p = d; } catch { return null; } }
  if (/[\u0000-\u001f\u007f]/.test(p)) return null;          // control characters (review F6)
  p = p.replace(/\\/g, "/").replace(/\/{2,}/g, "/");
  const out = [];
  for (const seg of p.split("/")) { if (seg === "..") out.pop(); else if (seg !== ".") out.push(seg); }
  return out.join("/") || "/";
}

async function servePrivate(context, slug, rest) {
  const { request, env } = context;
  let key = slug + (rest && rest !== "/" ? rest : "/index.html");
  if (key.endsWith("/")) key += "index.html";
  const range = request.headers.get("Range");
  let obj, status = 200, extra = {};
  const m = range && range.match(/^bytes=(\d*)-(\d*)$/);
  if (m && (m[1] || m[2])) {
    const head = await env.PRIVATE.head(key);
    if (!head) return notFound(context);
    let start = m[1] ? parseInt(m[1], 10) : Math.max(0, head.size - parseInt(m[2], 10));
    let end = m[1] && m[2] ? Math.min(parseInt(m[2], 10), head.size - 1) : head.size - 1;
    if (start > end || start >= head.size) return new Response(null, { status: 416, headers: { "Content-Range": `bytes */${head.size}`, "Cache-Control": "no-store", ...SEC } });
    obj = await env.PRIVATE.get(key, { range: { offset: start, length: end - start + 1 } });
    status = 206; extra = { "Content-Range": `bytes ${start}-${end}/${head.size}`, "Content-Length": String(end - start + 1) };
  } else {
    obj = await env.PRIVATE.get(key);
  }
  if (!obj) return notFound(context);
  const ext = (key.split(".").pop() || "").toLowerCase();
  const h = { "Content-Type": TYPES[ext] || "application/octet-stream", "Accept-Ranges": "bytes",
    "Cache-Control": "private, no-store", "X-Robots-Tag": "noindex, nofollow", ...SEC, ...extra };
  if (status === 200 && obj.size !== undefined) h["Content-Length"] = String(obj.size);
  if (key === slug + "/index.html") h["Content-Security-Policy"] = CSP_PAGE;
  return new Response(request.method === "HEAD" ? null : obj.body, { status, headers: h });
}

const wantsHtml = (req, rest) => (req.headers.get("Accept") || "").includes("text/html") || rest === "" || rest === "/" || rest.endsWith(".html");

export async function onRequest(context) {
  const { request } = context;
  const url = new URL(request.url);
  const canon = canonical(url.pathname);
  if (canon === null) return notFound(context);
  let once;
  try { once = decodeURIComponent(url.pathname); } catch { return notFound(context); }
  if (/^\/admin(\/|$)/i.test(canon)) {          // admin page: group "admin" only; others never see it exists
    // Only the exact spelling "/admin/" is served, so Cloudflare Access (path rule "/admin") always sees it first
    if (context.env.ADMIN_HOST && url.hostname !== context.env.ADMIN_HOST) return notFound(context);   // only on the Access-protected host
    if (url.pathname !== "/admin/") return new Response(null, { status: 308, headers: { Location: "/admin/", "Cache-Control": "no-store" } });
    const u = await getUser(request, context.env);
    if (u && u.groups.has("admin")) {
      return new Response(ADMIN_HTML, { status: 200, headers: { "Content-Type": "text/html; charset=utf-8", "Cache-Control": "no-store",
        "X-Robots-Tag": "noindex, nofollow", "Content-Security-Policy": CSP_PAGE, ...SEC } });
    }
    if (!u && request.method === "GET") return new Response(null, { status: 302, headers: { Location: "/login/?next=%2Fadmin%2F", "Cache-Control": "no-store", ...SEC } });
    return notFound(context);
  }
  const m = canon.match(/^\/cases\/([^/]+)(\/.*)?$/i);
  if (!m) return context.next();
  const slug = m[1].toLowerCase(), rest = m[2] || "";
  // odd spellings (//, \, ., .., double-encoding) never reach the file server; plain %xx (spaces, accents) is fine (F6)
  if (canon !== once) return new Response(null, { status: 308, headers: { Location: encodeURI(canon) + url.search, "Cache-Control": "no-store" } });
  if (!rest) return new Response(null, { status: 308, headers: { Location: encodeURI(canon) + "/" + url.search, "Cache-Control": "no-store" } });
  const entry = caseBySlug(slug);
  if (entry && entry.public && m[1] === slug) return context.next();
  if (request.method !== "GET" && request.method !== "HEAD") return notFound(context);
  const user = await getUser(request, context.env);
  if (user && entry && !entry.public && await canView(user, entry, context.env)) return servePrivate(context, slug, rest);
  if (!user && wantsHtml(request, rest)) {
    return new Response(null, { status: 302, headers: { Location: "/login/?next=" + encodeURIComponent(canon), "Cache-Control": "no-store", ...SEC } });
  }
  return notFound(context);
}
