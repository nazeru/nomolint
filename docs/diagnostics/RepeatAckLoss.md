# Nomolint diagnostic report

**Safety invariant violation**

This report describes a formal model. Source mappings identify code associated with model actions. Establishing a violation in the application requires runtime evidence.

- `Check_UniqueSeat` · Safety invariant violation · 1 TLC report(s)
  - TLA+ `Check_UniqueSeat == (Cardinality({business.assignments[idx_0].seat : idx_0 \in DOMAIN business.assignments}) = Len(business.assignments))`

## Check

- Module `GeneratedAckLoss`
- Model file `GeneratedAckLoss.tla`
- Configuration file `RepeatAckLoss.cfg`
- Trace file `RepeatAckLoss.trace.json`
- Source map file `GeneratedAckLoss.map.json`
- Specification `Spec`
- TLC `TLC2 Version 2026.12.16.022133 (rev: 7c00e6c)`
- Exit code `12`
- Generated states `15`
- Distinct states `14`
- States left on queue `0`
- Exhaustive `no`
- Wall time (seconds) `9.203`
- TLC elapsed `08s`
- Configured invariants `TypeOK`, `Check_UniqueSeat`, `Check_GrantBacked`

### Model parameters

- `rememberDecision` = `FALSE`

### Fault rules

- `F2` with budget 1 at `AllocateSeat`

## Counterexample

First failure of `Check_UniqueSeat` at transition 9 into state 10.

Initial observations `caller` = `"ready"`.

Generated fault-rule transitions · step 4 `Step_DropAfterAllocateSeat` (`F2`).

### Durable values at state 10

- `accessState` (access) = `"REQUESTED"`
- `assignments` (allocator) = `[{"key": "grant:17", "seat": "editor-1", "serial": 1, "user": "mira"}, {"key": "grant:17", "seat": "editor-1", "serial": 2, "user": "mira"}]`
- `savedKey` (allocator) = `""`

### 1. State 1 → 2 · `Step_RequestSeat`

- Source mapping · synthetic. participant `access`. boundary `send`. `access.request` · `synthetic`
- `caller` (access, volatile, observation) `"ready"` → `"waiting"`
- `pending` (access, volatile) `{"attempt": 0, "key": ""}` → `{"attempt": 1, "key": "grant:17"}`
- `request` (network, channel) `{"attempt": 0, "key": ""}` → `{"attempt": 1, "key": "grant:17"}`

### 2. State 2 → 3 · `Step_TakeRequest`

- Source mapping · synthetic. participant `allocator`. boundary `receive`. `allocator.receive` · `synthetic`
- `handler` (allocator, volatile) `"idle"` → `"received"`
- `incoming` (allocator, volatile) `{"attempt": 0, "key": ""}` → `{"attempt": 1, "key": "grant:17"}`
- `request` (network, channel) `{"attempt": 1, "key": "grant:17"}` → `{"attempt": 0, "key": ""}`

### 3. State 3 → 4 · `Step_AllocateSeat`

- Source mapping · synthetic. participant `allocator`. boundary `command_commit`. atomic group `Allocation`. `allocator.allocate` · `synthetic`
- `assignments` (allocator, durable) `[]` → `[{"key": "grant:17", "seat": "editor-1", "serial": 1, "user": "mira"}]`
- `handler` (allocator, volatile) `"received"` → `"committed"`

### 4. State 4 → 5 · `Step_DropAfterAllocateSeat`

- Source mapping · synthetic. participant `allocator`. boundary `post_commit_pre_reply`. `allocator.allocate` · `synthetic`
- Generated transition by rule `F2`
- Injection point after `AllocateSeat` · synthetic. participant `allocator`. boundary `command_commit`. atomic group `Allocation`. `allocator.allocate` · `synthetic`
- Participant observations are unchanged at this step.
- `handler` (allocator, volatile) `"committed"` → `"idle"`
- `incoming` (allocator, volatile) `{"attempt": 1, "key": "grant:17"}` → `{"attempt": 0, "key": ""}`
- `lossesLeft` (system) `1` → `0`
- `lost` (network, channel) `{"attempt": 0, "key": ""}` → `{"attempt": 1, "key": "grant:17"}`

### 5. State 5 → 6 · `Step_Timeout`

- Source mapping · synthetic. participant `access`. boundary `timeout`. `access.timeout` · `synthetic`
- `caller` (access, volatile, observation) `"waiting"` → `"unknown"`
- `lost` (network, channel) `{"attempt": 1, "key": "grant:17"}` → `{"attempt": 0, "key": ""}`

### 6. State 6 → 7 · `Step_Retry`

- Source mapping · synthetic. participant `access`. boundary `local`. `access.retry` · `synthetic`
- `caller` (access, volatile, observation) `"unknown"` → `"ready"`

### 7. State 7 → 8 · `Step_RequestSeat`

- Source mapping · synthetic. participant `access`. boundary `send`. `access.request` · `synthetic`
- `caller` (access, volatile, observation) `"ready"` → `"waiting"`
- `pending` (access, volatile) `{"attempt": 1, "key": "grant:17"}` → `{"attempt": 2, "key": "grant:17"}`
- `request` (network, channel) `{"attempt": 0, "key": ""}` → `{"attempt": 2, "key": "grant:17"}`

### 8. State 8 → 9 · `Step_TakeRequest`

- Source mapping · synthetic. participant `allocator`. boundary `receive`. `allocator.receive` · `synthetic`
- `handler` (allocator, volatile) `"idle"` → `"received"`
- `incoming` (allocator, volatile) `{"attempt": 0, "key": ""}` → `{"attempt": 2, "key": "grant:17"}`
- `request` (network, channel) `{"attempt": 2, "key": "grant:17"}` → `{"attempt": 0, "key": ""}`

### 9. State 9 → 10 · `Step_AllocateSeat`

- Source mapping · synthetic. participant `allocator`. boundary `command_commit`. atomic group `Allocation`. `allocator.allocate` · `synthetic`
- `assignments` (allocator, durable) `[{"key": "grant:17", "seat": "editor-1", "serial": 1, "user": "mira"}]` → `[{"key": "grant:17", "seat": "editor-1", "serial": 1, "user": "mira"}, {"key": "grant:17", "seat": "editor-1", "serial": 2, "user": "mira"}]`
- `handler` (allocator, volatile) `"received"` → `"committed"`
