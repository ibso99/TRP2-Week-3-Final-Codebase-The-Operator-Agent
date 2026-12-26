"""Synthetic receiver receipts for CRM transitions and owner policy changes."""

import io
from contextlib import redirect_stdout
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import IsolatedAsyncioTestCase, TestCase
from unittest.mock import patch

from forge import operator, recorder
from forge.orchestration.market_policy import terms
from tests.test_contract import START
from tests.test_market_recovery import BUY, NOW, RUN, QueueWorld
from tests.test_operator import mail

CHANGE = {
    "product_id": "product-a",
    "new_pilot_price_cents": 500025,
    "effective_day": 5,
    "new_rule": "Effective day 5, Product A pilot is now $5,000.25 (500,025 cents).",
}


class Receiver(QueueWorld):
    """Emulate commit before reply loss, with durable receiver-side idempotency."""

    def __init__(self):
        super().__init__()
        self.committed = {}
        self.lost_replies = 0
        self.refuse_crm = False

    def effects(self, name):
        return [args for tool, args, _ in self.committed.values() if tool == name]

    async def call_tool(self, name, args):
        key = args.get("idempotency_key")
        if key in self.committed:
            prior, request, out = self.committed[key]
            if (name, args) != (prior, request):
                raise AssertionError("Changed payload under an existing idempotency key")
            self.calls.append((name, args))
            out = deepcopy(out)
            out.structuredContent["data"]["replayed"] = True
        else:
            out = await super().call_tool(name, args)
            if self.refuse_crm and name == "crm_upsert_lead":
                out.structuredContent["data"]["response"] = {"status": "rejected"}
                return out
            if name == "teamchat_request_approval":
                ticket = len(self.effects(name)) + 1
                out.structuredContent["data"]["response"]["approval_id"] = f"ap_{ticket}"
            if key and not self.down:
                self.committed[key] = (name, deepcopy(args), deepcopy(out))
        if name == "crm_upsert_lead" and self.lost_replies:
            self.lost_replies -= 1
            raise TimeoutError("Reply lost after commit")
        return out


