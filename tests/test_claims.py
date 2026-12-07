from uuid import uuid4

import pytest


async def test_submit_and_lookup(client):
    response = await client.post("/claims", json={"amount_rupees": 12.34})
    assert response.status_code == 201
    claim = response.json()
    assert claim["amount_rupees"] == "12.34"
    assert (claim["state"], claim["currency"], claim["failure_reason"]) == ("submitted", "INR", None)
    assert (await client.get(f"/claims/{claim['id']}")).json() == claim
    assert (await client.get(f"/claims/{uuid4()}")).status_code == 404


@pytest.mark.parametrize("amount", [0, -1, 1.234, True, "NaN", "92233720368547758.08"])
async def test_bad_amount(client, amount):
    assert (await client.post("/claims", json={"amount_rupees": amount})).status_code == 422


@pytest.mark.parametrize("amount", ["0.01", "92233720368547758.07"])
async def test_exact_rupee_boundaries(client, amount):
    response = await client.post("/claims", json={"amount_rupees": amount})
    assert response.status_code == 201
    assert response.json()["amount_rupees"] == amount


@pytest.mark.parametrize(("literal", "expected"), [
    ("12.50", "12.50"), ('"12.50"', "12.50"), ("92233720368547758.07", "92233720368547758.07"),
    ("12.5000000000000001", None), ("12.50000000000000000000000000000000001", None),
    ("1.25000000000000001e1", None), ("12.5x", None),
])
async def test_original_json_amount(client, literal, expected):
    response = await client.post("/claims", content='{"amount_rupees":' + literal + '}',
                                 headers={"Content-Type": "application/json"})
    if expected is None:
        assert response.status_code == 422
    else:
        assert response.status_code == 201
        assert response.json()["amount_rupees"] == expected
