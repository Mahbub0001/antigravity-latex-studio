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


def render_studio_html(project_id: str = None, workspace_dir: Path = None, api_base_url: str = None, web_mode: bool = False):
    ws = workspace_dir or Path.cwd()
    if web_mode:
        # Public web bundle MUST contain zero local projects, files, PDFs, or filesystem paths
        projects = []
        project_id = ""
        p_dir = Path(".")
        runtime_root_label = "Cloud Account"
        file_names = []
        file_contents = {}
        file_hashes = {}
        pdf_base64 = ""
        pdf_hash = ""
        project_tree = []
        project_tree_hash = ""
        api_base_url = "__WEB__"
    else:
        runtime_utils.register_workspace_dir(ws)

        # Ensure standalone server is running so local compile always works (no "Backend Offline")
        # This starts the predictable fixed-port server if not already running
        server_info = runtime_utils.ensure_standalone_server(extra_cwd=ws)
        if server_info.get("url"):
            api_base_url = server_info["url"]
        elif not api_base_url:
            api_base_url = runtime_utils.get_preferred_api_url()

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

        project_tree = runtime_utils.list_project_tree(p_dir)
        project_tree_hash = runtime_utils.compute_tree_signature(project_tree)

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
<html lang="en" data-theme="dark">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>LaTeX Studio | Overleaf &amp; XeTeX Interactive Studio</title>

  <!-- Zero-flash theme initialization (safe inside sandboxed null-origin iframes) -->
  <script>
    (function () {
      var theme = 'dark';
      try {
        var saved = window.localStorage.getItem('latexStudioTheme');
        if (saved === 'light' || saved === 'dark') {
          theme = saved;
        } else if (window.matchMedia && window.matchMedia('(prefers-color-scheme: light)').matches) {
          theme = 'light';
        }
      } catch (e) {}
      document.documentElement.setAttribute('data-theme', theme);
    })();
  </script>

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
    @import url('https://fonts.googleapis.com/css2?family=IBM+Plex+Sans:wght@400;500;600;700&family=JetBrains+Mono:wght@400;500;600&display=swap');

    /* =====================================================================
       DESIGN TOKENS — WCAG AA/AAA Verified Dual Theme (Dark & Light)
       Brand: Academic TeX Teal (Overleaf heritage + modern IDE clarity)
       ===================================================================== */
    :root,
    [data-theme="dark"] {
      color-scheme: dark;
      --font-sans: 'IBM Plex Sans', -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
      --font-mono: 'JetBrains Mono', 'Fira Code', Consolas, "Courier New", monospace;

      /* Surfaces */
      --bg-app: #0d1117;
      --bg-surface: #131820;
      --bg-surface-alt: #10151c;
      --bg-elevated: #1c2430;
      --bg-elevated-hover: #253040;
      --bg-gutter: #0f141b;
      --bg-input: #0e1319;
      --bg-pdf-canvas: #161c24;
      --bg-pdf-dot: rgba(255, 255, 255, 0.045);
      --bg-overlay: rgba(6, 10, 15, 0.72);
      --bg-toast: rgba(20, 26, 35, 0.96);

      /* Borders */
      --border-subtle: #222a36;
      --border-strong: #334155;
      --border-divider: rgba(148, 163, 184, 0.16);

      /* Text (all verified >= 4.5:1 on their target surfaces) */
      --text-primary: #edf2f7;
      --text-secondary: #a8b5c6;
      --text-muted: #8694a8;
      --text-inverse: #042f2e;

      /* Brand CTA (Academic TeX Teal — high contrast in Dark mode) */
      --brand-solid: #14b8a6;
      --brand-solid-hover: #2dd4bf;
      --brand-on-solid: #042f2e;
      --brand-text: #2dd4bf;
      --brand-soft: rgba(45, 212, 191, 0.12);
      --brand-border: rgba(45, 212, 191, 0.30);

      /* Semantic Status */
      --info-text: #60a5fa;
      --info-soft: rgba(96, 165, 250, 0.12);
      --info-border: rgba(96, 165, 250, 0.30);

      --success-text: #34d399;
      --success-soft: rgba(52, 211, 153, 0.12);
      --success-border: rgba(52, 211, 153, 0.28);

      --warning-text: #fbbf24;
      --warning-bg: rgba(120, 53, 15, 0.38);
      --warning-soft: rgba(251, 191, 36, 0.12);
      --warning-border: rgba(251, 191, 36, 0.38);
      --warning-solid: #d97706;
      --warning-solid-hover: #b45309;

      --danger-text: #f87171;
      --danger-bg: rgba(127, 29, 29, 0.34);
      --danger-soft: rgba(248, 113, 113, 0.12);
      --danger-border: rgba(248, 113, 113, 0.34);
      --danger-solid: #dc2626;
      --danger-solid-hover: #b91c1c;

      /* Focus & Selection */
      --focus-ring: #2dd4bf;
      --selection-bg: rgba(45, 212, 191, 0.26);
      --pdf-selection: rgba(20, 184, 166, 0.32);

      /* Inverse-search highlight */
      --hl-band: rgba(251, 191, 36, 0.20);
      --hl-band-peak: rgba(251, 191, 36, 0.34);
      --hl-word: rgba(250, 204, 21, 0.50);
      --hl-word-peak: rgba(250, 204, 21, 0.70);
      --hl-bar: #fbbf24;

      /* Scrollbars & Elevation */
      --scroll-track: #0f141b;
      --scroll-thumb: #2b3646;
      --scroll-thumb-hover: #3e4d63;
      --shadow-sm: 0 1px 2px rgba(0, 0, 0, 0.32);
      --shadow-md: 0 8px 24px -4px rgba(0, 0, 0, 0.48), 0 2px 6px rgba(0, 0, 0, 0.28);
      --shadow-lg: 0 20px 50px -12px rgba(0, 0, 0, 0.65), 0 4px 14px rgba(0, 0, 0, 0.35);
      --shadow-sheet: 0 12px 36px -6px rgba(0, 0, 0, 0.58), 0 4px 12px -2px rgba(0, 0, 0, 0.34), 0 0 0 1px rgba(255, 255, 255, 0.04);

      /* Logo mark */
      --logo-bg: linear-gradient(135deg, #0f766e 0%, #14b8a6 100%);
      --logo-shadow: 0 2px 10px rgba(20, 184, 166, 0.30);

      /* Row hover */
      --row-hover: rgba(37, 48, 64, 0.52);
      --table-head: #10151c;
    }

    [data-theme="light"] {
      color-scheme: light;

      /* Surfaces (Paper Warmth — calm academic desk) */
      --bg-app: #f3f5f8;
      --bg-surface: #ffffff;
      --bg-surface-alt: #f8fafc;
      --bg-elevated: #f1f5f9;
      --bg-elevated-hover: #e5ebf1;
      --bg-gutter: #f8fafc;
      --bg-input: #ffffff;
      --bg-pdf-canvas: #e6ebf1;
      --bg-pdf-dot: rgba(15, 23, 42, 0.075);
      --bg-overlay: rgba(15, 23, 42, 0.42);
      --bg-toast: rgba(255, 255, 255, 0.98);

      /* Borders */
      --border-subtle: #e2e8f0;
      --border-strong: #cbd5e1;
      --border-divider: rgba(15, 23, 42, 0.12);

      /* Text (all verified >= 4.5:1) */
      --text-primary: #0f172a;
      --text-secondary: #475569;
      --text-muted: #526072;
      --text-inverse: #ffffff;

      /* Brand CTA (Academic TeX Teal — white on #0f766e = 5.47:1 AA, hover #115e59 = 7.58:1 AAA) */
      --brand-solid: #0f766e;
      --brand-solid-hover: #115e59;
      --brand-on-solid: #ffffff;
      --brand-text: #0f766e;
      --brand-soft: rgba(15, 118, 110, 0.09);
      --brand-border: rgba(15, 118, 110, 0.28);

      /* Semantic Status */
      --info-text: #1d4ed8;
      --info-soft: rgba(37, 99, 235, 0.09);
      --info-border: rgba(37, 99, 235, 0.26);

      --success-text: #047857;
      --success-soft: rgba(4, 120, 87, 0.09);
      --success-border: rgba(4, 120, 87, 0.26);

      --warning-text: #92400e;
      --warning-bg: #fffbeb;
      --warning-soft: rgba(180, 83, 9, 0.10);
      --warning-border: rgba(217, 119, 6, 0.36);
      --warning-solid: #b45309;
      --warning-solid-hover: #92400e;

      --danger-text: #b91c1c;
      --danger-bg: #fef2f2;
      --danger-soft: rgba(185, 28, 28, 0.08);
      --danger-border: rgba(220, 38, 38, 0.28);
      --danger-solid: #dc2626;
      --danger-solid-hover: #b91c1c;

      /* Focus & Selection */
      --focus-ring: #0f766e;
      --selection-bg: rgba(15, 118, 110, 0.18);
      --pdf-selection: rgba(15, 118, 110, 0.24);

      /* Inverse-search highlight */
      --hl-band: rgba(245, 158, 11, 0.18);
      --hl-band-peak: rgba(245, 158, 11, 0.30);
      --hl-word: rgba(245, 158, 11, 0.42);
      --hl-word-peak: rgba(245, 158, 11, 0.62);
      --hl-bar: #d97706;

      /* Scrollbars & Elevation */
      --scroll-track: #f1f5f9;
      --scroll-thumb: #cbd5e1;
      --scroll-thumb-hover: #94a3b8;
      --shadow-sm: 0 1px 2px rgba(15, 23, 42, 0.06);
      --shadow-md: 0 8px 24px -6px rgba(15, 23, 42, 0.14), 0 2px 6px rgba(15, 23, 42, 0.06);
      --shadow-lg: 0 20px 50px -12px rgba(15, 23, 42, 0.22), 0 4px 12px rgba(15, 23, 42, 0.08);
      --shadow-sheet: 0 8px 24px -6px rgba(15, 23, 42, 0.14), 0 2px 6px rgba(15, 23, 42, 0.06), 0 0 0 1px rgba(15, 23, 42, 0.06);

      /* Logo mark */
      --logo-bg: linear-gradient(135deg, #0f766e 0%, #0d9488 100%);
      --logo-shadow: 0 2px 8px rgba(15, 118, 110, 0.24);

      /* Row hover */
      --row-hover: #f8fafc;
      --table-head: #f8fafc;
    }

    /* =====================================================================
       BASE & RESET
       ===================================================================== */
    *, *::before, *::after { box-sizing: border-box; }
    html, body {
      margin: 0;
      padding: 0;
      height: 100%;
      width: 100%;
      overflow: hidden;
      background-color: var(--bg-app);
      color: var(--text-primary);
      font-family: var(--font-sans);
      font-size: 13px;
      line-height: 1.45;
      -webkit-font-smoothing: antialiased;
      -moz-osx-font-smoothing: grayscale;
      user-select: none;
    }

    .hidden { display: none !important; }
    .flex { display: flex !important; }
    .select-text { user-select: text; -webkit-user-select: text; }
    .select-none { user-select: none; -webkit-user-select: none; }
    .tabular-nums { font-variant-numeric: tabular-nums; }
    .code-font { font-family: var(--font-mono); }

    /* Focus visibility (WCAG 2.4.7 / 2.4.11) */
    button:focus-visible,
    input:focus-visible,
    select:focus-visible,
    textarea:focus-visible,
    a:focus-visible {
      outline: 2px solid var(--focus-ring);
      outline-offset: 2px;
    }
    textarea#latexCode:focus-visible {
      outline: none;
      box-shadow: inset 0 0 0 1px var(--brand-border);
    }

    /* Scrollbars */
    ::-webkit-scrollbar { width: 8px; height: 8px; }
    ::-webkit-scrollbar-track { background: var(--scroll-track); }
    ::-webkit-scrollbar-thumb {
      background: var(--scroll-thumb);
      border-radius: 999px;
      border: 2px solid var(--scroll-track);
    }
    ::-webkit-scrollbar-thumb:hover { background: var(--scroll-thumb-hover); }
    .no-scrollbar::-webkit-scrollbar { display: none; }
    .no-scrollbar { -ms-overflow-style: none; scrollbar-width: none; }

    input[type=number]::-webkit-inner-spin-button,
    input[type=number]::-webkit-outer-spin-button {
      -webkit-appearance: none;
      margin: 0;
    }
    input[type=number] { -moz-appearance: textfield; }

    /* =====================================================================
       LAYOUT CONTAINERS
       ===================================================================== */
    .ls-shell {
      display: flex;
      flex-direction: column;
      height: 100vh;
      width: 100%;
      overflow: hidden;
      background-color: var(--bg-app);
    }
    .ls-view {
      flex: 1;
      display: flex;
      flex-direction: column;
      min-height: 0;
      overflow: hidden;
      position: relative;
      background-color: var(--bg-app);
    }

    /* =====================================================================
       HEADERS & TOOLBARS
       ===================================================================== */
    .ls-header {
      min-height: 48px;
      background-color: var(--bg-surface);
      border-bottom: 1px solid var(--border-subtle);
      padding: 6px 12px;
      display: flex;
      flex-wrap: wrap;
      align-items: center;
      justify-content: space-between;
      gap: 8px;
      flex-shrink: 0;
      z-index: 20;
      box-shadow: var(--shadow-sm);
    }
    .ls-studio-header {
      min-height: 46px;
      padding: 6px 10px;
      gap: 6px;
    }
    .ls-header-group {
      display: flex;
      align-items: center;
      gap: 6px;
      min-width: 0;
      flex-wrap: wrap;
    }
    .ls-divider {
      width: 1px;
      height: 18px;
      background-color: var(--border-divider);
      margin: 0 2px;
      flex-shrink: 0;
    }

    /* Brand Mark */
    .ls-brand {
      display: flex;
      align-items: center;
      gap: 10px;
    }
    .ls-logo {
      width: 30px;
      height: 30px;
      border-radius: 8px;
      background: var(--logo-bg);
      box-shadow: var(--logo-shadow);
      display: flex;
      align-items: center;
      justify-content: center;
      color: #ffffff;
      flex-shrink: 0;
    }
    .ls-brand-title {
      font-size: 14px;
      font-weight: 700;
      color: var(--text-primary);
      letter-spacing: -0.015em;
    }
    .ls-brand-badge {
      font-family: var(--font-mono);
      font-size: 10.5px;
      font-weight: 500;
      color: var(--brand-text);
      background-color: var(--brand-soft);
      border: 1px solid var(--brand-border);
      border-radius: 999px;
      padding: 1px 7px;
      white-space: nowrap;
    }
    .ls-brand-sub {
      font-size: 11px;
      color: var(--text-muted);
      line-height: 1.2;
    }

    /* =====================================================================
       BUTTONS & CONTROLS
       ===================================================================== */
    .ls-btn {
      display: inline-flex;
      align-items: center;
      justify-content: center;
      gap: 5px;
      height: 30px;
      padding: 0 10px;
      border-radius: 7px;
      font-family: var(--font-sans);
      font-size: 12px;
      font-weight: 500;
      line-height: 1;
      white-space: nowrap;
      flex-shrink: 0;
      cursor: pointer;
      border: 1px solid transparent;
      background-color: transparent;
      color: var(--text-secondary);
      transition: background-color 140ms ease, color 140ms ease, border-color 140ms ease, transform 80ms ease;
    }
    .ls-btn:hover:not(:disabled) {
      background-color: var(--bg-elevated-hover);
      color: var(--text-primary);
    }
    .ls-btn:active:not(:disabled) {
      transform: scale(0.97);
    }
    .ls-btn:disabled {
      opacity: 0.55;
      cursor: not-allowed;
    }
    .ls-btn-surface {
      background-color: var(--bg-elevated);
      border-color: var(--border-strong);
      color: var(--text-primary);
    }
    .ls-btn-surface:hover:not(:disabled) {
      background-color: var(--bg-elevated-hover);
      border-color: var(--text-muted);
    }
    .ls-btn-ghost {
      border-color: var(--border-subtle);
      color: var(--text-secondary);
    }
    .ls-btn-ghost:hover:not(:disabled) {
      background-color: var(--bg-elevated);
      border-color: var(--border-strong);
      color: var(--text-primary);
    }
    .ls-btn-primary {
      background-color: var(--brand-solid);
      border-color: transparent;
      color: var(--brand-on-solid);
      font-weight: 600;
      box-shadow: var(--shadow-sm);
      padding: 0 12px;
    }
    .ls-btn-primary:hover:not(:disabled) {
      background-color: var(--brand-solid-hover);
      color: var(--brand-on-solid);
    }
    .ls-btn-soft-brand {
      background-color: var(--brand-soft);
      border-color: var(--brand-border);
      color: var(--brand-text);
      font-weight: 600;
    }
    .ls-btn-soft-brand:hover:not(:disabled) {
      background-color: var(--brand-solid);
      border-color: transparent;
      color: var(--brand-on-solid);
    }
    .ls-btn-danger {
      background-color: var(--danger-solid);
      border-color: transparent;
      color: #ffffff;
      font-weight: 600;
    }
    .ls-btn-danger:hover:not(:disabled) {
      background-color: var(--danger-solid-hover);
      color: #ffffff;
    }
    .ls-btn-icon {
      width: 30px;
      padding: 0;
    }
    .ls-btn-icon-sm {
      width: 26px;
      height: 26px;
      padding: 0;
      border-radius: 6px;
    }
    .ls-btn-sm {
      height: 26px;
      padding: 0 8px;
      font-size: 11.5px;
      border-radius: 6px;
    }
    .ls-btn-lg {
      height: 34px;
      padding: 0 14px;
      font-size: 12.5px;
      border-radius: 8px;
    }

    /* Segmented button group (PDF | ZIP) */
    .ls-segmented {
      display: inline-flex;
      align-items: center;
      height: 30px;
      background-color: var(--bg-elevated);
      border: 1px solid var(--border-strong);
      border-radius: 7px;
      overflow: hidden;
      flex-shrink: 0;
    }
    .ls-segmented > button {
      height: 100%;
      border: none;
      border-radius: 0;
      padding: 0 9px;
      background: transparent;
      color: var(--text-primary);
      font-family: var(--font-sans);
      font-size: 12px;
      font-weight: 500;
      display: inline-flex;
      align-items: center;
      gap: 4px;
      cursor: pointer;
      white-space: nowrap;
      transition: background-color 140ms ease, color 140ms ease;
    }
    .ls-segmented > button:hover {
      background-color: var(--bg-elevated-hover);
      color: var(--brand-text);
    }
    .ls-segmented > button + button {
      border-left: 1px solid var(--border-strong);
    }

    .ls-kbd {
      font-family: var(--font-mono);
      font-size: 10px;
      font-weight: 600;
      padding: 2px 5px;
      border-radius: 4px;
      background-color: rgba(255, 255, 255, 0.22);
      color: inherit;
      opacity: 0.96;
      letter-spacing: -0.01em;
    }
    [data-theme="dark"] .ls-btn-primary .ls-kbd {
      background-color: rgba(4, 47, 46, 0.18);
      color: #042f2e;
    }

    /* Theme Toggle Icon Switching */
    .ls-theme-btn .icon-sun { display: none; }
    .ls-theme-btn .icon-moon { display: block; }
    [data-theme="dark"] .ls-theme-btn .icon-sun { display: block; }
    [data-theme="dark"] .ls-theme-btn .icon-moon { display: none; }

    /* =====================================================================
       STATUS CHIPS & DOTS
       ===================================================================== */
    .ls-status {
      display: inline-flex;
      align-items: center;
      gap: 6px;
      height: 28px;
      padding: 0 9px;
      border-radius: 999px;
      font-size: 11.5px;
      font-weight: 500;
      white-space: nowrap;
      flex-shrink: 0;
      border: 1px solid var(--success-border);
      background-color: var(--success-soft);
      color: var(--success-text);
    }
    .ls-status-info {
      border-color: var(--info-border);
      background-color: var(--info-soft);
      color: var(--info-text);
    }
    .ls-status-warning {
      border-color: var(--warning-border);
      background-color: var(--warning-soft);
      color: var(--warning-text);
    }
    .ls-status-danger {
      border-color: var(--danger-border);
      background-color: var(--danger-soft);
      color: var(--danger-text);
    }
    .ls-dot {
      width: 7px;
      height: 7px;
      border-radius: 999px;
      background-color: currentColor;
      flex-shrink: 0;
    }
    .ls-dot-success { background-color: var(--success-text); }
    .ls-dot-warning { background-color: var(--warning-text); }
    .ls-dot-info { background-color: var(--info-text); }
    .ls-dot-danger { background-color: var(--danger-text); }
    .ls-dot-muted { background-color: var(--text-muted); }

    @keyframes lsPulse {
      0%, 100% { opacity: 1; }
      50% { opacity: 0.35; }
    }
    .ls-pulse { animation: lsPulse 1.4s ease-in-out infinite; }

    /* Live Compile Toggle */
    .ls-live-toggle {
      display: inline-flex;
      align-items: center;
      gap: 6px;
      height: 30px;
      padding: 0 9px;
      border-radius: 7px;
      font-family: var(--font-sans);
      font-size: 11.5px;
      font-weight: 500;
      white-space: nowrap;
      flex-shrink: 0;
      cursor: pointer;
      border: 1px solid var(--brand-border);
      background-color: var(--brand-soft);
      color: var(--brand-text);
      transition: background-color 140ms ease, color 140ms ease, border-color 140ms ease;
    }
    .ls-live-toggle:hover {
      background-color: var(--bg-elevated-hover);
    }
    .ls-live-toggle.is-off {
      border-color: var(--border-strong);
      background-color: var(--bg-elevated);
      color: var(--text-muted);
    }

    /* =====================================================================
       PROJECT SWITCHER PILL & DROPDOWN
       ===================================================================== */
    .ls-switcher {
      position: relative;
      display: inline-flex;
      align-items: center;
      height: 30px;
      background-color: var(--bg-input);
      border: 1px solid var(--border-strong);
      border-radius: 7px;
      padding: 0 3px 0 8px;
      gap: 2px;
      min-width: 0;
      max-width: 260px;
      transition: border-color 140ms ease;
    }
    .ls-switcher:hover {
      border-color: var(--text-muted);
    }
    .ls-switcher-trigger {
      display: inline-flex;
      align-items: center;
      gap: 6px;
      border: none;
      background: transparent;
      color: var(--text-primary);
      font-family: var(--font-sans);
      font-size: 12px;
      font-weight: 600;
      cursor: pointer;
      padding: 2px 2px;
      min-width: 0;
      height: 24px;
      border-radius: 4px;
    }
    .ls-switcher-trigger:hover { color: var(--brand-text); }
    .ls-switcher-title {
      overflow: hidden;
      text-overflow: ellipsis;
      white-space: nowrap;
      max-width: 170px;
    }
    .ls-switcher-menu {
      position: absolute;
      left: 0;
      top: calc(100% + 6px);
      width: 290px;
      background-color: var(--bg-surface);
      border: 1px solid var(--border-strong);
      border-radius: 10px;
      box-shadow: var(--shadow-lg);
      z-index: 60;
      overflow: hidden;
      animation: lsPopIn 120ms ease-out;
    }
    .ls-switcher-head {
      padding: 8px 12px;
      font-family: var(--font-mono);
      font-size: 10.5px;
      text-transform: uppercase;
      letter-spacing: 0.05em;
      color: var(--text-muted);
      border-bottom: 1px solid var(--border-subtle);
      background-color: var(--bg-surface-alt);
      display: flex;
      align-items: center;
      justify-content: space-between;
    }
    .ls-switcher-link {
      border: none;
      background: transparent;
      color: var(--brand-text);
      font-family: var(--font-sans);
      font-size: 11px;
      font-weight: 600;
      text-transform: none;
      letter-spacing: 0;
      cursor: pointer;
      padding: 2px 4px;
      border-radius: 4px;
    }
    .ls-switcher-link:hover { text-decoration: underline; }
    .ls-switcher-list {
      max-height: 260px;
      overflow-y: auto;
    }
    .ls-switcher-item {
      width: 100%;
      text-align: left;
      padding: 9px 12px;
      border: none;
      border-bottom: 1px solid var(--border-subtle);
      background: transparent;
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 8px;
      cursor: pointer;
      transition: background-color 120ms ease;
    }
    .ls-switcher-item:last-child { border-bottom: none; }
    .ls-switcher-item:hover { background-color: var(--bg-elevated); }
    .ls-switcher-item.is-active {
      background-color: var(--brand-soft);
      box-shadow: inset 3px 0 0 var(--brand-solid);
    }
    .ls-switcher-item-name {
      font-size: 12.5px;
      font-weight: 600;
      color: var(--text-primary);
      overflow: hidden;
      text-overflow: ellipsis;
      white-space: nowrap;
    }
    .ls-switcher-item.is-active .ls-switcher-item-name {
      color: var(--brand-text);
    }
    .ls-switcher-item-meta {
      font-family: var(--font-mono);
      font-size: 10.5px;
      color: var(--text-muted);
      overflow: hidden;
      text-overflow: ellipsis;
      white-space: nowrap;
      margin-top: 1px;
    }
    .ls-page-pill {
      font-family: var(--font-mono);
      font-size: 10.5px;
      font-weight: 500;
      padding: 2px 6px;
      border-radius: 5px;
      background-color: var(--bg-elevated);
      color: var(--text-secondary);
      border: 1px solid var(--border-subtle);
      flex-shrink: 0;
      font-variant-numeric: tabular-nums;
    }
    .ls-file-pill {
      font-family: var(--font-mono);
      font-size: 11px;
      color: var(--text-secondary);
      background-color: var(--bg-elevated);
      border: 1px solid var(--border-subtle);
      border-radius: 6px;
      padding: 4px 8px;
      max-width: 155px;
      overflow: hidden;
      text-overflow: ellipsis;
      white-space: nowrap;
    }

    /* =====================================================================
       DASHBOARD VIEW
       ===================================================================== */
    .ls-dash-search-wrap {
      flex: 1;
      min-width: 160px;
      max-width: 400px;
      position: relative;
    }
    .ls-dash-search-icon {
      position: absolute;
      left: 10px;
      top: 50%;
      transform: translateY(-50%);
      color: var(--text-muted);
      pointer-events: none;
    }
    .ls-input {
      width: 100%;
      height: 34px;
      background-color: var(--bg-input);
      border: 1px solid var(--border-strong);
      border-radius: 8px;
      padding: 0 12px;
      font-family: var(--font-sans);
      font-size: 12.5px;
      color: var(--text-primary);
      transition: border-color 140ms ease, box-shadow 140ms ease;
    }
    .ls-input::placeholder { color: var(--text-muted); }
    .ls-input:hover { border-color: var(--text-muted); }
    .ls-input:focus {
      outline: none;
      border-color: var(--brand-solid);
      box-shadow: 0 0 0 3px var(--brand-soft);
    }
    .ls-search-input {
      height: 32px;
      padding-left: 32px;
      font-size: 12px;
    }
    .ls-select {
      appearance: none;
      background-image: linear-gradient(45deg, transparent 50%, var(--text-muted) 50%), linear-gradient(135deg, var(--text-muted) 50%, transparent 50%);
      background-position: calc(100% - 16px) 50%, calc(100% - 11px) 50%;
      background-size: 5px 5px, 5px 5px;
      background-repeat: no-repeat;
      padding-right: 32px;
      cursor: pointer;
    }

    .ls-dash-scroll {
      flex: 1;
      overflow-y: auto;
      padding: 28px 20px;
    }
    .ls-dash-inner {
      max-width: 1080px;
      margin: 0 auto;
      display: flex;
      flex-direction: column;
      gap: 20px;
    }
    .ls-dash-hero {
      display: flex;
      flex-wrap: wrap;
      align-items: flex-end;
      justify-content: space-between;
      gap: 12px;
    }
    .ls-dash-title {
      margin: 0;
      font-size: 20px;
      font-weight: 700;
      letter-spacing: -0.02em;
      color: var(--text-primary);
      display: flex;
      align-items: center;
      gap: 10px;
    }
    .ls-count-badge {
      font-family: var(--font-mono);
      font-size: 12px;
      font-weight: 600;
      padding: 2px 9px;
      border-radius: 999px;
      background-color: var(--bg-elevated);
      color: var(--text-secondary);
      border: 1px solid var(--border-strong);
      font-variant-numeric: tabular-nums;
    }
    .ls-dash-subtitle {
      margin: 4px 0 0 0;
      font-size: 12px;
      color: var(--text-muted);
    }
    .ls-dash-root-code {
      font-family: var(--font-mono);
      font-size: 11.5px;
      color: var(--brand-text);
      background-color: var(--brand-soft);
      padding: 1px 6px;
      border-radius: 4px;
    }
    .ls-backend-chip {
      display: inline-flex;
      align-items: center;
      gap: 7px;
      padding: 5px 11px;
      border-radius: 999px;
      font-size: 11.5px;
      font-weight: 500;
      color: var(--text-secondary);
      background-color: var(--bg-surface);
      border: 1px solid var(--border-subtle);
    }

    /* Table Card */
    .ls-card {
      background-color: var(--bg-surface);
      border: 1px solid var(--border-subtle);
      border-radius: 12px;
      overflow-x: auto;
      box-shadow: var(--shadow-md);
    }
    .ls-table {
      width: 100%;
      border-collapse: collapse;
      text-align: left;
      font-size: 12.5px;
      min-width: 600px;
    }
    .ls-table thead tr {
      background-color: var(--table-head);
      border-bottom: 1px solid var(--border-subtle);
    }
    .ls-table th {
      padding: 11px 16px;
      font-size: 11px;
      font-weight: 600;
      text-transform: uppercase;
      letter-spacing: 0.05em;
      color: var(--text-muted);
      white-space: nowrap;
    }
    .ls-table td {
      padding: 12px 16px;
      border-bottom: 1px solid var(--border-subtle);
      vertical-align: middle;
    }
    .ls-table tbody tr:last-child td { border-bottom: none; }
    .ls-table tbody tr {
      transition: background-color 120ms ease;
    }
    .ls-table tbody tr:hover {
      background-color: var(--row-hover);
    }
    .ls-proj-icon {
      width: 34px;
      height: 34px;
      border-radius: 8px;
      background-color: var(--brand-soft);
      color: var(--brand-text);
      border: 1px solid var(--brand-border);
      display: flex;
      align-items: center;
      justify-content: center;
      flex-shrink: 0;
    }
    .ls-proj-name-btn {
      border: none;
      background: transparent;
      padding: 0;
      text-align: left;
      font-family: var(--font-sans);
      font-size: 13px;
      font-weight: 600;
      color: var(--text-primary);
      cursor: pointer;
      display: block;
      max-width: 300px;
      overflow: hidden;
      text-overflow: ellipsis;
      white-space: nowrap;
      border-radius: 3px;
    }
    .ls-proj-name-btn:hover {
      color: var(--brand-text);
      text-decoration: underline;
    }
    .ls-proj-path {
      font-family: var(--font-mono);
      font-size: 11px;
      color: var(--text-muted);
      max-width: 300px;
      overflow: hidden;
      text-overflow: ellipsis;
      white-space: nowrap;
      margin-top: 2px;
    }
    .ls-class-badge {
      font-family: var(--font-mono);
      font-size: 11px;
      font-weight: 500;
      padding: 3px 8px;
      border-radius: 6px;
      background-color: var(--bg-elevated);
      color: var(--text-secondary);
      border: 1px solid var(--border-subtle);
      display: inline-block;
    }
    .ls-state-pill {
      display: inline-flex;
      align-items: center;
      gap: 5px;
      font-family: var(--font-mono);
      font-size: 11px;
      font-weight: 500;
      padding: 3px 8px;
      border-radius: 999px;
      white-space: nowrap;
      font-variant-numeric: tabular-nums;
    }
    .ls-state-pill.compiled {
      color: var(--success-text);
      background-color: var(--success-soft);
      border: 1px solid var(--success-border);
    }
    .ls-state-pill.pending {
      color: var(--warning-text);
      background-color: var(--warning-soft);
      border: 1px solid var(--warning-border);
    }
    .ls-action-row {
      display: inline-flex;
      align-items: center;
      justify-content: flex-end;
      gap: 3px;
    }
    .ls-row-icon-btn {
      width: 28px;
      height: 28px;
      border-radius: 6px;
      border: 1px solid transparent;
      background: transparent;
      color: var(--text-muted);
      display: inline-flex;
      align-items: center;
      justify-content: center;
      cursor: pointer;
      transition: background-color 120ms ease, color 120ms ease;
    }
    .ls-row-icon-btn:hover {
      background-color: var(--bg-elevated-hover);
      color: var(--text-primary);
    }
    .ls-row-icon-btn.hover-danger:hover {
      background-color: var(--danger-soft);
      color: var(--danger-text);
    }
    .ls-row-icon-btn.hover-brand:hover {
      background-color: var(--brand-soft);
      color: var(--brand-text);
    }

    /* Empty State */
    .ls-empty {
      padding: 56px 24px;
      display: flex;
      flex-direction: column;
      align-items: center;
      justify-content: center;
      text-align: center;
      gap: 10px;
    }
    .ls-empty-icon {
      width: 48px;
      height: 48px;
      border-radius: 12px;
      background-color: var(--bg-elevated);
      border: 1px solid var(--border-strong);
      color: var(--text-muted);
      display: flex;
      align-items: center;
      justify-content: center;
    }
    .ls-empty-title {
      font-size: 14px;
      font-weight: 600;
      color: var(--text-primary);
    }
    .ls-empty-sub {
      font-size: 12.5px;
      color: var(--text-muted);
      max-width: 340px;
    }

    /* =====================================================================
       SPLIT STUDIO WORKSPACE (Resizable with Smooth Auto-Align)
       ===================================================================== */
    .ls-split {
      --split-pct: 46%;
      flex: 1;
      display: flex;
      overflow: hidden;
      min-height: 0;
      position: relative;
    }
    .ls-split.is-resizing {
      cursor: col-resize;
      user-select: none;
      -webkit-user-select: none;
    }
    .ls-split.is-resizing .ls-editor-pane,
    .ls-split.is-resizing .ls-pdf-pane {
      pointer-events: none;
    }
    .ls-editor-pane {
      flex: 0 0 var(--split-pct, 46%);
      width: var(--split-pct, 46%);
      min-width: 0;
      display: flex;
      flex-direction: column;
      background-color: var(--bg-surface);
      color: var(--text-primary);
      overflow: hidden;
    }
    .ls-split-resizer {
      position: relative;
      flex: 0 0 8px;
      margin: 0 -4px;
      z-index: 25;
      cursor: col-resize;
      touch-action: none;
      display: flex;
      align-items: center;
      justify-content: center;
      background: transparent;
      outline: none;
    }
    .ls-split-resizer::before {
      content: "";
      position: absolute;
      top: 0;
      bottom: 0;
      left: 50%;
      width: 1px;
      transform: translateX(-50%);
      background-color: var(--border-subtle);
      transition: background-color 140ms ease, width 140ms ease;
    }
    .ls-split-resizer::after {
      content: "";
      position: relative;
      width: 4px;
      height: 34px;
      border-radius: 999px;
      background-color: var(--border-strong);
      opacity: 0;
      transform: scaleY(0.75);
      transition: opacity 150ms ease, transform 150ms ease, background-color 150ms ease;
    }
    .ls-split-resizer:hover::before,
    .ls-split-resizer:focus-visible::before,
    .ls-split.is-resizing .ls-split-resizer::before {
      width: 2px;
      background-color: var(--brand-solid);
    }
    .ls-split-resizer:hover::after,
    .ls-split-resizer:focus-visible::after,
    .ls-split.is-resizing .ls-split-resizer::after {
      opacity: 1;
      transform: scaleY(1);
      background-color: var(--brand-solid);
    }
    .ls-split-resizer:focus-visible {
      outline: none;
    }
    .ls-split-tooltip {
      position: absolute;
      top: 50%;
      left: 50%;
      transform: translate(-50%, -50%);
      padding: 4px 10px;
      border-radius: 999px;
      background-color: var(--bg-toast);
      border: 1px solid var(--brand-border);
      color: var(--brand-text);
      font-family: var(--font-mono);
      font-size: 11px;
      font-weight: 600;
      font-variant-numeric: tabular-nums;
      white-space: nowrap;
      box-shadow: var(--shadow-md);
      pointer-events: none;
      z-index: 45;
      backdrop-filter: blur(8px);
    }
    .ls-pdf-pane {
      flex: 1 1 0%;
      min-width: 0;
      display: flex;
      flex-direction: column;
      background-color: var(--bg-pdf-canvas);
      position: relative;
      overflow: hidden;
    }

    /* Sub-toolbars (Tabs bar & PDF toolbar) */
    .ls-subbar {
      min-height: 38px;
      background-color: var(--bg-surface-alt);
      border-bottom: 1px solid var(--border-subtle);
      padding: 0 10px;
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 8px;
      flex-shrink: 0;
    }
    .ls-tabs-scroll {
      display: flex;
      align-items: flex-end;
      gap: 2px;
      overflow-x: auto;
      min-width: 0;
      flex: 1;
      height: 100%;
      padding-top: 5px;
    }
    .ls-tab {
      position: relative;
      display: inline-flex;
      align-items: center;
      gap: 6px;
      height: 32px;
      padding: 0 12px;
      border: 1px solid transparent;
      border-bottom: none;
      border-radius: 7px 7px 0 0;
      background: transparent;
      color: var(--text-muted);
      font-family: var(--font-mono);
      font-size: 11.5px;
      font-weight: 500;
      white-space: nowrap;
      flex-shrink: 0;
      cursor: pointer;
      transition: color 130ms ease, background-color 130ms ease;
    }
    .ls-tab:hover {
      color: var(--text-primary);
      background-color: var(--bg-elevated);
    }
    .ls-tab.is-active {
      color: var(--brand-text);
      background-color: var(--bg-surface);
      border-color: var(--border-subtle);
      font-weight: 600;
      box-shadow: inset 0 2px 0 var(--brand-solid);
    }
    .ls-tab.is-active::after {
      content: "";
      position: absolute;
      left: 0;
      right: 0;
      bottom: -1px;
      height: 2px;
      background-color: var(--bg-surface);
    }
    .ls-engine-chip {
      display: inline-flex;
      align-items: center;
      gap: 5px;
      font-family: var(--font-mono);
      font-size: 10.5px;
      font-weight: 500;
      color: var(--text-muted);
      white-space: nowrap;
      flex-shrink: 0;
      padding-right: 2px;
    }

    /* Conflict Banner & Error Drawer */
    .ls-banner-warn {
      background-color: var(--warning-bg);
      border-bottom: 1px solid var(--warning-border);
      box-shadow: inset 3px 0 0 var(--warning-solid);
      padding: 8px 12px;
      font-size: 12px;
      color: var(--text-primary);
      flex-shrink: 0;
      display: flex;
      flex-wrap: wrap;
      align-items: center;
      justify-content: space-between;
      gap: 8px;
    }
    .ls-drawer-err {
      background-color: var(--danger-bg);
      border-top: 1px solid var(--danger-border);
      box-shadow: inset 3px 0 0 var(--danger-solid);
      padding: 10px 12px;
      flex-shrink: 0;
    }
    .ls-drawer-err-head {
      display: flex;
      align-items: center;
      justify-content: space-between;
      font-size: 12px;
      font-weight: 600;
      color: var(--danger-text);
      margin-bottom: 6px;
    }
    .ls-drawer-err pre {
      margin: 0;
      font-family: var(--font-mono);
      font-size: 11.5px;
      line-height: 1.5;
      color: var(--danger-text);
      white-space: pre-wrap;
      max-height: 112px;
      overflow-y: auto;
      user-select: text;
    }

    /* Code Editor Area — Exact Fixed Metrics for Zero Drift + SyncTeX */
    .ls-editor-wrap {
      flex: 1;
      display: flex;
      overflow: hidden;
      position: relative;
      min-height: 0;
      background-color: var(--bg-surface);
    }
    .editor-metrics {
      font-family: var(--font-mono);
      font-size: 12.5px;
      line-height: 20px;
      tab-size: 2;
    }
    #lineNumbers {
      width: 46px;
      background-color: var(--bg-gutter);
      color: var(--text-muted);
      text-align: right;
      user-select: none;
      border-right: 1px solid var(--border-subtle);
      overflow: hidden;
      flex-shrink: 0;
      padding: 12px 10px 48px 0;
      white-space: pre;
      font-variant-numeric: tabular-nums;
    }
    .ls-code-stage {
      flex: 1;
      min-width: 0;
      position: relative;
      overflow: hidden;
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
      padding: 12px 48px 48px 14px;
      min-width: max-content;
      min-height: 100%;
    }
    #editorHighlightText {
      margin: 0;
      padding: 0;
      white-space: pre;
      color: transparent;
      font-weight: 400;
    }
    #latexCode {
      position: relative;
      z-index: 1;
      width: 100%;
      height: 100%;
      border: none;
      background: transparent;
      color: var(--text-primary);
      caret-color: var(--brand-text);
      resize: none;
      outline: none;
      padding: 12px 48px 48px 14px;
      white-space: pre;
      overflow: auto;
      font-weight: 400;
    }
    #latexCode::selection {
      background-color: var(--selection-bg);
    }

    @keyframes inverseLinePulse {
      0%   { background-color: var(--hl-band-peak); box-shadow: inset 3px 0 0 var(--hl-bar); }
      40%  { background-color: var(--hl-band); box-shadow: inset 3px 0 0 var(--hl-bar); }
      100% { background-color: transparent; box-shadow: inset 3px 0 0 transparent; }
    }
    @keyframes inverseWordPulse {
      0%   { background-color: var(--hl-word-peak); box-shadow: 0 0 0 2px var(--hl-bar); }
      40%  { background-color: var(--hl-word); box-shadow: 0 0 0 1px var(--hl-word); }
      100% { background-color: transparent; box-shadow: 0 0 0 0 transparent; }
    }
    .hl-band {
      position: absolute;
      left: 0;
      right: 0;
      background-color: var(--hl-band);
      box-shadow: inset 3px 0 0 var(--hl-bar);
      pointer-events: none;
    }
    .hl-band.fading { animation: inverseLinePulse 3.6s ease-out forwards; }
    .hl-word {
      border-radius: 3px;
      background-color: var(--hl-word);
      color: transparent;
    }
    .hl-word.fading { animation: inverseWordPulse 3.6s ease-out forwards; }

    /* Editor Footer */
    .ls-footer {
      height: 30px;
      background-color: var(--bg-surface-alt);
      border-top: 1px solid var(--border-subtle);
      padding: 0 12px;
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 8px;
      font-family: var(--font-mono);
      font-size: 11px;
      color: var(--text-muted);
      flex-shrink: 0;
    }
    .ls-footer-left {
      display: flex;
      align-items: center;
      gap: 10px;
      min-width: 0;
      font-variant-numeric: tabular-nums;
    }
    .ls-dirty-badge {
      color: var(--warning-text);
      font-family: var(--font-sans);
      font-weight: 600;
      white-space: nowrap;
    }
    .ls-sync-text {
      display: inline-flex;
      align-items: center;
      gap: 5px;
      font-family: var(--font-sans);
      font-size: 11px;
      font-weight: 500;
      color: var(--success-text);
      white-space: nowrap;
      overflow: hidden;
      text-overflow: ellipsis;
    }
    .ls-sync-text.is-warn { color: var(--warning-text); }

    /* =====================================================================
       PDF PREVIEW PANE (Architectural Drafting Desk Dot Grid)
       ===================================================================== */
    .ls-pdf-toolbar {
      min-height: 38px;
      padding: 4px 10px;
      flex-wrap: wrap;
      gap: 6px;
      align-items: center;
    }
    .ls-pdf-label {
      font-size: 11.5px;
      font-weight: 700;
      letter-spacing: 0.04em;
      text-transform: uppercase;
      color: var(--text-secondary);
      white-space: nowrap;
    }
    .ls-hint-pill {
      font-size: 11px;
      font-weight: 500;
      color: var(--info-text);
      background-color: var(--info-soft);
      border: 1px solid var(--info-border);
      padding: 2px 7px;
      border-radius: 999px;
      white-space: nowrap;
    }
    .ls-compile-time {
      font-family: var(--font-mono);
      font-size: 11px;
      font-weight: 500;
      color: var(--success-text);
      white-space: nowrap;
      font-variant-numeric: tabular-nums;
    }
    .ls-zoom-group {
      display: inline-flex;
      align-items: center;
      height: 28px;
      background-color: var(--bg-elevated);
      border: 1px solid var(--border-strong);
      border-radius: 7px;
      padding: 0 2px;
      gap: 1px;
    }
    .ls-zoom-btn {
      width: 24px;
      height: 24px;
      border: none;
      border-radius: 5px;
      background: transparent;
      color: var(--text-primary);
      font-size: 14px;
      font-weight: 600;
      display: inline-flex;
      align-items: center;
      justify-content: center;
      cursor: pointer;
      transition: background-color 120ms ease;
    }
    .ls-zoom-btn:hover { background-color: var(--bg-elevated-hover); }
    .ls-zoom-input {
      width: 36px;
      background: transparent;
      border: none;
      text-align: center;
      font-family: var(--font-mono);
      font-size: 11.5px;
      font-weight: 600;
      color: var(--text-primary);
      font-variant-numeric: tabular-nums;
    }
    .ls-zoom-unit {
      font-family: var(--font-mono);
      font-size: 10px;
      color: var(--text-muted);
      margin-right: 3px;
    }

    #compileProgressBar {
      height: 2px;
      width: 100%;
      background: transparent;
      overflow: hidden;
      flex-shrink: 0;
    }
    #compileProgressLine {
      height: 100%;
      width: 45%;
      background: linear-gradient(90deg, transparent, var(--brand-solid), transparent);
      animation: lsProgress 1.1s ease-in-out infinite;
    }
    @keyframes lsProgress {
      0% { transform: translateX(-100%); }
      100% { transform: translateX(300%); }
    }

    #pagesViewport {
      flex: 1;
      overflow-y: auto;
      overflow-x: auto;
      scroll-behavior: auto;
      overflow-anchor: none;
      padding: 24px 20px 36px 20px;
      display: flex;
      flex-direction: column;
      align-items: stretch;
      gap: 24px;
      min-height: 0;
      background-color: var(--bg-pdf-canvas);
      background-image: radial-gradient(var(--bg-pdf-dot) 1px, transparent 1px);
      background-size: 18px 18px;
    }
    .pdf-page-container {
      display: flex;
      flex-direction: column;
      align-items: center;
      width: max-content;
      min-width: 100%;
      margin: 0 auto;
    }
    .a4-sheet-shadow {
      box-shadow: var(--shadow-sheet);
      border-radius: 3px;
    }
    .ls-page-caption {
      font-family: var(--font-mono);
      font-size: 11px;
      color: var(--text-muted);
      margin-top: 8px;
      user-select: none;
      font-variant-numeric: tabular-nums;
    }
    .ls-pdf-msg {
      color: var(--text-muted);
      font-size: 12.5px;
      padding: 64px 24px;
      text-align: center;
    }
    .ls-pdf-msg.warn { color: var(--warning-text); }
    .ls-pdf-msg.err { color: var(--danger-text); }

    /* Live Compiling Floating Pill */
    #liveCompilingPill {
      position: absolute;
      bottom: 20px;
      right: 22px;
      z-index: 40;
      background-color: var(--bg-toast);
      border: 1px solid var(--brand-border);
      color: var(--brand-text);
      padding: 7px 14px;
      border-radius: 999px;
      box-shadow: var(--shadow-md);
      font-family: var(--font-mono);
      font-size: 11.5px;
      font-weight: 500;
      align-items: center;
      gap: 8px;
      backdrop-filter: blur(10px);
      pointer-events: none;
    }
    .ls-spinner {
      width: 14px;
      height: 14px;
      animation: lsSpin 0.8s linear infinite;
      flex-shrink: 0;
    }
    @keyframes lsSpin {
      to { transform: rotate(360deg); }
    }

    /* PDF.js Native TextLayer Styling — Fixed Touchpad & Margin Jump Selection */
    #pagesViewport,
    .pdf-page-container,
    .page-wrapper {
      user-select: none;
      -webkit-user-select: none;
    }
    .textLayer {
      position: absolute;
      text-align: initial;
      inset: 0;
      overflow: clip;
      opacity: 1;
      line-height: 1.0;
      text-size-adjust: none;
      -webkit-text-size-adjust: none;
      forced-color-adjust: none;
      transform-origin: 0 0;
      z-index: 2;
      user-select: text;
      -webkit-user-select: text;
    }
    .textLayer > :is(span, br) {
      color: transparent !important;
      position: absolute;
      white-space: pre;
      cursor: text !important;
      line-height: 1.0;
      transform-origin: 0% 0%;
    }
    .textLayer ::selection {
      background: var(--pdf-selection) !important;
      color: transparent !important;
    }
    .textLayer ::-moz-selection {
      background: var(--pdf-selection) !important;
      color: transparent !important;
    }
    .textLayer br::selection,
    .textLayer br::-moz-selection {
      background: transparent !important;
    }
    .textLayer .endOfContent {
      display: block;
      position: absolute;
      inset: 100% 0 0;
      z-index: -1;
      cursor: default;
      user-select: none;
      -webkit-user-select: none;
      pointer-events: none;
    }
    .textLayer.selecting .endOfContent,
    .textLayer .endOfContent.active {
      top: 0;
    }

    /* =====================================================================
       OVERLEAF-STYLE COLLAPSIBLE FILE TREE SIDEBAR & ASSET PREVIEW
       ===================================================================== */
    .ls-editor-body {
      flex: 1;
      display: flex;
      min-height: 0;
      min-width: 0;
      overflow: hidden;
      position: relative;
    }
    .ls-editor-main {
      flex: 1;
      min-width: 0;
      display: flex;
      flex-direction: column;
      overflow: hidden;
      position: relative;
    }
    .ls-tree-sidebar {
      width: 210px;
      flex: 0 0 210px;
      display: flex;
      flex-direction: column;
      background-color: var(--bg-surface-alt);
      border-right: 1px solid var(--border-subtle);
      min-height: 0;
      overflow: hidden;
      position: relative;
      transition: background-color 140ms ease, border-color 140ms ease;
    }
    .ls-tree-sidebar.is-drop-active {
      background-color: var(--brand-soft);
      outline: 2px dashed var(--brand-solid);
      outline-offset: -3px;
    }
    .ls-tree-head {
      height: 34px;
      padding: 0 6px 0 10px;
      border-bottom: 1px solid var(--border-subtle);
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 4px;
      flex-shrink: 0;
    }
    .ls-tree-label {
      font-family: var(--font-mono);
      font-size: 10.5px;
      font-weight: 700;
      letter-spacing: 0.06em;
      text-transform: uppercase;
      color: var(--text-muted);
      white-space: nowrap;
    }
    .ls-tree-tools {
      display: inline-flex;
      align-items: center;
      gap: 1px;
    }
    .ls-tree-tool-btn {
      width: 24px;
      height: 24px;
      border: none;
      border-radius: 5px;
      background: transparent;
      color: var(--text-secondary);
      display: inline-flex;
      align-items: center;
      justify-content: center;
      cursor: pointer;
      transition: background-color 120ms ease, color 120ms ease;
    }
    .ls-tree-tool-btn:hover {
      background-color: var(--bg-elevated-hover);
      color: var(--brand-text);
    }
    .ls-tree-list {
      flex: 1;
      overflow-y: auto;
      overflow-x: hidden;
      padding: 6px 4px 16px 4px;
      min-height: 0;
    }
    .ls-tree-row {
      display: flex;
      align-items: center;
      gap: 5px;
      height: 27px;
      padding-right: 4px;
      border-radius: 6px;
      border: 1px solid transparent;
      font-family: var(--font-sans);
      font-size: 12px;
      color: var(--text-secondary);
      cursor: pointer;
      position: relative;
      user-select: none;
      transition: background-color 110ms ease, color 110ms ease, border-color 110ms ease;
    }
    .ls-tree-row:hover {
      background-color: var(--bg-elevated);
      color: var(--text-primary);
    }
    .ls-tree-row.is-active {
      background-color: var(--brand-soft);
      color: var(--brand-text);
      font-weight: 600;
    }
    .ls-tree-row.is-selected-dir {
      background-color: var(--brand-soft);
      border-color: var(--brand-border);
      color: var(--text-primary);
    }
    .ls-tree-row.is-dragging {
      opacity: 0.45;
    }
    .ls-tree-row.is-drop-target {
      background-color: var(--brand-soft);
      border: 1px dashed var(--brand-solid);
      color: var(--brand-text);
    }
    .ls-tree-row-name {
      flex: 1;
      min-width: 0;
      overflow: hidden;
      text-overflow: ellipsis;
      white-space: nowrap;
      font-family: var(--font-mono);
      font-size: 11.5px;
    }
    .ls-tree-row-actions {
      display: none;
      align-items: center;
      gap: 1px;
      flex-shrink: 0;
    }
    .ls-tree-row:hover .ls-tree-row-actions,
    .ls-tree-row:focus-within .ls-tree-row-actions {
      display: inline-flex;
    }
    .ls-tree-act-btn {
      width: 20px;
      height: 20px;
      border: none;
      border-radius: 4px;
      background: transparent;
      color: var(--text-muted);
      display: inline-flex;
      align-items: center;
      justify-content: center;
      cursor: pointer;
      padding: 0;
    }
    .ls-tree-act-btn:hover {
      background-color: var(--bg-elevated-hover);
      color: var(--text-primary);
    }
    .ls-tree-act-btn.danger:hover {
      background-color: var(--danger-soft);
      color: var(--danger-text);
    }
    .ls-tree-chevron {
      width: 14px;
      height: 14px;
      display: inline-flex;
      align-items: center;
      justify-content: center;
      color: var(--text-muted);
      flex-shrink: 0;
      transition: transform 130ms ease;
    }
    .ls-tree-chevron.is-open { transform: rotate(90deg); }
    .ls-tree-empty-hint {
      padding: 6px 8px 6px 26px;
      font-size: 11px;
      color: var(--text-muted);
      font-style: italic;
    }

    /* Right-Click Context Menu for Project File Tree */
    .ls-ctx-menu {
      position: fixed;
      min-width: 196px;
      max-width: 240px;
      background-color: var(--bg-surface);
      border: 1px solid var(--border-strong);
      border-radius: 10px;
      padding: 5px;
      box-shadow: var(--shadow-lg);
      z-index: 95;
      animation: lsPopIn 100ms ease-out;
    }
    .ls-ctx-head {
      padding: 5px 9px 6px 9px;
      font-family: var(--font-mono);
      font-size: 10.5px;
      font-weight: 600;
      color: var(--text-muted);
      border-bottom: 1px solid var(--border-subtle);
      margin-bottom: 4px;
      overflow: hidden;
      text-overflow: ellipsis;
      white-space: nowrap;
    }
    .ls-ctx-item {
      width: 100%;
      display: flex;
      align-items: center;
      gap: 8px;
      padding: 6px 9px;
      border: none;
      border-radius: 6px;
      background: transparent;
      color: var(--text-primary);
      font-family: var(--font-sans);
      font-size: 12px;
      font-weight: 500;
      text-align: left;
      cursor: pointer;
      transition: background-color 110ms ease, color 110ms ease;
    }
    .ls-ctx-item:hover {
      background-color: var(--bg-elevated-hover);
      color: var(--brand-text);
    }
    .ls-ctx-item.is-danger {
      color: var(--danger-text);
    }
    .ls-ctx-item.is-danger:hover {
      background-color: var(--danger-soft);
      color: var(--danger-text);
    }
    .ls-ctx-item svg {
      flex-shrink: 0;
      opacity: 0.85;
    }
    .ls-ctx-sep {
      height: 1px;
      background-color: var(--border-subtle);
      margin: 4px 4px;
    }
    .ls-tree-toggle-btn {
      width: 26px;
      height: 26px;
      border: 1px solid transparent;
      border-radius: 6px;
      background: transparent;
      color: var(--text-secondary);
      display: inline-flex;
      align-items: center;
      justify-content: center;
      cursor: pointer;
      flex-shrink: 0;
      transition: background-color 120ms ease, color 120ms ease, border-color 120ms ease;
    }
    .ls-tree-toggle-btn:hover {
      background-color: var(--bg-elevated);
      color: var(--text-primary);
    }
    .ls-tree-toggle-btn.is-open {
      background-color: var(--brand-soft);
      border-color: var(--brand-border);
      color: var(--brand-text);
    }

    /* In-Pane Image / Figure Asset Preview */
    .ls-asset-preview {
      position: absolute;
      inset: 0;
      z-index: 10;
      background-color: var(--bg-surface);
      display: flex;
      flex-direction: column;
      overflow: hidden;
    }
    .ls-asset-bar {
      padding: 8px 12px;
      background-color: var(--bg-surface-alt);
      border-bottom: 1px solid var(--border-subtle);
      display: flex;
      flex-wrap: wrap;
      align-items: center;
      justify-content: space-between;
      gap: 8px;
      flex-shrink: 0;
    }
    .ls-asset-meta {
      display: flex;
      flex-direction: column;
      min-width: 0;
    }
    .ls-asset-path {
      font-family: var(--font-mono);
      font-size: 12px;
      font-weight: 600;
      color: var(--text-primary);
      overflow: hidden;
      text-overflow: ellipsis;
      white-space: nowrap;
    }
    .ls-asset-info {
      font-family: var(--font-mono);
      font-size: 10.5px;
      color: var(--text-muted);
    }
    .ls-asset-stage {
      flex: 1;
      overflow: auto;
      display: flex;
      align-items: center;
      justify-content: center;
      padding: 20px;
      background-color: var(--bg-pdf-canvas);
      background-image: radial-gradient(var(--bg-pdf-dot) 1px, transparent 1px);
      background-size: 16px 16px;
    }
    .ls-asset-stage img {
      max-width: 100%;
      max-height: 100%;
      object-fit: contain;
      border-radius: 6px;
      box-shadow: var(--shadow-md);
      background-color: #ffffff;
    }
    @media (max-width: 780px) {
      .ls-tree-sidebar {
        position: absolute;
        left: 0;
        top: 0;
        bottom: 0;
        z-index: 30;
        box-shadow: var(--shadow-lg);
      }
    }

    /* =====================================================================
       TOAST NOTIFICATION
       ===================================================================== */
    #toastNotification {
      position: fixed;
      top: 56px;
      right: 16px;
      z-index: 70;
      transform: translateY(-20px);
      opacity: 0;
      pointer-events: none;
      transition: transform 220ms cubic-bezier(0.2, 0.8, 0.2, 1), opacity 220ms ease;
    }
    #toastNotification.is-visible {
      transform: translateY(0);
      opacity: 1;
      pointer-events: auto;
    }
    .ls-toast-card {
      background-color: var(--bg-toast);
      border: 1px solid var(--success-border);
      box-shadow: inset 3px 0 0 var(--success-text), var(--shadow-lg);
      border-radius: 10px;
      padding: 10px 12px;
      display: flex;
      align-items: center;
      gap: 10px;
      max-width: min(380px, 92vw);
      backdrop-filter: blur(10px);
    }
    .ls-toast-icon {
      width: 28px;
      height: 28px;
      border-radius: 999px;
      background-color: var(--success-soft);
      color: var(--success-text);
      display: flex;
      align-items: center;
      justify-content: center;
      flex-shrink: 0;
      font-weight: 700;
      font-size: 13px;
    }
    .ls-toast-title {
      font-size: 12.5px;
      font-weight: 600;
      color: var(--text-primary);
      line-height: 1.3;
    }
    .ls-toast-msg {
      font-family: var(--font-mono);
      font-size: 11px;
      color: var(--text-muted);
      overflow: hidden;
      text-overflow: ellipsis;
      white-space: nowrap;
      max-width: 220px;
      margin-top: 1px;
    }

    /* =====================================================================
       MODALS
       ===================================================================== */
    .ls-modal-backdrop {
      position: fixed;
      inset: 0;
      background-color: var(--bg-overlay);
      backdrop-filter: blur(4px);
      z-index: 80;
      align-items: center;
      justify-content: center;
      padding: 16px;
    }
    .ls-modal-card {
      background-color: var(--bg-surface);
      border: 1px solid var(--border-strong);
      border-radius: 14px;
      width: 100%;
      max-width: 440px;
      padding: 22px;
      box-shadow: var(--shadow-lg);
      display: flex;
      flex-direction: column;
      gap: 18px;
      animation: lsPopIn 150ms cubic-bezier(0.16, 1, 0.3, 1);
    }
    .ls-modal-card.is-danger {
      border-color: var(--danger-border);
    }
    @keyframes lsPopIn {
      from { opacity: 0; transform: translateY(4px) scale(0.98); }
      to { opacity: 1; transform: translateY(0) scale(1); }
    }
    .ls-modal-head {
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 12px;
    }
    .ls-modal-title {
      margin: 0;
      font-size: 15px;
      font-weight: 700;
      color: var(--text-primary);
      display: flex;
      align-items: center;
      gap: 9px;
    }
    .ls-modal-title.danger { color: var(--danger-text); }
    .ls-modal-badge {
      width: 30px;
      height: 30px;
      border-radius: 8px;
      display: inline-flex;
      align-items: center;
      justify-content: center;
      background-color: var(--brand-soft);
      color: var(--brand-text);
      flex-shrink: 0;
    }
    .ls-modal-badge.danger {
      background-color: var(--danger-soft);
      color: var(--danger-text);
    }
    .ls-label {
      display: block;
      font-size: 12px;
      font-weight: 600;
      color: var(--text-primary);
      margin-bottom: 6px;
    }
    .ls-help {
      margin: 6px 0 0 0;
      font-size: 11.5px;
      color: var(--text-muted);
      line-height: 1.45;
    }
    .ls-danger-note {
      margin: 10px 0 0 0;
      padding: 10px 12px;
      border-radius: 8px;
      font-size: 12px;
      line-height: 1.45;
      color: var(--danger-text);
      background-color: var(--danger-soft);
      border: 1px solid var(--danger-border);
    }
    .ls-modal-foot {
      display: flex;
      align-items: center;
      justify-content: flex-end;
      gap: 8px;
      padding-top: 4px;
    }

    /* =====================================================================
       COLLABORATION & CLOUD SYNC UI (Minimal, Accessible, Theme-Safe)
       ===================================================================== */
    .ls-presence-strip {
      display: inline-flex;
      align-items: center;
      gap: 3px;
      margin-right: 2px;
    }
    .ls-presence-avatar {
      width: 24px;
      height: 24px;
      border-radius: 999px;
      background-color: var(--brand-soft);
      border: 1.5px solid var(--brand-border);
      color: var(--brand-text);
      font-size: 10.5px;
      font-weight: 700;
      display: inline-flex;
      align-items: center;
      justify-content: center;
      text-transform: uppercase;
      user-select: none;
    }
    .ls-viewer-badge {
      display: inline-flex;
      align-items: center;
      gap: 5px;
      font-size: 11px;
      font-weight: 600;
      padding: 3px 8px;
      border-radius: 999px;
      background-color: var(--warning-soft);
      border: 1px solid var(--warning-border);
      color: var(--warning-text);
    }
    .ls-auth-tabs {
      display: grid;
      grid-template-columns: 1fr 1fr;
      gap: 4px;
      padding: 4px;
      border-radius: 10px;
      background-color: var(--bg-surface-alt);
      border: 1px solid var(--border-subtle);
    }
    .ls-auth-tab {
      border: 1px solid transparent;
      border-radius: 7px;
      padding: 7px 12px;
      font-size: 12.5px;
      font-weight: 600;
      background: transparent;
      color: var(--text-secondary);
      cursor: pointer;
      transition: background-color 0.15s ease, color 0.15s ease, border-color 0.15s ease, box-shadow 0.15s ease;
    }
    .ls-auth-tab:hover {
      color: var(--text-primary);
    }
    .ls-auth-tab.is-active {
      background-color: var(--bg-elevated);
      color: var(--text-primary);
      border-color: var(--border-strong);
      box-shadow: 0 1px 3px rgba(0, 0, 0, 0.08);
    }
    .ls-pw-wrap {
      position: relative;
      display: flex;
      align-items: center;
    }
    .ls-pw-wrap .ls-input {
      padding-right: 40px;
    }
    .ls-pw-toggle {
      position: absolute;
      right: 6px;
      width: 28px;
      height: 28px;
      border: 0;
      border-radius: 6px;
      background: transparent;
      color: var(--text-muted);
      cursor: pointer;
      display: inline-flex;
      align-items: center;
      justify-content: center;
    }
    .ls-pw-toggle:hover {
      color: var(--text-primary);
      background-color: var(--bg-elevated-hover);
    }
    .ls-modal-err {
      margin: 0;
      padding: 9px 12px;
      border-radius: 8px;
      font-size: 12.5px;
      line-height: 1.4;
      color: var(--danger-text);
      background-color: var(--danger-soft);
      border: 1px solid var(--danger-border);
      display: flex;
      align-items: flex-start;
      gap: 7px;
    }
    .ls-collab-list {
      display: flex;
      flex-direction: column;
      gap: 6px;
      max-height: 190px;
      overflow-y: auto;
    }
    .ls-collab-row {
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 8px;
      padding: 7px 10px;
      border-radius: 8px;
      background-color: var(--bg-surface-alt);
      border: 1px solid var(--border-subtle);
      font-size: 12.5px;
    }
    .ls-collab-user {
      display: inline-flex;
      align-items: center;
      gap: 8px;
      min-width: 0;
      font-weight: 500;
      color: var(--text-primary);
    }
    .ls-collab-actions {
      display: inline-flex;
      align-items: center;
      gap: 6px;
      flex-shrink: 0;
    }
    .ls-cloud-role-pill {
      font-size: 10.5px;
      font-weight: 600;
      padding: 2px 7px;
      border-radius: 999px;
      background-color: var(--brand-soft);
      border: 1px solid var(--brand-border);
      color: var(--brand-text);
      margin-left: 6px;
    }
    .ls-cloud-row-box {
      display: flex;
      align-items: center;
      gap: 6px;
    }

    /* =====================================================================
       RESPONSIVE BREAKPOINTS (Auxiliary Side Panel & Full Browser)
       ===================================================================== */
    .hide-sm { display: inline-flex; }
    .hide-md { display: inline-flex; }
    .hide-lg { display: none; }
    .hide-xl { display: none; }

    @media (max-width: 900px) {
      .hide-md { display: none !important; }
      .ls-switcher-title { max-width: 120px; }
    }
    @media (max-width: 680px) {
      .hide-sm { display: none !important; }
      .ls-divider { display: none; }
      .ls-studio-header { padding: 6px 8px; gap: 5px; }
      #pagesViewport { padding: 14px 10px 28px 10px; }
    }
    @media (min-width: 1060px) {
      .hide-lg { display: inline-flex; }
    }
    @media (min-width: 1240px) {
      .hide-xl { display: inline-flex; }
    }

    /* Reduced Motion (WCAG 2.3.3) */
    @media (prefers-reduced-motion: reduce) {
      *, *::before, *::after {
        animation-duration: 0.01ms !important;
        animation-iteration-count: 1 !important;
        transition-duration: 0.01ms !important;
      }
      .ls-pulse { animation: none !important; }
      #compileProgressLine { width: 100%; animation: none !important; }
    }

    /* Screen-reader only helper */
    .sr-only {
      position: absolute;
      width: 1px;
      height: 1px;
      padding: 0;
      margin: -1px;
      overflow: hidden;
      clip: rect(0, 0, 0, 0);
      white-space: nowrap;
      border-width: 0;
    }
  </style>
