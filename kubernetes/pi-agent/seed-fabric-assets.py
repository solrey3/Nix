#!/usr/bin/env python3
"""Seed public Fabric assets without its memory-backed Git clone. Check by default.

Runs on Tango. Never reads credentials or existing Fabric .env contents, never
starts OAuth, and never changes the Deployment. No existing asset is overwritten.
"""
import argparse
import hashlib
import json
from pathlib import Path, PurePosixPath
import subprocess
import tarfile
import tempfile
import urllib.request

COMMIT = "41377c7e1963dacaae8b3a9c97d475b36abe4a11"  # Fabric v1.4.497
ROOT = "/data/home/.config/fabric"
PREFIX = "KUBECONFIG=/etc/rancher/k3s/k3s.yaml kubectl -n pi-agent exec -i deployment/pi-agent -c agent -- "
REMOTE = ["ssh", "-o", "BatchMode=yes", "budchris@kilo"]
MAX_FILE = 4 * 1024 * 1024
MAX_TOTAL = 64 * 1024 * 1024


def selected(path):
    p = PurePosixPath(path)
    if str(p) != path or p.is_absolute() or ".." in p.parts:
        return False
    return (path.startswith("data/patterns/") or
            (path.startswith("data/strategies/") and len(p.parts) == 3 and p.suffix == ".json"))


def fetch(url):
    return urllib.request.urlopen(urllib.request.Request(url, headers={
        "User-Agent": "homelab-fabric-assets/1", "Accept": "application/vnd.github+json"
    }), timeout=120)


def collect(destination):
    with fetch(f"https://api.github.com/repos/danielmiessler/Fabric/git/trees/{COMMIT}?recursive=1") as response:
        tree = json.load(response)
    if tree.get("truncated"):
        raise RuntimeError("Upstream tree truncated")
    expected = {e["path"]: e for e in tree["tree"] if e["type"] == "blob" and selected(e["path"])}
    if not expected or sum(e.get("size", MAX_TOTAL) for e in expected.values()) > MAX_TOTAL:
        raise RuntimeError("Unexpected asset size/count")
    for e in expected.values():
        if e["mode"] not in ("100644", "100755") or not 0 <= e["size"] <= MAX_FILE:
            raise RuntimeError("Unexpected asset type/size")
    files = {}
    seen = set()
    with fetch(f"https://codeload.github.com/danielmiessler/Fabric/tar.gz/{COMMIT}") as response:
        with tarfile.open(fileobj=response, mode="r|gz") as archive:
            for member in archive:
                parts = PurePosixPath(member.name).parts
                path = "/".join(parts[1:])
                if path not in expected:
                    continue
                e = expected[path]
                if path in seen or not member.isfile() or member.size != e["size"]:
                    raise RuntimeError("Unexpected archive entry")
                seen.add(path)
                data = archive.extractfile(member).read(MAX_FILE + 1)
                blob = b"blob " + str(len(data)).encode() + b"\0" + data
                if len(data) != e["size"] or hashlib.sha1(blob).hexdigest() != e["sha"]:
                    raise RuntimeError("Git blob verification failed")
                relative = path.removeprefix("data/")
                if relative.startswith("strategies/"):
                    strategy = json.loads(data)
                    if not isinstance(strategy, dict) or not isinstance(strategy.get("prompt"), str):
                        raise RuntimeError("Invalid strategy")
                target = destination / relative
                target.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
                target.write_bytes(data)
                target.chmod(0o600)
                files[relative] = {"sha256": hashlib.sha256(data).hexdigest(), "size": len(data)}
                # Do not drain unrelated large assets that follow data/strategies.
                if len(seen) == len(expected):
                    break
    if seen != set(expected):
        raise RuntimeError("Archive missing expected assets")
    manifest = {"release": "v1.4.497", "commit": COMMIT, "files": files}
    (destination / "manifest.json").write_text(json.dumps(manifest, sort_keys=True) + "\n")
    return manifest


def remote(command, data):
    result = subprocess.run(REMOTE + [PREFIX + command], input=data, capture_output=True, timeout=60)
    if result.returncode:
        raise RuntimeError("Remote asset operation failed; output suppressed (no credentials inspected)")
    return result.stdout.decode().strip()


