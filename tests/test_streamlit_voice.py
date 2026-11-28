from __future__ import annotations

from io import BytesIO
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

from src.agent import api, remote_asr
from src.agent.live_system import ModelConfig


def test_openai_model_choices_keep_luna_and_add_nano(monkeypatch: pytest.MonkeyPatch) -> None:
    from scripts.streamlit_app import model_options

    monkeypatch.setenv("OPENAI_API_KEY", "test-key")
    options = model_options()
    assert options["openai"] == ("gpt-6-luna", True)
    assert options["openai_nano"] == ("gpt-5-nano", True)
    assert ModelConfig.from_env("openai", "gpt-5-nano").model == "gpt-5-nano"
    assert ModelConfig.from_env("openai", "gpt-6-luna").model == "gpt-6-luna"
    with pytest.raises(ValueError, match="Unsupported OpenAI model_id"):
        ModelConfig.from_env("openai", "unknown-model")


def test_remote_asr_posts_wav_to_nemo_speech_cpp(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path,
) -> None:
    wav = tmp_path / "utterance.wav"
    wav.write_bytes(b"RIFF\x00\x00\x00\x00WAVE")
    requests: list[httpx.Request] = []

    def reply(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(200, json={"text": "Xin chào BTC"})

    real_client = httpx.Client
    monkeypatch.setattr(remote_asr.httpx, "Client", lambda **kwargs: real_client(
        transport=httpx.MockTransport(reply), **kwargs,
    ))
    monkeypatch.setenv("NEMO_SPEECH_CPP_URL", "https://asr.example.test")
    monkeypatch.setenv("NEMO_SPEECH_CPP_API_KEY", "test-secret")
    monkeypatch.setenv("NEMO_SPEECH_CPP_MODEL", "parakeet-vi")

    assert remote_asr.transcribe_nemo_speech_cpp(wav) == "Xin chào BTC"
    assert len(requests) == 1
    assert requests[0].url.path == "/v1/audio/transcriptions"
    assert requests[0].headers["authorization"] == "Bearer test-secret"
    body = requests[0].content
    assert b'name="file"' in body
    assert b'name="language"' in body and b"vi" in body
    assert b"parakeet-vi" in body


def test_api_prepares_schema_before_first_request(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DATABASE_URL", "postgresql://startup-test.invalid/db")
    seen: list[str] = []
    monkeypatch.setattr(api, "init_live_db", seen.append)
    class FakeGateway:
        def __init__(self, dsn):
            self.dsn = dsn

        def start(self):
            seen.append("mcp_start")

        def close(self):
            seen.append("mcp_close")

    monkeypatch.setattr(api, "LiveMCPGateway", FakeGateway)
    with TestClient(api.app) as client:
        assert client.get("/openapi.json").status_code == 200
    assert seen == ["postgresql://startup-test.invalid/db", "mcp_start", "mcp_close"]


def test_remote_asr_refuses_plain_http_over_internet(monkeypatch: pytest.MonkeyPatch,
                                                     tmp_path: Path) -> None:
    monkeypatch.setenv("NEMO_SPEECH_CPP_URL", "http://public.example.test:8080")
    with pytest.raises(remote_asr.RemoteASRError, match="HTTPS"):
        remote_asr.transcribe_nemo_speech_cpp(tmp_path / "unused.wav")


def test_audio_api_uses_remote_backend_and_returns_asr_log(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("AGENT_API_TOKEN", "test-token")
    monkeypatch.setenv("ASR_BACKEND", "nemo_speech_cpp")
    monkeypatch.setenv("NEMO_SPEECH_CPP_MODEL", "parakeet-vi")
    monkeypatch.setattr(api, "transcribe_nemo_speech_cpp", lambda path: "cách hoàn hàng")
    monkeypatch.setattr(api, "_run", lambda *args, **kwargs: {
        "customer_text": args[1], "agent_text": "Gọi hotline hoặc nhắn Zalo OA.",
    })

    response = TestClient(api.app).post(
        "/turn/audio", headers={"X-Agent-Token": "test-token"},
        data={"phone": "0000000000", "provider": "gemini"},
        files={"audio": ("sample.wav", BytesIO(b"RIFF\x00\x00\x00\x00WAVE"), "audio/wav")},
    )
    assert response.status_code == 200
    assert response.json()["asr"] == {
        "backend": "nemo_speech_cpp", "model": "parakeet-vi", "transcript": "cách hoàn hàng",
    }


def test_visible_log_shows_observed_stages_only() -> None:
    from scripts.streamlit_app import visible_log

    log = visible_log({
        "asr": {"backend": "nemo_speech_cpp", "model": "parakeet-vi"},
        "config": "full", "history_turns": 2, "profile_facts": {"secret": "private"},
        "provider": "gemini", "model": "gemini-2.5-flash", "latency_ms": 231,
        "tool_calls": [{"name": "policy_search", "result": {
            "decision": "answerable", "chunks": [{"text": "private policy excerpt"}],
        }}],
    })
    assert any("ASR" in line for line in log)
    assert any("Call Brief" in line for line in log)
    assert any("policy_search" in line for line in log)
    assert any("Chat TTFT · chưa đo" in line for line in log)
    assert any("Voice TTFA · không áp dụng" in line for line in log)
    assert "private" not in "\n".join(log)


def test_visible_log_displays_actual_metric_values() -> None:
    from scripts.streamlit_app import visible_log

    log = visible_log({"config": "full", "metrics": {
        "call_brief_loading_ms": 42, "chat_ttft_ms": 125,
        "chat_total_latency_ms": 523, "voice_ttfa_ms": 310,
    }})
    assert "Call Brief Loading Time · 42 ms" in log
    assert "Chat TTFT · 125 ms" in log
    assert "Chat Total Latency · 523 ms" in log
    assert "Voice TTFA · 310 ms" in log


def test_frontend_refuses_remote_plain_http(monkeypatch: pytest.MonkeyPatch) -> None:
    from scripts import streamlit_app

    monkeypatch.setattr(streamlit_app, "API_URL", "http://public.example.test")
    with pytest.raises(RuntimeError, match="HTTPS"):
        streamlit_app._post_turn("/turn/text", payload={})


def test_chat_bubble_escapes_user_and_agent_content(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from scripts import streamlit_app

    rendered: list[str] = []
    monkeypatch.setattr(streamlit_app.st, "markdown", lambda body, **kwargs: rendered.append(body))
    streamlit_app._chat_bubble("user", "<script>alert(1)</script>")
    streamlit_app._chat_bubble("assistant", "<img src=x onerror=alert(1)>")

    assert 'mc-message--user' in rendered[0]
    assert 'mc-message--agent' in rendered[1]
    assert "<script>" not in rendered[0]
    assert "&lt;script&gt;" in rendered[0]
    assert "<img src=x" not in rendered[1]
    assert "&lt;img src=x" in rendered[1]


def test_streamlit_chat_submission_uses_server_key(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from streamlit.testing.v1 import AppTest

    monkeypatch.setenv("GEMINI_API_KEY", "test-gemini-key")
    monkeypatch.setenv("AGENT_API_TOKEN", "test-agent-token")
    requests: list[dict] = []

    class FakeResponse:
        def __init__(self, data: dict | None = None) -> None:
            self.data = data

        def raise_for_status(self) -> None:
            pass

        def json(self) -> dict:
            return self.data or {
                "call_id": "00000000-0000-0000-0000-000000000001",
                "turn": 1,
                "customer_text": "xin chào", "agent_text": "Chào bạn!",
                "config": "full", "history_turns": 0, "profile_facts": {},
                "provider": "gemini", "model": "gemini-2.5-flash",
                "latency_ms": 12, "tool_calls": [],
            }

    class FakeClient:
        def __init__(self, **kwargs: object) -> None:
            pass

        def __enter__(self) -> FakeClient:
            return self

        def __exit__(self, *args: object) -> None:
            pass

        def post(self, url: str, **kwargs: object) -> FakeResponse:
            requests.append({"url": url, **kwargs})
            if url.endswith("/sessions/start"):
                return FakeResponse({
                    "call_id": "00000000-0000-0000-0000-000000000001",
                    "opening_message": "Chào anh Minh, tôi là trợ lý AI MemoriCall.",
                })
            return FakeResponse()

        def get(self, url: str, **kwargs: object) -> FakeResponse:
            return FakeResponse({
                "customer_profile": {"customer_id": "C004", "name": "Minh",
                                     "honorific": "anh"},
                "call_brief": {"last_contact": "2026-10-26",
                               "summary": "Khách hỏi về sản phẩm AirPure X.",
                               "next_action": "Xác nhận nhu cầu hiện tại."},
            })

    monkeypatch.setattr(httpx, "Client", FakeClient)
    app = AppTest.from_file(Path(__file__).resolve().parents[1] / "scripts/streamlit_app.py")
    app.run(timeout=30)
    assert not app.exception
    app.text_input[0].set_value("0952059972").run(timeout=30)
    app.chat_input[0].set_value("xin chào").run(timeout=30)
    assert not app.exception
    assert len(requests) == 2
    assert requests[0]["url"].endswith("/sessions/start")
    assert requests[0]["json"]["phone"] == "0952059972"
    assert requests[1]["json"]["call_id"] == "00000000-0000-0000-0000-000000000001"
    assert requests[1]["json"]["provider"] == "gemini"
    assert requests[1]["headers"] == {"X-Agent-Token": "test-agent-token"}
    rendered = "\n".join(element.value for element in app.markdown)
    assert 'mc-message--user' in rendered
    assert 'mc-message--agent' in rendered
    assert 'Trò chuyện với MemoriCall' in rendered
    assert rendered.index('Customer Profile') < rendered.index('Call Brief</div>')
    assert rendered.index('Call Brief</div>') < rendered.index('Nhật ký xử lý')
    assert 'C004' in rendered and 'Minh' in rendered and 'anh' in rendered
    assert 'Khách hỏi về sản phẩm AirPure X.' in rendered
    assert 'Xác nhận nhu cầu hiện tại.' in rendered
    assert 'Chào anh Minh, tôi là trợ lý AI MemoriCall.' in rendered
    next(button for button in app.button if button.label == "👍 Hữu ích").click().run(timeout=30)
    assert requests[-1]["url"].endswith("/feedback")
    assert requests[-1]["json"] == {
        "phone": "0952059972", "call_id": "00000000-0000-0000-0000-000000000001",
        "turn": 1, "rating": 1,
    }
