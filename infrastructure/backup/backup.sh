#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/../.."
umask 077
backup_dir=${BACKUP_DIR:-backups}
mkdir -p "$backup_dir"
target="$backup_dir/transit-$(date -u +%Y%m%dT%H%M%SZ)-$$.dump"
if [[ -n ${BACKUP_GPG_RECIPIENT:-} ]]; then
    target+=.gpg
fi
trap 'rm -f "$target.partial"' EXIT
dump() { docker compose exec -T postgres pg_dump -U postgres -d transit -Fc; }
if [[ -n ${BACKUP_GPG_RECIPIENT:-} ]]; then
    dump | gpg --batch --encrypt --recipient "$BACKUP_GPG_RECIPIENT" --output "$target.partial"
else
    dump > "$target.partial"
fi
mv "$target.partial" "$target"
echo "$target"
