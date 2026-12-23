# Распространение отказов

## Канал запросов и ответов

```mermaid
flowchart TD
  D["Order: order.dispatch.commit · устойчивая подготовка"] --> S{"order.inventory.send / order.payment.send"}
  S -->|"drop_request"| T["order.inventory/payment.timeout · без HTTP"]
  S -->|"обычный / duplicate"| R["Получатель: *.receive"]
  R --> C["SQLite commit решения и receipt при включённой защите"]
  C --> A{"*.commit / *.before_response"}
  A -->|"drop_response"| N["NoResponse до disconnect"]
  A -->|"delay_response"| L["sleep на получателе"]
  A -->|"без задержки"| Ans["*.response → order.inventory/payment.response"]
  L -->|"позже deadline"| T
  L -->|"при живом актуальном клиенте"| Ans
  N --> T
  T --> U["Order: unknown; факты получателя определяются отдельным commit"]
  Ans --> Val{"Outcome валиден?"}
  Val -->|"да"| O["Order: known → result.commit"]
  Val -->|"нет"| U
  U -->|"V8 / V1 живой"| Retry["order.retry → следующий POST"]
  U -->|"V9"| Lookup["order.reconcile.send → lookup"]
  U -->|"V2/V5, запись исключена"| Stuck["Фаза не завершена"]
  U -->|"V6 reserve/charge timeout"| Synth["synthetic rejected → возможен INV-05"]
  Retry --> S
  Lookup -->|"receipt"| O
  Lookup -->|"null, готовность POST"| S
  S -->|"после первой попытки duplicate"| D2["order.inventory/payment.duplicate · новый attempt, тот же logical ID"]
  D2 --> R
```

## Crash относительно локального и удалённого commit

```mermaid
flowchart TD
  M["fault-control: commit occurrence"] --> C["fault_triggered → os._exit(87)"]
  C --> T{"Точка относительно границы SQLite"}
  T -->|"до commit"| A["Незакоммиченные SQL изменения исчезают<br/>при новом открытии; 16, p07"]
  T -->|"после commit"| B["Данные локальной группы остаются<br/>даже без transaction_committed; 07, 18"]
  T -->|"между независимыми группами"| Gap["Частичное durable состояние; 08"]
  T -->|"после результата HTTP до O-result"| R["Получатель уже committed; Order теряет volatile Outcome; 11, p01"]
  A & B & Gap & R --> S["Внешний рестарт: новый PID, тот же каталог"]
  S --> V8["V8: READY → повтор с тем же operation_id"]
  S --> V9["V9: unfinished → lookup; POST при null"]
  S --> V1["V1: direct task не возобновляется"]
  S --> V4["V4: пустой Outbox не выбирает remote phase"]
```

Источники и условия применения приведены в [семантике отказов](../failure-semantics.md).

