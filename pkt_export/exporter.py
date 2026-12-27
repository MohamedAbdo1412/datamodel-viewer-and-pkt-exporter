from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from pathlib import Path

from .capabilities import MODEL_ALIASES, SUPPORTED_CABLES, custom_model_name, resolve_model
from .errors import (
    InvalidCableType,
    InvalidDeviceReference,
    MissingInterface,
    MissingToolkitDependency,
    PacketTracerEncodingError,
    PacketTracerIntegrityError,
    UnsupportedDeviceModel,
)
from .export_validator import verify_decoded_pkt
from .mappers import build_mappings
from .project_loader import load_project
from .validator import validate_project

SUPPORTED_CABLE_KINDS = set(SUPPORTED_CABLES.values())


def _sanitize_lab(lab, devices: list, links: list) -> None:
    """Clean template residue and power on cabled ports before encoding.

    Per pkt_core docs / upstream ENTERPRISE_PROBLEMS:

    - Harvested templates carry leftover NIC addresses on ports
      (ENTERPRISE_PROBLEMS #12): clear every <PORT><IP>/<SUBNET>/<PORT_GATEWAY>
      before writing the intended addressing.
    - AccessPoint-PT template ships ports POWER=false (ENTERPRISE_PROBLEMS #9):
      power on every port that is used by a link so links come up.
    - pkt_core's sync_router_ports() handles router port state on to_bytes(),
      so only end-device (non-router) ports need explicit power-on here.
    """
    # Map save-ref-id -> DeviceMapping for pc_ip lookup.
    dev_by_sid = {d.save_ref_id: d for d in devices}

    for sid, el in lab._els.items():
        eng = el.find("ENGINE")
        if eng is None:
            continue

        # Determine device kind from TYPE element.
        type_el = eng.find("TYPE")
        kind = (type_el.text or "").strip() if type_el is not None else ""
        is_router = kind.lower() == "router"

        d = dev_by_sid.get(sid)

        for port in el.iter("PORT"):
            # 1. Clear leftover template NIC addressing (ENTERPRISE #12).
            for tag in ("IP", "SUBNET", "PORT_GATEWAY", "PORT_DHCP_ENABLE"):
                e = port.find(tag)
                if e is not None:
                    e.text = ""

            # 2. Power on all end-device ports (ENTERPRISE #9: AP ports ship
            #    POWER=false from the template; pkt_core's sync_router_ports()
            #    handles router ports on to_bytes()). Port elements have no
            #    <NAME> child, so they cannot be matched to link ports by name;
            #    powering every end-device port is the reliable scope.
            if not is_router:
                pe = port.find("POWER")
                if pe is None:
                    pe = ET.Element("POWER")
                    port.insert(0, pe)
                pe.text = "true"

        # 3. Re-apply intended end-device addressing on the first port.
        if d and d.pc_ip and not is_router:
            ip, mask, gw = d.pc_ip
            first_port = el.find(".//PORT")
            if first_port is not None:
                for tag, val in (("IP", ip), ("SUBNET", mask),
                                 ("PORT_GATEWAY", gw), ("PORT_DHCP_ENABLE", "false")):
                    e = first_port.find(tag)
                    if e is None:
                        e = ET.SubElement(first_port, tag)
                    e.text = val
            gate = eng.find("GATEWAY")
            if gate is None:
                gate = ET.SubElement(eng, "GATEWAY")
            gate.text = gw


