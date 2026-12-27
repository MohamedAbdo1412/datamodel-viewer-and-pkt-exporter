"""Automated validation for the Agentic Packet Tracer Cisco demo datamodel.

Reads the five JSON files in DataModel/ and verifies hardware models, interface
names, physical links, VLANs, IP/subnet/gateway assignments, routing intent,
CLI/endpoint configuration associations, and layout references.

Usage:  python validate.py
"""

import json
import os
import re
import sys

BASE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "DataModel")


def load(name):
    path = os.path.join(BASE, name)
    with open(path, "r", encoding="utf-8-sig") as fh:
        return json.load(fh)


EXPECTED_DEVICES = {
    "device-r1": {
        "name": "R1", "vendor": "Cisco", "hardwareModel": "2911",
        "packetTracerModel": "2911", "type": "router", "role": "edge-router",
        "valid_interfaces": {"GigabitEthernet0/0", "GigabitEthernet0/1", "GigabitEthernet0/2"},
    },
    "device-core-sw1": {
        "name": "CORE-SW1", "vendor": "Cisco", "hardwareModel": "Catalyst 3560-24PS",
        "packetTracerModel": "3560-24PS", "type": "multilayer-switch",
        "role": "core-distribution",
        "valid_interfaces": (
            {"GigabitEthernet0/1", "GigabitEthernet0/2"}
            | {f"FastEthernet0/{i}" for i in range(1, 25)}
            | {"Vlan10", "Vlan20"}
        ),
    },
    "device-access-sw1": {
        "name": "ACCESS-SW1", "vendor": "Cisco", "hardwareModel": "Catalyst 2960-24TT",
        "packetTracerModel": "2960-24TT", "type": "layer2-switch", "role": "access",
        "valid_interfaces": (
            {"GigabitEthernet0/1", "GigabitEthernet0/2"}
            | {f"FastEthernet0/{i}" for i in range(1, 25)}
        ),
    },
    "device-pc1": {
        "name": "PC1", "vendor": "Generic", "hardwareModel": "PC-PT",
        "packetTracerModel": "PC-PT", "type": "pc", "role": "end-device",
        "valid_interfaces": {"FastEthernet0"},
    },
    "device-server1": {
        "name": "SERVER1", "vendor": "Generic", "hardwareModel": "Server-PT",
        "packetTracerModel": "Server-PT", "type": "server", "role": "server",
        "valid_interfaces": {"FastEthernet0"},
    },
}

EXPECTED_LINKS = {
    "LINK-001": ("device-r1", "GigabitEthernet0/0", "device-core-sw1", "GigabitEthernet0/1", "Copper Straight-Through"),
    "LINK-002": ("device-core-sw1", "GigabitEthernet0/2", "device-access-sw1", "GigabitEthernet0/1", "Copper Cross-Over"),
    "LINK-003": ("device-access-sw1", "FastEthernet0/1", "device-pc1", "FastEthernet0", "Copper Straight-Through"),
    "LINK-004": ("device-core-sw1", "FastEthernet0/1", "device-server1", "FastEthernet0", "Copper Straight-Through"),
}

EXPECTED_IFACE_IP = {
    ("device-r1", "GigabitEthernet0/0"): ("10.0.0.1", "255.255.255.252", 30, "net-transit"),
    ("device-core-sw1", "GigabitEthernet0/1"): ("10.0.0.2", "255.255.255.252", 30, "net-transit"),
    ("device-core-sw1", "Vlan10"): ("192.168.10.1", "255.255.255.0", 24, "net-users"),
    ("device-core-sw1", "Vlan20"): ("192.168.20.1", "255.255.255.0", 24, "net-servers"),
}

EXPECTED_ENDPOINTS = {
    "device-pc1": ("192.168.10.10", "255.255.255.0", "192.168.10.1", "FastEthernet0"),
    "device-server1": ("192.168.20.10", "255.255.255.0", "192.168.20.1", "FastEthernet0"),
}

BANNED_INTERFACE_NAMES = {"eth0", "eth1", "port1", "GigabitEthernet1/0/1"}


class Validator:
    def __init__(self):
        self.errors = []
        self.checks = 0

    def check(self, cond, msg):
        self.checks += 1
        if not cond:
            self.errors.append(msg)


