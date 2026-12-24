---- MODULE GeneratedF1F3 ----

EXTENDS Integers, Sequences, FiniteSets

RECURSIVE Sum_(_)
Sum_(xs_) == IF xs_ = <<>> THEN 0 ELSE Head(xs_) + Sum_(Tail(xs_))

CONSTANTS rememberDecision

empty == [key |-> "", attempt |-> 0]

grantKey == "grant:17"

requestBudget == 1

faultBudget == 0

crashBudget == 1

VARIABLES accessState, caller, pending, ack, assignments, savedKey, handler, incoming, request, reply, lost, requestsLeft, lossesLeft, crashesLeft, runningAllocator, generationAllocator, armedAllocateSeat

vars == <<accessState, caller, pending, ack, assignments, savedKey, handler, incoming, request, reply, lost, requestsLeft, lossesLeft, crashesLeft, runningAllocator, generationAllocator, armedAllocateSeat>>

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
    /\ requestsLeft = requestBudget
    /\ lossesLeft = faultBudget
    /\ crashesLeft = crashBudget
    /\ runningAllocator = TRUE
    /\ generationAllocator = 0
    /\ armedAllocateSeat = FALSE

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
    /\ requestsLeft \in 0..requestBudget
    /\ lossesLeft \in 0..faultBudget
    /\ crashesLeft \in 0..crashBudget
    /\ runningAllocator \in BOOLEAN
    /\ generationAllocator \in 0..crashBudget
    /\ armedAllocateSeat \in BOOLEAN

Step_RequestSeat ==
    /\ (caller = "ready")
    /\ (request = empty)
    /\ pending' = [key |-> grantKey, attempt |-> (pending.attempt + 1)]
    /\ request' = [key |-> grantKey, attempt |-> (pending.attempt + 1)]
    /\ caller' = "waiting"
    /\ UNCHANGED <<accessState, ack, assignments, savedKey, handler, incoming, reply, lost, requestsLeft, lossesLeft, crashesLeft, runningAllocator, generationAllocator, armedAllocateSeat>>

Step_TakeRequest ==
    /\ runningAllocator
    /\ (handler = "idle")
    /\ (request.key = grantKey)
    /\ incoming' = request
    /\ request' = empty
    /\ handler' = "received"
    /\ armedAllocateSeat' = FALSE
    /\ UNCHANGED <<accessState, caller, pending, ack, assignments, savedKey, reply, lost, requestsLeft, lossesLeft, crashesLeft, runningAllocator, generationAllocator>>

