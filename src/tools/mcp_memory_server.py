"""Call Brief and validated event writes through the PostgreSQL memory service."""

from __future__ import annotations

import os
from datetime import UTC, datetime
from pathlib import Path


def create_server():
    from mcp.server import MCPServer

    from src.contracts.context import ContextRead
    from src.contracts.events import MemoryEvent
    from src.memory.call_brief import CallBriefService
    from src.memory.models import IdentityRequest, Namespace
    from src.memory.repository import MemoryRepository

    server = MCPServer("btc-memory")

    @server.tool()
    def memory_ping() -> dict:
        """Report MCP server availability without a database read."""
        return {"server": "btc-memory", "status": "ready"}

    @server.tool()
    def memory_call_brief(
        run_id: str, scenario_id: str, session_id: str, phone: str, as_of: str,
    ) -> dict:
        """Read the current customer's Call Brief from the MEM service."""
        from dotenv import load_dotenv

        from scripts.import_crm_seed import DEFAULT_DSN

        load_dotenv(Path(__file__).resolve().parents[2] / ".env", override=False)
        namespace = Namespace(run_id=run_id, config="full", scenario_id=scenario_id)
        moment = datetime.fromisoformat(as_of)
        if moment.tzinfo is None:
            raise ValueError("as_of must contain a timezone")
        request = ContextRead(
            identity=IdentityRequest(namespace=namespace, phone=phone),
            session_id=session_id, scope_ids=["customer", "need:N1"],
            as_of=moment.astimezone(UTC),
        )
        service = CallBriefService(MemoryRepository(os.environ.get("DATABASE_URL", DEFAULT_DSN)))
        return service.model_view(service.build_call_brief(request))

    @server.tool()
    def memory_write_event(event: dict, identity: dict | None = None) -> dict:
        """Write one validated session/observation/advice/tool/end event.

        A session_open event requires the identity request. Raw FactCommand is
        deliberately unavailable: fact promotion belongs to MemoryPolicy.
        """
        from dotenv import load_dotenv
        from pydantic import ValidationError

        from scripts.import_crm_seed import DEFAULT_DSN
        from src.memory.models import IdentityRequest
        from src.memory.repository import RepositoryError

        load_dotenv(Path(__file__).resolve().parents[2] / ".env", override=False)
        try:
            parsed = MemoryEvent.model_validate(event)
            binding = IdentityRequest.model_validate(identity) if identity is not None else None
            service = MemoryRepository(os.environ.get("DATABASE_URL", DEFAULT_DSN))
            ack = service.write_events([parsed], identity=binding)[0]
            return ack.model_dump(mode="json")
        except (ValidationError, RepositoryError) as exc:
            return {"status": "rejected", "code": (
                str(exc) if isinstance(exc, RepositoryError) else "INVALID_CONTRACT"
            )}

    return server


if __name__ == "__main__":
    create_server().run(transport="stdio")
