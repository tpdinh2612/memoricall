"""Transactional Working/Episodic/Profile store for trusted local callers.

NLP events cannot promote candidates. FactCommand is the internal policy boundary.
Namespace row locks serialize writes (including absent facts) with one lock order.
"""

from __future__ import annotations

import hashlib
import json

import psycopg
from psycopg.types.json import Jsonb
from pydantic import BaseModel, ValidationError

from src.contracts.context import ContextPacket, ContextRead
from src.contracts.events import (
    AgentAdvice,
    FactCommand,
    MemoryEvent,
    MemoryWrite,
    SessionEnd,
    SessionOpen,
    ToolResult,
    TurnObservation,
    WriteAck,
)
from src.contracts.records import Episode, Profile, WorkingState
from src.memory.identity import resolve_identity
from src.memory.models import CustomerSource, Fact, IdentityRequest, Namespace
from src.memory.privacy import redact


class RepositoryError(ValueError):
    """Stable code only: no SQL, identifiers, PII or payload in diagnostics."""


def validated[M: BaseModel](model: M) -> M:
    try:
        return type(model).model_validate_json(model.model_dump_json())
    except ValidationError:
        raise RepositoryError("INVALID_CONTRACT") from None


def decode[M: BaseModel](model: type[M], payload: dict) -> M:
    return model.model_validate_json(json.dumps(payload))


