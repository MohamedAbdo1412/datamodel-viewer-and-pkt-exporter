/**
 * Agentic Packet Tracer - Network Architecture Workspace
 * -------------------------------------------------------
 * Reads the project registry and datamodel JSON files and renders:
 * - Project switcher + header (project-register.json + project-metadata.json)
 * - Network topology (topology.json + layout.json)
 * - Device inspector + CLI viewer (topology.json + cli.json)
 * - Artifact summary (artifacts.json)
 *
 * project-register.json is the single place to register/unregister/reorder projects.
 * The JSON files are the source of truth. No project list, topology, or CLI data is hardcoded.
 */

// Project registry. project-register.json lists project folder names in switcher order:
//   { "projects": ["DataModel", "DataModel2"] }
// Each registered folder must contain project-metadata.json, topology.json, layout.json,
// cli.json, and artifacts.json.
const REGISTER_PATH = './project-register.json';
const REQUIRED_PROJECT_FILES = ['topology.json', 'layout.json', 'cli.json', 'artifacts.json'];
const PROJECT_STORAGE_KEY = 'apt.activeProject';
const projectDataCache = new Map();
const projectRegistry = {
  entries: [], // ordered: { key (folder), dir, label, description, type, status, projectId, metadata, order }
  byKey: new Map(),
};

function findProjectEntry(key) {
  if (!key) return null;
  const exact = projectRegistry.byKey.get(key);
  if (exact) return exact;
  const lower = String(key).toLowerCase();
  return projectRegistry.entries.find((e) => e.id.toLowerCase() === lower) || null;
}

// ---------- Device icons (local Packet Tracer-style SVGs from src/icons/) ----------
// Logical device type -> icon asset + natural viewBox dimensions (used for consistent scaling).
const DEVICE_ICONS = {
  'router':            { src: './src/icons/router.svg',           w: 60, h: 41, label: 'Router' },
  'multilayer-switch': { src: './src/icons/layer-3-switch.svg',   w: 49, h: 49, label: 'Multilayer Switch' },
  'layer2-switch':     { src: './src/icons/switch.svg',           w: 77, h: 39, label: 'Layer 2 Switch' },
  'pc':                { src: './src/icons/pc.svg',              w: 59, h: 53, label: 'PC' },
  'server':            { src: './src/icons/unity-server.svg',    w: 38, h: 53, label: 'Server' },
  'voip-phone':        { src: './src/icons/voip-phone.svg',      w: 44, h: 52, label: 'IP Phone' },
  'wireless-ap':       { src: './src/icons/wireless-ap.svg',     w: 60, h: 46, label: 'Wireless AP' },
  'security-camera':   { src: './src/icons/security-camera.svg', w: 60, h: 42, label: 'Security Camera' },
  // Back-compat aliases
  'l3-switch':         { src: './src/icons/layer-3-switch.svg',   w: 49, h: 49, label: 'Multilayer Switch' },
  'l2-switch':         { src: './src/icons/switch.svg',           w: 77, h: 39, label: 'Layer 2 Switch' },
};

const DEFAULT_ICON = { src: './src/icons/switch.svg', w: 77, h: 39, label: 'Device' };

// Fit an icon into a max box while preserving its aspect ratio, centered at (centerX, centerY).
function getIconBox(type, centerX, centerY, maxW, maxH) {
  const def = DEVICE_ICONS[type] || DEFAULT_ICON;
  const scale = Math.min(maxW / def.w, maxH / def.h);
  const w = def.w * scale;
  const h = def.h * scale;
  return { x: centerX - w / 2, y: centerY - h / 2, width: w, height: h, src: def.src };
}

// ---------- State ----------
const state = {
  activeProject: null,
  data: {
    metadata: null,
    topology: null,
    layout: null,
    cli: null,
    artifacts: null,
  },
  index: {
    devicesById: new Map(),
    nodesByDeviceId: new Map(),
    connectionsById: new Map(),
    cliByDeviceId: new Map(),
    endpointByDeviceId: new Map(),
    networksById: new Map(),
    vlansById: new Map(),
    interfacesById: new Map(), // interfaceId -> { iface, device }
  },
  ui: {
    selectedDeviceId: null,
    zoom: 1,
    panX: 0,
    panY: 0,
    isPanning: false,
    panStart: null,
    didPan: false,
    cliTab: 'running', // 'running' | 'verification'
  },
};

// ---------- DOM ----------
const PKT_EXPORT_API = window.PKT_EXPORT_API || (() => {
  if (location.protocol === 'file:') return 'http://127.0.0.1:8765';
  // When UI is served by static server (e.g. :8000), exporter API runs on :8765.
  if ((location.hostname === 'localhost' || location.hostname === '127.0.0.1') && location.port && location.port !== '8765') {
    return `${location.protocol}//${location.hostname}:8765`;
  }
  return '';
})();

const el = {
  projectSwitcher: document.getElementById('projectSwitcher'),
  projectSwitcherBtn: document.getElementById('projectSwitcherBtn'),
  projectSwitcherMenu: document.getElementById('projectSwitcherMenu'),
  exportPktBtn: document.getElementById('exportPktBtn'),
  exportPktBtnText: document.getElementById('exportPktBtnText'),
  exportPktStatus: document.getElementById('exportPktStatus'),
  toast: document.getElementById('toast'),
  projectName: document.getElementById('projectName'),
  projectTypePill: document.getElementById('projectTypePill'),
  projectTypeText: document.getElementById('projectTypeText'),
  projectStatusPill: document.getElementById('projectStatusPill'),
  projectStatusText: document.getElementById('projectStatusText'),
  statusDot: document.getElementById('statusDot'),
  topologySubtitle: document.getElementById('topologySubtitle'),
  canvasViewport: document.getElementById('canvasViewport'),
  canvas: document.getElementById('networkCanvas'),
  canvasRoot: document.getElementById('canvasRoot'),
  connectionsLayer: document.getElementById('connectionsLayer'),
  nodesLayer: document.getElementById('nodesLayer'),
  zoomLabel: document.getElementById('zoomLabel'),
  zoomInBtn: document.getElementById('zoomInBtn'),
  zoomOutBtn: document.getElementById('zoomOutBtn'),
  fitBtn: document.getElementById('fitBtn'),
  inspectorPanel: document.getElementById('inspectorPanel'),
  inspectorEmpty: document.getElementById('inspectorEmpty'),
  inspectorContent: document.getElementById('inspectorContent'),
  projectSummaryMini: document.getElementById('projectSummaryMini'),
  closeInspectorBtn: document.getElementById('closeInspectorBtn'),
  inspectorDeviceIcon: document.getElementById('inspectorDeviceIcon'),
  inspectorName: document.getElementById('inspectorName'),
  inspectorType: document.getElementById('inspectorType'),
  inspectorId: document.getElementById('inspectorId'),
  detailGrid: document.getElementById('detailGrid'),
  deviceDescription: document.getElementById('deviceDescription'),
  interfaceList: document.getElementById('interfaceList'),
  interfaceCount: document.getElementById('interfaceCount'),
  configSummary: document.getElementById('configSummary'),
  cliSection: document.getElementById('cliSection'),
  cliSectionTitle: document.getElementById('cliSectionTitle'),
  cliNotice: document.getElementById('cliNotice'),
  cliNoticeText: document.getElementById('cliNoticeText'),
  cliSource: document.getElementById('cliSource'),
  cliEmpty: document.getElementById('cliEmpty'),
  cliCodeWrap: document.getElementById('cliCodeWrap'),
  cliCodeContent: document.getElementById('cliCodeContent'),
  copyCliBtn: document.getElementById('copyCliBtn'),
  copyCliBtnText: document.getElementById('copyCliBtnText'),
  cliTabRunning: document.getElementById('cliTabRunning'),
  cliTabVerification: document.getElementById('cliTabVerification'),
  endpointSection: document.getElementById('endpointSection'),
  endpointConfigBody: document.getElementById('endpointConfigBody'),
  endpointCmdBody: document.getElementById('endpointCmdBody'),
  artifactSummary: document.getElementById('artifactSummary'),
  loadError: document.getElementById('loadError'),
  loadErrorMsg: document.getElementById('loadErrorMsg'),
};

// ---------- Utilities ----------
function escapeHtml(value) {
  return String(value ?? '')
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#39;');
}

function prettyType(type) {
  const map = {
    'router': 'Router',
    'multilayer-switch': 'Multilayer Switch',
    'layer2-switch': 'Layer 2 Switch',
    'l3-switch': 'Multilayer Switch',
    'l2-switch': 'Layer 2 Switch',
    'pc': 'PC',
    'server': 'Server',
    'voip-phone': 'IP Phone',
    'wireless-ap': 'Wireless AP',
    'security-camera': 'Security Camera',
    'isp-router': 'ISP Router',
    'end-device': 'End Device',
    'network-management': 'Management Station',
    'patient-monitor': 'Patient Monitor',
    'infusion-pump-terminal': 'Infusion Pump Terminal',
    'radiology-workstation': 'Radiology Workstation',
    'ehr-application-server': 'EHR Application Server',
    'database-server': 'Database Server',
    'pacs-imaging-server': 'PACS Imaging Server',
    'backup-server': 'Backup Server',
    'security-nvr': 'Security NVR',
    'dmz-web-server': 'DMZ Web Server',
    'dmz-vpn-server': 'DMZ VPN Server',
    'patient-wifi-client': 'Patient Wi-Fi Client',
  };
  if (map[type]) return map[type];
  return String(type || 'Device')
    .replace(/[-_]/g, ' ')
    .replace(/\b\w/g, (m) => m.toUpperCase());
}

function shortKind(kind) {
  const map = { physical: 'Physical', svi: 'SVI', loopback: 'Loopback', virtual: 'Virtual' };
  return map[kind] || (kind ? String(kind).toUpperCase() : 'Interface');
}

function formatCidr(ipv4) {
  if (!ipv4 || !ipv4.address) return null;
  const prefix = ipv4.prefixLength !== undefined && ipv4.prefixLength !== null ? `/${ipv4.prefixLength}` : '';
  return `${ipv4.address}${prefix}`;
}

function getPrimaryIp(device) {
  if (!device || !Array.isArray(device.interfaces)) return null;
  for (const iface of device.interfaces) {
    const cidr = formatCidr(iface.addressing?.ipv4);
    if (cidr) return cidr;
  }
  return null;
}

