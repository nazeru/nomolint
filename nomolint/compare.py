"""Order case study only. Compare fresh TLC runs with the reference model."""
import json
import os
import re
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from .__main__ import generate, write_json
from .ir import require
from .tlc import run_tlc

MODEL = Path(__file__).resolve().parents[1] / "model"
OUTPUT = MODEL / "generated"
EVIDENCE = OUTPUT / "evidence"
SCRATCH = Path(".bench/nomolint")


def label(name):
    action = name.removeprefix("Step_")
    return {
        "ReceiveReserve": "ReceiveRequest", "ReceiveCharge": "ReceiveRequest",
        "SendReserveResponse": "SendResponse", "SendChargeResponse": "SendResponse",
        "ReplayReserve": "ReplayReceipt", "ReplayCharge": "ReplayReceipt",
        "DropAfterCommitCharge": "DropResponse",
    }.get(action, action)


def graph_edges(path, distinct):
    """Canonical BFS numbering for these deterministic-by-label, rooted DOT graphs."""
    graph = {}
    root = None
    for line in path.read_text(encoding="utf-8").splitlines():
        if "style = filled" in line:
            root = line.split()[0]
        match = re.match(r'^(-?\d+) -> (-?\d+) \[label="(\w+)"', line)
        if match:
            src, action, dst = match[1], label(match[3]), match[2]
            edges = graph.setdefault(src, {})
            require(edges.setdefault(action, dst) == dst, "ambiguous action label")
    require(root is not None, "no initial DOT node")
    queue = [root]
    numbers = {root: 0}
    result = []
    for src in queue:
        for action, dst in sorted(graph[src].items()):
            if dst not in numbers:
                numbers[dst] = len(queue)
                queue.append(dst)
            result.append((numbers[src], action, numbers[dst]))
    require(len(queue) == distinct and set(queue) == graph.keys(), "incomplete DOT graph")
    return result


def flatten(manual):
    """Expand the reference's multiplexed worker/handler and fixed-key maps."""
    state = manual.copy()
    state.update(state.pop("order"))
    worker = state.pop("worker")
    state.update(worker=worker["pc"], attempt=worker["exchange"],
                 raw=worker["raw"], observation=worker["observation"])
    remote = state.pop("remote")
    receipts, outbox = state.pop("receipts"), state.pop("outbox")
    for op, owner in (("reserve", "inventory"), ("charge", "payment")):
        key = "saga-1:" + op
        active = remote["exchange"]["operationId"] == key
        state[op + "Receipt"] = receipts[key]
        state[op + "Intent"] = outbox[key]
        state[owner + "Pc"] = remote["pc"] if active else "idle"
        state[op + "Outcome"] = remote["outcome"] if active else "None"
        state[op + "Exchange"] = remote["exchange"] if active else {"operationId": "", "attempt": 0}
    # The reference only covers the forward path. Require the new fields to stay initial.
    state.update(reason="None", releaseOperationId="", refunds=[])
    for op in ("refund", "release"):
        state[op + "Receipt"] = state[op + "Outcome"] = "None"
        state[op + "Intent"] = "ABSENT"
        state[op + "Exchange"] = {"operationId": "", "attempt": 0}
    # The reference has no process restarts. Compare every exchange at epoch zero.
    for value in state.values():
        if isinstance(value, dict):
            exchange = value.get("exchange", value)
            if "attempt" in exchange:
                exchange["generation"] = 0
    return state


def compare_trace(filename):
    def load(folder):
        return json.loads((folder / filename).read_bytes())["counterexample"]

    manual, generated = load(MODEL / "execution/evidence"), load(EVIDENCE)
    actions = [edge[1]["name"] for edge in generated["action"]]
    same_labels = [label(name) for name in actions] == [edge[1]["name"] for edge in manual["action"]]
    same_data = [[n, flatten(s)] for n, s in manual["state"]] == generated["state"]
    return dict(states=len(generated["state"]), sameLabels=same_labels, sameData=same_data)


def main():
    if not os.getenv("TLA2TOOLS"):
        raise SystemExit("Set TLA2TOOLS to the path of tla2tools.jar")
    generate(MODEL / "ir", OUTPUT)
    java, jar = os.getenv("TLC_JAVA", "java"), Path(os.environ["TLA2TOOLS"])
    cases = {v + p: p for p in ("NoFault", "ResponseLoss") for v in ("V8", "V3")}
    runs, graphs = {}, {}
    with ThreadPoolExecutor(max_workers=4) as pool:
        for case, plan in cases.items():
            for kind in ("manual", "generated"):
                generated = kind == "generated"
                module = OUTPUT / f"Generated{plan}.tla" if generated else MODEL / "OrderExecution.tla"
                config = (OUTPUT if generated else MODEL / "execution") / f"{case}.cfg"
                key = case + "_" + kind
                graphs[key] = SCRATCH / (key + ".dot")
                runs[key] = pool.submit(run_tlc, java, jar, module, config,
                                        keep_going=True, graph=graphs[key])
        for name, variant, predicate in (("V3Counterexample", "V3", None),
                                         ("V8Recovery", "V8", "Unreachable_Recovery")):
            runs[name] = pool.submit(run_tlc, java, jar, OUTPUT / "GeneratedResponseLoss.tla",
                                     OUTPUT / f"{variant}ResponseLoss.cfg",
                                     witness=predicate, trace=EVIDENCE / f"{name}.json")
    results = {key: future.result() for key, future in runs.items()}
    edges = {key: graph_edges(path, results[key]["distinct"]) for key, path in graphs.items()}
    comparisons = {}
    for case in cases:
        manual, generated = case + "_manual", case + "_generated"
        left, right = results[manual], results[generated]
        reports = {k.removeprefix("Check_"): v for k, v in right["reports"].items()}
        comparisons[case] = dict(sameLabelledGraph=edges[manual] == edges[generated],
                                 sameSafety=left["status"] == right["status"] and left["reports"] == reports,
                                 edges=len(edges[generated]))
    traces = {name: compare_trace(run["trace"]) for name, run in results.items() if "trace" in run}
    EVIDENCE.mkdir(parents=True, exist_ok=True)
    write_json(EVIDENCE / "results.json", dict(runs=results, graphs=comparisons, traces=traces))
    for key, run in results.items():
        print(key, run["status"], run["distinct"], run["reports"])
    print(comparisons, traces, sep="\n")
    matched = (all(results[key]["exhaustive"] for key in graphs)
               and all(c["sameLabelledGraph"] and c["sameSafety"] for c in comparisons.values())
               and len(traces) == 2 and all(t["sameLabels"] and t["sameData"] for t in traces.values())
               and results["V8Recovery"]["status"] == "witness")
    return 0 if matched else 1


if __name__ == "__main__":
    raise SystemExit(main())
