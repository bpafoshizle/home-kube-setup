#!/usr/bin/env bash
# Deploy Headlamp Kubernetes web UI (replaces archived kubernetes-dashboard)
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

helm repo add headlamp https://kubernetes-sigs.github.io/headlamp/ 2>/dev/null || true
helm repo update headlamp

helm upgrade --install headlamp headlamp/headlamp \
    --namespace headlamp \
    --create-namespace \
    --values "${SCRIPT_DIR}/values.yaml" \
    --wait

kubectl apply -f "${SCRIPT_DIR}/headlamp-admin-rbac.yaml"
kubectl apply -f "${SCRIPT_DIR}/headlamp-ingress.yaml"

echo ""
echo "=== Headlamp deployed ==="
echo "  Tailnet URL: https://homelab-headlamp.tail55ae3f.ts.net"
echo "  Get login token: kubectl -n headlamp create token headlamp-admin"