def main():
    v = Validator()
    meta = load("project-metadata.json")
    topo = load("topology.json")
    layout = load("layout.json")
    cli = load("cli.json")
    artifacts = load("artifacts.json")

    # Project metadata
    v.check(meta["project"]["name"] == "Cisco Enterprise Network Demo", "project name mismatch")
    v.check(meta["project"]["id"] == topo["projectId"] == layout["projectId"] == cli["projectId"] == artifacts["projectId"],
            "projectId mismatch across datamodel files")
    v.check(meta.get("schemaVersion") == topo.get("schemaVersion") == layout.get("schemaVersion") == cli.get("schemaVersion") == artifacts.get("schemaVersion"),
            "schemaVersion mismatch across datamodel files")
    for f in ("topology", "layout", "cli", "artifacts"):
        v.check(meta["files"][f] == f + ".json", f"metadata.files.{f} mismatch")

    t = topo["topology"]
    devices = {d["id"]: d for d in t["devices"]}
    v.check(set(devices) == set(EXPECTED_DEVICES), "device IDs do not match expected set")

    iface_index = {}
    all_iface_ids = []
    for dev_id, exp in EXPECTED_DEVICES.items():
        d = devices.get(dev_id)
        if not d:
            continue
        v.check(d["name"] == exp["name"], f"{dev_id}: name mismatch")
        v.check(d["vendor"] == exp["vendor"], f"{dev_id}: vendor mismatch")
        v.check(d["hardwareModel"] == exp["hardwareModel"], f"{dev_id}: hardwareModel mismatch")
        v.check(d["packetTracerModel"] == exp["packetTracerModel"], f"{dev_id}: packetTracerModel mismatch")
        v.check(d["type"] == exp["type"], f"{dev_id}: device type mismatch")
        v.check(d["role"] == exp["role"], f"{dev_id}: role mismatch")
        for iface in d.get("interfaces", []):
            all_iface_ids.append(iface["id"])
            v.check(iface["id"] not in iface_index, f"duplicate interface id {iface['id']}")
            iface_index[iface["id"]] = (dev_id, iface)
            name = iface["name"]
            v.check(name not in BANNED_INTERFACE_NAMES, f"{dev_id}: invented interface name {name}")
            v.check(name in exp["valid_interfaces"], f"{dev_id}: invalid interface {name} for {exp['hardwareModel']}")
            v.check(iface.get("adminUp") is True, f"{dev_id}/{name}: adminUp should be true")

    # Per-interface IP / subnet / VLAN / mode checks
    for (dev_id, if_name), (ip, mask, plen, subnet) in EXPECTED_IFACE_IP.items():
        iface = next((i for i in devices[dev_id]["interfaces"] if i["name"] == if_name), None)
        v.check(iface is not None, f"{dev_id}/{if_name}: missing interface")
        if iface:
            ipv4 = iface.get("addressing", {}).get("ipv4", {})
            v.check(ipv4.get("address") == ip, f"{dev_id}/{if_name}: wrong IP")
            v.check(ipv4.get("subnetMask") == mask, f"{dev_id}/{if_name}: wrong subnet mask")
            v.check(ipv4.get("prefixLength") == plen, f"{dev_id}/{if_name}: wrong prefixLength")
            v.check(ipv4.get("subnetId") == subnet, f"{dev_id}/{if_name}: wrong subnetId")

    def find_iface(dev_id, name):
        return next((i for i in devices[dev_id]["interfaces"] if i["name"] == name), None)

    core = devices["device-core-sw1"]
    access = devices["device-access-sw1"]

    # CORE layer 3 routing
    v.check(core["routing"]["enabled"] is True, "CORE-SW1: ip routing not enabled")
    v.check(core["routing"]["mode"] == "inter-vlan-svi", "CORE-SW1: routing mode mismatch")
    core_routes = core["routing"]["staticRoutes"]
    v.check(len(core_routes) == 1 and core_routes[0]["destination"] == "0.0.0.0"
            and core_routes[0]["nextHop"] == "10.0.0.1", "CORE-SW1: wrong default static route")

    # R1 static routes
    r1_routes = devices["device-r1"]["routing"]["staticRoutes"]
    route_map = {(r["destination"], r["subnetMask"], r["nextHop"]) for r in r1_routes}
    v.check(("192.168.10.0", "255.255.255.0", "10.0.0.2") in route_map, "R1 missing return route to VLAN 10")
    v.check(("192.168.20.0", "255.255.255.0", "10.0.0.2") in route_map, "R1 missing return route to VLAN 20")
    v.check(t["routingIntent"]["interVlanRouting"]["performedByDeviceId"] == "device-core-sw1"
            and t["routingIntent"]["interVlanRouting"]["method"] == "svi", "routingIntent inter-VLAN mismatch")
    v.check(len(t["routingIntent"]["staticRoutes"]) == 2, "routingIntent staticRoutes mismatch")

    # Switching / VLAN checks
    vlans = {vln["id"]: vln for vln in t["vlans"]}
    v.check({(x["vlanId"], x["name"]) for x in vlans.values()} == {(10, "USERS"), (20, "SERVERS")},
            "VLAN definitions mismatch")

    core_trunk = find_iface("device-core-sw1", "GigabitEthernet0/2")
    access_trunk = find_iface("device-access-sw1", "GigabitEthernet0/1")
    for label, iface in (("CORE-SW1 Gi0/2", core_trunk), ("ACCESS-SW1 Gi0/1", access_trunk)):
        v.check(iface["mode"] == "trunk", f"{label}: mode must be trunk")
        v.check(iface["vlan"]["mode"] == "trunk", f"{label}: vlan.mode must be trunk")
        v.check(set(iface["vlan"]["allowedVlanIds"]) == {"vlan-10", "vlan-20"}, f"{label}: wrong allowed VLANs")
        v.check(iface["vlan"].get("encapsulation") == "dot1q", f"{label}: missing 802.1Q encapsulation")

    core_uplink = find_iface("device-core-sw1", "GigabitEthernet0/1")
    v.check(core_uplink["mode"] == "routed" and core_uplink["switchport"]["enabled"] is False,
            "CORE-SW1 Gi0/1 must be a routed port (no switchport)")

    access_pc = find_iface("device-access-sw1", "FastEthernet0/1")
    core_srv = find_iface("device-core-sw1", "FastEthernet0/1")
    v.check(access_pc["mode"] == "access" and access_pc["vlan"]["accessVlanId"] == "vlan-10"
            and access_pc["spanningTree"]["portfast"] is True, "ACCESS-SW1 Fa0/1 wrong access VLAN/portfast")
    v.check(core_srv["mode"] == "access" and core_srv["vlan"]["accessVlanId"] == "vlan-20"
            and core_srv["spanningTree"]["portfast"] is True, "CORE-SW1 Fa0/1 wrong access VLAN/portfast")

    for if_name, vlan_id in (("Vlan10", "vlan-10"), ("Vlan20", "vlan-20")):
        svi = find_iface("device-core-sw1", if_name)
        v.check(svi["kind"] == "svi" and svi["vlanId"] == vlan_id and svi["gatewayRole"]["isDefaultGateway"] is True,
                f"CORE-SW1 {if_name}: wrong SVI definition")
    v.check(find_iface("device-core-sw1", "Vlan10")["addressing"]["ipv4"]["address"] == "192.168.10.1",
            "VLAN 10 gateway mismatch")
    v.check(find_iface("device-core-sw1", "Vlan20")["addressing"]["ipv4"]["address"] == "192.168.20.1",
            "VLAN 20 gateway mismatch")

    # Endpoint configs in topology.json and cli.json
    cli_endpoints = {e["deviceId"]: e for e in cli.get("endpointConfigs", [])}
    for dev_id, (ip, mask, gw, if_name) in EXPECTED_ENDPOINTS.items():
        d = devices[dev_id]
        ep = d["endpointConfig"]
        v.check(ep["interface"] == if_name, f"{dev_id}: endpoint interface mismatch")
        addr = ep["addressing"]
        v.check(addr["mode"] == "static" and addr["ipAddress"] == ip and addr["subnetMask"] == mask
                and addr["defaultGateway"] == gw, f"{dev_id}: endpointConfig wrong")
        i = find_iface(dev_id, if_name)
        v.check(i["addressing"]["ipv4"]["address"] == ip
                and i["addressing"]["ipv4"]["defaultGateway"] == gw, f"{dev_id}: interface addressing wrong")
        cep = cli_endpoints.get(dev_id)
        v.check(cep is not None, f"{dev_id}: missing endpointConfig in cli.json")
        if cep:
            dc = cep["desktopConfig"]
            v.check(dc["ipAddress"] == ip and dc["defaultGateway"] == gw and dc["subnetMask"] == mask,
                    f"{dev_id}: cli.json desktop config mismatch")
            cmds = [c["command"] for c in cep["commandPrompt"]]
            v.check("ipconfig" in cmds, f"{dev_id}: missing ipconfig diagnostic command")
            if dev_id == "device-pc1":
                v.check("ping 192.168.20.10" in cmds and "tracert 192.168.20.10" in cmds,
                        "PC1: missing ping/tracert to SERVER1")
            v.check(cep["platform"] == "packet-tracer-endpoint", f"{dev_id}: endpoint platform mismatch")

    # Physical connections
    links = {c["id"]: c for c in t["connections"]}
    v.check(set(links) == set(EXPECTED_LINKS), "connection IDs do not match expected four links")
    link_usage = {}
    for conn_id, (a_dev, a_if, b_dev, b_if, cable) in EXPECTED_LINKS.items():
        c = links.get(conn_id)
        if not c:
            continue
        v.check(c["medium"] == "Ethernet", f"{conn_id}: medium must be Ethernet")
        v.check(c["cableType"] == cable, f"{conn_id}: wrong cable type")
        eps = c["endpoints"]
        v.check(len(eps) == 2, f"{conn_id}: expected exactly two endpoints")
        if len(eps) != 2:
            continue
        ep_a, ep_b = eps
        v.check((ep_a["deviceId"], ep_a["interfaceId"]) == (a_dev, iface_index.get(ep_a["interfaceId"], (None,))[1].get("name") if ep_a["interfaceId"] in iface_index else None)
                or ep_a["deviceId"] == a_dev and iface_index[ep_a["interfaceId"]][1]["name"] == a_if,
                f"{conn_id}: endpoint A mismatch")
        v.check(ep_b["deviceId"] == b_dev and iface_index.get(ep_b["interfaceId"], (None, {}))[1].get("name") == b_if,
                f"{conn_id}: endpoint B mismatch")
        for ep in eps:
            v.check(ep["deviceId"] in devices, f"{conn_id}: unresolved deviceId {ep['deviceId']}")
            v.check(ep["interfaceId"] in iface_index, f"{conn_id}: unresolved interfaceId {ep['interfaceId']}")
            dev_of_if, if_obj = iface_index.get(ep["interfaceId"], (None, {}))
            v.check(dev_of_if == ep["deviceId"], f"{conn_id}: interface {ep['interfaceId']} belongs to different device")
            link_usage.setdefault(ep["interfaceId"], []).append(conn_id)
            v.check(if_obj.get("connectedTo", {}).get("connectionId") == conn_id,
                    f"{conn_id}: interface {ep['interfaceId']} connectedTo mismatch")

    for iid, used in link_usage.items():
        v.check(len(used) == 1, f"interface {iid} connected to multiple links: {used}")
    for dev in devices.values():
        for i in dev["interfaces"]:
            cid = i.get("connectedTo", {}).get("connectionId")
            if cid:
                v.check(cid in links and i["id"] in link_usage,
                        f"{dev['id']}/{i['name']}: references unknown link {cid}")

    # Networks
    nets = {n["id"]: n for n in t["networks"]}
    v.check(nets["net-users"]["subnet"]["cidr"] == "192.168.10.0/24"
            and nets["net-users"]["gatewayDeviceId"] == "device-core-sw1"
            and nets["net-users"]["gatewayInterfaceId"] == "if-core-vlan10", "net-users mismatch")
    v.check(nets["net-servers"]["subnet"]["cidr"] == "192.168.20.0/24"
            and nets["net-servers"]["gatewayDeviceId"] == "device-core-sw1"
            and nets["net-servers"]["gatewayInterfaceId"] == "if-core-vlan20", "net-servers mismatch")
    v.check(nets["net-transit"]["subnet"]["cidr"] == "10.0.0.0/30", "net-transit mismatch")

    # CLI configs match devices and fullConfig matches sections
    configs = {c["deviceId"]: c for c in cli.get("configs", [])}
    v.check(set(configs) == {"device-r1", "device-core-sw1", "device-access-sw1"},
            "CLI configs must exist for exactly R1, CORE-SW1, ACCESS-SW1")
    for dev_id, c in configs.items():
        d = devices[dev_id]
        v.check(c["deviceName"] == d["name"], f"{dev_id}: cli deviceName mismatch")
        v.check(c["vendor"] == d["vendor"], f"{dev_id}: cli vendor mismatch")
        v.check(c["hardwareModel"] == d["hardwareModel"], f"{dev_id}: cli hardwareModel mismatch")
        v.check(c["packetTracerModel"] == d["packetTracerModel"], f"{dev_id}: cli packetTracerModel mismatch")
        v.check(c["platform"] == "cisco-ios", f"{dev_id}: cli platform mismatch")
        v.check(c["status"] == "generated", f"{dev_id}: cli status mismatch")
        v.check(bool(c.get("fullConfig", "").strip()), f"{dev_id}: cli fullConfig empty")
        # All non-empty command lines from sections must appear in fullConfig
        sec_cmds = [cmd for s in c["sections"] for cmd in s["commands"] if cmd.strip()]
        full_lines = [l.rstrip() for l in c["fullConfig"].splitlines()]
        v.check(all(cmd.rstrip() in full_lines for cmd in sec_cmds),
                f"{dev_id}: section commands do not match fullConfig")
        ver = [x["command"] for x in c["verificationCommands"]]
        v.check("show running-config" in ver, f"{dev_id}: missing verification command show running-config")
        if d["type"] in ("router", "multilayer-switch"):
            for req in ("show ip interface brief", "show ip route"):
                v.check(req in ver, f"{dev_id}: missing verification command {req}")
        if d["type"] in ("multilayer-switch", "layer2-switch"):
            for req in ("show vlan brief", "show interfaces trunk", "show interfaces status"):
                v.check(req in ver, f"{dev_id}: missing switch verification command {req}")

    v.check("ip routing" in configs["device-core-sw1"]["fullConfig"], "CORE-SW1 CLI missing ip routing")
    v.check("no switchport" in configs["device-core-sw1"]["fullConfig"], "CORE-SW1 CLI Gi0/1 missing no switchport")
    v.check("switchport trunk encapsulation dot1q" not in configs["device-access-sw1"]["fullConfig"],
            "ACCESS-SW1 CLI must not include unsupported trunk encapsulation command")
    v.check("switchport trunk allowed vlan 10,20" in configs["device-access-sw1"]["fullConfig"]
            and "switchport trunk allowed vlan 10,20" in configs["device-core-sw1"]["fullConfig"],
            "Trunk allowed VLAN CLI missing")
    v.check("ip route 192.168.10.0 255.255.255.0 10.0.0.2" in configs["device-r1"]["fullConfig"]
            and "ip route 192.168.20.0 255.255.255.0 10.0.0.2" in configs["device-r1"]["fullConfig"],
            "R1 CLI missing return static routes")
    v.check("ip route 0.0.0.0 0.0.0.0 10.0.0.1" in configs["device-core-sw1"]["fullConfig"],
            "CORE-SW1 CLI missing default route")

    # Layout references
    layout_devs = {n["deviceId"]: n for n in layout["nodes"]}
    v.check(set(layout_devs) == set(devices), "layout node IDs do not match devices")
    for dev_id, n in layout_devs.items():
        v.check("x" in n["position"] and "y" in n["position"], f"layout {dev_id}: missing position")
        v.check(n["label"] == devices[dev_id]["name"], f"layout {dev_id}: label mismatch")
        expected_model = devices[dev_id]["hardwareModel"]
        allowed_labels = {expected_model, f"{devices[dev_id]['vendor']} {expected_model}"}
        v.check(n["modelLabel"] in allowed_labels, f"layout {dev_id}: modelLabel mismatch")
    v.check(layout["topologyRef"]["file"] == "topology.json" and layout["topologyRef"]["revision"] == topo["revision"],
            "layout topologyRef mismatch")

    # Artifacts reference no duplicated config strings
    art_str = json.dumps(artifacts)
    for c in configs.values():
        v.check(c["fullConfig"] not in art_str, f"artifacts.json duplicates full config for {c['deviceId']}")
    v.check(any(a["type"] == "validation-report" for a in artifacts["artifacts"]), "missing validation report artifact")

    print(f"Validation checks: {v.checks}")
    if v.errors:
        print(f"FAILED ({len(v.errors)} errors):")
        for e in v.errors:
            print("  -", e)
        return 1
    print("PASS: all datamodel validation checks succeeded.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
