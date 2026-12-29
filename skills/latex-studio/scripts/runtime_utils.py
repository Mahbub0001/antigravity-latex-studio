import datetime
import gzip
import hashlib
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import threading
import time
import unicodedata
import urllib.request
import uuid
from pathlib import Path
from typing import Dict, List, Optional, Tuple

_STATE_LOCK = threading.Lock()
_TECTONIC_VERSION_CACHE: Optional[str] = None

SCRIPTS_DIR = Path(__file__).resolve().parent
PLUGIN_ROOT = SCRIPTS_DIR.parents[2]
DEFAULT_PROJECTS_ROOT = PLUGIN_ROOT / "projects"
RUNTIME_STATE_FILE = PLUGIN_ROOT / "runtime_state.json"

# Predictable fixed ports (outside common Windows Hyper-V 7318-7417 exclusion range first)
FIXED_API_PORTS = [17357, 17358, 17359, 27357, 27358, 37357, 47357, 8757, 9857, 7357]
CANDIDATE_PORTS = FIXED_API_PORTS

EDITABLE_EXTENSIONS = {".tex", ".bib", ".cls", ".sty", ".txt", ".md", ".bst", ".def", ".cfg"}
SAFE_SYNC_EXTENSIONS = EDITABLE_EXTENSIONS | {
    ".png", ".jpg", ".jpeg", ".gif", ".webp", ".svg", ".bmp", ".tif", ".tiff",
    ".pdf", ".eps",
    ".csv", ".tsv", ".json", ".yaml", ".yml", ".dat", ".xml", ".toml",
    ".ttf", ".otf", ".woff", ".woff2",
}
MAX_EDITABLE_FILE_BYTES = 1_000_000
IGNORED_DIR_NAMES = {".git", ".trash", "__pycache__", ".ipynb_checkpoints", "node_modules"}
ZIP_EXCLUDED_EXTENSIONS = {
    ".aux", ".log", ".out", ".xdv", ".fls", ".fdb_latexmk",
    ".bbl", ".blg", ".toc", ".lof", ".lot", ".synctex", ".gz",
    ".nav", ".snm", ".vrb", ".html", ".htm", ".pyc", ".tmp",
}
ZIP_EXCLUDED_FILES = {"metadata.json", "latex_studio.html", ".DS_Store", "Thumbs.db"}


def find_tectonic_bin() -> str:
    if os.environ.get("TECTONIC_BIN") and os.path.isfile(os.environ["TECTONIC_BIN"]):
        return os.environ["TECTONIC_BIN"]
    which_bin = shutil.which("tectonic")
    if which_bin:
        return which_bin
    home = Path.home()
    exe_name = "tectonic.exe" if os.name == "nt" else "tectonic"
    for cand in [
        home / ".gemini" / "antigravity" / "tools" / "tectonic" / exe_name,
        home / ".local" / "bin" / exe_name,
    ]:
        if cand.exists():
            return str(cand)
    return "tectonic"


def get_tectonic_version(tectonic_bin: Optional[str] = None) -> str:
    global _TECTONIC_VERSION_CACHE
    if _TECTONIC_VERSION_CACHE:
        return _TECTONIC_VERSION_CACHE
    exe = tectonic_bin or find_tectonic_bin()
    try:
        proc = subprocess.run(
            [exe, "--version"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=5,
            creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
        )
        out = (proc.stdout or proc.stderr or "").strip().splitlines()
        if proc.returncode == 0 and out:
            ver = out[0].strip()
            # Normalize e.g. "tectonic 0.15.0" -> "Tectonic 0.15.0"
            if ver.lower().startswith("tectonic"):
                ver = "Tectonic" + ver[len("tectonic"):]
            _TECTONIC_VERSION_CACHE = ver
            return ver
    except Exception:
        pass
    _TECTONIC_VERSION_CACHE = "Tectonic XeTeX"
    return _TECTONIC_VERSION_CACHE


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
    ("Nirmala Text", "bng2", "Nirmala Text Bold", ("nirmala.ttc",)),
    ("Kohinoor Bangla", "bng2", "Kohinoor Bangla Semibold", ("kohinoorbangla",)),
    ("Bangla Sangam MN", "bng2", "Bangla Sangam MN Bold", ("banglasangammn",)),
    ("Noto Sans Bengali", "bng2", "Noto Sans Bengali Bold", ("notosansbengali",)),
    ("Siyam Rupali", "beng", None, ("siyamrupali.ttf", "siyamrupali_1.ttf")),
    ("Lohit Bengali", "beng", None, ("lohit",)),
    ("FreeSerif", "beng", "FreeSerif Bold", ("freeserif",)),
    ("Nikosh", "beng", None, ("nikosh.ttf",)),
    ("Mukti Narrow", "beng", None, ("muktinarrow.ttf",)),
]


