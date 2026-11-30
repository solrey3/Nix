"""OFFLINE/default-off Tango status dispatcher. No inventory schema/policy edits.

Only trusted receiver construction can attach this capability. Request data cannot
select targets, properties, code, paths, enablement, callers or execution policy.
"""
import contextlib
import fcntl
import hashlib
import json
import os
import pathlib
import re
import sqlite3
import stat
import threading
import time

CAPABILITY = 'fleet.tango.agent0-status.read'
OP = 'tango-agent0-status'
UNITS = ('agent0.service', 'og-agent0-ingress.service')
STATES = frozenset(('active', 'inactive', 'failed', 'activating', 'deactivating',
                    'reloading', 'maintenance', 'refreshing', 'unknown'))
MAX_TIME = 8_640_000_000_000_000
MAX_TASK = 9_007_199_254_740_991
MAX_TTL_MS = 30_000
OBSERVATION_MS = 2_000
MIN_INTERVAL_MS = 1_000
MAX_HISTORY = 1024
TASK = re.compile(r'durable-v1-([1-9][0-9]{0,15})\Z')


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(',', ':'), ensure_ascii=True)


class StatusDenied(Exception):
    def __init__(self, code):
        super().__init__(code)
        self.code = code


def require(condition, code='INVALID_STATUS_REQUEST'):
    if not condition:
        raise StatusDenied(code)


def is_time(value):
    return type(value) is int and 0 < value <= MAX_TIME


def validate_request(request):
    require(type(request) is dict and set(request) == {'version', 'op', 'parentTaskId', 'expiresAt'})
    require(type(request['version']) is int and request['version'] == 1 and request['op'] == OP)
    task = request['parentTaskId']
    require(type(task) is str and TASK.fullmatch(task) is not None)
    require(int(TASK.fullmatch(task)[1]) <= MAX_TASK)
    require(is_time(request['expiresAt']))
    return canonical(request)


def failure(task, state, code):
    return {'version': 1, 'capability': CAPABILITY, 'parentTaskId': task,
            'state': state, 'code': code}


