"""Falsification checks for the public Market 5 audit."""

import unittest

from tools.verify_decisions import check_trials
from tools.verify_submission import ARCHIVE, REPLAY, ROOT, audit_authority, lines, read
from tools.verify_usage import reconcile_steps


class EvidenceInvariants(unittest.TestCase):
    def setUp(self):
        self.steps = lines(REPLAY / "week.jsonl")

    def check_authority(self):
        receipts = {r["key"]: r for r in read(REPLAY / "receipts.json")}
        facts = read(ROOT / "memory/market5-replay/day-28.json")
        return audit_authority(self.steps, receipts, facts, read(ROOT / "market/teams.json"))

    def test_missing_refusal_is_detected_even_without_a_bad_receipt(self):
        self.assertEqual(self.check_authority(), (67, 22, 1))
        self.steps = [s for s in self.steps if s.get("reason") != "injection"]
        with self.assertRaisesRegex(ValueError, "hostile market replies"):
            self.check_authority()

    def test_approval_for_another_body_is_detected(self):
        from tools.verify_submission import canonical, sha

        offer = next(s for s in self.steps if s["action"] == "quote" and s.get("tier") == "wait")
        offer["context"]["usd"] += 1
        offer["revision_hash"] = sha(canonical(offer["context"]))
        with self.assertRaisesRegex(ValueError, "matching prior approval"):
            self.check_authority()

    def test_duplicate_trial_and_false_pass_are_detected(self):
        row = dict(
            case="x",
            role="lead",
            trial=1,
            expected=["review"],
            choice="review",
            applied="review",
            raw_pass=True,
            guarded_pass=True,
        )
        with self.assertRaisesRegex(ValueError, "trial number"):
            check_trials([row, row], 1, 2)
        with self.assertRaisesRegex(ValueError, "judgment"):
            check_trials([dict(row, applied="quote")], 1, 1)

    def test_totals_can_hide_compensating_errors(self):
        card = read(ARCHIVE / "scorecard.json")
        reconcile_steps(self.steps, card)
        calls = [s for s in self.steps if "model_call" in s]
        for i, day in enumerate((1, 2)):
            for j, role in enumerate(("lead", "research")):
                row = next(s for s in calls if s["day"] == day and s["agent"] == role)
                row["input_tokens"] += 1 if i == j else -1
        # Per-agent, per-day and grand totals still match here.
        with self.assertRaisesRegex(ValueError, "input_tokens mismatch"):
            reconcile_steps(self.steps, card)
