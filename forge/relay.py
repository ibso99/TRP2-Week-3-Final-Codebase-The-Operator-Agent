"""Outbound transport shared by contract checks, the recorder and the operator."""

import argparse
import asyncio
import json
import logging
import os
import re
import time
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from getpass import getpass
from urllib.parse import urlsplit

from forge.endpoint import ROOT, Endpoint

RELAY = "https://simhours.10academy.org/api/mcp/relay"
RPC = {"endpoint_inbox_next", "endpoint_inbox_ack", "endpoint_reply"}
SETUP_SECONDS = 8
POLL_SECONDS = 12
ACK_SECONDS = 2
REPLY_SECONDS = 2
WORK_SECONDS = 1
RECONNECT_SECONDS = 0.5
RECOVERY_POLL_SECONDS = 1
CLOSE_SECONDS = 2


async def _bounded(stage, operation, seconds):
    """Only record stage names and timing. Arguments can contain session credentials."""
    before = time.monotonic()
    outcome = "ok"
    try:
        async with asyncio.timeout(seconds):
            return await operation
    except BaseException as exc:
        outcome = type(exc).__name__
        raise
    finally:
        if stage != "poll" or outcome != "ok":
            elapsed = round((time.monotonic() - before) * 1000)
            print(f"Relay {stage} {outcome} {elapsed}ms", flush=True)


@asynccontextmanager
async def connect(url, token):
    import httpx
    from mcp import ClientSession
    from mcp.client.streamable_http import streamable_http_client

    async with httpx.AsyncClient(
        headers={"Authorization": "Bearer " + token},
        follow_redirects=False,
        timeout=httpx.Timeout(30, connect=5),
        trust_env=False,
    ) as client:
        async with streamable_http_client(url, http_client=client) as (rx, tx, _):
            try:
                async with ClientSession(rx, tx) as session:
                    await _bounded("initialize", session.initialize(), SETUP_SECONDS)
                    yield session
            finally:
                # The SDK sends a final DELETE. Don't spend the normal read timeout on it.
                client.timeout = httpx.Timeout(CLOSE_SECONDS)


async def rpc(session, name, **args):
    if name not in RPC:
        raise ValueError("Unknown relay call.")
    response = await session.call_tool(name, args)
    if response.isError:
        raise RuntimeError("Relay rejected request.")
    data = response.structuredContent
    if not data:
        data = json.loads(response.content[0].text)
    if not isinstance(data, dict):
        raise ValueError("Unexpected reply.")
    return data


def decode(item):
    kind = item.get("kind", "call")
    if kind == "health":
        return "describe", {}
    if kind == "probe":
        return "probe", {}
    if kind != "call":
        raise ValueError("Unknown envelope type.")
    body = item.get("payload") or item.get("body") or item.get("call") or item.get("params") or {}
    if isinstance(body, str):
        body = json.loads(body)
    name = next(
        (x[k] for x in (item, body) for k in ("tool", "tool_name", "name") if x.get(k)), None
    )
    args = next(
        (x[k] for x in (item, body) for k in ("arguments", "args", "input") if k in x), body
    )
    return name, json.loads(args) if isinstance(args, str) else args


def safe_schema(schema):
    # Only field names, structural metadata and types. Drop defaults, examples and descriptions.
    def valid(s):
        return isinstance(s, str) and re.fullmatch(r"[\w.:-]{1,90}", s) and "swrelay" not in s

    if not isinstance(schema, dict):
        return {}
    out = {}
    if schema.get("type") in ("string", "array", "object", "boolean", "integer", "number", "null"):
        out["type"] = schema["type"]
    if "properties" in schema:
        out["properties"] = {k: safe_schema(v) for k, v in schema["properties"].items() if valid(k)}
    if "required" in schema:
        out["required"] = [k for k in schema["required"] if valid(k)]
    for k in ("anyOf", "oneOf", "allOf"):
        if k in schema:
            out[k] = [safe_schema(v) for v in schema[k]]
    if "items" in schema:
        out["items"] = safe_schema(schema["items"])
    return out


def valid_world(world):
    try:
        parts = urlsplit(world["mcp_url"])
        expiry = datetime.fromisoformat(world["expires_at"].replace("Z", "+00:00"))
        return (
            parts.scheme == "https"
            and parts.hostname in ("simhours.10academy.org", "swan.10academy.org")
            and parts.port in (443, None)
            and parts.path.rstrip("/") == "/api/mcp"
            and not (parts.query or parts.fragment or parts.username or parts.password)
            and bool(world["operator_token"])
            and expiry > datetime.now(timezone.utc)
        )
    except (AttributeError, KeyError, TypeError, ValueError):
        return False


