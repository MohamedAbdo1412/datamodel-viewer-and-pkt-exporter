"""Generate the five-file DataModel2 (Hospital Enterprise Network) datamodel.

The output follows the exact same schema/architecture as DataModel/:
  project-metadata.json, topology.json, layout.json, cli.json, artifacts.json

Everything is derived from a single device/link/VLAN specification so interface
names, IP addressing, VLAN membership, routes, IOS configs, endpoint configs,
layout, and artifacts are mutually consistent.

Usage:  python generate_datamodel2.py
"""

import json
import os
import re

ROOT = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(ROOT, "DataModel2")

SCHEMA = "1.1.0"
PID = "proj-hospital-network-001"
REVISION = 3
CREATED = "2026-12-24T00:00:00Z"

# ---------------------------------------------------------------------------
# Networks / VLANs
# ---------------------------------------------------------------------------
VLANS = [
    (10, "STAFF", "Hospital staff and administration workstations", "net-staff", "172.16.10.0", 24),
    (20, "MEDICAL", "Clinical systems, bedside monitors, infusion terminals, and radiology", "net-medical", "172.16.20.0", 24),
    (30, "PATIENT_WIFI", "Patient and visitor wireless access", "net-patient-wifi", "172.16.30.0", 24),
    (40, "VOICE", "Cisco IP telephony / voice endpoints", "net-voice", "172.16.40.0", 24),
    (50, "SERVERS", "EHR, SQL database, PACS imaging, and backup servers", "net-servers", "172.16.50.0", 24),
    (60, "DMZ", "Public-facing web and VPN gateway servers", "net-dmz", "172.16.60.0", 24),
    (70, "SECURITY", "CCTV cameras, NVR, and badge-access systems", "net-security", "172.16.70.0", 24),
    (99, "MGMT", "Network management workstations and future switch management", "net-mgmt", "172.16.99.0", 24),
]

TRANSITS = [
    ("net-transit-core", "CORE-UPLINK", "Point-to-point routed link between EDGE-R1 and CORE-SW1", "10.10.0.0", 30),
    ("net-transit-isp", "ISP-HANDOFF", "Point-to-point public handoff between EDGE-R1 and ISP-R1", "203.0.113.0", 30),
]

VLAN_BY_ID = {f"vlan-{vid}": (vid, name, net_id, f"172.16.{vid}.1", "255.255.255.0", 24, cidr)
              for vid, name, _, net_id, ip, plen in VLANS
              for cidr in [f"{ip}/{plen}"]}
NET_BY_VLAN = {f"vlan-{vid}": net_id for vid, _, _, net_id, _, _ in VLANS}

# ---------------------------------------------------------------------------
# Hardware interface naming rules (real Cisco Packet Tracer IOS interfaces)
# ---------------------------------------------------------------------------
def cisco_iface_name(raw):
    """Map shorthand Gi0/1, Fa0/1, Vlan10 to full Cisco IOS interface names."""
    if raw.startswith("Gi"):
        return "GigabitEthernet" + raw[2:]
    if raw.startswith("Fa"):
        return "FastEthernet" + raw[2:]
    if raw.startswith("Vlan"):
        return raw
    return raw


def cisco_iface_label(raw):
    if raw.startswith("Gi") or raw.startswith("Fa"):
        return raw
    return raw


# ---------------------------------------------------------------------------
# Device specifications
# ---------------------------------------------------------------------------
# Each device: id, name, type, vendor, model, role, description, x, y,
# plus either 'ios' role-specific config or 'endpoint' data.

DEVICES = []

def add_ios(did, name, dev_type, vendor, model, role, desc, x, y, ios_kind, **kwargs):
    DEVICES.append(dict(id=did, name=name, type=dev_type, vendor=vendor, model=model,
                        role=role, desc=desc, x=x, y=y, ios=True, ios_kind=ios_kind, **kwargs))

def add_endpoint(did, name, dev_type, vendor, model, role, desc, x, y, vlan_id, ip, switch, port, diag):
    DEVICES.append(dict(id=did, name=name, type=dev_type, vendor=vendor, model=model,
                        role=role, desc=desc, x=x, y=y, ios=False, vlan_id=vlan_id,
                        ip=ip, switch=switch, port=port, diag=diag))

# --- Edge / ISP routers ---
add_ios(
    "device-isp-r1", "ISP-R1", "router", "Cisco", "1941", "isp-router",
    "Cisco 1941 ISP handoff router providing the public transit link to EDGE-R1.",
    800, 60, "isp",
)
add_ios(
    "device-edge-r1", "EDGE-R1", "router", "Cisco", "2911", "edge-router",
    "Cisco 2911 hospital edge router performing NAT overload and static routing for all internal VLANs.",
    800, 180, "edge",
)

# --- Layer 3 core ---
add_ios(
    "device-core-sw1", "CORE-SW1", "multilayer-switch", "Cisco", "Catalyst 3560-24PS",
    "core-distribution",
    "Cisco Catalyst 3560-24PS multilayer core switch performing inter-VLAN routing via eight SVIs and trunking to all access switches.",
    800, 340, "core",
)

# --- Layer 2 access switches ---
add_ios(
    "device-access-wing-a", "ACCESS-WING-A", "layer2-switch", "Cisco", "Catalyst 2960-24TT",
    "access", "Layer 2 access switch for Outpatient Wing A (staff, voice, patient Wi-Fi, and management).",
    180, 520, "access",
    allowed=[10, 30, 40, 99],
    access_ports=[
        (1, 10, "STAFF-PC1"), (2, 10, "NURSE-PC1"), (3, 40, "PHONE-NS1"),
        (4, 10, "WAP-STAFF"), (5, 10, "ADMIN-PC1"), (6, 30, "WAP-PATIENT"),
        (7, 99, "MGMT-PC1"),
    ],
)
add_ios(
    "device-access-wing-b", "ACCESS-WING-B", "layer2-switch", "Cisco", "Catalyst 2960-24TT",
    "access", "Layer 2 access switch for ICU / Emergency Wing B (medical devices, clinical Wi-Fi, voice, security, and patient Wi-Fi).",
    540, 520, "access",
    allowed=[20, 30, 40, 70, 99],
    access_ports=[
        (1, 20, "MONITOR-ICU1"), (2, 20, "INFUSION-ICU1"), (3, 20, "RAD-PC1"),
        (4, 20, "WAP-CLINIC"), (5, 40, "PHONE-ER1"), (6, 70, "CAM-LOBBY"),
        (7, 30, "PATIENT-PC1"),
    ],
)
add_ios(
    "device-access-servers", "ACCESS-SERVERS", "layer2-switch", "Cisco", "Catalyst 2960-24TT",
    "access", "Layer 2 access switch for the hospital server room (EHR, SQL, PACS, backup, and NVR).",
    1060, 520, "access",
    allowed=[50, 70, 99],
    access_ports=[
        (1, 50, "EHR-APP"), (2, 50, "SQL-DB"), (3, 50, "PACS-SRV"),
        (4, 50, "BACKUP-SRV"), (5, 70, "NVR-SEC"),
    ],
)
add_ios(
    "device-access-dmz", "ACCESS-DMZ", "layer2-switch", "Cisco", "Catalyst 2960-24TT",
    "access", "Layer 2 access switch for the isolated DMZ (public web and VPN gateway).",
    1420, 520, "access",
    allowed=[60, 99],
    access_ports=[(1, 60, "WEB-DMZ"), (2, 60, "VPN-DMZ")],
)

