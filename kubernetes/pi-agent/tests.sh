#!/usr/bin/env bash
# Local by default. --rbac is a READ-ONLY live test AFTER approved RBAC deployment.
set -euo pipefail
cd "$(dirname "$0")"
if [[ "${1:-}" == --rbac ]]; then
  command -v kubectl >/dev/null
  identity=(--as=system:serviceaccount:pi-agent:pi-agent
    --as-group=system:serviceaccounts --as-group=system:serviceaccounts:pi-agent
    --as-group=system:authenticated)
  check() {
    local expected="$1" actual
    shift
    # can-i exits nonzero for an expected denial. Reject errors, not just 'yes'.
    actual="$(kubectl "${identity[@]}" auth can-i "$@" 2>/dev/null || true)"
    if [[ "$actual" != "$expected" ]]; then
      printf 'FAIL expected %s: %s\n' "$expected" "$*" >&2
      exit 1
    fi
  }
  for ns in media network web; do
    for resource in pods events services endpoints persistentvolumeclaims \
      deployments.apps statefulsets.apps daemonsets.apps replicasets.apps \
      jobs.batch cronjobs.batch events.events.k8s.io endpointslices.discovery.k8s.io; do
      for verb in get list watch; do check yes "$verb" "$resource" -n "$ns"; done
    done
    check yes get pods --subresource=log -n "$ns"
    for resource in secrets configmaps; do
      for verb in get list watch; do check no "$verb" "$resource" -n "$ns"; done
    done
    for subresource in exec attach portforward; do
      check no create pods --subresource="$subresource" -n "$ns"
      check no get pods --subresource="$subresource" -n "$ns"
    done
    for verb in create update patch delete deletecollection; do
      for resource in pods deployments.apps services roles.rbac.authorization.k8s.io \
        rolebindings.rbac.authorization.k8s.io; do
        check no "$verb" "$resource" -n "$ns"
      done
    done
    check no update deployments.apps --subresource=scale -n "$ns"
    check no patch deployments.apps --subresource=scale -n "$ns"
    check no create serviceaccounts --subresource=token -n "$ns"
    check no create rolebindings.rbac.authorization.k8s.io -n "$ns"
    check no bind roles.rbac.authorization.k8s.io -n "$ns"
    check no escalate roles.rbac.authorization.k8s.io -n "$ns"
  done
  for ns in pi-agent default hermes kube-system tailscale; do
    check no list pods -n "$ns"
    check no get secrets -n "$ns"
    check no get pods --subresource=log -n "$ns"
  done
  for resource in nodes namespaces persistentvolumes clusterroles.rbac.authorization.k8s.io; do
    check no list "$resource"
  done
  check no get nodes --subresource=proxy
  check no impersonate users
  printf 'PASS: impersonated allowed and forbidden RBAC checks\n'
  exit
fi

python3 - <<'PY'
import re
from pathlib import Path
import yaml

def load(p): return list(yaml.safe_load_all(Path(p).read_text()))
docs=load('manifests.yaml'); roles=load('rbac.yaml'); maintenance=load('maintenance.yaml')[0]
assert all(d['kind'] not in ['Service','Ingress','ClusterRole','ClusterRoleBinding','Secret'] for d in docs+roles)
deployment=next(d for d in docs if d['kind']=='Deployment')
assert deployment['spec']['replicas'] in [0,1]
assert deployment['spec']['strategy']['type']=='Recreate'
pod=deployment['spec']['template']['spec']
assert pod['nodeSelector']=={'kubernetes.io/hostname':'kilo'}
assert pod['hostname']=='pi-agent'
assert pod['serviceAccountName']=='pi-agent'
assert pod['automountServiceAccountToken'] is False
assert not any(pod.get(k,False) for k in ['hostPID','hostIPC','hostNetwork'])
assert pod['securityContext']['runAsNonRoot']
assert pod['securityContext']['runAsUser']==1000
assert pod['securityContext']['seccompProfile']['type']=='RuntimeDefault'
for p in [pod,maintenance['spec']]:
 assert not any('hostPath' in v for v in p['volumes'])
 for c in p['containers']:
  s=c['securityContext']
  assert s['allowPrivilegeEscalation'] is False and s['readOnlyRootFilesystem'] is True
  assert s['capabilities']['drop']==['ALL']
  assert 'livenessProbe' not in c
  image=c['image']
  assert re.fullmatch(r'ghcr.io/solrey3/pi-agent-tools-private@sha256:[a-f0-9]{64}',image)
