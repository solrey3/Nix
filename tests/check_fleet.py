"""Validate both default and overridden generated Kubernetes manifests."""
import errno
import hashlib
import json
import os
import signal
import sys
from pathlib import Path

import yaml


def check(path, selector, mount, uid, gid, url):
    text = Path(path).read_text()
    assert "@NODE_SELECTOR@" not in text
    docs = list(yaml.safe_load_all(text))
    deployments = {
        doc["metadata"]["name"]: doc["spec"]["template"]["spec"]
        for doc in docs if doc["kind"] == "Deployment"
    }
    for name in ("jellyfin", "pihole"):
        assert deployments[name]["nodeSelector"] == selector
    for spec in deployments.values():
        for volume in spec.get("volumes", []):
            if "hostPath" in volume and volume["hostPath"]["path"] != "/dev/dri":
                assert volume["hostPath"]["path"].startswith(mount + "/")
    env = {
        entry["name"]: entry.get("value")
        for entry in deployments["sabnzbd"]["containers"][0]["env"]
    }
    assert env["PUID"] == str(uid)
    assert env["PGID"] == str(gid)
    services = {
        doc["metadata"]["name"]: doc["spec"]
        for doc in docs if doc["kind"] == "Service"
    }
    assert services["jellyfin"]["type"] == "LoadBalancer"
    assert services["jellyfin"]["ports"] == [{
        "name": "http", "port": 8096, "targetPort": "http"
    }]
    assert services["sabnzbd"]["type"] == "ClusterIP"
    assert all("nodePort" not in port for port in services["sabnzbd"]["ports"])
    assert "navidrome" not in deployments and "navidrome" not in services
    assert any(doc["kind"] == "PersistentVolumeClaim" and
               doc["metadata"]["name"] == "navidrome-data" for doc in docs)
    assert services["pihole"]["type"] == "LoadBalancer"
    assert {(p["port"], p["protocol"]) for p in services["pihole"]["ports"]} == {
        (53, "TCP"), (53, "UDP")
    }
    homepage = next(doc for doc in docs if doc["kind"] == "ConfigMap")
    assert url in homepage["data"]["index.html"]


check(sys.argv[1], {"kubernetes.io/hostname": "kilo"}, "/mnt/illmatic", 1000, 100,
      'href="https://jellyfin.tail32b131.ts.net"')
check(sys.argv[2], {"homelab/storage": "media"}, '/srv/media "test"', 2000, 200,
      'href="https://media.example/?a=1&amp;b=&quot;two&quot;"')

web = list(yaml.safe_load_all(Path(sys.argv[3]).read_text()))
ingresses = {doc["metadata"]["name"]: doc for doc in web if doc["kind"] == "Ingress"}
assert set(ingresses) == {"jellyfin", "sabnzbd", "pihole"}
for name, doc in ingresses.items():
    assert doc["spec"]["ingressClassName"] == "tailscale"
    assert doc["spec"]["tls"] == [{"hosts": [name]}]
    assert "tailscale.com/funnel" not in doc["metadata"].get("annotations", {})
    backend = doc["spec"]["defaultBackend"]["service"]
    assert backend == {
        "name": "pihole-web" if name == "pihole" else name,
        "port": {"number": {"jellyfin": 8096, "sabnzbd": 8080, "pihole": 80}[name]},
    }
pihole_web = next(doc for doc in web if doc["kind"] == "Service")
assert pihole_web["metadata"]["namespace"] == "network"
assert pihole_web["spec"]["type"] == "ClusterIP"
assert pihole_web["spec"]["selector"] == {"app": "pihole"}
assert pihole_web["spec"]["ports"][0]["targetPort"] == "http"

operator = list(yaml.safe_load_all(Path(sys.argv[4]).read_text()))
assert not any(doc["kind"] == "Secret" for doc in operator)
chart = next(doc for doc in operator if doc["kind"] == "HelmChart")
assert chart["spec"]["version"] == "1.104.2"
assert chart["spec"]["targetNamespace"] == "tailscale"
values = yaml.safe_load(chart["spec"]["valuesContent"])
assert "oauth" not in values
assert values["apiServerProxyConfig"]["mode"] == "false"
assert values["proxyConfig"]["defaultTags"] == "tag:k8s"


