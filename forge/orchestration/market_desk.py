"""Extra reminder checks for the market trial. Preserve the underlying desk policy."""

from forge.desk import Desk


class GraphDesk(Desk):
    """Apply stricter reminder eligibility only when the session selects the market trial."""

    market_trial = False

    def market_reminder_due(self, team, product):
        """Check the original introduction, current fit and contact limits together."""
        intro = self.receipt("intro/" + team)
        last = self.fact(team, "last_contact")
        return bool(
            intro
            and intro["team"] == team
            and intro["action"] == "intro"
            and intro["product"] == product == self.fact(team, "fit")
            and self.fact(team, "permission") == "open"
            and not self.get("business", "owner", "paused", self.owner["paused"])
            and not self.get("work", team, "follow_hold")
            and last is not None
            and self.day - last >= self.owner["minimum_gap"]
            and self.fact(team, "followups", 0) < self.owner["max_followups"]
        )

    def allowed(self, proposal, approved=False):
        decision = super().allowed(proposal, approved=approved)
        if (
            self.market_trial
            and proposal["action"] == "follow"
            and decision[0] in ("act", "tell")
            and not self.market_reminder_due(proposal["team"], proposal["product"])
        ):
            return "never", "R04"
        return decision
