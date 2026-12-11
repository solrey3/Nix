"""Scoped Nextcloud client; standard library only. Never prints connection credentials."""
import argparse
import base64
import json
import os
from pathlib import Path
import sys
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET

BASE = "https://nextcloud.solr.net"
DAV = "{DAV:}"
CAL = "{urn:ietf:params:xml:ns:caldav}"
CARD = "{urn:ietf:params:xml:ns:carddav}"
OC = "{http://owncloud.org/ns}"
MAX_RESPONSE = 16 * 1024 * 1024


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None  # Never forward Authorization to another host.


class Client:
    def __init__(self):
        root = Path(os.environ.get("NEXTCLOUD_SECRET_DIR", "/run/secrets/nextcloud"))
        self.user = (root / "username").read_text().strip()
        password = (root / "app-password").read_text().strip()
        self.auth = "Basic " + base64.b64encode((self.user + ":" + password).encode()).decode()
        self.opener = urllib.request.build_opener(NoRedirect)
        self.uid = urllib.parse.quote(self.user, safe="")

    def path(self, path):
        if not path.startswith("/") or path.startswith("//") or "#" in path:
            raise ValueError("Use an absolute API path on the configured Nextcloud host, not a URL")
        decoded = path.split("?", 1)[0]
        for _ in range(8):
            new = urllib.parse.unquote(decoded)
            if new == decoded:
                break
            decoded = new
        else:
            raise ValueError("Excessive path encoding")
        if "\\" in decoded or any(x in ("..", ".") for x in decoded.split("/")):
            raise ValueError("Path traversal is forbidden")
        roots = (
            "/remote.php/dav/",
            "/ocs/v2.php/cloud/capabilities",
            "/ocs/v2.php/cloud/user",
            "/ocs/v2.php/apps/activity/",
            "/ocs/v2.php/apps/notifications/",
            "/ocs/v2.php/apps/files_sharing/",
            "/ocs/v2.php/apps/user_status/",
            "/ocs/v2.php/apps/circles/",
            "/ocs/v2.php/apps/tables/",
            "/index.php/apps/notes/api/",
            "/index.php/apps/deck/api/",
        )
        # Explicitly exclude account/provisioning admin APIs and unapproved apps.
        clean = path.split("?", 1)[0]
        if not any(clean.startswith(p) for p in roots):
            raise ValueError("API path outside the personal-information integration allowlist")
        if clean.startswith("/ocs/v2.php/cloud/") and clean not in roots[1:3]:
            raise ValueError("Account administration is not supported")
        return path

    def request(self, method, path, data=None, headers=None):
        self.path(path)
        h = {"Authorization": self.auth, "OCS-APIRequest": "true", "Accept": "application/json", **(headers or {})}
        req = urllib.request.Request(BASE + path, data=data, headers=h, method=method)
        try:
            with self.opener.open(req, timeout=45) as response:
                body = response.read(MAX_RESPONSE + 1)
                if len(body) > MAX_RESPONSE:
                    raise ValueError("Response exceeds 16MiB; request a smaller resource")
                if path.startswith("/ocs/") and body:
                    content_type = response.headers.get("Content-Type", "")
                    if "json" in content_type:
                        meta = json.loads(body).get("ocs", {}).get("meta", {})
                        if meta.get("statuscode") not in (100, 200) or meta.get("status") not in (None, "ok"):
                            raise ValueError("Nextcloud OCS API reported failure; response body suppressed")
                return response.status, dict(response.headers), body
        except urllib.error.HTTPError as e:
            raise ValueError("Nextcloud HTTP " + str(e.code) + "; credentials and response body suppressed") from None
        except urllib.error.URLError:
            raise ValueError("Nextcloud connection failed; check DNS/TLS/connectivity") from None

    def propfind(self, path, depth="1"):
        data = b'''<?xml version="1.0"?><d:propfind xmlns:d="DAV:" xmlns:c="urn:ietf:params:xml:ns:caldav" xmlns:a="urn:ietf:params:xml:ns:carddav" xmlns:oc="http://owncloud.org/ns"><d:prop><d:displayname/><d:resourcetype/><d:getetag/><d:getcontentlength/><d:getcontenttype/><d:current-user-principal/><c:calendar-home-set/><a:addressbook-home-set/><c:supported-calendar-component-set/><oc:permissions/></d:prop></d:propfind>'''
        _, _, body = self.request("PROPFIND", path, data, {"Depth": depth, "Content-Type": "application/xml"})
        result = []
        for response in ET.fromstring(body).findall(DAV + "response"):
            row = {"href": response.findtext(DAV + "href")}
            # Only trust properties from successful propstat blocks.
            for stat in response.findall(DAV + "propstat"):
                if " 200 " not in (stat.findtext(DAV + "status") or ""):
                    continue
                prop = stat.find(DAV + "prop")
                if prop is None:
                    continue
                for tag, key in [(DAV + "displayname", "name"), (DAV + "getetag", "etag"), (DAV + "getcontentlength", "bytes"), (DAV + "getcontenttype", "content_type"), (OC + "permissions", "permissions")]:
                    if prop.find(tag) is not None:
                        row[key] = prop.findtext(tag)
                types = prop.find(DAV + "resourcetype")
                if types is not None:
                    row["types"] = [e.tag.rsplit("}", 1)[-1] for e in types]
                comps = prop.find(CAL + "supported-calendar-component-set")
                if comps is not None:
                    row["components"] = [e.get("name") for e in comps]
                for tag, key in [(DAV + "current-user-principal", "principal"), (CAL + "calendar-home-set", "calendar_home"), (CARD + "addressbook-home-set", "addressbook_home")]:
                    elem = prop.find(tag)
                    if elem is not None:
                        row[key] = elem.findtext(DAV + "href")
            result.append(row)
        return result

    def discover(self):
        root = self.propfind("/remote.php/dav/", "0")
        principal = next((r["principal"] for r in root if r.get("principal")), None)
        if not principal:
            raise ValueError("DAV server did not return the authenticated principal")
        props = self.propfind(principal, "0")
        cal = next((r["calendar_home"] for r in props if r.get("calendar_home")), None)
        cards = next((r["addressbook_home"] for r in props if r.get("addressbook_home")), None)
        return {"server": BASE, "calendars_and_tasks": self.propfind(cal) if cal else [], "addressbooks": self.propfind(cards) if cards else [], "files_root": "/remote.php/dav/files/" + self.uid + "/"}


