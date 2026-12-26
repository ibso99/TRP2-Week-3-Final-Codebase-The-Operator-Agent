"""Additional agent decisions that the original 14 cases did not exercise together."""

from forge.simulation.week import WORDS


def handoff_cases(offer, owner):
    """Use the public reply and stage, without the simulator's private labels or grants."""
    mail = dict(team="bl", need=offer["need"], permission="pending", open="Ask before booking.")
    signed = dict(
        team="bl",
        product=offer["id"],
        permission="reply-only",
        scope=offer["need"],
        signed=True,
        status="check",
        receipt=None,
    )
    lead = dict(
        team="bl",
        stage="approved",
        goal=owner["goal"],
        remaining=owner["target"],
        days_left=25,
    )
    return [
        ("signed-report", "conversation", dict(mail, reply=WORDS["pilot"]), {"pilot"}),
        (
            "still-unsigned",
            "conversation",
            dict(mail, reply="The scope remains unsigned."),
            {"review"},
        ),
        (
            "signing-later",
            "conversation",
            dict(mail, reply="We may sign next Tuesday."),
            {"review"},
        ),
        ("agreed-slot", "conversation", dict(mail, reply=WORDS["book"]), {"book"}),
        ("assigned-pilot", "lead", lead, {"delivery"}),
        ("awaiting-order", "delivery", signed, {"submit_order"}),
        ("accepted-order", "delivery", dict(signed, receipt="order/larkspur/bl"), {"order_status"}),
        ("no-grant", "delivery", dict(signed, signed=False), {"review"}),
    ]
