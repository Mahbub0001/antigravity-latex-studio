import base64
import binascii
import gzip
import hashlib
import hmac
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import uuid
from collections import OrderedDict
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from fastapi import FastAPI, Header, HTTPException
from pydantic import BaseModel

try:
    import pypdfium2 as pdfium
except Exception:
    pdfium = None

TECTONIC_BIN = os.environ.get("TECTONIC_BIN") or shutil.which("tectonic") or "tectonic"
WORKER_SECRET = os.environ.get("WORKER_SECRET", "").strip()
ALLOW_UNAUTH_WORKER = os.environ.get("ALLOW_UNAUTH_WORKER", "").strip() == "1"
CACHE_DIR = Path(os.environ.get("PDF_CACHE_DIR", "/tmp/pdf_cache"))
CACHE_MAX_BYTES = int(os.environ.get("PDF_CACHE_MAX_MB", "150")) * 1024 * 1024
COMPILE_TIMEOUT_S = int(os.environ.get("COMPILE_TIMEOUT_S", "50"))
QUEUE_WAIT_S = int(os.environ.get("QUEUE_WAIT_S", "30"))
MAX_FILE_BYTES = 15 * 1024 * 1024
MAX_TOTAL_BYTES = 35 * 1024 * 1024

EDITABLE_EXTS = {".tex", ".bib", ".cls", ".sty", ".txt", ".md", ".bst", ".def", ".cfg"}
SAFE_EXTS = EDITABLE_EXTS | {
    ".png", ".jpg", ".jpeg", ".gif", ".webp", ".svg", ".bmp", ".tif", ".tiff",
    ".pdf", ".eps",
    ".csv", ".tsv", ".json", ".yaml", ".yml", ".dat", ".xml", ".toml",
    ".ttf", ".otf", ".woff", ".woff2",
}
IGNORED_DIRS = {".git", ".trash", "__pycache__", ".ipynb_checkpoints", "node_modules"}
EXCLUDED_FILES = {"metadata.json", "latex_studio.html", ".DS_Store", "Thumbs.db"}

_BENGALI_CHAR_RE = re.compile(r"[\u0980-\u09FF\u0964\u0965]")
_BENGALI_SETUP_RE = re.compile(
    r"\\(?:usepackage(?:\[[^\]]*\])?\{[^}]*\b(?:fontspec|ucharclasses|polyglossia|bangla|bengali)\b[^}]*\}|"
    r"setmainfont|newfontfamily\s*\\?bengali|XeTeXinterchartokenstate)|"
    r"Script\s*=\s*Bengali|script\s*=\s*(?:beng|bng2)",
    re.IGNORECASE,
)
_BEGIN_DOC_RE = re.compile(r"^([^\n%]*?)(\\begin\{document\})", re.MULTILINE)
_BENGALI_FONT_CACHE: Optional[Tuple[str, str, Optional[str]]] = None
_BENGALI_FONT_CHECKED = False

_PREFERRED_BENGALI_FONTS: List[Tuple[str, str, Optional[str], Tuple[str, ...]]] = [
    ("Noto Serif Bengali", "bng2", "Noto Serif Bengali Bold", ("notoserifbengali",)),
    ("Kalpurush", "beng", None, ("kalpurush.ttf",)),
    ("SolaimanLipi", "beng", None, ("solaimanlipi",)),
    ("Nirmala UI", "bng2", "Nirmala UI Bold", ("nirmala.ttc", "nirmala.ttf")),
    ("Noto Sans Bengali", "bng2", "Noto Sans Bengali Bold", ("notosansbengali",)),
    ("Lohit Bengali", "beng", None, ("lohit",)),
    ("FreeSerif", "beng", "FreeSerif Bold", ("freeserif",)),
]

# Single-concurrency semaphore protects Koyeb Free 512MB RAM from parallel Tectonic OOMs.
compile_semaphore = threading.Semaphore(1)


