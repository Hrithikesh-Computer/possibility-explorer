from __future__ import annotations

import time
from typing import Protocol

import requests


class ProviderError(RuntimeError):
    pass


class ChatProvider(Protocol):
    model_name: str

    def complete(self, system: str, user: str, temperature: float = 0.4, max_tokens: int = 3000) -> str:
        ...


class OpenRouterProvider:
    BASE_URL = "https://openrouter.ai/api/v1/chat/completions"

    def __init__(self, api_key: str, model: str = "openrouter/free", timeout: int = 90):
        self.api_key = api_key
        self.model_name = model
        self.timeout = timeout
        if not api_key:
            raise ProviderError("OpenRouter API key is missing.")

    def complete(self, system: str, user: str, temperature: float = 0.4, max_tokens: int = 3000) -> str:
        headers = {"Authorization": f"Bearer {self.api_key}", "Content-Type": "application/json",
                   "X-Title": "Possibility Explorer"}
        payload = {"model": self.model_name, "messages": [
            {"role": "system", "content": system}, {"role": "user", "content": user}],
            "temperature": temperature, "max_tokens": max_tokens}
        last_error = None
        for attempt in range(3):
            try:
                response = requests.post(self.BASE_URL, headers=headers, json=payload, timeout=self.timeout)
                if response.status_code == 429 or response.status_code >= 500:
                    last_error = f"OpenRouter returned HTTP {response.status_code}: {self._error_detail(response)}"
                    if attempt < 2:
                        time.sleep(1.5 * (attempt + 1))
                        continue
                    break
                if not response.ok:
                    raise ProviderError(f"OpenRouter returned HTTP {response.status_code}: {self._error_detail(response)}")
                data = response.json()
                content = data.get("choices", [{}])[0].get("message", {}).get("content")
                if isinstance(content, list):
                    content = "\n".join(str(part.get("text", "")) for part in content if isinstance(part, dict))
                if not isinstance(content, str) or not content.strip():
                    raise ProviderError("OpenRouter returned an empty response.")
                return content
            except requests.Timeout:
                last_error = "The model request timed out."
                if attempt < 2:
                    time.sleep(1.5 * (attempt + 1))
            except requests.RequestException as exc:
                last_error = f"Network error: {exc}"
                if attempt < 2:
                    time.sleep(1.5 * (attempt + 1))
            except ValueError as exc:
                raise ProviderError("OpenRouter returned invalid JSON.") from exc
        raise ProviderError((last_error or "The request failed.") +
                            " Check your API key, model ID, provider status, and free-tier quota.")

    @staticmethod
    def _error_detail(response: requests.Response) -> str:
        try:
            body = response.json()
            return str(body.get("error", body))[:600]
        except ValueError:
            return response.text[:600]
