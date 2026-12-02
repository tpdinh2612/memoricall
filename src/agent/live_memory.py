"""Bridge live web calls to the existing versioned Memory repository."""

from __future__ import annotations

from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

import psycopg

from src.contracts.context import ContextRead
from src.contracts.conversation import Observation
from src.contracts.events import MemoryEvent, SessionEnd, SessionOpen, TurnObservation
from src.memory.database import SeedStore
from src.memory.models import CustomerSource, IdentityRequest, Namespace, Session
from src.memory.repository import MemoryRepository, RepositoryError


LIVE_NAMESPACE = Namespace(run_id="btc-live-demo-v1", config="full", scenario_id="all")


class LiveMemory:
    def __init__(self, dsn: str, phone: str, call_id: str,
                 call_date: date | None = None, channel: str = "chat"):
        self.dsn, self.phone, self.call_id = dsn, phone, call_id
        self.call_date, self.channel = call_date, channel
        self.repo = MemoryRepository(dsn)
        self.identity = IdentityRequest(namespace=LIVE_NAMESPACE, phone=phone)

    def _event_time(self, minute: int = 0) -> datetime:
        zone = ZoneInfo("Asia/Ho_Chi_Minh")
        now = datetime.now(zone)
        if self.call_date is None or self.call_date == now.date():
            return now
        return datetime.combine(self.call_date, time(9, 0), tzinfo=zone) + timedelta(minutes=minute)

    def _ensure_open(self):
        # A namespace may be created before the bulk fixture is imported.
        with psycopg.connect(self.dsn) as conn:
            conn.execute("INSERT INTO memory.namespaces VALUES (%s,%s,%s,%s) ON CONFLICT DO NOTHING",
                         (LIVE_NAMESPACE.namespace_id, LIVE_NAMESPACE.run_id,
                          LIVE_NAMESPACE.config, LIVE_NAMESPACE.scenario_id))
        try:
            return self.repo.get_working_state(LIVE_NAMESPACE, self.call_id)
        except RepositoryError as exc:
            if str(exc) != "SESSION_NOT_FOUND":
                raise
        now = self._event_time()
        resolved = SeedStore(self.dsn).resolve(self.identity)
        session = Session(session_id=self.call_id, customer_id=resolved.customer_id,
                          channel=("hotline" if self.channel == "voice" else "web_chat"),
                          call_date=self.call_date or now.date(), started_at=now,
                          status="open", source=CustomerSource(session_id=self.call_id,
                                                               turn_id="open"))
        event = MemoryEvent(namespace=LIVE_NAMESPACE, event_id=f"{self.call_id}:open",
                            session_id=self.call_id, turn_id="open", turn_index=0,
                            occurred_at=now, expected_revision=0,
                            payload=SessionOpen(session=session, call="call_1"))
        try:
            self.repo.open_session(event, self.identity)
        except RepositoryError as exc:
            # A concurrent first turn may already have opened this call.
            if str(exc) != "CONSTRAINT_CONFLICT":
                raise
        return self.repo.get_working_state(LIVE_NAMESPACE, self.call_id)

    def read(self) -> tuple[dict, list[dict]]:
        self._ensure_open()
        packet = self.repo.read_context(ContextRead(
            identity=self.identity, session_id=self.call_id, scope_ids=["customer"],
            as_of=self._event_time(1439), limit=5))
        working = packet.working.model_dump(mode="json")
        episodes = [{"date": e.call_date.isoformat(), "summary": e.summary[:800]}
                    for e in packet.episodes]
        return working, episodes

    def observe(self, turn: int, text: str, intent: str, input_mode: str) -> dict:
        state = self._ensure_open()
        if state.last_turn_index >= turn:
            return state.model_dump(mode="json")
        now = max(self._event_time(turn), state.last_event_at)
        turn_id = f"turn-{turn}"
        event = MemoryEvent(namespace=LIVE_NAMESPACE, event_id=f"{self.call_id}:{turn_id}",
                            session_id=self.call_id, turn_id=turn_id, turn_index=turn,
                            occurred_at=now, expected_revision=state.revision,
                            payload=TurnObservation(observation=Observation(
                                turn_id=turn_id, turn_index=turn,
                                input_mode="asr_transcript" if input_mode == "audio" else "chat_teencode",
                                normalized_text_redacted=text[:4000], intent=intent,
                                candidate_facts=[])))
        self.repo.update_working_state(event)
        return self.repo.get_working_state(LIVE_NAMESPACE, self.call_id).model_dump(mode="json")

    def close(self) -> dict | None:
        try:
            state = self.repo.get_working_state(LIVE_NAMESPACE, self.call_id)
        except RepositoryError as exc:
            if str(exc) == "SESSION_NOT_FOUND":
                return None
            raise
        if state.status != "open":
            return state.model_dump(mode="json")
        if state.last_turn_index < 1:
            return state.model_dump(mode="json")
        now = max(self._event_time(state.last_turn_index + 1), state.last_event_at)
        turn_id = f"turn-{state.last_turn_index}"
        summary = ("Khách hỏi: " + (state.normalized_text_redacted or "[không rõ]")[:650]
                   + "; ý định cuối: " + (state.current_intent or "other"))[:800]
        event = MemoryEvent(namespace=LIVE_NAMESPACE, event_id=f"{self.call_id}:end",
                            session_id=self.call_id, turn_id=turn_id,
                            turn_index=state.last_turn_index, occurred_at=now,
                            expected_revision=state.revision,
                            payload=SessionEnd(summary=summary, outcome="khac"))
        self.repo.finalize_episode(event)
        return self.repo.get_working_state(LIVE_NAMESPACE, self.call_id).model_dump(mode="json")
