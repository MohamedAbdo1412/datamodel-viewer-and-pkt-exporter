from __future__ import annotations

from .capabilities import (
    SUPPORTED_CABLES,
    available_ports,
    custom_model_name,
    expected_cable_type,
)
from .errors import ProjectValidationError

ENDPOINT_TYPES = frozenset({
    "pc", "server", "endpoint", "host", "printer",
    "voip-phone", "security-camera", "wireless-ap", "access-point", "iot",
})
# Wireless APs are often layer-2 bridges with no desktop IP configuration.
REQUIRED_IP_ENDPOINT_TYPES = ENDPOINT_TYPES - {"wireless-ap", "access-point", "iot"}


def _index(project: dict):
    topo = project['topology']['topology']
    devices = topo.get('devices', [])
    connections = topo.get('connections', [])
    networks = topo.get('networks', [])
    vlans = topo.get('vlans', [])
    layout_nodes = {n['deviceId']: n for n in project['layout'].get('nodes', [])}
    cli_configs = {c['deviceId']: c for c in project['cli'].get('configs', [])}
    endpoint_cfgs = {c['deviceId']: c for c in project['cli'].get('endpointConfigs', [])}
    dev_by_id = {d['id']: d for d in devices}
    iface_by_id = {}
    for d in devices:
        for iface in d.get('interfaces', []):
            if iface['id'] in iface_by_id:
                raise ProjectValidationError(f"Duplicate interface id: {iface['id']}")
            iface_by_id[iface['id']] = (d, iface)
    return {
        'meta': project.get('project_metadata', {}).get('project', {}),
        'topo': topo,
        'devices': devices,
        'connections': connections,
        'networks': networks,
        'vlans': vlans,
        'layout_nodes': layout_nodes,
        'cli_configs': cli_configs,
        'endpoint_cfgs': endpoint_cfgs,
        'dev_by_id': dev_by_id,
        'iface_by_id': iface_by_id,
    }


