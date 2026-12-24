"""Derive report tables, CSV and a vector chart from the recorded experiments."""

import argparse
import csv
import shutil
from collections import Counter
from html import escape
from pathlib import Path

from nomolint.__main__ import write_json
from nomolint.conformance import read_json

from .run import MEASURE, PLAN


SCALE_PAIRS = (
    ("V8NoFault", "V8RequestLoss", "F1 · Reserve"),
    ("V8NoFault", "V8ResponseLoss", "F2 · Charge"),
    ("V8NoFault", "V8CreationCrash", "F3 · Create"),
    ("V8NoFault", "V8Combined", "F1–F3"),
    ("V8Compensate", "V8RefundLoss", "F2 · Refund"),
    ("V8Compensate", "V8ReleaseLoss", "F2 · Release"),
)


def archive(source, target):
    """Keep JSON/CSV results, model inputs, traces and logs; skip mutable SQLite databases."""
    target.mkdir(parents=True)
    allowed = {".cfg", ".csv", ".dot", ".json", ".jsonl", ".tla"}
    for path in sorted(source.rglob("*")):
        if path.is_file() and path.suffix in allowed:
            destination = target / path.relative_to(source)
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(path, destination)


def ratio_table(artifact, formal):
    comparisons = []
    for control, faults, label in SCALE_PAIRS:
        base, test = formal[control], formal[faults]
        comparison = {"control": control, "faults": faults, "label": label}
        for name in ("generated", "distinct"):
            first, second = (case["safety"][0][name] for case in (base, test))
            comparison[name] = {"control": first, "faults": second, "ratio": second / first,
                                "percent": (second / first - 1) * 100}
        first, second = (case["timing"]["safety"]["median"] for case in (base, test))
        comparison["wallSeconds"] = {"control": first, "faults": second, "ratio": second / first,
                                     "percent": (second / first - 1) * 100}
        comparisons.append(comparison)
    write_json(artifact / "formal" / "scale.json", comparisons)
    return comparisons


def property_csv(artifact, formal):
    fields = ["case", "mode", "property", "verdict", "exhaustive", "config"]
    with (artifact / "formal" / "properties.csv").open("w", encoding="utf-8", newline="") as stream:
        table = csv.DictWriter(stream, fields)
        table.writeheader()
        for case, row in formal.items():
            properties = {
                "safety": row["safetyChecks"],
                "work": {"WorkAvailable": row["work"][0]["status"]},
                "live": {"Live01": row["live"][0]["status"]},
            }
            for mode, verdicts in properties.items():
                run = row[mode][0]
                for name, verdict in verdicts.items():
                    table.writerow({"case": case, "mode": mode, "property": name, "verdict": verdict,
                                    "exhaustive": run["exhaustive"], "config": run["config"]})


def svg(path, comparisons):
    width, height = 770, 400
    left, plot_width = 216, 479
    scale = plot_width / 240
    elements = [
        '<rect width="100%" height="100%" fill="white"/>',
        '<text x="26" y="38" font-size="23" font-weight="bold">Размер пространства состояний V8</text>',
        '<text x="26" y="63" font-size="15">Различные состояния · полный обход safety в TLC</text>',
        '<rect x="216" y="86" width="14" height="10" fill="#687481"/>',
        '<text x="239" y="96" font-size="13">Без отказов</text>',
        '<rect x="348" y="86" width="14" height="10" fill="#176B87"/>',
        '<text x="371" y="96" font-size="13">С отказами</text>',
    ]
    for tick in range(0, 241, 40):
        x = left + tick * scale
        elements.extend([f'<path d="M{x:.2f},112 v247" stroke="#dce2e7" />',
                         f'<text x="{x:.2f}" y="379" text-anchor="middle" font-size="12">{tick}</text>'])
    for i, row in enumerate(comparisons):
        y = 121 + 40 * i
        label = escape(row["label"])
        elements.append(f'<text x="26" y="{y + 18}" font-size="15">{label}</text>')
        for j, (key, fill) in enumerate((("control", "#687481"), ("faults", "#176B87"))):
            value = row["distinct"][key]
            bar = value * scale
            top = y + 13 * j
            elements.extend([f'<rect x="{left}" y="{top}" width="{bar:.2f}" height="10" fill="{fill}"/>',
                             f'<text x="{left + bar + 6:.2f}" y="{top + 9}" font-size="11">{value}</text>'])
    path.write_text(
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" '
        f'viewBox="0 0 {width} {height}" font-family="Arial, sans-serif" fill="#172536" '
        'role="img" aria-labelledby="title"><title id="title">Число различных состояний V8 '
        'с отказами и без отказов</title>\n' + "\n".join(elements) + "\n</svg>\n", encoding="utf-8")


