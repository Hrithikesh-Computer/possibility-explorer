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


class OpenAICompatibleProvider:
    """Adapter for providers exposing the OpenAI chat-completions format."""

    def __init__(
        self, api_key: str, base_url: str, model: str, provider_name: str,
        timeout: int = 120, stream: bool = False,
    ):
        self.api_key = api_key
        self.base_url = base_url.rstrip("/")
        self.model_name = model
        self.provider_name = provider_name
        self.timeout = timeout
        self.stream = stream
        self._conversation: list[dict] | None = None
        if not api_key:
            raise ProviderError(f"{provider_name} API key is missing.")
        if not model:
            raise ProviderError(f"Select a model for {provider_name}.")

    def complete(self, system: str, user: str, temperature: float = 0.4,
                 max_tokens: int = 3000, on_delta: Callable[[str], None] | None = None) -> str:
        messages = [{"role": "system", "content": system}, {"role": "user", "content": user}]
        content, assistant = self._request(messages, temperature, max_tokens, on_delta)
        self._conversation = messages + [assistant]
        return content

    def complete_followup(self, user: str, temperature: float = 0.4,
                          max_tokens: int = 3000, on_delta: Callable[[str], None] | None = None) -> str:
        if self._conversation is None:
            raise ProviderError(f"There is no previous {self.provider_name} response to continue.")
        messages = self._conversation + [{"role": "user", "content": user}]
        content, assistant = self._request(messages, temperature, max_tokens, on_delta)
        self._conversation = messages + [assistant]
        return content

    def _request(self, messages: list[dict], temperature: float, max_tokens: int,
                 on_delta: Callable[[str], None] | None) -> tuple[str, dict]:
        headers = {"Authorization": f"Bearer {self.api_key}", "Content-Type": "application/json"}
        payload = {"model": self.model_name, "messages": messages,
                   "temperature": temperature, "max_tokens": max_tokens, "stream": self.stream}
        last_error = "The request failed."
        for attempt in range(3):
            try:
                response = requests.post(
                    f"{self.base_url}/chat/completions", headers=headers, json=payload,
                    timeout=self.timeout, stream=self.stream,
                )
                if response.status_code == 429 or response.status_code >= 500:
                    last_error = f"{self.provider_name} returned HTTP {response.status_code}: {self._error_detail(response)}"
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
                        f"{self.provider_name} returned HTTP {response.status_code}: {self._error_detail(response)}"
                    )
                if self.stream:
                    chunks = []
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
                        delta = (choices[0].get("delta") or {}).get("content") if choices else None
                        if isinstance(delta, str) and delta:
                            chunks.append(delta)
                            if on_delta:
                                on_delta(delta)
                    content = "".join(chunks)
                    assistant = {"role": "assistant", "content": content}
                else:
                    data = response.json()
                    message = data.get("choices", [{}])[0].get("message", {})
                    content = OpenRouterProvider._message_content(message.get("content"))
                    assistant = {"role": "assistant", "content": message.get("content")}
                if not content.strip():
                    raise ProviderError(f"{self.provider_name} returned an empty response.")
                return content, assistant
            except requests.Timeout:
                last_error = f"{self.provider_name} request timed out."
                if attempt < 2:
                    time.sleep(1.5 * (attempt + 1))
            except requests.RequestException as exc:
                last_error = f"{self.provider_name} network error: {exc}"
                if attempt < 2:
                    time.sleep(1.5 * (attempt + 1))
            except (ValueError, KeyError, IndexError, TypeError) as exc:
                raise ProviderError(f"{self.provider_name} returned an unreadable response.") from exc
        if "HTTP 429" in last_error:
            last_error += " This provider has rate-limited the request. Check its dashboard and limits, then retry later."
        raise ProviderError(last_error)

    @staticmethod
    def _error_detail(response: requests.Response) -> str:
        try:
            body = response.json()
            return str(body.get("error", body))[:600]
        except ValueError:
            return response.text[:600]


