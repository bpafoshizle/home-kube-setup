# Media Stack Configuration

This document covers the architecture, deployment, and maintenance of the self-hosted media services in the `media` namespace. Helm charts and per-app values live in the companion repository [`bpafoshizle/home-kube-media`](https://github.com/bpafoshizle/home-kube-media); cluster networking and Tailscale Ingress live in this repository.

## Networking Infrastructure

### MetalLB (Load Balancer)
MetalLB provides virtual IPs (`192.168.0.200`–`192.168.0.250`) in Layer 2 mode (`frrk8s.enabled=false`).

**Installation / Upgrade**:
```bash
./kube/metallb-nginx-certmanager/00-install-metallb.sh
```

### Tailscale Managed Ingress
Replaces the retired `ingress-nginx` controller (migrated 2026-12-26, `#92`). Routes external HTTPS traffic to the media stack over the Tailscale tailnet with automatic Let's Encrypt certificates.

**Installation**:
```bash
kubectl apply -f kube/media/media-ingress.yaml
```

**Endpoints (Tailnet HTTPS)**:
- `https://homelab-media.tail55ae3f.ts.net/transmission`
- `https://homelab-media.tail55ae3f.ts.net/sonarr`
- `https://homelab-media.tail55ae3f.ts.net/radarr`
- `https://homelab-media.tail55ae3f.ts.net/prowlarr`

### In-Cluster App-to-App URLs (Important)
App-to-app links (Prowlarr ↔ Radarr/Sonarr and Radarr/Sonarr → Transmission) are stored inside each app's persistent SQLite DB on the NAS (`configs/{prowlarr,radarr,sonarr}/`). Always configure them with **in-cluster Kubernetes Service DNS** rather than external Ingress hostnames so internal communication never breaks if Ingress changes:

- **Prowlarr (`prowlarrUrl`)**: `http://prowlarr/prowlarr`
- **Radarr (`baseUrl`)**: `http://radarr/radarr`
- **Sonarr (`baseUrl`)**: `http://sonarr/sonarr`
- **Transmission (Download Client)**: host `transmission-transmission-openvpn`, port `80`, URL base `/transmission/`, SSL off

---

## Application Stack

All workloads share a dynamically provisioned NFS PVC (`media-lynott` on `managed-nfs-storage`, backed by Synology NAS `lynott`).

| App | Upstream Image | Helm Source | Purpose |
| :--- | :--- | :--- | :--- |
| **Prowlarr** | `lscr.io/linuxserver/prowlarr:latest` | `home-kube-media/helm/charts/prowlarr` | Indexer manager (replaced archived Jackett, `#93`) |
| **Radarr** | `lscr.io/linuxserver/radarr:latest` | `home-kube-media/helm/charts/radarr` | Movie automation |
| **Sonarr** | `lscr.io/linuxserver/sonarr:latest` | `home-kube-media/helm/charts/sonarr` | TV automation |
| **Transmission OpenVPN** | `haugene/transmission-openvpn:latest` | `utkuozdemir/transmission-openvpn` | VPN-tunneled torrent client |

### Image Sourcing (No Custom GHCR Middleman)
As of **2026-12-27**, Prowlarr, Radarr, and Sonarr pull official multi-arch (`amd64`/`arm64`) images directly from `lscr.io/linuxserver/*:latest` with `imagePullPolicy: Always` and `512Mi` memory limits.

Previously, `home-kube-media` wrapped pinned `arm64v8-*` LinuxServer tags in 1-line `docker/` Dockerfiles, rebuilt them in GitHub Actions to private GHCR (`ghcr.io/bpafoshizle/home-kube-media/*`), and required a `ghcr-docker-home-kube-media` `imagePullSecret`. Those wrappers, workflows, and the pull secret have been removed because official LinuxServer images publish native `linux/arm64` manifests publicly.

---

## Upgrading Media Apps

Because all four apps track `:latest` with `imagePullPolicy: Always`, pulling the newest upstream releases only requires a rollout restart:

```bash
kubectl rollout restart deploy/prowlarr deploy/radarr deploy/sonarr deploy/transmission-transmission-openvpn -n media
```

To apply Helm chart or values changes from [`bpafoshizle/home-kube-media`](https://github.com/bpafoshizle/home-kube-media):
```bash
cd ../home-kube-media
./deploy/06-01-deploy-media.sh
```

---

## Prerequisites
1. **Helm** v3 installed locally (`brew install helm`).
2. **Storage**: Dynamic NFS provisioner active on `managed-nfs-storage` (see `MAINTENANCE.md`).
3. **Tailscale Operator**: Running in the `tailscale` namespace for HTTPS Ingress (`deploy/09-deploy-tailscale.sh`).
