# Upgrade & Maintenance Log

This document tracks the history of Kubernetes cluster upgrades, OS migrations, and troubleshooting notes for major maintenance activities.

## Kubernetes Version Upgrades

Upgrading Kubernetes requires updating `kubeadm`, `kubelet`, and `kubectl` on each node. It is unsupported to skip minor versions, but patch versions can be skipped.

### Upgrade History

| From | To |
| :--- | :--- |
| v1.20.0 | v1.21.14 |
| v1.21.14 | v1.22.17 |
| v1.22.17 | v1.23.17 |
| v1.23.17 | v1.24.13 |
| v1.24.13 | v1.25.9 |
| v1.25.9 | v1.26.9 |
| v1.26.9 | v1.27.6 |
| v1.27.6 | v1.28.2 |
| v1.28.2 | v1.29.7 |
| v1.29.7 | v1.30.3 |
| v1.30.3 | v1.30.6 |
| v1.30.6 | v1.31.4 |
| v1.31.4 | v1.32.0 |
| v1.32.0 | v1.33.6 |
| v1.33.6 | v1.34.13 |
| v1.34.13 | v1.35.12 |
| v1.35.12 | v1.36.8 |
| v1.36.8 | v1.37.4 |
| v1.37.4 | v1.38.0 |

### Upgrade Commands
To update the apt key and source list for a specific version:
```bash
ansible-playbook -i ./ansible/inventory/hosts -u ubuntu --become ./ansible/04-upgrade-kube.yml -e "kubeversion=v1.38.0" --tags "set-kubernetes-apt-source"
```

Perform the upgrade across all nodes:
```bash
ansible-playbook -i ansible/inventory/hosts ansible/04-upgrade-kube.yml -e "kubeversion=v1.38.0"
```

---

## OS Migration (Ubuntu 20.04 -> 22.04)

### Background
Migrated in late 2023. This required unholding Kubernetes packages and resolving `cgroups v2` issues.

### Critical Troubleshooting (Cgroups v2)
Ubuntu 22.04 switched to cgroups v2, which initially caused `etcd` and `kube-apiserver` to crash.
- **Symptoms**: `CrashLoopBackOff` for critical system pods; connection errors to apiserver.
- **Fix**: Configure `containerd` to use the systemd cgroup driver.
- **Tooling**: Used `crictl` for debugging when the Kubernetes API was unavailable.
  - `sudo crictl ps --all`
  - `sudo crictl logs -f [container_id]`

### Network Resolution
Required re-applying Flannel after the OS upgrade due to missing binary path errors (`failed to find plugin "flannel" in path [/opt/cni/bin]`).

---

## Historical Troubleshooting Notes

### 1.24 Upgrade (Container Runtime)
Ran into issues pulling images due to the decommissioned `dockershim`. Ensured nodes were correctly configured to use `containerd`.

### 1.28 Authorization Issues
Encountered `Unauthorized` errors after the 1.28.2 upgrade. Fixed by refreshing the local `~/.kube/config` from the control plane node using the `copy-kube-config` Ansible tag.

### Stuck Pods during Drain
If nodes hang during `kubectl drain`, force-kill pods stuck in `Terminating`:
```bash
kubectl delete pod [pod-name] --grace-period=0 --force --namespace [namespace]
```


### 1.33 Upgrade (Sudo for Local Actions)
Encountered `sudo: a password is required` when running `local_action` tasks (drain/uncordon) on the control plane.
- **Fix**: Added `become: false` to tasks using `local_action` to ensure `kubectl` runs as the current user on the Ansible control host, which typically has the necessary `kubeconfig` and permissions.

### 99-update.yml Deprecation
Task `Check if a reboot is needed` failed due to the deprecated `get_md5` parameter in the `stat` module.
- **Fix**: Removed `get_md5: no` from the playbook as it is no longer supported in newer Ansible versions.

---

## 2026-12-26 Service Audit & Upgrade Campaign

