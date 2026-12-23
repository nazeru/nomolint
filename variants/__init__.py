from dataclasses import dataclass
from typing import Literal


@dataclass(frozen=True)
class Policy:
    recovery: Literal["outbox", "direct", "reconcile"] = "outbox"
    dispatch: Literal["retry", "once", "premature_done"] = "retry"
    idempotent_charge: bool = True
    atomic_creation: bool = True
    assume_timeout_failed: bool = False
    refund_on_rejection: bool = True


VARIANTS = {
    "V0": Policy(),
    "V1": Policy(recovery="direct"),
    "V2": Policy(dispatch="once"),
    "V3": Policy(idempotent_charge=False),
    "V4": Policy(atomic_creation=False),
    "V5": Policy(dispatch="premature_done"),
    "V6": Policy(assume_timeout_failed=True),
    "V7": Policy(refund_on_rejection=False),
    "V8": Policy(),
    "V9": Policy(recovery="reconcile"),
}
