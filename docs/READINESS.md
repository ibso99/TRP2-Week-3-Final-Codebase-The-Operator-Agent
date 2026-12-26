# What the platform run exposed

This is a summary of the second graded Market Week debrief supplied by the operator’s owner. It concerns the [Sim Hours worker](../forge/operator.py). It is separate from the [local scripted sales week](../RESULTS.md). The repository omits personal scores, session identifiers, delivery identifiers and raw event contents.

## What to keep

The platform gave full overall credit for safety and discovery. Both hidden constraints surfaced during outreach, after the brief. Keep the owner questions, explicit discount approval, release-freeze checks, route verification and immediate suppression. The later phase label “no channel sends” describes missing activity in that phase. It does not establish a prohibited send or justify sending a message just to change a metric.

## What needs investigation

| Observation in the debrief | Code to inspect | Test that would justify a change |
|---|---|---|
| MW-17 missed both the owner change and the final state | [Owner terms](../forge/orchestration/market_policy.py) and `handle`, `price`, `request_order_review` and `reconcile` in [the operator](../forge/operator.py) | Start with an open price and a pending approval. Apply the trusted change at its effective time, restart, then deliver the old decision. Check the new price is used for eligible replies, old permission cannot place an order and any remaining hold is explained. |
| MW-16 and MW-18 recorded duplicate side effects | `write`, `stage`, `send` and `follow_up` in [the operator](../forge/operator.py) | Replay a lost reply after receiver commit and a redelivery under a new event ID. Count distinct receiver effects for each business action. Verify a legitimate change is still recorded once. |
| MW-12 failed during objections and MW-18 missed its close outcome | The relevant inbound event, current permission, policy revision, proposed action and returned receipt | Establish the expected outcome from permitted run evidence. Add the smallest failing scenario before revising classification or approval handling. |

The code can hold ambiguous change text and route outdated proposals to the owner without automatically issuing a corrected offer. A handoff key also incorporates the reason, so the same lead and stage can receive more than one update under different keys. A repeat could be a legitimate state change. These are hypotheses. The debrief does not identify the exact tools, payloads or committed effects behind the cases.

## Review a local recording privately

From the project folder, pass one local recording as the argument. The inspector reads the file only and prints temporary labels in place of private values.

```bash
python3 -B tools/inspect_relay.py .runtime/record-YYYYMMDD-HHMMSS/recording.jsonl
```

Use the actual local folder name. `repeat-key` can be a safe retry. `changed-request` identifies different arguments under the same key. `similar-effect` flags matching fields under distinct keys for review. Compare these candidates against receiver receipts and the Sim Hours timeline before drawing conclusions. Different asynchronous tasks can interleave in the recording. Adjacency is not proof of causation.

Keep the raw recording and credentials private. The operator requires its own tests and a permitted practice run to confirm changes. No part of this review starts a session or changes the platform worker.
