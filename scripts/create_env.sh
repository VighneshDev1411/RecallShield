#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
if [ -f .env ]; then
  echo ".env already exists; leaving it unchanged"
  exit 0
fi
generate() { openssl rand -hex 12 2>/dev/null || python3 -c "import secrets;print(secrets.token_hex(12))"; }
postgres_password="$(generate)"
sed -e "s/change-me-local-only/${postgres_password}/g" \
    -e "s/^DEMO_USER_PASSWORD=.*/DEMO_USER_PASSWORD=$(generate)/" \
    -e "s/^DEMO_SECOND_USER_PASSWORD=.*/DEMO_SECOND_USER_PASSWORD=$(generate)/" \
    .env.example > .env
chmod 600 .env
echo "Created .env with random local-only credentials. Demo sign-in: see DEMO_USER_EMAIL and DEMO_USER_PASSWORD in .env"
