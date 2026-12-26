import argparse
import base64
import datetime
import html as html_lib
import json
import re
import sys
from pathlib import Path

SCRIPTS_DIR = Path(__file__).resolve().parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import runtime_utils

try:
    import pypdfium2 as pdfium
except Exception:
    pdfium = None


def get_downloads_dir() -> Path:
    return runtime_utils.get_downloads_folders()[0]


def render_studio_html(project_id: str = None, workspace_dir: Path = None, api_base_url: str = None):
    ws = workspace_dir or Path.cwd()
    runtime_utils.register_workspace_dir(ws)

    # Detect all available projects across workspace and plugin roots cleanly
    projects = runtime_utils.collect_projects_metadata(extra_dir=ws)

    # Determine target project (explicit ID case-insensitively > most recently updated)
    if not project_id:
        project_id = projects[0]["id"] if projects else "default_project"

    p_dir = runtime_utils.find_project_dir(project_id, extra_dir=ws)
    if p_dir:
        project_id = p_dir.name
    else:
        p_dir = runtime_utils.get_default_creation_root(extra_dir=ws, create=False) / project_id

    if not api_base_url:
        api_base_url = runtime_utils.get_preferred_api_url()

    root_labels = []
    for p in projects:
        wl = p.get("workspace", "")
        if wl and wl not in root_labels:
            root_labels.append(wl)
    runtime_root_label = html_lib.escape(", ".join(root_labels[:3]) if root_labels else str(ws))

    # Load all editable project text files + SHA-256 hashes for disk-sync / conflict protection
    file_names = runtime_utils.list_project_text_files(p_dir)
    file_contents = {}
    file_hashes = {}
    for rel in file_names:
        fp = p_dir / rel
        if fp.exists() and fp.is_file():
            try:
                with open(fp, "r", encoding="utf-8", errors="ignore") as f:
                    file_contents[rel] = f.read()
                file_hashes[rel] = runtime_utils.compute_file_sha256(fp)
            except Exception:
                file_contents[rel] = ""
                file_hashes[rel] = ""
        else:
            file_contents[rel] = ""
            file_hashes[rel] = ""

    pdf_path = p_dir / "main.pdf"
    pdf_base64 = ""
    pdf_hash = ""
    if pdf_path.exists():
        try:
            with open(pdf_path, "rb") as f:
                pdf_bytes = f.read()
            pdf_base64 = base64.b64encode(pdf_bytes).decode("utf-8")
            pdf_hash = runtime_utils.compute_file_sha256(pdf_path)
        except Exception:
            pdf_base64 = ""
            pdf_hash = ""

    # Read PDF.js static assets for 100% self-contained inlining
    static_dir = Path(__file__).resolve().parent / "static"
    pdf_js_content = ""
    pdf_js_path = static_dir / "pdf.min.js"
    if pdf_js_path.exists():
        with open(pdf_js_path, "r", encoding="utf-8", errors="ignore") as f:
            pdf_js_content = f.read()

    pdf_worker_content = ""
    pdf_worker_path = static_dir / "pdf.worker.min.js"
    if pdf_worker_path.exists():
        with open(pdf_worker_path, "r", encoding="utf-8", errors="ignore") as f:
            pdf_worker_content = f.read()

    pdf_css_content = ""
    pdf_css_path = static_dir / "pdf_viewer.min.css"
    if pdf_css_path.exists():
        with open(pdf_css_path, "r", encoding="utf-8", errors="ignore") as f:
            pdf_css_content = f.read()

    # Guard against literal </script closing an inlined <script> block
    pdf_js_content = re.sub(r"</script", r"<\/script", pdf_js_content, flags=re.I)
    pdf_worker_content = re.sub(r"</script", r"<\/script", pdf_worker_content, flags=re.I)

    # Safely escape </script> sequences inside JSON payloads embedded in HTML <script> tags
    def safe_js_json(obj) -> str:
        return json.dumps(obj).replace("</", "<\\/")

    html_template = """<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>LaTeX Studio | Overleaf &amp; XeTeX Interactive Studio</title>
  <script src="https://www.gstatic.com/antigravity/web/dev/tailwindcss.min.js"></script>

  <!-- PDF.js Inlined Viewer CSS & Core Library for Guaranteed Offline & Webview Support -->
  <style>
/* PDF.js Viewer CSS Inlined */
__PDF_VIEWER_CSS__
  </style>

  <script>
/* PDF.js Worker Inlined directly (zero blob: URLs, works in null-origin iframes) */
__PDF_JS_WORKER__
  </script>

  <script>
/* PDF.js Core Inlined */
__PDF_JS_CORE__
  </script>

  <style>
    @import url('https://fonts.googleapis.com/css2?family=Fira+Code:wght@400;500;600&family=Inter:wght@400;500;600;700&display=swap');

    * { box-sizing: border-box; }
    body {
      font-family: 'Inter', -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
    }
    .code-font {
      font-family: 'Fira Code', Consolas, "Courier New", monospace;
    }
    .viewer-bg { background-color: #202124; }
    .a4-sheet-shadow {
      box-shadow: 0 10px 30px -5px rgba(0, 0, 0, 0.5), 0 4px 12px -2px rgba(0, 0, 0, 0.3);
    }
    ::-webkit-scrollbar { width: 7px; height: 7px; }
    ::-webkit-scrollbar-track { background: #14141d; }
    ::-webkit-scrollbar-thumb { background: #313244; border-radius: 4px; }
    ::-webkit-scrollbar-thumb:hover { background: #45475a; }
    .no-scrollbar::-webkit-scrollbar { display: none; }
    .no-scrollbar { -ms-overflow-style: none; scrollbar-width: none; }
    input[type=number]::-webkit-inner-spin-button,
    input[type=number]::-webkit-outer-spin-button {
      -webkit-appearance: none;
      margin: 0;
    }
    input[type=number] { -moz-appearance: textfield; }

    /* PDF.js Native TextLayer Styling for 100% Selectable Text */
    .textLayer {
      position: absolute;
      text-align: initial;
      left: 0;
      top: 0;
      right: 0;
      bottom: 0;
      overflow: hidden;
      opacity: 1;
      line-height: 1.0;
      text-size-adjust: none;
      forced-color-adjust: none;
      transform-origin: 0 0;
      z-index: 2;
      user-select: text !important;
      -webkit-user-select: text !important;
    }
    .textLayer span,
    .textLayer br {
      color: transparent !important;
      position: absolute;
      white-space: pre;
      cursor: text !important;
      transform-origin: 0% 0%;
    }
    .textLayer ::selection {
      background: rgba(59, 130, 246, 0.45) !important;
      color: transparent !important;
    }
    .textLayer ::-moz-selection {
      background: rgba(59, 130, 246, 0.45) !important;
      color: transparent !important;
    }

    /* Fixed editor metrics prevent line-number drift & keep inverse-search highlight exact */
    .editor-metrics {
      font-family: 'Fira Code', Consolas, "Courier New", monospace;
      font-size: 12px;
      line-height: 19px;
      tab-size: 2;
    }
    #editorHighlightLayer {
      position: absolute;
      inset: 0;
      overflow: hidden;
      pointer-events: none;
      z-index: 0;
    }
    #editorHighlightInner {
      position: relative;
      padding: 12px 48px 48px 12px;
      min-width: max-content;
      min-height: 100%;
    }
    #editorHighlightText {
      margin: 0;
      padding: 0;
      white-space: pre;
      color: transparent;
      font-weight: 500;
    }
    #latexCode {
      position: relative;
      z-index: 1;
      padding: 12px 48px 48px 12px;
      white-space: pre;
      overflow: auto;
    }
    #lineNumbers {
      padding: 12px 8px 48px 0;
      white-space: pre;
    }
    @keyframes inverseLinePulse {
      0%   { background-color: rgba(251, 191, 36, 0.36); box-shadow: inset 3px 0 0 #fbbf24; }
      40%  { background-color: rgba(251, 191, 36, 0.24); box-shadow: inset 3px 0 0 #fbbf24; }
      100% { background-color: rgba(251, 191, 36, 0.00); box-shadow: inset 3px 0 0 rgba(251, 191, 36, 0); }
    }
    @keyframes inverseWordPulse {
      0%   { background-color: rgba(250, 204, 21, 0.72); box-shadow: 0 0 0 2px rgba(250, 204, 21, 0.55); }
      40%  { background-color: rgba(250, 204, 21, 0.48); box-shadow: 0 0 0 1px rgba(250, 204, 21, 0.30); }
      100% { background-color: rgba(250, 204, 21, 0.00); box-shadow: 0 0 0 0 rgba(250, 204, 21, 0); }
    }
    .hl-band {
      position: absolute;
      left: 0;
      right: 0;
      background-color: rgba(251, 191, 36, 0.22);
      box-shadow: inset 3px 0 0 #fbbf24;
      pointer-events: none;
    }
    .hl-band.fading { animation: inverseLinePulse 3.6s ease-out forwards; }
    .hl-word {
      border-radius: 3px;
      background-color: rgba(250, 204, 21, 0.58);
      color: transparent;
    }
    .hl-word.fading { animation: inverseWordPulse 3.6s ease-out forwards; }
  </style>
</head>
<body class="bg-[#11111b] text-[#cdd6f4] h-screen flex flex-col overflow-hidden m-0 p-0 select-none">

  <!-- Top Toast Notification -->
  <div id="toastNotification" class="fixed top-14 right-4 z-50 transform transition-all duration-300 translate-y-[-140px] opacity-0 pointer-events-none">
    <div class="bg-[#181825] border border-emerald-500/80 shadow-2xl rounded-xl p-3 flex items-center space-x-3 text-xs text-white max-w-[92vw]">
      <div id="toastIcon" class="w-7 h-7 rounded-full bg-emerald-500/20 text-emerald-400 flex items-center justify-center shrink-0 text-sm font-bold">
        &#10003;
      </div>
      <div class="space-y-0.5 min-w-0">
        <div id="toastTitle" class="font-semibold text-emerald-400 text-xs">Saved to Downloads Folder!</div>
        <div id="toastMsg" class="text-gray-300 font-mono text-[11px] truncate max-w-[260px]">Downloads Folder</div>
      </div>
      <button id="toastExplorerBtn" onclick="openInExplorer()" class="ml-1 bg-blue-600 hover:bg-blue-700 text-white px-2.5 py-1.5 rounded-lg text-[11px] font-medium transition pointer-events-auto shadow-sm flex items-center gap-1 shrink-0 cursor-pointer active:scale-95">
        <svg class="w-3.5 h-3.5" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M5 19a2 2 0 01-2-2V7a2 2 0 012-2h4l2 2h4a2 2 0 012 2v1M5 19h14a2 2 0 002-2v-5a2 2 0 00-2-2H9a2 2 0 00-2 2v5a2 2 0 01-2 2z"/></svg>
        <span>Open</span>
      </button>
    </div>
  </div>

  <!-- VIEW 1: Overleaf-style Projects Dashboard View -->
  <div id="projectsDashboardView" class="hidden flex-1 flex-col h-full bg-[#11111b] overflow-hidden">
    <header class="min-h-12 border-b border-[#28283d] bg-[#181825] px-4 py-2 flex flex-wrap items-center justify-between gap-2 shrink-0 shadow-sm z-10">
      <div class="flex items-center space-x-2.5">
        <div class="w-7 h-7 rounded-lg bg-blue-600 flex items-center justify-center text-white font-bold text-xs shadow-md shrink-0">L</div>
        <div class="leading-tight">
          <div class="flex items-center space-x-1.5">
            <span class="text-sm font-bold text-white tracking-tight">LaTeX Studio</span>
            <span class="hidden sm:inline px-1.5 py-0.2 rounded text-[10px] font-mono font-medium bg-blue-500/10 text-blue-400 border border-blue-500/20">Overleaf Companion</span>
          </div>
          <div class="text-[10px] text-gray-400 hidden sm:block">Tectonic XeTeX &bull; Disk-Sync Protected</div>
        </div>
      </div>

      <div class="flex-1 min-w-[160px] max-w-md">
        <div class="relative">
          <svg class="w-3.5 h-3.5 text-gray-500 absolute left-3 top-2" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M21 21l-6-6m2-5a7 7 0 11-14 0 7 7 0 0114 0z"/></svg>
          <input type="text" id="projectSearchInput" oninput="onSearchProjects(this.value)" placeholder="Search projects..." class="w-full bg-[#11111b] border border-[#313244] text-xs text-white rounded-lg pl-8 pr-3 py-1.5 focus:border-blue-500 focus:ring-1 focus:ring-blue-500 outline-none placeholder-gray-500 transition font-sans" />
        </div>
      </div>

      <div class="flex items-center space-x-2">
        <button onclick="refreshProjectsDashboard()" title="Refresh projects" class="p-1.5 rounded-lg bg-[#24273a] hover:bg-[#313244] text-gray-300 hover:text-white border border-[#363a4f] transition cursor-pointer active:scale-95">
          <svg class="w-3.5 h-3.5" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M4 4v5h.582m15.356 2A8.001 8.001 0 004.582 9m0 0H9m11 11v-5h-.581m0 0a8.003 8.003 0 01-15.357-2m15.357 2H15"/></svg>
        </button>

        <button onclick="openNewProjectModal()" class="flex items-center space-x-1 text-xs bg-blue-600 hover:bg-blue-500 text-white px-3 py-1.5 rounded-lg transition font-semibold shadow-sm cursor-pointer active:scale-95 whitespace-nowrap">
          <span class="text-sm font-bold leading-none">+</span>
          <span>New Project</span>
        </button>

        <button id="dashReturnToEditorBtn" onclick="returnToEditor()" class="hidden flex items-center space-x-1 text-xs bg-emerald-600/20 hover:bg-emerald-600 text-emerald-300 hover:text-white px-2.5 py-1.5 rounded-lg border border-emerald-500/30 transition font-medium cursor-pointer whitespace-nowrap">
          <span>Editor</span>
          <svg class="w-3.5 h-3.5" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M14 5l7 7m0 0l-7 7m7-7H3"/></svg>
        </button>
      </div>
    </header>

    <div class="flex-1 overflow-y-auto px-4 py-6">
      <div class="max-w-6xl mx-auto space-y-5">
        <div class="flex flex-wrap items-center justify-between gap-2">
          <div>
            <h1 class="text-lg font-bold text-white flex items-center gap-2">
              <span>All Projects</span>
              <span id="dashProjectCountBadge" class="text-xs font-mono font-medium px-2 py-0.5 rounded-full bg-[#24273a] text-gray-300 border border-[#363a4f]">0</span>
            </h1>
            <p class="text-[11px] text-gray-400 mt-0.5">
              Discovered workspaces: <code id="dashProjectsRootLabel" class="text-blue-400 font-mono">__PROJECTS_ROOT_LABEL__</code>
            </p>
          </div>

          <div class="flex items-center space-x-2 text-xs text-gray-400">
            <span id="dashBackendDot" class="w-2 h-2 rounded-full bg-emerald-400 animate-pulse"></span>
            <span id="dashBackendLabel">Backend Connected</span>
          </div>
        </div>

        <div class="bg-[#181825] border border-[#28283d] rounded-xl overflow-x-auto shadow-xl">
          <table class="w-full text-left text-xs border-collapse min-w-[560px]">
            <thead>
              <tr class="border-b border-[#28283d] bg-[#14141f] text-gray-400 font-medium uppercase tracking-wider text-[10px]">
                <th class="py-3 px-4">Project Title</th>
                <th class="py-3 px-3">Class</th>
                <th class="py-3 px-3">Status / Pages</th>
                <th class="py-3 px-3">Last Modified</th>
                <th class="py-3 px-4 text-right">Actions</th>
              </tr>
            </thead>
            <tbody id="projectsTableBody" class="divide-y divide-[#222233]"></tbody>
          </table>

          <div id="projectsEmptyState" class="hidden py-14 flex flex-col items-center justify-center text-center text-gray-400 space-y-3">
            <div class="w-12 h-12 rounded-full bg-[#24273a] flex items-center justify-center text-gray-500">
              <svg class="w-6 h-6" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M3 7v10a2 2 0 002 2h14a2 2 0 002-2V9a2 2 0 00-2-2h-6l-2-2H5a2 2 0 00-2 2z"/></svg>
            </div>
            <div>
              <div class="text-sm font-semibold text-gray-300">No projects found</div>
              <div class="text-xs text-gray-500 mt-0.5">Try searching with another keyword or create a new project.</div>
            </div>
            <button onclick="openNewProjectModal()" class="mt-2 bg-blue-600 hover:bg-blue-500 text-white px-3.5 py-1.5 rounded-lg text-xs font-medium transition cursor-pointer">
              + Create New Project
            </button>
          </div>
        </div>
      </div>
    </div>
  </div>

  <!-- VIEW 2: Overleaf-style Split Studio Editor View -->
  <div id="studioView" class="flex-1 flex flex-col h-full overflow-hidden relative">
    <!-- Responsive Top Navigation Bar (Clean in narrow side panel AND full browser) -->
    <header class="min-h-11 border-b border-[#28283d] bg-[#181825] px-2.5 py-1.5 flex flex-wrap items-center justify-between gap-1.5 shrink-0 shadow-sm z-20">
      <div class="flex items-center gap-1.5 min-w-0 flex-wrap">
        <button onclick="showProjectsDashboard()" class="flex items-center space-x-1 text-[11px] bg-[#24273a] hover:bg-[#313244] text-white px-2 py-1 rounded-lg border border-[#3b3f58] transition font-semibold cursor-pointer active:scale-95 whitespace-nowrap shrink-0" title="View all projects in dashboard">
          <svg class="w-3 h-3 text-gray-300" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2.5" d="M10 19l-7-7m0 0l7-7m-7 7h18"/></svg>
          <span>Projects</span>
        </button>

        <!-- Current Project Name with Quick Switcher & Inline Rename trigger -->
        <div class="relative flex items-center gap-1 bg-[#11111b] px-2 py-1 rounded-lg border border-[#313244] min-w-0">
          <button onclick="toggleProjectSwitcher(event)" class="flex items-center gap-1 text-left hover:text-blue-300 transition cursor-pointer min-w-0" title="Click to switch project quickly">
            <svg class="w-3 h-3 text-blue-400 shrink-0" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M3 7v10a2 2 0 002 2h14a2 2 0 002-2V9a2 2 0 00-2-2h-6l-2-2H5a2 2 0 00-2 2z"/></svg>
            <span id="studioProjectTitle" class="text-[11px] font-semibold text-white max-w-[140px] md:max-w-[200px] truncate"></span>
            <svg class="w-3 h-3 text-gray-400 shrink-0" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M19 9l-7 7-7-7"/></svg>
          </button>
          <button onclick="triggerRenameFromHeader()" class="p-0.5 text-gray-400 hover:text-blue-400 rounded transition cursor-pointer shrink-0" title="Rename this project">
            <svg class="w-3 h-3" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M15.232 5.232l3.536 3.536m-2.036-5.036a2.5 2.5 0 113.536 3.536L6.5 21.036H3v-3.572L16.732 3.732z"/></svg>
          </button>

          <div id="projectSwitcherMenu" class="hidden absolute left-0 top-8 w-72 bg-[#181825] border border-[#363a4f] rounded-xl shadow-2xl z-50 py-1.5 overflow-hidden">
            <div class="px-3 py-1.5 text-[10px] font-mono uppercase tracking-wider text-gray-400 border-b border-[#28283d] flex items-center justify-between">
              <span>Switch Project</span>
              <button onclick="showProjectsDashboard()" class="text-blue-400 hover:underline cursor-pointer normal-case">Manage All</button>
            </div>
            <div id="projectSwitcherList" class="max-h-64 overflow-y-auto divide-y divide-[#222233]/60"></div>
          </div>
        </div>

        <button onclick="openNewProjectModal()" class="flex items-center space-x-1 text-[11px] bg-[#24273a] hover:bg-[#313244] text-gray-200 px-2 py-1 rounded-lg transition font-medium border border-[#363a4f] cursor-pointer active:scale-95 whitespace-nowrap shrink-0" title="Create another project">
          <span class="text-blue-400 font-bold">+</span>
          <span>New</span>
        </button>

        <span id="currentFileNameBadge" class="hidden lg:inline text-[11px] font-mono text-gray-300 bg-black/20 px-2 py-0.5 rounded border border-[#28283d] truncate max-w-[160px]">main.tex</span>
      </div>

      <div class="flex items-center gap-1.5 flex-wrap">
        <div id="statusBadge" class="flex items-center space-x-1 text-[11px] text-emerald-400 bg-emerald-500/10 px-2 py-1 rounded-full border border-emerald-500/20 whitespace-nowrap shrink-0">
          <span id="statusDot" class="w-1.5 h-1.5 rounded-full bg-emerald-400 animate-pulse"></span>
          <span id="statusText" class="font-medium text-[10px]">Ready</span>
        </div>

        <button id="autoCompileToggleBtn" onclick="toggleAutoCompile()" class="flex items-center space-x-1 text-[11px] bg-[#24273a] hover:bg-[#313244] text-emerald-400 px-2 py-1 rounded-lg border border-emerald-500/30 transition font-medium cursor-pointer active:scale-95 whitespace-nowrap shrink-0" title="Toggle automatic compilation on edit">
          <span id="autoCompileDot" class="w-1.5 h-1.5 rounded-full bg-emerald-400 animate-pulse"></span>
          <span id="autoCompileLabel" class="font-medium text-[10px]">Live: ON</span>
        </button>

        <button onclick="triggerCompile(false)" id="recompileBtn" class="flex items-center space-x-1 text-[11px] bg-emerald-600 hover:bg-emerald-500 text-white px-2.5 py-1 rounded-lg transition font-semibold shadow-sm cursor-pointer active:scale-95 whitespace-nowrap shrink-0" title="Recompile (Ctrl+Enter)">
          <svg class="w-3 h-3 shrink-0" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2.5" d="M4 4v5h.582m15.356 2A8.001 8.001 0 004.582 9m0 0H9m11 11v-5h-.581m0 0a8.003 8.003 0 01-15.357-2m15.357 2H15"/></svg>
          <span>Recompile</span>
          <kbd class="hidden xl:inline text-[9px] bg-emerald-800/80 px-1 py-0.2 rounded font-mono font-normal">Ctrl+Enter</kbd>
        </button>

        <button onclick="exportDownloads('pdf')" class="flex items-center space-x-1 text-[11px] bg-blue-600 hover:bg-blue-500 text-white px-2.5 py-1 rounded-lg transition font-medium shadow-sm cursor-pointer active:scale-95 whitespace-nowrap shrink-0" title="Download compiled PDF to system Downloads folder">
          <svg class="w-3 h-3 shrink-0" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M12 10v6m0 0l-3-3m3 3l3-3m2 8H7a2 2 0 01-2-2V5a2 2 0 012-2h5.586a1 1 0 01.707.293l5.414 5.414a1 1 0 01.293.707V19a2 2 0 01-2 2z"/></svg>
          <span>PDF</span>
        </button>

        <button onclick="exportDownloads('zip')" class="flex items-center space-x-1 text-[11px] bg-purple-600 hover:bg-purple-500 text-white px-2.5 py-1 rounded-lg transition font-medium shadow-sm cursor-pointer active:scale-95 whitespace-nowrap shrink-0" title="Download Overleaf-ready project ZIP to system Downloads folder">
          <svg class="w-3 h-3 shrink-0" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M5 8h14M5 8a2 2 0 110-4h14a2 2 0 110 4M5 8v10a2 2 0 002 2h10a2 2 0 002-2V8m-9 4h4"/></svg>
          <span>ZIP</span>
        </button>

        <button onclick="copyCode()" id="copyBtn" class="flex items-center space-x-1 text-[11px] border border-[#313244] text-gray-300 px-2 py-1 rounded-lg hover:bg-[#24273a] transition font-medium cursor-pointer whitespace-nowrap shrink-0" title="Copy current file contents">
          <span id="copyBtnText">Copy</span>
        </button>
      </div>
    </header>

    <!-- Split Studio Layout -->
    <div class="flex-1 flex overflow-hidden min-h-0">

      <!-- Left Pane: LaTeX Code Editor (46%) -->
      <div class="w-[46%] min-w-0 flex flex-col border-r border-[#28283d] bg-[#181825] text-[#cdd6f4]">
        <!-- Dynamic Multi-File Tab Bar -->
        <div class="h-9 bg-[#11111b] border-b border-[#28283d] px-2 flex items-center justify-between text-xs gap-2 shrink-0">
          <div id="editorTabsContainer" class="flex items-center gap-1 overflow-x-auto no-scrollbar min-w-0 flex-1 h-full pt-1"></div>
          <div class="hidden md:flex items-center space-x-1.5 text-[10px] text-gray-400 font-mono whitespace-nowrap shrink-0 pr-1">
            <span class="w-1.5 h-1.5 rounded-full bg-emerald-400"></span>
            <span>XeTeX</span>
          </div>
        </div>

        <!-- External Disk Change / Conflict Banner -->
        <div id="conflictBanner" class="hidden bg-amber-950/90 border-b border-amber-500/50 px-3 py-2 text-[11px] text-amber-100 shrink-0">
          <div class="flex flex-wrap items-center justify-between gap-2">
            <div class="flex items-center gap-1.5 min-w-0">
              <svg class="w-3.5 h-3.5 text-amber-400 shrink-0" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M12 9v2m0 4h.01M10.29 3.86L1.82 18a2 2 0 001.71 3h16.94a2 2 0 001.71-3L13.71 3.86a2 2 0 00-3.42 0z"/></svg>
              <span id="conflictBannerText" class="leading-snug">This file changed externally on disk. Auto-save is paused to protect your edits.</span>
            </div>
            <div class="flex items-center gap-1.5 shrink-0">
              <button onclick="resolveConflictReload()" class="px-2 py-1 rounded bg-emerald-600 hover:bg-emerald-500 text-white font-semibold text-[10px] cursor-pointer whitespace-nowrap">Load Disk Version</button>
              <button onclick="resolveConflictOverwrite()" class="px-2 py-1 rounded bg-amber-600 hover:bg-amber-500 text-white font-semibold text-[10px] cursor-pointer whitespace-nowrap">Overwrite Disk</button>
              <button onclick="dismissConflictBanner()" class="px-1.5 py-1 text-gray-300 hover:text-white cursor-pointer font-bold">&times;</button>
            </div>
          </div>
        </div>

        <!-- Code Textarea, Highlight Backdrop & Line Numbers -->
        <div class="flex-1 flex overflow-hidden relative min-h-0">
          <div id="lineNumbers" class="w-10 bg-[#11111b] text-gray-600 text-right select-none editor-metrics border-r border-[#28283d] overflow-hidden shrink-0">1</div>
          <div class="flex-1 min-w-0 relative overflow-hidden">
            <div id="editorHighlightLayer" aria-hidden="true">
              <div id="editorHighlightInner">
                <div id="editorHighlightBand" class="hidden hl-band"></div>
                <pre id="editorHighlightText" class="editor-metrics"></pre>
              </div>
            </div>
            <textarea id="latexCode" spellcheck="false" onscroll="syncScroll()" class="w-full h-full bg-transparent text-[#cdd6f4] resize-none outline-none editor-metrics selection:bg-blue-600/30 font-medium"></textarea>
          </div>
        </div>

        <!-- Collapsible In-App LaTeX Error Drawer -->
        <div id="errorDrawer" class="hidden bg-red-950/80 border-t border-red-500/40 px-3 py-2 text-xs font-mono text-red-200 shrink-0">
          <div class="flex items-center justify-between font-semibold text-red-400 mb-1">
            <span class="flex items-center gap-1.5">
              <svg class="w-3.5 h-3.5 text-red-400 shrink-0" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M12 8v4m0 4h.01M21 12a9 9 0 11-18 0 9 9 0 0118 0z"/></svg>
              <span>LaTeX Notice</span>
            </span>
            <button onclick="dismissErrorDrawer()" class="text-gray-400 hover:text-white cursor-pointer font-bold px-1">&times;</button>
          </div>
          <pre id="errorDrawerText" class="text-[11px] leading-snug whitespace-pre-wrap max-h-24 overflow-y-auto selection:bg-red-800 text-red-300"></pre>
        </div>

        <!-- Editor Footer -->
        <div class="h-7 bg-[#11111b] border-t border-[#28283d] px-3 flex items-center justify-between text-[10px] text-gray-400 font-mono shrink-0 gap-2">
          <div class="flex items-center gap-2 min-w-0">
            <span id="lineCount" class="whitespace-nowrap">Lines: 0</span>
            <span id="dirtyIndicator" class="hidden text-amber-400 whitespace-nowrap">&bull; Unsaved</span>
          </div>
          <span id="syncFooterStatus" class="text-emerald-400 flex items-center gap-1 font-sans whitespace-nowrap truncate">
            <svg class="w-3 h-3 shrink-0" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M5 13l4 4L19 7"/></svg>
            <span>Disk-Sync Active</span>
          </span>
        </div>
      </div>

      <!-- Right Pane: Real Vector PDF.js Canvas Viewer with Native Text Selection (54%) -->
      <div class="w-[54%] min-w-0 flex flex-col viewer-bg overflow-hidden relative">

        <!-- Responsive PDF Toolbar -->
        <div class="min-h-9 bg-[#1a1b1e] border-b border-[#2c2d31] px-2.5 py-1 flex flex-wrap items-center justify-between gap-1.5 text-[11px] text-gray-200 shrink-0">
          <div class="flex items-center gap-1.5 flex-wrap">
            <span class="hidden sm:inline font-semibold text-gray-200 tracking-wide whitespace-nowrap">PDF</span>
            <span id="pageCountBadge" class="bg-[#28292d] px-2 py-0.5 rounded text-[10px] text-gray-300 font-mono border border-gray-700 whitespace-nowrap">
              Page 1 of 1
            </span>
            <span class="hidden lg:inline text-[10px] bg-blue-500/10 text-blue-400 px-1.5 py-0.5 rounded border border-blue-500/20 font-medium whitespace-nowrap" title="Select text to copy, or double-click any word to jump to its LaTeX source line">
              Dbl-click to jump
            </span>
          </div>

          <div class="flex items-center gap-1.5 text-[10px] flex-wrap">
            <span id="compileTime" class="text-emerald-400 font-mono font-medium whitespace-nowrap">&#10003; Ready</span>

            <div class="flex items-center bg-[#28292d] border border-gray-700 rounded-lg p-0.5">
              <button onclick="stepZoom(-5)" class="w-5 h-5 flex items-center justify-center hover:bg-gray-700 text-gray-200 hover:text-white rounded font-bold text-xs transition active:scale-90 cursor-pointer" title="Zoom out (-5%)">
                &minus;
              </button>
              <div class="flex items-center px-0.5">
                <input type="number" id="zoomInput" value="100" min="20" max="300" step="1" onchange="onZoomInputCommit(this.value)" oninput="onZoomInputDebounced(this.value)" class="w-9 bg-transparent text-center font-mono text-[10px] text-white outline-none font-semibold" />
                <span class="text-gray-400 text-[9px]">%</span>
              </div>
              <button onclick="stepZoom(5)" class="w-5 h-5 flex items-center justify-center hover:bg-gray-700 text-gray-200 hover:text-white rounded font-bold text-xs transition active:scale-90 cursor-pointer" title="Zoom in (+5%)">
                &#43;
              </button>
            </div>

            <button onclick="fitWidth()" class="hover:bg-gray-700 text-gray-300 hover:text-white px-1.5 py-0.5 rounded transition text-[10px] cursor-pointer whitespace-nowrap" title="Fit page width">
              Fit
            </button>
            <button onclick="setExactZoom(100)" class="hidden sm:inline hover:bg-gray-700 text-gray-300 hover:text-white px-1.5 py-0.5 rounded transition text-[10px] cursor-pointer whitespace-nowrap">
              100%
            </button>
          </div>
        </div>

        <div id="compileProgressBar" class="h-0.5 w-full bg-transparent overflow-hidden shrink-0">
          <div id="compileProgressLine" class="h-full bg-blue-500 w-full hidden animate-pulse"></div>
        </div>

        <div id="pagesViewport" class="flex-1 overflow-y-auto p-4 md:p-6 space-y-6 flex flex-col items-center select-text min-h-0"></div>

        <div id="liveCompilingPill" class="absolute bottom-5 right-6 z-40 bg-[#181825]/95 border border-blue-500/50 text-blue-300 px-3 py-1.5 rounded-full shadow-2xl text-[11px] font-mono hidden items-center space-x-2 backdrop-blur-md pointer-events-none">
          <svg class="animate-spin h-3.5 w-3.5 text-blue-400" fill="none" viewBox="0 0 24 24">
            <circle class="opacity-25" cx="12" cy="12" r="10" stroke="currentColor" stroke-width="4"></circle>
            <path class="opacity-75" fill="currentColor" d="M4 12a8 8 0 018-8v8H4z"></path>
          </svg>
          <span id="liveCompilingMsg">Rendering live preview...</span>
        </div>
      </div>
    </div>
  </div>

  <!-- MODAL 1: Rename Project Modal -->
  <div id="renameModal" class="fixed inset-0 bg-black/75 backdrop-blur-xs z-50 hidden items-center justify-center p-4">
    <div class="bg-[#181825] border border-[#313244] rounded-2xl w-full max-w-md p-6 shadow-2xl space-y-5">
      <div class="flex items-center justify-between">
        <h3 class="text-base font-bold text-white flex items-center gap-2">
          <svg class="w-4 h-4 text-blue-400" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M15.232 5.232l3.536 3.536m-2.036-5.036a2.5 2.5 0 113.536 3.536L6.5 21.036H3v-3.572L16.732 3.732z"/></svg>
          <span>Rename Project</span>
        </h3>
        <button onclick="closeRenameModal()" class="text-gray-400 hover:text-white text-lg font-bold p-1 cursor-pointer">&times;</button>
      </div>
      <input type="hidden" id="renameTargetProjectId" value="" />
      <div>
        <label class="block text-xs font-semibold text-gray-300 mb-1.5">Project Title</label>
        <input type="text" id="renameProjectInput" class="w-full bg-[#11111b] border border-[#363a4f] rounded-lg px-3.5 py-2 text-xs text-white focus:border-blue-500 outline-none font-medium" />
        <p class="text-[11px] text-gray-500 mt-1.5">Updates the project title across the studio, dashboard, and exports.</p>
      </div>
      <div class="flex items-center justify-end space-x-2.5 pt-2">
        <button onclick="closeRenameModal()" class="px-4 py-2 text-xs font-medium text-gray-300 hover:text-white hover:bg-[#24273a] rounded-lg transition cursor-pointer">Cancel</button>
        <button onclick="submitRenameProject()" id="submitRenameBtn" class="px-4 py-2 text-xs font-semibold bg-blue-600 hover:bg-blue-500 text-white rounded-lg transition shadow-sm cursor-pointer active:scale-95">Save Changes</button>
      </div>
    </div>
  </div>

  <!-- MODAL 2: Delete Project Modal -->
  <div id="deleteModal" class="fixed inset-0 bg-black/80 backdrop-blur-xs z-50 hidden items-center justify-center p-4">
    <div class="bg-[#181825] border border-red-500/30 rounded-2xl w-full max-w-md p-6 shadow-2xl space-y-5">
      <div class="flex items-center justify-between">
        <h3 class="text-base font-bold text-red-400 flex items-center gap-2">
          <svg class="w-5 h-5 text-red-400" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M19 7l-.867 12.142A2 2 0 0116.138 21H7.862a2 2 0 01-1.995-1.858L5 7m5 4v6m4-6v6m1-10V4a1 1 0 00-1-1h-4a1 1 0 00-1 1v3M4 7h16"/></svg>
          <span>Delete Project</span>
        </h3>
        <button onclick="closeDeleteModal()" class="text-gray-400 hover:text-white text-lg font-bold p-1 cursor-pointer">&times;</button>
      </div>
      <input type="hidden" id="deleteTargetProjectId" value="" />
      <div>
        <p class="text-xs text-gray-300">Are you sure you want to permanently delete <strong id="deleteProjectNameDisplay" class="text-white"></strong>?</p>
        <p class="text-xs text-red-400/90 mt-2 bg-red-500/10 border border-red-500/20 p-2.5 rounded-lg leading-relaxed">
          Warning: All files (.tex, references.bib, compiled PDF, figures) in this project directory will be permanently removed.
        </p>
      </div>
      <div class="flex items-center justify-end space-x-2.5 pt-2">
        <button onclick="closeDeleteModal()" class="px-4 py-2 text-xs font-medium text-gray-300 hover:text-white hover:bg-[#24273a] rounded-lg transition cursor-pointer">Cancel</button>
        <button onclick="submitDeleteProject()" id="submitDeleteBtn" class="px-4 py-2 text-xs font-semibold bg-red-600 hover:bg-red-500 text-white rounded-lg transition shadow-sm cursor-pointer active:scale-95">Delete Permanently</button>
      </div>
    </div>
  </div>

  <!-- MODAL 3: New Project Modal -->
  <div id="newProjectModal" class="fixed inset-0 bg-black/75 backdrop-blur-xs z-50 hidden items-center justify-center p-4">
    <div class="bg-[#181825] border border-[#313244] rounded-2xl w-full max-w-md p-6 shadow-2xl space-y-5">
      <div class="flex items-center justify-between">
        <h3 class="text-base font-bold text-white flex items-center gap-2">
          <svg class="w-4 h-4 text-blue-400" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M12 4v16m8-8H4"/></svg>
          <span>Create New Project</span>
        </h3>
        <button onclick="closeNewProjectModal()" class="text-gray-400 hover:text-white text-lg font-bold p-1 cursor-pointer">&times;</button>
      </div>
      <div class="space-y-4">
        <div>
          <label class="block text-xs font-semibold text-gray-300 mb-1.5">Project Name</label>
          <input type="text" id="newProjName" placeholder="e.g. LLM Inference Benchmark" class="w-full bg-[#11111b] border border-[#363a4f] rounded-lg px-3.5 py-2 text-xs text-white focus:border-blue-500 outline-none font-medium" />
        </div>
        <div>
          <label class="block text-xs font-semibold text-gray-300 mb-1.5">LaTeX Document Template</label>
          <select id="newProjTemplate" class="w-full bg-[#11111b] border border-[#363a4f] rounded-lg px-3 py-2 text-xs text-white focus:border-blue-500 outline-none">
            <option value="ieee">IEEE Transactions (2-column journal/conference)</option>
            <option value="report">Academic Technical Report / Preprint</option>
            <option value="blank">Minimal Blank Document</option>
          </select>
        </div>
      </div>
      <div class="flex items-center justify-end space-x-2.5 pt-2">
        <button onclick="closeNewProjectModal()" class="px-4 py-2 text-xs font-medium text-gray-300 hover:text-white hover:bg-[#24273a] rounded-lg transition cursor-pointer">Cancel</button>
        <button onclick="submitNewProject()" id="submitNewProjBtn" class="px-4 py-2 text-xs font-semibold bg-blue-600 hover:bg-blue-500 text-white rounded-lg transition shadow-sm cursor-pointer active:scale-95">Create &amp; Open</button>
      </div>
    </div>
  </div>

  <script>
    const FALLBACK_API_BASE = __API_BASE__;
    const CANDIDATE_PORTS = [17357, 17358, 17359, 27357, 27358, 37357, 47357, 8757, 9857, 7357];
    let API_BASE = window.location.protocol.startsWith('http') ? window.location.origin : FALLBACK_API_BASE;
    let backendOnline = false;
    let pageObserver = null;
    let pageRenderGeneration = 0;
    let pdfLoadGeneration = 0;
    let toastTimer = null;
    let highlightTimer = null;

    let currentProjectId = __CURRENT_PROJ_ID__;
    let projectsList = __PROJECTS_LIST__;
    let currentPdfBase64 = __PDF_BASE64__;
    let currentPdfHash = __PDF_HASH__;
    let currentPdfDoc = null;
    let firstPageUnscaledWidth = 595;

    let projectFiles = __PROJECT_FILES__;
    let fileContents = __FILE_CONTENTS__;
    let diskHashes = __FILE_HASHES__;
    let dirtyFiles = {};
    let conflictPaused = false;
    let conflictFilename = null;
    let syncCheckInFlight = false;

    let activeFile = projectFiles.includes("main.tex") ? "main.tex" : (projectFiles[0] || "main.tex");
    let currentZoom = 100;
    let zoomDebounceTimer = null;
    let lastExportedType = 'pdf';
    let currentView = 'studio';

    let autoCompileEnabled = true;
    let autoCompileTimer = null;
    let isCompiling = false;
    let pendingCompile = false;

    function escapeHtml(str) {
      return String(str == null ? '' : str)
        .replace(/&/g, '&amp;')
        .replace(/</g, '&lt;')
        .replace(/>/g, '&gt;')
        .replace(/"/g, '&quot;')
        .replace(/'/g, '&#39;');
    }

    function setBackendConnectionState(online, healthData = null) {
      backendOnline = online;
      const dot = document.getElementById('dashBackendDot');
      const lbl = document.getElementById('dashBackendLabel');
      const rootLbl = document.getElementById('dashProjectsRootLabel');
      const statusText = document.getElementById('statusText');
      const statusDot = document.getElementById('statusDot');
      const badge = document.getElementById('statusBadge');

      if (online) {
        let portStr = '';
        try { portStr = new URL(API_BASE).port || ''; } catch (e) {}
        if (dot) dot.className = "w-2 h-2 rounded-full bg-emerald-400 animate-pulse";
        if (lbl) lbl.innerText = portStr ? `Backend Active (Port ${portStr})` : "Backend Connected";
        if (healthData && healthData.projects_dir && rootLbl) {
          rootLbl.innerText = healthData.projects_dir;
        }
        if (statusText && (statusText.innerText === "Backend Offline" || statusText.innerText === "Offline Preview")) {
          statusText.innerText = "Ready";
          if (statusDot) statusDot.className = "w-1.5 h-1.5 rounded-full bg-emerald-400 animate-pulse";
          if (badge) badge.className = "flex items-center space-x-1 text-[11px] text-emerald-400 bg-emerald-500/10 px-2 py-1 rounded-full border border-emerald-500/20 whitespace-nowrap shrink-0";
        }
      } else {
        if (dot) dot.className = "w-2 h-2 rounded-full bg-amber-400";
        if (lbl) lbl.innerText = "Backend Offline (Static View)";
        if (statusText && statusText.innerText === "Ready" && currentPdfBase64) {
          statusText.innerText = "Offline Preview";
          if (statusDot) statusDot.className = "w-1.5 h-1.5 rounded-full bg-amber-400";
          if (badge) badge.className = "flex items-center space-x-1 text-[11px] text-amber-400 bg-amber-500/10 px-2 py-1 rounded-full border border-amber-500/20 whitespace-nowrap shrink-0";
        }
      }
    }

    async function checkApiUrl(baseUrl) {
      try {
        const ctrl = new AbortController();
        const tid = setTimeout(() => ctrl.abort(), 600);
        const res = await fetch(`${baseUrl}/api/health`, { signal: ctrl.signal });
        clearTimeout(tid);
        if (res.ok) {
          const data = await res.json();
          if (data && data.status === 'ok') return data;
        }
      } catch (e) {}
      return null;
    }

    async function resolveApiBase() {
      if (window.location.protocol.startsWith('http')) {
        API_BASE = window.location.origin;
        const h = await checkApiUrl(API_BASE);
        if (h) {
          setBackendConnectionState(true, h);
          initPdfWorker();
          return API_BASE;
        }
      }
      const primaryHealth = await checkApiUrl(API_BASE);
      if (primaryHealth) {
        setBackendConnectionState(true, primaryHealth);
        return API_BASE;
      }
      const checks = CANDIDATE_PORTS.map(async (p) => {
        const url = `http://127.0.0.1:${p}`;
        const h = await checkApiUrl(url);
        return h ? { url, health: h } : null;
      });
      const results = await Promise.all(checks);
      const found = results.find(Boolean);
      if (found) {
        API_BASE = found.url;
        setBackendConnectionState(true, found.health);
        initPdfWorker();
        return API_BASE;
      }
      setBackendConnectionState(false);
      return null;
    }

    function initPdfWorker() {
      if (typeof pdfjsLib === 'undefined') return;
      // Inlined pdf.worker.min.js populates globalThis.pdfjsWorker.WorkerMessageHandler directly
      // so PDF.js runs without blob: URLs (fixes null-origin iframe CSP failure).
      if (globalThis.pdfjsWorker && globalThis.pdfjsWorker.WorkerMessageHandler) {
        return;
      }
      try {
        pdfjsLib.GlobalWorkerOptions.workerSrc = `${API_BASE}/static/pdf.worker.min.js`;
      } catch (e) {}
    }

    function updateDirtyUI() {
      const ind = document.getElementById('dirtyIndicator');
      if (ind) {
        if (dirtyFiles[activeFile]) ind.classList.remove('hidden');
        else ind.classList.add('hidden');
      }
      renderEditorTabs();
    }

    function renderEditorTabs() {
      const container = document.getElementById('editorTabsContainer');
      if (!container) return;
      const files = (projectFiles && projectFiles.length > 0) ? projectFiles : ['main.tex', 'references.bib'];
      container.innerHTML = files.map((fname) => {
        const isActive = fname === activeFile;
        const isDirty = !!dirtyFiles[fname];
        const shortName = fname.split('/').pop();
        const cls = isActive
          ? 'px-2.5 py-1 bg-[#181825] text-blue-400 font-mono text-[11px] font-semibold rounded-t-md border-t-2 border-blue-500 flex items-center gap-1.5 transition cursor-pointer whitespace-nowrap shrink-0'
          : 'px-2.5 py-1 text-gray-400 hover:text-gray-200 font-mono text-[11px] rounded-t-md flex items-center gap-1.5 transition cursor-pointer whitespace-nowrap shrink-0';
        const dirtyDot = isDirty ? '<span class="w-1.5 h-1.5 rounded-full bg-amber-400 shrink-0" title="Unsaved local edits"></span>' : '';
        return `<button data-filename="${escapeHtml(fname)}" onclick="switchTab(this.dataset.filename)" class="${cls}" title="${escapeHtml(fname)}"><span>${escapeHtml(shortName)}</span>${dirtyDot}</button>`;
      }).join('');
    }

    function showConflictBanner(filename, msg) {
      conflictPaused = true;
      conflictFilename = filename;
      if (autoCompileTimer) {
        clearTimeout(autoCompileTimer);
        autoCompileTimer = null;
      }
      const banner = document.getElementById('conflictBanner');
      const txt = document.getElementById('conflictBannerText');
      if (txt) txt.innerText = msg || `${filename} was updated on disk. Auto-compile is paused to prevent overwriting external edits.`;
      if (banner) banner.classList.remove('hidden');
      const footer = document.getElementById('syncFooterStatus');
      if (footer) {
        footer.className = "text-amber-400 flex items-center gap-1 font-sans whitespace-nowrap truncate";
        footer.innerText = "Conflict: Disk Changed";
      }
    }

    function dismissConflictBanner() {
      const banner = document.getElementById('conflictBanner');
      if (banner) banner.classList.add('hidden');
    }

    async function resolveConflictReload() {
      conflictPaused = false;
      conflictFilename = null;
      dismissConflictBanner();
      dirtyFiles = {};
      await switchProject(currentProjectId, { silent: false, forceReload: true });
      showToast("Reloaded Latest from Disk!", currentProjectId, false);
    }

    async function resolveConflictOverwrite() {
      conflictPaused = false;
      conflictFilename = null;
      dismissConflictBanner();
      await triggerCompile(false, true);
    }

    async function checkDiskSync() {
      if (!backendOnline || !currentProjectId || currentView !== 'studio' || isCompiling || syncCheckInFlight) return;
      const reqProjId = currentProjectId;
      syncCheckInFlight = true;
      try {
        const res = await fetch(`${API_BASE}/api/projects/${encodeURIComponent(reqProjId)}/status`, { cache: 'no-store' });
        if (!res.ok || currentProjectId !== reqProjId) return;
        const st = await res.json();
        if (currentProjectId !== reqProjId) return;
        const remoteHashes = st.file_hashes || {};
        const remotePdfHash = st.pdf_hash || '';

        const filesChanged = [];
        for (const fname of Object.keys(remoteHashes)) {
          if (diskHashes[fname] !== undefined && remoteHashes[fname] !== diskHashes[fname]) {
            filesChanged.push(fname);
          }
        }
        const remoteFiles = st.files || [];
        const fileListChanged = JSON.stringify(remoteFiles) !== JSON.stringify(projectFiles || []);
        const pdfChanged = !!remotePdfHash && remotePdfHash !== currentPdfHash;

        if (filesChanged.length === 0 && !pdfChanged && !fileListChanged) return;

        // Check whether any externally modified file has unsaved local edits
        const activeConflict = filesChanged.find((f) => !!dirtyFiles[f]);
        if (activeConflict) {
          showConflictBanner(activeConflict, `${activeConflict} changed externally on disk while you have unsaved edits. Auto-save paused.`);
          return;
        }

        // Safe to auto-reload cleanly from disk without losing user edits!
        const projRes = await fetch(`${API_BASE}/api/projects/${encodeURIComponent(reqProjId)}`, { cache: 'no-store' });
        if (!projRes.ok || currentProjectId !== reqProjId) return;
        const data = await projRes.json();
        if (currentProjectId !== reqProjId) return;

        const textarea = document.getElementById('latexCode');
        const prevScroll = textarea ? textarea.scrollTop : 0;

        projectFiles = data.files || projectFiles;
        const incomingContents = data.file_contents || {};
        const incomingHashes = data.file_hashes || {};

        for (const fname of projectFiles) {
          if (!dirtyFiles[fname]) {
            fileContents[fname] = incomingContents[fname] !== undefined ? incomingContents[fname] : (fileContents[fname] || '');
            diskHashes[fname] = incomingHashes[fname] || '';
          }
        }
        if (!projectFiles.includes(activeFile)) {
          activeFile = projectFiles.includes('main.tex') ? 'main.tex' : (projectFiles[0] || 'main.tex');
          document.getElementById('currentFileNameBadge').innerText = activeFile;
        }
        if (textarea && !dirtyFiles[activeFile]) {
          textarea.value = fileContents[activeFile] || '';
          textarea.scrollTop = prevScroll;
          updateLineNumbers();
          syncScroll();
        }
        renderEditorTabs();

        if (data.pdf_base64 && data.pdf_hash !== currentPdfHash) {
          currentPdfBase64 = data.pdf_base64;
          currentPdfHash = data.pdf_hash || '';
          await renderPdfFromBase64(currentPdfBase64, true);
        }

        const footer = document.getElementById('syncFooterStatus');
        if (footer) {
          footer.className = "text-emerald-400 flex items-center gap-1 font-sans whitespace-nowrap truncate";
          footer.innerText = "Synced from Disk";
        }
        if (filesChanged.length > 0) {
          showToast("Synced Latest Disk Changes", filesChanged.join(', '), false);
        }
      } catch (e) {
        // Ignore transient poll errors; heartbeat handles reconnect
      } finally {
        syncCheckInFlight = false;
      }
    }

    async function init() {
      // 1. Initialise editor, tabs & embedded PDF immediately
      renderEditorTabs();
      document.getElementById('latexCode').value = fileContents[activeFile] || '';
      document.getElementById('currentFileNameBadge').innerText = activeFile;
      updateLineNumbers();
      initPdfWorker();
      renderProjectsDashboard(projectsList);
      updateStudioProjectHeader();

      if (currentPdfBase64) {
        renderPdfFromBase64(currentPdfBase64, false);
      }

      // 2. Resolve live backend API URL & start self-healing heartbeat + disk-sync loop
      const resolvedUrl = await resolveApiBase();
      startHeartbeatLoop();

      // 3. Inspect URL query params
      const urlParams = new URLSearchParams(window.location.search);
      const urlProject = urlParams.get('project');
      const urlView = urlParams.get('view');

      // 4. Fetch live projects list if backend is reachable
      if (resolvedUrl) {
        await fetchProjectsList();
      }

      // 5. Determine initial view & always sync stale embedded buffers against disk when online
      if (urlView === 'projects' || urlView === 'dashboard') {
        showProjectsDashboard();
      } else if (urlProject) {
        if (resolvedUrl) {
          await switchProject(urlProject, { forceReload: true });
        }
        switchToStudioView(currentProjectId);
      } else {
        let targetProj = currentProjectId;
        if (projectsList.length > 0 && (!targetProj || targetProj === 'default_project' || !projectsList.some(p => p.id.toLowerCase() === String(targetProj).toLowerCase()))) {
          targetProj = projectsList[0].id;
        }
        if (resolvedUrl && targetProj) {
          if (targetProj !== currentProjectId || !currentPdfBase64) {
            await switchProject(targetProj, { forceReload: true });
          } else {
            // Check immediately whether disk is newer than embedded HTML snapshot!
            await checkDiskSync();
          }
        } else {
          currentProjectId = targetProj;
          updateStudioProjectHeader();
        }
        switchToStudioView(currentProjectId);
      }

      // Sync immediately whenever user returns to this tab/sidecar panel
      window.addEventListener('focus', () => checkDiskSync());
      document.addEventListener('visibilitychange', () => {
        if (!document.hidden) checkDiskSync();
      });

      document.addEventListener('click', (e) => {
        const menu = document.getElementById('projectSwitcherMenu');
        if (menu && !menu.classList.contains('hidden')) {
          if (!menu.parentElement.contains(e.target)) menu.classList.add('hidden');
        }
      });

      document.addEventListener('keydown', (e) => {
        if ((e.ctrlKey || e.metaKey) && (e.key === 'Enter' || e.key === 's')) {
          e.preventDefault();
          if (currentView === 'studio') triggerCompile(false);
        }
        if (e.key === 'Escape') {
          closeRenameModal();
          closeDeleteModal();
          closeNewProjectModal();
          dismissErrorDrawer();
          const menu = document.getElementById('projectSwitcherMenu');
          if (menu) menu.classList.add('hidden');
        }
      });

      document.getElementById('latexCode').addEventListener('input', () => {
        fileContents[activeFile] = document.getElementById('latexCode').value;
        dirtyFiles[activeFile] = true;
        clearEditorHighlight();
        updateDirtyUI();
        updateLineNumbers();
        if (!conflictPaused) scheduleAutoCompile();
      });

      const pagesViewportEl = document.getElementById('pagesViewport');
      pagesViewportEl.addEventListener('wheel', (e) => {
        if (e.ctrlKey) {
          e.preventDefault();
          stepZoom(e.deltaY < 0 ? 5 : -5);
        }
      }, { passive: false });
      pagesViewportEl.addEventListener('dblclick', handlePdfDoubleClick);

      window.addEventListener('beforeunload', () => {
        try { navigator.sendBeacon(`${API_BASE}/api/client-disconnect`); } catch (e) {}
      });
      window.addEventListener('pagehide', () => {
        try { navigator.sendBeacon(`${API_BASE}/api/client-disconnect`); } catch (e) {}
      });
    }

    function scheduleAutoCompile() {
      if (!autoCompileEnabled || conflictPaused) return;
      if (autoCompileTimer) clearTimeout(autoCompileTimer);

      const statusText = document.getElementById('statusText');
      if (!isCompiling && statusText) statusText.innerText = "Typing...";

      autoCompileTimer = setTimeout(() => {
        if (!conflictPaused) triggerCompile(true);
      }, 1000);
    }

    function toggleAutoCompile() {
      autoCompileEnabled = !autoCompileEnabled;
      const btn = document.getElementById('autoCompileToggleBtn');
      const dot = document.getElementById('autoCompileDot');
      const label = document.getElementById('autoCompileLabel');

      if (autoCompileEnabled) {
        btn.className = "flex items-center space-x-1 text-[11px] bg-[#24273a] hover:bg-[#313244] text-emerald-400 px-2 py-1 rounded-lg border border-emerald-500/30 transition font-medium cursor-pointer active:scale-95 whitespace-nowrap shrink-0";
        dot.className = "w-1.5 h-1.5 rounded-full bg-emerald-400 animate-pulse";
        label.innerText = "Live: ON";
        if (dirtyFiles[activeFile] && !conflictPaused) scheduleAutoCompile();
      } else {
        btn.className = "flex items-center space-x-1 text-[11px] bg-[#1f202e] hover:bg-[#28293d] text-gray-400 px-2 py-1 rounded-lg border border-gray-700 transition font-medium cursor-pointer active:scale-95 whitespace-nowrap shrink-0";
        dot.className = "w-1.5 h-1.5 rounded-full bg-gray-500";
        label.innerText = "Live: OFF";
      }
    }

    function startHeartbeatLoop() {
      setInterval(async () => {
        try {
          const res = await fetch(`${API_BASE}/api/heartbeat`, { method: 'POST' });
          if (res.ok) {
            if (!backendOnline) {
              setBackendConnectionState(true);
              await fetchProjectsList();
            }
            await checkDiskSync();
            return;
          }
        } catch (e) {}
        const reconnected = await resolveApiBase();
        if (reconnected) {
          await fetchProjectsList();
          await checkDiskSync();
        }
      }, 3000);
    }

    async function fetchProjectsList() {
      try {
        const res = await fetch(`${API_BASE}/api/projects`, { cache: 'no-store' });
        if (res.ok) {
          const data = await res.json();
          if (data.projects) projectsList = data.projects;
          setBackendConnectionState(true);
        }
      } catch (err) {
        console.warn("Could not fetch projects list from API:", err);
      }
      renderProjectsDashboard(projectsList);
      updateStudioProjectHeader();
    }

    function showProjectsDashboard() {
      currentView = 'dashboard';
      document.getElementById('studioView').classList.add('hidden');
      document.getElementById('projectsDashboardView').classList.remove('hidden');
      document.getElementById('projectsDashboardView').classList.add('flex');
      const menu = document.getElementById('projectSwitcherMenu');
      if (menu) menu.classList.add('hidden');

      try {
        const url = new URL(window.location);
        url.searchParams.delete('project');
        url.searchParams.set('view', 'projects');
        window.history.replaceState({}, '', url);
      } catch (e) {}

      fetchProjectsList();
      const returnBtn = document.getElementById('dashReturnToEditorBtn');
      if (currentProjectId) returnBtn.classList.remove('hidden');
      else returnBtn.classList.add('hidden');
    }

    function returnToEditor() {
      if (currentProjectId) switchToStudioView(currentProjectId);
    }

    async function switchToStudioView(projId) {
      currentView = 'studio';
      document.getElementById('projectsDashboardView').classList.add('hidden');
      document.getElementById('projectsDashboardView').classList.remove('flex');
      document.getElementById('studioView').classList.remove('hidden');

      if (projId && projId.toLowerCase() !== String(currentProjectId).toLowerCase()) {
        await switchProject(projId, { forceReload: true });
      } else {
        updateStudioProjectHeader();
        try {
          const url = new URL(window.location);
          url.searchParams.delete('view');
          url.searchParams.set('project', currentProjectId);
          window.history.replaceState({}, '', url);
        } catch (e) {}
      }
    }

    function updateStudioProjectHeader() {
      const p = projectsList.find(x => x.id.toLowerCase() === String(currentProjectId).toLowerCase());
      const titleElem = document.getElementById('studioProjectTitle');
      if (p) {
        currentProjectId = p.id;
        titleElem.innerText = p.name;
        titleElem.title = `${p.name} (${p.id})`;
      } else {
        titleElem.innerText = String(currentProjectId || '').replace(/_/g, ' ').replace(/\\b\\w/g, l => l.toUpperCase());
      }
      renderProjectSwitcherList();
    }

    function toggleProjectSwitcher(e) {
      if (e) e.stopPropagation();
      const menu = document.getElementById('projectSwitcherMenu');
      if (!menu) return;
      renderProjectSwitcherList();
      menu.classList.toggle('hidden');
    }

    function renderProjectSwitcherList() {
      const container = document.getElementById('projectSwitcherList');
      if (!container) return;
      if (!projectsList || projectsList.length === 0) {
        container.innerHTML = '<div class="px-3 py-3 text-[11px] text-gray-500 text-center">No projects discovered yet.</div>';
        return;
      }
      container.innerHTML = projectsList.map(p => {
        const active = p.id.toLowerCase() === String(currentProjectId).toLowerCase();
        return `
          <button data-proj-id="${escapeHtml(p.id)}" onclick="selectFromSwitcher(this.dataset.projId)" class="w-full text-left px-3 py-2 hover:bg-[#24273a] transition flex items-center justify-between gap-2 cursor-pointer ${active ? 'bg-blue-600/15 border-l-2 border-blue-500' : ''}">
            <div class="min-w-0">
              <div class="text-xs font-medium ${active ? 'text-blue-300' : 'text-gray-200'} truncate">${escapeHtml(p.name)}</div>
              <div class="text-[10px] font-mono text-gray-500 truncate">${p.workspace ? escapeHtml(p.workspace) + ' / ' : ''}${escapeHtml(p.id)}</div>
            </div>
            <span class="text-[10px] font-mono px-1.5 py-0.5 rounded bg-[#11111b] text-gray-400 border border-[#28283d] shrink-0">${p.page_count || 0}p</span>
          </button>
        `;
      }).join('');
    }

    async function selectFromSwitcher(projId) {
      const menu = document.getElementById('projectSwitcherMenu');
      if (menu) menu.classList.add('hidden');
      await switchToStudioView(projId);
    }

    function renderProjectsDashboard(list) {
      const tbody = document.getElementById('projectsTableBody');
      const emptyState = document.getElementById('projectsEmptyState');
      const countBadge = document.getElementById('dashProjectCountBadge');

      countBadge.innerText = list.length;

      if (!list || list.length === 0) {
        tbody.innerHTML = '';
        emptyState.classList.remove('hidden');
        return;
      }

      emptyState.classList.add('hidden');
      tbody.innerHTML = list.map(p => `
        <tr class="hover:bg-[#1e1e2e]/70 transition group">
          <td class="py-3 px-4">
            <div class="flex items-center space-x-2.5">
              <div class="w-7 h-7 rounded-lg bg-blue-500/10 text-blue-400 border border-blue-500/20 flex items-center justify-center shrink-0">
                <svg class="w-3.5 h-3.5" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M3 7v10a2 2 0 002 2h14a2 2 0 002-2V9a2 2 0 00-2-2h-6l-2-2H5a2 2 0 00-2 2z"/></svg>
              </div>
              <div class="min-w-0">
                <button data-proj-id="${escapeHtml(p.id)}" onclick="switchToStudioView(this.dataset.projId)" class="text-left font-semibold text-white text-xs hover:text-blue-400 transition cursor-pointer group-hover:underline block truncate max-w-[280px]">
                  ${escapeHtml(p.name)}
                </button>
                <div class="text-[10px] text-gray-500 font-mono truncate max-w-[280px]">${p.workspace ? escapeHtml(p.workspace) + ' / ' : ''}${escapeHtml(p.id)}</div>
              </div>
            </div>
          </td>
          <td class="py-3 px-3">
            <span class="px-2 py-0.5 rounded text-[10px] font-mono font-medium bg-[#24273a] text-gray-300 border border-[#363a4f]">
              ${escapeHtml(p.doc_class || 'article')}
            </span>
          </td>
          <td class="py-3 px-3">
            ${p.has_pdf
              ? `<span class="px-2 py-0.5 rounded text-[10px] font-mono font-medium text-emerald-400 bg-emerald-500/10 border border-emerald-500/20 whitespace-nowrap">&#10003; ${p.page_count} ${p.page_count === 1 ? 'page' : 'pages'}</span>`
              : `<span class="px-2 py-0.5 rounded text-[10px] font-mono font-medium text-amber-400 bg-amber-500/10 border border-amber-500/20 whitespace-nowrap">Not compiled</span>`
            }
          </td>
          <td class="py-3 px-3 text-gray-400 text-[11px] whitespace-nowrap">
            ${escapeHtml(p.updated_at_str || 'Recently')}
          </td>
          <td class="py-3 px-4 text-right whitespace-nowrap">
            <div class="flex items-center justify-end space-x-1">
              <button data-proj-id="${escapeHtml(p.id)}" onclick="switchToStudioView(this.dataset.projId)" class="px-2 py-1 text-[11px] font-semibold bg-blue-600/20 hover:bg-blue-600 text-blue-300 hover:text-white rounded-md transition cursor-pointer active:scale-95" title="Open in Studio Editor">Open</button>
              <button data-proj-id="${escapeHtml(p.id)}" data-proj-name="${escapeHtml(p.name)}" onclick="openRenameModal(this.dataset.projId, this.dataset.projName)" class="p-1.5 hover:bg-[#28283d] text-gray-400 hover:text-white rounded-md transition cursor-pointer" title="Rename project">
                <svg class="w-3.5 h-3.5" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M15.232 5.232l3.536 3.536m-2.036-5.036a2.5 2.5 0 113.536 3.536L6.5 21.036H3v-3.572L16.732 3.732z"/></svg>
              </button>
              <button data-proj-id="${escapeHtml(p.id)}" onclick="duplicateProject(this.dataset.projId)" class="p-1.5 hover:bg-[#28283d] text-gray-400 hover:text-blue-400 rounded-md transition cursor-pointer" title="Duplicate project">
                <svg class="w-3.5 h-3.5" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M8 16H6a2 2 0 01-2-2V6a2 2 0 012-2h8a2 2 0 012 2v2m-6 12h8a2 2 0 002-2v-8a2 2 0 00-2-2h-8a2 2 0 00-2 2v8a2 2 0 002 2z"/></svg>
              </button>
              <button data-proj-id="${escapeHtml(p.id)}" onclick="exportDownloadsForProj(this.dataset.projId, 'pdf')" class="p-1.5 hover:bg-emerald-500/20 text-gray-400 hover:text-emerald-400 rounded-md transition cursor-pointer" title="Download PDF">
                <svg class="w-3.5 h-3.5" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M12 10v6m0 0l-3-3m3 3l3-3m2 8H7a2 2 0 01-2-2V5a2 2 0 012-2h5.586a1 1 0 01.707.293l5.414 5.414a1 1 0 01.293.707V19a2 2 0 01-2 2z"/></svg>
              </button>
              <button data-proj-id="${escapeHtml(p.id)}" onclick="exportDownloadsForProj(this.dataset.projId, 'zip')" class="p-1.5 hover:bg-purple-500/20 text-gray-400 hover:text-purple-400 rounded-md transition cursor-pointer" title="Download Overleaf ZIP">
                <svg class="w-3.5 h-3.5" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M5 8h14M5 8a2 2 0 110-4h14a2 2 0 110 4M5 8v10a2 2 0 002 2h10a2 2 0 002-2V8m-9 4h4"/></svg>
              </button>
              <button data-proj-id="${escapeHtml(p.id)}" data-proj-name="${escapeHtml(p.name)}" onclick="openDeleteModal(this.dataset.projId, this.dataset.projName)" class="p-1.5 hover:bg-red-500/20 text-gray-400 hover:text-red-400 rounded-md transition cursor-pointer" title="Delete project">
                <svg class="w-3.5 h-3.5" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M19 7l-.867 12.142A2 2 0 0116.138 21H7.862a2 2 0 01-1.995-1.858L5 7m5 4v6m4-6v6m1-10V4a1 1 0 00-1-1h-4a1 1 0 00-1 1v3M4 7h16"/></svg>
              </button>
            </div>
          </td>
        </tr>
      `).join('');
    }

    function onSearchProjects(query) {
      const q = query.toLowerCase().trim();
      if (!q) { renderProjectsDashboard(projectsList); return; }
      const filtered = projectsList.filter(p =>
        String(p.name || '').toLowerCase().includes(q) ||
        String(p.id || '').toLowerCase().includes(q) ||
        String(p.workspace || '').toLowerCase().includes(q) ||
        String(p.doc_class || '').toLowerCase().includes(q)
      );
      renderProjectsDashboard(filtered);
    }

    async function refreshProjectsDashboard() {
      await fetchProjectsList();
    }

    function triggerRenameFromHeader() {
      const p = projectsList.find(x => x.id.toLowerCase() === String(currentProjectId).toLowerCase());
      openRenameModal(currentProjectId, p ? p.name : currentProjectId);
    }

    function openRenameModal(projId, currentName) {
      document.getElementById('renameTargetProjectId').value = projId;
      document.getElementById('renameProjectInput').value = currentName || projId;
      document.getElementById('renameModal').classList.remove('hidden');
      document.getElementById('renameModal').classList.add('flex');
      setTimeout(() => document.getElementById('renameProjectInput').focus(), 50);
    }

    function closeRenameModal() {
      document.getElementById('renameModal').classList.add('hidden');
      document.getElementById('renameModal').classList.remove('flex');
    }

    async function submitRenameProject() {
      const projId = document.getElementById('renameTargetProjectId').value;
      const newName = document.getElementById('renameProjectInput').value.trim();
      if (!newName) return showErrorDrawer("Please enter a valid project name.");

      const btn = document.getElementById('submitRenameBtn');
      btn.disabled = true;
      btn.innerText = "Saving...";
      try {
        const res = await fetch(`${API_BASE}/api/projects/${encodeURIComponent(projId)}/rename`, {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ new_name: newName })
        });
        const data = await res.json();
        if (res.ok && data.success) {
          if (currentProjectId === projId) currentProjectId = data.id;
          await fetchProjectsList();
          closeRenameModal();
          showToast("Project Renamed Successfully!", newName, false);
        } else {
          showErrorDrawer("Rename failed: " + (data.detail || "Unknown error"));
        }
      } catch (err) {
        showErrorDrawer("Server error during rename: " + err.message);
      } finally {
        btn.disabled = false;
        btn.innerText = "Save Changes";
      }
    }

    function openDeleteModal(projId, name) {
      document.getElementById('deleteTargetProjectId').value = projId;
      document.getElementById('deleteProjectNameDisplay').innerText = `"${name || projId}"`;
      document.getElementById('deleteModal').classList.remove('hidden');
      document.getElementById('deleteModal').classList.add('flex');
    }

    function closeDeleteModal() {
      document.getElementById('deleteModal').classList.add('hidden');
      document.getElementById('deleteModal').classList.remove('flex');
    }

    async function submitDeleteProject() {
      const projId = document.getElementById('deleteTargetProjectId').value;
      const btn = document.getElementById('submitDeleteBtn');
      btn.disabled = true;
      btn.innerText = "Deleting...";
      try {
        const res = await fetch(`${API_BASE}/api/projects/${encodeURIComponent(projId)}/delete`, { method: 'POST' });
        const data = await res.json();
        if (res.ok && data.success) {
          closeDeleteModal();
          await fetchProjectsList();
          showToast("Project Deleted", projId, false);
          if (currentProjectId === projId) {
            if (projectsList.length > 0) {
              await switchProject(projectsList[0].id, { forceReload: true });
              switchToStudioView(projectsList[0].id);
            } else {
              showProjectsDashboard();
            }
          }
        } else {
          showErrorDrawer("Failed to delete project: " + (data.detail || "Unknown error"));
        }
      } catch (err) {
        showErrorDrawer("Server error during delete: " + err.message);
      } finally {
        btn.disabled = false;
        btn.innerText = "Delete Permanently";
      }
    }

    async function duplicateProject(projId) {
      try {
        const res = await fetch(`${API_BASE}/api/projects/${encodeURIComponent(projId)}/duplicate`, { method: 'POST' });
        const data = await res.json();
        if (res.ok && data.success) {
          await fetchProjectsList();
          showToast("Project Cloned Successfully!", data.name, false);
        } else {
          showErrorDrawer("Failed to duplicate project: " + (data.detail || "Unknown error"));
        }
      } catch (err) {
        showErrorDrawer("Server error duplicating project: " + err.message);
      }
    }

    /* PDF.JS RENDERING & SELECTABLE TEXT ENGINE */
    async function renderPdfFromBase64(b64Data, preserveScroll = false) {
      const loadGen = ++pdfLoadGeneration;
      const viewport = document.getElementById('pagesViewport');
      const prevScrollTop = (preserveScroll && viewport) ? viewport.scrollTop : 0;

      if (!b64Data) {
        if (currentPdfDoc) {
          try { await currentPdfDoc.destroy(); } catch (e) {}
          currentPdfDoc = null;
        }
        viewport.innerHTML = '<div class="text-gray-400 text-xs py-14">No compiled PDF found. Click Recompile.</div>';
        return;
      }

      if (typeof pdfjsLib === 'undefined') {
        viewport.innerHTML = '<div class="text-amber-400 text-xs py-14">PDF engine initializing, please wait...</div>';
        setTimeout(() => {
          if (loadGen === pdfLoadGeneration) renderPdfFromBase64(b64Data, preserveScroll);
        }, 150);
        return;
      }

      try {
        initPdfWorker();
        const binaryString = atob(b64Data);
        const bytes = new Uint8Array(binaryString.length);
        for (let i = 0; i < binaryString.length; i++) {
          bytes[i] = binaryString.charCodeAt(i);
        }

        const loadingTask = pdfjsLib.getDocument({
          data: bytes,
          cMapUrl: 'https://cdnjs.cloudflare.com/ajax/libs/pdf.js/3.11.174/cmaps/',
          cMapPacked: true
        });
        const newDoc = await loadingTask.promise;
        if (loadGen !== pdfLoadGeneration) {
          try { newDoc.destroy(); } catch (e) {}
          return;
        }
        const oldDoc = currentPdfDoc;
        currentPdfDoc = newDoc;
        if (oldDoc && oldDoc !== currentPdfDoc) {
          try { oldDoc.destroy(); } catch (e) {}
        }

        try {
          const p1 = await currentPdfDoc.getPage(1);
          firstPageUnscaledWidth = p1.getViewport({ scale: 1 }).width || 595;
        } catch (e) {
          firstPageUnscaledWidth = 595;
        }
        if (loadGen !== pdfLoadGeneration) return;

        document.getElementById('pageCountBadge').innerText = `Page 1 of ${currentPdfDoc.numPages}`;
        await renderAllPages();
        if (preserveScroll && viewport && loadGen === pdfLoadGeneration) {
          viewport.scrollTop = prevScrollTop;
        }
      } catch (err) {
        if (loadGen !== pdfLoadGeneration) return;
        console.error("PDF.js render error:", err);
        viewport.innerHTML = `<div class="text-red-400 text-xs py-14">Error loading PDF preview: ${escapeHtml(err.message)}</div>`;
      }
    }

    async function renderSinglePage(pageNum, targetWidth, gen) {
      if (!currentPdfDoc || gen !== pageRenderGeneration) return;
      const container = document.getElementById(`page-container-${pageNum}`);
      if (!container) return;
      if (container.dataset.renderedZoom === String(currentZoom) && container.dataset.renderedGen === String(gen)) return;
      if (container.dataset.rendering === '1') {
        container._pendingRender = { targetWidth, gen };
        return;
      }

      container.dataset.rendering = '1';
      container._pendingRender = null;
      try {
        const page = await currentPdfDoc.getPage(pageNum);
        if (gen !== pageRenderGeneration) return;

        const wrapper = container.querySelector('.page-wrapper');
        const canvas = container.querySelector('.pdf-canvas');
        const textLayerDiv = container.querySelector('.textLayer');

        const unscaledViewport = page.getViewport({ scale: 1 });
        const scale = targetWidth / unscaledViewport.width;
        const dpr = window.devicePixelRatio || 1.5;

        const displayWidth = targetWidth;
        const displayHeight = Math.round(unscaledViewport.height * scale);

        wrapper.style.width = displayWidth + 'px';
        wrapper.style.height = displayHeight + 'px';

        canvas.width = Math.round(displayWidth * dpr);
        canvas.height = Math.round(displayHeight * dpr);
        canvas.style.width = displayWidth + 'px';
        canvas.style.height = displayHeight + 'px';

        const ctx = canvas.getContext('2d');
        ctx.setTransform(1, 0, 0, 1, 0, 0);

        await page.render({
          canvasContext: ctx,
          viewport: page.getViewport({ scale: scale * dpr })
        }).promise;

        if (gen !== pageRenderGeneration) return;

        const textViewport = page.getViewport({ scale: scale });
        textLayerDiv.innerHTML = '';
        textLayerDiv.style.width = displayWidth + 'px';
        textLayerDiv.style.height = displayHeight + 'px';
        textLayerDiv.style.setProperty('--scale-factor', textViewport.scale);

        const textContent = await page.getTextContent();
        if (gen !== pageRenderGeneration) return;

        await pdfjsLib.renderTextLayer({
          textContentSource: textContent,
          container: textLayerDiv,
          viewport: textViewport
        }).promise;

        container.dataset.renderedZoom = String(currentZoom);
        container.dataset.renderedGen = String(gen);
      } catch (renderErr) {
        console.warn("Render page warning:", renderErr);
      } finally {
        container.dataset.rendering = '0';
        const queued = container._pendingRender;
        container._pendingRender = null;
        if (queued && queued.gen === pageRenderGeneration) {
          renderSinglePage(pageNum, queued.targetWidth, queued.gen);
        }
      }
    }

    async function renderAllPages() {
      if (!currentPdfDoc) return;
      pageRenderGeneration += 1;
      const gen = pageRenderGeneration;
      if (pageObserver) {
        pageObserver.disconnect();
        pageObserver = null;
      }

      const viewport = document.getElementById('pagesViewport');
      const numPages = currentPdfDoc.numPages;
      const targetWidth = Math.round(firstPageUnscaledWidth * (currentZoom / 100));

      let estHeight = Math.round(targetWidth * 1.414);
      try {
        const firstPage = await currentPdfDoc.getPage(1);
        const vp1 = firstPage.getViewport({ scale: 1 });
        estHeight = Math.round((targetWidth / vp1.width) * vp1.height);
      } catch (e) {}

      if (gen !== pageRenderGeneration) return;

      let existingContainers = viewport.querySelectorAll('.pdf-page-container');
      if (existingContainers.length !== numPages) {
        const frag = document.createDocumentFragment();
        for (let i = 1; i <= numPages; i++) {
          const pageDiv = document.createElement('div');
          pageDiv.className = 'pdf-page-container flex flex-col items-center mb-6';
          pageDiv.id = `page-container-${i}`;
          pageDiv.dataset.pageNum = String(i);
          pageDiv.innerHTML = `
            <div class="page-wrapper relative a4-sheet-shadow rounded-xs bg-white overflow-hidden select-text" style="width: ${targetWidth}px; height: ${estHeight}px;">
              <canvas class="pdf-canvas block w-full"></canvas>
              <div class="textLayer select-text"></div>
            </div>
            <div class="text-[10px] text-gray-400 mt-2 font-mono select-none">Page ${i} of ${numPages}</div>
          `;
          frag.appendChild(pageDiv);
        }
        viewport.innerHTML = '';
        viewport.appendChild(frag);
        existingContainers = viewport.querySelectorAll('.pdf-page-container');
      } else {
        existingContainers.forEach((c) => {
          const wrapper = c.querySelector('.page-wrapper');
          if (wrapper) {
            wrapper.style.width = targetWidth + 'px';
            wrapper.style.height = estHeight + 'px';
          }
          c.dataset.renderedGen = '0';
        });
      }

      const eagerCount = Math.min(numPages, 3);
      for (let p = 1; p <= eagerCount; p++) {
        renderSinglePage(p, targetWidth, gen);
      }

      if ('IntersectionObserver' in window) {
        pageObserver = new IntersectionObserver((entries) => {
          for (const entry of entries) {
            if (entry.isIntersecting) {
              const pNum = parseInt(entry.target.dataset.pageNum || '0', 10);
              if (pNum > 0) {
                renderSinglePage(pNum, targetWidth, gen);
                document.getElementById('pageCountBadge').innerText = `Page ${pNum} of ${numPages}`;
              }
            }
          }
        }, { root: viewport, rootMargin: '900px 0px' });

        existingContainers.forEach((c) => pageObserver.observe(c));
      } else {
        for (let p = eagerCount + 1; p <= numPages; p++) {
          await renderSinglePage(p, targetWidth, gen);
        }
      }
    }

    function setExactZoom(newPercent) {
      currentZoom = Math.max(20, Math.min(300, Math.round(newPercent)));
      document.getElementById('zoomInput').value = currentZoom;
      renderAllPages();
    }

    function stepZoom(delta) {
      setExactZoom(currentZoom + delta);
    }

    function onZoomInputDebounced(val) {
      if (zoomDebounceTimer) clearTimeout(zoomDebounceTimer);
      zoomDebounceTimer = setTimeout(() => {
        const num = parseInt(val, 10);
        if (!isNaN(num) && num >= 20 && num <= 300) setExactZoom(num);
      }, 300);
    }

    function onZoomInputCommit(val) {
      if (zoomDebounceTimer) clearTimeout(zoomDebounceTimer);
      const num = parseInt(val, 10);
      if (!isNaN(num)) setExactZoom(num);
      else document.getElementById('zoomInput').value = currentZoom;
    }

    function fitWidth() {
      const viewport = document.getElementById('pagesViewport');
      const availWidth = viewport.clientWidth - 40;
      if (availWidth > 180) {
        const percent = Math.round((availWidth / (firstPageUnscaledWidth || 595)) * 100);
        setExactZoom(percent);
      }
    }

    function switchTab(fileName) {
      activeFile = fileName;
      document.getElementById('currentFileNameBadge').innerText = fileName;
      document.getElementById('latexCode').value = fileContents[fileName] || '';
      clearEditorHighlight();
      updateDirtyUI();
      updateLineNumbers();
      syncScroll();
    }

    function updateLineNumbers() {
      const code = document.getElementById('latexCode').value;
      const lineCount = code ? code.split('\\n').length : 1;
      const nums = new Array(lineCount);
      for (let i = 0; i < lineCount; i++) nums[i] = i + 1;
      document.getElementById('lineNumbers').textContent = nums.join('\\n');
      document.getElementById('lineCount').innerText = `Lines: ${lineCount}`;
    }

    function syncScroll() {
      const textarea = document.getElementById('latexCode');
      document.getElementById('lineNumbers').scrollTop = textarea.scrollTop;
      const hl = document.getElementById('editorHighlightLayer');
      if (hl) {
        hl.scrollTop = textarea.scrollTop;
        hl.scrollLeft = textarea.scrollLeft;
      }
    }

    /* OVERLEAF-STYLE INVERSE SEARCH: PDF double-click -> Source file, line & word highlight */
    const LINE_HEIGHT_PX = 19;
    const EDITOR_PAD_PX = 12;

    function normalizePdfText(str) {
      return String(str || '')
        .replace(/ﬁ/g, 'fi').replace(/ﬂ/g, 'fl').replace(/ﬀ/g, 'ff')
        .replace(/ﬃ/g, 'ffi').replace(/ﬄ/g, 'ffl')
        .replace(/[\\u2018\\u2019]/g, "'").replace(/[\\u201c\\u201d]/g, '"')
        .replace(/[\\u2013\\u2014]/g, '-')
        .replace(/\\u00a0/g, ' ')
        .trim();
    }

    function cleanClickedWord(raw) {
      return normalizePdfText(raw)
        .replace(/^[^\\p{L}\\p{N}_]+|[^\\p{L}\\p{N}_]+$/gu, '')
        .trim();
    }

    function escapeRegex(s) {
      return s.replace(/[.*+?^${}()|[\\]\\\\]/g, '\\\\$&');
    }

    function buildLatexWordRegex(word, caseSensitive = false) {
      if (!word) return null;
      // Tolerate optional \\allowbreak around hyphens (e.g. BanglaSentEmo\\allowbreak-55K)
      const parts = word.split('-').map(escapeRegex);
      const pattern = parts.join('(?:\\\\\\\\allowbreak\\\\s*-\\\\s*|-\\\\s*\\\\\\\\allowbreak\\\\s*|-+)');
      return new RegExp(pattern, caseSensitive ? 'g' : 'gi');
    }

    function findWordInLine(lineText, word) {
      if (!word || !lineText) return null;
      for (const cs of [true, false]) {
        const re = buildLatexWordRegex(word, cs);
        if (!re) continue;
        let m;
        let firstHit = null;
        while ((m = re.exec(lineText)) !== null) {
          if (!firstHit) firstHit = { start: m.index, end: m.index + m[0].length };
          const prev = m.index > 0 ? lineText[m.index - 1] : '';
          const next = (m.index + m[0].length < lineText.length) ? lineText[m.index + m[0].length] : '';
          const leftOk = !/[\\p{L}\\p{N}]/u.test(prev);
          const rightOk = !/[\\p{L}\\p{N}]/u.test(next);
          if (leftOk && rightOk) return { start: m.index, end: m.index + m[0].length };
        }
        if (firstHit) return firstHit;
      }
      return null;
    }

    function getContextTokens(contextText, clickedWord) {
      const cw = (clickedWord || '').toLowerCase();
      const raw = normalizePdfText(contextText).toLowerCase();
      const tokens = raw.match(/[\\p{L}\\p{N}]{3,}/gu) || [];
      const seen = new Set();
      const out = [];
      for (const t of tokens) {
        if (t === cw || seen.has(t)) continue;
        seen.add(t);
        out.push(t);
        if (out.length >= 16) break;
      }
      return out;
    }

    function scoreContextAroundLine(lines, lineIdx, ctxTokens) {
      if (!ctxTokens.length) return 0;
      const sameLine = (lines[lineIdx] || '').toLowerCase();
      const nearLines = [
        lineIdx > 0 ? lines[lineIdx - 1] : '',
        lineIdx + 1 < lines.length ? lines[lineIdx + 1] : ''
      ].join(' ').toLowerCase();
      let score = 0;
      for (const tok of ctxTokens) {
        if (sameLine.includes(tok)) score += 3;
        else if (nearLines.includes(tok)) score += 1;
      }
      return score;
    }

    function isCommentLine(line) {
      return line.trimStart().startsWith('%');
    }

    function findBestSourceMatch(syncHit, clickedWord, contextText) {
      const ctxTokens = getContextTokens(contextText, clickedWord);
      const word = cleanClickedWord(clickedWord);

      // 1. Primary path: True SyncTeX file & line, then pinpoint clicked word nearby
      if (syncHit && syncHit.found && syncHit.file && fileContents[syncHit.file] !== undefined) {
        const lines = (fileContents[syncHit.file] || '').split('\\n');
        const targetIdx = Math.max(0, Math.min(lines.length - 1, (syncHit.line || 1) - 1));
        if (word) {
          for (const radius of [2, 8]) {
            let best = null;
            const lo = Math.max(0, targetIdx - radius);
            const hi = Math.min(lines.length - 1, targetIdx + radius);
            for (let i = lo; i <= hi; i++) {
              const hit = findWordInLine(lines[i], word);
              if (!hit) continue;
              const nonComment = isCommentLine(lines[i]) ? 0 : 1;
              const ctxScore = scoreContextAroundLine(lines, i, ctxTokens);
              const dist = Math.abs(i - targetIdx);
              const rank = nonComment * 1000 + ctxScore * 10 - dist;
              if (!best || rank > best.rank) {
                best = { file: syncHit.file, lineIdx: i, colStart: hit.start, colEnd: hit.end, source: 'SyncTeX', rank };
              }
            }
            if (best) return best;
          }
        }
        return { file: syncHit.file, lineIdx: targetIdx, colStart: -1, colEnd: -1, source: 'SyncTeX' };
      }

      // 2. Fallback path: Context-weighted search across all project files (offline / stale SyncTeX)
      const searchOrder = [];
      if (activeFile && fileContents[activeFile] !== undefined) searchOrder.push(activeFile);
      if (fileContents['main.tex'] !== undefined && !searchOrder.includes('main.tex')) searchOrder.push('main.tex');
      for (const f of projectFiles) {
        if (!searchOrder.includes(f) && fileContents[f] !== undefined) searchOrder.push(f);
      }
      if (!word && ctxTokens.length === 0) return null;

      let bestMatch = null;
      const needle = word || ctxTokens[0];
      for (const fname of searchOrder) {
        const lines = (fileContents[fname] || '').split('\\n');
        const fileBonus = fname === activeFile ? 2 : (fname === 'main.tex' ? 1 : 0);
        for (let i = 0; i < lines.length; i++) {
          const hit = findWordInLine(lines[i], needle);
          if (!hit) continue;
          const nonComment = isCommentLine(lines[i]) ? 0 : 1;
          const ctxScore = scoreContextAroundLine(lines, i, ctxTokens);
          const exactCase = lines[i].slice(hit.start, hit.end) === needle ? 1 : 0;
          const rank = nonComment * 10000 + ctxScore * 50 + exactCase * 5 + fileBonus;
          if (!bestMatch || rank > bestMatch.rank) {
            bestMatch = { file: fname, lineIdx: i, colStart: hit.start, colEnd: hit.end, source: 'Text Match', rank };
          }
        }
      }
      return bestMatch;
    }

    function clearEditorHighlight() {
      if (highlightTimer) {
        clearTimeout(highlightTimer);
        highlightTimer = null;
      }
      const band = document.getElementById('editorHighlightBand');
      const textPre = document.getElementById('editorHighlightText');
      if (band) {
        band.classList.add('hidden');
        band.classList.remove('fading');
      }
      if (textPre) textPre.innerHTML = '';
    }

    function applyEditorHighlight(code, lineIdx, colStart, colEnd) {
      const band = document.getElementById('editorHighlightBand');
      const textPre = document.getElementById('editorHighlightText');
      if (!band || !textPre) return;

      const lines = code.split('\\n');
      const clampedLine = Math.max(0, Math.min(lines.length - 1, lineIdx));
      band.style.top = (EDITOR_PAD_PX + clampedLine * LINE_HEIGHT_PX) + 'px';
      band.style.height = LINE_HEIGHT_PX + 'px';
      band.classList.remove('hidden', 'fading');
      void band.offsetWidth; // restart CSS pulse animation
      band.classList.add('fading');

      if (colStart >= 0 && colEnd > colStart) {
        const htmlLines = new Array(lines.length);
        for (let i = 0; i < lines.length; i++) {
          if (i === clampedLine) {
            const ln = lines[i];
            const a = Math.max(0, Math.min(ln.length, colStart));
            const b = Math.max(a, Math.min(ln.length, colEnd));
            htmlLines[i] = escapeHtml(ln.slice(0, a))
              + `<span class="hl-word fading">${escapeHtml(ln.slice(a, b))}</span>`
              + escapeHtml(ln.slice(b));
          } else {
            htmlLines[i] = escapeHtml(lines[i]);
          }
        }
        textPre.innerHTML = htmlLines.join('\\n');
      } else {
        textPre.textContent = '';
      }

      if (highlightTimer) clearTimeout(highlightTimer);
      highlightTimer = setTimeout(() => {
        clearEditorHighlight();
      }, 3700);
    }

    function jumpToSourceMatch(match) {
      if (!match) return;
      if (match.file !== activeFile) {
        switchTab(match.file);
      }
      const textarea = document.getElementById('latexCode');
      const code = textarea.value;
      const lines = code.split('\\n');
      const targetIdx = Math.max(0, Math.min(lines.length - 1, match.lineIdx));

      let lineStartOffset = 0;
      for (let i = 0; i < targetIdx; i++) lineStartOffset += lines[i].length + 1;
      const targetLineLen = lines[targetIdx].length;
      const selStart = match.colStart >= 0 ? lineStartOffset + Math.min(targetLineLen, match.colStart) : lineStartOffset;
      const selEnd = match.colEnd > match.colStart ? lineStartOffset + Math.min(targetLineLen, match.colEnd) : lineStartOffset + targetLineLen;

      // Scroll vertically so target line sits comfortably near upper third of editor
      const desiredTop = Math.max(0, EDITOR_PAD_PX + targetIdx * LINE_HEIGHT_PX - Math.round(textarea.clientHeight * 0.35));
      textarea.scrollTop = desiredTop;

      // Scroll horizontally only when matched column lies outside current view
      if (match.colStart > 0) {
        const estX = Math.max(0, match.colStart * 7.2 - textarea.clientWidth * 0.35);
        textarea.scrollLeft = match.colStart * 7.2 > textarea.clientWidth * 0.75 ? estX : 0;
      } else {
        textarea.scrollLeft = 0;
      }

      applyEditorHighlight(code, targetIdx, match.colStart, match.colEnd);
      try {
        textarea.focus({ preventScroll: true });
        textarea.setSelectionRange(selStart, selEnd);
      } catch (e) {}
      syncScroll();

      const footer = document.getElementById('syncFooterStatus');
      if (footer) {
        footer.className = "text-amber-300 flex items-center gap-1 font-sans whitespace-nowrap truncate";
        footer.innerText = `Jumped: ${match.file}:${targetIdx + 1} (${match.source})`;
      }
    }

    function extractPdfDoubleClickContext(e) {
      let selectedText = '';
      try {
        const sel = window.getSelection();
        if (sel) selectedText = sel.toString().trim();
      } catch (err) {}

      let span = (e.target && e.target.nodeType === 1) ? e.target.closest('.textLayer span') : null;
      if (!span) {
        // Fallback when clicking slightly between glyphs inside textLayer
        try {
          const range = document.caretRangeFromPoint ? document.caretRangeFromPoint(e.clientX, e.clientY) : null;
          if (range && range.startContainer && range.startContainer.parentElement) {
            span = range.startContainer.parentElement.closest('.textLayer span');
          }
        } catch (err) {}
      }

      let contextText = '';
      if (span) {
        const parts = [];
        let prev = span.previousElementSibling;
        for (let i = 0; i < 4 && prev; i++, prev = prev.previousElementSibling) {
          parts.unshift(prev.textContent || '');
        }
        parts.push(span.textContent || '');
        let next = span.nextElementSibling;
        for (let i = 0; i < 4 && next; i++, next = next.nextElementSibling) {
          parts.push(next.textContent || '');
        }
        contextText = parts.join(' ');
      }
      if (!selectedText && span) {
        const tokens = normalizePdfText(span.textContent || '').split(/\\s+/).filter(Boolean);
        if (tokens.length === 1) selectedText = tokens[0];
        else if (tokens.length > 1) selectedText = tokens[0];
      }
      return { clickedWord: selectedText, contextText };
    }

    async function handlePdfDoubleClick(e) {
      const wrapper = e.target && e.target.closest ? e.target.closest('.page-wrapper') : null;
      const container = wrapper ? wrapper.closest('.pdf-page-container') : null;
      if (!wrapper || !container || !currentPdfDoc) return;

      const pageNum = parseInt(container.dataset.pageNum || '0', 10);
      if (pageNum < 1) return;

      const rect = wrapper.getBoundingClientRect();
      if (rect.width <= 0 || rect.height <= 0) return;

      let pageW = firstPageUnscaledWidth || 595;
      let pageH = pageW * 1.414;
      try {
        const page = await currentPdfDoc.getPage(pageNum);
        const vp = page.getViewport({ scale: 1 });
        pageW = vp.width;
        pageH = vp.height;
      } catch (err) {}

      const xBp = ((e.clientX - rect.left) / rect.width) * pageW;
      const yBp = ((e.clientY - rect.top) / rect.height) * pageH;
      const { clickedWord, contextText } = extractPdfDoubleClickContext(e);

      let syncHit = null;
      if (backendOnline && currentProjectId) {
        try {
          const ctrl = new AbortController();
          const tid = setTimeout(() => ctrl.abort(), 900);
          const url = `${API_BASE}/api/projects/${encodeURIComponent(currentProjectId)}/synctex?page=${pageNum}&x=${xBp.toFixed(2)}&y=${yBp.toFixed(2)}`;
          const res = await fetch(url, { signal: ctrl.signal });
          clearTimeout(tid);
          if (res.ok) syncHit = await res.json();
        } catch (err) {}
      }

      const match = findBestSourceMatch(syncHit, clickedWord, contextText);
      if (match) {
        jumpToSourceMatch(match);
      } else if (clickedWord) {
        showToast("Source Match Not Found", `"${cleanClickedWord(clickedWord) || clickedWord}" not found in source files.`, false);
      }
    }

    async function triggerCompile(isAuto = false, force = false) {
      if (conflictPaused && !force) return;
      if (isCompiling) {
        pendingCompile = true;
        return;
      }
      isCompiling = true;
      pendingCompile = false;

      const btn = document.getElementById('recompileBtn');
      const badge = document.getElementById('statusBadge');
      const statusDot = document.getElementById('statusDot');
      const statusText = document.getElementById('statusText');
      const timeReadout = document.getElementById('compileTime');
      const progressLine = document.getElementById('compileProgressLine');
      const livePill = document.getElementById('liveCompilingPill');

      btn.disabled = true;
      statusText.innerText = "Compiling...";
      if (statusDot) statusDot.className = "w-1.5 h-1.5 rounded-full bg-blue-400 animate-pulse";
      badge.className = "flex items-center space-x-1 text-[11px] text-blue-400 bg-blue-500/10 px-2 py-1 rounded-full border border-blue-500/20 whitespace-nowrap shrink-0";
      progressLine.classList.remove('hidden');
      livePill.classList.remove('hidden');
      livePill.classList.add('flex');

      const compiledFile = activeFile;
      const currentCode = document.getElementById('latexCode').value;
      fileContents[compiledFile] = currentCode;
      const expectedHash = (!force && diskHashes[compiledFile]) ? diskHashes[compiledFile] : null;

      try {
        const payload = {
          project_id: currentProjectId,
          code: currentCode,
          filename: compiledFile,
          expected_hash: expectedHash,
          force: force
        };
        let res;
        try {
          res = await fetch(`${API_BASE}/api/compile`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(payload)
          });
        } catch (netErr) {
          const recovered = await resolveApiBase();
          if (!recovered) throw netErr;
          res = await fetch(`${API_BASE}/api/compile`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(payload)
          });
        }

        const data = await res.json();
        setBackendConnectionState(true);

        if (res.status === 409 || data.conflict) {
          statusText.innerText = "Disk Conflict";
          if (statusDot) statusDot.className = "w-1.5 h-1.5 rounded-full bg-amber-400";
          badge.className = "flex items-center space-x-1 text-[11px] text-amber-400 bg-amber-500/10 px-2 py-1 rounded-full border border-amber-500/20 whitespace-nowrap shrink-0";
          showConflictBanner(data.filename || compiledFile, data.error);
          return;
        }

        if (!res.ok) {
          statusText.innerText = "Server Error";
          badge.className = "flex items-center space-x-1 text-[11px] text-red-400 bg-red-500/10 px-2 py-1 rounded-full border border-red-500/20 whitespace-nowrap shrink-0";
          showErrorDrawer(data.detail || data.error || `HTTP ${res.status}`);
          return;
        }

        if (data.file_hash) {
          diskHashes[compiledFile] = data.file_hash;
          // Clear dirty flag only if user didn't type more while compile was running
          if (fileContents[compiledFile] === currentCode) {
            dirtyFiles[compiledFile] = false;
          }
          updateDirtyUI();
        }

        if (data.success) {
          currentPdfBase64 = data.pdf_base64;
          currentPdfHash = data.pdf_hash || currentPdfHash;
          await renderPdfFromBase64(currentPdfBase64, true);
          timeReadout.innerHTML = `&#10003; ${data.compile_time}s`;
          statusText.innerText = "Compiled";
          if (statusDot) statusDot.className = "w-1.5 h-1.5 rounded-full bg-emerald-400 animate-pulse";
          badge.className = "flex items-center space-x-1 text-[11px] text-emerald-400 bg-emerald-500/10 px-2 py-1 rounded-full border border-emerald-500/20 whitespace-nowrap shrink-0";
          dismissErrorDrawer();
          dismissConflictBanner();
          conflictPaused = false;
          const footer = document.getElementById('syncFooterStatus');
          if (footer) {
            footer.className = "text-emerald-400 flex items-center gap-1 font-sans whitespace-nowrap truncate";
            footer.innerText = "Disk-Sync Active";
          }
        } else {
          statusText.innerText = "Syntax Notice";
          if (statusDot) statusDot.className = "w-1.5 h-1.5 rounded-full bg-amber-400";
          badge.className = "flex items-center space-x-1 text-[11px] text-amber-400 bg-amber-500/10 px-2 py-1 rounded-full border border-amber-500/20 whitespace-nowrap shrink-0";
          showErrorDrawer(data.error);
        }
      } catch (err) {
        console.error("Local API compile error:", err);
        setBackendConnectionState(false);
        statusText.innerText = "Backend Offline";
        if (statusDot) statusDot.className = "w-1.5 h-1.5 rounded-full bg-amber-400";
        badge.className = "flex items-center space-x-1 text-[11px] text-amber-400 bg-amber-500/10 px-2 py-1 rounded-full border border-amber-500/20 whitespace-nowrap shrink-0";
      } finally {
        isCompiling = false;
        btn.disabled = false;
        progressLine.classList.add('hidden');
        livePill.classList.add('hidden');
        livePill.classList.remove('flex');

        if (pendingCompile && !conflictPaused) {
          pendingCompile = false;
          triggerCompile(true);
        }
      }
    }

    function showErrorDrawer(errText) {
      const drawer = document.getElementById('errorDrawer');
      const textElem = document.getElementById('errorDrawerText');
      textElem.innerText = errText || "LaTeX Syntax / Compilation Warning";
      drawer.classList.remove('hidden');
    }

    function dismissErrorDrawer() {
      document.getElementById('errorDrawer').classList.add('hidden');
    }

    async function exportDownloads(type) {
      return exportDownloadsForProj(currentProjectId, type);
    }

    function triggerBlobDownload(blob, filename) {
      const url = URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = url;
      a.download = filename;
      document.body.appendChild(a);
      a.click();
      document.body.removeChild(a);
      setTimeout(() => URL.revokeObjectURL(url), 5000);
    }

    async function exportDownloadsForProj(projId, type) {
      lastExportedType = type;
      const filename = type === 'zip' ? `${projId}_overleaf.zip` : `${projId}.pdf`;
      try {
        let h = await checkApiUrl(API_BASE);
        if (!h) {
          const recovered = await resolveApiBase();
          if (!recovered) throw new Error("Backend offline");
        }

        const res = await fetch(`${API_BASE}/api/projects/${encodeURIComponent(projId)}/export-downloads`, { method: 'POST' });
        if (!res.ok) throw new Error(`Export failed (HTTP ${res.status})`);
        const data = await res.json();

        if (data.success) {
          showToast(
            type === 'zip' ? "Overleaf ZIP Saved to Downloads!" : "PDF Saved to Downloads!",
            type === 'zip' ? data.zip_file : data.pdf_file,
            true
          );
          return;
        }
        // Fallback browser download only if direct filesystem save didn't report success
        const dlRes = await fetch(`${API_BASE}/api/projects/${encodeURIComponent(projId)}/download/${type}`);
        if (dlRes.ok) {
          const blob = await dlRes.blob();
          triggerBlobDownload(blob, filename);
        }
      } catch (err) {
        if (type === 'pdf' && currentPdfBase64 && (projId === currentProjectId || projectsList.length <= 1)) {
          const binaryString = atob(currentPdfBase64);
          const bytes = new Uint8Array(binaryString.length);
          for (let i = 0; i < binaryString.length; i++) bytes[i] = binaryString.charCodeAt(i);
          triggerBlobDownload(new Blob([bytes], { type: 'application/pdf' }), filename);
          showToast("PDF Downloaded (Offline Copy)!", filename, false);
          return;
        }
        showErrorDrawer("Backend server offline. Open the [LaTeX Studio] sidecar panel or run ensure_server.py to export " + (type === 'zip' ? "Overleaf ZIP bundles." : "this project."));
      }
    }

    function showToast(title, filePath, showOpenBtn = true) {
      const toast = document.getElementById('toastNotification');
      const btn = document.getElementById('toastExplorerBtn');
      document.getElementById('toastTitle').innerText = title;
      document.getElementById('toastMsg').innerText = filePath;
      if (btn) {
        if (showOpenBtn) btn.classList.remove('hidden');
        else btn.classList.add('hidden');
      }

      toast.classList.remove('translate-y-[-140px]', 'opacity-0', 'pointer-events-none');
      toast.classList.add('translate-y-0', 'opacity-100');

      if (toastTimer) clearTimeout(toastTimer);
      toastTimer = setTimeout(() => {
        toast.classList.add('translate-y-[-140px]', 'opacity-0', 'pointer-events-none');
        toast.classList.remove('translate-y-0', 'opacity-100');
      }, 5000);
    }

    async function openInExplorer() {
      try {
        await fetch(`${API_BASE}/api/open-explorer`, {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ project_id: currentProjectId, file_type: lastExportedType })
        });
      } catch (err) {
        console.error(err);
      }
    }

    async function switchProject(projId, opts = {}) {
      const reqProjId = projId;
      const statusText = document.getElementById('statusText');
      if (statusText) statusText.innerText = `Loading...`;

      try {
        const res = await fetch(`${API_BASE}/api/projects/${encodeURIComponent(reqProjId)}`, { cache: 'no-store' });
        if (!res.ok) throw new Error(`HTTP ${res.status}`);
        const data = await res.json();

        currentProjectId = data.id || reqProjId;
        projectFiles = data.files || ['main.tex', 'references.bib'];
        fileContents = data.file_contents || {
          "main.tex": data.code || '',
          "references.bib": data.bib_code || ''
        };
        diskHashes = data.file_hashes || {};
        dirtyFiles = {};
        conflictPaused = false;
        conflictFilename = null;
        dismissConflictBanner();
        clearEditorHighlight();

        if (!projectFiles.includes(activeFile)) {
          activeFile = projectFiles.includes('main.tex') ? 'main.tex' : projectFiles[0];
        }

        document.getElementById('currentFileNameBadge').innerText = activeFile;
        document.getElementById('latexCode').value = fileContents[activeFile] || '';
        updateDirtyUI();
        updateLineNumbers();
        syncScroll();
        updateStudioProjectHeader();

        try {
          const url = new URL(window.location);
          url.searchParams.delete('view');
          url.searchParams.set('project', currentProjectId);
          window.history.replaceState({}, '', url);
        } catch (e) {}

        currentPdfBase64 = data.pdf_base64 || '';
        currentPdfHash = data.pdf_hash || '';
        await renderPdfFromBase64(currentPdfBase64, false);

        setBackendConnectionState(true);
        if (statusText) statusText.innerText = "Ready";
        const footer = document.getElementById('syncFooterStatus');
        if (footer) {
          footer.className = "text-emerald-400 flex items-center gap-1 font-sans whitespace-nowrap truncate";
          footer.innerText = "Disk-Sync Active";
        }
      } catch (err) {
        console.warn("Could not fetch live project:", err);
        setBackendConnectionState(false);
        if (statusText) statusText.innerText = currentPdfBase64 ? "Offline Preview" : "Backend Offline";
      }
    }

    function openNewProjectModal() {
      document.getElementById('newProjectModal').classList.remove('hidden');
      document.getElementById('newProjectModal').classList.add('flex');
      setTimeout(() => document.getElementById('newProjName').focus(), 50);
    }

    function closeNewProjectModal() {
      document.getElementById('newProjectModal').classList.add('hidden');
      document.getElementById('newProjectModal').classList.remove('flex');
    }

    async function submitNewProject() {
      const name = document.getElementById('newProjName').value.trim();
      const template = document.getElementById('newProjTemplate').value;
      if (!name) return showErrorDrawer("Please enter a project name.");

      const btn = document.getElementById('submitNewProjBtn');
      btn.disabled = true;
      btn.innerText = "Creating...";
      try {
        const res = await fetch(`${API_BASE}/api/projects/new`, {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ name, template })
        });
        const data = await res.json();
        if (!res.ok) throw new Error(data.detail || `HTTP ${res.status}`);

        await fetchProjectsList();
        closeNewProjectModal();
        await switchProject(data.id, { forceReload: true });
        switchToStudioView(data.id);
        showToast("New Project Created!", data.name, false);
      } catch (err) {
        showErrorDrawer("Failed to create project: " + err.message);
      } finally {
        btn.disabled = false;
        btn.innerText = "Create & Open";
      }
    }

    function copyCode() {
      const code = document.getElementById('latexCode').value;
      const btnText = document.getElementById('copyBtnText');
      const done = () => {
        btnText.innerText = 'Copied!';
        setTimeout(() => { btnText.innerText = 'Copy'; }, 2000);
      };
      const fallback = () => {
        try {
          const ta = document.createElement('textarea');
          ta.value = code;
          ta.style.position = 'fixed';
          ta.style.opacity = '0';
          document.body.appendChild(ta);
          ta.select();
          const ok = document.execCommand('copy');
          document.body.removeChild(ta);
          if (ok) done();
          else showToast("Copy Failed", "Select text in editor and press Ctrl+C.", false);
        } catch (e) {
          showToast("Copy Failed", "Select text in editor and press Ctrl+C.", false);
        }
      };
      if (navigator.clipboard && navigator.clipboard.writeText) {
        navigator.clipboard.writeText(code).then(done).catch(fallback);
      } else {
        fallback();
      }
    }

    window.addEventListener('DOMContentLoaded', init);
  </script>
</body>
</html>
"""

    rendered_html = html_template.replace("__PROJECTS_ROOT_LABEL__", runtime_root_label)
    rendered_html = rendered_html.replace("__API_BASE__", safe_js_json(api_base_url))
    rendered_html = rendered_html.replace("__CURRENT_PROJ_ID__", safe_js_json(project_id))
    rendered_html = rendered_html.replace("__PROJECTS_LIST__", safe_js_json(projects))
    rendered_html = rendered_html.replace("__PDF_BASE64__", safe_js_json(pdf_base64))
    rendered_html = rendered_html.replace("__PDF_HASH__", safe_js_json(pdf_hash))
    rendered_html = rendered_html.replace("__PROJECT_FILES__", safe_js_json(file_names))
    rendered_html = rendered_html.replace("__FILE_CONTENTS__", safe_js_json(file_contents))
    rendered_html = rendered_html.replace("__FILE_HASHES__", safe_js_json(file_hashes))
    rendered_html = rendered_html.replace("__PDF_VIEWER_CSS__", pdf_css_content)
    rendered_html = rendered_html.replace("__PDF_JS_WORKER__", pdf_worker_content)
    rendered_html = rendered_html.replace("__PDF_JS_CORE__", pdf_js_content)
    return rendered_html, project_id, p_dir, ws