def conformance_table(artifact):
    directory = artifact / "conformance"
    rows = read_json(directory / "results.json")
    expected = {name: verdict for verdict, names in PLAN["conformance"].items() for name in names}
    if len(rows) != len(expected) or set(expected) != {row["experiment"] for row in rows}:
        raise ValueError("Conformance matrix does not cover the registered controls")
    cells = Counter()
    for row in rows:
        name = row["experiment"]
        row["expected"] = expected[name]
        row["matches"] = expected[name] == row["actual"]
        row["businessMatches"] = row["expectedBusiness"] in (None, row["observedBusiness"])
        row["report"] = f"reports/{name}.json"
        location = "controls" if (directory / "controls" / row["capture"]).is_dir() else "captures"
        row["observations"] = f"{location}/{row['capture']}/observations.json"
        cells[expected[name], row["actual"]] += 1
    with (directory / "results.csv").open("w", encoding="utf-8", newline="") as stream:
        table = csv.DictWriter(stream, fieldnames=list(rows[0]))
        table.writeheader()
        table.writerows(rows)
    write_json(directory / "matrix.json", {
        "matches": sum(row["matches"] for row in rows),
        "mismatches": sum(not row["matches"] for row in rows),
        "matrix": {want: {actual: cells[want, actual] for actual in PLAN["conformance"]}
                   for want in PLAN["conformance"]},
        "rows": rows,
    })
    return rows


def overview(artifact, formal, traces, comparison, stand):
    license_results = read_json(artifact / "license" / "results.json")
    synthetic = {case: {mode: run["status"] for mode, run in modes.items()}
                 for case, modes in license_results.items()}
    license_expected = {
        "ReplayAckLoss": {"safety": "passed", "search": "witness"},
        "RepeatAckLoss": {"safety": "violated", "search": "violated"},
        "ReplayF1F3": {"safety": "passed", "live": "passed", "search": "witness"},
    }
    cross_checks = {}
    for case, row in formal.items():
        comparable = [run for mode in MEASURE["modes"] for run in row[mode] if run["exhaustive"]]
        counts = {(r.get("generated"), r.get("distinct")) for r in comparable}
        cross_checks[case] = {"fullTraversals": len(comparable),
                              "countsAgree": len(comparable) >= 2 and len(counts) == 1}
    complete = {
        "formalCases": len(formal),
        "formalMatches": sum(row["matches"] for row in formal.values()),
        "fullSafetyTraversals": sum(run["exhaustive"] for row in formal.values() for run in row["safety"]),
        "formalRunsByMode": {mode: sum(len(row[mode]) for row in formal.values()) for mode in MEASURE["modes"]},
        "sequenceSearches": sum("search" in row for row in formal.values()),
        "httpCaptures": len(stand),
        "supplementalMatches": sum(row.get("matches", False) for row in stand.values()),
        "traceConformanceMatches": sum(row["matches"] for row in traces),
        "traceConformanceMismatches": sum(not row["matches"] for row in traces),
        "referenceGraphMatches": sum(row["sameLabelledGraph"] for row in comparison.values()),
        "referenceSafetyMatches": sum(row["sameSafety"] for row in comparison.values()),
        "referenceTraceMatches": sum(row["trace"]["sameData"] and row["trace"]["sameLabels"]
                                     for row in comparison.values() if "trace" in row),
        "stateCountCrossChecks": cross_checks,
        "licenseStatuses": synthetic,
        "licenseMatches": all(synthetic.get(case, {}).get(mode) == status
                              for case, modes in license_expected.items() for mode, status in modes.items()),
    }
    write_json(artifact / "summary.json", complete)
    return complete


