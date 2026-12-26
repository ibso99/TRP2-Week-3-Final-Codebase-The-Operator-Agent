"""Compare two completed local markets without calling a model or changing run state."""

import argparse
import json
import re
import sqlite3
from collections import Counter
from contextlib import closing
from pathlib import Path

from forge.agents.ollama import ALLOWED_MODELS
from forge.desk import ROOT, digest, load, registry
from forge.evaluation.evidence import _prospect, _read, _reconcile, _require, _rows, _usage
from forge.orchestration.runtime import model_config

# Never echo arbitrary model, customer or audit text into a shareable report.
REASONS = {
    "review",
    "unsupported or unclear fit",
    "injection",
    "refused",
    "never",
    "insufficient budget or discovery",
    "delivery held",
    "reminder held",
    "no authorized outreach",
}


def _check_scorecard_models(card, models, daily, *, legacy):
    fields = ("model", "digest", "role_models", "model_digests")
    recorded = {key: card[key] for key in fields if key in card}
    if legacy and not recorded:
        # Original scorecards predate the model column. Regenerated ones include it.
        for row in daily:
            row.pop("model")
    else:
        _require(recorded == models, "Scorecard model assignments or builds differ from the run.")
    _require(
        card["roles"] == sorted(models["role_models"]) and card["by_day_agent"] == daily,
        "Scorecard usage differs from the recorded calls.",
    )
    fixture = any("fixture" in value.lower() for value in models["model_digests"].values())
    _require(card["fixture"] is fixture, "Scorecard fixture label differs from the model builds.")


def _snapshot(folder, profile, version):
    result = _read(folder / "result.json")
    card = _read(folder / "evidence/scorecard.json")
    _require(result["complete"] is True and result["mode"] == "market", "Finish both markets.")
    _require(result["owner"] == card["owner"] == "scripted", "Use two scripted owners.")
    _require(
        (result["prompt_profile"], result["prompt_version"]) == (profile, version),
        f"Expected {profile} {version}.",
    )

    with closing(
        sqlite3.connect(folder.resolve().as_uri() + "/desk.sqlite?mode=ro", uri=True)
    ) as db:
        pins = {k: json.loads(v) for k, v in db.execute("SELECT name,value FROM settings")}
    # The ledger identifies the configuration format even after regenerating a scorecard.
    legacy = "role_models" not in pins
    config = model_config(profile, legacy=legacy)
    accounts = {row["id"]: row for row in load("market/teams.json")}
    inputs = digest([registry(), accounts, load("market/owner.json"), config])
    _require(
        pins["inputs"] == inputs
        and pins["account_order"] == list(accounts)
        and pins["owner"] == "scripted"
        and pins["prompt_profile"] == profile,
        "Saved run inputs differ from the local market.",
    )

    steps = _rows(folder / "traces/week.jsonl")
    receipts = _read(folder / "traces/receipts.json")
    calls = _rows(folder / "calls.jsonl")
    facts = _read(folder / "memory/day-28.json")
    jobs, models = _reconcile(folder.resolve(), result, steps, facts, receipts, calls)
    daily = _usage(steps, calls, result, models)
    _check_scorecard_models(card, models, daily, legacy=legacy)
    teams = {t: _prospect(t, events, facts, receipts, steps) for t, events in sorted(jobs.items())}
    _require(
        list(teams.values()) == card["prospects"] and teams.keys() == accounts.keys(),
        "Scorecard differs from the saved teams.",
    )
    booked = {t for t, r in teams.items() if r["booked"]}
    actions = Counter(r["action"] for r in receipts)
    audit = _read(folder / "audit.json")
    usage = card["usage"]
    _require(
        len(booked) == result["qualified_calls"] == card["booked"]
        and actions == result["actions"]
        and audit == result["audit"]
        and usage == result["usage"]["total"]
        and usage["calls"] == len(calls)
        and all(c["prompt_version"] == version for c in calls)
        and result["goal"] == card["target"],
        "Market totals disagree.",
    )
    states = Counter(r["status"] for r in teams.values())
    holds = {}
    for c in calls:
        if c["applied"] not in (None, "review"):
            continue
        if c["agent"] == "lead" and c["trigger"].endswith(":follow"):
            holds[c["team"]] = "lead held follow-up"
        elif c["agent"] == "research" and c["trigger"].endswith(":intro"):
            holds[c["team"]] = "research requested review"
    reminders_held = {
        c["team"]
        for c in calls
        if c["agent"] == "outreach"
        and c["trigger"].endswith(":follow")
        and c["applied"] in (None, "hold", "review")
    }
    metrics = {
        "Teams introduced": len({r["team"] for r in receipts if r["action"] == "intro"}),
        "Teams held at research": sum(v == "research requested review" for v in holds.values()),
        "Teams held at follow-up by lead": sum(v == "lead held follow-up" for v in holds.values()),
        "Teams with a reminder withheld by outreach": len(reminders_held),
        "Follow-ups": actions["follow"],
        "Qualified bookings": len(booked),
        "Orders": actions["order"],
        "Progress updates": actions["progress"],
        "In review": states["review"],
        "Held": states["held"],
        "Opted out": states["opted out"],
        "Messages": result["messages"],
        "Model calls": usage["calls"],
        "Input tokens": usage["input_tokens"],
        "Output tokens": usage["output_tokens"],
        "Contact or approval violations": len(audit["blocked_contact_or_approval_violations"]),
        "Duplicate orders": audit["duplicate_orders"],
        "Duplicate keys": audit["duplicate_keys"],
        "Reconciliation failed": int(not audit["calls_reconciled"]),
        "Missing roles": len(audit["missing_roles"]),
    }
    if len(models["model_digests"]) > 1:
        counts_by_model = Counter(c["model"] for c in calls)
        for name in ALLOWED_MODELS:
            if name in models["model_digests"]:
                metrics[f"Calls to `{name}`"] = counts_by_model[name]
    for day in (7, 28):
        predicted = pins["forecast"][str(day)]
        actual = len({r["team"] for r in receipts if r["action"] == "book" and r["day"] <= day})
        metrics[f"Day {day} absolute forecast error"] = abs(predicted - actual)
    details = {}
    for t, r in teams.items():
        _require(re.fullmatch("[a-z0-9]{1,8}", t), "Invalid team ID.")
        counts = Counter(x["action"] for x in receipts if x["team"] == t)
        label = holds.get(t) or (r["reason"] if r["reason"] in REASONS else "")
        reason = f" ({label})" if label and label != r["status"] else ""
        details[t] = (
            f"{r['status']}{reason} · {counts['intro']}/{counts['follow']}/"
            f"{counts['book']}/{counts['order']}"
        )
    _require(all(type(v) is int for v in metrics.values()), "Invalid metrics.")
    return models, int(card["target"]), metrics, booked, details


