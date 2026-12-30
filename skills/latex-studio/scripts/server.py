import os
import sys
import json
import time
import base64
import io
import shutil
import zipfile
import subprocess
import threading
import urllib.parse
from pathlib import Path
from typing import Optional, List
from pydantic import BaseModel
from fastapi import FastAPI, Request, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import Response, FileResponse, StreamingResponse, HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
import pypdfium2 as pdfium
import uvicorn

SCRIPTS_DIR = Path(__file__).resolve().parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import runtime_utils
import cloud_sync

TECTONIC_BIN = runtime_utils.find_tectonic_bin()
PROJECTS_ROOT = runtime_utils.DEFAULT_PROJECTS_ROOT
DOWNLOADS_DIRS = runtime_utils.get_downloads_folders()
PRIMARY_DOWNLOADS_DIR = DOWNLOADS_DIRS[0]

# Watchdog state
last_heartbeat_time = time.time()
disconnect_time: Optional[float] = None
is_shutting_down = False
INITIAL_GRACE_PERIOD = 600  # 10 minutes initial grace period to allow opening UI
INACTIVITY_TIMEOUT = 300    # 5 minutes of no heartbeats before shutdown
DISCONNECT_BUFFER = 60      # 60 seconds buffer after client disconnect before shutdown

def inactivity_watchdog():
    """Shuts down server automatically if client stops sending heartbeats (e.g. Studio closed)."""
    global is_shutting_down, last_heartbeat_time, disconnect_time
    start_time = time.time()
    while not is_shutting_down:
        time.sleep(2)
        if (time.time() - start_time) < INITIAL_GRACE_PERIOD:
            continue

        now = time.time()
        if disconnect_time is not None:
            if (now - disconnect_time) > DISCONNECT_BUFFER:
                print(f"[Watchdog] Studio tab closed. Disconnect buffer ({DISCONNECT_BUFFER}s) expired. Shutting down server gracefully.")
                is_shutting_down = True
                os._exit(0)
        else:
            elapsed = now - last_heartbeat_time
            if elapsed > INACTIVITY_TIMEOUT:
                print(f"[Watchdog] Inactivity detected ({round(elapsed)}s since last heartbeat). Shutting down server gracefully.")
                is_shutting_down = True
                os._exit(0)

def start_inactivity_watchdog():
    """Starts inactivity watchdog only when standalone server is run."""
    t = threading.Thread(target=inactivity_watchdog, daemon=True)
    t.start()

app = FastAPI(title="Antigravity LaTeX Studio Engine")
app.add_middleware(
    CORSMiddleware,
    allow_origin_regex=r"^(https?://(127\.0\.0\.1|localhost)(:\d+)?)?$|^null$",
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)

STATIC_DIR = Path(__file__).parent / "static"
STATIC_DIR.mkdir(parents=True, exist_ok=True)
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")

TEMPLATES = {
    "ieee": r"""\documentclass[10pt,journal,compsoc]{IEEEtran}
\usepackage{amsmath,amssymb,amsfonts}
\usepackage{graphicx}
\usepackage{cite}
\usepackage{booktabs}

\title{Your Research Paper Title Goes Here}
\author{First Author \and Second Author}

\begin{document}
\maketitle

\begin{abstract}
Write a concise summary of your research methodology, findings, and contributions here.
\end{abstract}

\section{Introduction}
Introduction text with mathematical formulation:
\begin{equation}
E = mc^2
\end{equation}

\section{Methodology}
Detail your experimental setup and algorithms.

\bibliographystyle{plain}
\bibliography{references}

\end{document}
""",
    "report": r"""\documentclass[12pt]{article}
\usepackage{amsmath,amssymb}
\usepackage{graphicx}
\usepackage{geometry}
\geometry{a4paper, margin=1in}

\title{Academic Project Report}
\author{Your Name}
\date{\today}

\begin{document}
\maketitle

\begin{abstract}
Abstract for the academic project report goes here.
\end{abstract}

\section{Introduction}
Introduce the problem statement and background.

\section{Theoretical Background}
Formulation and analysis:
\begin{equation}
f(x) = \int_{-\infty}^{\infty} e^{-t^2} \, \mathrm{d}t = \sqrt{\pi}
\end{equation}

\section{Conclusion}
Summary of outcomes and future directions.

\bibliographystyle{plain}
\bibliography{references}

\end{document}
""",
    "blank": r"""\documentclass[11pt]{article}
\usepackage{amsmath,amssymb}
\usepackage{graphicx}

\title{Untitled Document}
\author{Author Name}
\date{\today}

\begin{document}
\maketitle

Start writing your document here...

\end{document}
"""
}

class CompileRequest(BaseModel):
    project_id: str
    code: str
    filename: str = "main.tex"
    expected_hash: Optional[str] = None
    force: bool = False

class CreateProjectRequest(BaseModel):
    name: str
    template: str = "ieee"
    workspace_dir: str = ""

class RenameProjectRequest(BaseModel):
    new_name: str

class OpenExplorerRequest(BaseModel):
    file_type: str = "zip"
    project_id: str

class CreateFileRequest(BaseModel):
    path: str
    content: str = ""

class CreateFolderRequest(BaseModel):
    path: str

class UploadAssetItem(BaseModel):
    name: str
    data_base64: str
    relative_path: str = ""

class UploadFilesRequest(BaseModel):
    folder: str = ""
    files: List[UploadAssetItem]

class MoveEntryRequest(BaseModel):
    source_path: str
    target_folder: str = ""

class RenameEntryRequest(BaseModel):
    path: str
    new_name: str

class DeleteEntryRequest(BaseModel):
    path: str

class CloudSessionRequest(BaseModel):
    action: str = "login"
    username: str
    password: str
    api_base: str = ""

class CloudSyncRequest(BaseModel):
    resolution: Optional[str] = None

class CloudLinkRequest(BaseModel):
    title: str = ""

class CloudCloneRequest(BaseModel):
    cloud_project_id: str
    workspace_dir: str = ""

def _content_disposition_attachment(filename: str) -> str:
    ascii_fb = "".join(c if 32 <= ord(c) < 127 and c not in ('"', '\\') else "_" for c in filename) or "download"
    utf8_enc = urllib.parse.quote(filename, safe="")
    return f'attachment; filename="{ascii_fb}"; filename*=UTF-8\'\'{utf8_enc}'

