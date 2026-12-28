import io
import subprocess
import sys
import time
import wave
from concurrent.futures import ThreadPoolExecutor

import numpy as np
import pytest
from fastapi.testclient import TestClient

import app as server
import melody


class FakeRecogniser:
    def transcribe(self, audio, text=""):
        return "bɔ̃ʒuʁ"


class FakeVoice:
    def speak(self, text, speed):
        return tone(1 if speed == "slow" else 0.5)


@pytest.fixture
def client(monkeypatch):
    def load():
        server.coach.recogniser, server.coach.voice = FakeRecogniser(), FakeVoice()

    monkeypatch.setattr(server.coach, "load", load)
    monkeypatch.setattr(server.coach, "state", "ready")
    with TestClient(server.app, base_url="http://localhost") as client:
        yield client


def tone(seconds=1.0, volume=0.3):
    t = np.arange(int(seconds * server.SAMPLE_RATE)) / server.SAMPLE_RATE
    samples = (volume * np.sin(2 * np.pi * 220 * t) * 32767).astype("<i2")
    out = io.BytesIO()
    with wave.open(out, "wb") as wav:
        wav.setframerate(server.SAMPLE_RATE)
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.writeframes(samples.tobytes())
    return out.getvalue()


def post(client, text="bonjour", body=None):
    return client.post("/api/check", params={"text": text}, content=tone() if body is None else body)


def test_page_is_served(client):
    assert "French Pronunciation Coach" in client.get("/").text


def test_check(client):
    assert post(client).json()["score"] == 100


def test_the_recogniser_knows_the_phrase(client, monkeypatch):
    monkeypatch.setattr(FakeRecogniser, "transcribe", lambda self, audio, text="": text and "bɔ̃ʒuʁ")
    assert post(client).json()["score"] == 100


def test_the_difference_between_two_words(client):
    def why(right, other):
        return client.get("/api/difference", params={"right": right, "other": other}).json()["why"]

    assert why("la rue", "la roue") == "“la rue” has “u” as in “tu”. “la roue” has “ou” as in “vous”."
    assert why("bois", "bas") == "In “bois” you hear “ou” as in “oui”. In “bas” you do not."
    assert why("la cuisine", "la cousine") == ""  # more than one sound
    assert client.get("/api/difference", params={"right": "", "other": "la roue"}).status_code == 400


def test_speak(client):
    response = client.get("/api/speak", params={"text": "bonjour"})
    assert response.headers["content-type"] == "audio/wav"
    assert response.content == tone(0.5)
    slowly = client.get("/api/speak", params={"text": "bonjour", "speed": "slow"})
    assert slowly.content == tone(1)


@pytest.mark.parametrize("text", ["", "?!", "😀", "20 ans", "a" * 201, "é." * 100, "əß.", "scotch"])
def test_bad_text(client, text):
    assert post(client, text).status_code == 400


@pytest.mark.parametrize(
    "body, status",
    [(b"", 400), (b"not audio", 400), (tone(0.1), 422), (tone(volume=0), 422), (tone(31), 413)],
)
def test_bad_audio(client, body, status):
    assert post(client, body=body).status_code == status


def test_damaged_audio(client):
    assert post(client, body=tone()[:-1]).status_code == 200
    broken = bytearray(tone())
    broken[16:20] = b"\xff" * 4
    assert post(client, body=bytes(broken)).status_code == 400


@pytest.mark.parametrize("text", ["bonjour 😀", "bon\u200bjour", "bon\0jour", "[[bonjour]]", "bonjour\n!"])
def test_only_the_words_count(client, text):
    assert post(client, text).json()["score"] == 100


def test_quiet_speech_is_accepted(client):
    assert post(client, body=tone(volume=0.002)).status_code == 200


def test_not_ready(client, monkeypatch):
    monkeypatch.setattr(server.coach, "state", "loading")
    assert post(client).status_code == 503


def test_one_request_at_a_time_uses_the_voice(client, monkeypatch):
    """Many at once would fill the memory."""
    running, most = 0, 0

    def speak(text, speed):
        nonlocal running, most
        running += 1
        most = max(most, running)
        time.sleep(0.02)
        running -= 1
        return b"RIFF"

    monkeypatch.setattr(server.coach.voice, "speak", speak, raising=False)
    words = ["un", "deux", "trois", "quatre", "cinq", "six"]
    with ThreadPoolExecutor(6) as pool:
        answers = list(pool.map(lambda word: client.get("/api/speak", params={"text": f"numéro {word}"}), words))
    assert [answer.status_code for answer in answers] == [200] * 6 and most == 1


