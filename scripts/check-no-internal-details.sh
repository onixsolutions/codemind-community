#!/usr/bin/env bash
# Fails if the tracked tree contains things that belong in private ops notes:
# server addresses, server filesystem paths, shell logins, personal mailboxes, secrets.
set -euo pipefail

fail=0

check() {
  local label="$1" pattern="$2" allow="${3:-^$}"
  local hits
  hits=$(git grep -nIE "$pattern" -- . ':!scripts/check-no-internal-details.sh' | grep -vE "$allow" || true)
  if [ -n "$hits" ]; then
    echo "::error::$label"
    echo "$hits"
    fail=1
  fi
}

check "IP address literal" '\b([0-9]{1,3}\.){3}[0-9]{1,3}\b' '127\.0\.0\.1|0\.0\.0\.0|19\.8\.0\.0|192\.0\.2\.[0-9]+'
check "Server filesystem path" '/var/www|/opt/codemind|/etc/nginx|/etc/systemd'
check "Shell login" '\b(root|ubuntu|admin)@[A-Za-z0-9.-]+'
check "Personal mailbox" '@(hotmail|gmail|outlook|yahoo)\.'
check "Secret-looking literal" '(sk-ant-[A-Za-z0-9_-]{8,}|pypi-[A-Za-z0-9_-]{20,}|dev-secret|BEGIN [A-Z ]*PRIVATE KEY)'

if [ "$fail" -ne 0 ]; then
  echo "Internal details found. Remove them before pushing to the public repo."
  exit 1
fi
echo "OK: no internal details found."
