"""Normalize the single-Saga, fresh-database order bench capture format."""
from collections import defaultdict
from dataclasses import asdict
from hashlib import sha256

from observer.invariants import evaluate

from .conformance import STATE_SAMPLE, Observation, Trace, decode_json, read_json
from .ir import require


SERVICES = ("inventory", "order", "payment")
REMOTE = {"reserve": "inventory", "charge": "payment", "refund": "payment", "release": "inventory"}
IDS = ("saga_id", "order_id", "operation_id", "attempt_id", "request_id", "response_id")
HIDDEN = ("LearnResponse", "DiscardOldResponse", "DiscardOldTimeout", "EmptyPoll", "TerminalIdle")
ORDER_COMMITS = {
    "order.create.commit": ("CreateOrder", "CreateWithoutIntent"),
    "outbox.intent.commit": ("PersistIntent",),
    "order.dispatch.commit": ("PrepareDispatch",),
    "order.reserve.result.commit": ("SettleResult", "RejectReserve"),
    "order.charge.result.commit": ("SettleResult", "RejectCharge"),
    "order.refund.result.commit": ("SettleRefund",),
    "order.release.result.commit": ("SettleRelease",),
    "order.confirm.commit": ("ConfirmOrder",),
    "order.confirm.reject.commit": ("RejectConfirmation",),
    "order.cancel.commit": ("CancelOrder",),
}
FAULTS = {
    ("drop_request", "order.inventory.send"): ("DropRequestReserveFirst",),
    ("drop_request", "order.payment.send"): ("DropRequestChargeFirst",),
    ("drop_response", "payment.charge.commit"): ("DropAfterCommitCharge",),
    ("drop_response", "payment.refund.commit"): ("DropAfterCommitRefund",),
    ("drop_response", "inventory.release.commit"): ("DropAfterCommitRelease",),
    ("crash", "order.create.commit.after_commit"): ("CrashAfterCreation",),
    ("crash", "order.create.between_order_and_outbox"): ("CrashBetweenCommits",),
    ("crash", "order.payment.response"): ("CrashChargeResponse",),
    ("crash", "payment.charge.commit"): ("CrashPaymentCommit",),
}


def step_of(event):
    return (event.get("operation_id") or "").rpartition(":")[2]


def operation_key(step):
    return f"saga-1:{step}"


def context(event):
    return tuple(event.get(key) for key in IDS[:-1])


def effects(event, targets):
    values = event["effects"]
    return {target: values[key] for key, target in targets.items() if key in values}


def event_rows(path, service):
    for line, raw in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        if not raw.strip():
            continue
        ref = f"{path.name}:{line}"
        try:
            row = decode_json(raw)
            require(isinstance(row, dict) and row["service"] == service
                    and all(isinstance(row.get(key), str) and row[key]
                            for key in ("action_id", "event", "process_id", "scenario", "variant"))
                    and all(key in row and (row[key] is None or isinstance(row[key], str)) for key in IDS)
                    and isinstance(row["effects"], dict), "invalid bench event")
            owner = row["action_id"].split(".", 1)[0]
            require(owner == service or (owner, service) == ("outbox", "order"),
                    "action belongs to a different service")
        except (ValueError, KeyError, TypeError) as error:
            raise ValueError(f"{ref}: {error}") from error
        yield {"ref": ref, **{key: row[key] for key in (
            "service", "process_id", "action_id", "event", *IDS, "effects", "scenario", "variant")}}