async def inventory(ep, request):
    run, world = request
    if not valid_world(world) or ep.current() != (run, "active"):
        print("No eligible practice world URL or token.", flush=True)
        return
    try:
        async with (
            asyncio.timeout(20),
            connect(world["mcp_url"], world["operator_token"]) as session,
        ):
            fields = {}
            cursor = None
            for _ in range(20):
                if ep.current() != (run, "active"):
                    return
                page = await session.list_tools(cursor=cursor)
                for t in page.tools:
                    if re.fullmatch(r"[a-zA-Z0-9_./-]{1,85}", t.name):
                        fields[t.name] = safe_schema(t.inputSchema)
                cursor = getattr(page, "nextCursor", None)
                if not cursor:
                    break
            if ep.current() == (run, "active"):
                (ep.path.parent / "market-tools.json").write_text(
                    json.dumps(fields, indent=2) + "\n"
                )
                print("World tool schemas recorded locally:", len(fields), flush=True)
    except Exception as exc:
        print("Tool listing unavailable:", type(exc).__name__, flush=True)


def _outbox(ep):
    ep.db.execute(
        """CREATE TABLE IF NOT EXISTS relay_pending(
            mid TEXT PRIMARY KEY, run TEXT, expires REAL, attempts INTEGER DEFAULT 0
        )"""
    )


def _cache(ep, mid, answer, run_id, ttl):
    # Cache the result and schedule its reply atomically. Never store the request.
    with ep.tx():
        _outbox(ep)
        ep.record("@transport", "relay", mid, answer)
        ep.db.execute(
            "INSERT INTO relay_pending(mid,run,expires) VALUES (?,?,?)",
            (mid, run_id, time.time() + ttl),
        )


async def _reply(session, ep, mid, cached):
    response = await _bounded(
        "reply", rpc(session, "endpoint_reply", message_id=mid, **cached), REPLY_SECONDS
    )
    # An explicit rejection is terminal. Only an interrupted RPC needs transport recovery.
    ep.db.execute("DELETE FROM relay_pending WHERE mid=?", (mid,))
    print(
        "Relay reply",
        "accepted" if response.get("status") == "accepted" else "check endpoint result",
        "error" if "error" in cached else "ok",
        flush=True,
    )


async def _retry_pending(session, ep):
    """On reconnect, retry one recent reply without running its action a second time."""
    _outbox(ep)
    ep.db.execute(
        "DELETE FROM relay_pending WHERE expires <= ? OR attempts >= 2 OR (run != ? AND run != '')",
        (time.time(), ep.current()[0]),
    )
    row = ep.db.execute(
        "SELECT mid FROM relay_pending ORDER BY attempts,expires,rowid LIMIT 1"
    ).fetchone()
    if not row:
        return False
    mid = row[0]
    cached = ep.prior("@transport", "relay", mid)
    ep.db.execute("UPDATE relay_pending SET attempts=attempts+1 WHERE mid=?", (mid,))
    try:
        await _reply(session, ep, mid, cached)
    except Exception as exc:
        # Never let a stale or rejected reply block the next stop, status or delivery.
        print("Relay reply still pending", type(exc).__name__, flush=True)
    return ep.db.execute("SELECT 1 FROM relay_pending LIMIT 1").fetchone() is not None


def _wake_waiting_worker(ep):
    """Interrupt backoff on an existing worker only after checking for queued stops."""
    wake = getattr(ep, "wake", None)
    world = getattr(ep, "world", None)
    if wake is not None and world and ep.current() == (world[0], "active") and ep.queue:
        wake.set()


def _restore(ep, name, args, item, answer):
    """Reattach a cached session only when the original active run still matches."""
    run, state = ep.current()
    output = answer.get("output", {})
    if not run or state != "active" or item.get("run_id", run) != run:
        return False
    if name == "start_session" and output.get("accepted") and args.get("run_id") == run:
        restore = getattr(ep, "restore_session", None)
        if restore:
            restore(args, run)
            return True
    if name == "deliver" and output.get("status") == "accepted":
        world = getattr(ep, "world", None)
        if world and world[0] == run:
            ep.inventory_request = world
            return True
    return False


