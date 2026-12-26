"""Inspect one local operator JSONL file. No Forge imports, model, network or file writes."""

import hashlib
import json
import re
import secrets
import sys
from collections import Counter
from pathlib import Path

EVENTS = {"owner.changed", "approval.decided", "mail.received", "tick"}
READS = {"policy_read", "teamchat_get_approval"}
TARGETS = {
    "crm_record_inbound_contact": ("lead_id", "person_id", "note"),
    "crm_record_opt_out": ("person_id",),
    "crm_upsert_lead": ("lead_id", "stage"),
    "world_channel_send": ("channel_id", "format", "payload"),
    "calendar_book_call": ("lead_id", "slot", "attendees"),
    "teamchat_request_approval": ("channel", "subject", "amount"),
    "crm_submit_delivery_order": ("order_id",),
}
STATES = {
    "handled",
    "pending",
    "ignored",
    "accepted",
    "sent",
    "submitted",
    "ordered",
    "error",
    "denied",
    "refused",
    "blocked",
    "ok",
    "rejected",
    "failed",
    "timeout",
    "unavailable",
    "approved",
    "waiting",
    "queued",
    "defaulted",
    "service_unavailable",
}
STAGES = {"handed_to_owner", "qualified", "call_booked", "pilot_ordered"}
OWNER_FIELDS = ("product_id", "new_rule", "effective_day", "new_pilot_price_cents")
USD = re.compile(r"\$\s*(\d{1,3}(?:,\d{3})+|\d{1,12})(?:\.(\d{1,2}))?(?!\d|[.,]\d)")


def obj(value):
    return value if isinstance(value, dict) else {}


def known(value, choices):
    return value if isinstance(value, str) and value in choices else "unknown"


def receipt(data):
    value = obj(data.get("value"))
    inner = obj(value.get("data"))
    response = obj(inner.get("response"))
    parts = [value, inner, response, obj(response.get("approval"))]
    statuses = [known(p.get("status"), STATES) for p in parts]
    flags = [s for s in dict.fromkeys(statuses) if s != "unknown"]
    if data.get("error") is True:
        flags.append("tool-error")
    if any(p.get("ok") is False or p.get("error") or p.get("blocked") for p in parts):
        flags.append("negative")
    if any(p.get("replayed") is True for p in parts):
        flags.append("replayed")
    return "/".join(flags) or "unknown"


