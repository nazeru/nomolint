# Nomolint diagnostic report

**Safety invariant violation**

This report describes a formal model. Source mappings identify code associated with model actions. Establishing a violation in the application requires runtime evidence.

- `Check_CompensationConsistency` · Safety invariant violation · 1 TLC report(s)
  - TLA+ `Check_CompensationConsistency == ((business.status = "CANCELLED") => ((business.reservation = noReservation) /\ (Len(SelectSeq(business.charges, LAMBDA debit_4 : (debit_4.amount > Sum_([idx_6 \in DOMAIN SelectSeq(business.refunds, LAMBDA credit_5 : (credit_5.chargeEffectId = debit_4.effectId)) |-> SelectSeq(business.refunds, LAMBDA credit_5 : (credit_5.chargeEffectId = debit_4.effectId))[idx_6].amount])))) = 0)))`

## Check

- Module `GeneratedNoFault`
- Model file `GeneratedNoFault.tla`
- Configuration file `V7Compensate.cfg`
- Trace file `V7Compensate.trace.json`
- Source map file `GeneratedNoFault.map.json`
- Specification `Spec`
- TLC `TLC2 Version 2026.12.16.022133 (rev: 7c00e6c)`
- Exit code `12`
- Generated states `31`
- Distinct states `31`
- States left on queue `0`
- Exhaustive `no`
- Wall time (seconds) `9.5`
- TLC elapsed `09s`
- Configured invariants `TypeOK`, `Check_PaymentConsistency`, `Check_InventoryConsistency`, `Check_NoDoubleCharge`, `Check_NonNegativeStock`, `Check_CompensationConsistency`, `Check_NoDoubleRefund`, `Check_NonNegativeBalance`, `Check_StockConservation`, `Check_BalanceConservation`, `Check_EffectIdentity`, `Check_RefundLink`

### Model parameters

- `initialStock` = `10`
- `initialBalance` = `10000`
- `rejectConfirmation` = `TRUE`
- `idempotentCharge` = `TRUE`
- `assumeTimeoutFailed` = `FALSE`
- `refundOnRejection` = `FALSE`
- `atomicCreation` = `TRUE`
- `claimOnce` = `FALSE`

### Fault rules

The generated model has no enabled fault rules.

## Counterexample

First failure of `Check_CompensationConsistency` at transition 30 into state 31.

Initial observations `observation` = `"None"`.

### Durable values at state 31

- `balance` (payment) = `9000`
- `chargeIntent` (order) = `"DONE"`
- `chargeReceipt` (payment) = `"Accepted"`
- `charges` (payment) = `[{"account": "alice", "amount": 1000, "effectId": 1, "operationId": "saga-1:charge"}]`
- `dispatches` (order) = `0`
- `phase` (order) = `"done"`
- `reason` (order) = `"confirmation_rejected"`
- `refundIntent` (order) = `"ABSENT"`
- `refundReceipt` (payment) = `"None"`
- `refunds` (payment) = `[]`
- `releaseIntent` (order) = `"DONE"`
- `releaseOperationId` (inventory) = `"saga-1:release"`
- `releaseReceipt` (inventory) = `"Accepted"`
- `reservation` (inventory) = `{"operationId": "saga-1:reserve", "quantity": 2, "sku": "book"}`
- `reserveIntent` (order) = `"DONE"`
- `reserveReceipt` (inventory) = `"Accepted"`
- `status` (order) = `"CANCELLED"`
- `stock` (inventory) = `10`

### 1. State 1 → 2 · `Step_CreateOrder`

- Source mapping · ambiguous. participant `order`. boundary `commit`. atomic group `O1`. `order.create.commit` · `services/order/repository.py` · `Orders.create`. `outbox.intent.persist` · `services/order/outbox.py` · `persist`
- `phase` (order, durable) `"new"` → `"reserve"`
- `reserveIntent` (order, durable) `"ABSENT"` → `"READY"`
- `status` (order, durable) `"ABSENT"` → `"PENDING"`

### 2. State 2 → 3 · `Step_SelectIntent`

