# Таблицы экспериментальной оценки Nomolint

Состояния указаны в формате «сгенерированные / различные». Времена в секундах.

## Формальные проверки

| Случай | Safety | WorkAvailable | LIVE-01 | Тупик |
|---|---|---|---|---|
| [`V8NoFault`](evidence/formal/V8NoFault.search.trace.json) | все пройдены, 22/21, полный | `passed`, 22/21, полный | `passed`, 22/21, полный | нет |
| [`V8RequestLoss`](evidence/formal/V8RequestLoss.search.trace.json) | все пройдены, 44/42, полный | `passed`, 44/42, полный | `passed`, 44/42, полный | нет |
| [`V8ResponseLoss`](evidence/formal/V8ResponseLoss.search.trace.json) | все пройдены, 35/33, полный | `passed`, 35/33, полный | `passed`, 35/33, полный | нет |
| [`V8CreationCrash`](evidence/formal/V8CreationCrash.search.trace.json) | все пройдены, 44/42, полный | `passed`, 44/42, полный | `passed`, 44/42, полный | нет |
| [`V8ResponseCrash`](evidence/formal/V8ResponseCrash.search.trace.json) | все пройдены, 35/33, полный | `passed`, 35/33, полный | `passed`, 35/33, полный | нет |
| [`V8Combined`](evidence/formal/V8Combined.search.trace.json) | все пройдены, 236/220, полный | `passed`, 236/220, полный | `passed`, 236/220, полный | нет |
| [`V8Compensate`](evidence/formal/V8Compensate.search.trace.json) | все пройдены, 41/40, полный | `passed`, 41/40, полный | `passed`, 41/40, полный | нет |
| [`V8RefundLoss`](evidence/formal/V8RefundLoss.search.trace.json) | все пройдены, 63/61, полный | `passed`, 63/61, полный | `passed`, 63/61, полный | нет |
| [`V8ReleaseLoss`](evidence/formal/V8ReleaseLoss.search.trace.json) | все пройдены, 54/52, полный | `passed`, 54/52, полный | `passed`, 54/52, полный | нет |
| [`V8ResponseCrashReject`](evidence/formal/V8ResponseCrashReject.search.trace.json) | все пройдены, 73/71, полный | `passed`, 73/71, полный | `passed`, 73/71, полный | нет |
| [`V2NoFault`](evidence/formal/V2NoFault.search.trace.json) | все пройдены, 22/21, полный | `passed`, 22/21, полный | `passed`, 22/21, полный | нет |
| `V2RequestLoss` | все пройдены, 25/23, полный | [`violated`, 8/8, с остановкой](evidence/formal/V2RequestLoss.work.report.json) | [`liveness_violation`, 25/23, с остановкой](evidence/formal/V2RequestLoss.live.report.json) | нет |
| [`V3NoFault`](evidence/formal/V3NoFault.search.trace.json) | все пройдены, 22/21, полный | `passed`, 22/21, полный | `passed`, 22/21, полный | нет |
| [`V3ResponseLoss`](evidence/formal/V3ResponseLoss.search.trace.json) | NoDoubleCharge, 35/33, полный | `passed`, 35/33, полный | `passed`, 35/33, полный | нет |
| [`V4NoFault`](evidence/formal/V4NoFault.search.trace.json) | все пройдены, 23/22, полный | `passed`, 23/22, полный | `passed`, 23/22, полный | нет |
| `V4CreationCrash` | все пройдены, 26/24, полный | [`violated`, 6/6, с остановкой](evidence/formal/V4CreationCrash.work.report.json) | [`liveness_violation`, 26/24, с остановкой](evidence/formal/V4CreationCrash.live.report.json) | нет |
| [`V6NoFault`](evidence/formal/V6NoFault.search.trace.json) | все пройдены, 22/21, полный | `passed`, 22/21, полный | `passed`, 22/21, полный | нет |
| [`V6ResponseLoss`](evidence/formal/V6ResponseLoss.search.trace.json) | CompensationConsistency, 37/35, полный | `passed`, 37/35, полный | `passed`, 37/35, полный | нет |
| [`V7Compensate`](evidence/formal/V7Compensate.search.trace.json) | CompensationConsistency, 32/31, полный | `passed`, 32/31, полный | `passed`, 32/31, полный | нет |
| [`V7ReleaseLoss`](evidence/formal/V7ReleaseLoss.search.trace.json) | CompensationConsistency, 45/43, полный | `passed`, 45/43, полный | `passed`, 45/43, полный | нет |

