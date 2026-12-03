#!/usr/bin/env bash
# Deploy one build to Cloudflare Pages project dfe-showcase (production branch main).
# Usage: bash deploy.sh build_<date>_<time> [--skip-r2]     Token: secrets/cloudflare_api_token.txt (never printed).
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"; BUILD="$HERE/$1"
[ -f "$BUILD/wrangler.toml" ] || { echo "no build at $BUILD"; exit 1; }
SKIP_R2="no"; [ "${2:-}" = "--skip-r2" ] && SKIP_R2="yes"
python3 -c 'import json,sys; v=json.load(open(sys.argv[1],encoding="utf-8"))["validate"]; sys.exit(0 if v.get("ok") is True else 1)' "$BUILD/validate.json" 2>/dev/null \
  || { echo "REFUSED: $1 has no validate.json with validate.ok=true (rebuild with build_showcase.py and fix the findings)"; exit 3; }
TOKFILE="$HERE/secrets/cloudflare_api_token.txt"
[ -s "$TOKFILE" ] || { echo "missing $TOKFILE"; exit 1; }
export CLOUDFLARE_API_TOKEN="$(tr -d ' \r\n' < "$TOKFILE")"
export CLOUDFLARE_ACCOUNT_ID="1474a790a36d538150f4e2661f4b88bd"
export WRANGLER="${WRANGLER:-$HOME/cftool/node_modules/.bin/wrangler}"
[ -x "$WRANGLER" ] || { mkdir -p "$HOME/cftool" && (cd "$HOME/cftool" && npm init -y >/dev/null && npm install wrangler@4 --no-fund --no-audit >/dev/null); }
cd "$BUILD"
"$WRANGLER" whoami 2>&1 | grep -iE "associated with|account" | grep -v -i token | head -3 || true
# Private cases: device_bash stops at 180 s, so with 2+ private cases upload them first, one per call
# (python3 r2_sync.py --remote <build> --only <slug>), then run this script with --skip-r2.
if [ "$SKIP_R2" = "no" ] && [ -d private ] && [ -n "$(ls -A private 2>/dev/null)" ]; then python3 "$HERE/r2_sync.py" --remote "$BUILD"; fi
"$WRANGLER" pages deploy public --project-name dfe-showcase --branch main --commit-dirty=true 2>&1 | grep -vi "token" | tail -8
python3 "$HERE/manage_users.py" --remote --dir "$BUILD" sync-cases
echo "DEPLOYED $1"
