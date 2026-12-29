import os
import sys
import threading
from pathlib import Path
from mcp.server.fastmcp import FastMCP

SCRIPTS_DIR = Path(__file__).resolve().parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import runtime_utils
import cloud_sync
import server

mcp = FastMCP("latex-studio")


def start_background_api():
    """Starts FastAPI/Uvicorn backend on a predictable fixed port if not already running."""
    if runtime_utils.find_running_fixed_port():
        return

    import uvicorn
    port = runtime_utils.find_free_port()
    try:
        runtime_utils.save_runtime_state({"standalone_port": port, "standalone_pid": os.getpid()})
        config = uvicorn.Config(server.app, host="127.0.0.1", port=port, log_level="warning")
        uv_server = uvicorn.Server(config)
        uv_server.install_signal_handlers = lambda: None
        uv_server.run()
    except Exception:
        pass


api_thread = threading.Thread(target=start_background_api, daemon=True)
api_thread.start()


@mcp.tool()
def list_latex_projects(workspace_dir: str = "") -> str:
    """Lists all available LaTeX projects across registered workspaces."""
    if workspace_dir:
        runtime_utils.register_workspace_dir(Path(workspace_dir))
    res = server.list_projects()
    projects = res.get("projects", [])
    lines = [
        f"- {p['id']}: {p['name']} (workspace: {p.get('workspace', '')}, PDF compiled: {p['has_pdf']}, Pages: {p['page_count']})"
        for p in projects
    ]
    return f"Downloads Folder: {res.get('downloads_dir')}\nProjects:\n" + ("\n".join(lines) if lines else "None")


@mcp.tool()
def create_latex_project(name: str, template: str = "ieee", workspace_dir: str = "") -> str:
    """Creates a new LaTeX project from template ('ieee', 'report', or 'blank') inside workspace_dir/projects/."""
    if workspace_dir:
        runtime_utils.register_workspace_dir(Path(workspace_dir))
    req = server.CreateProjectRequest(name=name, template=template, workspace_dir=workspace_dir)
    res = server.create_project(req)
    return f"Project created successfully: {res['id']} using '{template}' template at {res.get('path')}."


@mcp.tool()
def compile_latex_project(project_id: str, code: str, filename: str = "main.tex", force: bool = True, workspace_dir: str = "") -> str:
    """Compiles LaTeX code for a project using Tectonic XeTeX engine and returns status and page count."""
    if workspace_dir:
        runtime_utils.register_workspace_dir(Path(workspace_dir))
    sync_note = ""
    p_dir = runtime_utils.find_project_dir(project_id, extra_dir=Path(workspace_dir) if workspace_dir else None)
    if not p_dir or not p_dir.exists():
        return f"Project '{project_id}' not found. Create it first with create_latex_project or pass workspace_dir."
    if cloud_sync.get_project_cloud_info(p_dir):
        sync_res = cloud_sync.sync_before_compile(p_dir)
        if sync_res.get("conflict"):
            names = ", ".join(c.get("path", "") for c in sync_res.get("conflicts", []))
            return f"Cloud sync conflict detected before compiling ({names}). Please resolve conflicts in LaTeX Studio before overwriting."
        pulled = sync_res.get("pulled") or []
        norm_fn = filename.replace("\\", "/").lstrip("/")
        if force and norm_fn in pulled:
            return f"Cloud had newer changes to '{norm_fn}' which were pulled locally. Re-read the file before force-compiling."
        if sync_res.get("skipped") and sync_res.get("reason") not in ("local_only", "not_signed_in"):
            sync_note = f"\n(Note: Local compile used; cloud sync skipped: {sync_res.get('reason')})"
    try:
        req = server.CompileRequest(project_id=project_id, code=code, filename=filename, force=force)
        res = server.compile_project(req)
    except server.HTTPException as he:
        return f"Compilation request rejected (HTTP {he.status_code}): {he.detail}{sync_note}"
    except Exception as e:
        return f"Compilation error: {e}{sync_note}"
    if isinstance(res, dict) and res.get("success"):
        return f"Compiled successfully in {res.get('compile_time')}s. Page count: {res.get('page_count')}.{sync_note}"
    err = res.get("error") if isinstance(res, dict) else str(res)
    ct = res.get("compile_time", 0) if isinstance(res, dict) else 0
    return f"Compilation failed in {ct}s:\n{err}{sync_note}"


@mcp.tool()
def export_latex_project(project_id: str) -> str:
    """Exports compiled PDF and Overleaf-ready ZIP bundle directly to the user's system Downloads folder."""
    try:
        res = server.export_to_downloads(project_id)
        return f"Exported successfully!\nPDF: {res['pdf_file']}\nZIP: {res['zip_file']}"
    except Exception as e:
        return f"Export failed: {str(e)}"


@mcp.tool()
def rename_latex_project(project_id: str, new_name: str) -> str:
    """Renames an existing LaTeX project."""
    req = server.RenameProjectRequest(new_name=new_name)
    res = server.rename_project(project_id, req)
    return f"Project renamed to '{res['name']}' (ID: {res['id']})."


@mcp.tool()
def delete_latex_project(project_id: str) -> str:
    """Permanently deletes a LaTeX project and all its files."""
    res = server.delete_project(project_id)
    return f"Project '{res['deleted']}' deleted successfully."


if __name__ == "__main__":
    mcp.run()
