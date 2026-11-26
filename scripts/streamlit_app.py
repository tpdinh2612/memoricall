"""Dark Streamlit UI for the live telesales agent."""

from __future__ import annotations

import base64
import os
import re
from base64 import b64encode
from hmac import compare_digest
from html import escape
from pathlib import Path
from urllib.parse import urlsplit

import httpx
import streamlit as st
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]
load_dotenv(ROOT / ".env")
API_URL = os.getenv("AGENT_API_BASE_URL", "http://127.0.0.1:8001").rstrip("/")
LOGO = ROOT / "src/agent/static/memoricall-mark.svg"


def model_options() -> dict[str, tuple[str, bool]]:
    """Show deployed model IDs without exposing provider credentials."""
    gemini = os.getenv("GEMINI_MODEL", "gemini-3.1-flash-lite")
    gpt = os.getenv("OPENAI_MODEL", "gpt-6-luna")
    remote_available = {p.strip() for p in os.getenv("AVAILABLE_MODELS", "").split(",")}
    return {
        "gemini": (gemini, "gemini" in remote_available or bool(os.getenv("GEMINI_API_KEY"))),
        "openai": (gpt, "openai" in remote_available or bool(os.getenv("OPENAI_API_KEY"))),
    }


def visible_log(result: dict) -> list[str]:
    """Build an operational log from observed API results, without model reasoning or PII."""
    lines = []
    asr = result.get("asr")
    if asr:
        lines.append(
            f"ASR · {asr.get('backend', 'unknown')} · "
            f"{asr.get('model') or 'server model'} · xong"
        )
    else:
        lines.append("Input · văn bản · xong")
    if result.get("config") == "full":
        lines.append(
            f"Call Brief · {result.get('history_turns', 0)} lượt trước, "
            f"{len(result.get('profile_facts') or {})} thông tin hồ sơ"
        )
    else:
        lines.append(f"Lịch sử phiên này · {result.get('history_turns', 0)} lượt")
    path = result.get("path")
    if path in {"simple", "memory", "business_tool"}:
        lines.append(f"Fast Path · {path} · xong")
    else:
        lines.append(f"Model · {result.get('provider', '?')}/{result.get('model', '?')} · đã xử lý")
    for call in result.get("tool_calls") or []:
        name = call.get("name", "unknown")
        tool_result = call.get("result") or {}
        if name == "policy_search":
            decision = tool_result.get("decision", "unknown")
            detail = (
                decision if decision in {"answerable", "needs_clarification", "abstain"}
                else "unknown"
            )
            chunks = tool_result.get("chunks") or []
            detail += f" · {len(chunks)} đoạn chính sách"
        else:
            detail = "lỗi" if tool_result.get("error") else "xong"
        lines.append(f"Tool · {name} · {detail}")
    metrics = result.get("metrics") or {}
    for label, key in (
        ("Call Brief Loading Time", "call_brief_loading_ms"),
        ("Chat TTFT", "chat_ttft_ms"),
        ("Chat Total Latency", "chat_total_latency_ms"),
        ("Voice TTFA", "voice_ttfa_ms"),
    ):
        value = metrics.get(key)
        lines.append(f"{label} · {value} ms" if isinstance(value, (int, float))
                     else f"{label} · chưa đo")
    return lines


def _post_turn(path: str, *, payload: dict | None = None, wav: bytes | None = None) -> dict:
    parsed = urlsplit(API_URL)
    if parsed.scheme != "https" and not (
        parsed.scheme == "http" and parsed.hostname in {"127.0.0.1", "localhost", "::1"}
    ):
        raise RuntimeError("AGENT_API_BASE_URL từ xa phải dùng HTTPS")
    token = os.getenv("AGENT_API_TOKEN", "")
    if not token:
        raise RuntimeError("Thiếu AGENT_API_TOKEN trong .env của máy chạy Streamlit")
    headers = {"X-Agent-Token": token}
    try:
        with httpx.Client(timeout=httpx.Timeout(420.0, connect=10.0)) as client:
            if wav is None:
                response = client.post(f"{API_URL}{path}", headers=headers, json=payload)
            else:
                response = client.post(
                    f"{API_URL}{path}", headers=headers, data=payload,
                    files={"audio": ("microphone.wav", wav, "audio/wav")},
                )
            response.raise_for_status()
            return response.json()
    except httpx.HTTPStatusError as exc:
        try:
            detail = exc.response.json().get("detail", "Lỗi từ agent API")
        except ValueError:
            detail = "Lỗi từ agent API"
        raise RuntimeError(f"Agent API HTTP {exc.response.status_code}: {detail}") from None
    except (httpx.HTTPError, ValueError) as exc:
        raise RuntimeError(f"Không kết nối được agent API: {type(exc).__name__}") from None


