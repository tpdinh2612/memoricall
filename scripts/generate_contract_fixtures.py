"""Deterministic executable examples for NLP/harness integration (no LLM)."""

import json
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

from src.contracts.conversation import CandidateFact, Observation, StructuredConversation
from src.contracts.events import (
    AgentAdvice,
    FactCommand,
    MemoryEvent,
    MemoryWrite,
    SessionEnd,
    SessionOpen,
    TurnObservation,
    WriteAck,
)
from src.contracts.records import Advice
from src.memory.models import CustomerSource, Fact, Namespace, Session

ROOT = Path(__file__).resolve().parents[1]


def examples() -> dict:
    ns = Namespace(run_id="contract-v1", config="full", scenario_id="two-session-budget")
    start = datetime(2026, 10, 15, 9, tzinfo=UTC)
    entries = []

    def event(sid, turn, rev, payload, at, event_id):
        e = MemoryEvent(
            namespace=ns,
            event_id=event_id,
            session_id=sid,
            turn_id=f"T{turn}",
            turn_index=turn,
            occurred_at=at,
            expected_revision=rev,
            payload=payload,
        )
        entries.append(
            {
                "kind": "event",
                "request": e.model_dump(mode="json"),
                "expected": WriteAck(
                    event_id=event_id, status="applied", revision=rev + 1
                ).model_dump(mode="json"),
            }
        )
        return e

    def opening(sid, call, at):
        return SessionOpen(
            call=call,
            session=Session(
                session_id=sid,
                customer_id="C001",
                need_id="N1",
                channel="hotline",
                call_date=at.date(),
                started_at=at,
                status="open",
                source=CustomerSource(session_id=sid, turn_id="T0"),
            ),
        )

    event("S1", 0, 0, opening("S1", "call_1", start), start, "open-1")
    source = CustomerSource(session_id="S1", turn_id="T1")
    observation = Observation(
        turn_id="T1",
        turn_index=1,
        input_mode="clean",
        normalized_text_redacted="Phòng 25 m2, ngân sách 5 triệu.",
        intent="product_advice",
        candidate_facts=[
            CandidateFact(
                key="budget_vnd",
                value=5000000,
                unit="VND",
                scope_hint="need:N1",
                confidence=0.95,
                source=source,
            )
        ],
    )
    event(
        "S1",
        1,
        1,
        TurnObservation(observation=observation),
        start + timedelta(seconds=1),
        "observe-1",
    )
    for revision, key, value in [(2, "budget_vnd", 5000000), (3, "room_area_m2", 25)]:
        at = start + timedelta(seconds=revision)
        command = FactCommand(
            namespace=ns,
            event_id=f"set-{key}",
            session_id="S1",
            turn_id="T1",
            turn_index=1,
            occurred_at=at,
            expected_revision=revision,
            op="set",
            fact=Fact(
                fact_id=f"F-{key}",
                customer_id="C001",
                scope_id="need:N1",
                key=key,
                value=value,
                status="active",
                observed_at=at,
                valid_from=at,
                source=source,
            ),
        )
        entries.append(
            {
                "kind": "command",
                "request": command.model_dump(mode="json"),
                "expected": WriteAck(
                    event_id=command.event_id,
                    status="applied",
                    revision=revision + 1,
                    writes=[
                        MemoryWrite(
                            op="set",
                            key=key,
                            value=value,
                            customer_id="C001",
                            fact_id=f"F-{key}",
                            source="call_1#turn1",
                        )
                    ],
                ).model_dump(mode="json"),
            }
        )
    event(
        "S1",
        1,
        4,
        AgentAdvice(
            items=[
                Advice(
                    sku="SKU-A",
                    price_quoted_vnd=4000000,
                    quoted_on=date(2026, 10, 15),
                    session_id="S1",
                    turn_id="T1",
                ),
                Advice(
                    sku="SKU-B",
                    price_quoted_vnd=4500000,
                    quoted_on=date(2026, 10, 15),
                    session_id="S1",
                    turn_id="T1",
                ),
            ]
        ),
        start + timedelta(seconds=4),
        "advice-1",
    )
    event(
        "S1",
        1,
        5,
        SessionEnd(
            summary="Khách cần máy cho phòng 25 m2, ngân sách 5 triệu.",
            outcome="hen_goi_lai",
            open_items=["Cân nhắc sản phẩm"],
        ),
        start + timedelta(seconds=5),
        "end-1",
    )
    day2 = start + timedelta(days=1)
    event("S2", 0, 0, opening("S2", "call_2", day2), day2, "open-2")
    at = day2 + timedelta(seconds=1)
    command = FactCommand(
        namespace=ns,
        event_id="budget-6",
        session_id="S2",
        turn_id="T1",
        turn_index=1,
        occurred_at=at,
        expected_revision=1,
        op="supersede",
        target_fact_id="F-budget_vnd",
        fact=Fact(
            fact_id="F-budget-6",
            customer_id="C001",
            scope_id="need:N1",
            key="budget_vnd",
            value=6000000,
            status="active",
            observed_at=at,
            valid_from=at,
            supersedes="F-budget_vnd",
            source=CustomerSource(session_id="S2", turn_id="T1"),
        ),
    )
    entries.append(
        {
            "kind": "command",
            "request": command.model_dump(mode="json"),
            "expected": WriteAck(
                event_id=command.event_id,
                status="applied",
                revision=2,
                writes=[
                    MemoryWrite(
                        op="supersede",
                        key="budget_vnd",
                        value=6000000,
                        customer_id="C001",
                        fact_id="F-budget-6",
                        source="call_2#turn1",
                    )
                ],
            ).model_dump(mode="json"),
        }
    )
    conversation = StructuredConversation(
        namespace=ns,
        session_id="S1",
        call="call_1",
        channel="hotline",
        call_date=start.date(),
        started_at=start,
        turns=[observation],
    )
    return {
        "schema_version": "1.0",
        "conversation": conversation.model_dump(mode="json"),
        "identity_customer_id": "C001",
        "flow": entries,
        "expected_profile": {"budget_vnd": 6000000, "room_area_m2": 25},
    }


def main():
    target = ROOT / "fixtures/contracts/v1"
    target.mkdir(parents=True, exist_ok=True)
    (target / "two_session.json").write_text(
        json.dumps(examples(), ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print("Contract fixtures generated")


if __name__ == "__main__":
    main()
