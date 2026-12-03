"""Launch the API against one explicitly selected application database."""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.agent.runtime_profile import PROFILES, configure_process, resolve_profile


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--profile", choices=tuple(PROFILES), required=True)
    parser.add_argument("--port", type=int, help="Override the profile's default port")
    args = parser.parse_args()
    profile, dsn = resolve_profile(args.profile)
    configure_process(profile, dsn)
    port = args.port or int(os.getenv(f"{profile.name.upper()}_API_PORT", profile.port))
    if not 1 <= port <= 65535:
        raise ValueError("port must be between 1 and 65535")
    import uvicorn

    print(f"Starting {profile.name} API on 127.0.0.1:{port}; database identity verified")
    uvicorn.run("src.agent.api:app", app_dir=str(ROOT), host="127.0.0.1", port=port,
                access_log=False, log_level="warning")


if __name__ == "__main__":
    main()
