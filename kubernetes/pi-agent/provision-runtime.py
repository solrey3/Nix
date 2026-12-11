#!/usr/bin/env python3
"""Check vault runtime credentials. --apply requires separate private rollout approval."""
import argparse
import base64
import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path
import urllib.error
import urllib.request

PULL_REF = ("op://3hkarpta4if4ybjz3ne464eofi/"
            "mjtpriqyo5hmjblwdnxpqln5ze/zw2e4nnjs6fiieec5ljzejswb4")
TAILNET_REF = "op://Homelab/Pi Agent Tailscale/auth-key"
SSH_REF = "op://Homelab/Pi Agent Tango SSH/private-key"
SSH_PUBLIC_REF = "op://Homelab/Pi Agent Tango SSH/public-key"
IMAGE = r"ghcr\.io/solrey3/pi-agent-tools-private@sha256:[a-f0-9]{64}"


def fail(message):
    sys.exit(message + " Sensitive details suppressed; no credential values displayed.")


def run(args, data=None):
    result = subprocess.run(args, input=data, capture_output=True)
    if result.returncode:
        fail("Credential operation failed.")
    return result.stdout


def read_reference(reference):
    return run(["op", "read", reference]).decode()


def github_get(token, path):
    request = urllib.request.Request("https://api.github.com" + path, headers={
        "Authorization": "Bearer " + token, "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
    })
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            return json.load(response), response.headers
    except urllib.error.HTTPError as error:
        fail("GitHub pull credential check failed (HTTP " + str(error.code) + ").")
    except (urllib.error.URLError, TimeoutError, ValueError):
        fail("GitHub pull credential check could not complete.")


def credentials():
    pull = read_reference(PULL_REF).strip()
    tailnet = read_reference(TAILNET_REF).strip()
    private = read_reference(SSH_REF)
    public = read_reference(SSH_PUBLIC_REF).strip()
    if not re.fullmatch(r"ghp_[A-Za-z0-9]+", pull):
        fail("Expected a classic image-pull PAT.")
    if not re.fullmatch(r"tskey-auth-[A-Za-z0-9]+-[A-Za-z0-9]+", tailnet):
        fail("Expected a standalone Tailscale auth key.")
    console = run(["gh", "auth", "token", "--hostname", "github.com"]).decode().strip()
    if not console or console == pull:
        fail("Refusing to copy the console credential as image-pull authentication.")
    user, headers = github_get(pull, "/user")
    scopes = {value.strip() for value in headers.get("X-OAuth-Scopes", "").split(",")
              if value.strip()}
    if user.get("login") != "solrey3" or scopes != {"read:packages"}:
        fail("Image-pull identity/scope mismatch; expected solrey3 and only read:packages.")
    if not private.startswith("-----BEGIN OPENSSH PRIVATE KEY-----"):
        fail("Expected an OpenSSH private key.")
    # Only the operator's Linux tmpfs, never a regular disk or derivation.
    with tempfile.TemporaryDirectory(prefix="pi-agent-key-check-", dir="/dev/shm") as temp:
        path = Path(temp) / "key"
        path.write_text(private)
        path.chmod(0o600)
        actual = run(["ssh-keygen", "-y", "-P", "", "-f", str(path)], b"").decode().strip()
        if not actual.startswith("ssh-ed25519 ") or actual.split()[:2] != public.split()[:2]:
            fail("Dedicated SSH keypair verification failed.")
    print("PASS: separate pull-only PAT, Tailscale key format, dedicated Ed25519 keypair.")
    print("Tailscale tag/expiry/reuse settings and backend enrollment are not verified here.")
    return pull, tailnet, private


def secret(name, values, kind="Opaque"):
    return {"apiVersion": "v1", "kind": "Secret", "type": kind,
            "metadata": {"name": name, "namespace": "pi-agent"},
            "data": {key: base64.b64encode(value.encode()).decode()
                     for key, value in values.items()}}


def payload(pull, tailnet, private):
    auth = base64.b64encode(("solrey3:" + pull).encode()).decode()
    docker = json.dumps({"auths": {"ghcr.io": {"auth": auth}}})
    return {"apiVersion": "v1", "kind": "List", "items": [
        secret("pi-agent-registry", {".dockerconfigjson": docker}, "kubernetes.io/dockerconfigjson"),
        secret("pi-agent-tailnet", {"auth-key": tailnet}),
        secret("pi-agent-tango-ssh", {"id_ed25519": private}),
    ]}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--image", help="approved published private image pinned by digest")
    parser.add_argument("--host", default="budchris@kilo")
    args = parser.parse_args()
    if args.host.startswith("-"):
        parser.error("invalid host")
    if args.apply and (not args.image or not re.fullmatch(IMAGE, args.image)):
        fail("--apply requires an approved, digest-pinned private image.")
    pull, tailnet, private = credentials()
    if not args.apply:
        print("Check only: no enrollment, SSH authorization, publication or Kubernetes changes.")
        return
    package, _ = github_get(pull, "/user/packages/container/pi-agent-tools-private")
    if package.get("visibility") != "private" or package.get("owner", {}).get("login") != "solrey3":
        fail("Expected the separate private GHCR package; refusing public-image provisioning.")
    result = subprocess.run(
        ["ssh", "-o", "BatchMode=yes", args.host,
         "KUBECONFIG=/etc/rancher/k3s/k3s.yaml kubectl apply --server-side "
         "--field-manager=pi-agent-runtime-provisioner -f -"],
        input=json.dumps(payload(pull, tailnet, private)).encode(), capture_output=True,
    )
    if result.returncode:
        fail("Runtime Secret provisioning failed.")
    print("Provisioned three separate runtime Secrets through stdin; no values displayed.")
    print("This command does not itself call tailscale up or authorize a key on Tango.")


if __name__ == "__main__":
    try:
        main()
    except (OSError, UnicodeError, ValueError, KeyError, TypeError):
        fail("Runtime credential operation could not complete.")
