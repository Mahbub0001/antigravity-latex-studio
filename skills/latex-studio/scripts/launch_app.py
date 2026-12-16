import os
import subprocess
import sys
import time
from pathlib import Path

SCRIPTS_DIR = Path(__file__).resolve().parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import runtime_utils

SERVER_SCRIPT = SCRIPTS_DIR / "server.py"


def ensure_server() -> int:
    runtime_utils.register_workspace_dir(Path.cwd())
    existing = runtime_utils.find_running_server_port()
    if existing:
        return existing

    port = runtime_utils.find_free_port()
    env = os.environ.copy()
    env["LATEX_STUDIO_PORT"] = str(port)
    env["LATEX_STUDIO_PROJECTS_DIR"] = str(runtime_utils.get_default_creation_root())

    creationflags = 0
    if sys.platform == "win32":
        creationflags = subprocess.CREATE_NO_WINDOW | subprocess.DETACHED_PROCESS

    log_file = SCRIPTS_DIR / "server.log"
    log_fp = open(log_file, "a", encoding="utf-8")
    proc = subprocess.Popen(
        [sys.executable, str(SERVER_SCRIPT)],
        stdin=subprocess.DEVNULL,
        stdout=log_fp,
        stderr=log_fp,
        env=env,
        creationflags=creationflags,
    )

    for _ in range(40):
        time.sleep(0.15)
        if runtime_utils.is_server_healthy(port, timeout=0.5):
            runtime_utils.save_runtime_state({"standalone_port": port, "standalone_pid": proc.pid})
            return port
    return port


def launch_browser(port: int):
    url = f"http://127.0.0.1:{port}"
    edge_path = Path(r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe")

    if edge_path.exists():
        subprocess.Popen([str(edge_path), f"--app={url}"])
    else:
        import webbrowser
        webbrowser.open(url)


if __name__ == "__main__":
    active_port = ensure_server()
    launch_browser(active_port)
