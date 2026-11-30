"""Bounded activation helper: four empty Agent0 directories, never credentials.

CLI root is fixed. Existing directories are metadata-validated, never repaired,
chowned, chmodded, traversed for content, removed or replaced. New trees are
published atomically with NOREPLACE. --check never writes, including temp files.
"""
import ctypes
import errno
import grp
import os
import pathlib
import pwd
import shutil
import stat
import sys
import tempfile

HOMES = ('claude-subscription', 'pi-subscription', 'work')
FLAGS = os.O_RDONLY | os.O_DIRECTORY | os.O_CLOEXEC | os.O_NOFOLLOW


class StageBlocked(RuntimeError):
    pass


def require(ok, message):
    if not ok:
        raise StageBlocked(message)


def private_directory(fd, uid, gid):
    s = os.fstat(fd)
    require(stat.S_ISDIR(s.st_mode) and s.st_uid == uid and s.st_gid == gid
            and stat.S_IMODE(s.st_mode) == 0o700,
            'Existing Agent0 directory identity/mode mismatch; no changes made')


def rename_noreplace(parent_fd, source):
    libc = ctypes.CDLL(None, use_errno=True)
    rename = libc.renameat2
    rename.argtypes = [ctypes.c_int, ctypes.c_char_p, ctypes.c_int, ctypes.c_char_p, ctypes.c_uint]
    rename.restype = ctypes.c_int
    if rename(parent_fd, os.fsencode(source), parent_fd, b'agent0', 1) != 0:
        error = ctypes.get_errno()
        if error in (errno.EEXIST, errno.ENOTEMPTY):
            raise StageBlocked('Concurrent Agent0 state creation; existing state preserved')
        raise StageBlocked('Atomic directory publication failed; inspect before repeating')


def stage(parent, uid, gid, *, check=False, parent_uid=0, publish=rename_noreplace):
    # Pure function parameters support synthetic tests; the CLI supplies only
    # /var/lib, owner 0 and the real declared service UID/GID (no path override).
    parent = pathlib.Path(parent)
    fd = os.open(parent, FLAGS)
    try:
        s = os.fstat(fd)
        require(s.st_uid == parent_uid and not s.st_mode & 0o022,
                'Agent0 parent directory is not trusted')
        try:
            current = os.open('agent0', FLAGS, dir_fd=fd)
        except FileNotFoundError:
            current = None
        if current is not None:
            try:
                require(uid is not None and gid is not None,
                        'Agent0 directories exist without the expected account; owner review required')
                private_directory(current, uid, gid)
                for home in HOMES:
                    try:
                        child = os.open(home, FLAGS, dir_fd=current)
                    except OSError:
                        raise StageBlocked('Existing Agent0 tree is incomplete or unsafe; no repair attempted') from None
                    try:
                        private_directory(child, uid, gid)
                    finally:
                        os.close(child)
            finally:
                os.close(current)
            return 'preserved-existing-private-directories'
        if check:
            return 'would-create-four-private-directories-after-user-activation'
        require(uid is not None and gid is not None, 'Agent0 account must exist before directory activation')
        temporary = pathlib.Path(tempfile.mkdtemp(prefix='.agent0-stage-', dir=parent))
        try:
            root = temporary/'agent0'
            root.mkdir(mode=0o700)
            for home in HOMES:
                (root/home).mkdir(mode=0o700)
            # The outer temporary directory remains private to the activating
            # owner until publication; no service process can populate it.
            for directory in [root] + [root/home for home in HOMES]:
                handle = os.open(directory, FLAGS)
                try:
                    os.fchown(handle, uid, gid)
                    private_directory(handle, uid, gid)
                finally:
                    os.close(handle)
            publish(fd, temporary.name+'/agent0')
        finally:
            # Only our newly-created temporary tree, never an existing target.
            shutil.rmtree(temporary)
        return 'created-four-private-directories'
    finally:
        os.close(fd)


def main():
    require(sys.argv[1:] in ([], ['--check']), 'Unexpected Agent0 staging arguments')
    check = sys.argv[1:] == ['--check'] or os.environ.get('NIXOS_ACTION') == 'dry-activate'
    require(check or os.geteuid() == 0, 'Directory activation requires the host activator')
    try:
        user = pwd.getpwnam('agent0')
        group = grp.getgrnam('agent0')
    except KeyError:
        require(check, 'Agent0 account not activated')
        uid = gid = None
    else:
        require(user.pw_uid != 0 and group.gr_gid != 0 and user.pw_gid == group.gr_gid
                and user.pw_dir == '/var/lib/agent0' and user.pw_shell.endswith('/bin/nologin')
                and set(os.getgrouplist('agent0', group.gr_gid)) == {group.gr_gid},
                'Unexpected Agent0 account identity; no directory changes made')
        uid, gid = user.pw_uid, group.gr_gid
    print('Agent0 staging: '+stage('/var/lib', uid, gid, check=check))


if __name__ == '__main__':
    try:
        main()
    except (StageBlocked, OSError):
        print('Agent0 directory staging blocked; preserve state and inspect metadata', file=sys.stderr)
        raise SystemExit(1)