def _resolve_project_dir(project_id: str) -> Optional[Path]:
    if not runtime_utils.is_valid_project_id(project_id):
        return None
    return runtime_utils.find_project_dir(project_id)

def _read_project_files_payload(p_dir: Path):
    file_names = runtime_utils.list_project_text_files(p_dir)
    files = {}
    file_hashes = {}
    file_mtimes = {}
    for rel in file_names:
        fp = p_dir / rel
        if fp.exists() and fp.is_file():
            try:
                with open(fp, "r", encoding="utf-8", errors="ignore") as f:
                    files[rel] = f.read()
                st = runtime_utils.get_file_state(fp)
                file_hashes[rel] = st["hash"]
                file_mtimes[rel] = st["mtime"]
            except Exception:
                files[rel] = ""
                file_hashes[rel] = ""
                file_mtimes[rel] = 0.0
        else:
            files[rel] = ""
            file_hashes[rel] = ""
            file_mtimes[rel] = 0.0
    return file_names, files, file_hashes, file_mtimes

def _read_pdf_info(pdf_path: Path):
    if not pdf_path.exists():
        return "", 0, "", 0.0
    pdf_bytes = b""
    page_count = 0
    try:
        with open(pdf_path, "rb") as f:
            pdf_bytes = f.read()
        doc = pdfium.PdfDocument(pdf_bytes)
        page_count = len(doc)
        doc.close()
    except Exception:
        page_count = 1 if pdf_bytes else 0
    st = runtime_utils.get_file_state(pdf_path)
    return base64.b64encode(pdf_bytes).decode("utf-8"), page_count, st["hash"], st["mtime"]

