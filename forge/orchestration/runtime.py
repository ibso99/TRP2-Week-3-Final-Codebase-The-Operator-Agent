"""A run is a directory. The checkpoint, shared store and receiver are independent."""

import fcntl
import json
import sqlite3
import uuid
from contextlib import ExitStack
from functools import partial
from pathlib import Path

from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.store.sqlite import SqliteStore
from langgraph.types import Command
from langsmith import tracing_context

from forge import tracing
from forge.agents.chains import ChainModel
from forge.agents.ollama import ALLOWED_MODELS, ModelError
from forge.agents.reasoning import Brain, mail_boundary
from forge.agents.team import Team
from forge.desk import digest, encode, load, registry
from forge.orchestration.journal import CallJournal
from forge.orchestration.market_desk import GraphDesk
from forge.orchestration.workflow import build
from forge.simulation.fixtures import authorization


def model_config(profile, *, legacy=False):
    """Compose opt-in profiles without changing the saved inputs of earlier runs."""
    config = load("registry/model.json")
    if legacy:
        # Reconstruct the exact configuration hashed before role assignments existed.
        for role in config["roles"].values():
            role.pop("model", None)
    if profile in ("candidate", "research", "intent", "market"):
        candidate = load("registry/conversation-candidate.json")
        config["version"] = candidate["version"]
        config["roles"]["conversation"]["task"] = candidate["task"]
    elif profile != "baseline":
        raise ValueError("Unknown prompt profile.")
    if profile in ("research", "intent", "market"):
        trial = load("registry/research-candidate.json")
        config["roles"]["research"]["task"] = trial["task"]
        config["version"] = trial["version"]
    if profile in ("intent", "market"):
        updated = load("registry/intent-candidate.json")
        config["version"] = updated["version"]
        config["roles"]["conversation"].update(task=updated["task"], intent_only=True)
    if profile == "market":
        discovery = load("registry/market-candidate.json")
        config["version"] = discovery["version"]
        config["roles"]["research"].update(task=discovery["task"], discovery_only=True)
    return config


def role_models(config):
    """Resolve each handler's model, including the original single-model configuration."""
    names = {}
    for role, spec in config["roles"].items():
        name = spec.get("model", config["model"])
        if name not in ALLOWED_MODELS:
            raise ModelError(f"Unsupported local model for {role}. Check registry/model.json.")
        names[role] = name
    return names


def open_clients(assignments, exits):
    """Own one client per distinct model for the lifetime of the caller's ExitStack."""
    clients = {}
    for name in dict.fromkeys(assignments.values()):
        client = ChainModel(name)
        exits.callback(client.close)
        clients[name] = client
    return clients