- Source mapping · ambiguous. participant `order`. boundary `local`. `order.recovery.resume` · `services/order/recovery.py` · `recover`. `outbox.pending.read` · `services/order/outbox.py` · `pending`. `order.compensation.start` · `services/order/saga.py` · `Saga.advance`
- `attempt` (order, volatile) `{"attempt": 0, "generation": 0, "operationId": ""}` → `{"attempt": 1, "generation": 0, "operationId": "saga-1:reserve"}`
- `worker` (order, volatile) `"idle"` → `"selected"`

### 3. State 3 → 4 · `Step_PrepareDispatch`

- Source mapping · mapped. participant `order`. boundary `commit`. atomic group `O2`. `order.dispatch.commit` · `services/order/repository.py` · `Orders.prepare_dispatch`
- `dispatches` (order, durable) `0` → `1`
- `worker` (order, volatile) `"selected"` → `"prepared"`

### 4. State 4 → 5 · `Step_SendRequest`

- Source mapping · ambiguous. participant `order`. boundary `send`. `outbox.dispatch.send` · `services/order/saga.py` · `Saga.advance`. `order.inventory.send` · `common/transport.py` · `Transport.send_command`. `order.payment.send` · `common/transport.py` · `Transport.send_command`
- `request` (network, channel) `{"attempt": 0, "generation": 0, "operationId": ""}` → `{"attempt": 1, "generation": 0, "operationId": "saga-1:reserve"}`
- `worker` (order, volatile) `"prepared"` → `"waiting"`

### 5. State 5 → 6 · `Step_ReceiveReserve`

- Source mapping · mapped. participant `inventory`. boundary `receive`. `inventory.reserve.receive` · `common/receiver.py` · `add_remote_routes.command`
- `inventoryPc` (inventory, volatile) `"idle"` → `"received"`
- `request` (network, channel) `{"attempt": 1, "generation": 0, "operationId": "saga-1:reserve"}` → `{"attempt": 0, "generation": 0, "operationId": ""}`
- `reserveExchange` (inventory, volatile) `{"attempt": 0, "generation": 0, "operationId": ""}` → `{"attempt": 1, "generation": 0, "operationId": "saga-1:reserve"}`

### 6. State 6 → 7 · `Step_CommitReserve`

- Source mapping · ambiguous. participant `inventory`. boundary `command_commit`. atomic group `I1`. `inventory.reserve.commit` · `services/inventory/repository.py` · `Inventory.apply`. `inventory.reserve.commit` · `common/runtime.py` · `Trial.transaction`. `inventory.reserve.effect` · `services/inventory/repository.py` · `Inventory.reserve`. `inventory.reserve.effect` · `services/inventory/repository.py` · `Inventory.apply`
- `inventoryPc` (inventory, volatile) `"received"` → `"committed"`
- `reservation` (inventory, durable) `{"operationId": "", "quantity": 0, "sku": ""}` → `{"operationId": "saga-1:reserve", "quantity": 2, "sku": "book"}`
- `reserveOutcome` (inventory, volatile) `"None"` → `"Accepted"`
- `reserveReceipt` (inventory, durable) `"None"` → `"Accepted"`
- `stock` (inventory, durable) `10` → `8`

### 7. State 7 → 8 · `Step_SendReserveResponse`

- Source mapping · ambiguous. participant `inventory`. boundary `reply`. `inventory.reserve.before_response` · `common/receiver.py` · `send_outcome`. `inventory.reserve.response` · `common/receiver.py` · `send_outcome`
- `inventoryPc` (inventory, volatile) `"committed"` → `"idle"`
- `reserveExchange` (inventory, volatile) `{"attempt": 1, "generation": 0, "operationId": "saga-1:reserve"}` → `{"attempt": 0, "generation": 0, "operationId": ""}`
- `reserveOutcome` (inventory, volatile) `"Accepted"` → `"None"`
- `response` (network, channel) `{"exchange": {"attempt": 0, "generation": 0, "operationId": ""}, "outcome": "None"}` → `{"exchange": {"attempt": 1, "generation": 0, "operationId": "saga-1:reserve"}, "outcome": "Accepted"}`

### 8. State 8 → 9 · `Step_DeliverResponse`

