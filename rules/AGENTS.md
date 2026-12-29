# LaTeX Studio Guidelines

Whenever the user asks to write, edit, format, compile, or view LaTeX documents, academic papers, reports, or Overleaf projects:

1. **SIDE PANEL DISPLAY (MANDATORY)**:
   - In Antigravity, to show the interactive LaTeX Studio tool directly in the side panel beside the chat:
     You **MUST** generate `latex_studio.html` in the current conversation's artifact directory:
     `<appDataDir>\brain\<conversation-id>\latex_studio.html`
     Run: `python ~/.gemini/config/plugins/latex-studio/skills/latex-studio/scripts/build_ui.py --project <project_id> --workspace <workspace_root> --output <artifact_dir>\latex_studio.html`
     *(This script automatically registers `latex_studio.html.metadata.json` with `userFacing: true`)*.
   - **WORKSPACE FULL BROWSER COPY**:
     `build_ui.py` automatically writes `latex_studio.html` into the user's active workspace folder (`<workspace>/latex_studio.html`) and system Downloads folder as well so the user can open it in full browser view.
   - **CRITICAL RULE**: DO NOT create any markdown summary or overview file with `UserFacing: true`! If you write an overview or plan, ALWAYS set `UserFacing: false` (or output directly in chat). If you set `UserFacing: true` on an `.md` file, Antigravity will replace the LaTeX Studio in the side panel with that markdown file!
   - In your chat response, ALWAYS include the clickable sidecar link:
     `[LaTeX Studio](sidecar://latex-studio/studio/)`
     and the artifact link `[latex_studio.html](file:///<artifact_dir>/latex_studio.html)` so the user can open it with one click.

2. **Workspace Location**:
   - Projects are stored under `<workspace_root>/projects/<project_name>/` (or `<workspace_root>/<project_name>/`). When calling MCP tools (`create_latex_project`, `list_latex_projects`), ALWAYS pass `workspace_dir="<workspace_root>"` so projects are created inside the active workspace instead of a fallback folder.
   - Each project contains: `main.tex`, `references.bib`, optional subdirectories like `sections/`, and a `figures/` folder. The studio exposes both an **Overleaf-style collapsible File Tree Explorer** (showing nested folders/files/images with create/rename/delete/upload/drag-drop/preview) and dynamic scrollable tabs for all editable project text files (`.tex`, `.bib`, `.sty`, `.cls`, `.bst`, etc.).
   - **MANDATORY**: Whenever you generate, download, copy, or add any figure/image/plot to a project, ALWAYS save it directly inside `<project_dir>/figures/<filename>` (creating `figures/` if missing) and reference it via `\includegraphics[...]{figures/<filename>}`. The open studio detects `tree_hash` changes automatically within 3 seconds so the image appears live inside the `figures/` folder.

3. **Disk-Sync & Optimistic Concurrency (No Stale Overwrites)**:
   - The studio polls `GET /api/projects/<project_id>/status` every 3s (and on tab focus) using SHA-256 hashes. Clean tabs automatically reload external edits and updated PDFs; dirty tabs pause auto-compile and surface a Conflict Banner (`Load Disk Version` / `Overwrite Disk`) backed by `HTTP 409` on `POST /api/compile`.
   - When you update project files on disk via `edit_file`/`write_file`, recompile via `compile.py` (with `--workspace`) so the PDF stays in sync with disk.

4. **Server Lifecycle Management (Dynamic Port)**:
   - The studio backend automatically chooses a free, non-excluded port (defaulting to `17357` or fallback) and persists it to `runtime_state.json`. Never hardcode port `7357`.
   - To ensure the standalone backend is running, execute `python ~/.gemini/config/plugins/latex-studio/skills/latex-studio/scripts/ensure_server.py` (which outputs JSON containing the active `"url"`).

5. **Instant XeTeX Compilation & Inverse Search**:
   - Uses the standalone Tectonic XeTeX engine (UTF-8 safe, `--synctex` enabled, preserves CRLF/LF line endings; tries offline cache `-C` first, automatically retries online on cache miss):
     `python ~/.gemini/config/plugins/latex-studio/skills/latex-studio/scripts/compile.py --project <project_name> --workspace <workspace_root>`
   - Compiles in ~0.3-2.5s into authentic vector PDFs plus `main.synctex.gz` so double-clicking any word in the PDF jumps to and highlights the source line (`GET /api/projects/<project_name>/synctex`, with automatic offline context-matcher fallback).

6. **Exports & Downloads**:
   - PDFs and clean Overleaf-ready ZIP archives (automatically excluding `latex_studio.html`, `*.html`, `metadata.json`, `*.synctex*`, `.trash`, `.git`, and build temp files) are exported directly to your system Downloads folder via MCP tool `export_latex_project` or HTTP `POST <active_url>/api/projects/<project_name>/export-downloads`.

7. **Cloud Collaboration & Safe Sync (When Project Is Shared)**:
   - For cloud-linked projects (`metadata.json` contains `"cloud"`), `mcp_server.py` and `compile.py` run a pre-compile reconciliation check via `cloud_sync.py`. Never force-overwrite cloud conflicts silently; prompt the user to resolve in the Studio Conflict Banner. Offline/expired sessions safely continue local compilation with a non-fatal notice.
