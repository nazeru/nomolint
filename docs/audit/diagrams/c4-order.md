# C4 · компоненты Order

```mermaid
C4Component
  Container_Ext(client, "Клиент / тест / наблюдатель", "HTTP")
  Container_Ext(remote, "Inventory и Payment", "HTTP")
  ContainerDb_Ext(mainDb, "order.sqlite3", "SQLite")
  ContainerDb_Ext(controlDb, "fault-control.sqlite3", "SQLite")
  Container_Boundary(order, "Order · Uvicorn") {
    Component(api, "HTTP handlers и lifespan", "FastAPI", "Create, get, state, health, startup")
    Component(worker, "Recovery / direct", "asyncio", "Polling Outbox или фаз; в V1 задача отдельного заказа")
    Component(saga, "Saga.advance / settle / confirm", "Python", "Оркестрация, retry, компенсации")
    Component(orders, "Orders", "Repository", "Create, фазовые guards, накопление dispatches")
    Component(outbox, "Outbox", "SQL", "persist, pending, mark")
    Component(transport, "Transport", "AsyncClient", "POST, lookup, correlation, сетевой retry инициируется Saga")
    Component(trial, "Trial", "SQLite transactions", "BEGIN IMMEDIATE, commit, rollback, snapshots")
    Component(faults, "FaultInjector / tracing", "Trial.point / log", "Локальные occurrence и JSON stdout")
  }
  Rel(client, api, "Create и чтение состояния", "HTTP")
  Rel(api, worker, "Создаёт задачу согласно политике")
  Rel(api, orders, "Читает и создаёт заказ")
  Rel(worker, orders, "Читает фазу V1 / V9")
  Rel(worker, outbox, "Читает pending")
  Rel(worker, saga, "Вызывает advance")
  Rel(saga, orders, "Готовит dispatch и фиксирует решение")
  Rel(saga, transport, "Пытается доставить команду или прочитать квитанцию")
  Rel(orders, outbox, "Меняет метки и записывает намерения")
  Rel(orders, trial, "Локальные транзакции и чтение")
  Rel(outbox, trial, "Пишет через Connection владельца; читает pending")
  Rel(trial, mainDb, "Локальный SQL")
  Rel(transport, remote, "Команды и lookup", "HTTP")
  Rel(trial, faults, "Границы SQL и tracing")
  Rel(api, faults, "Получение Create и ответ")
  Rel(worker, faults, "Возобновление")
  Rel(saga, faults, "Retry и компенсация")
  Rel(outbox, faults, "Intent и before_done")
  Rel(transport, faults, "Send, correlation, failure")
  Rel(faults, controlDb, "Коммитит счётчики отдельно")
```

Контроль повтора команды по payload выполняют получатели. Order создаёт новый ID Saga при каждом Create. [api.py](../../../services/order/api.py#L22-L65), [saga.py](../../../services/order/saga.py#L14-L86), [recovery.py](../../../services/order/recovery.py#L9-L28)