class LruPdfCache:
    """Thread-safe SHA-256 content-addressed disk LRU cache for compiled PDFs & SyncTeX."""

    def __init__(self, cache_dir: Path, max_bytes: int = CACHE_MAX_BYTES):
        self.cache_dir = Path(cache_dir)
        self.max_bytes = max_bytes
        self._lock = threading.Lock()
        self._entries: "OrderedDict[str, int]" = OrderedDict()
        self._total_bytes = 0
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        self._load_existing()

    def _safe_key(self, key: str) -> str:
        return hashlib.sha256(key.encode("utf-8")).hexdigest() if not re.fullmatch(r"[0-9a-f]{32,64}", key) else key

    def _paths(self, safe_key: str) -> Tuple[Path, Path]:
        return self.cache_dir / f"{safe_key}.pdf", self.cache_dir / f"{safe_key}.meta.json"

    def _load_existing(self) -> None:
        with self._lock:
            for meta_path in sorted(self.cache_dir.glob("*.meta.json"), key=lambda p: p.stat().st_mtime):
                k = meta_path.name[:-10]
                pdf_path = self.cache_dir / f"{k}.pdf"
                if pdf_path.exists():
                    sz = pdf_path.stat().st_size + meta_path.stat().st_size
                    self._entries[k] = sz
                    self._total_bytes += sz

    def get(self, key: str) -> Optional[Dict]:
        safe_key = self._safe_key(key)
        pdf_path, meta_path = self._paths(safe_key)
        with self._lock:
            if safe_key not in self._entries or not pdf_path.exists() or not meta_path.exists():
                return None
            try:
                pdf_bytes = pdf_path.read_bytes()
                meta = json.loads(meta_path.read_text(encoding="utf-8"))
                self._entries.move_to_end(safe_key)
                return {
                    "pdf_bytes": pdf_bytes,
                    "synctex_gz_b64": meta.get("synctex_gz_b64", ""),
                    "page_count": int(meta.get("page_count", 0)),
                    "compile_time": float(meta.get("compile_time", 0.0)),
                }
            except Exception:
                pdf_path.unlink(missing_ok=True)
                meta_path.unlink(missing_ok=True)
                self._entries.pop(safe_key, None)
                return None

    def put(self, key: str, pdf_bytes: bytes, synctex_gz_b64: str, page_count: int, compile_time: float) -> None:
        safe_key = self._safe_key(key)
        pdf_path, meta_path = self._paths(safe_key)
        meta_raw = json.dumps({
            "synctex_gz_b64": synctex_gz_b64,
            "page_count": page_count,
            "compile_time": compile_time,
        }).encode("utf-8")
        entry_size = len(pdf_bytes) + len(meta_raw)
        if entry_size > self.max_bytes:
            return
        with self._lock:
            if safe_key in self._entries:
                self._total_bytes -= self._entries.pop(safe_key)
            while self._entries and (self._total_bytes + entry_size) > self.max_bytes:
                old_k, old_sz = self._entries.popitem(last=False)
                self._total_bytes -= old_sz
                op, om = self._paths(old_k)
                op.unlink(missing_ok=True)
                om.unlink(missing_ok=True)
            tag = uuid.uuid4().hex[:8]
            tmp_pdf = self.cache_dir / f".{safe_key}.{tag}.pdf.tmp"
            tmp_meta = self.cache_dir / f".{safe_key}.{tag}.meta.tmp"
            try:
                tmp_pdf.write_bytes(pdf_bytes)
                tmp_meta.write_bytes(meta_raw)
                os.replace(tmp_pdf, pdf_path)
                os.replace(tmp_meta, meta_path)
                self._entries[safe_key] = entry_size
                self._total_bytes += entry_size
            except Exception:
                tmp_pdf.unlink(missing_ok=True)
                tmp_meta.unlink(missing_ok=True)

    def count(self) -> int:
        with self._lock:
            return len(self._entries)


pdf_cache = LruPdfCache(CACHE_DIR, max_bytes=CACHE_MAX_BYTES)


