# Crash между бизнес-записью и Outbox

[HTTP-снимки и параметры](../evidence/scenarios/08-non-atomic-outbox/observations.json) · [границы SQL](../transaction-boundaries.md) · [каталог действий](../semantic-actions.md)

V4 фиксирует бизнес-строку отдельно. Контроль с атомарным commit — 18, с откатом обеих записей — p07.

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
    Note over O,D: order.create.between_order_and_outbox · exit 87, транзакция outbox.intent.commit ещё не началась
    Note over C: POST /orders прервался без 202
    Note over O: order.process.start · новый процесс
    O->>D: outbox.pending.read
    D-->>O: пустой набор
    Note over O,D: Заказ устойчив в PENDING/reserve, Outbox пуст. HTTP Reserve, timeout и retry отсутствуют.
```

