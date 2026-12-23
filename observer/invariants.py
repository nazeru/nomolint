from collections import Counter, defaultdict
from dataclasses import dataclass

from common.contracts import Step, operation_id


@dataclass(frozen=True)
class Violation:
    invariant: str
    subject: str
    detail: str


def evaluate(order: dict, inventory: dict, payment: dict) -> list[Violation]:
    """Evaluate safety on HTTP state captured at a controlled, stable point."""
    violations = []
    charges = defaultdict(list)
    reservations = defaultdict(list)
    refunded_by_effect = Counter()
    charged_by_order = Counter()
    refunded_by_order = Counter()
    counts = Counter()

    for effect in payment["charges"]:
        charges[effect["order_id"]].append(effect)
        charged_by_order[effect["order_id"]] += effect["amount"]
        counts[effect["operation_id"]] += 1
    for effect in payment["refunds"]:
        refunded_by_effect[effect["charge_effect_id"]] += effect["amount"]
        refunded_by_order[effect["order_id"]] += effect["amount"]
    for reservation in inventory["reservations"]:
        if reservation["status"] == "ACTIVE":
            reservations[reservation["order_id"]].append(reservation)

    for order_state in order["orders"]:
        identifier = order_state["order_id"]
        saga_id = order_state["saga_id"]
        if order_state["status"] == "CONFIRMED":
            if not any(
                charge["saga_id"] == saga_id
                and charge["operation_id"] == operation_id(saga_id, Step.CHARGE)
                and charge["account_id"] == order_state["account_id"]
                and charge["amount"] == order_state["amount"]
                and not refunded_by_effect[charge["effect_id"]]
                for charge in charges[identifier]
            ):
                violations.append(Violation("INV-01", identifier, "no matching unrefunded charge"))
            if not any(
                reserve["saga_id"] == saga_id
                and reserve["operation_id"] == operation_id(saga_id, Step.RESERVE)
                and reserve["sku"] == order_state["sku"]
                and reserve["quantity"] == order_state["quantity"]
                for reserve in reservations[identifier]
            ):
                violations.append(Violation("INV-02", identifier, "no matching active reservation"))
        if order_state["status"] == "CANCELLED":
            open_charges = any(
                charge["amount"] > refunded_by_effect[charge["effect_id"]]
                for charge in charges[identifier]
            )
            if reservations[identifier] or open_charges:
                violations.append(Violation("INV-05", identifier, "uncompensated reservation or charge"))

    for identifier, count in counts.items():
        if count > 1:
            violations.append(Violation("INV-03", identifier, f"{count} charge effects"))
    for stock in inventory["stock"]:
        if stock["available"] < 0:
            violations.append(Violation("INV-04", stock["sku"], "negative available stock"))
    for identifier, amount in refunded_by_order.items():
        if amount > charged_by_order[identifier]:
            violations.append(Violation("INV-06", identifier, "refunds exceed charges"))
    return sorted(violations, key=lambda violation: (violation.invariant, violation.subject))
