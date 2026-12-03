"""Text, audio file, or live microphone input into the real agent loop."""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path

from dotenv import load_dotenv


ROOT = Path(__file__).resolve().parents[1]


def microphone_audio(seconds: int, output: Path) -> Path:
    import sounddevice as sd
    import soundfile as sf

    if not 1 <= seconds <= 120:
        raise ValueError("Microphone duration must be 1..120 seconds")
    audio = sd.rec(seconds * 16000, samplerate=16000, channels=1, dtype="float32")
    sd.wait()
    output.parent.mkdir(parents=True, exist_ok=True)
    sf.write(output, audio, 16000)
    return output


def main() -> None:
    parser = argparse.ArgumentParser()
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--text")
    source.add_argument("--audio", type=Path)
    source.add_argument("--microphone", type=int, metavar="SECONDS")
    parser.add_argument("--phone", required=True)
    parser.add_argument("--provider", choices=["openai", "gemini"])
    parser.add_argument("--config", choices=["full", "baseline_no_memory"], default="full")
    parser.add_argument("--call-id", help="Reuse returned UUID for a follow-up turn")
    parser.add_argument("--channel", default="chat")
    parser.add_argument("--confirm-order", action="store_true")
    parser.add_argument("--delivery-address")
    parser.add_argument("--request-id", help="Stable UUID for safely retrying an order turn")
    parser.add_argument("--model-path", type=Path)
    parser.add_argument("--out", type=Path, default=ROOT / "results/live_turn.jsonl")
    args = parser.parse_args()
    load_dotenv(ROOT / ".env")
    from src.agent.runtime_profile import configure_process, resolve_profile

    profile, dsn = resolve_profile("live")
    configure_process(profile, dsn)
    from src.agent.live_system import LiveSystemAgent, ModelConfig
    from src.agent.mcp_gateway import LiveMCPGateway
    if args.confirm_order and not args.delivery_address:
        parser.error("--confirm-order requires --delivery-address")
    if args.text is not None:
        text, mode = args.text, "text"
    else:
        from src.agent.asr import ParakeetTranscriber

        model_path = args.model_path or Path(os.getenv(
            "PARAKEET_MODEL_PATH", str(ROOT / "models/parakeet-ctc-0.6b-Vietnamese/parakeet-ctc-0.6b-vi.nemo")
        ))
        audio_path = args.audio or microphone_audio(args.microphone, ROOT / "results/microphone_input.wav")
        text = ParakeetTranscriber(model_path).transcribe(audio_path)
        mode = "audio_file" if args.audio else "microphone"
    with LiveMCPGateway(dsn) as gateway:
        agent = LiveSystemAgent(dsn, ModelConfig.from_env(args.provider), args.phone,
                                call_id=args.call_id, channel=args.channel,
                                config=args.config, mcp_gateway=gateway)
        try:
            result = agent.run_turn(text, input_mode=mode,
                                    confirm_order=args.confirm_order,
                                    delivery_address=args.delivery_address,
                                    request_id=args.request_id)
        except RuntimeError as exc:
            print(json.dumps({"status": "failed", "provider": agent.model.provider,
                              "model": agent.model.model, "error": str(exc)}, ensure_ascii=False))
            raise SystemExit(2) from None
    args.out.parent.mkdir(parents=True, exist_ok=True)
    with args.out.open("a", encoding="utf-8") as stream:
        stream.write(json.dumps(result, ensure_ascii=False, default=str) + "\n")
    print(json.dumps(result, ensure_ascii=False, default=str))


if __name__ == "__main__":
    main()
