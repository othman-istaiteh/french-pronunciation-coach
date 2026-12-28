"""Starts the app as the README says, lets it say a phrase, and gives it that recording to check.

    python tests/start_app.py

The other tests use the models without the server, or the server without the models.
"""

import array
import io
import json
import os
import subprocess
import sys
import time
import urllib.parse
import urllib.request
import wave

PORT = 8123
PHRASE = "Bonjour madame"
TRIES = 3  # the voice says a phrase a little differently each time


def ask(path, data=None):
    with urllib.request.urlopen(f"http://localhost:{PORT}{path}", data, timeout=120) as answer:
        return answer.read()


def as_the_page_sends_it(voice):
    """The page records 16,000 numbers a second, and the voice has more. In between, take a mix of the two nearest."""
    with wave.open(io.BytesIO(voice)) as wav:
        rate, numbers = wav.getframerate(), array.array("h", wav.readframes(wav.getnframes()))
    places = [i * rate / 16_000 for i in range((len(numbers) - 1) * 16_000 // rate)]
    mixed = [numbers[int(p)] * (1 - p % 1) + numbers[int(p) + 1] * (p % 1) for p in places]
    out = io.BytesIO()
    with wave.open(out, "wb") as wav:
        wav.setparams((1, 2, 16_000, 0, "NONE", ""))
        wav.writeframes(array.array("h", map(int, mixed)).tobytes())
    return out.getvalue()


def wait_until_ready(app, seconds=900):
    end = time.time() + seconds
    while time.time() < end:
        if app.poll() is not None:
            sys.exit(f"The app stopped with code {app.returncode}")
        try:
            status = json.loads(ask("/api/status"))
        except OSError:
            status = {"state": "not started yet"}
        if status["state"] == "ready":
            return
        if status["state"] == "error":
            sys.exit(status["message"])
        time.sleep(2)
    sys.exit("The app did not get ready in time")


def main():
    start = time.time()
    app = subprocess.Popen(["uv", "run", "app.py"], env={**os.environ, "PORT": str(PORT)})
    try:
        wait_until_ready(app)
        print(f"Ready after {time.time() - start:.0f} s", flush=True)
        assert b"French Pronunciation Coach" in ask("/")
        text, scores = urllib.parse.quote(PHRASE), []
        for _ in range(TRIES):
            recording = as_the_page_sends_it(ask(f"/api/speak?text={text}"))
            result = json.loads(ask(f"/api/check?text={text}", recording))
            print(f"{PHRASE}: score {result['score']}, heard /{result['heard']}/", flush=True)
            scores.append(result["score"])
        assert max(scores) >= 85
    finally:
        app.terminate()
        app.wait(30)


if __name__ == "__main__":
    main()
