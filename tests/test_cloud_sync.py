import hashlib
import json
import sys
from pathlib import Path

import pytest

SCRIPTS_DIR = Path(__file__).resolve().parents[1] / "skills" / "latex-studio" / "scripts"
sys.path.insert(0, str(SCRIPTS_DIR))


def _sha(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


class FakeCloudClient:
    def __init__(self, project_id="cloud-1", files=None, revision=1):
        self.project_id = project_id
        self.files = dict(files or {})  # path -> {"kind": "text", "content_text": str}
        self.revision = revision
        self.deleted = []
        self.pushed = []
        self.last_push_items = []
        self.raise_on_manifest = None
        self.raise_on_push = None
        self.raise_on_delete = None
        self.skip_upload = False
        self.asset_bytes = {}

    def get_manifest(self, project_id):
        if self.raise_on_manifest:
            raise self.raise_on_manifest
        entries = []
        for p, info in sorted(self.files.items()):
            h = _sha(info["content_text"])
            entries.append({"path": p, "kind": info["kind"], "sha256": h})
        return {"id": project_id, "cloud_revision": self.revision, "files": entries, "role": "owner"}

    def get_project(self, project_id):
        files_out = []
        for p, info in sorted(self.files.items()):
            files_out.append({
                "path": p,
                "kind": info["kind"],
                "content_text": info["content_text"],
                "sha256": _sha(info["content_text"]),
            })
        return {"project": {"id": project_id, "cloud_revision": self.revision}, "files": files_out, "role": "owner"}

    def push_snapshot(self, project_id, items, force=False):
        self.last_push_items = list(items)
        if self.raise_on_push:
            raise self.raise_on_push
        self.revision += 1
        updated = []
        for it in items:
            self.files[it["path"]] = {"kind": "text", "content_text": it["content_text"]}
            self.pushed.append(it["path"])
            updated.append({"path": it["path"], "sha256": _sha(it["content_text"])})
        return {"success": True, "cloud_revision": self.revision, "updated": updated}

    def upload_files(self, project_id, items):
        self.revision += 1
        saved = []
        for it in items:
            if self.skip_upload:
                continue
            self.files[it["path"]] = {"kind": "binary", "content_text": it["data_base64"]}
            saved.append({"path": it["path"], "kind": "binary", "sha256": _sha(it["data_base64"])})
        return {"success": True, "cloud_revision": self.revision, "saved": saved}

    def delete_entry(self, project_id, path):
        if self.raise_on_delete:
            raise self.raise_on_delete
        self.revision += 1
        self.files.pop(path, None)
        self.deleted.append(path)
        return {"success": True, "cloud_revision": self.revision}

    def download_asset_bytes(self, project_id, path):
        return self.asset_bytes.get(path, b"")


def _seed_linked_project(tmp_path: Path, initial_files: dict, cloud_id="cloud-1"):
    p_dir = tmp_path / "paper"
    p_dir.mkdir()
    synced = {}
    for rel, content in initial_files.items():
        fp = p_dir / rel
        fp.parent.mkdir(parents=True, exist_ok=True)
        fp.write_text(content, encoding="utf-8")
        synced[rel] = _sha(content)
    (p_dir / "metadata.json").write_text(
        json.dumps({
            "title": "Paper",
            "cloud": {
                "project_id": cloud_id,
                "last_revision": 1,
                "synced_hashes": synced,
            },
        }),
        encoding="utf-8",
    )
    return p_dir


def test_cloud_modified_pulls_to_local(tmp_path):
    import cloud_sync

    p_dir = _seed_linked_project(tmp_path, {"main.tex": "v1"})
    client = FakeCloudClient(files={"main.tex": {"kind": "text", "content_text": "v2-cloud"}}, revision=2)

    res = cloud_sync.reconcile_local_with_cloud(p_dir, client)
    assert res["status"] == "synced"
    assert "main.tex" in res["pulled"]
    assert (p_dir / "main.tex").read_text(encoding="utf-8") == "v2-cloud"
    meta = json.loads((p_dir / "metadata.json").read_text(encoding="utf-8"))
    assert meta["cloud"]["synced_hashes"]["main.tex"] == _sha("v2-cloud")


def test_local_modified_pushes_to_cloud(tmp_path):
    import cloud_sync

    p_dir = _seed_linked_project(tmp_path, {"main.tex": "v1"})
    (p_dir / "main.tex").write_text("v2-local", encoding="utf-8")
    client = FakeCloudClient(files={"main.tex": {"kind": "text", "content_text": "v1"}}, revision=1)

    res = cloud_sync.reconcile_local_with_cloud(p_dir, client)
    assert res["status"] == "synced"
    assert "main.tex" in res["pushed"]
    assert client.files["main.tex"]["content_text"] == "v2-local"


def test_both_modified_reports_conflict_without_overwrite(tmp_path):
    import cloud_sync

    p_dir = _seed_linked_project(tmp_path, {"main.tex": "v1"})
    (p_dir / "main.tex").write_text("local-edit", encoding="utf-8")
    client = FakeCloudClient(files={"main.tex": {"kind": "text", "content_text": "cloud-edit"}}, revision=2)

    res = cloud_sync.reconcile_local_with_cloud(p_dir, client)
    assert res["status"] == "conflict"
    assert res["conflicts"][0]["path"] == "main.tex"
    assert res["conflicts"][0]["kind"] == "modify_vs_modify"
    # Neither side silently overwritten
    assert (p_dir / "main.tex").read_text(encoding="utf-8") == "local-edit"
    assert client.files["main.tex"]["content_text"] == "cloud-edit"


def test_cloud_deletion_moves_local_file_to_trash(tmp_path):
    import cloud_sync

    p_dir = _seed_linked_project(tmp_path, {"main.tex": "v1", "old.tex": "drop-me"})
    client = FakeCloudClient(files={"main.tex": {"kind": "text", "content_text": "v1"}}, revision=2)

    res = cloud_sync.reconcile_local_with_cloud(p_dir, client)
    assert res["status"] == "synced"
    assert not (p_dir / "old.tex").exists()
    trashed = list((p_dir / ".trash").glob("*old.tex"))
    assert len(trashed) == 1
    assert trashed[0].read_text(encoding="utf-8") == "drop-me"


def test_delete_vs_modify_reports_conflict_and_preserves_local(tmp_path):
    import cloud_sync

    p_dir = _seed_linked_project(tmp_path, {"main.tex": "v1", "notes.tex": "v1"})
    (p_dir / "notes.tex").write_text("edited-locally", encoding="utf-8")
    client = FakeCloudClient(files={"main.tex": {"kind": "text", "content_text": "v1"}}, revision=2)

    res = cloud_sync.reconcile_local_with_cloud(p_dir, client)
    assert res["status"] == "conflict"
    assert res["conflicts"][0]["path"] == "notes.tex"
    assert res["conflicts"][0]["kind"] == "delete_vs_modify"
    assert (p_dir / "notes.tex").read_text(encoding="utf-8") == "edited-locally"


def test_offline_or_expired_auth_skips_sync_gracefully(tmp_path):
    import cloud_sync

    p_dir = _seed_linked_project(tmp_path, {"main.tex": "v1"})
    client = FakeCloudClient(files={"main.tex": {"kind": "text", "content_text": "v1"}})
    client.raise_on_manifest = RuntimeError("401 expired token")

    res = cloud_sync.sync_before_compile(p_dir, cloud_client=client)
    assert res["ok"] is True
    assert res["skipped"] is True
    assert "401" in res["reason"]


def test_crlf_lf_hashes_match_and_unsupported_exts_excluded(tmp_path):
    import cloud_sync

    p_dir = tmp_path / "eol_test"
    p_dir.mkdir()
    (p_dir / "main.tex").write_bytes(b"line1\r\nline2\r\n")
    (p_dir / "script.py").write_text("print(1)", encoding="utf-8")
    (p_dir / "archive.zip").write_bytes(b"PK\x03\x04")

    files = cloud_sync.collect_local_syncable_files(p_dir)
    assert "main.tex" in files
    assert files["main.tex"]["sha256"] == _sha("line1\nline2\n")
    assert "script.py" not in files
    assert "archive.zip" not in files


def test_symmetric_local_delete_vs_cloud_modify_conflict(tmp_path):
    import cloud_sync

    p_dir = _seed_linked_project(tmp_path, {"main.tex": "v1", "notes.tex": "v1"})
    (p_dir / "notes.tex").unlink()
    client = FakeCloudClient(
        files={"main.tex": {"kind": "text", "content_text": "v1"}, "notes.tex": {"kind": "text", "content_text": "cloud-edit"}},
        revision=2,
    )
    res = cloud_sync.reconcile_local_with_cloud(p_dir, client)
    assert res["status"] == "conflict"
    assert res["conflicts"][0]["path"] == "notes.tex"
    assert res["conflicts"][0]["kind"] == "delete_vs_modify"
    assert not client.deleted


def test_expected_sha256_sent_and_409_maps_to_conflict(tmp_path):
    import cloud_sync

    p_dir = _seed_linked_project(tmp_path, {"main.tex": "v1"})
    (p_dir / "main.tex").write_text("local-v2", encoding="utf-8")
    client = FakeCloudClient(files={"main.tex": {"kind": "text", "content_text": "v1"}}, revision=1)
    client.raise_on_push = cloud_sync.CloudAPIError(409, "conflict", {"path": "main.tex", "disk_hash": _sha("cloud-v2")})

    res = cloud_sync.reconcile_local_with_cloud(p_dir, client)
    assert client.last_push_items[0]["expected_sha256"] == _sha("v1")
    assert res["status"] == "conflict"
    assert res["conflicts"][0]["path"] == "main.tex"


def test_skipped_binary_upload_not_recorded_in_synced_hashes(tmp_path):
    import cloud_sync

    p_dir = _seed_linked_project(tmp_path, {"main.tex": "v1"})
    (p_dir / "figures").mkdir()
    (p_dir / "figures" / "fig.png").write_bytes(b"\x89PNG")
    client = FakeCloudClient(files={"main.tex": {"kind": "text", "content_text": "v1"}}, revision=1)
    client.skip_upload = True

    res = cloud_sync.reconcile_local_with_cloud(p_dir, client)
    meta = json.loads((p_dir / "metadata.json").read_text(encoding="utf-8"))
    assert "figures/fig.png" not in meta["cloud"]["synced_hashes"]
    assert "figures/fig.png" not in res["pushed"]


def test_delete_entry_404_treated_as_already_deleted(tmp_path):
    import cloud_sync

    p_dir = _seed_linked_project(tmp_path, {"main.tex": "v1", "gone.tex": "v1"})
    (p_dir / "gone.tex").unlink()
    client = FakeCloudClient(files={"main.tex": {"kind": "text", "content_text": "v1"}, "gone.tex": {"kind": "text", "content_text": "v1"}}, revision=1)
    client.raise_on_delete = cloud_sync.CloudAPIError(404, "not found")

    res = cloud_sync.reconcile_local_with_cloud(p_dir, client)
    assert res["status"] == "synced"
    meta = json.loads((p_dir / "metadata.json").read_text(encoding="utf-8"))
    assert "gone.tex" not in meta["cloud"]["synced_hashes"]


def test_zero_byte_binary_pull_and_partial_failure_metadata_persisted(tmp_path):
    import cloud_sync

    p_dir = _seed_linked_project(tmp_path, {"main.tex": "v1"})
    client = FakeCloudClient(files={"main.tex": {"kind": "text", "content_text": "v1"}, "figures/empty.png": {"kind": "binary", "content_text": ""}}, revision=2)
    client.asset_bytes["figures/empty.png"] = b""
    (p_dir / "main.tex").write_text("local-edit", encoding="utf-8")
    client.raise_on_push = cloud_sync.CloudAPIError(500, "boom")

    with pytest.raises(cloud_sync.CloudAPIError):
        cloud_sync.reconcile_local_with_cloud(p_dir, client)
    # Zero-byte binary was pulled AND metadata persisted despite push failure
    assert (p_dir / "figures" / "empty.png").exists()
    meta = json.loads((p_dir / "metadata.json").read_text(encoding="utf-8"))
    assert "figures/empty.png" in meta["cloud"]["synced_hashes"]


def test_unicode_bengali_slugify():
    import runtime_utils

    slug = runtime_utils.slugify_project_name("বাংলা পেপার ২০২৬!")
    assert "বাংলা" in slug
    assert "পেপার" in slug
    assert "!" not in slug
