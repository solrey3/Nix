"""One frame over the NEW endpoint only. No legacy socket or token support."""
import json
import socket
import sys

SOCKET='/run/og-agent0/delegation-v1.sock'

def call(request,path=SOCKET):
    wire=(json.dumps(request,separators=(',',':'))+'\n').encode()
    if len(wire)>16384:raise ValueError('FRAME_LIMIT')
    with socket.socket(socket.AF_UNIX,socket.SOCK_STREAM) as s:
        s.settimeout(5);s.connect(path);s.sendall(wire);s.shutdown(socket.SHUT_WR)
        data=bytearray()
        while len(data)<=8192:
            b=s.recv(8193-len(data))
            if not b:break
            data.extend(b)
        if len(data)>8192 or not data.endswith(b'\n'):raise ValueError('RESPONSE_LIMIT')
        return json.loads(data)

if __name__=='__main__':
    try:
        raw=sys.stdin.buffer.read(16385)
        if len(raw)>16384:raise ValueError()
        print(json.dumps(call(json.loads(raw))))
    except Exception:
        print('{"ok":false,"error":"CLIENT_TRANSPORT_OR_INPUT_FAILURE"}')
        raise SystemExit(1)
