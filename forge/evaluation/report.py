"""Generate offer and rules from the same entries used in the sandbox."""

from forge.desk import ROOT, registry


def generate(folder):
    config = registry()
    offers = [
        "# ForgeFlow pilot offers",
        "",
        "Opening terms for a fictional sales exercise. Each quote and order needs separate review. The owner script changes the returns price on day 8.",
        "",
    ]
    for p in config["products"]:
        offers.extend(
            [
                f"## {p['name']}",
                "",
                p["for_whom"] + ".",
                "",
                f"[{p['claim']}]({p['evidence']})",
                "",
                f"USD {p['usd']} for one accepted test. Route through {p['channel']} using `{p['id']}`.",
                "",
                p["limit"],
                "",
            ]
        )
    rules = [
        "# Owner rules",
        "",
        "Each row carries its owner and scope from the interim world. Local coverage and exceptions are documented in CLAIMS.md.",
        "",
        "| ID | Owner | Scope | Rule |",
        "|---|---|---|---|",
    ]
    for r in config["owner"]["rules"]:
        rules.append("| " + " | ".join([r["id"], r["owner"], r["scope"], r["description"]]) + " |")
    for name, lines in [("OFFER", offers), ("RULES", rules)]:
        (folder / (name + ".md")).write_text("\n".join(lines) + "\n", encoding="utf8")


if __name__ == "__main__":
    generate(ROOT)