class Capture:
    def __init__(self, directory):
        manifest_path = directory / "observations.json"
        self.manifest = read_json(manifest_path)
        require(self.manifest.get("capture_version") == 1, "unsupported order capture version")
        self.scenario = self.manifest["scenario"]
        self.missing = []
        self.ambiguities = []
        self.contradictions = []
        self.rows = {}
        self.parents = {}
        self.groups = {}
        self.observations = {}
        self.auxiliary = []
        self.attempts = {}
        self.epochs = {}
        self.identity = {}
        self.faults = []
        self.hashes = {manifest_path.name: sha256(manifest_path.read_bytes()).hexdigest()}
        for service in SERVICES:
            path = directory / f"{service}.jsonl"
            if not path.is_file():
                self.missing.append(f"Missing service log {path.name}.")
                continue
            self.hashes[path.name] = sha256(path.read_bytes()).hexdigest()
            previous = None
            process = None
            epoch = 0
            for event in event_rows(path, service):
                ref = event["ref"]
                require((event["scenario"], event["variant"]) ==
                        (self.scenario["scenario"], self.scenario["variant"]),
                        f"{ref}: log variant or scenario differs from capture manifest")
                pid = event["process_id"]
                if process != pid:
                    epoch += 1
                    expected = "process_started" if epoch == 1 else "process_restarted"
                    if (pid in self.epochs or event["event"] != expected
                            or event["action_id"] != f"{service}.process.start"
                            or event["effects"].get("start") != epoch):
                        self.missing.append(f"{ref}: process generation is missing or inconsistent.")
                    if previous and not (
                        self.rows[previous]["event"] == "fault_triggered"
                        and self.rows[previous]["effects"].get("type") == "crash"
                    ):
                        self.missing.append(f"{ref}: no observed stop for the previous process.")
                    self.epochs[pid] = epoch - 1
                    process = pid
                self.rows[ref] = event
                self.parents[ref] = {previous} if previous else set()
                previous = ref
            if previous is None:
                self.missing.append(f"Empty service log {path.name}.")
        sagas = {row["saga_id"] for row in self.rows.values() if row["saga_id"]}
        require(len(sagas) == 1, "capture must contain exactly one Saga in isolated databases")
        self.saga = sagas.pop()
        order_ids = {row["order_id"] for row in self.rows.values() if row["saga_id"] == self.saga}
        require(len(order_ids) == 1 and None not in order_ids, "capture has inconsistent order identities")
        self.order = order_ids.pop()

    def problem(self, issue, *events):
        self.contradictions.append({"issue": issue, "events": [row["ref"] for row in events]})

    def observe(self, row, actions, values=None, *, allow_absent=False):
        ref = row["ref"]
        self.groups[ref] = ref
        self.observations[ref] = Observation(
            id=ref, action_id=row["action_id"], actions=["Step_" + name for name in actions],
            allow_absent_actions=allow_absent, values=values or {}, events=[row],
        )

    def attach(self, ref, row):
        self.groups[row["ref"]] = ref
        self.observations[ref].events.append(row)

    def communication(self):
        sends, receives, replies, deliveries = {}, {}, {}, {}
        commits, settlements = {}, []
        for row in self.rows.values():
            event, action = row["event"], row["action_id"]
            step = step_of(row)
            if row["saga_id"] and row["operation_id"] != f"{self.saga}:{step}":
                self.problem("operation_id does not belong to Saga", row)
            if not row["saga_id"] or step not in REMOTE:
                continue
            if event in {"request_sending", "request_received", "response_sending", "response_received"}:
                service = REMOTE[step]
                sender, receiver = f"order.{service}", f"{service}.{step}"
                expected, index, key = {
                    "request_sending": (f"{sender}.send", sends, "request_id"),
                    "request_received": (f"{receiver}.receive", receives, "request_id"),
                    "response_sending": (f"{receiver}.response", replies, "response_id"),
                    "response_received": (f"{sender}.response", deliveries, "response_id"),
                }[event]
                if action != expected:
                    self.missing.append(f"{row['ref']}: unsupported transport action {action}.")
                    continue
                if not row[key] or not row["request_id"] or not row["attempt_id"]:
                    self.missing.append(f"{row['ref']}: incomplete message correlation.")
                    continue
                if row[key] in index:
                    self.problem(f"duplicate {event} identity", index[row[key]], row)
                index[row[key]] = row
            if row["request_id"] and row["attempt_id"]:
                for key in (("request", row["request_id"]), ("attempt", row["attempt_id"])):
                    prior = self.identity.setdefault(key, row)
                    if context(prior) != context(row):
                        self.problem("request/attempt correlation was changed", prior, row)
            if event == "transaction_committed" and action == "order.dispatch.commit":
                self.attempts[context(row)] = row
            if event == "transaction_committed" and action == f"{REMOTE[step]}.{step}.commit":
                prior = commits.setdefault(context(row), row)
                if prior is not row:
                    self.problem("remote attempt has multiple transaction outcomes", prior, row)
            if event == "transaction_committed" and action == f"order.{step}.result.commit":
                settlements.append(row)
        replies_by_request = {}
        for row in replies.values():
            prior = replies_by_request.setdefault(row["request_id"], row)
            if prior is not row:
                self.problem("multiple responses for one transport request", prior, row)
        for receiver, sender in ((receives, sends), (deliveries, replies)):
            for key, row in receiver.items():
                prior = sender.get(key)
                if not prior:
                    other = (replies_by_request.get(row["request_id"]) if receiver is deliveries
                             else next((send for send in sends.values()
                                        if send["attempt_id"] == row["attempt_id"]), None))
                    if other:
                        self.problem("message correlation does not match sender", other, row)
                    else:
                        self.missing.append(f"{row['ref']}: no matching sender in capture.")
                else:
                    self.parents[row["ref"]].add(prior["ref"])
                    if context(prior) != context(row):
                        self.problem("sender and receiver disagree on message correlation", prior, row)
        for request, row in replies_by_request.items():
            if request not in receives:
                self.missing.append(f"{row['ref']}: response has no received request.")
            else:
                self.parents[row["ref"]].add(receives[request]["ref"])
            if context(row) not in commits:
                self.missing.append(f"{row['ref']}: response has no logged handler commit.")
        for row in settlements:
            response = row["response_id"]
            if response and response not in deliveries:
                self.missing.append(f"{row['ref']}: settlement has no logged response delivery.")

    def exchange(self, row, path):
        step = step_of(row)
        attempt = self.attempts.get(context(row))
        if not attempt:
            self.missing.append(f"{row['ref']}: missing durable dispatch record for this attempt.")
            return {}
        number = attempt["effects"].get("dispatches")
        if type(number) is not int or number <= 0:
            self.missing.append(f"{attempt['ref']}: missing/invalid dispatch number.")
            return {}
        values = {f"{path}.operationId": operation_key(step), f"{path}.attempt": number}
        if self.model_order_restart:
            values[f"{path}.generation"] = self.epochs[attempt["process_id"]]
        return values

    def commit(self, row, inferred=False):
        action = row["action_id"]
        step = step_of(row)
        fields = row["effects"]
        if action in ORDER_COMMITS:
            values = effects(row, {"status": "after.status", "phase": "after.phase",
                                   "dispatches": "after.dispatches", "reason": "after.reason"})
            if values.get("after.reason", "") is None:
                values["after.reason"] = "None"
            if action == "outbox.intent.commit":
                values = effects(row, {"status": "after.reserveIntent", "step": "after.phase"})
            outbox = fields.get("outbox_status")
            if outbox is not None and step in REMOTE:
                values[f"after.{step}Intent"] = outbox
            if action == "order.dispatch.commit":
                values.update(self.exchange(row, "after.attempt"))
            if action.endswith(".result.commit") and step in REMOTE:
                values.update(self.exchange(row, "before.attempt"))
            if not inferred:
                required = ({"dispatches"} if action == "order.dispatch.commit" else
                            {"status", "step"} if action == "outbox.intent.commit" else {"status", "phase"})
                if required - fields.keys():
                    self.missing.append(f"{row['ref']}: incomplete order commit payload.")
            self.observe(row, ORDER_COMMITS[action], values)
        elif step in REMOTE and action == f"{REMOTE[step]}.{step}.commit":
            values = self.exchange(row, f"before.{step}Exchange")
            replay = fields.get("deduplicated") is True
            if not replay and (type(fields.get("accepted")) is not bool or type(fields.get("receipt")) is not bool):
                self.missing.append(f"{row['ref']}: missing committed handler outcome.")
            if type(fields.get("accepted")) is bool:
                values[f"after.{step}Outcome"] = "Accepted" if fields["accepted"] else "Rejected"
            values.update(effects(row, {
                "balance": "after.balance", "available": "after.stock",
                **({"effect_id": "after.charges.last.effectId", "account_id": "after.charges.last.account",
                    "amount": "after.charges.last.amount"} if step == "charge" else {}),
                **({"sku": "after.reservation.sku", "quantity": "after.reservation.quantity"}
                   if step in ("reserve", "release") else {}),
            }))
            if "receipt" in fields:
                if outcome := values.get(f"after.{step}Outcome"):
                    values[f"after.{step}Receipt"] = outcome if fields["receipt"] else "None"
            if "reservation_status" in fields:
                values["after.releaseOperationId"] = {
                    "ACTIVE": "", "RELEASED": operation_key("release"),
                }.get(fields["reservation_status"], fields["reservation_status"])
            if step == "refund":
                # The first refund commit in this profile creates the entire refund batch.
                values.update(effects(row, {"refund_ids": "after.refunds.each_effectId",
                                           "charge_effect_ids": "after.refunds.each_chargeEffectId",
                                           "amount": "after.refunds.sum_amount"}))
            self.observe(row, (("Replay" if replay else "Commit") + step.title(),), values)
        else:
            self.missing.append(f"{row['ref']}: unsupported commit {action}.")
        if inferred:
            self.ambiguities.append(f"{row['ref']}: after_commit hook proves commit before logging. "
                                    "The commit payload itself was unavailable.")

    def project(self, model_order_restart):
        self.model_order_restart = model_order_restart
        self.communication()
        pending = {}
        staging = defaultdict(list)
        dispatch = {}
        selections = {}
        for ref, row in list(self.rows.items()):
            action, event, fields = row["action_id"], row["event"], row["effects"]
            step = step_of(row)
            service = row["service"]
            related = row["saga_id"] == self.saga
            tx = (row["process_id"], context(row), action)
            if event == "process_restarted":
                self.observe(row, ("Restart" + service.title(),), allow_absent=True)
            elif event == "fault_triggered":
                kind = fields.get("type")
                self.faults.append((action, fields.get("occurrence"), kind))
                if actions := FAULTS.get((kind, action)):
                    values = {}
                    if kind == "drop_request":
                        values = self.exchange(row, "before.attempt")
                    if kind == "drop_response":
                        values = self.exchange(row, f"before.{step}Exchange")
                    if action == "order.create.commit.after_commit":
                        commit = {**row, "ref": ref + "#commit", "action_id": action.removesuffix(".after_commit"),
                                  "event": "commit_proven_by_hook", "effects": {}, "derivedFrom": ref}
                        key = (row["process_id"], context(row), commit["action_id"])
                        if key in pending:
                            self.parents[commit["ref"]] = self.parents[ref]
                            self.parents[ref] = {commit["ref"]}
                            self.commit(commit, inferred=True)
                            self.attach(commit["ref"], pending.pop(key))
                            self.attach_staged(commit["ref"], staging.pop(key, []))
                        else:
                            self.missing.append(f"{ref}: after_commit hook has no transaction start.")
                    self.observe(row, actions, values, allow_absent=True)
                    if kind == "drop_request" and context(row) in dispatch:
                        self.attach(ref, dispatch.pop(context(row)))
                else:
                    self.missing.append(f"{ref}: fault outside the order IR observation profile ({kind}, {action}).")
            elif related and event == "transaction_started" and action.endswith(".begin"):
                key = (tx[0], tx[1], action.removesuffix(".begin"))
                if key in pending:
                    self.missing.append(f"{ref}: ambiguous transaction start.")
                pending[key] = row
            elif related and event in {"transaction_committed", "transaction_rolled_back"}:
                key = tx if event == "transaction_committed" else (tx[0], tx[1], action.removesuffix(".rollback"))
                begin = pending.pop(key, None)
                if not begin:
                    self.missing.append(f"{ref}: missing transaction start.")
                if event == "transaction_committed":
                    self.commit(row)
                    if ref in self.observations:
                        self.attach_staged(ref, staging.pop(key, []))
                else:
                    staging.pop(key, None)
            elif related and event in {"effect_written", "intent_written"}:
                if event == "intent_written" and action == "outbox.intent.persist":
                    parents = [key for key in pending if key[0] == row["process_id"]]
                elif step in REMOTE and action == f"{REMOTE[step]}.{step}.effect":
                    parents = [(tx[0], tx[1], action.removesuffix(".effect") + ".commit")]
                else:
                    parents = []
                if len(parents) == 1 and parents[0] in pending:
                    staging[parents[0]].append(row)
                else:
                    self.missing.append(f"{ref}: staged write has no unambiguous transaction.")
            elif related and event == "request_sending" and step in REMOTE:
                self.observe(row, ("SendRequest",), self.exchange(row, "before.attempt"))
                if staged := dispatch.pop(context(row), None):
                    self.attach(ref, staged)
            elif related and event == "request_received" and step in REMOTE:
                self.observe(row, ("Receive" + step.title(),), self.exchange(row, f"after.{step}Exchange"))
            elif related and event == "response_sending" and step in REMOTE:
                if fields.get("known") is not True:
                    self.missing.append(f"{ref}: command response has no known outcome.")
                self.observe(row, ("Send" + step.title() + "Response",),
                             self.exchange(row, "after.response.exchange"))
            elif related and event == "response_received" and step in REMOTE:
                if fields.get("status") != 200:
                    self.missing.append(f"{ref}: unsupported transport response status.")
                self.observe(row, ("DeliverResponse",), self.exchange(row, "after.raw.exchange"))
            elif related and event == "result_unknown" and action.endswith(".timeout") and step in REMOTE:
                self.observe(row, ("Timeout",), self.exchange(row, "before.attempt"))
            elif related and event == "timeout_assumed_failed":
                self.observe(row, ("AssumeFailure",), self.exchange(row, "before.attempt"))
            elif related and event == "recovery_attempt" and step in REMOTE:
                if fields.get("strategy") != "outbox":
                    self.missing.append(f"{ref}: unsupported recovery strategy.")
                self.observe(row, ("SelectIntent", "Retry"), {"before.phase": step})
                selections[(row["process_id"], row["operation_id"])] = ref
            elif related and event in {"compensation_started", "retry_attempt"}:
                selection = selections.get((row["process_id"], row["operation_id"]))
                if selection:
                    self.attach(selection, row)
                    if event == "retry_attempt":
                        self.observations[selection].actions = ["Step_Retry"]
                        self.observations[selection].values.update(self.exchange(row, "after.attempt"))
                else:
                    self.missing.append(f"{ref}: missing recovery selection.")
            elif related and event == "dispatch_attempt":
                dispatch[context(row)] = row
            elif (event in {"process_started", "local_read"}
                  or (not related and action in {
                      f"{name}{suffix}" for name in ("inventory.stock.seed.commit", "payment.account.seed.commit")
                      for suffix in ("", ".begin")})
                  or (related and action in {"order.create.receive", "order.create.response"}
                      or related and event == "recovery_attempt" and step in {"confirm", "cancel"})):
                continue
            else:
                self.missing.append(f"{ref}: unsupported event {event} at {action}.")
        for row in pending.values():
            self.missing.append(f"{row['ref']}: transaction end unobserved. Commit outcome is unknown.")
        for row in dispatch.values():
            self.missing.append(f"{row['ref']}: dispatch has no observed send or drop.")
        if not any(o.action_id == "order.create.commit" for o in self.observations.values()):
            self.missing.append("No observed creation commit.")
        faults = sorted((item["action"], item["occurrence"], item["type"]) for item in self.scenario["faults"])
        if sorted(self.faults) != faults:
            self.missing.append("Observed fault occurrences differ from the capture manifest.")

    def attach_staged(self, ref, staged):
        obs = self.observations[ref]
        commit = obs.events[0]
        for row in staged:
            fields = row["effects"]
            if row["event"] == "intent_written":
                step = step_of(row)
                if step not in REMOTE or fields.get("step") != step or "status" not in fields:
                    self.missing.append(f"{row['ref']}: incomplete staged intent.")
                else:
                    field = f"after.{step}Intent"
                    if field in obs.values and obs.values[field] != fields["status"]:
                        self.problem("staged intent disagrees with commit", row, commit)
                    obs.values[field] = fields["status"]
                    obs.values[f"before.{step}Intent"] = "ABSENT"
            elif any(commit["effects"].get(key) != value for key, value in fields.items()):
                self.problem("staged effects disagree with committed effects", row, commit)
            self.attach(ref, row)

    def normalize(self, model_order_restart):
        self.project(model_order_restart)
        # Contract consecutive raw records onto observations. Walk through auxiliary
        # nodes so their local/message edges also constrain the result.
        for ref, event in self.rows.items():
            target = self.groups.get(ref)
            if target is None:
                self.auxiliary.append(event)
                continue
            parents = set()
            work = list(self.parents[ref])
            visited = set()
            while work:
                parent = work.pop()
                if parent in visited:
                    continue
                visited.add(parent)
                group = self.groups.get(parent)
                if group is None or group == target:
                    work.extend(self.parents[parent])
                else:
                    parents.add(group)
            obs = self.observations[target]
            obs.after = sorted(set(obs.after) | parents)
        initial = self.manifest["initial_http"]
        request = self.manifest["order_request"]
        stock, = initial["inventory"]["stock"]
        account, = initial["payment"]["accounts"]
        require((stock["sku"], account["account_id"]) == (request["sku"], request["account_id"]) ==
                ("book", "alice") and (request["quantity"], request["amount"]) == (2, 1000),
                "capture request differs from the order IR domain")
        require(not any((initial["order"]["orders"], initial["inventory"]["reservations"],
                         initial["payment"]["charges"], initial["payment"]["refunds"],
                         initial["order"].get("outbox"))), "capture did not start in a fresh domain state")
        business = {"status": "unavailable"}
        if self.manifest.get("quiescent") is True:
            business = self.sample(self.manifest["final_http"])
        return Trace(version=1, run=self.manifest.get("run_id", self.saga), saga=self.saga,
                     implementation=self.scenario["variant"], complete=self.manifest.get("complete") is True,
                     inputs={"initialStock": stock["available"], "initialBalance": account["balance"],
                             "rejectConfirmation": request["reject_confirmation"]},
                     hidden=["Step_" + name for name in HIDDEN], observations=list(self.observations.values()),
                     auxiliary=self.auxiliary, ambiguities=self.ambiguities, missing=self.missing,
                     contradictions=self.contradictions, business=business,
                     provenance={"kind": self.manifest.get("kind", "unspecified"), "files": self.hashes,
                                 "scenario": self.scenario})

    def sample(self, final):
        order, = final["order"]["orders"]
        require((order["saga_id"], order["order_id"]) == (self.saga, self.order), "snapshot has a different Saga")
        reason = order["reason"]
        values = {"after.status": order["status"], "after.phase": order["phase"],
                  "after.reason": "None" if reason is None else reason, "after.dispatches": order["dispatches"]}
        values["after.stock"], = [row["available"] for row in final["inventory"]["stock"] if row["sku"] == "book"]
        values["after.balance"], = [row["balance"] for row in final["payment"]["accounts"]
                                     if row["account_id"] == "alice"]
        for collection in ("charges", "refunds"):
            rows = final["payment"][collection]
            values[f"after.{collection}"] = []
            for row in sorted(rows, key=lambda item: item["effect_id"]):
                require((row["saga_id"], row["order_id"], row["operation_id"]) ==
                        (self.saga, self.order, f"{self.saga}:{'charge' if collection == 'charges' else 'refund'}"),
                        f"snapshot includes unrelated {collection}")
                item = {"effectId": row["effect_id"],
                        "operationId": operation_key(row["operation_id"].rpartition(":")[2]),
                        "account": row["account_id"], "amount": row["amount"]}
                if collection == "refunds":
                    item["chargeEffectId"] = row["charge_effect_id"]
                values[f"after.{collection}"].append(item)
        reservations = final["inventory"]["reservations"]
        require(len(reservations) <= 1, "capture has more than one reservation")
        if reservations:
            row = reservations[0]
            require((row["saga_id"], row["order_id"], row["operation_id"]) ==
                    (self.saga, self.order, f"{self.saga}:reserve"), "snapshot includes unrelated reservation")
            values["after.reservation"] = {"operationId": operation_key("reserve"), "sku": row["sku"],
                                           "quantity": row["quantity"]}
            release = row["release_operation_id"]
            require(release in (None, f"{self.saga}:release"), "snapshot has uncorrelated release")
            values["after.releaseOperationId"] = operation_key("release") if release else ""
            if row["status"] != ("RELEASED" if release else "ACTIVE"):
                self.contradictions.append({"issue": "snapshot reservation status disagrees with release ID"})
        else:
            values["after.reservation.operationId"] = ""
        outbox = {step: "ABSENT" for step in REMOTE}
        for row in final["order"]["outbox"]:
            step = row["step"]
            require(step in REMOTE and row["operation_id"] == f"{self.saga}:{step}"
                    and row["order_id"] == self.order,
                    "snapshot includes unrelated outbox intent")
            outbox[step] = row["status"]
        values.update({f"after.{step}Intent": status for step, status in outbox.items()})
        self.observations["final_http"] = Observation(
            id="final_http", after=list(self.observations), actions=[STATE_SAMPLE], values=values,
            events=[{"ref": "observations.json#final_http", "event": "quiescent_snapshot"}],
        )
        violations = [asdict(item) for item in evaluate(**final)]
        return {"status": "violated" if violations else "passed", "violations": violations}
