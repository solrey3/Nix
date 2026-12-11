#!/usr/bin/env python3
"""Stream approved 1Password fields to Kubernetes; never display secret values."""
import argparse
import base64
import json
import re
import subprocess
import sys


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--host", default="budchris@kilo")
    parser.add_argument("--reference", default="op://Homelab/DevilsPiBot/env")
    args = parser.parse_args()
    # Prevent an SSH option being interpreted as the destination.
    if args.host.startswith("-"):
        parser.error("invalid host")
    vault = subprocess.run(["op", "read", args.reference], capture_output=True)
    if vault.returncode:
        sys.exit("1Password read failed; authenticate op. Details suppressed.")
    values = {}
    for line in vault.stdout.decode().splitlines():
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        key, separator, value = line.partition("=")
        if not separator or key in values:
            sys.exit("Invalid credential env format; no cluster changes made.")
        values[key] = value
    expected = {
        "TELEGRAM_BOT_TOKEN": r"[0-9]{5,}:[A-Za-z0-9_-]{30,}",
        "TELEGRAM_ALLOWED_USER_IDS": r"[1-9][0-9]{0,15}(,[1-9][0-9]{0,15})*",
        "OPENROUTER_API_KEY": r"sk-or-[A-Za-z0-9_-]+",
    }
    if set(values) != set(expected) or any(
        re.fullmatch(pattern, values[key]) is None for key, pattern in expected.items()
    ):
        sys.exit("Credential fields failed validation; no cluster changes made.")
    secrets = []
    for name, keys in [
        ("pi-agent-telegram", ["TELEGRAM_BOT_TOKEN", "TELEGRAM_ALLOWED_USER_IDS"]),
        ("pi-agent-openrouter", ["OPENROUTER_API_KEY"]),
    ]:
        secrets.append({
            "apiVersion": "v1", "kind": "Secret", "type": "Opaque",
            "metadata": {"name": name, "namespace": "pi-agent"},
            "data": {key: base64.b64encode(values[key].encode()).decode() for key in keys},
        })
    result = subprocess.run(
        ["ssh", "-o", "BatchMode=yes", args.host,
         "KUBECONFIG=/etc/rancher/k3s/k3s.yaml kubectl apply --server-side "
         "--field-manager=pi-agent-secret-provisioner -f -"],
        input=json.dumps({"apiVersion": "v1", "kind": "List", "items": secrets}).encode(),
        capture_output=True,
    )
    if result.returncode:
        sys.exit("Secret provisioning failed; details suppressed. Check namespace and permissions.")
    print("Provisioned pi-agent-telegram and pi-agent-openrouter; no values displayed.")


if __name__ == "__main__":
    try:
        main()
    except (OSError, UnicodeError):
        sys.exit("Provisioning failed; details suppressed to protect credentials.")
