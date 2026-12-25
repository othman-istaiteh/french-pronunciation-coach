"""The two speech models. Both are downloaded from Hugging Face on first use."""

import hashlib
import io
import os
import sys
import wave
from pathlib import Path

# Both libraries report their use to their makers unless this is set before they start.
os.environ["ORT_DISABLE_TELEMETRY"] = "1"
os.environ["HF_HUB_DISABLE_TELEMETRY"] = "1"

import numpy as np
from piper_tts import PiperVoice, SynthesisConfig

if not hasattr(sys, "getandroidapilevel"):  # the Android app brings its models along, see android/python/phone.py
    import torch
    from huggingface_hub import hf_hub_download
    from transformers import Wav2Vec2ForCTC, Wav2Vec2Processor


# A damaged model can load without an error, and then it hears nothing.
SHA256 = {
    "model.safetensors": "430bb9d173c147665cd6dd92c494c086426786f29964570eb200fba300bc90ca",
    "fr_FR-siwis-medium.onnx": "b1d946fd68d0347155fa59bce0a018924abbef3c1561181db45ca463d83963ef",
}


def download(repo: str, revision: str, files: list[str]) -> list[str]:
    """Paths to the files. Once they are on disk this needs no internet connection."""
    paths = [hf_hub_download(repo, file, revision=revision) for file in files]
    for path in paths:
        if (known := SHA256.get(Path(path).name)) and known != sha256(path):
            raise ValueError(f"{path} is damaged")
    return paths


def sha256(path: str) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as file:
        while block := file.read(1 << 20):
            digest.update(block)
    return digest.hexdigest()


SECOND_LOOK = Path(__file__).with_name("second_look.npz")
NASAL = "\u0303"  # the tilde of /ɑ̃/, which the recogniser writes as a symbol of its own
SILENT = "[PAD]"
# What the recogniser hears, and what may really have been said.
SWAPS = [("ɑ̃", "ɔ̃"), ("ɔ̃", "ɑ̃"), ("y", "u")]