def detect_system_bengali_font() -> Optional[Tuple[str, str, Optional[str]]]:
    """Detects the best available Unicode Bengali OpenType font on the host OS.
    Returns (family_name, ot_script_tag, optional_bold_family_name)."""
    global _BENGALI_FONT_CACHE, _BENGALI_FONT_CHECKED
    if _BENGALI_FONT_CHECKED:
        return _BENGALI_FONT_CACHE
    _BENGALI_FONT_CHECKED = True

    installed_families = set()
    fc_list = shutil.which("fc-list")
    if fc_list:
        try:
            proc = subprocess.run(
                [fc_list, ":lang=bn", "family"],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=5,
                creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
            )
            if proc.returncode == 0:
                for line in (proc.stdout or "").splitlines():
                    for part in line.split(","):
                        name = part.strip()
                        if name:
                            installed_families.add(name.lower())
        except Exception:
            pass

    font_files = []
    font_dirs: List[Path] = []
    if os.name == "nt":
        font_dirs.extend([
            Path(os.environ.get("WINDIR", r"C:\Windows")) / "Fonts",
            Path(os.environ.get("LOCALAPPDATA", "")) / "Microsoft" / "Windows" / "Fonts",
        ])
    elif sys.platform == "darwin":
        font_dirs.extend([
            Path("/System/Library/Fonts"),
            Path("/Library/Fonts"),
            Path.home() / "Library" / "Fonts",
        ])
    else:
        font_dirs.extend([
            Path("/usr/share/fonts"),
            Path("/usr/local/share/fonts"),
            Path.home() / ".local" / "share" / "fonts",
        ])

    for d in font_dirs:
        if d.is_dir():
            try:
                if os.name == "nt":
                    for entry in d.iterdir():
                        font_files.append(entry.name.lower())
                else:
                    for entry in d.rglob("*"):
                        if entry.suffix.lower() in (".ttf", ".otf", ".ttc"):
                            font_files.append(entry.name.lower())
            except Exception:
                pass

    for family, script_tag, bold_family, file_hints in _PREFERRED_BENGALI_FONTS:
        fam_ok = family.lower() in installed_families
        # Match Unicode font files explicitly (skip ANSI/Bijoy legacy fonts)
        file_ok = any(
            hint in fn and "ansi" not in fn
            for hint in file_hints
            for fn in font_files
        )
        if fam_ok or file_ok:
            bold_ok = bold_family if (bold_family and (bold_family.lower() in installed_families or os.name == "nt")) else None
            # For Nirmala UI on Windows, confirm NirmalaB / Nirmala.ttc exists
            if family == "Nirmala UI" and os.name == "nt":
                bold_ok = "Nirmala UI Bold"
            _BENGALI_FONT_CACHE = (family, script_tag, bold_ok)
            return _BENGALI_FONT_CACHE

    if os.name == "nt":
        _BENGALI_FONT_CACHE = ("Nirmala UI", "bng2", "Nirmala UI Bold")
        return _BENGALI_FONT_CACHE

    _BENGALI_FONT_CACHE = None
    return None


