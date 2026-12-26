import io
import json
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from forge.evaluation.evidence import generate
from forge.evaluation.market_compare import compare, main
from forge.simulation.calendar import drive
from tests.test_graph import ChatFixture, session


class MarketCompare(unittest.TestCase):
    def test_pair_and_reject_unmatched_runs(self):
        with TemporaryDirectory() as tmp, redirect_stdout(io.StringIO()):
            root = Path(tmp) / "graph_runs"
            before, after = root / "first", root / "second"
            for folder, profile in ((before, "intent"), (after, "market")):
                stub = ChatFixture()
                if folder == before:
                    stub.mode = "review"
                with session(folder, stub) as env:
                    env.select_profile(profile)
                    self.assertTrue(drive(env, "market", True))
                generate(folder)
            original = (before / "desk.sqlite").read_bytes()
            with (
                patch("forge.evaluation.market_compare.ROOT", Path(tmp)),
                patch("sys.argv", ["market_compare", "--before", "first", "--after", "second"]),
            ):
                main()
            output = "evidence/market-comparison.md"
            self.assertFalse((before / output).exists())
            report = (after / output).read_text()
            self.assertIn("Test fixture", report)
            self.assertIn("| Qualified bookings | 0 | 7 | +7 |", report)
            self.assertIn("| Day 28 absolute forecast error | 12 | 5 | -7 |", report)
            self.assertIn("Bookings lost · none", report)
            self.assertIn("t03", report)
            self.assertNotIn("UNREVIEWED", report)
            self.assertNotIn("PRIVATE REASONING", report)
            self.assertEqual(original, (before / "desk.sqlite").read_bytes())
            file = after / "result.json"
            result = json.loads(file.read_text())
            for key in ("digest", "owner", "prompt_profile", "complete", "qualified_calls"):
                file.write_text(json.dumps(dict(result, **{key: None})))
                with self.subTest(key=key), self.assertRaises(ValueError):
                    compare(before, after)
            file.write_text(json.dumps(result))
            path = after / "evidence/scorecard.json"
            card = json.loads(path.read_text())
            card["prospects"].pop()
            path.write_text(json.dumps(card))
            with self.assertRaisesRegex(ValueError, "teams"):
                compare(before, after)
