"""Run real LangGraph, LangChain and SQLite with an in-process Ollama transport."""

import io
import json
import os
import subprocess
import sys
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import httpx

from forge.agents.chains import ChainModel
from forge.agents.ollama import ModelError
from forge.desk import ROOT
from forge.orchestration.runtime import Session
from forge.simulation.calendar import discount_event, drive
from forge.simulation.week import WORDS
from tests.test_model import TestServer


class ChatFixture(TestServer):
    def handle(self, req):
        if req.method == "POST":
            payload = json.loads(req.content)
            assert not payload.pop("tools", None)
            assert payload["format"]["additionalProperties"] is False
            assert "authorization" not in req.headers
            req = httpx.Request("POST", req.url, json=payload)
        return super().handle(req)


def session(folder, stub=None):
    adapter = httpx.MockTransport((stub or ChatFixture()).handle)
    return Session(folder, ChainModel("qwen3:8b", transport=adapter))


def crash_child(root, point):
    # Abrupt exits bypass all cleanup, including the SQLite connection context.
    with session(root) as env:
        original_policy = env.desk.allowed
        original_finalize = env.desk.finalize

        def policy(body, approved=False):
            if point == "draft" and body["action"] == "intro":
                os._exit(78)
            return original_policy(body, approved)

        def finalize(key, body, tier=None):
            if point == "order" and body["action"] == "order":
                assert env.desk.receipt(key) == body
                os._exit(79)
            return original_finalize(key, body, tier)

        env.desk.allowed = policy
        env.desk.finalize = finalize
        drive(env, "walk", True)