### Quick-Win Application Upgrades
| Service | Namespace | From | To | Status |
| :--- | :--- | :--- | :--- | :--- |
| **Tailscale Operator & 11 proxies** | `tailscale` | `v1.94.2` | `v1.106.6` | **Completed** (`helm upgrade --reuse-values --version 1.106.6`; operator + all 11 `ts-*` StatefulSets `1/1 Ready`) |
| **CouchDB** | `couchdb` | `3.5.1` | `3.5.4` | **Completed** (`kube/couchdb/values.yaml` bumped, Helm rev 3; `couchdb-couchdb-0` `1/1 Ready`) |
| **OpenClaw** (`openclaw` + `openclaw-citepulse`) | `openclaw`, `openclaw-citepulse` | `2026.10.8` | `2026.12.21` | **Completed** (chart bumped + `alpine-chrome:124` `pullPolicy: Always` pulled Sep 2026 rebuild; both pods `2/2 Ready` after in-place SQLite/config migration) |
| **signal-cli** | `openclaw` | `0.100` | `0.102` | **Completed** (`0.102` switched container default to non-root `USER signal-api` UID 1000, causing `setpriv: initgroups failed: Operation not permitted`; updated `kube/openclaw/signal-cli-personal.yaml` to exec `signal-cli` directly as UID 1000; `1/1 Ready`) |
| **RustDesk Server** (`hbbs`/`hbbr`) | `rustdesk-server` (Helm in `default`) | `1.1.10-3` | `1.1.16` | **Completed** (chart bumped to `0.0.3` / `1.1.16`, Helm rev 2 + `expose-rustdesk.yaml` re-applied; both pods `1/1 Ready`) |
| **PostgreSQL (`pgvector`)** | `postgresql` | `pg17` (PG `17.7` Debian 12 bookworm, Apr 2026) | `1.0.0-pg17-bookworm` (PG `17.12` Debian 12 bookworm, Dec 2026) | **Completed** (`kube/postgresql/postgresql-statefulset.yaml` pinned to `1.0.0-pg17-bookworm` because upstream `:pg17` moved to Debian 13 `trixie`, avoiding a glibc collation version mismatch; `postgresql-0` `1/1 Ready`) |
| **OpenCode** | `opencode` | `:latest` (Apr 2026) | `:latest` (`v2.6.7`, `sha256:de0dcdfb…`, Dec 2026) | **Completed** (`kubectl rollout restart deploy/opencode -n opencode`; `1/1 Ready`) |
| **Transmission OpenVPN** | `media` | `:latest` (stale digest) | `:latest` (`v5.5.2`, `sha256:845fe4f7…`, Aug 2026) | **Completed** (patched `imagePullPolicy: Always` on Deployment; `1/1 Ready`) |

### Incident: Synology NAS (`lynott`) Unreachable (Resolved)
- **Root cause**: Physical cable on Synology NAS `lynott` (`192.168.0.43`) had been unplugged (defeating the UPS).
- **Symptoms**: NFS-backed pods hung in `Terminating` during rollouts, and `rust-hbbr-service` logged `mount.nfs: No route to host for lynott:/volume1/kubedata1/...`. Also explains the clustered restarts around `2026-12-25T01:33Z` on `postgresql-0` (674 restarts, exit 137), `couchdb-couchdb-0` (267 restarts), and `signal-cli` (56 restarts, exit 127).
- **Resolution**: Once `lynott` was reconnected (~3.7 ms ping), all hung NFS mounts recovered cleanly without force-deleting pods and all 8 quick-win service upgrades completed. Residual high-restart / cable-resilience follow-up tracked in GitHub issue `#88`.

### Core Infrastructure Upgrade Plan (GitHub Issues)
Tracked on `bpafoshizle/home-kube-setup`:
- **#94** — Master Roadmap: Core Infrastructure Upgrade Roadmap (Dec 2026)
- **#88** — Investigate Synology NAS (`lynott`) NFS outage, finish quick-win rollouts, audit high pod restarts *(quick wins completed)*
- **#93** — Clean up archived workloads (`kubernetes-dashboard` replaced with **Headlamp `0.47.0`** at `https://homelab-headlamp.tail55ae3f.ts.net` via Tailscale Ingress; `jackett` uninstalled and `/jackett` removed from `media-ingress` since Prowlarr handles all indexers; broken 404 Helm repos `kubernetes-dashboard` & `bananaspliff` removed) — **Completed 2026-12-26**
- **#90** — Upgrade core networking & cluster utilities — **Completed 2026-12-26**:
  - **Flannel** (`kube-flannel`): `v0.26.2` → **`v0.29.0`** (`5/5 Ready`, 0 restarts)
  - **MetalLB** (`kube-system`): `v0.13.9` → **`v0.16.2`** (`controller` + `5/5 speakers Ready`, `frrk8s.enabled=false` & `speaker.frr.enabled=false` in `kube/metallb-nginx-certmanager/00-metallb-values.yml` for Layer 2 only; all LoadBalancer VIPs `192.168.0.200`–`208` verified reachable)
  - **`metrics-server`** (`kube-system`): `v0.5.2` (`k8s.gcr.io`) → **`v0.9.2`** (`registry.k8s.io`, `--kubelet-insecure-tls` preserved; `kubectl top nodes` verified across all 5 nodes)
  - **`nfs-subdir-external-provisioner`** (`default`): migrated `k8s.gcr.io` → **`registry.k8s.io/sig-storage/nfs-subdir-external-provisioner:v4.0.2`** (`1/1 Ready`, leader lease acquired)
