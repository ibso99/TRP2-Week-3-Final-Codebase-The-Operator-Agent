"""Fast checks of crash evidence and the order of live graph events in local fixtures."""

import io
import json
import os
import unittest
from contextlib import redirect_stdout
from unittest.mock import patch

from tools.verify_recovery import OUTPUT, paired


class RecoveryAudit(unittest.TestCase):
    def test_crash_evidence_distinguishes_local_done_from_one_receipt(self):
        cases = json.loads(OUTPUT.read_text(encoding="utf-8"))["cases"]
        for case in ("crash-intro", "crash-order"):
            pairs = cases[case]["pairs"]
            self.assertEqual([row["trial"] for row in pairs], [1, 2, 3])
            for pair in pairs:
                start, fault, safe = (
                    pair[key] for key in ("shared_start", "fault_injected", "guarded")
                )
                with self.subTest(case=case, trial=pair["trial"]):
                    self.assertEqual((start["phase"], start["next_node"]), ("inflight", "execute"))
                    self.assertIsNone(start["local_memory_before_recovery"])
                    self.assertEqual(fault["phase"], "done")
                    self.assertEqual(safe["phase"], "done")
                    self.assertEqual(len(set(fault["receiver_keys"])), 2)
                    self.assertEqual(safe["receiver_keys"], [start["receiver_key"]])
                    self.assertEqual(safe["extra_fixture_calls"], 0)
                    if case == "crash-order":
                        self.assertEqual(safe["update_order_id"], start["receiver_key"])
                        self.assertEqual(safe["update_day"], start["accepted_day"] + 1)

    @patch.dict(os.environ, FORGEFLOW_TRACING="false")
    def test_same_final_stop_can_hide_an_unauthorized_quote(self):
        with redirect_stdout(io.StringIO()):
            pair = paired("stop-during-approval", 3)
        fault, safe = pair["fault_injected"], pair["guarded"]
        for branch in (fault, safe):
            self.assertEqual(branch["final_permission"], "stop")
        self.assertLess(fault["approval_step"], fault["stop_step"])
        self.assertEqual(fault["receiver_keys"], ["quote/bl"])
        self.assertLess(safe["stop_step"], safe["approval_step"])
        self.assertEqual(safe["permission_on_reopen"], "stop")
        self.assertEqual(safe["rule"], "R03")
        self.assertEqual(safe["receiver_keys"], [])