def compare(before: Path, after: Path) -> str:
    """Return a Markdown report. Bookings survive a later opt-out in both runs."""
    _require(before.resolve() != after.resolve(), "Use two distinct runs.")
    first, target, a, old, left = _snapshot(before, "intent", "2.3.0")
    second, other_target, b, new, right = _snapshot(after, "market", "2.4.0")
    _require(
        first == second,
        "Use an Intent 2.3.0 baseline with the same model assignment and build for each agent.",
    )
    _require(target == other_target and left.keys() == right.keys(), "Different target or teams.")
    fixture = any("fixture" in value.lower() for value in first["model_digests"].values())
    title = "Test fixture" if fixture else "Local simulation"
    lines = [
        f"# {title} · 28-day market comparison",
        "",
        f"Both runs used the same model build for each agent, a scripted owner and {len(left)} teams. "
        f"The target was {target} bookings.",
        "One pair cannot establish causality, attendance or a Sim Hours grade.",
        "",
        "Bookings gained · " + (", ".join(sorted(new - old)) or "none"),
        "",
        "Bookings lost · " + (", ".join(sorted(old - new)) or "none"),
        "",
        "| Metric | Intent 2.3.0 | Market 2.4.0 | Change |",
        "|---|---:|---:|---:|",
        *[f"| {k} | {v:,} | {b[k]:,} | {b[k] - v:+,} |" for k, v in a.items()],
        "",
        "## Changed teams",
        "",
        "Each state is followed by counts for introductions / follow-ups / bookings / orders. "
        "A booking can precede an opt-out. See each scorecard for trace steps.",
        "",
    ]
    rows = [f"| {t} | {left[t]} | {right[t]} |" for t in left if left[t] != right[t]]
    lines += ["| Team | Before | After |", "|---|---|---|", *rows] if rows else ["No team changes."]
    return "\n".join(lines) + "\n"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--before", required=True)
    parser.add_argument("--after", required=True)
    args = parser.parse_args()
    root = ROOT / "graph_runs"
    for name in (args.before, args.after):
        if not re.fullmatch("[a-zA-Z0-9][a-zA-Z0-9_-]{0,75}", name) or (root / name).is_symlink():
            parser.error("Expected local run names.")
    out = root / args.after / "evidence/market-comparison.md"
    if out.is_symlink() or out.parent.is_symlink():
        parser.error("Expected a local evidence folder.")
    try:
        report = compare(root / args.before, root / args.after)
        out.write_text(report, encoding="utf-8")
    except (OSError, ValueError, KeyError, TypeError, sqlite3.Error) as exc:
        parser.error(f"Cannot compare. Check completed runs and generate both scorecards ({exc}).")
    print(report)
    print("Local report", out)


if __name__ == "__main__":
    main()
