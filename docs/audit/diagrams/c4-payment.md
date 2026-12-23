# C4 · компоненты Payment

```mermaid
C4Component
  Container_Ext(client, "Order / тест / Observer", "HTTP")
  ContainerDb_Ext(mainDb, "payment.sqlite3", "SQLite")
  ContainerDb_Ext(controlDb, "fault-control.sqlite3", "SQLite")
  Container_Boundary(service, "Payment · Uvicorn") {
    Component(api, "FastAPI handlers", "HTTP", "Seed, state, payments, health")
    Component(receiver, "Remote receiver", "HTTP", "POST commands, GET operations, validation")
    Component(repo, "Payment.apply / snapshot", "Repository", "Управляет SQL-gate; в V3 Charge обходит receipts")
    Component(domain, "charge / refund", "Domain logic", "Проверяет баланс и компенсирует открытые charges")
    Component(receipts, "Receipts", "SQL", "Payload check, replay и INSERT")
    Component(trial, "Trial", "SQLite transactions", "BEGIN IMMEDIATE, commit, rollback, snapshots")
    Component(response, "send_outcome", "ASGI", "Correlation, response, drop и delay")
    Component(faults, "FaultInjector / tracing", "Trial.point / log", "Счётчики и stdout")
  }
  Rel(client, api, "Снимки и seed", "HTTP")
  Rel(client, receiver, "Команды и lookup", "HTTP")
  Rel(api, repo, "Seed / reads")
  Rel(receiver, repo, "apply / receipt")
  Rel(repo, trial, "Открывает локальные группы")
  Rel(repo, domain, "Доменный SQL в той же Connection")
  Rel(repo, receipts, "Дедупликация (кроме Charge V3) и lookup")
  Rel(domain, mainDb, "Использует Connection группы")
  Rel(receipts, mainDb, "Читает и пишет квитанции")
  Rel(trial, mainDb, "Границы SQLite")
  Rel(receiver, response, "Передаёт Outcome")
  Rel(response, client, "Отвечает при доступном канале", "HTTP")
  Rel(receiver, faults, "Receive и fresh commit")
  Rel(response, faults, "Response hooks")
  Rel(trial, faults, "Транзакционные границы")
  Rel(repo, faults, "Эффект до commit")
  Rel(faults, controlDb, "Устойчивые счётчики")
```

Order управляет retry и восстановлением. Payment хранит отдельную строку для каждого фактического списания и возврата. [api.py](../../../services/payment/api.py#L12-L43), [receiver.py](../../../common/receiver.py#L17-L63), [repository.py](../../../services/payment/repository.py#L56-L123)

