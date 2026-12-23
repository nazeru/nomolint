# Сокращённые семантические CFG

Crash на вызванной `Trial.point` завершает процесс. Обычное исключение внутри `Trial.transaction` вызывает rollback. В `recover` вокруг `advance` обработчика исключений нет. Источники указаны для каждого графа.

## Order.create и работа direct

```mermaid
flowchart TD
  Post["POST /orders"] --> Guard{"Параметры валидны и reject разрешён?"}
  Guard -->|"нет"| Reject["422"]
  Guard -->|"да"| Recv["order.create.receive; создать UUID"]
  Recv --> Tx["order.create.commit.begin → INSERT Order<br/>и READY в атомарном режиме → commit"]
  Tx -->|"V4"| Gap["order.create.between_order_and_outbox"]
  Gap --> Intent["outbox.intent.commit · отдельный BEGIN/INSERT/commit"]
  Tx -->|"остальные"| Mode{"V1?"}
  Intent --> Mode
  Mode -->|"да"| Task["schedule BackgroundTasks(direct)"]
  Mode -->|"нет"| Respond["order.order.read → order.create.response · 202"]
  Task --> Respond
  Respond -->|"V1"| Loop{"phase != done?"}
  Loop -->|"да"| Adv["Saga.advance"]
  Adv -->|"False"| Sleep["sleep"]
  Sleep --> Reload["order.order.read"]
  Adv -->|"True"| Reload
  Reload --> Loop
  Loop -->|"нет"| Done["Task завершена"]
  Tx -. "exception / crash" .-> Fail["rollback до commit; committed state остаётся после commit"]
  Gap -. "exit 87" .-> Fail
  Adv -. "exception / crash" .-> Fail
```

