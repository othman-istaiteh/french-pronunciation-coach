"""The real thing: the app's own voice says each line of phrases.csv, and the app checks it.

phrases.csv has three columns:
  phrase    what the learner is asked to say
  said      a spelling that makes the voice say it wrong (empty: say it correctly)
  mistakes  the expected sounds that the app should then mark
"""

import csv
import io
import wave
from pathlib import Path

import numpy as np
import pytest
from piper_tts import SynthesisConfig

from phonetics import assess, spellings

pytestmark = pytest.mark.models

PHRASES = Path(__file__).with_name("phrases.csv")


@pytest.fixture(scope="module")
def results():
    from models import Recogniser, Voice

    recogniser, voice = Recogniser(), Voice()
    rows = []
    for row in csv.DictReader(PHRASES.open(encoding="utf-8")):
        audio = say(voice, row["said"] or spellings(row["phrase"])[0])
        result = assess(row["phrase"], recogniser.transcribe(audio))
        marked = {p["phone"] for w in result["words"] for p in w["phones"] if p["status"] != "good"}
        rows.append({**row, **result, "marked": marked})
    return rows


def say(voice, text):
    out = io.BytesIO()
    with wave.open(out, "wb") as wav:
        # No random variation, so that every run hears the same thing.
        steady = SynthesisConfig(noise_scale=0, noise_w_scale=0)
        voice.voice.synthesize_wav(text, wav, syn_config=steady)
    out.seek(0)
    with wave.open(out) as wav:
        rate = wav.getframerate()
        audio = np.frombuffer(wav.readframes(wav.getnframes()), dtype="<i2") / 32768
    times = np.arange(int(len(audio) * 16_000 / rate)) / 16_000
    return np.interp(times, np.arange(len(audio)) / rate, audio).astype(np.float32)


def test_correct_speech_scores_high(results):
    correct = [r for r in results if not r["said"]]
    low = [r for r in correct if r["score"] < 85]
    for r in low:
        print(f"LOW   {r['score']:3}  {r['phrase']}  heard /{r['heard']}/  marked {' '.join(r['marked'])}")
    print(f"{len(correct) - len(low)} of {len(correct)} correct phrases score 85 or more")
    assert len(low) <= 0.15 * len(correct)


def test_mistakes_are_marked(results):
    wrong = [r for r in results if r["said"]]
    missed = [r for r in wrong if not set(r["mistakes"].split()) <= r["marked"]]
    for r in missed:
        print(f"MISSED {r['mistakes']}  {r['phrase']}  said “{r['said']}”  heard /{r['heard']}/")
    print(f"{len(wrong) - len(missed)} of {len(wrong)} mistakes were marked")
    assert len(missed) <= 0.2 * len(wrong)
