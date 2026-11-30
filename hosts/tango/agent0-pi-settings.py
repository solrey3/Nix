"""Proposed activation-only merge; CLI is fixed to the dedicated Pi settings file.
No auth access, path override, recursive repair, or credential output.
"""
import copy
import json
import os
import pathlib
import stat
import sys
import tempfile

PATCH = {'retry': {'enabled': False, 'provider': {'maxRetries': 0}},
         'transport': 'sse', 'cacheWarming': 'off', 'compaction': {'enabled': False}}
TARGET = pathlib.Path('/var/lib/agent0/pi-subscription/.pi/agent/settings.json')

def merge(existing, patch=PATCH):
    if not isinstance(existing, dict):
        raise ValueError('Settings must be an object')
    result = copy.deepcopy(existing)
    for key, value in patch.items():
        if isinstance(value, dict):
            if key in result and not isinstance(result[key], dict):
                raise ValueError('Conflicting settings type')
            result[key] = merge(result.get(key, {}), value)
        else:
            result[key] = value
    return result

def apply(target=TARGET):
    # Existing directories and file must belong to the service. Never repair.
    uid = os.getuid()
    if uid == 0:
        raise ValueError('Run as the dedicated service account')
    for p in [target.parent, *list(target.parent.parents)[:3]]:
        s=p.lstat()
        if not stat.S_ISDIR(s.st_mode) or s.st_uid != uid or s.st_mode & 0o077:
            raise ValueError('Unsafe settings parent')
    lock = target.with_name(target.name+'.lock')
    lock.mkdir(mode=0o700)  # Same exclusion path used by pinned Pi proper-lockfile.
    temporary = None
    try:
        fd=os.open(target, os.O_RDONLY | os.O_NOFOLLOW)
        with os.fdopen(fd,'rb') as f:
            s=os.fstat(f.fileno()); raw=f.read(1024*1024+1)
        if not stat.S_ISREG(s.st_mode) or s.st_uid != uid or stat.S_IMODE(s.st_mode)!=0o600 or len(raw)>1024*1024:
            raise ValueError('Unsafe settings file')
        updated=(json.dumps(merge(json.loads(raw)), indent=2)+'\n').encode()
        if updated == raw:
            return
        fd, temporary=tempfile.mkstemp(prefix='.agent0-settings-',dir=target.parent)
        with os.fdopen(fd,'wb') as f:
            f.write(updated);f.flush();os.fsync(f.fileno())
        now=target.lstat()
        if (now.st_dev,now.st_ino,now.st_mtime_ns,now.st_size)!=(s.st_dev,s.st_ino,s.st_mtime_ns,s.st_size) or target.read_bytes()!=raw:
            raise ValueError('Concurrent settings change')
        os.replace(temporary,target);temporary=None
        directory=os.open(target.parent,os.O_RDONLY|os.O_DIRECTORY)
        try: os.fsync(directory)
        finally: os.close(directory)
    finally:
        if temporary is not None: os.unlink(temporary)
        lock.rmdir()

if __name__=='__main__':
    try:
        if sys.argv[1:] != ['--apply']: raise ValueError('Unexpected arguments')
        apply()
        print('Agent0 Pi settings: requested keys merged; other settings preserved')
    except Exception:
        print('Agent0 Pi settings blocked; inspect privately; no retry',file=sys.stderr)
        raise SystemExit(1)
