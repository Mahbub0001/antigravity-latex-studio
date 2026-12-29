---
name: latex-studio
description: AI-assisted LaTeX workspace with real-time Tectonic XeTeX compilation, split-screen live A4 PDF preview, project templates (IEEE, ACM, Thesis, Report), and clean Overleaf-ready ZIP bundle export. Use whenever user works on LaTeX, scientific papers, Overleaf sync, or PDF generation.
---

# LaTeX Studio Skill

A full-fledged, local, AI-assisted LaTeX engineering environment inspired by OpenAI Prism and Overleaf.

## Key Capabilities

1. **Overleaf-Style File Tree & Resizable Split-Screen Studio**: Collapsible project explorer (`#fileTreeSidebar`) displaying the real Overleaf-grade folder/file structure (`figures/`, `sections/`, `main.tex`, `references.bib`, data/font/image/PDF assets while hiding junk/build files and root `main.pdf`). Supports manual **Create File**, **Create Folder**, **Rename**, **Delete**, **target-aware Upload Files & Upload Folder** (uploads to the **selected folder** when one is clicked, or **root `/`** when none is selected), **right-click context menus** (on folders, files, and empty root space), **internal drag-and-drop move** (file/folder to any folder or root), **recursive PC drag-and-drop** (files and folders directly into root or any folder), and an **in-pane Figure Preview** with one-click `Copy \includegraphics`. Auto-refreshes via `tree_hash` whenever Antigravity writes files or images to disk. Pair with the draggable editor/PDF divider (pointer + touch + keyboard `ArrowLeft`/`ArrowRight`, double-click reset to `46%`/`54%`, persisted safely in `localStorage`) that smoothly re-fits the PDF preview width on release. Right pane renders crisp vector PDFs via fully inlined PDF.js (in-process `globalThis.pdfjsWorker`, zero `blob:` URLs) with Mozilla's `.endOfContent` + touchpad margin-clamp selection guard so dragging slightly outside a line never snaps selection across the page.
2. **Automatic Figure Folder Convention (AI + Manual)**: Always save or generate project images/plots strictly inside `<project_dir>/figures/` and reference them via `\includegraphics[...]{figures/<filename>}` so they appear automatically inside the `figures/` folder in the studio sidebar and Overleaf ZIP export.
2. **Overleaf-Style Inverse Search (PDF → Code)**: Double-click any word/line in the PDF preview to jump straight to its source file and line with a pulsing highlight. Powered by Tectonic `--synctex` (`GET /api/projects/{id}/synctex`) with an offline/stale context-weighted text-matcher fallback (handles `\allowbreak`, ligatures, comments, duplicate words, and `\input` multi-file projects).
3. **Disk-Sync & Conflict Protection**: Automatic background watcher (`GET /api/projects/{id}/status`) checks SHA-256 hashes every 3 seconds and on tab focus (race-guarded per project & PDF load generation). Clean tabs auto-reload external agent edits immediately; dirty tabs pause auto-compile and show a Conflict Banner (`Load Disk Version` / `Overwrite Disk`) backed by optimistic concurrency (`HTTP 409`).
4. **Dedicated Projects Dashboard**: Overleaf-grade dashboard to manage, rename (including Windows case-only renames), duplicate (excluding HTML/`.trash`/SyncTeX files), delete, and download projects with workspace-scoped creation (`workspace_dir`).
5. **Instant XeTeX Compilation & Automatic Bengali (Bangla) Support**: Powered by standalone Tectonic XeTeX engine (UTF-8 safe, `--synctex` enabled, preserves CRLF/LF line endings, tries offline cache `-C` first and auto-retries online on cache miss). Automatically detects Unicode Bengali text (`U+0980–U+09FF`, `।`, `॥`) across project files and injects a zero-package pure-XeTeX HarfBuzz shaping hook (auto-selecting installed Unicode Bengali fonts like `Kalpurush`, `Noto Serif Bengali`, `SolaimanLipi`, `Nirmala UI`, or `Kohinoor Bangla`) on a temporary build copy—leaving `main.tex` untouched and SyncTeX line numbers exact.
6. **Clean Overleaf ZIP Export**: Automatically excludes `latex_studio.html`, `*.html`, `metadata.json`, `*.synctex*`, `.trash`, `.git`, and temporary build artifacts.
7. **Adaptive Dark / Light Theme & Accessible UI**: Zero-flash Dark (Slate Graphite + Academic TeX Teal) and Light (Paper Warmth) theme toggle synced across the studio and dashboard, saved safely in `localStorage` with `prefers-color-scheme` fallback. Built with WCAG AA+ contrast, full keyboard navigation, visible focus rings, `aria-label` / `role="dialog"` / `role="tablist"` semantics, modal focus trapping, and `prefers-reduced-motion` support.
8. **Pointer-Anchored Smooth PDF Zoom**: `Ctrl/Cmd + Wheel` and trackpad pinch zoom directly around the cursor position (`computeAnchoredZoomScroll`) using synchronous CSS scaling plus a 120ms debounced crisp PDF.js re-render, keeping per-page aspect ratios cached with zero jump or flicker.
9. **Multi-User Collaboration & Offline-Owner Sync (Optional Cloud Mode)**: Username/password sign-up/login (zero OAuth), Owner/Editor/Viewer RBAC enforced server-side in Supabase Edge Function `collab-api` + Private Realtime channels (`realtime.messages` RLS + 120ms debounced Yjs CRDT sync). Uncloned shared projects open in pure-cloud browser mode (`Save Local Copy` optional). Cloud-linked local projects reconcile safely via `cloud_sync.py` (`.trash/` recoverable deletes, `409` conflict guard, and pre-write guards in `mcp_server.py` / `compile.py`). Supports Koyeb Free Docker compile worker (`compile-worker/`) with SHA-256 LRU PDF cache.
10. **Side Panel Integration**: Seamlessly displays directly inside Antigravity's auxiliary side panel and standalone browser artifacts.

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
