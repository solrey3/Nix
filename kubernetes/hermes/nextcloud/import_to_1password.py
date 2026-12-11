"""Vault the supplied Nextcloud credentials without printing them or putting them in argv."""
import argparse
import json
from pathlib import Path
import re
import subprocess
import sys


def op(*args, stdin=None):
    result = subprocess.run(["op", *args], input=stdin, capture_output=True, text=True)
    if result.returncode:
        raise ValueError("1Password operation failed; authenticate op again. Source file retained.")
    return result.stdout


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", default="/tmp/nextcloud_selena_app_password")
    args = parser.parse_args()
    source = Path(args.source)
    source.chmod(0o600)
    values = {}
    for line in source.read_text().splitlines():
        if not line.strip():
            continue
        match = re.fullmatch(r"\s*(login|password)\s*[:=]\s*(.*?)\s*", line, re.I)
        if not match or match[1].lower() in values or not match[2]:
            raise ValueError("Unrecognized credential-file structure; source retained.")
        values[match[1].lower()] = match[2]
    if set(values) != {"login", "password"}:
        raise ValueError("Missing login or password; source retained.")
    op("whoami", "--format=json")
    vaults = [v for v in json.loads(op("vault", "list", "--format=json")) if v["name"] == "Homelab"]
    if len(vaults) != 1:
        raise ValueError("Expected one Homelab vault; source retained.")
    vault = vaults[0]["id"]
    existing = json.loads(op("item", "list", "--vault", vault, "--format=json"))
    if any(i.get("title") == "Nextcloud Selena" for i in existing):
        raise ValueError("Nextcloud Selena item already exists; refusing to overwrite. Source retained.")
    template = json.loads(op("item", "template", "get", "Login"))
    template["title"] = "Nextcloud Selena"
    template["urls"] = [{"href": "https://nextcloud.solr.net", "primary": True}]
    for field in template["fields"]:
        if field.get("id") == "username":
            field["value"] = values["login"]
        elif field.get("id") == "password":
            field["value"] = values["password"]
    item = json.loads(op("item", "create", "--vault", vault, "--format=json", "-", stdin=json.dumps(template)))
    for field, key in [("username", "login"), ("password", "password")]:
        stored = op("read", "--no-newline", f"op://{vault}/{item['id']}/{field}")
        if stored != values[key]:
            raise ValueError("Vault readback mismatch; source retained for investigation.")
    source.unlink()
    print("Saved and verified: Homelab / Nextcloud Selena. Temporary credential file removed.")


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError):
        print("Import not completed. Authenticate 1Password and retry; credential file retained.", file=sys.stderr)
        sys.exit(1)
