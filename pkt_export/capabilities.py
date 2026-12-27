"""Packet Tracer model / port / cable capability registry.

All capabilities are derived from the template library provided by the external
`pkt_core` package (installed at runtime), plus explicit naming rules for the
models used by Agentic Packet Tracer projects.  Nothing from the GPL toolkit is
copied into this repository.
"""
from __future__ import annotations

import re
from collections import Counter
from typing import Any

# Explicit, reported aliases for legacy datamodel names.
# Legacy project files are normalized by tools/normalize_project_models.py;
# keeping this map lets the exporter accept old exports with a visible notice.
MODEL_ALIASES: dict[str, str] = {
    "Catalyst 3560-24PS": "3560-24PS",
    "Catalyst 2960-24TT": "2960-24TT",
    "WAP-PT": "AccessPoint-PT",
    # IoT custom-model templates carry customModel="..." + PT-IOT-NM-1CFE assets,
    # which trigger Packet Tracer's "not compatible with the version of Packet
    # Tracer" error unless the matching IoT asset pack is installed.
    # Documented endpoint substitutions to a built-in PC-PT NIC template.
    "Webcam-PT": "PC-PT",
    "Webcam": "PC-PT",
    # No Printer-PT template exists in pkt_core: documented endpoint substitution.
    "Printer-PT": "PC-PT",
}

SUBSTITUTION_NOTES: dict[str, str] = {
    "Webcam-PT": " (no version-portable built-in Webcam template; exported as PC-PT endpoint)",
    "Webcam": " (IoT customModel asset incompatible with installed Packet Tracer versions; exported as PC-PT endpoint)",
    "Printer-PT": " (no Printer-PT template in pkt_core; exported as PC-PT endpoint)",
}

SUPPORTED_CABLES: dict[str, str] = {
    "Copper Straight-Through": "copper",
    "Copper Cross-Over": "crossover",
    "Straight-Through": "copper",
    "Cross-Over": "crossover",
}

_PORT_FAMILIES = {
    "eCopperTenGigabitEthernet": "TenGigabitEthernet",
    "eFiberTenGigabitEthernet": "TenGigabitEthernet",
    "eCopperGigabitEthernet": "GigabitEthernet",
    "eFiberGigabitEthernet": "GigabitEthernet",
    "eCopperFastEthernet": "FastEthernet",
    "eFiberFastEthernet": "FastEthernet",
    "eCopperEthernet": "Ethernet",
    "eSerial": "Serial",
    "eSmartSerial": "Serial",
}

_END_DEVICE_KINDS = frozenset({
    "Pc", "Server", "IpPhone", "AccessPoint", "MCUComponent",
    "Laptop", "TabletPC", "SmartPhone", "HomeVoIP",
})
_SWITCH_KINDS = frozenset({"Switch", "MultiLayerSwitch", "Hub"})


def _template_kind(template_xml: bytes) -> str:
    m = re.search(rb'<TYPE[^>]*model="[^"]*"[^>]*>([^<]*)</TYPE>', template_xml)
    return m.group(1).decode("utf-8", "replace").strip() if m else ""


def custom_model_name(template_xml: bytes) -> str | None:
    """Return the ``customModel`` asset name if this template needs a PT custom model."""
    m = re.search(rb'<TYPE[^>]*customModel="([^"]+)"', template_xml)
    return m.group(1).decode("utf-8", "replace").strip() if m else None


def portable_models(available_models: set[str], templates: dict[str, bytes]) -> set[str]:
    """Models whose templates do not depend on version-specific PT custom model assets."""
    return {m for m in available_models if m in templates and not custom_model_name(templates[m])}


def resolve_model(
    requested: str,
    available_models: set[str],
    *,
    templates: dict[str, bytes] | None = None,
) -> tuple[str, str | None]:
    """Return ``(canonical_model, alias_note_or_None)``.

    When ``templates`` is supplied, IoT ``customModel`` templates are not treated
    as directly portable; explicit documented aliases take precedence.
    """
    usable = portable_models(available_models, templates) if templates is not None else available_models
    if requested in usable:
        return requested, None
    alias = MODEL_ALIASES.get(requested)
    if alias and alias in usable:
        return alias, f"{requested} -> {alias}{SUBSTITUTION_NOTES.get(requested, '')}"
    return requested, None


def available_ports(model: str, templates: dict[str, bytes]) -> set[str] | None:
    """Return verified physical port names for ``model``, or None if unknown."""
    blk = templates.get(model)
    if blk is None:
        return None
    text = blk.decode("utf-8", "replace")
    kind = _template_kind(blk)
    counts = Counter(
        _PORT_FAMILIES[t]
        for t in re.findall(r"<PORT>\s*<TYPE>([^<]+)</TYPE>", text)
        if t in _PORT_FAMILIES
    )
    ports: set[str] = set()

    # Explicit rules for models whose IOS port numbering is not a simple counter.
    if model == "2911":
        return {f"GigabitEthernet0/{i}" for i in range(3)}
    if model == "1941":
        return {f"GigabitEthernet0/{i}" for i in range(2)}
    if model == "3650-24PS":
        return (
            {f"GigabitEthernet1/0/{i}" for i in range(1, 25)}
            | {f"GigabitEthernet1/1/{i}" for i in range(1, 5)}
        )

    if kind in _END_DEVICE_KINDS:
        for fam, n in counts.items():
            for i in range(n):
                ports.add(f"{fam}{i}")
        if model == "7960":
            ports.update({"PC", "Switch", "FastEthernet0/1", "FastEthernet0/2"})
        if model == "AccessPoint-PT":
            ports.add("Port 0")
        elif counts:
            ports.add("Port 0")
    elif kind in _SWITCH_KINDS:
        for fam, n in counts.items():
            for i in range(1, n + 1):
                ports.add(f"{fam}0/{i}")
    elif kind == "Router":
        for fam, n in counts.items():
            for i in range(n):
                ports.add(f"{fam}0/{i}")
    else:
        for fam, n in counts.items():
            for i in range(n):
                ports.add(f"{fam}{i}")
            ports.add("Port 0")
    return ports or None


def device_cable_class(device: dict[str, Any]) -> str:
    """PT copper cabling class: 'router', 'switch', or 'host' (NIC end device)."""
    dtype = (device.get("type") or "").lower()
    if dtype in ("router", "isp-router", "firewall"):
        return "router"
    if dtype in ("switch", "layer2-switch", "multilayer-switch", "hub"):
        return "switch"
    return "host"


def expected_cable_type(a: dict[str, Any], b: dict[str, Any]) -> str:
    """Return the cable type Packet Tracer 9 requires for the link to come up.

    Straight-through: unlike device classes (router-switch, switch-host).
    Cross-over: like classes (switch-switch, router-router, host-host) and
    router-to-host/server NIC.
    """
    ca, cb = device_cable_class(a), device_cable_class(b)
    if ca == cb or {ca, cb} == {"router", "host"}:
        return "Copper Cross-Over"
    return "Copper Straight-Through"
