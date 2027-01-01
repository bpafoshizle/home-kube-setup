# Cortex / LiveSync guard experiment

These derived images are for disposable fixtures only. The guarded Cortex
endpoint requires a synthetic vault marker and refuses a connection
outside the disposable CouchDB fixture. The live CronJob and both runtime
enablement flags remain off.

The overlays patch exact, hash-checked Cortex and LiveSync artifacts. The
two runtimes open the same lock file and use Linux `flock` on the inherited
open file description. LiveSync's filesystem mutation methods and Cortex's
vault write helpers participate. The scoped Cortex endpoint holds the lock
and compares exact local and remote note bytes to the requested revision.
It then uses LiveSync's `putDBEntryWithLiveBaseRevision` to commit at
CouchDB's document revision, leaving LiveSync to materialize the change.
It uses a separate bearer and has no source mutation, delete or move capability.

From this directory, build and run the isolated fixture:

```sh
docker build --platform linux/arm64 -f Cortex.Dockerfile -t llm-wiki-cortex-guard:synthetic .
docker build --platform linux/arm64 -f LiveSync.Dockerfile -t llm-wiki-livesync-guard:synthetic .
node verify-replication.mjs --pending-remote
```

The test uses two LiveSync CLI peers, an internal Docker network, a disposable
CouchDB and a separate Cortex bearer. It checks that LiveSync waits on the
shared lock, a colliding create is refused, and a fresh conditional write
replicates. It also verifies that unpublished local edits and remotely
committed edits waiting for materialization block a write. Another process
commits inside the read-to-PUT window; CouchDB refuses the stale write.
After dropping a successful commit response, verification confirms the
same bytes and revision and no duplicate write.

Add `--ollama` and provide the Ollama API key through stdin from a credential
store to feed the fixture with a GLM-5.4 proposal. Pass `--model <Ollama Cloud
model ID>` to test another model explicitly. Only hard-coded fictional
source text and an excerpt go to the configured Cloud provider; the key is
not passed to Docker. The default run uses fixed fixture text and never calls
Ollama.

Production rollout requires an explicitly qualified pair of images and a
shared local lock mount for Cortex and the only LiveSync filesystem writer.
Preserve the live backup's exact owner, image and mount checks when qualifying
that pair. Provision the scoped CouchDB and curation credentials separately;
the job itself needs only its guarded Cortex bearer and the model credential.
Do not deploy the fixture images to the live vault or enable the CronJob on
the strength of the standalone test.
