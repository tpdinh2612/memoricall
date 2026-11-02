"""Seven-step agent harness skeleton."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable, Protocol

from .trace_schema import (
    Claim,
    Latency,
    MemoryWrite,
    Question,
    TraceConfig,
    ToolCallTrace,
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
    ) -> None:
        self.config = config
        self.memory = memory
        self.tools = tools
        self.planner = planner or (lambda _text, _context, _memory: [])
        self.responder = responder or (
            lambda _text, _context, observations: observations[-1].get("message", "")
            if observations
            else ""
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

    def plan(self, customer_text: str, context: dict[str, Any], memory: dict[str, Any]) -> list[ToolRequest]:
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

    def remember(
        self, perception: dict[str, Any], response: str
    ) -> list[MemoryWrite]:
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
