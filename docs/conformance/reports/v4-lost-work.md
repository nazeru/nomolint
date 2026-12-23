# Trace Conformance — CONFORMANT

## Run and model

- Run `{"id": "30a68975-ccb4-42be-95ec-2f061b301501", "implementation": "V4", "provenance": {"files": {"inventory.jsonl": "dc98307a28a4863b0c0b1661dfe271c5deb336045bca86cd9c8222d5a05fcc88", "observations.json": "a993258d04a47607770014e1cb840797f567f9f8c7ea46b52b1ad9489f644461", "order.jsonl": "308e163c3967f7d7280dc9e7c95d9f36a0d637004fe9a7687d0ff87c2d17388d", "payment.jsonl": "38f3877a68463069fee8cbf175f1ae47d8252d7dbdaab5e0f0020a5af9ea1121"}, "kind": "real", "scenario": {"faults": [{"action": "order.create.between_order_and_outbox", "occurrence": 1, "type": "crash"}], "scenario": "v4-lost-work", "variant": "V4"}}, "saga": "d1450221-a913-4d43-ba28-8d5eb65706d1"}`
- Model `{"case": "V4CreationCrash", "faultRules": [{"boundaries": ["AfterCreation", "BetweenCommits"], "budget": 1, "counter": "crashesLeft", "limit": "crashBudget", "rule": "F3"}], "inputs": {"initialBalance": 10000, "initialStock": 10, "rejectConfirmation": false}, "module": "GeneratedCreationCrash", "moduleSha256": "34e0e80d45ddf93b9564571c078247631d072c62b65d9f56c2e18e9385e9f0e0", "plan": "CreationCrash", "policies": {"assumeTimeoutFailed": false, "atomicCreation": false, "claimOnce": false, "idempotentCharge": true, "refundOnRejection": true}, "variant": "V4"}`

## Business invariants

- observed `{"status": "passed", "violations": []}`
- witness `{"status": "passed", "violations": []}`

## Search

- 9.14 s of 90 s
- Prefix 4, conformance, witness, 9.125 s, 5 distinct states

## Observations

- `"order.jsonl:7"` `["order.jsonl:7"]` → `["Step_CreateOrder", "Step_CreateWithoutIntent"]`, observed `{"after.phase": "reserve", "after.status": "PENDING"}`, predicates `["status' = \"PENDING\"", "phase' = \"reserve\""]`
- `"order.jsonl:8"` `["order.jsonl:8"]` → `["Step_CrashBetweenCommits"]`, observed `{}`, predicates `[]`
- `"order.jsonl:9"` `["order.jsonl:9"]` → `["Step_RestartOrder"]`, observed `{}`, predicates `[]`
- `"final_http"` `["observations.json#final_http"]` → `["@state"]`, observed `{"after.balance": 10000, "after.chargeIntent": "ABSENT", "after.charges": [], "after.dispatches": 0, "after.phase": "reserve", "after.reason": "None", "after.refundIntent": "ABSENT", "after.refunds": [], "after.releaseIntent": "ABSENT", "after.reservation.operationId": "", "after.reserveIntent": "ABSENT", "after.status": "PENDING", "after.stock": 10}`, predicates `["status' = \"PENDING\"", "phase' = \"reserve\"", "reason' = \"None\"", "dispatches' = 0", "stock' = 10", "balance' = 10000", "charges' = <<>>", "refunds' = <<>>", "reservation'.operationId = \"\"", "reserveIntent' = \"ABSENT\"", "chargeIntent' = \"ABSENT\"", "refundIntent' = \"ABSENT\"", "releaseIntent' = \"ABSENT\""]`

## Compatible path

- 1 `null` `null` `[]`
- 2 `"Step_CreateWithoutIntent"` `"order.jsonl:7"` `[{"action_id": "order.create.commit", "file": "services/order/repository.py", "function": "Orders.create"}]`
- 3 `"Step_CrashBetweenCommits"` `"order.jsonl:8"` `[{"action_id": "order.create.between_order_and_outbox", "file": "services/order/repository.py", "function": "Orders.create"}]`
- 4 `"Step_RestartOrder"` `"order.jsonl:9"` `[{"action_id": "order.process.start", "file": "common/runtime.py", "function": "Trial.start"}]`
- 5 `"@state"` `"final_http"` `[]`
