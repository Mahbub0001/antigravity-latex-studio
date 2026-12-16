import os
import sys
import traceback
from pathlib import Path

PLUGIN_ROOT = Path(__file__).resolve().parents[2]
SCRIPTS_DIR = PLUGIN_ROOT / "skills" / "latex-studio" / "scripts"
sys.path.insert(0, str(SCRIPTS_DIR))


def main():
    log_path = SCRIPTS_DIR / "sidecar.log"
    try:
        import server
        server.main()
    except Exception:
        with open(log_path, "a", encoding="utf-8") as f:
            f.write("=== Sidecar Startup Error ===\n")
            traceback.print_exc(file=f)
        raise


if __name__ == "__main__":
    main()
