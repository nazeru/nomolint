# Nomolint diagnostic report

**LIVE-01 violation**

This report describes a formal model. Source mappings identify code associated with model actions. Establishing a violation in the application requires runtime evidence.

- `Live01` · LIVE-01 violation · 1 TLC report(s)
  - TLA+ `Live01 == Created ~> Terminal`

## Check

- Module `GeneratedRequestLoss`
- Model file `GeneratedRequestLoss.tla`
- Configuration file `V2RequestLoss.live.cfg`
- Trace file `V2RequestLoss.live.trace.json`
- Source map file `GeneratedRequestLoss.map.json`
- Specification `FairSpec`
- TLC `TLC2 Version 2026.12.16.022133 (rev: 7c00e6c)`
- Exit code `13`
- Generated states `25`
- Distinct states `23`
- States left on queue `0`
- Exhaustive `no`
- Wall time (seconds) `9.469`
- TLC elapsed `09s`
- Configured temporal properties `Live01`

### Model parameters

- `initialStock` = `10`
- `initialBalance` = `10000`
- `rejectConfirmation` = `FALSE`
- `idempotentCharge` = `TRUE`
- `assumeTimeoutFailed` = `FALSE`
- `refundOnRejection` = `TRUE`
- `atomicCreation` = `TRUE`
- `claimOnce` = `TRUE`

### Fault rules

- `F1` with budget 1 at `ReserveFirst`

## Counterexample

Prefix states 1 → 2 → 3 → 4 → 5 → 6.

Cycle states 6 → 6 (stuttering).

Initial observations `observation` = `"None"`.

Generated fault-rule transitions · step 4 `Step_DropRequestReserveFirst` (`F1`).

### Durable values at state 6

- `balance` (payment) = `10000`
- `chargeIntent` (order) = `"ABSENT"`
- `chargeReceipt` (payment) = `"None"`
- `charges` (payment) = `[]`
- `dispatches` (order) = `1`
- `phase` (order) = `"reserve"`
- `reason` (order) = `"None"`
- `refundIntent` (order) = `"ABSENT"`
- `refundReceipt` (payment) = `"None"`
- `refunds` (payment) = `[]`
- `releaseIntent` (order) = `"ABSENT"`
- `releaseOperationId` (inventory) = `""`
- `releaseReceipt` (inventory) = `"None"`
- `reservation` (inventory) = `{"operationId": "", "quantity": 0, "sku": ""}`
- `reserveIntent` (order) = `"CLAIMED"`
- `reserveReceipt` (inventory) = `"None"`
- `status` (order) = `"PENDING"`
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
- `reserveIntent` (order, durable) `"READY"` → `"CLAIMED"`
- `worker` (order, volatile) `"selected"` → `"prepared"`

### 4. State 4 → 5 · `Step_DropRequestReserveFirst`

- Source mapping · mapped. participant `order`. boundary `pre_delivery`. `order.inventory.send` · `common/transport.py` · `Transport.send_command`
- Generated transition by rule `F1` at `ReserveFirst`
- Injection point instead of `SendRequest` · ambiguous. participant `order`. boundary `send`. `outbox.dispatch.send` · `services/order/saga.py` · `Saga.advance`. `order.inventory.send` · `common/transport.py` · `Transport.send_command`. `order.payment.send` · `common/transport.py` · `Transport.send_command`
- Participant observations are unchanged at this step.
- `requestsLeft` (system) `1` → `0`
- `suppressedExchange` (network, channel) `{"attempt": 0, "generation": 0, "operationId": ""}` → `{"attempt": 1, "generation": 0, "operationId": "saga-1:reserve"}`
- `worker` (order, volatile) `"prepared"` → `"waiting"`

### 5. State 5 → 6 · `Step_Timeout`

- Source mapping · ambiguous. participant `order`. boundary `timeout`. `order.inventory.timeout` · `common/transport.py` · `Transport.failed`. `order.payment.timeout` · `common/transport.py` · `Transport.failed`
- `observation` (order, volatile, observation) `"None"` → `"Unknown(timeout)"`
- `suppressedExchange` (network, channel) `{"attempt": 1, "generation": 0, "operationId": "saga-1:reserve"}` → `{"attempt": 0, "generation": 0, "operationId": ""}`
- `worker` (order, volatile) `"waiting"` → `"timedOut"`

### 6. State 6 → 6 · Stuttering

The model remains in the same state indefinitely.
