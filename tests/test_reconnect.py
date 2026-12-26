"""Offline tests for interrupted Relay sessions."""

import asyncio
import io
import tempfile
from contextlib import asynccontextmanager, redirect_stdout
from pathlib import Path
from types import SimpleNamespace
from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock, Mock, patch

from forge import relay
from forge.endpoint import Endpoint
from tests.test_contract import START, STOP


class Reconnect(IsolatedAsyncioTestCase):
    def setUp(self):
        folder = self.enterContext(tempfile.TemporaryDirectory())
        self.path = Path(folder)
        self.ep = Endpoint(self.path / "test.sqlite")
        self.addCleanup(self.ep.close)
        self.ep.start_session(**START)
        self.ep.world = START["run_id"], START["world"]
        self.ep.wake = asyncio.Event()
        self.ep.queue = ["waiting"]
        self.log = self.enterContext(redirect_stdout(io.StringIO()))
        self.enterContext(patch.object(relay, "ROOT", self.path))
        self.enterContext(patch.object(relay, "Endpoint", return_value=self.ep))

    async def simulate(self, first_item=None):
        polls = []
        attempts = 0
        delays = []

        @asynccontextmanager
        async def connection(*args):
            nonlocal attempts
            attempts += 1
            if attempts <= 5:
                raise ConnectionError("private message")
            tools = [SimpleNamespace(name=name) for name in relay.RPC]
            yield SimpleNamespace(list_tools=AsyncMock(return_value=SimpleNamespace(tools=tools)))

        async def transport(session, name, **args):
            if name != "endpoint_inbox_next":
                return {"acked": True, "status": "accepted"}
            polls.append(args["wait_s"])
            if len(polls) == 1:
                self.assertFalse(self.ep.wake.is_set())
                return {"item": first_item}
            if len(polls) == 2 and first_item:
                return {}
            raise asyncio.CancelledError

        async def sleep(seconds):
            delays.append(seconds)

        with (
            patch.object(relay, "connect", connection),
            patch.object(relay, "rpc", transport),
            patch.object(relay.asyncio, "sleep", sleep),
            self.assertRaises(asyncio.CancelledError),
        ):
            async with asyncio.timeout(1):
                await relay.listen("private key", False)
        self.assertEqual(delays, [0.5, 1, 2, 4, 4])
        self.assertIn("Relay reconnected", self.log.getvalue())
        self.assertNotIn("private", self.log.getvalue())
        return polls

    async def test_reconnect_wakes_pending_work_after_empty_poll(self):
        polls = await self.simulate()
        self.assertEqual(polls, [1, relay.POLL_SECONDS])
        self.assertTrue(self.ep.wake.is_set())

    async def test_stop_waiting_at_reconnect_prevents_wake(self):
        stop = {
            "message_id": "stop",
            "run_id": START["run_id"],
            "payload": {"tool": "stop", "arguments": STOP},
        }
        polls = await self.simulate(stop)
        self.assertEqual(polls, [1, 1, relay.POLL_SECONDS])
        self.assertFalse(self.ep.wake.is_set())

    async def test_another_world_and_empty_queues_do_not_wake(self):
        self.ep.world = "different", START["world"]
        relay._wake_waiting_worker(self.ep)
        self.assertFalse(self.ep.wake.is_set())
        self.ep.world = START["run_id"], START["world"]
        self.ep.queue.clear()
        relay._wake_waiting_worker(self.ep)
        self.assertFalse(self.ep.wake.is_set())

    async def test_pending_replies_rotate_and_reuse_original_result(self):
        rpc = AsyncMock(
            side_effect=[TimeoutError(), {"status": "accepted"}, {"status": "accepted"}]
        )
        self.ep.dispatch = Mock(side_effect=AssertionError("repeated dispatch"))
        for mid, ttl in [("soon", 30), ("later", 90)]:
            relay._cache(self.ep, mid, {"output": {"id": mid}}, START["run_id"], ttl)
        with patch.object(relay, "rpc", rpc):
            self.assertTrue(await relay._retry_pending(None, self.ep))
            self.assertTrue(await relay._retry_pending(None, self.ep))
            self.assertFalse(await relay._retry_pending(None, self.ep))
        calls = [item.kwargs for item in rpc.await_args_list]
        self.assertEqual([item["message_id"] for item in calls], ["soon", "later", "soon"])
        self.assertEqual(calls[0], calls[2])
        self.ep.dispatch.assert_not_called()

    async def test_only_cleanup_gets_short_timeout(self):
        observed = []

        @asynccontextmanager
        async def stream(url, *, http_client):
            observed.append(http_client.timeout.read)
            try:
                yield None, None, None
            finally:
                observed.append(http_client.timeout.read)

        @asynccontextmanager
        async def session(*args):
            yield SimpleNamespace(initialize=AsyncMock())

        with (
            patch("mcp.client.streamable_http.streamable_http_client", stream),
            patch("mcp.ClientSession", session),
            self.assertRaises(ConnectionError),
        ):
            async with relay.connect(relay.RELAY, "fixture"):
                raise ConnectionError
        self.assertEqual(observed, [30, relay.CLOSE_SECONDS])
