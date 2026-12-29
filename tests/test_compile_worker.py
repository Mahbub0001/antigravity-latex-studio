import base64
import sys
from pathlib import Path

import pytest
from fastapi import HTTPException

REPO_ROOT = Path(__file__).resolve().parents[1]
WORKER_DIR = REPO_ROOT / "compile-worker"
SCRIPTS_DIR = REPO_ROOT / "skills" / "latex-studio" / "scripts"
sys.path.insert(0, str(WORKER_DIR))
sys.path.insert(0, str(SCRIPTS_DIR))


def _load_worker():
    import compile_server
    return compile_server


def test_health_endpoint(tmp_path, monkeypatch):
    cs = _load_worker()
    monkeypatch.setattr(cs, "CACHE_DIR", tmp_path / "cache")
    cs.pdf_cache = cs.LruPdfCache(tmp_path / "cache", max_bytes=10 * 1024 * 1024)
    body = cs.health()
    assert body["status"] == "ok"
    assert "cache_entries" in body


def test_worker_secret_enforced(monkeypatch):
    cs = _load_worker()
    monkeypatch.setattr(cs, "WORKER_SECRET", "super-secret-token")
    payload = cs.CompilePayload(source_hash="abc", files=[])

    with pytest.raises(HTTPException) as exc1:
        cs.compile_endpoint(payload, x_worker_secret="")
    assert exc1.value.status_code == 401

    with pytest.raises(HTTPException) as exc2:
        cs.compile_endpoint(payload, x_worker_secret="wrong")
    assert exc2.value.status_code == 401


def test_rejects_unsafe_paths_and_extensions(monkeypatch):
    cs = _load_worker()
    monkeypatch.setattr(cs, "WORKER_SECRET", "")

    for bad in ("../evil.tex", "/etc/passwd.tex", ".git/config", "drop.exe", "page.html"):
        payload = cs.CompilePayload(
            source_hash="bad-path",
            main_file="main.tex",
            files=[cs.FileEntry(path=bad, kind="text", content_text="x")],
        )
        with pytest.raises(HTTPException) as exc:
            cs.compile_endpoint(payload, x_worker_secret="")
        assert exc.value.status_code == 400, f"expected 400 for {bad}, got {exc.value.status_code}"


def test_lru_cache_hit_skips_subprocess(tmp_path, monkeypatch):
    cs = _load_worker()
    monkeypatch.setattr(cs, "WORKER_SECRET", "")
    cs.pdf_cache = cs.LruPdfCache(tmp_path / "cache", max_bytes=10 * 1024 * 1024)

    fake_pdf = b"%PDF-1.4\n%fake\n"
    fake_synctex = b"fake-synctex-gz"
    calls = {"count": 0}

    def fake_run(files, main_file, source_hash):
        calls["count"] += 1
        return {
            "success": True,
            "pdf_bytes": fake_pdf,
            "synctex_gz_bytes": fake_synctex,
            "page_count": 1,
            "compile_time": 0.42,
            "error": "",
        }

    monkeypatch.setattr(cs, "run_tectonic_isolated", fake_run)
    payload = cs.CompilePayload(
        source_hash="hash-1234567890",
        main_file="main.tex",
        files=[cs.FileEntry(path="main.tex", kind="text", content_text="\\documentclass{article}\\begin{document}Hello\\end{document}")],
    )
    d1 = cs.compile_endpoint(payload, x_worker_secret="")
    assert d1["success"] is True
    assert d1["cached"] is False
    assert base64.b64decode(d1["pdf_base64"]) == fake_pdf
    assert calls["count"] == 1

    d2 = cs.compile_endpoint(payload, x_worker_secret="")
    assert d2["success"] is True
    assert d2["cached"] is True
    assert base64.b64decode(d2["pdf_base64"]) == fake_pdf
    assert calls["count"] == 1


def test_real_tectonic_compile_with_bengali(tmp_path, monkeypatch):
    import runtime_utils

    tectonic_bin = runtime_utils.find_tectonic_bin()
    if not Path(tectonic_bin).exists():
        pytest.skip("tectonic binary not installed locally")

    cs = _load_worker()
    monkeypatch.setattr(cs, "WORKER_SECRET", "")
    monkeypatch.setattr(cs, "TECTONIC_BIN", tectonic_bin)
    cs.pdf_cache = cs.LruPdfCache(tmp_path / "cache", max_bytes=10 * 1024 * 1024)

    tex = (
        "\\documentclass{article}\n"
        "\\begin{document}\n"
        "Hello World! বাংলা পরীক্ষা।\n"
        "\\end{document}\n"
    )
    payload = cs.CompilePayload(
        source_hash="real-bn-test-1",
        main_file="main.tex",
        files=[cs.FileEntry(path="main.tex", kind="text", content_text=tex)],
    )
    body = cs.compile_endpoint(payload, x_worker_secret="")
    assert body["success"] is True, body.get("error")
    assert body["page_count"] >= 1
    pdf_bytes = base64.b64decode(body["pdf_base64"])
    assert pdf_bytes.startswith(b"%PDF-")
