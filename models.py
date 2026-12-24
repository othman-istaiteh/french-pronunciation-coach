"""The two speech models. Both are downloaded from Hugging Face on first use."""

import io
import wave
from pathlib import Path

import numpy as np
import torch
from huggingface_hub import hf_hub_download
from piper_tts import PiperVoice
from transformers import Wav2Vec2ForCTC, Wav2Vec2Processor


def download(repo: str, revision: str, files: list[str]) -> list[str]:
    """Paths to the files. Once they are on disk this needs no internet connection."""
    return [hf_hub_download(repo, file, revision=revision) for file in files]


class Recogniser:
    """Speech to IPA.

    Version 1 of this model garbles every phrase with "aujourd'hui". Version 2 is
    about as good otherwise, but its licence is non-commercial (CC BY-NC 4.0).
    hugofara/wavlm-base-plus-phonemizer-fr-it allows commercial use, but it did worse
    on real French speakers and stops writing partway through longer recordings.
    """

    REPO = "Cnam-LMSSC/wav2vec2-french-phonemizer-v2"
    REVISION = "3f8280323ae80391119991e4937b4503dc3f056d"
    FILES = [
        "config.json",
        "model.safetensors",
        "preprocessor_config.json",
        "vocab.json",
        "tokenizer_config.json",
        "special_tokens_map.json",
        "added_tokens.json",
    ]

    def __init__(self):
        folder = Path(download(self.REPO, self.REVISION, self.FILES)[0]).parent
        self.processor = Wav2Vec2Processor.from_pretrained(folder)
        self.model = Wav2Vec2ForCTC.from_pretrained(folder).eval()

    def transcribe(self, audio: np.ndarray) -> str:
        """Takes 16 kHz mono audio."""
        inputs = self.processor(audio, sampling_rate=16_000, return_tensors="pt")
        with torch.inference_mode():
            logits = self.model(inputs.input_values).logits
        return self.processor.batch_decode(logits.argmax(dim=-1))[0]


class Voice:
    """French text to speech."""

    REPO = "rhasspy/piper-voices"
    REVISION = "97f2183611472245675bc257b5849a85ad0e853e"
    FILES = [
        "fr/fr_FR/siwis/medium/fr_FR-siwis-medium.onnx",
        "fr/fr_FR/siwis/medium/fr_FR-siwis-medium.onnx.json",
    ]

    def __init__(self):
        model, config = download(self.REPO, self.REVISION, self.FILES)
        self.voice = PiperVoice.load(model, config_path=config)

    def speak(self, text: str) -> bytes:
        """Returns a WAV file."""
        out = io.BytesIO()
        with wave.open(out, "wb") as wav:
            self.voice.synthesize_wav(text, wav)
        return out.getvalue()