def stand_table(artifact, traces):
    from .supplement import summarize_capture

    rows = {}
    for row in traces:
        if row["expectedBusiness"] is None or row["experiment"] == "v3-vs-v8":
            continue
        case = "V8ResponseCrashReject" if row["experiment"] == "v8-f3-response" else row["case"]
        capture = artifact / "conformance" / row["observations"]
        rows[case] = {"capture": row["capture"], "actual": summarize_capture(artifact, capture.parent),
                      "conformanceReport": f"conformance/{row['report']}"}
    extra = read_json(artifact / "runtime" / "results.json")
    for name, row in extra.items():
        rows[row["case"]] = {"capture": name, **row}
    write_json(artifact / "runtime" / "stand.json", rows)
    fields = ["case", "capture", "status", "stock", "balance", "charges", "refunds",
              "violations", "observations", "conformanceReport"]
    with (artifact / "runtime" / "stand.csv").open("w", encoding="utf-8", newline="") as stream:
        table = csv.DictWriter(stream, fieldnames=fields, extrasaction="ignore")
        table.writeheader()
        for name, row in rows.items():
            table.writerow(dict(row["actual"], case=name, capture=row["capture"],
                                conformanceReport=row.get("conformanceReport"),
                                violations=" ".join(row["actual"]["violations"])))
    return rows


def number(value):
    return f"{value:.3f}".replace(".", ",")


def measured(stats):
    median = number(stats["median"])
    return (f"{median} [{number(stats['min'])}–{number(stats['max'])}]" if stats["n"] > 1
            else f"{median} (1)")


def check_cell(row, mode):
    run = row[mode][0]
    states = f"{run.get('generated', '—')}/{run.get('distinct', '—')}"
    completeness = "полный" if run["exhaustive"] else "с остановкой"
    with_trace = row.get("progressWithTrace", {}).get(mode, run)
    link_kind = with_trace.get("report") or with_trace.get("trace")
    cell = f"`{run['status']}`, {states}, {completeness}"
    return f"[{cell}](evidence/{link_kind})" if link_kind else cell