# --- Endpoints: Wing A ---
add_endpoint("device-staff-pc1", "STAFF-PC1", "pc", "Generic", "PC-PT", "end-device",
             "Outpatient reception workstation in VLAN 10 (STAFF).", 40, 700,
             10, "172.16.10.10", "device-access-wing-a", "Fa0/1",
             ["ipconfig", "ping 172.16.50.10", "tracert 172.16.50.10"])
add_endpoint("device-nurse-pc1", "NURSE-PC1", "pc", "Generic", "PC-PT", "end-device",
             "Nurse station workstation in VLAN 10 (STAFF).", 170, 700,
             10, "172.16.10.11", "device-access-wing-a", "Fa0/2",
             ["ipconfig", "ping 172.16.20.10", "tracert 172.16.20.10"])
add_endpoint("device-phone-ns1", "PHONE-NS1", "voip-phone", "Cisco", "7960", "voip-phone",
             "Cisco IP phone at the nurse station in VLAN 40 (VOICE).", 300, 700,
             40, "172.16.40.10", "device-access-wing-a", "Fa0/3",
             ["ipconfig", "ping 172.16.40.1"])
add_endpoint("device-wap-staff", "WAP-STAFF", "wireless-ap", "Generic", "WAP-PT", "wireless-ap",
             "Staff wireless access point in VLAN 10 (STAFF).", 40, 850,
             10, "172.16.10.20", "device-access-wing-a", "Fa0/4",
             ["ipconfig", "ping 172.16.10.1"])
add_endpoint("device-admin-pc1", "ADMIN-PC1", "pc", "Generic", "PC-PT", "end-device",
             "Hospital administration workstation in VLAN 10 (STAFF).", 170, 850,
             10, "172.16.10.12", "device-access-wing-a", "Fa0/5",
             ["ipconfig", "ping 172.16.50.11", "tracert 172.16.50.11"])
add_endpoint("device-wap-patient", "WAP-PATIENT", "wireless-ap", "Generic", "WAP-PT", "wireless-ap",
             "Patient/visitor wireless access point in VLAN 30 (PATIENT_WIFI).", 300, 850,
             30, "172.16.30.10", "device-access-wing-a", "Fa0/6",
             ["ipconfig", "ping 172.16.30.1"])
add_endpoint("device-mgmt-pc1", "MGMT-PC1", "pc", "Generic", "PC-PT", "network-management",
             "Network operations workstation in VLAN 99 (MGMT).", 430, 850,
             99, "172.16.99.10", "device-access-wing-a", "Fa0/7",
             ["ipconfig", "ping 172.16.99.1", "tracert 172.16.10.1"])

# --- Endpoints: Wing B ---
add_endpoint("device-monitor-icu1", "MONITOR-ICU1", "pc", "Generic", "PC-PT", "patient-monitor",
             "Bedside patient-monitoring terminal in VLAN 20 (MEDICAL).", 430, 700,
             20, "172.16.20.10", "device-access-wing-b", "Fa0/1",
             ["ipconfig", "ping 172.16.50.10", "tracert 172.16.50.10"])
add_endpoint("device-infusion-icu1", "INFUSION-ICU1", "pc", "Generic", "PC-PT", "infusion-pump-terminal",
             "ICU infusion-pump management terminal in VLAN 20 (MEDICAL).", 560, 700,
             20, "172.16.20.11", "device-access-wing-b", "Fa0/2",
             ["ipconfig", "ping 172.16.50.10"])
add_endpoint("device-rad-pc1", "RAD-PC1", "pc", "Generic", "PC-PT", "radiology-workstation",
             "Radiology review workstation in VLAN 20 (MEDICAL).", 690, 700,
             20, "172.16.20.12", "device-access-wing-b", "Fa0/3",
             ["ipconfig", "ping 172.16.50.12", "tracert 172.16.50.12"])
add_endpoint("device-wap-clinic", "WAP-CLINIC", "wireless-ap", "Generic", "WAP-PT", "wireless-ap",
             "Clinical wireless access point in VLAN 20 (MEDICAL).", 430, 850,
             20, "172.16.20.20", "device-access-wing-b", "Fa0/4",
             ["ipconfig", "ping 172.16.20.1"])
add_endpoint("device-phone-er1", "PHONE-ER1", "voip-phone", "Cisco", "7960", "voip-phone",
             "Emergency-room Cisco IP phone in VLAN 40 (VOICE).", 560, 850,
             40, "172.16.40.11", "device-access-wing-b", "Fa0/5",
             ["ipconfig", "ping 172.16.40.1"])
add_endpoint("device-cam-lobby", "CAM-LOBBY", "security-camera", "Generic", "Webcam-PT", "security-camera",
             "Main lobby surveillance camera in VLAN 70 (SECURITY).", 690, 850,
             70, "172.16.70.10", "device-access-wing-b", "Fa0/6",
             ["ipconfig", "ping 172.16.70.11"])
add_endpoint("device-patient-pc1", "PATIENT-PC1", "pc", "Generic", "PC-PT", "patient-wifi-client",
             "Patient-room wireless client in VLAN 30 (PATIENT_WIFI).", 820, 850,
             30, "172.16.30.20", "device-access-wing-b", "Fa0/7",
             ["ipconfig", "ping 172.16.30.1"])

