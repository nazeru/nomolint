# Бизнес-процесс

| Операция | Владелец | Эффект |
|---|---|---|
| CreateOrder | Order | Создаёт заказ `PENDING/reserve` с новыми `saga_id` и `order_id`. |
| ReserveStock | Inventory | Снижает доступный остаток и создаёт активный резерв на запрошенное количество. При нехватке сохраняет отрицательную квитанцию. |
| ChargePayment | Payment | Снижает баланс и добавляет строку фактического списания. При нехватке денег сохраняет отрицательную квитанцию в вариантах с идемпотентностью оплаты. |
| ConfirmOrder | Order | Меняет статус на `CONFIRMED`. При заданном отказе подтверждения открывает компенсацию. |
| RefundPayment | Payment | Возвращает средства по фактическим списаниям данной логической операции, связывая возврат с каждым компенсированным списанием. |
| ReleaseStock | Inventory | Помечает активный резерв освобождённым и возвращает количество в доступный остаток. |
| CancelOrder | Order | Фиксирует `CANCELLED` после завершения необходимых компенсирующих шагов. |

## Штатная последовательность V8

```mermaid
sequenceDiagram
    participant U as Клиент
    participant O as Order / API
    participant W as Order / worker
    participant I as Inventory
    participant P as Payment
    U->>O: POST /orders
    Note over O: Commit заказа и ReserveStock (Outbox)
    O-->>U: 202 Accepted
    W->>I: ReserveStock (operation_id, attempt_id)
    Note over I: Commit резерва и квитанции
    I-->>W: Принято
    Note over W: Commit результата, DONE и ChargePayment (Outbox)
    W->>P: ChargePayment (operation_id, attempt_id)
    Note over P: Commit списания и квитанции
    P-->>W: Принято
    Note over W: Commit результата и DONE, затем отдельный commit CONFIRMED
    U->>O: GET /orders/{order_id}
    O-->>U: CONFIRMED
```

## Отказ подтверждения и компенсация

```mermaid
sequenceDiagram
    participant O as Order / worker
    participant I as Inventory
    participant P as Payment
    Note over O,P: Резерв и списание подтверждены
    Note over O: Commit COMPENSATING/refund и команды RefundPayment
    O->>P: RefundPayment
    Note over P: Commit возврата и квитанции
    P-->>O: Принято
    Note over O: Commit результата и команды ReleaseStock
    O->>I: ReleaseStock
    Note over I: Commit освобождения и квитанции
    I-->>O: Принято
    Note over O: Commit результата, затем отдельный commit CANCELLED
```

## Состояния Saga

```mermaid
stateDiagram-v2
    state "PENDING / reserve" as Reserve
    state "PENDING / charge" as Charge
    state "PENDING / confirm" as Confirm
    state "COMPENSATING / refund" as Refund
    state "COMPENSATING / release" as Release
    state "COMPENSATING / cancel" as Cancel
    state "CONFIRMED / done" as Confirmed
    state "CANCELLED / done" as Cancelled
    [*] --> Reserve: CreateOrder
    Reserve --> Charge: резерв принят
    Reserve --> Cancel: резерв отклонён
    Charge --> Confirm: платёж принят
    Charge --> Release: платёж отклонён
    Confirm --> Confirmed: подтверждение принято
    Confirm --> Refund: подтверждение отклонено
    Refund --> Release: возврат подтверждён
    Release --> Cancel: освобождение подтверждено
    Cancel --> Cancelled: CancelOrder
    Confirmed --> [*]
    Cancelled --> [*]
```

В V8 и V9 неизвестный результат удалённого шага сохраняет текущую фазу. При отрицательной квитанции ReserveStock сразу достигается фаза `cancel`. При отрицательной квитанции ChargePayment освобождается ранее подтверждённый резерв. Отказ ConfirmOrder после двух положительных квитанций требует сначала RefundPayment, затем ReleaseStock. В V9 worker проверяет квитанцию `GET /operations/{operation_id}` перед новой отправкой. Квитанция `null` допускает повторную доставку с тем же `operation_id`. Недоступность lookup сохраняет фазу до следующего обхода.
