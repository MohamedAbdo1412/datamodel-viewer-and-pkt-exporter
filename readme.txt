How to use

1. Install exporter dependency (local dev; review GPL implications first):

py -m pip install --user git+https://github.com/aacanadaa/packet-tracer-pkt-format.git

2. Start export API:

py tools/pkt_export_server.py

3. Serve the UI:

py -m http.server 8000

4. Open http://localhost:8000, load Cisco Enterprise Network Demo (DataModel3), click Export to Cisco Packet Tracer (.pkt).

CLI alternative:

py tools/export_pkt.py --project-dir DataModel3 --output exports/cisco-enterprise-network-demo.pkt --json