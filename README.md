# LaTeX Studio for Google Antigravity

LaTeX Studio is a local LaTeX workspace plugin built specifically for Google Antigravity. It provides real-time XeTeX compilation, an inlined PDF preview with selectable text, debounced live editing, and a project dashboard.

## Key Capabilities

- **Real-Time XeTeX Compilation**: Uses the Tectonic engine for fast local rendering without requiring a full TeX installation (tries cached mode first and automatically falls back to online mode if packages aren't cached).
- **Overleaf-Style Inverse Search**: Double-click any word in the PDF preview to jump straight to its source file and line with a pulsing highlight (uses Tectonic `--synctex` plus a context-weighted offline fallback for `\input` multi-file projects, `\allowbreak`, ligatures, and duplicate words).
- **Sandbox-Safe Inlined PDF.js**: Runs `pdf.worker.min.js` directly in-process via `globalThis.pdfjsWorker` (zero `blob:` URLs), so previews work reliably inside sandboxed `null`-origin iframes, `file://`, and offline browsers.
- **Disk-Sync & Conflict Protection**: Automatically detects external file changes (e.g. AI edits) via SHA-256 hash polling (race-guarded across project switches and PDF renders). Clean tabs auto-reload seamlessly; dirty tabs pause auto-compile and show a Conflict Banner (`Load Disk Version` / `Overwrite Disk`) backed by `HTTP 409`.
- **Multi-File Tabs**: Dynamically opens `main.tex`, `references.bib`, and nested files like `sections/*.tex` (skipping files > 1 MB) in scrollable tabs with unsaved-edit indicators and fixed line-height metrics.
- **Selectable Vector PDF**: Uses PDF.js to render PDF pages with an active text layer, allowing text selection, copying, true fit-width scaling, and debounced zoom.
- **Responsive Side Panel UI**: Adapts cleanly to narrow Antigravity side panels as well as full browser windows.
- **Workspace-Scoped Projects Dashboard**: Manage, rename (including Windows case-only renames), duplicate (excluding HTML/`.trash`/SyncTeX files), delete, and download projects scoped cleanly to each workspace (`workspace_dir`).
- **Clean Direct Exports**: Saves compiled PDFs and clean Overleaf-ready ZIP archives (excluding `latex_studio.html`, `metadata.json`, `*.synctex*`, `.trash`, and temp files) directly to the system Downloads folder without duplicate browser copies.

## Setup in Antigravity

Paste this instruction into any Antigravity session:

```markdown
Install the LaTeX Studio plugin for Antigravity from GitHub:
Repository: https://github.com/Mahbub0001/antigravity-latex-studio

Instructions:
1. Clone to ~/.gemini/config/plugins/latex-studio
2. Install dependencies: pip install fastapi uvicorn pydantic pypdfium2 requests
3. Ensure Tectonic is available on the system.
4. Start the server daemon: python ~/.gemini/config/plugins/latex-studio/skills/latex-studio/scripts/ensure_server.py
5. Build the interface: python ~/.gemini/config/plugins/latex-studio/skills/latex-studio/scripts/build_ui.py
6. Open [LaTeX Studio](sidecar://latex-studio/studio/) in the side panel.
```

## Shortcuts

- `Double-Click Word in PDF`: Jump to & highlight matching LaTeX source line (Inverse Search)
- `Ctrl + Enter` / `Ctrl + S`: Recompile document
- `Live Toggle`: Turn real-time compiling on or off
- `Zoom Buttons` / `Ctrl + Scroll`: Adjust preview scale