class GroqProvider(OpenAICompatibleProvider):
    def __init__(self, api_key: str, model: str = "openai/gpt-oss-120b",
                 timeout: int = 120, stream: bool = False):
        super().__init__(api_key, "https://api.groq.com/openai/v1", model, "Groq", timeout, stream)


class CerebrasProvider(OpenAICompatibleProvider):
    def __init__(self, api_key: str, model: str = "qwen-3.8-27b",
                 timeout: int = 120, stream: bool = False):
        super().__init__(api_key, "https://api.cerebras.ai/v1", model, "Cerebras", timeout, stream)


class GeminiProvider:
    """Google Gemini Developer API adapter using generateContent."""

    BASE_URL = "https://generativelanguage.googleapis.com/v1beta/models"

    def __init__(self, api_key: str, model: str = "gemini-2.5-flash", timeout: int = 120):
        self.api_key = api_key
        self.model_name = model
        self.timeout = timeout
        self._contents: list[dict] | None = None
        self._system_instruction = ""
        if not api_key:
            raise ProviderError("Google Gemini API key is missing.")
        if not model:
            raise ProviderError("Select a Gemini model.")

    def complete(self, system: str, user: str, temperature: float = 0.4,
                 max_tokens: int = 3000, on_delta: Callable[[str], None] | None = None) -> str:
        self._system_instruction = system
        contents = [{"role": "user", "parts": [{"text": user}]}]
        text, model_content = self._request(contents, temperature, max_tokens)
        self._contents = contents + [model_content]
        return text

    def complete_followup(self, user: str, temperature: float = 0.4,
                          max_tokens: int = 3000, on_delta: Callable[[str], None] | None = None) -> str:
        if self._contents is None:
            raise ProviderError("There is no previous Gemini response to continue.")
        contents = self._contents + [{"role": "user", "parts": [{"text": user}]}]
        text, model_content = self._request(contents, temperature, max_tokens)
        self._contents = contents + [model_content]
        return text

    def _request(self, contents: list[dict], temperature: float, max_tokens: int) -> tuple[str, dict]:
        url = f"{self.BASE_URL}/{self.model_name}:generateContent"
        payload = {
            "systemInstruction": {"parts": [{"text": self._system_instruction}]},
            "contents": contents,
            "generationConfig": {"temperature": temperature, "maxOutputTokens": max_tokens},
        }
        last_error = "The request failed."
        for attempt in range(3):
            try:
                response = requests.post(url, params={"key": self.api_key}, json=payload, timeout=self.timeout)
                if response.status_code == 429 or response.status_code >= 500:
                    last_error = f"Google Gemini returned HTTP {response.status_code}: {self._error_detail(response)}"
                    if attempt < 2:
                        time.sleep(2 ** (attempt + 1))
                        continue
                    break
                if not response.ok:
                    raise ProviderError(
                        f"Google Gemini returned HTTP {response.status_code}: {self._error_detail(response)}"
                    )
                data = response.json()
                candidate = data.get("candidates", [{}])[0]
                model_content = candidate.get("content", {"role": "model", "parts": []})
                text = "".join(part.get("text", "") for part in model_content.get("parts", [])
                               if isinstance(part, dict))
                if not text.strip():
                    raise ProviderError("Google Gemini returned an empty response.")
                return text, model_content
            except requests.Timeout:
                last_error = "Google Gemini request timed out."
                if attempt < 2:
                    time.sleep(1.5 * (attempt + 1))
            except requests.RequestException as exc:
                last_error = f"Google Gemini network error: {exc}"
                if attempt < 2:
                    time.sleep(1.5 * (attempt + 1))
            except (ValueError, KeyError, IndexError, TypeError) as exc:
                raise ProviderError("Google Gemini returned an unreadable response.") from exc
        if "HTTP 429" in last_error:
            last_error += " Check your Gemini API project quota and model-specific rate limits."
        raise ProviderError(last_error)

    @staticmethod
    def _error_detail(response: requests.Response) -> str:
        try:
            body = response.json()
            return str(body.get("error", body))[:600]
        except ValueError:
            return response.text[:600]


