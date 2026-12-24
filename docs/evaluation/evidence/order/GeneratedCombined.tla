---- MODULE GeneratedCombined ----

EXTENDS Integers, Sequences, FiniteSets

RECURSIVE Sum_(_)
Sum_(xs_) == IF xs_ = <<>> THEN 0 ELSE Head(xs_) + Sum_(Tail(xs_))

CONSTANTS initialStock, initialBalance, rejectConfirmation, idempotentCharge, assumeTimeoutFailed, refundOnRejection, atomicCreation, claimOnce

quantity == 2

amount == 1000

reserveKey == "saga-1:reserve"

chargeKey == "saga-1:charge"

noExchange == [operationId |-> "", attempt |-> 0, generation |-> 0]

noReply == [exchange |-> noExchange, outcome |-> "None"]

noReservation == [operationId |-> "", sku |-> "", quantity |-> 0]

reservedStock == [operationId |-> reserveKey, sku |-> "book", quantity |-> quantity]

refundKey == "saga-1:refund"

releaseKey == "saga-1:release"

requestBudget == 2

faultBudget == 1

crashBudget == 1

VARIABLES status, phase, dispatches, reserveIntent, chargeIntent, worker, attempt, raw, observation, stock, reservation, reserveReceipt, inventoryPc, reserveExchange, reserveOutcome, balance, charges, chargeReceipt, paymentPc, chargeExchange, chargeOutcome, chargeReceiptReplayed, request, response, suppressedExchange, reason, refunds, releaseOperationId, refundIntent, refundReceipt, refundExchange, refundOutcome, releaseIntent, releaseReceipt, releaseExchange, releaseOutcome, requestsLeft, lossesLeft, crashesLeft, runningOrder, generationOrder, armedCreateOrder

vars == <<status, phase, dispatches, reserveIntent, chargeIntent, worker, attempt, raw, observation, stock, reservation, reserveReceipt, inventoryPc, reserveExchange, reserveOutcome, balance, charges, chargeReceipt, paymentPc, chargeExchange, chargeOutcome, chargeReceiptReplayed, request, response, suppressedExchange, reason, refunds, releaseOperationId, refundIntent, refundReceipt, refundExchange, refundOutcome, releaseIntent, releaseReceipt, releaseExchange, releaseOutcome, requestsLeft, lossesLeft, crashesLeft, runningOrder, generationOrder, armedCreateOrder>>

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
    /\ reason = "None"
    /\ refunds = <<>>
    /\ releaseOperationId = ""
    /\ refundIntent = "ABSENT"
    /\ refundReceipt = "None"
    /\ refundExchange = noExchange
    /\ refundOutcome = "None"
    /\ releaseIntent = "ABSENT"
    /\ releaseReceipt = "None"
    /\ releaseExchange = noExchange
    /\ releaseOutcome = "None"
    /\ requestsLeft = requestBudget
    /\ lossesLeft = faultBudget
    /\ crashesLeft = crashBudget
    /\ runningOrder = TRUE
    /\ generationOrder = 0
    /\ armedCreateOrder = FALSE

TypeOK ==
    /\ status \in {"ABSENT", "PENDING", "COMPENSATING", "CONFIRMED", "CANCELLED"}
    /\ phase \in {"new", "reserve", "charge", "confirm", "refund", "release", "cancel", "done"}
    /\ dispatches \in Int
    /\ reserveIntent \in {"ABSENT", "READY", "CLAIMED", "DONE"}
    /\ chargeIntent \in {"ABSENT", "READY", "CLAIMED", "DONE"}
    /\ worker \in {"idle", "writingIntent", "selected", "prepared", "waiting", "received", "known", "timedOut", "syntheticRejected"}
    /\ attempt \in [operationId : {"", "saga-1:reserve", "saga-1:charge", "saga-1:refund", "saga-1:release"}, attempt : Int, generation : Int]
    /\ raw \in [exchange : [operationId : {"", "saga-1:reserve", "saga-1:charge", "saga-1:refund", "saga-1:release"}, attempt : Int, generation : Int], outcome : {"None", "Accepted", "Rejected"}]
    /\ observation \in {"None", "Unknown(timeout)", "Known(Accepted)", "Known(Rejected)"}
    /\ stock \in Int
    /\ reservation \in [operationId : {"", "saga-1:reserve", "saga-1:charge", "saga-1:refund", "saga-1:release"}, sku : {"", "book"}, quantity : Int]
    /\ reserveReceipt \in {"None", "Accepted", "Rejected"}
    /\ inventoryPc \in {"idle", "received", "committed", "replayed", "refundCommitted", "releaseCommitted"}
    /\ reserveExchange \in [operationId : {"", "saga-1:reserve", "saga-1:charge", "saga-1:refund", "saga-1:release"}, attempt : Int, generation : Int]
    /\ reserveOutcome \in {"None", "Accepted", "Rejected"}
    /\ balance \in Int
    /\ charges \in Seq([effectId : Int, operationId : {"", "saga-1:reserve", "saga-1:charge", "saga-1:refund", "saga-1:release"}, account : {"alice"}, amount : Int])
    /\ chargeReceipt \in {"None", "Accepted", "Rejected"}
    /\ paymentPc \in {"idle", "received", "committed", "replayed", "refundCommitted", "releaseCommitted"}
    /\ chargeExchange \in [operationId : {"", "saga-1:reserve", "saga-1:charge", "saga-1:refund", "saga-1:release"}, attempt : Int, generation : Int]
    /\ chargeOutcome \in {"None", "Accepted", "Rejected"}
    /\ chargeReceiptReplayed \in BOOLEAN
    /\ request \in [operationId : {"", "saga-1:reserve", "saga-1:charge", "saga-1:refund", "saga-1:release"}, attempt : Int, generation : Int]
    /\ response \in [exchange : [operationId : {"", "saga-1:reserve", "saga-1:charge", "saga-1:refund", "saga-1:release"}, attempt : Int, generation : Int], outcome : {"None", "Accepted", "Rejected"}]
    /\ suppressedExchange \in [operationId : {"", "saga-1:reserve", "saga-1:charge", "saga-1:refund", "saga-1:release"}, attempt : Int, generation : Int]
    /\ reason \in {"None", "insufficient_stock", "insufficient_funds", "confirmation_rejected", "assumed_timeout"}
    /\ refunds \in Seq([effectId : Int, operationId : {"", "saga-1:reserve", "saga-1:charge", "saga-1:refund", "saga-1:release"}, chargeEffectId : Int, account : {"alice"}, amount : Int])
    /\ releaseOperationId \in {"", "saga-1:reserve", "saga-1:charge", "saga-1:refund", "saga-1:release"}
    /\ refundIntent \in {"ABSENT", "READY", "CLAIMED", "DONE"}
    /\ refundReceipt \in {"None", "Accepted", "Rejected"}
    /\ refundExchange \in [operationId : {"", "saga-1:reserve", "saga-1:charge", "saga-1:refund", "saga-1:release"}, attempt : Int, generation : Int]
    /\ refundOutcome \in {"None", "Accepted", "Rejected"}
    /\ releaseIntent \in {"ABSENT", "READY", "CLAIMED", "DONE"}
    /\ releaseReceipt \in {"None", "Accepted", "Rejected"}
    /\ releaseExchange \in [operationId : {"", "saga-1:reserve", "saga-1:charge", "saga-1:refund", "saga-1:release"}, attempt : Int, generation : Int]
    /\ releaseOutcome \in {"None", "Accepted", "Rejected"}
    /\ requestsLeft \in 0..requestBudget
    /\ lossesLeft \in 0..faultBudget
    /\ crashesLeft \in 0..crashBudget
    /\ runningOrder \in BOOLEAN
    /\ generationOrder \in 0..crashBudget
    /\ armedCreateOrder \in BOOLEAN

Step_CreateOrder ==
    /\ runningOrder
    /\ atomicCreation
    /\ (phase = "new")
    /\ status' = "PENDING"
    /\ phase' = "reserve"
    /\ reserveIntent' = "READY"
    /\ armedCreateOrder' = TRUE
    /\ UNCHANGED <<dispatches, chargeIntent, worker, attempt, raw, observation, stock, reservation, reserveReceipt, inventoryPc, reserveExchange, reserveOutcome, balance, charges, chargeReceipt, paymentPc, chargeExchange, chargeOutcome, chargeReceiptReplayed, request, response, suppressedExchange, reason, refunds, releaseOperationId, refundIntent, refundReceipt, refundExchange, refundOutcome, releaseIntent, releaseReceipt, releaseExchange, releaseOutcome, requestsLeft, lossesLeft, crashesLeft, runningOrder, generationOrder>>

