"""Production composition only; no fixtures, injected faults or startup reads.

Uses unchanged inventory policy/Store/framing and the independently bound status
journal. Enablement is trusted systemd/Nix configuration, never a request field.
"""
import argparse
import importlib.util
import os
import pathlib
import pwd
import signal

B=pathlib.Path(__file__).resolve().parent

def load(name):
    spec=importlib.util.spec_from_file_location(name,B/(name+'.py'))
    module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
    return module

def main():
    parser=argparse.ArgumentParser()
    for name in ('policy','state','socket'):parser.add_argument('--'+name,required=True)
    parser.add_argument('--status-state')
    parser.add_argument('--cr-state') # Default-off; trusted systemd configuration only.
    args=parser.parse_args();inventory=None;status=None;receiver=None;cr=None
    try:
        endpoint=load('og_agent0_endpoint');health=load('tango_status')
        policy=endpoint.load_policy(args.policy)
        inventory=endpoint.Store(args.state,policy)
        if args.status_state is not None:
            if pathlib.Path('/proc/sys/kernel/hostname').read_text().strip()!='tango':raise ValueError()
            if os.getuid()!=pwd.getpwnam('budchris').pw_uid or os.getgid()!=992:raise ValueError()
            broker=load('status_broker')
            collector=broker.BrokerCollector(path='/run/og-tango-status-broker/snapshot.sock',broker_uid=pwd.getpwnam('og-tango-status').pw_uid)
            status=health.StatusStore(args.status_state,agent_uid=policy['agentUid'],collector=collector,enabled=True)
        combined=health.CombinedStore(inventory,status=status)
        if args.cr_state is not None:
            requests=load('change_requests')
            cr=requests.CRStore(args.cr_state,agent_uid=policy['agentUid'],maintainer_uid=policy['workerUid'])
            combined=requests.CRRouter(combined,cr)
        receiver=endpoint.Receiver(combined,args.socket)
        stopping=False
        def stop(_signum,_frame):
            nonlocal stopping
            stopping=True
        signal.signal(signal.SIGTERM,stop);signal.signal(signal.SIGINT,stop)
        while not stopping:receiver.serve_one()
    except KeyboardInterrupt:pass
    except Exception:
        print('OG_AGENT0_RECEIVER_BLOCKED',flush=True);return 1
    finally:
        if receiver:receiver.close()
        if cr:cr.close()
        if status:status.close()
        if inventory:inventory.close()
    return 0

if __name__=='__main__':raise SystemExit(main())
