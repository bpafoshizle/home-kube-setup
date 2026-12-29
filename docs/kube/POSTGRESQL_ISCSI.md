# PostgreSQL on Synology iSCSI

Production storage architecture, backup/restore procedure, and single-owner failover runbook for `postgresql/postgresql-0` on the home Kubernetes cluster.

## Architecture Summary

| Component | Configuration |
| :--- | :--- |
| NAS | `lynott` (`192.168.0.43:3260`), Volume 1 (Btrfs) |
| LUN | `homelab-postgresql` — **20 GiB Thick** (`21474836480` bytes), UUID `ff13fee2-0936-4c69-be82-6151c41f7ff1`, **FUA / Sync Cache enabled**, **Multiple Sessions disabled** |
| Target IQN | `iqn.2000-01.com.synology:lynott.homelab-postgresql` (SCSI LUN `1`, CHAP auth, custom ACL: `default.acl` denied, `bletchley002`–`005` `rw`) |
| Filesystem | `ext4` directly on raw LUN, UUID `bca2e8b5-0837-4881-8319-817f441633d6` (`noatime,nodiratime,nosuid,nodev,noexec,errors=remount-ro`) |
| K8s PV / PVC | Static `Retain` PV `homelab-postgresql` → PVC `postgresql/postgresql-iscsi-data` (`storageClassName: ""`) |
| Pinned Owner | `bletchley005` (`nodeSelector: kubernetes.io/hostname: bletchley005`) |
| Backups | Daily `CronJob` (`postgresql-backup`, 03:15 UTC) → `pg_dumpall --clean --if-exists \| gzip` to separate `Retain` NFS PVC `postgresql/postgresql-backups` (`homelab-nfs-retain`, 14-day retention) |
| Internal Endpoint | `postgresql.postgresql.svc.cluster.local:5432` (plus MetalLB `192.168.0.203:5432` and Tailscale `homelab-postgres`) |

## Qualification Evidence (2026-12-28 / 2026-12-29 UTC)

- **Device & Mount**: Verified `bletchley005` single-owner LUN `1`, serial `ff13fee2-0936-4c69-be82-6151c41f7ff1`, `ext4` UUID `bca2e8b5-0837-4881-8319-817f441633d6`, mounted `(rw,noatime,nodiratime,errors=remount-ro)` with `.homelab-pg-storage.json` sentinel.
- **Durability settings**: `fsync = on`, `synchronous_commit = on`, `full_page_writes = on`, `wal_sync_method = fdatasync`, `random_page_cost = 1.5`, `effective_io_concurrency = 32`, `max_wal_size = 2GB`.
- **`pg_test_fsync` over iSCSI + FUA**: `fdatasync` 24–31 ops/s (32–40 ms/op), `open_datasync` 43 ops/s (23 ms/op), non-synced write 86,263 ops/s (confirming genuine synchronous flushes to Synology storage rather than RAM-only writeback), zero EIO.
- **Orderly restart**: Canary row persisted across `kubectl rollout restart statefulset/postgresql` with clean shutdown log.
- **Ungraceful crash WAL replay (`pg_ctl -m immediate stop`)**: Verified automatic WAL recovery (`database system was not properly shut down; automatic recovery in progress` → `redo starts at 0/23A81A8` → `redo done at 0/23DF658`, 0.01s) and canary row intact.
- **Backup & real restore**: Executed `pg_dumpall` Job to `postgresql-backups`, verified `gzip -t`, restored archive into a fresh `pgvector/pgvector:1.0.0-pg17-bookworm` container, and verified all databases (`egroup_bot`, `fwm_bot`, `homelab`) and canary rows restored cleanly.
- **First scheduled nightly backup & NFS decommission**: Scheduled `03:15 UTC` CronJob (`postgresql-backup-29975235`) completed cleanly in 9s; legacy NFS PVC `postgresql/postgresql-data` (`managed-nfs-storage`) was removed.

## Expanding the LUN Later (2-Way Door)

Synology SAN Manager supports growing an existing Thick LUN in place (shrinking is not supported):

1. Take a fresh logical backup first:
   ```bash
   kubectl -n postgresql create job --from=cronjob/postgresql-backup pg-pre-resize-$(date +%Y%m%d)
   ```
2. Scale PostgreSQL cleanly to zero and verify zero active `homelab-postgresql` sessions:
   ```bash
   kubectl -n postgresql scale statefulset/postgresql --replicas=0
   kubectl -n postgresql wait --for=delete pod/postgresql-0 --timeout=90s
   ansible -i ansible/inventory/hosts kubecompute -u ubuntu -b -m shell -a 'iscsiadm -m session 2>&1 || true'
   ```
3. Expand `homelab-postgresql` in Synology DSM SAN Manager (e.g., 20 GB → 50 GB).
4. Temporarily login on `bletchley005`, run `e2fsck -f` + `resize2fs` on the raw by-path device, and logout cleanly.
5. Update `capacity.storage` / `requests.storage` on the `Retain` PV/PVC and scale `statefulset/postgresql` back to `1`.

## Fenced Cross-Node Failover Runbook

Because `RWO` and Synology CHAP do not physically fence an unreachable worker, `postgresql-0` is pinned to a single node (`bletchley005`) so Kubernetes cannot auto-reschedule it during a transient partition.

To move `postgresql-0` deliberately to another worker (e.g., `bletchley003`):

1. Scale `statefulset/postgresql` to `0` and wait for `postgresql-0` to terminate.
2. **Positively fence the former owner**:
   - If the former node is reachable: verify `iscsiadm -m session` shows zero sessions for `homelab-postgresql` and `mount` shows no mount for it across all four workers (`bletchley002`–`005`).
   - If the former node is unreachable/NotReady: **power it off physically** (or revoke its initiator IQN from the target ACL in DSM SAN Manager) before proceeding.
3. Update `spec.template.spec.nodeSelector["kubernetes.io/hostname"]` in `kube/postgresql/postgresql-statefulset.yaml`, apply, and scale back to `1`.

## Restoring From a Backup

```bash
# List backups
kubectl -n postgresql exec deploy/<or temporary pod> -- ls -lh /backups/daily/

# Restore a dump into PostgreSQL (adjust archive filename)
kubectl -n postgresql exec -i postgresql-0 -- sh -c 'gunzip -c | psql -U "$POSTGRES_USER" -d postgres' < pg_dumpall-YYYYMMDDTHHMMSSZ.sql.gz
```
