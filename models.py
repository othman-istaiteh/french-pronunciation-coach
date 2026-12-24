"""The two speech models. Both are downloaded from Hugging Face on first use."""

import io
import wave
from pathlib import Path

import numpy as np
import torch
from huggingface_hub import hf_hub_download
from piper_tts import PiperVoice
from transformers import Wav2Vec2CTCTokenizer, Wav2Vec2FeatureExtractor, WavLMForCTC


def download(repo: str, revision: str, files: list[str]) -> list[str]:
    """Paths to the files. Once they are on disk this needs no internet connection."""
    return [hf_hub_download(repo, file, revision=revision) for file in files]


class FrenchItalianWavLM(WavLMForCTC):
    """WavLM whose last layer also takes the language: 0 for French, 1 for Italian."""

    def __init__(self, config):
        super().__init__(config)
        self.lm_head = torch.nn.Linear(config.hidden_size + 1, config.vocab_size)

    def french_logits(self, audio: torch.Tensor) -> torch.Tensor:
        hidden = self.wavlm(audio).last_hidden_state
        return self.lm_head(torch.nn.functional.pad(hidden, (0, 1)))  # adds the 0


class Recogniser:
    """Speech to IPA.

    Chosen by comparing seven models on tests/phrases.csv, with and without noise.
    Cnam-LMSSC/wav2vec2-french-phonemizer-v2 is about as good, but non-commercial.
    """

    REPO = "hugofara/wavlm-base-plus-phonemizer-fr-it"
    REVISION = "ea4351a11f38760fb73b3c825c6ca376c69341da"
    FILES = ["config.json", "model.safetensors", "preprocessor_config.json", "vocab.json"]

    def __init__(self):
        folder = Path(download(self.REPO, self.REVISION, self.FILES)[0]).parent
        self.extractor = Wav2Vec2FeatureExtractor.from_pretrained(folder)
        self.tokenizer = Wav2Vec2CTCTokenizer(folder / "vocab.json", unk_token="[UNK]", pad_token="[PAD]")
        self.model = FrenchItalianWavLM.from_pretrained(folder).eval()

    def transcribe(self, audio: np.ndarray) -> str:
        """Takes 16 kHz mono audio."""
        inputs = self.extractor(audio, sampling_rate=16_000, return_tensors="pt")
        with torch.inference_mode():
            logits = self.model.french_logits(inputs.input_values)
        return self.tokenizer.decode(logits[0].argmax(dim=-1))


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
