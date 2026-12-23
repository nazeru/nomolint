----------------------------- MODULE OrderBusiness -----------------------------
EXTENDS Integers, FiniteSets

CONSTANTS Orders, Products, Accounts, Request, InitialStock, InitialBalance

ASSUME /\ IsFiniteSet(Orders)
       /\ IsFiniteSet(Products)
       /\ IsFiniteSet(Accounts)
       /\ Request \in [Orders -> [sku: Products, quantity: Nat \ {0},
                                 account: Accounts, amount: Nat \ {0},
                                 rejectConfirmation: BOOLEAN]]
       /\ InitialStock \in [Products -> Nat]
       /\ InitialBalance \in [Accounts -> Nat]

VARIABLES phase, stock, balance, reserved, charges, refunds

vars == <<phase, stock, balance, reserved, charges, refunds>>

Pending == {"reserve", "charge", "confirm"}
Compensating == {"refund", "release", "cancel"}
InProgress == Pending \cup Compensating
Terminal == {"CONFIRMED", "CANCELLED"}

Init ==
    /\ phase = [o \in Orders |-> "new"]
    /\ stock = InitialStock
    /\ balance = InitialBalance
    /\ reserved = {}
    /\ charges = [o \in Orders |-> 0]
    /\ refunds = [o \in Orders |-> 0]

CreateOrder(o) ==
    /\ phase[o] = "new"
    /\ phase' = [phase EXCEPT ![o] = "reserve"]
    /\ UNCHANGED <<stock, balance, reserved, charges, refunds>>

ReserveStock(o) ==
    LET r == Request[o] IN
    /\ phase[o] = "reserve"
    /\ IF stock[r.sku] >= r.quantity
       THEN /\ stock' = [stock EXCEPT ![r.sku] = @ - r.quantity]
            /\ reserved' = reserved \cup {o}
            /\ phase' = [phase EXCEPT ![o] = "charge"]
       ELSE /\ phase' = [phase EXCEPT ![o] = "cancel"]
            /\ UNCHANGED <<stock, reserved>>
    /\ UNCHANGED <<balance, charges, refunds>>

ChargePayment(o) ==
    LET r == Request[o] IN
    /\ phase[o] = "charge"
    /\ IF balance[r.account] >= r.amount
       THEN /\ balance' = [balance EXCEPT ![r.account] = @ - r.amount]
            /\ charges' = [charges EXCEPT ![o] = @ + 1]
            /\ phase' = [phase EXCEPT ![o] = "confirm"]
       ELSE /\ phase' = [phase EXCEPT ![o] = "release"]
            /\ UNCHANGED <<balance, charges>>
    /\ UNCHANGED <<stock, reserved, refunds>>

ConfirmOrder(o) ==
    /\ phase[o] = "confirm"
    /\ phase' = [phase EXCEPT ![o] =
                    IF Request[o].rejectConfirmation THEN "refund" ELSE "CONFIRMED"]
    /\ UNCHANGED <<stock, balance, reserved, charges, refunds>>

RefundPayment(o) ==
    LET r == Request[o]
        outstanding == charges[o] - refunds[o]
    IN
    /\ phase[o] = "refund"
    /\ balance' = [balance EXCEPT ![r.account] = @ + outstanding * r.amount]
    /\ refunds' = [refunds EXCEPT ![o] = @ + outstanding]
    /\ phase' = [phase EXCEPT ![o] = "release"]
    /\ UNCHANGED <<stock, reserved, charges>>

ReleaseStock(o) ==
    LET r == Request[o] IN
    /\ phase[o] = "release"
    /\ o \in reserved
    /\ stock' = [stock EXCEPT ![r.sku] = @ + r.quantity]
    /\ reserved' = reserved \ {o}
    /\ phase' = [phase EXCEPT ![o] = "cancel"]
    /\ UNCHANGED <<balance, charges, refunds>>

CancelOrder(o) ==
    /\ phase[o] = "cancel"
    /\ phase' = [phase EXCEPT ![o] = "CANCELLED"]
    /\ UNCHANGED <<stock, balance, reserved, charges, refunds>>

Advance(o) ==
    \/ ReserveStock(o)
    \/ ChargePayment(o)
    \/ ConfirmOrder(o)
    \/ RefundPayment(o)
    \/ ReleaseStock(o)
    \/ CancelOrder(o)

\* Allow idle states with no active orders and keep TLC deadlock checking enabled.
Idle ==
    /\ \A o \in Orders : phase[o] \notin InProgress
    /\ UNCHANGED vars

Next == Idle \/ (\E o \in Orders : CreateOrder(o) \/ Advance(o))

Spec == Init /\ [][Next]_vars /\ (\A o \in Orders : WF_vars(Advance(o)))

TypeOK ==
    /\ phase \in [Orders -> ({"new"} \cup InProgress \cup Terminal)]
    /\ stock \in [Products -> Int]
    /\ balance \in [Accounts -> Int]
    /\ reserved \subseteq Orders
    /\ charges \in [Orders -> Nat]
    /\ refunds \in [Orders -> Nat]

PhaseConsistency ==
    \A o \in Orders :
        /\ (phase[o] \in {"charge", "confirm", "refund", "release"} =>
            o \in reserved)
        /\ (phase[o] \in {"confirm", "refund"} =>
            charges[o] = 1 /\ refunds[o] = 0)

PaymentConsistency == \* INV-01
    \A o \in Orders : phase[o] = "CONFIRMED" => charges[o] > refunds[o]

InventoryConsistency == \* INV-02
    \A o \in Orders : phase[o] = "CONFIRMED" => o \in reserved

NoDoubleCharge == \* INV-03
    \A o \in Orders : charges[o] <= 1

NonNegativeStock == \* INV-04
    \A sku \in Products : stock[sku] >= 0

CompensationConsistency == \* INV-05
    \A o \in Orders : phase[o] = "CANCELLED" =>
        /\ o \notin reserved
        /\ refunds[o] >= charges[o]

NoDoubleRefund == \* INV-06
    \A o \in Orders : refunds[o] <= charges[o]

NonNegativeBalance ==
    \A account \in Accounts : balance[account] >= 0

RECURSIVE Sum(_, _)
Sum(domain, values) ==
    IF domain = {} THEN 0
    ELSE LET o == CHOOSE member \in domain : TRUE
         IN values[o] + Sum(domain \ {o}, values)

StockConservation ==
    \A sku \in Products :
        LET held == {o \in reserved : Request[o].sku = sku}
        IN stock[sku] + Sum(held, [o \in Orders |-> Request[o].quantity])
           = InitialStock[sku]

BalanceConservation ==
    \A account \in Accounts :
        LET paid == {o \in Orders : Request[o].account = account}
            net == [o \in Orders |-> (charges[o] - refunds[o]) * Request[o].amount]
        IN balance[account] + Sum(paid, net) = InitialBalance[account]

EventualCompletion == \* LIVE-01
    \A o \in Orders : (phase[o] \in InProgress) ~> (phase[o] \in Terminal)

=============================================================================