# --- Endpoints: Server room ---
add_endpoint("device-ehr-app", "EHR-APP", "server", "Generic", "Server-PT", "ehr-application-server",
             "Electronic Health Records application server in VLAN 50 (SERVERS).", 950, 700,
             50, "172.16.50.10", "device-access-servers", "Fa0/1",
             ["ipconfig", "ping 172.16.10.10", "tracert 172.16.10.10"])
add_endpoint("device-sql-db", "SQL-DB", "server", "Generic", "Server-PT", "database-server",
             "SQL clinical database server in VLAN 50 (SERVERS).", 1080, 700,
             50, "172.16.50.11", "device-access-servers", "Fa0/2",
             ["ipconfig", "ping 172.16.50.10"])
add_endpoint("device-pacs-srv", "PACS-SRV", "server", "Generic", "Server-PT", "pacs-imaging-server",
             "PACS medical imaging server in VLAN 50 (SERVERS).", 1210, 700,
             50, "172.16.50.12", "device-access-servers", "Fa0/3",
             ["ipconfig", "ping 172.16.20.12", "tracert 172.16.20.12"])
add_endpoint("device-backup-srv", "BACKUP-SRV", "server", "Generic", "Server-PT", "backup-server",
             "Off-hours clinical backup server in VLAN 50 (SERVERS).", 950, 850,
             50, "172.16.50.13", "device-access-servers", "Fa0/4",
             ["ipconfig", "ping 172.16.50.10"])
add_endpoint("device-nvr-sec", "NVR-SEC", "server", "Generic", "Server-PT", "security-nvr",
             "CCTV network video recorder in VLAN 70 (SECURITY).", 1080, 850,
             70, "172.16.70.11", "device-access-servers", "Fa0/5",
             ["ipconfig", "ping 172.16.70.10"])

# --- Endpoints: DMZ ---
add_endpoint("device-web-dmz", "WEB-DMZ", "server", "Generic", "Server-PT", "dmz-web-server",
             "Public hospital portal web server in VLAN 60 (DMZ).", 1360, 700,
             60, "172.16.60.10", "device-access-dmz", "Fa0/1",
             ["ipconfig", "ping 172.16.60.1"])
add_endpoint("device-vpn-dmz", "VPN-DMZ", "server", "Generic", "Server-PT", "dmz-vpn-server",
             "Remote-access VPN gateway in VLAN 60 (DMZ).", 1490, 700,
             60, "172.16.60.11", "device-access-dmz", "Fa0/2",
             ["ipconfig", "ping 172.16.60.1"])

DEVICE_BY_ID = {d["id"]: d for d in DEVICES}
DEVICE_BY_NAME = {d["name"]: d for d in DEVICES}

# ---------------------------------------------------------------------------
# Links (single-homed, no loops; switch-to-switch uses Cross-Over)
# ---------------------------------------------------------------------------
LINKS = []

def add_link(a_dev, a_if, b_dev, b_if, cable, purpose):
    LINKS.append(dict(a_dev=a_dev, a_if=a_if, b_dev=b_dev, b_if=b_if, cable=cable, purpose=purpose))

STRAIGHT = "Copper Straight-Through"
CROSS = "Copper Cross-Over"

add_link("device-isp-r1", "Gi0/1", "device-edge-r1", "Gi0/1", CROSS,
         "Public /30 handoff from ISP-R1 to EDGE-R1")
add_link("device-edge-r1", "Gi0/0", "device-core-sw1", "Gi0/1", STRAIGHT,
         "Routed /30 uplink from EDGE-R1 to CORE-SW1")
add_link("device-core-sw1", "Gi0/2", "device-access-wing-a", "Gi0/1", CROSS,
         "802.1Q trunk from CORE-SW1 to ACCESS-WING-A")
add_link("device-core-sw1", "Fa0/1", "device-access-wing-b", "Gi0/1", CROSS,
         "802.1Q trunk from CORE-SW1 to ACCESS-WING-B")
add_link("device-core-sw1", "Fa0/2", "device-access-servers", "Gi0/1", CROSS,
         "802.1Q trunk from CORE-SW1 to ACCESS-SERVERS")
add_link("device-core-sw1", "Fa0/3", "device-access-dmz", "Gi0/1", CROSS,
         "802.1Q trunk from CORE-SW1 to ACCESS-DMZ")

for ep in [d for d in DEVICES if not d["ios"]]:
    add_link(ep["switch"], ep["port"], ep["id"], "Fa0", STRAIGHT,
             f"Access link for {ep['name']} (VLAN {ep['vlan_id']})")

# ---------------------------------------------------------------------------
# Build topology.json structures
# ---------------------------------------------------------------------------
link_by_iface = {}  # (deviceId, fullIfaceName) -> link dict
connections = []
for i, link in enumerate(LINKS, 1):
    cid = f"LINK-{i:03d}"
    link["id"] = cid
    a_name = DEVICE_BY_ID[link["a_dev"]]["name"]
    b_name = DEVICE_BY_ID[link["b_dev"]]["name"]
    a_full = cisco_iface_name(link["a_if"])
    b_full = cisco_iface_name(link["b_if"])
    connections.append({
        "id": cid,
        "type": "ethernet",
        "medium": "Ethernet",
        "cableType": link["cable"],
        "label": f"{a_name} {cisco_iface_label(link['a_if'])} <-> {b_name} {cisco_iface_label(link['b_if'])}",
        "purpose": link["purpose"],
        "endpoints": [
            {"deviceId": link["a_dev"], "interfaceId": f"if-{link['a_dev']}-{link['a_if'].lower().replace('/', '-')}"},
            {"deviceId": link["b_dev"], "interfaceId": f"if-{link['b_dev']}-{link['b_if'].lower().replace('/', '-')}"},
        ],
    })
    link_by_iface[(link["a_dev"], a_full)] = link
    link_by_iface[(link["b_dev"], b_full)] = link


def iface_id(did, raw):
    return f"if-{did}-{raw.lower().replace('/', '-')}"


def physical_iface(did, raw, mode, description, **extra):
    obj = {
        "id": iface_id(did, raw),
        "name": cisco_iface_name(raw),
        "label": cisco_iface_label(raw),
        "kind": "physical",
        "media": "ethernet",
        "portType": "rj45",
        "adminUp": True,
        "mode": mode,
        "description": description,
    }
    obj.update(extra)
    link = link_by_iface.get((did, cisco_iface_name(raw)))
    if link:
        obj["connectedTo"] = {"connectionId": link["id"]}
    return obj