def test_no_pages_that_load_files_from_elsewhere(client):
    assert client.get("/docs").status_code == client.get("/openapi.json").status_code == 404


def test_typed_text_stays_out_of_the_browser_cache(client):
    assert client.get("/api/speak", params={"text": "bonjour"}).headers["cache-control"] == "no-store"


def test_only_this_computer_can_open_the_app_and_nothing_is_logged(monkeypatch):
    started = {}
    monkeypatch.setenv("HOST", "0.0.0.0")
    monkeypatch.setenv("PORT", "1")  # nothing listens there
    monkeypatch.setattr(server.uvicorn, "run", lambda app, **settings: started.update(settings))
    server.main()
    assert started["host"] == "127.0.0.1" and started["access_log"] is False


def test_copied_text_is_cleaned():
    assert server.clean_text("l’e\u0301cole  dix\u2011huit 🙂") == "l'école dix-huit"
    assert server.clean_text("lʼeau de ma ﬁlle") == "l'eau de ma fille"
    assert server.clean_text("J' ai faim") == "J'ai faim"
    assert server.clean_text("c est l ecole qu il a") == "c'est l'ecole qu'il a"
    assert server.clean_text("J aime la vitamine C aussi") == "J'aime la vitamine C aussi"
    assert server.clean_text("le t est muet") == "le t est muet"


