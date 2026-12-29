import argparse
import sys
from pathlib import Path

SCRIPTS_DIR = Path(__file__).resolve().parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import runtime_utils
import cloud_sync

TECTONIC_BIN = runtime_utils.find_tectonic_bin()


def compile_project(project_name: str, workspace_dir: Path = None):
    if workspace_dir:
        runtime_utils.register_workspace_dir(workspace_dir)
    else:
        runtime_utils.register_workspace_dir(Path.cwd())

    p_dir = runtime_utils.find_project_dir(project_name, extra_dir=workspace_dir)
    if not p_dir or not p_dir.exists():
        print(f"Error: Project '{project_name}' not found in any search root.")
        sys.exit(1)

    tex_file = p_dir / "main.tex"
    if not tex_file.exists():
        print(f"Error: main.tex not found in {p_dir}")
        sys.exit(1)

    sync_res = cloud_sync.sync_before_compile(p_dir)
    if sync_res.get("conflict"):
        names = ", ".join(c.get("path", "") for c in sync_res.get("conflicts", []))
        print(f"Warning: Cloud sync conflict on {names}. Resolve in LaTeX Studio before pushing.")
    elif sync_res.get("skipped") and sync_res.get("reason") not in ("local_only", "not_signed_in"):
        print(f"Note: Local compile continuing; cloud sync skipped ({sync_res.get('reason')}).")

    print(f"Compiling {tex_file} using {runtime_utils.get_tectonic_version(TECTONIC_BIN)}...")
    proc, dt = runtime_utils.compile_tex_with_tectonic(
        TECTONIC_BIN, tex_file, p_dir, prefer_cached=True, synctex=True
    )

    pdf_file = p_dir / "main.pdf"
    if proc.returncode == 0 and pdf_file.exists():
        print(f"Compilation successful in {dt}s!")
        print(f"Output: {pdf_file} ({pdf_file.stat().st_size} bytes)")
        if not sync_res.get("conflict"):
            local_files = cloud_sync.collect_local_syncable_files(p_dir)
            src_hash = cloud_sync._compute_manifest_hash({k: v["sha256"] for k, v in local_files.items()})
            cloud_sync.push_compiled_pdf_cache(p_dir, compile_time=dt, page_count=0, source_hash=src_hash)
    else:
        print(f"Compilation failed in {dt}s:")
        print(proc.stderr or proc.stdout)
        sys.exit(proc.returncode or 1)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Compile a LaTeX project with Tectonic XeTeX")
    parser.add_argument("--project", "-p", required=True, help="Project name or slug")
    parser.add_argument("--workspace", "-w", default=None, help="Optional workspace directory")
    args = parser.parse_args()
    ws = Path(args.workspace) if args.workspace else None
    compile_project(args.project, workspace_dir=ws)
