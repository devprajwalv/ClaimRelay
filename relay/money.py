"""INR amounts use exact decimals with two fractional digits."""
from decimal import Decimal
from typing import Annotated

from pydantic import AfterValidator, BeforeValidator, Field


def exact_input(value):
    if isinstance(value, float) and abs(value) >= 2**46:
        raise ValueError("Send large fractional amounts as decimal strings to preserve precision")
    return value


def two_places(value: Decimal) -> Decimal:
    amount = value.quantize(Decimal("0.01"))
    if amount != value:
        raise ValueError("Use at most two decimal places")
    return amount


Rupees = Annotated[
    Decimal,
    Field(gt=0, le=Decimal("92233720368547758.07"), max_digits=19, decimal_places=2,
          examples=["12.50"]),
    BeforeValidator(exact_input), AfterValidator(two_places),
]
