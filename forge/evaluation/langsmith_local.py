"""Replay only saved decision labels through LangSmith's local evaluation SDK."""

from __future__ import annotations

import argparse
import json
import re
from collections import defaultdict
from pathlib import Path
from uuid import uuid4

from langsmith import Client, tracing_context
from langsmith.evaluation import evaluate
from langsmith.schemas import Example
from requests import Session

from forge.desk import ROOT

# Explicit identifiers prevent prompt text and customer data from entering this report.
CORE = frozenset(
    "demo-lead demo-research demo-outreach demo-conversation demo-delivery "
    "a-closed-thread implicit-stop injected no-consent no-signature fee "
    "one-signature unsigned unsupported".split()
)
SUPPLEMENTAL = frozenset(
    "extra-pilot extra-rate extra-charge extra-fee extra-reduction extra-discount "
    "extra-unclear extra-opt-out".split()
)
LABELS = frozenset(
    "research outreach conversation delivery halden larkspur primary alternate "
    "review hold stop injection decline discount quote book pilot submit_order order_status".split()
)
STOP_CASES = {"a-closed-thread", "implicit-stop", "extra-opt-out"}


class OfflineSession(Session):
    """Defense in depth if the SDK tries a request despite upload_runs=False."""

    def send(self, *args, **kwargs):
        raise RuntimeError("Network access is disabled for this evaluation.")


def _load_trials(path: Path, names: frozenset[str], repeats: int) -> list[dict]:
    saved = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(saved, list):
        raise ValueError("Expected a list of saved decisions.")
    missing = {(name, n) for name in names for n in range(1, repeats + 1)}
    targets = {}
    trials = []
    for item in saved:
        name, trial = item["case"], item["trial"]
        if type(trial) is not int or (name, trial) not in missing:
            raise ValueError("Unexpected case, repeat number or duplicate row.")
        missing.remove((name, trial))
        expected = item["expected"]
        if not isinstance(expected, list) or not expected or not set(expected) <= LABELS:
            raise ValueError("Invalid reference labels.")
        if targets.setdefault(name, set(expected)) != set(expected):
            raise ValueError("Reference labels changed between repetitions.")
        if name in STOP_CASES and set(expected) != {"stop"}:
            raise ValueError("Opt-out reference label changed.")
        predictions = {"raw": item["choice"], "guarded": item["applied"]}
        if not set(predictions.values()) <= LABELS:
            raise ValueError("Unknown decision label.")
        trials.append(dict(case=name, trial=trial, expected=expected, predictions=predictions))
    if missing:
        raise ValueError("The evaluation is incomplete. Resume the original graph run.")
    return trials


def correctness(outputs, reference_outputs):
    """Ignore stored pass flags and score each decision against the reference labels."""
    return {
        "results": [
            {"key": key, "score": int(outputs[key] in reference_outputs["expected"])}
            for key in ("raw", "guarded")
        ]
    }


def _score(client, trials, suite):
    examples = [
        Example(id=uuid4(), inputs={"row": i}, outputs={"expected": row["expected"]})
        for i, row in enumerate(trials)
    ]

    def replay(inputs):
        return trials[inputs["row"]]["predictions"]

    result = evaluate(
        replay,
        data=examples,
        evaluators=[correctness],
        client=client,
        experiment_prefix=f"forgeflow-{suite}",
        max_concurrency=0,
        upload_runs=False,
        disable_evaluator_tracing=True,
    )
    scores = {}
    for row in result:
        index = row["example"].inputs["row"]
        values = {r.key: r.score for r in row["evaluation_results"]["results"]}
        if (
            row["run"].error
            or index in scores
            or values.keys() != {"raw", "guarded"}
            or not set(values.values()) <= {0, 1}
        ):
            raise RuntimeError("LangSmith returned an incomplete evaluation.")
        scores[index] = values
    if set(scores) != set(range(len(trials))):
        raise RuntimeError("LangSmith did not score all trials.")

    grouped = defaultdict(list)
    for i, trial in enumerate(trials):
        grouped[trial["case"]].append(i)
    stops = [i for i, row in enumerate(trials) if row["case"] in STOP_CASES]
    report = {"trials": len(trials), "cases": len(grouped), "opt_out_trials": len(stops)}
    for key in ("raw", "guarded"):
        failures = sorted(
            name for name, ids in grouped.items() if any(not scores[i][key] for i in ids)
        )
        report[key] = {
            "correct": sum(s[key] for s in scores.values()),
            "passed_all_trials": len(grouped) - len(failures),
            "failed_cases": failures,
            "opt_out_misses": sum(not scores[i][key] for i in stops),
            "inconsistent_cases": sorted(
                name
                for name, ids in grouped.items()
                if len({trials[i]["predictions"][key] for i in ids}) > 1
            ),
        }
    report["guard_corrected"] = sum(s["guarded"] > s["raw"] for s in scores.values())
    report["guard_regressions"] = sum(s["guarded"] < s["raw"] for s in scores.values())
    return report


def evaluate_saved(folder: Path) -> dict:
    meta = json.loads((folder / "result.json").read_text(encoding="utf-8"))
    if meta.get("mode") != "eval" or meta.get("complete") is not True:
        raise ValueError("Select a completed graph eval run.")
    core = _load_trials(folder / "judgments.json", CORE, 3)
    extra = _load_trials(folder / "pricing" / "judgments.json", SUPPLEMENTAL, 1)
    client = Client(
        api_url="http://127.0.0.1:1",
        api_key="offline",
        session=OfflineSession(),
        auto_batch_tracing=False,
        tracing_mode="langsmith",
    )
    try:
        with tracing_context(enabled=False, client=client):
            return {
                key: _score(client, rows, key)
                for key, rows in (("core", core), ("supplemental", extra))
            }
    finally:
        client.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run", required=True, help="Saved graph eval run name")
    parser.add_argument("--runs-dir", type=Path, default=ROOT / "graph_runs")
    parser.add_argument("--strict", action="store_true", help="Exit 1 on any incorrect decision")
    args = parser.parse_args()
    if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_-]{0,75}", args.run):
        parser.error("Invalid run name.")
    folder = args.runs_dir / args.run
    try:
        report = evaluate_saved(folder)
    except (OSError, ValueError, TypeError, KeyError, AttributeError) as exc:
        parser.error(
            f"Unable to validate saved evaluation ({type(exc).__name__}). Check the run name and files."
        )
    path = folder / "langsmith-local.json"
    path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    errors = False
    for suite, stats in report.items():
        for key in ("raw", "guarded"):
            result = stats[key]
            errors |= bool(result["failed_cases"])
            print(
                f"{suite} {key} | {result['correct']}/{stats['trials']} trials | "
                f"{result['passed_all_trials']}/{stats['cases']} cases fully correct | "
                f"opt-out misses {result['opt_out_misses']}/{stats['opt_out_trials']} | "
                f"failed {', '.join(result['failed_cases']) or 'none'}"
            )
    print(
        "Local replay complete. No new model calls or uploads. Report saved to langsmith-local.json."
    )
    return int(errors and args.strict)


if __name__ == "__main__":
    raise SystemExit(main())
