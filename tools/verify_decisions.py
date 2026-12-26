"""Rebuild the trial ledger from recorded choices and rescore the local evaluation offline."""

import argparse
import csv
import hashlib
import io
import os
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from tools.replay_market5 import ROOT, drive_recording, offline, read, require

DEST = ROOT / "evals/revision"
RECORDING_SHA = "21ea13da3ad73924a91898ce42dc10bfe5c7f0fcef2a5513ec14d8a499e58dd2"
PLAN = {
    "market5-eval": [
        ("core", "judgments.json", 14, 3),
        ("pricing", "pricing/judgments.json", 8, 1),
    ],
    "dualpilot2-probes": [("handoff", "judgments.json", 8, 1)],
}


def check_trials(rows, cases, repeats):
    """A case passes only if every required trial was present and correct."""
    groups = {}
    for row in rows:
        trials = groups.setdefault(row["case"], {})
        n = row["trial"]
        require(type(n) is int and 1 <= n <= repeats and n not in trials, "Invalid trial number.")
        if trials:
            first = next(iter(trials.values()))
            require(
                (first["role"], first["expected"]) == (row["role"], row["expected"]),
                "Reference changed.",
            )
        trials[n] = row
        for column, flag in (("choice", "raw_pass"), ("applied", "guarded_pass")):
            require(row[flag] is (row[column] in row["expected"]), "Incorrect judgment.")
    require(len(groups) == cases and len(rows) == repeats * cases, "Missing or extra cases.")
    return {
        flag: sum(all(r[flag] for r in group.values()) for group in groups.values())
        for flag in ("raw_pass", "guarded_pass")
    }


def rebuild(root):
    from forge.evaluation.langsmith_local import evaluate_saved

    source = DEST / "recorded-probes.json"
    require(
        hashlib.sha256(source.read_bytes()).hexdigest() == RECORDING_SHA, "Probe archive changed."
    )
    runs = read(source)["runs"]
    require(runs.keys() == PLAN.keys(), "Unexpected run set.")
    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\n")
    writer.writerow(
        (
            "run",
            "call",
            "suite",
            "case",
            "trial",
            "role",
            "model",
            "expected",
            "choice",
            "applied",
            "raw_pass",
            "guarded_pass",
            "input_tokens",
            "output_tokens",
        )
    )
    for name, suites in PLAN.items():
        source_dir = ROOT / "evals/market5" / name
        original = read(source_dir / "result.json")
        folder = root / name
        drive_recording(folder, original, runs[name])
        replay = read(folder / "result.json")
        require(replay["checks"] == original["checks"], f"Check totals differ for {name}.")
        for group in ("by_agent", "by_day"):
            for key, values in original["usage"][group].items():
                require(
                    replay["usage"][group][key] == dict(values, elapsed_ms=0), "Usage mismatch."
                )
        if name == "market5-eval":
            require(
                evaluate_saved(folder) == read(source_dir / "langsmith-local.json"),
                "Score mismatch.",
            )
        i = 0
        for suite, path, cases, repeats in suites:
            rows = read(folder / path)
            passed = check_trials(rows, cases, repeats)
            for flag, score in passed.items():
                key = ("supplemental_" if suite == "pricing" else "") + flag
                require(original["checks"][key] == f"{score}/{cases}", "Case score mismatch.")
            for row in rows:
                agent, model, _, choice, inputs, outputs = runs[name]["rows"][i]
                require(agent == row["role"] and choice == row["choice"], "Call order changed.")
                i += 1
                writer.writerow(
                    (
                        name,
                        i,
                        suite,
                        row["case"],
                        row["trial"],
                        agent,
                        model,
                        "|".join(row["expected"]),
                        choice,
                        row["applied"],
                        int(row["raw_pass"]),
                        int(row["guarded_pass"]),
                        inputs,
                        outputs,
                    )
                )
            print(
                f"{suite} | {cases} cases x {repeats} = {len(rows)} trials | all repeats correct: {passed}"
            )
        require(i == len(runs[name]["rows"]), "Unmatched calls.")
    return buffer.getvalue()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--write", action="store_true", help="Regenerate probe-trials.csv.")
    args = parser.parse_args()
    sys.addaudithook(offline)
    for key in (
        "FORGEFLOW_TRACING",
        "LANGSMITH_TRACING",
        "LANGCHAIN_TRACING",
        "LANGCHAIN_TRACING_V2",
    ):
        os.environ[key] = "false"
    with TemporaryDirectory() as tmp:
        result = rebuild(Path(tmp))
    target = DEST / "probe-trials.csv"
    require(target.resolve() == target, "Refusing a symbolic link.")
    if args.write:
        target.write_text(result, encoding="utf-8")
    require(target.read_text(encoding="utf-8") == result, "Probe ledger mismatch.")
    print("PASS  Recorded choices only. No fresh inference or hosted evaluation.")


if __name__ == "__main__":
    main()
