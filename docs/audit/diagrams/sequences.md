# Диаграммы последовательностей

Стрелка связывает семантические точки HTTP send и receive; журнал `response_sending` означает попытку передачи ASGI. Стрелка к SQLite начинает локальную транзакцию, обратная стрелка означает завершившийся SQLite commit. `.rollback` журналируется для перехваченных исключений в живом процессе. `os._exit` оставляет откат незакоммиченных записей SQLite после открытия БД. Причинный порядок между сервисами сверяется по идентификаторам и границам кода.

- [Штатная Saga](sequence-01-happy.md)
- [Отказ резервирования](sequence-02-reserve-rejected.md)
- [Отказ списания](sequence-03-charge-rejected.md)
- [Две компенсации](sequence-04-both-compensations.md)
- [Потеря запроса](sequence-05-request-loss.md)
- [Потеря ответа после удалённого commit](sequence-06-response-loss.md)
- [Повтор без идемпотентности Charge](sequence-07-repeat-no-idempotency.md)
- [Повтор с идемпотентностью Charge](sequence-08-repeat-idempotent.md)
- [Crash после локального commit до первого POST](sequence-09-crash-after-local-commit.md)
- [Crash между бизнес-записью и Outbox](sequence-10-crash-between-order-outbox.md)
- [Восстановление через Outbox после рестарта](sequence-11-recovery-outbox.md)
- [Восстановление без Outbox](sequence-12-recovery-without-outbox.md)
