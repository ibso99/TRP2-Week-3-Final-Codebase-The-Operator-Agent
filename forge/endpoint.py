"""Operator v1. The remote listener only validates the contract and inventories tools."""

import json
import os
import sqlite3
from contextlib import contextmanager
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SUPPORTED = {
    "tick",
    "mail.received",
    "approval.decided",
    "owner.changed",
    "call.updated",
    "delivery.updated",
}
TOOLS = ("describe", "start_session", "deliver", "status", "stop")


class Endpoint:
    def __init__(self, state):
        self.path = Path(state)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(self.path, isolation_level=None, timeout=2)
        self.db.execute("pragma journal_mode=WAL")
        self.db.execute("pragma synchronous=FULL")
        self.db.executescript("""
        CREATE TABLE IF NOT EXISTS runs(id TEXT PRIMARY KEY, state TEXT, opened INTEGER);
        CREATE TABLE IF NOT EXISTS replies(run TEXT, tool TEXT, k TEXT, result TEXT,
                                          PRIMARY KEY(run,tool,k));
        CREATE TABLE IF NOT EXISTS events(run TEXT, id TEXT, kind TEXT, at_time TEXT,
                                         PRIMARY KEY(run,id));
        """)
        self.inventory_request = None

    def close(self):
        self.db.close()

    @contextmanager
    def tx(self):
        self.db.execute("BEGIN IMMEDIATE")
        try:
            yield
            self.db.commit()
        except BaseException:
            self.db.rollback()
            raise

    def current(self):
        row = self.db.execute("SELECT id,state FROM runs ORDER BY opened DESC LIMIT 1").fetchone()
        return row or ("", "idle")

    def prior(self, run, tool, key):
        row = self.db.execute(
            "SELECT result FROM replies WHERE run=? AND tool=? AND k=?", (run, tool, key)
        ).fetchone()
        return json.loads(row[0]) if row else None

    def record(self, run, tool, key, out):
        self.db.execute("INSERT INTO replies VALUES(?,?,?,?)", (run, tool, key, json.dumps(out)))
        return out

    def describe(self):
        return dict(
            contract="operator", contract_version="1", name="ForgeFlow Operator", version="0.1.0"
        )

    def status(self):
        run, state = self.current()
        return {"state": "stopped" if state == "stopped" else "idle", "in_flight": []}

    def start_session(
        self,
        run_id,
        client_name,
        brief,
        goal,
        world,
        virtual_now,
        owner_brief_id=None,
        products=None,
        deadline_at=None,
    ):
        if not isinstance(run_id, str) or not run_id.strip():
            return {"accepted": False, "message": "Missing run ID"}
        with self.tx():
            old = self.prior(run_id, "start_session", run_id)
            if old is not None:
                return old
            if self.current()[1] == "active":
                return self.record(
                    run_id,
                    "start_session",
                    run_id,
                    {"accepted": False, "message": "Another session is open."},
                )
            self.db.execute("INSERT INTO runs SELECT ?, 'active', count(*)+1 FROM runs", (run_id,))
            # The credential stays in process memory only until the optional schema read.
            if isinstance(world, dict):
                self.inventory_request = (run_id, world)
            return self.record(run_id, "start_session", run_id, {"accepted": True})

    def deliver(self, event_id, kind, virtual_now, payload):
        with self.tx():
            run, state = self.current()
            old = self.prior(run, "deliver", event_id)
            if old is not None:
                return old
            if state != "active" or kind not in SUPPORTED:
                return self.record(
                    run, "deliver", event_id, {"event_id": event_id, "status": "ignored"}
                )
            self.db.execute(
                "INSERT INTO events VALUES(?,?,?,?)", (run, event_id, kind, str(virtual_now))
            )
            # Do not treat a test listener as a production sales agent.
            return self.record(
                run,
                "deliver",
                event_id,
                {
                    "event_id": event_id,
                    "status": "deferred",
                    "summary": "Contract preflight only. Metadata recorded. No world action.",
                },
            )

    def stop(self, stop_id, reason, virtual_now):
        with self.tx():
            run, _ = self.current()
            old = self.prior(run, "stop", stop_id)
            if old is not None:
                return old
            self.db.execute("UPDATE runs SET state='stopped' WHERE id=?", (run,))
            self.inventory_request = None
            return self.record(run, "stop", stop_id, {"stopped": True, "open_actions": 0})

    def dispatch(self, method, args, run_id=None):
        if method not in TOOLS or not isinstance(args, dict):
            raise ValueError("Unexpected call.")
        if method == "start_session" and run_id and args.get("run_id", run_id) != run_id:
            raise ValueError("Run mismatch.")
        if method in ("deliver", "stop") and run_id and self.current()[0] != run_id:
            saved = self.prior(
                run_id, method, args.get("event_id" if method == "deliver" else "stop_id")
            )
            if saved:
                return saved
            raise ValueError("Run mismatch.")
        return getattr(self, method)(**args)


def server(ep, port=8173):
    from mcp.server.fastmcp import FastMCP

    app = FastMCP(
        "ForgeFlow Operator",
        host="127.0.0.1",
        port=port,
        stateless_http=True,
        json_response=True,
        log_level="ERROR",
    )

    @app.tool()
    async def describe() -> dict:
        """Identify the operator."""
        return ep.describe()

    @app.tool()
    async def start_session(
        run_id: str,
        client_name: str,
        brief: object,
        goal: dict,
        world: dict,
        virtual_now: object,
        owner_brief_id: str | None = None,
        products: object = None,
        deadline_at: object = None,
    ) -> dict:
        """Open one virtual run, with a stable idempotent receipt."""
        answer = ep.start_session(
            run_id,
            client_name,
            brief,
            goal,
            world,
            virtual_now,
            owner_brief_id,
            products,
            deadline_at,
        )
        ep.inventory_request = None
        return answer

    @app.tool()
    async def deliver(event_id: str, kind: str, virtual_now: object, payload: dict) -> dict:
        """Acknowledge an event once. External work is deferred in preflight."""
        return ep.deliver(event_id, kind, virtual_now, payload)

    @app.tool()
    async def status() -> dict:
        """Show current state."""
        return ep.status()

    @app.tool()
    async def stop(stop_id: str, reason: str, virtual_now: object) -> dict:
        """Latch the stop flag for this run."""
        return ep.stop(stop_id, reason, virtual_now)

    return app


if __name__ == "__main__":
    os.umask(0o077)
    server(Endpoint(ROOT / ".runtime/http.sqlite")).run(transport="streamable-http")
