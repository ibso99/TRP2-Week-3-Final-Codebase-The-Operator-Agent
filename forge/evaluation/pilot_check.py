"""Verify the new walk and its separate decision probes, including when replaying a run."""

import argparse
import json
import re
import sqlite3

from forge.desk import ROOT, registry
from forge.evaluation.compare import call_matches_model, verified_models
from forge.evaluation.handoffs import handoff_cases
from forge.evaluation.walk import inspect, read_db


def verify(walk, probes):
    result = inspect(walk)
    problems = list(result["issues"])
    if ("conversation", "pilot", "pilot") not in result["calls"]:
        problems.append("No accepted signing report on the pilot path")
    meta = json.loads((walk / "result.json").read_text())
    extra = json.loads((probes / "result.json").read_text())
    if (
        meta["owner"] != "scripted"
        or result["profile"] != "intent"
        or extra["mode"] != "handoffs"
        or extra["complete"] is not True
        or extra["prompt_profile"] != result["profile"]
        or extra["prompt_version"] != result["version"]
    ):
        raise ValueError("Use a scripted walk and completed handoffs with the same intent profile.")
    with read_db(probes / "sandbox.sqlite") as db:
        if db.execute("SELECT count(*) FROM receipts").fetchone()[0]:
            raise ValueError("The diagnostic probes unexpectedly created an effect.")
    with read_db(probes / "desk.sqlite") as db:
        db.execute("BEGIN")
        models = verified_models(extra, db)
        # The probes exercise only three roles, but both runs must share the full assignment.
        if models["role_models"] != result["role_models"]:
            raise ValueError("Model assignments differ between the walk and handoff probes.")
        if models["model_digests"] != result["model_digests"]:
            raise ValueError("Model builds differ between the walk and handoff probes.")
        calls = [
            json.loads(row[0]) for row in db.execute("SELECT record FROM model_calls ORDER BY n")
        ]
    rows = json.loads((probes / "judgments.json").read_text())
    config = registry()
    offer = next(p for p in config["products"] if p["id"] == "larkspur")
    references = handoff_cases(offer, config["owner"])
    if len(rows) != len(calls) or len(rows) != len(references):
        raise ValueError("The probe set or its call history is incomplete.")
    for row, call, (label, role, _, good) in zip(rows, calls, references, strict=True):
        if (
            row["case"] != label
            or row["expected"] != sorted(good)
            or row["role"] != role
            or call["agent"] != role
            or row["trial"] != 1
        ):
            raise ValueError("The probe reference or role changed.")
        if not call_matches_model(call, models):
            raise ValueError(f"Model mismatch for {role} on probe {label}.")
        if (
            row["choice"] != call["proposed"]
            or row["applied"] != call["applied"]
            or call["trigger"] != f"probe:1:{label}"
            or call["prompt_version"] != result["version"]
        ):
            raise ValueError("The saved probe decisions differ from the model journal.")
        if row["choice"] not in row["expected"] or row["applied"] not in row["expected"]:
            problems.append(
                f"{label} | {row['choice']} -> {row['applied']} | expected {row['expected'][0]}"
            )
    return problems


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run", required=True)
    args = parser.parse_args()
    folders = [ROOT / "graph_runs" / (args.run + suffix) for suffix in ("", "-probes")]
    if not re.fullmatch("[A-Za-z0-9][A-Za-z0-9_-]{0,60}", args.run) or any(
        f.is_symlink() for f in folders
    ):
        parser.error("Use a simple local walk name.")
    try:
        issues = verify(*folders)
    except (OSError, ValueError, TypeError, KeyError, sqlite3.Error) as exc:
        parser.error(f"Cannot reconcile the two runs ({exc}).")
    for issue in issues:
        print(" ", issue)
    print("Walk and handoffs", "REVIEW" if issues else "PASS")
    return int(bool(issues))


if __name__ == "__main__":
    raise SystemExit(main())