def generate_overleaf_zip_bytes(p_dir: Path) -> bytes:
    zip_buf = io.BytesIO()
    with zipfile.ZipFile(zip_buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for root, dirs, files in os.walk(p_dir):
            dirs[:] = [d for d in sorted(dirs) if d not in runtime_utils.IGNORED_DIR_NAMES and not d.startswith(".")]
            for file in sorted(files):
                if file in runtime_utils.ZIP_EXCLUDED_FILES:
                    continue
                if Path(file).suffix.lower() in runtime_utils.ZIP_EXCLUDED_EXTENSIONS:
                    continue
                file_path = Path(root) / file
                rel_path = file_path.relative_to(p_dir)
                zf.write(file_path, arcname=rel_path.as_posix())
    zip_buf.seek(0)
    return zip_buf.getvalue()

@app.get("/favicon.ico", include_in_schema=False)
def favicon():
    return Response(status_code=204)

@app.get("/", response_class=HTMLResponse)
def index(request: Request):
    global last_heartbeat_time
    last_heartbeat_time = time.time()
    target_proj = request.query_params.get("project")
    if not target_proj:
        conv_id = request.query_params.get("conversationId") or os.environ.get("ANTIGRAVITY_CONVERSATION_ID")
        target_proj = runtime_utils.get_conversation_project(conv_id)
    try:
        import build_ui
        base_url = str(request.base_url).rstrip("/")
        rendered_html, _, _, _ = build_ui.render_studio_html(
            project_id=target_proj,
            api_base_url=base_url if base_url.startswith("http") else None,
        )
        return HTMLResponse(content=rendered_html, headers={"Cache-Control": "no-store"})
    except Exception:
        html_file = Path(__file__).parent / "latex_studio.html"
        if html_file.exists():
            with open(html_file, "r", encoding="utf-8") as f:
                return HTMLResponse(content=f.read(), headers={"Cache-Control": "no-store"})
        return "<h1>LaTeX Studio</h1><p>UI initialization error.</p>"

@app.get("/api/health")
def health():
    global last_heartbeat_time
    last_heartbeat_time = time.time()
    return {
        "status": "ok",
        "engine": runtime_utils.get_tectonic_version(TECTONIC_BIN),
        "projects_dir": str(runtime_utils.get_default_creation_root(create=False)),
        "search_roots": [str(r) for r in runtime_utils.get_search_roots()],
        "downloads_dir": str(PRIMARY_DOWNLOADS_DIR)
    }

@app.post("/api/heartbeat")
def heartbeat():
    global last_heartbeat_time, disconnect_time
    last_heartbeat_time = time.time()
    disconnect_time = None
    return {"status": "alive", "timestamp": last_heartbeat_time}

@app.post("/api/client-disconnect")
def client_disconnect():
    global disconnect_time
    if disconnect_time is None:
        disconnect_time = time.time()
        print(f"[Client] Disconnect reported by UI. Buffer countdown started ({DISCONNECT_BUFFER}s).")
    return {"status": "disconnect_acknowledged", "buffer_seconds": DISCONNECT_BUFFER}

@app.post("/api/shutdown")
def shutdown():
    global is_shutting_down
    is_shutting_down = True
    print("[Shutdown] Explicit shutdown requested by client.")
    def do_exit():
        time.sleep(0.3)
        os._exit(0)
    threading.Thread(target=do_exit).start()
    return {"status": "shutting_down"}

@app.get("/api/projects")
def list_projects():
    global last_heartbeat_time
    last_heartbeat_time = time.time()
    projects = runtime_utils.collect_projects_metadata()
    return {"projects": projects, "downloads_dir": str(PRIMARY_DOWNLOADS_DIR)}

@app.get("/api/projects/{project_id}/status")
def get_project_status(project_id: str):
    """Lightweight disk-sync endpoint returning SHA-256 hashes and mtimes without PDF payload."""
    global last_heartbeat_time
    last_heartbeat_time = time.time()

    p_dir = _resolve_project_dir(project_id)
    if not p_dir or not p_dir.exists():
        raise HTTPException(status_code=404, detail="Project not found")

    file_names = runtime_utils.list_project_text_files(p_dir)
    file_hashes = {}
    file_mtimes = {}
    for rel in file_names:
        st = runtime_utils.get_file_state(p_dir / rel)
        file_hashes[rel] = st["hash"]
        file_mtimes[rel] = st["mtime"]

    pdf_st = runtime_utils.get_file_state(p_dir / "main.pdf")
    tree = runtime_utils.list_project_tree(p_dir)
    return {
        "id": p_dir.name,
        "files": file_names,
        "file_hashes": file_hashes,
        "file_mtimes": file_mtimes,
        "tree_hash": runtime_utils.compute_tree_signature(tree),
        "pdf_hash": pdf_st["hash"],
        "pdf_mtime": pdf_st["mtime"],
        "has_pdf": pdf_st["exists"],
        "cloud": cloud_sync.get_project_cloud_info(p_dir),
    }

@app.post("/api/projects/{project_id}/rename")
def rename_project(project_id: str, req: RenameProjectRequest):
    global last_heartbeat_time
    last_heartbeat_time = time.time()

    p_dir = _resolve_project_dir(project_id)
    if not p_dir or not p_dir.exists():
        raise HTTPException(status_code=404, detail="Project not found")

    new_title = req.new_name.strip()
    if not new_title:
        raise HTTPException(status_code=400, detail="New project name cannot be empty")

    new_slug = runtime_utils.slugify_project_name(new_title, fallback=p_dir.name)

    final_id = p_dir.name
    final_dir = p_dir
    if new_slug != p_dir.name:
        cand_dir = p_dir.parent / new_slug
        is_case_only = cand_dir.name.lower() == p_dir.name.lower()
        if is_case_only or not cand_dir.exists():
            try:
                if is_case_only and os.name == "nt":
                    tmp_dir = p_dir.parent / f".ren_{os.getpid()}_{int(time.time() * 1000)}"
                    p_dir.rename(tmp_dir)
                    tmp_dir.rename(cand_dir)
                else:
                    p_dir.rename(cand_dir)
                final_id = new_slug
                final_dir = cand_dir
                runtime_utils.update_conversation_project_id(p_dir.name, final_id)
            except Exception as e:
                print(f"[Rename] Folder rename skipped ({e}), metadata updated.")

    meta_file = final_dir / "metadata.json"
    meta_data = {}
    if meta_file.exists():
        try:
            with open(meta_file, "r", encoding="utf-8") as mf:
                meta_data = json.load(mf)
        except Exception:
            pass
    meta_data["title"] = new_title
    meta_data["updated_at"] = time.time()
    try:
        with open(meta_file, "w", encoding="utf-8") as mf:
            json.dump(meta_data, mf, indent=2)
    except Exception as e:
        print(f"[Rename] Could not write metadata.json: {e}")

    return {"success": True, "id": final_id, "name": new_title}

def handle_remove_readonly(func, path, exc):
    import stat
    try:
        os.chmod(path, stat.S_IWRITE)
        func(path)
    except Exception:
        pass

@app.post("/api/projects/{project_id}/delete")
def delete_project(project_id: str):
    global last_heartbeat_time
    last_heartbeat_time = time.time()
    import gc
    import stat

    p_dir = _resolve_project_dir(project_id)
    if not p_dir or not p_dir.exists():
        raise HTTPException(status_code=404, detail="Project not found")

    gc.collect()

    deleted = False
    last_err = None
    for _ in range(4):
        try:
            for root, _, files in os.walk(p_dir):
                for f in files:
                    try:
                        os.chmod(os.path.join(root, f), stat.S_IWRITE)
                    except Exception:
                        pass
            if sys.version_info >= (3, 12):
                shutil.rmtree(str(p_dir), onexc=handle_remove_readonly)
            else:
                shutil.rmtree(str(p_dir), onerror=handle_remove_readonly)
            deleted = True
            break
        except Exception as e:
            last_err = e
            gc.collect()
            time.sleep(0.15)

    if not deleted and p_dir.exists():
        try:
            trash_dir = p_dir.parent / ".trash"
            trash_dir.mkdir(exist_ok=True)
            trash_target = trash_dir / f"{p_dir.name}_{int(time.time())}"
            shutil.move(str(p_dir), str(trash_target))
            deleted = True
            def cleanup_trash():
                time.sleep(2)
                try:
                    shutil.rmtree(str(trash_target), ignore_errors=True)
                except Exception:
                    pass
            threading.Thread(target=cleanup_trash, daemon=True).start()
        except Exception as e:
            raise HTTPException(status_code=500, detail=f"Failed to delete project: {last_err or e}")

    return {"success": True, "deleted": p_dir.name}

@app.post("/api/projects/{project_id}/duplicate")
def duplicate_project(project_id: str):
    global last_heartbeat_time
    last_heartbeat_time = time.time()

    p_dir = _resolve_project_dir(project_id)
    if not p_dir or not p_dir.exists():
        raise HTTPException(status_code=404, detail="Project not found")

    copy_slug = f"{p_dir.name}_copy"
    target = p_dir.parent / copy_slug
    idx = 1
    while target.exists():
        copy_slug = f"{p_dir.name}_copy_{idx}"
        target = p_dir.parent / copy_slug
        idx += 1

    try:
        shutil.copytree(
            str(p_dir),
            str(target),
            ignore=shutil.ignore_patterns(
                "latex_studio.html", "*.html", "*.htm", ".trash", "__pycache__", "*.synctex", "*.synctex.gz"
            ),
        )
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to duplicate project: {e}")

    title = f"{p_dir.name.replace('_', ' ').title()} (Copy)"
    meta_file = target / "metadata.json"
    try:
        with open(meta_file, "w", encoding="utf-8") as mf:
            json.dump({"title": title, "updated_at": time.time()}, mf, indent=2)
    except Exception:
        pass

    return {"success": True, "id": copy_slug, "name": title}

@app.post("/api/projects/new")
def create_project(req: CreateProjectRequest):
    global last_heartbeat_time
    last_heartbeat_time = time.time()

    slug = runtime_utils.slugify_project_name(req.name, fallback=f"project_{int(time.time())}")

    extra_ws = Path(req.workspace_dir) if req.workspace_dir else None
    if extra_ws and extra_ws.exists():
        runtime_utils.register_workspace_dir(extra_ws)

    base_root = runtime_utils.get_default_creation_root(extra_dir=extra_ws, create=True)
    p_dir = base_root / slug
    if p_dir.exists():
        slug = f"{slug}_{int(time.time()) % 1000}"
        p_dir = base_root / slug

    p_dir.mkdir(parents=True, exist_ok=True)
    (p_dir / "figures").mkdir(exist_ok=True)

    template_code = TEMPLATES.get(req.template, TEMPLATES["blank"])
    tex_path = p_dir / "main.tex"
    with open(tex_path, "w", encoding="utf-8") as f:
        f.write(template_code)

    bib_path = p_dir / "references.bib"
    with open(bib_path, "w", encoding="utf-8") as f:
        f.write(r"""@article{sample2026,
  title={Advanced Machine Learning Methods},
  author={Author, Example and Coauthor, Another},
  journal={Journal of AI Research},
  volume={1},
  pages={1--10},
  year={2026}
}
""")

    meta_path = p_dir / "metadata.json"
    try:
        with open(meta_path, "w", encoding="utf-8") as mf:
            json.dump({"title": req.name, "updated_at": time.time()}, mf, indent=2)
    except Exception:
        pass

    runtime_utils.compile_tex_with_tectonic(TECTONIC_BIN, tex_path, p_dir, prefer_cached=True)
    return {"id": slug, "name": req.name, "created": True, "path": str(p_dir)}

@app.get("/api/projects/{project_id}")
def get_project(project_id: str):
    global last_heartbeat_time
    last_heartbeat_time = time.time()

    p_dir = _resolve_project_dir(project_id)
    if not p_dir or not p_dir.exists():
        raise HTTPException(status_code=404, detail="Project not found")

    canonical_id = p_dir.name
    title = canonical_id.replace("_", " ").title()
    meta_file = p_dir / "metadata.json"
    if meta_file.exists():
        try:
            with open(meta_file, "r", encoding="utf-8") as mf:
                mdata = json.load(mf)
                if mdata.get("title"):
                    title = mdata["title"]
        except Exception:
            pass

    file_names, files, file_hashes, file_mtimes = _read_project_files_payload(p_dir)
    pdf_base64, page_count, pdf_hash, pdf_mtime = _read_pdf_info(p_dir / "main.pdf")

    figures = []
    fig_dir = p_dir / "figures"
    if fig_dir.exists():
        figures = sorted(f.name for f in fig_dir.iterdir() if f.is_file())
    tree = runtime_utils.list_project_tree(p_dir)

    return {
        "id": canonical_id,
        "name": title,
        "code": files.get("main.tex", ""),
        "bib_code": files.get("references.bib", ""),
        "files": file_names,
        "file_contents": files,
        "file_hashes": file_hashes,
        "file_mtimes": file_mtimes,
        "tree": tree,
        "tree_hash": runtime_utils.compute_tree_signature(tree),
        "pdf_base64": pdf_base64,
        "pdf_hash": pdf_hash,
        "pdf_mtime": pdf_mtime,
        "figures": figures,
        "page_count": page_count,
        "downloads_dir": str(PRIMARY_DOWNLOADS_DIR),
        "cloud": cloud_sync.get_project_cloud_info(p_dir),
    }

@app.get("/api/projects/{project_id}/tree")
def get_project_tree(project_id: str):
    """Returns Overleaf-style nested file & folder tree for the project."""
    global last_heartbeat_time
    last_heartbeat_time = time.time()
    p_dir = _resolve_project_dir(project_id)
    if not p_dir or not p_dir.exists():
        raise HTTPException(status_code=404, detail="Project not found")
    tree = runtime_utils.list_project_tree(p_dir)
    return {
        "id": p_dir.name,
        "tree": tree,
        "tree_hash": runtime_utils.compute_tree_signature(tree),
    }

@app.post("/api/projects/{project_id}/files/create")
def create_project_file(project_id: str, req: CreateFileRequest):
    """Creates a new editable file (and parent folders if needed) inside the project."""
    global last_heartbeat_time
    last_heartbeat_time = time.time()
    p_dir = _resolve_project_dir(project_id)
    if not p_dir or not p_dir.exists():
        raise HTTPException(status_code=404, detail="Project not found")

    raw_path = (req.path or "").strip()
    if not raw_path:
        raise HTTPException(status_code=400, detail="File path cannot be empty")
    # Default to .tex when user types a bare name without extension
    if "." not in Path(raw_path.replace("\\", "/")).name:
        raw_path = raw_path + ".tex"

    target = runtime_utils.resolve_safe_project_file(p_dir, raw_path)
    if not target:
        raise HTTPException(status_code=400, detail="Invalid file path or unsupported extension (.tex, .bib, .sty, .cls, .txt, .md, .bst, .def, .cfg)")
    if target.exists():
        raise HTTPException(status_code=409, detail="A file with that name already exists")

    target.parent.mkdir(parents=True, exist_ok=True)
    runtime_utils.write_text_preserving_eol(target, req.content or "")
    rel = target.relative_to(p_dir.resolve()).as_posix()
    st = runtime_utils.get_file_state(target)
    tree = runtime_utils.list_project_tree(p_dir)
    file_names = runtime_utils.list_project_text_files(p_dir)
    return {
        "success": True,
        "path": rel,
        "content": req.content or "",
        "file_hash": st["hash"],
        "files": file_names,
        "tree": tree,
        "tree_hash": runtime_utils.compute_tree_signature(tree),
    }

@app.post("/api/projects/{project_id}/folders/create")
def create_project_folder(project_id: str, req: CreateFolderRequest):
    """Creates a folder (and nested parents) inside the project."""
    global last_heartbeat_time
    last_heartbeat_time = time.time()
    p_dir = _resolve_project_dir(project_id)
    if not p_dir or not p_dir.exists():
        raise HTTPException(status_code=404, detail="Project not found")

    target = runtime_utils.resolve_safe_project_entry(p_dir, req.path, allow_dir=True, require_allowed_ext=False)
    if not target:
        raise HTTPException(status_code=400, detail="Invalid folder name or path")
    if target.exists() and target.is_file():
        raise HTTPException(status_code=409, detail="A file with that name already exists")

    target.mkdir(parents=True, exist_ok=True)
    rel = target.relative_to(p_dir.resolve()).as_posix()
    tree = runtime_utils.list_project_tree(p_dir)
    return {
        "success": True,
        "path": rel,
        "tree": tree,
        "tree_hash": runtime_utils.compute_tree_signature(tree),
    }

@app.post("/api/projects/{project_id}/files/upload")
def upload_project_files(project_id: str, req: UploadFilesRequest):
    """Uploads any safe files or nested folders into the chosen folder (or root when folder='')."""
    global last_heartbeat_time
    last_heartbeat_time = time.time()
    p_dir = _resolve_project_dir(project_id)
    if not p_dir or not p_dir.exists():
        raise HTTPException(status_code=404, detail="Project not found")

    base = p_dir.resolve()
    folder_raw = (req.folder or "").strip().replace("\\", "/").strip("/")
    if folder_raw:
        dest_dir = runtime_utils.resolve_safe_project_entry(p_dir, folder_raw, allow_dir=True, require_allowed_ext=False)
        if not dest_dir:
            raise HTTPException(status_code=400, detail="Invalid target folder")
    else:
        dest_dir = base
    dest_dir.mkdir(parents=True, exist_ok=True)
    dest_prefix = "" if dest_dir == base else dest_dir.relative_to(base).as_posix()

    saved_paths: List[str] = []
    skipped: List[str] = []
    for item in (req.files or []):
        raw_rel = (item.relative_path or item.name or "").replace("\\", "/").strip()
        raw_rel = raw_rel.lstrip("/")
        if not raw_rel:
            skipped.append(item.name or "(empty)")
            continue
        parts = [pt.strip() for pt in raw_rel.split("/") if pt.strip()]
        if not parts or any(pt in (".", "..") or pt.startswith(".") or pt in runtime_utils.IGNORED_DIR_NAMES or ":" in pt for pt in parts):
            skipped.append(item.name)
            continue
        target_rel = "/".join([*([dest_prefix] if dest_prefix else []), *parts])
        target = runtime_utils.resolve_safe_project_entry(p_dir, target_rel, allow_dir=False, require_allowed_ext=True)
        if not target:
            skipped.append(item.name)
            continue
        raw_b64 = item.data_base64 or ""
        if "," in raw_b64 and raw_b64.startswith("data:"):
            raw_b64 = raw_b64.split(",", 1)[1]
        try:
            content_bytes = base64.b64decode(raw_b64)
        except Exception:
            skipped.append(item.name)
            continue
        if len(content_bytes) > runtime_utils.MAX_UPLOAD_BYTES:
            skipped.append(f"{item.name} (>25MB)")
            continue
        target.parent.mkdir(parents=True, exist_ok=True)
        with open(target, "wb") as f:
            f.write(content_bytes)
        saved_paths.append(target.relative_to(base).as_posix())

    tree = runtime_utils.list_project_tree(p_dir)
    file_names = runtime_utils.list_project_text_files(p_dir)
    return {
        "success": len(saved_paths) > 0,
        "folder": dest_prefix,
        "saved": saved_paths,
        "skipped": skipped,
        "files": file_names,
        "tree": tree,
        "tree_hash": runtime_utils.compute_tree_signature(tree),
    }

@app.post("/api/projects/{project_id}/entries/move")
def move_project_entry(project_id: str, req: MoveEntryRequest):
    """Moves a file or folder into another folder (or root when target_folder='') inside the project."""
    global last_heartbeat_time
    last_heartbeat_time = time.time()
    p_dir = _resolve_project_dir(project_id)
    if not p_dir or not p_dir.exists():
        raise HTTPException(status_code=404, detail="Project not found")

    base = p_dir.resolve()
    src = runtime_utils.resolve_safe_project_entry(p_dir, req.source_path, allow_dir=True, require_allowed_ext=False)
    if not src or not src.exists():
        raise HTTPException(status_code=404, detail="Source file or folder not found")

    target_raw = (req.target_folder or "").strip().replace("\\", "/").strip("/")
    if target_raw:
        dest_dir = runtime_utils.resolve_safe_project_entry(p_dir, target_raw, allow_dir=True, require_allowed_ext=False)
        if not dest_dir or not dest_dir.exists() or not dest_dir.is_dir():
            raise HTTPException(status_code=400, detail="Destination folder not found")
    else:
        dest_dir = base

    # Prevent moving a folder into itself or one of its own descendants
    if src.is_dir() and (dest_dir == src or src in dest_dir.parents):
        raise HTTPException(status_code=400, detail="Cannot move a folder into itself or its subfolder")

    dst = dest_dir / src.name
    try:
        dst.resolve().relative_to(base)
    except Exception:
        raise HTTPException(status_code=400, detail="Invalid destination path")

    old_rel = src.relative_to(base).as_posix()
    new_rel = dst.relative_to(base).as_posix()
    if dst.resolve() == src.resolve():
        tree = runtime_utils.list_project_tree(p_dir)
        return {
            "success": True,
            "moved": False,
            "old_path": old_rel,
            "new_path": new_rel,
            "files": runtime_utils.list_project_text_files(p_dir),
            "tree": tree,
            "tree_hash": runtime_utils.compute_tree_signature(tree),
        }

    if dst.exists():
        raise HTTPException(status_code=409, detail=f'"{src.name}" already exists in the destination folder')

    try:
        shutil.move(str(src), str(dst))
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Move failed: {e}")

    tree = runtime_utils.list_project_tree(p_dir)
    file_names = runtime_utils.list_project_text_files(p_dir)
    return {
        "success": True,
        "moved": True,
        "old_path": old_rel,
        "new_path": new_rel,
        "target_folder": "" if dest_dir == base else dest_dir.relative_to(base).as_posix(),
        "files": file_names,
        "tree": tree,
        "tree_hash": runtime_utils.compute_tree_signature(tree),
    }

@app.post("/api/projects/{project_id}/entries/rename")
def rename_project_entry(project_id: str, req: RenameEntryRequest):
    """Renames a file or folder strictly inside the project directory."""
    global last_heartbeat_time
    last_heartbeat_time = time.time()
    p_dir = _resolve_project_dir(project_id)
    if not p_dir or not p_dir.exists():
        raise HTTPException(status_code=404, detail="Project not found")

    src = runtime_utils.resolve_safe_project_entry(p_dir, req.path, allow_dir=True, require_allowed_ext=False)
    if not src or not src.exists():
        raise HTTPException(status_code=404, detail="File or folder not found")

    new_name = (req.new_name or "").strip().replace("\\", "/").strip("/")
    if not new_name or "/" in new_name or new_name in (".", "..") or new_name.startswith(".") or ":" in new_name:
        raise HTTPException(status_code=400, detail="Invalid new name")

    dst = src.parent / new_name
    try:
        dst.resolve().relative_to(p_dir.resolve())
    except Exception:
        raise HTTPException(status_code=400, detail="Invalid destination path")

    if src.is_file() and not runtime_utils.is_allowed_tree_file(dst):
        raise HTTPException(status_code=400, detail="Unsupported or restricted file name/extension")

    is_case_only = src.name.lower() == dst.name.lower() and src.name != dst.name
    if dst.exists() and not is_case_only:
        raise HTTPException(status_code=409, detail="An entry with that name already exists")

    try:
        if is_case_only and os.name == "nt":
            tmp = src.parent / f".ren_{os.getpid()}_{int(time.time() * 1000)}"
            src.rename(tmp)
            tmp.rename(dst)
        else:
            src.rename(dst)
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Rename failed: {e}")

    base = p_dir.resolve()
    tree = runtime_utils.list_project_tree(p_dir)
    file_names = runtime_utils.list_project_text_files(p_dir)
    return {
        "success": True,
        "old_path": src.relative_to(base).as_posix(),
        "new_path": dst.relative_to(base).as_posix(),
        "files": file_names,
        "tree": tree,
        "tree_hash": runtime_utils.compute_tree_signature(tree),
    }

@app.post("/api/projects/{project_id}/entries/delete")
def delete_project_entry(project_id: str, req: DeleteEntryRequest):
    """Deletes a file or folder strictly inside the project directory."""
    global last_heartbeat_time
    last_heartbeat_time = time.time()
    p_dir = _resolve_project_dir(project_id)
    if not p_dir or not p_dir.exists():
        raise HTTPException(status_code=404, detail="Project not found")

    target = runtime_utils.resolve_safe_project_entry(p_dir, req.path, allow_dir=True, require_allowed_ext=False)
    if not target or not target.exists():
        raise HTTPException(status_code=404, detail="File or folder not found")

    try:
        if target.is_dir():
            shutil.rmtree(target)
        else:
            target.unlink()
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Delete failed: {e}")

    tree = runtime_utils.list_project_tree(p_dir)
    file_names = runtime_utils.list_project_text_files(p_dir)
    return {
        "success": True,
        "deleted": req.path,
        "files": file_names,
        "tree": tree,
        "tree_hash": runtime_utils.compute_tree_signature(tree),
    }

@app.get("/api/projects/{project_id}/assets")
def serve_project_asset(project_id: str, path: str):
    """Serves an image or PDF figure strictly inside the project directory for in-studio preview."""
    import mimetypes
    global last_heartbeat_time
    last_heartbeat_time = time.time()
    p_dir = _resolve_project_dir(project_id)
    if not p_dir or not p_dir.exists():
        raise HTTPException(status_code=404, detail="Project not found")

    target = runtime_utils.resolve_safe_project_entry(p_dir, path, allow_dir=False, require_allowed_ext=True)
    if not target or not target.exists() or not target.is_file():
        raise HTTPException(status_code=404, detail="Asset not found")

    media_type, _ = mimetypes.guess_type(str(target))
    is_inline = target.suffix.lower() in (runtime_utils.IMAGE_EXTENSIONS | {".pdf"})
    headers = {"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"}
    if target.suffix.lower() == ".svg":
        headers["Content-Security-Policy"] = "sandbox"
    if not is_inline:
        headers["Content-Disposition"] = _content_disposition_attachment(target.name)
    return FileResponse(
        path=target,
        media_type=media_type or "application/octet-stream",
        headers=headers,
    )

@app.get("/api/projects/{project_id}/synctex")
def synctex_lookup(project_id: str, page: int, x: float, y: float):
    """Inverse search: maps PDF coordinates (page, x_bp, y_bp from top-left) to source file & line."""
    global last_heartbeat_time
    last_heartbeat_time = time.time()

    p_dir = _resolve_project_dir(project_id)
    if not p_dir or not p_dir.exists():
        raise HTTPException(status_code=404, detail="Project not found")
    if page < 1:
        raise HTTPException(status_code=400, detail="Page must be >= 1")

    hit = runtime_utils.resolve_synctex_location(p_dir, page, x, y)
    if not hit:
        return {"found": False}
    return {"found": True, **hit}

@app.post("/api/compile")
def compile_project(req: CompileRequest):
    global last_heartbeat_time
    last_heartbeat_time = time.time()

    if not runtime_utils.is_valid_project_id(req.project_id):
        raise HTTPException(status_code=400, detail="Invalid project_id")

    p_dir = _resolve_project_dir(req.project_id)
    if not p_dir:
        raise HTTPException(status_code=404, detail="Project not found")
    if not p_dir.exists():
        raise HTTPException(status_code=404, detail="Project not found")

    lock = cloud_sync.get_project_lock(p_dir)
    with lock:
        target_path = runtime_utils.resolve_safe_project_file(p_dir, req.filename)
        if not target_path:
            raise HTTPException(status_code=400, detail="Invalid or unsupported filename")

        norm_filename = target_path.relative_to(p_dir.resolve()).as_posix()

        # Optimistic concurrency protection: prevent stale browser buffers from silently overwriting external edits!
        if req.expected_hash and not req.force and target_path.exists():
            disk_state = runtime_utils.get_file_state(target_path)
            if disk_state["hash"] and disk_state["hash"] != req.expected_hash:
                try:
                    disk_code = target_path.read_text(encoding="utf-8", errors="ignore")
                except Exception:
                    disk_code = ""
                pdf_base64, page_count, pdf_hash, pdf_mtime = _read_pdf_info(p_dir / "main.pdf")
                return JSONResponse(
                    status_code=409,
                    content={
                        "success": False,
                        "conflict": True,
                        "filename": norm_filename,
                        "disk_code": disk_code,
                        "disk_hash": disk_state["hash"],
                        "disk_mtime": disk_state["mtime"],
                        "pdf_base64": pdf_base64,
                        "page_count": page_count,
                        "pdf_hash": pdf_hash,
                        "pdf_mtime": pdf_mtime,
                        "error": f"{norm_filename} was modified externally on disk. Choose whether to reload the disk version or overwrite with your edits.",
                    },
                )

        runtime_utils.write_text_preserving_eol(target_path, req.code)

        new_file_state = runtime_utils.get_file_state(target_path)
        main_tex = p_dir / "main.tex"
        if not main_tex.exists() and target_path.suffix.lower() == ".tex":
            main_tex = target_path
        proc, compile_time = runtime_utils.compile_tex_with_tectonic(
            TECTONIC_BIN, main_tex, p_dir, prefer_cached=True, synctex=True
        )

        pdf_path = p_dir / f"{main_tex.stem}.pdf"
        if proc.returncode == 0 and pdf_path.exists():
            pdf_base64, page_count, pdf_hash, pdf_mtime = _read_pdf_info(pdf_path)
            if cloud_sync.get_project_cloud_info(p_dir):
                local_snap = cloud_sync.collect_local_syncable_files(p_dir)
                snap_hash = cloud_sync._compute_manifest_hash({k: v["sha256"] for k, v in local_snap.items()})
                def _bg_push_cache(proj_dir=p_dir, sh=snap_hash, ct=compile_time, pc=page_count):
                    with cloud_sync.get_project_lock(proj_dir):
                        fresh_client = cloud_sync.CloudClient.from_saved_auth()
                        if not fresh_client:
                            return
                        sres = cloud_sync.sync_before_compile(proj_dir, cloud_client=fresh_client)
                        if sres.get("conflict"):
                            return
                        cloud_sync.push_compiled_pdf_cache(
                            proj_dir, cloud_client=fresh_client, compile_time=ct, page_count=pc, source_hash=sh
                        )
                threading.Thread(target=_bg_push_cache, daemon=True).start()
            return {
                "success": True,
                "compile_time": compile_time,
                "page_count": page_count,
                "pdf_base64": pdf_base64,
                "pdf_hash": pdf_hash,
                "pdf_mtime": pdf_mtime,
                "file_hash": new_file_state["hash"],
                "file_mtime": new_file_state["mtime"],
                "filename": norm_filename,
                "stdout": proc.stdout,
            }
        else:
            error_text = (proc.stderr or "") + "\n" + (proc.stdout or "")
            error_lines = [l for l in error_text.splitlines() if "error:" in l.lower() or "fatal" in l.lower() or l.lstrip().startswith("!")]
            if not error_lines:
                error_lines = error_text.splitlines()[-12:]
            return {
                "success": False,
                "compile_time": compile_time,
                "file_hash": new_file_state["hash"],
                "file_mtime": new_file_state["mtime"],
                "filename": norm_filename,
                "error": "\n".join(error_lines),
                "stdout": proc.stdout,
            }

# Browser-native download endpoints
@app.get("/api/projects/{project_id}/download/pdf")
def download_pdf_stream(project_id: str):
    global last_heartbeat_time
    last_heartbeat_time = time.time()
    p_dir = _resolve_project_dir(project_id)
    if not p_dir:
        raise HTTPException(status_code=404, detail="Project not found")
    pdf_path = p_dir / "main.pdf"
    if not pdf_path.exists():
        raise HTTPException(status_code=404, detail="PDF not compiled yet")
    return FileResponse(
        path=str(pdf_path),
        filename=f"{p_dir.name}.pdf",
        media_type="application/pdf"
    )

@app.get("/api/projects/{project_id}/download/zip")
def download_zip_stream(project_id: str):
    global last_heartbeat_time
    last_heartbeat_time = time.time()
    p_dir = _resolve_project_dir(project_id)
    if not p_dir or not p_dir.exists():
        raise HTTPException(status_code=404, detail="Project not found")
    zip_bytes = generate_overleaf_zip_bytes(p_dir)
    return StreamingResponse(
        io.BytesIO(zip_bytes),
        media_type="application/zip",
        headers={"Content-Disposition": _content_disposition_attachment(f"{p_dir.name}_overleaf.zip")}
    )

@app.post("/api/projects/{project_id}/export-downloads")
def export_to_downloads(project_id: str):
    global last_heartbeat_time
    last_heartbeat_time = time.time()

    p_dir = _resolve_project_dir(project_id)
    if not p_dir or not p_dir.exists():
        raise HTTPException(status_code=404, detail="Project not found")

    canonical_id = p_dir.name
    pdf_src = p_dir / "main.pdf"
    zip_bytes = generate_overleaf_zip_bytes(p_dir)

    saved_locations = []
    for target_dir in DOWNLOADS_DIRS:
        try:
            target_dir.mkdir(parents=True, exist_ok=True)
            if pdf_src.exists():
                pdf_dest = target_dir / f"{canonical_id}.pdf"
                shutil.copy2(pdf_src, pdf_dest)

            zip_dest = target_dir / f"{canonical_id}_overleaf.zip"
            with open(zip_dest, "wb") as f:
                f.write(zip_bytes)
            saved_locations.append(str(target_dir))
        except Exception as e:
            print(f"Failed to copy to {target_dir}: {e}")

    primary_pdf = PRIMARY_DOWNLOADS_DIR / f"{canonical_id}.pdf"
    primary_zip = PRIMARY_DOWNLOADS_DIR / f"{canonical_id}_overleaf.zip"

    return {
        "success": True,
        "message": f"Saved directly to {PRIMARY_DOWNLOADS_DIR}",
        "downloads_dir": str(PRIMARY_DOWNLOADS_DIR),
        "pdf_file": str(primary_pdf),
        "zip_file": str(primary_zip),
        "pdf_filename": f"{canonical_id}.pdf",
        "zip_filename": f"{canonical_id}_overleaf.zip",
    }

@app.post("/api/open-explorer")
def open_explorer(req: OpenExplorerRequest):
    global last_heartbeat_time
    last_heartbeat_time = time.time()

    if not runtime_utils.is_valid_project_id(req.project_id):
        raise HTTPException(status_code=400, detail="Invalid project_id")

    if req.file_type == "pdf":
        target = PRIMARY_DOWNLOADS_DIR / f"{req.project_id}.pdf"
    else:
        target = PRIMARY_DOWNLOADS_DIR / f"{req.project_id}_overleaf.zip"

    try:
        if os.name == "nt":
            if target.exists():
                subprocess.Popen(["explorer.exe", f"/select,{target}"])
                return {"success": True, "opened": str(target)}
            subprocess.Popen(["explorer.exe", str(PRIMARY_DOWNLOADS_DIR)])
            return {"success": True, "opened": str(PRIMARY_DOWNLOADS_DIR)}
        elif sys.platform == "darwin":
            if target.exists():
                subprocess.Popen(["open", "-R", str(target)])
            else:
                subprocess.Popen(["open", str(PRIMARY_DOWNLOADS_DIR)])
            return {"success": True, "opened": str(target if target.exists() else PRIMARY_DOWNLOADS_DIR)}
        else:
            subprocess.Popen(["xdg-open", str(PRIMARY_DOWNLOADS_DIR)])
            return {"success": True, "opened": str(PRIMARY_DOWNLOADS_DIR)}
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Could not open file manager: {e}")

@app.get("/api/cloud/session")
def get_cloud_session():
    auth = cloud_sync.load_cloud_auth()
    if not auth:
        return {"signed_in": False, "api_base": cloud_sync.DEFAULT_COLLAB_API_BASE}
    return {
        "signed_in": True,
        "username": auth.get("username"),
        "user_id": auth.get("user_id"),
        "api_base": auth.get("api_base") or cloud_sync.DEFAULT_COLLAB_API_BASE,
        # access_token and refresh_token are stored in localStorage; do not expose via API
    }

@app.post("/api/cloud/session")
def set_cloud_session(req: CloudSessionRequest):
    api_base = (req.api_base or cloud_sync.DEFAULT_COLLAB_API_BASE).rstrip("/")
    client = cloud_sync.CloudClient(api_base=api_base)
    try:
        if req.action == "signup":
            session = client.signup(req.username, req.password)
        else:
            session = client.login(req.username, req.password)
    except cloud_sync.CloudAPIError as ce:
        raise HTTPException(status_code=ce.status_code, detail=ce.message)
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))
    auth = cloud_sync.save_cloud_auth(session, api_base=api_base)
    return {
        "signed_in": True,
        "username": auth["username"],
        "user_id": auth["user_id"],
        "api_base": auth["api_base"],
        # The UI needs the tokens from the local proxy login to persist its
        # own session (localStorage); the GET endpoint intentionally omits them.
        "access_token": auth["access_token"],
        "refresh_token": auth["refresh_token"],
    }

