# Nomolint diagnostic report

**Safety invariant violation**

This report describes a formal model. Source mappings identify code associated with model actions. Establishing a violation in the application requires runtime evidence.

- `Check_NoDoubleCharge` · Safety invariant violation · 1 TLC report(s)
  - TLA+ `Check_NoDoubleCharge == (Cardinality({business.charges[idx_3].operationId : idx_3 \in DOMAIN business.charges}) = Len(business.charges))`

## Check

- Module `GeneratedResponseLoss`
- Model file `GeneratedResponseLoss.tla`
- Configuration file `V3ResponseLoss.cfg`
- Trace file `V3ResponseLoss.trace.json`
- Source map file `GeneratedResponseLoss.map.json`
- Specification `Spec`
- TLC `TLC2 Version 2026.12.16.022133 (rev: 7c00e6c)`
- Exit code `12`
- Generated states `29`
- Distinct states `28`
- States left on queue `0`
- Exhaustive `no`
- Wall time (seconds) `9.484`
- TLC elapsed `09s`
- Configured invariants `TypeOK`, `Check_PaymentConsistency`, `Check_InventoryConsistency`, `Check_NoDoubleCharge`, `Check_NonNegativeStock`, `Check_CompensationConsistency`, `Check_NoDoubleRefund`, `Check_NonNegativeBalance`, `Check_StockConservation`, `Check_BalanceConservation`, `Check_EffectIdentity`, `Check_RefundLink`

### Model parameters

- `initialStock` = `10`
- `initialBalance` = `10000`
- `rejectConfirmation` = `FALSE`
- `idempotentCharge` = `FALSE`
- `assumeTimeoutFailed` = `FALSE`
- `refundOnRejection` = `TRUE`
- `atomicCreation` = `TRUE`
- `claimOnce` = `FALSE`

### Fault rules

- `F2` with budget 1 at `CommitCharge`

## Counterexample

First failure of `Check_NoDoubleCharge` at transition 22 into state 23.

Initial observations `observation` = `"None"`.

Generated fault-rule transitions · step 16 `Step_DropAfterCommitCharge` (`F2`).

### Durable values at state 23

- `balance` (payment) = `8000`
- `chargeIntent` (order) = `"READY"`
- `chargeReceipt` (payment) = `"None"`
- `charges` (payment) = `[{"account": "alice", "amount": 1000, "effectId": 1, "operationId": "saga-1:charge"}, {"account": "alice", "amount": 1000, "effectId": 2, "operationId": "saga-1:charge"}]`
- `dispatches` (order) = `2`
- `phase` (order) = `"charge"`
- `reason` (order) = `"None"`
- `refundIntent` (order) = `"ABSENT"`
- `refundReceipt` (payment) = `"None"`
- `refunds` (payment) = `[]`
- `releaseIntent` (order) = `"ABSENT"`
- `releaseOperationId` (inventory) = `""`
- `releaseReceipt` (inventory) = `"None"`
- `reservation` (inventory) = `{"operationId": "saga-1:reserve", "quantity": 2, "sku": "book"}`
- `reserveIntent` (order) = `"DONE"`
- `reserveReceipt` (inventory) = `"Accepted"`
- `status` (order) = `"PENDING"`
- `stock` (inventory) = `8`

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
- `charges` (payment, durable) `[]` → `[{"account": "alice", "amount": 1000, "effectId": 1, "operationId": "saga-1:charge"}]`
- `paymentPc` (payment, volatile) `"received"` → `"committed"`

### 16. State 16 → 17 · `Step_DropAfterCommitCharge`

- Source mapping · mapped. participant `payment`. boundary `post_commit_pre_reply`. `payment.charge.commit` · `common/receiver.py` · `add_remote_routes.command`
- Generated transition by rule `F2`
- Injection point after `CommitCharge` · ambiguous. participant `payment`. boundary `command_commit`. atomic group `P1`. `payment.charge.commit` · `services/payment/repository.py` · `Payment.apply`. `payment.charge.commit` · `common/runtime.py` · `Trial.transaction`. `payment.charge.effect` · `services/payment/repository.py` · `Payment.charge`. `payment.charge.effect` · `services/payment/repository.py` · `Payment.apply`
- Participant observations are unchanged at this step.
- `chargeExchange` (payment, volatile) `{"attempt": 1, "generation": 0, "operationId": "saga-1:charge"}` → `{"attempt": 0, "generation": 0, "operationId": ""}`
- `chargeOutcome` (payment, volatile) `"Accepted"` → `"None"`
- `lossesLeft` (system) `1` → `0`
- `paymentPc` (payment, volatile) `"committed"` → `"idle"`
- `suppressedExchange` (network, channel) `{"attempt": 0, "generation": 0, "operationId": ""}` → `{"attempt": 1, "generation": 0, "operationId": "saga-1:charge"}`

