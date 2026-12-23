# Две компенсации

[HTTP-снимки и параметры](../evidence/scenarios/04-compensate/observations.json) · [границы SQL](../transaction-boundaries.md) · [каталог действий](../semantic-actions.md)

Таймаут и retry отсутствуют. Все три доменных эффекта Payment, Inventory и Order принадлежат разным локальным транзакциям.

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
    Note over D: INSERT orders PENDING/reserve, INSERT READY через outbox.intent.persist
    D-->>O: order.create.commit · commit
    O-->>C: order.create.response · 202
    O->>D: order.dispatch.commit.begin · BEGIN IMMEDIATE
    Note over D: dispatches += 1, Outbox READY
    D-->>O: order.dispatch.commit · commit
    Note over O: outbox.dispatch.send
    O->>I: order.inventory.send → inventory.reserve.receive · POST
    I->>A: inventory.reserve.begin · BEGIN IMMEDIATE
    Note over A: inventory.reserve.effect · available -= quantity, INSERT ACTIVE, INSERT receipt
    A-->>I: inventory.reserve · commit
    I-->>O: inventory.reserve.response → order.inventory.response · HTTP Outcome accepted
    O->>D: order.reserve.result.commit.begin · BEGIN IMMEDIATE
    Note over D: фаза charge, dispatches=0 → outbox.dispatch.before_done → DONE, outbox.intent.persist → новый READY
    D-->>O: order.reserve.result.commit · commit
    O->>D: order.dispatch.commit.begin · BEGIN IMMEDIATE
    Note over D: dispatches += 1, Outbox READY
    D-->>O: order.dispatch.commit · commit
    Note over O: outbox.dispatch.send
    O->>P: order.payment.send → payment.charge.receive · POST
    P->>B: payment.charge.begin · BEGIN IMMEDIATE
    Note over B: payment.charge.effect · balance -= amount, INSERT charge, INSERT receipt
    B-->>P: payment.charge · commit
    P-->>O: payment.charge.response → order.payment.response · HTTP Outcome accepted
    O->>D: order.charge.result.commit.begin · BEGIN IMMEDIATE
    Note over D: фаза confirm, dispatches=0 → outbox.dispatch.before_done → DONE
    D-->>O: order.charge.result.commit · commit
    O->>D: order.confirm.reject.commit.begin · BEGIN IMMEDIATE
    Note over D: COMPENSATING/refund, outbox.intent.persist → READY
    D-->>O: order.confirm.reject.commit · commit
    Note over O: order.compensation.start
    O->>D: order.dispatch.commit.begin · BEGIN IMMEDIATE
    Note over D: dispatches += 1, Outbox READY
    D-->>O: order.dispatch.commit · commit
    Note over O: outbox.dispatch.send
    O->>P: order.payment.send → payment.refund.receive · POST
    P->>B: payment.refund.begin · BEGIN IMMEDIATE
    Note over B: payment.refund.effect · balance += amount, INSERT refund за каждый открытый charge, INSERT receipt
    B-->>P: payment.refund · commit
    P-->>O: payment.refund.response → order.payment.response · HTTP Outcome accepted
    O->>D: order.refund.result.commit.begin · BEGIN IMMEDIATE
    Note over D: фаза release, dispatches=0 → outbox.dispatch.before_done → DONE, outbox.intent.persist → новый READY
    D-->>O: order.refund.result.commit · commit
    Note over O: order.compensation.start
    O->>D: order.dispatch.commit.begin · BEGIN IMMEDIATE
    Note over D: dispatches += 1, Outbox READY
    D-->>O: order.dispatch.commit · commit
    Note over O: outbox.dispatch.send
    O->>I: order.inventory.send → inventory.release.receive · POST
    I->>A: inventory.release.begin · BEGIN IMMEDIATE
    Note over A: inventory.release.effect · available += quantity, UPDATE RELEASED, INSERT receipt
    A-->>I: inventory.release · commit
    I-->>O: inventory.release.response → order.inventory.response · HTTP Outcome accepted
    O->>D: order.release.result.commit.begin · BEGIN IMMEDIATE
    Note over D: фаза cancel, dispatches=0 → outbox.dispatch.before_done → DONE
    D-->>O: order.release.result.commit · commit
    O->>D: order.cancel.commit.begin · BEGIN IMMEDIATE
    Note over D: status=CANCELLED, phase=done
    D-->>O: order.cancel.commit · commit
```