class Recogniser:
    """Speech to IPA.

    Version 1 of this model garbles every phrase with "aujourd'hui". Version 2 is
    about as good otherwise. Its licence is non-commercial (CC BY-NC 4.0), and so is
    the model that both versions were made from.
    hugofara/wavlm-base-plus-phonemizer-fr-it has a freer licence, but it did worse on
    real French speakers and stops writing partway through longer recordings.
    """

    REPO = "Cnam-LMSSC/wav2vec2-french-phonemizer-v2"
    REVISION = "3f8280323ae80391119991e4937b4503dc3f056d"
    MIDDLE_LAYERS = (4, 6)
    FILES = [
        "config.json",
        "model.safetensors",
        "preprocessor_config.json",
        "vocab.json",
        "tokenizer_config.json",
        "special_tokens_map.json",
        "added_tokens.json",
    ]

    def __init__(self, second_look: Path | None = SECOND_LOOK):
        # With a thread for every core, a check takes ten times as long as soon as another program is busy.
        torch.set_num_threads(max(1, torch.get_num_threads() // 2))
        folder = Path(download(self.REPO, self.REVISION, self.FILES)[0]).parent
        self.processor = Wav2Vec2Processor.from_pretrained(folder)
        self.model = Wav2Vec2ForCTC.from_pretrained(folder).eval()
        self.symbols = {token: symbol for symbol, token in self.processor.tokenizer.get_vocab().items()}
        self.checks = read_checks(second_look) if second_look else {}

    def transcribe(self, audio: np.ndarray) -> str:
        """Takes 16 kHz mono audio."""
        return "".join(self._look_again(*self.listen(with_silence(audio)))).replace("|", " ").strip()

    def listen(self, audio: np.ndarray) -> tuple[list[tuple[str, int]], np.ndarray]:
        """The symbols heard, each with the frame where it starts, and what the middle layers hold for each frame."""
        logits, middle = self._run(audio)
        symbols = [self.symbols[token] for token in logits.argmax(axis=1).tolist()]
        sounds = [
            (symbol, frame)
            for frame, symbol in enumerate(symbols)
            if symbol != SILENT and (frame == 0 or symbol != symbols[frame - 1])
        ]
        return sounds, middle

    def _run(self, audio: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        """For each frame, how likely each symbol is, and what the middle layers hold."""
        inputs = self.processor(audio, sampling_rate=16_000, return_tensors="pt")
        with torch.inference_mode():
            output = self.model(inputs.input_values, output_hidden_states=True)
        middle = torch.cat([output.hidden_states[layer][0] for layer in self.MIDDLE_LAYERS], dim=1)
        return output.logits[0].numpy(), middle.numpy()

    def _look_again(self, sounds: list[tuple[str, int]], frames: np.ndarray) -> list[str]:
        """Undo the corrections that the model makes to sounds it finds unlikely.

        Its last layers prefer real French words, so "blon" said for "blanc" comes out as
        "blanc". Its middle layers still hold what was said. tools/train_second_look.py
        makes one small check for each mistake in SWAPS, and one for the s of "plus".
        """
        heard = [symbol for symbol, _ in sounds]
        for i, (symbol, frame) in enumerate(sounds):
            nasal = i + 1 < len(sounds) and sounds[i + 1][0] == NASAL
            in_jusque = [sound for sound, _ in sounds[max(0, i - 1) : i + 2]] == ["ʒ", "y", "s"]  # often correct
            for wanted, said in SWAPS:
                limit = 3 if in_jusque else 1  # at 0, real voices saying a correct vowel failed too often
                if wanted == "y" and [sound for sound, _ in sounds[max(0, i - 1) : i + 2]] == ["p", "y", "b"]:
                    limit = 8  # public, république: 7 of 72 real voices got more than 1 here, and none more than 8
                if symbol + NASAL * nasal == wanted and self._check(wanted + said, around(frames, frame), limit):
                    heard[i] = said[0]
        for place, part in reversed(after_plu(sounds)):
            if self._check("plus", frames[part], limit=0):
                heard.insert(place, "s")
        return heard

    def _check(self, name: str, frames: np.ndarray, limit: int) -> bool:
        if name not in self.checks:
            return False
        bias, weights = self.checks[name][0], self.checks[name][1:]
        return bool((frames @ weights + bias).max() > limit)


def read_checks(path: Path) -> dict[str, np.ndarray]:
    with np.load(path) as saved:
        return {name: saved[name] for name in saved.files}


def with_silence(audio: np.ndarray) -> np.ndarray:
    """Add silence where a recording starts or ends in the middle of speech: the model often misses those sounds."""
    return np.pad(audio, [4800 * edge for edge in speech_at_edges(audio)])


def speech_at_edges(audio: np.ndarray) -> tuple[bool, bool]:
    """Whether a recording starts, and whether it ends, in the middle of speech or noise."""
    frames = audio[: len(audio) // 320 * 320].reshape(-1, 320)  # 0.02 seconds each
    loudness = np.sqrt((frames**2).mean(axis=1))
    speech = loudness > 0.06 * loudness.max(initial=0)
    return bool(speech[:2].any()), bool(speech[-2:].any())


def around(frames: np.ndarray, frame: int) -> np.ndarray:
    return frames[max(0, frame - 1) : frame + 3].mean(axis=0)


def after_plu(sounds: list[tuple[str, int]]) -> list[tuple[int, slice]]:
    """For every /ply/ followed by a sound other than s or z: where an s would go, and the frames to look in.

    The end of a recording is left out: a voice fading out there is too much like an s.
    """
    phones = [(symbol, frame, i) for i, (symbol, frame) in enumerate(sounds) if symbol.isalpha()]
    return [
        (y[2] + 1, slice(y[1], after[1]))
        for p, l, y, after in zip(phones, phones[1:], phones[2:], phones[3:])
        if p[0] + l[0] + y[0] == "ply" and after[0] not in "sz"
    ]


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

    # How much longer than the voice's own speed, which is too fast for learners.
    SPEEDS = {"slow": 1.8, "normal": 1.35, "fast": 1}

    def speak(self, text: str, speed: str = "normal") -> bytes:
        """Returns a WAV file."""
        config = SynthesisConfig(length_scale=self.SPEEDS[speed])
        out = io.BytesIO()
        with wave.open(out, "wb") as wav:
            self.voice.synthesize_wav(text, wav, syn_config=config)
        return out.getvalue()
