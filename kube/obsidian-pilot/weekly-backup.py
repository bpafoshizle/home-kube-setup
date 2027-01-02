#!/usr/bin/env python3
"""Opt-in, same-worker weekly maintenance for a separate synthetic scoped pilot."""
import argparse
import codecs
import concurrent.futures
import datetime as dt
import json
import os
from pathlib import Path
import re
import shlex
import subprocess
import tempfile
import time
import uuid

HERE = Path(__file__).resolve().parent
GATE = [{"name": "home-kube/manual-owner-release"}]
ACCESS = "home-kube/access-approved"
SCOPED_NFS = "ghcr.io/vrtmrz/livesync-cli@sha256:cf9c28ca544e5e84e8825185a81032559c5503ad812c6cd66be4a714bca78a4f"
SCOPED_BLOCK = "ghcr.io/vrtmrz/livesync-cli@sha256:485ebd05685a37084059cd4105e074fb5d9391fadc9f41ed99fe12bfb2e993cb"
NORMAL = ["nosuid", "nodev", "noexec"]
READ_ONLY = ["ro", "noload", *NORMAL]
APPS = {"livesync", "cortex"}
SOURCES = ("vault", "sync", "cortex")


def demand(condition):
    if not condition:
        raise RuntimeError("WEEKLY_BACKUP_REFUSED")


def now():
    return dt.datetime.now(dt.timezone.utc)


def uid(obj):
    return obj["metadata"]["uid"]


def stamp(obj):
    return [test("/metadata/uid", uid(obj)), test("/metadata/resourceVersion", obj["metadata"]["resourceVersion"])]


def test(path, value):
    return {"op": "test", "path": path, "value": value}


def replace(path, value):
    return {"op": "replace", "path": path, "value": value}


def command(args, payload=None, timeout=30):
    run = subprocess.run(args, input=payload, capture_output=True, text=True, timeout=timeout)
    demand(run.returncode == 0)
    return run.stdout


def wait(read, matches, seconds):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        result = read()
        if matches(result):
            return result
        time.sleep(1)
    raise RuntimeError("WEEKLY_BACKUP_TIMEOUT")


def statuses(pod):
    return {c["name"]: c for c in pod.get("status", {}).get("containerStatuses", [])}


def normalized_probe(container, name):
    probe = container.get(name)
    if not probe or "httpGet" not in probe:
        return probe
    # New API servers default a Pod's probe protocol to HTTP1; the Deployment
    # template can still omit that field.
    return {**probe, "httpGet": {"protocol": "HTTP1", **probe["httpGet"]}}


def healthy_apps(pod):
    current = statuses(pod)
    return (not pod["metadata"].get("deletionTimestamp") and set(current) == APPS and
            all(c["ready"] and c["restartCount"] == 0 and "running" in c["state"] for c in current.values()))


def exact_exits(pod, original, containers, earliest):
    demand(uid(pod) == uid(original) and pod["spec"]["nodeName"] == original["spec"]["nodeName"])
    current = statuses(pod)
    if set(current) != containers or not all("terminated" in c["state"] for c in current.values()):
        return None
    exits = {}
    for name, status in current.items():
        end = status["state"]["terminated"]
        demand(status["restartCount"] == 0 and end["exitCode"] == 0 and not end.get("signal") and
               dt.datetime.fromisoformat(end["finishedAt"].replace("Z", "+00:00")) >= earliest)
        if containers == APPS:
            demand(end["containerID"] == statuses(original)[name]["containerID"])
        exits[name] = 0
    return exits


def overlap(left, right):
    return left == right or left.startswith(right.rstrip("/") + "/") or right.startswith(left.rstrip("/") + "/")