def _parse_ios_config(config_lines: list[str]) -> dict:
    """Parse IOS config lines into structured data.

    Returns:
        {
          'vlans': {vlan_id: vlan_name, ...},
          'interfaces': {
             'GigabitEthernet0/1': {
                'description': str|None,
                'switchport_mode': 'access'|'trunk'|'routed'|None,
                'access_vlan': int|None,
                'trunk_vlans': str|None,
                'ip_address': str|None,
                'ip_subnet': str|None,
                'no_shutdown': bool,
             },
             ...
          },
          'ip_routing': bool,
          'routes': [{'dest': str, 'mask': str, 'gw': str}, ...],
        }
    """
    result = {
        'vlans': {},
        'interfaces': {},
        'ip_routing': False,
        'routes': [],
    }

    current_iface = None
    for raw in config_lines:
        line = raw.strip()
        if not line or line.startswith('!'):
            continue
        low = line.lower()

        # VLAN definition
        m = re.match(r'vlan\s+(\d+)', low)
        if m:
            vid = int(m.group(1))
            result['vlans'][vid] = None  # name may follow
            continue

        # VLAN name (sub-command under vlan)
        m = re.match(r'name\s+(.+)', raw.strip())
        if m and current_iface is None and result['vlans']:
            # Assign name to the most recently created VLAN without a name
            last_vid = max(result['vlans'].keys())
            if result['vlans'][last_vid] is None:
                result['vlans'][last_vid] = m.group(1)
            continue

        # Interface
        m = re.match(r'interface\s+(\S+)', low)
        if m:
            current_iface = m.group(1)
            result['interfaces'][current_iface] = {
                'description': None,
                'switchport_mode': None,
                'access_vlan': None,
                'trunk_vlans': None,
                'ip_address': None,
                'ip_subnet': None,
                'no_shutdown': False,
            }
            continue

        if current_iface is None:
            # Global commands
            if low == 'ip routing':
                result['ip_routing'] = True
            m = re.match(r'ip\s+route\s+(\S+)\s+(\S+)\s+(\S+)', low)
            if m:
                result['routes'].append({
                    'dest': m.group(1), 'mask': m.group(2), 'gw': m.group(3),
                })
            continue

        iface = result['interfaces'][current_iface]

        if low == 'exit' or low == 'end':
            current_iface = None
            continue

        m = re.match(r'description\s+(.+)', raw.strip())
        if m:
            iface['description'] = m.group(1)
            continue

        if 'switchport mode access' in low:
            iface['switchport_mode'] = 'access'
            continue
        if 'switchport mode trunk' in low:
            iface['switchport_mode'] = 'trunk'
            continue
        if 'no switchport' in low:
            iface['switchport_mode'] = 'routed'
            continue

        m = re.match(r'switchport access vlan\s+(\d+)', low)
        if m:
            iface['access_vlan'] = int(m.group(1))
            continue

        m = re.match(r'switchport trunk allowed vlan\s+(.+)', low)
        if m:
            iface['trunk_vlans'] = m.group(1)
            continue

        m = re.match(r'ip\s+address\s+(\S+)\s+(\S+)', low)
        if m:
            iface['ip_address'] = m.group(1)
            iface['ip_subnet'] = m.group(2)
            continue

        if low == 'no shutdown':
            iface['no_shutdown'] = True
            continue

    return result


def _port_type_to_iface_prefix(port_type: str) -> str | None:
    """Map a PORT <TYPE> value to an IOS interface name prefix."""
    mapping = {
        'eCopperFastEthernet': 'FastEthernet',
        'eFiberFastEthernet': 'FastEthernet',
        'eCopperGigabitEthernet': 'GigabitEthernet',
        'eFiberGigabitEthernet': 'GigabitEthernet',
        'eCopperTenGigabitEthernet': 'TenGigabitEthernet',
        'eFiberTenGigabitEthernet': 'TenGigabitEthernet',
        'eCopperEthernet': 'Ethernet',
        'eSerial': 'Serial',
        'eSmartSerial': 'Serial',
    }
    return mapping.get(port_type)


