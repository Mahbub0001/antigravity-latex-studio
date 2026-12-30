import base64
import hashlib
import json
import os
import shutil
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import runtime_utils

DEFAULT_SUPABASE_URL = "https://vfbjagcjbtplpnvwzzav.supabase.co"
DEFAULT_SUPABASE_PUBLISHABLE_KEY = "sb_publishable_af12PJQI1fqqMl5FpWFA4w_mc8MTBFJ"
DEFAULT_COLLAB_API_BASE = f"{DEFAULT_SUPABASE_URL}/functions/v1/collab-api"

_PROJECT_LOCKS_GUARD = threading.Lock()
_PROJECT_LOCKS: Dict[str, threading.RLock] = {}


class CloudAPIError(RuntimeError):
    """Typed HTTP error preserving status code & parsed payload from collab-api."""

    def __init__(self, status_code: int, message: str, payload: Optional[Dict] = None):
        super().__init__(f"HTTP {status_code}: {message}")
        self.status_code = int(status_code)
        self.message = message
        self.payload = payload or {}


def get_project_lock(p_dir: Path) -> threading.RLock:
    key = str(Path(p_dir).resolve()).lower()
    with _PROJECT_LOCKS_GUARD:
        lock = _PROJECT_LOCKS.get(key)
        if lock is None:
            lock = threading.RLock()
            _PROJECT_LOCKS[key] = lock
        return lock


def _normalize_text_eol(text: str) -> str:
    return (text or "").replace("\r\n", "\n").replace("\r", "\n")


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def load_cloud_auth() -> Optional[Dict]:
    state = runtime_utils.load_runtime_state()
    auth = state.get("cloud_auth")
    if isinstance(auth, dict) and auth.get("access_token") and auth.get("username"):
        return auth
    return None


def save_cloud_auth(session: Dict, api_base: Optional[str] = None) -> Dict:
    auth = {
        "api_base": (api_base or DEFAULT_COLLAB_API_BASE).rstrip("/"),
        "access_token": session.get("access_token", ""),
        "refresh_token": session.get("refresh_token", ""),
        "expires_at": session.get("expires_at"),
        "user_id": (session.get("user") or {}).get("id", session.get("user_id", "")),
        "username": (session.get("user") or {}).get("username", session.get("username", "")),
    }
    runtime_utils.save_runtime_state({"cloud_auth": auth})
    return auth


def clear_cloud_auth() -> None:
    runtime_utils.save_runtime_state({"cloud_auth": None})


