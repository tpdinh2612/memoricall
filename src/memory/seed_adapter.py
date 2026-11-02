"""Fail-closed conversion of the original BTC seed; no inferred profile facts."""

from __future__ import annotations

import hashlib
import json
from datetime import date
from pathlib import Path
from uuid import NAMESPACE_URL, uuid5

from pydantic import BaseModel, ConfigDict, Field

from src.memory.models import (
    Channel,
    Customer,
    IdentityMapping,
    Outcome,
    Phone,
    Region,
    SeedSource,
    Session,
)


class SeedSession(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, hide_input_in_errors=True)
    session_id: str
    date: str
    channel: Channel
    outcome: Outcome
    summary: str


class SeedCustomer(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, hide_input_in_errors=True)
    customer_id: str
    name: str
    honorific: str
    phone: Phone
    zalo_id: str | None
    fb_id: str | None
    region: Region
    orders: list[dict]
    sessions: list[SeedSession] = Field(default_factory=list)
    shared_phone_with: str | None = None


class SeedFile(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, hide_input_in_errors=True)
    customers: list[SeedCustomer]
    notes: str | None = None


class SeedBundle(BaseModel):
    customers: list[Customer]
    identities: list[IdentityMapping]
    sessions: list[Session]
    sha256: str

    def counts(self) -> dict[str, int]:
        return {
            "customers": len(self.customers),
            "identities": len(self.identities),
            "sessions": len(self.sessions),
            "facts": 0,
        }


def load_seed(path: Path) -> SeedBundle:
    content = path.read_bytes()
    seed = SeedFile.model_validate_json(content)
    digest = hashlib.sha256(content).hexdigest()
    customers, identities, sessions = [], [], []
    seen_customers, seen_sessions = set(), set()
    for item in seed.customers:
        if item.customer_id in seen_customers:
            raise ValueError("duplicate customer_id in seed")
        seen_customers.add(item.customer_id)
        source = SeedSource(
            file=path.name, record_ref=f"customers/{item.customer_id}", sha256=digest
        )
        customers.append(
            Customer(
                customer_id=item.customer_id,
                name=item.name,
                honorific=item.honorific,
                region=item.region,
                source=source,
            )
        )
        for kind in ("phone", "zalo_id", "fb_id"):
            value = getattr(item, kind)
            if value is None:
                continue
            identity_id = str(
                uuid5(
                    NAMESPACE_URL, json.dumps([item.customer_id, kind, value], ensure_ascii=False)
                )
            )
            identities.append(
                IdentityMapping(
                    identity_id=identity_id,
                    customer_id=item.customer_id,
                    kind=kind,
                    value=value,
                    source=source,
                )
            )
        for old in item.sessions:
            if old.session_id in seen_sessions:
                raise ValueError("duplicate session_id in seed")
            seen_sessions.add(old.session_id)
            session_source = source.model_copy(
                update={"record_ref": f"customers/{item.customer_id}/sessions/{old.session_id}"}
            )
            sessions.append(
                Session(
                    session_id=old.session_id,
                    customer_id=item.customer_id,
                    call_date=date.fromisoformat(old.date),
                    channel=old.channel,
                    status="closed",
                    summary=old.summary,
                    outcome=old.outcome,
                    source=session_source,
                )
            )
    return SeedBundle(customers=customers, identities=identities, sessions=sessions, sha256=digest)
