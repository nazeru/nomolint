# Экспериментальный стенд Saga-транзакций

Стенд воспроизводит оркестрируемую Saga оформления заказа, локальные транзакции и частичные отказы. Order, Inventory и Payment запускаются отдельными процессами, используют собственные файловые SQLite-базы и обмениваются командами по HTTP. JSON Lines и стабильные идентификаторы действий позволяют сопоставить исполнение с формальной моделью.

## Структура

| Каталог | Назначение |
|---|---|
| [services](services) | FastAPI API, локальные хранилища, оркестратор, Outbox и восстановление |
| [common](common) | HTTP-транспорт и контракты, журналирование и управляемые отказы |
| [variants](variants) | Политики V0–V9 |
| [scenarios](scenarios) | Декларативные конфигурации 20 экспериментов |
| [observer](observer) | Независимая проверка шести safety-свойств по HTTP |
| [tests](tests) | Интеграционные эксперименты на отдельных процессах и тесты наблюдателя |
| [docs](docs) | Диаграммы, атомарные группы, действия и модель отказов |
| [nomolint](nomolint) | Проверка IR, правила F1–F3, генератор TLA+, запуск TLC, диагностика и проверка трасс |
| [model/ir](model/ir/README.md) | Модель Saga, компенсации и сравнение с ручной моделью |
| [Прогресс Saga](model/ir/progress.md) | Safety, потеря работы и LIVE-01 для V2, V3, V4, V6, V7 и V8, таблица запусков и трассы |
| [model/license](model/license/README.md) | Синтетический пример выдачи лицензии с тем же IR и правилом F2 |
| [Отчёты Nomolint](docs/diagnostics/README.md) | Примеры JSON и Markdown с контрпримерами, изменениями состояния и привязкой к коду |
| [Trace Conformance](docs/conformance/README.md) | Проверка причинно упорядоченных JSONL-журналов реальных сервисов относительно сгенерированной модели |
| [Итоговая экспериментальная оценка](docs/evaluation/README.md) | Матрица сценариев, измерения TLC, сверка со стендом и оценка диагностики для отчёта НИР |

## Диагностика TLC

Установите Java и задайте путь к TLC, как описано в [инструкции Nomolint](model/ir/README.md#воспроизведение). Из корня репозитория выполните

~~~sh
uv run --locked python -m nomolint generate
uv run --locked python -m nomolint run model/generated/GeneratedResponseLoss.tla model/generated/V3ResponseLoss.cfg --report .bench/reports/v3
~~~

Команда автоматически запрашивает JSON-трассу TLC и пишет `.bench/reports/v3.json` и `.bench/reports/v3.md`. Для V3 ожидается код 1 и нарушение `Check_NoDoubleCharge`. Каждый переход отчёта содержит изменения состояния и ссылки из карты исходников. Отчёт фиксирует нарушение формальной модели. Подтверждение поведения приложения требует данных исполнения. Повторное формирование отчёта из сохранённой проверки, коды завершения CLI и результаты проверок описаны в [документации отчётов](docs/diagnostics/README.md).

## Проверка журналов исполнения

```console
uv run python -m docs.conformance.experiments --out .bench/conformance-run
uv run python -m nomolint conformance V8NoFault --capture .bench/conformance-run/captures/v8-happy --out .bench/conformance-run/v8
```

Отчёт связывает наблюдения со сгенерированными действиями и выводит бизнес-инварианты отдельно от вердикта о соответствии трассы. Формат захвата, условия вердиктов и контрольные эксперименты описаны в [Trace Conformance](docs/conformance/README.md).

## Запуск в Docker Compose

```sh
docker compose up --build
```

Order доступен на `127.0.0.1:8000`, Inventory на `127.0.0.1:8001`, Payment на `127.0.0.1:8002`. Каждый сервис публикует OpenAPI UI по пути `/docs` и состояние по `/state`. Compose включает экспериментальный режим и V8 по умолчанию. Процессы, завершившиеся в точке отказа, перезапускают явно командой `docker compose start order`, `inventory` или `payment`. Команда `docker compose logs -f` показывает журналы.

Для другой конфигурации задайте `BENCH_SCENARIO` и используйте отдельное имя проекта для изоляции томов. В PowerShell, освободив порты предыдущего прогона, выполните

```powershell
$env:BENCH_SCENARIO = '/app/scenarios/06-double-charge.json'
docker compose -p saga-v3 up --build
```

Пример с отдельными пустыми томами. В PowerShell заполните исходные данные, затем создайте один заказ.

```powershell
Invoke-RestMethod -Method Post -Uri http://127.0.0.1:8001/lab/stock -ContentType application/json -Body '{"sku":"book","available":10}'
Invoke-RestMethod -Method Post -Uri http://127.0.0.1:8002/lab/accounts -ContentType application/json -Body '{"account_id":"alice","balance":10000}'
$order = Invoke-RestMethod -Method Post -Uri http://127.0.0.1:8000/orders -ContentType application/json -Body '{"sku":"book","quantity":2,"account_id":"alice","amount":1000}'
Invoke-RestMethod "http://127.0.0.1:8000/orders/$($order.order_id)"
```

`202 Accepted` означает, что создана Saga. Когда состояние стабилизировалось, запустите наблюдатель. Код завершения 1 означает обнаруженное нарушение, 2 означает ошибку при получении снимков.

```sh
uv run python -m observer
```

## Локальный запуск без Docker

Установите Python 3.12+ и [uv](https://docs.astral.sh/uv/). Выполните `uv sync --locked`, затем запустите команды в трёх отдельных терминалах. Для ручного заполнения данных установите `BENCH_EXPERIMENTAL=1` в каждом терминале (в PowerShell — `$env:BENCH_EXPERIMENTAL = '1'`).

```sh
uv run uvicorn services.inventory.api:create_app --factory --port 8001 --no-access-log --log-level warning
uv run uvicorn services.payment.api:create_app --factory --port 8002 --no-access-log --log-level warning
uv run uvicorn services.order.api:create_app --factory --port 8000 --no-access-log --log-level warning
```

Папки баз по умолчанию находятся в `.bench/<service>`. При смене сценария используйте новые папки для всех трёх сервисов. Переменные и ограничения описаны в [модели отказов](docs/failure-model.md).

## Автоматические эксперименты

```sh
uv run pytest -q
uv run pytest tests/integration -q
uv run pytest tests/integration -q -k "double-charge or outbox-recovery"
```

Каждый эксперимент создаёт отдельные временные данные, запускает сервисы на свободных портах и проверяет состояние через HTTP. Чтобы задать каталог для журналов процессов и SQLite-файлов, добавьте `--basetemp .bench/pytest-run`, указав каталог, выделенный исключительно под этот прогон Pytest. Ожидаемые нарушения входят в критерии прохождения дефектных вариантов.

На Python 3.12.16 под Windows прошли 160 тестов, включая 20 сценариев с реальными HTTP-вызовами и перезапусками локальных процессов. Интеграционные проверки моделей и трасс запускались с Java 17 и TLC. [Результаты контрольных экспериментов](docs/conformance/results.json)

- [Архитектура, C4 и ограничения](docs/architecture.md)
- [Бизнес-процесс, последовательности и состояния Saga](docs/business-process.md)
- [Safety и liveness](docs/business-invariants.md)
- [Базовая бизнес-модель TLA+ и запуск TLC](model/README.md)
- [Локальные транзакции](docs/transaction-boundaries.md)
- [Каталог семантических действий](docs/semantic-actions.md)
- [Модель отказов и архитектурные мутации](docs/failure-model.md)
- [Паспорта экспериментов](docs/experimental-scenarios.md)
