"""Model providers for the import. All return JSON text plus token usage.

* :class:`GeminiProvider`: Gemini API, structured output (responseJsonSchema), image input.
* :class:`OpenAICompatibleProvider`: anything speaking the OpenAI chat API: OpenAI itself, or a
  local model through Ollama, vLLM or LM Studio (zero cost per call, data stays on the machine).
* :class:`ReplayProvider`: serves recorded answers keyed by a hash of the input. Used by the public
  demo and by CI, so neither needs an API key or spends a token.
"""

from __future__ import annotations

import base64
import hashlib
import json
import time
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol

import httpx

from studyflow.ai.images import CleanImage


class ProviderError(RuntimeError):
    """A failure with a message that is safe to show to the user."""

    def __init__(self, message: str, *, retryable: bool = False, status: int = 502) -> None:
        super().__init__(message)
        self.retryable = retryable
        self.status = status


@dataclass(frozen=True, slots=True)
class ProviderResult:
    text: str
    model: str
    input_tokens: int
    output_tokens: int
    latency_ms: int


class ExtractionProvider(Protocol):
    name: str
    model: str

    def complete(
        self,
        *,
        system: str,
        prompt: str,
        images: Sequence[CleanImage],
        text: str | None,
        schema: dict[str, Any],
    ) -> ProviderResult: ...


def input_fingerprint(prompt_version: str, images: Sequence[CleanImage], text: str | None) -> str:
    """Stable key for an import input (used by replay recordings)."""
    digest = hashlib.sha256(prompt_version.encode())
    for image in sorted(images, key=lambda i: i.sha256):
        digest.update(image.sha256.encode())
    if text:
        digest.update(" ".join(text.split()).encode())
    return digest.hexdigest()


def _with_retries(send: Any, attempts: int = 3) -> httpx.Response:
    delay = 1.0
    last: httpx.Response | None = None
    for attempt in range(attempts):
        try:
            last = send()
        except httpx.TimeoutException as exc:
            if attempt == attempts - 1:
                raise ProviderError(
                    "The AI service timed out. Try again, or use fewer images.", retryable=True, status=504
                ) from exc
            time.sleep(delay)
            delay *= 2
            continue
        except httpx.HTTPError as exc:
            raise ProviderError("Could not reach the AI service.", retryable=True) from exc
        if last.status_code in (429, 500, 502, 503) and attempt < attempts - 1:
            time.sleep(delay)
            delay *= 2
            continue
        return last
    assert last is not None
    return last


def _raise_for_status(response: httpx.Response, service: str) -> None:
    if response.status_code < 400:
        return
    if response.status_code in (401, 403):
        raise ProviderError(f"{service} rejected the API key. Check it in Settings.", status=400)
    if response.status_code == 429:
        raise ProviderError(
            f"{service} rate limit or free-tier quota reached. Try again in a minute.",
            retryable=True,
            status=429,
        )
    if response.status_code == 400:
        raise ProviderError(f"{service} could not process this input.", status=400)
    raise ProviderError(f"{service} returned an error ({response.status_code}).", retryable=True)


class GeminiProvider:
    name = "gemini"

    def __init__(
        self,
        api_key: str,
        model: str,
        *,
        timeout: float = 60.0,
        thinking_level: str = "low",
        base_url: str = "https://generativelanguage.googleapis.com/v1beta",
        client: httpx.Client | None = None,
    ) -> None:
        self.model = model
        self.thinking_level = thinking_level
        self._key = api_key
        self._url = f"{base_url.rstrip('/')}/models/{model}:generateContent"
        self._client = client or httpx.Client(timeout=timeout)

    def build_request(
        self,
        *,
        system: str,
        prompt: str,
        images: Sequence[CleanImage],
        text: str | None,
        schema: dict[str, Any],
    ) -> dict[str, Any]:
        parts: list[dict[str, Any]] = [{"text": prompt}]
        for image in images:
            parts.append(
                {"inlineData": {"mimeType": image.mime, "data": base64.b64encode(image.data).decode()}}
            )
        if text:
            from studyflow.ai.prompts import fence_text

            parts.append({"text": fence_text(text)})
        config: dict[str, Any] = {
            "responseMimeType": "application/json",
            "responseJsonSchema": schema,
            "temperature": 0,
            "maxOutputTokens": 8192,
        }
        if self.thinking_level:
            # Reading a table off a screenshot needs little reasoning, and thinking tokens are
            # billed as output: "low" keeps the cost and the wait down (see eval/import_eval).
            config["thinkingConfig"] = {"thinkingLevel": self.thinking_level}
        return {
            "systemInstruction": {"parts": [{"text": system}]},
            "contents": [{"role": "user", "parts": parts}],
            "generationConfig": config,
        }

    def complete(
        self,
        *,
        system: str,
        prompt: str,
        images: Sequence[CleanImage],
        text: str | None,
        schema: dict[str, Any],
    ) -> ProviderResult:
        body = self.build_request(system=system, prompt=prompt, images=images, text=text, schema=schema)
        started = time.perf_counter()
        # The key travels in a header, never in the URL, so it cannot end up in access logs.
        response = _with_retries(
            lambda: self._client.post(self._url, json=body, headers={"x-goog-api-key": self._key})
        )
        _raise_for_status(response, "Gemini")
        latency = int((time.perf_counter() - started) * 1000)
        data = response.json()
        candidates = data.get("candidates") or []
        if not candidates:
            reason = (data.get("promptFeedback") or {}).get("blockReason", "no answer")
            raise ProviderError(f"Gemini returned no result ({reason}).", status=422)
        candidate = candidates[0]
        finish = candidate.get("finishReason", "STOP")
        if finish not in ("STOP", "FINISH_REASON_UNSPECIFIED"):
            raise ProviderError(f"Gemini stopped early ({finish}). Try fewer or smaller images.", status=422)
        text_parts = [
            p.get("text", "")
            for p in (candidate.get("content") or {}).get("parts", [])
            if not p.get("thought")
        ]
        usage = data.get("usageMetadata") or {}
        return ProviderResult(
            text="".join(text_parts),
            model=data.get("modelVersion") or self.model,
            input_tokens=int(usage.get("promptTokenCount", 0)),
            output_tokens=int(usage.get("candidatesTokenCount", 0)) + int(usage.get("thoughtsTokenCount", 0)),
            latency_ms=latency,
        )