function getInterfaceAddressSummary(iface) {
  const ipv4 = iface.addressing?.ipv4;
  if (!ipv4) return null;
  const parts = [];
  const cidr = formatCidr(ipv4);
  if (cidr) parts.push(cidr);
  if (ipv4.defaultGateway) parts.push(`GW ${ipv4.defaultGateway}`);
  return parts.join(' · ');
}

function deviceById(id) { return state.index.devicesById.get(id) || null; }
function nodeByDeviceId(id) { return state.index.nodesByDeviceId.get(id) || null; }
function getCliForDevice(deviceId) { return state.index.cliByDeviceId.get(deviceId) || null; }
function getEndpointConfig(deviceId) { return state.index.endpointByDeviceId.get(deviceId) || null; }

const ENDPOINT_TYPES = new Set(['pc', 'server', 'voip-phone', 'wireless-ap', 'security-camera']);

function isEndpointDevice(device) {
  if (!device) return false;
  return ENDPOINT_TYPES.has(device.type) || Boolean(device.endpointConfig) || Boolean(getEndpointConfig(device.id));
}

function getDeviceModelLabel(device) {
  if (!device) return '';
  return device.hardwareModel || device.packetTracerModel || '';
}

function getEndpointPeerLabel(deviceId, iface) {
  const connId = iface.connectedTo?.connectionId;
  if (!connId) return null;
  const conn = state.index.connectionsById.get(connId);
  if (!conn) return null;
  const other = (conn.endpoints || []).find((ep) => !(ep.deviceId === deviceId && ep.interfaceId === iface.id));
  if (!other) return null;
  const otherDev = deviceById(other.deviceId);
  const otherIfaceEntry = state.index.interfacesById.get(other.interfaceId);
  const otherDevName = otherDev ? (otherDev.name || otherDev.id) : other.deviceId;
  const otherIfaceName = otherIfaceEntry?.iface?.name || other.interfaceId;
  return `${otherDevName} ${otherIfaceName}`;
}

function getVlanBadgeLabel(vlanId) {
  const v = state.index.vlansById.get(vlanId);
  if (!v) return vlanId || '-';
  return `VLAN ${v.vlanId} (${v.name})`;
}

function truncateMiddle(str, max) {
  const s = String(str || '');
  if (s.length <= max) return s;
  const half = Math.floor((max - 3) / 2);
  return s.slice(0, half) + '...' + s.slice(s.length - half);
}

// ---------- Data loading ----------
async function loadJson(path) {
  const res = await fetch(path, { cache: 'no-store' });
  if (!res.ok) {
    throw new Error(`Failed to load ${path} (${res.status} ${res.statusText})`);
  }
  // Read as text first so we can tolerate a UTF-8 BOM (some editors on Windows add one).
  // A BOM makes JSON.parse fail in browsers ("Unexpected token"), which would prevent the
  // whole datamodel from loading.
  const text = await res.text();
  const cleaned = text.replace(/^\uFEFF/, '');
  try {
    return JSON.parse(cleaned);
  } catch (err) {
    throw new Error(`Invalid JSON in ${path}: ${err && err.message ? err.message : String(err)}`);
  }
}

// ---------- Project registry (project-register.json) ----------
function normalizeFolderName(value) {
  if (typeof value !== 'string') return null;
  const folder = value.trim().replace(/\\/g, '/').replace(/^\.\/+/, '').replace(/^\/+|\/+$/g, '');
  if (!folder || folder.includes('..')) return null;
  return folder;
}

function applyMetadataToEntry(entry, metadata) {
  entry.metadata = metadata && metadata.project ? metadata : null;
  const proj = entry.metadata?.project || {};
  entry.label = proj.name || entry.id;
  entry.description = proj.description || '';
  entry.type = proj.type || '';
  entry.status = proj.status || '';
  entry.projectId = proj.id || '';
}

async function loadProjectRegister() {
  let register;
  try {
    register = await loadJson(REGISTER_PATH);
  } catch (err) {
    throw new Error(
      `Could not load project-register.json (${err && err.message ? err.message : err}). ` +
      'Create project-register.json with a "projects" array of project folder names.'
    );
  }

  const rawList = Array.isArray(register) ? register : register?.projects;
  if (!Array.isArray(rawList)) {
    throw new Error('project-register.json must contain a "projects" array of project folder names.');
  }

  const folders = [];
  for (const item of rawList) {
    let id = null;
    let name = null;
    let src = null;
    if (typeof item === 'string') {
      id = normalizeFolderName(item);
      name = id;
      src = id; // default: folder name is also the path
    } else if (item && typeof item === 'object') {
      id = normalizeFolderName(item.id || item.name || item.key);
      name = normalizeFolderName(item.name || item.id || item.key);
      src = normalizeFolderName(item.path || item.src || item.dir || item.name || item.id || item.key);
    }
    if (!id || !src) {
      if (typeof item === 'string' && item.trim()) console.warn(`Ignoring invalid project folder entry: ${item}`);
      continue;
    }
    if (folders.some(f => f.id === id)) {
      console.warn(`Ignoring duplicate project id entry: ${id}`);
      continue;
    }
    folders.push({ id, name, src });
  }
  if (!folders.length) {
    throw new Error('project-register.json does not list any valid project folders.');
  }

  // Read each project's metadata (for display name / type) in parallel.
  const entries = await Promise.all(folders.map(async ({ id, name, src }, index) => {
    const dir = `./${src}`;
    const entry = {
      id,
      key: id, // backward-compat alias
      name: name || id,
      dir,
      src,
      order: index,
      label: name || id,
      description: '',
      type: '',
      status: '',
      projectId: '',
      metadata: null,
    };
    try {
      const metadata = await loadJson(`${dir}/project-metadata.json`);
      applyMetadataToEntry(entry, metadata);
    } catch (err) {
      console.warn(`Registered project "${id}" has no readable project-metadata.json:`, err && err.message ? err.message : err);
    }
    return entry;
  }));

  projectRegistry.entries = entries;
  projectRegistry.byKey = new Map(entries.map((entry) => [entry.id, entry]));
  return entries;
}

async function loadProjectData(entry) {
  if (projectDataCache.has(entry.id)) return projectDataCache.get(entry.id);

  // Retry metadata if it was unavailable during registration.
  if (!entry.metadata) {
    const metadata = await loadJson(`${entry.dir}/project-metadata.json`);
    applyMetadataToEntry(entry, metadata);
  }

  const [topology, layout, cli, artifacts] = await Promise.all(
    REQUIRED_PROJECT_FILES.map((name) => loadJson(`${entry.dir}/${name}`))
  );
  const data = { metadata: entry.metadata, topology, layout, cli, artifacts };
  if (!data.topology?.topology?.devices) throw new Error(`${entry.id}/topology.json is missing topology.devices`);
  if (!Array.isArray(data.layout?.nodes)) throw new Error(`${entry.id}/layout.json is missing nodes`);
  if (!data.metadata?.project) throw new Error(`${entry.id}/project-metadata.json is missing project`);

  projectDataCache.set(entry.id, data);
  return data;
}

function getQueryParam(name) {
  const search = String(window.location?.search || '');
  const query = search.startsWith('?') ? search.slice(1) : search;
  for (const part of query.split('&')) {
    if (!part) continue;
    const [rawKey, rawValue = ''] = part.split('=');
    try {
      if (decodeURIComponent(rawKey) === name) return decodeURIComponent(rawValue.replace(/\+/g, ' '));
    } catch (_) { /* ignore malformed escapes */ }
  }
  return null;
}

function getInitialProjectKey() {
  // 1. ?project=<id> in the URL (shareable links)
  try {
    const qEntry = findProjectEntry(getQueryParam('project'));
    if (qEntry) return qEntry.id;
  } catch (_) { /* ignore */ }
  // 2. Last project opened in this browser
  try {
    const saved = window.localStorage ? window.localStorage.getItem(PROJECT_STORAGE_KEY) : null;
    const sEntry = findProjectEntry(saved);
    if (sEntry) return sEntry.id;
  } catch (_) { /* ignore */ }
  // 3. First project in project-register.json
  return projectRegistry.entries[0]?.id || null;
}

function updateLocationForProject(key, { updateUrl = true } = {}) {
  try {
    if (updateUrl && window.history && typeof window.history.replaceState === 'function' && window.location && window.location.href) {
      const url = new URL(window.location.href);
      url.searchParams.set('project', key);
      window.history.replaceState({ project: key }, '', url.toString());
    }
  } catch (_) { /* ignore */ }
  try {
    if (window.localStorage) window.localStorage.setItem(PROJECT_STORAGE_KEY, key);
  } catch (_) { /* ignore */ }
}

// ---------- Indexing (ID-based lookups) ----------
function buildIndexes(data) {
  const devices = data.topology?.topology?.devices || [];
  const connections = data.topology?.topology?.connections || [];
  const networks = data.topology?.topology?.networks || [];
  const vlans = data.topology?.topology?.vlans || [];
  const nodes = data.layout?.nodes || [];
  const cliConfigs = data.cli?.configs || [];
  const endpointConfigs = data.cli?.endpointConfigs || [];

  state.index.devicesById = new Map(devices.map((d) => [d.id, d]));
  state.index.nodesByDeviceId = new Map(nodes.map((n) => [n.deviceId, n]));
  state.index.connectionsById = new Map(connections.map((c) => [c.id, c]));
  state.index.cliByDeviceId = new Map(cliConfigs.map((c) => [c.deviceId, c]));
  state.index.endpointByDeviceId = new Map(endpointConfigs.map((c) => [c.deviceId, c]));
  state.index.networksById = new Map(networks.map((n) => [n.id, n]));
  state.index.vlansById = new Map(vlans.map((v) => [v.id, v]));

  const ifaceMap = new Map();
  for (const device of devices) {
    for (const iface of (device.interfaces || [])) {
      ifaceMap.set(iface.id, { iface, device });
    }
  }
  state.index.interfacesById = ifaceMap;
}