## HTTP-срезы стенда

| Случай | Снимок | Статус | Остаток | Баланс | Списания | Возвраты | Нарушения observer |
|---|---|---|---:|---:|---:|---:|---|
| `V8NoFault` | [HTTP](evidence/conformance/captures/v8-happy/observations.json) | `CONFIRMED` | 8 | 9000 | 1 | 0 | — |
| `V8RequestLoss` | [HTTP](evidence/conformance/captures/v8-f1/observations.json) | `CONFIRMED` | 8 | 9000 | 1 | 0 | — |
| `V8ResponseLoss` | [HTTP](evidence/conformance/captures/v8-f2/observations.json) | `CONFIRMED` | 8 | 9000 | 1 | 0 | — |
| `V8CreationCrash` | [HTTP](evidence/conformance/captures/v8-f3-commit/observations.json) | `CONFIRMED` | 8 | 9000 | 1 | 0 | — |
| `V8ResponseCrash` | [HTTP](evidence/runtime/v8-response-crash/observations.json) | `CONFIRMED` | 8 | 9000 | 1 | 0 | — |
| `V8Combined` | [HTTP](evidence/runtime/v8-combined/observations.json) | `CONFIRMED` | 8 | 9000 | 1 | 0 | — |
| `V8Compensate` | [HTTP](evidence/runtime/v8-compensate/observations.json) | `CANCELLED` | 10 | 10000 | 1 | 1 | — |
| `V8RefundLoss` | [HTTP](evidence/conformance/captures/v8-f2-refund/observations.json) | `CANCELLED` | 10 | 10000 | 1 | 1 | — |
| `V8ReleaseLoss` | [HTTP](evidence/runtime/v8-release-loss/observations.json) | `CANCELLED` | 10 | 10000 | 1 | 1 | — |
| `V8ResponseCrashReject` | [HTTP](evidence/conformance/captures/v8-f3-response/observations.json) | `CANCELLED` | 10 | 10000 | 1 | 1 | — |
| `V2NoFault` | [HTTP](evidence/runtime/v2-happy/observations.json) | `CONFIRMED` | 8 | 9000 | 1 | 0 | — |
| `V2RequestLoss` | [HTTP](evidence/conformance/captures/v2-lost-work/observations.json) | `PENDING` | 10 | 10000 | 0 | 0 | — |
| `V3NoFault` | [HTTP](evidence/runtime/v3-happy/observations.json) | `CONFIRMED` | 8 | 9000 | 1 | 0 | — |
| `V3ResponseLoss` | [HTTP](evidence/conformance/captures/v3-double-charge/observations.json) | `CONFIRMED` | 8 | 8000 | 2 | 0 | INV-03 |
| `V4NoFault` | [HTTP](evidence/runtime/v4-happy/observations.json) | `CONFIRMED` | 8 | 9000 | 1 | 0 | — |
| `V4CreationCrash` | [HTTP](evidence/conformance/captures/v4-lost-work/observations.json) | `PENDING` | 10 | 10000 | 0 | 0 | — |
| `V6NoFault` | [HTTP](evidence/runtime/v6-happy/observations.json) | `CONFIRMED` | 8 | 9000 | 1 | 0 | — |
| `V6ResponseLoss` | [HTTP](evidence/conformance/captures/v6-timeout/observations.json) | `CANCELLED` | 10 | 9000 | 1 | 0 | INV-05 |
| `V7Compensate` | [HTTP](evidence/conformance/captures/v7-compensation/observations.json) | `CANCELLED` | 10 | 9000 | 1 | 0 | INV-05 |
| `V7ReleaseLoss` | [HTTP](evidence/runtime/v7-release-loss/observations.json) | `CANCELLED` | 10 | 9000 | 1 | 0 | INV-05 |