INSTALL = r'''
import fs from 'node:fs';
import path from 'node:path';
import crypto from 'node:crypto';
const root='/data/home/.config/fabric', stage=process.argv[2];
if(!stage.startsWith(root+'/.asset-seed-')||!/^\.asset-seed-[A-Za-z0-9]+$/.test(path.basename(stage)))throw Error('Unexpected stage');
function directory(p){if(fs.existsSync(p)){if(!fs.lstatSync(p).isDirectory()||fs.lstatSync(p).isSymbolicLink())throw Error('Unsafe directory');}else fs.mkdirSync(p,{mode:0o700});}
for(const p of ['/data/home','/data/home/.config',root,stage])directory(p);
const manifest=JSON.parse(fs.readFileSync(stage+'/manifest.json','utf8'));
if(manifest.commit!=='41377c7e1963dacaae8b3a9c97d475b36abe4a11')throw Error('Unexpected commit');
const hash=p=>crypto.createHash('sha256').update(fs.readFileSync(p)).digest('hex');
for(const [name,m] of Object.entries(manifest.files)){
 if(!/^(patterns\/.+|strategies\/[^/]+\.json)$/.test(name)||name.split('/').some(x=>x==='..'||x==='.'))throw Error('Unsafe asset path');
 const src=stage+'/'+name,dst=root+'/'+name;
 if(!fs.lstatSync(src).isFile()||fs.lstatSync(src).isSymbolicLink()||hash(src)!==m.sha256)throw Error('Asset integrity failed');
 let parent=root;for(const part of name.split('/').slice(0,-1)){parent+='/'+part;directory(parent);}
 if(fs.existsSync(dst)&&(!fs.lstatSync(dst).isFile()||fs.lstatSync(dst).isSymbolicLink()||hash(dst)!==m.sha256))throw Error('Existing asset differs; refusing overwrite');
}
// Validate every destination before copying. Credentials are never read/copied.
for(const name of Object.keys(manifest.files)){
 const dst=root+'/'+name;
 if(!fs.existsSync(dst)){fs.copyFileSync(stage+'/'+name,dst,fs.constants.COPYFILE_EXCL);fs.chmodSync(dst,0o600);}
}
const index=root+'/unique_patterns.txt';
let names=fs.readdirSync(root+'/patterns',{withFileTypes:true}).filter(e=>e.isDirectory()).map(e=>e.name);
if(fs.existsSync(index)){
 if(!fs.lstatSync(index).isFile()||fs.lstatSync(index).isSymbolicLink())throw Error('Unsafe index');
 names.push(...fs.readFileSync(index,'utf8').split('\n').filter(Boolean));
}
const indexData=[...new Set(names)].sort().join('\n')+'\n';
fs.writeFileSync(stage+'/index',indexData,{mode:0o600});fs.renameSync(stage+'/index',index);
const marker=root+'/patterns/loaded';
if(fs.existsSync(marker)){if(!fs.lstatSync(marker).isFile()||fs.lstatSync(marker).isSymbolicLink())throw Error('Unsafe marker');}
else fs.writeFileSync(marker,'',{mode:0o600,flag:'wx'});
const provenance=root+'/assets-v1.4.497.json';
if(fs.existsSync(provenance)){if(!fs.lstatSync(provenance).isFile()||fs.lstatSync(provenance).isSymbolicLink()||hash(provenance)!==hash(stage+'/manifest.json'))throw Error('Existing provenance differs');}
else {fs.copyFileSync(stage+'/manifest.json',provenance,fs.constants.COPYFILE_EXCL);fs.chmodSync(provenance,0o600);}
fs.chmodSync(root,0o700);
const env=root+'/.env';if(fs.existsSync(env)){if(!fs.lstatSync(env).isFile()||fs.lstatSync(env).isSymbolicLink())throw Error('Unsafe configuration');fs.chmodSync(env,0o600);}
fs.rmSync(stage,{recursive:true});
console.log(`PASS: installed and verified ${Object.keys(manifest.files).length} public assets; ${new Set(names).size} patterns; existing credentials untouched`);
'''


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply", action="store_true", help="install validated public assets into the existing agent PVC")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="pi-fabric-assets-") as temp:
        directory = Path(temp)
        manifest = collect(directory)
        print(f"PASS: {len(manifest['files'])} public assets matched pinned Git blobs; "
              f"{sum(m['size'] for m in manifest['files'].values())} bytes")
        if not args.apply:
            print("Check only; use --apply to seed the existing runtime")
            return
        stage = remote("node --input-type=module", (
            "import fs from 'node:fs'; const root='" + ROOT + "';"
            "if(!fs.lstatSync(root).isDirectory()||fs.lstatSync(root).isSymbolicLink())throw Error('Unsafe root');"
            "console.log(fs.mkdtempSync(root+'/.asset-seed-',{encoding:'utf8'}));"
        ).encode())
        if not stage.startswith(ROOT + "/.asset-seed-") or not stage.removeprefix(ROOT + "/.asset-seed-").isalnum():
            raise RuntimeError("Unexpected remote stage")
        print("PASS: private remote staging directory created", flush=True)
        # Public selected files only, no full repository, secrets or running-state backup.
        with tempfile.TemporaryFile() as stream:
            with tarfile.open(fileobj=stream, mode="w") as archive:
                for child in sorted(directory.iterdir()):
                    archive.add(child, arcname=child.name)
            stream.seek(0)
            result = subprocess.run(REMOTE + [PREFIX + f"tar --no-same-owner --no-overwrite-dir -C {stage} -xpf -"],
                                    input=stream.read(), capture_output=True, timeout=90)
            if result.returncode:
                raise RuntimeError("Asset transfer failed; staging retained for inspection")
        print("PASS: public asset transfer complete", flush=True)
        print(remote(f"node --input-type=module - {stage}", INSTALL.encode()))


if __name__ == "__main__":
    main()
