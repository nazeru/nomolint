---------------------------- MODULE OrderExecution ----------------------------
EXTENDS Integers, Sequences, FiniteSets

CONSTANTS IdempotentCharge, ResponseLossBudget, InitialStock, Quantity,
          InitialBalance, Amount

\* Scope: the stock check, even the second debit, and confirmation can succeed.
ASSUME /\ IdempotentCharge \in BOOLEAN
       /\ ResponseLossBudget \in 0..1
       /\ Quantity \in 1..InitialStock
       /\ Amount \in 1..InitialBalance
       /\ InitialBalance >= 2 * Amount

VARIABLES order, outbox, stock, reservation, balance, charges, receipts,
          worker, remote, request, response, suppressedExchange, lossesLeft,
          chargeReceiptReplayed

vars == <<order, outbox, stock, reservation, balance, charges, receipts,
          worker, remote, request, response, suppressedExchange, lossesLeft,
          chargeReceiptReplayed>>

ReserveKey == "saga-1:reserve"
ChargeKey == "saga-1:charge"
RemotePhases == {"reserve", "charge"}
Keys == {ReserveKey, ChargeKey}
Key(phase) == IF phase = "reserve" THEN ReserveKey ELSE ChargeKey

Exchange(key, attempt) == [operationId |-> key, attempt |-> attempt]
NoExchange == Exchange("", 0)
Reply(exchange, outcome) == [exchange |-> exchange, outcome |-> outcome]
NoReply == Reply(NoExchange, "None")
IdleWorker == [pc |-> "idle", exchange |-> NoExchange, raw |-> NoReply,
               observation |-> "None"]
IdleRemote == [pc |-> "idle", exchange |-> NoExchange, outcome |-> "None"]
NoReservation == [operationId |-> "", sku |-> "", quantity |-> 0]
ReservedStock == [operationId |-> ReserveKey, sku |-> "book", quantity |-> Quantity]

Init ==
    /\ order = [status |-> "ABSENT", phase |-> "new", dispatches |-> 0]
    /\ outbox = [key \in Keys |-> "ABSENT"]
    /\ stock = InitialStock
    /\ reservation = NoReservation
    /\ balance = InitialBalance
    /\ charges = <<>>
    /\ receipts = [key \in Keys |-> "None"]
    /\ worker = IdleWorker
    /\ remote = IdleRemote
    /\ request = NoExchange
    /\ response = NoReply
    /\ suppressedExchange = NoExchange
    /\ lossesLeft = ResponseLossBudget
    /\ chargeReceiptReplayed = FALSE

CreateOrder ==
    /\ order.phase = "new"
    /\ order' = [order EXCEPT !.status = "PENDING", !.phase = "reserve"]
    /\ outbox' = [outbox EXCEPT ![ReserveKey] = "READY"]
    /\ UNCHANGED <<stock, reservation, balance, charges, receipts, worker,
                   remote, request, response, suppressedExchange, lossesLeft,
                   chargeReceiptReplayed>>

ReadyIntent ==
    /\ order.phase \in RemotePhases
    /\ outbox[Key(order.phase)] = "READY"

SelectedAttempt ==
    [IdleWorker EXCEPT !.pc = "selected",
                       !.exchange = Exchange(Key(order.phase), order.dispatches + 1)]

SelectIntent ==
    /\ worker.pc = "idle"
    /\ order.dispatches = 0
    /\ ReadyIntent
    /\ worker' = SelectedAttempt
    /\ UNCHANGED <<order, outbox, stock, reservation, balance, charges, receipts,
                   remote, request, response, suppressedExchange, lossesLeft,
                   chargeReceiptReplayed>>

Retry ==
    /\ worker.pc = "timedOut"
    /\ worker.observation = "Unknown(timeout)"
    /\ ReadyIntent
    /\ worker' = SelectedAttempt
    /\ UNCHANGED <<order, outbox, stock, reservation, balance, charges, receipts,
                   remote, request, response, suppressedExchange, lossesLeft,
                   chargeReceiptReplayed>>

PrepareDispatch ==
    /\ worker.pc = "selected"
    /\ order' = [order EXCEPT !.dispatches = @ + 1]
    /\ worker' = [worker EXCEPT !.pc = "prepared"]
    /\ UNCHANGED <<outbox, stock, reservation, balance, charges, receipts,
                   remote, request, response, suppressedExchange, lossesLeft,
                   chargeReceiptReplayed>>

SendRequest ==
    /\ worker.pc = "prepared"
    /\ request = NoExchange
    /\ request' = worker.exchange
    /\ worker' = [worker EXCEPT !.pc = "waiting"]
    /\ UNCHANGED <<order, outbox, stock, reservation, balance, charges, receipts,
                   remote, response, suppressedExchange, lossesLeft, chargeReceiptReplayed>>

ReceiveRequest ==
    /\ request # NoExchange
    /\ remote.pc = "idle"
    /\ remote' = [IdleRemote EXCEPT !.pc = "received", !.exchange = request]
    /\ request' = NoExchange
    /\ UNCHANGED <<order, outbox, stock, reservation, balance, charges, receipts,
                   worker, response, suppressedExchange, lossesLeft, chargeReceiptReplayed>>

