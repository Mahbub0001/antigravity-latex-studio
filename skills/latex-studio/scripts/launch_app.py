import subprocess
import sys
from pathlib import Path

SCRIPTS_DIR = Path(__file__).resolve().parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import runtime_utils


def launch_browser(port: int):
    url = f"http://127.0.0.1:{port}"
    edge_path = Path(r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe")

    if edge_path.exists():
        subprocess.Popen([str(edge_path), f"--app={url}"])
    else:
        import webbrowser
        webbrowser.open(url)


if __name__ == "__main__":
    res = runtime_utils.ensure_standalone_server(extra_cwd=Path.cwd())
    launch_browser(res.get("port", 17357))
