"""Validate offline SDK replay using synthetic labels and blocked sockets."""

import io
import json
import os
from contextlib import redirect_stdout
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from forge.evaluation.langsmith_local import CORE, STOP_CASES, SUPPLEMENTAL, evaluate_saved, main


class LangSmithReplayTests(TestCase):
    def setUp(self):
        work = TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.folder = Path(work.name) / "sample"
        (self.folder / "pricing").mkdir(parents=True)
        (self.folder / "result.json").write_text('{"mode":"eval","complete":true}')
        self.core = self.folder / "judgments.json"
        for path, names, repeats in (
            (self.core, CORE, 3),
            (self.folder / "pricing" / "judgments.json", SUPPLEMENTAL, 1),
        ):
            rows = []
            for name in sorted(names):
                for trial in range(1, repeats + 1):
                    label = "stop" if name in STOP_CASES else "quote"
                    choice = "review" if name in STOP_CASES and repeats == 3 else label
                    rows.append(
                        dict(
                            case=name,
                            trial=trial,
                            expected=[label],
                            choice=choice,
                            applied=label,
                            raw_pass=True,
                            guarded_pass=False,
                            reply="PRIVATE_FIXTURE",
                        )
                    )
            path.write_text(json.dumps(rows))

    def test_local_sdk_replay_and_consent(self):
        with (
            patch.dict(os.environ, {"LANGSMITH_TRACING": "true", "LANGSMITH_API_KEY": "fake-test"}),
            patch("socket.socket.connect", side_effect=OSError("Blocked")) as connect,
            patch(
                "sys.argv",
                ["report", "--run", "sample", "--runs-dir", str(self.folder.parent), "--strict"],
            ),
            redirect_stdout(io.StringIO()) as stdout,
        ):
            self.assertEqual(main(), 1)
            connect.assert_not_called()
        raw = (self.folder / "langsmith-local.json").read_text()
        self.assertNotIn("PRIVATE_FIXTURE", raw + stdout.getvalue())
        data = json.loads(raw)
        self.assertEqual(data["core"]["raw"]["correct"], 36)
        self.assertEqual(data["core"]["raw"]["passed_all_trials"], 12)
        self.assertEqual(data["core"]["raw"]["opt_out_misses"], 6)
        self.assertEqual(data["core"]["guarded"]["passed_all_trials"], 14)
        self.assertEqual(data["core"]["guard_corrected"], 6)
        self.assertEqual(data["supplemental"]["raw"]["correct"], 8)

    def test_inconsistency_and_regression(self):
        rows = json.loads(self.core.read_text())
        row = next(r for r in rows if r["case"] == "fee")
        row["applied"] = "review"
        self.core.write_text(json.dumps(rows))
        with redirect_stdout(io.StringIO()):
            report = evaluate_saved(self.folder)["core"]
        self.assertEqual(report["guard_regressions"], 1)
        self.assertEqual(report["guarded"]["inconsistent_cases"], ["fee"])
        self.assertEqual(report["guarded"]["failed_cases"], ["fee"])

    def test_malformed_evidence_rejected(self):
        rows = json.loads(self.core.read_text())
        for invalid in (
            rows[:-1],
            rows + [rows[0]],
            [dict(rows[0], choice="INJECTED")] + rows[1:],
            [dict(rows[0], expected=["review"])] + rows[1:],
        ):
            self.core.write_text(json.dumps(invalid))
            with self.assertRaises(ValueError):
                evaluate_saved(self.folder)
