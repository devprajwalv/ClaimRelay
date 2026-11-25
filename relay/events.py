"""Version one wire contracts shared by producers and receiving services."""
from datetime import UTC, datetime
from typing import Annotated, Literal
from uuid import UUID, uuid4

from pydantic import AwareDatetime, BaseModel, BeforeValidator, ConfigDict, Field, StrictBool, TypeAdapter


class Contract(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class Request(Contract):
    amount_paise: Annotated[int, Field(gt=0, strict=True, le=2**63 - 1)]
    simulate_decline: StrictBool


class Header(Contract):
    event_id: UUID = Field(default_factory=uuid4)
    schema_version: Literal[1] = 1
    timestamp: AwareDatetime = Field(default_factory=lambda: datetime.now(UTC))
    claim_id: UUID
    correlation_id: UUID


class RefundRequested(Header):
    event_type: Literal["refund.requested"] = "refund.requested"
    payload: Request


class Outcome(Contract):
    outcome: Literal["succeeded", "declined"]


class RefundCompleted(Header):
    event_type: Literal["refund.completed"] = "refund.completed"
    payload: Outcome


class Empty(Contract):
    pass


class Reserve(Header):
    event_type: Literal["budget.reserve"] = "budget.reserve"
    payload: Request


class ReservationDecision(Contract):
    accepted: StrictBool


class Reserved(Header):
    event_type: Literal["budget.decided"] = "budget.decided"
    payload: ReservationDecision


class Consume(Header):
    event_type: Literal["budget.consume"] = "budget.consume"
    payload: Empty = Empty()


class Consumed(Header):
    event_type: Literal["budget.consumed"] = "budget.consumed"
    payload: Empty = Empty()


class Release(Header):
    event_type: Literal["budget.release"] = "budget.release"
    payload: Empty = Empty()


class Released(Header):
    event_type: Literal["budget.released"] = "budget.released"
    payload: Empty = Empty()


class TerminalOutcome(Contract):
    outcome: Literal["refunded", "failed"]


class Terminal(Header):
    event_type: Literal["claim.terminal"] = "claim.terminal"
    payload: TerminalOutcome


def require_envelope(value):
    # Producer defaults are convenient when creating events. During delivery every
    # field must already exist, especially the ID used for database deduplication.
    fields = {"event_id", "event_type", "schema_version", "timestamp", "claim_id", "correlation_id", "payload"}
    if not isinstance(value, dict) or fields - value.keys():
        raise ValueError("Incomplete event envelope")
    if type(value["schema_version"]) is not int:
        raise ValueError("schema_version must be an integer")
    return value


wire = TypeAdapter(Annotated[
    RefundRequested | RefundCompleted | Reserve | Reserved | Consume | Consumed | Release | Released | Terminal,
    Field(discriminator="event_type"), BeforeValidator(require_envelope),
])
routes = {
    "refund.requested": "refunds", "refund.completed": "claims",
    "budget.reserve": "budget", "budget.consume": "budget",
    "budget.decided": "claims", "budget.consumed": "claims", "budget.release": "budget",
    "budget.released": "claims", "claim.terminal": "notifications",
}
