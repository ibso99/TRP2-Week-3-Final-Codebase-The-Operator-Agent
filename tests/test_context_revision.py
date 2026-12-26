"""Verify the current context in actual job prompts and across session restarts."""

import io
import json
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from forge.desk import encode
from forge.simulation.calendar import drive, task, template
from forge.simulation.fixtures import incoming
from tests.test_graph import session


class ContextRevision(unittest.TestCase):
    def setUp(self):
        self.path = Path(self.enterContext(TemporaryDirectory()))
        self.enterContext(redirect_stdout(io.StringIO()))

    def introduce(self, env):
        env.start("walk", True)
        for version in ("discovery-v1", "budget-v1"):
            env.run_event(template("larkspur", version, 1))
        env.run_event(task("intro", "bl", 1))
        self.assertIsNotNone(env.desk.receipt("intro/bl"))

    def test_legacy_profile_cannot_override_latest_name_or_fit(self):
        with session(self.path) as env:
            self.introduce(env)
            d = env.desk
            d.remember("bl", "first", "Mélina", "owner.correction")
            record = env.store.get(("prospects",), "bl").value
            env.store.put(("prospects",), "bl", dict(record, first="Stale", fit="halden"))
        with session(self.path) as env:
            env.start("walk", True)
            self.assertEqual(env.store.get(("prospects",), "bl").value, record)
            self.assertEqual(env.desk.profile("bl")["fit"], "larkspur")
            env.run_event(task("follow", "bl", 5))
            receipt = env.desk.receipt("follow/bl/1")
            self.assertIn("Mélina", receipt["text"])
            self.assertEqual(receipt["product"], "larkspur")
            env.desk.remember("bl", "fit", "halden", "research.correction")
            self.assertEqual(env.desk.profile("bl")["fit"], "halden")
            # Changing the fit cannot authorize a follow-up for a different original offer.
            env.run_event(task("follow", "bl", 9))
            self.assertIsNone(env.desk.receipt("follow/bl/2"))

    def test_compaction_preserves_commitments_and_limits_real_model_inputs(self):
        with session(self.path) as env:
            self.introduce(env)
            d = env.desk
            d.remember("bl", "promised", "Check Friday before booking.", "buyer.reply")
            d.set("work", "bl", "next", 3, "schedule")
            d.set("work", "bl", "receipt", "order/larkspur/bl", "receiver")
            d.remember("bl", "private_note", "excluded", "test")
            d.remember("gc", "promised", "Other team's promise", "test")
            for n in range(80):
                d.set("work", "bl", "open_question", f"Question {n}?", "reply")
                d.remember("bl", "decision", f"Decider {n}", "reply")
            view = d.compact("bl")
            self.assertEqual(view["prospect"]["decision"], "Decider 79")
            self.assertNotIn("private_note", view["prospect"])
            self.assertEqual(
                view["work"],
                dict(next=3, receipt="order/larkspur/bl", open_question="Question 79?"),
            )
            self.assertLess(len(encode(view).encode()), len(encode(d.snapshot()).encode()) // 10)
        with session(self.path) as env:
            env.start("walk", True)
            self.assertEqual(env.desk.compact("bl"), view)
            self.assertEqual(env.desk.profile("bl")["objection"], "Question 79?")
            env.run_event(task("reply", "bl", 2, reply="Could you confirm the price?"))
            row = next(r for r in env.brain.calls if r["agent"] == "conversation")
            context = json.loads(row["messages"][1]["content"])
            self.assertEqual(context["open"], "Check Friday before booking.")
            self.assertNotIn("Other team's promise", encode(context))
            self.assertNotIn("excluded", encode(context))
            for step in env.desk.traces():
                if "model_call" in step:
                    self.assertLessEqual(step["bytes"], step["limit"])

    def test_forget_while_waiting_blocks_approval_and_grant_recreation(self):
        with session(self.path) as env:
            for _ in range(3):
                self.assertFalse(drive(env, "walk", False))
                env.decide(env.pending()["ticket"], "approve")
            self.assertFalse(drive(env, "walk", False))
            pending = env.pending()
            self.assertEqual(pending["evidence"]["action"], "order")
            self.assertIsNotNone(env.store.get(("authorizations", "bl"), "scope"))
            prior = env.desk.records()
            traces = env.desk.traces()
            env.desk.forget("bl")
            env.desk.forget("bl")
            self.assertEqual(env.desk.traces(), traces)
        with session(self.path) as env:
            self.assertEqual(env.decide(pending["ticket"], "approve")["outcome"], "never")
            self.assertIsNone(incoming(env, "bl", 1))
            self.assertEqual(env.desk.records(), prior)
            self.assertIsNone(env.store.get(("prospects",), "bl"))
            self.assertFalse(env.store.search(("authorizations", "bl")))
            self.assertFalse(env.store.search(("activity", "bl")))
            env.desk.remember("bl", "permission", "open", "late")
            env.desk.set("work", "bl", "next", 5, "late")
            self.assertEqual(
                env.desk.compact("bl"), {"prospect": {"permission": "stop"}, "work": {}}
            )
            self.assertEqual(
                [r["value"] for r in env.desk.snapshot() if r["ref"] == "bl"], ["stop"]
            )

    def test_interrupted_cleanup_finishes_on_open_without_touching_other_teams(self):
        with session(self.path) as env:
            self.introduce(env)
            incoming(env, "bl", 1)
            env.store.put(("activity", "bl2"), "event", {"kept": True})
            env.desk.remember("bl2", "first", "Other", "directory")
            env.desk.set("work", "slot-1", "booked", "bl", "call/bl")
            with patch.object(env.store, "delete", side_effect=RuntimeError("interruption")):
                with self.assertRaises(RuntimeError):
                    env.desk.forget("bl")
            self.assertEqual(env.desk.profile("bl"), {"permission": "stop"})
        with session(self.path) as env:
            self.assertIsNone(env.store.get(("prospects",), "bl"))
            self.assertFalse(env.store.search(("authorizations", "bl")))
            self.assertFalse(env.store.search(("activity", "bl")))
            self.assertEqual(env.store.get(("activity", "bl2"), "event").value, {"kept": True})
            self.assertEqual(env.desk.fact("bl2", "first"), "Other")
            self.assertIs(env.desk.get("work", "slot-1", "booked"), True)
            self.assertIsNotNone(env.desk.receipt("intro/bl"))
            self.assertIsNotNone(env.desk.offer("larkspur"))