// ---------- Header / project info ----------
function renderProjectHeader() {
  const meta = state.data.metadata;
  const project = meta?.project || {};
  const name = project.name || 'Untitled Project';
  el.projectName.textContent = name;
  document.title = `${name} - Agentic Packet Tracer`;

  // Demo/type pill
  const type = project.type || 'project';
  el.projectTypeText.textContent = type === 'demo' ? 'Demo Project' : prettyType(type);
  if (el.projectTypePill) el.projectTypePill.title = `Project type: ${prettyType(type)}`;

  // Status
  const status = project.status || 'unknown';
  el.projectStatusText.textContent = prettyType(status);
  el.statusDot.classList.toggle('ready', status === 'draft' || status === 'ready' || status === 'active' || status === 'generated');
  el.statusDot.classList.toggle('error', status === 'error' || status === 'invalid');

  // Subtitle / meta
  const topoFile = meta?.files?.topology || 'topology.json';
  const layoutFile = meta?.files?.layout || 'layout.json';
  el.topologySubtitle.textContent = `Rendered from ${topoFile} + ${layoutFile}`;

  // Mini summary in empty inspector
  const deviceCount = (state.data.topology?.topology?.devices || []).length;
  const connCount = (state.data.topology?.topology?.connections || []).length;
  const vlanCount = (state.data.topology?.topology?.vlans || []).length;
  const schemaVersion = meta?.schemaVersion || '-';
  el.projectSummaryMini.innerHTML = `
    <div class="meta-row"><span class="meta-k">Project ID</span><span class="meta-v">${escapeHtml(project.id || '—')}</span></div>
    <div class="meta-row"><span class="meta-k">Type</span><span class="meta-v">${escapeHtml(prettyType(type))}</span></div>
    <div class="meta-row"><span class="meta-k">Schema</span><span class="meta-v">${escapeHtml(schemaVersion)}</span></div>
    <div class="meta-row"><span class="meta-k">Devices</span><span class="meta-v">${deviceCount}</span></div>
    <div class="meta-row"><span class="meta-k">Connections</span><span class="meta-v">${connCount}</span></div>
    ${vlanCount ? `<div class="meta-row"><span class="meta-k">VLANs</span><span class="meta-v">${vlanCount}</span></div>` : ''}
  `;

  // Footer artifacts summary
  const artifacts = state.data.artifacts?.artifacts || [];
  const cliArtifacts = artifacts.filter((a) => a.type === 'cli-config').length;
  const endpointArtifacts = artifacts.filter((a) => a.type === 'endpoint-config').length;
  const reportArtifacts = artifacts.filter((a) => a.type === 'validation-report').length;
  const docArtifacts = artifacts.filter((a) => a.type === 'architecture-summary' || a.type === 'document').length;
  const parts = [`Artifacts: ${artifacts.length}`];
  if (cliArtifacts) parts.push(`${cliArtifacts} IOS`);
  if (endpointArtifacts) parts.push(`${endpointArtifacts} endpoint`);
  if (reportArtifacts) parts.push(`${reportArtifacts} report`);
  if (docArtifacts) parts.push(`${docArtifacts} summary`);
  el.artifactSummary.textContent = parts.join(' | ');
}

// ---------- Canvas rendering (SVG) ----------
// Only device icons + device name labels + port labels on wires are drawn on the canvas.
// Wires run center-to-center behind the icons (connectionsLayer precedes nodesLayer).
const ICON_MAX_W = 96;
const ICON_MAX_H = 64;
const LABEL_Y_OFFSET = 50; // device name baseline below icon center

function getNodeCenter(deviceId) {
  const node = nodeByDeviceId(deviceId);
  if (!node || !node.position) return null;
  return { x: Number(node.position.x) || 0, y: Number(node.position.y) || 0 };
}

function getIconBoxForDevice(device) {
  const center = getNodeCenter(device.id);
  if (!center) return null;
  return { ...getIconBox(device.type, center.x, center.y, ICON_MAX_W, ICON_MAX_H), center };
}

// Where the line from center -> target exits a box of given dimensions.
function intersectRect(center, target, width, height) {
  const dx = target.x - center.x;
  const dy = target.y - center.y;
  if (dx === 0 && dy === 0) return { x: center.x, y: center.y };
  const hw = width / 2;
  const hh = height / 2;
  const sx = dx === 0 ? Infinity : hw / Math.abs(dx);
  const sy = dy === 0 ? Infinity : hh / Math.abs(dy);
  const t = Math.min(sx, sy);
  return { x: center.x + dx * t, y: center.y + dy * t };
}

function rectsOverlap(a, b) {
  return a.x <= b.x + b.w && b.x <= a.x + a.w && a.y <= b.y + b.h && b.y <= a.y + a.h;
}

// Place a port label near the device icon, along its wire but offset to one side.
// Candidate positions on both sides and at several distances are scored against all wires
// and previously placed port labels, so dense switches keep labels readable.
function placePortLabel(iconBox, otherCenter, text, wires = [], portBoxes = []) {
  const center = iconBox.center;
  const dx = otherCenter.x - center.x;
  const dy = otherCenter.y - center.y;
  const len = Math.max(1, Math.hypot(dx, dy));
  const ux = dx / len;
  const uy = dy / len;
  const pad = 4;
  const exit = intersectRect(center, otherCenter, iconBox.width + pad * 2, iconBox.height + pad * 2);
  const w = Math.max(24, text.length * 6.2 + 6);
  const h = 13;
  const iconRect = {
    x: center.x - iconBox.width / 2,
    y: center.y - iconBox.height / 2,
    w: iconBox.width,
    h: iconBox.height,
  };

  // Candidate box centers with a small preference bonus.
  const raw = [];
  const add = (bx, by, bonus) => raw.push({ bx, by, bonus });

  if (Math.abs(ux) < 0.25) {
    // Near-vertical link: put the label beside the icon, on both sides and at a few distances.
    const preferredSide = dy > 0 ? -1 : 1; // left of icon for downward wires, right for upward wires
    for (const side of [preferredSide, -preferredSide]) {
      for (const extra of [0, 14, 28]) {
        for (const along of [0, 14, 28]) {
          const bx = center.x + side * (iconBox.width / 2 + 8 + w / 2 + extra);
          const by = exit.y + (dy > 0 ? 1 : -1) * (6 + along);
          add(bx, by, (side === preferredSide ? 4 : 0) + (extra === 0 ? 2 : 0) + (along === 0 ? 3 : along === 14 ? 1 : 0));
        }
      }
    }
  }

  // Diagonal / horizontal links (and extra options for vertical ones): offset perpendicular to the wire.
  const sides = [
    { px: -uy, py: ux, bonus: 2 },
    { px: uy, py: -ux, bonus: 0 },
  ];
  if (sides[0].py > 0) { sides[0].bonus = 0; sides[1].bonus = 2; } // prefer the side above the wire
  for (const s of sides) {
    for (const along of [4, 16, 30]) {
      for (const off of [16, 28]) {
        add(exit.x + ux * along + s.px * off, exit.y + uy * along + s.py * off,
          s.bonus + (along === 4 ? 3 : along === 16 ? 1 : 0) + (off === 16 ? 1 : 0));
      }
    }
  }

  let best = null;
  let bestScore = -Infinity;
  for (const cand of raw) {
    const box = { x: cand.bx - w / 2, y: cand.by - h / 2, w, h };
    if (rectsOverlap(box, iconRect)) continue;
    let clearance = Infinity;
    for (const s of wires) {
      clearance = Math.min(clearance, segRectDist(s[0], s[1], s[2], s[3], box));
    }
    for (const pb of portBoxes) {
      clearance = Math.min(clearance, rectsDist(box, pb));
    }
    const score = Math.min(clearance, 26) + cand.bonus;
    if (score > bestScore) {
      bestScore = score;
      best = { bx: cand.bx, box };
    }
  }

  // Fallback (should not happen): original fixed offset.
  if (!best) {
    let px = -uy;
    let py = ux;
    if (py > 0) { px = -px; py = -py; }
    const x = exit.x + ux * 12 + px * 16;
    const y = exit.y + uy * 12 + py * 16;
    return { x, y, text, box: { x: x - w / 2, y: y - 10, w, h } };
  }

  // Convert the box center to a text baseline anchor.
  return { x: best.bx, y: best.box.y + 11, text, box: best.box };
}

// ---------- Geometry helpers for wire-aware device label placement ----------
function pointSegDist(px, py, x1, y1, x2, y2) {
  const dx = x2 - x1;
  const dy = y2 - y1;
  const l2 = dx * dx + dy * dy;
  let t = l2 ? ((px - x1) * dx + (py - y1) * dy) / l2 : 0;
  t = Math.max(0, Math.min(1, t));
  return Math.hypot(px - (x1 + t * dx), py - (y1 + t * dy));
}

function pointRectDist(px, py, r) {
  const dx = Math.max(r.x - px, 0, px - (r.x + r.w));
  const dy = Math.max(r.y - py, 0, py - (r.y + r.h));
  return Math.hypot(dx, dy);
}

function segIntersectsRect(x1, y1, x2, y2, r) {
  // Liang-Barsky clipping
  let t0 = 0, t1 = 1;
  const dx = x2 - x1, dy = y2 - y1;
  const p = [-dx, dx, -dy, dy];
  const q = [x1 - r.x, r.x + r.w - x1, y1 - r.y, r.y + r.h - y1];
  for (let i = 0; i < 4; i++) {
    if (p[i] === 0) {
      if (q[i] < 0) return false;
    } else {
      const t = q[i] / p[i];
      if (p[i] < 0) { if (t > t1) return false; if (t > t0) t0 = t; }
      else { if (t < t0) return false; if (t < t1) t1 = t; }
    }
  }
  return true;
}

function segRectDist(x1, y1, x2, y2, r) {
  if (segIntersectsRect(x1, y1, x2, y2, r)) return 0;
  let min = Math.min(pointRectDist(x1, y1, r), pointRectDist(x2, y2, r));
  const corners = [
    [r.x, r.y], [r.x + r.w, r.y],
    [r.x, r.y + r.h], [r.x + r.w, r.y + r.h],
  ];
  for (const [cx, cy] of corners) {
    min = Math.min(min, pointSegDist(cx, cy, x1, y1, x2, y2));
  }
  return min;
}

function rectsDist(a, b) {
  if (a.x <= b.x + b.w && b.x <= a.x + a.w && a.y <= b.y + b.h && b.y <= a.y + a.h) return 0;
  let min = Infinity;
  for (const [px, py] of [[a.x, a.y], [a.x + a.w, a.y], [a.x, a.y + a.h], [a.x + a.w, a.y + a.h]]) {
    min = Math.min(min, pointRectDist(px, py, b));
  }
  for (const [px, py] of [[b.x, b.y], [b.x + b.w, b.y], [b.x, b.y + b.h], [b.x + b.w, b.y + b.h]]) {
    min = Math.min(min, pointRectDist(px, py, a));
  }
  return min;
}

