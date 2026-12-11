#!/usr/bin/env python3
"""Offline operator-tool tests: fake credentials only; no API or cluster calls."""
import base64
import contextlib
import io
import json
from pathlib import Path
import subprocess
import sys
import types
import unittest
from unittest.mock import patch
import urllib.error

# Avoid repository __pycache__ files.
module = types.ModuleType("provision_github")
exec(compile(Path(__file__).with_name("provision-github.py").read_text(),
             "provision-github.py", "exec"), module.__dict__)
TOKEN = "github_pat_" + "A" * 40
CONSOLE = "ghp_" + "B" * 40


class GithubProvisioningTests(unittest.TestCase):
    def setUp(self):
        self.output = io.StringIO()
        self.redirect = contextlib.redirect_stdout(self.output)
        self.redirect.__enter__()
        self.commands = []

    def tearDown(self):
        self.redirect.__exit__(None, None, None)
        self.assertNotIn(TOKEN, self.output.getvalue())
        self.assertNotIn(CONSOLE, self.output.getvalue())

    def run_command(self, argv, **kwargs):
        self.commands.append((argv, kwargs))
        self.assertFalse(any(TOKEN in arg or CONSOLE in arg for arg in argv))
        if argv[0] == "op":
            return subprocess.CompletedProcess(argv, 0, (TOKEN + "\n").encode())
        if argv[0] == "gh":
            return subprocess.CompletedProcess(argv, 0, (CONSOLE + "\n").encode())
        self.assertEqual(argv[0], "ssh")
        self.assertIn("--server-side", argv[-1])
        payload = json.loads(kwargs["input"])
        self.assertEqual(payload["metadata"], {"name": "pi-agent-github", "namespace": "pi-agent"})
        hosts = base64.b64decode(payload["data"]["hosts.yml"]).decode()
        self.assertIn("oauth_token: " + TOKEN, hosts)
        return subprocess.CompletedProcess(argv, 0)

    @staticmethod
    def api(_token, path):
        if path == "/user":
            return {"login": "solrey3"}
        return [{"id": 1, "owner": {"login": "solrey3"}},
                {"id": 2, "owner": {"login": "solrey3"}}]

    def test_default_only_checks(self):
        with patch.object(sys, "argv", ["provision-github.py"]), \
                patch.object(module.subprocess, "run", self.run_command), \
                patch.object(module, "github_get", self.api):
            module.main()
        self.assertEqual([a[0][0] for a in self.commands], ["op", "gh"])
        self.assertIn("Check only", self.output.getvalue())

    def test_apply_uses_secret_stdin_only(self):
        with patch.object(sys, "argv", ["provision-github.py", "--apply"]), \
                patch.object(module.subprocess, "run", self.run_command), \
                patch.object(module, "github_get", self.api):
            module.main()
        self.assertEqual([a[0][0] for a in self.commands], ["op", "gh", "ssh"])

    def test_console_reuse_rejected(self):
        def run(argv, **_kwargs):
            return subprocess.CompletedProcess(argv, 0, TOKEN.encode())
        with patch.object(module.subprocess, "run", run), \
                patch.object(module, "github_get") as api:
            with self.assertRaises(SystemExit) as error:
                module.checked_token(module.REFERENCE)
            api.assert_not_called()
        self.assertIn("console credential", str(error.exception))

    def test_missing_private_repository_rejected(self):
        def api(token, path):
            result = self.api(token, path)
            return result[:1] if path != "/user" and token == TOKEN else result
        with patch.object(module.subprocess, "run", self.run_command), \
                patch.object(module, "github_get", api):
            with self.assertRaises(SystemExit) as error:
                module.checked_token(module.REFERENCE)
        self.assertIn("cannot see 1 of 2", str(error.exception))
        self.assertNotIn("ssh", [a[0][0] for a in self.commands])

    def test_wrong_identity_rejected(self):
        with patch.object(module.subprocess, "run", self.run_command), \
                patch.object(module, "github_get", return_value={"login": "someone-else"}):
            with self.assertRaises(SystemExit):
                module.checked_token(module.REFERENCE)

    def test_vault_failure_rejected(self):
        with patch.object(module.subprocess, "run", return_value=subprocess.CompletedProcess([], 1)):
            with self.assertRaises(SystemExit):
                module.checked_token(module.REFERENCE)

    def test_newline_or_classic_token_rejected(self):
        for value in [CONSOLE, TOKEN + "\ninjected: value"]:
            with self.assertRaises(SystemExit):
                module.secret_payload(value)

    def test_api_error_body_not_displayed(self):
        def request(req, **_kwargs):
            self.assertEqual(req.get_method(), "GET")
            raise urllib.error.HTTPError(req.full_url, 403, "Forbidden", {}, io.BytesIO(TOKEN.encode()))
        with patch.object(module.urllib.request, "urlopen", request):
            with self.assertRaises(SystemExit) as error:
                module.github_get(TOKEN, "/user")
        self.assertIn("HTTP 403", str(error.exception))
        self.assertNotIn(TOKEN, str(error.exception))


if __name__ == "__main__":
    unittest.main()
