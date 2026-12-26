"""LangChain model adapter. The only model endpoint is local Ollama."""

import os
from time import monotonic

import httpx
from jsonschema import Draft202012Validator

from forge import tracing
from forge.agents.ollama import LocalModel, ModelError, strict_json
from forge.desk import encode

# No external tracing, cloud credentials or alternate model hosts in this sandbox.
for flag in ("LANGSMITH_TRACING", "LANGCHAIN_TRACING_V2", "LANGCHAIN_TRACING"):
    os.environ[flag] = "false"
os.environ.pop("OLLAMA_API_KEY", None)

from langchain.chat_models import init_chat_model  # noqa: E402
from langchain_core.prompts import ChatPromptTemplate  # noqa: E402
from langsmith import tracing_context  # noqa: E402


class ChainModel(LocalModel):
    """Keep the Phase 2 inventory check. Run every inference through a LangChain runnable."""

    def __init__(self, name, transport=None, *, timeout_seconds=120):
        super().__init__(name, transport, timeout_seconds=timeout_seconds)
        options = dict(
            timeout=httpx.Timeout(timeout_seconds, connect=4),
            trust_env=False,
            follow_redirects=False,
        )
        if transport is not None:
            options["transport"] = transport
        self.chat = init_chat_model(
            name,
            model_provider="ollama",
            base_url="http://127.0.0.1:11434",
            temperature=0,
            reasoning=False,
            num_ctx=4096,
            num_predict=160,
            keep_alive="10m",
            client_kwargs=options,
        )
        self.prompt = ChatPromptTemplate.from_messages(
            [("system", "{instructions}"), ("human", "{account_data}")]
        )

    def infer(self, messages, schema):
        if not self.digest:
            raise ModelError("Check the Ollama installation first.")
        # Substitution treats braces in customer data as literal text.
        values = dict(instructions=messages[0]["content"], account_data=messages[1]["content"])
        chain = self.prompt | self.chat.bind(format=schema, stream=False)
        start = monotonic()
        try:
            with tracing_context(enabled=tracing.enabled()):
                reply = chain.invoke(values)
        except Exception as exc:
            raise ModelError(
                "Local ChatOllama request failed ("
                + type(exc).__name__
                + "). Check Ollama and resume this run."
            ) from exc
        elapsed = round((monotonic() - start) * 1000)
        meta = reply.response_metadata
        if (
            reply.tool_calls
            or reply.invalid_tool_calls
            or not isinstance(reply.content, str)
            or len(reply.content) > 8192
            or meta.get("done") is not True
            or meta.get("model") != self.name
            or meta.get("done_reason") not in (None, "stop")
        ):
            raise ModelError("Unexpected or incomplete Ollama reply. No action taken.")
        doc = strict_json(reply.content)
        if not Draft202012Validator(schema).is_valid(doc):
            raise ModelError("Response violated the role schema. No action taken.")
        inp, out = meta.get("prompt_eval_count"), meta.get("eval_count")
        if type(inp) is not int or type(out) is not int or inp < 0 or out < 1:
            raise ModelError("Missing token usage.")
        return doc, dict(
            input_tokens=inp,
            output_tokens=out,
            elapsed_ms=elapsed,
            prompt_and_schema_bytes=len(encode([messages, schema]).encode()),
            adapter="langchain.chat_models/ollama",
        )

    def close(self):
        super().close()
        self.chat._client._client.close()
