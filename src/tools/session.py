"""Owned persistent reference-mock process; hard deadline, no shared user state."""

import hashlib
import json
import multiprocessing as mp
import threading
from datetime import date
from pathlib import Path
from time import monotonic
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[2]


def source_fingerprint():
    paths = [
        ROOT / "eval/mock_tools.py",
        ROOT / "src/contracts/btc.py",
        ROOT / "src/tools/session.py",
        ROOT / "src/tools/adapters.py",
        ROOT / "src/tools/registry.py",
        ROOT / "src/tools/schemas.py",
        ROOT / "src/agent/knowledge.py",
        ROOT / "src/rag/commerce.py",
        ROOT / "src/rag/promotions.py",
        ROOT / "src/rag/subjects.py",
        ROOT / "config/rag_metadata.json",
        *sorted((ROOT / "catalog").glob("*.json")),
    ]
    return hashlib.sha256(
        json.dumps(
            {str(p.relative_to(ROOT)): hashlib.sha256(p.read_bytes()).hexdigest() for p in paths},
            sort_keys=True,
        ).encode()
    ).hexdigest()


def _reference_worker(pipe):
    from src.contracts.btc import BTCMockTools

    fingerprint = source_fingerprint()
    backend = BTCMockTools()  # Reuse BTC wrapper and formulas, isolated state per instance.
    if source_fingerprint() != fingerprint:
        pipe.close()
        return
    try:
        while True:
            item = pipe.recv()
            if item is None:
                return
            name, args, day, expected = item
            try:
                if expected != fingerprint or source_fingerprint() != fingerprint:
                    pipe.send({"error": "tool_source_changed", "tool": name})
                    continue
                result = backend.execute(name, args, call_date=date.fromisoformat(day))
                if source_fingerprint() != fingerprint:
                    result = {"error": "tool_source_changed", "tool": name}
                pipe.send(result)
            except Exception:
                pipe.send({"error": "backend_error", "tool": name})
    except (EOFError, BrokenPipeError):
        pass
    finally:
        pipe.close()


class ReferenceSession:
    """Timeout kills the owned worker and makes this session unavailable, no replay."""

    def __init__(self, *, call_date: date, timeout_seconds=5.0, worker=_reference_worker):
        self.call_date, self.timeout_seconds = call_date, timeout_seconds
        self.session_id = uuid4().hex
        self.fingerprint = source_fingerprint()
        self._worker, self._process, self._pipe = worker, None, None
        self._lock, self._failed = threading.Lock(), False

    def invoke(self, name, **args):
        started = monotonic()
        if not self._lock.acquire(timeout=self.timeout_seconds):
            return {"error": "tool_busy_timeout", "tool": name}
        try:
            if self._failed:
                return {"error": "backend_session_unavailable", "tool": name}
            if source_fingerprint() != self.fingerprint:
                return {"error": "tool_source_changed", "tool": name}
            if args.get("on", self.call_date.isoformat()) != self.call_date.isoformat():
                return {"error": "call_date_mismatch", "tool": name}
            if self._process is None:
                ctx = mp.get_context("spawn")
                self._pipe, child = ctx.Pipe()
                self._process = ctx.Process(target=self._worker, args=(child,), daemon=True)
                self._process.start()
                child.close()
            assert self._pipe is not None
            self._pipe.send((name, args, self.call_date.isoformat(), self.fingerprint))
            if self._pipe.poll(max(0, self.timeout_seconds - (monotonic() - started))):
                return self._pipe.recv()
            self.close()
            return {"error": "timeout", "tool": name, "outcome_unknown": True}
        except (EOFError, OSError):
            self.close()
            return {"error": "backend_worker_error", "tool": name}
        finally:
            self._lock.release()

    def close(self):
        self._failed = True
        if self._process is not None:
            self._process.terminate()
            self._process.join(timeout=1)
            if self._process.is_alive():
                self._process.kill()
                self._process.join(timeout=1)
            self._process.close()
            self._process = None
        if self._pipe is not None:
            self._pipe.close()
            self._pipe = None
