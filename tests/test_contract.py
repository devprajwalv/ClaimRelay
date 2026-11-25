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
