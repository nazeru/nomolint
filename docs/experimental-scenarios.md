# Экспериментальные сценарии

Все эксперименты создают один заказ на 2 единицы товара `book` и списание 1000 единиц со счёта `alice`. Начальные значения по умолчанию — остаток 10, баланс 10000, подтверждение разрешено, заказы и эффекты отсутствуют. Столбец «Начало» указывает отклонения от этих значений. У каждого прогона свои базы, процессы и порты.

В каждой строке наблюдатель проверяет INV-01–INV-06. Столбец «Нарушения» описывает ожидаемые результаты независимого наблюдения. Последовательности ниже отражают бизнес-причинность. Тесты проверяют упорядоченные подпоследовательности в локальных журналах, данные HTTP, correlation IDs в сценариях повторной доставки и фактический код завершения процесса при аварии.

| ID и сценарий | Вариант | Начало | Точка и тип отказа | Существенные действия | Конец наблюдения | Нарушения |
|---|---|---|---|---|---|---|
| 01 `happy` | V0 | По умолчанию | — | Create → Reserve → Charge → Confirm | CONFIRMED, активный резерв, одно списание | — |
| 02 `no-stock` | V8 | Остаток 1 | — | Reserve отклонён → Cancel | CANCELLED, остаток 1, списаний нет | — |
| 03 `no-funds` | V8 | Баланс 500 | — | Reserve → Charge отклонён → Release → Cancel | CANCELLED, остаток 10, баланс 500 | — |
| 04 `compensate` | V8 | Отказ подтверждения | Бизнес-решение ConfirmOrder | Reserve → Charge → отказ Confirm → Refund → Release → Cancel | CANCELLED, один возврат, остаток и баланс восстановлены | — |
| 05 `no-retry` | V2 | По умолчанию | F1 в `order.inventory.send` №1 | Команда CLAIMED → запрос потерян → исход неизвестен | PENDING/reserve в окне наблюдения, резерва нет | — |
| 06 `double-charge` | V3 | По умолчанию | F2 в `payment.charge.commit` №1 | Charge фиксируется → ответ потерян → Retry → второе списание → Confirm | CONFIRMED, два списания одного `operation_id`, баланс 8000 | INV-03 |
| 07 `no-recovery` | V1 | По умолчанию | F3 в `order.create.commit.after_commit` №1 | Create фиксируется → Order завершился → перезапуск | PENDING/reserve в окне наблюдения, резерв не создан | — |
| 08 `non-atomic-outbox` | V4 | По умолчанию | F3 в `order.create.between_order_and_outbox` №1 | Create фиксируется отдельно → Order завершился → перезапуск | PENDING/reserve в окне наблюдения, Outbox пуст | — |
| 09 `premature-outbox` | V5 | По умолчанию | F1 в `order.inventory.send` №1 | DONE фиксируется → запрос потерян → фаза не продвинулась | PENDING/reserve в окне наблюдения, команда DONE, резерв не создан | — |
| 10 `incomplete-compensation` | V7 | Отказ подтверждения | Бизнес-решение ConfirmOrder, мутировавшая ветка | Reserve → Charge → отказ Confirm → Release → Cancel | CANCELLED, средства удержаны, товар освобождён | INV-05 |
| 11 `outbox-recovery` | V8 | По умолчанию | F3 в `order.payment.response` №1 | Charge фиксируется → Order получает ответ и завершается до фиксации результата → перезапуск → Retry читает квитанцию → Confirm | CONFIRMED, одно списание, команды DONE | — |
| 12 `reconciliation` | V9 | По умолчанию | F3 в `payment.charge.commit.after_commit` №1 | Charge фиксируется → Payment завершился → перезапуск → lookup находит квитанцию → Confirm | CONFIRMED, один POST Charge, одно списание | — |
| 13 `timeout-as-failure` | V6 | По умолчанию | F2 в `payment.charge.commit` №1 | Charge фиксируется → ответ потерян → timeout принят за отказ → Release → Cancel | CANCELLED, невозвращённое списание | INV-05 |
| 14 `duplicate-delivery` | V8 | По умолчанию | F4 в `order.payment.send` №1 | Два POST с тем же `operation_id`, разными попытками и запросами → квитанция защищает Charge → Confirm | CONFIRMED, одно списание | — |
| 15 `delayed-response` | V8 | По умолчанию | F5 в `payment.charge.before_response` №1, задержка 1.5 с, timeout 0.5 с | Charge фиксируется → timeout → Retry читает квитанцию → Confirm. Запоздалый ответ первой попытки не принят Order. | CONFIRMED, одно списание | — |
| 16 `crash-before-commit` | V8 | По умолчанию | F3 в `inventory.reserve.commit.before_commit` №1 | Начальный Reserve ещё неустойчив → Inventory завершился → перезапуск → повторный Reserve → Charge → Confirm | CONFIRMED, один фактический резерв | — |
| 17 `compensation-recovery` | V8 | Отказ подтверждения | F3 в `outbox.dispatch.before_done` №3 | После Charge подтверждение отклонено → Refund фиксируется → Order завершился до DONE → перезапуск → Retry читает квитанцию → Release → Cancel | CANCELLED, один возврат, остаток и баланс восстановлены | — |
| 18 `atomic-outbox` | V8 | По умолчанию | F3 в `order.create.commit.after_commit` №1 | Create и намерение фиксируются → Order завершился до записи журнала commit → перезапуск → Reserve → Charge → Confirm | CONFIRMED, потеря ответа CreateOrder не прервала устойчивую Saga | — |
| 19 `reconcile-refund` | V9 | Отказ подтверждения | F2 в `payment.refund.before_response` №1 | Refund фиксируется → ответ потерян → lookup находит квитанцию → Release → Cancel | CANCELLED, один POST Refund и один возврат | — |
| 20 `volatile-retry` | V1 | По умолчанию | F1 в `order.inventory.send` №1 | Запрос потерян → фоновая задача в живом Order повторяет Reserve → Charge → Confirm | CONFIRMED, один фактический резерв и одно списание | — |

## Выполнение

```sh
uv run pytest tests/integration -q
uv run pytest tests/integration -q -k "reconciliation or reconcile-refund"
```

Параметр `--basetemp` позволяет указать отдельный каталог артефактов экспериментов. В каталоге каждого параметра Pytest сохраняются `order.jsonl`, `inventory.jsonl`, `payment.jsonl` и отдельные папки баз. Для проверки 05, 07, 08 и 09 тест наблюдает стабильную незавершённость в окне 0.7 с и сопоставляет её с фактическим состоянием. Эти наблюдения не являются математическим доказательством нарушения LIVE-01.
