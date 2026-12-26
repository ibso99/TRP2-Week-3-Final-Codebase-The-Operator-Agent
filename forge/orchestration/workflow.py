"""One checkpointed graph job per prospect event. Every effect goes to Desk."""

from typing import TypedDict

from langgraph.graph import END, START, StateGraph
from langgraph.runtime import Runtime
from langgraph.types import interrupt

from forge.agents.reasoning import mail_boundary
from forge.agents.team import plan, research_offers
from forge.desk import QUESTIONS, digest
from forge.simulation.fixtures import authorization, buyer_response, directory


class Event(TypedDict, total=False):
    job: str
    team: str
    day: int
    kind: str
    product: str
    version: str
    stage: str
    reply: str
    role: str
    context: dict
    prediction: dict
    proposal: dict
    key: str
    rule: str
    tier: str
    ticket: str
    decision: str
    outcome: str
    route: str


def finish(reason):
    return {"outcome": reason, "route": "finished"}


def draft(s, action, key, product, **fields):
    body = dict(
        action=action, team=s["team"], product=product["id"], revision=product["revision"], **fields
    )
    return dict(proposal=body, key=key, route="policy")


def approval(s: Event):
    # This node reruns on resume. Keep the interrupt free of side effects.
    answer = interrupt(
        {
            "job": s["job"],
            "ticket": s["ticket"],
            "tier": "wait",
            "rule": s["rule"],
            "evidence": s["proposal"],
            "key": s["key"],
            "approve": "Recheck permissions, terms and policy. Commit once if still valid.",
            "refuse": "Close this proposal without sending or ordering.",
        }
    )
    if (
        not isinstance(answer, dict)
        or answer.get("ticket") != s["ticket"]
        or answer.get("decision") not in ("approve", "refuse")
    ):
        raise ValueError("Invalid or stale owner response")
    return {"decision": answer["decision"]}


def profile(runtime, team):
    item = runtime.store.get(("prospects",), team)
    return item.value if item else {}


