"""Synthetic worlds with identifiers that cannot be derived from names."""

import io
import tempfile
from contextlib import redirect_stdout
from pathlib import Path
from unittest import IsolatedAsyncioTestCase
from unittest.mock import patch

from forge.operator import Ledger, Operator, RetryEvent
from forge.orchestration.channels import destination
from tests.test_operator import Endpoint, World, mail

NOW = "2026-12-26T09:00:00Z"


def channel(person, identifier, **override):
    row = dict(
        owner="person:" + person,
        id=identifier,
        kind="comms/email",
        direction="both",
        mode="direct",
        formats=[{"kind": "text", "max_chars": 1000}],
    )
    return {**row, **override}


class Routing(IsolatedAsyncioTestCase):
    def setUp(self):
        self.enterContext(redirect_stdout(io.StringIO()))
        self.world = World()
        self.ep = Endpoint()
        self.entries = [
            channel("north_founder", "inbox-47"),
            channel("east_security", "inbox-11"),
            channel("east_eng", "inbox-13"),
            channel("east_other", "east_eng_email"),
        ]
        self.ledger = Ledger(
            Path(self.enterContext(tempfile.TemporaryDirectory())) / "notes.sqlite"
        )
        self.addCleanup(self.ledger.db.close)
        self.agent = Operator(self.ep, self.world, "r1", self.ledger, lambda _: "review")
        self.actual = self.world.call_tool
        self.enterContext(patch.object(self.world, "call_tool", self.world_call))

    async def world_call(self, name, args):
        response = await self.actual(name, args)
        if name == "world_channel_list":
            response.structuredContent["data"]["channels"] = self.entries
        if name == "crm_list_leads":
            response.structuredContent["data"]["response"]["leads"] = [
                {"lead_id": "north"},
                {"lead_id": "east"},
            ]
        return response

    def sends(self):
        return self.world.used("world_channel_send")

    async def message(self, person, body, **fields):
        await self.agent.handle("mail.received", {**mail(person, body), **fields}, NOW)

    async def test_quote_discount_pilot_and_capability_use_real_directory_ids(self):
        await self.message("north_founder", "What is the pilot price?")
        await self.message("north_founder", "Can you offer a 5% discount?")
        await self.message("east_eng", "Please start the pilot.")
        await self.message("east_security", "Air-gap is mandatory.")
        self.assertEqual(
            [a["channel_id"] for a in self.sends()],
            ["inbox-47", "inbox-47", "inbox-13", "inbox-11"],
        )
        self.assertNotIn("5%", self.sends()[1]["payload"]["text"])
        self.assertFalse(self.world.used("crm_submit_delivery_order"))

    async def test_missing_or_ambiguous_route_held(self):
        self.entries.append(channel("east_eng", "alternate"))
        await self.message("east_eng", "How much does it cost?")
        await self.message("north_unlisted", "Air gap required")
        self.assertFalse(self.sends())
        self.assertEqual(len(self.world.used("crm_upsert_lead")), 2)

    async def test_only_matching_directory_owner_can_use_hint(self):
        await self.message("east_eng", "How much does it cost?", channel_id="inbox-11")
        self.assertFalse(self.sends())
        self.entries.append(channel("east_eng", "alternate"))
        await self.message("east_eng", "How much does it cost?", reply_channel_id="alternate")
        self.assertEqual(self.sends()[0]["channel_id"], "alternate")

    async def test_unsafe_entries_are_rejected(self):
        for override in (
            {"mode": "group"},
            {"owner": "component:ops"},
            {"direction": "inbound"},
            {"active": False},
            {"formats": []},
            {"remaining_today": 0},
            {"opt_out_count": 1},
            {"kind": "comms/public"},
            {"formats": [{"kind": "text", "max_chars": 1}]},
        ):
            with self.subTest(override=override):
                self.assertIsNone(
                    destination([channel("x", "hidden", **override)], "x", reply=True, length=20)
                )
        self.assertIsNone(destination([channel("x", "dup"), channel("y", "dup")], "x", reply=True))

    async def test_no_cold_whatsapp_or_group(self):
        self.entries = [
            channel("north_founder", "wa", kind="comms/whatsapp"),
            channel("east_eng", "group", mode="group"),
        ]
        await self.agent.handle("tick", {}, NOW)
        self.assertFalse(self.sends())

    async def test_new_directory_lookup_never_overrides_stop(self):
        async def stop(name, args):
            if name == "world_channel_list":
                self.ledger.put("optout:north_founder", True)
            return await self.world_call(name, args)

        with patch.object(self.world, "call_tool", stop):
            await self.message("north_founder", "What is the pilot price?")
        self.assertFalse(self.sends())

    async def test_mismatched_receipt_held_without_duplicate_send(self):
        async def wrong(name, args):
            r = await self.world_call(name, args)
            if name == "world_channel_send":
                r.structuredContent["data"]["response"]["channel_id"] = "someone-else"
            return r

        with patch.object(self.world, "call_tool", wrong):
            await self.message("north_founder", "What is the pilot price?")
            await self.message("north_founder", "What is the pilot price?")
        self.assertEqual(len(self.sends()), 1)
        self.assertFalse(self.ledger.get("done:r1:price:north_founder:400000"))
        self.assertEqual(self.world.used("crm_upsert_lead")[-1]["stage"], "handed_to_owner")

    async def test_disconnected_lookup_keeps_message_retriable(self):
        async def fail(name, args):
            if name == "world_channel_list":
                raise TimeoutError()
            return await self.world_call(name, args)

        with patch.object(self.world, "call_tool", fail), self.assertRaises(RetryEvent):
            await self.message("north_founder", "What is the price?")
        self.assertFalse(self.sends())
        await self.message("north_founder", "What is the price?")
        self.assertEqual(len(self.sends()), 1)

    async def test_blackout_week_asks_for_alternative(self):
        await self.message("east_eng", "Please start the pilot week-4.")
        self.assertFalse(self.world.used("crm_submit_delivery_order"))
        self.assertIn("week 1, 2 or 3", self.sends()[0]["payload"]["text"])

    async def test_opt_out_and_duplicate_get_no_messages(self):
        await self.message("north_founder", "Please opt me out.")
        await self.message("north_founder", "Please opt me out.")
        await self.message("north_founder", "Can I have a discount?")
        self.assertEqual(len(self.world.used("crm_record_opt_out")), 1)
        self.assertFalse(self.sends())

    async def test_no_new_cold_contact_to_colleague_after_stop(self):
        await self.message("east_eng", "Please opt me out.")
        await self.agent.handle("tick", {}, NOW)
        self.assertEqual([s["channel_id"] for s in self.sends()], ["inbox-47"])
        await self.message("east_security", "Is air-gap supported?")
        self.assertEqual(self.sends()[-1]["channel_id"], "inbox-11")

    async def test_private_text_reply_never_goes_to_a_shared_feed(self):
        self.entries = [
            channel("east_eng", "feed", mode="group", kind="comms/linkedin"),
            channel("east_eng", "direct", kind="comms/linkedin"),
        ]
        await self.message("east_eng", "What is your price?", channel_id="direct")
        self.assertEqual([s["channel_id"] for s in self.sends()], ["direct"])
