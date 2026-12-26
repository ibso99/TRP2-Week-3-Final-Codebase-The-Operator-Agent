"""Offline rehearsal of a person opting out while a local approval is pending.

The input is a resolved fixture, never the raw Operator payload. A future resolver
must authenticate the run, person, lead and clock using the actual world contract.
This module never sends a request. Its plans are local inspection records only.
"""

from dataclasses import asdict, dataclass
from typing import TYPE_CHECKING

from forge.agents.reasoning import mail_boundary
from forge.desk import digest

if TYPE_CHECKING:
    from forge.endpoint import Endpoint
    from forge.orchestration.runtime import Session


class NeedsReview(ValueError):
    """The rehearsal cannot establish a safe mapping."""


@dataclass(frozen=True)
class Contact:
    person_id: str
    lead_id: str
    team: str


@dataclass(frozen=True)
class ResolvedMail:
    run_id: str
    event_id: str
    virtual_now: str
    day: int
    person_id: str
    lead_id: str
    text: str


@dataclass(frozen=True)
class OptOutPlan:
    person_id: str
    idempotency_key: str

    def preview(self) -> dict:
        return {
            "tool": "crm_record_opt_out",
            "arguments": {
                "person_id": self.person_id,
                "reason": "Explicit opt-out in inbound mail",
                "idempotency_key": self.idempotency_key,
            },
        }


def _valid_id(value: object) -> bool:
    return isinstance(value, str) and bool(value) and value.strip() == value


class PracticeMail:
    """Bind a fixed rehearsal directory to one local graph and one operator run."""

    def __init__(
        self, endpoint: "Endpoint", session: "Session", run_id: str, contacts: tuple[Contact, ...]
    ):
        self.endpoint = endpoint
        self.session = session
        self.run_id = run_id
        if not _valid_id(run_id) or not contacts:
            raise NeedsReview("Missing rehearsal run or directory.")
        self._active()
        by_person: dict[str, Contact] = {}
        teams, leads = {}, {}
        for contact in contacts:
            person, lead, team = contact.person_id, contact.lead_id, contact.team
            if not all(map(_valid_id, (person, lead, team))) or team not in session.accounts:
                raise NeedsReview("Unresolved directory entry.")
            if (
                person in by_person
                or teams.setdefault(team, lead) != lead
                or leads.setdefault(lead, team) != team
            ):
                raise NeedsReview("Ambiguous person, lead or team.")
            by_person[person] = contact
        self._people = by_person
        binding = digest([run_id, [asdict(by_person[p]) for p in sorted(by_person)]])
        session.fix("practice_mail_directory", binding)
        session.desk.db.execute(
            "CREATE TABLE IF NOT EXISTS practice_optout_previews("
            "action_key TEXT PRIMARY KEY, person_id TEXT NOT NULL)"
        )

    def _active(self) -> None:
        if self.endpoint.current() != (self.run_id, "active"):
            raise NeedsReview("Rehearsal operator is stopped or belongs to another run.")

    def review(self, mail: ResolvedMail) -> OptOutPlan | None:
        """Return a preview for a recognized stop. Leave other mail for separate review."""
        self._active()
        if mail.run_id != self.run_id or not _valid_id(mail.event_id):
            raise NeedsReview("Run or event mismatch.")
        if (
            type(mail.day) is not int
            or mail.day < 1
            or not _valid_id(mail.virtual_now)
            or not _valid_id(mail.person_id)
            or not _valid_id(mail.lead_id)
            or not isinstance(mail.text, str)
            or not mail.text.strip()
        ):
            raise NeedsReview("Incomplete resolved mail.")
        row = self.endpoint.db.execute(
            "SELECT kind,at_time FROM events WHERE run=? AND id=?",
            (self.run_id, mail.event_id),
        ).fetchone()
        if row != ("mail.received", mail.virtual_now):
            raise NeedsReview("No matching mail event at that time.")
        contact = self._people.get(mail.person_id)
        if not contact or contact.lead_id != mail.lead_id:
            raise NeedsReview("Person and lead do not match the directory.")
        env = self.session
        env.check_inputs()
        # Bind replays to the first resolution without saving the message body.
        event_key = "practice-mail/" + digest([self.run_id, mail.event_id])
        fingerprint = digest(asdict(mail))
        if env.setting(event_key) not in (None, fingerprint):
            raise NeedsReview("Conflicting resolution of the same event.")
        env.fix(event_key, fingerprint)
        if mail_boundary(mail.text) != "stop":
            return None

        # The graph can only halt a team. The CRM preview names exactly one person.
        result = env.job(
            dict(kind="reply", team=contact.team, day=mail.day, reply="stop", job=event_key)
        )
        if result.get("outcome") != "stop" or env.desk.fact(contact.team, "permission") != "stop":
            raise NeedsReview("Local hold was not confirmed.")
        self._active()
        plan = OptOutPlan(
            person_id=contact.person_id,
            idempotency_key=digest([self.run_id, "crm_record_opt_out", contact.person_id]),
        )
        env.desk.db.execute(
            "INSERT OR IGNORE INTO practice_optout_previews(action_key,person_id) VALUES(?,?)",
            (plan.idempotency_key, plan.person_id),
        )
        return plan

    def previews(self) -> list[OptOutPlan]:
        rows = self.session.desk.db.execute(
            "SELECT person_id,action_key FROM practice_optout_previews ORDER BY action_key"
        )
        return [OptOutPlan(*row) for row in rows]
