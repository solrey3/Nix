"""Fixed system-manager collector. No shell/systemctl/logs/SSH/provider API.

Runs only our fixed native sd-bus helper with the existing hard parent deadline
and bounded output. The immutable executable is trusted deployment configuration,
never a request field. No interpreter or fallback. Not wired to the live receiver.
"""
import json
import os
import pathlib
import selectors
import subprocess
import re
import time

UNITS = ('agent0.service', 'og-agent0-ingress.service')
STATES = frozenset(('active', 'inactive', 'failed', 'activating', 'deactivating',
                    'reloading', 'maintenance', 'refreshing', 'unknown'))
MAX_OUTPUT = 2048


def run_bounded(command, deadline):
    """Internal fixed-worker transport. Request data is never a command argument."""
    process = subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL, env={'LANG': 'C', 'PATH': '/empty'},
        close_fds=True, start_new_session=True, shell=False)
    try:
        output = bytearray()
        with selectors.DefaultSelector() as selector:
            selector.register(process.stdout, selectors.EVENT_READ)
            while True:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise TimeoutError()
                events = selector.select(remaining)
                if not events:
                    raise TimeoutError()
                chunk = os.read(process.stdout.fileno(), MAX_OUTPUT + 1 - len(output))
                output.extend(chunk)
                if len(output) > MAX_OUTPUT:
                    raise ValueError('COLLECTOR_OUTPUT_LIMIT')
                if not chunk:
                    break
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise TimeoutError()
        if process.wait(timeout=remaining) != 0:
            raise ValueError('COLLECTOR_UNAVAILABLE')
        return bytes(output)
    except subprocess.TimeoutExpired:
        raise TimeoutError() from None
    finally:
        try:
            if process.poll() is None:
                process.kill()
            # Never block receiver indefinitely on an uninterruptible child.
            process.wait(timeout=0.25)
        except subprocess.TimeoutExpired:
            raise TimeoutError() from None
        finally:
            process.stdout.close()


class SystemdCollector:
    def __init__(self, *, helper, _run=run_bounded, clock=None):
        # Immutable deployment artifact, never a request field. No Python fallback.
        path = pathlib.Path(helper)
        if not re.fullmatch(r'/nix/store/[a-z0-9]{32}-[^/]+/bin/tango-status-native',str(path)) or not path.is_file() or not os.access(path,os.X_OK):
            raise ValueError('INVALID_NATIVE_HELPER')
        with path.open('rb') as binary:
            if binary.read(4) != b'\x7fELF':
                raise ValueError('INVALID_NATIVE_HELPER')
        self.command = (str(path),)
        self._run = _run
        self.clock = clock or (lambda: time.time_ns() // 1_000_000)
        self.blocked = False

    def __call__(self, deadline):
        if self.blocked:
            raise RuntimeError('COLLECTOR_FENCED_AFTER_TIMEOUT')
        if deadline <= time.monotonic():
            raise TimeoutError()
        observed = self.clock()
        try:
            wire = self._run(self.command, deadline)
        except TimeoutError:
            # Conservative: even a successfully reaped timeout fences this
            # collector instance. Never create a replacement/fallback worker.
            self.blocked = True
            raise
        if type(wire) is not bytes or len(wire) > MAX_OUTPUT:
            raise ValueError('COLLECTOR_OUTPUT_LIMIT')
        def unique(pairs):
            result = {}
            for key, value in pairs:
                if key in result:
                    raise ValueError('COLLECTOR_DUPLICATE_KEY')
                result[key] = value
            return result
        states = json.loads(wire.decode('ascii'), object_pairs_hook=unique)
        if type(states) is not dict or set(states) != set(UNITS):
            raise ValueError('COLLECTOR_INVALID_KEYS')
        # Missing/unrecognized/unavailable properties must never become 'active'.
        states = {unit: value if type(value) is str and value in STATES else 'unknown'
                  for unit, value in states.items()}
        return {'observedAt': observed, 'states': states}
