"""Bounded Unix-only readiness for systemd ExecStartPost; no task admission."""
import json,os,pathlib,socket,stat,struct,time
PATH='/run/og-agent0/delegation-v1.sock'
for _ in range(100):
    try:
        directory=pathlib.Path(PATH).parent.lstat();s=pathlib.Path(PATH).lstat()
        assert stat.S_ISDIR(directory.st_mode) and directory.st_uid==os.getuid() and directory.st_gid==os.getgid() and stat.S_IMODE(directory.st_mode)==0o710
        assert stat.S_ISSOCK(s.st_mode) and s.st_uid==os.getuid() and s.st_gid==os.getgid() and stat.S_IMODE(s.st_mode)==0o660
        with socket.socket(socket.AF_UNIX,socket.SOCK_STREAM) as c:
            c.settimeout(1);c.connect(PATH)
            pid,uid,gid=struct.unpack('3i',c.getsockopt(socket.SOL_SOCKET,socket.SO_PEERCRED,12))
            assert uid==os.getuid() and gid==os.getgid() and pid==int(os.environ['MAINPID'])
            c.sendall(b'{"op":"pending"}\n');c.shutdown(socket.SHUT_WR)
            data=bytearray()
            while len(data)<=8192:
                chunk=c.recv(8193-len(data))
                if not chunk:break
                data.extend(chunk)
            assert len(data)<=8192 and data.endswith(b'\n')
            r=json.loads(data);assert r.get('ok') is True and isinstance(r.get('tasks'),list)
        raise SystemExit(0)
    except (OSError,ValueError,AssertionError,KeyError):time.sleep(0.2)
print('OG_SOCKET_READINESS_BLOCKED',flush=True)
raise SystemExit(1)
