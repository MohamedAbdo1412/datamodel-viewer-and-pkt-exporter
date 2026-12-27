import copy
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from pkt_core import decode_bytes
from pkt_core.resources import load_device_templates

from pkt_export.errors import ProjectValidationError
from pkt_export.exporter import export_project
from pkt_export.mappers import build_mappings
from pkt_export.project_loader import load_project
from pkt_export.validator import validate_project

TEMPLATES, _MODULES = load_device_templates()
MODELS = set(TEMPLATES.keys())
REGISTERED = ["DataModel", "DataModel3", "UniversityNetwork", "HsrpVpnProject"]


class TestPktExport(unittest.TestCase):
    def test_all_registered_projects_validate_strictly(self):
        for name in REGISTERED:
            with self.subTest(project=name):
                project = load_project(ROOT / name)
                # No aliases expected: all packetTracerModel fields are canonical.
                idx = validate_project(project, available_models=MODELS, templates=TEMPLATES)
                devices, links, meta = build_mappings(idx)
                self.assertGreater(len(devices), 0)
                self.assertGreater(len(links), 0)
                self.assertTrue(meta["project_name"])
                for d in devices:
                    self.assertIn(d.model, MODELS)
                    self.assertIsInstance(d.x, int)
                    self.assertIsInstance(d.y, int)

    def test_all_registered_projects_export_and_decode(self):
        for name in REGISTERED:
            with self.subTest(project=name):
                out = Path(tempfile.gettempdir()) / f"agentic-pt-test-{name}.pkt"
                report = export_project(ROOT / name, output_path=out)
                self.assertTrue(out.exists())
                data = out.read_bytes()
                self.assertGreater(len(data), 1000)
                self.assertNotEqual(data[:1], b"{")
                self.assertNotEqual(data[:1], b"<")
                self.assertNotEqual(data[:2], b"PK")
                self.assertEqual(report["root_tag"], "PACKETTRACER5")
                self.assertEqual(report["validation"], "decoded")
                self.assertEqual(report["aliases_used"], [])
                checks = report["structure_checks"]
                self.assertEqual(checks["devices_verified"], report["device_count"])
                self.assertEqual(checks["links_verified"], report["link_count"])
                self.assertTrue(checks["save_ref_ids_unique"])
                self.assertTrue(checks["workspace_coords_verified"])
                self.assertTrue(checks["configs_verified"])
                c = decode_bytes(data)
                self.assertIn(b"PACKETTRACER5", c.xml[:200])

    def test_demo_config_and_endpoint_details_survive(self):
        report = export_project(ROOT / "DataModel3")
        c = decode_bytes(report["_bytes"])
        xml = c.xml.decode("utf-8", "ignore")
        for s in [
            "R1", "CORE-SW1", "ACCESS-SW1", "PC1", "SERVER1",
            "2911", "3560-24PS", "2960-24TT", "PC-PT", "Server-PT",
            "GigabitEthernet0/0", "GigabitEthernet0/1", "GigabitEthernet0/2",
            "FastEthernet0/1", "Vlan10", "Vlan20",
            "192.168.10.10", "192.168.20.10", "10.0.0.1", "10.0.0.2",
            "ip route 0.0.0.0 0.0.0.0 10.0.0.1",
            "eCrossOver", "eStraightThrough",
        ]:
            with self.subTest(token=s):
                self.assertIn(s, xml)

    def test_unsupported_model_fails(self):
        project = load_project(ROOT / "DataModel3")
        project["topology"]["topology"]["devices"][0]["packetTracerModel"] = "NOPE-999"
        with self.assertRaises(ProjectValidationError):
            validate_project(project, available_models=MODELS, templates=TEMPLATES)

    def test_invalid_cable_fails(self):
        project = load_project(ROOT / "DataModel3")
        project["topology"]["topology"]["connections"][0]["cableType"] = "Fiber-Optic"
        with self.assertRaises(ProjectValidationError):
            validate_project(project, available_models=MODELS, templates=TEMPLATES)

    def test_wrong_cable_for_device_pair_fails(self):
        project = load_project(ROOT / "DataModel3")
        # LINK-003 is switch <-> PC: straight-through required; crossover won't come up.
        project["topology"]["topology"]["connections"][2]["cableType"] = "Copper Cross-Over"
        with self.assertRaisesRegex(ProjectValidationError, "will not come up"):
            validate_project(project, available_models=MODELS, templates=TEMPLATES)

    def test_nonexistent_physical_port_fails(self):
        project = load_project(ROOT / "DataModel3")
        # 2911 has only Gi0/0..Gi0/2; Fa0/9 does not exist.
        iface = next(
            i for d in project["topology"]["topology"]["devices"]
            if d["name"] == "R1" for i in d["interfaces"]
        )
        iface["name"] = "FastEthernet0/9"
        with self.assertRaisesRegex(ProjectValidationError, "does not exist"):
            validate_project(project, available_models=MODELS, templates=TEMPLATES)

    def test_missing_interface_reference_fails(self):
        project = load_project(ROOT / "DataModel3")
        project["topology"]["topology"]["connections"][0]["endpoints"][0]["interfaceId"] = "if-missing"
        with self.assertRaises(ProjectValidationError):
            validate_project(project, available_models=MODELS, templates=TEMPLATES)

    def test_legacy_alias_is_reported_not_silent(self):
        import shutil
        with tempfile.TemporaryDirectory() as tmp:
            pdir = Path(tmp) / "LegacyCopy"
            shutil.copytree(ROOT / "DataModel3", pdir)
            topo = pdir / "topology.json"
            data = topo.read_text(encoding="utf-8").replace('"3560-24PS"', '"Catalyst 3560-24PS"')
            topo.write_text(data, encoding="utf-8")
            report = export_project(pdir)
            aliases = report["aliases_used"]
            self.assertTrue(aliases)
            self.assertEqual(aliases[0]["requested"], "Catalyst 3560-24PS")
            self.assertEqual(aliases[0]["resolved"], "3560-24PS")

    def test_no_version_incompatible_custom_model_assets(self):
        """IoT customModel templates cause PT version-incompatibility errors."""
        for name in REGISTERED:
            with self.subTest(project=name):
                report = export_project(ROOT / name)
                xml = decode_bytes(report["_bytes"]).xml.decode("utf-8", "ignore")
                self.assertNotRegex(xml, r'customModel="[^"]+"')
                self.assertNotIn("PT-IOT-NM-1CFE", xml)
                self.assertNotIn("IOE_CLIENT", xml)
                self.assertNotIn("MCUComponent", xml)

    def test_custom_model_template_is_rejected_by_validator(self):
        project = load_project(ROOT / "DataModel3")
        project["topology"]["topology"]["devices"][4]["packetTracerModel"] = "Webcam"
        with self.assertRaisesRegex(ProjectValidationError, "custom-model asset"):
            validate_project(project, available_models=MODELS, templates=TEMPLATES)

    def test_legacy_webcam_alias_is_reported_as_pc_pt_substitution(self):
        import json
        import shutil
        with tempfile.TemporaryDirectory() as tmp:
            pdir = Path(tmp) / "OldHospital"
            shutil.copytree(ROOT / "DataModel", pdir)
            topo = pdir / "topology.json"
            data = json.loads(topo.read_text(encoding="utf-8"))
            dev = next(d for d in data["topology"]["devices"] if d["name"] == "CAM-LOBBY")
            dev["packetTracerModel"] = "Webcam"
            topo.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
            report = export_project(pdir)
            self.assertTrue(
                any(a["requested"] == "Webcam" and a["resolved"] == "PC-PT"
                    for a in report["aliases_used"]),
                report["aliases_used"],
            )

    def test_hospital_phone_and_camera_endpoint_ips_survive(self):
        report = export_project(ROOT / "DataModel")
        xml = decode_bytes(report["_bytes"]).xml.decode("utf-8", "ignore")
        for token in (
            "172.16.40.10", "172.16.40.11", "172.16.40.1",
            "172.16.70.10", "172.16.70.1",
        ):
            with self.subTest(token=token):
                self.assertIn(token, xml)

    def test_ap_ports_powered_on(self):
        """AccessPoint-PT template ships ports POWER=false; exporter must power them on."""
        report = export_project(ROOT / "DataModel")
        xml = decode_bytes(report["_bytes"]).xml.decode("utf-8", "ignore")
        # Every AccessPoint-PT device: all <PORT><POWER> must be "true".
        import xml.etree.ElementTree as ET
        root = ET.fromstring(xml)
        bad = []
        for dev in root.iter("DEVICE"):
            eng = dev.find("ENGINE")
            if eng is None:
                continue
            model = eng.find("TYPE").attrib.get("model") if eng.find("TYPE") is not None else ""
            if model != "AccessPoint-PT":
                continue
            for port in dev.iter("PORT"):
                if (port.findtext("POWER") or "") != "true":
                    bad.append(eng.findtext("NAME"))
        self.assertEqual(bad, [], f"AP ports not powered on: {bad}")

    def test_no_leftover_end_device_port_addresses(self):
        """End-device ports beyond the first must not carry template leftover IP addresses."""
        report = export_project(ROOT / "DataModel")
        xml = decode_bytes(report["_bytes"]).xml.decode("utf-8", "ignore")
        import xml.etree.ElementTree as ET
        root = ET.fromstring(xml)
        for dev in root.iter("DEVICE"):
            eng = dev.find("ENGINE")
            if eng is None:
                continue
            kind = (eng.find("TYPE").text or "").strip() if eng.find("TYPE") is not None else ""
            if kind.lower() == "router":
                continue  # sync_router_ports manages router port addressing
            name = eng.findtext("NAME")
            ports = list(dev.iter("PORT"))
            if len(ports) <= 1:
                continue
            # Only the first port should carry an IP (set via pc_ip); later ports are leftover.
            for i, port in enumerate(ports[1:], start=1):
                self.assertFalse(port.findtext("IP"),
                                 f"{name}: port[{i}] has leftover IP '{port.findtext('IP')}'")

    def test_runningconfig_stops_at_end(self):
        """No non-blank, non-comment line may follow <LINE>end</LINE> in RUNNINGCONFIG (PT901 #6)."""
        import xml.etree.ElementTree as ET
        for name in REGISTERED:
            with self.subTest(project=name):
                report = export_project(ROOT / name)
                xml = decode_bytes(report["_bytes"]).xml.decode("utf-8", "ignore")
                for dev in ET.fromstring(xml).iter("DEVICE"):
                    eng = dev.find("ENGINE")
                    if eng is None:
                        continue
                    rc = eng.find("RUNNINGCONFIG")
                    if rc is None:
                        continue
                    lines = [ln.text or "" for ln in rc.findall("LINE")]
                    end_idx = next((i for i, l in enumerate(lines) if l.strip() == "end"), None)
                    if end_idx is not None:
                        after = [l for l in lines[end_idx + 1:]
                                 if l.strip() and not l.strip().startswith("!")]
                        self.assertEqual(
                            after, [],
                            f"{eng.findtext('NAME')}: config lines after 'end': {after[:3]}")


if __name__ == "__main__":
    unittest.main()
