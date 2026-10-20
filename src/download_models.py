import os
import sys
from pathlib import Path
from huggingface_hub import snapshot_download

MODELS_DIR = Path(__file__).resolve().parent.parent / "models"
MODELS_DIR.mkdir(parents=True, exist_ok=True)

MODELS = [
    {
        "repo_id": "nvidia/parakeet-ctc-0.6b-Vietnamese",
        "local_name": "parakeet-ctc-0.6b-Vietnamese",
        "allow_patterns": ["*.nemo", "*.json", "*.txt", "*.bin", "*.lexicon", "README.md", "*.yaml"],
    },
    {
        "repo_id": "openai/whisper-large-v3-turbo",
        "local_name": "whisper-large-v3-turbo",
        "allow_patterns": ["*.json", "*.safetensors", "*.txt", "*.model", "README.md"],
    },
    {
        "repo_id": "vinai/PhoWhisper-large",
        "local_name": "PhoWhisper-large",
        "allow_patterns": ["*.json", "*.safetensors", "*.bin", "*.txt", "*.model", "README.md"],
    },
]

def download_models():
    print(f"=== Target Models Directory: {MODELS_DIR} ===")
    for m in MODELS:
        repo_id = m["repo_id"]
        target_path = MODELS_DIR / m["local_name"]
        print(f"\n[INFO] Downloading/Verifying: {repo_id} -> {target_path}")
        try:
            snapshot_download(
                repo_id=repo_id,
                local_dir=str(target_path),
                allow_patterns=m.get("allow_patterns"),
                resume_download=True,
            )
            print(f"[SUCCESS] Downloaded: {repo_id}")
        except Exception as e:
            print(f"[ERROR] Failed to download {repo_id}: {e}", file=sys.stderr)

if __name__ == "__main__":
    download_models()