class StatusStore:
    """Separate, bounded, FULL-synchronous journal; never opens receipts.sqlite.

    One committed running key precedes any collector call. No automatic retry,
    expiry reset, pruning, inventory policy migration or generic executor.
    """
    def __init__(self, path, *, agent_uid, collector, enabled=False, clock=None, monotonic=None):
        require(enabled is True, 'CAPABILITY_DISABLED')
        require(type(agent_uid) is int and agent_uid >= 0, 'INVALID_STATUS_CONFIGURATION')
        require(callable(collector), 'INVALID_STATUS_CONFIGURATION')
        self.agent_uid = agent_uid
        self.collector = collector
        self.clock = clock or (lambda: time.time_ns() // 1_000_000)
        self.monotonic = monotonic or time.monotonic
        self._gate = threading.Lock()
        self.path = pathlib.Path(path)
        if not self.path.exists():
            self.path.mkdir(mode=0o700)
        s = self.path.lstat()
        require(stat.S_ISDIR(s.st_mode) and s.st_uid == os.getuid() and stat.S_IMODE(s.st_mode) == 0o700,
                'UNSAFE_STATUS_STATE')
        self.lock = os.open(self.path / 'status.lock', os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
        self.db = None
        try:
            s = os.fstat(self.lock)
            require(stat.S_ISREG(s.st_mode) and s.st_uid == os.getuid() and stat.S_IMODE(s.st_mode) == 0o600,
                    'UNSAFE_STATUS_STATE')
            try:
                fcntl.flock(self.lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except OSError:
                raise StatusDenied('STATUS_ALREADY_RUNNING') from None
            dbpath = self.path / 'status.sqlite'
            fd = os.open(dbpath, os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
            try:
                s = os.fstat(fd)
                require(stat.S_ISREG(s.st_mode) and s.st_uid == os.getuid() and stat.S_IMODE(s.st_mode) == 0o600,
                        'UNSAFE_STATUS_STATE')
            finally:
                os.close(fd)
            self.db = sqlite3.connect(dbpath, isolation_level=None, timeout=1, check_same_thread=False)
            self.db.row_factory = sqlite3.Row
            self.db.executescript('''PRAGMA journal_mode=WAL; PRAGMA synchronous=FULL;
                PRAGMA max_page_count=1024; PRAGMA wal_autocheckpoint=16;
                CREATE TABLE IF NOT EXISTS metadata(key TEXT PRIMARY KEY,value TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS requests(
                  task TEXT PRIMARY KEY, input TEXT NOT NULL, state TEXT NOT NULL,
                  admitted INTEGER NOT NULL, expires INTEGER NOT NULL, response TEXT);
            ''')
            binding = hashlib.sha256(canonical({'version': 1, 'agentUid': agent_uid,
                'capability': CAPABILITY, 'op': OP, 'host': 'tango', 'units': UNITS,
                'maxTtlMs': MAX_TTL_MS, 'observationMs': OBSERVATION_MS,
                'minIntervalMs': MIN_INTERVAL_MS, 'maxHistory': MAX_HISTORY}).encode()).hexdigest()
            with self.transaction():
                prior = self.db.execute("SELECT value FROM metadata WHERE key='binding'").fetchone()
                require(prior is None or prior[0] == binding, 'STATUS_POLICY_MIGRATION_REQUIRED')
                self.db.execute("INSERT OR IGNORE INTO metadata VALUES('binding',?)", (binding,))
                for row in self.db.execute("SELECT task FROM requests WHERE state='running'").fetchall():
                    self._finish(row['task'], 'unknown', failure(row['task'], 'unknown', 'STATUS_INTERRUPTED'))
        except BaseException:
            if self.db is not None:
                self.db.close()
            os.close(self.lock)
            raise

    @contextlib.contextmanager
    def transaction(self):
        self.db.execute('BEGIN IMMEDIATE')
        try:
            yield
        except BaseException:
            self.db.execute('ROLLBACK')
            raise
        else:
            self.db.execute('COMMIT')

    def close(self):
        self.db.close()
        os.close(self.lock)

    def _finish(self, task, state, response):
        changed = self.db.execute('UPDATE requests SET state=?,response=? WHERE task=? AND state=?',
                                 (state, canonical(response), task, 'running')).rowcount
        require(changed == 1, 'STATUS_COMPLETION_CONFLICT')
        return response

    def dispatch(self, uid, request):
        require(uid == self.agent_uid and type(uid) is int, 'PEER_DENIED')
        payload = validate_request(request)
        task, expiry = request['parentTaskId'], request['expiresAt']
        with self._gate, self.transaction():
            old = self.db.execute('SELECT * FROM requests WHERE task=?', (task,)).fetchone()
            if old is not None:
                require(old['input'] == payload, 'REPLAY_CONFLICT')
                # Historical exact outcome is returned unchanged even after expiry;
                # clients MUST reject expired/stale observations, never refresh them.
                return json.loads(old['response']) if old['response'] else failure(task, 'running', 'STATUS_RUNNING')
            now = self.clock()
            require(is_time(now), 'STATUS_CLOCK_UNAVAILABLE')
            require(now < expiry <= now + MAX_TTL_MS, 'INVALID_STATUS_DEADLINE')
            require(not self.db.execute("SELECT 1 FROM requests WHERE state='running'").fetchone(), 'STATUS_BUSY')
            require(self.db.execute('SELECT count(*) FROM requests').fetchone()[0] < MAX_HISTORY, 'STATUS_HISTORY_CAPACITY')
            previous = self.db.execute("SELECT value FROM metadata WHERE key='last-admitted'").fetchone()
            require(previous is None or now - int(previous[0]) >= MIN_INTERVAL_MS, 'STATUS_RATE_LIMIT')
            admitted_mono = self.monotonic()
            self.db.execute('INSERT INTO requests VALUES(?,?,?,?,?,NULL)', (task, payload, 'running', now, expiry))
            self.db.execute("INSERT OR REPLACE INTO metadata VALUES('last-admitted',?)", (str(now),))
        # The running key is committed and visible before any system-manager read.
        # Include commit overhead in the deadline; never start an expired read.
        deadline = admitted_mono + min(OBSERVATION_MS, expiry - now) / 1000
        try:
            if self.monotonic() >= deadline or self.clock() >= expiry:
                raise TimeoutError()
            observation = self.collector(deadline)
            finished = self.clock()
            if self.monotonic() >= deadline or finished >= expiry:
                response, state = failure(task, 'failed', 'STATUS_OBSERVATION_TIMEOUT'), 'failed'
            else:
                require(type(observation) is dict and set(observation) == {'observedAt', 'states'}, 'STATUS_INVALID_OBSERVATION')
                observed, states = observation['observedAt'], observation['states']
                require(is_time(finished) and is_time(observed) and now <= observed < expiry and
                        finished - observed <= 30_000 and observed - finished <= 2_000, 'STATUS_INVALID_OBSERVATION')
                require(type(states) is dict and set(states) == set(UNITS) and
                        all(type(states[u]) is str and states[u] in STATES for u in UNITS), 'STATUS_INVALID_OBSERVATION')
                response = {'version': 1, 'capability': CAPABILITY, 'parentTaskId': task,
                            'host': 'tango', 'observedAt': observed, 'states': states}
                state = 'succeeded'
        except TimeoutError:
            response, state = failure(task, 'failed', 'STATUS_OBSERVATION_TIMEOUT'), 'failed'
        except StatusDenied:
            response, state = failure(task, 'failed', 'STATUS_INVALID_OBSERVATION'), 'failed'
        except Exception:
            response, state = failure(task, 'failed', 'STATUS_COLLECTOR_UNAVAILABLE'), 'failed'
        # BaseException intentionally leaves running durable, UNKNOWN on reopening.
        with self._gate, self.transaction():
            return self._finish(task, state, response)


class CombinedStore:
    """Reuse the unchanged receiver framing/UID fence; inventory dispatch untouched.

    Default-off: status=None. No CLI/Nix wiring or live commissioning is added.
    StatusStore is created only by a separately reviewed trusted configuration.
    """
    def __init__(self, inventory, *, status=None):
        require(status is None or status.agent_uid == inventory.policy['agentUid'], 'INVALID_STATUS_CONFIGURATION')
        self.inventory = inventory
        self.status = status
        self.policy = inventory.policy

    def transaction(self):
        return self.inventory.transaction()

    def expire(self):
        return self.inventory.expire()

    def dispatch(self, uid, request):
        if type(request) is dict and request.get('op') == OP:
            try:
                require(type(uid) is int and uid == self.policy['agentUid'], 'PEER_DENIED')
                require(self.status is not None, 'CAPABILITY_DISABLED')
                return self.status.dispatch(uid, request)
            except StatusDenied as error:
                return {'ok': False, 'error': error.code}
            except Exception:
                return {'ok': False, 'error': 'STATUS_STORAGE_OR_INTERNAL_FAILURE'}
        return self.inventory.dispatch(uid, request)