// Choose the label anchor (x, baseline y) with the most clearance from wires, port labels,
// and already-placed device labels. Prefers below the icon when clear, otherwise picks the
// clearest side / above / diagonal / outer-ring position.
function chooseLabelPosition(iconBox, text, wires, portBoxes, labelBoxes = []) {
  const c = iconBox.center;
  const estW = Math.max(18, text.length * 7.4 + 6);
  const estH = 15;
  const hw = iconBox.width / 2;
  const hh = iconBox.height / 2;
  const gap = 8;
  const HALF_H = estH / 2;

  const rightX = hw + gap + estW / 2;
  const leftX = -(hw + gap + estW / 2);
  const belowY = hh + gap + HALF_H;
  const aboveY = -(hh + gap + HALF_H);

  // Candidate positions are box centers (cx, cy) with a small preference bonus.
  const candidates = [];
  const add = (cx, cy, bonus) => candidates.push({ cx, cy, bonus });

  // Primary ring
  add(c.x, c.y + belowY, 18);            // below
  add(c.x, c.y + aboveY, 8);             // above
  add(c.x + leftX, c.y, 2);              // left
  add(c.x + rightX, c.y, 2);             // right
  // Diagonal ring
  add(c.x - hw - 6 - estW / 2, c.y + belowY, 6); // below-left
  add(c.x + hw + 6 + estW / 2, c.y + belowY, 6); // below-right
  add(c.x - hw - 6 - estW / 2, c.y + aboveY, 4); // above-left
  add(c.x + hw + 6 + estW / 2, c.y + aboveY, 4); // above-right
  // Outer ring
  add(c.x, c.y + belowY + estH + 10, 2);         // below, further
  add(c.x, c.y + aboveY - estH - 10, 0);         // above, further
  add(c.x + leftX - estW / 2 - 10, c.y, -2);     // left, further
  add(c.x + rightX + estW / 2 + 10, c.y, -2);    // right, further
  add(c.x - hw - 10 - estW / 2, c.y + hh + gap + estH + 4, -2); // lower-left, further
  add(c.x + hw + 10 + estW / 2, c.y + hh + gap + estH + 4, -2); // lower-right, further
  add(c.x, c.y + belowY + (estH + 10) * 2, -4);  // well below

  let best = null;
  let bestScore = -Infinity;
  for (const cand of candidates) {
    const box = { x: cand.cx - estW / 2, y: cand.cy - HALF_H, w: estW, h: estH };
    let clearance = Infinity;
    for (const s of wires) {
      clearance = Math.min(clearance, segRectDist(s[0], s[1], s[2], s[3], box));
    }
    for (const pb of portBoxes) {
      clearance = Math.min(clearance, rectsDist(box, pb));
    }
    for (const lb of labelBoxes) {
      clearance = Math.min(clearance, rectsDist(box, lb));
    }
    const score = Math.min(clearance, 40) + cand.bonus;
    if (score > bestScore) {
      bestScore = score;
      best = { cx: cand.cx, cy: cand.cy };
    }
  }
  return { x: best.cx, y: best.cy + 3.5 };
}

function renderTopology() {
  const topology = state.data.topology?.topology;
  const devices = topology?.devices || [];
  const connections = topology?.connections || [];

  el.connectionsLayer.innerHTML = '';
  el.nodesLayer.innerHTML = '';

  const iconBoxes = new Map();
  for (const device of devices) {
    const box = getIconBoxForDevice(device);
    if (box) iconBoxes.set(device.id, box);
  }

  const wiresByDevice = new Map();
  for (const device of devices) wiresByDevice.set(device.id, []);
  const portBoxes = [];
  const allWires = [];

  // Pass 1a: compute wire geometry for every connection.
  const baseData = [];
  for (const conn of connections) {
    const endpoints = conn.endpoints || [];
    if (endpoints.length !== 2) continue;
    const [a, b] = endpoints;
    const boxA = iconBoxes.get(a.deviceId);
    const boxB = iconBoxes.get(b.deviceId);
    if (!boxA || !boxB) continue;

    const cA = boxA.center;
    const cB = boxB.center;
    const cable = String(conn.cableType || conn.type || '');
    const isCrossOver = /cross[\s-]*over/i.test(cable);

    allWires.push([cA.x, cA.y, cB.x, cB.y]);
    wiresByDevice.get(a.deviceId).push([cA.x, cA.y, cB.x, cB.y]);
    wiresByDevice.get(b.deviceId).push([cB.x, cB.y, cA.x, cA.y]);

    baseData.push({ conn, boxA, boxB, cA, cB, isCrossOver, a, b });
  }

  // Pass 1b: place port labels with wire-aware and port-label-aware scoring.
  const connData = [];
  for (const item of baseData) {
    const { conn, boxA, boxB, cA, cB, isCrossOver, a, b } = item;
    const ifaceA = state.index.interfacesById.get(a.interfaceId)?.iface;
    const ifaceB = state.index.interfacesById.get(b.interfaceId)?.iface;
    const nameA = ifaceA ? (ifaceA.label || ifaceA.name || a.interfaceId) : a.interfaceId;
    const nameB = ifaceB ? (ifaceB.label || ifaceB.name || b.interfaceId) : b.interfaceId;

    const posA = placePortLabel(boxA, cB, nameA, allWires, portBoxes);
    portBoxes.push(posA.box);
    const posB = placePortLabel(boxB, cA, nameB, allWires, portBoxes);
    portBoxes.push(posB.box);

    connData.push({ conn, cA, cB, isCrossOver, posA: { ...posA, text: nameA }, posB: { ...posB, text: nameB } });
  }

  // Pass 2: render connections first so they sit behind the device icons (z-order).
  for (const { conn, cA, cB, isCrossOver, posA, posB } of connData) {
    const g = document.createElementNS('http://www.w3.org/2000/svg', 'g');
    g.setAttribute('class', 'conn-group');
    g.dataset.connectionId = conn.id;
    g.dataset.deviceA = conn.endpoints[0].deviceId;
    g.dataset.deviceB = conn.endpoints[1].deviceId;

    // Center-to-center wire: hidden beneath the icon at both ends.
    const line = document.createElementNS('http://www.w3.org/2000/svg', 'line');
    line.setAttribute('class', `conn-line ${isCrossOver ? 'cable-cross-over' : 'cable-straight-through'}`);
    line.setAttribute('x1', cA.x);
    line.setAttribute('y1', cA.y);
    line.setAttribute('x2', cB.x);
    line.setAttribute('y2', cB.y);
    line.dataset.connectionId = conn.id;
    g.appendChild(line);

    // Only the connected port names are drawn next to the wire.
    for (const pos of [posA, posB]) {
      const t = document.createElementNS('http://www.w3.org/2000/svg', 'text');
      t.setAttribute('class', 'conn-endpoint-label');
      t.setAttribute('x', pos.x);
      t.setAttribute('y', pos.y);
      t.setAttribute('text-anchor', 'middle');
      t.textContent = pos.text;
      t.dataset.connectionId = conn.id;
      g.appendChild(t);
    }

    el.connectionsLayer.appendChild(g);
  }

  // Pass 3: render device nodes - icon + wire-free name label, no background shape.
  const labelBoxes = [];
  for (const device of devices) {
    const box = iconBoxes.get(device.id);
    if (!box) {
      console.warn('No layout position for device', device.id);
      continue;
    }
    const labelText = device.name || device.label || device.id;
    const labelPos = chooseLabelPosition(box, labelText, wiresByDevice.get(device.id) || [], portBoxes, labelBoxes);
    labelBoxes.push({
      x: labelPos.x - Math.max(18, labelText.length * 7.4 + 6) / 2,
      y: labelPos.y - 11,
      w: Math.max(18, labelText.length * 7.4 + 6),
      h: 15,
    });

    const g = document.createElementNS('http://www.w3.org/2000/svg', 'g');
    g.setAttribute('class', 'device-node');
    g.dataset.deviceId = device.id;
    g.setAttribute('tabindex', '0');
    g.setAttribute('role', 'button');
    g.setAttribute('aria-label', `${labelText}. Click to inspect.`);

    // Actual Packet Tracer device icon from src/icons/, scaled proportionally around layout center.
    const icon = document.createElementNS('http://www.w3.org/2000/svg', 'image');
    icon.setAttribute('class', 'node-device-icon');
    icon.setAttribute('href', box.src);
    icon.setAttributeNS('http://www.w3.org/1999/xlink', 'xlink:href', box.src);
    icon.setAttribute('x', box.x);
    icon.setAttribute('y', box.y);
    icon.setAttribute('width', box.width);
    icon.setAttribute('height', box.height);
    icon.setAttribute('preserveAspectRatio', 'xMidYMid meet');
    g.appendChild(icon);

    // Device name label, positioned clear of all wires and port labels.
    const name = document.createElementNS('http://www.w3.org/2000/svg', 'text');
    name.setAttribute('class', 'node-label');
    name.setAttribute('x', labelPos.x);
    name.setAttribute('y', labelPos.y);
    name.setAttribute('text-anchor', 'middle');
    name.textContent = labelText;
    g.appendChild(name);

    // Events (both icon and label are clickable; no invisible square hit box).
    g.addEventListener('click', (e) => {
      e.stopPropagation();
      if (state.ui.didPan) return;
      selectDevice(device.id);
    });
    g.addEventListener('keydown', (e) => {
      if (e.key === 'Enter' || e.key === ' ') {
        e.preventDefault();
        selectDevice(device.id);
      }
    });

    el.nodesLayer.appendChild(g);
  }

  applySelectionStyles();
}

function selectDevice(deviceId) {
  const device = deviceById(deviceId);
  if (!device) return;
  state.ui.selectedDeviceId = deviceId;
  state.ui.cliTab = 'running';
  applySelectionStyles();
  renderInspector(device);
}

function clearSelection() {
  state.ui.selectedDeviceId = null;
  applySelectionStyles();
  renderInspector(null);
}

function applySelectionStyles() {
  const selectedId = state.ui.selectedDeviceId;
  el.nodesLayer.querySelectorAll('.device-node').forEach((node) => {
    node.classList.toggle('selected', node.dataset.deviceId === selectedId);
  });

  el.connectionsLayer.querySelectorAll('.conn-group').forEach((g) => {
    const isActive = selectedId && (g.dataset.deviceA === selectedId || g.dataset.deviceB === selectedId);
    const isDimmed = selectedId && !isActive;
    g.querySelectorAll('.conn-line').forEach((line) => {
      line.classList.toggle('active', !!isActive);
      line.classList.toggle('dimmed', !!isDimmed);
    });
    g.querySelectorAll('.conn-endpoint-label').forEach((lbl) => {
      lbl.classList.toggle('active', !!isActive);
      lbl.style.opacity = isDimmed ? '0.25' : '';
    });
  });
}

