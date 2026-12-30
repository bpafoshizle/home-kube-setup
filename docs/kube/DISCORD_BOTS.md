# Discord Bots (`discord-harness`)

Production deployment notes for **`egroup-bot`** and **`fwm-bot`**, powered by the shared TypeScript [`discord-harness`](https://github.com/bpafoshizle/discord-harness) container image (`ghcr.io/bpafoshizle/discord-harness:latest`).

## Instances

| Bot | Discord Identity | Namespace | `BOT_ID` | Database | Guilds |
| :--- | :--- | :--- | :--- | :--- | :--- |
| Egroup Bot | `Egroup Bot#8005` | `egroup-bot` | `egroup` | `egroup_bot` | `eGroup` |
| FWM Bot | `FWM Bot#2081` | `fwm-bot` | `fwm` | `fwm_bot` | `FWM Gaming`, `bpafoshizle` |

## Architecture

- **Runtime**: Node 22 + Vercel AI SDK (`ai`) + `discord.js` (outbound Gateway WebSocket — no public HTTP ingress required).
- **Models & Tools**:
  - Primary model: **Ollama Cloud `glm-5.4`** (`https://ollama.com/v1` via `@ai-sdk/openai-compatible`).
  - Web search & URL fetch: **Ollama Cloud** (`/api/web_search`, `/api/web_fetch`, sharing `OLLAMA_API_KEY`).
  - X (Twitter) search & post TLDRs: **xAI `grok-4.7`** (`reasoningEffort: "low"`, native server-side `xSearch`, auto-normalizes `fxtwitter`/`vxtwitter`/`fixupx` links).
  - Progressive-disclosure **Agent Skills** (`skills/*/SKILL.md` + `scripts/`, `references/`, `assets/`).
- **Conversation & Memory**:
  - **Discord Threads**: Fetches thread starter message + last 24 thread messages directly from Discord's API (including unmentioned human side discussion), falling back to PostgreSQL if unavailable.
  - **Channel Reply Chains & DMs**: Walks Discord reply references to the root message ID; persists turns in PostgreSQL (`messages`) and injects replied-to text/URLs/images.
  - **Long-Term Memory**: Scoped `user` / `guild` / `channel` facts in PostgreSQL (`memories`) with `tsvector` GIN full-text search (no external embedding calls).
- **Database Connection**: In-cluster DNS `postgresql.postgresql.svc.cluster.local:5432` (backed by Synology iSCSI; see [POSTGRESQL_ISCSI.md](POSTGRESQL_ISCSI.md)).
- **Probes & Rollout**: `:8080/healthz` (liveness) and `:8080/readyz` (verifies Discord Gateway ready + Postgres `SELECT 1`), `strategy: Recreate`, `128Mi` request / `384Mi` limit.

## Slash Commands

Slash commands auto-sync to every guild each bot belongs to on startup (and on `GuildCreate`):

- `/ping` — deterministic bot + PostgreSQL connectivity/latency check
- `/skills` — lists loaded Agent Skills and availability
- `/memory list` / `/memory forget` — inspect or delete saved memories
- `/ask` — slash-command prompt to the agent
- `/record start` / `/record stop` / `/record status` — opt-in DAVE E2EE voice transcription (enabled on `fwm-bot`; posts a visible recording consent notice, streams per-speaker Opus frames to `blood-scribe.blood-scribe.svc.cluster.local:7474`, attaches Obsidian-ready Markdown, and persists to `voice_transcripts` in PostgreSQL)

## Secrets & Manifests

Manifests live in [`kube/discord-bots/`](../../kube/discord-bots/):

- `egroup-deployment.yaml` / `fwm-deployment.yaml`
- `secrets-template.yaml` (creates `discord-harness-env` with `DISCORD_TOKEN`, `DATABASE_URL`, `OLLAMA_API_KEY`, `XAI_API_KEY`, plus optional `VOICE_AUTH_TOKEN` when `VOICE_ENABLED=true`; `DISCORD_GUILD_ID` is optional)
- Voice transcription engine manifests: [`kube/blood-scribe/`](../blood-scribe/) (`blood-scribe` namespace, `blood-scribe-env` secret carrying `BLOOD_SCRIBE_AUTH_TOKEN`, `ghcr-blood-scribe` pull secret)
- Image pull secrets: `egroup-bot/ghcr-egroup-bot` and `fwm-bot/ghcr-fwm-bot`

## Operations

```bash
# Check pod status and logs
kubectl -n egroup-bot get pods -o wide
kubectl -n fwm-bot get pods -o wide
kubectl -n egroup-bot logs deploy/egroup-bot --tail=50
kubectl -n fwm-bot logs deploy/fwm-bot --tail=50

# Verify readiness endpoint inside a pod
kubectl -n egroup-bot exec deploy/egroup-bot -- curl -s http://127.0.0.1:8080/readyz

# Pull latest image after a CI build on bpafoshizle/discord-harness main
kubectl -n egroup-bot rollout restart deploy/egroup-bot
kubectl -n fwm-bot rollout restart deploy/fwm-bot
```
