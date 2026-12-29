import re
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = REPO_ROOT / "skills" / "latex-studio" / "scripts"
sys.path.insert(0, str(SCRIPTS_DIR))


def test_web_build_and_vercel_config(tmp_path):
    import build_ui

    vercel_cfg = REPO_ROOT / "vercel.json"
    assert vercel_cfg.exists(), "vercel.json missing"
    vc_text = vercel_cfg.read_text(encoding="utf-8")
    assert "vfbjagcjbtplpnvwzzav.supabase.co/functions/v1/collab-api" in vc_text

    out_html = tmp_path / "index.html"
    build_ui.build_web(output_path=out_html)
    assert out_html.exists()
    html = out_html.read_text(encoding="utf-8")

    # Zero secret leaks & zero local project/path leaks in public web build
    assert "SERVICE_ROLE" not in html
    assert "sb_secret_" not in html
    assert "let projectsList = [];" in html
    assert "bangla_trimodal_sentiment" not in html
    assert "banglasentemo55k" not in html
    assert "edtech_undergraduate_catalogue" not in html
    assert "C:\\\\Users" not in html
    assert "E:\\\\" not in html

    # Cloud config & accessible modals
    assert "vfbjagcjbtplpnvwzzav.supabase.co" in html
    assert 'id="authModal"' in html
    assert 'id="shareModal"' in html
    assert 'role="dialog"' in html
    assert 'aria-modal="true"' in html
    assert "computeAnchoredZoomScroll" in html

    # Verify the main inline <script> parses cleanly with node --check
    scripts = re.findall(r"<script[^>]*>([\s\S]*?)</script>", html)
    assert len(scripts) >= 3
    main_js = tmp_path / "main_check.js"
    main_js.write_text(scripts[-1], encoding="utf-8")
    proc = subprocess.run(["node", "--check", str(main_js)], capture_output=True, text=True)
    assert proc.returncode == 0, f"JS syntax error in generated HTML:\n{proc.stderr}"