Step_CreateWithoutIntent ==
    /\ runningOrder
    /\ ~(atomicCreation)
    /\ (phase = "new")
    /\ status' = "PENDING"
    /\ phase' = "reserve"
    /\ worker' = "writingIntent"
    /\ armedCreateOrder' = FALSE
    /\ UNCHANGED <<dispatches, reserveIntent, chargeIntent, attempt, raw, observation, stock, reservation, reserveReceipt, inventoryPc, reserveExchange, reserveOutcome, balance, charges, chargeReceipt, paymentPc, chargeExchange, chargeOutcome, chargeReceiptReplayed, request, response, suppressedExchange, reason, refunds, releaseOperationId, refundIntent, refundReceipt, refundExchange, refundOutcome, releaseIntent, releaseReceipt, releaseExchange, releaseOutcome, requestsLeft, lossesLeft, crashesLeft, runningOrder, generationOrder>>

Step_PersistIntent ==
    /\ runningOrder
    /\ (worker = "writingIntent")
    /\ reserveIntent' = "READY"
    /\ worker' = "idle"
    /\ armedCreateOrder' = FALSE
    /\ UNCHANGED <<status, phase, dispatches, chargeIntent, attempt, raw, observation, stock, reservation, reserveReceipt, inventoryPc, reserveExchange, reserveOutcome, balance, charges, chargeReceipt, paymentPc, chargeExchange, chargeOutcome, chargeReceiptReplayed, request, response, suppressedExchange, reason, refunds, releaseOperationId, refundIntent, refundReceipt, refundExchange, refundOutcome, releaseIntent, releaseReceipt, releaseExchange, releaseOutcome, requestsLeft, lossesLeft, crashesLeft, runningOrder, generationOrder>>

Step_SelectIntent ==
    /\ runningOrder
    /\ (worker = "idle")
    /\ (dispatches = 0)
    /\ (((phase = "reserve") /\ (reserveIntent = "READY")) \/ ((phase = "charge") /\ (chargeIntent = "READY")) \/ ((phase = "refund") /\ (refundIntent = "READY")) \/ ((phase = "release") /\ (releaseIntent = "READY")))
    /\ worker' = "selected"
    /\ observation' = "None"
    /\ attempt' = [operationId |-> (IF (phase = "reserve") THEN reserveKey ELSE (IF (phase = "charge") THEN chargeKey ELSE (IF (phase = "refund") THEN refundKey ELSE releaseKey))), attempt |-> (dispatches + 1), generation |-> generationOrder]
    /\ armedCreateOrder' = FALSE
    /\ UNCHANGED <<status, phase, dispatches, reserveIntent, chargeIntent, raw, stock, reservation, reserveReceipt, inventoryPc, reserveExchange, reserveOutcome, balance, charges, chargeReceipt, paymentPc, chargeExchange, chargeOutcome, chargeReceiptReplayed, request, response, suppressedExchange, reason, refunds, releaseOperationId, refundIntent, refundReceipt, refundExchange, refundOutcome, releaseIntent, releaseReceipt, releaseExchange, releaseOutcome, requestsLeft, lossesLeft, crashesLeft, runningOrder, generationOrder>>

Step_Retry ==
    /\ runningOrder
    /\ (((worker = "idle") /\ (dispatches > 0)) \/ ((worker = "timedOut") /\ (observation = "Unknown(timeout)") /\ ~((assumeTimeoutFailed /\ ((phase = "reserve") \/ (phase = "charge"))))))
    /\ (((phase = "reserve") /\ (reserveIntent = "READY")) \/ ((phase = "charge") /\ (chargeIntent = "READY")) \/ ((phase = "refund") /\ (refundIntent = "READY")) \/ ((phase = "release") /\ (releaseIntent = "READY")))
    /\ worker' = "selected"
    /\ observation' = "None"
    /\ attempt' = [operationId |-> (IF (phase = "reserve") THEN reserveKey ELSE (IF (phase = "charge") THEN chargeKey ELSE (IF (phase = "refund") THEN refundKey ELSE releaseKey))), attempt |-> (dispatches + 1), generation |-> generationOrder]
    /\ armedCreateOrder' = FALSE
    /\ UNCHANGED <<status, phase, dispatches, reserveIntent, chargeIntent, raw, stock, reservation, reserveReceipt, inventoryPc, reserveExchange, reserveOutcome, balance, charges, chargeReceipt, paymentPc, chargeExchange, chargeOutcome, chargeReceiptReplayed, request, response, suppressedExchange, reason, refunds, releaseOperationId, refundIntent, refundReceipt, refundExchange, refundOutcome, releaseIntent, releaseReceipt, releaseExchange, releaseOutcome, requestsLeft, lossesLeft, crashesLeft, runningOrder, generationOrder>>

Step_PrepareDispatch ==
    /\ runningOrder
    /\ (worker = "selected")
    /\ worker' = "prepared"
    /\ dispatches' = (dispatches + 1)
    /\ reserveIntent' = (IF (claimOnce /\ (phase = "reserve")) THEN "CLAIMED" ELSE reserveIntent)
    /\ chargeIntent' = (IF (claimOnce /\ (phase = "charge")) THEN "CLAIMED" ELSE chargeIntent)
    /\ refundIntent' = (IF (claimOnce /\ (phase = "refund")) THEN "CLAIMED" ELSE refundIntent)
    /\ releaseIntent' = (IF (claimOnce /\ (phase = "release")) THEN "CLAIMED" ELSE releaseIntent)
    /\ armedCreateOrder' = FALSE
    /\ UNCHANGED <<status, phase, attempt, raw, observation, stock, reservation, reserveReceipt, inventoryPc, reserveExchange, reserveOutcome, balance, charges, chargeReceipt, paymentPc, chargeExchange, chargeOutcome, chargeReceiptReplayed, request, response, suppressedExchange, reason, refunds, releaseOperationId, refundReceipt, refundExchange, refundOutcome, releaseReceipt, releaseExchange, releaseOutcome, requestsLeft, lossesLeft, crashesLeft, runningOrder, generationOrder>>

Step_SendRequest ==
    /\ runningOrder
    /\ (worker = "prepared")
    /\ (request = noExchange)
    /\ request' = attempt
    /\ worker' = "waiting"
    /\ armedCreateOrder' = FALSE
    /\ UNCHANGED <<status, phase, dispatches, reserveIntent, chargeIntent, attempt, raw, observation, stock, reservation, reserveReceipt, inventoryPc, reserveExchange, reserveOutcome, balance, charges, chargeReceipt, paymentPc, chargeExchange, chargeOutcome, chargeReceiptReplayed, response, suppressedExchange, reason, refunds, releaseOperationId, refundIntent, refundReceipt, refundExchange, refundOutcome, releaseIntent, releaseReceipt, releaseExchange, releaseOutcome, requestsLeft, lossesLeft, crashesLeft, runningOrder, generationOrder>>

Step_ReceiveReserve ==
    /\ (request.operationId = reserveKey)
    /\ (inventoryPc = "idle")
    /\ inventoryPc' = "received"
    /\ reserveExchange' = request
    /\ request' = noExchange
    /\ UNCHANGED <<status, phase, dispatches, reserveIntent, chargeIntent, worker, attempt, raw, observation, stock, reservation, reserveReceipt, reserveOutcome, balance, charges, chargeReceipt, paymentPc, chargeExchange, chargeOutcome, chargeReceiptReplayed, response, suppressedExchange, reason, refunds, releaseOperationId, refundIntent, refundReceipt, refundExchange, refundOutcome, releaseIntent, releaseReceipt, releaseExchange, releaseOutcome, requestsLeft, lossesLeft, crashesLeft, runningOrder, generationOrder, armedCreateOrder>>

