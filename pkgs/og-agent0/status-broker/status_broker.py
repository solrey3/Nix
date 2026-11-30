"""Fixed snapshot broker. No caller-selected bus method, target or property.

No socket activation or retry. Endpoint is broker-owned 0660 inside private0710
broker:agent0 directory; only receiver UID1000 is admitted by SO_PEERCRED.
The receiver/Agent0 never receive the system bus socket or any descriptor.
"""
import array
import importlib.util
import json
import os
import pathlib
import re
import socket
import stat
import struct
import time

UNITS = ('agent0.service', 'og-agent0-ingress.service')
STATES = frozenset(('active','inactive','failed','activating','deactivating','reloading','maintenance','refreshing','unknown'))
NONCE = re.compile(r'[a-f0-9]{32}\Z')

def encode(value):return (json.dumps(value,sort_keys=True,separators=(',',':'))+'\n').encode()
def decode(wire):
    def unique(pairs):
        result={}
        for key,value in pairs:
            if key in result:raise ValueError()
            result[key]=value
        return result
    return json.loads(wire.decode('ascii'),object_pairs_hook=unique,parse_constant=lambda _:(_ for _ in ()).throw(ValueError()))

def frame(sock, limit, deadline):
    output=bytearray()
    while True:
        remaining=deadline-time.monotonic()
        if remaining<=0:raise TimeoutError()
        sock.settimeout(remaining)
        data,ancillary,flags,_=sock.recvmsg(min(512,limit+1-len(output)),socket.CMSG_SPACE(16*4),socket.MSG_CMSG_CLOEXEC)
        if ancillary:
            for level,kind,value in ancillary:
                if level==socket.SOL_SOCKET and kind==socket.SCM_RIGHTS:
                    descriptors=array.array('i');descriptors.frombytes(value[:len(value)//4*4])
                    for descriptor in descriptors:os.close(descriptor)
            raise ValueError()
        if flags&(socket.MSG_TRUNC|socket.MSG_CTRUNC):raise ValueError()
        if not data:break
        output.extend(data)
        if len(output)>limit:raise ValueError()
    if not output.endswith(b'\n') or output.count(b'\n')!=1:raise ValueError()
    return decode(bytes(output[:-1]))

def observation(value):
    return (type(value) is dict and set(value)=={'observedAt','states'} and
        type(value['observedAt']) is int and 0<value['observedAt']<=8_640_000_000_000_000 and
        type(value['states']) is dict and set(value['states'])==set(UNITS) and
        all(type(value['states'][u]) is str and value['states'][u] in STATES for u in UNITS))

class Broker:
    def __init__(self,path,*,receiver_uid,collector,clock=None):
        self.path=pathlib.Path(path);self.receiver_uid=receiver_uid;self.collector=collector
        self.clock=clock or (lambda:time.time_ns()//1_000_000);self.last=None;self.fenced=False
        s=self.path.parent.lstat()
        if not(stat.S_ISDIR(s.st_mode) and s.st_uid==os.getuid() and s.st_gid==os.getgid() and stat.S_IMODE(s.st_mode)==0o710):raise ValueError('UNSAFE_BROKER_DIRECTORY')
        if os.path.lexists(self.path):raise ValueError('BROKER_SOCKET_RECONCILIATION_REQUIRED')
        self.socket=socket.socket(socket.AF_UNIX,socket.SOCK_STREAM)
        old=os.umask(0o117)
        try:self.socket.bind(str(self.path))
        finally:os.umask(old)
        self.inode=self.path.lstat().st_ino;self.socket.listen(1);self.socket.settimeout(.25)
    def serve_one(self):
        try:client,_=self.socket.accept()
        except socket.timeout:return
        with client:
            deadline=time.monotonic()+2
            response={'error':'BROKER_DENIED'}
            try:
                _,uid,_=struct.unpack('3i',client.getsockopt(socket.SOL_SOCKET,socket.SO_PEERCRED,12))
                if uid!=self.receiver_uid:raise ValueError()
                request=frame(client,512,deadline)
                if not(type(request) is dict and set(request)=={'version','op','nonce','expiresAt'} and type(request['version']) is int and request['version']==1 and request['op']=='snapshot' and type(request['nonce']) is str and NONCE.fullmatch(request['nonce'])):raise ValueError()
                now=self.clock()
                if not(type(request['expiresAt']) is int and now<request['expiresAt']<=now+2000):raise ValueError()
                deadline=min(deadline,time.monotonic()+(request['expiresAt']-now)/1000)
                if self.fenced:raise ValueError()
                if self.last is not None and now-self.last<1000:
                    response={'error':'BROKER_RATE_LIMIT'}
                else:
                    self.last=now
                    value=self.collector(deadline)
                    finished=self.clock()
                    if time.monotonic()>=deadline or not observation(value) or not now<=value['observedAt']<=finished+2000 or finished-value['observedAt']>30000:raise TimeoutError()
                    response={'version':1,'nonce':request['nonce'],**value}
            except (TimeoutError,socket.timeout):
                self.fenced=True;response={'error':'BROKER_UNCERTAIN'}
            except Exception:pass
            wire=encode(response)
            if len(wire)>1024:wire=b'{"error":"BROKER_DENIED"}\n'
            try:client.settimeout(.25);client.sendall(wire)
            except OSError:pass
    def close(self):
        self.socket.close()
        if os.path.lexists(self.path) and self.path.lstat().st_ino==self.inode:self.path.unlink()

class BrokerCollector:
    """Only receiver process can reach this socket; no system-manager access."""
    def __init__(self,*,path,broker_uid,clock=None):
        self.path=path;self.broker_uid=broker_uid;self.blocked=False
        self.clock=clock or (lambda:time.time_ns()//1_000_000)
    def __call__(self,deadline):
        if self.blocked:raise RuntimeError('BROKER_COLLECTOR_FENCED')
        nonce=os.urandom(16).hex();started=self.clock()
        try:
            directory=pathlib.Path(self.path).parent.lstat();s=pathlib.Path(self.path).lstat()
            if not(stat.S_ISDIR(directory.st_mode) and directory.st_uid==self.broker_uid and stat.S_IMODE(directory.st_mode)==0o710 and stat.S_ISSOCK(s.st_mode) and s.st_uid==self.broker_uid and stat.S_IMODE(s.st_mode)==0o660):raise ValueError()
            with socket.socket(socket.AF_UNIX,socket.SOCK_STREAM) as client:
                remaining=deadline-time.monotonic()
                if remaining<=0:raise TimeoutError()
                client.settimeout(remaining);client.connect(self.path)
                _,uid,_=struct.unpack('3i',client.getsockopt(socket.SOL_SOCKET,socket.SO_PEERCRED,12))
                if uid!=self.broker_uid:raise ValueError()
                expiry=self.clock()+min(2000,int((deadline-time.monotonic())*1000))
                if expiry<=self.clock():raise TimeoutError()
                client.sendall(encode({'version':1,'op':'snapshot','nonce':nonce,'expiresAt':expiry}));client.shutdown(socket.SHUT_WR)
                response=frame(client,1024,deadline)
            if not(type(response) is dict and set(response)=={'version','nonce','observedAt','states'} and type(response['version']) is int and response['version']==1 and response['nonce']==nonce):raise ValueError()
            value={key:response[key] for key in ['observedAt','states']}
            if not observation(value) or not started<=value['observedAt']<=self.clock()+2000 or self.clock()-value['observedAt']>30000:raise ValueError()
            return value
        except (TimeoutError,socket.timeout):
            self.blocked=True;raise TimeoutError() from None

# Production entrypoint/configuration intentionally not added to live Nix here.
# Offline/VM fixtures supply trusted paths and numeric identities, never requests.