UsesReceipt(key) == key = ReserveKey \/ IdempotentCharge
HasReceipt(key) == UsesReceipt(key) /\ receipts[key] # "None"

NewResult == [remote EXCEPT !.pc = "committed", !.outcome = "Accepted"]

CommitReserve ==
    /\ remote.pc = "received"
    /\ remote.exchange.operationId = ReserveKey
    /\ ~HasReceipt(ReserveKey)
    /\ stock >= Quantity
    /\ stock' = stock - Quantity
    /\ reservation' = ReservedStock
    /\ receipts' = [receipts EXCEPT ![ReserveKey] = "Accepted"]
    /\ remote' = NewResult
    /\ UNCHANGED <<order, outbox, balance, charges, worker, request, response,
                   suppressedExchange, lossesLeft, chargeReceiptReplayed>>

CommitCharge ==
    /\ remote.pc = "received"
    /\ remote.exchange.operationId = ChargeKey
    /\ ~HasReceipt(ChargeKey)
    /\ balance >= Amount
    /\ balance' = balance - Amount
    /\ charges' = Append(charges, [effectId |-> Len(charges) + 1,
                                   operationId |-> ChargeKey, account |-> "alice",
                                   amount |-> Amount])
    /\ receipts' = IF UsesReceipt(ChargeKey)
                   THEN [receipts EXCEPT ![ChargeKey] = "Accepted"]
                   ELSE receipts
    /\ remote' = NewResult
    /\ UNCHANGED <<order, outbox, stock, reservation, worker, request, response,
                   suppressedExchange, lossesLeft, chargeReceiptReplayed>>

ReplayReceipt ==
    /\ remote.pc = "received"
    /\ LET key == remote.exchange.operationId IN
        /\ HasReceipt(key)
        /\ remote' = [remote EXCEPT !.pc = "replayed", !.outcome = receipts[key]]
        /\ chargeReceiptReplayed' = (chargeReceiptReplayed \/ key = ChargeKey)
    /\ UNCHANGED <<order, outbox, stock, reservation, balance, charges, receipts,
                   worker, request, response, suppressedExchange, lossesLeft>>

\* F2 suppresses a new successful P1 reply before it enters the response channel.
DropResponse ==
    /\ lossesLeft > 0
    /\ remote.pc = "committed"
    /\ remote.exchange.operationId = ChargeKey
    /\ remote.outcome = "Accepted"
    /\ lossesLeft' = lossesLeft - 1
    /\ suppressedExchange' = remote.exchange
    /\ remote' = IdleRemote
    /\ UNCHANGED <<order, outbox, stock, reservation, balance, charges, receipts,
                   worker, request, response, chargeReceiptReplayed>>

SendResponse ==
    /\ remote.pc \in {"committed", "replayed"}
    /\ response = NoReply
    /\ response' = Reply(remote.exchange, remote.outcome)
    /\ remote' = IdleRemote
    /\ UNCHANGED <<order, outbox, stock, reservation, balance, charges, receipts,
                   worker, request, suppressedExchange, lossesLeft, chargeReceiptReplayed>>

DeliverResponse ==
    /\ worker.pc = "waiting"
    /\ response # NoReply
    /\ response.exchange = worker.exchange
    /\ worker' = [worker EXCEPT !.pc = "received", !.raw = response]
    /\ response' = NoReply
    /\ UNCHANGED <<order, outbox, stock, reservation, balance, charges, receipts,
                   remote, request, suppressedExchange, lossesLeft, chargeReceiptReplayed>>

LearnResponse ==
    /\ worker.pc = "received"
    /\ worker.raw.exchange = worker.exchange
    /\ worker.raw.outcome = "Accepted"
    /\ worker' = [worker EXCEPT !.pc = "known", !.observation = "Known(Accepted)",
                                 !.raw = NoReply]
    /\ UNCHANGED <<order, outbox, stock, reservation, balance, charges, receipts,
                   remote, request, response, suppressedExchange, lossesLeft,
                   chargeReceiptReplayed>>

Timeout ==
    /\ worker.pc = "waiting"
    /\ suppressedExchange = worker.exchange
    /\ worker' = [worker EXCEPT !.pc = "timedOut", !.observation = "Unknown(timeout)"]
    /\ suppressedExchange' = NoExchange
    /\ UNCHANGED <<order, outbox, stock, reservation, balance, charges, receipts,
                   remote, request, response, lossesLeft, chargeReceiptReplayed>>

SettleResult ==
    /\ worker.pc = "known"
    /\ worker.observation = "Known(Accepted)"
    /\ worker.exchange.operationId = Key(order.phase)
    /\ order' = [order EXCEPT !.phase = IF @ = "reserve" THEN "charge" ELSE "confirm",
                              !.dispatches = 0]
    /\ LET doneKey == worker.exchange.operationId IN
        outbox' = IF doneKey = ReserveKey
                  THEN [outbox EXCEPT ![ReserveKey] = "DONE", ![ChargeKey] = "READY"]
                  ELSE [outbox EXCEPT ![ChargeKey] = "DONE"]
    /\ worker' = IdleWorker
    /\ UNCHANGED <<stock, reservation, balance, charges, receipts, remote,
                   request, response, suppressedExchange, lossesLeft, chargeReceiptReplayed>>

