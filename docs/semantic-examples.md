# Композиции и ручные трассы исполнения Saga

Трассы построены вручную по [правилам переходов](operational-semantics.md#правила-переходов) и веткам кода. Конфигурации экспериментов дают параметры и точки инъекции. Порядок строк — один возможный причинный порядок, без синхронизации часов сервисов. Эти трассы не являются выводом TLC. [Сценарии стенда](experimental-scenarios.md) · [Аудит исполнений](audit/experimental-results.md)

## Композиция механизмов

| Механизм | Композиция, условие гарантии и штатный пример | Дефект в тех же правилах |
|---|---|---|
| Retry | `Await(Unknown) → Branch(оставить фазу) → Read(работа) → Commit(O2) → Send(k,a')`. Для рестарта нужен устойчивый источник работы, для ограничения кратности эффекта — стабильный ключ и дедупликация. V8 оставляет `READY`, V1 повторяет в живой фоновой задаче. [Saga](../services/order/saga.py#L40-L60) · [Direct/worker](../services/order/recovery.py#L9-L28) | V2 исключает работу из выборки после O2, и потеря запроса оставляет фазу без Retry. V3 повторяет по тому же ключу и при достаточном балансе списывает ещё раз. [Подготовка](../services/order/repository.py#L64-L78) · [Payment.apply](../services/payment/repository.py#L56-L76) |
| Idempotency | `Receive → Begin → Read(receipt[k]) → Branch`. Совпадение нагрузки даёт прежний исход через `Commit(∅) → Reply`. При отсутствии квитанции выполняются проверки, Write эффекта при его наличии и Write квитанции, затем `Commit → Reply`. Условие — сериализация проверки и записи квитанции вместе с эффектом. Конфликт нагрузки даёт исключение и `Unknown(invalid_response)` у вызывающего. [Inventory.apply](../services/inventory/repository.py#L47-L64) · [Квитанции](../common/receipts.py#L18-L37) · [Разбор ошибки](../common/transport.py#L77-L86) | В V3 для Charge отсутствуют оба обращения к квитанции. Гипотетический дефект выражается отдельным commit квитанции после эффекта: crash между ними делает повтор новым исполнением. [Payment.apply](../services/payment/repository.py#L56-L76) |
| Transactional Outbox | `Begin → Write(фаза) → Write(READY) → Commit → Read(READY) → Send → Await(Known) → Begin → Write(DONE,фаза,следующее READY) → Commit`. До последнего commit повторная доставка допустима, получатель отдельно ограничивает эффект. [Создание](../services/order/repository.py#L31-L51) · [O3](../services/order/repository.py#L80-L95) | V4 разделяет первую фазу и первое намерение. V5 фиксирует `DONE` до передачи. В обоих случаях guard выборки может исключить незавершённый заказ. В V6 неверная ветвь settlement возможна при сохранённой атомарности. [Подготовка](../services/order/repository.py#L64-L78) · [Выборка](../services/order/outbox.py#L29-L36) · [V6](../services/order/saga.py#L48-L60) |
| Recovery | `Restart → Read(устойчивый источник) → Branch(фаза) → продолжение`. Источник — текущие `READY` плюс `confirm/cancel` в V8 либо все незавершённые фазы в V9. Нужны внешний запуск и доступная работа. [Запуск](../services/order/api.py#L22-L37) · [Цикл worker](../services/order/recovery.py#L16-L28) | В V1 restart не запускает обход и контекст прямого цикла утрачен. В V4, V2 и V5 обход запущен, однако фильтр не включает конкретную работу. [Планирование Create](../services/order/api.py#L47-L59) · [Фильтр](../services/order/outbox.py#L29-L36) |
| Reconciliation | `Send(lookup,k) → Receive → Read(receipt[k]) → Reply → Await → Branch`. `Known` позволяет выполнить O3. При `Absent` допустима отправка идемпотентной команды, поскольку прежняя доставка ещё может завершиться. При `Unknown` V9 возвращается к обходу. [Saga.advance](../services/order/saga.py#L27-L48) · [Чтение по ключу](../common/receipts.py#L40-L44) | Гипотетическая мутация V9 может трактовать `Absent` как подтверждённый отказ, а старая доставка завершится позднее. Другая гипотетическая мутация посылает неидемпотентную команду после `Absent`, хотя отсутствие квитанции совместимо с эффектом при политике V3. V6 даёт аналогичную ошибку для timeout команды, вне Reconciliation. [Пропуск квитанции V3](../services/payment/repository.py#L56-L76) · [V6](../services/order/saga.py#L48-L60) |
| Compensation | `Branch(отказ подтверждения) → Commit(phase=refund) → Send/Await/Commit(Refund) → Send/Await/Commit(Release) → Commit(Cancel)`. Refund и Release имеют свои ключи и меняют конкретные экземпляры эффектов. После неизвестного результата продолжается та же фаза с Retry или lookup. [Saga.confirm/settle](../services/order/saga.py#L62-L86) · [Возврат](../services/payment/repository.py#L99-L123) · [Освобождение](../services/inventory/repository.py#L85-L102) | V7 начинает с Release после успешного Charge. V6 после timeout Charge выбирает путь отказа оплаты и также пропускает Refund при фактическом списании. [Политики](../variants/__init__.py#L15-L25) · [Ветки результатов](../services/order/saga.py#L48-L86) |

## Варианты исполнения

| Вариант | Отличие правил и характерная граница |
|---|---|
| V0 | Политика V8, контроль 01 без инъекций. Нормальная ветка до `CONFIRMED`. |
| V1 | Прямой цикл после Create. Crash после O1 оставляет фазу без фоновой задачи, обхода и Outbox. |
| V2 | O2 атомарно пишет `CLAIMED`. Потеря запроса исключает повтор через `READY`. |
| V3 | P1 пропускает проверку и запись квитанции. Повтор после F2 либо F4 может снова применить эффект. |
| V4 | O1 и O1b раздельны. Crash между ними оставляет заказ без обнаруживаемой команды. |
| V5 | O2 преждевременно пишет `DONE`. При неизвестном исходе работа выпадает из выборки. |
| V6 | Timeout прямого Reserve или Charge порождает `SyntheticRejected`. Удалённый эффект совместим с выбранной веткой отказа. |
| V7 | При отказе подтверждения O4 выбирает Release, минуя Refund. Сетевой отказ для нарушения не нужен. |
| V8 | Неопределённость сохраняет `READY`, штатные квитанции и атомарные записи намерений. Повтор совпавшей команды не создаёт новый эффект. |
| V9 | Обход устойчивых фаз и lookup перед удалённым POST. Найденная квитанция позволяет выполнить O3 после неизвестного исхода. |

[Политики V0–V9](../variants/__init__.py#L5-L26) · [Модель отказов стенда](failure-model.md#архитектурные-варианты)

## Нотация трасс

Один заказ на две единицы товара и оплату 1000. Начальные ресурсы `E=(запас, активные резервы, баланс, списания, возвраты)=(10,0,10000,0,0)`. `O=(статус,фаза,текущие диспетчеризации)`. `B` — карта Outbox по шагам, `R` — квитанции получателей. `+` означает принятие. `Obs=U` означает `Unknown`, `Obs=∅` — наблюдение отсутствует, `Obs=Absent` — получен пустой результат lookup. `Ready, Done` обозначают `READY, DONE`. `k_reserve`, `k_charge`, `k_refund`, `k_release` — операции одной Saga. `a₁,a₂` различают попытки выбранной команды, `c₁,c₂` — экземпляры списаний.

В колонках «До» и «После» показаны изменившиеся или существенные поля. Остальные наследуются. Сокращения обозначают последовательности отдельных переходов.

| Сокращение | Раскрытие переходов и границ |
|---|---|
| `Create` | `Receive → Begin(O1) → Write(O) → [Write(B)] → Commit(O1)`. `order.create.receive`, `order.create.commit`, в атомарном Outbox `outbox.intent.persist`. Чтение и `order.create.response` следуют при живом обработчике. |
| `Dispatch(step,a)` | `Read → Branch → Begin(O2) → Write(dispatches[, B]) → Commit(O2) → Send`. `outbox.pending.read` либо `order.recovery.read`, `order.dispatch.commit`, при повторном начале `order.retry` перед O2, для Outbox `outbox.dispatch.send` после O2, затем `order.{remote}.send`. Для Refund/Release перед обменом `order.compensation.start`. При V9 Dispatch возможен после `Lookup=Absent`. |
| `Apply(step,a)` | `Receive → Begin → Read → Branch → Write → Commit` для I1/I2/P1/P2. `{remote}.{cmd}.receive`, `{remote}.{cmd}.effect` при подготовке эффекта, `{remote}.{cmd}.commit` после публикации, если процесс доходит до журнала. Кандидат ответа готовится из решения при живом обработчике. |
| `Learn(step,a)` | `Reply → Receive → Await(decoded)`. `{remote}.{cmd}.before_response`, `{remote}.{cmd}.response`, `order.{remote}.response`, затем разбор. |
| `Settle(step)` | `Branch → Begin(O3) → Write → Commit(O3)`. `order.{remote_step}.result.commit`. При Outbox записи `DONE` и следующего намерения отмечаются `outbox.dispatch.before_done`, `outbox.intent.persist`, если применимы. |
| `Lookup(step,a)` | `Send(lookup) → Receive → Read(R[k]) → Reply → Receive → Await(decoded)`. `order.reconcile.send`, `{remote}.operation.receive`, `.read`, `.before_response`, `.response`, `order.reconcile.response`. Lookup не увеличивает счётчик диспетчеризаций команды. |

В повторном `Apply` при совпавшей квитанции выполняется `Read → Branch → Commit(∅)`. Журнал может содержать `deduplicated=true` для commit без нового эффекта. [Применимость границ](semantic-primitives.md#таблица-применимости) · [Код повторной обработки](../services/payment/repository.py#L56-L76)

## V8. Штатное оформление

Берём вход контрольного сценария 01 и ту же политику V8, без отказов. Команда Reserve идёт в Inventory, Charge — в Payment. [V0 и V8](../variants/__init__.py#L15-L25) · [Сценарий 01](../scenarios/01-happy.json)

| Переход | До | После |
|---|---|---|
| `Create`, `order.create.commit` | `O=∅, B=∅` | `O=(PENDING,reserve,0), B[reserve]=Ready` |
| `Dispatch(reserve,a)` | `O=(PENDING,reserve,0), B[reserve]=Ready, N=∅` | `dispatches=1, B[reserve]=Ready, N={req(a)}, Wait(a)` |
| `Apply(reserve,a)`, `inventory.reserve.commit` | `req(a), E=(10,0,10000,0,0), R[k_reserve]=∅` | `req(a)` принят, `E=(8,1,10000,0,0), R[k_reserve]=+, A[a]=Accepted` с резервом |
| `Learn(reserve,a)` | Положительный исход у Inventory, `Wait(a), Obs=∅` | `Obs[a]=Known(+)`, фаза `reserve` |
| `Settle(reserve)`, `order.reserve.result.commit` | `O=(PENDING,reserve,1), B[reserve]=Ready` | `O=(PENDING,charge,0), B[reserve]=Done, B[charge]=Ready` |
| `Dispatch(charge,a₁)` | `O=(PENDING,charge,0), B[charge]=Ready, N=∅` | `dispatches=1, B[charge]=Ready, N={req(a₁)}, Wait(a₁)` |
| `Apply(charge,a₁)`, `payment.charge.commit` | `req(a₁), E=(8,1,10000,0,0), R[k_charge]=∅` | `req(a₁)` принят, `E=(8,1,9000,1,0), R[k_charge]=+, A[a₁]=Accepted(c₁)` |
| `Learn(charge,a₁)` | `Wait(a₁), Obs[a₁]=∅, phase=charge` | `Obs[a₁]=Known(+), phase=charge` |
| `Settle(charge)`, `order.charge.result.commit` | `O=(PENDING,charge,1), B[charge]=Ready` | `O=(PENDING,confirm,0), B[charge]=Done` |
| `Branch → Commit(O4)`, `order.confirm.commit` | `O=(PENDING,confirm,0)`, подтверждение разрешено | `O=(CONFIRMED,done,0), E=(8,1,9000,1,0)` |

Подтверждение опирается на активный резерв и одно фактическое невозвращённое списание. INV-01/02/03 выполняются. В этой трассе INV-04–06 также сохраняются и заказ завершён.

## V8. Компенсация после отказа подтверждения

Начало совпадает с предыдущей трассой до `Settle(charge)` при установленном флаге отказа подтверждения. [Сценарий 04](../scenarios/04-compensate.json) · [Параметры эксперимента](../tests/integration/test_experiments.py#L52-L56)

| Переход | До | После |
|---|---|---|
| `Branch → Commit(O4)`, `order.confirm.reject.commit`, `outbox.intent.persist` | `O=(PENDING,confirm,0), E=(8,1,9000,1,0)` | `O=(COMPENSATING,refund,0), B[refund]=Ready`, эффект Charge сохранён |
| `Dispatch(refund,a)` | `dispatches=0, B[refund]=Ready, N=∅` | `dispatches=1, B[refund]=Ready, req(a), Wait(a)` |
| `Apply(refund,a)`, `payment.refund.commit` | `req(a), E=(8,1,9000,1,0)`, у `c₁` нет возврата | `req(a)` принят, `E=(8,1,10000,1,1), R[k_refund]=+, A[a]=Accepted`, возврат ссылается на `c₁` |
| `Learn(refund,a) → Settle(refund)`, `order.refund.result.commit` | `O=(COMPENSATING,refund,1), B[refund]=Ready, Obs[a]=∅` | Через `Known(+)` к `O=(COMPENSATING,release,0), B[refund]=Done, B[release]=Ready` |
| `Dispatch(release,a')` | `dispatches=0, B[release]=Ready, N=∅` | `dispatches=1, B[release]=Ready, req(a'), Wait(a')` |
| `Apply(release,a')`, `inventory.release.commit` | `req(a'), E=(8,1,10000,1,1)` | `req(a')` принят, `E=(10,0,10000,1,1), R[k_release]=+, A[a']=Accepted`, резерв освобождён |
| `Learn(release,a') → Settle(release)`, `order.release.result.commit` | `O=(COMPENSATING,release,1), B[release]=Ready, Obs[a']=∅` | Через `Known(+)` к `O=(COMPENSATING,cancel,0), B[release]=Done` |
| `Commit(O5)`, `order.cancel.commit` | `O=(COMPENSATING,cancel,0), E=(10,0,10000,1,1)` | `O=(CANCELLED,done,0), E=(10,0,10000,1,1)` |

INV-05 и INV-06 соблюдены. Заказ отменён после возврата единственного списания и снятия резерва. INV-01–04 также сохраняются. При аварии в O3 на `outbox.dispatch.before_done` после возврата временная запись новой фазы откатывается, а P2 сохраняет возврат с квитанцией. После рестарта V8 повторяет Refund, получает исход из квитанции без второго возврата и продолжает с Release. Этот отдельный допустимый путь соответствует сценарию 17. [Сценарий 17](../scenarios/17-compensation-recovery.json) · [Точка отметки](../services/order/outbox.py#L39-L46)

## V3. Потеря ответа и повторный денежный эффект

Префикс совпадает с V8 до `Settle(reserve)`. В P1 отключено использование квитанции, остальные команды сохраняют прежние правила. [Сценарий 06](../scenarios/06-double-charge.json) · [Ветка P1](../services/payment/repository.py#L56-L76)

| Переход | До | После |
|---|---|---|
| `Dispatch(charge,a₁)` | `O=(PENDING,charge,0), B[charge]=Ready, E=(8,1,10000,0,0)` | `dispatches=1, req(a₁), Wait(a₁)` |
| `Apply(charge,a₁)`, `payment.charge.commit` | `req(a₁), R[k_charge]=∅, E=(8,1,10000,0,0)` | `E=(8,1,9000,1,0), R[k_charge]=∅, A[a₁]=Accepted(c₁)` |
| `DropResponse → Await(timeout)`, `payment.charge.commit` №1 → `order.payment.timeout` | `Wait(a₁), Obs[a₁]=∅`, удалённый commit выполнен | Ответ подавлен, `Obs[a₁]=U(timeout), O=(PENDING,charge,1), B[charge]=Ready`, списание сохранено |
| `Dispatch(charge,a₂)`, `order.retry`, `order.payment.send` | `B[charge]=Ready, dispatches=1` | `dispatches=2, req(a₂), Wait(a₂)`, тот же `k_charge` |
| `Apply(charge,a₂)`, `payment.charge.commit` | `req(a₂), R[k_charge]=∅, E=(8,1,9000,1,0)` | `E=(8,1,8000,2,0), R[k_charge]=∅, A[a₂]=Accepted(c₂)`, `c₁≠c₂` при одном ключе |
| `Learn(charge,a₂) → Settle(charge) → Commit(O4)`, `order.charge.result.commit`, `order.confirm.commit` | `O=(PENDING,charge,2), Obs[a₂]=∅` | Через `Known(+)` и `confirm` к `O=(CONFIRMED,done,0), B[charge]=Done, E=(8,1,8000,2,0)` |

INV-03 нарушен уже при втором P1. При меньшем начальном балансе второй вызов может вернуть отказ после первого успешного списания. Тогда INV-03 сохраняется, но ветвь отмены может нарушить INV-05. Второе списание в приведённой трассе зависит от достаточного остатка. [Проверка баланса](../services/payment/repository.py#L79-L95) · [Архивный пример с отказом повтора](audit/evidence/scenarios/p04-v3-retry-rejected/observations.json)

## V4. Потеря намерения между двумя commit

Берём аварию в разрыве O1/O1b. На этой ветке `order.create.response` ещё не достигнут. Начало отсчёта гарантии прогресса ниже — устойчивое появление заказа, даже если внешний клиент не получил подтверждение. [Сценарий 08](../scenarios/08-non-atomic-outbox.json) · [Создание](../services/order/repository.py#L31-L51) · [Ответ клиенту](../services/order/api.py#L54-L65)

| Переход | До | После |
|---|---|---|
| `Receive → Begin(O1) → Write(O) → Commit(O1)`, `order.create.receive`, `order.create.commit` | `O=∅, B=∅`, принят Create | `O=(PENDING,reserve,0), B=∅`, живой обработчик перед O1b |
| `Crash(Order)`, `order.create.between_order_and_outbox` | O1 зафиксирована, до `Begin(O1b)`, процесс жив | Order остановлен, продолжение обработчика утрачено, `O=(PENDING,reserve,0), B=∅`, исходные ресурсы прежние |
| `Restart(Order) → Read`, `order.process.start`, `outbox.pending.read` | Order остановлен, `B=∅` | Worker запущен, выборка пуста, `O=(PENDING,reserve,0), E=(10,0,10000,0,0)` |

Worker не может начать Reserve для этого заказа. Ветка O1b была продолжением потерянного Create, а локальные `confirm/cancel` неприменимы. Модель допускает бесконечные пустые обходы даже при здоровых сервисах. Структурное условие «доступно продолжение для устойчиво созданного заказа» потеряно, а safety-инварианты в показанном состоянии истинны. На стенде зафиксировано наблюдение в конечном окне. Вывод о доступности перехода следует из guard выборки. В V8 `READY` фиксируется вместе с заказом, и в сценарии 18 даже crash до журнала O1 оставляет доступную команду Reserve. [Предикат выборки](../services/order/outbox.py#L29-L36) · [Окно наблюдения](experimental-scenarios.md) · [Сценарий 18](../scenarios/18-atomic-outbox.json)

## V6. Неизвестность принята за отказ

Префикс проходит до первого `Apply(charge,a₁)` как в V8. P1 здесь сохраняет квитанцию. [Сценарий 13](../scenarios/13-timeout-as-failure.json) · [Мутация ветви](../services/order/saga.py#L48-L60)

| Переход | До | После |
|---|---|---|
| `DropResponse → Await(timeout)`, `payment.charge.commit` №1 → `order.payment.timeout` | `O=(PENDING,charge,1), B[charge]=Ready, A[a₁]=Accepted(c₁), R[k_charge]=+, E=(8,1,9000,1,0), Wait(a₁)` | `Obs[a₁]=U(timeout)`, фактический исход, квитанция и ресурсы сохранены |
| `Branch`, `order.timeout.assume_failure` | Фаза `charge`, `Obs[a₁]=U(timeout)` | Рабочее решение `SyntheticRejected`, `Obs[a₁]` остаётся неизвестным |
| `Settle(charge)`, `order.charge.result.commit` | `O=(PENDING,charge,1), B[charge]=Ready`, рабочее решение отрицательное | `O=(COMPENSATING,release,0), B[charge]=Done, B[release]=Ready`, невозвращённое `c₁` |
| `Dispatch(release,a) → Apply(release,a) → Learn(release,a) → Settle(release)` | `O=(COMPENSATING,release,0), B[release]=Ready, E=(8,1,9000,1,0)` | Через `inventory.release.commit` и известное принятие к `O=(COMPENSATING,cancel,0), B[release]=Done, E=(10,0,9000,1,0)`. `order.release.result.commit` |
| `Commit(O5)`, `order.cancel.commit` | `O=(COMPENSATING,cancel,0), E=(10,0,9000,1,0)` | `O=(CANCELLED,done,0), E=(10,0,9000,1,0)` |

INV-05 нарушен при терминальной отмене с невозвращённым списанием. При такой же подмене результата Reserve возможен отменённый заказ с активным резервом. Это следует из ветки `reserve → cancel` и подтверждено отдельным архивным примером. В V6 только timeout запускает эту подмену. [Ветки settlement](../services/order/saga.py#L71-L86) · [Архивный пример с Reserve](audit/evidence/scenarios/p03-v6-reserve-timeout/observations.json)

## V9. Восстановление по фазе и квитанциям

Здесь `B` отсутствует во всей трассе. После O1 обход `order.recovery.read → order.recovery.resume` выбирает `reserve`. `Lookup(reserve)` даёт `Absent`, связка `Dispatch → Apply → Learn → Settle` приводит к `O=(PENDING,charge,0), R[k_reserve]=+, E=(8,1,10000,0,0)` без записей Outbox. Для Charge берём рестарт Payment после P1 и до журнала. [Сценарий 12](../scenarios/12-reconciliation.json) · [Обход фаз](../services/order/repository.py#L58-L62) · [Обработка lookup](../services/order/saga.py#L27-L48)

| Переход | До | После |
|---|---|---|
| `Lookup(charge,a₀)` | `O=(PENDING,charge,0), R[k_charge]=∅` | `Obs[a₀]=Absent`, O не меняется |
| `Dispatch(charge,a₁)` | Текущий результат lookup `Absent`, `dispatches=0` | `dispatches=1, req(a₁), Wait(a₁)` |
| `Receive → Begin(P1) → Read/Write → Commit(P1)` | `req(a₁), R[k_charge]=∅, E=(8,1,10000,0,0)` | `R[k_charge]=+, A[a₁]=Accepted(c₁), E=(8,1,9000,1,0)`. Следующая граница `payment.charge.commit.after_commit` |
| `Crash(Payment) → Await(unavailable)`, `payment.charge.commit.after_commit`, `order.payment.unavailable` | P1 опубликована, журнал `transaction_committed` и Reply ещё впереди | Payment остановлен, `Obs[a₁]=U(unavailable), O=(PENDING,charge,1)`. P1 и квитанция устойчивы |
| `Restart(Payment)`, `payment.process.start` | Payment остановлен, `R[k_charge]=+` | Payment доступен, квитанция и эффект прежние |
| `Read → Branch → Lookup(charge,a₂)`, `order.recovery.read`, `order.recovery.resume`, `payment.operation.read`, `order.reconcile.response` | `O=(PENDING,charge,1), R[k_charge]=+, Obs[a₂]=∅` | `Obs[a₂]=Known(+)` из квитанции, `dispatches=1`, нового POST Charge нет |
| `Settle(charge) → Commit(O4)`, `order.charge.result.commit`, `order.confirm.commit` | `O=(PENDING,charge,1), Obs[a₂]=Known(+), E=(8,1,9000,1,0)` | Через `O=(PENDING,confirm,0)` к `O=(CONFIRMED,done,0), E=(8,1,9000,1,0)` |

Восстановление доставило прежний исход, INV-01/02/03 выполнены и заказ завершился. Если вместо Payment падает Order после P1 и до O3, его новое поколение перечитывает `charge` из `D` и проходит ту же ветку lookup. Такой разрез допускает модель и он представлен в отдельном архивном прогоне. Для Refund действует та же композиция: после потери ответа lookup находит квитанцию до перехода к Release. [Рестарт Order в V9](audit/diagrams/sequence-12-recovery-without-outbox.md) · [Сценарий 19](../scenarios/19-reconcile-refund.json)
