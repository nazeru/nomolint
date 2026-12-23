# Границы транзакций

Подписи с commit обозначают устойчивую границу SQLite. Диаграммы охватывают локальные ветви и независимые HTTP шаги. Подробные SQL наборы и источники приведены в [таблице операций](../transaction-boundaries.md).

## Create, Outbox и Cancel/Confirm

```mermaid
flowchart TD
  C["order.create.receive"] --> B["order.create.commit.begin"]
  B --> O["INSERT orders"]
  O --> A{"Политика"}
  A -->|"атомарный Outbox"| I["outbox.intent.persist · INSERT READY в той же транзакции"]
  A -->|"V4 / V1 / V9"| F["order.create.commit.before_commit"]
  I --> F
  F -->|"исключение или exit до commit"| X["rollback · Order и READY неустойчивы"]
  F --> K["SQLite commit Order / совместного READY"]
  K --> G{"order.create.commit.after_commit<br/>возможен exit до 202"}
  G -->|"V4"| Gap["order.create.between_order_and_outbox<br/>crash → только Order"]
  Gap --> IB["outbox.intent.commit.begin → outbox.intent.persist → before_commit"]
  IB --> IC["SQLite commit отдельного READY"]
  G -->|"остальные"| R["order.create.response"]
  IC --> R
  Term["Saga: confirm/cancel"] --> TB["order.confirm.commit.begin<br/>order.confirm.reject.commit.begin<br/>или order.cancel.commit.begin"]
  TB --> Update["UPDATE phase/status; guard; reset dispatches"]
  Update -->|"confirm reject, Outbox"| New["outbox.intent.persist · refund/release"]
  Update -->|"терминал либо без Outbox"| TC["before_commit → SQLite commit"]
  New --> TC
  TC --> TN["after_commit → журнал"]
```

## Бизнес-решение и квитанция у получателя

```mermaid
flowchart TD
  N["inventory.reserve/release.receive<br/>payment.charge/refund.receive"] --> B["соответствующий .commit.begin"]
  B --> Q{"Применяется receipt?"}
  Q -->|"да"| R["SELECT receipt"]
  R -->|"совпавший payload"| Replay["Replay Outcome, без новых эффектов"]
  R -->|"чужой payload"| RB[".rollback → HTTP 409"]
  R -->|"нет строки"| D["Решение по бизнес-данным"]
  Q -->|"V3 Charge"| D
  D --> Sql["Reserve UPDATE stock + INSERT ACTIVE<br/>Charge UPDATE balance + INSERT charge<br/>Release UPDATE stock + RELEASED<br/>Refund UPDATE balance + INSERT refunds<br/>Отказ и пустая компенсация допускают ноль эффектов"]
  Sql --> F[".effect если есть effects"]
  F --> Rec["INSERT receipt при включённой защите, даже при отказе/no-op"]
  Rec --> Pre[".commit.before_commit"]
  Replay --> Pre
  Pre -->|"crash / исключение"| Abort["Записи и receipt неустойчивы"]
  Pre --> K["SQLite commit → .after_commit → журнал .commit"]
  K --> W[".commit hook для нового решения → .before_response"]
  W -->|"drop / crash"| U["Устойчивое состояние получателя, исход неизвестен Order"]
  W -->|"ответ / delay"| S[".response → order.inventory/payment.response"]
```

В строке `.effect` точка пропускается, когда `effects` пуст. Для V3 в узле INSERT пропускается сама запись. Replay не вызывает hook на базовом `.commit`. Результат SQL при crash перед commit проверен в 16.

## Dispatch, фиксация результата и восстановление

```mermaid
flowchart TD
  Scan["V8 outbox.pending.read<br/>V9 order.recovery.read<br/>V1 direct только из create handler"] --> Res["order.recovery.resume или direct"]
  Res --> Reconcile{"V9?"}
  Reconcile -->|"да"| Lookup["order.reconcile.send → локальный SELECT receipt получателя → order.reconcile.response"]
  Lookup -->|"Outcome"| Result
  Lookup -->|"invalid/unavailable/timeout"| Scan
  Lookup -->|"null"| Begin
  Reconcile -->|"нет"| Begin["order.dispatch.commit.begin"]
  Begin --> Count["UPDATE dispatches; V2 CLAIMED / V5 DONE / контроль READY"]
  Count --> K["SQLite commit dispatch до HTTP"]
  K --> W["crash здесь сохраняет dispatches и текущую метку"]
  W --> Send["outbox.dispatch.send → order.inventory/payment.send"]
  Send --> Remote["Независимый локальный commit получателя"]
  Remote --> Receive["order.inventory/payment.response / result_unknown"]
  Receive -->|"неизвестно, обычная политика"| Scan
  Receive -->|"Outcome или синтез V6"| Result["order.<step>.result.commit.begin"]
  Result --> Update["UPDATE phase/status/reason, dispatches=0"]
  Update --> Mark["при Outbox: outbox.dispatch.before_done → DONE"]
  Mark --> Next["INSERT следующего READY при remote phase"]
  Next --> Final["before_commit → SQLite commit → after_commit"]
  Update -->|"без Outbox"| Final
  Next -->|"crash до commit"| Old["предыдущая durable фаза и метка сохраняются"]
  Final --> Scan
```

Сканирование читает состояние в отдельном SELECT. `confirm` и `cancel` идут в локальные группы на первой диаграмме. Базовые границы seed и чтения: `*.seed.commit.begin → INSERT → *.seed.commit.before_commit → commit → *.seed.commit.after_commit` и `*.state.read → BEGIN → SELECT → локальный read commit`. Счётчик отказа фиксируется отдельной группой до исполнения выбранной точки.

