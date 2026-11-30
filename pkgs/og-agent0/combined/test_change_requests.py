"""Synthetic offline tests; no live socket, identities or service state touched."""
import contextlib
import json
import os
from pathlib import Path
import tempfile
import unittest
import uuid
from change_requests import CRRouter, CRStore, Denied

ROOT = Path(__file__).resolve().parent
AGENT, MAINTAINER = 995, 1000


def submit(**changes):
    return dict(version=1, op='cr-submit', requestId=str(uuid.uuid4()),
                target='synthetic Echo MPD configuration', summary='Synthetic change',
                requestedChange='Prepare an inert config diff for maintainer review.', **changes)


class Tests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix='cr-offline-', dir=ROOT)
        self.path = Path(self.tmp.name)
        self.store = CRStore(self.path, agent_uid=AGENT, maintainer_uid=MAINTAINER)

    def tearDown(self):
        self.store.close()
        self.tmp.cleanup()

    def events(self):
        return [row[0] for row in self.store.db.execute('SELECT event FROM audit ORDER BY sequence')]

    def accepted(self):
        request = submit()
        result = self.store.dispatch(AGENT, request)
        self.assertTrue(result['ok'])
        return request, result

    def record(self, receipt, sequence, state):
        return self.store.dispatch(MAINTAINER, dict(version=1, op='cr-record',
            receiptId=receipt, expectedSequence=sequence, state=state, evidenceSHA256='a'*64))

    def test_submit_and_read_only_status(self):
        request, result = self.accepted()
        status = self.store.dispatch(AGENT, dict(version=1, op='cr-status', receiptId=result['receiptId']))
        self.assertEqual(status['state'], 'submitted')
        self.assertFalse(status['approvalGranted'])
        self.assertEqual(status['execution'], 'external-maintainer-only')
        self.assertNotIn(request['requestedChange'], json.dumps(status))
        self.assertEqual(self.events(), ['submitted'])

    def test_agent_cannot_approve_apply_merge_cancel_or_record(self):
        _, result = self.accepted()
        for action in ['cr-approve', 'cr-apply', 'cr-merge', 'cr-cancel', 'cr-record', 'cr-list', 'cr-read']:
            reply = self.store.dispatch(AGENT, dict(version=1, op=action, receiptId=result['receiptId']))
            self.assertEqual(reply['error'], 'CR_OPERATION_DENIED')
        self.assertEqual(self.store._get(result['receiptId'])['state'], 'submitted')
        self.assertEqual(self.events().count('CR_OPERATION_DENIED'), 7)

    def test_extra_claimed_authority_and_execution_fields_denied_and_logged(self):
        for field in ['approvalRef', 'ownerAuthorized', 'source', 'command', 'path', 'callbackUrl', 'apply', 'role']:
            request = submit()
            request[field] = 'untrusted'
            self.assertFalse(self.store.dispatch(AGENT, request)['ok'])
        self.assertEqual(len(self.events()), 8)
        self.assertEqual(self.store.db.execute('SELECT count(*) FROM requests').fetchone()[0], 0)

    def test_exact_duplicate_and_conflicting_id_logged(self):
        request, result = self.accepted()
        duplicate = self.store.dispatch(AGENT, request)
        self.assertTrue(duplicate['duplicate'])
        self.assertEqual(duplicate['receiptId'], result['receiptId'])
        changed = dict(request, summary='Different request with reused ID')
        self.assertEqual(self.store.dispatch(AGENT, changed)['error'], 'CR_REPLAY_CONFLICT')
        self.assertEqual(self.events(), ['submitted', 'duplicate', 'CR_REPLAY_CONFLICT'])

    def test_maintainer_reads_private_request_not_agent(self):
        request, result = self.accepted()
        read = self.store.dispatch(MAINTAINER, dict(version=1, op='cr-read', receiptId=result['receiptId']))
        self.assertEqual(read['untrustedRequest'], request)
        self.assertEqual(read['authority'], 'REQUEST_ONLY_NOT_OWNER_APPROVAL')
        self.assertFalse(self.store.dispatch(AGENT, dict(version=1, op='cr-read', receiptId=result['receiptId']))['ok'])

    def test_external_maintainer_records_review_and_application(self):
        _, result = self.accepted()
        receipt = result['receiptId']
        for sequence, state in [(1, 'reviewing'), (2, 'waiting_owner'), (3, 'reviewing'),
                                (4, 'applying'), (5, 'applied')]:
            reply = self.record(receipt, sequence, state)
            self.assertTrue(reply['ok'])
            self.assertFalse(reply['approvalGranted'])
        self.assertEqual(self.store._get(receipt)['state'], 'applied')
        self.assertIn('state_applied', self.events())

    def test_stale_or_skipped_transition_rejected(self):
        _, result = self.accepted()
        self.assertEqual(self.record(result['receiptId'], 1, 'applied')['error'], 'CR_TRANSITION_DENIED')
        self.assertTrue(self.record(result['receiptId'], 1, 'reviewing')['ok'])
        self.assertEqual(self.record(result['receiptId'], 1, 'applying')['error'], 'CR_STALE_SEQUENCE')

    def test_agent_cannot_claim_maintainer_by_request_field(self):
        _, result = self.accepted()
        request = dict(version=1, op='cr-record', receiptId=result['receiptId'],
                       expectedSequence=1, state='reviewing', evidenceSHA256='b'*64,
                       uid=MAINTAINER)
        self.assertEqual(self.store.dispatch(AGENT, request)['error'], 'CR_OPERATION_DENIED')
        self.assertEqual(self.store.dispatch(1001, submit())['error'], 'CR_PEER_DENIED')

    def test_bounds_invalid_types_and_controls_logged(self):
        for changes in [dict(version=True), dict(requestId='bad'), dict(summary=''),
                        dict(target='x\x00y'), dict(requestedChange='x'*4097),
                        dict(requestedChange='\U0001f600'*600), dict(summary='\ud800')]:
            request = submit()
            request.update(changes)
            self.assertFalse(self.store.dispatch(AGENT, request)['ok'])
        self.assertEqual(len(self.events()), 7)

    def test_unknown_receipt_does_not_leak_other_request(self):
        self.assertEqual(self.store.dispatch(AGENT, dict(version=1, op='cr-status', receiptId='a'*32))['error'], 'CR_NOT_FOUND')

    def test_no_automatic_executor_or_repository_effect(self):
        before = set(self.path.iterdir())
        _, result = self.accepted()
        self.assertEqual(set(self.path.iterdir()), before)
        self.assertEqual(self.store._get(result['receiptId'])['state'], 'submitted')

    def test_restart_preserves_receipt_and_duplicate(self):
        request, result = self.accepted()
        self.store.close()
        self.store = CRStore(self.path, agent_uid=AGENT, maintainer_uid=MAINTAINER)
        self.assertEqual(self.store.dispatch(AGENT, request)['receiptId'], result['receiptId'])
        self.assertEqual(self.events(), ['submitted', 'duplicate'])

    def test_interrupted_application_is_unknown_never_replayed(self):
        _, result = self.accepted()
        self.record(result['receiptId'], 1, 'reviewing')
        self.record(result['receiptId'], 2, 'applying')
        self.store.close()
        self.store = CRStore(self.path, agent_uid=AGENT, maintainer_uid=MAINTAINER)
        self.assertEqual(self.store._get(result['receiptId'])['state'], 'unknown')
        self.assertEqual(self.record(result['receiptId'], 4, 'applying')['error'], 'CR_TRANSITION_DENIED')

    def test_identity_drift_fails_without_reset(self):
        self.accepted()
        self.store.close()
        try:
            with self.assertRaises(Denied):
                CRStore(self.path, agent_uid=996, maintainer_uid=MAINTAINER)
        finally:
            self.store = CRStore(self.path, agent_uid=AGENT, maintainer_uid=MAINTAINER)
        self.assertEqual(self.events(), ['submitted'])

    def test_second_writer_lock_refused(self):
        with self.assertRaises(OSError):
            CRStore(self.path, agent_uid=AGENT, maintainer_uid=MAINTAINER)

    def test_router_default_off_and_legacy_passthrough(self):
        class Existing:
            policy = {'agentUid': AGENT, 'workerUid': MAINTAINER}
            def dispatch(self, uid, request): return {'legacy': True}
        off = CRRouter(Existing())
        self.assertEqual(off.dispatch(AGENT, submit())['error'], 'CR_DISABLED')
        self.assertEqual(off.dispatch(AGENT, {'op': 'tango-status'}), {'legacy': True})
        on = CRRouter(Existing(), self.store)
        self.assertTrue(on.dispatch(AGENT, submit())['ok'])
        self.assertFalse(on.dispatch(AGENT, {'version': 1, 'op': 'cr-apply'})['ok'])

    def test_unsafe_state_directory_refused(self):
        with tempfile.TemporaryDirectory(dir=ROOT) as directory:
            os.chmod(directory, 0o755)
            with self.assertRaises(Denied):
                CRStore(directory, agent_uid=AGENT, maintainer_uid=MAINTAINER)

    def test_list_is_paginated_and_private(self):
        self.accepted()
        result = self.store.dispatch(MAINTAINER, dict(version=1, op='cr-list', after=''))
        self.assertEqual(len(result['requests']), 1)
        self.assertNotIn('requestedChange', json.dumps(result))

    def test_malformed_transport_metadata_is_logged_without_raw_input(self):
        class Existing:
            policy = {'agentUid': AGENT, 'workerUid': MAINTAINER}
        router = CRRouter(Existing(), self.store)
        router.audit_transport_failure(AGENT)
        self.assertEqual(self.events(), ['transport_rejected'])
        row = self.store.db.execute('SELECT * FROM audit').fetchone()
        self.assertEqual(row['actor'], AGENT)
        self.assertEqual(len(row['request_hash']), 64)

    def test_audit_storage_failure_does_not_ack_admission(self):
        self.store.db.execute("CREATE TRIGGER fail_audit BEFORE INSERT ON audit BEGIN SELECT RAISE(ABORT,'synthetic failure'); END")
        with self.assertRaises(Exception):
            self.store.dispatch(AGENT, submit())
        self.assertEqual(self.store.db.execute('SELECT count(*) FROM requests').fetchone()[0], 0)


if __name__ == '__main__':
    unittest.main()