class Session:
    def __init__(self, folder, client=None):
        self.folder = Path(folder)
        self.folder.mkdir(exist_ok=True, parents=True)
        self.exits = ExitStack()
        try:
            lock = self.exits.enter_context((self.folder / "worker.lock").open("a"))
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                raise RuntimeError("This run already has a worker.") from None
            self.exits.enter_context(tracing_context(enabled=tracing.enabled()))
            self.registry = registry()
            self.desk = GraphDesk(
                self.folder, self.registry, authority=partial(authorization, self)
            )
            self.exits.callback(self.desk.close)
            self.desk.stop_file = self.folder / "STOP"
            self.desk.db.execute("""CREATE TABLE IF NOT EXISTS jobs(
                job TEXT PRIMARY KEY, event TEXT, result TEXT)""")
            self.desk.db.execute(
                "CREATE TABLE IF NOT EXISTS settings(name TEXT PRIMARY KEY, value TEXT)"
            )

            def connection(name):
                db = sqlite3.connect(self.folder / name, check_same_thread=False)
                self.exits.callback(db.close)
                db.execute("PRAGMA synchronous=FULL")
                db.execute("PRAGMA journal_mode=WAL")
                return db

            self.store = SqliteStore(connection("shared.sqlite"))
            self.store.setup()
            self.store.conn.commit()
            self.desk.attach_store(self.store)
            self.saver = SqliteSaver(connection("checkpoints.sqlite"))
            self.saver.setup()
            self.accounts = {item["id"]: item for item in load("market/teams.json")}
            self.script = load("market/owner.json")
            self.products = [row["id"] for row in load("registry/products.json")]
            profile = self.setting("prompt_profile") or "baseline"
            self.legacy = self.setting("inputs") is not None and self.setting("role_models") is None
            config = model_config(profile, legacy=self.legacy)
            self.role_models = role_models(config)
            if self.role_models.keys() != {agent["handler"] for agent in self.registry["agents"]}:
                raise ModelError("Model roles must match the registered agent handlers.")
            if client is None:
                self.clients = open_clients(self.role_models, self.exits)
            else:
                # An explicitly supplied client serves every role, including offline fixtures.
                self.exits.callback(client.close)
                self.clients = {client.name: client}
                self.role_models = dict.fromkeys(self.role_models, client.name)
            # Keep the default client available to callers using the single-model API.
            self.client = self.clients.get(config["model"]) or next(iter(self.clients.values()))
            self.brain = Brain(
                self.client, self.folder, journal=CallJournal(self.desk, self.folder)
            )
            self.brain.role_clients = {
                role: self.clients[name] for role, name in self.role_models.items()
            }
            self._configure_profile(profile, config)
            self.team = Team(self.desk, self.brain)
            if self.setting("run_id") is None:
                self.fix("run_id", uuid.uuid4().hex)
            self.graph = build(self)
        except BaseException:
            self.exits.close()
            raise

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.exits.close()

    def _paused(self):
        return self.desk.stop_file.exists() or self.desk.get("business", "owner", "paused", False)

    def may_run(self):
        if self._paused():
            raise RuntimeError("Run paused. Remove its STOP file only when ready to resume.")

    def setting(self, key):
        row = self.desk.db.execute("SELECT value FROM settings WHERE name=?", (key,)).fetchone()
        return json.loads(row[0]) if row else None

    def fix(self, key, value):
        self.desk.db.execute("INSERT OR IGNORE INTO settings VALUES (?,?)", (key, encode(value)))
        if self.setting(key) != value:
            raise RuntimeError("Run inputs changed (" + key + "). Use a new run name.")

    def select_profile(self, profile):
        if self.setting("mode") and self.profile != profile:
            raise ValueError("Use a fresh run for a different prompt.")
        config = model_config(profile, legacy=self.legacy)
        if role_models(config) != role_models(self.brain.config):
            raise RuntimeError("Model assignments changed during this session. Reopen the run.")
        self.fix("prompt_profile", profile)
        self._configure_profile(profile, config)

    def _configure_profile(self, profile, config):
        self.brain.config = config
        self.profile = profile
        self.desk.market_trial = profile == "market"

    def check_inputs(self, *, initialize=False):
        """Compare the loaded configuration and current files with the pinned run.

        Approval-only workers need no inference or connection to Ollama.
        """
        loaded = digest([self.registry, self.accounts, self.script, self.brain.config])
        sources = {k: load(f"registry/{k}.json") for k in self.registry}
        accounts = {item["id"]: item for item in load("market/teams.json")}
        config = model_config(self.profile, legacy=self.legacy)
        current = digest([sources, accounts, load("market/owner.json"), config])
        if loaded != current or list(accounts) != list(self.accounts):
            raise RuntimeError("Run inputs changed during this session. Use a new run name.")
        if initialize:
            if not self.legacy:
                self.fix("role_models", self.role_models)
            self.fix("inputs", current)
            self.fix("account_order", list(accounts))
        elif (
            self.setting("inputs") != current
            or self.setting("account_order") not in (None, list(accounts))
            or (not self.legacy and self.setting("role_models") != self.role_models)
        ):
            raise RuntimeError("Run inputs changed. Use a new run name.")

    def start(self, mode, scripted):
        self.may_run()
        self.fix("prompt_profile", self.profile)
        self.fix("mode", mode)
        self.fix("owner", "scripted" if scripted else "manual")
        self.check_inputs(initialize=True)
        digests = {name: client.check() for name, client in self.clients.items()}
        if not self.legacy:
            self.fix("model_digests", digests)
        if len(digests) == 1:
            self.fix("model", self.client.digest)
        active = self.active()
        if active:
            self.desk.day = active["day"]
        self.desk.recover()
        print("Local run", self.folder, flush=True)
        print(
            "LangChain |",
            ", ".join(f"{name} {value[:12]}" for name, value in digests.items()),
            "| LangGraph |",
            mode,
            "| owner",
            self.setting("owner"),
            flush=True,
        )

    @staticmethod
    def config(job):
        return {"configurable": {"thread_id": job}, "recursion_limit": 32}

    def active(self):
        row = self.desk.db.execute("SELECT event FROM jobs WHERE result IS NULL LIMIT 1").fetchone()
        return json.loads(row[0]) if row else None

    def pending(self):
        active = self.active()
        if active:
            snap = self.graph.get_state(self.config(active["job"]))
            if snap.interrupts:
                return snap.interrupts[0].value
        return None

    def _record_opt_out(self, event):
        """Commit a stop without starting another graph thread or consuming its ticket."""
        desk = self.desk
        db = desk.db
        key, team, day = event["job"], event["team"], event["day"]
        outcome = {"job": key, "outcome": "stop"}
        previous_day = desk.day
        db.execute("BEGIN IMMEDIATE")
        try:
            desk.day = day
            # Desk.set commits a single field. Here both fields, trace and job must commit together.
            for scope, field, value in (("prospect", "permission", "stop"), ("work", "next", None)):
                row = db.execute(
                    "INSERT INTO facts(scope,ref,field,val,origin,day) VALUES(?,?,?,?,?,?)",
                    (scope, team, field, encode(value), "mail.received", day),
                )
                db.execute(
                    "UPDATE facts SET replaced=? WHERE scope=? AND ref=? AND field=? "
                    "AND n<>? AND replaced IS NULL",
                    (row.lastrowid, scope, team, field, row.lastrowid),
                )
            desk.trace(
                "mail.received", "control", team, {}, "suppressed", "stop", tier="never", job=key
            )
            db.execute(
                "INSERT INTO jobs(job,event,result) VALUES (?,?,?)",
                (key, encode(event), encode(outcome)),
            )
            db.commit()
        except BaseException:
            db.rollback()
            raise
        finally:
            desk.day = previous_day
        return outcome

    def job(self, event, answer=None):
        """Only a recognized opt-out can interrupt the normal single-job queue."""
        stop = (
            answer is None
            and event.get("kind") == "reply"
            and isinstance(event.get("reply"), str)
            and mail_boundary(event["reply"]) == "stop"
        )
        if not stop:
            self.may_run()
        self.check_inputs()
        key = event["job"]
        db = self.desk.db
        if stop:
            team, day = event.get("team"), event.get("day")
            if not isinstance(team, str) or team not in self.accounts:
                raise ValueError("Unknown opt-out recipient.")
            if type(day) is not int or day < 1 or not isinstance(key, str) or not key.strip():
                raise ValueError("Invalid opt-out day or job identifier.")
        lookup = "SELECT event,result FROM jobs WHERE job=?"
        found = db.execute(lookup, (key,)).fetchone()
        # The local calendar only assigns one reply ID per team and day. Disambiguate
        # a second stop without changing the original job or relaxing explicit IDs.
        if stop and found and found[0] != encode(event) and key == f"prospect:{team}:{day}:reply":
            original = json.loads(found[0])
            if (original.get("kind"), original.get("team"), original.get("day")) == (
                "reply",
                team,
                day,
            ):
                key = f"{key}:optout:{digest(event)}"
                event = dict(event, job=key)
                found = db.execute(lookup, (key,)).fetchone()
        if found:
            if found[0] != encode(event):
                raise RuntimeError("Job identifier reused with different inputs")
            if found[1] is not None:
                return json.loads(found[1])
            if stop:
                self.may_run()
        else:
            busy = self.active() is not None
            if stop and self.desk.forgotten(team):
                return {"job": key, "outcome": "stop"}
            if stop and (busy or self._paused()):
                return self._record_opt_out(event)
            if busy:
                raise RuntimeError("Resume the unfinished event first.")
            db.execute("INSERT INTO jobs VALUES (?,?,NULL)", (key, encode(event)))
        self.desk.day = event["day"]
        cfg = self.config(key)
        snap = self.graph.get_state(cfg)
        if snap.interrupts:
            if answer is None:
                return {"waiting": snap.interrupts[0].value}
            if answer.get("ticket") != snap.interrupts[0].value["ticket"] or answer.get(
                "decision"
            ) not in ("approve", "refuse"):
                raise RuntimeError("Owner ticket or decision mismatch")
            data = Command(resume=answer)
        elif answer is not None:
            raise RuntimeError("No approval pending.")
        elif not snap.values and not snap.next:
            data = event
        else:
            data = None
        if snap.next or data is not None:
            self.graph.invoke(data, cfg, durability="sync")
            snap = self.graph.get_state(cfg)
        if snap.interrupts:
            return {"waiting": snap.interrupts[0].value}
        if snap.next or not snap.values.get("outcome"):
            raise RuntimeError("Unfinished event. Resume the current run.")
        outcome = {
            k: snap.values[k]
            for k in ("job", "outcome", "decision", "prediction", "key", "rule", "tier")
            if k in snap.values
        }
        db.execute("UPDATE jobs SET result=? WHERE job=?", (encode(outcome), key))
        return outcome

    def decide(self, ticket, verdict):
        item = self.pending()
        if not item or item["ticket"] != ticket or verdict not in ("approve", "refuse"):
            raise RuntimeError("No matching pending decision. Use status for this run.")
        self.may_run()
        return self.job(self.active(), {"ticket": ticket, "decision": verdict})

    def suppress(self, t):
        if t not in self.accounts:
            raise RuntimeError("Unknown prospect")
        day = (
            self.active()["day"]
            if self.active()
            else self.desk.db.execute("SELECT COALESCE(max(day),0) FROM facts").fetchone()[0]
        )
        self.desk.day = day
        self.desk.suppress(t, "owner.optout")
        self.desk.trace("owner.optout", "control", t, {}, "suppressed", "R03", tier="never")

    def run_event(self, event):
        result = self.job(event)
        if "waiting" in result and self.setting("owner") == "scripted":
            prompt = result["waiting"]
            decision = self.script[prompt["evidence"]["action"]]
            result = self.decide(prompt["ticket"], decision)
        if "waiting" in result:
            print_wait(result["waiting"])
            return False
        return True


def print_wait(item):
    print("WAITING for the sandbox owner")
    print(json.dumps(item, indent=2))
