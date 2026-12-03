#!/usr/bin/env python3
"""Build the DFE-TECH Simulation Showcase: a Cloudflare Pages project with login and per-user case access.

Input : cases.json (or --config) + one ANONYMOUS ADR HTML export per case; src/ (functions, assets, schema).
Output: build_<date>_<time>/  public/ (static site)  functions/ (Pages Functions + generated catalog.js)
        schema.sql  wrangler.toml  README_DEPLOY.txt        - never overwrites an existing folder
Access: each case has "access": ["public"] or a list of groups (users in D1 carry groups; group "*" = all cases;
        "users": [emails] also allowed). Private cases are not in the static landing page, sitemap, llms.txt or JSON-LD;
        their files are served only through functions/_middleware.js after a group check.
Usage : python3 build_showcase.py [--config cases.json] [--out <new folder>]
"""
import base64, html, json, re, shutil, subprocess, sys, tempfile, time
from pathlib import Path

HERE = Path(__file__).resolve().parent
SRC = HERE / "src"
SAFE_FILE = int(24.5 * 1024 * 1024)  # Cloudflare Pages limit is 25 MiB per file
MAX_FILES = 20000
PRIVATE = [r"visibility=internal", r"status=draft", r"customer=", r"\b[A-Za-z]:\\\\?(datht|Users|ccfd)",
           r"127\.0\.0\.1:36588", r"192\.168\.\d+\.\d+", r"\bws02\b", r"tail87b0f0", r"adr_service", r"dfe_admin",
           r"magic_token", r"csrfmiddlewaretoken", r"'visibility':", r'data-tags="[^"]*=']

def esc(s): return html.escape(str(s), quote=True)

CSP_PAGE = ("default-src 'self'; script-src 'self'; style-src 'self' https://fonts.googleapis.com; font-src https://fonts.gstatic.com; "
            "img-src 'self' data:; frame-src 'self'; connect-src 'self'; base-uri 'none'; form-action 'self'; frame-ancestors 'self'")

# ------------------------------------------------------------------ report processing (from v1)
def shrink_videos(d: Path) -> list:
    done = []
    for v in d.rglob("*.mp4"):
        size = v.stat().st_size
        if size <= SAFE_FILE:
            continue
        dur = float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(v)],
                                   capture_output=True, text=True, check=True).stdout.strip())
        kbps = int(20 * 8 * 1024 * 1024 / dur / 1000)
        tmp = Path(tempfile.gettempdir()) / ("shrink_" + v.name)
        subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", str(v), "-c:v", "libx264", "-preset", "veryfast", "-b:v", f"{kbps}k",
                        "-maxrate", f"{int(kbps*1.2)}k", "-bufsize", f"{kbps*2}k", "-pix_fmt", "yuv420p", "-movflags", "+faststart",
                        "-an", str(tmp)], check=True)
        v.write_bytes(tmp.read_bytes()); tmp.unlink()
        done.append((v.name, size, v.stat().st_size))
    return done

def sanitize(s: str, redact: dict) -> tuple:
    n = {}
    s, n["data_tags_attrs"] = re.subn(r'\s*data-tags="[^"]*"', "", s)
    s, n["plot_tag_dicts"] = re.subn(r"tags:\s*\{[^{}]*\},", "tags: {},", s)
    for old, new in (redact or {}).items():
        k = s.count(old); s = s.replace(old, new); n[f"redact:{old[:40]}"] = k
    return s, n

def process_report(src: Path, dst: Path, title: str, redact: dict | None) -> dict:
    shutil.copytree(src, dst)
    n = {"scenes": 0, "videos_reencoded": shrink_videos(dst)}
    idx = dst / "index.html"
    s = idx.read_text(encoding="utf-8")
    def repl(m):
        n["scenes"] += 1
        name = f"media/scene_{n['scenes']:02d}.{(m.group('ext') or 'avz').lower()}"
        (dst / name).write_bytes(base64.b64decode(m.group("b64")))
        return m.group("pre") + f'src="{name}"'
    s = re.sub(r'(?P<pre><ansys-nexus-viewer\s+src_ext="(?P<ext>[A-Za-z0-9]+)"[^>]*?)src="data:application/octet-stream;base64,(?P<b64>[A-Za-z0-9+/=]+)"', repl, s, flags=re.S)
    s, n["sanitized"] = sanitize(s, redact)
    s = re.sub(r"<title>.*?</title>", f"<title>{esc(title)} | interactive report | DFE-TECH</title>", s, count=1, flags=re.S)
    idx.write_text(s, encoding="utf-8")
    return n