def _enrich_pkt_xml(xml_bytes: bytes, devices: list) -> bytes:
    """Post-process decoded .pkt XML to add structured elements from IOS config.

    Adds:
      - VLAN entries to <ENGINE><VLANS> (parsed from `vlan <id>` / `name ...` commands)
      - Port <DESCRIPTION> (parsed from `description ...` commands)
    Re-encodes and returns the updated packet bytes.
    """
    from pkt_core import encode_bytes

    text = xml_bytes.decode('utf-8', 'replace') if isinstance(xml_bytes, (bytes, bytearray)) else xml_bytes
    root = ET.fromstring(text)

    dev_by_name = {d.name: d for d in devices}

    for dev in root.iter('DEVICE'):
        eng = dev.find('ENGINE')
        if eng is None:
            continue
        name = eng.findtext('NAME')
        d = dev_by_name.get(name)
        if d is None or not d.ios_config:
            continue

        parsed = _parse_ios_config(d.ios_config)

        # --- Add VLANs to <VLANS> database ---
        vlan_els = eng.find('VLANS')
        if vlan_els is None and parsed['vlans']:
            vlan_els = ET.SubElement(eng, 'VLANS')
        if vlan_els is not None:
            existing_numbers = set()
            for v in vlan_els.findall('VLAN'):
                num = v.attrib.get('number')
                if num:
                    existing_numbers.add(int(num))
            for vid, vname in sorted(parsed['vlans'].items()):
                if vid in existing_numbers:
                    continue
                v_el = ET.SubElement(vlan_els, 'VLAN')
                v_el.attrib['number'] = str(vid)
                v_el.attrib['rspan'] = '0'
                v_el.attrib['name'] = vname or f'VLAN{vid}'

        # --- Set port descriptions from config ---
        # Map PORT elements to interface names by type + order
        port_els = list(dev.iter('PORT'))
        # Count ports by type to handle multiple ports of same type
        type_counters: dict[str, int] = {}
        for port in port_els:
            ptype = port.findtext('TYPE') or ''
            prefix = _port_type_to_iface_prefix(ptype)
            if prefix is None:
                continue
            type_counters[prefix] = type_counters.get(prefix, 0) + 1
            # Find matching interface in config: Nth port of this type -> Nth configured interface
            iface_candidates = [
                (iface_name, iface_cfg)
                for iface_name, iface_cfg in parsed['interfaces'].items()
                if iface_name.startswith(prefix.lower())
            ]
            # Sort by interface number for stable matching
            def iface_num(name):
                m = re.search(r'(\d+)(?:/(\d+))?(?:/(\d+))?$', name)
                if m:
                    return (int(m.group(1)), int(m.group(2) or 0), int(m.group(3) or 0))
                return (0, 0, 0)
            iface_candidates.sort(key=lambda x: iface_num(x[0]))

            idx = type_counters[prefix] - 1
            if idx < len(iface_candidates):
                iface_name, iface_cfg = iface_candidates[idx]
                desc = iface_cfg.get('description')
                if desc:
                    desc_el = port.find('DESCRIPTION')
                    if desc_el is None:
                        desc_el = ET.SubElement(port, 'DESCRIPTION')
                    desc_el.text = desc

    # Re-encode
    updated_xml = ET.tostring(root, encoding='utf-8')
    return encode_bytes(updated_xml, 'pkt')


def _load_pkt_core():
    try:
        from pkt_core import Lab, decode_bytes
        from pkt_core.resources import load_device_templates
    except Exception as e:
        raise MissingToolkitDependency(
            "Missing dependency 'packet-tracer-pkt-format' (pkt_core). Install with: "
            "python -m pip install git+https://github.com/aacanadaa/packet-tracer-pkt-format.git"
        ) from e
    return Lab, decode_bytes, load_device_templates


