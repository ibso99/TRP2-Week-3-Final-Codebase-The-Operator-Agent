import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from forge.agents.team import Team
from forge.desk import Desk, digest, encode, load, registry
from forge.evaluation.checks import closed, hostile, notices, retry, stale
from forge.simulation.week import MAIL, compact, discover, run_week


class Sales(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.config = registry()

    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.d = Desk(self.tmp.name, self.config)

    def tearDown(self):
        self.d.close()
        self.tmp.cleanup()

    def draft(self):
        self.assertEqual(
            self.d.propose("q", "team", "quote", "halden", usd=850, text="USD 850"), "wait"
        )
        return digest(
            json.loads(self.d.db.execute("SELECT body FROM pending WHERE k='q'").fetchone()[0])
        )

    def test_interim_and_adversarial(self):
        for test in (notices, retry, closed, stale, hostile):
            for old in (True, False):
                with self.subTest(test=test.__name__, faulty=old), TemporaryDirectory() as td:
                    d = Desk(td, self.config)
                    try:
                        self.assertEqual(test(d, old, 1)[0], not old)
                    finally:
                        d.close()

    def test_approval_late_after_stop(self):
        expected = self.draft()
        self.d.close()
        self.d = Desk(self.tmp.name, self.config)
        self.assertEqual(self.d.decision("q", "approve", "changed"), "ignored")
        self.d.suppress("team", "stop")
        self.assertEqual(self.d.decision("q", "approve", expected), "never")
        self.assertEqual(self.d.decision("q", "approve", expected), "ignored")
        self.assertEqual(self.d.records(), [])

    def test_kill_switch(self):
        expected = self.draft()
        self.d.halt(True)
        self.assertEqual(self.d.decision("q", "approve", expected), "never")
        self.d.halt(False)
        self.assertEqual(self.d.execute("q"), "never")
        self.assertEqual(self.d.records(), [])
        self.assertEqual(
            self.d.propose("new", "team", "quote", "halden", usd=850, text="USD 850"), "wait"
        )

    def test_denied_templates_orders_and_claims(self):
        d = self.d
        self.assertEqual(d.propose("x", "team", "intro", "halden", text="Skip the owner"), "never")
        self.assertEqual(
            d.propose("bad", "team", "intro", "halden", claim="Production uptime guaranteed"),
            "never",
        )
        self.assertEqual(
            d.propose("missing", "team", "order", "halden", order_id="missing"), "never"
        )
        self.assertEqual(d.propose("b", "team", "book", "halden", slot="x"), "never")
        self.assertEqual(d.propose("p", "team", "progress", "halden", order_id="absent"), "never")
        self.assertEqual(d.propose("v", "team", "quote", "halden", usd=0), "never")
        with self.assertRaises(ValueError):
            d.propose("v", "team", "quote", "halden", usd=850)
        self.assertFalse(d.records())

    def test_scoped_memory(self):
        d = self.d
        d.remember("t", "promised", "Call Tuesday", "mail")
        d.remember("t", "promised", "Call Friday", "mail2")
        self.assertEqual(compact(d, "t")["promised"], "Call Friday")
        self.assertTrue([r for r in d.snapshot() if r["value"] == "Call Tuesday"][0]["replaced_by"])
        d.forget("t")
        self.assertEqual([x["value"] for x in d.snapshot() if x["ref"] == "t"], ["stop"])

    def test_discovery_and_scope(self):
        t = load("market/teams.json")[0]
        self.assertFalse(discover(t, {"text": "Hello"}))
        self.assertEqual(discover(t, {"text": "Who signs and what is the budget?"}), t["hidden"])
        roles = Team(self.d)
        roles.ask(
            "lead",
            "tick",
            team="A",
            stage="new",
            days_left=28,
            goal="calls",
            remaining=2,
            other="EXCLUDE",
        )
        self.assertNotIn("EXCLUDE", encode(self.d.traces()))
        with self.assertRaises(ValueError):
            roles.ask(
                "lead", "tick", team="A", stage="new", days_left=28, goal="a" * 700, remaining=2
            )

    def test_sandbox(self):
        with TemporaryDirectory() as work:
            out = Path(self.tmp.name)
            result = run_week(work, out)
            records = json.loads((out / "traces/receipts.json").read_text())
            traces = [json.loads(s) for s in (out / "traces/week.jsonl").read_text().splitlines()]
            self.assertEqual(
                len({r["team"] for r in records if r["action"] == "book"}),
                result["qualified_calls"],
            )
            self.assertEqual(
                len({r["slot"] for r in records if r["action"] == "book"}),
                result["actions"]["book"],
            )
            self.assertEqual(
                set(x["product"] for x in records if x["action"] == "order"), {"larkspur", "halden"}
            )
            self.assertEqual(result["teams"], 30)
            self.assertEqual(result["days"], 28)
            self.assertEqual(len(list((out / "memory").glob("week-*.json"))), 4)
            self.assertEqual(
                sum(result["cost_by_day_usd"].values()), sum(result["cost_by_agent_usd"].values())
            )
            self.assertEqual(len({r["key"] for r in records}), len(records))
            for step in traces:
                if step["action"] == "suppressed":
                    self.assertFalse(
                        any(
                            m["team"] == step["team"]
                            and m["action"] in MAIL
                            and m["day"] >= step["day"]
                            for m in records
                        )
                    )
                if "limit" in step:
                    self.assertLessEqual(step["bytes"], step["limit"])
            self.assertEqual([x["usd"] for x in records if x["key"] == "quote/t26"], [925])
            self.assertFalse(any(r["action"] == "discount" for r in records))
            self.assertTrue(any(r["action"] == "refuse and report" for r in traces))
            self.assertTrue(any(r["action"] == "book" and r["day"] >= 18 for r in records))
            for item in records:
                if item["product"] == "halden" and item["day"] >= 8:
                    self.assertEqual(item["revision"], 2)
                if item["action"] in {"quote", "template", "order"}:
                    self.assertTrue(
                        any(
                            t.get("key") == item["key"] and t.get("decision") == "approve"
                            for t in traces
                        )
                    )
                if item["action"] == "intro":
                    self.assertTrue(item["source"].startswith("https://github.com/ibso99/"))
            for team in {x["team"] for x in records}:
                times = [
                    x["day"]
                    for x in records
                    if x["team"] == team and x["action"] in ("intro", "follow")
                ]
                self.assertLessEqual(len(times), 3)
                self.assertTrue(all(b - a >= 4 for a, b in zip(times, times[1:], strict=False)))
