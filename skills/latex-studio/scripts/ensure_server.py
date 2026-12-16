import json
import os
import subprocess
import sys
from pathlib import Path
import time

SCRIPTS_DIR = Path(__file__).resolve().parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import runtime_utils

SERVER_SCRIPT = SCRIPTS_DIR / "server.py"
LOG_FILE = SCRIPTS_DIR / "server.log"


def start_server():
    runtime_utils.register_workspace_dir(Path.cwd())

    existing_port = runtime_utils.find_running_server_port()
    if existing_port:
        print(json.dumps({
            "status": "already_running",
            "port": existing_port,
            "url": f"http://127.0.0.1:{existing_port}",
        }))
        return

    port = runtime_utils.find_free_port()
    env = os.environ.copy()
    env["LATEX_STUDIO_PORT"] = str(port)
    env["LATEX_STUDIO_PROJECTS_DIR"] = str(runtime_utils.get_default_creation_root())

    creationflags = 0
    if sys.platform == "win32":
        creationflags = subprocess.CREATE_NO_WINDOW | subprocess.DETACHED_PROCESS

    log_fp = open(LOG_FILE, "a", encoding="utf-8")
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
            print(json.dumps({
                "status": "started",
                "pid": proc.pid,
                "port": port,
                "url": f"http://127.0.0.1:{port}",
            }))
            return

    print(json.dumps({
        "status": "error",
        "port": port,
        "message": "Failed to start server. Check server.log",
    }))


if __name__ == "__main__":
    start_server()
