---- MODULE GeneratedResponseLoss ----

EXTENDS Integers, Sequences, FiniteSets

RECURSIVE Sum_(_)
Sum_(xs_) == IF xs_ = <<>> THEN 0 ELSE Head(xs_) + Sum_(Tail(xs_))

CONSTANTS idempotentCharge

initialStock == 10

quantity == 2

initialBalance == 10000

amount == 1000

reserveKey == "saga-1:reserve"

chargeKey == "saga-1:charge"

noExchange == [operationId |-> "", attempt |-> 0]

noReply == [exchange |-> noExchange, outcome |-> "None"]

noReservation == [operationId |-> "", sku |-> "", quantity |-> 0]

reservedStock == [operationId |-> reserveKey, sku |-> "book", quantity |-> quantity]

faultBudget == 1

VARIABLES status, phase, dispatches, reserveIntent, chargeIntent, worker, attempt, raw, observation, stock, reservation, reserveReceipt, inventoryPc, reserveExchange, reserveOutcome, balance, charges, chargeReceipt, paymentPc, chargeExchange, chargeOutcome, chargeReceiptReplayed, request, response, suppressedExchange, lossesLeft

vars == <<status, phase, dispatches, reserveIntent, chargeIntent, worker, attempt, raw, observation, stock, reservation, reserveReceipt, inventoryPc, reserveExchange, reserveOutcome, balance, charges, chargeReceipt, paymentPc, chargeExchange, chargeOutcome, chargeReceiptReplayed, request, response, suppressedExchange, lossesLeft>>

Init ==
    /\ status = "ABSENT"
    /\ phase = "new"
    /\ dispatches = 0
    /\ reserveIntent = "ABSENT"
    /\ chargeIntent = "ABSENT"
    /\ worker = "idle"
    /\ attempt = noExchange
    /\ raw = noReply
    /\ observation = "None"
    /\ stock = initialStock
    /\ reservation = noReservation
    /\ reserveReceipt = "None"
    /\ inventoryPc = "idle"
    /\ reserveExchange = noExchange
    /\ reserveOutcome = "None"
    /\ balance = initialBalance
    /\ charges = <<>>
    /\ chargeReceipt = "None"
    /\ paymentPc = "idle"
    /\ chargeExchange = noExchange
    /\ chargeOutcome = "None"
    /\ chargeReceiptReplayed = FALSE
    /\ request = noExchange
    /\ response = noReply
    /\ suppressedExchange = noExchange
    /\ lossesLeft = faultBudget

TypeOK ==
    /\ status \in {"ABSENT", "PENDING", "CONFIRMED", "CANCELLED"}
    /\ phase \in {"new", "reserve", "charge", "confirm", "done"}
    /\ dispatches \in Int
    /\ reserveIntent \in {"ABSENT", "READY", "DONE"}
    /\ chargeIntent \in {"ABSENT", "READY", "DONE"}
    /\ worker \in {"idle", "selected", "prepared", "waiting", "received", "known", "timedOut"}
    /\ attempt \in [operationId : {"", "saga-1:reserve", "saga-1:charge"}, attempt : Int]
    /\ raw \in [exchange : [operationId : {"", "saga-1:reserve", "saga-1:charge"}, attempt : Int], outcome : {"None", "Accepted"}]
    /\ observation \in {"None", "Unknown(timeout)", "Known(Accepted)"}
    /\ stock \in Int
    /\ reservation \in [operationId : {"", "saga-1:reserve", "saga-1:charge"}, sku : {"", "book"}, quantity : Int]
    /\ reserveReceipt \in {"None", "Accepted"}
    /\ inventoryPc \in {"idle", "received", "committed", "replayed"}
    /\ reserveExchange \in [operationId : {"", "saga-1:reserve", "saga-1:charge"}, attempt : Int]
    /\ reserveOutcome \in {"None", "Accepted"}
    /\ balance \in Int
    /\ charges \in Seq([effectId : Int, operationId : {"", "saga-1:reserve", "saga-1:charge"}, account : {"alice"}, amount : Int])
    /\ chargeReceipt \in {"None", "Accepted"}
    /\ paymentPc \in {"idle", "received", "committed", "replayed"}
    /\ chargeExchange \in [operationId : {"", "saga-1:reserve", "saga-1:charge"}, attempt : Int]
    /\ chargeOutcome \in {"None", "Accepted"}
    /\ chargeReceiptReplayed \in BOOLEAN
    /\ request \in [operationId : {"", "saga-1:reserve", "saga-1:charge"}, attempt : Int]
    /\ response \in [exchange : [operationId : {"", "saga-1:reserve", "saga-1:charge"}, attempt : Int], outcome : {"None", "Accepted"}]
    /\ suppressedExchange \in [operationId : {"", "saga-1:reserve", "saga-1:charge"}, attempt : Int]
    /\ lossesLeft \in 0..faultBudget

