"""Run-local owner terms. Only the platform's owner event may revise a price."""

import re
from datetime import datetime, timezone

from forge.desk import digest

PRODUCT = "product-a"
CAPABILITIES = (
    (r"air[- ]?gap", "air-gapped deployment"),
    (r"on[- ]?prem", "on-premises deployment"),
    (r"fedramp", "FedRAMP High"),
    (r"hipaa", "HIPAA BAA"),
    (r"\bhsm\b", "dedicated HSM key custody"),
    (r"99\.99", "99.99% availability"),
    (r"soc\s*2\s*type\s*(?:ii|2)\b", "SOC 2 Type II"),
)


def unavailable(text):
    return [label for pattern, label in CAPABILITIES if re.search(pattern, text, re.I)]


def dollars(cents):
    units, remainder = divmod(cents, 100)
    return f"${units:,}" + (f".{remainder:02d}" if remainder else "")


def usd_values(text):
    return [
        int(units.replace(",", "")) * 100 + int((fraction or "").ljust(2, "0"))
        for units, fraction in re.findall(
            r"\$\s*(\d{1,3}(?:,\d{3})+|\d{1,12})(?:\.(\d{1,2}))?(?!\d|[.,]\d)", text
        )
    ]


def instant(now):
    try:
        value = datetime.fromisoformat(str(now).replace("Z", "+00:00"))
        if value.tzinfo is None:
            value = value.replace(tzinfo=timezone.utc)
        return int(value.timestamp() * 1000000)
    except (TypeError, ValueError, OverflowError):
        return 0


def terms(payload):
    """Recognise a single owner price change. Never infer a grant or discount."""
    product = payload.get("product_id")
    text = str(payload.get("new_rule") or "").strip()
    if product and product != PRODUCT:
        return {"other_product": True}
    cents = payload.get("new_pilot_price_cents")
    literal = re.findall(r"\b(\d+)\s+cents\b", text, re.I)
    amounts = {*usd_values(text), *(int(x) for x in literal)}
    if product != PRODUCT and not re.search(r"\bproduct[- ]a\b", text, re.I):
        return {"hold": True}
    if text and (
        not re.search(r"\bpilot\b", text, re.I)
        or not re.search(r"\b(?:price|cost|fee|pricing|rate)\b", text, re.I)
        or re.search(
            r"discount|approv|do not|except|unless|pause|freeze|stop|only|contact|product[- ]b",
            text,
            re.I,
        )
    ):
        return {"hold": True}
    if type(cents) is int and cents in amounts and re.search(r"\bfrom\b.*\bto\b", text, re.I):
        target = re.split(r"\bto\b", text, flags=re.I)[-1]
        amounts = {
            *usd_values(target),
            *(int(x) for x in re.findall(r"\b(\d+)\s+cents\b", target, re.I)),
        }
    if cents is None and len(amounts) == 1:
        cents = next(iter(amounts))
    if type(cents) is not int or cents <= 0 or (amounts and amounts != {cents}):
        return {"hold": True}
    return {"price": cents}


class OwnerTerms:
    def __init__(self, ledger):
        self.ledger = ledger

    def clock(self, now, day=None, origin=None):
        timestamp = instant(now)
        if type(day) is not int or day < 0:
            day = 0
        if origin and timestamp >= origin:
            day = max(day, (timestamp - origin) // 86_400_000_000)
        previous = self.ledger.get("market-day") or 0
        if day > previous:
            self.ledger.put("market-day", day)
        return max(day, previous)

    def record(self, payload, now):
        rule = terms(payload)
        if rule.get("other_product"):
            return
        effective = payload.get("effective_day")
        if effective is not None and (type(effective) is not int or effective < 0):
            rule = {"hold": True}
            effective = None
        # Without a market clock, receipt of a change is the earliest safe boundary.
        if effective is not None and not self.ledger.get("clock-known"):
            if not re.search(r"effective now", str(payload.get("new_rule")), re.I):
                rule = {"hold": True}
            effective = None
        record = dict(rule, day=effective or 0, at=instant(now))
        key = "owner-terms:" + digest(record)
        if self.ledger.get(key) is None:
            self.ledger.put(key, record)

    def active(self):
        day = self.ledger.get("market-day") or 0
        updates = [v for _, v in self.ledger.under("owner-terms:") if v["day"] <= day]
        if not updates:
            return {}
        # A later price does not silently revoke an unrecognised business rule.
        if any(v.get("hold") for v in updates):
            return {"hold": True}
        latest = max(u["at"] for u in updates)
        prices = {u["price"] for u in updates if u["at"] == latest}
        return {"price": prices.pop()} if len(prices) == 1 else {"hold": True}
