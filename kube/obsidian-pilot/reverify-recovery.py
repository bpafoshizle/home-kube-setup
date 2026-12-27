#!/usr/bin/env python3
"""Read-only artifact verification in pinned Cortex runtime; no app/source mount.

Requires the approved recovery preflight scope. Failures retain exact objects for
inspection, with no retry, source mount, application release or lease stealing.
"""
import importlib.util
import json
from pathlib import Path
import sys
import uuid

FOLDER = Path(__file__).resolve().parent
ROOT = FOLDER.parents[1]
NAMESPACE = "obsidian-pilot"


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def main():
    if sys.flags.optimize or sys.argv[1:] != ["--approved-recovery-preflight"]:
        raise RuntimeError("RECOVERY_REVERIFY_REFUSED")
    capture = load("capture", FOLDER / "capture-recovery.py")
    runner = load("runner", FOLDER / "check-offline-cortex.py")
    client = capture.Client()
    source = (ROOT / "ansible/files/check-obsidian-pilot-cortex-offline.py").read_text()
    runner.cluster_idle()
    runner.worker_checks(source)
    assert not client.get("-n", NAMESPACE, "get", "leases")["items"]
    claim = client.get("-n", NAMESPACE, "get", "pvc", "recovery-captures")
    assert claim["metadata"]["uid"] == "3d064d65-9769-4344-b5f7-52d84bb865e0"
    assert claim["status"]["phase"] == "Bound"
    volume = client.get("get", "pv", claim["spec"]["volumeName"])
    assert volume["spec"]["persistentVolumeReclaimPolicy"] == "Retain"
    assert volume["spec"]["claimRef"]["uid"] == claim["metadata"]["uid"]
    assert volume["spec"]["nfs"] == {"server": "lynott", "path":
        "/volume1/kubedata1/obsidian-pilot-recovery-captures-pvc-3d064d65-9769-4344-b5f7-52d84bb865e0"}
    name = "recovery-reverify-" + uuid.uuid4().hex[:12]
    cm = client.create({"apiVersion": "v1", "kind": "ConfigMap", "immutable": True,
        "metadata": {"name": name, "namespace": NAMESPACE}, "data": {
            filename: (FOLDER / filename).read_text() for filename in
            ["reverify-recovery.mjs", "backup-archive.mjs"]}})
    job = client.create({"apiVersion": "batch/v1", "kind": "Job",
        "metadata": {"name": name, "namespace": NAMESPACE}, "spec": {
            "backoffLimit": 0, "activeDeadlineSeconds": 180, "template": {"spec": {
                "restartPolicy": "Never", "automountServiceAccountToken": False,
                "nodeSelector": {"kubernetes.io/arch": "arm64", "kubernetes.io/hostname": "bletchley002"},
                "schedulingGates": [{"name": "home-kube/manual-owner-release"}],
                "securityContext": {"runAsUser": 1000, "runAsGroup": 1000, "runAsNonRoot": True,
                    "supplementalGroups": [0], "seccompProfile": {"type": "RuntimeDefault"}},
                "containers": [{"name": "verify", "image":
                    "ghcr.io/aliasunder/vault-cortex@sha256:2ad32d433956fa96764ca6afffee9470ec4f1cd51dcb734615f52b121be8b0e5",
                    "command": ["node", "/plan/reverify-recovery.mjs"], "env": [{"name": "NODE_NAME",
                        "valueFrom": {"fieldRef": {"fieldPath": "spec.nodeName"}}}],
                    "securityContext": {"allowPrivilegeEscalation": False, "readOnlyRootFilesystem": True,
                        "capabilities": {"drop": ["ALL"]}},
                    "resources": {"requests": {"cpu": "200m", "memory": "512Mi"},
                        "limits": {"cpu": "1", "memory": "1Gi"}},
                    "volumeMounts": [{"name": "archive", "mountPath": "/backups", "readOnly": True},
                        {"name": "key", "mountPath": "/key", "readOnly": True},
                        {"name": "plan", "mountPath": "/plan", "readOnly": True},
                        {"name": "workspace", "mountPath": "/workspace"}]}],
                "volumes": [{"name": "archive", "persistentVolumeClaim": {
                    "claimName": "recovery-captures", "readOnly": True}},
                    {"name": "key", "secret": {"secretName": "recovery-capture-key", "defaultMode": 0o440}},
                    {"name": "plan", "configMap": {"name": name}},
                    {"name": "workspace", "emptyDir": {"medium": "Memory", "sizeLimit": "128Mi"}}]}}}})
    pod = capture.wait_for(lambda: client.get("-n", NAMESPACE, "get", "pods", "-l", "job-name=" + name),
                           lambda value: len(value["items"]) == 1, 30)["items"][0]
    assert pod["metadata"]["ownerReferences"][0]["uid"] == job["metadata"]["uid"]
    assert not pod["spec"].get("nodeName")
    assert pod["spec"]["schedulingGates"] == [{"name": "home-kube/manual-owner-release"}]
    runner.cluster_idle()
    runner.worker_checks(source)
    client.patch("pod", pod["metadata"]["name"], [
        {"op": "test", "path": "/metadata/uid", "value": pod["metadata"]["uid"]},
        {"op": "test", "path": "/metadata/resourceVersion", "value": pod["metadata"]["resourceVersion"]},
        {"op": "test", "path": "/spec/schedulingGates", "value": pod["spec"]["schedulingGates"]},
        {"op": "remove", "path": "/spec/schedulingGates"}], NAMESPACE)
    print(json.dumps({"verificationPodUID": pod["metadata"]["uid"], "job": name,
        "originalStateMounted": False}), flush=True)
    finished = capture.wait_for(lambda: client.get("-n", NAMESPACE, "get", "pod", pod["metadata"]["name"]),
                                lambda value: value["status"]["phase"] in ["Succeeded", "Failed"], 210)
    assert finished["metadata"]["uid"] == pod["metadata"]["uid"]
    assert finished["spec"]["nodeName"] == "bletchley002"
    assert finished["status"]["phase"] == "Succeeded"
    statuses = finished["status"]["containerStatuses"]
    assert len(statuses) == 1 and statuses[0]["state"]["terminated"]["exitCode"] == 0
    report = json.loads(client.call("-n", NAMESPACE, "logs", pod["metadata"]["name"]))
    assert report["artifactAuthenticated"] is True and report["plaintextRamCopiesRemoved"] is True
    print(json.dumps(report), flush=True)
    client.delete_uid("/apis/batch/v1/namespaces/" + NAMESPACE + "/jobs/" + name, job["metadata"]["uid"])
    capture.wait_for(lambda: client.get("-n", NAMESPACE, "get", "pods", "-l", "job-name=" + name),
                     lambda value: not value["items"], 60)
    client.delete_uid("/api/v1/namespaces/" + NAMESPACE + "/configmaps/" + name, cm["metadata"]["uid"])
    runner.cluster_idle()
    runner.worker_checks(source)
    print("REVERIFY_COMPLETE; app remains offline; verification objects removed")


if __name__ == "__main__":
    try:
        main()
    except Exception:
        raise SystemExit("RECOVERY_REVERIFY_REFUSED; preserve objects and keep application offline")
