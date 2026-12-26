"""Synthetic directory and buyer service. Private labels stay on this side of the boundary."""

from dataclasses import asdict, dataclass

from forge.simulation.week import WORDS, discover


@dataclass(frozen=True)
class Authorization:
    team: str
    product: str
    revision: int
    scope: str
    usd: int
    purpose: str
    reference: str
    issuer: str = "synthetic-buyer"


def directory(env, team):
    return {key: env.accounts[team][key] for key in ("first", "need", "persona", "objection")}


def buyer_response(env, team):
    intro = env.desk.receipt("intro/" + team)
    return discover(env.accounts[team], intro) if intro else {}


def _record(team, offer, purpose):
    fields = {key: offer[key] for key in ("revision", "usd")}
    return Authorization(
        team=team,
        product=offer["id"],
        scope=offer["need"],
        purpose=purpose,
        reference=f"fixture/{team}/{purpose}/{offer['id']}/{offer['revision']}",
        **fields,
    )


def incoming(env, team, age):
    """The fixture supplies a separate consent record alongside some simulated replies."""
    if env.desk.forgotten(team):
        return None
    profile = env.accounts[team]
    behavior = profile["behavior"]
    if age != (18 if behavior == "returns_late" else 1) or behavior not in WORDS:
        return None
    intro = env.desk.receipt("intro/" + team)
    if not intro:
        return None
    if behavior in {"book", "returns_late", "pilot"}:
        purpose = "scope" if behavior == "pilot" else "appointment"
        key = (("authorizations", team), purpose)
        if env.store.get(*key) is None:
            offer = env.desk.offer(intro["product"])
            if offer["need"] == profile["need"]:
                grant = _record(team, offer, purpose)
                env.store.put(*key, asdict(grant))
    return WORDS[behavior]


def authorization(env, team, offer, purpose):
    """Neither message text nor a model choice can create this record."""
    item = env.store.get(("authorizations", team), purpose)
    if item is None or env.desk.fact(team, "fit") != offer["id"]:
        return None
    expected = _record(team, offer, purpose)
    return expected.reference if item.value == asdict(expected) else None