class OpenAICompatibleProvider:
    name = "openai"

    def __init__(
        self,
        base_url: str,
        api_key: str | None,
        model: str,
        *,
        timeout: float = 120.0,
        client: httpx.Client | None = None,
    ) -> None:
        self.model = model
        self._url = f"{base_url.rstrip('/')}/chat/completions"
        self._key = api_key
        self._client = client or httpx.Client(timeout=timeout)
        self.local = any(h in base_url for h in ("localhost", "127.0.0.1", "ollama", "host.docker.internal"))

    def build_request(
        self,
        *,
        system: str,
        prompt: str,
        images: Sequence[CleanImage],
        text: str | None,
        schema: dict[str, Any],
    ) -> dict[str, Any]:
        content: list[dict[str, Any]] = [{"type": "text", "text": prompt}]
        for image in images:
            b64 = base64.b64encode(image.data).decode()
            content.append({"type": "image_url", "image_url": {"url": f"data:{image.mime};base64,{b64}"}})
        if text:
            from studyflow.ai.prompts import fence_text

            content.append({"type": "text", "text": fence_text(text)})
        return {
            "model": self.model,
            "temperature": 0,
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": content}],
            "response_format": {
                "type": "json_schema",
                "json_schema": {"name": "course_import", "schema": schema, "strict": False},
            },
        }

    def complete(
        self,
        *,
        system: str,
        prompt: str,
        images: Sequence[CleanImage],
        text: str | None,
        schema: dict[str, Any],
    ) -> ProviderResult:
        body = self.build_request(system=system, prompt=prompt, images=images, text=text, schema=schema)
        headers = {"Authorization": f"Bearer {self._key}"} if self._key else {}
        started = time.perf_counter()
        response = _with_retries(lambda: self._client.post(self._url, json=body, headers=headers))
        _raise_for_status(response, "The AI service")
        latency = int((time.perf_counter() - started) * 1000)
        data = response.json()
        try:
            message = data["choices"][0]["message"]["content"]
        except (KeyError, IndexError, TypeError) as exc:
            raise ProviderError("The AI service returned an unexpected answer.", status=502) from exc
        usage = data.get("usage") or {}
        return ProviderResult(
            text=message if isinstance(message, str) else json.dumps(message),
            model=data.get("model") or self.model,
            input_tokens=int(usage.get("prompt_tokens", 0)),
            output_tokens=int(usage.get("completion_tokens", 0)),
            latency_ms=latency,
        )


class ReplayProvider:
    """Answers from recordings: ``<dir>/<fingerprint>.json`` = {"text": ..., "model": ..., usage...}."""

    name = "replay"

    def __init__(self, directory: Path, prompt_version: str) -> None:
        self.model = "replay"
        self._dir = directory
        self._version = prompt_version

    def complete(
        self,
        *,
        system: str,
        prompt: str,
        images: Sequence[CleanImage],
        text: str | None,
        schema: dict[str, Any],
    ) -> ProviderResult:
        del system, prompt, schema
        key = input_fingerprint(self._version, images, text)
        path = self._dir / f"{key}.json"
        if not path.is_file():
            raise ProviderError(
                "Demo mode only knows the sample documents. Add your own Gemini key in Settings "
                "(free tier works) or point StudyFlow at a local model to import anything.",
                status=422,
            )
        record = json.loads(path.read_text(encoding="utf-8"))
        return ProviderResult(
            text=record["text"] if isinstance(record["text"], str) else json.dumps(record["text"]),
            model=record.get("model", "replay"),
            input_tokens=int(record.get("input_tokens", 0)),
            output_tokens=int(record.get("output_tokens", 0)),
            latency_ms=0,
        )


def record(
    directory: Path,
    prompt_version: str,
    images: Sequence[CleanImage],
    text: str | None,
    result: ProviderResult,
) -> Path:
    """Save a live answer so the demo and CI can replay it later."""
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / f"{input_fingerprint(prompt_version, images, text)}.json"
    path.write_text(
        json.dumps(
            {
                "text": json.loads(result.text),
                "model": result.model,
                "input_tokens": result.input_tokens,
                "output_tokens": result.output_tokens,
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    return path
