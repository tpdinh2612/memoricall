"""Stage B regression using the existing UUID-owned DB runner; no validation QA."""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.rag_r3_verify import verify  # noqa: E402

if __name__ == "__main__":
    raise SystemExit(
        verify(
            "r4",
            (
                "tests/test_contracts.py",
                "tests/test_scenario_handoff.py",
                "tests/test_pm003_contracts.py",
                "tests/test_identity.py",
            ),
        )
    )
