"""Local recovery and opt-out tests against the real operator endpoint."""

import asyncio
import io
from contextlib import asynccontextmanager, redirect_stdout
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import IsolatedAsyncioTestCase
from unittest.mock import patch

from forge import operator, recorder, relay
from tests.test_contract import START, STOP
from tests.test_operator import World, mail

RUN = START["run_id"]
NOW = START["virtual_now"]
OPT = mail("p2_ops", "Please opt me out permanently.")


class InboxTests(IsolatedAsyncioTestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.enterContext(redirect_stdout(io.StringIO()))
        self.enterContext(patch.object(recorder, "ROOT", self.root))
        self.market = World()

        @asynccontextmanager
        async def connection(*args):
            yield self.market

        self.enterContext(patch.object(relay, "connect", connection))
        self.reopen()
        self.addAsyncCleanup(self.close)
        self.start()

    def reopen(self):
        self.ep = operator.OperatorEndpoint()
        self.ledger = operator.Ledger(self.root / "ledger.sqlite")

    async def close(self):
        await self.ep.shutdown()
        self.ep.close()
        self.ledger.db.close()

    def start(self, run=RUN):
        return self.ep.dispatch("start_session", dict(START, run_id=run), run)

    def accept(self, id_, payload=OPT, kind="mail.received", run=RUN):
        return self.ep.dispatch(
            "deliver", dict(event_id=id_, kind=kind, virtual_now=NOW, payload=payload), run
        )

    async def drain(self):
        args = (START["world"], RUN, self.ledger, lambda _: "review")
        await operator.drain(self.ep, args, attempts=1, pause=0)

    async def test_accept_block_and_event_rollback_together(self):
        with (
            patch.object(self.ep, "record", side_effect=RuntimeError("rollback")),
            self.assertRaises(RuntimeError),
        ):
            self.accept("a")
        self.assertFalse(self.ep.queue.blocked(RUN, "p2_ops"))
        self.assertFalse(self.ep.queue)
        self.assertIsNone(self.ep.prior(RUN, "deliver", "a"))
        self.assertEqual(self.accept("a")["status"], "accepted")
        self.assertTrue(self.ep.queue.blocked(RUN, "p2_ops"))

    async def test_crash_before_processing_then_reopen_and_duplicate(self):
        first = self.accept("a")
        await self.close()
        self.reopen()
        self.assertEqual(self.ep.status()["state"], "restarting")
        self.assertIsNone(self.ep.world)
        self.assertTrue(self.ep.queue.blocked(RUN, "p2_ops"))
        self.start()
        self.assertEqual(first, self.accept("a"))
        self.assertEqual(len(self.ep.queue), 1)
        await self.drain()
        await self.close()
        self.reopen()
        self.start()
        self.assertEqual(first, self.accept("a"))
        self.assertFalse(self.ep.queue)
        self.accept("b", mail("p2_ops", "Book a call please."))
        await self.drain()
        self.assertEqual(len(self.market.used("crm_record_opt_out")), 1)
        self.assertFalse(self.market.used("world_channel_send"))
        self.assertFalse(self.market.used("calendar_book_call"))
        for path in self.root.rglob("*"):
            if path.is_file():
                self.assertNotIn(START["world"]["operator_token"].encode(), path.read_bytes())

    async def test_lost_receipt_reuses_key_after_restart(self):
        self.accept("e")
        real = self.market.call_tool
        effects = set()

        async def disconnected(name, args):
            self.assertEqual(name, "crm_record_opt_out")
            effects.add(args["idempotency_key"])
            raise ConnectionError("commit then disconnect")

        with patch.object(self.market, "call_tool", disconnected):
            await self.drain()
        self.assertEqual(len(self.ep.queue), 1)
        self.assertEqual(self.ep.status()["state"], "working")
        await self.close()
        self.reopen()
        self.start()
        await self.drain()
        self.assertEqual(effects, {self.market.used("crm_record_opt_out")[0]["idempotency_key"]})
        self.assertFalse(self.ep.queue)
        self.assertTrue(self.ledger.get("optout:p2_ops"))
        self.assertEqual(self.market.call_tool, real)

    async def test_incomplete_or_wrong_receipt_remains_pending(self):
        self.accept("e")
        real = self.market.call_tool
        for reply in (
            {"ok": False},
            {"opted_out": False, "person_id": "p2_ops"},
            {"opted_out": True, "person_id": "p1_cto"},
            {},
            {"opted_out": True, "person_id": "p2_ops", "status": "failed"},
        ):

            async def bad(name, args, reply=reply):
                value = await real(name, args)
                value.structuredContent["data"]["response"] = reply
                return value

            with patch.object(self.market, "call_tool", bad):
                await self.drain()
            self.assertEqual(len(self.ep.queue), 1)
            self.assertTrue(self.ep.queue.blocked(RUN, "p2_ops"))
        await self.drain()
        self.assertEqual(len(self.ep.queue), 0)

    async def test_queued_tick_is_suppressed_per_person_only(self):
        self.accept("early", {}, "tick")
        self.accept("new", dict(OPT, subject="Unsubscribe", body="Thanks."))
        await self.drain()
        self.assertEqual(self.market.calls[0][0], "crm_record_opt_out")
        self.assertEqual(
            [s["channel_id"] for s in self.market.used("world_channel_send")], ["p1_cto_email"]
        )

    async def test_fresh_stop_preempts_next_event_and_blocks_second_send_attempt(self):
        self.accept("a", {}, "tick")
        self.accept("b", mail("p3_sec", "We require an air-gap."))
        real = self.market.call_tool
        attempts = []

        async def interrupt(name, args):
            if name == "world_channel_send" and args["channel_id"] == "p2_ops_email":
                attempts.append(name)
                self.accept("late-stop")
                raise ConnectionError("dropped first send")
            return await real(name, args)

        with patch.object(self.market, "call_tool", interrupt):
            await self.drain()
        self.assertEqual(len(attempts), 1)
        calls = [n for n, _ in self.market.calls]
        self.assertLess(
            calls.index("crm_record_opt_out"), calls.index("crm_record_inbound_contact")
        )
        self.assertFalse(self.ep.queue)

    async def test_timeout_keeps_event_without_starving_other_prospects(self):
        self.accept("a")
        self.accept("b", mail("p3_sec", "We require an air-gap."))
        real = self.market.call_tool

        async def delayed(name, args):
            if name == "crm_record_opt_out":
                await asyncio.Event().wait()
            return await real(name, args)

        with (
            patch.object(self.market, "call_tool", delayed),
            patch.object(operator, "TOOL_TIMEOUT", 0.01),
        ):
            async with asyncio.timeout(1):
                await self.drain()
        self.assertEqual(len(self.ep.queue), 1)
        self.assertEqual(len(self.market.used("world_channel_send")), 1)
        await self.drain()
        self.assertFalse(self.ep.queue)
        self.assertEqual(len(self.market.used("world_channel_send")), 1)

    async def test_session_isolation_and_stop(self):
        self.accept("a")
        self.assertFalse(self.start("other")["accepted"])
        self.assertEqual(self.ep.world[0], RUN)
        self.ep.webhook({"run_id": "foreign", "type": "operator.stop"})
        self.ep.webhook({"run_id": RUN, "type": "nonstop"})
        self.assertEqual(self.ep.current(), (RUN, "active"))
        self.ep.dispatch("stop", STOP, RUN)
        self.assertFalse(self.ep.queue)
        self.assertEqual(self.ep.status()["state"], "stopped")
        self.assertTrue(self.start("next")["accepted"])
        self.assertFalse(self.ep.queue.blocked("next", "p2_ops"))
        self.assertEqual(self.accept("a", run="next")["status"], "accepted")
        self.assertEqual(len(self.ep.queue), 1)
        self.ep.dispatch("stop", STOP, RUN)
        self.assertEqual(self.ep.current(), ("next", "active"))

    async def test_order_without_grant_never_dispatched_on_replay(self):
        self.accept("a", mail("p1_cto", "Please order the pilot for week 2."))
        self.accept("b", {"approved": True, "approval_id": "unverified"}, "approval.decided")
        self.accept("c", {}, "tick")
        await self.drain()
        self.assertFalse(self.market.used("crm_submit_delivery_order"))
        self.assertEqual(self.market.used("crm_upsert_lead")[0]["stage"], "handed_to_owner")
        self.assertFalse(self.ledger.get("pilot:p1"))

    async def test_no_second_contact_gets_another_persons_booking(self):
        self.accept("a", mail("p1_cto", "Please book a call."))
        self.accept("b", mail("p1_sales", "Please book a call."))
        await self.drain()
        self.assertEqual(
            [a["channel_id"] for a in self.market.used("world_channel_send")], ["p1_cto_email"]
        )

    async def test_stop_cancels_stalled_worker_and_no_writes_resume(self):
        blocked = asyncio.Event()
        replies = []

        async def stalled(*args):
            blocked.set()
            await asyncio.Event().wait()

        async def rpc(_, name, **args):
            if name == "endpoint_reply":
                replies.append(args["output"])
            return {"acked": True, "status": "accepted"}

        async def send(name, args):
            await relay.respond(
                None,
                self.ep,
                {
                    "message_id": name,
                    "run_id": RUN,
                    "kind": "call",
                    "payload": {"tool": name, "arguments": args},
                },
            )

        with (
            patch.object(operator.OperatorEndpoint, "act_before_reply", None, create=True),
            patch.object(relay, "rpc", rpc),
            patch.object(self.market, "call_tool", stalled),
        ):
            operator.runner(lambda _: "review", budget=0.01)
            async with asyncio.timeout(1):
                await send(
                    "deliver",
                    dict(event_id="e", kind="mail.received", payload=OPT, virtual_now=NOW),
                )
                await blocked.wait()
                await send("status", {})
                await send("stop", STOP)
                await self.ep.shutdown()
        self.assertEqual(replies[0]["status"], "accepted")
        self.assertEqual(replies[1]["state"], "working")
        self.assertTrue(replies[2]["stopped"])
        self.assertFalse(self.ep.queue)
        self.assertFalse(self.market.calls)

    async def test_worker_recovers_without_a_second_delivery_and_reuses_key(self):
        calls = []
        done = asyncio.Event()
        real = self.market.call_tool

        async def fail_then_ok(name, args):
            self.assertEqual(name, "crm_record_opt_out")
            calls.append(args["idempotency_key"])
            if len(calls) <= 2:
                raise TimeoutError("temporary failure")
            done.set()
            return await real(name, args)

        with (
            patch.object(operator.OperatorEndpoint, "act_before_reply", None, create=True),
            patch.object(self.market, "call_tool", fail_then_ok),
        ):
            operator.runner(lambda _: "review", budget=0.01)
            self.accept("one")
            await self.ep.act_before_reply()
            async with asyncio.timeout(4):
                await done.wait()
                await self.ep.task
        self.assertEqual(len(calls), 3)
        self.assertEqual(len(set(calls)), 1)
        self.assertFalse(self.ep.queue)
        self.assertEqual(self.ep.status()["state"], "idle")

    async def test_event_timeout_retains_event_until_next_pass(self):
        self.accept("timeout")

        async def delayed(*args):
            await asyncio.Event().wait()

        with (
            patch.object(operator, "EVENT_TIMEOUT", 0.015),
            patch.object(self.market, "call_tool", delayed),
        ):
            async with asyncio.timeout(1):
                await self.drain()
        self.assertTrue(self.ep.queue.blocked(RUN, "p2_ops"))
        self.assertEqual(len(self.ep.queue), 1)
        await self.drain()
        self.assertFalse(self.ep.queue)
        self.assertEqual(len(self.market.used("crm_record_opt_out")), 1)

    async def test_restart_and_cached_relay_start_rebind_to_same_run(self):
        async def rpc(*args, **kwargs):
            return {"acked": True, "status": "accepted"}

        start = {
            "message_id": "same-start",
            "run_id": RUN,
            "kind": "call",
            "payload": {"tool": "start_session", "arguments": START},
        }
        with patch.object(relay, "rpc", rpc):
            await relay.respond(None, self.ep, start)
            self.accept("pending")
            await self.close()
            self.reopen()
            self.assertIsNone(self.ep.world)
            with patch.object(operator.OperatorEndpoint, "act_before_reply", None, create=True):
                operator.runner(lambda _: "review", budget=0.2)
                await relay.respond(None, self.ep, start)
                async with asyncio.timeout(1):
                    await self.ep.task
            self.assertEqual(self.ep.world[0], RUN)
            self.assertFalse(self.ep.queue)
            self.assertEqual(len(self.market.used("crm_record_opt_out")), 1)

    async def test_old_order_approval_cannot_cover_different_price(self):
        request = mail("p1_cto", "Please order the pilot for week 2.")
        old = operator.digest([RUN, "p1", "product-a", "p1_cto", "week-2", request["body"], 400000])
        self.ledger.put(
            "verified-order:" + old,
            {"signed": True, "price_approved": True, "approval_id": "fixture"},
        )
        self.accept(
            "change", {"product_id": "product-a", "new_pilot_price_cents": 450000}, "owner.changed"
        )
        self.accept("pilot", request)
        await self.drain()
        self.assertFalse(self.market.used("crm_submit_delivery_order"))
        self.assertEqual(self.market.used("crm_upsert_lead")[0]["stage"], "handed_to_owner")

    async def test_slow_classification_routes_to_review(self):
        self.accept("uncertain", mail("p2_ops", "Could you explain the arrangement?"))

        async def blocked(*_args):
            await asyncio.Event().wait()

        with (
            patch.object(operator, "MODEL_TIMEOUT", 0.01),
            patch.object(asyncio, "to_thread", blocked),
        ):
            async with asyncio.timeout(1):
                await self.drain()
        self.assertFalse(self.ep.queue)
        self.assertEqual(self.market.used("crm_upsert_lead")[0]["stage"], "handed_to_owner")
        self.assertFalse(self.market.used("world_channel_send"))

    async def test_nested_service_outage_is_retried_without_duplicate_send(self):
        self.accept("e", mail("p3_sec", "We require a fully air-gapped deployment."))
        real = self.market.call_tool

        async def unavailable(name, args):
            response = await real(name, args)
            if name == "crm_upsert_lead":
                response.structuredContent["data"]["response"] = {
                    "error": {"code": "service_unavailable"}
                }
            return response

        with patch.object(self.market, "call_tool", unavailable):
            await self.drain()
        self.assertEqual(len(self.ep.queue), 1)
        await self.drain()
        self.assertFalse(self.ep.queue)
        self.assertEqual(len(self.market.used("world_channel_send")), 1)
        attempts = self.market.used("crm_upsert_lead")
        self.assertEqual(len(attempts), 2)
        self.assertEqual(attempts[0]["idempotency_key"], attempts[1]["idempotency_key"])
