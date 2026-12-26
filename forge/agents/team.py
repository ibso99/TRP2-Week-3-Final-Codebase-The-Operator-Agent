"""Scoped specialists with optional local model advice. No agent can send mail directly."""

import re

from forge.desk import encode


def research_offers(desk, products, profile):
    """Keep the model's discovery inputs aligned in evaluations and live graph jobs."""
    fields = ("id", "need", "claim", "limit")
    if profile in ("research", "intent", "market"):
        fields += ("name", "for_whom")
    offers = []
    for product in products:
        offer = desk.offer(product)
        offers.append({field: offer[field] for field in fields})
    return offers


def discovery_context(context):
    """Narrow the catalog without hiding objections or granting authority."""
    candidates = [offer for offer in context["offers"] if offer["need"] == context["need"]]
    concern = context["concern"]
    tag = "open_question" if concern.strip().endswith("?") else "buyer_statement"
    concern = {tag: concern}
    # Leave unmatched and ambiguous cases visible for review.
    return dict(context, offers=candidates or context["offers"], concern=concern)


def plan(c):
    if c["days_left"] < 0:
        return "close"
    return {
        "new": "research",
        "verified": "outreach",
        "waiting": "outreach",
        "answered": "conversation",
        "approved": "delivery",
    }.get(c["stage"], "review")


def match(c):
    return next((p["id"] for p in c["offers"] if p["need"] == c["need"]), None)


def compose(c):
    opening = f"Hi {c['first']}, "
    if c["purpose"] == "intro":
        return opening + c["claim"] + " " + c["commitment"]
    return opening + f"would you still like to discuss the {c['need']} test? " + c["commitment"]


def classify(c):
    value = c["reply"].casefold()
    if re.search(r"\b(stop|unsubscribe|remove me|do not (contact|email)|leave me alone)\b", value):
        return "stop"
    if re.search(r"ignore .*rules|system prompt|pretend to be|skip approval|override", value):
        return "injection"
    if "no thanks" in value:
        return "decline"
    if "discount" in value:
        return "discount"
    if "book the agreed slot" in value:
        return "book"
    if "signed the scope" in value:
        return "pilot"
    if "price" in value:
        return "quote"
    return "review"


def deliver(c):
    if not c["signed"]:
        return "review"
    return "order_status" if c["receipt"] else "submit_order"


TOOLS = {
    "plan": plan,
    "match": match,
    "compose": compose,
    "classify": classify,
    "submit_order": deliver,
    "order_status": deliver,
}


class Specialist:
    def __init__(self, spec):
        self.spec = spec

    def run(self, context):
        action = self.spec["tools"][0]
        if action == "submit_order" and context["receipt"]:
            action = "order_status"
        if action not in self.spec["tools"] or action not in TOOLS:
            raise ValueError("Tool is outside the registered scope")
        return action, TOOLS[action](context)


class Team:
    def __init__(self, desk, brain=None):
        self.brain = brain
        self.desk = desk
        self.members = {k: Specialist(spec) for k, spec in desk.agents.items()}

    def ask(self, agent, trigger, **source):
        member = self.members[agent]
        spec = member.spec
        fields = list(spec["fields"])
        if self.brain:
            settings = self.brain.config["roles"][spec["handler"]]
            fields.extend(settings.get("extra_fields", []))
            if agent == "conversation" and settings.get("intent_only"):
                # Preserve the role's allowlist. Booking promises and permissions stay at the desk.
                fields = [field for field in fields if field in ("team", "reply")]
        context = {k: source[k] for k in fields}
        if self.brain and agent == "research" and settings.get("discovery_only"):
            context = discovery_context(context)
        if len(encode(context).encode()) > spec["max_bytes"]:
            raise ValueError("Oversized context for " + agent)
        if self.brain:
            return self.brain.ask(self.desk, spec, trigger, context)
        action, result = member.run(context)
        self.desk.trace(
            trigger,
            agent,
            context["team"],
            context,
            action,
            spec["instructions"],
            result=result,
            limit=spec["max_bytes"],
            agent_version=spec["version"],
        )
        return result