Step_CreateOrder ==
    /\ (phase = "new")
    /\ status' = "PENDING"
    /\ phase' = "reserve"
    /\ reserveIntent' = "READY"
    /\ UNCHANGED <<dispatches, chargeIntent, worker, attempt, raw, observation, stock, reservation, reserveReceipt, inventoryPc, reserveExchange, reserveOutcome, balance, charges, chargeReceipt, paymentPc, chargeExchange, chargeOutcome, chargeReceiptReplayed, request, response, suppressedExchange, lossesLeft>>

Step_SelectIntent ==
    /\ (worker = "idle")
    /\ (dispatches = 0)
    /\ (((phase = "reserve") /\ (reserveIntent = "READY")) \/ ((phase = "charge") /\ (chargeIntent = "READY")))
    /\ worker' = "selected"
    /\ observation' = "None"
    /\ attempt' = [operationId |-> (IF (phase = "reserve") THEN reserveKey ELSE chargeKey), attempt |-> (dispatches + 1)]
    /\ UNCHANGED <<status, phase, dispatches, reserveIntent, chargeIntent, raw, stock, reservation, reserveReceipt, inventoryPc, reserveExchange, reserveOutcome, balance, charges, chargeReceipt, paymentPc, chargeExchange, chargeOutcome, chargeReceiptReplayed, request, response, suppressedExchange, lossesLeft>>

Step_Retry ==
    /\ (worker = "timedOut")
    /\ (observation = "Unknown(timeout)")
    /\ (((phase = "reserve") /\ (reserveIntent = "READY")) \/ ((phase = "charge") /\ (chargeIntent = "READY")))
    /\ worker' = "selected"
    /\ observation' = "None"
    /\ attempt' = [operationId |-> (IF (phase = "reserve") THEN reserveKey ELSE chargeKey), attempt |-> (dispatches + 1)]
    /\ UNCHANGED <<status, phase, dispatches, reserveIntent, chargeIntent, raw, stock, reservation, reserveReceipt, inventoryPc, reserveExchange, reserveOutcome, balance, charges, chargeReceipt, paymentPc, chargeExchange, chargeOutcome, chargeReceiptReplayed, request, response, suppressedExchange, lossesLeft>>

Step_PrepareDispatch ==
    /\ (worker = "selected")
    /\ worker' = "prepared"
    /\ dispatches' = (dispatches + 1)
    /\ UNCHANGED <<status, phase, reserveIntent, chargeIntent, attempt, raw, observation, stock, reservation, reserveReceipt, inventoryPc, reserveExchange, reserveOutcome, balance, charges, chargeReceipt, paymentPc, chargeExchange, chargeOutcome, chargeReceiptReplayed, request, response, suppressedExchange, lossesLeft>>

Step_SendRequest ==
    /\ (worker = "prepared")
    /\ (request = noExchange)
    /\ request' = attempt
    /\ worker' = "waiting"
    /\ UNCHANGED <<status, phase, dispatches, reserveIntent, chargeIntent, attempt, raw, observation, stock, reservation, reserveReceipt, inventoryPc, reserveExchange, reserveOutcome, balance, charges, chargeReceipt, paymentPc, chargeExchange, chargeOutcome, chargeReceiptReplayed, response, suppressedExchange, lossesLeft>>

