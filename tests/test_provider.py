from eka.rag import provider


def test_openai_key_selects_safe_default_endpoint_and_model(monkeypatch):
    monkeypatch.setattr(provider, "load_dotenv", lambda *args, **kwargs: None)
    for name in ("EKA_LLM_BASE_URL", "EKA_LLM_MODEL", "EKA_LLM_API_KEY"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("OPENAI_API_KEY", "test-only-key")

    generator = provider.generator_from_env()

    assert generator is not None
    assert generator.base_url == "https://api.openai.com/v1"
    assert generator.model == "gpt-5.4-mini"


def test_openai_request_uses_current_completion_limit_field(monkeypatch):
    captured = {}

    class FakeResponse:
        def raise_for_status(self):
            return None

        def json(self):
            return {"choices": [{"message": {"content": "Grounded [1]."}}]}

    def fake_post(url, **kwargs):
        captured.update({"url": url, **kwargs})
        return FakeResponse()

    monkeypatch.setattr(provider.requests, "post", fake_post)
    generator = provider.OpenAICompatGenerator(
        "https://api.openai.com/v1", "test-only-key", "gpt-5.4-mini"
    )

    assert generator.generate("system", "user") == "Grounded [1]."
    assert captured["json"]["max_completion_tokens"] == 800
    assert "temperature" not in captured["json"]
