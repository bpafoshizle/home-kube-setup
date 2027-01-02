# Cluster Applications & Configuration Catalog

Authoritative snapshot of all workloads, storage mappings, MetalLB IPs, and Tailscale endpoints running on the home Kubernetes cluster (v1.38.0 on 5 Raspberry Pi 4 ARM64 nodes: `bletchley001` control-plane + `bletchley002`–`bletchley005` workers).

_Last verified against live cluster: 2026-12-29._

---

## Application Inventory

### AI Agents & Bots

| App | Namespace | Workload / Image | Storage | Access / Endpoints | Config & Docs |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **Egroup Bot** (`Egroup Bot#8005`) | `egroup-bot` | `deploy/egroup-bot` (`ghcr.io/bpafoshizle/discord-harness:latest`) | PostgreSQL `egroup_bot` via in-cluster DNS | Outbound Discord Gateway WS (`eGroup`); `:8080/healthz,/readyz` | [`kube/discord-bots/`](../../kube/discord-bots/), [DISCORD_BOTS.md](DISCORD_BOTS.md) |
| **FWM Bot** (`FWM Bot#2081`) | `fwm-bot` | `deploy/fwm-bot` (`ghcr.io/bpafoshizle/discord-harness:latest`) | PostgreSQL `fwm_bot` via in-cluster DNS | Outbound Discord Gateway WS (`FWM Gaming`, `bpafoshizle`); `:8080/healthz,/readyz` | [`kube/discord-bots/`](../../kube/discord-bots/), [DISCORD_BOTS.md](DISCORD_BOTS.md) |
| **OpenClaw (Neumann — Personal)** | `openclaw` | `deploy/openclaw-main` (`ghcr.io/openclaw/openclaw:2026.12.21` + `zenika/alpine-chrome:124`) | NFS PVCs (`openclaw-data` 5Gi, `openclaw-linuxbrew` 10Gi) | LAN `192.168.0.204:18789`; Tailscale `https://openclaw-personal.tail55ae3f.ts.net` | [`kube/openclaw/`](../../kube/openclaw/), [OPENCLAW.md](OPENCLAW.md) |
| **Signal CLI (Personal)** | `openclaw` | `deploy/signal-cli` (`bbernhard/signal-cli-rest-api:0.102`) | NFS PVC (`signal-cli-data` 2Gi) | Cluster-internal (for Neumann) | [`kube/openclaw/signal-cli-personal.yaml`](../../kube/openclaw/signal-cli-personal.yaml) |
| **OpenClaw (Anton — CitePulse)** | `openclaw-citepulse` | `deploy/openclaw-citepulse-main` (`ghcr.io/openclaw/openclaw:2026.12.21` + `zenika/alpine-chrome:124`) | NFS PVCs (`openclaw-citepulse-data` 5Gi, `openclaw-citepulse-linuxbrew` 10Gi) | LAN `192.168.0.205:18789`; Tailscale `https://openclaw-citepulse.tail55ae3f.ts.net` | [`kube/openclaw/`](../../kube/openclaw/), [OPENCLAW.md](OPENCLAW.md) |
| **OpenCode** | `opencode` | `deploy/opencode` (`ghcr.io/anomalyco/opencode:latest`) | NFS PVC (`opencode` 5Gi) | LAN `192.168.0.207:4096`; Tailscale `https://opencode-web.tail55ae3f.ts.net` | [`kube/opencode/`](../../kube/opencode/) |

### Databases & Persistence

