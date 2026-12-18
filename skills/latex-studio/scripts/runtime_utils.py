import datetime
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import threading
import time
import urllib.request
from pathlib import Path
from typing import Dict, List, Optional

_STATE_LOCK = threading.Lock()

SCRIPTS_DIR = Path(__file__).resolve().parent
PLUGIN_ROOT = SCRIPTS_DIR.parents[2]
DEFAULT_PROJECTS_ROOT = PLUGIN_ROOT / "projects"
RUNTIME_STATE_FILE = PLUGIN_ROOT / "runtime_state.json"

# Predictable fixed ports (outside common Windows Hyper-V 7318-7417 exclusion range first)
FIXED_API_PORTS = [17357, 17358, 17359, 27357, 27358, 37357, 47357, 8757, 9857, 7357]
CANDIDATE_PORTS = FIXED_API_PORTS


def find_tectonic_bin() -> str:
    if os.environ.get("TECTONIC_BIN") and os.path.isfile(os.environ["TECTONIC_BIN"]):
        return os.environ["TECTONIC_BIN"]
    which_bin = shutil.which("tectonic")
    if which_bin:
        return which_bin
    home = Path.home()
    exe_name = "tectonic.exe" if os.name == "nt" else "tectonic"
    for cand in [
        home / ".gemini" / "antigravity" / "tools" / "tectonic" / exe_name,
        home / ".local" / "bin" / exe_name,
    ]:
        if cand.exists():
            return str(cand)
    return "tectonic"


def get_downloads_folders() -> List[Path]:
    """Finds the user's real default Downloads folder dynamically without hardcoded paths."""
    folders: List[Path] = []
    if os.name == "nt":
        try:
            import winreg
            sub_key = r"SOFTWARE\Microsoft\Windows\CurrentVersion\Explorer\User Shell Folders"
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, sub_key) as key:
                val, _ = winreg.QueryValueEx(key, "{374DE290-123F-4565-9164-39C4925E467B}")
                p = Path(os.path.expandvars(val))
                if p.exists() and p not in folders:
                    folders.append(p)
        except Exception:
            pass
    dl = Path.home() / "Downloads"
    if dl.exists() and dl not in folders:
        folders.append(dl)
    if not folders:
        dl.mkdir(parents=True, exist_ok=True)
        folders.append(dl)
    return folders


def load_runtime_state() -> Dict:
    if RUNTIME_STATE_FILE.exists():
        try:
            with open(RUNTIME_STATE_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)
                if isinstance(data, dict):
                    return data
        except Exception:
            pass
    return {}


def save_runtime_state(updates: Dict) -> Dict:
    with _STATE_LOCK:
        state = load_runtime_state()
        state.update(updates)
        state["updated_at"] = time.time()
        for attempt in range(4):
            try:
                RUNTIME_STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
                tmp_file = RUNTIME_STATE_FILE.with_name(f".runtime_state_{os.getpid()}_{threading.get_ident()}.tmp")
                with open(tmp_file, "w", encoding="utf-8") as f:
                    json.dump(state, f, indent=2)
                os.replace(tmp_file, RUNTIME_STATE_FILE)
                break
            except Exception:
                time.sleep(0.05 * (attempt + 1))
        return state


def is_port_bindable(port: int) -> bool:
    """Checks whether 127.0.0.1:port can be bound (avoids WinError 10013 excluded ranges)."""
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        s.bind(("127.0.0.1", port))
        return True
    except OSError:
        return False
    finally:
        try:
            s.close()
        except Exception:
            pass


def find_free_port(exclude_ports: Optional[List[int]] = None) -> int:
    excluded = set(exclude_ports or [])
    for port in FIXED_API_PORTS:
        if port not in excluded and is_port_bindable(port):
            return port
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])
    finally:
        try:
            s.close()
        except Exception:
            pass


def is_server_healthy(port: int, timeout: float = 0.45) -> bool:
    if not port:
        return False
    try:
        req = urllib.request.Request(
            f"http://127.0.0.1:{port}/api/health",
            headers={"User-Agent": "LatexStudioHealthCheck"},
        )
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            if resp.status != 200:
                return False
            data = json.loads(resp.read().decode("utf-8", errors="ignore"))
            return data.get("status") == "ok" and "Tectonic" in str(data.get("engine", ""))
    except Exception:
        return False


def find_running_fixed_port() -> Optional[int]:
    """Finds a live LaTeX Studio instance listening on any predictable fixed port."""
    state = load_runtime_state()
    ordered: List[int] = []
    sp = state.get("standalone_port")
    if isinstance(sp, int) and sp in FIXED_API_PORTS:
        ordered.append(sp)
    for p in FIXED_API_PORTS:
        if p not in ordered:
            ordered.append(p)
    for p in ordered:
        if is_server_healthy(p, timeout=0.3):
            return p
    return None


