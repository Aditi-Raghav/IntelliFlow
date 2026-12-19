import pytest
import requests

import llm


class FakeResponse:
    def __init__(self, status_code=200, content='{"ok": true}'):
        self.status_code = status_code
        self.content = content

    def raise_for_status(self):
        if self.status_code >= 400:
            raise requests.HTTPError("response error", response=self)

    def json(self):
        return {
            "choices": [{"message": {"content": self.content}}]
        }


def test_permanent_llm_http_error_is_not_retried(monkeypatch):
    calls = []
    monkeypatch.setenv("GROQ_API_KEY", "test-key")
    monkeypatch.setattr(llm.requests, "post", lambda *a, **k: calls.append(1) or FakeResponse(401))
    monkeypatch.setattr(llm.time, "sleep", lambda seconds: None)

    with pytest.raises(llm.LLMError) as error:
        llm.chat_json("system", "user", retries=3)

    assert error.value.category == "llm_permanent_error"
    assert len(calls) == 1


def test_transient_llm_http_error_retries_then_succeeds(monkeypatch):
    responses = [FakeResponse(503), FakeResponse(200)]
    calls = []
    monkeypatch.setenv("GROQ_API_KEY", "test-key")
    monkeypatch.setattr(llm.requests, "post", lambda *a, **k: calls.append(1) or responses.pop(0))
    monkeypatch.setattr(llm.time, "sleep", lambda seconds: None)

    assert llm.chat_json("system", "user", retries=1) == {"ok": True}
    assert len(calls) == 2


def test_invalid_json_response_is_categorized_after_retry(monkeypatch):
    calls = []
    monkeypatch.setenv("GROQ_API_KEY", "test-key")
    monkeypatch.setattr(llm.requests, "post", lambda *a, **k: calls.append(1) or FakeResponse(content="not json"))
    monkeypatch.setattr(llm.time, "sleep", lambda seconds: None)

    with pytest.raises(llm.LLMError) as error:
        llm.chat_json("system", "user", retries=1)

    assert error.value.category == "invalid_llm_response"
    assert len(calls) == 2
