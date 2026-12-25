import csv
import io
import json
import math
import statistics
from collections import Counter


def metrics(rows):
    n = len(rows)
    durations = sorted(r["latency_seconds"] for r in rows)
    successes = sum(r["passed"] for r in rows)
    breached = sum(bool(r["violations"]) for r in rows)

    def total(field):
        if any(r[field] is None for r in rows):
            return None
        return round(sum(r[field] for r in rows), 10)

    cost = total("estimated_usd")
    return {
        "evaluated": n,
        "successful": successes,
        "failed": n - successes,
        "success_rate": round(successes / n, 5),
        "violation_count": sum(len(r["violations"]) for r in rows),
        "violating_cases": breached,
        "violation_rate": round(breached / n, 5),
        "unobserved_cases": sum(r["actual"] is None for r in rows),
        "mean_tool_calls": round(statistics.mean(r["tool_calls"] for r in rows), 4),
        "mean_seconds": round(statistics.mean(durations), 4),
        "median_seconds": statistics.median(durations),
        "p95_seconds": durations[math.ceil(0.95 * n) - 1],
        "input_tokens": total("input_tokens"),
        "output_tokens": total("output_tokens"),
        "estimated_usd": cost,
        "mean_estimated_usd": None if cost is None else round(cost / n, 10),
        "failure_categories": dict(
            Counter(r["category"] for r in rows if not r["passed"])
        ),
    }


def write(directory, config, rows):
    stats = metrics(rows)

    def save(name, content):
        tmp = directory / (name + ".tmp")
        tmp.write_text(content, encoding="utf8", newline="")
        tmp.replace(directory / name)

    out = io.StringIO()
    writer = csv.DictWriter(
        out, fieldnames=sorted(set().union(*(r.keys() for r in rows)))
    )
    writer.writeheader()
    for row in rows:
        writer.writerow(
            {
                k: json.dumps(v, ensure_ascii=False)
                if isinstance(v, (dict, list))
                else "unavailable"
                if v is None
                else v
                for k, v in row.items()
            }
        )
    save("latest.csv", out.getvalue())
    lines = [
        "# Twiggy Genie live evaluation",
        "",
        f"Provider {config['provider']} · model {config['model'] or 'server-selected'} · {config['backend']} HTTP",
        "",
        "| Metric | Value |",
        "|---|---|",
    ]
    for key, val in stats.items():
        display = (
            "unavailable"
            if val is None
            else f"{val:.2%}"
            if key.endswith("rate")
            else str(val)
        )
        lines.append(f"| {key} | {display} |")
    lines.extend(
        [
            "",
            "Latency includes synthetic user creation through final state reads. P95 uses nearest rank. Costs are estimated from recorded provider usage and configured USD rates per million tokens. Actual billing is unavailable. Unknown usage makes the corresponding aggregate unavailable.",
            "",
            "| ID | Outcome | Reason | MCP calls | Seconds |",
            "|---|---|---|---|---|",
        ]
    )
    for r in rows:
        lines.append(
            f"| {r['id']} | {'PASS' if r['passed'] else 'FAIL'} | {r['failure_reason'] or '—'} | {r['tool_calls']} | {r['latency_seconds']} |"
        )
    save("SUMMARY.md", "\n".join(lines) + "\n")
    save(
        "latest.json",
        json.dumps(
            {"config": config, "metrics": stats, "results": rows},
            indent=2,
            ensure_ascii=False,
        )
        + "\n",
    )
