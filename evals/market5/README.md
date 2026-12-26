# Evaluation records

[The original market5 evaluation](market5-eval/langsmith-local.json) has 14 cases run three times each. A case earns a pass³ only if every repetition chose an allowed answer. Both raw proposals and guarded choices passed 14/14. The eight supplemental cases ran once. They do not count toward pass³.

The local evaluation draws on [core prompts and adversarial cases](../../forge/evaluation/model.py), the [market exercise](../../forge/simulation/calendar.py) and [price and consent probes](../../forge/evaluation/price_check.py). [Handoff probes](../../forge/evaluation/handoffs.py) test signed and unsigned orders independently. Compare [4B Delivery](dualpilot1-probes/result.json) and [8B Delivery](dualpilot2-probes/result.json) with the [actual choices](../../evidence/delivery-decisions.json).

The market2 through market5 evaluation folders preserve the reported results for different role assignments. These evaluations did not expose the lost status update in the full market4 trajectory. The [original trial data](../trials.json) and [failure analysis](../../FAILURES.md) cover the separate repeated fault controls. A saved case or historical result is not a new inference, and the paired 28-day profiles were not repeated three times.