function renderInspector(device) {
  if (!device) {
    el.inspectorEmpty.style.display = 'block';
    el.inspectorContent.style.display = 'none';
    return;
  }

  el.inspectorEmpty.style.display = 'none';
  el.inspectorContent.style.display = 'flex';

  const iconDef = DEVICE_ICONS[device.type] || DEFAULT_ICON;
  el.inspectorDeviceIcon.innerHTML = `<img class="device-icon-img" src="${escapeHtml(iconDef.src)}" alt="">`;

  el.inspectorName.textContent = device.name || device.label || device.id;
  el.inspectorType.textContent = prettyType(device.type);
  el.inspectorId.textContent = device.id;

  // Details: vendor and hardware model are stored separately from logical type.
  const details = [
    { label: 'Device Name', value: device.name || '-' },
    { label: 'Vendor', value: device.vendor || '-' },
    { label: 'Hardware Model', value: getDeviceModelLabel(device) || '-' },
    { label: 'Category', value: prettyType(device.type) },
    { label: 'Device ID', value: device.id || '-', mono: true },
    { label: 'Network Role', value: device.role ? prettyType(device.role) : '-' },
  ];
  const primaryIp = getPrimaryIp(device);
  if (primaryIp) details.push({ label: 'Primary IP', value: primaryIp, mono: true });
  const ifaceCount = (device.interfaces || []).length;
  details.push({ label: 'Interfaces', value: String(ifaceCount) });

  el.detailGrid.innerHTML = details.map((d) => `
    <div class="detail-item">
      <span class="detail-label">${escapeHtml(d.label)}</span>
      <span class="detail-value ${d.mono ? 'mono' : ''}" title="${escapeHtml(d.value)}">${escapeHtml(d.value)}</span>
    </div>
  `).join('');

  el.deviceDescription.textContent = device.description || '';
  el.deviceDescription.style.display = device.description ? 'block' : 'none';

  renderInterfaces(device);
  renderConfigSummary(device);
  renderCli(device);
  renderEndpointConfig(device);
}

function renderInterfaces(device) {
  const interfaces = device.interfaces || [];
  el.interfaceCount.textContent = String(interfaces.length);

  if (interfaces.length === 0) {
    el.interfaceList.innerHTML = '<div class="empty-note">No interfaces defined.</div>';
    return;
  }

  // Table layout: Interface | Type | Connected To | Role | Status (+ details row)
  const header = `
    <div class="iface-table">
      <div class="iface-row iface-row-head">
        <div class="iface-cell">Interface</div>
        <div class="iface-cell">Type</div>
        <div class="iface-cell">Connected To</div>
        <div class="iface-cell">Role / VLAN</div>
        <div class="iface-cell">Status</div>
      </div>
  `;

  const rows = interfaces.map((iface) => {
    const name = iface.label || iface.name || iface.id;
    const type = shortKind(iface.kind);
    const role = iface.mode ? prettyType(iface.mode) : '-';
    const status = iface.adminUp === false ? 'down' : 'up';
    const peer = getEndpointPeerLabel(device.id, iface) || '-';
    const ip = getInterfaceAddressSummary(iface);

    // VLAN info
    let vlanInfo = '';
    if (iface.vlan?.accessVlanId) {
      const v = state.index.vlansById.get(iface.vlan.accessVlanId);
      vlanInfo = v ? `VLAN ${v.vlanId} (${v.name}) access` : `Access ${iface.vlan.accessVlanId}`;
    } else if (Array.isArray(iface.vlan?.allowedVlanIds) && iface.vlan.allowedVlanIds.length) {
      const names = iface.vlan.allowedVlanIds.map((id) => {
        const v = state.index.vlansById.get(id); return v ? v.vlanId : id;
      });
      vlanInfo = `Trunk ${names.join(',')}`;
    } else if (iface.vlanId) {
      const v = state.index.vlansById.get(iface.vlanId);
      vlanInfo = v ? `SVI VLAN ${v.vlanId}` : iface.vlanId;
    }

    const detailParts = [];
    if (iface.name && iface.name !== name) detailParts.push(iface.name);
    if (ip) detailParts.push(`IP ${ip}`);
    if (iface.description) detailParts.push(iface.description);
    const detail = detailParts.join(' | ');

    return `
      <div class="iface-row">
        <div class="iface-cell iface-name" title="${escapeHtml(iface.name || name)}">
          <span class="iface-name-main">${escapeHtml(name)}</span>
          ${iface.name && iface.label && iface.label !== iface.name ? `<span class="iface-sub">${escapeHtml(iface.name)}</span>` : ''}
        </div>
        <div class="iface-cell">${escapeHtml(type)}</div>
        <div class="iface-cell" title="${escapeHtml(peer)}">${escapeHtml(peer)}</div>
        <div class="iface-cell">
          <div>${escapeHtml(role)}</div>
          ${vlanInfo ? `<div class="iface-sub vlan-tag">${escapeHtml(vlanInfo)}</div>` : ''}
        </div>
        <div class="iface-cell"><span class="status-pill ${status === 'up' ? 'is-up' : 'is-down'}">${status}</span></div>
      </div>
      ${detail ? `<div class="iface-detail-row">${escapeHtml(detail)}</div>` : ''}
    `;
  }).join('');

  el.interfaceList.innerHTML = header + rows + '</div>';
}

function renderConfigSummary(device) {
  const blocks = [];

  // VLAN participation / SVIs (derived from device interfaces)
  const vlanLines = [];
  for (const iface of (device.interfaces || [])) {
    if (iface.vlanId) {
      const v = state.index.vlansById.get(iface.vlanId);
      if (v) vlanLines.push(`<span class="label">SVI ${escapeHtml(iface.name)}:</span> VLAN ${v.vlanId} (${escapeHtml(v.name)}) - ${escapeHtml(formatCidr(iface.addressing?.ipv4) || '-')}`);
    }
    if (iface.vlan?.mode === 'access' && iface.vlan.accessVlanId) {
      const v = state.index.vlansById.get(iface.vlan.accessVlanId);
      if (v) vlanLines.push(`<span class="label">${escapeHtml(iface.name)}:</span> access VLAN ${v.vlanId} (${escapeHtml(v.name)})`);
    }
    if (iface.vlan?.mode === 'trunk' && Array.isArray(iface.vlan.allowedVlanIds)) {
      const names = iface.vlan.allowedVlanIds.map((id) => {
        const v = state.index.vlansById.get(id);
        return v ? `${v.vlanId} (${v.name})` : id;
      });
      vlanLines.push(`<span class="label">${escapeHtml(iface.name)}:</span> trunk: allowed ${escapeHtml(names.join(', '))}${iface.vlan.nativeVlanId ? `, native ${escapeHtml(iface.vlan.nativeVlanId)}` : ''}`);
    }
  }
  if (vlanLines.length) {
    blocks.push(`
      <div class="config-block">
        <div class="config-block-title">VLANs / Switching</div>
        ${vlanLines.map((l) => `<div class="config-line">${l}</div>`).join('')}
      </div>
    `);
  }

  // Routing
  const routing = device.routing;
  if (routing) {
    const lines = [];
    if (routing.enabled !== undefined) lines.push(`<span class="label">IP routing:</span> ${routing.enabled ? 'enabled' : 'disabled'}${routing.mode ? ` (${escapeHtml(routing.mode)})` : ''}`);
    const routes = Array.isArray(routing.staticRoutes) ? routing.staticRoutes : [];
    for (const r of routes) {
      const dest = r.destination || '-';
      const mask = r.subnetMask ? ` ${r.subnetMask}` : (r.prefixLength !== undefined ? `/${r.prefixLength}` : '');
      lines.push(`<span class="label">Static route:</span> ${escapeHtml(dest + mask)} via ${escapeHtml(r.nextHop || '-')} ${r.exitInterfaceId ? `<span class="muted">(${escapeHtml(r.exitInterfaceId)})</span>` : ''}`);
    }
    if (lines.length) {
      blocks.push(`
        <div class="config-block">
          <div class="config-block-title">Routing</div>
          ${lines.map((l) => `<div class="config-line">${l}</div>`).join('')}
        </div>
      `);
    }
  }

  // NAT (edge router)
  if (device.nat) {
    const nat = device.nat;
    const natLines = [
      `<span class="label">Inside interface(s):</span> ${escapeHtml((nat.insideInterfaces || []).join(', ') || '-')}`,
      `<span class="label">Outside interface(s):</span> ${escapeHtml((nat.outsideInterfaces || []).join(', ') || '-')}`,
      `<span class="label">ACL:</span> ${escapeHtml(nat.acl || '-')}`,
      `<span class="label">Translation:</span> ${escapeHtml(nat.translation || '-')}`,
    ];
    blocks.push(`
      <div class="config-block">
        <div class="config-block-title">NAT</div>
        ${natLines.map((l) => `<div class="config-line">${l}</div>`).join('')}
      </div>
    `);
  }

  // Access control lists
  const acls = Array.isArray(device.accessLists) ? device.accessLists : [];
  if (acls.length) {
    const aclLines = [];
    for (const acl of acls) {
      const appliedIf = acl.appliedToInterfaceId
        ? (state.index.interfacesById.get(acl.appliedToInterfaceId)?.iface?.name || acl.appliedToInterfaceId)
        : null;
      aclLines.push(`<span class="label">${escapeHtml(acl.name || acl.id)} (${escapeHtml(acl.type || 'acl')}):</span> applied ${escapeHtml(acl.direction || 'in')}${appliedIf ? ` on ${escapeHtml(appliedIf)}` : ''}`);
      for (const entry of (acl.entries || [])) {
        aclLines.push(`<span class="muted">${escapeHtml(entry.action)} ${escapeHtml(entry.protocol || 'ip')} ${escapeHtml(entry.source || 'any')} -> ${escapeHtml(entry.destination || 'any')}</span>`);
      }
    }
    blocks.push(`
      <div class="config-block">
        <div class="config-block-title">Access Control Lists</div>
        ${aclLines.map((l) => `<div class="config-line">${l}</div>`).join('')}
      </div>
    `);
  }

  // Endpoint / host config summary (for PC/Server/phone/AP/camera) - shown even if no routing
  if (isEndpointDevice(device)) {
    const ep = getEndpointConfig(device.id);
    const dc = ep?.desktopConfig || device.endpointConfig;
    if (dc) {
      const lines = [];
      const addr = dc.addressing || dc;
      lines.push(`<span class="label">Mode:</span> ${escapeHtml(addr.mode || dc.mode || 'static')}`);
      lines.push(`<span class="label">Interface:</span> ${escapeHtml(dc.interface || addr.interface || '-')}`);
      lines.push(`<span class="label">IP address:</span> ${escapeHtml(addr.ipAddress || dc.ipAddress || '-')}`);
      lines.push(`<span class="label">Subnet mask:</span> ${escapeHtml(addr.subnetMask || dc.subnetMask || '-')}`);
      lines.push(`<span class="label">Default gateway:</span> ${escapeHtml(addr.defaultGateway || dc.defaultGateway || '-')}`);
      blocks.push(`
        <div class="config-block">
          <div class="config-block-title">Endpoint IP Configuration</div>
          ${lines.map((l) => `<div class="config-line">${l}</div>`).join('')}
        </div>
      `);
    }
  }

  // Link summary
  const linkLines = [];
  for (const iface of (device.interfaces || [])) {
    const peer = getEndpointPeerLabel(device.id, iface);
    if (peer) {
      const conn = state.index.connectionsById.get(iface.connectedTo?.connectionId);
      const cable = conn?.cableType ? ` <span class="muted">(${escapeHtml(conn.cableType)})</span>` : '';
      linkLines.push(`<span class="label">${escapeHtml(iface.name)}:</span> ${escapeHtml(peer)}${cable}`);
    }
  }
  if (linkLines.length) {
    blocks.push(`
      <div class="config-block">
        <div class="config-block-title">Physical Connections</div>
        ${linkLines.map((l) => `<div class="config-line">${l}</div>`).join('')}
      </div>
    `);
  }

  if (!blocks.length) {
    el.configSummary.innerHTML = '<div class="empty-note">No additional network configuration summary available.</div>';
    return;
  }
  el.configSummary.innerHTML = blocks.join('');
}