## Время запуска TLC и проверки

Медиана и диапазон по трём измерениям. «(1)» обозначает одиночный прогон. Поиск свидетелей и построение отчётов измерены отдельно в [CSV](evidence/formal/runs.csv).

| Случай | Safety | WorkAvailable | LIVE-01 |
|---|---:|---:|---:|
| `V8NoFault` | 9,000 [8,969–9,000] | 8,985 [8,969–9,015] | 9,016 [9,016–9,046] |
| `V8RequestLoss` | 9,016 [8,937–9,047] | 9,062 (1) | 9,094 (1) |
| `V8ResponseLoss` | 9,016 [8,938–9,078] | 9,063 (1) | 9,109 (1) |
| `V8CreationCrash` | 9,016 [8,984–9,031] | 9,093 (1) | 9,094 (1) |
| `V8ResponseCrash` | 8,985 (1) | 9,047 (1) | 9,078 (1) |
| `V8Combined` | 9,047 [9,000–9,078] | 9,031 [8,969–9,062] | 9,094 [9,078–9,109] |
| `V8Compensate` | 9,015 [8,985–9,047] | 9,063 (1) | 9,063 (1) |
| `V8RefundLoss` | 9,016 [8,953–9,031] | 9,063 (1) | 9,093 (1) |
| `V8ReleaseLoss` | 9,000 [8,922–9,016] | 9,062 (1) | 9,109 (1) |
| `V8ResponseCrashReject` | 9,047 (1) | 9,094 (1) | 9,093 (1) |
| `V2NoFault` | 9,000 (1) | 9,047 (1) | 9,078 (1) |
| `V2RequestLoss` | 8,984 [8,954–8,985] | 9,015 [8,968–9,031] | 9,047 [9,032–9,079] |
| `V3NoFault` | 9,015 (1) | 9,110 (1) | 9,062 (1) |
| `V3ResponseLoss` | 9,062 [9,000–9,109] | 9,031 (1) | 9,094 (1) |
| `V4NoFault` | 9,016 (1) | 9,047 (1) | 9,125 (1) |
| `V4CreationCrash` | 9,016 [8,922–9,063] | 9,016 [9,016–9,031] | 9,062 [9,047–9,063] |
| `V6NoFault` | 9,032 (1) | 9,031 (1) | 9,078 (1) |
| `V6ResponseLoss` | 9,047 [9,031–9,047] | 9,046 (1) | 9,063 (1) |
| `V7Compensate` | 9,062 [9,046–9,078] | 9,047 (1) | 9,078 (1) |
| `V7ReleaseLoss` | 9,094 (1) | 9,047 (1) | 9,047 (1) |

## Влияние отказов на V8

| Контроль → с отказом | Сгенерированные, × | Различные, × | Safety, % |
|---|---:|---:|---:|
| `V8NoFault` → `V8RequestLoss` | 2,00 | 2,00 | +0,18 |
| `V8NoFault` → `V8ResponseLoss` | 1,59 | 1,57 | +0,18 |
| `V8NoFault` → `V8CreationCrash` | 2,00 | 2,00 | +0,18 |
| `V8NoFault` → `V8Combined` | 10,73 | 10,48 | +0,52 |
| `V8Compensate` → `V8RefundLoss` | 1,54 | 1,52 | +0,01 |
| `V8Compensate` → `V8ReleaseLoss` | 1,32 | 1,30 | -0,17 |

## Ручная и сгенерированная модели

| Случай | Ручная, состояния | Сгенерированная, состояния | Размеченные рёбра | Общий safety | Трасса |
|---|---:|---:|---:|---|---|
| `V8NoFault` | 22/21 | 22/21 | 21 | совпал | — |
| `V3NoFault` | 22/21 | 22/21 | 21 | совпал | — |
| `V8ResponseLoss` | 35/33 | 35/33 | 34 | совпал | 28 сост., значения и метки совпали |
| `V3ResponseLoss` | 35/33 | 35/33 | 34 | совпал | 23 сост., значения и метки совпали |

