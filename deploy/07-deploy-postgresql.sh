#!/bin/bash
# Deploy PostgreSQL 17 with pgvector on Synology iSCSI + daily Retain NFS backups.
# Requires: kubectl configured with cluster access, homelab-postgresql LUN initialized,
# and postgresql/postgresql-iscsi-chap Secret created via kube/postgresql/create-iscsi-secret.py.
#
# Required environment variables:
#   POSTGRES_USER     - Database superuser name
#   POSTGRES_PASSWORD - Database superuser password
#   POSTGRES_DB       - Default database name

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
KUBE_DIR="$SCRIPT_DIR/../kube/postgresql"

if [ -z "${POSTGRES_USER:-}" ] || [ -z "${POSTGRES_PASSWORD:-}" ] || [ -z "${POSTGRES_DB:-}" ]; then
    echo "ERROR: Required environment variables not set (POSTGRES_USER, POSTGRES_PASSWORD, POSTGRES_DB)."
    exit 1
fi

echo "=== Deploying PostgreSQL (iSCSI + Backups) ==="
kubectl apply -f "$KUBE_DIR/postgresql-namespace.yaml"
envsubst < "$KUBE_DIR/postgresql-secret.yaml" | kubectl apply -f -
kubectl apply -f "$KUBE_DIR/postgresql-config.yaml"
kubectl apply -f "$KUBE_DIR/postgresql-iscsi-storage.yaml"
kubectl apply -f "$KUBE_DIR/postgresql-backup-storage.yaml"
kubectl apply -f "$KUBE_DIR/postgresql-statefulset.yaml"
kubectl apply -f "$KUBE_DIR/postgresql-service.yaml"
kubectl apply -f "$KUBE_DIR/postgresql-backup-cronjob.yaml"

echo "=== Waiting for postgresql-0 to be ready ==="
kubectl rollout status statefulset/postgresql -n postgresql --timeout=180s
kubectl get pods,pvc,svc,cronjob -n postgresql
