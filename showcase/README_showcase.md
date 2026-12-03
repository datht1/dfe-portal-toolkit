# DFE-TECH Simulation Showcase (public site with customer login)

Cloudflare Pages project: static public cases + Pages Functions login + D1 (users, access rules) + R2 (private cases).
Anonymous visitors see public cases only. Signed-in customers also see the private cases shared with their group.

## Files
- build_showcase.py  - builder (v1 kept as build_showcase_v1.py). Writes build_<date>_<time>\ (never overwrites):
  public\ (static site), private\<slug>\ (private cases -> R2 only), functions\ (guard + API + generated catalog.js),
  schema.sql, wrangler.toml, README_DEPLOY.txt. Validation fails the build on: file > 24.5 MiB, > 20,000 files,
  private markers, private case found in public files, inline 3D scenes, broken links.
- cases.json - site settings + cases. Each case needs "access": ["public"] or a list of groups (required; no mixing).
  site.pbkdf2_iter (default 100000; use 50000 on the Workers FREE plan), site.d1_id after `wrangler d1 create`.
- cases_test.json - adds a fake private case "test-private-case" (group testco) for LOCAL tests only.
- src\functions\ - _middleware.js (guard, path canonicalisation, R2 streaming with Range), _lib\auth.js,
  api\login.js (PBKDF2, atomic lockout 5/email 30/IP per 15 min), logout.js, me.js, cards.js. src\assets\site.js.
- manage_users.py - accounts (passwords never printed): add-user, set-password (prompt | --generate FILE),
  set-groups, disable/enable, revoke, list, delete, sync-cases (access rules -> D1), list-cases. --local | --remote.
- r2_sync.py - upload private\<slug>\** to the R2 bucket.  run_preview.py / serve_preview.py - local static preview on WS02.
- work\SECURITY_REVIEW.md, work\SECURITY_REVIEW_2.md - independent reviews (all medium/low findings fixed; F11 closed on the live site).
- test_auth.py (80) + test_admin.py (50): local test suites (wrangler pages dev).

## Accounts and roles (live since 03-Dec)
- Login by username or email. Accounts: dfe_sales (group sales), dfe_techs (*), dfe_admin (*,admin).
  First passwords: showcase\secrets\password_<login>.txt (generated; send them, then delete the files).
- Admin page https://dfe-tech.co.uk/admin/ (group admin only): create, change groups, disable/enable, reset password, delete;
  your own password is asked for every change; one-time passwords are shown once; audit list at the bottom.
  Guards: no self-delete, at least one active admin (atomic), sessions end on group/status/password change and on delete.
- A case is visible to dfe_sales when its "access" list contains "sales", e.g. "access": ["sales", "panasonic"].
- Admin accounts get generated passwords only (manage_users.py refuses typed ones).
- EXTRA LAYER: Cloudflare Access (Zero Trust Free, team dfe-tech.cloudflareaccess.com) app "DFE showcase admin" on /admin and
  /api/admin for dfe-tech.co.uk, dfe-showcase.pages.dev and *.dfe-showcase.pages.dev: email one-time PIN, allow-list
  dat.hoang@dfe-tech.com, 8 h. To add another admin person: Zero Trust > Access > Applications > DFE showcase admin > policy
  "DFE admins (email allow-list)" > add the email. The site serves admin only on ADMIN_HOST (dfe-tech.co.uk, cases.json site.admin_host)
  and only at the exact path /admin/.

## Groups
User groups (D1) vs case groups (cases.json -> D1 case_access via sync-cases). Group "*" = every case (DFE staff).
Example: Panasonic case "access": ["panasonic"]; their users: --groups panasonic.

## Deploy (needs Dat: Cloudflare login / API token, domain, go-ahead) - see build_<...>\README_DEPLOY.txt
1. once: wrangler d1 create, r2 bucket create, d1 execute --remote --file schema.sql, pages project create,
   pages secret put SESSION_SECRET (64 random chars). Optional: Cloudflare rate-limiting rule on /api/login.
2. every release: build -> r2_sync.py --remote -> wrangler pages deploy public -> manage_users.py --remote sync-cases.
3. After deploy: ~20 test logins (CPU limit on the free plan); delete old deployments after big changes.

## Local test (device VM)
wrangler 4 in ~/cftool; copy a build to ~/tN; .dev.vars SESSION_SECRET; d1 execute --local --file schema.sql;
manage_users.py --local ...; r2_sync.py --local; wrangler pages dev public --port 8788; test_auth.py (80 checks, in ~/t3).

## What works / not
3D viewer, report tabs/tables/charts/video (static ADR export), login, per-group private cases, filters.
Not: ADR server features (search across the database, live data).
