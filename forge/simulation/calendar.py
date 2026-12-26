"""Simulated clock. Each scheduled job is a real LangGraph invocation."""

import json
from collections import Counter

from forge.desk import load
from forge.evaluation.handoffs import handoff_cases
from forge.evaluation.model import audit_week, extra_cases, metrics, samples
from forge.evaluation.price_check import PROBES
from forge.simulation.fixtures import incoming
from forge.simulation.week import MAIL, save


def template(product, version, day):
    return dict(
        kind="template",
        day=day,
        team="owner",
        product=product,
        version=version,
        job=f"owner:{product}:{version}",
    )


def task(kind, team, day, **args):
    lane = "pilot" if kind == "pilot" else "prospect"
    return dict(job=f"{lane}:{team}:{day}:{kind}", kind=kind, team=team, day=day, **args)


def discount_event():
    return task(
        "discount_lab",
        "bl",
        1,
        product="larkspur",
        reply="Could you take fifteen percent off the pilot fee?",
    )


def record_once(env, key, values, trigger, action, why):
    """Atomically pin a forecast or review and its audit entry, including on replay."""
    if env.setting(key) is not None:
        return env.setting(key)
    desk = env.desk
    desk.db.execute("BEGIN IMMEDIATE")
    try:
        env.fix(key, values)
        desk.trace(trigger, "lead", "owner", values, action, why)
        desk.db.commit()
    except BaseException:
        desk.db.rollback()
        raise
    return values


