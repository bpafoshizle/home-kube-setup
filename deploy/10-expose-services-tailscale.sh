#!/bin/bash
# Expose all home-kube services to the Tailscale tailnet.
# Run this AFTER the Tailscale operator is deployed (09-deploy-tailscale.sh).
#
# Services exposed:
#   - headlamp              → https://homelab-headlamp.tail55ae3f.ts.net
#   - media stack           → https://homelab-media.tail55ae3f.ts.net/{transmission,sonarr,radarr,prowlarr}
#   - opencode              → https://opencode-web.tail55ae3f.ts.net
#   - openclaw (personal)   → https://openclaw-personal.tail55ae3f.ts.net
#   - openclaw (citepulse)  → https://openclaw-citepulse.tail55ae3f.ts.net
#   - postgresql            → homelab-postgres:5432
#   - rustdesk hbbs         → rustdesk-hbbs:21115-21118
#   - rustdesk hbbr         → rustdesk-hbbr:21117,21119
#
# Note: OpenClaw services get Tailscale annotations via Helm values
# (values-personal.yaml / values-citepulse.yaml), so they are exposed
# automatically when you run 08-deploy-openclaw.sh. This script handles
# the remaining services.

set -e

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

echo "=== Exposing all services to Tailscale tailnet ==="

# ── Headlamp (Kubernetes Web UI) ──────────────────────────────────────────────
echo ""
echo "--- Headlamp ---"
kubectl apply -f "$SCRIPT_DIR/../kube/headlamp/headlamp-ingress.yaml" \
    2>/dev/null && echo "  ✓ Applied" || echo "  ⚠ Failed to apply (is headlamp namespace created?)"

# ── Media Stack ───────────────────────────────────────────────────────────────
echo ""
echo "--- Media Stack ---"
kubectl apply -f "$SCRIPT_DIR/../kube/media/media-ingress.yaml" \
    2>/dev/null && echo "  ✓ Applied" || echo "  ⚠ Failed to apply (is media namespace created?)"

# ── OpenCode Web ──────────────────────────────────────────────────────────────
echo ""
echo "--- OpenCode ---"
kubectl apply -f "$SCRIPT_DIR/../kube/opencode/opencode-ingress.yaml" \
    2>/dev/null && echo "  ✓ Applied" || echo "  ⚠ Failed to apply (is opencode namespace created?)"

# ── OpenClaw (Personal + CitePulse) ───────────────────────────────────────────
echo ""
echo "--- OpenClaw ---"
kubectl apply -f "$SCRIPT_DIR/../kube/openclaw/ingress-personal.yaml" \
    2>/dev/null && echo "  ✓ Applied" || echo "  ⚠ Failed to apply (is openclaw namespace created?)"
kubectl apply -f "$SCRIPT_DIR/../kube/openclaw/ingress-citepulse.yaml" \
    2>/dev/null && echo "  ✓ Applied" || echo "  ⚠ Failed to apply (is openclaw-citepulse namespace created?)"

# ── PostgreSQL ────────────────────────────────────────────────────────────────
echo ""
echo "--- PostgreSQL ---"
kubectl apply -f "$SCRIPT_DIR/../kube/postgresql/postgresql-service.yaml" \
    2>/dev/null && echo "  ✓ Applied" || echo "  ⚠ Failed to apply"

# ── RustDesk ──────────────────────────────────────────────────────────────────
echo ""
echo "--- RustDesk ---"
kubectl apply -f "$SCRIPT_DIR/../kube/rustdesk-server/expose-rustdesk.yaml" \
    2>/dev/null && echo "  ✓ Applied" || echo "  ⚠ Failed to apply"

# ── Summary ───────────────────────────────────────────────────────────────────
echo ""
echo "=== All services exposed ==="
echo ""
echo "Once the Tailscale operator provisions the devices, access via MagicDNS:"
echo ""
echo "  ┌──────────────────────┬───────────────────────────────────────────┐"
echo "  │ Service              │ Tailnet URL                               │"
echo "  ├──────────────────────┼───────────────────────────────────────────┤"
echo "  │ Headlamp (K8s UI)    │ https://homelab-headlamp.tail55ae3f.ts.net│"
echo "  │ Media Stack          │ https://homelab-media.tail55ae3f.ts.net   │"
echo "  │ OpenCode Web         │ https://opencode-web.tail55ae3f.ts.net    │"
echo "  │ OpenClaw (personal)  │ https://openclaw-personal.tail55ae3f.ts.net  │"
echo "  │ OpenClaw (citepulse) │ https://openclaw-citepulse.tail55ae3f.ts.net │"
echo "  │ PostgreSQL           │ homelab-postgres:5432                     │"
echo "  │ RustDesk (signaling) │ rustdesk-hbbs:21115-21118                │"
echo "  │ RustDesk (relay)     │ rustdesk-hbbr:21117,21119                │"
echo "  └──────────────────────┴───────────────────────────────────────────┘"
echo ""
echo "Note: OpenClaw Tailscale annotations are managed in Helm values files."
echo "      Re-run 08-deploy-openclaw.sh to apply those."
