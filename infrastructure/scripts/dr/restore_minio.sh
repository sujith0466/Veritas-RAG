#!/usr/bin/env bash
set -euo pipefail

# Veritas-RAG MinIO / Object Storage Disaster Recovery Script
# Mirrors backup bucket back into the target MinIO bucket.

MINIO_ENDPOINT="${MINIO_ENDPOINT:-http://localhost:9000}"
MINIO_USER="${MINIO_ROOT_USER:?MINIO_ROOT_USER is required}"
MINIO_PASSWORD="${MINIO_ROOT_PASSWORD:?MINIO_ROOT_PASSWORD is required}"
TARGET_BUCKET="${MINIO_BUCKET_NAME:-raguard-docs}"
BACKUP_SOURCE="${BACKUP_SOURCE:?BACKUP_SOURCE (e.g. s3/veritas-rag-backups/minio or local path) is required}"
ENVIRONMENT="${ENVIRONMENT:-development}"
CONFIRM_FLAG="${1:-}"

if [[ "$ENVIRONMENT" == "production" ]] && [[ "$CONFIRM_FLAG" != "--confirm" ]]; then
    echo "[!] CAUTION: ENVIRONMENT is set to 'production'. Pass '--confirm' to restore." >&2
    exit 1
fi

echo "[*] Configuring mc alias for target MinIO at $MINIO_ENDPOINT..."
mc alias set target-minio "$MINIO_ENDPOINT" "$MINIO_USER" "$MINIO_PASSWORD"
mc mb --ignore-existing "target-minio/${TARGET_BUCKET}"

echo "[*] Mirroring objects from $BACKUP_SOURCE to target-minio/${TARGET_BUCKET}..."
mc mirror --overwrite "$BACKUP_SOURCE" "target-minio/${TARGET_BUCKET}"

echo "[+] MinIO restoration completed successfully."