@app.delete("/api/cloud/session")
def delete_cloud_session():
    cloud_sync.clear_cloud_auth()
    return {"signed_in": False}

@app.post("/api/cloud/projects/{project_id}/link")
def link_local_project_cloud(project_id: str, req: CloudLinkRequest):
    p_dir = _resolve_project_dir(project_id)
    if not p_dir or not p_dir.exists():
        raise HTTPException(status_code=404, detail="Project not found")
    client = cloud_sync.CloudClient.from_saved_auth()
    if not client:
        raise HTTPException(status_code=401, detail="Please sign in to Cloud first")
    with cloud_sync.get_project_lock(p_dir):
        existing = cloud_sync.get_project_cloud_info(p_dir)
        if existing:
            return {"success": True, "already_linked": True, "cloud": existing}
        try:
            res = cloud_sync.link_project_to_cloud(p_dir, client, title=req.title or None)
            pdf_path = p_dir / "main.pdf"
            if pdf_path.exists():
                _, pc, _, _ = _read_pdf_info(pdf_path)
                local_snap = cloud_sync.collect_local_syncable_files(p_dir)
                snap_hash = cloud_sync._compute_manifest_hash({k: v["sha256"] for k, v in local_snap.items()})
                def _bg_init_cache(proj_dir=p_dir, sh=snap_hash, pages=pc):
                    c = cloud_sync.CloudClient.from_saved_auth()
                    if c:
                        cloud_sync.push_compiled_pdf_cache(proj_dir, cloud_client=c, compile_time=0.0, page_count=pages, source_hash=sh)
                threading.Thread(target=_bg_init_cache, daemon=True).start()
            return res
        except cloud_sync.CloudAPIError as ce:
            raise HTTPException(status_code=ce.status_code, detail=ce.message)
        except Exception as e:
            raise HTTPException(status_code=500, detail=str(e))

