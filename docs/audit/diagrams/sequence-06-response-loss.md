# Потеря ответа после удалённого commit

[HTTP-снимки и параметры](../evidence/scenarios/19-reconcile-refund/observations.json) · [границы SQL](../transaction-boundaries.md) · [каталог действий](../semantic-actions.md)

GET после таймаута узнаёт принятое решение. Повторного POST Refund нет. До lookup Order не знает исход, хотя возврат устойчив.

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
    P-->>O: payment.charge.response → order.payment.response · HTTP Outcome accepted
    O->>D: order.charge.result.commit.begin · BEGIN IMMEDIATE
    Note over D: фаза confirm, dispatches=0
    D-->>O: order.charge.result.commit · commit
    O->>D: order.confirm.reject.commit.begin · BEGIN IMMEDIATE
    Note over D: COMPENSATING/refund
    D-->>O: order.confirm.reject.commit · commit
    O->>P: order.reconcile.send → payment.operation.receive · GET /operations
    P->>B: payment.operation.read · SELECT receipt
    B-->>P: записи пока нет
    P-->>O: payment.operation.response → order.reconcile.response · null
    Note over O: order.compensation.start
    O->>D: order.dispatch.commit.begin · BEGIN IMMEDIATE
    Note over D: dispatches += 1
    D-->>O: order.dispatch.commit · commit
    O->>P: order.payment.send → payment.refund.receive · POST
    P->>B: payment.refund.begin · BEGIN IMMEDIATE
    Note over B: payment.refund.effect · balance += amount, INSERT refund за каждый открытый charge, INSERT receipt
    B-->>P: payment.refund · commit
    Note over P: payment.refund.before_response · drop_response после commit
    Note over O: order.payment.timeout · фактический результат неизвестен Order
    O->>P: order.reconcile.send → payment.operation.receive · GET /operations
    P->>B: payment.operation.read · SELECT receipt
    B-->>P: устойчивая квитанция
    P-->>O: payment.operation.response → order.reconcile.response · Outcome
    O->>D: order.refund.result.commit.begin · BEGIN IMMEDIATE
    Note over D: фаза release, dispatches=0
    D-->>O: order.refund.result.commit · commit
    O->>I: order.reconcile.send → inventory.operation.receive · GET /operations
    I->>A: inventory.operation.read · SELECT receipt
    A-->>I: записи пока нет
    I-->>O: inventory.operation.response → order.reconcile.response · null
    Note over O: order.compensation.start
    O->>D: order.dispatch.commit.begin · BEGIN IMMEDIATE
    Note over D: dispatches += 1
    D-->>O: order.dispatch.commit · commit
    O->>I: order.inventory.send → inventory.release.receive · POST
    I->>A: inventory.release.begin · BEGIN IMMEDIATE
    Note over A: inventory.release.effect · available += quantity, UPDATE RELEASED, INSERT receipt
    A-->>I: inventory.release · commit
    I-->>O: inventory.release.response → order.inventory.response · HTTP Outcome accepted
    O->>D: order.release.result.commit.begin · BEGIN IMMEDIATE
    Note over D: фаза cancel, dispatches=0
    D-->>O: order.release.result.commit · commit
    O->>D: order.cancel.commit.begin · BEGIN IMMEDIATE
    Note over D: status=CANCELLED, phase=done
    D-->>O: order.cancel.commit · commit
```