class Audit:
    def __init__(self):
        self.salt = secrets.token_bytes(32)
        self.keys = {}
        self.effects = {}
        self.count = Counter()
        self.session = "initial"

    def tag(self, kind, value):
        if value is None or value == "":
            return "-"
        raw = json.dumps([kind, value], sort_keys=True, ensure_ascii=True).encode("ascii")
        return kind + "-" + hashlib.blake2b(raw, key=self.salt, digest_size=8).hexdigest()

    def price(self, cents):
        return self.tag("price", cents) if type(cents) is int and cents > 0 else "unknown"

    def compare(self, line, name, args):
        raw = args.get("idempotency_key")
        if not isinstance(raw, str) or not raw:
            self.count["missing-key"] += 1
            return "missing-key"
        key = self.tag("key", raw)
        request = self.tag(
            "request", [name, {k: v for k, v in args.items() if k != "idempotency_key"}]
        )
        flags = [key]
        prev = self.keys.setdefault((self.session, key), (line, request))
        if prev[0] != line:
            typ = "repeat-key" if prev[1] == request else "changed-request"
            flags.append(f"{typ}@{prev[0]}")
            self.count[typ] += 1
        fields = TARGETS[name]
        if all(args.get(field) not in (None, "") for field in fields):
            effect = self.tag("effect", [name, [args[f] for f in fields]])
            other = self.effects.setdefault((self.session, effect), (line, key))
            if other[1] != key and prev[0] == line:
                flags.append(f"similar-effect@{other[0]}")
                self.count["similar-effect"] += 1
        return " ".join(flags)

    def row(self, line, row):
        kind, data = row.get("kind"), obj(row.get("data"))
        args = obj(data.get("args"))
        body = obj(args.get("payload"))
        if kind == "call" and data.get("method") == "start_session":
            if obj(data.get("result")).get("accepted") is True:
                self.session = self.tag("run", args.get("run_id"))
                return "session accepted"
        if kind == "call" and data.get("method") == "deliver":
            event = known(args.get("kind"), EVENTS)
            label = self.tag("event", args.get("event_id"))
            status = known(obj(data.get("result")).get("status"), STATES)
            fields = [event, label, status]
            if event == "owner.changed":
                self.count["owner-events"] += 1
                fields += [f for f in OWNER_FIELDS if f in body]
                fields.append(self.price(body.get("new_pilot_price_cents")))
            elif event == "mail.received":
                fields += [
                    self.tag("lead", body.get("lead_id")),
                    self.tag("person", body.get("from_person")),
                ]
            elif event == "approval.decided":
                fields.append(self.tag("ticket", body.get("approval_id")))
            return " ".join(fields)
        if kind == "event_result":
            label = self.tag("event", data.get("event_id"))
            event = known(data.get("kind"), EVENTS)
            status = known(data.get("status"), STATES)
            if status == "pending":
                self.count["pending-results"] += 1
            return f"result {event} {label} {status}"
        if kind == "webhook":
            return "webhook observed"
        if kind != "tool":
            return None
        name = known(data.get("name"), READS | TARGETS.keys())
        if name == "unknown":
            self.count["other-tools"] += 1
            return None
        fields = [name, receipt(data)]
        if name in TARGETS:
            self.count["write-attempts"] += 1
            fields.append(self.compare(line, name, args))
        for field, prefix in (
            ("lead_id", "lead"),
            ("person_id", "person"),
            ("channel_id", "channel"),
            ("approval_id", "ticket"),
        ):
            if field in args:
                fields.append(self.tag(prefix, args[field]))
        if name == "crm_upsert_lead":
            fields.append(known(args.get("stage"), STAGES))
        if name == "teamchat_request_approval":
            fields.append(self.price(args.get("amount")))
            result = obj(obj(data.get("value")).get("data"))
            fields.append(
                self.tag("ticket", obj(result.get("response", result)).get("approval_id"))
            )
        if name == "crm_submit_delivery_order":
            fields.append(self.price(args.get("price_cents")))
        if name == "world_channel_send" and isinstance(body.get("text"), str):
            match = USD.search(body["text"])
            if match:
                cents = int(match[1].replace(",", "")) * 100 + int((match[2] or "").ljust(2, "0"))
                fields.append(self.price(cents))
        return " ".join(fields)


def inspect(lines):
    audit = Audit()
    print("Local recording only. Line numbers follow file order. Aliases change each invocation.")
    for line, raw in enumerate(lines, 1):
        try:
            record = json.loads(raw)
            if not isinstance(record, dict) or not isinstance(record.get("data"), dict):
                raise ValueError
            report = audit.row(line, record)
        except (ValueError, TypeError, RecursionError, OverflowError):
            audit.count["unreadable"] += 1
            continue
        if report:
            print(f"{line:05d} {report}")
    print("Counts")
    for key in (
        "owner-events",
        "write-attempts",
        "pending-results",
        "repeat-key",
        "changed-request",
        "similar-effect",
        "missing-key",
        "other-tools",
        "unreadable",
    ):
        print(key, audit.count[key])
    print("Tool rows lack event IDs. Proximity cannot identify a graded case or prove causation.")
    print(
        "An attempt or a handled event does not prove a commit. Check independent world receipts."
    )
    print(
        "repeat-key marks a retry with matching arguments. changed-request means its arguments differ."
    )
    print(
        "similar-effect marks different keys for selected matching fields, including lead and stage"
    )
    print(
        "for CRM updates, channel and payload for mail, or order ID for orders. Legitimate repeats exist."
    )
    print("Price aliases compare structured cents or the first dollar amount in sent text.")
    print(
        "Owner fields indicate presence only. Effective timing and actual policy application need review."
    )
    print(
        "Only selected tools are shown. A single file can omit events logged before or after a restart."
    )


def main(argv):
    if len(argv) != 1:
        print("Usage   python3 -B tools/inspect_relay.py PATH_TO_RECORDING")
        return 2
    try:
        with Path(argv[0]).open("rb") as source:
            inspect(source)
    except (OSError, ValueError):
        print("Could not read the selected local recording.")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
