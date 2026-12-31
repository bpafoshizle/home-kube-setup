#!/usr/bin/env python3
"""Run on bletchley001 with cluster admin access and sudo. Emits no credentials."""
import base64
import json
import subprocess
import sys


DESTINATION = "/etc/credstore.encrypted/llm-wiki-curation-backup-kubeconfig"
NAMESPACE = "obsidian-llm-wiki"
TOKEN_SECRET = "llm-wiki-curation-backup-token"


def run(args, *, payload=None):
    return subprocess.run(args, input=payload, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                          check=True, timeout=30).stdout


def install():
    kubectl = ["kubectl", "--request-timeout=15s"]
    host = run(["hostname", "-s"]).decode().strip()
    if host != "bletchley001":
        raise ValueError("incorrect host")
    cluster = json.loads(run(kubectl + ["config", "view", "--raw", "--minify", "--flatten",
                                       "-o", "jsonpath={.clusters[0].cluster}"]))
    if not cluster["server"].startswith("https://") or not cluster.get("certificate-authority-data"):
        raise ValueError("TLS configuration required")
    token = run(kubectl + ["-n", NAMESPACE, "get", "secret", TOKEN_SECRET,
                           "-o", "jsonpath={.data.token}"])
    token = base64.b64decode(token, validate=True).decode()
    if not token:
        raise ValueError("observer token not yet issued")
    config = {"apiVersion": "v1", "kind": "Config", "current-context": "observer",
              "clusters": [{"name": "home", "cluster": {
                  "server": cluster["server"], "certificate-authority-data": cluster["certificate-authority-data"]}}],
              "contexts": [{"name": "observer", "context": {
                  "cluster": "home", "namespace": NAMESPACE, "user": "observer"}}],
              "users": [{"name": "observer", "user": {"token": token}}]}
    run(["sudo", "-n", "install", "-d", "-m", "0700", "/etc/credstore.encrypted"])
    run(["sudo", "-n", "systemd-creds", "encrypt", "--name=backup-kubeconfig", "--with-key=host",
         "-", DESTINATION], payload=json.dumps(config).encode())


if __name__ == "__main__":
    try:
        install()
    except (OSError, subprocess.SubprocessError, ValueError, KeyError):
        sys.exit("Backup observer credential installation failed")
