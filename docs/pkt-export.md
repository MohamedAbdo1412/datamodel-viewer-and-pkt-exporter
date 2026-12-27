# Packet Tracer (.pkt) Export — Agentic Packet Tracer

This feature exports the active Agentic Packet Tracer project (JSON datamodel) into a **real Cisco Packet Tracer `.pkt` binary**.

## What it does

- Reads the project datamodel (`project-metadata.json`, `topology.json`, `layout.json`, `cli.json`, `artifacts.json`).
- Validates devices, interfaces, links, cable types, layout references, and endpoint addressing.
- Maps datamodel devices to real Packet Tracer models and interfaces.
- Builds a Packet Tracer document using the external `pkt_core` Lab API (`packet-tracer-pkt-format`).
- Applies IOS `fullConfig` (from `cli.json`) to router/switch devices.
- Applies endpoint desktop IP settings (IP/mask/gateway) to PC/server devices.
- Saves a real binary `.pkt` file, then decodes it back for structural/integrity checks.

The export is generated from the selected project data (no hardcoded demo topology in the exporter).

## Architecture

```
project JSON files
  -> pkt_export/project_loader.py      (load + basic schema/file checks)
  -> pkt_export/capabilities.py        (model aliases, port catalog, cable rules)
  -> pkt_export/validator.py           (semantic + physical port + cable validation)
  -> pkt_export/mappers.py             (datamodel -> Packet Tracer mapping)
  -> pkt_export/exporter.py            (pkt_core Lab build + encode)
  -> pkt_export/export_validator.py    (decode: SAVE_REF_ID, ports, links, coords, configs)
  -> .pkt binary
```

UI integration:
- `index.html` adds an **Export to Cisco Packet Tracer (.pkt)** button.
- `app.js` calls local export API (`POST /api/export-pkt?project=<folder>`) and downloads the returned binary.
- `tools/pkt_export_server.py` serves the export API locally (reads only registered project folders).

CLI (single project or all registered projects):
```powershell
# Export by project id (source of truth, recommended)
py tools/export_pkt.py --project-id proj-cisco-enterprise-demo-001 --output exports/cisco-enterprise-network-demo.pkt --json

# Export by project name (fallback lookup)
py tools/export_pkt.py --project-id DataModel3 --output exports/cisco-enterprise-network-demo.pkt --json

# Export by folder path
py tools/export_pkt.py --project-dir DataModel3 --output exports/cisco-enterprise-network-demo.pkt --json

# Export all registered projects
py tools/export_pkt.py --all-projects
```

## Project Register (`project-register.json`)

`project-register.json` lists all projects shown in the website project switcher. Each entry is an object with a unique `id` (source of truth for all operations), a `name` (display label), and a `path` (filesystem location):

```json
{
  "schemaVersion": "1.0.0",
  "projects": [
    { "id": "proj-hospital-network-001", "name": "DataModel", "path": "DataModel" },
    { "id": "proj-cisco-enterprise-demo-001", "name": "DataModel3", "path": "DataModel3" },
    { "id": "proj-datamodel-run-001", "name": "DataModelRun", "path": "datamodels/DataModelRun" },
    { "id": "proj-university-campus-network-001", "name": "UniversityNetwork", "path": "UniversityNetwork" },
    { "id": "proj-hsrp-vpn-ospf-lab-001", "name": "HsrpVpnProject", "path": "HsrpVpnProject" }
  ]
}
```

- **`id`** — unique project identifier. This is the **source of truth** for all operations (export API, CLI `--project-id`, URL `?project=`, localStorage). The id never changes, even if the name or path changes.
- **`name`** — human-readable display label shown in the UI switcher.
- **`path`** — filesystem path to the project folder (relative to workspace root, or absolute). Edit this if you move a project folder; no code changes needed.

Old string entries (`"DataModel"`) and `{name, path}` objects without `id` are still supported for backward compatibility — the id defaults to the name, and the path defaults to the folder name.

### CLI usage by project id (recommended)

```powershell
# Export by project id (source of truth)
py tools/export_pkt.py --project-id proj-university-campus-network-001 --output exports/uni.pkt --json

# Export by project name (fallback lookup)
py tools/export_pkt.py --project-id UniversityNetwork --output exports/uni.pkt --json

# Export by folder path
py tools/export_pkt.py --project-dir UniversityNetwork --output exports/uni.pkt --json

# Export all registered projects
py tools/export_pkt.py --all-projects
```


## Dependency / licensing assessment (important)

The exporter uses the external Python toolkit:
- Repo: https://github.com/aacanadaa/packet-tracer-pkt-format
- Package: `packet-tracer-pkt-format` (`pkt_core`)
- License: **GPL-3.0-or-later** (per upstream LICENSE)

Implications:
- **Direct inclusion/vendoring/copying** of GPL toolkit source into this product would make the combined distributed work subject to GPLv3 obligations (source availability, license notices, copyleft terms for the combined work as applicable).
- **Using it as a separate local tool/process** (subprocess/service) reduces coupling, but it does **not automatically remove GPL obligations** for distribution. Legal obligations depend on how the software is distributed/combined/conveyed.
- For a future commercial/proprietary product, do not assume this dependency is safe without legal review.