| App | Namespace | Workload / Image | Storage | Access / Endpoints | Config & Docs |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **PostgreSQL 17 + pgvector** | `postgresql` | `sts/postgresql` (`pgvector/pgvector:1.0.0-pg17-bookworm`), pinned to **`bletchley005`** | Static CHAP iSCSI LUN `homelab-postgresql` (20Gi Thick, `ext4`, `Retain`, FUA/Sync Cache) | In-cluster `postgresql.postgresql.svc.cluster.local:5432`; LAN `192.168.0.203:5432`; Tailscale `homelab-postgres` | [`kube/postgresql/`](../../kube/postgresql/), [POSTGRESQL_ISCSI.md](POSTGRESQL_ISCSI.md) |
| **PostgreSQL Nightly Backup** | `postgresql` | `cronjob/postgresql-backup` (03:15 UTC daily, `pg_dumpall \| gzip`, 14-day retention) | Retain NFS PVC `postgresql-backups` (20Gi on `homelab-nfs-retain`) | Connects to `postgresql.postgresql.svc.cluster.local:5432` | [`kube/postgresql/postgresql-backup-cronjob.yaml`](../../kube/postgresql/postgresql-backup-cronjob.yaml) |
| **CouchDB (Obsidian LiveSync)** | `couchdb` | `sts/couchdb-couchdb` (`couchdb:3.5.4`) | NFS PVC (`database-storage-couchdb-couchdb-0` 10Gi) | LAN `192.168.0.208:5984`; Tailscale `https://homelab-couchdb.tail55ae3f.ts.net` | [`kube/couchdb/`](../../kube/couchdb/), [OBSIDIAN.md](OBSIDIAN.md) |

### Obsidian / Knowledge Vaults

| App | Namespace | Workload / Image | Storage | Access / Endpoints | Config & Docs |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **Obsidian Pilot** | `obsidian-pilot` | `deploy/obsidian-pilot` (`livesync-cli`, `vault-cortex`) — currently `0/0` (maintenance hold) | Static CHAP iSCSI LUN `obsidian-pilot-cortex` (5Gi `Retain`) + Retain NFS PVCs | Tailscale `https://obsidian-pilot.tail55ae3f.ts.net` | [`kube/obsidian-pilot/`](../../kube/obsidian-pilot/), [OBSIDIAN_PILOT_STORAGE.md](OBSIDIAN_PILOT_STORAGE.md) |
| **Obsidian Weekly Lab** | `obsidian-weekly-lab` | `deploy/obsidian-weekly-lab` (`livesync-cli`, `vault-cortex`) + lab `couch` | Static CHAP iSCSI LUNs (`obsidian-weekly-cortex`, `obsidian-weekly-livesync`, 5Gi each) on `bletchley002` | Tailscale `https://obsidian-weekly-lab.tail55ae3f.ts.net` & `obsidian-weekly-lab-couch` | [`kube/obsidian-pilot/WEEKLY_BACKUP.md`](../../kube/obsidian-pilot/WEEKLY_BACKUP.md) |

### Media Stack

| App | Namespace | Workload / Image | Storage | Access / Endpoints | Config & Docs |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **Prowlarr** | `media` | `deploy/prowlarr` (`lscr.io/linuxserver/prowlarr:latest`) | Shared NFS PVC (`media-lynott` 250Gi RWX) | Tailscale `https://homelab-media.tail55ae3f.ts.net/prowlarr/` | [`kube/media/`](../../kube/media/), [MEDIA_STACK.md](MEDIA_STACK.md) |
| **Radarr** | `media` | `deploy/radarr` (`lscr.io/linuxserver/radarr:latest`) | Shared NFS PVC (`media-lynott` 250Gi RWX) | Tailscale `https://homelab-media.tail55ae3f.ts.net/radarr/` | [`kube/media/`](../../kube/media/), [MEDIA_STACK.md](MEDIA_STACK.md) |
| **Sonarr** | `media` | `deploy/sonarr` (`lscr.io/linuxserver/sonarr:latest`) | Shared NFS PVC (`media-lynott` 250Gi RWX) | Tailscale `https://homelab-media.tail55ae3f.ts.net/sonarr/` | [`kube/media/`](../../kube/media/), [MEDIA_STACK.md](MEDIA_STACK.md) |
| **Transmission (OpenVPN)** | `media` | `deploy/transmission-transmission-openvpn` (`haugene/transmission-openvpn:latest`) | Shared NFS PVC (`media-lynott` 250Gi RWX) | Tailscale `https://homelab-media.tail55ae3f.ts.net/transmission/web/` | [`kube/media/`](../../kube/media/), [MEDIA_STACK.md](MEDIA_STACK.md) |

### Remote Access, UI & Core Infrastructure