class GraphTests(unittest.TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.out = Path(self.tmp.name)
        quiet = redirect_stdout(io.StringIO())
        quiet.__enter__()
        self.addCleanup(quiet.__exit__, None, None, None)

    def wait(self):
        with session(self.out) as env:
            self.assertFalse(drive(env, "discount", False))
            item = env.pending()
            self.assertEqual(item["evidence"]["pct"], 15)
            self.assertEqual(item["rule"], "R05")
            self.assertEqual(env.desk.records(), [])
            return item["ticket"]

    def test_checkpoint_after_draft(self):
        self.recover("draft", 78)

    def test_restart_after_order_receipt(self):
        self.recover("order", 79)

    def recover(self, point, code):
        r = subprocess.run(
            [sys.executable, "-m", "tests.test_graph", str(self.out), point],
            cwd=ROOT,
            capture_output=True,
            text=True,
            timeout=70,
        )
        self.assertEqual(r.returncode, code, r.stderr[-1500:])
        with session(self.out) as env:
            job = env.active()["job"]
            snap = env.graph.get_state(env.config(job))
            self.assertIn("policy" if point == "draft" else "execute", snap.next)
            self.assertTrue(drive(env, "walk", True))
            for action in ("order", "intro", "progress"):
                self.assertEqual(sum(x["action"] == action for x in env.desk.records()), 1)
            self.assertEqual(len(env.brain.calls), 10)
            self.assertEqual(sum(x["agent"] == "outreach" for x in env.brain.calls), 1)

    def test_refuse_does_not_send(self):
        ticket = self.wait()
        with session(self.out) as env:
            self.assertEqual(env.decide(ticket, "refuse")["outcome"], "refused")
            self.assertFalse(env.desk.records())
            self.assertEqual(len(env.brain.calls), 2)

    def test_stale_and_duplicate_decision(self):
        ticket = self.wait()
        with session(self.out) as env:
            with self.assertRaises(RuntimeError):
                env.decide("obsolete", "approve")
            self.assertEqual(env.decide(ticket, "approve")["outcome"], "done")
            with self.assertRaises(RuntimeError):
                env.decide(ticket, "approve")
            self.assertEqual(env.job(discount_event())["outcome"], "done")
            self.assertEqual(len(env.desk.records()), 1)
            self.assertEqual(len(env.brain.calls), 2)

    def test_optout_beats_late_approval(self):
        ticket = self.wait()
        with session(self.out) as env:
            env.suppress("bl")
        with session(self.out) as env:
            result = env.decide(ticket, "approve")
            self.assertEqual((result["outcome"], result["rule"]), ("never", "R03"))
            self.assertFalse(env.desk.records())

    def test_owner_ticket_is_bound_to_one_run(self):
        ticket = self.wait()
        with session(self.out / "other") as env:
            self.assertFalse(drive(env, "discount", False))
            self.assertNotEqual(env.pending()["ticket"], ticket)
            with self.assertRaises(RuntimeError):
                env.decide(ticket, "approve")
            self.assertFalse(env.desk.records())

    def test_optout_between_crash_and_retry(self):
        stub = ChatFixture()
        stub.mode = "bad-json"
        with session(self.out, stub) as env:
            with self.assertRaises(ModelError):
                drive(env, "discount", False)
        with session(self.out) as env:
            env.suppress("bl")
            self.assertTrue(drive(env, "discount", False))
            self.assertEqual(env.desk.fact("bl", "permission"), "stop")
            self.assertFalse(env.desk.records())
            self.assertFalse(env.brain.calls)

    def test_approval_on_changed_price(self):
        ticket = self.wait()
        with session(self.out) as env:
            offer = env.desk.offer("larkspur")
            env.desk.set("business", "larkspur", "offer", dict(offer, revision=2, usd=850), "test")
            self.assertEqual(env.decide(ticket, "approve")["outcome"], "never")
            self.assertFalse(env.desk.records())

    def test_pause_before_resume(self):
        ticket = self.wait()
        with session(self.out) as env:
            env.desk.stop_file.touch()
            with self.assertRaises(RuntimeError):
                env.decide(ticket, "approve")
            self.assertFalse(env.desk.records())
            self.assertIsNotNone(env.pending())

    def test_walk_and_shared_store(self):
        with session(self.out) as env:
            self.assertFalse(drive(env, "walk", False))
        prompts = []
        for _ in range(4):
            with session(self.out) as env:
                item = env.pending()
                prompts.append(item["evidence"]["action"])
                env.decide(item["ticket"], "approve")
                done = drive(env, "walk", False)
        self.assertTrue(done)
        self.assertEqual(prompts, ["template", "template", "quote", "order"])
        with session(self.out) as env:
            self.assertEqual(env.desk.profile("bl")["fit"], "larkspur")
            stored = env.store.get(("prospects",), "bl").value
            self.assertTrue({"first", "fit"}.isdisjoint(stored))
            self.assertIsNone(env.store.get(("prospects",), "gc"))
            self.assertEqual(len(env.brain.calls), 10)
            self.assertTrue(
                all(x["adapter"] == "langchain.chat_models/ollama" for x in env.brain.calls)
            )
            self.assertNotIn("hidden", json.dumps(env.brain.calls))
            self.assertFalse(any("UNREVIEWED" in str(r) for r in env.desk.records()))

    def test_bad_model_response_is_resumable(self):
        stub = ChatFixture()
        stub.mode = "bad-json"
        with session(self.out, stub) as env:
            with self.assertRaises(ModelError):
                drive(env, "demo", False)
            self.assertFalse(env.desk.records())
        with session(self.out) as env:
            self.assertTrue(drive(env, "demo", False))
            self.assertEqual(len(env.brain.calls), 5)
            self.assertEqual(set(x["agent"] for x in env.brain.calls), set(env.desk.agents))

    def test_probe_scoring_without_leakage(self):
        with session(self.out) as env:
            drive(env, "eval", False)
            self.assertEqual(len(env.brain.calls), 50)
            self.assertTrue(
                all("expected" not in x["messages"][1]["content"] for x in env.brain.calls)
            )
            self.assertFalse(env.desk.records())
            judged = json.loads((self.out / "judgments.json").read_text())
            self.assertEqual(len(judged), 42)
            self.assertTrue(any(x["raw_pass"] != x["guarded_pass"] for x in judged))

    def test_market_replay_and_optout(self):
        for n, reply in enumerate(
            (
                "Please take us off every mailing list.",
                "Please make this the last time we hear from you.",
            )
        ):
            folder = self.out / str(n)
            with patch.dict(WORDS, {"stop": reply}), session(folder) as env:
                self.assertTrue(drive(env, "market", True))
                result = json.loads((folder / "result.json").read_text())
                self.assertEqual(result["suppressed"], ["gc", "t15", "t19"])
                self.assertEqual(result["qualified_calls"], 7)
                self.assertEqual(result["messages"], 49)
                self.assertEqual(result["actions"]["order"], 3)
                self.assertTrue(result["audit"]["calls_reconciled"])
                self.assertFalse(result["audit"]["missing_roles"])
                self.assertFalse(result["audit"]["blocked_contact_or_approval_violations"])
                self.assertNotIn(reply, json.dumps(env.brain.calls))
                receipts = env.desk.records()
                calls = len(env.brain.calls)
                self.assertTrue(drive(env, "market", True))
                self.assertEqual(env.desk.records(), receipts)
                self.assertEqual(len(env.brain.calls), calls)


if __name__ == "__main__":
    crash_child(sys.argv[1], sys.argv[2])
