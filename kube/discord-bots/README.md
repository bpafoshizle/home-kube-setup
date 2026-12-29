# Discord Bots (`discord-harness`)

Kubernetes manifests for `egroup-bot` and `fwm-bot` running the shared TypeScript `discord-harness` image (`ghcr.io/bpafoshizle/discord-harness:latest`).

See [docs/kube/DISCORD_BOTS.md](../../docs/kube/DISCORD_BOTS.md) for full architecture, slash commands, and operations notes, and [docs/kube/POSTGRESQL_ISCSI.md](../../docs/kube/POSTGRESQL_ISCSI.md) for the backing PostgreSQL setup.

## Deployment

1. Ensure the `egroup_bot` and `fwm_bot` databases exist on `postgresql-0` (schema migrates automatically on bot boot).
2. Create or update per-namespace `discord-harness-env` secrets:
   ```bash
   envsubst < kube/discord-bots/secrets-template.yaml | kubectl apply -f -
   ```
3. Apply deployments:
   ```bash
   kubectl apply -f kube/discord-bots/egroup-deployment.yaml
   kubectl apply -f kube/discord-bots/fwm-deployment.yaml
   kubectl -n egroup-bot rollout status deploy/egroup-bot
   kubectl -n fwm-bot rollout status deploy/fwm-bot
   ```