## Trace Conformance

| Проверка | Модель | Ожидание | Результат | Бизнес-проверки на стенде |
|---|---|---|---|---|
| [v8-happy](evidence/conformance/reports/v8-happy.json) | `V8NoFault` | CONFORMANT | CONFORMANT | `passed` |
| [v8-f1](evidence/conformance/reports/v8-f1.json) | `V8RequestLoss` | CONFORMANT | CONFORMANT | `passed` |
| [v8-f2](evidence/conformance/reports/v8-f2.json) | `V8ResponseLoss` | CONFORMANT | CONFORMANT | `passed` |
| [v8-f2-refund](evidence/conformance/reports/v8-f2-refund.json) | `V8RefundLoss` | CONFORMANT | CONFORMANT | `passed` |
| [v8-f3-response](evidence/conformance/reports/v8-f3-response.json) | `V8ResponseCrash` | CONFORMANT | CONFORMANT | `passed` |
| [v8-f3-commit](evidence/conformance/reports/v8-f3-commit.json) | `V8CreationCrash` | CONFORMANT | CONFORMANT | `passed` |
| [v3-double-charge](evidence/conformance/reports/v3-double-charge.json) | `V3ResponseLoss` | CONFORMANT | CONFORMANT | `violated` |
| [v6-timeout](evidence/conformance/reports/v6-timeout.json) | `V6ResponseLoss` | CONFORMANT | CONFORMANT | `violated` |
| [v7-compensation](evidence/conformance/reports/v7-compensation.json) | `V7Compensate` | CONFORMANT | CONFORMANT | `violated` |
| [v2-lost-work](evidence/conformance/reports/v2-lost-work.json) | `V2RequestLoss` | CONFORMANT | CONFORMANT | `passed` |
| [v4-lost-work](evidence/conformance/reports/v4-lost-work.json) | `V4CreationCrash` | CONFORMANT | CONFORMANT | `passed` |
| [v3-vs-v8](evidence/conformance/reports/v3-vs-v8.json) | `V8ResponseLoss` | INCONSISTENT | INCONSISTENT | `violated` |
| [changed-effect](evidence/conformance/reports/changed-effect.json) | `V8NoFault` | INCONSISTENT | INCONSISTENT | `passed` |
| [changed-order](evidence/conformance/reports/changed-order.json) | `V8NoFault` | INCONSISTENT | INCONSISTENT | `passed` |
| [changed-correlation](evidence/conformance/reports/changed-correlation.json) | `V8NoFault` | INCONSISTENT | INCONSISTENT | `passed` |
| [missing-log](evidence/conformance/reports/missing-log.json) | `V8NoFault` | INCONCLUSIVE | INCONCLUSIVE | `passed` |
| [ambiguous-commit](evidence/conformance/reports/ambiguous-commit.json) | `V8CreationCrash` | INCONCLUSIVE | INCONCLUSIVE | `unavailable` |
| [incompatible-version](evidence/conformance/reports/incompatible-version.json) | `V8NoFault` | INCONCLUSIVE | INCONCLUSIVE | `unavailable` |
| [missing-map](evidence/conformance/reports/missing-map.json) | `V8NoFault` | INCONCLUSIVE | INCONCLUSIVE | `passed` |
| [search-limit](evidence/conformance/reports/search-limit.json) | `V8NoFault` | INCONCLUSIVE | INCONCLUSIVE | `passed` |
| [observation-limit](evidence/conformance/reports/observation-limit.json) | `V8NoFault` | INCONCLUSIVE | INCONCLUSIVE | `passed` |
| [variant-mismatch](evidence/conformance/reports/variant-mismatch.json) | `V8ResponseLoss` | INCONCLUSIVE | INCONCLUSIVE | `violated` |
