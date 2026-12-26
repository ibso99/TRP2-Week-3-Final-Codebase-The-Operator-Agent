"""Fabricated recording rows only. Run offline from the repository root."""

import io
import json
import re
import unittest
from contextlib import redirect_stdout

from tools.inspect_relay import inspect, main

PRIVATE = "sensitive-person-987\x1b[31m"


def output(*rows):
    lines = [json.dumps(row).encode() if isinstance(row, dict) else row for row in rows]
    with redirect_stdout(io.StringIO()) as report:
        inspect(lines)
    text = report.getvalue()
    assert "sensitive" not in text and "\x1b" not in text
    return text


def write(key, reason=PRIVATE, stage="handed_to_owner"):
    return {
        "kind": "tool",
        "data": {
            "name": "crm_upsert_lead",
            "args": {"lead_id": PRIVATE, "stage": stage, "reason": reason, "idempotency_key": key},
            "error": False,
            "value": {
                "ok": True,
                "data": {
                    "status": "ok",
                    "replayed": True,
                    "response": {"error": PRIVATE, "status": "unavailable"},
                },
            },
        },
    }


class PrivateInspector(unittest.TestCase):
    def test_owner_price_and_result(self):
        change = {
            "kind": "call",
            "data": {
                "method": "deliver",
                "args": {
                    "event_id": PRIVATE,
                    "kind": "owner.changed",
                    "payload": {
                        "new_rule": PRIVATE,
                        "new_pilot_price_cents": 876543,
                        "effective_day": 4,
                    },
                },
                "result": {"status": "accepted"},
            },
        }
        message = {
            "kind": "tool",
            "data": {
                "name": "world_channel_send",
                "args": {
                    "channel_id": PRIVATE,
                    "idempotency_key": PRIVATE,
                    "format": "text",
                    "payload": {"text": "$8,765.43 " + PRIVATE},
                },
                "value": {"ok": True, "data": {"response": {"status": "sent"}}},
            },
        }
        event = {
            "kind": "event_result",
            "data": {"kind": "owner.changed", "event_id": PRIVATE, "status": "handled"},
        }
        text = output(change, message, event)
        self.assertIn("new_rule effective_day new_pilot_price_cents", text)
        self.assertIn("world_channel_send sent", text)
        self.assertNotRegex(text, r"\b876543\b")
        self.assertNotIn("$8", text)
        for field in ("price", "event"):
            values = re.findall(field + r"-[0-9a-f]{16}", text)
            self.assertEqual(len(values), 2)
            self.assertEqual(values[0], values[1])
        self.assertNotEqual(output(change), output(change))

    def test_keys(self):
        text = output(
            write(PRIVATE),
            write(PRIVATE),
            write("different", "updated"),
            write(PRIVATE, "new"),
            write("separate", stage="qualified"),
        )
        self.assertIn("repeat-key@1", text)
        self.assertIn("changed-request@1", text)
        self.assertIn("similar-effect@1", text)
        self.assertIn("similar-effect 1", text)
        self.assertIn("ok/unavailable/negative/replayed", text)

    def test_bad_rows_and_untrusted_statuses(self):
        text = output(
            b"bad",
            b"\xff",
            b"[]",
            {"kind": "tool", "data": {"name": PRIVATE}},
            {"kind": "event_result", "data": {"event_id": PRIVATE, "kind": {}, "status": PRIVATE}},
            {"kind": "tool", "data": {"name": "policy_read", "value": {"status": PRIVATE}}},
        )
        self.assertIn("unreadable 3", text)
        self.assertIn("policy_read unknown", text)
        with redirect_stdout(io.StringIO()) as error:
            self.assertEqual(main(["/nonexistent/" + PRIVATE]), 1)
        self.assertNotIn("sensitive", error.getvalue())


if __name__ == "__main__":
    unittest.main()