- **#91** — Retire `cert-manager` (`v1.11.0`, 0 active `Certificate` objects; Tailscale handles HTTPS): uninstalled Helm release, deleted `letsencrypt-prod`/`letsencrypt-staging` `ClusterIssuer`s, secrets, and 6 CRDs, removed obsolete `02-install-certmanager.sh` and `ClusterIssuer.yml` — **Completed 2026-12-26**
- **#92** — Retire `ingress-nginx` (`1.7.0`, archived Mar 2026) and migrate `media/media-ingress`: deployed Tailscale Managed Ingress (`kube/media/media-ingress.yaml` → `https://homelab-media.tail55ae3f.ts.net/{transmission,sonarr,radarr,prowlarr}`, all 4 verified over HTTPS), deleted legacy `media-ingress` & uninstalled `nginx-ingress` Helm release, removed obsolete `01-install-nginx.sh` — **Completed 2026-12-26**
- **#89** — Upgrade Kubernetes `v1.33.6` → **`v1.38.0`** & align Ubuntu 24.04 kernels — **Completed 2026-12-26**:
  - Backed up `etcd` snapshot (`93 MB`) and `/etc/kubernetes/pki` to `bletchley001:/var/backups/k8s-pre-1.34-2026-12-26/`.
  - Stepped all 5 nodes cleanly via `ansible/04-upgrade-kube.yml`: `v1.33.6` → `v1.34.13` (`etcd 3.6.5-0`, `CoreDNS v1.12.1`) → `v1.35.12` (`etcd 3.6.6-0`, `CoreDNS v1.13.1`) → `v1.36.8` (`etcd 3.6.8-0`, `CoreDNS v1.14.2`) → `v1.37.4` (`etcd 3.7.0-0`, `CoreDNS v1.14.6`) → **`v1.38.0`** (`etcd 3.7.3-0`, `CoreDNS v1.15.0`).
  - Renewed all 11 control-plane & etcd certificates (were expiring `Dec 30, 2026`; now valid through **`Dec 27, 2027`**) and updated `ansible/04-upgrade-kube.yml` to renew certs, refresh local/remote `kubeconfig`, add retry on post-restart `uncordon` (API server RBAC warmup race), and run `kubecompute` with `serial: 1`.
  - Updated `ansible/99-update.yml` to rolling `serial: 1` with `drain`/`reboot`/`uncordon` + `crictl rmi --prune`, aligning all 5 nodes on **Ubuntu 24.04.5 LTS** and kernel **`6.8.0-1068-raspi`** while freeing disk space (`bletchley003` dropped 80% → 35%).

### 2026-12-27 Media Stack Direct-Image Migration (`home-kube-media`)
- Removed redundant 1-line `docker/` wrapper images, GHCR build workflows, and the private `ghcr-docker-home-kube-media` `imagePullSecret` in `bpafoshizle/home-kube-media`.
- Upgraded live Helm releases directly onto official multi-arch `lscr.io/linuxserver/*:latest` (`pullPolicy: Always`, `512Mi` memory limit, SQLite DBs backed up in `/config/pre-upgrade-2026-12-27/`):
  - **Prowlarr**: `1.24.3.4754-ls89` (Oct 2024) → **`3.2.1.5871-ls174`** (Dec 22, 2026)
  - **Radarr**: `5.12.2.9335-ls242` (Oct 2024) → **`7.1.2.11103-ls332`** (Dec 23, 2026)
  - **Sonarr**: `4.0.9.2244-ls257` (Oct 2024) → **`4.0.20.3014-ls11`** (Dec 26, 2026)
