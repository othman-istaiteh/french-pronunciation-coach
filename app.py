"""French Pronunciation Coach. Start it with: uv run app.py"""

import io
import logging
import mimetypes
import os
import re
import socket
import sys
import threading
import unicodedata
import wave
from concurrent.futures import ThreadPoolExecutor
from contextlib import asynccontextmanager
from functools import lru_cache
from pathlib import Path
from typing import Literal

import numpy as np
import uvicorn
from fastapi import FastAPI, HTTPException, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from starlette.middleware.trustedhost import TrustedHostMiddleware
from starlette.requests import ClientDisconnect

import melody
import phonetics

SAMPLE_RATE = 16_000
MAX_TEXT = 200  # characters
MAX_MARKS = 25  # espeak-ng crashes on texts with many dots, and takes the whole app with it
MAX_SECONDS = 30
SILENCE = 0.0005  # the recogniser copes with very quiet speech, so only reject a dead microphone
ENOUGH_FOR_A_LINE = 45  # score: below it, the words cannot be found in the recording
STATIC = Path(__file__).parent / "static"

# Some Windows programs register .js as plain text, and the browser would then refuse to run it.
mimetypes.add_type("text/javascript", ".js")
mimetypes.add_type("text/css", ".css")

log = logging.getLogger("uvicorn.error")


class Coach:
    """Holds the models and loads them in the background, so the page opens at once."""

    def __init__(self):
        self.state = "loading"  # then "ready" or "error"
        self.message = "Loading the speech models. The first start downloads about 450 MB."
        self.recogniser = None
        self.voice = None

    def load(self):
        try:
            from models import Recogniser, Voice  # slow to import

            self.recogniser = Recogniser()
            self.voice = Voice()
            self.state, self.message = "ready", ""
            print("  The speech models are ready.", flush=True)
        except Exception as error:
            log.exception("Could not load the speech models")
            self.state = "error"
            self.message = (
                "The speech models could not be loaded. On the first start, check your internet connection and "
                "that 3 GB of disk space is free, and restart the app. If that does not help, or if it worked before, see “If something goes wrong” in the README. "
                f"({type(error).__name__})"
            )


coach = Coach()


@asynccontextmanager
async def lifespan(_):
    threading.Thread(target=coach.load, daemon=True).start()
    yield


# The automatic documentation pages would load files from other websites.
app = FastAPI(title="French Pronunciation Coach", lifespan=lifespan, openapi_url=None)

HEADERS = {
    "Content-Security-Policy": "default-src 'self'; img-src 'self' data:; media-src 'self' blob:; frame-ancestors 'none'",
    "X-Content-Type-Options": "nosniff",
}


@app.middleware("http")
async def only_our_page(request: Request, call_next):
    """Other websites in the same browser may not use the app or show it in a frame."""
    from_our_page = request.headers.get("sec-fetch-site", "none") in ("same-origin", "none")
    origin = request.headers.get("origin")  # for old browsers, which do not send Sec-Fetch-Site
    from_our_page = from_our_page and origin in (None, f"http://{request.headers.get('host')}")
    if request.url.path.startswith("/api/") and not from_our_page:
        return JSONResponse({"detail": "Only the page of this app can use it."}, 403)
    response = await call_next(request)
    response.headers.update(HEADERS)
    return response


app.add_middleware(TrustedHostMiddleware, allowed_hosts=["localhost", "127.0.0.1"])


def clean_text(text: str) -> str:
    text = unicodedata.normalize("NFC", text)  # some programs copy "é" as "e" and an accent
    text = re.sub("[ﬀ-ﬆ]", lambda joined: unicodedata.normalize("NFKC", joined[0]), text)  # "ﬁlle", copied from a PDF
    text = re.sub("[’‘´`ʼ]", "'", text)
    text = re.sub(r"\bn[°º]", "numéro", text, flags=re.IGNORECASE)
    text = re.sub(r"\b(aujourd) (?=hui\b)", r"\1'", text, flags=re.IGNORECASE)
    text = re.sub(r"\b(qu|[cdjlmnst])' +(?=\w)", r"\1'", text, flags=re.IGNORECASE)  # j' ai
    text = re.sub(
        r"(^[CDJLMNST]|\bqu|(?<!\ble )(?<!\bdu )(?<!vitamine )\b[cdjlmnst]) (?=[aeéèêhiouy])", r"\1'", text
    )  # c est
    text = re.sub("[‐‑–]", "-", text)
    text = " ".join(re.sub(r"[\[\]]", " ", text).split())  # [[...]] is phoneme code for the voice
    # The voice would read emoji aloud, and control characters break it.
    text = "".join(c for c in text if unicodedata.category(c) not in ("So", "Sk", "Cc", "Cf", "Cn", "Co", "Cs")).strip()
    if re.search(r"\d|\b[IVX]{2,}e?\b", text):
        raise HTTPException(400, "Please write numbers as words, for example “vingt”.")
    if not re.search(r"[^\W\d_]", text):
        raise HTTPException(400, "Type a French word or phrase first.")
    if any(c.isalpha() and not unicodedata.name(c, "").startswith("LATIN") for c in text):
        raise HTTPException(400, "Please type French letters.")
    if len(text) > MAX_TEXT:
        raise HTTPException(400, f"Please keep it under {MAX_TEXT} characters.")
    if len(re.findall(r"[^\w\s]", text)) > MAX_MARKS:
        raise HTTPException(400, "Please use fewer punctuation marks.")
    return text


