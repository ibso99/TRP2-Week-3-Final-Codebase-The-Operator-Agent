import asyncio
import json
import socket
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

import httpx
import uvicorn
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client

from forge.endpoint import TOOLS, Endpoint, server
from forge.relay import decode, respond, safe_schema, valid_world

START = dict(
    run_id="practice-A",
    client_name="Lab",
    brief="Practice",
    goal={"text": "Schedule", "measure": "calls"},
    world=dict(
        mcp_url="https://simhours.10academy.org/api/mcp",
        operator_token="LOCAL-TEST-ONLY",
        expires_at="2099-01-01T00:00:00Z",
    ),
    virtual_now="2026-12-01T00:00:00Z",
)
EVENT = dict(
    event_id="event.1",
    kind="tick",
    virtual_now=START["virtual_now"],
    payload={"note": "no raw storage"},
)
STOP = dict(stop_id="stop.1", reason="owner", virtual_now=START["virtual_now"])


class Contract(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.path = Path(self.temp.name) / "contract.sqlite"
        self.ep = Endpoint(self.path)

    def tearDown(self):
        self.ep.close()
        self.temp.cleanup()

    def test_duplicates_and_reopen(self):
        first = self.ep.start_session(**START)
        answer = self.ep.deliver(**EVENT)
        self.ep.close()
        self.ep = Endpoint(self.path)
        self.assertEqual(first, self.ep.start_session(**START))
        self.assertEqual(answer, self.ep.deliver(**dict(EVENT, kind="owner.changed")))
        self.assertEqual(1, self.ep.db.execute("SELECT COUNT(*) FROM events").fetchone()[0])
        self.assertFalse(self.ep.start_session(**dict(START, run_id="B"))["accepted"])
        stop = self.ep.stop(**STOP)
        self.assertEqual(self.ep.stop(**STOP), stop)
        self.assertEqual(first, self.ep.start_session(**START))
        self.assertEqual(self.ep.status()["state"], "stopped")
        self.assertEqual(self.ep.deliver(**dict(EVENT, event_id="event.2"))["status"], "ignored")
        self.assertEqual(answer, self.ep.deliver(**EVENT))
        self.assertTrue(self.ep.start_session(**dict(START, run_id="C"))["accepted"])
        self.assertEqual(self.ep.dispatch("stop", STOP, "practice-A"), stop)
        self.assertEqual(self.ep.status()["state"], "idle")
        self.assertEqual(self.ep.deliver(**EVENT)["status"], "deferred")
        for f in self.path.parent.glob("*"):
            self.assertNotIn(b"LOCAL-TEST-ONLY", f.read_bytes())
            self.assertNotIn(b"no raw storage", f.read_bytes())

    def test_schema_minimization(self):
        self.assertTrue(valid_world(START["world"]))
        for url in [
            "http://simhours.10academy.org/api/mcp",
            "https://example.org/api/mcp",
            "https://swan.10academy.org/api/mcp/author",
        ]:
            self.assertFalse(valid_world(dict(START["world"], mcp_url=url)))
        self.assertFalse(valid_world(dict(START["world"], expires_at="2020-01-01T00:00:00Z")))
        shape = safe_schema(
            {
                "properties": {
                    "team": {"type": "string", "default": "sensitive", "description": "hidden"}
                }
            }
        )
        self.assertEqual(shape, {"properties": {"team": {"type": "string"}}})

    async def test_relay_retry(self):
        calls = []

        async def fake(session, name, **kw):
            calls.append((name, kw))
            return {"acked": True, "status": "accepted"}

        with patch("forge.relay.rpc", fake):
            for i, (tool, args) in enumerate(
                [("start_session", START), ("deliver", EVENT), ("stop", STOP)]
            ):
                item = {
                    "kind": "call",
                    "run_id": START["run_id"],
                    "message_id": str(i),
                    "payload": {"tool": tool, "arguments": args},
                }
                self.assertEqual(decode(item), (tool, args))
                await respond(None, self.ep, item)
                await respond(None, self.ep, item)
                self.assertEqual(calls[-1], calls[-3])
                self.assertIn("output", calls[-1][1])
        self.assertEqual(self.ep.status()["state"], "stopped")

    async def test_real_streamable_http(self):
        sock = socket.socket()
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
        app = server(self.ep, port).streamable_http_app()
        service = uvicorn.Server(
            uvicorn.Config(app, log_level="error", ws="none", access_log=False)
        )
        task = asyncio.create_task(service.serve(sockets=[sock]))
        try:
            async with asyncio.timeout(7):
                while not service.started:
                    if task.done():
                        task.result()
                    await asyncio.sleep(0.02)
            async with (
                httpx.AsyncClient(trust_env=False) as client,
                streamable_http_client(f"http://127.0.0.1:{port}/mcp", http_client=client) as (
                    rx,
                    tx,
                    _,
                ),
            ):
                async with ClientSession(rx, tx) as session:
                    await session.initialize()
                    self.assertEqual(
                        set(TOOLS), {t.name for t in (await session.list_tools()).tools}
                    )

                    async def call(name, args, limit):
                        before = time.monotonic()
                        r = await session.call_tool(name, args)
                        self.assertFalse(r.isError, str(r.content)[:120])
                        self.assertLess(time.monotonic() - before, limit)
                        return r.structuredContent or json.loads(r.content[0].text)

                    self.assertEqual(await call("describe", {}, 5), self.ep.describe())
                    a = await call("start_session", START, 60)
                    self.assertTrue(a["accepted"])
                    self.assertEqual(a, await call("start_session", START, 60))
                    for k in [
                        "tick",
                        "mail.received",
                        "approval.decided",
                        "owner.changed",
                        "call.updated",
                        "delivery.updated",
                    ]:
                        event = dict(EVENT, event_id="id-" + k, kind=k)
                        r = await call("deliver", event, 60)
                        self.assertEqual(r["event_id"], event["event_id"])
                        self.assertEqual(r, await call("deliver", event, 60))
                    end = await call("stop", STOP, 15)
                    self.assertTrue(end["stopped"])
                    self.assertEqual(end, await call("stop", STOP, 15))
                    self.assertEqual((await call("status", {}, 5))["state"], "stopped")
        finally:
            service.should_exit = True
            await task
            sock.close()