- Verified all 3 DB migrations and Tailscale HTTPS endpoints (`https://homelab-media.tail55ae3f.ts.net/{prowlarr,radarr,sonarr}`), deleted `secret/ghcr-docker-home-kube-media`, and updated both `home-kube-media/README.md` and `docs/kube/MEDIA_STACK.md`.
- **Post-migration fix (Prowlarr ↔ Radarr/Sonarr internal URLs)**: Prowlarr's application configs and synced indexers in Radarr/Sonarr were still pointing at retired `http://media.192.168.0.200.nip.io/...` (plus 4 leftover dead `jackett-*` indexers), putting indexers into failure backoff. Updated Prowlarr apps and all synced indexers to in-cluster Kubernetes Service DNS (`http://prowlarr/prowlarr`, `http://radarr/radarr`, `http://sonarr/sonarr`), removed the 4 dead `jackett-*` indexers, and re-validated all indexers (`Radarr 16/16`, `Sonarr 18/18` passing; RSS sync returning live results).

### Troubleshooting Note: `kube-controller-manager` Panic During MetalLB Upgrade (`v1.33.6`)
- **Symptoms**: During the MetalLB `v0.13.9` → `v0.16.2` upgrade, `kube-controller-manager-bletchley001` entered `CrashLoopBackOff` with `panic: runtime error: index out of range [0] with length 0` at `endpoints_controller.go:223` (`svc.Spec.IPFamilies[0]`) on the 50-byte Service key `kube-system/nginx-ingress-ingress-nginx-controller` (created Apr 2023), stalling the `metallb-speaker` DaemonSet rollout and leaving both old (`v0.13.9`) and new (`v0.16.2`) MetalLB controllers running.
- **Fix**: Deleted the stale `v0.13.9` `metallb-controller` pod and explicitly patched `ipFamilies: ["IPv4"]` + `ipFamilyPolicy: "SingleStack"` onto `kube-system/nginx-ingress-ingress-nginx-controller` so etcd persisted the defaulted fields. `kube-controller-manager` immediately recovered (`1/1 Running`) and the MetalLB `v0.16.2` rollout completed cleanly.

---

## 2027-01-01 Cluster Expansion: Raspberry Pi 5 Workers (`bletchley006` & `bletchley007`)
- Added two **Raspberry Pi 5 Model B Rev 1.1 (8 GB RAM, 128 GB microSD, Waveshare PoE HAT (G))** worker nodes running **Ubuntu Server 26.04.1 LTS** (`7.0.0-1024-raspi`, `containerd 2.2.2`, Kubernetes `v1.38.0`):
  - `bletchley006`: `192.168.0.79` (`2C:CF:67:E7:78:F2`, Netgear `GC108PP` port `g8`)
  - `bletchley007`: `192.168.0.78` (`2C:CF:67:E7:74:C3`, Netgear `GC108PP` port `g7`)
- **Pi 5 / Ubuntu 26.04.1 LTS provisioning notes:**
  - Switched netplan to wired `eth0`-only with `dhcp-identifier: mac` (eliminated ~2-minute DUID/IAID DHCPv4 wait against OpenWrt `dnsmasq`) and disabled onboard Wi-Fi via `dtoverlay=disable-wifi` in `/boot/firmware/config.txt`.
  - Ubuntu 26.04's A/B `piboot-try` layout reads kernel cmdline from `/boot/firmware/current/cmdline.txt` (and `new/cmdline.txt` during pending kernel tryboot); appended `cgroup_enable=cpuset cgroup_enable=memory cgroup_memory=1 swapaccount=1` and verified `memory` + `cpuset` in `/sys/fs/cgroup/cgroup.controllers`.
  - Provisioned via `ansible/01-kube.yml` (`kubeversion=v1.38.0`), `03-add-packages.yml`, `03-add-local-hosts.yml`, `02-harden.yml`, plus `cri-tools` and synced `/etc/hosts` across all 7 nodes.
  - Verified both nodes `Ready`, `kube-flannel`/`kube-proxy`/`metallb-speaker` `1/1 Running`, `kubectl top nodes` live, and Synology NFS (`lynott:/volume1/kubedata1`) mountable from both nodes.