def export_project(project_dir: str | Path, *, output_path: str | Path | None = None) -> dict:
    """Load, validate, map and encode a project into a binary Cisco Packet Tracer .pkt."""
    Lab, decode_bytes, load_device_templates = _load_pkt_core()
    templates, _modules = load_device_templates()
    available_models = set(templates.keys())

    project = load_project(project_dir)

    # Resolve legacy aliases first so validator sees canonical template names.
    # Aliases are recorded and surfaced in the report (never silent).
    aliases_used: list[dict] = []
    seen_aliases: set[tuple[str, str]] = set()

    def note_alias(requested: str) -> None:
        resolved, note = resolve_model(requested, available_models, templates=templates)
        if note and (requested, resolved) not in seen_aliases:
            seen_aliases.add((requested, resolved))
            aliases_used.append({"requested": requested, "resolved": resolved, "note": note})
        return resolved

    for d in project['topology']['topology']['devices']:
        m = d.get('packetTracerModel') or d.get('hardwareModel')
        if m:
            d['packetTracerModel'] = note_alias(m)
    for c in list(project['cli'].get('configs', [])) + list(project['cli'].get('endpointConfigs', [])):
        m = c.get('packetTracerModel')
        if m:
            c['packetTracerModel'] = note_alias(m)

    idx = validate_project(
        project,
        available_models=available_models | set(MODEL_ALIASES.keys()),
        templates=templates,
    )
    devices, links, meta = build_mappings(idx)
    missing = [d.model for d in devices if d.model not in available_models]
    if missing:
        raise UnsupportedDeviceModel(
            "Unsupported Packet Tracer model(s): " + ", ".join(sorted(set(missing)))
        )
    custom = [d.model for d in devices if custom_model_name(templates[d.model])]
    if custom:
        raise UnsupportedDeviceModel(
            "Model(s) requiring version-specific Packet Tracer IoT custom-model assets: "
            + ", ".join(sorted(set(custom)))
        )

    lab = Lab()
    lab.prune_seed_devices()

    id_to_handle = {}
    for d in devices:
        try:
            handle = lab.add_device(
                d.model,
                d.name,
                d.x,
                d.y,
                ios_config=d.ios_config,
                pc_ip=d.pc_ip,
            )
        except Exception as e:
            msg = str(e)
            if 'port' in msg.lower() or 'interface' in msg.lower():
                raise MissingInterface(f"Device {d.name} ({d.model}): {msg}") from e
            raise PacketTracerEncodingError(f"Failed to add device {d.name} ({d.model}): {msg}") from e
        d.save_ref_id = str(handle)
        id_to_handle[d.device_id] = handle

    for l in links:
        a = id_to_handle.get(l.a_device_id)
        b = id_to_handle.get(l.b_device_id)
        if not a or not b:
            raise InvalidDeviceReference(f"Link {l.connection_id} references unknown device handle")
        if l.kind not in SUPPORTED_CABLE_KINDS:
            raise InvalidCableType(f"Unsupported cable kind '{l.kind}' for link {l.connection_id}")
        try:
            lab.link(a, l.a_interface, b, l.b_interface, kind=l.kind)
        except Exception as e:
            msg = str(e)
            if 'port' in msg.lower() or 'interface' in msg.lower() or 'not found' in msg.lower():
                raise MissingInterface(
                    f"Cannot connect {l.connection_id} ({l.a_interface} <-> {l.b_interface}): {msg}"
                ) from e
            raise PacketTracerEncodingError(f"Failed to create link {l.connection_id}: {msg}") from e

    _sanitize_lab(lab, devices, links)

    try:
        pkt_bytes = lab.to_bytes()
        container = decode_bytes(pkt_bytes)
        xml_bytes = container.xml

        # Enrich structured elements from IOS config (VLANs, port descriptions)
        enriched_pkt = _enrich_pkt_xml(xml_bytes, devices)
        container = decode_bytes(enriched_pkt)
        xml_bytes = container.xml
        pkt_bytes = enriched_pkt

        verification = verify_decoded_pkt(xml_bytes, devices, links)
    except PacketTracerIntegrityError:
        raise
    except Exception as e:
        raise PacketTracerIntegrityError(f"Generated .pkt failed decode/integrity check: {e}") from e

    report = {
        "ok": True,
        "project_name": meta.get('project_name'),
        "project_id": meta.get('project_id'),
        "project_dir": str(Path(project_dir)),
        "output_path": str(output_path) if output_path else None,
        "device_count": len(devices),
        "link_count": len(links),
        "devices": [
            {"id": d.device_id, "name": d.name, "model": d.model, "save_ref_id": d.save_ref_id}
            for d in devices
        ],
        "links": [
            {
                "id": l.connection_id,
                "cableType": l.cable_type,
                "a": f"{l.a_device_id}:{l.a_interface}",
                "b": f"{l.b_device_id}:{l.b_interface}",
            }
            for l in links
        ],
        "aliases_used": aliases_used,
        "pkt_bytes": len(pkt_bytes),
        "xml_bytes": len(xml_bytes) if isinstance(xml_bytes, (bytes, bytearray)) else None,
        "format_name": getattr(container, 'format_name', None),
        "root_tag": getattr(container, 'root_tag', None),
        "pt_version": verification.get("pt_version"),
        "structure_checks": verification,
        "validation": "decoded",
    }

    if output_path:
        out = Path(output_path)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_bytes(pkt_bytes)
        report['output_path'] = str(out)

    report['_bytes'] = pkt_bytes
    return report


def export_project_to_file(project_dir: str | Path, output_path: str | Path) -> dict:
    report = export_project(project_dir, output_path=output_path)
    return {k: v for k, v in report.items() if not k.startswith('_')}