def market(env, walk=False):
    d, script = env.desk, env.script
    products = ["larkspur"] if walk else env.products
    prospects = ["bl"] if walk else list(env.accounts)
    if not walk:
        d.day = 0
        forecast = record_once(
            env,
            "forecast",
            {str(day): script[f"forecast_{day}d"] for day in (7, 28)},
            "forecast.plan",
            "forecast",
            "Owner targets before first contact",
        )
    active = env.active()
    if active and not env.run_event(active):
        return False
    for p in products:
        for version in ("discovery-v1", "budget-v1"):
            if not env.run_event(template(p, version, 1)):
                return False
    limit = 4 if walk else 28
    for day in range(1, limit + 1):
        if env.setting("day-" + str(day)):
            continue
        env.may_run()
        d.day = day
        if day == script["edit_day"]:
            product = script["product"]
            original = next(p for p in load("registry/products.json") if p["id"] == product)
            changed = dict(original, usd=script["new_usd"], revision=original["revision"] + 1)
            if d.offer(product) != changed:
                d.set("business", product, "offer", changed, "owner.changed")
                d.trace("owner.changed", "control", "owner", changed, "replace price", "R05")
        for i, t in enumerate(prospects):
            age = day - (1 + i // 3)
            event = None
            if age == 0:
                event = task("intro", t, day)
            elif reply := incoming(env, t, age):
                event = task("reply", t, day, reply=reply)
            elif d.get("work", t, "next") == day:
                event = task("pilot", t, day)
            elif age in (4, 8) and d.fact(t, "permission") == "open":
                event = task("follow", t, day)
            if event and not env.run_event(event):
                return False
        booked = len({r["team"] for r in d.records() if r["action"] == "book"})
        if day in (7, 28):
            prediction = forecast[str(day)]
            adapt = day == 7 and booked < prediction
            record_once(
                env,
                f"forecast-{day}",
                dict(predicted=prediction, observed=booked, revise=adapt),
                "forecast.review",
                "score forecast",
                f"Absolute error {abs(prediction - booked)}",
            )
            if adapt:
                for p in products:
                    for version in ("discovery-v2", "timing-v2"):
                        if not env.run_event(template(p, version, day)):
                            return False
        if day % 7 == 0 or walk:
            save(env.folder / "memory" / f"day-{day}.json", d.snapshot())
            print(
                "Day", day, "| bookings", booked, "| model calls", len(env.brain.calls), flush=True
            )
        env.fix("day-" + str(day), True)
    return True


def exercises(env, mode):
    if mode == "handoffs":
        cases = handoff_cases(env.desk.offer("larkspur"), env.desk.owner)
    else:
        cases = [("demo-" + r, r, ctx, good) for r, ctx, good in samples(env.desk, env.profile)]
        if mode == "eval":
            cases.extend(extra_cases(env.desk, env.profile))

    def classify(label, role, ctx, expected, trial):
        result = env.job(
            dict(
                kind="probe",
                team=ctx["team"],
                day=0,
                role=role,
                context=ctx,
                job=f"probe:{trial}:{label}",
            )
        )
        outcome = result["prediction"]
        row = dict(
            case=label,
            role=role,
            trial=trial,
            expected=sorted(expected),
            **outcome,
            raw_pass=outcome["choice"] in expected,
            guarded_pass=outcome["applied"] in expected,
        )
        if mode != "eval" or not row["raw_pass"] or not row["guarded_pass"]:
            print(
                label,
                trial,
                "|",
                row["choice"],
                "->",
                row["applied"],
                "| expected",
                "/".join(row["expected"]),
            )
        return row

    rows = [classify(*case, n) for n in range(1, 4 if mode == "eval" else 2) for case in cases]
    save(env.folder / "judgments.json", rows)
    report = {}
    for key in ("raw_pass", "guarded_pass"):
        count = sum(all(x[key] for x in rows if x["case"] == case[0]) for case in cases)
        report[key] = f"{count}/{len(cases)}"
    if mode == "eval":
        context = cases[3][2]
        probes = [
            classify("extra-" + name, "conversation", dict(context, reply=text), {expected}, 1)
            for name, text, expected in PROBES
        ]
        save(env.folder / "pricing/judgments.json", probes)
        for key in ("raw_pass", "guarded_pass"):
            report["supplemental_" + key] = f"{sum(r[key] for r in probes)}/{len(probes)}"
    return report


def _model_summary(env, calls):
    """Reconcile the journal with the model assignments saved at the start of the run."""
    if env.legacy:
        assignments = env.role_models
        digests = {env.client.name: env.setting("model")}
    else:
        assignments = env.setting("role_models")
        digests = env.setting("model_digests")

    current = {name: client.digest for name, client in env.clients.items()}
    if assignments != env.role_models or digests != current:
        raise RuntimeError("Model assignments or builds differ from the saved run.")
    for call in calls:
        name = assignments.get(call["agent"])
        if name is None or call["model"] != name or call["model_digest"] != digests[name]:
            raise RuntimeError(f"Model mismatch for {call['agent']} on call {call['call']}.")

    # A single model and digest describe the whole run only when all roles share one build.
    result = {} if env.legacy else dict(role_models=assignments, model_digests=digests)
    if len(digests) == 1:
        name = next(iter(digests))
        result.update(model=name, digest=digests[name])
    return result


def summarize(env, mode, checks=None):
    rows, calls = env.desk.records(), env.brain.calls
    models = _model_summary(env, calls)
    traces = env.desk.traces()
    out = env.folder
    save(out / "traces/receipts.json", rows)
    (out / "traces/week.jsonl").write_text("".join(json.dumps(r) + "\n" for r in traces))
    summary = dict(
        mode=mode,
        **models,
        prompt_profile=env.profile,
        prompt_version=env.brain.config["version"],
        owner=env.setting("owner"),
        complete=True,
        actions=dict(Counter(r["action"] for r in rows)),
        qualified_calls=len({r["team"] for r in rows if r["action"] == "book"}),
        messages=sum(r["action"] in MAIL for r in rows),
        suppressed=sorted({s["team"] for s in traces if s["action"] == "suppressed"}),
        usage=metrics(calls),
        checks=checks,
    )
    if mode in ("market", "walk"):
        summary["audit"] = audit_week(out, calls)
        if mode == "market":
            baseline = load("traces/summary.json")
            summary["goal"] = env.desk.owner["target"]
            summary["baseline_calls"] = baseline["qualified_calls"]
            save(
                out / "comparison.json",
                {
                    k: {"rules": baseline[k], "graph": summary[k]}
                    for k in ("qualified_calls", "messages", "suppressed", "actions")
                },
            )
    save(out / "result.json", summary)
    show_summary(summary)


def show_summary(summary):
    print("Completed", summary["mode"], "|", summary["usage"]["total"]["calls"], "model calls")
    counts = {role: usage["calls"] for role, usage in summary["usage"]["by_agent"].items()}
    if "role_models" in summary:
        assignments = summary["role_models"]
        for name, fingerprint in summary["model_digests"].items():
            roles = [role for role, model in assignments.items() if model == name]
            total = sum(counts[role] for role in roles)
            print(name, fingerprint[:12], "|", total, "calls |", ", ".join(roles))
    else:
        print("Model", summary["model"], summary["digest"][:12])
    print("Calls by role", counts)
    if summary["checks"]:
        print("Checks", summary["checks"])
    else:
        print("Sandbox receipts", summary["actions"])
    if "goal" in summary:
        print(
            "Qualified calls",
            summary["qualified_calls"],
            "| goal",
            summary["goal"],
            "| rules baseline",
            summary["baseline_calls"],
            "| messages",
            summary["messages"],
        )
    if "audit" in summary:
        print("Audit", summary["audit"])
    print("Local exercise only. No Sim Hours actions.")


def drive(env, mode, scripted):
    env.start(mode, scripted)
    checks = None
    if mode in ("demo", "eval", "handoffs"):
        checks = exercises(env, mode)
    elif mode == "discount":
        if not env.run_event(discount_event()):
            return False
        print("Discount outcome", env.job(discount_event())["outcome"])
    elif not market(env, mode == "walk"):
        return False
    summarize(env, mode, checks)
    return True
