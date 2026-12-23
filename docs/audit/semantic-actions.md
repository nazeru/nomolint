# Семантический каталог

[Машиночитаемый каталог](semantic-actions.json) содержит 141 конкретных идентификаторов с источниками, условиями, read/write set, группой, устойчивостью, исходами, внешними взаимодействиями, продолжениями и точками сбоя. Диапазоны включительны. Переходы между действиями показывают возможное продолжение на уровне аудита и могут пропускать промежуточные диагностические события.

Одинаковый ID удалённого commit используется записью `transaction_committed` и отдельной точкой инъекции `fault_triggered` для нового решения, включая бизнес-отказ. Replay проходит SQLite `BEGIN` и commit с `deduplicated=true`, но возвращает `committed=False` для post-commit hook обработчика. В V3 charge всегда обходит квитанцию. `.effect` и `outbox.intent.persist` фиксируют выполненный SQL до commit. [runtime.py, Trial.transaction](../../common/runtime.py#L130-L148), [receiver.py, command](../../common/receiver.py#L36-L48), [payment/repository.py, Payment.apply](../../services/payment/repository.py#L56-L76)

## Минимальные примитивы

| Примитив | Поведение и атомарность |
|---|---|
| Локальная транзакция | Старт/проверка/буфер изменений; commit — один переход устойчивого состояния одного SQLite; rollback очищает буфер. Для crash внутри группы границы доступны отдельно. |
| Чтение / ветвление | SELECT фазы, кандидатов, guard ресурса, lookup и replay. SQL-снимок локален. Guard и запись в одном `BEGIN IMMEDIATE` объединяются при абстракции. |
| Отправка / приём | Запрос и ответ — самостоятельные события; различать попытки, correlation и проверку результата. |
| Неопределённость доставки | Timeout, unavailable, invalid response, отрицательное решение и `null` lookup имеют разные ветви. |
| Планирование / повтор | Обход, компенсация, новый attempt и переотправка. Стабильная идентичность команды. |
| Сбой / восстановление | Потеря, задержка, повтор доставки, crash, старт. Важные fault checkpoints маркируют границы, включая независимый commit счётчика инъекции. |

Атомарность локальных групп опирается на `BEGIN IMMEDIATE`, один Connection и один `connection.commit()`, WAL и `synchronous=FULL`; HTTP и логирование не входят в SQLite-группу. Конкретный crash до commit требует состояния транзакции в модели, если задача различает pre/post-commit окна. Контрольная БД фиксирует счётчики отдельно. Outbox и квитанция — данные в локальных группах, собственный сетевой шаг у них отсутствует. [runtime.py, connect/initialize](../../common/runtime.py#L13-L24), [FaultInjector.increment](../../common/runtime.py#L48-L57), [Trial.transaction](../../common/runtime.py#L130-L148)

## Действия по типам

Поля «Читает» и «Пишет» включают существенные volatile значения. Группа относится к локальному SQLite commit. При пустых наборах строка «—». `checkpoint` отмечает позицию существующего действия внутри вызова, а не новый шаг протокола. Пустое поле продолжений означает, что отдельного следующего действия на данном уровне детализации нет.

### Локальные commit и их границы

#### `order.create.commit`

**Сервис / тип** order / `local_commit`

- **Условия** Валидные входные данные и новые UUID · Экспериментальный отказ подтверждения снят в обычном режиме
- **Читает** вход заказа · политика
- **Пишет** orders · outbox при atomic_creation
- **Бизнес-эффекты** PENDING/reserve, dispatches=0
- **Атомарная группа и устойчивость** O-create · SQLite, устойчиво после commit
- **Исходы** commit заказа и намерения при атомарном Outbox · commit только заказа в V4, V1 и V9 · rollback при исключении в локальной группе
- **Внешнее взаимодействие** —
- **Возможные продолжения** `order.create.response` · `order.create.between_order_and_outbox` · `outbox.pending.read`
- **Точки отказов** `order.create.commit.begin` · `order.create.commit.before_commit` · `order.create.commit.after_commit` · `order.create.commit.rollback` · `outbox.intent.persist`
- **Источник** [services/order/repository.py, Orders.create, 31–50](../../services/order/repository.py#L31-L50)

#### `order.create.commit.begin`

**Сервис / тип** order / `local_begin`

- **Условия** BEGIN IMMEDIATE успешно
- **Читает** O-create: транзакция
- **Пишет** —
- **Бизнес-эффекты** —
- **Атомарная группа и устойчивость** O-create · Внутри локальной транзакции до commit
- **Исходы** продолжение · crash (при настройке)
- **Внешнее взаимодействие** —
- **Возможные продолжения** —
- **Точки отказов** `order.create.commit.begin`
- **Источник** [common/runtime.py, Trial.transaction, 135–139](../../common/runtime.py#L135-L139)

#### `order.create.commit.before_commit`

**Сервис / тип** order / `checkpoint`

- **Условия** SQL операции завершились
- **Читает** O-create: транзакция
- **Пишет** —
- **Бизнес-эффекты** —
- **Атомарная группа и устойчивость** O-create · Внутри локальной транзакции до commit
- **Исходы** продолжение · crash (при настройке)
- **Внешнее взаимодействие** —
- **Возможные продолжения** `order.create.commit`
- **Точки отказов** `order.create.commit.before_commit`
- **Источник** [common/runtime.py, Trial.transaction, 139–141](../../common/runtime.py#L139-L141)

#### `order.create.commit.after_commit`

**Сервис / тип** order / `checkpoint`

- **Условия** SQLite commit завершился
- **Читает** O-create: транзакция
- **Пишет** —
- **Бизнес-эффекты** —
- **Атомарная группа и устойчивость** O-create · SQLite, устойчиво после commit
- **Исходы** продолжение · crash (при настройке)
- **Внешнее взаимодействие** —
- **Возможные продолжения** `order.create.commit`
- **Точки отказов** `order.create.commit.after_commit`
- **Источник** [common/runtime.py, Trial.transaction, 141–148](../../common/runtime.py#L141-L148)

#### `order.create.commit.rollback`

**Сервис / тип** order / `local_rollback`

- **Условия** исключение в активной группе, процесс жив
- **Читает** O-create: транзакция
- **Пишет** —
- **Бизнес-эффекты** Отменяет незакоммиченные SQL изменения
- **Атомарная группа и устойчивость** O-create · Изменений бизнеса нет
- **Исходы** продолжение · crash (при настройке)
- **Внешнее взаимодействие** —
- **Возможные продолжения** —
- **Точки отказов** `order.create.commit.rollback`
- **Источник** [common/runtime.py, Trial.transaction, 142–146](../../common/runtime.py#L142-L146)

#### `order.create.between_order_and_outbox`

**Сервис / тип** order / `checkpoint`

- **Условия** V4 и Order уже committed
- **Читает** политика · orders
- **Пишет** —
- **Бизнес-эффекты** Доступен устойчивый заказ без намерения
- **Атомарная группа и устойчивость** — · SQLite, устойчиво после commit
- **Исходы** перейти к отдельной записи · crash
- **Внешнее взаимодействие** —
- **Возможные продолжения** `outbox.intent.commit`
- **Точки отказов** `order.create.between_order_and_outbox`
- **Источник** [services/order/repository.py, Orders.create, 45–50](../../services/order/repository.py#L45-L50)

#### `outbox.intent.commit`

**Сервис / тип** order / `local_commit`

- **Условия** V4, заказ устойчив
- **Читает** orders
- **Пишет** outbox
- **Бизнес-эффекты** READY для reserve
- **Атомарная группа и устойчивость** O-intent · SQLite, устойчиво после commit
- **Исходы** commit · rollback
- **Внешнее взаимодействие** —
- **Возможные продолжения** `order.create.response` · `outbox.pending.read`
- **Точки отказов** `outbox.intent.commit.begin` · `outbox.intent.commit.before_commit` · `outbox.intent.commit.after_commit` · `outbox.intent.commit.rollback` · `outbox.intent.persist`
- **Источник** [services/order/repository.py, Orders.create, 45–50](../../services/order/repository.py#L45-L50)

#### `outbox.intent.commit.begin`

**Сервис / тип** order / `local_begin`

- **Условия** BEGIN IMMEDIATE успешно
- **Читает** O-intent: транзакция
- **Пишет** —
- **Бизнес-эффекты** —
- **Атомарная группа и устойчивость** O-intent · Внутри локальной транзакции до commit
- **Исходы** продолжение · crash (при настройке)
- **Внешнее взаимодействие** —
- **Возможные продолжения** —
- **Точки отказов** `outbox.intent.commit.begin`
- **Источник** [common/runtime.py, Trial.transaction, 135–139](../../common/runtime.py#L135-L139)

#### `outbox.intent.commit.before_commit`

**Сервис / тип** order / `checkpoint`

- **Условия** SQL операции завершились
- **Читает** O-intent: транзакция
- **Пишет** —
- **Бизнес-эффекты** —
- **Атомарная группа и устойчивость** O-intent · Внутри локальной транзакции до commit
- **Исходы** продолжение · crash (при настройке)
- **Внешнее взаимодействие** —
- **Возможные продолжения** `outbox.intent.commit`
- **Точки отказов** `outbox.intent.commit.before_commit`
- **Источник** [common/runtime.py, Trial.transaction, 139–141](../../common/runtime.py#L139-L141)

#### `outbox.intent.commit.after_commit`

**Сервис / тип** order / `checkpoint`

- **Условия** SQLite commit завершился
- **Читает** O-intent: транзакция
- **Пишет** —
- **Бизнес-эффекты** —
- **Атомарная группа и устойчивость** O-intent · SQLite, устойчиво после commit
- **Исходы** продолжение · crash (при настройке)
- **Внешнее взаимодействие** —
- **Возможные продолжения** `outbox.intent.commit`
- **Точки отказов** `outbox.intent.commit.after_commit`
- **Источник** [common/runtime.py, Trial.transaction, 141–148](../../common/runtime.py#L141-L148)

#### `outbox.intent.commit.rollback`

**Сервис / тип** order / `local_rollback`

- **Условия** исключение в активной группе, процесс жив
- **Читает** O-intent: транзакция
- **Пишет** —
- **Бизнес-эффекты** Отменяет незакоммиченные SQL изменения
- **Атомарная группа и устойчивость** O-intent · Изменений бизнеса нет
- **Исходы** продолжение · crash (при настройке)
- **Внешнее взаимодействие** —
- **Возможные продолжения** —
- **Точки отказов** `outbox.intent.commit.rollback`
- **Источник** [common/runtime.py, Trial.transaction, 142–146](../../common/runtime.py#L142-L146)

#### `order.dispatch.commit`

**Сервис / тип** order / `local_commit`

- **Условия** Удалённая фаза, совпадение phase
- **Читает** orders.phase · policy.dispatch · outbox.status
- **Пишет** orders.dispatches · outbox.status в V2/V5
- **Бизнес-эффекты** Счётчик +1, в V2 CLAIMED, в V5 DONE
- **Атомарная группа и устойчивость** O-dispatch · SQLite, устойчиво после commit
- **Исходы** commit · guard failure
- **Внешнее взаимодействие** —
- **Возможные продолжения** `outbox.dispatch.send` · `order.inventory.send` · `order.payment.send`
- **Точки отказов** `order.dispatch.commit.begin` · `order.dispatch.commit.before_commit` · `order.dispatch.commit.after_commit` · `order.dispatch.commit.rollback` · `outbox.dispatch.before_done`
- **Источник** [services/order/repository.py, Orders.prepare_dispatch, 64–78](../../services/order/repository.py#L64-L78)

#### `order.dispatch.commit.begin`

**Сервис / тип** order / `local_begin`

- **Условия** BEGIN IMMEDIATE успешно
- **Читает** O-dispatch: транзакция
- **Пишет** —
- **Бизнес-эффекты** —
- **Атомарная группа и устойчивость** O-dispatch · Внутри локальной транзакции до commit
- **Исходы** продолжение · crash (при настройке)
- **Внешнее взаимодействие** —
- **Возможные продолжения** —
- **Точки отказов** `order.dispatch.commit.begin`
- **Источник** [common/runtime.py, Trial.transaction, 135–139](../../common/runtime.py#L135-L139)

#### `order.dispatch.commit.before_commit`

**Сервис / тип** order / `checkpoint`

- **Условия** SQL операции завершились
- **Читает** O-dispatch: транзакция
- **Пишет** —
- **Бизнес-эффекты** —
- **Атомарная группа и устойчивость** O-dispatch · Внутри локальной транзакции до commit
- **Исходы** продолжение · crash (при настройке)
- **Внешнее взаимодействие** —
- **Возможные продолжения** `order.dispatch.commit`
- **Точки отказов** `order.dispatch.commit.before_commit`
- **Источник** [common/runtime.py, Trial.transaction, 139–141](../../common/runtime.py#L139-L141)

#### `order.dispatch.commit.after_commit`

**Сервис / тип** order / `checkpoint`

- **Условия** SQLite commit завершился
- **Читает** O-dispatch: транзакция
- **Пишет** —
- **Бизнес-эффекты** —
- **Атомарная группа и устойчивость** O-dispatch · SQLite, устойчиво после commit
- **Исходы** продолжение · crash (при настройке)
- **Внешнее взаимодействие** —
- **Возможные продолжения** `order.dispatch.commit`
- **Точки отказов** `order.dispatch.commit.after_commit`
- **Источник** [common/runtime.py, Trial.transaction, 141–148](../../common/runtime.py#L141-L148)

#### `order.dispatch.commit.rollback`

**Сервис / тип** order / `local_rollback`

- **Условия** исключение в активной группе, процесс жив
- **Читает** O-dispatch: транзакция
- **Пишет** —
- **Бизнес-эффекты** Отменяет незакоммиченные SQL изменения
- **Атомарная группа и устойчивость** O-dispatch · Изменений бизнеса нет
- **Исходы** продолжение · crash (при настройке)
- **Внешнее взаимодействие** —
- **Возможные продолжения** —
- **Точки отказов** `order.dispatch.commit.rollback`
- **Источник** [common/runtime.py, Trial.transaction, 142–146](../../common/runtime.py#L142-L146)

#### `order.reserve.result.commit`

**Сервис / тип** order / `local_commit`

- **Условия** Текущая фаза reserve; Outcome HTTP, lookup или синтетический reserve/charge в V6
- **Читает** orders.phase/reason · outcome · policy
- **Пишет** orders.status/phase/reason/dispatches · outbox при его использовании
- **Бизнес-эффекты** accepted→charge/PENDING; rejected→cancel/COMPENSATING; предыдущая команда DONE и новая READY для remote-фазы
- **Атомарная группа и устойчивость** O-result-reserve · SQLite, устойчиво после commit
- **Исходы** commit · rollback · stale phase
- **Внешнее взаимодействие** —
- **Возможные продолжения** `order.dispatch.commit` · `order.cancel.commit`
- **Точки отказов** `order.reserve.result.commit.begin` · `order.reserve.result.commit.before_commit` · `order.reserve.result.commit.after_commit` · `order.reserve.result.commit.rollback` · `outbox.dispatch.before_done` · `outbox.intent.persist`
- **Источник** [services/order/saga.py, Saga.settle, 71–86](../../services/order/saga.py#L71-L86) · [Orders.transition](../../services/order/repository.py#L80-L95)

#### `order.reserve.result.commit.begin`

**Сервис / тип** order / `local_begin`

- **Условия** BEGIN IMMEDIATE успешно
- **Читает** O-result-reserve: транзакция
- **Пишет** —
- **Бизнес-эффекты** —
- **Атомарная группа и устойчивость** O-result-reserve · Внутри локальной транзакции до commit
- **Исходы** продолжение · crash (при настройке)
- **Внешнее взаимодействие** —
- **Возможные продолжения** —
- **Точки отказов** `order.reserve.result.commit.begin`
- **Источник** [common/runtime.py, Trial.transaction, 135–139](../../common/runtime.py#L135-L139)

#### `order.reserve.result.commit.before_commit`

**Сервис / тип** order / `checkpoint`

- **Условия** SQL операции завершились
- **Читает** O-result-reserve: транзакция
- **Пишет** —
- **Бизнес-эффекты** —
- **Атомарная группа и устойчивость** O-result-reserve · Внутри локальной транзакции до commit
- **Исходы** продолжение · crash (при настройке)
- **Внешнее взаимодействие** —
- **Возможные продолжения** `order.reserve.result.commit`
- **Точки отказов** `order.reserve.result.commit.before_commit`
- **Источник** [common/runtime.py, Trial.transaction, 139–141](../../common/runtime.py#L139-L141)

#### `order.reserve.result.commit.after_commit`

**Сервис / тип** order / `checkpoint`

- **Условия** SQLite commit завершился
- **Читает** O-result-reserve: транзакция
- **Пишет** —
- **Бизнес-эффекты** —
- **Атомарная группа и устойчивость** O-result-reserve · SQLite, устойчиво после commit
- **Исходы** продолжение · crash (при настройке)
- **Внешнее взаимодействие** —
- **Возможные продолжения** `order.reserve.result.commit`
- **Точки отказов** `order.reserve.result.commit.after_commit`
- **Источник** [common/runtime.py, Trial.transaction, 141–148](../../common/runtime.py#L141-L148)

#### `order.reserve.result.commit.rollback`

**Сервис / тип** order / `local_rollback`

- **Условия** исключение в активной группе, процесс жив
- **Читает** O-result-reserve: транзакция
- **Пишет** —
- **Бизнес-эффекты** Отменяет незакоммиченные SQL изменения
- **Атомарная группа и устойчивость** O-result-reserve · Изменений бизнеса нет
- **Исходы** продолжение · crash (при настройке)
- **Внешнее взаимодействие** —
- **Возможные продолжения** —
- **Точки отказов** `order.reserve.result.commit.rollback`
- **Источник** [common/runtime.py, Trial.transaction, 142–146](../../common/runtime.py#L142-L146)

#### `order.charge.result.commit`

**Сервис / тип** order / `local_commit`

- **Условия** Текущая фаза charge; Outcome HTTP, lookup или синтетический reserve/charge в V6
- **Читает** orders.phase/reason · outcome · policy
- **Пишет** orders.status/phase/reason/dispatches · outbox при его использовании
- **Бизнес-эффекты** accepted→confirm/PENDING; rejected→release/COMPENSATING; предыдущая команда DONE и новая READY для remote-фазы
- **Атомарная группа и устойчивость** O-result-charge · SQLite, устойчиво после commit
- **Исходы** commit · rollback · stale phase
- **Внешнее взаимодействие** —
- **Возможные продолжения** `order.confirm.commit` · `order.confirm.reject.commit` · `order.compensation.start`
- **Точки отказов** `order.charge.result.commit.begin` · `order.charge.result.commit.before_commit` · `order.charge.result.commit.after_commit` · `order.charge.result.commit.rollback` · `outbox.dispatch.before_done` · `outbox.intent.persist`
- **Источник** [services/order/saga.py, Saga.settle, 71–86](../../services/order/saga.py#L71-L86) · [Orders.transition](../../services/order/repository.py#L80-L95)

#### `order.charge.result.commit.begin`

**Сервис / тип** order / `local_begin`

- **Условия** BEGIN IMMEDIATE успешно
- **Читает** O-result-charge: транзакция
- **Пишет** —
- **Бизнес-эффекты** —
- **Атомарная группа и устойчивость** O-result-charge · Внутри локальной транзакции до commit
- **Исходы** продолжение · crash (при настройке)
- **Внешнее взаимодействие** —
- **Возможные продолжения** —
- **Точки отказов** `order.charge.result.commit.begin`
- **Источник** [common/runtime.py, Trial.transaction, 135–139](../../common/runtime.py#L135-L139)

#### `order.charge.result.commit.before_commit`

**Сервис / тип** order / `checkpoint`

- **Условия** SQL операции завершились
- **Читает** O-result-charge: транзакция
- **Пишет** —
- **Бизнес-эффекты** —
- **Атомарная группа и устойчивость** O-result-charge · Внутри локальной транзакции до commit
- **Исходы** продолжение · crash (при настройке)
- **Внешнее взаимодействие** —
- **Возможные продолжения** `order.charge.result.commit`
- **Точки отказов** `order.charge.result.commit.before_commit`
- **Источник** [common/runtime.py, Trial.transaction, 139–141](../../common/runtime.py#L139-L141)

#### `order.charge.result.commit.after_commit`

**Сервис / тип** order / `checkpoint`

- **Условия** SQLite commit завершился
- **Читает** O-result-charge: транзакция
- **Пишет** —
- **Бизнес-эффекты** —
- **Атомарная группа и устойчивость** O-result-charge · SQLite, устойчиво после commit
- **Исходы** продолжение · crash (при настройке)
- **Внешнее взаимодействие** —
- **Возможные продолжения** `order.charge.result.commit`
- **Точки отказов** `order.charge.result.commit.after_commit`
- **Источник** [common/runtime.py, Trial.transaction, 141–148](../../common/runtime.py#L141-L148)

#### `order.charge.result.commit.rollback`

**Сервис / тип** order / `local_rollback`

- **Условия** исключение в активной группе, процесс жив
- **Читает** O-result-charge: транзакция
- **Пишет** —
- **Бизнес-эффекты** Отменяет незакоммиченные SQL изменения
- **Атомарная группа и устойчивость** O-result-charge · Изменений бизнеса нет
- **Исходы** продолжение · crash (при настройке)
- **Внешнее взаимодействие** —
- **Возможные продолжения** —
- **Точки отказов** `order.charge.result.commit.rollback`
- **Источник** [common/runtime.py, Trial.transaction, 142–146](../../common/runtime.py#L142-L146)

#### `order.refund.result.commit`

**Сервис / тип** order / `local_commit`

- **Условия** Текущая фаза refund; Outcome HTTP, lookup или синтетический reserve/charge в V6
- **Читает** orders.phase/reason · outcome · policy
- **Пишет** orders.status/phase/reason/dispatches · outbox при его использовании
- **Бизнес-эффекты** accepted→release/COMPENSATING; rejected→RuntimeError; предыдущая команда DONE и новая READY для remote-фазы
- **Атомарная группа и устойчивость** O-result-refund · SQLite, устойчиво после commit
- **Исходы** commit · rollback · stale phase
- **Внешнее взаимодействие** —
- **Возможные продолжения** `order.compensation.start`
- **Точки отказов** `order.refund.result.commit.begin` · `order.refund.result.commit.before_commit` · `order.refund.result.commit.after_commit` · `order.refund.result.commit.rollback` · `outbox.dispatch.before_done` · `outbox.intent.persist`
- **Источник** [services/order/saga.py, Saga.settle, 71–86](../../services/order/saga.py#L71-L86) · [Orders.transition](../../services/order/repository.py#L80-L95)

#### `order.refund.result.commit.begin`

**Сервис / тип** order / `local_begin`

- **Условия** BEGIN IMMEDIATE успешно
- **Читает** O-result-refund: транзакция
- **Пишет** —
- **Бизнес-эффекты** —
- **Атомарная группа и устойчивость** O-result-refund · Внутри локальной транзакции до commit
- **Исходы** продолжение · crash (при настройке)
- **Внешнее взаимодействие** —
- **Возможные продолжения** —
- **Точки отказов** `order.refund.result.commit.begin`
- **Источник** [common/runtime.py, Trial.transaction, 135–139](../../common/runtime.py#L135-L139)

#### `order.refund.result.commit.before_commit`

**Сервис / тип** order / `checkpoint`

- **Условия** SQL операции завершились
- **Читает** O-result-refund: транзакция
- **Пишет** —
- **Бизнес-эффекты** —
- **Атомарная группа и устойчивость** O-result-refund · Внутри локальной транзакции до commit
- **Исходы** продолжение · crash (при настройке)
- **Внешнее взаимодействие** —
- **Возможные продолжения** `order.refund.result.commit`
- **Точки отказов** `order.refund.result.commit.before_commit`
- **Источник** [common/runtime.py, Trial.transaction, 139–141](../../common/runtime.py#L139-L141)

#### `order.refund.result.commit.after_commit`

**Сервис / тип** order / `checkpoint`

- **Условия** SQLite commit завершился
- **Читает** O-result-refund: транзакция
- **Пишет** —
- **Бизнес-эффекты** —
- **Атомарная группа и устойчивость** O-result-refund · SQLite, устойчиво после commit
- **Исходы** продолжение · crash (при настройке)
- **Внешнее взаимодействие** —
- **Возможные продолжения** `order.refund.result.commit`
- **Точки отказов** `order.refund.result.commit.after_commit`
- **Источник** [common/runtime.py, Trial.transaction, 141–148](../../common/runtime.py#L141-L148)

#### `order.refund.result.commit.rollback`

**Сервис / тип** order / `local_rollback`

- **Условия** исключение в активной группе, процесс жив
- **Читает** O-result-refund: транзакция
- **Пишет** —
- **Бизнес-эффекты** Отменяет незакоммиченные SQL изменения
- **Атомарная группа и устойчивость** O-result-refund · Изменений бизнеса нет
- **Исходы** продолжение · crash (при настройке)
- **Внешнее взаимодействие** —
- **Возможные продолжения** —
- **Точки отказов** `order.refund.result.commit.rollback`
- **Источник** [common/runtime.py, Trial.transaction, 142–146](../../common/runtime.py#L142-L146)

#### `order.release.result.commit`

**Сервис / тип** order / `local_commit`

- **Условия** Текущая фаза release; Outcome HTTP, lookup или синтетический reserve/charge в V6
- **Читает** orders.phase/reason · outcome · policy
- **Пишет** orders.status/phase/reason/dispatches · outbox при его использовании
- **Бизнес-эффекты** accepted→cancel/COMPENSATING; rejected→RuntimeError; предыдущая команда DONE и новая READY для remote-фазы
- **Атомарная группа и устойчивость** O-result-release · SQLite, устойчиво после commit
- **Исходы** commit · rollback · stale phase
- **Внешнее взаимодействие** —
- **Возможные продолжения** `order.cancel.commit`
- **Точки отказов** `order.release.result.commit.begin` · `order.release.result.commit.before_commit` · `order.release.result.commit.after_commit` · `order.release.result.commit.rollback` · `outbox.dispatch.before_done` · `outbox.intent.persist`
- **Источник** [services/order/saga.py, Saga.settle, 71–86](../../services/order/saga.py#L71-L86) · [Orders.transition](../../services/order/repository.py#L80-L95)

#### `order.release.result.commit.begin`

**Сервис / тип** order / `local_begin`

- **Условия** BEGIN IMMEDIATE успешно
- **Читает** O-result-release: транзакция
- **Пишет** —
- **Бизнес-эффекты** —
- **Атомарная группа и устойчивость** O-result-release · Внутри локальной транзакции до commit
- **Исходы** продолжение · crash (при настройке)
- **Внешнее взаимодействие** —
- **Возможные продолжения** —
- **Точки отказов** `order.release.result.commit.begin`
- **Источник** [common/runtime.py, Trial.transaction, 135–139](../../common/runtime.py#L135-L139)

#### `order.release.result.commit.before_commit`

**Сервис / тип** order / `checkpoint`

- **Условия** SQL операции завершились
- **Читает** O-result-release: транзакция
- **Пишет** —
- **Бизнес-эффекты** —
- **Атомарная группа и устойчивость** O-result-release · Внутри локальной транзакции до commit
- **Исходы** продолжение · crash (при настройке)
- **Внешнее взаимодействие** —
- **Возможные продолжения** `order.release.result.commit`
- **Точки отказов** `order.release.result.commit.before_commit`
- **Источник** [common/runtime.py, Trial.transaction, 139–141](../../common/runtime.py#L139-L141)

#### `order.release.result.commit.after_commit`

**Сервис / тип** order / `checkpoint`

- **Условия** SQLite commit завершился
- **Читает** O-result-release: транзакция
- **Пишет** —
- **Бизнес-эффекты** —
- **Атомарная группа и устойчивость** O-result-release · SQLite, устойчиво после commit
- **Исходы** продолжение · crash (при настройке)
- **Внешнее взаимодействие** —
- **Возможные продолжения** `order.release.result.commit`
- **Точки отказов** `order.release.result.commit.after_commit`
- **Источник** [common/runtime.py, Trial.transaction, 141–148](../../common/runtime.py#L141-L148)

#### `order.release.result.commit.rollback`

**Сервис / тип** order / `local_rollback`

- **Условия** исключение в активной группе, процесс жив
- **Читает** O-result-release: транзакция
- **Пишет** —
- **Бизнес-эффекты** Отменяет незакоммиченные SQL изменения
- **Атомарная группа и устойчивость** O-result-release · Изменений бизнеса нет
- **Исходы** продолжение · crash (при настройке)
- **Внешнее взаимодействие** —
- **Возможные продолжения** —
- **Точки отказов** `order.release.result.commit.rollback`
- **Источник** [common/runtime.py, Trial.transaction, 142–146](../../common/runtime.py#L142-L146)

#### `order.confirm.commit`

**Сервис / тип** order / `local_commit`

- **Условия** confirm и reject_confirmation=false
- **Читает** orders.phase/reason/reject_confirmation · policy
- **Пишет** orders.status/phase/reason/dispatches · outbox при переходе к remote
- **Бизнес-эффекты** CONFIRMED/done
- **Атомарная группа и устойчивость** O-confirm · SQLite, устойчиво после commit
- **Исходы** commit · stale phase
- **Внешнее взаимодействие** —
- **Возможные продолжения** `order.state.read`
- **Точки отказов** `order.confirm.commit.begin` · `order.confirm.commit.before_commit` · `order.confirm.commit.after_commit` · `order.confirm.commit.rollback`
- **Источник** [services/order/saga.py, Saga.confirm, 62–66](../../services/order/saga.py#L62-L66) · [Orders.transition](../../services/order/repository.py#L80-L95)

#### `order.confirm.commit.begin`

**Сервис / тип** order / `local_begin`

- **Условия** BEGIN IMMEDIATE успешно
- **Читает** O-confirm: транзакция
- **Пишет** —
- **Бизнес-эффекты** —
- **Атомарная группа и устойчивость** O-confirm · Внутри локальной транзакции до commit
- **Исходы** продолжение · crash (при настройке)
- **Внешнее взаимодействие** —
- **Возможные продолжения** —
- **Точки отказов** `order.confirm.commit.begin`
- **Источник** [common/runtime.py, Trial.transaction, 135–139](../../common/runtime.py#L135-L139)

#### `order.confirm.commit.before_commit`

**Сервис / тип** order / `checkpoint`

- **Условия** SQL операции завершились
- **Читает** O-confirm: транзакция
- **Пишет** —
- **Бизнес-эффекты** —
- **Атомарная группа и устойчивость** O-confirm · Внутри локальной транзакции до commit
- **Исходы** продолжение · crash (при настройке)
- **Внешнее взаимодействие** —
- **Возможные продолжения** `order.confirm.commit`
- **Точки отказов** `order.confirm.commit.before_commit`
- **Источник** [common/runtime.py, Trial.transaction, 139–141](../../common/runtime.py#L139-L141)

#### `order.confirm.commit.after_commit`

**Сервис / тип** order / `checkpoint`

- **Условия** SQLite commit завершился
- **Читает** O-confirm: транзакция
- **Пишет** —
- **Бизнес-эффекты** —
- **Атомарная группа и устойчивость** O-confirm · SQLite, устойчиво после commit
- **Исходы** продолжение · crash (при настройке)
- **Внешнее взаимодействие** —
- **Возможные продолжения** `order.confirm.commit`
- **Точки отказов** `order.confirm.commit.after_commit`
- **Источник** [common/runtime.py, Trial.transaction, 141–148](../../common/runtime.py#L141-L148)

#### `order.confirm.commit.rollback`

**Сервис / тип** order / `local_rollback`

- **Условия** исключение в активной группе, процесс жив
- **Читает** O-confirm: транзакция
- **Пишет** —
- **Бизнес-эффекты** Отменяет незакоммиченные SQL изменения
- **Атомарная группа и устойчивость** O-confirm · Изменений бизнеса нет
- **Исходы** продолжение · crash (при настройке)
- **Внешнее взаимодействие** —
- **Возможные продолжения** —
- **Точки отказов** `order.confirm.commit.rollback`
- **Источник** [common/runtime.py, Trial.transaction, 142–146](../../common/runtime.py#L142-L146)

#### `order.confirm.reject.commit`

**Сервис / тип** order / `local_commit`

- **Условия** confirm и reject_confirmation=true
- **Читает** orders.phase/reason/reject_confirmation · policy
- **Пишет** orders.status/phase/reason/dispatches · outbox при переходе к remote
- **Бизнес-эффекты** COMPENSATING/refund, в V7 COMPENSATING/release
- **Атомарная группа и устойчивость** O-confirm-reject · SQLite, устойчиво после commit
- **Исходы** commit · stale phase
- **Внешнее взаимодействие** —
- **Возможные продолжения** `order.compensation.start`
- **Точки отказов** `order.confirm.reject.commit.begin` · `order.confirm.reject.commit.before_commit` · `order.confirm.reject.commit.after_commit` · `order.confirm.reject.commit.rollback` · `outbox.intent.persist`
- **Источник** [services/order/saga.py, Saga.confirm, 62–69](../../services/order/saga.py#L62-L69) · [Orders.transition](../../services/order/repository.py#L80-L95)

#### `order.confirm.reject.commit.begin`

**Сервис / тип** order / `local_begin`

- **Условия** BEGIN IMMEDIATE успешно
- **Читает** O-confirm-reject: транзакция
- **Пишет** —
- **Бизнес-эффекты** —
- **Атомарная группа и устойчивость** O-confirm-reject · Внутри локальной транзакции до commit
- **Исходы** продолжение · crash (при настройке)
- **Внешнее взаимодействие** —
- **Возможные продолжения** —
- **Точки отказов** `order.confirm.reject.commit.begin`
- **Источник** [common/runtime.py, Trial.transaction, 135–139](../../common/runtime.py#L135-L139)

#### `order.confirm.reject.commit.before_commit`

**Сервис / тип** order / `checkpoint`

- **Условия** SQL операции завершились
- **Читает** O-confirm-reject: транзакция
- **Пишет** —
- **Бизнес-эффекты** —
- **Атомарная группа и устойчивость** O-confirm-reject · Внутри локальной транзакции до commit
- **Исходы** продолжение · crash (при настройке)
- **Внешнее взаимодействие** —
- **Возможные продолжения** `order.confirm.reject.commit`
- **Точки отказов** `order.confirm.reject.commit.before_commit`
- **Источник** [common/runtime.py, Trial.transaction, 139–141](../../common/runtime.py#L139-L141)

#### `order.confirm.reject.commit.after_commit`

**Сервис / тип** order / `checkpoint`

- **Условия** SQLite commit завершился
- **Читает** O-confirm-reject: транзакция
- **Пишет** —
- **Бизнес-эффекты** —
- **Атомарная группа и устойчивость** O-confirm-reject · SQLite, устойчиво после commit
- **Исходы** продолжение · crash (при настройке)
- **Внешнее взаимодействие** —
- **Возможные продолжения** `order.confirm.reject.commit`
- **Точки отказов** `order.confirm.reject.commit.after_commit`
- **Источник** [common/runtime.py, Trial.transaction, 141–148](../../common/runtime.py#L141-L148)

#### `order.confirm.reject.commit.rollback`

**Сервис / тип** order / `local_rollback`

- **Условия** исключение в активной группе, процесс жив
- **Читает** O-confirm-reject: транзакция
- **Пишет** —
- **Бизнес-эффекты** Отменяет незакоммиченные SQL изменения
- **Атомарная группа и устойчивость** O-confirm-reject · Изменений бизнеса нет
- **Исходы** продолжение · crash (при настройке)
- **Внешнее взаимодействие** —
- **Возможные продолжения** —
- **Точки отказов** `order.confirm.reject.commit.rollback`
- **Источник** [common/runtime.py, Trial.transaction, 142–146](../../common/runtime.py#L142-L146)

#### `order.cancel.commit`

**Сервис / тип** order / `local_commit`

- **Условия** cancel
- **Читает** orders.phase/reason/reject_confirmation · policy
- **Пишет** orders.status/phase/reason/dispatches · outbox при переходе к remote
- **Бизнес-эффекты** CANCELLED/done, причина сохраняется
- **Атомарная группа и устойчивость** O-cancel · SQLite, устойчиво после commit
- **Исходы** commit · stale phase
- **Внешнее взаимодействие** —
- **Возможные продолжения** `order.state.read`
- **Точки отказов** `order.cancel.commit.begin` · `order.cancel.commit.before_commit` · `order.cancel.commit.after_commit` · `order.cancel.commit.rollback`
- **Источник** [services/order/saga.py, Saga.advance, 14–23](../../services/order/saga.py#L14-L23) · [Orders.transition](../../services/order/repository.py#L80-L95)

#### `order.cancel.commit.begin`

**Сервис / тип** order / `local_begin`

- **Условия** BEGIN IMMEDIATE успешно
- **Читает** O-cancel: транзакция
- **Пишет** —
- **Бизнес-эффекты** —
- **Атомарная группа и устойчивость** O-cancel · Внутри локальной транзакции до commit
- **Исходы** продолжение · crash (при настройке)
- **Внешнее взаимодействие** —
- **Возможные продолжения** —
- **Точки отказов** `order.cancel.commit.begin`
- **Источник** [common/runtime.py, Trial.transaction, 135–139](../../common/runtime.py#L135-L139)

#### `order.cancel.commit.before_commit`

**Сервис / тип** order / `checkpoint`

- **Условия** SQL операции завершились
- **Читает** O-cancel: транзакция
- **Пишет** —
- **Бизнес-эффекты** —
- **Атомарная группа и устойчивость** O-cancel · Внутри локальной транзакции до commit
- **Исходы** продолжение · crash (при настройке)
- **Внешнее взаимодействие** —
- **Возможные продолжения** `order.cancel.commit`
- **Точки отказов** `order.cancel.commit.before_commit`
- **Источник** [common/runtime.py, Trial.transaction, 139–141](../../common/runtime.py#L139-L141)

#### `order.cancel.commit.after_commit`

**Сервис / тип** order / `checkpoint`

- **Условия** SQLite commit завершился
- **Читает** O-cancel: транзакция
- **Пишет** —
- **Бизнес-эффекты** —
- **Атомарная группа и устойчивость** O-cancel · SQLite, устойчиво после commit
- **Исходы** продолжение · crash (при настройке)
- **Внешнее взаимодействие** —
- **Возможные продолжения** `order.cancel.commit`
- **Точки отказов** `order.cancel.commit.after_commit`
- **Источник** [common/runtime.py, Trial.transaction, 141–148](../../common/runtime.py#L141-L148)

#### `order.cancel.commit.rollback`

**Сервис / тип** order / `local_rollback`

- **Условия** исключение в активной группе, процесс жив
- **Читает** O-cancel: транзакция
- **Пишет** —
- **Бизнес-эффекты** Отменяет незакоммиченные SQL изменения
- **Атомарная группа и устойчивость** O-cancel · Изменений бизнеса нет
- **Исходы** продолжение · crash (при настройке)
- **Внешнее взаимодействие** —
- **Возможные продолжения** —
- **Точки отказов** `order.cancel.commit.rollback`
- **Источник** [common/runtime.py, Trial.transaction, 142–146](../../common/runtime.py#L142-L146)

#### `inventory.reserve.commit`

**Сервис / тип** inventory / `local_commit`

- **Условия** Получена подходящая команда; проверка и SQL в BEGIN IMMEDIATE
- **Читает** stock · receipts
- **Пишет** stock · reservations · receipts
- **Бизнес-эффекты** available -= quantity и ACTIVE или только отрицательная квитанция
- **Атомарная группа и устойчивость** R-reserve · SQLite, устойчиво после commit
- **Исходы** accepted · insufficient_stock · replay · conflict · rollback
- **Внешнее взаимодействие** —
- **Возможные продолжения** `inventory.reserve.before_response`
- **Точки отказов** `inventory.reserve.commit.begin` · `inventory.reserve.commit.before_commit` · `inventory.reserve.commit.after_commit` · `inventory.reserve.commit.rollback` · `inventory.reserve.effect` · `inventory.reserve.commit` · `inventory.reserve.before_response`
- **Источник** [services/inventory/repository.py, Inventory.apply, 47–64](../../services/inventory/repository.py#L47-L64) · [Inventory.reserve](../../services/inventory/repository.py#L66-L82) · [get_receipt/check_replay/record](../../common/receipts.py#L18-L37) · [add_remote_routes.command](../../common/receiver.py#L36-L48)

#### `inventory.reserve.commit.begin`

**Сервис / тип** inventory / `local_begin`

- **Условия** BEGIN IMMEDIATE успешно
- **Читает** R-reserve: транзакция
- **Пишет** —
- **Бизнес-эффекты** —
- **Атомарная группа и устойчивость** R-reserve · Внутри локальной транзакции до commit
- **Исходы** продолжение · crash (при настройке)
- **Внешнее взаимодействие** —
- **Возможные продолжения** —
- **Точки отказов** `inventory.reserve.commit.begin`
- **Источник** [common/runtime.py, Trial.transaction, 135–139](../../common/runtime.py#L135-L139)

#### `inventory.reserve.commit.before_commit`

**Сервис / тип** inventory / `checkpoint`

- **Условия** SQL операции завершились
- **Читает** R-reserve: транзакция
- **Пишет** —
- **Бизнес-эффекты** —
- **Атомарная группа и устойчивость** R-reserve · Внутри локальной транзакции до commit
- **Исходы** продолжение · crash (при настройке)
- **Внешнее взаимодействие** —
- **Возможные продолжения** `inventory.reserve.commit`
- **Точки отказов** `inventory.reserve.commit.before_commit`
- **Источник** [common/runtime.py, Trial.transaction, 139–141](../../common/runtime.py#L139-L141)

#### `inventory.reserve.commit.after_commit`

**Сервис / тип** inventory / `checkpoint`

- **Условия** SQLite commit завершился
- **Читает** R-reserve: транзакция
- **Пишет** —
- **Бизнес-эффекты** —
- **Атомарная группа и устойчивость** R-reserve · SQLite, устойчиво после commit
- **Исходы** продолжение · crash (при настройке)
- **Внешнее взаимодействие** —
- **Возможные продолжения** `inventory.reserve.commit`
- **Точки отказов** `inventory.reserve.commit.after_commit`
- **Источник** [common/runtime.py, Trial.transaction, 141–148](../../common/runtime.py#L141-L148)

#### `inventory.reserve.commit.rollback`

**Сервис / тип** inventory / `local_rollback`

- **Условия** исключение в активной группе, процесс жив
- **Читает** R-reserve: транзакция
- **Пишет** —
- **Бизнес-эффекты** Отменяет незакоммиченные SQL изменения
- **Атомарная группа и устойчивость** R-reserve · Изменений бизнеса нет
- **Исходы** продолжение · crash (при настройке)
- **Внешнее взаимодействие** —
- **Возможные продолжения** —
- **Точки отказов** `inventory.reserve.commit.rollback`
- **Источник** [common/runtime.py, Trial.transaction, 142–146](../../common/runtime.py#L142-L146)

#### `inventory.reserve.effect`

**Сервис / тип** inventory / `checkpoint`

- **Условия** Вызов доменной функции изменил бизнес-строки
- **Читает** stock · receipts
- **Пишет** stock · reservations
- **Бизнес-эффекты** available -= quantity и ACTIVE или только отрицательная квитанция
- **Атомарная группа и устойчивость** R-reserve · Внутри локальной транзакции до commit
- **Исходы** вставка receipt при включённой защите · crash
- **Внешнее взаимодействие** —
- **Возможные продолжения** `inventory.reserve.commit.before_commit`
- **Точки отказов** `inventory.reserve.effect`
- **Источник** [services/inventory/repository.py, Inventory.apply, 47–64](../../services/inventory/repository.py#L47-L64)

#### `inventory.reserve.before_response`

**Сервис / тип** inventory / `checkpoint`

- **Условия** apply вернул Outcome, транзакция завершилась
- **Читает** outcome · две потенциальные fault-точки
- **Пишет** response_id
- **Бизнес-эффекты** —
- **Атомарная группа и устойчивость** — · Volatile
- **Исходы** ответ · drop · delay · crash
- **Внешнее взаимодействие** ASGI response
- **Возможные продолжения** `inventory.reserve.response`
- **Точки отказов** `inventory.reserve.before_response` · `inventory.reserve.commit`
- **Источник** [common/receiver.py, send_outcome, 17–24](../../common/receiver.py#L17-L24)

#### `inventory.release.commit`

**Сервис / тип** inventory / `local_commit`

- **Условия** Получена подходящая команда; проверка и SQL в BEGIN IMMEDIATE
- **Читает** reservations · stock · receipts
- **Пишет** reservations · stock · receipts
- **Бизнес-эффекты** RELEASED для подходящих ACTIVE, +quantity по каждой; возможен no-op
- **Атомарная группа и устойчивость** R-release · SQLite, устойчиво после commit
- **Исходы** accepted · no-op · replay · conflict · rollback
- **Внешнее взаимодействие** —
- **Возможные продолжения** `inventory.release.before_response`
- **Точки отказов** `inventory.release.commit.begin` · `inventory.release.commit.before_commit` · `inventory.release.commit.after_commit` · `inventory.release.commit.rollback` · `inventory.release.effect` · `inventory.release.commit` · `inventory.release.before_response`
- **Источник** [services/inventory/repository.py, Inventory.apply, 47–64](../../services/inventory/repository.py#L47-L64) · [Inventory.release](../../services/inventory/repository.py#L84-L102) · [get_receipt/check_replay/record](../../common/receipts.py#L18-L37) · [add_remote_routes.command](../../common/receiver.py#L36-L48)

#### `inventory.release.commit.begin`

**Сервис / тип** inventory / `local_begin`

- **Условия** BEGIN IMMEDIATE успешно
- **Читает** R-release: транзакция
- **Пишет** —
- **Бизнес-эффекты** —
- **Атомарная группа и устойчивость** R-release · Внутри локальной транзакции до commit
- **Исходы** продолжение · crash (при настройке)
- **Внешнее взаимодействие** —
- **Возможные продолжения** —
- **Точки отказов** `inventory.release.commit.begin`
- **Источник** [common/runtime.py, Trial.transaction, 135–139](../../common/runtime.py#L135-L139)

#### `inventory.release.commit.before_commit`

**Сервис / тип** inventory / `checkpoint`

- **Условия** SQL операции завершились
- **Читает** R-release: транзакция
- **Пишет** —
- **Бизнес-эффекты** —
- **Атомарная группа и устойчивость** R-release · Внутри локальной транзакции до commit
- **Исходы** продолжение · crash (при настройке)
- **Внешнее взаимодействие** —
- **Возможные продолжения** `inventory.release.commit`
- **Точки отказов** `inventory.release.commit.before_commit`
- **Источник** [common/runtime.py, Trial.transaction, 139–141](../../common/runtime.py#L139-L141)

#### `inventory.release.commit.after_commit`

**Сервис / тип** inventory / `checkpoint`

- **Условия** SQLite commit завершился
- **Читает** R-release: транзакция
- **Пишет** —
- **Бизнес-эффекты** —
- **Атомарная группа и устойчивость** R-release · SQLite, устойчиво после commit
- **Исходы** продолжение · crash (при настройке)
- **Внешнее взаимодействие** —
- **Возможные продолжения** `inventory.release.commit`
- **Точки отказов** `inventory.release.commit.after_commit`
- **Источник** [common/runtime.py, Trial.transaction, 141–148](../../common/runtime.py#L141-L148)

#### `inventory.release.commit.rollback`

**Сервис / тип** inventory / `local_rollback`

- **Условия** исключение в активной группе, процесс жив
- **Читает** R-release: транзакция
- **Пишет** —
- **Бизнес-эффекты** Отменяет незакоммиченные SQL изменения
- **Атомарная группа и устойчивость** R-release · Изменений бизнеса нет
- **Исходы** продолжение · crash (при настройке)
- **Внешнее взаимодействие** —
- **Возможные продолжения** —
- **Точки отказов** `inventory.release.commit.rollback`
- **Источник** [common/runtime.py, Trial.transaction, 142–146](../../common/runtime.py#L142-L146)

#### `inventory.release.effect`

**Сервис / тип** inventory / `checkpoint`

- **Условия** Вызов доменной функции изменил бизнес-строки
- **Читает** reservations · stock · receipts
- **Пишет** reservations · stock
- **Бизнес-эффекты** RELEASED для подходящих ACTIVE, +quantity по каждой; возможен no-op
- **Атомарная группа и устойчивость** R-release · Внутри локальной транзакции до commit
- **Исходы** вставка receipt при включённой защите · crash
- **Внешнее взаимодействие** —
- **Возможные продолжения** `inventory.release.commit.before_commit`
- **Точки отказов** `inventory.release.effect`
- **Источник** [services/inventory/repository.py, Inventory.apply, 47–64](../../services/inventory/repository.py#L47-L64)

#### `inventory.release.before_response`

**Сервис / тип** inventory / `checkpoint`

- **Условия** apply вернул Outcome, транзакция завершилась
- **Читает** outcome · две потенциальные fault-точки
- **Пишет** response_id
- **Бизнес-эффекты** —
- **Атомарная группа и устойчивость** — · Volatile
- **Исходы** ответ · drop · delay · crash
- **Внешнее взаимодействие** ASGI response
- **Возможные продолжения** `inventory.release.response`
- **Точки отказов** `inventory.release.before_response` · `inventory.release.commit`
- **Источник** [common/receiver.py, send_outcome, 17–24](../../common/receiver.py#L17-L24)

#### `payment.charge.commit`

**Сервис / тип** payment / `local_commit`

- **Условия** Получена команда charge · Текущая транзакция BEGIN IMMEDIATE · V3 пропускает receipt, иначе проверяет совместимость payload или выполняет новое решение
- **Читает** accounts · receipts кроме V3
- **Пишет** accounts · charges · receipts кроме V3
- **Бизнес-эффекты** balance -= amount и строка charge или недостаток средств
- **Атомарная группа и устойчивость** R-charge · SQLite, устойчиво после commit
- **Исходы** accepted · insufficient_funds · replay кроме V3 · conflict при receipt · rollback
- **Внешнее взаимодействие** —
- **Возможные продолжения** `payment.charge.before_response`
- **Точки отказов** `payment.charge.commit.begin` · `payment.charge.commit.before_commit` · `payment.charge.commit.after_commit` · `payment.charge.commit.rollback` · `payment.charge.effect` · `payment.charge.commit` · `payment.charge.before_response`
- **Источник** [services/payment/repository.py, Payment.apply, 56–76](../../services/payment/repository.py#L56-L76) · [Payment.charge](../../services/payment/repository.py#L78-L96) · [get_receipt/check_replay/record](../../common/receipts.py#L18-L37) · [add_remote_routes.command](../../common/receiver.py#L36-L48)

#### `payment.charge.commit.begin`

**Сервис / тип** payment / `local_begin`

- **Условия** BEGIN IMMEDIATE успешно
- **Читает** R-charge: транзакция
- **Пишет** —
- **Бизнес-эффекты** —
- **Атомарная группа и устойчивость** R-charge · Внутри локальной транзакции до commit
- **Исходы** продолжение · crash (при настройке)
- **Внешнее взаимодействие** —
- **Возможные продолжения** —
- **Точки отказов** `payment.charge.commit.begin`
- **Источник** [common/runtime.py, Trial.transaction, 135–139](../../common/runtime.py#L135-L139)

#### `payment.charge.commit.before_commit`

**Сервис / тип** payment / `checkpoint`

- **Условия** SQL операции завершились
- **Читает** R-charge: транзакция
- **Пишет** —
- **Бизнес-эффекты** —
- **Атомарная группа и устойчивость** R-charge · Внутри локальной транзакции до commit
- **Исходы** продолжение · crash (при настройке)
- **Внешнее взаимодействие** —
- **Возможные продолжения** `payment.charge.commit`
- **Точки отказов** `payment.charge.commit.before_commit`
- **Источник** [common/runtime.py, Trial.transaction, 139–141](../../common/runtime.py#L139-L141)

#### `payment.charge.commit.after_commit`

**Сервис / тип** payment / `checkpoint`

- **Условия** SQLite commit завершился
- **Читает** R-charge: транзакция
- **Пишет** —
- **Бизнес-эффекты** —
- **Атомарная группа и устойчивость** R-charge · SQLite, устойчиво после commit
- **Исходы** продолжение · crash (при настройке)
- **Внешнее взаимодействие** —
- **Возможные продолжения** `payment.charge.commit`
- **Точки отказов** `payment.charge.commit.after_commit`
- **Источник** [common/runtime.py, Trial.transaction, 141–148](../../common/runtime.py#L141-L148)

#### `payment.charge.commit.rollback`

**Сервис / тип** payment / `local_rollback`

- **Условия** исключение в активной группе, процесс жив
- **Читает** R-charge: транзакция
- **Пишет** —
- **Бизнес-эффекты** Отменяет незакоммиченные SQL изменения
- **Атомарная группа и устойчивость** R-charge · Изменений бизнеса нет
- **Исходы** продолжение · crash (при настройке)
- **Внешнее взаимодействие** —
- **Возможные продолжения** —
- **Точки отказов** `payment.charge.commit.rollback`
- **Источник** [common/runtime.py, Trial.transaction, 142–146](../../common/runtime.py#L142-L146)

#### `payment.charge.effect`

**Сервис / тип** payment / `checkpoint`

- **Условия** Вызов доменной функции изменил бизнес-строки
- **Читает** accounts · receipts кроме V3
- **Пишет** accounts · charges
- **Бизнес-эффекты** balance -= amount и строка charge или недостаток средств
- **Атомарная группа и устойчивость** R-charge · Внутри локальной транзакции до commit
- **Исходы** вставка receipt при включённой защите · crash
- **Внешнее взаимодействие** —
- **Возможные продолжения** `payment.charge.commit.before_commit`
- **Точки отказов** `payment.charge.effect`
- **Источник** [services/payment/repository.py, Payment.apply, 56–76](../../services/payment/repository.py#L56-L76)

#### `payment.charge.before_response`

**Сервис / тип** payment / `checkpoint`

- **Условия** apply вернул Outcome, транзакция завершилась
- **Читает** outcome · две потенциальные fault-точки
- **Пишет** response_id
- **Бизнес-эффекты** —
- **Атомарная группа и устойчивость** — · Volatile
- **Исходы** ответ · drop · delay · crash
- **Внешнее взаимодействие** ASGI response
- **Возможные продолжения** `payment.charge.response`
- **Точки отказов** `payment.charge.before_response` · `payment.charge.commit`
- **Источник** [common/receiver.py, send_outcome, 17–24](../../common/receiver.py#L17-L24)

#### `payment.refund.commit`

**Сервис / тип** payment / `local_commit`

- **Условия** Получена подходящая команда; проверка и SQL в BEGIN IMMEDIATE
- **Читает** accounts · charges · refunds · receipts
- **Пишет** accounts · refunds · receipts
- **Бизнес-эффекты** balance += amount за каждый ещё не возвращённый charge; возможен no-op
- **Атомарная группа и устойчивость** R-refund · SQLite, устойчиво после commit
- **Исходы** accepted · no-op · replay · conflict · rollback
- **Внешнее взаимодействие** —
- **Возможные продолжения** `payment.refund.before_response`
- **Точки отказов** `payment.refund.commit.begin` · `payment.refund.commit.before_commit` · `payment.refund.commit.after_commit` · `payment.refund.commit.rollback` · `payment.refund.effect` · `payment.refund.commit` · `payment.refund.before_response`
- **Источник** [services/payment/repository.py, Payment.apply, 56–76](../../services/payment/repository.py#L56-L76) · [Payment.refund](../../services/payment/repository.py#L98-L123) · [get_receipt/check_replay/record](../../common/receipts.py#L18-L37) · [add_remote_routes.command](../../common/receiver.py#L36-L48)

#### `payment.refund.commit.begin`

**Сервис / тип** payment / `local_begin`

- **Условия** BEGIN IMMEDIATE успешно
- **Читает** R-refund: транзакция
- **Пишет** —
- **Бизнес-эффекты** —
- **Атомарная группа и устойчивость** R-refund · Внутри локальной транзакции до commit
- **Исходы** продолжение · crash (при настройке)
- **Внешнее взаимодействие** —
- **Возможные продолжения** —
- **Точки отказов** `payment.refund.commit.begin`
- **Источник** [common/runtime.py, Trial.transaction, 135–139](../../common/runtime.py#L135-L139)

#### `payment.refund.commit.before_commit`

**Сервис / тип** payment / `checkpoint`

- **Условия** SQL операции завершились
- **Читает** R-refund: транзакция
- **Пишет** —
- **Бизнес-эффекты** —
- **Атомарная группа и устойчивость** R-refund · Внутри локальной транзакции до commit
- **Исходы** продолжение · crash (при настройке)
- **Внешнее взаимодействие** —
- **Возможные продолжения** `payment.refund.commit`
- **Точки отказов** `payment.refund.commit.before_commit`
- **Источник** [common/runtime.py, Trial.transaction, 139–141](../../common/runtime.py#L139-L141)

#### `payment.refund.commit.after_commit`

**Сервис / тип** payment / `checkpoint`

- **Условия** SQLite commit завершился
- **Читает** R-refund: транзакция
- **Пишет** —
- **Бизнес-эффекты** —
- **Атомарная группа и устойчивость** R-refund · SQLite, устойчиво после commit
- **Исходы** продолжение · crash (при настройке)
- **Внешнее взаимодействие** —
- **Возможные продолжения** `payment.refund.commit`
- **Точки отказов** `payment.refund.commit.after_commit`
- **Источник** [common/runtime.py, Trial.transaction, 141–148](../../common/runtime.py#L141-L148)

#### `payment.refund.commit.rollback`

**Сервис / тип** payment / `local_rollback`

- **Условия** исключение в активной группе, процесс жив
- **Читает** R-refund: транзакция
- **Пишет** —
- **Бизнес-эффекты** Отменяет незакоммиченные SQL изменения
- **Атомарная группа и устойчивость** R-refund · Изменений бизнеса нет
- **Исходы** продолжение · crash (при настройке)
- **Внешнее взаимодействие** —
- **Возможные продолжения** —
- **Точки отказов** `payment.refund.commit.rollback`
- **Источник** [common/runtime.py, Trial.transaction, 142–146](../../common/runtime.py#L142-L146)

#### `payment.refund.effect`

**Сервис / тип** payment / `checkpoint`

- **Условия** Вызов доменной функции изменил бизнес-строки
- **Читает** accounts · charges · refunds · receipts
- **Пишет** accounts · refunds
- **Бизнес-эффекты** balance += amount за каждый ещё не возвращённый charge; возможен no-op
- **Атомарная группа и устойчивость** R-refund · Внутри локальной транзакции до commit
- **Исходы** вставка receipt при включённой защите · crash
- **Внешнее взаимодействие** —
- **Возможные продолжения** `payment.refund.commit.before_commit`
- **Точки отказов** `payment.refund.effect`
- **Источник** [services/payment/repository.py, Payment.apply, 56–76](../../services/payment/repository.py#L56-L76)

#### `payment.refund.before_response`

**Сервис / тип** payment / `checkpoint`

- **Условия** apply вернул Outcome, транзакция завершилась
- **Читает** outcome · две потенциальные fault-точки
- **Пишет** response_id
- **Бизнес-эффекты** —
- **Атомарная группа и устойчивость** — · Volatile
- **Исходы** ответ · drop · delay · crash
- **Внешнее взаимодействие** ASGI response
- **Возможные продолжения** `payment.refund.response`
- **Точки отказов** `payment.refund.before_response` · `payment.refund.commit`
- **Источник** [common/receiver.py, send_outcome, 17–24](../../common/receiver.py#L17-L24)

#### `inventory.stock.seed.commit`

**Сервис / тип** inventory / `local_commit`

- **Условия** Закрытая условием experimental lab route, неотрицательный остаток
- **Читает** input · stock.sku
- **Пишет** stock
- **Бизнес-эффекты** Создаёт stock
- **Атомарная группа и устойчивость** I-seed · SQLite, устойчиво после commit
- **Исходы** 201 · конфликт 409
- **Внешнее взаимодействие** —
- **Возможные продолжения** —
- **Точки отказов** `inventory.stock.seed.commit.begin` · `inventory.stock.seed.commit.before_commit` · `inventory.stock.seed.commit.after_commit` · `inventory.stock.seed.commit.rollback`
- **Источник** [services/inventory/repository.py, Inventory.seed, 36–42](../../services/inventory/repository.py#L36-L42)

#### `inventory.stock.seed.commit.begin`

**Сервис / тип** inventory / `local_begin`

- **Условия** BEGIN IMMEDIATE успешно
- **Читает** I-seed: транзакция
- **Пишет** —
- **Бизнес-эффекты** —
- **Атомарная группа и устойчивость** I-seed · Внутри локальной транзакции до commit
- **Исходы** продолжение · crash (при настройке)
- **Внешнее взаимодействие** —
- **Возможные продолжения** —
- **Точки отказов** `inventory.stock.seed.commit.begin`
- **Источник** [common/runtime.py, Trial.transaction, 135–139](../../common/runtime.py#L135-L139)

#### `inventory.stock.seed.commit.before_commit`

**Сервис / тип** inventory / `checkpoint`

- **Условия** SQL операции завершились
- **Читает** I-seed: транзакция
- **Пишет** —
- **Бизнес-эффекты** —
- **Атомарная группа и устойчивость** I-seed · Внутри локальной транзакции до commit
- **Исходы** продолжение · crash (при настройке)
- **Внешнее взаимодействие** —
- **Возможные продолжения** `inventory.stock.seed.commit`
- **Точки отказов** `inventory.stock.seed.commit.before_commit`
- **Источник** [common/runtime.py, Trial.transaction, 139–141](../../common/runtime.py#L139-L141)

#### `inventory.stock.seed.commit.after_commit`

**Сервис / тип** inventory / `checkpoint`

- **Условия** SQLite commit завершился
- **Читает** I-seed: транзакция
- **Пишет** —
- **Бизнес-эффекты** —
- **Атомарная группа и устойчивость** I-seed · SQLite, устойчиво после commit
- **Исходы** продолжение · crash (при настройке)
- **Внешнее взаимодействие** —
- **Возможные продолжения** `inventory.stock.seed.commit`
- **Точки отказов** `inventory.stock.seed.commit.after_commit`
- **Источник** [common/runtime.py, Trial.transaction, 141–148](../../common/runtime.py#L141-L148)

#### `inventory.stock.seed.commit.rollback`

**Сервис / тип** inventory / `local_rollback`

- **Условия** исключение в активной группе, процесс жив
- **Читает** I-seed: транзакция
- **Пишет** —
- **Бизнес-эффекты** Отменяет незакоммиченные SQL изменения
- **Атомарная группа и устойчивость** I-seed · Изменений бизнеса нет
- **Исходы** продолжение · crash (при настройке)
- **Внешнее взаимодействие** —
- **Возможные продолжения** —
- **Точки отказов** `inventory.stock.seed.commit.rollback`
- **Источник** [common/runtime.py, Trial.transaction, 142–146](../../common/runtime.py#L142-L146)

#### `payment.account.seed.commit`

**Сервис / тип** payment / `local_commit`

- **Условия** Закрытая условием experimental lab route, неотрицательный баланс
- **Читает** input · accounts.account_id
- **Пишет** accounts
- **Бизнес-эффекты** Создаёт счёт
- **Атомарная группа и устойчивость** P-seed · SQLite, устойчиво после commit
- **Исходы** 201 · конфликт 409
- **Внешнее взаимодействие** —
- **Возможные продолжения** —
- **Точки отказов** `payment.account.seed.commit.begin` · `payment.account.seed.commit.before_commit` · `payment.account.seed.commit.after_commit` · `payment.account.seed.commit.rollback`
- **Источник** [services/payment/repository.py, Payment.seed, 45–51](../../services/payment/repository.py#L45-L51)

#### `payment.account.seed.commit.begin`

**Сервис / тип** payment / `local_begin`

- **Условия** BEGIN IMMEDIATE успешно
- **Читает** P-seed: транзакция
- **Пишет** —
- **Бизнес-эффекты** —
- **Атомарная группа и устойчивость** P-seed · Внутри локальной транзакции до commit
- **Исходы** продолжение · crash (при настройке)
- **Внешнее взаимодействие** —
- **Возможные продолжения** —
- **Точки отказов** `payment.account.seed.commit.begin`
- **Источник** [common/runtime.py, Trial.transaction, 135–139](../../common/runtime.py#L135-L139)

#### `payment.account.seed.commit.before_commit`

**Сервис / тип** payment / `checkpoint`

- **Условия** SQL операции завершились
- **Читает** P-seed: транзакция
- **Пишет** —
- **Бизнес-эффекты** —
- **Атомарная группа и устойчивость** P-seed · Внутри локальной транзакции до commit
- **Исходы** продолжение · crash (при настройке)
- **Внешнее взаимодействие** —
- **Возможные продолжения** `payment.account.seed.commit`
- **Точки отказов** `payment.account.seed.commit.before_commit`
- **Источник** [common/runtime.py, Trial.transaction, 139–141](../../common/runtime.py#L139-L141)

#### `payment.account.seed.commit.after_commit`

**Сервис / тип** payment / `checkpoint`

- **Условия** SQLite commit завершился
- **Читает** P-seed: транзакция
- **Пишет** —
- **Бизнес-эффекты** —
- **Атомарная группа и устойчивость** P-seed · SQLite, устойчиво после commit
- **Исходы** продолжение · crash (при настройке)
- **Внешнее взаимодействие** —
- **Возможные продолжения** `payment.account.seed.commit`
- **Точки отказов** `payment.account.seed.commit.after_commit`
- **Источник** [common/runtime.py, Trial.transaction, 141–148](../../common/runtime.py#L141-L148)

#### `payment.account.seed.commit.rollback`

**Сервис / тип** payment / `local_rollback`

- **Условия** исключение в активной группе, процесс жив
- **Читает** P-seed: транзакция
- **Пишет** —
- **Бизнес-эффекты** Отменяет незакоммиченные SQL изменения
- **Атомарная группа и устойчивость** P-seed · Изменений бизнеса нет
- **Исходы** продолжение · crash (при настройке)
- **Внешнее взаимодействие** —
- **Возможные продолжения** —
- **Точки отказов** `payment.account.seed.commit.rollback`
- **Источник** [common/runtime.py, Trial.transaction, 142–146](../../common/runtime.py#L142-L146)

#### `outbox.intent.persist`

**Сервис / тип** order / `checkpoint`

- **Условия** Фаза remote, политика Outbox, нет строки с этим PK
- **Читает** order_id · saga_id · step
- **Пишет** outbox READY
- **Бизнес-эффекты** Вставка локального намерения
- **Атомарная группа и устойчивость** O-create / O-intent / O-result / O-confirm-reject · Внутри локальной транзакции до commit
- **Исходы** вставлено · конфликт · crash
- **Внешнее взаимодействие** —
- **Возможные продолжения** `order.create.commit.before_commit` · `outbox.intent.commit.before_commit` · `order.reserve.result.commit.before_commit` · `order.charge.result.commit.before_commit` · `order.refund.result.commit.before_commit` · `order.release.result.commit.before_commit` · `order.confirm.reject.commit.before_commit`
- **Точки отказов** `outbox.intent.persist`
- **Источник** [services/order/outbox.py, persist, 17–26](../../services/order/outbox.py#L17-L26)

#### `outbox.dispatch.before_done`

**Сервис / тип** order / `checkpoint`

- **Условия** Предстоит UPDATE status=DONE
- **Читает** operation_id
- **Пишет** —
- **Бизнес-эффекты** Граница непосредственно перед UPDATE
- **Атомарная группа и устойчивость** O-dispatch (V5) / O-result · Внутри локальной транзакции до commit
- **Исходы** UPDATE одной строки · ошибка · crash
- **Внешнее взаимодействие** —
- **Возможные продолжения** `order.dispatch.commit.before_commit` · `order.reserve.result.commit.before_commit` · `order.charge.result.commit.before_commit` · `order.refund.result.commit.before_commit` · `order.release.result.commit.before_commit`
- **Точки отказов** `outbox.dispatch.before_done`
- **Источник** [services/order/outbox.py, mark, 39–46](../../services/order/outbox.py#L39-L46)

#### `outbox.dispatch.send`

**Сервис / тип** order / `checkpoint`

- **Условия** Политика Outbox, подготовка уже committed
- **Читает** orders.phase · context
- **Пишет** —
- **Бизнес-эффекты** —
- **Атомарная группа и устойчивость** — · Volatile
- **Исходы** переход к отправке · crash
- **Внешнее взаимодействие** —
- **Возможные продолжения** `order.inventory.send` · `order.payment.send`
- **Точки отказов** `outbox.dispatch.send`
- **Источник** [services/order/saga.py, Saga.advance, 40–48](../../services/order/saga.py#L40-L48)

#### `inventory.operation.before_response`

**Сервис / тип** inventory / `checkpoint`

- **Условия** lookup вернул управление
- **Читает** outcome
- **Пишет** response_id
- **Бизнес-эффекты** —
- **Атомарная группа и устойчивость** — · Volatile
- **Исходы** ответ · crash
- **Внешнее взаимодействие** —
- **Возможные продолжения** `inventory.operation.response`
- **Точки отказов** `inventory.operation.before_response`
- **Источник** [common/receiver.py, send_outcome, 17–24](../../common/receiver.py#L17-L24)

#### `payment.operation.before_response`

**Сервис / тип** payment / `checkpoint`

- **Условия** lookup вернул управление
- **Читает** outcome
- **Пишет** response_id
- **Бизнес-эффекты** —
- **Атомарная группа и устойчивость** — · Volatile
- **Исходы** ответ · crash
- **Внешнее взаимодействие** —
- **Возможные продолжения** `payment.operation.response`
- **Точки отказов** `payment.operation.before_response`
- **Источник** [common/receiver.py, send_outcome, 17–24](../../common/receiver.py#L17-L24)

### Сетевой обмен и неопределённые исходы

#### `inventory.reserve.receive`

**Сервис / тип** inventory / `http_receive`

- **Условия** Валидный Command, Step соответствует сервису, logical ID совпадает
- **Читает** request.body/headers
- **Пишет** context
- **Бизнес-эффекты** —
- **Атомарная группа и устойчивость** — · Volatile
- **Исходы** apply · HTTP 404/422 до логирования
- **Внешнее взаимодействие** POST /commands/reserve
- **Возможные продолжения** `inventory.reserve.commit.begin`
- **Точки отказов** `inventory.reserve.receive`
- **Источник** [common/receiver.py, add_remote_routes.command, 36–46](../../common/receiver.py#L36-L46)

#### `inventory.reserve.response`

**Сервис / тип** inventory / `http_send`

- **Условия** Ответ не подавлен, ожидание delay завершено
- **Читает** outcome · context
- **Пишет** HTTP response
- **Бизнес-эффекты** —
- **Атомарная группа и устойчивость** — · Volatile
- **Исходы** попытка ответа · crash · клиент уже ушёл
- **Внешнее взаимодействие** HTTP JSON + correlation headers
- **Возможные продолжения** `order.inventory.response`
- **Точки отказов** `inventory.reserve.response`
- **Источник** [common/receiver.py, send_outcome, 25–30](../../common/receiver.py#L25-L30)

#### `inventory.release.receive`

**Сервис / тип** inventory / `http_receive`

- **Условия** Валидный Command, Step соответствует сервису, logical ID совпадает
- **Читает** request.body/headers
- **Пишет** context
- **Бизнес-эффекты** —
- **Атомарная группа и устойчивость** — · Volatile
- **Исходы** apply · HTTP 404/422 до логирования
- **Внешнее взаимодействие** POST /commands/release
- **Возможные продолжения** `inventory.release.commit.begin`
- **Точки отказов** `inventory.release.receive`
- **Источник** [common/receiver.py, add_remote_routes.command, 36–46](../../common/receiver.py#L36-L46)

#### `inventory.release.response`

**Сервис / тип** inventory / `http_send`

- **Условия** Ответ не подавлен, ожидание delay завершено
- **Читает** outcome · context
- **Пишет** HTTP response
- **Бизнес-эффекты** —
- **Атомарная группа и устойчивость** — · Volatile
- **Исходы** попытка ответа · crash · клиент уже ушёл
- **Внешнее взаимодействие** HTTP JSON + correlation headers
- **Возможные продолжения** `order.inventory.response`
- **Точки отказов** `inventory.release.response`
- **Источник** [common/receiver.py, send_outcome, 25–30](../../common/receiver.py#L25-L30)

#### `payment.charge.receive`

**Сервис / тип** payment / `http_receive`

- **Условия** Валидный Command, Step соответствует сервису, logical ID совпадает
- **Читает** request.body/headers
- **Пишет** context
- **Бизнес-эффекты** —
- **Атомарная группа и устойчивость** — · Volatile
- **Исходы** apply · HTTP 404/422 до логирования
- **Внешнее взаимодействие** POST /commands/charge
- **Возможные продолжения** `payment.charge.commit.begin`
- **Точки отказов** `payment.charge.receive`
- **Источник** [common/receiver.py, add_remote_routes.command, 36–46](../../common/receiver.py#L36-L46)

#### `payment.charge.response`

**Сервис / тип** payment / `http_send`

- **Условия** Ответ не подавлен, ожидание delay завершено
- **Читает** outcome · context
- **Пишет** HTTP response
- **Бизнес-эффекты** —
- **Атомарная группа и устойчивость** — · Volatile
- **Исходы** попытка ответа · crash · клиент уже ушёл
- **Внешнее взаимодействие** HTTP JSON + correlation headers
- **Возможные продолжения** `order.payment.response`
- **Точки отказов** `payment.charge.response`
- **Источник** [common/receiver.py, send_outcome, 25–30](../../common/receiver.py#L25-L30)

#### `payment.refund.receive`

**Сервис / тип** payment / `http_receive`

- **Условия** Валидный Command, Step соответствует сервису, logical ID совпадает
- **Читает** request.body/headers
- **Пишет** context
- **Бизнес-эффекты** —
- **Атомарная группа и устойчивость** — · Volatile
- **Исходы** apply · HTTP 404/422 до логирования
- **Внешнее взаимодействие** POST /commands/refund
- **Возможные продолжения** `payment.refund.commit.begin`
- **Точки отказов** `payment.refund.receive`
- **Источник** [common/receiver.py, add_remote_routes.command, 36–46](../../common/receiver.py#L36-L46)

#### `payment.refund.response`

**Сервис / тип** payment / `http_send`

- **Условия** Ответ не подавлен, ожидание delay завершено
- **Читает** outcome · context
- **Пишет** HTTP response
- **Бизнес-эффекты** —
- **Атомарная группа и устойчивость** — · Volatile
- **Исходы** попытка ответа · crash · клиент уже ушёл
- **Внешнее взаимодействие** HTTP JSON + correlation headers
- **Возможные продолжения** `order.payment.response`
- **Точки отказов** `payment.refund.response`
- **Источник** [common/receiver.py, send_outcome, 25–30](../../common/receiver.py#L25-L30)

#### `order.create.receive`

**Сервис / тип** order / `http_receive`

- **Условия** валидный OrderRequest, разрешён reject_confirmation
- **Читает** request.body/headers
- **Пишет** context
- **Бизнес-эффекты** генерация новых order_id и saga_id
- **Атомарная группа и устойчивость** — · Volatile
- **Исходы** Create · 422 до действия · crash
- **Внешнее взаимодействие** POST /orders
- **Возможные продолжения** `order.create.commit.begin`
- **Точки отказов** `order.create.receive`
- **Источник** [services/order/api.py, create_app.create, 47–56](../../services/order/api.py#L47-L56)

#### `order.create.response`

**Сервис / тип** order / `http_send`

- **Условия** репозиторий вернул управление, Get прочитал созданный заказ
- **Читает** orders · X-Request-ID
- **Пишет** response_id
- **Бизнес-эффекты** в V1 ранее запланирован direct
- **Атомарная группа и устойчивость** — · Volatile
- **Исходы** 202 · crash до фактической отправки
- **Внешнее взаимодействие** HTTP ответ
- **Возможные продолжения** `order.dispatch.commit` · `outbox.pending.read` · `order.recovery.read`
- **Точки отказов** `order.create.response`
- **Источник** [services/order/api.py, create_app.create, 56–65](../../services/order/api.py#L56-L65)

#### `inventory.operation.receive`

**Сервис / тип** inventory / `http_receive`

- **Условия** GET lookup, route parsed
- **Читает** identifier · headers
- **Пишет** context
- **Бизнес-эффекты** —
- **Атомарная группа и устойчивость** — · Volatile
- **Исходы** чтение · crash
- **Внешнее взаимодействие** GET /operations/{identifier}
- **Возможные продолжения** `inventory.operation.read`
- **Точки отказов** `inventory.operation.receive`
- **Источник** [common/receiver.py, add_remote_routes.operation, 50–62](../../common/receiver.py#L50-L62)

#### `inventory.operation.response`

**Сервис / тип** inventory / `http_send`

- **Условия** lookup завершился
- **Читает** outcome · context
- **Пишет** HTTP response
- **Бизнес-эффекты** —
- **Атомарная группа и устойчивость** — · Volatile
- **Исходы** JSON Outcome · JSON null · crash
- **Внешнее взаимодействие** GET response
- **Возможные продолжения** `order.reconcile.response`
- **Точки отказов** `inventory.operation.response`
- **Источник** [common/receiver.py, send_outcome, 25–30](../../common/receiver.py#L25-L30)

#### `payment.operation.receive`

**Сервис / тип** payment / `http_receive`

- **Условия** GET lookup, route parsed
- **Читает** identifier · headers
- **Пишет** context
- **Бизнес-эффекты** —
- **Атомарная группа и устойчивость** — · Volatile
- **Исходы** чтение · crash
- **Внешнее взаимодействие** GET /operations/{identifier}
- **Возможные продолжения** `payment.operation.read`
- **Точки отказов** `payment.operation.receive`
- **Источник** [common/receiver.py, add_remote_routes.operation, 50–62](../../common/receiver.py#L50-L62)

#### `payment.operation.response`

**Сервис / тип** payment / `http_send`

- **Условия** lookup завершился
- **Читает** outcome · context
- **Пишет** HTTP response
- **Бизнес-эффекты** —
- **Атомарная группа и устойчивость** — · Volatile
- **Исходы** JSON Outcome · JSON null · crash
- **Внешнее взаимодействие** GET response
- **Возможные продолжения** `order.reconcile.response`
- **Точки отказов** `payment.operation.response`
- **Источник** [common/receiver.py, send_outcome, 25–30](../../common/receiver.py#L25-L30)

#### `order.inventory.send`

**Сервис / тип** order / `http_send`

- **Условия** Подготовлен dispatch
- **Читает** orders payload · context
- **Пишет** request в сети при фактической отправке
- **Бизнес-эффекты** —
- **Атомарная группа и устойчивость** — · Volatile
- **Исходы** отправка · drop перед HTTP (команда) · duplicate (команда) · crash
- **Внешнее взаимодействие** HTTP POST
- **Возможные продолжения** `inventory.reserve.receive` · `inventory.release.receive` · `order.inventory.timeout` · `order.inventory.unavailable`
- **Точки отказов** `order.inventory.send`
- **Источник** [common/transport.py, Transport.send_command/exchange, 38–73](../../common/transport.py#L38-L73)

#### `order.inventory.response`

**Сервис / тип** order / `http_receive`

- **Условия** HTTPX вернул объект response
- **Читает** HTTP status, headers и body
- **Пишет** response_id и затем volatile Outcome
- **Бизнес-эффекты** —
- **Атомарная группа и устойчивость** — · Volatile
- **Исходы** валидный Outcome · GET null · invalid_response · crash до валидации
- **Внешнее взаимодействие** HTTP response
- **Возможные продолжения** `order.reserve.result.commit` · `order.charge.result.commit` · `order.refund.result.commit` · `order.release.result.commit` · `order.inventory.invalid_response` · `order.inventory.duplicate`
- **Точки отказов** `order.inventory.response`
- **Источник** [common/transport.py, Transport.exchange, 74–87](../../common/transport.py#L74-L87)

#### `order.inventory.timeout`

**Сервис / тип** order / `transport_unknown`

- **Условия** HTTPX TimeoutException или injected_request_loss
- **Читает** error · context
- **Пишет** Exchange.failure
- **Бизнес-эффекты** Outcome неизвестен
- **Атомарная группа и устойчивость** — · Volatile
- **Исходы** ожидание следующего цикла · crash · V6 synthetic failure
- **Внешнее взаимодействие** —
- **Возможные продолжения** `order.retry` · `order.recovery.resume` · `order.timeout.assume_failure`
- **Точки отказов** `order.inventory.timeout`
- **Источник** [common/transport.py, Transport.send_command/exchange/failed, 45–92](../../common/transport.py#L45-L92)

#### `order.inventory.unavailable`

**Сервис / тип** order / `transport_unknown`

- **Условия** HTTPX RequestError вне timeout
- **Читает** error · context
- **Пишет** Exchange.failure
- **Бизнес-эффекты** Outcome неизвестен
- **Атомарная группа и устойчивость** — · Volatile
- **Исходы** ожидание следующего цикла · crash
- **Внешнее взаимодействие** —
- **Возможные продолжения** `order.retry` · `order.recovery.resume`
- **Точки отказов** `order.inventory.unavailable`
- **Источник** [common/transport.py, Transport.send_command/exchange/failed, 45–92](../../common/transport.py#L45-L92)

#### `order.inventory.invalid_response`

**Сервис / тип** order / `transport_unknown`

- **Условия** HTTP status error, body либо correlation invalid
- **Читает** error · context
- **Пишет** Exchange.failure
- **Бизнес-эффекты** Outcome неизвестен
- **Атомарная группа и устойчивость** — · Volatile
- **Исходы** ожидание следующего цикла · crash
- **Внешнее взаимодействие** —
- **Возможные продолжения** `order.retry` · `order.recovery.resume`
- **Точки отказов** `order.inventory.invalid_response`
- **Источник** [common/transport.py, Transport.send_command/exchange/failed, 45–92](../../common/transport.py#L45-L92)

#### `order.payment.send`

**Сервис / тип** order / `http_send`

- **Условия** Подготовлен dispatch
- **Читает** orders payload · context
- **Пишет** request в сети при фактической отправке
- **Бизнес-эффекты** —
- **Атомарная группа и устойчивость** — · Volatile
- **Исходы** отправка · drop перед HTTP (команда) · duplicate (команда) · crash
- **Внешнее взаимодействие** HTTP POST
- **Возможные продолжения** `payment.charge.receive` · `payment.refund.receive` · `order.payment.timeout` · `order.payment.unavailable`
- **Точки отказов** `order.payment.send`
- **Источник** [common/transport.py, Transport.send_command/exchange, 38–73](../../common/transport.py#L38-L73)

#### `order.payment.response`

**Сервис / тип** order / `http_receive`

- **Условия** HTTPX вернул объект response
- **Читает** HTTP status, headers и body
- **Пишет** response_id и затем volatile Outcome
- **Бизнес-эффекты** —
- **Атомарная группа и устойчивость** — · Volatile
- **Исходы** валидный Outcome · GET null · invalid_response · crash до валидации
- **Внешнее взаимодействие** HTTP response
- **Возможные продолжения** `order.reserve.result.commit` · `order.charge.result.commit` · `order.refund.result.commit` · `order.release.result.commit` · `order.payment.invalid_response` · `order.payment.duplicate`
- **Точки отказов** `order.payment.response`
- **Источник** [common/transport.py, Transport.exchange, 74–87](../../common/transport.py#L74-L87)

#### `order.payment.timeout`

**Сервис / тип** order / `transport_unknown`

- **Условия** HTTPX TimeoutException или injected_request_loss
- **Читает** error · context
- **Пишет** Exchange.failure
- **Бизнес-эффекты** Outcome неизвестен
- **Атомарная группа и устойчивость** — · Volatile
- **Исходы** ожидание следующего цикла · crash · V6 synthetic failure
- **Внешнее взаимодействие** —
- **Возможные продолжения** `order.retry` · `order.recovery.resume` · `order.timeout.assume_failure`
- **Точки отказов** `order.payment.timeout`
- **Источник** [common/transport.py, Transport.send_command/exchange/failed, 45–92](../../common/transport.py#L45-L92)

#### `order.payment.unavailable`

**Сервис / тип** order / `transport_unknown`

- **Условия** HTTPX RequestError вне timeout
- **Читает** error · context
- **Пишет** Exchange.failure
- **Бизнес-эффекты** Outcome неизвестен
- **Атомарная группа и устойчивость** — · Volatile
- **Исходы** ожидание следующего цикла · crash
- **Внешнее взаимодействие** —
- **Возможные продолжения** `order.retry` · `order.recovery.resume`
- **Точки отказов** `order.payment.unavailable`
- **Источник** [common/transport.py, Transport.send_command/exchange/failed, 45–92](../../common/transport.py#L45-L92)

#### `order.payment.invalid_response`

**Сервис / тип** order / `transport_unknown`

- **Условия** HTTP status error, body либо correlation invalid
- **Читает** error · context
- **Пишет** Exchange.failure
- **Бизнес-эффекты** Outcome неизвестен
- **Атомарная группа и устойчивость** — · Volatile
- **Исходы** ожидание следующего цикла · crash
- **Внешнее взаимодействие** —
- **Возможные продолжения** `order.retry` · `order.recovery.resume`
- **Точки отказов** `order.payment.invalid_response`
- **Источник** [common/transport.py, Transport.send_command/exchange/failed, 45–92](../../common/transport.py#L45-L92)

#### `order.reconcile.send`

**Сервис / тип** order / `http_send`

- **Условия** V9 lookup
- **Читает** context
- **Пишет** request в сети при фактической отправке
- **Бизнес-эффекты** —
- **Атомарная группа и устойчивость** — · Volatile
- **Исходы** отправка · drop перед HTTP (команда) · duplicate (команда) · crash
- **Внешнее взаимодействие** HTTP GET
- **Возможные продолжения** `inventory.operation.receive` · `payment.operation.receive` · `order.reconcile.timeout` · `order.reconcile.unavailable`
- **Точки отказов** `order.reconcile.send`
- **Источник** [common/transport.py, Transport.lookup/exchange, 52–73](../../common/transport.py#L52-L73)

#### `order.reconcile.response`

**Сервис / тип** order / `http_receive`

- **Условия** HTTPX вернул объект response
- **Читает** HTTP status, headers и body
- **Пишет** response_id и затем volatile Outcome
- **Бизнес-эффекты** —
- **Атомарная группа и устойчивость** — · Volatile
- **Исходы** валидный Outcome · GET null · invalid_response · crash до валидации
- **Внешнее взаимодействие** HTTP response
- **Возможные продолжения** `order.reserve.result.commit` · `order.charge.result.commit` · `order.refund.result.commit` · `order.release.result.commit` · `order.reconcile.invalid_response` · `order.dispatch.commit`
- **Точки отказов** `order.reconcile.response`
- **Источник** [common/transport.py, Transport.exchange, 74–87](../../common/transport.py#L74-L87)

#### `order.reconcile.timeout`

**Сервис / тип** order / `transport_unknown`

- **Условия** HTTPX TimeoutException
- **Читает** error · context
- **Пишет** Exchange.failure
- **Бизнес-эффекты** Outcome неизвестен
- **Атомарная группа и устойчивость** — · Volatile
- **Исходы** ожидание следующего цикла · crash
- **Внешнее взаимодействие** —
- **Возможные продолжения** `order.retry` · `order.recovery.resume`
- **Точки отказов** `order.reconcile.timeout`
- **Источник** [common/transport.py, Transport.send_command/exchange/failed, 45–92](../../common/transport.py#L45-L92)

#### `order.reconcile.unavailable`

**Сервис / тип** order / `transport_unknown`

- **Условия** HTTPX RequestError вне timeout
- **Читает** error · context
- **Пишет** Exchange.failure
- **Бизнес-эффекты** Outcome неизвестен
- **Атомарная группа и устойчивость** — · Volatile
- **Исходы** ожидание следующего цикла · crash
- **Внешнее взаимодействие** —
- **Возможные продолжения** `order.retry` · `order.recovery.resume`
- **Точки отказов** `order.reconcile.unavailable`
- **Источник** [common/transport.py, Transport.send_command/exchange/failed, 45–92](../../common/transport.py#L45-L92)

#### `order.reconcile.invalid_response`

**Сервис / тип** order / `transport_unknown`

- **Условия** HTTP status error, body либо correlation invalid
- **Читает** error · context
- **Пишет** Exchange.failure
- **Бизнес-эффекты** Outcome неизвестен
- **Атомарная группа и устойчивость** — · Volatile
- **Исходы** ожидание следующего цикла · crash
- **Внешнее взаимодействие** —
- **Возможные продолжения** `order.retry` · `order.recovery.resume`
- **Точки отказов** `order.reconcile.invalid_response`
- **Источник** [common/transport.py, Transport.send_command/exchange/failed, 45–92](../../common/transport.py#L45-L92)

### Оркестрация, чтение и запуск

#### `outbox.pending.read`

**Сервис / тип** order / `local_read`

- **Условия** Outbox worker
- **Читает** orders · outbox
- **Пишет** —
- **Бизнес-эффекты** —
- **Атомарная группа и устойчивость** — · Изменений бизнеса нет
- **Исходы** строки · пусто · ошибка
- **Внешнее взаимодействие** —
- **Возможные продолжения** `order.recovery.resume`
- **Точки отказов** `outbox.pending.read`
- **Источник** [services/order/outbox.py, pending, 29–36](../../services/order/outbox.py#L29-L36)

#### `order.recovery.read`

**Сервис / тип** order / `local_read`

- **Условия** V9 worker
- **Читает** orders.phase
- **Пишет** —
- **Бизнес-эффекты** —
- **Атомарная группа и устойчивость** — · Изменений бизнеса нет
- **Исходы** строки · пусто · ошибка
- **Внешнее взаимодействие** —
- **Возможные продолжения** `order.recovery.resume`
- **Точки отказов** `order.recovery.read`
- **Источник** [services/order/repository.py, Orders.unfinished, 58–62](../../services/order/repository.py#L58-L62)

#### `order.order.read`

**Сервис / тип** order / `local_read`

- **Условия** GET заказа / после create / direct
- **Читает** orders
- **Пишет** —
- **Бизнес-эффекты** —
- **Атомарная группа и устойчивость** — · Изменений бизнеса нет
- **Исходы** строки · пусто · ошибка
- **Внешнее взаимодействие** —
- **Возможные продолжения** `order.create.response` · `order.dispatch.commit`
- **Точки отказов** `order.order.read`
- **Источник** [services/order/repository.py, Orders.get, 53–56](../../services/order/repository.py#L53-L56)

#### `order.state.read`

**Сервис / тип** order / `local_read`

- **Условия** GET /state
- **Читает** orders · outbox (по политике)
- **Пишет** —
- **Бизнес-эффекты** —
- **Атомарная группа и устойчивость** локальный snapshot · Изменений бизнеса нет
- **Исходы** строки · пусто · ошибка
- **Внешнее взаимодействие** —
- **Возможные продолжения** —
- **Точки отказов** `order.state.read`
- **Источник** [services/order/repository.py, Orders.snapshot, 97–106](../../services/order/repository.py#L97-L106)

#### `inventory.state.read`

**Сервис / тип** inventory / `local_read`

- **Условия** GET /state
- **Читает** stock · reservations
- **Пишет** —
- **Бизнес-эффекты** —
- **Атомарная группа и устойчивость** локальный snapshot · Изменений бизнеса нет
- **Исходы** строки · пусто · ошибка
- **Внешнее взаимодействие** —
- **Возможные продолжения** —
- **Точки отказов** `inventory.state.read`
- **Источник** [services/inventory/repository.py, Inventory.snapshot, 110–117](../../services/inventory/repository.py#L110-L117)

#### `inventory.reservations.read`

**Сервис / тип** inventory / `local_read`

- **Условия** GET /reservations/{order_id}
- **Читает** reservations
- **Пишет** —
- **Бизнес-эффекты** —
- **Атомарная группа и устойчивость** — · Изменений бизнеса нет
- **Исходы** строки · пусто · ошибка
- **Внешнее взаимодействие** —
- **Возможные продолжения** —
- **Точки отказов** `inventory.reservations.read`
- **Источник** [services/inventory/repository.py, Inventory.reservations, 104–108](../../services/inventory/repository.py#L104-L108)

#### `payment.state.read`

**Сервис / тип** payment / `local_read`

- **Условия** GET /state либо /payments/{order_id}
- **Читает** charges · refunds · accounts (для /state)
- **Пишет** —
- **Бизнес-эффекты** —
- **Атомарная группа и устойчивость** локальный snapshot · Изменений бизнеса нет
- **Исходы** строки · пусто · ошибка
- **Внешнее взаимодействие** —
- **Возможные продолжения** —
- **Точки отказов** `payment.state.read`
- **Источник** [services/payment/repository.py, Payment.snapshot, 125–143](../../services/payment/repository.py#L125-L143)

#### `order.recovery.resume`

**Сервис / тип** order / `orchestration`

- **Условия** Строка выбрана фоновым сканированием
- **Читает** orders.phase
- **Пишет** context
- **Бизнес-эффекты** Кандидат к восстановлению
- **Атомарная группа и устойчивость** — · Volatile
- **Исходы** advance · crash
- **Внешнее взаимодействие** —
- **Возможные продолжения** `order.dispatch.commit` · `order.reconcile.send` · `order.confirm.commit` · `order.confirm.reject.commit` · `order.cancel.commit`
- **Точки отказов** `order.recovery.resume`
- **Источник** [services/order/recovery.py, recover, 16–28](../../services/order/recovery.py#L16-L28)

#### `order.compensation.start`

**Сервис / тип** order / `orchestration`

- **Условия** Фаза refund или release
- **Читает** orders.phase
- **Пишет** context
- **Бизнес-эффекты** —
- **Атомарная группа и устойчивость** — · Volatile
- **Исходы** продолжение · crash
- **Внешнее взаимодействие** —
- **Возможные продолжения** `order.reconcile.send` · `order.dispatch.commit`
- **Точки отказов** `order.compensation.start`
- **Источник** [services/order/saga.py, Saga.advance, 27–38](../../services/order/saga.py#L27-L38)

#### `order.retry`

**Сервис / тип** order / `orchestration`

- **Условия** dispatches>0, стадия дошла до POST
- **Читает** orders.dispatches
- **Пишет** attempt_id/request_id
- **Бизнес-эффекты** Новая попытка того же operation_id
- **Атомарная группа и устойчивость** — · Volatile
- **Исходы** dispatch · crash
- **Внешнее взаимодействие** —
- **Возможные продолжения** `order.dispatch.commit.begin`
- **Точки отказов** `order.retry`
- **Источник** [services/order/saga.py, Saga.advance, 40–48](../../services/order/saga.py#L40-L48)

#### `order.timeout.assume_failure`

**Сервис / тип** order / `orchestration`

- **Условия** V6, timeout reserve или charge
- **Читает** Exchange.failure · phase
- **Пишет** synthetic Outcome
- **Бизнес-эффекты** Ложная интерпретация неопределённости
- **Атомарная группа и устойчивость** — · Volatile
- **Исходы** settle rejected · crash
- **Внешнее взаимодействие** —
- **Возможные продолжения** `order.reserve.result.commit` · `order.charge.result.commit`
- **Точки отказов** `order.timeout.assume_failure`
- **Источник** [services/order/saga.py, Saga.advance, 48–60](../../services/order/saga.py#L48-L60)

#### `inventory.process.start`

**Сервис / тип** inventory / `lifecycle`

- **Условия** Инициализация local repository
- **Читает** bench_config · $process_start
- **Пишет** fault-control.counters при experimental · process_id ранее в __init__
- **Бизнес-эффекты** —
- **Атомарная группа и устойчивость** — · Счётчик устойчив, процесс volatile
- **Исходы** начало · рестарт · crash
- **Внешнее взаимодействие** —
- **Возможные продолжения** `inventory.operation.receive`
- **Точки отказов** `inventory.process.start`
- **Источник** [common/runtime.py, Trial.start, 106–110](../../common/runtime.py#L106-L110)

#### `payment.process.start`

**Сервис / тип** payment / `lifecycle`

- **Условия** Инициализация local repository
- **Читает** bench_config · $process_start
- **Пишет** fault-control.counters при experimental · process_id ранее в __init__
- **Бизнес-эффекты** —
- **Атомарная группа и устойчивость** — · Счётчик устойчив, процесс volatile
- **Исходы** начало · рестарт · crash
- **Внешнее взаимодействие** —
- **Возможные продолжения** `payment.operation.receive`
- **Точки отказов** `payment.process.start`
- **Источник** [common/runtime.py, Trial.start, 106–110](../../common/runtime.py#L106-L110)

#### `order.process.start`

**Сервис / тип** order / `lifecycle`

- **Условия** Инициализация local repository
- **Читает** bench_config · $process_start
- **Пишет** fault-control.counters при experimental · process_id ранее в __init__
- **Бизнес-эффекты** —
- **Атомарная группа и устойчивость** — · Счётчик устойчив, процесс volatile
- **Исходы** начало · рестарт · crash
- **Внешнее взаимодействие** —
- **Возможные продолжения** `outbox.pending.read` · `order.recovery.read` · `order.create.receive`
- **Точки отказов** `order.process.start`
- **Источник** [common/runtime.py, Trial.start, 106–110](../../common/runtime.py#L106-L110)

#### `inventory.operation.read`

**Сервис / тип** inventory / `local_read`

- **Условия** lookup received
- **Читает** receipts
- **Пишет** outcome
- **Бизнес-эффекты** —
- **Атомарная группа и устойчивость** — · Изменений бизнеса нет
- **Исходы** Outcome · None · crash
- **Внешнее взаимодействие** —
- **Возможные продолжения** `inventory.operation.before_response`
- **Точки отказов** `inventory.operation.read`
- **Источник** [common/receipts.py, read_receipt, 40–44](../../common/receipts.py#L40-L44)

#### `payment.operation.read`

**Сервис / тип** payment / `local_read`

- **Условия** lookup received
- **Читает** receipts
- **Пишет** outcome
- **Бизнес-эффекты** —
- **Атомарная группа и устойчивость** — · Изменений бизнеса нет
- **Исходы** Outcome · None · crash
- **Внешнее взаимодействие** —
- **Возможные продолжения** `payment.operation.before_response`
- **Точки отказов** `payment.operation.read`
- **Источник** [common/receipts.py, read_receipt, 40–44](../../common/receipts.py#L40-L44)

#### `order.inventory.duplicate`

**Сервис / тип** order / `orchestration`

- **Условия** В предыдущем send выбран duplicate
- **Читает** результат первой попытки · context
- **Пишет** новые attempt_id/request_id
- **Бизнес-эффекты** Вторая последовательная доставка, первый известный Outcome приоритетен
- **Атомарная группа и устойчивость** — · Volatile
- **Исходы** ещё один send
- **Внешнее взаимодействие** HTTP следующей попытки
- **Возможные продолжения** `order.inventory.send`
- **Точки отказов** —
- **Источник** [common/transport.py, Transport.command, 26–36](../../common/transport.py#L26-L36)

#### `order.payment.duplicate`

**Сервис / тип** order / `orchestration`

- **Условия** В предыдущем send выбран duplicate
- **Читает** результат первой попытки · context
- **Пишет** новые attempt_id/request_id
- **Бизнес-эффекты** Вторая последовательная доставка, первый известный Outcome приоритетен
- **Атомарная группа и устойчивость** — · Volatile
- **Исходы** ещё один send
- **Внешнее взаимодействие** HTTP следующей попытки
- **Возможные продолжения** `order.payment.send`
- **Точки отказов** —
- **Источник** [common/transport.py, Transport.command, 26–36](../../common/transport.py#L26-L36)