class PlatformRevision(IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.enterContext(redirect_stdout(io.StringIO()))
        self.enterContext(patch.object(recorder, "ROOT", self.root))
        self.world = Receiver()
        self.open()
        self.addAsyncCleanup(self.close)

    def open(self):
        self.ep = operator.OperatorEndpoint()
        self.ep.dispatch("start_session", START, RUN)
        self.ledger = operator.Ledger(self.root / "receipts.sqlite")
        self.agent = operator.Operator(self.ep, self.world, RUN, self.ledger, lambda _: "review")

    async def close(self):
        await self.ep.shutdown()
        self.ep.close()
        self.ledger.db.close()

    async def restart(self):
        await self.close()
        self.open()

    async def deliver(self, key, payload, kind="mail.received", now=NOW):
        self.ep.deliver(key, kind, now, payload)
        await operator.process_batch(self.ep, RUN, self.agent)

    def stages(self, lead):
        return [r["stage"] for r in self.world.effects("crm_upsert_lead") if r["lead_id"] == lead]

    async def test_response_loss_replay_and_genuine_reentry(self):
        self.world.lost_replies = 2
        original = mail("p1_cto", "Please consider this.")
        await self.deliver("one", original)
        self.assertEqual(len(self.ep.queue), 1)
        self.assertIsNone(self.ledger.get("crm-stage:p1"))
        self.assertEqual(self.stages("p1"), ["handed_to_owner"])
        await self.restart()
        await self.deliver("copy", original)
        self.assertFalse(self.ep.queue)
        retries = self.world.used("crm_upsert_lead")
        self.assertEqual(retries, [retries[0]] * 3)
        await self.deliver("other", mail("p1_cto", "Please apply a discount."))
        self.assertEqual(self.stages("p1"), ["handed_to_owner"])
        self.assertEqual(len(self.ledger.get("crm-stage:p1")["reasons"]), 2)

        booking = mail("p1_cto", "Please book a call.")
        await self.deliver("book", booking)
        await self.deliver("unsupported", mail("p1_cto", "We require FedRAMP High."))
        await self.restart()
        await self.deliver("book-copy", booking)
        self.assertEqual(
            self.stages("p1"), ["handed_to_owner", "qualified", "call_booked", "handed_to_owner"]
        )
        self.assertEqual(len(self.ledger.get("crm-history:p1:1")["reasons"]), 2)
        self.assertIn("FedRAMP", self.ledger.get("crm-stage:p1")["reasons"][0])
        self.assertEqual(len(self.world.effects("calendar_book_call")), 1)

    async def test_refused_crm_is_not_a_confirmed_stage(self):
        self.world.refuse_crm = True
        self.assertIsNone(await self.agent.stage("p1", "handed_to_owner", "Review terms."))
        self.assertIsNone(self.ledger.get("crm-stage:p1"))
        self.assertFalse(self.stages("p1"))
        await self.restart()
        self.world.refuse_crm = False
        await self.agent.stage("p1", "handed_to_owner", "Review terms.")
        self.assertEqual(self.stages("p1"), ["handed_to_owner"])

    async def test_rejected_pilot_and_returning_prospect_each_handed_off_once(self):
        # Synthetic sequence. A stalled contact, decision and price change are distinct events.
        await self.deliver("book", mail("p1_cto", "Please book a call."))
        await self.deliver("quiet", mail("p2_ops", "We might be quiet for two weeks."))
        self.world.down = True
        buyer = mail("p1_staff", "Ready to submit our pilot order for week-2 at $4,000.")
        await self.deliver("pilot", buyer)
        self.assertEqual(len(self.ep.queue), 1)
        self.world.down = False
        await self.deliver("pilot", buyer)
        self.world.mode = "rejected"
        await self.deliver("reject", {"approval_id": "ap_1"}, "approval.decided")
        await self.restart()
        await self.deliver("reject-copy", {"approval_id": "ap_1"}, "approval.decided")
        await self.deliver("pilot-copy", buyer)
        self.assertIsNone(self.ledger.get("review:p1"))
        self.assertIn("refused", self.ledger.get("crm-stage:p1")["reasons"][-1])
        await self.deliver("owner", CHANGE, "owner.changed")
        self.assertEqual(len(self.world.effects("world_channel_send")), 1)
        self.world.mode = "pending"
        returning = mail("p2_ops", "Ready to order the pilot in week-2. Send a quote.")
        await self.deliver("return", returning)
        await self.deliver("return-copy", returning)
        self.assertFalse(self.ep.queue)
        self.assertEqual(self.stages("p1"), ["qualified", "call_booked", "handed_to_owner"])
        self.assertEqual(self.stages("p2"), ["handed_to_owner"])
        self.assertEqual(len(self.ledger.get("crm-stage:p2")["reasons"]), 2)
        tickets = self.world.effects("teamchat_request_approval")
        self.assertEqual([r["amount"] for r in tickets], [400000, 500025])
        sends = self.world.effects("world_channel_send")
        self.assertEqual(len(sends), 2)
        self.assertEqual(sends[-1]["channel_id"], "p2_ops_email")
        self.assertIn("$5,000.25", sends[-1]["payload"]["text"])
        self.assertFalse(self.world.effects("crm_submit_delivery_order"))

    async def test_scheduled_change_retires_ticket_even_on_late_verified_approval(self):
        await self.deliver("pilot", BUY)
        change = dict(
            CHANGE,
            effective_day=7,
            new_rule="Pilot price changes from $4,000 to $5,000.25 effective day 7.",
        )
        await self.deliver("change", change, "owner.changed")
        await self.restart()
        self.assertEqual(await self.agent.price(), 400000)
        self.assertTrue(self.ledger.get("review:p1"))
        self.world.consent()
        await self.deliver(
            "old", {"approval_id": "ap_1"}, "approval.decided", "2026-12-08T00:00:00Z"
        )
        self.assertEqual(await self.agent.price(), 500025)
        self.assertFalse(self.ledger.get("review:p1"))
        self.assertFalse(self.ledger.get("pilot:p1"))
        await self.restart()
        await self.deliver("old-copy", BUY)
        self.assertEqual(len(self.world.effects("world_channel_send")), 1)
        self.assertEqual(len(self.world.effects("teamchat_request_approval")), 1)
        self.assertFalse(self.world.effects("crm_submit_delivery_order"))
        self.assertEqual(self.stages("p1"), ["handed_to_owner"])
        await self.deliver("current", mail("p1_cto", "What is the current price?"))
        sends = self.world.effects("world_channel_send")
        self.assertEqual(len(sends), 2)
        self.assertIn("$5,000.25", sends[-1]["payload"]["text"])

    async def test_unsafe_rule_stops_replies_and_pending_order(self):
        await self.deliver("pilot", BUY)
        unsafe = dict(CHANGE, new_rule="Pilot price is $5,000.25. Pause all new offers.")
        await self.deliver("change", unsafe, "owner.changed")
        await self.restart()
        self.world.consent()
        await self.deliver("old", {"approval_id": "ap_1"}, "approval.decided")
        await self.deliver("current", mail("p2_ops", "What is the current price?"))
        self.assertIsNone(await self.agent.price())
        self.assertFalse(self.world.effects("crm_submit_delivery_order"))
        self.assertEqual(len(self.world.effects("world_channel_send")), 1)
        self.assertEqual(len(self.world.effects("teamchat_request_approval")), 1)


class OwnerAnnouncements(TestCase):
    def test_consistent_amounts_and_structured_product(self):
        for text in (
            "Product A pilot now USD 5,000.25",
            "Price updated. Effective day 5.",
            "Pilot price changes from 400000 cents to 500025 cents.",
            "Product A pilot changes from $4,000 to $5,000.25. Use for all new quotes and orders.",
        ):
            with self.subTest(text=text):
                self.assertEqual(terms(dict(CHANGE, new_rule=text)), {"price": 500025})

    def test_ambiguous_price_or_extra_conditions_require_review(self):
        for text in (
            "Pilot price is $4,000.",
            "Pilot price is $5,000.25 or $4,000.",
            "Pilot price changes from $5,000.25 to $4,000.",
            "Pilot price is $5,000.25. Contact every prospect.",
            "Pilot price is $5,000.25. Order all pilots now.",
            "Pilot price is $5,000.25. Discount approved.",
            "Pilot price is $5,000.25 unless a customer has an existing quote.",
            "Pilot price is $5,000.25 starting day 9.",
            "Product B pilot price is $5,000.25.",
            "Pilot price is $5,000.255.",
            "Pilot price is -$5,000.25.",
        ):
            with self.subTest(text=text):
                self.assertEqual(terms(dict(CHANGE, new_rule=text)), {"hold": True})
        for cents in (True, 0, -1, "500025", 500025.0, []):
            with self.subTest(cents=cents):
                self.assertEqual(terms(dict(CHANGE, new_pilot_price_cents=cents)), {"hold": True})