def _build_bengali_xetex_hook(font_name: str, script_tag: str, bold_font_name: Optional[str]) -> str:
    """Builds a single-line, zero-package pure XeTeX hook for Bengali Unicode shaping.
    Single-line layout keeps SyncTeX line numbers 100% identical to the user's main.tex."""
    reg_spec = f"{font_name}/OT:script={script_tag};language=dflt;"
    if bold_font_name:
        bold_spec = f"{bold_font_name}/OT:script={script_tag};language=dflt;"
    else:
        bold_spec = f"{font_name}/OT:script={script_tag};language=dflt;embolden=1.15;"
    ital_spec = f"{font_name}/OT:script={script_tag};language=dflt;slant=0.18;"
    return (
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


def _strip_tex_comments(text: str) -> str:
    out_lines = []
    for line in text.splitlines():
        cleaned = re.sub(r"(?<!\\)%.*$", "", line)
        out_lines.append(cleaned)
    return "\n".join(out_lines)


def _prepare_bengali_build_source(main_tex: Path, p_dir: Path) -> Optional[Path]:
    """If the project contains Bengali Unicode text without explicit font setup,
    creates a temporary staged .tex copy with a pure-XeTeX Bengali hook injected on the
    exact \\begin{document} line (preserving main.tex untouched and SyncTeX line numbers)."""
    if not main_tex.exists():
        return None
    try:
        main_src = main_tex.read_text(encoding="utf-8", errors="ignore")
    except Exception:
        return None

    m_doc = _BEGIN_DOC_RE.search(main_src)
    if not m_doc:
        return None

    preamble = _strip_tex_comments(main_src[: m_doc.start()])
    if _BENGALI_SETUP_RE.search(preamble):
        return None

    found_bn = bool(_BENGALI_CHAR_RE.search(_strip_tex_comments(main_src)))
    if not found_bn:
        try:
            for rel in list_project_text_files(p_dir):
                if rel == main_tex.name or not rel.lower().endswith((".tex", ".bib")):
                    continue
                fp = p_dir / rel
                if fp.exists() and _BENGALI_CHAR_RE.search(_strip_tex_comments(fp.read_text(encoding="utf-8", errors="ignore"))):
                    found_bn = True
                    break
        except Exception:
            pass
    if not found_bn:
        return None

    font_info = detect_system_bengali_font()
    if not font_info:
        return None

    hook = _build_bengali_xetex_hook(*font_info)
    # Inject on the exact same line right before \begin{document} -> zero line-number shift!
    patched = main_src[: m_doc.start(2)] + hook + main_src[m_doc.start(2):]
    staged_path = p_dir / f".ls_bn_build_{os.getpid()}_{threading.get_ident()}_{uuid.uuid4().hex[:8]}.tex"
    with open(staged_path, "w", encoding="utf-8", newline="") as f:
        f.write(patched)
    return staged_path


def _rewrite_synctex_source_name(synctex_gz: Path, temp_name: str, real_name: str, out_gz: Path) -> None:
    """Rewrites SyncTeX Input: paths pointing to the temporary build file back to main.tex."""
    try:
        with gzip.open(synctex_gz, "rt", encoding="utf-8", errors="replace") as f:
            data = f.read()
        updated = data.replace(temp_name, real_name)
        with gzip.open(out_gz, "wt", encoding="utf-8", newline="\n") as f:
            f.write(updated)
    except Exception:
        try:
            shutil.move(str(synctex_gz), str(out_gz))
        except Exception:
            pass


def compile_tex_with_tectonic(
    tectonic_bin: str,
    main_tex: Path,
    p_dir: Path,
    prefer_cached: bool = True,
    synctex: bool = True,
) -> Tuple[subprocess.CompletedProcess, float]:
    """Compiles main_tex inside p_dir safely with UTF-8 decoding.
    Tries offline-cached (-C) mode first for speed, and automatically retries
    online if Tectonic reports missing cached resources/packages.
    Automatically enables pure-XeTeX Bengali font shaping when Bengali Unicode
    text is detected without explicit font configuration (zero mutation of main.tex)."""
    t0 = time.time()
    synctex_flag = ["--synctex"] if synctex else []
    staged_tex = _prepare_bengali_build_source(main_tex, p_dir)
    compile_target = staged_tex if staged_tex is not None else main_tex

    base_cmd = [tectonic_bin, *synctex_flag, str(compile_target), "--outdir", str(p_dir)]
    run_kwargs = dict(
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        cwd=str(p_dir),
        creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
    )

    try:
        if prefer_cached:
            proc = subprocess.run([tectonic_bin, "-C", *synctex_flag, str(compile_target), "--outdir", str(p_dir)], **run_kwargs)
            if proc.returncode != 0:
                combined = ((proc.stderr or "") + "\n" + (proc.stdout or "")).lower()
                cache_miss_signals = (
                    "only-cached",
                    "only cached",
                    "not found in cache",
                    "cannot download",
                    "not cached",
                    "network access disabled",
                    "couldn't open",
                    "could not open",
                    "file `",
                    "unable to find",
                    "no such file",
                )
                # Only retry online when failure looks like a missing cached TeX package/font
                if any(sig in combined for sig in cache_miss_signals):
                    proc = subprocess.run(base_cmd, **run_kwargs)
        else:
            proc = subprocess.run(base_cmd, **run_kwargs)

        if staged_tex is not None:
            temp_stem = staged_tex.stem
            real_stem = main_tex.stem
            temp_pdf = p_dir / f"{temp_stem}.pdf"
            real_pdf = p_dir / f"{real_stem}.pdf"
            if proc.returncode == 0 and temp_pdf.exists():
                os.replace(str(temp_pdf), str(real_pdf))

            temp_synctex = p_dir / f"{temp_stem}.synctex.gz"
            real_synctex = p_dir / f"{real_stem}.synctex.gz"
            if proc.returncode == 0 and temp_synctex.exists():
                _rewrite_synctex_source_name(temp_synctex, staged_tex.name, main_tex.name, real_synctex)

            # Rewrite temp filename references in diagnostics back to main.tex
            stdout_clean = (proc.stdout or "").replace(staged_tex.name, main_tex.name)
            stderr_clean = (proc.stderr or "").replace(staged_tex.name, main_tex.name)
            proc = subprocess.CompletedProcess(
                args=proc.args, returncode=proc.returncode, stdout=stdout_clean, stderr=stderr_clean
            )

        return proc, round(time.time() - t0, 2)
    finally:
        if staged_tex is not None:
            for left in p_dir.glob(f"{staged_tex.stem}.*"):
                try:
                    left.unlink()
                except Exception:
                    pass
            try:
                if staged_tex.exists():
                    staged_tex.unlink()
            except Exception:
                pass


def write_text_preserving_eol(path: Path, text: str) -> None:
    """Writes UTF-8 text atomically while preserving the existing file's CRLF/LF line endings."""
    eol = "\n"
    if path.exists():
        try:
            raw = path.read_bytes()
            if b"\r\n" in raw and raw.count(b"\r\n") >= raw.count(b"\n") - raw.count(b"\r\n"):
                eol = "\r\n"
        except Exception:
            pass
    normalized = text.replace("\r\n", "\n").replace("\r", "\n")
    out = normalized.replace("\n", eol) if eol != "\n" else normalized
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = path.parent / f".{path.name}.{os.getpid()}.{uuid.uuid4().hex[:8]}.tmp"
    try:
        with open(tmp_path, "w", encoding="utf-8", newline="") as f:
            f.write(out)
        os.replace(str(tmp_path), str(path))
    except Exception:
        try:
            if tmp_path.exists():
                tmp_path.unlink()
        except Exception:
            pass
        raise


def slugify_project_name(title: str, fallback: str = "project") -> str:
    """Unicode-safe slug keeping letters, digits, combining marks (e.g. Bengali), and underscore."""
    s = (title or "").lower().strip().replace(" ", "_").replace("-", "_")
    cleaned = []
    for c in s:
        if c == "_":
            cleaned.append("_")
        else:
            cat = unicodedata.category(c)
            if cat and cat[0] in ("L", "N", "M"):
                cleaned.append(c)
    slug = re.sub(r"_+", "_", "".join(cleaned)).strip("_.")
    return slug or fallback


_SYNCTEX_REC_RE = re.compile(
    r"^([\[\(hvkxg$])(\d+),(\d+):(-?\d+),(-?\d+)(?::(-?\d+),(-?\d+)(?:,(-?\d+))?)?"
)


def _open_synctex_text(p_dir: Path) -> Optional[str]:
    gz_path = p_dir / "main.synctex.gz"
    plain_path = p_dir / "main.synctex"
    try:
        if gz_path.exists():
            with gzip.open(gz_path, "rt", encoding="utf-8", errors="replace") as f:
                return f.read()
        if plain_path.exists():
            return plain_path.read_text(encoding="utf-8", errors="replace")
    except Exception:
        return None
    return None


def resolve_synctex_location(
    p_dir: Path, page: int, x_bp: float, y_bp: float
) -> Optional[Dict]:
    """Maps a PDF point (1-indexed page, PDF bp from top-left) to project file & line via SyncTeX.
    shortcut: re-parses main.synctex.gz per double-click; cache by (mtime, size) if huge PDFs lag."""
    if not p_dir or page < 1:
        return None
    raw = _open_synctex_text(p_dir)
    if not raw:
        return None

    base = p_dir.resolve()
    inputs: Dict[str, str] = {}
    mag = 1000.0
    unit = 1.0
    x_off = 0.0
    y_off = 0.0
    in_page = False
    target_open = f"{{{page}"
    target_close = f"}}{page}"
    bp_factor = (72.0 / 72.27) / 65536.0

    # Lower score is better: (priority, area_or_dist)
    # priority 0: click inside leaf hbox/math/void-hbox; 1: near leaf record; 2: inside container vbox
    best: Optional[Tuple[int, float, str, int]] = None

    for line in raw.splitlines():
        if not in_page:
            if line.startswith("Input:"):
                parts = line.split(":", 2)
                if len(parts) == 3 and parts[2].strip():
                    tag = parts[1].strip()
                    raw_path = parts[2].strip().replace("\\", "/")
                    try:
                        cand = Path(raw_path)
                        if not cand.is_absolute():
                            cand = base / cand
                        resolved = cand.resolve()
                        rel = resolved.relative_to(base).as_posix()
                        if resolved.suffix.lower() in EDITABLE_EXTENSIONS and resolved.exists():
                            inputs[tag] = rel
                    except Exception:
                        continue
            elif line.startswith("Magnification:"):
                try:
                    mag = float(line.split(":", 1)[1].strip()) or 1000.0
                except Exception:
                    pass
            elif line.startswith("Unit:"):
                try:
                    unit = float(line.split(":", 1)[1].strip()) or 1.0
                except Exception:
                    pass
            elif line.startswith("X Offset:"):
                try:
                    x_off = float(line.split(":", 1)[1].strip())
                except Exception:
                    pass
            elif line.startswith("Y Offset:"):
                try:
                    y_off = float(line.split(":", 1)[1].strip())
                except Exception:
                    pass
            elif line == target_open:
                in_page = True
            continue

        if line == target_close:
            break
        m = _SYNCTEX_REC_RE.match(line)
        if not m:
            continue
        kind, tag, lno_s, xs, ys, ws, hs, ds = m.groups()
        rel_file = inputs.get(tag)
        if not rel_file:
            continue
        lno = int(lno_s)
        if lno <= 0:
            continue

        scale = unit * (mag / 1000.0) * bp_factor
        rx = (int(xs) + x_off) * scale
        ry = (int(ys) + y_off) * scale
        rw = int(ws) * scale if ws is not None else 0.0
        rh = int(hs) * scale if hs is not None else 0.0
        rd = int(ds) * scale if ds is not None else 0.0

        # Skip degenerate zero/negative container boxes at page margins for distance matching
        if kind in ("(", "h") and rw > 0 and (rh + rd) >= 0:
            top = ry - max(rh, 1.0) - 2.5
            bot = ry + max(rd, 2.0) + 2.5
            left = rx - 2.5
            right = rx + rw + 2.5
            if left <= x_bp <= right and top <= y_bp <= bot:
                area = max(rw, 1.0) * max(rh + rd, 1.0)
                cand = (0, area, rel_file, lno)
                if best is None or cand < best:
                    best = cand
                continue
            dx = max(left - x_bp, 0.0, x_bp - right)
            dy = max(top - y_bp, 0.0, y_bp - bot)
            dist = (dx * dx + dy * dy) ** 0.5
            if dist <= 36.0:
                cand = (1, dist, rel_file, lno)
                if best is None or cand < best:
                    best = cand
        elif kind in ("x", "k", "g", "$", "v"):
            dx = abs(rx - x_bp)
            dy = abs(ry - y_bp) * 2.0
            dist = (dx * dx + dy * dy) ** 0.5
            if dist <= 48.0:
                cand = (1, dist, rel_file, lno)
                if best is None or cand < best:
                    best = cand
        elif kind == "[" and rw > 0 and (rh + rd) > 0:
            top = ry - rh
            bot = ry + rd
            if rx <= x_bp <= (rx + rw) and top <= y_bp <= bot:
                area = rw * (rh + rd)
                cand = (2, area, rel_file, lno)
                if best is None or cand < best:
                    best = cand

    if best is None:
        return None
    return {"file": best[2], "line": best[3], "match_kind": ["box", "near", "vbox"][best[0]]}


def compute_file_sha256(path: Path) -> str:
    if not path or not path.exists() or not path.is_file():
        return ""
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def get_file_state(path: Path) -> Dict:
    if not path or not path.exists() or not path.is_file():
        return {"hash": "", "mtime": 0.0, "exists": False}
    try:
        st = path.stat()
        return {
            "hash": compute_file_sha256(path),
            "mtime": st.st_mtime,
            "size": st.st_size,
            "exists": True,
        }
    except Exception:
        return {"hash": "", "mtime": 0.0, "exists": False}


def is_valid_project_id(project_id: str) -> bool:
    if not project_id or project_id.startswith(".") or project_id in (".", ".."):
        return False
    if "/" in project_id or "\\" in project_id or "\x00" in project_id or ":" in project_id:
        return False
    if ".." in project_id:
        return False
    return True


def resolve_safe_project_file(p_dir: Path, filename: str) -> Optional[Path]:
    """Resolves a relative filename strictly inside p_dir and checks editable extension."""
    if not filename or "\x00" in filename:
        return None
    norm = filename.replace("\\", "/").lstrip("/")
    if not norm or norm.startswith(".."):
        return None
    try:
        base = p_dir.resolve()
        target = (base / norm).resolve()
        # Ensure target is strictly inside p_dir
        target.relative_to(base)
    except Exception:
        return None
    if target.suffix.lower() not in EDITABLE_EXTENSIONS:
        return None
    if any(part in IGNORED_DIR_NAMES for part in target.relative_to(base).parts):
        return None
    return target


IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".gif", ".webp", ".svg", ".bmp", ".tif", ".tiff"}
ASSET_EXTENSIONS = IMAGE_EXTENSIONS | {".pdf", ".eps"}
DATA_EXTENSIONS = {".csv", ".tsv", ".json", ".yaml", ".yml", ".dat", ".xml", ".toml"}
FONT_EXTENSIONS = {".ttf", ".otf", ".woff", ".woff2"}
ALLOWED_TREE_EXTENSIONS = EDITABLE_EXTENSIONS | ASSET_EXTENSIONS | DATA_EXTENSIONS | FONT_EXTENSIONS
DANGEROUS_UPLOAD_EXTENSIONS = {
    ".exe", ".dll", ".msi", ".bat", ".cmd", ".ps1", ".vbs", ".scr", ".com", ".html", ".htm", ".pyc", ".tmp"
}
MAX_UPLOAD_BYTES = 25 * 1024 * 1024


