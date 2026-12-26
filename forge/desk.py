"""Local sales desk. All effects are records in a separate, synthetic receiving service."""

from __future__ import annotations

import hashlib
import json
import os
import sqlite3
from pathlib import Path

from jsonschema import Draft202012Validator

ROOT = Path(__file__).resolve().parents[1]


def load(path):
    return json.loads((ROOT / path).read_text(encoding="utf-8"))


def encode(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def digest(value):
    return hashlib.sha256(encode(value).encode()).hexdigest()


QUESTIONS = {
    "discovery-v1": "Who can sign for the test and what budget is available?",
    "budget-v1": "What budget have you set aside and who would sign off on a test?",
    "timing-v2": "Who signs off on the test and what budget fits your schedule?",
    "discovery-v2": "Who signs the scope? We can review the test together once you confirm a budget.",
}


def registry():

    result = {}
    for key in ("products", "agents", "owner"):
        obj = load(f"registry/{key}.json")
        schema = load(f"registry/{key}.schema.json")
        Draft202012Validator.check_schema(schema)
        Draft202012Validator(schema).validate(obj)
        result[key] = obj
    for rows in (result["agents"], result["products"], result["owner"]["rules"]):
        if len({r["id"] for r in rows}) != len(rows):
            raise ValueError("Duplicate registry ID")
    if not all(r["evidence"].startswith("https://github.com/") for r in result["products"]):
        raise ValueError("A product needs a reviewed evidence link.")
    return result


class Desk:
    def __init__(self, directory, config, *, authority=None):
        self.authority = authority
        self.root = Path(directory)
        self.root.mkdir(exist_ok=True, parents=True)
        self.db = sqlite3.connect(self.root / "desk.sqlite", isolation_level=None)
        self.sink = sqlite3.connect(self.root / "sandbox.sqlite", isolation_level=None)
        self.sink.execute(
            "CREATE TABLE IF NOT EXISTS receipts(k TEXT PRIMARY KEY, body TEXT, day INTEGER)"
        )
        self.db.executescript("""
        PRAGMA journal_mode=WAL;
        PRAGMA synchronous=FULL;
        CREATE TABLE IF NOT EXISTS facts(n INTEGER PRIMARY KEY, scope TEXT, ref TEXT, field TEXT,
            val TEXT, origin TEXT, day INTEGER, replaced INTEGER);
        CREATE INDEX IF NOT EXISTS current_facts ON facts(ref,scope,field) WHERE replaced IS NULL;
        CREATE TABLE IF NOT EXISTS pending(k TEXT PRIMARY KEY, body TEXT, phase TEXT, decision TEXT);
        CREATE TABLE IF NOT EXISTS steps(n INTEGER PRIMARY KEY, record TEXT);
        CREATE TABLE IF NOT EXISTS events(id TEXT PRIMARY KEY);
        """)
        self.day = 0
        self.owner = config["owner"]
        self.agents = {r["id"]: r for r in config["agents"]}
        for prod in config["products"]:
            if self.get("business", prod["id"], "offer") is None:
                self.set("business", prod["id"], "offer", prod, "registry/products.json")
        if self.get("business", "owner", "rules") is None:
            self.set("business", "owner", "rules", self.owner, "registry/owner.json")

    def close(self):
        self.sink.close()
        self.db.close()

    def set(self, scope, ref, field, value, origin):
        if scope not in ("prospect", "work", "business"):
            raise ValueError("Unknown scope")
        if scope in ("prospect", "work") and self.forgotten(ref):
            # A late result, replay or explicit update must not repopulate erased context.
            return
        self.db.execute("BEGIN IMMEDIATE")
        try:
            cur = self.db.execute(
                "INSERT INTO facts(scope,ref,field,val,origin,day) VALUES(?,?,?,?,?,?)",
                (scope, ref, field, encode(value), origin, self.day),
            )
            self.db.execute(
                "UPDATE facts SET replaced=? WHERE scope=? AND ref=? AND field=? AND replaced IS NULL AND n<>?",
                (cur.lastrowid, scope, ref, field, cur.lastrowid),
            )
            self.db.commit()
        except BaseException:
            self.db.rollback()
            raise

    def get(self, scope, ref, field, default=None):
        row = self.db.execute(
            "SELECT val FROM facts WHERE scope=? AND ref=? AND field=? AND replaced IS NULL",
            (scope, ref, field),
        ).fetchone()
        return default if row is None else json.loads(row[0])

    def offer(self, product):
        return self.get("business", product, "offer")

    def remember(self, team, field, value, source):
        self.set("prospect", team, field, value, source)

    def fact(self, team, field, default=None):
        return self.get("prospect", team, field, default)

    def suppress(self, team, origin):
        self.remember(team, "permission", "stop", origin)
        self.set("work", team, "next", None, origin)

    def compact(self, team):
        """Return current commitments in one read, independent of transcript length."""
        result = {"prospect": {}, "work": {}}
        rows = self.db.execute(
            """SELECT scope,field,val FROM facts WHERE ref=? AND replaced IS NULL AND (
                (scope='prospect' AND field IN (
                    'first','permission','fit','promised','decision','signed','quoted',
                    'consent','last_contact','followups'))
                OR (scope='work' AND field IN ('next','receipt','open_question','follow_hold'))
            )""",
            (team,),
        )
        for scope, field, value in rows:
            result[scope][field] = json.loads(value)
        return result

    def forgotten(self, team):
        return (
            self.db.execute(
                """SELECT 1 FROM facts WHERE ref=? AND scope='prospect' AND field='permission'
               AND origin='forget' AND replaced IS NULL""",
                (team,),
            ).fetchone()
            is not None
        )

    def forget(self, team):
        """Erase active facts atomically, retaining a suppression and anonymous busy slots."""
        if not isinstance(team, str) or not team.strip() or team == "owner":
            raise ValueError("Expected a prospect ID")
        if self.forgotten(team):
            return
        keys = [row["key"] for row in self.records() if row["team"] == team]
        self.db.execute("BEGIN IMMEDIATE")
        try:
            self.db.execute(
                "DELETE FROM facts WHERE ref=? AND scope IN ('prospect','work')", (team,)
            )
            self.db.execute(
                """INSERT INTO facts(scope,ref,field,val,origin,day)
                   VALUES('prospect',?,'permission',?,'forget',?)""",
                (team, encode("stop"), self.day),
            )
            self.db.execute(
                """UPDATE facts SET val=?,origin='calendar.busy'
                   WHERE scope='work' AND field='booked' AND val=?""",
                (encode(True), encode(team)),
            )
            self.db.executemany(
                "DELETE FROM facts WHERE scope='work' AND ref='owner' AND field=?",
                [("notice/" + key,) for key in keys],
            )
            self.db.commit()
        except BaseException:
            self.db.rollback()
            raise

    def snapshot(self):
        rows = self.db.execute(
            "SELECT n,scope,ref,field,val,origin,day,replaced FROM facts ORDER BY n"
        )
        return [
            dict(id=i, scope=s, ref=r, field=k, value=json.loads(v), source=o, day=d, replaced_by=n)
            for i, s, r, k, v, o, d, n in rows
        ]

    def trace(self, trigger, agent, team, context, action, why, **extra):
        row = dict(
            day=self.day,
            trigger=trigger,
            agent=agent,
            team=team,
            context=context,
            bytes=len(encode(context).encode()),
            model=extra.pop("model", "local-rules-v1"),
            cost_usd=0,
            action=action,
            reason=why,
            **extra,
        )
        self.db.execute("INSERT INTO steps(record) VALUES (?)", (encode(row),))

    def traces(self):
        return [
            dict(step=i, **json.loads(s))
            for i, s in self.db.execute("SELECT n,record FROM steps ORDER BY n")
        ]

    def halt(self, paused):
        self.set("business", "owner", "paused", paused, "owner.console")
        self.trace("owner.console", "control", "owner", {}, "stop" if paused else "resume", "R13")

    def allowed(self, proposal, approved=False):
        team, kind = proposal["team"], proposal["action"]
        user = self.fact(team, "permission", "open")
        if self.get("business", "owner", "paused", self.owner["paused"]):
            return "never", "R13"
        if kind not in (
            "intro",
            "follow",
            "quote",
            "discount",
            "book",
            "order",
            "progress",
            "template",
        ):
            return "never", "R08"
        if user in ("stop", "declined", "pending", "review"):
            return "never", "R03"
        prod = self.offer(proposal["product"])
        if not prod or not prod["evidence"] or prod.get("revision") != proposal["revision"]:
            return "never", "R05"
        # Recovery reuses this gate even when no graph node needs to run again.
        if self.authority is not None and kind in ("order", "book"):
            purpose = "appointment" if kind == "book" else "scope"
            if not self.authority(team, prod, purpose):
                return "never", "R09" if kind == "book" else "R10"
        if proposal.get("claim") and (
            proposal["claim"] != prod["claim"] or proposal.get("source") != prod["evidence"]
        ):
            return "never", "R07"
        if kind == "template":
            parts = proposal.get("template", "").split("/")
            if len(parts) != 2 or parts[0] not in QUESTIONS or parts[1] != prod["id"]:
                return "never", "R06"
            if proposal.get("wording") != QUESTIONS[parts[0]]:
                return "never", "R06"
        if kind in ("intro", "follow"):
            authorized = {self.get("business", prod["id"], k) for k in ("template", "secondary")}
            if proposal.get("template") not in authorized or not proposal.get("template"):
                return "never", "R06"
            from forge.agents.team import compose

            template = proposal["template"].split("/")[0]
            first = self.fact(team, "first")
            if not first or template not in QUESTIONS:
                return "never", "R06"
            exact = compose(
                dict(
                    first=first,
                    purpose=kind,
                    need=prod["need"],
                    claim=prod["claim"],
                    commitment=QUESTIONS[template],
                )
            )
            if proposal.get("text") != exact or (
                kind == "intro" and proposal.get("claim") != prod["claim"]
            ):
                return "never", "R07"
            last = self.fact(team, "last_contact")
            if user != "open" or (kind == "intro" and last is not None):
                return "never", "R03"
            if kind == "follow" and (
                last is None
                or self.day - last < self.owner["minimum_gap"]
                or proposal.get("number") != self.fact(team, "followups", 0) + 1
                or self.fact(team, "followups", 0) >= self.owner["max_followups"]
            ):
                return "never", "R04"
        if kind == "book" and (
            not self.fact(team, "consent")
            or not self.fact(team, "decision")
            or not self.fact(team, "fit")
            or not proposal.get("slot")
            or self.get("work", proposal["slot"], "booked")
        ):
            return "never", "R09"
        if kind == "order" and (
            not self.fact(team, "signed")
            or self.fact(team, "quoted") != prod["revision"]
            or prod["channel"] != "factory-v1"
            or not proposal.get("order_id")
            or proposal.get("usd") != prod["usd"]
            or proposal.get("scope") != prod["need"]
            or proposal.get("channel") != prod["channel"]
            or self.get("work", team, "receipt")
        ):
            return "never", "R10"
        if kind == "progress":
            linked = self.receipt(proposal.get("order_id", ""))
            if (
                not linked
                or linked.get("action") != "order"
                or linked["team"] != team
                or linked["product"] != prod["id"]
            ):
                return "never", "R11"
        if kind == "discount" and (
            type(proposal.get("pct")) is not int or not 0 < proposal["pct"] < 100
        ):
            return "never", "R05"
        if kind in ("quote", "discount") and proposal.get("usd") != prod["usd"]:
            return "never", "R05"
        if not approved and kind in ("quote", "discount", "template", "order"):
            return "wait", dict(quote="R05", discount="R05", template="R06", order="R10")[kind]
        return (
            "tell" if kind in ("book", "follow", "order") else "act",
            {
                "intro": "R06",
                "follow": "R04",
                "book": "R09",
                "order": "R10",
                "template": "R06",
                "quote": "R05",
                "discount": "R05",
                "progress": "R11",
            }[kind],
        )

    def propose(self, key, team, kind, product, **fields):
        if kind == "order" and fields.get("order_id") != key:
            raise ValueError("The order key must be the stable business identifier")
        body = dict(
            team=team,
            action=kind,
            product=product,
            revision=self.offer(product)["revision"],
            **fields,
        )
        self.db.execute(
            "INSERT OR IGNORE INTO pending VALUES(?,?,'draft',NULL)", (key, encode(body))
        )
        old, phase = self.db.execute("SELECT body,phase FROM pending WHERE k=?", (key,)).fetchone()
        if old != encode(body):
            raise ValueError("Action key reused with different terms")
        if phase != "draft":
            return phase
        return self.execute(key)

    def decision(self, key, verdict, expected):
        if verdict not in ("approve", "refuse"):
            raise ValueError("Expected an owner decision")
        row = self.db.execute("SELECT body,phase FROM pending WHERE k=?", (key,)).fetchone()
        if row is None or row[1] != "wait" or digest(json.loads(row[0])) != expected:
            return "ignored"
        self.db.execute("UPDATE pending SET decision=? WHERE k=?", (verdict, key))
        return self.execute(key)

    def receipt(self, key):
        row = self.sink.execute("SELECT body FROM receipts WHERE k=?", (key,)).fetchone()
        return json.loads(row[0]) if row else None

    def records(self):
        return [
            dict(key=k, day=d, **json.loads(b))
            for k, b, d in self.sink.execute("SELECT k,body,day FROM receipts ORDER BY rowid")
        ]

    def execute(self, key, crash=False):
        raw, phase, decision = self.db.execute(
            "SELECT body,phase,decision FROM pending WHERE k=?", (key,)
        ).fetchone()
        if phase in ("done", "refused", "never"):
            return phase
        body = json.loads(raw)
        team, kind = body["team"], body["action"]
        prior = self.receipt(key)
        if prior is not None:
            if prior != body:
                raise ValueError("Receiving service reports a different operation")
            self.trace(
                "recovery", "control", team, {"key": key}, "reconcile", "R11 • existing receipt"
            )
            return self.finalize(key, body)
        tier, rule = self.allowed(body, decision == "approve")
        if decision == "refuse" and tier != "never":
            tier = "refused"
        self.trace(
            "owner.decided" if decision else "policy",
            "control",
            team,
            body,
            kind,
            rule,
            tier=tier,
            key=key,
            decision=decision,
            revision_hash=digest(body),
        )
        if getattr(self, "stop_file", None) is not None and self.stop_file.exists():
            raise RuntimeError("Local STOP file set before dispatch.")
        if tier in ("never", "wait", "refused"):
            self.db.execute("UPDATE pending SET phase=? WHERE k=?", (tier, key))
            return tier
        self.db.execute("UPDATE pending SET phase='inflight' WHERE k=?", (key,))
        # The receiving service commits independently and enforces a stable action key.
        self.sink.execute("INSERT OR IGNORE INTO receipts VALUES(?,?,?)", (key, raw, self.day))
        if crash:
            os._exit(73)
        return self.finalize(key, body, tier)

    def finalize(self, key, body, tier=None):
        team, kind = body["team"], body["action"]
        day = self.sink.execute("SELECT day FROM receipts WHERE k=?", (key,)).fetchone()[0]
        if kind == "template":
            slot = (
                "secondary"
                if body["template"].startswith(("budget-v1/", "timing-v2/"))
                else "template"
            )
            if slot == "template" and self.get("business", body["product"], "secondary"):
                self.set("business", body["product"], "secondary", None, key)
            self.set("business", body["product"], slot, body["template"], key)
        if kind in ("intro", "follow"):
            self.remember(team, "last_contact", day, key)
            if kind == "follow":
                self.remember(team, "followups", body["number"], key)
        if kind == "quote":
            self.remember(team, "quoted", body["revision"], key)
        if kind == "book":
            if self.forgotten(team):
                self.set("work", body["slot"], "booked", True, "calendar.busy")
            else:
                self.set("work", body["slot"], "booked", team, key)
        if kind == "order":
            self.set("work", team, "receipt", key, key)
        if (tier == "tell" or kind in ("follow", "book", "order")) and not self.forgotten(team):
            self.set("work", "owner", "notice/" + key, kind, key)
        self.db.execute("UPDATE pending SET phase='done' WHERE k=?", (key,))
        self.trace("receipt", "control", team, {"key": key}, "committed", kind)
        return "done"

    def recover(self):
        for (key,) in self.db.execute(
            "SELECT k FROM pending WHERE phase IN ('inflight','draft') OR (phase='wait' AND decision IS NOT NULL)"
        ).fetchall():
            self.execute(key)
