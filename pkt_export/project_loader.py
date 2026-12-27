from __future__ import annotations
import json
from pathlib import Path
from .errors import ProjectValidationError

REQUIRED_FILES = ["project-metadata.json", "topology.json", "layout.json", "cli.json", "artifacts.json"]

def load_project(project_dir: str | Path) -> dict:
    p = Path(project_dir)
    if not p.exists() or not p.is_dir():
        raise ProjectValidationError(f"Project directory not found: {p}")
    data = {"_project_dir": str(p)}
    for name in REQUIRED_FILES:
        fp = p / name
        if not fp.exists():
            raise ProjectValidationError(f"Missing required project file: {fp}")
        try:
            data[name.replace('.json','').replace('-','_')] = json.loads(fp.read_text(encoding='utf-8-sig'))
        except Exception as e:
            raise ProjectValidationError(f"Invalid JSON in {fp}: {e}") from e
    return data

def resolve_project_dir(workspace: str | Path, project_ref: str) -> Path:
    # project_ref is a project id or name from project-register.json.
    # id is the source of truth; name is a display label. Prevent traversal.
    if not project_ref or '/' in project_ref or '\\' in project_ref or '..' in project_ref:
        raise ProjectValidationError(f"Invalid project reference: {project_ref!r}")
    ws = Path(workspace)
    reg = ws / 'project-register.json'
    candidates: list[Path] = []
    if reg.exists():
        reg_data = json.loads(reg.read_text(encoding='utf-8-sig'))
        projects = reg_data.get('projects', []) if isinstance(reg_data, dict) else reg_data
        matched_entries = []
        # Support both old string entries and new {id, name, path} objects.
        for entry in projects:
            if isinstance(entry, dict):
                entry_id = entry.get('id')
                entry_name = entry.get('name')
                entry_path = entry.get('path')
            else:
                entry_id = None
                entry_name = entry
                entry_path = None
            # Match by id first (source of truth), then by name.
            if entry_id == project_ref or entry_name == project_ref:
                matched_entries.append((entry_id, entry_name, entry_path or entry_name))
        if not matched_entries:
            raise ProjectValidationError(f"Project '{project_ref}' is not registered in project-register.json")
        # Prefer id match over name match.
        id_matches = [m for m in matched_entries if m[0] == project_ref]
        chosen = id_matches[0] if id_matches else matched_entries[0]
        _, _, resolved_path = chosen
        candidates.append((ws / resolved_path).resolve())
    else:
        candidates.append((ws / project_ref).resolve())

    # Use the first candidate whose directory actually exists.
    ws_res = ws.resolve()
    last_err: str | None = None
    for p in candidates:
        if p.is_dir():
            if ws_res not in p.parents and p != ws_res:
                raise ProjectValidationError("Project path escapes workspace")
            return p
        last_err = f"project directory not found: {p}"

    detail = last_err or f"no path registered for project '{project_ref}'"
    raise ProjectValidationError(f"Project '{project_ref}' is not registered: {detail}")


def get_project_info(workspace: str | Path, project_ref: str) -> dict:
    """Look up a project by id (source of truth) or name.

    Returns: {'id', 'name', 'path', 'dir'} where dir is an absolute Path.
    Raises ProjectValidationError if not registered or path missing.
    """
    if not project_ref or '/' in project_ref or '\\' in project_ref or '..' in project_ref:
        raise ProjectValidationError(f"Invalid project reference: {project_ref!r}")
    ws = Path(workspace)
    reg = ws / 'project-register.json'
    if reg.exists():
        reg_data = json.loads(reg.read_text(encoding='utf-8-sig'))
        projects = reg_data.get('projects', []) if isinstance(reg_data, dict) else reg_data
        matched = []
        for entry in projects:
            if not isinstance(entry, dict):
                continue
            entry_id = entry.get('id')
            entry_name = entry.get('name')
            entry_path = entry.get('path')
            if entry_id == project_ref or entry_name == project_ref:
                matched.append(entry)
        if not matched:
            raise ProjectValidationError(f"Project '{project_ref}' is not registered in project-register.json")
        # Prefer exact id match.
        id_matches = [e for e in matched if e.get('id') == project_ref]
        entry = id_matches[0] if id_matches else matched[0]
    else:
        entry = {'id': project_ref, 'name': project_ref, 'path': project_ref}

    pdir = (ws / entry.get('path', project_ref)).resolve()
    ws_res = ws.resolve()
    if ws_res not in pdir.parents and pdir != ws_res:
        raise ProjectValidationError("Project path escapes workspace")
    if not pdir.is_dir():
        raise ProjectValidationError(f"Project directory not found: {pdir}")
    return {
        'id': entry.get('id', project_ref),
        'name': entry.get('name', project_ref),
        'path': entry.get('path', project_ref),
        'dir': pdir,
    }
