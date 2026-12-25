"""What the Android app is made of, on this computer. The phone itself is tested by .github/workflows/android.yml."""

import importlib.util
import json
import os
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).parents[1]
sys.path.append(str(ROOT / "android"))
sys.path.append(str(ROOT / "android" / "python"))

import phone
import prepare

# As on the phone: only the files in this folder, and none of the big libraries.
ON_THE_PHONE = """
import sys
from pathlib import Path
sys.getandroidapilevel = lambda: 26
for library in ("torch", "transformers", "huggingface_hub"):
    sys.modules[library] = None
"""


@pytest.fixture(scope="module")
def made(tmp_path_factory):
    folder = tmp_path_factory.mktemp("made") / "python"
    prepare.copy_code(folder)
    (folder / "onnxruntime.py").unlink()  # it needs Java, so these tests use the real one
    return folder


def run(folder, code):
    env = os.environ | {
        "ESPEAK_LIBRARY": importlib.util.find_spec("piper_tts.espeakbridge").origin,
        "PYTHONUTF8": "1",
        "PYTHONPATH": "",
    }
    done = subprocess.run([sys.executable, "-c", ON_THE_PHONE + code], cwd=folder, env=env, capture_output=True)
    assert done.returncode == 0, done.stderr.decode()
    return done.stdout.decode()


@pytest.mark.skipif(sys.platform == "win32", reason="there the functions of espeak-ng are hidden in the library")
def test_the_phone_reads_every_phrase_like_the_computer(made):
    import phonetics

    texts = [text for lesson in json.loads((ROOT / "static/lessons.json").read_text("utf-8")) for text in lesson["say"]]
    texts += [text for part in json.loads((ROOT / "static/phrases.json").read_text("utf-8")) for text, _ in part["say"]]
    texts += ["Quoi ? Non ! Si ; oui : voilà, le week-end au parking. M. Dupont", "Et toi"]
    (made / "texts.json").write_text(json.dumps(texts))
    read = run(
        made,
        """
import json, phonetics, piper_tts
assert Path(piper_tts.__file__).is_relative_to(Path.cwd())
texts = json.loads(Path("texts.json").read_text())
print(json.dumps([phonetics.text_to_words(text, phonetics.spellings(text)[0]) for text in texts]))
""",
    )
    assert json.loads(read) == [phonetics.text_to_words(text, phonetics.spellings(text)[0]) for text in texts]


@pytest.mark.skipif(sys.platform == "win32", reason="there the functions of espeak-ng are hidden in the library")
def test_the_phone_serves_the_page_and_tells_when_the_models_are_missing(made):
    seen = run(
        made,
        """
import start, time, urllib.request
address = start.serve("no such folder")
print(urllib.request.urlopen(address).read().decode())
for _ in range(100):
    status = urllib.request.urlopen(address + "api/status").read().decode()
    if "error" in status: break
    time.sleep(0.1)
print(status)
""",
    )
    assert "French Pronunciation Coach" in seen and '"error"' in seen and "could not be loaded" in seen


class Session:
    """Hears "ta", and keeps what it was given."""

    def __init__(self, *args, **options):
        pass

    def run(self, names, inputs):
        self.audio = inputs["audio"]
        return np.eye(3, dtype="f4")[[2, 0, 0, 2, 1, 2]], np.zeros((6, 1536), dtype="f4")


def test_the_phone_gives_the_smaller_recogniser_what_it_was_trained_with(tmp_path, monkeypatch):
    monkeypatch.setattr(phone.onnxruntime, "InferenceSession", Session)
    (tmp_path / "symbols.json").write_text('["t", "a", "[PAD]"]')
    recogniser = phone.Recogniser(tmp_path)
    assert recogniser.transcribe(np.sin(np.arange(16_000, dtype="f4")) * 0.01 + 0.5) == "ta"
    given = recogniser.session.audio
    assert given.dtype == np.float32 and given.shape[0] == 1
    assert abs(given.mean()) < 1e-3 and abs(given.std() - 1) < 1e-3
