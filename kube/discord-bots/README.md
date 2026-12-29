# Discord Bots (`discord-harness`)

Kubernetes manifests replacing the legacy Python `egroup-bot` and `fwm-bot` deployments with the shared TypeScript `discord-harness` image (`ghcr.io/bpafoshizle/discord-harness:latest`).

## Key Improvements Over Legacy Deployments

- **In-cluster Postgres DNS**: Connects to `postgresql.postgresql.svc.cluster.local:5432` instead of hairpinning through the MetalLB VIP (`192.168.0.203`).
- **Real health probes**: `/readyz` verifies both Discord Gateway readiness and Postgres `SELECT 1`; `startupProbe` allows up to 2 minutes while Postgres boots.
- **`strategy: Recreate`**: Prevents two Discord Gateway sessions with the same bot token from briefly overlapping during rollouts.
- **Bounded resources**: `128Mi` request / `384Mi` limit per pod.

## Cutover Steps (Once iSCSI PostgreSQL Is Ready)

1. Create clean databases on PostgreSQL (schema migrates automatically on bot startup):

   ```bash
   kubectl -n postgresql exec postgresql-0 -- sh -c '
     psql -U "$POSTGRES_USER" -d postgres -c "CREATE DATABASE egroup_bot;"
     psql -U "$POSTGRES_USER" -d postgres -c "CREATE DATABASE fwm_bot;"
   '
   ```

2. Build and push the multi-arch image from `/Users/bpafoshizle/github/local/discord-harness`:

   ```bash
   docker buildx build --platform linux/arm64,linux/amd64 \
     -t ghcr.io/bpafoshizle/discord-harness:latest --push .
   ```

3. Create the per-namespace `discord-harness-env` secrets:

   ```bash
   envsubst < kube/discord-bots/secrets-template.yaml | kubectl apply -f -
   ```

4. Roll out the replacements (replaces existing `Deployment/egroup-bot` and `Deployment/fwm-bot` in-place):

   ```bash
   kubectl apply -f kube/discord-bots/egroup-deployment.yaml
   kubectl apply -f kube/discord-bots/fwm-deployment.yaml
   kubectl -n egroup-bot rollout status deploy/egroup-bot
   kubectl -n fwm-bot rollout status deploy/fwm-bot
   ```
