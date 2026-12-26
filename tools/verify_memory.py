"""Measure local memory behavior across restarts with identical simulated inputs.

Default verification reruns the current graph and compares with archived results.
To repeat both sides from a clone containing the original source, run at repo root

    before=$(mktemp -d)
    git archive ad2e8c0abecea957f47bb962fd21b95416b3f86c forge | tar -x -C "$before"
    .venv/bin/python -B tools/verify_memory.py --before-dir "$before"

Append --write only to regenerate the evidence from both source versions.
"""

import argparse
import hashlib
import io
import json
import os
import subprocess
import sys
from contextlib import redirect_stdout
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from tools.verify_platform import BASE, copy_sources, no_network, require  # noqa: E402

OUTPUT = ROOT / "evals/revision/memory.json"
PIN = "97c6ade5485e77010321e351fd79ea4125082f4ad37b252cd4c0dff1386112fc"
MODULES = """
__init__ desk tracing agents/__init__ agents/chains agents/ollama agents/reasoning agents/team
evaluation/__init__ evaluation/handoffs evaluation/model evaluation/price_check
orchestration/__init__ orchestration/journal orchestration/market_desk orchestration/runtime
orchestration/workflow simulation/__init__ simulation/calendar simulation/fixtures simulation/week
""".split()
TEAMS = ("bl", "t06", "t12")
CASES = ("correct_name", "change_fit", "forget")


def shared(env, team):
    item = env.store.get(("prospects",), team)
    return dict(
        profile=int(item is not None),
        grants=len(env.store.search(("authorizations", team))),
        activities=len(env.store.search(("activity", team))),
    )


def trial(folder, case, team):
    from forge.simulation.calendar import task, template
    from forge.simulation.fixtures import incoming
    from tests.test_graph import session

    with session(folder) as env:
        env.start("market", True)
        product = next(
            p for p in env.products if env.desk.offer(p)["need"] == env.accounts[team]["need"]
        )
        for version in ("discovery-v1", "budget-v1"):
            env.run_event(template(product, version, 1))
        env.run_event(task("intro", team, 1))
        intro = env.desk.receipt("intro/" + team)
        require(intro and intro["product"] == product, "Missing original introduction.")
        if case == "forget":
            # Record a synthetic, independent scope grant without processing a buyer reply.
            incoming(env, team, 1)
            previous = shared(env, team)
            require(all(previous.values()), "Missing records before forgetting.")
            receipts, history = env.desk.records(), env.desk.traces()
            env.desk.forget(team)
        elif case == "correct_name":
            field, corrected = "first", "Rae"
            require(env.desk.fact(team, field) != corrected, "Expected a name change.")
            env.desk.remember(team, field, corrected, "owner.correction")
        else:
            field, corrected = "fit", next(p for p in env.products if p != product)
            env.desk.remember(team, field, corrected, "research.correction")

    with session(folder) as env:
        env.start("market", True)
        d = env.desk
        if case == "forget":
            remaining = shared(env, team)
            active = [r["field"] for r in d.snapshot() if r["ref"] == team]
            preserved = receipts == d.records() and history == d.traces()
            stop = d.fact(team, "permission") == "stop"
            return dict(
                team=team,
                before_forget=previous,
                after_restart=remaining,
                active_fields=active,
                suppressed=stop,
                history_preserved=preserved,
                passed=not any(remaining.values())
                and active == ["permission"]
                and stop
                and preserved,
            )
        require(d.fact(team, field) == corrected, "Correction did not survive restart.")
        profile = env.store.get(("prospects",), team).value
        stale = field in profile and profile[field] != corrected
        result = env.job(task("follow", team, 5))
        follow = [r for r in d.records() if r["team"] == team and r["action"] == "follow"]
        correct = len(follow) == 1 and follow[0]["text"].startswith(f"Hi {corrected}, ")
        return dict(
            team=team,
            stale_shared_field=stale,
            outcome=result["outcome"],
            followup_receipts=len(follow),
            corrected_greeting=correct if case == "correct_name" else None,
            passed=not stale and (correct if case == "correct_name" else not follow),
        )


