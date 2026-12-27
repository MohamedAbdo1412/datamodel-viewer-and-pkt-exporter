"""Structural validation of a decoded .pkt document against the export mapping."""
from __future__ import annotations

import re
import xml.etree.ElementTree as ET

from .errors import PacketTracerIntegrityError

_XML10_INVALID = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\ud800-\udfff]")


def verify_decoded_pkt(xml_bytes: bytes, devices: list, links: list) -> dict:
    """Decode XML checks: SAVE_REF_IDs, names/models, workspace coords, links, configs.

    Raises PacketTracerIntegrityError on the first hard mismatch.
    """
    text = _XML10_INVALID.sub("", xml_bytes.decode("utf-8", "replace"))
    try:
        root = ET.fromstring(text)
    except ET.ParseError as exc:
        raise PacketTracerIntegrityError(f"Decoded .pkt XML is not well-formed: {exc}") from exc

    if root.tag != "PACKETTRACER5":
        raise PacketTracerIntegrityError(f"Unexpected .pkt root tag: {root.tag}")
    pt_version = (root.findtext("VERSION") or "").strip()

    found: dict[str, ET.Element] = {}
    for dev in root.iter("DEVICE"):
        eng = dev.find("ENGINE")
        if eng is None:
            continue
        sid = (eng.findtext("SAVE_REF_ID") or "").strip()
        if sid:
            if sid in found:
                raise PacketTracerIntegrityError(f"Duplicate SAVE_REF_ID in decoded .pkt: {sid}")
            found[sid] = dev

    expected_sids = {d.save_ref_id: d for d in devices}
    missing_sids = [sid for sid in expected_sids if sid not in found]
    extra_sids = [sid for sid in found if sid not in expected_sids]
    if missing_sids or extra_sids:
        raise PacketTracerIntegrityError(
            f"Device set mismatch in decoded .pkt (missing={missing_sids}, unexpected={extra_sids})"
        )

    for sid, d in expected_sids.items():
        eng = found[sid].find("ENGINE")
        name = (eng.findtext("NAME") or "").strip()
        model = (eng.find("TYPE").get("model") or "").strip() if eng.find("TYPE") is not None else ""
        if name != d.name:
            raise PacketTracerIntegrityError(
                f"Device {sid}: expected name '{d.name}', found '{name}'"
            )
        if model != d.model:
            raise PacketTracerIntegrityError(
                f"Device {d.name}: expected model '{d.model}', found '{model}'"
            )
        ws = found[sid].find("WORKSPACE/LOGICAL")
        x = int(ws.findtext("X") or -1) if ws is not None else -1
        y = int(ws.findtext("Y") or -1) if ws is not None else -1
        if (x, y) != (d.x, d.y):
            raise PacketTracerIntegrityError(
                f"Device {d.name}: expected logical position ({d.x}, {d.y}), found ({x}, {y})"
            )
        if d.ios_config:
            lines = [(ln.text or "").strip() for ln in eng.findall("RUNNINGCONFIG/LINE")]
            wanted = [ln.strip() for ln in d.ios_config if ln.strip()]
            if not wanted or not all(w in lines for w in wanted):
                raise PacketTracerIntegrityError(
                    f"Device {d.name}: IOS running-config lines missing from decoded .pkt"
                )
        if d.pc_ip:
            port = found[sid].find(".//PORT")
            ip, mask, gw = d.pc_ip
            if port is None or (port.findtext("IP"), port.findtext("SUBNET")) != (ip, mask):
                raise PacketTracerIntegrityError(
                    f"Device {d.name}: endpoint IP/subnet missing from decoded NIC"
                )
            if (eng.findtext("GATEWAY") or "").strip() != gw:
                raise PacketTracerIntegrityError(
                    f"Device {d.name}: endpoint default gateway missing from decoded .pkt"
                )

    by_device_id = {d.device_id: d.save_ref_id for d in devices}
    found_links = []
    for link in root.findall(".//LINKS/LINK"):
        cab = link.find("CABLE")
        if cab is None:
            continue
        port_els = cab.findall("PORT")
        found_links.append(
            (
                (cab.findtext("FROM") or "").strip(),
                (port_els[0].text or "").strip() if port_els else "",
                (cab.findtext("TO") or "").strip(),
                (port_els[1].text or "").strip() if len(port_els) > 1 else "",
                (cab.findtext("TYPE") or "").strip(),
            )
        )

    expected_links = []
    for l in links:
        a_sid = by_device_id[l.a_device_id]
        b_sid = by_device_id[l.b_device_id]
        cable_tag = "eCrossOver" if l.kind == "crossover" else "eStraightThrough"
        expected_links.append((a_sid, l.a_interface, b_sid, l.b_interface, cable_tag))

    if len(found_links) != len(expected_links):
        raise PacketTracerIntegrityError(
            f"Link count mismatch in decoded .pkt: expected {len(expected_links)}, found {len(found_links)}"
        )
    for want in expected_links:
        if want not in found_links:
            raise PacketTracerIntegrityError(
                f"Link missing or malformed in decoded .pkt: {want[0]}:{want[1]} <-> {want[2]}:{want[3]} ({want[4]})"
            )

    return {
        "pt_version": pt_version,
        "devices_verified": len(devices),
        "links_verified": len(links),
        "save_ref_ids_unique": True,
        "workspace_coords_verified": True,
        "configs_verified": True,
    }
