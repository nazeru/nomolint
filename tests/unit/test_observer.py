from copy import deepcopy

import pytest

from observer.invariants import evaluate

ORDER = {"order_id": "o", "saga_id": "s", "status": "CONFIRMED", "sku": "book",
         "quantity": 2, "account_id": "alice", "amount": 1000}
RESERVE = {"order_id": "o", "saga_id": "s", "operation_id": "s:reserve", "status": "ACTIVE",
           "sku": "book", "quantity": 2}
CHARGE = {"order_id": "o", "saga_id": "s", "operation_id": "s:charge", "effect_id": 1,
          "account_id": "alice", "amount": 1000}


def snapshot():
    return deepcopy({
        "order": {"orders": [ORDER]},
        "inventory": {"stock": [{"sku": "book", "available": 3}], "reservations": [RESERVE]},
        "payment": {"charges": [CHARGE], "refunds": []},
    })


@pytest.mark.parametrize(("change", "expected"), [
    ("correct", []),
    ("wrong_amount", ["INV-01"]),
    ("wrong_quantity", ["INV-02"]),
    ("second_charge", ["INV-03"]),
    ("negative_stock", ["INV-04"]),
    ("cancelled", ["INV-05"]),
    ("over_refunded", ["INV-01", "INV-06"]),
    ("wrong_operation", ["INV-01"]),
    ("compensating", []),
])
def test_independent_safety_rules(change, expected):
    state = snapshot()
    if change == "wrong_amount":
        state["payment"]["charges"][0]["amount"] -= 1
    elif change == "wrong_quantity":
        state["inventory"]["reservations"][0]["quantity"] -= 1
    elif change == "second_charge":
        state["payment"]["charges"].append({**CHARGE, "effect_id": 2})
    elif change == "negative_stock":
        state["inventory"]["stock"][0]["available"] = -1
    elif change == "cancelled":
        state["order"]["orders"][0]["status"] = "CANCELLED"
    elif change == "over_refunded":
        state["payment"]["refunds"].append({"order_id": "o", "charge_effect_id": 1, "amount": 1001})
    elif change == "wrong_operation":
        state["payment"]["charges"][0]["operation_id"] = "s:unexpected"
    elif change == "compensating":
        state["order"]["orders"][0]["status"] = "COMPENSATING"
    assert [item.invariant for item in evaluate(**state)] == expected