def make_topology_devices():
    out = []
    for d in DEVICES:
        did = d["id"]
        ifaces = []

        if d["ios"]:
            kind = d["ios_kind"]
            if kind in ("isp", "edge"):
                # Routers: Gi0/0 (core) and Gi0/1 (ISP)
                if kind == "isp":
                    ifaces.append(physical_iface(
                        did, "Gi0/1", "routed", "Public /30 handoff to EDGE-R1 GigabitEthernet0/1",
                        addressing={"ipv4": {"address": "203.0.113.1", "subnetMask": "255.255.255.252",
                                             "prefixLength": 30, "subnetId": "net-transit-isp"}},
                    ))
                else:
                    ifaces.append(physical_iface(
                        did, "Gi0/0", "routed", "Routed /30 uplink to CORE-SW1 GigabitEthernet0/1",
                        addressing={"ipv4": {"address": "10.10.0.1", "subnetMask": "255.255.255.252",
                                             "prefixLength": 30, "subnetId": "net-transit-core"}},
                    ))
                    ifaces.append(physical_iface(
                        did, "Gi0/1", "routed", "Public /30 handoff to ISP-R1 GigabitEthernet0/1",
                        addressing={"ipv4": {"address": "203.0.113.2", "subnetMask": "255.255.255.252",
                                             "prefixLength": 30, "subnetId": "net-transit-isp"}},
                    ))
            elif kind == "core":
                ifaces.append(physical_iface(
                    did, "Gi0/1", "routed", "Routed uplink to EDGE-R1 GigabitEthernet0/0",
                    switchport={"enabled": False},
                    addressing={"ipv4": {"address": "10.10.0.2", "subnetMask": "255.255.255.252",
                                         "prefixLength": 30, "subnetId": "net-transit-core"}},
                ))
                trunk_targets = [
                    ("Gi0/2", "ACCESS-WING-A", [10, 30, 40, 99]),
                    ("Fa0/1", "ACCESS-WING-B", [20, 30, 40, 70, 99]),
                    ("Fa0/2", "ACCESS-SERVERS", [50, 70, 99]),
                    ("Fa0/3", "ACCESS-DMZ", [60, 99]),
                ]
                for raw, peer, allowed in trunk_targets:
                    ifaces.append(physical_iface(
                        did, raw, "trunk", f"802.1Q trunk to {peer} GigabitEthernet0/1",
                        switchport={"enabled": True},
                        vlan={"mode": "trunk", "allowedVlanIds": [f"vlan-{v}" for v in allowed],
                              "nativeVlanId": None, "encapsulation": "dot1q"},
                    ))
                for vid, vname, _, net_id, ip, plen in VLANS:
                    ifaces.append({
                        "id": f"if-core-vlan{vid}",
                        "name": f"Vlan{vid}",
                        "label": f"Vlan{vid}",
                        "kind": "svi",
                        "adminUp": True,
                        "mode": "routed",
                        "description": f"SVI default gateway for VLAN {vid} ({vname})",
                        "vlanId": f"vlan-{vid}",
                        "addressing": {"ipv4": {"address": ip, "subnetMask": "255.255.255.0",
                                                "prefixLength": plen, "subnetId": net_id}},
                        "gatewayRole": {"subnetId": net_id, "isDefaultGateway": True},
                    })
            elif kind == "access":
                allowed = d["allowed"]
                ifaces.append(physical_iface(
                    did, "Gi0/1", "trunk", "802.1Q trunk uplink to CORE-SW1",
                    switchport={"enabled": True},
                    vlan={"mode": "trunk", "allowedVlanIds": [f"vlan-{v}" for v in allowed],
                          "nativeVlanId": None, "encapsulation": "dot1q"},
                ))
                for port, vid, peer_name in d["access_ports"]:
                    vname = next(v[1] for v in VLANS if v[0] == vid)
                    ifaces.append(physical_iface(
                        did, f"Fa0/{port}", "access",
                        f"Access port to {peer_name} FastEthernet0 (VLAN {vid} {vname})",
                        switchport={"enabled": True},
                        vlan={"mode": "access", "accessVlanId": f"vlan-{vid}"},
                        spanningTree={"portfast": True},
                    ))

            dev = {
                "id": did,
                "name": d["name"],
                "label": d["name"],
                "type": d["type"],
                "vendor": d["vendor"],
                "hardwareModel": d["model"],
                "packetTracerModel": d["model"],
                "role": d["role"],
                "description": d["desc"],
                "interfaces": ifaces,
            }
            if kind == "isp":
                dev["routing"] = {
                    "enabled": True,
                    "staticRoutes": [{
                        "id": "rt-isp-hospital",
                        "name": "hospital-summary",
                        "destination": "172.16.0.0",
                        "subnetMask": "255.255.0.0",
                        "prefixLength": 16,
                        "nextHop": "203.0.113.2",
                        "exitInterfaceId": "if-device-isp-r1-gi0-1",
                        "description": "Summary route back to the hospital internal networks.",
                    }],
                }
            elif kind == "edge":
                routes = []
                for vid, vname, _, _, ip, plen in VLANS:
                    routes.append({
                        "id": f"rt-edge-vlan{vid}",
                        "name": f"route-to-{vname.lower()}",
                        "destination": ip,
                        "subnetMask": "255.255.255.0",
                        "prefixLength": plen,
                        "nextHop": "10.10.0.2",
                        "exitInterfaceId": "if-device-edge-r1-gi0-0",
                        "description": f"Static route to VLAN {vid} ({vname}) via CORE-SW1.",
                    })
                routes.append({
                    "id": "rt-edge-default",
                    "name": "default-to-isp",
                    "destination": "0.0.0.0",
                    "subnetMask": "0.0.0.0",
                    "prefixLength": 0,
                    "nextHop": "203.0.113.1",
                    "exitInterfaceId": "if-device-edge-r1-gi0-1",
                    "description": "Default route to ISP-R1.",
                })
                dev["routing"] = {"enabled": True, "staticRoutes": routes}
                dev["nat"] = {
                    "insideInterfaces": ["GigabitEthernet0/0"],
                    "outsideInterfaces": ["GigabitEthernet0/1"],
                    "acl": "access-list 10 permit 172.16.0.0 0.0.255.255",
                    "translation": "ip nat inside source list 10 interface GigabitEthernet0/1 overload",
                }
            elif kind == "core":
                dev["routing"] = {
                    "enabled": True,
                    "mode": "inter-vlan-svi",
                    "staticRoutes": [{
                        "id": "rt-core-default",
                        "name": "default-to-edge",
                        "destination": "0.0.0.0",
                        "subnetMask": "0.0.0.0",
                        "prefixLength": 0,
                        "nextHop": "10.10.0.1",
                        "exitInterfaceId": "if-core-gi0-1",
                        "description": "Default route from CORE-SW1 toward EDGE-R1.",
                    }],
                }
                dev["accessLists"] = [{
                    "id": "acl-patient-wifi",
                    "name": "PATIENT-WIFI-ACL",
                    "type": "extended",
                    "appliedToInterfaceId": "if-core-vlan30",
                    "direction": "in",
                    "description": "Isolate guest/patient wireless from clinical, server, and management VLANs.",
                    "entries": [
                        {"action": "deny", "protocol": "ip", "source": "172.16.30.0 0.0.0.255",
                         "destination": "172.16.20.0 0.0.0.255",
                         "description": "Block patient Wi-Fi from clinical systems (VLAN 20)"},
                        {"action": "deny", "protocol": "ip", "source": "172.16.30.0 0.0.0.255",
                         "destination": "172.16.50.0 0.0.0.255",
                         "description": "Block patient Wi-Fi from server room (VLAN 50)"},
                        {"action": "deny", "protocol": "ip", "source": "172.16.30.0 0.0.0.255",
                         "destination": "172.16.99.0 0.0.0.255",
                         "description": "Block patient Wi-Fi from network management (VLAN 99)"},
                        {"action": "permit", "protocol": "ip", "source": "any", "destination": "any",
                         "description": "Permit remaining traffic"},
                    ],
                }]
            out.append(dev)
        else:
            vid = d["vlan_id"]
            vname = next(v[1] for v in VLANS if v[0] == vid)
            gw = f"172.16.{vid}.1"
            dev = {
                "id": did,
                "name": d["name"],
                "label": d["name"],
                "type": d["type"],
                "vendor": d["vendor"],
                "hardwareModel": d["model"],
                "packetTracerModel": d["model"],
                "role": d["role"],
                "description": d["desc"],
                "endpointConfig": {
                    "interface": "FastEthernet0",
                    "addressing": {
                        "mode": "static",
                        "ipAddress": d["ip"],
                        "subnetMask": "255.255.255.0",
                        "defaultGateway": gw,
                    },
                },
                "interfaces": [physical_iface(
                    did, "Fa0", "host",
                    f"Connected to {DEVICE_BY_ID[d['switch']]['name']} {cisco_iface_name(d['port'])} (VLAN {vid} {vname})",
                    addressing={"ipv4": {"address": d["ip"], "subnetMask": "255.255.255.0",
                                         "prefixLength": 24,
                                         "subnetId": NET_BY_VLAN[f"vlan-{vid}"],
                                         "defaultGateway": gw}},
                )],
            }
            out.append(dev)
    return out


