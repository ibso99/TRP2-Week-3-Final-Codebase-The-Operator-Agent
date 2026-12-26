"""Practice-only recorder: the relay, plus a redacted log of events and read-only world results.

It answers Sim Hours exactly as forge.relay does and never calls a tool that writes.
"""

import asyncio
import json
import logging
import os
import re
import time
from getpass import getpass

from forge import relay
from forge.endpoint import ROOT, Endpoint

# Explicit allowlist. Anything not named here is never called.
LIST_TOOLS = (
    "view",
    "policy_list",
    "crm_list_leads",
    "calendar_list_bookings",
    "world_channel_list",
    "world_channel_inbox",
    "world_channel_metrics",
)
SECRET_NAME = re.compile(r"token|secret|password|authorization|api_?key|relay_?key", re.I)
SECRET_TEXT = re.compile(r"swrelay\.\S+|Bearer\s+\S+|whsec_\S+")


def redact(value, secrets=()):
    """Mask credential-named fields and any copy of a known credential."""
    if isinstance(value, dict):
        return {
            k: "<redacted>" if SECRET_NAME.search(str(k)) else redact(v, secrets)
            for k, v in value.items()
        }
    if isinstance(value, list):
        return [redact(v, secrets) for v in value]
    if isinstance(value, str):
        for secret in secrets:
            value = value.replace(secret, "<redacted>")
        return SECRET_TEXT.sub("<redacted>", value)
    return value


class Recorder(Endpoint):
    def __init__(self, _state=None, *, persistent=False):
        folder = ROOT / ".runtime" / time.strftime("record-%Y%m%d-%H%M%S")
        folder.mkdir(parents=True, exist_ok=True)
        # A recorder remains disposable. An operator must recover its accepted events.
        state = (
            folder.parent / "operator-inbox.sqlite" if persistent else folder / "endpoint.sqlite"
        )
        super().__init__(state)
        self.log = folder / "recording.jsonl"
        self.world = None
        self.secrets = set()
        print("Recording to", self.log, flush=True)

    def write(self, kind, data):
        row = {"kind": kind, "data": redact(data, self.secrets)}
        with self.log.open("a", encoding="utf-8") as stream:
            stream.write(json.dumps(row, default=str) + "\n")

    def dispatch(self, method, args, run_id=None):
        world = args.get("world") if isinstance(args, dict) else None
        if method == "start_session" and isinstance(world, dict):
            self.world = (args.get("run_id"), world)
            self.secrets |= {
                v
                for k, v in world.items()
                if SECRET_NAME.search(k) and isinstance(v, str) and len(v) > 5
            }
        result = super().dispatch(method, args, run_id)
        self.write("call", {"method": method, "args": args, "result": result})
        if method in ("start_session", "deliver") and self.world:
            # The relay reads this after replying, so snapshots never delay an answer.
            self.inventory_request = self.world
        return result


def unpack(response):
    if response.structuredContent is not None:
        value = response.structuredContent
    else:
        value = [getattr(part, "text", None) for part in response.content]
        if len(value) == 1:
            try:
                value = json.loads(value[0])
            except (TypeError, ValueError):
                pass
    return {"error": bool(response.isError), "value": value}


def find_ids(value, names):
    """Collect identifiers without assuming the shape of a list response."""
    found = []
    if isinstance(value, dict):
        for key, item in value.items():
            if key in names and isinstance(item, str):
                found.append(item)
            else:
                found += find_ids(item, names)
    elif isinstance(value, list):
        for item in value:
            found += find_ids(item, names)
    return list(dict.fromkeys(found))


async def read(ep, session, name, args):
    try:
        async with asyncio.timeout(15):
            out = unpack(await session.call_tool(name, args))
    except Exception as exc:
        out = {"error": True, "value": type(exc).__name__}
    ep.write("tool", {"name": name, "args": args, **out})
    return out["value"]


async def snapshot(ep, request):
    run, world = request
    if not relay.valid_world(world) or ep.current() != (run, "active"):
        print("No eligible practice world. Nothing read.", flush=True)
        return
    try:
        async with relay.connect(world["mcp_url"], world["operator_token"]) as session:
            names = {t.name for t in (await session.list_tools()).tools}
            results = {}
            for name in LIST_TOOLS:
                if name in names:
                    results[name] = await read(ep, session, name, {})
            for list_name, tool, field, keys in (
                ("policy_list", "policy_read", "page_id", ("page_id", "id")),
                ("crm_list_leads", "crm_get_lead", "lead_id", ("lead_id", "id")),
            ):
                if tool in names:
                    for item in find_ids(results.get(list_name), keys)[:30]:
                        await read(ep, session, tool, {field: item})
        print("Snapshot recorded.", flush=True)
    except Exception as exc:
        print("Snapshot unavailable:", type(exc).__name__, flush=True)


def main():
    os.umask(0o077)
    logging.disable(logging.CRITICAL)
    key = getpass("Operator Relay key (hidden): ").strip()
    if not re.fullmatch(r"swrelay\.v1\.\S+", key):
        raise SystemExit("Expected a Sim Hours Relay key.")
    relay.Endpoint, relay.inventory = Recorder, snapshot
    try:
        asyncio.run(relay.listen(key, True))
    except KeyboardInterrupt:
        print("Disconnected.")


if __name__ == "__main__":
    main()
