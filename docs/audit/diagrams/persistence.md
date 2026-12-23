# ER-диаграммы

PK, FK и UK обозначают фактические SQL-ограничения. Полный состав индексов, категории и операции приведены в [модели состояния](../state-model.md).

## order.sqlite3

```mermaid
erDiagram
  orders ||--o{ outbox : contains
  orders {
    TEXT order_id PK
    TEXT saga_id UK
    TEXT sku
    INTEGER quantity
    TEXT account_id
    INTEGER amount
    INTEGER reject_confirmation
    TEXT status
    TEXT phase
    INTEGER dispatches
    TEXT reason
  }
  outbox {
    TEXT operation_id PK
    TEXT order_id FK
    TEXT step
    TEXT status
  }
  bench_config {
    INTEGER id PK
    TEXT config
  }
```

## inventory.sqlite3

```mermaid
erDiagram
  stock ||--o{ reservations : covers
  stock {
    TEXT sku PK
    INTEGER available
  }
  reservations {
    INTEGER effect_id PK
    TEXT saga_id
    TEXT order_id
    TEXT operation_id
    TEXT sku FK
    INTEGER quantity
    TEXT status
    TEXT release_operation_id
  }
  receipts {
    TEXT operation_id PK
    TEXT payload
    TEXT outcome
  }
  bench_config {
    INTEGER id PK
    TEXT config
  }
```

## payment.sqlite3

```mermaid
erDiagram
  accounts ||--o{ charges : debit
  accounts ||--o{ refunds : credit
  charges ||--o{ refunds : compensates
  accounts {
    TEXT account_id PK
    INTEGER balance
  }
  charges {
    INTEGER effect_id PK
    TEXT saga_id
    TEXT order_id
    TEXT operation_id
    TEXT account_id FK
    INTEGER amount
  }
  refunds {
    INTEGER effect_id PK
    TEXT saga_id
    TEXT order_id
    TEXT operation_id
    INTEGER charge_effect_id FK
    TEXT account_id FK
    INTEGER amount
  }
  receipts {
    TEXT operation_id PK
    TEXT payload
    TEXT outcome
  }
  bench_config {
    INTEGER id PK
    TEXT config
  }
```

## fault-control.sqlite3

Одна схема для трёх отдельных файлов Order, Inventory и Payment в Compose и pytest.

```mermaid
erDiagram
  counters {
    TEXT action PK
    INTEGER count
  }
```

