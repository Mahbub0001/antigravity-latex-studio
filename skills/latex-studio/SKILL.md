---
name: latex-studio
description: AI-assisted LaTeX workspace with real-time Tectonic XeTeX compilation, split-screen live A4 PDF preview, project templates (IEEE, ACM, Thesis, Report), and clean Overleaf-ready ZIP bundle export. Use whenever user works on LaTeX, scientific papers, Overleaf sync, or PDF generation.
---

# LaTeX Studio Skill

A full-fledged, local, AI-assisted LaTeX engineering environment inspired by OpenAI Prism and Overleaf.

## Key Capabilities

1. **Split-Screen Studio**: Responsive left-pane LaTeX editor with dynamic multi-file tabs (`main.tex`, `references.bib`, `sections/*.tex`, etc.) and right-pane crisp vector PDF preview rendered with PDF.js selectable text layer, fit-width scaling, debounced zoom, and real-time live auto-compile.
2. **Disk-Sync & Conflict Protection**: Automatic background watcher (`GET /api/projects/{id}/status`) checks SHA-256 hashes every 3 seconds and on tab focus. Clean tabs auto-reload external agent edits immediately; dirty tabs with unsaved user edits pause auto-compile and show a Conflict Banner (`Load Disk Version` / `Overwrite Disk`) backed by optimistic concurrency (`HTTP 409`).
3. **Dedicated Projects Dashboard**: Overleaf-grade dashboard to manage, rename, duplicate, delete, and download all local LaTeX projects with workspace-scoped project creation (`workspace_dir`).
4. **Instant XeTeX Compilation**: Powered by standalone Tectonic XeTeX engine (UTF-8 safe, tries offline cache `-C` first and auto-retries online on cache miss).
5. **Clean Overleaf ZIP Export**: Automatically excludes `latex_studio.html`, `*.html`, `metadata.json`, `.trash`, `.git`, and temporary build artifacts.
6. **Side Panel Integration**: Seamlessly displays directly inside Antigravity's auxiliary side panel.

## Mandatory Side Panel Display Instructions

To ensure the interactive studio displays automatically in the Antigravity side panel:
1. Build the HTML artifact into the conversation artifact directory (passing `--workspace` so workspace projects are discovered and registered):
   ```bash
   python ~/.gemini/config/plugins/latex-studio/skills/latex-studio/scripts/build_ui.py --project <project_slug> --workspace <workspace_root> --output <artifact_dir>\latex_studio.html
   ```
2. **DO NOT** mark any markdown summary document (`.md`) with `UserFacing: true`. All markdown files must use `UserFacing: false` so that `latex_studio.html` remains the active artifact in the side panel!
3. When editing a project's `.tex` files externally (via `edit_file` / `write_file`), recompile with `compile.py` (passing `--workspace`) and rebuild the studio UI with `build_ui.py`. Any already-open clean studio tab will auto-reload the updated files and PDF without overwriting your edits.
4. Provide the clickable sidecar link in your response:
   `[LaTeX Studio](sidecar://latex-studio/studio/)`
