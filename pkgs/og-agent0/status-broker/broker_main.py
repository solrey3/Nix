"""Pinned service entrypoint; no request-controlled configuration or shell."""
import importlib.util
import os
import pathlib
import pwd
import signal
import sys

def load(name):
    path=pathlib.Path(__file__).with_name(name+'.py')
    spec=importlib.util.spec_from_file_location(name,path);value=importlib.util.module_from_spec(spec);spec.loader.exec_module(value);return value

def main():
    broker=None
    try:
        if len(sys.argv)!=2 or pathlib.Path('/proc/sys/kernel/hostname').read_text().strip()!='tango':return 1
        if os.getuid()!=pwd.getpwnam('og-tango-status').pw_uid or os.getgid()!=992:return 1
        collector=load('tango_collector').SystemdCollector(helper=sys.argv[1])
        broker=load('status_broker').Broker('/run/og-tango-status-broker/snapshot.sock',
            receiver_uid=pwd.getpwnam('budchris').pw_uid,collector=collector)
        stopping=False
        def stop(*_):
            nonlocal stopping
            stopping=True
        signal.signal(signal.SIGTERM,stop);signal.signal(signal.SIGINT,stop)
        while not stopping:broker.serve_one()
        return 0
    except Exception:
        print('TANGO_STATUS_BROKER_BLOCKED',flush=True);return 1
    finally:
        if broker:broker.close()

if __name__=='__main__':raise SystemExit(main())