def is_allowed_tree_file(path: Path) -> bool:
    """Returns True if filename is safe to upload, store, and show in the project explorer."""
    name = path.name
    if not name or name.startswith(".") or name in ZIP_EXCLUDED_FILES:
        return False
    ext = path.suffix.lower()
    if ext in ZIP_EXCLUDED_EXTENSIONS or ext in DANGEROUS_UPLOAD_EXTENSIONS:
        return False
    return True


def resolve_safe_project_entry(
    p_dir: Path,
    rel_path: str,
    allow_dir: bool = True,
    require_allowed_ext: bool = False,
) -> Optional[Path]:
    """Resolves a relative file or folder path strictly inside p_dir (no traversal or ignored dirs)."""
    if rel_path is None or "\x00" in rel_path:
        return None
    raw = str(rel_path).replace("\\", "/").strip()
    if not raw or raw.startswith("/"):
        return None
    norm = raw.strip("/")
    if not norm:
        return None
    parts = [pt for pt in norm.split("/") if pt]
    if not parts:
        return None
    for pt in parts:
        if pt in (".", "..") or pt.startswith(".") or pt in IGNORED_DIR_NAMES or ":" in pt:
            return None
    if parts[-1] in ZIP_EXCLUDED_FILES:
        return None
    try:
        base = p_dir.resolve()
        target = (base / "/".join(parts)).resolve()
        rel = target.relative_to(base)
        if not rel.parts:
            return None
    except Exception:
        return None
    if target.exists() and target.is_dir() and not allow_dir:
        return None
    if require_allowed_ext and (not target.exists() or target.is_file()):
        if not is_allowed_tree_file(target):
            return None
    return target