- Source mapping · ambiguous. participant `order`. boundary `receive_response`. `order.inventory.response` · `common/transport.py` · `Transport.exchange`. `order.payment.response` · `common/transport.py` · `Transport.exchange`
- `raw` (order, volatile) `{"exchange": {"attempt": 0, "generation": 0, "operationId": ""}, "outcome": "None"}` → `{"exchange": {"attempt": 1, "generation": 0, "operationId": "saga-1:reserve"}, "outcome": "Accepted"}`
- `response` (network, channel) `{"exchange": {"attempt": 1, "generation": 0, "operationId": "saga-1:reserve"}, "outcome": "Accepted"}` → `{"exchange": {"attempt": 0, "generation": 0, "operationId": ""}, "outcome": "None"}`
- `worker` (order, volatile) `"waiting"` → `"received"`

### 9. State 9 → 10 · `Step_LearnResponse`

- Source mapping · ambiguous. participant `order`. boundary `await`. `order.inventory.response` · `common/transport.py` · `Transport.exchange`. `order.payment.response` · `common/transport.py` · `Transport.exchange`
- `observation` (order, volatile, observation) `"None"` → `"Known(Accepted)"`
- `raw` (order, volatile) `{"exchange": {"attempt": 1, "generation": 0, "operationId": "saga-1:reserve"}, "outcome": "Accepted"}` → `{"exchange": {"attempt": 0, "generation": 0, "operationId": ""}, "outcome": "None"}`
- `worker` (order, volatile) `"received"` → `"known"`

### 10. State 10 → 11 · `Step_SettleResult`

- Source mapping · ambiguous. participant `order`. boundary `result_commit`. atomic group `O3`. `order.reserve.result.commit` · `services/order/saga.py` · `Saga.settle`. `order.charge.result.commit` · `services/order/saga.py` · `Saga.settle`. `outbox.dispatch.before_done` · `services/order/outbox.py` · `mark`. `outbox.intent.persist` · `services/order/outbox.py` · `persist`
- `attempt` (order, volatile) `{"attempt": 1, "generation": 0, "operationId": "saga-1:reserve"}` → `{"attempt": 0, "generation": 0, "operationId": ""}`
- `chargeIntent` (order, durable) `"ABSENT"` → `"READY"`
- `dispatches` (order, durable) `1` → `0`
- `observation` (order, volatile, observation) `"Known(Accepted)"` → `"None"`
- `phase` (order, durable) `"reserve"` → `"charge"`
- `reserveIntent` (order, durable) `"READY"` → `"DONE"`
- `worker` (order, volatile) `"known"` → `"idle"`

### 11. State 11 → 12 · `Step_SelectIntent`

- Source mapping · ambiguous. participant `order`. boundary `local`. `order.recovery.resume` · `services/order/recovery.py` · `recover`. `outbox.pending.read` · `services/order/outbox.py` · `pending`. `order.compensation.start` · `services/order/saga.py` · `Saga.advance`
- `attempt` (order, volatile) `{"attempt": 0, "generation": 0, "operationId": ""}` → `{"attempt": 1, "generation": 0, "operationId": "saga-1:charge"}`
- `worker` (order, volatile) `"idle"` → `"selected"`

### 12. State 12 → 13 · `Step_PrepareDispatch`

- Source mapping · mapped. participant `order`. boundary `commit`. atomic group `O2`. `order.dispatch.commit` · `services/order/repository.py` · `Orders.prepare_dispatch`
- `dispatches` (order, durable) `0` → `1`
- `worker` (order, volatile) `"selected"` → `"prepared"`

### 13. State 13 → 14 · `Step_SendRequest`

- Source mapping · ambiguous. participant `order`. boundary `send`. `outbox.dispatch.send` · `services/order/saga.py` · `Saga.advance`. `order.inventory.send` · `common/transport.py` · `Transport.send_command`. `order.payment.send` · `common/transport.py` · `Transport.send_command`
- `request` (network, channel) `{"attempt": 0, "generation": 0, "operationId": ""}` → `{"attempt": 1, "generation": 0, "operationId": "saga-1:charge"}`
- `worker` (order, volatile) `"prepared"` → `"waiting"`

### 14. State 14 → 15 · `Step_ReceiveCharge`

