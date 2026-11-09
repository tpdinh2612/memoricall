"""Run one text or Parakeet-transcribed audio turn through the same agent graph."""

from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.agent.asr import ParakeetTranscriber
from src.agent.memory_bridge import LocalMemory, NullMemory, PostgresMemory
from src.agent.system_agent import SystemAgent
from src.agent.trace_schema import TraceConfig
from src.contracts.btc import validate_btc
from src.tools.scenario_backend import ScenarioTools


def main() -> None:
    parser = argparse.ArgumentParser()
    incoming = parser.add_mutually_exclusive_group(required=True)
    incoming.add_argument("--text")
    incoming.add_argument("--audio", type=Path)
    parser.add_argument("--phone", required=True)
    parser.add_argument("--config", choices=[c.value for c in TraceConfig], default="baseline_no_memory")
    parser.add_argument("--memory-backend", choices=["postgres", "local"], default="postgres")
    parser.add_argument("--scenario-id", default="interactive")
    parser.add_argument("--run-id")
    parser.add_argument("--call", choices=["call_1", "call_2", "call_3"], default="call_1")
    parser.add_argument(
        "--date",
        default=datetime.now(timezone(timedelta(hours=7))).date().isoformat(),
    )
    parser.add_argument("--channel", default="hotline")
    parser.add_argument("--model-path", type=Path, default=ROOT / "models/parakeet-ctc-0.6b-Vietnamese/parakeet-ctc-0.6b-vi.nemo")
    parser.add_argument("--device", choices=["auto", "cuda", "cpu"], default="auto")
    parser.add_argument("--out", type=Path, default=Path("results/agent_turn.jsonl"))
    args = parser.parse_args()
    try:
        text = (
            ParakeetTranscriber(args.model_path, device=args.device).transcribe(args.audio)
            if args.audio else args.text
        )
        config = TraceConfig(args.config)
        tools = ScenarioTools()
        run_id = args.run_id or f"turn-{uuid4().hex[:12]}"
        if config == TraceConfig.BASELINE_NO_MEMORY:
            memory = NullMemory()
        elif args.memory_backend == "local":
            memory = LocalMemory()
        else:
            from dotenv import load_dotenv

            from scripts.import_crm_seed import DEFAULT_DSN

            load_dotenv(ROOT / ".env", override=False)
            memory = PostgresMemory(
                os.environ.get("DATABASE_URL", DEFAULT_DSN),
                run_id, args.scenario_id, tools,
            )
        agent = SystemAgent(
            config=config, run_id=run_id, scenario_id=args.scenario_id,
            phone=args.phone, tools=tools, memory=memory,
        )
        agent.begin_call(args.call, args.date, args.channel)
        trace = agent.run_turn(
            1, text, "asr_transcript" if args.audio else "clean",
        )
        agent.end_call()
        validate_btc("trace_log", trace.model_dump(mode="json", exclude_none=True))
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(trace.to_jsonl() + "\n", encoding="utf-8")
        print(json.dumps({
            "agent_text": trace.agent_text,
            "trace": str(args.out),
            "input_mode": trace.customer_input_mode,
        }, ensure_ascii=False))
    except Exception as exc:
        print(json.dumps({"status": "failed", "error_type": type(exc).__name__}))
        raise SystemExit(1) from None


if __name__ == "__main__":
    main()
