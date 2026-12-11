#!/usr/bin/env python3
"""Bounded fixed-target MPD control. No retries, raw commands, paths or URLs."""
import json, socket, sys
TARGETS={'alpha':'100.79.117.13','bravo':'100.88.89.21'}
ACTIONS={'status':'status','play':'play','pause':'pause 1','stop':'stop','next':'next','previous':'previous'}
def request(args):
 if len(args) not in (2,3) or args[0] not in TARGETS: raise ValueError('usage: music.py alpha|bravo status|play|pause|stop|next|previous|volume [0..100]')
 target,action=args[:2]
 if action=='volume':
  if len(args)!=3 or not args[2].isascii() or not args[2].isdigit() or not 0<=int(args[2])<=100: raise ValueError('volume must be an integer 0..100')
  command='setvol '+str(int(args[2]))
 else:
  if len(args)!=2 or action not in ACTIONS: raise ValueError('unsupported action or extra argument')
  command=ACTIONS[action]
 return target,action,command

def main():
 target,action,command=request(sys.argv[1:])
 sent=False
 try:
  with socket.create_connection((TARGETS[target],6600),timeout=5) as sock:
   sock.settimeout(5)
   with sock.makefile('rb') as stream:
    if not stream.readline(256).startswith(b'OK MPD '): raise RuntimeError('unexpected MPD greeting')
    sock.sendall((command+'\n').encode('ascii')); sent=True
    lines=[]; total=0
    for _ in range(128):
     line=stream.readline(4096); total+=len(line)
     if not line or total>16384: raise RuntimeError('bounded response incomplete')
     if line==b'OK\n': break
     if line.startswith(b'ACK '): raise RuntimeError('MPD rejected command')
     lines.append(line.decode('utf-8','replace').strip())
    else: raise RuntimeError('response limit')
    result={'target':target,'action':action,'acknowledged':True}
    if action=='status':
     allowed={'volume','repeat','random','single','consume','playlistlength','state','elapsed','duration'}
     result['status']={k:v for line in lines for k,sep,v in [line.partition(': ')] if sep and k in allowed}
    print(json.dumps(result))
 except (OSError,RuntimeError):
  print(json.dumps({'target':target,'action':action,'ok':False,'outcome':'unknown; do not retry mutation automatically' if sent and action!='status' else 'failed','detail':'MPD request failed; reconcile with status'}))
  return 1
 return 0
if __name__=='__main__':
 try: sys.exit(main())
 except ValueError as e: print(str(e),file=sys.stderr); sys.exit(2)