- Source mapping · mapped. participant `payment`. boundary `receive`. `payment.charge.receive` · `common/receiver.py` · `add_remote_routes.command`
- `chargeExchange` (payment, volatile) `{"attempt": 0, "generation": 0, "operationId": ""}` → `{"attempt": 1, "generation": 0, "operationId": "saga-1:charge"}`
- `paymentPc` (payment, volatile) `"idle"` → `"received"`
- `request` (network, channel) `{"attempt": 1, "generation": 0, "operationId": "saga-1:charge"}` → `{"attempt": 0, "generation": 0, "operationId": ""}`

### 15. State 15 → 16 · `Step_CommitCharge`

- Source mapping · ambiguous. participant `payment`. boundary `command_commit`. atomic group `P1`. `payment.charge.commit` · `services/payment/repository.py` · `Payment.apply`. `payment.charge.commit` · `common/runtime.py` · `Trial.transaction`. `payment.charge.effect` · `services/payment/repository.py` · `Payment.charge`. `payment.charge.effect` · `services/payment/repository.py` · `Payment.apply`
- `balance` (payment, durable) `10000` → `9000`
- `chargeOutcome` (payment, volatile) `"None"` → `"Accepted"`
- `chargeReceipt` (payment, durable) `"None"` → `"Accepted"`
- `charges` (payment, durable) `[]` → `[{"account": "alice", "amount": 1000, "effectId": 1, "operationId": "saga-1:charge"}]`
- `paymentPc` (payment, volatile) `"received"` → `"committed"`

### 16. State 16 → 17 · `Step_SendChargeResponse`

- Source mapping · ambiguous. participant `payment`. boundary `reply`. `payment.charge.before_response` · `common/receiver.py` · `send_outcome`. `payment.charge.response` · `common/receiver.py` · `send_outcome`
- `chargeExchange` (payment, volatile) `{"attempt": 1, "generation": 0, "operationId": "saga-1:charge"}` → `{"attempt": 0, "generation": 0, "operationId": ""}`
- `chargeOutcome` (payment, volatile) `"Accepted"` → `"None"`
- `paymentPc` (payment, volatile) `"committed"` → `"idle"`
- `response` (network, channel) `{"exchange": {"attempt": 0, "generation": 0, "operationId": ""}, "outcome": "None"}` → `{"exchange": {"attempt": 1, "generation": 0, "operationId": "saga-1:charge"}, "outcome": "Accepted"}`

### 17. State 17 → 18 · `Step_DeliverResponse`

- Source mapping · ambiguous. participant `order`. boundary `receive_response`. `order.inventory.response` · `common/transport.py` · `Transport.exchange`. `order.payment.response` · `common/transport.py` · `Transport.exchange`
- `raw` (order, volatile) `{"exchange": {"attempt": 0, "generation": 0, "operationId": ""}, "outcome": "None"}` → `{"exchange": {"attempt": 1, "generation": 0, "operationId": "saga-1:charge"}, "outcome": "Accepted"}`
- `response` (network, channel) `{"exchange": {"attempt": 1, "generation": 0, "operationId": "saga-1:charge"}, "outcome": "Accepted"}` → `{"exchange": {"attempt": 0, "generation": 0, "operationId": ""}, "outcome": "None"}`
- `worker` (order, volatile) `"waiting"` → `"received"`

### 18. State 18 → 19 · `Step_LearnResponse`

- Source mapping · ambiguous. participant `order`. boundary `await`. `order.inventory.response` · `common/transport.py` · `Transport.exchange`. `order.payment.response` · `common/transport.py` · `Transport.exchange`
- `observation` (order, volatile, observation) `"None"` → `"Known(Accepted)"`
- `raw` (order, volatile) `{"exchange": {"attempt": 1, "generation": 0, "operationId": "saga-1:charge"}, "outcome": "Accepted"}` → `{"exchange": {"attempt": 0, "generation": 0, "operationId": ""}, "outcome": "None"}`
- `worker` (order, volatile) `"received"` → `"known"`

### 19. State 19 → 20 · `Step_SettleResult`