// ---------- CLI viewer ----------
function highlightIosLine(line) {
  // Description lines: highlight only the "description" keyword.
  const desc = line.match(/^(\s*)(description\b)(.*)$/);
  if (desc) {
    return escapeHtml(desc[1]) + `<span class="ios-description">${escapeHtml(desc[2])}</span>` + escapeHtml(desc[3]);
  }

  // Generic tokenizer: find keywords / interface names / VLAN lists / IPs left-to-right.
  const tokenRe = /(\b(?:enable|configure terminal|hostname|no ip domain-lookup|ip routing|ip access-list|ip access-group|access-group|ip nat inside source|ip nat inside|ip nat outside|access-list|ip route|ip address|no switchport|switchport mode|switchport trunk|switchport access|spanning-tree portfast|no shutdown|copy running-config startup-config|permit|deny|overload|end|exit|name|vlan|interface)\b|\b(?:GigabitEthernet|FastEthernet|TenGigabitEthernet)\d+\/\d+(?:\/\d+)?\b|\bVlan\d+\b|\b\d+(?:,\d+)+\b|\b\d{1,3}(?:\.\d{1,3}){3}(?:\/\d+)?\b)/g;

  let out = '';
  let last = 0;
  let m;
  while ((m = tokenRe.exec(line)) !== null) {
    if (m.index > last) out += escapeHtml(line.slice(last, m.index));
    const tok = m[0];
    let cls = 'ios-keyword';
    if (/^\d{1,3}(?:\.\d{1,3}){3}(?:\/\d+)?$/.test(tok)) cls = 'ios-ip';
    else if (/^(?:(?:GigabitEthernet|FastEthernet|TenGigabitEthernet)\d+\/\d+(?:\/\d+)?|Vlan\d+|\d+(?:,\d+)+)$/.test(tok)) cls = 'ios-interface';
    else if (/^(?:name|vlan)$/.test(tok)) cls = 'ios-vlan';
    out += `<span class="${cls}">${escapeHtml(tok)}</span>`;
    last = m.index + tok.length;
  }
  if (last < line.length) out += escapeHtml(line.slice(last));
  return out;
}

function buildRunningConfigLines(cliConfig) {
  // Prefer fullConfig (actual IOS config text) as source of truth for display.
  if (cliConfig && typeof cliConfig.fullConfig === 'string' && cliConfig.fullConfig.trim()) {
    return cliConfig.fullConfig.replace(/\r\n/g, '\n').split('\n').map((text) => ({ type: 'command', text }));
  }
  // Fallback: build from sections
  const lines = [];
  if (!cliConfig) return lines;
  const sections = Array.isArray(cliConfig.sections) ? cliConfig.sections : [];
  sections.forEach((section, sIdx) => {
    if (sIdx > 0) lines.push({ type: 'blank', text: '' });
    lines.push({ type: 'section', text: `! ${section.name || 'section'}` });
    for (const cmd of (section.commands || [])) lines.push({ type: 'command', text: String(cmd) });
  });
  return lines;
}

function buildVerificationLines(cliConfig) {
  const cmds = Array.isArray(cliConfig?.verificationCommands) ? cliConfig.verificationCommands : [];
  const lines = [];
  lines.push({ type: 'comment', text: `! Verification commands for ${cliConfig?.deviceName || cliConfig?.deviceId || 'device'}` });
  lines.push({ type: 'comment', text: '! (Reference commands - not executed on hardware)' });
  lines.push({ type: 'blank', text: '' });
  for (const item of cmds) {
    if (item.purpose) lines.push({ type: 'comment', text: `! ${item.purpose}` });
    lines.push({ type: 'command', text: String(item.command || '') });
    lines.push({ type: 'blank', text: '' });
  }
  if (cmds.length === 0) lines.push({ type: 'comment', text: '! No verification commands defined.' });
  return lines;
}

function setCliTab(tab) {
  state.ui.cliTab = tab;
  if (el.cliTabRunning) el.cliTabRunning.classList.toggle('active', tab === 'running');
  if (el.cliTabVerification) el.cliTabVerification.classList.toggle('active', tab === 'verification');
  // re-render current device's CLI content
  const dev = state.ui.selectedDeviceId ? deviceById(state.ui.selectedDeviceId) : null;
  if (dev) renderCliContent(dev);
}

function renderCli(device) {
  const isEndpoint = isEndpointDevice(device);
  // Show/hide sections
  if (el.cliSection) el.cliSection.style.display = isEndpoint ? 'none' : 'block';
  if (el.endpointSection) el.endpointSection.style.display = isEndpoint ? 'block' : 'none';

  if (isEndpoint) return; // endpoint section rendered separately

  // Reset tab to running when rendering a new device selection is handled in selectDevice.
  if (el.cliTabRunning) el.cliTabRunning.classList.toggle('active', state.ui.cliTab === 'running');
  if (el.cliTabVerification) el.cliTabVerification.classList.toggle('active', state.ui.cliTab === 'verification');

  renderCliContent(device);
}

function renderCliContent(device) {
  const cliConfig = getCliForDevice(device.id);
  const notice = state.data.cli?.notice;
  const noticeText = notice?.message || 'Realistic Cisco IOS configuration (not executed on hardware).';
  if (el.cliNoticeText) el.cliNoticeText.textContent = noticeText;

  if (!cliConfig) {
    el.cliEmpty.style.display = 'block';
    el.cliCodeWrap.style.display = 'none';
    el.cliCodeContent.innerHTML = '';
    el.copyCliBtn.disabled = true;
    el.copyCliBtn.dataset.cli = '';
    el.cliSource.textContent = 'no config in cli.json';
    return;
  }

  el.cliEmpty.style.display = 'none';
  el.cliCodeWrap.style.display = 'block';
  el.copyCliBtn.disabled = false;
  el.cliSource.textContent = `${cliConfig.platform || 'cisco-ios'} | ${cliConfig.id}`;

  const tab = state.ui.cliTab || 'running';
  const lines = tab === 'verification' ? buildVerificationLines(cliConfig) : buildRunningConfigLines(cliConfig);

  el.cliCodeContent.innerHTML = lines.map((line, idx) => {
    const n = idx + 1;
    const text = String(line.text ?? '');
    const cls = line.type === 'section' ? 'section' : (line.type === 'comment' ? 'comment' : 'command');
    const body = cls === 'command' ? highlightIosLine(text) : escapeHtml(text);
    return `<span class="cli-line ${cls}"><span class="cli-ln">${n}</span><span class="cli-text">${body}</span></span>`;
  }).join('');

  // Copy: running tab copies fullConfig; verification tab copies the commands
  let plainText = '';
  if (tab === 'verification') {
    const cmds = Array.isArray(cliConfig.verificationCommands) ? cliConfig.verificationCommands : [];
    plainText = cmds.map((c) => c.command).filter(Boolean).join('\n');
  } else {
    plainText = (typeof cliConfig.fullConfig === 'string' && cliConfig.fullConfig.trim())
      ? cliConfig.fullConfig.replace(/\r\n/g, '\n')
      : lines.map((l) => l.text).join('\n');
  }
  el.copyCliBtn.dataset.cli = plainText;
  el.copyCliBtnText.textContent = 'Copy Config';
}

function renderEndpointConfig(device) {
  if (!isEndpointDevice(device)) return;
  const ep = getEndpointConfig(device.id);
  const dc = ep?.desktopConfig || device.endpointConfig || null;

  // Desktop IP config
  if (el.endpointConfigBody) {
    if (!dc) {
      el.endpointConfigBody.innerHTML = '<div class="empty-note">No endpoint configuration defined.</div>';
    } else {
      const addr = dc.addressing ? dc.addressing : dc;
      const rows = [
        ['Interface', dc.interface || addr.interface || '-'],
        ['Configuration mode', (addr.mode || dc.mode || 'static')],
        ['IP Address', addr.ipAddress || dc.ipAddress || '-'],
        ['Subnet Mask', addr.subnetMask || dc.subnetMask || '-'],
        ['Default Gateway', addr.defaultGateway || dc.defaultGateway || '-'],
      ];
      el.endpointConfigBody.innerHTML = `
        <div class="endpoint-kv">
          ${rows.map(([k,v]) => `
            <div class="endpoint-kv-row">
              <span class="endpoint-k">${escapeHtml(k)}</span>
              <span class="endpoint-v ${k.includes('IP') || k.includes('Mask') || k.includes('Gateway') ? 'mono' : ''}">${escapeHtml(String(v))}</span>
            </div>`).join('')}
        </div>`;
    }
  }

  // Command prompt commands
  if (el.endpointCmdBody) {
    const cmds = Array.isArray(ep?.commandPrompt) ? ep.commandPrompt : [];
    if (cmds.length === 0) {
      el.endpointCmdBody.innerHTML = '<div class="empty-note">No diagnostic commands defined.</div>';
    } else {
      el.endpointCmdBody.innerHTML = `
        <div class="endpoint-cmd-table">
          ${cmds.map((c) => `
            <div class="endpoint-cmd-row">
              <code class="endpoint-cmd">${escapeHtml(c.command || '')}</code>
              <span class="endpoint-cmd-purpose">${escapeHtml(c.purpose || '')}</span>
            </div>`).join('')}
        </div>`;
    }
  }
}

