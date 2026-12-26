# Working agreements for ForgeFlow

## Boundaries

A specialist may recommend an action, abstain or return a draft. Each receives only its registered fields. The graph carries job identifiers and typed state between nodes. The desk validates permission, authorization, pricing, product evidence and the receiving key. A language model cannot approve an operation.

Use the graph CLI for new experiments. The older direct model runner and the rule-only exercise are controls. Keep private fixture variables in the simulator. The graph sees public directory data, replies and separately verifiable authorization records. Separate approval decisions from the untrusted text being classified.

## Change cycle

1. Write a failing test for one concrete incident or new requirement. Capture the initial result and cite its run name.
2. Edit the smallest responsible module. Change a prompt version when changing instructions. Keep test labels, fixtures and roles fixed for paired trials. Make new cases a separate suite.
3. Use `.venv/bin/python -m ruff format forge tests` and `bash check.sh`. Review any difference in the eleven baseline artifacts. Keep historical evidence intact.
4. For model changes, run `bash evaluate.sh` with a fresh name. Report raw and guarded errors separately. Do not count replayed decisions as new inferences.
5. Rehearse interruption, recovery and changed permissions for actions with side effects. Exercise the real receiver separately before claiming any live guarantee.
6. Record the exact commit, input version, model digest, run name, observed outcome, residual failure and supporting trace. Never publish credentials, raw inboxes, private prompts or run databases.

## Design references

- [LangChain multi-agent systems](https://docs.langchain.com/oss/python/langchain/multi-agent) explains the choice of role-specific context. Compare the registered fields in `registry/agents.json` to the selection in `forge/agents/team.py`.
- [LangChain structured output](https://docs.langchain.com/oss/python/langchain/structured-output) and [ChatOllama](https://docs.langchain.com/oss/python/integrations/chat/ollama) inform the local adapter. ForgeFlow binds the provider’s JSON schema and validates the result independently before it enters policy.
- [LangGraph application structure](https://docs.langchain.com/oss/python/langgraph/application-structure) informs the separation of graph construction, dependencies, tools and state. This project runs as a local CLI with SQLite. It has no LangGraph deployment configuration.
- [LangGraph persistence](https://docs.langchain.com/oss/python/langgraph/persistence) and [interrupts](https://docs.langchain.com/oss/python/langgraph/interrupts) cover thread identity, cross-thread memory and safe re-entry. The approval node can replay without sending anything. The execution node checks the receipt first.
- [LangSmith evaluation concepts](https://docs.langchain.com/langsmith/evaluation-concepts) and the [Python evaluate reference](https://reference.langchain.com/python/langsmith/evaluation/_runner/evaluate) describe datasets, scorers and local evaluation. The local evaluator supplies row identifiers and expected decisions to the SDK. It sets `upload_runs=False`, disables tracing and blocks SDK transport in the offline evaluator.
- [LangSmith data controls](https://docs.langchain.com/langsmith/mask-inputs-outputs) describe options for filtering sensitive data. Hosted tracing is opt-in through FORGEFLOW_TRACING and LANGSMITH_API_KEY. Keep it off for private sessions. The evaluation SDK runs locally.