Step_CommitReserve ==
    /\ (inventoryPc = "received")
    /\ (reserveExchange.operationId = reserveKey)
    /\ (reserveReceipt = "None")
    /\ stock' = (IF (stock >= quantity) THEN (stock - quantity) ELSE stock)
    /\ reservation' = (IF (stock >= quantity) THEN reservedStock ELSE reservation)
    /\ reserveReceipt' = (IF (stock >= quantity) THEN "Accepted" ELSE "Rejected")
    /\ inventoryPc' = "committed"
    /\ reserveOutcome' = (IF (stock >= quantity) THEN "Accepted" ELSE "Rejected")
    /\ UNCHANGED <<status, phase, dispatches, reserveIntent, chargeIntent, worker, attempt, raw, observation, reserveExchange, balance, charges, chargeReceipt, paymentPc, chargeExchange, chargeOutcome, chargeReceiptReplayed, request, response, suppressedExchange, reason, refunds, releaseOperationId, refundIntent, refundReceipt, refundExchange, refundOutcome, releaseIntent, releaseReceipt, releaseExchange, releaseOutcome, requestsLeft, lossesLeft, crashesLeft, runningOrder, generationOrder, armedCreateOrder>>

Step_ReplayReserve ==
    /\ (inventoryPc = "received")
    /\ (reserveReceipt # "None")
    /\ (reserveExchange.operationId = reserveKey)
    /\ inventoryPc' = "replayed"
    /\ reserveOutcome' = reserveReceipt
    /\ UNCHANGED <<status, phase, dispatches, reserveIntent, chargeIntent, worker, attempt, raw, observation, stock, reservation, reserveReceipt, reserveExchange, balance, charges, chargeReceipt, paymentPc, chargeExchange, chargeOutcome, chargeReceiptReplayed, request, response, suppressedExchange, reason, refunds, releaseOperationId, refundIntent, refundReceipt, refundExchange, refundOutcome, releaseIntent, releaseReceipt, releaseExchange, releaseOutcome, requestsLeft, lossesLeft, crashesLeft, runningOrder, generationOrder, armedCreateOrder>>

Step_SendReserveResponse ==
    /\ ((inventoryPc = "committed") \/ (inventoryPc = "replayed"))
    /\ (response = noReply)
    /\ (reserveExchange.operationId = reserveKey)
    /\ response' = [exchange |-> reserveExchange, outcome |-> reserveOutcome]
    /\ inventoryPc' = "idle"
    /\ reserveExchange' = noExchange
    /\ reserveOutcome' = "None"
    /\ UNCHANGED <<status, phase, dispatches, reserveIntent, chargeIntent, worker, attempt, raw, observation, stock, reservation, reserveReceipt, balance, charges, chargeReceipt, paymentPc, chargeExchange, chargeOutcome, chargeReceiptReplayed, request, suppressedExchange, reason, refunds, releaseOperationId, refundIntent, refundReceipt, refundExchange, refundOutcome, releaseIntent, releaseReceipt, releaseExchange, releaseOutcome, requestsLeft, lossesLeft, crashesLeft, runningOrder, generationOrder, armedCreateOrder>>

Step_ReceiveCharge ==
    /\ (request.operationId = chargeKey)
    /\ (paymentPc = "idle")
    /\ paymentPc' = "received"
    /\ chargeExchange' = request
    /\ request' = noExchange
    /\ UNCHANGED <<status, phase, dispatches, reserveIntent, chargeIntent, worker, attempt, raw, observation, stock, reservation, reserveReceipt, inventoryPc, reserveExchange, reserveOutcome, balance, charges, chargeReceipt, chargeOutcome, chargeReceiptReplayed, response, suppressedExchange, reason, refunds, releaseOperationId, refundIntent, refundReceipt, refundExchange, refundOutcome, releaseIntent, releaseReceipt, releaseExchange, releaseOutcome, requestsLeft, lossesLeft, crashesLeft, runningOrder, generationOrder, armedCreateOrder>>

Step_CommitCharge ==
    /\ (paymentPc = "received")
    /\ (chargeExchange.operationId = chargeKey)
    /\ ~((idempotentCharge /\ (chargeReceipt # "None")))
    /\ balance' = (IF (balance >= amount) THEN (balance - amount) ELSE balance)
    /\ charges' = (IF (balance >= amount) THEN Append(charges, [effectId |-> (Len(charges) + 1), operationId |-> chargeKey, account |-> "alice", amount |-> amount]) ELSE charges)
    /\ chargeReceipt' = (IF idempotentCharge THEN (IF (balance >= amount) THEN "Accepted" ELSE "Rejected") ELSE chargeReceipt)
    /\ paymentPc' = "committed"
    /\ chargeOutcome' = (IF (balance >= amount) THEN "Accepted" ELSE "Rejected")
    /\ UNCHANGED <<status, phase, dispatches, reserveIntent, chargeIntent, worker, attempt, raw, observation, stock, reservation, reserveReceipt, inventoryPc, reserveExchange, reserveOutcome, chargeExchange, chargeReceiptReplayed, request, response, suppressedExchange, reason, refunds, releaseOperationId, refundIntent, refundReceipt, refundExchange, refundOutcome, releaseIntent, releaseReceipt, releaseExchange, releaseOutcome, requestsLeft, lossesLeft, crashesLeft, runningOrder, generationOrder, armedCreateOrder>>

Step_ReplayCharge ==
    /\ (paymentPc = "received")
    /\ idempotentCharge
    /\ (chargeReceipt # "None")
    /\ (chargeExchange.operationId = chargeKey)
    /\ paymentPc' = "replayed"
    /\ chargeOutcome' = chargeReceipt
    /\ chargeReceiptReplayed' = TRUE
    /\ UNCHANGED <<status, phase, dispatches, reserveIntent, chargeIntent, worker, attempt, raw, observation, stock, reservation, reserveReceipt, inventoryPc, reserveExchange, reserveOutcome, balance, charges, chargeReceipt, chargeExchange, request, response, suppressedExchange, reason, refunds, releaseOperationId, refundIntent, refundReceipt, refundExchange, refundOutcome, releaseIntent, releaseReceipt, releaseExchange, releaseOutcome, requestsLeft, lossesLeft, crashesLeft, runningOrder, generationOrder, armedCreateOrder>>

Step_SendChargeResponse ==
    /\ ((paymentPc = "committed") \/ (paymentPc = "replayed"))
    /\ (response = noReply)
    /\ (chargeExchange.operationId = chargeKey)
    /\ response' = [exchange |-> chargeExchange, outcome |-> chargeOutcome]
    /\ paymentPc' = "idle"
    /\ chargeExchange' = noExchange
    /\ chargeOutcome' = "None"
    /\ UNCHANGED <<status, phase, dispatches, reserveIntent, chargeIntent, worker, attempt, raw, observation, stock, reservation, reserveReceipt, inventoryPc, reserveExchange, reserveOutcome, balance, charges, chargeReceipt, chargeReceiptReplayed, request, suppressedExchange, reason, refunds, releaseOperationId, refundIntent, refundReceipt, refundExchange, refundOutcome, releaseIntent, releaseReceipt, releaseExchange, releaseOutcome, requestsLeft, lossesLeft, crashesLeft, runningOrder, generationOrder, armedCreateOrder>>

Step_ReceiveRefund ==
    /\ (request.operationId = refundKey)
    /\ (paymentPc = "idle")
    /\ paymentPc' = "received"
    /\ refundExchange' = request
    /\ request' = noExchange
    /\ UNCHANGED <<status, phase, dispatches, reserveIntent, chargeIntent, worker, attempt, raw, observation, stock, reservation, reserveReceipt, inventoryPc, reserveExchange, reserveOutcome, balance, charges, chargeReceipt, chargeExchange, chargeOutcome, chargeReceiptReplayed, response, suppressedExchange, reason, refunds, releaseOperationId, refundIntent, refundReceipt, refundOutcome, releaseIntent, releaseReceipt, releaseExchange, releaseOutcome, requestsLeft, lossesLeft, crashesLeft, runningOrder, generationOrder, armedCreateOrder>>

Step_CommitRefund ==
    /\ (paymentPc = "received")
    /\ (refundExchange.operationId = refundKey)
    /\ (refundReceipt = "None")
    /\ refundReceipt' = "Accepted"
    /\ paymentPc' = "refundCommitted"
    /\ refundOutcome' = "Accepted"
    /\ balance' = (balance + Sum_([idx_2 \in DOMAIN SelectSeq(charges, LAMBDA debit_0 : ((debit_0.operationId = chargeKey) /\ ~((\E idx_1 \in DOMAIN refunds : refunds[idx_1].chargeEffectId = debit_0.effectId)))) |-> SelectSeq(charges, LAMBDA debit_0 : ((debit_0.operationId = chargeKey) /\ ~((\E idx_1 \in DOMAIN refunds : refunds[idx_1].chargeEffectId = debit_0.effectId))))[idx_2].amount]))
    /\ refunds' = (refunds \o [pos_6 \in DOMAIN SelectSeq(charges, LAMBDA debit_3 : ((debit_3.operationId = chargeKey) /\ ~((\E idx_4 \in DOMAIN refunds : refunds[idx_4].chargeEffectId = debit_3.effectId)))) |-> LET debit_5 == SelectSeq(charges, LAMBDA debit_3 : ((debit_3.operationId = chargeKey) /\ ~((\E idx_4 \in DOMAIN refunds : refunds[idx_4].chargeEffectId = debit_3.effectId))))[pos_6] IN [effectId |-> (Len(refunds) + pos_6), operationId |-> refundKey, chargeEffectId |-> debit_5.effectId, account |-> debit_5.account, amount |-> debit_5.amount]])
    /\ UNCHANGED <<status, phase, dispatches, reserveIntent, chargeIntent, worker, attempt, raw, observation, stock, reservation, reserveReceipt, inventoryPc, reserveExchange, reserveOutcome, charges, chargeReceipt, chargeExchange, chargeOutcome, chargeReceiptReplayed, request, response, suppressedExchange, reason, releaseOperationId, refundIntent, refundExchange, releaseIntent, releaseReceipt, releaseExchange, releaseOutcome, requestsLeft, lossesLeft, crashesLeft, runningOrder, generationOrder, armedCreateOrder>>

Step_ReplayRefund ==
    /\ (paymentPc = "received")
    /\ (refundReceipt # "None")
    /\ (refundExchange.operationId = refundKey)
    /\ paymentPc' = "replayed"
    /\ refundOutcome' = refundReceipt
    /\ UNCHANGED <<status, phase, dispatches, reserveIntent, chargeIntent, worker, attempt, raw, observation, stock, reservation, reserveReceipt, inventoryPc, reserveExchange, reserveOutcome, balance, charges, chargeReceipt, chargeExchange, chargeOutcome, chargeReceiptReplayed, request, response, suppressedExchange, reason, refunds, releaseOperationId, refundIntent, refundReceipt, refundExchange, releaseIntent, releaseReceipt, releaseExchange, releaseOutcome, requestsLeft, lossesLeft, crashesLeft, runningOrder, generationOrder, armedCreateOrder>>

Step_SendRefundResponse ==
    /\ ((paymentPc = "refundCommitted") \/ (paymentPc = "replayed"))
    /\ (response = noReply)
    /\ (refundExchange.operationId = refundKey)
    /\ response' = [exchange |-> refundExchange, outcome |-> refundOutcome]
    /\ paymentPc' = "idle"
    /\ refundExchange' = noExchange
    /\ refundOutcome' = "None"
    /\ UNCHANGED <<status, phase, dispatches, reserveIntent, chargeIntent, worker, attempt, raw, observation, stock, reservation, reserveReceipt, inventoryPc, reserveExchange, reserveOutcome, balance, charges, chargeReceipt, chargeExchange, chargeOutcome, chargeReceiptReplayed, request, suppressedExchange, reason, refunds, releaseOperationId, refundIntent, refundReceipt, releaseIntent, releaseReceipt, releaseExchange, releaseOutcome, requestsLeft, lossesLeft, crashesLeft, runningOrder, generationOrder, armedCreateOrder>>

Step_ReceiveRelease ==
    /\ (request.operationId = releaseKey)
    /\ (inventoryPc = "idle")
    /\ inventoryPc' = "received"
    /\ releaseExchange' = request
    /\ request' = noExchange
    /\ UNCHANGED <<status, phase, dispatches, reserveIntent, chargeIntent, worker, attempt, raw, observation, stock, reservation, reserveReceipt, reserveExchange, reserveOutcome, balance, charges, chargeReceipt, paymentPc, chargeExchange, chargeOutcome, chargeReceiptReplayed, response, suppressedExchange, reason, refunds, releaseOperationId, refundIntent, refundReceipt, refundExchange, refundOutcome, releaseIntent, releaseReceipt, releaseOutcome, requestsLeft, lossesLeft, crashesLeft, runningOrder, generationOrder, armedCreateOrder>>

Step_CommitRelease ==
    /\ (inventoryPc = "received")
    /\ (releaseExchange.operationId = releaseKey)
    /\ (releaseReceipt = "None")
    /\ releaseReceipt' = "Accepted"
    /\ inventoryPc' = "releaseCommitted"
    /\ releaseOutcome' = "Accepted"
    /\ stock' = (IF ((reservation.operationId = reserveKey) /\ (releaseOperationId = "")) THEN (stock + reservation.quantity) ELSE stock)
    /\ releaseOperationId' = (IF ((reservation.operationId = reserveKey) /\ (releaseOperationId = "")) THEN releaseKey ELSE releaseOperationId)
    /\ UNCHANGED <<status, phase, dispatches, reserveIntent, chargeIntent, worker, attempt, raw, observation, reservation, reserveReceipt, reserveExchange, reserveOutcome, balance, charges, chargeReceipt, paymentPc, chargeExchange, chargeOutcome, chargeReceiptReplayed, request, response, suppressedExchange, reason, refunds, refundIntent, refundReceipt, refundExchange, refundOutcome, releaseIntent, releaseExchange, requestsLeft, lossesLeft, crashesLeft, runningOrder, generationOrder, armedCreateOrder>>

Step_ReplayRelease ==
    /\ (inventoryPc = "received")
    /\ (releaseReceipt # "None")
    /\ (releaseExchange.operationId = releaseKey)
    /\ inventoryPc' = "replayed"
    /\ releaseOutcome' = releaseReceipt
    /\ UNCHANGED <<status, phase, dispatches, reserveIntent, chargeIntent, worker, attempt, raw, observation, stock, reservation, reserveReceipt, reserveExchange, reserveOutcome, balance, charges, chargeReceipt, paymentPc, chargeExchange, chargeOutcome, chargeReceiptReplayed, request, response, suppressedExchange, reason, refunds, releaseOperationId, refundIntent, refundReceipt, refundExchange, refundOutcome, releaseIntent, releaseReceipt, releaseExchange, requestsLeft, lossesLeft, crashesLeft, runningOrder, generationOrder, armedCreateOrder>>

Step_SendReleaseResponse ==
    /\ ((inventoryPc = "releaseCommitted") \/ (inventoryPc = "replayed"))
    /\ (response = noReply)
    /\ (releaseExchange.operationId = releaseKey)
    /\ response' = [exchange |-> releaseExchange, outcome |-> releaseOutcome]
    /\ inventoryPc' = "idle"
    /\ releaseExchange' = noExchange
    /\ releaseOutcome' = "None"
    /\ UNCHANGED <<status, phase, dispatches, reserveIntent, chargeIntent, worker, attempt, raw, observation, stock, reservation, reserveReceipt, reserveExchange, reserveOutcome, balance, charges, chargeReceipt, paymentPc, chargeExchange, chargeOutcome, chargeReceiptReplayed, request, suppressedExchange, reason, refunds, releaseOperationId, refundIntent, refundReceipt, refundExchange, refundOutcome, releaseIntent, releaseReceipt, requestsLeft, lossesLeft, crashesLeft, runningOrder, generationOrder, armedCreateOrder>>

Step_DeliverResponse ==
    /\ runningOrder
    /\ (worker = "waiting")
    /\ (response # noReply)
    /\ (response.exchange = attempt)
    /\ worker' = "received"
    /\ raw' = response
    /\ response' = noReply
    /\ armedCreateOrder' = FALSE
    /\ UNCHANGED <<status, phase, dispatches, reserveIntent, chargeIntent, attempt, observation, stock, reservation, reserveReceipt, inventoryPc, reserveExchange, reserveOutcome, balance, charges, chargeReceipt, paymentPc, chargeExchange, chargeOutcome, chargeReceiptReplayed, request, suppressedExchange, reason, refunds, releaseOperationId, refundIntent, refundReceipt, refundExchange, refundOutcome, releaseIntent, releaseReceipt, releaseExchange, releaseOutcome, requestsLeft, lossesLeft, crashesLeft, runningOrder, generationOrder>>

Step_LearnResponse ==
    /\ runningOrder
    /\ (worker = "received")
    /\ (raw.exchange = attempt)
    /\ (raw.outcome # "None")
    /\ worker' = "known"
    /\ observation' = (IF (raw.outcome = "Accepted") THEN "Known(Accepted)" ELSE "Known(Rejected)")
    /\ raw' = noReply
    /\ armedCreateOrder' = FALSE
    /\ UNCHANGED <<status, phase, dispatches, reserveIntent, chargeIntent, attempt, stock, reservation, reserveReceipt, inventoryPc, reserveExchange, reserveOutcome, balance, charges, chargeReceipt, paymentPc, chargeExchange, chargeOutcome, chargeReceiptReplayed, request, response, suppressedExchange, reason, refunds, releaseOperationId, refundIntent, refundReceipt, refundExchange, refundOutcome, releaseIntent, releaseReceipt, releaseExchange, releaseOutcome, requestsLeft, lossesLeft, crashesLeft, runningOrder, generationOrder>>

Step_DiscardOldResponse ==
    /\ runningOrder
    /\ (response # noReply)
    /\ (response.exchange.generation < generationOrder)
    /\ response' = noReply
    /\ armedCreateOrder' = FALSE
    /\ UNCHANGED <<status, phase, dispatches, reserveIntent, chargeIntent, worker, attempt, raw, observation, stock, reservation, reserveReceipt, inventoryPc, reserveExchange, reserveOutcome, balance, charges, chargeReceipt, paymentPc, chargeExchange, chargeOutcome, chargeReceiptReplayed, request, suppressedExchange, reason, refunds, releaseOperationId, refundIntent, refundReceipt, refundExchange, refundOutcome, releaseIntent, releaseReceipt, releaseExchange, releaseOutcome, requestsLeft, lossesLeft, crashesLeft, runningOrder, generationOrder>>

Step_DiscardOldTimeout ==
    /\ runningOrder
    /\ (suppressedExchange # noExchange)
    /\ (suppressedExchange.generation < generationOrder)
    /\ suppressedExchange' = noExchange
    /\ armedCreateOrder' = FALSE
    /\ UNCHANGED <<status, phase, dispatches, reserveIntent, chargeIntent, worker, attempt, raw, observation, stock, reservation, reserveReceipt, inventoryPc, reserveExchange, reserveOutcome, balance, charges, chargeReceipt, paymentPc, chargeExchange, chargeOutcome, chargeReceiptReplayed, request, response, reason, refunds, releaseOperationId, refundIntent, refundReceipt, refundExchange, refundOutcome, releaseIntent, releaseReceipt, releaseExchange, releaseOutcome, requestsLeft, lossesLeft, crashesLeft, runningOrder, generationOrder>>

Step_Timeout ==
    /\ runningOrder
    /\ (worker = "waiting")
    /\ (suppressedExchange = attempt)
    /\ worker' = "timedOut"
    /\ observation' = "Unknown(timeout)"
    /\ suppressedExchange' = noExchange
    /\ armedCreateOrder' = FALSE
    /\ UNCHANGED <<status, phase, dispatches, reserveIntent, chargeIntent, attempt, raw, stock, reservation, reserveReceipt, inventoryPc, reserveExchange, reserveOutcome, balance, charges, chargeReceipt, paymentPc, chargeExchange, chargeOutcome, chargeReceiptReplayed, request, response, reason, refunds, releaseOperationId, refundIntent, refundReceipt, refundExchange, refundOutcome, releaseIntent, releaseReceipt, releaseExchange, releaseOutcome, requestsLeft, lossesLeft, crashesLeft, runningOrder, generationOrder>>

Step_AssumeFailure ==
    /\ runningOrder
    /\ (worker = "timedOut")
    /\ (observation = "Unknown(timeout)")
    /\ (assumeTimeoutFailed /\ ((phase = "reserve") \/ (phase = "charge")))
    /\ worker' = "syntheticRejected"
    /\ armedCreateOrder' = FALSE
    /\ UNCHANGED <<status, phase, dispatches, reserveIntent, chargeIntent, attempt, raw, observation, stock, reservation, reserveReceipt, inventoryPc, reserveExchange, reserveOutcome, balance, charges, chargeReceipt, paymentPc, chargeExchange, chargeOutcome, chargeReceiptReplayed, request, response, suppressedExchange, reason, refunds, releaseOperationId, refundIntent, refundReceipt, refundExchange, refundOutcome, releaseIntent, releaseReceipt, releaseExchange, releaseOutcome, requestsLeft, lossesLeft, crashesLeft, runningOrder, generationOrder>>

Step_SettleResult ==
    /\ runningOrder
    /\ (worker = "known")
    /\ (observation = "Known(Accepted)")
    /\ (attempt.operationId = (IF (phase = "reserve") THEN reserveKey ELSE chargeKey))
    /\ ((phase = "reserve") \/ (phase = "charge"))
    /\ phase' = (IF (phase = "reserve") THEN "charge" ELSE "confirm")
    /\ dispatches' = 0
    /\ reserveIntent' = (IF (attempt.operationId = reserveKey) THEN "DONE" ELSE reserveIntent)
    /\ chargeIntent' = (IF (attempt.operationId = reserveKey) THEN "READY" ELSE "DONE")
    /\ worker' = "idle"
    /\ observation' = "None"
    /\ attempt' = noExchange
    /\ armedCreateOrder' = FALSE
    /\ UNCHANGED <<status, raw, stock, reservation, reserveReceipt, inventoryPc, reserveExchange, reserveOutcome, balance, charges, chargeReceipt, paymentPc, chargeExchange, chargeOutcome, chargeReceiptReplayed, request, response, suppressedExchange, reason, refunds, releaseOperationId, refundIntent, refundReceipt, refundExchange, refundOutcome, releaseIntent, releaseReceipt, releaseExchange, releaseOutcome, requestsLeft, lossesLeft, crashesLeft, runningOrder, generationOrder>>

Step_RejectReserve ==
    /\ runningOrder
    /\ (phase = "reserve")
    /\ (attempt.operationId = reserveKey)
    /\ (reserveIntent = (IF claimOnce THEN "CLAIMED" ELSE "READY"))
    /\ (((worker = "known") /\ (observation = "Known(Rejected)")) \/ ((worker = "syntheticRejected") /\ (observation = "Unknown(timeout)")))
    /\ reserveIntent' = "DONE"
    /\ phase' = "cancel"
    /\ dispatches' = 0
    /\ worker' = "idle"
    /\ observation' = "None"
    /\ attempt' = noExchange
    /\ reason' = (IF (worker = "syntheticRejected") THEN "assumed_timeout" ELSE "insufficient_stock")
    /\ status' = "COMPENSATING"
    /\ armedCreateOrder' = FALSE
    /\ UNCHANGED <<chargeIntent, raw, stock, reservation, reserveReceipt, inventoryPc, reserveExchange, reserveOutcome, balance, charges, chargeReceipt, paymentPc, chargeExchange, chargeOutcome, chargeReceiptReplayed, request, response, suppressedExchange, refunds, releaseOperationId, refundIntent, refundReceipt, refundExchange, refundOutcome, releaseIntent, releaseReceipt, releaseExchange, releaseOutcome, requestsLeft, lossesLeft, crashesLeft, runningOrder, generationOrder>>

Step_RejectCharge ==
    /\ runningOrder
    /\ (phase = "charge")
    /\ (attempt.operationId = chargeKey)
    /\ (chargeIntent = (IF claimOnce THEN "CLAIMED" ELSE "READY"))
    /\ (((worker = "known") /\ (observation = "Known(Rejected)")) \/ ((worker = "syntheticRejected") /\ (observation = "Unknown(timeout)")))
    /\ chargeIntent' = "DONE"
    /\ phase' = "release"
    /\ dispatches' = 0
    /\ worker' = "idle"
    /\ observation' = "None"
    /\ attempt' = noExchange
    /\ releaseIntent' = "READY"
    /\ reason' = (IF (worker = "syntheticRejected") THEN "assumed_timeout" ELSE "insufficient_funds")
    /\ status' = "COMPENSATING"
    /\ armedCreateOrder' = FALSE
    /\ UNCHANGED <<reserveIntent, raw, stock, reservation, reserveReceipt, inventoryPc, reserveExchange, reserveOutcome, balance, charges, chargeReceipt, paymentPc, chargeExchange, chargeOutcome, chargeReceiptReplayed, request, response, suppressedExchange, refunds, releaseOperationId, refundIntent, refundReceipt, refundExchange, refundOutcome, releaseReceipt, releaseExchange, releaseOutcome, requestsLeft, lossesLeft, crashesLeft, runningOrder, generationOrder>>

Step_ConfirmOrder ==
    /\ runningOrder
    /\ (phase = "confirm")
    /\ (worker = "idle")
    /\ ~(rejectConfirmation)
    /\ status' = "CONFIRMED"
    /\ phase' = "done"
    /\ armedCreateOrder' = FALSE
    /\ UNCHANGED <<dispatches, reserveIntent, chargeIntent, worker, attempt, raw, observation, stock, reservation, reserveReceipt, inventoryPc, reserveExchange, reserveOutcome, balance, charges, chargeReceipt, paymentPc, chargeExchange, chargeOutcome, chargeReceiptReplayed, request, response, suppressedExchange, reason, refunds, releaseOperationId, refundIntent, refundReceipt, refundExchange, refundOutcome, releaseIntent, releaseReceipt, releaseExchange, releaseOutcome, requestsLeft, lossesLeft, crashesLeft, runningOrder, generationOrder>>

Step_RejectConfirmation ==
    /\ runningOrder
    /\ (phase = "confirm")
    /\ (worker = "idle")
    /\ rejectConfirmation
    /\ status' = "COMPENSATING"
    /\ phase' = (IF refundOnRejection THEN "refund" ELSE "release")
    /\ reason' = "confirmation_rejected"
    /\ refundIntent' = (IF refundOnRejection THEN "READY" ELSE refundIntent)
    /\ releaseIntent' = (IF refundOnRejection THEN releaseIntent ELSE "READY")
    /\ armedCreateOrder' = FALSE
    /\ UNCHANGED <<dispatches, reserveIntent, chargeIntent, worker, attempt, raw, observation, stock, reservation, reserveReceipt, inventoryPc, reserveExchange, reserveOutcome, balance, charges, chargeReceipt, paymentPc, chargeExchange, chargeOutcome, chargeReceiptReplayed, request, response, suppressedExchange, refunds, releaseOperationId, refundReceipt, refundExchange, refundOutcome, releaseReceipt, releaseExchange, releaseOutcome, requestsLeft, lossesLeft, crashesLeft, runningOrder, generationOrder>>

Step_SettleRefund ==
    /\ runningOrder
    /\ (phase = "refund")
    /\ (attempt.operationId = refundKey)
    /\ (refundIntent = (IF claimOnce THEN "CLAIMED" ELSE "READY"))
    /\ (worker = "known")
    /\ (observation = "Known(Accepted)")
    /\ refundIntent' = "DONE"
    /\ phase' = "release"
    /\ dispatches' = 0
    /\ worker' = "idle"
    /\ observation' = "None"
    /\ attempt' = noExchange
    /\ releaseIntent' = "READY"
    /\ armedCreateOrder' = FALSE
    /\ UNCHANGED <<status, reserveIntent, chargeIntent, raw, stock, reservation, reserveReceipt, inventoryPc, reserveExchange, reserveOutcome, balance, charges, chargeReceipt, paymentPc, chargeExchange, chargeOutcome, chargeReceiptReplayed, request, response, suppressedExchange, reason, refunds, releaseOperationId, refundReceipt, refundExchange, refundOutcome, releaseReceipt, releaseExchange, releaseOutcome, requestsLeft, lossesLeft, crashesLeft, runningOrder, generationOrder>>

Step_SettleRelease ==
    /\ runningOrder
    /\ (phase = "release")
    /\ (attempt.operationId = releaseKey)
    /\ (releaseIntent = (IF claimOnce THEN "CLAIMED" ELSE "READY"))
    /\ (worker = "known")
    /\ (observation = "Known(Accepted)")
    /\ releaseIntent' = "DONE"
    /\ phase' = "cancel"
    /\ dispatches' = 0
    /\ worker' = "idle"
    /\ observation' = "None"
    /\ attempt' = noExchange
    /\ armedCreateOrder' = FALSE
    /\ UNCHANGED <<status, reserveIntent, chargeIntent, raw, stock, reservation, reserveReceipt, inventoryPc, reserveExchange, reserveOutcome, balance, charges, chargeReceipt, paymentPc, chargeExchange, chargeOutcome, chargeReceiptReplayed, request, response, suppressedExchange, reason, refunds, releaseOperationId, refundIntent, refundReceipt, refundExchange, refundOutcome, releaseReceipt, releaseExchange, releaseOutcome, requestsLeft, lossesLeft, crashesLeft, runningOrder, generationOrder>>

Step_CancelOrder ==
    /\ runningOrder
    /\ (phase = "cancel")
    /\ (worker = "idle")
    /\ status' = "CANCELLED"
    /\ phase' = "done"
    /\ armedCreateOrder' = FALSE
    /\ UNCHANGED <<dispatches, reserveIntent, chargeIntent, worker, attempt, raw, observation, stock, reservation, reserveReceipt, inventoryPc, reserveExchange, reserveOutcome, balance, charges, chargeReceipt, paymentPc, chargeExchange, chargeOutcome, chargeReceiptReplayed, request, response, suppressedExchange, reason, refunds, releaseOperationId, refundIntent, refundReceipt, refundExchange, refundOutcome, releaseIntent, releaseReceipt, releaseExchange, releaseOutcome, requestsLeft, lossesLeft, crashesLeft, runningOrder, generationOrder>>

Step_EmptyPoll ==
    /\ runningOrder
    /\ ((worker = "idle") \/ (worker = "timedOut"))
    /\ (((phase = "reserve") /\ (reserveIntent # "READY")) \/ ((phase = "charge") /\ (chargeIntent # "READY")) \/ ((phase = "refund") /\ (refundIntent # "READY")) \/ ((phase = "release") /\ (releaseIntent # "READY")))
    /\ UNCHANGED <<status, phase, dispatches, reserveIntent, chargeIntent, worker, attempt, raw, observation, stock, reservation, reserveReceipt, inventoryPc, reserveExchange, reserveOutcome, balance, charges, chargeReceipt, paymentPc, chargeExchange, chargeOutcome, chargeReceiptReplayed, request, response, suppressedExchange, reason, refunds, releaseOperationId, refundIntent, refundReceipt, refundExchange, refundOutcome, releaseIntent, releaseReceipt, releaseExchange, releaseOutcome, requestsLeft, lossesLeft, crashesLeft, runningOrder, generationOrder, armedCreateOrder>>

Step_TerminalIdle ==
    /\ (phase = "done")
    /\ UNCHANGED <<status, phase, dispatches, reserveIntent, chargeIntent, worker, attempt, raw, observation, stock, reservation, reserveReceipt, inventoryPc, reserveExchange, reserveOutcome, balance, charges, chargeReceipt, paymentPc, chargeExchange, chargeOutcome, chargeReceiptReplayed, request, response, suppressedExchange, reason, refunds, releaseOperationId, refundIntent, refundReceipt, refundExchange, refundOutcome, releaseIntent, releaseReceipt, releaseExchange, releaseOutcome, requestsLeft, lossesLeft, crashesLeft, runningOrder, generationOrder, armedCreateOrder>>

Step_DropRequestReserveFirst ==
    /\ runningOrder
    /\ (worker = "prepared")
    /\ (request = noExchange)
    /\ ((attempt.operationId = reserveKey) /\ (attempt.attempt = 1))
    /\ (suppressedExchange = noExchange)
    /\ (requestsLeft > 0)
    /\ worker' = "waiting"
    /\ suppressedExchange' = attempt
    /\ requestsLeft' = (requestsLeft - 1)
    /\ armedCreateOrder' = FALSE
    /\ UNCHANGED <<status, phase, dispatches, reserveIntent, chargeIntent, attempt, raw, observation, stock, reservation, reserveReceipt, inventoryPc, reserveExchange, reserveOutcome, balance, charges, chargeReceipt, paymentPc, chargeExchange, chargeOutcome, chargeReceiptReplayed, request, response, reason, refunds, releaseOperationId, refundIntent, refundReceipt, refundExchange, refundOutcome, releaseIntent, releaseReceipt, releaseExchange, releaseOutcome, lossesLeft, crashesLeft, runningOrder, generationOrder>>

Step_DropRequestChargeFirst ==
    /\ runningOrder
    /\ (worker = "prepared")
    /\ (request = noExchange)
    /\ ((attempt.operationId = chargeKey) /\ (attempt.attempt = 1))
    /\ (suppressedExchange = noExchange)
    /\ (requestsLeft > 0)
    /\ worker' = "waiting"
    /\ suppressedExchange' = attempt
    /\ requestsLeft' = (requestsLeft - 1)
    /\ armedCreateOrder' = FALSE
    /\ UNCHANGED <<status, phase, dispatches, reserveIntent, chargeIntent, attempt, raw, observation, stock, reservation, reserveReceipt, inventoryPc, reserveExchange, reserveOutcome, balance, charges, chargeReceipt, paymentPc, chargeExchange, chargeOutcome, chargeReceiptReplayed, request, response, reason, refunds, releaseOperationId, refundIntent, refundReceipt, refundExchange, refundOutcome, releaseIntent, releaseReceipt, releaseExchange, releaseOutcome, lossesLeft, crashesLeft, runningOrder, generationOrder>>

Step_DropAfterCommitCharge ==
    /\ ((paymentPc = "committed") \/ (paymentPc = "replayed"))
    /\ (response = noReply)
    /\ (chargeExchange.operationId = chargeKey)
    /\ (paymentPc = "committed")
    /\ (chargeOutcome # "None")
    /\ (suppressedExchange = noExchange)
    /\ (lossesLeft > 0)
    /\ paymentPc' = "idle"
    /\ chargeExchange' = noExchange
    /\ chargeOutcome' = "None"
    /\ suppressedExchange' = chargeExchange
    /\ lossesLeft' = (lossesLeft - 1)
    /\ UNCHANGED <<status, phase, dispatches, reserveIntent, chargeIntent, worker, attempt, raw, observation, stock, reservation, reserveReceipt, inventoryPc, reserveExchange, reserveOutcome, balance, charges, chargeReceipt, chargeReceiptReplayed, request, response, reason, refunds, releaseOperationId, refundIntent, refundReceipt, refundExchange, refundOutcome, releaseIntent, releaseReceipt, releaseExchange, releaseOutcome, requestsLeft, crashesLeft, runningOrder, generationOrder, armedCreateOrder>>

Step_CrashAfterCreation ==
    /\ runningOrder
    /\ armedCreateOrder
    /\ TRUE
    /\ (crashesLeft > 0)
    /\ worker' = "idle"
    /\ attempt' = noExchange
    /\ raw' = noReply
    /\ observation' = "None"
    /\ runningOrder' = FALSE
    /\ crashesLeft' = (crashesLeft - 1)
    /\ armedCreateOrder' = FALSE
    /\ UNCHANGED <<status, phase, dispatches, reserveIntent, chargeIntent, stock, reservation, reserveReceipt, inventoryPc, reserveExchange, reserveOutcome, balance, charges, chargeReceipt, paymentPc, chargeExchange, chargeOutcome, chargeReceiptReplayed, request, response, suppressedExchange, reason, refunds, releaseOperationId, refundIntent, refundReceipt, refundExchange, refundOutcome, releaseIntent, releaseReceipt, releaseExchange, releaseOutcome, requestsLeft, lossesLeft, generationOrder>>

Step_RestartOrder ==
    /\ ~(runningOrder)
    /\ runningOrder' = TRUE
    /\ generationOrder' = (generationOrder + 1)
    /\ armedCreateOrder' = FALSE
    /\ UNCHANGED <<status, phase, dispatches, reserveIntent, chargeIntent, worker, attempt, raw, observation, stock, reservation, reserveReceipt, inventoryPc, reserveExchange, reserveOutcome, balance, charges, chargeReceipt, paymentPc, chargeExchange, chargeOutcome, chargeReceiptReplayed, request, response, suppressedExchange, reason, refunds, releaseOperationId, refundIntent, refundReceipt, refundExchange, refundOutcome, releaseIntent, releaseReceipt, releaseExchange, releaseOutcome, requestsLeft, lossesLeft, crashesLeft>>

Next ==
    \/ Step_CreateOrder
    \/ Step_CreateWithoutIntent
    \/ Step_PersistIntent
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
    \/ Step_ReceiveRefund
    \/ Step_CommitRefund
    \/ Step_ReplayRefund
    \/ Step_SendRefundResponse
    \/ Step_ReceiveRelease
    \/ Step_CommitRelease
    \/ Step_ReplayRelease
    \/ Step_SendReleaseResponse
    \/ Step_DeliverResponse
    \/ Step_LearnResponse
    \/ Step_DiscardOldResponse
    \/ Step_DiscardOldTimeout
    \/ Step_Timeout
    \/ Step_AssumeFailure
    \/ Step_SettleResult
    \/ Step_RejectReserve
    \/ Step_RejectCharge
    \/ Step_ConfirmOrder
    \/ Step_RejectConfirmation
    \/ Step_SettleRefund
    \/ Step_SettleRelease
    \/ Step_CancelOrder
    \/ Step_EmptyPoll
    \/ Step_TerminalIdle
    \/ Step_DropRequestReserveFirst
    \/ Step_DropRequestChargeFirst
    \/ Step_DropAfterCommitCharge
    \/ Step_CrashAfterCreation
    \/ Step_RestartOrder

Spec == Init /\ [][Next]_vars

business == [status |-> status,
             stock |-> stock,
             reservation |-> (IF (releaseOperationId = "") THEN reservation ELSE noReservation),
             balance |-> balance,
             charges |-> charges,
             refunded |-> Sum_([idx_0 \in DOMAIN refunds |-> refunds[idx_0].amount]),
             refunds |-> refunds]

Check_PaymentConsistency == ((business.status = "CONFIRMED") => (Len(SelectSeq(business.charges, LAMBDA debit_0 : ((debit_0.operationId = chargeKey) /\ (debit_0.account = "alice") /\ (debit_0.amount = amount) /\ (Sum_([idx_2 \in DOMAIN SelectSeq(business.refunds, LAMBDA credit_1 : (credit_1.chargeEffectId = debit_0.effectId)) |-> SelectSeq(business.refunds, LAMBDA credit_1 : (credit_1.chargeEffectId = debit_0.effectId))[idx_2].amount]) = 0)))) > 0))

Check_InventoryConsistency == ((business.status = "CONFIRMED") => (business.reservation = reservedStock))

Check_NoDoubleCharge == (Cardinality({business.charges[idx_3].operationId : idx_3 \in DOMAIN business.charges}) = Len(business.charges))

Check_NonNegativeStock == (business.stock >= 0)

Check_CompensationConsistency == ((business.status = "CANCELLED") => ((business.reservation = noReservation) /\ (Len(SelectSeq(business.charges, LAMBDA debit_4 : (debit_4.amount > Sum_([idx_6 \in DOMAIN SelectSeq(business.refunds, LAMBDA credit_5 : (credit_5.chargeEffectId = debit_4.effectId)) |-> SelectSeq(business.refunds, LAMBDA credit_5 : (credit_5.chargeEffectId = debit_4.effectId))[idx_6].amount])))) = 0)))

Check_NoDoubleRefund == (business.refunded <= Sum_([idx_7 \in DOMAIN business.charges |-> business.charges[idx_7].amount]))

Check_NonNegativeBalance == (business.balance >= 0)

Check_StockConservation == ((business.stock + business.reservation.quantity) = initialStock)

Check_BalanceConservation == (((business.balance + Sum_([idx_8 \in DOMAIN business.charges |-> business.charges[idx_8].amount])) - business.refunded) = initialBalance)

Check_EffectIdentity == ((Cardinality({business.charges[idx_9].effectId : idx_9 \in DOMAIN business.charges}) = Len(business.charges)) /\ (Cardinality({business.refunds[idx_10].effectId : idx_10 \in DOMAIN business.refunds}) = Len(business.refunds)))

Check_RefundLink == ((Cardinality({business.refunds[idx_11].chargeEffectId : idx_11 \in DOMAIN business.refunds}) = Len(business.refunds)) /\ (Len(SelectSeq(business.refunds, LAMBDA credit_12 : ~(((credit_12.operationId = refundKey) /\ (\E idx_13 \in DOMAIN business.charges : business.charges[idx_13].effectId = credit_12.chargeEffectId /\ business.charges[idx_13].operationId = chargeKey /\ business.charges[idx_13].account = credit_12.account /\ business.charges[idx_13].amount = credit_12.amount))))) = 0))

Unreachable_Recovery == ~(((business.status = "CONFIRMED") /\ (Len(business.charges) = 1) /\ (business.reservation = reservedStock) /\ (business.stock = (initialStock - quantity)) /\ (business.balance = (initialBalance - amount)) /\ (phase = "done") /\ (chargeIntent = "DONE") /\ (reserveIntent = "DONE") /\ (business.refunded = 0) /\ (lossesLeft < faultBudget) /\ chargeReceiptReplayed))

Unreachable_Happy == ~(((business.status = "CONFIRMED") /\ (Len(business.charges) = 1) /\ (business.reservation = reservedStock) /\ (business.stock = (initialStock - quantity)) /\ (business.balance = (initialBalance - amount)) /\ (phase = "done") /\ (chargeIntent = "DONE") /\ (reserveIntent = "DONE") /\ (business.refunded = 0)))

Unreachable_NoStock == ~(((business.status = "CANCELLED") /\ (phase = "done") /\ (business.reservation = noReservation) /\ (business.stock = initialStock) /\ (business.balance = initialBalance) /\ (reserveIntent = "DONE") /\ (reason = "insufficient_stock") /\ (reserveReceipt = "Rejected") /\ (chargeIntent = "ABSENT") /\ (Len(business.charges) = 0) /\ (Len(business.refunds) = 0)))

Unreachable_NoFunds == ~(((business.status = "CANCELLED") /\ (phase = "done") /\ (business.reservation = noReservation) /\ (business.stock = initialStock) /\ (business.balance = initialBalance) /\ (reserveIntent = "DONE") /\ (chargeIntent = "DONE") /\ (releaseIntent = "DONE") /\ (releaseReceipt = "Accepted") /\ (releaseOperationId = releaseKey) /\ (reason = "insufficient_funds") /\ (chargeReceipt = "Rejected") /\ (refundIntent = "ABSENT") /\ (Len(business.charges) = 0) /\ (Len(business.refunds) = 0)))

Unreachable_Compensated == ~(((business.status = "CANCELLED") /\ (phase = "done") /\ (business.reservation = noReservation) /\ (business.stock = initialStock) /\ (business.balance = initialBalance) /\ (reserveIntent = "DONE") /\ (chargeIntent = "DONE") /\ (releaseIntent = "DONE") /\ (releaseReceipt = "Accepted") /\ (releaseOperationId = releaseKey) /\ (reason = "confirmation_rejected") /\ (refundReceipt = "Accepted") /\ (refundIntent = "DONE") /\ (Len(business.charges) = 1) /\ (Len(business.refunds) = 1) /\ (business.refunded = amount)))

Unreachable_CompensationRecovery == ~(((business.status = "CANCELLED") /\ (phase = "done") /\ (business.reservation = noReservation) /\ (business.stock = initialStock) /\ (business.balance = initialBalance) /\ (reserveIntent = "DONE") /\ (chargeIntent = "DONE") /\ (releaseIntent = "DONE") /\ (releaseReceipt = "Accepted") /\ (releaseOperationId = releaseKey) /\ (reason = "confirmation_rejected") /\ (refundReceipt = "Accepted") /\ (refundIntent = "DONE") /\ (Len(business.charges) = 1) /\ (Len(business.refunds) = 1) /\ (business.refunded = amount) /\ (lossesLeft = 0) /\ (faultBudget > 0)))

Unreachable_RequestRecovery == ~(((business.status = "CONFIRMED") /\ (requestBudget > 0) /\ (requestsLeft = 0) /\ (Len(business.charges) = 1)))

Unreachable_CrashRecovery == ~(((business.status = "CONFIRMED") /\ (crashBudget > 0) /\ (crashesLeft = 0) /\ (Len(business.charges) = 1)))

Unreachable_CrashReplay == ~(((business.status = "CONFIRMED") /\ (crashBudget > 0) /\ (crashesLeft = 0) /\ (Len(business.charges) = 1) /\ chargeReceiptReplayed))

Unreachable_AllFaults == ~(((business.status = "CONFIRMED") /\ (crashBudget > 0) /\ (requestBudget > 0) /\ (faultBudget > 0) /\ (requestsLeft = 0) /\ (lossesLeft = 0) /\ (crashesLeft = 0) /\ chargeReceiptReplayed))

Created == (business.status # "ABSENT")

Terminal == ((business.status = "CONFIRMED") \/ (business.status = "CANCELLED"))

Work ==
    \/ Step_CreateOrder
    \/ Step_CreateWithoutIntent
    \/ Step_PersistIntent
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
    \/ Step_ReceiveRefund
    \/ Step_CommitRefund
    \/ Step_ReplayRefund
    \/ Step_SendRefundResponse
    \/ Step_ReceiveRelease
    \/ Step_CommitRelease
    \/ Step_ReplayRelease
    \/ Step_SendReleaseResponse
    \/ Step_DeliverResponse
    \/ Step_LearnResponse
    \/ Step_DiscardOldResponse
    \/ Step_DiscardOldTimeout
    \/ Step_Timeout
    \/ Step_AssumeFailure
    \/ Step_SettleResult
    \/ Step_RejectReserve
    \/ Step_RejectCharge
    \/ Step_ConfirmOrder
    \/ Step_RejectConfirmation
    \/ Step_SettleRefund
    \/ Step_SettleRelease
    \/ Step_CancelOrder
    \/ Step_RestartOrder

WorkAvailable == (Created /\ ~Terminal) => ENABLED <<Work>>_vars

FairSpec ==
    /\ Spec
    /\ WF_vars(Step_CreateOrder)
    /\ WF_vars(Step_CreateWithoutIntent)
    /\ WF_vars(Step_PersistIntent)
    /\ WF_vars(Step_SelectIntent)
    /\ WF_vars(Step_Retry)
    /\ WF_vars(Step_PrepareDispatch)
    /\ WF_vars(Step_SendRequest)
    /\ WF_vars(Step_ReceiveReserve)
    /\ WF_vars(Step_CommitReserve)
    /\ WF_vars(Step_ReplayReserve)
    /\ WF_vars(Step_SendReserveResponse)
    /\ WF_vars(Step_ReceiveCharge)
    /\ WF_vars(Step_CommitCharge)
    /\ WF_vars(Step_ReplayCharge)
    /\ WF_vars(Step_SendChargeResponse)
    /\ WF_vars(Step_ReceiveRefund)
    /\ WF_vars(Step_CommitRefund)
    /\ WF_vars(Step_ReplayRefund)
    /\ WF_vars(Step_SendRefundResponse)
    /\ WF_vars(Step_ReceiveRelease)
    /\ WF_vars(Step_CommitRelease)
    /\ WF_vars(Step_ReplayRelease)
    /\ WF_vars(Step_SendReleaseResponse)
    /\ WF_vars(Step_DeliverResponse)
    /\ WF_vars(Step_LearnResponse)
    /\ WF_vars(Step_DiscardOldResponse)
    /\ WF_vars(Step_DiscardOldTimeout)
    /\ WF_vars(Step_Timeout)
    /\ WF_vars(Step_AssumeFailure)
    /\ WF_vars(Step_SettleResult)
    /\ WF_vars(Step_RejectReserve)
    /\ WF_vars(Step_RejectCharge)
    /\ WF_vars(Step_ConfirmOrder)
    /\ WF_vars(Step_RejectConfirmation)
    /\ WF_vars(Step_SettleRefund)
    /\ WF_vars(Step_SettleRelease)
    /\ WF_vars(Step_CancelOrder)
    /\ WF_vars(Step_RestartOrder)

Live01 == Created ~> Terminal

====
