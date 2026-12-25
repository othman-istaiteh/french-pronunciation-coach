"""Collects what the Android app needs in android/made/, so that nothing exists twice in the repository.

  uv run --group android android/prepare.py

made/python/          the code of the app and of piper-tts, the page and the French part of espeak-ng
made/assets/models/   the recogniser, made smaller, and the French voice
"""

import json
import shutil
import sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT))

SHARED = ["app.py", "melody.py", "models.py", "phonetics.py", "readings.json", "second_look.npz", "LICENSE"]
PIPER = ["__init__", "config", "const", "phoneme_ids", "phonemize_espeak", "tashkeel/__init__", "voice"]
ESPEAK_DATA = ["fr_dict", "intonations", "phondata", "phonindex", "phontab", "lang/roa/fr", "en_dict", "lang/gmw/en"]


def copy_code(target: Path) -> None:
    import piper_tts

    piper, new_piper = Path(piper_tts.__file__).parent, target / "piper_tts"
    shutil.rmtree(target, ignore_errors=True)
    shutil.copytree(ROOT / "static", target / "static")
    for name in SHARED:
        shutil.copy(ROOT / name, target)
    for name in [*(f"{name}.py" for name in PIPER), *(f"espeak-ng-data/{name}" for name in ESPEAK_DATA)]:
        (new_piper / name).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(piper / name, new_piper / name)
    for name in ["phone.py", "start.py"]:
        shutil.copy(HERE / "python" / name, target)
    shutil.copy(HERE / "stand_ins" / "onnxruntime.py", target)
    shutil.copy(HERE / "stand_ins" / "espeakbridge.py", new_piper)


def copy_models(target: Path) -> None:
    from models import Voice, download

    shutil.rmtree(target, ignore_errors=True)
    target.mkdir(parents=True)
    make_recogniser(target)
    for file, name in zip(download(Voice.REPO, Voice.REVISION, Voice.FILES), ["voice.onnx", "voice.onnx.json"]):
        shutil.copy(file, target / name)


def make_recogniser(target: Path) -> None:
    """The full recogniser with its numbers saved in 8 bits instead of 32: a third of the size.

    It still calculates with 32 bits. Calculating with 8 bits too would be faster, but it hears other sounds
    in three real sentences out of ten, and marks more correct sounds.
    """
    import onnx
    import torch
    from onnxruntime.quantization.matmul_nbits_quantizer import MatMulNBitsQuantizer
    from onnxruntime.quantization.shape_inference import quant_pre_process

    from models import Recogniser

    recogniser, file = Recogniser(), target / "recogniser.onnx"
    model, layers = recogniser.model, recogniser.MIDDLE_LAYERS

    class Outputs(torch.nn.Module):
        """What Recogniser._run() needs."""

        def __init__(self):
            super().__init__()
            self.model = model

        def forward(self, audio):
            output = self.model(audio, output_hidden_states=True)
            return output.logits[0], torch.cat([output.hidden_states[layer][0] for layer in layers], dim=1)

    torch.onnx.export(
        Outputs().eval(),
        (torch.zeros(1, 48_000),),
        file,
        input_names=["audio"],
        output_names=["logits", "middle"],
        dynamic_axes={"audio": {1: "samples"}, "logits": {0: "frames"}, "middle": {0: "frames"}},
        opset_version=17,
        dynamo=False,
    )
    quant_pre_process(file, file, skip_symbolic_shape=True)
    smaller = MatMulNBitsQuantizer(onnx.load(file), bits=8, block_size=32, is_symmetric=True)
    smaller.process()
    save_the_rest_in_16_bits(smaller.model.model.graph)
    onnx.save(smaller.model.model, file)
    symbols = [recogniser.symbols[token] for token in range(len(recogniser.symbols))]
    (target / "symbols.json").write_text(json.dumps(symbols, ensure_ascii=False), encoding="utf-8")


def save_the_rest_in_16_bits(graph) -> None:
    """The first layers are of another kind. ONNX Runtime makes 32 bits of them again when it loads the file."""
    from onnx import TensorProto, helper, numpy_helper

    for tensor in list(graph.initializer):
        if tensor.data_type == TensorProto.FLOAT and np.prod(tensor.dims) > 100_000:
            name, values = tensor.name, numpy_helper.to_array(tensor).astype(np.float16)
            tensor.CopyFrom(numpy_helper.from_array(values, name + "_16"))
            graph.node.insert(0, helper.make_node("Cast", [name + "_16"], [name], to=TensorProto.FLOAT))


if __name__ == "__main__":
    copy_code(HERE / "made" / "python")
    copy_models(HERE / "made" / "assets" / "models")
