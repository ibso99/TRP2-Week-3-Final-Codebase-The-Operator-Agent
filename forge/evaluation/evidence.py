"""Reconcile a completed synthetic market with its receipts and prepare a local owner note."""

from __future__ import annotations

import argparse
import json
import re
import sqlite3
from collections import Counter, defaultdict
from contextlib import closing
from pathlib import Path

from forge.desk import ROOT, digest, encode
from forge.evaluation.compare import call_matches_model, verified_models


def _read(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def _rows(path: Path):
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


def _require(ok, message):
    if not ok:
        raise ValueError(message)


def _jobs(folder: Path, steps, facts, receipts, calls):
    """Return the verified job history used by market comparisons."""
    summary = _read(folder / "result.json")
    jobs, _ = _reconcile(folder, summary, steps, facts, receipts, calls)
    return jobs


def _reconcile(folder: Path, summary, steps, facts, receipts, calls):
    """Use historical run data only. Refuse stale exports after a later edit or opt-out."""
    with closing(sqlite3.connect((folder / "desk.sqlite").as_uri() + "?mode=ro", uri=True)) as db:
        db.execute("BEGIN")
        models = verified_models(summary, db)
        stored = [
            dict(step=n, **json.loads(body))
            for n, body in db.execute("SELECT n,record FROM steps ORDER BY n")
        ]
        _require(stored == steps, "Trace differs from ledger. Rebuild run exports.")
        saved = db.execute("SELECT n,scope,ref,field,val,origin,day,replaced FROM facts ORDER BY n")
        actual = [
            dict(
                id=n,
                scope=s,
                ref=t,
                field=f,
                value=json.loads(v),
                source=o,
                day=d,
                replaced_by=r,
            )
            for n, s, t, f, v, o, d, r in saved
        ]
        _require(facts == actual, "Snapshot differs from ledger.")
        records = [
            json.loads(row[0]) for row in db.execute("SELECT record FROM model_calls ORDER BY n")
        ]
        _require(records == calls, "Model calls differ from the ledger.")
        for call in calls:
            _require(
                call_matches_model(call, models),
                f"Model mismatch for {call['agent']} on call {call['call']}.",
            )
        expected = json.loads(
            db.execute("SELECT value FROM settings WHERE name='account_order'").fetchone()[0]
        )
        by_team = defaultdict(list)
        for key, event, result in db.execute("SELECT job,event,result FROM jobs ORDER BY rowid"):
            _require(result is not None, "An event is still open.")
            event = json.loads(event)
            if event["team"] != "owner":
                by_team[event["team"]].append((key, event["kind"], json.loads(result)["outcome"]))
    with closing(
        sqlite3.connect((folder / "sandbox.sqlite").as_uri() + "?mode=ro", uri=True)
    ) as db:
        _require(set(by_team) == set(expected), "Some prospects have no recorded events.")
        rows = db.execute("SELECT k,body,day FROM receipts ORDER BY rowid")
        verified = [dict(day=d, key=k, **json.loads(b)) for k, b, d in rows]
        _require(receipts == verified, "Receipt export differs from the receiver.")
    _require(
        by_team and all(any(k == "intro" for _, k, _ in jobs) for jobs in by_team.values()),
        "An account is missing its introduction event.",
    )
    return by_team, models


def _usage(steps, calls, summary, models):
    traces = [s for s in steps if "model_call" in s]
    groups = defaultdict(Counter)
    for i, (step, call) in enumerate(zip(traces, calls, strict=True), start=1):
        # Older traces recorded the model name and kept the digest only in the journal.
        if "role_models" in summary or "model_digest" in step:
            _require(step.get("model_digest") == call["model_digest"], f"Wrong build on call {i}.")
        _require(
            step["model_call"] == i == call["call"]
            and all(
                step[k] == call[k]
                for k in ("day", "agent", "team", "model", "input_tokens", "output_tokens")
            )
            and step["prompt_hash"] == digest(call["messages"])
            and step["bytes"] == len(encode(step["context"]).encode()) <= step["limit"]
            and call["prompt_bytes"] == len(encode(call["messages"]).encode()),
            f"Call {i} differs from its trace or budget.",
        )
        day, agent = call["day"], call["agent"]
        usage = groups[day, agent]
        usage.update(
            calls=1,
            input_tokens=call["input_tokens"],
            output_tokens=call["output_tokens"],
            api_cost_usd=call["cost_usd"],
        )
        usage["context_limit"] = step["limit"]
        usage["max_prompt_bytes"] = max(usage["max_prompt_bytes"], call["prompt_bytes"])
        if step["bytes"] > usage["peak_context_bytes"]:
            usage["peak_context_bytes"] = step["bytes"]
            usage["peak_step"] = step["step"]
    assignments = models["role_models"]
    by_agent = summary["usage"]["by_agent"]
    _require(
        set(by_agent) == set(assignments), "Usage and model assignments cover different roles."
    )
    for k in ("calls", "input_tokens", "output_tokens", "api_cost_usd"):
        _require(
            summary["usage"]["total"][k] == sum(row[k] for row in groups.values()),
            f"Run totals differ for {k}.",
        )
        for role, totals in by_agent.items():
            actual = sum(row[k] for (_, agent), row in groups.items() if agent == role)
            _require(totals[k] == actual, f"Usage differs for {role} ({k}).")
    return [
        dict(day=day, agent=agent, model=assignments[agent], **row)
        for (day, agent), row in sorted(groups.items())
    ]


def _context_comparison(steps):
    """Hold call count fixed and compare to forwarding current and prior fields within each job."""
    by_job = defaultdict(dict)
    actual = shared = overruns = 0
    for step in steps:
        if "model_call" not in step:
            continue
        job = by_job[(step["team"], step["trigger"])]
        job.update(step["context"])
        size = len(encode(job).encode())
        actual += step["bytes"]
        shared += size
        overruns += size > step["limit"]
    return dict(scoped_bytes=actual, shared_bytes=shared, shared_overruns=overruns)


def _terms(receipts, facts):
    """Look up the applicable offer on the simulated day of each commercial action."""
    offers = [f for f in facts if f["scope"] == "business" and f["field"] == "offer"]
    verified = []
    for row in receipts:
        if row["action"] not in {"quote", "order", "discount", "intro"}:
            continue
        fact = max(
            (f for f in offers if f["ref"] == row["product"] and f["day"] <= row["day"]),
            key=lambda f: (f["day"], f["id"]),
        )
        offer = fact["value"]
        _require(row["revision"] == offer["revision"], "Stale product revision.")
        if row["action"] == "intro":
            _require(
                row["claim"] == offer["claim"] and row["source"] == offer["evidence"],
                "Intro cannot be traced to approved evidence.",
            )
        else:
            _require(row["usd"] == offer["usd"], "Incorrect price on commercial receipt.")
        verified.append(
            dict(
                receipt=row["key"],
                day=row["day"],
                offer_fact=fact["id"],
                revision=offer["revision"],
                evidence=offer["evidence"],
            )
        )
    return verified


def _outcome(permission, actions, jobs):
    key, _, outcome = next(
        (
            j
            for j in reversed(jobs)
            if j[2]
            not in {
                "contact blocked",
                "no eligible introduction",
                "ineligible",
                "no pilot due",
            }
        ),
        jobs[0],
    )
    if permission == "stop":
        return "opted out", "Contact suppressed", key
    if permission == "declined":
        return "declined", "Prospect declined", key
    if permission == "review":
        return "review", outcome, key
    if outcome in {
        "refused",
        "never",
        "insufficient budget or discovery",
        "delivery held",
        "reminder held",
        "no authorized outreach",
        "review",
    }:
        return "held", outcome, key
    if "book" in actions:
        return "booked", "Calendar receipt recorded", key
    if "progress" in actions:
        return "pilot updated", "Status sent, release unconfirmed", key
    if "order" in actions:
        return "pilot pending", "Order accepted, no progress receipt", key
    if "quote" in actions:
        return "quoted", "No order or booking recorded", key
    if "intro" in actions:
        return "stalled", "No further commitment recorded", key
    return "unreached", outcome, key


def _prospect(team, jobs, facts, receipts, steps):
    saved = {
        f["field"]: f
        for f in facts
        if f["ref"] == team and f["scope"] == "prospect" and f["replaced_by"] is None
    }
    permission = saved["permission"]
    records = [r for r in receipts if r["team"] == team]
    actions = {r["action"] for r in records}
    status, reason, job = _outcome(permission["value"], actions, jobs)
    booked = "book" in actions
    if booked:
        slot = next(r for r in records if r["action"] == "book")
        _require(
            slot["slot"]
            and saved["fit"]["value"] == slot["product"]
            and saved["consent"]["value"] is True
            and saved["decision"]["value"]
            and any(
                f["scope"] == "work"
                and f["ref"] == slot["slot"]
                and f["field"] == "booked"
                and f["value"] == team
                and f["replaced_by"] is None
                for f in facts
            ),
            "Booking lacks qualifying evidence.",
        )
    return dict(
        team=team,
        status=status,
        reason=reason,
        job=job,
        booked=booked,
        fact_ids={
            k: f["id"]
            for k, f in saved.items()
            if k in {"permission", "decision", "fit", "consent", "signed"}
        },
        receipt_keys=[r["key"] for r in records],
        steps=[s["step"] for s in steps if s["team"] == team],
    )


def _note(card):
    teams = card["prospects"]
    totals = card["usage"]
    prefix = "Test fixture" if card["fixture"] else "Local simulation"
    sizes = card["context_comparison"]
    lines = [
        f"# {prefix} · day 28",
        "",
        f"{card['booked']} of {len(teams)} teams have a qualifying calendar receipt. "
        f"The local target was {card['target']}. The count measures bookings. Attendance is unknown.",
        f"Owner decisions were {card['owner']}. No live customer actions or Sim Hours score are measured.",
        "",
        "## Owner review",
        "",
        "Keep opt-outs and declines closed. Resolve held work before any new action. "
        "Check pilot receipts before offering a delivery date. A progress update does not establish release.",
        "",
        "| Team | End state | Evidence or reason | Last trace step |",
        "|---|---|---|---:|",
    ]
    for team in teams:
        last = team["steps"][-1] if team["steps"] else "—"
        lines.append(f"| {team['team']} | {team['status']} | {team['reason']} | {last} |")
    lines += [
        "",
        "## Forecast and evidence",
        "",
        *[
            f"- Day {r['day']} forecast was {r['predicted']}. Actual bookings reached {r['observed']} (trace step {r['step']})."
            for r in card["forecasts"]
        ],
        f"- Verified {len(card['commercial_evidence'])} introductory and commercial receipts against the offer in effect on their day.",
        "",
        "## Workload",
        "",
        f"{totals['calls']} model calls used {totals['input_tokens']} input and "
        f"{totals['output_tokens']} output tokens. Local API fees were USD {totals['api_cost_usd']}. "
        "Compute and electricity costs were not measured.",
        "",
        "| Agent | Assigned model | Calls | Input | Output | Peak context / limit (bytes) | Trace step |",
        "|---|---|---:|---:|---:|---:|---:|",
    ]
    for role in sorted(card["roles"]):
        model = card["role_models"][role]
        rows = [r for r in card["by_day_agent"] if r["agent"] == role]
        if not rows:
            lines.append(f"| {role} | `{model}` | 0 | 0 | 0 | No activity | — |")
            continue
        peak = max(rows, key=lambda r: r["peak_context_bytes"])
        counts = [sum(row[k] for row in rows) for k in ("calls", "input_tokens", "output_tokens")]
        lines.append(
            f"| {role} | `{model}` | {counts[0]} | {counts[1]} | {counts[2]} | "
            f"{peak['peak_context_bytes']} / {peak['context_limit']} | {peak['peak_step']} |"
        )
    lines += [
        "",
        f"Role-specific inputs used {sizes['scoped_bytes']:,} bytes. Passing all fields collected so far within each job would use "
        f"{sizes['shared_bytes']:,} bytes and exceed the role limit {sizes['shared_overruns']} times. "
        "This comparison reserializes the same inputs without changing the number of calls. It measures context size only.",
        "",
        "See `scorecard.json` for the active days by agent, receipt keys, fact IDs and all trace steps. "
        "Resolve them in the run’s `traces/receipts.json`, `memory/day-28.json` and `traces/week.jsonl`. "
        "Job IDs refer to the jobs table in `desk.sqlite`. A team may have an earlier booking and a later stop.",
        "",
    ]
    return "\n".join(lines)


def generate(folder: Path):
    folder = folder.resolve()
    summary = _read(folder / "result.json")
    _require(
        summary["mode"] == "market" and summary["complete"] is True,
        "Finish a 28-day market first.",
    )
    steps = _rows(folder / "traces/week.jsonl")
    receipts = _read(folder / "traces/receipts.json")
    facts = _read(folder / "memory/day-28.json")
    calls = _rows(folder / "calls.jsonl")
    jobs, models = _reconcile(folder, summary, steps, facts, receipts, calls)
    prospects = [_prospect(t, events, facts, receipts, steps) for t, events in sorted(jobs.items())]
    booked = sum(team["booked"] for team in prospects)
    _require(
        booked == summary["qualified_calls"],
        "Qualified booking count differs from the ledger.",
    )
    card = dict(
        **models,
        fixture=any("fixture" in value.lower() for value in models["model_digests"].values()),
        owner=summary["owner"],
        booked=booked,
        target=summary["goal"],
        prospects=prospects,
        states=dict(Counter(t["status"] for t in prospects)),
        roles=sorted(models["role_models"]),
        usage=summary["usage"]["total"],
        by_day_agent=_usage(steps, calls, summary, models),
        commercial_evidence=_terms(receipts, facts),
        forecasts=[
            dict(day=s["day"], step=s["step"], **s["context"])
            for s in steps
            if s["trigger"] == "forecast.review"
        ],
        context_comparison=_context_comparison(steps),
    )
    out = folder / "evidence"
    out.mkdir(exist_ok=True, mode=0o700)
    (out / "owner.md").write_text(_note(card), encoding="utf-8")
    (out / "scorecard.json").write_text(json.dumps(card, indent=2) + "\n", encoding="utf-8")
    return card


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run", required=True)
    args = parser.parse_args()
    folder = ROOT / "graph_runs" / args.run
    if not re.fullmatch("[a-zA-Z0-9][a-zA-Z0-9_-]{0,75}", args.run) or folder.is_symlink():
        parser.error("Expected a local run name.")
    try:
        card = generate(folder)
    except (OSError, ValueError, KeyError, TypeError, sqlite3.Error) as exc:
        parser.error(f"Cannot verify completed run ({exc}).")
    print("Local report", folder / "evidence/owner.md")
    print("States", card["states"])


if __name__ == "__main__":
    main()
