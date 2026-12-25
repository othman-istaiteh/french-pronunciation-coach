"""The app on an Android phone: the same pages and rules, with a smaller copy of the recogniser.

android/prepare.py puts this next to app.py, and makes the files in the folder of the models.
"""

import json
import os
from pathlib import Path

os.environ["ORT_DISABLE_TELEMETRY"] = "1"

import numpy as np
import onnxruntime
from piper_tts import PiperVoice

import models

THREADS = 2  # phones have two or more fast cores, and the slow ones would hold them up


class Recogniser(models.Recogniser):
    """The recogniser of the desktop app, with smaller numbers inside and without PyTorch."""

    def __init__(self, folder: Path, second_look: Path = models.SECOND_LOOK):
        options = onnxruntime.SessionOptions()
        options.intra_op_num_threads = THREADS
        options.enable_cpu_mem_arena = False  # it would keep up to 600 MB after a long recording
        self.session = onnxruntime.InferenceSession(
            str(folder / "recogniser.onnx"), options, providers=["CPUExecutionProvider"]
        )
        self.symbols = json.loads((folder / "symbols.json").read_text(encoding="utf-8"))
        self.checks = models.read_checks(second_look)

    def _run(self, audio: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        audio = (audio - audio.mean()) / np.sqrt(audio.var() + 1e-7)  # as in the preprocessor of the full model
        logits, middle = self.session.run(None, {"audio": audio[None].astype(np.float32)})
        return logits, middle


class Voice(models.Voice):
    def __init__(self, folder: Path):
        self.voice = PiperVoice.load(folder / "voice.onnx", folder / "voice.onnx.json")
