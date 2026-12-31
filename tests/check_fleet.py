"""Validate both default and overridden generated Kubernetes manifests."""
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
