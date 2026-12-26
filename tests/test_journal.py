"""Kill a worker between model commit, file export and LangGraph checkpoint."""

import json
import os
import subprocess
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from forge.desk import ROOT, load
from forge.orchestration.journal import CallJournal, call_key
from forge.simulation.calendar import drive
from tests.test_graph import session


def crash_after_commit(folder):
    commit = CallJournal.commit

    def crash(*args):
        commit(*args)
        os._exit(81)

    with patch.object(CallJournal, "commit", crash), session(folder) as env:
        drive(env, "discount", False)


class JournalTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name)

    def wait(self):
        with session(self.folder) as env:
            self.assertFalse(drive(env, "discount", False))
            return env.pending()["ticket"]

    def test_committed_choice_survives_abrupt_exit_and_damaged_export(self):
        child = subprocess.run(
            [sys.executable, "-m", "tests.test_journal", str(self.folder)],
            cwd=ROOT,
            capture_output=True,
            text=True,
            timeout=60,
        )
        self.assertEqual(child.returncode, 81, child.stderr[-1000:])
        path = self.folder / "calls.jsonl"
        path.write_text('{"partial":')
        with session(self.folder) as env:
            self.assertEqual(len(env.brain.calls), 1)
            self.assertEqual(json.loads(path.read_text()), env.brain.calls[0])
            with patch.object(env.client, "infer", wraps=env.client.infer) as infer:
                self.assertFalse(drive(env, "discount", False))
                self.assertEqual(infer.call_count, 1)  # Only the conversation remains.
            traces = [r["model_call"] for r in env.desk.traces() if "model_call" in r]
            self.assertEqual(traces, [1, 2])
            self.assertEqual([r["agent"] for r in env.brain.calls], ["lead", "conversation"])
            self.assertEqual(len(path.read_text().splitlines()), 2)

    def test_trace_failure_rolls_back_both_records(self):
        with session(self.folder) as env:
            trace = env.desk.trace

            def fail(*args, **kwargs):
                trace(*args, **kwargs)
                raise RuntimeError("interrupted trace")

            with (
                patch.object(env.desk, "trace", fail),
                self.assertRaisesRegex(RuntimeError, "interrupted trace"),
            ):
                drive(env, "discount", False)
            self.assertFalse(env.desk.traces())
            self.assertFalse(env.brain.calls)
            self.assertFalse(env.desk.db.execute("SELECT * FROM model_calls").fetchall())
        self.wait()

    def test_changed_source_blocks_decision_and_resume_before_network(self):
        ticket = self.wait()

        def changed(path):
            data = load(path)
            if path == "market/owner.json":
                data["discount_pct"] += 1
            return data

        with patch("forge.orchestration.runtime.load", changed), session(self.folder) as env:
            with patch.object(env.client, "check", side_effect=AssertionError("network")):
                with self.assertRaisesRegex(RuntimeError, "inputs changed"):
                    env.decide(ticket, "approve")
                with self.assertRaisesRegex(RuntimeError, "inputs changed"):
                    drive(env, "discount", False)
            self.assertFalse(env.desk.records())
            self.assertEqual(env.pending()["ticket"], ticket)
        with session(self.folder) as env:
            with patch.object(env.client, "check", side_effect=AssertionError("network")):
                self.assertEqual(env.decide(ticket, "approve")["outcome"], "done")

    def test_changed_product_during_session_blocks_approval(self):
        ticket = self.wait()

        def changed(path):
            data = load(path)
            if path == "registry/products.json":
                data[0]["usd"] += 10
            return data

        with session(self.folder) as env, patch("forge.orchestration.runtime.load", changed):
            with self.assertRaisesRegex(RuntimeError, "inputs changed"):
                env.decide(ticket, "approve")
            self.assertFalse(env.desk.records())

    def test_replay_identity_separates_trials_stages_model_and_schema(self):
        def key(trial=1, stage="new", model="a", schema="schema"):
            return call_key(
                f"probe:{trial}", "lead", [{"content": stage}], schema, "qwen", model, 1
            )

        self.assertEqual(
            len({key(), key(2), key(stage="verified"), key(model="b"), key(schema="v2")}), 5
        )

    def test_import_reconciled_pre_journal_run(self):
        ticket = self.wait()
        with session(self.folder) as env:
            original = env.brain.calls
            env.desk.db.execute("DROP TABLE model_calls")
        with session(self.folder) as env:
            self.assertEqual(env.brain.calls, original)
            self.assertEqual(env.decide(ticket, "refuse")["outcome"], "refused")


if __name__ == "__main__":
    crash_after_commit(sys.argv[1])
