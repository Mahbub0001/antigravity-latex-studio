import argparse
import subprocess
import sys
import time
from pathlib import Path

SCRIPTS_DIR = Path(__file__).resolve().parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import runtime_utils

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

    print(f"Compiling {tex_file} using Tectonic XeTeX...")
    t0 = time.time()
    cmd = [TECTONIC_BIN, str(tex_file), "--outdir", str(p_dir)]
    proc = subprocess.run(cmd, capture_output=True, text=True)
    dt = round(time.time() - t0, 2)

    pdf_file = p_dir / "main.pdf"
    if proc.returncode == 0 and pdf_file.exists():
        print(f"Compilation successful in {dt}s!")
        print(f"Output: {pdf_file} ({pdf_file.stat().st_size} bytes)")
    else:
        print(f"Compilation failed in {dt}s:")
        print(proc.stderr or proc.stdout)
        sys.exit(proc.returncode)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Compile a LaTeX project with Tectonic XeTeX")
    parser.add_argument("--project", "-p", required=True, help="Project name or slug")
    parser.add_argument("--workspace", "-w", default=None, help="Optional workspace directory")
    args = parser.parse_args()
    ws = Path(args.workspace) if args.workspace else None
    compile_project(args.project, workspace_dir=ws)