def check_roam(path, domain, image):
    docs = {d["kind"]: d for d in yaml.safe_load_all(Path(path).read_text())}
    host = f"pi-roam.{domain}"
    assert docs["Namespace"]["metadata"]["name"] == "pi-roam"
    assert all(doc["metadata"]["namespace"] == "pi-roam" for kind, doc in docs.items()
               if kind != "Namespace")
    deployment = docs["Deployment"]["spec"]
    assert deployment["replicas"] == 1 and deployment["strategy"]["type"] == "Recreate"
    pod = deployment["template"]["spec"]
    assert pod["nodeSelector"] == {"kubernetes.io/hostname": "kilo"}
    assert not pod["automountServiceAccountToken"] and not pod.get("hostNetwork")
    assert not any("hostPath" in volume for volume in pod["volumes"])
    assert any(volume.get("persistentVolumeClaim", {}).get("claimName") ==
               docs["PersistentVolumeClaim"]["metadata"]["name"] for volume in pod["volumes"])
    prepare, = pod["initContainers"]
    container, = pod["containers"]
    for step in (prepare, container):
        assert step["image"] == image and step["imagePullPolicy"] == "Never"
        assert step["securityContext"]["readOnlyRootFilesystem"]
    home = next(v for v in container["volumeMounts"] if v["name"] == "data")
    assert home["mountPath"] == "/data/home" and home["subPath"] == "home"
    assert container["args"] == ["--host", "0.0.0.0", "--port", "8799", "--public-host", host]
    assert container["readinessProbe"]["httpGet"]["httpHeaders"] == [{"name": "Host", "value": host}]
    service = docs["Service"]["spec"]
    assert service["type"] == "ClusterIP" and service["ports"][0]["port"] == 8799
    ingress = docs["Ingress"]
    assert ingress["spec"]["ingressClassName"] == "tailscale"
    assert ingress["spec"]["tls"] == [{"hosts": ["pi-roam"]}]
    assert "tailscale.com/funnel" not in ingress["metadata"].get("annotations", {})
    assert ingress["spec"]["defaultBackend"]["service"] == {"name": "pi-roam", "port": {"number": 8799}}
    policy = docs["NetworkPolicy"]["spec"]
    assert policy["podSelector"]["matchLabels"] == service["selector"] == deployment["selector"]["matchLabels"]
    rule, = policy["ingress"]
    proxy, = rule["from"]
    assert proxy["namespaceSelector"]["matchLabels"] == {"kubernetes.io/metadata.name": "tailscale"}
    assert proxy["podSelector"]["matchLabels"]["tailscale.com/parent-resource"] == "pi-roam"
    assert rule["ports"] == [{"protocol": "TCP", "port": 8799}]
    dns, https = policy["egress"]
    assert {p["port"] for p in dns["ports"]} == {53}
    assert https["ports"] == [{"protocol": "TCP", "port": 443}]
    assert "100.64.0.0/10" in https["to"][0]["ipBlock"]["except"]


def check_roam_ssh(path, domain, hosts):
    incoming, outgoing, group, *services = yaml.safe_load_all(Path(path).read_text())
    name = "pi-roam-ssh"
    assert group["kind"] == "ProxyGroup" and group["metadata"]["name"] == name
    assert group["spec"] == {"type": "egress", "replicas": 1, "tags": ["tag:k8s"]}
    proxy = {"tailscale.com/managed": "true", "tailscale.com/parent-resource-type": "proxygroup",
             "tailscale.com/parent-resource": name}
    roam = {"app": "pi-roam"}
    for policy, namespace, selector, direction, key, peer_ns, peer in (
        (incoming, "tailscale", proxy, "Ingress", "from", "pi-roam", roam),
        (outgoing, "pi-roam", roam, "Egress", "to", "tailscale", proxy),
    ):
        assert policy["kind"] == "NetworkPolicy" and policy["metadata"]["namespace"] == namespace
        assert policy["spec"]["podSelector"] == {"matchLabels": selector}
        assert policy["spec"]["policyTypes"] == [direction]
        rule, = policy["spec"][direction.lower()]
        assert rule[key] == [{
            "namespaceSelector": {"matchLabels": {"kubernetes.io/metadata.name": peer_ns}},
            "podSelector": {"matchLabels": peer},
        }]
        assert rule["ports"] == [{"protocol": "TCP", "port": 10000, "endPort": 10999}]
    assert sorted(s["metadata"]["name"] for s in services) == sorted(hosts)
    for service in services:
        meta = service["metadata"]
        assert service["kind"] == "Service" and meta["namespace"] == "pi-roam"
        assert meta["annotations"] == {"tailscale.com/proxy-group": name,
                                       "tailscale.com/tailnet-fqdn": f'{meta["name"]}.{domain}'}
        assert service["spec"]["type"] == "ExternalName"
        assert service["spec"]["ports"] == [{"name": "ssh", "protocol": "TCP", "port": 22}]


