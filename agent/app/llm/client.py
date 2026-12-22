"""Ranh giới gọi chat OpenAI cho node LLM trung tâm: mỗi lượt graph một completion, kể cả tool call."""

from __future__ import annotations

from typing import Any

from app.config import Settings, get_settings


# Lỗi của chính dịch vụ LLM (không phải của scenario): API trả 503 để không bị hiểu nhầm là prompt sai.
SERVICE_CODES = {"LLM_QUOTA_EXHAUSTED", "LLM_RATE_LIMITED", "LLM_AUTH_FAILED", "LLM_UNAVAILABLE", "LLM_MODEL_UNSUPPORTED"}


class LLMCallError(RuntimeError):
    def __init__(self, code: str, message: str):
        self.code = code
        super().__init__(message)


class OpenAILLM:
    def __init__(self, *, model_name: str = "gpt-4o-mini", api_key: str | None = None, sdk_client: Any | None = None,
                 user_key: bool = False):
        self.model_name = model_name
        # Key là của chính người dùng (Cài đặt AI): thông báo lỗi gọi đúng tên đó, không phải OPENAI_API_KEY của dịch vụ.
        self.user_key = user_key
        if sdk_client is not None:
            self._client = sdk_client
        else:
            if not api_key:
                raise LLMCallError("OPENAI_NOT_CONFIGURED", "Thiếu OPENAI_API_KEY cho agent.")
            from openai import OpenAI

            self._client = OpenAI(api_key=api_key, timeout=30.0, max_retries=2)
        # Số token của lần gọi chat() gần nhất, để ghi run log. Mỗi client chỉ phục vụ một request.
        self.last_usage: dict[str, int] | None = None
        # Tham số tùy chọn, bỏ hẳn khi model trả lời là không nhận chúng (các reasoning model).
        self._options: dict[str, Any] = {"parallel_tool_calls": True, "temperature": 0}

    def chat(self, messages: list[dict[str, Any]], tools: list[dict[str, Any]], tool_choice: Any = "required") -> dict[str, Any]:
        """Assistant message dạng dict cho request kế tiếp. `tool_choice="required"` buộc mỗi lượt là một tool call,
        nên run chỉ kết thúc qua submit_scenario."""
        while True:
            try:
                completion = self._client.chat.completions.create(
                    model=self.model_name, messages=messages, tools=tools, tool_choice=tool_choice, **self._options,
                )
                break
            except Exception as exc:  # lỗi riêng của SDK, quy về mã mà người dùng xử lý được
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


def _error_of(exc: Exception) -> dict[str, Any]:
    """Phần "error" trong body của lỗi SDK, hoặc {} khi không có."""
    body = getattr(exc, "body", None)
    body = body if isinstance(body, dict) else {}
    return body.get("error", body) if isinstance(body.get("error", body), dict) else {}


def _unsupported_option(exc: Exception, options: dict[str, Any]) -> str | None:
    """Tham số tùy chọn mà câu trả lời 400 nói model không nhận, nếu có."""
    import openai

    if not isinstance(exc, openai.BadRequestError):
        return None
    error = _error_of(exc)
    if error.get("code") not in ("unsupported_parameter", "unsupported_value"):
        return None
    message = str(error.get("message") or "")
    return next((name for name in options if error.get("param") == name or f"'{name}'" in message), None)


def _service_error(exc: Exception, model: str = "", user_key: bool = False) -> Exception:
    """Lỗi của OpenAI SDK thành LLMCallError có mã. Lỗi khác trả về nguyên vẹn (là bug cần thấy)."""
    import openai

    key = "API key của bạn (Cài đặt AI)" if user_key else "OPENAI_API_KEY"
    error = _error_of(exc)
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
    """Key và model riêng của request (contracts.LLMOverride) nếu có, nếu không thì của dịch vụ."""
    if override is not None:
        return OpenAILLM(model_name=override.model, api_key=override.api_key.get_secret_value(), user_key=True)
    config = settings or get_settings()
    key = config.openai_api_key.get_secret_value() if config.openai_api_key else None
    return OpenAILLM(model_name=config.model_name, api_key=key)
