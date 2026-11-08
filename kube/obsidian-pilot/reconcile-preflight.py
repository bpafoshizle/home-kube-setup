#!/usr/bin/env python3
"""Fresh read-only sync reconciliation audit. Never starts replication or apps."""
import datetime
import importlib.util
import json
from pathlib import Path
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


def manifest(capture, name):
    value = capture.job_manifest(name, name)
    spec = value["spec"]["template"]["spec"]
    spec.pop("initContainers")
    container = spec["containers"][0]
    container["name"] = "audit"
    container["command"] = ["node", "/plan/reconcile-preflight.mjs"]
    allowed = {"vault", "sync", "plan", "workspace"}
    container["volumeMounts"] = [m for m in container["volumeMounts"] if m["name"] in allowed]
    container["volumeMounts"].append({"name": "credentials", "mountPath": "/credentials", "readOnly": True})
    spec["volumes"] = [v for v in spec["volumes"] if v["name"] in allowed]
    spec["volumes"].append({"name": "credentials", "secret": {
        "secretName": "livesync-bootstrap", "defaultMode": 0o440}})
    value["spec"]["template"]["metadata"]["labels"]["app.kubernetes.io/component"] = "readonly-reconciliation-audit"
    return value


def main():
    if sys.flags.optimize or sys.argv[1:] != ["--approved-recovery-preflight"]:
        raise RuntimeError("SYNC_RECONCILIATION_REFUSED")
    capture = load("capture", FOLDER / "capture-recovery.py")
    runner = load("runner", FOLDER / "check-offline-cortex.py")
    client = capture.Client()
    source = (ROOT / "ansible/files/check-obsidian-pilot-cortex-offline.py").read_text()
    runner.cluster_idle(); runner.worker_checks(source)
    assert not client.get("-n", NS, "get", "leases")["items"]
    name = "reconcile-audit-" + uuid.uuid4().hex[:12]
    lease = client.create({"apiVersion": "coordination.k8s.io/v1", "kind": "Lease", "metadata": {
        "name": "obsidian-pilot-recovery-capture", "namespace": NS,
        "annotations": {"home-kube/recovery-phase": "readonly-reconciliation-audit"}},
        "spec": {"holderIdentity": name, "leaseDurationSeconds": 600,
            "acquireTime": datetime.datetime.now(datetime.timezone.utc).isoformat()}})
    cm = client.create({"apiVersion": "v1", "kind": "ConfigMap", "immutable": True,
        "metadata": {"name": name, "namespace": NS}, "data": {
            "reconcile-preflight.mjs": (FOLDER / "reconcile-preflight.mjs").read_text()}})
    job = client.create(manifest(capture, name))
    pod = capture.wait_for(lambda: client.get("-n", NS, "get", "pods", "-l", "job-name=" + name),
        lambda value: len(value["items"]) == 1, 30)["items"][0]
    assert pod["metadata"]["ownerReferences"][0]["uid"] == job["metadata"]["uid"]
    uid = pod["metadata"]["uid"]
    assert not pod["spec"].get("nodeName") and pod["spec"]["schedulingGates"] == [{"name": "home-kube/manual-owner-release"}]
    capture.application_held(client, uid); runner.worker_checks(source)
    client.patch("pod", pod["metadata"]["name"], [
        {"op": "test", "path": "/metadata/uid", "value": uid},
        {"op": "test", "path": "/metadata/resourceVersion", "value": pod["metadata"]["resourceVersion"]},
        {"op": "test", "path": "/spec/schedulingGates", "value": pod["spec"]["schedulingGates"]},
        {"op": "remove", "path": "/spec/schedulingGates"}], NS)
    print(json.dumps({"auditJob": name, "auditPodUID": uid, "readOnlySources": True}), flush=True)
    finished = capture.wait_for(lambda: client.get("-n", NS, "get", "pod", pod["metadata"]["name"]),
        lambda value: value["status"]["phase"] in ["Succeeded", "Failed"], 300)
    assert finished["metadata"]["uid"] == uid and finished["spec"]["nodeName"] == "bletchley002"
    assert finished["status"]["phase"] == "Succeeded"
    statuses = finished["status"]["containerStatuses"]
    assert len(statuses) == 1 and statuses[0]["state"]["terminated"]["exitCode"] == 0
    report = json.loads(client.call("-n", NS, "logs", pod["metadata"]["name"]))
    assert report["localRemoteRevisionInventoriesMatch"] is True and report["sourceTreesUnchanged"] is True
    print(json.dumps(report), flush=True)
    client.delete_uid("/apis/batch/v1/namespaces/" + NS + "/jobs/" + name, job["metadata"]["uid"])
    capture.wait_for(lambda: client.get("-n", NS, "get", "pods", "-l", "job-name=" + name),
        lambda value: not value["items"], 60)
    runner.worker_checks(source); runner.cluster_idle()
    client.delete_uid("/api/v1/namespaces/" + NS + "/configmaps/" + name, cm["metadata"]["uid"])
    client.delete_uid("/apis/coordination.k8s.io/v1/namespaces/" + NS + "/leases/obsidian-pilot-recovery-capture", lease["metadata"]["uid"])
    proof_path = ROOT / "sensitive/obsidian-pilot" / ("reconciliation-" + uid + ".json")
    capture.exclusive_private_file(proof_path, json.dumps({"observedAt":
        datetime.datetime.now(datetime.timezone.utc).isoformat(), "report": report,
        "auditObjectsRemoved": True}).encode())
    print(json.dumps({"protectedReconciliationProof": str(proof_path.relative_to(ROOT))}), flush=True)
    print("SYNC_RECONCILIATION_AUDIT_COMPLETE; no replication/app started; exact objects cleaned; workers idle")


if __name__ == "__main__":
    try:
        main()
    except Exception:
        raise SystemExit("SYNC_RECONCILIATION_REFUSED; keep application offline and preserve exact audit objects")