def _classify_tree_file(path: Path) -> str:
    ext = path.suffix.lower()
    if ext == ".tex":
        return "tex"
    if ext == ".bib":
        return "bib"
    if ext in IMAGE_EXTENSIONS:
        return "image"
    if ext == ".pdf":
        return "pdf"
    if ext in DATA_EXTENSIONS:
        return "data"
    if ext in FONT_EXTENSIONS:
        return "font"
    if ext in EDITABLE_EXTENSIONS:
        return "text"
    return "asset"


def list_project_tree(p_dir: Path) -> List[Dict]:
    """Returns Overleaf-style nested file & folder tree for p_dir, excluding junk/build files."""
    if not p_dir or not p_dir.exists():
        return []
    base = p_dir.resolve()

    def build_dir(cur: Path) -> List[Dict]:
        dir_nodes: List[Dict] = []
        file_nodes: List[Dict] = []
        try:
            entries = sorted(cur.iterdir(), key=lambda e: e.name.lower())
        except Exception:
            return []

        for entry in entries:
            name = entry.name
            if name.startswith(".") or name in IGNORED_DIR_NAMES:
                continue
            rel = entry.relative_to(base).as_posix()
            if entry.is_dir():
                children = build_dir(entry)
                dir_nodes.append({
                    "name": name,
                    "path": rel,
                    "type": "dir",
                    "kind": "folder",
                    "size": 0,
                    "mtime": 0.0,
                    "children": children,
                })
            elif entry.is_file():
                # Hide compiled root main.pdf (shown in live preview), keep figures/*.pdf and other PDFs
                if cur == base and name.lower() == "main.pdf":
                    continue
                if not is_allowed_tree_file(entry):
                    continue
                ext = entry.suffix.lower()
                try:
                    st = entry.stat()
                    sz, mt = st.st_size, st.st_mtime
                except Exception:
                    sz, mt = 0, 0.0
                file_nodes.append({
                    "name": name,
                    "path": rel,
                    "type": "file",
                    "kind": _classify_tree_file(entry),
                    "size": sz,
                    "mtime": mt,
                    "editable": ext in EDITABLE_EXTENSIONS and sz <= MAX_EDITABLE_FILE_BYTES,
                })

        # Order folders first (figures, sections, then alpha), then pinned files (main.tex, references.bib)
        def dir_key(n: Dict):
            order = {"figures": 0, "sections": 1, "tables": 2}
            return (order.get(n["name"].lower(), 10), n["name"].lower())

        def file_key(n: Dict):
            if cur == base:
                if n["name"] == "main.tex":
                    return (0, "")
                if n["name"] == "references.bib":
                    return (1, "")
            return (10, n["name"].lower())

        dir_nodes.sort(key=dir_key)
        file_nodes.sort(key=file_key)
        return dir_nodes + file_nodes

    return build_dir(base)


