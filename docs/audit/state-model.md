# Модель состояния и персистентности

[Шесть EFSM и таблицы переходов](diagrams/state-machines.md) · [ER-диаграммы](diagrams/persistence.md)

## Долговременное состояние

| БД / категория | Сущность и ключи | Записи и значение для свойств |
|---|---|---|
| Order · бизнес | `orders`: PK order_id, UNIQUE saga_id; sku, quantity, account_id, amount, reject_confirmation; status, phase, dispatches, nullable reason. | INSERT Create; UPDATE transition/dispatch. Сопоставление заказа с эффектами и терминальные guards INV-01/02/05. Межсервисного FK нет. [Orders, SCHEMA/transition](../../services/order/repository.py#L5-L19), [transition](../../services/order/repository.py#L80-L95) |
| Order · Saga | Те же строки `orders`: phase, dispatches, reason. | SELECT unfinished в V9; результат переводит phase, сбрасывает dispatches. Состояние progress и основа recovery. [Orders.unfinished/prepare_dispatch](../../services/order/repository.py#L58-L78) |
| Order · доставка | `outbox`: PK operation_id, FK order_id → orders; step/status. Индекс (order_id, step) не уникален. | INSERT для удалённой фазы, UPDATE метки, SELECT READY текущей фазы. Нет тела команды, lease, timestamps и отдельного acknowledgment. Полезная нагрузка вычисляется из заказа. Таблица создаётся только для Outbox-вариантов в чистом каталоге. [outbox, SCHEMA/persist/pending/mark](../../services/order/outbox.py#L6-L46), [Orders.initialize](../../services/order/repository.py#L27-L29), [Transport.send_command](../../common/transport.py#L38-L50) |
| Inventory · бизнес | `stock`: PK sku. `reservations`: PK effect_id, FK sku, неуникальные индексы order_id и operation_id, status и nullable release_operation_id. | Seed INSERT, Reserve уменьшает остаток и добавляет ACTIVE, Release увеличивает остаток и меняет строку на RELEASED. INV-02/04/05. [Inventory, SCHEMA](../../services/inventory/repository.py#L9-L26), [reserve/release](../../services/inventory/repository.py#L66-L102) |
| Payment · бизнес | `accounts`: PK account_id. `charges`: PK effect_id, FK account_id, неуникальные индексы order_id и operation_id. `refunds`: PK effect_id, FK charge_effect_id и account_id, неуникальные индексы order_id и charge_effect_id. | Seed INSERT, Charge снижает баланс и добавляет строку, Refund повышает баланс и добавляет связанные строки; записи charge сохраняются после Refund. INV-01/03/05/06. `NOT EXISTS` в refund с блокировкой записи обеспечивает выбор ещё не возвращённых строк на штатном пути. [Payment, SCHEMA](../../services/payment/repository.py#L9-L35), [charge/refund](../../services/payment/repository.py#L78-L123) |
| Inventory, Payment · идемпотентность | `receipts` в каждой из двух БД: PK operation_id, payload/outcome TEXT NOT NULL, прямых FK нет. | INSERT в той же транзакции с эффектами или отрицательным решением, чтение при повторе или lookup. Payload включает бизнес-данные и идентификаторы Saga/заказа, исключает attempt_id. Charge V3 обходит таблицу. [receipts](../../common/receipts.py#L9-L44), [Payment.apply](../../services/payment/repository.py#L56-L76) |
| Каждая бизнес-БД · вспомогательное | `bench_config`: PK id; записывается строка 1 с JSON плана, политики и experimental. | Локальная сверка конфигурации при restart, не участвует в INV. [Trial.initialize](../../common/runtime.py#L88-L104) |
| Отдельная control DB на процесс в нормальной топологии · вспомогательное | `counters`: PK action, count NOT NULL. | UPSERT для настроенных точек и `$process_start`; persists независимо от бизнес-транзакции, определяет однократное срабатывание по occurrence. [FaultInjector и Trial.start](../../common/runtime.py#L27-L65), [Trial.start](../../common/runtime.py#L106-L110) |

SQL CHECK на баланс, доступный остаток и enum-строки в этих схемах отсутствует. Для штатных CLI и HTTP путей значения защищены валидацией и guard внутри локального SQLite writer. [contracts.py](../../common/contracts.py#L7-L27), [Inventory.reserve](../../services/inventory/repository.py#L66-L82), [Payment.charge](../../services/payment/repository.py#L78-L96)

## Минимальное состояние для будущей модели

| Переменные | Зачем нужны и допустимая абстракция |
|---|---|
| `orders[order_id]` с saga_id, status, phase и полями команды | Связывают фактические эффекты и ветви Saga. При доверенном создании one-to-one order/saga допускает один абстрактный ключ; для повтора клиентского Create нужен отдельный logical request. Поля resource, quantity, amount и reject_confirmation нужны для проверок guards и корректности эффекта. |
| `dispatches[order]` и reason | Для управляющего поведения достаточно булева `attemptedCurrentPhase` и сброса при переходе. Точное число сохраняют для трасс и точек по номеру. reason можно убрать при проверке INV-01–06, если отделены выбор ветви и Outcome. |
| `stock[sku]`, `accounts[account]` | Guard недостатка и остатки. Для основных INV необходим запас; баланс требуется уже для воспроизведения p04 и конкурентных списаний. Числа могут быть конечными при сохранении достижимости порогов и двух списаний. |
| `reservationEffects`, `chargeEffects`, `refundLinks` | Хранят identity и кратность. `refundLinks` связывает возврат с конкретным charge. Множество только operation ID склеит дубли V3. При контролируемом полном refund связь можно моделировать количеством погашенных экземпляров, если properties допускают такую абстракцию. |
| `receipts[service, op]` | Отдельный устойчивый Outcome, часто содержит отказ или no-op. Для идентичного payload можно убрать строковое сравнение, сохранив ключ и решение. При анализе коллизии или конфликта сохраняется эквивалентность payload. |
| `outbox[op]` | Устойчивые отсутствует/READY/CLAIMED/DONE и связь op↔phase. Исторический DONE можно убрать только при сохранении различия «DONE у текущей незавершённой фазы», существенного для V5. |
| `remoteFacts` и `callerObservation` | Первое выводится из эффектов и receipt в получателе. Второе локально: no observation, pending, unknown, volatile accepted/rejected, synthetic rejected. После crash исчезает volatile Outcome, остаётся локально сохранённая фаза. Одно поле для двух осей потеряет сценарии 06, 11, 13, 19. |
| `inFlight`, attempt/request/response correlation | Абстрактный канал и индивидуальность попытки нужны для потери, дубля и позднего ответа. UUID и фактические строки заголовков заменимы токенами эквивалентности. Подмена статуса требует учёта отличия валидированного ответа от факта HTTP receive. |
| `alive[service]`, worker control, локальная открытая транзакция | Crash отменяет незакоммиченный буфер и стирает volatile task/client; restart восстанавливает читаемое состояние. Буфер можно свернуть в один commit, если моделируются только эффекты снаружи, сохраняя различие pre/post boundary и фактический отказ между SQL-группами. |
| `variant`, план и budget/counters | Политика параметризует переходы. Для детерминированного воспроизведения важны occurrence и независимая устойчивость счетчика. Для исследования класса сценариев заменить на ограниченный недетерминированный budget. |
| `bench_config`, локальные rowid, время и stdout | Конфигурацию закрепить параметром эксперимента. rowid абстрагируется, если отдельно задан планировщик и связь effect/refund. Реальное время можно заменить порядком deadline/delivery при аналогичных guard; для latency анализа сохранять таймеры. Журналы — результаты наблюдения, а не источник бизнес-переходов. |

### Неопределённость удалённого результата

| Наблюдение Order | Совместимые факты у получателя |
|---|---|
| После подготовки или HTTP send | Команда не дошла, выполняется, закоммичена с принятием или отказом. Положительный dispatches показывает начало локальной попытки. |
| Timeout, unavailable, invalid_response | Удалённое решение может отсутствовать, сохраниться или завершиться позднее. У инъекции drop_request фактической отправки нет; вызывающий обрабатывает тот же failure timeout. |
| HTTP response_received | Ответ ещё не провалидирован; crash на этой точке теряет его. Только позже появляется volatile Outcome. |
| GET null | Квитанции не было в момент SELECT. Это совместимо с будущим commit и с Charge в V3, который не записывает receipt. |
| V6 assumed_timeout | Локальная отрицательная интерпретация без измерения фактического эффекта; результат может быть устойчивым у получателя. |
| После O-result | Order хранит выбранное направление через phase/status/reason и Outbox, полное содержимое сетевого Outcome отдельно не хранит. |

[Orders.prepare_dispatch/transition](../../services/order/repository.py#L64-L95), [Saga.advance](../../services/order/saga.py#L27-L60), [Transport.exchange/failed](../../common/transport.py#L60-L92), [Payment.apply](../../services/payment/repository.py#L56-L76)

