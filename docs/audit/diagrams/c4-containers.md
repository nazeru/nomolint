# C4 · контейнеры

```mermaid
C4Container
  Person(client, "Клиент / оператор", "Запускает оформление заказа")
  System_Ext(bench, "Контроллер эксперимента", "pytest или оператор Compose: запуск, seed, рестарт")
  System_Ext(plan, "JSON сценария", "Политика и occurrence плана отказов")
  System_Ext(logs, "Сбор журналов", "stdout и stderr в файлы теста или Compose logs")
  System_Boundary(system, "Экспериментальный стенд Saga") {
    Container(order, "Order", "FastAPI + Uvicorn", "Saga, Outbox и polling; в V1 BackgroundTasks")
    Container(inventory, "Inventory", "FastAPI + Uvicorn", "Резервирование, освобождение и квитанции")
    Container(payment, "Payment", "FastAPI + Uvicorn", "Списание, возврат и квитанции")
    Container(observer, "Observer", "Python CLI / pytest", "Последовательно собирает локальные снимки по HTTP")
    ContainerDb(orderDb, "БД Order", "SQLite", "orders, outbox и локальный fault-control файл")
    ContainerDb(inventoryDb, "БД Inventory", "SQLite", "stock, reservations, receipts и локальный fault-control файл")
    ContainerDb(paymentDb, "БД Payment", "SQLite", "accounts, charges, refunds, receipts и локальный fault-control файл")
  }
  Rel(client, order, "Создаёт и читает заказ", "HTTP")
  Rel(bench, observer, "Проверяет состояние")
  Rel(bench, order, "Запуск, рестарт и POST /orders", "HTTP / process")
  Rel(bench, inventory, "Запуск, рестарт и seed", "HTTP / process")
  Rel(bench, payment, "Запуск, рестарт и seed", "HTTP / process")
  Rel(order, inventory, "Reserve, Release и lookup V9", "HTTP")
  Rel(order, payment, "Charge, Refund и lookup V9", "HTTP")
  Rel(order, orderDb, "Только локальные записи", "SQLite")
  Rel(inventory, inventoryDb, "Только локальные записи", "SQLite")
  Rel(payment, paymentDb, "Только локальные записи", "SQLite")
  Rel(observer, order, "GET /state", "HTTP")
  Rel(observer, inventory, "GET /state", "HTTP")
  Rel(observer, payment, "GET /state", "HTTP")
  Rel(order, plan, "Загружает план для Trial.point")
  Rel(inventory, plan, "Загружает план для Trial.point")
  Rel(payment, plan, "Загружает план для Trial.point")
  Rel(order, logs, "Семантические события")
  Rel(inventory, logs, "Семантические события")
  Rel(payment, logs, "Семантические события")
  Rel(bench, logs, "Читает трассы")
```

Контрольный файл у каждого сервиса физически отделён от его бизнес-БД. [Проверка изоляции и конфигурации](../architecture.md)