def compute_tree_signature(tree: List[Dict]) -> str:
    """Fast deterministic SHA-256 signature of tree structure + file sizes/mtimes."""
    flat: List[str] = []

    def walk(nodes: List[Dict]):
        for n in nodes:
            flat.append(f"{n.get('type')}:{n.get('path')}:{n.get('size', 0)}:{int(n.get('mtime', 0) * 1000)}")
            if n.get("children"):
                walk(n["children"])

    walk(tree or [])
    return hashlib.sha256("|".join(flat).encode("utf-8")).hexdigest()[:16]


def list_project_text_files(p_dir: Path) -> List[str]:
    """Returns project editable text files in POSIX relative form, main.tex & references.bib first."""
    if not p_dir or not p_dir.exists():
        return ["main.tex", "references.bib"]
    files: List[str] = []
    base = p_dir.resolve()
    for root, dirs, fnames in os.walk(base):
        dirs[:] = [d for d in sorted(dirs) if d not in IGNORED_DIR_NAMES and not d.startswith(".")]
        for fname in sorted(fnames):
            if fname in ZIP_EXCLUDED_FILES:
                continue
            fp = Path(root) / fname
            if fp.suffix.lower() in EDITABLE_EXTENSIONS:
                try:
                    if fp.stat().st_size > MAX_EDITABLE_FILE_BYTES:
                        continue
                except Exception:
                    continue
                rel = fp.relative_to(base).as_posix()
                files.append(rel)

    ordered: List[str] = []
    for pinned in ("main.tex", "references.bib"):
        if pinned in files:
            ordered.append(pinned)
            files.remove(pinned)
    ordered.extend(files)
    if "main.tex" not in ordered:
        ordered.insert(0, "main.tex")
    if "references.bib" not in ordered:
        ordered.insert(1, "references.bib")
    return ordered


def get_downloads_folders() -> List[Path]:
    """Finds the user's real default Downloads folder dynamically without hardcoded paths."""
    folders: List[Path] = []
    if os.name == "nt":
        try:
            import winreg
            sub_key = r"SOFTWARE\Microsoft\Windows\CurrentVersion\Explorer\User Shell Folders"
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, sub_key) as key:
                val, _ = winreg.QueryValueEx(key, "{374DE290-123F-4565-9164-39C4925E467B}")
                p = Path(os.path.expandvars(val))
                if p.exists() and p not in folders:
                    folders.append(p)
        except Exception:
            pass
    dl = Path.home() / "Downloads"
    if dl.exists() and dl not in folders:
        folders.append(dl)
    if not folders:
        dl.mkdir(parents=True, exist_ok=True)
        folders.append(dl)
    return folders


def load_runtime_state() -> Dict:
    if RUNTIME_STATE_FILE.exists():
        try:
            with open(RUNTIME_STATE_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)
                if isinstance(data, dict):
                    return data
        except Exception:
            pass
    return {}


def save_runtime_state(updates: Dict) -> Dict:
    with _STATE_LOCK:
        state = load_runtime_state()
        state.update(updates)
        state["updated_at"] = time.time()
        for attempt in range(4):
            try:
                RUNTIME_STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
                tmp_file = RUNTIME_STATE_FILE.with_name(f".runtime_state_{os.getpid()}_{threading.get_ident()}.tmp")
                with open(tmp_file, "w", encoding="utf-8") as f:
                    json.dump(state, f, indent=2)
                os.replace(tmp_file, RUNTIME_STATE_FILE)
                break
            except Exception:
                time.sleep(0.05 * (attempt + 1))
        return state


def is_port_bindable(port: int) -> bool:
    """Checks whether 127.0.0.1:port can be bound (avoids WinError 10013 excluded ranges)."""
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        s.bind(("127.0.0.1", port))
        return True
    except OSError:
        return False
    finally:
        try:
            s.close()
        except Exception:
            pass


def find_free_port(exclude_ports: Optional[List[int]] = None) -> int:
    excluded = set(exclude_ports or [])
    for port in FIXED_API_PORTS:
        if port not in excluded and is_port_bindable(port):
            return port
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])
    finally:
        try:
            s.close()
        except Exception:
            pass


def is_server_healthy(port: int, timeout: float = 0.45) -> bool:
    if not port:
        return False
    try:
        req = urllib.request.Request(
            f"http://127.0.0.1:{port}/api/health",
            headers={"User-Agent": "LatexStudioHealthCheck"},
        )
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            if resp.status != 200:
                return False
            data = json.loads(resp.read().decode("utf-8", errors="ignore"))
            return data.get("status") == "ok" and "Tectonic" in str(data.get("engine", ""))
    except Exception:
        return False


def find_running_fixed_port() -> Optional[int]:
    """Finds a live LaTeX Studio instance listening on any predictable fixed port."""
    state = load_runtime_state()
    ordered: List[int] = []
    sp = state.get("standalone_port")
    if isinstance(sp, int) and sp in FIXED_API_PORTS:
        ordered.append(sp)
    for p in FIXED_API_PORTS:
        if p not in ordered:
            ordered.append(p)
    for p in ordered:
        if is_server_healthy(p, timeout=0.3):
            return p
    return None


def find_running_server_port(prefer_sidecar: bool = False) -> Optional[int]:
    state = load_runtime_state()
    ordered_ports: List[int] = []
    keys = ["sidecar_port", "standalone_port"] if prefer_sidecar else ["standalone_port", "sidecar_port"]
    for k in keys:
        p = state.get(k)
        if isinstance(p, int) and p not in ordered_ports:
            ordered_ports.append(p)
    for p in FIXED_API_PORTS:
        if p not in ordered_ports:
            ordered_ports.append(p)

    for p in ordered_ports:
        if is_server_healthy(p, timeout=0.35):
            return p
    return None