class WeeklyBackup:
    def __init__(self, config):
        self.config = config
        self.namespace = config["namespace"]
        self.name = config["deployment"]
        self.vault = config["vault"]
        self.scope = config.get("scope", "synthetic")
        self.cortex_read_only = config.get("cortexReadOnly", True)
        # The historical pilot is excluded before any API or SSH access.
        legacy_name = (self.namespace == self.vault and
                       re.fullmatch(r"obsidian-weekly-[a-z0-9-]+", self.namespace))
        live_name = (self.scope == "live" and self.namespace != "obsidian-pilot" and
                     not self.namespace.startswith("obsidian-weekly-") and
                     re.fullmatch(r"obsidian-[a-z0-9]+(?:-[a-z0-9]+)*", self.namespace) and
                     self.vault in (self.namespace, "obsidian-weekly-" + self.namespace[len("obsidian-"):]))
        demand((legacy_name or live_name) and self.name == self.namespace and
               config["keySecret"] != "recovery-capture-key" and
               self.scope in ("synthetic", "live") and type(self.cortex_read_only) is bool and
               (self.cortex_read_only or self.scope == "live"))
        self.workers = config["workers"]
        self.node = config["node"]
        keep = config.get("keep", 2)
        demand(self.node in self.workers and type(keep) is int and 2 <= keep <= 100)
        self.probe_image = config.get("kubernetesProbeImage")
        self.kube = ["kubectl", "--request-timeout=15s"]
        if self.probe_image:
            demand(config["context"] == "in-cluster" and re.fullmatch(
                r"[a-z0-9./-]+@sha256:[0-9a-f]{64}", self.probe_image))
        else:
            self.kube.append("--context=" + config["context"])
        self.tx = "weekly-" + uuid.uuid4().hex
        self.lease_name = self.name + "-recovery-capture"
        self.stage = "preflight"

    def call(self, *args, payload=None, cluster=False):
        prefix = [] if cluster else ["-n", self.namespace]
        return command(self.kube + prefix + list(args), json.dumps(payload) if payload is not None else None)

    def get(self, *args, **kwargs):
        raw = self.call("get", *args, "-o", "json", **kwargs)
        return json.loads(raw) if raw.strip() else None

    def create(self, kind, name, spec, api="v1", **fields):
        obj = {"apiVersion": api, "kind": kind, "metadata": {"name": name, "namespace": self.namespace}, **fields}
        if spec is not None:
            obj["spec"] = spec
        return json.loads(self.call("create", "-f", "-", "-o", "json", payload=obj))

    def patch(self, kind, obj, changes, cluster=False):
        return json.loads(self.call("patch", kind, obj["metadata"]["name"], "--type=json",
                                    "--patch-file=/dev/stdin", "-o", "json",
                                    payload=stamp(obj) + changes, cluster=cluster))

    def delete(self, obj, prefix="api/v1"):
        resource = {"Pod": "pods", "Lease": "leases", "ConfigMap": "configmaps"}[obj["kind"]]
        self.call("delete", "--raw", f"/{prefix}/namespaces/{self.namespace}/{resource}/{obj['metadata']['name']}",
                  "-f", "-", payload={"apiVersion": "v1", "kind": "DeleteOptions",
                                      "preconditions": {"uid": uid(obj)}})

    def event(self, **evidence):
        print(json.dumps({"transactionID": self.tx, "stage": self.stage, **evidence}), flush=True)

    def bindings(self):
        bindings = {}
        for role, pin in self.config["storage"].items():
            claim = self.get("pvc", pin["claim"])
            volume = self.get("pv", claim["spec"]["volumeName"], cluster=True)
            ref = volume["spec"]["claimRef"]
            demand(uid(claim) == pin["claimUID"] and uid(volume) == pin["pvUID"] and
                   claim["status"]["phase"] == volume["status"]["phase"] == "Bound" and
                   (ref["namespace"], ref["name"], ref["uid"]) == (self.namespace, pin["claim"], uid(claim)) and
                   volume["spec"]["persistentVolumeReclaimPolicy"] == "Retain")
            bindings[role] = (claim, volume)
        demand(set(bindings) == {*SOURCES, "destination"} and len({uid(v) for _, v in bindings.values()}) == 4)
        return bindings

    def verify_storage(self):
        self.initial_bindings = self.bindings()
        self.nfs = {}
        self.block = {}
        block_roles = ("sync", "cortex") if "iscsi" in self.initial_bindings["sync"][1]["spec"] else ("cortex",)
        for role in ("vault", "sync", "destination"):
            if role in block_roles:
                continue
            nfs = self.initial_bindings[role][1]["spec"]["nfs"]
            expected = self.config["storage"][role]["source"]
            demand(expected == nfs["server"] + ":" + nfs["path"] and not nfs.get("readOnly", False))
            self.nfs[role] = expected
        for role in block_roles:
            volume = self.initial_bindings[role][1]["spec"]
            iscsi = volume["iscsi"]
            pin = self.config["storage"][role]
            demand(pin["serial"] != "9a583351-01a2-45f5-abed-b38a476594dd" and
                   pin["filesystemUUID"] != "256f8624-4e9c-45eb-95de-9103c3c955fe")
            demand(iscsi == pin["iscsi"] and iscsi["fsType"] == "ext4" and
                   iscsi["chapAuthSession"] is True and iscsi["secretRef"]["namespace"] == self.namespace and
                   "obsidian-pilot" not in iscsi["iqn"] and not iscsi.get("portals") and
                   volume["mountOptions"] == NORMAL and not iscsi.get("readOnly", False))
            self.block[role] = {"iscsi": iscsi, "serial": pin["serial"], "fsUUID": pin["filesystemUUID"]}
        for field in ("serial", "fsUUID"):
            demand(len({block[field] for block in self.block.values()}) == len(self.block))
        demand(len({block["iscsi"]["secretRef"]["name"] for block in self.block.values()}) == len(self.block))
        self.check_aliases()

    def check_aliases(self):
        volumes = self.get("pv", cluster=True)["items"]
        for role, source in self.nfs.items():
            server, path = source.split(":", 1)
            for volume in volumes:
                other = volume["spec"].get("nfs")
                if other and uid(volume) != uid(self.initial_bindings[role][1]):
                    # Also compare paths regardless of server spelling, since
                    # a NAS DNS alias can designate the same export.
                    demand(not overlap(path, other["path"]))
        for role, block in self.block.items():
            for volume in volumes:
                other = volume["spec"].get("iscsi")
                if other and uid(volume) != uid(self.initial_bindings[role][1]):
                    demand(other["iqn"] != block["iscsi"]["iqn"])

    def deployment(self, replicas):
        obj = self.get("deployment", self.name)
        demand(uid(obj) == self.config["deploymentUID"] and not obj["metadata"].get("deletionTimestamp") and
               obj["spec"]["replicas"] == replicas)
        if hasattr(self, "deployment_spec"):
            demand({**obj["spec"], "replicas": 1} == self.deployment_spec)
        return obj

    def service(self):
        service = self.get("service", self.name)
        demand(service["spec"]["selector"] == {"app.kubernetes.io/instance": self.name, ACCESS: "true"} and
               service["spec"]["type"] == "ClusterIP")

    def consumers(self, allowed):
        for pod in self.get("pods")["items"]:
            claims = {v.get("persistentVolumeClaim", {}).get("claimName") for v in pod["spec"].get("volumes", [])}
            if claims & {self.claim(role) for role in (*SOURCES, "destination")}:
                demand(uid(pod) in allowed)

    def claim(self, role):
        return self.config["storage"][role]["claim"]

    def worker_check(self, owner=None, absent=None, read_only=False):
        nodes = self.get("nodes", cluster=True)["items"]
        demand(set(self.workers) == {n["metadata"]["name"] for n in nodes})
        selected, = [n for n in nodes if n["metadata"]["name"] == self.node]
        conditions = {c["type"]: c["status"] for c in selected["status"]["conditions"]}
        demand(not selected["metadata"].get("deletionTimestamp") and not selected["spec"].get("unschedulable") and
               selected["metadata"]["labels"]["kubernetes.io/arch"] == "arm64" and conditions["Ready"] == "True" and
               all(conditions[key] == "False" for key in ("DiskPressure", "MemoryPressure", "PIDPressure")))
        code = (HERE / "weekly-worker-probe.py").read_text()

        def inspect(item):
            name, host = item
            demand(re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_.@-]*", host))
            expected_owner = owner if name == self.node else None
            plan = {"node": name, "owner": expected_owner, "absentOwner": absent, "readOnly": read_only,
                    "block": {role: {**block, "pv": self.initial_bindings[role][1]["metadata"]["name"]}
                              for role, block in self.block.items()},
                    "nfs": [source for role, source in self.nfs.items() if role != "destination"],
                    "sourcePVs": [self.initial_bindings[role][1]["metadata"]["name"] for role in SOURCES]}
            if self.probe_image:
                report = self.probe_pod(name, plan, code)
            else:
                remote = "sudo -n python3 - " + shlex.quote(json.dumps(plan))
                report = json.loads(command(["ssh", "-o", "BatchMode=yes", "-o", "StrictHostKeyChecking=yes",
                                              "-o", "ConnectTimeout=8", host, remote], code, 25))
            demand(report["node"] == name and (report.get("owner") == expected_owner and
                   report.get("mountedDeviceVerified") is True if expected_owner else report.get("idle") is True))
            if expected_owner:
                devices = report["blockDevices"]
                demand(devices.keys() == self.block.keys() and len(set(devices.values())) == len(devices) and
                       all(re.fullmatch(r"\d+:\d+", device) for device in devices.values()))
            return name, report

        with concurrent.futures.ThreadPoolExecutor(max_workers=len(self.workers)) as pool:
            return dict(pool.map(inspect, self.workers.items()))

    def probe_pod(self, node, plan, code):
        pod_name = f"vault-probe-{uuid.uuid4().hex}"
        probe = self.create("Pod", pod_name, {
            "nodeName": node, "restartPolicy": "Never", "hostPID": True,
            "activeDeadlineSeconds": 50, "automountServiceAccountToken": False,
            "containers": [{
                "name": "check", "image": self.probe_image,
                "imagePullPolicy": "IfNotPresent",
                "securityContext": {"privileged": True, "runAsUser": 0, "readOnlyRootFilesystem": True},
                "command": ["/usr/bin/nsenter", "--target", "1", "--mount", "--uts", "--net",
                            "--pid", "--root", "--wd", "--", "/usr/bin/python3", "-B", "-c",
                            code, json.dumps(plan)],
                "resources": {"requests": {"cpu": "50m", "memory": "32Mi"},
                              "limits": {"cpu": "500m", "memory": "128Mi"}},
            }],
        })
        try:
            def finished(value):
                demand(uid(value) == uid(probe) and value["spec"]["nodeName"] == node
                       and not value["metadata"].get("deletionTimestamp"))
                return value.get("status", {}).get("phase") in ("Succeeded", "Failed")

            final = wait(lambda: self.get("pod", pod_name), finished, 65)
            status = statuses(final)["check"]
            demand(final["status"]["phase"] == "Succeeded" and status["restartCount"] == 0
                   and status["state"]["terminated"]["exitCode"] == 0)
            return json.loads(self.call("logs", pod_name, "-c", "check"))
        finally:
            self.clean_up_pod(probe)

    def read_lease(self):
        lease = self.get("lease", self.lease_name)
        demand(uid(lease) == uid(self.lease) and lease["spec"] == self.lease["spec"] and
               now() < self.expires - dt.timedelta(seconds=5))
        return lease

    def owner(self, pods):
        owned = []
        for pod in pods["items"]:
            if pod["metadata"].get("labels", {}).get("app.kubernetes.io/instance") != self.name:
                continue
            refs = [r for r in pod["metadata"].get("ownerReferences", []) if r.get("controller")]
            if len(refs) == 1 and refs[0]["kind"] == "ReplicaSet":
                rs = self.get("rs", refs[0]["name"])
                if uid(rs) == refs[0]["uid"] and any(
                    r.get("controller") and r["kind"] == "Deployment" and r["uid"] == self.config["deploymentUID"]
                    for r in rs["metadata"].get("ownerReferences", [])
                ):
                    owned.append(pod)
        demand(len(owned) <= 1)
        return owned[0] if owned else None

    def check_curation_guard(self, meta, spec, containers):
        version = meta["annotations"].get("home-kube/curation-guard")
        stock_image = SCOPED_BLOCK if "sync" in self.block else SCOPED_NFS
        if version is None:
            demand("curationGuard" not in self.config and containers["livesync"]["image"] == stock_image and
                   not any(e["name"].startswith("CURATION_")
                           for c in containers.values() for e in c["env"]))
            return False

        pins = self.config["curationGuard"]
        demand(version == "v1" and self.scope == "live" and self.namespace == "obsidian-llm-wiki" and
               not self.cortex_read_only and "sync" in self.block and
               set(pins) == {"images", "credentialSecret", "imagePullSecrets"} and
               spec.get("imagePullSecrets", []) == pins["imagePullSecrets"] and
               set(pins["images"]) == APPS)
        for name, container in containers.items():
            demand(re.fullmatch(r"[a-z0-9._:/-]+@sha256:[a-f0-9]{64}", pins["images"][name]) and
                   container["image"] == pins["images"][name])
            mounts = [m for m in container["volumeMounts"] if m["name"] == "write-coordination"]
            demand(mounts == [{"name": "write-coordination", "mountPath": "/write-coordination"}])
            env = [{"name": "CURATION_GUARD_MODE", "value": "production"}]
            if name == "cortex":
                env.append({"name": "CURATION_MCP_TOKEN", "valueFrom": {"secretKeyRef": {
                    "name": pins["credentialSecret"], "key": "runner-token",
                }}})
            demand([e for e in container["env"] if e["name"].startswith("CURATION_")] == env)
        demand(containers["livesync"]["image"] != stock_image)
        return True

    def check_guards(self, template, guarded=False):
        volumes = {v["name"]: v for v in template["volumes"]}
        expected_volumes = {*SOURCES, "owner", "guard"}
        if guarded:
            expected_volumes.add("write-coordination")
            demand(volumes.get("write-coordination", {}).get("emptyDir") ==
                   {"medium": "Memory", "sizeLimit": "1Mi"})
        if self.scope == "live":
            expected_volumes.add("cortex-scratch")
            demand(volumes.get("cortex-scratch", {}).get("emptyDir") ==
                   {"medium": "Memory", "sizeLimit": "128Mi"})
            for container in template["containers"]:
                scratch = [m for m in container["volumeMounts"] if m["name"] == "cortex-scratch"]
                expected = [{"name": "cortex-scratch", "mountPath": "/tmp"}] if container["name"] == "cortex" else []
                demand(scratch == expected)
        demand(set(volumes) == expected_volumes and
               all(volumes[role]["persistentVolumeClaim"] == {"claimName": self.claim(role)} for role in SOURCES))
        self.owner_cm = volumes["owner"]["configMap"]["name"]
        self.guard_cm = volumes["guard"]["configMap"]["name"]
        guard = self.get("configmap", self.guard_cm)
        self.guard_snapshot = guard["data"]
        demand(self.guard_snapshot["guard.mjs"].rstrip() == (HERE / "chart/files/guard.mjs").read_text().rstrip())
        self.sync = json.loads(self.guard_snapshot["livesync.json"])
        self.cortex = json.loads(self.guard_snapshot["cortex.json"])
        demand(self.sync["scopedLiveSync"]["layout"] == ("1.0.58" if "sync" in self.block else "1.0.52") and
               self.sync["vault"] == self.cortex["vault"] == self.vault)
        for policy, role in [(self.sync, "sync"), (self.cortex, "cortex")]:
            mounts = {m["path"]: m for m in policy["mounts"]}
            demand(set(mounts) == {"/vault", "/data"} and mounts["/vault"]["source"] == self.nfs["vault"])
            if role not in self.block:
                demand(mounts["/data"]["source"] == self.nfs["sync"])
            else:
                identity = mounts["/data"]["identity"]
                demand(mounts["/data"]["types"] == ["ext4"] and
                       identity["lun_uuid"] == self.block[role]["serial"] and
                       identity["filesystem_uuid"] == self.block[role]["fsUUID"])
                if "sync" in self.block:
                    demand(mounts["/data"].get("blockRole") == role and "source" not in mounts["/data"])

    def check_app_pod(self, pod):
        expected = self.deployment_spec["template"]["spec"]
        spec = pod["spec"]
        demand(not spec.get("initContainers") and not spec.get("ephemeralContainers") and
               spec.get("automountServiceAccountToken") is False and
               spec["nodeSelector"] == expected["nodeSelector"] and spec["volumes"] == expected["volumes"] and
               spec.get("imagePullSecrets", []) == expected.get("imagePullSecrets", []))
        containers = {c["name"]: c for c in spec["containers"]}
        demand(set(containers) == APPS)
        for container in expected["containers"]:
            observed = containers[container["name"]]
            demand(all(observed.get(field) == container.get(field) for field in (
                "image", "command", "args", "env", "envFrom", "volumeMounts", "securityContext")))
            demand(all(normalized_probe(observed, probe) == normalized_probe(container, probe)
                       for probe in ("readinessProbe", "startupProbe", "livenessProbe")))

    def preflight(self):
        self.verify_storage()
        d = self.deployment(1)
        self.deployment_spec = d["spec"]
        meta = d["spec"]["template"]["metadata"]
        spec = d["spec"]["template"]["spec"]
        demand(meta["annotations"]["home-kube/weekly-backup"] == self.scope and
               (self.scope != "live" or "sync" in self.block) and ACCESS not in meta["labels"] and
               d["spec"]["strategy"]["type"] == "Recreate" and not spec.get("initContainers") and
               spec["schedulingGates"] == GATE and not spec.get("nodeName") and
               spec["nodeSelector"] == {"kubernetes.io/arch": "arm64", "kubernetes.io/hostname": self.node})
        self.service()
        containers = {c["name"]: c for c in spec["containers"]}
        demand(set(containers) == APPS)
        guarded = self.check_curation_guard(meta, spec, containers)
        auth = {e["name"]: e for e in containers["cortex"]["env"]}
        cortex_vault = [mount for mount in containers["cortex"]["volumeMounts"] if mount["mountPath"] == "/vault"]
        demand(len(cortex_vault) == 1 and cortex_vault[0]["name"] == "vault" and
               cortex_vault[0].get("readOnly", False) == self.cortex_read_only and
               auth["READONLY_MODE"]["value"] == json.dumps(self.cortex_read_only))
        self.auth_secret = auth["MCP_AUTH_TOKEN"]["valueFrom"]["secretKeyRef"]["name"]
        demand(auth["MCP_AUTH_TOKEN"]["valueFrom"]["secretKeyRef"]["key"] == "token")
        demand(containers["livesync"]["command"] ==
               ["node", "/guard/guard.mjs", "/guard/livesync.json", "livesync-cli", "--vault", "/vault", "daemon"] and
               containers["cortex"]["command"][:5] == ["/usr/bin/tini", "--", "node", "/guard/guard.mjs", "/guard/cortex.json"] and
               containers["cortex"]["readinessProbe"]["httpGet"]["path"] == "/healthz" and
               re.fullmatch(r".+@sha256:[a-f0-9]{64}", containers["cortex"]["image"]))
        self.check_guards(spec, guarded)
        self.mounts = {v["name"]: v for v in containers["livesync"]["volumeMounts"]}
        if "sync" in self.block:
            demand(self.mounts["sync"].get("subPath") == "state")
        self.recovery_configuration = {
            "images": {name: c["image"] for name, c in containers.items()},
            "origin": auth["PUBLIC_URL"]["value"], "cortexReadOnly": self.cortex_read_only, "ownerNode": self.node,
            "subPaths": {role: self.mounts[role].get("subPath") for role in ("vault", "sync")},
            "cortexAuthSecret": self.auth_secret,
        }
        pod = self.owner(self.get("pods"))
        demand(pod and healthy_apps(pod) and pod["spec"]["nodeName"] == self.node and
               pod["metadata"]["labels"].get(ACCESS) == "true")
        self.check_app_pod(pod)
        owner = self.get("configmap", self.owner_cm)
        grant = json.loads(owner["data"]["release.json"])
        demand({k: grant[k] for k in ("podUID", "node", "vault")} ==
               {"podUID": uid(pod), "node": self.node, "vault": self.vault} and not owner.get("immutable"))
        self.previous_grant = owner
        self.consumers({uid(pod)})
        proof = self.worker_check(uid(pod))[self.node]
        if "sync" in self.block:
            demand(grant.get("blockDevices") == proof["blockDevices"])
        return pod

    def stop(self, original):
        # Start an exact-object watch before touching the replica count. The
        # initial running event is the handshake; no proof is inferred from a
        # DELETED event, lastState, or a missing object.
        name = original["metadata"]["name"]
        args = self.kube[:-1] + ["--request-timeout=25s", "-n", self.namespace, "get", "pod", name,
                                "--watch", "--output-watch-events", "-o=json"]
        with tempfile.TemporaryFile() as watch:
            child = subprocess.Popen(args, stdout=watch, stderr=subprocess.DEVNULL)
            offset = 0
            buffer = ""
            decoder = json.JSONDecoder()
            utf8 = codecs.getincrementaldecoder("utf-8")()

            def events():
                nonlocal offset, buffer
                chunk = os.pread(watch.fileno(), 262144, offset)
                offset += len(chunk)
                buffer += utf8.decode(chunk)
                items = []
                buffer = buffer.lstrip()
                while buffer:
                    try:
                        item, end = decoder.raw_decode(buffer)
                    except json.JSONDecodeError:
                        break
                    buffer = buffer[end:].lstrip()
                    items.append(item)
                return items

            try:
                initial = wait(events, bool, 8)[0]
                demand(initial["type"] == "ADDED" and uid(initial["object"]) == uid(original) and
                       healthy_apps(initial["object"]) and statuses(initial["object"]) == statuses(original))
                self.read_lease()
                deployment = self.deployment(1)
                self.consumers({uid(original)})
                demand(child.poll() is None)
                earliest = now().replace(microsecond=0)
                start = time.monotonic()
                self.patch("deployment", deployment, [test("/spec/replicas", 1), replace("/spec/replicas", 0)])
                while time.monotonic() - start < 14:
                    for event in events():
                        obj = event["object"]
                        demand(event["type"] not in ("ERROR", "DELETED") and uid(obj) == uid(original))
                        if obj["metadata"].get("deletionTimestamp"):
                            exits = exact_exits(obj, original, APPS, earliest)
                            elapsed = time.monotonic() - start
                            if exits and elapsed < 14:
                                return {"podUID": uid(original), "node": self.node, "observedAt": now().isoformat(),
                                        "secondsAfterDeletionNotice": elapsed, "actualContainerExitsObserved": exits,
                                        "containerIDs": {name: statuses(obj)[name]["state"]["terminated"]["containerID"]
                                                         for name in sorted(exits)}}
                    time.sleep(0.1)
                demand(False)
            finally:
                if child.poll() is None:
                    child.terminate()
                child.wait(timeout=5)

    def clean_up_pod(self, pod):
        self.delete(pod)
        wait(lambda: self.get("pod", pod["metadata"]["name"], "--ignore-not-found"), lambda obj: obj is None, 90)

    def set_block_options(self, before, after):
        bindings = self.bindings()
        for role in self.block:
            demand(bindings[role][1]["spec"] == {**self.initial_bindings[role][1]["spec"], "mountOptions": before})
        for role in self.block:
            self.read_lease()
            self.patch("pv", bindings[role][1], [test("/spec/mountOptions", before),
                                                replace("/spec/mountOptions", after)], cluster=True)

    def plan_pod(self, plan, capture):
        name = self.tx + ("-capture" if capture else "-publish")
        files = {file: (HERE / file).read_text() for file in
                 ("backup-archive.mjs", "weekly-capture.mjs", "livesync-sync-parameters.mjs")}
        cm = self.create("ConfigMap", name, None, immutable=True,
                         data={**files, "guard.mjs": self.guard_snapshot["guard.mjs"], "plan.json": json.dumps(plan)})
        volumes = [{"name": "plan", "configMap": {"name": name}},
                   {"name": "destination", "persistentVolumeClaim": {"claimName": self.claim("destination")}},
                   {"name": "key", "secret": {"secretName": self.config["keySecret"], "defaultMode": 0o444}}]
        mounts = [{"name": "plan", "mountPath": "/plan", "readOnly": True},
                  {"name": "destination", "mountPath": "/backups"},
                  {"name": "key", "mountPath": "/key", "readOnly": True}]
        if capture:
            for role, path in [("vault", "/vault"), ("sync", "/data"), ("cortex", "/cortex")]:
                volumes.append({"name": role, "persistentVolumeClaim": {"claimName": self.claim(role), "readOnly": True}})
                mount = {"name": role, "mountPath": path, "readOnly": True}
                if role in self.mounts and self.mounts[role].get("subPath"):
                    mount["subPath"] = self.mounts[role]["subPath"]
                mounts.append(mount)
            volumes += [{"name": "proof", "configMap": {"name": name + "-proof", "optional": True}},
                        {"name": "auth", "secret": {"secretName": self.auth_secret}},
                        {"name": "work", "emptyDir": {"medium": "Memory", "sizeLimit": "16Mi"}}]
            mounts += [{"name": part, "mountPath": "/" + part, "readOnly": part != "work"}
                       for part in ("proof", "auth", "work")]
            for role, block in self.block.items():
                part = "chap-" + role
                volumes.append({"name": part, "secret": {"secretName": block["iscsi"]["secretRef"]["name"]}})
                mounts.append({"name": part, "mountPath": "/" + part, "readOnly": True})
        spec = {
            "automountServiceAccountToken": False, "restartPolicy": "Never", "activeDeadlineSeconds": 600,
            "nodeSelector": {"kubernetes.io/arch": "arm64", "kubernetes.io/hostname": self.node},
            "securityContext": {"runAsNonRoot": True, "runAsUser": 1000, "runAsGroup": 1000,
                                "seccompProfile": {"type": "RuntimeDefault"}},
            "volumes": volumes, "containers": [{
                "name": "capture" if capture else "publish", "image": SCOPED_BLOCK,
                "command": ["node", "/plan/weekly-capture.mjs", "capture" if capture else "publish"],
                "env": [{"name": name, "valueFrom": {"fieldRef": {"fieldPath": field}}}
                        for name, field in [("POD_UID", "metadata.uid"), ("NODE_NAME", "spec.nodeName")]],
                "volumeMounts": mounts, "resources": {"requests": {"cpu": "100m", "memory": "128Mi"},
                                                       "limits": {"cpu": "1", "memory": "512Mi"}},
                "securityContext": {"allowPrivilegeEscalation": False, "readOnlyRootFilesystem": True,
                                    "capabilities": {"drop": ["ALL"]}},
            }]}
        if capture:
            spec["schedulingGates"] = GATE
        return self.create("Pod", name, spec), cm

    def release(self, phase, candidate, stop, backup=None):
        owner = uid(candidate)
        self.worker_check(absent=stop["podUID"])
        observed = now()
        pref = self.get("pod", candidate["metadata"]["name"])
        demand(uid(pref) == owner and not pref["metadata"].get("deletionTimestamp"))
        if phase == "restart":
            self.check_app_pod(pref)
        else:
            expected = candidate["spec"]
            demand(all(pref["spec"].get(field) == expected.get(field) for field in
                       ("containers", "volumes", "initContainers", "nodeSelector", "automountServiceAccountToken")))
        claims = [self.claim(role) for role in SOURCES]
        actual = [v["persistentVolumeClaim"]["claimName"] for v in pref["spec"]["volumes"]
                  if "persistentVolumeClaim" in v and v["name"] in SOURCES]
        self.consumers({owner})
        bindings = self.bindings()
        for role, (_, pv) in bindings.items():
            expected = self.initial_bindings[role][1]["spec"]
            if role in self.block and phase == "capture":
                expected = {**expected, "mountOptions": READ_ONLY}
            demand(pv["spec"] == expected)
        self.check_aliases()
        self.deployment(0 if phase == "capture" else 1)
        demand(self.get("configmap", self.guard_cm)["data"] == self.guard_snapshot)
        lease = self.read_lease()
        transaction = {"id": self.tx, "vault": self.vault, "node": self.node, "phase": phase,
                       "previousUID": stop["podUID"], "candidateUID": owner, "eligibleWorkers": list(self.workers),
                       "claims": claims, "startedAt": self.began.isoformat()}
        spec = pref["spec"]
        evidence = {"observedAt": observed.isoformat(), "transactionID": self.tx,
                    "lease": {"holder": self.tx, "resourceVersion": lease["metadata"]["resourceVersion"],
                              "expiresAt": self.expires.isoformat()},
                    "node": {"name": self.node, "ready": True, "deleting": False}, "stopProof": stop,
                    "sessions": [{"node": n, "checked": True, "targetSessions": 0} for n in self.workers],
                    "ownerInventoryComplete": True, "activeConsumers": [], "storageBindingsVerified": True,
                    "mountGuardConfigured": True, "backup": backup,
                    "candidate": {"uid": owner, "vault": self.vault, "assignedNode": spec.get("nodeName"),
                                  "selectedNode": spec["nodeSelector"]["kubernetes.io/hostname"],
                                  "deleting": False, "started": bool(statuses(pref)),
                                  "schedulingGates": [g["name"] for g in spec.get("schedulingGates", [])],
                                  "claims": actual, "resourceVersion": pref["metadata"]["resourceVersion"]}}
        javascript = """import {readFileSync} from 'node:fs';
        const {authorizeMaintenanceRelease} = await import(process.argv[1]);
        const {transaction, evidence} = JSON.parse(readFileSync(0, 'utf8'));
        console.log(JSON.stringify(authorizeMaintenanceRelease(transaction, evidence)));"""
        authorized = json.loads(command(["node", "--input-type=module", "-e", javascript,
                                         (HERE / "maintenance-release.mjs").as_uri()],
                                        json.dumps({"transaction": transaction, "evidence": evidence})))
        demand(authorized["podUID"] == owner and authorized["podResourceVersion"] == pref["metadata"]["resourceVersion"] and
               authorized["leaseResourceVersion"] == self.read_lease()["metadata"]["resourceVersion"] and
               (now() - dt.datetime.fromisoformat(evidence["observedAt"])).total_seconds() < 15)
        self.patch("pod", pref, [test("/spec/schedulingGates", GATE), {"op": "remove", "path": "/spec/schedulingGates"}])

    def report(self, pod, container, started):
        name = pod["metadata"]["name"]
        def finished(value):
            demand(uid(value) == uid(pod) and not value["metadata"].get("deletionTimestamp"))
            return exact_exits(value, {**pod, "spec": {**pod["spec"], "nodeName": self.node}}, {container}, started)
        final = wait(lambda: self.get("pod", name), finished, 600)
        report = json.loads(self.call("logs", name, "-c", container))
        demand(report["transactionID"] == self.tx and report["podUID"] == uid(final))
        return report

    def validate_resumed(self, pod):
        name = pod["metadata"]["name"]
        proof = self.worker_check(uid(pod))[self.node]
        for container in sorted(APPS):
            lines = self.call("logs", name, "-c", container).splitlines()
            demand("PILOT_GUARD_CHILD_STARTED" in lines and set(lines) <=
                   {"PILOT_GUARD_CHILD_STARTED", "PILOT_GUARD_CAPACITY_WARNING"})
        # The token stays inside the Cortex process environment. Check its real
        # local protocol endpoint before permitting access through the Service.
        guarded = self.deployment_spec["template"]["metadata"]["annotations"].get("home-kube/curation-guard") == "v1"
        script = (HERE / "mcp-client.mjs").read_text() + "\nconst readOnly = " + json.dumps(self.cortex_read_only) + \
            ";\nconst guarded = " + json.dumps(guarded) + ";\n" + """
        const client = await connectMcp('http://127.0.0.1:8000/mcp', process.env.MCP_AUTH_TOKEN);
        try {
          const names = new Set((await client.tools()).map(tool => tool.name));
          const reads = ['vault_list_notes', 'vault_read_note', 'vault_search'];
          const writes = ['vault_write_note', 'vault_patch_note'];
          const mutations = [...writes, 'vault_update_properties', 'vault_delete_note',
            'vault_move_note', 'vault_create_task', 'vault_update_task'];
          const modeMatches = readOnly
            ? !mutations.some(name => names.has(name))
            : writes.every(name => names.has(name));
          if (!reads.every(name => names.has(name)) || !modeMatches) {
            throw new Error('WEEKLY_RESUME_REFUSED');
          }
        } finally { await client.close(); }
         const evidence = {podUID: process.env.POD_UID, authenticatedMcp: true, cortexReadOnly: readOnly};
         if (guarded) {
           const {setTimeout: delay} = await import('node:timers/promises');
           const route = 'http://127.0.0.1:8000/mcp/curation';
           const send = (method, token, url = route) => fetch(url, {
             method: 'POST', signal: AbortSignal.timeout(20_000),
             headers: {'Content-Type': 'application/json', Authorization: `Bearer ${token}`},
             body: JSON.stringify({jsonrpc: '2.0', id: 1, method}),
           });
           const token = process.env.CURATION_MCP_TOKEN;
           const list = await send('tools/list', token);
           const names = (await list.json()).result?.tools.map(tool => tool.name).sort();
           if (JSON.stringify(names) !== JSON.stringify([
             'vault_list_notes', 'vault_read_note', 'vault_write_note_if_revision',
           ]) || (await send('tools/list', process.env.MCP_AUTH_TOKEN)).status !== 401 ||
                 (await send('tools/list', token, 'http://127.0.0.1:8000/mcp')).status !== 401) {
             throw new Error('WEEKLY_CURATION_GUARD_RESUME_REFUSED');
           }
           let ready = false;
           for (let attempt = 0; attempt < 10 && !ready; attempt++) {
             ready = (await (await send('curation/ready', token)).json()).result?.ready === true;
             if (!ready) await delay(300);
           }
           if (!ready) throw new Error('WEEKLY_CURATION_GUARD_RESUME_REFUSED');
           evidence.curationGuardReady = true;
         }
         console.log(JSON.stringify(evidence));
        """
        result = json.loads(command(self.kube + ["-n", self.namespace, "exec", "-i", name, "-c", "cortex",
                                                "--", "node", "--input-type=module"], script))
        expected = {"podUID": uid(pod), "authenticatedMcp": True, "cortexReadOnly": self.cortex_read_only}
        if guarded:
            expected["curationGuardReady"] = True
        demand(result == expected)
        return {**result, "blockDevices": proof["blockDevices"]}

    def service_ready(self, pod_uid):
        slices = self.get("endpointslices", "-l", "kubernetes.io/service-name=" + self.name)
        ready = [endpoint for group in slices["items"] for endpoint in group["endpoints"]
                 if endpoint.get("conditions", {}).get("ready") is True]
        if not ready:
            return False
        demand(all(endpoint.get("targetRef", {}).get("uid") == pod_uid and
                   endpoint["conditions"].get("terminating") is not True for endpoint in ready))
        return True

    def attest_resuming_blocks(self, candidate, grant):
        name = candidate["metadata"]["name"]
        candidate_uid = uid(candidate)

        def waiting_for_grant(pod):
            demand(uid(pod) == candidate_uid and not pod["metadata"].get("deletionTimestamp"))
            demand(pod["spec"].get("nodeName") in (None, self.node))
            current = statuses(pod)
            demand(all(status["restartCount"] == 0 and "terminated" not in status["state"] for status in current.values()))
            return current.keys() == APPS and all("running" in status["state"] for status in current.values())

        wait(lambda: self.get("pod", name), waiting_for_grant, 150)
        devices = self.worker_check(candidate_uid)[self.node]["blockDevices"]
        self.read_lease()
        self.deployment(1)
        self.consumers({candidate_uid})
        demand(waiting_for_grant(self.get("pod", name)))
        current_grant = self.get("configmap", self.owner_cm)
        expected = json.loads(grant["data"]["release.json"])
        demand(uid(current_grant) == uid(grant) and current_grant["data"] == grant["data"])
        self.patch("configmap", current_grant, [replace("/data/release.json", json.dumps({
            **expected, "blockDevices": devices}))])

    def run(self):
        original = self.preflight()
        self.began = now()
        self.expires = self.began + dt.timedelta(seconds=1800)
        self.lease = self.create("Lease", self.lease_name,
                                 {"holderIdentity": self.tx, "leaseDurationSeconds": 1800, "acquireTime": self.began.isoformat()},
                                 api="coordination.k8s.io/v1")
        self.stage = "stop"
        stop = self.stop(original)
        self.event(stop=stop)
        wait(lambda: self.get("pod", original["metadata"]["name"], "--ignore-not-found"), lambda p: p is None, 90)
        self.deployment(0)
        self.consumers(set())
        self.worker_check(absent=uid(original))
        self.read_lease()
        self.set_block_options(NORMAL, READ_ONLY)

        self.stage = "capture"
        plan = {"transactionID": self.tx, "node": self.node, "vault": self.vault,
                "keep": self.config.get("keep", 2), "destinationSource": self.nfs["destination"],
                "destinationPVUID": uid(self.initial_bindings["destination"][1])}
        capture_plan = {**plan, "livesync": self.sync, "cortex": self.cortex, "stopProof": stop,
                        "blockRoles": list(self.block),
                        "configuration": self.recovery_configuration, "bindings": {
                            role: {"claimUID": uid(c), "pvUID": uid(v), "claim": c["spec"], "volume": v["spec"]}
                            for role, (c, v) in self.initial_bindings.items()}}
        started = now().replace(microsecond=0)
        capture, capture_cm = self.plan_pod(capture_plan, True)
        self.release("capture", capture, stop)
        def running(value):
            demand(uid(value) == uid(capture) and not value["metadata"].get("deletionTimestamp"))
            return "running" in statuses(value).get("capture", {}).get("state", {})
        wait(lambda: self.get("pod", capture["metadata"]["name"]), running, 150)
        proof = self.worker_check(uid(capture), absent=uid(original), read_only=True)[self.node]
        self.deployment(0)
        self.consumers({uid(capture)})
        self.read_lease()
        capture_proof = self.create("ConfigMap", capture["metadata"]["name"] + "-proof", None, immutable=True,
                                   data={"release.json": json.dumps({**proof, "vault": self.vault,
                                         "podUID": uid(capture), "transactionID": self.tx, "observedAt": now().isoformat()})})
        backup = self.report(capture, "capture", started)
        demand(re.fullmatch(r"backup-\d{13}-[0-9a-f-]{36}", backup["generation"]) and
               re.fullmatch(r"[0-9a-f]{64}", backup["inventorySHA256"]) and
               all(backup.get(field) is True for field in ("authenticatedReadback", "inventoryVerified", "durablyPublished")))
        self.event(capture=backup, actualContainerExitsObserved={"capture": 0})
        capture_stop = {"podUID": uid(capture), "node": self.node, "observedAt": now().isoformat(),
                        "actualContainerExitsObserved": {"capture": 0}}
        self.clean_up_pod(capture)
        self.consumers(set())
        self.worker_check(absent=uid(capture))
        self.read_lease()
        self.set_block_options(READ_ONLY, NORMAL)

        self.stage = "resume"
        self.patch("deployment", self.deployment(0), [test("/spec/replicas", 0), replace("/spec/replicas", 1)])
        candidate = wait(lambda: self.owner(self.get("pods")), bool, 90)
        demand(uid(candidate) != uid(original) and candidate["spec"].get("schedulingGates") == GATE and
               not candidate["spec"].get("nodeName") and ACCESS not in candidate["metadata"]["labels"])
        self.check_app_pod(candidate)
        old = self.get("configmap", self.owner_cm)
        demand(uid(old) == uid(self.previous_grant) and old["data"] == self.previous_grant["data"])
        self.read_lease()
        grant = self.patch("configmap", old, [replace("/data/release.json", json.dumps({
            "vault": self.vault, "node": self.node, "podUID": uid(candidate), "maintenanceTransaction": self.tx}))])
        self.release("restart", candidate, capture_stop, backup)
        if "sync" in self.block:
            self.attest_resuming_blocks(candidate, grant)
        resumed = wait(lambda: self.get("pod", candidate["metadata"]["name"]), healthy_apps, 300)
        demand(uid(resumed) == uid(candidate) and resumed["spec"]["nodeName"] == self.node)
        resumed_evidence = self.validate_resumed(resumed)
        self.read_lease()
        self.deployment(1)
        self.service()
        self.consumers({uid(resumed)})
        resumed = self.get("pod", resumed["metadata"]["name"])
        demand(uid(resumed) == uid(candidate) and healthy_apps(resumed))
        access_patch = {"op": "add", "path": "/metadata/labels/home-kube~1access-approved", "value": "true"}
        self.patch("pod", resumed, [access_patch])
        wait(lambda: self.service_ready(uid(resumed)), bool, 40)
        self.event(resumed={**resumed_evidence, "node": self.node, "ready": sorted(APPS),
                            "guardChildrenStarted": True, "exactReadyServiceEndpoint": True})

        self.stage = "publish"
        self.read_lease()
        published_start = now().replace(microsecond=0)
        publisher, publisher_cm = self.plan_pod({**plan, "publication": {
            "generation": backup["generation"], "inventorySHA256": backup["inventorySHA256"]}}, False)
        published = self.report(publisher, "publish", published_start)
        demand(published["generation"] == backup["generation"] and published["inventorySHA256"] == backup["inventorySHA256"] and
               published["captureKind"] == "orderly" and published["verifiedGenerations"][0] == backup["generation"])
        self.event(publication=published, actualContainerExitsObserved={"publish": 0})
        self.stage = "cleanup"
        self.clean_up_pod(publisher)
        for cm in (capture_proof, capture_cm, publisher_cm):
            self.delete(cm)
        self.delete(self.read_lease(), "apis/coordination.k8s.io/v1")
        self.stage = "complete"
        self.event(retainedVerified=len(published["verifiedGenerations"]))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", required=True, type=Path)
    parser.add_argument("--preflight", action="store_true")
    args = parser.parse_args()
    backup = None
    try:
        config = json.loads(args.config.read_text())
        backup = WeeklyBackup(config)
        if args.preflight:
            owner = backup.preflight()
            demand(backup.service_ready(uid(owner)))
            backup.event(result="preflight-passed")
        else:
            backup.run()
    except Exception:
        if backup is not None:
            backup.event(result="refused; inspect the exact transaction before any retry")
        raise SystemExit("WEEKLY_BACKUP_REFUSED")


if __name__ == "__main__":
    os.umask(0o077)
    main()