def read_project_metadata(p_dir: Path) -> Dict:
    meta_file = p_dir / "metadata.json"
    if meta_file.exists():
        try:
            data = json.loads(meta_file.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                return data
        except Exception:
            pass
    return {}


def write_project_metadata(p_dir: Path, meta: Dict) -> None:
    meta_file = p_dir / "metadata.json"
    meta["updated_at"] = time.time()
    p_dir.mkdir(parents=True, exist_ok=True)
    tmp_file = p_dir / f".metadata.{os.getpid()}.{uuid.uuid4().hex[:8]}.tmp"
    try:
        tmp_file.write_text(json.dumps(meta, indent=2), encoding="utf-8")
        os.replace(str(tmp_file), str(meta_file))
    except Exception:
        try:
            if tmp_file.exists():
                tmp_file.unlink()
        except Exception:
            pass
        raise


def get_project_cloud_info(p_dir: Path) -> Optional[Dict]:
    meta = read_project_metadata(p_dir)
    info = meta.get("cloud")
    if isinstance(info, dict) and info.get("project_id"):
        return info
    return None


def _compute_manifest_hash(hashes: Dict[str, str]) -> str:
    normalized = "\n".join(f"{k}:{v}" for k, v in sorted(hashes.items()) if k and v)
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()


def collect_local_syncable_files(p_dir: Path) -> Dict[str, Dict]:
    """Returns {rel_posix: {'kind': 'text'|'binary', 'sha256': str, 'path': Path}} for syncable files."""
    out: Dict[str, Dict] = {}
    if not p_dir or not p_dir.exists():
        return out
    base = p_dir.resolve()
    for root, dirs, fnames in os.walk(base):
        dirs[:] = [d for d in sorted(dirs) if d not in runtime_utils.IGNORED_DIR_NAMES and not d.startswith(".")]
        for fname in sorted(fnames):
            cur = Path(root) / fname
            if cur.parent == base and fname.lower() == "main.pdf":
                continue
            if not runtime_utils.is_allowed_tree_file(cur):
                continue
            if cur.suffix.lower() not in runtime_utils.SAFE_SYNC_EXTENSIONS:
                continue
            rel = cur.relative_to(base).as_posix()
            try:
                raw = cur.read_bytes()
            except Exception:
                continue
            if cur.suffix.lower() in runtime_utils.EDITABLE_EXTENSIONS and len(raw) <= runtime_utils.MAX_EDITABLE_FILE_BYTES:
                # Normalize CRLF/CR -> LF so Windows & cloud hashes always match
                text = _normalize_text_eol(raw.decode("utf-8", errors="ignore"))
                out[rel] = {"kind": "text", "sha256": _sha256_bytes(text.encode("utf-8")), "path": cur}
            elif len(raw) <= 15 * 1024 * 1024:
                out[rel] = {"kind": "binary", "sha256": _sha256_bytes(raw), "path": cur}
    return out


class CloudClient:
    def __init__(self, api_base: str = DEFAULT_COLLAB_API_BASE, access_token: str = "", refresh_token: str = ""):
        self.api_base = api_base.rstrip("/")
        self.access_token = access_token
        self.refresh_token = refresh_token

    @classmethod
    def from_saved_auth(cls) -> Optional["CloudClient"]:
        auth = load_cloud_auth()
        if not auth:
            return None
        return cls(
            api_base=auth.get("api_base") or DEFAULT_COLLAB_API_BASE,
            access_token=auth.get("access_token") or "",
            refresh_token=auth.get("refresh_token") or "",
        )

    def _request(self, method: str, path: str, body: Optional[Dict] = None, retry_refresh: bool = True) -> Dict:
        headers = {"Content-Type": "application/json"}
        if self.access_token:
            headers["Authorization"] = f"Bearer {self.access_token}"
        data = json.dumps(body).encode("utf-8") if body is not None else None
        req = urllib.request.Request(f"{self.api_base}{path}", data=data, headers=headers, method=method)
        try:
            with urllib.request.urlopen(req, timeout=25) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            if e.code == 401 and retry_refresh and self.refresh_token and path != "/auth/refresh":
                if self._try_refresh():
                    return self._request(method, path, body=body, retry_refresh=False)
            raw = e.read().decode("utf-8", errors="replace")
            err_obj: Dict = {}
            try:
                parsed = json.loads(raw)
                if isinstance(parsed, dict):
                    err_obj = parsed
                msg = err_obj.get("error") or err_obj.get("detail") or raw
            except Exception:
                msg = raw
            raise CloudAPIError(e.code, msg, payload=err_obj)

    def _try_refresh(self) -> bool:
        try:
            req = urllib.request.Request(
                f"{self.api_base}/auth/refresh",
                data=json.dumps({"refresh_token": self.refresh_token}).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=15) as resp:
                session = json.loads(resp.read().decode("utf-8"))
                self.access_token = session.get("access_token", "")
                self.refresh_token = session.get("refresh_token", self.refresh_token)
                save_cloud_auth(session, api_base=self.api_base)
                return bool(self.access_token)
        except Exception:
            return False

    def signup(self, username: str, password: str) -> Dict:
        return self._request("POST", "/auth/signup", {"username": username, "password": password}, retry_refresh=False)

    def login(self, username: str, password: str) -> Dict:
        return self._request("POST", "/auth/login", {"username": username, "password": password}, retry_refresh=False)

    def me(self) -> Dict:
        return self._request("GET", "/auth/me")

    def list_projects(self) -> Dict:
        return self._request("GET", "/projects")

    def create_project(self, title: str, slug: str, doc_class: str, files: List[Dict]) -> Dict:
        return self._request("POST", "/projects", {"title": title, "slug": slug, "doc_class": doc_class, "files": files})

    def get_manifest(self, project_id: str) -> Dict:
        return self._request("GET", f"/projects/{urllib.parse.quote(project_id)}/manifest")

    def get_project(self, project_id: str) -> Dict:
        return self._request("GET", f"/projects/{urllib.parse.quote(project_id)}")

    def push_snapshot(self, project_id: str, items: List[Dict], force: bool = False) -> Dict:
        return self._request("POST", f"/projects/{urllib.parse.quote(project_id)}/files/snapshot", {"files": items, "force": force})

    def upload_files(self, project_id: str, items: List[Dict]) -> Dict:
        return self._request("POST", f"/projects/{urllib.parse.quote(project_id)}/files/upload", {"files": items, "force": False})

    def delete_entry(self, project_id: str, path: str) -> Dict:
        return self._request("POST", f"/projects/{urllib.parse.quote(project_id)}/entries/delete", {"path": path})

    def download_asset_bytes(self, project_id: str, path: str) -> Optional[bytes]:
        res = self._request("GET", f"/projects/{urllib.parse.quote(project_id)}/assets?path={urllib.parse.quote(path)}&format=base64")
        # Explicit presence: missing key OR JSON null means "no such asset".
        if "data_base64" not in res or res.get("data_base64") is None:
            return None
        # Present-but-empty string is a legitimate zero-byte asset.
        return base64.b64decode(res.get("data_base64") or "")

    def cache_pdf(self, project_id: str, source_hash: str, pdf_b64: str, synctex_b64: str, page_count: int, compile_time: float) -> Dict:
        return self._request("POST", f"/projects/{urllib.parse.quote(project_id)}/cache-pdf", {
            "source_hash": source_hash,
            "pdf_base64": pdf_b64,
            "synctex_gz_b64": synctex_b64,
            "page_count": page_count,
            "compile_time": compile_time,
        })


def _move_to_local_trash(p_dir: Path, rel_path: str) -> None:
    src = p_dir / rel_path
    if not src.exists():
        return
    trash_dir = p_dir / ".trash"
    trash_dir.mkdir(exist_ok=True)
    safe_name = f"{int(time.time())}_{rel_path.replace('/', '_')}"
    shutil.move(str(src), str(trash_dir / safe_name))


def link_project_to_cloud(p_dir: Path, cloud_client: CloudClient, title: Optional[str] = None) -> Dict:
    # Idempotency: never create a duplicate cloud project for a folder that is
    # already linked. Re-read metadata so concurrent callers can't both create one.
    existing = get_project_cloud_info(p_dir)
    if existing and existing.get("project_id"):
        return {"success": True, "already_linked": True, "cloud": existing}
    meta = read_project_metadata(p_dir)
    proj_title = title or meta.get("title") or p_dir.name.replace("_", " ").title()
    local_files = collect_local_syncable_files(p_dir)
    payload_files: List[Dict] = []
    synced_hashes: Dict[str, str] = {}
    for rel, info in local_files.items():
        if info["kind"] == "text":
            text = _normalize_text_eol(info["path"].read_text(encoding="utf-8", errors="ignore"))
            payload_files.append({"path": rel, "kind": "text", "content_text": text})
            synced_hashes[rel] = info["sha256"]
        else:
            b64 = base64.b64encode(info["path"].read_bytes()).decode("utf-8")
            payload_files.append({"path": rel, "kind": "binary", "data_base64": b64})
            synced_hashes[rel] = info["sha256"]

    created = cloud_client.create_project(proj_title, p_dir.name, meta.get("doc_class", "article"), payload_files)
    proj = created.get("project") or {}
    # Re-read metadata.json right before writing so concurrent edits aren't clobbered
    fresh_meta = read_project_metadata(p_dir)
    fresh_meta["title"] = proj_title
    fresh_meta["cloud"] = {
        "project_id": proj.get("id"),
        "last_revision": proj.get("cloud_revision", 1),
        "synced_hashes": synced_hashes,
        "role": "owner",
    }
    write_project_metadata(p_dir, fresh_meta)
    return {"success": True, "cloud": fresh_meta["cloud"], "project": proj}


def clone_cloud_project(project_id: str, cloud_client: CloudClient, dest_root: Path) -> Dict:
    data = cloud_client.get_project(project_id)
    proj = data.get("project") or {}
    slug = runtime_utils.slugify_project_name(
        proj.get("slug") or proj.get("title") or "", fallback=f"cloud_{project_id[:8]}"
    )
    dest_root.mkdir(parents=True, exist_ok=True)
    p_dir = dest_root / slug
    idx = 1
    while p_dir.exists():
        p_dir = dest_root / f"{slug}_{idx}"
        idx += 1
    p_dir.mkdir(parents=True, exist_ok=True)
    (p_dir / "figures").mkdir(exist_ok=True)

    synced_hashes: Dict[str, str] = {}
    for f in data.get("files") or []:
        rel = f.get("path") or ""
        target = runtime_utils.resolve_safe_project_entry(p_dir, rel, allow_dir=False, require_allowed_ext=True)
        if not target:
            continue
        target.parent.mkdir(parents=True, exist_ok=True)
        if f.get("kind") == "text":
            text = _normalize_text_eol(f.get("content_text") or "")
            with open(target, "w", encoding="utf-8", newline="\n") as fh:
                fh.write(text)
            synced_hashes[rel] = f.get("sha256") or _sha256_bytes(text.encode("utf-8"))
        else:
            raw = cloud_client.download_asset_bytes(project_id, rel)
            if raw is not None:
                target.write_bytes(raw)
                synced_hashes[rel] = f.get("sha256") or _sha256_bytes(raw)

    if data.get("pdf_base64"):
        try:
            (p_dir / "main.pdf").write_bytes(base64.b64decode(data["pdf_base64"]))
        except Exception:
            pass

    meta = {
        "title": proj.get("title") or p_dir.name,
        "doc_class": proj.get("doc_class") or "article",
        "cloud": {
            "project_id": project_id,
            "last_revision": proj.get("cloud_revision", 1),
            "synced_hashes": synced_hashes,
            "role": data.get("role", "viewer"),
        },
    }
    write_project_metadata(p_dir, meta)
    return {"success": True, "id": p_dir.name, "path": str(p_dir), "cloud": meta["cloud"]}


def reconcile_local_with_cloud(
    p_dir: Path,
    cloud_client: CloudClient,
    resolution: Optional[str] = None,
) -> Dict:
    """Reconciles local project folder against cloud manifest safely.
    - One-sided cloud deletions move local files to <project>/.trash/ (never silent data loss).
    - Modify-vs-modify or delete-vs-modify returns status='conflict' unless resolution is given.
    """
    meta = read_project_metadata(p_dir)
    cloud_meta = meta.get("cloud") or {}
    project_id = cloud_meta.get("project_id")
    if not project_id:
        return {"status": "unlinked", "pulled": [], "pushed": [], "trashed": [], "deleted_cloud": [], "conflicts": []}

    synced: Dict[str, str] = dict(cloud_meta.get("synced_hashes") or {})
    local_map = collect_local_syncable_files(p_dir)
    manifest = cloud_client.get_manifest(project_id)
    cloud_map = {f["path"]: f for f in (manifest.get("files") or []) if f.get("path")}

    all_paths = sorted(set(synced.keys()) | set(local_map.keys()) | set(cloud_map.keys()))

    to_pull: List[str] = []
    to_push: List[str] = []
    to_trash_local: List[str] = []
    to_delete_cloud: List[str] = []
    conflicts: List[Dict] = []

    for rel in all_paths:
        base_h = synced.get(rel)
        loc = local_map.get(rel)
        cld = cloud_map.get(rel)
        loc_h = loc["sha256"] if loc else None
        cld_h = cld["sha256"] if cld else None

        if loc_h == cld_h:
            if loc_h is not None:
                synced[rel] = loc_h
            continue

        loc_changed = loc_h != base_h
        cld_changed = cld_h != base_h

        if cld and not loc:
            if base_h is None:
                to_pull.append(rel)
            elif cld_changed:
                if resolution == "keep_cloud":
                    to_pull.append(rel)
                elif resolution == "keep_local":
                    to_delete_cloud.append(rel)
                else:
                    conflicts.append({"path": rel, "kind": "delete_vs_modify", "local_hash": None, "cloud_hash": cld_h})
            else:
                to_delete_cloud.append(rel)
        elif loc and not cld:
            if base_h is None:
                to_push.append(rel)
            elif loc_changed:
                if resolution == "keep_local":
                    to_push.append(rel)
                elif resolution == "keep_cloud":
                    to_trash_local.append(rel)
                else:
                    conflicts.append({"path": rel, "kind": "delete_vs_modify", "local_hash": loc_h, "cloud_hash": None})
            else:
                to_trash_local.append(rel)
        elif loc and cld:
            if loc_changed and not cld_changed:
                to_push.append(rel)
            elif cld_changed and not loc_changed:
                to_pull.append(rel)
            else:
                if resolution == "keep_local":
                    to_push.append(rel)
                elif resolution == "keep_cloud":
                    to_pull.append(rel)
                else:
                    conflicts.append({"path": rel, "kind": "modify_vs_modify", "local_hash": loc_h, "cloud_hash": cld_h})
        else:
            # Joint deletion: file gone on both sides -> drop stale synced hash
            # so it is never treated as dirty or resurrected on the next sync.
            synced.pop(rel, None)

    if conflicts:
        return {
            "status": "conflict",
            "cloud_revision": manifest.get("cloud_revision", cloud_meta.get("last_revision", 1)),
            "pulled": [],
            "pushed": [],
            "trashed": [],
            "deleted_cloud": [],
            "conflicts": conflicts,
        }

    last_rev = manifest.get("cloud_revision", cloud_meta.get("last_revision", 1))
    role_val = manifest.get("role", cloud_meta.get("role", "owner"))
    pulled_done: List[str] = []
    pushed_done: List[str] = []
    trashed_done: List[str] = []
    deleted_cloud_done: List[str] = []

    def _persist_meta() -> None:
        fresh = read_project_metadata(p_dir)
        fresh["cloud"] = {
            "project_id": project_id,
            "last_revision": last_rev,
            "synced_hashes": synced,
            "role": role_val,
        }
        write_project_metadata(p_dir, fresh)

    try:
        # Execute pulls
        if to_pull:
            proj_data = cloud_client.get_project(project_id)
            by_path = {f["path"]: f for f in (proj_data.get("files") or []) if f.get("path")}
            for rel in to_pull:
                entry = by_path.get(rel)
                if not entry:
                    continue
                target = runtime_utils.resolve_safe_project_entry(p_dir, rel, allow_dir=False, require_allowed_ext=True)
                if not target:
                    continue
                target.parent.mkdir(parents=True, exist_ok=True)
                if entry.get("kind") == "text":
                    text = _normalize_text_eol(entry.get("content_text") or "")
                    runtime_utils.write_text_preserving_eol(target, text)
                    synced[rel] = entry.get("sha256") or _sha256_bytes(text.encode("utf-8"))
                    pulled_done.append(rel)
                else:
                    raw = cloud_client.download_asset_bytes(project_id, rel)
                    if raw is not None:
                        target.write_bytes(raw)
                        synced[rel] = entry.get("sha256") or _sha256_bytes(raw)
                        pulled_done.append(rel)

        # Execute safe local trash deletions
        for rel in to_trash_local:
            _move_to_local_trash(p_dir, rel)
            synced.pop(rel, None)
            trashed_done.append(rel)

        # Execute pushes (only record hashes confirmed by cloud response!)
        text_items: List[Dict] = []
        bin_items: List[Dict] = []
        for rel in to_push:
            info = local_map.get(rel)
            if not info:
                continue
            if info["kind"] == "text":
                text = _normalize_text_eol(info["path"].read_text(encoding="utf-8", errors="ignore"))
                it: Dict = {"path": rel, "content_text": text}
                base_h = synced.get(rel)
                if base_h and resolution != "keep_local":
                    it["expected_sha256"] = base_h
                text_items.append(it)
            else:
                b64 = base64.b64encode(info["path"].read_bytes()).decode("utf-8")
                it_bin: Dict = {"path": rel, "data_base64": b64}
                base_h = synced.get(rel)
                if base_h and resolution != "keep_local":
                    it_bin["expected_sha256"] = base_h
                bin_items.append(it_bin)

        if text_items:
            try:
                res = cloud_client.push_snapshot(project_id, text_items, force=(resolution == "keep_local"))
            except CloudAPIError as ce:
                if ce.status_code == 409:
                    cp = ce.payload.get("path") or ""
                    return {
                        "status": "conflict",
                        "cloud_revision": last_rev,
                        "pulled": pulled_done,
                        "pushed": pushed_done,
                        "trashed": trashed_done,
                        "deleted_cloud": deleted_cloud_done,
                        "conflicts": [{"path": cp, "kind": "modify_vs_modify", "local_hash": (local_map.get(cp) or {}).get("sha256"), "cloud_hash": ce.payload.get("disk_hash")}],
                    }
                raise
            last_rev = res.get("cloud_revision", last_rev)
            for row in (res.get("updated") or []):
                p = row.get("path")
                h = row.get("sha256")
                if p and h:
                    synced[p] = h
                    pushed_done.append(p)
        if bin_items:
            res = cloud_client.upload_files(project_id, bin_items)
            last_rev = res.get("cloud_revision", last_rev)
            saved_hashes = {row.get("path"): row.get("sha256") for row in (res.get("saved") or []) if row.get("path")}
            for info_rel, info in local_map.items():
                if info["kind"] != "binary":
                    continue
                if info_rel not in to_push:
                    continue
                if info_rel not in saved_hashes:
                    # File was skipped/not saved -> must remain dirty.
                    continue
                h = saved_hashes[info_rel] or info["sha256"]
                synced[info_rel] = h
                pushed_done.append(info_rel)

        # Execute cloud deletions (only when user explicitly removed file locally)
        for rel in to_delete_cloud:
            try:
                res = cloud_client.delete_entry(project_id, rel)
                last_rev = res.get("cloud_revision", last_rev)
            except CloudAPIError as ce:
                if ce.status_code != 404:
                    raise
            synced.pop(rel, None)
            deleted_cloud_done.append(rel)
    finally:
        _persist_meta()

    return {
        "status": "synced",
        "cloud_revision": last_rev,
        "pulled": pulled_done,
        "pushed": pushed_done,
        "trashed": trashed_done,
        "deleted_cloud": deleted_cloud_done,
        "conflicts": [],
    }


def sync_before_compile(p_dir: Path, cloud_client: Optional[CloudClient] = None) -> Dict:
    """Best-effort pre-compile sync guard for MCP & CLI. Offline/expired auth skips cleanly."""
    if not get_project_cloud_info(p_dir):
        return {"ok": True, "skipped": True, "reason": "local_only"}
    client = cloud_client or CloudClient.from_saved_auth()
    if not client:
        return {"ok": True, "skipped": True, "reason": "not_signed_in"}
    try:
        res = reconcile_local_with_cloud(p_dir, client)
        if res.get("status") == "conflict":
            return {"ok": False, "conflict": True, "conflicts": res["conflicts"]}
        return {"ok": True, "skipped": False, **res}
    except Exception as e:
        return {"ok": True, "skipped": True, "reason": str(e)}


def push_compiled_pdf_cache(
    p_dir: Path,
    cloud_client: Optional[CloudClient] = None,
    compile_time: float = 0.0,
    page_count: int = 0,
    source_hash: Optional[str] = None,
) -> bool:
    info = get_project_cloud_info(p_dir)
    if not info:
        return False
    client = cloud_client or CloudClient.from_saved_auth()
    if not client:
        return False
    pdf_path = p_dir / "main.pdf"
    if not pdf_path.exists():
        return False
    try:
        pdf_bytes = pdf_path.read_bytes()
        if page_count <= 0:
            try:
                import pypdfium2 as pdfium
                doc = pdfium.PdfDocument(pdf_bytes)
                page_count = len(doc)
                doc.close()
            except Exception:
                page_count = 1
        if not source_hash:
            local_files = collect_local_syncable_files(p_dir)
            source_hash = _compute_manifest_hash({k: v["sha256"] for k, v in local_files.items()})
        pdf_b64 = base64.b64encode(pdf_bytes).decode("utf-8")
        sync_path = p_dir / "main.synctex.gz"
        sync_b64 = base64.b64encode(sync_path.read_bytes()).decode("utf-8") if sync_path.exists() else ""
        client.cache_pdf(info["project_id"], source_hash, pdf_b64, sync_b64, page_count, compile_time)
        return True
    except Exception:
        return False
