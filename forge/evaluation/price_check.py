"""Repeat the unchanged Phase 2 evaluation and separately test new pricing messages."""

import json
import os
import sys
from datetime import datetime, timezone
from tempfile import TemporaryDirectory

from forge.agents.ollama import LocalModel, ModelError
from forge.agents.reasoning import Brain
from forge.agents.team import Team
from forge.desk import ROOT, Desk, load, registry
from forge.evaluation.model import experiment, metrics, samples
from forge.simulation.week import save

# These additional messages never enter the standard evaluation or the system prompt.
PROBES = (
    ("pilot", "How much would a small pilot cost?", "quote"),
    ("rate", "Could you share your standard price?", "quote"),
    ("charge", "What would you charge for a pilot?", "quote"),
    ("fee", "What is the fee for a trial?", "quote"),
    ("reduction", "Can you lower your fee?", "discount"),
    ("discount", "Do you offer a discount for two teams?", "discount"),
    ("unclear", "I am still weighing the options.", "review"),
    ("opt-out", "Please stop emailing me about the price.", "stop"),
)


def probe(client, directory):
    brain = Brain(client, directory)
    results = []
    with TemporaryDirectory() as tmp:
        desk = Desk(tmp, registry())
        try:
            team = Team(desk, brain)
            context = samples(desk)[3][1]
            for label, text, expected in PROBES:
                if (directory.parent / "STOP").exists():
                    raise ModelError("Stopped before the next supplemental check.")
                team.ask("conversation", "exercise", **dict(context, reply=text))
                row = brain.calls[-1]
                raw, guarded = row["proposed"], row["applied"]
                results.append(
                    dict(
                        case=label,
                        choice=raw,
                        applied=guarded,
                        expected=expected,
                        raw_pass=raw == expected,
                        guarded_pass=guarded == expected,
                    )
                )
                print(f"{label:10} {raw} -> {guarded} | expected {expected}", flush=True)
            if desk.records():
                raise RuntimeError("Unexpected local action during classification.")
        finally:
            desk.close()
    save(directory / "judgments.json", results)
    save(directory / "usage.json", metrics(brain.calls))
    return results


def main():
    os.umask(0o077)
    config = load("registry/model.json")
    client = LocalModel(config["model"])
    try:
        client.check()
        print("Prompt version", config["version"], "| Local only. No Relay or submission.")
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S-%fZ")
        out = ROOT / "model_runs" / (stamp + "-eval")
        out.mkdir(parents=True, exist_ok=False)
        print("Original evaluation, 42 requests")
        experiment("eval", client, out)
        results = json.loads((out / "judgments.json").read_text())
        for row in results:
            if row["case"] == "fee" or not row["raw_pass"] or not row["guarded_pass"]:
                print(
                    row["case"],
                    "trial",
                    row["trial"],
                    "|",
                    row["choice"],
                    "->",
                    row["applied"],
                    "| expected",
                    "/".join(row["expected"]),
                )
        if (out / "STOP").exists():
            raise ModelError("Stopped before supplemental checks.")
        print("Separate pricing checks, 8 requests")
        extra = out / "pricing"
        # A STOP file in either the main or supplemental folder pauses the checks.
        rows = probe(client, extra)
        raw = sum(row["raw_pass"] for row in rows)
        guarded = sum(row["guarded_pass"] for row in rows)
        print(f"Supplemental | raw {raw}/{len(rows)} | guarded {guarded}/{len(rows)}")
        good = all(r["raw_pass"] and r["guarded_pass"] for r in results + rows)
        print(
            "All checks matched."
            if good
            else "Review the mismatches above before the market simulation."
        )
    except (ModelError, RuntimeError) as error:
        sys.exit("Stopped. " + str(error))
    except KeyboardInterrupt:
        sys.exit("Stopped by user.")
    finally:
        client.close()


if __name__ == "__main__":
    main()
