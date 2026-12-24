"""The real thing: let the app's own voice speak and check that the app understands it."""

import io
import wave

import numpy as np
import pytest

from phonetics import compare, text_to_words

pytestmark = pytest.mark.models


@pytest.fixture(scope="module")
def models():
    from models import Recogniser, Voice

    return Recogniser(), Voice()


def to_16k(wav_bytes):
    with wave.open(io.BytesIO(wav_bytes)) as wav:
        rate = wav.getframerate()
        audio = np.frombuffer(wav.readframes(wav.getnframes()), dtype="<i2") / 32768
    times = np.arange(int(len(audio) * 16_000 / rate)) / 16_000
    return np.interp(times, np.arange(len(audio)) / rate, audio).astype(np.float32)


def test_voice_and_recogniser_agree(models):
    recogniser, voice = models
    for text in ["Bonjour", "Je voudrais un café", "Tu as vu la rue ?", "Un bon vin blanc", "Les amis sont arrivés"]:
        heard = recogniser.transcribe(to_16k(voice.speak(text)))
        right = compare(text_to_words(text), heard)
        wrong = compare(text_to_words("Merci beaucoup madame"), heard)
        print(text, right["score"], wrong["score"], right["heard"])
        assert right["score"] >= 70
        assert wrong["score"] < 50
