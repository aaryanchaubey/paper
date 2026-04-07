#!/usr/bin/env bash
# =============================================================================
# PostgreSQL backup script — run from host or as a cron job inside Docker.
#
# Uses pg_dump custom format (-Fc) for faster, smaller, parallelisable backups.
#
# Usage:
#   # Full dump (custom format, compressed)
#   ./docker/backup.sh
#
#   # Restore from a dump
#   ./docker/backup.sh restore backups/algo_trading_20240315_143000.dump
#
# Cron example (daily at 02:00, keep 30 days):
#   0 2 * * * /app/docker/backup.sh >> /var/log/algo_backup.log 2>&1
# =============================================================================

set -euo pipefail

# ---------------------------------------------------------------------------
# Configuration (override via environment or .env)
# ---------------------------------------------------------------------------
DB_HOST="${DB_HOST:-localhost}"
DB_PORT="${DB_PORT:-5432}"
DB_USER="${DB_USER:-postgres}"
DB_PASS="${DB_PASS:-changeme}"
DB_NAME="${DB_NAME:-algo_trading}"

BACKUP_DIR="${BACKUP_DIR:-./backups}"
RETENTION_DAYS="${BACKUP_RETENTION_DAYS:-30}"

TIMESTAMP=$(date +"%Y%m%d_%H%M%S")
BACKUP_FILE="${BACKUP_DIR}/${DB_NAME}_${TIMESTAMP}.dump"

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
log() { echo "[$(date '+%H:%M:%S')] $*"; }
die() { echo "ERROR: $*" >&2; exit 1; }

# ---------------------------------------------------------------------------
# Commands
# ---------------------------------------------------------------------------
backup() {
    mkdir -p "${BACKUP_DIR}"

    log "Starting backup → ${BACKUP_FILE}"

    PGPASSWORD="${DB_PASS}" pg_dump \
        -h "${DB_HOST}" \
        -p "${DB_PORT}" \
        -U "${DB_USER}" \
        -d "${DB_NAME}" \
        --format=custom \
        --compress=9 \
        --no-owner \
        --no-acl \
        > "${BACKUP_FILE}"

    local size
    size=$(du -sh "${BACKUP_FILE}" | cut -f1)
    log "Backup complete: ${BACKUP_FILE} (${size})"

    # Prune old backups
    log "Pruning backups older than ${RETENTION_DAYS} days..."
    find "${BACKUP_DIR}" -name "${DB_NAME}_*.dump" -mtime "+${RETENTION_DAYS}" -delete
    log "Retention cleanup done."
}

restore() {
    local file="${1:-}"
    [[ -z "${file}" ]] && die "Usage: $0 restore <backup_file.dump>"
    [[ -f "${file}" ]] || die "File not found: ${file}"

    log "Restoring ${file} → ${DB_NAME} on ${DB_HOST}:${DB_PORT}"
    read -r -p "This will OVERWRITE the database. Continue? [y/N] " confirm
    [[ "${confirm}" =~ ^[Yy]$ ]] || { log "Aborted."; exit 0; }

    PGPASSWORD="${DB_PASS}" pg_restore \
        -h "${DB_HOST}" \
        -p "${DB_PORT}" \
        -U "${DB_USER}" \
        -d "${DB_NAME}" \
        --clean \
        --if-exists \
        --no-owner \
        --no-acl \
        --jobs=4 \
        "${file}"

    log "Restore complete."
}

# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------
case "${1:-backup}" in
    backup)  backup ;;
    restore) restore "${2:-}" ;;
    *)       die "Unknown command: ${1}. Use: backup | restore <file>" ;;
esac