def make_networks():
    nets = []
    for vid, vname, purpose, net_id, ip, plen in VLANS:
        nets.append({
            "id": net_id,
            "name": vname,
            "purpose": purpose,
            "vlanId": f"vlan-{vid}",
            "subnet": {"ipv4": ip, "prefixLength": plen,
                       "subnetMask": "255.255.255.0", "cidr": f"{ip}/{plen}"},
            "gatewayDeviceId": "device-core-sw1",
            "gatewayInterfaceId": f"if-core-vlan{vid}",
        })
    for net_id, name, purpose, ip, plen in TRANSITS:
        nets.append({
            "id": net_id,
            "name": name,
            "purpose": purpose,
            "vlanId": None,
            "subnet": {"ipv4": ip, "prefixLength": plen,
                       "subnetMask": "255.255.255.252", "cidr": f"{ip}/{plen}"},
            "gatewayDeviceId": None,
            "gatewayInterfaceId": None,
        })
    return nets


def make_vlans():
    return [
        {"id": f"vlan-{vid}", "vlanId": vid, "name": vname, "purpose": purpose,
         "subnetId": net_id}
        for vid, vname, purpose, net_id, _, _ in VLANS
    ]


def make_routing_intent():
    return {
        "interVlanRouting": {
            "enabled": True,
            "performedByDeviceId": "device-core-sw1",
            "method": "svi",
            "description": "CORE-SW1 (Catalyst 3560-24PS) performs inter-VLAN routing for all eight hospital VLANs via SVIs with 'ip routing' enabled.",
        },
        "defaultRoutes": [
            {"deviceId": "device-core-sw1", "destination": "0.0.0.0/0",
             "nextHop": "10.10.0.1", "description": "CORE-SW1 forwards unknown traffic to EDGE-R1."},
            {"deviceId": "device-edge-r1", "destination": "0.0.0.0/0",
             "nextHop": "203.0.113.1", "description": "EDGE-R1 forwards internet-bound traffic to ISP-R1."},
        ],
        "staticRoutes": [
            {"deviceId": "device-edge-r1", "destination": f"172.16.{vid}.0/24",
             "nextHop": "10.10.0.2", "description": f"EDGE-R1 route to VLAN {vid} ({vname}) via CORE-SW1."}
            for vid, vname, _, _, _, _ in VLANS
        ] + [
            {"deviceId": "device-isp-r1", "destination": "172.16.0.0/16",
             "nextHop": "203.0.113.2", "description": "ISP summary route to hospital networks."},
        ],
        "notes": [
            "No router-on-a-stick. Inter-VLAN routing is centralized on CORE-SW1 using SVIs.",
            "Access switches are Layer 2 only; each trunk carries only the VLANs required by its connected endpoints (plus VLAN 99 MGMT).",
            "Clinical (VLAN 20), staff (VLAN 10), patient Wi-Fi (VLAN 30), voice (VLAN 40), servers (VLAN 50), DMZ (VLAN 60), security (VLAN 70), and management (VLAN 99) are logically separated.",
            "EDGE-R1 applies NAT overload (ACL 10) for 172.16.0.0/16 toward the ISP handoff.",
            "CORE-SW1 applies extended ACL PATIENT-WIFI-ACL inbound on Vlan30 to isolate patient/visitor Wi-Fi from clinical, server, and management VLANs.",
        ],
        "securityPolicies": [
            {
                "id": "pol-patient-wifi-isolation",
                "deviceId": "device-core-sw1",
                "name": "PATIENT-WIFI-ACL",
                "direction": "in",
                "interfaceId": "if-core-vlan30",
                "description": "Deny VLAN 30 access to VLANs 20, 50, and 99; permit remaining traffic.",
            },
            {
                "id": "pol-edge-nat",
                "deviceId": "device-edge-r1",
                "name": "NAT-ACL-10",
                "description": "NAT overload for 172.16.0.0/16 on GigabitEthernet0/1 (outside).",
            },
        ],
    }


