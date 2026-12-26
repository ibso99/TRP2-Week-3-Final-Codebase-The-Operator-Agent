# Sim Hours operator

This worker communicates with a separate simulated world. It can perform real writes inside a run. For offline review, follow the [repository instructions](../README.md) and do not start a listener.

## Local verification

The source here includes the market update. No external installer is required. From the project root, use a terminal with private tracing disabled.

```bash
export FORGEFLOW_TRACING=false
bash check.sh
.venv/bin/python tools/forgeflow_preflight.py
```

To repeat just the new cases, use `.venv/bin/python -m unittest -v tests.test_platform_revision tests.test_market_recovery tests.test_market_responses tests.test_reconnect`. The tests use synthetic data, fake service responses and no graded attempts. The full project check also rebuilds local evidence in a temporary directory. Keep .env, .runtime, recordings and keys private.

Only for an authorized session, with Ollama running and any previous listener stopped, use `caffeinate -i .venv/bin/python -m forge.operator`. Enter the Relay key privately. Verify the Market Week banner and Connected before starting a run in Sim Hours. Keep exactly one listener running through closure. A Relay acknowledgement means the endpoint recorded the event. A tool receipt is the evidence of a completed action.

## What to watch

- The Relay retries connection failures with a delay from half a second to four seconds. After recovery it checks for queued work, wakes a waiting worker and reuses cached replies. Detection and network setup take additional time. Reconnect the network immediately if the connection drops. Keep the process open while it retries. A long outage can still exceed the server deadline. If the process actually exits, restart the same endpoint in the same directory. Resuming queued work after process loss requires Sim Hours to reattach the active run session.
- An opt-out takes priority, stays blocked during CRM outages and survives restart. A genuine question from another person in the same company gets a reply only on their own verified direct channel. The directory must expose a unique, eligible route. The operator sends no guessed addresses.
- A transient CRM failure leaves the event queued. On retry the same action uses the same key. A business rejection of an order goes to the owner for reconciliation. There is no automatic retry with a new key.
- Each confirmed CRM transition has a durable marker. A second explanation for the same stage stays in the local ledger. Re-entry after an intervening stage is distinct. This assumes one worker and does not migrate handoffs recorded before this marker existed.
- Owner discovery questions run concurrently. The operator reads owner-brief again on a change, retains the trusted Product A price across restarts and uses the simulated day for scheduled updates. The day clock uses elapsed virtual days since the session origin and any later explicit day on a tick or owner update. An ambiguous change blocks automatic commercial decisions for review. Product B and quarterly pricing require review. Owner-published list prices are treated as authority to answer an ordinary price inquiry. Discount requests require separate written approval and always go to the owner.
- An explicit pilot request with a valid week can trigger one scoped approval request when Finance identifies #owner-approvals. A price inquiry accompanying the order can receive the current list price separately. An approval event or tick triggers a queue read. A buyer's claim or webhook flag alone never grants authority. A price change invalidates an older proposal when the change takes effect. Refused or unverified tickets and superseded proposals are retired. Replaying a request cannot reopen a retired ticket. A new inquiry can receive current terms. A missing approval channel, refusal or insufficient evidence leaves a specific CRM handoff. The operator never promises delivery based on an order request.

## Limits of the evidence

The recorded practice queue provided a pending decision and a refusal. The positive approval path uses a synthetic fixture. An automatic order needs the matching request details and amount, an explicit owner decision and confirmation of signed scope, approved price and buyer acceptance. The positive test uses approved_by or decided_by plus signed, price_approved and buyer_accepted. Those proof fields have not been confirmed in the live market. A decision without them stays with the owner. Confirmation also requires an order receipt with a matching order ID. See the [debrief review](READINESS.md) for the observed failures. An approval request does not establish a completed order.
