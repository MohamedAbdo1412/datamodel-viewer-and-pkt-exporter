from __future__ import annotations
from dataclasses import dataclass

@dataclass
class DeviceMapping:
    device_id: str
    name: str
    model: str
    device_type: str
    save_ref_id: str
    x: int
    y: int
    ios_config: list[str] | None = None
    pc_ip: tuple[str,str,str] | None = None

@dataclass
class LinkMapping:
    connection_id: str
    a_device_id: str
    a_interface: str
    b_device_id: str
    b_interface: str
    cable_type: str
    kind: str  # copper | crossover


def normalize_ios_config(full_config: str | None) -> list[str] | None:
    """Return config lines suitable for pkt_core ios_config.

    Removes interactive/session wrapper commands. Stops at the first ``end``
    because Packet Tracer 9.0.1 stops parsing RUNNINGCONFIG at ``<LINE>end</LINE>``
    (PT901_COMPATIBILITY #6): anything after it is silently dropped.
    """
    if not full_config:
        return None
    lines = full_config.replace('\r\n','\n').replace('\r','\n').split('\n')
    out = []
    for raw in lines:
        line = raw.rstrip()
        stripped = line.strip()
        if not stripped:
            continue
        low = stripped.lower()
        if low in ('enable','configure terminal','conf t','write','write memory',
                   'copy running-config startup-config','copy run start'):
            continue
        if low == 'end':
            break
        out.append(line)
    return out or None


def build_mappings(idx: dict) -> tuple[list[DeviceMapping], list[LinkMapping], dict]:
    """Return (devices, links, meta) from validated index."""
    devices = []
    def sort_key(d):
        node = idx['layout_nodes'].get(d['id'], {})
        pos = node.get('position', {})
        return (float(pos.get('y', 0)), float(pos.get('x', 0)), d.get('name',''))
    for d in sorted(idx['devices'], key=sort_key):
        did = d['id']
        name = d['name']
        model = d.get('packetTracerModel') or d.get('hardwareModel')
        dtype = d.get('type','')
        node = idx['layout_nodes'].get(did, {})
        pos = node.get('position', {}) if node else {}
        x = int(round(float(pos.get('x', 100))))
        y = int(round(float(pos.get('y', 100))))
        ios = None
        pc_ip = None
        cli = idx['cli_configs'].get(did)
        if cli and cli.get('fullConfig'):
            ios = normalize_ios_config(cli['fullConfig'])
        ep = idx['endpoint_cfgs'].get(did)
        ec = d.get('endpointConfig') or {}
        if ep or ec:
            # Apply desktop IP settings to every endpoint that defines them (PC,
            # Server, IP Phone, security camera, printer, AP), not just a subset.
            dc = (ep or {}).get('desktopConfig') or ec.get('addressing') or {}
            ip = dc.get('ipAddress'); mask = dc.get('subnetMask'); gw = dc.get('defaultGateway')
            if ip and mask and gw:
                pc_ip = (ip, mask, gw)
        devices.append(DeviceMapping(did, name, model, dtype, '', x, y, ios, pc_ip))

    links = []
    cable_kind = {
        "Copper Straight-Through": "copper",
        "Copper Cross-Over": "crossover",
        "Straight-Through": "copper",
        "Cross-Over": "crossover",
    }
    for c in idx['connections']:
        eps = c['endpoints']
        a = eps[0]; b = eps[1]
        a_owner, a_iface = idx['iface_by_id'][a['interfaceId']]
        b_owner, b_iface = idx['iface_by_id'][b['interfaceId']]
        ct = c.get('cableType') or c.get('type')
        links.append(LinkMapping(
            connection_id=c['id'],
            a_device_id=a_owner['id'],
            a_interface=a_iface['name'],
            b_device_id=b_owner['id'],
            b_interface=b_iface['name'],
            cable_type=ct,
            kind=cable_kind.get(ct,'copper'),
        ))
    meta = {
        'project_name': idx['meta'].get('name','project'),
        'project_id': idx['meta'].get('id',''),
    }
    return devices, links, meta