class CloudflareWorkersAIProvider:
    """Cloudflare Workers AI native REST API adapter."""

    BASE_URL = "https://api.cloudflare.com/client/v4/accounts"

    def __init__(self, api_token: str, account_id: str,
                 model: str = "@cf/meta/llama-3.3-70b-instruct-fp8-fast",
                 timeout: int = 120):
        self.api_token = api_token
        self.account_id = account_id.strip()
        self.model_name = model.strip()
        self.provider_name = "Cloudflare Workers AI"
        self.timeout = timeout
        self._messages: list[dict] | None = None
        if not api_token:
            raise ProviderError("Cloudflare API token is missing.")
        if not self.account_id:
            raise ProviderError("Cloudflare account ID is missing.")
        if not self.model_name.startswith("@cf/"):
            raise ProviderError("Workers AI model IDs should use the @cf/ prefix.")

    def complete(self, system: str, user: str, temperature: float = 0.4,
                 max_tokens: int = 3000, on_delta: Callable[[str], None] | None = None) -> str:
        messages = [{"role": "system", "content": system}, {"role": "user", "content": user}]
        text = self._request(messages, temperature, max_tokens)
        self._messages = messages + [{"role": "assistant", "content": text}]
        return text

    def complete_followup(self, user: str, temperature: float = 0.4,
                          max_tokens: int = 3000, on_delta: Callable[[str], None] | None = None) -> str:
        if self._messages is None:
            raise ProviderError("There is no previous Cloudflare response to continue.")
        messages = self._messages + [{"role": "user", "content": user}]
        text = self._request(messages, temperature, max_tokens)
        self._messages = messages + [{"role": "assistant", "content": text}]
        return text

    def _request(self, messages: list[dict], temperature: float, max_tokens: int) -> str:
        url = f"{self.BASE_URL}/{self.account_id}/ai/run/{self.model_name}"
        headers = {"Authorization": f"Bearer {self.api_token}", "Content-Type": "application/json"}
        payload = {"messages": messages, "temperature": temperature, "max_tokens": max_tokens}
        last_error = "The request failed."
        for attempt in range(3):
            try:
                response = requests.post(url, headers=headers, json=payload, timeout=self.timeout)
                if response.status_code == 429 or response.status_code >= 500:
                    last_error = f"Cloudflare Workers AI returned HTTP {response.status_code}: {self._error_detail(response)}"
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
                        f"Cloudflare Workers AI returned HTTP {response.status_code}: {self._error_detail(response)}"
                    )
                data = response.json()
                result = data.get("result") or {}
                text = result.get("response", "")
                if not isinstance(text, str) or not text.strip():
                    raise ProviderError("Cloudflare Workers AI returned an empty or unsupported response.")
                return text
            except requests.Timeout:
                last_error = "Cloudflare Workers AI request timed out."
                if attempt < 2:
                    time.sleep(1.5 * (attempt + 1))
            except requests.RequestException as exc:
                last_error = f"Cloudflare Workers AI network error: {exc}"
                if attempt < 2:
                    time.sleep(1.5 * (attempt + 1))
            except (ValueError, TypeError) as exc:
                raise ProviderError("Cloudflare Workers AI returned an unreadable response.") from exc
        if "HTTP 429" in last_error:
            last_error += " Check your Workers AI usage limits and account allocation."
        if "HTTP 404" in last_error:
            last_error += " Verify the Cloudflare account ID, Workers AI availability on the account, and that the token has Workers AI Read/Edit permissions."
        raise ProviderError(last_error)

    @staticmethod
    def _error_detail(response: requests.Response) -> str:
        try:
            body = response.json()
            return str(body.get("errors", body))[:600]
        except ValueError:
            return response.text[:600]
