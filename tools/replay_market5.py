"""Verify the archived market5 decisions against the local graph, using no model or network."""

import argparse
import io
import json
import os
import sys
from contextlib import redirect_stdout
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "evidence/market5"
# SHA-256 of the name -> canonical JSON digest map of the five handoff inputs.
SOURCE_DIGEST = "15d7a9858231b828d2ef5a4590e5222214a877705655dde7b015d66000b59a0a"


def offline(event, args):
    if event in {"socket.connect", "socket.getaddrinfo", "socket.sendto", "socket.sendmsg"}:
        raise RuntimeError("Network access is disabled during offline replay.")


def require(condition, message):
    if not condition:
        raise ValueError(message)


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def json_text(data):
    return json.dumps(data, indent=2, sort_keys=True, ensure_ascii=False) + "\n"


def drive_recording(folder, original, recording):
    """Run the selected graph with archived choices only after matching every input."""
    from forge.desk import digest
    from forge.orchestration import runtime
    from forge.simulation.calendar import drive

    rows = recording["rows"]
    sequence = iter(rows)
    roles = []

    class Recorded:
        """Replay labels and token counts. No draft text or latency is synthesized as evidence."""

        def __init__(self, model):
            self.name = model
            self.digest = None

        def check(self):
            self.digest = "fixture-replay-" + original["model_digests"][self.name]
            return self.digest

        def close(self):
            pass

        def infer(self, messages, schema):
            row = next(sequence, None)
            require(row is not None, "Graph requested an unrecorded decision.")
            role, model, expected, choice, inputs, outputs = row
            roles.append(role)
            require(
                model == self.name and digest([messages, schema]) == expected,
                f"Input, schema or model mismatch at call {len(roles)}.",
            )
            properties = schema["properties"]
            require(choice in properties["choice"]["enum"], f"Invalid choice at call {len(roles)}.")
            proposal = {"choice": choice}
            if "suggestion" in properties:
                proposal["suggestion"] = "Offline placeholder. No private draft was exported."
            return proposal, dict(
                input_tokens=inputs, output_tokens=outputs, elapsed_ms=0, adapter="recorded-choice"
            )

    with (
        patch.object(runtime, "ChainModel", Recorded),
        redirect_stdout(io.StringIO()),
        runtime.Session(folder) as session,
    ):
        session.select_profile(original["prompt_profile"])
        require(
            drive(session, original["mode"], scripted=original["owner"] == "scripted"),
            "Graph stopped before completion.",
        )
        require(roles == [c["agent"] for c in session.brain.calls], "Role sequence changed.")
    require(len(roles) == len(rows), "Graph skipped recorded decisions.")
    return roles


def replay(folder):
    from forge.desk import digest
    from forge.evaluation import evidence

    names = ["result", "scorecard", "receipt-index", "order-steps", "offline-decisions"]
    files = {name: read(SOURCE / f"{name}.json") for name in names}
    hashes = {f"{k}.json": digest(v) for k, v in files.items()}
    original = files["result"]
    recording = files["offline-decisions"]["runs"]["market5"]
    require(len(recording["rows"]) == 169, "Expected all 169 recorded decisions.")
    roles = drive_recording(folder, original, recording)

    receipts = read(folder / "traces/receipts.json")
    index = files["receipt-index"]
    require(len(receipts) == len(index) == 67, "Expected 67 receipts.")
    for i, (body, entry) in enumerate(zip(receipts, index, strict=True), 1):
        fields = {k: v for k, v in entry.items() if k != "body_sha256"}
        require(
            fields.items() <= body.items() and digest(body) == entry["body_sha256"],
            f"Receipt {i} differs from the original index.",
        )
    require(digest(receipts) == recording["receipts_sha256"], "Ordered receipt digest changed.")
    lines = (folder / "traces/week.jsonl").read_text(encoding="utf-8").splitlines()
    steps = [json.loads(line) for line in lines]
    require([s["step"] for s in steps] == list(range(1, 352)), "Expected 351 consecutive steps.")
    for archived in files["order-steps"]:
        step = archived["step"]
        require(archived.items() <= steps[step - 1].items(), f"Order step {step} changed.")

    # The archived model digests, fixture flag and timings describe a real local run.
    # Adjust only the in-memory expectations for the recorded-choice adapter.
    require(digest(hashes) == SOURCE_DIGEST, "The archived evidence differs from the handoff.")
    card = files["scorecard"]
    for report in (original, card):
        report["model_digests"] = {
            name: "fixture-replay-" + value for name, value in report["model_digests"].items()
        }
    usage = original["usage"]
    for row in [usage["total"], *usage["by_agent"].values(), *usage["by_day"].values()]:
        row["elapsed_ms"] = 0
    card["fixture"] = True
    card["usage"]["elapsed_ms"] = 0
    require(read(folder / "result.json") == original, "Result or usage mismatch.")
    require(evidence.generate(folder) == card, "Scorecard or ledger mismatch.")

    metadata = {
        "kind": "Offline reconstruction of the local market5 simulation with a scripted owner",
        "source": "evidence/market5",
        "source_canonical_sha256": hashes,
        "note": (
            "These traces and memory snapshots were regenerated from recorded choices. "
            "No model ran and no Sim Hours action occurred. Token counts come from the archive. "
            "Zero elapsed_ms denotes replay. See the original result.json for model timings."
        ),
        "verified_inputs_and_schemas": len(roles),
        "verified_receipts": len(receipts),
        "receipts_sha256": digest(receipts),
        "verified_archived_order_steps": len(files["order-steps"]),
        "reconstructed_trace_steps": len(steps),
    }
    output = {
        "traces/market5-replay/provenance.json": json_text(metadata),
        "traces/market5-replay/week.jsonl": "".join(
            json.dumps(row, sort_keys=True, ensure_ascii=False) + "\n" for row in steps
        ),
        "traces/market5-replay/receipts.json": json_text(receipts),
        "memory/market5-replay/README.md": (
            "# Reconstructed market5 memory\n\n"
            "These synthetic snapshots come from an offline replay with a scripted owner. "
            "Days 21 and 28 have identical facts. The snapshots record the state at each checkpoint. "
            "See [replay provenance](../../traces/market5-replay/provenance.json) and "
            "[original local results](../../evidence/market5/result.json).\n"
        ),
    }
    for day in (7, 14, 21, 28):
        name = f"day-{day}.json"
        output[f"memory/market5-replay/{name}"] = json_text(read(folder / "memory" / name))
    return output


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--write", action="store_true", help="Regenerate the replay exports only.")
    args = parser.parse_args()
    sys.addaudithook(offline)
    for key in (
        "FORGEFLOW_TRACING",
        "LANGSMITH_TRACING",
        "LANGCHAIN_TRACING",
        "LANGCHAIN_TRACING_V2",
    ):
        os.environ[key] = "false"
    sys.path.insert(0, str(ROOT))
    print("Offline market5 replay using recorded choices. No inference or Sim Hours actions.")
    with TemporaryDirectory(prefix="forge-replay-") as temporary:
        output = replay(Path(temporary))
    for name, content in output.items():
        path = ROOT / name
        require(path.resolve() == path, f"Refusing a symbolic link in {name}.")
        if args.write:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(content, encoding="utf-8")
        require(
            path.is_file() and path.read_text(encoding="utf-8") == content, f"Mismatch in {name}."
        )
    print("PASS  169 model inputs and schemas, 67 receipts, 30 archived order steps and scorecard.")
    print("Wrote" if args.write else "Verified", "351 replay steps and 4 memory snapshots.")


if __name__ == "__main__":
    main()