def markdown(path, order, scale, traces, comparison, stand):
    lines = [
        "# Таблицы экспериментальной оценки Nomolint",
        "",
        "Состояния указаны в формате «сгенерированные / различные». Времена в секундах.",
        "",
        "## Формальные проверки",
        "",
        "| Случай | Safety | WorkAvailable | LIVE-01 | Тупик |",
        "|---|---|---|---|---|",
    ]
    for name, row in order.items():
        safety = row["safety"][0]
        bad = ", ".join(prop.removeprefix("Check_") for prop in safety["reports"]) or "все пройдены"
        trace = row.get("search", {}).get("trace")
        label = f"[`{name}`](evidence/{trace})" if trace else f"`{name}`"
        lines.append(f"| {label} | {bad}, {safety.get('generated', '—')}/{safety.get('distinct', '—')}, "
                     f"{'полный' if safety['exhaustive'] else 'с остановкой'} | "
                     f"{check_cell(row, 'work')} | {check_cell(row, 'live')} | "
                     f"{'да' if row['structuralDeadlock'] else 'нет' if row['structuralDeadlock'] is False else '—'} |")
    lines += [
        "", "## HTTP-срезы стенда", "",
        "| Случай | Снимок | Статус | Остаток | Баланс | Списания | Возвраты | Нарушения observer |",
        "|---|---|---|---:|---:|---:|---:|---|",
    ]
    for name in order:
        row = stand[name]
        a = row["actual"]
        violations = ", ".join(a["violations"]) or "—"
        lines.append(f"| `{name}` | [HTTP](evidence/{a['observations']}) | `{a['status']}` | {a['stock']} | "
                     f"{a['balance']} | {a['charges']} | {a['refunds']} | {violations} |")
    lines += [
        "", "## Время запуска TLC и проверки", "",
        "Медиана и диапазон по трём измерениям. «(1)» обозначает одиночный прогон. "
        "Поиск свидетелей и построение отчётов измерены отдельно в [CSV](evidence/formal/runs.csv).",
        "", "| Случай | Safety | WorkAvailable | LIVE-01 |", "|---|---:|---:|---:|",
    ]
    for name, row in order.items():
        lines.append("| " + " | ".join([f"`{name}`", *(measured(row["timing"][mode])
                                                          for mode in MEASURE["modes"])]) + " |")
    lines += [
        "", "## Влияние отказов на V8", "",
        "| Контроль → с отказом | Сгенерированные, × | Различные, × | Safety, % |",
        "|---|---:|---:|---:|",
    ]
    for row in scale:
        lines.append(f"| `{row['control']}` → `{row['faults']}` | "
                     f"{row['generated']['ratio']:.2f} | {row['distinct']['ratio']:.2f} | "
                     f"{row['wallSeconds']['percent']:+.2f} |".replace(".", ","))
    lines += [
        "", "## Ручная и сгенерированная модели", "",
        "| Случай | Ручная, состояния | Сгенерированная, состояния | Размеченные рёбра | Общий safety | Трасса |",
        "|---|---:|---:|---:|---|---|",
    ]
    for name, row in comparison.items():
        counts = [f"{r.get('generated','—')}/{r.get('distinct','—')}" for r in row["runs"].values()]
        trace = row.get("trace")
        trace_cell = (f"{trace['states']} сост., значения и метки совпали"
                      if trace and trace["sameData"] and trace["sameLabels"] else
                      "расхождение" if "traceRuns" in row else "—")
        edge_cell = (str(row["edges"]["generated"]) if row["sameLabelledGraph"] else "расхождение")
        lines.append(f"| `{name}` | {' | '.join(counts)} | {edge_cell} | "
                     f"{'совпал' if row['sameSafety'] else 'расхождение'} | {trace_cell} |")
    lines += ["", "## Trace Conformance", "",
              "| Проверка | Модель | Ожидание | Результат | Бизнес-проверки на стенде |",
              "|---|---|---|---|---|"]
    for row in traces:
        lines.append(f"| [{row['experiment']}](evidence/conformance/{row['report']}) | "
                     f"`{row['case']}` | {row['expected']} | {row['actual']} | `{row['observedBusiness']}` |")
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, required=True, help="full run produced by run.py")
    parser.add_argument("--out", type=Path, required=True, help="output directory for tables and figure")
    args = parser.parse_args()
    artifact = args.out / "evidence"
    archive(args.source, artifact)
    formal = read_json(artifact / "formal" / "results.json")
    property_csv(artifact, formal)
    scale = ratio_table(artifact, formal)
    traces = conformance_table(artifact)
    stand = stand_table(artifact, traces)
    comparison = read_json(artifact / "reference" / "results.json")
    summary = overview(artifact, formal, traces, comparison, stand)
    svg(args.out / "state-space.svg", scale)
    markdown(args.out / "tables.md", formal, scale, traces, comparison, stand)
    return 0 if (
        summary["formalMatches"] == len(PLAN["order"])
        and summary["traceConformanceMismatches"] == 0
        and summary["referenceSafetyMatches"] == summary["referenceGraphMatches"] == 4
        and summary["referenceTraceMatches"] == 2
        and summary["supplementalMatches"] == len(formal) - 11
        and summary["licenseMatches"]
    ) else 1


if __name__ == "__main__":
    raise SystemExit(main())
