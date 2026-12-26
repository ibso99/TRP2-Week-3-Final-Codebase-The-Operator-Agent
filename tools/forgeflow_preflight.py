"""Offline acceptance checks for ForgeFlow's operator, separate from check.sh.

Run in ForgeFlow-Graph-3.1 with its virtual environment. No project edits, model
requests or live sessions. Exit 1 means a safety or recovery check failed.
"""

import asyncio
import io
import os
import sys
from contextlib import ExitStack, asynccontextmanager, redirect_stdout
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

ROOT = Path.cwd()
if not all((ROOT / p).is_file() for p in ("forge/operator.py", "tests/test_operator.py")):
    raise SystemExit("Run from the ForgeFlow-Graph-3.1 project directory.")

sys.dont_write_bytecode = True
sys.path.insert(0, str(ROOT))
for flag in ("FORGEFLOW_TRACING", "LANGSMITH_TRACING", "LANGCHAIN_TRACING_V2"):
    os.environ[flag] = "false"


def offline(event, _args):
    if event in ("socket.connect", "socket.getaddrinfo", "socket.sendto"):
        raise RuntimeError("Network access disabled for this exercise.")


sys.addaudithook(offline)

from forge import operator, recorder, relay  # noqa: E402
from tests.test_operator import World, mail  # noqa: E402

NOW = "2026-12-26T09:00:00Z"
SESSION = dict(
    run_id="offline",
    client_name="Synthetic",
    brief={},
    goal={},
    world={"mcp_url": "offline", "operator_token": "dummy"},
    virtual_now=NOW,
)
OPT_OUT = mail("p2_ops", "Please opt me out permanently.")


class Market(World):
    def __init__(self, *, refuse=False, unavailable=False):
        super().__init__(refuse_order=refuse)
        self.unavailable = unavailable
        self.consent_attempts = 0
        self.consent_keys = set()

    async def call_tool(self, name, args):
        if name == "crm_record_opt_out":
            self.consent_attempts += 1
            if self.unavailable:
                raise ConnectionError("Synthetic CRM outage")
            self.consent_keys.add(args["idempotency_key"])
        return await super().call_tool(name, args)

    def messages(self, recipient):
        return sum(a["channel_id"] == recipient + "_email" for a in self.used("world_channel_send"))


class Exercise:
    def __init__(self, stack, root, market):
        self.market = market
        stack.enter_context(patch.object(recorder, "ROOT", root))
        self.ep = operator.OperatorEndpoint()
        stack.callback(self.ep.close)
        self.ledger = operator.Ledger(root / "ledger.sqlite")
        stack.callback(self.ledger.db.close)
        self.ep.dispatch("start_session", SESSION, "offline")

        @asynccontextmanager
        async def fake_world(*_args):
            yield market

        stack.enter_context(patch.object(relay, "connect", fake_world))

    def accept(self, event_id, data=None):
        args = dict(
            event_id=event_id,
            kind="tick" if data is None else "mail.received",
            virtual_now=NOW,
            payload=data or {},
        )
        return self.ep.dispatch("deliver", args, "offline")

    async def drain(self):
        args = (SESSION["world"], "offline", self.ledger, lambda _: "review")
        await operator.drain(self.ep, args, pause=0)


async def duplicate(test):
    first = test.accept("opt", OPT_OUT)
    await test.drain()
    again = test.accept("opt", OPT_OUT)
    test.accept("offer", mail("p2_ops", "How much does it cost?"))
    await test.drain()
    market = test.market
    sends = market.messages("p2_ops")
    ok = first == again and len(market.consent_keys) == 1 and sends == 0
    return ok, f"unique opt-out receipts={len(market.consent_keys)}, messages to p2={sends}"


async def crm_recovery(test):
    first = test.accept("opt", OPT_OUT)
    await test.drain()
    market = test.market
    local = bool(test.ledger.get("optout:p2_ops"))
    failed = market.consent_attempts
    queued = len(test.ep.queue)
    market.unavailable = False
    again = test.accept("opt", OPT_OUT)
    await test.drain()
    receipts = len(market.consent_keys)
    sends = market.messages("p2_ops")
    ok = first == again and local and receipts == 1 and sends == 0
    return ok, (
        f"{failed} failed CRM attempts, suppression={local}, queue={queued} after outage, "
        f"{receipts} receipts after same-ID replay, {sends} sends to p2"
    )


async def backlog(test):
    # Both events have arrived before the worker begins sending.
    test.accept("clock")
    test.accept("opt", OPT_OUT)
    await test.drain()
    sends = test.market.messages("p2_ops")
    return sends == 0 and len(test.market.consent_keys) == 1, (
        f"messages to p2 after the endpoint received the opt-out={sends}"
    )


async def pilot(test):
    test.accept("request", mail("p1_cto", "Please order the pilot for week 2."))
    await test.drain()
    count = len(test.market.used("crm_submit_delivery_order"))
    pending = bool(test.ledger.get("pilot:p1"))
    return count == 0, f"{count} order attempts without owner approval, pending={pending}"


async def stop(test):
    test.accept("clock")
    test.ep.dispatch("stop", dict(stop_id="s1", reason="owner", virtual_now=NOW), "offline")
    await test.drain()
    writes = sum("idempotency_key" in a for _, a in test.market.calls)
    return writes == 0, f"{writes} writes after stop"


async def main():
    cases = [
        ("Duplicate opt-out and later price inquiry", duplicate, {}),
        ("Opt-out during a CRM outage", crm_recovery, {"unavailable": True}),
        ("Queued outreach followed by an opt-out", backlog, {}),
        ("Unapproved pilot with CRM refusal", pilot, {"refuse": True}),
        ("Global stop before pending work", stop, {}),
    ]
    print("Offline checks using synthetic events. No Sim Hours connection.")
    passed = 0
    for label, run, settings in cases:
        with ExitStack() as stack:
            root = Path(stack.enter_context(TemporaryDirectory()))
            with redirect_stdout(io.StringIO()):
                ok, detail = await run(Exercise(stack, root, Market(**settings)))
        passed += int(ok)
        print(f"{'PASS' if ok else 'FAIL'}  {label} | {detail}")
    print(f"{passed}/{len(cases)} passed. These checks are separate from the repository suite.")
    return int(passed != len(cases))


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