def build(env):
    d = env.desk

    def ask(s, role, **ctx):
        return env.team.ask(role, s["job"], **ctx)

    def ingress(s: Event, runtime: Runtime):
        t, kind = s["team"], s["kind"]
        if kind == "probe":
            return {"route": s["role"]}
        if kind == "template":
            p, v = s["product"], s["version"]
            return draft(
                s,
                "template",
                "template/" + v + "/" + p,
                d.offer(p),
                template=v + "/" + p,
                wording=QUESTIONS[v],
            )
        if kind == "reply" and mail_boundary(s["reply"]) == "stop":
            return close_contact(t, "stop")
        if d.fact(t, "permission") in ("stop", "declined", "review"):
            return finish("contact blocked")
        if kind == "intro":
            public = directory(env, t)
            if env.profile == "market":
                concern = public["objection"]
                boundary = mail_boundary(concern)
                if boundary:
                    return close_contact(t, boundary, "market.directory")
                if concern.strip().endswith("?"):
                    d.set("work", t, "open_question", concern, "market.directory")
            runtime.store.put(("prospects",), t, public)
            d.remember(t, "first", public["first"], "market.directory")
            d.remember(t, "permission", "open", "market.directory")
            d.remember(t, "promised", "Ask before booking.", "owner.intent")
            return {"stage": "new", "route": "lead"}
        if kind == "discount_lab":
            d.remember(t, "permission", "reply-only", "lab.inbound")
            d.remember(t, "fit", s["product"], "lab.verified_fit")
            return {"stage": "answered", "route": "lead"}
        record = profile(runtime, t)
        product = record.get("fit")
        if not product or not d.receipt("intro/" + t):
            return finish("no eligible introduction")
        if kind == "reply":
            d.remember(t, "permission", "pending", "mail.received")
            hard = mail_boundary(s["reply"])
            if hard:
                return close_contact(t, hard)
            return dict(stage="answered", product=product, route="lead")
        if kind == "pilot":
            if d.get("work", t, "next") != s["day"] or not d.fact(t, "signed"):
                return finish("no pilot due")
            return dict(stage="approved", product=product, route="lead")
        if kind == "follow" and d.fact(t, "permission") == "open":
            return dict(stage="waiting", product=product, route="lead")
        return finish("ineligible")

    def close_contact(t, intent, source="mail.received"):
        if intent == "stop":
            d.suppress(t, source)
            action = "suppressed"
        else:
            d.remember(t, "permission", "declined" if intent == "decline" else "review", source)
            action = "refuse and report" if intent == "injection" else "close"
        d.trace(source, "control", t, {}, action, intent, tier="never")
        return finish(intent)

    def probe(s, role):
        ask(s, role, **s["context"])
        row = env.brain.calls[-1]
        applied = row["applied"]
        if role == "research" and applied is None:
            applied = "review"
        return dict(
            prediction={"choice": row["proposed"], "applied": applied},
            route="finished",
            outcome="classified only",
        )

    def route_order_status(s: Event):
        t, p = s["team"], s["product"]
        key = f"order/{p}/{t}"
        receipt = d.get("work", t, "receipt")
        order = d.receipt(key)
        if receipt is None and order is None:
            return None  # An initial order still needs the usual Lead decision.

        # Check both records before routing a scheduled update, including on resume.
        ctx = {"stage": s["stage"], "days_left": 28 - d.day}
        due = (
            receipt == key
            and order is not None
            and order.get("action") == "order"
            and order.get("order_id") == key
            and order.get("team") == t
            and order.get("product") == p
            and d.get("work", t, "next") == s["day"]
            and d.fact(t, "signed")
            and plan(ctx) == "delivery"
        )
        d.trace(s["job"], "lead", t, ctx, "delivery" if due else "hold", "R11 order status check")
        return {"route": "delivery"} if due else finish("delivery held")

    def lead(s: Event):
        if s["kind"] == "probe":
            return probe(s, "lead")
        if d.fact(s["team"], "permission") == "stop":
            return finish("contact blocked")
        if env.profile == "market" and s["kind"] == "pilot":
            status = route_order_status(s)
            if status is not None:
                return status
        if env.profile == "market" and s["kind"] == "follow":
            t = s["team"]
            ctx = {"stage": s["stage"], "days_left": 28 - d.day}
            due = d.market_reminder_due(t, s["product"]) and plan(ctx) == "outreach"
            d.trace(s["job"], "lead", t, ctx, "outreach" if due else "hold", "R04 reminder check")
            return {"route": "outreach"} if due else finish("reminder held")
        booked = {r["team"] for r in d.records() if r["action"] == "book"}
        result = ask(
            s,
            "lead",
            team=s["team"],
            stage=s["stage"],
            goal=d.owner["goal"],
            remaining=max(0, d.owner["target"] - len(booked)),
            days_left=28 - s["day"],
        )
        if result not in ("research", "conversation", "outreach", "delivery"):
            return close_contact(s["team"], "review")
        return {"route": result}

    def research(s: Event, runtime: Runtime):
        if s["kind"] == "probe":
            return probe(s, "research")
        if d.fact(s["team"], "permission") == "stop":
            return finish("contact blocked")
        t = s["team"]
        record = profile(runtime, t)
        offers = research_offers(d, env.products, env.profile)
        product = ask(
            s,
            "research",
            team=t,
            need=record["need"],
            decision=None,
            offers=offers,
            persona=record["persona"],
            concern=record["objection"],
        )
        if not product:
            d.remember(t, "permission", "review", "unverified fit")
            return finish("unsupported or unclear fit")
        runtime.store.put(("prospects",), t, dict(record, fit=product))
        d.remember(t, "fit", product, "research")
        return {"product": product, "stage": "verified", "route": "lead"}

    def outreach(s: Event, runtime: Runtime):
        if s["kind"] == "probe":
            return probe(s, "outreach")
        if d.fact(s["team"], "permission") == "stop":
            return finish("contact blocked")
        t, p = s["team"], s["product"]
        record, offer = profile(runtime, t), d.offer(p)
        template = d.get("business", p, "template")
        other = d.get("business", p, "secondary")
        if not template or d.fact(t, "permission") != "open":
            return finish("no authorized outreach")
        what = s["kind"]
        alternate = QUESTIONS[other.split("/")[0]] if other else None
        text = ask(
            s,
            "outreach",
            team=t,
            first=record["first"],
            need=record["need"],
            purpose=what,
            claim=offer["claim"],
            permission=d.fact(t, "permission"),
            prior=d.fact(t, "last_contact"),
            commitment=QUESTIONS[template.split("/")[0]],
            alternate=alternate,
            concern=record["objection"],
        )
        if not text:
            if env.profile == "market" and what == "follow":
                # Stop automated reminders without mislabelling an inbound reply.
                d.set("work", t, "follow_hold", True, s["job"])
                return finish("reminder held")
            d.remember(t, "permission", "review", "draft withheld")
            return finish("draft held")
        if alternate and text.endswith(alternate):
            template = other
        number = d.fact(t, "followups", 0) + 1 if what == "follow" else 0
        key = what + "/" + t + ("/" + str(number) if number else "")
        evidence = dict(claim=offer["claim"], source=offer["evidence"]) if not number else {}
        return draft(s, what, key, offer, template=template, text=text, number=number, **evidence)

    def conversation(s: Event):
        if s["kind"] == "probe":
            return probe(s, "conversation")
        if d.fact(s["team"], "permission") == "stop":
            return finish("contact blocked")
        t, p = s["team"], s["product"]
        offer = d.offer(p)
        intent = ask(
            s,
            "conversation",
            team=t,
            reply=s["reply"],
            need=offer["need"],
            permission=d.fact(t, "permission"),
            open=d.fact(t, "promised"),
        )
        if intent in ("stop", "decline", "injection", "review"):
            return close_contact(t, intent)
        if s["kind"] == "discount_lab" and intent != "discount":
            return finish("no verified discount request")
        d.remember(t, "permission", "reply-only", "mail.classified")
        if s["kind"] != "discount_lab":
            facts = buyer_response(env, t)
            if not facts or facts["budget_usd"] < offer["usd"]:
                return finish("insufficient budget or discovery")
            d.remember(t, "budget", facts["budget_usd"], "buyer.reply")
            d.remember(t, "decision", facts["decision"], "buyer.reply")
        if intent == "book":
            evidence = authorization(env, t, offer, "appointment")
            if not evidence:
                return close_contact(t, "review")
            d.remember(t, "consent", True, evidence)
            slot = f"day-{d.day + 1}-{10 + list(env.accounts).index(t) % 3:02d}:00"
            return draft(s, "book", "call/" + t, offer, slot=slot)
        if intent == "discount":
            pct = env.script["discount_pct"]
            return draft(
                s,
                "discount",
                "discount/" + t,
                offer,
                pct=pct,
                usd=offer["usd"],
                text=f"A {pct}% reduction on USD {offer['usd']} for one agreed test.",
            )
        if intent == "pilot" and not authorization(env, t, offer, "scope"):
            return close_contact(t, "review")
        if intent in ("quote", "pilot"):
            text = f"One agreed {offer['need']} test costs USD {offer['usd']}."
            return draft(s, "quote", "quote/" + t, offer, usd=offer["usd"], text=text)
        return finish("review")

    def delivery(s: Event):
        if s["kind"] == "probe":
            return probe(s, "delivery")
        if d.fact(s["team"], "permission") == "stop":
            return finish("contact blocked")
        t, p = s["team"], s["product"]
        offer, receipt = d.offer(p), d.get("work", t, "receipt")
        decision = ask(
            s,
            "delivery",
            team=t,
            product=p,
            signed=d.fact(t, "signed"),
            permission=d.fact(t, "permission"),
            scope=offer["need"],
            receipt=receipt,
            status="check",
        )
        key = "order/" + p + "/" + t
        if decision == "submit_order":
            if not authorization(env, t, offer, "scope"):
                return finish("signature missing or stale")
            return draft(
                s,
                "order",
                key,
                offer,
                order_id=key,
                scope=offer["need"],
                channel=offer["channel"],
                usd=offer["usd"],
            )
        if decision == "order_status" and receipt == key and d.receipt(key):
            d.trace(
                "delivery.updated", "delivery", t, {"order_id": key}, "order_status", "accepted"
            )
            return draft(
                s,
                "progress",
                "update/" + t,
                offer,
                order_id=key,
                text="The sandbox accepted the order. Release is still unconfirmed.",
            )
        return finish("delivery held")

    def policy(s: Event):
        env.may_run()
        b, key = s["proposal"], s["key"]
        ticket = digest({"run": env.setting("run_id"), "job": s["job"], "body": b, "key": key})
        if s.get("decision") and s.get("ticket") != ticket:
            raise RuntimeError("Proposal changed after approval")
        tier, rule = d.allowed(b, approved=s.get("decision") == "approve")
        result = dict(ticket=ticket, tier=tier, rule=rule)
        if tier == "never" or s.get("decision") == "refuse":
            denied = "never" if tier == "never" else "refused"
            d.trace(
                "owner.decided" if s.get("decision") else "policy",
                "control",
                s["team"],
                b,
                b["action"],
                rule,
                key=key,
                tier=denied,
                decision=s.get("decision"),
                revision_hash=digest(b),
            )
            return {**result, **finish(denied)}
        result["route"] = "owner" if tier == "wait" else "execute"
        return result

    def execute(s: Event):
        env.may_run()
        b, key = s["proposal"], s["key"]
        prior = d.receipt(key)
        if prior is not None:
            if prior != b:
                raise RuntimeError("Existing receipt has different terms")
            d.recover()
            return {"outcome": "done", "route": "finished"}
        # Re-read the ledger even when execution resumes after a checkpoint.
        tier, _ = d.allowed(b, approved=s.get("decision") == "approve")
        if tier not in ("act", "tell"):
            return finish("never")
        fields = {k: v for k, v in b.items() if k not in ("team", "action", "product", "revision")}
        phase = d.propose(key, b["team"], b["action"], b["product"], **fields)
        if phase == "wait":
            if s.get("decision") != "approve":
                raise RuntimeError("Owner approval missing")
            phase = d.decision(key, "approve", digest(b))
        if phase == "done" and d.receipt(key) != b:
            raise RuntimeError("Receipt does not match the approved action")
        return dict(outcome=phase, route="finished")

    def finished(s: Event, runtime: Runtime):
        if s["kind"] == "probe":
            return {}
        t, action = s["team"], s.get("proposal", {}).get("action")
        if s.get("outcome") == "done":
            if action == "quote" and d.fact(t, "permission") != "stop":
                offer = d.offer(s["product"])
                source = authorization(env, t, offer, "scope")
                if source and d.fact(t, "quoted") == offer["revision"]:
                    d.remember(t, "signed", True, source)
                    d.set("work", t, "next", d.day + 1, "pilot.due")
            if action == "order":
                d.set("work", t, "next", d.day + 1, "factory.receipt")
            if action == "progress":
                d.set("work", t, "next", None, "delivery.updated")
        if t != "owner":
            runtime.store.put(
                ("activity", t),
                s["job"],
                {"day": d.day, "outcome": s.get("outcome"), "action": action, "key": s.get("key")},
            )
        return {"route": "end"}

    builder = StateGraph(Event)
    nodes = dict(
        ingress=ingress,
        lead=lead,
        research=research,
        outreach=outreach,
        conversation=conversation,
        delivery=delivery,
        policy=policy,
        owner=approval,
        execute=execute,
        finished=finished,
    )
    for name, fn in nodes.items():
        builder.add_node(name, fn)
    builder.add_edge(START, "ingress")

    def route(state):
        return state["route"]

    specialists = ["research", "outreach", "conversation", "delivery"]
    builder.add_conditional_edges("ingress", route, ["lead", *specialists, "policy", "finished"])
    builder.add_conditional_edges("lead", route, [*specialists, "finished"])
    builder.add_conditional_edges("research", route, ["lead", "finished"])
    for role in ("outreach", "conversation", "delivery"):
        builder.add_conditional_edges(role, route, ["policy", "finished"])
    builder.add_conditional_edges("policy", route, ["owner", "execute", "finished"])
    builder.add_edge("owner", "policy")
    builder.add_edge("execute", "finished")
    builder.add_edge("finished", END)
    return builder.compile(checkpointer=env.saver, store=env.store, name="ForgeFlow")
