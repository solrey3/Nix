import contextlib
import importlib.util
import io
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

spec = importlib.util.spec_from_file_location("nc", Path(__file__).with_name("nc.py"))
nc = importlib.util.module_from_spec(spec)
spec.loader.exec_module(nc)


class ClientTests(unittest.TestCase):
    def setUp(self):
        self.client = nc.Client.__new__(nc.Client)

    def test_path_allowlist(self):
        for path in ["/remote.php/dav/calendars/user/personal/", "/index.php/apps/notes/api/v1/notes", "/ocs/v2.php/cloud/capabilities?format=json"]:
            self.assertEqual(self.client.path(path), path)
        for path in ["https://evil.example/", "//evil.example/", "/remote.php/dav/../admin", "/remote.php/dav/%252e%252e/admin", "/remote.php/dav/\\evil", "/ocs/v2.php/cloud/users", "/ocs/v2.php/cloud/user/other", "/settings/admin", "/index.php/apps/spreed/api/v4/room"]:
            with self.subTest(path=path), self.assertRaises(ValueError):
                self.client.path(path)

    def test_redirect_refused(self):
        self.assertIsNone(nc.NoRedirect().redirect_request(None, None, 302, "", {}, "https://evil.example"))

    def test_writes_require_apply_before_credentials(self):
        p = subprocess.run([sys.executable, str(Path(__file__).with_name("nc.py")), "request", "DELETE", "/remote.php/dav/files/user/test"], capture_output=True, text=True)
        self.assertEqual(p.returncode, 1)
        self.assertIn("Mutation refused", p.stderr)

    def test_output_never_overwrites(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "existing"
            p.write_text("keep")
            with self.assertRaises(FileExistsError):
                nc.emit(b"replace", {}, str(p))
            self.assertEqual(p.read_text(), "keep")
            link = Path(tmp) / "link"
            link.symlink_to(p)
            with self.assertRaises(FileExistsError):
                nc.emit(b"replace", {}, str(link))
            out = Path(tmp) / "new"
            with contextlib.redirect_stdout(io.StringIO()):
                nc.emit(b"new", {}, str(out))
            self.assertEqual(out.stat().st_mode & 0o777, 0o600)

    def test_ocs_errors_not_mistaken_for_success(self):
        import json
        from types import SimpleNamespace
        self.client.auth = "Basic fake-for-test"
        for code in (100, 200, 403):
            response = io.BytesIO(json.dumps({"ocs": {"meta": {"statuscode": code, "status": "ok" if code != 403 else "failure"}}}).encode())
            response.status = 200
            response.headers = {"Content-Type": "application/json"}
            self.client.opener = SimpleNamespace(open=lambda *args, **kwargs: response)
            if code == 403:
                with self.assertRaisesRegex(ValueError, "OCS API reported failure"):
                    self.client.request("GET", "/ocs/v2.php/cloud/capabilities?format=json")
            else:
                self.assertEqual(self.client.request("GET", "/ocs/v2.php/cloud/capabilities?format=json")[0], 200)

    def test_propfind_ignores_failed_properties(self):
        xml = b'''<d:multistatus xmlns:d="DAV:" xmlns:c="urn:ietf:params:xml:ns:caldav"><d:response><d:href>/remote.php/dav/calendars/user/personal/</d:href><d:propstat><d:prop><d:displayname>Personal</d:displayname><d:getetag>"abc"</d:getetag><d:resourcetype><d:collection/><c:calendar/></d:resourcetype><c:supported-calendar-component-set><c:comp name="VEVENT"/><c:comp name="VTODO"/></c:supported-calendar-component-set></d:prop><d:status>HTTP/1.1 200 OK</d:status></d:propstat><d:propstat><d:prop><d:displayname>Wrong</d:displayname></d:prop><d:status>HTTP/1.1 404 Not Found</d:status></d:propstat></d:response></d:multistatus>'''
        self.client.request = lambda *args: (207, {}, xml)
        result = self.client.propfind("/remote.php/dav/")[0]
        self.assertEqual(result["name"], "Personal")
        self.assertEqual(result["components"], ["VEVENT", "VTODO"])
        self.assertEqual(result["etag"], '"abc"')


if __name__ == "__main__":
    unittest.main()