</head>
<body>
  <div class="ls-shell">

    <!-- Top Toast Notification -->
    <div id="toastNotification" role="status" aria-live="polite" aria-atomic="true">
      <div class="ls-toast-card">
        <div id="toastIcon" class="ls-toast-icon" aria-hidden="true">&#10003;</div>
        <div style="min-width:0; flex:1;">
          <div id="toastTitle" class="ls-toast-title">Saved to Downloads Folder!</div>
          <div id="toastMsg" class="ls-toast-msg">Downloads Folder</div>
        </div>
        <button id="toastExplorerBtn" onclick="openInExplorer()" class="ls-btn ls-btn-primary ls-btn-sm">
          <svg width="13" height="13" fill="none" stroke="currentColor" stroke-width="2" viewBox="0 0 24 24" aria-hidden="true"><path stroke-linecap="round" stroke-linejoin="round" d="M5 19a2 2 0 01-2-2V7a2 2 0 012-2h4l2 2h4a2 2 0 012 2v1M5 19h14a2 2 0 002-2v-5a2 2 0 00-2-2H9a2 2 0 00-2 2v5a2 2 0 01-2 2z"/></svg>
          <span>Open</span>
        </button>
      </div>
    </div>

    <!-- VIEW 1: Overleaf-style Projects Dashboard View -->
    <div id="projectsDashboardView" class="ls-view hidden">
      <header class="ls-header">
        <div class="ls-brand">
          <div class="ls-logo" aria-hidden="true">
            <svg width="17" height="17" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round">
              <path d="M18 4H6l7 8-7 8h12"/>
            </svg>
          </div>
          <div>
            <div style="display:flex; align-items:center; gap:7px;">
              <span class="ls-brand-title">LaTeX Studio</span>
              <span class="ls-brand-badge hide-sm">Overleaf Companion</span>
            </div>
            <div class="ls-brand-sub hide-sm">Tectonic XeTeX &bull; Disk-Sync Protected</div>
          </div>
        </div>

        <div class="ls-dash-search-wrap">
          <svg class="ls-dash-search-icon" width="14" height="14" fill="none" stroke="currentColor" stroke-width="2" viewBox="0 0 24 24" aria-hidden="true"><path stroke-linecap="round" stroke-linejoin="round" d="M21 21l-6-6m2-5a7 7 0 11-14 0 7 7 0 0114 0z"/></svg>
          <label for="projectSearchInput" class="sr-only">Search projects</label>
          <input type="text" id="projectSearchInput" oninput="onSearchProjects(this.value)" placeholder="Search projects, class, or path..." class="ls-input ls-search-input" />
        </div>

        <div class="ls-header-group">
          <button onclick="openAuthModal()" class="ls-btn ls-btn-surface" title="Cloud account (username & password)" aria-label="Sign in or manage cloud account">
            <svg width="13" height="13" fill="none" stroke="currentColor" stroke-width="2" viewBox="0 0 24 24" aria-hidden="true"><path stroke-linecap="round" stroke-linejoin="round" d="M16 7a4 4 0 11-8 0 4 4 0 018 0zM12 14a7 7 0 00-7 7h14a7 7 0 00-7-7z"/></svg>
            <span class="ls-account-pill-label">Sign In</span>
          </button>

          <button onclick="toggleTheme()" class="ls-btn ls-btn-surface ls-btn-icon ls-theme-btn" aria-label="Switch color theme" title="Toggle Dark / Light theme" aria-pressed="true">
            <svg class="icon-sun" width="15" height="15" fill="none" stroke="currentColor" stroke-width="2" viewBox="0 0 24 24" aria-hidden="true"><circle cx="12" cy="12" r="4"/><path stroke-linecap="round" d="M12 2v2m0 16v2M4.93 4.93l1.41 1.41m11.32 11.32l1.41 1.41M2 12h2m16 0h2M4.93 19.07l1.41-1.41m11.32-11.32l1.41-1.41"/></svg>
            <svg class="icon-moon" width="15" height="15" fill="none" stroke="currentColor" stroke-width="2" viewBox="0 0 24 24" aria-hidden="true"><path stroke-linecap="round" stroke-linejoin="round" d="M21 12.79A9 9 0 1111.21 3 7 7 0 0021 12.79z"/></svg>
          </button>

          <button onclick="refreshProjectsDashboard()" class="ls-btn ls-btn-surface ls-btn-icon" aria-label="Refresh projects list" title="Refresh projects">
            <svg width="14" height="14" fill="none" stroke="currentColor" stroke-width="2" viewBox="0 0 24 24" aria-hidden="true"><path stroke-linecap="round" stroke-linejoin="round" d="M4 4v5h.582m15.356 2A8.001 8.001 0 004.582 9m0 0H9m11 11v-5h-.581m0 0a8.003 8.003 0 01-15.357-2m15.357 2H15"/></svg>
          </button>

          <button onclick="openNewProjectModal()" class="ls-btn ls-btn-primary">
            <svg width="13" height="13" fill="none" stroke="currentColor" stroke-width="2.5" viewBox="0 0 24 24" aria-hidden="true"><path stroke-linecap="round" stroke-linejoin="round" d="M12 4v16m8-8H4"/></svg>
            <span>New Project</span>
          </button>

          <button id="dashReturnToEditorBtn" onclick="returnToEditor()" class="ls-btn ls-btn-soft-brand hidden">
            <span>Editor</span>
            <svg width="13" height="13" fill="none" stroke="currentColor" stroke-width="2" viewBox="0 0 24 24" aria-hidden="true"><path stroke-linecap="round" stroke-linejoin="round" d="M14 5l7 7m0 0l-7 7m7-7H3"/></svg>
          </button>
        </div>
      </header>

      <main class="ls-dash-scroll">
        <div class="ls-dash-inner">
          <div class="ls-dash-hero">
            <div>
              <h1 class="ls-dash-title">
                <span>All Projects</span>
                <span id="dashProjectCountBadge" class="ls-count-badge">0</span>
              </h1>
              <p class="ls-dash-subtitle">
                Discovered workspaces: <code id="dashProjectsRootLabel" class="ls-dash-root-code">__PROJECTS_ROOT_LABEL__</code>
              </p>
            </div>

            <div class="ls-backend-chip" role="status" aria-live="polite">
              <span id="dashBackendDot" class="ls-dot ls-dot-success" aria-hidden="true"></span>
              <span id="dashBackendLabel">Backend Connected</span>
            </div>
          </div>

          <div class="ls-card">
            <table class="ls-table">
              <thead>
                <tr>
                  <th scope="col">Project Title</th>
                  <th scope="col">Class</th>
                  <th scope="col">Status / Pages</th>
                  <th scope="col">Last Modified</th>
                  <th scope="col" style="text-align:right;">Actions</th>
                </tr>
              </thead>
              <tbody id="projectsTableBody"></tbody>
            </table>

            <div id="projectsEmptyState" class="ls-empty hidden">
              <div class="ls-empty-icon" aria-hidden="true">
                <svg width="22" height="22" fill="none" stroke="currentColor" stroke-width="1.8" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" d="M3 7v10a2 2 0 002 2h14a2 2 0 002-2V9a2 2 0 00-2-2h-6l-2-2H5a2 2 0 00-2 2z"/></svg>
              </div>
              <div class="ls-empty-title">No projects found</div>
              <div class="ls-empty-sub">Try searching with another keyword or create a fresh IEEE, report, or blank LaTeX project.</div>
              <button onclick="openNewProjectModal()" class="ls-btn ls-btn-primary ls-btn-lg" style="margin-top:6px;">
                <svg width="14" height="14" fill="none" stroke="currentColor" stroke-width="2.5" viewBox="0 0 24 24" aria-hidden="true"><path stroke-linecap="round" stroke-linejoin="round" d="M12 4v16m8-8H4"/></svg>
                <span>Create New Project</span>
              </button>
            </div>
          </div>
        </div>
      </main>
    </div>

    <!-- VIEW 2: Overleaf-style Split Studio Editor View -->
    <div id="studioView" class="ls-view">
      <header class="ls-header ls-studio-header">
        <!-- Left Group: Navigation & Active Project -->
        <div class="ls-header-group">
          <button onclick="showProjectsDashboard()" class="ls-btn ls-btn-ghost" title="View all projects in dashboard" aria-label="Back to projects dashboard">
            <svg width="13" height="13" fill="none" stroke="currentColor" stroke-width="2.2" viewBox="0 0 24 24" aria-hidden="true"><path stroke-linecap="round" stroke-linejoin="round" d="M10 19l-7-7m0 0l7-7m-7 7h18"/></svg>
            <span class="hide-sm">Projects</span>
          </button>

          <!-- Current Project Name with Quick Switcher & Rename -->
          <div class="ls-switcher">
            <button id="projectSwitcherBtn" onclick="toggleProjectSwitcher(event)" class="ls-switcher-trigger" title="Click to switch project quickly" aria-haspopup="menu" aria-expanded="false" aria-controls="projectSwitcherMenu">
              <svg width="13" height="13" fill="none" stroke="currentColor" stroke-width="2" viewBox="0 0 24 24" style="color:var(--brand-text); flex-shrink:0;" aria-hidden="true"><path stroke-linecap="round" stroke-linejoin="round" d="M3 7v10a2 2 0 002 2h14a2 2 0 002-2V9a2 2 0 00-2-2h-6l-2-2H5a2 2 0 00-2 2z"/></svg>
              <span id="studioProjectTitle" class="ls-switcher-title"></span>
              <svg width="12" height="12" fill="none" stroke="currentColor" stroke-width="2.2" viewBox="0 0 24 24" style="color:var(--text-muted); flex-shrink:0;" aria-hidden="true"><path stroke-linecap="round" stroke-linejoin="round" d="M19 9l-7 7-7-7"/></svg>
            </button>
            <button onclick="triggerRenameFromHeader()" class="ls-btn ls-btn-icon-sm" style="color:var(--text-muted);" title="Rename this project" aria-label="Rename current project">
              <svg width="12" height="12" fill="none" stroke="currentColor" stroke-width="2" viewBox="0 0 24 24" aria-hidden="true"><path stroke-linecap="round" stroke-linejoin="round" d="M15.232 5.232l3.536 3.536m-2.036-5.036a2.5 2.5 0 113.536 3.536L6.5 21.036H3v-3.572L16.732 3.732z"/></svg>
            </button>

            <div id="projectSwitcherMenu" role="menu" class="ls-switcher-menu hidden">
              <div class="ls-switcher-head">
                <span>Switch Project</span>
                <button onclick="showProjectsDashboard()" class="ls-switcher-link">Manage All</button>
              </div>
              <div id="projectSwitcherList" class="ls-switcher-list"></div>
            </div>
          </div>

          <button onclick="openNewProjectModal()" class="ls-btn ls-btn-ghost" title="Create another project" aria-label="Create new project">
            <svg width="12" height="12" fill="none" stroke="currentColor" stroke-width="2.5" viewBox="0 0 24 24" style="color:var(--brand-text);" aria-hidden="true"><path stroke-linecap="round" stroke-linejoin="round" d="M12 4v16m8-8H4"/></svg>
            <span class="hide-md">New</span>
          </button>

          <span id="currentFileNameBadge" class="ls-file-pill hide-lg">main.tex</span>
          <span id="viewerOnlyBadge" class="ls-viewer-badge hidden" role="status" aria-live="polite">View Only</span>
        </div>

        <!-- Right Group: Status, Preferences, Primary Compile, Exports -->
        <div class="ls-header-group">
          <div id="presenceStrip" class="ls-presence-strip hidden" aria-label="Active collaborators"></div>

          <button id="shareCollabBtn" onclick="openShareModal()" class="ls-btn ls-btn-surface" title="Share & collaborate by username" aria-label="Share project and manage collaborators">
            <svg width="13" height="13" fill="none" stroke="currentColor" stroke-width="2" viewBox="0 0 24 24" aria-hidden="true"><path stroke-linecap="round" stroke-linejoin="round" d="M17 20h5v-2a3 3 0 00-5.356-1.857M17 20H7m10 0v-2c0-.656-.126-1.283-.356-1.857M7 20H2v-2a3 3 0 015.356-1.857M7 20v-2c0-.656-.126-1.283.356-1.857m0 0a5.002 5.002 0 019.288 0M15 7a3 3 0 11-6 0 3 3 0 016 0z"/></svg>
            <span id="shareCloudDot" class="ls-dot ls-dot-muted" aria-hidden="true"></span>
            <span class="hide-md">Share</span>
          </button>

          <button id="accountPillBtn" onclick="openAuthModal()" class="ls-btn ls-btn-ghost" title="Cloud account (username & password)" aria-label="Sign in or manage cloud account">
            <span id="accountPillLabel" class="ls-account-pill-label">Sign In</span>
          </button>

          <div id="statusBadge" class="ls-status sr-only" role="status" aria-live="polite">
            <span id="statusDot" class="ls-dot ls-dot-success" aria-hidden="true"></span>
            <span id="statusText">Ready</span>
          </div>

          <button id="autoCompileToggleBtn" onclick="toggleAutoCompile()" class="ls-live-toggle" aria-pressed="true" title="Toggle automatic compilation on edit">
            <span id="autoCompileDot" class="ls-dot ls-dot-success" aria-hidden="true"></span>
            <span id="autoCompileLabel">Live: ON</span>
          </button>

          <button onclick="toggleTheme()" class="ls-btn ls-btn-surface ls-btn-icon ls-theme-btn" aria-label="Switch color theme" title="Toggle Dark / Light theme" aria-pressed="true">
            <svg class="icon-sun" width="14" height="14" fill="none" stroke="currentColor" stroke-width="2" viewBox="0 0 24 24" aria-hidden="true"><circle cx="12" cy="12" r="4"/><path stroke-linecap="round" d="M12 2v2m0 16v2M4.93 4.93l1.41 1.41m11.32 11.32l1.41 1.41M2 12h2m16 0h2M4.93 19.07l1.41-1.41m11.32-11.32l1.41-1.41"/></svg>
            <svg class="icon-moon" width="14" height="14" fill="none" stroke="currentColor" stroke-width="2" viewBox="0 0 24 24" aria-hidden="true"><path stroke-linecap="round" stroke-linejoin="round" d="M21 12.79A9 9 0 1111.21 3 7 7 0 0021 12.79z"/></svg>
          </button>

          <span class="ls-divider" aria-hidden="true"></span>

          <button onclick="triggerCompile(false)" id="recompileBtn" class="ls-btn ls-btn-primary" title="Recompile (Ctrl+Enter)">
            <svg width="13" height="13" fill="none" stroke="currentColor" stroke-width="2.4" viewBox="0 0 24 24" aria-hidden="true"><path stroke-linecap="round" stroke-linejoin="round" d="M4 4v5h.582m15.356 2A8.001 8.001 0 004.582 9m0 0H9m11 11v-5h-.581m0 0a8.003 8.003 0 01-15.357-2m15.357 2H15"/></svg>
            <span>Recompile</span>
            <kbd class="ls-kbd hide-xl">Ctrl+Enter</kbd>
          </button>

          <div class="ls-segmented" role="group" aria-label="Export options">
            <button onclick="exportDownloads('pdf')" title="Download compiled PDF to system Downloads folder" aria-label="Download compiled PDF">
              <svg width="13" height="13" fill="none" stroke="currentColor" stroke-width="2" viewBox="0 0 24 24" aria-hidden="true"><path stroke-linecap="round" stroke-linejoin="round" d="M12 10v6m0 0l-3-3m3 3l3-3m2 8H7a2 2 0 01-2-2V5a2 2 0 012-2h5.586a1 1 0 01.707.293l5.414 5.414a1 1 0 01.293.707V19a2 2 0 01-2 2z"/></svg>
              <span>PDF</span>
            </button>
            <button onclick="exportDownloads('zip')" title="Download Overleaf-ready project ZIP to system Downloads folder" aria-label="Download Overleaf ZIP">
              <svg width="13" height="13" fill="none" stroke="currentColor" stroke-width="2" viewBox="0 0 24 24" aria-hidden="true"><path stroke-linecap="round" stroke-linejoin="round" d="M5 8h14M5 8a2 2 0 110-4h14a2 2 0 110 4M5 8v10a2 2 0 002 2h10a2 2 0 002-2V8m-9 4h4"/></svg>
              <span>ZIP</span>
            </button>
          </div>

          <button onclick="copyCode()" id="copyBtn" class="ls-btn ls-btn-ghost" title="Copy current file contents" aria-label="Copy current file contents">
            <svg width="13" height="13" fill="none" stroke="currentColor" stroke-width="2" viewBox="0 0 24 24" aria-hidden="true"><rect x="9" y="9" width="13" height="13" rx="2"/><path d="M5 15H4a2 2 0 01-2-2V4a2 2 0 012-2h9a2 2 0 012 2v1"/></svg>
            <span id="copyBtnText" class="hide-sm">Copy</span>
          </button>
        </div>
      </header>

      <!-- Split Studio Layout -->
      <div id="studioSplit" class="ls-split">

        <!-- Left Pane: Overleaf-Style File Tree + LaTeX Code Editor (Resizable) -->
        <section class="ls-editor-pane" aria-label="LaTeX Source Editor">
          <!-- Dynamic Multi-File Tab Bar -->
          <div class="ls-subbar">
            <button id="toggleFileTreeBtn" onclick="toggleFileTree()" class="ls-tree-toggle-btn" title="Toggle project file explorer" aria-label="Toggle project file explorer" aria-expanded="false" aria-controls="fileTreeSidebar">
              <svg width="14" height="14" fill="none" stroke="currentColor" stroke-width="2" viewBox="0 0 24 24" aria-hidden="true"><path stroke-linecap="round" stroke-linejoin="round" d="M3 7v10a2 2 0 002 2h14a2 2 0 002-2V9a2 2 0 00-2-2h-6l-2-2H5a2 2 0 00-2 2z"/></svg>
            </button>
            <div id="editorTabsContainer" role="tablist" aria-label="Project files" class="ls-tabs-scroll no-scrollbar"></div>
            <div class="ls-engine-chip hide-md" title="Tectonic XeTeX compiler">
              <span class="ls-dot ls-dot-success" aria-hidden="true"></span>
              <span>XeTeX</span>
            </div>
          </div>

          <div class="ls-editor-body">
            <!-- Collapsible Overleaf-Style Project File Explorer -->
            <aside id="fileTreeSidebar" class="ls-tree-sidebar hidden" aria-label="Project files and folders">
              <div class="ls-tree-head">
                <span class="ls-tree-label">Files</span>
                <div class="ls-tree-tools">
                  <button onclick="openCreateFileModal()" class="ls-tree-tool-btn" title="New file (.tex / .bib)" aria-label="New file">
                    <svg width="13" height="13" fill="none" stroke="currentColor" stroke-width="2" viewBox="0 0 24 24" aria-hidden="true"><path stroke-linecap="round" stroke-linejoin="round" d="M14 2H6a2 2 0 00-2 2v16a2 2 0 002 2h12a2 2 0 002-2V8z"/><path stroke-linecap="round" stroke-linejoin="round" d="M14 2v6h6M12 18v-6m-3 3h6"/></svg>
                  </button>
                  <button onclick="openCreateFolderModal()" class="ls-tree-tool-btn" title="New folder (e.g. figures, sections)" aria-label="New folder">
                    <svg width="13" height="13" fill="none" stroke="currentColor" stroke-width="2" viewBox="0 0 24 24" aria-hidden="true"><path stroke-linecap="round" stroke-linejoin="round" d="M3 7v10a2 2 0 002 2h14a2 2 0 002-2V9a2 2 0 00-2-2h-6l-2-2H5a2 2 0 00-2 2z"/><path stroke-linecap="round" stroke-linejoin="round" d="M12 11v6m-3-3h6"/></svg>
                  </button>
                  <button id="treeUploadBtn" onclick="triggerAssetUpload()" class="ls-tree-tool-btn" title="Upload files to root folder" aria-label="Upload files">
                    <svg width="13" height="13" fill="none" stroke="currentColor" stroke-width="2" viewBox="0 0 24 24" aria-hidden="true"><path stroke-linecap="round" stroke-linejoin="round" d="M4 16v2a2 2 0 002 2h12a2 2 0 002-2v-2M12 4v12m0-12L8 8m4-4l4 4"/></svg>
                  </button>
                  <button onclick="refreshProjectTree()" class="ls-tree-tool-btn" title="Refresh file tree" aria-label="Refresh file tree">
                    <svg width="12" height="12" fill="none" stroke="currentColor" stroke-width="2" viewBox="0 0 24 24" aria-hidden="true"><path stroke-linecap="round" stroke-linejoin="round" d="M4 4v5h.582m15.356 2A8.001 8.001 0 004.582 9m0 0H9m11 11v-5h-.581m0 0a8.003 8.003 0 01-15.357-2m15.357 2H15"/></svg>
                  </button>
                </div>
              </div>
              <input type="file" id="assetUploadInput" multiple class="hidden" onchange="handleAssetUploadInput(this.files)" />
              <input type="file" id="folderUploadInput" webkitdirectory directory multiple class="hidden" onchange="handleFolderUploadInput(this.files)" />
              <div id="fileTreeList" role="tree" aria-label="Project structure" class="ls-tree-list"></div>
            </aside>

            <div class="ls-editor-main">
              <!-- External Disk Change / Conflict Banner -->
              <div id="conflictBanner" role="alert" class="ls-banner-warn hidden">
                <div style="display:flex; align-items:center; gap:7px; min-width:0; flex:1;">
                  <svg width="15" height="15" fill="none" stroke="currentColor" stroke-width="2" viewBox="0 0 24 24" style="color:var(--warning-text); flex-shrink:0;" aria-hidden="true"><path stroke-linecap="round" stroke-linejoin="round" d="M12 9v2m0 4h.01M10.29 3.86L1.82 18a2 2 0 001.71 3h16.94a2 2 0 001.71-3L13.71 3.86a2 2 0 00-3.42 0z"/></svg>
                  <span id="conflictBannerText" style="line-height:1.35;">This file changed externally on disk. Auto-save is paused to protect your edits.</span>
                </div>
                <div style="display:flex; align-items:center; gap:6px; flex-shrink:0;">
                  <button onclick="resolveConflictReload()" class="ls-btn ls-btn-primary ls-btn-sm">Load Disk Version</button>
                  <button onclick="resolveConflictOverwrite()" class="ls-btn ls-btn-sm" style="background-color:var(--warning-solid); color:#fff;">Overwrite Disk</button>
                  <button onclick="dismissConflictBanner()" class="ls-btn ls-btn-icon-sm" aria-label="Dismiss conflict banner" title="Dismiss">&times;</button>
                </div>
              </div>

              <!-- Code Textarea, Highlight Backdrop & Line Numbers -->
              <div class="ls-editor-wrap">
                <div id="lineNumbers" class="editor-metrics" aria-hidden="true">1</div>
                <div class="ls-code-stage">
                  <div id="editorHighlightLayer" aria-hidden="true">
                    <div id="editorHighlightInner">
                      <div id="editorHighlightBand" class="hidden hl-band"></div>
                      <pre id="editorHighlightText" class="editor-metrics"></pre>
                    </div>
                  </div>
                  <label for="latexCode" class="sr-only">LaTeX source code editor</label>
                  <textarea id="latexCode" spellcheck="false" onscroll="syncScroll()" class="editor-metrics"></textarea>
                </div>

                <!-- In-Pane Image / Asset Preview Overlay -->
                <div id="assetPreviewPanel" class="ls-asset-preview hidden" aria-label="Figure preview">
                  <div class="ls-asset-bar">
                    <div class="ls-asset-meta">
                      <span id="assetPreviewPath" class="ls-asset-path">figures/image.png</span>
                      <span id="assetPreviewInfo" class="ls-asset-info">Loading...</span>
                    </div>
                    <div style="display:flex; align-items:center; gap:6px; flex-shrink:0;">
                      <button onclick="copyIncludeGraphics()" class="ls-btn ls-btn-soft-brand ls-btn-sm" title="Copy LaTeX \\includegraphics snippet">Copy \\includegraphics</button>
                      <button onclick="closeAssetPreview()" class="ls-btn ls-btn-ghost ls-btn-sm">Code</button>
                    </div>
                  </div>
                  <div id="assetPreviewStage" class="ls-asset-stage"></div>
                </div>
              </div>

              <!-- Collapsible In-App LaTeX Error Drawer -->
              <div id="errorDrawer" role="alert" class="ls-drawer-err hidden">
                <div class="ls-drawer-err-head">
                  <span style="display:inline-flex; align-items:center; gap:6px;">
                    <svg width="14" height="14" fill="none" stroke="currentColor" stroke-width="2" viewBox="0 0 24 24" aria-hidden="true"><path stroke-linecap="round" stroke-linejoin="round" d="M12 8v4m0 4h.01M21 12a9 9 0 11-18 0 9 9 0 0118 0z"/></svg>
                    <span>LaTeX Notice</span>
                  </span>
                  <button onclick="dismissErrorDrawer()" class="ls-btn ls-btn-icon-sm" style="color:var(--text-secondary); font-size:16px;" aria-label="Close error drawer" title="Close">&times;</button>
                </div>
                <pre id="errorDrawerText"></pre>
              </div>
            </div>
          </div>

          <!-- Editor Footer -->
          <footer class="ls-footer">
            <div class="ls-footer-left">
              <span id="lineCount">Lines: 0</span>
              <span id="dirtyIndicator" class="ls-dirty-badge hidden">&bull; Unsaved</span>
            </div>
            <span id="syncFooterStatus" class="ls-sync-text">
              <svg width="12" height="12" fill="none" stroke="currentColor" stroke-width="2.4" viewBox="0 0 24 24" aria-hidden="true"><path stroke-linecap="round" stroke-linejoin="round" d="M5 13l4 4L19 7"/></svg>
              <span>Disk-Sync Active</span>
            </span>
          </footer>
        </section>

        <!-- Draggable Split-Pane Resizer Handle -->
        <div
          id="splitResizer"
          class="ls-split-resizer"
          role="separator"
          aria-orientation="vertical"
          aria-label="Resize editor and PDF preview panes"
          aria-valuemin="20"
          aria-valuemax="80"
          aria-valuenow="46"
          tabindex="0"
          title="Drag to resize panes • Double-click to reset • Arrow keys to nudge"
        ></div>
        <div id="splitRatioTooltip" class="ls-split-tooltip hidden" aria-hidden="true">46% / 54%</div>

        <!-- Right Pane: Real Vector PDF.js Canvas Viewer with Native Text Selection (Resizable) -->
        <section class="ls-pdf-pane" aria-label="PDF Live Preview">
          <div class="ls-subbar ls-pdf-toolbar">
            <div style="display:flex; align-items:center; gap:8px; flex-wrap:wrap;">
              <span class="ls-pdf-label hide-sm">PDF</span>
              <span id="pageCountBadge" class="ls-page-pill">Page 1 of 1</span>
              <span class="ls-hint-pill hide-lg" title="Select text to copy, or double-click any word to jump to its LaTeX source line">Dbl-click &rarr; source</span>
            </div>

            <div style="display:flex; align-items:center; gap:6px; flex-wrap:wrap;">
              <span id="compileTime" class="ls-compile-time">&#10003; Ready</span>

              <div class="ls-zoom-group" role="group" aria-label="Zoom controls">
                <button onclick="stepZoom(-5)" class="ls-zoom-btn" title="Zoom out (-5%)" aria-label="Zoom out">&minus;</button>
                <label for="zoomInput" class="sr-only">Zoom percentage</label>
                <input type="number" id="zoomInput" value="100" min="20" max="300" step="1" onchange="onZoomInputCommit(this.value)" oninput="onZoomInputDebounced(this.value)" class="ls-zoom-input" />
                <span class="ls-zoom-unit" aria-hidden="true">%</span>
                <button onclick="stepZoom(5)" class="ls-zoom-btn" title="Zoom in (+5%)" aria-label="Zoom in">&#43;</button>
              </div>

              <button onclick="fitWidth()" class="ls-btn ls-btn-ghost ls-btn-sm" title="Fit page width">Fit</button>
              <button onclick="setExactZoom(100)" class="ls-btn ls-btn-ghost ls-btn-sm hide-sm" title="Reset zoom to 100%">100%</button>
            </div>
          </div>

          <div id="compileProgressBar" aria-hidden="true">
            <div id="compileProgressLine" class="hidden"></div>
          </div>

          <div id="pagesViewport"></div>

          <div id="liveCompilingPill" class="hidden" role="status" aria-live="polite">
            <svg class="ls-spinner" fill="none" viewBox="0 0 24 24" aria-hidden="true">
              <circle style="opacity:0.25;" cx="12" cy="12" r="10" stroke="currentColor" stroke-width="4"></circle>
              <path style="opacity:0.85;" fill="currentColor" d="M4 12a8 8 0 018-8v8H4z"></path>
            </svg>
            <span id="liveCompilingMsg">Rendering live preview...</span>
          </div>
        </section>
      </div>
    </div>
  </div>

  <!-- File Tree Right-Click Context Menu -->
  <div id="treeContextMenu" role="menu" class="ls-ctx-menu hidden" aria-label="File explorer actions"></div>

  <!-- MODAL 4: Create File / Create Folder / Rename Entry Modal -->
  <div id="entryModal" class="ls-modal-backdrop hidden" role="dialog" aria-modal="true" aria-labelledby="entryModalTitle" onclick="if(event.target===this) closeEntryModal()">
    <div class="ls-modal-card">
      <div class="ls-modal-head">
        <h3 id="entryModalTitle" class="ls-modal-title">
          <span class="ls-modal-badge" aria-hidden="true">
            <svg width="15" height="15" fill="none" stroke="currentColor" stroke-width="2" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" d="M14 2H6a2 2 0 00-2 2v16a2 2 0 002 2h12a2 2 0 002-2V8z"/><path stroke-linecap="round" stroke-linejoin="round" d="M14 2v6h6"/></svg>
          </span>
          <span id="entryModalTitleText">New File</span>
        </h3>
        <button onclick="closeEntryModal()" class="ls-btn ls-btn-icon-sm" style="font-size:18px; color:var(--text-muted);" aria-label="Close modal">&times;</button>
      </div>
      <div>
        <label id="entryModalLabel" for="entryModalInput" class="ls-label">Path</label>
        <input type="text" id="entryModalInput" class="ls-input" placeholder="e.g. sections/intro.tex" onkeydown="if(event.key==='Enter') submitEntryModal()" />
        <p id="entryModalHelp" class="ls-help">Creates parent folders automatically if needed.</p>
      </div>
      <div class="ls-modal-foot">
        <button onclick="closeEntryModal()" class="ls-btn ls-btn-ghost ls-btn-lg">Cancel</button>
        <button onclick="submitEntryModal()" id="submitEntryModalBtn" class="ls-btn ls-btn-primary ls-btn-lg">Create</button>
      </div>
    </div>
  </div>

  <!-- MODAL 5: Delete File / Folder Modal -->
  <div id="entryDeleteModal" class="ls-modal-backdrop hidden" role="dialog" aria-modal="true" aria-labelledby="entryDeleteModalTitle" onclick="if(event.target===this) closeEntryDeleteModal()">
    <div class="ls-modal-card is-danger">
      <div class="ls-modal-head">
        <h3 id="entryDeleteModalTitle" class="ls-modal-title danger">
          <span class="ls-modal-badge danger" aria-hidden="true">
            <svg width="16" height="16" fill="none" stroke="currentColor" stroke-width="2" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" d="M19 7l-.867 12.142A2 2 0 0116.138 21H7.862a2 2 0 01-1.995-1.858L5 7m5 4v6m4-6v6m1-10V4a1 1 0 00-1-1h-4a1 1 0 00-1 1v3M4 7h16"/></svg>
          </span>
          <span>Delete Item</span>
        </h3>
        <button onclick="closeEntryDeleteModal()" class="ls-btn ls-btn-icon-sm" style="font-size:18px; color:var(--text-muted);" aria-label="Close delete modal">&times;</button>
      </div>
      <div>
        <p style="margin:0; font-size:13px; color:var(--text-secondary);">Permanently delete <strong id="entryDeleteNameDisplay" style="color:var(--text-primary); font-family:var(--font-mono);"></strong>?</p>
        <p class="ls-danger-note">This removes the item directly from your project folder on disk.</p>
      </div>
      <div class="ls-modal-foot">
        <button onclick="closeEntryDeleteModal()" class="ls-btn ls-btn-ghost ls-btn-lg">Cancel</button>
        <button onclick="submitEntryDelete()" id="submitEntryDeleteBtn" class="ls-btn ls-btn-danger ls-btn-lg">Delete</button>
      </div>
    </div>
  </div>

  <!-- MODAL 6: Username/Password Cloud Auth Modal -->
  <div id="authModal" class="ls-modal-backdrop hidden" role="dialog" aria-modal="true" aria-labelledby="authModalTitle" onclick="if(event.target===this) closeAuthModal()">
    <div class="ls-modal-card">
      <div class="ls-modal-head">
        <h3 id="authModalTitle" class="ls-modal-title">
          <span class="ls-modal-badge" aria-hidden="true">
            <svg width="15" height="15" fill="none" stroke="currentColor" stroke-width="2" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" d="M16 7a4 4 0 11-8 0 4 4 0 018 0zM12 14a7 7 0 00-7 7h14a7 7 0 00-7-7z"/></svg>
          </span>
          <span>Cloud Account</span>
        </h3>
        <button onclick="closeAuthModal()" class="ls-btn ls-btn-icon-sm" style="font-size:18px; color:var(--text-muted);" aria-label="Close account modal">&times;</button>
      </div>

      <div id="authSignedOutView" style="display:flex; flex-direction:column; gap:12px;">
        <div class="ls-auth-tabs" role="tablist" aria-label="Authentication mode">
          <button id="authTabLogin" role="tab" aria-selected="true" class="ls-auth-tab is-active" onclick="setAuthMode('login')">Sign In</button>
          <button id="authTabSignup" role="tab" aria-selected="false" class="ls-auth-tab" onclick="setAuthMode('signup')">Create Account</button>
        </div>
        <div>
          <label for="authUsernameInput" class="ls-label">Username</label>
          <input type="text" id="authUsernameInput" autocomplete="username" class="ls-input" placeholder="e.g. mahbub_01" onkeydown="if(event.key==='Enter') submitAuthModal()" />
          <p class="ls-help">3–32 lowercase chars: letters, numbers, <code>_</code>, <code>.</code>, <code>-</code></p>
        </div>
        <div>
          <label for="authPasswordInput" class="ls-label">Password</label>
          <div class="ls-pw-wrap">
            <input type="password" id="authPasswordInput" autocomplete="current-password" class="ls-input" placeholder="At least 8 characters" onkeydown="if(event.key==='Enter') submitAuthModal()" />
            <button type="button" class="ls-pw-toggle" onclick="toggleAuthPasswordVisibility()" aria-label="Show or hide password" title="Show/hide password">
              <svg width="15" height="15" fill="none" stroke="currentColor" stroke-width="2" viewBox="0 0 24 24" aria-hidden="true"><path stroke-linecap="round" stroke-linejoin="round" d="M15 12a3 3 0 11-6 0 3 3 0 016 0z"/><path stroke-linecap="round" stroke-linejoin="round" d="M2.458 12C3.732 7.943 7.523 5 12 5c4.478 0 8.268 2.943 9.542 7-1.274 4.057-5.064 7-9.542 7-4.477 0-8.268-2.943-9.542-7z"/></svg>
            </button>
          </div>
        </div>
        <p id="authErrorMsg" role="alert" class="ls-modal-err hidden"></p>
        <div class="ls-modal-foot">
          <button onclick="closeAuthModal()" class="ls-btn ls-btn-ghost ls-btn-lg">Cancel</button>
          <button onclick="submitAuthModal()" id="submitAuthBtn" class="ls-btn ls-btn-primary ls-btn-lg">Sign In</button>
        </div>
      </div>

      <div id="authSignedInView" class="hidden" style="display:flex; flex-direction:column; gap:12px;">
        <div class="ls-collab-row">
          <div class="ls-collab-user">
            <span id="authAvatarBadge" class="ls-presence-avatar">U</span>
            <div>
              <div id="authSignedInUsername" style="font-weight:600;">@user</div>
              <div style="font-size:11px; color:var(--text-muted);">Cloud sync ready &bull; Username-only account</div>
            </div>
          </div>
          <span class="ls-state-pill compiled">Active</span>
        </div>
        <div class="ls-modal-foot">
          <button onclick="closeAuthModal()" class="ls-btn ls-btn-ghost ls-btn-lg">Close</button>
          <button onclick="logoutCloud()" class="ls-btn ls-btn-danger ls-btn-lg">Sign Out</button>
        </div>
      </div>
    </div>
  </div>

  <!-- MODAL 7: Share & Collaborator Permissions Modal -->
  <div id="shareModal" class="ls-modal-backdrop hidden" role="dialog" aria-modal="true" aria-labelledby="shareModalTitle" onclick="if(event.target===this) closeShareModal()">
    <div class="ls-modal-card">
      <div class="ls-modal-head">
        <h3 id="shareModalTitle" class="ls-modal-title">
          <span class="ls-modal-badge" aria-hidden="true">
            <svg width="15" height="15" fill="none" stroke="currentColor" stroke-width="2" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" d="M17 20h5v-2a3 3 0 00-5.356-1.857M17 20H7m10 0v-2c0-.656-.126-1.283-.356-1.857M7 20H2v-2a3 3 0 015.356-1.857M7 20v-2c0-.656.126-1.283.356-1.857m0 0a5.002 5.002 0 019.288 0M15 7a3 3 0 11-6 0 3 3 0 016 0z"/></svg>
          </span>
          <span>Share &amp; Collaborate</span>
        </h3>
        <button onclick="closeShareModal()" class="ls-btn ls-btn-icon-sm" style="font-size:18px; color:var(--text-muted);" aria-label="Close share modal">&times;</button>
      </div>

      <p id="shareStatusMsg" role="status" class="ls-help" style="margin:0;"></p>
      <p id="shareErrorMsg" role="alert" class="ls-modal-err hidden"></p>

      <!-- State A: Local project not yet cloud-linked -->
      <div id="shareUnlinkedView" style="display:flex; flex-direction:column; gap:12px;">
        <p style="margin:0; font-size:12.5px; color:var(--text-secondary); line-height:1.5;">
          Sync this project to the cloud so collaborators can edit or view it even when your PC is turned off. Changes sync back automatically when you return.
        </p>
        <div class="ls-modal-foot">
          <button onclick="closeShareModal()" class="ls-btn ls-btn-ghost ls-btn-lg">Cancel</button>
          <button id="enableCloudShareBtn" onclick="enableCloudShare()" class="ls-btn ls-btn-primary ls-btn-lg">Enable Cloud Sync &amp; Share</button>
        </div>
      </div>

      <!-- State B: Cloud-linked project -->
      <div id="shareLinkedView" class="hidden" style="display:flex; flex-direction:column; gap:12px;">
        <div>
          <label for="shareLinkInput" class="ls-label">Share Link</label>
          <div class="ls-cloud-row-box">
            <input type="text" id="shareLinkInput" class="ls-input" readonly />
            <button onclick="copyShareLink()" class="ls-btn ls-btn-soft-brand" style="white-space:nowrap;">Copy Link</button>
          </div>
        </div>

        <div id="shareInviteBox">
          <label for="inviteUsernameInput" class="ls-label">Add Collaborator by Username</label>
          <div class="ls-cloud-row-box">
            <input type="text" id="inviteUsernameInput" class="ls-input" placeholder="username" onkeydown="if(event.key==='Enter') inviteCollaborator()" />
            <select id="inviteRoleSelect" class="ls-input ls-select" style="width:110px;" aria-label="Collaborator role">
              <option value="editor">Editor</option>
              <option value="viewer">Viewer</option>
            </select>
            <button id="inviteAddBtn" onclick="inviteCollaborator()" class="ls-btn ls-btn-primary">Add</button>
          </div>
        </div>

        <div>
          <div class="ls-label" style="margin-bottom:6px;">People with access</div>
          <div id="shareMembersList" class="ls-collab-list"></div>
        </div>

        <div class="ls-modal-foot" style="justify-content:space-between; flex-wrap:wrap;">
          <div style="display:flex; gap:6px;">
            <button id="shareSyncNowBtn" onclick="syncCurrentProjectNow()" class="ls-btn ls-btn-ghost ls-btn-sm">Sync Now</button>
            <button id="saveLocalCopyBtn" onclick="saveCloudProjectLocally()" class="ls-btn ls-btn-soft-brand ls-btn-sm hidden">Save Local Copy</button>
          </div>
          <button onclick="closeShareModal()" class="ls-btn ls-btn-ghost ls-btn-lg">Done</button>
        </div>
      </div>
    </div>
  </div>

  <!-- MODAL 1: Rename Project Modal -->
  <div id="renameModal" class="ls-modal-backdrop hidden" role="dialog" aria-modal="true" aria-labelledby="renameModalTitle" onclick="if(event.target===this) closeRenameModal()">
    <div class="ls-modal-card">
      <div class="ls-modal-head">
        <h3 id="renameModalTitle" class="ls-modal-title">
          <span class="ls-modal-badge" aria-hidden="true">
            <svg width="15" height="15" fill="none" stroke="currentColor" stroke-width="2" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" d="M15.232 5.232l3.536 3.536m-2.036-5.036a2.5 2.5 0 113.536 3.536L6.5 21.036H3v-3.572L16.732 3.732z"/></svg>
          </span>
          <span>Rename Project</span>
        </h3>
        <button onclick="closeRenameModal()" class="ls-btn ls-btn-icon-sm" style="font-size:18px; color:var(--text-muted);" aria-label="Close rename modal">&times;</button>
      </div>
      <input type="hidden" id="renameTargetProjectId" value="" />
      <div>
        <label for="renameProjectInput" class="ls-label">Project Title</label>
        <input type="text" id="renameProjectInput" class="ls-input" onkeydown="if(event.key==='Enter') submitRenameProject()" />
        <p class="ls-help">Updates the project title across the studio, dashboard, and exports.</p>
      </div>
      <div class="ls-modal-foot">
        <button onclick="closeRenameModal()" class="ls-btn ls-btn-ghost ls-btn-lg">Cancel</button>
        <button onclick="submitRenameProject()" id="submitRenameBtn" class="ls-btn ls-btn-primary ls-btn-lg">Save Changes</button>
      </div>
    </div>
  </div>

  <!-- MODAL 2: Delete Project Modal -->
  <div id="deleteModal" class="ls-modal-backdrop hidden" role="dialog" aria-modal="true" aria-labelledby="deleteModalTitle" onclick="if(event.target===this) closeDeleteModal()">
    <div class="ls-modal-card is-danger">
      <div class="ls-modal-head">
        <h3 id="deleteModalTitle" class="ls-modal-title danger">
          <span class="ls-modal-badge danger" aria-hidden="true">
            <svg width="16" height="16" fill="none" stroke="currentColor" stroke-width="2" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" d="M19 7l-.867 12.142A2 2 0 0116.138 21H7.862a2 2 0 01-1.995-1.858L5 7m5 4v6m4-6v6m1-10V4a1 1 0 00-1-1h-4a1 1 0 00-1 1v3M4 7h16"/></svg>
          </span>
          <span>Delete Project</span>
        </h3>
        <button onclick="closeDeleteModal()" class="ls-btn ls-btn-icon-sm" style="font-size:18px; color:var(--text-muted);" aria-label="Close delete modal">&times;</button>
      </div>
      <input type="hidden" id="deleteTargetProjectId" value="" />
      <div>
        <p style="margin:0; font-size:13px; color:var(--text-secondary);">Are you sure you want to permanently delete <strong id="deleteProjectNameDisplay" style="color:var(--text-primary);"></strong>?</p>
        <p class="ls-danger-note">
          Warning: All files (.tex, references.bib, compiled PDF, figures) in this project directory will be permanently removed.
        </p>
      </div>
      <div class="ls-modal-foot">
        <button onclick="closeDeleteModal()" class="ls-btn ls-btn-ghost ls-btn-lg">Cancel</button>
        <button onclick="submitDeleteProject()" id="submitDeleteBtn" class="ls-btn ls-btn-danger ls-btn-lg">Delete Permanently</button>
      </div>
    </div>
  </div>

  <!-- MODAL 3: New Project Modal -->
  <div id="newProjectModal" class="ls-modal-backdrop hidden" role="dialog" aria-modal="true" aria-labelledby="newProjectModalTitle" onclick="if(event.target===this) closeNewProjectModal()">
    <div class="ls-modal-card">
      <div class="ls-modal-head">
        <h3 id="newProjectModalTitle" class="ls-modal-title">
          <span class="ls-modal-badge" aria-hidden="true">
            <svg width="15" height="15" fill="none" stroke="currentColor" stroke-width="2.4" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" d="M12 4v16m8-8H4"/></svg>
          </span>
          <span>Create New Project</span>
        </h3>
        <button onclick="closeNewProjectModal()" class="ls-btn ls-btn-icon-sm" style="font-size:18px; color:var(--text-muted);" aria-label="Close new project modal">&times;</button>
      </div>
      <div style="display:flex; flex-direction:column; gap:14px;">
        <div>
          <label for="newProjName" class="ls-label">Project Name</label>
          <input type="text" id="newProjName" placeholder="e.g. LLM Inference Benchmark" class="ls-input" onkeydown="if(event.key==='Enter') submitNewProject()" />
        </div>
        <div>
          <label for="newProjTemplate" class="ls-label">LaTeX Document Template</label>
          <select id="newProjTemplate" class="ls-input ls-select">
            <option value="ieee">IEEE Transactions (2-column journal/conference)</option>
            <option value="report">Academic Technical Report / Preprint</option>
            <option value="blank">Minimal Blank Document</option>
          </select>
        </div>
      </div>
      <div class="ls-modal-foot">
        <button onclick="closeNewProjectModal()" class="ls-btn ls-btn-ghost ls-btn-lg">Cancel</button>
        <button onclick="submitNewProject()" id="submitNewProjBtn" class="ls-btn ls-btn-primary ls-btn-lg">Create &amp; Open</button>
      </div>
    </div>
  </div>

  <script>
    const FALLBACK_API_BASE = __API_BASE__;
    const CLOUD_CONFIG = __CLOUD_CONFIG__;
    const CANDIDATE_PORTS = [17357, 17358, 17359, 27357, 27358, 37357, 47357, 8757, 9857, 7357];
    let API_BASE = CLOUD_CONFIG.isWebMode ? '' : (window.location.protocol.startsWith('http') ? window.location.origin : FALLBACK_API_BASE);
    let backendOnline = false;
    let pureCloudMode = !!CLOUD_CONFIG.isWebMode;
    let cloudSession = null;
    let cloudAuthMode = 'login';
    let cloudProjectsList = [];
    let activeCloudProjectId = null;
    let activeCloudRole = 'owner';
    let activeCloudMembers = [];
    let activeCloudRevision = 0;
    let activeCloudSyncTimer = null;
    let activeCloudChannel = null;
    let activeYDoc = null;
    let yjsBroadcastTimer = null;
    let yjsPendingUpdates = [];
    let yjsSnapshotTimer = null;
    let supabaseClient = null;
    let yjsModule = null;
    let applyingRemoteYjs = false;
    let pageObserver = null;
    let pageRenderGeneration = 0;
    let pdfLoadGeneration = 0;
    let toastTimer = null;
    let highlightTimer = null;
    let lastFocusedBeforeModal = null;

    // Map<filename, {projectId, filename, content}> — allows concurrent dirty files
    let pendingSnapshotMap = new Map();

    let currentProjectId = __CURRENT_PROJ_ID__;
    let projectsList = __PROJECTS_LIST__;
    let currentPdfBase64 = __PDF_BASE64__;
    let currentPdfHash = __PDF_HASH__;
    let currentPdfDoc = null;
    let firstPageUnscaledWidth = 595;
    let pageAspectRatios = {};

    let projectFiles = __PROJECT_FILES__;
    let fileContents = __FILE_CONTENTS__;
    let diskHashes = __FILE_HASHES__;
    let projectTree = __PROJECT_TREE__;
    let currentTreeHash = __TREE_HASH__;
    let expandedFolders = new Set(['figures', 'sections', 'tables']);
    let selectedFolder = '';
    let uploadTargetFolder = '';
    let dragEntryPath = '';
    let activeAssetPath = null;
    let entryModalState = { mode: 'file', path: '' };
    let entryDeleteTarget = '';
    let fileTreeOpen = false;
    let dirtyFiles = {};
    let conflictPaused = false;
    let conflictFilename = null;
    let syncCheckInFlight = false;

    let activeFile = projectFiles.includes("main.tex") ? "main.tex" : (projectFiles[0] || "main.tex");
    let currentZoom = 100;
    let zoomDebounceTimer = null;
    let pdfAutoFit = false;
    let splitPct = 46;
    let splitResizeTimer = null;
    let windowResizeTimer = null;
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

    /* =====================================================================
       THEME SWITCHER (Dark / Light — Pure UI, persisted safely)
       ===================================================================== */
    function applyThemeUI(theme) {
      document.documentElement.setAttribute('data-theme', theme);
      const isDark = theme === 'dark';
      document.querySelectorAll('.ls-theme-btn').forEach((btn) => {
        btn.setAttribute('aria-pressed', String(isDark));
        btn.setAttribute('title', isDark ? 'Switch to Light theme' : 'Switch to Dark theme');
        btn.setAttribute('aria-label', isDark ? 'Switch to Light theme' : 'Switch to Dark theme');
      });
    }

    function toggleTheme() {
      const current = document.documentElement.getAttribute('data-theme') === 'light' ? 'light' : 'dark';
      const next = current === 'dark' ? 'light' : 'dark';
      applyThemeUI(next);
      try { window.localStorage.setItem('latexStudioTheme', next); } catch (e) {}
    }

    /* Accessible modal focus management */
    function openModalEl(modalId, initialFocusId) {
      const modal = document.getElementById(modalId);
      if (!modal) return;
      lastFocusedBeforeModal = document.activeElement;
      modal.classList.remove('hidden');
      modal.classList.add('flex');
      setTimeout(() => {
        const el = initialFocusId ? document.getElementById(initialFocusId) : modal.querySelector('input, select, button');
        if (el) el.focus();
      }, 40);
    }

    function closeModalEl(modalId) {
      const modal = document.getElementById(modalId);
      if (!modal) return;
      const wasOpen = !modal.classList.contains('hidden');
      modal.classList.add('hidden');
      modal.classList.remove('flex');
      if (wasOpen && lastFocusedBeforeModal && typeof lastFocusedBeforeModal.focus === 'function') {
        try { lastFocusedBeforeModal.focus(); } catch (e) {}
        lastFocusedBeforeModal = null;
      }
    }

    function trapModalFocus(e) {
      if (e.key !== 'Tab') return;
      const openModals = Array.from(document.querySelectorAll('.ls-modal-backdrop.flex'));
      if (!openModals.length) return;
      const openModal = openModals[openModals.length - 1];
      const focusable = Array.from(openModal.querySelectorAll('button:not([disabled]), input:not([type="hidden"]):not([disabled]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])'))
        .filter((el) => el.offsetParent !== null);
      if (!focusable.length) return;
      const first = focusable[0];
      const last = focusable[focusable.length - 1];
      if (e.shiftKey && document.activeElement === first) {
        e.preventDefault();
        last.focus();
      } else if (!e.shiftKey && document.activeElement === last) {
        e.preventDefault();
        first.focus();
      }
    }

    let currentStatusText = 'Ready';
    let realtimeConnectGen = 0;
    let currentCloudTitle = '';

    function isReadOnlyViewer() {
      return !!activeCloudProjectId && activeCloudRole === 'viewer';
    }

    function computeMinimalTextDiff(prevStr, nextStr) {
      const a = String(prevStr || '');
      const b = String(nextStr || '');
      if (a === b) return null;
      let start = 0;
      const minLen = Math.min(a.length, b.length);
      while (start < minLen && a.charCodeAt(start) === b.charCodeAt(start)) start++;
      let endA = a.length;
      let endB = b.length;
      while (endA > start && endB > start && a.charCodeAt(endA - 1) === b.charCodeAt(endB - 1)) {
        endA--;
        endB--;
      }
      return { index: start, deleteCount: endA - start, insertText: b.slice(start, endB) };
    }

    function adjustSelectionForDiff(selStart, selEnd, diff) {
      if (!diff) return [selStart, selEnd];
      const delta = diff.insertText.length - diff.deleteCount;
      const mapPos = (pos) => {
        if (pos <= diff.index) return pos;
        if (pos >= diff.index + diff.deleteCount) return pos + delta;
        return diff.index + diff.insertText.length;
      };
      return [Math.max(0, mapPos(selStart)), Math.max(0, mapPos(selEnd))];
    }

    function copyTextWithFallback(text, onDone) {
      const val = String(text || '');
      if (navigator.clipboard && navigator.clipboard.writeText) {
        navigator.clipboard.writeText(val).then(() => { if (onDone) onDone(); }).catch(() => {
          _legacyCopyText(val);
          if (onDone) onDone();
        });
      } else {
        _legacyCopyText(val);
        if (onDone) onDone();
      }
    }

    function _legacyCopyText(val) {
      const ta = document.createElement('textarea');
      ta.value = val;
      ta.style.position = 'fixed';
      ta.style.opacity = '0';
      document.body.appendChild(ta);
      ta.select();
      try { document.execCommand('copy'); } catch (e) {}
      document.body.removeChild(ta);
    }

    function resetProjectTransientUI() {
      if (autoCompileTimer) { clearTimeout(autoCompileTimer); autoCompileTimer = null; }
      conflictPaused = false;
      conflictFilename = null;
      dismissConflictBanner();
      dismissErrorDrawer();
      closeAssetPreview();
      clearEditorHighlight();
    }

    function setStatusBadge(variant, text, pulse = false) {
      currentStatusText = text;
      const badge = document.getElementById('statusBadge');
      const statusDot = document.getElementById('statusDot');
      const statusText = document.getElementById('statusText');
      if (statusText) statusText.innerText = text;
      if (badge) {
        badge.className = 'ls-status sr-only' + (variant ? ` ls-status-${variant}` : '');
      }
      if (statusDot) {
        const dotMap = { info: 'ls-dot-info', warning: 'ls-dot-warning', danger: 'ls-dot-danger' };
        statusDot.className = `ls-dot ${dotMap[variant] || 'ls-dot-success'}${pulse ? ' ls-pulse' : ''}`;
      }
    }

    function setBackendConnectionState(online, healthData = null) {
      backendOnline = online;
      const dot = document.getElementById('dashBackendDot');
      const lbl = document.getElementById('dashBackendLabel');
      const rootLbl = document.getElementById('dashProjectsRootLabel');

      if (online) {
        let portStr = '';
        try { portStr = new URL(API_BASE).port || ''; } catch (e) {}
        if (dot) dot.className = "ls-dot ls-dot-success";
        if (lbl) lbl.innerText = portStr ? `Backend Active (Port ${portStr})` : "Backend Connected";
        if (healthData && healthData.projects_dir && rootLbl) {
          rootLbl.innerText = healthData.projects_dir;
        }
        if (currentStatusText === "Backend Offline" || currentStatusText === "Offline Preview") {
          setStatusBadge('', 'Ready', false);
        }
      } else {
        if (dot) dot.className = "ls-dot ls-dot-warning";
        if (lbl) lbl.innerText = "Backend Offline (Static View)";
        if (currentStatusText === "Ready" && currentPdfBase64) {
          setStatusBadge('warning', 'Offline Preview', false);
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
        const isBib = fname.endsWith('.bib');
        const iconSvg = isBib
          ? '<svg width="12" height="12" fill="none" stroke="currentColor" stroke-width="2" viewBox="0 0 24 24" style="opacity:0.8; flex-shrink:0;" aria-hidden="true"><path stroke-linecap="round" stroke-linejoin="round" d="M4 19.5A2.5 2.5 0 016.5 17H20M4 4.5A2.5 2.5 0 016.5 2H20v20H6.5A2.5 2.5 0 014 19.5v-15z"/></svg>'
          : '<svg width="12" height="12" fill="none" stroke="currentColor" stroke-width="2" viewBox="0 0 24 24" style="opacity:0.8; flex-shrink:0;" aria-hidden="true"><path stroke-linecap="round" stroke-linejoin="round" d="M9 12h6m-6 4h6m2 5H7a2 2 0 01-2-2V5a2 2 0 012-2h5.586a1 1 0 01.707.293l5.414 5.414a1 1 0 01.293.707V19a2 2 0 01-2 2z"/></svg>';
        const dirtyDot = isDirty ? '<span class="ls-dot ls-dot-warning" style="width:6px; height:6px;" title="Unsaved local edits" aria-label="unsaved edits"></span>' : '';
        return `<button role="tab" aria-selected="${isActive}" data-filename="${escapeHtml(fname)}" onclick="switchTab(this.dataset.filename)" class="ls-tab${isActive ? ' is-active' : ''}" title="${escapeHtml(fname)}">${iconSvg}<span>${escapeHtml(shortName)}</span>${dirtyDot}</button>`;
      }).join('');
    }

    function setSyncFooter(text, isWarn = false) {
      const footer = document.getElementById('syncFooterStatus');
      if (!footer) return;
      footer.className = 'ls-sync-text' + (isWarn ? ' is-warn' : '');
      const icon = isWarn
        ? '<svg width="12" height="12" fill="none" stroke="currentColor" stroke-width="2.2" viewBox="0 0 24 24" aria-hidden="true"><path stroke-linecap="round" stroke-linejoin="round" d="M12 9v2m0 4h.01M10.29 3.86L1.82 18a2 2 0 001.71 3h16.94a2 2 0 001.71-3L13.71 3.86a2 2 0 00-3.42 0z"/></svg>'
        : '<svg width="12" height="12" fill="none" stroke="currentColor" stroke-width="2.4" viewBox="0 0 24 24" aria-hidden="true"><path stroke-linecap="round" stroke-linejoin="round" d="M5 13l4 4L19 7"/></svg>';
      footer.innerHTML = `${icon}<span>${escapeHtml(text)}</span>`;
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
      setSyncFooter("Conflict: Disk Changed", true);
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
      if (pureCloudMode || !backendOnline || !currentProjectId || currentView !== 'studio' || isCompiling || syncCheckInFlight) return;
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
        const treeChanged = !!(st.tree_hash && st.tree_hash !== currentTreeHash);
        const pdfChanged = !!remotePdfHash && remotePdfHash !== currentPdfHash;

        if (filesChanged.length === 0 && !pdfChanged && !fileListChanged && !treeChanged) return;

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
        if (data.tree) {
          projectTree = data.tree;
          currentTreeHash = data.tree_hash || currentTreeHash;
          renderFileTree();
        }
        renderEditorTabs();

        if (data.pdf_base64 && data.pdf_hash !== currentPdfHash) {
          currentPdfBase64 = data.pdf_base64;
          currentPdfHash = data.pdf_hash || '';
          await renderPdfFromBase64(currentPdfBase64, true);
        }

        setSyncFooter("Synced from Disk", false);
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
      // Sync theme button aria states with pre-paint theme attribute
      applyThemeUI(document.documentElement.getAttribute('data-theme') === 'light' ? 'light' : 'dark');
      initFileTree();
      initSplitResizer();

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

      // 2. Resolve live backend API URL & start self-healing heartbeat + disk-sync loop (local mode only)
      const resolvedUrl = CLOUD_CONFIG.isWebMode ? null : await resolveApiBase();
      if (!CLOUD_CONFIG.isWebMode) {
        startHeartbeatLoop();
      } else {
        setBackendConnectionState(false);
        const lbl = document.getElementById('dashBackendLabel');
        const dot = document.getElementById('dashBackendDot');
        if (dot) dot.className = 'ls-dot ls-dot-success';
        if (lbl) lbl.innerText = 'Cloud Mode Active';
      }

      // 3. Inspect URL query params
      const urlParams = new URLSearchParams(window.location.search);
      const urlProject = urlParams.get('project');
      const urlView = urlParams.get('view');

      // 4. Fetch live projects list if backend is reachable
      if (resolvedUrl) {
        await fetchProjectsList();
      }

      // 5. Determine initial view & always sync stale embedded buffers against disk when online
      if (CLOUD_CONFIG.isWebMode) {
        showProjectsDashboard();
      } else if (urlView === 'projects' || urlView === 'dashboard') {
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
        if (projectsList.length > 0 || currentPdfBase64 || fileContents['main.tex']) {
          switchToStudioView(currentProjectId);
        } else {
          showProjectsDashboard();
        }
      }

      // Sync immediately whenever user returns to this tab/sidecar panel
      window.addEventListener('focus', () => checkDiskSync());
      document.addEventListener('visibilitychange', () => {
        if (!document.hidden) checkDiskSync();
      });

      document.addEventListener('click', (e) => {
        const menu = document.getElementById('projectSwitcherMenu');
        const btn = document.getElementById('projectSwitcherBtn');
        if (menu && !menu.classList.contains('hidden')) {
          if (!menu.parentElement.contains(e.target)) {
            menu.classList.add('hidden');
            if (btn) btn.setAttribute('aria-expanded', 'false');
          }
        }
        const ctxMenu = document.getElementById('treeContextMenu');
        if (ctxMenu && !ctxMenu.classList.contains('hidden') && !ctxMenu.contains(e.target)) {
          hideTreeContextMenu();
        }
      });

      document.addEventListener('keydown', (e) => {
        trapModalFocus(e);
        if ((e.ctrlKey || e.metaKey) && (e.key === 'Enter' || e.key === 's')) {
          e.preventDefault();
          if (currentView === 'studio' && !isReadOnlyViewer()) triggerCompile(false);
        }
        if (e.key === 'Escape') {
          const ctxMenu = document.getElementById('treeContextMenu');
          if (ctxMenu && !ctxMenu.classList.contains('hidden')) { hideTreeContextMenu(); return; }
          const menu = document.getElementById('projectSwitcherMenu');
          const btn = document.getElementById('projectSwitcherBtn');
          if (menu && !menu.classList.contains('hidden')) {
            menu.classList.add('hidden');
            if (btn) btn.setAttribute('aria-expanded', 'false');
            return;
          }
          const openModals = document.querySelectorAll('.ls-modal-backdrop.flex');
          if (openModals.length > 0) {
            const top = openModals[openModals.length - 1];
            if (top.id === 'authModal') closeAuthModal();
            else if (top.id === 'shareModal') closeShareModal();
            else if (top.id === 'renameModal') closeRenameModal();
            else if (top.id === 'deleteModal') closeDeleteModal();
            else if (top.id === 'newProjectModal') closeNewProjectModal();
            else if (top.id === 'entryModal') closeEntryModal();
            else if (top.id === 'entryDeleteModal') closeEntryDeleteModal();
            return;
          }
          dismissErrorDrawer();
        }
      });

      const el = document.getElementById('latexCode');
      if (el) {
        el.addEventListener('input', () => {
          if (isReadOnlyViewer()) return;
          const val = el.value;
          fileContents[activeFile] = val;
          dirtyFiles[activeFile] = true;
          clearEditorHighlight();
          updateDirtyUI();
          updateLineNumbers();
          if (activeCloudProjectId && !applyingRemoteYjs) {
            pushLocalTextToYjs(activeFile, val);
            scheduleCloudSnapshotSave();
          }
          if (!conflictPaused) scheduleAutoCompile();
        });
      }

      const pagesViewportEl = document.getElementById('pagesViewport');
      if (pagesViewportEl) {
        pagesViewportEl.addEventListener('wheel', (e) => {
          if (e.ctrlKey || e.metaKey) {
            e.preventDefault();
            const delta = normalizeWheelZoomDelta(e.deltaY);
            applyZoom(currentZoom + delta, {
              anchorClientX: e.clientX,
              anchorClientY: e.clientY,
              deferRender: true,
              fromAutoFit: false,
            });
          }
        }, { passive: false });
        pagesViewportEl.addEventListener('scroll', () => {
          if (!isProgrammaticZoomScroll) activeZoomAnchor = null;
        }, { passive: true });
        pagesViewportEl.addEventListener('dblclick', handlePdfDoubleClick);
      }

      const handlePageUnload = () => {
        flushPendingCloudSnapshotKeepalive();
        if (!pureCloudMode && !CLOUD_CONFIG.isWebMode && API_BASE) {
          try { navigator.sendBeacon(`${API_BASE}/api/client-disconnect`); } catch (e) {}
        }
      };
      window.addEventListener('beforeunload', handlePageUnload);
      window.addEventListener('pagehide', handlePageUnload);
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

      btn.setAttribute('aria-pressed', String(autoCompileEnabled));
      if (autoCompileEnabled) {
        btn.className = "ls-live-toggle";
        dot.className = "ls-dot ls-dot-success";
        label.innerText = "Live: ON";
        if (dirtyFiles[activeFile] && !conflictPaused) scheduleAutoCompile();
      } else {
        btn.className = "ls-live-toggle is-off";
        dot.className = "ls-dot ls-dot-muted";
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
      if (CLOUD_CONFIG.isWebMode) {
        await fetchCloudProjectsList();
        return;
      }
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
      const menu = document.getElementById('projectSwitcherMenu');
      const btn = document.getElementById('projectSwitcherBtn');
      if (menu) menu.classList.add('hidden');
      if (btn) btn.setAttribute('aria-expanded', 'false');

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
      document.getElementById('studioView').classList.remove('hidden');

      if (!projId) {
        updateStudioProjectHeader();
        return;
      }
      if (pureCloudMode && activeCloudProjectId && String(projId) === String(activeCloudProjectId)) {
        updateStudioProjectHeader();
        return;
      }
      if (pureCloudMode || projId.toLowerCase() !== String(currentProjectId).toLowerCase()) {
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
      const titleElem = document.getElementById('studioProjectTitle');
      if (pureCloudMode && activeCloudProjectId) {
        titleElem.innerText = currentCloudTitle || 'Cloud Project';
        titleElem.title = currentCloudTitle || activeCloudProjectId;
        renderProjectSwitcherList();
        return;
      }
      const p = projectsList.find(x => x.id.toLowerCase() === String(currentProjectId).toLowerCase());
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
      const btn = document.getElementById('projectSwitcherBtn');
      if (!menu) return;
      renderProjectSwitcherList();
      const willOpen = menu.classList.contains('hidden');
      menu.classList.toggle('hidden');
      if (btn) btn.setAttribute('aria-expanded', String(willOpen));
    }

    function renderProjectSwitcherList() {
      const container = document.getElementById('projectSwitcherList');
      if (!container) return;
      const hasLocal = projectsList && projectsList.length > 0;
      const hasCloud = cloudProjectsList && cloudProjectsList.length > 0;
      if (!hasLocal && !hasCloud) {
        container.innerHTML = '<div style="padding:14px; font-size:11.5px; color:var(--text-muted); text-align:center;">No projects discovered yet.</div>';
        return;
      }
      const cloudHtml = (cloudProjectsList || []).map(cp => {
        const active = pureCloudMode && String(activeCloudProjectId) === String(cp.id);
        return `
          <button role="menuitem" data-cid="${escapeHtml(cp.id)}" onclick="selectCloudFromSwitcher(this.dataset.cid)" class="ls-switcher-item${active ? ' is-active' : ''}">
            <div style="min-width:0; flex:1;">
              <div class="ls-switcher-item-name">${escapeHtml(cp.title)}</div>
              <div class="ls-switcher-item-meta">Cloud &bull; ${escapeHtml(cp.role || 'member')}</div>
            </div>
            <span class="ls-page-pill">r${cp.cloud_revision || 1}</span>
          </button>
        `;
      }).join('');
      const localHtml = (projectsList || []).map(p => {
        const active = !pureCloudMode && p.id.toLowerCase() === String(currentProjectId).toLowerCase();
        return `
          <button role="menuitem" data-proj-id="${escapeHtml(p.id)}" onclick="selectFromSwitcher(this.dataset.projId)" class="ls-switcher-item${active ? ' is-active' : ''}">
            <div style="min-width:0; flex:1;">
              <div class="ls-switcher-item-name">${escapeHtml(p.name)}</div>
              <div class="ls-switcher-item-meta">${p.workspace ? escapeHtml(p.workspace) + ' / ' : ''}${escapeHtml(p.id)}</div>
            </div>
            <span class="ls-page-pill">${p.page_count || 0}p</span>
          </button>
        `;
      }).join('');
      container.innerHTML = cloudHtml + localHtml;
    }

    async function selectCloudFromSwitcher(cloudId) {
      const menu = document.getElementById('projectSwitcherMenu');
      const btn = document.getElementById('projectSwitcherBtn');
      if (menu) menu.classList.add('hidden');
      if (btn) btn.setAttribute('aria-expanded', 'false');
      await openCloudProjectDirect(cloudId);
    }

    async function selectFromSwitcher(projId) {
      const menu = document.getElementById('projectSwitcherMenu');
      const btn = document.getElementById('projectSwitcherBtn');
      if (menu) menu.classList.add('hidden');
      if (btn) btn.setAttribute('aria-expanded', 'false');
      await switchToStudioView(projId);
    }

    function renderProjectsDashboard(list, cloudListOverride = null) {
      const tbody = document.getElementById('projectsTableBody');
      const emptyState = document.getElementById('projectsEmptyState');
      const countBadge = document.getElementById('dashProjectCountBadge');
      const cList = cloudListOverride !== null ? cloudListOverride : (cloudProjectsList || []);

      countBadge.innerText = list.length + cList.length;

      if ((!list || list.length === 0) && cList.length === 0) {
        tbody.innerHTML = '';
        emptyState.classList.remove('hidden');
        return;
      }

      emptyState.classList.add('hidden');
      const cloudRows = cList.map(cp => {
        const roleLabel = cp.role === 'owner' ? 'Owner' : `Shared · ${cp.role}`;
        return `
        <tr>
          <td>
            <div style="display:flex; align-items:center; gap:11px;">
              <div class="ls-proj-icon" aria-hidden="true">
                <svg width="16" height="16" fill="none" stroke="currentColor" stroke-width="2" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" d="M3 15a4 4 0 004 4h9a5 5 0 10-.1-9.999 5.002 5.002 0 10-9.78 2.096A4.001 4.001 0 003 15z"/></svg>
              </div>
              <div style="min-width:0;">
                <button data-cid="${escapeHtml(cp.id)}" onclick="openCloudProjectDirect(this.dataset.cid)" class="ls-proj-name-btn">
                  ${escapeHtml(cp.title)}<span class="ls-cloud-role-pill">${escapeHtml(roleLabel)}</span>
                </button>
                <div class="ls-proj-path">Cloud &bull; @${escapeHtml(cp.owner_username || 'owner')}</div>
              </div>
            </div>
          </td>
          <td><span class="ls-class-badge">${escapeHtml(cp.doc_class || 'article')}</span></td>
          <td><span class="ls-state-pill compiled">rev #${escapeHtml(cp.cloud_revision || 1)}</span></td>
          <td style="color:var(--text-secondary); font-size:12px; white-space:nowrap;">${escapeHtml(String(cp.updated_at || '').slice(0, 10) || 'Recently')}</td>
          <td style="text-align:right; white-space:nowrap;">
            <button data-cid="${escapeHtml(cp.id)}" onclick="openCloudProjectDirect(this.dataset.cid)" class="ls-btn ls-btn-soft-brand ls-btn-sm">Open Cloud</button>
          </td>
        </tr>`;
      }).join('');
      tbody.innerHTML = cloudRows + (list || []).map(p => `
        <tr>
          <td>
            <div style="display:flex; align-items:center; gap:11px;">
              <div class="ls-proj-icon" aria-hidden="true">
                <svg width="16" height="16" fill="none" stroke="currentColor" stroke-width="2" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" d="M3 7v10a2 2 0 002 2h14a2 2 0 002-2V9a2 2 0 00-2-2h-6l-2-2H5a2 2 0 00-2 2z"/></svg>
              </div>
              <div style="min-width:0;">
                <button data-proj-id="${escapeHtml(p.id)}" onclick="switchToStudioView(this.dataset.projId)" class="ls-proj-name-btn">
                  ${escapeHtml(p.name)}
                </button>
                <div class="ls-proj-path">${p.workspace ? escapeHtml(p.workspace) + ' / ' : ''}${escapeHtml(p.id)}</div>
              </div>
            </div>
          </td>
          <td>
            <span class="ls-class-badge">${escapeHtml(p.doc_class || 'article')}</span>
          </td>
          <td>
            ${p.has_pdf
              ? `<span class="ls-state-pill compiled">&#10003; ${p.page_count} ${p.page_count === 1 ? 'page' : 'pages'}</span>`
              : `<span class="ls-state-pill pending">Not compiled</span>`
            }
          </td>
          <td style="color:var(--text-secondary); font-size:12px; white-space:nowrap;">
            ${escapeHtml(p.updated_at_str || 'Recently')}
          </td>
          <td style="text-align:right; white-space:nowrap;">
            <div class="ls-action-row">
              <button data-proj-id="${escapeHtml(p.id)}" onclick="switchToStudioView(this.dataset.projId)" class="ls-btn ls-btn-soft-brand ls-btn-sm" title="Open in Studio Editor" style="margin-right:4px;">Open</button>
              <button data-proj-id="${escapeHtml(p.id)}" data-proj-name="${escapeHtml(p.name)}" onclick="openRenameModal(this.dataset.projId, this.dataset.projName)" class="ls-row-icon-btn" title="Rename project" aria-label="Rename ${escapeHtml(p.name)}">
                <svg width="14" height="14" fill="none" stroke="currentColor" stroke-width="2" viewBox="0 0 24 24" aria-hidden="true"><path stroke-linecap="round" stroke-linejoin="round" d="M15.232 5.232l3.536 3.536m-2.036-5.036a2.5 2.5 0 113.536 3.536L6.5 21.036H3v-3.572L16.732 3.732z"/></svg>
              </button>
              <button data-proj-id="${escapeHtml(p.id)}" onclick="duplicateProject(this.dataset.projId)" class="ls-row-icon-btn hover-brand" title="Duplicate project" aria-label="Duplicate ${escapeHtml(p.name)}">
                <svg width="14" height="14" fill="none" stroke="currentColor" stroke-width="2" viewBox="0 0 24 24" aria-hidden="true"><path stroke-linecap="round" stroke-linejoin="round" d="M8 16H6a2 2 0 01-2-2V6a2 2 0 012-2h8a2 2 0 012 2v2m-6 12h8a2 2 0 002-2v-8a2 2 0 00-2-2h-8a2 2 0 00-2 2v8a2 2 0 002 2z"/></svg>
              </button>
              <button data-proj-id="${escapeHtml(p.id)}" onclick="exportDownloadsForProj(this.dataset.projId, 'pdf')" class="ls-row-icon-btn hover-brand" title="Download PDF" aria-label="Download PDF for ${escapeHtml(p.name)}">
                <svg width="14" height="14" fill="none" stroke="currentColor" stroke-width="2" viewBox="0 0 24 24" aria-hidden="true"><path stroke-linecap="round" stroke-linejoin="round" d="M12 10v6m0 0l-3-3m3 3l3-3m2 8H7a2 2 0 01-2-2V5a2 2 0 012-2h5.586a1 1 0 01.707.293l5.414 5.414a1 1 0 01.293.707V19a2 2 0 01-2 2z"/></svg>
              </button>
              <button data-proj-id="${escapeHtml(p.id)}" onclick="exportDownloadsForProj(this.dataset.projId, 'zip')" class="ls-row-icon-btn hover-brand" title="Download Overleaf ZIP" aria-label="Download Overleaf ZIP for ${escapeHtml(p.name)}">
                <svg width="14" height="14" fill="none" stroke="currentColor" stroke-width="2" viewBox="0 0 24 24" aria-hidden="true"><path stroke-linecap="round" stroke-linejoin="round" d="M5 8h14M5 8a2 2 0 110-4h14a2 2 0 110 4M5 8v10a2 2 0 002 2h10a2 2 0 002-2V8m-9 4h4"/></svg>
              </button>
              <button data-proj-id="${escapeHtml(p.id)}" data-proj-name="${escapeHtml(p.name)}" onclick="openDeleteModal(this.dataset.projId, this.dataset.projName)" class="ls-row-icon-btn hover-danger" title="Delete project" aria-label="Delete ${escapeHtml(p.name)}">
                <svg width="14" height="14" fill="none" stroke="currentColor" stroke-width="2" viewBox="0 0 24 24" aria-hidden="true"><path stroke-linecap="round" stroke-linejoin="round" d="M19 7l-.867 12.142A2 2 0 0116.138 21H7.862a2 2 0 01-1.995-1.858L5 7m5 4v6m4-6v6m1-10V4a1 1 0 00-1-1h-4a1 1 0 00-1 1v3M4 7h16"/></svg>
              </button>
            </div>
          </td>
        </tr>
      `).join('');
    }

    function onSearchProjects(query) {
      const q = query.toLowerCase().trim();
      if (!q) { renderProjectsDashboard(projectsList, cloudProjectsList); return; }
      const filtered = projectsList.filter(p =>
        String(p.name || '').toLowerCase().includes(q) ||
        String(p.id || '').toLowerCase().includes(q) ||
        String(p.workspace || '').toLowerCase().includes(q) ||
        String(p.doc_class || '').toLowerCase().includes(q)
      );
      const filteredCloud = (cloudProjectsList || []).filter(cp =>
        String(cp.title || '').toLowerCase().includes(q) ||
        String(cp.owner_username || '').toLowerCase().includes(q) ||
        String(cp.doc_class || '').toLowerCase().includes(q)
      );
      renderProjectsDashboard(filtered, filteredCloud);
    }

    async function refreshProjectsDashboard() {
      await fetchProjectsList();
      if (cloudSession && cloudSession.access_token) await fetchCloudProjectsList();
    }

    function triggerRenameFromHeader() {
      if (pureCloudMode) {
        showToast('Cloud Project', 'Use local copy or create new project to rename cloud title.', false);
        return;
      }
      const p = projectsList.find(x => x.id.toLowerCase() === String(currentProjectId).toLowerCase());
      openRenameModal(currentProjectId, p ? p.name : currentProjectId);
    }

    function openRenameModal(projId, currentName) {
      document.getElementById('renameTargetProjectId').value = projId;
      document.getElementById('renameProjectInput').value = currentName || projId;
      openModalEl('renameModal', 'renameProjectInput');
    }

    function closeRenameModal() {
      closeModalEl('renameModal');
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
      openModalEl('deleteModal', 'submitDeleteBtn');
    }

    function closeDeleteModal() {
      closeModalEl('deleteModal');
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
              disconnectRealtimeChannel();
              resetProjectTransientUI();
              currentProjectId = '';
              activeCloudProjectId = null;
              projectFiles = [];
              fileContents = {};
              projectTree = [];
              currentPdfBase64 = '';
              currentPdfHash = '';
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
        viewport.innerHTML = '<div class="ls-pdf-msg">No compiled PDF found. Click <strong>Recompile</strong> to generate the preview.</div>';
        return;
      }

      if (typeof pdfjsLib === 'undefined') {
        viewport.innerHTML = '<div class="ls-pdf-msg warn">PDF engine initializing, please wait...</div>';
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
          const vp1 = p1.getViewport({ scale: 1 });
          firstPageUnscaledWidth = vp1.width || 595;
          pageAspectRatios[1] = vp1.width > 0 ? (vp1.height / vp1.width) : 1.414;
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
        viewport.innerHTML = `<div class="ls-pdf-msg err">Error loading PDF preview: ${escapeHtml(err.message)}</div>`;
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
        if (unscaledViewport.width > 0) {
          pageAspectRatios[pageNum] = unscaledViewport.height / unscaledViewport.width;
        }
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

        // Official PDF.js endOfContent guard prevents dragging in whitespace/margins
        // from jumping selection to the top or bottom of the entire page.
        const endOfContent = document.createElement('div');
        endOfContent.className = 'endOfContent';
        textLayerDiv.appendChild(endOfContent);
        attachTextLayerSelectionGuard(textLayerDiv);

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

    async function renderAllPages(zoomAnchor = null) {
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

      let defaultRatio = pageAspectRatios[1] || 1.414;
      if (!pageAspectRatios[1]) {
        try {
          const firstPage = await currentPdfDoc.getPage(1);
          const vp1 = firstPage.getViewport({ scale: 1 });
          if (vp1.width > 0) {
            defaultRatio = vp1.height / vp1.width;
            pageAspectRatios[1] = defaultRatio;
          }
        } catch (e) {}
      }

      if (gen !== pageRenderGeneration) return;

      let existingContainers = viewport.querySelectorAll('.pdf-page-container');
      if (existingContainers.length !== numPages) {
        const frag = document.createDocumentFragment();
        for (let i = 1; i <= numPages; i++) {
          const estH = Math.round(targetWidth * (pageAspectRatios[i] || defaultRatio));
          const pageDiv = document.createElement('div');
          pageDiv.className = 'pdf-page-container';
          pageDiv.id = `page-container-${i}`;
          pageDiv.dataset.pageNum = String(i);
          pageDiv.innerHTML = `
            <div class="page-wrapper a4-sheet-shadow" style="position:relative; background:#ffffff; overflow:hidden; width:${targetWidth}px; height:${estH}px;">
              <canvas class="pdf-canvas" style="display:block; width:100%;"></canvas>
              <div class="textLayer"></div>
            </div>
            <div class="ls-page-caption">Page ${i} of ${numPages}</div>
          `;
          frag.appendChild(pageDiv);
        }
        viewport.innerHTML = '';
        viewport.appendChild(frag);
        existingContainers = viewport.querySelectorAll('.pdf-page-container');
      } else {
        existingContainers.forEach((c) => {
          const pNum = parseInt(c.dataset.pageNum || '1', 10);
          const estH = Math.round(targetWidth * (pageAspectRatios[pNum] || defaultRatio));
          const wrapper = c.querySelector('.page-wrapper');
          const canvas = c.querySelector('.pdf-canvas');
          if (wrapper) {
            wrapper.style.width = targetWidth + 'px';
            wrapper.style.height = estH + 'px';
          }
          if (canvas) {
            canvas.style.width = targetWidth + 'px';
            canvas.style.height = estH + 'px';
          }
          c.dataset.renderedGen = '0';
        });
        if (zoomAnchor) {
          void viewport.offsetHeight;
          rePinZoomAnchor(viewport, zoomAnchor);
        }
      }

      const eagerSet = new Set();
      if (zoomAnchor && zoomAnchor.pageNum) {
        for (let p = Math.max(1, zoomAnchor.pageNum - 1); p <= Math.min(numPages, zoomAnchor.pageNum + 1); p++) {
          eagerSet.add(p);
        }
      } else {
        for (let p = 1; p <= Math.min(numPages, 3); p++) eagerSet.add(p);
      }
      eagerSet.forEach((p) => {
        renderSinglePage(p, targetWidth, gen);
      });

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
        for (let p = 1; p <= numPages; p++) {
          if (!eagerSet.has(p)) await renderSinglePage(p, targetWidth, gen);
        }
      }
    }

    /* =====================================================================
       PDF TEXT SELECTION GUARD (Fixes Touchpad & Margin Snap-to-End/Top Bug)
       ===================================================================== */
    function findNearestTextPoint(textLayerDiv, clientX, clientY) {
      const spans = textLayerDiv.querySelectorAll('span');
      if (!spans.length) return null;
      let bestSpan = null;
      let bestScore = Infinity;
      for (let i = 0; i < spans.length; i++) {
        const sp = spans[i];
        const txt = sp.firstChild;
        if (!txt || txt.nodeType !== 3 || !txt.nodeValue) continue;
        const r = sp.getBoundingClientRect();
        if (r.width === 0 && r.height === 0) continue;
        const dy = clientY < r.top ? (r.top - clientY) : (clientY > r.bottom ? (clientY - r.bottom) : 0);
        const dx = clientX < r.left ? (r.left - clientX) : (clientX > r.right ? (clientX - r.right) : 0);
        // Strongly prioritize matching the exact vertical line under the cursor
        const score = dy * 10 + dx;
        if (score < bestScore) {
          bestScore = score;
          bestSpan = { sp, txt, r };
        }
      }
      if (!bestSpan) return null;
      const len = bestSpan.txt.nodeValue.length;
      const { r } = bestSpan;
      let offset = 0;
      if (clientX >= r.right) {
        offset = len;
      } else if (clientX > r.left && r.width > 0 && len > 0) {
        offset = Math.max(0, Math.min(len, Math.round(((clientX - r.left) / r.width) * len)));
      }
      return { node: bestSpan.txt, offset };
    }

    function attachTextLayerSelectionGuard(textLayerDiv) {
      if (textLayerDiv._guardBound) return;
      textLayerDiv._guardBound = true;
      let isDraggingHere = false;

      const getEndDiv = () => textLayerDiv.querySelector('.endOfContent');
      const stopSelecting = () => {
        if (!isDraggingHere) return;
        isDraggingHere = false;
        textLayerDiv.classList.remove('selecting');
        const endDiv = getEndDiv();
        if (endDiv) endDiv.classList.remove('active');
      };

      textLayerDiv.addEventListener('pointerdown', (e) => {
        if (e.button !== 0 && e.pointerType === 'mouse') return;
        isDraggingHere = true;
        textLayerDiv.classList.add('selecting');
        const endDiv = getEndDiv();
        if (endDiv) {
          // If drag begins directly on whitespace rather than a glyph span,
          // keep endOfContent inactive so we clamp cleanly to the nearest line.
          if (e.target === textLayerDiv) {
            const sel = window.getSelection();
            const pt = findNearestTextPoint(textLayerDiv, e.clientX, e.clientY);
            if (sel && pt) {
              try {
                const range = document.createRange();
                range.setStart(pt.node, pt.offset);
                range.collapse(true);
                sel.removeAllRanges();
                sel.addRange(range);
              } catch (err) {}
            }
            endDiv.classList.remove('active');
          } else {
            endDiv.classList.add('active');
          }
        }
      });

      textLayerDiv.addEventListener('pointermove', (e) => {
        if (!isDraggingHere || e.buttons !== 1) return;
        const sel = window.getSelection();
        if (!sel || sel.rangeCount === 0) return;
        const endDiv = getEndDiv();
        // Clamp only when browser snaps focusNode to the container (jumping to top/bottom of page)
        if (sel.focusNode === textLayerDiv || sel.focusNode === endDiv) {
          const pt = findNearestTextPoint(textLayerDiv, e.clientX, e.clientY);
          if (pt) {
            try { sel.extend(pt.node, pt.offset); } catch (err) {}
          }
        }
      });

      document.addEventListener('pointerup', stopSelecting);
      window.addEventListener('blur', stopSelecting);
    }

    /* =====================================================================
       OVERLEAF-STYLE COLLAPSIBLE FILE TREE & ASSET MANAGER
       ===================================================================== */
    function updateTreeUploadButtonHint() {
      const btn = document.getElementById('treeUploadBtn');
      if (!btn) return;
      const dest = selectedFolder ? `${selectedFolder}/` : 'root folder';
      btn.setAttribute('title', `Upload files to ${dest}`);
      btn.setAttribute('aria-label', `Upload files to ${dest}`);
    }

    function clearTreeDropIndicators() {
      const sidebar = document.getElementById('fileTreeSidebar');
      if (sidebar) sidebar.classList.remove('is-drop-active');
      document.querySelectorAll('#fileTreeList .is-drop-target').forEach((el) => el.classList.remove('is-drop-target'));
    }

    function initFileTree() {
      try {
        const saved = window.localStorage.getItem('latexStudioTreeOpen');
        if (saved === '1') fileTreeOpen = true;
        else if (saved === '0') fileTreeOpen = false;
        else fileTreeOpen = window.innerWidth >= 1024;
      } catch (e) {
        fileTreeOpen = window.innerWidth >= 1024;
      }
      applyFileTreeVisibility();
      updateTreeUploadButtonHint();
      renderFileTree();

      const sidebar = document.getElementById('fileTreeSidebar');
      const list = document.getElementById('fileTreeList');

      if (list) {
        // Clicking empty space in Files sidebar deselects any folder (so toolbar Upload targets root)
        list.addEventListener('click', (e) => {
          if (e.target === list) {
            selectedFolder = '';
            updateTreeUploadButtonHint();
            renderFileTree();
          }
        });
        // Right-clicking empty space opens root context menu
        list.addEventListener('contextmenu', (e) => {
          if (e.target === list || !e.target.closest('.ls-tree-row')) {
            e.preventDefault();
            selectedFolder = '';
            updateTreeUploadButtonHint();
            renderFileTree();
            openTreeContextMenu(e, { type: 'root', path: '' });
          }
        });
        list.addEventListener('scroll', hideTreeContextMenu);
      }

      if (sidebar) {
        ['dragenter', 'dragover'].forEach((evt) => {
          sidebar.addEventListener(evt, (e) => {
            e.preventDefault();
            e.stopPropagation();
            if (e.dataTransfer) {
              e.dataTransfer.dropEffect = dragEntryPath ? 'move' : 'copy';
            }
            const folderRow = e.target && e.target.closest ? e.target.closest('.ls-tree-row[data-node-type="dir"]') : null;
            if (folderRow) {
              sidebar.classList.remove('is-drop-active');
              document.querySelectorAll('#fileTreeList .is-drop-target').forEach((el) => {
                if (el !== folderRow) el.classList.remove('is-drop-target');
              });
              if (!dragEntryPath || folderRow.dataset.path !== dragEntryPath) {
                folderRow.classList.add('is-drop-target');
              }
            } else {
              document.querySelectorAll('#fileTreeList .is-drop-target').forEach((el) => el.classList.remove('is-drop-target'));
              sidebar.classList.add('is-drop-active');
            }
          });
        });
        ['dragleave', 'drop'].forEach((evt) => {
          sidebar.addEventListener(evt, (e) => {
            e.preventDefault();
            e.stopPropagation();
            if (evt === 'drop' || !sidebar.contains(e.relatedTarget)) {
              clearTreeDropIndicators();
            }
          });
        });
        sidebar.addEventListener('drop', async (e) => {
          clearTreeDropIndicators();
          if (isReadOnlyViewer()) {
            showToast('View Only', 'Viewers cannot modify or upload files.', false);
            return;
          }
          const folderRow = e.target && e.target.closest ? e.target.closest('.ls-tree-row[data-node-type="dir"]') : null;
          // Empty area drop always targets root (''), folder row drop targets that folder!
          const targetFolder = folderRow ? (folderRow.dataset.path || '') : '';

          // 1. Internal drag-and-drop move (file or folder -> target folder or root)
          const internalPath = dragEntryPath || (e.dataTransfer ? e.dataTransfer.getData('application/x-ls-entry') : '');
          dragEntryPath = '';
          if (internalPath) {
            await moveEntryToFolder(internalPath, targetFolder);
            return;
          }

          // 2. External PC drag-and-drop (files AND nested folders via webkitGetAsEntry)
          const items = await collectDroppedItems(e.dataTransfer);
          if (items.length > 0) {
            await uploadEntriesToProject(items, targetFolder);
          }
        });
      }

      window.addEventListener('blur', hideTreeContextMenu);
    }

    function applyFileTreeVisibility() {
      const sidebar = document.getElementById('fileTreeSidebar');
      const btn = document.getElementById('toggleFileTreeBtn');
      if (sidebar) {
        if (fileTreeOpen) sidebar.classList.remove('hidden');
        else sidebar.classList.add('hidden');
      }
      if (btn) {
        btn.setAttribute('aria-expanded', String(fileTreeOpen));
        btn.classList.toggle('is-open', fileTreeOpen);
      }
    }

    function toggleFileTree() {
      fileTreeOpen = !fileTreeOpen;
      hideTreeContextMenu();
      applyFileTreeVisibility();
      try { window.localStorage.setItem('latexStudioTreeOpen', fileTreeOpen ? '1' : '0'); } catch (e) {}
      requestAnimationFrame(() => {
        syncScroll();
        if (pdfAutoFit && currentPdfDoc) fitWidth(true);
      });
    }

    function formatFileSize(bytes) {
      if (!bytes || bytes <= 0) return '0 B';
      if (bytes < 1024) return bytes + ' B';
      if (bytes < 1024 * 1024) return (bytes / 1024).toFixed(1) + ' KB';
      return (bytes / (1024 * 1024)).toFixed(2) + ' MB';
    }

    function getTreeIcon(kind, isOpen) {
      if (kind === 'folder') {
        return `<svg width="13" height="13" fill="none" stroke="currentColor" stroke-width="2" viewBox="0 0 24 24" style="color:var(--warning-text); flex-shrink:0;" aria-hidden="true"><path stroke-linecap="round" stroke-linejoin="round" d="${isOpen ? 'M5 19a2 2 0 01-2-2V7a2 2 0 012-2h4l2 2h4a2 2 0 012 2v1M5 19h14a2 2 0 002-2v-5a2 2 0 00-2-2H9a2 2 0 00-2 2v5a2 2 0 01-2 2z' : 'M3 7v10a2 2 0 002 2h14a2 2 0 002-2V9a2 2 0 00-2-2h-6l-2-2H5a2 2 0 00-2 2z'}"/></svg>`;
      }
      if (kind === 'tex') {
        return '<svg width="13" height="13" fill="none" stroke="currentColor" stroke-width="2" viewBox="0 0 24 24" style="color:var(--brand-text); flex-shrink:0;" aria-hidden="true"><path stroke-linecap="round" stroke-linejoin="round" d="M9 12h6m-6 4h6m2 5H7a2 2 0 01-2-2V5a2 2 0 012-2h5.586a1 1 0 01.707.293l5.414 5.414a1 1 0 01.293.707V19a2 2 0 01-2 2z"/></svg>';
      }
      if (kind === 'bib') {
        return '<svg width="13" height="13" fill="none" stroke="currentColor" stroke-width="2" viewBox="0 0 24 24" style="color:var(--info-text); flex-shrink:0;" aria-hidden="true"><path stroke-linecap="round" stroke-linejoin="round" d="M4 19.5A2.5 2.5 0 016.5 17H20M4 4.5A2.5 2.5 0 016.5 2H20v20H6.5A2.5 2.5 0 014 19.5v-15z"/></svg>';
      }
      if (kind === 'image') {
        return '<svg width="13" height="13" fill="none" stroke="currentColor" stroke-width="2" viewBox="0 0 24 24" style="color:#a78bfa; flex-shrink:0;" aria-hidden="true"><rect x="3" y="3" width="18" height="18" rx="2"/><circle cx="8.5" cy="8.5" r="1.5"/><path stroke-linecap="round" stroke-linejoin="round" d="M21 15l-5-5L5 21"/></svg>';
      }
      if (kind === 'pdf') {
        return '<svg width="13" height="13" fill="none" stroke="currentColor" stroke-width="2" viewBox="0 0 24 24" style="color:var(--danger-text); flex-shrink:0;" aria-hidden="true"><path stroke-linecap="round" stroke-linejoin="round" d="M7 21h10a2 2 0 002-2V9l-5-5H7a2 2 0 00-2 2v13a2 2 0 002 2z"/></svg>';
      }
      if (kind === 'data') {
        return '<svg width="13" height="13" fill="none" stroke="currentColor" stroke-width="2" viewBox="0 0 24 24" style="color:var(--success-text); flex-shrink:0;" aria-hidden="true"><path stroke-linecap="round" stroke-linejoin="round" d="M4 6h16M4 12h16M4 18h16"/></svg>';
      }
      if (kind === 'font') {
        return '<svg width="13" height="13" fill="none" stroke="currentColor" stroke-width="2" viewBox="0 0 24 24" style="color:#f472b6; flex-shrink:0;" aria-hidden="true"><path stroke-linecap="round" stroke-linejoin="round" d="M6 19L12 5l6 14M8.5 14h7"/></svg>';
      }
      return '<svg width="13" height="13" fill="none" stroke="currentColor" stroke-width="2" viewBox="0 0 24 24" style="color:var(--text-muted); flex-shrink:0;" aria-hidden="true"><path stroke-linecap="round" stroke-linejoin="round" d="M14 2H6a2 2 0 00-2 2v16a2 2 0 002 2h12a2 2 0 002-2V8z"/></svg>';
    }

    function onTreeDragStart(e, el) {
      dragEntryPath = el.dataset.path || '';
      if (e.dataTransfer) {
        e.dataTransfer.setData('application/x-ls-entry', dragEntryPath);
        e.dataTransfer.setData('text/plain', dragEntryPath);
        e.dataTransfer.effectAllowed = 'move';
      }
      el.classList.add('is-dragging');
    }

    function onTreeDragEnd(el) {
      dragEntryPath = '';
      if (el) el.classList.remove('is-dragging');
      clearTreeDropIndicators();
    }

    function renderTreeNodes(nodes, depth) {
      if (!nodes || !nodes.length) return '';
      return nodes.map((node) => {
        const padLeft = 6 + depth * 13;
        if (node.type === 'dir') {
          const isOpen = expandedFolders.has(node.path);
          const isSel = selectedFolder === node.path;
          const childrenHtml = isOpen
            ? (node.children && node.children.length
                ? renderTreeNodes(node.children, depth + 1)
                : `<div class="ls-tree-empty-hint">Empty folder</div>`)
            : '';
          return `
            <div role="treeitem" aria-expanded="${isOpen}" draggable="true" data-node-type="dir" class="ls-tree-row${isSel ? ' is-selected-dir' : ''}" style="padding-left:${padLeft}px;" data-path="${escapeHtml(node.path)}" onclick="onTreeFolderClick(this.dataset.path)" oncontextmenu="onTreeRowContextMenu(event, this)" ondragstart="onTreeDragStart(event, this)" ondragend="onTreeDragEnd(this)">
              <span class="ls-tree-chevron${isOpen ? ' is-open' : ''}" aria-hidden="true">
                <svg width="10" height="10" fill="none" stroke="currentColor" stroke-width="2.5" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" d="M9 5l7 7-7 7"/></svg>
              </span>
              ${getTreeIcon('folder', isOpen)}
              <span class="ls-tree-row-name" title="${escapeHtml(node.path)}">${escapeHtml(node.name)}</span>
              <span class="ls-tree-row-actions">
                <button class="ls-tree-act-btn" title="Rename folder" aria-label="Rename ${escapeHtml(node.name)}" data-path="${escapeHtml(node.path)}" onclick="event.stopPropagation(); openRenameEntryModal(this.dataset.path)">
                  <svg width="11" height="11" fill="none" stroke="currentColor" stroke-width="2" viewBox="0 0 24 24" aria-hidden="true"><path stroke-linecap="round" stroke-linejoin="round" d="M15.232 5.232l3.536 3.536m-2.036-5.036a2.5 2.5 0 113.536 3.536L6.5 21.036H3v-3.572L16.732 3.732z"/></svg>
                </button>
                <button class="ls-tree-act-btn danger" title="Delete folder" aria-label="Delete ${escapeHtml(node.name)}" data-path="${escapeHtml(node.path)}" onclick="event.stopPropagation(); openDeleteEntryModal(this.dataset.path)">
                  <svg width="11" height="11" fill="none" stroke="currentColor" stroke-width="2" viewBox="0 0 24 24" aria-hidden="true"><path stroke-linecap="round" stroke-linejoin="round" d="M19 7l-.867 12.142A2 2 0 0116.138 21H7.862a2 2 0 01-1.995-1.858L5 7m5 4v6m4-6v6m1-10V4a1 1 0 00-1-1h-4a1 1 0 00-1 1v3M4 7h16"/></svg>
                </button>
              </span>
            </div>
            ${childrenHtml}
          `;
        } else {
          const isActive = activeAssetPath ? (activeAssetPath === node.path) : (activeFile === node.path);
          const isDirty = !!dirtyFiles[node.path];
          const dirtyDot = isDirty ? '<span class="ls-dot ls-dot-warning" style="width:5px; height:5px;" aria-label="unsaved"></span>' : '';
          const isProtected = (depth === 0 && node.name === 'main.tex');
          const delBtn = isProtected ? '' : `
            <button class="ls-tree-act-btn danger" title="Delete file" aria-label="Delete ${escapeHtml(node.name)}" data-path="${escapeHtml(node.path)}" onclick="event.stopPropagation(); openDeleteEntryModal(this.dataset.path)">
              <svg width="11" height="11" fill="none" stroke="currentColor" stroke-width="2" viewBox="0 0 24 24" aria-hidden="true"><path stroke-linecap="round" stroke-linejoin="round" d="M19 7l-.867 12.142A2 2 0 0116.138 21H7.862a2 2 0 01-1.995-1.858L5 7m5 4v6m4-6v6m1-10V4a1 1 0 00-1-1h-4a1 1 0 00-1 1v3M4 7h16"/></svg>
            </button>`;
          return `
            <div role="treeitem" aria-selected="${isActive}" draggable="true" data-node-type="file" class="ls-tree-row${isActive ? ' is-active' : ''}" style="padding-left:${padLeft + 14}px;" data-path="${escapeHtml(node.path)}" data-kind="${escapeHtml(node.kind || 'file')}" data-size="${node.size || 0}" data-editable="${node.editable ? '1' : '0'}" onclick="onTreeFileClick(this.dataset.path, this.dataset.kind, Number(this.dataset.size||0), this.dataset.editable==='1')" oncontextmenu="onTreeRowContextMenu(event, this)" ondragstart="onTreeDragStart(event, this)" ondragend="onTreeDragEnd(this)">
              ${getTreeIcon(node.kind || 'file', false)}
              <span class="ls-tree-row-name" title="${escapeHtml(node.path)} (${formatFileSize(node.size || 0)})">${escapeHtml(node.name)}</span>
              ${dirtyDot}
              <span class="ls-tree-row-actions">
                <button class="ls-tree-act-btn" title="Rename" aria-label="Rename ${escapeHtml(node.name)}" data-path="${escapeHtml(node.path)}" onclick="event.stopPropagation(); openRenameEntryModal(this.dataset.path)">
                  <svg width="11" height="11" fill="none" stroke="currentColor" stroke-width="2" viewBox="0 0 24 24" aria-hidden="true"><path stroke-linecap="round" stroke-linejoin="round" d="M15.232 5.232l3.536 3.536m-2.036-5.036a2.5 2.5 0 113.536 3.536L6.5 21.036H3v-3.572L16.732 3.732z"/></svg>
                </button>
                ${delBtn}
              </span>
            </div>
          `;
        }
      }).join('');
    }

    function renderFileTree() {
      const list = document.getElementById('fileTreeList');
      if (!list) return;
      updateTreeUploadButtonHint();
      if (!projectTree || !projectTree.length) {
        list.innerHTML = '<div class="ls-tree-empty-hint" style="padding-left:10px;">No files found.</div>';
        return;
      }
      list.innerHTML = renderTreeNodes(projectTree, 0);
    }

    function onTreeFolderClick(folderPath) {
      selectedFolder = folderPath;
      if (expandedFolders.has(folderPath)) expandedFolders.delete(folderPath);
      else expandedFolders.add(folderPath);
      renderFileTree();
    }

    async function onTreeFileClick(filePath, kind, size, editable) {
      const parts = filePath.split('/');
      selectedFolder = parts.length > 1 ? parts.slice(0, -1).join('/') : '';
      if (editable) {
        closeAssetPreview();
        if (!pureCloudMode && fileContents[filePath] === undefined && backendOnline) {
          await switchProject(currentProjectId, { forceReload: true });
        }
        switchTab(filePath);
        renderFileTree();
        return;
      }
      if (kind === 'image' || kind === 'pdf') {
        openAssetPreview(filePath, kind, size);
        renderFileTree();
        return;
      }
      showToast("Binary / Non-Editable File", filePath, false);
    }

    /* =====================================================================
       RIGHT-CLICK CONTEXT MENU (Root, Folder, File)
       ===================================================================== */
    function hideTreeContextMenu() {
      const menu = document.getElementById('treeContextMenu');
      if (menu) menu.classList.add('hidden');
    }

    function onTreeRowContextMenu(e, el) {
      e.preventDefault();
      e.stopPropagation();
      const type = el.dataset.nodeType || 'file';
      const relPath = el.dataset.path || '';
      if (type === 'dir') {
        selectedFolder = relPath;
        renderFileTree();
      }
      openTreeContextMenu(e, {
        type,
        path: relPath,
        kind: el.dataset.kind || 'file',
        size: Number(el.dataset.size || 0),
        editable: el.dataset.editable === '1',
      });
    }

    function ctxIcon(d) {
      return `<svg width="13" height="13" fill="none" stroke="currentColor" stroke-width="2" viewBox="0 0 24 24" aria-hidden="true">${d}</svg>`;
    }

    function openTreeContextMenu(e, target) {
      const menu = document.getElementById('treeContextMenu');
      if (!menu) return;

      const items = [];
      const addBtn = (label, iconSvg, actionFn, danger = false) => {
        const b = document.createElement('button');
        b.type = 'button';
        b.setAttribute('role', 'menuitem');
        b.className = 'ls-ctx-item' + (danger ? ' is-danger' : '');
        b.innerHTML = `${ctxIcon(iconSvg)}<span>${escapeHtml(label)}</span>`;
        b.onclick = () => { hideTreeContextMenu(); actionFn(); };
        items.push(b);
      };
      const addSep = () => {
        const s = document.createElement('div');
        s.className = 'ls-ctx-sep';
        items.push(s);
      };

      const icFile = '<path stroke-linecap="round" stroke-linejoin="round" d="M14 2H6a2 2 0 00-2 2v16a2 2 0 002 2h12a2 2 0 002-2V8z"/><path stroke-linecap="round" stroke-linejoin="round" d="M14 2v6h6"/>';
      const icFolder = '<path stroke-linecap="round" stroke-linejoin="round" d="M3 7v10a2 2 0 002 2h14a2 2 0 002-2V9a2 2 0 00-2-2h-6l-2-2H5a2 2 0 00-2 2z"/>';
      const icUpload = '<path stroke-linecap="round" stroke-linejoin="round" d="M4 16v2a2 2 0 002 2h12a2 2 0 002-2v-2M12 4v12m0-12L8 8m4-4l4 4"/>';
      const icRename = '<path stroke-linecap="round" stroke-linejoin="round" d="M15.232 5.232l3.536 3.536m-2.036-5.036a2.5 2.5 0 113.536 3.536L6.5 21.036H3v-3.572L16.732 3.732z"/>';
      const icDelete = '<path stroke-linecap="round" stroke-linejoin="round" d="M19 7l-.867 12.142A2 2 0 0116.138 21H7.862a2 2 0 01-1.995-1.858L5 7m5 4v6m4-6v6m1-10V4a1 1 0 00-1-1h-4a1 1 0 00-1 1v3M4 7h16"/>';
      const icRefresh = '<path stroke-linecap="round" stroke-linejoin="round" d="M4 4v5h.582m15.356 2A8.001 8.001 0 004.582 9m0 0H9m11 11v-5h-.581m0 0a8.003 8.003 0 01-15.357-2m15.357 2H15"/>';
      const icMove = '<path stroke-linecap="round" stroke-linejoin="round" d="M3 10h10a8 8 0 018 8v2M3 10l6 6m-6-6l6-6"/>';
      const icCopy = '<rect x="9" y="9" width="13" height="13" rx="2"/><path d="M5 15H4a2 2 0 01-2-2V4a2 2 0 012-2h9a2 2 0 012 2v1"/>';

      menu.innerHTML = '';
      const head = document.createElement('div');
      head.className = 'ls-ctx-head';
      head.textContent = target.type === 'root' ? 'Project Root (/)' : target.path;
      menu.appendChild(head);

      const ro = isReadOnlyViewer();
      if (target.type === 'root') {
        if (!ro) {
          addBtn('New File', icFile, () => openCreateFileModal(''));
          if (!pureCloudMode) addBtn('New Folder', icFolder, () => openCreateFolderModal(''));
          addSep();
          addBtn('Upload Files', icUpload, () => triggerAssetUpload(''));
          addBtn('Upload Folder', icFolder, () => triggerFolderUpload(''));
          addSep();
        }
        addBtn('Refresh Tree', icRefresh, () => refreshProjectTree());
      } else if (target.type === 'dir') {
        if (!ro) {
          addBtn('New File Here', icFile, () => openCreateFileModal(target.path));
          if (!pureCloudMode) addBtn('New Subfolder', icFolder, () => openCreateFolderModal(target.path));
          addSep();
          addBtn('Upload Files Here', icUpload, () => triggerAssetUpload(target.path));
          addBtn('Upload Folder Here', icFolder, () => triggerFolderUpload(target.path));
          addSep();
          addBtn('Rename', icRename, () => openRenameEntryModal(target.path));
          if (target.path.includes('/')) {
            addBtn('Move to Root', icMove, () => moveEntryToFolder(target.path, ''));
          }
          addBtn('Delete Folder', icDelete, () => openDeleteEntryModal(target.path), true);
        } else {
          addBtn('Refresh Tree', icRefresh, () => refreshProjectTree());
        }
      } else {
        if (target.editable || target.kind === 'image' || target.kind === 'pdf') {
          addBtn(target.editable ? 'Open in Editor' : 'Preview', icFile, () => onTreeFileClick(target.path, target.kind, target.size, target.editable));
        }
        addBtn(
          (target.kind === 'image' || target.kind === 'pdf') ? 'Copy \\includegraphics' : 'Copy Path',
          icCopy,
          () => {
            const snippet = (target.kind === 'image' || target.kind === 'pdf')
              ? `\\includegraphics[width=\\linewidth]{${target.path}}`
              : target.path;
            copyTextWithFallback(snippet, () => showToast('Copied!', snippet, false));
          }
        );
        if (!ro) {
          addSep();
          addBtn('Rename', icRename, () => openRenameEntryModal(target.path));
          if (target.path.includes('/')) {
            addBtn('Move to Root', icMove, () => moveEntryToFolder(target.path, ''));
          }
          if (target.path !== 'main.tex') {
            addBtn('Delete', icDelete, () => openDeleteEntryModal(target.path), true);
          }
        }
      }

      items.forEach((el) => menu.appendChild(el));
      menu.classList.remove('hidden');

      const rect = menu.getBoundingClientRect();
      const maxX = Math.max(8, window.innerWidth - rect.width - 8);
      const maxY = Math.max(8, window.innerHeight - rect.height - 8);
      menu.style.left = Math.min(Math.max(8, e.clientX), maxX) + 'px';
      menu.style.top = Math.min(Math.max(8, e.clientY), maxY) + 'px';
    }

    function _remapPrefixedPaths(oldP, newP) {
      const remapDict = (dict) => {
        const out = {};
        for (const k of Object.keys(dict)) {
          if (k === oldP) out[newP] = dict[k];
          else if (k.startsWith(oldP + '/')) out[newP + k.slice(oldP.length)] = dict[k];
          else out[k] = dict[k];
        }
        return out;
      };
      fileContents = remapDict(fileContents);
      diskHashes = remapDict(diskHashes);
      dirtyFiles = remapDict(dirtyFiles);
      if (activeFile === oldP) activeFile = newP;
      else if (activeFile.startsWith(oldP + '/')) activeFile = newP + activeFile.slice(oldP.length);
      document.getElementById('currentFileNameBadge').innerText = activeFile;
      if (activeAssetPath === oldP) activeAssetPath = newP;
      else if (activeAssetPath && activeAssetPath.startsWith(oldP + '/')) activeAssetPath = newP + activeAssetPath.slice(oldP.length);
      if (activeAssetPath) {
        const pathEl = document.getElementById('assetPreviewPath');
        if (pathEl) pathEl.textContent = activeAssetPath;
      }
      if (selectedFolder === oldP) selectedFolder = newP;
      else if (selectedFolder.startsWith(oldP + '/')) selectedFolder = newP + selectedFolder.slice(oldP.length);
    }

    async function moveEntryToFolder(sourcePath, targetFolder) {
      if (isReadOnlyViewer()) { showToast('View Only', 'Viewers cannot move files.', false); return; }
      if (!sourcePath) return;
      const dest = (targetFolder || '').replace(/\\\\/g, '/').replace(/^\\/+|\\/+$/g, '');
      if (pureCloudMode && activeCloudProjectId) {
        try {
          const data = await cloudFetch(`/projects/${encodeURIComponent(activeCloudProjectId)}/entries/move`, {
            method: 'POST',
            body: JSON.stringify({ source_path: sourcePath, target_folder: dest }),
          });
          activeCloudRevision = data.cloud_revision || activeCloudRevision;
          _remapPrefixedPaths(data.old_path, data.new_path);
          if (dest) expandedFolders.add(dest);
          await refreshProjectTree();
          renderEditorTabs();
          showToast('Moved!', `${data.old_path} → ${dest ? dest + '/' : 'root'}`, false);
        } catch (err) {
          showErrorDrawer('Move failed: ' + err.message);
        }
        return;
      }
      if (!backendOnline) {
        showErrorDrawer("Backend server offline. Start LaTeX Studio server to move files or folders.");
        return;
      }
      try {
        const res = await fetch(`${API_BASE}/api/projects/${encodeURIComponent(currentProjectId)}/entries/move`, {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ source_path: sourcePath, target_folder: dest })
        });
        const data = await res.json();
        if (!res.ok) throw new Error(data.detail || 'Move failed');
        if (!data.moved) return;

        projectTree = data.tree || projectTree;
        currentTreeHash = data.tree_hash || currentTreeHash;
        projectFiles = data.files || projectFiles;
        _remapPrefixedPaths(data.old_path, data.new_path);
        if (dest) expandedFolders.add(dest);
        renderEditorTabs();
        renderFileTree();
        showToast('Moved!', `${data.old_path} → ${dest ? dest + '/' : 'root'}`, false);
      } catch (err) {
        showErrorDrawer('Move failed: ' + err.message);
      }
    }

    async function openAssetPreview(relPath, kind, size) {
      activeAssetPath = relPath;
      const panel = document.getElementById('assetPreviewPanel');
      const pathEl = document.getElementById('assetPreviewPath');
      const infoEl = document.getElementById('assetPreviewInfo');
      const stage = document.getElementById('assetPreviewStage');
      if (!panel || !stage) return;

      pathEl.textContent = relPath;
      infoEl.textContent = `${kind.toUpperCase()} • ${formatFileSize(size)}`;
      panel.classList.remove('hidden');

      if (pureCloudMode && activeCloudProjectId) {
        stage.innerHTML = '<div style="font-size:12px; color:var(--text-muted);">Loading cloud asset...</div>';
        try {
          const d = await cloudFetch(`/projects/${encodeURIComponent(activeCloudProjectId)}/assets?path=${encodeURIComponent(relPath)}&format=base64`);
          const dataUrl = `data:${d.mime || 'application/octet-stream'};base64,${d.data_base64 || ''}`;
          if (kind === 'image') {
            stage.innerHTML = '';
            const img = document.createElement('img');
            img.alt = relPath;
            img.onload = () => { infoEl.textContent = `${img.naturalWidth} × ${img.naturalHeight} px • ${formatFileSize(size)}`; };
            img.src = dataUrl;
            stage.appendChild(img);
          } else {
            stage.innerHTML = `<iframe src="${dataUrl}" title="${escapeHtml(relPath)}" style="width:100%; height:100%; border:none; border-radius:6px; background:#fff;"></iframe>`;
          }
        } catch (err) {
          stage.innerHTML = `<div style="font-size:12px; color:var(--danger-text);">Could not load cloud asset: ${escapeHtml(err.message)}</div>`;
        }
        return;
      }

      if (!backendOnline) {
        stage.innerHTML = '<div style="font-size:12px; color:var(--text-muted);">Start backend server to preview local figure files.</div>';
        return;
      }
      const url = `${API_BASE}/api/projects/${encodeURIComponent(currentProjectId)}/assets?path=${encodeURIComponent(relPath)}&t=${Date.now()}`;
      if (kind === 'image') {
        stage.innerHTML = '';
        const img = document.createElement('img');
        img.alt = relPath;
        img.onload = () => {
          infoEl.textContent = `${img.naturalWidth} × ${img.naturalHeight} px • ${formatFileSize(size)}`;
        };
        img.onerror = () => {
          stage.innerHTML = '<div style="font-size:12px; color:var(--danger-text);">Could not load image preview.</div>';
        };
        img.src = url;
        stage.appendChild(img);
      } else {
        stage.innerHTML = `<iframe src="${url}" title="${escapeHtml(relPath)}" style="width:100%; height:100%; border:none; border-radius:6px; background:#fff;"></iframe>`;
      }
    }

    function closeAssetPreview() {
      activeAssetPath = null;
      const panel = document.getElementById('assetPreviewPanel');
      if (panel) panel.classList.add('hidden');
      renderFileTree();
    }

    function copyIncludeGraphics() {
      if (!activeAssetPath) return;
      const snippet = `\\includegraphics[width=\\linewidth]{${activeAssetPath}}`;
      copyTextWithFallback(snippet, () => showToast("Copied LaTeX Snippet!", snippet, false));
    }

    async function refreshProjectTree() {
      if (pureCloudMode && activeCloudProjectId) {
        try {
          const data = await cloudFetch(`/projects/${encodeURIComponent(activeCloudProjectId)}`);
          const textFiles = (data.files || []).filter((f) => f.kind === 'text');
          projectFiles = textFiles.map((f) => f.path);
          projectTree = buildTreeFromCloudFiles(data.files || []);
          for (const f of textFiles) {
            if (!dirtyFiles[f.path]) {
              fileContents[f.path] = f.content_text || '';
              diskHashes[f.path] = f.sha256 || '';
            }
          }
          renderEditorTabs();
          renderFileTree();
        } catch (err) {}
        return;
      }
      if (!backendOnline || !currentProjectId) return;
      try {
        const res = await fetch(`${API_BASE}/api/projects/${encodeURIComponent(currentProjectId)}/tree`, { cache: 'no-store' });
        if (res.ok) {
          const data = await res.json();
          projectTree = data.tree || [];
          currentTreeHash = data.tree_hash || currentTreeHash;
          renderFileTree();
        }
      } catch (err) {}
    }

    function openCreateFileModal(explicitFolder) {
      const baseFolder = explicitFolder !== undefined ? explicitFolder : selectedFolder;
      entryModalState = { mode: 'file', path: '' };
      document.getElementById('entryModalTitleText').innerText = 'New File';
      document.getElementById('entryModalLabel').innerText = 'File Path (e.g. sections/intro.tex)';
      document.getElementById('entryModalHelp').innerText = 'Defaults to .tex if no extension is provided. Parent folders are created automatically.';
      document.getElementById('submitEntryModalBtn').innerText = 'Create File';
      document.getElementById('entryModalInput').value = baseFolder ? `${baseFolder}/` : '';
      openModalEl('entryModal', 'entryModalInput');
    }

    function openCreateFolderModal(explicitFolder) {
      const baseFolder = explicitFolder !== undefined ? explicitFolder : selectedFolder;
      entryModalState = { mode: 'folder', path: '' };
      document.getElementById('entryModalTitleText').innerText = 'New Folder';
      document.getElementById('entryModalLabel').innerText = 'Folder Name or Path';
      document.getElementById('entryModalHelp').innerText = 'Example: figures, sections, or sections/appendix.';
      document.getElementById('submitEntryModalBtn').innerText = 'Create Folder';
      document.getElementById('entryModalInput').value = baseFolder ? `${baseFolder}/` : '';
      openModalEl('entryModal', 'entryModalInput');
    }

    function openRenameEntryModal(relPath) {
      const baseName = relPath.split('/').pop();
      entryModalState = { mode: 'rename', path: relPath };
      document.getElementById('entryModalTitleText').innerText = 'Rename';
      document.getElementById('entryModalLabel').innerText = `New name for "${baseName}"`;
      document.getElementById('entryModalHelp').innerText = 'Renaming updates the file or folder directly inside your project directory.';
      document.getElementById('submitEntryModalBtn').innerText = 'Rename';
      document.getElementById('entryModalInput').value = baseName;
      openModalEl('entryModal', 'entryModalInput');
    }

    function closeEntryModal() {
      closeModalEl('entryModal');
    }

    async function submitEntryModal() {
      if (isReadOnlyViewer()) { showToast('View Only', 'Viewers cannot modify files.', false); return; }
      const val = document.getElementById('entryModalInput').value.trim();
      if (!val) return showErrorDrawer("Please enter a valid name or path.");
      const btn = document.getElementById('submitEntryModalBtn');
      btn.disabled = true;
      try {
        if (pureCloudMode && activeCloudProjectId) {
          if (entryModalState.mode === 'file') {
            const data = await cloudFetch(`/projects/${encodeURIComponent(activeCloudProjectId)}/entries/create`, {
              method: 'POST',
              body: JSON.stringify({ path: val, content_text: '' }),
            });
            activeCloudRevision = data.cloud_revision || activeCloudRevision;
            fileContents[data.path] = '';
            diskHashes[data.path] = data.sha256 || '';
            if (!projectFiles.includes(data.path)) projectFiles.push(data.path);
            const parts = data.path.split('/');
            if (parts.length > 1) expandedFolders.add(parts.slice(0, -1).join('/'));
            await refreshProjectTree();
            closeEntryModal();
            closeAssetPreview();
            switchTab(data.path);
            showToast("File Created!", data.path, false);
          } else if (entryModalState.mode === 'folder') {
            showToast('Cloud Folders', 'Create a file inside a folder path like sections/intro.tex.', false);
            closeEntryModal();
          } else if (entryModalState.mode === 'rename') {
            const data = await cloudFetch(`/projects/${encodeURIComponent(activeCloudProjectId)}/entries/rename`, {
              method: 'POST',
              body: JSON.stringify({ old_path: entryModalState.path, new_name: val }),
            });
            activeCloudRevision = data.cloud_revision || activeCloudRevision;
            _remapPrefixedPaths(data.old_path, data.new_path);
            await refreshProjectTree();
            closeEntryModal();
            renderEditorTabs();
            showToast("Renamed!", `${data.old_path} → ${data.new_path}`, false);
          }
          return;
        }
        if (entryModalState.mode === 'file') {
          const res = await fetch(`${API_BASE}/api/projects/${encodeURIComponent(currentProjectId)}/files/create`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ path: val, content: '' })
          });
          const data = await res.json();
          if (!res.ok) throw new Error(data.detail || 'Could not create file');
          projectTree = data.tree || projectTree;
          currentTreeHash = data.tree_hash || currentTreeHash;
          projectFiles = data.files || projectFiles;
          fileContents[data.path] = data.content || '';
          diskHashes[data.path] = data.file_hash || '';
          const parts = data.path.split('/');
          if (parts.length > 1) expandedFolders.add(parts.slice(0, -1).join('/'));
          closeEntryModal();
          closeAssetPreview();
          switchTab(data.path);
          renderFileTree();
          showToast("File Created!", data.path, false);
        } else if (entryModalState.mode === 'folder') {
          const res = await fetch(`${API_BASE}/api/projects/${encodeURIComponent(currentProjectId)}/folders/create`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ path: val })
          });
          const data = await res.json();
          if (!res.ok) throw new Error(data.detail || 'Could not create folder');
          projectTree = data.tree || projectTree;
          currentTreeHash = data.tree_hash || currentTreeHash;
          expandedFolders.add(data.path);
          selectedFolder = data.path;
          closeEntryModal();
          renderFileTree();
          showToast("Folder Created!", data.path, false);
        } else if (entryModalState.mode === 'rename') {
          const res = await fetch(`${API_BASE}/api/projects/${encodeURIComponent(currentProjectId)}/entries/rename`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ path: entryModalState.path, new_name: val })
          });
          const data = await res.json();
          if (!res.ok) throw new Error(data.detail || 'Could not rename entry');
          projectTree = data.tree || projectTree;
          currentTreeHash = data.tree_hash || currentTreeHash;
          projectFiles = data.files || projectFiles;
          _remapPrefixedPaths(data.old_path, data.new_path);
          closeEntryModal();
          renderEditorTabs();
          renderFileTree();
          showToast("Renamed!", `${data.old_path} → ${data.new_path}`, false);
        }
      } catch (err) {
        showErrorDrawer(err.message);
      } finally {
        btn.disabled = false;
      }
    }

    function openDeleteEntryModal(relPath) {
      entryDeleteTarget = relPath;
      document.getElementById('entryDeleteNameDisplay').innerText = relPath;
      openModalEl('entryDeleteModal', 'submitEntryDeleteBtn');
    }

    function closeEntryDeleteModal() {
      closeModalEl('entryDeleteModal');
    }

    async function submitEntryDelete() {
      if (isReadOnlyViewer()) { showToast('View Only', 'Viewers cannot delete files.', false); return; }
      if (!entryDeleteTarget) return;
      const targetDel = entryDeleteTarget;
      const btn = document.getElementById('submitEntryDeleteBtn');
      btn.disabled = true;
      const _purgeDeletedPrefix = (p) => {
        Object.keys(fileContents).forEach((k) => { if (k === p || k.startsWith(p + '/')) delete fileContents[k]; });
        Object.keys(dirtyFiles).forEach((k) => { if (k === p || k.startsWith(p + '/')) delete dirtyFiles[k]; });
        Object.keys(diskHashes).forEach((k) => { if (k === p || k.startsWith(p + '/')) delete diskHashes[k]; });
        if (activeAssetPath === p || (activeAssetPath && activeAssetPath.startsWith(p + '/'))) closeAssetPreview();
      };
      try {
        if (pureCloudMode && activeCloudProjectId) {
          const data = await cloudFetch(`/projects/${encodeURIComponent(activeCloudProjectId)}/entries/delete`, {
            method: 'POST',
            body: JSON.stringify({ path: targetDel }),
          });
          activeCloudRevision = data.cloud_revision || activeCloudRevision;
          _purgeDeletedPrefix(targetDel);
          await refreshProjectTree();
          if (activeFile === targetDel || activeFile.startsWith(targetDel + '/')) {
            switchTab(projectFiles.includes('main.tex') ? 'main.tex' : (projectFiles[0] || 'main.tex'));
          }
          closeEntryDeleteModal();
          renderEditorTabs();
          showToast("Deleted", targetDel, false);
          return;
        }
        const res = await fetch(`${API_BASE}/api/projects/${encodeURIComponent(currentProjectId)}/entries/delete`, {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ path: targetDel })
        });
        const data = await res.json();
        if (!res.ok) throw new Error(data.detail || 'Delete failed');
        projectTree = data.tree || projectTree;
        currentTreeHash = data.tree_hash || currentTreeHash;
        projectFiles = data.files || projectFiles;
        _purgeDeletedPrefix(targetDel);
        if (activeFile === targetDel || activeFile.startsWith(targetDel + '/')) {
          switchTab(projectFiles.includes('main.tex') ? 'main.tex' : (projectFiles[0] || 'main.tex'));
        }
        closeEntryDeleteModal();
        renderEditorTabs();
        renderFileTree();
        showToast("Deleted", targetDel, false);
      } catch (err) {
        showErrorDrawer(err.message);
      } finally {
        btn.disabled = false;
      }
    }

    function triggerAssetUpload(explicitFolder) {
      uploadTargetFolder = explicitFolder !== undefined ? explicitFolder : (selectedFolder || '');
      const inp = document.getElementById('assetUploadInput');
      if (inp) {
        inp.value = '';
        inp.click();
      }
    }

    function triggerFolderUpload(explicitFolder) {
      uploadTargetFolder = explicitFolder !== undefined ? explicitFolder : (selectedFolder || '');
      const inp = document.getElementById('folderUploadInput');
      if (inp) {
        inp.value = '';
        inp.click();
      }
    }

    function handleAssetUploadInput(fileList) {
      if (!fileList || !fileList.length) return;
      const items = Array.from(fileList).map((f) => ({ file: f, relativePath: f.name }));
      uploadEntriesToProject(items, uploadTargetFolder || '');
    }

    function handleFolderUploadInput(fileList) {
      if (!fileList || !fileList.length) return;
      const items = Array.from(fileList).map((f) => ({
        file: f,
        relativePath: (f.webkitRelativePath || f.name).replace(/\\\\/g, '/'),
      }));
      uploadEntriesToProject(items, uploadTargetFolder || '');
    }

    function readEntryRecursive(entry, prefix) {
      return new Promise((resolve) => {
        if (!entry) return resolve([]);
        if (entry.isFile) {
          entry.file(
            (file) => resolve([{ file, relativePath: prefix ? `${prefix}/${file.name}` : file.name }]),
            () => resolve([])
          );
        } else if (entry.isDirectory) {
          const reader = entry.createReader();
          const dirPrefix = prefix ? `${prefix}/${entry.name}` : entry.name;
          const allEntries = [];
          const readBatch = () => {
            reader.readEntries(async (batch) => {
              if (!batch || batch.length === 0) {
                const nested = await Promise.all(allEntries.map((child) => readEntryRecursive(child, dirPrefix)));
                resolve(nested.flat());
                return;
              }
              allEntries.push(...batch);
              readBatch();
            }, () => resolve([]));
          };
          readBatch();
        } else {
          resolve([]);
        }
      });
    }

    async function collectDroppedItems(dataTransfer) {
      if (!dataTransfer) return [];
      const dtItems = dataTransfer.items ? Array.from(dataTransfer.items) : [];
      const entries = dtItems
        .map((it) => (it && typeof it.webkitGetAsEntry === 'function') ? it.webkitGetAsEntry() : null)
        .filter(Boolean);
      if (entries.length > 0) {
        const chunks = await Promise.all(entries.map((en) => readEntryRecursive(en, '')));
        return chunks.flat();
      }
      const files = dataTransfer.files ? Array.from(dataTransfer.files) : [];
      return files.map((f) => ({ file: f, relativePath: f.name }));
    }

    function readFileAsBase64(file) {
      return new Promise((resolve, reject) => {
        const reader = new FileReader();
        reader.onload = () => resolve(String(reader.result || ''));
        reader.onerror = () => reject(new Error('Failed to read ' + file.name));
        reader.readAsDataURL(file);
      });
    }

    async function uploadEntriesToProject(items, targetFolder) {
      if (isReadOnlyViewer()) { showToast('View Only', 'Viewers cannot upload files.', false); return; }
      const folder = (targetFolder || '').replace(/\\\\/g, '/').replace(/^\\/+|\\/+$/g, '');
      if (pureCloudMode && activeCloudProjectId) {
        try {
          const payloadFiles = [];
          for (const it of items) {
            const b64 = await readFileAsBase64(it.file);
            const relBase = String(it.relativePath || it.file.name).replace(/\\\\/g, '/').replace(/^\\/+/, '');
            const fullPath = folder ? `${folder}/${relBase}` : relBase;
            payloadFiles.push({ path: fullPath, data_base64: b64 });
          }
          const data = await cloudFetch(`/projects/${encodeURIComponent(activeCloudProjectId)}/files/upload`, {
            method: 'POST',
            body: JSON.stringify({ files: payloadFiles }),
          });
          activeCloudRevision = data.cloud_revision || activeCloudRevision;
          if (folder) { expandedFolders.add(folder); selectedFolder = folder; }
          if (data.saved && data.saved.length) {
            data.saved.forEach((s) => {
              const p = typeof s === 'string' ? s : s.path;
              const parts = String(p || '').split('/');
              if (parts.length > 1) expandedFolders.add(parts.slice(0, -1).join('/'));
            });
            showToast(`Uploaded ${data.saved.length} item${data.saved.length > 1 ? 's' : ''}`, 'Synced to cloud project.', false);
          }
          if (data.skipped && data.skipped.length) {
            showErrorDrawer(`Skipped restricted or oversized files: ${data.skipped.join(', ')}`);
          }
          await refreshProjectTree();
        } catch (err) {
          showErrorDrawer("Cloud upload failed: " + err.message);
        }
        return;
      }
      if (!backendOnline) {
        showErrorDrawer("Backend server offline. Start LaTeX Studio server to upload files or folders.");
        return;
      }
      try {
        const payloadFiles = [];
        for (const it of items) {
          const b64 = await readFileAsBase64(it.file);
          payloadFiles.push({
            name: it.file.name,
            relative_path: it.relativePath || it.file.name,
            data_base64: b64,
          });
        }
        const res = await fetch(`${API_BASE}/api/projects/${encodeURIComponent(currentProjectId)}/files/upload`, {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ folder, files: payloadFiles })
        });
        const data = await res.json();
        if (!res.ok) throw new Error(data.detail || 'Upload failed');
        projectTree = data.tree || projectTree;
        currentTreeHash = data.tree_hash || currentTreeHash;
        projectFiles = data.files || projectFiles;
        if (folder) {
          expandedFolders.add(folder);
          selectedFolder = folder;
        }
        // Auto-expand top-level uploaded subfolders so user immediately sees uploaded folder contents
        if (data.saved && data.saved.length) {
          for (const rel of data.saved) {
            const parts = rel.split('/');
            if (parts.length > 1) expandedFolders.add(parts.slice(0, -1).join('/'));
          }
        }
        renderEditorTabs();
        renderFileTree();
        if (data.saved && data.saved.length) {
          const destLabel = folder ? `${folder}/` : 'root/';
          showToast(
            `Uploaded ${data.saved.length} item${data.saved.length > 1 ? 's' : ''} to ${destLabel}`,
            data.saved.length === 1 ? data.saved[0] : `${data.saved[0]} (+${data.saved.length - 1} more)`,
            false
          );
        }
        if (data.skipped && data.skipped.length) {
          showErrorDrawer(`Skipped restricted or oversized files: ${data.skipped.join(', ')}`);
        }
        await checkDiskSync();
      } catch (err) {
        showErrorDrawer("Upload failed: " + err.message);
      }
    }

    async function uploadFilesToProject(fileList, targetFolder) {
      const items = Array.from(fileList || []).map((f) => ({ file: f, relativePath: f.name }));
      return uploadEntriesToProject(items, targetFolder || '');
    }

    /* =====================================================================
       DRAGGABLE SPLIT-PANE RESIZER (Pointer + Keyboard + Auto-Align)
       ===================================================================== */
    function clampSplitPct(pct, containerWidth) {
      let minPct = 20;
      let maxPct = 80;
      if (containerWidth && containerWidth > 0) {
        minPct = Math.max(20, Math.min(45, (180 / containerWidth) * 100));
        maxPct = Math.min(80, Math.max(55, 100 - (200 / containerWidth) * 100));
      }
      return Math.max(minPct, Math.min(maxPct, pct));
    }

    function applySplitPct(pct, opts = {}) {
      const splitEl = document.getElementById('studioSplit');
      const editorPane = splitEl ? splitEl.querySelector('.ls-editor-pane') : null;
      const handle = document.getElementById('splitResizer');
      const tooltip = document.getElementById('splitRatioTooltip');
      if (!splitEl || !handle) return;

      const totalW = splitEl.getBoundingClientRect().width || window.innerWidth || 1000;
      splitPct = clampSplitPct(pct, totalW);
      const pctStr = splitPct.toFixed(2) + '%';
      const rounded = Math.round(splitPct);
      splitEl.style.setProperty('--split-pct', pctStr);
      if (editorPane) {
        editorPane.style.flexBasis = pctStr;
        editorPane.style.width = pctStr;
      }
      handle.setAttribute('aria-valuenow', String(rounded));
      if (tooltip) {
        tooltip.textContent = `${rounded}% / ${100 - rounded}%`;
        tooltip.style.left = pctStr;
      }
      if (opts.persist) {
        try { window.localStorage.setItem('latexStudioSplitPct', String(splitPct.toFixed(2))); } catch (e) {}
      }
      if (opts.align) {
        void splitEl.offsetWidth;
        requestAnimationFrame(() => {
          syncScroll();
          if (currentPdfDoc) fitWidth(true);
        });
      }
    }

    function initSplitResizer() {
      const splitEl = document.getElementById('studioSplit');
      const handle = document.getElementById('splitResizer');
      const tooltip = document.getElementById('splitRatioTooltip');
      if (!splitEl || !handle) return;

      try {
        const saved = parseFloat(window.localStorage.getItem('latexStudioSplitPct'));
        if (!isNaN(saved) && saved >= 20 && saved <= 80) {
          splitPct = saved;
        }
      } catch (e) {}
      applySplitPct(splitPct);

      let dragging = false;
      let activePointerId = null;
      let rafId = null;
      let latestPct = splitPct;

      const finishDrag = () => {
        if (!dragging) return;
        dragging = false;
        activePointerId = null;
        if (rafId) { cancelAnimationFrame(rafId); rafId = null; }
        splitEl.classList.remove('is-resizing');
        if (tooltip) tooltip.classList.add('hidden');
        pdfAutoFit = true;
        applySplitPct(latestPct, { persist: true, align: true });
      };

      handle.addEventListener('pointerdown', (e) => {
        if (e.button !== 0 && e.pointerType === 'mouse') return;
        e.preventDefault();
        dragging = true;
        activePointerId = e.pointerId;
        splitEl.classList.add('is-resizing');
        if (tooltip) tooltip.classList.remove('hidden');
        try { handle.setPointerCapture(e.pointerId); } catch (err) {}
      });

      handle.addEventListener('pointermove', (e) => {
        if (!dragging || (activePointerId !== null && e.pointerId !== activePointerId)) return;
        const rect = splitEl.getBoundingClientRect();
        if (rect.width <= 0) return;
        latestPct = clampSplitPct(((e.clientX - rect.left) / rect.width) * 100, rect.width);
        if (!rafId) {
          rafId = requestAnimationFrame(() => {
            rafId = null;
            applySplitPct(latestPct);
            syncScroll();
          });
        }
      });

      handle.addEventListener('pointerup', (e) => {
        if (activePointerId !== null && e.pointerId !== activePointerId) return;
        try { handle.releasePointerCapture(e.pointerId); } catch (err) {}
        finishDrag();
      });
      handle.addEventListener('pointercancel', finishDrag);
      window.addEventListener('blur', finishDrag);

      // Double-click resets cleanly to balanced 46% / 54% default
      handle.addEventListener('dblclick', () => {
        pdfAutoFit = true;
        latestPct = 46;
        applySplitPct(46, { persist: true, align: true });
      });

      // Full keyboard accessibility
      handle.addEventListener('keydown', (e) => {
        const step = e.shiftKey ? 5 : 2;
        let next = null;
        if (e.key === 'ArrowLeft') next = splitPct - step;
        else if (e.key === 'ArrowRight') next = splitPct + step;
        else if (e.key === 'Home') next = 20;
        else if (e.key === 'End') next = 80;
        else return;

        e.preventDefault();
        pdfAutoFit = true;
        latestPct = next;
        applySplitPct(next, { persist: true });
        syncScroll();
        if (splitResizeTimer) clearTimeout(splitResizeTimer);
        splitResizeTimer = setTimeout(() => {
          if (currentPdfDoc) fitWidth(true);
        }, 120);
      });

      // Keep panes clamped & PDF aligned on window/sidecar resize
      window.addEventListener('resize', () => {
        if (currentView !== 'studio') return;
        applySplitPct(splitPct);
        syncScroll();
        if (windowResizeTimer) clearTimeout(windowResizeTimer);
        windowResizeTimer = setTimeout(() => {
          if (pdfAutoFit && currentPdfDoc) fitWidth(true);
        }, 140);
      });
    }

    // ZOOM_MATH_START
    function clampZoom(val) {
      const n = Number(val);
      if (!isFinite(n)) return 100;
      return Math.max(20, Math.min(300, Math.round(n * 10) / 10));
    }

    function normalizeWheelZoomDelta(deltaY) {
      const d = Number(deltaY);
      if (!isFinite(d) || d === 0) return 0;
      if (Math.abs(d) < 40) {
        return Math.max(-15, Math.min(15, -d * 0.35));
      }
      return d < 0 ? 6 : -6;
    }

    function computeAnchoredZoomScroll(opts) {
      const rb = opts && opts.rectBefore;
      const ra = opts && opts.rectAfter;
      const curL = Number(opts && opts.scrollLeft) || 0;
      const curT = Number(opts && opts.scrollTop) || 0;
      if (!rb || !ra || rb.width <= 0 || rb.height <= 0 || ra.width <= 0 || ra.height <= 0) {
        return { scrollLeft: curL, scrollTop: curT };
      }
      const ax = Number(opts.anchorX);
      const ay = Number(opts.anchorY);
      if (!isFinite(ax) || !isFinite(ay)) {
        return { scrollLeft: curL, scrollTop: curT };
      }
      const u = (ax - rb.left) / rb.width;
      const v = (ay - rb.top) / rb.height;
      return {
        scrollLeft: curL + ((ra.left + u * ra.width) - ax),
        scrollTop: curT + ((ra.top + v * ra.height) - ay),
      };
    }
    // ZOOM_MATH_END

    let zoomRenderTimer = null;
    let activeZoomAnchor = null;
    let zoomAnchorResetTimer = null;
    let isProgrammaticZoomScroll = false;

    function rePinZoomAnchor(viewport, anchor) {
      if (!viewport || !anchor || !anchor.pageNum) return;
      const container = document.getElementById(`page-container-${anchor.pageNum}`);
      const wrapper = container ? container.querySelector('.page-wrapper') : null;
      if (!wrapper) return;
      const ra = wrapper.getBoundingClientRect();
      if (ra.width <= 0 || ra.height <= 0) return;
      const nextLeft = viewport.scrollLeft + ((ra.left + anchor.u * ra.width) - anchor.ax);
      const nextTop = viewport.scrollTop + ((ra.top + anchor.v * ra.height) - anchor.ay);
      isProgrammaticZoomScroll = true;
      viewport.scrollLeft = Math.max(0, nextLeft);
      viewport.scrollTop = Math.max(0, nextTop);
      requestAnimationFrame(() => { isProgrammaticZoomScroll = false; });
    }

    function captureOrReuseZoomAnchor(viewport, clientX, clientY) {
      const hasPtr = isFinite(clientX) && isFinite(clientY);
      if (activeZoomAnchor && hasPtr) {
        const moved = Math.hypot(clientX - activeZoomAnchor.ax, clientY - activeZoomAnchor.ay);
        if (moved < 6) {
          return activeZoomAnchor;
        }
      }
      const found = findZoomAnchor(viewport, clientX, clientY);
      if (!found) return null;
      const c = found.el.closest('.pdf-page-container');
      const pageNum = parseInt((c && c.dataset.pageNum) || '1', 10);
      const rawU = found.rect.width > 0 ? (found.ax - found.rect.left) / found.rect.width : 0.5;
      const rawV = found.rect.height > 0 ? (found.ay - found.rect.top) / found.rect.height : 0.5;
      const u = Math.max(0, Math.min(1, rawU));
      const v = Math.max(0, Math.min(1, rawV));
      activeZoomAnchor = { pageNum, u, v, ax: found.ax, ay: found.ay };
      return activeZoomAnchor;
    }

    function findZoomAnchor(viewport, clientX, clientY) {
      const wrappers = viewport.querySelectorAll('.pdf-page-container .page-wrapper');
      if (!wrappers.length) return null;
      const vRect = viewport.getBoundingClientRect();
      const ax = isFinite(clientX) ? clientX : (vRect.left + vRect.width / 2);
      const ay = isFinite(clientY) ? clientY : (vRect.top + vRect.height / 2);
      let best = null;
      let bestDist = Infinity;
      for (let i = 0; i < wrappers.length; i++) {
        const w = wrappers[i];
        const r = w.getBoundingClientRect();
        if (ax >= r.left && ax <= r.right && ay >= r.top && ay <= r.bottom) {
          return { el: w, rect: r, ax, ay };
        }
        const dy = ay < r.top ? (r.top - ay) : (ay > r.bottom ? (ay - r.bottom) : 0);
        const dx = ax < r.left ? (r.left - ax) : (ax > r.right ? (ax - r.right) : 0);
        const dist = dy * 4 + dx;
        if (dist < bestDist) {
          bestDist = dist;
          best = { el: w, rect: r, ax, ay };
        }
      }
      return best;
    }

    function applyZoom(newPercent, opts = {}) {
      if (!opts.fromAutoFit) pdfAutoFit = false;
      const clamped = clampZoom(newPercent);
      const prevZoom = currentZoom;
      if (Math.abs(clamped - prevZoom) <= 0.01 && !opts.force) return;
      currentZoom = clamped;
      const zoomInput = document.getElementById('zoomInput');
      if (zoomInput) zoomInput.value = Math.round(currentZoom);

      const viewport = document.getElementById('pagesViewport');
      let anchor = null;
      if (viewport && Math.abs(currentZoom - prevZoom) > 0.01) {
        if (!opts.fromAutoFit) {
          anchor = captureOrReuseZoomAnchor(viewport, opts.anchorClientX, opts.anchorClientY);
        }
        const targetWidth = Math.round((firstPageUnscaledWidth || 595) * (currentZoom / 100));
        const scaleRatio = targetWidth / (firstPageUnscaledWidth || 595);
        const containers = viewport.querySelectorAll('.pdf-page-container');
        containers.forEach((c) => {
          const pNum = parseInt(c.dataset.pageNum || '1', 10);
          const ratio = pageAspectRatios[pNum] || pageAspectRatios[1] || 1.414;
          const h = Math.round(targetWidth * ratio);
          const wrapper = c.querySelector('.page-wrapper');
          const canvas = c.querySelector('.pdf-canvas');
          const textLayer = c.querySelector('.textLayer');
          if (wrapper) {
            wrapper.style.width = targetWidth + 'px';
            wrapper.style.height = h + 'px';
          }
          if (canvas) {
            canvas.style.width = targetWidth + 'px';
            canvas.style.height = h + 'px';
          }
          if (textLayer) {
            textLayer.style.width = targetWidth + 'px';
            textLayer.style.height = h + 'px';
            textLayer.style.setProperty('--scale-factor', String(scaleRatio));
          }
        });
        void viewport.offsetHeight;
        if (anchor && !opts.fromAutoFit) {
          rePinZoomAnchor(viewport, anchor);
        }
      }

      if (zoomAnchorResetTimer) clearTimeout(zoomAnchorResetTimer);
      zoomAnchorResetTimer = setTimeout(() => { activeZoomAnchor = null; }, 350);

      if (zoomRenderTimer) clearTimeout(zoomRenderTimer);
      if (opts.deferRender) {
        zoomRenderTimer = setTimeout(() => {
          renderAllPages(opts.fromAutoFit ? null : activeZoomAnchor);
        }, 120);
      } else {
        renderAllPages(opts.fromAutoFit ? null : (anchor || activeZoomAnchor));
      }
    }

    function setExactZoom(newPercent, fromAutoFit = false) {
      applyZoom(newPercent, { fromAutoFit, deferRender: false });
    }

    function stepZoom(delta) {
      applyZoom(currentZoom + delta, { fromAutoFit: false, deferRender: false });
    }

    function onZoomInputDebounced(val) {
      if (zoomDebounceTimer) clearTimeout(zoomDebounceTimer);
      zoomDebounceTimer = setTimeout(() => {
        const num = parseInt(val, 10);
        if (!isNaN(num) && num >= 20 && num <= 300) setExactZoom(num, false);
      }, 300);
    }

    function onZoomInputCommit(val) {
      if (zoomDebounceTimer) clearTimeout(zoomDebounceTimer);
      const num = parseInt(val, 10);
      if (!isNaN(num)) setExactZoom(num, false);
      else document.getElementById('zoomInput').value = Math.round(currentZoom);
    }

    function fitWidth(preserveScroll = false) {
      const viewport = document.getElementById('pagesViewport');
      const splitEl = document.getElementById('studioSplit');
      const pdfPane = splitEl ? splitEl.querySelector('.ls-pdf-pane') : null;
      if (!viewport) return;
      pdfAutoFit = true;
      const styles = window.getComputedStyle(viewport);
      const padX = (parseFloat(styles.paddingLeft) || 0) + (parseFloat(styles.paddingRight) || 0);
      const vpWidth = viewport.clientWidth;
      const expectedPaneW = splitEl
        ? Math.round((splitEl.getBoundingClientRect().width || window.innerWidth || 1000) * (1 - splitPct / 100))
        : vpWidth;
      const baseW = (pdfPane && Math.abs(pdfPane.getBoundingClientRect().width - expectedPaneW) < 40)
        ? (vpWidth || pdfPane.getBoundingClientRect().width)
        : expectedPaneW;
      const availWidth = baseW - padX - 10;
      if (availWidth > 120) {
        const prevScrollTop = preserveScroll ? viewport.scrollTop : 0;
        const prevRatio = (preserveScroll && viewport.scrollHeight > 0) ? (prevScrollTop / viewport.scrollHeight) : 0;
        const percent = Math.round((availWidth / (firstPageUnscaledWidth || 595)) * 100);
        setExactZoom(percent, true);
        if (preserveScroll) {
          requestAnimationFrame(() => {
            if (viewport.scrollHeight > 0) {
              viewport.scrollTop = Math.round(prevRatio * viewport.scrollHeight);
            }
          });
        }
      }
    }

    function switchTab(fileName) {
      if (activeCloudProjectId && !isReadOnlyViewer()) {
        // Flush ALL dirty files' snapshots before switching
        if (Object.keys(dirtyFiles).some((f) => dirtyFiles[f])) {
          flushPendingCloudSnapshot();
        }
      }
      activeFile = fileName;
      if (activeAssetPath) closeAssetPreview();
      const badge = document.getElementById('currentFileNameBadge');
      if (badge) badge.innerText = fileName;
      const ta = document.getElementById('latexCode');
      if (ta) ta.value = fileContents[fileName] || '';
      clearEditorHighlight();
      updateDirtyUI();
      updateLineNumbers();
      syncScroll();
      renderFileTree();
      if (activeCloudChannel && cloudSession && cloudSession.username) {
        try {
          activeCloudChannel.track({ username: cloudSession.username, role: activeCloudRole, activeFile });
        } catch (e) {}
      }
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
    const LINE_HEIGHT_PX = 20;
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
        const estX = Math.max(0, match.colStart * 7.5 - textarea.clientWidth * 0.35);
        textarea.scrollLeft = match.colStart * 7.5 > textarea.clientWidth * 0.75 ? estX : 0;
      } else {
        textarea.scrollLeft = 0;
      }

      applyEditorHighlight(code, targetIdx, match.colStart, match.colEnd);
      try {
        textarea.focus({ preventScroll: true });
        textarea.setSelectionRange(selStart, selEnd);
      } catch (e) {}
      syncScroll();

      setSyncFooter(`Jumped: ${match.file}:${targetIdx + 1} (${match.source})`, true);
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
      if (pureCloudMode && activeCloudProjectId) {
        if (isReadOnlyViewer()) return;
        if (isCompiling) { pendingCompile = true; return; }
        isCompiling = true;
        pendingCompile = false;
        const btn = document.getElementById('recompileBtn');
        const timeReadout = document.getElementById('compileTime');
        const progressLine = document.getElementById('compileProgressLine');
        const livePill = document.getElementById('liveCompilingPill');
        btn.disabled = true;
        setStatusBadge('info', 'Cloud Compiling...', true);
        progressLine.classList.remove('hidden');
        livePill.classList.remove('hidden');
        livePill.classList.add('flex');
        const curCode = document.getElementById('latexCode').value;
        fileContents[activeFile] = curCode;
        const snapPayload = [];
        const dirtySnap = {};
        const pathsToPush = new Set([activeFile, ...Object.keys(dirtyFiles).filter((k) => dirtyFiles[k])]);
        pathsToPush.forEach((p) => {
          const content = fileContents[p] !== undefined ? fileContents[p] : '';
          snapPayload.push({ path: p, content_text: content });
          dirtySnap[p] = content;
        });
        try {
          if (snapPayload.length) {
            // Include expected_sha256 for optimistic concurrency on each file
            const snapPayloadWithHash = snapPayload.map((p) => ({
              ...p,
              expected_sha256: diskHashes[p.path] || "",
            }));
            const snapRes = await cloudFetch(`/projects/${encodeURIComponent(activeCloudProjectId)}/files/snapshot`, {
              method: 'POST',
              body: JSON.stringify({ files: snapPayloadWithHash }),
            });
            activeCloudRevision = snapRes.cloud_revision || activeCloudRevision;
            // Update diskHashes from snapshot response (server returns new hashes)
            if (snapRes.updated) {
              for (const u of snapRes.updated) diskHashes[u.path] = u.sha256;
            }
            Object.keys(dirtySnap).forEach((p) => {
              if (fileContents[p] === dirtySnap[p]) dirtyFiles[p] = false;
            });
            updateDirtyUI();
          }
          const data = await cloudFetch(`/projects/${encodeURIComponent(activeCloudProjectId)}/compile`, { method: 'POST' });
          if (data.success && data.pdf_base64) {
            currentPdfBase64 = data.pdf_base64;
            currentPdfHash = data.source_hash || '';
            // Update diskHashes from compile response (server returns file_hash for main file)
            if (data.file_hash) diskHashes[activeFile] = data.file_hash;
            await renderPdfFromBase64(currentPdfBase64, true);
            timeReadout.innerHTML = `&#10003; ${data.compile_time || 0}s${data.cached ? ' (cached)' : ''}`;
            setStatusBadge('', data.cached ? 'Cached' : 'Compiled', false);
            setSyncFooter(`Cloud Live (rev #${activeCloudRevision})`, false);
            dismissErrorDrawer();
          } else {
            setStatusBadge('warning', 'Compile Notice', false);
            showErrorDrawer(data.error || 'Cloud compilation failed.');
          }
        } catch (err) {
          setStatusBadge('warning', 'Worker Notice', false);
          showErrorDrawer(err.message || 'Cloud compile worker unavailable.');
        } finally {
          isCompiling = false;
          btn.disabled = isReadOnlyViewer();
          progressLine.classList.add('hidden');
          livePill.classList.add('hidden');
          livePill.classList.remove('flex');
          if (pendingCompile && !isReadOnlyViewer()) {
            pendingCompile = false;
            triggerCompile(true);
          }
        }
        return;
      }
      if (conflictPaused && !force) return;
      if (isCompiling) {
        pendingCompile = true;
        return;
      }
      isCompiling = true;
      pendingCompile = false;

      const btn = document.getElementById('recompileBtn');
      const timeReadout = document.getElementById('compileTime');
      const progressLine = document.getElementById('compileProgressLine');
      const livePill = document.getElementById('liveCompilingPill');

      btn.disabled = true;
      setStatusBadge('info', 'Compiling...', true);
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
          setStatusBadge('warning', 'Disk Conflict', false);
          showConflictBanner(data.filename || compiledFile, data.error);
          return;
        }

        if (!res.ok) {
          setStatusBadge('danger', 'Server Error', false);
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
          setStatusBadge('', 'Compiled', false);
          dismissErrorDrawer();
          dismissConflictBanner();
          conflictPaused = false;
          setSyncFooter("Disk-Sync Active", false);
        } else {
          setStatusBadge('warning', 'Syntax Notice', false);
          showErrorDrawer(data.error);
        }
      } catch (err) {
        console.error("Local API compile error:", err);
        setBackendConnectionState(false);
        setStatusBadge('warning', 'Backend Offline', false);
        showToast('Backend Offline', 'Start local server to compile, or open a cloud project.', false);
      } finally {
        isCompiling = false;
        btn.disabled = isReadOnlyViewer();
        progressLine.classList.add('hidden');
        livePill.classList.add('hidden');
        livePill.classList.remove('flex');

        if (pendingCompile && !conflictPaused && !isReadOnlyViewer()) {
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
      const safeName = String((pureCloudMode && currentCloudTitle) ? currentCloudTitle : projId).replace(/[^a-zA-Z0-9._-]+/g, '_') || 'project';
      const filename = type === 'zip' ? `${safeName}_overleaf.zip` : `${safeName}.pdf`;
      if (pureCloudMode && activeCloudProjectId) {
        if (type === 'pdf') {
          if (!currentPdfBase64) {
            showErrorDrawer('No compiled PDF yet. Click Recompile first.');
            return;
          }
          const bin = atob(currentPdfBase64);
          const bytes = new Uint8Array(bin.length);
          for (let i = 0; i < bin.length; i++) bytes[i] = bin.charCodeAt(i);
          triggerBlobDownload(new Blob([bytes], { type: 'application/pdf' }), filename);
          showToast('PDF Downloaded!', filename, false);
        } else {
          showToast('ZIP Export', 'Open this project in Local Studio (Save Local Copy) to export a full Overleaf ZIP.', false);
        }
        return;
      }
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

      toast.classList.add('is-visible');

      if (toastTimer) clearTimeout(toastTimer);
      toastTimer = setTimeout(() => {
        toast.classList.remove('is-visible');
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
      setStatusBadge('info', 'Loading...', true);

      try {
        const res = await fetch(`${API_BASE}/api/projects/${encodeURIComponent(reqProjId)}`, { cache: 'no-store' });
        if (!res.ok) throw new Error(`HTTP ${res.status}`);
        const data = await res.json();

        currentProjectId = data.id || reqProjId;
        currentCloudTitle = '';
        // Switching to a local workspace project ALWAYS exits pure-cloud mode
        // so Recompile uses the blazing-fast local Tectonic server!
        pureCloudMode = false;
        disconnectRealtimeChannel();
        resetProjectTransientUI();
        if (data.cloud && data.cloud.project_id) {
          activeCloudProjectId = data.cloud.project_id;
          activeCloudRole = data.cloud.role || 'owner';
          activeCloudMembers = Array.isArray(data.cloud.members) ? data.cloud.members : [];
          activeCloudRevision = data.cloud.last_revision || 1;
        } else {
          activeCloudProjectId = null;
          activeCloudRole = 'owner';
          activeCloudMembers = [];
          activeCloudRevision = 0;
        }
        updateCloudHeaderUI();
        projectFiles = data.files || ['main.tex', 'references.bib'];
        fileContents = data.file_contents || {
          "main.tex": data.code || '',
          "references.bib": data.bib_code || ''
        };
        diskHashes = data.file_hashes || {};
        projectTree = data.tree || [];
        currentTreeHash = data.tree_hash || '';
        activeAssetPath = null;
        dirtyFiles = {};

        if (!projectFiles.includes(activeFile)) {
          activeFile = projectFiles.includes('main.tex') ? 'main.tex' : (projectFiles[0] || 'main.tex');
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
        setStatusBadge('', 'Ready', false);
        setSyncFooter(activeCloudProjectId ? `Local + Cloud Live (${activeCloudRole})` : "Disk-Sync Active", false);
        if (activeCloudProjectId && cloudSession && cloudSession.access_token) {
          connectRealtimeChannel(activeCloudProjectId);
        }
      } catch (err) {
        console.warn("Could not fetch live project:", err);
        setBackendConnectionState(false);
        setStatusBadge('warning', currentPdfBase64 ? "Offline Preview" : "Backend Offline", false);
      }
    }

    function openNewProjectModal() {
      openModalEl('newProjectModal', 'newProjName');
    }

    function closeNewProjectModal() {
      closeModalEl('newProjectModal');
    }

    async function submitNewProject() {
      const name = document.getElementById('newProjName').value.trim();
      const template = document.getElementById('newProjTemplate').value;
      if (!name) return showErrorDrawer("Please enter a project name.");

      const btn = document.getElementById('submitNewProjBtn');
      btn.disabled = true;
      btn.innerText = "Creating...";
      try {
        if (CLOUD_CONFIG.isWebMode) {
          if (!cloudSession || !cloudSession.access_token) {
            closeNewProjectModal();
            openAuthModal();
            return;
          }
          const safeTitle = name.replace(/[\\\\{}]/g, '');
          const starterTex = template === 'ieee'
            ? [
                '\\\\documentclass[10pt,journal,compsoc]{IEEEtran}',
                '\\\\usepackage{amsmath,amssymb,graphicx,cite,booktabs}',
                `\\\\title{${safeTitle}}`,
                `\\\\author{${cloudSession.username}}`,
                '\\\\begin{document}',
                '\\\\maketitle',
                '\\\\begin{abstract}',
                'Write a concise summary here.',
                '\\\\end{abstract}',
                '\\\\section{Introduction}',
                'Start writing...',
                '\\\\end{document}',
                '',
              ].join('\\n')
            : template === 'report'
              ? [
                  '\\\\documentclass[12pt]{article}',
                  '\\\\usepackage{amsmath,amssymb,graphicx,geometry}',
                  '\\\\geometry{a4paper, margin=1in}',
                  `\\\\title{${safeTitle}}`,
                  `\\\\author{${cloudSession.username}}`,
                  '\\\\date{\\\\today}',
                  '\\\\begin{document}',
                  '\\\\maketitle',
                  '\\\\section{Introduction}',
                  'Start writing your report...',
                  '\\\\end{document}',
                  '',
                ].join('\\n')
              : [
                  '\\\\documentclass[11pt]{article}',
                  '\\\\usepackage{amsmath,amssymb,graphicx}',
                  `\\\\title{${safeTitle}}`,
                  `\\\\author{${cloudSession.username}}`,
                  '\\\\begin{document}',
                  '\\\\maketitle',
                  'Start writing...',
                  '\\\\end{document}',
                  '',
                ].join('\\n');
          const created = await cloudFetch('/projects', {
            method: 'POST',
            body: JSON.stringify({
              title: name,
              slug: name.toLowerCase().replace(/[^a-z0-9_]+/g, '_'),
              doc_class: template === 'ieee' ? 'IEEEtran' : 'article',
              files: [{ path: 'main.tex', kind: 'text', content_text: starterTex }],
            }),
          });
          await fetchCloudProjectsList();
          closeNewProjectModal();
          await openCloudProjectDirect(created.project.id);
          showToast("New Cloud Project Created!", name, false);
          return;
        }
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

    /* =====================================================================
       CLOUD AUTH, SHARING, RBAC & YJS REALTIME COLLABORATION
       ===================================================================== */
    function getCloudApiBase() {
      return (CLOUD_CONFIG.apiBase || '').replace(/\\/+$/, '');
    }

    async function cloudFetch(path, opts = {}) {
      const base = getCloudApiBase();
      if (!base) throw new Error('Cloud API URL not configured');
      const headers = Object.assign({ 'Content-Type': 'application/json' }, opts.headers || {});
      if (cloudSession && cloudSession.access_token) {
        headers['Authorization'] = `Bearer ${cloudSession.access_token}`;
      }
      const res = await fetch(`${base}${path}`, Object.assign({}, opts, { headers }));
      let data = {};
      try { data = await res.json(); } catch (e) {}
      if (res.status === 401 && cloudSession && cloudSession.refresh_token && !opts._retried && path !== '/auth/refresh') {
        const refreshed = await refreshCloudToken();
        if (refreshed) return cloudFetch(path, Object.assign({}, opts, { _retried: true }));
      }
      if (!res.ok) {
        const err = new Error(data.error || data.detail || `HTTP ${res.status}`);
        err.status = res.status;
        err.data = data;
        throw err;
      }
      return data;
    }

    async function refreshCloudToken() {
      if (!cloudSession || !cloudSession.refresh_token) return false;
      try {
        const base = getCloudApiBase();
        const res = await fetch(`${base}/auth/refresh`, {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ refresh_token: cloudSession.refresh_token }),
        });
        if (!res.ok) return false;
        const data = await res.json();
        if (!data.access_token) return false;
        cloudSession = {
          access_token: data.access_token,
          refresh_token: data.refresh_token || cloudSession.refresh_token,
          username: (data.user && data.user.username) || cloudSession.username,
          user_id: (data.user && data.user.id) || cloudSession.user_id,
        };
        persistCloudSessionLocal();
        updateCloudHeaderUI();
        return true;
      } catch (e) {
        return false;
      }
    }

    function persistCloudSessionLocal() {
      try {
        if (cloudSession && cloudSession.access_token) {
          window.localStorage.setItem('latexStudioCloudSession', JSON.stringify(cloudSession));
        } else {
          window.localStorage.removeItem('latexStudioCloudSession');
        }
      } catch (e) {}
    }

    async function initCloudSession() {
      try {
        const saved = window.localStorage.getItem('latexStudioCloudSession');
        if (saved) cloudSession = JSON.parse(saved);
      } catch (e) {}
      if (!pureCloudMode && backendOnline) {
        try {
          const res = await fetch(`${API_BASE}/api/cloud/session`, { cache: 'no-store' });
          if (res.ok) {
            const d = await res.json();
            if (d.signed_in && d.access_token) {
              cloudSession = {
                access_token: d.access_token,
                refresh_token: d.refresh_token || (cloudSession && cloudSession.refresh_token) || '',
                username: d.username,
                user_id: d.user_id,
              };
              persistCloudSessionLocal();
            } else if (d.signed_in === false) {
              cloudSession = null;
              persistCloudSessionLocal();
            }
          }
        } catch (e) {}
      }
      updateCloudHeaderUI();
      if (cloudSession && cloudSession.access_token) {
        await fetchCloudProjectsList();
      }
      const params = new URLSearchParams(window.location.search);
      const cloudParam = params.get('cloud');
      if (cloudParam) {
        if (cloudSession && cloudSession.access_token) {
          await openCloudProjectDirect(cloudParam);
        } else {
          openAuthModal();
        }
      } else if (CLOUD_CONFIG.isWebMode && cloudSession && cloudSession.access_token && cloudProjectsList.length > 0 && !activeCloudProjectId) {
        await openCloudProjectDirect(cloudProjectsList[0].id);
      } else if (CLOUD_CONFIG.isWebMode && !cloudSession) {
        showProjectsDashboard();
      }
    }

    function updateCloudHeaderUI() {
      const accLbl = document.getElementById('accountPillLabel');
      const shareDot = document.getElementById('shareCloudDot');
      const viewerBadge = document.getElementById('viewerOnlyBadge');
      const textarea = document.getElementById('latexCode');
      const recompileBtn = document.getElementById('recompileBtn');
      const isSigned = !!(cloudSession && cloudSession.username);
      const labelText = isSigned ? `@${cloudSession.username}` : 'Sign In';
      document.querySelectorAll('.ls-account-pill-label').forEach((el) => { el.innerText = labelText; });
      if (accLbl) accLbl.innerText = labelText;
      if (shareDot) {
        shareDot.className = activeCloudProjectId ? 'ls-dot ls-dot-success' : 'ls-dot ls-dot-muted';
      }
      const isViewer = isReadOnlyViewer();
      if (viewerBadge) viewerBadge.classList.toggle('hidden', !isViewer);
      if (textarea) textarea.readOnly = isViewer;
      if (recompileBtn) recompileBtn.disabled = isViewer;
      document.querySelectorAll('.ls-tree-tool-btn, .ls-tree-act-btn').forEach((b) => {
        if (isViewer) b.setAttribute('disabled', 'disabled');
        else b.removeAttribute('disabled');
      });
    }

    function openAuthModal() {
      const signedOut = document.getElementById('authSignedOutView');
      const signedIn = document.getElementById('authSignedInView');
      const errEl = document.getElementById('authErrorMsg');
      if (errEl) errEl.classList.add('hidden');
      if (cloudSession && cloudSession.username) {
        signedOut.classList.add('hidden');
        signedIn.classList.remove('hidden');
        document.getElementById('authSignedInUsername').innerText = `@${cloudSession.username}`;
        document.getElementById('authAvatarBadge').innerText = (cloudSession.username[0] || 'U').toUpperCase();
        openModalEl('authModal');
      } else {
        signedIn.classList.add('hidden');
        signedOut.classList.remove('hidden');
        setAuthMode(cloudAuthMode);
        openModalEl('authModal', 'authUsernameInput');
      }
    }

    function closeAuthModal() {
      closeModalEl('authModal');
    }

    function toggleAuthPasswordVisibility() {
      const inp = document.getElementById('authPasswordInput');
      if (!inp) return;
      inp.type = inp.type === 'password' ? 'text' : 'password';
    }

    function setAuthMode(mode) {
      cloudAuthMode = mode === 'signup' ? 'signup' : 'login';
      const isSignup = cloudAuthMode === 'signup';
      document.getElementById('authTabLogin').classList.toggle('is-active', !isSignup);
      document.getElementById('authTabSignup').classList.toggle('is-active', isSignup);
      document.getElementById('authTabLogin').setAttribute('aria-selected', String(!isSignup));
      document.getElementById('authTabSignup').setAttribute('aria-selected', String(isSignup));
      document.getElementById('submitAuthBtn').innerText = isSignup ? 'Create Account' : 'Sign In';
      document.getElementById('authPasswordInput').setAttribute('autocomplete', isSignup ? 'new-password' : 'current-password');
    }

    async function submitAuthModal() {
      const username = (document.getElementById('authUsernameInput').value || '').trim().toLowerCase();
      const password = document.getElementById('authPasswordInput').value || '';
      const errEl = document.getElementById('authErrorMsg');
      const btn = document.getElementById('submitAuthBtn');
      errEl.classList.add('hidden');
      if (!/^[a-z0-9_.-]{3,32}$/.test(username)) {
        errEl.innerText = 'Username must be 3-32 chars (a-z, 0-9, _, ., -).';
        errEl.classList.remove('hidden');
        return;
      }
      if (password.length < 8) {
        errEl.innerText = 'Password must be at least 8 characters.';
        errEl.classList.remove('hidden');
        return;
      }
      btn.disabled = true;
      btn.innerText = 'Please wait...';
      try {
        let data;
        let usedLocalProxy = false;
        if (!CLOUD_CONFIG.isWebMode && backendOnline) {
          try {
            const r = await fetch(`${API_BASE}/api/cloud/session`, {
              method: 'POST',
              headers: { 'Content-Type': 'application/json' },
              body: JSON.stringify({ action: cloudAuthMode, username, password }),
            });
            if (r.status !== 404) {
              usedLocalProxy = true;
              data = await r.json();
              if (!r.ok) throw new Error(data.detail || data.error || 'Authentication failed');
              cloudSession = {
                access_token: data.access_token,
                refresh_token: data.refresh_token || '',
                username: data.username,
                user_id: data.user_id,
              };
            }
          } catch (proxyErr) {
            if (usedLocalProxy) throw proxyErr;
          }
        }
        if (!usedLocalProxy) {
          data = await cloudFetch(`/auth/${cloudAuthMode}`, {
            method: 'POST',
            body: JSON.stringify({ username, password }),
          });
          cloudSession = {
            access_token: data.access_token,
            refresh_token: data.refresh_token || '',
            username: data.user.username,
            user_id: data.user.id,
          };
        }
        persistCloudSessionLocal();
        updateCloudHeaderUI();
        closeAuthModal();
        showToast('Signed In', `@${cloudSession.username}`, false);
        await fetchCloudProjectsList();
        const params = new URLSearchParams(window.location.search);
        if (params.get('cloud')) {
          await openCloudProjectDirect(params.get('cloud'));
        }
      } catch (err) {
        errEl.innerText = err.message || 'Authentication failed';
        errEl.classList.remove('hidden');
      } finally {
        btn.disabled = false;
        btn.innerText = cloudAuthMode === 'signup' ? 'Create Account' : 'Sign In';
      }
    }

    async function logoutCloud() {
      disconnectRealtimeChannel();
      resetProjectTransientUI();
      cloudSession = null;
      cloudProjectsList = [];
      activeCloudProjectId = null;
      activeCloudRole = 'owner';
      activeCloudMembers = [];
      activeCloudRevision = 0;
      currentCloudTitle = '';
      persistCloudSessionLocal();
      if (!CLOUD_CONFIG.isWebMode && backendOnline) {
        try { await fetch(`${API_BASE}/api/cloud/session`, { method: 'DELETE' }); } catch (e) {}
      }
      try {
        const u = new URL(window.location);
        if (u.searchParams.has('cloud')) {
          u.searchParams.delete('cloud');
          window.history.replaceState({}, '', u);
        }
      } catch (e) {}
      if (CLOUD_CONFIG.isWebMode) {
        projectsList = [];
        projectFiles = [];
        fileContents = {};
        projectTree = [];
        currentPdfBase64 = '';
        currentPdfHash = '';
        currentProjectId = '';
        const ta = document.getElementById('latexCode');
        if (ta) ta.value = '';
        const vp = document.getElementById('pagesViewport');
        if (vp) vp.innerHTML = '';
        showProjectsDashboard();
      } else if (pureCloudMode && projectsList.length > 0) {
        pureCloudMode = false;
        await switchProject(projectsList[0].id, { forceReload: true });
      }
      updateCloudHeaderUI();
      closeAuthModal();
      renderProjectsDashboard(projectsList);
      showToast('Signed Out', CLOUD_CONFIG.isWebMode ? 'Sign in to access your cloud projects.' : 'Local projects remain available offline.', false);
    }

    async function fetchCloudProjectsList() {
      if (!cloudSession || !cloudSession.access_token) return;
      try {
        const data = await cloudFetch('/projects');
        cloudProjectsList = data.projects || [];
        renderProjectsDashboard(projectsList);
      } catch (e) {
        console.warn('Cloud project list warning:', e);
      }
    }

    async function openShareModal() {
      if (!cloudSession || !cloudSession.access_token) {
        openAuthModal();
        return;
      }
      document.getElementById('shareErrorMsg').classList.add('hidden');
      document.getElementById('shareStatusMsg').innerText = '';
      if (!activeCloudProjectId && !pureCloudMode && backendOnline) {
        try {
          const st = await fetch(`${API_BASE}/api/projects/${encodeURIComponent(currentProjectId)}/status`).then((r) => r.json());
          if (st.cloud && st.cloud.project_id) {
            activeCloudProjectId = st.cloud.project_id;
            activeCloudRole = st.cloud.role || 'owner';
          }
        } catch (e) {}
      }
      const unlinked = document.getElementById('shareUnlinkedView');
      const linked = document.getElementById('shareLinkedView');
      if (activeCloudProjectId) {
        unlinked.classList.add('hidden');
        linked.classList.remove('hidden');
        await refreshShareMembers();
        const shareUrl = CLOUD_CONFIG.isWebMode
          ? `${window.location.origin}/?cloud=${encodeURIComponent(activeCloudProjectId)}`
          : `https://antigravity-latex-studio-henna.vercel.app/?cloud=${encodeURIComponent(activeCloudProjectId)}`;
        document.getElementById('shareLinkInput').value = shareUrl;
        document.getElementById('shareInviteBox').classList.toggle('hidden', activeCloudRole !== 'owner');
        document.getElementById('saveLocalCopyBtn').classList.toggle('hidden', !pureCloudMode || CLOUD_CONFIG.isWebMode || !backendOnline);
        document.getElementById('shareSyncNowBtn').classList.toggle('hidden', pureCloudMode);
        document.getElementById('shareStatusMsg').innerText = `Cloud Synced (rev #${activeCloudRevision || 1}) · Role: ${activeCloudRole}`;
        // Ensure realtime channel is connected (idempotent)
        if (cloudSession && cloudSession.access_token && !activeCloudChannel) {
          await connectRealtimeChannel(activeCloudProjectId);
        }
      } else {
        linked.classList.add('hidden');
        unlinked.classList.remove('hidden');
      }
      updateCloudHeaderUI();
      openModalEl('shareModal');
    }

    function closeShareModal() {
      closeModalEl('shareModal');
    }

    function collectBinaryPathsFromTree(nodes) {
      const out = [];
      const walk = (arr) => {
        (arr || []).forEach((n) => {
          if (n.type === 'dir' && n.children) walk(n.children);
          else if (n.type === 'file' && !n.editable) out.push(n.path);
        });
      };
      walk(nodes);
      return out;
    }

    function buildTreeFromCloudFiles(cloudFiles) {
      const root = [];
      const ensureDir = (arr, name, fullPath) => {
        let existing = arr.find((x) => x.type === 'dir' && x.name === name);
        if (!existing) {
          existing = { name, path: fullPath, type: 'dir', kind: 'folder', size: 0, mtime: 0, children: [] };
          arr.push(existing);
        }
        return existing;
      };
      const classify = (p) => {
        const ext = (p.slice(p.lastIndexOf('.')) || '').toLowerCase();
        if (ext === '.tex') return 'tex';
        if (ext === '.bib') return 'bib';
        if (['.png', '.jpg', '.jpeg', '.gif', '.webp', '.svg', '.bmp'].includes(ext)) return 'image';
        if (ext === '.pdf') return 'pdf';
        if (['.csv', '.tsv', '.json', '.yaml', '.yml', '.xml', '.dat'].includes(ext)) return 'data';
        if (['.ttf', '.otf', '.woff', '.woff2'].includes(ext)) return 'font';
        return 'text';
      };
      (cloudFiles || []).forEach((f) => {
        const parts = String(f.path || '').split('/').filter(Boolean);
        if (!parts.length) return;
        let cur = root;
        for (let i = 0; i < parts.length - 1; i++) {
          const full = parts.slice(0, i + 1).join('/');
          cur = ensureDir(cur, parts[i], full).children;
        }
        const name = parts[parts.length - 1];
        cur.push({
          name,
          path: f.path,
          type: 'file',
          kind: classify(f.path),
          size: f.size_bytes || 0,
          mtime: 0,
          editable: f.kind === 'text',
        });
      });
      const sortNodes = (arr) => {
        arr.sort((a, b) => {
          if (a.type !== b.type) return a.type === 'dir' ? -1 : 1;
          return a.name.toLowerCase().localeCompare(b.name.toLowerCase());
        });
        arr.forEach((n) => { if (n.children) sortNodes(n.children); });
      };
      sortNodes(root);
      return root;
    }

    async function arrayBufferToBase64Async(buf) {
      const bytes = new Uint8Array(buf);
      let bin = '';
      const chunk = 0x8000;
      for (let i = 0; i < bytes.length; i += chunk) {
        bin += String.fromCharCode(...bytes.subarray(i, i + chunk));
      }
      return btoa(bin);
    }

    async function uploadLocalBinariesToCloud(cloudId, btn) {
      if (!backendOnline || !currentProjectId) return 0;
      const binPaths = collectBinaryPathsFromTree(projectTree);
      if (!binPaths.length) return 0;
      let uploaded = 0;
      for (let i = 0; i < binPaths.length; i++) {
        const rel = binPaths[i];
        if (btn) btn.innerText = `Syncing assets (${i + 1}/${binPaths.length})...`;
        try {
          const r = await fetch(`${API_BASE}/api/projects/${encodeURIComponent(currentProjectId)}/assets?path=${encodeURIComponent(rel)}`);
          if (!r.ok) continue;
          const b64 = await arrayBufferToBase64Async(await r.arrayBuffer());
          await cloudFetch(`/projects/${encodeURIComponent(cloudId)}/files/upload`, {
            method: 'POST',
            body: JSON.stringify({ files: [{ path: rel, data_base64: b64 }] }),
          });
          uploaded++;
        } catch (e) {
          console.warn('Asset upload skipped:', rel, e);
        }
      }
      return uploaded;
    }

    async function enableCloudShare() {
      const errEl = document.getElementById('shareErrorMsg');
      const btn = document.getElementById('enableCloudShareBtn');
      errEl.classList.add('hidden');
      btn.disabled = true;
      btn.innerText = 'Enabling...';
      try {
        const title = document.getElementById('studioProjectTitle').innerText || currentProjectId;
        let linked = false;
        if (!CLOUD_CONFIG.isWebMode && backendOnline) {
          try {
            const res = await fetch(`${API_BASE}/api/cloud/projects/${encodeURIComponent(currentProjectId)}/link`, {
              method: 'POST',
              headers: { 'Content-Type': 'application/json' },
              body: JSON.stringify({ title }),
            });
            if (res.status !== 404 && res.status !== 401) {
              const data = await res.json();
              if (!res.ok) throw new Error(data.detail || data.error || 'Could not enable cloud sync');
              activeCloudProjectId = data.cloud.project_id;
              activeCloudRole = 'owner';
              activeCloudRevision = data.cloud.last_revision || 1;
              linked = true;
            }
          } catch (proxyErr) {
            // Fall through to direct cloud creation if stale/unreachable local server
            console.warn('Local cloud link unavailable, using direct cloud API:', proxyErr);
          }
        }
        if (!linked) {
          const filesPayload = (projectFiles || []).map((rel) => ({
            path: rel,
            kind: 'text',
            content_text: fileContents[rel] || '',
          }));
          const created = await cloudFetch('/projects', {
            method: 'POST',
            body: JSON.stringify({
              title,
              slug: String(currentProjectId || title).toLowerCase().replace(/[^a-z0-9_]+/g, '_'),
              files: filesPayload,
            }),
          });
          activeCloudProjectId = created.project.id;
          activeCloudRole = 'owner';
          activeCloudRevision = created.project.cloud_revision || 1;
          // Upload all local figures/PDFs/binary assets so remote compile has every includegraphics file!
          await uploadLocalBinariesToCloud(activeCloudProjectId, btn);
          // Also push compiled PDF cache so collaborators see the PDF immediately!
          if (currentPdfBase64) {
            try {
              const info = await cloudFetch(`/projects/${encodeURIComponent(activeCloudProjectId)}/manifest`);
              if (info.source_hash) {
                await cloudFetch(`/projects/${encodeURIComponent(activeCloudProjectId)}/cache-pdf`, {
                  method: 'POST',
                  body: JSON.stringify({
                    source_hash: info.source_hash,
                    pdf_base64: currentPdfBase64,
                    page_count: currentPdfDoc ? currentPdfDoc.numPages : 1,
                    compile_time: 0,
                  }),
                });
              }
            } catch (e) {}
          }
        }
        await connectRealtimeChannel(activeCloudProjectId);
        await fetchCloudProjectsList();
        await openShareModal();
        showToast('Cloud Sync Enabled', 'You can now invite teammates by username.', false);
      } catch (err) {
        errEl.innerText = err.message || 'Cloud link failed';
        errEl.classList.remove('hidden');
      } finally {
        btn.disabled = false;
        btn.innerText = 'Enable Cloud Sync & Share';
      }
    }

    async function refreshShareMembers() {
      if (!activeCloudProjectId) return;
      try {
        const data = await cloudFetch(`/projects/${encodeURIComponent(activeCloudProjectId)}`);
        activeCloudRole = data.role || activeCloudRole;
        activeCloudMembers = data.members || [];
        activeCloudRevision = (data.project && data.project.cloud_revision) || activeCloudRevision;
        renderShareMembersList();
        updateCloudHeaderUI();
      } catch (e) {
        document.getElementById('shareErrorMsg').innerText = e.message;
        document.getElementById('shareErrorMsg').classList.remove('hidden');
      }
    }

    function renderShareMembersList() {
      const list = document.getElementById('shareMembersList');
      if (!list) return;
      list.innerHTML = activeCloudMembers.map((m) => {
        const isOwnerRow = m.role === 'owner';
        const controls = (activeCloudRole === 'owner' && !isOwnerRow)
          ? `<select class="ls-input ls-select" style="width:94px; padding:4px 6px; font-size:11.5px;" aria-label="Change role for @${escapeHtml(m.username)}" data-uid="${escapeHtml(m.user_id)}" onchange="changeCollaboratorRole(this.dataset.uid, this.value)">
               <option value="editor" ${m.role === 'editor' ? 'selected' : ''}>Editor</option>
               <option value="viewer" ${m.role === 'viewer' ? 'selected' : ''}>Viewer</option>
             </select>
             <button class="ls-btn ls-btn-ghost ls-btn-sm" style="color:var(--danger-text);" data-uid="${escapeHtml(m.user_id)}" onclick="removeCollaborator(this.dataset.uid)" aria-label="Remove @${escapeHtml(m.username)}">&times;</button>`
          : `<span class="ls-class-badge">${escapeHtml(m.role)}</span>`;
        const uname = String(m.username || 'u');
        return `<div class="ls-collab-row"><div class="ls-collab-user"><span class="ls-presence-avatar">${escapeHtml((uname[0] || 'U').toUpperCase())}</span><span>@${escapeHtml(uname)}</span></div><div class="ls-collab-actions">${controls}</div></div>`;
      }).join('');
    }

    async function inviteCollaborator() {
      const input = document.getElementById('inviteUsernameInput');
      const role = document.getElementById('inviteRoleSelect').value;
      const errEl = document.getElementById('shareErrorMsg');
      errEl.classList.add('hidden');
      const username = (input.value || '').trim().toLowerCase();
      if (!username) return;
      try {
        const data = await cloudFetch(`/projects/${encodeURIComponent(activeCloudProjectId)}/members`, {
          method: 'POST',
          body: JSON.stringify({ username, role }),
        });
        activeCloudMembers = data.members || [];
        renderShareMembersList();
        input.value = '';
        showToast('Collaborator Added', `@${username} (${role})`, false);
      } catch (err) {
        errEl.innerText = err.message;
        errEl.classList.remove('hidden');
      }
    }

    async function changeCollaboratorRole(userId, role) {
      const errEl = document.getElementById('shareErrorMsg');
      errEl.classList.add('hidden');
      try {
        const data = await cloudFetch(`/projects/${encodeURIComponent(activeCloudProjectId)}/members/${encodeURIComponent(userId)}`, {
          method: 'PATCH',
          body: JSON.stringify({ role }),
        });
        activeCloudMembers = data.members || [];
        renderShareMembersList();
        showToast('Role Updated', `Changed to ${role}`, false);
      } catch (err) {
        errEl.innerText = err.message;
        errEl.classList.remove('hidden');
      }
    }

    async function removeCollaborator(userId) {
      const errEl = document.getElementById('shareErrorMsg');
      errEl.classList.add('hidden');
      try {
        const data = await cloudFetch(`/projects/${encodeURIComponent(activeCloudProjectId)}/members/${encodeURIComponent(userId)}`, {
          method: 'DELETE',
        });
        activeCloudMembers = data.members || [];
        renderShareMembersList();
        showToast('Collaborator Removed', 'Access revoked immediately.', false);
      } catch (err) {
        errEl.innerText = err.message;
        errEl.classList.remove('hidden');
      }
    }

    function copyShareLink() {
      const input = document.getElementById('shareLinkInput');
      if (!input) return;
      copyTextWithFallback(input.value, () => showToast('Link Copied', 'Share with collaborators.', false));
    }

    async function syncCurrentProjectNow() {
      if (pureCloudMode || !activeCloudProjectId) return;
      const btn = document.getElementById('shareSyncNowBtn');
      const errEl = document.getElementById('shareErrorMsg');
      if (errEl) errEl.classList.add('hidden');
      if (btn) { btn.disabled = true; btn.innerText = 'Syncing...'; }
      try {
        let usedLocalSync = false;
        if (backendOnline) {
          try {
            const res = await fetch(`${API_BASE}/api/cloud/projects/${encodeURIComponent(currentProjectId)}/sync`, {
              method: 'POST',
              headers: { 'Content-Type': 'application/json' },
              body: JSON.stringify({}),
            });
            if (res.status !== 404 && res.status !== 401) {
              usedLocalSync = true;
              const data = await res.json();
              if (res.status === 409) {
                const cPath = (data.conflicts && data.conflicts[0] && data.conflicts[0].path) || activeFile;
                const cNames = (data.conflicts || []).map((c) => c.path).join(', ') || cPath;
                showConflictBanner(cPath, `Cloud conflict on ${cNames}`);
                closeShareModal();
                return;
              }
              if (!res.ok) throw new Error(data.detail || data.error || 'Sync failed');
              activeCloudRevision = data.cloud_revision || activeCloudRevision;
              document.getElementById('shareStatusMsg').innerText = `Cloud Synced (rev #${activeCloudRevision})`;
              await checkDiskSync();
              showToast('Cloud Synced', `Pulled ${data.pulled.length}, Pushed ${data.pushed.length}`, false);
              return;
            }
          } catch (proxyErr) {
            if (usedLocalSync) throw proxyErr;
          }
        }
        // Direct fallback: push all text files, all binary assets (figures/*), and cached PDF
        const textItems = (projectFiles || []).map((rel) => ({
          path: rel,
          content_text: fileContents[rel] || '',
        }));
        if (textItems.length) {
          const snap = await cloudFetch(`/projects/${encodeURIComponent(activeCloudProjectId)}/files/snapshot`, {
            method: 'POST',
            body: JSON.stringify({ files: textItems }),
          });
          activeCloudRevision = snap.cloud_revision || activeCloudRevision;
        }
        const binCount = await uploadLocalBinariesToCloud(activeCloudProjectId, btn);
        if (currentPdfBase64) {
          try {
            const info = await cloudFetch(`/projects/${encodeURIComponent(activeCloudProjectId)}/manifest`);
            if (info.source_hash) {
              await cloudFetch(`/projects/${encodeURIComponent(activeCloudProjectId)}/cache-pdf`, {
                method: 'POST',
                body: JSON.stringify({
                  source_hash: info.source_hash,
                  pdf_base64: currentPdfBase64,
                  page_count: currentPdfDoc ? currentPdfDoc.numPages : 1,
                  compile_time: 0,
                }),
              });
            }
          } catch (e) {}
        }
        document.getElementById('shareStatusMsg').innerText = `Cloud Synced (rev #${activeCloudRevision}) · ${binCount} assets uploaded`;
        showToast('Cloud Synced', `Synced ${textItems.length} source files & ${binCount} figures/assets.`, false);
      } catch (err) {
        if (errEl) { errEl.innerText = err.message; errEl.classList.remove('hidden'); }
        showToast('Sync Failed', err.message, false);
      } finally {
        if (btn) { btn.disabled = false; btn.innerText = 'Sync Now'; }
      }
    }

    async function saveCloudProjectLocally() {
      if (!activeCloudProjectId || CLOUD_CONFIG.isWebMode || !backendOnline) return;
      try {
        const res = await fetch(`${API_BASE}/api/cloud/clone`, {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ cloud_project_id: activeCloudProjectId }),
        });
        const data = await res.json();
        if (!res.ok) throw new Error(data.detail || 'Clone failed');
        pureCloudMode = false;
        closeShareModal();
        await fetchProjectsList();
        await switchProject(data.id, { forceReload: true });
        showToast('Saved Local Copy', data.path, false);
      } catch (err) {
        showToast('Save Failed', err.message, false);
      }
    }

    async function openCloudProjectDirect(cloudId) {
      if (!cloudSession || !cloudSession.access_token) {
        openAuthModal();
        return;
      }
      try {
        const data = await cloudFetch(`/projects/${encodeURIComponent(cloudId)}`);
        pureCloudMode = true;
        activeCloudProjectId = cloudId;
        activeCloudRole = data.role || 'viewer';
        activeCloudMembers = data.members || [];
        activeCloudRevision = (data.project && data.project.cloud_revision) || 1;
        currentCloudTitle = (data.project && data.project.title) || 'Cloud Project';
        resetProjectTransientUI();
        const textFiles = (data.files || []).filter((f) => f.kind === 'text');
        projectFiles = textFiles.map((f) => f.path);
        projectTree = buildTreeFromCloudFiles(data.files || []);
        fileContents = {};
        diskHashes = {};
        // Collect yjs_state_b64 from all text files to seed Y.Doc
        let yjsStateB64 = null;
        for (const f of textFiles) {
          fileContents[f.path] = f.content_text || '';
          diskHashes[f.path] = f.sha256 || '';
          if (f.yjs_state_b64 && !yjsStateB64) {
            // Use the first available yjs_state_b64 (per-doc state, same for all files)
            yjsStateB64 = f.yjs_state_b64;
          }
        }
        activeFile = projectFiles.includes('main.tex') ? 'main.tex' : (projectFiles[0] || 'main.tex');
        document.getElementById('studioProjectTitle').innerText = currentCloudTitle;
        document.getElementById('currentFileNameBadge').innerText = activeFile;
        document.getElementById('latexCode').value = fileContents[activeFile] || '';
        currentPdfBase64 = data.pdf_base64 || '';
        currentPdfHash = data.source_hash || '';
        dirtyFiles = {};
        updateDirtyUI();
        updateLineNumbers();
        renderFileTree();
        updateCloudHeaderUI();
        currentView = 'studio';
        document.getElementById('projectsDashboardView').classList.add('hidden');
        document.getElementById('studioView').classList.remove('hidden');
        if (currentPdfBase64) await renderPdfFromBase64(currentPdfBase64, false);
        else {
          const localFastBtn = (!CLOUD_CONFIG.isWebMode && backendOnline)
            ? `<div style="margin-top:12px;"><button onclick="saveCloudProjectLocally()" class="ls-btn ls-btn-primary ls-btn-sm">Save &amp; Compile Locally (Fast)</button></div>`
            : '';
          document.getElementById('pagesViewport').innerHTML = `<div class="ls-pdf-msg">No cached PDF yet. Click <strong>Recompile</strong> to build via cloud compile worker.${localFastBtn}</div>`;
        }
        // Connect realtime AFTER populating fileContents so Y.Doc is seeded correctly
        await connectRealtimeChannel(cloudId, yjsStateB64);
        setSyncFooter(`Cloud Live (${activeCloudRole})`, false);
      } catch (err) {
        showToast('Cloud Open Failed', err.message, false);
      }
    }

    async function ensureRealtimeLibs() {
      if (!supabaseClient && CLOUD_CONFIG.supabaseUrl && CLOUD_CONFIG.supabaseKey) {
        try {
          const mod = await import('https://esm.sh/@supabase/supabase-js@2.49.1');
          supabaseClient = mod.createClient(CLOUD_CONFIG.supabaseUrl, CLOUD_CONFIG.supabaseKey);
        } catch (e) {
          console.warn('Supabase JS load skipped:', e);
        }
      }
      if (!yjsModule) {
        try {
          yjsModule = await import('https://esm.sh/yjs@13.6.20');
        } catch (e) {
          console.warn('Yjs load skipped (falling back to snapshot sync):', e);
        }
      }
    }

    function uint8ToB64(u8) {
      let bin = '';
      for (let i = 0; i < u8.length; i++) bin += String.fromCharCode(u8[i]);
      return btoa(bin);
    }

    function b64ToUint8(b64) {
      const bin = atob(b64);
      const u8 = new Uint8Array(bin.length);
      for (let i = 0; i < bin.length; i++) u8[i] = bin.charCodeAt(i);
      return u8;
    }

    // Flag for realtime availability (set by ensureRealtimeLibs)
    let realtimeAvailable = true;

    async function ensureRealtimeLibs() {
      if (!supabaseClient && CLOUD_CONFIG.supabaseUrl && CLOUD_CONFIG.supabaseKey) {
        try {
          const mod = await import('https://esm.sh/@supabase/supabase-js@2.49.1');
          supabaseClient = mod.createClient(CLOUD_CONFIG.supabaseUrl, CLOUD_CONFIG.supabaseKey);
        } catch (e) {
          console.warn('Supabase JS load skipped:', e);
        }
      }
      if (!yjsModule) {
        try {
          yjsModule = await import('https://esm.sh/yjs@13.6.20');
        } catch (e) {
          console.warn('Yjs load skipped (falling back to snapshot sync):', e);
        }
      }
      if (!supabaseClient || !yjsModule) {
        realtimeAvailable = false;
        showToast('Realtime Unavailable', 'Supabase/Yjs CDN blocked — using periodic snapshots only.', true);
        const strip = document.getElementById('presenceStrip');
        if (strip) strip.classList.add('hidden');
      }
    }

    function disconnectRealtimeChannel() {
      realtimeConnectGen += 1;
      if (yjsBroadcastTimer) { clearTimeout(yjsBroadcastTimer); yjsBroadcastTimer = null; }
      if (yjsSnapshotTimer) { clearTimeout(yjsSnapshotTimer); yjsSnapshotTimer = null; }
      yjsPendingUpdates = [];
      pendingSnapshotMap.clear();
      if (activeCloudChannel && supabaseClient) {
        try { supabaseClient.removeChannel(activeCloudChannel); } catch (e) {}
      }
      activeCloudChannel = null;
      activeYDoc = null;
      const strip = document.getElementById('presenceStrip');
      if (strip) { strip.innerHTML = ''; strip.classList.add('hidden'); }
    }

    async function connectRealtimeChannel(projectId, yjsStateB64 = null) {
      disconnectRealtimeChannel();
      const myGen = realtimeConnectGen;
      if (!cloudSession || !cloudSession.access_token) return;
      await ensureRealtimeLibs();
      if (myGen !== realtimeConnectGen || !supabaseClient) return;
      try {
        await supabaseClient.realtime.setAuth(cloudSession.access_token);
        if (myGen !== realtimeConnectGen) return;
        let doc = null;
        if (yjsModule) {
          doc = new yjsModule.Doc();
          // Attach update handler BEFORE initial population so we don't leak updates
          // but we use a flag to suppress broadcasting during initial population
          let isInitialPopulation = true;
          doc.on('update', (update, origin) => {
            if (isInitialPopulation || origin === 'remote' || isReadOnlyViewer() || !activeCloudChannel) return;
            yjsPendingUpdates.push(update);
            if (yjsBroadcastTimer) clearTimeout(yjsBroadcastTimer);
            yjsBroadcastTimer = setTimeout(() => {
              if (!yjsPendingUpdates.length || !activeCloudChannel) return;
              const merged = yjsModule.mergeUpdates(yjsPendingUpdates);
              yjsPendingUpdates = [];
              activeCloudChannel.send({
                type: 'broadcast',
                event: 'yjs-update',
                payload: { senderId: cloudSession.user_id, update: uint8ToB64(merged) },
              });
            }, 120);
          });
          for (const fname of projectFiles) {
            const yt = doc.getText(`file:${fname}`);
            yt.insert(0, fileContents[fname] || '');
          }
          // Apply persisted Yjs state if available (faster convergence, restores offline edits)
          if (yjsStateB64) {
            try {
              yjsModule.applyUpdate(doc, b64ToUint8(yjsStateB64), 'remote');
            } catch (e) {
              console.warn('Failed to apply persisted yjs_state_b64:', e);
            }
          }
          isInitialPopulation = false;
        }

        const ch = supabaseClient.channel(`collab:proj:${projectId}`, { config: { private: true, presence: { key: cloudSession.username } } });
        // Debounced manifest fetch to refresh diskHashes after remote updates
        let diskHashesRefreshTimer = null;
        const scheduleDiskHashesRefresh = () => {
          if (diskHashesRefreshTimer) clearTimeout(diskHashesRefreshTimer);
          diskHashesRefreshTimer = setTimeout(async () => {
            if (!activeCloudProjectId || !cloudSession) return;
            try {
              const manifest = await cloudFetch(`/projects/${encodeURIComponent(activeCloudProjectId)}/manifest`);
              if (manifest && manifest.files) {
                for (const f of manifest.files) {
                  if (f.kind === 'text' && f.sha256) diskHashes[f.path] = f.sha256;
                }
              }
            } catch (e) {}
          }, 1500);
        };
        ch.on('broadcast', { event: 'yjs-update' }, ({ payload }) => {
          if (!payload || !payload.update || !activeYDoc || !yjsModule) return;
          if (payload.senderId === cloudSession.user_id) return;
          try {
            applyingRemoteYjs = true;
            const prevActive = activeYDoc.getText(`file:${activeFile}`).toString();
            yjsModule.applyUpdate(activeYDoc, b64ToUint8(payload.update), 'remote');
            // Sync ALL files from Y.Doc, not only the active tab
            const known = new Set([...(projectFiles || []), activeFile]);
            known.forEach((fname) => {
              const nextContent = activeYDoc.getText(`file:${fname}`).toString();
              if (fileContents[fname] !== nextContent) {
                fileContents[fname] = nextContent;
              }
            });
            // Immediately fetch manifest to update diskHashes (no debounce) - prevents false 409s
            (async () => {
              if (!activeCloudProjectId || !cloudSession) return;
              try {
                const manifest = await cloudFetch(`/projects/${encodeURIComponent(activeCloudProjectId)}/manifest`);
                if (manifest && manifest.files) {
                  for (const f of manifest.files) {
                    if (f.kind === 'text' && f.sha256) diskHashes[f.path] = f.sha256;
                  }
                }
              } catch (e) {}
            })();
            const nextVal = fileContents[activeFile] || '';
            const ta = document.getElementById('latexCode');
            if (ta && ta.value !== nextVal) {
              const diff = computeMinimalTextDiff(prevActive, nextVal);
              const [ns, ne] = adjustSelectionForDiff(ta.selectionStart, ta.selectionEnd, diff);
              const prevTop = ta.scrollTop;
              const prevLeft = ta.scrollLeft;
              ta.value = nextVal;
              try { ta.setSelectionRange(ns, ne); } catch (e) {}
              ta.scrollTop = prevTop;
              ta.scrollLeft = prevLeft;
              updateLineNumbers();
              syncScroll();
            }
          } finally {
            applyingRemoteYjs = false;
          }
        });
        ch.on('broadcast', { event: 'sync-request' }, ({ payload }) => {
          if (!activeYDoc || !yjsModule || !payload || payload.senderId === cloudSession.user_id) return;
          try {
            const state = yjsModule.encodeStateAsUpdate(activeYDoc);
            ch.send({
              type: 'broadcast',
              event: 'sync-state',
              payload: { senderId: cloudSession.user_id, targetId: payload.senderId, state: uint8ToB64(state) },
            });
          } catch (e) {}
        });
        ch.on('broadcast', { event: 'sync-state' }, ({ payload }) => {
          if (!activeYDoc || !yjsModule || !payload || !payload.state) return;
          if (payload.targetId && payload.targetId !== cloudSession.user_id) return;
          if (payload.senderId === cloudSession.user_id) return;
          try {
            applyingRemoteYjs = true;
            yjsModule.applyUpdate(activeYDoc, b64ToUint8(payload.state), 'remote');
            const known = new Set([...(projectFiles || []), activeFile]);
            known.forEach((fname) => {
              const nextContent = activeYDoc.getText(`file:${fname}`).toString();
              if (fileContents[fname] !== nextContent) {
                fileContents[fname] = nextContent;
              }
              dirtyFiles[fname] = false;  // Clear dirty for ALL synced files
            });
            updateDirtyUI();
            const nextVal = fileContents[activeFile] || '';
            const ta = document.getElementById('latexCode');
            if (ta && ta.value !== nextVal) {
              ta.value = nextVal;
              fileContents[activeFile] = nextVal;
              updateLineNumbers();
              syncScroll();
            }
          } finally {
            applyingRemoteYjs = false;
          }
        });
        ch.on('presence', { event: 'sync' }, () => {
          const state = ch.presenceState();
          const users = [];
          Object.keys(state).forEach((k) => {
            const arr = state[k] || [];
            if (arr.length) users.push(arr[0]);
          });
          const strip = document.getElementById('presenceStrip');
          if (!strip) return;
          if (users.length <= 1) {
            strip.classList.add('hidden');
            return;
          }
          strip.classList.remove('hidden');
          // Refresh diskHashes on reconnection (SUBSCRIBED) to prevent stale hashes -> false 409s
          scheduleDiskHashesRefresh();
          strip.innerHTML = users.slice(0, 3).map((u) => {
            const nm = String(u.username || 'u');
            return `<span class="ls-presence-avatar" title="@${escapeHtml(nm)} (${escapeHtml(u.role || 'member')})">${escapeHtml((nm[0] || 'U').toUpperCase())}</span>`;
          }).join('');
        });
        if (myGen !== realtimeConnectGen) {
          try { supabaseClient.removeChannel(ch); } catch (e) {}
          return;
        }
        activeYDoc = doc;
        activeCloudChannel = ch;
        ch.subscribe(async (status) => {
          if (myGen !== realtimeConnectGen) return;
          if (status === 'SUBSCRIBED') {
            await ch.track({ username: cloudSession.username, role: activeCloudRole, activeFile });
            // Drain any local updates queued before SUBSCRIBED
            if (yjsPendingUpdates.length && yjsModule && activeCloudChannel) {
              const merged = yjsModule.mergeUpdates(yjsPendingUpdates);
              yjsPendingUpdates = [];
              activeCloudChannel.send({
                type: 'broadcast',
                event: 'yjs-update',
                payload: { senderId: cloudSession.user_id, update: uint8ToB64(merged) },
              });
            }
            ch.send({
              type: 'broadcast',
              event: 'sync-request',
              payload: { senderId: cloudSession.user_id },
            });
          }
        });
      } catch (e) {
        activeYDoc = null;
        console.warn('Realtime channel warning:', e);
      }
    }

    function pushLocalTextToYjs(filename, nextText) {
      if (!activeYDoc || !yjsModule) return;
      const yText = activeYDoc.getText(`file:${filename}`);
      const prev = yText.toString();
      const diff = computeMinimalTextDiff(prev, nextText);
      if (!diff) return;
      activeYDoc.transact(() => {
        if (applyingRemoteYjs) return;
        if (diff.deleteCount > 0) yText.delete(diff.index, diff.deleteCount);
        if (diff.insertText.length > 0) yText.insert(diff.index, diff.insertText);
      }, 'local');
    }

    async function flushPendingCloudSnapshot() {
      if (yjsSnapshotTimer) { clearTimeout(yjsSnapshotTimer); yjsSnapshotTimer = null; }
      if (!pendingSnapshotMap.size || isReadOnlyViewer()) return;
      // Flush ALL pending snapshots (one per file)
      for (const [filename, snap] of pendingSnapshotMap) {
        if (!snap || !snap.projectId || snap.projectId !== activeCloudProjectId) continue;
        // Re-read the live content: the user may have switched tabs or typed again
        // after scheduling, so pushing a stale buffer would silently overwrite the
        // newer edits on the server.
        const liveContent = fileContents[snap.filename];
        const snapPayload = {
          path: snap.filename,
          content_text: (liveContent !== undefined ? liveContent : snap.content),
          // Include expected_sha256 for optimistic concurrency control
          expected_sha256: diskHashes[snap.filename] || "",
        };
        try {
          const res = await cloudFetch(`/projects/${encodeURIComponent(snap.projectId)}/files/snapshot`, {
            method: 'POST',
            body: JSON.stringify({ files: [snapPayload] }),
          });
          if (snap.projectId === activeCloudProjectId) {
            activeCloudRevision = res.cloud_revision || activeCloudRevision;
            if (fileContents[snap.filename] === snap.content) dirtyFiles[snap.filename] = false;
            updateDirtyUI();
            setSyncFooter(`Cloud Saved (rev #${activeCloudRevision})`, false);
          }
        } catch (e) {
          console.warn('Cloud snapshot save warning:', e);
        }
      }
      pendingSnapshotMap.clear();
    }

    function flushPendingCloudSnapshotKeepalive() {
      if (!pendingSnapshotMap.size || !cloudSession || !cloudSession.access_token || isReadOnlyViewer()) return;
      const base = getCloudApiBase();
      if (!base) return;
      // Flush all pending using sendBeacon (keepalive)
      for (const [filename, snap] of pendingSnapshotMap) {
        if (!snap || !snap.projectId) continue;
        const keepContent = (fileContents[snap.filename] !== undefined) ? fileContents[snap.filename] : snap.content;
        try {
          fetch(`${base}/projects/${encodeURIComponent(snap.projectId)}/files/snapshot`, {
            method: 'POST',
            keepalive: true,
            headers: {
              'Content-Type': 'application/json',
              'Authorization': `Bearer ${cloudSession.access_token}`,
            },
            body: JSON.stringify({ files: [{ path: snap.filename, content_text: keepContent }] }),
          }).catch(() => {});
        } catch (e) {}
      }
      pendingSnapshotMap.clear();
    }

    function scheduleCloudSnapshotSave() {
      if (!activeCloudProjectId || isReadOnlyViewer()) return;
      // Track pending snapshots for ALL dirty files, not just activeFile
      for (const fname of Object.keys(dirtyFiles).filter((k) => dirtyFiles[k])) {
        pendingSnapshotMap.set(fname, {
          projectId: activeCloudProjectId,
          filename: fname,
          content: fileContents[fname] || '',
        });
      }
      if (yjsSnapshotTimer) clearTimeout(yjsSnapshotTimer);
      yjsSnapshotTimer = setTimeout(() => { flushPendingCloudSnapshot(); }, 1200);
    }

    window.addEventListener('DOMContentLoaded', async () => {
      await init();
      await initCloudSession();
    });
  </script>
</body>
</html>
"""

    rendered_html = html_template.replace("__PROJECTS_ROOT_LABEL__", runtime_root_label)
    rendered_html = rendered_html.replace("__API_BASE__", safe_js_json(api_base_url))
    cloud_cfg = {
        "supabaseUrl": "https://vfbjagcjbtplpnvwzzav.supabase.co",
        "supabaseKey": "sb_publishable_af12PJQI1fqqMl5FpWFA4w_mc8MTBFJ",
        "apiBase": "/api/cloud" if api_base_url == "__WEB__" else "https://vfbjagcjbtplpnvwzzav.supabase.co/functions/v1/collab-api",
        "isWebMode": api_base_url == "__WEB__",
    }
    rendered_html = rendered_html.replace("__CLOUD_CONFIG__", safe_js_json(cloud_cfg))
    rendered_html = rendered_html.replace("__CURRENT_PROJ_ID__", safe_js_json(project_id))
    rendered_html = rendered_html.replace("__PROJECTS_LIST__", safe_js_json(projects))
    rendered_html = rendered_html.replace("__PDF_BASE64__", safe_js_json(pdf_base64))
    rendered_html = rendered_html.replace("__PDF_HASH__", safe_js_json(pdf_hash))
    rendered_html = rendered_html.replace("__PROJECT_FILES__", safe_js_json(file_names))
    rendered_html = rendered_html.replace("__FILE_CONTENTS__", safe_js_json(file_contents))
    rendered_html = rendered_html.replace("__FILE_HASHES__", safe_js_json(file_hashes))
    rendered_html = rendered_html.replace("__PROJECT_TREE__", safe_js_json(project_tree))
    rendered_html = rendered_html.replace("__TREE_HASH__", safe_js_json(project_tree_hash))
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


def build_web(output_path: Path):
    """Builds standalone Vercel web studio HTML (zero local projects, zero local paths, zero secrets)."""
    rendered_html, _, _, _ = render_studio_html(project_id="", api_base_url="__WEB__", web_mode=True)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with open(output_path, "w", encoding="utf-8") as f:
        f.write(rendered_html)
    print(f"Built Vercel web HTML successfully to {output_path} ({len(rendered_html)} bytes)")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--project", "-p", default=None)
    parser.add_argument("--output", "-o", default=None)
    parser.add_argument("--workspace", "-w", default=None)
    parser.add_argument("--web", action="store_true", help="Build standalone Vercel web bundle")
    args = parser.parse_args()

    out_p = Path(args.output) if args.output else None
    ws_p = Path(args.workspace) if args.workspace else None
    if args.web:
        build_web(out_p or (SCRIPTS_DIR.parents[2] / "public" / "index.html"))
    else:
        build(project_id=args.project, output_path=out_p, workspace_dir=ws_p)