def get_preferred_api_url() -> str:
    """Returns predictable fixed API URL (survives Antigravity sidecar port changes)."""
    fixed = find_running_fixed_port()
    if fixed:
        return f"http://127.0.0.1:{fixed}"
    return f"http://127.0.0.1:{find_free_port()}"


def extract_conversation_id(path: Optional[Path]) -> Optional[str]:
    if not path:
        return None
    parts = [p for p in Path(path).resolve().parts]
    for i, part in enumerate(parts):
        if part.lower() == "brain" and i + 1 < len(parts):
            cand = parts[i + 1]
            if re.match(r"^[0-9a-f]{8}-[0-9a-f-]{27}$", cand, re.I):
                return cand
    return None


def register_conversation_project(
    conversation_id: str, project_id: str, workspace_dir: Optional[Path] = None
) -> None:
    if not conversation_id or not project_id:
        return
    state = load_runtime_state()
    conv_map = state.get("conversation_projects", {})
    if not isinstance(conv_map, dict):
        conv_map = {}
    conv_map[conversation_id] = {
        "project_id": project_id,
        "workspace": str(workspace_dir.resolve()) if workspace_dir else "",
        "updated_at": time.time(),
    }
    save_runtime_state({
        "conversation_projects": conv_map,
        "last_project_id": project_id,
        "last_conversation_id": conversation_id,
    })


def update_conversation_project_id(old_id: str, new_id: str) -> None:
    if not old_id or not new_id or old_id == new_id:
        return
    state = load_runtime_state()
    conv_map = state.get("conversation_projects", {})
    changed = False
    if isinstance(conv_map, dict):
        for cid, entry in conv_map.items():
            if isinstance(entry, dict) and str(entry.get("project_id", "")).lower() == old_id.lower():
                entry["project_id"] = new_id
                changed = True
    updates: Dict = {}
    if changed:
        updates["conversation_projects"] = conv_map
    if str(state.get("last_project_id", "")).lower() == old_id.lower():
        updates["last_project_id"] = new_id
    if updates:
        save_runtime_state(updates)


def get_conversation_project(conversation_id: Optional[str]) -> Optional[str]:
    if not conversation_id:
        return None
    state = load_runtime_state()
    conv_map = state.get("conversation_projects", {})
    entry = conv_map.get(conversation_id)
    if isinstance(entry, dict):
        return entry.get("project_id")
    return None


def is_internal_plugin_dir(path: Path) -> bool:
    try:
        resolved = path.resolve()
        plugin_res = PLUGIN_ROOT.resolve()
        if resolved == plugin_res:
            return True
        if plugin_res in resolved.parents:
            if resolved == DEFAULT_PROJECTS_ROOT.resolve() or DEFAULT_PROJECTS_ROOT.resolve() in resolved.parents:
                return False
            return True
    except Exception:
        pass
    return False


def register_workspace_dir(ws_dir: Optional[Path] = None) -> None:
    target = (ws_dir or Path.cwd()).resolve()
    if not target.exists() or is_internal_plugin_dir(target):
        return

    candidates: List[str] = []
    if (target / "projects").is_dir():
        candidates.append(str((target / "projects").resolve()))
    candidates.append(str(target))

    state = load_runtime_state()
    existing = state.get("workspace_roots", [])
    if not isinstance(existing, list):
        existing = []

    merged: List[str] = []
    seen_norm = set()
    for item in candidates + existing:
        try:
            p = Path(item)
            key = str(p.resolve()).lower() if os.name == "nt" else str(p.resolve())
            if p.exists() and not is_internal_plugin_dir(p) and key not in seen_norm:
                seen_norm.add(key)
                merged.append(str(p.resolve()))
        except Exception:
            continue

    save_runtime_state({"workspace_roots": merged[:25]})


def _is_project_dir(d: Path, root: Path) -> bool:
    if not d.is_dir() or d.name.startswith(".") or d.name in IGNORED_DIR_NAMES:
        return False
    if root.name == "projects":
        return True
    return (d / "main.tex").exists() or (d / "main.pdf").exists()


def get_search_roots(extra_dir: Optional[Path] = None) -> List[Path]:
    roots: List[Path] = []
    seen_keys = set()

    def add_root(p: Path):
        try:
            if not p.exists() or not p.is_dir():
                return
            rp = p.resolve()
            key = str(rp).lower() if os.name == "nt" else str(rp)
            if key not in seen_keys:
                seen_keys.add(key)
                roots.append(rp)
        except Exception:
            pass

    env_dir = os.environ.get("LATEX_STUDIO_PROJECTS_DIR")
    if env_dir:
        add_root(Path(env_dir))

    if extra_dir:
        add_root(extra_dir / "projects")
        add_root(extra_dir)

    cwd = Path.cwd()
    if not is_internal_plugin_dir(cwd):
        add_root(cwd / "projects")
        add_root(cwd)

    state = load_runtime_state()
    for item in state.get("workspace_roots", []):
        add_root(Path(item))

    if DEFAULT_PROJECTS_ROOT.exists():
        add_root(DEFAULT_PROJECTS_ROOT)
    return roots