ConfirmOrder ==
    /\ order.phase = "confirm"
    /\ worker.pc = "idle"
    /\ order' = [order EXCEPT !.status = "CONFIRMED", !.phase = "done"]
    /\ UNCHANGED <<outbox, stock, reservation, balance, charges, receipts, worker,
                   remote, request, response, suppressedExchange, lossesLeft,
                   chargeReceiptReplayed>>

TerminalIdle == order.status = "CONFIRMED" /\ UNCHANGED vars

Next ==
    \/ CreateOrder \/ SelectIntent \/ Retry \/ PrepareDispatch \/ SendRequest
    \/ ReceiveRequest \/ CommitReserve \/ CommitCharge \/ ReplayReceipt
    \/ DropResponse \/ SendResponse \/ DeliverResponse \/ LearnResponse
    \/ Timeout \/ SettleResult \/ ConfirmOrder \/ TerminalIdle

Spec == Init /\ [][Next]_vars

ExchangeType == [operationId : Keys, attempt : 1..(1 + ResponseLossBudget)]
ExchangeSlot == ExchangeType \cup {NoExchange}
ReplySlot == [exchange : ExchangeType, outcome : {"Accepted"}] \cup {NoReply}
TypeOK ==
    /\ order \in [status : {"ABSENT", "PENDING", "CONFIRMED"},
                  phase : {"new", "reserve", "charge", "confirm", "done"},
                  dispatches : 0..(1 + ResponseLossBudget)]
    /\ outbox \in [Keys -> {"ABSENT", "READY", "DONE"}]
    /\ stock \in Int
    /\ reservation \in [operationId : {"", ReserveKey}, sku : {"", "book"}, quantity : Nat]
    /\ balance \in Int
    /\ charges \in Seq([effectId : Nat, operationId : Keys, account : {"alice"},
                        amount : Nat])
    /\ receipts \in [Keys -> {"None", "Accepted"}]
    /\ worker \in [pc : {"idle", "selected", "prepared", "waiting", "received", "known", "timedOut"},
                   exchange : ExchangeSlot, raw : ReplySlot,
                   observation : {"None", "Known(Accepted)", "Unknown(timeout)"}]
    /\ remote \in [pc : {"idle", "received", "committed", "replayed"},
                   exchange : ExchangeSlot, outcome : {"None", "Accepted"}]
    /\ request \in ExchangeSlot
    /\ response \in ReplySlot
    /\ suppressedExchange \in ExchangeSlot
    /\ lossesLeft \in 0..ResponseLossBudget
    /\ chargeReceiptReplayed \in BOOLEAN

\* Business projection uses published Order status and actual service effects.
Business == [status |-> order.status, stock |-> stock, reservation |-> reservation,
             balance |-> balance, charges |-> charges, refunded |-> 0]

ChargeCount(key) == Cardinality({i \in DOMAIN Business.charges :
                                  Business.charges[i].operationId = key})

RECURSIVE TotalCharged(_)
TotalCharged(entries) ==
    IF entries = <<>> THEN 0 ELSE Head(entries).amount + TotalCharged(Tail(entries))

PaymentConsistency == \* INV-01, all charges remain unrefunded in this scope
    Business.status = "CONFIRMED" =>
        \E i \in DOMAIN Business.charges :
            /\ Business.charges[i].operationId = ChargeKey
            /\ Business.charges[i].account = "alice"
            /\ Business.charges[i].amount = Amount

InventoryConsistency == \* INV-02
    Business.status = "CONFIRMED" => Business.reservation = ReservedStock

NoDoubleCharge == \* INV-03
    \A key \in Keys : ChargeCount(key) <= 1

NonNegativeStock == Business.stock >= 0 \* INV-04

CompensationConsistency == \* INV-05, unreachable cancellation in this scope
    Business.status = "CANCELLED" =>
        /\ Business.reservation = NoReservation
        /\ Business.refunded >= TotalCharged(Business.charges)

NoDoubleRefund == Business.refunded <= TotalCharged(Business.charges) \* INV-06
NonNegativeBalance == Business.balance >= 0
StockConservation == Business.stock + Business.reservation.quantity = InitialStock
BalanceConservation == Business.balance + TotalCharged(Business.charges) = InitialBalance

ConfirmedWithOneCharge ==
    /\ Business.status = "CONFIRMED"
    /\ Len(Business.charges) = 1
    /\ Business.reservation = ReservedStock
    /\ Business.stock = InitialStock - Quantity
    /\ Business.balance = InitialBalance - Amount

\* A violation of either negation is a reachability witness in the same Spec.
ConfirmationUnreachable == ~ConfirmedWithOneCharge
RecoveredConfirmationUnreachable ==
    ~(/\ ConfirmedWithOneCharge
      /\ lossesLeft < ResponseLossBudget
      /\ chargeReceiptReplayed)

=============================================================================
