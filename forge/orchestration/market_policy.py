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


# Only accept a price announcement. A second policy, exception or unfamiliar
# instruction needs owner review even when the structured amount is valid.
PRICE_WORDS = frozenset(
    """
    a product pilot pilots price prices pricing cost fee rate list new current standard
    is are has been be will now effective immediately as of on from to for in the
    change changes changed changing increase increases increased raised updated update
    going forward onwards starting day today
    """.split()
)
NUMBER = r"(?:\d{1,3}(?:,\d{3})+|\d{1,12})"
MONEY = re.compile(
    rf"(?:\$\s*|\bUSD\s+)({NUMBER})(?:\.(\d{{1,2}}))?(?!\d|[.,]\d)"
    rf"|\b({NUMBER})\s+cents\b",
    re.I,
)


def price_amounts(text, effective):
    """Read one price or the destination of an explicit 'from ... to ...' change."""
    days = re.findall(r"\bday[ -]?(\d{1,6})\b", text)
    if days and any(int(day) != effective for day in days):
        return None
    text = re.sub(r"\bday[ -]?\d{1,6}\b", "day", text).replace("product-a", "product a")
    values = []
    for match in MONEY.finditer(text):
        dollars_part, fraction, cents = match.groups()
        amount = (
            int(cents.replace(",", ""))
            if cents
            else int(dollars_part.replace(",", "")) * 100 + int((fraction or "").ljust(2, "0"))
        )
        values.append((match.start(), amount))
    plain = MONEY.sub(" ", text)
    # Price applicability is descriptive. Do not accept a command to send or place orders.
    plain = re.sub(
        r"\b(?:(?:use|apply|applies)\s+(?:(?:the |this )?(?:new )?price\s+)?)?"
        r"(?:for|to)\s+(?:all\s+)?(?:new\s+|future\s+)?(?:quotes|proposals|orders)"
        r"(?:\s+and\s+(?:quotes|proposals|orders))?\b",
        " ",
        plain,
    )
    if re.search(r"[^a-z\s.,:()]", plain) or not set(re.findall("[a-z]+", plain)) <= PRICE_WORDS:
        return None
    amounts = {amount for _, amount in values}
    if len(amounts) <= 1:
        return amounts
    # Multiple price representations may repeat the same amount in dollars and cents.
    change = re.search(r"\bfrom\s+(?:\$|usd\s|\d).*?\bto\s+(?=\$|usd\s|\d)", text)
    if change and len(amounts) == 2:
        before = {value for pos, value in values if change.start() < pos < change.end()}
        after = {value for pos, value in values if pos >= change.end()}
        if len(before) == len(after) == 1 and values[0][0] > change.start():
            return after
    return None


def terms(payload):
    """A trusted structured price can supply the amount, never permission to order."""
    product = payload.get("product_id")
    if product and product != PRODUCT:
        return {"other_product": True}
    cents = payload.get("new_pilot_price_cents")
    raw = payload.get("new_rule", "")
    if not isinstance(raw, str):
        return {"hold": True}
    text = raw.strip().lower()
    if product != PRODUCT and not re.search(r"\bproduct[- ]a\b", text):
        return {"hold": True}
    if text:
        structured = type(cents) is int and product == PRODUCT
        if not re.search(r"\b(?:price|cost|fee|pricing|rate)\b", text) and not (
            structured and re.search(r"\bpilot\b", text)
        ):
            return {"hold": True}
        if not structured and not re.search(r"\bpilot\b", text):
            return {"hold": True}
        amounts = price_amounts(text, payload.get("effective_day"))
        if amounts is None:
            return {"hold": True}
        if cents is None and len(amounts) == 1:
            cents = next(iter(amounts))
        if amounts and (type(cents) is not int or amounts != {cents}):
            return {"hold": True}
    if type(cents) is not int or cents <= 0:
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
