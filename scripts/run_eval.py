"""Run one BTC scenario directory without exposing evaluator-only labels to the agent."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
from pathlib import Path
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.agent.memory_bridge import LocalMemory, NullMemory, PostgresMemory
from src.agent.system_agent import SystemAgent
from src.agent.trace_schema import TraceConfig
from src.contracts.btc import runtime_call, validate_btc
from src.tools.scenario_backend import ScenarioTools


def run(
    scenarios: Path,
    config: TraceConfig,
    out: Path,
    *,
    memory_backend: str = "postgres",
    mcp_catalog: bool = False,
    run_id: str | None = None,
) -> dict:
    run_id = run_id or f"agent-{uuid4().hex[:12]}"
    files = sorted(p for p in scenarios.glob("*.json") if not p.name.startswith("_"))
    if not files:
        raise ValueError("No scenario JSON files found")
    out.parent.mkdir(parents=True, exist_ok=True)
    count = 0
    inputs_digest = hashlib.sha256()
    with out.open("w", encoding="utf-8") as fh:
        for path in files:
            source = json.loads(path.read_text(encoding="utf-8"))
            scenario_id = source["scenario_id"]
            if mcp_catalog:
                from src.tools.mcp_backend import MCPCatalogTools

                tools = MCPCatalogTools()
            else:
                tools = ScenarioTools()
            if config == TraceConfig.BASELINE_NO_MEMORY:
                memory = NullMemory()
            elif memory_backend == "local":
                memory = LocalMemory()
            elif memory_backend == "postgres":
                from dotenv import load_dotenv

                from scripts.import_crm_seed import DEFAULT_DSN

                load_dotenv(ROOT / ".env", override=False)
                memory = PostgresMemory(
                    os.environ.get("DATABASE_URL", DEFAULT_DSN),
                    run_id, scenario_id, tools,
                )
            else:
                raise ValueError(f"Unsupported memory backend: {memory_backend}")
            agent = SystemAgent(
                config=config, run_id=run_id, scenario_id=scenario_id,
                phone=source["customer_phone"], tools=tools, memory=memory,
            )
            for call in sorted(source["calls"]):
                # runtime_call strips facts_established, success_if and ground_truth_facts.
                runtime = runtime_call(source, call)
                fb_id = source["calls"][call].get("channel_identity")
                inputs_digest.update(json.dumps({
                    "phone": source["customer_phone"],
                    "channel_identity": fb_id,
                    "runtime": runtime,
                }, ensure_ascii=False, sort_keys=True).encode("utf-8"))
                agent.begin_call(
                    call, runtime["call_date"], runtime["channel"],
                    fb_id if runtime["channel"] == "chat_fanpage" else None,
                )
                for turn, text in enumerate(runtime["customer_turns"], start=1):
                    trace = agent.run_turn(turn, text, runtime["input_mode"])
                    payload = trace.model_dump(mode="json", exclude_none=True)
                    validate_btc("trace_log", payload)
                    fh.write(trace.to_jsonl() + "\n")
                    count += 1
                agent.end_call()
    return {
        "run_id": run_id, "config": config.value, "memory_backend": (
            "none" if config == TraceConfig.BASELINE_NO_MEMORY else memory_backend
        ),
        "n_scenarios": len(files), "n_turns": count, "trace": str(out),
        "mcp_catalog": mcp_catalog,
        "input_sha256": inputs_digest.hexdigest(),
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--scenarios", type=Path, required=True)
    parser.add_argument("--config", choices=[c.value for c in TraceConfig], required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--memory-backend", choices=["postgres", "local"], default="postgres")
    parser.add_argument("--mcp-catalog", action="store_true")
    parser.add_argument("--run-id")
    args = parser.parse_args()
    try:
        summary = run(
            args.scenarios, TraceConfig(args.config), args.out,
            memory_backend=args.memory_backend, mcp_catalog=args.mcp_catalog,
            run_id=args.run_id,
        )
    except Exception as exc:
        # DB errors can include connection strings and customer data.
        print(json.dumps({"status": "failed", "error_type": type(exc).__name__}))
        raise SystemExit(1) from None
    print(json.dumps(summary, ensure_ascii=False))


if __name__ == "__main__":
    main()
