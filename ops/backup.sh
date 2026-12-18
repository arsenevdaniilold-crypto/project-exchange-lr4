#!/bin/sh
# PostgreSQL 16 client. Provide PGHOST, PGDATABASE, PGUSER and PGPASSFILE externally.
set -eu
umask 077
: "${PGHOST:?}" "${PGDATABASE:?}" "${PGUSER:?}" "${PGPASSFILE:?}" "${BACKUP_DIR:?}"
test -r "$PGPASSFILE"
test -d "$BACKUP_DIR"
test -w "$BACKUP_DIR"
cd "$BACKUP_DIR"
name="lr4-$(date -u +%Y%m%dT%H%M%SZ)"
mkdir "$name.partial"
cd "$name.partial"
pg_dump --no-password --format=custom --file=database.dump
pg_restore --list database.dump >objects.txt
test -s objects.txt
sha256sum database.dump >SHA256SUMS
sha256sum -c SHA256SUMS
cd ..
mv -T -n "$name.partial" "$name"
test ! -d "$name.partial"
printf 'Backup complete: %s/%s\n' "$BACKUP_DIR" "$name"
