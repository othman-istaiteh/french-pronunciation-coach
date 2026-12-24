"""The real thing: the app's own voice says each line of phrases.csv, and the app checks it.

phrases.csv has three columns:
  phrase    what the learner is asked to say
  said      a spelling that makes the voice say it wrong (empty: say it correctly)
  mistakes  the expected sounds that the app should then mark

accents.csv holds typical mistakes of learners. The voice says each phrase twice, once
correctly and once with only that one sound changed:
  sound     the French sound
  said_as   what the learner says instead
  speakers  the mother languages where this is common
  phrases   phrases that contain the sound, separated by |
"""

import csv
import io
import json
import re
import unicodedata
import wave
from pathlib import Path

import numpy as np
import pytest
from piper_tts import SynthesisConfig

from phonetics import assess, spellings

pytestmark = pytest.mark.models

PHRASES = Path(__file__).with_name("phrases.csv")
ACCENTS = Path(__file__).with_name("accents.csv")
LESSONS = Path(__file__).parents[1] / "static" / "lessons.json"


@pytest.fixture(scope="module")
def models():
    from models import Recogniser, Voice

    return Recogniser(), Voice()


@pytest.fixture(scope="module")
def results(models):
    recogniser, voice = models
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
    return to_16k(out.getvalue())


def to_16k(data):
    with wave.open(io.BytesIO(data)) as wav:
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


def test_typical_accents(models):
    recogniser, voice = models
    checked = {}

    def check(phrase, ipa):
        if ipa not in checked:  # [[...]] makes the voice say exactly these sounds
            checked[ipa] = assess(phrase, recogniser.transcribe(say(voice, f"[[{ipa}]]")))
        return checked[ipa]

    def marked(result, sound):
        return any(p["phone"] == sound and p["status"] != "good" for w in result["words"] for p in w["phones"])

    total = caught = wrongly_marked = 0
    for row in csv.DictReader(ACCENTS.open(encoding="utf-8")):
        sound, said_as = (unicodedata.normalize("NFD", row[key]) for key in ("sound", "said_as"))
        for phrase in row["phrases"].split("|"):
            right = unicodedata.normalize("NFD", "".join("".join(s) for s in voice.voice.phonemize(phrase)))
            wrong = re.sub(re.escape(sound) + "(?!\u0303)", said_as, right)
            assert wrong != right, f"{phrase} has no /{sound}/"
            total += 1
            wrongly_marked += marked(check(phrase, right), sound)
            result = check(phrase, wrong)
            # Some mistakes add a sound, such as /tʃ/ for /ʃ/.
            if marked(result, sound) or any(extra in said_as for extra in result["extras"]):
                caught += 1
            else:
                print(f"MISSED /{sound}/ said as /{said_as}/  {phrase}  heard /{result['heard']}/")
    print(
        f"{caught} of {total} accent mistakes were marked, {wrongly_marked} of {total} correct sounds were marked too"
    )
    assert caught >= 0.75 * total
    assert wrongly_marked <= 0.1 * total


@pytest.mark.parametrize("phrase", ["Il ne travaille plus ici", "Je ne mange plus de pain", "Il n'y a plus de lait"])
def test_the_s_of_plus_is_heard(models, phrase):
    recogniser, voice = models
    silent = "".join("".join(s) for s in voice.voice.phonemize(phrase))
    silent = re.sub(r"(pl[ˈˌ]?y)[sz]?", r"\1", silent)
    spoken = re.sub(r"(pl[ˈˌ]?y)", r"\1s", silent)
    extras = [assess(phrase, recogniser.transcribe(say(voice, f"[[{ipa}]]")))["extras"] for ipa in (silent, spoken)]
    assert extras == [[], ["s"]]


def test_lessons_catch_their_own_mistakes(models):
    recogniser, voice = models
    for lesson in json.loads(LESSONS.read_text(encoding="utf-8")):
        for phrase in lesson["say"]:
            right = "".join("".join(s) for s in voice.voice.phonemize(phrase))
            used = {sound: said_as for sound, said_as in lesson["mistakes"].items() if sound in right}
            assert used, phrase
            for sound, said_as in [("", ""), *used.items()]:
                heard = recogniser.transcribe(say(voice, f"[[{right.replace(sound, said_as) if sound else right}]]"))
                phones = [p for word in assess(phrase, heard)["words"] for p in word["phones"]]
                marked = {p["phone"] for p in phones if p["phone"] in lesson["mistakes"] and p["status"] != "good"}
                assert marked == ({sound} if sound else set()), f"{phrase}: heard /{heard}/"


def test_lesson_pairs_can_be_told_apart(models):
    """The words to compare must sound different, at both speeds."""
    recogniser, voice = models
    for lesson in json.loads(LESSONS.read_text(encoding="utf-8")):
        for pair in lesson["pairs"]:
            for slow in (False, True):
                heard = [recogniser.transcribe(to_16k(voice.speak(word, slow))) for word in pair]
                for word, other, sounds in zip(pair, pair[::-1], heard):
                    assert assess(word, sounds)["score"] > assess(other, sounds)["score"], f"{word}: heard /{sounds}/"