def safe_rel_path(raw: str) -> Optional[str]:
    if not raw or "\x00" in raw or raw.startswith(("/", "\\")) or ":" in raw:
        return None
    norm = raw.replace("\\", "/")
    parts = norm.split("/")
    if any(not p or p in (".", "..") or p.startswith(".") or p in IGNORED_DIRS for p in parts):
        return None
    norm_path = "/".join(parts)
    if parts[-1] in EXCLUDED_FILES or norm_path.lower() == "main.pdf":
        return None
    ext = Path(parts[-1]).suffix.lower()
    if ext not in SAFE_EXTS:
        return None
    return norm_path


def _strip_tex_comments(text: str) -> str:
    return "\n".join(re.sub(r"(?<!\\)%.*$", "", line) for line in text.splitlines())


def detect_bengali_font() -> Optional[Tuple[str, str, Optional[str]]]:
    global _BENGALI_FONT_CACHE, _BENGALI_FONT_CHECKED
    if _BENGALI_FONT_CHECKED:
        return _BENGALI_FONT_CACHE
    _BENGALI_FONT_CHECKED = True

    installed = set()
    bold_families = set()
    fc_list = shutil.which("fc-list")
    fc_ok = False
    if fc_list:
        try:
            proc = subprocess.run(
                [fc_list, ":lang=bn", "family", "style"],
                capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=8,
                creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
            )
            if proc.returncode == 0:
                fc_ok = True
                for line in (proc.stdout or "").splitlines():
                    fam_part, _, style_part = line.partition(":")
                    has_bold = "bold" in style_part.lower()
                    for part in fam_part.split(","):
                        nm = part.strip().lower()
                        if nm:
                            installed.add(nm)
                            if has_bold:
                                bold_families.add(nm)
        except Exception:
            # Transient fc-list timeout: do not permanently cache None!
            _BENGALI_FONT_CHECKED = False

    font_files: List[str] = []
    search_dirs = [
        Path("/usr/share/fonts"), Path("/usr/local/share/fonts"),
        Path(os.environ.get("WINDIR", r"C:\Windows")) / "Fonts",
    ]
    for d in search_dirs:
        if d.is_dir():
            try:
                it = d.iterdir() if os.name == "nt" else d.rglob("*")
                for entry in it:
                    if entry.suffix.lower() in (".ttf", ".otf", ".ttc"):
                        font_files.append(entry.name.lower())
            except Exception:
                pass

    for fam, script_tag, bold_fam, hints in _PREFERRED_BENGALI_FONTS:
        fam_lo = fam.lower()
        if fam_lo in installed or any(h in fn and "ansi" not in fn for h in hints for fn in font_files):
            if bold_fam and (bold_fam.lower() in installed or os.name == "nt"):
                bold_ok = bold_fam
            elif fam_lo in bold_families:
                bold_ok = f"{fam}/B"
            else:
                bold_ok = None
            _BENGALI_FONT_CACHE = (fam, script_tag, bold_ok)
            return _BENGALI_FONT_CACHE

    if os.name == "nt":
        _BENGALI_FONT_CACHE = ("Nirmala UI", "bng2", "Nirmala UI Bold")
        return _BENGALI_FONT_CACHE
    return None


