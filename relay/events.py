"""Version one wire contracts shared by producers and receiving services."""
from datetime import UTC, datetime
from typing import Annotated, Literal
from uuid import UUID, uuid4

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, StrictBool, TypeAdapter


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


wire = TypeAdapter(Annotated[RefundRequested | RefundCompleted, Field(discriminator="event_type")])
routes = {"refund.requested": "refunds", "refund.completed": "claims"}
