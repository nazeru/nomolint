-------------------------- MODULE OrderBusinessModel --------------------------
EXTENDS OrderBusiness

ModelOrders == {"normal", "reject", "noStock", "noFunds"}
ModelProducts == {"book", "pen"}
ModelAccounts == {"alice", "bob"}

ModelRequest ==
    [o \in ModelOrders |->
        CASE o = "normal" ->
                [sku |-> "book", quantity |-> 2, account |-> "alice",
                 amount |-> 3, rejectConfirmation |-> FALSE]
          [] o = "reject" ->
                [sku |-> "book", quantity |-> 1, account |-> "alice",
                 amount |-> 2, rejectConfirmation |-> TRUE]
          [] o = "noStock" ->
                [sku |-> "pen", quantity |-> 2, account |-> "alice",
                 amount |-> 1, rejectConfirmation |-> FALSE]
          [] o = "noFunds" ->
                [sku |-> "pen", quantity |-> 1, account |-> "bob",
                 amount |-> 1, rejectConfirmation |-> FALSE]]

ModelInitialStock == [sku \in ModelProducts |-> IF sku = "book" THEN 3 ELSE 1]
ModelInitialBalance == [account \in ModelAccounts |-> IF account = "alice" THEN 4 ELSE 0]

=============================================================================