def apply_bengali_hook_if_needed(main_tex: Path, work_dir: Path) -> Optional[Path]:
    if not main_tex.exists():
        return None
    src = main_tex.read_text(encoding="utf-8", errors="ignore")
    m_doc = _BEGIN_DOC_RE.search(src)
    if not m_doc:
        return None
    if _BENGALI_SETUP_RE.search(_strip_tex_comments(src[: m_doc.start()])):
        return None
    has_bn = bool(_BENGALI_CHAR_RE.search(_strip_tex_comments(src)))
    if not has_bn:
        for fp in work_dir.rglob("*"):
            if fp.is_file() and fp.suffix.lower() in (".tex", ".bib"):
                if _BENGALI_CHAR_RE.search(_strip_tex_comments(fp.read_text(encoding="utf-8", errors="ignore"))):
                    has_bn = True
                    break
    if not has_bn:
        return None
    font_info = detect_bengali_font()
    if not font_info:
        return None
    font_name, script_tag, bold_name = font_info
    reg_spec = f"{font_name}/OT:script={script_tag};language=dflt;"
    bold_spec = f"{bold_name}/OT:script={script_tag};language=dflt;" if bold_name else f"{font_name}/OT:script={script_tag};language=dflt;embolden=1.15;"
    ital_spec = f"{font_name}/OT:script={script_tag};language=dflt;slant=0.18;"
    hook = (
        f"\\makeatletter"
        f"\\def\\ls@bnbx{{bx}}\\def\\ls@bnb{{b}}\\def\\ls@bnit{{it}}\\def\\ls@bnsl{{sl}}"
        f"\\def\\ls@applybn{{"
        f"\\ifx\\f@series\\ls@bnbx\\font\\ls@bn=\"{bold_spec}\" at \\f@size pt\\relax"
        f"\\else\\ifx\\f@series\\ls@bnb\\font\\ls@bn=\"{bold_spec}\" at \\f@size pt\\relax"
        f"\\else\\ifx\\f@shape\\ls@bnit\\font\\ls@bn=\"{ital_spec}\" at \\f@size pt\\relax"
        f"\\else\\ifx\\f@shape\\ls@bnsl\\font\\ls@bn=\"{ital_spec}\" at \\f@size pt\\relax"
        f"\\else\\font\\ls@bn=\"{reg_spec}\" at \\f@size pt\\relax"
        f"\\fi\\fi\\fi\\fi\\ls@bn}}"
        f"\\makeatother"
        f"\\XeTeXinterchartokenstate=1"
        f"\\newXeTeXintercharclass\\lsBnClass"
        f"\\count255=\"0980\\loop\\XeTeXcharclass\\count255=\\lsBnClass\\advance\\count255 by 1\\ifnum\\count255<\"0A00\\repeat"
        f"\\XeTeXcharclass\"0964=\\lsBnClass"
        f"\\XeTeXcharclass\"0965=\\lsBnClass"
        f"\\XeTeXcharclass\"200C=\\lsBnClass"
        f"\\XeTeXcharclass\"200D=\\lsBnClass"
        f"\\XeTeXinterchartoks 0 \\lsBnClass={{\\begingroup\\csname ls@applybn\\endcsname}}"
        f"\\XeTeXinterchartoks 4095 \\lsBnClass={{\\begingroup\\csname ls@applybn\\endcsname}}"
        f"\\XeTeXinterchartoks \\lsBnClass 0={{\\endgroup}}"
        f"\\XeTeXinterchartoks \\lsBnClass 4095={{\\endgroup}}"
    )
    patched = src[: m_doc.start(2)] + hook + src[m_doc.start(2):]
    # Stage next to main_tex so relative \input{} / \includegraphics{} still resolve for nested main_file!
    staged = main_tex.parent / ".ls_bn_build.tex"
    staged.write_text(patched, encoding="utf-8")
    return staged


def _decode_file_bytes(entry: Dict, rel: str) -> bytes:
    if entry.get("kind") == "binary":
        raw_b64 = entry.get("data_base64") or ""
        if "," in raw_b64 and raw_b64.startswith("data:"):
            raw_b64 = raw_b64.split(",", 1)[1]
        est_bytes = (len(raw_b64) * 3) // 4
        if est_bytes > MAX_FILE_BYTES + 4:
            raise HTTPException(status_code=400, detail=f"File exceeds size limit: {rel}")
        try:
            data = base64.b64decode(raw_b64, validate=True)
        except (binascii.Error, ValueError):
            raise HTTPException(status_code=400, detail=f"Invalid base64 payload for {rel}")
    else:
        data = (entry.get("content_text") or "").encode("utf-8")
    if len(data) > MAX_FILE_BYTES:
        raise HTTPException(status_code=400, detail=f"File exceeds size limit: {rel}")
    return data


def compute_authoritative_cache_key(main_file: str, file_entries: List[Tuple[str, bytes]]) -> str:
    rows = [f"MAIN:{main_file}"]
    for rel, data in sorted(file_entries, key=lambda x: x[0]):
        rows.append(f"{rel}:{hashlib.sha256(data).hexdigest()}")
    return hashlib.sha256("\n".join(rows).encode("utf-8")).hexdigest()