Current project decision (technical):
- No GPL source is vendored into this repository.
- The exporter is an optional local integration that imports `pkt_core` at runtime and fails with a clear error if missing.
- The export layer is isolated (`pkt_export/` + local API/CLI) so it can be replaced by a clean-room or differently licensed implementation.

## Validation applied to all registered projects

`tests/test_pkt_export.py` loads, validates, exports and decodes every registered project:

| Project .pkt | Devices | Links | Status |
| --- | ---: | ---: | --- |
| `exports/hospital-enterprise-network.pkt` (`DataModel`) | 28 | 27 | strict validation + decoded structure checks passed |
| `exports/cisco-enterprise-network-demo.pkt` (`DataModel3`, also at repo root) | 5 | 4 | strict validation + decoded structure checks passed |
| `exports/university-campus-network.pkt` (`UniversityNetwork`) | 52 | 58 | strict validation + decoded structure checks passed |
| `exports/hsrp-vpn-ospf-lab.pkt` (`HsrpVpnProject`) | 11 | 12 | strict validation + decoded structure checks passed |

Datamodel fixes (`tools/normalize_project_models.py`, 24 `packetTracerModel` fields in `topology.json` + `cli.json`):
- `Catalyst 3560-24PS` -> `3560-24PS`, `Catalyst 2960-24TT` -> `2960-24TT` (`DataModel`).
- `WAP-PT` -> `AccessPoint-PT` (`DataModel`).
- `Webcam` -> `PC-PT` (`DataModel`, 2 fields for `CAM-LOBBY`). **Explicit substitution**: the `Webcam` template is an IoT `MCUComponent` with `customModel="Webcam"` + `PT-IOT-NM-1CFE` / `PT-IOT-CUSTOM-IO` / `IOE_CLIENT` assets. Packet Tracer rejected the hospital export with "not compatible with the version of Packet Tracer" because of this custom-model asset. `hardwareModel`/labels still show `Webcam-PT` and the original IP/mask/gateway and FastEthernet0 link are preserved on the `PC-PT` endpoint.
- `Printer-PT` -> `PC-PT` (`UniversityNetwork`, 2 devices). **Explicit substitution**: `pkt_core` has no `Printer-PT` template; `hardwareModel`/labels still show `Printer-PT`, and the exported endpoint uses `PC-PT` with the original IP/mask/gateway and FastEthernet0 link so connectivity is preserved.

`hardwareModel` and `layout.json modelLabel` were left intact; the UI display is unchanged.

### Upstream-compliant conversion fixes (per aacanadaa.github.io/packet-tracer-pkt-format)

The exporter now applies the following upstream-documented fixes to every generated `.pkt`:

| # | Upstream source | Problem | Fix |
|---|----------------|---------|-----|
| CAPABILITIES §6 | Load requirements: unique SAVE_REF_ID, unique MAC/BIA per port, valid PHYSICAL placement, every LINK endpoint resolves. Violations produce "not compatible with this version of Cisco Packet Tracer." | pkt_core `Lab` handles all four (unique save-ref-ids, `_assign_unique_macs`, seed physical workspace, link endpoint resolution). | Verified by `pkt info` AEAD tag verification + `decode_bytes()` structural checks on every export. |
| ENTERPRISE_PROBLEMS #9 | `AccessPoint-PT` template ships ports `POWER=false` — AP links come up dark. | Exporter powers on **every port of every end device** (non-router) before `to_bytes()` (ports have no `<NAME>` child, so they can't be matched to link ports by name; powering all end-device ports is the reliable scope). | Verified: 0 AP ports with `POWER=false` in any export (regression-tested). |
| ENTERPRISE_PROBLEMS #12 | Harvested templates carry leftover `<IP>`/`<SUBNET>`/`<PORT_GATEWAY>` on ports from donor saves. | Exporter clears all port IP/SUBNET/PORT_GATEWAY/PORT_DHCP_ENABLE before writing intended addressing. Router ports are then re-synced by pkt_core's `sync_router_ports()` from the IOS config. | Verified: no end-device port beyond the first carries a leftover IP (regression-tested). |
| ENTERPRISE_PROBLEMS #34 | Templates ship factory-default `STARTUPCONFIG` (e.g. default `cisco` enable secret). | pkt_core `add_device()` clears `STARTUPCONFIG` when `ios_config=` is provided. | Verified: no template residue startup config in any export. |
| POWER_INVESTIGATION | `add_device()` must write `<ENGINE><POWER>true</POWER>` explicitly; inheriting template text can leak `false` (e.g. `3650-24PS` template ships `false`). | pkt_core `add_device()` writes `<POWER>true</POWER>` for `power=True` (the default used by the exporter). | Verified: all devices carry `<POWER>true</POWER>`. |
| PT901_COMPATIBILITY #6 | `<RUNNINGCONFIG>` stops parsing at `<LINE>end</LINE>`; lines after it are silently dropped. | `normalize_ios_config()` stops at the first `end` line, so nothing is placed after it. | Verified: no config lines after `end` in any export. |
| PT901_COMPATIBILITY #3 | Outdated IoT templates (`customModel`) trigger "Update Devices?" / version-incompatibility prompts. | Validator rejects any template with non-empty `customModel`; exporter maps `Webcam`/`Webcam-PT` → `PC-PT` via explicit documented alias. | Verified: zero `customModel`/`PT-IOT-*`/`IOE_CLIENT`/`MCUComponent` elements in any export. |
| Datamodel→pkt enrichment | VLANs 10/20 exist only as text in `RUNNINGCONFIG`, not in the `<VLANS>` database — PT may not create them on load. | Post-encode XML enrichment parses IOS config and adds VLAN entries to `<ENGINE><VLANS>`, plus port `<DESCRIPTION>` from `description` commands. | Verified: VLANs 10/20 with names `USERS`/`SERVERS` present in `<VLANS>` for both switches; port descriptions set on all configured ports. |

