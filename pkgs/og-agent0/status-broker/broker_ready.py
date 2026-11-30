"""Bounded non-admitting broker readiness; no frame/task/property request."""
import os,pathlib,pwd,socket,stat,struct,time
path=pathlib.Path('/run/og-tango-status-broker/snapshot.sock')
uid=pwd.getpwnam('og-tango-status').pw_uid
until=time.monotonic()+15
while time.monotonic()<until:
    try:
        parent=path.parent.lstat();node=path.lstat()
        assert stat.S_ISDIR(parent.st_mode) and parent.st_uid==uid and parent.st_gid==992 and stat.S_IMODE(parent.st_mode)==0o710
        assert stat.S_ISSOCK(node.st_mode) and node.st_uid==uid and node.st_gid==992 and stat.S_IMODE(node.st_mode)==0o660
        with socket.socket(socket.AF_UNIX,socket.SOCK_STREAM) as client:
            client.settimeout(.2);client.connect(str(path))
            pid,peer,gid=struct.unpack('3i',client.getsockopt(socket.SOL_SOCKET,socket.SO_PEERCRED,12))
            assert peer==uid and gid==992 and pid==int(os.environ['MAINPID'])
        raise SystemExit(0)
    except (OSError,ValueError,AssertionError,KeyError):time.sleep(.05)
print('TANGO_STATUS_BROKER_READINESS_BLOCKED',flush=True)
raise SystemExit(1)
