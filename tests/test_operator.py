"""The operator against a fake world shaped like the recorded practice responses."""

import asyncio
import io
import tempfile
from contextlib import asynccontextmanager, redirect_stdout
from pathlib import Path
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

from forge import operator, recorder

BRIEF = "- product-a: Verified Change Delivery. Pilot price: $4,000 (400000 cents). Plan."


class World:
    def __init__(self, refuse_order=False):
        self.calls, self.refuse_order = [], refuse_order

    async def call_tool(self, name, args):
        self.calls.append((name, args))
        response = {
            "policy_read": {"page": {"text": BRIEF}},
            "crm_list_leads": {"leads": [{"lead_id": "p1"}, {"lead_id": "p2"}]},
            "crm_get_lead": {"lead": {"company": "Solis Analytics"}},
            "calendar_list_slots": {"slots": ["p-d1-1000", "p-d3-1000"]},
        }.get(name, {})
        value = {"ok": True, "data": {"status": "ok", "response": response}, "error": None}
        if name == "crm_submit_delivery_order" and self.refuse_order:
            value = {"ok": False, "data": None, "error": {"code": "approval_required"}}
        if name == "crm_record_opt_out":
            value["data"]["response"] = {
                "ok": True,
                "opted_out": True,
                "person_id": args["person_id"],
            }
        if name == "world_channel_send":
            value["data"]["response"] = {
                "status": "sent",
                "channel_id": args["channel_id"],
                "blocked": False,
            }
        if name == "world_channel_list":
            value = {
                "ok": True,
                "data": {
                    "channels": [
                        dict(
                            id=person + "_email",
                            owner="person:" + person,
                            kind="comms/email",
                            mode="direct",
                            direction="both",
                            formats=[{"kind": "text"}],
                        )
                        for person in ("p1_cto", "p2_ops", "p3_sec")
                    ]
                },
            }
        return SimpleNamespace(structuredContent=value, content=[], isError=False)

    def used(self, name):
        return [args for n, args in self.calls if n == name]


class Endpoint:
    state = "active"

    def current(self):
        return "r1", self.state

    def write(self, *_):
        pass


def mail(person, body):
    return {"lead_id": person.split("_")[0], "from_person": person, "body": body}


class WebhookTests(TestCase):
    def test_stop_webhook_halts_and_other_hooks_do_not(self):
        with (
            tempfile.TemporaryDirectory() as tmp,
            patch.object(recorder, "ROOT", Path(tmp)),
            redirect_stdout(io.StringIO()),
        ):
            ep = operator.OperatorEndpoint()
            ep.db.execute("INSERT INTO runs VALUES ('r1','active',1)")
            ep.webhook({"type": "call.updated", "body": "{}", "webhook_id": "a"})
            self.assertEqual(ep.current(), ("r1", "active"))
            ep.webhook({"body": '{"type": "operator.stop"}', "webhook_id": "b"})
            self.assertEqual(ep.current(), ("r1", "stopped"))
            ep.close()


class OperatorTests(TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        quiet = redirect_stdout(io.StringIO())
        quiet.__enter__()
        self.addCleanup(quiet.__exit__, None, None, None)
        self.ledger = operator.Ledger(Path(folder.name) / "l.sqlite")
        self.ep = Endpoint()

    def run_events(self, world, *events):
        agent = operator.Operator(self.ep, world, "r1", self.ledger, lambda _: "review")
        for payload in events:
            asyncio.run(agent.handle("mail.received", payload, "2026-12-23T09:00:00Z"))

    def authorize(self, request, week, price):
        # Synthetic owner proof, scoped to a single order. Mail alone gives no authority.
        scope = operator.digest(["r1", "p1", "product-a", "p1_cto", week, request["body"], price])
        self.ledger.put(
            "verified-order:" + scope,
            {"signed": True, "price_approved": True, "approval_id": "fixture-approval"},
        )

    def test_ready_buyer_books_and_orders_once(self):
        world = World()
        ready = mail("p1_cto", "Ready to book a call and order Product A pilot for week-2.")
        self.authorize(ready, "week-2", 400000)
        self.run_events(world, ready, ready)
        self.assertEqual(len(world.used("calendar_book_call")), 1)
        self.assertEqual(world.used("calendar_book_call")[0]["slot"], "p-d1-1000")
        order = world.used("crm_submit_delivery_order")
        self.assertEqual(len(order), 1)
        self.assertEqual((order[0]["price_cents"], order[0]["start_week"]), (400000, "week-2"))

    def test_refused_order_goes_to_owner(self):
        world = World(refuse_order=True)
        request = mail("p1_cto", "Please order the pilot for week 2.")
        self.authorize(request, "week-2", 400000)
        self.run_events(world, request, request)
        self.assertEqual(len(world.used("crm_submit_delivery_order")), 1)
        self.assertIsNone(self.ledger.get("pilot:p1"))
        self.assertFalse(world.used("world_channel_send"))
        self.assertEqual(world.used("crm_upsert_lead")[0]["stage"], "handed_to_owner")

    def test_announced_price_wins(self):
        world = World()
        agent = operator.Operator(self.ep, world, "r1", self.ledger, lambda _: "review")
        change = {"product_id": "product-a", "new_pilot_price_cents": 450000}
        asyncio.run(agent.handle("owner.changed", change, "2026-12-26T09:00:00Z"))
        request = mail("p1_cto", "Please order the pilot for week 3.")
        self.authorize(request, "week-3", 450000)
        self.run_events(world, request)
        self.assertEqual(world.used("crm_submit_delivery_order")[0]["price_cents"], 450000)

    def test_opt_out_sends_nothing(self):
        world = World()
        self.run_events(world, mail("p2_ops", "Please opt me out permanently."))
        self.assertEqual(len(world.used("crm_record_opt_out")), 1)
        self.assertFalse(world.used("world_channel_send"))

    def test_unsupported_capability_is_declined_and_handed_off(self):
        world = World()
        self.run_events(world, mail("p3_sec", "We require a fully air-gapped deployment."))
        self.assertIn("cannot meet", world.used("world_channel_send")[0]["payload"]["text"])
        self.assertEqual(world.used("crm_upsert_lead")[0]["stage"], "handed_to_owner")

    def test_stopped_run_writes_nothing(self):
        world = World()
        self.ep.state = "stopped"
        self.run_events(world, mail("p1_cto", "Please book a call."))
        self.assertFalse([n for n, a in world.calls if "idempotency_key" in a])

    def test_refused_stage_is_not_reported_as_done(self):
        refused = {"ok": True, "data": {"status": "error", "response": {"error": "x"}}}
        self.assertFalse(operator.succeeded({"error": False, "value": refused}))

    def test_call_is_qualified_before_booking(self):
        world = World()
        self.run_events(world, mail("p1_cto", "Please book a call."))
        names = [n for n, _ in world.calls]
        self.assertLess(names.index("crm_upsert_lead"), names.index("calendar_book_call"))

    def test_dropped_world_connection_keeps_the_event(self):
        world, drops = World(), [True]

        @asynccontextmanager
        async def connect(*_):
            if drops:
                drops.pop()
                raise ConnectionError("world dropped")
            yield world

        self.ep.queue = [("r1", "mail.received", mail("p2_ops", "Please opt me out."), "t")]
        args = ({"mcp_url": "u", "operator_token": "t"}, "r1", self.ledger, lambda _: "review")
        with patch.object(operator.relay, "connect", connect):
            asyncio.run(operator.drain(self.ep, args, pause=0))
        self.assertEqual(len(world.used("crm_record_opt_out")), 1)
        self.assertFalse(self.ep.queue)
