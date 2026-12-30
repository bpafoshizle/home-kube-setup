# `blood-scribe` (Pure-Blood Multi-Speaker Transcription Engine)

Kubernetes manifests for the standalone, Discord-agnostic [`blood-scribe`](https://github.com/bpafoshizle/blood-scribe) engine (`ghcr.io/bpafoshizle/blood-scribe:latest`) running with embedded pure-Blood **`blood-stt`** (Apache-2.0) on the home Raspberry Pi cluster.

## Architecture

- **Binary & Image:** Compiled with Blood `0.0.26` (`BLOOD_CPU=generic`, `SDOT=false` for Raspberry Pi 4 Cortex-A72 ARMv8.0-A safety), ~1.7 MB native ELF binary inside a minimal `ubuntu:24.04` runtime image (`libopus0`, `libcurl4t64`, `ca-certificates`).
- **STT Backend (MVP on Pi 4):** `STT_BACKEND=blood_stt` using Telegram's Apache-2.0 **TinyASR** English pack (`en-es-it-pt.tzf.gz`, 30 MB) + **Silero VAD** (`silero_vad.onnx.gz`, 1.9 MB), downloaded and SHA-256 verified by the `fetch-models` `initContainer` into an `emptyDir` mounted read-only at `/models`. Runs in ~89 MB peak RSS on Pi 4 with zero Python, zero C++ ML runtime, and zero cloud API keys.
- **Pi 5 8GB Cutover Path:** Once `hardware=pi5` nodes join, add `nodeSelector: { hardware: pi5 }`, switch to a native ARMv8.2-A (`SDOT=true`) build, and swap `/models/...` to a `Parakeet TDT 0.6B` or `Cohere Transcribe 2 Nano` GGUF file.
- **In-Cluster Service:** `blood-scribe.blood-scribe.svc.cluster.local:7474` (`ClusterIP`, length-prefixed TCP wire protocol protected by `BLOOD_SCRIBE_AUTH_TOKEN`).

## Deployment

```bash
# 1. Create namespace
kubectl apply -f kube/blood-scribe/namespace.yaml

# 2. Ensure GHCR pull secret (`ghcr-blood-scribe`) and shared auth secret (`blood-scribe-env`) exist
#    (see secrets-template.yaml — never commit token values)

# 3. Deploy blood-scribe Deployment + ClusterIP Service
kubectl apply -f kube/blood-scribe/deployment.yaml
kubectl -n blood-scribe rollout status deploy/blood-scribe

# 4. Inspect logs
kubectl -n blood-scribe logs deploy/blood-scribe --tail=50
```
