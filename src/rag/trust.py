"""Private server-issued context attestations, outside knowledge/1.0 JSON API.

This is an in-process trusted-host boundary, not authentication for arbitrary
Python code. Only the broker obtains the service key. The worker independently
checks signature, request binding and TTL; the service consumes tokens once.
"""

import hashlib
import hmac
import json
from time import time

from src.rag.config import digest
from src.rag.models import CorpusError

FIELDS = frozenset({"order_created_on", "received_on", "sku_refs"})


def issue(key, request, fields, sources):
    payload = {
        "request_hash": digest(request.model_dump(mode="json")),
        "fields": sorted(fields),
        "sources": sources,
        "issued_at": time(),
    }
    body = json.dumps(payload, sort_keys=True, separators=(",", ":"))
    return {"body": body, "mac": hmac.new(key, body.encode(), hashlib.sha256).hexdigest()}


def verify(key, request, token):
    try:
        if not isinstance(token, dict) or set(token) != {"body", "mac"}:
            raise ValueError
        body, mac = token["body"], token["mac"]
        if not isinstance(body, str) or len(body) > 16000 or not isinstance(mac, str):
            raise ValueError
        if not hmac.compare_digest(hmac.new(key, body.encode(), hashlib.sha256).hexdigest(), mac):
            raise ValueError
        payload = json.loads(body)
        fields = frozenset(payload["fields"])
        if not fields <= FIELDS or set(payload["sources"]) != fields:
            raise ValueError
        if not 0 <= time() - payload["issued_at"] <= 90:
            raise ValueError
        if payload["request_hash"] != digest(request.model_dump(mode="json")):
            raise ValueError
        from src.tools.session import source_fingerprint

        for field, source in payload["sources"].items():
            if (
                not isinstance(source, dict)
                or source.get("tool")
                not in (
                    {"order.status", "catalog.search"} if field == "sku_refs" else {"order.status"}
                )
                or source.get("backend_hash") != source_fingerprint()
            ):
                raise ValueError
        for field in FIELDS:
            if getattr(request, field) and field not in fields:
                raise ValueError
        return fields
    except (TypeError, ValueError, KeyError, OverflowError, AttributeError):
        raise CorpusError("SERVICE_CONTEXT_INVALID") from None
