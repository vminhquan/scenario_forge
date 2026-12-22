from __future__ import annotations

import json
from types import SimpleNamespace

import pytest
from app.contracts import GenerationRequest
from app.llm.client import LLMCallError, OpenAILLM
from app.llm.tools import CatalogTools
from world import snapshot


def tool_call(name: str, arguments: dict, call_id: str = "c1"):
    return SimpleNamespace(id=call_id, function=SimpleNamespace(name=name, arguments=json.dumps(arguments)))


class FakeCompletions:
    def __init__(self, message):
        self.message, self.calls = message, []

    def create(self, **kwargs):
        self.calls.append(kwargs)
        return SimpleNamespace(choices=[SimpleNamespace(message=self.message, finish_reason="tool_calls")])


def fake_client(completions: FakeCompletions):
    return SimpleNamespace(chat=SimpleNamespace(completions=completions))


def test_chat_returns_the_tool_calls_as_a_message_and_requires_a_tool() -> None:
    message = SimpleNamespace(content=None, refusal=None, tool_calls=[
        tool_call("find_locations", {"map_name": "Town01"}, "a"), tool_call("describe_location", {"map_name": "Town01"}, "b"),
    ])
    completions = FakeCompletions(message)
    reply = OpenAILLM(sdk_client=fake_client(completions)).chat([{"role": "user", "content": "x"}], CatalogTools.specs())
    assert [call["function"]["name"] for call in reply["tool_calls"]] == ["find_locations", "describe_location"]
    assert reply["role"] == "assistant" and reply["tool_calls"][0]["id"] == "a"
    sent = completions.calls[0]
    assert sent["tool_choice"] == "required" and sent["parallel_tool_calls"] is True and sent["model"] == "gpt-4o-mini"


@pytest.mark.parametrize(("message", "code"), [
    (SimpleNamespace(content="xin chào", refusal=None, tool_calls=None), "LLM_NO_TOOL_CALL"),
    (SimpleNamespace(content=None, refusal="không", tool_calls=None), "LLM_REFUSAL"),
])
def test_answers_without_a_tool_call_fail(message, code: str) -> None:
    with pytest.raises(LLMCallError) as error:
        OpenAILLM(sdk_client=fake_client(FakeCompletions(message))).chat([], CatalogTools.specs())
    assert error.value.code == code


def test_missing_api_key_fails_before_sdk_import() -> None:
    with pytest.raises(LLMCallError) as error:
        OpenAILLM(api_key=None)
    assert error.value.code == "OPENAI_NOT_CONFIGURED"


def test_openai_service_errors_become_codes_the_user_can_act_on() -> None:
    import httpx
    import openai

    request = httpx.Request("POST", "https://api.openai.com/v1/chat/completions")

    def failing(error):
        class Completions:
            def create(self, **kwargs):
                raise error
        return SimpleNamespace(chat=SimpleNamespace(completions=Completions()))

    quota = openai.RateLimitError("no credits", response=httpx.Response(429, request=request),
                                  body={"error": {"code": "credit_balance_exhausted", "type": "insufficient_quota"}})
    busy = openai.RateLimitError("slow down", response=httpx.Response(429, request=request), body={"error": {"code": "rate_limit"}})
    down = openai.APIConnectionError(request=request)
    for error, code in ((quota, "LLM_QUOTA_EXHAUSTED"), (busy, "LLM_RATE_LIMITED"), (down, "LLM_UNAVAILABLE")):
        with pytest.raises(LLMCallError) as caught:
            OpenAILLM(sdk_client=failing(error)).chat([], CatalogTools.specs())
        assert caught.value.code == code


def test_a_users_own_key_and_model_drive_the_request_and_name_errors_as_theirs() -> None:
    import httpx
    import openai

    from app.llm.client import from_settings

    body = GenerationRequest.model_validate({
        "session_id": "s", "prompt": "xe máy cắt đầu", "selected_snapshots": [snapshot()],
        "llm": {"api_key": "sk-user-0123456789abcdefghij", "model": "gpt-4.1-mini"},
    })
    assert "sk-user" not in repr(body)  # key không bao giờ xuất hiện trong log của request
    llm = from_settings(None, body.llm)
    assert llm.model_name == "gpt-4.1-mini" and llm.user_key

    request = httpx.Request("POST", "https://api.openai.com/v1/chat/completions")

    def failing(error):
        class Completions:
            def create(self, **kwargs):
                raise error
        return SimpleNamespace(chat=SimpleNamespace(completions=Completions()))

    auth = openai.AuthenticationError("bad key", response=httpx.Response(401, request=request), body=None)
    no_tools = openai.BadRequestError("tools is not supported", response=httpx.Response(400, request=request),
                                      body={"error": {"message": "tools is not supported in this model"}})
    missing = openai.NotFoundError("no model", response=httpx.Response(404, request=request), body={"error": {"code": "model_not_found"}})
    for error, code in ((auth, "LLM_AUTH_FAILED"), (no_tools, "LLM_MODEL_UNSUPPORTED"), (missing, "LLM_MODEL_UNSUPPORTED")):
        with pytest.raises(LLMCallError) as caught:
            OpenAILLM(model_name="o1-mini", sdk_client=failing(error), user_key=True).chat([], CatalogTools.specs())
        assert caught.value.code == code
        assert "API key của bạn" in str(caught.value) or "o1-mini" in str(caught.value)


def test_options_a_model_rejects_are_dropped_and_the_call_retried() -> None:
    import httpx
    import openai

    request = httpx.Request("POST", "https://api.openai.com/v1/chat/completions")

    def rejected(param: str, code: str):
        return openai.BadRequestError("bad", response=httpx.Response(400, request=request), body={"error": {
            "message": f"Unsupported parameter: '{param}' is not supported with this model.", "param": param, "code": code}})

    message = SimpleNamespace(content=None, refusal=None, tool_calls=[tool_call("find_locations", {"map_name": "Town01"})])

    class Completions:
        def __init__(self):
            self.calls, self.errors = [], [rejected("temperature", "unsupported_value"),
                                           rejected("parallel_tool_calls", "unsupported_parameter")]

        def create(self, **kwargs):
            self.calls.append(kwargs)
            if self.errors:
                raise self.errors.pop(0)
            return SimpleNamespace(choices=[SimpleNamespace(message=message, finish_reason="tool_calls")])

    completions = Completions()
    llm = OpenAILLM(model_name="o4-mini", sdk_client=SimpleNamespace(chat=SimpleNamespace(completions=completions)))
    llm.chat([], CatalogTools.specs())
    llm.chat([], CatalogTools.specs())
    assert len(completions.calls) == 4  # hai lần bị từ chối, sau đó mỗi chat không gửi lại tùy chọn nào trong hai
    assert all("temperature" not in call and "parallel_tool_calls" not in call for call in completions.calls[2:])
