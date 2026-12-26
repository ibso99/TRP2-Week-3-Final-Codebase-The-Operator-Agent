"""Journal completed inferences with their traces in the desk transaction.

A worker may have to retry inference if it dies before SQL commit. Once committed,
a replay can rebuild both exports and return the prior decision without a new call.
"""

import json
from pathlib import Path

from forge.desk import digest, encode


def call_key(trigger, agent, messages, schema, model, model_digest, version):
    # The trigger is the unique job (including trial number). The lead can run
    # twice per job, with distinct stages in the canonical, role-scoped prompt.
    return digest([trigger, agent, messages, schema, model, model_digest, version])


class CallJournal:
    def __init__(self, desk, directory):
        self.db = desk.db
        self.folder = Path(directory)
        if not self.db.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='model_calls'"
        ).fetchone():
            self._initialize(desk)
        self.calls = []
        drafts = []
        for record, draft in self.db.execute("SELECT record,draft FROM model_calls ORDER BY n"):
            self.calls.append(json.loads(record))
            if draft:
                drafts.append(json.loads(draft))
        self._export("calls.jsonl", self.calls)
        self._export("private-drafts.jsonl", drafts)

    def _export(self, name, rows):
        target = self.folder / name
        temporary = target.with_suffix(".tmp")
        with temporary.open("w", encoding="utf8") as stream:
            for row in rows:
                stream.write(encode(row) + "\n")
        temporary.replace(target)

    def _legacy(self, name):
        path = self.folder / name
        if not path.exists():
            return []
        try:
            return [json.loads(line) for line in path.read_text(encoding="utf8").splitlines()]
        except ValueError as exc:
            raise RuntimeError(f"Damaged legacy {name}. Original history left intact.") from exc

    def _initialize(self, desk):
        """Import reconciled pre-journal runs once. Never discard orphaned evidence."""
        rows = self._legacy("calls.jsonl")
        drafts = {row["call"]: row for row in self._legacy("private-drafts.jsonl")}
        traces = [row for row in desk.traces() if "model_call" in row]
        if len(rows) != len(traces):
            raise RuntimeError("Legacy calls and traces differ. Original history left intact.")
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            self.db.execute("""CREATE TABLE model_calls(
                n INTEGER PRIMARY KEY, token TEXT UNIQUE NOT NULL,
                record TEXT NOT NULL, result TEXT NOT NULL, draft TEXT)""")
            for n, (row, trace) in enumerate(zip(rows, traces, strict=True), 1):
                if (
                    row["call"] != n
                    or trace["model_call"] != n
                    or trace["prompt_hash"] != digest(row["messages"])
                    or trace["agent"] != row["agent"]
                    or trace["trigger"] != row["trigger"]
                    or trace["proposal"] != row["proposed"]
                ):
                    raise RuntimeError("Legacy model history does not match its trace.")
                token = call_key(
                    row["trigger"],
                    row["agent"],
                    row["messages"],
                    row["schema"],
                    row["model"],
                    row["model_digest"],
                    row["prompt_version"],
                )
                self._insert(token, row, trace["result"], drafts.pop(n, None))
            if drafts:
                raise RuntimeError("Unmatched legacy drafts. Original history left intact.")

    def _insert(self, token, row, value, draft):
        self.db.execute(
            "INSERT INTO model_calls VALUES (?,?,?,?,?)",
            (row["call"], token, encode(row), encode(value), encode(draft) if draft else None),
        )

    def lookup(self, token):
        row = self.db.execute("SELECT result FROM model_calls WHERE token=?", (token,)).fetchone()
        # A negative research result is itself a cached None.
        return (True, json.loads(row[0])) if row else (False, None)

    def commit(self, token, row, value, draft, trace):
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            self._insert(token, row, value, draft)
            trace()