Step_ReceiveReserve ==
    /\ (request.operationId = reserveKey)
    /\ (inventoryPc = "idle")
    /\ inventoryPc' = "received"
    /\ reserveExchange' = request
    /\ request' = noExchange
    /\ UNCHANGED <<status, phase, dispatches, reserveIntent, chargeIntent, worker, attempt, raw, observation, stock, reservation, reserveReceipt, reserveOutcome, balance, charges, chargeReceipt, paymentPc, chargeExchange, chargeOutcome, chargeReceiptReplayed, response, suppressedExchange, lossesLeft>>

Step_CommitReserve ==
    /\ (inventoryPc = "received")
    /\ (reserveExchange.operationId = reserveKey)
    /\ (reserveReceipt = "None")
    /\ (stock >= quantity)
    /\ stock' = (stock - quantity)
    /\ reservation' = reservedStock
    /\ reserveReceipt' = "Accepted"
    /\ inventoryPc' = "committed"
    /\ reserveOutcome' = "Accepted"
    /\ UNCHANGED <<status, phase, dispatches, reserveIntent, chargeIntent, worker, attempt, raw, observation, reserveExchange, balance, charges, chargeReceipt, paymentPc, chargeExchange, chargeOutcome, chargeReceiptReplayed, request, response, suppressedExchange, lossesLeft>>

