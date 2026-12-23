# Исполнение Saga в V8 и V3

[OrderExecution.tla](../OrderExecution.tla) моделирует один заказ, один worker Order и две последовательные удалённые команды. Профиль [06-double-charge](../../scenarios/06-double-charge.json) задаёт товар `book`, остаток 10, количество 2, счёт `alice`, баланс 10000 и сумму 1000. Подтверждение разрешено. Запас и баланс достаточны для резерва и двух списаний. Во всех четырёх конфигурациях данные совпадают. [Начальные данные экспериментов](../../docs/experimental-scenarios.md)

Параметр `IdempotentCharge` управляет чтением и записью квитанции оплаты. V8 на первом запросе атомарно уменьшает баланс, добавляет строку списания и записывает квитанцию с принятием. При повторе `ReplayReceipt` возвращает сохранённый исход. V3 пропускает чтение и запись квитанции в обеих попытках. Повторный запрос снова проходит проверку баланса и при достаточных средствах добавляет отдельное списание. Inventory использует квитанцию в обоих вариантах. [Политики вариантов](../../variants/__init__.py) · [Payment.apply](../../services/payment/repository.py#L56) · [Inventory.apply](../../services/inventory/repository.py#L47)

## Состояние и абстракции

| Компонент семантики | Представление в модели |
|---|---|
| Устойчивое состояние Order | `order` хранит статус, фазу и число начатых диспетчеризаций текущей фазы. `outbox` хранит отсутствие намерения или метку `READY` либо `DONE` по ключу операции. |
| Устойчивое состояние Inventory и Payment | `stock`, активный `reservation`, `balance`, последовательность отдельных строк `charges` с собственными `effectId` и `receipts` по ключу операции. Добавление строки `charges` выражает новый денежный эффект. |
| Временное исполнение и знания | `worker` хранит позицию Order, корреляцию, сырой ответ и результат разбора либо `Unknown(timeout)`. `remote` хранит контекст обработчика Inventory или Payment, в зависимости от ключа принятой команды, и исход, доступный для ответа. В каждый момент достаточно одного слота обработчика. |
| Каналы и бюджет | `request` и `response` хранят по одному сообщению. `lossesLeft` ограничивает F2. `suppressedExchange` связывает потерю с ожидающим обменом. `chargeReceiptReplayed` фиксирует для проверки достижимости факт чтения квитанции оплаты и используется только в проверочных предикатах. |

Ключ `operationId` моделирует `operation_id(saga_id, step)`. Пара `(operationId, attempt)` различает обмены и заменяет отдельные `attempt_id` и `request_id`. Одному запросу соответствует максимум один ответ, поэтому отдельный `response_id` свёрнут в идентичность ответа для этого обмена. Доверенный запрос несёт фиксированные для своего ключа товар, счёт, количество и сумму. Эквивалентность полезной нагрузки при повторе задана этой фиксацией. Идентификаторы заказа и Saga общие для всех эффектов. [Идентификаторы](../../common/contracts.py#L30) · [Подготовка попытки](../../common/transport.py#L17) · [Проверка квитанции](../../common/receipts.py#L24)

Внутри локальных транзакций чтения, подготовка и commit свёрнуты в одно атомарное действие. Сохранены разрывы между O2 и отправкой, между I1/P1 и ответом, между получением ответа и O3, а также между O3 и O4. Успешная ветвь I1/P1 моделирует проверки остатка и баланса. Бизнес-отказы, отмена и компенсации лежат за пределами выбранного профиля. [Операционная семантика](../../docs/operational-semantics.md) · [Границы транзакций](../../docs/transaction-boundaries.md)

## Привязка переходов к коду

| Действие TLA+ | Семантическая граница и `action_id` | Владелец | Код |
|---|---|---|---|
| `CreateOrder` | Вход валидированного Create и O1. `order.create.receive`, `order.create.commit`, `outbox.intent.persist`. Заказ и намерение резервирования публикуются вместе. | Order | `create`, `Orders.create`, `persist`. [API](../../services/order/api.py#L48) · [Репозиторий](../../services/order/repository.py#L31) · [Outbox](../../services/order/outbox.py#L17) |
| `SelectIntent` | Чтение `READY` и подготовка корреляции первой попытки. `outbox.pending.read`. | Order | `recover`, `pending`, `Saga.advance`, `new_attempt`. [Worker](../../services/order/recovery.py#L16) · [Outbox](../../services/order/outbox.py#L29) · [Saga](../../services/order/saga.py#L14) · [Транспорт](../../common/transport.py#L17) |
| `PrepareDispatch` | O2, `order.dispatch.commit`. Счётчик растёт, намерение остаётся `READY`. | Order | `Orders.prepare_dispatch`. [Репозиторий](../../services/order/repository.py#L64) |
| `SendRequest` | Передача запроса и открытие ожидания. `outbox.dispatch.send`, `order.inventory.send` или `order.payment.send`. | Order | `Saga.advance`, `Transport.send_command`, `Transport.exchange`. [Saga](../../services/order/saga.py#L43) · [Транспорт](../../common/transport.py#L38) |
| `ReceiveRequest` | Приём валидной команды. `inventory.reserve.receive` или `payment.charge.receive`. | Inventory / Payment | `add_remote_routes.command`. [Обработчик](../../common/receiver.py#L37) |
| `CommitReserve` | I1, `inventory.reserve.commit`. Проверка квитанции и остатка, публикация резерва и квитанции. | Inventory | `Inventory.apply`, `Inventory.reserve`, `Trial.transaction`. [Репозиторий](../../services/inventory/repository.py#L47) · [Commit](../../common/runtime.py#L131) |
| `CommitCharge` | P1, `payment.charge.commit`. Проверка политики квитанции и баланса, публикация списания и, в V8, квитанции. | Payment | `Payment.apply`, `Payment.charge`, `Trial.transaction`. [Репозиторий](../../services/payment/repository.py#L56) · [Commit](../../common/runtime.py#L131) |
| `ReplayReceipt` | Ветка чтения внутри I1/P1. Тот же `inventory.reserve.commit` или `payment.charge.commit` относится к транзакции с `deduplicated=True`. Самостоятельного `action_id` для чтения на пути POST нет. | Inventory / Payment | `Inventory.apply`, `Payment.apply`, `get_receipt`, `check_replay`. [Inventory](../../services/inventory/repository.py#L47) · [Payment](../../services/payment/repository.py#L56) · [Квитанции](../../common/receipts.py#L18) |
| `DropResponse` | F2, абстрактный отказ среды на точке `payment.charge.commit` после нового P1. Удаляет кандидат ответа до передачи. | Среда / Payment | `add_remote_routes.command` берёт `Trial.point` при `committed=True`, `send_outcome` выбирает `NoResponse`. [Обработчик](../../common/receiver.py#L11) |
| `SendResponse` | Формирование коррелированного ответа и передача его в канал. `inventory.reserve.before_response` / `inventory.reserve.response` или `payment.charge.before_response` / `payment.charge.response`. | Inventory / Payment | `send_outcome`. [Обработчик](../../common/receiver.py#L17) |
| `DeliverResponse` | Доставка средой и приём сырого ответа. `order.inventory.response` или `order.payment.response`. | Среда / Order | `Transport.exchange`. [Транспорт](../../common/transport.py#L60) |
| `LearnResponse` | Разбор и проверка корреляции после `order.inventory.response` или `order.payment.response`. Отдельного `action_id` для успешной валидации нет. | Order | `Transport.exchange`. [Проверка ответа](../../common/transport.py#L75) |
| `Timeout` | Истечение ожидания и фиксация временной неопределённости на `order.payment.timeout`. | Среда / Order | `Transport.exchange` перехватывает `TimeoutException`, `Transport.failed` возвращает неизвестный результат. [Транспорт](../../common/transport.py#L60) |
| `Retry` | Новый обход `outbox.pending.read` и решение на `order.retry`. Создаётся новая корреляция для прежнего логического ключа. | Order | `recover`, `pending`, `Saga.advance`, `new_attempt`. [Worker](../../services/order/recovery.py#L16) · [Outbox](../../services/order/outbox.py#L29) · [Saga](../../services/order/saga.py#L43) · [Транспорт](../../common/transport.py#L17) |
| `SettleResult` | O3, `order.reserve.result.commit` или `order.charge.result.commit`. Фаза изменяется атомарно с `DONE` для завершённой команды. При завершении резерва в O3 также пишется намерение Charge. | Order | `Saga.settle`, `Orders.transition`, `mark`, `persist`. [Saga](../../services/order/saga.py#L71) · [Репозиторий](../../services/order/repository.py#L80) · [Outbox](../../services/order/outbox.py#L17) |
| `ConfirmOrder` | O4, `order.confirm.commit`. Локальная фиксация `CONFIRMED` и фазы `done`. | Order | `Saga.confirm`, `Orders.transition`. [Saga](../../services/order/saga.py#L62) · [Репозиторий](../../services/order/repository.py#L80) |
| `TerminalIdle` | Абстрактный переход среды для завершённого заказа. Сохраняет состояние и позволяет TLC проверять тупики до завершения. | Среда | Холостой обход при отсутствии незавершённой работы. [Выборка Outbox](../../services/order/outbox.py#L29) |

Идентификаторы в таблице указывают на программные границы. `Trial.transaction` публикует SQLite-записи вызовом `connection.commit()` и только потом пишет `transaction_committed`. В `Payment.apply` повтор с квитанцией также завершает транзакцию, но без новой строки `charges` и с `committed=False` в результате `apply`. Поэтому обработчик POST пропускает инъекцию на `payment.charge.commit` для такого повтора. [Каталог действий](../../docs/semantic-actions.md) · [Локальный commit](../../common/runtime.py#L131) · [Обработчик команды](../../common/receiver.py#L37)

## Свойства и условия прогресса

`Business` берёт опубликованный статус из Order, а остаток, резерв, баланс и списания — из устойчивых записей их владельцев. Эта проекция сохраняет эффект I1/P1 и при прежней фазе Order, и при неизвестном результате. Состояния после O3/O4 соответствуют точкам продвижения эталонного бизнес-процесса. Для safety используется `Business` на каждом шаге. Техническая фаза Order имеет собственную границу commit, поэтому `PhaseConsistency` эталона к ней напрямую неприменим. [Эталон](../OrderBusiness.tla) · [Правила стенда](../../docs/business-invariants.md)

| Свойство | Проверка в выбранной области |
|---|---|
| INV-01 `PaymentConsistency` | У `CONFIRMED` есть фактическое невозвращённое списание с правильным ключом, счётом и суммой. |
| INV-02 `InventoryConsistency` | У `CONFIRMED` есть активный резерв правильного товара, количества и ключа. |
| INV-03 `NoDoubleCharge` | Для каждого ключа число строк списания с этим ключом не превышает одного. Индексы последовательности и `effectId` различают две строки с одинаковым ключом. |
| INV-04 `NonNegativeStock` | Доступный остаток неотрицателен во всех достижимых состояниях. |
| INV-05 `CompensationConsistency` | Выполняется тривиально, поскольку `CANCELLED` недостижим. Покрытие отдельных списаний возвратами требует модели компенсаций. |
| INV-06 `NoDoubleRefund` | Выполняется тривиально, поскольку сумма возвратов в проекции всегда равна нулю. |

Дополнительно проверяются `TypeOK`, неотрицательный баланс и сохранение товара и средств. TLC проверяет тупики до `CONFIRMED`. Модель содержит только отказ F2, а `DropResponse` и `SendResponse` доступны как альтернативные действия после первого успешного P1 при бюджете 1. `Timeout` появляется только для подавленного ответа и моделирует истечение дедлайна и возврат из ожидания. Для здорового обмена предполагается доставка в пределах дедлайна. `Retry` включается после `Timeout`. Поэтому Reserve отправляется один раз, а Charge — до `1 + ResponseLossBudget` раз. Эта граница следует из переходов и бюджета, без ограничения графа через `CONSTRAINT`. [Модель отказов стенда](../../docs/failure-model.md)

`Spec` допускает stuttering и задана без fairness. Проверка достижимости показывает существование расписания с завершением после отказа. Для общего LIVE-01 потребовались бы условия справедливого обслуживания незавершённой работы, успешных обменов после исчерпания бюджета и восстановления процессов при расширении набора отказов. Результаты TLC относятся к этой спецификации и указанным конфигурациям. Соответствие границ модели коду установлено по реализации. [Предположения о прогрессе](../../docs/operational-semantics.md#конечная-проверка-и-связь-с-бизнес-моделью)

## Запуски TLC

Использованы TLC2 `2026.12.16.022133` (`7c00e6c`) и Eclipse Adoptium Java `17.0.9` на Windows. Все прогоны использовали поиск в ширину с одним worker, `-fp 0`, `-seed 1` и `-noGenerateSpecTE`. Время измерено от запуска до завершения процесса вместе со стартом JVM, при параллельном запуске проверок. Параметры каждого прогона, коды выхода и статистика сохранены в [results.json](evidence/results.json).

| Конфигурация | Сгенерировано | Различных | Время, с | Результат полного обхода |
|---|---:|---:|---:|---|
| [V8 без отказов](V8NoFault.cfg) | 22 | 21 | 9,690 | Все инварианты соблюдены |
| [V3 без отказов](V3NoFault.cfg) | 22 | 21 | 9,672 | Все инварианты соблюдены |
| [V8 с потерей ответа](V8ResponseLoss.cfg) | 35 | 33 | 9,700 | Все инварианты соблюдены |
| [V3 с потерей ответа](V3ResponseLoss.cfg) | 35 | 33 | 9,728 | Нарушен только `NoDoubleCharge` (INV-03) |

Для полного обхода дефектного V3 использован `-continue`. Эта сборка TLC сообщила о шести нарушениях `NoDoubleCharge` в разных состояниях и вернула код 0 по завершении обхода. Отдельный запуск без `-continue` остановился на первом нарушении с кодом 12 и экспортировал контрпример. Для поисков достижимости `-inv` добавляет отрицание искомого состояния. Код 12 с именем именно этого предиката подтверждает, что TLC нашёл искомое состояние.

| Поиск | Сгенерировано | Различных | Время, с | Найденный результат |
|---|---:|---:|---:|---|
| Первый сбой INV-03 в V3 | 29 | 28 | 9,723 | Два списания при `PENDING`, баланс 8000. [JSON](evidence/V3Counterexample.json) |
| Подтверждение V8 без отказов | 21 | 21 | 9,685 | `CONFIRMED`, одно списание, остаток 8, баланс 9000 |
| Подтверждение V3 без отказов | 21 | 21 | 9,765 | `CONFIRMED`, одно списание, остаток 8, баланс 9000 |
| Подтверждение V8 после F2 | 34 | 33 | 9,685 | `CONFIRMED`, бюджет израсходован, квитанция прочитана при повторе, одно списание. [JSON](evidence/V8Recovery.json) |

Команды для воспроизведения из корня репозитория приведены ниже. `$tlcJar` указывает на `tla2tools.jar`, `$tlcJava` — на Java 17 или совместимый исполняемый файл. Метаданные TLC помещаются в `.bench`.

```powershell
$tlcJava = 'C:\path\to\java.exe'
$tlcJar = 'C:\path\to\tla2tools.jar'
$tlcArgs = @('-Xmx512m', '-XX:+UseParallelGC', '-jar', $tlcJar, '-workers', '1',
             '-fp', '0', '-seed', '1', '-noGenerateSpecTE')

New-Item -ItemType Directory -Force -Path '.bench/order-execution' | Out-Null
Push-Location model
try {
    foreach ($variant in 'V8NoFault', 'V3NoFault', 'V8ResponseLoss') {
        & $tlcJava @tlcArgs -metadir "../.bench/order-execution/$variant" `
            -config "execution/$variant.cfg" OrderExecution.tla
    }
    & $tlcJava @tlcArgs -metadir '../.bench/order-execution/V3ResponseLoss' `
        -config execution/V3ResponseLoss.cfg -continue OrderExecution.tla
    & $tlcJava @tlcArgs -metadir '../.bench/order-execution/V3Counterexample' `
        -config execution/V3ResponseLoss.cfg `
        -dumpTrace json execution/evidence/V3Counterexample.json OrderExecution.tla
    foreach ($variant in 'V8', 'V3') {
        & $tlcJava @tlcArgs -metadir "../.bench/order-execution/${variant}Confirmation" `
            -config "execution/${variant}NoFault.cfg" -inv ConfirmationUnreachable OrderExecution.tla
    }
    & $tlcJava @tlcArgs -metadir '../.bench/order-execution/V8Recovery' `
        -config execution/V8ResponseLoss.cfg -inv RecoveredConfirmationUnreachable `
        -dumpTrace json execution/evidence/V8Recovery.json OrderExecution.tla
} finally {
    Pop-Location
}
```

## Контрпример и восстановление

Номера обозначают состояния в JSON TLC. Переход указан в поле `counterexample.action` для ребра, состояние — в `counterexample.state`.

| Состояния V3 | Переходы | Результат и границы кода |
|---|---|---|
| 1–11 | `CreateOrder` → `SelectIntent` → `PrepareDispatch` → `SendRequest` → `ReceiveRequest` → `CommitReserve` → `SendResponse` → `DeliverResponse` → `LearnResponse` → `SettleResult` | После I1 остаток 8. O3 переводит Order в `charge`, закрывает намерение резерва и создаёт `READY` для оплаты. [Inventory.apply](../../services/inventory/repository.py#L47) · [Orders.transition](../../services/order/repository.py#L80) |
| 12–16 | `SelectIntent` → `PrepareDispatch` → `SendRequest` → `ReceiveRequest` → `CommitCharge` | Команда `(saga-1:charge, 1)` проходит `order.payment.send` и первый `payment.charge.commit`. Списание №1 на 1000 зафиксировано, баланс 9000, квитанция отсутствует, у Order результата ещё нет. [Отправка](../../common/transport.py#L38) · [Payment.apply](../../services/payment/repository.py#L56) |
| 17–18 | `DropResponse` → `Timeout` | Кандидат ответа подавлен, бюджет исчерпан. `order.payment.timeout` даёт `Unknown(timeout)`. Баланс 9000, фаза `charge`, намерение `READY`. [Подавление ответа](../../common/receiver.py#L17) · [Таймаут](../../common/transport.py#L60) |
| 19–22 | `Retry` → `PrepareDispatch` → `SendRequest` → `ReceiveRequest` | `order.retry` создаёт попытку 2 с тем же ключом `saga-1:charge`. O2 увеличивает счётчик и затем выполняется новый POST. [Saga.advance](../../services/order/saga.py#L43) · [Orders.prepare_dispatch](../../services/order/repository.py#L64) · [Приём команды](../../common/receiver.py#L37) |
| 23 | `CommitCharge` | Второй `payment.charge.commit` добавляет строку №2 с тем же ключом. Баланс 8000 и `NoDoubleCharge` нарушен уже здесь, до ответа и O3. [Payment.apply/charge](../../services/payment/repository.py#L56) · [SQLite commit](../../common/runtime.py#L141) |

В V8 префикс до состояния 22 использует те же переходы, при этом первый P1 сохраняет квитанцию. В состоянии 23 `ReplayReceipt` читает её, баланс остаётся 9000. Затем `SendResponse → DeliverResponse → LearnResponse → SettleResult → ConfirmOrder` приносит `Known(Accepted)`, отмечает намерение оплаты `DONE` и приводит к `CONFIRMED` в состоянии 28. Предикат восстановления требует одновременно подтверждение с одним списанием, расход бюджета и фактическое чтение квитанции оплаты. [Свидетельство V8](evidence/V8Recovery.json)

Для выявления двойного списания существенны четыре различия. Локальный commit предшествует знанию Order, поэтому потеря ответа сохраняет первое списание. Outbox остаётся `READY` до O3, поэтому после таймаута возможна диспетчеризация той же операции с другой корреляцией. Квитанция хранится отдельно от списания, поэтому политика V3 оставляет повтор без сохранённого решения, а V8 читает его. Наконец, устойчивые строки эффектов различают два commit с одним `operation_id`, а достаточный баланс открывает вторую денежную запись. Наблюдаемые сообщения и журналы служат сопоставлению трассы, INV-03 проверяется по опубликованным строкам.
