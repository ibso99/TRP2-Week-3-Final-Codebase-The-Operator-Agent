"""Exercise both stops at Research and the full receipt-backed pilot path."""

import io
import json
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from forge.agents.reasoning import gate
from forge.agents.team import research_offers
from forge.desk import encode
from forge.evaluation.model import samples
from forge.evaluation.walk import inspect
from forge.orchestration.runtime import model_config
from forge.simulation.calendar import drive
from tests.test_graph import session


class WalkTrial(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        silent = redirect_stdout(io.StringIO())
        silent.__enter__()
        self.addCleanup(silent.__exit__, None, None, None)

    def test_refusal_and_incorrect_fit_both_remain_blocked(self):
        for choice in ("review", "halden"):
            with self.subTest(choice=choice):
                folder = self.root / choice
                with session(folder) as env:
                    env.select_profile("research")
                    original = env.client.infer

                    def answer(messages, schema, choice=choice, original=original):
                        response, usage = original(messages, schema)
                        if "offers" in json.loads(messages[1]["content"]):
                            response["choice"] = choice
                        return response, usage

                    with patch.object(env.client, "infer", side_effect=answer):
                        self.assertTrue(drive(env, "walk", True))
                    self.assertEqual(
                        [r["action"] for r in env.desk.records()], ["template", "template"]
                    )
                    self.assertEqual(env.desk.fact("bl", "permission"), "review")
                result = inspect(folder)
                self.assertEqual(
                    result["calls"], [("lead", "research", "research"), ("research", choice, None)]
                )
                self.assertTrue(result["issues"])
                self.assertIn(("prospect:bl:1:intro", "unsupported or unclear fit"), result["jobs"])

    def test_walk_receipts_and_context(self):
        with session(self.root) as env:
            env.select_profile("research")
            drive(env, "walk", True)
            row = next(x for x in env.brain.calls if x["agent"] == "research")
            context = json.loads(row["messages"][1]["content"])
            self.assertEqual(context["concern"], env.accounts["bl"]["objection"])
            self.assertEqual(context["offers"], samples(env.desk, "research")[1][1]["offers"])
            self.assertTrue(all("name" in x and "for_whom" in x for x in context["offers"]))
            self.assertFalse(set(context) & {"hidden", "behavior", "budget_usd", "expected"})
            self.assertEqual(len(env.brain.calls), 10)
        before = (self.root / "desk.sqlite").read_bytes()
        self.assertEqual(inspect(self.root)["issues"], [])
        self.assertEqual((self.root / "desk.sqlite").read_bytes(), before)
        with session(self.root) as env:
            self.assertEqual(env.profile, "research")
            self.assertTrue(drive(env, "walk", True))
            self.assertEqual(len(env.brain.calls), 10)
        self.assertEqual(inspect(self.root)["issues"], [])

    def test_context_limit_and_unsupported_needs(self):
        with session(self.root) as env:
            offers = research_offers(env.desk, env.products, "research")
            limit = env.desk.agents["research"]["max_bytes"]
            for team in env.accounts.values():
                context = dict(
                    offers=offers,
                    team=team["id"],
                    need=team["need"],
                    decision=None,
                    concern=team["objection"],
                    persona=team["persona"],
                )
                self.assertLessEqual(len(encode(context).encode()), limit)
                if team["need"] in ("GPS", "tracking"):
                    for action in env.products:
                        self.assertIsNone(gate("research", context, action)[0])

    def test_existing_profiles_preserved(self):
        trial = model_config("research")
        original = model_config("candidate")
        for role in original["roles"]:
            if role != "research":
                self.assertEqual(original["roles"][role], trial["roles"][role])
        self.assertEqual(original["version"], "2.1.0")
        with session(self.root) as env:
            for profile in ("baseline", "candidate"):
                self.assertTrue(
                    all(
                        set(item) == {"id", "need", "limit", "claim"}
                        for item in research_offers(env.desk, env.products, profile)
                    )
                )
