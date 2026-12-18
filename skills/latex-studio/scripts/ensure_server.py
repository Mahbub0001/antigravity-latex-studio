import json
import sys
from pathlib import Path

SCRIPTS_DIR = Path(__file__).resolve().parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import runtime_utils


def start_server():
    result = runtime_utils.ensure_standalone_server(extra_cwd=Path.cwd())
    print(json.dumps(result))


if __name__ == "__main__":
    start_server()