def find_running_server_port(prefer_sidecar: bool = False) -> Optional[int]:
    state = load_runtime_state()
    ordered_ports: List[int] = []
    keys = ["sidecar_port", "standalone_port"] if prefer_sidecar else ["standalone_port", "sidecar_port"]
    for k in keys:
        p = state.get(k)
        if isinstance(p, int) and p not in ordered_ports:
            ordered_ports.append(p)
    for p in FIXED_API_PORTS:
        if p not in ordered_ports:
            ordered_ports.append(p)

    for p in ordered_ports:
        if is_server_healthy(p, timeout=0.35):
            return p
    return None


def get_preferred_api_url() -> str:
    """Returns predictable fixed API URL (survives Antigravity sidecar port changes)."""
    fixed = find_running_fixed_port()
    if fixed:
        return f"http://127.0.0.1:{fixed}"
    return f"http://127.0.0.1:{find_free_port()}"


def extract_conversation_id(path: Optional[Path]) -> Optional[str]:
    if not path:
        return None
    parts = [p for p in Path(path).resolve().parts]
    for i, part in enumerate(parts):
        if part.lower() == "brain" and i + 1 < len(parts):
            cand = parts[i + 1]
            if re.match(r"^[0-9a-f]{8}-[0-9a-f-]{27}$", cand, re.I):
                return cand
    return None


def register_conversation_project(
    conversation_id: str, project_id: str, workspace_dir: Optional[Path] = None
) -> None:
    if not conversation_id or not project_id:
        return
    state = load_runtime_state()
    conv_map = state.get("conversation_projects", {})
    if not isinstance(conv_map, dict):
        conv_map = {}
    conv_map[conversation_id] = {
        "project_id": project_id,
        "workspace": str(workspace_dir.resolve()) if workspace_dir else "",
        "updated_at": time.time(),
    }
    save_runtime_state({
        "conversation_projects": conv_map,
        "last_project_id": project_id,
        "last_conversation_id": conversation_id,
    })


def get_conversation_project(conversation_id: Optional[str]) -> Optional[str]:
    if not conversation_id:
        return None
    state = load_runtime_state()
    conv_map = state.get("conversation_projects", {})
    entry = conv_map.get(conversation_id)
    if isinstance(entry, dict):
        return entry.get("project_id")
    return None


def is_internal_plugin_dir(path: Path) -> bool:
    try:
        resolved = path.resolve()
        plugin_res = PLUGIN_ROOT.resolve()
        if resolved == plugin_res:
            return True
        if plugin_res in resolved.parents:
            if resolved == DEFAULT_PROJECTS_ROOT.resolve() or DEFAULT_PROJECTS_ROOT.resolve() in resolved.parents:
                return False
            return True
    except Exception:
        pass
    return False


def register_workspace_dir(ws_dir: Optional[Path] = None) -> None:
    target = (ws_dir or Path.cwd()).resolve()
    if not target.exists() or is_internal_plugin_dir(target):
        return

    candidates: List[str] = []
    if (target / "projects").is_dir():
        candidates.append(str((target / "projects").resolve()))
    candidates.append(str(target))

    state = load_runtime_state()
    existing = state.get("workspace_roots", [])
    if not isinstance(existing, list):
        existing = []

    merged: List[str] = []
    for item in candidates + existing:
        try:
            p = Path(item)
            if p.exists() and str(p) not in merged:
                merged.append(str(p))
        except Exception:
            continue

    save_runtime_state({"workspace_roots": merged[:25]})


def _is_project_dir(d: Path, root: Path) -> bool:
    if not d.is_dir() or d.name.startswith("."):
        return False
    if root.name == "projects":
        return True
    return (d / "main.tex").exists() or (d / "main.pdf").exists()


def get_search_roots(extra_dir: Optional[Path] = None) -> List[Path]:
    roots: List[Path] = []

    def add_root(p: Path):
        try:
            rp = p.resolve()
            if rp.exists() and rp.is_dir() and rp not in roots:
                roots.append(rp)
        except Exception:
            pass

    env_dir = os.environ.get("LATEX_STUDIO_PROJECTS_DIR")
    if env_dir:
        add_root(Path(env_dir))

    if extra_dir:
        add_root(extra_dir / "projects")
        add_root(extra_dir)

    cwd = Path.cwd()
    if not is_internal_plugin_dir(cwd):
        add_root(cwd / "projects")
        add_root(cwd)

    state = load_runtime_state()
    for item in state.get("workspace_roots", []):
        add_root(Path(item))

    DEFAULT_PROJECTS_ROOT.mkdir(parents=True, exist_ok=True)
    add_root(DEFAULT_PROJECTS_ROOT)
    return roots


def get_default_creation_root(extra_dir: Optional[Path] = None) -> Path:
    env_dir = os.environ.get("LATEX_STUDIO_PROJECTS_DIR")
    if env_dir:
        p = Path(env_dir)
        p.mkdir(parents=True, exist_ok=True)
        return p

    if extra_dir and not is_internal_plugin_dir(extra_dir):
        p = extra_dir if extra_dir.name == "projects" else (extra_dir / "projects")
        p.mkdir(parents=True, exist_ok=True)
        return p

    cwd = Path.cwd()
    if not is_internal_plugin_dir(cwd):
        p = cwd / "projects"
        p.mkdir(parents=True, exist_ok=True)
        return p

    state = load_runtime_state()
    for item in state.get("workspace_roots", []):
        cand = Path(item)
        if cand.name == "projects" and cand.exists():
            return cand
        if cand.exists() and (cand / "projects").exists():
            return cand / "projects"

    DEFAULT_PROJECTS_ROOT.mkdir(parents=True, exist_ok=True)
    return DEFAULT_PROJECTS_ROOT


