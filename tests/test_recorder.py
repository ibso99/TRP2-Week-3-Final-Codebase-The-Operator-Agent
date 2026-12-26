"""The recorder logs shapes without credentials and only ever reads."""

import asyncio
import io
import json
from contextlib import asynccontextmanager, redirect_stdout
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

from forge import recorder


class FakeSession:
    def __init__(self):
        self.called = []

    async def list_tools(self):
        names = [*recorder.LIST_TOOLS, "policy_read", "crm_get_lead", "world_channel_send"]
        return SimpleNamespace(tools=[SimpleNamespace(name=n) for n in names])

    async def call_tool(self, name, args):
        self.called.append(name)
        value = {
            "crm_list_leads": {"leads": [{"lead_id": "lead-1"}]},
            "policy_list": {"pages": [{"page_id": "pricing"}]},
        }.get(name, {"echo": "secret-operator-token", "api_key": "abc"})
        return SimpleNamespace(structuredContent=value, content=[], isError=False)


class RecorderTests(TestCase):
    def test_records_reads_and_redacts(self):
        session = FakeSession()

        @asynccontextmanager
        async def connect(url, token):
            yield session

        world = {
            "mcp_url": "https://simhours.10academy.org/api/mcp",
            "operator_token": "secret-operator-token",
            "expires_at": "2999-01-01T00:00:00Z",
        }
        with (
            TemporaryDirectory() as tmp,
            patch.object(recorder, "ROOT", Path(tmp)),
            patch.object(recorder.relay, "connect", connect),
            redirect_stdout(io.StringIO()),
        ):
            ep = recorder.Recorder()
            ep.dispatch(
                "start_session",
                dict(
                    run_id="r1",
                    client_name="c",
                    brief={},
                    goal={},
                    world=world,
                    virtual_now=0,
                ),
            )
            self.assertIsNotNone(ep.inventory_request)
            ep.dispatch(
                "deliver",
                dict(event_id="e1", kind="mail.received", virtual_now=1, payload={"text": "hi"}),
                "r1",
            )
            asyncio.run(recorder.snapshot(ep, ep.inventory_request))
            text = ep.log.read_text()
            ep.close()
        self.assertNotIn("secret-operator-token", text)
        self.assertNotIn('"abc"', text)
        self.assertNotIn("world_channel_send", session.called)
        self.assertIn("crm_get_lead", session.called)
        self.assertIn("policy_read", session.called)
        rows = [json.loads(line) for line in text.splitlines()]
        self.assertEqual(rows[1]["data"]["args"]["payload"], {"text": "hi"})
