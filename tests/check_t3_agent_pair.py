"""Run the real helper through a pseudo-terminal with no network or credentials."""
import os
import select
import subprocess
import sys


# Run the SSH payload unchanged; replace only the external commands it calls.
STUBS = r'''
ssh() {
  [[ $* == '-T -o BatchMode=yes -o ConnectTimeout=10 kilo bash -s -- '* ]] || exit 90
  shift 6
  "$@"
}
tailscale() {
  [[ $CASE != offline ]] || return 1
  echo '{"BackendState":"Running","MagicDNSSuffix":"test.ts.net"}'
}
kubectl() {
  [[ $KUBECONFIG == /etc/rancher/k3s/k3s.yaml && $1 == -n && $2 == t3-agent ]] || exit 91
  shift 2
  case "$*" in
    'rollout status deploy/t3-agent '*) [[ $CASE != pending ]] ;;
    'get ingress t3-agent -o json')
      host=t3-agent.test.ts.net
      [[ $CASE != wrong_host ]] || host=other.test.ts.net
      jq -n --arg host "$host" '{spec:{ingressClassName:"tailscale"},
        status:{loadBalancer:{ingress:[{hostname:$host}]}}}
        | if env.CASE == "funnel" then .metadata.annotations["tailscale.com/funnel"] = "true" else . end' ;;
    'exec deploy/t3-agent -c agent -- t3 auth pairing create '*)
      echo 'mint' >&3
      [[ $* == *'--base-url https://t3-agent.test.ts.net --ttl 5m '* && $* == *' --json' ]] || exit 92
      scopes='["orchestration:read","terminal:operate"]'
      if [[ $* == *' --scope orchestration:read '* ]]; then
        [[ $CASE != link ]] || exit 93
        [[ $CASE == overscoped ]] || scopes='["orchestration:read"]'
      fi
      host=t3-agent.test.ts.net
      [[ $CASE != bad_url ]] || host=wrong.test.ts.net
      printf '{"credential":"TEST-ONLY","pairUrl":"https://%s/pair#token=TEST-ONLY","scopes":%s}\n' "$host" "$scopes"
      if [[ $CASE == error ]]; then echo TEST-ONLY >&2; exit 95; fi
      if [[ $CASE == extra ]]; then echo TEST-ONLY; fi ;;
    *) exit 94 ;;
  esac
}
export -f tailscale kubectl
# Record attempts separately, even when the helper silences kubectl errors.
exec 3>&2
helper=$1; shift
source "$helper"
'''


def check(case, *args, expect=None, mint=False, tty=True):
    master, slave = os.openpty()
    try:
        result = subprocess.run(
            ["bash", "-c", STUBS, "test", sys.argv[1], *args],
            env={**os.environ, "CASE": case}, stdout=slave if tty else subprocess.PIPE,
            stderr=subprocess.PIPE, timeout=10,
        )
        output = os.read(master, 4096) if select.select([master], [], [], 0)[0] else result.stdout or b""
        assert (result.returncode == 0) == (expect is not None), case
        assert output.strip() == (expect or b""), case
        assert b"TEST-ONLY" not in result.stderr, case
        assert result.stderr.splitlines().count(b"mint") == int(mint), case
    finally:
        os.close(slave)
        os.close(master)


check("link", expect=b"https://t3-agent.test.ts.net/pair#token=TEST-ONLY", mint=True)
check("token", "--read-only", "--token", expect=b"TEST-ONLY", mint=True)
check("pipe", tty=False)
check("invalid", "--other")
check("pending")
check("offline")
check("wrong_host")
check("funnel")
check("error", mint=True)
check("extra", mint=True)
check("bad_url", mint=True)
check("overscoped", "--read-only", mint=True)
