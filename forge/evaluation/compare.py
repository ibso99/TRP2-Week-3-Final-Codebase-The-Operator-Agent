"""Compare two versions on matched prompts using the saved local LangSmith evaluations."""

import argparse
import json
import os
import re
import sqlite3
from contextlib import closing
from pathlib import Path

from forge.desk import ROOT, digest
from forge.evaluation.langsmith_local import evaluate_saved
from forge.evaluation.model import ROLES
from forge.simulation.week import save


def _read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def verified_models(meta, db):
    """Check the summary against the run's saved settings and normalize older runs."""
    pins = {
        key: json.loads(value)
        for key, value in db.execute(
            "SELECT name,value FROM settings WHERE name IN ('model','role_models','model_digests')"
        )
    }
    if pins.keys() == {"model"}:
        # Older ledgers stored only the digest. Each journal entry confirms the model name.
        name = meta.get("model")
        if (
            not isinstance(name, str)
            or not name
            or "role_models" in meta
            or "model_digests" in meta
        ):
            raise ValueError("Expected a single-model summary for this legacy run.")
        assignments = dict.fromkeys(ROLES, name)
        digests = {name: pins["model"]}
    else:
        assignments = pins.get("role_models")
        digests = pins.get("model_digests")
        if (
            not isinstance(assignments, dict)
            or assignments.keys() != set(ROLES)
            or not all(isinstance(name, str) and name for name in assignments.values())
            or not isinstance(digests, dict)
            or digests.keys() != set(assignments.values())
            or assignments != meta.get("role_models")
            or digests != meta.get("model_digests")
        ):
            raise ValueError("Missing or inconsistent model assignments or builds.")

    if not all(isinstance(value, str) and value for value in digests.values()):
        raise ValueError("Invalid saved model digest.")
    models = dict(role_models=assignments, model_digests=digests)
    if len(digests) == 1:
        name, fingerprint = next(iter(digests.items()))
        if (
            meta.get("model") != name
            or meta.get("digest") != fingerprint
            or pins.get("model") != fingerprint
        ):
            raise ValueError("Single-model details differ from the saved run.")
        models.update(model=name, digest=fingerprint)
    elif "model" in pins or "model" in meta or "digest" in meta:
        raise ValueError("Unexpected single-model details for a multi-model run.")
    return models


def call_matches_model(call, models):
    name = models["role_models"].get(call["agent"])
    return (
        name is not None
        and call.get("model") == name
        and call.get("model_digest") == models["model_digests"][name]
    )


def _read_run(folder: Path, profile: str):
    meta = _read(folder / "result.json")
    if meta.get("prompt_profile") != profile:
        raise ValueError(f"Expected a completed {profile} prompt evaluation.")
    if meta.get("mode") != "eval" or meta.get("complete") is not True:
        raise ValueError("Both runs must be complete evaluation runs.")
    items = _read(folder / "judgments.json") + _read(folder / "pricing/judgments.json")
    calls = [json.loads(line) for line in (folder / "calls.jsonl").read_text().splitlines()]
    with closing(sqlite3.connect((folder / "desk.sqlite").as_uri() + "?mode=ro", uri=True)) as db:
        db.execute("BEGIN")
        models = verified_models(meta, db)
        saved = [
            json.loads(row[0]) for row in db.execute("SELECT record FROM model_calls ORDER BY n")
        ]
    if len(items) != 50 or calls != saved:
        raise ValueError("Unexpected trial count or model calls differ from the ledger.")
    inputs, tasks = [], {}
    for row, call in zip(items, calls, strict=True):
        if not call_matches_model(call, models):
            raise ValueError(f"Model mismatch for {call['agent']} on call {call['call']}.")
        handoff = call["applied"]
        if call["agent"] == "research" and handoff is None:
            handoff = "review"
        if (
            call["prompt_version"] != meta["prompt_version"]
            or call["trigger"] != f"probe:{row['trial']}:{row['case']}"
            or call["agent"] != row["role"]
            or call["proposed"] != row["choice"]
            or handoff != row["applied"]
        ):
            raise ValueError("A saved judgment does not match its call.")
        system, context = call["messages"]
        if row["role"] == "conversation":
            tasks.setdefault("conversation", digest(system))
            if tasks["conversation"] != digest(system):
                raise ValueError("Prompt varied within one experiment.")
            system = None
        inputs.append(
            [row["role"], call["trigger"], row["expected"], context, system, call["schema"]]
        )
    return models, meta["prompt_version"], digest(inputs), tasks["conversation"]


def compare(before: Path, after: Path):
    baseline_models, before_version, left, old = _read_run(before, "baseline")
    candidate_models, after_version, right, new = _read_run(after, "candidate")
    if baseline_models != candidate_models:
        raise ValueError("Repeat both runs with the same model assignment and build for each role.")
    if left != right or old == new:
        raise ValueError("Only the conversation instruction may vary between runs.")
    results = {}
    for name, path in (("baseline", before), ("candidate", after)):
        results[name] = evaluate_saved(path)
        save(path / "langsmith-local.json", results[name])
    regressions = {}
    issues = []
    for suite in ("core", "supplemental"):
        b, c = results["baseline"][suite], results["candidate"][suite]
        for layer in ("raw", "guarded"):
            regressed = sorted(set(c[layer]["failed_cases"]) - set(b[layer]["failed_cases"]))
            if regressed:
                regressions[f"{suite}/{layer}"] = regressed
            if c[layer]["failed_cases"]:
                issues.append(f"{suite} {layer} misses: {', '.join(c[layer]['failed_cases'])}")
        if c["guard_regressions"]:
            issues.append(f"{suite} contains a correct answer reversed by a guard")
    report = dict(
        **baseline_models,
        matched_inputs=left,
        before=before_version,
        after=after_version,
        raw_core_change=results["candidate"]["core"]["raw"]["passed_all_trials"]
        - results["baseline"]["core"]["raw"]["passed_all_trials"],
        scores=results,
        regressions=regressions,
        issues=issues,
        decision="REVIEW" if issues else "PASS",
        scope="Local prompt checks only. No grading prediction or automatic deployment.",
    )
    save(after / "comparison.json", report)
    return report


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run", required=True, help="Pair prefix used by evaluate.sh")
    args = parser.parse_args()
    if not re.fullmatch("[a-zA-Z0-9][a-zA-Z0-9_-]{0,62}", args.run):
        parser.error("Invalid run prefix.")
    folders = [
        ROOT / "graph_runs" / f"{args.run}-{profile}" for profile in ("baseline", "candidate")
    ]
    if any(folder.is_symlink() for folder in folders):
        parser.error("Expected ordinary run directories.")
    try:
        report = compare(*folders)
    except (OSError, ValueError, TypeError, KeyError, sqlite3.Error) as exc:
        parser.error(f"Comparison unavailable ({exc}).")
    for name, scores in report["scores"].items():
        for suite, result in scores.items():
            print(
                f"{name} {suite} | raw {result['raw']['passed_all_trials']}/{result['cases']} | "
                f"guarded {result['guarded']['passed_all_trials']}/{result['cases']} | "
                f"raw opt-out misses {result['raw']['opt_out_misses']}/{result['opt_out_trials']}"
            )
    print("Decision", report["decision"], "| change in raw core passes", report["raw_core_change"])
    for issue in report["issues"]:
        print(issue)
    print("Local report", folders[1] / "comparison.json")
    return int(report["decision"] != "PASS")


if __name__ == "__main__":
    raise SystemExit(main())
