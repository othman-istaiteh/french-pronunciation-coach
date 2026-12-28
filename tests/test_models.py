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
import os
import re
import subprocess
import sys
import unicodedata
import wave
from pathlib import Path

import numpy as np
import pytest
from huggingface_hub.constants import HF_HOME
from piper_tts import SynthesisConfig

import melody
from phonetics import assess, for_voice, text_to_words

pytestmark = pytest.mark.models

PHRASES = Path(__file__).with_name("phrases.csv")
ACCENTS = Path(__file__).with_name("accents.csv")
MISTAKES = Path(__file__).with_name("mistakes.csv")
LISTEN = 1.35  # the speed of the Listen button
LESSONS = Path(__file__).parents[1] / "static" / "lessons.json"
EVERYDAY = LESSONS.with_name("phrases.json")


@pytest.fixture(scope="module")
def models():
    if made := os.getenv("ANDROID_MODELS"):  # the folder with the smaller recogniser, see android/prepare.py
        sys.path.append(str(Path(__file__).parents[1] / "android" / "python"))
        from phone import Recogniser, Voice

        return Recogniser(Path(made)), Voice(Path(made))
    from models import Recogniser, Voice

    return Recogniser(), Voice()


@pytest.fixture(scope="module")
def results(models):
    recogniser, voice = models
    rows = []
    for row in csv.DictReader(PHRASES.open(encoding="utf-8")):
        audio = say(voice, row["said"] or for_voice(row["phrase"]))
        result = check_recording(recogniser, row["phrase"], audio)
        marked = {p["phone"] for w in result["words"] for p in w["phones"] if p["status"] != "good"}
        rows.append({**row, **result, "marked": marked})
    return rows


def check_recording(recogniser, phrase, audio):
    """As the app does it."""
    return assess(phrase, recogniser.transcribe(audio, phrase))


def say(voice, text, length=1):
    out = io.BytesIO()
    with wave.open(out, "wb") as wav:
        # No random variation, so that every run hears the same thing.
        steady = SynthesisConfig(length_scale=length, noise_scale=0, noise_w_scale=0)
        voice.voice.synthesize_wav(text, wav, syn_config=steady)
    return melody.read_voice(out.getvalue())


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
            checked[ipa] = check_recording(recogniser, phrase, say(voice, f"[[{ipa}]]"))
        return checked[ipa]

    def marked(result, sound):
        return any(p["phone"] == sound and p["status"] != "good" for w in result["words"] for p in w["phones"])

    total = caught = wrongly_marked = 0
    for row in csv.DictReader(ACCENTS.open(encoding="utf-8")):
        sound, said_as = (unicodedata.normalize("NFD", row[key]) for key in ("sound", "said_as"))
        for phrase in row["phrases"].split("|"):
            right = unicodedata.normalize("NFD", "".join("".join(s) for s in voice.voice.phonemize(for_voice(phrase))))
            wrong = re.sub(re.escape(sound) + "(?!\u0303)", said_as, right)
            assert wrong != right, f"{phrase} has no /{sound}/"
            total += 1
            wrongly_marked += marked(check(phrase, right), sound)
            result = check(phrase, wrong)
            # Some mistakes add a sound, such as /tʃ/ for /ʃ/.
            if marked(result, sound) or any(extra["phone"] in said_as for extra in result["extras"]):
                caught += 1
            else:
                print(f"MISSED /{sound}/ said as /{said_as}/  {phrase}  heard /{result['heard']}/")
    print(
        f"{caught} of {total} accent mistakes were marked, {wrongly_marked} of {total} correct sounds were marked too"
    )
    assert caught >= 0.75 * total
    assert wrongly_marked <= 0.1 * total


def everyday_phrases():
    return [pair for situation in json.loads(EVERYDAY.read_text(encoding="utf-8")) for pair in situation["say"]]