assert maintenance['spec']['containers'][0]['image']==pod['containers'][0]['image']
assert pod['imagePullSecrets']==[{'name':'pi-agent-registry'}]
live_tailnet=next(c for c in pod['containers'] if c['name']=='tailnet')
assert not {'diagnostic-token','ssh-source','github-config'} & {v['name'] for v in live_tailnet['volumeMounts']}
assert 'diagnostic-token' in {v['name'] for v in pod['containers'][0]['volumeMounts']}
assert next(v for v in pod['volumes'] if v['name']=='diagnostic-token')['projected']['sources'][0]['serviceAccountToken']['expirationSeconds']==3600
config=next(d['data'] for d in docs if d['kind']=='ConfigMap' and d['metadata']['name']=='pi-agent-config')
assert 'PI_PLUGINS' not in config
instructions=next(d['data']['AGENTS.md'] for d in docs if d['kind']=='ConfigMap' and d['metadata']['name']=='pi-agent-instructions')
assert instructions==Path('AGENTS.md').read_text()
assert next(v for v in pod['containers'][0]['volumeMounts'] if v['name']=='agent-instructions')=={
 'name':'agent-instructions','mountPath':'/etc/pi-agent/AGENTS.md','subPath':'AGENTS.md','readOnly':True}
assert 'agent-instructions' not in {v['name'] for v in live_tailnet['volumeMounts']}
import json
oc=json.loads(Path('opencode.json').read_text())
assert oc['model']==oc['small_model']=='opencode/big-pickle'
assert oc['enabled_providers']==['opencode']
assert oc['provider']['opencode']['options']['apiKey']=='public'
assert all(m=='big-pickle' or m.endswith('-free') for m in oc['provider']['opencode']['whitelist'])
assert oc['plugin']==[] and oc['mcp']=={} and oc['autoupdate'] is False
assert (config['PI_PROVIDER'],config['PI_MODEL']) == ('openai-codex','gpt-6.1-sol')
assert not any(e['name'] in {'PI_PLUGINS', 'OPENROUTER_API_KEY'} for e in pod['containers'][0]['env'])
claim=next(d for d in docs if d['kind']=='PersistentVolumeClaim')
assert claim['spec']['storageClassName']=='local-path'
network=next(d['spec'] for d in docs if d['kind']=='NetworkPolicy')
assert network['ingress']==[] and set(network['policyTypes'])=={'Ingress','Egress'}
assert {d['metadata']['namespace'] for d in roles}=={'media','network','web'}
for role in (d for d in roles if d['kind']=='Role'):
 for rule in role['rules']:
  assert set(rule['verbs']) <= {'get','list','watch'}
  assert not set(rule['resources']) & {'secrets','configmaps','*','pods/exec','pods/attach','pods/portforward'}
  if 'pods/log' in rule['resources']: assert rule['verbs']==['get']
for binding in (d for d in roles if d['kind']=='RoleBinding'):
 assert binding['roleRef']['kind']=='Role'
 assert binding['subjects']==[{'kind':'ServiceAccount','name':'pi-agent','namespace':'pi-agent'}]