class MemoryRepository:
    def __init__(self, dsn: str):
        self.dsn = dsn

    @staticmethod
    def _resolve(conn: psycopg.Connection, request: IdentityRequest):
        def lookup(ns: Namespace, kind: str, value: str) -> set[str]:
            return {
                r[0]
                for r in conn.execute(
                    "SELECT customer_id FROM memory.customer_identities "
                    "WHERE namespace_id=%s AND kind=%s AND value=%s",
                    (ns.namespace_id, kind, value),
                ).fetchall()
            }

        return resolve_identity(request, lookup)

    def open_session(self, event: MemoryEvent, identity: IdentityRequest) -> WriteAck:
        if not isinstance(event.payload, SessionOpen):
            raise RepositoryError("OPEN_EVENT_REQUIRED")
        return self.write_events([event], identity=identity)[0]

    def update_working_state(self, event: MemoryEvent) -> WriteAck:
        return self.write_events([event])[0]

    def finalize_episode(self, event: MemoryEvent) -> WriteAck:
        if not isinstance(event.payload, SessionEnd):
            raise RepositoryError("END_EVENT_REQUIRED")
        return self.write_events([event])[0]

    def set_fact(self, command: FactCommand) -> WriteAck:
        if command.op != "set":
            raise RepositoryError("SET_COMMAND_REQUIRED")
        return self.write_events([command])[0]

    def supersede_fact(self, command: FactCommand) -> WriteAck:
        if command.op != "supersede":
            raise RepositoryError("SUPERSEDE_COMMAND_REQUIRED")
        return self.write_events([command])[0]

    def retract_fact(self, command: FactCommand) -> WriteAck:
        if command.op != "delete":
            raise RepositoryError("DELETE_COMMAND_REQUIRED")
        return self.write_events([command])[0]

    def write_events(
        self,
        events: list[MemoryEvent | FactCommand],
        *,
        identity: IdentityRequest | None = None,
    ) -> list[WriteAck]:
        """All new changes in a batch commit or roll back together, including receipts.

        Replays retain the original revision/writes with status duplicate. An exception
        returns no acknowledgements. Batches are limited to one namespace.
        """
        if not events or len(events) > 100:
            raise RepositoryError("BATCH_SIZE")
        events = [validated(e) for e in events]
        ns = events[0].namespace
        if any(e.namespace != ns for e in events):
            raise RepositoryError("NAMESPACE_MISMATCH")
        if identity is not None:
            identity = validated(identity)
            if identity.namespace != ns:
                raise RepositoryError("NAMESPACE_MISMATCH")
        try:
            with psycopg.connect(self.dsn) as conn:
                conn.execute("SET LOCAL lock_timeout='5s'")
                conn.execute("SET LOCAL statement_timeout='10s'")
                row = conn.execute(
                    "SELECT namespace_id FROM memory.namespaces WHERE namespace_id=%s FOR UPDATE",
                    (ns.namespace_id,),
                ).fetchone()
                if row is None:
                    raise RepositoryError("NAMESPACE_NOT_FOUND")
                return [self._apply(conn, e, identity) for e in events]
        except psycopg.IntegrityError:
            raise RepositoryError("CONSTRAINT_CONFLICT") from None
        except psycopg.errors.LockNotAvailable:
            raise RepositoryError("STORE_BUSY") from None

    def _apply(self, conn, event, identity) -> WriteAck:
        ns = event.namespace
        nid = ns.namespace_id
        opening = (
            event.payload
            if (isinstance(event, MemoryEvent) and isinstance(event.payload, SessionOpen))
            else None
        )
        binding = None
        if opening is not None:
            if identity is None:
                raise RepositoryError("IDENTITY_REQUIRED")
            binding = self._resolve(conn, identity)
            if opening.session.customer_id != binding.customer_id:
                raise RepositoryError("IDENTITY_BINDING_MISMATCH")
            barrier = conn.execute(
                "SELECT max(effective_at) FROM memory.memory_deletions "
                "WHERE namespace_id=%s AND customer_id=%s",
                (nid, binding.customer_id),
            ).fetchone()
            if barrier and barrier[0] is not None and event.occurred_at <= barrier[0]:
                raise RepositoryError("DELETED_HISTORY")
        canonical = {"event": event.model_dump(mode="json")}
        if binding is not None:
            canonical["binding"] = binding.model_view()
        digest = hashlib.sha256(
            json.dumps(canonical, sort_keys=True, separators=(",", ":")).encode()
        ).hexdigest()
        old = conn.execute(
            "SELECT payload_sha256,ack FROM memory.event_receipts "
            "WHERE namespace_id=%s AND event_id=%s",
            (nid, event.event_id),
        ).fetchone()
        if old:
            if old[0] != digest:
                raise RepositoryError("EVENT_ID_CONFLICT")
            return decode(WriteAck, old[1]).model_copy(update={"status": "duplicate"})
        writes: list[MemoryWrite] = []
        warnings = []
        if opening is not None:
            if event.expected_revision != 0:
                raise RepositoryError("REVISION_CONFLICT")
            s = opening.session
            if s.ended_at is not None or s.summary is not None or s.outcome is not None:
                raise RepositoryError("OPEN_SESSION_SHAPE")
            conn.execute(
                "INSERT INTO memory.sessions VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
                (
                    nid,
                    s.session_id,
                    s.customer_id,
                    s.need_id,
                    s.channel,
                    s.call_date,
                    s.started_at,
                    None,
                    "open",
                    None,
                    None,
                    Jsonb(s.source.model_dump(mode="json")),
                ),
            )
            # Store the BTC call reference separately in the JSON state audit metadata.
            state = WorkingState(
                session_id=s.session_id,
                customer_id=s.customer_id,
                need_id=s.need_id,
                revision=1,
                last_turn_index=0,
                last_event_at=event.occurred_at,
            )
            if s.customer_id is None:
                warnings.append("IDENTITY_UNRESOLVED")
        else:
            row = conn.execute(
                "SELECT payload FROM memory.working_states WHERE namespace_id=%s AND session_id=%s",
                (nid, event.session_id),
            ).fetchone()
            if not row:
                raise RepositoryError("SESSION_NOT_FOUND")
            state = decode(WorkingState, row[0])
            if state.revision != event.expected_revision:
                raise RepositoryError("REVISION_CONFLICT")
            if state.status != "open":
                raise RepositoryError("SESSION_CLOSED")
            if event.occurred_at < state.last_event_at or event.turn_index < state.last_turn_index:
                raise RepositoryError("LATE_EVENT")
            if isinstance(event, FactCommand):
                writes = [self._fact(conn, event, state)]
            else:
                p = event.payload
                if isinstance(p, TurnObservation):
                    if event.turn_index <= state.last_turn_index:
                        raise RepositoryError("TURN_ALREADY_OBSERVED")
                    state.current_intent = p.observation.intent
                    state.normalized_text_redacted = p.observation.normalized_text_redacted
                    # Pending is current evidence, not unbounded raw conversation storage.
                    state.pending = p.observation.candidate_facts
                elif isinstance(p, AgentAdvice):
                    session = conn.execute(
                        "SELECT call_date FROM memory.sessions "
                        "WHERE namespace_id=%s AND session_id=%s",
                        (nid, event.session_id),
                    ).fetchone()
                    if any(a.quoted_on != session[0] for a in p.items):
                        raise RepositoryError("QUOTE_DATE_MISMATCH")
                    state.advice.extend(p.items)
                elif isinstance(p, ToolResult):
                    if any(t.tool_call_id == p.result.tool_call_id for t in state.tools):
                        raise RepositoryError("TOOL_CALL_CONFLICT")
                    state.tools.append(p.result)
                elif isinstance(p, SessionEnd):
                    state.status = "handed_off" if p.handed_off else "closed"
                    state.open_items = p.open_items
                    conn.execute(
                        "UPDATE memory.sessions SET ended_at=%s,status=%s,summary=%s,outcome=%s "
                        "WHERE namespace_id=%s AND session_id=%s",
                        (
                            event.occurred_at,
                            state.status,
                            p.summary,
                            p.outcome,
                            nid,
                            event.session_id,
                        ),
                    )
                    call_date = conn.execute(
                        "SELECT call_date FROM memory.sessions "
                        "WHERE namespace_id=%s AND session_id=%s",
                        (nid, event.session_id),
                    ).fetchone()[0]
                    episode = Episode(
                        session_id=event.session_id,
                        customer_id=state.customer_id,
                        need_id=state.need_id,
                        call_date=call_date,
                        revision=state.revision + 1,
                        summary=p.summary,
                        outcome=p.outcome,
                        fact_ids=state.accepted_fact_ids,
                        advice=state.advice,
                        open_items=state.open_items,
                        source=CustomerSource(session_id=event.session_id, turn_id=event.turn_id),
                    )
                    conn.execute(
                        "INSERT INTO memory.episodes VALUES (%s,%s,%s)",
                        (nid, event.session_id, Jsonb(episode.model_dump(mode="json"))),
                    )
            state.revision += 1
            state.last_turn_index = event.turn_index
            state.last_event_at = event.occurred_at
        conn.execute(
            "INSERT INTO memory.working_states VALUES (%s,%s,%s,%s) "
            "ON CONFLICT(namespace_id,session_id) DO UPDATE "
            "SET revision=EXCLUDED.revision,payload=EXCLUDED.payload",
            (nid, event.session_id, state.revision, Jsonb(state.model_dump(mode="json"))),
        )
        ack = WriteAck(
            event_id=event.event_id,
            status="applied",
            revision=state.revision,
            writes=writes,
            warnings=warnings,
        )
        conn.execute(
            "INSERT INTO memory.event_receipts VALUES (%s,%s,%s,%s)",
            (nid, event.event_id, digest, Jsonb(ack.model_dump(mode="json"))),
        )
        audit = {
            "session_id": event.session_id,
            "turn_id": event.turn_id,
            "turn_index": event.turn_index,
            "revision": state.revision,
            "occurred_at": event.occurred_at.isoformat(),
            "type": event.op if isinstance(event, FactCommand) else event.payload.type,
            "call": opening.call if opening is not None else None,
            "writes": [w.model_dump(mode="json") for w in writes],
        }
        conn.execute(
            "INSERT INTO memory.write_audit VALUES (%s,%s,%s)", (nid, event.event_id, Jsonb(audit))
        )
        return ack

    def _fact(self, conn, command: FactCommand, state: WorkingState) -> MemoryWrite:
        nid = command.namespace.namespace_id
        if state.customer_id is None:
            raise RepositoryError("IDENTITY_UNRESOLVED")
        old = None
        if command.target_fact_id:
            row = conn.execute(
                "SELECT * FROM memory.facts WHERE namespace_id=%s AND fact_id=%s",
                (nid, command.target_fact_id),
            ).fetchone()
            if row:
                old = self._decode_fact(row)
            if old is None or old.customer_id != state.customer_id or old.status != "active":
                raise RepositoryError("TARGET_NOT_ACTIVE")
            if command.occurred_at < old.valid_from:
                raise RepositoryError("LATE_EVENT")
        f = command.fact
        target = f or old
        if target is None:
            raise RepositoryError("FACT_REQUIRED")
        if target.customer_id != state.customer_id:
            raise RepositoryError("CUSTOMER_MISMATCH")
        if target.scope_id.startswith("need:") and target.scope_id != f"need:{state.need_id}":
            raise RepositoryError("SCOPE_MISMATCH")
        if (
            f
            and old
            and any(
                getattr(f, k) != getattr(old, k)
                for k in ("customer_id", "scope_id", "subject", "key")
            )
        ):
            raise RepositoryError("SUPERSEDE_BINDING_MISMATCH")
        if f and f.source.kind == "tool":
            evidence = next(
                (t for t in state.tools if t.tool_call_id == f.source.tool_call_id), None
            )
            if (
                f.key != "order_id"
                or not evidence
                or evidence.status != "success"
                or evidence.name != "order.create"
                or evidence.order_id != f.value
                or f.scope_id != f"order:{f.value}"
            ):
                raise RepositoryError("TOOL_EVIDENCE_REQUIRED")
        if old:
            # New fact cannot reopen a closed validity interval or overlap its predecessor.
            cutoff = f.valid_from if f else command.occurred_at
            if cutoff < old.valid_from:
                raise RepositoryError("INVALID_VALIDITY")
            conn.execute(
                "UPDATE memory.facts SET status=%s,valid_to=%s "
                "WHERE namespace_id=%s AND fact_id=%s",
                ("superseded" if f else "retracted", cutoff, nid, old.fact_id),
            )
        if f:
            conn.execute(
                "INSERT INTO memory.facts VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
                (
                    nid,
                    f.fact_id,
                    f.customer_id,
                    f.scope_id,
                    f.subject,
                    f.key,
                    Jsonb(f.value),
                    f.status,
                    f.observed_at,
                    f.valid_from,
                    f.valid_to,
                    f.supersedes,
                    Jsonb(f.source.model_dump(mode="json")),
                ),
            )
            state.accepted_fact_ids.append(f.fact_id)
            state.pending = [
                c
                for c in state.pending
                if not (
                    c.key == f.key
                    and c.value == f.value
                    and c.subject == f.subject
                    and c.scope_hint == f.scope_id
                )
            ]
        if old and old.fact_id in state.accepted_fact_ids:
            state.accepted_fact_ids.remove(old.fact_id)
        call = conn.execute(
            "SELECT payload->>'call' FROM memory.write_audit WHERE namespace_id=%s "
            "AND payload->>'session_id'=%s AND payload->>'type'='session_open'",
            (nid, command.session_id),
        ).fetchone()
        return MemoryWrite(
            op=command.op,
            key=target.key,
            value=target.value,
            customer_id=target.customer_id,
            fact_id=target.fact_id,
            source=f"{call[0]}#turn{command.turn_index}",
        )

    @staticmethod
    def _decode_fact(row) -> Fact:
        keys = (
            "fact_id",
            "customer_id",
            "scope_id",
            "subject",
            "key",
            "value",
            "status",
            "observed_at",
            "valid_from",
            "valid_to",
            "supersedes",
            "source",
        )
        # SQL numeric and timestamps already have their strict Python types.
        return Fact.model_validate(dict(zip(keys, row[1:], strict=True)))

    def get_working_state(self, namespace: Namespace, session_id: str) -> WorkingState:
        with psycopg.connect(self.dsn) as conn:
            row = conn.execute(
                "SELECT payload FROM memory.working_states WHERE namespace_id=%s AND session_id=%s",
                (namespace.namespace_id, session_id),
            ).fetchone()
        if not row:
            raise RepositoryError("SESSION_NOT_FOUND")
        return decode(WorkingState, row[0])

    def _read(self, conn, request: ContextRead):
        ns = request.identity.namespace
        identity = self._resolve(conn, request.identity)
        row = conn.execute(
            "SELECT payload FROM memory.working_states WHERE namespace_id=%s AND session_id=%s",
            (ns.namespace_id, request.session_id),
        ).fetchone()
        if not row:
            raise RepositoryError("SESSION_NOT_FOUND")
        state = decode(WorkingState, row[0])
        if state.customer_id != identity.customer_id:
            raise RepositoryError("IDENTITY_BINDING_MISMATCH")
        return ns, identity, state

    def read_context(self, request: ContextRead) -> ContextPacket:
        request = validated(request)
        with psycopg.connect(self.dsn) as conn:
            conn.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
            ns, identity, state = self._read(conn, request)
            if identity.status != "resolved" or ns.config == "baseline_no_memory":
                return ContextPacket(
                    identity_status=identity.status,
                    working=state,
                    warnings=["CROSS_SESSION_MEMORY_DISABLED"],
                )
            if state.customer_id is None:
                raise RepositoryError("IDENTITY_UNRESOLVED")
            facts = self._list_facts(conn, request, state.customer_id, False)
            rows = conn.execute(
                "SELECT e.payload FROM memory.episodes e JOIN memory.sessions s "
                "USING(namespace_id,session_id) WHERE e.namespace_id=%s AND s.customer_id=%s "
                "AND s.session_id<>%s AND (s.ended_at<=%s OR "
                "(s.ended_at IS NULL AND s.call_date<%s::date)) "
                "AND (s.need_id IS NULL OR ('need:' || s.need_id)=ANY(%s)) "
                "ORDER BY s.call_date DESC,s.ended_at DESC NULLS LAST,s.session_id LIMIT %s",
                (
                    ns.namespace_id,
                    state.customer_id,
                    request.session_id,
                    request.as_of,
                    request.as_of,
                    request.scope_ids,
                    request.limit,
                ),
            ).fetchall()
            episodes = [decode(Episode, redact(r[0])) for r in rows]
            return ContextPacket(
                identity_status=identity.status,
                working=state,
                profile=Profile(customer_id=state.customer_id, as_of=request.as_of, facts=facts),
                episodes=episodes,
            )

    def _list_facts(self, conn, request, customer_id, history):
        rows = conn.execute(
            "SELECT * FROM memory.facts WHERE namespace_id=%s AND customer_id=%s "
            "AND scope_id=ANY(%s) AND observed_at<=%s "
            "AND (%s OR (status IN ('active','superseded','retracted') AND valid_from<=%s "
            "AND (valid_to IS NULL OR valid_to>%s))) "
            "ORDER BY scope_id,subject,key,valid_from,fact_id",
            (
                request.identity.namespace.namespace_id,
                customer_id,
                request.scope_ids,
                request.as_of,
                history,
                request.as_of,
                request.as_of,
            ),
        ).fetchall()
        return [self._decode_fact(r) for r in rows]

    def list_facts(self, request: ContextRead, *, include_history: bool = False) -> list[Fact]:
        request = validated(request)
        with psycopg.connect(self.dsn) as conn:
            conn.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
            ns, identity, state = self._read(conn, request)
            if identity.status != "resolved":
                return []
            facts = self._list_facts(conn, request, state.customer_id, include_history)
            if ns.config == "baseline_no_memory":
                return [
                    f
                    for f in facts
                    if f.source.kind != "seed" and f.source.session_id == request.session_id
                ]
            return facts

    def get_profile(self, request: ContextRead) -> Profile | None:
        return self.read_context(request).profile

    def get_fact(self, request: ContextRead, fact_id: str) -> Fact | None:
        return next((f for f in self.list_facts(request) if f.fact_id == fact_id), None)

    def list_episodes(self, request: ContextRead) -> list[Episode]:
        return self.read_context(request).episodes

    def get_episode(self, request: ContextRead, session_id: str) -> Episode | None:
        request = validated(request)
        with psycopg.connect(self.dsn) as conn:
            conn.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
            ns, identity, state = self._read(conn, request)
            current = session_id == request.session_id
            if not current and (identity.status != "resolved" or ns.config == "baseline_no_memory"):
                return None
            row = conn.execute(
                "SELECT e.payload FROM memory.episodes e JOIN memory.sessions s "
                "USING(namespace_id,session_id) WHERE e.namespace_id=%s AND s.session_id=%s "
                "AND s.customer_id IS NOT DISTINCT FROM %s "
                "AND (s.need_id IS NULL OR ('need:' || s.need_id)=ANY(%s)) "
                "AND (s.ended_at<=%s OR (s.ended_at IS NULL AND s.call_date<%s::date))",
                (
                    ns.namespace_id,
                    session_id,
                    state.customer_id,
                    request.scope_ids,
                    request.as_of,
                    request.as_of,
                ),
            ).fetchone()
            return decode(Episode, redact(row[0])) if row else None

    def brief_metadata(self, request: ContextRead) -> dict:
        """Local-only identity/count metadata; raw phone never belongs in model context."""
        request = validated(request)
        with psycopg.connect(
            self.dsn, connect_timeout=2, options="-c statement_timeout=2000"
        ) as conn:
            conn.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
            ns, identity, state = self._read(conn, request)
            if identity.status != "resolved" or ns.config == "baseline_no_memory":
                return {"customer_id": None, "phone": "", "region": None, "count": 0}
            row = conn.execute(
                "SELECT value FROM memory.customer_identities "
                "WHERE namespace_id=%s AND customer_id=%s AND kind='phone' "
                "ORDER BY identity_id LIMIT 1",
                (ns.namespace_id, state.customer_id),
            ).fetchone()
            customer = conn.execute(
                "SELECT region FROM memory.customers WHERE namespace_id=%s AND customer_id=%s",
                (ns.namespace_id, state.customer_id),
            ).fetchone()
            count = conn.execute(
                "SELECT count(*) FROM memory.sessions WHERE namespace_id=%s "
                "AND customer_id=%s AND session_id<>%s AND status IN ('closed','handed_off') "
                "AND (ended_at<=%s OR (ended_at IS NULL AND call_date<%s::date))",
                (
                    ns.namespace_id,
                    state.customer_id,
                    request.session_id,
                    request.as_of,
                    request.as_of,
                ),
            ).fetchone()
            phone_count = conn.execute(
                "SELECT count(DISTINCT customer_id) FROM memory.customer_identities "
                "WHERE namespace_id=%s AND kind='phone' AND value=%s",
                (ns.namespace_id, row[0] if row else ""),
            ).fetchone()
            return {
                "customer_id": state.customer_id,
                "phone": row[0] if row else "",
                "phone_unique": phone_count is not None and phone_count[0] == 1,
                "region": customer[0] if customer else None,
                "count": count[0] if count else 0,
                "channels": dict(
                    conn.execute(
                        "SELECT session_id,channel FROM memory.sessions "
                        "WHERE namespace_id=%s AND customer_id=%s",
                        (ns.namespace_id, state.customer_id),
                    ).fetchall()
                ),
            }
