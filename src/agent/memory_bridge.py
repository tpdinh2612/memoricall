"""Agent-facing memory bridge. PostgreSQL uses the existing MEM services."""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

from src.contracts.context import ContextRead
from src.contracts.events import AgentAdvice, MemoryEvent, SessionEnd, SessionOpen, TurnObservation
from src.contracts.records import Advice
from src.memory.call_brief import CallBriefService
from src.memory.database import SeedStore, migrate
from src.memory.models import CustomerSource, IdentityRequest, Namespace, Session
from src.memory.policy import MemoryPolicy
from src.memory.repository import MemoryRepository
from src.memory.seed_adapter import load_seed


def call_time(day: str, turn: int = 0) -> datetime:
    return datetime.combine(date.fromisoformat(day), datetime.min.time(), UTC).replace(
        hour=9
    ) + timedelta(seconds=turn)


class NullMemory:
    def begin(self, call: str, day: str, channel: str, phone: str, fb_id: str | None) -> None:
        pass

    def read(self) -> dict[str, Any]:
        return {}

    def write(
        self,
        turn: int,
        observation: Any,
        advice: dict[str, Any] | None,
        tool_calls: list[dict[str, Any]],
    ) -> list[dict[str, Any]]:
        return []

    def end(self, summary: str, outcome: str) -> None:
        pass


class LocalMemory(NullMemory):
    """Explicit local fallback for repeatable evaluation when PostgreSQL is unavailable."""

    def __init__(self) -> None:
        self.facts: dict[str, Any] = {}
        self.products: list[dict[str, Any]] = []
        self.orders: list[dict[str, Any]] = []
        self.sessions = 0
        self.current_call = ""
        self.day = ""

    def begin(self, call: str, day: str, channel: str, phone: str, fb_id: str | None) -> None:
        self.current_call, self.day = call, day

    def read(self) -> dict[str, Any]:
        if self.sessions == 0:
            return {}
        return {
            "is_returning": True,
            "profile_facts": {
                key: {"value": value} for key, value in self.facts.items()
            },
            "products_advised": list(self.products[-8:]),
            "orders": list(self.orders),
            "open_blockers": [self.facts["blocker"]] if "blocker" in self.facts else [],
            "must_not_ask": list(self.facts),
            "latency_ms": 0,
        }

    def write(
        self,
        turn: int,
        observation: Any,
        advice: dict[str, Any] | None,
        tool_calls: list[dict[str, Any]],
    ) -> list[dict[str, Any]]:
        writes = []
        for fact in observation.candidate_facts:
            if fact.confidence < 0.85 or fact.certainty != "asserted":
                continue
            self.facts[fact.key] = fact.value
            writes.append({
                "key": fact.key, "value": fact.value, "op": "set",
                "source": f"{self.current_call}#turn{turn}",
            })
        if advice:
            self.products = [x for x in self.products if x["sku"] != advice["sku"]]
            self.products.append(advice)
        for tool in tool_calls:
            if tool["name"] == "order.create" and not tool["result"].get("error"):
                self.orders.append({
                    "order_id": tool["result"].get("order_id"),
                    "variant_sku": tool["args"].get("sku"),
                    "status": tool["result"].get("status"),
                })
        return writes

    def end(self, summary: str, outcome: str) -> None:
        self.sessions += 1


class PostgresMemory(NullMemory):
    """Use SeedStore, MemoryPolicy, MemoryRepository and CallBriefService as designed."""

    def __init__(self, dsn: str, run_id: str, scenario_id: str, business: Any) -> None:
        self.namespace = Namespace(run_id=run_id, config="full", scenario_id=scenario_id)
        migrate(dsn)
        SeedStore(dsn).import_seed(
            self.namespace,
            load_seed(Path(__file__).resolve().parents[2] / "catalog/crm_seed.json"),
        )
        self.repository = MemoryRepository(dsn)
        self.policy = MemoryPolicy(self.repository)
        self.briefs = CallBriefService(self.repository, business=business)
        self.revision = 0
        self.call = ""
        self.day = ""
        self.identity: IdentityRequest | None = None
        self.last_turn = 0

    def begin(self, call: str, day: str, channel: str, phone: str, fb_id: str | None) -> None:
        self.call, self.day, self.last_turn = call, day, 0
        self.identity = IdentityRequest(namespace=self.namespace, phone=phone, fb_id=fb_id)
        resolved = SeedStore(self.repository.dsn).resolve(self.identity)
        if resolved.status != "resolved" and fb_id:
            self.identity = IdentityRequest(namespace=self.namespace, phone=phone)
            resolved = SeedStore(self.repository.dsn).resolve(self.identity)
        started = call_time(day)
        session = Session(
            session_id=call, customer_id=resolved.customer_id, need_id="N1",
            channel=channel, call_date=date.fromisoformat(day), started_at=started,
            status="open", source=CustomerSource(session_id=call, turn_id="T0"),
        )
        ack = self.repository.open_session(
            MemoryEvent(
                namespace=self.namespace, event_id=f"{call}-open", session_id=call,
                turn_id="T0", turn_index=0, occurred_at=started, expected_revision=0,
                payload=SessionOpen(session=session, call=call),
            ),
            self.identity,
        )
        self.revision = ack.revision

    def read(self) -> dict[str, Any]:
        assert self.identity is not None
        request = ContextRead(
            identity=self.identity, session_id=self.call,
            scope_ids=["customer", "need:N1"], as_of=call_time(self.day, self.last_turn),
        )
        return self.briefs.build_call_brief(request)

    def write(
        self,
        turn: int,
        observation: Any,
        advice: dict[str, Any] | None,
        tool_calls: list[dict[str, Any]],
    ) -> list[dict[str, Any]]:
        when = call_time(self.day, turn)
        event = MemoryEvent(
            namespace=self.namespace, event_id=f"{self.call}-observe-{turn}",
            session_id=self.call, turn_id=f"T{turn}", turn_index=turn,
            occurred_at=when, expected_revision=self.revision,
            payload=TurnObservation(observation=observation),
        )
        result = self.policy.apply_observation(event)
        self.revision = result.revision
        self.last_turn = turn
        writes = [
            {"key": w.key, "value": w.value, "op": w.op, "source": w.source}
            for w in result.writes
        ]
        if advice:
            item = Advice(
                sku=advice["sku"], price_quoted_vnd=advice.get("price_quoted_vnd"),
                promo_code=advice.get("promo_code"),
                quoted_on=date.fromisoformat(self.day), session_id=self.call,
                turn_id=f"T{turn}",
            )
            ack = self.repository.update_working_state(
                MemoryEvent(
                    namespace=self.namespace, event_id=f"{self.call}-advice-{turn}",
                    session_id=self.call, turn_id=f"T{turn}", turn_index=turn,
                    occurred_at=when + timedelta(milliseconds=100),
                    expected_revision=self.revision,
                    payload=AgentAdvice(items=[item]),
                )
            )
            self.revision = ack.revision
        return writes

    def end(self, summary: str, outcome: str) -> None:
        turn = max(1, self.last_turn)
        when = call_time(self.day, turn + 1)
        ack = self.repository.finalize_episode(
            MemoryEvent(
                namespace=self.namespace, event_id=f"{self.call}-end",
                session_id=self.call, turn_id=f"T{turn}", turn_index=turn,
                occurred_at=when, expected_revision=self.revision,
                payload=SessionEnd(summary=summary[:800] or "Kết thúc cuộc gọi.",
                                   outcome=outcome),
            )
        )
        self.revision = ack.revision
