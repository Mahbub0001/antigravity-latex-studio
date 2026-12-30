<div align="center">

# LaTeX Studio for Google Antigravity & AI Coding Agents

**A local, Overleaf-inspired AI LaTeX editor & live XeTeX previewer built for Google Antigravity — and compatible via MCP & CLI with Claude Code, OpenAI Codex, Cursor, and OpenCode.**

Write academic papers, IEEE/ACM manuscripts, theses, and reports with instant **Tectonic XeTeX** compilation, **Overleaf-style PDF-to-code double-click sync**, **disk-sync conflict protection**, and **one-click Overleaf ZIP export** — right inside Antigravity's side panel or your browser.

[![GitHub Repository](https://img.shields.io/badge/GitHub-antigravity--latex--studio-181717?style=for-the-badge&logo=github)](https://github.com/Mahbub0001/antigravity-latex-studio)
[![MCP: Claude Code | Codex | Cursor | OpenCode](https://img.shields.io/badge/MCP-Claude%20Code%20%7C%20Codex%20%7C%20Cursor%20%7C%20OpenCode-6366F1?style=for-the-badge)](#-using-with-claude-code-codex-cursor--opencode)
[![Engine: Tectonic XeTeX](https://img.shields.io/badge/Engine-Tectonic%20XeTeX-008080?style=for-the-badge)](https://tectonic-typesetting.github.io/)
[![Viewer: PDF.js](https://img.shields.io/badge/Preview-PDF.js%20Vector%20%2B%20SyncTeX-2563EB?style=for-the-badge)](https://mozilla.github.io/pdf.js/)
[![Platform: Windows | macOS | Linux](https://img.shields.io/badge/Platform-Windows%20%7C%20macOS%20%7C%20Linux-4B5563?style=for-the-badge)](#requirements)

[Quick Install](#-one-paste-setup-for-antigravity) · [Multi-Agent MCP](#-using-with-claude-code-codex-cursor--opencode) · [Features](#-features) · [Usage Prompts](#-ready-to-use-prompts) · [Shortcuts](#-keyboard-shortcuts) · [Troubleshooting](#-troubleshooting)

<br />

<img src="assets/preview.png" alt="LaTeX Studio for Google Antigravity, Claude Code, Codex, Cursor, and OpenCode - Split-screen LaTeX editor, Tectonic XeTeX compilation, and selectable vector PDF preview" width="100%" />

</div>

---

## Why LaTeX Studio?

Most local LaTeX workflows require installing gigabytes of TeX Live/MiKTeX, juggling terminal commands, and switching between an editor and a PDF viewer. **LaTeX Studio** brings an **Overleaf- and Prism-style** experience directly into **Google Antigravity** (native side panel) as well as **Claude Code, OpenAI Codex, Cursor, and OpenCode** (via standard MCP + local browser studio) with zero cloud lock-in and zero silent overwrites.

| Feature | Overleaf (Web) | Plain Local TeX | **LaTeX Studio** |
| :--- | :---: | :---: | :---: |
| Fast local XeTeX compilation (no 4 GB install) | Cloud | Heavy install | **Tectonic XeTeX (~0.3–2.5s)** |
| AI agent integration | No | No | **Antigravity Side Panel + MCP (`Claude Code`, `Codex`, `Cursor`, `OpenCode`)** |
| PDF double-click → jump & highlight source | Yes | Manual setup | **Built-in SyncTeX + Offline Fallback** |
| Protects AI edits from stale open tabs | N/A | No | **SHA-256 Disk-Sync + HTTP 409 Guard** |
| Clean Overleaf-ready ZIP export | Yes | Manual | **One-click to your Downloads folder** |
| Works offline & in sandboxed iframes | No | Yes | **Inlined PDF.js Worker (no `blob:` errors)** |

---

## Features

- **Overleaf-Style File Tree Explorer & File Manager** — Toggle the collapsible project sidebar to browse your real folder structure (`figures/`, `sections/`, `main.tex`, `references.bib`, images, PDFs, CSV/JSON/fonts). Create/rename/delete files and folders, **upload any safe file or entire folder** into the selected folder (or **root `/`** when no folder is selected), **right-click** folders/files/empty space for quick actions, **drag-and-drop to move** files and folders inside the tree, **drag-and-drop from your PC** directly into root or any folder, preview images/PDFs in-pane with one-click `Copy \includegraphics`, and auto-sync new files/figures added by your AI agent within 3 seconds.
- **Pointer-Anchored Smooth PDF Zoom** — `Ctrl/Cmd + Wheel` and laptop touchpad pinch zoom directly around your cursor position with zero scroll jump or flicker (synchronous scale preview + 120ms debounced crisp vector PDF.js re-render).
- **Multi-User Collaboration (Optional Cloud Mode, $0 Free Stack)** — Sign up/in with a unique **username + password** (no Google OAuth required) and invite teammates by `@username` as **Editor** or **Viewer**. Powered by **Supabase Auth**, server-enforced RBAC, **Private Realtime channels with 120ms-debounced Yjs CRDT sync**, **offline-owner editing**, safe `.trash/` deletion sync, and a **Koyeb Free Tectonic compile worker** with SHA-256 PDF caching. Solo local Antigravity mode remains 100% offline with zero cloud requirement.
- **Smooth Touchpad-Safe PDF Text Selection** — Includes PDF.js's `.endOfContent` guard plus whitespace/margin clamping so dragging slightly off a line or diagonally on a laptop touchpad stays locked on the cursor's line instead of snapping selection to the bottom or top of the page.
- **Resizable Split-Screen Studio** — Drag the center divider freely (mouse, touch, or keyboard `ArrowLeft`/`ArrowRight` + `Shift` for bigger steps; double-click to reset `46% / 54%`). Automatically saves your preferred split ratio and smoothly re-fits/re-aligns both the code editor and PDF preview so pages never clip.
- **Dual Dark / Light Theme & Accessible Studio UI** — Switch instantly between **Slate Graphite Dark** and **Paper Warmth Light** themes (zero-flash, persisted safely with `prefers-color-scheme` fallback). Redesigned with Academic TeX Teal visual hierarchy, WCAG AA+ contrast, drafting dot-grid PDF desk, full keyboard focus rings, ARIA labels, modal focus trapping, and `prefers-reduced-motion` support.
- **Automatic Bengali (Bangla) Unicode Rendering** — Write plain Bengali text (`বাংলা`, conjuncts/যুক্তবর্ণ, `।`, `॥`) directly inside any `IEEEtran`, `article`, or `report` project with zero manual preamble setup. Auto-detects installed Unicode Bengali fonts (`Noto Serif Bengali`, `Kalpurush`, `SolaimanLipi`, `Nirmala UI`, `Kohinoor Bangla`, etc.) using a zero-package pure-XeTeX HarfBuzz hook on a temporary build copy—works 100% offline while keeping `main.tex` untouched and SyncTeX line numbers exact.
- **Overleaf-Style Inverse Search (PDF → Code)** — Double-click any word or line in the PDF preview to jump straight to the matching file tab and line with a pulsing highlight. Uses **Tectonic `--synctex`** plus a context-weighted offline text matcher (handles `\input{...}` multi-file projects, `\allowbreak`, ligatures, comments, and duplicate words).
- **Disk-Sync & Conflict Protection** — Automatically polls file SHA-256 hashes every 3 seconds and on tab focus (race-guarded across project switches). Clean tabs auto-reload external AI edits instantly; dirty tabs with unsaved edits pause auto-compile and show a **Conflict Banner** (`Load Disk Version` / `Overwrite Disk`) backed by `HTTP 409`.
- **Sandbox-Safe Inlined PDF.js Viewer** — Inlines `pdf.worker.min.js` directly into `globalThis.pdfjsWorker` with **zero `blob:` URLs**, so previews render reliably inside Antigravity's sandboxed iframe, `file://`, and offline browsers with full text selection and copying.
- **Silent Windows Compilation** — Runs Tectonic with `CREATE_NO_WINDOW` on Windows so clicking **Recompile** never flashes a black console window.
- **Dynamic Multi-File Tabs** — Automatically discovers and opens `main.tex`, `references.bib`, and nested files like `sections/*.tex` (skipping files > 1 MB) with dirty-edit dots and fixed line-height metrics.
- **Workspace-Scoped Projects Dashboard** — Create, search, open, rename (including Windows case-only renames), duplicate (excluding HTML/`.trash`/SyncTeX files), delete, and export projects cleanly inside each workspace (`workspace_dir`).
- **Clean Overleaf-Ready ZIP & PDF Export** — Exports directly to your PC's default **Downloads** folder (no hardcoded paths, no duplicate browser downloads) and excludes `latex_studio.html`, `*.html`, `metadata.json`, `*.synctex*`, `.trash`, `.git`, and build temp files.
- **Dual Display Modes** — Opens natively in Antigravity's auxiliary side panel **and** saves a standalone `latex_studio.html` inside your workspace for full-screen browser editing.
- **Smart Port Management** — Dynamically picks a free, non-excluded localhost port (avoids Windows Hyper-V `WinError 10013` port ranges) with automatic backend reconnection.

---

## One-Paste Setup for Antigravity

Copy and paste the prompt below directly into **any Google Antigravity chat**. Antigravity will automatically install the plugin, check dependencies, start the backend, and configure your side panel using **your PC's own default Downloads folder**.

```markdown
Install and set up the LaTeX Studio plugin for Google Antigravity from GitHub:
Repository: https://github.com/Mahbub0001/antigravity-latex-studio

Please do the following automatically:
1. Clone (or update with git pull if it already exists) the repo to:
   ~/.gemini/config/plugins/latex-studio
2. Install required Python packages if missing:
   pip install fastapi uvicorn pydantic pypdfium2 requests mcp
3. Verify that `tectonic` is installed and accessible on PATH (if missing, install it using the appropriate method for my OS or place it in ~/.gemini/antigravity/tools/tectonic/).
4. Start the local LaTeX Studio backend daemon using:
   python ~/.gemini/config/plugins/latex-studio/skills/latex-studio/scripts/ensure_server.py
5. Follow the plugin's `rules/AGENTS.md` and `skills/latex-studio/SKILL.md`:
   - Automatically use my system's default Downloads folder for PDF/ZIP exports (never hardcode another user's drive or path).
   - Always pass `--workspace <my_active_workspace>` to `build_ui.py` and `compile.py`, and `workspace_dir` to MCP tools.
   - Always save/generate any project images or plots inside `<project_dir>/figures/` and reference them with `\includegraphics[...]{figures/<filename>}` so they appear live in the Overleaf-style file explorer.
   - Generate `latex_studio.html` in the conversation artifact directory (with `userFacing: true`) AND in my active workspace folder so I can open it either in the side panel or in a full browser window.
   - Do not set `UserFacing: true` on any `.md` artifact file so the side panel always stays on LaTeX Studio.
6. Confirm when setup is complete and give me the clickable `[LaTeX Studio](sidecar://latex-studio/studio/)` link.
```

### Already Installed? One-Paste Update Prompt (`v1.2.1`)

If you already have LaTeX Studio installed, paste this into Antigravity to get the **Overleaf-style File Tree Explorer** (with right-click context menu, folder upload, root/folder-aware uploads, and internal drag-and-drop move), **figure preview**, **Dark/Light theme**, **draggable split-pane resizer**, **automatic Bengali (Bangla) rendering**, and **touchpad-safe PDF text selection**:

```markdown
Update my installed LaTeX Studio plugin to the latest version (v1.2.1) from GitHub:
1. Pull the latest changes:
   git -C ~/.gemini/config/plugins/latex-studio pull origin main
2. Restart the LaTeX Studio backend server (using `ensure_server.py` or restarting the sidecar) so the new file-tree/upload APIs (`server.py`) and automatic Bengali XeTeX support (`runtime_utils.py`) load cleanly.
3. Rebuild `latex_studio.html` for my active project/workspace using `build_ui.py` (passing `--workspace <my_active_workspace>`).
4. Always save any generated/added project images inside `<project_dir>/figures/` so they appear automatically in the Overleaf-style sidebar.
5. Confirm when the update is done and give me the clickable `[LaTeX Studio](sidecar://latex-studio/studio/)` link.
```

---

## Using with Claude Code, Codex, Cursor & OpenCode

While **Google Antigravity** gets the native side panel integration, the core **LaTeX Studio MCP server, FastAPI backend, Tectonic XeTeX compiler, and browser UI** work with any MCP- or CLI-capable AI coding agent:

| AI Agent | Support Mode | Recommended Preview |
| :--- | :--- | :--- |
| **Google Antigravity** | Native Plugin + Sidecar + MCP | Native Side Panel + Browser |
| **Claude Code** | Standard MCP Server + CLI + `SKILL.md` | Browser (`ensure_server.py` / `launch_app.py`) |
| **OpenAI Codex** | Standard MCP Server + CLI | Browser (`ensure_server.py` / `launch_app.py`) |
| **Cursor** | Standard MCP Server (`.cursor/mcp.json`) | Browser (`ensure_server.py` / `launch_app.py`) |
| **OpenCode** | Standard MCP Server + CLI | Browser (`ensure_server.py` / `launch_app.py`) |

1. **Clone & install dependencies**:
   ```bash
   git clone https://github.com/Mahbub0001/antigravity-latex-studio.git
   pip install fastapi uvicorn pydantic pypdfium2 requests mcp
   ```
2. **Register the MCP server** in your agent's MCP config (replace `<PATH_TO_REPO>` with the full cloned path):
   ```json
   {
     "mcpServers": {
       "latex-studio": {
         "command": "python",
         "args": ["<PATH_TO_REPO>/skills/latex-studio/scripts/mcp_server.py"]
       }
     }
   }
   ```
3. **Start the live browser studio**:
   ```bash
   python <PATH_TO_REPO>/skills/latex-studio/scripts/ensure_server.py
   ```
   Open the printed local URL in your browser (or launch with `launch_app.py`) to edit side-by-side while **Claude Code**, **Codex**, **Cursor**, or **OpenCode** edits and compiles your LaTeX files in real time.

---

## Real-Time Collaboration & Offline-Owner Setup (Vercel + Supabase + Koyeb Free)

LaTeX Studio works **100% locally offline** by default. When you want Overleaf-style multi-user collaboration (even when the owner's PC is powered off):

| Role | View & SyncTeX | Edit & Upload | Compile PDF | Manage Collaborators |
| :--- | :---: | :---: | :---: | :---: |
| **Owner** | ✅ | ✅ | ✅ | ✅ (by `@username`) |
| **Editor** | ✅ | ✅ | ✅ | ❌ |
| **Viewer** | ✅ | ❌ (`View Only`) | ❌ | ❌ |

- **Supabase Backend:** Pre-configured project `latex-studio-collab` (Postgres + Storage + Private Realtime RLS + Edge Function `collab-api` already deployed).
- **Vercel Web Studio:** Connect `Mahbub0001/antigravity-latex-studio` on Vercel — `vercel.json` and `public/index.html` are pre-built and ready with zero manual Vercel secrets.
- **Koyeb Free Compile Worker (3 steps):**
  1. Go to [app.koyeb.com](https://app.koyeb.com/) → **Create Service** → **GitHub** → select `Mahbub0001/antigravity-latex-studio`.
  2. Set **Builder:** `Dockerfile`, **Work directory:** `compile-worker`, **Instance:** `Free`, **Port:** `8000`, **Health check:** `GET /health`, and env var `WORKER_SECRET=<random-secret>`.
  3. Deploy, copy your Koyeb URL, and add `KOYEB_COMPILE_URL` + `WORKER_SECRET` under **Supabase → Project `latex-studio-collab` → Edge Functions → Secrets**.

> Full step-by-step worker guide: [compile-worker/README.md](compile-worker/README.md)

---

## Requirements

- **Google Antigravity** (App / IDE) — *or any MCP-capable agent: Claude Code, OpenAI Codex, Cursor, OpenCode*
- **Python 3.10+**
- **Tectonic XeTeX** (`winget install Tectonic.Tectonic` · `brew install tectonic` · or binary on `PATH`)
- Python packages: `fastapi`, `uvicorn`, `pydantic`, `pypdfium2`, `requests`, `mcp`

---

## Ready-to-Use Prompts

Once installed, paste any of these prompts into Antigravity:

<details>
<summary><b>Create a new IEEE conference paper</b></summary>

```markdown
Using LaTeX Studio, create a new IEEE conference paper titled "My Research Paper" in this workspace, compile it with Tectonic, save the PDF and Overleaf ZIP to my Downloads folder, and open LaTeX Studio in the side panel.
```
</details>

<details>
<summary><b>Open & edit an existing LaTeX project</b></summary>

```markdown
Open my existing LaTeX project in this workspace with LaTeX Studio, inspect main.tex for any Overfull/Underfull hbox warnings, fix them cleanly, recompile with SyncTeX enabled, and show the live preview in the side panel.
```
</details>

<details>
<summary><b>Convert a PDF / document / notes into a clean LaTeX paper</b></summary>

```markdown
Convert this content into a clean, publication-ready LaTeX project using LaTeX Studio (with proper sections, equations, tables, and references.bib). Compile to PDF, export an Overleaf-ready ZIP to my Downloads folder, and show it in the side panel.
```
</details>

<details>
<summary><b>Export clean PDF & Overleaf ZIP</b></summary>

```markdown
Recompile my current LaTeX Studio project and export both the compiled PDF and clean Overleaf-ready ZIP bundle to my default Downloads folder.
```
</details>

---

## Keyboard Shortcuts

| Action | Shortcut |
| :--- | :--- |
| **Jump from PDF to source line (Inverse Search)** | `Double-Click` any word in PDF |
| **Recompile document** | `Ctrl + Enter` or `Ctrl + S` (Mac: `Cmd + Enter` / `Cmd + S`) |
| **Resize code & PDF panes** | `Drag` center divider (`Double-Click` to reset, `ArrowLeft`/`ArrowRight` when focused) |
| **Zoom PDF smoothly** | `Ctrl + Scroll` or `−` / `+` / `Fit` |
| **Toggle live auto-compile** | `Live: ON / OFF` button in top bar |
| **Close modals / error drawer** | `Esc` |

---

## Architecture & Technical Specifications

```
+-----------------------------------------------------------------------------------+
|                                  USER INTERFACE                                   |
|   Antigravity Side Panel  |  Browser View (file://)  |  Vercel Web Collaboration   |
+----------------------------------------+------------------------------------------+
                                         |
                                   (Fetch / WS)
                                         |
                  +----------------------+----------------------+
                  |                                             |
                  v                                             v
    +---------------------------+                 +---------------------------+
    |   LOCAL FASTAPI BACKEND   |                 |   SUPABASE EDGE FUNCTION  |
    |       (Port 17358)        |                 |       ("collab-api")      |
    +-------------+-------------+                 +-------------+-------------+
                  |                                             |
           (Local Tectonic)                               (Cloud Worker / DB)
                  |                                             |
                  v                                             v
    +---------------------------+                 +---------------------------+
    | Local Tectonic XeTeX Bin  |                 | Koyeb XeTeX Compile Worker|
    | (Fast local PDF: ~0.4-1s) |                 | (Cloud PDF: SHA-256 Cache)|
    +---------------------------+                 +---------------------------+
```

### 1. Hybrid Compilation & Synchronization Architecture

LaTeX Studio features a **Local-First, Hybrid Dual-Engine Architecture**. It delivers local compile speeds (~0.4s) while allowing real-time collaboration with zero cloud dependency for solo use.

- **Local Compile Strategy**: When editing locally, compilation uses the bundled/system `tectonic` XeTeX binary via `server.py`. Compilation takes **~0.3–0.8s** with no network overhead.
- **Collaborative Sync Strategy**: When sharing a project with collaborators:
  - Local edits sync immediately to disk and trigger background Yjs CRDT / HTTP snapshot synchronization to Supabase (`collab-api`).
  - Other collaborators receive live updates. When a collaborator triggers recompile, their local Tectonic compiles the updated document locally, or falls back to the **Koyeb Cloud Compile Worker**.
  - Compiled PDFs are cached on Supabase Storage (`latex-compile-cache`) indexed by source manifest SHA-256 hash to prevent redundant compilations.

### 2. Local Studio Backend Resilience & Port Management

- **Auto-Starting Server**: `build_ui.py` invokes `ensure_standalone_server()` before rendering, launching `server.py` on dynamic localhost ports (e.g. `17358`).
- **Watchdog & Inactivity Management**: Includes an in-memory watchdog daemon (`inactivity_watchdog`) that prevents orphaned Python processes while giving a 10-minute startup grace window.
- **Windows Silent Execution**: Uses `subprocess.STARTUPINFO` with `CREATE_NO_WINDOW` flags on Windows so compiling never produces annoying console flushes.
- **CORS Null-Origin Handling**: To support local HTML execution directly from `file://` URIs (which present an `Origin: null` header), the server implements strict regex matching (`^null$`) and fallback headers, enabling seamless `file://` side panel interaction without CORS blocks.

### 3. Supabase Edge Function (`collab-api`) Architecture

The cloud backend is deployed as a Deno/TypeScript Supabase Edge Function (`collab-api` v12) backed by Postgres & Storage:

- **Strict CORS & Origin Verification**: Validates request origins against an allowed whitelist (`antigravity-latex-studio-henna.vercel.app`, `localhost:17357`, `127.0.0.1:17357`, and `file://` null origins).
- **Token Leak Isolation**: Public/session endpoints (`GET /auth/me`, `GET /health`) return only non-sensitive metadata (`user`, `status`, `compile_worker_configured`), stripping JWT access and refresh tokens from HTTP GET responses.
- **Optimistic Concurrency Control**: All mutation endpoints (`/files/snapshot`, `/files/upload`) accept an optional `expected_sha256` hash. If another client has updated a file in the cloud, the Edge Function rejects the update with an `HTTP 409 Conflict`, preserving data integrity across concurrent sessions.
- **Deno In-Memory SyncTeX Parser**: Implements an in-memory decompressed SyncTeX stream reader (`resolveSynctexFromB64`) that maps PDF click coordinates to source TeX lines in ~15ms without disk I/O.

### 4. Real-Time CRDT Collaboration & Conflict Safeguards

- **Yjs CRDT Synchronization**: Code editor instances synchronize over Supabase Private Realtime channels using Yjs text types with 120ms debounce.
- **Transaction Safety**: Remote Yjs transactions are guarded with `applyingRemoteYjs` locks to prevent recursive update loops and state corruption.
- **Initial Population Protection**: `isInitialPopulation` flags prevent initial state broadcasts from clobbering existing editor documents upon subscriber connection.

---

## Technical File Structure

```text
antigravity-latex-studio/
├── README.md                                # Project documentation & technical guide
├── plugin.json                              # Antigravity plugin manifest
├── mcp_config.json                          # MCP tool server registration
├── vercel.json                              # Vercel deployment configuration
├── public/index.html                        # Vercel Web Studio entrypoint
├── rules/AGENTS.md                          # Side-panel, disk-sync & export rules
├── compile-worker/                          # Dockerized Koyeb XeTeX compile worker
│   ├── Dockerfile
│   ├── main.py
│   └── requirements.txt
├── supabase/
│   ├── config.toml                          # Supabase project configuration
│   └── functions/
│       └── collab-api/                      # Supabase Edge Function (v12)
│           ├── index.ts                     # Main router & business logic
│           ├── validators.mjs               # Path, username & SHA-256 validators
│           └── deno.json                    # Deno dependencies
├── sidecars/studio/
│   ├── sidecar.json                         # Auxiliary side-panel webview config
│   └── run_server.py                        # Sidecar entrypoint
└── skills/latex-studio/
    ├── SKILL.md                             # Skill definition & instructions
    └── scripts/
        ├── server.py                        # FastAPI local backend (compile, SyncTeX, ZIP, 409 guard)
        ├── runtime_utils.py                 # Tectonic runner, SyncTeX parser, port & EOL utils
        ├── build_ui.py                      # Self-contained HTML builder (inlined PDF.js & Yjs)
        ├── cloud_sync.py                    # Local-to-cloud sync & auth reconciliation
        ├── compile.py                       # CLI XeTeX + SyncTeX compiler
        ├── ensure_server.py                 # Standalone daemon launcher
        ├── mcp_server.py                    # MCP tools (create/list/compile/rename/delete/export)
        ├── launch_app.py                    # Standalone app-mode browser launcher
        └── static/                          # Inlined PDF.js core, worker & viewer CSS
```

---

## Troubleshooting

<details>
<summary><b>PDF preview shows "Backend Offline"</b></summary>

Run the standalone launcher or ask Antigravity to restart it:
```bash
python ~/.gemini/config/plugins/latex-studio/skills/latex-studio/scripts/ensure_server.py
```
Then refresh the studio tab — it automatically reconnects across dynamic localhost ports.
</details>

<details>
<summary><b>Double-clicking a word in PDF doesn't jump to the exact line</b></summary>

Click **Recompile** once so Tectonic generates an up-to-date `main.synctex.gz`. Even without SyncTeX (or in offline standalone HTML), the built-in context-weighted text matcher still jumps to and highlights the best match across your project files.
</details>

<details>
<summary><b>Amber "Conflict: Disk Changed" banner appears</b></summary>

That protects your edits! It means the file changed on disk (for example, edited by Antigravity) while you had unsaved changes in the editor. Click **Load Disk Version** to pull the latest file, or **Overwrite Disk** to keep your editor text.
</details>

<details>
<summary><b>Tectonic reports a missing LaTeX package offline</b></summary>

LaTeX Studio tries cached offline mode (`-C`) first for speed and automatically retries online if a package is missing from the cache. Ensure you have an internet connection the first time a new package is used.
</details>

<details>
<summary><b>Port conflict / WinError 10013 on Windows</b></summary>

No manual fix needed. The server automatically checks bindability and selects a free port outside Windows Hyper-V reserved ranges, saving the active port in `runtime_state.json`.
</details>

---

## Contributors & Acknowledgements

This project has been continuously refined through an iterative **test → feedback → develop** workflow. Special thanks to everyone helping make LaTeX Studio more reliable and polished:

| Contributor | Role | Contributions |
| :--- | :--- | :--- |
| <a href="https://github.com/Mahbub0001"><img src="https://avatars.githubusercontent.com/u/159067382?v=4" width="44" height="44" alt="Mahbub0001" /><br />**Mahbub Ul Alam Bhuiyan**<br />`@Mahbub0001`</a> | Creator & Lead Developer | Architecture, core development, Tectonic XeTeX & SyncTeX integration, UI/UX design, and continuous feature iteration |
| <a href="https://github.com/JahidaJinar"><img src="https://avatars.githubusercontent.com/u/167055102?v=4" width="44" height="44" alt="JahidaJinar" /><br />**JahidaJinar**<br />`@JahidaJinar`</a> | Continuous Tester & QA Contributor | Continuously tested every feature across development iterations, caught real-world bugs and edge cases, and provided ongoing feedback that directly guided fixes and new improvements |

---

## License & Author

Built by **Mahbub Ul Alam Bhuiyan** ([@Mahbub0001](https://github.com/Mahbub0001)) with continuous feature testing and QA support from [@JahidaJinar](https://github.com/JahidaJinar).  
If this plugin helps your research workflow, consider giving the repo a **star** on GitHub!

<!-- SEO Keywords: Google Antigravity plugin, Antigravity LaTeX Studio, Claude Code LaTeX, OpenAI Codex LaTeX, Cursor LaTeX MCP, OpenCode LaTeX, MCP server LaTeX, AI coding agent LaTeX editor, local Overleaf alternative, OpenAI Prism alternative, Tectonic XeTeX live preview, SyncTeX inverse search, PDF.js selectable vector PDF, Bengali Bangla LaTeX XeTeX, AI academic paper writer, IEEE conference template, Overleaf ZIP export -->