Step_ReplayReserve ==
    /\ (inventoryPc = "received")
    /\ (reserveReceipt # "None")
    /\ inventoryPc' = "replayed"
    /\ reserveOutcome' = reserveReceipt
    /\ UNCHANGED <<status, phase, dispatches, reserveIntent, chargeIntent, worker, attempt, raw, observation, stock, reservation, reserveReceipt, reserveExchange, balance, charges, chargeReceipt, paymentPc, chargeExchange, chargeOutcome, chargeReceiptReplayed, request, response, suppressedExchange, lossesLeft>>

Step_SendReserveResponse ==
    /\ ((inventoryPc = "committed") \/ (inventoryPc = "replayed"))
    /\ (response = noReply)
    /\ response' = [exchange |-> reserveExchange, outcome |-> reserveOutcome]
    /\ inventoryPc' = "idle"
    /\ reserveExchange' = noExchange
    /\ reserveOutcome' = "None"
    /\ UNCHANGED <<status, phase, dispatches, reserveIntent, chargeIntent, worker, attempt, raw, observation, stock, reservation, reserveReceipt, balance, charges, chargeReceipt, paymentPc, chargeExchange, chargeOutcome, chargeReceiptReplayed, request, suppressedExchange, lossesLeft>>

Step_ReceiveCharge ==
    /\ (request.operationId = chargeKey)
    /\ (paymentPc = "idle")
    /\ paymentPc' = "received"
    /\ chargeExchange' = request
    /\ request' = noExchange
    /\ UNCHANGED <<status, phase, dispatches, reserveIntent, chargeIntent, worker, attempt, raw, observation, stock, reservation, reserveReceipt, inventoryPc, reserveExchange, reserveOutcome, balance, charges, chargeReceipt, chargeOutcome, chargeReceiptReplayed, response, suppressedExchange, lossesLeft>>

Step_CommitCharge ==
    /\ (paymentPc = "received")
    /\ (chargeExchange.operationId = chargeKey)
    /\ ~((idempotentCharge /\ (chargeReceipt # "None")))
    /\ (balance >= amount)
    /\ balance' = (balance - amount)
    /\ charges' = Append(charges, [effectId |-> (Len(charges) + 1), operationId |-> chargeKey, account |-> "alice", amount |-> amount])
    /\ chargeReceipt' = (IF idempotentCharge THEN "Accepted" ELSE chargeReceipt)
    /\ paymentPc' = "committed"
    /\ chargeOutcome' = "Accepted"
    /\ UNCHANGED <<status, phase, dispatches, reserveIntent, chargeIntent, worker, attempt, raw, observation, stock, reservation, reserveReceipt, inventoryPc, reserveExchange, reserveOutcome, chargeExchange, chargeReceiptReplayed, request, response, suppressedExchange, lossesLeft>>

Step_ReplayCharge ==
    /\ (paymentPc = "received")
    /\ idempotentCharge
    /\ (chargeReceipt # "None")
    /\ paymentPc' = "replayed"
    /\ chargeOutcome' = chargeReceipt
    /\ chargeReceiptReplayed' = TRUE
    /\ UNCHANGED <<status, phase, dispatches, reserveIntent, chargeIntent, worker, attempt, raw, observation, stock, reservation, reserveReceipt, inventoryPc, reserveExchange, reserveOutcome, balance, charges, chargeReceipt, chargeExchange, request, response, suppressedExchange, lossesLeft>>

Step_SendChargeResponse ==
    /\ ((paymentPc = "committed") \/ (paymentPc = "replayed"))
    /\ (response = noReply)
    /\ response' = [exchange |-> chargeExchange, outcome |-> chargeOutcome]
    /\ paymentPc' = "idle"
    /\ chargeExchange' = noExchange
    /\ chargeOutcome' = "None"
    /\ UNCHANGED <<status, phase, dispatches, reserveIntent, chargeIntent, worker, attempt, raw, observation, stock, reservation, reserveReceipt, inventoryPc, reserveExchange, reserveOutcome, balance, charges, chargeReceipt, chargeReceiptReplayed, request, suppressedExchange, lossesLeft>>

Step_DeliverResponse ==
    /\ (worker = "waiting")
    /\ (response # noReply)
    /\ (response.exchange = attempt)
    /\ worker' = "received"
    /\ raw' = response
    /\ response' = noReply
    /\ UNCHANGED <<status, phase, dispatches, reserveIntent, chargeIntent, attempt, observation, stock, reservation, reserveReceipt, inventoryPc, reserveExchange, reserveOutcome, balance, charges, chargeReceipt, paymentPc, chargeExchange, chargeOutcome, chargeReceiptReplayed, request, suppressedExchange, lossesLeft>>

Step_LearnResponse ==
    /\ (worker = "received")
    /\ (raw.exchange = attempt)
    /\ (raw.outcome = "Accepted")
    /\ worker' = "known"
    /\ observation' = "Known(Accepted)"
    /\ raw' = noReply
    /\ UNCHANGED <<status, phase, dispatches, reserveIntent, chargeIntent, attempt, stock, reservation, reserveReceipt, inventoryPc, reserveExchange, reserveOutcome, balance, charges, chargeReceipt, paymentPc, chargeExchange, chargeOutcome, chargeReceiptReplayed, request, response, suppressedExchange, lossesLeft>>

Step_Timeout ==
    /\ (worker = "waiting")
    /\ (suppressedExchange = attempt)
    /\ worker' = "timedOut"
    /\ observation' = "Unknown(timeout)"
    /\ suppressedExchange' = noExchange
    /\ UNCHANGED <<status, phase, dispatches, reserveIntent, chargeIntent, attempt, raw, stock, reservation, reserveReceipt, inventoryPc, reserveExchange, reserveOutcome, balance, charges, chargeReceipt, paymentPc, chargeExchange, chargeOutcome, chargeReceiptReplayed, request, response, lossesLeft>>

Step_SettleResult ==
    /\ (worker = "known")
    /\ (observation = "Known(Accepted)")
    /\ (attempt.operationId = (IF (phase = "reserve") THEN reserveKey ELSE chargeKey))
    /\ phase' = (IF (phase = "reserve") THEN "charge" ELSE "confirm")
    /\ dispatches' = 0
    /\ reserveIntent' = (IF (attempt.operationId = reserveKey) THEN "DONE" ELSE reserveIntent)
    /\ chargeIntent' = (IF (attempt.operationId = reserveKey) THEN "READY" ELSE "DONE")
    /\ worker' = "idle"
    /\ observation' = "None"
    /\ attempt' = noExchange
    /\ UNCHANGED <<status, raw, stock, reservation, reserveReceipt, inventoryPc, reserveExchange, reserveOutcome, balance, charges, chargeReceipt, paymentPc, chargeExchange, chargeOutcome, chargeReceiptReplayed, request, response, suppressedExchange, lossesLeft>>

Step_ConfirmOrder ==
    /\ (phase = "confirm")
    /\ (worker = "idle")
    /\ status' = "CONFIRMED"
    /\ phase' = "done"
    /\ UNCHANGED <<dispatches, reserveIntent, chargeIntent, worker, attempt, raw, observation, stock, reservation, reserveReceipt, inventoryPc, reserveExchange, reserveOutcome, balance, charges, chargeReceipt, paymentPc, chargeExchange, chargeOutcome, chargeReceiptReplayed, request, response, suppressedExchange, lossesLeft>>

Step_TerminalIdle ==
    /\ (status = "CONFIRMED")
    /\ UNCHANGED <<status, phase, dispatches, reserveIntent, chargeIntent, worker, attempt, raw, observation, stock, reservation, reserveReceipt, inventoryPc, reserveExchange, reserveOutcome, balance, charges, chargeReceipt, paymentPc, chargeExchange, chargeOutcome, chargeReceiptReplayed, request, response, suppressedExchange, lossesLeft>>

Step_DropAfterCommitCharge ==
    /\ ((paymentPc = "committed") \/ (paymentPc = "replayed"))
    /\ (response = noReply)
    /\ (paymentPc = "committed")
    /\ (chargeOutcome = "Accepted")
    /\ (suppressedExchange = noExchange)
    /\ (lossesLeft > 0)
    /\ paymentPc' = "idle"
    /\ chargeExchange' = noExchange
    /\ chargeOutcome' = "None"
    /\ suppressedExchange' = chargeExchange
    /\ lossesLeft' = (lossesLeft - 1)
    /\ UNCHANGED <<status, phase, dispatches, reserveIntent, chargeIntent, worker, attempt, raw, observation, stock, reservation, reserveReceipt, inventoryPc, reserveExchange, reserveOutcome, balance, charges, chargeReceipt, chargeReceiptReplayed, request, response>>

Next ==
    \/ Step_CreateOrder
    \/ Step_SelectIntent
    \/ Step_Retry
    \/ Step_PrepareDispatch
    \/ Step_SendRequest
    \/ Step_ReceiveReserve
    \/ Step_CommitReserve
    \/ Step_ReplayReserve
    \/ Step_SendReserveResponse
    \/ Step_ReceiveCharge
    \/ Step_CommitCharge
    \/ Step_ReplayCharge
    \/ Step_SendChargeResponse
    \/ Step_DeliverResponse
    \/ Step_LearnResponse
    \/ Step_Timeout
    \/ Step_SettleResult
    \/ Step_ConfirmOrder
    \/ Step_TerminalIdle
    \/ Step_DropAfterCommitCharge

Spec == Init /\ [][Next]_vars

business == [status |-> status,
             stock |-> stock,
             reservation |-> reservation,
             balance |-> balance,
             charges |-> charges,
             refunded |-> 0]

Check_PaymentConsistency == ((business.status = "CONFIRMED") => (\E idx_ \in DOMAIN business.charges : business.charges[idx_].operationId = chargeKey /\ business.charges[idx_].account = "alice" /\ business.charges[idx_].amount = amount))

Check_InventoryConsistency == ((business.status = "CONFIRMED") => (business.reservation = reservedStock))

Check_NoDoubleCharge == (Cardinality({business.charges[idx_].operationId : idx_ \in DOMAIN business.charges}) = Len(business.charges))

Check_NonNegativeStock == (business.stock >= 0)

Check_CompensationConsistency == ((business.status = "CANCELLED") => ((business.reservation = noReservation) /\ (business.refunded >= Sum_([idx_ \in DOMAIN business.charges |-> business.charges[idx_].amount]))))

Check_NoDoubleRefund == (business.refunded <= Sum_([idx_ \in DOMAIN business.charges |-> business.charges[idx_].amount]))

Check_NonNegativeBalance == (business.balance >= 0)

Check_StockConservation == ((business.stock + business.reservation.quantity) = initialStock)

Check_BalanceConservation == ((business.balance + Sum_([idx_ \in DOMAIN business.charges |-> business.charges[idx_].amount])) = initialBalance)

Unreachable_Recovery == ~(((business.status = "CONFIRMED") /\ (Len(business.charges) = 1) /\ (business.reservation = reservedStock) /\ (business.stock = (initialStock - quantity)) /\ (business.balance = (initialBalance - amount)) /\ (lossesLeft < faultBudget) /\ chargeReceiptReplayed))

====
