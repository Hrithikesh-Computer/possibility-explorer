from __future__ import annotations

import json
import time
from typing import Callable, Protocol

import requests


class ProviderError(RuntimeError):
    pass


class ChatProvider(Protocol):
    model_name: str

    def complete(
        self, system: str, user: str, temperature: float = 0.4,
        max_tokens: int = 3000, on_delta: Callable[[str], None] | None = None,
    ) -> str:
        ...


class OpenRouterProvider:
    BASE_URL = "https://openrouter.ai/api/v1/chat/completions"

    def __init__(
        self,
        api_key: str,
        model: str = "openrouter/free",
        timeout: int = 120,
        reasoning_enabled: bool = False,
        stream: bool = False,
    ):
        self.api_key = api_key
        self.model_name = model
        self.timeout = timeout
        self.reasoning_enabled = reasoning_enabled
        self.stream = stream and not reasoning_enabled
        self._conversation: list[dict] | None = None
        if not api_key:
            raise ProviderError("OpenRouter API key is missing.")

    def complete(
        self,
        system: str,
        user: str,
        temperature: float = 0.4,
        max_tokens: int = 3000,
        on_delta: Callable[[str], None] | None = None,
    ) -> str:
        messages = [{"role": "system", "content": system}, {"role": "user", "content": user}]
        content, assistant_message = self._request(messages, temperature, max_tokens, on_delta)
        # Keep the provider's assistant message in memory. If it contains
        # reasoning_details, retain the opaque value exactly as returned.
        self._conversation = messages + [assistant_message]
        return content

    def complete_followup(
        self,
        user: str,
        temperature: float = 0.4,
        max_tokens: int = 3000,
        on_delta: Callable[[str], None] | None = None,
    ) -> str:
        if self._conversation is None:
            raise ProviderError("There is no previous model response to continue.")
        messages = self._conversation + [{"role": "user", "content": user}]
        content, assistant_message = self._request(messages, temperature, max_tokens, on_delta)
        self._conversation = messages + [assistant_message]
        return content

    def _request(
        self,
        messages: list[dict],
        temperature: float,
        max_tokens: int,
        on_delta: Callable[[str], None] | None,
    ) -> tuple[str, dict]:
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
            "X-Title": "Possibility Explorer",
        }
        payload = {
            "model": self.model_name,
            "messages": messages,
            "temperature": temperature,
            "max_tokens": max_tokens,
        }
        if self.reasoning_enabled:
            payload["reasoning"] = {"enabled": True}
        if self.stream:
            payload["stream"] = True

        last_error = None
        for attempt in range(3):
            try:
                response = requests.post(
                    self.BASE_URL, headers=headers, json=payload,
                    timeout=self.timeout, stream=self.stream,
                )
                if response.status_code == 429 or response.status_code >= 500:
                    detail = self._error_detail(response)
                    last_error = f"OpenRouter returned HTTP {response.status_code}: {detail}"
                    if attempt < 2:
                        retry_after = response.headers.get("Retry-After")
                        try:
                            delay = min(max(float(retry_after), 1.0), 20.0) if retry_after else 2 ** (attempt + 1)
                        except ValueError:
                            delay = 2 ** (attempt + 1)
                        time.sleep(delay)
                        continue
                    break
                if not response.ok:
                    raise ProviderError(
                        f"OpenRouter returned HTTP {response.status_code}: {self._error_detail(response)}"
                    )
                if self.stream:
                    content, assistant_message = self._read_stream(response, on_delta)
                else:
                    data = response.json()
                    message = data.get("choices", [{}])[0].get("message", {})
                    content = self._message_content(message.get("content"))
                    if not content.strip():
                        raise ProviderError("OpenRouter returned an empty response.")
                    # Keep content and reasoning_details as provider returned them.
                    assistant_message = {"role": "assistant", "content": message.get("content")}
                    if "reasoning_details" in message:
                        assistant_message["reasoning_details"] = message["reasoning_details"]
                return content, assistant_message
            except requests.Timeout:
                last_error = "The model request timed out."
                if attempt < 2:
                    time.sleep(1.5 * (attempt + 1))
            except requests.RequestException as exc:
                last_error = f"Network error: {exc}"
                if attempt < 2:
                    time.sleep(1.5 * (attempt + 1))
            except (ValueError, KeyError, IndexError, TypeError) as exc:
                raise ProviderError("OpenRouter returned an unreadable response.") from exc
        message = last_error or "The request failed."
        if "upstream_provider_shared_pool" in message or "temporarily rate-limited upstream" in message:
            message += (
                " This model's shared upstream provider pool is temporarily rate-limited; "
                "your API key may be valid. Wait and retry, or choose another available model. "
                "You can also connect your own provider key through OpenRouter BYOK."
            )
        elif "HTTP 429" in message:
            message += " The request was rate-limited. Wait briefly, reduce request frequency, or choose another model."
        else:
            message += " Check your API key, model ID, provider status, and free-tier quota."
        raise ProviderError(message)

    def _read_stream(
        self, response: requests.Response, on_delta: Callable[[str], None] | None
    ) -> tuple[str, dict]:
        chunks: list[str] = []
        for line in response.iter_lines(decode_unicode=True):
            if not line:
                continue
            if isinstance(line, bytes):
                line = line.decode("utf-8", errors="replace")
            if not line.startswith("data:"):
                continue
            data = line[5:].strip()
            if data == "[DONE]":
                break
            try:
                event = json.loads(data)
            except json.JSONDecodeError:
                continue
            choices = event.get("choices") or []
            if not choices:
                continue
            delta = choices[0].get("delta") or {}
            piece = delta.get("content")
            if isinstance(piece, str) and piece:
                chunks.append(piece)
                if on_delta:
                    on_delta(piece)
        content = "".join(chunks)
        if not content.strip():
            raise ProviderError("The streaming response was empty or ended before content arrived.")
        return content, {"role": "assistant", "content": content}

    @staticmethod
    def _message_content(value) -> str:
        if isinstance(value, str):
            return value
        if isinstance(value, list):
            return "\n".join(
                str(part.get("text", "")) for part in value if isinstance(part, dict)
            )
        return ""

    @staticmethod
    def _error_detail(response: requests.Response) -> str:
        try:
            body = response.json()
            return str(body.get("error", body))[:600]
        except ValueError:
            return response.text[:600]
