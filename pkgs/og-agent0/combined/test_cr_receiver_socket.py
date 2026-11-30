"""Real local Unix-socket fixture; maps the test UID to a synthetic Agent0.
No real Agent0 UID impersonation, live socket, service, credential or provider.
"""
import importlib.util
import json
import os
from pathlib import Path
import socket
import tempfile
import threading
import unittest
from change_requests import CRStore, CRRouter

ROOT = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location('cr_fixture_endpoint', ROOT/'og_agent0_endpoint.py')
endpoint = importlib.util.module_from_spec(spec)
spec.loader.exec_module(endpoint)


class Tests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix='og-cr-')
        self.addCleanup(self.temp.cleanup)
        root = Path(self.temp.name)
        state = root/'state'
        state.mkdir(mode=0o700)
        runtime = root/'run'
        runtime.mkdir(mode=0o710)
        self.agent = os.getuid()
        self.store = CRStore(state, agent_uid=self.agent, maintainer_uid=self.agent + 10000)
        self.addCleanup(self.store.close)
        class Existing:
            policy = {'agentUid': self.agent, 'workerUid': self.agent + 10000}
            def dispatch(self, uid, request):
                return {'ok': True, 'legacy': True}
        self.router = CRRouter(Existing(), self.store)
        self.path = str(runtime/'fixture.sock')
        self.receiver = endpoint.Receiver(self.router, self.path)
        self.addCleanup(self.receiver.close)

    def exchange(self, raw, lose_reply=False):
        replies, failures = [], []
        def client():
            try:
                with socket.socket(socket.AF_UNIX) as s:
                    s.settimeout(3)
                    s.connect(self.path)
                    s.sendall(raw)
                    s.shutdown(socket.SHUT_WR)
                    if lose_reply:
                        return
                    data = b''
                    while True:
                        part = s.recv(4096)
                        if not part:
                            break
                        data += part
                    replies.append(json.loads(data))
            except Exception as error:
                failures.append(type(error).__name__)
        worker = threading.Thread(target=client)
        worker.start()
        self.receiver.serve_one()
        worker.join(4)
        self.assertFalse(worker.is_alive())
        self.assertEqual(failures, [])
        return replies[0] if replies else None

    def request(self):
        return dict(version=1, op='cr-submit', requestId='11111111-1111-4111-8111-111111111111',
                    target='synthetic configuration', summary='synthetic test', requestedChange='inert proposal only')

    def test_submit_status_and_denied_apply_over_actual_peer_fence(self):
        reply = self.exchange(json.dumps(self.request()).encode()+b'\n')
        self.assertTrue(reply['ok'])
        status = self.exchange(json.dumps(dict(version=1, op='cr-status', receiptId=reply['receiptId'])).encode()+b'\n')
        self.assertEqual(status['state'], 'submitted')
        denied = self.exchange(b'{"version":1,"op":"cr-apply"}\n')
        self.assertEqual(denied['error'], 'CR_OPERATION_DENIED')

    def test_malformed_duplicate_key_is_audited_without_admission(self):
        reply = self.exchange(b'{"version":1,"op":"cr-submit","op":"cr-apply"}\n')
        self.assertEqual(reply['error'], 'DUPLICATE_JSON_KEY')
        self.assertEqual(self.store.db.execute('SELECT count(*) FROM requests').fetchone()[0], 0)
        self.assertEqual(self.store.db.execute('SELECT event FROM audit').fetchone()[0], 'transport_rejected')

    def test_lost_reply_commits_and_exact_request_recovers_original(self):
        raw = json.dumps(self.request()).encode()+b'\n'
        self.exchange(raw, lose_reply=True)
        reply = self.exchange(raw)
        self.assertTrue(reply['duplicate'])
        self.assertEqual(self.store.db.execute('SELECT count(*) FROM requests').fetchone()[0], 1)
        self.assertEqual(self.store.db.execute('SELECT count(*) FROM audit').fetchone()[0], 2)

    def test_legacy_dispatch_unchanged(self):
        reply = self.exchange(b'{"op":"legacy-fixture"}\n')
        self.assertEqual(reply, {'ok': True, 'legacy': True})
        self.assertEqual(self.store.db.execute('SELECT count(*) FROM requests').fetchone()[0], 0)


if __name__ == '__main__':
    unittest.main()