[Order.create](../../../services/order/api.py#L47-L65), [Orders.create](../../../services/order/repository.py#L31-L51), [direct](../../../services/order/recovery.py#L9-L13).

## Saga.advance

```mermaid
flowchart TD
  S["Чтение phase из переданной строки"] --> G{"Фаза"}
  G -->|"confirm"| Conf{"reject_confirmation?"}
  Conf -->|"нет"| Cf["order.confirm.commit"]
  Conf -->|"да"| CfR["order.confirm.reject.commit · refund или V7 release"]
  G -->|"cancel"| Ca["order.cancel.commit"]
  G -->|"done"| No["False"]
  G -->|"remote"| Comp["Если refund/release: order.compensation.start"]
  Comp --> Pol{"V9?"}
  Pol -->|"да"| Lookup["order.reconcile.send → GET receipt"]
  Lookup -->|"failure"| No
  Lookup -->|"Outcome"| Settle{"Decision: accepted?"}
  Lookup -->|"null"| Prep
  Pol -->|"нет"| Prep["new_attempt; если dispatches>0 order.retry<br/>order.dispatch.commit → HTTP POST"]
  Prep --> Res{"Outcome или failure?"}
  Res -->|"валидный Outcome"| Settle
  Res -->|"timeout и V6 reserve/charge"| Synth["order.timeout.assume_failure → synthetic reject"]
  Synth --> Settle
  Res -->|"timeout, unavailable, invalid в обычной ветке"| No
  Settle -->|"accepted"| Next["reserve→charge; charge→confirm;<br/>refund→release; release→cancel"]
  Settle -->|"reject reserve/charge"| Neg["reserve→cancel; charge→release"]
  Settle -->|"reject refund/release"| Err["RuntimeError"]
  Next & Neg --> Commit["order.<step>.result.commit · guard phase"]
  Cf & CfR & Ca & Commit --> Yes["True"]
  Commit -. "stale phase / error" .-> Err
```

[Saga.advance/confirm/settle](../../../services/order/saga.py#L14-L86), [Orders.prepare_dispatch/transition](../../../services/order/repository.py#L64-L95).

## Order worker и транспорт

```mermaid
flowchart TD
  L["lifespan → order.process.start"] --> G{"Режим"}
  G -->|"V1"| X["Сканирования нет"]
  G -->|"остальные"| Scan["outbox.pending.read или order.recovery.read"]
  Scan --> More{"Следующий кандидат?"}
  More -->|"да"| Resume["order.recovery.resume → await Saga.advance"]
  Resume --> More
  More -->|"нет"| Sleep["sleep poll_interval"]
  Sleep --> Scan
  Resume -. "исключение" .-> Dead["Задача завершилась; /health 503"]
  Resume -. "crash" .-> Exit["exit 87 → внешний restart → lifespan"]
```

```mermaid
flowchart TD
  C["POST command или GET lookup"] --> F{"send fault?"}
  F -->|"POST drop_request"| T["timeout синтетически, HTTP вызова нет"]
  F -->|"crash"| E["exit 87"]
  F -->|"иначе"| HTTP["HTTPX request"]
  HTTP -->|"TimeoutException"| T
  HTTP -->|"RequestError"| U["unavailable"]
  HTTP -->|"response"| R["response_received → .response point"]
  R --> V{"status, correlation, body и operation ID валидны?"}
  V -->|"нет"| I["invalid_response"]
  V -->|"да"| O["Outcome или GET null"]
  T & U & I & O --> D{"POST duplicate выбран?"}
  D -->|"да"| N["Новые attempt/request ID, повторить;<br/>сохранить первый известный Outcome"]
  N --> F
  D -->|"нет"| A["Вернуть Exchange в Saga"]
```

[recover](../../../services/order/recovery.py#L16-L28), [lifespan/health](../../../services/order/api.py#L22-L45), [Transport](../../../common/transport.py#L26-L92).

## Получатель команд Inventory и Payment

```mermaid
flowchart TD
  H["POST /commands"] --> G{"Step и operation_id подходят?"}
  G -->|"нет"| Bad["404/422"]
  G -->|"да"| R[".receive → .commit.begin"]
  R --> Rec{"Квитанция включена и найдена?"}
  Rec -->|"да"| Match{"payload совпадает?"}
  Match -->|"нет"| RB["HTTP 409, rollback"]
  Match -->|"да"| Replay["Outcome из receipt"]
  Rec -->|"нет"| Step{"Операция"}
  Step -->|"reserve/charge"| Have{"Хватает stock/balance?"}
  Have -->|"да"| Effect["UPDATE resource + INSERT effect"]
  Have -->|"нет"| Rejected["rejected Outcome"]
  Step -->|"refund/release"| Loop{"Подходящие некомпенсированные строки?"}
  Loop -->|"да"| Fix["UPDATE ресурса + UPDATE reservation/INSERT refund"]
  Fix --> Loop
  Loop -->|"нет"| Ok["accepted Outcome, в том числе no-op"]
  Effect & Ok & Rejected --> Store[".effect при изменениях; INSERT receipt кроме V3 Charge"]
  Store & Replay --> C[".before_commit → SQLite commit → .after_commit"]
  C -->|"новое решение"| Hook[".commit fault hook"]
  Hook --> B[".before_response"]
  C -->|"replay"| B
  B -->|"drop"| Quiet["NoResponse до disconnect"]
  B -->|"delay"| Sleep["await sleep"]
  B -->|"другое"| Send[".response → ASGI"]
  Sleep --> Send
  R & Store & C & Hook & B -. "crash в point" .-> Stop["exit 87"]
```

GET `/operations`: `*.operation.receive → *.operation.read` (SELECT по PK) `→ *.operation.before_response → *.operation.response`. `outcome=null` при отсутствии строки. [receiver.py](../../../common/receiver.py#L11-L63), [Inventory.apply и операции](../../../services/inventory/repository.py#L47-L102), [Payment.apply и операции](../../../services/payment/repository.py#L56-L123), [receipts.read_receipt](../../../common/receipts.py#L40-L44)