def _init_state() -> None:
    for key, default in {
        "messages": [], "call_id": None, "last_turn": None, "logs": [], "audio_seq": 0,
    }.items():
        if key not in st.session_state:
            st.session_state[key] = default


def _logo_data_uri() -> str:
    return "data:image/svg+xml;base64," + b64encode(LOGO.read_bytes()).decode("ascii")


def _chat_bubble(role: str, content: str) -> None:
    """Render escaped conversation text with a stable left/right layout."""
    is_user = role == "user"
    label = "Bạn" if is_user else "MemoriCall"
    avatar = "B" if is_user else f'<img src="{_logo_data_uri()}" alt="">'
    safe_content = escape(content).replace("\n", "<br>")
    side = "user" if is_user else "agent"
    st.markdown(
        f'<div class="mc-message mc-message--{side}">'
        f'<div class="mc-avatar" aria-hidden="true">{avatar}</div>'
        f'<div class="mc-message-body"><div class="mc-speaker">{label}</div>'
        f'<div class="mc-bubble">{safe_content}</div></div></div>',
        unsafe_allow_html=True,
    )


def main() -> None:
    st.set_page_config(page_title="MemoriCall · Telesale agent", page_icon="☎️",
                       layout="wide", initial_sidebar_state="expanded")
    st.markdown("""
    <style>
    :root { color-scheme: dark; }
    .stApp {background: #0a151a; color: #ecf4f2;}
    [data-testid="stSidebar"] {background: #102126; border-right: 1px solid #254046;}
    [data-testid="stHeader"] {background: transparent;}
    .block-container {max-width: 1540px; padding-top: 2.5rem;}
    .mc-brand {display: flex; gap: 12px; align-items: center; margin: 5px 0 22px;}
    .mc-brand img {width: 44px; height: 44px; border-radius: 13px;}
    .mc-brand strong {display: block; font-size: 1.3rem; line-height: 1.1;
                      letter-spacing: -.035em; color: #f5faf8;}
    .mc-brand span {display: block; margin-top: 4px; font-size: .78rem; color: #a8c1be;}
    .mc-eyebrow {font-size: .72rem; font-weight: 700; letter-spacing: .14em;
                 text-transform: uppercase; color: #6bd0bd;}
    .mc-heading {font-size: clamp(1.65rem, 3vw, 2.4rem); font-weight: 700;
                 letter-spacing: -.04em; line-height: 1.16; margin: 7px 0 4px;}
    .mc-subtle {color: #a8bdbb; font-size: .91rem; margin-bottom: 18px;}
    .mc-empty {border: 1px dashed #36565a; border-radius: 20px; background: #102329;
               padding: 32px; margin: 24px 0; max-width: 680px;}
    .mc-empty img {width: 42px; height: 42px; margin-bottom: 12px;}
    .mc-empty strong {display: block; font-size: 1.12rem; color: #f5faf8;}
    .mc-empty p {color: #aac1bf; margin: 8px 0 0; line-height: 1.55;}
    .mc-message {display: flex; align-items: flex-end; gap: 10px; margin: 17px 0; width: 100%;}
    .mc-message--user {flex-direction: row-reverse;}
    .mc-message-body {max-width: min(78%, 680px); min-width: 0;}
    .mc-message--user .mc-message-body {text-align: right;}
    .mc-avatar {flex: 0 0 32px; height: 32px; width: 32px; border-radius: 10px;
                background: #244147; color: #e7faf4; display: grid; place-items: center;
                font-weight: 700; font-size: .82rem;}
    .mc-avatar img {width: 32px; height: 32px; border-radius: 10px;}
    .mc-speaker {font-size: .72rem; font-weight: 700; color: #99b5b1; margin-bottom: 5px;}
    .mc-bubble {display: inline-block; max-width: 100%; text-align: left; padding: 12px 16px;
                border: 1px solid #2b4a4e; border-radius: 18px 18px 18px 5px;
                background: #183038; color: #f0f7f5; line-height: 1.58; overflow-wrap: anywhere;}
    .mc-message--user .mc-bubble {background: #0e615f; border-color: #25827a;
                border-radius: 18px 18px 5px 18px; color: #fff;}
    .mc-log-title {font-weight: 700; font-size: 1.02rem; margin: 4px 0 0;}
    .mc-log-hint {color: #9eb8b4; font-size: .8rem; margin: 2px 0 14px;}
    .stButton > button[kind="primary"] {background: #38bda9; border-color: #38bda9;
                color: #071e20; font-weight: 700;}
    .stButton > button {border-radius: 10px; min-height: 42px;}
    .stButton > button:focus-visible, input:focus-visible {
      outline: 2px solid #74dfcf; outline-offset: 2px;
    }
    [data-testid="stChatInput"] {border-color: #34585a;}
    /* Sidebar is a separate viewport; keep the log column in view while chat grows. */
    [data-testid="stSidebar"] {height: 100vh; overflow-y: auto;}
    [data-testid="stHorizontalBlock"]:has(.mc-log-title)
      > [data-testid="stColumn"]:last-child {
      position: sticky; top: 1rem; align-self: flex-start;
      max-height: calc(100vh - 2rem); overflow-y: auto;
    }
    @media (max-width: 800px) {
      .block-container {padding-top: 1.4rem;}
      .mc-message-body {max-width: 86%;}
      .mc-empty {padding: 22px;}
      [data-testid="stHorizontalBlock"]:has(.mc-log-title)
        > [data-testid="stColumn"]:last-child {
        position: static; max-height: none; overflow: visible;
      }
    }
    </style>""", unsafe_allow_html=True)
    access_password = os.getenv("WEB_ACCESS_PASSWORD", "")
    if access_password:
        entered = st.text_input("Mật khẩu truy cập bản demo", type="password")
        if not compare_digest(entered, access_password):
            st.info("Nhập mật khẩu để mở giao diện tư vấn.")
            return
    _init_state()
    logo = _logo_data_uri()

    with st.sidebar:
        st.markdown(
            f'<div class="mc-brand"><img src="{logo}" alt="">'
            '<div><strong>MemoriCall</strong><span>Không gian tư vấn khách hàng</span></div></div>',
            unsafe_allow_html=True,
        )
        st.caption("THIẾT LẬP CUỘC GỌI")
        phone = st.text_input("Số điện thoại khách", placeholder="0xxxxxxxxx", max_chars=10,
                              help="Bắt buộc để tìm đúng lịch sử và Call Brief của khách.")
        choices = model_options()
        providers = list(choices)
        selected = st.selectbox(
            "Mô hình trả lời", providers,
            format_func=lambda p: f"{'Gemini' if p == 'gemini' else 'GPT'} · {choices[p][0]}"
            + ("" if choices[p][1] else " · chưa cấu hình"),
        )
        with st.expander("Chế độ thử nghiệm", expanded=False):
            config = st.radio("Bộ nhớ", ["full", "baseline_no_memory"],
                              format_func=lambda c: "Có bộ nhớ xuyên phiên" if c == "full"
                              else "Không nhớ xuyên phiên")
            st.caption("Cả hai chế độ vẫn dùng RAG; chỉ lịch sử xuyên phiên thay đổi.")
        session_key = (phone, config)
        if st.session_state.get("session_key") != session_key:
            st.session_state.session_key = session_key
            st.session_state.call_id = None
            st.session_state.last_turn = None
            st.session_state.messages = []
            st.session_state.logs = []
        if not choices[selected][1]:
            st.warning(
                f"Chưa cấu hình key cho {selected}. Chọn mô hình khác hoặc thêm key vào .env."
            )
        tts_enabled = st.checkbox("Đọc câu trả lời bằng giọng nói", value=False)
        tts_gender = st.selectbox("Giọng tư vấn viên", ["f", "m"],
                                  format_func=lambda value: "Nữ" if value == "f" else "Nam")
        tts_region = st.selectbox("Vùng giọng", ["bac", "trung", "nam"],
                                  format_func=lambda value: {"bac": "Bắc", "trung": "Trung",
                                                             "nam": "Nam"}[value])
        if st.button("Cuộc gọi mới", use_container_width=True):
            st.session_state.call_id = None
            st.session_state.last_turn = None
            st.session_state.messages = []
            st.session_state.logs = []
            st.rerun()
        with st.expander("Thông tin kỹ thuật", expanded=False):
            st.caption("API key được đọc từ .env trên máy chủ.")
            asr_backend = os.getenv("ASR_BACKEND", "local_nemo")
            st.caption(f"ASR: {asr_backend}")
            if asr_backend == "nemo_speech_cpp" and not os.getenv("NEMO_SPEECH_CPP_URL"):
                st.warning("Thiếu NEMO_SPEECH_CPP_URL trên máy chạy agent API.")

    main_col, log_col = st.columns([3.3, 1.2], gap="large")
    with main_col:
        st.markdown('<div class="mc-eyebrow">TƯ VẤN TRỰC TIẾP</div>'
                    '<div class="mc-heading">Trò chuyện với MemoriCall</div>'
                    '<div class="mc-subtle">Nhắn tin hoặc ghi âm để bắt đầu cuộc tư vấn.</div>',
                    unsafe_allow_html=True)
        if not st.session_state.messages:
            st.markdown(
                f'<div class="mc-empty"><img src="{logo}" alt="">'
                '<strong>Xin chào, tôi là MemoriCall</strong>'
                '<p>Tôi có thể hỗ trợ thông tin sản phẩm và chính sách. '
                'Nhập số điện thoại khách ở thanh bên, rồi gửi tin nhắn đầu tiên.</p></div>',
                unsafe_allow_html=True,
            )
        for message in st.session_state.messages:
            _chat_bubble(message["role"], message["content"])
        if st.session_state.last_turn and st.session_state.call_id:
            st.caption("Đánh giá câu trả lời gần nhất")
            positive, negative, spacer = st.columns([1, 1, 3])
            rating = 1 if positive.button("👍 Hữu ích", use_container_width=True) else None
            if negative.button("👎 Chưa đúng", use_container_width=True):
                rating = -1
            if rating is not None:
                try:
                    _post_turn("/feedback", payload={
                        "phone": phone, "call_id": st.session_state.call_id,
                        "turn": st.session_state.last_turn, "rating": rating,
                    })
                    st.toast("Đã ghi nhận đánh giá")
                except RuntimeError as exc:
                    st.error(str(exc))
        with st.expander("Gửi câu hỏi bằng giọng nói", expanded=False):
            recording = st.audio_input("Ghi âm câu hỏi", sample_rate=16000,
                                       key=f"mic_{st.session_state.audio_seq}")
            send_audio = st.button("Gửi ghi âm", disabled=recording is None,
                                   type="primary", use_container_width=True)
        typed = st.chat_input("Nhập tin nhắn cho MemoriCall…")

    with log_col:
        st.markdown('<div class="mc-log-title">Nhật ký xử lý</div>'
                    '<div class="mc-log-hint">Các bước quan sát được trong lượt gần nhất</div>',
                    unsafe_allow_html=True)
        log_box = st.container(height=390, border=True)
        with log_box:
            if not st.session_state.logs:
                st.caption("Log sẽ xuất hiện sau lượt trả lời đầu tiên.")
            for line in st.session_state.logs:
                st.text(line)

    if not (typed or send_audio):
        return
    if not re.fullmatch(r"0[0-9]{9}", phone):
        st.error("Số điện thoại phải gồm 10 chữ số và bắt đầu bằng 0.")
        return
    if not choices[selected][1]:
        st.error("Model đã chọn chưa có API key trong .env của máy chủ.")
        return

    payload = {"phone": phone, "provider": selected, "config": config,
               "call_id": st.session_state.call_id, "tts_enabled": tts_enabled,
               "tts_region": tts_region, "tts_gender": tts_gender}
    if typed:
        payload["text"] = typed
    with main_col:
        with st.status("Đang xử lý câu hỏi…", expanded=True) as status:
            if send_audio:
                st.write("ASR · gửi WAV 16 kHz tới agent API")
            else:
                st.write("Input · nhận văn bản")
            st.write("Call Brief · nạp lịch sử theo chế độ bộ nhớ")
            st.write("Agent · đang định tuyến và xử lý")
            try:
                result = _post_turn(
                    "/turn/audio" if send_audio else "/turn/text", payload=payload,
                    wav=recording.getvalue() if send_audio and recording else None,
                )
            except RuntimeError as exc:
                status.update(label="Lượt xử lý thất bại", state="error")
                st.error(str(exc))
                return
            status.update(label="Đã trả lời", state="complete", expanded=False)

    user_text = result.get("customer_text", typed or "[Ghi âm]")
    st.session_state.messages.extend([
        {"role": "user", "content": user_text},
        {"role": "assistant", "content": result.get("agent_text", "")},
    ])
    st.session_state.call_id = result.get("call_id")
    st.session_state.last_turn = result.get("turn")
    st.session_state.logs = visible_log(result)
    audio_b64 = result.get("tts_wav_base64")
    if audio_b64:
        st.audio(base64.b64decode(audio_b64), format="audio/wav", autoplay=True)
    if send_audio:
        st.session_state.audio_seq += 1
    st.rerun()


if __name__ == "__main__":
    main()
