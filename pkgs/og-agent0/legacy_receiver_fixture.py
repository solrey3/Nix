"""Draft OG/Agent0 v1. Linux Unix peer-UID authentication; no model/shell/fleet executor.
Only operator-reviewed configured inventory and private draft proposals. Never approvals.
"""
import argparse
import contextlib
import fcntl
import hashlib
import json
import os
import pathlib
import pwd
import re
import socket
import signal
import sqlite3
import stat
import struct
import time
import uuid

MAX_FRAME = 16384
ID = re.compile(r'[A-Za-z0-9_-]{1,96}\Z')
SHA = re.compile(r'[a-f0-9]{40}\Z')
RID = re.compile(r'[a-f0-9]{32}\Z')
CAPS = {'fleet.inventory.read', 'nix.proposal.draft'}
TERMINAL = {'succeeded', 'failed', 'blocked', 'cancelled', 'unknown'}
REQUIRED = {'version','taskId','idempotencyKey','agent','capability','intent','repo','baseSha',
            'inputRefs','inputHashes','limits','taskType','routePolicyVersion','expiresAt'}
OPTIONAL = {'parentId'}

def canonical(v):
    return json.dumps(v,sort_keys=True,separators=(',',':'),ensure_ascii=True)

def digest(v):
    return hashlib.sha256(v if isinstance(v,bytes) else v.encode()).hexdigest()

class Denied(Exception):
    def __init__(self, code): self.code=code

def require(ok,code='INVALID_REQUEST'):
    if not ok: raise Denied(code)

def exact(d,keys):
    return type(d) is dict and set(d)==set(keys)

def no_duplicate_keys(pairs):
    d={}
    for k,v in pairs:
        require(k not in d,'DUPLICATE_JSON_KEY');d[k]=v
    return d

def decode(wire):
    require(len(wire)<=MAX_FRAME,'FRAME_LIMIT')
    try:
        return json.loads(wire.decode('utf8'),object_pairs_hook=no_duplicate_keys,
                          parse_constant=lambda _: (_ for _ in ()).throw(Denied('INVALID_JSON')))
    except Denied: raise
    except (ValueError,UnicodeError,RecursionError): raise Denied('INVALID_JSON') from None

def private_dir(path):
    path=pathlib.Path(path)
    if not path.exists(): path.mkdir(mode=0o700)
    s=path.lstat()
    require(stat.S_ISDIR(s.st_mode) and s.st_uid==os.getuid() and stat.S_IMODE(s.st_mode)==0o700,'UNSAFE_STATE')
    return path

def envelope(v,policy):
    require(type(v) is dict and REQUIRED<=set(v) and set(v)<=REQUIRED|OPTIONAL)
    require(type(v['version']) is int and v['version']==1 and v['agent']=='og' and v['routePolicyVersion']=='shared-v1')
    require(v['capability'] in CAPS and v['capability'] in policy['capabilities'],'CAPABILITY_DENIED')
    for k in ['taskId','idempotencyKey']+(['parentId'] if 'parentId' in v else []):
        require(type(v[k]) is str and ID.fullmatch(v[k]))
    require(type(v['intent']) is str and 1<=len(v['intent'])<=2000 and v['intent'].strip())
    require(v['repo']==policy['repo'] and v['baseSha']==policy['baseSha'],'UNREGISTERED_REVISION')
    require(v['inputRefs']==[] and v['inputHashes']==[],'ARTIFACT_IMPORT_DISABLED')
    require(v['taskType']==('planning' if v['capability']=='fleet.inventory.read' else 'coding'))
    require(exact(v['limits'],{'timeoutMs'}) and type(v['limits']['timeoutMs']) is int and 1<=v['limits']['timeoutMs']<=300000)
    require(type(v['expiresAt']) is int)
    return canonical(v)