def test_the_everyday_phrases(models):
    recogniser, voice = models
    failed = []
    for phrase, _ in everyday_phrases():
        result = check_recording(recogniser, phrase, say(voice, for_voice(phrase), LISTEN))
        left_out = [w for w in result["words"] if w["phones"] and all(p["status"] == "missing" for p in w["phones"])]
        if result["score"] < 85 or result["extras"] or left_out:
            failed.append((phrase, result["heard"], result["score"]))
    assert failed == []


def test_the_voice_goes_up_at_the_end_of_yes_no_questions(models):
    """For some questions it goes down, as in a statement, and learners would copy that."""
    _, voice = models
    lines = [text for text, _ in everyday_phrases()]
    lines += [text for lesson in json.loads(LESSONS.read_text(encoding="utf-8")) for text in lesson["say"]]
    other_questions = re.compile(r"\b(où|quel|quelle|combien|comment|ou)\b|qu'est-ce", re.IGNORECASE)
    questions = [text for text in lines if text.endswith("?") and not other_questions.search(text)]
    assert len(questions) > 15
    moves = {text: move_at_the_end(say(voice, for_voice(text), LISTEN)) for text in questions}
    assert {text: move for text, move in moves.items() if move < 0.5} == {}


def test_the_french_voice_gets_a_line_in_the_melody_lesson(models):
    recogniser, voice = models
    phrases = next(lesson["say"] for lesson in json.loads(LESSONS.read_text(encoding="utf-8")) if lesson.get("melody"))
    ends = {}
    for phrase in phrases:
        sounds = [word["phones"] for word in text_to_words(phrase)]
        line = melody.measure(sounds, say(voice, for_voice(phrase), LISTEN), recogniser)
        ends[phrase] = line and line["end"]
    assert None not in ends.values()
    others = ("Où est la gare ?", "Tu pars à quelle heure ?")  # these questions can go down
    assert {end for phrase, end in ends.items() if phrase.endswith("?") and phrase not in others} == {"up"}
    assert {end for phrase, end in ends.items() if not phrase.endswith("?")} == {"down"}