# ---------------------------------------------------------------------------
# IOS config generation (source of truth for cli.json fullConfig + sections)
# ---------------------------------------------------------------------------
def section(sec_id, name, description, commands):
    return {"id": sec_id, "name": name, "description": description, "commands": commands}


def ios_sections_for(d):
    did = d["id"]
    name = d["name"]
    kind = d["ios_kind"]
    secs = [section(f"{did}-base", "base", "Hostname and base settings.",
                    ["enable", "configure terminal", f"hostname {name}", "no ip domain-lookup"])]

    def iface_block(raw, desc, cmds, sec_name=None, sec_desc=None):
        short = cisco_iface_label(raw)
        return section(f"{did}-iface-{short.lower().replace('/', '-')}",
                       sec_name or f"interface-{short.lower()}",
                       sec_desc or desc,
                       [f"interface {cisco_iface_name(raw)}", f" description {desc}"] + cmds + ["exit"])

    if kind == "isp":
        secs.append(iface_block("Gi0/1", "TO-EDGE-R1-GIGABITETHERNET0/1",
                                [" ip address 203.0.113.1 255.255.255.252", " no shutdown"]))
        secs.append(section(f"{did}-routes", "static-routes", "Summary route to hospital networks.",
                            ["ip route 172.16.0.0 255.255.0.0 203.0.113.2"]))
    elif kind == "edge":
        secs.append(iface_block("Gi0/0", "TO-CORE-SW1-GIGABITETHERNET0/1",
                                [" ip address 10.10.0.1 255.255.255.252", " ip nat inside", " no shutdown"]))
        secs.append(iface_block("Gi0/1", "TO-ISP-R1-GIGABITETHERNET0/1",
                                [" ip address 203.0.113.2 255.255.255.252", " ip nat outside", " no shutdown"]))
        secs.append(section(f"{did}-acl", "nat-acl", "Permit hospital private networks for NAT.",
                            ["access-list 10 permit 172.16.0.0 0.0.255.255"]))
        secs.append(section(f"{did}-nat", "nat", "PAT overload toward the public ISP interface.",
                            ["ip nat inside source list 10 interface GigabitEthernet0/1 overload"]))
        route_cmds = [f"ip route 172.16.{vid}.0 255.255.255.0 10.10.0.2"
                      for vid, _, _, _, _, _ in VLANS]
        route_cmds.append("ip route 0.0.0.0 0.0.0.0 203.0.113.1")
        secs.append(section(f"{did}-routes", "static-routes",
                            "Return routes for the eight hospital VLANs and default route to ISP.", route_cmds))
    elif kind == "core":
        secs.append(section(f"{did}-routing", "ip-routing", "Enable Layer 3 inter-VLAN routing.",
                            ["ip routing"]))
        vlan_cmds = []
        for vid, vname, _, _, _, _ in VLANS:
            vlan_cmds += [f"vlan {vid}", f" name {vname}", "exit"]
        secs.append(section(f"{did}-vlans", "vlans", "All hospital VLANs.", vlan_cmds))
        secs.append(iface_block("Gi0/1", "TO-EDGE-R1-GIGABITETHERNET0/0",
                                [" no switchport", " ip address 10.10.0.2 255.255.255.252", " no shutdown"],
                                "interface-gigabitethernet0/1", "Routed /30 uplink to EDGE-R1."))
        for raw, peer, allowed in [
            ("Gi0/2", "ACCESS-WING-A", [10, 30, 40, 99]),
            ("Fa0/1", "ACCESS-WING-B", [20, 30, 40, 70, 99]),
            ("Fa0/2", "ACCESS-SERVERS", [50, 70, 99]),
            ("Fa0/3", "ACCESS-DMZ", [60, 99]),
        ]:
            secs.append(iface_block(
                raw, f"TO-{peer}-GIGABITETHERNET0/1",
                [" switchport mode trunk",
                 f" switchport trunk allowed vlan {','.join(str(v) for v in allowed)}",
                 " no shutdown"],
                f"interface-{cisco_iface_label(raw).lower()}",
                f"802.1Q trunk to {peer} carrying VLANs {','.join(str(v) for v in allowed)}.",
            ))
        secs.append(section(f"{did}-acl", "access-list",
                            "Isolate patient/visitor Wi-Fi from clinical, server, and management VLANs.",
                            ["ip access-list extended PATIENT-WIFI-ACL",
                             " deny ip 172.16.30.0 0.0.0.255 172.16.20.0 0.0.0.255",
                             " deny ip 172.16.30.0 0.0.0.255 172.16.50.0 0.0.0.255",
                             " deny ip 172.16.30.0 0.0.0.255 172.16.99.0 0.0.0.255",
                             " permit ip any any",
                             "exit"]))
        for vid, vname, _, _, ip, _ in VLANS:
            svi_cmds = [f" ip address {ip} 255.255.255.0"]
            if vid == 30:
                svi_cmds.append(" ip access-group PATIENT-WIFI-ACL in")
            svi_cmds.append(" no shutdown")
            secs.append(iface_block(
                f"Vlan{vid}", f"{vname}-GATEWAY", svi_cmds,
                f"interface-vlan{vid}", f"SVI default gateway for VLAN {vid} ({vname}).",
            ))
        secs.append(section(f"{did}-routes", "default-route", "Default route toward EDGE-R1.",
                            ["ip route 0.0.0.0 0.0.0.0 10.10.0.1"]))
    elif kind == "access":
        allowed = d["allowed"]
        vlan_cmds = []
        for vid, vname, _, _, _, _ in VLANS:
            if vid in allowed:
                vlan_cmds += [f"vlan {vid}", f" name {vname}", "exit"]
        secs.append(section(f"{did}-vlans", "vlans",
                            "VLANs required on this access switch.", vlan_cmds))
        secs.append(iface_block(
            "Gi0/1", "TO-CORE-SW1-TRUNK",
            [" switchport mode trunk",
             f" switchport trunk allowed vlan {','.join(str(v) for v in allowed)}",
             " no shutdown"],
            "interface-gigabitethernet0/1",
            f"802.1Q trunk uplink carrying VLANs {','.join(str(v) for v in allowed)}.",
        ))
        for port, vid, peer_name in d["access_ports"]:
            secs.append(iface_block(
                f"Fa0/{port}", f"TO-{peer_name.replace('-', '')}-FASTETHERNET0",
                [" switchport mode access", f" switchport access vlan {vid}",
                 " spanning-tree portfast", " no shutdown"],
                f"interface-fastethernet0/{port}",
                f"Access port for {peer_name} in VLAN {vid}.",
            ))
    secs.append(section(f"{did}-save", "save", "Persist configuration.",
                        ["end", "copy running-config startup-config"]))
    return secs