- Source mapping · ambiguous. participant `order`. boundary `result_commit`. atomic group `O3`. `order.reserve.result.commit` · `services/order/saga.py` · `Saga.settle`. `order.charge.result.commit` · `services/order/saga.py` · `Saga.settle`. `outbox.dispatch.before_done` · `services/order/outbox.py` · `mark`. `outbox.intent.persist` · `services/order/outbox.py` · `persist`
- `attempt` (order, volatile) `{"attempt": 1, "generation": 0, "operationId": "saga-1:charge"}` → `{"attempt": 0, "generation": 0, "operationId": ""}`
- `chargeIntent` (order, durable) `"READY"` → `"DONE"`
- `dispatches` (order, durable) `1` → `0`
- `observation` (order, volatile, observation) `"Known(Accepted)"` → `"None"`
- `phase` (order, durable) `"charge"` → `"confirm"`
- `worker` (order, volatile) `"known"` → `"idle"`

### 20. State 20 → 21 · `Step_RejectConfirmation`

- Source mapping · ambiguous. participant `order`. boundary `commit`. atomic group `O4`. `order.confirm.reject.commit` · `services/order/saga.py` · `Saga.confirm`. `order.confirm.reject.commit` · `services/order/repository.py` · `Orders.transition`. `outbox.intent.persist` · `services/order/outbox.py` · `persist`
- `phase` (order, durable) `"confirm"` → `"release"`
- `reason` (order, durable) `"None"` → `"confirmation_rejected"`
- `releaseIntent` (order, durable) `"ABSENT"` → `"READY"`
- `status` (order, durable) `"PENDING"` → `"COMPENSATING"`

### 21. State 21 → 22 · `Step_SelectIntent`

- Source mapping · ambiguous. participant `order`. boundary `local`. `order.recovery.resume` · `services/order/recovery.py` · `recover`. `outbox.pending.read` · `services/order/outbox.py` · `pending`. `order.compensation.start` · `services/order/saga.py` · `Saga.advance`
- `attempt` (order, volatile) `{"attempt": 0, "generation": 0, "operationId": ""}` → `{"attempt": 1, "generation": 0, "operationId": "saga-1:release"}`
- `worker` (order, volatile) `"idle"` → `"selected"`

### 22. State 22 → 23 · `Step_PrepareDispatch`

- Source mapping · mapped. participant `order`. boundary `commit`. atomic group `O2`. `order.dispatch.commit` · `services/order/repository.py` · `Orders.prepare_dispatch`
- `dispatches` (order, durable) `0` → `1`
- `worker` (order, volatile) `"selected"` → `"prepared"`

### 23. State 23 → 24 · `Step_SendRequest`

- Source mapping · ambiguous. participant `order`. boundary `send`. `outbox.dispatch.send` · `services/order/saga.py` · `Saga.advance`. `order.inventory.send` · `common/transport.py` · `Transport.send_command`. `order.payment.send` · `common/transport.py` · `Transport.send_command`
- `request` (network, channel) `{"attempt": 0, "generation": 0, "operationId": ""}` → `{"attempt": 1, "generation": 0, "operationId": "saga-1:release"}`
- `worker` (order, volatile) `"prepared"` → `"waiting"`

### 24. State 24 → 25 · `Step_ReceiveRelease`

- Source mapping · mapped. participant `inventory`. boundary `receive`. `inventory.release.receive` · `common/receiver.py` · `add_remote_routes.command`
- `inventoryPc` (inventory, volatile) `"idle"` → `"received"`
- `releaseExchange` (inventory, volatile) `{"attempt": 0, "generation": 0, "operationId": ""}` → `{"attempt": 1, "generation": 0, "operationId": "saga-1:release"}`
- `request` (network, channel) `{"attempt": 1, "generation": 0, "operationId": "saga-1:release"}` → `{"attempt": 0, "generation": 0, "operationId": ""}`

### 25. State 25 → 26 · `Step_CommitRelease`

- Source mapping · ambiguous. participant `inventory`. boundary `command_commit`. atomic group `I2`. `inventory.release.commit` · `services/inventory/repository.py` · `Inventory.apply`. `inventory.release.commit` · `common/runtime.py` · `Trial.transaction`. `inventory.release.effect` · `services/inventory/repository.py` · `Inventory.release`. `inventory.release.effect` · `services/inventory/repository.py` · `Inventory.apply`
- `inventoryPc` (inventory, volatile) `"received"` → `"releaseCommitted"`
- `releaseOperationId` (inventory, durable) `""` → `"saga-1:release"`
- `releaseOutcome` (inventory, volatile) `"None"` → `"Accepted"`
- `releaseReceipt` (inventory, durable) `"None"` → `"Accepted"`
- `stock` (inventory, durable) `8` → `10`

