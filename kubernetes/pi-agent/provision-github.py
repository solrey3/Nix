#!/usr/bin/env python3
"""Check a dedicated PAT; --apply streams gh config to a Secret after rollout approval."""
import argparse
import base64
import json
import re
import subprocess
import sys
import urllib.error
import urllib.request

OWNER = "solrey3"
REFERENCE = ("op://3hkarpta4if4ybjz3ne464eofi/"
             "x6c5lssptfrgubc4tfwgwuhmdq/3vmdsyz3pkkhq4huxztvncrfea")


def fail(message):
    sys.exit(message + " Details suppressed; no credential values displayed.")


def github_get(token, path):
    request = urllib.request.Request("https://api.github.com" + path, headers={
        "Authorization": "Bearer " + token,
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
    })
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            return json.load(response)
    except urllib.error.HTTPError as error:
        fail("GitHub credential check failed (HTTP " + str(error.code) + ").")
    except (urllib.error.URLError, ValueError, TimeoutError):
        fail("GitHub credential check could not complete.")


def owned_repositories(token):
    repositories = set()
    for page in range(1, 101):
        data = github_get(token, "/user/repos?affiliation=owner&per_page=100&page=" + str(page))
        if not isinstance(data, list):
            fail("Unexpected repository catalog format.")
        for repository in data:
            if repository.get("owner", {}).get("login") == OWNER:
                repositories.add(repository["id"])
        if len(data) < 100:
            return repositories
    fail("Repository catalog exceeded bounded pagination.")


def checked_token(reference):
    result = subprocess.run(["op", "read", reference], capture_output=True)
    if result.returncode:
        fail("1Password read failed; authenticate op on Tango.")
    token = result.stdout.decode().strip()
    if not re.fullmatch(r"github_pat_[A-Za-z0-9_]{20,}", token):
        fail("Expected a dedicated fine-grained PAT in a standalone field.")
    console = subprocess.run(["gh", "auth", "token", "--hostname", "github.com"],
                             capture_output=True)
    if console.returncode:
        fail("Console credential comparison unavailable.")
    baseline = console.stdout.decode().strip()
    if not baseline or baseline == token:
        fail("Refusing to copy the console credential into the agent.")
    if (github_get(token, "/user").get("login") != OWNER
            or github_get(baseline, "/user").get("login") != OWNER):
        fail("Expected solrey3 identity for both dedicated and comparison credentials.")
    expected = owned_repositories(baseline)
    actual = owned_repositories(token)
    missing = expected - actual
    if missing:
        fail("Dedicated PAT cannot see " + str(len(missing)) + " of " + str(len(expected))
             + " owned repositories; choose All repositories and required permissions.")
    print("PASS: dedicated solrey3 PAT differs from console; owned repository coverage verified ("
          + str(len(expected)) + ").")
    print("Write permissions are not proven by this read-only check; no remote changes attempted.")
    return token


def secret_payload(token):
    # Restricted token alphabet makes this a single YAML scalar, never executable content.
    if not re.fullmatch(r"github_pat_[A-Za-z0-9_]{20,}", token):
        fail("Invalid fine-grained PAT format.")
    hosts = ("github.com:\n    user: solrey3\n    git_protocol: https\n    oauth_token: "
             + token + "\n")
    files = {"hosts.yml": hosts,
             "config.yml": "git_protocol: https\nprompt: disabled\nversion: 1\n"}
    return {
        "apiVersion": "v1", "kind": "Secret", "type": "Opaque",
        "metadata": {"name": "pi-agent-github", "namespace": "pi-agent"},
        "data": {key: base64.b64encode(value.encode()).decode()
                 for key, value in files.items()},
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--reference", default=REFERENCE)
    parser.add_argument("--host", default="budchris@kilo")
    parser.add_argument("--apply", action="store_true",
                        help="provision only after separate deployment approval; default checks only")
    args = parser.parse_args()
    if args.host.startswith("-"):
        parser.error("invalid host")
    token = checked_token(args.reference)
    if not args.apply:
        print("Check only: no Kubernetes changes made.")
        return
    result = subprocess.run(
        ["ssh", "-o", "BatchMode=yes", args.host,
         "KUBECONFIG=/etc/rancher/k3s/k3s.yaml kubectl apply --server-side "
         "--field-manager=pi-agent-github-provisioner -f -"],
        input=json.dumps(secret_payload(token)).encode(), capture_output=True,
    )
    if result.returncode:
        fail("GitHub Secret provisioning failed.")
    print("Provisioned pi-agent-github through stdin; no credential values displayed.")


if __name__ == "__main__":
    try:
        main()
    except (OSError, UnicodeError, ValueError, KeyError, TypeError):
        fail("GitHub provisioning/check could not complete.")