# ------------------------------------------------------------------ design
CSS = r"""
:root{--night:#0b0e15;--night2:#141a24;--ink:#1b222b;--muted:#4f5a66;--line:#dde3e8;--bg:#f4f7f6;--lime:#9be076;--green:#1f7a3f;--mint:#f0fffa}
*{box-sizing:border-box}html{scroll-behavior:smooth}
body{margin:0;font-family:"Plus Jakarta Sans","Segoe UI",Roboto,Arial,sans-serif;color:var(--ink);background:var(--bg);line-height:1.6}
a{color:var(--green)}img{max-width:100%}
:focus-visible{outline:3px solid var(--lime);outline-offset:2px;border-radius:4px}
.skip{position:absolute;left:-999px;top:8px;background:var(--lime);color:var(--night);padding:8px 14px;border-radius:6px;z-index:99;font-weight:700}
.skip:focus{left:12px}
.wrap{max-width:1320px;margin:0 auto;padding:0 24px}
header.top{background:var(--night);position:sticky;top:0;z-index:50;border-bottom:1px solid rgba(255,255,255,.08)}
.top .wrap{display:flex;align-items:center;justify-content:space-between;height:66px;gap:16px}
.brand{display:flex;align-items:center;gap:10px;text-decoration:none;color:#fff;font-weight:800;font-size:18px;white-space:nowrap}
.brand img{width:36px;height:36px}.brand .sub{color:var(--lime);font-weight:600;border-left:1px solid rgba(255,255,255,.25);padding-left:10px}
.top nav{display:flex;align-items:center;gap:20px}
.top nav a{color:rgba(255,255,255,.82);text-decoration:none;font-size:15px}.top nav a:hover{color:#fff}
#auth-slot{display:flex;align-items:center;gap:12px;min-width:90px;justify-content:flex-end}
.who{color:rgba(255,255,255,.75);font-size:14px}
.btn-pill{background:var(--lime);color:var(--night)!important;padding:8px 18px;border-radius:999px;font-weight:700;text-decoration:none}
.link-btn{background:none;border:1px solid rgba(255,255,255,.35);color:#fff;border-radius:999px;padding:6px 14px;cursor:pointer;font:inherit;font-size:14px}
.band{background:radial-gradient(1200px 400px at 75% -10%,rgba(155,224,118,.18),transparent 60%),var(--night);color:#fff}
.hero{padding-top:56px;padding-bottom:46px}.hero h1{margin:0 0 12px;font-size:42px;line-height:1.15;letter-spacing:-.5px}
.hero p{margin:0;color:#c8d0d8;font-size:18px;max-width:780px}
.points{display:flex;flex-wrap:wrap;gap:10px;margin-top:22px;padding:0;list-style:none}
.points li{border:1px solid rgba(255,255,255,.18);border-radius:999px;padding:5px 14px;font-size:14px;color:#e6ecef}
.toolbar{display:flex;flex-wrap:wrap;align-items:center;gap:8px;padding:26px 0 4px}
.filter-label{font-weight:600;color:var(--muted);margin-right:4px}
.filter{border:1px solid var(--line);background:#fff;border-radius:999px;padding:6px 14px;font:inherit;font-size:14px;cursor:pointer;color:var(--ink)}
.filter[aria-pressed=true]{background:var(--night);color:#fff;border-color:var(--night)}
#filter-status{margin-left:auto;color:var(--muted);font-size:14px}
.grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(min(520px,100%),1fr));gap:28px;padding:18px 0 64px}
.card{background:#fff;border:1px solid var(--line);border-radius:12px;overflow:hidden;text-decoration:none;color:inherit;display:flex;flex-direction:column;transition:box-shadow .15s,transform .15s}
.card:hover{box-shadow:0 10px 30px rgba(11,14,21,.14);transform:translateY(-2px)}
.card-media{position:relative;background:#fff;border-bottom:1px solid var(--line)}
.card-media img{width:100%;height:auto;aspect-ratio:16/9;object-fit:cover;display:block}
.badge{position:absolute;top:12px;left:12px;font-size:12.5px;font-weight:700;padding:4px 10px;border-radius:999px;background:var(--night);color:var(--lime)}
.badge.private{background:var(--lime);color:var(--night)}
.card .body{padding:20px 22px 22px}.card h2{font-size:22px;margin:0 0 10px;line-height:1.3}
.chips{display:flex;flex-wrap:wrap;gap:6px;margin:8px 0 4px}.chip{font-size:13px;border:1px solid var(--line);border-radius:999px;padding:2px 11px;color:var(--muted);background:#fff}
.band .chip{background:transparent;color:#dfe6ea;border-color:rgba(255,255,255,.25)}
.kpis{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:12px;margin:16px 0 0}
.kpi{border:1px solid var(--line);border-radius:8px;padding:12px 14px;background:var(--bg)}
.kpi b{display:block;font-size:24px;line-height:1.1;color:var(--night)}.kpi span{display:block;font-size:13.5px;color:var(--muted);margin-top:4px}
.kpi small{display:block;color:var(--muted);font-size:12.5px}
.band .kpi{background:rgba(255,255,255,.06);border-color:rgba(255,255,255,.14)}.band .kpi b{color:var(--lime);font-size:28px}
.band .kpi span,.band .kpi small{color:#c8d0d8}
.case-head{padding-top:26px;padding-bottom:34px}.crumb{font-size:14px;color:#aab4bd}.crumb a{color:#aab4bd}
.case-head h1{font-size:36px;margin:8px 0 8px;line-height:1.2}.case-head .lead{max-width:960px;color:#d3dade;font-size:17px}
.actions{margin:22px 0 0;display:flex;gap:12px;flex-wrap:wrap}
.btn{display:inline-block;padding:11px 20px;border-radius:999px;text-decoration:none;font-weight:700;font-size:15px}
.btn.primary{background:var(--lime);color:var(--night)}.btn.ghost{border:1px solid rgba(255,255,255,.4);color:#fff}
.report{padding:22px 16px 48px;max-width:none}
.report h2{font-size:20px;margin:0 0 4px 8px}.hint{font-size:14px;color:var(--muted);margin:0 0 12px 8px}
.frame{background:#fff;border:1px solid var(--line);border-radius:12px;overflow:hidden;box-shadow:0 4px 18px rgba(11,14,21,.06)}
.frame iframe{display:block;width:100%;height:calc(100vh - 120px);min-height:720px;border:0}
footer{background:var(--night);color:#aab4bd;font-size:14.5px}
footer .wrap{display:flex;flex-wrap:wrap;gap:20px 48px;justify-content:space-between;padding:34px 24px}
footer a{color:#fff}footer strong{color:#fff}.foot-links{display:flex;gap:20px;flex-wrap:wrap}
.login-page{min-height:calc(100vh - 66px - 110px);display:grid;place-items:center;padding:48px 16px}
.login-card{background:#fff;color:var(--ink);border-radius:14px;padding:32px 30px;width:min(420px,100%);box-shadow:0 20px 60px rgba(0,0,0,.35)}
.login-card h1{margin:0 0 6px;font-size:26px}.login-card p{margin:0 0 18px;color:var(--muted);font-size:15px}
.field{display:block;margin:0 0 14px}.field span{display:block;font-weight:600;font-size:14px;margin-bottom:5px}
.field input{width:100%;padding:11px 12px;border:1px solid #b9c3cc;border-radius:8px;font:inherit}
.login-card button{width:100%;background:var(--night);color:#fff;border:0;border-radius:999px;padding:12px;font:inherit;font-weight:700;cursor:pointer}
.on-dark{color:var(--lime)}.foot-note{margin:14px 0 0!important;font-size:14px}.sr{position:absolute;width:1px;height:1px;overflow:hidden;clip:rect(0 0 0 0)}
.admin-link{color:var(--lime)!important;font-weight:700}
.admin h2{font-size:20px;margin:28px 0 10px}.self-pw{max-width:420px;margin-top:22px}.admin .field input{background:#fff}
.create-form{display:grid;grid-template-columns:repeat(auto-fit,minmax(200px,1fr));gap:12px;align-items:end;background:#fff;border:1px solid var(--line);border-radius:12px;padding:16px}
.create-form button,.small{background:var(--night);color:#fff;border:0;border-radius:999px;padding:9px 16px;font:inherit;font-weight:700;cursor:pointer}
.small{padding:5px 11px;font-size:13px;font-weight:600;margin:2px}.small.danger{background:#a3261b}
.table-wrap{overflow-x:auto;background:#fff;border:1px solid var(--line);border-radius:12px}
table.users{width:100%;border-collapse:collapse;font-size:14.5px}table.users th,table.users td{padding:10px 12px;border-bottom:1px solid var(--line);text-align:left;vertical-align:top}
table.users input{width:100%;min-width:140px;padding:6px 8px;border:1px solid #b9c3cc;border-radius:6px;font:inherit}
.muted{color:var(--muted);font-size:13px}.row-actions{white-space:nowrap}
.pw-box{background:var(--mint);border:1px solid var(--lime);border-radius:12px;padding:14px 16px;margin:10px 0}.pw-box code{font-size:17px;padding:2px 8px;background:#fff;border-radius:6px;margin-right:8px}
.log{font-size:13.5px;color:var(--muted);padding-left:18px}#admin-msg{min-height:22px;font-weight:600}
#login-msg{min-height:22px;margin:12px 0 0;color:#a3261b;font-size:14.5px}
@media(max-width:760px){.wrap{padding:0 16px}.hero h1{font-size:30px}.case-head h1{font-size:26px}.brand{font-size:16px}.brand .sub{display:none}
 .top nav{gap:12px}.top nav a{display:none}.who{display:none}.kpis{gap:8px}.kpi{padding:10px}.kpi b{font-size:18px}.kpi span{font-size:12px}
 .band .kpi b{font-size:20px}.card .body{padding:16px}.card h2{font-size:19px}.frame iframe{min-height:560px}.report{padding:16px 8px 32px}}
"""