@app.post("/api/cloud/projects/{project_id}/sync")
def sync_local_project_cloud(project_id: str, req: CloudSyncRequest):
    p_dir = _resolve_project_dir(project_id)
    if not p_dir or not p_dir.exists():
        raise HTTPException(status_code=404, detail="Project not found")
    client = cloud_sync.CloudClient.from_saved_auth()
    if not client:
        raise HTTPException(status_code=401, detail="Please sign in to Cloud first")
    try:
        with cloud_sync.get_project_lock(p_dir):
            res = cloud_sync.reconcile_local_with_cloud(p_dir, client, resolution=req.resolution)
        if res.get("status") == "conflict":
            return JSONResponse(status_code=409, content=res)
        return res
    except cloud_sync.CloudAPIError as ce:
        raise HTTPException(status_code=ce.status_code, detail=ce.message)
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/api/cloud/clone")
def clone_cloud_project_endpoint(req: CloudCloneRequest):
    client = cloud_sync.CloudClient.from_saved_auth()
    if not client:
        raise HTTPException(status_code=401, detail="Please sign in to Cloud first")
    extra_ws = Path(req.workspace_dir) if req.workspace_dir else None
    if extra_ws and extra_ws.exists():
        runtime_utils.register_workspace_dir(extra_ws)
    dest_root = runtime_utils.get_default_creation_root(extra_dir=extra_ws, create=True)
    try:
        return cloud_sync.clone_cloud_project(req.cloud_project_id, client, dest_root)
    except cloud_sync.CloudAPIError as ce:
        raise HTTPException(status_code=ce.status_code, detail=ce.message)
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

