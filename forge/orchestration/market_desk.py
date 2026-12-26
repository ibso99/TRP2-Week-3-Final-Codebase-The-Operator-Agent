"""One current prospect view across graph jobs, plus Market reminder checks."""

from forge.desk import Desk


class GraphDesk(Desk):
    """The ledger owns mutable facts. The graph store owns directory attributes and grants."""

    market_trial = False

    def attach_store(self, store):
        """Finish interrupted erasure and retire duplicated fields from older sessions."""
        self.store = store
        for (team,) in self.db.execute(
            """SELECT ref FROM facts WHERE scope='prospect' AND field='permission'
               AND origin='forget' AND replaced IS NULL"""
        ):
            self._clear_shared(team)
        # Finish reading before writing. Updates reorder the store's paginated results.
        profiles = []
        while page := store.search(("prospects",), limit=64, offset=len(profiles)):
            profiles.extend(page)
        for item in profiles:
            if item.namespace == ("prospects",):
                fields = self._directory_fields(item.key, item.value)
                if fields != item.value:
                    store.put(item.namespace, item.key, fields)

    def _directory_fields(self, team, public):
        fields = {k: public[k] for k in ("need", "persona", "objection") if k in public}
        if self.get("work", team, "open_question") is not None:
            fields.pop("objection", None)
        return fields

    def save_profile(self, team, public):
        """Keep mutable facts out of the directory and prevent replay after forgetting."""
        if not self.forgotten(team):
            self.store.put(("prospects",), team, self._directory_fields(team, public))

    def profile(self, team):
        """Join the authorized directory fields to the latest ledger values for one team."""
        current = self.compact(team)
        if self.forgotten(team):
            return current["prospect"]
        item = self.store.get(("prospects",), team)
        public = item.value if item else {}
        result = {k: public[k] for k in ("need", "persona", "objection") if k in public}
        if "open_question" in current["work"]:
            result["objection"] = current["work"]["open_question"] or ""
        return {**result, **current["prospect"]}

    def _clear_shared(self, team):
        self.store.delete(("prospects",), team)
        for scope in ("authorizations", "activity"):
            namespace = (scope, team)
            while items := self.store.search(namespace, limit=64):
                for item in items:
                    self.store.delete(item.namespace, item.key)

    def forget(self, team):
        # The committed stop doubles as durable cleanup intent across the two databases.
        super().forget(team)
        self._clear_shared(team)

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
