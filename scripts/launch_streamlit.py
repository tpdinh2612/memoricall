"""Launch the demo UI pointed at the LIVE API."""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
from pathlib import Path

from dotenv import dotenv_values

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--profile", choices=("live",), default="live")
    parser.add_argument("--port", type=int, default=8501)
    args = parser.parse_args()
    values = dotenv_values(ROOT / ".env")
    for key, value in values.items():
        if value is not None:
            os.environ.setdefault(key, value)
    api_port = int(os.getenv("LIVE_API_PORT", "8004"))
    os.environ["AGENT_API_BASE_URL"] = f"http://127.0.0.1:{api_port}"
    os.environ["AGENT_ENVIRONMENT"] = "LIVE"
    os.environ["APP_PROFILE"] = args.profile
    os.environ["APP_MEMORY_CONFIG"] = "full"
    raise SystemExit(subprocess.call([
        sys.executable, "-m", "streamlit", "run", str(ROOT / "scripts/streamlit_app.py"),
        "--server.port", str(args.port),
    ], cwd=ROOT, env=os.environ.copy()))


if __name__ == "__main__":
    main()
