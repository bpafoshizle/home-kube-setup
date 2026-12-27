#!/usr/bin/env bash
# Deploy MetalLB (Layer 2 load balancer).
# Note: ingress-nginx (#92) and cert-manager (#91) were retired on 2026-12-26
# in favor of the Tailscale Kubernetes Operator Managed Ingress.
set -euo pipefail
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
bash "$SCRIPT_DIR/../kube/metallb-nginx-certmanager/00-install-metallb.sh"