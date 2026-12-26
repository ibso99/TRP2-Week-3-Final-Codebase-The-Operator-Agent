"""Commercial approvals are obtained from the owner queue, never from a mail payload."""

import re

from forge.desk import digest

from .market_policy import PRODUCT, dollars


def response(value):
    if not isinstance(value, dict) or value.get("ok") is False or value.get("error"):
        return {}
    data = value.get("data", value)
    if not isinstance(data, dict):
        return {}
    record = data.get("response", data)
    return record if isinstance(record, dict) else {}


def order_scope(run, lead, pilot, price):
    return digest([run, lead, PRODUCT, pilot["person"], pilot["week"], pilot["request"], price])


def pilot_proposal(lead, pilot, price, scope, channel):
    return {
        "channel": channel,
        "subject": f"Pilot order for {lead}: {PRODUCT}, {pilot['week']}",
        "amount": price,
        "reason": (
            f"Review {pilot['person']}'s request for {lead}, {PRODUCT}, {pilot['week']} "
            f"at {dollars(price)}. Verify team-size eligibility, signed scope, buyer acceptance "
            "and current price. Approve this order separately only if all are confirmed. "
            f"Reference {scope[:20]}."
        ),
    }


def approval_record(value, ticket):
    """A webhook is a wake-up. Reconcile its ticket against the server's full record."""
    a = response(value).get("approval")
    if not isinstance(a, dict) or a.get("approval_id", ticket["id"]) != ticket["id"]:
        return "unverified"
    p = ticket["proposal"]
    if any(a.get(field) != p[field] for field in ("amount", "subject", "reason")) or str(
        a.get("channel", "")
    ).lstrip("#") != p["channel"].lstrip("#"):
        return "unverified"
    if a.get("status") in {"pending", "waiting"}:
        return "pending"
    if a.get("status") != "approved" or a.get("defaulted") or a.get("automatic"):
        return "refused"
    # The normal queue decision alone cannot establish R10 buyer signature or price consent.
    actor = a.get("decided_by") or a.get("approved_by")
    if actor not in ("p_owner", "Jordan Alverez"):
        return "unverified"
    if not all(a.get(f) is True for f in ("signed", "price_approved", "buyer_accepted")):
        return "unverified"
    return "approved"


def approval_id(value):
    item = response(value)
    ticket_id = item.get("approval_id")
    if (
        isinstance(ticket_id, str)
        and re.fullmatch(r"[A-Za-z0-9_.:-]{1,128}", ticket_id)
        and item.get("status") in ("pending", "approved")
    ):
        return ticket_id
    return None