class Store:
    def __init__(self,path,policy,clock=None):
        self.path=private_dir(path);self.policy=policy;self.clock=clock or (lambda:int(time.time()*1000))
        self.lock=os.open(self.path/'receiver.lock',os.O_CREAT|os.O_RDWR|os.O_NOFOLLOW,0o600)
        try: fcntl.flock(self.lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except OSError:
            os.close(self.lock);raise Denied('RECEIVER_ALREADY_RUNNING') from None
        dbpath=self.path/'receipts.sqlite'
        fd=os.open(dbpath,os.O_CREAT|os.O_RDWR|os.O_NOFOLLOW,0o600)
        s=os.fstat(fd);os.close(fd)
        require(stat.S_ISREG(s.st_mode) and s.st_uid==os.getuid() and stat.S_IMODE(s.st_mode)==0o600,'UNSAFE_STATE')
        self.db=sqlite3.connect(dbpath,isolation_level=None)
        self.db.row_factory=sqlite3.Row
        self.db.executescript('''PRAGMA journal_mode=WAL; PRAGMA synchronous=FULL;
          PRAGMA max_page_count=8192; PRAGMA wal_autocheckpoint=32;
          CREATE TABLE IF NOT EXISTS tasks(
          receipt TEXT PRIMARY KEY, task TEXT UNIQUE, idem TEXT UNIQUE, hash TEXT,
          payload TEXT, capability TEXT, state TEXT, code TEXT, seq INTEGER,
          accepted INTEGER, updated INTEGER, started INTEGER, heartbeat INTEGER,
          expiry INTEGER, budget INTEGER, lease TEXT, result TEXT);
          CREATE TABLE IF NOT EXISTS events(receipt TEXT,seq INTEGER,state TEXT,code TEXT,at INTEGER,
          PRIMARY KEY(receipt,seq));
          CREATE TABLE IF NOT EXISTS metadata(key TEXT PRIMARY KEY,value TEXT);''')
        policy_hash=digest(canonical(policy))
        registered=self.db.execute("SELECT value FROM metadata WHERE key='policy'").fetchone()
        if registered is not None and registered[0]!=policy_hash:
            self.db.close();os.close(self.lock);raise Denied('POLICY_MIGRATION_REQUIRED')
        self.db.execute("INSERT OR IGNORE INTO metadata VALUES('policy',?)",(policy_hash,))
        # Interrupted work never becomes queued again. Lease tokens are revoked.
        with self.transaction():
            for row in self.db.execute("SELECT * FROM tasks WHERE state='running'").fetchall():
                self.change(row,'unknown','RECEIVER_INTERRUPTED')
            self.expire()
    @contextlib.contextmanager
    def transaction(self):
        self.db.execute('BEGIN IMMEDIATE')
        try: yield
        except BaseException: self.db.execute('ROLLBACK');raise
        else: self.db.execute('COMMIT')
    def close(self):
        self.db.close();os.close(self.lock)
    def get(self,rid):
        require(type(rid) is str and RID.fullmatch(rid))
        row=self.db.execute('SELECT * FROM tasks WHERE receipt=?',(rid,)).fetchone()
        require(row is not None,'NOT_FOUND');return row
    def change(self,row,state,code,**fields):
        now=self.clock();seq=row['seq']+1
        allowed={'started','heartbeat','lease','result'}
        require(set(fields)<=allowed,'INTERNAL_ERROR')
        updates={'state':state,'code':code,'updated':now,'seq':seq,**fields}
        if state in TERMINAL: updates['lease']=None
        self.db.execute('UPDATE tasks SET '+','.join(k+'=?' for k in updates)+' WHERE receipt=?',(*updates.values(),row['receipt']))
        self.db.execute('INSERT INTO events VALUES(?,?,?,?,?)',(row['receipt'],seq,state,code,now))
        return self.get(row['receipt'])
    def expire(self):
        now=self.clock()
        for row in self.db.execute("SELECT * FROM tasks WHERE state IN ('queued','running')").fetchall():
            if row['state']=='running':
                if now>=min(row['expiry'],row['started']+row['budget']) or now-row['heartbeat']>=90000:
                    self.change(row,'unknown','WORKER_STALE_OR_DEADLINE')
            elif now>=row['expiry']: self.change(row,'blocked','DEADLINE_EXPIRED')
    def view(self,row):
        # No request intent, approval metadata, model text, paths or errors exported.
        result=json.loads(row['result']) if row['result'] else None
        return {'version':1,'receiptId':row['receipt'],'sequence':row['seq'],
          'capability':row['capability'],'state':row['state'],'code':row['code'],
          'acceptedAt':row['accepted'],'updatedAt':row['updated'],'heartbeatAt':row['heartbeat'],'inputSHA256':row['hash'],
          'stale':row['state']=='unknown','execution':'manual-og','modelRoute':'not-reported',
          'ownerApproval':False,'result':result}
    def dispatch(self,uid,request):
        require(uid in [self.policy['agentUid'],self.policy['workerUid']],'PEER_DENIED')
        require(type(request) is dict and type(request.get('op')) is str)
        op=request['op'];is_agent=uid==self.policy['agentUid']
        require(op in ({'submit','status','cancel','inventory-result'} if is_agent else {'pending','claim','input','heartbeat','finish','block'}),'OPERATION_DENIED')
        with self.transaction():
            self.expire()
            if op=='pending':
                require(exact(request,{'op'}))
                rows=self.db.execute("SELECT receipt,capability,state,code,updated FROM tasks WHERE state NOT IN ('succeeded','failed','cancelled') ORDER BY accepted,receipt LIMIT 16").fetchall()
                return {'ok':True,'tasks':[dict(r) for r in rows],'limit':16}
            if op=='submit':
                require(exact(request,{'op','envelope'}))
                v=request['envelope'];payload=envelope(v,self.policy);h=digest(payload)
                matches=self.db.execute('SELECT * FROM tasks WHERE task=? OR idem=?',(v['taskId'],v['idempotencyKey'])).fetchall()
                if matches:
                    require(len(matches)==1 and matches[0]['hash']==h,'REPLAY_CONFLICT')
                    return {'ok':True,'duplicate':True,**self.view(matches[0])}
                now=self.clock()
                require(now<v['expiresAt']<=now+3600000 and v['limits']['timeoutMs']<=v['expiresAt']-now,'INVALID_DEADLINE')
                require(self.db.execute('SELECT count(*) FROM tasks').fetchone()[0]<1000,'HISTORY_CAPACITY')
                require(self.db.execute("SELECT count(*) FROM tasks WHERE state IN ('queued','running')").fetchone()[0]<16,'QUEUE_CAPACITY')
                rid=uuid.uuid4().hex
                self.db.execute('INSERT INTO tasks VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)',
                 (rid,v['taskId'],v['idempotencyKey'],h,payload,v['capability'],'accepted','ADMITTED',0,now,now,None,None,v['expiresAt'],v['limits']['timeoutMs'],None,None))
                self.db.execute('INSERT INTO events VALUES(?,?,?,?,?)',(rid,0,'accepted','ADMITTED',now))
                row=self.change(self.get(rid),'queued','WAITING_FOR_OG')
                return {'ok':True,'duplicate':False,**self.view(row)}
            if op in ['status','cancel','inventory-result','claim','input']:
                require(exact(request,{'op','receiptId'}))
            elif op=='heartbeat': require(exact(request,{'op','receiptId','lease'}))
            elif op=='finish': require(exact(request,{'op','receiptId','lease'}))
            elif op=='block':require(exact(request,{'op','receiptId','lease','code'}))
            row=self.get(request['receiptId'])
            if op=='status': return {'ok':True,**self.view(row)}
            if op=='inventory-result':
                require(row['capability']=='fleet.inventory.read' and row['state']=='succeeded','RESULT_UNAVAILABLE')
                # Pinned operator-configured metadata, not a fresh fleet probe.
                content=self.db.execute('SELECT content FROM artifacts WHERE receipt=?',(row['receipt'],)).fetchone()[0]
                require(digest(content)==json.loads(row['result'])['sha256'],'ARTIFACT_INTEGRITY_FAILURE')
                return {'ok':True,'inventory':decode(content)}
            if op=='cancel':
                if row['state']=='queued':row=self.change(row,'cancelled','CANCELLED_BEFORE_WORK')
                elif row['state']=='running':row=self.change(row,'unknown','CANCELLED_WORK_UNRECONCILED')
                return {'ok':True,**self.view(row)}
            if op=='input':
                return {'ok':True,'untrustedEnvelope':json.loads(row['payload']),'authority':'READ_ONLY_OR_DRAFT_ONLY_NOT_OWNER_APPROVAL'}
            if op=='claim':
                require(row['state']=='queued','NOT_CLAIMABLE')
                require(self.db.execute("SELECT count(*) FROM tasks WHERE state='running'").fetchone()[0]==0,'OG_BUSY')
                lease=uuid.uuid4().hex;now=self.clock()
                row=self.change(row,'running','OG_REVIEW_IN_PROGRESS',started=now,heartbeat=now,lease=digest(lease))
                return {'ok':True,**self.view(row),'lease':lease}
            require(row['state']=='running' and type(request.get('lease')) is str and row['lease']==digest(request['lease']),'STALE_LEASE')
            if op=='heartbeat':row=self.change(row,'running','OG_REVIEW_IN_PROGRESS',heartbeat=self.clock())
            elif op=='block':
                require(request['code'] in ['OWNER_REVIEW_REQUIRED','UNSUPPORTED_SCOPE','BASE_UNVERIFIED','NO_APPROVED_ADAPTER'])
                row=self.change(row,'blocked',request['code'])
            elif op=='finish':
                if row['capability']=='fleet.inventory.read':
                    content=canonical(self.inventory()).encode();kind='configured-inventory'
                else:
                    content=self.proposal(row['receipt']);kind='private-nix-proposal'
                result={'ref':'og-result-'+row['receipt'],'sha256':digest(content),'bytes':len(content),'kind':kind,'ownerReviewRequired':kind=='private-nix-proposal'}
                # Private immutable copy, never sent over the Agent0 interface.
                self.db.execute('CREATE TABLE IF NOT EXISTS artifacts(receipt TEXT PRIMARY KEY,content BLOB)')
                self.db.execute('INSERT INTO artifacts VALUES(?,?)',(row['receipt'],content))
                row=self.change(row,'succeeded','DRAFT_ONLY_OWNER_REVIEW_REQUIRED' if kind=='private-nix-proposal' else 'CONFIGURED_INVENTORY_ONLY',result=canonical(result))
            return {'ok':True,**self.view(row)}
    def inventory(self):
        return {'version':1,'repo':self.policy['repo'],'baseSha':self.policy['baseSha'],
          'source':'operator-registered-configured-hosts','snapshotAt':self.policy['snapshotAt'],
          'runtimeVerification':'unverified','hosts':self.policy['hosts']}
    def proposal(self,rid):
        # Worker must prepare this file privately; no caller-selected filesystem path.
        directory=self.path/'proposals';s=directory.lstat()
        require(stat.S_ISDIR(s.st_mode) and s.st_uid==os.getuid() and stat.S_IMODE(s.st_mode)==0o700,'UNSAFE_ARTIFACT')
        fd=os.open(directory/(rid+'.patch'),os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
        with os.fdopen(fd,'rb') as f:
            s=os.fstat(f.fileno());require(stat.S_ISREG(s.st_mode) and s.st_uid==os.getuid() and stat.S_IMODE(s.st_mode)==0o600,'UNSAFE_ARTIFACT')
            data=f.read(65537)
        require(0<len(data)<=65536,'ARTIFACT_LIMIT')
        try:text=data.decode('utf8')
        except UnicodeError:raise Denied('INVALID_PATCH') from None
        headers=[]
        for line in text.splitlines():
            if line.startswith(('--- ','+++ ')):
                name=line[4:]
                if name=='/dev/null':continue
                require(name.startswith(('a/','b/')) and '\t' not in name and ' ' not in name,'INVALID_PATCH_PATH')
                name=name[2:];parts=name.split('/')
                require(all(p not in ['', '.', '..'] for p in parts) and name.endswith('.nix') and any(name.startswith(p) for p in self.policy['proposalPrefixes']),'PATCH_SCOPE_DENIED')
                headers.append(name)
        require(bool(headers) and 'Binary files ' not in text and 'GIT binary patch' not in text,'INVALID_PATCH')
        return data

def safe_dispatch(store,uid,request):
    try:return store.dispatch(uid,request)
    except Denied as e:return {'ok':False,'error':e.code}
    except Exception:return {'ok':False,'error':'INTERNAL_OR_STORAGE_FAILURE'}

class Receiver:
    def __init__(self,store,path):
        self.store=store;self.path=pathlib.Path(path)
        parent=self.path.parent.lstat()
        require(stat.S_ISDIR(parent.st_mode) and parent.st_uid==os.getuid() and parent.st_gid==os.getgid() and stat.S_IMODE(parent.st_mode)==0o710,'UNSAFE_SOCKET_DIRECTORY')
        # Existing socket is never unlinked, including after a crash.
        require(not os.path.lexists(self.path),'SOCKET_RECONCILIATION_REQUIRED')
        self.socket=socket.socket(socket.AF_UNIX,socket.SOCK_STREAM)
        old=os.umask(0o117)
        try:self.socket.bind(str(self.path))
        finally:os.umask(old)
        self.inode=self.path.lstat().st_ino;self.socket.listen(8);self.socket.settimeout(1)
    def serve_one(self):
        try:client,_=self.socket.accept()
        except socket.timeout:
            with self.store.transaction():self.store.expire()
            return
        with client:
            client.settimeout(2)
            _,uid,_=struct.unpack('3i',client.getsockopt(socket.SOL_SOCKET,socket.SO_PEERCRED,12))
            if uid not in [self.store.policy['agentUid'],self.store.policy['workerUid']]:
                # Drain at most one bounded frame, without parsing/admitting it,
                # so closing unread input does not erase the denial with RST.
                try:
                    remaining=MAX_FRAME+1
                    while remaining:
                        b=client.recv(min(remaining,4096))
                        if not b:break
                        remaining-=len(b)
                    client.sendall(b'{"ok":false,"error":"PEER_DENIED"}\n')
                except OSError:pass
                return
            try:
                data=bytearray()
                while len(data)<=MAX_FRAME:
                    b=client.recv(min(4096,MAX_FRAME+1-len(data)))
                    require(bool(b),'TRUNCATED_FRAME');data.extend(b)
                    if b'\n' in data:break
                require(len(data)<=MAX_FRAME,'FRAME_LIMIT')
                # Client half-closes its write side: exactly one frame, no pipeline.
                require(data.endswith(b'\n') and data.count(b'\n')==1,'INVALID_FRAME')
                require(client.recv(1)==b'','EXTRA_FRAME')
                response=safe_dispatch(self.store,uid,decode(bytes(data[:-1])))
            except Denied as e:response={'ok':False,'error':e.code}
            except (OSError,RecursionError):response={'ok':False,'error':'TRANSPORT_LIMIT'}
            out=(canonical(response)+'\n').encode()
            if len(out)>8192:out=b'{"ok":false,"error":"OUTPUT_LIMIT"}\n'
            try:client.sendall(out)
            except OSError:pass  # Admission already durable; query same IDs, never reissue.
    def close(self):
        self.socket.close()
        if os.path.lexists(self.path) and self.path.lstat().st_ino==self.inode:self.path.unlink()

def load_policy(path):
    p=pathlib.Path(path);s=p.lstat()
    require(stat.S_ISREG(s.st_mode) and s.st_uid in [0,os.getuid()] and not s.st_mode&0o022,'UNSAFE_POLICY')
    v=decode(p.read_bytes())
    require(exact(v,{'agentUid','workerUid','repo','baseSha','hosts','proposalPrefixes','snapshotAt','capabilities'}),'INVALID_POLICY')
    require(type(v['agentUid']) is int and type(v['workerUid']) is int and v['agentUid']!=v['workerUid'],'INVALID_POLICY')
    require(v['agentUid']==pwd.getpwnam('agent0').pw_uid and v['workerUid']==pwd.getpwnam('budchris').pw_uid==os.getuid(),'IDENTITY_DRIFT')
    require(v['repo']=='solrey3/Nix' and type(v['baseSha']) is str and SHA.fullmatch(v['baseSha']),'INVALID_POLICY')
    require(type(v['hosts']) is list and 1<=len(v['hosts'])<=64 and len(set(v['hosts']))==len(v['hosts']) and all(type(h) is str and ID.fullmatch(h) for h in v['hosts']),'INVALID_POLICY')
    require(type(v['proposalPrefixes']) is list and v['proposalPrefixes']==['hosts/tango/'],'INVALID_POLICY')
    require(v['capabilities']==['fleet.inventory.read'],'INVALID_POLICY')
    require(type(v['snapshotAt']) is int and v['snapshotAt']>0,'INVALID_POLICY')
    return v

def main():
    parser=argparse.ArgumentParser();parser.add_argument('--policy',required=True);parser.add_argument('--state',required=True);parser.add_argument('--socket',required=True)
    args=parser.parse_args();store=None;receiver=None
    try:
        policy=load_policy(args.policy);store=Store(args.state,policy);receiver=Receiver(store,args.socket)
        stopping=False
        def stop(_signum,_frame):
            nonlocal stopping
            stopping=True
        signal.signal(signal.SIGTERM,stop);signal.signal(signal.SIGINT,stop)
        while not stopping:receiver.serve_one()
    except KeyboardInterrupt:pass
    except Exception:print('OG_AGENT0_RECEIVER_BLOCKED',flush=True);return 1
    finally:
        if receiver:receiver.close()
        if store:store.close()
    return 0
if __name__=='__main__':raise SystemExit(main())