def find_project_dir(project_id: str, extra_dir: Optional[Path] = None) -> Optional[Path]:
    for root in get_search_roots(extra_dir=extra_dir):
        cand = root / project_id
        if _is_project_dir(cand, root):
            return cand
    return None


def list_all_project_dirs(extra_dir: Optional[Path] = None) -> List[Path]:
    found: List[Path] = []
    seen_ids = set()
    for root in get_search_roots(extra_dir=extra_dir):
        try:
            for item in root.iterdir():
                if _is_project_dir(item, root) and item.name not in seen_ids:
                    seen_ids.add(item.name)
                    found.append(item)
        except Exception:
            continue
    return found


def collect_projects_metadata(extra_dir: Optional[Path] = None) -> List[Dict]:
    """Collects metadata for all discovered projects without holding file locks."""
    try:
        import pypdfium2 as pdfium
    except Exception:
        pdfium = None

    projects: List[Dict] = []
    for p in list_all_project_dirs(extra_dir=extra_dir):
        tex_file = p / "main.tex"
        pdf_file = p / "main.pdf"
        meta_file = p / "metadata.json"

        title = p.name.replace("_", " ").title()
        if meta_file.exists():
            try:
                with open(meta_file, "r", encoding="utf-8") as mf:
                    mdata = json.load(mf)
                    if mdata.get("title"):
                        title = mdata["title"]
            except Exception:
                pass

        doc_class = "article"
        tex_preview = ""
        if tex_file.exists():
            try:
                with open(tex_file, "r", encoding="utf-8", errors="ignore") as f:
                    tex_content = f.read(1500)
                    tex_preview = tex_content[:200]
                    m = re.search(r"\\documentclass(?:\[[^\]]*\])?\{([^}]+)\}", tex_content)
                    if m:
                        doc_class = m.group(1).strip()
            except Exception:
                pass

        page_count = 0
        if pdf_file.exists():
            try:
                if pdfium is not None:
                    with open(pdf_file, "rb") as pf:
                        doc = pdfium.PdfDocument(pf.read())
                    page_count = len(doc)
                    doc.close()
                else:
                    page_count = 1
            except Exception:
                page_count = 1

        mtime = p.stat().st_mtime
        updated_str = datetime.datetime.fromtimestamp(mtime).strftime("%b %d, %Y %I:%M %p")
        ws_label = p.parent.parent.name if p.parent.name == "projects" else p.parent.name

        projects.append({
            "id": p.name,
            "name": title,
            "slug": p.name,
            "workspace": ws_label,
            "path": str(p),
            "has_pdf": pdf_file.exists(),
            "page_count": page_count,
            "doc_class": doc_class,
            "updated_at": mtime,
            "updated_at_str": updated_str,
            "preview": tex_preview,
        })

    projects.sort(key=lambda x: x["updated_at"], reverse=True)
    return projects


def ensure_standalone_server(extra_cwd: Optional[Path] = None) -> Dict:
    """Starts the predictable-port standalone server if no fixed-port server is active."""
    register_workspace_dir(extra_cwd or Path.cwd())

    existing_fixed = find_running_fixed_port()
    if existing_fixed:
        return {
            "status": "already_running",
            "port": existing_fixed,
            "url": f"http://127.0.0.1:{existing_fixed}",
        }

    port = find_free_port()
    server_script = SCRIPTS_DIR / "server.py"
    log_file = SCRIPTS_DIR / "server.log"

    env = os.environ.copy()
    env.pop("ANTIGRAVITY_SIDECAR_WEB_PORT", None)
    env["LATEX_STUDIO_PORT"] = str(port)
    env["LATEX_STUDIO_PROJECTS_DIR"] = str(get_default_creation_root(extra_dir=extra_cwd))

    creationflags = 0
    if sys.platform == "win32":
        creationflags = subprocess.CREATE_NO_WINDOW | subprocess.DETACHED_PROCESS

    log_fp = open(log_file, "a", encoding="utf-8")
    proc = subprocess.Popen(
        [sys.executable, str(server_script)],
        stdin=subprocess.DEVNULL,
        stdout=log_fp,
        stderr=log_fp,
        env=env,
        creationflags=creationflags,
    )

    for _ in range(40):
        time.sleep(0.15)
        if is_server_healthy(port, timeout=0.5):
            save_runtime_state({"standalone_port": port, "standalone_pid": proc.pid})
            return {
                "status": "started",
                "pid": proc.pid,
                "port": port,
                "url": f"http://127.0.0.1:{port}",
            }

    return {
        "status": "error",
        "port": port,
        "message": "Failed to start server. Check server.log",
    }