| App | Namespace | Workload / Image | Storage | Access / Endpoints | Config & Docs |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **RustDesk Server (`hbbr` + `hbbs`)** | `rustdesk-server` | `deploy/rust-hbbr-service`, `deploy/rust-hbbs-service` (`rustdesk/rustdesk-server:1.1.16`) | NFS PVC (`rustdesk-server-data` 1Gi RWX) | LAN `192.168.0.201` (`hbbr`), `192.168.0.202` (`hbbs`); Tailscale exposed | [`kube/rustdesk-server/`](../../kube/rustdesk-server/) |
| **Headlamp (K8s Web UI)** | `headlamp` | `deploy/headlamp` (`ghcr.io/headlamp-k8s/headlamp:v0.47.0`) | Stateless | Tailscale `https://homelab-headlamp.tail55ae3f.ts.net` | [`kube/headlamp/`](../../kube/headlamp/), [MAINTENANCE.md](MAINTENANCE.md) |
| **Tailscale Operator & Proxies** | `tailscale` | `deploy/operator` + `ts-*` proxy StatefulSets (`tailscale/*:v1.106.6`) | Stateless | Managed HTTPS Ingresses + LAN subnet router | [`kube/tailscale/`](../../kube/tailscale/) |
| **MetalLB (L2 LoadBalancer)** | `kube-system` | `deploy/metallb-controller` + `ds/metallb-speaker` (`v0.16.2`) | Stateless | Allocates LAN VIPs `192.168.0.201`–`192.168.0.208+` | [`kube/metallb-nginx-certmanager/`](../../kube/metallb-nginx-certmanager/) |
| **NFS Subdir Provisioner** | `default` | `deploy/nfs-client-provisioner` (`v4.0.2`) | Synology `lynott` NFS share | Provides `managed-nfs-storage` (`Delete`), `homelab-nfs-retain` (`Retain`), `obsidian-pilot-nfs-retain` (`Retain`) | [`kube/nfs-subdir-external-provisioner/`](../../kube/nfs-subdir-external-provisioner/) |
| **CoreDNS / Flannel / Metrics Server** | `kube-system` / `kube-flannel` | `coredns:v1.15.0`, Flannel CNI, `metrics-server:v0.9.2` | Stateless | Core cluster DNS, pod networking, and `kubectl top` metrics | [MAINTENANCE.md](MAINTENANCE.md), [UPGRADE_LOG.md](UPGRADE_LOG.md) |
| **Kube Verify** | `kube-verify` | `deploy/kube-verify` (`quay.io/clcollins/kube-verify:01`, 3 replicas) | Stateless | Smoke/scheduling verification | [`kube/kubeverify/`](../../kube/kubeverify/) |

---

## Storage Strategy (Synology `lynott` — `192.168.0.43`)

- **Static CHAP iSCSI LUNs (`ext4`, `Retain`, FUA/Sync Cache enabled, worker-only ACL)**: Required for WAL-backed databases that need real POSIX block semantics and `fsync` durability (`homelab-postgresql` on `bletchley005`; `obsidian-*` LUNs on `bletchley002`). Always pinned to a single owner node with explicit fencing before cross-node moves.
- **Retain NFS (`homelab-nfs-retain` / `obsidian-pilot-nfs-retain`)**: Used for logical database backups (`postgresql-backups`) and vault files where accidental PVC deletion must never destroy data.
- **Dynamic NFS (`managed-nfs-storage`, `Delete`)**: Used for shared media (`media-lynott` RWX), general config/app caches (`openclaw`, `opencode`, `rustdesk-server`, `couchdb`).

---

## MetalLB LAN IP Assignments

| LAN IP | Namespace / Service | Port(s) |
| :--- | :--- | :--- |
| `192.168.0.201` | `rustdesk-server/rust-hbbr-service` | `21117`, `21119` |
| `192.168.0.202` | `rustdesk-server/rust-hbbs-service` | `21115`, `21116` (TCP/UDP), `21118` |
| `192.168.0.203` | `postgresql/postgresql` | `5432` |
| `192.168.0.204` | `openclaw/openclaw-main` (Neumann) | `18789` |
| `192.168.0.205` | `openclaw-citepulse/openclaw-citepulse-main` (Anton) | `18789` |
| `192.168.0.207` | `opencode/opencode` | `4096` |
| `192.168.0.208` | `couchdb/couchdb-svc-couchdb` | `5984` |
