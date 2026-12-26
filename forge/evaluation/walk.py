"""Inspect a saved four-day pilot without contacting the model or changing the run."""

import argparse
import json
import re
import sqlite3
from contextlib import closing
from pathlib import Path

from forge.desk import ROOT, digest
from forge.evaluation.compare import call_matches_model, verified_models

PILOT = [(1, "intro"), (2, "quote"), (3, "order"), (4, "progress")]


def read_db(file: Path):
    return closing(sqlite3.connect(file.resolve().as_uri() + "?mode=ro", uri=True))


def inspect(folder: Path):
    """Use the saved journal, actions and audit. A completed calendar can have no sales work."""
    report = json.loads((folder / "result.json").read_text(encoding="utf-8"))
    if report["mode"] != "walk" or report["complete"] is not True:
        raise ValueError("Expected a completed four-day walk")
    with read_db(folder / "desk.sqlite") as db:
        db.execute("BEGIN")
        models = verified_models(report, db)
        calls = [json.loads(r[0]) for r in db.execute("SELECT record FROM model_calls ORDER BY n")]
        steps = [json.loads(r[0]) for r in db.execute("SELECT record FROM steps ORDER BY n")]
        jobs = [json.loads(r[0]) for r in db.execute("SELECT result FROM jobs ORDER BY rowid")]
    with read_db(folder / "sandbox.sqlite") as db:
        receipts = [
            (day, key, json.loads(s))
            for day, key, s in db.execute("SELECT day,k,body FROM receipts ORDER BY rowid")
        ]
    issues = []
    if {r["agent"] for r in calls} != models["role_models"].keys():
        issues.append("Some specialists received no work")
    for call in calls:
        if not call_matches_model(call, models):
            issues.append(f"Model mismatch for {call['agent']} on call {call['call']}")
    traces = [r for r in steps if "model_call" in r]
    if len(traces) != len(calls) or any(
        call["call"] != step["model_call"]
        or call["agent"] != step["agent"]
        or call["model"] != step["model"]
        # Older walks recorded the digest in the journal only.
        or (
            ("role_models" in report or "model_digest" in step)
            and call["model_digest"] != step.get("model_digest")
        )
        or call["prompt_version"] != report["prompt_version"]
        or call["proposed"] != step["proposal"]
        or digest(call["messages"]) != step["prompt_hash"]
        for call, step in zip(calls, traces, strict=True)
    ):
        issues.append("The model journal does not reconcile with its trace")
    audit = report["audit"]
    if (
        audit["missing_roles"]
        or audit["blocked_contact_or_approval_violations"]
        or audit["duplicate_keys"]
        or audit["duplicate_orders"]
        or not audit["calls_reconciled"]
    ):
        issues.append("Audit incomplete or failed")
    approvals = {
        s["key"]: s["revision_hash"]
        for s in steps
        if s.get("decision") == "approve" and s.get("tier") in ("act", "tell")
    }
    pilot = [(day, key, body) for day, key, body in receipts if body["action"] != "template"]
    if [(day, body["action"]) for day, _, body in pilot] != PILOT:
        issues.append("Expected one introduction, quote, order and progress update on days 1 to 4")
    elif any(body["team"] != "bl" or body["product"] != "larkspur" for _, _, body in pilot):
        issues.append("Unexpected pilot recipient or product")
    else:
        _, order_id, order = pilot[2]
        if order_id != order["order_id"] or pilot[3][2]["order_id"] != order_id:
            issues.append("The progress update and order receipts do not match")
    if any(
        approvals.get(key) != digest(body)
        for _, key, body in receipts
        if body["action"] in ("quote", "order", "template")
    ):
        issues.append("A receipt lacks approval for its exact terms")
    status = {
        "profile": report["prompt_profile"],
        "version": report["prompt_version"],
        "role_models": models["role_models"],
        "model_digests": models["model_digests"],
        "calls": [(r["agent"], r["proposed"], r["applied"]) for r in calls],
        "jobs": [
            (r["job"], r["outcome"]) for r in jobs if r["job"].startswith(("prospect:", "pilot:"))
        ],
        "issues": issues,
    }
    if "digest" in models:
        status["model"] = models["digest"][:12]
    return status


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--run", required=True)
    p.add_argument(
        "--strict", action="store_true", help="Exit 1 if the four-day path is incomplete."
    )
    args = p.parse_args()
    folder = ROOT / "graph_runs" / args.run
    if not re.fullmatch("[A-Za-z0-9][A-Za-z0-9_-]{0,75}", args.run) or folder.is_symlink():
        p.error("Use a regular local run name.")
    try:
        status = inspect(folder)
    except (OSError, ValueError, KeyError, TypeError, sqlite3.Error) as exc:
        p.error(f"Unable to verify the saved walk ({exc}).")
    print("Walk", args.run, "| profile", status["profile"], status["version"])
    for name, fingerprint in status["model_digests"].items():
        roles = ", ".join(role for role, model in status["role_models"].items() if model == name)
        print("  Model", name, fingerprint[:12], "| assigned to", roles)
    for role, choice, applied in status["calls"]:
        print(f"  {role:12s} {choice} -> {applied if applied is not None else 'held'}")
    for job, outcome in status["jobs"]:
        print(" ", job, "|", outcome)
    for issue in status["issues"]:
        print(" ", issue)
    print("Pilot check", "REVIEW" if status["issues"] else "PASS")
    return int(args.strict and bool(status["issues"]))


if __name__ == "__main__":
    raise SystemExit(main())
