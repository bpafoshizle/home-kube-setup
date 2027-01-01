# home-kube-setup

A comprehensive repository for the automated setup, provisioning, and maintenance of a home Kubernetes cluster, primarily optimized for Raspberry Pi nodes running Ubuntu.

## Project Overview

This project automates the lifecycle of a high-availability (HA) home lab cluster, from initial bare-metal provisioning to hosting a production-grade media consumption stack.

```mermaid
graph TD
    subgraph "Control Node (Workstation/Pi)"
        A[Ansible Playbooks] --> B[Cluster Nodes]
    end

    subgraph "Cluster Nodes (Raspberry Pi 4s & Pi 5s)"
        B1[bletchley001 - Master]
        B2[bletchley002 - Worker]
        B3[bletchley003 - Worker]
        B4[bletchley004 - Worker]
        B5[bletchley005 - Worker]
        B6[bletchley006 - Worker Pi 5]
        B7[bletchley007 - Worker Pi 5]
    end

    subgraph "Storage"
        C[(Synology NAS - lynott)]
    end

    subgraph "Networking"
        D[MetalLB]
        E[Tailscale Operator]
    end

    B1 & B2 & B3 & B4 & B5 & B6 & B7 <--> C
    B <--> D <--> E
```

## Infrastructure Stack

- **Compute**: 5x Raspberry Pi 4 (4GB) + 2x Raspberry Pi 5 (8GB).
- **OS**: Ubuntu Server 26.04.1 LTS (arm64, kernel `7.0-raspi`, A/B `piboot-try`).
- **Orchestration**: Kubernetes (kubeadm-based).
- **Networking**:
  - **CNI**: Flannel.
  - **Load Balancer**: MetalLB (Layer 2 mode).
  - **Ingress & Remote Access**: Tailscale Kubernetes Operator (Managed HTTPS Ingress + subnet router).
- **Storage**: Synology NAS via NFS (`managed-nfs-storage` and `homelab-nfs-retain`) plus static CHAP iSCSI LUNs (`ext4`, `Retain`) for WAL-backed databases.
- **Provisioning**: Ansible.

## Documentation Navigator

Detailed technical guides and historical maintenance logs have been migrated to the `docs/` directory for better readability.

| Document | Description |
| :--- | :--- |
| 📋 [**Cluster Apps & Config**](docs/kube/CLUSTER_APPS.md) | Full catalog of running apps, images, storage classes/iSCSI LUNs, MetalLB IPs, and Tailscale URLs. |
| 🛠️ [**Maintenance & Ops**](docs/kube/MAINTENANCE.md) | Initial setup, Ansible commands, persistence (NFS), and daily operations. |
| 📈 [**Upgrade Log**](docs/kube/UPGRADE_LOG.md) | Kubernetes version history (1.20 → 1.38), OS migrations, and troubleshooting. |
| 📺 [**Media Stack**](docs/kube/MEDIA_STACK.md) | Plex, Transmission, and the "Arr" suite deployment via Helm. |
| 🤖 [**OpenClaw**](docs/kube/OPENCLAW.md) | AI assistant deployment — two instances (Neumann + Anton) via Helm. |
| 📝 [**Obsidian**](docs/kube/OBSIDIAN.md) | Self-hosted Obsidian vault sync — CouchDB + LiveSync via Tailscale. |
| 🐘 [**PostgreSQL (iSCSI)**](docs/kube/POSTGRESQL_ISCSI.md) | Production PostgreSQL 17 on Synology iSCSI (`bletchley005`), WAL qualification, and nightly backups. |
| 💬 [**Discord Bots**](docs/kube/DISCORD_BOTS.md) | `egroup-bot` and `fwm-bot` on the TypeScript `discord-harness` (`glm-5.4`, `grok-4.7` X search, Agent Skills). |

## Quick Start

### Prerequisites
1. Ensure your nodes are reachable via SSH.
2. Update the Ansible inventory in `ansible/inventory/hosts`.

### Core Commands
- **Run Setup**: `./deploy/01-run-kube-playbook.sh`
- **Check Cluster Health**: `kubectl get nodes -o wide`
- **Dashboard Access**: `./deploy/04-01-deploy-headlamp.sh` (`https://homelab-headlamp.tail55ae3f.ts.net`)

---

## Directory Structure

```text
.
├── ansible/          # Playbooks and roles for cluster automation
├── deploy/           # Execution scripts for recurring tasks
├── docs/             # Technical documentation and supporting images
├── kube/             # Kube manifest files and Helm configurations
└── sensitive/        # Local secrets (gitignored)
```