assert maintenance['spec']['automountServiceAccountToken'] is False
mount=next(v for v in pod['containers'][0]['volumeMounts'] if v['name']=='github-config')
assert mount=={'name':'github-config','mountPath':'/data/home/.config/gh','readOnly':True}
secret=next(v['secret'] for v in pod['volumes'] if v['name']=='github-config')
assert secret['secretName']=='pi-agent-github' and secret['optional'] is False
assert secret['defaultMode']==0o440
assert {i['key']:i['path'] for i in secret['items']}=={'hosts.yml':'hosts.yml','config.yml':'config.yml'}
assert all(v['name']!='github-config' for v in maintenance['spec']['volumes'])
assert not any(e['name'] in ['GH_TOKEN','GITHUB_TOKEN'] for e in pod['containers'][0]['env'])
# Staged tools patch is intentionally not auto-applied or a standalone resource.
patch=yaml.safe_load(Path('tools-runtime.patch.yaml').read_text())['spec']['template']['spec']
assert patch['automountServiceAccountToken'] is False
assert patch['imagePullSecrets']==[{'name':'pi-agent-registry'}]
agent,tailnet=patch['containers']
assert agent['name']=='agent' and tailnet['name']=='tailnet'
assert agent['image']==tailnet['image']==live_tailnet['image']==pod['containers'][0]['image']
assert agent['image'].startswith('ghcr.io/solrey3/pi-agent-tools-private@sha256:')
assert tailnet['securityContext']['capabilities']['drop']==['ALL']
assert tailnet['securityContext']['allowPrivilegeEscalation'] is False
assert tailnet['securityContext']['readOnlyRootFilesystem'] is True
assert 'livenessProbe' not in tailnet
assert not {'diagnostic-token','github-config','ssh-source'} & {v['name'] for v in tailnet['volumeMounts']}
assert 'diagnostic-token' in {v['name'] for v in agent['volumeMounts']}
assert all('hostPath' not in v for v in patch['volumes'])
assert next(v for v in patch['volumes'] if v['name']=='ssh-runtime')['emptyDir']['medium']=='Memory'
assert next(v for v in patch['volumes'] if v['name']=='diagnostic-token')['projected']['sources'][0]['serviceAccountToken']['expirationSeconds']==3600
bootstrap=load('tools-tailnet-bootstrap.yaml')[0]
assert bootstrap['kind']=='Pod' and bootstrap['spec']['automountServiceAccountToken'] is False
assert bootstrap['spec']['containers'][0]['image']==tailnet['image']
assert bootstrap['spec']['restartPolicy']=='Never'
assert not {'diagnostic-token','github-config','ssh-source'} & {v['name'] for v in bootstrap['spec']['volumes']}
assert all('hostPath' not in v for v in bootstrap['spec']['volumes'])
assert bootstrap['spec']['securityContext']['runAsUser']==1000
print('PASS: live/staged storage, routing, credential mounts, and security invariants')
PY
kubeconform -strict -summary -kubernetes-version 1.35.0 manifests.yaml rbac.yaml maintenance.yaml tools-tailnet-bootstrap.yaml
shellcheck tests.sh smoke-test.sh tailnet-start.sh tailnet-ready.sh ssh-connect.sh prepare-ssh.sh fabric-claude-text.sh
python3 - <<'PY'
# Compile without creating a repository __pycache__.
from pathlib import Path
for name in ['provision-secrets.py','provision-github.py','provision-runtime.py',
             'scan-secrets.py','seed-fabric-assets.py','test_github.py','test_runtime.py']:
 p=Path(name)
 compile(p.read_text(),str(p),'exec')
print('PASS: provisioning and scan script syntax')

# Mock both external commands: no vault/cluster reads or writes in this test.
import contextlib, io, json, sys, types
from unittest.mock import patch
module=types.ModuleType('provision')
exec(compile(Path('provision-secrets.py').read_text(),'provision-secrets.py','exec'),module.__dict__)
fixture=('TELEGRAM_BOT_TOKEN=123456789:'+'A'*40+'\n'
         'TELEGRAM_ALLOWED_USER_IDS=123456789\n'
         'OPENROUTER_API_KEY=sk-or-v1-'+'B'*40+'\n').encode()
calls=[]
def run(argv,**kwargs):
 calls.append((argv,kwargs))
 if argv[0]=='op':return types.SimpleNamespace(returncode=0,stdout=fixture)
 payload=json.loads(kwargs['input'])
 assert payload['kind']=='List'
 assert {s['metadata']['name'] for s in payload['items']}=={'pi-agent-telegram','pi-agent-openrouter'}
 assert all('--server-side' in a for a in argv if 'kubectl' in a)
 assert not any('AAAA' in a or 'BBBB' in a for a in argv)
 return types.SimpleNamespace(returncode=0)
with patch.object(sys,'argv',['provision-secrets.py']), patch.object(module.subprocess,'run',run):
 output=io.StringIO()
 with contextlib.redirect_stdout(output):module.main()
 assert 'AAAA' not in output.getvalue() and 'BBBB' not in output.getvalue()
assert len(calls)==2
with patch.object(sys,'argv',['provision-secrets.py']), patch.object(module.subprocess,'run',return_value=types.SimpleNamespace(returncode=1)):
 try:module.main()
 except SystemExit as e:assert 'Details suppressed' in str(e)
 else:raise AssertionError('vault failure did not fail closed')
print('PASS: mocked secret provisioning and fail-closed vault failure')
PY
python3 test_github.py
python3 test_runtime.py
node --test test_fabric_fallback.mjs
