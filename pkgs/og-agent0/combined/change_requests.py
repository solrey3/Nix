"""DRAFT: private submit/status CR journal; deliberately contains no executor.

Authenticated UID must come from the existing receiver's kernel SO_PEERCRED.
No caller identity/approval assertion, subprocess, network or repository mutation.
Maintainer records are bookkeeping, not proof of human approval or applied state.
"""
import contextlib
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import sqlite3
import stat
import time
import uuid

OPS = {'cr-submit', 'cr-status', 'cr-list', 'cr-read', 'cr-record'}
TRANSITIONS = {
    'submitted': {'reviewing', 'rejected'},
    'reviewing': {'waiting_owner', 'applying', 'rejected'},
    'waiting_owner': {'reviewing', 'rejected'},
    'applying': {'applied', 'failed', 'unknown'},
    'applied': set(), 'rejected': set(), 'failed': set(), 'unknown': set(),
}
UUID = re.compile(r'[a-f0-9]{8}-[a-f0-9]{4}-4[a-f0-9]{3}-[89ab][a-f0-9]{3}-[a-f0-9]{12}')
SHA = re.compile(r'[a-f0-9]{64}')
RID = re.compile(r'[a-f0-9]{32}')


class Denied(Exception):
    def __init__(self, code):
        self.code = code
        super().__init__(code)


def require(value, code='CR_INVALID_REQUEST'):
    if not value:
        raise Denied(code)


def exact(value, keys):
    require(type(value) is dict and set(value) == set(keys))


def canonical(value):
    try:
        data = json.dumps(value, sort_keys=True, separators=(',', ':'),
                          ensure_ascii=True, allow_nan=False).encode('ascii')
    except (ValueError, TypeError, RecursionError):
        raise Denied('CR_INVALID_REQUEST') from None
    require(len(data) <= 16384, 'CR_FRAME_LIMIT')
    return data


def digest(data):
    return hashlib.sha256(data).hexdigest()


def text(value, limit):
    require(type(value) is str and bool(value.strip()))
    try:
        require(len(value.encode('utf-8')) <= limit)
    except UnicodeError:
        raise Denied('CR_INVALID_REQUEST') from None
    require(all(ord(c) >= 32 or c in '\n\t' for c in value))


