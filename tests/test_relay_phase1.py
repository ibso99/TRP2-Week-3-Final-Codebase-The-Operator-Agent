"""Exercise acknowledgements, reply recovery and shutdown without external connections."""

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
from tests.test_contract import EVENT, START, STOP


def envelope(name, args, mid="m"):
    return {
        "message_id": mid,
        "run_id": START["run_id"],
        "payload": {"tool": name, "arguments": args},
    }


class RelayTransport(IsolatedAsyncioTestCase):
    def setUp(self):
        tmp = self.enterContext(tempfile.TemporaryDirectory())
        self.path = Path(tmp) / "test.sqlite"
        self.ep = Endpoint(self.path)
        self.addCleanup(lambda: self.ep.close())
        self.log = self.enterContext(redirect_stdout(io.StringIO()))
        self.replies = []
        self.stall = None
        self.acked = True
        self.enterContext(patch.object(relay, "rpc", self.fake))
        self.enterContext(patch.object(relay, "ACK_SECONDS", 0.03))
        self.enterContext(patch.object(relay, "REPLY_SECONDS", 0.03))
        self.enterContext(patch.object(relay, "WORK_SECONDS", 0.03))

    async def fake(self, session, name, **kwargs):
        if name == "endpoint_reply":
            self.replies.append(kwargs)
        if name == self.stall:
            await asyncio.Event().wait()
        return {"acked": self.acked, "status": "accepted"}

    async def test_ack_timeout_and_negative_ack_do_not_dispatch(self):
        self.stall = "endpoint_inbox_ack"
        msg = envelope("start_session", START)
        with self.assertRaises(TimeoutError):
            await relay.respond(None, self.ep, msg)
        self.stall = None
        self.acked = False
        await relay.respond(None, self.ep, msg)
        self.assertEqual(self.ep.current(), ("", "idle"))
        self.assertFalse(self.replies)
        self.assertIn("ack TimeoutError", self.log.getvalue())

    async def test_lost_reply_replayed_after_reopen_without_dispatch(self):
        self.ep.start_session(**START)
        self.stall = "endpoint_reply"
        with self.assertRaises(TimeoutError):
            await relay.respond(None, self.ep, envelope("deliver", EVENT))
        self.ep.close()
        self.ep = Endpoint(self.path)
        self.ep.dispatch = Mock(side_effect=AssertionError("must not dispatch on reconnect"))
        self.stall = None
        await relay._retry_pending(None, self.ep)
        await relay._retry_pending(None, self.ep)
        self.assertEqual(len(self.replies), 2)
        self.assertEqual(self.replies[0], self.replies[1])
        self.assertEqual(self.ep.db.execute("SELECT COUNT(*) FROM events").fetchone()[0], 1)
        self.assertNotIn("no raw storage", self.log.getvalue())

    async def test_expired_or_other_run_reply_is_not_resent(self):
        self.ep.start_session(**START)
        relay._cache(self.ep, "old", {"output": {}}, START["run_id"], -1)
        relay._cache(self.ep, "other", {"output": {}}, "unrelated", 60)
        await relay._retry_pending(None, self.ep)
        self.assertFalse(self.replies)

    async def test_stuck_worker_does_not_block_stop_status_or_health(self):
        self.ep.start_session(**START)
        self.ep.deliver = Mock(return_value={"event_id": EVENT["event_id"], "status": "accepted"})
        self.ep.act_before_reply = AsyncMock(side_effect=asyncio.Event().wait)
        async with asyncio.timeout(1):
            for name, args in [
                ("deliver", EVENT),
                ("status", {}),
                ("describe", {}),
                ("stop", STOP),
            ]:
                await relay.respond(None, self.ep, envelope(name, args, mid=name))
        self.ep.act_before_reply.assert_awaited_once()
        self.assertEqual(len(self.replies), 4)
        self.assertTrue(self.replies[-1]["output"]["stopped"])
        self.assertIn("worker TimeoutError", self.log.getvalue())

    async def test_cached_session_refresh_only_while_active(self):
        msg = envelope("start_session", START)
        self.ep.restore_session = Mock()
        self.ep.act_before_reply = AsyncMock()
        await relay.respond(None, self.ep, msg)
        self.ep.dispatch = Mock(side_effect=AssertionError("duplicate dispatch"))
        await relay.respond(None, self.ep, msg)
        self.ep.restore_session.assert_called_once_with(START, START["run_id"])
        self.ep.stop(**STOP)
        await relay.respond(None, self.ep, msg)
        self.assertEqual(self.ep.restore_session.call_count, 1)
        self.assertNotIn(START["world"]["operator_token"], self.log.getvalue())

    async def test_cached_delivery_only_wakes_worker_for_the_matching_run(self):
        self.ep.start_session(**START)
        self.ep.world = (START["run_id"], START["world"])
        self.ep.act_before_reply = AsyncMock()
        self.ep.deliver = Mock(return_value={"event_id": EVENT["event_id"], "status": "accepted"})
        msg = envelope("deliver", EVENT)
        await relay.respond(None, self.ep, msg)
        request = await relay.respond(None, self.ep, msg)
        self.assertEqual(request, self.ep.world)
        await relay.respond(None, self.ep, dict(msg, run_id="other"))
        self.ep.deliver.assert_called_once()
        self.assertEqual(self.ep.act_before_reply.await_count, 2)

    async def test_malformed_call_logs_no_arguments_and_returns_same_error(self):
        self.ep.dispatch = Mock(side_effect=ValueError("private example"))
        msg = envelope("deliver", EVENT)
        await relay.respond(None, self.ep, msg)
        await relay.respond(None, self.ep, msg)
        self.ep.dispatch.assert_called_once()
        self.assertEqual(self.replies[0], self.replies[1])
        self.assertEqual(self.replies[0]["error"]["code"], "invalid_operator_call")
        self.assertNotIn("private example", self.log.getvalue())

    async def test_reconnect_replies_before_poll_and_shutdown_precedes_close(self):
        self.ep.start_session(**START)
        self.ep.shutdown = AsyncMock()
        self.ep.close = Mock(wraps=self.ep.close)
        steps = []

        @asynccontextmanager
        async def connection(*args):
            tools = [SimpleNamespace(name=n) for n in relay.RPC]
            yield SimpleNamespace(list_tools=AsyncMock(return_value=SimpleNamespace(tools=tools)))

        async def transport(session, name, **args):
            steps.append(name)
            if name == "endpoint_inbox_next":
                if steps.count(name) > 1:
                    raise asyncio.CancelledError
                return {"item": envelope("deliver", EVENT)}
            if name == "endpoint_reply" and steps.count(name) == 1:
                raise ConnectionError
            return await self.fake(session, name, **args)

        with (
            patch.object(relay, "Endpoint", return_value=self.ep),
            patch.object(relay, "ROOT", self.path.parent),
            patch.object(relay, "connect", connection),
            patch.object(relay, "rpc", transport),
            patch.object(relay, "RECONNECT_SECONDS", 0),
            self.assertRaises(asyncio.CancelledError),
        ):
            async with asyncio.timeout(2):
                await relay.listen("fixture", False)
        self.assertEqual(
            steps,
            [
                "endpoint_inbox_next",
                "endpoint_inbox_ack",
                "endpoint_reply",
                "endpoint_reply",
                "endpoint_inbox_next",
            ],
        )
        self.ep.shutdown.assert_awaited_once()
        self.ep.close.assert_called_once()
