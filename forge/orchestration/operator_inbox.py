"""Durable event bodies and immediate per-run contact blocks for the live operator."""

import json
from dataclasses import dataclass

from forge.agents.reasoning import mail_boundary


def stop_person(kind, payload):
    if kind != "mail.received":
        return None
    person = payload.get("from_person")
    if not isinstance(person, str) or not person.strip():
        return None
    for key in ("subject", "body"):
        text = payload.get(key)
        if isinstance(text, str) and mail_boundary(text) == "stop":
            return person
    return None


@dataclass(frozen=True)
class Event:
    run: str
    event_id: str
    kind: str
    payload: dict
    now: str
    urgent: bool


class Inbox:
    """Share the endpoint transaction with its cached deliver reply."""

    def __init__(self, endpoint):
        self.ep = endpoint
        self.db = endpoint.db
        self.db.executescript("""
        CREATE TABLE IF NOT EXISTS operator_inbox(
            seq INTEGER PRIMARY KEY AUTOINCREMENT, run TEXT NOT NULL, event_id TEXT NOT NULL,
            kind TEXT NOT NULL, payload TEXT NOT NULL, at_time TEXT NOT NULL,
            urgent INTEGER NOT NULL, failures INTEGER NOT NULL DEFAULT 0,
            UNIQUE(run, event_id)
        );
        CREATE TABLE IF NOT EXISTS contact_blocks(
            run TEXT NOT NULL, person TEXT NOT NULL, PRIMARY KEY(run, person)
        );
        """)

    def __len__(self):
        run, state = self.ep.current()
        if state != "active":
            return 0
        return self.db.execute(
            "SELECT count(*) FROM operator_inbox WHERE run=?", (run,)
        ).fetchone()[0]

    def policy_waiting(self, run):
        return bool(
            self.db.execute(
                "SELECT 1 FROM operator_inbox WHERE run=? AND kind='owner.changed' LIMIT 1", (run,)
            ).fetchone()
        )

    def blocked(self, run, person):
        return (
            self.db.execute(
                "SELECT 1 FROM contact_blocks WHERE run=? AND person=?", (run, person)
            ).fetchone()
            is not None
        )

    def put(self, run, event_id, kind, payload, now):
        person = stop_person(kind, payload)
        if person:
            self.db.execute("INSERT OR IGNORE INTO contact_blocks VALUES(?,?)", (run, person))
        self.db.execute(
            """INSERT INTO operator_inbox(run,event_id,kind,payload,at_time,urgent)
               VALUES (?,?,?,?,?,?)""",
            (run, event_id, kind, json.dumps(payload), str(now), int(bool(person))),
        )

    def batch(self, run):
        """Check for newly arrived opt-outs before each ordinary event."""
        high = self.db.execute(
            "SELECT coalesce(max(seq),0) FROM operator_inbox WHERE run=?", (run,)
        ).fetchone()[0]
        seen = [0, 0]
        while True:
            row = self.db.execute(
                """SELECT seq,run,event_id,kind,payload,at_time,urgent
                   FROM operator_inbox WHERE run=? AND
                   ((urgent=1 AND seq>?) OR (urgent=0 AND seq>? AND seq<=?))
                   ORDER BY urgent DESC,seq LIMIT 1""",
                (run, seen[1], seen[0], high),
            ).fetchone()
            if not row:
                return
            seq, r, i, k, p, t, u = row
            seen[u] = seq
            yield Event(r, i, k, json.loads(p), t, bool(u))

    def finish(self, item):
        self.db.execute(
            "DELETE FROM operator_inbox WHERE run=? AND event_id=?", (item.run, item.event_id)
        )

    def failed(self, item):
        self.db.execute(
            """UPDATE operator_inbox SET failures=failures+1
               WHERE run=? AND event_id=?""",
            (item.run, item.event_id),
        )

    def cancel(self, run):
        self.db.execute("DELETE FROM operator_inbox WHERE run=?", (run,))
