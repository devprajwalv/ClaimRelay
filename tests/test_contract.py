from uuid import uuid4

import pytest
from pydantic import ValidationError

from relay.events import Release, wire


@pytest.mark.parametrize("field", ["event_id", "event_type", "schema_version", "timestamp",
                                   "claim_id", "correlation_id", "payload"])
def test_incomplete_wire_envelopes_are_invalid(field):
    body = Release(claim_id=uuid4(), correlation_id=uuid4()).model_dump(mode="json")
    del body[field]
    with pytest.raises(ValidationError):
        wire.validate_python(body)


@pytest.mark.parametrize("kind", ["budget.reserve", "refund.requested"])
def test_legacy_amount_keeps_value_and_identity(kind):
    from relay.events import Request, Reserve

    body = Reserve(claim_id=uuid4(), correlation_id=uuid4(),
                   payload=Request(amount_rupees="12.34", simulate_decline=False)).model_dump(mode="json")
    body.update(event_type=kind, schema_version=1, payload={"amount_paise": 1234, "simulate_decline": False})
    event = wire.validate_python(body)
    assert str(event.event_id) == body["event_id"]
    assert event.model_dump(mode="json")["payload"]["amount_rupees"] == "12.34"
    with pytest.raises(ValidationError):
        wire.validate_python({**body, "schema_version": 2})
