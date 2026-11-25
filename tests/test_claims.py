from uuid import uuid4

import pytest


async def test_submit_and_lookup(client):
    response = await client.post("/claims", json={"amount_paise": 12500})
    assert response.status_code == 201
    claim = response.json()
    assert (claim["state"], claim["currency"], claim["failure_reason"]) == ("submitted", "INR", None)
    assert (await client.get(f"/claims/{claim['id']}")).json() == claim
    assert (await client.get(f"/claims/{uuid4()}")).status_code == 404


@pytest.mark.parametrize("amount", [0, -1, 1.5, True, "100", 2**63])
async def test_bad_amount(client, amount):
    assert (await client.post("/claims", json={"amount_paise": amount})).status_code == 422
