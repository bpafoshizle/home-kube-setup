#!/usr/bin/env python3
"""Exceptional same-worker exact-UID restart; endpoint remains separately held.

No normal-maintenance proof bypass, force scheduling, rollback or automatic retry.
Failure retains the exact candidate/transaction and denies Service access.
"""
import base64
import datetime
import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import uuid

FOLDER = Path(__file__).resolve().parent
ROOT = FOLDER.parents[1]
NS = "obsidian-pilot"


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def healthy(client):
    node = client.get("get", "node", "bletchley002")
    assert not node["metadata"].get("deletionTimestamp") and not node["spec"].get("unschedulable", False)
    conditions = {c["type"]: c["status"] for c in node["status"]["conditions"]}
    assert conditions["Ready"] == "True"
    assert all(conditions.get(name) == "False" for name in ["MemoryPressure", "DiskPressure", "PIDPressure"])


def main():
    if sys.flags.optimize or len(sys.argv) != 3 or sys.argv[1] != "--approved-same-worker-restart":
        raise RuntimeError("RECOVERED_RESTART_REFUSED")
    capture = load("capture", FOLDER / "capture-recovery.py")
    runner = load("runner", FOLDER / "check-offline-cortex.py")
    recovery = load("recovery", FOLDER / "recover-original-state.py")
    client = capture.Client()
    private = ROOT / "sensitive/obsidian-pilot"
    proof_path = Path(sys.argv[2]).resolve()
    assert proof_path.parent == private and proof_path.name.startswith("reconciliation-")
    stored = json.loads(capture.private_file(proof_path))
    observed = datetime.datetime.fromisoformat(stored["observedAt"])
    age = (datetime.datetime.now(datetime.timezone.utc) - observed).total_seconds()
    assert 0 <= age < 600 and stored["auditObjectsRemoved"] is True
    report = stored["report"]
    assert report["visibleNotes"] == 100 and report["documents"] == 218 and report["deleted"] == 0
    for key in ["currentCredentialsMatchSettings", "queueEmpty", "localRemoteRevisionInventoriesMatch",
                "remoteStable", "physicalPathsSizesAndContentMatch", "conflictsAbsent", "sourceTreesUnchanged"]:
        assert report[key] is True
    source = (ROOT / "ansible/files/check-obsidian-pilot-cortex-offline.py").read_text()
    runner.cluster_idle(); runner.worker_checks(source); healthy(client)
    assert not client.get("-n", NS, "get", "leases")["items"]
    capture.source_pv_unarmed(client.get("get", "pv", "obsidian-pilot-cortex"))
    key = capture.private_file(private / "recovery-key.bin")
    secret = client.get("-n", NS, "get", "secret", "recovery-capture-key")
    assert secret.get("immutable") is True and base64.b64decode(secret["data"]["key.bin"]) == key
    application = json.loads(capture.private_file(private / "application.json"))
    token = client.get("-n", NS, "get", "secret", "cortex-auth")
    assert base64.b64decode(token["data"]["token"]).decode() == application["mcpToken"]
    name = "controlled-restart-" + uuid.uuid4().hex[:12]
    lease = client.create({"apiVersion": "coordination.k8s.io/v1", "kind": "Lease", "metadata": {
        "name": "obsidian-pilot-recovery-capture", "namespace": NS,
        "annotations": {"home-kube/recovery-phase": "controlled-application-restart"}},
        "spec": {"holderIdentity": name, "leaseDurationSeconds": 1200,
            "acquireTime": datetime.datetime.now(datetime.timezone.utc).isoformat()}})
    cm = client.create({"apiVersion": "v1", "kind": "ConfigMap", "metadata": {"name": name, "namespace": NS},
        "data": {"mount-proof.json": "{}", **{file: (FOLDER / file).read_text() for file in
            ["restart-premount.mjs", "reconcile-preflight.mjs"]}}})
    path = FOLDER / "pilot-values.yaml"
    text = path.read_text()
    assert text.count("recoveryProofConfigMap: ''") == 1
    values = capture.yaml.safe_load(text)
    assert values["maintenanceHold"] is True and values["accessHold"] is True and values["cortex"]["readOnly"] is True
    path.write_text(text.replace("recoveryProofConfigMap: ''", "recoveryProofConfigMap: " + name))
    helm = ["helm", "--kube-context", "kubernetes-admin@kubernetes"]
    rendered = subprocess.run(helm + ["template", NS, str(FOLDER / "chart"), "-n", NS, "-f", str(path)],
                              capture_output=True, text=True, check=True).stdout
    resources = list(capture.yaml.safe_load_all(rendered))
    desired = next(v for v in resources if v["kind"] == "Deployment")
    assert desired["spec"]["replicas"] == 0 and desired["spec"]["template"]["spec"]["initContainers"][0]["name"] == "recovery-premount"
    service = next(v for v in resources if v["kind"] == "Service")
    assert service["spec"]["selector"]["home-kube/access-approved"] == "true"
    validation = subprocess.run(client.args + ["-n", NS, "apply", "--dry-run=server", "-f", "-"],
                                input=rendered, capture_output=True, text=True)
    assert validation.returncode == 0
    subprocess.run(helm + ["upgrade", NS, str(FOLDER / "chart"), "-n", NS, "-f", str(path),
                           "--wait", "--timeout", "120s"], capture_output=True, text=True, check=True, timeout=150)
    runner.cluster_idle(); runner.worker_checks(source); healthy(client)
    deployment = client.get("-n", NS, "get", "deployment", NS)
    client.patch("deployment", NS, [
        {"op": "test", "path": "/metadata/uid", "value": deployment["metadata"]["uid"]},
        {"op": "test", "path": "/metadata/resourceVersion", "value": deployment["metadata"]["resourceVersion"]},
        {"op": "test", "path": "/spec/replicas", "value": 0},
        {"op": "replace", "path": "/spec/replicas", "value": 1}], NS)
    pod = capture.wait_for(lambda: client.get("-n", NS, "get", "pods", "-l", "app.kubernetes.io/instance=" + NS),
        lambda v: len(v["items"]) == 1, 60)["items"][0]
    uid = pod["metadata"]["uid"]
    assert not pod["spec"].get("nodeName") and pod["spec"]["schedulingGates"] == [{"name": "home-kube/manual-owner-release"}]
    rs = client.get("-n", NS, "get", "replicaset", pod["metadata"]["ownerReferences"][0]["name"])
    assert rs["metadata"]["uid"] == pod["metadata"]["ownerReferences"][0]["uid"]
    assert rs["metadata"]["ownerReferences"][0]["uid"] == deployment["metadata"]["uid"]
    for current in client.get("-n", NS, "get", "pods")["items"]:
        consumes = any(v.get("persistentVolumeClaim", {}).get("claimName") in ["vault", "livesync-state", "cortex-state"]
                       for v in current["spec"].get("volumes", []))
        if consumes and current["status"]["phase"] not in ["Succeeded", "Failed"]:
            assert current["metadata"]["uid"] == uid
    runner.worker_checks(source); healthy(client)
    capture.source_pv_unarmed(client.get("get", "pv", "obsidian-pilot-cortex"))
    owner = client.get("-n", NS, "get", "configmap", "obsidian-pilot-owner")
    client.patch("configmap", "obsidian-pilot-owner", [
        {"op": "test", "path": "/metadata/resourceVersion", "value": owner["metadata"]["resourceVersion"]},
        {"op": "test", "path": "/data/release.json", "value": owner["data"]["release.json"]},
        {"op": "replace", "path": "/data/release.json", "value": json.dumps({"vault": NS, "podUID": uid,
            "node": "bletchley002", "exceptionalRecoveryTransaction": name})}], NS)
    client.patch("pod", pod["metadata"]["name"], [
        {"op": "test", "path": "/metadata/uid", "value": uid},
        {"op": "test", "path": "/metadata/resourceVersion", "value": pod["metadata"]["resourceVersion"]},
        {"op": "test", "path": "/spec/schedulingGates", "value": pod["spec"]["schedulingGates"]},
        {"op": "remove", "path": "/spec/schedulingGates"}], NS)
    print(json.dumps({"transaction": name, "applicationPod": pod["metadata"]["name"], "podUID": uid,
        "sameWorker": "bletchley002", "endpointHeld": True}), flush=True)
    capture.wait_for(lambda: client.get("-n", NS, "get", "pod", pod["metadata"]["name"]),
        lambda v: v["spec"].get("nodeName") == "bletchley002" and any("running" in c["state"] for c in
            v["status"].get("initContainerStatuses", [])), 180)
    proof = recovery.independent_proof(runner, source, uid)
    proof.update({"approved": True, "podUID": uid, "node": "bletchley002", "transaction": name,
        "lunUUID": "9a583351-01a2-45f5-abed-b38a476594dd", "filesystemUUID": "256f8624-4e9c-45eb-95de-9103c3c955fe",
        "vaultTreeSHA256": report["vaultTreeSHA256"], "syncTreeSHA256": report["syncTreeSHA256"],
        "observedAt": datetime.datetime.now(datetime.timezone.utc).isoformat()})
    client.patch("configmap", name, [{"op": "test", "path": "/metadata/uid", "value": cm["metadata"]["uid"]},
        {"op": "test", "path": "/data/mount-proof.json", "value": "{}"},
        {"op": "replace", "path": "/data/mount-proof.json", "value": json.dumps(proof)}], NS)
    ready = capture.wait_for(lambda: client.get("-n", NS, "get", "pod", pod["metadata"]["name"]),
        lambda v: len(v["status"].get("containerStatuses", [])) == 2 and
            all(c.get("ready") is True for c in v["status"]["containerStatuses"]), 360)
    assert ready["metadata"]["uid"] == uid and all(c["restartCount"] == 0 for c in ready["status"]["containerStatuses"])
    assert ready["status"]["initContainerStatuses"][0]["state"]["terminated"]["exitCode"] == 0
    assert client.get("-n", NS, "get", "service", NS)["spec"]["selector"]["home-kube/access-approved"] == "true"
    assert ready["metadata"]["labels"].get("home-kube/access-approved") != "true"
    receipt = {"transaction": name, "podName": pod["metadata"]["name"], "podUID": uid,
        "leaseUID": lease["metadata"]["uid"], "proofConfigMapUID": cm["metadata"]["uid"],
        "noteContentInventorySHA256": report["noteContentInventorySHA256"], "endpointHeld": True,
        "observedAt": datetime.datetime.now(datetime.timezone.utc).isoformat()}
    capture.exclusive_private_file(private / ("restart-" + uid + ".json"), json.dumps(receipt).encode())
    print(json.dumps({**receipt, "bothApplicationsReady": True, "zeroRestarts": True,
        "cortexReadOnly": True, "independentPremountProofAndOriginalDBChecksPassed": True}), flush=True)


if __name__ == "__main__":
    try:
        main()
    except Exception:
        raise SystemExit("RECOVERED_RESTART_REFUSED; keep endpoint held and investigate exact candidate/transaction; no retry")
