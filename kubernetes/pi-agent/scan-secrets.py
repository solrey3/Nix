#!/usr/bin/env python3
"""Exact-value leak check. Prints only PASS/FAIL; never matching content."""
import argparse
import json
from pathlib import Path
import subprocess
import sys
import tarfile


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--image", help="local Docker archive, optional")
    parser.add_argument("--logs", help="bounded operator log file, optional")
    parser.add_argument("--auth-file", type=Path,
                        default=Path.home() / ".local/state/pi-agent-bootstrap/auth.json")
    parser.add_argument("--reference", default="op://Homelab/DevilsPiBot/env")
    parser.add_argument("--github-reference", default=(
        "op://3hkarpta4if4ybjz3ne464eofi/"
        "x6c5lssptfrgubc4tfwgwuhmdq/3vmdsyz3pkkhq4huxztvncrfea"))
    parser.add_argument("--runtime-secrets", action="store_true",
                        help="also scan for the tailnet key, dedicated SSH key and pull PAT")
    parser.add_argument("--secret-reference", action="append", default=[],
                        help="additional private reference to scan for (e.g. backup identity)")
    args = parser.parse_args()
    result = subprocess.run(["op", "read", args.reference], capture_output=True)
    if result.returncode:
        sys.exit("FAIL: unable to read vault reference; details suppressed")
    values = []
    for line in result.stdout.decode().splitlines():
        key, _, value = line.partition("=")
        if key in {"TELEGRAM_BOT_TOKEN", "OPENROUTER_API_KEY"} and value:
            values.append(value)
    if len(values) != 2:
        sys.exit("FAIL: expected credential fields missing")
    auth = json.loads(args.auth_file.read_text())
    for credential in auth.values():
        if isinstance(credential, dict):
            values.extend(credential[k] for k in ["access", "refresh", "id_token"]
                          if isinstance(credential.get(k), str) and credential[k])
    references = [args.github_reference] + args.secret_reference
    if args.runtime_secrets:
        references += ["op://Homelab/Pi Agent Tailscale/auth-key",
                       "op://Homelab/Pi Agent Tango SSH/private-key",
                       "op://3hkarpta4if4ybjz3ne464eofi/mjtpriqyo5hmjblwdnxpqln5ze/zw2e4nnjs6fiieec5ljzejswb4"]
    for reference in references:
        result = subprocess.run(["op", "read", reference], capture_output=True)
        if result.returncode:
            sys.exit("FAIL: unable to read an additional reference; details suppressed")
        text = result.stdout.decode()
        if "-----BEGIN OPENSSH PRIVATE KEY-----" in text:
            # PEM headers are public/common, not secret values to match separately.
            values.append(text.strip())
        else:
            values.extend(line.strip() for line in text.splitlines()
                          if line.strip() and not line.lstrip().startswith("#"))
    needles = [v.encode() for v in values]
    overlap = max(map(len, needles)) - 1

    def scan(stream):
        tail = b""
        while block := stream.read(1024 * 1024):
            data = tail + block
            if any(value in data for value in needles):
                sys.exit("FAIL: credential value found; content and location suppressed")
            tail = data[-overlap:]

    root = Path(__file__).resolve().parents[2]
    paths = list((root / "kubernetes/pi-agent").rglob("*")) + [
        root / "docs/pi-agent.md", root / "docs/pi-agent-tools-plan.md",
        root / "modules/nixos/k3s-cluster.nix", root / "hosts/kilo/default.nix",
        root / "hosts/tango/default.nix"]
    if args.logs:
        paths.append(Path(args.logs))
    for path in paths:
        if path.is_file():
            with path.open("rb") as stream:
                scan(stream)
    if args.image:
        with tarfile.open(args.image, "r:*") as archive:
            for member in archive:
                if member.isfile():
                    with archive.extractfile(member) as stream:
                        scan(stream)
    print("PASS: no reference credential values in reviewed files/image/logs")


if __name__ == "__main__":
    try:
        main()
    except (OSError, UnicodeError, ValueError, tarfile.TarError):
        sys.exit("FAIL: scan could not complete; details suppressed")
