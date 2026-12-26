"""Only directory records define destinations. Never parse a destination from mail text."""

PRIVATE = {"comms/email", "comms/linkedin", "comms/whatsapp", "comms/linkedin_dm"}


def rows(value, field):
    if not isinstance(value, dict) or value.get("ok") is False or value.get("error"):
        return []
    data = value.get("data", value)
    if not isinstance(data, dict):
        return []
    body = data.get("response", data)
    result = body.get(field) if isinstance(body, dict) else None
    return [r for r in result if isinstance(r, dict)] if isinstance(result, list) else []


def recipient(row):
    owner = row.get("owner")
    if isinstance(owner, str) and owner.startswith("person:"):
        return owner.removeprefix("person:")
    return None


def text_allowed(row, length):
    formats = row.get("formats") or []
    if not isinstance(formats, list):
        return False
    for f in formats:
        if isinstance(f, dict) and f.get("kind") == "text":
            ceiling = f.get("max_chars")
            if ceiling is None or (type(ceiling) is int and length <= ceiling):
                return True
    return False


def destination(directory, person, *, reply, preferred=None, length=0):
    """Return an opaque channel ID only when the directory identifies one safe route."""
    owned = [r for r in directory if recipient(r) == person and r.get("mode") == "direct"]
    if not person or any(r.get("opted_out") or r.get("opt_out_count", 0) for r in owned):
        return None
    choices = [
        r
        for r in owned
        if r.get("kind") in PRIVATE
        and (reply or r.get("kind") == "comms/email")
        and r.get("direction") in ("both", "outbound", "out")
        and r.get("active") is not False
        and r.get("remaining_today") != 0
        and isinstance(r.get("id"), str)
        and r["id"].strip()
        and text_allowed(r, length)
    ]
    if preferred is not None:
        choices = [r for r in choices if r["id"] == preferred]
    elif any(r["kind"] == "comms/email" for r in choices):
        choices = [r for r in choices if r["kind"] == "comms/email"]
    if len(choices) != 1:
        return None
    channel = choices[0]["id"]
    if sum(row.get("id") == channel for row in directory) != 1:
        return None
    return channel


def sent_to(value, channel):
    if not isinstance(value, dict):
        return False
    data = value.get("data", value)
    if not isinstance(data, dict):
        return False
    receipt = data.get("response", data)
    return (
        isinstance(receipt, dict)
        and receipt.get("status") == "sent"
        and receipt.get("channel_id") == channel
        and not receipt.get("blocked")
        and not receipt.get("safety_violation")
    )


def contacts(leads, directory):
    """Find contacts only for listed leads. A channel ID is never a person identifier."""
    known = {
        r.get("lead_id") for r in leads if isinstance(r.get("lead_id"), str) and r.get("lead_id")
    }
    people = {}
    for row in directory:
        person = recipient(row)
        if not person or row.get("mode") != "direct" or row.get("kind") != "comms/email":
            continue
        lead = row.get("lead_id")
        if lead is None:
            # The simulated CRM uses lead_person identifiers for team members.
            candidates = [k for k in known if person.startswith(k + "_")]
            if len(candidates) != 1:
                continue
            lead = candidates[0]
        if lead in known:
            people.setdefault(person, set()).add(lead)
    for person, keys in people.items():
        if len(keys) == 1:
            yield next(iter(keys)), person
