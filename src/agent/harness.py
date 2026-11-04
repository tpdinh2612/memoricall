"""Seven-step agent harness skeleton."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, Protocol

from .trace_schema import (
    Claim,
    Latency,
    MemoryWrite,
    Question,
    ToolCallTrace,
    TraceConfig,
    TraceLog,
)


class MemoryStore(Protocol):
    """Minimal memory contract used by the full harness mode."""

    def retrieve(self, context: dict[str, Any]) -> dict[str, Any]: ...

    def remember(self, context: dict[str, Any], response: str) -> list[MemoryWrite]: ...


class ToolInvoker(Protocol):
    """Contract implemented by ``ToolRegistry``."""

    def execute(self, name: str, args: dict[str, Any]) -> dict[str, Any]: ...


@dataclass(frozen=True)
class HarnessConfig:
    """Runtime settings that affect trace behavior."""

    mode: TraceConfig = TraceConfig.FULL
    run_id: str = "run"
    scenario_id: str = "unknown"
    call: str = "call_1"
    customer_input_mode: str | None = None


@dataclass(frozen=True)
class ToolRequest:
    """Planned tool invocation."""

    name: str
    args: dict[str, Any]


class AgentHarness:
    """Orchestrate Perceive → Retrieve → Plan → Act → Observe → Respond → Remember.

    The class is deliberately dependency-injected. Teams can override the individual
    methods or provide planner/response functions without changing trace generation.
    ``baseline_no_memory`` skips both memory operations; all other steps still run.
    """

    def __init__(
        self,
        *,
        config: HarnessConfig,
        memory: MemoryStore | None = None,
        tools: ToolInvoker | None = None,
        planner: Callable[[str, dict[str, Any], dict[str, Any]], list[ToolRequest]] | None = None,
        responder: Callable[[str, dict[str, Any], list[dict[str, Any]]], str] | None = None,
        latency_factory: Callable[[], Latency] | None = None,
        knowledge=None,
        grounded_responder=None,
    ) -> None:
        self.config = config
        self.knowledge = knowledge
        self.grounded_responder = grounded_responder
        self.last_knowledge_output = None
        self.memory = memory
        self.tools = tools
        self.planner = planner or (lambda _text, _context, _memory: [])
        self.responder = responder or (
            lambda _text, _context, observations: (
                observations[-1].get("message", "") if observations else ""
            )
        )
        self.latency_factory = latency_factory or (lambda: Latency(ttft_ms=0, total_ms=0))

    def perceive(self, customer_text: str) -> dict[str, Any]:
        """Normalize one customer input into a deterministic perception object."""

        if not isinstance(customer_text, str):
            raise TypeError("customer_text must be a string")
        return {"customer_text": customer_text}

    def retrieve(self, perception: dict[str, Any]) -> dict[str, Any]:
        """Retrieve memory, or return an empty context in baseline mode."""

        if self.config.mode == TraceConfig.BASELINE_NO_MEMORY:
            return {}
        if self.memory is None:
            return {}
        return self.memory.retrieve(perception)

    def plan(
        self, customer_text: str, context: dict[str, Any], memory: dict[str, Any]
    ) -> list[ToolRequest]:
        """Create validated tool requests for the current turn."""

        return self.planner(customer_text, context, memory)

    def act(self, requests: list[ToolRequest]) -> list[ToolCallTrace]:
        """Execute planned tools and record both arguments and results."""

        calls: list[ToolCallTrace] = []
        for request in requests:
            result: Any
            if self.tools is None:
                result = {"error": "tool_registry_not_configured"}
            else:
                result = self.tools.execute(request.name, request.args)
            calls.append(ToolCallTrace(name=request.name, args=request.args, result=result))
        return calls

    def observe(self, calls: list[ToolCallTrace]) -> list[dict[str, Any]]:
        """Convert tool traces into response-ready observations."""

        return [call.result for call in calls if isinstance(call.result, dict)]

    def respond(
        self, customer_text: str, context: dict[str, Any], observations: list[dict[str, Any]]
    ) -> str:
        """Generate the final agent response through the injected responder."""

        return self.responder(customer_text, context, observations)

    def remember(self, perception: dict[str, Any], response: str) -> list[MemoryWrite]:
        """Persist the turn only in full mode."""

        if self.config.mode == TraceConfig.BASELINE_NO_MEMORY or self.memory is None:
            return []
        return self.memory.remember(perception, response)

    def run_turn(
        self,
        *,
        turn: int,
        customer_text: str,
        questions: list[Question] | None = None,
        claims: list[Claim] | None = None,
    ) -> TraceLog:
        """Run one complete turn and return a schema-valid trace record."""

        if self.knowledge is not None:
            return self._knowledge_turn(
                turn=turn, customer_text=customer_text, questions=questions, claims=claims
            )

        perception = self.perceive(customer_text)
        memory = self.retrieve(perception)
        requests = self.plan(customer_text, perception, memory)
        calls = self.act(requests)
        response = self.respond(customer_text, {**perception, **memory}, self.observe(calls))
        writes = self.remember(perception, response)
        return TraceLog(
            run_id=self.config.run_id,
            config=self.config.mode,
            scenario_id=self.config.scenario_id,
            call=self.config.call,
            turn=turn,
            customer_text=customer_text,
            agent_text=response,
            questions=questions or [],
            claims=claims or [],
            tool_calls=calls,
            latency=self.latency_factory(),
            facts_used=sorted(memory.keys()),
            memory_writes=writes,
            customer_input_mode=self.config.customer_input_mode,
        )

    def run_evidence_turn(self, *, turn: int, customer_text: str, order_id=None, catalog_sku=None):
        """Explicit evidence-only integration output; never a fabricated agent answer."""
        from time import monotonic

        if self.knowledge is None:
            raise RuntimeError("KNOWLEDGE_NOT_CONFIGURED")
        started = monotonic()
        perception = self.perceive(customer_text)
        prepared = self.knowledge.prepare(customer_text, order_id=order_id, catalog_sku=catalog_sku)
        memory = self.knowledge.safe_memory(self.retrieve(perception))
        context = {"customer_text": customer_text, "knowledge": prepared["result"].model_view()}
        requests = self.plan(customer_text, context, memory)
        observations = [self.knowledge.execute(prepared, r.name, r.args) for r in requests]
        from .knowledge_responder import GroundedResponder

        responder = self.grounded_responder or GroundedResponder()
        generation_offset_ms = round((monotonic() - started) * 1000)
        answer = responder.generate(prepared, observations, memory)
        sidecar = prepared["sidecar"]
        sidecar.update(
            run_id=self.config.run_id,
            scenario_id=self.config.scenario_id,
            call=self.config.call,
            turn=turn,
            config=self.config.mode.value,
            answer_mode=answer["mode"],
            response_status=answer["status"],
            provider_ttft_ms=answer.get("ttft_ms"),
            ttft_ms=(
                generation_offset_ms + answer["ttft_ms"]
                if answer.get("ttft_ms") is not None
                else None
            ),
            total_ms=round((monotonic() - started) * 1000),
        )
        output = {
            "prepared": prepared,
            "observations": observations,
            "answer": answer,
            "memory": memory,
            "perception": perception,
        }
        self.last_knowledge_output = output
        return output

    def _knowledge_turn(self, *, turn, customer_text, questions, claims):
        from .knowledge_responder import KnowledgeTurnIncomplete

        output = self.run_evidence_turn(turn=turn, customer_text=customer_text)
        answer = output["answer"]
        if answer["mode"] != "llm_generated":
            raise KnowledgeTurnIncomplete(answer["status"])
        writes = self.remember(output["perception"], answer["text"])
        # Local canonical tool receipts stay in the existing registry/harness
        # seam. Public knowledge sidecar never contains raw tool args/results.
        return TraceLog(
            run_id=self.config.run_id,
            config=self.config.mode,
            scenario_id=self.config.scenario_id,
            call=self.config.call,
            turn=turn,
            customer_text=customer_text,
            agent_text=answer["text"],
            questions=questions or [],
            claims=claims or [],
            tool_calls=[ToolCallTrace(**x) for x in output["prepared"].get("_local_calls", [])],
            latency=Latency(
                ttft_ms=output["prepared"]["sidecar"]["ttft_ms"],
                total_ms=output["prepared"]["sidecar"]["total_ms"],
            ),
            facts_used=sorted(output["memory"]),
            memory_writes=writes,
            customer_input_mode=self.config.customer_input_mode,
        )