- **Pre-Ubuntu 26.04 upgrade prep for `bletchley001`–`005`:**
  - Backed up `etcd` snapshot and `/etc/kubernetes/pki` to `bletchley001:/var/backups/k8s-pre-ubuntu2604-2027-01-01/`.
  - Hardened `ansible/05-upgrade-ubuntu.yml` (`serial: 1`, `become: false` on local `kubectl` tasks, unhold/hold `kubeadm`, uncordon retries).

### 2027-01-01 Fleet OS Upgrade: Ubuntu 24.04.5 → 26.04.1 LTS (`bletchley001`–`005`)
- **Pi 4 Bootloader EEPROM Updates:** Updated all 5 Pi 4s (`bletchley001`–`005`) from `2019-07-15` → **`2026-01-09`** (plus VL805 USB controller firmware `000137ab` → `000138c0`) to satisfy Ubuntu 26.04's minimum Pi 4 EEPROM requirement (`>= 2022-11-25`). Baked into idempotent rolling playbook `ansible/05-00-update-rpi-eeprom.yml`.
- **Legacy `flash-kernel` → `piboot-try` Migration:** On Pi 4 nodes originally imaged on Ubuntu 20.04 (without `ubuntu-server-raspi`), Ubuntu 26.04's generic `flash-kernel` dropped Pi 4 entries (`Unsupported platform 'Raspberry Pi 4 Model B Rev 1.2'`). Installing `piboot-try` + `linux-firmware-raspi` cleanly replaced `flash-kernel` and migrated `/boot/firmware` onto Ubuntu 26.04's official A/B `piboot-try` layout (`current/` + `new/` + `autoboot.txt`), preserving `cgroup_enable=cpuset cgroup_enable=memory cgroup_memory=1 swapaccount=1`. Clearing `/boot/firmware/*.bak` beforehand freed ~90 MB on the 256 MB boot partition (which peaks at ~94% during A/B staging).
- **Deterministic Ansible Automation:**
  - Added wired-only `eth0` netplan (`dhcp-identifier: mac`), `dtoverlay=disable-wifi`, and Ubuntu 26.04 `current/cmdline.txt` support directly into `ansible/01-kube.yml`, `ansible/config-files/etc/netplan/50-cloud-init.yaml`, and `ansible/setup-scripts/00-cgroup-and-swap.sh`.
  - Refactored `ansible/05-upgrade-ubuntu.yml` + `ansible/tasks/upgrade-ubuntu-node.yml` (`serial: 1`, idempotent release check, `/boot/firmware/*.bak` cleanup, `flash-kernel` → `piboot-try` transition, `kubernetes.list` re-enable, `conntrack` + `cri-tools` preservation, and safe iSCSI workload scaling for `obsidian-llm-wiki` on `bletchley003` and `postgresql-0` on `bletchley005`).
- **Completed Rolling Upgrade (`bletchley002` canary → `004` → `003` → `005` → `001`):**
  - All 7 cluster nodes (`bletchley001`–`007`) aligned on **Ubuntu 26.04.1 LTS**, kernel **`7.0-raspi`** (`7.0.0-1028-raspi` on all 7 nodes after enabling `resolute-updates` on `006`/`007`), **`containerd://2.2.2`**, and **Kubernetes `v1.38.0`** (with `v1.38` apt sources synced and `kubelet`/`kubeadm`/`kubectl` held).
  - Updated `ConfigMap/weekly-owner-release` in `obsidian-llm-wiki` after `bletchley003`'s post-reboot iSCSI block device swap (`sync: 8:0`, `cortex: 8:16`) so `guard.mjs` authorized startup cleanly; `postgresql-0` (`bletchley005`) and all cluster workloads verified healthy.

### 2027-01-02 Tailscale HTTPS Ingress & OpenCode `v2.7.0`
- Migrated OpenCode (`https://opencode-web.tail55ae3f.ts.net`, PR #128) and both OpenClaw instances (`https://openclaw-personal.tail55ae3f.ts.net`, `https://openclaw-citepulse.tail55ae3f.ts.net`, PR #129) from L4 Service annotations to Tailscale Managed HTTPS Ingresses.
- Upgraded OpenCode from `:latest` (which upstream stopped updating at `1.19.6`) to pinned **`ghcr.io/anomalyco/opencode:2.7.0`** (`opencode serve --port 4096 --hostname 0.0.0.0 --cors https://opencode-web.tail55ae3f.ts.net`).




