"""OpenAI chat boundary for the central LLM node: one completion per graph turn, tool calls included."""

from __future__ import annotations

from typing import Any

from app.config import Settings, get_settings


# Failures of the LLM service itself (not of the scenario): the API answers 503 so they are not taken for a bad prompt.
SERVICE_CODES = {"LLM_QUOTA_EXHAUSTED", "LLM_RATE_LIMITED", "LLM_AUTH_FAILED", "LLM_UNAVAILABLE", "LLM_MODEL_UNSUPPORTED"}


class LLMCallError(RuntimeError):
    def __init__(self, code: str, message: str):
        self.code = code
        super().__init__(message)


class OpenAILLM:
    def __init__(self, *, model_name: str = "gpt-4o-mini", api_key: str | None = None, sdk_client: Any | None = None,
                 user_key: bool = False):
        self.model_name = model_name
        # The key is the user's own (Cài đặt AI): errors name it so, not the service's OPENAI_API_KEY.
        self.user_key = user_key
        if sdk_client is not None:
            self._client = sdk_client
        else:
            if not api_key:
                raise LLMCallError("OPENAI_NOT_CONFIGURED", "Thiếu OPENAI_API_KEY cho agent2.")
            from openai import OpenAI

            self._client = OpenAI(api_key=api_key, timeout=30.0, max_retries=2)
        # Token counts of the last chat() call, for the run log; one client serves one request.
        self.last_usage: dict[str, int] | None = None
        # Optional parameters, dropped for good once the model answers that it does not take them (reasoning models).
        self._options: dict[str, Any] = {"parallel_tool_calls": True, "temperature": 0}

    def chat(self, messages: list[dict[str, Any]], tools: list[dict[str, Any]], tool_choice: Any = "required") -> dict[str, Any]:
        """The assistant message as a dict for the next request. `tool_choice="required"` makes every turn a tool
        call, so the run ends only through submit_scenario."""
        while True:
            try:
                completion = self._client.chat.completions.create(
                    model=self.model_name, messages=messages, tools=tools, tool_choice=tool_choice, **self._options,
                )
                break
            except Exception as exc:  # the SDK's own errors, mapped to codes the user can act on
                unsupported = _unsupported_option(exc, self._options)
                if unsupported is None:
                    raise _service_error(exc, self.model_name, self.user_key) from exc
                del self._options[unsupported]
        usage = getattr(completion, "usage", None)
        self.last_usage = ({"prompt_tokens": usage.prompt_tokens, "completion_tokens": usage.completion_tokens,
                            "cached_prompt_tokens": getattr(getattr(usage, "prompt_tokens_details", None), "cached_tokens", 0) or 0}
                           if usage is not None else None)
        if not completion.choices:
            raise LLMCallError("LLM_EMPTY_RESPONSE", "OpenAI không trả kết quả.")
        message = completion.choices[0].message
        if getattr(message, "refusal", None):
            raise LLMCallError("LLM_REFUSAL", "OpenAI từ chối yêu cầu.")
        calls = getattr(message, "tool_calls", None) or []
        if not calls:
            raise LLMCallError("LLM_NO_TOOL_CALL", "OpenAI trả lời mà không gọi tool.")
        return {"role": "assistant", "content": message.content, "tool_calls": [
            {"id": call.id, "type": "function", "function": {"name": call.function.name, "arguments": call.function.arguments}}
            for call in calls
        ]}


def _unsupported_option(exc: Exception, options: dict[str, Any]) -> str | None:
    """The optional parameter a 400 answer says the model does not take, if any."""
    import openai

    if not isinstance(exc, openai.BadRequestError):
        return None
    body = getattr(exc, "body", None)
    body = body if isinstance(body, dict) else {}
    error = body.get("error", body) if isinstance(body.get("error", body), dict) else {}
    if error.get("code") not in ("unsupported_parameter", "unsupported_value"):
        return None
    message = str(error.get("message") or "")
    return next((name for name in options if error.get("param") == name or f"'{name}'" in message), None)


def _service_error(exc: Exception, model: str = "", user_key: bool = False) -> Exception:
    """An OpenAI SDK error as an LLMCallError with a code; anything else is returned unchanged (a bug to see)."""
    import openai

    key = "API key của bạn (Cài đặt AI)" if user_key else "OPENAI_API_KEY"
    body = getattr(exc, "body", None)
    body = body if isinstance(body, dict) else {}
    error = body.get("error", body) if isinstance(body.get("error", body), dict) else {}
    if isinstance(exc, openai.RateLimitError):
        if error.get("code") in ("insufficient_quota", "credit_balance_exhausted") or error.get("type") == "insufficient_quota":
            return LLMCallError("LLM_QUOTA_EXHAUSTED", f"Tài khoản OpenAI của {key} đã hết credit: nạp thêm hoặc đổi key.")
        return LLMCallError("LLM_RATE_LIMITED", "OpenAI đang giới hạn số request (429): thử lại sau ít phút.")
    if isinstance(exc, openai.AuthenticationError):
        return LLMCallError("LLM_AUTH_FAILED", f"{key} không hợp lệ.")
    if isinstance(exc, openai.NotFoundError) or error.get("code") == "model_not_found":
        return LLMCallError("LLM_MODEL_UNSUPPORTED", f"Model {model} không tồn tại hoặc {key} không được dùng model này.")
    if isinstance(exc, openai.BadRequestError) and any(word in str(error.get("message") or exc).lower() for word in ("tool", "function")):
        return LLMCallError("LLM_MODEL_UNSUPPORTED", f"Model {model} không hỗ trợ tool calling: chọn model khác (ví dụ gpt-4o-mini).")
    if isinstance(exc, (openai.APIConnectionError, openai.APITimeoutError)):
        return LLMCallError("LLM_UNAVAILABLE", "Không kết nối được OpenAI.")
    if isinstance(exc, openai.APIStatusError):
        return LLMCallError(f"LLM_API_ERROR_{exc.status_code}", f"OpenAI trả lỗi {exc.status_code}.")
    return exc


def from_settings(settings: Settings | None = None, override: Any | None = None) -> OpenAILLM:
    """The request's own key and model (contracts.LLMOverride) when given, else the service's."""
    if override is not None:
        return OpenAILLM(model_name=override.model, api_key=override.api_key.get_secret_value(), user_key=True)
    config = settings or get_settings()
    key = config.openai_api_key.get_secret_value() if config.openai_api_key else None
    return OpenAILLM(model_name=config.model_name, api_key=key)