def run_tectonic_isolated(files: List[Dict], main_file: str, source_hash: str) -> Dict:
    t0 = time.time()
    work_dir = Path(tempfile.mkdtemp(prefix="ls_compile_"))
    try:
        for f in files:
            rel = f["path"]
            data = f["bytes"]
            dest = (work_dir / rel).resolve()
            dest.relative_to(work_dir.resolve())
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(data)

        main_tex = work_dir / main_file
        if not main_tex.exists():
            return {"success": False, "compile_time": round(time.time() - t0, 2), "error": f"{main_file} not found"}

        staged = apply_bengali_hook_if_needed(main_tex, work_dir)
        target = staged if staged is not None else main_tex

        remaining = max(5.0, float(COMPILE_TIMEOUT_S) - (time.time() - t0))
        kwargs = dict(
            capture_output=True, text=True, encoding="utf-8", errors="replace",
            cwd=str(main_tex.parent), timeout=remaining,
            creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
        )
        proc = subprocess.run([TECTONIC_BIN, "-C", "--synctex", str(target), "--outdir", str(main_tex.parent)], **kwargs)
        if proc.returncode != 0:
            combined = ((proc.stderr or "") + "\n" + (proc.stdout or "")).lower()
            rem2 = float(COMPILE_TIMEOUT_S) - (time.time() - t0)
            if rem2 > 3.0 and any(sig in combined for sig in ("only-cached", "only cached", "not found in cache", "cannot download", "not cached")):
                kwargs["timeout"] = rem2
                proc = subprocess.run([TECTONIC_BIN, "--synctex", str(target), "--outdir", str(main_tex.parent)], **kwargs)

        out_pdf = main_tex.parent / f"{target.stem}.pdf"
        out_sync = main_tex.parent / f"{target.stem}.synctex.gz"
        compile_time = round(time.time() - t0, 2)

        if proc.returncode == 0 and out_pdf.exists():
            pdf_bytes = out_pdf.read_bytes()
            synctex_bytes = b""
            if out_sync.exists():
                try:
                    with gzip.open(out_sync, "rt", encoding="utf-8", errors="replace") as gf:
                        rewritten = gf.read()
                    wd_prefix = str(work_dir.resolve()).replace("\\", "/") + "/"
                    rewritten = rewritten.replace(str(work_dir.resolve()) + os.sep, "").replace(wd_prefix, "")
                    if staged is not None:
                        rewritten = rewritten.replace(staged.name, main_tex.name)
                    synctex_bytes = gzip.compress(rewritten.encode("utf-8"))
                except Exception:
                    synctex_bytes = out_sync.read_bytes()
            page_count = 1
            if pdfium is not None:
                try:
                    doc = pdfium.PdfDocument(pdf_bytes)
                    page_count = len(doc)
                    doc.close()
                except Exception:
                    page_count = 1
            return {
                "success": True,
                "pdf_bytes": pdf_bytes,
                "synctex_gz_bytes": synctex_bytes,
                "page_count": page_count,
                "compile_time": compile_time,
                "error": "",
            }

        err_raw = ((proc.stderr or "") + "\n" + (proc.stdout or "")).replace(".ls_bn_build.tex", main_file)
        err_lines = [l for l in err_raw.splitlines() if "error:" in l.lower() or "fatal" in l.lower() or l.lstrip().startswith("!")]
        if not err_lines:
            err_lines = err_raw.splitlines()[-15:]
        return {"success": False, "compile_time": compile_time, "error": "\n".join(err_lines)}
    except subprocess.TimeoutExpired:
        return {"success": False, "compile_time": round(time.time() - t0, 2), "error": f"Compilation timed out after {COMPILE_TIMEOUT_S}s"}
    finally:
        shutil.rmtree(work_dir, ignore_errors=True)


class FileEntry(BaseModel):
    path: str
    kind: str = "text"
    content_text: Optional[str] = None
    data_base64: Optional[str] = None


