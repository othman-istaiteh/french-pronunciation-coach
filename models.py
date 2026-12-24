"""The two speech models. Both are downloaded from Hugging Face on first use."""

import io
import wave

import numpy as np
import torch
from huggingface_hub import hf_hub_download
from piper_tts import PiperVoice
from transformers import Wav2Vec2ForCTC, Wav2Vec2Processor


class Recogniser:
    """Speech to IPA."""

    NAME = "Cnam-LMSSC/wav2vec2-french-phonemizer"
    REVISION = "12cd9dbad43d19ccebfe89041a7aad2df7133230"

    def __init__(self):
        self.processor = Wav2Vec2Processor.from_pretrained(self.NAME, revision=self.REVISION)
        self.model = Wav2Vec2ForCTC.from_pretrained(self.NAME, revision=self.REVISION).eval()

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
    FILE = "fr/fr_FR/siwis/medium/fr_FR-siwis-medium.onnx"

    def __init__(self):
        config = hf_hub_download(self.REPO, self.FILE + ".json", revision=self.REVISION)
        model = hf_hub_download(self.REPO, self.FILE, revision=self.REVISION)
        self.voice = PiperVoice.load(model, config_path=config)

    def speak(self, text: str) -> bytes:
        """Returns a WAV file."""
        out = io.BytesIO()
        with wave.open(out, "wb") as wav:
            self.voice.synthesize_wav(text, wav)
        return out.getvalue()