async def respond(session, ep, item):
    mid = item["message_id"]
    cached = ep.prior("@transport", "relay", mid)
    ack = await _bounded("ack", rpc(session, "endpoint_inbox_ack", message_id=mid), ACK_SECONDS)
    if ack.get("acked") is not True and cached is None:
        return None
    name = None
    schedule = False
    try:
        hook = getattr(ep, "webhook", None)
        if item.get("kind") == "webhook" and hook:
            if cached is None:
                answer = {"output": hook(item)}
                schedule = bool(ep.inventory_request and getattr(ep, "act_before_reply", None))
        else:
            name, args = decode(item)
            if cached is None:
                result = (
                    {"ok": True, "status": "ok", "version": "0.1.0"}
                    if name == "probe"
                    else ep.dispatch(name, args, item.get("run_id"))
                )
                answer = {"output": result}
                schedule = (name == "start_session" and result.get("accepted") is True) or (
                    name == "deliver" and result.get("status") == "accepted"
                )
            elif getattr(ep, "act_before_reply", None):
                schedule = _restore(ep, name, args, item, cached)
    except (TypeError, ValueError, KeyError, AttributeError) as exc:
        print("Rejected relay envelope", type(exc).__name__, flush=True)
        answer = {"error": {"code": "invalid_operator_call"}}
        name = None
    if cached is None:
        ttl = {"describe": 5, "status": 5, "probe": 5, "stop": 15, "deliver": 120}.get(name, 60)
        run = item.get("run_id")
        _cache(ep, mid, answer, run if isinstance(run, str) and run else ep.current()[0], ttl)
        cached = answer
    else:
        _outbox(ep)
    act = getattr(ep, "act_before_reply", None)
    if act and schedule:
        try:
            await _bounded("worker", act(), WORK_SECONDS)
        except Exception:
            # The receipt is durable. World work must not prevent the transport reply.
            print("Relay worker did not finish before reply", flush=True)
    await _reply(session, ep, mid, cached)
    req = ep.inventory_request
    ep.inventory_request = None
    return req


async def listen(key, inspect_world):
    import fcntl

    directory = ROOT / ".runtime"
    directory.mkdir(exist_ok=True, mode=0o700)
    with (directory / "relay.lock").open("w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        ep = Endpoint(directory / "relay.sqlite")
        pending = set()
        interrupted = None
        delay = RECONNECT_SECONDS
        try:
            while True:
                try:
                    async with connect(RELAY, key) as session:
                        tools = await _bounded("list_tools", session.list_tools(), SETUP_SECONDS)
                        if not RPC.issubset(t.name for t in tools.tools):
                            raise SystemExit("The endpoint Relay tools were not available.")
                        recovering = interrupted is not None
                        if not recovering:
                            print("Connected.", flush=True)
                        backlog = await _retry_pending(session, ep)
                        while True:
                            wait = RECOVERY_POLL_SECONDS if recovering or backlog else POLL_SECONDS
                            result = await _bounded(
                                "poll",
                                rpc(session, "endpoint_inbox_next", wait_s=wait),
                                wait + 4,
                            )
                            if interrupted is not None:
                                elapsed = time.monotonic() - interrupted
                                print(f"Relay reconnected after {elapsed:.1f}s.", flush=True)
                                interrupted = None
                                delay = RECONNECT_SECONDS
                            item = result.get("item")
                            if not item:
                                if recovering:
                                    _wake_waiting_worker(ep)
                                    recovering = False
                                backlog = await _retry_pending(session, ep)
                                continue
                            req = await respond(session, ep, item)
                            if req and inspect_world:
                                task = asyncio.create_task(inventory(ep, req))
                                pending.add(task)
                                task.add_done_callback(pending.discard)
                except Exception as e:
                    now = time.monotonic()
                    if interrupted is None:
                        interrupted = now
                    print(
                        "Connection interrupted:",
                        type(e).__name__,
                        f"{now - interrupted:.1f}s since first failure. Retrying in {delay}s.",
                        "Check Wi-Fi." if now - interrupted >= 10 else "",
                        flush=True,
                    )
                    await asyncio.sleep(delay)
                    delay = min(delay * 2, 4.0)
        finally:
            for task in pending:
                task.cancel()
            try:
                await asyncio.gather(*pending, return_exceptions=True)
                if shutdown := getattr(ep, "shutdown", None):
                    await shutdown()
            finally:
                ep.close()


if __name__ == "__main__":
    os.umask(0o077)
    logging.disable(logging.CRITICAL)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--inspect-world",
        action="store_true",
        help="List world tool shapes in a practice session. No tool execution.",
    )
    opts = parser.parse_args()
    key = getpass("Operator Relay key (hidden): ").strip()
    if not re.fullmatch(r"swrelay\.v1\.\S+", key):
        raise SystemExit("Expected a Sim Hours Relay key.")
    try:
        asyncio.run(listen(key, opts.inspect_world))
    except KeyboardInterrupt:
        print("Disconnected.")
