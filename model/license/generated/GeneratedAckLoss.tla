---- MODULE GeneratedAckLoss ----

EXTENDS Integers, Sequences, FiniteSets

RECURSIVE Sum_(_)
Sum_(xs_) == IF xs_ = <<>> THEN 0 ELSE Head(xs_) + Sum_(Tail(xs_))

CONSTANTS rememberDecision

empty == [key |-> "", attempt |-> 0]

grantKey == "grant:17"

requestBudget == 0

requestsLeft == 0

faultBudget == 1

crashBudget == 0

crashesLeft == 0

VARIABLES accessState, caller, pending, ack, assignments, savedKey, handler, incoming, request, reply, lost, lossesLeft

vars == <<accessState, caller, pending, ack, assignments, savedKey, handler, incoming, request, reply, lost, lossesLeft>>

Init ==
    /\ accessState = "REQUESTED"
    /\ caller = "ready"
    /\ pending = empty
    /\ ack = empty
    /\ assignments = <<>>
    /\ savedKey = ""
    /\ handler = "idle"
    /\ incoming = empty
    /\ request = empty
    /\ reply = empty
    /\ lost = empty
    /\ lossesLeft = faultBudget

TypeOK ==
    /\ accessState \in {"REQUESTED", "GRANTED"}
    /\ caller \in {"ready", "waiting", "received", "known", "unknown", "done"}
    /\ pending \in [key : {"", "grant:17"}, attempt : Int]
    /\ ack \in [key : {"", "grant:17"}, attempt : Int]
    /\ assignments \in Seq([serial : Int, seat : {"editor-1"}, user : {"mira"}, key : {"", "grant:17"}])
    /\ savedKey \in {"", "grant:17"}
    /\ handler \in {"idle", "received", "committed", "replayed"}
    /\ incoming \in [key : {"", "grant:17"}, attempt : Int]
    /\ request \in [key : {"", "grant:17"}, attempt : Int]
    /\ reply \in [key : {"", "grant:17"}, attempt : Int]
    /\ lost \in [key : {"", "grant:17"}, attempt : Int]
    /\ lossesLeft \in 0..faultBudget

Step_RequestSeat ==
    /\ (caller = "ready")
    /\ (request = empty)
    /\ pending' = [key |-> grantKey, attempt |-> (pending.attempt + 1)]
    /\ request' = [key |-> grantKey, attempt |-> (pending.attempt + 1)]
    /\ caller' = "waiting"
    /\ UNCHANGED <<accessState, ack, assignments, savedKey, handler, incoming, reply, lost, lossesLeft>>

Step_TakeRequest ==
    /\ (handler = "idle")
    /\ (request.key = grantKey)
    /\ incoming' = request
    /\ request' = empty
    /\ handler' = "received"
    /\ UNCHANGED <<accessState, caller, pending, ack, assignments, savedKey, reply, lost, lossesLeft>>

Step_AllocateSeat ==
    /\ (handler = "received")
    /\ (savedKey # incoming.key)
    /\ assignments' = Append(assignments, [serial |-> (Len(assignments) + 1), seat |-> "editor-1", user |-> "mira", key |-> incoming.key])
    /\ savedKey' = (IF rememberDecision THEN incoming.key ELSE savedKey)
    /\ handler' = "committed"
    /\ UNCHANGED <<accessState, caller, pending, ack, incoming, request, reply, lost, lossesLeft>>

Step_ReplayDecision ==
    /\ (handler = "received")
    /\ (savedKey = incoming.key)
    /\ handler' = "replayed"
    /\ UNCHANGED <<accessState, caller, pending, ack, assignments, savedKey, incoming, request, reply, lost, lossesLeft>>

Step_Acknowledge ==
    /\ ((handler = "committed") \/ (handler = "replayed"))
    /\ (reply = empty)
    /\ reply' = incoming
    /\ handler' = "idle"
    /\ incoming' = empty
    /\ UNCHANGED <<accessState, caller, pending, ack, assignments, savedKey, request, lost, lossesLeft>>

Step_Timeout ==
    /\ (caller = "waiting")
    /\ (lost = pending)
    /\ caller' = "unknown"
    /\ lost' = empty
    /\ UNCHANGED <<accessState, pending, ack, assignments, savedKey, handler, incoming, request, reply, lossesLeft>>

Step_Retry ==
    /\ (caller = "unknown")
    /\ caller' = "ready"
    /\ UNCHANGED <<accessState, pending, ack, assignments, savedKey, handler, incoming, request, reply, lost, lossesLeft>>

Step_ReceiveAck ==
    /\ (caller = "waiting")
    /\ (reply = pending)
    /\ ack' = reply
    /\ reply' = empty
    /\ caller' = "received"
    /\ UNCHANGED <<accessState, pending, assignments, savedKey, handler, incoming, request, lost, lossesLeft>>

Step_ValidateAck ==
    /\ (caller = "received")
    /\ (ack = pending)
    /\ caller' = "known"
    /\ ack' = empty
    /\ UNCHANGED <<accessState, pending, assignments, savedKey, handler, incoming, request, reply, lost, lossesLeft>>

Step_GrantAccess ==
    /\ (caller = "known")
    /\ accessState' = "GRANTED"
    /\ caller' = "done"
    /\ UNCHANGED <<pending, ack, assignments, savedKey, handler, incoming, request, reply, lost, lossesLeft>>

Step_Idle ==
    /\ (accessState = "GRANTED")
    /\ UNCHANGED <<accessState, caller, pending, ack, assignments, savedKey, handler, incoming, request, reply, lost, lossesLeft>>

Step_DropAfterAllocateSeat ==
    /\ ((handler = "committed") \/ (handler = "replayed"))
    /\ (reply = empty)
    /\ (handler = "committed")
    /\ TRUE
    /\ (lost = empty)
    /\ (lossesLeft > 0)
    /\ handler' = "idle"
    /\ incoming' = empty
    /\ lost' = incoming
    /\ lossesLeft' = (lossesLeft - 1)
    /\ UNCHANGED <<accessState, caller, pending, ack, assignments, savedKey, request, reply>>

Next ==
    \/ Step_RequestSeat
    \/ Step_TakeRequest
    \/ Step_AllocateSeat
    \/ Step_ReplayDecision
    \/ Step_Acknowledge
    \/ Step_Timeout
    \/ Step_Retry
    \/ Step_ReceiveAck
    \/ Step_ValidateAck
    \/ Step_GrantAccess
    \/ Step_Idle
    \/ Step_DropAfterAllocateSeat

Spec == Init /\ [][Next]_vars

business == [access |-> accessState,
             assignments |-> assignments]

Check_UniqueSeat == (Cardinality({business.assignments[idx_0].seat : idx_0 \in DOMAIN business.assignments}) = Len(business.assignments))

Check_GrantBacked == ((business.access = "GRANTED") => (\E idx_1 \in DOMAIN business.assignments : business.assignments[idx_1].key = grantKey /\ business.assignments[idx_1].user = "mira" /\ business.assignments[idx_1].seat = "editor-1"))

Unreachable_RecoveredGrant == ~(((business.access = "GRANTED") /\ (Len(business.assignments) = 1) /\ (pending.attempt = 2) /\ (lossesLeft < faultBudget)))

====
