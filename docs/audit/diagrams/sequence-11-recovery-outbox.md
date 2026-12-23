# Восстановление через Outbox после рестарта

[HTTP-снимки и параметры](../evidence/scenarios/11-outbox-recovery/observations.json) · [границы SQL](../transaction-boundaries.md) · [каталог действий](../semantic-actions.md)

SQLite Payment сохраняет charge и receipt. Order уже зарегистрировал приём ответа HTTP до crash, но не принял решение устойчиво. В этом сценарии crash заменяет наблюдаемый timeout.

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
    P-->>O: payment.charge.response → order.payment.response · HTTP ответ
    Note over O: order.payment.response · exit 87 перед валидацией и result transaction
    Note over D: charge/READY и dispatches=1, phase result ещё не сохранялась
    Note over O: order.process.start · новый PID и новый worker
    O->>D: outbox.pending.read · READY текущей фазы
    D-->>O: незавершённый заказ
    Note over O: order.recovery.resume
    Note over O: order.retry · same operation_id, new attempt_id / request_id
    O->>D: order.dispatch.commit.begin · BEGIN IMMEDIATE
    Note over D: dispatches += 1, Outbox READY
    D-->>O: order.dispatch.commit · commit
    Note over O: outbox.dispatch.send
    O->>P: order.payment.send → payment.charge.receive · POST
    P->>B: payment.charge.begin · BEGIN IMMEDIATE
    Note over B: SELECT receipt и сверка payload, изменённых строк нет
    B-->>P: payment.charge · commit
    P-->>O: payment.charge.response → order.payment.response · HTTP Outcome accepted
    O->>D: order.charge.result.commit.begin · BEGIN IMMEDIATE
    Note over D: фаза confirm, dispatches=0 → outbox.dispatch.before_done → DONE
    D-->>O: order.charge.result.commit · commit
    O->>D: order.confirm.commit.begin · BEGIN IMMEDIATE
    Note over D: status=CONFIRMED, phase=done
    D-->>O: order.confirm.commit · commit
```

