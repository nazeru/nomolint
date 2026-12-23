------------------------ MODULE OrderBusinessScenarios ------------------------
EXTENDS OrderBusiness

CONSTANT Scenario

ASSUME Scenario \in {"Happy", "NoStock", "NoFunds", "Compensate"}

ScenarioOrders == {"order"}
ScenarioProducts == {"book"}
ScenarioAccounts == {"alice"}

ScenarioRequest ==
    [o \in ScenarioOrders |->
        [sku |-> "book", quantity |-> 2, account |-> "alice", amount |-> 1000,
         rejectConfirmation |-> (Scenario = "Compensate")]]

ScenarioInitialStock ==
    [sku \in ScenarioProducts |-> IF Scenario = "NoStock" THEN 1 ELSE 10]

ScenarioInitialBalance ==
    [account \in ScenarioAccounts |-> IF Scenario = "NoFunds" THEN 500 ELSE 10000]

ExpectedOutcome ==
    CASE Scenario = "Happy" ->
            /\ phase["order"] = "CONFIRMED"
            /\ reserved = {"order"}
            /\ charges["order"] = 1
            /\ refunds["order"] = 0
            /\ stock["book"] = 8
            /\ balance["alice"] = 9000
      [] OTHER ->
            /\ phase["order"] = "CANCELLED"
            /\ reserved = {}
            /\ charges["order"] = IF Scenario = "Compensate" THEN 1 ELSE 0
            /\ refunds["order"] = IF Scenario = "Compensate" THEN 1 ELSE 0
            /\ stock = ScenarioInitialStock
            /\ balance = ScenarioInitialBalance

ExpectedTerminalOutcome == phase["order"] \in Terminal => ExpectedOutcome

\* A TLC counterexample to this predicate is a reachability witness.
OutcomeUnreachable == ~ExpectedOutcome

=============================================================================
