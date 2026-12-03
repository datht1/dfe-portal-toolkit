#!/usr/bin/env bash
# Deploy one build to Cloudflare Pages project dfe-showcase (production branch main).
# Usage: bash deploy.sh build_<date>_<time>     Token: secrets/cloudflare_api_token.txt (never printed).
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"; BUILD="$HERE/$1"
[ -f "$BUILD/wrangler.toml" ] || { echo "no build at $BUILD"; exit 1; }
TOKFILE="$HERE/secrets/cloudflare_api_token.txt"
[ -s "$TOKFILE" ] || { echo "missing $TOKFILE"; exit 1; }
export CLOUDFLARE_API_TOKEN="$(tr -d ' \r\n' < "$TOKFILE")"
export CLOUDFLARE_ACCOUNT_ID="1474a790a36d538150f4e2661f4b88bd"
export WRANGLER="${WRANGLER:-$HOME/cftool/node_modules/.bin/wrangler}"
[ -x "$WRANGLER" ] || { mkdir -p "$HOME/cftool" && (cd "$HOME/cftool" && npm init -y >/dev/null && npm install wrangler@4 --no-fund --no-audit >/dev/null); }
cd "$BUILD"
"$WRANGLER" whoami 2>&1 | grep -iE "associated with|account" | grep -v -i token | head -3 || true
if [ -d private ] && [ -n "$(ls -A private 2>/dev/null)" ]; then python3 "$HERE/r2_sync.py" --remote "$BUILD"; fi
"$WRANGLER" pages deploy public --project-name dfe-showcase --branch main --commit-dirty=true 2>&1 | grep -vi "token" | tail -8
python3 "$HERE/manage_users.py" --remote --dir "$BUILD" sync-cases
echo "DEPLOYED $1"