check_roam(sys.argv[5], "tail32b131.ts.net", sys.argv[7])
check_roam(sys.argv[6], "test.ts.net", sys.argv[7])
check_roam_ssh(sys.argv[8], "tail32b131.ts.net", [
    "alpha", "bravo", "delta", "glkvm", "illmatic", "juliet",
    "kilo", "oscar", "panza", "quebec", "steamdeck", "tango",
])
check_roam_ssh(sys.argv[9], "test.ts.net", ["test-peer"])


def check_agent_seccomp(path):
    profile = json.loads(Path(path).read_text())
    assert profile["defaultAction"] == "SCMP_ACT_ERRNO"
    assert "SCMP_ARCH_X86_64" in profile["architectures"]
    rules = profile["syscalls"]
    allowed = [rule for rule in rules if rule["action"] == "SCMP_ACT_ALLOW"]
    names = {name for rule in allowed for name in rule["names"]}
    assert {"execve", "chroot", "seccomp"} <= names
    assert names.isdisjoint({"clone3", "setns", "mount", "umount2", "bpf"})
    assert any("clone3" in rule["names"] and rule["action"] == "SCMP_ACT_ERRNO"
               and rule["errnoRet"] == errno.ENOSYS for rule in rules)

    # No unfiltered clone/unshare or extra namespace combinations.
    user, pid, net = os.CLONE_NEWUSER, os.CLONE_NEWPID, os.CLONE_NEWNET
    namespaces = (user | pid | net | os.CLONE_NEWNS | os.CLONE_NEWIPC |
                  os.CLONE_NEWUTS | os.CLONE_NEWCGROUP)
    expected = {
        ("clone", "SCMP_CMP_MASKED_EQ", namespaces, 0),  # ordinary forks and threads
        ("unshare", "SCMP_CMP_EQ", user, 0),
        ("clone", "SCMP_CMP_EQ", user | signal.SIGCHLD, 0),
        ("clone", "SCMP_CMP_EQ", user | pid | net | signal.SIGCHLD, 0),
        ("clone", "SCMP_CMP_EQ", pid | signal.SIGCHLD, 0),
    }
    actual = set()
    for rule in allowed:
        for name in {"clone", "unshare"}.intersection(rule["names"]):
            arg, = rule["args"]
            assert arg["index"] == 0
            actual.add((name, arg["op"], arg["value"], arg.get("valueTwo", 0)))
    assert actual == expected


