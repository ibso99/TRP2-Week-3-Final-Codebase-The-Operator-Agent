import io
import json
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from tempfile import TemporaryDirectory

from forge.evaluation.evidence import generate
from forge.simulation.calendar import drive
from tests.test_graph import session


class MarketEvidence(unittest.TestCase):
    def test_reconcile_market_and_detect_tampering(self):
        with TemporaryDirectory() as tmp, redirect_stdout(io.StringIO()):
            folder = Path(tmp)
            with session(folder) as env:
                self.assertTrue(drive(env, "market", True))
                calls = len(env.brain.calls)
            before = (folder / "desk.sqlite").read_bytes()
            card = generate(folder)
            self.assertEqual((folder / "desk.sqlite").read_bytes(), before)
            self.assertEqual(len(card["prospects"]), 30)
            self.assertTrue(card["fixture"])
            self.assertEqual(card["booked"], 7)
            self.assertEqual([entry["day"] for entry in card["forecasts"]], [7, 28])
            self.assertTrue(card["forecasts"][0]["revise"])
            self.assertTrue(any(item["revision"] == 2 for item in card["commercial_evidence"]))
            sizes = card["context_comparison"]
            self.assertLess(sizes["scoped_bytes"], sizes["shared_bytes"])
            self.assertEqual(card["states"]["opted out"], 3)
            self.assertEqual(card["states"]["pilot updated"], 3)
            self.assertEqual(sum(x["calls"] for x in card["by_day_agent"]), calls)
            self.assertEqual(sum(x["input_tokens"] for x in card["by_day_agent"]), 91 * calls)
            self.assertEqual(len(card["roles"]), 5)
            self.assertIn("Test fixture", (folder / "evidence/owner.md").read_text())
            for field in [
                "messages",
                "UNREVIEWED",
                "system prompt",
                "budget_usd",
                "decision maker",
            ]:
                self.assertNotIn(field, json.dumps(card))
            path = folder / "traces/receipts.json"
            path.write_text("[]")
            with self.assertRaisesRegex(ValueError, "Receipt export"):
                generate(folder)

    def test_reject_incomplete_run(self):
        with TemporaryDirectory() as tmp:
            folder = Path(tmp)
            (folder / "result.json").write_text('{"mode":"market","complete":false}')
            with self.assertRaisesRegex(ValueError, "Finish"):
                generate(folder)
            self.assertFalse((folder / "evidence").exists())
