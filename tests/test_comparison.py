"""Ensure saved runs are compatible before drawing a conclusion about the prompt."""

import io
import json
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from tempfile import TemporaryDirectory

from forge.evaluation.compare import compare
from forge.simulation.calendar import drive
from tests.test_graph import session


class Comparison(unittest.TestCase):
    def test_matched_inputs_and_detection_of_changed_judgment(self):
        with TemporaryDirectory() as tmp, redirect_stdout(io.StringIO()):
            before, after = Path(tmp) / "baseline", Path(tmp) / "candidate"
            for folder in before, after:
                with session(folder) as env:
                    env.select_profile(folder.name)
                    self.assertTrue(drive(env, "eval", False))
                with session(folder) as env:
                    self.assertEqual(env.profile, folder.name)
                    if folder == after:
                        with self.assertRaisesRegex(ValueError, "fresh run"):
                            env.select_profile("baseline")
            report = compare(before, after)
            self.assertEqual(report["decision"], "REVIEW")
            self.assertEqual(report["raw_core_change"], 0)
            self.assertEqual(report["regressions"], {})
            self.assertEqual(report["scores"]["candidate"]["core"]["trials"], 42)
            file = after / "judgments.json"
            data = json.loads(file.read_text())
            data[0]["choice"] = "review"
            file.write_text(json.dumps(data))
            with self.assertRaisesRegex(ValueError, "judgment"):
                compare(before, after)