class CRStore:
    def __init__(self, state, *, agent_uid, maintainer_uid, clock=None):
        require(type(agent_uid) is int and type(maintainer_uid) is int
                and agent_uid != maintainer_uid, 'CR_IDENTITY_CONFIGURATION')
        self.agent_uid, self.maintainer_uid = agent_uid, maintainer_uid
        self.clock = clock or (lambda: int(time.time() * 1000))
        state = Path(state)  # Trusted startup path, never a request field.
        info = state.lstat()
        require(stat.S_ISDIR(info.st_mode) and info.st_uid == os.getuid()
                and stat.S_IMODE(info.st_mode) == 0o700, 'CR_UNSAFE_STATE')
        self.lock = os.open(state/'receiver.lock', os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
        try:
            fcntl.flock(self.lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            info = os.fstat(self.lock)
            require(stat.S_ISREG(info.st_mode) and info.st_uid == os.getuid()
                    and info.st_nlink == 1 and stat.S_IMODE(info.st_mode) == 0o600, 'CR_UNSAFE_STATE')
            path = state/'requests.sqlite'
            fd = os.open(path, os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
            try:
                info = os.fstat(fd)
                require(stat.S_ISREG(info.st_mode) and info.st_uid == os.getuid()
                        and info.st_nlink == 1 and stat.S_IMODE(info.st_mode) == 0o600, 'CR_UNSAFE_STATE')
            finally:
                os.close(fd)
            self.db = sqlite3.connect(path, isolation_level=None)
            self.db.row_factory = sqlite3.Row
            self.db.executescript('''PRAGMA journal_mode=DELETE; PRAGMA synchronous=FULL;
                PRAGMA max_page_count=8192;
                CREATE TABLE IF NOT EXISTS metadata(key TEXT PRIMARY KEY,value TEXT);
                CREATE TABLE IF NOT EXISTS requests(
                  receipt TEXT PRIMARY KEY, actor INTEGER NOT NULL, request_id TEXT NOT NULL,
                  hash TEXT NOT NULL, payload BLOB NOT NULL, state TEXT NOT NULL,
                  sequence INTEGER NOT NULL, created INTEGER NOT NULL, updated INTEGER NOT NULL,
                  UNIQUE(actor,request_id));
                CREATE TABLE IF NOT EXISTS audit(
                  sequence INTEGER PRIMARY KEY AUTOINCREMENT, at INTEGER NOT NULL,
                  actor INTEGER NOT NULL, event TEXT NOT NULL, request_hash TEXT NOT NULL,
                  receipt TEXT, evidence_hash TEXT);''')
            identity = json.dumps([1, agent_uid, maintainer_uid])
            with self.transaction():
                old = self.db.execute("SELECT value FROM metadata WHERE key='identity'").fetchone()
                require(old is None or old[0] == identity, 'CR_MIGRATION_REQUIRED')
                self.db.execute("INSERT OR IGNORE INTO metadata VALUES('identity',?)", (identity,))
                for row in self.db.execute("SELECT * FROM requests WHERE state='applying'").fetchall():
                    self._update(row, 'unknown', maintainer_uid, 'interrupted', None)
        except BaseException:
            if hasattr(self, 'db'):
                self.db.close()
            os.close(self.lock)
            raise

    @contextlib.contextmanager
    def transaction(self):
        self.db.execute('BEGIN IMMEDIATE')
        try:
            yield
            self.db.execute('COMMIT')
        except BaseException:
            self.db.execute('ROLLBACK')
            raise

    def close(self):
        self.db.close()
        os.close(self.lock)

    def audit(self, uid, event, hashed, receipt=None, evidence=None):
        self.db.execute('INSERT INTO audit(at,actor,event,request_hash,receipt,evidence_hash) VALUES(?,?,?,?,?,?)',
                        (self.clock(), uid, event, hashed, receipt, evidence))

    def _get(self, receipt):
        require(type(receipt) is str and RID.fullmatch(receipt))
        row = self.db.execute('SELECT * FROM requests WHERE receipt=?', (receipt,)).fetchone()
        require(row is not None, 'CR_NOT_FOUND')
        return row

    def view(self, row):
        return {'version': 1, 'receiptId': row['receipt'], 'inputSHA256': row['hash'],
                'state': row['state'], 'sequence': row['sequence'],
                'createdAt': row['created'], 'updatedAt': row['updated'],
                'execution': 'external-maintainer-only', 'approvalGranted': False}

    def _update(self, row, state, uid, hashed, evidence):
        self.db.execute('UPDATE requests SET state=?,sequence=sequence+1,updated=? WHERE receipt=?',
                        (state, self.clock(), row['receipt']))
        self.audit(uid, 'state_' + state, hashed, row['receipt'], evidence)
        return self._get(row['receipt'])

    def dispatch(self, uid, request):
        # Canonicalization is bounded again; receiver must enforce its raw frame
        # cap and log malformed frame metadata before this layer is reached.
        try:
            raw = canonical(request)
            hashed = digest(raw)
        except Denied as error:
            with self.transaction():
                self.audit(uid, 'invalid_request', digest(b'INVALID_OR_OVERSIZE'))
            return {'ok': False, 'error': error.code}
        with self.transaction():
            try:
                require(type(uid) is int and uid in (self.agent_uid, self.maintainer_uid), 'CR_PEER_DENIED')
                require(type(request) is dict and request.get('version') == 1
                        and type(request.get('version')) is int)
                op = request.get('op')
                permitted = {'cr-submit', 'cr-status'} if uid == self.agent_uid else {'cr-list', 'cr-read', 'cr-record'}
                require(type(op) is str and op in permitted, 'CR_OPERATION_DENIED')
                if op == 'cr-submit':
                    exact(request, {'version', 'op', 'requestId', 'target', 'summary', 'requestedChange'})
                    require(len(raw) <= 6000, 'CR_FRAME_LIMIT')
                    require(type(request['requestId']) is str and UUID.fullmatch(request['requestId']))
                    for key, limit in [('target', 256), ('summary', 512), ('requestedChange', 4096)]:
                        text(request[key], limit)
                    old = self.db.execute('SELECT * FROM requests WHERE actor=? AND request_id=?',
                                          (uid, request['requestId'])).fetchone()
                    if old is not None:
                        require(old['hash'] == hashed, 'CR_REPLAY_CONFLICT')
                        self.audit(uid, 'duplicate', hashed, old['receipt'])
                        return {'ok': True, 'duplicate': True, **self.view(old)}
                    require(self.db.execute('SELECT count(*) FROM requests').fetchone()[0] < 1000, 'CR_CAPACITY')
                    receipt, now = uuid.uuid4().hex, self.clock()
                    self.db.execute('INSERT INTO requests VALUES(?,?,?,?,?,?,?,?,?)',
                                    (receipt, uid, request['requestId'], hashed, raw, 'submitted', 1, now, now))
                    self.audit(uid, 'submitted', hashed, receipt)
                    return {'ok': True, 'duplicate': False, **self.view(self._get(receipt))}
                if op == 'cr-list':
                    exact(request, {'version', 'op', 'after'})
                    require(type(request['after']) is str and (request['after'] == '' or RID.fullmatch(request['after'])))
                    rows = self.db.execute('SELECT * FROM requests WHERE receipt>? ORDER BY receipt LIMIT 16',
                                           (request['after'],)).fetchall()
                    return {'ok': True, 'requests': [self.view(row) for row in rows],
                            'next': rows[-1]['receipt'] if len(rows) == 16 else None}
                keys = {'version', 'op', 'receiptId'}
                if op == 'cr-record':
                    keys |= {'expectedSequence', 'state', 'evidenceSHA256'}
                exact(request, keys)
                row = self._get(request['receiptId'])
                if op == 'cr-status':
                    require(row['actor'] == uid, 'CR_NOT_FOUND')
                    return {'ok': True, **self.view(row)}
                if op == 'cr-read':
                    return {'ok': True, **self.view(row), 'untrustedRequest': json.loads(row['payload']),
                            'authority': 'REQUEST_ONLY_NOT_OWNER_APPROVAL'}
                require(type(request['expectedSequence']) is int and request['expectedSequence'] == row['sequence'], 'CR_STALE_SEQUENCE')
                require(type(request['state']) is str and request['state'] in TRANSITIONS[row['state']], 'CR_TRANSITION_DENIED')
                evidence = request['evidenceSHA256']
                require(type(evidence) is str and SHA.fullmatch(evidence))
                row = self._update(row, request['state'], uid, hashed, evidence)
                return {'ok': True, **self.view(row)}
            except Denied as error:
                # Return only after this rejection has durably committed. No raw
                # rejected body, error text, caller keys or prose is exported.
                self.audit(uid, error.code, hashed)
                return {'ok': False, 'error': error.code}


class CRRouter:
    """Default-off compositional adapter around the existing combined store."""
    def __init__(self, existing, cr=None):
        self.existing, self.cr = existing, cr
        self.policy = existing.policy
        if cr is not None:
            require(cr.agent_uid == self.policy['agentUid']
                    and cr.maintainer_uid == self.policy['workerUid'], 'CR_IDENTITY_CONFIGURATION')

    def transaction(self):
        return self.existing.transaction()

    def expire(self):
        return self.existing.expire()

    def audit_transport_failure(self, uid):
        # Malformed frames cannot safely be classified as CR versus legacy.
        # Record metadata only for the authenticated ingress; never raw bytes.
        if self.cr is not None:
            with self.cr.transaction():
                self.cr.audit(uid, 'transport_rejected', digest(b'INVALID_FRAME'))

    def dispatch(self, uid, request):
        op = request.get('op') if type(request) is dict else None
        if type(op) is str and op.startswith('cr-'):
            if self.cr is None:
                return {'ok': False, 'error': 'CR_DISABLED'}
            return self.cr.dispatch(uid, request)
        return self.existing.dispatch(uid, request)
