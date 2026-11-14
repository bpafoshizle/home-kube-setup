#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

helm repo add metallb https://metallb.github.io/metallb 2>/dev/null || true
helm repo update metallb

# Install or upgrade MetalLB to kube-system namespace
helm upgrade --install metallb metallb/metallb \
    --namespace kube-system \
    -f "${SCRIPT_DIR}/00-metallb-values.yml" \
    --wait

# Create/update custom resource objects for IP address pool and L2 advertisement
# https://blog.differentpla.net/blog/2023/04/03/metallb-crds/
kubectl apply -f "${SCRIPT_DIR}/IPAddressPool.yml"
kubectl apply -f "${SCRIPT_DIR}/L2Advertisement.yml"
