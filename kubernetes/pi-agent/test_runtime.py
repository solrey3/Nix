#!/usr/bin/env python3
"""Offline runtime Secret and policy checks; fixture credentials only."""
import base64
import contextlib
import io
import json
from pathlib import Path
import sys
import types
import unittest
from unittest.mock import patch

module = types.ModuleType('runtime')
exec(compile(Path(__file__).with_name('provision-runtime.py').read_text(),
             'provision-runtime.py', 'exec'), module.__dict__)
PULL = 'ghp_' + 'A' * 40
TAIL = 'tskey-auth-fixture-' + 'B' * 30
PRIVATE = '-----BEGIN OPENSSH PRIVATE KEY-----\nfixture\n-----END OPENSSH PRIVATE KEY-----\n'
PUBLIC = 'ssh-ed25519 AAAAfixture'
IMAGE = 'ghcr.io/solrey3/pi-agent-tools-private@sha256:' + 'c' * 64


class RuntimeTests(unittest.TestCase):
    def setUp(self):
        self.out = io.StringIO()
        self.redirect = contextlib.redirect_stdout(self.out)
        self.redirect.__enter__()

    def tearDown(self):
        self.redirect.__exit__(None, None, None)
        for value in [PULL, TAIL, PRIVATE]:
            self.assertNotIn(value, self.out.getvalue())

    def test_separate_secret_payloads(self):
        result = module.payload(PULL, TAIL, PRIVATE)
        secrets = {s['metadata']['name']: s for s in result['items']}
        self.assertEqual(set(secrets), {'pi-agent-registry', 'pi-agent-tailnet', 'pi-agent-tango-ssh'})
        self.assertTrue(all(s['metadata']['namespace'] == 'pi-agent' for s in secrets.values()))
        registry = secrets['pi-agent-registry']
        self.assertEqual(registry['type'], 'kubernetes.io/dockerconfigjson')
        docker = json.loads(base64.b64decode(registry['data']['.dockerconfigjson']))
        auth = base64.b64decode(docker['auths']['ghcr.io']['auth']).decode()
        self.assertEqual(auth, 'solrey3:' + PULL)
        self.assertEqual(set(secrets['pi-agent-tango-ssh']['data']), {'id_ed25519'})

    def test_default_does_not_touch_cluster(self):
        with patch.object(sys, 'argv', ['provision-runtime.py']), \
                patch.object(module, 'credentials', return_value=(PULL, TAIL, PRIVATE)), \
                patch.object(module.subprocess, 'run') as run:
            module.main()
        run.assert_not_called()

    def test_apply_requires_pinned_private_image(self):
        for image in ['', 'ghcr.io/solrey3/pi-durable-telegram:latest']:
            with patch.object(sys, 'argv', ['provision-runtime.py', '--apply', '--image', image]), \
                    patch.object(module, 'credentials') as credentials:
                with self.assertRaises(SystemExit):
                    module.main()
                credentials.assert_not_called()

    def test_public_package_rejected(self):
        with patch.object(sys, 'argv', ['provision-runtime.py', '--apply', '--image', IMAGE]), \
                patch.object(module, 'credentials', return_value=(PULL, TAIL, PRIVATE)), \
                patch.object(module, 'github_get', return_value=({'visibility': 'public', 'owner': {'login': 'solrey3'}}, {})), \
                patch.object(module.subprocess, 'run') as run:
            with self.assertRaises(SystemExit):
                module.main()
            run.assert_not_called()

    def test_apply_uses_stdin(self):
        def run(args, **kwargs):
            self.assertEqual(args[0], 'ssh')
            for value in [PULL, TAIL, PRIVATE]:
                self.assertFalse(any(value in a for a in args))
            self.assertIn('--server-side', args[-1])
            self.assertEqual(json.loads(kwargs['input'])['kind'], 'List')
            return types.SimpleNamespace(returncode=0)
        with patch.object(sys, 'argv', ['provision-runtime.py', '--apply', '--image', IMAGE]), \
                patch.object(module, 'credentials', return_value=(PULL, TAIL, PRIVATE)), \
                patch.object(module, 'github_get', return_value=({'visibility': 'private', 'owner': {'login': 'solrey3'}}, {})), \
                patch.object(module.subprocess, 'run', run):
            module.main()

    def test_console_token_reuse_rejected(self):
        refs = {module.PULL_REF: PULL, module.TAILNET_REF: TAIL,
                module.SSH_REF: PRIVATE, module.SSH_PUBLIC_REF: PUBLIC}
        with patch.object(module, 'read_reference', side_effect=refs.__getitem__), \
                patch.object(module, 'run', return_value=PULL.encode()), \
                patch.object(module, 'github_get') as api:
            with self.assertRaises(SystemExit):
                module.credentials()
            api.assert_not_called()

    def test_broad_pull_scope_rejected(self):
        refs = {module.PULL_REF: PULL, module.TAILNET_REF: TAIL,
                module.SSH_REF: PRIVATE, module.SSH_PUBLIC_REF: PUBLIC}
        with patch.object(module, 'read_reference', side_effect=refs.__getitem__), \
                patch.object(module, 'run', return_value=b'ghp_console'), \
                patch.object(module, 'github_get', return_value=({'login': 'solrey3'}, {'X-OAuth-Scopes': 'repo, read:packages'})):
            with self.assertRaises(SystemExit):
                module.credentials()


if __name__ == '__main__':
    unittest.main()
