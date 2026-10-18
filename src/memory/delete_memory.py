"""Namespace-local conversation-memory erasure for a trusted service caller.

CRM identity is retained. This is not account deletion, transport authorization,
or erasure of upstream immutable BTC files/backups/business orders.
"""

import psycopg
from psycopg.types.json import Jsonb

from src.contracts.services import DeleteMemoryAck, DeleteMemoryRequest
from src.memory.repository import MemoryRepository, RepositoryError, validated


def delete_memory(repository: MemoryRepository, request: DeleteMemoryRequest) -> DeleteMemoryAck:
    request = validated(request)
    nid = request.identity.namespace.namespace_id
    try:
        with psycopg.connect(repository.dsn) as conn:
            conn.execute("SET LOCAL lock_timeout='5s'")
            conn.execute("SET LOCAL statement_timeout='10s'")
            if not conn.execute(
                "SELECT namespace_id FROM memory.namespaces WHERE namespace_id=%s FOR UPDATE",
                (nid,),
            ).fetchone():
                raise RepositoryError("NAMESPACE_NOT_FOUND")
            identity = repository._resolve(conn, request.identity)
            if identity.status != "resolved":
                raise RepositoryError("IDENTITY_UNRESOLVED")
            cid = identity.customer_id
            previous = conn.execute(
                "SELECT customer_id,effective_at,counts FROM memory.memory_deletions "
                "WHERE namespace_id=%s AND request_id=%s",
                (nid, request.request_id),
            ).fetchone()
            if previous:
                if previous[0] != cid or previous[1] != request.effective_at:
                    raise RepositoryError("DELETE_REQUEST_CONFLICT")
                return DeleteMemoryAck(
                    request_id=request.request_id, status="duplicate", counts=previous[2]
                )
            latest = conn.execute(
                "SELECT max(t) FROM ("
                "SELECT observed_at AS t FROM memory.facts "
                "WHERE namespace_id=%s AND customer_id=%s "
                "UNION ALL SELECT (w.payload->>'last_event_at')::timestamptz "
                "FROM memory.working_states w "
                "JOIN memory.sessions s USING(namespace_id,session_id) "
                "WHERE s.namespace_id=%s AND s.customer_id=%s "
                "UNION ALL SELECT effective_at FROM memory.memory_deletions "
                "WHERE namespace_id=%s AND customer_id=%s) times",
                (nid, cid, nid, cid, nid, cid),
            ).fetchone()
            if latest and latest[0] is not None and request.effective_at < latest[0]:
                raise RepositoryError("DELETE_TIME_BEFORE_MEMORY")
            sessions = [
                r[0]
                for r in conn.execute(
                    "SELECT session_id FROM memory.sessions "
                    "WHERE namespace_id=%s AND customer_id=%s",
                    (nid, cid),
                ).fetchall()
            ]
            receipts = [
                r[0]
                for r in conn.execute(
                    "SELECT event_id FROM memory.write_audit "
                    "WHERE namespace_id=%s AND payload->>'session_id'=ANY(%s)",
                    (nid, sessions),
                ).fetchall()
            ]
            counts = {"sessions": len(sessions), "event_receipts": len(receipts)}
            counts["facts"] = conn.execute(
                "DELETE FROM memory.facts WHERE namespace_id=%s AND customer_id=%s", (nid, cid)
            ).rowcount
            # ON DELETE CASCADE removes working/episodes and policy receipts/audit respectively.
            conn.execute(
                "DELETE FROM memory.sessions WHERE namespace_id=%s AND session_id=ANY(%s)",
                (nid, sessions),
            )
            conn.execute(
                "DELETE FROM memory.event_receipts WHERE namespace_id=%s AND event_id=ANY(%s)",
                (nid, receipts),
            )
            conn.execute(
                "INSERT INTO memory.memory_deletions VALUES (%s,%s,%s,%s,%s)",
                (nid, request.request_id, cid, request.effective_at, Jsonb(counts)),
            )
            return DeleteMemoryAck(request_id=request.request_id, status="applied", counts=counts)
    except psycopg.Error:
        raise RepositoryError("DELETE_TRANSACTION_FAILED") from None