def test_it_notices_a_recording_that_starts_in_the_middle_of_speech(client):
    late = np.zeros(server.SAMPLE_RATE // 2, dtype="<i2")
    body = tone()
    assert post(client, body=body).json()["starts_in_speech"] is True
    out = io.BytesIO()
    with wave.open(out, "wb") as wav:
        wav.setframerate(server.SAMPLE_RATE)
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.writeframes(late.tobytes() + body[44:])
    assert post(client, body=out.getvalue()).json()["starts_in_speech"] is False


def test_other_websites_cannot_use_the_app(client):
    ask = {"params": {"text": "bonjour"}}
    assert client.get("/api/speak", **ask, headers={"sec-fetch-site": "same-origin"}).status_code == 200
    assert client.get("/api/speak", **ask, headers={"sec-fetch-site": "cross-site"}).status_code == 403
    # An old browser says only where the request comes from.
    home = str(client.base_url).rstrip("/")
    assert client.get("/api/speak", **ask, headers={"origin": home}).status_code == 200
    assert client.get("/api/speak", **ask, headers={"origin": "http://example.com"}).status_code == 403
    assert client.get("/", headers={"host": "another-website.example"}).status_code == 400
    assert "frame-ancestors 'none'" in client.get("/").headers["content-security-policy"]


# --- The line of the voice, in the lesson about melody. ---

TU_VIENS = [["t", "y"], ["v", "j", "ɛ̃"]]


class Listener(FakeRecogniser):
    """Hears "tu viens" in a recording that starts at the given second."""

    def __init__(self, start=0.5, sounds="tyvjɛ\u0303", pace=1.0):
        times = np.array([0, 0.05, 0.4, 0.5, 0.6, 0.62]) * pace + start
        self.sounds = [(sound, int(time * 50)) for sound, time in zip(sounds, times)]
        self.heard = sounds

    def transcribe(self, audio, text=""):
        return self.heard

    def listen(self, audio):
        return self.sounds, None


def hum(heights, voice=200, start=0.5, pace=1.0):
    """A buzz of one second that goes through these semitones, with silence around it."""
    count = int(server.SAMPLE_RATE * pace)
    semitones = np.interp(np.linspace(0, 1, count), np.linspace(0, 1, len(heights)), heights)
    turn = 2 * np.pi * np.cumsum(voice * 2 ** (semitones / 12)) / server.SAMPLE_RATE
    buzz = sum(np.sin(k * turn) / k for k in range(1, 8)) * 0.2
    silence = np.zeros(int(start * server.SAMPLE_RATE))
    return np.concatenate([silence, buzz, silence]).astype(np.float32)


RISE, FALL, LEVEL = [0, 0, 0, 0, 6], [0, 0, 0, 0, -6], [0, 0]


@pytest.mark.parametrize("voice", [105, 140, 220, 300])
@pytest.mark.parametrize("heights, end", [(RISE, "up"), (FALL, "down"), (LEVEL, "")])
def test_the_line_shows_where_a_low_or_a_high_voice_goes(voice, heights, end):
    line = melody.measure(TU_VIENS, hum(heights, voice), Listener())
    assert line["end"] == end
    first, last = line["words"]
    assert abs(first[0]) < 1 and abs(last[-1] - heights[-1]) < 1.5


def test_a_slow_speaker_and_silence_do_not_change_the_line():
    usual = melody.measure(TU_VIENS, hum(RISE), Listener())
    slow = melody.measure(TU_VIENS, hum(RISE, start=2, pace=2), Listener(start=2, pace=2))
    assert slow["end"] == usual["end"] == "up"
    assert np.abs(np.subtract(slow["words"][1], usual["words"][1])).max() < 1.5


def test_the_melody_is_measured_to_a_third_of_a_semitone():
    for voice in (80, 130, 210, 330, 440):
        found = melody.follow(hum(LEVEL, voice))
        assert abs(np.nanmedian(found) - 12 * np.log2(voice / 100)) < 0.34


def spoiled(name):
    """Recordings whose melody cannot be known."""
    audio, noise = hum(RISE), np.random.default_rng(0).normal(size=2 * server.SAMPLE_RATE).astype(np.float32)
    after_the_vowel = slice(int(1.1 * server.SAMPLE_RATE), int(1.5 * server.SAMPLE_RATE))
    if name == "somebody else":
        return np.concatenate([audio, hum(FALL, 120)])
    if name == "noise":
        return audio + 0.1 * noise
    if name == "whispered end":
        audio[after_the_vowel] = 0.05 * noise[after_the_vowel]
    if name == "creaky end":  # it falls by an octave and comes back
        broken = hum([0, 0], 100)[after_the_vowel]
        audio[after_the_vowel] = np.where(np.arange(len(broken)) // 1600 % 2, broken, hum([0, 0])[after_the_vowel])
    return audio * (name != "silence")


@pytest.mark.parametrize("name", ["noise", "somebody else", "whispered end", "creaky end", "silence"])
def test_there_is_no_line_when_the_voice_cannot_be_measured(name):
    assert melody.measure(TU_VIENS, spoiled(name), Listener()) is None


@pytest.mark.parametrize("sounds", ["", "ty", "tyvj"])
def test_there_is_no_line_when_a_word_or_the_last_vowel_was_not_heard(sounds):
    assert melody.measure(TU_VIENS, hum(RISE), Listener(sounds=sounds)) is None


def test_scripts_start_even_when_windows_calls_them_plain_text():
    code = """
import mimetypes
mimetypes.add_type("text/plain", ".js")
import app
from fastapi.testclient import TestClient
print(TestClient(app.app, base_url="http://localhost").get("/app.js").headers["content-type"])
"""
    done = subprocess.run([sys.executable, "-c", code], cwd=server.STATIC.parent, capture_output=True, text=True)
    assert done.stdout.startswith("text/javascript"), done.stderr


def as_wav(audio, rate=server.SAMPLE_RATE):
    out = io.BytesIO()
    with wave.open(out, "wb") as wav:
        wav.setparams((1, 2, rate, 0, "NONE", ""))
        wav.writeframes((audio * 32767).astype("<i2").tobytes())
    return out.getvalue()


@pytest.fixture
def ask(client, monkeypatch):
    server.speak.cache_clear()
    monkeypatch.setattr(server.coach.voice, "speak", lambda text, speed: as_wav(hum(RISE)), raising=False)

    def ask(heights, sounds="tyvjɛ\u0303", **params):
        monkeypatch.setattr(server.coach, "recogniser", Listener(sounds=sounds))
        body = as_wav(hum(heights, 110))
        return client.post("/api/check", params={"text": "Tu viens ?"} | params, content=body).json()

    yield ask
    server.speak.cache_clear()


def test_a_check_can_come_with_both_lines_and_the_score_is_the_same(ask):
    with_lines = ask(FALL, lines=True)
    lines = with_lines.pop("melody")
    assert (lines["learner"]["end"], lines["french"]["end"]) == ("down", "up")
    assert with_lines == ask(FALL)  # nobody else gets the lines


def test_the_result_comes_even_when_the_melody_fails(ask, monkeypatch):
    monkeypatch.setattr(melody, "measure", lambda *_: 1 / 0)
    result = ask(RISE, lines=True)
    assert result["score"] == 100 and "melody" not in result


def test_no_lines_for_a_phrase_said_twice_or_another_one(ask):
    assert ask(RISE, "tyvjɛ\u0303" * 2, lines=True)["too_long"]
    assert "melody" not in ask(RISE, "tyvjɛ\u0303" * 2, lines=True)
    assert "melody" not in ask(RISE, "bɔ\u0303", lines=True)


def test_the_french_voice_has_another_sample_rate():
    second = melody.read_voice(as_wav(np.zeros(22_050), 22_050))
    assert len(second) == server.SAMPLE_RATE
