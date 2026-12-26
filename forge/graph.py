"""Local LangChain and LangGraph operator. All effects stay in one sandbox."""

import argparse
import json
import os
import re
import sys
from contextlib import ExitStack
from datetime import datetime, timezone

from forge import tracing
from forge.agents.ollama import ModelError
from forge.desk import ROOT, registry
from forge.orchestration.runtime import Session, model_config, open_clients, print_wait, role_models
from forge.simulation.calendar import drive, show_summary


def check_models():
    """Check each configured local model once without starting a run or generating text."""
    assignments = role_models(model_config("baseline"))
    if assignments.keys() != {agent["handler"] for agent in registry()["agents"]}:
        raise ModelError("Model roles must match the registered agent handlers.")

    errors = []
    with ExitStack() as exits:
        for name, client in open_clients(assignments, exits).items():
            roles = ", ".join(role for role, model in assignments.items() if model == name)
            try:
                fingerprint = client.check()
            except ModelError as error:
                errors.append(f"{name} ({roles}) | {error}")
            else:
                print("Ollama reachable", name, fingerprint[:12], "|", roles)
    if errors:
        raise ModelError("\n".join(errors))


def main():
    os.umask(0o077)
    actions = ("demo", "eval", "handoffs", "discount", "walk", "market")
    control = ("status", "resume", "approve", "refuse", "optout", "pause", "unpause")
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("action", choices=("check",) + actions + control)
    p.add_argument("--run", help="Stable local run name. Required for commands on an existing run.")
    p.add_argument(
        "--scripted-owner",
        action="store_true",
        help="Use simulated owner decisions for walk or market only.",
    )
    prompts = p.add_mutually_exclusive_group()
    prompts.add_argument(
        "--market-trial",
        dest="profile",
        action="store_const",
        const="market",
        help="Use scoped discovery and verify reminder eligibility from the ledger.",
    )
    prompts.add_argument(
        "--intent-trial",
        dest="profile",
        action="store_const",
        const="intent",
        help="Keep Research 2.2 and classify replies independently of workflow state.",
    )
    prompts.add_argument(
        "--research-trial",
        dest="profile",
        action="store_const",
        const="research",
        help="Include approved product audience and use the candidate conversation prompt.",
    )
    prompts.add_argument(
        "--candidate",
        dest="profile",
        action="store_const",
        const="candidate",
        help="Use candidate conversation prompt for a new exercise.",
    )
    p.add_argument("--ticket", help="Exact ticket printed by a waiting approval.")
    p.add_argument("--team", help="Prospect id for optout.")
    args = p.parse_args()
    action = args.action
    if args.profile and action not in actions:
        p.error("Select a prompt when starting the run. Resume reuses the saved choice.")
    if action == "check":
        check_models()
        return
    if args.scripted_owner and action not in ("market", "walk"):
        p.error("Use --scripted-owner only with walk or market.")
    if action in control and not args.run:
        p.error("Specify --run followed by the run name.")
    run = args.run or datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S-%fZ-") + action
    if not re.fullmatch("[a-zA-Z0-9][a-zA-Z0-9_-]{0,75}", run):
        p.error("Use letters, numbers, underscores and hyphens for a run name.")
    root = ROOT / "graph_runs" / run
    if root.is_symlink():
        p.error("Use a regular run directory.")
    if action in control and not (root / "desk.sqlite").is_file():
        p.error("Unknown run name.")
    if action == "pause":
        (root / "STOP").touch()
        print("Pause requested. An in-progress model call may finish.")
        return
    if action == "unpause":
        (root / "STOP").unlink(missing_ok=True)
        print("Pause cleared. Use resume to continue.")
        return
    with Session(root) as env:
        if action == "status":
            print(
                "Run", run, "| mode", env.setting("mode"), "| paused", env.desk.stop_file.exists()
            )
            if env.pending():
                print_wait(env.pending())
            elif (root / "result.json").exists():
                show_summary(json.loads((root / "result.json").read_text()))
            elif env.active():
                print("Unfinished job", env.active()["job"])
            else:
                print("Ready to resume.")
            return
        if action == "optout":
            env.suppress(args.team)
            print("Suppressed", args.team, "in this sandbox.")
            return
        if action in ("approve", "refuse"):
            if env.setting("owner") != "manual":
                p.error("This run uses the simulated owner.")
            item = env.decide(args.ticket, action)
            print("Owner decision recorded", item)
            if env.setting("mode") == "discount":
                print("Sandbox actions", len(env.desk.records()))
            print("Use resume --run", run, "to continue the calendar or finalize its report.")
            return
        if action == "resume":
            mode = env.setting("mode")
            if mode not in actions:
                p.error("This run has no saved mode.")
            scripted = env.setting("owner") == "scripted"
        else:
            env.select_profile(args.profile or "baseline")
            mode = action
            scripted = args.scripted_owner
        if (root / "result.json").exists():
            if env.setting("mode") != mode:
                p.error("That run name belongs to a different exercise.")
            print("Already completed. Use a new run name for another attempt.")
            show_summary(json.loads((root / "result.json").read_text()))
            return
        print("Run name", run, flush=True)
        if not drive(env, mode, scripted):
            print(f"Choose approve or refuse with --run {run} --ticket <printed ticket>.")


if __name__ == "__main__":
    try:
        tracing.load_env()
        main()
    except (RuntimeError, ValueError) as error:
        sys.exit("Stopped. " + str(error))
    except KeyboardInterrupt:
        sys.exit("Interrupted. Resume using the same --run name.")