def check_agent(path, image_path):
    docs = list(yaml.safe_load_all(Path(path).read_text()))
    namespace, network, claim, runtime, deployment, access, web, ingress, vnc = docs
    assert namespace["kind"] == "Namespace" and namespace["metadata"]["name"] == "t3-agent"
    assert namespace["metadata"]["labels"]["pod-security.kubernetes.io/enforce"] == "baseline"
    assert all(d["metadata"]["namespace"] == "t3-agent" for d in docs[1:])
    assert network["kind"] == "NetworkPolicy"
    policy = network["spec"]
    assert policy["podSelector"] == {} and policy["policyTypes"] == ["Ingress", "Egress"]
    assert policy["ingress"] == []
    dns, public = policy["egress"]
    assert dns["to"] == [{
        "namespaceSelector": {"matchLabels": {"kubernetes.io/metadata.name": "kube-system"}},
        "podSelector": {"matchLabels": {"k8s-app": "kube-dns"}},
    }]
    assert dns["ports"] == [{"protocol": proto, "port": 53} for proto in ("UDP", "TCP")]
    peer, = public["to"]
    assert peer["ipBlock"]["cidr"] == "0.0.0.0/0"
    assert {"10.0.0.0/8", "100.64.0.0/10", "127.0.0.0/8", "169.254.0.0/16",
            "172.16.0.0/12", "192.168.0.0/16"} <= set(peer["ipBlock"]["except"])
    assert public["ports"] == [{"protocol": "TCP", "port": p} for p in (443, 22)]

    assert deployment["kind"] == "Deployment" and deployment["spec"]["replicas"] == 1
    assert deployment["spec"]["strategy"]["type"] == "Recreate"
    pod = deployment["spec"]["template"]["spec"]
    assert pod["nodeSelector"] == {"kubernetes.io/hostname": "kilo"}
    assert pod["hostUsers"] is False and not pod["automountServiceAccountToken"]
    assert not any(pod.get(k) for k in ("hostNetwork", "hostPID", "hostIPC", "enableServiceLinks"))
    sec = pod["securityContext"]
    assert sec["runAsNonRoot"] and sec["runAsUser"] == sec["runAsGroup"] == sec["fsGroup"] == 1000
    assert sec["seccompProfile"] == {"type": "RuntimeDefault"}
    prepare, install = pod["initContainers"]
    agent, screen = pod["containers"]
    assert [prepare["name"], install["name"], agent["name"], screen["name"]] == ["prepare-home", "install", "agent", "screen"]
    image = Path(image_path).read_text().strip()
    for c in (prepare, install, agent, screen):
        assert c["image"] == image and c["imagePullPolicy"] == "Never"
        assert not c.get("envFrom") and not any("secretKeyRef" in e.get("valueFrom", {}) for e in c.get("env", []))
        assert any(m["name"] == "vnc" for m in c["volumeMounts"]) == (c is screen)
        ctx = c["securityContext"]
        assert not ctx.get("privileged") and not ctx["capabilities"].get("add")
        assert not any(p.get("hostPort") for p in c.get("ports", []))
        assert ctx["allowPrivilegeEscalation"] == (c is agent)
        assert ctx["readOnlyRootFilesystem"] == (c is not agent)
        if c is not agent:
            assert ctx["capabilities"]["drop"] == ["ALL"]
            assert ctx.get("seccompProfile", sec["seccompProfile"]) == {"type": "RuntimeDefault"}
    assert agent["securityContext"]["seccompProfile"] == {"type": "Localhost", "localhostProfile": "t3-agent.json"}
    assert "NET_RAW" in agent["securityContext"]["capabilities"]["drop"]
    volumes = {v["name"]: v for v in pod["volumes"]}
    assert all("hostPath" not in v and "projected" not in v for v in volumes.values())
    assert {name for name, v in volumes.items() if "secret" in v} == {"vnc"}
    assert claim["kind"] == "PersistentVolumeClaim" and claim["spec"]["storageClassName"] == "local-path"
    assert claim["spec"]["accessModes"] == ["ReadWriteOnce"] and claim["spec"]["resources"]["requests"]["storage"] == "50Gi"
    assert volumes["home"]["persistentVolumeClaim"]["claimName"] == claim["metadata"]["name"] == "t3-agent-home"
    assert volumes["shm"]["emptyDir"] == {"medium": "Memory", "sizeLimit": "1Gi"}
    assert volumes["vnc"]["secret"]["secretName"] == "t3-agent-vnc"
    mounts = {m["mountPath"]: m for m in agent["volumeMounts"]}
    assert mounts["/home/agent"] == {"name": "home", "mountPath": "/home/agent", "subPath": "home"}
    assert mounts["/dev/shm"]["name"] == "shm" and "emptyDir" in volumes[mounts["/tmp"]["name"]]
    assert mounts["/tmp/.X11-unix"]["readOnly"]
    assert mounts["/home/agent"] in install["volumeMounts"]
    assert {"name": "vnc", "mountPath": "/run/vnc", "readOnly": True} in screen["volumeMounts"]
    assert {m["name"] for m in screen["volumeMounts"]} == {"runtime", "screen-tmp", "x11", "vnc"}
    assert runtime["kind"] == "ConfigMap" and volumes["runtime"]["configMap"]["name"] == runtime["metadata"]["name"]
    scripts = runtime["data"]
    data = json.dumps(scripts, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    checksum = deployment["spec"]["template"]["metadata"]["annotations"]["checksum/runtime"]
    assert checksum == hashlib.sha256(data.encode()).hexdigest()
    # Preserve the private address guard and keep startup links out of pod logs.
    serve, = (line for line in scripts["agent.sh"].splitlines() if line.startswith("exec t3 serve "))
    assert "--lan --port 3773" in serve and "--host" not in serve and "--tailscale" not in serve
    assert serve.endswith(">/dev/null 2>&1")
    assert '-listen "${POD_IP:?}"' in scripts["screen.sh"] and "-passwdfile /run/vnc/password" in scripts["screen.sh"]
    assert any(e["name"] == "POD_IP" and e["valueFrom"]["fieldRef"]["fieldPath"] == "status.podIP"
               for e in screen["env"])
    assert "T3OS_DISPLAY=:99" in scripts["desktop"]
    providers = json.loads(scripts["t3-settings.json"])["providerInstances"]
    assert providers["pi"] == {"driver": "pi", "enabled": True}
    assert providers["hermes"]["enabled"] and providers["hermes"]["driver"] == "acpRegistry"
    assert providers["hermes"]["config"] == {
        "source": "local", "commandPath": "/home/agent/.local/bin/hermes", "commandArgs": ["acp"],
    }

    labels = deployment["spec"]["template"]["metadata"]["labels"]
    assert access["kind"] == "NetworkPolicy" and access["spec"]["policyTypes"] == ["Ingress"]
    assert access["spec"]["podSelector"] == {"matchLabels": labels}
    http_rule, vnc_rule = access["spec"]["ingress"]
    for rule, service, container, parent, name, target, port in (
        (http_rule, web, agent, "ingress", "t3-agent", "http", 3773),
        (vnc_rule, vnc, screen, "svc", "t3-agent-vnc", "vnc", 5999),
    ):
        assert rule["from"] == [{
            "namespaceSelector": {"matchLabels": {"kubernetes.io/metadata.name": "tailscale"}},
            "podSelector": {"matchLabels": {
                "tailscale.com/managed": "true", "tailscale.com/parent-resource-ns": "t3-agent",
                "tailscale.com/parent-resource-type": parent, "tailscale.com/parent-resource": name,
            }},
        }]
        assert rule["ports"] == [{"protocol": "TCP", "port": port}]
        assert service["kind"] == "Service" and service["metadata"]["name"] == name
        assert service["spec"]["selector"] == labels and not service["spec"].get("externalIPs")
        assert service["spec"]["ports"] == [{"name": target, "protocol": "TCP", "port": port, "targetPort": target}]
        assert container["ports"] == [{"name": target, "containerPort": port, "protocol": "TCP"}]
    assert web["spec"]["type"] == "ClusterIP" and not web["metadata"].get("annotations")
    assert ingress["kind"] == "Ingress" and ingress["metadata"]["name"] == "t3-agent"
    assert "tailscale.com/funnel" not in ingress["metadata"].get("annotations", {})
    assert ingress["spec"] == {
        "ingressClassName": "tailscale", "tls": [{"hosts": ["t3-agent"]}],
        "defaultBackend": {"service": {"name": "t3-agent", "port": {"number": 3773}}},
    }
    assert vnc["spec"]["type"] == "LoadBalancer" and vnc["spec"]["loadBalancerClass"] == "tailscale"
    assert vnc["spec"]["allocateLoadBalancerNodePorts"] is False
    assert vnc["metadata"]["annotations"] == {"tailscale.com/hostname": "t3-agent-vnc"}


check_agent_seccomp(sys.argv[10])
check_agent(sys.argv[11], sys.argv[12])