class CompilePayload(BaseModel):
    source_hash: str
    main_file: str = "main.tex"
    files: List[FileEntry]


app = FastAPI(title="LaTeX Studio Compile Worker")


@app.get("/health")
def health():
    return {
        "status": "ok",
        "engine": "Tectonic XeTeX",
        "cache_entries": pdf_cache.count(),
    }


@app.post("/compile")
def compile_endpoint(payload: CompilePayload, x_worker_secret: str = Header(default="")):
    # Fail closed unless WORKER_SECRET is configured (or ALLOW_UNAUTH_WORKER=1 explicitly for local tests)
    if not WORKER_SECRET:
        if not ALLOW_UNAUTH_WORKER:
            raise HTTPException(status_code=503, detail="WORKER_SECRET not configured on compile worker")
    elif not hmac.compare_digest(x_worker_secret or "", WORKER_SECRET):
        raise HTTPException(status_code=401, detail="Invalid worker secret")

    main_file = safe_rel_path(payload.main_file)
    if not main_file or Path(main_file).suffix.lower() != ".tex":
        raise HTTPException(status_code=400, detail="Invalid main_file")

    if not payload.source_hash:
        raise HTTPException(status_code=400, detail="source_hash is required")

    decoded_files: List[Dict] = []
    hash_inputs: List[Tuple[str, bytes]] = []
    total_bytes = 0
    for f in payload.files:
        rel = safe_rel_path(f.path)
        if not rel:
            raise HTTPException(status_code=400, detail=f"Unsafe or disallowed file path: {f.path}")
        raw_bytes = _decode_file_bytes({"kind": f.kind, "content_text": f.content_text, "data_base64": f.data_base64}, rel)
        total_bytes += len(raw_bytes)
        if total_bytes > MAX_TOTAL_BYTES:
            raise HTTPException(status_code=413, detail="Project payload exceeds 35 MB limit")
        decoded_files.append({"path": rel, "bytes": raw_bytes})
        hash_inputs.append((rel, raw_bytes))

    # Authoritative server-computed cache key (includes main_file + real file contents; prevents poisoning)
    cache_key = compute_authoritative_cache_key(main_file, hash_inputs)

    cached = pdf_cache.get(cache_key)
    if cached:
        return {
            "success": True,
            "cached": True,
            "page_count": cached["page_count"],
            "compile_time": cached["compile_time"],
            "pdf_base64": base64.b64encode(cached["pdf_bytes"]).decode("utf-8"),
            "synctex_gz_b64": cached["synctex_gz_b64"],
            "error": "",
        }

    acquired = compile_semaphore.acquire(timeout=QUEUE_WAIT_S)
    if not acquired:
        raise HTTPException(status_code=503, detail="Compile worker busy; please retry shortly")
    try:
        cached = pdf_cache.get(cache_key)
        if cached:
            return {
                "success": True,
                "cached": True,
                "page_count": cached["page_count"],
                "compile_time": cached["compile_time"],
                "pdf_base64": base64.b64encode(cached["pdf_bytes"]).decode("utf-8"),
                "synctex_gz_b64": cached["synctex_gz_b64"],
                "error": "",
            }
        res = run_tectonic_isolated(decoded_files, main_file, cache_key)
    finally:
        compile_semaphore.release()

    if not res.get("success"):
        return {
            "success": False,
            "cached": False,
            "compile_time": res.get("compile_time", 0),
            "error": res.get("error", "Compilation failed"),
        }

    pdf_bytes = res["pdf_bytes"]
    synctex_b64 = base64.b64encode(res.get("synctex_gz_bytes") or b"").decode("utf-8")
    pdf_cache.put(cache_key, pdf_bytes, synctex_b64, res["page_count"], res["compile_time"])
    return {
        "success": True,
        "cached": False,
        "page_count": res["page_count"],
        "compile_time": res["compile_time"],
        "pdf_base64": base64.b64encode(pdf_bytes).decode("utf-8"),
        "synctex_gz_b64": synctex_b64,
        "error": "",
    }
