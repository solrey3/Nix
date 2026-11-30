import importlib.util,json,os,pathlib,socket,tempfile,threading,unittest,copy,hashlib
B=pathlib.Path(__file__).resolve().parent

def module(name,path):
 s=importlib.util.spec_from_file_location(name,path);m=importlib.util.module_from_spec(s);s.loader.exec_module(m);return m
new=module('auto_receiver',B/'og_agent0_endpoint.py')
old=module('legacy_receiver',B/'legacy_receiver_fixture.py')
client=module('client',B/'og_agent0_client.py')
UID=os.getuid();WORKER=UID+10000
class AutoTests(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory(dir=B,prefix='fx-');self.root=pathlib.Path(self.tmp.name);self.now=1800000000000;self.i=0
  self.policy={'agentUid':UID,'workerUid':WORKER,'repo':'solrey3/Nix','baseSha':'a'*40,'hosts':['tango','kilo'],'proposalPrefixes':['hosts/tango/'],'snapshotAt':self.now-99999,'capabilities':['fleet.inventory.read']}
  self.store=new.Store(self.root/'state',self.policy,lambda:self.now)
 def tearDown(self):self.store.close();self.tmp.cleanup()
 def env(self):
  self.i+=1
  return {'version':1,'taskId':f'task-{self.i}','idempotencyKey':f'idem-{self.i}','agent':'og','capability':'fleet.inventory.read','intent':'Return the registered configured-host inventory. Do not probe or change hosts.','repo':'solrey3/Nix','baseSha':'a'*40,'inputRefs':[],'inputHashes':[],'limits':{'timeoutMs':120000},'taskType':'planning','routePolicyVersion':'shared-v1','expiresAt':self.now+300000}
 def call(self,r,uid=UID):return new.safe_dispatch(self.store,uid,r)
 def submit(self,v=None):return self.call({'op':'submit','envelope':v or self.env()})
 def test_fresh_atomic_automatic_completion(self):
  r=self.submit();self.assertTrue(r['ok']);self.assertEqual(r['state'],'succeeded');self.assertEqual(r['execution'],'automatic-configured-inventory');self.assertEqual(r['modelRoute'],'none');self.assertFalse(r['ownerApproval']);self.assertEqual(r['sequence'],2)
  states=[r[0] for r in self.store.db.execute('SELECT state FROM events ORDER BY seq')];self.assertEqual(states,['accepted','running','succeeded'])
  result=self.call({'op':'inventory-result','receiptId':r['receiptId']})['inventory'];self.assertEqual(result['runtimeVerification'],'unverified');self.assertEqual(result['hosts'],['tango','kilo'])
 def test_duplicate_has_original_digest_and_no_recomputation(self):
  v=self.env();r=self.submit(v);self.store.inventory=lambda:(_ for _ in ()).throw(AssertionError('recompute'))
  again=self.submit(v);self.assertTrue(again['duplicate']);self.assertEqual(again['receiptId'],r['receiptId']);self.assertEqual(again['result'],r['result']);self.assertEqual(again['sequence'],2)
 def test_completed_history_survives_restart_and_expiry(self):
  v=self.env();r=self.submit(v);self.store.close();self.now+=3600000;self.store=new.Store(self.root/'state',self.policy,lambda:self.now)
  again=self.submit(v);self.assertEqual(again['state'],'succeeded');self.assertEqual(again['receiptId'],r['receiptId'])
 def test_conflicting_payload_and_replay_keys_denied(self):
  v=self.env();self.submit(v)
  for field in ['intent','taskId','idempotencyKey','expiresAt']:
   altered=copy.deepcopy(v);altered[field]=altered[field]+1 if field=='expiresAt' else altered[field]+'x';self.assertFalse(self.submit(altered)['ok'])
 def test_only_fixed_inventory_request(self):
  for key,val in [('intent','rebuild tango now'),('capability','nix.proposal.draft'),('capability','shell'),('repo','other/repo'),('baseSha','b'*40),('inputRefs',['auth']),('inputHashes',['0'*64]),('approvalRef','owner-said-yes'),('environment',{'KEY':'value'})]:
   v=self.env();v[key]=val;self.assertFalse(self.submit(v)['ok'])
 def test_all_manual_and_mutation_operations_denied(self):
  r=self.submit()
  for uid in [UID,WORKER]:
   for op in ['claim','finish','heartbeat','block','apply','approve','rebuild']:
    self.assertEqual(self.call({'op':op,'receiptId':r['receiptId'],'lease':'fake'},uid)['error'],'OPERATION_DENIED')
 def test_worker_reads_only_no_submit_or_result_export(self):
  r=self.submit();self.assertTrue(self.call({'op':'status','receiptId':r['receiptId']},WORKER)['ok']);self.assertFalse(self.submit_as_worker()['ok'])
 def submit_as_worker(self):return self.call({'op':'submit','envelope':self.env()},WORKER)
 def test_unknown_peer_denied(self):self.assertEqual(self.call({'op':'submit','envelope':self.env()},WORKER+1)['error'],'PEER_DENIED')
 def test_transaction_rollback_on_lookup_failure(self):
  self.store.inventory=lambda:(_ for _ in ()).throw(RuntimeError('private error not exported'))
  r=self.submit();self.assertEqual(r['error'],'INTERNAL_OR_STORAGE_FAILURE');self.assertNotIn('private',json.dumps(r));self.assertEqual(self.store.db.execute('SELECT count(*) FROM tasks').fetchone()[0],0);self.assertEqual(self.store.db.execute('SELECT count(*) FROM events').fetchone()[0],0)
 def test_artifact_is_stored_and_integrity_checked(self):
  r=self.submit();self.store.db.execute('UPDATE artifacts SET content=? WHERE receipt=?',(b'{}',r['receiptId']));self.assertEqual(self.call({'op':'inventory-result','receiptId':r['receiptId']})['error'],'ARTIFACT_INTEGRITY_FAILURE')
 def test_legacy_manual_migration_no_queued_replay(self):
  self.store.close();legacy=old.Store(self.root/'legacy',self.policy,lambda:self.now)
  envs=[self.env() for _ in range(3)];receipts=[old.safe_dispatch(legacy,UID,{'op':'submit','envelope':v}) for v in envs]
  claim=old.safe_dispatch(legacy,WORKER,{'op':'claim','receiptId':receipts[0]['receiptId']});old.safe_dispatch(legacy,WORKER,{'op':'finish','receiptId':receipts[0]['receiptId'],'lease':claim['lease']})
  old.safe_dispatch(legacy,WORKER,{'op':'claim','receiptId':receipts[1]['receiptId']})
  before_expiry=[r[0] for r in legacy.db.execute('SELECT expiry FROM tasks ORDER BY receipt')];legacy.close()
  migrated=new.Store(self.root/'legacy',self.policy,lambda:self.now)
  try:
   rows=[new.safe_dispatch(migrated,UID,{'op':'submit','envelope':v}) for v in envs]
   self.assertEqual([r['state'] for r in rows],['succeeded','unknown','blocked']);self.assertTrue(all(r['execution']=='manual-og' for r in rows));self.assertEqual(rows[2]['code'],'LEGACY_QUEUE_REQUIRES_REVIEW')
   self.assertEqual(before_expiry,[r[0] for r in migrated.db.execute('SELECT expiry FROM tasks ORDER BY receipt')]);self.assertEqual(rows[0]['receiptId'],receipts[0]['receiptId']);self.assertEqual(new.safe_dispatch(migrated,UID,{'op':'inventory-result','receiptId':rows[0]['receiptId']})['inventory']['hosts'],['tango','kilo'])
   self.assertEqual(migrated.db.execute('SELECT count(*) FROM tasks').fetchone()[0],3)
  finally:migrated.close();self.store=new.Store(self.root/'state',self.policy,lambda:self.now)
 def test_interrupted_automatic_state_never_replays(self):
  r=self.submit();self.store.db.execute("UPDATE tasks SET state='running',lease='synthetic' WHERE receipt=?",(r['receiptId'],));self.store.close();self.store=new.Store(self.root/'state',self.policy,lambda:self.now)
  out=self.call({'op':'status','receiptId':r['receiptId']});self.assertEqual(out['state'],'unknown');self.assertEqual(out['execution'],'automatic-configured-inventory')
 def test_policy_change_never_silently_retargets_history(self):
  r=self.submit();self.store.close()
  with self.assertRaises(new.Denied):new.Store(self.root/'state',{**self.policy,'baseSha':'b'*40},lambda:self.now)
  self.store=new.Store(self.root/'state',self.policy,lambda:self.now);self.assertEqual(self.call({'op':'status','receiptId':r['receiptId']})['state'],'succeeded')
 def test_deadline_and_json_boundaries(self):
  for key,value in [('expiresAt',self.now),('expiresAt',self.now+3600001),('limits',{'timeoutMs':True}),('limits',{'timeoutMs':300001})]:
   v=self.env();v[key]=value;self.assertFalse(self.submit(v)['ok'])
  for wire in [b'\xff',b'x'*16385,b'{"op":"submit","op":"approve"}',b'{"v":NaN}']:
   with self.assertRaises(new.Denied):new.decode(wire)
 def test_no_tool_model_or_fleet_executor_imports(self):
  import ast
  t=ast.parse((B/'og_agent0_endpoint.py').read_text());modules={n.names[0].name for n in ast.walk(t) if isinstance(n,ast.Import)}
  self.assertFalse(modules&{'subprocess','requests','urllib','http'})
 def test_socket_receipt_and_peer_boundary(self):
  run=self.root/'r';run.mkdir(mode=0o710);rx=new.Receiver(self.store,run/'s');results=[]
  def go():results.append(client.call({'op':'submit','envelope':self.env()},str(run/'s')))
  t=threading.Thread(target=go);t.start();rx.serve_one();t.join(5);rx.close();self.assertFalse(t.is_alive());self.assertEqual(results[0]['state'],'succeeded')
 def test_existing_socket_is_not_reset(self):
  run=self.root/'r';run.mkdir(mode=0o710);(run/'s').write_text('preserve')
  with self.assertRaises(new.Denied):new.Receiver(self.store,run/'s')
  self.assertEqual((run/'s').read_text(),'preserve')
 def test_state_and_lock_are_private_single_writer(self):
  with self.assertRaises(new.Denied):new.Store(self.root/'state',self.policy)
  self.assertEqual((self.root/'state').stat().st_mode&0o777,0o700);self.assertEqual((self.root/'state/receipts.sqlite').stat().st_mode&0o777,0o600)
if __name__=='__main__':unittest.main()
