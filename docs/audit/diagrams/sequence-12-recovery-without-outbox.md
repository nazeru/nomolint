# Восстановление без Outbox

[HTTP-снимки и параметры](../evidence/scenarios/p01-v9-order-restart/observations.json) · [границы SQL](../transaction-boundaries.md) · [каталог действий](../semantic-actions.md)

Устойчивые фаза и квитанция достаточны для V9, повторного POST Charge нет. V1 после эквивалентного перезапуска не запускает scan, см. 07 и раздел о восстановлении.

```mermaid
sequenceDiagram
    participant C as Клиент / контроллер
    participant O as Order HTTP / worker
    participant D as SQLite Order
    participant I as Inventory HTTP
    participant A as SQLite Inventory
    participant P as Payment HTTP
    participant B as SQLite Payment
    C->>O: POST /orders · order.create.receive
    O->>D: order.create.commit.begin · BEGIN IMMEDIATE
    Note over D: INSERT orders PENDING/reserve
    D-->>O: order.create.commit · commit
    O-->>C: order.create.response · 202
    O->>I: order.reconcile.send → inventory.operation.receive · GET /operations
    I->>A: inventory.operation.read · SELECT receipt
    A-->>I: записи пока нет
    I-->>O: inventory.operation.response → order.reconcile.response · null
    O->>D: order.dispatch.commit.begin · BEGIN IMMEDIATE
    Note over D: dispatches += 1
    D-->>O: order.dispatch.commit · commit
    O->>I: order.inventory.send → inventory.reserve.receive · POST
    I->>A: inventory.reserve.begin · BEGIN IMMEDIATE
    Note over A: inventory.reserve.effect · available -= quantity, INSERT ACTIVE, INSERT receipt
    A-->>I: inventory.reserve · commit
    I-->>O: inventory.reserve.response → order.inventory.response · HTTP Outcome accepted
    O->>D: order.reserve.result.commit.begin · BEGIN IMMEDIATE
    Note over D: фаза charge, dispatches=0
    D-->>O: order.reserve.result.commit · commit
    O->>P: order.reconcile.send → payment.operation.receive · GET /operations
    P->>B: payment.operation.read · SELECT receipt
    B-->>P: записи пока нет
    P-->>O: payment.operation.response → order.reconcile.response · null
    O->>D: order.dispatch.commit.begin · BEGIN IMMEDIATE
    Note over D: dispatches += 1
    D-->>O: order.dispatch.commit · commit
    O->>P: order.payment.send → payment.charge.receive · POST
    P->>B: payment.charge.begin · BEGIN IMMEDIATE
    Note over B: payment.charge.effect · balance -= amount, INSERT charge, INSERT receipt
    B-->>P: payment.charge · commit
    P-->>O: payment.charge.response → order.payment.response · HTTP ответ
    Note over O: order.payment.response · exit 87 перед валидацией и result transaction
    Note over O: order.process.start · новый PID и новый worker
    O->>D: order.recovery.read · phase <> done
    D-->>O: незавершённый заказ
    Note over O: order.recovery.resume
    O->>P: order.reconcile.send → payment.operation.receive · GET /operations
    P->>B: payment.operation.read · SELECT receipt
    B-->>P: устойчивая квитанция
    P-->>O: payment.operation.response → order.reconcile.response · Outcome
    O->>D: order.charge.result.commit.begin · BEGIN IMMEDIATE
    Note over D: фаза confirm, dispatches=0
    D-->>O: order.charge.result.commit · commit
    O->>D: order.confirm.commit.begin · BEGIN IMMEDIATE
    Note over D: status=CONFIRMED, phase=done
    D-->>O: order.confirm.commit · commit
```

