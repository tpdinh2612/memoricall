import os
from pathlib import Path
from typing import Union, List, Optional, Tuple, Dict
import numpy as np
import torch
import torchaudio

from .config import MHUBERT_MODEL_PATH, ASR_SAMPLE_RATE


class MHuBERTAccentModule:
    """
    Multilingual HuBERT Accent & Discrete Speech Unit Extractor (utter-project/mHuBERT-147).

    Implements Section 2 of INSTRUCTION.md:
    1. Trích xuất discrete speech units từ âm thanh chuẩn bằng utter-project/mHuBERT-147 để
       làm content bottleneck độc lập với âm sắc người nói.
    2. Trích xuất Accent Embedding và phân tích độ tương đồng ngữ điệu/khẩu âm (Accent Fidelity)
       so với các mẫu giọng vùng miền (L1/L2) phục vụ việc kiểm thử khả năng chống chịu của mô hình ASR.
    """

    def __init__(
        self,
        model_path: Path = MHUBERT_MODEL_PATH,
        device: Optional[str] = None,
        layer: int = 9
    ):
        self.model_path = Path(model_path)
        self.device = device or ("cuda" if torch.cuda.is_available() else "cpu")
        self.layer = layer
        self.model = None
        self.extractor = None
        self.faiss_index = None

    def load_model(self):
        """Loads local utter-project/mHuBERT-147 model, extractor, and Faiss cluster index."""
        if self.model is not None:
            return

        print(f"[mHuBERT] Loading utter-project/mHuBERT-147 from {self.model_path} on {self.device}...", flush=True)
        from transformers import Wav2Vec2FeatureExtractor, HubertModel

        self.extractor = Wav2Vec2FeatureExtractor.from_pretrained(
            str(self.model_path),
            local_files_only=True
        )
        self.model = HubertModel.from_pretrained(
            str(self.model_path),
            local_files_only=True
        ).to(self.device)
        self.model.eval()

        # Load Faiss discrete unit quantization index if available
        index_file = self.model_path / "mhubert147_faiss.index"
        if index_file.exists():
            try:
                import faiss
                print(f"[mHuBERT] Loading Faiss discrete unit index from {index_file.name}...", flush=True)
                self.faiss_index = faiss.read_index(str(index_file))
                print(f"[mHuBERT] Faiss index loaded (ntotal: {self.faiss_index.ntotal}, dim: {self.faiss_index.d}).", flush=True)
            except Exception as e:
                print(f"[mHuBERT Warning] Failed to load Faiss index: {e}", flush=True)
                self.faiss_index = None

        print("[mHuBERT] utter-project/mHuBERT-147 initialized successfully.", flush=True)

    def _prepare_audio(self, audio_input: Union[str, Path, np.ndarray, torch.Tensor], sr: int = 16000) -> torch.Tensor:
        """Loads and normalizes audio into single-channel 16kHz tensor."""
        if isinstance(audio_input, (str, Path)):
            wav, in_sr = torchaudio.load(str(audio_input))
            if wav.shape[0] > 1:
                wav = torch.mean(wav, dim=0, keepdim=True)
            if in_sr != 16000:
                resampler = torchaudio.transforms.Resample(orig_freq=in_sr, new_freq=16000)
                wav = resampler(wav)
            return wav.squeeze(0)
        elif isinstance(audio_input, np.ndarray):
            wav = torch.from_numpy(audio_input.astype(np.float32))
            if sr != 16000:
                resampler = torchaudio.transforms.Resample(orig_freq=sr, new_freq=16000)
                wav = resampler(wav.unsqueeze(0)).squeeze(0)
            return wav
        elif isinstance(audio_input, torch.Tensor):
            wav = audio_input.float()
            if sr != 16000:
                resampler = torchaudio.transforms.Resample(orig_freq=sr, new_freq=16000)
                wav = resampler(wav.unsqueeze(0)).squeeze(0)
            return wav
        else:
            raise ValueError(f"Unsupported audio input type: {type(audio_input)}")

    def extract_hidden_representations(
        self,
        audio_input: Union[str, Path, np.ndarray, torch.Tensor],
        sr: int = 16000
    ) -> torch.Tensor:
        """
        Extracts frame-level hidden representations from mHuBERT at specified layer.
        Returns: Tensor of shape (1, num_frames, 768)
        """
        self.load_model()
        wav = self._prepare_audio(audio_input, sr=sr)
        inputs = self.extractor(wav.numpy(), sampling_rate=16000, return_tensors="pt")
        inputs = {k: v.to(self.device) for k, v in inputs.items()}

        with torch.no_grad():
            outputs = self.model(**inputs, output_hidden_states=True)
            # Hidden layer representation (default layer 9: rich phonetic abstraction)
            layer_idx = min(self.layer, len(outputs.hidden_states) - 1)
            hidden_states = outputs.hidden_states[layer_idx]

        return hidden_states

    def extract_discrete_tokens(
        self,
        audio_input: Union[str, Path, np.ndarray, torch.Tensor],
        sr: int = 16000
    ) -> List[int]:
        """
        Quantizes mHuBERT frame representations into discrete phonetic speech tokens
        using the 147-language cluster index.
        Returns: List of discrete unit integers [u_1, u_2, ..., u_T]
        """
        hidden = self.extract_hidden_representations(audio_input, sr=sr)
        features_np = hidden.squeeze(0).cpu().numpy().astype(np.float32)

        if self.faiss_index is not None:
            # Query Faiss index for 1-nearest neighbor cluster ID per frame
            _, indices = self.faiss_index.search(features_np, 1)
            tokens = indices.squeeze(-1).tolist()
            return tokens
        else:
            # Fallback pseudo-quantization if Faiss index is unavailable
            norm_features = features_np / (np.linalg.norm(features_np, axis=-1, keepdims=True) + 1e-9)
            quantized = np.argmax(norm_features[:, :100], axis=-1)
            return quantized.tolist()

    def extract_accent_embedding(
        self,
        audio_input: Union[str, Path, np.ndarray, torch.Tensor],
        sr: int = 16000
    ) -> np.ndarray:
        """
        Extracts pooled accent/regional embedding vector from mHuBERT representations.
        Returns: 768-dimensional normalized accent vector.
        """
        hidden = self.extract_hidden_representations(audio_input, sr=sr)
        # Global average pooling across time frames
        pooled = torch.mean(hidden.squeeze(0), dim=0).cpu().numpy()
        norm = np.linalg.norm(pooled)
        return pooled / (norm + 1e-9)

    def compute_accent_similarity(
        self,
        audio_a: Union[str, Path, np.ndarray, torch.Tensor],
        audio_b: Union[str, Path, np.ndarray, torch.Tensor],
        sr: int = 16000
    ) -> float:
        """
        Computes cosine similarity between accent representations of two speech clips.
        Range: [-1.0, 1.0] where 1.0 indicates identical accent/timbre structure.
        """
        emb_a = self.extract_accent_embedding(audio_a, sr=sr)
        emb_b = self.extract_accent_embedding(audio_b, sr=sr)
        sim = float(np.dot(emb_a, emb_b))
        return round(sim, 4)

    def analyze_accent_fidelity(
        self,
        synthesized_audio: Union[str, Path, np.ndarray, torch.Tensor],
        reference_accent_audio: Optional[Union[str, Path, np.ndarray, torch.Tensor]] = None,
        sr: int = 16000
    ) -> Dict[str, Union[int, float, List[int]]]:
        """
        Analyzes synthesized speech turn against target regional reference using mHuBERT-147:
        - Discrete speech units (content tokens)
        - Token sequence length
        - Accent fidelity / similarity score (if reference audio provided)
        """
        tokens = self.extract_discrete_tokens(synthesized_audio, sr=sr)
        result = {
            "mhubert_token_count": len(tokens),
            "mhubert_sample_tokens": tokens[:10] if len(tokens) > 10 else tokens
        }

        if reference_accent_audio is not None:
            sim = self.compute_accent_similarity(synthesized_audio, reference_accent_audio, sr=sr)
            result["accent_similarity"] = sim

        return result