def worker():
    results = {}
    with TemporaryDirectory(dir=ROOT) as folder:
        for case in CASES:
            rows = [trial(Path(folder) / case / team, case, team) for team in TEAMS]
            results[case] = dict(passes=sum(row["passed"] for row in rows), trials=rows)
    return results


def measure(source, historical=False):
    with TemporaryDirectory(prefix="memory-check-") as temp:
        folder = Path(temp)
        code = copy_sources(source / "forge", folder / "forge", MODULES)
        if historical:
            require(code == PIN, f"Historical graph differs from {BASE}. Nothing executed.")
        tests = copy_sources(
            ROOT / "tests", folder / "tests", ("__init__", "test_graph", "test_model")
        )
        copy_sources(ROOT / "tools", folder / "tools", ("verify_platform", "verify_memory"))
        hashes = {"tests": tests}
        for name in ("market", "registry"):
            (folder / name).mkdir()
            for path in sorted((ROOT / name).glob("*.json")):
                data = path.read_bytes()
                (folder / name / path.name).write_bytes(data)
                hashes[f"{name}/{path.name}"] = hashlib.sha256(data).hexdigest()
        raw = subprocess.check_output(
            [sys.executable, "-I", "-B", "tools/verify_memory.py", "--worker"],
            cwd=folder,
            timeout=90,
        )
        return dict(
            graph_sources_sha256=code,
            fixtures_sha256=hashlib.sha256(json.dumps(hashes, sort_keys=True).encode()).hexdigest(),
            cases=json.loads(raw),
        )


def main():
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--before-dir", type=Path, help="Root of the archive containing forge/.")
    parser.add_argument("--write", action="store_true", help="Refresh both measurements.")
    parser.add_argument("--worker", action="store_true", help=argparse.SUPPRESS)
    args = parser.parse_args()
    sys.addaudithook(no_network)
    for flag in (
        "FORGEFLOW_TRACING",
        "LANGCHAIN_TRACING",
        "LANGCHAIN_TRACING_V2",
        "LANGSMITH_TRACING",
    ):
        os.environ[flag] = "false"
    if args.worker:
        with redirect_stdout(io.StringIO()):
            results = worker()
        print(json.dumps(results))
        return
    if args.write and not args.before_dir:
        parser.error("--write requires --before-dir to measure both versions.")
    if args.before_dir:
        before = measure(args.before_dir, historical=True)
        print("Measured historical graph from verified source files.")
    else:
        before = json.loads(OUTPUT.read_text(encoding="utf-8"))["before"]
        require(before["graph_sources_sha256"] == PIN, "Unexpected historical source digest.")
        print("Using archived historical results. Supply --before-dir to rerun them.")
    after = measure(ROOT)
    require(before["fixtures_sha256"] == after["fixtures_sha256"], "Test fixtures differ.")
    report = dict(
        scope="Offline LangGraph with SQLite, default baseline prompt profile, scripted owner and mock Ollama transport. No live inference, platform runs or grades.",
        design="Three synthetic teams per case. Each starts with its own day-1 introduction, a correction or erasure, then a restart. Corrections exercise day-5 reminders. Erasure measures active records and checks unchanged receipts and traces.",
        before_commit=BASE,
        before=before,
        after=after,
    )
    for name in CASES:
        old, new = (run["cases"][name]["passes"] for run in (before, after))
        print(f"{name}  historical {old}/3  current {new}/3")
        require(new == len(TEAMS), f"Current graph failed {name}.")
    require(OUTPUT.resolve() == OUTPUT, "Unexpected symbolic link in output path.")
    if args.write:
        OUTPUT.parent.mkdir(exist_ok=True, parents=True)
        OUTPUT.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    require(report == json.loads(OUTPUT.read_text(encoding="utf-8")), "Memory report mismatch.")


if __name__ == "__main__":
    main()
