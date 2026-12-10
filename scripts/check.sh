#!/bin/sh
# Repository checks, run before every commit: sh scripts/check.sh
#   1. Python files compile
#   2. shell scripts parse (sh -n), plus shellcheck when installed
#   3. compose.yaml is valid (rendered with .env.example in a temporary copy)
#   4. no secret in the working tree or in the git history (gitleaks)
#   5. no personal identifier in tracked files (tailnet names, Tailscale IPs, e-mails)
set -u
cd "$(dirname "$0")/.." || exit 1
fail=0
ok()  { echo "ok   $1"; }
ko()  { echo "FAIL $1"; fail=1; }
skip(){ echo "skip $1"; }

# 1. Python
py=""
for c in python3 python; do   # skip stubs that exist but do not run (e.g. Windows Store alias)
  command -v "$c" >/dev/null && "$c" -c "" 2>/dev/null && { py=$c; break; }
done
[ -n "$py" ] || { ko "python interpreter not found"; py=false; }
for f in $(git ls-files '*.py'); do
  "$py" -c "import ast,sys; ast.parse(open(sys.argv[1],encoding='utf-8').read(),sys.argv[1])" "$f" \
    && ok "python  $f" || ko "python  $f"
done

# 2. Shell
for f in $(git ls-files '*.sh'); do
  sh -n "$f" && ok "sh -n   $f" || ko "sh -n   $f"
done
if command -v shellcheck >/dev/null; then
  shellcheck -S warning $(git ls-files '*.sh') && ok "shellcheck" || ko "shellcheck"
else
  skip "shellcheck (not installed)"
fi

# 3. Compose
if command -v docker >/dev/null; then
  tmp=$(mktemp -d)
  cp -r camera "$tmp/" && cp camera/.env.example "$tmp/camera/.env"
  (cd "$tmp/camera" && docker compose config -q) && ok "compose config" || ko "compose config"
  rm -rf "$tmp"
else
  skip "compose config (docker not installed)"
fi

# 4. Secrets
if command -v gitleaks >/dev/null; then
  gitleaks git --no-banner --redact -l warn . && ok "gitleaks (history)" || ko "gitleaks (history)"
  gitleaks dir --no-banner --redact -l warn . && ok "gitleaks (tree)"    || ko "gitleaks (tree)"
else
  skip "gitleaks (not installed)"
fi

# 5. Personal identifiers: real tailnet names (tailXXXX.ts.net), Tailscale IPs (100.64/10),
#    e-mail addresses other than GitHub noreply.
hits=$(git grep -n -I -E 'tail[0-9a-f]{4,}\.ts\.net|(^|[^0-9.])100\.(6[4-9]|[7-9][0-9]|1[01][0-9]|12[0-7])\.[0-9]{1,3}\.[0-9]{1,3}|[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[a-z]{2,}' -- . ':!scripts/check.sh' \
  | grep -v 'users.noreply.github.com')
if [ -n "$hits" ]; then echo "$hits"; ko "personal identifiers"; else ok "personal identifiers"; fi

[ "$fail" -eq 0 ] && echo "all checks passed" || echo "checks FAILED"
exit "$fail"