The exporter/validator reject **any** template with a non-empty `customModel` attribute (all 74 IoT component templates in `pkt_core`), preventing version-specific PT asset packs from ever being emitted silently. Endpoint desktop IP settings are now applied to all endpoint types that define them (PC, Server, IP Phone `7960`, security camera, printer), not only PC/Server.

## Supported (current)

- Device models present in `pkt_core` template library and validated by this exporter path (including `2911`, `1941`, `2960-24TT`, `3560-24PS`, `3650-24PS`, `7960`, `PC-PT`, `Server-PT`, `AccessPoint-PT`).
- Physical interface name validation per model (derived from the `pkt_core` templates; e.g. `GigabitEthernet1/0/1..24` on `3650-24PS`, `FastEthernet0` on end devices, `Port 0` alias on `AccessPoint-PT`).
- Cable rules: Copper Straight-Through / Copper Cross-Over checked against PT 9 link-up rules (crossover for like classes and router-to-host; straight-through for router-to-switch and switch-to-host).
- IOS config application via `fullConfig` (session wrappers removed, stops at `end` before passing to pkt_core).
- Endpoint static IP config for PC/Server/IP Phone/camera/printer endpoints (IP, mask, gateway).
- Structural validation after encode: decode `PACKETTRACER5`, PT version, unique `SAVE_REF_ID`s, device names/models, logical workspace coordinates, every `<LINK>` endpoint/port/cable type, IOS running-config lines and endpoint IP/gateway.

## Upstream container verification (`pkt` CLI)

All generated files passed `pkt info` (twofish AEAD tag verification, format `pkt`, root `PACKETTRACER5`) and `pkt unpack` (XML, per-device IOS configs, topology graph) from `packet-tracer-pkt-format`:

| File | Devices | Links | IOS configs extracted |
| --- | ---: | ---: | ---: |
| `exports/hospital-enterprise-network.pkt` | 28 | 27 | 7 |
| `exports/cisco-enterprise-network-demo.pkt` | 5 | 4 | 3 |
| `exports/university-campus-network.pkt` | 52 | 58 | 20 |
| `exports/hsrp-vpn-ospf-lab.pkt` | 11 | 12 | (per-device configs extracted) |

All four exports contain **zero** `customModel` / `PT-IOT-*` / `IOE_CLIENT` / `MCUComponent` elements (regression-tested in `tests/test_pkt_export.py`).

Generated container version: `9.0.1.0858` (from the `pkt_core` template library).

## Known limitations

- Not all Packet Tracer models are supported; unsupported models fail with an explicit error.
- `Printer-PT` has no `pkt_core` template; its two `UniversityNetwork` devices export as `PC-PT` endpoints (documented above).
- No Packet Tracer 9.0.1 GUI-open verification was performed in this environment (no Packet Tracer installed). The generated files are **structurally decoded, AEAD-verified and validated**, not PT-GUI verified.
- Cable type is passed to `pkt_core` as `copper`/`crossover` and appears in decoded XML as `eStraightThrough`/`eCrossOver`; visual cable semantics should still be confirmed in real Packet Tracer.
- Advanced features (modules, serial/DCE clocking, ACL/NAT object semantics beyond IOS text, wireless, multi-server services) are not fully mapped yet.

## Manual test (Windows)

1. Install dependency (local dev only; review GPL implications first):
   ```powershell
   py -m pip install --user git+https://github.com/aacanadaa/packet-tracer-pkt-format.git
   ```
2. Start export API:
   ```powershell
   py tools/pkt_export_server.py
   ```
3. Serve UI:
   ```powershell
   py -m http.server 8000
   ```
4. Open `http://localhost:8000`, select **Cisco Enterprise Network Demo**.
5. Click **Export to Cisco Packet Tracer (.pkt)**.
6. Open downloaded `cisco-enterprise-network-demo.pkt` in Cisco Packet Tracer.