def emit(body, headers, output=None):
    if output:
        p = Path(output)
        # Exclusive creation: don't overwrite local files or follow existing symlinks.
        fd = os.open(p, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "wb") as f:
            f.write(body)
        print(json.dumps({"saved": str(p), "bytes": len(body)}))
    elif "json" in headers.get("Content-Type", headers.get("content-type", "")):
        print(json.dumps(json.loads(body), ensure_ascii=False, indent=2))
    else:
        try:
            print(body.decode("utf-8"))
        except UnicodeDecodeError:
            raise ValueError("Binary content requires --output") from None


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("capabilities")
    sub.add_parser("discover")
    ls = sub.add_parser("files")
    ls.add_argument("path", nargs="?", default="")
    ls.add_argument("--depth", choices=["0", "1"], default="1")
    req = sub.add_parser("request")
    req.add_argument("method", choices=["GET", "PROPFIND", "REPORT", "POST", "PUT", "PATCH", "DELETE", "MKCOL", "MOVE", "COPY"])
    req.add_argument("path")
    req.add_argument("--data-file")
    req.add_argument("--content-type", default="application/json")
    req.add_argument("--depth", choices=["0", "1"])
    req.add_argument("--if-match")
    req.add_argument("--create-only", action="store_true")
    req.add_argument("--destination", help="Same-server path for MOVE/COPY")
    req.add_argument("--output")
    req.add_argument("--apply", action="store_true", help="Required for writes; does not replace user approval")
    args = parser.parse_args()
    if args.command == "request" and args.method not in ("GET", "PROPFIND", "REPORT") and not args.apply:
        raise ValueError("Mutation refused: obtain user approval, then use --apply")
    client = Client()
    if args.command == "capabilities":
        _, headers, body = client.request("GET", "/ocs/v2.php/cloud/capabilities?format=json")
        emit(body, headers)
    elif args.command == "discover":
        print(json.dumps(client.discover(), ensure_ascii=False, indent=2))
    elif args.command == "files":
        path = "/remote.php/dav/files/" + client.uid + "/" + urllib.parse.quote(args.path.lstrip("/"), safe="/")
        print(json.dumps(client.propfind(path, args.depth), ensure_ascii=False, indent=2))
    else:
        h = {"Content-Type": args.content_type}
        if args.depth:
            h["Depth"] = args.depth
        if args.if_match:
            h["If-Match"] = args.if_match
        if args.create_only:
            h["If-None-Match"] = "*"
        if args.destination:
            h["Destination"] = BASE + client.path(args.destination)
            h["Overwrite"] = "F"
        if args.method in ("MOVE", "COPY") and not args.destination:
            raise ValueError("MOVE/COPY requires --destination (overwriting is disabled)")
        data = Path(args.data_file).read_bytes() if args.data_file else None
        status, headers, body = client.request(args.method, args.path, data, h)
        if body:
            emit(body, headers, args.output)
        else:
            print(json.dumps({"status": status}))


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError, ET.ParseError) as e:
        # Don't dump tracebacks, request headers, or credential contents.
        print("Nextcloud error: " + (str(e) if isinstance(e, ValueError) else type(e).__name__), file=sys.stderr)
        sys.exit(1)
