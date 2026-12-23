# Расширенные конечные автоматы

Графы и таблицы вместе задают EFSM. Одинаковая строка Order одновременно хранит бизнес-статус и фазу Saga. Payment и Inventory отображают эффекты из строк SQLite. В таблицах `TX` означает одну локальную группу `BEGIN IMMEDIATE → commit`; изменения устойчивы после commit. `V` означает volatile переход без собственной бизнес-транзакции. Полный каталог источников действий приведён в [semantic-actions.json](../semantic-actions.json).

## Order

```mermaid
stateDiagram-v2
  [*] --> PENDING : order.create.commit
  PENDING --> PENDING : order.reserve.result.commit / order.charge.result.commit (accepted)
  PENDING --> COMPENSATING : order.reserve.result.commit / order.charge.result.commit (rejected)
  PENDING --> COMPENSATING : order.confirm.reject.commit
  PENDING --> CONFIRMED : order.confirm.commit
  COMPENSATING --> COMPENSATING : order.refund.result.commit / order.release.result.commit
  COMPENSATING --> CANCELLED : order.cancel.commit
```

| Действие | Из → в | Guard | Изменения и эффект | Граница, источник |
|---|---|---|---|---|
| `order.create.commit` | отсутствует → PENDING | валидный Create и новые UUID | INSERT с входными данными, reserve, 0, reason=null; в контроле создаёт READY | TX Order [Orders.create](../../../services/order/repository.py#L31-L50) |
| `order.reserve.result.commit`, `order.charge.result.commit` | PENDING → PENDING | текущая phase совпадает и Outcome принят | phase charge или confirm, сброс dispatches, DONE и следующий READY при нужной фазе | TX Order [Saga.settle](../../../services/order/saga.py#L71-L86), [Orders.transition](../../../services/order/repository.py#L80-L95) |
| те же ID, rejected | PENDING → COMPENSATING | rejected либо синтез V6, совпадает phase | phase cancel при reserve, release при charge; reason, сброс dispatches и Outbox | TX Order [Saga.advance/settle](../../../services/order/saga.py#L48-L60), [settle](../../../services/order/saga.py#L71-L86) |
| `order.confirm.reject.commit` | PENDING → COMPENSATING | confirm и reject_confirmation | phase refund или release V7, причина, новый READY при Outbox | TX Order [Saga.confirm](../../../services/order/saga.py#L62-L69) |
| `order.confirm.commit` | PENDING → CONFIRMED | confirm, отказ не задан | done, reason=null | TX Order [Saga.confirm](../../../services/order/saga.py#L62-L69) |
| `order.refund.result.commit`, `order.release.result.commit` | COMPENSATING → COMPENSATING | accepted и соответствующая phase | phase release/cancel, сброс dispatches, Outbox; внешние эффекты уже совершены либо были no-op | TX Order [Saga.settle](../../../services/order/saga.py#L78-L86), [Orders.transition](../../../services/order/repository.py#L80-L95) |
| `order.cancel.commit` | COMPENSATING → CANCELLED | phase cancel | done и прежняя причина | TX Order [Saga.advance](../../../services/order/saga.py#L14-L25) |
| `order.dispatch.commit` | текущий статус → тот же | remote phase ещё текущая | dispatches+1 и возможная смена Outbox, статус без записи | TX Order [Orders.prepare_dispatch](../../../services/order/repository.py#L64-L78) |

## Saga · устойчивая фаза и временное знание

```mermaid
stateDiagram-v2
  [*] --> reserve : order.create.commit
  reserve --> charge : order.reserve.result.commit accepted
  reserve --> cancel : order.reserve.result.commit rejected
  charge --> confirm : order.charge.result.commit accepted
  charge --> release : order.charge.result.commit rejected
  confirm --> done : order.confirm.commit
  confirm --> refund : order.confirm.reject.commit
  confirm --> release : order.confirm.reject.commit V7
  refund --> release : order.refund.result.commit accepted
  release --> cancel : order.release.result.commit accepted
  cancel --> done : order.cancel.commit
```

```mermaid
stateDiagram-v2
  [*] --> NoObservation
  NoObservation --> Awaiting : order.inventory.send / order.payment.send / order.reconcile.send
  Awaiting --> Unknown : timeout / unavailable / invalid_response
  Awaiting --> Unknown : order.reconcile.response with null
  Awaiting --> Known : correlated response and validated Outcome
  Unknown --> Awaiting : retry or lookup send
  Unknown --> AssumedRejected : order.timeout.assume_failure
  Known --> NoObservation : order.<step>.result.commit
  AssumedRejected --> NoObservation : order.<step>.result.commit
  Awaiting --> NoObservation : process restart
  Known --> NoObservation : process restart before result commit
  Unknown --> NoObservation : process restart
  AssumedRejected --> NoObservation : process restart before result commit
```

Второй граф — проекция текущей попытки. `GET null` означает отсутствие квитанции в момент чтения и допускает немедленный POST в том же вызове `advance`. `Unknown` не меняет фазу. Ни одно состояние знания не кодирует состояние удалённого SQLite.

| Действие | Из → в | Guard | Переменные и эффект | Граница, источник |
|---|---|---|---|---|
| `order.create.commit` | отсутствует → reserve | новый Order | phase, dispatches=0 и payload | TX [Orders.create](../../../services/order/repository.py#L31-L50) |
| `order.reserve.result.commit` | reserve → charge/cancel | accepted/rejected | phase, status, reason, dispatches, Outbox при наличии | TX [Saga.settle](../../../services/order/saga.py#L71-L86), [Orders.transition](../../../services/order/repository.py#L80-L95) |
| `order.charge.result.commit` | charge → confirm/release | accepted/rejected | те же поля и следующие шаги | TX [Saga.settle](../../../services/order/saga.py#L71-L86) |
| `order.confirm.commit`, `order.confirm.reject.commit` | confirm → done/refund/release | reject_confirmation и политика | terminal/compensating, возможен READY | TX [Saga.confirm](../../../services/order/saga.py#L62-L69) |
| `order.refund.result.commit`, `order.release.result.commit` | refund → release; release → cancel | accepted; negative даёт RuntimeError | продвижение, сброс dispatches, DONE/READY при Outbox | TX [Saga.settle](../../../services/order/saga.py#L78-L86) |
| `order.cancel.commit` | cancel → done | phase=cancel | CANCELLED и reason | TX [Saga.advance](../../../services/order/saga.py#L14-L25) |
| `order.inventory.send`, `order.payment.send`, `order.reconcile.send` | no observation или unknown → awaiting | phase remote; для POST dispatch committed, для GET V9 | context/in-flight, стабильный operation_id; при drop_request переход через локальный timeout без сети | V [Saga.advance](../../../services/order/saga.py#L27-L48), [Transport.send_command/lookup](../../../common/transport.py#L38-L58) |
| `order.inventory.*`, `order.payment.*`, `order.reconcile.*` с суффиксами timeout/unavailable/invalid_response | попытка → unknown | транспортная ошибка | Exchange.failure, durable phase сохраняется; может выполняться retry | V [Transport.exchange/failed](../../../common/transport.py#L60-L92) |
| `order.reconcile.response` с null | awaiting → unknown | HTTP валиден, receipt не найден | нет Outcome, POST возможен в том же advance | V [Saga.advance](../../../services/order/saga.py#L32-L38), [Transport.exchange](../../../common/transport.py#L74-L87) |
| `order.inventory.response`, `order.payment.response`, `order.reconcile.response` с валидным Outcome | awaiting → known | проверены status, body, correlation | context и volatile Outcome, HTTP receive отмечен до проверки | V [Transport.exchange](../../../common/transport.py#L74-L87) |
| `order.timeout.assume_failure` | unknown → assumed rejected | V6 и timeout reserve/charge | локальный synthetic Outcome | V [Saga.advance](../../../services/order/saga.py#L48-L60) |
| `order.*.result.commit` | known/synthetic → новая фаза | phase guard и применимый Outcome | знание продвигает фазу. In-flight контекст не персистируется | TX [Saga.settle](../../../services/order/saga.py#L71-L86), [Orders.transition](../../../services/order/repository.py#L80-L95) |
| `order.process.start` после crash | временное знание → no observation | внешний рестарт | новый runtime; durable phase/dispatches/Outbox остаются | V, счётчик старта отдельно устойчив [Trial.start/point](../../../common/runtime.py#L106-L121), [Order lifespan](../../../services/order/api.py#L22-L37) |

## Payment · фактические эффекты

```mermaid
stateDiagram-v2
  [*] --> Empty
  Empty --> Open : payment.charge.commit accepted
  Empty --> Empty : payment.charge.commit rejected / payment.refund.commit no-op
  Open --> Open : payment.charge.commit duplicate V3 or replay or rejection
  Open --> Compensated : payment.refund.commit for all open charges
  Compensated --> Compensated : replay / rejected / no-op
  Compensated --> Open : later charge without receipt guard
```

Состояния проецируются по паре order/logical charge ID: Empty без charge, Open с хотя бы одним непогашенным charge, Compensated со всеми погашенными при наличии charge. Последняя стрелка относится к допустимому порядку отдельных HTTP команд без guard оркестрации, она не наблюдалась в штатной Saga. Квитанция и баланс — расширенные переменные.

| ID | Из → в | Guard | Переменные / эффекты | Граница, источник |
|---|---|---|---|---|
| `payment.account.seed.commit` | счёт отсутствует → счёт есть | experimental seed, PK свободен | accounts.balance | TX [Payment.seed](../../../services/payment/repository.py#L45-L51) |
| `payment.charge.commit` | Empty/Open/Compensated → Open | новая обработка, достаточный баланс | balance−amount, новая charge; receipt если не V3 | TX [Payment.apply/charge](../../../services/payment/repository.py#L56-L96) |
| `payment.charge.commit` rejected | любое → то же | счёт отсутствует или средств мало | отрицательный receipt кроме V3, бизнес-строки прежние | TX [Payment.apply/charge](../../../services/payment/repository.py#L56-L96) |
| `payment.refund.commit` | Open → Compensated; иначе self-loop | новая компенсация, все совпавшие unrefunded charge | balance+amount и refund по каждой строке, accepted receipt даже для пустого набора | TX [Payment.apply](../../../services/payment/repository.py#L56-L76), [refund](../../../services/payment/repository.py#L98-L123) |
| оба commit в replay | любое → то же | найден receipt и payload равен | неизменные SQL-строки, возвращается прошлый Outcome | TX без записи [Payment.apply](../../../services/payment/repository.py#L56-L76), [check_replay](../../../common/receipts.py#L24-L31) |
| `payment.*.commit.rollback` / crash до commit | любое → исходное | исключение или exit до commit | staged изменения заряда/баланса/receipt исчезают | TX rollback или SQLite recovery [Trial.transaction](../../../common/runtime.py#L130-L148) |

## Inventory Reservation · фактические эффекты

```mermaid
stateDiagram-v2
  [*] --> Absent
  Absent --> ACTIVE : inventory.reserve.commit accepted
  Absent --> Absent : inventory.reserve.commit rejected / inventory.release.commit no-op
  ACTIVE --> ACTIVE : inventory.reserve.commit replay
  ACTIVE --> RELEASED : inventory.release.commit
  RELEASED --> RELEASED : inventory.reserve.commit or inventory.release.commit replay
```

Проекция одной строки normalized logical reserve. Ранее принятый Release no-op может предшествовать позднему Reserve при внешнем изменении порядка, что сохраняет прежний Release receipt. Этот порядок относится к свойствам открытого протокола.

| ID | Из → в | Guard | Переменные / эффекты | Граница, источник |
|---|---|---|---|---|
| `inventory.stock.seed.commit` | sku отсутствует → sku есть | experimental seed, PK свободен | stock.available | TX [Inventory.seed](../../../services/inventory/repository.py#L36-L42) |
| `inventory.reserve.commit` accepted | Absent → ACTIVE | receipt отсутствует, stock≥quantity | stock−quantity, INSERT reservation и receipt | TX [apply/reserve](../../../services/inventory/repository.py#L47-L82) |
| `inventory.reserve.commit` rejected | Absent → Absent | sku отсутствует или stock мал | отрицательный receipt, запас неизменён | TX [apply/reserve](../../../services/inventory/repository.py#L47-L82) |
| `inventory.release.commit` | ACTIVE → RELEASED; при пустом наборе self-loop | receipts miss, строки с order_id и reserve ID | запас+, RELEASED, release_operation_id, accepted receipt | TX [apply](../../../services/inventory/repository.py#L47-L64), [release](../../../services/inventory/repository.py#L84-L102) |
| оба commit в replay | любое → то же | receipt и совпавший payload | прежний Outcome; при mismatch 409 и rollback | TX без записи [apply](../../../services/inventory/repository.py#L47-L64), [check_replay](../../../common/receipts.py#L24-L31) |
| `inventory.*.commit.rollback` / pre-commit crash | любое → исходное | исключение или exit до commit | нет устойчивого уменьшения stock/резерва/receipt | TX rollback или SQLite recovery [Trial.transaction](../../../common/runtime.py#L130-L148) |

## Outbox Record

```mermaid
stateDiagram-v2
  [*] --> READY : outbox.intent.persist + owning commit
  READY --> READY : order.dispatch.commit retry policy
  READY --> CLAIMED : order.dispatch.commit V2
  READY --> DONE : order.dispatch.commit V5
  READY --> DONE : order.<step>.result.commit
  CLAIMED --> DONE : order.<step>.result.commit
  DONE --> DONE : order.<step>.result.commit V5
```

| ID | Из → в | Guard | Переменные / эффект | Граница, источник |
|---|---|---|---|---|
| `outbox.intent.persist` + owning commit | отсутствует → READY | Outbox, фаза remote, PK не занят | INSERT operation_id/order_id/step/status | TX владельца, отдельный O-intent только для V4 Create [persist](../../../services/order/outbox.py#L17-L26), [Orders.create](../../../services/order/repository.py#L36-L50), [transition](../../../services/order/repository.py#L80-L95) |
| `order.dispatch.commit` | READY → READY/CLAIMED/DONE | SELECT READY текущей фазы, политика retry/once/premature_done | dispatches+1 и возможный UPDATE status | TX [prepare_dispatch](../../../services/order/repository.py#L64-L78) |
| `order.*.result.commit` и `outbox.dispatch.before_done` | READY/CLAIMED/DONE → DONE | phase guard, получен Outcome либо V6 | UPDATE previous status, одновременно следующая phase и при необходимости READY другой записи | TX [transition](../../../services/order/repository.py#L80-L95), [mark](../../../services/order/outbox.py#L39-L46) |
| `outbox.pending.read`, `outbox.dispatch.send` | READY → READY при retry | кандидат текущей фазы, фактический send может не состояться | чтение/подготовка, durable row неизменна на самой точке | V [pending](../../../services/order/outbox.py#L29-L36), [Saga.advance](../../../services/order/saga.py#L40-L48) |

Удаление и повторная активация CLAIMED/DONE не реализованы. При crash до фиксации группы прежняя строка сохраняется.

## Recovery Worker

```mermaid
stateDiagram-v2
  [*] --> Down
  Down --> Scanning : order.process.start Outbox or V9
  Down --> IdleDirect : order.process.start V1
  IdleDirect --> DirectActive : order.create.response or background scheduling
  DirectActive --> DirectActive : order.retry / order.order.read
  DirectActive --> IdleDirect : order.confirm.commit / order.cancel.commit ends that task
  Scanning --> Advancing : outbox.pending.read or order.recovery.read then order.recovery.resume
  Scanning --> Sleeping : scan empty
  Advancing --> Advancing : order.recovery.resume next candidate
  Advancing --> Sleeping : batch exhausted
  Sleeping --> Scanning : polling
  Advancing --> Failed : uncaught exception
  Advancing --> Down : fault_triggered crash
  DirectActive --> Down : fault_triggered crash
  Failed --> Down : external stop
```

Down может наступить из любой живой фазы по crash на достигнутой точке. IdleDirect/DirectActive описывают задачу одного заказа; задача запускается после формирования ответа, и таких задач может быть несколько.

| ID / граница исполнения | Из → в | Guard | Переменные / эффект | Граница, источник |
|---|---|---|---|---|
| `order.process.start` | Down → Scanning/IdleDirect | доступный локальный startup, стратегия | новые Runtime/client, recovery task только для Outbox/V9 | V, отдельно счётчик старта [lifespan](../../../services/order/api.py#L22-L37), [Trial.start](../../../common/runtime.py#L106-L110) |
| `order.create.response` и BackgroundTasks | IdleDirect → DirectActive | V1 и Create завершился | volatile task с Order; повтор в живом runtime | V [create](../../../services/order/api.py#L56-L65), [direct](../../../services/order/recovery.py#L9-L13) |
| `order.retry` / `order.order.read` | DirectActive → DirectActive | remote неизвестен или фаза ещё не done | попытка с новым ID, пауза при False, загрузка новой строки | V; dispatch в отдельной TX [direct](../../../services/order/recovery.py#L9-L13), [Saga.advance](../../../services/order/saga.py#L40-L60) |
| `order.confirm.commit` / `order.cancel.commit` | DirectActive → IdleDirect | прочитана phase=done | task завершает цикл; терминальная запись была TX | V после TX [direct](../../../services/order/recovery.py#L9-L13) |
| `outbox.pending.read` / `order.recovery.read` и `order.recovery.resume` | Scanning → Advancing | выбран кандидат | volatile список, context и await Saga.advance | V, независимые TX в advance [recover](../../../services/order/recovery.py#L16-L28) |
| `order.recovery.resume` / переход цикла | Advancing → Advancing/Sleeping | остались кандидаты / конец batch | следующий кандидат или poll sleep; False не останавливает цикл | V [recover](../../../services/order/recovery.py#L16-L28) |
| конец poll sleep, затем `*.read` | Sleeping → Scanning | задача не отменена | новый SELECT | V [recover](../../../services/order/recovery.py#L16-L28) |
| исключение / остановка / crash | живой → Failed или Down | исключение из advance, внешняя остановка либо `fault_triggered` crash | health 503 для завершившейся задачи; crash уничтожает volatile state, внешний restart создаёт новый worker | V [recover](../../../services/order/recovery.py#L16-L28), [lifespan/health](../../../services/order/api.py#L29-L45), [Trial.point](../../../common/runtime.py#L112-L121) |

