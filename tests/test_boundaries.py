"""A scripted buyer is a fixture. A model cannot sign, consent or override an opt-out."""

import io
import json
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from tempfile import TemporaryDirectory

from forge.simulation.calendar import drive, task, template
from forge.simulation.fixtures import incoming
from forge.simulation.week import WORDS
from tests.test_graph import session


class Boundaries(unittest.TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        quiet = redirect_stdout(io.StringIO())
        quiet.__enter__()
        self.addCleanup(quiet.__exit__, None, None, None)

    def introduced(self, env):
        env.start("walk", True)
        env.run_event(template("larkspur", "discovery-v1", 1))
        env.run_event(template("larkspur", "budget-v1", 1))
        env.run_event(task("intro", "bl", 1))
        self.assertTrue(env.desk.receipt("intro/bl"))

    def test_message_alone_cannot_sign_or_book(self):
        for label in ("pilot", "book"):
            with self.subTest(label=label), session(self.root / label) as env:
                self.introduced(env)
                result = env.job(task("reply", "bl", 2, reply=WORDS[label]))
                self.assertEqual(result["outcome"], "review")
                self.assertFalse(env.desk.fact("bl", "consent"))
                self.assertFalse(env.desk.fact("bl", "signed"))
                self.assertIsNone(env.desk.get("work", "bl", "next"))
                self.assertEqual(len(env.desk.records()), 3)

    def test_withdrawal_during_owner_wait(self):
        with session(self.root) as env:
            env.start("walk", False)
            for _ in range(3):
                self.assertFalse(drive(env, "walk", False))
                env.decide(env.pending()["ticket"], "approve")
            self.assertFalse(drive(env, "walk", False))
            item = env.pending()
            self.assertEqual(item["evidence"]["action"], "order")
            env.store.delete(("authorizations", "bl"), "scope")
            self.assertEqual(env.decide(item["ticket"], "approve")["outcome"], "never")
            self.assertFalse(any(row["action"] == "order" for row in env.desk.records()))

    def test_recovery_rechecks_withdrawn_authority_before_dispatch(self):
        with session(self.root) as env:
            env.start("walk", False)
            for _ in range(3):
                self.assertFalse(drive(env, "walk", False))
                env.decide(env.pending()["ticket"], "approve")
            self.assertFalse(drive(env, "walk", False))
            item = env.pending()
            body = item["evidence"]
            self.assertEqual(env.desk.allowed(body, True)[0], "tell")
            # Model a process that ended after the approval but before receiver commit.
            env.desk.db.execute(
                "INSERT INTO pending VALUES(?,?,'inflight','approve')",
                (item["key"], json.dumps(body)),
            )
            env.store.delete(("authorizations", "bl"), "scope")
        with session(self.root) as env:
            env.start("walk", False)
            self.assertIsNone(env.desk.receipt(item["key"]))
            self.assertEqual(env.desk.traces()[-1]["tier"], "never")

    def test_mismatched_signature(self):
        with session(self.root) as env:
            self.introduced(env)
            reply = incoming(env, "bl", 1)
            ref = (("authorizations", "bl"), "scope")
            grant = env.store.get(*ref).value
            env.store.put(*ref, dict(grant, revision=grant["revision"] + 1))
            result = env.job(task("reply", "bl", 2, reply=reply))
            self.assertEqual(result["outcome"], "review")
            self.assertFalse(env.desk.fact("bl", "signed"))

    def test_stop_overrides_review_even_before_intro(self):
        with session(self.root) as env:
            env.start("walk", False)
            env.desk.remember("bl", "permission", "review", "test")
            env.desk.set("work", "bl", "next", 4, "test")
            env.job(task("reply", "bl", 1, reply="Please stop emailing us."))
            self.assertEqual(env.brain.calls, [])
        with session(self.root) as env:
            self.assertEqual(env.desk.fact("bl", "permission"), "stop")
            self.assertIsNone(env.desk.get("work", "bl", "next"))
            self.assertEqual(env.job(task("intro", "bl", 2))["outcome"], "contact blocked")

    def test_forecast_precedes_first_message_and_is_pinned(self):
        with session(self.root) as env:
            self.assertFalse(drive(env, "market", False))
            self.assertEqual(env.desk.traces()[0]["trigger"], "forecast.plan")
            self.assertEqual(env.setting("forecast"), {"7": 8, "28": 12})
            self.assertFalse(drive(env, "market", False))
            self.assertEqual(
                len([r for r in env.desk.traces() if r["trigger"] == "forecast.plan"]), 1
            )
            self.assertFalse(env.desk.records())
