# Nomolint diagnostic report

**WorkAvailable violation**

This report describes a formal model. Source mappings identify code associated with model actions. Establishing a violation in the application requires runtime evidence.

- `WorkAvailable` · WorkAvailable violation · 1 TLC report(s)
  - TLA+ `WorkAvailable == (Created /\ ~Terminal) => ENABLED <<Work>>_vars`

## Check

- Module `GeneratedCreationCrash`
- Model file `GeneratedCreationCrash.tla`
- Configuration file `V4CreationCrash.work.cfg`
- Trace file `V4CreationCrash.work.trace.json`
- Source map file `GeneratedCreationCrash.map.json`
- Specification `Spec`
- TLC `TLC2 Version 2026.12.16.022133 (rev: 7c00e6c)`
- Exit code `12`
- Generated states `6`
- Distinct states `6`
- States left on queue `1`
- Exhaustive `no`
- Wall time (seconds) `9.469`
- TLC elapsed `08s`
- Configured invariants `WorkAvailable`

### Model parameters

- `initialStock` = `10`
- `initialBalance` = `10000`
- `rejectConfirmation` = `FALSE`
- `idempotentCharge` = `TRUE`
- `assumeTimeoutFailed` = `FALSE`
- `refundOnRejection` = `TRUE`
- `atomicCreation` = `FALSE`
- `claimOnce` = `FALSE`

### Fault rules

- `F3` with budget 1 at `AfterCreation`, `BetweenCommits`

## Counterexample

First failure of `WorkAvailable` at transition 3 into state 4.

Initial observations `observation` = `"None"`.

Generated fault-rule transitions · step 2 `Step_CrashBetweenCommits` (`F3`), step 3 `Step_RestartOrder` (`F3`).

### Durable values at state 4

- `balance` (payment) = `10000`
- `chargeIntent` (order) = `"ABSENT"`
- `chargeReceipt` (payment) = `"None"`
- `charges` (payment) = `[]`
- `dispatches` (order) = `0`
- `phase` (order) = `"reserve"`
- `reason` (order) = `"None"`
- `refundIntent` (order) = `"ABSENT"`
- `refundReceipt` (payment) = `"None"`
- `refunds` (payment) = `[]`
- `releaseIntent` (order) = `"ABSENT"`
- `releaseOperationId` (inventory) = `""`
- `releaseReceipt` (inventory) = `"None"`
- `reservation` (inventory) = `{"operationId": "", "quantity": 0, "sku": ""}`
- `reserveIntent` (order) = `"ABSENT"`
- `reserveReceipt` (inventory) = `"None"`
- `status` (order) = `"PENDING"`
- `stock` (inventory) = `10`

### 1. State 1 → 2 · `Step_CreateWithoutIntent`

- Source mapping · mapped. participant `order`. boundary `commit`. atomic group `O1a`. `order.create.commit` · `services/order/repository.py` · `Orders.create`
- `armedCreateWithoutIntent` (order, system) `false` → `true`
- `phase` (order, durable) `"new"` → `"reserve"`
- `status` (order, durable) `"ABSENT"` → `"PENDING"`
- `worker` (order, volatile) `"idle"` → `"writingIntent"`

### 2. State 2 → 3 · `Step_CrashBetweenCommits`

- Source mapping · mapped. participant `order`. boundary `between_commits`. `order.create.between_order_and_outbox` · `services/order/repository.py` · `Orders.create`
- Generated transition by rule `F3` at `BetweenCommits`
- Injection point after `CreateWithoutIntent` · mapped. participant `order`. boundary `commit`. atomic group `O1a`. `order.create.commit` · `services/order/repository.py` · `Orders.create`
- Participant observations are unchanged at this step.
- `armedCreateWithoutIntent` (order, system) `true` → `false`
- `crashesLeft` (system) `1` → `0`
- `runningOrder` (order, system) `true` → `false`
- `worker` (order, volatile) `"writingIntent"` → `"idle"`

### 3. State 3 → 4 · `Step_RestartOrder`

- Source mapping · mapped. participant `order`. boundary `restart`. `order.process.start` · `common/runtime.py` · `Trial.start`
- Generated transition by rule `F3`
- Participant observations are unchanged at this step.
- `generationOrder` (order, system) `0` → `1`
- `runningOrder` (order, system) `false` → `true`