async function copyCliToClipboard() {
  const text = el.copyCliBtn.dataset.cli || '';
  if (!text) return;

  try {
    await navigator.clipboard.writeText(text);
    showCopyFeedback(true);
  } catch (err) {
    // Fallback
    const ta = document.createElement('textarea');
    ta.value = text;
    ta.setAttribute('readonly', '');
    ta.style.position = 'absolute';
    ta.style.left = '-9999px';
    document.body.appendChild(ta);
    ta.select();
    let ok = false;
    try { ok = document.execCommand('copy'); } catch (_) { ok = false; }
    document.body.removeChild(ta);
    showCopyFeedback(ok);
  }
}

function showCopyFeedback(ok) {
  const original = 'Copy Config';
  el.copyCliBtn.classList.toggle('copied', ok);
  el.copyCliBtnText.textContent = ok ? 'Copied' : 'Copy failed';
  setTimeout(() => {
    el.copyCliBtn.classList.remove('copied');
    el.copyCliBtnText.textContent = original;
  }, 1400);
}

// ---------- Canvas view (pan/zoom/fit) ----------
function applyCanvasTransform() {
  const { zoom, panX, panY } = state.ui;
  el.canvasRoot.setAttribute('transform', `translate(${panX}, ${panY}) scale(${zoom})`);
  el.zoomLabel.textContent = `${Math.round(zoom * 100)}%`;
}

function fitToContent() {
  const nodes = state.data.layout?.nodes || [];
  if (!nodes.length) return;
  const rect = el.canvas.getBoundingClientRect();
  if (!rect.width || !rect.height) return;
  let minX = Infinity, minY = Infinity, maxX = -Infinity, maxY = -Infinity;
  for (const n of nodes) {
    if (!n.position) continue;
    const x = Number(n.position.x) || 0;
    const y = Number(n.position.y) || 0;
    minX = Math.min(minX, x - ICON_MAX_W / 2 - 60);
    maxX = Math.max(maxX, x + ICON_MAX_W / 2 + 60);
    minY = Math.min(minY, y - ICON_MAX_H / 2 - 40);
    maxY = Math.max(maxY, y + ICON_MAX_H / 2 + 60);
  }
  const w = Math.max(1, maxX - minX);
  const h = Math.max(1, maxY - minY);
  const pad = 32;
  const zoom = Math.min(1.5, Math.max(0.35, Math.min((rect.width - pad * 2) / w, (rect.height - pad * 2) / h)));
  state.ui.zoom = zoom;
  state.ui.panX = (rect.width - w * zoom) / 2 - minX * zoom;
  state.ui.panY = (rect.height - h * zoom) / 2 - minY * zoom;
  applyCanvasTransform();
}

function setZoom(nextZoom, anchorX, anchorY) {
  const clamped = Math.min(2.5, Math.max(0.3, nextZoom));
  const rect = el.canvas.getBoundingClientRect();
  const ax = anchorX ?? rect.width / 2;
  const ay = anchorY ?? rect.height / 2;
  const old = state.ui.zoom;
  const worldX = (ax - state.ui.panX) / old;
  const worldY = (ay - state.ui.panY) / old;
  state.ui.zoom = clamped;
  state.ui.panX = ax - worldX * clamped;
  state.ui.panY = ay - worldY * clamped;
  applyCanvasTransform();
}

function setupCanvasInteractions() {
  el.zoomInBtn.addEventListener('click', () => setZoom(state.ui.zoom * 1.15));
  el.zoomOutBtn.addEventListener('click', () => setZoom(state.ui.zoom / 1.15));
  el.fitBtn.addEventListener('click', fitToContent);

  el.canvas.addEventListener('wheel', (e) => {
    e.preventDefault();
    const rect = el.canvas.getBoundingClientRect();
    const factor = e.deltaY < 0 ? 1.1 : 1 / 1.1;
    setZoom(state.ui.zoom * factor, e.clientX - rect.left, e.clientY - rect.top);
  }, { passive: false });

  el.canvas.addEventListener('pointerdown', (e) => {
    if (e.button !== 0) return;
    state.ui.isPanning = true;
    state.ui.didPan = false;
    state.ui.panStart = { x: e.clientX, y: e.clientY, panX: state.ui.panX, panY: state.ui.panY };
    el.canvas.classList.add('panning');
  });

  window.addEventListener('pointermove', (e) => {
    if (!state.ui.isPanning || !state.ui.panStart) return;
    const dx = e.clientX - state.ui.panStart.x;
    const dy = e.clientY - state.ui.panStart.y;
    if (Math.abs(dx) > 3 || Math.abs(dy) > 3) state.ui.didPan = true;
    state.ui.panX = state.ui.panStart.panX + dx;
    state.ui.panY = state.ui.panStart.panY + dy;
    applyCanvasTransform();
  });

  window.addEventListener('pointerup', () => {
    state.ui.isPanning = false;
    state.ui.panStart = null;
    el.canvas.classList.remove('panning');
  });

  el.canvas.addEventListener('click', (e) => {
    if (state.ui.didPan) return;
    if (!e.target.closest || !e.target.closest('.device-node')) clearSelection();
  });
}

// ---------- Events / bootstrap ----------
function setupInspectorEvents() {
  el.closeInspectorBtn.addEventListener('click', () => {
    clearSelection();
  });
  el.copyCliBtn.addEventListener('click', copyCliToClipboard);
  if (el.cliTabRunning) el.cliTabRunning.addEventListener('click', () => setCliTab('running'));
  if (el.cliTabVerification) el.cliTabVerification.addEventListener('click', () => setCliTab('verification'));
}

function setExportStatus(message, kind = 'info') {
  if (!el.exportPktStatus) return;
  el.exportPktStatus.textContent = message || '';
  el.exportPktStatus.classList.toggle('error', kind === 'error');
  el.exportPktStatus.classList.toggle('success', kind === 'success');
}