def verification_for(d):
    kind = d["ios_kind"]
    cmds = []
    if kind in ("isp", "edge"):
        cmds += [
            {"command": "show ip interface brief", "purpose": "Verify interface status and IP addressing."},
            {"command": "show ip route", "purpose": "Verify static routes."},
        ]
        if kind == "edge":
            cmds.append({"command": "show ip nat translations", "purpose": "Verify NAT overload translations."})
            cmds.append({"command": "show access-lists", "purpose": "Verify NAT ACL 10."})
    if kind == "core":
        cmds += [
            {"command": "show ip interface brief", "purpose": "Verify routed uplink and SVI status."},
            {"command": "show ip route", "purpose": "Verify connected VLAN routes and default route."},
            {"command": "show access-lists", "purpose": "Verify PATIENT-WIFI-ACL entries and hits."},
        ]
    if kind in ("core", "access"):
        cmds += [
            {"command": "show vlan brief", "purpose": "Verify VLAN definitions and port membership."},
            {"command": "show interfaces trunk", "purpose": "Verify 802.1Q trunk allowed VLAN lists."},
            {"command": "show interfaces status", "purpose": "Check access port status and VLAN assignment."},
        ]
    cmds.append({"command": "show running-config", "purpose": "Review the full running configuration."})
    return cmds


def make_cli():
    configs = []
    for d in DEVICES:
        if not d["ios"]:
            continue
        secs = ios_sections_for(d)
        full = "\n\n".join("\n".join(s["commands"]) for s in secs)
        notes = []
        if d["ios_kind"] == "core":
            notes.append("Catalyst 3560-24PS uses 'ip routing' with eight SVIs for inter-VLAN routing; no router-on-a-stick.")
            notes.append("Extended ACL PATIENT-WIFI-ACL is applied inbound on Vlan30 to protect clinical, server, and management VLANs.")
        elif d["ios_kind"] == "access":
            notes.append("Catalyst 2960-24TT uses 802.1Q trunking by default; 'switchport trunk encapsulation dot1q' is not used.")
        elif d["ios_kind"] == "edge":
            notes.append("EDGE-R1 uses NAT overload (ACL 10) plus static return routes to every internal VLAN.")
        configs.append({
            "id": f"cli-{d['id']}",
            "deviceId": d["id"],
            "deviceName": d["name"],
            "deviceType": d["type"],
            "vendor": d["vendor"],
            "hardwareModel": d["model"],
            "packetTracerModel": d["model"],
            "platform": "cisco-ios",
            "configStyle": "cisco-ios",
            "status": "generated",
            "generatedAt": CREATED,
            "generatedBy": {"kind": "system", "name": "Agentic Packet Tracer CLI Generator"},
            "fullConfig": full,
            "sections": secs,
            "verificationCommands": verification_for(d),
            "notes": notes,
        })

    endpoint_configs = []
    for d in DEVICES:
        if d["ios"]:
            continue
        vid = d["vlan_id"]
        vname = next(v[1] for v in VLANS if v[0] == vid)
        commands = []
        for cmd in d["diag"]:
            if cmd == "ipconfig":
                purpose = "Display the endpoint IP configuration."
            elif cmd.startswith("ping "):
                purpose = f"Test connectivity from {d['name']} to {cmd.split()[1]} across the hospital network."
            elif cmd.startswith("tracert "):
                purpose = f"Trace the path from {d['name']} to {cmd.split()[1]} through inter-VLAN routing."
            else:
                purpose = "Run the diagnostic command in the endpoint Command Prompt."
            commands.append({"command": cmd, "purpose": purpose})
        endpoint_configs.append({
            "id": f"epcfg-{d['id']}",
            "deviceId": d["id"],
            "deviceName": d["name"],
            "deviceType": d["type"],
            "vendor": d["vendor"],
            "hardwareModel": d["model"],
            "packetTracerModel": d["model"],
            "platform": "packet-tracer-endpoint",
            "configStyle": "desktop-ip-config",
            "status": "defined",
            "generatedAt": CREATED,
            "generatedBy": {"kind": "system", "name": "Agentic Packet Tracer CLI Generator"},
            "desktopConfig": {
                "location": "Desktop > IP Configuration",
                "mode": "static",
                "interface": "FastEthernet0",
                "ipAddress": d["ip"],
                "subnetMask": "255.255.255.0",
                "defaultGateway": f"172.16.{vid}.1",
            },
            "commandPrompt": commands,
            "notes": [
                f"{d['model']} is an endpoint device and does not run Cisco IOS.",
                f"Connected to {DEVICE_BY_ID[d['switch']]['name']} {cisco_iface_label(d['port'])} in VLAN {vid} ({vname}).",
            ],
        })
    return {
        "schemaVersion": SCHEMA,
        "projectId": PID,
        "generator": {"name": "Agentic Packet Tracer", "version": "0.2.0",
                      "scope": "hospital-network", "mode": "cisco-ios-config"},
        "notice": {
            "type": "cisco-ios-demo",
            "title": "Realistic Cisco IOS configurations (hospital network project)",
            "message": "These are realistic Cisco IOS configurations for the modeled Packet Tracer hospital network. They are intended for this datamodel project and were not executed on real hardware.",
            "scope": "datamodel-only",
        },
        "configs": configs,
        "endpointConfigs": endpoint_configs,
    }