### 17. State 17 → 18 · `Step_Timeout`

- Source mapping · ambiguous. participant `order`. boundary `timeout`. `order.inventory.timeout` · `common/transport.py` · `Transport.failed`. `order.payment.timeout` · `common/transport.py` · `Transport.failed`
- `observation` (order, volatile, observation) `"None"` → `"Unknown(timeout)"`
- `suppressedExchange` (network, channel) `{"attempt": 1, "generation": 0, "operationId": "saga-1:charge"}` → `{"attempt": 0, "generation": 0, "operationId": ""}`
- `worker` (order, volatile) `"waiting"` → `"timedOut"`

### 18. State 18 → 19 · `Step_Retry`

- Source mapping · ambiguous. participant `order`. boundary `local`. `order.recovery.resume` · `services/order/recovery.py` · `recover`. `outbox.pending.read` · `services/order/outbox.py` · `pending`. `order.retry` · `services/order/saga.py` · `Saga.advance`. `order.compensation.start` · `services/order/saga.py` · `Saga.advance`
- `attempt` (order, volatile) `{"attempt": 1, "generation": 0, "operationId": "saga-1:charge"}` → `{"attempt": 2, "generation": 0, "operationId": "saga-1:charge"}`
- `observation` (order, volatile, observation) `"Unknown(timeout)"` → `"None"`
- `worker` (order, volatile) `"timedOut"` → `"selected"`

### 19. State 19 → 20 · `Step_PrepareDispatch`

- Source mapping · mapped. participant `order`. boundary `commit`. atomic group `O2`. `order.dispatch.commit` · `services/order/repository.py` · `Orders.prepare_dispatch`
- `dispatches` (order, durable) `1` → `2`
- `worker` (order, volatile) `"selected"` → `"prepared"`

### 20. State 20 → 21 · `Step_SendRequest`

- Source mapping · ambiguous. participant `order`. boundary `send`. `outbox.dispatch.send` · `services/order/saga.py` · `Saga.advance`. `order.inventory.send` · `common/transport.py` · `Transport.send_command`. `order.payment.send` · `common/transport.py` · `Transport.send_command`
- `request` (network, channel) `{"attempt": 0, "generation": 0, "operationId": ""}` → `{"attempt": 2, "generation": 0, "operationId": "saga-1:charge"}`
- `worker` (order, volatile) `"prepared"` → `"waiting"`

### 21. State 21 → 22 · `Step_ReceiveCharge`

- Source mapping · mapped. participant `payment`. boundary `receive`. `payment.charge.receive` · `common/receiver.py` · `add_remote_routes.command`
- `chargeExchange` (payment, volatile) `{"attempt": 0, "generation": 0, "operationId": ""}` → `{"attempt": 2, "generation": 0, "operationId": "saga-1:charge"}`
- `paymentPc` (payment, volatile) `"idle"` → `"received"`
- `request` (network, channel) `{"attempt": 2, "generation": 0, "operationId": "saga-1:charge"}` → `{"attempt": 0, "generation": 0, "operationId": ""}`

### 22. State 22 → 23 · `Step_CommitCharge`

- Source mapping · ambiguous. participant `payment`. boundary `command_commit`. atomic group `P1`. `payment.charge.commit` · `services/payment/repository.py` · `Payment.apply`. `payment.charge.commit` · `common/runtime.py` · `Trial.transaction`. `payment.charge.effect` · `services/payment/repository.py` · `Payment.charge`. `payment.charge.effect` · `services/payment/repository.py` · `Payment.apply`
- `balance` (payment, durable) `9000` → `8000`
- `chargeOutcome` (payment, volatile) `"None"` → `"Accepted"`
- `charges` (payment, durable) `[{"account": "alice", "amount": 1000, "effectId": 1, "operationId": "saga-1:charge"}]` → `[{"account": "alice", "amount": 1000, "effectId": 1, "operationId": "saga-1:charge"}, {"account": "alice", "amount": 1000, "effectId": 2, "operationId": "saga-1:charge"}]`
- `paymentPc` (payment, volatile) `"received"` → `"committed"`