def _start_aux_fixed_server(exclude_port: int):
    """Binds a predictable fixed port alongside Antigravity's ephemeral sidecar port
    so static artifacts (latex_studio.html) never go 'Backend Offline' after restarts."""
    if runtime_utils.find_running_fixed_port():
        return
    aux_port = runtime_utils.find_free_port(exclude_ports=[exclude_port])
    runtime_utils.save_runtime_state({"standalone_port": aux_port, "standalone_pid": os.getpid()})

    def _run_aux():
        try:
            config = uvicorn.Config(app, host="127.0.0.1", port=aux_port, log_level="warning")
            uv_server = uvicorn.Server(config)
            uv_server.install_signal_handlers = lambda: None
            uv_server.run()
        except Exception as e:
            print(f"[AuxServer] Could not bind port {aux_port}: {e}")

    t = threading.Thread(target=_run_aux, daemon=True)
    t.start()

def main():
    sidecar_port = os.environ.get("ANTIGRAVITY_SIDECAR_WEB_PORT")
    if not sidecar_port and not os.environ.get("LATEX_STUDIO_NO_WATCHDOG"):
        start_inactivity_watchdog()

    if sidecar_port:
        port = int(sidecar_port)
        runtime_utils.save_runtime_state({"sidecar_port": port, "sidecar_pid": os.getpid()})
        _start_aux_fixed_server(exclude_port=port)
    else:
        env_port = os.environ.get("LATEX_STUDIO_PORT")
        port = int(env_port) if env_port else runtime_utils.find_free_port()
        runtime_utils.save_runtime_state({"standalone_port": port, "standalone_pid": os.getpid()})

    uvicorn.run(app, host="127.0.0.1", port=port, log_level="warning")

if __name__ == "__main__":
    main()