Step_AllocateSeat ==
    /\ runningAllocator
    /\ (handler = "received")
    /\ (savedKey # incoming.key)
    /\ assignments' = Append(assignments, [serial |-> (Len(assignments) + 1), seat |-> "editor-1", user |-> "mira", key |-> incoming.key])
    /\ savedKey' = (IF rememberDecision THEN incoming.key ELSE savedKey)
    /\ handler' = "committed"
    /\ armedAllocateSeat' = TRUE
    /\ UNCHANGED <<accessState, caller, pending, ack, incoming, request, reply, lost, requestsLeft, lossesLeft, crashesLeft, runningAllocator, generationAllocator>>

Step_ReplayDecision ==
    /\ runningAllocator
    /\ (handler = "received")
    /\ (savedKey = incoming.key)
    /\ handler' = "replayed"
    /\ armedAllocateSeat' = FALSE
    /\ UNCHANGED <<accessState, caller, pending, ack, assignments, savedKey, incoming, request, reply, lost, requestsLeft, lossesLeft, crashesLeft, runningAllocator, generationAllocator>>

Step_Acknowledge ==
    /\ runningAllocator
    /\ ((handler = "committed") \/ (handler = "replayed"))
    /\ (reply = empty)
    /\ reply' = incoming
    /\ handler' = "idle"
    /\ incoming' = empty
    /\ armedAllocateSeat' = FALSE
    /\ UNCHANGED <<accessState, caller, pending, ack, assignments, savedKey, request, lost, requestsLeft, lossesLeft, crashesLeft, runningAllocator, generationAllocator>>

Step_Timeout ==
    /\ (caller = "waiting")
    /\ (lost = pending)
    /\ caller' = "unknown"
    /\ lost' = empty
    /\ UNCHANGED <<accessState, pending, ack, assignments, savedKey, handler, incoming, request, reply, requestsLeft, lossesLeft, crashesLeft, runningAllocator, generationAllocator, armedAllocateSeat>>

Step_Retry ==
    /\ (caller = "unknown")
    /\ caller' = "ready"
    /\ UNCHANGED <<accessState, pending, ack, assignments, savedKey, handler, incoming, request, reply, lost, requestsLeft, lossesLeft, crashesLeft, runningAllocator, generationAllocator, armedAllocateSeat>>

Step_ReceiveAck ==
    /\ (caller = "waiting")
    /\ (reply = pending)
    /\ ack' = reply
    /\ reply' = empty
    /\ caller' = "received"
    /\ UNCHANGED <<accessState, pending, assignments, savedKey, handler, incoming, request, lost, requestsLeft, lossesLeft, crashesLeft, runningAllocator, generationAllocator, armedAllocateSeat>>

Step_ValidateAck ==
    /\ (caller = "received")
    /\ (ack = pending)
    /\ caller' = "known"
    /\ ack' = empty
    /\ UNCHANGED <<accessState, pending, assignments, savedKey, handler, incoming, request, reply, lost, requestsLeft, lossesLeft, crashesLeft, runningAllocator, generationAllocator, armedAllocateSeat>>

Step_GrantAccess ==
    /\ (caller = "known")
    /\ accessState' = "GRANTED"
    /\ caller' = "done"
    /\ UNCHANGED <<pending, ack, assignments, savedKey, handler, incoming, request, reply, lost, requestsLeft, lossesLeft, crashesLeft, runningAllocator, generationAllocator, armedAllocateSeat>>

Step_Idle ==
    /\ (accessState = "GRANTED")
    /\ UNCHANGED <<accessState, caller, pending, ack, assignments, savedKey, handler, incoming, request, reply, lost, requestsLeft, lossesLeft, crashesLeft, runningAllocator, generationAllocator, armedAllocateSeat>>

Step_DropRequestRequest ==
    /\ (caller = "ready")
    /\ (request = empty)
    /\ TRUE
    /\ (lost = empty)
    /\ (requestsLeft > 0)
    /\ pending' = [key |-> grantKey, attempt |-> (pending.attempt + 1)]
    /\ caller' = "waiting"
    /\ lost' = [key |-> grantKey, attempt |-> (pending.attempt + 1)]
    /\ requestsLeft' = (requestsLeft - 1)
    /\ UNCHANGED <<accessState, ack, assignments, savedKey, handler, incoming, request, reply, lossesLeft, crashesLeft, runningAllocator, generationAllocator, armedAllocateSeat>>

Step_CrashDecision ==
    /\ runningAllocator
    /\ armedAllocateSeat
    /\ TRUE
    /\ (lost = empty)
    /\ (crashesLeft > 0)
    /\ handler' = "idle"
    /\ incoming' = empty
    /\ runningAllocator' = FALSE
    /\ lost' = incoming
    /\ crashesLeft' = (crashesLeft - 1)
    /\ armedAllocateSeat' = FALSE
    /\ UNCHANGED <<accessState, caller, pending, ack, assignments, savedKey, request, reply, requestsLeft, lossesLeft, generationAllocator>>

Step_RestartAllocator ==
    /\ ~(runningAllocator)
    /\ runningAllocator' = TRUE
    /\ generationAllocator' = (generationAllocator + 1)
    /\ armedAllocateSeat' = FALSE
    /\ UNCHANGED <<accessState, caller, pending, ack, assignments, savedKey, handler, incoming, request, reply, lost, requestsLeft, lossesLeft, crashesLeft>>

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
    \/ Step_DropRequestRequest
    \/ Step_CrashDecision
    \/ Step_RestartAllocator

Spec == Init /\ [][Next]_vars

business == [access |-> accessState,
             assignments |-> assignments]

Check_UniqueSeat == (Cardinality({business.assignments[idx_0].seat : idx_0 \in DOMAIN business.assignments}) = Len(business.assignments))

Check_GrantBacked == ((business.access = "GRANTED") => (\E idx_1 \in DOMAIN business.assignments : business.assignments[idx_1].key = grantKey /\ business.assignments[idx_1].user = "mira" /\ business.assignments[idx_1].seat = "editor-1"))

Unreachable_RecoveredGrant == ~(((business.access = "GRANTED") /\ (Len(business.assignments) = 1) /\ (pending.attempt = 2) /\ (lossesLeft < faultBudget)))

Unreachable_Recovered == ~(((business.access = "GRANTED") /\ (requestsLeft = 0) /\ (crashesLeft = 0)))

Created == TRUE

Terminal == (business.access = "GRANTED")

Work ==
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
    \/ Step_RestartAllocator

WorkAvailable == (Created /\ ~Terminal) => ENABLED <<Work>>_vars

FairSpec ==
    /\ Spec
    /\ WF_vars(Step_RequestSeat)
    /\ WF_vars(Step_TakeRequest)
    /\ WF_vars(Step_AllocateSeat)
    /\ WF_vars(Step_ReplayDecision)
    /\ WF_vars(Step_Acknowledge)
    /\ WF_vars(Step_Timeout)
    /\ WF_vars(Step_Retry)
    /\ WF_vars(Step_ReceiveAck)
    /\ WF_vars(Step_ValidateAck)
    /\ WF_vars(Step_GrantAccess)
    /\ WF_vars(Step_RestartAllocator)

Live01 == Created ~> Terminal

====