def get_default_creation_root(extra_dir: Optional[Path] = None, create: bool = True) -> Path:
    # 1. Explicit workspace_dir passed by caller takes HIGHEST priority
    if extra_dir:
        extra_path = Path(extra_dir)
        if not is_internal_plugin_dir(extra_path):
            p = extra_path if extra_path.name == "projects" else (extra_path / "projects")
            if create:
                p.mkdir(parents=True, exist_ok=True)
            return p

    # 2. Explicit environment override
    env_dir = os.environ.get("LATEX_STUDIO_PROJECTS_DIR")
    if env_dir:
        p = Path(env_dir)
        if create:
            p.mkdir(parents=True, exist_ok=True)
        return p

    # 3. Current working directory (only if outside plugin dir)
    cwd = Path.cwd()
    if not is_internal_plugin_dir(cwd):
        p = cwd / "projects"
        if create:
            p.mkdir(parents=True, exist_ok=True)
        return p

    # 4. Most recently registered workspace root
    state = load_runtime_state()
    for item in state.get("workspace_roots", []):
        cand = Path(item)
        if cand.name == "projects" and cand.exists():
            return cand
        if cand.exists() and (cand / "projects").exists():
            return cand / "projects"

    if create:
        DEFAULT_PROJECTS_ROOT.mkdir(parents=True, exist_ok=True)
    return DEFAULT_PROJECTS_ROOT


def find_project_dir(project_id: str, extra_dir: Optional[Path] = None) -> Optional[Path]:
    if not is_valid_project_id(project_id):
        return None
    target_lower = project_id.lower()
    for root in get_search_roots(extra_dir=extra_dir):
        cand = root / project_id
        if _is_project_dir(cand, root):
            return cand
        if os.name == "nt":
            try:
                for item in root.iterdir():
                    if item.name.lower() == target_lower and _is_project_dir(item, root):
                        return item
            except Exception:
                continue
    return None


def list_all_project_dirs(extra_dir: Optional[Path] = None) -> List[Path]:
    found: List[Path] = []
    seen_ids = set()
    for root in get_search_roots(extra_dir=extra_dir):
        try:
            for item in root.iterdir():
                key = item.name.lower() if os.name == "nt" else item.name
                if _is_project_dir(item, root) and key not in seen_ids:
                    seen_ids.add(key)
                    found.append(item)
        except Exception:
            continue
    return found


def collect_projects_metadata(extra_dir: Optional[Path] = None) -> List[Dict]:
    """Collects metadata for all discovered projects without holding file locks."""
    try:
        import pypdfium2 as pdfium
    except Exception:
        pdfium = None

    projects: List[Dict] = []
    for p in list_all_project_dirs(extra_dir=extra_dir):
        tex_file = p / "main.tex"
        pdf_file = p / "main.pdf"
        meta_file = p / "metadata.json"

        title = p.name.replace("_", " ").title()
        if meta_file.exists():
            try:
                with open(meta_file, "r", encoding="utf-8") as mf:
                    mdata = json.load(mf)
                    if mdata.get("title"):
                        title = mdata["title"]
            except Exception:
                pass

        doc_class = "article"
        tex_preview = ""
        if tex_file.exists():
            try:
                with open(tex_file, "r", encoding="utf-8", errors="ignore") as f:
                    tex_content = f.read(1500)
                    tex_preview = tex_content[:200]
                    m = re.search(r"\\documentclass(?:\[[^\]]*\])?\{([^}]+)\}", tex_content)
                    if m:
                        doc_class = m.group(1).strip()
            except Exception:
                pass

        page_count = 0
        if pdf_file.exists():
            try:
                if pdfium is not None:
                    with open(pdf_file, "rb") as pf:
                        doc = pdfium.PdfDocument(pf.read())
                    page_count = len(doc)
                    doc.close()
                else:
                    page_count = 1
            except Exception:
                page_count = 1

        mtime = p.stat().st_mtime
        updated_str = datetime.datetime.fromtimestamp(mtime).strftime("%b %d, %Y %I:%M %p")
        ws_label = p.parent.parent.name if p.parent.name == "projects" else p.parent.name

        projects.append({
            "id": p.name,
            "name": title,
            "slug": p.name,
            "workspace": ws_label,
            "path": str(p),
            "has_pdf": pdf_file.exists(),
            "page_count": page_count,
            "doc_class": doc_class,
            "updated_at": mtime,
            "updated_at_str": updated_str,
            "preview": tex_preview,
        })

    projects.sort(key=lambda x: x["updated_at"], reverse=True)
    return projects


def ensure_standalone_server(extra_cwd: Optional[Path] = None) -> Dict:
    """Starts the predictable-port standalone server if no fixed-port server is active."""
    register_workspace_dir(extra_cwd or Path.cwd())

    existing_fixed = find_running_fixed_port()
    if existing_fixed:
        return {
            "status": "already_running",
            "port": existing_fixed,
            "url": f"http://127.0.0.1:{existing_fixed}",
        }

    port = find_free_port()
    server_script = SCRIPTS_DIR / "server.py"
    log_file = SCRIPTS_DIR / "server.log"

    env = os.environ.copy()
    env.pop("ANTIGRAVITY_SIDECAR_WEB_PORT", None)
    env["LATEX_STUDIO_PORT"] = str(port)
    env["LATEX_STUDIO_PROJECTS_DIR"] = str(get_default_creation_root(extra_dir=extra_cwd))

    creationflags = 0
    if sys.platform == "win32":
        creationflags = subprocess.CREATE_NO_WINDOW | subprocess.DETACHED_PROCESS

    log_fp = open(log_file, "a", encoding="utf-8")
    proc = subprocess.Popen(
        [sys.executable, str(server_script)],
        stdin=subprocess.DEVNULL,
        stdout=log_fp,
        stderr=log_fp,
        env=env,
        creationflags=creationflags,
    )

    for _ in range(40):
        time.sleep(0.15)
        if is_server_healthy(port, timeout=0.5):
            save_runtime_state({"standalone_port": port, "standalone_pid": proc.pid})
            return {
                "status": "started",
                "pid": proc.pid,
                "port": port,
                "url": f"http://127.0.0.1:{port}",
            }

    return {
        "status": "error",
        "port": port,
        "message": "Failed to start server. Check server.log",
    }
