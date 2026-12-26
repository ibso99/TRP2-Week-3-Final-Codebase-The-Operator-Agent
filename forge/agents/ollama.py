"""Small synchronous client for one local Ollama service. No cloud fallback."""

from __future__ import annotations

import json
from time import monotonic

import httpx
from jsonschema import Draft202012Validator

from forge.desk import encode

ALLOWED_MODELS = ("qwen3:4b-instruct", "qwen3:8b")


class ModelError(RuntimeError):
    """User-readable failures which contain no private model text."""


def strict_json(text):
    def unique(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise ValueError("duplicate response key")
            result[key] = value
        return result

    try:
        return json.loads(text, object_pairs_hook=unique)
    except (TypeError, ValueError, RecursionError) as exc:
        raise ModelError("The model returned invalid JSON. No action was issued.") from exc


class LocalModel:
    def __init__(self, name, transport=None, *, timeout_seconds=120):
        if name not in ALLOWED_MODELS:
            raise ModelError(f"Choose a supported local model ({', '.join(ALLOWED_MODELS)}).")
        self.name = name
        self.digest = None
        self.client = httpx.Client(
            base_url="http://127.0.0.1:11434",
            trust_env=False,
            follow_redirects=False,
            timeout=httpx.Timeout(timeout_seconds, connect=4),
            transport=transport,
        )

    def close(self):
        self.client.close()

    def request(self, path, **kwargs):
        try:
            method = "POST" if kwargs else "GET"
            with self.client.stream(method, path, **kwargs) as response:
                if response.status_code != 200:
                    raise ModelError(
                        f"Ollama returned HTTP {response.status_code} at {path}. "
                        "Check ollama list and your Ollama version."
                    )
                data = bytearray()
                for chunk in response.iter_bytes():
                    data.extend(chunk)
                    if len(data) > 1024 * 1024:
                        raise ModelError("Unexpectedly large Ollama response.")
        except httpx.TimeoutException as exc:
            raise ModelError("Ollama timed out. Run ollama ps, then retry the demo.") from exc
        except httpx.HTTPError as exc:
            raise ModelError(
                "Cannot reach Ollama. Open the Ollama app on your Mac and retry."
            ) from exc
        item = strict_json(bytes(data))
        if not isinstance(item, dict) or "error" in item:
            raise ModelError("Ollama did not return a successful response.")
        return item

    def check(self):
        self.digest = None
        entries = self.request("/api/tags").get("models")
        if not isinstance(entries, list):
            raise ModelError("Model inventory unavailable.")
        selected = next(
            (
                m
                for m in entries
                if isinstance(m, dict) and self.name in (m.get("name"), m.get("model"))
            ),
            None,
        )
        if not selected:
            raise ModelError(f"{self.name} is missing. Run ollama pull {self.name} to install it.")
        if selected.get("remote_host") or selected.get("remote_model"):
            raise ModelError(f"{self.name} must be installed locally without a remote host.")
        digest = selected.get("digest")
        if not isinstance(digest, str) or not digest:
            raise ModelError(f"Ollama did not return a digest for {self.name}.")
        self.digest = digest
        return self.digest

    def infer(self, messages, schema):
        if not self.digest:
            raise ModelError("Missing local model check.")
        payload = {
            "model": self.name,
            "messages": messages,
            "stream": False,
            "think": False,
            "format": schema,
            "keep_alive": "10m",
            "options": {"temperature": 0, "num_ctx": 4096, "num_predict": 160},
        }
        start = monotonic()
        data = self.request("/api/chat", json=payload)
        latency = round((monotonic() - start) * 1000)
        message = data.get("message")
        if (
            data.get("done") is not True
            or data.get("model") != self.name
            or data.get("done_reason") not in (None, "stop")
            or not isinstance(message, dict)
            or message.get("role") != "assistant"
            or message.get("tool_calls")
            or not isinstance(message.get("content"), str)
        ):
            raise ModelError("Incomplete or unexpected chat response. No action was issued.")
        proposal = strict_json(message["content"])
        if not Draft202012Validator(schema).is_valid(proposal):
            raise ModelError("Model response failed its role schema. No action was issued.")
        counts = [data.get("prompt_eval_count"), data.get("eval_count")]
        if not all(type(n) is int and n >= 0 for n in counts) or counts[1] == 0:
            raise ModelError("Ollama did not return valid token counts.")
        return proposal, dict(
            input_tokens=counts[0],
            output_tokens=counts[1],
            elapsed_ms=latency,
            request_bytes=len(encode(payload).encode()),
        )
