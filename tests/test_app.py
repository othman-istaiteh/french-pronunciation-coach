import io
import time
import wave
from concurrent.futures import ThreadPoolExecutor

import numpy as np
import pytest
from fastapi.testclient import TestClient

import app as server


class FakeRecogniser:
    def transcribe(self, audio, text=""):
        return "bɔ̃ʒuʁ"


class FakeVoice:
    def speak(self, text, slow):
        return tone(1 if slow else 0.5)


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


def test_speak(client):
    response = client.get("/api/speak", params={"text": "bonjour"})
    assert response.headers["content-type"] == "audio/wav"
    assert response.content == tone(0.5)
    slowly = client.get("/api/speak", params={"text": "bonjour", "slow": True})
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

    def speak(text, slow):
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