def validate_project(
    project: dict,
    available_models: set[str] | None = None,
    *,
    templates: dict[str, bytes] | None = None,
) -> dict:
    """Validate an Agentic datamodel for .pkt export.

    When ``templates`` (the `pkt_core` model template map) is supplied, physical
    interface names are also checked against the real port catalog of each model
    and cable types are checked against Packet Tracer 9 cabling rules.
    """
    idx = _index(project)
    errors: list[str] = []

    def err(msg: str) -> None:
        errors.append(msg)

    meta = project.get('project_metadata', {})
    proj = meta.get('project', {})
    if not proj.get('id'):
        err('project-metadata.json: missing project.id')
    if not proj.get('name'):
        err('project-metadata.json: missing project.name')
    pid = proj.get('id')
    for key in ['topology', 'layout', 'cli', 'artifacts']:
        doc = project.get(key, {})
        if pid and doc.get('projectId') and doc.get('projectId') != pid:
            err(f"{key}.json projectId '{doc.get('projectId')}' does not match metadata '{pid}'")

    if not idx['devices']:
        err('topology has no devices')

    port_catalogs: dict[str, set[str] | None] = {}
    seen_names: set[str] = set()
    for d in idx['devices']:
        did = d.get('id')
        name = d.get('name')
        model = d.get('packetTracerModel') or d.get('hardwareModel')
        if not did:
            err('device missing id')
            continue
        if not name:
            err(f"device {did}: missing name")
        if name in seen_names:
            err(f"duplicate device name '{name}' (Packet Tracer names must be unique)")
        seen_names.add(name)
        if not model:
            err(f"device {did} ({name}): missing packetTracerModel/hardwareModel")
        else:
            resolved = model
            if available_models is not None and resolved not in available_models:
                err(f"device {did} ({name}): unsupported Packet Tracer model '{model}'")
            if templates is not None and resolved in templates:
                custom = custom_model_name(templates[resolved])
                if custom:
                    err(
                        f"device {did} ({name}): model '{resolved}' requires Packet Tracer "
                        f"IoT custom-model asset '{custom}' (PT-IOT-NM-1CFE), which causes "
                        "'not compatible with the version of Packet Tracer' on many installs; "
                        "use a built-in model or an explicit documented alias"
                    )
                if resolved not in port_catalogs:
                    port_catalogs[resolved] = available_ports(resolved, templates)
        # layout
        if did not in idx['layout_nodes']:
            err(f"device {did} ({name}): missing layout node")
        else:
            pos = idx['layout_nodes'][did].get('position', {})
            if not isinstance(pos.get('x'), (int, float)) or not isinstance(pos.get('y'), (int, float)):
                err(f"device {did} ({name}): layout position must have numeric x,y")
        # interfaces
        seen_if = set()
        for iface in d.get('interfaces', []):
            iname = iface.get('name')
            if not iface.get('id'):
                err(f"device {did}: interface missing id")
            if not iname:
                err(f"device {did}: interface missing name")
            if iname in seen_if:
                err(f"device {did} ({name}): duplicate interface name {iname}")
            seen_if.add(iname)
            if templates is not None and iface.get('kind') == 'physical' and model:
                catalog = port_catalogs.get(model)
                if catalog is None:
                    err(
                        f"device {did} ({name}, {resolved}): no verified port catalog for model; "
                        "cannot validate physical interface names"
                    )
                elif iname not in catalog:
                    err(
                        f"device {did} ({name}, {resolved}): physical interface '{iname}' does not exist "
                        f"on this Packet Tracer model (valid: {', '.join(sorted(catalog)[:12])}...)"
                    )
        # endpoint addressing
        dtype = d.get('type')
        if dtype in REQUIRED_IP_ENDPOINT_TYPES:
            has = did in idx['endpoint_cfgs'] or d.get('endpointConfig')
            if not has:
                has_iface = any(
                    (iface.get('addressing') or {}).get('ipv4')
                    for iface in d.get('interfaces', [])
                )
                if not has_iface:
                    err(f"endpoint device {did} ({name}): missing endpoint IP configuration")

    # connections
    used_ifaces: dict[str, str] = {}
    for c in idx['connections']:
        cid = c.get('id')
        ctype = c.get('cableType') or c.get('type')
        if ctype not in SUPPORTED_CABLES:
            err(
                f"connection {cid}: unsupported cable type '{ctype}' "
                f"(supported: {', '.join(SUPPORTED_CABLES)})"
            )
        eps = c.get('endpoints', [])
        if len(eps) != 2:
            err(f"connection {cid}: must have exactly 2 endpoints")
            continue
        resolved = []
        for ep in eps:
            edid = ep.get('deviceId')
            ifid = ep.get('interfaceId')
            if edid not in idx['dev_by_id']:
                err(f"connection {cid}: unknown deviceId '{edid}'")
                continue
            if ifid not in idx['iface_by_id']:
                err(f"connection {cid}: unknown interfaceId '{ifid}'")
                continue
            owner, iface = idx['iface_by_id'][ifid]
            if owner['id'] != edid:
                err(f"connection {cid}: interface {ifid} belongs to {owner['id']} not {edid}")
            if ifid in used_ifaces:
                err(
                    f"connection {cid}: interface {ifid} "
                    f"({owner.get('name')}.{iface.get('name')}) already used by {used_ifaces[ifid]}"
                )
            used_ifaces[ifid] = cid
            resolved.append((owner, iface))
        if len(resolved) == 2 and ctype in SUPPORTED_CABLES:
            a, b = resolved[0][0], resolved[1][0]
            want = expected_cable_type(a, b)
            canonical = "Copper Cross-Over" if want == "Copper Cross-Over" else "Copper Straight-Through"
            if ctype != canonical:
                err(
                    f"connection {cid} ({a.get('name')} <-> {b.get('name')}): "
                    f"cableType '{ctype}' will not come up in Packet Tracer 9; use '{canonical}'"
                )

    # endpoint IP sanity
    for d in idx['devices']:
        if d.get('type') in ENDPOINT_TYPES:
            ep = idx['endpoint_cfgs'].get(d['id'])
            if ep:
                dc = ep.get('desktopConfig', {})
                ip = dc.get('ipAddress')
                mask = dc.get('subnetMask')
                gw = dc.get('defaultGateway')
                if not (ip and mask and gw):
                    err(
                        f"endpoint {d['id']} ({d.get('name')}): "
                        "desktopConfig must include ipAddress, subnetMask, defaultGateway"
                    )

    if errors:
        raise ProjectValidationError("Project validation failed:\n- " + "\n- ".join(errors))
    return idx