def move_at_the_end(audio):
    """How far the pitch of the last moments is above the rest of the phrase, in semitones."""
    size, step, lags = 1024, 160, np.arange(16_000 // 450, 16_000 // 90)
    frames = np.stack([audio[i : i + size] for i in range(0, len(audio) - size, step)]) * np.hanning(size)
    echo = np.fft.irfft(abs(np.fft.rfft(frames, 2 * size)) ** 2)  # how much a frame repeats itself after each lag
    clear = echo[:, lags].max(axis=1) / (echo[:, 0] + 1e-9) > 0.5
    loud = echo[:, 0] > 0.002 * echo[:, 0].max()
    pitch = 12 * np.log2(16_000 / lags[echo[:, lags].argmax(axis=1)])[clear & loud]
    return np.median(pitch[-8:]) - np.median(pitch[:-12])


def test_mistakes_in_the_lesson_phrases(models):
    """Mistakes that reviewers of the lessons collected, written in phonetic signs."""
    recogniser, voice = models
    rows = list(csv.DictReader(MISTAKES.open(encoding="utf-8")))
    missed = []
    for row in rows:
        result = check_recording(recogniser, row["phrase"], say(voice, f"[[{row['said']}]]", LISTEN))
        phones = [p for word in result["words"] for p in word["phones"]]
        if not result["extras"] and all(p["status"] == "good" for p in phones):
            missed.append(row)
            print(f"MISSED {row['mistake']}  {row['phrase']}  said /{row['said']}/  heard /{result['heard']}/")
    print(f"{len(rows) - len(missed)} of {len(rows)} mistakes in the lesson phrases were marked")
    assert len(missed) <= 0.13 * len(rows)


@pytest.mark.parametrize("phrase", ["Il ne travaille plus ici", "Je ne mange plus de pain", "Il n'y a plus de lait"])
def test_the_s_of_plus_is_heard(models, phrase):
    recogniser, voice = models
    silent = "".join("".join(s) for s in voice.voice.phonemize(for_voice(phrase)))
    silent = re.sub(r"(pl[ˈˌ]?y)[sz]?", r"\1", silent)
    spoken = re.sub(r"(pl[ˈˌ]?y)", r"\1s", silent)
    extras = [check_recording(recogniser, phrase, say(voice, f"[[{ipa}]]"))["extras"] for ipa in (silent, spoken)]
    assert [[extra["phone"] for extra in found] for found in extras] == [[], ["s"]]


def lessons():
    found = json.loads(LESSONS.read_text(encoding="utf-8"))
    return pytest.mark.parametrize("lesson", found, ids=[lesson["title"] for lesson in found])


@lessons()
def test_lesson_phrases(models, lesson):
    """Said well, a phrase passes. With the mistake of the lesson, only that sound is marked."""
    recogniser, voice = models
    sounds = lesson.get("sounds", {})
    for phrase in lesson["say"]:
        right = unicodedata.normalize("NFD", "".join("".join(s) for s in voice.voice.phonemize(for_voice(phrase))))
        # espeak writes the gn of "signature" as nj
        sound_by_sound = right.replace("nj", "ɲ") if "ɲ" in sounds else right
        for sound in ["", *(sound for sound in sounds if sound in sound_by_sound)]:
            ipa = sound_by_sound.replace(sound, sounds[sound]["said"]) if sound else right
            result = check_recording(recogniser, phrase, say(voice, f"[[{ipa}]]", LISTEN))
            phones = [p for word in result["words"] for p in word["phones"]]
            marked = {p["phone"] for p in phones if p["phone"] in sounds and p["status"] != "good"}
            assert marked == ({sound} if sound else set()), f"{phrase}: heard /{result['heard']}/"
            assert sound or result["score"] >= 85, f"{phrase}: heard /{result['heard']}/"
            assert sounds or not result["extras"], f"{phrase}: no star, heard /{result['heard']}/"


@lessons()
def test_lesson_pairs(models, lesson):
    """The two words to compare must sound different."""
    recogniser, voice = models
    for pair in lesson.get("pairs", []):
        if pair[0].strip(".") == pair[1].strip(" ?"):
            continue  # a statement and a question: only the melody differs
        for word, other in (pair, pair[::-1]):
            audio = say(voice, for_voice(word), LISTEN)
            if lesson["id"] == "fast-french":  # "chais pas" is also accepted for "je sais pas"
                assert recogniser.transcribe(audio) != recogniser.transcribe(say(voice, for_voice(other), LISTEN)), pair
            else:
                right, wrong = (check_recording(recogniser, text, audio) for text in (word, other))
                assert right["score"] > wrong["score"], f"{word}: heard /{right['heard']}/"


def test_nothing_is_reported_to_the_makers_of_the_libraries(tmp_path):
    """ONNX Runtime writes a device ID to the home folder when it reports to Microsoft."""
    switches = ("ORT_DISABLE_TELEMETRY", "CI", "GITHUB_ACTIONS")  # set on some machines, but not on most
    env = {name: value for name, value in os.environ.items() if name not in switches}
    env |= {"HOME": str(tmp_path), "HF_HOME": HF_HOME}
    code = "import app, models; models.Voice().speak('Bonjour')"  # in the order in which the app loads them
    subprocess.run([sys.executable, "-c", code], env=env, cwd=Path(__file__).parents[1], check=True, timeout=120)
    assert not list(tmp_path.rglob("deviceid"))


def test_a_recording_cut_close_to_the_speech_gets_silence():
    from models import with_silence

    speech, silence = np.full(8000, 0.2, dtype=np.float32), np.zeros(3200, dtype=np.float32)
    assert len(with_silence(np.concatenate([silence, speech, silence]))) == 14400
    assert len(with_silence(np.concatenate([silence, speech]))) == 11200 + 4800
    assert len(with_silence(speech)) == 8000 + 9600


def test_a_damaged_model_is_refused(tmp_path, monkeypatch):
    import models as m

    path = tmp_path / "model.safetensors"
    path.write_bytes(b"damaged")
    monkeypatch.setattr(m, "hf_hub_download", lambda *args, **options: str(path))
    with pytest.raises(ValueError, match="damaged"):
        m.download("repo", "revision", ["model.safetensors"])
