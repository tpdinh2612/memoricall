"""MEM-003: conservative, atomic observation-to-fact policy for local integration."""

import hashlib
import json
from uuid import NAMESPACE_URL, uuid5

import psycopg
from psycopg.types.json import Jsonb
from pydantic import Field

from src.contracts.events import FactCommand, MemoryEvent, TurnObservation
from src.contracts.records import WorkingState
from src.contracts.services import PolicyDecision, PolicyResult
from src.memory.models import Contract, Fact
from src.memory.repository import MemoryRepository, RepositoryError, decode, validated


class WritePolicyConfig(Contract):
    # Internal default, configurable; not a BTC-required threshold.
    min_confidence: float = Field(default=0.85, ge=0, le=1)


class MemoryPolicy:
    def __init__(self, repository: MemoryRepository, config: WritePolicyConfig | None = None):
        self.repository = repository
        self.config = validated(config or WritePolicyConfig())

    def apply_observation(self, event: MemoryEvent) -> PolicyResult:
        event = validated(event)
        if not isinstance(event.payload, TurnObservation):
            raise RepositoryError("OBSERVATION_REQUIRED")
        nid = event.namespace.namespace_id
        digest = hashlib.sha256(
            json.dumps(event.model_dump(mode="json"), sort_keys=True).encode()
        ).hexdigest()
        try:
            with psycopg.connect(self.repository.dsn) as conn:
                conn.execute("SET LOCAL lock_timeout='5s'")
                conn.execute("SET LOCAL statement_timeout='10s'")
                if not conn.execute(
                    "SELECT namespace_id FROM memory.namespaces WHERE namespace_id=%s FOR UPDATE",
                    (nid,),
                ).fetchone():
                    raise RepositoryError("NAMESPACE_NOT_FOUND")
                previous = conn.execute(
                    "SELECT payload_sha256,result FROM memory.policy_receipts "
                    "WHERE namespace_id=%s AND event_id=%s",
                    (nid, event.event_id),
                ).fetchone()
                if previous:
                    if previous[0] != digest:
                        raise RepositoryError("EVENT_ID_CONFLICT")
                    return decode(PolicyResult, previous[1]).model_copy(
                        update={"status": "duplicate"}
                    )
                before = conn.execute(
                    "SELECT payload FROM memory.working_states "
                    "WHERE namespace_id=%s AND session_id=%s",
                    (nid, event.session_id),
                ).fetchone()
                prior_pending = decode(WorkingState, before[0]).pending if before else []
                ack = self.repository._apply(conn, event, None)
                if ack.status == "duplicate":
                    raise RepositoryError("OBSERVATION_ALREADY_PROCESSED")
                state_row = conn.execute(
                    "SELECT payload FROM memory.working_states "
                    "WHERE namespace_id=%s AND session_id=%s",
                    (nid, event.session_id),
                ).fetchone()
                if state_row is None:
                    raise RepositoryError("SESSION_NOT_FOUND")
                state = state_row[0]
                decisions = []
                writes = []
                revision = ack.revision
                for index, candidate in enumerate(event.payload.observation.candidate_facts):
                    scope = candidate.scope_hint
                    reason = None
                    peers = [
                        c
                        for c in event.payload.observation.candidate_facts
                        if (c.key, c.scope_hint, c.subject)
                        == (candidate.key, scope, candidate.subject)
                    ]
                    if state["customer_id"] is None:
                        reason = "IDENTITY_UNRESOLVED"
                    elif candidate.confidence < self.config.min_confidence:
                        reason = "CONFIRM_LOW_CONFIDENCE"
                    elif candidate.polarity != "positive" or candidate.certainty != "asserted":
                        reason = "CONFIRM_UNCERTAIN_OR_NEGATED"
                    elif candidate.subject == "third_party":
                        reason = "CONFIRM_THIRD_PARTY"
                    elif candidate.key in ("order_id", "payment"):
                        reason = "BUSINESS_TOOL_REQUIRED"
                    elif len({json.dumps(c.value) for c in peers}) > 1:
                        reason = "CONFIRM_CONFLICTING_CANDIDATES"
                    if scope is None and candidate.key == "has_children":
                        scope = "customer"
                    if reason is None:
                        if scope is None:
                            reason = "CONFIRM_SCOPE"
                        elif scope != "customer" and scope != f"need:{state['need_id']}":
                            reason = "CONFIRM_SCOPE"
                        elif candidate.key in (
                            "budget_vnd",
                            "room_area_m2",
                            "selected_product",
                        ) and (state["need_id"] is None or scope != f"need:{state['need_id']}"):
                            reason = "CONFIRM_NEED"
                    if reason is not None or scope is None:
                        decisions.append(
                            PolicyDecision(
                                index=index,
                                key=candidate.key,
                                status="held",
                                reason=reason or "CONFIRM_SCOPE",
                            )
                        )
                        continue
                    row = conn.execute(
                        "SELECT * FROM memory.facts WHERE namespace_id=%s "
                        "AND customer_id=%s AND scope_id=%s AND subject=%s "
                        "AND key=%s AND status='active'",
                        (nid, state["customer_id"], scope, candidate.subject, candidate.key),
                    ).fetchone()
                    old = self.repository._decode_fact(row) if row else None
                    if old and event.occurred_at < old.observed_at:
                        decisions.append(
                            PolicyDecision(
                                index=index,
                                key=candidate.key,
                                status="held",
                                reason="CONFIRM_LATE_EVIDENCE",
                            )
                        )
                        continue
                    fid = "F-" + str(uuid5(NAMESPACE_URL, json.dumps([nid, event.event_id, index])))
                    fact = Fact(
                        fact_id=fid,
                        customer_id=state["customer_id"],
                        scope_id=scope,
                        subject=candidate.subject,
                        key=candidate.key,
                        value=candidate.value,
                        status="active",
                        observed_at=event.occurred_at,
                        valid_from=event.occurred_at,
                        supersedes=old.fact_id if old else None,
                        source=candidate.source,
                    )
                    command = FactCommand(
                        namespace=event.namespace,
                        event_id="policy-" + fid,
                        session_id=event.session_id,
                        turn_id=event.turn_id,
                        turn_index=event.turn_index,
                        occurred_at=event.occurred_at,
                        expected_revision=revision,
                        op="supersede" if old else "set",
                        fact=fact,
                        target_fact_id=old.fact_id if old else None,
                    )
                    result = self.repository._apply(conn, command, None)
                    revision = result.revision
                    writes.extend(result.writes)
                    decisions.append(
                        PolicyDecision(
                            index=index,
                            key=candidate.key,
                            status="applied",
                            reason="REAFFIRMED"
                            if old and old.value == fact.value
                            else "SUPERSEDED"
                            if old
                            else "SET",
                            fact_id=fid,
                        )
                    )

                def binding(c):
                    scope = c.scope_hint or ("customer" if c.key == "has_children" else None)
                    return scope, c.key, c.subject

                incoming = {binding(c) for c in event.payload.observation.candidate_facts}
                pending = [c for c in prior_pending if binding(c) not in incoming]
                for decision, c in zip(
                    decisions, event.payload.observation.candidate_facts, strict=True
                ):
                    if decision.status == "held":
                        pending.append(c)
                final_row = conn.execute(
                    "SELECT payload FROM memory.working_states "
                    "WHERE namespace_id=%s AND session_id=%s",
                    (nid, event.session_id),
                ).fetchone()
                if final_row is None:
                    raise RepositoryError("SESSION_NOT_FOUND")
                final_state = decode(WorkingState, final_row[0])
                final_state.pending = pending
                conn.execute(
                    "UPDATE memory.working_states SET payload=%s "
                    "WHERE namespace_id=%s AND session_id=%s",
                    (Jsonb(final_state.model_dump(mode="json")), nid, event.session_id),
                )
                output = PolicyResult(
                    event_id=event.event_id,
                    status="applied",
                    revision=revision,
                    decisions=decisions,
                    writes=writes,
                )
                conn.execute(
                    "INSERT INTO memory.policy_receipts VALUES (%s,%s,%s,%s)",
                    (nid, event.event_id, digest, Jsonb(output.model_dump(mode="json"))),
                )
                return output
        except psycopg.Error:
            raise RepositoryError("POLICY_TRANSACTION_FAILED") from None