def page(site, title, body, *, desc="", canonical="", og_image="", jsonld=None, noindex=False):
    meta = [f'<meta name="description" content="{esc(desc or site["tagline"])}">',
            f'<meta property="og:title" content="{esc(title)}">', f'<meta property="og:description" content="{esc(desc or site["tagline"])}">',
            '<meta property="og:type" content="website">', '<meta name="theme-color" content="#0b0e15">']
    if canonical: meta += [f'<link rel="canonical" href="{esc(canonical)}">', f'<meta property="og:url" content="{esc(canonical)}">']
    if og_image: meta += [f'<meta property="og:image" content="{esc(og_image)}">', '<meta name="twitter:card" content="summary_large_image">']
    if noindex: meta.append('<meta name="robots" content="noindex, nofollow">')
    ld = "".join('<script type="application/ld+json">' + json.dumps(j, ensure_ascii=False).replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026") + "</script>" for j in (jsonld or []))  # F8
    return f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{esc(title)}</title>{''.join(meta)}
<link rel="icon" href="/assets/favicon.png"><link rel="preconnect" href="https://fonts.googleapis.com"><link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Plus+Jakarta+Sans:wght@400;600;700;800&display=swap">
<link rel="stylesheet" href="/assets/site.css">{ld}<script src="/assets/site.js" defer></script></head>
<body><a class="skip" href="#main">Skip to content</a>
<header class="top"><div class="wrap"><a class="brand" href="/"><img src="/assets/logo-mark.png" alt="" width="36" height="36">DFE-Tech<span class="sub">Simulation Showcase</span></a>
<nav aria-label="Main"><a href="/">Cases</a><a class="hide-sm" href="{esc(site['company_url'])}">dfe-tech.com</a><a class="hide-sm" href="{esc(site['contact_url'])}">Contact</a><span id="auth-slot"></span></nav></div></header>
{body}
<footer><div class="wrap"><div><strong>DFE-TECH</strong> &middot; Dyna Forming Engineering &amp; Technology<br>Simulation results shown here run in your browser; 3D scenes are reduced for the web.</div>
<div class="foot-links"><a href="{esc(site['company_url'])}">dfe-tech.com</a><a href="{esc(site['contact_url'])}">Contact us</a><a href="/login/">Customer sign-in</a></div>
<div>&copy; {time.strftime('%Y')} DFE-TECH</div></div></footer></body></html>
"""

def kpis_html(kpis, notes=True):
    return '<div class="kpis">' + "".join(
        f'<div class="kpi"><b>{esc(k["value"])}</b><span>{esc(k["label"])}</span>' + (f'<small>{esc(k.get("note",""))}</small>' if notes and k.get("note") else "") + "</div>"
        for k in kpis[:3]) + "</div>"

def chips_html(chips): return '<div class="chips">' + "".join(f'<span class="chip">{esc(x)}</span>' for x in chips) + "</div>"

def is_public(c):
    """access is REQUIRED (review F3): ["public"] or a list of groups; mixing "public" with groups is refused."""
    acc = c.get("access")
    if not isinstance(acc, list) or not acc:
        raise SystemExit(f"case {c.get('slug')!r}: 'access' is required ([\"public\"] or a list of groups)")
    if "public" in acc and len(acc) > 1:
        raise SystemExit(f"case {c['slug']!r}: do not mix 'public' with groups {acc}")
    for g in acc:
        if g != "public" and not re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,40}", g):
            raise SystemExit(f"case {c['slug']!r}: bad group name {g!r}")
    return acc == ["public"]

# ------------------------------------------------------------------ build
def build(cfg_path: Path, out: Path) -> dict:
    cfg = json.loads(cfg_path.read_text(encoding="utf-8"))
    site = cfg["site"]; base = site["base_url"].rstrip("/")
    if out.exists() and any(out.iterdir()):
        raise SystemExit(f"{out} is not empty; build into a new folder")
    for c in cfg["cases"]:                 # check every case's access rule before writing anything
        is_public(c)
    pub = out / "public"; (pub / "assets").mkdir(parents=True)
    shutil.copytree(SRC / "functions", out / "functions")
    shutil.copy(SRC / "schema.sql", out / "schema.sql")
    for f in ["site.js", "logo-mark.png", "favicon.png"]:
        shutil.copy(SRC / "assets" / f, pub / "assets" / f)
    shutil.copy(SRC / "assets" / "favicon.ico", pub / "favicon.ico")
    (pub / "assets" / "site.css").write_text(CSS.strip() + "\n", encoding="utf-8")
    from PIL import Image
    report, catalog, cards_static, public_cases = {}, [], [], []
    for c in cfg["cases"]:
        slug = c["slug"]
        if not re.fullmatch(r"[a-z0-9][a-z0-9-]{2,80}", slug):
            raise SystemExit(f"bad slug {slug!r}")
        pubc = is_public(c)
        groups = [g for g in c["access"] if g != "public"]
        filt = c.get("filters") or c["chips"][:2]
        src = (HERE / c["export_dir"]).resolve()
        cdir = (pub / "cases" / slug) if pubc else (out / "private" / slug)   # private cases go to R2, never to public/
        report[slug] = process_report(src, cdir / "report", c["title"], c.get("redact"))
        im = Image.open(src / "media" / c["hero"]).convert("RGB"); im.thumbnail((1600, 900)); im.save(cdir / "hero.jpg", quality=84, optimize=True)
        url = f"{base}/cases/{slug}/"
        ld = [{"@context": "https://schema.org", "@type": "TechArticle", "headline": c["title"], "description": c["summary"],
               "image": url + "hero.jpg", "url": url, "about": c["chips"],
               "author": {"@type": "Organization", "name": "DFE-TECH", "url": site["company_url"]},
               "publisher": {"@type": "Organization", "name": "DFE-TECH", "logo": {"@type": "ImageObject", "url": base + "/assets/logo-mark.png"}}}] if pubc else None
        body = f"""<main id="main"><section class="band"><div class="wrap case-head">
<div class="crumb"><a href="/">Cases</a> / {esc(c['title'])}</div><h1>{esc(c['title'])}</h1>{chips_html(c['chips'])}
<p class="lead">{esc(c['summary'])}</p>{kpis_html(c['kpis'])}
<div class="actions"><a class="btn primary" href="report/" target="_blank" rel="noopener">Open the full report in a new tab</a>
<a class="btn ghost" href="{esc(site['contact_url'])}">{esc(site['contact_text'])}</a></div></div></section>
<section class="report" aria-labelledby="rep-h"><h2 id="rep-h">Interactive report</h2>
<p class="hint">3D view: click the picture to start it, then drag to rotate, scroll to zoom, right-drag to pan.</p>
<div class="frame"><iframe src="report/" title="{esc(c['title'])}: interactive report"></iframe></div></section></main>"""
        (cdir / "index.html").write_text(page(site, f"{c['title']} | DFE-TECH", body, desc=c["summary"][:158],
                                              canonical=url if pubc else "", og_image=url + "hero.jpg" if pubc else "",
                                              jsonld=ld, noindex=not pubc), encoding="utf-8")
        card = {"slug": slug, "title": c["title"], "chips": c["chips"], "kpis": [{"value": k["value"], "label": k["label"]} for k in c["kpis"][:3]], "filters": filt}
        catalog.append({"slug": slug, "public": pubc, "groups": groups, "users": [u.lower() for u in c.get("users", [])], "card": card})
        if pubc:
            public_cases.append(c)
            cards_static.append(f"""<a class="card" href="/cases/{slug}/" data-tags="{esc('|'.join(filt))}"><div class="card-media"><img src="/cases/{slug}/hero.jpg" alt="{esc(c['title'])}" width="1600" height="900" loading="lazy"><span class="badge">Public case</span></div>
<div class="body"><h2>{esc(c['title'])}</h2>{chips_html(c['chips'])}{kpis_html(c['kpis'], notes=False)}</div></a>""")
    points = "".join(f"<li>{esc(p)}</li>" for p in site.get("hero_points", []))
    body = f"""<main id="main"><section class="band"><div class="wrap hero"><h1>{esc(site['title'])}</h1><p>{esc(site['tagline'])}</p><ul class="points">{points}</ul></div></section>
<div class="wrap"><div class="toolbar" id="filters" role="group" aria-label="Filter cases" hidden></div><p id="filter-status" class="sr" aria-live="polite"></p>
<section class="grid" id="grid" aria-label="Cases">{''.join(cards_static)}</section></div></main>"""
    org = {"@context": "https://schema.org", "@type": "Organization", "name": "DFE-TECH", "legalName": "Dyna Forming Engineering & Technology",
           "url": site["company_url"], "logo": base + "/assets/logo-mark.png", "sameAs": [site["company_url"]]}
    web = {"@context": "https://schema.org", "@type": "CollectionPage", "name": site["title"], "url": base + "/", "description": site["tagline"],
           "hasPart": [{"@type": "TechArticle", "headline": c["title"], "url": f"{base}/cases/{c['slug']}/"} for c in public_cases]}
    first = f"{base}/cases/{public_cases[0]['slug']}/hero.jpg" if public_cases else ""
    (pub / "index.html").write_text(page(site, site["title"], body, canonical=base + "/", og_image=first, jsonld=[org, web]), encoding="utf-8")
    login = """<main id="main" class="band"><div class="login-page"><form class="login-card" id="login-form" novalidate>
<h1>Customer sign-in</h1><p>Sign in to see the simulation reports shared with your company. Accounts are created by DFE-TECH.</p>
<label class="field"><span>Username or email</span><input name="login" type="text" autocomplete="username" autocapitalize="none" spellcheck="false" required></label>
<label class="field"><span>Password</span><input name="password" type="password" autocomplete="current-password" required></label>
<button type="submit">Sign in</button><p id="login-msg" role="status" aria-live="polite"></p>
<p class="foot-note">No account? <a href="CONTACT">Contact DFE-TECH</a>.</p></form></div></main>""".replace("CONTACT", esc(site["contact_url"]))
    (pub / "login").mkdir()
    (pub / "login" / "index.html").write_text(page(site, "Customer sign-in | DFE-TECH", login, noindex=True), encoding="utf-8")
    admin = """<main id="main"><section class="band"><div class="wrap case-head"><h1>Accounts</h1>
<p class="lead">Create accounts, choose which groups they belong to, reset passwords and remove access. Group <code>*</code> sees every case, <code>admin</code> can use this page, other groups match the <code>access</code> list of each case.</p></div></section>
<div class="wrap admin" id="admin-root"><label class="field self-pw"><span>Your own password (asked for every change, kept only in this page)</span><input id="admin-self-pw" type="password" autocomplete="current-password"></label><p id="admin-msg" role="status" aria-live="polite"></p><div id="admin-pw" class="pw-box" hidden></div>
<h2>New account</h2><form id="create-form" class="create-form">
<label class="field"><span>Username or email</span><input name="login" required autocapitalize="none" spellcheck="false"></label>
<label class="field"><span>Name</span><input name="name"></label><label class="field"><span>Company</span><input name="org"></label>
<label class="field"><span>Groups (comma separated)</span><input name="groups" list="group-list" placeholder="sales"></label>
<button type="submit">Create and show password</button></form><datalist id="group-list"></datalist>
<h2>Accounts</h2><div class="table-wrap"><table class="users"><thead><tr><th>Login</th><th>Groups</th><th>Status</th><th>Last sign-in</th><th>Actions</th></tr></thead><tbody id="users-body"></tbody></table></div>
<h2>Recent changes</h2><ul id="log-body" class="log"></ul></div></main>"""
    # the admin page is NOT a static file (Pages serves static files when the guard does not run): the middleware
    # returns it from this module, and only to group "admin"
    (out / "functions" / "_lib" / "admin_page.js").write_text("// generated by build_showcase.py\nexport const ADMIN_HTML = " +
        json.dumps(page(site, "Accounts | DFE-TECH", admin, noindex=True)) + ";\n", encoding="utf-8")
    (pub / "404.html").write_text(page(site, "Page not found | DFE-TECH", '<main id="main" class="band"><div class="wrap hero"><h1>Page not found</h1><p>The page does not exist, or your account does not have access to it. <a class="on-dark" href="/">Back to the cases</a></p></div></main>', noindex=True), encoding="utf-8")
    urls = [base + "/"] + [f"{base}/cases/{c['slug']}/" for c in public_cases]
    (pub / "sitemap.xml").write_text('<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n' + "".join(f"  <url><loc>{u}</loc></url>\n" for u in urls) + "</urlset>\n", encoding="utf-8")
    (pub / "robots.txt").write_text(f"User-agent: *\nAllow: /\nDisallow: /login/\nDisallow: /api/\nDisallow: /admin/\nSitemap: {base}/sitemap.xml\n", encoding="utf-8")
    (pub / "llms.txt").write_text(f"# {site['title']}\n\n> {site['tagline']} Published by DFE-TECH ({site['company_url']}).\n\n## Public cases\n\n" +
                                  "".join(f"- [{c['title']}]({base}/cases/{c['slug']}/): {c['summary']}\n" for c in public_cases), encoding="utf-8")
    (pub / "_headers").write_text("/*\n  X-Content-Type-Options: nosniff\n  Referrer-Policy: strict-origin-when-cross-origin\n  X-Frame-Options: SAMEORIGIN\n"
                                  "  Permissions-Policy: camera=(), microphone=(), geolocation=()\n  Strict-Transport-Security: max-age=31536000\n"
                                  "/login/*\n  Cache-Control: no-store\n" + "".join(f"{p}\n  Content-Security-Policy: {CSP_PAGE}\n" for p in ["/", "/login/", "/404.html", "/cases/:slug/", "/admin/"]), encoding="utf-8")
    (pub / "_routes.json").write_text(json.dumps({"version": 1, "include": ["/cases/*", "/api/*", "/admin/*", "/admin"],
                                                   "exclude": [f"/cases/{c['slug']}/*" for c in public_cases]}, indent=1), encoding="utf-8")
    (out / "functions" / "_lib" / "catalog.js").write_text("// generated by build_showcase.py - do not edit\nexport const CATALOG = " +
                                                          json.dumps({"cases": catalog}, ensure_ascii=False, indent=1) + ";\n", encoding="utf-8")
    (out / "wrangler.toml").write_text(f'''name = "{site.get("project", "dfe-showcase")}"
pages_build_output_dir = "public"
compatibility_date = "2026-11-01"

[[d1_databases]]
binding = "DB"
database_name = "{site.get("d1_name", "dfe-showcase")}"
database_id = "{site.get("d1_id", "00000000-0000-0000-0000-000000000000")}"

[vars]
PBKDF2_ITER = "{int(site.get("pbkdf2_iter", 100000))}"
''' + (f'ADMIN_HOST = "{site["admin_host"]}"\n' if site.get("admin_host") else "") + f'''

''' + (f'''
[[r2_buckets]]
binding = "PRIVATE"
bucket_name = "{site.get("r2_bucket", "dfe-showcase-private")}"
''' if any(not x["public"] for x in catalog) else "# no private cases yet: R2 binding PRIVATE added automatically when one exists\n"), encoding="utf-8")
    (out / "README_DEPLOY.txt").write_text(DEPLOY.format(project=site.get("project", "dfe-showcase"), d1=site.get("d1_name", "dfe-showcase")), encoding="utf-8")
    return {"report": report, "public": [c["slug"] for c in public_cases], "private": [x["slug"] for x in catalog if not x["public"]]}

DEPLOY = """Deploy (from this folder, with wrangler 4 and Dat's Cloudflare login or CLOUDFLARE_API_TOKEN):
 1. once:  npx wrangler d1 create {d1}            -> put the database_id into cases.json site.d1_id and rebuild
           npx wrangler r2 bucket create dfe-showcase-private      (PRIVATE binding; private cases live only here)
           npx wrangler d1 execute {d1} --remote --file schema.sql
           npx wrangler pages project create {project} --production-branch main
           npx wrangler pages secret put SESSION_SECRET --project-name {project}   (64 random characters)
 2. each:  python3 ../r2_sync.py --remote .       (uploads private/<slug>/** to R2)
           npx wrangler pages deploy public --project-name {project} --branch main
 3. access: python3 ../manage_users.py --remote --dir . sync-cases      (private case -> groups rules into D1; after EVERY deploy)
 4. users:  python3 ../manage_users.py --remote --dir . add-user ... (see README_showcase.md)
Local test: npx wrangler d1 execute {d1} --local --file schema.sql ; echo SESSION_SECRET=... > .dev.vars ; npx wrangler pages dev public
"""

def validate(out: Path) -> dict:
    pub = out / "public"
    files = [p for p in pub.rglob("*") if p.is_file()]
    res = {"files": len(files), "bytes": sum(p.stat().st_size for p in files),
           "too_big": [(str(p.relative_to(pub)), p.stat().st_size) for p in files if p.stat().st_size > SAFE_FILE],
           "too_many_files": len(files) > MAX_FILES, "private_hits": [], "broken_links": [], "inline_scene_left": []}
    texts = [p for p in pub.rglob("*.html") if "/report/" not in str(p.relative_to(pub)).replace("\\", "/") or p.name == "index.html"]
    texts = [p for p in texts if not re.search(r"report/(?!index\.html$)", str(p.relative_to(pub)).replace("\\", "/"))]
    texts += [pub / "llms.txt", pub / "sitemap.xml", out / "functions" / "_lib" / "catalog.js"]
    priv = out / "private"
    if priv.exists():
        texts += [p for p in priv.glob("*/index.html")] + [p for p in priv.glob("*/report/index.html")]
        pfiles = [p for p in priv.rglob("*") if p.is_file()]
        res["private_files"] = len(pfiles)
        res["too_big"] += [(str(p.relative_to(out)), p.stat().st_size) for p in pfiles if p.stat().st_size > 300 * 1024 * 1024]
    for p in texts:
        t = p.read_text(encoding="utf-8", errors="replace")
        for pat in PRIVATE:
            for m in re.finditer(pat, t, re.I):
                res["private_hits"].append((str(p.relative_to(out)), pat, t[max(0, m.start()-50):m.end()+50].replace("\n", " ")))
        if re.search(r'<ansys-nexus-viewer[^>]*\bsrc="data:', t):
            res["inline_scene_left"].append(str(p.relative_to(out)))
        if p.suffix == ".html":
            for ref in re.findall(r'(?:src|href)\s*=\s*["\']([^"\'#?]+)', t):
                if re.match(r"^(https?:|mailto:|data:|javascript:|//|\{|\$)", ref) or "{{" in ref or "+" in ref:
                    continue
                if ref.startswith("/api/") or ref in ("/login/",):
                    continue
                tgt = (pub / ref.lstrip("/")) if ref.startswith("/") else (p.parent / ref)
                if tgt.is_dir(): tgt = tgt / "index.html"
                if not tgt.exists():
                    res["broken_links"].append((str(p.relative_to(out)), ref))
    # private cases must not leak into public files
    cat = json.loads((out / "functions" / "_lib" / "catalog.js").read_text(encoding="utf-8").split("=", 1)[1].rstrip().rstrip(";"))
    for c in cat["cases"]:
        if not c["public"] and (pub / "cases" / c["slug"]).exists():
            res["private_hits"].append(("public/cases", "private case stored as static file", c["slug"]))
        if not c["public"]:
            for f in ["index.html", "sitemap.xml", "llms.txt"]:
                if c["slug"] in (pub / f).read_text(encoding="utf-8") or c["card"]["title"] in (pub / f).read_text(encoding="utf-8"):
                    res["private_hits"].append((f, "private case listed", c["slug"]))
    res["ok"] = not (res["too_big"] or res["too_many_files"] or res["private_hits"] or res["broken_links"] or res["inline_scene_left"])
    return res

if __name__ == "__main__":
    a = sys.argv
    cfg = HERE / (a[a.index("--config") + 1] if "--config" in a else "cases.json")
    out = HERE / (a[a.index("--out") + 1] if "--out" in a else time.strftime("build_%Y%m%d_%H%M%S"))
    rep = build(cfg, out)
    v = validate(out)
    v["broken_links"] = v["broken_links"][:40]; v["private_hits"] = v["private_hits"][:40]
    result = json.dumps({"out": out.name, "build": rep, "validate": v}, indent=1, ensure_ascii=False)
    (out / "validate.json").write_text(result, encoding="utf-8")   # deploy.sh refuses a build without validate.ok
    (HERE / "build_last.json").write_text(result, encoding="utf-8")
    print(result)
    sys.exit(0 if v["ok"] else 2)