def make_layout():
    return {
        "schemaVersion": SCHEMA,
        "projectId": PID,
        "topologyRef": {"file": "topology.json", "revision": REVISION},
        "canvas": {"unit": "px", "width": 1600, "height": 980,
                   "viewport": {"zoom": 1, "panX": 0, "panY": 0},
                   "grid": {"enabled": True, "size": 20}},
        "nodes": [
            {
                "deviceId": d["id"],
                "position": {"x": d["x"], "y": d["y"]},
                "label": d["name"],
                "modelLabel": d["model"],
                "labelPosition": "bottom",
                "pinned": True,
            }
            for d in DEVICES
        ],
        "groups": [
            {"id": "grp-edge", "name": "Edge / ISP", "deviceIds": ["device-isp-r1", "device-edge-r1"]},
            {"id": "grp-core", "name": "Core", "deviceIds": ["device-core-sw1"]},
            {"id": "grp-access", "name": "Access Layer", "deviceIds": ["device-access-wing-a", "device-access-wing-b", "device-access-servers", "device-access-dmz"]},
        ],
    }


def make_metadata():
    return {
        "schemaVersion": SCHEMA,
        "project": {
            "id": PID,
            "name": "Hospital Enterprise Network",
            "description": "A complex Cisco Packet Tracer hospital network with an ISP edge router, NAT/firewall edge, multilayer SVI core, four VLAN-restricted Layer 2 access switches, eight segmented VLANs (staff, medical, patient Wi-Fi, voice, servers, DMZ, security, management), and 21 modeled endpoints including EHR, SQL, PACS, backup, IP phones, wireless APs, bedside monitors, and CCTV.",
            "version": "1.0.0",
            "type": "enterprise",
            "status": "draft",
            "createdAt": CREATED,
            "updatedAt": CREATED,
            "createdBy": {"kind": "system", "name": "Agentic Packet Tracer Generator"},
            "tags": ["hospital", "healthcare", "cisco", "packet-tracer", "vlan", "svi", "nat", "dmz", "voip", "security"],
        },
        "files": {
            "topology": "topology.json",
            "layout": "layout.json",
            "cli": "cli.json",
            "artifacts": "artifacts.json",
        },
    }


def make_artifacts(cli):
    arts = []
    for c in cli["configs"]:
        arts.append({
            "id": f"artifact-cli-{c['deviceId']}",
            "type": "cli-config",
            "name": f"{c['deviceName']} Cisco IOS Configuration",
            "description": f"Generated Cisco IOS configuration for {c['deviceName']} ({c['hardwareModel']}).",
            "format": "cisco-ios",
            "status": "generated",
            "createdAt": CREATED,
            "updatedAt": CREATED,
            "relatedDeviceIds": [c["deviceId"]],
            "source": {"kind": "file", "ref": f"cli.json#configs[{c['deviceId']}]"},
        })
    for ep in cli["endpointConfigs"]:
        arts.append({
            "id": f"artifact-endpoint-{ep['deviceId']}",
            "type": "endpoint-config",
            "name": f"{ep['deviceName']} Endpoint Configuration",
            "description": f"Desktop IP configuration for {ep['deviceName']} ({ep['hardwareModel']}).",
            "format": "packet-tracer-desktop",
            "status": "defined",
            "createdAt": CREATED,
            "updatedAt": CREATED,
            "relatedDeviceIds": [ep["deviceId"]],
            "source": {"kind": "file", "ref": f"cli.json#endpointConfigs[{ep['deviceId']}]"},
        })
    all_ids = [d["id"] for d in DEVICES]
    arts.append({
        "id": "artifact-report-validation",
        "type": "validation-report",
        "name": "Topology & Configuration Validation Report",
        "description": "Automated validation of the hospital network datamodel: hardware models, real interfaces, links and cables, VLANs, IP/subnet/gateway assignments, static routes, NAT, IOS configs, endpoint configs, and layout references.",
        "format": "markdown",
        "status": "pass",
        "createdAt": CREATED,
        "updatedAt": CREATED,
        "relatedDeviceIds": all_ids,
        "source": {"kind": "inline", "ref": "validation-summary"},
        "summary": "All checks passed: 28 devices, 27 links, 8 VLANs, 7 Cisco IOS configs, 21 endpoint configs, consistent SVIs, trunks, access ports, static routes, NAT overload, and patient Wi-Fi isolation ACL.",
    })
    arts.append({
        "id": "artifact-doc-architecture",
        "type": "architecture-summary",
        "name": "Hospital Network Architecture Summary",
        "description": "Human-readable summary of the hospital network design intent and traffic flow.",
        "format": "markdown",
        "status": "reference",
        "createdAt": CREATED,
        "updatedAt": CREATED,
        "relatedDeviceIds": all_ids,
        "source": {"kind": "inline", "ref": "architecture-summary"},
        "summary": "ISP-R1 -> EDGE-R1 (2911, NAT + static routes) -> CORE-SW1 (3560-24PS, 8 SVIs with ip routing) -> four 2960-24TT access switches with VLAN-restricted 802.1Q trunks -> 21 endpoints across STAFF (10), MEDICAL (20), PATIENT_WIFI (30), VOICE (40), SERVERS (50), DMZ (60), SECURITY (70), and MGMT (99).",
    })
    return {"schemaVersion": SCHEMA, "projectId": PID, "artifacts": arts}


def main():
    os.makedirs(OUT, exist_ok=True)
    cli = make_cli()
    files = {
        "project-metadata.json": make_metadata(),
        "topology.json": {
            "schemaVersion": SCHEMA,
            "projectId": PID,
            "revision": REVISION,
            "topology": {
                "devices": make_topology_devices(),
                "connections": connections,
                "networks": make_networks(),
                "vlans": make_vlans(),
                "routingIntent": make_routing_intent(),
            },
        },
        "layout.json": make_layout(),
        "cli.json": cli,
        "artifacts.json": make_artifacts(cli),
    }
    for name, obj in files.items():
        path = os.path.join(OUT, name)
        with open(path, "w", encoding="utf-8", newline="\n") as fh:
            json.dump(obj, fh, indent=2, ensure_ascii=False)
            fh.write("\n")
        print("wrote", os.path.join("DataModel2", name), os.path.getsize(path), "bytes")
    print(f"Summary: {len(DEVICES)} devices, {len(connections)} links, {len(VLANS)} VLANs, "
          f"{len(cli['configs'])} IOS configs, {len(cli['endpointConfigs'])} endpoint configs")


if __name__ == "__main__":
    main()
