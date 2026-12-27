# Media Stack Configuration

This document covers the deployment and configuration of self-hosted media services (Plex, Transmission, Radarr, etc.) using Helm and Ingress controllers.

## Networking Infrastructure

### MetalLB (Load Balancer)
MetalLB provides virtual IPs from a local address pool for services of type `LoadBalancer`.

**Installation**:
```bash
source kube/metallb-nginx-certmanager/00-install-metallb.sh
```

**Configuration**:
Modern MetalLB uses a custom `values.yaml` for IP address pooling. Listener pods run on each node to handle ARP requests for the virtual IPs.

### Tailscale Managed Ingress
Replaces the retired `ingress-nginx` controller (migrated 2026-12-26, `#92`). Routes external HTTPS traffic to the media stack over the Tailscale tailnet with automatic Let's Encrypt certificates.

**Installation**:
```bash
kubectl apply -f kube/media/media-ingress.yaml
```

**Endpoints**:
- `https://homelab-media.tail55ae3f.ts.net/transmission`
- `https://homelab-media.tail55ae3f.ts.net/sonarr`
- `https://homelab-media.tail55ae3f.ts.net/radarr`
- `https://homelab-media.tail55ae3f.ts.net/prowlarr`

---

## Application Stack
The media center follows a pattern of deploying via Helm charts, often persisting data to the Synology NAS via the dynamic NFS provisioner.

### Supported Applications
- **Transmission OpenVPN**: Torrent client
- **Prowlarr**: Indexer manager (replaced archived Jackett, `#93`)
- **Radarr / Sonarr**: Media automation and management

---

## Setup Requirements
1. **Helm**: Installed locally (`brew install helm`).
2. **Stable Repo**: `helm repo add stable https://charts.helm.sh/stable`.
3. **Storage**: Dynamic NFS provisioner must be active (see `MAINTENANCE.md`).