def require_models():
    if coach.state != "ready":
        raise HTTPException(503, coach.message)


def read_wav(data: bytes) -> np.ndarray:
    """Read the 16 kHz mono WAV made by the browser as floats between -1 and 1."""
    try:
        with wave.open(io.BytesIO(data)) as wav:
            if (wav.getframerate(), wav.getnchannels(), wav.getsampwidth()) != (SAMPLE_RATE, 1, 2):
                raise HTTPException(400, "The recording must be a 16 kHz mono 16-bit WAV.")
            pcm = wav.readframes(wav.getnframes())
    except (wave.Error, EOFError, RuntimeError):
        raise HTTPException(400, "The recording could not be read.") from None
    return np.frombuffer(pcm[: len(pcm) // 2 * 2], dtype="<i2").astype(np.float32) / 32768


# One thread for the models: they need up to 500 MB for each request, and every thread keeps its own share.
model_thread = ThreadPoolExecutor(max_workers=1)


@lru_cache(maxsize=64)
def speak(text: str, speed: str) -> bytes:
    return model_thread.submit(coach.voice.speak, phonetics.for_voice(text), speed).result()


@app.get("/api/status")
async def status():
    return {"state": coach.state, "message": coach.message}


@app.get("/api/speak")
def get_speech(text: str, speed: Literal["slow", "normal", "fast"] = "normal"):
    text = clean_text(text)
    require_models()
    # no-store and access_log=False: what people type should not stay behind in a cache or a log.
    return Response(speak(text, speed), media_type="audio/wav", headers={"Cache-Control": "no-store"})


@app.get("/api/difference")
def get_difference(right: str, other: str):
    """Why the word that was chosen in the listening exercise is not the right one."""
    return {"why": phonetics.difference(clean_text(right), clean_text(other))}


@app.post("/api/check")
async def check(text: str, request: Request, lines: bool = False):
    """Compare a recording (WAV request body) with the expected text, and draw its melody if asked for the lines."""
    text = clean_text(text)
    require_models()
    data = bytearray()
    try:
        async for chunk in request.stream():
            data += chunk
            if len(data) > MAX_SECONDS * SAMPLE_RATE * 2 + 1024:
                raise HTTPException(413, f"Please keep recordings under {MAX_SECONDS} seconds.")
    except ClientDisconnect:
        raise HTTPException(400, "The recording did not arrive completely.") from None
    audio = read_wav(bytes(data))
    return await run_in_threadpool(assess, text, audio, lines)


def assess(text: str, audio: np.ndarray, lines: bool = False) -> dict:
    if len(audio) < SAMPLE_RATE * 0.2:
        raise HTTPException(422, "That was too short. Press Record, say the phrase, then press Stop.")
    if np.abs(audio).max() < SILENCE:
        raise HTTPException(
            422,
            "The recording is silent. Check that the right microphone is chosen and switched on, then record again.",
        )
    words = phonetics.text_to_words(text, phonetics.spellings(text)[0])
    if not any(word["phones"] for word in words):
        raise HTTPException(400, "Type a French word or phrase first.")
    if all(map(phonetics.is_foreign, words)):
        raise HTTPException(400, "I cannot check this, because I do not know its French sounds. Try another phrase.")
    heard = model_thread.submit(coach.recogniser.transcribe, audio, text).result()
    if not phonetics.split_phones(heard):
        raise HTTPException(422, "I could not recognise any speech. Try again, a little louder.")
    from models import speech_at_edges  # slow to import

    result = phonetics.assess(text, heard) | {"starts_in_speech": speech_at_edges(audio)[0]}
    if lines and result["score"] >= ENOUGH_FOR_A_LINE and not result["too_long"]:
        try:
            result["melody"] = compare_melody(text, result["words"], audio)
        except Exception:  # the result matters more than the drawing
            log.exception("The melody could not be measured")
    return result


def compare_melody(text: str, words: list[dict], audio: np.ndarray) -> dict | None:
    """The lines of the learner and of the French voice, only if both can be measured. They are not kept."""
    sounds = [[mark["phone"] for mark in word["phones"]] for word in words]

    def measure(audio):
        return model_thread.submit(melody.measure, sounds, audio, coach.recogniser).result()

    learner = measure(audio)
    french = learner and measure(melody.read_voice(speak(text, "normal")))
    return {"learner": learner, "french": french} if french else None


class Page(StaticFiles):
    """Makes the browser ask whether a file has changed, or it would mix old and new files after an update."""

    def file_response(self, *args, **kwargs):
        response = super().file_response(*args, **kwargs)
        response.headers["Cache-Control"] = "no-cache"
        return response


app.mount("/", Page(directory=STATIC, html=True))


def main():
    # Local only by default. Docker sets COACH_HOST=0.0.0.0 inside the container.
    host, port = os.getenv("COACH_HOST", "127.0.0.1"), int(os.getenv("PORT", "8000"))
    with socket.socket() as probe:
        if probe.connect_ex(("127.0.0.1", port)) == 0:
            sys.exit(
                f"Port {port} is already in use. If you have already started the app, just open http://localhost:{port}. "
                "Otherwise close the other program, or set PORT to another number, such as 8001."
            )
    print(f"\n  Open http://localhost:{port} in your browser. Press Ctrl+C to stop.\n", flush=True)
    # At the address 127.0.0.1, which uvicorn would print, the browser does not find the progress of localhost.
    uvicorn.run(app, host=host, port=port, access_log=False, log_level="warning")


if __name__ == "__main__":
    main()