function sanitizeFilename(name) {
  const base = String(name || 'project')
    .replace(/[<>:"/\\|?*\x00-\x1F]/g, '-')
    .replace(/\s+/g, '-')
    .replace(/-+/g, '-')
    .replace(/^\.+|\.+$/g, '')
    .trim()
    .toLowerCase() || 'project';
  return base.endsWith('.pkt') ? base : base + '.pkt';
}

function downloadBlob(blob, filename) {
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

async function exportActiveProjectPkt() {
  const entry = findProjectEntry(state.activeProject);
  if (!entry) {
    showToast('No active project selected.', 'error');
    return;
  }
  if (el.exportPktBtn) el.exportPktBtn.disabled = true;
  if (el.exportPktBtn) el.exportPktBtn.classList.remove('is-error');
  if (el.exportPktBtnText) el.exportPktBtnText.textContent = 'Exporting...';
  setExportStatus(`Validating and exporting ${entry.label}...`);

  try {
    const url = `${PKT_EXPORT_API}/api/export-pkt?project=${encodeURIComponent(entry.id)}`;
    const res = await fetch(url, { method: 'POST' });
    const contentType = (res.headers.get('content-type') || '').toLowerCase();

    if (!res.ok) {
      let message = `Export failed (${res.status})`;
      if (contentType.includes('application/json')) {
        const err = await res.json();
        message = err && err.message ? err.message : message;
        if (err && err.error) message = `[${err.error}] ${message}`;
      } else {
        const text = await res.text();
        if (text) message = text.slice(0, 500);
      }
      throw new Error(message);
    }

    if (!contentType.includes('application/octet-stream')) {
      // Unexpected but handle JSON error payloads
      if (contentType.includes('application/json')) {
        const err = await res.json();
        throw new Error(err && err.message ? err.message : 'Export server returned JSON instead of a .pkt file.');
      }
    }

    const blob = await res.blob();
    if (!blob || blob.size === 0) throw new Error('Export returned an empty file.');
    // Basic PKT signature sanity: should not be HTML/JSON
    const head = new Uint8Array(await blob.slice(0, 1).arrayBuffer());
    if (head.length && head[0] === 0x7b /* { */) {
      const text = await blob.text();
      try { const j = JSON.parse(text); throw new Error(j.message || 'Export failed.'); } catch (e) { if (e instanceof SyntaxError) throw new Error('Export returned invalid JSON.'); throw e; }
    }

    const filename = res.headers.get('x-pkt-file-name') || sanitizeFilename(entry.label);
    const devices = res.headers.get('x-pkt-device-count') || '?';
    const links = res.headers.get('x-pkt-link-count') || '?';
    const fmt = res.headers.get('x-pkt-format') || 'pkt';
    const version = res.headers.get('x-pkt-pt-version') || '';
    const validation = res.headers.get('x-pkt-validation') || 'decoded';

    downloadBlob(blob, filename);
    const versionText = version ? `, PT ${version}` : '';
    const msg = `Downloaded ${filename} (${devices} devices, ${links} links, ${fmt}${versionText}, ${validation}).`;
    setExportStatus(msg, 'success');
    showToast(msg, 'success');
  } catch (err) {
    console.error('PKT export failed:', err);
    const message = err && err.message ? err.message : String(err);
    const hint = (location.protocol === 'file:')
      ? ' Start the local exporter: python tools/pkt_export_server.py (and serve the UI over http://localhost).'
      : ' Make sure the local exporter is running: python tools/pkt_export_server.py';
    const full = `${message}${message.includes('Failed to fetch') ? hint : ''}`;
    setExportStatus(full, 'error');
    showToast(`Packet Tracer export failed: ${full}`, 'error');
    if (el.exportPktBtn) el.exportPktBtn.classList.add('is-error');
  } finally {
    if (el.exportPktBtn) el.exportPktBtn.disabled = false;
    if (el.exportPktBtnText) el.exportPktBtnText.textContent = 'Export to Cisco Packet Tracer (.pkt)';
  }
}

function setupExportEvents() {
  if (el.exportPktBtn) el.exportPktBtn.addEventListener('click', exportActiveProjectPkt);
}


function showLoadError(message) {
  if (el.loadError) el.loadError.style.display = 'flex';
  if (el.loadErrorMsg) el.loadErrorMsg.textContent = message;
  if (el.projectName) el.projectName.textContent = 'Failed to load project';
  if (el.projectStatusText) el.projectStatusText.textContent = 'Error';
  if (el.statusDot) el.statusDot.classList.add('error');
}

function hideLoadError() {
  if (el.loadError) el.loadError.style.display = 'none';
}

let toastTimer = null;

function showToast(message, kind = 'info', duration = 4200) {
  if (!el.toast) return;
  el.toast.textContent = message;
  el.toast.classList.toggle('is-error', kind === 'error');
  el.toast.classList.add('show');
  if (toastTimer && typeof clearTimeout === 'function') clearTimeout(toastTimer);
  toastTimer = setTimeout(() => {
    if (el.toast) el.toast.classList.remove('show');
  }, duration);
}

// ---------- Project switcher (dropdown) ----------
function isProjectMenuOpen() {
  return !!(el.projectSwitcher && el.projectSwitcher.classList.contains('open'));
}

function getMenuOptions() {
  if (!el.projectSwitcherMenu) return [];
  return Array.from(el.projectSwitcherMenu.querySelectorAll('.project-option'));
}

function updateActiveMenuItem(key) {
  for (const option of getMenuOptions()) {
    const isCurrent = option.dataset.project === key;
    option.classList.toggle('is-current', isCurrent);
    option.setAttribute('aria-selected', isCurrent ? 'true' : 'false');
  }
}

function openProjectMenu({ focus = false } = {}) {
  if (!el.projectSwitcher || !el.projectSwitcherMenu || !el.projectSwitcherBtn) return;
  el.projectSwitcherMenu.hidden = false;
  el.projectSwitcher.classList.add('open');
  el.projectSwitcherBtn.setAttribute('aria-expanded', 'true');
  updateActiveMenuItem(state.activeProject);
  if (focus) {
    const options = getMenuOptions();
    const target = options.find((o) => o.dataset.project === state.activeProject) || options[0];
    if (target && typeof target.focus === 'function') target.focus();
  }
}

function closeProjectMenu({ restoreFocus = false } = {}) {
  if (!el.projectSwitcher || !el.projectSwitcherMenu || !el.projectSwitcherBtn) return;
  el.projectSwitcherMenu.hidden = true;
  el.projectSwitcher.classList.remove('open');
  el.projectSwitcherBtn.setAttribute('aria-expanded', 'false');
  if (restoreFocus && typeof el.projectSwitcherBtn.focus === 'function') el.projectSwitcherBtn.focus();
}

function toggleProjectMenu() {
  if (isProjectMenuOpen()) closeProjectMenu();
  else openProjectMenu({ focus: true });
}

function setSwitcherBusy(busy) {
  if (el.projectSwitcher) el.projectSwitcher.classList.toggle('is-busy', busy);
  if (el.projectSwitcherBtn) el.projectSwitcherBtn.disabled = busy;
}

function renderProjectMenu() {
  const menu = el.projectSwitcherMenu;
  if (!menu) return;
  menu.innerHTML = '';

  // Menu header: "Registered Projects" + count
  const header = document.createElement('div');
  header.className = 'project-menu-header';
  const headerTitle = document.createElement('span');
  headerTitle.className = 'project-menu-header-title';
  headerTitle.textContent = 'Registered Projects';
  const headerCount = document.createElement('span');
  headerCount.className = 'project-menu-count';
  headerCount.textContent = String(projectRegistry.entries.length);
  header.appendChild(headerTitle);
  header.appendChild(headerCount);
  menu.appendChild(header);

  // One option per registered folder, in project-register.json order.
  projectRegistry.entries.forEach((entry, index) => {
    const option = document.createElement('button');
    option.type = 'button';
    option.className = 'project-option';
    option.dataset.project = entry.id;
    option.setAttribute('role', 'option');
    option.setAttribute('aria-selected', entry.id === state.activeProject ? 'true' : 'false');
    if (entry.description) option.title = entry.description;

    const check = document.createElement('span');
    check.className = 'project-option-check';
    check.setAttribute('aria-hidden', 'true');
    check.innerHTML = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="3" stroke-linecap="round" stroke-linejoin="round"><path d="M5 12.5l4.2 4.2L19 7"/></svg>';
    option.appendChild(check);

    const body = document.createElement('span');
    body.className = 'project-option-body';

    const name = document.createElement('span');
    name.className = 'project-option-name';
    name.textContent = entry.label;
    body.appendChild(name);

    const meta = document.createElement('span');
    meta.className = 'project-option-meta';

    const folder = document.createElement('code');
    folder.className = 'project-option-folder';
    folder.textContent = entry.src !== entry.id ? `${entry.src} (id: ${entry.id})` : entry.src;
    meta.appendChild(folder);

    const details = [];
    if (entry.type) details.push(prettyType(entry.type));
    if (entry.status) details.push(prettyType(entry.status));
    if (!entry.metadata) details.push('metadata unavailable');
    if (details.length) {
      const detail = document.createElement('span');
      detail.textContent = details.join(' · ');
      meta.appendChild(detail);
    }
    body.appendChild(meta);
    option.appendChild(body);

    const order = document.createElement('span');
    order.className = 'project-option-order';
    order.setAttribute('aria-hidden', 'true');
    order.textContent = String(index + 1).padStart(2, '0');
    option.appendChild(order);

    option.addEventListener('click', () => {
      handleProjectSelection(entry.id);
    });

    menu.appendChild(option);
  });

  // Menu footer hint
  const footer = document.createElement('div');
  footer.className = 'project-menu-footer';
  footer.innerHTML = 'Order follows <code>project-register.json</code> · edit it to register, remove, or reorder projects.';
  menu.appendChild(footer);

  updateActiveMenuItem(state.activeProject);
}

function setupProjectSwitcherEvents() {
  if (!el.projectSwitcher || !el.projectSwitcherBtn || !el.projectSwitcherMenu) return;

  el.projectSwitcherBtn.addEventListener('click', (e) => {
    e.stopPropagation();
    toggleProjectMenu();
  });

  el.projectSwitcherBtn.addEventListener('keydown', (e) => {
    if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
      e.preventDefault();
      openProjectMenu({ focus: true });
    } else if (e.key === 'Escape') {
      closeProjectMenu();
    }
  });

  el.projectSwitcherMenu.addEventListener('keydown', (e) => {
    const options = getMenuOptions();
    if (!options.length) return;
    const currentIndex = options.indexOf(document.activeElement);

    if (e.key === 'ArrowDown') {
      e.preventDefault();
      const target = options[currentIndex < 0 ? 0 : (currentIndex + 1) % options.length];
      if (typeof target.focus === 'function') target.focus();
    } else if (e.key === 'ArrowUp') {
      e.preventDefault();
      const target = options[currentIndex <= 0 ? options.length - 1 : currentIndex - 1];
      if (typeof target.focus === 'function') target.focus();
    } else if (e.key === 'Home') {
      e.preventDefault();
      if (typeof options[0].focus === 'function') options[0].focus();
    } else if (e.key === 'End') {
      e.preventDefault();
      const last = options[options.length - 1];
      if (typeof last.focus === 'function') last.focus();
    } else if (e.key === 'Escape') {
      e.preventDefault();
      closeProjectMenu({ restoreFocus: true });
    } else if (e.key === 'Tab') {
      closeProjectMenu();
    }
  });

  // Close the menu when clicking anywhere outside the switcher.
  document.addEventListener('click', (e) => {
    if (!isProjectMenuOpen()) return;
    if (el.projectSwitcher && typeof el.projectSwitcher.contains === 'function' && el.projectSwitcher.contains(e.target)) return;
    closeProjectMenu();
  });
}

async function handleProjectSelection(key) {
  closeProjectMenu();
  if (key === state.activeProject && projectDataCache.has(key)) {
    updateActiveMenuItem(key);
    return;
  }
  await switchProject(key);
}

function applyProjectData(data, key) {
  hideLoadError();
  state.activeProject = key;
  state.data = data;
  state.ui.selectedDeviceId = null;
  state.ui.cliTab = 'running';

  buildIndexes(data);
  renderProjectHeader();
  renderProjectMenu();
  renderTopology();
  renderInspector(null);

  // Fit the whole topology once the browser has laid out the canvas.
  requestAnimationFrame(() => {
    requestAnimationFrame(() => {
      fitToContent();
    });
  });
}

async function switchProject(key, { updateUrl = true, silent = false } = {}) {
  const entry = findProjectEntry(key);
  if (!entry) {
    if (!silent) showToast(`Project "${key}" is not registered in project-register.json.`, 'error');
    return false;
  }

  setSwitcherBusy(true);
  try {
    const data = await loadProjectData(entry);
    applyProjectData(data, entry.id);
    updateLocationForProject(entry.id, { updateUrl });
    return true;
  } catch (err) {
    console.error(`Failed to load project "${entry.id}":`, err);
    const message = err && err.message ? err.message : String(err);
    if (silent) showLoadError(message);
    else showToast(`Could not open "${entry.label}": ${message}`, 'error', 5200);
    return false;
  } finally {
    setSwitcherBusy(false);
  }
}

async function init() {
  setupInspectorEvents();
  setupExportEvents();
  setupCanvasInteractions();
  setupProjectSwitcherEvents();
  closeProjectMenu(); // ensure the switcher starts in a clean closed state

  try {
    // Browsers block fetch() from file:// pages. Detect early to give a clear fix.
    if (window.location && window.location.protocol === 'file:') {
      throw new Error(
        'This page was opened directly as a file (file://), so the browser blocked loading the DataModel JSON files. ' +
        'Start a local static server in this folder and open it over http:// instead (e.g. "python -m http.server 8000" then open http://localhost:8000).'
      );
    }

    await loadProjectRegister();
    renderProjectMenu();

    const initialKey = getInitialProjectKey();
    const entry = findProjectEntry(initialKey);
    if (!entry) throw new Error('No registered project could be selected. Check project-register.json.');

    const data = await loadProjectData(entry);
    applyProjectData(data, entry.id);
    // Keep the current URL as-is on first load; remember the project for next visit.
    updateLocationForProject(entry.id, { updateUrl: false });

    // Expose for debugging (read-only convenience)
    window.__APT_DEMO__ = {
      getState: () => state,
      getData: () => state.data,
      getRegistry: () => projectRegistry.entries.map((e) => ({
        key: e.key, label: e.label, order: e.order, type: e.type, status: e.status,
      })),
      switchProject,
      selectDevice,
      clearSelection,
      exportActiveProjectPkt,
    };
  } catch (err) {
    console.error('Failed to initialize app:', err);
    showLoadError(err && err.message ? err.message : String(err));
  }
}

init();