def build(project_id: str = None, output_path: Path = None, workspace_dir: Path = None):
    ws = workspace_dir or Path.cwd()
    rendered_html, project_id, p_dir, ws = render_studio_html(project_id=project_id, workspace_dir=ws)

    conv_id = runtime_utils.extract_conversation_id(output_path)
    if conv_id:
        runtime_utils.register_conversation_project(conv_id, project_id, ws)

    target_paths = []
    if output_path:
        target_paths.append(output_path)

    # 1. Scripts dir internal fallback copy
    target_paths.append(SCRIPTS_DIR / "latex_studio.html")

    # 2. Workspace root (only if ws is not an internal plugin directory)
    if not runtime_utils.is_internal_plugin_dir(ws):
        cwd_html = ws / "latex_studio.html"
        if cwd_html not in target_paths:
            target_paths.append(cwd_html)

    # 3. Active project directory (if specific project exists)
    if p_dir.exists():
        proj_html = p_dir / "latex_studio.html"
        if proj_html not in target_paths:
            target_paths.append(proj_html)

    # 4. User's real Downloads directory
    dl_dir = get_downloads_dir()
    dl_html = dl_dir / "latex_studio.html"
    if dl_html not in target_paths:
        target_paths.append(dl_html)

    for tp in target_paths:
        tp.parent.mkdir(parents=True, exist_ok=True)
        with open(tp, "w", encoding="utf-8") as f:
            f.write(rendered_html)
        print(f"Built HTML successfully to {tp} ({len(rendered_html)} bytes)")

        # Only register Antigravity artifact metadata when path is strictly inside brain/<uuid>/
        if runtime_utils.extract_conversation_id(tp) is not None:
            meta_path = tp.parent / f"{tp.name}.metadata.json"
            meta_content = {
                "summary": "Interactive LaTeX Studio Workspace (Real-time XeTeX Preview, Disk-Sync Protected & Multi-File Editor)",
                "updatedAt": datetime.datetime.now(datetime.timezone.utc).isoformat().replace("+00:00", "Z"),
                "userFacing": True,
            }
            with open(meta_path, "w", encoding="utf-8") as mf:
                json.dump(meta_content, mf, indent=2)
            print(f"Registered Antigravity artifact metadata at {meta_path}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--project", "-p", default=None)
    parser.add_argument("--output", "-o", default=None)
    parser.add_argument("--workspace", "-w", default=None)
    args = parser.parse_args()

    out_p = Path(args.output) if args.output else None
    ws_p = Path(args.workspace) if args.workspace else None
    build(project_id=args.project, output_path=out_p, workspace_dir=ws_p)