### 26. State 26 → 27 · `Step_SendReleaseResponse`

- Source mapping · ambiguous. participant `inventory`. boundary `reply`. `inventory.release.before_response` · `common/receiver.py` · `send_outcome`. `inventory.release.response` · `common/receiver.py` · `send_outcome`
- `inventoryPc` (inventory, volatile) `"releaseCommitted"` → `"idle"`
- `releaseExchange` (inventory, volatile) `{"attempt": 1, "generation": 0, "operationId": "saga-1:release"}` → `{"attempt": 0, "generation": 0, "operationId": ""}`
- `releaseOutcome` (inventory, volatile) `"Accepted"` → `"None"`
- `response` (network, channel) `{"exchange": {"attempt": 0, "generation": 0, "operationId": ""}, "outcome": "None"}` → `{"exchange": {"attempt": 1, "generation": 0, "operationId": "saga-1:release"}, "outcome": "Accepted"}`

### 27. State 27 → 28 · `Step_DeliverResponse`

- Source mapping · ambiguous. participant `order`. boundary `receive_response`. `order.inventory.response` · `common/transport.py` · `Transport.exchange`. `order.payment.response` · `common/transport.py` · `Transport.exchange`
- `raw` (order, volatile) `{"exchange": {"attempt": 0, "generation": 0, "operationId": ""}, "outcome": "None"}` → `{"exchange": {"attempt": 1, "generation": 0, "operationId": "saga-1:release"}, "outcome": "Accepted"}`
- `response` (network, channel) `{"exchange": {"attempt": 1, "generation": 0, "operationId": "saga-1:release"}, "outcome": "Accepted"}` → `{"exchange": {"attempt": 0, "generation": 0, "operationId": ""}, "outcome": "None"}`
- `worker` (order, volatile) `"waiting"` → `"received"`

### 28. State 28 → 29 · `Step_LearnResponse`

- Source mapping · ambiguous. participant `order`. boundary `await`. `order.inventory.response` · `common/transport.py` · `Transport.exchange`. `order.payment.response` · `common/transport.py` · `Transport.exchange`
- `observation` (order, volatile, observation) `"None"` → `"Known(Accepted)"`
- `raw` (order, volatile) `{"exchange": {"attempt": 1, "generation": 0, "operationId": "saga-1:release"}, "outcome": "Accepted"}` → `{"exchange": {"attempt": 0, "generation": 0, "operationId": ""}, "outcome": "None"}`
- `worker` (order, volatile) `"received"` → `"known"`

### 29. State 29 → 30 · `Step_SettleRelease`

- Source mapping · ambiguous. participant `order`. boundary `result_commit`. atomic group `O3`. `order.release.result.commit` · `services/order/saga.py` · `Saga.settle`. `order.release.result.commit` · `services/order/repository.py` · `Orders.transition`. `outbox.dispatch.before_done` · `services/order/outbox.py` · `mark`
- `attempt` (order, volatile) `{"attempt": 1, "generation": 0, "operationId": "saga-1:release"}` → `{"attempt": 0, "generation": 0, "operationId": ""}`
- `dispatches` (order, durable) `1` → `0`
- `observation` (order, volatile, observation) `"Known(Accepted)"` → `"None"`
- `phase` (order, durable) `"release"` → `"cancel"`
- `releaseIntent` (order, durable) `"READY"` → `"DONE"`
- `worker` (order, volatile) `"known"` → `"idle"`

### 30. State 30 → 31 · `Step_CancelOrder`

- Source mapping · ambiguous. participant `order`. boundary `commit`. atomic group `O5`. `order.cancel.commit` · `services/order/saga.py` · `Saga.advance`. `order.cancel.commit` · `services/order/repository.py` · `Orders.transition`
- `phase` (order, durable) `"cancel"` → `"done"`
- `status` (order, durable) `"COMPENSATING"` → `"CANCELLED"`
