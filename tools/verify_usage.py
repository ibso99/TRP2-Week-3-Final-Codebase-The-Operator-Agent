"""Verify or regenerate the local market5 usage ledger from the two archived reports.

The scorecard gives model activity by day and role. Missing pairs denote no calls.
API cost excludes local compute and electricity. Timing exists only by role or by
day, so it is reconciled at those levels and never allocated to individual cells.
"""

import argparse
import csv
import io
import json
from collections import defaultdict
from pathlib import Path

SOURCE = Path(__file__).resolve().parents[1] / "evidence/market5"
DAYS = range(1, 29)
AGENTS = ("lead", "research", "outreach", "conversation", "delivery")
METRICS = ("calls", "input_tokens", "output_tokens", "api_cost_usd")
HEADERS = (
    "day",
    "agent",
    "model",
    *METRICS,
    "source",
    "peak_context_bytes",
    "context_limit",
    "peak_step",
)


def require(condition, message):
    if not condition:
        raise ValueError(message)


def total(rows, metrics=METRICS):
    return {metric: sum(row[metric] for row in rows) for metric in metrics}


def ledger(result, card):
    require(
        result["complete"] and result["mode"] == "market" and not card["fixture"],
        "Expected completed local market5 evidence.",
    )
    usage = result["usage"]
    models = result["role_models"]
    require(
        models == card["role_models"] and set(models) == set(usage["by_agent"]) == set(AGENTS),
        "Role or model assignments differ.",
    )
    require(usage["total"] == card["usage"], "Archived totals differ.")
    for group in ("by_day", "by_agent"):
        require(
            total(usage[group].values(), (*METRICS, "elapsed_ms")) == usage["total"],
            f"Archived {group} totals or elapsed times differ.",
        )

    active = {}
    for row in card["by_day_agent"]:
        day, agent = key = row["day"], row["agent"]
        require(
            day in DAYS and agent in models and key not in active, f"Invalid or duplicate {key}."
        )
        require(models[agent] == row["model"], f"Model mismatch for {key}.")
        require(
            row["calls"] > 0 and all(type(row[k]) is int and row[k] >= 0 for k in METRICS),
            f"Unexpected usage for {key}.",
        )
        active[key] = row

    for group, field in (("by_agent", "agent"), ("by_day", "day")):
        expected = usage[group]
        require(set(expected) == {str(row[field]) for row in active.values()}, f"{group} gap.")
        for name, record in expected.items():
            actual = total([row for row in active.values() if str(row[field]) == name])
            require(actual == {k: record[k] for k in METRICS}, f"Mismatch in {group} for {name}.")

    buffer = io.StringIO()
    writer = csv.DictWriter(buffer, fieldnames=HEADERS, lineterminator="\n", extrasaction="ignore")
    writer.writeheader()
    for day in DAYS:
        for agent in AGENTS:
            row = active.get((day, agent))
            if row:
                writer.writerow(dict(row, source="scorecard"))
            else:
                writer.writerow(
                    dict(
                        day=day,
                        agent=agent,
                        model=models[agent],
                        source="no_calls",
                        **dict.fromkeys(METRICS, 0),
                    )
                )
    return buffer.getvalue()


def reconcile_steps(steps, card):
    """Use individual decisions to recompute each active day and role cell."""
    cells = defaultdict(list)
    call_number = 0
    for s in steps:
        if "model_call" not in s:
            require(s["cost_usd"] == 0, "Unexpected fee outside inference.")
            continue
        call_number += 1
        require(s["model_call"] == call_number, "Missing or repeated call number.")
        require(
            type(s["day"]) is int and s["day"] in DAYS and s["agent"] in AGENTS,
            "Unknown day or role.",
        )
        require(
            all(
                type(s[field]) is int and s[field] >= 0
                for field in ("input_tokens", "output_tokens", "cost_usd")
            ),
            "Invalid local usage.",
        )
        cells[s["day"], s["agent"]].append(s)
    require(call_number == 169 and len(cells) == 56, "Unexpected market5 activity.")
    for row in card["by_day_agent"]:
        key = row["day"], row["agent"]
        calls = cells.pop(key, [])
        require(len(calls) == row["calls"] > 0, f"Call count mismatch in {key}.")
        require(
            all(
                s["model"] == row["model"] and s["bytes"] <= s["limit"] == row["context_limit"]
                for s in calls
            ),
            f"Model or context limit mismatch in {key}.",
        )
        peak = max(calls, key=lambda s: s["bytes"])
        require(
            (peak["bytes"], peak["step"]) == (row["peak_context_bytes"], row["peak_step"]),
            f"Peak mismatch in {key}.",
        )
        for source, column in (
            ("input_tokens", "input_tokens"),
            ("output_tokens", "output_tokens"),
            ("cost_usd", "api_cost_usd"),
        ):
            require(sum(s[source] for s in calls) == row[column], f"{column} mismatch in {key}.")
    require(not cells, "Trace contains unreported activity.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--write", action="store_true", help="Regenerate usage.csv after validation."
    )
    args = parser.parse_args()
    result = json.loads((SOURCE / "result.json").read_text(encoding="utf-8"))
    card = json.loads((SOURCE / "scorecard.json").read_text(encoding="utf-8"))
    path = SOURCE.parents[1] / "traces/market5-replay/week.jsonl"
    with path.open(encoding="utf-8") as stream:
        reconcile_steps((json.loads(line) for line in stream), card)
    expected = ledger(result, card)
    path = SOURCE / "usage.csv"
    require(path.resolve() == path, "Refusing a symbolic link in the ledger path.")
    if args.write:
        path.write_text(expected, encoding="utf-8")
    require(path.is_file() and path.read_text(encoding="utf-8") == expected, "usage.csv mismatch.")
    usage = result["usage"]["total"]
    print(
        f"PASS  28 days, 5 roles, 140 rows, {len(card['by_day_agent'])} active pairs. "
        f"{usage['calls']} calls, {usage['input_tokens']} input and {usage['output_tokens']} "
        f"output tokens, USD {usage['api_cost_usd']} in local API fees."
    )
    print(f"Recorded model time {usage['elapsed_ms']} ms reconciled by role and by day separately.")


if __name__ == "__main__":
    main()
